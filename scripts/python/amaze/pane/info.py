"""What the info pane shows of the selection; it reads only while its rows are open."""

from PySide6 import QtCore

from amaze.core import file_info, grid_columns
from amaze.pane import side_pane


class Info(side_pane.SidePane):
    """The info pane's subject and rows, and their reads; the pane holds it as `info`."""

    another = QtCore.Signal()    # another selection is shown: its page starts at the top

    def __init__(self, pane, reader=None) -> None:
        super().__init__(pane)
        self._reader = reader if reader is not None else file_info.Reader(self)
        self._reader.ready.connect(self._on_ready)
        self._subject = None
        self._rows = ()
        self._header_only = False    # snapped to its header bar: the name and type, and no read

    def set_open(self, on: bool, header_only: bool = False) -> None:
        """Opened, on its header alone while snapped; snapped or open again, the subject is taken anew."""
        if header_only != self._header_only:
            self.stop_reading()
            self._header_only = header_only
        super().set_open(on)

    def subject_of(self):
        """What the info pane shows, or None: one selected row's, or several rows' together."""
        context = self.pane.active_section()
        if context is None or not context.takes_info:    # the context decides
            return None
        indexes = grid_columns.selected_rows(context.grid_selection_model())    # grid and list share it
        if not indexes:
            return None
        if len(indexes) == 1:
            return context.info_subject(indexes[0])
        return context.info_subject_for(indexes)

    def rows(self) -> tuple:
        """The rows shown: the subject's before rows, a read's rows, then its after rows."""
        return self._rows

    def closed(self) -> None:
        """The pane was closed: every read stops."""
        self.stop_reading()

    def set_subject(self, subject) -> None:
        """Show a `file_info.Subject`; its read is asked for only while its rows are open."""
        if not self._open:
            return
        current = self._subject
        same = (current is not None and current.key == subject.key
                and current.before == subject.before and current.after == subject.after)
        if same and not (subject.request is not None and subject.request.folders):
            return
        if current is None or current.key != subject.key:
            self.another.emit()
        self._subject = subject
        if not same:    # else the rows stay while folders, whose files may have changed, are read again
            self._header = (subject.name, subject.type, False)
            self._rows = subject.rows()
            self.changed.emit()
        if subject.request is not None and not self._header_only:
            self._reader.ask(subject.key, subject.request)
        elif current is not None:
            self._reader.stop()    # the previous subject's read is no longer wanted

    def _on_ready(self, key: str, rows: list) -> None:
        """The subject's rows with a read's in their places; another key's are dropped."""
        subject = self._subject
        if subject is None or key != subject.key:
            return
        self._rows = subject.rows(rows)
        self.changed.emit()

    def clear(self) -> None:
        """Nothing selected: the dimmed header, no rows, and no read on its way."""
        self.stop_reading()
        self._header = self.NOTHING
        self._rows = ()
        self.changed.emit()

    def stop_reading(self) -> None:
        """Drop the read on its way and forget the subject, so the next one is read again."""
        if self._subject is not None:    # a read is only ever asked for a current subject
            self._reader.stop()
        self._subject = None
        self.changed.emit()
