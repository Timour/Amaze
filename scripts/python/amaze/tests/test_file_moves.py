"""The file-move requirements, docs/requirements/file-moves.md, one test each."""

import contextlib
import errno
import importlib
import os
import shutil
import subprocess
import tempfile
import threading
import time
import types
import unittest
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6 import QtCore, QtGui, QtWidgets

_app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])

import amaze  # noqa: E402
from amaze import messages  # noqa: E402
from amaze import conversion  # noqa: E402
from amaze.conversion import pictures  # noqa: E402
from amaze.core import (captures, file_moves, guard, library_db,  # noqa: E402
                        locations, updater, users)
from amaze.helpers import hostos  # noqa: E402
from amaze.tests import faults, test_support  # noqa: E402

try:    # without Houdini the tests that need it skip
    import hou
    from amaze.core import scene_captures
except ImportError:
    hou = None


def _read(path):
    with open(path, encoding="utf-8") as handle:
        return handle.read()


def _tree(top):
    """Every folder and file under `top`, relative to it, sorted."""
    return sorted(os.path.relpath(os.path.join(root, name), top)
                  for root, folders, files in os.walk(top) for name in folders + files)


def _wait_for_the_mover():
    deadline = time.monotonic() + 10
    while file_moves.mover.busy() and time.monotonic() < deadline:
        _app.processEvents()
        time.sleep(0.01)


class _Folders(unittest.TestCase):
    """Folders `a` and `b` under one scratch root, `a` holding plate.exr."""

    def setUp(self):
        self.root = tempfile.mkdtemp(prefix="amaze_move_")
        self.addCleanup(shutil.rmtree, self.root, True)
        self.a, self.b = os.path.join(self.root, "a"), os.path.join(self.root, "b")
        self.plate, self.moved_to = os.path.join(self.a, "plate.exr"), os.path.join(self.b, "plate.exr")
        test_support.write_text(self.plate, "plate")
        os.makedirs(self.b)

    def leftovers(self):
        return sorted(name for name in os.listdir(self.b) if name != "plate.exr")

    def section_on(self, folder: str):
        """The File section of a pane with no window, showing `folder`; the pane is `self.pane`."""
        self.pane = test_support.fixture_pane(self)
        return test_support.file_section_on(self.pane, folder)

    def select(self, *names) -> list:
        """The grid's rows named `names`, selected as clicks with Ctrl held select them."""
        grid = self.pane.file_sorted_model
        rows = {grid.index(row, 0).data(): grid.index(row, 0) for row in range(grid.rowCount())}
        for name in names:
            self.pane.file_selection_model.select(rows[name],
                                                  QtCore.QItemSelectionModel.SelectionFlag.Select)
        return [rows[name] for name in names]


class AFileIsNeverLostTest(_Folders):

    @unittest.skipUnless(hou, "Houdini is not loaded")
    def test_fm01_a_file_at_the_destination_is_only_replaced_when_the_user_chose_to(self):
        test_support.write_text(self.moved_to, "other")
        pairs = [(self.plate, self.moved_to)]
        self.assertEqual(pairs, file_moves.move(pairs).skipped)
        self.assertEqual(pairs, file_moves.copy(pairs).skipped)
        self.assertFalse(file_moves.place(self.plate, self.moved_to), "a rename wrote over a file")
        self.assertEqual(("plate", "other"), (_read(self.plate), _read(self.moved_to)))
        self.assertEqual(pairs, file_moves.copy(pairs, replace=True).moved)
        self.assertEqual("plate", _read(self.moved_to))
        self.assertEqual([], file_moves.copy([(self.plate, self.plate)], replace=True).moved)
        self.assertEqual("plate", _read(self.plate))
        extra, in_folder = os.path.join(self.a, "extra.exr"), os.path.join(self.b, "a")
        test_support.write_text(extra, "extra")
        for taken in (self.moved_to, os.path.join(in_folder, "plate.exr")):
            test_support.write_text(taken, "other")
        section = self.section_on(self.b)
        copied = QtCore.QMimeData()    # two files and their folder, as a file manager's Copy leaves them
        copied.setUrls([QtCore.QUrl.fromLocalFile(path) for path in (self.plate, extra, self.a)])
        QtGui.QGuiApplication.clipboard().setMimeData(copied)
        self.addCleanup(QtGui.QGuiApplication.clipboard().clear)
        asked = []

        def answer(choice):
            """The question's window with button `choice` pressed; what it asked is kept."""
            def window(text, **options):
                asked.append((text, options["buttons"], options["default_choice"], options["close_choice"]))
                return choice
            return mock.patch.object(hou, "ui", types.SimpleNamespace(displayMessage=window), create=True)
        row = self.pane.file_folders_model.index_of(hostos.canonical_path_key(self.b))
        for choice, held in ((2, ("other", False)), (1, ("other", True)), (0, ("plate", True))):
            with answer(choice):
                section.menu_paste([], row)
                test_support.pump_until(lambda: not file_moves.mover.busy())
            for folder in (self.b, in_folder):
                self.assertEqual(held, (_read(os.path.join(folder, "plate.exr")),
                                        os.path.exists(os.path.join(folder, "extra.exr"))),
                                 "(the file of a name in use, the other file pasted) in %s after button %d"
                                 % (folder, choice))
        buttons = (("Overwrite", "Skip", "Cancel"), 1, 2)    # Return skips, closing the window cancels
        self.assertEqual([(messages.PASTE_ASK_MANY % ("plate.exr and a", "b") + " " + messages.PASTE_MERGE,)
                          + buttons], asked[:1], "one question for the files and the folder of one paste")

    def test_fm02_a_move_or_copy_cut_off_at_any_moment_leaves_every_file_whole(self):
        test_support.write_text(self.plate, "123456789abc")    # three blocks of 4
        half = []    # the destination name holding a file mid-copy: what a crash would leave

        def after(blocks, then):
            """A callback that does `then` once `blocks` blocks have gone by."""
            seen = [0]

            def call(*_args):
                seen[0] += 1
                half.append(os.path.lexists(self.moved_to))
                return then() if seen[0] > blocks else False
            return call

        def full():
            raise OSError(errno.ENOSPC, "No space left on device")
        cuts = []
        for blocks in (0, 1, 2, 3):    # a stop before the first block, between blocks, before the rename
            cuts += [lambda b=blocks: file_moves.copy_across(self.plate, self.moved_to,
                                                             stopped=after(b, lambda: True)),
                     lambda b=blocks: file_moves.write_copy(self.plate, self.moved_to,
                                                            stopped=after(b, lambda: True))]
        for blocks in (0, 1, 2):    # the disk full at the first, second or third block
            cuts.append(lambda b=blocks: file_moves.copy_across(self.plate, self.moved_to,
                                                                tick=after(b, full)))
        with mock.patch.object(file_moves, "CHUNK", 4):
            for cut in cuts:
                with self.assertRaises((file_moves.Stopped, OSError)):
                    cut()
                self.assertEqual("123456789abc", _read(self.plate))
                self.assertEqual([], os.listdir(self.b), "a part or half file was left")
        self.assertNotIn(True, half, "a crash mid-copy would leave a half file under the real name")

    def test_fm03_a_move_across_drives_keeps_both_files_when_the_original_cannot_go(self):
        def saved_over(_count=0):    # as Houdini saves: a new file, renamed over the old one
            test_support.write_text(self.plate + ".new", "a newer save")
            os.replace(self.plate + ".new", self.plate)

        def written_into(_count):
            test_support.write_text(self.plate, "written into")
        for newer, save in (("a newer save", saved_over), ("written into", written_into)):
            with self.subTest(newer):
                test_support.write_text(self.plate, "plate")
                failed = [(self.plate, messages.COPY_CHANGED)]
                with mock.patch.object(file_moves, "same_drive", return_value=False):
                    self.assertEqual(failed, file_moves.move([(self.plate, self.moved_to)], save).failed)
                self.assertEqual((newer, []), (_read(self.plate), os.listdir(self.b)))
        test_support.write_text(self.plate, "plate")
        real_place = file_moves.place

        def saved_after(source, dest):    # the copy has its name, the original is not deleted yet
            return real_place(source, dest) and not saved_over()
        with mock.patch.object(file_moves, "place", saved_after), self.assertRaises(OSError) as raised:
            file_moves.copy_across(self.plate, self.moved_to)
        self.assertEqual((messages.MOVE_KEPT_BOTH % messages.COPY_CHANGED, "a newer save", "plate"),
                         (raised.exception.strerror, _read(self.plate), _read(self.moved_to)))
        os.remove(self.moved_to)
        test_support.write_text(self.plate, "plate")
        real = hostos.remove_file

        def held(path):    # the original alone is held; Amaze's own scratch files still go
            if path == self.plate:
                raise PermissionError(errno.EACCES, "in use")
            return real(path)
        with mock.patch.object(hostos, "remove_file", held):
            with self.assertRaises(OSError) as raised:
                file_moves.copy_across(self.plate, self.moved_to)
        self.assertIn(messages.MOVE_KEPT_BOTH.split("%s")[0], str(raised.exception))
        self.assertEqual(("plate", "plate"), (_read(self.plate), _read(self.moved_to)))
        self.assertEqual([], self.leftovers())

    def test_fm04_a_folder_pasted_into_itself_gets_what_it_held_and_nothing_more(self):
        os.makedirs(os.path.join(self.a, "inner"))
        for dest in (os.path.join(self.a, "a"), os.path.join(self.a, "inner", "a")):
            held = _tree(self.a)
            self.assertEqual([], file_moves.copy([(self.a, dest)]).failed)
            self.assertEqual(held, _tree(dest), "the copy is not what the folder held before the paste")
        self.assertEqual([(self.a, self.a)], file_moves.copy([(self.a, self.a)], replace=True).skipped)

    def houdini_copying(self, name: str) -> tuple:
        """(process, part file): another Houdini halfway through its copy of the plate to `b/name`."""
        before = set(os.listdir(self.b))
        import PySide6
        packages = [os.path.dirname(os.path.dirname(module.__file__)) for module in (amaze, PySide6)]
        other = subprocess.Popen(
            [test_support.plain_python(), "-c", "import os, sys\nif os.name == 'nt':\n"    # Qt's DLLs ▸r/plain-python-qt
             "    os.add_dll_directory(os.path.join(os.path.dirname(sys.base_prefix), 'bin'))\n"
             "from amaze.core import file_moves, updater\n"
             "def half(_count):\n    print('half', flush=True)\n    input()\n"
             "updater.hold_session_lock()\n"
             "file_moves.start_session(updater.session_name(), updater.held_elsewhere)\n"
             "file_moves.write_copy(sys.argv[1], sys.argv[2], tick=half)",
             self.plate, os.path.join(self.b, name)],
            env=dict(os.environ, AMAZE=self.root, PYTHONPATH=os.pathsep.join(packages)),    # no `hou`
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
        self.addCleanup(other.__exit__, None, None, None)    # closes its pipes and waits for its end
        self.addCleanup(other.kill)
        self.assertEqual("half", other.stdout.readline().strip())
        part, = set(os.listdir(self.b)) - before
        return other, os.path.join(self.b, part)

    def start_houdini(self) -> None:
        """This Houdini opens Amaze as if just started, and the threads that starts have ended."""
        from amaze.utils import rc_calls
        if updater._session:
            updater._session[1].close()
        updater._session = None
        before = set(threading.enumerate())
        importlib.reload(rc_calls)
        self.addCleanup(updater._session[1].close)
        for thread in set(threading.enumerate()) - before:
            thread.join(10)

    @unittest.skipUnless(hou, "Houdini is not loaded")
    def test_fm05_the_next_start_removes_a_crashed_copys_part_file_and_no_other_file(self):
        with mock.patch.object(updater, "install_root", lambda: self.root), \
                mock.patch.object(updater, "_session", None), \
                mock.patch.object(file_moves, "_session", file_moves._session):
            running, live = self.houdini_copying("running.exr")
            crashed, left = self.houdini_copying("crashed.exr")
            unrecorded = os.path.join(self.b, ".mine.exr.abcd1234" + file_moves.PART)
            test_support.write_text(unrecorded, "the user's")
            crashed.kill()    # as a crash: nothing of its own runs
            crashed.wait()
            with mock.patch.object(hostos, "volume_unreachable", lambda _path: True):
                self.start_houdini()
            self.assertTrue(os.path.exists(left), "a drive that is not mounted was written to")
            self.start_houdini()
            self.assertFalse(os.path.exists(left), "the part file of the crashed copy was left")
            self.assertTrue(os.path.exists(live), "the part file another Houdini is writing was removed")
            self.assertTrue(os.path.exists(unrecorded), "a file Amaze did not record was removed")
            record = file_moves.parts_record()
            held = hostos.peer_read(record).document
            self.assertEqual([live], list(held), "the record is not the one copy still running")
            hostos.write_json_atomic(record, dict(held, **{self.plate: "no Houdini"}))
            self.start_houdini()
            self.assertEqual("plate", _read(self.plate), "a recorded path that is no part file was removed")
            self.assertEqual([live], list(hostos.peer_read(record).document))
            with mock.patch.object(hostos, "rename_over", mock.Mock(side_effect=OSError("cut off"))):
                during = []    # the record while the plate is copied, its own write having been cut off
                self.assertTrue(file_moves.write_copy(
                    self.plate, self.moved_to, tick=lambda _count: during.append(_read(record))))
            self.assertEqual([_read(record)], during, "a write of the record that was cut off changed it")
            self.assertEqual({live: held[live]}, hostos.peer_read(record).document)
            running.communicate("\n")    # the other Houdini's copy goes on to its end
            self.assertEqual("plate", _read(os.path.join(self.b, "running.exr")))
            self.assertEqual({}, hostos.peer_read(record).document, "an ended copy is still recorded")


class AFolderMovesWholeTest(_Folders):

    def test_fm33_a_folder_moves_whole_on_every_drive_and_never_onto_a_taken_name(self):
        test_support.put(self.a, "inner/deep.exr", "deep")
        os.makedirs(os.path.join(self.a, "empty"))
        held, to = _tree(self.a), os.path.join(self.b, "a")

        def no_such_rename(_source, dest):
            raise hostos.NoExclusiveRename(errno.ENOTSUP, "no such rename", dest)
        two_drives = mock.patch.object(file_moves, "same_drive", return_value=False)
        for way, there in (("one drive", contextlib.nullcontext()), ("two drives", two_drives), (
                "exFAT", mock.patch.object(hostos, "rename_exclusive", no_such_rename))):
            with self.subTest(way), there:
                self.assertEqual([(self.a, to)], file_moves.move([(self.a, to)]).moved)
                self.assertEqual((held, ["a"], False), (_tree(to), os.listdir(self.b), os.path.exists(self.a)))
                os.makedirs(self.a)    # an empty folder holds the name
                self.assertEqual([(to, self.a)], file_moves.move([(to, self.a)]).skipped)
                self.assertEqual((held, []), (_tree(to), os.listdir(self.a)))
                os.rmdir(self.a)
                self.assertEqual([(to, self.a)], file_moves.move([(to, self.a)]).moved)

        real = file_moves.write_copy

        def refused(source, *args, **options):
            if source.endswith("deep.exr"):
                raise OSError(errno.EIO, "unreadable")
            return real(source, *args, **options)
        with two_drives:    # a file that cannot be copied, and a stop: the folder stays where it was
            with mock.patch.object(file_moves, "write_copy", refused):
                failed = file_moves.move([(self.a, to)]).failed
            with self.assertRaises(file_moves.Stopped):
                file_moves.copy_across(self.a, to, stopped=lambda: True)
            self.assertIn("deep.exr", failed[0][1])
            self.assertEqual((held, []), (_tree(self.a), os.listdir(self.b)))

            def one_name(source, *args, **options):    # a drive that reads `Deep.exr` and `deep.exr` as one
                return not source.endswith("deep.exr") and real(source, *args, **options)

            def saved(_count):    # another program saves over a file of the folder during the copy
                test_support.write_text(os.path.join(self.a, "inner", "deep.exr"), "a newer save")
            for write, tick, why in ((one_name, None, messages.COPY_SAME_NAME), (real, saved, messages.COPY_CHANGED)):
                with self.subTest(why), mock.patch.object(file_moves, "write_copy", write):
                    self.assertEqual([(self.a, "deep.exr: " + why)], file_moves.move([(self.a, to)], tick).failed)
                    self.assertEqual((held, []), (_tree(self.a), os.listdir(self.b)))
            self.assertEqual("a newer save", _read(os.path.join(self.a, "inner", "deep.exr")))

            def late(_count):    # another program saves into the folder during the copy
                test_support.write_text(os.path.join(self.a, "late.exr"), "late")
            kept = file_moves.move([(self.a, to)], late).failed
        self.assertIn(messages.MOVE_KEPT_BOTH.split("%s")[0], kept[0][1])
        self.assertEqual((held, "late"), (_tree(to), _read(os.path.join(self.a, "late.exr"))))


class SceneWorkIsNeverLostTest(_Folders):

    @unittest.skipUnless(hou, "Houdini is not loaded")
    def test_fm10_the_scene_open_in_houdini_is_never_moved(self):
        other = os.path.join(self.a, "other.exr")
        test_support.write_text(other, "other")
        pairs, kept = file_moves.targets([self.plate, other], self.b, scene=self.plate)
        self.assertEqual(([(other, os.path.join(self.b, "other.exr"))], [self.plate]), (pairs, kept))
        moved = [(self.plate, self.moved_to), pairs[0]]    # then the moved plate is opened as the scene
        self.assertEqual(([pairs[0][::-1]], moved[:1]), file_moves.back(moved, scene=self.moved_to),
                         "(what an undo moves back, the moves it leaves) with a moved file open as the scene")
        section, why = self.section_on(self.a), messages.MOVE_OPEN_SCENE % "plate.exr"
        self.select("plate.exr", "other.exr")

        def binned(paths):
            """`file_moves.to_trash` into a folder of the scratch root: each file's place there."""
            return {path: shutil.move(path, os.path.join(self.root, os.path.basename(path)))
                    for path in paths}
        with mock.patch.object(scene_captures, "current_scene_path", return_value=self.plate), \
                mock.patch.object(file_moves, "to_trash", binned), test_support.captured_log() as log:
            self.assertTrue(section.move_files_to(self.b))
            test_support.pump_until(lambda: not file_moves.mover.busy())
            test_support.listed(self.pane.file_files_model)
            scene = self.select("plate.exr")
            section.menu_trash(scene, scene[0])
            test_support.pump_until(lambda: not file_moves.mover.busy())
        self.assertEqual((["plate.exr"], ["other.exr"], [messages.MOVE_DONE % ("1 file", "b")
                                                         + " " + why, why]),
                         (os.listdir(self.a), os.listdir(self.b), log.messages("refuse")),
                         "(folder a, folder b, what the user was told) after a move and Move To Trash "
                         "of the open scene")
        self.assertEqual(([], [self.a]), file_moves.leave_scene([self.a], self.plate),
                         "(what goes, what stays) of the folder the open scene is in")

    def test_fm11_a_file_another_program_holds_is_tried_again_then_left_and_reported(self):
        real, refusals = hostos.rename_exclusive, [2]

        def held(source, dest):
            if refusals[0]:
                refusals[0] -= 1
                raise PermissionError(errno.EACCES, "in use")
            return real(source, dest)
        with mock.patch.object(hostos, "is_windows", return_value=True), \
                mock.patch.object(hostos, "rename_exclusive", held):
            self.assertEqual([(self.plate, self.moved_to)], file_moves.move([(self.plate, self.moved_to)]).moved)
            refusals[0] = 100    # held for good
            failed = file_moves.move([(self.moved_to, self.plate)]).failed
        self.assertEqual([self.moved_to], [source for source, _why in failed])
        self.assertEqual("plate", _read(self.moved_to))


class WhatAMoveDoesTest(_Folders):

    def library(self) -> tuple:
        """(prefs, another user's id): a new library in the scratch root, its fixture user open."""
        test_support.reset_database_singletons()
        self.addCleanup(test_support.reset_database_singletons)
        prefs = types.SimpleNamespace(dir=os.path.join(self.root, "library") + os.sep,
                                      library_user=test_support.FIXTURE_USER)
        os.makedirs(prefs.dir)
        test_support.with_fixture_user(prefs.dir)
        return prefs, users.create(prefs, "Other")

    def store(self, prefs, other, path) -> None:
        """A comment, an icon, a capture and both users' hearts for the file `path`."""
        key = captures.file_key(prefs, path)
        held = library_db.document(prefs, locations.FILES)
        held.put(locations.COMMENTS, key, {"items": [{"t": "text", "text": "kept"}]})
        held.put(locations.ICONS, key, {"name": "activity"})
        library_db.save(prefs, locations.FILES)
        for user in (other, test_support.FIXTURE_USER):
            prefs.library_user = user
            self.assertTrue(locations.set_favourites(prefs, {path: True}))
        test_support.write_text(captures.file_path(prefs, key), "picture")

    @staticmethod
    def stored(prefs, path) -> tuple:
        """(comment, icon, capture, how many hearts) stored for the file `path`."""
        key, star = captures.file_key(prefs, path), locations._file_star_key(prefs, path)
        held = library_db.document(prefs, locations.FILES)
        return (bool(held.get(locations.COMMENTS, key)), bool(held.get(locations.ICONS, key)),
                captures.exists(captures.file_path(prefs, key)),
                sum(star in own for own in held.everyones(locations.FAVORITES).values()))

    def test_fm34_what_is_stored_for_the_files_in_a_moved_folder_follows_them(self):
        deep = test_support.put(self.a, "inner/deep.exr", "deep")
        with mock.patch.object(hostos, "_home_root", return_value=hostos.canonical_path_key(self.root)):
            prefs, other = self.library()
            prefs.library_user = other
            self.assertTrue(locations.register(prefs, os.path.dirname(deep)))    # only the other user's
            for path in (self.plate, deep):    # the plate is in no location
                self.store(prefs, other, path)
            to = os.path.join(self.b, "renamed")
            file_moves.mover.start([(self.a, to)], prefs, lambda *_: None, lambda _r: None)
            _wait_for_the_mover()
            prefs.library_user = other
            self.assertEqual(((True, True, True, 2), (True, True, True, 2), (False, False, False, 0),
                              [hostos.canonical_path_key(os.path.join(to, "inner"))]),
                             (self.stored(prefs, os.path.join(to, "plate.exr")),
                              self.stored(prefs, os.path.join(to, "inner", "deep.exr")),
                              self.stored(prefs, self.plate),
                              [path.rstrip("/") for path in locations.paths(prefs)]),
                             "(comment, icon, capture, hearts) of the plate and of the file in a location in "
                             "the folder, of the plate's old path; then the other user's locations")

    def test_fm20_a_moved_file_keeps_its_data_for_every_user_and_a_copy_gets_none(self):
        prefs, other = self.library()
        self.assertTrue(locations.register(prefs, self.root))
        self.store(prefs, other, self.plate)
        kept = (True, True, True, 2)

        def data(path):
            return self.stored(prefs, path)
        slate, slate_to = os.path.join(self.a, "slate.exr"), os.path.join(self.b, "slate.exr")
        test_support.write_text(slate, "slate")
        test_support.write_text(captures.file_path(prefs, captures.file_key(prefs, slate)), "its")
        file_moves.mover.start([(self.plate, self.moved_to), (slate, slate_to)], prefs,
                               lambda *_: None, lambda _r: None)
        _wait_for_the_mover()
        self.assertEqual(kept, data(self.moved_to))
        self.assertTrue(data(slate_to)[2], "the second moved file's capture stayed behind")
        copied = os.path.join(self.a, "plate.exr")
        file_moves.mover.start([(self.moved_to, copied)], prefs, lambda *_: None, lambda _r: None,
                               copying=True)
        _wait_for_the_mover()
        self.assertEqual("plate", _read(copied))
        self.assertEqual((False, False, False, 0), data(copied))
        last, quit_to = os.path.join(self.a, "last.exr"), os.path.join(self.root, "plate.exr")
        test_support.write_text(last, "last")
        real = file_moves._move_one

        def held_on_last(source, dest, tick, stopped):
            while source == last and not stopped():    # held until Houdini quits mid-move
                time.sleep(0.01)
            if stopped():
                raise file_moves.Stopped()
            return real(source, dest, tick, stopped)
        with mock.patch.object(file_moves, "_move_one", held_on_last), \
                mock.patch.object(file_moves, "rekey_moved_files",
                                  wraps=file_moves.rekey_moved_files) as rekey:
            file_moves.mover.start([(self.moved_to, quit_to), (last, last + ".b")], prefs,
                                   lambda *_: None, lambda _r: None)
            deadline = time.monotonic() + 5
            while not os.path.exists(quit_to) and time.monotonic() < deadline:
                time.sleep(0.01)
            file_moves.mover.shutdown()    # the quit: no event is delivered before it
            _app.processEvents()    # the queued move_finished, after the quit's re-key
        self.assertEqual(kept, data(quit_to), "a quit mid-move left the moved file's data behind")
        self.assertEqual(1, rekey.call_count, "the move was re-keyed twice")
        one, one_to, stuck = (os.path.join(self.a, "one.exr"), os.path.join(self.b, "one.exr"),
                              os.path.join(self.a, "stuck.exr"))
        for path in (one, stuck):
            test_support.write_text(path, "file")
        held = library_db.document(prefs, locations.FILES)
        held.put(locations.COMMENTS, captures.file_key(prefs, one), {"items": [{"t": "text", "text": "one"}]})
        library_db.save(prefs, locations.FILES)
        release = threading.Event()

        def stuck_in_one_call(source, dest, tick, stopped):
            if source == stuck:
                release.wait(5)    # one call into the disk that ignores the stop
            return real(source, dest, tick, stopped)
        with mock.patch.object(file_moves, "_move_one", stuck_in_one_call), \
                mock.patch.object(file_moves.workers, "stop"):    # the worker outlives the quit's wait
            file_moves.mover.start([(one, one_to), (stuck, stuck + ".b")], prefs,
                                   lambda *_: None, lambda _r: None)
            worker = file_moves.mover._worker
            deadline = time.monotonic() + 5
            while not os.path.exists(one_to) and time.monotonic() < deadline:
                time.sleep(0.01)
            file_moves.mover.shutdown()
            release.set()
            worker.wait(5000)
        self.assertTrue(held.get(locations.COMMENTS, captures.file_key(prefs, one_to)),
                        "a quit while the mover would not stop left a moved file's comment behind")
        files_guard = library_db.guard_of(prefs)
        for title, disk, keys in (
                ("the disk full at the first write", faults.FaultDisk(full_from=1),
                 {"shots/a.hip": "old/a.hip", "shots/b.hip": "old/b.hip"}),
                ("the capture's new name held", faults.FaultDisk(
                    busy=os.path.basename(captures.file_path(prefs, "old/c.hip"))),
                 {"shots/c.hip": "old/c.hip"}),
                ("the capture itself held", faults.FaultDisk(
                    busy=os.path.basename(captures.file_path(prefs, "shots/d.hip"))),
                 {"shots/d.hip": "old/d.hip"})):
            with self.subTest(title):
                for old in keys:
                    test_support.write_text(captures.file_path(prefs, old), "capture " + old)
                files_guard.disk = disk
                try:
                    moved = captures.move_file_captures(prefs, keys)
                finally:
                    files_guard.disk = guard.Disk()
                for old, new in keys.items():
                    where = new if new in moved else old
                    self.assertTrue(captures.exists(captures.file_path(prefs, where)),
                                    "the capture of %s is gone after a failed move" % old)
                    self.assertEqual("capture " + old, _read(captures.file_path(prefs, where)))

    @unittest.skipUnless(hou, "Houdini is not loaded")
    def test_fm21_a_move_tells_what_moved_what_was_skipped_and_what_failed_and_why(self):
        taken, gone = os.path.join(self.a, "taken.exr"), os.path.join(self.a, "gone.exr")
        test_support.write_text(taken, "mine")
        test_support.write_text(gone, "gone")
        test_support.write_text(os.path.join(self.b, "taken.exr"), "theirs")
        section = self.section_on(self.a)
        self.select("plate.exr", "taken.exr", "gone.exr")
        os.remove(gone)    # deleted by another program after it was selected
        with test_support.captured_log() as log:
            self.assertTrue(section.move_files_to(self.b))
            test_support.pump_until(lambda: not file_moves.mover.busy())
        self.assertEqual(("plate", "mine", "theirs"),
                         (_read(self.moved_to), _read(taken), _read(os.path.join(self.b, "taken.exr"))))
        told, = log.messages("refuse")
        moved_and_skipped, failed, why = told.partition("gone.exr" + messages.MOVE_FAILED.split("%s")[1])
        self.assertEqual((messages.MOVE_DONE % ("1 file", "b") + " "
                          + messages.MOVE_TAKEN % ("taken.exr", "b") + " ", True, True),
                         (moved_and_skipped, bool(failed), bool(why.strip("."))),
                         "(the moved and the skipped file as told, the failed file told, with its reason)")

    def test_fm22_undo_moves_the_last_moves_files_back(self):
        moved = file_moves.move([(self.plate, self.moved_to)]).moved
        self.assertEqual([(self.moved_to, self.plate)], file_moves.move(file_moves.back(moved)[0]).moved)
        self.assertEqual("plate", _read(self.plate))

    @unittest.skipUnless(hou, "Houdini is not loaded")
    def test_fm23_a_second_move_is_refused_while_one_runs(self):
        release = threading.Event()

        def held_copy(pairs, *args, **kwargs):
            release.wait(5)
            return file_moves.Result([], [], [])
        prefs = types.SimpleNamespace(dir="", library_user="")
        section = self.section_on(self.a)
        self.select("plate.exr")
        with mock.patch.object(file_moves, "copy", held_copy), test_support.captured_log() as log:
            self.assertTrue(file_moves.mover.start([(self.plate, self.moved_to)], prefs,
                                                   lambda *_: None, lambda _r: None, copying=True))
            self.assertFalse(file_moves.mover.start([(self.plate, self.moved_to)], prefs,
                                                    lambda *_: None, lambda _r: None))
            self.assertFalse(section.move_files_to(self.b), "a drop started a move while one runs")
            release.set()
            _wait_for_the_mover()
        self.assertFalse(file_moves.mover.busy())
        self.assertEqual(([messages.MOVE_BUSY], True), (log.messages("refuse"), os.path.exists(self.plate)),
                         "(what the user was told, the dropped file still in its folder)")

    def test_fm30_a_file_moved_during_a_library_switch_keeps_its_data_where_the_move_began(self):
        test_support.reset_database_singletons()
        self.addCleanup(test_support.reset_database_singletons)
        began, other = (os.path.join(self.root, name) + os.sep for name in ("library", "other"))
        for folder in (began, other):
            os.makedirs(folder)
            test_support.with_fixture_user(folder)
        there = types.SimpleNamespace(dir=began, library_user=test_support.FIXTURE_USER)
        self.assertTrue(locations.register(there, self.root))
        held = library_db.document(there, locations.FILES)
        held.put(locations.COMMENTS, captures.file_key(there, self.plate),
                 {"items": [{"t": "text", "text": "kept"}]})
        library_db.save(there, locations.FILES)
        test_support.write_text(captures.file_path(there, captures.file_key(there, self.plate)), "picture")
        prefs = types.SimpleNamespace(dir=began, library_user=test_support.FIXTURE_USER)    # the pane's
        release, real = threading.Event(), file_moves._move_one

        def held_move(source, dest, tick, stopped):
            release.wait(5)
            return real(source, dest, tick, stopped)
        with mock.patch.object(file_moves, "_move_one", held_move):
            file_moves.mover.start([(self.plate, self.moved_to)], prefs, lambda *_: None, lambda _r: None)
            prefs.dir = other    # the switch: the pane's settings name the other library now
            release.set()
            _wait_for_the_mover()
        self.assertEqual("plate", _read(self.moved_to))
        key = captures.file_key(there, self.moved_to)
        self.assertTrue(held.get(locations.COMMENTS, key), "the comment stayed under the file's old place")
        self.assertTrue(captures.exists(captures.file_path(there, key)),
                        "the capture stayed under the file's old place")

    def test_fm24_a_file_already_in_the_destination_folder_stays_where_it_is(self):
        self.assertEqual(([], []), file_moves.targets([self.plate], self.a))

    def test_fm25_a_moved_or_copied_file_keeps_its_dates(self):
        when = time.time() - 86400 * 30
        os.utime(self.plate, (when, when))
        for keep in (file_moves.write_copy, file_moves.copy_across):
            keep(self.plate, self.moved_to)
            self.assertAlmostEqual(when, os.path.getmtime(self.moved_to), delta=1, msg=keep.__name__)
            os.remove(self.moved_to)

    def test_fm31_two_files_of_one_job_with_the_same_name_do_not_replace_each_other(self):
        other = os.path.join(self.root, "c", "plate.exr")    # a second plate.exr, from another folder
        test_support.write_text(other, "other")
        pairs = [(self.plate, self.moved_to), (other, self.moved_to)]
        pasted = file_moves.copy(pairs, replace=True)    # Overwrite, answered for another name
        self.assertEqual((pairs[:1], pairs[1:]), (pasted.moved, pasted.skipped))
        self.assertEqual("plate", _read(self.moved_to))

        def write(source, part, _stopped):
            shutil.copyfile(source, part)
        made = file_moves.make(pairs[::-1], write, replace=True)    # the name is taken before the job
        self.assertEqual((pairs[1:], pairs[:1]), (made.moved, made.skipped))
        self.assertEqual("other", _read(self.moved_to))
        both = [(self.plate, self.moved_to), (self.moved_to, self.moved_to)]    # one is there already
        self.assertEqual(([], both), file_moves.copy(both, replace=True)[:2])
        self.assertEqual("other", _read(self.moved_to), "a file of the paste was replaced")

    @unittest.skipUnless(hou, "Houdini is not loaded")
    def test_fm35_what_is_pasted_into_the_folder_it_is_in_gets_a_copy_beside_it(self):
        for name in ("cube.bgeo.sc", "wood.v2/x.txt", "b/plate.exr"):
            test_support.write_text(os.path.join(self.a, name), name)
        section = self.section_on(self.a)
        row = self.pane.file_folders_model.index_of(hostos.canonical_path_key(self.a))
        self.addCleanup(QtGui.QGuiApplication.clipboard().clear)
        refused = mock.Mock(side_effect=AssertionError("a name was asked about"))
        with mock.patch.object(hou, "ui", types.SimpleNamespace(displayMessage=refused), create=True):
            for names in (("plate.exr", "cube.bgeo.sc", "wood.v2"), ("plate.exr", "wood.v2"),
                          ("plate copy.exr", "plate.exr")):    # the last two both take the next number
                copied = QtCore.QMimeData()
                copied.setUrls([QtCore.QUrl.fromLocalFile(os.path.join(self.a, name)) for name in names])
                QtGui.QGuiApplication.clipboard().setMimeData(copied)
                section.menu_paste([], row)
                test_support.pump_until(lambda: not file_moves.mover.busy())
        plates = ["plate%s.exr" % each for each in ("", " copy", " copy 2", " copy 3", " copy 4")]
        woods = ["wood.v2%s" % each for each in ("", " copy", " copy 2")]
        self.assertEqual(sorted(["b", "cube.bgeo.sc", "cube copy.bgeo.sc"] + plates + woods),
                         sorted(os.listdir(self.a)))
        self.assertEqual({"plate"}, {_read(os.path.join(self.a, name)) for name in plates})
        self.assertEqual([["x.txt"]] * 3, [_tree(os.path.join(self.a, name)) for name in woods])

    def test_fm32_a_copy_gets_its_dates_and_flags_once_it_has_its_own_name(self):
        stamped = []    # (the file given the dates and flags, the part files beside it)
        dated = shutil.copystat

        def copystat(source, target):
            stamped.append((target, self.leftovers()))
            dated(source, target)
        with mock.patch.object(file_moves.shutil, "copystat", copystat):
            self.assertTrue(file_moves.write_copy(self.plate, self.moved_to))
        self.assertEqual([(self.moved_to, [])], stamped)

    def test_fm26_a_pasted_folder_arrives_whole_and_a_name_in_use_is_merged(self):
        os.makedirs(os.path.join(self.a, "empty"))
        test_support.write_text(os.path.join(self.a, "deep", "x.txt"), "x")
        into = os.path.join(self.b, "a")
        self.assertEqual(2, len(file_moves.copy([(self.a, into)]).moved))
        self.assertEqual(_tree(self.a), _tree(into))
        test_support.write_text(os.path.join(into, "plate.exr"), "theirs")
        test_support.write_text(os.path.join(self.a, "new.exr"), "new")
        merged = file_moves.copy([(self.a, into)])
        self.assertEqual([os.path.join(into, "new.exr")], [dest for _source, dest in merged.moved])
        self.assertEqual("theirs", _read(os.path.join(into, "plate.exr")))
        file_moves.copy([(self.a, into)], replace=True)
        self.assertEqual("plate", _read(os.path.join(into, "plate.exr")))
        linked = os.path.join(self.a, "linked")
        try:
            os.symlink(os.path.join(self.a, "deep"), linked, target_is_directory=True)
        except OSError:
            self.skipTest("this account cannot make a link")
        alone = file_moves.copy([(self.a, os.path.join(self.b, "alone"))])
        self.assertEqual(([(linked, messages.COPY_LINKED_FOLDER)], False),
                         (alone.failed, os.path.lexists(os.path.join(self.b, "alone", "linked"))))


def _picture(path, value, pixel):
    """A 4 px grey picture of `value` in `pixel` type (`half`, `uint8`), written by OpenImageIO."""
    import OpenImageIO as oiio
    picture = oiio.ImageBuf(oiio.ImageSpec(4, 4, 3, oiio.TypeDesc(pixel)))
    oiio.ImageBufAlgo.fill(picture, (value,) * 3)
    picture.write(path)
    return path


def _grey(path):
    """The picture's first pixel as 0 to 255."""
    import OpenImageIO as oiio
    return round(oiio.ImageBuf(path).getpixel(0, 0)[0] * 255)


def _writer(key):
    """What Convert Image hands the move engine: each picture through the Conversion Engine."""
    return lambda source, part, stopped: conversion.convert_one(
        conversion.PICTURE, conversion.Item(source, conversion.FILE, source), key, {"path": part}, stopped)


def _convert(source, key):
    """`source` converted by Convert Image's engine to the format `key`; the new file's path."""
    dest = pictures.destination(source, pictures.by_key(key))
    file_moves.make([(source, dest)], _writer(key))
    return dest


class ConvertImageTest(_Folders):

    def test_fm27_a_converted_picture_is_written_beside_the_original_which_is_kept(self):
        source = _picture(os.path.join(self.a, "wood.exr"), 0.2, "half")
        with open(source, "rb") as handle:
            before = handle.read()
        self.assertEqual(os.path.join(self.a, "wood.png"), _convert(source, "png"))
        self.assertEqual(os.path.join(self.a, "wood.tx"), _convert(source, "tx"))
        with open(source, "rb") as handle:
            self.assertEqual(before, handle.read())
        self.assertEqual(["plate.exr", "wood.exr", "wood.png", "wood.tx"], sorted(os.listdir(self.a)))
        tif = _picture(os.path.join(self.a, "wood.tif"), 0.6, "uint8")
        for key, kept, grey in (("png", source, 124), ("tif", tif, 153)):    # two pictures, one new name
            fmt = pictures.by_key(key)
            dest = pictures.destination(source, fmt)
            other = tif if kept == source else source
            result = file_moves.make([(other, dest), (kept, dest)][::-1 if key == "png" else 1],
                                     _writer(key), replace=True)
            self.assertEqual(([(kept, dest)], [(other, dest)], grey),
                             (result.moved, result.skipped, _grey(dest)),
                             "(converted, name in use, the picture's grey) for two pictures made into one "
                             "%s with Overwrite answered" % fmt.label)

    def test_fm28_a_float_picture_becomes_srgb_in_png_and_others_keep_their_values(self):
        linear = _picture(os.path.join(self.a, "linear.exr"), 0.2, "half")
        whole = _picture(os.path.join(self.a, "whole.tga"), 0.2, "uint8")    # no colour tag
        self.assertEqual(124, _grey(_convert(linear, "png")))    # 0.2 linear is 124 in sRGB
        self.assertEqual(51, _grey(_convert(whole, "png")))
        self.assertEqual(51, _grey(_convert(linear, "tif")))


class MoveToTrashTest(_Folders):

    def test_fm29_a_file_moved_to_the_trash_comes_back_with_undo_move(self):
        files, done = [self.plate], []
        prefs = types.SimpleNamespace(dir="", library_user="")
        with contextlib.ExitStack() as stack:
            if hostos.is_macos():    # the suite never drives the real Finder: one stands in for it
                files.append(os.path.join(self.a, "kept.exr"))
                test_support.write_text(files[1], "kept")
                stack.enter_context(mock.patch.object(hostos.subprocess, "run", self._finder))
            file_moves.mover.start([(path, "") for path in files], prefs, lambda *_: None,
                                   done.append, trashing=True)    # elsewhere Qt's own trash
            _wait_for_the_mover()
        (source, place), = done[0].moved
        record = os.path.join(os.path.dirname(os.path.dirname(place)), "info",
                              os.path.basename(place) + ".trashinfo")    # Linux: the trash's own record
        self.assertEqual(self.plate, source)
        self.assertFalse(os.path.exists(self.plate), "the file is still in its folder")
        if hostos.is_macos():
            self.assertEqual([(files[1], messages.TRASH_NOT_ALLOWED)], done[0].failed)
        file_moves.mover.start(file_moves.back(done[0].moved)[0], prefs, lambda *_: None, done.append,
                               restoring=True)
        _wait_for_the_mover()
        self.assertEqual("plate", _read(self.plate))
        self.assertFalse(os.path.exists(record), "the trash still lists the file brought back")

    def _finder(self, argv, **_options):
        """The Finder's answer to `hostos.finder_trash`: the first file trashed, the next refused."""
        bin_ = os.path.join(self.root, "trash")
        os.makedirs(bin_)
        first = argv[-2]
        os.rename(first, os.path.join(bin_, os.path.basename(first)))
        answer = "+%s\n-%d Not authorized to send Apple events to Finder.\n" % (
            os.path.join(bin_, os.path.basename(first)), hostos.FINDER_NOT_ALLOWED)
        return mock.Mock(returncode=0, stdout=answer, stderr="")


if __name__ == "__main__":
    unittest.main()
