"""The image view: one selected image file shown in the grid's area, read at the file's own size."""

from PySide6 import QtCore

from amaze.core import grid_columns, image_preview

WHOLE_FILE = 1 << 30    # wider than any file: the reader scales nothing ▸r/image-view-reads
ROW_CHANGES = ("rowsRemoved", "modelReset", "layoutChanged")    # each can take the shown row away


class ImageView(QtCore.QObject):
    """The image file shown over the grid, its picture and its neighbours; `pane.image_view`."""

    changed = QtCore.Signal()    # opened, closed, another file, or `offered()` differs
    picture_changed = QtCore.Signal()    # `picture()` is another image, or None

    def __init__(self, pane, pictures=None) -> None:
        super().__init__(pane)
        self.pane = pane
        self._pictures = pictures if pictures is not None else image_preview.Reader(self)
        self._pictures.ready.connect(self._on_picture)
        self._path = ""    # the file shown, "" while the view is closed
        self._picture = None
        self._offered = False
        self._followed = []    # the selections whose changes, and whose rows' changes, reach `follow`
        pane.models_built.connect(self._follow_sections)
        pane.context_shown.connect(self.close)    # another section, or online: the grid again
        pane.library_switching.connect(self.close)

    def _follow_sections(self) -> None:
        for section in self.pane.sections.values():
            selection = section.grid_selection_model() if section.offers_image_view else None
            if selection is None or selection in self._followed:
                continue
            self._followed.append(selection)
            selection.selectionChanged.connect(self.follow)
            for name in ROW_CHANGES:    # Qt clears a selection on a reset without a signal
                getattr(selection.model(), name).connect(self.follow)

    def _selected(self):
        """(context, index) of the one selected row; the index is None for none or several."""
        context = self.pane.active_section()
        selection = context.grid_selection_model() if context is not None else None
        indexes = grid_columns.selected_rows(selection)
        return context, indexes[0] if len(indexes) == 1 else None

    def _selected_path(self) -> str:
        context, index = self._selected()
        return context.image_path(index) if index is not None else ""

    def offered(self) -> bool:
        """Whether one image file is selected, which `toggle` would show."""
        return self._offered

    def is_open(self) -> bool:
        return bool(self._path)

    def picture(self):
        """The picture shown, a QImage as its file stores it, or None while the file is read."""
        return self._picture

    def turn(self) -> int:
        """The file's rotation flag, 1 to 8: how the picture shown is drawn upright."""
        return image_preview.turn_of(self._picture)

    def follow(self, *_change) -> None:
        """The selection or its rows changed: an open view shows the selected image, or closes."""
        path = self._selected_path()
        offered, self._offered = self._offered, bool(path)
        if not self._path:
            if offered != self._offered:
                self.changed.emit()
        elif not path:
            self.close()
        elif path != self._path:
            self._show(path)

    def toggle(self) -> None:
        """The strip's button: the selected image file in the grid's area, or the grid again."""
        path = self._selected_path()
        if self._path:
            self.close()
        elif path:
            self._show(path)

    def _show(self, path: str) -> None:
        self._path = path
        self._set_picture(None)    # never the last file's picture while this one is read
        self._pictures.ask(path, WHOLE_FILE)
        self.changed.emit()

    def close(self, *_context) -> None:
        """Show the grid again; a read on its way is dropped and the picture let go."""
        self._offered = bool(self._selected_path())
        if self._path:
            self._pictures.stop()
            self._path = ""
            self._set_picture(None)
        self.changed.emit()

    def row_after(self, step: int) -> int:
        """The grid row of the next (1) or previous (-1) image file from the one shown, else -1."""
        context, index = self._selected()
        if index is None or not self._path:
            return -1
        rows, row = index.model(), index.row() + step
        while 0 <= row < rows.rowCount():
            if context.image_path(rows.index(row, 0)):
                return row
            row += step
        return -1

    def _on_picture(self, path: str, image) -> None:
        """A read's picture is shown; another file's is dropped."""
        if path == self._path:
            self._set_picture(image)

    def _set_picture(self, image) -> None:
        self._picture = image
        self.picture_changed.emit()
