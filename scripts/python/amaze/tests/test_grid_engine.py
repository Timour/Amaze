"""The grid engine never sorts row lists out of step, which would pair a row with another's data."""

import os
import random
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6 import QtCore, QtTest, QtWidgets

_app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])

from amaze.core import grid_columns, grid_engine, multifilterproxy_model  # noqa: E402
from amaze.tests import test_support  # noqa: E402,F401

DISPLAY = QtCore.Qt.ItemDataRole.DisplayRole


class Names(grid_engine.GridEngine, QtCore.QAbstractTableModel):
    """The smallest grid model: a name and a kind per row."""

    KindRole = QtCore.Qt.ItemDataRole.UserRole + 6
    COLUMN_ROLES = {"name": DISPLAY, "type": "KindRole"}
    GRID_ROWS = ("_names", "_kinds")

    def __init__(self, names):
        super().__init__()
        self._names = list(names)
        self._kinds = [name.upper() for name in self._names]    # each row's own, so a mix-up shows
        self.order_rows()

    def rowCount(self, parent=QtCore.QModelIndex()):
        return 0 if parent.isValid() else len(self._names)

    def tile_key(self, row):
        return self._names[row] if 0 <= row < len(self._names) else ""

    def row_data(self, row, role):
        if role == DISPLAY:
            return self._names[row]
        return self._kinds[row] if role == self.KindRole else None


class TheOrderHoldsHoweverRowsChange(unittest.TestCase):

    def test_qm14_a_row_list_out_of_step_is_never_moved(self):
        model = Names(["b", "c", "a"])
        proxy = multifilterproxy_model.MultiFilterProxyModel()
        proxy.setSourceModel(model)
        by_name, order = grid_columns.KEYS.index("name"), QtCore.Qt.SortOrder
        self.assertEqual((["a", "b", "c"], ["A", "B", "C"]), (model._names, model._kinds),
                         "the sort of a model building its rows moved a row's data to another row")
        for way, names in ((order.DescendingOrder, ["c", "b", "a"]), (order.AscendingOrder, ["a", "b", "c"])):
            proxy.sort(by_name, way)
            self.assertEqual((names, [name.upper() for name in names]), (model._names, model._kinds),
                             "a sort moved a row's data to another row")
        model._kinds.append("orphan")    # one entry too many
        proxy.sort(by_name, order.DescendingOrder)
        self.assertEqual((["a", "b", "c"], ["A", "B", "C", "orphan"]), (model._names, model._kinds),
                         "rows moved while a row list was out of step")

    def test_qm41_the_grids_proxy_shows_what_qts_own_filter_shows_after_every_change(self):
        rng, log = random.Random(5), []

        class Shown(multifilterproxy_model.MultiFilterProxyModel):
            def filterAcceptsRow(self, row, parent):
                return needle in self.sourceModel()._names[row]

        class Qts(QtCore.QSortFilterProxyModel):
            def filterAcceptsRow(self, row, parent):
                return needle in self.sourceModel()._names[row]
        needle, none = "", QtCore.QModelIndex()
        model = Names("%03d" % rng.randrange(1000) for _ in range(40))
        ours, qts = Shown(), Qts()
        for proxy in (ours, qts):
            proxy.setSourceModel(model)
        before = QtCore.qInstallMessageHandler(lambda _kind, _context, text: log.append(text))
        self.addCleanup(QtCore.qInstallMessageHandler, before)
        tester = QtTest.QAbstractItemModelTester(ours, QtTest.QAbstractItemModelTester.FailureReportingMode.Warning)
        self.addCleanup(tester.deleteLater)
        changed = []
        ours.dataChanged.connect(lambda first, last, roles=(): changed.append(
            [ours.mapToSource(ours.index(row, 0)).row() for row in range(first.row(), last.row() + 1)]))

        def insert():
            at, new = rng.randrange(model.rowCount() + 1), ["%03d" % rng.randrange(1000) for _ in range(rng.randrange(1, 6))]
            model.beginInsertRows(none, at, at + len(new) - 1)
            model._names[at:at], model._kinds[at:at] = new, [name.upper() for name in new]
            model.endInsertRows()

        def remove():
            first = rng.randrange(model.rowCount() - 5)
            last = first + rng.randrange(5)
            model.beginRemoveRows(none, first, last)
            del model._names[first:last + 1], model._kinds[first:last + 1]
            model.endRemoveRows()

        def rename():
            row = rng.randrange(model.rowCount())
            model._names[row] = "%03d" % rng.randrange(1000)
            del changed[:]
            shown = ours.mapFromSource(model.index(row, 0)).isValid()
            model.dataChanged.emit(model.index(row, 0), model.index(row, 3), [DISPLAY])
            self.assertEqual([[row]] if shown else [], changed, "(the source rows a change was told for)")
            ours.refilter()    # what the pass on the next turn does

        def search():
            nonlocal needle
            needle = rng.choice(("", "", "1", "2", "12", "zz"))
            ours.refilter()

        def reset():
            model.beginResetModel()
            model._names[:] = ["%03d" % rng.randrange(1000) for _ in range(rng.randrange(20, 40))]
            model._kinds[:] = model._names
            model.endResetModel()

        def sort():
            ours.sort(grid_columns.KEYS.index("name"), rng.choice(list(QtCore.Qt.SortOrder)))
        for step in range(400):
            change = rng.choice((insert, insert, remove, rename, search, sort, sort, reset))
            held = [QtCore.QPersistentModelIndex(ours.index(row, 1)) for row in range(0, ours.rowCount(), 3)]
            names = [index.sibling(index.row(), 0).data() for index in held]
            change()
            qts.invalidate()
            rows = [ours.mapToSource(ours.index(row, 0)).row() for row in range(ours.rowCount())]
            self.assertEqual([qts.mapToSource(qts.index(row, 0)).row() for row in range(qts.rowCount())], rows,
                             "step %d, %s: the source rows shown" % (step, change.__name__))
            self.assertEqual(list(range(len(rows))), [ours.mapFromSource(model.index(row, 0)).row() for row in rows])
            if change is sort:
                self.assertEqual(names, [index.sibling(index.row(), 0).data() for index in held],
                                 "step %d: an index held through a sort is on another asset" % step)
        self.assertEqual([], log, "what Qt's model tester found")


if __name__ == "__main__":
    unittest.main()
