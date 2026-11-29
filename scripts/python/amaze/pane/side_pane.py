"""What the Info and Comments panes share: the header, the open flag and following the selection."""

from PySide6 import QtCore

from amaze import amazetheme


class SidePane(QtCore.QObject):
    """A pane beside the grid; each kind gives subject_of, set_subject, clear and closed."""

    changed = QtCore.Signal()    # the header or what the pane shows below it changed
    NOTHING = (amazetheme.COMMENT_DIM_NAME, "", True)    # the header with nothing selected

    def __init__(self, pane) -> None:
        super().__init__(pane)
        self.pane = pane
        self._open = False    # the pane is shown: only then does it follow the selection
        self._header = self.NOTHING    # name, type, dimmed
        self._followed = []    # the selections whose changes point the pane at the selection
        pane.models_built.connect(self._follow_selections)
        pane.context_shown.connect(self.refresh)
        pane.library_switching.connect(self.clear)

    def header(self) -> dict:
        """The header as its band shows it: the name, the type, and whether it is dimmed."""
        name, kind, dimmed = self._header
        return {"name": name, "type": kind, "dimmed": dimmed}

    def dimmed(self) -> bool:
        """Nothing selected: the header's texts and icon are dimmed."""
        return self._header[2]

    def is_open(self) -> bool:
        return self._open

    def set_open(self, on: bool) -> None:
        """Opened, the pane is pointed at the selection; closed, `closed` runs."""
        self._open = bool(on)
        if self._open:
            self.refresh()
        else:
            self.closed()

    def _follow_selections(self) -> None:
        for section in self.pane.sections.values():
            selection = section.grid_selection_model()
            if selection is not None and selection not in self._followed:
                self._followed.append(selection)
                selection.selectionChanged.connect(self.refresh)

    def refresh(self, *_args) -> None:
        """Point the pane at the current selection; returns at once while it is closed."""
        if not self._open:
            return
        subject = self.subject_of()
        if subject is None:
            self.clear()
        else:
            self.set_subject(subject)
