"""Log and alerts: one test per requirement in docs/requirements/log-and-alerts.md."""

import datetime
import errno
import importlib
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import types
import unittest
from unittest import mock

from amaze.core import debug
from amaze.helpers import hostos
from amaze.tests import test_support

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")    # the first app picks the platform
STAMP = datetime.datetime(2026, 11, 24, 10, 0, 0)


class _Log(unittest.TestCase):
    """A log file of its own with Debug Mode on, a folder to export to, and a UI that records."""

    def setUp(self):
        self.dir = tempfile.mkdtemp(prefix="amaze_log_")
        self.addCleanup(shutil.rmtree, self.dir, True)
        self.log, self.out = os.path.join(self.dir, "log.jsonl"), os.path.join(self.dir, "out")
        self.addCleanup(debug.configure, debug.is_on(), test_support.TEST_LOG)
        self.addCleanup(debug.set_ui, debug._ui)
        self.addCleanup(debug._alerted.clear)
        debug.configure(True, self.log)
        self.shown = {"dialog": [], "status": []}
        debug.set_ui(types.SimpleNamespace(dialog=self.shown["dialog"].append,
                                           status=self.shown["status"].append,
                                           houdini_version=lambda: "22.0.466",
                                           describe=lambda info: None))

    def records(self, category=None) -> list:
        with open(self.log, encoding="utf-8") as handle:
            found = [json.loads(line) for line in handle if line.strip()]
        return [one for one in found if category is None or one.get("cat") == category]

    def crash(self, frame: str = "frame") -> None:
        debug._record_crash("unhandled", "RuntimeError",
                            'Traceback\n  File "%s.py", line 1, in f\nRuntimeError' % frame,
                            "unhandled: RuntimeError", {})


class LogTest(_Log):
    """Requirements on what the log holds."""

    def test_lg01_an_export_never_writes_over_a_file_in_the_folder(self):
        debug.event("test", "something to export")
        clock = types.SimpleNamespace(datetime=types.SimpleNamespace(now=lambda: STAMP))
        with mock.patch.object(debug, "datetime", clock):
            first = debug.export_log(self.out)
            theirs = os.path.join(self.out, os.path.basename(first)[:-6] + "-1.jsonl")
            test_support.put(self.out, os.path.basename(theirs), b"the user's own file")
            with open(first, "rb") as handle:
                exported = handle.read()
            second = debug.export_log(self.out)
        self.assertEqual(3, len({first, theirs, second}), "an export took another file's name")
        with open(theirs, "rb") as handle:
            self.assertEqual(b"the user's own file", handle.read())
        with open(first, "rb") as handle:
            self.assertEqual(exported, handle.read(), "the first export was written over")

    def test_lg10_logging_never_raises_and_never_fills_the_disk(self):
        debug.redirect(os.path.join(self.dir, "a file", "log.jsonl"))
        test_support.put(self.dir, "a file", b"not a folder")
        debug.event("test", "a write that fails")
        self.crash()
        debug.configure(True, self.log)
        with mock.patch.object(debug, "MAX_BYTES", 4000), \
                mock.patch.object(debug, "_SIZE_CHECK_EVERY", 1):
            for number in range(200):
                debug.event("test", "event %d" % number, padding="x" * 100)
            kept = sorted(name for name in os.listdir(self.dir) if name.startswith("log"))
            self.assertEqual(["log.jsonl.1"], kept[-1:], "no older copy, or more than one")
            for name in kept:
                self.assertLess(os.path.getsize(os.path.join(self.dir, name)), 4000 + 400, name)
            test_support.put(self.dir, "log.jsonl", b"x" * 5000)
            with mock.patch("os.replace", side_effect=PermissionError), \
                    mock.patch("shutil.copyfile", side_effect=PermissionError):
                debug.redirect(self.log)
                debug.event("test", "the log is full and cannot be rotated")
                full = os.path.getsize(self.log)
                for number in range(50):
                    self.crash("frame %d" % number)
            self.assertEqual(full, os.path.getsize(self.log), "a full log kept growing")
        debug.configure(True, os.path.join(self.dir, "loop.jsonl"))
        for _ in range(10000):
            self.crash()
        with open(os.path.join(self.dir, "loop.jsonl"), encoding="utf-8") as handle:
            self.assertLess(len(handle.readlines()), 30, "a failure in a loop filled the log")

    def test_lg20_an_uncaught_error_is_recorded_and_houdini_still_handles_it(self):
        handled = []
        debug.configure(False)
        self.log = os.path.join(self.dir, "off.jsonl")    # a log begun with Debug Mode off

        @debug.guarded("a slot")
        def slot():
            raise KeyError("an error Qt swallows")
        with mock.patch.object(sys, "excepthook", lambda *info: handled.append(info)), \
                mock.patch.object(debug, "_installed", False), \
                mock.patch.object(debug, "_excepthook_installed", False), \
                mock.patch.object(debug, "_previous_excepthook", None):
            debug.configure(False, self.log)    # what a pane's start runs: it installs the recorder
            importlib.reload(debug)    # a pane opened again reloads the module ▸r/module-reload
            debug.configure(False, self.log)
            try:
                raise ValueError("an uncaught error")
            except ValueError:
                sys.excepthook(*sys.exc_info())
            self.assertRaises(KeyError, slot)
        debug.prefs_snapshot(types.SimpleNamespace(data={"view_mode": "grid"}))    # the pane opens
        debug.event("test", "Debug Mode is off")
        self.assertEqual(1, len(handled), "Houdini's own handling did not run once")
        self.assertEqual(["session start", "unhandled: ValueError", "slot crash in a slot: KeyError",
                          "preferences"], [one["msg"] for one in self.records()])

    def test_lg21_a_repeated_failures_count_is_exact_from_any_thread(self):
        start = threading.Barrier(4)

        def loop():
            start.wait()
            for _ in range(2500):
                self.crash()
        threads = [threading.Thread(target=loop) for _ in range(4)]
        self.addCleanup(sys.setswitchinterval, sys.getswitchinterval())
        sys.setswitchinterval(1e-6)    # threads switch as often as a busy Houdini's do
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        debug.flush_repeats()    # what Houdini quitting runs
        self.crash("another")
        later = debug.time.monotonic() + debug.REPEAT_DECAY_SECONDS + 1
        for _ in range(9):
            self.crash("another")
        with mock.patch.object(debug.time, "monotonic", return_value=later):
            self.crash("another")    # it went quiet: its total is written first
        totals = [one["data"]["repeat_count"] for one in self.records()
                  if one["msg"].endswith("(final count)")]
        self.assertEqual([10000, 10], totals)
        for file, line, times in (("colours.py", 3, debug.REPEAT_VERBATIM + 1), ("settings.py", 9, 1)):
            text = ('Traceback (most recent call last):\n  File "%s", line %d, in read\n'
                    '    d["x"]\n    ~^^^^^\nKeyError: \'x\'' % (file, line))    # Python 3.13's carets
            for _ in range(times):
                debug._record_crash("unhandled", "KeyError", text, "unhandled: KeyError", {})
        self.assertEqual(1, sum('"settings.py"' in one.get("traceback", "") for one in self.records()),
                         "a second failure with the same caret line was counted as the first")


class AlertTest(_Log):
    """Requirements on what the user is shown."""

    def test_lg22_each_alert_shows_once_and_is_logged_every_time(self):
        for _ in range(3):
            debug.alert("The library could not be written.", key="write-failed")
        debug.alert("Another problem.")
        self.assertEqual(["The library could not be written.", "Another problem."],
                         self.shown["dialog"])
        self.assertEqual(4, len(self.records("alert")))

    @unittest.skipUnless(importlib.util.find_spec("hutil"), "Houdini is not loaded")
    def test_lg23_a_failed_action_goes_to_the_status_line_and_damage_to_a_dialog(self):
        from PySide6 import QtWidgets
        from amaze.utils import rc_calls    # the UI a session has: its dialog waits for the loop
        app, opened = QtWidgets.QApplication.instance() or QtWidgets.QApplication([]), []
        ui = types.SimpleNamespace(displayMessage=lambda text, **how: opened.append(text))

        def release():    # a mouse release in Amaze that refuses, then runs the event loop itself
            debug.refuse(debug.Damage("The library's folder is gone."))
            app.processEvents()
        with mock.patch.object(rc_calls.hou, "ui", ui, create=True), \
                mock.patch.object(debug, "_ui", rc_calls.HoudiniUI):
            test_support.call_as_amaze(release)
            self.assertEqual([], opened, "the dialog opened inside the mouse release")
            test_support.settle(lambda: opened)
        self.assertEqual(["The library's folder is gone."], opened)
        for _ in range(2):
            debug.refuse("Drop a material on a network.")
        debug.refuse(debug.Damage("The library's database cannot be read."))
        self.assertEqual(["Drop a material on a network."] * 2, self.shown["status"])
        self.assertEqual(["The library's database cannot be read."], self.shown["dialog"])
        with debug.held_refusals() as held:    # a step that may still be followed by one that works
            debug.refuse("The node has no code parameter.", node="box1")
            debug.refuse(debug.Damage("The disk is full."))
        self.assertEqual((2, 2), (len(self.shown["status"]), len(self.shown["dialog"])))
        for reason, data in held:    # the action failed after all: it is said now
            debug.refuse(reason, **data)
        self.assertEqual("The node has no code parameter.", self.shown["status"][-1])
        from amaze import messages    # a delete the database refuses is said at every press
        from amaze.core import gradient_library, library, library_db
        from amaze.tests import faults
        test_support.reset_database_singletons()
        self.addCleanup(test_support.reset_database_singletons)
        prefs = test_support.fixture_prefs(self)
        palettes = gradient_library.GradientLibrary(prefs)
        palettes.add_user_gradient("Dusk", "", {"keys": [0.0, 1.0], "values": [[1, 0, 0], [0, 0, 1]]})
        library_db.guard_of(prefs).disk = faults.FaultDisk(full_from=1)
        for model, sentence in (
                (library.MaterialLibrary(prefs), messages.ASSET_NOT_DELETED_LIST_NOT_UPDATED),
                (palettes, messages.PALETTE_NOT_DELETED)):
            asset = model.assets[0]
            for _ in range(2):
                self.assertEqual(0, model.remove_rows(
                    [model.find_asset_row_by_id(asset.mat_id)]))
            self.assertEqual(2, self.shown["dialog"].count(sentence % asset.name), sentence)

    def test_lg24_export_copies_the_whole_log_under_a_telling_name_or_says_why(self):
        debug.event("test", "something to export")
        with open(self.log, "rb") as handle:
            whole = handle.read()
        exported = debug.export_log(self.out)
        with open(exported, "rb") as handle:
            self.assertEqual(whole, handle.read())
        name = os.path.basename(exported)
        for part in (hostos.machine_name(), hostos.os_tag(), "hou22-0-466"):
            self.assertIn(part, name)
        refused = test_support.scratch_dir("amaze_log_refused_")
        self.addCleanup(shutil.rmtree, refused, True)
        for log in (os.path.join(self.dir, "none.jsonl"), test_support.put(self.dir, "empty", b"")):
            debug.redirect(log)
            with self.assertRaises(debug.ExportRefused):
                debug.export_log(refused)
        debug.redirect(self.log)
        debug.event("test", "something to export")
        full = OSError(errno.ENOSPC, "No space left on device")
        with self.assertRaises(debug.ExportRefused), \
                mock.patch("shutil.copyfileobj", side_effect=full):
            debug.export_log(refused)
        with self.assertRaises(debug.ExportRefused):
            debug.export_log(os.path.join(test_support.put(self.dir, "plain", b""), "out"))
        self.assertEqual([], os.listdir(refused), "a refused export wrote a file")

    @unittest.skipUnless(importlib.util.find_spec("hutil"), "Houdini is not loaded")
    def test_lg25_open_log_opens_the_file_else_shows_it_selected_else_opens_its_folder(self):
        from amaze.dialogs import prefs_window    # Houdini's Preferences window is its base
        log = os.path.normpath(test_support.put(self.dir, "Amaze Logs/log.jsonl", b"{}\n"))
        folder = os.path.dirname(log)

        def open_log(system: str, has_program: bool, path: str = log) -> list:
            """The command lines Open Log runs on `system`, where .jsonl has a program or none."""
            ran = []

            def call(argv):
                ran.append(subprocess.list2cmdline(argv))
                return 0 if has_program else 1

            def startfile(opened):
                if call(["startfile", opened]):
                    raise OSError("no program")
            with mock.patch.object(debug, "log_path", return_value=path), \
                    mock.patch.object(hostos, "is_macos", return_value=system == "macos"), \
                    mock.patch.object(hostos, "is_windows", return_value=system == "windows"), \
                    mock.patch.object(os, "startfile", startfile, create=True), \
                    mock.patch.object(hostos.subprocess, "call", call):
                prefs_window.AmazePrefsState.openLog(None)
            return ran
        for system, opens, shows in (
                ("windows", 'startfile "%s"' % log, 'explorer /select, "%s"' % log),
                ("macos", 'open "%s"' % log, 'open -R "%s"' % log),
                ("linux", 'xdg-open "%s"' % log, 'xdg-open "%s"' % folder)):
            self.assertEqual([opens], open_log(system, True), system)
            self.assertEqual([opens, shows], open_log(system, False), system)
            new = os.path.join(self.dir, "No Log %s" % system)
            self.assertEqual([opens.replace(log, new)],
                             open_log(system, True, os.path.join(new, "log.jsonl")),
                             "%s: with no log file yet its folder was not opened" % system)


if __name__ == "__main__":
    unittest.main(verbosity=2)
