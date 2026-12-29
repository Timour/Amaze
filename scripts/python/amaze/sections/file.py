"""The File section: registered folders and every file in them, each row by its kind."""

from __future__ import annotations

import os

import hou
from PySide6 import QtCore

from amaze import conversion, messages
from amaze.actions import files as files_actions
from amaze.conversion import pictures
from amaze.core import (debug, file_library, file_moves, grid_columns, image_preview,
                        locations, notes, scene_captures, section_list, sidebar_model)
from amaze.helpers import hostos, wording
from amaze.pane import file_imports, files as pane_files
from amaze.sections import base
from amaze.utils import rc_calls


UNDO_MOVE = (    # first in both File menus while the last move can be undone
    base.MenuEntry("Undo Move", handler="menu_undo_move", needs="always", shown="can_undo_move",
                   glyph="arrow_counter_clockwise"),
    base.SEPARATOR,
)


_JOB_SAID = {"move": "moved", "paste": "pasted", "convert": "converted"}    # for a name in use


def _file_count(count: int) -> str:
    """`1 file` or `3 files`, for the move messages."""
    return messages.MOVE_ONE_FILE if count == 1 else messages.MOVE_FILES % count


class MenuFiles(list):
    """The files a Grid menu acts on, with their `kinds`, read once as the menu opens."""

    kinds: set = frozenset()


class FolderSection(base.Section):
    """A folder list and a files model behind TextureFilterProxyModel; stack() is None."""

    last_folder_pref = ""
    restores_own_sidebar_row = True    # the folder `last_folder_pref` names
    selection_attr = ""    # what activate() points the shared grid at
    search_hint = ""    # files carry no tags or categories, so the name is all there is to match
    library_model_attrs = ("file_folders_model",)    # the folders are stored in the library's files.json ▸p/folders-follow-the-library

    def follow_models(self) -> bool:
        """The folder list's rows, and the moves of its scene row, followed."""
        if not super().follow_models():
            return False
        folders = self._p(self.sidebar_attr)
        for name, slot in (("scene_folder_changed", self._scene_moved),
                           ("scene_folder_left", self._scene_left)):
            if hasattr(folders, name):
                self.follow(folders, name, slot)
        return True

    def _scene_left(self, old: str) -> None:
        """The scene row was removed: a grid showing its folder calls `activate` again."""
        shown = self.shown_folder()
        active = self.pane.active_section() is self
        if active and shown and (shown.rstrip("/") + "/").startswith(old):
            self.activate()

    def _scene_moved(self, old: str, new: str) -> None:
        """The scene's folder moved: a grid on the scene row, or inside it, shows the new folder."""
        folders = self._shown_sidebar()
        if folders is None:
            return
        if folders.is_scene_row(sidebar_model.top_level(self.pane.sidebar.selection.currentIndex())):
            self.pane.sidebar.highlight(folders.index(folders.scene_row(), 0))
            self._browse(new, key=folders.SCENE_LABEL)

    def filter_text(self, text: str) -> None:
        proxy = self._p(self.proxy_attr)
        if proxy is not None:
            proxy.set_name_filter(text)

    def filter_favorites(self, on: bool) -> None:
        proxy = self._p(self.proxy_attr)
        if proxy is not None:
            proxy.set_favorites_only(on)

    def apply_filter(self, value) -> None:
        proxy = self._p(self.proxy_attr)
        if proxy is not None:
            proxy.set_kind_filter(value)


    def before_sidebar_shown(self) -> None:
        self._p(self.sidebar_attr).refresh_counts()    # every count is read again on entering

    def restore_sidebar_selection(self) -> None:
        """Select the remembered folder - the scene row, a location or a subfolder - else the first row."""
        pane = self.pane
        folders = self._p(self.sidebar_attr)
        last = getattr(pane.prefs, self.last_folder_pref, "")
        target_row = folders.row_of(last)
        inside = ""    # a remembered subfolder: the grid shows it, the sidebar expands to it
        if target_row is None and last:
            owner = folders.top_of(last)    # the path itself when no row holds it
            if owner.rstrip("/") != last.rstrip("/") and os.path.isdir(last):
                inside, target_row = last, folders.row_of(owner)
        if target_row is None:
            target_row = 0    # none, or a folder that is gone: the first row, `$HIP`
        if folders.rowCount() > 0:
            target_index = folders.index(target_row, 0)
            if pane.sidebar.selection is not None:
                pane.sidebar.highlight(target_index)
            if inside:
                self._browse(inside)
                pane.sidebar.reveal(inside)    # selects it once its parent folders have been read
            else:
                pane.sidebar.show_row()

    def library_switched(self) -> None:
        self.activate()    # the files model lists a folder, not the library

    _shown_key = ""    # the key of the sidebar row the grid shows: `$HIP`'s own, else its folder

    def _browse(self, path, key=None) -> None:
        """Point the files model at a folder path, remember its row's key, and persist."""
        self._shown_key = path if key is None else key
        setattr(self.pane.prefs, self.last_folder_pref, self._shown_key)
        self._p(self.files_attr).set_folder(path)
        self.pane.prefs.save()

    def select_category(self, index) -> None:
        folders = self._p(self.sidebar_attr)
        self._browse(index.data(folders.BrowseRole), self.sidebar_key(index))    # `$HIP`'s folder can change

    def shown_folder(self) -> str:
        """The folder the grid lists, "" before one is chosen."""
        files = self._p(self.files_attr)
        return files.browsing() if files is not None else ""

    def shown_sidebar_key(self) -> str:
        return self._shown_key

    def select_sidebar_key(self, key: str) -> None:
        """A rowless subfolder selects its location: until its row is read, or always if deleted."""
        folders = self._shown_sidebar()
        if not (key and folders is not None and self._has_no_row(folders, key)):
            super().select_sidebar_key(key)
            return
        if not os.path.isdir(key):    # deleted from disk: select its location row and show its files
            super().select_sidebar_key(folders.top_of(key))
            return
        self.pane.sidebar.highlight(folders.index(folders.row_of(folders.top_of(key)), 0))
        if self.shown_sidebar_key() != key:
            self._browse(key)
        self.pane.sidebar.reveal(key)

    @staticmethod
    def _has_no_row(folders, path: str) -> bool:
        """Is `path` a folder inside a top row's folder, with no row of its own?"""
        owner = folders.top_of(path)
        return (owner.rstrip("/") != path.rstrip("/") and folders.row_of(owner) is not None
                and not folders.index_of(path).isValid())

    def tile_models(self):
        return self._p(self.files_attr), self._p(self.proxy_attr)

    def selected_kinds(self, indexes) -> set:
        """Every kind in the selection: a Grid menu's own files know theirs, any other list is read."""
        return indexes.kinds if isinstance(indexes, MenuFiles) else set(self._kinds_of(indexes))

    def _kinds_of(self, indexes) -> list:
        files = self._p(self.files_attr)
        return [index.data(files.KindRole) or "" for index in indexes] if files is not None else []

    def _path_of(self, index) -> str:
        files = self._p(self.files_attr)
        if files is None or index is None or not index.isValid():
            return ""
        return str(index.data(files.PathRole) or "")

    def selection_has_importable(self, indexes, current) -> bool:
        return bool(self.selected_kinds(indexes)
                    & {locations.KIND_IMAGE, locations.KIND_GEO})

    def selection_has_scene(self, indexes, current) -> bool:
        return locations.KIND_HIP in self.selected_kinds(indexes)

    def selection_has_image(self, indexes, current) -> bool:
        return locations.KIND_IMAGE in self.selected_kinds(indexes)

    def _image_paths(self, indexes) -> list:
        """The selected image files' paths, in the selection's order."""
        files = self._p(self.files_attr)
        if files is None:
            return []
        return [self._path_of(index) for index in indexes
                if index.data(files.KindRole) == locations.KIND_IMAGE]

    def menu_convert_enabled(self, indexes, current) -> bool:
        """Any selected picture OpenImageIO reads, hoiiotool converting only those; off while a job runs."""
        return not file_moves.mover.busy() and any(
            image_preview.can_read(path) for path in self._image_paths(indexes))

    def menu_offers_preview(self, indexes, current) -> bool:
        files, rows = self._model_and_rows(indexes)    # a scene and any other file cannot re-render
        return bool(self.offers_preview_update and files is not None
                    and any(files.renders_thumbnail(row) for row in rows))

    def menu_import_enabled(self, indexes, current) -> bool:
        """An image loads onto one node parameter, so images import one at a time; geometry imports all."""
        kinds = self.selected_kinds(indexes)
        return len(indexes) == 1 or kinds == {locations.KIND_GEO}

    def menu_capture_enabled(self, indexes, current) -> bool:
        """One tile; a scene only while it is the one open, however it was opened."""
        if len(indexes) != 1:
            return False
        files = self._p(self.files_attr)
        if files is None or current is None or \
                current.data(files.KindRole) != locations.KIND_HIP:
            return True
        path = self._path_of(current)    # with another scene open, the capture would be saved under this one
        return bool(path) and path == scene_captures.current_scene_path()

    def menu_import(self, indexes, current, payload=None) -> None:
        """Import: geometry files at once by the file-import engine, an image as its double-click."""
        files = self._p(self.files_attr)
        if files is None:
            return
        if self.selected_kinds(indexes) == {locations.KIND_IMAGE}:
            self.pane.loading.click_on_row(self, current)    # `click_on_row`, the same call as a double-click on the row
            return
        self.imports.import_files([self._path_of(index) for index in indexes
                                   if index.data(files.KindRole) == locations.KIND_GEO])

    def menu_load_scene(self, indexes, current, payload=None) -> None:
        self.open_hip_scene(current)

    def menu_copy_path(self, indexes, current, payload=None) -> None:
        self.pane.files.copy_paths(indexes)

    _convert_key = pictures.FORMATS[0].key    # the Format window opens on the last one picked

    def menu_convert_image(self, indexes, current, payload=None) -> None:
        """The Format window, then each readable picture written beside itself in that format."""
        paths = self._image_paths(indexes)
        readable = [path for path in paths if image_preview.can_read(path)]
        if not readable:
            return
        unread = [messages.CONVERT_NO_READER % os.path.basename(path)
                  for path in paths if path not in readable]
        self.pane.ui.ask_format(messages.TITLE_CONVERT_IMAGE, pictures.CHOICES,
                                self._convert_key, lambda key: self._convert(readable, key, unread))

    def _convert(self, paths, key, notices) -> None:
        """Convert `paths` to the format `key` on the move worker; names in use are asked once."""
        fmt = pictures.by_key(key)
        if fmt is None or self._engine_busy():    # a job begun while the Format window was open
            return
        self._convert_key = key

        def write(source, part, stopped) -> None:
            conversion.convert_one(conversion.PICTURE, conversion.Item(source, conversion.FILE, source),
                                   key, {"path": part}, stopped)
        pairs = [(path, pictures.destination(path, fmt)) for path in paths]
        asked = self._asked(pairs, [pair for pair in pairs if os.path.lexists(pair[1])])
        if asked is not None:    # the picture's own name, an EXR made mipmapped, is asked about too
            pairs, answer = asked
            self._start_job(pairs, "convert", fmt.label, notices,
                            replace=answer == "overwrite", write=write)

    def menu_reveal(self, indexes, current, payload=None) -> None:
        path = self._path_of(current)
        if not path:
            return
        try:
            pane_files.reveal(path)
        except Exception as exc:                         # noqa: BLE001
            debug.event("file", "reveal failed", error=str(exc))

    def menu_new_enabled(self, indexes, current) -> bool:
        """New Folder and Save Scene act on the folder shown: none while no folder is shown."""
        return bool(self.shown_folder())

    def _ask_new_name(self, title: str, make) -> None:
        """`make(folder shown, typed name)`, its refusal shown; a cancel or a cleared field makes nothing."""
        folder = self.shown_folder()
        if not folder:
            return

        def typed(name):
            name = (name or "").strip()
            refusal = make(folder, name) if name else ""
            if refusal:
                debug.refuse(refusal)
            elif name:
                self.refresh_shown()
        self.pane.ui.ask_name(title, "", typed)

    def menu_new_folder(self, indexes, current, payload=None) -> None:
        self._ask_new_name("New Folder", file_library.make_folder)

    def menu_save_scene(self, indexes, current, payload=None) -> None:
        """Save As of the open scene into the folder shown; the file becomes the open scene."""
        self._ask_new_name("Save Scene", files_actions.save_scene_as)

    offers_image_view = True    # an image file's picture in the grid's area

    def image_path(self, index) -> str:
        """The row's image file when OpenImageIO reads it, the rule its tile picture follows; else ""."""
        files = self._p(self.files_attr)
        if files is None or index is None or index.data(files.KindRole) != locations.KIND_IMAGE:
            return ""    # a folder named `x.png` is still a folder
        path = self._path_of(index)
        return path if image_preview.can_read(path) else ""

    offers_refresh = True    # another program can save into the folder shown

    def refresh_shown(self) -> None:
        """The grid lists the folder again; the sidebar re-reads it, so a new subfolder gets its row."""
        folders, files = self._p(self.sidebar_attr), self._p(self.files_attr)
        if files is not None:
            files.refresh_current_folder()
        if folders is not None:
            folders.refresh_counts()

    takes_file_drops = True    # ▸r/cross-volume-move
    _last_move = ()    # (source, destination) per file of the last move, until it is undone
    _last_trashed = False    # that move was Move To Trash: its undo restores from the trash
    _last_library = ""    # the library that move was made in, which holds the moved files' data

    def accepts_file_drop(self, index) -> bool:
        """Every sidebar row and every folder tile: each shows a folder."""
        return bool(self.drop_folder(index))

    def drop_folder(self, index) -> str:
        """The folder a sidebar row or a folder tile shows; "" for a file, and with no row."""
        if index is None or not index.isValid():
            return ""
        if self._is_tile(index):
            return self.tile_folder(index)
        folders = self._p(self.sidebar_attr)
        return str(index.data(folders.BrowseRole) or "") if folders is not None else ""

    def _is_tile(self, index) -> bool:
        """A row of the grid's, not of the sidebar's: the two models' role numbers differ."""
        return index.model() in (self._p(self.files_attr), self._p(self.proxy_attr))

    def tile_folder(self, index) -> str:
        """The folder a grid row is; "" for a file."""
        files = self._p(self.files_attr)
        if files is None or index is None or index.data(files.KindRole) != locations.KIND_FOLDER:
            return ""
        return self._path_of(index)

    def double_click(self, index) -> None:
        """A folder tile goes into its folder, as a click on its sidebar row; a file does its kind's."""
        folder = self.tile_folder(index)
        if not folder:
            super().double_click(index)
            return
        self._browse(folder)
        self.pane.sidebar.reveal(folder)    # its row selected once read, the tree opened down to it

    def tile_menu(self, indexes, current) -> tuple:
        """A folder tile's menu is its sidebar row's, on that folder; the grid's menu takes the files."""
        if self.tile_folder(current):
            return self.SIDEBAR_MENU, [current], current
        kinds = self._kinds_of(indexes)    # read once: the files kept, and the kinds the menu's rows ask for
        files = MenuFiles(index for index, kind in zip(indexes, kinds) if kind != locations.KIND_FOLDER)
        files.kinds = {kind for kind in kinds if kind != locations.KIND_FOLDER}
        return self.GRID_MENU, files, current

    def move_files_to(self, folder: str) -> bool:
        """Move the grid's selected files into `folder`, on a worker; True when a move started."""
        selection = self._p(self.selection_attr)
        paths = [self._path_of(index) for index in    # a selected folder stays where it is
                 (grid_columns.selected_rows(selection) if selection is not None else ())
                 if not self.tile_folder(index)]
        pairs, kept = file_moves.targets(paths, folder, scene_captures.current_scene_path())
        return self._start_moves(pairs, kept, self._folder_name(folder))

    def menu_trash_enabled(self, indexes, current) -> bool:
        return bool(indexes) and not file_moves.mover.busy()

    def menu_trash(self, indexes, current, payload=None) -> None:
        """The selected files to the system's trash, on the move worker; Undo Move brings them back."""
        going, kept = file_moves.leave_scene([self._path_of(index) for index in indexes],
                                             scene_captures.current_scene_path())
        self._start_moves([(path, "") for path in going], kept,
                          messages.TRASH_WINDOWS if hostos.is_windows() else messages.TRASH,
                          trashing=True)

    def _start_moves(self, pairs, kept, name: str, **start) -> bool:
        """A move of `pairs` into `name` started; the open scene, `kept`, named on the status line."""
        notices = [messages.MOVE_OPEN_SCENE % os.path.basename(path) for path in kept]
        if not pairs:
            if notices:
                debug.refuse(" ".join(notices))
            return False
        return self._start_job(pairs, "move", name, notices, **start)

    def can_undo_move(self, indexes, current) -> bool:
        """A last move, made in the library open now: its undo re-keys the files' data there."""
        return bool(self._last_move and self._last_library == self.pane.prefs.dir
                    and not file_moves.mover.busy())

    def menu_undo_move(self, indexes, current, payload=None) -> None:
        """The last move's files back where they were; the open scene's move stays to undo later."""
        if not self.can_undo_move(indexes, current):
            return
        pairs, kept = file_moves.back(self._last_move, scene_captures.current_scene_path())
        self._last_move = tuple(kept)
        self._start_moves(pairs, [dest for _source, dest in kept],
                          self._folder_name(os.path.dirname(pairs[0][1])) if pairs else "",
                          undo=True, restoring=self._last_trashed)

    def menu_copy(self, indexes, current, payload=None) -> None:
        """The selected files go on the system clipboard, as files."""
        paths = [self._path_of(index) for index in indexes]
        if pane_files.copy_files(paths):
            debug.event("file", "files copied", count=len([path for path in paths if path]))

    def menu_paste_enabled(self, indexes, current) -> bool:
        """A folder is shown, the clipboard holds a file, and no move or paste is running."""
        return bool(self.shown_folder() and self._clipboard(folders=False)
                    and not file_moves.mover.busy())

    def menu_paste(self, indexes, current, payload=None) -> None:
        """The clipboard's files into the folder shown: the grid pastes what it shows."""
        self._paste(self._clipboard(folders=False), self.shown_folder())

    def can_paste_folder(self, indexes, current) -> bool:
        """A row with a folder, the clipboard holds a folder, and no move or paste is running."""
        return bool(self.drop_folder(current) and self._clipboard(folders=True)
                    and not file_moves.mover.busy())

    def menu_paste_folder(self, indexes, current, payload=None) -> None:
        """The clipboard's folders into the row's folder: the sidebar pastes what it shows."""
        self._paste(self._clipboard(folders=True), self.drop_folder(current))

    @staticmethod
    def _clipboard(folders: bool) -> list:
        """The clipboard's folders, or its files, as normalized paths; never a drive, which has no name."""
        paths = [os.path.normpath(path) for path in pane_files.clipboard_files()]
        return [path for path in paths if os.path.basename(path) and os.path.isdir(path) == folders]

    def _paste(self, paths, folder: str) -> None:
        """Copy `paths` into `folder` on the move worker; names in use are asked about once."""
        if not folder or not paths or self._engine_busy():
            return
        pairs = [(path, os.path.join(folder, os.path.basename(path))) for path in paths]
        asked = self._asked(pairs, [pair for pair in pairs if os.path.lexists(pair[1])
                                    and not file_moves.same_file(*pair)])
        if asked is not None:
            pairs, answer = asked
            self._start_job(pairs, "paste", self._folder_name(folder),
                            copying=True, replace=answer == "overwrite")

    def _asked(self, pairs, taken):
        """(pairs to do, answer) once `taken` is asked about; None for Cancel or nothing left."""
        answer = self._ask_overwrite(taken) if taken else "skip"
        if answer == "cancel":
            return None
        if answer == "skip":    # a folder of a taken name is still merged, keeping its files
            pairs = [pair for pair in pairs if pair not in taken or os.path.isdir(pair[0])]
        return (pairs, answer) if pairs else None

    def _ask_overwrite(self, taken) -> str:
        """`overwrite`, `skip` or `cancel` for the names already in the folder; `skip` without a UI."""
        ui = getattr(hou, "ui", None)
        if ui is None:
            return "skip"
        lines = self._name_in_use_lines(taken, "asked")
        if any(os.path.isdir(source) for source, _dest in taken):
            lines.append(messages.PASTE_MERGE)
        choice = ui.displayMessage(
            " ".join(lines), buttons=messages.BUTTONS_OVERWRITE_OR_SKIP,
            default_choice=1, close_choice=2,
            title=messages.TITLE_AMAZE, severity=hou.severityType.Warning)
        return ("overwrite", "skip", "cancel")[choice]

    def _engine_busy(self) -> bool:
        """Whether the move worker runs a job, said on the status line: it runs one at a time."""
        busy = file_moves.mover.busy()
        if busy:
            debug.refuse(messages.MOVE_BUSY)
        return busy

    def _start_job(self, pairs, kind: str, name: str, notices=(), undo=False, **start) -> bool:
        """A move, paste or convert on the move worker, True when it started; `name` ends its lines."""
        if self._engine_busy():    # the running job's record stays its own
            return False
        self._move_job = {"count": len(pairs), "name": name, "notices": list(notices),
                          "undo": undo, "percent": -1, "kind": kind,
                          "trashed": bool(start.get("trashing")), "library": self.pane.prefs.dir}
        return file_moves.mover.start(pairs, self.pane.prefs, self._move_progress,
                                      self._move_finished, **start)

    def _move_progress(self, done, total) -> None:
        """A copy's progress on the status line, once per whole percent."""
        job = self._move_job
        percent = int(done * 100 / total) if total else 100
        if percent != job["percent"]:
            job["percent"] = percent
            name, kind = job["name"], job["kind"]
            count = _file_count(job["count"])    # a paste's is known only once its folders are read
            debug.status(
                messages.PASTE_PROGRESS % (name, percent) if kind == "paste"
                else messages.CONVERT_PROGRESS % (count, name, percent) if kind == "convert"
                else messages.MOVE_PROGRESS % (count, name, percent))

    def _move_finished(self, result) -> None:
        """Refresh the models, offer Undo after a move, and show the result on one line."""
        job = self._move_job
        self.refresh_shown()
        kind, name = job["kind"], job["name"]
        if kind == "move" and result.moved and not job["undo"]:    # any other job keeps what is undoable
            self._last_move, self._last_trashed = tuple(result.moved), job["trashed"]
            self._last_library = job["library"]    # the one whose data an undo re-keys
        lines = list(job["notices"])
        if result.moved:
            count = _file_count(len(result.moved))
            lines.insert(0, messages.MOVE_BACK % count if job["undo"]
                         else messages.PASTE_DONE % (count, name) if kind == "paste"
                         else messages.CONVERT_DONE % (count, name) if kind == "convert"
                         else messages.MOVE_DONE % (count, name))
        lines += self._name_in_use_lines(result.skipped, _JOB_SAID[kind])
        for source, why in result.failed:
            file = os.path.basename(source)
            lines.append(messages.PASTE_FAILED % (file, why) if kind == "paste"
                         else messages.CONVERT_FAILED % (file, why) if kind == "convert"
                         else messages.MOVE_FAILED % (file, why))
        if job["notices"] or result.skipped or result.failed:
            debug.refuse(" ".join(lines))
        elif lines:
            debug.status(" ".join(lines))

    def _name_in_use_lines(self, skipped, said="moved") -> list:
        """One sentence per folder with names in use: `moved`, `pasted`, `converted` or `asked`."""
        by_folder = {}
        for _source, dest in skipped:
            by_folder.setdefault(os.path.dirname(dest), []).append(os.path.basename(dest))
        lines = []
        for folder, names in by_folder.items():
            shown = names[:3] + ([messages.MOVE_MORE % (len(names) - 3)] if len(names) > 3 else [])
            listed, name = wording.and_list(shown), self._folder_name(folder)
            one, many = {
                "moved": (messages.MOVE_TAKEN % (listed, name),
                          messages.MOVE_TAKEN_MANY % (listed, name)),
                "pasted": (messages.PASTE_TAKEN % (listed, name),
                           messages.PASTE_TAKEN_MANY % (listed, name)),
                "converted": (messages.CONVERT_TAKEN % (listed, name),
                              messages.CONVERT_TAKEN_MANY % (listed, name)),
                "asked": (messages.PASTE_ASK % (listed, name),
                          messages.PASTE_ASK_MANY % (listed, name)),
            }[said]
            lines.append(one if len(names) == 1 else many)
        return lines

    def _folder_name(self, folder: str) -> str:
        """A folder as the sidebar names it, else its own name."""
        folders = self._p(self.sidebar_attr)
        index = folders.index_of(folder) if folders is not None else QtCore.QModelIndex()
        shown = index.data() if index.isValid() else ""
        return str(shown or os.path.basename(folder.rstrip("/\\")) or folder)

    def location_key(self, index) -> str:
        """The registered location on this row, by its path; "" on the scene row, a subfolder, a tile."""
        folders = self._p(self.sidebar_attr)
        if folders is None or index is None or not index.isValid() or self._is_tile(index):
            return ""
        return str(index.data(folders.PathRole) or "")

    def colour_key(self, index) -> str:
        return self.location_key(index)    # a colour belongs to a location, never to a subfolder

    def repaint_grid_colours(self) -> None:
        files = self._p(self.files_attr)
        if files is not None and files.rowCount():    # every tile from that location repaints, role-scoped
            files.colours_changed()    # drop the colour cache before the repaint
            files.dataChanged.emit(
                files.index(0, 0), files.index(files.rowCount() - 1, 0),
                [files.CategoryColorRole])

    offers_preview_update = True

    def update_preview(self, indexes) -> None:
        files, rows = self._model_and_rows(indexes)    # ONE batch: images re-convert, scenes re-read
        said = files.rerender_thumbnails(rows) if rows else ""
        if said:
            rc_calls.warn(said)

    def comment_subject(self, index):
        model, proxy = self.tile_models()    # a row here is a file, keyed by its path
        if model is None or proxy is None:
            return None
        source = proxy.mapToSource(index)
        if not source.isValid():
            return None
        path = model.file_key(source.row())
        if not path:
            return None
        return base.CommentSubject(
            key=notes.note_key(self.key, path),
            name=source.data(QtCore.Qt.ItemDataRole.DisplayRole) or "",
            type=source.data(model.FormatRole) or "",
            row=QtCore.QPersistentModelIndex(source),
        )


class FileSection(FolderSection):
    """One folder list, every file shown, each row handled by its kind. ▸o/section-api"""

    key = "file"
    label = section_list.label(key)
    filter_tooltip = "Show one kind of file."
    empty_noun = "file"

    def __init__(self, pane) -> None:
        super().__init__(pane)
        self.imports = file_imports.FileImports(pane)    # what a file becomes in the scene

    FILTER_CHOICES = (  # the known kinds, in the order kind_for tests them; KIND_OTHER has no entry
        base.FilterEntry("Images", "Images", locations.KIND_IMAGE, base.Glyph("image")),
        base.FilterEntry("Geometry", "Geometry", locations.KIND_GEO, base.Glyph("cube")),
        base.FilterEntry("Hip", "Hip", locations.KIND_HIP, base.Glyph("file")),
    )

    GRID_MENU = UNDO_MOVE + (  # the selection's KINDS decide the actions
        base.MenuEntry("New Folder", handler="menu_new_folder", needs="menu_new_enabled",
                       opens="ask_name", glyph="folder"),
        base.SEPARATOR,
        base.MenuEntry("Copy", handler="menu_copy", glyph="copy"),
        base.MenuEntry("Paste", handler="menu_paste", needs="menu_paste_enabled",
                       glyph="arrow_bend_right_down"),
        base.MenuEntry("Move To Trash", handler="menu_trash", needs="menu_trash_enabled",
                       glyph="trash"),
        base.SEPARATOR,
        base.MenuEntry("Open Scene", handler="menu_load_scene", needs="one",
                       shown="selection_has_scene", glyph="files"),
        base.MenuEntry("Save Scene Here", handler="menu_save_scene", needs="menu_new_enabled",
                       opens="ask_name", glyph="folder_open"),
        base.SEPARATOR,
        base.MenuEntry("Import", handler="menu_import", needs="menu_import_enabled",
                       shown="selection_has_importable", glyph="upload_simple"),
        base.MenuEntry("Copy Path", handler="menu_copy_path", glyph="path"),
        base.MenuEntry("Convert Image", handler="menu_convert_image", needs="menu_convert_enabled",
                       shown="selection_has_image", opens="ask_format", glyph="device_rotate"),
        base.SEPARATOR,
        base.MenuEntry("Show Location", handler="menu_reveal", needs="one", glyph="folders"),
        base.SEPARATOR,
    ) + base.GRID_MENU_TAIL

    _PATH_ONLY = base.DropRule(on_node="drop_file_path_on_node", node_takes="node_takes_file",    # per row kind: every kind sets its path on a node; a drop off any node differs
                          click_resolve="click_copy_path", native_drag="file_path_drag")
    DROP_BY_KIND = {
        locations.KIND_IMAGE: base.DropRule(
            on_node="drop_file_path_on_node", node_takes="node_takes_file",
            on_space="create_image_node_in",
            click_on_node="drop_file_path_on_node",
            holder_node_type="image_holder_node_type",    # the drag preview and the creation read it
            native_drag="file_path_drag"),
        locations.KIND_GEO: base.DropRule(
            on_node="drop_file_path_on_node", node_takes="node_takes_file",
            resolve="drop_geo_at_release",
            holder_node_type="geo_holder_node_type",    # "" over a network the file goes past to /obj
            click_resolve="click_import_geo",    # a selected node is no target: Import's engine ▸r/houdini-geo-import
            native_drag="file_path_drag"),
        locations.KIND_HIP: base.DropRule(
            on_node="drop_file_path_on_node", node_takes="node_takes_file",
            click_resolve="click_open_hip",
            native_drag="file_path_drag"),
        locations.KIND_OTHER: _PATH_ONLY,
        "": _PATH_ONLY,
    }

    exports_selection = True

    def export_package_to(self, indexes, path: str) -> int:    # the File version: each selected file is packaged whole under its kind
        items = []
        from amaze.core import packages
        for index in indexes:
            if index is None or not index.isValid() or self.tile_folder(index):    # files alone
                continue
            source = index.data(file_library.FileFiles.PathRole)
            if not source:
                continue
            kind = (index.data(file_library.FileFiles.KindRole)
                    or file_library.kind_for(os.path.basename(source)))
            items.append(packages.collect_file(source, kind))
        return packages.write_package(path, items)

    def click_import_geo(self, index) -> bool:
        self.imports.import_files([self._path_of(index)])
        return True

    def drop_geo_at_release(self, index: QtCore.QModelIndex) -> bool:
        """Import dropped geometry into the network under the cursor; quietly False if none."""
        path = self._path_of(index)
        return bool(path) and self.imports.drop(path)

    def click_open_hip(self, index) -> bool:
        self.open_hip_scene(index)
        return True

    def open_hip_scene(self, index) -> None:
        """Open a scene file from the grid; Houdini's own save prompt handles unsaved changes."""
        path = self.pane.files.hip_path_for(index)
        if not path:
            return
        if not os.path.isfile(path):
            debug.refuse(debug.Damage(messages.SCENE_FILE_MISSING % path))    # ▸p/refuse-vs-alert
            debug.event("hip", "scene missing", file=path)
            return
        try:
            hou.hipFile.load(path, suppress_save_prompt=False,
                             ignore_load_warnings=False)
        except hou.LoadWarning as warn:    # a scene that loads with warnings is still open
            debug.event("hip", "opened with warnings", file=path,
                        warning=str(warn)[:400])
        except Exception as exc:                         # noqa: BLE001
            debug.refuse(debug.Damage(messages.SCENE_OPEN_FAILED % (path, exc)))
            debug.event("hip", "open failed", file=path, error=str(exc))
            return
        debug.event("hip", "scene opened", file=path)

    def drop_file_path_on_node(self, index, node) -> bool:
        """A File row dropped on a node sets its first file parameter; False if it has none."""
        path = self._path_of(index)
        return bool(path) and self.imports.onto_node(path, node)

    def node_takes_file(self, index, node) -> bool:
        """Whether a File row dropped on `node` has a parameter there to set."""
        path = self._path_of(index)
        return bool(path) and self.imports.parm_on_node(path, node) is not None

    def file_path_drag(self, index, _pane_tab, pane_kind):
        """Over a Parameters pane: the path per Write Paths As as text, no URL. ▸r/drag-file-url"""
        path = index.data(self.pane.file_files_model.PathRole) if pane_kind == hou.paneTabType.Parm else ""
        if not path:
            return None
        mime_data = QtCore.QMimeData()
        mime_data.setText(self.pane.drop_placement.scene_path(path))
        return mime_data, QtCore.Qt.DropAction.CopyAction

    @staticmethod
    def image_holder_node_type(index, dest) -> str:
        """The node an image makes on network space, as the file import says."""
        return file_imports.image_node_type(dest)

    def geo_holder_node_type(self, index, dest) -> str:
        """The node a geometry file dropped on space of `dest` makes there, by the import's own table."""
        return self.imports.made_type(self._path_of(index), dest)

    def create_image_node_in(self, index, dest, position=None) -> bool:
        """Create the image holder node set to the file's path, where the network can contain one."""
        path = self._path_of(index)
        return bool(path) and self.imports.image_into(
            path, dest, base.holder_node_type(self, index, dest), position)

    def click_copy_path(self, index) -> bool:
        """Copy the path: the only click action for a file of unknown kind."""
        self.pane.files.copy_paths([index])
        return True

    SIDEBAR_MENU = UNDO_MOVE + (  # per-location entries need a location row: `$HIP` and subfolders are none
        base.MenuEntry("Add Location", handler="menu_add_location", needs="always",
                  glyph="stack_plus"),
        base.MenuEntry("Locate", handler="menu_locate_location",
                  needs="on_a_location", glyph="magnifying_glass"),
        base.MenuEntry("Rename", handler="menu_rename_location", needs="on_a_location",
                  opens="ask_name", glyph="textbox"),
        base.MenuEntry("Set to Default", handler="menu_default_location_name",
                  needs="named_location", glyph="arrow_u_up_left"),    # greyed with no name set
        base.MenuEntry("Remove", handler="menu_remove_location",
                  needs="on_a_location", glyph="backspace"),
        base.SEPARATOR,
        base.MenuEntry("Copy Folder", handler="menu_copy_folder", needs="on_a_folder",
                  glyph="copy"),
        base.MenuEntry("Paste Folder", handler="menu_paste_folder", needs="can_paste_folder",
                  glyph="arrow_bend_right_down"),
        base.SEPARATOR,
        base.MenuEntry("Copy Path", handler="menu_copy_folder_path", needs="on_a_folder",
                  glyph="cursor_text"),
        base.SEPARATOR,
        base.MenuEntry("Show Location", handler="menu_reveal_folder", needs="on_a_folder",
                  glyph="folders"),
        base.SEPARATOR,
        base.MenuEntry("Sort by name", handler="menu_sort_locations",
                  needs="always", glyph="sort_ascending"),
        base.SEPARATOR,
        base.MenuEntry("Label", handler="menu_label_colour", children="label_colours",
                  needs="on_a_location", glyph="tag"),
    )

    def menu_sort_locations(self, indexes, current, payload=None) -> None:
        """Sort by name, once: the locations below the scene row, from any row clicked."""
        folders = self._p(self.sidebar_attr)
        if folders is None:
            return
        shown = self.shown_sidebar_key()    # the grid's row: a right press moved only the sidebar
        if not folders.sort_folders():    # a model reset, which clears the sidebar's selection
            return
        folders.commit_order()    # one write, as on a drag's release
        self.select_sidebar_key(shown)

    def on_a_location(self, indexes, current) -> bool:
        return bool(self.location_key(current))

    def on_a_folder(self, indexes, current) -> bool:
        """A row, not the space below the rows: each row shows a folder."""
        return bool(self.drop_folder(current))

    def menu_copy_folder_path(self, indexes, current, payload=None) -> None:
        """The row's folder path on the clipboard as text, as the grid's Copy Path writes a file's."""
        folder = self.drop_folder(current)
        if folder:
            self.pane.files.copy_as_paths([os.path.normpath(folder)])

    def menu_reveal_folder(self, indexes, current, payload=None) -> None:
        """The row's folder in Finder or Explorer, as the grid's Show Location shows a file."""
        folder = self.drop_folder(current)
        if folder:
            pane_files.reveal(os.path.normpath(folder))

    def menu_copy_folder(self, indexes, current, payload=None) -> None:
        """The row's folder goes on the system clipboard, as Copy puts files there."""
        folder = self.drop_folder(current)
        if folder and pane_files.copy_files([os.path.normpath(folder)]):
            debug.event("file", "folder copied")

    def named_location(self, indexes, current) -> bool:
        """A location with a name of its own, which Set to Default clears."""
        path = self.location_key(current)
        return bool(path and self.pane.prefs.file_folder_names.get(path))

    def menu_default_location_name(self, indexes, current, payload=None) -> None:
        """Back to the folder's own name."""
        path = self.location_key(current)
        if path:
            self._name_location(path, "")

    def menu_rename_location(self, indexes, current, payload=None) -> None:
        path = self.location_key(current)
        if not path:
            return
        prefs = self.pane.prefs
        self.pane.ui.ask_name(
            "Rename Location", prefs.file_folder_names.get(path)
            or os.path.basename(path.rstrip("/\\")),    # the field starts with the name, never the path
            lambda name: name is not None and self._name_location(path, name))

    def _name_location(self, path: str, name: str) -> None:
        """Show the location at `path` as `name`; "" goes back to its folder's own name."""
        self.pane.prefs.set_file_folder_name(path, name)
        self._p(self.sidebar_attr).apply_refresh()

    def menu_add_location(self, indexes, current, payload=None) -> None:
        self.pane.files.add_location()

    def menu_remove_location(self, indexes, current, payload=None) -> None:
        self.reselect_after_removal(self.pane.files.remove_locations())

    def menu_locate_location(self, indexes, current, payload=None) -> None:
        if self.location_key(current):    # the row the menu opened on, as Rename
            self.pane.files.locate_folder(self._p(self.sidebar_attr), current.row())

    proxy_attr = "file_sorted_model"
    selection_attr = "file_selection_model"
    tile_badges = ("favourite",)
    list_columns = ("name", "type", "favorite", "open", "comments")
    sidebar_attr = "file_folders_model"
    files_attr = "file_files_model"
    last_folder_pref = "last_file_folder"
