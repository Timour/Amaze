"""Preferences and users: one test per requirement in docs/requirements/preferences-and-users.md."""

import importlib.util
import json
import os
import shutil
import tempfile
import threading
import types
import unittest
from unittest import mock

from amaze.core import guard, library_db, library_files, library_settings, users
from amaze.helpers import hostos
from amaze.prefs import persistence, settings_store
from amaze.prefs import prefs as prefs_mod
from amaze.tests import faults, test_support

ANNA, ERIK = "a" * 32, "e" * 32
STARS, FOLDERS = "favorites", "locations"
OTHER_VALUES = {"view_mode": "list", "path_style": "absolute", "usd_import": "sublayer", "icon_line_weight": "feather",
                "geometry_shading_mode": "wire", "geometry_bg": "white",
                "accent_color": "#123456", "matx_resolution": "4k", "side_pane": "info",
                "tooltip_delay": 1000}    # a number kept to its steps: one more or less is the same step


class _Settings(unittest.TestCase):
    """A settings folder of its own, and Prefs that read and write it."""

    def setUp(self):
        test_support.reset_database_singletons()
        self.addCleanup(test_support.reset_database_singletons)
        self.home = tempfile.mkdtemp(prefix="amaze_settings_")
        self.addCleanup(shutil.rmtree, self.home, True)
        self.settings = os.path.join(self.home, "settings.json")

    def prefs(self, load: bool = True) -> prefs_mod.Prefs:
        p = prefs_mod.Prefs()
        p.path = self.home
        if load:
            p.load()
        return p

    def write(self, document) -> None:
        with open(self.settings, "w", encoding="utf-8") as handle:
            handle.write(document if isinstance(document, str) else json.dumps(document))

    def on_disk(self):
        with open(self.settings, "rb") as handle:
            return handle.read()

    def stored(self) -> dict:
        return json.loads(self.on_disk())

    def library(self, *names) -> tuple:
        """A new library with a user for each name, the first picked: (Prefs, [uid, ...])."""
        p = self.prefs()
        p.dir = test_support.scratch_dir("amaze_users_lib_") + "/"
        self.addCleanup(shutil.rmtree, p.dir, True)
        self.assertTrue(prefs_mod.create_library(p.dir))
        made = [users.create(p, name) for name in names]
        users.set_current_user(p, made[0])
        return p, made


class SettingsFileTest(_Settings):
    """Requirements on this computer's settings.json."""

    def test_pr01_a_settings_write_cut_off_anywhere_leaves_it_whole(self):
        self.write({"library_user": ANNA, "users": {ANNA: {"view_mode": "grid"}}})
        before = self.on_disk()
        with faults.CutWrites(self.home) as counting:
            changed = self.prefs()
            changed.view_mode = "list"
            changed.save()
        after = self.on_disk()
        self.assertNotEqual(before, after, "premise: the save changed nothing")
        for torn in (False, True):
            for step in range(1, counting.steps + 1):
                self.write(before.decode("utf-8"))
                cut = self.prefs()
                cut.view_mode = "list"
                with faults.CutWrites(self.home, cut_at=step, torn=torn):
                    cut.save()
                self.assertIn(self.on_disk(), (before, after),
                              "cut at step %d of %d%s" % (step, counting.steps, " torn" * torn))
        ruins = ("{ ruined", json.dumps({"directory": 5, "libraries": ["/a/"]}))    # a newer layout
        for ruin, loaded in ((ruin, loaded) for ruin in ruins for loaded in (False, True)):
            when = "after it was loaded" if loaded else "before it was loaded"
            self.write(before.decode("utf-8") if loaded else ruin)
            with test_support.captured_log():
                ruined = self.prefs()
                self.write(ruin)    # damaged before this pane read it, or by another program after
                for view in ("list", "grid"):    # the save that finds it, and every one after
                    ruined.view_mode = view
                    ruined.save()
                    self.assertEqual(ruin.encode(), self.on_disk(),
                                     "an unreadable file was written over, damaged " + when)
            with open(self.settings + ".unreadable", "rb") as handle:
                self.assertEqual(ruin.encode(), handle.read(), "no copy of it was kept, damaged " + when)
            os.remove(self.settings + ".unreadable")

    def test_pr20_every_setting_saved_reads_back_the_same(self):
        p = self.prefs()
        p.library_user, p.cache_dir = ANNA, hostos.canonical_path_key(self.home)    # as the file keeps a path
        table = dict(persistence.SHARED_KEYS, **persistence.USER_KEYS)
        for stored, (prop, _attr, default) in table.items():
            if isinstance(default, bool):
                setattr(p, prop, not default)
            elif isinstance(default, int) and stored not in OTHER_VALUES:
                setattr(p, prop, default + 1)
                if getattr(p, prop) == default:
                    setattr(p, prop, default - 1)
            else:
                setattr(p, prop, OTHER_VALUES[stored])
            self.assertNotEqual(default, getattr(p, prop), "%s took no other value" % stored)
        p.thumbsize, p.enabled_sections = 200, ["code", "material"]
        p.set_section_filter("material", "Karma")
        p.note_library_opened(self.home)
        names = [prop for prop, _attr, _default in table.values()] + [
            "thumbsize", "enabled_sections", "cache_dir", "libraries", "library_user"]
        saved = {name: getattr(p, name) for name in names}
        p.save()
        again = self.prefs()
        self.assertEqual(saved, {name: getattr(again, name) for name in names})
        self.assertEqual("Karma", again.section_filter("material"))

    def test_pr21_two_panes_saving_settings_keep_each_others_changes(self):
        home = hostos.canonical_path_key(self.home)
        self.write({"directory": home + "/old", "cache_dir": home + "//cache",    # not as Amaze spells them
                    "library_user": ANNA, "users": {ANNA: {"file_folders": [home + "//a", home + "//b"]}}})
        one, two = self.prefs(), self.prefs()
        opened, as_user = two.dir, two.library_user    # what pane two's own models show
        one.dir, one.cache_dir, one.show_side_pane = home + "/new/", home + "/moved", True
        one.save()
        two.view_mode = "list"
        two.stage_folder_order([home + "/a"])
        with test_support.refused_at_open(self.settings):    # held by another program a moment
            two.save()
        for save in ("first", "second"):    # the second finds the file as its first left it
            two.save()
            saved = self.stored()
            block = saved["users"][ANNA]
            self.assertEqual((one.dir, one.cache_dir, True, "list", [home + "/a"]), (
                persistence._decode_path(saved["directory"]), persistence._decode_path(saved["cache_dir"]),
                block["show_side_pane"], block["view_mode"], persistence._decode_paths(block["file_folders"])),
                "after pane two's %s save" % save)
            self.assertEqual((opened, as_user), (two.dir, two.library_user),
                             "a save took another session's library without a switch")
        rival, real_write, racing = settings_store.SettingsFile(self.settings), \
            hostos.write_json_atomic, []

        def another_session_saves_meanwhile(*args, **kwargs):
            if not racing:
                racing.append(threading.Thread(target=rival.replace, args=(
                    dict(rival.whole_document(), rival=1),)))
                racing[0].start()
                racing[0].join(0.3)
            return real_write(*args, **kwargs)
        one.sidebar_width = 240
        with mock.patch.object(hostos, "write_json_atomic", another_session_saves_meanwhile):
            one.save()
        racing[0].join()
        saved = self.stored()
        block = saved["users"][ANNA]
        self.assertEqual((1, 240, "list"), (saved.get("rival"), block["sidebar_width"],
                                           block["view_mode"]))
        two.sidebar_width = 300
        with hostos.file_lock(self.settings):    # another session is inside its own save
            two.save()
        self.assertEqual(240, self.stored()["users"][ANNA]["sidebar_width"],
                         "a save without the lock wrote past another session's save")
        two.save()
        self.assertEqual(300, self.stored()["users"][ANNA]["sidebar_width"])

    def test_pr22_a_damaged_or_unknown_settings_file_opens_without_a_library(self):
        for damaged in ("[1, 2]", "{ ruined", json.dumps({"directory": 5, "later": 1})):
            os.makedirs(self.home, exist_ok=True)
            self.write(damaged)
            with test_support.captured_log():
                p = self.prefs(load=False)
                self.assertFalse(p.load(), damaged)
            self.assertEqual("", p.dir, damaged)
            shutil.rmtree(self.home)
        os.makedirs(self.home)
        self.write({"library_user": ANNA, "later": {"kept": 1},
                    "users": {ANNA: {"later_field": 2}}})
        p = self.prefs()
        p.view_mode = "list"
        p.save()
        saved = self.stored()
        self.assertEqual(({"kept": 1}, 2), (saved["later"], saved["users"][ANNA]["later_field"]))

    def test_pr49_an_older_settings_file_is_brought_to_this_form_as_it_is_read(self):
        view = {"view_mode": "list", "thumbsize": 200, "library": "/libs/one"}
        old = {"directory": "/libs/one/", "libraries": ["/libs/one/"], "library_user": ANNA, "later": 1,
               "shared_settings": {"extension": ".mat", "img_extension": ".png", "img_dir": "img/", "rendersize": 512},
               "users": {ANNA: dict(view, thumbsize_list=96, last_file_folder="All"),
                         ERIK: dict(view, thumbsize_list=64, last_file_folder="/pictures")}}
        self.write(old)
        p = self.prefs()
        self.assertEqual(("/libs/one/", "", 512, 200, "list"), (
            p.dir, p.last_file_folder, p.rendersize, p.thumbsize, p.view_mode))
        self.assertEqual(old, self.stored(), "reading wrote the file")
        p.save()
        saved = self.stored()
        self.assertEqual((settings_store.FORMAT, "/libs/one/", 1, 512), (
            saved["format"], saved["directory"], saved["later"], saved["shared_settings"]["rendersize"]))
        self.assertFalse({"extension", "img_extension", "img_dir"} & set(saved["shared_settings"]))
        self.assertEqual(dict(view, last_file_folder="/pictures"), saved["users"][ERIK])
        self.assertNotIn("thumbsize_list", saved["users"][ANNA])
        self.write(dict(saved, format=settings_store.FORMAT + 1))    # a newer Amaze on this computer
        newer = self.prefs()
        newer.view_mode = "grid"
        newer.save()
        self.assertEqual((settings_store.FORMAT + 1, "grid"), (
            self.stored()["format"], self.stored()["users"][ANNA]["view_mode"]))
        os.remove(self.settings)
        self.prefs().save()
        self.assertEqual(settings_store.FORMAT, self.stored()["format"], "a new file says no format")

    def test_pr23_view_state_is_per_user_and_none_is_saved_without_one(self):
        self.write({"library_user": ANNA, "users": {ANNA: {"view_mode": "list"},
                                                    ERIK: {"view_mode": "grid"}}})
        p = self.prefs()
        p.sidebar_width = 240
        p.library_user = ERIK
        self.assertEqual(("grid", 0), (p.view_mode, p.sidebar_width), "Erik got Anna's view")
        p.library_user = ANNA
        self.assertEqual(("list", 240), (p.view_mode, p.sidebar_width), "Anna's view was lost")
        p.library_user = "f" * 32
        self.assertEqual(("list", 240), (p.view_mode, p.sidebar_width),
                         "a first pick did not keep what is on screen")
        p.library_user = ""
        p.view_mode = "grid"
        p.save()
        saved = self.stored()
        self.assertEqual("list", saved["users"]["f" * 32]["view_mode"])
        self.assertFalse(set(persistence.USER_KEYS) & set(saved), "a per-user key saved flat")

    def test_pr26_the_library_list_holds_each_folder_once_the_last_first(self):
        p = self.prefs()
        for folder in ("/libs/one/", "/libs/two/", "/libs/one", "/libs/three/"):
            p.note_library_opened(folder)
        self.assertEqual(["/libs/three/", "/libs/one/", "/libs/two/"], p.libraries)
        kept = test_support.scratch_dir("amaze_listed_")
        self.addCleanup(shutil.rmtree, kept, True)
        p.dir = "/libs/three/"
        p.note_library_opened(kept)
        self.assertTrue(p.remove_libraries([kept, "/libs/three/", "/libs/two/"]))
        self.assertEqual(["/libs/three/", "/libs/one/"], p.libraries,
                         "Remove from List took the open library off, or missed one")
        self.assertTrue(os.path.isdir(kept), "Remove from List touched the folder")
        p.save()
        self.assertEqual(p.libraries, self.prefs().libraries)
        if not importlib.util.find_spec("hutil"):
            self.skipTest("Houdini is not loaded")    # Add is the Preferences window's, on Houdini's own
        import hou
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        from PySide6 import QtWidgets
        app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])    # the window's base needs one
        self.assertIsNotNone(app)
        from amaze.dialogs import prefs_window
        for number in range(17):
            p.note_library_opened("/libs/more%d/" % number)
        self.assertEqual(19, len(p.libraries), "premise: one short of a full list")
        picks = [test_support.scratch_dir("amaze_added_") for _ in range(2)]
        for folder in picks:
            self.addCleanup(shutil.rmtree, folder, True)
        asked, said = [], []
        ui = types.SimpleNamespace(selectFile=lambda **kwargs: asked.append(kwargs) or picks[len(asked) - 1],
                                   displayMessage=lambda text, **kwargs: said.append(text))
        shown = prefs_window.AmazePrefsState(p)
        with mock.patch.object(hou, "ui", ui, create=True):
            shown.addLibrary()    # the twentieth, in the list until applied
            self.assertEqual((1, []), (len(asked), said), "Add stopped short of 20")
            shown.addLibrary()
        self.assertEqual(1, len(asked), "Add asked for a folder with 20 in the list")
        self.assertEqual(["The library list is full (20). Remove one in Manage to add another."], said)
        self.assertEqual(20, len(shown._library_folders()))

    def test_pr27_a_save_after_the_library_was_away_keeps_the_librarys_shared_settings(self):
        p, _users = self.library("Anna")
        p.save()    # this computer's copy: Render Size 256
        self.assertTrue(library_settings.set_values(p, {"rendersize": 512}), "another computer's change")
        test_support.reset_database_singletons()
        away = p.dir.rstrip("/") + ".away"
        os.rename(p.dir, away)
        here = self.prefs()    # a start while the library's drive is not connected
        os.rename(away, p.dir)
        self.assertEqual(256, here.rendersize, "premise: the copy in settings.json was not used")
        library_db.refresh(here)    # as opening Preferences does
        here.apply_shared_changes()
        here.view_mode = "list"
        here.save()
        self.assertEqual(512, library_settings.all_values(here)["rendersize"],
                         "this computer's old copy was written over the library's value")
        self.assertEqual(512, here.rendersize)
        here.rendersize = 128    # a change made after the library was read is still written
        here.save()
        self.assertEqual(128, library_settings.all_values(here)["rendersize"])


@unittest.skipUnless(importlib.util.find_spec("hutil"), "Houdini is not loaded")
class PreferencesWindowTest(_Settings):
    """The Preferences window's Library page over settings of its own; no pane."""

    def setUp(self):
        super().setUp()
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        from PySide6 import QtWidgets
        self.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])    # its pictures

    def test_pr28_default_shows_this_computers_cache_folder_before_apply(self):
        from amaze.dialogs import prefs_window    # Houdini's Preferences window is its base
        own, custom = hostos.cache_root(), test_support.scratch_dir("amaze_custom_cache_")
        self.addCleanup(shutil.rmtree, custom, True)
        self.addCleanup(hostos.set_cache_override, hostos._cache_override)
        p = self.prefs()
        p.cache_dir = custom
        hostos.set_cache_override(custom)    # as an Apply of that folder left it
        shown = prefs_window.AmazePrefsState(p)
        self.assertEqual(custom, shown.cachePath, "premise: the row shows the folder in use")
        shown.resetCachePath()
        self.assertEqual(own, shown.cachePath, "Default pressed, the row still shows the custom folder")
        self.assertEqual(custom, hostos.cache_root(), "the cache moved before Apply")

    def test_pr50_a_shared_setting_a_newer_amaze_refuses_is_the_librarys_again(self):
        import hou
        from amaze import messages
        from amaze.core import debug
        from amaze.dialogs import prefs_window
        p, _users = self.library("Anna")
        p.save()
        master, this = os.path.join(p.dir, guard.MASTER), library_settings.THIS_AMAZE
        said, bar = [], []
        ui = types.SimpleNamespace(displayMessage=lambda text, **how: said.append(text))
        self.addCleanup(debug.set_ui, debug._ui)
        debug.set_ui(types.SimpleNamespace(dialog=said.append, status=bar.append))
        shown = prefs_window.AmazePrefsState(p)

        def applied(size: int) -> tuple:
            shown.setPref("rendersize", str(size))
            shown.apply()
            return p.rendersize, shown.getPref("rendersize")
        with mock.patch.object(hou, "ui", ui, create=True):
            with test_support.full_disk_for(master):
                self.assertEqual((512, "512"), applied(512), "a change a full disk refused was dropped")
            p.save()
            self.assertEqual(512, library_settings.all_values(p)["rendersize"], "not written by the next save")
            said.clear(), bar.clear()
            test_support.set_library_version(p.dir, this[0] + 1, database=this[1], record=this[2])
            before = test_support.library_state(p.dir)
            for what, size in (("the first refused", 128), ("a later one", 1024)):
                with self.subTest(what):
                    self.assertEqual((512, "512"), applied(size))
                    self.assertEqual(messages.LIBRARY_FORMAT_AHEAD_READ_ONLY, bar[-1])
                    bar.append("")
            self.assertEqual(512, self.stored()["shared_settings"]["rendersize"])
            shown.setPref(prefs_window.OVERWRITE, "0")
            shown.apply()
            self.assertEqual(("1", messages.LIBRARY_FORMAT_AHEAD_READ_ONLY), (
                shown.getPref(prefs_window.OVERWRITE), bar[-1]))
        self.assertEqual([messages.LIBRARY_FORMAT_AHEAD_READ_ONLY], said, "more than one window")
        self.assertEqual(before, test_support.library_state(p.dir))

    def test_pr48_an_unreadable_settings_file_is_told_and_saved_to_once_repaired(self):
        import hou
        from amaze.core import debug
        from amaze.dialogs import prefs_window
        whole = {"library_user": ANNA, "users": {ANNA: {"view_mode": "list", "sidebar_width": 300}}}
        told = ("Amaze could not read its settings file (Expecting property name enclosed in double "
                "quotes: line 1 column 3 (char 2)), so nothing was changed. Repair or remove the file "
                "and try again.")
        cache = hostos.canonical_path_key(self.home)
        said, bar = [], []
        ui = types.SimpleNamespace(displayMessage=lambda text, **how: said.append(text))
        self.addCleanup(debug.set_ui, debug._ui)
        debug.set_ui(types.SimpleNamespace(dialog=said.append, status=bar.append))
        for loaded in (True, False):    # damaged while Amaze runs, or before it started
            with self.subTest(loaded=loaded), mock.patch.object(hou, "ui", ui, create=True):
                said.clear(), bar.clear()
                self.write(whole if loaded else "{ ruined")
                p = self.prefs()
                self.write("{ ruined")
                shown = prefs_window.AmazePrefsState(p)
                closed = []
                shown.windowCloseRequested.connect(lambda: closed.append(True))
                shown.setPref(prefs_window.CACHE, cache)
                shown.accept()
                self.assertEqual(([told], "", cache, []),
                                 (said, p.cache_dir, shown.getPref(prefs_window.CACHE), closed),
                                 "(said; the setting; its row, still pending; the window closed)")
                p.save()
                self.assertEqual(([told], b"{ ruined"), (bar, self.on_disk()))
                said.clear(), bar.clear()
                self.write(whole)    # repaired
                shown.accept()
                stored = self.stored()
                self.assertEqual(([], [], [True], hostos.storage_path_key(cache), ANNA, "list", 300), (
                    said, bar, closed, stored["cache_dir"], stored["library_user"],
                    stored["users"][ANNA]["view_mode"], stored["users"][ANNA]["sidebar_width"]))
                self.write("{ ruined")
                p.save()
                os.remove(self.settings)
                p.save()    # with the file gone, a save writes a new one
                self.assertEqual(([told], hostos.storage_path_key(cache)), (bar, self.stored()["cache_dir"]))


class UsersTest(_Settings):
    """Requirements on a library's users."""

    def test_pr02_deleting_a_user_removes_their_favourites_and_folders_only(self):
        p, (anna, erik) = self.library("Anna", "Erik")
        library_settings.set_values(p, {"rendersize": 512})
        own = os.path.join(p.dir, "materials", "Brick__A1")
        test_support.put(own, "A1.mat", b"nodes")
        test_support.put(own, "comments/pasted.png", b"picture")
        for uid in (anna, erik):
            users.set_current_user(p, uid)
            for name in (library_files.MATERIALS, library_files.FILES):
                library_db.document(p, name).put_mine(STARS, "A1", True)
            library_db.document(p, library_files.FILES).put_mine(FOLDERS, "loc:1", {"name": "Job"})
        materials = library_db.document(p, library_files.MATERIALS)
        materials.put("assets", "A1", {"name": "Brick"})
        materials.put("comments", "A1", {"items": [{"t": "image", "src": "pasted.png"}]})
        library_db.flush(p)
        before = test_support.library_state(p.dir)
        self.assertTrue(users.delete(p, erik))
        after = test_support.library_state(p.dir)
        self.assertEqual(set(before), set(after), "a file was added or removed")
        for path, data in before.items():
            if path not in guard.DATABASES:
                self.assertEqual(data, after[path], path)
                continue
            was, now = json.loads(data), json.loads(after[path])
            for one in (was, now):    # which computer saved last is no user's data
                one.pop(guard.SAVES, None)
            if path == guard.MASTER:
                was[users.SECTION].pop(erik)
            for section in (STARS, FOLDERS):
                if section in was:
                    self.assertIn(erik, was[section], "premise: %s holds no %s" % (path, section))
                    was[section].pop(erik)
            self.assertEqual(was, now, path)

    def test_pr24_no_two_users_share_a_name_and_a_rename_changes_the_name_only(self):
        p, (anna,) = self.library("Anna")
        self.assertEqual("", users.create(p, "  aNNa "), "a second Anna was made")
        erik = users.create(p, "Erik")
        self.assertRegex(erik, "^[0-9a-f]{32}$")
        library_db.document(p, library_files.MATERIALS).put_mine(STARS, "A1", True)
        library_db.flush(p)
        self.assertFalse(users.rename(p, erik, "ANNA"), "a rename took another user's name")
        self.assertTrue(users.rename(p, anna, "Anna Lund"))
        self.assertEqual({anna: "Anna Lund", erik: "Erik"}, users.all_users(p))
        stars = guard.Guard(p.dir).read(library_files.MATERIALS).document[STARS]
        self.assertEqual({anna: {"A1": True}}, stars, "a rename moved what the user owns")
        other = test_support.scratch_dir("amaze_users_other_") + "/"    # a library that is not the open one
        self.addCleanup(shutil.rmtree, other, True)
        self.assertTrue(prefs_mod.create_library(other))
        self.assertTrue(users.create(p, "Sage", library=other))    # this session has read its users
        for number, (folder, name) in enumerate(((p.dir, "Mia"), (other, "Sam"))):
            held = guard.Guard(folder)    # another computer adds a user after this session read the file
            reading, uid = held.read(guard.MASTER), str(number) * 32
            roster = dict(reading.document[users.SECTION], **{uid: {"name": name}})
            change = held.change(uid)
            change.put(reading.ticket, dict(reading.document, **{users.SECTION: roster}))
            change.commit()
        self.assertEqual("", users.create(p, "MIA"), "a name taken on another computer was given again")
        self.assertFalse(users.rename(p, erik, "mia"), "a rename took a name taken on another computer")
        self.assertEqual("", users.create(p, "sam", library=other), "a second Sam in a library not open")

    def test_pr25_a_deleted_users_view_state_leaves_every_computers_settings(self):
        p, (anna, erik) = self.library("Anna", "Erik")
        there = prefs_mod.Prefs()    # another computer's settings, on the same library
        there.path, there.dir = test_support.scratch_dir("amaze_there_"), p.dir
        self.addCleanup(shutil.rmtree, there.path, True)
        for one in (p, there):
            for uid in (erik, anna):
                users.set_current_user(one, uid)    # each switch saves the user left
        stranger = {"view_mode": "list", "library": "~/another_library/"}
        there._users_blocks["c" * 32] = stranger
        unmarked = self.stored()
        del unmarked["users"][anna]["library"]    # a block saved without its library
        self.write(unmarked)
        pane = self.prefs()    # a second pane here, read before the delete
        self.assertTrue(users.delete(p, erik))
        pane.save()
        self.assertNotIn(erik, self.stored()["users"], "the view state stayed or came back")
        self.assertIn("library", self.stored()["users"][anna], "a user's library is saved with nothing else changed")
        with open(os.path.join(p.dir, guard.MASTER), "rb") as handle:
            roster = handle.read()
        test_support.put(p.dir, guard.MASTER, b'{"users": {"')
        with test_support.captured_log():
            there.save()
        self.assertIn(erik, there._users_blocks, "dropped while the roster could not be read")
        test_support.put(p.dir, guard.MASTER, roster)
        there.save()
        self.assertNotIn(erik, there._users_blocks, "another computer kept it at its next save")
        self.assertEqual(stranger, there._users_blocks["c" * 32], "another library's user went")


if __name__ == "__main__":
    unittest.main(verbosity=2)
