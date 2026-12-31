"""The File section: registered folders and every file in them, each row by its kind."""

from __future__ import annotations

import os

import hou
from PySide6 import QtCore

from amaze import conversion, messages
from amaze.actions import files as files_actions
from amaze.conversion import pictures
from amaze.core import (debug, file_library, file_moves, grid_columns, image_preview, library_files,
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


def _counted(sources, folders=()) -> str:
    """`3 files`, `1 folder` or `3 files and 1 folder`, for the move messages."""
    inside = sum(source in folders for source in sources)
    counts = ((len(sources) - inside, "file"), (inside, "folder"))
    return wording.and_list(wording.count(count, noun) for count, noun in counts if count)


class MenuRows(list):
    """The rows a Grid menu acts on, with their files' `kinds`, read once as the menu opens."""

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
        """Every kind of file selected, a folder being none: a Grid menu's own rows know theirs."""
        if isinstance(indexes, MenuRows):
            return indexes.kinds
        files = self._p(self.files_attr)
        rows = indexes if files is not None else ()
        return {index.data(files.KindRole) or "" for index in rows} - {locations.KIND_FOLDER}

    def offers_picture(self, indexes, current) -> bool:
        return not indexes or bool(self.selected_kinds(indexes))    # a folder has no picture of its own

    def menu_customize(self, indexes, current, payload=None) -> None:
        super().menu_customize([index for index in indexes if not self.tile_folder(index)], current)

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

    def _menu_paths(self, indexes, current) -> list:
        """What a menu acts on: the grid's selected files and folders, or the sidebar row's folder."""
        paths = ([self._path_of(index) for index in indexes] if self._is_tile(current)
                 else [self.drop_folder(current)])
        return [os.path.normpath(path) for path in paths if path]

    def menu_copy_path(self, indexes, current, payload=None) -> None:
        self.pane.files.copy_as_paths(self._menu_paths(indexes, current))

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
        """The file or folder the menu opened on, in Finder or Explorer."""
        for path in self._menu_paths([current], current):
            pane_files.reveal(path)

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
    _last_move = ()    # (source, destination) per file or folder of the last move, until it is undone
    _last_job = {}    # that move's `_move_job`: a rename, or Move To Trash, and the library it was made in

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
        return index is not None and index.model() in (self._p(self.files_attr), self._p(self.proxy_attr))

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
        """One menu for files and folders, on all that is selected."""
        rows = MenuRows(indexes)
        rows.kinds = self.selected_kinds(indexes)
        return self.GRID_MENU, rows, current

    def _is_scene_row(self, index) -> bool:
        """The sidebar's `$HIP` row, never a tile."""
        folders = self._p(self.sidebar_attr)
        return folders is not None and not self._is_tile(index) and folders.is_scene_row(index)

    def folder_on_disk(self, index) -> str:
        """The folder of a subfolder's row or a tile, dragged and trashed as files are; "" for any other."""
        folder, folders = self.drop_folder(index), self._p(self.sidebar_attr)
        if not folder or self._is_scene_row(index) or folders is None or folders.is_location(folder):
            return ""    # a location is only sorted and removed
        return os.path.normpath(folder)

    def drags_row(self, index) -> bool:
        return not self.tile_folder(index) or bool(self.folder_on_disk(index))

    def move_files_to(self, folder: str, paths=()) -> bool:
        """Move `paths`, else the grid's selection, into `folder`, on a worker; True when a move started."""
        selection = self._p(self.selection_attr)
        paths = paths or [self._path_of(index) for index in
                          (grid_columns.selected_rows(selection) if selection is not None else ())
                          if self.drags_row(index)]
        pairs, kept = file_moves.targets(paths, folder, scene_captures.current_scene_path())
        return self._start_moves(pairs, kept, self._folder_name(folder))

    def menu_trash_enabled(self, indexes, current) -> bool:
        return bool(indexes) and not file_moves.mover.busy()

    def menu_trash(self, indexes, current, payload=None) -> None:
        """What the menu acts on, to the system's trash; Undo Move brings it back."""
        going, stays = [], []
        for path in self._menu_paths(indexes, current):
            said = self._location_keeps(path)
            (stays if said else going).append(said or path)
        going, kept = file_moves.leave_scene(going, scene_captures.current_scene_path())
        self._start_moves([(path, "") for path in going], kept,
                          messages.TRASH_WINDOWS if hostos.is_windows() else messages.TRASH,
                          stays=stays, trashing=True)

    def _location_keeps(self, path: str) -> str:
        """Why `path` stays for a location, whose row would lose its folder; "" when it may go."""
        inner = locations.location_in(self.pane.prefs, path) if os.path.isdir(path) else ""
        if not inner:
            return ""
        name = os.path.basename(path)
        return (messages.FOLDER_IS_LOCATION % name if file_moves.same_file(inner, path)
                else messages.FOLDER_HOLDS % (name, messages.HOLDS_LOCATION % self._folder_name(inner)))

    def can_rename(self, indexes, current) -> bool:
        """One file or folder, not `$HIP`'s, which holds the open scene, nor a drive, which has no name."""
        paths = self._menu_paths(indexes, current)
        return bool(len(paths) == 1 and os.path.basename(paths[0])
                    and not self._is_scene_row(current) and not file_moves.mover.busy())

    def menu_rename(self, indexes, current, payload=None) -> None:
        """A new name asked for; a file's ending is not in the field and is kept."""
        path, = self._menu_paths([current], current)
        name, folder = os.path.basename(path), self.drop_folder(current)
        asked = name if folder else file_library.name_and_format(name)[0]
        self.pane.ui.ask_name("Rename Folder" if folder else "Rename File", asked,
                              lambda typed: self._rename(path, (typed or "").strip(), name[len(asked):]))

    def _rename(self, path: str, name: str, ending: str) -> None:
        """`path` gets the name `name` on disk, a move of its own; Undo Move gives the old one back."""
        if not name.lower().endswith(ending.lower()):
            name = name and name + ending
        if name in ("", os.path.basename(path)):
            return
        refusal = file_library.new_name_refusal(name)
        if refusal:
            debug.refuse(refusal)
            return
        going, kept = file_moves.leave_scene([path], scene_captures.current_scene_path())
        self._start_moves([(each, os.path.join(os.path.dirname(each), name)) for each in going], kept,
                          name, "rename")

    def _start_moves(self, pairs, kept, name: str, kind: str = "move", stays=(), **start) -> bool:
        """A move of `pairs` into `name` started; `stays` and `kept`, for the scene, on the status line."""
        notices = list(stays) + [
            messages.FOLDER_HOLDS % (os.path.basename(path), messages.HOLDS_SCENE)
            if os.path.isdir(path) else messages.MOVE_OPEN_SCENE % os.path.basename(path) for path in kept]
        folders = {source for source, _dest in pairs if os.path.isdir(source)}
        staying = {folder: said for folder, said in ((each, self._library_keeps(each)) for each in folders) if said}
        notices += staying.values()
        pairs = [pair for pair in pairs if pair[0] not in staying]
        if not pairs:
            if notices:
                debug.refuse(" ".join(notices))
            return False
        return self._start_job(pairs, kind, name, notices, folders=folders, **start)

    def _library_keeps(self, folder: str) -> str:
        """Why `folder` stays for the open library: it holds it, or is one of its own; "" when it may go."""
        library, name = self.pane.prefs.dir, os.path.basename(folder)
        if not library:
            return ""
        if file_moves.holds(folder, library):
            return messages.FOLDER_HOLDS % (name, messages.HOLDS_LIBRARY)
        imported = os.path.join(library, library_files.IMPORT_FOLDER)    # what is in there is the user's
        own = file_moves.holds(library, folder) and (
            file_moves.same_file(imported, folder) or not file_moves.holds(imported, folder))
        return messages.FOLDER_OF_LIBRARY % name if own else ""

    def can_undo_move(self, indexes, current) -> bool:
        """A last move, made in the library open now: its undo re-keys the files' data there."""
        return bool(self._last_move and self._last_job.get("library") == self.pane.prefs.dir
                    and not file_moves.mover.busy())

    def menu_undo_move(self, indexes, current, payload=None) -> None:
        """The last move's files back where they were; what cannot go back now can be undone later."""
        if not self.can_undo_move(indexes, current):
            return
        pairs, kept = file_moves.back(self._last_move, scene_captures.current_scene_path())
        kind = self._last_job["kind"]
        to = (pairs[0][1] if kind == "rename" else os.path.dirname(pairs[0][1])) if pairs else ""
        self._start_moves(pairs, [dest for _source, dest in kept], self._folder_name(to), kind,
                          undo=True, restoring=self._last_job["trashed"])

    def menu_copy(self, indexes, current, payload=None) -> None:
        """What the menu acts on goes on the system clipboard."""
        paths = self._menu_paths(indexes, current)
        if pane_files.copy_files(paths):
            debug.event("file", "copied", count=len(paths))

    def _paste_folder(self, current) -> str:
        """Where Paste copies to: the row's or folder tile's folder; over the files, the one shown."""
        on_files = current is None or self._is_tile(current) and not self.tile_folder(current)
        return self.shown_folder() if on_files else self.drop_folder(current)

    def can_paste(self, indexes, current) -> bool:
        """A folder to paste into, a file or folder on the clipboard, and no move or paste running."""
        return bool(self._paste_folder(current) and self._clipboard() and not file_moves.mover.busy())

    def menu_paste(self, indexes, current, payload=None) -> None:
        """The clipboard's files and folders into the folder clicked, or into the one shown."""
        self._paste(self._clipboard(), self._paste_folder(current))

    @staticmethod
    def _clipboard() -> list:
        """The clipboard's files and folders as normalized paths; never a drive, which has no name."""
        paths = [os.path.normpath(path) for path in pane_files.clipboard_files()]
        return [path for path in paths if os.path.basename(path)]

    def _paste(self, paths, folder: str) -> None:
        """Copy `paths` into `folder` on the move worker; names in use are asked about once."""
        if not folder or not paths or self._engine_busy():
            return
        pairs = [(path, os.path.join(folder, os.path.basename(path))) for path in paths]
        asked = self._asked(pairs, [pair for pair in pairs if os.path.lexists(pair[1])
                                    and not file_moves.same_file(*pair)])
        if asked is not None:
            pairs, answer = asked
            self._start_job(file_library.beside_itself(pairs), "paste", self._folder_name(folder),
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
        lines = self._name_in_use_lines(taken, "ask")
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

    def _start_job(self, pairs, kind: str, name: str, notices=(), undo=False, folders=(), **start) -> bool:
        """A move, rename, paste or convert on the move worker; `name` ends its lines. True: started."""
        if self._engine_busy():    # the running job's record stays its own
            return False
        self._move_job = {"count": _counted([source for source, _dest in pairs], folders), "name": name,
                          "notices": list(notices), "undo": undo, "percent": -1, "kind": kind,
                          "folders": folders, "trashed": bool(start.get("trashing")),
                          "library": self.pane.prefs.dir}
        return file_moves.mover.start(pairs, self.pane.prefs, self._move_progress,
                                      self._move_finished, **start)

    def _move_progress(self, done, total) -> None:
        """A copy's progress on the status line, once per whole percent."""
        job = self._move_job
        percent = int(done * 100 / total) if total else 100
        if percent != job["percent"]:
            job["percent"] = percent
            name, kind, count = job["name"], job["kind"], job["count"]
            debug.status(    # a paste's count is known only once its folders are read
                messages.PASTE_PROGRESS % (name, percent) if kind == "paste"
                else messages.CONVERT_PROGRESS % (count, name, percent) if kind == "convert"
                else messages.MOVE_PROGRESS % (count, name, percent))

    def _move_finished(self, result) -> None:
        """Refresh the models, offer Undo after a move, and show the result on one line."""
        job = self._move_job
        kind, name = job["kind"], job["name"]
        moves = kind in ("move", "rename")
        shown = self._shown_after(result.moved, job["trashed"]) if moves else ""
        self.refresh_shown()    # first: a moved location has its new row before it is selected
        if shown:
            self.select_sidebar_key(shown)
        if job["undo"]:    # what did not go back can be undone once its reason is gone
            gone_back = {source for source, _dest in result.moved}
            self._last_move = tuple(pair for pair in self._last_move if pair[1] not in gone_back)
        elif moves and result.moved:    # any other job keeps what is undoable
            self._last_move, self._last_job = tuple(result.moved), job
        lines = list(job["notices"])
        if result.moved:
            sources = [source for source, _dest in result.moved]
            count = _counted(sources, job["folders"])
            lines.insert(0, messages.RENAME_DONE % (os.path.basename(sources[0]), name) if kind == "rename"
                         else messages.MOVE_BACK % count if job["undo"]
                         else messages.PASTE_DONE % (count, name) if kind == "paste"
                         else messages.CONVERT_DONE % (count, name) if kind == "convert"
                         else messages.MOVE_DONE % (count, name))
        lines += self._name_in_use_lines(result.skipped, kind)
        for source, why in result.failed:
            file = os.path.basename(source)
            lines.append(messages.RENAME_FAILED % (file, why) if kind == "rename"
                         else messages.PASTE_FAILED % (file, why) if kind == "paste"
                         else messages.CONVERT_FAILED % (file, why) if kind == "convert"
                         else messages.MOVE_FAILED % (file, why))
        if job["notices"] or result.skipped or result.failed:
            debug.refuse(" ".join(lines))
        elif lines:
            debug.status(" ".join(lines))

    def _shown_after(self, moved, trashed: bool) -> str:
        """The folder to show once `moved` took away the one shown or one above it; "" when none did."""
        key, shown = hostos.canonical_path_key, hostos.canonical_path_key(self.shown_folder() or "/")
        if not trashed:
            return locations.moved_path(shown, {key(old): key(new) for old, new in moved})
        return next((os.path.dirname(key(old)) for old, _place in moved    # the folder it was in
                     if locations.moved_path(shown, {key(old): "/"})), "")

    def _name_in_use_lines(self, skipped, kind: str) -> list:
        """One sentence per folder with names in use, for a job's `kind` or for the paste question, `ask`."""
        by_folder = {}
        for _source, dest in skipped:
            by_folder.setdefault(os.path.dirname(dest), []).append(os.path.basename(dest))
        lines = []
        for folder, names in by_folder.items():
            shown = names[:3] + ([messages.MOVE_MORE % (len(names) - 3)] if len(names) > 3 else [])
            listed, name = wording.and_list(shown), self._folder_name(folder)
            one, many = {
                "move": (messages.MOVE_TAKEN % (listed, name), messages.MOVE_TAKEN_MANY % (listed, name)),
                "rename": (messages.RENAME_TAKEN % (listed, name),) * 2,    # one folder at a time
                "paste": (messages.PASTE_TAKEN % (listed, name), messages.PASTE_TAKEN_MANY % (listed, name)),
                "convert": (messages.CONVERT_TAKEN % (listed, name),
                            messages.CONVERT_TAKEN_MANY % (listed, name)),
                "ask": (messages.PASTE_ASK % (listed, name), messages.PASTE_ASK_MANY % (listed, name)),
            }[kind]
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
        base.MenuEntry("Rename", handler="menu_rename", needs="can_rename", opens="ask_name", glyph="textbox"),
        base.SEPARATOR,
        base.MenuEntry("Copy", handler="menu_copy", glyph="copy"),
        base.MenuEntry("Paste", handler="menu_paste", needs="can_paste", glyph="arrow_bend_right_down"),
        base.MenuEntry("Move To Trash", handler="menu_trash", needs="menu_trash_enabled",
                       shown="any_can_go", glyph="trash"),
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
        locations.KIND_FOLDER: base.DropRule(),    # onto a folder of the pane alone; nothing in Houdini takes it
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
        self.pane.files.copy_as_paths([self._path_of(index)])
        return True

    SIDEBAR_MENU = UNDO_MOVE + (  # per-location entries need a location row: `$HIP` and subfolders are none
        base.MenuEntry("Add Location", handler="menu_add_location", needs="always",
                  glyph="stack_plus"),
        base.MenuEntry("Locate", handler="menu_locate_location",
                  needs="on_a_location", glyph="magnifying_glass"),
        base.MenuEntry("Rename", handler="menu_rename", needs="can_rename",
                  opens="ask_name", glyph="textbox"),
        base.MenuEntry("Remove", handler="menu_remove_location",
                  needs="on_a_location", shown="offers_remove", glyph="backspace"),
        base.MenuEntry("Move To Trash", handler="menu_trash", needs="menu_trash_enabled",
                  shown="offers_trash", glyph="trash"),    # in Remove's place: a row shows one of the two
        base.SEPARATOR,
        base.MenuEntry("Copy", handler="menu_copy", needs="on_a_folder", glyph="copy"),
        base.MenuEntry("Paste", handler="menu_paste", needs="can_paste", glyph="arrow_bend_right_down"),
        base.SEPARATOR,
        base.MenuEntry("Copy Path", handler="menu_copy_path", needs="on_a_folder",
                  glyph="cursor_text"),
        base.SEPARATOR,
        base.MenuEntry("Show Location", handler="menu_reveal", needs="on_a_folder",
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

    def offers_trash(self, indexes, current) -> bool:
        """On a sidebar's subfolder; a location is removed from the sidebar instead."""
        return bool(self.folder_on_disk(current))

    def any_can_go(self, indexes, current) -> bool:
        """On any tile but a location's; greyed with none selected."""
        return not indexes or any(self.drags_row(index) for index in indexes)

    def offers_remove(self, indexes, current) -> bool:
        return not self.offers_trash(indexes, current)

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
