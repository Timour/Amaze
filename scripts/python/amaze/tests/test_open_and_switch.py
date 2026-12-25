"""Open and switch library: one test per requirement in docs/requirements/open-and-switch.md."""

import contextlib
import errno
import json
import os
import shutil
import types
import unittest
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6 import QtCore, QtGui, QtWidgets  # noqa: E402

_app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])

import hou  # noqa: E402 - the pane engine is Houdini's: hython runs this module

from amaze import amazetheme, messages  # noqa: E402
from amaze.actions import library as library_actions  # noqa: E402
from amaze.core import (debug, documents, guard, library_db,  # noqa: E402
                        library_files, library_settings, model_registry, notes, users)
from amaze.dialogs import prefs_window  # noqa: E402
from amaze.prefs import persistence  # noqa: E402
from amaze.prefs import prefs as prefs_mod  # noqa: E402
from amaze.tests import test_support  # noqa: E402
from amaze.utils import rc_calls  # noqa: E402

MATERIALS, NODES = library_files.MATERIALS, library_files.NODES
state = test_support.library_state


class _Pane(unittest.TestCase):
    """A pane engine on a fixture library, and a second library to switch to."""

    def setUp(self):
        self.pane = test_support.fixture_pane(self)
        self.first = self.pane.prefs.dir

    def library(self, *names) -> tuple:
        """A copy of the fixture library holding users called `names`: (folder, {name: uid})."""
        folder = test_support.seeded_library(self)
        holder = types.SimpleNamespace(dir=folder, library_user="")
        made = {name: users.create(holder, name, library=folder) for name in names}
        library_db.release(holder)
        return folder, made

    def apply(self, folder: str, user: str = "", state_=None) -> bool:
        """Preferences picks `folder` and the user named `user`, then Apply; True once open."""
        holder = types.SimpleNamespace(pane=self.pane)
        return test_support.apply_library(self, holder, folder, user=user, state=state_)

    def switch_settings(self) -> tuple:
        """The library, user and Library list settings.json names now, decoded: `~/` is home."""
        with open(os.path.join(self.pane.prefs.path, "settings.json"), encoding="utf-8") as handle:
            stored = json.load(handle)
        return (persistence._decode_path(stored.get("directory")), stored.get("library_user"),
                persistence._decode_paths(stored.get("libraries")))

    def rows(self, folder: str, name: str = MATERIALS) -> dict:
        return guard.Guard(folder).read(name).document.get("assets") or {}


class SwitchTest(_Pane):
    """Requirements on what a switch writes, and where."""

    def edit_everything(self) -> None:
        """A rename, a category colour, an icon, a star and a delete, through the models."""
        model, categories = self.pane.material_model, self.pane.category_model
        model.set_tile_name(1, "renamed after the switch")
        categories.set_color(categories._categories[0], "#123456")
        model.set_tile_icons([2], {"face": "generic"})
        model.toggle_favs([3])
        model.remove_rows([4])

    def test_sw01_after_a_switch_every_write_goes_to_the_library_now_open(self):
        model = self.pane.material_model
        self.assertTrue(model.set_tile_name(1, "only in the first library"))
        other, _made = self.library("Sage")
        held = {key: dict(row) for key, row in self.rows(other).items()}
        self.assertTrue(self.apply(other, "Sage"))
        first = state(self.first)
        self.edit_everything()
        library_db.flush()
        self.assertEqual(first, state(self.first), "a write after the switch reached the old one")
        now = self.rows(other)
        self.assertLessEqual(set(now), set(held), "a row of the old library was written here")
        self.assertNotIn("only in the first library", [row.get("name") for row in now.values()])
        self.assertIn("renamed after the switch", [row.get("name") for row in now.values()])
        third, _made = self.library("Sage")
        untouched = state(third)
        self.pane.prefs.dir = third    # the folder named, the models not yet switched
        with test_support.captured_log():
            self.edit_everything()
            library_db.flush()
        self.assertEqual(untouched, state(third), "rows of one library were written into another")

    def test_sw02_a_change_waiting_when_the_library_or_user_switches_keeps_its_place(self):
        other, made = self.library("Sage")
        library_db.set_scheduler(lambda: None)    # the pane's save timer, not yet fired
        anna = self.pane.prefs.library_user
        held = library_db.document(self.pane.prefs, MATERIALS)
        key = sorted(held.table("assets"))[0]
        self.assertTrue(held.put_mine("favorites", key, True))
        self.assertTrue(self.apply(other, "Sage"))
        stars = guard.Guard(self.first).read(MATERIALS).document["favorites"]
        self.assertEqual({key: True}, stars.get(anna), "the star was lost or saved elsewhere")
        self.assertNotIn(made["Sage"], stars)
        self.assertNotIn(made["Sage"], guard.Guard(other).read(MATERIALS).document.get(
            "favorites", {}))
        sage = self.pane.prefs.library_user
        mine = library_db.document(self.pane.prefs, MATERIALS)
        self.assertTrue(mine.edit("assets", key, name="named by Sage"))
        self.assertTrue(users.delete(self.pane.prefs, sage), "premise: Sage could not leave")
        saved = self.rows(other)[key]
        self.assertEqual(("named by Sage", sage), (saved.get("name"), saved.get(documents.BY)),
                         "a change waiting when its user left was not saved as theirs")

    def test_sw03_a_new_library_is_made_only_in_an_empty_folder(self):
        folder = test_support.empty_folder(self)
        test_support.put(folder, "notes.txt", b"the user's own file")
        before = state(folder)
        holder = types.SimpleNamespace(dir=folder, library_user="")
        with test_support.captured_log():
            library_actions.prepare(holder)
            self.assertFalse(self.pane.library.takes_library(folder, lambda: ""))
            self.assertFalse(self.apply(folder, "Fern"))
        self.assertEqual(before, state(folder), "a library was started in a folder in use")
        self.assertEqual(self.first, self.pane.library.models_dir)
        os.remove(os.path.join(folder, "notes.txt"))
        self.assertTrue(self.apply(folder, "Fern"), "an empty folder was refused")
        self.assertTrue(os.path.isfile(os.path.join(folder, guard.MASTER)))

    def test_sw04_a_conversion_offer_converts_the_library_it_was_made_for(self):
        old, asked = test_support.old_library(self), []
        other, _made = self.library("Sage")

        def answer(text, buttons=(), **how):
            asked.append(text)
            return 0    # Convert

        with mock.patch.object(hou, "ui", types.SimpleNamespace(displayMessage=answer), create=True):
            self.assertFalse(self.apply(old, "Anna"), "premise: a 2.0 library opens once converted")
            self.assertTrue(self.apply(other, "Sage"), "premise: the switch before the offer shows")
            library_db.flush()
            before = state(other)
            with mock.patch.object(prefs_mod.Prefs, "save", persistence._Persistence.save):
                test_support.pump_until(lambda: asked and self.pane.library.serves(old), 5)
        after = state(other)
        self.assertEqual([messages.LIBRARY_NEEDS_CONVERSION], asked)
        self.assertFalse(library_settings.needs_conversion(old), "the offer's library stayed 2.0")
        self.assertEqual([], sorted(path for path in set(before) | set(after)
                                    if before.get(path) != after.get(path)),
                         "the library switched to meanwhile was written")
        self.assertTrue(self.pane.library.serves(old), "the converted library was not opened")
        self.assertEqual("u-anna", self.pane.prefs.library_user)


class ShownAfterASwitchTest(_Pane):
    """The Amaze pane on a fixture library, its sidebar a view the user picks rows in."""

    def setUp(self):
        self.pane = test_support.fixture_qml_pane(self).pane
        self.first = self.pane.prefs.dir

    def test_sw23_after_a_switch_each_section_shows_the_new_library_as_it_is_on_disk(self):
        from amaze.core import category
        other, made = self.library("Sage")
        for name in (MATERIALS, library_files.CODE):    # the two libraries differ on disk
            held = documents.Library(other, made["Sage"]).document(name)
            held.edit("assets", sorted(held.table("assets"))[-1], name="only in " + name)
            self.assertTrue(held.save())
        self.pane.choose_tab("material")
        walls = next(iter(self.pane.material_model.assets[1].categories))
        self.pane.sidebar.select_key(walls)
        self.assertEqual(walls, self.pane.sidebar.selected_category_name(), "premise: a row shown")
        self.assertTrue(self.apply(other, "Sage"))
        databases = {"material": MATERIALS, "cop": NODES, "code": library_files.CODE,
                     "gradient": library_files.COLORS}
        for key, name in databases.items():
            section, disk = self.pane.sections[key], guard.Guard(other).read(name).document or {}
            listed = disk.get("assets") or {}
            model, grid = getattr(self.pane, section.model_attr), getattr(self.pane, section.proxy_attr)
            shown = getattr(self.pane, section.sidebar_attr)
            used = {one for row in listed.values() for one in row.get("categories") or ()}
            rows = {shown.index(row, 0).data(category.SIDEBAR_KEY_ROLE)
                    for row in range(shown.rowCount())} - {""}
            if key != self.pane.current_section:    # the section shown at the switch as it was left
                self.pane.choose_tab(key)
            picked = self.pane.sidebar.selected_category_name()
            self.assertEqual(({row_id: row.get("name") for row_id, row in listed.items()},
                              True, True), ({str(asset.mat_id): asset.name for asset in model.assets},
                                            used <= rows, rows <= set(disk.get("categories") or {})),
                             "the %s section does not show the library on disk" % key)
            self.assertEqual(sorted(str(asset.mat_id) for asset in model.assets
                                    if not picked or picked in asset.categories),
                             sorted(str(grid.mapToSource(grid.index(row, 0)).data(model.IdRole))
                                    for row in range(grid.rowCount())),
                             "the %s grid is not filtered on its sidebar's row" % key)
        self.assertEqual([], self.pane.prefs.file_folders, "the File sidebar shows another's")


class TwoPanelsTest(_Pane):
    """Two panels on one fixture library: the Amaze pane off screen, and a pane engine beside it."""

    def setUp(self):
        self.panel = test_support.fixture_qml_pane(self)
        self.pane, self.beside = self.panel.pane, test_support.another_pane(self)
        self.first = self.pane.prefs.dir

    def switch_beside(self, folder: str) -> None:
        holder = types.SimpleNamespace(pane=self.beside)
        self.assertTrue(test_support.apply_library(self, holder, folder, user="Sage"))

    def select(self, asset_id: str) -> None:
        """Select the tile of `asset_id` in the Amaze pane, as a click does."""
        pane, flags = self.pane, QtCore.QItemSelectionModel.SelectionFlag
        model = pane.material_model
        index = pane.material_sorted_model.mapFromSource(
            model.index(model.find_asset_row_by_id(asset_id), 0))
        pane.material_selection_model.setCurrentIndex(index, flags.ClearAndSelect | flags.Rows)

    def type(self, words: str) -> None:
        cursor = QtGui.QTextCursor(self.pane.comments.document.document)
        cursor.movePosition(QtGui.QTextCursor.MoveOperation.End)
        cursor.insertText(" " + words)

    @staticmethod
    def comment(library: str, asset_id: str) -> str:
        """The text of the comment of `asset_id`, as it is on disk in `library`."""
        pages = guard.Guard(library).read(MATERIALS).document.get(notes.SECTION) or {}
        items = (pages.get(asset_id) or {}).get("items", [])
        return " ".join(" ".join(item.get("text", "") for item in items).split())

    def show_files(self) -> str:
        """Both panels list the fixture's File location; its folder."""
        folder = self.pane.prefs.file_folders[0]
        for pane in (self.pane, self.beside):
            pane.choose_tab("file")
            pane.sections["file"].select_sidebar_key(folder)
            test_support.listed(pane.file_files_model)
        return folder

    def test_sw05_a_switch_in_one_panel_switches_every_panel_on_that_library(self):
        pane, gold = self.pane, "139888336889814930"
        pane.choose_tab("material")
        self.panel.state.showInSidePane("comments")
        QtWidgets.QApplication.processEvents()
        model = pane.material_model
        pane.sidebar.select_key(next(iter(model.assets[model.find_asset_row_by_id(gold)].categories)))
        self.select(gold)
        self.type("typed before")
        other, _made = self.library("Sage")
        self.switch_beside(other)
        self.assertEqual(("typed before", ""), (self.comment(self.first, gold),
                                                self.comment(other, gold)),
                         "what was typed was not saved to its own library at the switch")
        self.assertEqual((other, other), (pane.prefs.dir, pane.library.models_dir),
                         "the panel still names the library it was on")
        self.assertEqual(pane.material_sorted_model.filter_value(model.CategoryRole) or "",
                         pane.sidebar.selected_category_name(), "the grid and sidebar differ")
        self.panel.state.showInSidePane("comments")    # the new user's view state, saved by the switch, closed it
        QtWidgets.QApplication.processEvents()
        self.select(gold)
        self.type("typed after")
        pane.comments.flush()
        self.assertEqual(("typed before", "typed after"), (self.comment(self.first, gold),
                                                           self.comment(other, gold)))

    def test_sw06_a_switch_closes_every_window_a_panel_on_that_library_opened(self):
        handed = []    # the Name window: the Code window's editor needs Houdini's own UI
        self.pane.ui.ask_name("Rename", "gold", handed.append)
        other, _made = self.library("Sage")
        self.switch_beside(other)
        self.assertEqual([None], handed, "the window stays open on the old library")

    def test_sw26_a_kind_picked_in_one_panel_leaves_the_other_panels_counts(self):
        from amaze.core import category, renderers

        def counts(pane):
            shown = pane.category_sorted_model
            return [shown.index(row, 0).data(category.SIDEBAR_COUNT_ROLE)
                    for row in range(shown.rowCount())]
        for pane in (self.beside, self.pane):
            pane.choose_tab("material")
        before = counts(self.beside)
        self.pane.sections["material"].apply_filter(renderers.REDSHIFT.key)
        self.assertNotEqual(before, counts(self.pane), "premise: the kind changes the counts")
        self.assertEqual(before, counts(self.beside), "another panel's kind changed these counts")

    def test_sw27_a_folder_one_panel_lists_leaves_the_other_panels_files(self):
        folder = self.show_files()
        files = self.pane.file_files_model
        listed = (files.browsing(), files.rowCount())
        self.beside.sections["file"].select_sidebar_key(folder + "nested")
        self.assertEqual(folder + "nested", self.beside.file_files_model.browsing(), "premise")
        self.assertEqual((folder, listed[1]), (self.pane.file_files_model.browsing(),
                                               self.pane.file_files_model.rowCount()))

    def test_sw28_a_heart_or_icon_set_in_one_panel_shows_in_every_panel_at_once(self):
        path = self.show_files() + "ramp.png"
        mine, theirs = self.pane.file_files_model, self.beside.file_files_model
        shown, painted = test_support.file_row(theirs, path), set()
        theirs.dataChanged.connect(lambda first, last, roles=(): painted.update(
            roles if first.row() <= shown <= last.row() else ()))
        mine.toggle_favs([test_support.file_row(mine, path)])
        mine.set_tile_icons([test_support.file_row(mine, path)], {"face": "generic"})
        self.assertEqual(({theirs.FavoriteRole, QtCore.Qt.ItemDataRole.DecorationRole}, True), (
            painted & {theirs.FavoriteRole, QtCore.Qt.ItemDataRole.DecorationRole},
            theirs.index(shown, 0).data(theirs.FavoriteRole)), "the other panel was not repainted")

    def test_sw29_one_scene_callback_serves_every_panel_on_a_library(self):
        ours = [one for one in hou.hipFile.eventCallbacks()
                if getattr(one, "__qualname__", "").startswith("watch_scene.")]
        self.assertEqual(1, len(ours), "a scene callback per panel")
        self.show_files()
        marked = set()
        for pane in (self.pane, self.beside):
            pane.file_files_model.dataChanged.connect(
                lambda *_changed, pane=pane: marked.add(id(pane)))
        ours[0](hou.hipFileEventType.AfterSave)
        self.assertEqual({id(self.pane), id(self.beside)}, marked, "a File grid missed the save")

    def test_sw30_a_panel_that_reads_the_settings_again_shows_their_tabs_and_sidebar(self):
        pane, beside, state_ = self.pane, self.beside, self.panel.state
        pane.choose_tab("code")
        beside.prefs.enabled_sections = [key for key in beside.prefs.enabled_sections if key != "code"]
        beside.prefs.hide_empty_categories = True
        persistence._Persistence.save(beside.prefs)    # the fixture's saves write nothing
        beside.settings_applied()    # Apply in the other panel: only that panel follows it
        self.assertIn("Code", [row["label"] for row in state_.tabs], "premise: the tab is still shown")
        pane.library.reload()
        labels = [label for _key, label in pane.tabs()]
        self.assertNotIn("Code", labels, "premise: the settings read again hold no Code")
        self.assertEqual((labels, pane.tabs()[0][0], 0, [True] * len(pane.sidebar.proxies())),
                         ([row["label"] for row in state_.tabs], pane.current_section, state_.currentTab,
                          [proxy.hide_empty for proxy in pane.sidebar.proxies()]),
                         "(the tabs drawn, the section shown, the tab checked, each sidebar hiding empty rows)")


class OpenTest(_Pane):
    """Requirements on which library opens, and with whom."""

    def test_sw20_a_library_opens_only_with_one_of_its_own_users(self):
        folder = test_support.empty_folder(self)
        self.assertTrue(self.apply(folder, "Fern"))
        fern = self.pane.prefs.library_user
        library_db.flush()
        self.assertEqual({fern: "Fern"}, users.all_users(self.pane.prefs))
        for name, kept in state(folder).items():
            if name in guard.DATABASES:
                stamps = {entry.get(documents.BY) for table in json.loads(kept).values()
                          if isinstance(table, dict) for entry in table.values()
                          if isinstance(entry, dict) and documents.BY in entry}
                self.assertLessEqual(stamps, {fern, ""}, "%s was written by a stranger" % name)
        for name in ("Rowan", "Heath"):    # a user the library holds, then a new one
            broken, _its = self.library("Rowan")
            test_support.put(broken, MATERIALS, b"{ not a database")
            unread, writers, commit = state(broken), set(), guard.Change.commit

            def noted(change):
                if os.path.samefile(change.guard.dir, broken):
                    writers.add(change.user)
                return commit(change)

            for answers, opens in (([0, 2], False), ([0, 0], True)):    # Repair, then Cancel or Restore
                asked = iter(answers)
                repair = types.SimpleNamespace(displayMessage=lambda *_text, **_how: next(asked, 0))
                with mock.patch.object(guard.Change, "commit", noted), \
                        mock.patch.object(hou, "ui", repair, create=True), test_support.captured_log():
                    self.assertEqual(opens, self.apply(broken, name), "%s, answers %s" % (name, answers))
                if not opens:
                    self.assertEqual(unread, state(broken), "a repair not chosen wrote: " + name)
            self.assertEqual({users.named(self.pane.prefs, name)}, writers, "a stranger wrote a repair")
            self.assertTrue(self.apply(folder, "Fern"))
        other, made = self.library("Sage")
        before = state(other)
        settings = os.path.join(self.pane.prefs.path, "settings.json")
        with open(settings, encoding="utf-8") as handle:
            named = dict(json.load(handle), directory=other, library_user=fern)
        test_support.put(self.pane.prefs.path, "settings.json", json.dumps(named))
        with test_support.captured_log():
            self.pane.library.reload()    # Fern is no user of the library the settings name now
        self.assertEqual(folder, self.pane.library.models_dir, "it opened with a stranger")
        self.assertEqual(before, state(other), "a library not opened was written to")
        named.update(directory=folder, library_user=made["Sage"])    # the open one, Sage of another
        test_support.put(self.pane.prefs.path, "settings.json", json.dumps(named))
        snippets, kept = self.pane.code_model, state(folder)
        key = notes.note_key("code", snippets.tile_key(0))
        shot = test_support.put(test_support.empty_folder(self), "shot.png", b"pasted")
        with test_support.captured_log():
            self.pane.library.reread_settings()
            snippets.set_tile_name(0, "named by a stranger")
            notes.set_note(self.pane.prefs, key, [{"t": "text", "text": "a stranger's"}])
            notes.copy_image_into_library(self.pane.prefs, shot, key)
            library_db.flush()
        self.assertEqual(kept, state(folder), "a user of another library wrote to this one")

    def test_sw43_a_known_library_whose_folder_is_empty_now_is_not_started_as_a_new_one(self):
        other, _made = self.library("Sage")
        self.assertTrue(self.apply(other, "Sage"))
        self.assertTrue(self.apply(self.first, test_support.FIXTURE_USER_NAME))
        away = test_support.empty_folder(self)
        for name in os.listdir(other):    # its drive is not mounted: the folder it is mounted on is empty
            shutil.move(os.path.join(other, name), os.path.join(away, name))
        said = []
        with mock.patch.object(debug, "refuse", lambda why: said.append(str(why))):
            picked = prefs_window.AmazePrefsState(self.pane.prefs, pane=self.pane)
            self.assertFalse(self.apply(other, "Fern", state_=picked), "a new library was started")
            self.assertEqual(amazetheme.LABEL_LIBRARY_UNREACHABLE, picked.applyLine)
            self.assertFalse(self.pane.library.switch_to(other))    # as a start with settings that name it
        self.assertEqual(([], self.first), (os.listdir(other), self.pane.library.models_dir))
        self.assertEqual(1, len(said), said)
        self.assertIn("cannot be reached", said[0])
        for name in os.listdir(away):
            shutil.move(os.path.join(away, name), os.path.join(other, name))
        self.assertTrue(self.apply(other, "Sage"), "it does not open once its drive is back")
        for name in os.listdir(other):    # and gone again while it is open
            shutil.move(os.path.join(other, name), os.path.join(away, name))
        with test_support.captured_log():
            self.assertFalse(self.pane.material_model.set_tile_name(1, "renamed with the drive gone"))
            library_db.flush()
        self.assertEqual([], os.listdir(other), "a save started a new library in the empty folder")
        for name in os.listdir(away):
            shutil.move(os.path.join(away, name), os.path.join(other, name))
        self.assertTrue(self.pane.material_model.set_tile_name(1, "renamed with the drive back"))
        library_db.flush()
        self.assertIn("renamed with the drive back", [row.get("name") for row in self.rows(other).values()])

    def test_sw44_an_older_library_is_converted_before_it_is_read_or_stays_closed_and_says_why(self):
        other, _made = self.library("Sage")
        test_support.set_library_version(other, 10)    # as Amaze 2.22.2 left it
        record = next(path for path in state(other) if path.startswith("materials/")
                      and library_files.asset_id(os.path.basename(path), (library_files.RECORD_SUFFIX,)))
        colors, read_only = library_files.COLORS, OSError(errno.EROFS, "Read-only file system", other)
        held = PermissionError(errno.EACCES, "held")
        held.winerror = 32    # Windows, for a file another program has open
        for what, patch, damaged, why in (
                ("in use", test_support.refused_at_open(os.path.join(other, record), held), None,
                 "another program is holding the file open"),
                ("read-only", mock.patch.object(guard.Disk, "write", side_effect=read_only), None,
                 "its folder is read-only"),
                ("damaged", contextlib.nullcontext(), b"{ ruined",
                 messages.LIBRARY_INDEX_UNREADABLE % library_files.section_label(colors))):
            kept = state(other).get(colors)
            if damaged:
                test_support.put(other, colors, damaged)
            before = state(other)
            with self.subTest(what), patch, mock.patch.object(debug, "refuse") as told, \
                    test_support.captured_log():
                self.assertFalse(self.apply(other, "Sage"))
                said = str(told.call_args[0][0])
                self.assertTrue(said.startswith((messages.LIBRARY_NOT_OPENED_SWITCHING
                                                 % messages.LIBRARY_NOT_UPDATED).split("%s")[0]), said)
                self.assertIn(why, said)
            after = state(other)
            self.assertEqual([], [path for path in set(before) | set(after)
                                  if before.get(path) != after.get(path)], what)
            self.assertEqual(self.first, self.pane.library.models_dir)
            if damaged:
                test_support.put(other, colors, kept)
        opened, formats = self.pane.library._open_models, []
        with mock.patch.object(self.pane.library, "_open_models", lambda: formats.append(
                library_settings.library_formats(other)) or opened()):
            self.assertTrue(self.apply(other, "Sage"))
        self.assertEqual([library_settings.THIS_AMAZE], formats, "read before it was converted")

    def test_sw21_a_library_that_does_not_open_leaves_everything_as_it_was(self):
        other, _made = self.library("Sage")
        user = self.pane.prefs.library_user
        with mock.patch.object(prefs_mod.Prefs, "save", persistence._Persistence.save):
            self.pane.prefs.save()
        kept, before = self.switch_settings(), state(other)
        picked = prefs_window.AmazePrefsState(self.pane.prefs, pane=self.pane)
        picked.pick_library(other)
        test_support.pick_user(picked, "Sage")
        self.addCleanup(debug.set_ui, debug._ui)
        rc_calls.start()    # as the pane does on opening: a refusal is Houdini's warning, shown once Qt is idle
        said, unopened = mock.MagicMock(), messages.LIBRARY_NOT_OPENED_SWITCHING.split("%s")[0]
        with test_support.refused_at_open(os.path.join(other, guard.MASTER)), \
                mock.patch.object(hou, "ui", said, create=True), \
                mock.patch.object(prefs_mod.Prefs, "save", persistence._Persistence.save), \
                test_support.captured_log():
            picked.apply()
            self.assertTrue(test_support.pump_until(lambda: any(
                call.args[0].startswith(unopened) for call in said.displayMessage.call_args_list), 5),
                "the user was not told that the library did not open")
        self.assertTrue(picked.changeCount, "a pick that did not open was not left pending")
        self.assertEqual((self.first, user), (self.pane.prefs.dir, self.pane.prefs.library_user))
        self.assertEqual(self.first, self.pane.library.models_dir)
        self.assertEqual(kept, self.switch_settings(), "the settings name the library that failed")
        self.assertEqual(before, state(other), "the library that did not open was written")
        cancel = types.SimpleNamespace(displayMessage=lambda text, **how: asked.append(text) or 1)
        for name in ("Anna", "Fern"):    # a 2.0 library: with a user it holds, then a new one
            old, asked = test_support.old_library(self), []
            before = state(old)
            with mock.patch.object(hou, "ui", cancel, create=True), test_support.captured_log():
                self.assertFalse(self.apply(old, name), "premise: a 2.0 library does not open")
                with mock.patch.object(prefs_mod.Prefs, "save", persistence._Persistence.save):
                    test_support.pump_until(lambda: asked, 5)
                library_db.flush()
            self.assertEqual([messages.LIBRARY_NEEDS_CONVERSION], asked)
            self.assertEqual(before, state(old), "Cancel changed the 2.0 library's files: " + name)
            self.assertTrue(library_settings.needs_conversion(old), "Cancel converted it: " + name)
            self.assertEqual((self.first, user), (self.pane.prefs.dir, self.pane.prefs.library_user))
            self.assertEqual(self.first, self.pane.library.models_dir)
            self.assertEqual(kept, self.switch_settings(), "the settings name the 2.0 library")

    def test_sw22_nothing_switches_before_apply_and_apply_switches_both_once(self):
        other, made = self.library("Sage")
        picked = prefs_window.AmazePrefsState(self.pane.prefs, pane=self.pane)
        picked.pick_library(other)
        test_support.pick_user(picked, "Sage")
        self.assertEqual((self.first, self.first),
                         (self.pane.prefs.dir, self.pane.library.models_dir))
        model = self.pane.material_model
        with mock.patch.object(model, "switch_model_data", wraps=model.switch_model_data) as switch:
            self.assertTrue(self.apply(other, "Sage", state_=picked))
        self.assertEqual((other, made["Sage"]), (self.pane.library.models_dir,
                                                 self.pane.prefs.library_user))
        self.assertEqual(1, switch.call_count, "Apply switched more than once")
        panel = test_support.fixture_qml_pane(self)
        panel.pane.choose_tab("file")
        files = panel.pane.file_files_model
        test_support.listed(files)
        panel.state.clickTile(0, 0)
        with mock.patch.object(panel.pane, "apply_preferences", wraps=panel.pane.apply_preferences) as applied, \
                mock.patch.object(files, "refresh_current_folder", wraps=files.refresh_current_folder) as listed:
            panel.state.show_prefs()
            panel.state._prefs_window.close()
            closed = (applied.call_count, listed.call_count)
            panel.state.show_prefs()
            shown = panel.state._prefs_window.sharedState()
            shown.setPref("step_size", "0")
            with mock.patch.object(prefs_mod.Prefs, "save", persistence._Persistence.save):    # Apply re-reads it
                shown.accept()
        self.assertEqual(((0, 0), 1), (closed, applied.call_count),
                         "((applies, File listings) at a close with nothing applied, applies at one Accept)")
        self.assertEqual((0, [0]), (listed.call_count, [i.row() for i in panel.state.gridSelection.selectedRows()]),
                         "(File listings, selected rows) after an Accept of a setting File does not read")

    def test_sw24_panels_on_one_library_share_one_set_of_rows(self):
        mine = model_registry.shared(self.pane.prefs).models
        later = prefs_mod.Prefs()
        later.path, later.dir = self.pane.prefs.path, self.first
        self.assertIs(mine["material_model"], model_registry.shared(later).models["material_model"])
        other, _made = self.library("Sage")
        self.assertTrue(self.apply(other, "Sage"))
        joined = prefs_mod.Prefs()
        joined.path, joined.dir = self.pane.prefs.path, other
        self.assertIs(self.pane.material_model, model_registry.shared(joined).models["material_model"],
                      "a panel opened after a switch got a second set of rows")
        third, made = self.library("Sage")
        settings = os.path.join(self.pane.prefs.path, "settings.json")
        with open(settings, encoding="utf-8") as handle:
            named = dict(json.load(handle), directory=third, library_user=made["Sage"])
        test_support.put(self.pane.prefs.path, "settings.json", json.dumps(named))
        opened = test_support.another_pane(self)
        self.assertTrue(opened.library.serves(third), "premise: a panel open on the third library")
        self.assertTrue(self.apply(third, "Sage"))
        self.assertIs(opened.material_model, self.pane.material_model,
                      "a panel switched to an open library got a second set of rows")

    def test_sw25_a_database_that_cannot_be_read_does_not_stop_a_switch(self):
        other, _made = self.library("Sage")
        test_support.put(other, NODES, '{"assets": [')
        with test_support.captured_log() as log:
            self.assertTrue(self.apply(other, "Sage"))
            self.assertFalse(self.pane.cop_model.save(), "a save went into an unread database")
        self.assertEqual([], [name for name in library_files.LISTS
                              if not test_support.serves(name, other)])
        self.assertIn(messages.DATABASE_CORRUPT_READ_ONLY % "Nodes", log.messages("alert"))

    def test_sw31_a_2_0_library_is_as_it_was_until_convert_is_chosen(self):
        prefs, asked, answers = self.pane.prefs, [], []
        real_save = mock.patch.object(prefs_mod.Prefs, "save", persistence._Persistence.save)

        def answer(text, buttons=(), **how):
            asked.append(text)
            return answers.pop(0)

        named, open_user = test_support.old_library(self), prefs.library_user
        before = state(named)
        prefs.dir, prefs.library_user = named, "u-anna"    # the settings name it, as after an update
        with real_save:
            prefs.save()
        self.assertEqual(before, state(named), "a save of the settings wrote into a 2.0 library")
        prefs.dir, prefs.library_user = self.first, open_user
        for user in ("Anna", "Fern"):    # one of its users, then one named for it in Preferences
            old = test_support.old_library(self)
            before, offers, opened = state(old), len(asked), self.pane.library.models_dir
            answers[:] = [1, 0]    # Cancel, then Convert
            with mock.patch.object(hou, "ui", types.SimpleNamespace(displayMessage=answer),
                                   create=True), real_save:
                self.assertFalse(self.apply(old, user), "premise: a 2.0 library opens once converted")
                self.assertTrue(test_support.pump_until(lambda: len(asked) > offers, 5),
                                "Convert was not offered as %s" % user)
                self.assertEqual(before, state(old), "written before Convert was chosen, as %s" % user)
                self.assertEqual(opened, self.pane.library.models_dir)
                self.assertFalse(self.apply(old, user))
                self.assertTrue(test_support.pump_until(lambda: self.pane.library.serves(old), 5),
                                "Convert did not open it as %s" % user)
            self.assertEqual(user, users.name_for(prefs, prefs.library_user))
            self.assertEqual({"Anna", user}, set(users.all_users(prefs).values()))

    def test_sw32_asset_versions_takes_no_change_while_another_library_is_picked(self):
        other, _made = self.library("Sage")
        versions = prefs_window.OVERWRITE
        kept = (library_settings.allow_overwrite(self.first), library_settings.allow_overwrite(other))
        picked = prefs_window.AmazePrefsState(self.pane.prefs, pane=self.pane)
        picked.pick_library(other)
        test_support.pick_user(picked, "Sage")
        shown = picked.getPref(versions)
        picked.setPref(versions, "0" if kept[0] else "1")    # the row is drawn off; a change is refused
        self.assertEqual(shown, picked.getPref(versions), "the switch took a change for a library not open")
        self.assertTrue(self.apply(other, "Sage", state_=picked))
        self.assertEqual(kept, (library_settings.allow_overwrite(self.first),
                                library_settings.allow_overwrite(other)),
                         "(the library left, the library opened): Apply changed Enable Asset Versions")

    def test_sw33_a_new_user_of_a_library_that_did_not_open_is_that_user_at_the_next_apply(self):
        prefs, asked = self.pane.prefs, []
        real_save = mock.patch.object(prefs_mod.Prefs, "save", persistence._Persistence.save)

        def answer(text, buttons=(), **how):
            asked.append(text)
            return 0    # Convert

        def listed(shown) -> list:
            return [row["text"] for row in shown.userOptions][:-1]    # without the create row

        other, _made = self.library("Sage")
        picked = prefs_window.AmazePrefsState(prefs, pane=self.pane)
        with mock.patch.object(hou, "ui", types.SimpleNamespace(displayMessage=answer), create=True), real_save:
            with mock.patch.object(self.pane.library, "switch_to", return_value=False):
                self.assertFalse(self.apply(other, "Fern", state_=picked),
                                 "premise: the library did not open after its new user was made")
            self.assertEqual(["Fern", "Fixture", "Sage"], listed(picked), "the user made is listed twice")
            picked.accept()
            self.assertEqual(([], 0), (asked, picked.changeCount),
                             "(warnings, picks left pending) at the Accept after the user was made")
            self.assertTrue(self.pane.library.serves(other))
            self.assertEqual("Fern", users.name_for(prefs, prefs.library_user))
            old = test_support.old_library(self)
            picked = prefs_window.AmazePrefsState(prefs, pane=self.pane)
            self.assertFalse(self.apply(old, "Fern", state_=picked),
                             "premise: a 2.0 library opens once converted")
            self.assertTrue(test_support.pump_until(lambda: self.pane.library.serves(old), 5),
                            "premise: Convert opens it as the user named")
            self.assertEqual(["Anna", "Fern"], listed(picked), "the user Convert made is listed twice")
            picked.accept()
        self.assertEqual(([messages.LIBRARY_NEEDS_CONVERSION], 0), (asked, picked.changeCount),
                         "(dialogs, picks left pending) at the Accept after Convert opened it")
        self.assertEqual(["Anna", "Fern"], sorted(users.all_users(prefs).values()))
        self.assertEqual("Fern", users.name_for(prefs, prefs.library_user))


if __name__ == "__main__":
    unittest.main(verbosity=2)
