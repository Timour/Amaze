"""The image view: one selected image file shown in the grid's area, read at the file's own size."""

import os

from PySide6 import QtCore

from amaze.core import grid_columns, image_preview

WHOLE_FILE = 1 << 30    # wider than any file: the reader scales nothing ▸r/image-view-reads
ROW_CHANGES = ("rowsRemoved", "modelReset", "layoutChanged")    # each can take the shown row away
SPIKES = 0.02    # the share of the tallest steps the height leaves out, as Houdini's ▸r/image-histogram


def heights(counts) -> dict:
    """A histogram as its bands draw it: each row's steps 0 to 1 of its own height, `SPIKES` passed."""
    rows = image_preview.COLOURS + ("brightness",)
    return {name: _scaled(counts[name]) for name in rows if counts and name in counts}


def _scaled(row) -> list:
    every = sorted(row)
    top = every[int((len(every) - 1) * (1 - SPIKES))] or every[-1] or 1
    return [min(1.0, n / top) for n in row]


class ImageView(QtCore.QObject):
    """The image file shown over the grid, its picture and its neighbours; `pane.image_view`."""

    changed = QtCore.Signal()    # opened, closed, another file, or `offered()` differs
    picture_changed = QtCore.Signal()    # `picture()` is another image, or None
    histogram_changed = QtCore.Signal()    # `histogram()` is another count, or None

    def __init__(self, pane, pictures=None) -> None:
        super().__init__(pane)
        self.pane = pane
        self._pictures = pictures if pictures is not None else image_preview.Reader(self)
        self._pictures.ready.connect(self._on_picture)
        self._path = ""    # the file shown, "" while the view is closed
        self._picture = None
        self._counting = False    # the histogram box is open: each read counts its picture's values
        self._counts = None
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

    def histogram(self):
        """The shown file's values counted, as `image_preview.counts_of` gives them, or None."""
        return self._counts

    def caption(self) -> str:
        """The shown file's name and its size upright, `flower.png 2456x4500`; "" while it is read."""
        if self._picture is None:
            return ""
        size = (self._picture.width(), self._picture.height())
        wide, high = size[::-1] if self.turn() in image_preview.TURNED else size    # stored lying down
        return "%s %dx%d" % (os.path.basename(self._path), wide, high)

    def count(self, on: bool) -> None:
        """Whether each read counts its picture's values; turned on, the file shown is read again."""
        self._counting = on
        if not on:
            self._set_counts(None)
        elif self._path and self._counts is None:
            self._pictures.ask(self._path, WHOLE_FILE, True)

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
        self._set_picture(None)    # never the last file's picture or count while this one is read
        self._set_counts(None)
        self._pictures.ask(path, WHOLE_FILE, self._counting)
        self.changed.emit()

    def close(self, *_context) -> None:
        """Show the grid again; a read on its way is dropped and the picture let go."""
        self._offered = bool(self._selected_path())
        if self._path:
            self._pictures.stop()
            self._path = ""
            self._set_picture(None)
            self._set_counts(None)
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
        """A read's picture is shown, or only its count kept for the one shown; another file's is dropped."""
        if path != self._path:
            return
        if self._picture is None:
            self._set_picture(image)
        self._set_counts(image_preview.counts_of(image) if self._counting else None)

    def _set_picture(self, image) -> None:
        self._picture = image
        self.picture_changed.emit()

    def _set_counts(self, counts) -> None:
        if counts is not self._counts:
            self._counts = counts
            self.histogram_changed.emit()
