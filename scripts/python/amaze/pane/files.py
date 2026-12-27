"""The File section's work on disk: its locations, paths, the clipboard and the file browser."""

import os

from PySide6 import QtCore, QtGui
import hou

from amaze import messages
from amaze.core import debug, folders, locations
from amaze.helpers import hostos, wording
from amaze.utils import rc_calls


def reveal(path: str) -> None:
    """Show `path` in the system file browser with Houdini's `fileutils.revealFile`; never raises."""
    if not os.path.exists(path):    # the system's command fails on it without raising
        debug.refuse(messages.REVEAL_MISSING % path)
        return
    try:
        import fileutils    # ships in Houdini's python libs ▸r/show-in-file-browser-macos
        fileutils.revealFile(path)
    except Exception as exc:                             # noqa: BLE001 - the command is missing or failed
        debug.refuse(messages.REVEAL_FAILED % exc)
        return
    debug.event("file", "shown in the file browser", path=path)


def copy_files(paths) -> bool:
    """Put `paths` on the system clipboard as files, and as text one per line; False without one."""
    clipboard = QtGui.QGuiApplication.clipboard()
    paths = [path for path in paths if path]
    if clipboard is None or not paths:
        return False
    data = QtCore.QMimeData()
    data.setUrls([QtCore.QUrl.fromLocalFile(path) for path in paths])
    data.setText("\n".join(paths))
    clipboard.setMimeData(data)
    return True


def clipboard_files() -> list:
    """The paths of the local files and folders on the system clipboard, in its order."""
    clipboard = QtGui.QGuiApplication.clipboard()
    data = clipboard.mimeData() if clipboard is not None else None
    if data is None or not data.hasUrls():
        return []
    return [url.toLocalFile() for url in data.urls() if url.isLocalFile()]


class Files:
    """The File section's locations and files; the pane holds it as `files`."""

    def __init__(self, pane) -> None:
        self.pane = pane

    def hip_path_for(self, index):
        """The scene path behind a File-grid index, or '' for a row that is not a scene."""
        if index is None or not index.isValid():
            return ""
        files = self.pane.file_files_model
        if index.data(files.KindRole) != locations.KIND_HIP:
            return ""
        return index.data(files.PathRole) or ""

    def copy_paths(self, proxy_indexes) -> None:
        """Copy the selection's paths to the clipboard as Houdini paths, one per line."""
        self.copy_as_paths([proxy_index.data(self.pane.file_files_model.PathRole) or ""
                            for proxy_index in proxy_indexes])

    def copy_as_paths(self, paths) -> None:
        """Put `paths` on the clipboard as text, each spelled as Write Paths As says, one per line."""
        paths = [self.pane.drop_placement.scene_path(path)    # written as the session writes parm paths
                 for path in paths if path]
        if not paths:
            return
        QtGui.QGuiApplication.clipboard().setText("\n".join(paths))    # no dialog - the changed clipboard IS the feedback
        debug.event("file", "paths copied", count=len(paths))

    def add_location(self) -> None:
        """Register a folder for the File section; stores the path only, nothing is scanned."""
        ui = getattr(hou, "ui", None)
        path = ui.selectFile(file_type=hou.fileType.Directory) if ui else ""
        if not path:
            return
        path = hou.text.expandString(path)
        if self.pane.file_folders_model.is_location(path):
            rc_calls.warn(messages.LOCATION_ALREADY_ADDED)
            return
        self.pane.file_folders_model.add_folder(path)

    def remove_locations(self) -> list:
        """Unregister the selected location(s) once the user says Remove; the removed paths."""
        folders_model = self.pane.file_folders_model
        rows = sorted(    # top rows only: a subfolder's row number is not a location's
            i.row() for i in self.pane.sidebar.rows() if not i.parent().isValid())
        paths = [path for path in map(folders_model.registered_at, rows) if path]    # the scene row is none
        if not paths:
            return []
        ui = getattr(hou, "ui", None)
        if ui is None or ui.displayMessage(
                self._removal_question(paths),
                buttons=messages.BUTTONS_REMOVE, default_choice=1, close_choice=1,
                title=messages.TITLE_AMAZE, severity=hou.severityType.Warning) != 0:
            return []
        return [path for path in reversed(paths)    # each by its row now: the rows may differ since the question
                if folders_model.remove_folder(folders_model.row_of(path))]

    def _removal_question(self, paths) -> str:
        """Remove these locations? With what becomes of the comments, icons and favorites under them."""
        model = self.pane.file_folders_model
        shared = [path for path in paths if locations.held_by_another(model.preferences, path)]
        names, kept = (wording.and_list('"%s"' % model.display_name(path) for path in listed)
                       for listed in (paths, shared))
        if not shared:
            return messages.REMOVE_LOCATION_CONFIRM % names
        return (messages.REMOVE_SHARED_LOCATION_CONFIRM % names if len(shared) == len(paths)
                else messages.REMOVE_SOME_SHARED_CONFIRM % (names, kept))

    def locate_folder(self, folders_model, row: int) -> None:
        """Sidebar "Locate Folder...": re-point the location at top row `row` at a new folder."""
        ui = getattr(hou, "ui", None)
        location = folders_model.registered_at(row)
        path = ui.selectFile(file_type=hou.fileType.Directory) if ui and location else ""
        row = folders_model.row_of(location)    # its row now: the rows may differ since the picker opened
        if not folders_model.registered_at(row):    # the scene row, no row, or removed meanwhile
            rc_calls.warn(messages.NO_FOLDER_SELECTED_TO_RELOCATE)
            return
        if not path:
            return
        picked = hou.text.expandString(path)
        rewritten = folders_model.relocate_folder(row, picked)    # favorites moved; negative: refused
        if rewritten < 0:
            taken = (messages.LOCATION_ALREADY_ADDED if folders_model.is_location(picked)
                     else messages.LOCATION_OF_ANOTHER_USER)    # in this user's list, or not
            rc_calls.warn(taken if rewritten == folders.ALREADY_A_LOCATION
                          else messages.RELOCATE_TARGET_NOT_A_FOLDER)
            return
        if rewritten:
            debug.event("folders", "relocated", favorites=rewritten)
        row = folders_model.row_of(hostos.canonical_path_key(picked))
        if row is not None:    # None: the library refused the change
            self.pane.sidebar.show_row(folders_model.index(row, 0))    # rescan under the new path

    def locate_unreadable(self, path: str) -> None:
        """Locate in the unreachable-folder empty state: select the named folder, re-point it."""
        model = getattr(self.pane, "file_folders_model", None)
        if model is None or not path:
            return
        row = model.row_of(path)
        view_model = self.pane.sidebar.model
        if row is None or view_model is None:
            return
        self.pane.sidebar.highlight(view_model.index(row, 0))
        self.locate_folder(model, row)
        context = self.pane.active_section()
        if context is not None:
            context.reselect_sidebar_row()    # a cancelled or failed Locate moved only the highlight

    def move_files(self, folder: str) -> bool:
        """Move the ACTIVE section's selected files into `folder`; True when a move started."""
        context = self.pane.active_section()
        return bool(context is not None and context.takes_file_drops
                    and context.move_files_to(folder))
