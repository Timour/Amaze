"""Updates and the library's version: one test per requirement in docs/requirements/updates.md."""

import contextlib
import errno
import hashlib
import importlib
import io
import json
import os
import re
import shutil
import stat
import subprocess
import tempfile
import threading
import types
import unittest
import zipfile
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import shiboken6  # noqa: E402
from PySide6 import QtCore, QtWidgets  # noqa: E402

from amaze import amazetheme, messages  # noqa: E402
from amaze.core import (debug, guard, library_db, library_policy, library_settings,  # noqa: E402
                        matx_sources, updater, users)
from amaze.helpers import helpers, hostos  # noqa: E402
from amaze.prefs import persistence  # noqa: E402
from amaze.prefs import prefs as prefs_mod  # noqa: E402
from amaze.tests import faults, test_support  # noqa: E402

URL = "https://example.invalid/Amaze-9.9.zip"
ENTRIES = updater.INSTALL_ENTRIES


def release(version="9.9", drop=(), extra=None) -> bytes:
    """A release archive as the store serves it: the repo under one folder."""
    archive = io.BytesIO()
    with zipfile.ZipFile(archive, "w") as bundle:
        for entry in ENTRIES:
            if entry not in drop:
                bundle.writestr("Amaze/%s" % (entry if "." in entry else entry + "/a.txt"), version)
        for name, data in (extra or {}).items():
            bundle.writestr(name, data)
    return archive.getvalue()


def latest(archive: bytes, version="9.9", library=None) -> dict:
    """The store's `amaze/latest.json` naming `archive` as release `version`."""
    return {"version": version, "zip": "amaze/%s/amaze-%s.zip" % (version, version),
            "size": len(archive), "digest": "sha256:" + hashlib.sha256(archive).hexdigest(),
            "library": library}


def full_disk(under: str):
    """`shutil.copytree` that fails as on a full disk for a source in a folder named `under`."""
    real = shutil.copytree

    def copy(source, target, *args, **how):
        if under in source.replace(os.sep, "/").split("/"):
            raise OSError(errno.ENOSPC, "No space left on device", target)
        return real(source, target, *args, **how)
    return copy if under else mock.Mock(side_effect=OSError(errno.ENOSPC, "No space left"))


@contextlib.contextmanager
def esc_during_download(name):
    """`helpers.download_operation` with Esc pressed at the first piece of the download."""
    def on_bytes(read, total):
        raise OSError(messages.DOWNLOAD_STOPPED)
    yield on_bytes


class _Install(unittest.TestCase):
    """An installed Amaze holding one add-on, beside another file of the user's."""

    def setUp(self):
        self.dir = tempfile.mkdtemp(prefix="amaze_updates_")
        self.addCleanup(shutil.rmtree, self.dir, True)
        self.install = os.path.join(self.dir, "Amaze")
        self.reset()
        test_support.put(self.dir, "the user's.txt", "kept")

    def reset(self) -> None:
        """The old Amaze, whole, with its add-on, and nothing beside it."""
        shutil.rmtree(self.install, True)
        shutil.rmtree(self.install + guard.ASIDE, True)
        self.lay_out(self.install, "old")
        test_support.put(self.install, "addons/example/otls/one.hda", "add-on")

    def lay_out(self, folder, version) -> None:
        for entry in ENTRIES:
            test_support.put(folder, entry if "." in entry else entry + "/a.txt", version)

    def version_in(self, folder):
        """The version every entry of the Amaze in `folder` holds, with its add-on; None if not whole."""
        found = {test_support.library_state(folder).get(e if "." in e else e + "/a.txt")
                 for e in ENTRIES}
        add_on = os.path.isfile(os.path.join(folder, "addons", "example", "otls", "one.hda"))
        return found.pop().decode() if len(found) == 1 and add_on and None not in found else None

    def found(self, payload, size=None, digest=None, body=None) -> updater.Update:
        test_support.serve(self, lambda url, headers: payload if body is None else body)
        return updater.Update(updater.NEWER, version="9.9", url=URL, sentence="newer",
                              size=len(payload) if size is None else size,
                              digest=("sha256:" + hashlib.sha256(payload).hexdigest())
                              if digest is None else digest)

    def state(self) -> dict:
        return test_support.library_state(self.dir)

    def refused(self, found, *patches) -> str:
        """The install of `found`, with `(object, name, value)` patches, changes no file."""
        before = self.state()
        with contextlib.ExitStack() as stack:
            for target, name, value in patches:
                stack.enter_context(mock.patch.object(target, name, value))
            with self.assertRaises(OSError) as caught:
                updater.install(found, self.install)
        self.assertEqual(before, self.state(), "a refused update changed a file")
        return str(caught.exception)


class UpdateTest(_Install):

    def test_up01_an_update_cut_off_anywhere_leaves_one_whole_amaze(self):
        staged = os.path.join(self.dir, "Amaze.update", "staged")
        counting = faults.FaultDisk()
        self.lay_out(staged, "new")
        updater.apply_update(staged, self.install, disk=counting)
        between = []
        for step in range(1, counting.steps + 1):
            with self.subTest(crash_at=step):
                self.reset()
                self.lay_out(staged, "new")
                with self.assertRaises(faults.Cut):
                    updater.apply_update(staged, self.install, faults.FaultDisk(cut_at=step))
                if os.path.isdir(self.install):
                    self.assertIn(self.version_in(self.install), ("old", "new"))
                else:
                    between.append(step)
                    self.assertEqual("old", self.version_in(self.install + guard.ASIDE))
        self.assertEqual(1, len(between), "more than the one instant between the two renames")
        shutil.rmtree(staged, True)
        self.reset()
        self.refused(self.found(release()), (helpers, "download_operation", esc_during_download))
        self.refused(self.found(release()), (shutil, "copytree", full_disk("")))
        test_support.put(self.dir, "Amaze.update/staged/scripts/a.txt", "another Houdini's")
        with hostos.file_lock(self.install) as held:    # that Houdini is installing now
            self.assertTrue(held)
            self.assertEqual(messages.UPDATE_ALREADY_RUNNING, self.refused(self.found(release())))
        updater.install(self.found(release()), self.install)
        self.assertEqual(["Amaze", "Amaze.update", "the user's.txt"], sorted(os.listdir(self.dir)),
                         "another update's folder was removed, or this one's left")

    def test_up02_only_a_complete_download_matching_the_release_installs(self):
        payload = release()
        published = latest(payload)
        test_support.serve(self, lambda url, headers: published if url.endswith(".json") else payload)
        found = updater.check("1.0")
        self.assertEqual(("https://amazelib.com/store/amaze/9.9/amaze-9.9.zip", len(payload),
                          published["digest"]), (found.url, found.size, found.digest))
        updater.install(found, self.install)
        self.assertEqual("9.9", self.version_in(self.install))
        short = test_support.Reply(payload[:-50], {"Content-Length": str(len(payload))})
        cases = {"short": (None, None, short),
                 "another size": (len(payload) + 1, None, None),
                 "another checksum": (None, "sha256:" + "0" * 64, None),
                 "no checksum": (None, "", None),
                 "a checksum Amaze cannot compute": (None, "md9:00", None)}
        for name, (size, digest, body) in cases.items():
            with self.subTest(name):
                self.refused(self.found(payload, size, digest, body))

    def test_up03_nothing_is_written_outside_its_folder_and_oversize_is_refused(self):
        self.refused(self.found(release(extra={"Amaze/../../escaped.txt": "x"})))
        with self.subTest("a download bigger than a release"):
            self.refused(self.found(release()), (updater, "MAX_DOWNLOAD_BYTES", 100))
        with self.subTest("an archive unpacking bigger than a release"):
            self.refused(self.found(release()), (updater, "MAX_UNPACKED_BYTES", 10))

    def test_up04_an_update_installs_only_amazes_own_files(self):
        updater.install(self.found(release(extra={"Amaze/README.md": "x", "Amaze/tools/t": "x"})),
                        self.install)
        self.assertEqual(sorted(ENTRIES + ("addons",)), sorted(os.listdir(self.install)))
        self.refused(self.found(release("9.10", drop=("toolbar",))))

    def test_up27_an_update_goes_in_while_another_program_holds_a_new_file_a_moment(self):
        staged = os.path.join(self.dir, "Amaze.update", "staged")
        self.lay_out(staged, "new")
        held = open(os.path.join(staged, "scripts", "a.txt"))    # no delete sharing ▸r/held-file-blocks-folder-rename
        self.addCleanup(held.close)
        threading.Timer(0.2, held.close).start()
        updater.apply_update(staged, self.install)
        self.assertEqual("new", self.version_in(self.install))

    @contextlib.contextmanager
    def undeletable(self, folder):
        """While inside, `folder` cannot be deleted, though it can be renamed with what it is in."""
        if hostos.is_windows():    # it deletes no library in use ▸r/undeletable-folder-renames
            import _ctypes
            import ctypes
            library = os.path.join(folder, "held.dll")
            shutil.copyfile(os.path.join(os.environ["SystemRoot"], "System32", "version.dll"), library)
            loaded = ctypes.WinDLL(library)
            try:
                yield
            finally:
                _ctypes.FreeLibrary(loaded._handle)
            return
        held = os.open(folder, os.O_RDONLY)    # by its handle: an update renames it meanwhile
        os.fchmod(held, 0o500)
        try:
            yield
        finally:
            os.fchmod(held, 0o700)
            os.close(held)

    def test_up99_an_old_folder_that_cannot_be_deleted_fails_and_blocks_no_update(self):
        def update(version):
            found = self.found(release(version))
            found.version = version
            with mock.patch.object(updater, "install_root", lambda: self.install):
                return updater.try_install(found)
        stays = self.install + guard.ASIDE
        installed, named = messages.UPDATE_INSTALLED, messages.UPDATE_OLD_FOLDER_STAYS % stays
        with self.undeletable(os.path.join(self.install, "scripts")):
            for version in ("9.9", "9.10"):    # the second meets the folder the first one left
                self.assertEqual((True, installed % version + named), update(version))
                self.assertEqual(version, self.version_in(self.install))
                self.assertEqual(["Amaze", "Amaze.replacing", "the user's.txt"], sorted(os.listdir(self.dir)))
            os.rename(self.install, stays + ".2")    # the next update crashes between its two renames
            guard.finish_swap(self.install)
            self.assertEqual("9.10", self.version_in(self.install), "an older folder was put back")
        if hostos.is_windows():
            for path in (self.install, os.path.join(self.install, "scripts", "a.txt")):
                os.chmod(path, stat.S_IREAD)    # the read-only flag, which stops a delete there
        self.assertEqual((True, installed % "9.11"), update("9.11"))
        self.assertEqual(["Amaze", "the user's.txt"], sorted(os.listdir(self.dir)))

    def test_up26_an_update_installs_no_test_suite(self):
        material = "Amaze/scripts/python/amaze/tests/assets/library/materials/a__1/1.mat"
        updater.install(self.found(release(extra={material: "nodes"})), self.install)
        self.assertEqual(([], True), (
            [here for here, _folders, _files in os.walk(self.install) if os.path.basename(here) == "tests"],
            os.path.isfile(os.path.join(self.install, "scripts", "a.txt"))))

    def test_up28_the_next_update_removes_the_folder_a_cut_off_update_left(self):
        test_support.put(self.dir, "Amaze.update.k3x9_a1b/staged.unpacked/Amaze/scripts/a.txt", "half")
        test_support.put(self.dir, "Amaze.update.q7w2_c3d/staged/scripts/a.txt", "half")
        test_support.put(self.dir, "Amaze2.update.z8y7_e5f/staged/scripts/a.txt", "another install's")
        with hostos.file_lock(self.install) as held:    # an update of this install is running
            self.assertTrue(held)
            self.refused(self.found(release()))
        updater.install(self.found(release()), self.install)
        self.assertEqual(["Amaze", "Amaze2.update.z8y7_e5f", "the user's.txt"],
                         sorted(os.listdir(self.dir)))

    def other_houdini(self) -> subprocess.Popen:
        """Another process that has the Amaze at `self.install` open, killed when the test ends."""
        package = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        other = subprocess.Popen(
            [test_support.plain_python(), "-c", "from amaze.core import updater\n"
             "updater.hold_session_lock()\nprint(updater._session[0], flush=True)\ninput()"],
            env=dict(os.environ, AMAZE=self.install, PYTHONPATH=package),
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
        self.addCleanup(other.__exit__, None, None, None)    # closes its pipes and waits for its end
        self.addCleanup(other.kill)
        self.assertIn(".session.", other.stdout.readline())
        return other

    def test_up98_no_update_goes_in_while_another_houdini_has_this_amaze_open(self):
        from amaze.utils import rc_calls
        fetch = mock.Mock(side_effect=AssertionError("downloaded"))
        with mock.patch.object(updater, "install_root", lambda: self.install), \
                mock.patch.object(updater, "_session", None):
            importlib.reload(rc_calls)    # this Houdini opens Amaze
            self.assertIsNotNone(updater._session)
            self.addCleanup(updater._session[1].close)
            other = self.other_houdini()
            self.assertEqual(messages.UPDATE_AMAZE_OPEN_ELSEWHERE, self.refused(
                self.found(release()), (updater, "fetch_and_stage", fetch)))
            other.kill()    # as a crash: nothing of its own runs
            other.wait()
            updater.install(self.found(release()), self.install)
            self.assertEqual("9.9", self.version_in(self.install))
            opened = []
            self.assertEqual(messages.UPDATE_AMAZE_OPEN_ELSEWHERE, self.refused(
                self.found(release("9.10")), (updater, "_load_running_release",    # after the download
                                              lambda: opened.append(self.other_houdini()))))
            opened[0].communicate()    # its input ends, and so does it, as a Houdini that is closed
            updater.install(self.found(release("9.10")), self.install)
            self.assertEqual("9.10", self.version_in(self.install))

    def test_up05_an_update_keeps_every_add_on_or_installs_nothing(self):
        updater.install(self.found(release()), self.install)
        self.assertEqual("9.9", self.version_in(self.install), "the add-on was not kept")
        self.refused(self.found(release("9.10")), (shutil, "copytree", full_disk("addons")))

    def test_up58_an_update_keeps_what_else_is_in_the_install_folder_or_installs_nothing(self):
        users_own = {".git/objects/ab/cd": b"an object", "my shelves/mine.shelf": b"shelf",
                     "notes.txt": b"notes"}
        for name, data in users_own.items():
            test_support.put(self.install, name, data)
        updater.install(self.found(release()), self.install)
        self.assertEqual("9.9", self.version_in(self.install))
        after = test_support.library_state(self.install)
        self.assertEqual(users_own, {name: after.get(name) for name in users_own})
        said = self.refused(self.found(release("9.10")), (shutil, "copytree", full_disk(".git")))
        self.assertIn("No space left on device", said)
        test_support.put(self.install + guard.ASIDE, "only here/a.txt", "x")    # an older Amaze's cut-off swap
        updater.install(self.found(release("9.11")), self.install)
        self.assertTrue(os.path.isfile(os.path.join(self.install, "only here", "a.txt")))

    def test_up06_a_library_changing_update_installs_only_on_continue(self):
        import hou
        import xml.etree.ElementTree as ET
        shelf = os.path.join(os.path.dirname(__file__), *[os.pardir] * 4, "toolbar", "Amaze.shelf")
        script = [tool for tool in ET.parse(shelf).getroot().findall("tool")
                  if tool.get("name") == "amaze_check_updates"][0].find("script").text
        from amaze.core import background
        from amaze.dialogs import prefs_window
        from amaze.pane import library as pane_library
        app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
        self.assertIsNotNone(app)    # the Preferences state draws its busy button
        shown = prefs_window.AmazePrefsState(test_support.fixture_prefs(self))
        library = shown._prefs.dir
        found = updater.Update(updater.NEWER, version="9.9", url=URL, sentence="newer",
                               library_version=library_policy.LIBRARY_VERSION + 1,
                               library_since="9.9")

        def install_update():
            shown._last_update = found    # as a check that found the release left it
            shown.pressUpdate()

        starts = {"the shelf tool": lambda: exec(compile(script, "Amaze.shelf", "exec"), {}),
                  "Install Update in Preferences": install_update,
                  "Update Amaze in the pane": lambda: pane_library.Library._offer_amaze_update(
                      types.SimpleNamespace(_update_for=library, serves=lambda folder: False))}
        cases = {"Continue": (lambda default, close: 0, True),
                 "Cancel": (lambda default, close: 1, False),
                 "Esc": (lambda default, close: close, False),
                 "Return": (lambda default, close: default, False)}
        for name, (choice, installs) in cases.items():
            for where, start in starts.items():
                warned = []

                def display(text, buttons=(), default_choice=0, close_choice=-1, **how):
                    if text != messages.LIBRARY_UPDATE_WARNING % "9.9":
                        return 0    # Install Update, Update Amaze
                    warned.append(text)
                    return choice(default_choice, close_choice)

                with self.subTest(name, start=where), \
                        mock.patch.object(hou, "ui", types.SimpleNamespace(displayMessage=display),
                                          create=True), \
                        mock.patch.object(updater, "check", return_value=found), \
                        mock.patch.object(updater, "configured_library", return_value=library), \
                        mock.patch.object(updater, "install", return_value=[]) as install:
                    start()
                    test_support.finish_imports(works=background.checks)
                    self.assertEqual([messages.LIBRARY_UPDATE_WARNING % "9.9"], warned)
                    self.assertEqual(installs, install.called)

    def test_up07_an_older_amaze_reads_the_release_format_where_it_looks(self):
        here = os.path.join(os.path.dirname(os.path.dirname(__file__)), "core", "library_policy.py")
        with open(here, encoding="utf-8") as handle:
            text = handle.read()
        number, quoted = r"(\d+)", r"[\"']([^\"']+)[\"']"    # the patterns Amaze 2.17.3 and older read
        read = [re.search(r"^%s\s*=\s*%s" % pair, text, re.MULTILINE) for pair in (
            ("LIBRARY_VERSION", number), ("LIBRARY_VERSION_SINCE", quoted),
            ("DATABASE_FORMAT", number), ("RECORD_FORMAT", number))]
        self.assertEqual([str(library_policy.LIBRARY_VERSION), library_policy.LIBRARY_VERSION_SINCE,
                          str(library_policy.DATABASE_FORMAT), str(library_policy.RECORD_FORMAT)],
                         [found.group(1) if found else None for found in read])

    def test_up10_after_an_install_houdini_keeps_working_and_is_told_to_restart(self):
        import hou
        from amaze.dialogs import update_dialog
        import sys
        import amaze.render
        from amaze.render import generator
        found = self.found(release())
        said = []
        with mock.patch.object(hou, "ui", types.SimpleNamespace(
                displayMessage=lambda text, **how: said.append(text)), create=True), \
                mock.patch.object(updater, "install_root", lambda: self.install), \
                mock.patch.dict(sys.modules), mock.patch.object(amaze.render, "generator", generator):
            del sys.modules["amaze.render.generator"]    # a module this Houdini has not used yet
            self.assertTrue(update_dialog.install_and_report(found), said)    # a refusal names its reason
            self.assertTrue("amaze.render.generator" in sys.modules,
                            "a module not loaded before the swap would be read from the new release")
        self.assertEqual([messages.UPDATE_INSTALLED % "9.9"], said)
        self.assertIn("Restart Houdini", messages.UPDATE_INSTALLED)
        self.assertEqual("9.9", self.version_in(self.install))

    def test_up20_a_check_asks_the_release_list_once_and_installs_nothing(self):
        from amaze.dialogs import prefs_window
        app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
        with mock.patch.object(updater, "check", wraps=updater.check) as looked:
            pane = test_support.fixture_pane(self)
            prefs_window.AmazePrefsState(pane.prefs, pane=pane)
            app.processEvents()    # what opening them left for an idle Qt
        self.assertEqual([], looked.call_args_list, "opening the pane or Preferences looked")
        payload, before = release(), self.state()
        for version, verdict in (("0.1.0", updater.UP_TO_DATE), ("9.9", updater.NEWER)):
            asked = test_support.serve(self, lambda url, headers: (
                latest(payload, version) if url.endswith(".json") else payload))
            with self.subTest(version), \
                    mock.patch.object(updater, "install_root", lambda: self.install):
                self.assertEqual(verdict, updater.check("1.0.0").verdict)
                self.assertEqual(["https://amazelib.com/store/amaze/latest.json"], asked)
                self.assertEqual(before, self.state())

    def test_up31_a_check_runs_beside_houdini_and_ends_with_its_window(self):
        from amaze.core import addons, background
        from amaze.dialogs import prefs_window
        app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
        found = updater.Update(updater.UP_TO_DATE, sentence="the newest")
        checks = {"update": (updater, "check", found, "the newest"),
                  "addons": (addons, "store_versions", {}, messages.ADDONS_UP_TO_DATE)}
        for name, (module, asked_by, reply, said) in checks.items():
            asked, answer = [], threading.Event()

            def ask(*_args, **_how):
                asked.append(threading.current_thread() is threading.main_thread())
                answer.wait(5)
                return reply
            with self.subTest(name), mock.patch.object(module, asked_by, ask), \
                    mock.patch.object(debug, "exception") as failed:
                window = prefs_window.AmazePrefsWindow(test_support.fixture_prefs(self))
                window.show()
                shown = window.sharedState()
                press = {"update": shown.pressUpdate, "addons": shown.pressAddons}[name]
                line = {"update": "versionLine", "addons": "addonsLine"}[name]
                press()
                press()
                self.assertTrue(getattr(shown, name + "Busy"), "the button does not show the check")
                self.assertNotEqual(said, getattr(shown, line), "the press waited for the answer")
                answer.set()
                test_support.finish_imports(works=background.checks)
                self.assertEqual([False], asked, "asked twice, or on Houdini's main thread")
                self.assertEqual((said, False), (getattr(shown, line), getattr(shown, name + "Busy")))
                answer.clear()
                press()
                test_support.pump_until(lambda: len(asked) == 2)
                window.close()
                app.sendPostedEvents(None, QtCore.QEvent.Type.DeferredDelete)
                self.assertFalse(shiboken6.isValid(window), "premise: the window is still there")
                answer.set()    # the answer arrives now
                test_support.finish_imports(works=background.checks)
                self.assertEqual([], failed.call_args_list)

    def test_up21_only_a_newer_release_is_offered_compared_as_numbers(self):
        self.assertTrue(updater.is_newer("1.10.0", "1.9.0"))
        self.assertFalse(updater.is_newer("1.9.0", "1.10.0"))
        import urllib.error
        for error, verdict in ((urllib.error.HTTPError(URL, 404, "", {}, None),
                                updater.NO_RELEASE), (OSError("offline"), updater.UNREACHABLE)):
            test_support.serve(self, lambda url, headers, error=error: error)
            self.assertEqual(verdict, updater.check("1.0.0").verdict)

    def test_up22_the_offer_names_the_format_the_library_will_have(self):
        library = os.path.join(self.dir, "library")
        prefs_mod.create_library(library)
        formats = {"version": library_policy.LIBRARY_VERSION, "since": "9.9",
                   "database_format": library_policy.DATABASE_FORMAT + 1,
                   "record_format": library_policy.RECORD_FORMAT}
        offers = []
        for block in (formats, None):    # latest.json with its library values, and without them
            test_support.serve(self, lambda url, headers, block=block: latest(b"", library=block))
            offers.append(updater.offer_line(updater.check("1.0"), library))
        self.assertEqual([messages.UPDATE_LIBRARY_AVAILABLE % ("9.9", "3.14"),
                          "Amaze 9.9 is available. You are running 1.0."], offers)
        self.assertTrue(re.match(r"\d+\.\d+$", library_settings.version_label(
            library_settings.library_formats(library))))


class OpeningTest(unittest.TestCase):
    """A pane on a fixture library, and copies of it in other formats to open."""

    def setUp(self):
        self.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
        self.pane = test_support.fixture_pane(self)
        self.first = self.pane.prefs.dir

    def library(self, version: int) -> tuple:
        """A copy of the fixture library as an Amaze of library `version` left it: (folder, Sage)."""
        folder = test_support.seeded_library(self)
        sage = users.create(types.SimpleNamespace(dir=folder, library_user=""), "Sage",
                            library=folder)
        library_db.release(types.SimpleNamespace(dir=folder))
        test_support.set_library_version(folder, version)
        return folder, sage

    def answering(self):
        """`hou.ui` answering Cancel to every message; each message's text is kept."""
        import hou
        self.asked = []

        def message(text, buttons=("OK",), **_how):
            self.asked.append(text)
            return len(buttons) - 1
        return mock.patch.object(hou, "ui", types.SimpleNamespace(displayMessage=message),
                                 create=True)

    def test_up23_a_library_an_older_amaze_wrote_takes_this_format_at_once_unasked(self):
        older, _sage = self.library(library_policy.FORMAT_2_0_0[0])
        self.assertLess(library_settings.library_formats(older), library_settings.THIS_AMAZE)
        with self.answering():
            self.assertTrue(test_support.apply_library(self, types.SimpleNamespace(
                pane=self.pane), older, user="Sage"))
        self.assertEqual(([], library_settings.THIS_AMAZE),
                         (self.asked, library_settings.library_formats(older)))

    def test_up30_an_update_shows_its_files_in_the_one_pop_up_and_esc_stops_nothing(self):
        import hou
        titles, shown, esc = [], [], [False]

        class PopUp:
            """`hou.InterruptableOperation`, with what it was asked to show and an Esc held down."""

            def __init__(self, *names, **_how) -> None:
                titles.append(names)

            def __enter__(self):
                return self

            def __exit__(self, *exc) -> bool:
                return False

            @staticmethod
            def updateLongProgress(_share, text) -> None:
                shown.append(text)
                if esc[0]:
                    raise hou.OperationInterrupted()
        updated, opening = [], self.pane.library
        for esc[0] in (False, True):
            older, sage = self.library(library_policy.FORMAT_2_0_0[0])
            shown.clear()
            titles.clear()
            with self.subTest(esc=esc[0]), mock.patch.object(hou, "InterruptableOperation", PopUp):
                self.assertTrue(opening.switch_to(older, sage))
                self.assertEqual([("Updating the library",) * 2], titles)
                total = len(shown)
                self.assertEqual(["%d/%d" % (n + 1, total) for n in range(total)],
                                 [text.split("  ")[0] for text in shown])
                self.assertIn(guard.MASTER, [text.split("  ")[1] for text in shown])
                self.assertEqual(library_settings.THIS_AMAZE, library_settings.library_formats(older))
                self.assertTrue(opening.switch_to(older, sage))
                self.assertEqual(1, len(titles), "a library in this format showed the pop-up")
            updated.append(len(shown))
        self.assertEqual(updated[0], updated[1], "Esc stopped the update")
        older, sage = self.library(library_policy.FORMAT_2_0_0[0])
        self.assertTrue(opening.switch_to(older, sage), "it fails without a window")

    def test_up24_a_library_a_newer_amaze_wrote_stays_closed_and_update_is_offered_once_idle(self):
        newer, sage = self.library(library_policy.LIBRARY_VERSION + 1)
        settings = os.path.join(self.pane.prefs.path, "settings.json")
        with open(settings, encoding="utf-8") as handle:
            named = dict(json.load(handle), directory=newer, library_user=sage)
        test_support.put(self.pane.prefs.path, "settings.json", json.dumps(named))
        with self.answering(), mock.patch.object(prefs_mod.Prefs, "save",
                                                 persistence._Persistence.save):
            self.pane.library.reload()
            with open(settings, encoding="utf-8") as handle:
                stayed = (self.pane.library.models_dir,
                          persistence._decode_path(json.load(handle)["directory"]), list(self.asked))
            test_support.pump_until(lambda: self.asked, 2)
        self.assertEqual((self.first, self.first, []), stayed, "it opened, or asked at once")
        self.assertEqual([messages.LIBRARY_NEEDS_NEWER_AMAZE % library_settings.version_label(
            library_settings.library_formats(newer))], self.asked)

    def test_up29_an_open_library_a_newer_amaze_updated_turns_read_only_and_offers_the_update(self):
        import hou
        model, code = self.pane.material_model, self.pane.code_model
        said, status, this = [], [], library_settings.THIS_AMAZE
        sentence, icon = messages.LIBRARY_FORMAT_AHEAD_READ_ONLY, {"face": "icon", "name": "cube"}
        ui = types.SimpleNamespace(
            displayMessage=lambda text, buttons=("OK",), **_how: said.append((text, buttons)) or len(buttons) - 1)
        test_support.set_library_version(self.first, this[0] + 1, database=this[1], record=this[2])
        with mock.patch.object(hou, "ui", ui, create=True), \
                mock.patch.object(debug, "refuse", lambda reason, **_data: status.append(reason)):
            before = test_support.library_state(self.first)
            self.assertEqual("", code.add_snippet("print(1)", "Loop", "Python", "", ""))    # the write finds it
            self.assertEqual([], said, "a window opened inside the write")
            test_support.pump_until(lambda: said, 2)
            self.assertEqual(0, model.remove_rows([0]))
            self.assertFalse(self.pane.assets.apply_icon_spec(model, [0], icon))
            saved_before = types.SimpleNamespace(name=lambda: "gold", userData=lambda _key: model.tile_key(0))
            self.pane.saving.save_asset([saved_before], saved_before, [saved_before])
            test_support.pump_until(lambda: len(said) > 1, 0.5)    # a second window
            self.assertEqual([(sentence, messages.BUTTONS_UPDATE_AMAZE)], said)
            self.assertEqual([sentence] * len(status), status)
            self.assertLessEqual(4, len(status), "one of the four actions said nothing")
            self.assertEqual(before, test_support.library_state(self.first))
            test_support.set_library_version(self.first, this[0], database=this[1], record=this[2])
            self.assertTrue(model.takes_edits(), "it stays read-only in the format of this Amaze")
            self.assertTrue(code.add_snippet("print(1)", "Loop", "Python", "", ""))

    def test_up25_preferences_says_what_apply_will_do_and_shows_the_format_after_it(self):
        from amaze.dialogs import prefs_window
        label, this = library_settings.version_label, library_settings.THIS_AMAZE
        older, _sage = self.library(library_policy.FORMAT_2_0_0[0])
        newer, _sage = self.library(library_policy.LIBRARY_VERSION + 1)
        before_2_0, _sage = self.library(library_policy.FORMAT_2_0_0[0] - 1)    # the open refuses it
        unmarked = test_support.old_library(self)
        os.remove(os.path.join(unmarked, guard.MASTER))
        shown = prefs_window.AmazePrefsState(self.pane.prefs, pane=self.pane)
        lines, told = {}, []
        for folder in (self.first, older, newer, before_2_0, unmarked):
            shown.pick_library(folder)
            lines[folder] = (shown.libraryFormat, shown.applyLine)
        formats = amazetheme.LABEL_LIBRARY_FORMAT
        self.assertEqual({self.first: (formats % label(this), ""),
                          older: (formats % label(library_settings.library_formats(older)),
                                  amazetheme.LABEL_UPGRADES_LIBRARY % label(this)),
                          newer: (formats % label(library_settings.library_formats(newer)),
                                  amazetheme.LABEL_LIBRARY_TOO_NEW),
                          before_2_0: ("", ""), unmarked: ("", "")}, lines)
        with self.answering():
            self.assertFalse(test_support.apply_library(self, types.SimpleNamespace(
                pane=self.pane), newer, user="Sage", state=shown))
            test_support.pump_until(lambda: self.asked, 0.2)    # an open tried offers Update
            self.assertEqual((self.first, []), (self.pane.library.models_dir, self.asked),
                             "Apply was not refused")
            with mock.patch.object(debug, "refuse", lambda why, **_data: told.append(str(why))):
                self.assertFalse(test_support.apply_library(self, types.SimpleNamespace(
                    pane=self.pane), before_2_0, user="Sage", state=shown))
            self.assertEqual((self.first, [messages.LIBRARY_NOT_OPENED_SWITCHING
                                           % messages.LIBRARY_BEFORE_2_0]),
                             (self.pane.library.models_dir, told), "the open did not say why")
            self.assertTrue(test_support.apply_library(self, types.SimpleNamespace(
                pane=self.pane), older, user="Sage", state=shown))
        self.assertEqual((formats % label(this), "", True),
                         (shown.libraryFormat, shown.applyLine, shown.libraryOpen))

if __name__ == "__main__":
    unittest.main()
