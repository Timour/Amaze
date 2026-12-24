"""Which rows are shown, kept right as rows change; grid_engine sets the order. ▸r/proxy-invariant"""

import bisect
import contextlib

from PySide6 import QtCore

from amaze.core.grid_engine import LAYOUT_CHANGE

NO_PARENT = QtCore.QModelIndex()


def touches(roles, watched) -> bool:
    """Whether a dataChanged of `roles` may change one of `watched`; no roles means every role."""
    return not roles or any(role in watched for role in roles)


def runs(places: list) -> list:
    """The ascending `places` as (first, last) of each unbroken run."""
    found = []
    for place in places:
        if found and place == found[-1][1] + 1:
            found[-1][1] = place
        else:
            found.append([place, place])
    return found


class GridProxyModel(QtCore.QAbstractProxyModel):
    """Base for every Grid proxy: it FILTERS, in the order its model keeps. ▸p/grid-engine"""

    refiltered = QtCore.Signal()    # after every filter pass, even one that hid or showed no row

    PASSIVE_ROLES = frozenset({    # roles that cannot change what is shown ▸r/proxy-invariant
        QtCore.Qt.ItemDataRole.DecorationRole,
        QtCore.Qt.ItemDataRole.ToolTipRole,
        QtCore.Qt.ItemDataRole.SizeHintRole,
        QtCore.Qt.ItemDataRole.StatusTipRole,
    })

    def __init__(self, parent: QtCore.QObject | None = None) -> None:
        super().__init__(parent)
        self._rows: list = []    # the source row of each row shown, ascending
        self._moving: tuple = ([], {})    # during a sort: this proxy's own indexes, {row shown: its source index}
        self._pass_scheduled = False
        self._batching = False      # inside `one_pass`: a filter setter defers instead of running the pass
        self._batch_wanted = False
        self._pass_timer = QtCore.QTimer(self)    # deleted with the proxy ▸r/model-parent
        self._pass_timer.setSingleShot(True)
        self._pass_timer.setInterval(0)
        self._pass_timer.timeout.connect(self._pass_now)

    def setSourceModel(self, model) -> None:
        """Show `model`'s rows and follow each change it tells of, and no longer the model before it."""
        self.beginResetModel()
        previous = self.sourceModel()
        if previous is not None:
            for signal, slot in self._followed(previous):
                try:
                    signal.disconnect(slot)
                except (RuntimeError, TypeError):
                    pass                     # never connected, or already deleted
        super().setSourceModel(model)
        if model is not None:
            for signal, slot in self._followed(model):
                signal.connect(slot)
        self._source_reset()

    def _followed(self, model) -> tuple:
        """Each signal of `model` this proxy follows, with its slot."""
        return ((model.modelAboutToBeReset, self.beginResetModel), (model.modelReset, self._source_reset),
                (model.layoutAboutToBeChanged[LAYOUT_CHANGE], self._source_about_to_move),
                (model.layoutChanged[LAYOUT_CHANGE], self._source_moved),
                (model.rowsInserted, self._source_inserted),
                (model.rowsAboutToBeRemoved, self._source_about_to_remove),
                (model.rowsRemoved, self._source_removed),
                (model.dataChanged, self._source_data_changed), (model.destroyed, self._source_destroyed))

    def rowCount(self, parent=NO_PARENT) -> int:
        return 0 if parent.isValid() else len(self._rows)

    def columnCount(self, parent=NO_PARENT) -> int:
        model = self.sourceModel()
        return 0 if model is None or parent.isValid() else model.columnCount()

    def index(self, row, column=0, parent=NO_PARENT):
        if 0 <= row < len(self._rows) and 0 <= column < self.columnCount(parent):
            return self.createIndex(row, column)
        return QtCore.QModelIndex()

    def parent(self, index=None):
        """No row has a parent; asked with no index, the QObject this proxy belongs to."""
        return super().parent() if index is None else QtCore.QModelIndex()

    def hasChildren(self, parent=NO_PARENT) -> bool:
        return self.rowCount(parent) > 0

    def headerData(self, section, orientation, role=QtCore.Qt.ItemDataRole.DisplayRole):
        """The model's own headings: Qt's version reads them through a row, and there may be none."""
        model = self.sourceModel()
        return None if model is None else model.headerData(section, orientation, role)

    def mapToSource(self, index):
        row = index.row()
        if 0 <= row < len(self._rows):    # a row in the list is in the model: `index()` would ask again
            return self.sourceModel().createIndex(self._rows[row], index.column())
        return QtCore.QModelIndex()

    def mapFromSource(self, index):
        at = bisect.bisect_left(self._rows, index.row())
        if index.isValid() and at < len(self._rows) and self._rows[at] == index.row():
            return self.createIndex(at, index.column())
        return QtCore.QModelIndex()

    def filterAcceptsRow(self, source_row, source_parent) -> bool:
        """Whether the model's row `source_row` is shown; each proxy has its own test."""
        return True

    def _accepted(self, rows) -> list:
        return [row for row in rows if self.filterAcceptsRow(row, NO_PARENT)]

    def _all_accepted(self) -> list:
        model = self.sourceModel()
        return [] if model is None else self._accepted(range(model.rowCount()))

    def _source_reset(self) -> None:
        """Every row tested anew; the reset is closed even when a filter fails."""
        self._rows = []
        try:
            self._rows = self._all_accepted()
        finally:
            self.endResetModel()

    def _source_destroyed(self) -> None:
        self._rows = []

    def _source_about_to_move(self, _parents, hint) -> None:
        """Keep which source row each row shown is, or each one with an index when none is hidden."""
        self.layoutAboutToBeChanged[LAYOUT_CHANGE].emit([], hint)
        model, held = self.sourceModel(), self.persistentIndexList()
        whole = len(self._rows) == model.rowCount()
        rows = {index.row() for index in held} if whole else range(len(self._rows))
        self._moving = held, {
            row: QtCore.QPersistentModelIndex(model.index(self._rows[row], 0)) for row in rows}

    def _source_moved(self, _parents, hint) -> None:
        """The same rows shown in the model's new order, and the hint passed on: Qt's own proxy drops it."""
        held, source = self._moving
        self._moving = [], {}
        if len(source) == len(self._rows):
            self._rows = sorted(index.row() for index in source.values())
        self.changePersistentIndexList(held, [
            self.index(bisect.bisect_left(self._rows, source[index.row()].row()), index.column()) for index in held])
        self.layoutChanged[LAYOUT_CHANGE].emit([], hint)

    def _source_inserted(self, _parent, first: int, last: int) -> None:
        at = bisect.bisect_left(self._rows, first)
        self._rows[at:] = [row + last - first + 1 for row in self._rows[at:]]
        shown = self._accepted(range(first, last + 1))
        if shown:
            self.beginInsertRows(NO_PARENT, at, at + len(shown) - 1)
            self._rows[at:at] = shown
            self.endInsertRows()

    def _source_about_to_remove(self, _parent, first: int, last: int) -> None:
        at, end = bisect.bisect_left(self._rows, first), bisect.bisect_right(self._rows, last)
        if at < end:
            self.beginRemoveRows(NO_PARENT, at, end - 1)
            del self._rows[at:end]
            self.endRemoveRows()

    def _source_removed(self, _parent, first: int, last: int) -> None:
        at = bisect.bisect_left(self._rows, first)
        self._rows[at:] = [row - (last - first + 1) for row in self._rows[at:]]

    def _source_data_changed(self, first, last, roles=()) -> None:
        at, end = bisect.bisect_left(self._rows, first.row()), bisect.bisect_right(self._rows, last.row())
        if at < end:
            self.dataChanged.emit(self.index(at, first.column()), self.index(end - 1, last.column()), roles)
        if self._matters(roles):
            self._schedule_pass()

    def watched_roles(self):
        """The roles this proxy's filter reads, or None: then all but PASSIVE_ROLES re-test."""
        return None

    def _matters(self, roles) -> bool:
        """An empty role list means everything changed - the one case that must always re-test."""
        watched = self.watched_roles()
        if watched is not None:
            return touches(roles, watched)
        return not roles or any(role not in self.PASSIVE_ROLES for role in roles)

    @contextlib.contextmanager
    def one_pass(self):
        """Defer the filter pass to the end of the block, then run it ONCE. ▸p/filter-pass-cost"""
        if self._batching:
            yield                        # already inside one; the outermost runs it
            return
        self._batching = True
        self._batch_wanted = False
        try:
            yield
        finally:
            self._batching = False
            if self._batch_wanted:
                self.refilter()

    def refilter(self) -> None:
        """Re-filter NOW, for a setter that reads the result back; deferred inside `one_pass`."""
        if self._batching:
            self._batch_wanted = True
            return
        self.invalidateFilter()
        self.refiltered.emit()

    def invalidateFilter(self) -> None:
        """Test every row again: rows now hidden leave and rows now shown come, a run at a time."""
        wanted = self._all_accepted()
        stay = set(wanted)
        for first, last in reversed(runs([at for at, row in enumerate(self._rows) if row not in stay])):
            self.beginRemoveRows(NO_PARENT, first, last)
            del self._rows[first:last + 1]
            self.endRemoveRows()
        here = set(self._rows)
        for first, last in runs([at for at, row in enumerate(wanted) if row not in here]):
            self.beginInsertRows(NO_PARENT, first, last)
            self._rows[first:first] = wanted[first:last + 1]
            self.endInsertRows()

    def _schedule_pass(self, *_args) -> None:
        """COALESCED: one re-filter per event-loop turn however many rows changed in it."""
        if self._pass_scheduled:
            return
        self._pass_scheduled = True
        self._pass_timer.start()

    def _pass_now(self) -> None:
        self._pass_scheduled = False    # cleared first: a change during the pass schedules another
        self.invalidateFilter()
        self.refiltered.emit()
