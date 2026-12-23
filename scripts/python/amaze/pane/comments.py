"""The Comments pane's subject, its saves and its add menu."""

import contextlib
import types

from PySide6 import QtCore

from amaze import amazetheme, messages
from amaze.core import debug, grid_columns, notes
from amaze.pane import menus, side_pane
from amaze.sections import base
from amaze.utils import rc_calls

SAVE_DELAY_MS = 600       # a crash loses a sentence at most, and typing is not a write per key

ADD_ITEMS = (    # the add menu's rows, in order: (key, text, glyph); a new item type is ONE line here
    ("todo", "Bullet point", "check_circle"),
    ("image", "Image", "image"),
)
ADD_ENTRY = base.MenuEntry("Add", handler="menu_add", needs="always", children="add_choices")    # its rows: ADD_ITEMS
PICTURE_PATTERN = "*.png *.jpg *.jpeg *.gif *.bmp *.tif *.tiff"


class Comments(side_pane.SidePane):
    """The Comments pane's subject and its saves; the pane holds it as `comments`."""

    NOTHING = (amazetheme.COMMENT_DIM_NAME, amazetheme.COMMENT_DIM_TYPE, True)    # N01B's dimmed page
    cursor_moved = QtCore.Signal(int)    # an add menu pick's new text cursor position, -1 for none

    def __init__(self, pane) -> None:
        super().__init__(pane)    # a library switch clears it: the typing is saved to its own library first
        self.document = None    # the shown view's `CommentDocument`
        self._key = None
        self._row = None    # the subject's row in its model, whose comment mark a save changes
        self._library = ""    # the library the page was read from, and so the one its saves write to
        self._typed_in = None    # the library and user of the typing waiting to be saved
        self._read = []    # the items the document holds, as the store had them at the load or last save
        self._unsaved = {}    # (library, key) -> (typed items, `_read`) of each page its database refused
        self._quiet = False    # the document is changed by the pane itself, not by typing
        self._add_at = -1    # the text cursor position the open add menu adds at
        self._save_timer = QtCore.QTimer(self)
        self._save_timer.setSingleShot(True)
        self._save_timer.setInterval(SAVE_DELAY_MS)
        self._save_timer.timeout.connect(self._save_now)
        app = QtCore.QCoreApplication.instance()
        if app is not None:    # Houdini quitting reaches no widget event of ours
            app.aboutToQuit.connect(self.flush)

    def subject_of(self):
        """What the Comments pane shows, or None: the selected current row's, else the first selected."""
        context = self.pane.active_section()
        if context is None or not context.takes_comments:    # the context decides
            return None
        selection = context.grid_selection_model()    # grid and list share it, and its current row
        index = grid_columns.selected_current_in(selection, selection)
        return context.comment_subject(index) if index is not None else None

    def use_document(self, document) -> None:
        """The view's `CommentDocument`: the subject is loaded into it, and its edits are saved."""
        self.document = document
        document.document.contentsChanged.connect(self._edited)
        self._show()

    def closed(self) -> None:
        """The pane was closed: what was typed is saved at once."""
        self.flush()

    def set_subject(self, subject) -> None:
        """Show a `sections.CommentSubject`, saving the previous one's typing first."""
        library = str(getattr(self.pane.prefs, "dir", "") or "")
        self._header = (subject.name, subject.type, False)
        if (subject.key, library) == (self._key, self._library):    # a rename: a reload would lose the typing
            self._row = subject.row
            if self._not_saved():    # the user or the database may take it now
                self._edited()
            self.changed.emit()
            return
        self.flush()
        self._key, self._library, self._row = subject.key, library, subject.row
        self._show()
        self.changed.emit()

    def clear(self) -> None:
        """Nothing selected (N01B): the same page dimmed and empty, the typing saved first."""
        self.flush()
        self._key, self._library, self._row = None, "", None
        self._header = self.NOTHING
        self._show()
        self.changed.emit()

    def _not_saved(self) -> bool:
        """Whether the page shown holds typing its database refused."""
        return (self._library, self._key) in self._unsaved

    def header(self) -> dict:
        """The subject's header; a page that is not saved says so in place of the type."""
        shown = super().header()
        return dict(shown, type=messages.COMMENT_NOT_SAVED) if self._not_saved() else shown

    def _show(self) -> None:
        """The subject's comment in the document, or none; typing not saved yet waits for its save."""
        if self.document is None:
            return
        with self._not_typing():
            if self._key is None:
                self._read = []
                self.document.clear()
            else:
                stored = notes.note_for(self.pane.prefs, self._key).get("items", [])
                items, self._read = self._unsaved.get((self._library, self._key), (stored, stored))
                self.document.load(self._library, self._key, notes.normalise_items(items))
        if self._not_saved():
            self._edited()

    @contextlib.contextmanager
    def _not_typing(self):
        """The document's changes inside are the pane's own, a load or a save's ids: no save follows."""
        self._quiet = True
        try:
            yield
        finally:
            self._quiet = False

    def _edited(self) -> None:
        if self._quiet or self._key is None:
            return
        if not self._save_timer.isActive():    # a switch then names another library and its user
            self._typed_in = self._typing()
        self._save_timer.start()

    def _typing(self) -> types.SimpleNamespace:
        """The library the page was read from and the user typing now: where typing is saved."""
        return types.SimpleNamespace(dir=self._library, library_user=self.pane.prefs.library_user)

    def flush(self) -> None:
        """Write any pending edit now; switches, hides, closes and the session's end call it."""
        if self._save_timer.isActive():
            self._save_timer.stop()
            self._save_now()

    def _save_now(self) -> None:
        if self._key is None or self.document is None:
            return
        with self._not_typing():    # the ids serialize puts on new items
            typed = self.document.serialize()
        if notes.set_notes(self._typed_in, {self._key: typed}, {self._key: self._read}):    # at quit no timer fires
            ids = {str(item.get("id")) for item in typed}    # an item saved elsewhere is not this document's
            self._read = [item for item in notes.note_for(self._typed_in, self._key).get("items", [])
                          if str(item.get("id")) in ids]
            self._unsaved.pop((self._library, self._key), None)
            self._mark_row()
        else:
            self._unsaved[(self._library, self._key)] = (typed, self._read)
            if notes.takes_change(self._typed_in, self._key, tell=True):    # a failed write alerted itself
                debug.event("notes", "comment not saved", key=str(self._key))
        self.changed.emit()

    def _mark_row(self) -> None:
        """The subject's row reads its comment mark again, in every pane that shows it."""
        row = self._row
        if row is not None and row.isValid():
            row.model().stored_changed([row.row()], [row.model().NotesRole])

    def add_menu(self, position: int, host=None) -> menus.Menu:
        """The engine's add menu at text cursor `position`; its one row holds the items' rows."""
        self._add_at = position
        return menus.Menu(self, (ADD_ENTRY,), [], None, host=host)

    def add_choices(self, indexes, current) -> list:
        return [(text, key, base.Glyph(glyph), not self.dimmed()) for key, text, glyph in ADD_ITEMS]

    def menu_add(self, indexes, current, key) -> None:
        self.cursor_moved.emit(self.add(key, self._add_at))

    def add(self, key: str, position: int) -> int:
        """Run the add menu's row `key` at cursor `position`; the new cursor position, -1 for none."""
        if self._key is None or self.document is None \
                or not notes.takes_change(self._typing(), self._key, tell=True):
            return -1
        if key == "todo":
            return self.document.insert_todo(position)
        if key == "image":
            return self._add_image(position)
        return -1

    def _add_image(self, position: int) -> int:
        """Pick a picture, copy it into the library, and put it at `position`. ▸p/comment-images"""
        import hou

        ui = getattr(hou, "ui", None)    # absent headless, so every use of it is guarded ▸p/refuse-vs-alert
        if ui is None:
            return -1
        chosen = ui.selectFile(
            title=messages.TITLE_ADD_COMMENT_PICTURE, pattern=PICTURE_PATTERN,
            chooser_mode=hou.fileChooserMode.Read)    # NOT the ReadAndWrite default ▸r/select-file-write
        chosen = hou.text.expandString(chosen or "").strip()
        if not chosen:
            return -1
        src = notes.copy_image_into_library(self.pane.prefs, chosen, self._key)
        if not src:
            rc_calls.warn(messages.PICTURE_NOT_COPIED_TO_LIBRARY)
            return -1
        at = self.document.insert_image(position, src)
        if at < 0:
            rc_calls.warn(messages.PICTURE_COPIED_BUT_UNREADABLE)
        return at
