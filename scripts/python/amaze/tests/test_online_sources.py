"""Online sources: one test per requirement in docs/requirements/online-sources.md."""

import collections
import contextlib
import io
import json
import os
import re
import shutil
import socket
import ssl
import tempfile
import threading
import time
import types
import unittest
import urllib.error
import zipfile
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6 import QtCore, QtGui, QtQuick, QtWidgets  # noqa: E402

_app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])

import hou  # noqa: E402

from amaze import messages  # noqa: E402
from amaze.actions import materials as material_actions  # noqa: E402
from amaze.conversion.materials import mtlx_to_nodes  # noqa: E402
from amaze.core import (background, check_library, debug, downloads, library_db, library_files,  # noqa: E402
                        material, matx_import, matx_library, matx_sources, notes, packages, workers)
from amaze.dialogs import check_dialog, prefs_window  # noqa: E402
from amaze.helpers import hostos  # noqa: E402
from amaze.pane import pane as pane_mod  # noqa: E402
from amaze.render import nodes, thumbs  # noqa: E402
from amaze.sections import online  # noqa: E402
from amaze.tests import test_support  # noqa: E402
from amaze.utils import rc_calls  # noqa: E402

SIMREADY = os.path.join(os.path.dirname(os.path.abspath(__file__)), "assets", "simready")
REQUEST = matx_sources._request    # the real one: a fixture pane's tests block it
URL = "https://example.invalid/v9/Stone.zip"
HAVEN = "https://example.invalid/%s/%s"    # a PolyHaven file, by its material's uid and its name
COMPANY_ROOT = """-----BEGIN CERTIFICATE-----
MIIBnDCCAUGgAwIBAgIUVlexJpx2JaYGr/DcSDQVK/hey/8wCgYIKoZIzj0EAwIw
GjEYMBYGA1UEAwwPQW1hemUgdGVzdCByb290MCAXDTI2MTIyODAzNDEzOFoYDzIx
MjYxMjA0MDM0MTM4WjAaMRgwFgYDVQQDDA9BbWF6ZSB0ZXN0IHJvb3QwWTATBgcq
hkjOPQIBBggqhkjOPQMBBwNCAARyfSxUHzo0vhdvRXY7GPuoWAp9ZHHKjRdturyX
fiePd2VwYPkEgQtmpt0Puxd2cHQ2GUR/w7BpaMxkOtfsOVHqo2MwYTAdBgNVHQ4E
FgQUUuXLx8QKz2/bXiq5UkvBsNH2QOMwHwYDVR0jBBgwFoAUUuXLx8QKz2/bXiq5
UkvBsNH2QOMwDwYDVR0TAQH/BAUwAwEB/zAOBgNVHQ8BAf8EBAMCAQYwCgYIKoZI
zj0EAwIDSQAwRgIhAJo8s1Y4bmvsouQtcgIdCREZ5FOliY15Vhpp4cpQUvNhAiEA
3jr5Kk7VcIEi4D9RMy17cVsQRYOAOyEGB7ackHvS5J0=
-----END CERTIFICATE-----
"""    # a root made for the tests, in no public list, as a company's proxy has
BIG = 300 * 1024    # a texture over several blocks, so its download reports progress
PARTS = """<?xml version="1.0"?>
<materialx version="1.39">
  <nodegraph name="look">
    <input name="tint" type="color3" value="0.2, 0.4, 0.6"/>
    <multiply name="tinted" type="color3">
      <input name="in1" type="color3" interfacename="tint"/>
      <input name="in2" type="color3" value="1, 1, 1"/>
    </multiply>
    <separate3 name="parts" type="multioutput"><input name="in" type="vector3" value="0.1, 0.2, 0.3"/></separate3>
    <output name="green" type="float" nodename="parts" output="outy"/>
    <output name="color" type="color3" nodename="tinted"/>
  </nodegraph>
  <separate3 name="split" type="multioutput"><input name="in" type="vector3" value="0.1, 0.2, 0.3"/></separate3>
  <standard_surface name="surface" type="surfaceshader">
    <input name="specular_roughness" type="float" nodename="split" output="outz"/>
    <input name="coat" type="float" nodename="split" output="outw"/>
    <input name="metalness" type="float" nodegraph="look" output="green"/>
    <input name="base_color" type="color3" nodegraph="look" output="color"/>
  </standard_surface>
  <surfacematerial name="Parts" type="material">
    <input name="surfaceshader" type="surfaceshader" nodename="surface"/>
  </surfacematerial>
</materialx>
"""    # separate3 read from one output, directly and through a nodegraph, and an interface input
LOCAL = '<?xml version="1.0"?><materialx version="1.39" fileprefix="../Images/">%s</materialx>'
LOCAL_MATERIAL = """<convert name="%(name)s_tiles" type="vector2"><input name="in" type="float" value="3"/></convert>
  <tiledimage name="%(name)s_map" type="color3">
    <input name="file" type="filename" value="%(file)s"/>
    <input name="uvtiling" type="vector2" nodename="%(name)s_tiles"/>
  </tiledimage>
  <multiply name="%(name)s_darker" type="color3">
    <input name="in1" type="color3" nodename="%(name)s_map"/>
    <input name="in2" type="float" value="0.5"/>
  </multiply>
  <standard_surface name="%(name)s_surface" type="surfaceshader">
    <input name="base_color" type="color3" nodename="%(name)s_darker"/>
  </standard_surface>
  <surfacematerial name="%(name)s" type="material">
    <input name="surfaceshader" type="surfaceshader" nodename="%(name)s_surface"/>
  </surfacematerial>
"""    # one material of a file whose textures are in a folder beside its own


def _read(*parts) -> bytes:
    with open(os.path.join(SIMREADY, *parts), "rb") as handle:
        return handle.read()


def simready(testcase, swap=(b"", b"")) -> tuple:
    """SimReady's Volga Blue served as its release serves it: (source, record, texture members)."""
    usda = _read("Materials", "Stone", "Volga_Blue.usda").replace(*swap)    # `swap`: one reference for another
    textures = {os.path.normpath("Materials/Stone/" + ref).replace(os.sep, "/"): bytes(
        (n + i) % 251 for i in range(BIG if n == 0 else 4096)) for n, ref in enumerate(
        re.findall(r"_texture_file = @([^@]+)@", usda.decode("utf-8")))}
    archive = io.BytesIO()
    with zipfile.ZipFile(archive, "w") as bundle:
        bundle.writestr("Materials/Stone/Volga_Blue.usda", usda)
        bundle.writestr("open_pbr_uber_base_class.usda", _read("open_pbr_uber_base_class.usda"))
        for member, data in textures.items():
            bundle.writestr(member, data)
    blob = archive.getvalue()
    test_support.serve(testcase, test_support.ranges_of(blob))
    record = matx_sources.MatxRecord(
        source="SimReady", uid="Stone/Volga_Blue", title="Volga Blue", kind="package",
        payload={"parts": [[URL, len(blob)]], "member": "Materials/Stone/Volga_Blue.usda"})
    return matx_sources.SimReadySource(), record, textures


class _CutOff(io.FileIO):
    """A file whose first write stops halfway, as when Houdini quits during it."""

    def write(self, data):
        super().write(data[: len(data) // 2])
        raise OSError("cut off")


class _Fetch:
    """A source whose fetch writes a document into the folder it is given, or fails as told."""

    def __init__(self, fail=None) -> None:
        self.fail, self.fetched = fail, []

    def fetch(self, record, resolution, dest, progress=None):
        self.fetched.append(resolution)
        test_support.put(dest, "m.mtlx", '<materialx version="1.38"/>')
        test_support.put(dest, "half.png", b"half a texture")
        if self.fail is not None:
            raise self.fail
        return {"mtlx": os.path.join(dest, "m.mtlx")}

    def page_url(self, record) -> str:
        return "https://example.invalid/" + record.uid


class _Listing(matx_sources.MatxSource):
    """A source listing one material named after it, or one that cannot be reached."""

    def __init__(self, name: str, reached: bool = True) -> None:
        self.name, self.reached = name, reached

    def list_materials(self, search="", offset=0, limit=60):
        if not self.reached:
            raise urllib.error.URLError("no route to host")
        return [matx_sources.MatxRecord(source=self.name, uid="m", title="From " + self.name)]


class _Asking(_Listing):
    """A source whose listing is one request to `url`, None once its site answers again."""

    def __init__(self, name: str, url: str) -> None:
        super().__init__(name)
        self.url = url

    def list_materials(self, search="", offset=0, limit=60):
        if self.url:
            matx_sources.get_text(self.url)
        return super().list_materials(search, offset, limit)


def took(call) -> float:
    """The seconds `call()` took."""
    began = time.monotonic()
    call()
    return time.monotonic() - began


class BackgroundWorkTest(unittest.TestCase):
    """The engine of an online import, `core/background.py`, with `outside` functions of the test."""

    def setUp(self):
        self.works = background.Works()
        self.addCleanup(self.works.shutdown)
        self.said, self.posted, self.calls = [], [], []    # the status line; Houdini's next turns; the calls
        ui = types.SimpleNamespace(
            postEventCallback=self.posted.append,
            setStatusMessage=lambda text, **how: self.said.append((text, threading.current_thread())),
            displayMessage=lambda text, **how: self.said.append((text, threading.current_thread())))
        for target, name, value, how in (
                (hou, "ui", ui, {"create": True}), (hou, "isUIAvailable", lambda: True, {}),
                (debug, "_ui", rc_calls.HoudiniUI, {}),
                (workers, "_loop", None, {})):    # a thread's cleanup is a requirement of qt-models.md
            patcher = mock.patch.object(target, name, value, **how)
            patcher.start()
            self.addCleanup(patcher.stop)

    def turn(self) -> None:
        """One turn of Houdini's loop: everything posted before it runs."""
        turn, self.posted[:] = list(self.posted), []
        for call in turn:
            call()

    def run_until(self, done) -> bool:
        """Houdini's loop, turning, until `done()`."""
        return test_support.pump_until(lambda: self.turn() or done())

    def work(self, items, outside=lambda item, progress: item, parallel=2, **how):
        """A work whose calls are noted in `calls`."""
        def noted(item, progress):
            self.calls.append(("outside", item, threading.current_thread() is threading.main_thread()))
            return outside(item, progress)
        return background.Work(
            how.pop("title", "Importing"), items, noted,
            lambda item, outcome: self.calls.append(
                ("inside", item, threading.current_thread() is threading.main_thread())),
            lambda stopped: self.calls.append(("finished", stopped)), parallel=parallel, **how)

    def took(self) -> list:
        return [call[1] for call in self.calls if call[0] == "inside"]

    def test_on56_an_import_fetches_off_the_main_thread_and_takes_one_item_a_turn_of_houdinis_loop(self):
        shares = []
        self.works.progressed.connect(lambda done, total: shares.append((done, total)))

        def outside(item, progress):
            for share in (0.2, 0.9, 0.4):    # a source's own share can go back
                progress(share)
            if item == "b":
                raise OSError("cut off")
            return item
        outcomes = []
        work = self.work("abc", outside, parallel=5, name=str.upper)
        noted = work.inside
        work.inside = lambda item, outcome: (noted(item, outcome), outcomes.append(str(outcome)))
        self.works.submit(work)
        self.assertTrue(test_support.pump_until(lambda: len(work.ready) == 3 and self.posted))
        self.assertEqual([], self.took(), "an item was taken by a Qt event, which can run inside a cook")
        test_support.call_as_amaze(self.turn)
        self.assertEqual([], self.took(), "an item was taken with Amaze's code below it")
        for taken in (["a"], ["a", "b"], ["a", "b", "c"]):
            self.assertTrue(test_support.pump_until(lambda: self.posted))
            self.turn()
            self.assertEqual(taken, self.took(), "not one item a turn")
        self.assertTrue(self.run_until(lambda: not self.works.busy()))
        self.assertEqual(["a", "cut off", "c"], outcomes)
        self.assertEqual({("outside", False), ("inside", True)},
                         {(call[0], call[2]) for call in self.calls if len(call) == 3})
        self.assertEqual([("finished", False)], [call for call in self.calls if call[0] == "finished"])
        self.assertEqual((sorted(shares), {300}, 300),
                         (shares, {total for _done, total in shares}, shares[-1][0]), "the bar went back")
        self.assertEqual(["Amaze: Importing 1/3  A", "Amaze: Importing 2/3  B", "Amaze: Importing 3/3  C", ""],
                         [text for text, _thread in self.said])

    def test_on57_cancel_takes_nothing_more_and_removes_what_was_fetched(self):
        waits, discarded, active = threading.Event(), [], []
        self.works.activeChanged.connect(active.append)

        def outside(item, progress):
            if item != "c":
                return item
            waits.set()
            try:
                while True:    # a transfer still running
                    try:
                        progress(0.5)
                    except Exception:    # noqa: BLE001 - an adapter's own handler
                        self.fail("the stop was caught as a failure")
            finally:
                discarded.append("part of c")
        work = self.work("abcd", outside, discard=discarded.extend)
        self.works.submit(work)
        self.works.submit(self.work("e", title="Waiting"))
        self.assertTrue(self.run_until(lambda: self.took() == ["a"] or None))
        self.assertTrue(waits.wait(10))
        self.works.cancel()
        self.assertFalse(self.works.busy())
        self.assertTrue(self.run_until(lambda: self.works._thread is None and not self.posted
                                       and self.calls.count(("finished", True)) == 2))
        self.assertEqual(["a"], self.took(), "an item was taken after Cancel")
        self.assertEqual(["b", "part of c"], sorted(discarded))
        self.assertEqual([True, False], active)
        self.assertNotIn("d", [call[1] for call in self.calls if call[0] == "outside"])
        self.works.submit(self.work("f"))    # the next one runs as if none was cancelled
        self.assertTrue(self.run_until(lambda: self.took() == ["a", "f"] and not self.works.busy()))
        with self.subTest("an Esc in Houdini while an item is taken"):
            del self.calls[:]
            work = self.work("gh")
            work.inside = mock.Mock(side_effect=hou.OperationInterrupted())
            self.works.submit(work)
            self.assertTrue(self.run_until(lambda: ("finished", True) in self.calls))
            self.assertEqual(1, work.inside.call_count)
        with self.subTest("a cancel that must be over before the library changes"):
            del self.calls[:]
            self.works.submit(self.work("i"))
            self.works.cancel(now=True)
            self.assertEqual([("finished", True)], [call for call in self.calls if call[0] == "finished"])
            self.assertTrue(self.run_until(lambda: self.works._thread is None and not self.posted))
            self.assertEqual((1, []), (self.calls.count(("finished", True)), self.took()))

    def test_on58_a_second_import_waits_and_fetching_stays_a_few_items_ahead(self):
        first, second = self.work("abcdef"), self.work("xy", title="Second")
        self.works.submit(first)
        self.works.submit(second)
        self.assertTrue(test_support.pump_until(lambda: len(first.ready) == 3 and self.posted))
        self.assertFalse(test_support.pump_until(lambda: len(first.ready) > 3, timeout=0.3),
                         "more was fetched than the connections keep ahead")
        self.assertTrue(self.run_until(lambda: not self.works.busy()))
        self.assertEqual(list("abcdefxy"), self.took())
        ended = self.calls.index(("finished", False))
        self.assertGreater(self.calls.index(("outside", "x", False)), self.calls.index(("inside", "f", True)))
        self.assertGreater(self.calls.index(("inside", "x", True)), ended, "the second import did not wait")
        with self.subTest("an import of nothing ends, and the next one runs"):
            del self.calls[:]
            self.works.submit(self.work(""))
            self.works.submit(self.work("z"))
            self.assertTrue(self.run_until(lambda: not self.works.busy()))
            self.assertEqual((["z"], 2), (self.took(), self.calls.count(("finished", False))))

    def test_on59_a_message_from_the_background_is_shown_on_the_main_thread(self):
        def outside(item, progress):
            debug.status("Fetched")
            debug.alert("A texture is missing.", key="on59 %s" % id(self))
        self.works.submit(self.work("a", outside))
        self.assertTrue(self.run_until(lambda: {"Amaze: Fetched", "A texture is missing."}
                                       <= {text for text, _thread in self.said}))
        self.assertEqual({threading.main_thread()}, {thread for _text, thread in self.said})

    def test_on66_houdinis_exit_waits_once_for_the_downloads(self):
        beside = background.Works()    # a queue that fetches nothing, as a library's USD files
        self.addCleanup(beside.shutdown)
        self.works.submit(self.work("a"))
        beside.submit(background.Work("Writing", "b", None, lambda item, outcome: None, lambda stopped: None, parallel=1))
        self.assertTrue(self.run_until(lambda: not self.works.busy() and not beside.busy()))
        with mock.patch.object(downloads, "wait_for_transfers") as waited:
            for works in (self.works, beside):
                works.shutdown()
        self.assertEqual(1, waited.call_count)
        self.assertTrue(0 < waited.call_args[0][0] <= workers.WAIT_MS / 1000.0, waited.call_args)

    def test_on17_a_request_that_hangs_ends_at_a_stop_and_houdinis_exit_waits_for_none(self):
        head = b"HTTP/1.1 200 OK\r\nContent-Length: 9\r\n\r\n"
        held, looked_up = threading.Event(), []
        self.addCleanup(held.set)

        def lookup(*_args, **_how):    # a name server that does not answer
            looked_up.append(1)
            held.wait(30)
            raise OSError("no such host")
        folder = tempfile.mkdtemp(prefix="amaze_online_")
        self.addCleanup(shutil.rmtree, folder, True)
        asks = {"a request": lambda url, progress: matx_sources.get_text(url),
                "a download": lambda url, progress: downloads.fetch(
                    [(url, os.path.join(folder, "a.png"))], progress)}
        for waits_for, sends in (("the name lookup", None), ("the certificate check", None),
                                 ("the answer", b""), ("the rest of the answer", head + b"half")):
            for what, ask in asks.items():
                with self.subTest(waits_for=waits_for, what=what):
                    host, works = test_support.HangingHost(self, REQUEST, sends), background.Works()
                    self.addCleanup(works.shutdown)
                    del looked_up[:]
                    with mock.patch.object(socket, "create_connection", lookup) \
                            if waits_for == "the name lookup" else contextlib.nullcontext():
                        works.submit(self.work("a", lambda item, progress, ask=ask, url=host.url: ask(
                            url, progress)))
                        self.assertTrue(test_support.pump_until(lambda: host.reached or looked_up))
                        time.sleep(0.1)    # the request is at its wait
                        thread = works._thread
                        self.assertLess(took(works.shutdown), 1.0, "Houdini's exit waited for the request")
                    self.assertFalse(thread.is_alive() or [
                        each for each in threading.enumerate() if each.name == downloads.WORKER_NAME])
                    self.assertEqual([], os.listdir(folder))
        with self.subTest("the Online section still loads at the exit"):
            host = test_support.HangingHost(self, REQUEST)
            with mock.patch.object(matx_sources, "all_sources", lambda: [_Asking("Brick Works", host.url)]):
                model = matx_library.MatxOnlineLibrary()
            model.reload(force=True)
            listing = model._workers[0]
            self.assertTrue(test_support.pump_until(lambda: host.reached))
            self.assertLess(took(matx_library.engine.shutdown), 1.0)
            self.assertTrue(listing.isFinished())
        with self.subTest("a site that answers"):
            host = test_support.HangingHost(self, REQUEST, head + b"materials")
            answers = [matx_sources.get_text(host.url)]    # made inside no Stop, as the updater's
            self.works.submit(self.work("a", lambda item, progress: answers.append(
                matx_sources.get_text(host.url))))
            self.assertTrue(self.run_until(lambda: not self.works.busy()))
            self.assertEqual(["materials"] * 2, answers)
        with self.subTest("the time limit of a request nobody stops"), \
                mock.patch.object(matx_sources, "TIMEOUT", 0.3):
            host, failed = test_support.HangingHost(self, REQUEST, b""), []
            work = self.work("a", lambda item, progress: matx_sources.get_text(host.url))
            work.inside = lambda item, outcome: failed.append(outcome)
            self.works.submit(work)
            self.assertTrue(self.run_until(lambda: not self.works.busy()))
            self.assertIsInstance(failed[0], matx_sources.NO_ANSWER)


class OnlineSourceTest(unittest.TestCase):

    def setUp(self):
        self.dir = tempfile.mkdtemp(prefix="amaze_online_")
        self.addCleanup(shutil.rmtree, self.dir, True)

    def record(self, kind="package", **payload):
        return matx_sources.MatxRecord(source="Test", uid="brick", title="Brick", kind=kind,
                                       payload=payload)

    def test_on01_a_path_leading_outside_the_download_is_skipped_and_reported(self):
        dest = os.path.join(self.dir, "download", "brick")
        test_support.serve(self, lambda url, headers: b"file at " + url.encode())
        files = {"mtlx": {"1k": {"mtlx": {"url": "https://example.invalid/brick.mtlx", "include": {
            "textures/a.png": {"url": "https://example.invalid/a.png"},
            "../../escaped.png": {"url": "https://example.invalid/e.png"}}}}}}
        with mock.patch.object(debug, "alert") as alert:
            matx_sources.PolyHavenSource().fetch(self.record(_files=files), "1k", dest)
        self.assertEqual(["download"], os.listdir(self.dir), "a file was written outside it")
        self.assertTrue(os.path.isfile(os.path.join(dest, "textures", "a.png")))
        alert.assert_called_once()
        with self.subTest("a member of an archive"), mock.patch.object(debug, "alert") as alert:
            archive, unpacked = io.BytesIO(), os.path.join(self.dir, "download", "zipped")
            with zipfile.ZipFile(archive, "w") as bundle:
                bundle.writestr("m.mtlx", '<materialx version="1.38"/>')
                bundle.writestr("../../escaped.png", b"png")
            test_support.serve(self, lambda url, headers: archive.getvalue())
            matx_sources.GPUOpenSource().fetch(self.record(_resolved=[("1k", "id", URL)]), "1k", unpacked)
            self.assertEqual((["download"], ["m.mtlx"]), (os.listdir(self.dir), os.listdir(unpacked)))
            alert.assert_called_once()
        with self.subTest("a texture a document in an archive names"), \
                mock.patch.object(debug, "alert") as alert:
            source, record, textures = simready(self, (b"textures/Volga_Blue_normal.jpg",
                                                       b"../../../escaped.png"))
            unpacked = os.path.join(self.dir, "download", "stone")
            source.fetch(record, None, unpacked)    # the archive holds the member the reference names
            self.assertEqual((["brick", "stone", "zipped"], ["../escaped.png"]), (
                sorted(os.listdir(os.path.dirname(unpacked))), sorted(
                    name for name in textures if not os.path.isfile(os.path.join(unpacked, name)))))
            alert.assert_called_once()
        inside = test_support.put(dest, "wood.png", b"png")
        test_support.put(self.dir, "outside.png", b"png")
        for value, resolved in (("wood.png", inside), ("../../outside.png", ""),
                                (os.path.join(self.dir, "outside.png"), "")):
            self.assertEqual(os.path.normpath(resolved) if resolved else "",
                             mtlx_to_nodes._resolve_file(value, dest, ""), value)

    def test_on02_a_download_arrives_whole_or_not_at_all(self):
        path = os.path.join(self.dir, "brick.zip")

        def cancelled(read, total):
            raise background.Stopped()

        body = b"x" * 200000
        for name, reply, how in (
                ("short", test_support.Reply(body[:100], {"Content-Length": "200000"}), {}),
                ("over the cap", body, {"ceiling": 1000}),
                ("Cancel", body, {"on_bytes": cancelled})):
            with self.subTest(name), self.assertRaises((OSError, background.Stopped)):
                test_support.serve(self, lambda url, headers, reply=reply: reply)
                matx_sources.download("https://example.invalid/b.zip", path, **how)
            self.assertEqual([], os.listdir(self.dir), "a part of it stayed")
        for fail in (OSError("cut off"), background.Stopped()):
            with self.subTest(type(fail).__name__), mock.patch.object(tempfile, "tempdir", self.dir):
                with self.assertRaises((matx_import.NotFetched, background.Stopped)):
                    matx_import.fetch_for_library(self.record(), _Fetch(fail), "1k", "Karma")
                self.assertEqual([], os.listdir(self.dir), "a folder stayed")
        archive, picture = io.BytesIO(), b"\xff\xd8 a tile's picture"
        with zipfile.ZipFile(archive, "w") as bundle:
            bundle.writestr("brick.jpg", picture)
        info = zipfile.ZipFile(archive).getinfo("brick.jpg")
        test_support.serve(self, test_support.ranges_of(archive.getvalue()))
        tile = self.record(preview={"offset": info.header_offset, "size": info.compress_size,
                                    "crc": info.CRC}, thumb_member="brick.jpg", package=URL)
        hosted, store = matx_sources.MatxSource(), matx_sources.AmazeSource()
        hosted.PREVIEWS, store._open_package = URL, lambda url: zipfile.ZipFile(archive)
        previews = os.path.join(self.dir, "previews")
        for source in (hosted, store):    # an online tile's preview, cut off halfway, then whole
            with self.subTest(type(source).__name__):
                with mock.patch.object(matx_sources, "open", _CutOff, create=True), \
                        self.assertRaises(OSError):
                    source.read_thumb_to(tile, os.path.join(previews, "brick.jpg"))
                self.assertEqual([], os.listdir(previews), "a part of the picture stayed")
                source.read_thumb_to(tile, os.path.join(previews, "brick.jpg"))
                with open(os.path.join(previews, "brick.jpg"), "rb") as handle:
                    self.assertEqual(picture, handle.read())
                os.remove(os.path.join(previews, "brick.jpg"))

    def test_on10_only_https_and_only_a_verified_certificate(self):
        self.assertEqual("", matx_sources._checked_url("http://example.invalid/a.zip"))
        with self.assertRaises(urllib.error.URLError):
            matx_sources._request("http://example.invalid/a.zip")
        self.assertIsNone(matx_sources._HttpsOnlyRedirects().redirect_request(
            None, None, 302, "Found", {}, "http://example.invalid/a.zip"))
        context = matx_sources._ssl_context()
        self.assertEqual((ssl.CERT_REQUIRED, True), (context.verify_mode, context.check_hostname))
        loaded, load = [], ssl.SSLContext.load_default_certs

        def noted(own, purpose=ssl.Purpose.SERVER_AUTH):
            loaded.append(purpose)
            return load(own, purpose)
        with mock.patch.object(ssl.SSLContext, "load_default_certs", noted):
            built = matx_sources._ssl_context.__wrapped__()    # a new one, not the one cached
        import certifi    # Houdini ships it
        trusted = (set(ssl.create_default_context(cafile=certifi.where()).get_ca_certs(True))
                   | set(ssl.create_default_context().get_ca_certs(True)))    # the system's own store
        self.assertEqual(([ssl.Purpose.SERVER_AUTH], set(), ssl.CERT_REQUIRED),
                         (loaded, trusted - set(built.get_ca_certs(True)), built.verify_mode),
                         "(the system's store read, a certificate of certifi or the system not trusted, "
                         "verification)")
        with tempfile.TemporaryDirectory() as folder:
            missing, broken, company = (os.path.join(folder, name) for name in ("none", "broken", "company"))
            for path, text in ((broken, "no certificate"), (company, COMPANY_ROOT)):
                with open(path, "w", encoding="ascii") as handle:
                    handle.write(text)
            root = ssl.PEM_cert_to_DER_cert(COMPANY_ROOT)
            unset = {name: value for name, value in os.environ.items()
                     if name not in ("SSL_CERT_FILE", "SSL_CERT_DIR")}
            for case, named, bundles, wanted in (
                    ("in the system's file, after two that do not read", {}, (missing, broken, company),
                     hostos.is_linux()),
                    ("in the file the user names", {"SSL_CERT_FILE": company}, (), True),
                    ("in the system's file, the user naming another", {"SSL_CERT_FILE": missing}, (company,),
                     False),
                    ("in no file that reads", {}, (missing, broken), False)):
                with self.subTest(case), mock.patch.dict(os.environ, {**unset, **named}, clear=True), \
                        mock.patch.object(hostos, "_CERTIFICATE_BUNDLES", bundles):
                    built = matx_sources._ssl_context.__wrapped__()
                    held = set(built.get_ca_certs(True))
                    self.assertEqual(
                        (wanted, set(), ssl.CERT_REQUIRED, True),
                        (root in held, trusted - held, built.verify_mode, built.check_hostname),
                        "(the root trusted, a certificate of certifi lost, verification, host name checked)")
        opened = []

        def refuse(opener, request, timeout=None):
            opened.append(request)
            raise urllib.error.URLError(ssl.SSLCertVerificationError("not verified"))

        with mock.patch("urllib.request.OpenerDirector.open", refuse), \
                self.assertRaises(urllib.error.URLError):
            matx_sources._request("https://example.invalid/a.zip")
        self.assertEqual(1, len(opened), "a refused certificate was tried again")

    def test_on11_an_import_into_the_library_leaves_the_scene_as_it_was(self):
        source = types.SimpleNamespace(page_url=lambda record: "", fetch=lambda *a, **k: {
            "values": {"color": [0.5, 0.4, 0.3], "roughness": 0.4}})
        row = types.SimpleNamespace(license="", _extra={})
        library = types.SimpleNamespace(find_asset_row_by_id=lambda key: 0, assets=[row],
                                        save=lambda: True, NOTES_SECTION="material",
                                        rowCount=lambda: 1)

        def save(builder, *args, **how):
            builder.setUserData("assetlib_id", "new")
            saved = material_actions.Saved("Karma")
            saved.told = "an image sequence"
            return saved

        scene = [node.path() for node in hou.node("/").allSubChildren()]
        undos = hou.undos.undoLabels()
        with mock.patch.object(notes, "set_note"):
            ok, why = test_support.import_into_library(
                self.record("values"), source, None, library, None, save=save)
        self.assertEqual((True, "an image sequence"), (ok, why), "what the save tells is lost")
        self.assertEqual(scene, [node.path() for node in hou.node("/").allSubChildren()])
        self.assertEqual(undos, hou.undos.undoLabels(), "the import left an undo step")
        with self.subTest("a refused save leaves no hosted picture behind"):
            read = []
            source.read_thumb_to = lambda record, path: read.append(test_support.put(
                os.path.dirname(path), os.path.basename(path), b"picture"))

            def refuse(*args, **how):
                raise nodes.SaveRefused("refused")
            with self.assertRaises(nodes.SaveRefused):
                test_support.import_into_library(self.record("values", preview="picture"), source, None,
                                                 library, None, save=refuse)
            self.assertEqual([False], [os.path.exists(os.path.dirname(path)) for path in read])

    def test_on12_an_import_shows_progress_stops_on_esc_and_reads_nothing_over_the_cap(self):
        source, record, textures = simready(self)
        steps = []
        source.fetch(record, None, os.path.join(self.dir, "whole"), progress=steps.append)
        self.assertGreater(len(steps), 2, "no progress was shown")
        self.assertEqual((sorted(steps), 1.0), (steps, steps[-1]))
        extracted = []
        real = matx_sources.extract_member
        with mock.patch.object(matx_sources, "extract_member", lambda bundle, remote, name, *a, **k: (
                extracted.append(name), real(bundle, remote, name, *a, **k))), \
                mock.patch.object(packages, "MAX_UNPACKED_BYTES", BIG), \
                self.assertRaises(matx_sources.DownloadTooLarge):
            source.fetch(record, None, os.path.join(self.dir, "capped"))
        self.assertEqual([], [name for name in extracted if name in textures])

        def cancelled(fraction):
            raise background.Stopped()

        with self.assertRaises(background.Stopped):
            source.fetch(record, None, os.path.join(self.dir, "stopped"), progress=cancelled)

        sent = []

        class Whole(test_support.Reply):    # a host that answers a ranged request with the whole file
            def read(self, size=-1):
                chunk = super().read(size)
                sent.append(len(chunk))
                return chunk
        test_support.serve(self, lambda url, headers: Whole(b"\0" * (4 << 20)))
        with self.assertRaises(OSError):
            matx_sources.ranged_reader("https://host.example/archive.zip")(0, 65535)
        self.assertLessEqual(sum(sent), 65537, "the whole file was read for one part of it")
        with self.subTest("Cancel during a download whose length the host does not send"):
            archive = io.BytesIO()
            with zipfile.ZipFile(archive, "w") as bundle:
                bundle.writestr("m.mtlx", '<materialx version="1.38"/>')
                bundle.writestr("a.png", os.urandom(BIG))
            del sent[:]
            test_support.serve(self, lambda url, headers: Whole(archive.getvalue()))
            with self.assertRaises(background.Stopped):
                matx_sources.GPUOpenSource().fetch(self.record(_resolved=[("1k", "id", URL)]), "1k",
                                                   os.path.join(self.dir, "no length"), progress=cancelled)
            self.assertEqual(1, len(sent), "the download went on to its end")
        with self.subTest("records with nothing to download show each one as it starts and stop on Cancel"):
            test_support.pin_env(self, "OCIO", "/dev/null")    # the save checks it
            pane, shown, bar = test_support.fixture_pane(self), [], []
            sources, measuring = pane.matx_online_model._sources, _Measured()
            sources.append(measuring)
            self.addCleanup(sources.remove, measuring)
            ui = types.SimpleNamespace(
                displayMessage=lambda *a, **k: None, setStatusMessage=lambda text, **k: shown.append(text),
                paneTabs=lambda: (test_support.network_editor(hou.node("/mat")),))
            stones = [measured("a", "Granite"), measured("b", "Marble"), measured("c", "Slate")]
            model, title = pane.material_model, messages.IMPORTING_MATERIALS
            names = [messages.STATUS_LINE % ("%s %d/3  %s" % (title, number, name)) for number, name in (
                (1, "Granite"), (2, "Marble"), (3, "Slate"))]
            stopped = [messages.STATUS_LINE % (messages.ONLINE_IMPORT_STOPPED % (done, 3)) for done in (0, 1)]
            pane.work_shown.connect(lambda kind, _done, _total: bar.append(kind is not None))
            with mock.patch.object(hou, "ui", ui, create=True), \
                    mock.patch.object(debug, "_ui", rc_calls.HoudiniUI), \
                    mock.patch.object(thumbs.ThumbNailRenderer, "render_assets", lambda *a, **k: None):
                before = test_support.asset_ids(model)
                pane.online_import.import_records(stones)
                self.assertEqual([], test_support.arrived(model, before), "the call held Houdini")
                test_support.finish_imports()
                self.assertEqual((names + [""], 3, (True, False)), (
                    shown, len(test_support.arrived(model, before)), (bar[0], bar[-1])))
                before, shown[:] = test_support.asset_ids(model), []

                def cancel_after_one(_kind, _done, _total):
                    if len(test_support.arrived(model, before)) == 1:
                        pane.cancel_work()
                pane.work_shown.connect(cancel_after_one)
                pane.online_import.import_records(stones)
                test_support.finish_imports()
                pane.work_shown.disconnect(cancel_after_one)
                self.assertEqual((["Granite"], ["", stopped[1]]), (
                    [made.name for made in test_support.arrived(model, before)], shown[-2:]))
                shown[:], scene = [], hou.node("/mat").children()
                pane.online_import.import_records_to_scene(stones)
                pane.cancel_work()
                test_support.finish_imports()
                self.assertEqual((stopped[:1], scene), (shown[-1:], hou.node("/mat").children()))

    def test_on20_each_source_lists_and_one_not_reached_is_named_while_the_others_list(self):
        sources = [_Listing("Brick Works"), _Listing("Gone Site", reached=False),
                   _Listing("Stone Yard")]
        with mock.patch.object(matx_sources, "all_sources", lambda: sources), \
                test_support.captured_log() as log:
            model = matx_library.MatxOnlineLibrary()
            self.addCleanup(matx_library.engine.shutdown)
            model.reload(force=True)
            test_support.pump_until(lambda: not model._loading)
        self.assertEqual(["From Brick Works", "From Stone Yard"], sorted(
            model.index(row, 0).data() for row in range(model.rowCount())))
        self.assertEqual(["Gone Site cannot be reached at the moment."], log.messages("refuse"),
                         log.messages(None))
        main, refreshed, listed, overlapped = QtCore.QThread.currentThread(), [], [], []
        release, first_done = threading.Event(), threading.Event()

        class Held(_Listing):    # its first listing waits until released: Refresh comes during it
            def refresh(self):
                refreshed.append(QtCore.QThread.currentThread() is not main)

            def list_materials(self, search="", offset=0, limit=60):
                listed.append(len(listed) + 1)
                number = listed[-1]
                if number == 1:
                    release.wait(10)
                    first_done.set()
                else:
                    overlapped.append(not first_done.is_set())
                return [matx_sources.MatxRecord(source=self.name, uid="m", title="Listing %d" % number)]
        with mock.patch.object(matx_sources, "all_sources", lambda: [Held("Held")]):
            model = matx_library.MatxOnlineLibrary()
            self.addCleanup(matx_library.engine.shutdown)
            model.reload(force=True)
            test_support.pump_until(lambda: listed)
            online.OnlineContext(types.SimpleNamespace(matx_online_model=model)).menu_refresh([], None)
            test_support.pump_until(lambda: len(listed) == 2 or any(
                worker.requests.asked for worker in model._workers))
            release.set()
            test_support.pump_until(lambda: len(listed) == 2 and not model._workers)
        self.assertEqual((["Listing 2"], {True}, [False]), ([model.index(row, 0).data() for row in range(
            model.rowCount())], set(refreshed), overlapped),
            "Refresh during a listing, a source reset on the UI thread, or two listings at once")

        lost = matx_sources.MatxRecord("Gone Site", "a", "A", preview_url="https://gone.example/a.png")
        with mock.patch.object(matx_sources, "all_sources", lambda: [_Listing("Gone Site")]):
            model = matx_library.MatxOnlineLibrary()    # a source not reached gives no tile picture
        self.addCleanup(matx_library.engine.shutdown)
        fetched = []
        self.enterContext(mock.patch.object(model, "_start_fetches", fetched.extend))
        model._all, model._loaded = [lost], True
        model._apply_filter()
        model.tile_picture(0)
        test_support.pump_until(lambda: fetched)
        model._on_preview_failed(model._preview_key(lost))
        self.assertEqual("face_material", model.picture_for_view(0)["art"], "a failed picture is empty")
        model.reload()    # the Online view opened again
        model.tile_picture(0)
        test_support.pump_until(lambda: len(fetched) == 2)
        self.assertEqual(2, len(fetched), "a failed picture is never asked for again")
        numbers = matx_sources.MatxRecord("Gone Site", "v", "V", kind="values",
                                          payload={"values": {"color": [0.5, 0.4, 0.3]}})
        model._all = [numbers]
        model._apply_filter()
        drawn = model.tile_picture(0).paint()    # a record of numbers draws its own icon
        self.assertEqual((False, 0), (drawn.isNull(), drawn.pixelColor(0, 0).alpha()),
                         "the icon drawn from a record's values has a ground of its own")

    def test_on33_a_hosted_picture_that_did_not_come_is_asked_for_again_after_a_reload(self):
        class Hosting(_Listing):    # a source with hosted pictures; no read is made here
            def read_thumb_to(self, record, path):
                raise urllib.error.URLError("no route to host")
        hosted = matx_sources.MatxRecord("Store", "h", "H", payload={"preview": {"crc": 7}})
        with mock.patch.object(matx_sources, "all_sources", lambda: [Hosting("Store")]):
            model = matx_library.MatxOnlineLibrary()
        self.addCleanup(matx_library.engine.shutdown)
        fetched = []
        self.enterContext(mock.patch.object(model, "_start_fetches", fetched.extend))
        model._all, model._loaded = [hosted], True
        model._apply_filter()
        model.tile_picture(0)
        test_support.pump_until(lambda: fetched)
        model._on_preview_failed(model._preview_key(hosted))    # the store was not reached
        self.assertEqual((1, "face_material"), (len(fetched), model.picture_for_view(0)["art"]),
                         "a hosted picture that failed gives way to the record's next picture")
        model.reload()    # the Online view opened again, or refreshed
        model.tile_picture(0)
        test_support.pump_until(lambda: len(fetched) == 2, timeout=2.0)
        self.assertEqual(2, len(fetched), "a hosted picture that failed once is never asked for again")

    def test_on22_a_scene_download_is_reused_only_at_the_same_resolution(self):
        hip = test_support.hip_in_scratch(self)
        record, fetcher = self.record(), _Fetch()
        one, two = (matx_import.SceneFolder().download_of(record, res) for res in ("1k", "2k"))
        self.assertNotEqual(one, two)
        self.assertTrue(one.startswith(os.path.join(hip, matx_import.SCENE_DOWNLOADS)))
        for dest, resolution in ((one, "1k"), (one, "1k"), (two, "2k")):
            self.assertEqual("", matx_import._producer_for(record, fetcher, resolution, dest)[2])
        self.assertEqual(["1k", "2k"], fetcher.fetched, "a download was not reused, or was")
        with matx_import.fetch_for_library(record, fetcher, "1k", "Karma") as first, \
                matx_import.fetch_for_library(record, fetcher, "1k", "Karma") as second:
            self.assertNotEqual(first.dest, second.dest, "two library imports share one download")

    def test_on24_a_missing_texture_is_matched_by_name_or_named_and_the_rest_imports(self):
        class Short(_Fetch):    # the document names three textures; the download holds a.jpg and b.png

            def fetch(self, record, resolution, dest, progress=None):
                test_support.put(dest, "a.jpg", b"a")
                test_support.put(dest, "b.png", b"b")
                return {"mtlx": test_support.put(dest, "m.mtlx", '<materialx version="1.38">%s</materialx>' % "".join(
                    '<input value="%s"/>' % name for name in ("a.jpg", "b.jpg", "tex/c.jpg")))}

        dest = os.path.join(self.dir, "tex", "brick")
        with test_support.captured_log() as log:
            produce, _note, error = matx_import._producer_for(self.record(), Short(), "1k", dest)
        self.assertEqual((True, ""), (produce is not None, error), "the rest did not import")
        with open(os.path.join(dest, "m.mtlx"), encoding="utf-8") as handle:
            self.assertIn('value="b.png"', handle.read(), "b.jpg was not matched by its name")
        self.assertEqual([messages.DOWNLOAD_TEXTURES_MISSING % ("Brick", "c.jpg")], log.messages())

    def test_on28_a_download_whose_rename_is_refused_for_a_moment_is_put_in_place_on_a_later_try(self):
        real, refusals = os.rename, [2]

        def refused(source, dest):
            if source.endswith(".downloading") and refusals[0]:
                refusals[0] -= 1
                raise PermissionError(13, "Access is denied", source, 5, dest)
            return real(source, dest)

        dest = os.path.join(self.dir, "tex", "brick")
        with mock.patch.object(hostos, "HELD_WAITS", (0, 0, 0)), mock.patch.object(os, "rename", refused):
            produce, _note, error = matx_import._producer_for(self.record(), _Fetch(), "1k", dest)
            self.assertEqual((True, "", True), (produce is not None, error,
                                                os.path.isfile(os.path.join(dest, "m.mtlx"))))
            shutil.rmtree(dest)
            refusals[0] = 100    # refused for good
            produce, _note, error = matx_import._producer_for(self.record(), _Fetch(), "1k", dest)
        self.assertEqual((None, True), (produce, error.startswith("The download could not be put in place")))
        self.assertEqual([], os.listdir(os.path.dirname(dest)), "the refused download left a folder")

    def test_on31_download_sizes_are_known_whole_or_not_at_all(self):
        down, labels = [True], {"a": "1k 8b", "b": "2k 8b", "c": "4k 8b"}

        def answer(url, headers):
            pid = url.rstrip("/").rsplit("/", 1)[-1]
            if pid == "c" and down[0]:
                return urllib.error.URLError("timed out")
            return {"label": labels[pid], "file_url": "https://example.invalid/%s.zip" % pid}

        test_support.serve(self, answer)
        source, record = matx_sources.GPUOpenSource(), self.record(packages=["a", "b", "c"])
        with mock.patch.object(debug, "note") as note:
            self.assertEqual([], source.resolutions(record), "a part of the sizes passed for all")
        self.assertIn(source.name, note.call_args.args[0])
        down[0] = False    # the site answers again: the same record is looked up anew
        self.assertEqual(["1k", "2k", "4k"], source.resolutions(record))

    def test_on32_an_entry_without_a_name_is_left_out_and_the_rest_lists(self):
        source = matx_sources.PhysicallyBasedSource()
        named = [{"name": "Material %d" % n, "color": [0.5, 0.4, 0.3]} for n in range(400)]
        nameless = [{"color": [0.1, 0.1, 0.1]}, {"name": None, "color": [0.2, 0.2, 0.2]}]
        test_support.serve(self, lambda url, headers: named + nameless if url.endswith(
            "/materials") else urllib.error.URLError("no previews"))
        listed = source.list_materials(limit=1000)
        self.assertEqual([m["name"] for m in named], [record.uid for record in listed])

    def test_on34_a_scene_download_that_stops_leaves_no_tex_folder_it_made(self):
        hip = test_support.hip_in_scratch(self)
        two = [matx_sources.MatxRecord(source="Test", uid=uid, title=uid) for uid in ("ash", "birch")]
        for was_there in ([], [matx_import.SCENE_DOWNLOADS]):    # then with a `tex` folder of the artist's
            for fail in (OSError("cut off"), background.Stopped()):
                with self.subTest(type(fail).__name__, was_there=was_there):
                    folder = matx_import.SceneFolder()
                    whole = matx_import.fetch_for_scene(two[0], _Fetch(), "1k", folder, "/mat")
                    with self.assertRaises((matx_import.NotFetched, background.Stopped)):
                        matx_import.fetch_for_scene(two[1], _Fetch(fail), "1k", folder, "/mat")
                    self.assertEqual([os.path.basename(whole.dest)], os.listdir(folder.path))
                    matx_import.discard([whole, NotImplementedError()])
                    self.assertEqual(was_there, os.listdir(hip), "a tex folder it made stayed, or one went")
            os.makedirs(folder.path, exist_ok=True)
        whole = matx_import.fetch_for_scene(two[0], _Fetch(), "1k", folder, "/mat")
        matx_import.discard([matx_import.fetch_for_scene(two[0], _Fetch(), "1k", folder, "/mat")])
        self.assertTrue(os.path.isdir(whole.dest), "a download that was there before went with a Cancel")

    def test_on26_import_to_scene_keeps_its_download_in_hip_tex_as_write_paths_as_says(self):
        test_support.pin_env(self, "OCIO", "/dev/null")
        test_support.hip_in_scratch(self)
        source, record, textures = simready(self)
        destination = hou.node("/mat") or hou.node("/").createNode("mat")
        scene = sorted(node.path() for node in hou.node("/").allSubChildren())
        with hou.undos.group("one step"):
            builder, why = matx_import.build_in_scene(matx_import.fetch_for_scene(
                record, source, None, matx_import.SceneFolder(), "/mat"), destination, path_style="hip")
        self.assertIsNotNone(builder, why)
        self.addCleanup(test_support.drop_node, builder)
        images = [node.parm("file") for node in builder.children()
                  if node.type().name().startswith("mtlxtiledimage")]
        self.assertEqual(len(textures), len(images))
        self.assertEqual([], [p.unexpandedString() for p in images
                              if not p.unexpandedString().startswith("$HIP/tex/")
                              or not os.path.isfile(p.eval())])
        built = sorted(node.path() for node in hou.node("/").allSubChildren())
        hou.undos.performUndo()
        undone = sorted(node.path() for node in hou.node("/").allSubChildren())
        hou.undos.performRedo()
        self.assertEqual((scene, built), (undone, sorted(node.path() for node in hou.node("/").allSubChildren())),
                         "one undo, or its redo, did not take back or bring back the whole import")
        with self.subTest("only in a material network the editor shows"):
            pane, self.said = test_support.fixture_pane(self), []
            sources, measuring = pane.matx_online_model._sources, _Measured()
            sources.append(measuring)
            self.addCleanup(sources.remove, measuring)
            ui = types.SimpleNamespace(displayMessage=lambda text, details="", **how: self.said.append(
                (text, details)), setStatusMessage=lambda *a, **k: None)
            with mock.patch.object(hou, "ui", ui, create=True):
                self.assertEqual(*where_made(self, lambda: pane.online_import.import_records_to_scene(
                    [measured("ok", "Red stone")])))
                with hou.undos.disabler():
                    network = hou.node("/obj").createNode("matnet", "on_two")
                    chosen = hou.node("/obj").createNode("geo", "chosen")
                    chosen.setCurrent(True, True)    # what was selected before the import
                for made in (network, chosen):
                    self.addCleanup(test_support.drop_node, made)
                editor, undos = types.SimpleNamespace(pwd=lambda: network), hou.undos.undoLabels()
                with mock.patch.object(nodes.NodeHandler, "network_editors",
                                       lambda: [editor]):
                    pane.online_import.import_records_to_scene(
                        [measured("one", "Red stone"), measured("two", "Blue stone")])
                test_support.finish_imports()    # in the network shown when it was asked
                steps = hou.undos.undoLabels()
                last = [node for node in network.children() if "Blue stone" in node.comment()]
                self.assertEqual((2, ("Amaze Import to Scene",), [True], tuple(last)), (
                    len(network.children()), steps[:len(steps) - len(undos)],
                    [node.isCurrent() for node in last], hou.selectedNodes()),
                    "(materials built, undo steps, the last one current, the selection)")
                hou.undos.performUndo()
                self.assertEqual((), network.children(), "one undo did not take back both materials")

    def catalogue(self, sources):
        """A model over `sources` whose catalogue and pictures are kept in this test's folder."""
        for name in ("catalogue_cache", "preview_cache"):
            self.enterContext(mock.patch.object(
                matx_library, name, lambda name=name: os.path.join(self.dir, name)))
        self.enterContext(mock.patch.object(matx_sources, "all_sources", lambda: sources))
        model = matx_library.MatxOnlineLibrary()
        self.addCleanup(matx_library.engine.shutdown)
        return model

    def listed(self, model) -> list:
        """The titles `model` shows after listing every source again, as Refresh does."""
        model.reload(force=True)
        test_support.pump_until(lambda: not model._loading)
        return sorted(model.index(row, 0).data() for row in range(model.rowCount()))

    def test_on29_a_store_package_not_read_names_the_source_and_keeps_the_catalogue(self):
        def package(title, version=packages.FORMAT):
            blob = io.BytesIO()
            with zipfile.ZipFile(blob, "w") as bundle:
                bundle.writestr(packages.MANIFEST, json.dumps(
                    {"format": version, "entries": [{"id": title, "name": title}]}))
            return test_support.ranges_of(blob.getvalue())
        hosted = {"Stone/a.amazepkg": package("Granite"), "Wood/b.amazepkg": package("Oak"),
                  "Later/c.amazepkg": package("Newer", packages.FORMAT + 1)}
        cut = []

        def answer(url, headers):
            if url.endswith("/index.json"):
                return {"files": [{"path": "packages/" + path} for path in hosted]}
            path = url.split("/packages/")[1]
            return urllib.error.URLError("timed out") if path in cut else hosted[path](url, headers)
        test_support.serve(self, answer)
        with test_support.captured_log() as log:
            model = self.catalogue([matx_sources.AmazeSource()])
            self.assertEqual((["Granite", "Oak"], []), (self.listed(model), log.messages("refuse")),
                             "a package in a newer format is not left out without a word")
            cut.append("Wood/b.amazepkg")
            shown = self.listed(model)
        self.assertEqual((["Granite", "Oak"], ["Granite", "Oak"], 1), (
            shown, sorted(record.title for record in model._load_cache()),
            sum("Amaze" in line for line in log.messages("refuse"))), log.messages(None))

    def test_on30_a_source_without_its_categories_is_named_and_not_saved_as_the_catalogue(self):
        lost = [True]

        def answer(url, headers):
            if "/categories/" in url:
                return urllib.error.URLError("timed out") if lost else {
                    "results": [{"id": 7, "title": "metal"}]}
            return {"results": [{"id": "steel", "title": "Steel", "category": [7]}]}
        test_support.serve(self, answer)
        source = matx_sources.GPUOpenSource()
        self.enterContext(mock.patch.object(source, "_preview_places", dict))    # no hosted pictures

        def state(model) -> tuple:
            """After a listing: the tile's category, the saved ones, how often the source was named."""
            self.listed(model)
            return (model.index(0, 0).data(model.CategoryRole),
                    [record.category for record in model._load_cache() or ()],
                    sum("GPUOpen" in line for line in log.messages("refuse")))
        with test_support.captured_log() as log:
            model = self.catalogue([source])
            without = state(model)
            lost.clear()
            self.assertEqual(((["Uncategorized"], [], 1), (["Metal"], ["Metal"], 1)),
                             (without, state(model)), log.messages(None))

    def test_on35_a_source_not_reached_has_no_tab_or_tiles_and_the_others_show_what_they_list_now(self):
        brick, gone = _Listing("Brick Works"), _Listing("Gone Site")
        model = self.catalogue([brick, gone])
        saved, changes = self.listed(model), []
        model.sources_changed.connect(lambda: changes.append([source.name for source in model.shown_sources()]))
        gone.reached = False
        self.enterContext(mock.patch.object(brick, "list_materials", lambda **_asked: [
            matx_sources.MatxRecord(source=brick.name, uid="new", title="New Brick")]))
        self.assertEqual((["From Brick Works", "From Gone Site"], ["New Brick"], ["New Brick"], [["Brick Works"]]), (
            saved, self.listed(model), sorted(record.title for record in model._load_cache()), changes),
            "a source not reached kept a tab or tiles, or another kept its old ones")
        gone.reached = True
        self.listed(model)
        self.assertEqual([["Brick Works"], ["Brick Works", "Gone Site"]], changes, "its tab did not come back")

    def test_on64_opening_online_lists_the_sources_again_over_the_saved_list(self):
        brick, asked = _Listing("Brick Works"), []
        self.listed(self.catalogue([brick]))    # an earlier Houdini saved its list

        def lists_now(**_asked):
            asked.append(brick.name)
            return [matx_sources.MatxRecord(source=brick.name, uid=uid, title=uid) for uid in ("m", "new")]
        self.enterContext(mock.patch.object(brick, "list_materials", lists_now))
        model = self.catalogue([brick])

        def opened() -> list:
            """The titles shown as Online opens on its first tab, before a listing has come."""
            model.set_source(model.shown_sources()[0].name)
            model.reload()
            return [model.index(row, 0).data() for row in range(model.rowCount())]
        saved = opened()
        test_support.pump_until(lambda: not model._loading)
        self.assertEqual((["From Brick Works"], ["m", "new"], ["Brick Works"]), (saved, opened(), asked),
                         "the saved list, then what the source lists now, asked for once")

    def test_on63_gpuopen_has_no_tab_and_nothing_is_asked_of_its_site(self):
        model = self.catalogue(matx_sources.all_sources())
        with self.subTest("nothing saved, so every source offered has a tab"):
            tabs = [source.name for source in model.shown_sources()]
            self.assertEqual(("PolyHaven", False), (tabs[0], "GPUOpen" in tabs))
        with self.subTest("a list saved while it was offered"):
            model._save_cache([matx_sources.MatxRecord(source=name, uid=name, title=name)
                               for name in ("GPUOpen", "PolyHaven")])
            self.assertEqual(["PolyHaven"], [source.name for source in model.shown_sources()])
        with self.subTest("a listing"), test_support.captured_log():
            asked = test_support.serve(self, lambda url, headers: urllib.error.URLError("timed out"))
            self.listed(model)
            self.assertEqual((True, []), (bool(asked), [url for url in asked if "gpuopen" in url]))


class InTheShownPaneTest(unittest.TestCase):
    """The Amaze pane as Houdini shows it, over a fixture library."""

    def test_on16_esc_in_the_pane_stops_the_work_shown_unless_something_open_takes_it(self):
        panel = test_support.fixture_qml_pane(self)
        view, pane, stopped = panel.view, panel.pane, []
        self.enterContext(mock.patch.object(pane, "cancel_work", lambda: stopped.append(1)))
        drawn = panel.view.rootObject().findChildren(QtQuick.QQuickItem)

        def focus(kind: str):
            """Give the keyboard to the pane's item of this QML type, and return it."""
            item = next(each for each in drawn if each.metaObject().className().startswith(kind))
            item.forceActiveFocus()
            return item

        def esc() -> tuple:
            """(claimed from Houdini's hotkeys, taken at the press, stops) of one Esc in the pane."""
            del stopped[:]
            events = [QtGui.QKeyEvent(kind, QtCore.Qt.Key.Key_Escape, QtCore.Qt.KeyboardModifier.NoModifier)
                      for kind in (QtCore.QEvent.Type.ShortcutOverride, QtCore.QEvent.Type.KeyPress)]
            for event in events:
                event.ignore()
                QtWidgets.QApplication.sendEvent(view, event)
            return events[0].isAccepted(), events[1].isAccepted(), len(stopped)
        focus("TileGrid")
        self.assertEqual((False, False, 0), esc(), "with no work Esc is Houdini's")
        pane._work_going(pane_mod.PREVIEWS, 1, 4)
        self.assertEqual((False, False, 0), esc(), "work that cannot be stopped")
        pane._work_going(pane_mod.RENDERS, 1, 4)
        self.assertEqual((True, True, 1), esc(), "the grid has the keyboard")
        focus("SidebarTree")
        self.assertEqual((True, True, 1), esc(), "the sidebar has the keyboard")
        with self.subTest("a drag"), mock.patch.object(view.drag, "running", True, create=True), \
                mock.patch.object(view.drag, "cancel") as ended:
            self.assertEqual((True, 0, 1), (esc()[1], len(stopped), ended.call_count))
        with self.subTest("open favourite icons"):
            grid = focus("TileGrid")
            grid.setProperty("iconsTile", grid)    # any item: the key asks only whether the icons are open
            self.assertEqual((0, None, 1), (esc()[2], grid.property("iconsTile"), esc()[2]))
        with self.subTest("a button's open menu"):
            button = next(each for each in drawn if each.property("opens") == "view")
            QtCore.QMetaObject.invokeMethod(button, "menuAsked", QtCore.Q_ARG(str, "view"))    # its press
            self.assertTrue(test_support.pump_until(lambda: button.property("on"), 2.0), "premise: it opened")
            first = esc()[2]
            self.assertTrue(test_support.pump_until(lambda: not button.property("on"), 2.0), "it stayed open")
            self.assertEqual((0, 1), (first, esc()[2]))
        with self.subTest("text in the search field"):
            field = next(each for each in drawn if each.metaObject().className().startswith("QQuickTextInput")
                         or each.inherits("QQuickTextInput"))
            field.forceActiveFocus()
            field.setProperty("text", "oak")
            self.assertEqual((0, "", 1), (esc()[2], field.property("text"), esc()[2]))
        for kind in (pane_mod.PREVIEWS, pane_mod.RENDERS):
            pane._work_ended(kind)


class _Measured(matx_sources.MatxSource):
    """Measured materials: uid `fails` cannot be had, `down` gets no answer."""

    name = "Measured"

    @staticmethod
    def page_url(record) -> str:
        return "https://example.invalid/" + record.uid

    @staticmethod
    def fetch(record, resolution, dest, progress=None):
        if record.uid == "fails":
            raise OSError("the site sent nothing")
        if record.uid == "down":
            raise urllib.error.URLError("no route to host")
        return {"values": {"color": [0.5, 0.4, 0.3]}}


def measured(uid: str, title: str) -> matx_sources.MatxRecord:
    return matx_sources.MatxRecord(source="Measured", uid=uid, title=title, author="A. Mason",
                                   category="Stone", tags=["rough", "red"], licence="CC0",
                                   kind="values")


class InThePaneTest(unittest.TestCase):
    """A pane on a fixture library, the Measured source among its online ones; each message kept."""

    def setUp(self):
        test_support.pin_env(self, "OCIO", "/dev/null")    # the save checks it
        self.pane = test_support.fixture_pane(self)
        self.pane.prefs.render_on_import = 1
        sources, source = self.pane.matx_online_model._sources, _Measured()
        sources.append(source)
        self.addCleanup(sources.remove, source)
        self.model, self.said, self.rendered, self.bar = self.pane.material_model, [], [], []
        ui = types.SimpleNamespace(displayMessage=lambda text, details="", **how: self.said.append(
            (text, details)), setStatusMessage=lambda text, *a, **k: self.bar.append(text),
            paneTabs=lambda: (test_support.network_editor(hou.node("/mat")),))    # the editor shows /mat
        for patcher in (mock.patch.object(hou, "ui", ui, create=True), mock.patch.object(
                thumbs.ThumbNailRenderer, "render_assets", lambda prefs, made: self.rendered.extend(
                    str(each.mat_id) for each in made))):
            patcher.start()
            self.addCleanup(patcher.stop)

    def bring(self, records, act=None) -> None:
        """`records` imported into the library, or by `act`, to the end of the import."""
        (act or self.pane.online_import.import_records)(records)
        test_support.finish_imports()

    def test_on21_the_resolution_asked_for_or_the_nearest_is_fetched(self):
        offered = ["1k", "2k", "8k"]
        self.assertEqual("2k", matx_sources.pick_resolution(offered, "2k"))
        self.assertEqual("8k", matx_sources.pick_resolution(offered, "4k"))
        self.assertEqual("8k", matx_sources.pick_resolution(offered, "16k"))
        self.assertIsNone(matx_sources.pick_resolution([], "2k"))
        fetched = []

        class Sized(matx_sources.MatxSource):    # a material downloaded at one of `offers`
            name, offers = "Sized", offered

            def resolutions(self, record):
                return self.offers

            def fetch(self, record, resolution, dest, progress=None):
                fetched.append(resolution)
                return {"mtlx": test_support.put(dest, "m.mtlx", PARTS)}

        source, tiles = Sized(), matx_sources.MatxRecord(source="Sized", uid="tiles", title="Tiles")
        self.pane.matx_online_model._sources.append(source)
        self.addCleanup(self.pane.matx_online_model._sources.remove, source)
        self.addCleanup(debug.set_ui, debug._ui)
        rc_calls.start()    # as the panel does on opening: the status line is Houdini's
        for wanted, source.offers, got, told, refusal in (
                ("2k", offered, ["2k"], [], ""),
                ("4k", offered, ["8k"], [messages.MATX_RESOLUTION_SUBSTITUTED % ("4k", "Tiles", "8k")], ""),
                ("2k", [], [], [], messages.NO_DOWNLOADABLE_PACKAGE % "Tiles"),
                ("2k", ["preview"], [], [messages.MATX_NO_RESOLUTION_OFFERED % "Tiles"],
                 messages.MATX_NO_RESOLUTION_OFFERED % "Tiles")):
            with self.subTest(wanted=wanted, offers=source.offers):
                self.pane.prefs.matx_resolution, fetched[:], self.bar[:], self.said[:] = wanted, [], [], []
                self.bring([tiles])
                self.assertEqual(([(messages.AMAZE_COULD_NOT % (1, 1), "Tiles: " + refusal)] if refusal else [],
                                  got, [""] + [messages.STATUS_LINE % text for text in told]),
                                 (self.said, fetched, self.bar[1:]), "(refused, fetched, told at the end)")

    def test_on13_esc_is_read_before_each_lookup_and_a_source_not_answering_is_asked_once(self):
        steps = []

        class Sized(matx_sources.MatxSource):    # its lookup finds no size, as when its host hangs
            name = "Sized"

            def resolutions(self, record):
                steps.append("lookup " + record.uid)
                return []

        self.pane.matx_online_model._sources.append(Sized())
        self.addCleanup(self.pane.matx_online_model._sources.pop)
        records = [matx_sources.MatxRecord(source="Sized", uid=uid, title=uid) for uid in "ab"]
        progress = background.works._progress    # where a cancelled import stops
        with mock.patch.object(background.works, "_progress", lambda work, fraction: (
                steps.append("stop read"), progress(work, fraction))):
            self.pane.online_import.import_records(records)
            self.pane.online_import.import_records_to_scene(records)
            test_support.finish_imports()
        self.assertEqual(["stop read", "lookup a", "stop read", "lookup b"] * 2, steps)

        def answer(url, headers):
            if "/gone/" in url:
                return urllib.error.HTTPError(url, 404, "Not Found", {}, None)
            return urllib.error.URLError("timed out") if "/hangs" in url else {
                "label": "2k 8b", "file_url": "https://example.invalid/p.zip"}
        asked = test_support.serve(self, answer)
        source = matx_sources.GPUOpenSource()
        with test_support.captured_log():
            found = [source.resolutions(matx_sources.MatxRecord(
                source="GPUOpen", uid="steel", title="Steel", payload={"packages": packages}))
                for packages in (["hangs1", "hangs2", "hangs3"], ["gone", "there"])]
        self.assertEqual(([[], ["2k"]], ["hangs1", "gone", "there"]),
                         (found, [url.rstrip("/").rsplit("/", 1)[-1] for url in asked]))

    def test_on23_the_new_material_has_its_renderer_fields_and_a_credit_comment(self):
        folder = test_support.scratch_dir("amaze_on23_")
        self.addCleanup(shutil.rmtree, folder, True)
        document = test_support.put(folder, "parts.mtlx", PARTS)
        with hou.undos.disabler():
            builder = hou.node("/mat").createNode("subnet")
        self.addCleanup(test_support.drop_node, builder)
        with test_support.captured_log() as log:
            mtlx_to_nodes.build_material(document, builder, "Parts")
        self.assertEqual(({"specular_roughness": ("split", "outz"), "metalness": ("parts", "outy"),
                           "base_color": ("tinted", "out")}, (0.2, 0.4, 0.6)), (
            {wire.outputName(): (wire.inputNode().name(), wire.inputName())    # hou names a wire by its ends
             for wire in builder.node("surface").inputConnections()},
            tuple(round(value, 4) for value in builder.node("tinted").parmTuple("in1_color3").eval())))
        self.assertTrue(any("surface.coat" in line for line in log.messages()), log.messages())
        with self.subTest("the surface the document's material names is the one wired"):
            surfaces = "".join('<%s name="%s" type="surfaceshader"><input name="%s" type="color3" '
                               'value="0.5, 0.5, 0.5"/></%s>' % (kind, name, colour, kind)
                               for kind, name, colour in (("standard_surface", "red_paint", "base_color"),
                                                          ("standard_surface", "blue_paint", "base_color"),
                                                          ("gltf_pbr", "gltf_paint", "base_color")))
            for named in ("blue_paint", "gltf_paint"):
                document = test_support.put(folder, named + ".mtlx", (
                    '<?xml version="1.0"?><materialx version="1.38">%s<surfacematerial name="Paint" '
                    'type="material"><input name="surfaceshader" type="surfaceshader" nodename="%s"/>'
                    '</surfacematerial></materialx>' % (surfaces, named)))
                with hou.undos.disabler():
                    built = hou.node("/mat").createNode("subnet")
                self.addCleanup(test_support.drop_node, built)
                shader, _displacement = mtlx_to_nodes.build_material(document, built, "Paint")
                self.assertEqual(named, shader.name() if shader is not None else None)
        with self.subTest("an input Houdini's node does not have is left out and named"):
            document = test_support.put(folder, "unknown.mtlx", (
                '<?xml version="1.0"?><materialx version="1.38"><image name="map" type="color3"/>'
                '<standard_surface name="paint" type="surfaceshader"><input name="no_such_input" '
                'type="color3" nodename="map"/></standard_surface><surfacematerial name="Paint" '
                'type="material"><input name="surfaceshader" type="surfaceshader" nodename="paint"/>'
                '</surfacematerial></materialx>'))
            with hou.undos.disabler():
                built = hou.node("/mat").createNode("subnet")
            self.addCleanup(test_support.drop_node, built)
            with test_support.captured_log() as log:
                shader, _displacement = mtlx_to_nodes.build_material(document, built, "Paint")
            self.assertEqual("paint", shader.name() if shader is not None else None)
            self.assertTrue(any("no_such_input" in line for line in log.messages()), log.messages())
        target = next((key for key in ("Redshift", "Octane") if test_support.renderer_loaded(key)), "")
        for renderer in ("Karma",) + ((target,) if target else ()):
            before = test_support.asset_ids(self.model)
            ok, why = test_support.import_into_library(
                measured("brick-7", "Brick"), _Measured(), None, self.model, self.pane.prefs,
                renderer=renderer, save=self.pane.saving.import_save(), render=False)
            self.assertTrue(ok, why)
            made, = test_support.arrived(self.model, before)
            row = made.get_as_dict()
            self.assertEqual((renderer, "Brick", ["Stone"], ["rough", "red"], "CC0", "Measured",
                              "brick-7"), (row["renderer"], row["name"], self.model.named_categories(
                                  made), row["tags"], row["license"], row["source"], row["online_uid"]))
            credit = notes.note_for(self.pane.prefs, notes.note_key("material", made.mat_id))
            self.assertTrue(all(part in credit["items"][0]["text"] for part in (
                "Measured", "A. Mason", "https://example.invalid/brick-7")), credit)

    def test_on25_a_failing_record_stops_nothing_one_message_names_it_and_esc_keeps_the_saved(self):
        before = test_support.asset_ids(self.model)
        self.bring([measured("a", "Granite"), measured("fails", "Basalt"), measured("b", "Marble")])
        self.assertEqual(["Granite", "Marble"], sorted(
            made.name for made in test_support.arrived(self.model, before)))
        self.assertEqual([(messages.AMAZE_COULD_NOT % (1, 3), "Basalt: ")], [
            (text, details[:len("Basalt: ")]) for text, details in self.said])
        self.said[:] = []
        self.bring([measured("down", "Flint")])
        self.assertEqual([(messages.AMAZE_COULD_NOT % (1, 1), "Flint: Measured cannot be reached at the moment.")],
                         self.said, "a source that gives no answer")
        self.said[:] = []
        real = nodes.NodeHandler.save_node

        def raises_at_the_second(error):
            calls = []

            def save_node(handler, *args, **how):
                calls.append(args)
                if len(calls) == 2:
                    raise error
                return real(handler, *args, **how)
            return mock.patch.object(nodes.NodeHandler, "save_node", save_node)
        before, self.rendered[:] = test_support.asset_ids(self.model), []
        with raises_at_the_second(hou.OperationInterrupted()):    # an Esc in Houdini during a save
            self.bring([measured("c", "Slate"), measured("o", "Onyx"), measured("d", "Chalk")])
        saved = test_support.arrived(self.model, before)
        self.assertEqual((["Slate"], [str(made.mat_id) for made in saved]), (
            [made.name for made in saved], self.rendered), "after Esc it is gone, or no picture")
        with self.subTest("a material saved by hand meanwhile is not this import's to render"):
            before, self.rendered[:] = test_support.asset_ids(self.model), []
            self.pane.online_import.import_records([measured("s", "Schist")])
            ok, why = test_support.import_into_library(
                measured("m", "Mine"), _Measured(), None, self.model, self.pane.prefs,
                save=self.pane.saving.import_save(), render=False)
            self.assertTrue(ok, why)
            test_support.finish_imports()
            self.assertEqual([str(made.mat_id) for made in test_support.arrived(self.model, before)
                              if made.name == "Schist"], self.rendered)
        with self.subTest("a refused save is named in the one message, with no window of its own"):
            before, self.said[:] = test_support.asset_ids(self.model), []
            with raises_at_the_second(nodes.SaveRefused("the save was refused")):
                self.bring([measured("e", "Jade"), measured("f", "Opal"), measured("g", "Agate")])
            self.assertEqual((["Agate", "Jade"], [(messages.AMAZE_COULD_NOT % (1, 3),
                                                   "Opal: the save was refused")]), (
                sorted(made.name for made in test_support.arrived(self.model, before)), self.said))
        with self.subTest("a category no material was saved into is removed again"):
            categories = self.pane.category_model
            names = [categories.name_of(key) for key in categories.top_keys()]
            refused = matx_sources.MatxRecord(source="Measured", uid="h", title="Pumice",
                                              category="Refused Stone", kind="values")
            with mock.patch.object(nodes.NodeHandler, "save_node", side_effect=nodes.SaveRefused("no")):
                self.bring([refused])
            self.assertEqual(names, [categories.name_of(key) for key in categories.top_keys()])

    def pick(self, *paths) -> list:
        """MaterialX Import with `paths` picked in Houdini's file dialog: the materials it saved."""
        before, hou.ui.selectFile = test_support.asset_ids(self.model), lambda **how: " ; ".join(paths)
        self.bring(None, lambda _none: self.pane.saving.import_materialx())
        return sorted(test_support.arrived(self.model, before), key=lambda made: made.name)

    def test_on67_materialx_import_saves_each_material_of_a_file_with_its_own_nodes_and_textures(self):
        folder = test_support.scratch_dir("amaze_on67_")
        self.addCleanup(shutil.rmtree, folder, True)
        images = {name: name.encode("utf-8") for name in ("oak.png", "red.1001.png", "red.1002.png")}
        for name, body in images.items():
            test_support.put(folder, "Images/" + name, body)
        two = test_support.put(folder, "Sets/two.mtlx", LOCAL % (
            LOCAL_MATERIAL % {"name": "Oak", "file": "oak.png"}
            + LOCAL_MATERIAL % {"name": "Brick", "file": "red.&lt;UDIM&gt;.png"}))
        one = test_support.put(folder, "one.mtlx", PARTS)
        picked, floors = test_support.library_state(folder), self.pane.category_model.check_add_category("Floors")
        with mock.patch.object(type(self.pane.sections["material"]), "sidebar_category", lambda section: floors):
            made = self.pick(two, one)
        self.assertEqual(([], [(name, "Karma", ["Floors"]) for name in ("Brick", "Oak", "Parts")]), (self.said, [
            (each.name, each.renderer, self.model.named_categories(each)) for each in made]))
        self.assertEqual(sorted(str(each.mat_id) for each in made), sorted(self.rendered))
        kept = {os.path.basename(path): body for path, body in test_support.library_state(
            self.pane.prefs.dir).items() if "/textures/" in path}
        self.assertEqual(images, {name: kept.get(name) for name in images})
        for each, surface in zip(made, ("Brick_surface", "Oak_surface", "surface")):
            with self.subTest(each.name), material_actions.rebuilt(self.pane.prefs, each) as (node, _network):
                self.assertEqual([surface], [
                    child.name() for child in node.children() if child.type().name() == "mtlxstandard_surface"])
            if each.name != "Parts":    # a float on inputs whose node makes a vector2 and a colour
                values = test_support.usd_material(material.payload_path(
                    self.pane.prefs, each.mat_id, library_files.USD_SUFFIX, self.model.DB_FILENAME))[1]
                self.assertEqual((3.0, 0.5), (values[each.name + "_tiles.in"], values[each.name + "_darker.in2"]))
        self.assertEqual(picked, test_support.library_state(folder), "the picked files were changed")

    def test_on68_a_file_or_texture_that_fails_is_named_and_the_rest_are_imported(self):
        folder = test_support.scratch_dir("amaze_on68_")
        self.addCleanup(shutil.rmtree, folder, True)
        broken = test_support.put(folder, "broken.mtlx", "<materialx")
        empty = test_support.put(folder, "empty.mtlx", LOCAL % "")
        lacking = test_support.put(folder, "Sets/lacking.mtlx", LOCAL % (
            LOCAL_MATERIAL % {"name": "Lacking", "file": "gone.png"}))
        self.assertEqual([("Lacking", ["Uncategorized"])], [    # the sidebar shows All
            (each.name, self.model.named_categories(each)) for each in self.pick(broken, empty, lacking)])
        (text, details), = self.said
        self.assertEqual(messages.AMAZE_COULD_NOT % (2, 3), text)
        for named in ("broken.mtlx: ", "empty.mtlx: " + messages.MATERIALX_FILE_EMPTY,
                      messages.MATERIAL_TEXTURES_NOT_FOUND % ("Lacking", os.path.join(folder, "Images", "gone.png"))):
            self.assertIn(named, details)

    def havens(self, *uids, **includes) -> list:
        """A PolyHaven record per uid at 2k: its .mtlx and `a.png` and `b.png`, or the names given."""
        self.pane.prefs.matx_resolution = "2k"
        return [matx_sources.MatxRecord(source="PolyHaven", uid=uid, title=uid.title(), category="Stone", payload={
            "_files": {"mtlx": {"2k": {"mtlx": {"url": HAVEN % (uid, uid + ".mtlx"), "include": {
                name: {"url": HAVEN % (uid, os.path.basename(name))}
                for name in includes.get(uid, ("a.png", "b.png"))}}}}}}) for uid in uids]

    def transfers(self, during=lambda url, on_bytes: None):
        """Each transfer replaced: `during(url, on_bytes)`, then a small file; notes what was asked."""
        noted, others = types.SimpleNamespace(asked=[], folders=set()), set(threading.enumerate())
        names = set()

        def stream_into(url, path, on_bytes=None, ceiling=0):
            names.add(threading.current_thread().name)
            noted.asked.append(url)
            noted.folders.add(os.path.dirname(path))
            during(url, on_bytes)
            body = (PARTS if url.endswith(".mtlx") else url).encode("utf-8")
            with open(path, "wb") as handle:
                handle.write(body)
            on_bytes(len(body), len(body))
            return len(body)

        def workers():
            return [each for each in threading.enumerate() if each not in others and each.name in names]

        def ended():
            for thread in workers():
                thread.join(10)
            return not workers()
        noted.workers, noted.ended = workers, ended
        patcher = mock.patch.object(matx_sources, "stream_into", stream_into)
        patcher.start()
        self.addCleanup(patcher.stop)
        return noted

    def building(self, before_build):
        """`before_build(name)` is called on the main thread as each material is about to be built."""
        real = mtlx_to_nodes.build_material

        def build(path, builder, name, *only):
            before_build(name)
            return real(path, builder, name, *only)
        return mock.patch.object(mtlx_to_nodes, "build_material", build)

    def test_on36_files_come_together_up_to_the_setting_and_the_next_ones_while_one_is_built(self):
        self.pane.prefs.matx_parallel_downloads = 3
        records = self.havens("ash", "birch", "cedar", "dogwood")
        urls = [[url for url, _path in matx_sources.PolyHavenSource().files(record, "2k")] for record in records]
        together, started = threading.Barrier(3), {url: threading.Event() for each in urls for url in each}
        ahead, asked_ahead, seen, waiting = downloads.ahead, set(), [], []
        two_queued, connections = threading.Event(), []

        def during(url, on_bytes):
            started[url].set()
            together.wait(10)    # goes on only once three transfers are in it
            if url in urls[0]:    # all three still in flight, with the next material's files queued
                two_queued.wait(10)
                connections.append(len(noted.workers()))

        def queued(some):
            some = list(some)
            asked_ahead.update(some)
            waiting.append(len(asked_ahead) - len(noted.asked))
            ahead(some)
            if asked_ahead.issuperset(urls[1]):
                two_queued.set()

        def before_build(name):
            coming = urls[[record.title for record in records].index(name) + 1:][:1]
            seen.append([started[url].wait(10) for each in coming for url in each])
        noted, before = self.transfers(during), test_support.asset_ids(self.model)
        with self.building(before_build), mock.patch.object(downloads, "ahead", queued):
            self.bring(records)
        self.assertEqual([], [text for text, _details in self.said if text])
        made = test_support.arrived(self.model, before)
        self.assertEqual([record.title for record in records], sorted(one.name for one in made))
        self.assertEqual([[True] * 3] * 3 + [[]], seen, "the next material's files waited for this one's build")
        self.assertLessEqual(max(waiting), 6, "more files wait than this material's and the next connections'")
        self.assertEqual(sorted(url for each in urls for url in each), sorted(noted.asked), "not each file once")
        self.assertEqual([3] * 3, connections, "not as many connections as the setting")
        for one in made:
            folder = material.asset_dir(self.pane.prefs, "materials.json", one.mat_id)
            for name in ("a.png", "b.png"):
                with open(os.path.join(folder, name), encoding="utf-8") as handle:
                    self.assertEqual(HAVEN % (one.name.lower(), name), handle.read(), "another file's bytes")
        with self.subTest("a download the scene already holds is not fetched ahead"):
            test_support.hip_in_scratch(self)
            kept = self.havens("elm", "fir")
            test_support.put(matx_import.SceneFolder().download_of(kept[1], "2k"), "fir.mtlx", PARTS)
            noted.asked[:], started = [], collections.defaultdict(threading.Event)
            nodes_before = set(hou.node("/mat").children())
            self.bring(kept, self.pane.online_import.import_records_to_scene)
            built = set(hou.node("/mat").children()) - nodes_before
            for node in built:
                self.addCleanup(test_support.drop_node, node)
            self.assertEqual((2, {"elm"}), (len(built), {url.split("/")[-2] for url in noted.asked}))

    def test_on37_a_file_failing_ahead_fails_its_own_material_as_it_would_alone(self):
        self.pane.prefs.matx_parallel_downloads = 3
        bad = HAVEN % ("birch", "b.png")
        for fail, why in (
                (urllib.error.URLError("no route to host"), messages.ONLINE_SOURCES_NOT_REACHED % "PolyHaven"),
                (matx_sources.ShortDownload(bad, 10, 99),
                 "Download failed: truncated download: got 10 of 99 bytes from " + bad)):
            failing = threading.Event()

            def during(url, on_bytes, fail=fail, failing=failing):
                if url == bad:
                    failing.set()
                    raise fail
            noted, ahead = self.transfers(during), []
            before, self.said[:] = test_support.asset_ids(self.model), []
            with self.subTest(type(fail).__name__), self.building(
                    lambda name, ahead=ahead, failing=failing: ahead.append((name, failing.wait(10)))):
                self.bring(self.havens("ash", "birch", "cedar"))
                self.assertEqual([("Ash", True), ("Cedar", True)], ahead, "it did not fail while Ash was built")
                self.assertEqual(["Ash", "Cedar"], sorted(
                    one.name for one in test_support.arrived(self.model, before)))
                self.assertEqual(1, noted.asked.count(bad), "the failed file was asked for again")
                self.assertEqual([(messages.AMAZE_COULD_NOT % (1, 3), "Birch: " + why)], self.said)
                self.said[:] = []
                self.bring(self.havens("birch"))
                self.assertEqual([(messages.AMAZE_COULD_NOT % (1, 1), "Birch: " + why)], self.said)

    def test_on38_after_esc_or_the_end_nothing_more_starts_and_the_unused_files_go(self):
        self.pane.prefs.matx_parallel_downloads = 2
        names = ("a.png", "b.png", "c.png", "d.png")
        records = self.havens("ash", "birch", "cedar", ash=names, birch=names, cedar=names)
        blocked = {HAVEN % ("birch", name): threading.Event() for name in names[:2]}
        go, pressed, went_on = threading.Event(), [], []

        def during(url, on_bytes):
            if url in blocked:
                on_bytes(1, 100)
                blocked[url].set()
                go.wait(30)
                on_bytes(2, 100)    # its next chunk, after the batch is over
                went_on.append(url)

        def cancel(_name):    # while Birch's files are on their way
            pressed.append([event.wait(10) for event in blocked.values()])
            self.pane.cancel_work()
        self.addCleanup(go.set)
        noted, before = self.transfers(during), test_support.asset_ids(self.model)
        with self.building(cancel):
            self.bring(records)
        self.assertEqual([[True, True]], pressed)
        self.assertEqual(2, len(noted.workers()), "Cancel waited for the transfers")
        self.assertEqual(["Ash"], [one.name for one in test_support.arrived(self.model, before)])
        asked = [HAVEN % ("ash", name) for name in names + ("ash.mtlx",)] + [
            HAVEN % ("birch", name) for name in names[:2] + ("birch.mtlx",)]
        go.set()
        self.assertEqual((True, []), (noted.ended(), went_on), "a transfer went on after the batch")
        self.assertEqual(sorted(asked), sorted(noted.asked), "a download started after Cancel")
        self.assertEqual([False], [os.path.exists(folder) for folder in noted.folders], "its files stayed")
        with self.subTest("a file fetched ahead that no material takes"):
            noted = self.transfers()
            with mock.patch.object(debug, "alert"):    # the path outside the download is reported
                self.bring(self.havens("dogwood", dogwood=("a.png", "../../out.png")))
            self.assertTrue(noted.ended())
            self.assertEqual((3, [False]), (len(noted.asked), [os.path.exists(one) for one in noted.folders]))

    def test_on60_a_library_or_user_change_or_a_closed_pane_stops_the_import_where_it_was_started(self):
        from amaze.prefs import persistence
        prefs, library, ended = self.pane.prefs, self.pane.library, []
        home, holder = (prefs.dir, str(prefs.library_user)), types.SimpleNamespace(pane=self.pane)
        other = test_support.with_fixture_user(test_support.fresh_library(self))

        def apply_settings(**changes) -> None:    # settings.json written by another Prefs, then read again
            with open(os.path.join(prefs.path, "settings.json"), encoding="utf-8") as handle:
                named = dict(json.load(handle), **changes)
            test_support.put(prefs.path, "settings.json", json.dumps(named))
            library.reread_settings()
        for change in (library.reload, lambda: apply_settings(library_user="someone else"),
                       lambda: apply_settings(library_user=home[1]), lambda: apply_settings(directory=other),
                       lambda: library.switch_to(home[0]),
                       lambda: test_support.apply_library(self, holder, prefs.dir, "A user made in Preferences")):
            opened = (prefs.dir, str(prefs.library_user))
            before = test_support.asset_ids(self.model)
            with self.subTest(opened=opened), mock.patch.object(
                    self.pane.assets, "render_new_thumbnails",
                    lambda saved: ended.append((prefs.dir, str(prefs.library_user)))), \
                    mock.patch.object(type(prefs), "save", persistence._Persistence.save):    # a switch re-reads it
                self.pane.online_import.import_records([measured("a", "Granite")])
                change()
                self.assertEqual((False, [opened]), (background.works.busy(), ended),
                                 "(an import goes on, the library and user each ended in)")
                test_support.finish_imports()
                self.assertEqual([], [one.name for one in test_support.arrived(self.model, before)
                                      if one.name == "Granite"])
                self.assertEqual(change == library.reload, opened == (prefs.dir, str(prefs.library_user)),
                                 (home, other, opened))
            ended.clear()
        with self.subTest("a closed pane"):
            closing = test_support.another_pane(self)
            source = _Measured()
            closing.matx_online_model._sources.append(source)
            before = test_support.asset_ids(self.model)
            closing.online_import.import_records([measured("b", "Marble")])
            self.pane.online_import.import_records([measured("c", "Slate")])
            closing.deleteLater()
            QtCore.QCoreApplication.sendPostedEvents(None, QtCore.QEvent.Type.DeferredDelete)
            test_support.finish_imports()
            self.assertEqual(["Slate"], [one.name for one in test_support.arrived(self.model, before)])
        real_save = mock.patch.object(type(prefs), "save", persistence._Persistence.save)    # a switch re-reads it
        with self.subTest("Check Library"), real_save:
            shown, going = prefs_window.AmazePrefsState(prefs, pane=self.pane), []

            def changed_on_disk(*args, **how) -> None:
                going.append(background.works.busy())
            for button, stops in ((check_library.CHECK, []), (check_library.FIX, [False]),
                                  (check_library.REPAIR, [False])):
                self.pane.online_import.import_records([measured("d", "Basalt")])
                shown._check_button = button
                with mock.patch.object(check_library, "fix_light", changed_on_disk), \
                        mock.patch.object(check_dialog, "show", changed_on_disk):
                    shown.checkOrRepair()
                self.assertEqual((stops, not stops), (going, background.works.busy()),
                                 "%s: (an import went on at the change on disk, one goes on after it)" % button)
                test_support.finish_imports()
                del going[:]

    def test_on61_import_to_scene_builds_where_it_was_asked_or_builds_nothing_and_says_so(self):
        hip = test_support.hip_in_scratch(self)
        with hou.undos.disabler():
            asked, later = (hou.node("/obj").createNode("matnet", name) for name in ("asked", "later"))
        for network in (asked, later):
            self.addCleanup(test_support.drop_node, network)
        shown = [asked]
        hou.ui.paneTabs = lambda: (test_support.network_editor(shown[0]),)
        self.transfers()
        to_scene = self.pane.online_import.import_records_to_scene
        to_scene(self.havens("ash", "birch"))
        shown[0] = later    # the artist looks at another network meanwhile
        self.assertEqual((), asked.children(), "it built before every download was here")
        test_support.finish_imports()
        self.assertEqual((2, 0, []), (len(asked.children()), len(later.children()), self.said))
        downloads_dir = os.path.join(hip, matx_import.SCENE_DOWNLOADS)
        kept = sorted(os.listdir(downloads_dir))
        self.assertEqual(2, len(kept))
        shown[0] = asked
        for stop, told in ((lambda: test_support.drop_node(asked), messages.NO_MATERIAL_DESTINATION_NETWORK),
                           (self.pane.cancel_work, None)):
            with self.subTest(told=told):
                self.said[:], self.bar[:] = [], []
                fetched, real = [], matx_import.fetch_for_scene

                def fetch(*args, real=real, fetched=fetched, **how):
                    fetched.append(real(*args, **how))
                    return fetched[-1]
                with mock.patch.object(matx_import, "fetch_for_scene", fetch), \
                        mock.patch.object(debug, "_ui", rc_calls.HoudiniUI):
                    to_scene(self.havens("ash", "cedar", "dogwood"))
                    running = background.works._running
                    self.assertTrue(test_support.pump_until(lambda: running.taken or fetched))
                    stop()
                    test_support.finish_imports()
                self.assertEqual(([told] if told else []), [text for text, _details in self.said])
                self.assertEqual(0, len(later.children()))
                self.assertEqual(kept, sorted(os.listdir(downloads_dir)), "its downloads stayed, or an older one went")
                if told is None:
                    self.assertEqual(messages.STATUS_LINE % (messages.ONLINE_IMPORT_STOPPED % (0, 3)), self.bar[-1])
            shown[0] = later

    def test_on62_the_bar_shows_one_kind_of_work_in_order_and_stop_stops_that_one(self):
        from amaze.render import husk_job
        pane, shown, stopped = self.pane, [None, None], []

        def followed(kind, done, total):
            shown[:] = [kind is not None, (done, total)]
        pane.work_shown.connect(followed)
        imports, renders, files = background.works, husk_job.jobs, pane.file_files_model
        previews, library = pane.matx_online_model, background.library_works
        writing, own = [], library_db.key_of(pane.prefs)    # the USD files being written, of this library
        self.addCleanup(lambda: [each.activeChanged.emit(False) for each in (renders, imports, library)])
        for owner, name, instead in (
                (imports, "cancel", lambda: stopped.append("import")),
                (renders, "cancel", lambda: stopped.append("render")),
                (files, "cancel_conversions", lambda: stopped.append("file")),
                (previews, "stop_listing", lambda: stopped.append("listing")),
                (library, "cancel", lambda *_args, **_how: stopped.append("library")),
                (library, "work_of", lambda key: writing[0] if writing and key == own else None)):
            patcher = mock.patch.object(owner, name, instead)
            patcher.start()
            self.addCleanup(patcher.stop)
        going = types.SimpleNamespace(title=messages.WORK_USD_FILES, progress=lambda: (3, 200))

        def bar(*told) -> tuple:
            """What the bar shows after each signal, and what the stop button then stops."""
            for signal, args in told:
                signal.emit(*args)
            del stopped[:]
            pane.cancel_work()
            return (shown[0], shown[1] if shown[0] else None, list(stopped))
        pane.choose_tab("file")
        self.assertEqual((True, (1, 4), ["file"]), bar((files.progress_changed, (1, 4))))
        self.assertEqual((True, (30, 100), ["render"]), bar(
            (renders.activeChanged, (True,)), (renders.progressed, (30, 100)), (files.progress_changed, (2, 4))))
        self.assertEqual((True, (50, 200), ["import"]), bar(
            (imports.activeChanged, (True,)), (imports.progressed, (50, 200)), (renders.progressed, (60, 100))))
        self.assertEqual((True, (60, 100), ["render"]), bar((imports.activeChanged, (False,))))
        self.assertEqual((True, (2, 4), ["file"]), bar((renders.activeChanged, (False,))))
        self.assertEqual((False, None, []), bar((files.progress_changed, (4, 4))))
        self.assertEqual((False, None, []), bar((previews.progress_changed, (1, 9))), "previews, not online")
        with mock.patch.object(pane, "is_online", lambda: True):
            self.assertEqual((True, (1, 9), []), bar((previews.progress_changed, (1, 9))))
            self.assertEqual((True, (1, 9), []), bar((files.progress_changed, (1, 4))), "File, while online")
        bar((renders.activeChanged, (True,)), (files.progress_changed, (1, 4)))
        pane.choose_tab("material")
        self.assertEqual((True, (0, 100), ["render"]), bar(), "another section took a render off the bar")
        self.assertEqual((False, None, []), bar((renders.activeChanged, (False,))), "File's work, on Material")
        self.assertEqual((False, None, []), bar((library.progressed, (1, 9))), "another library's files")
        writing.append(going)
        self.assertEqual((True, (3, 200), []), bar((library.activeChanged, (True,))))
        with mock.patch.object(pane, "is_online", lambda: True):
            self.assertEqual((True, (3, 200), []), bar((previews.progress_changed, (1, 9))), "previews over a library")
            self.assertEqual((True, (2, 5), ["listing"]), bar((previews.listing_changed, (2, 5))))
            self.assertEqual((True, (3, 200), []), bar((previews.listing_changed, (0, 0))))
        self.assertEqual((True, (0, 100), ["render"]), bar((renders.activeChanged, (True,))))
        bar((renders.activeChanged, (False,)))
        pane.choose_tab("file")
        self.assertEqual((True, (1, 4), ["file"]), bar((files.progress_changed, (1, 4))))
        self.assertEqual((True, (3, 200), []), bar((files.progress_changed, (4, 4))))
        writing.clear()
        self.assertEqual((False, None, []), bar((library.activeChanged, (False,))))

    def test_on55_each_import_summary_lists_ten_failures_and_says_how_many_more(self):
        online, package = self.pane.online_import, self.pane.package_import
        hou.ui.selectFile = lambda **how: "any.amazepkg"

        def import_package(records) -> None:
            summary = {"imported": 0, "files": 0, "refused": len(records), "problems": [
                "%s: refused" % record.title for record in records]}
            with mock.patch.object(package, "import_file", return_value=summary):
                package.import_package()
        for act in (online.import_records, online.import_records_to_scene, package.restore, import_package):
            for count, last in ((10, "stone 9:"), (12, "... and 2 more.")):
                with self.subTest(act.__name__, count=count):
                    self.said.clear()
                    self.bring([matx_sources.MatxRecord(source="Nowhere", uid=str(number), title="stone %d" % number)
                                for number in range(count)], act)
                    (_text, details), = self.said
                    lines = details.split("\n")
                    self.assertEqual(["stone %d" % number for number in range(10)],
                                     [line.split(":")[0] for line in lines[:10]])
                    self.assertEqual((min(count, 11), last), (len(lines), lines[-1][:len(last)]))

    def hanging(self, pane) -> tuple:
        """(the one source of `pane`'s Online, its host): the site takes a request and says nothing."""
        host = test_support.HangingHost(self, REQUEST)
        source = _Asking("Brick Works", host.url)
        pane.matx_online_model._sources = [source]
        return source, host

    def test_on14_closing_a_pane_while_online_loads_waits_for_nothing_and_ends_no_thread_by_force(self):
        closing, forced = test_support.another_pane(self), []
        _source, host = self.hanging(closing)
        online_model = closing.matx_online_model
        for kind in (matx_library._CatalogueWorker, matx_library._PreviewWorker):
            self.enterContext(mock.patch.object(kind, "terminate", lambda _worker: forced.append(1), create=True))
        with test_support.captured_log() as log:
            closing.enter_online()
            online_model._start_fetches([("a", host.url, os.path.join(self.pane.prefs.path, "a.png"))])
            self.assertTrue(test_support.pump_until(lambda: host.reached == 2), "premise: both requests wait")
            going = list(online_model._workers)

            def close() -> None:
                closing.deleteLater()
                QtCore.QCoreApplication.sendPostedEvents(None, QtCore.QEvent.Type.DeferredDelete)
            self.assertLess(took(close), 1.0, "Houdini stood still while the pane closed")
            self.assertTrue(test_support.pump_until(lambda: all(each.isFinished() for each in going), 2.0),
                            "a request of the closed pane went on")
            test_support.pump_until(lambda: False, 0.05)    # what they still send
        self.assertEqual(([], []), (forced, log.messages("refuse")))

    def test_on15_the_stop_button_stops_the_loading_of_online_and_refresh_loads_it_again(self):
        pane, bar = self.pane, []
        source, host = self.hanging(pane)
        model = pane.matx_online_model
        model._save_cache([matx_sources.MatxRecord(source=source.name, uid="m", title="Saved")])
        pane.work_shown.connect(lambda kind, _done, _total: bar.append(kind))
        titles = lambda: [model.index(row, 0).data() for row in range(model.rowCount())]    # noqa: E731
        with test_support.captured_log() as log:
            for load in (pane.enter_online, lambda: pane.online_context.menu_refresh([], None)):
                reached = host.reached
                load()
                self.assertTrue(test_support.pump_until(lambda: host.reached > reached), "premise: it asks")
                self.assertTrue(bar[-1] is not None and bar[-1].stop is not None, "no stop button: %s" % (bar[-1:],))
                pane.show_context(pane.online_context)    # its tab clicked again: the bar stays
                self.assertTrue(bar[-1] is not None and bar[-1].stop is not None, "the stop button went")
                pane.cancel_work()
                self.assertIsNone(bar[-1], "the bar shows a load that was stopped")
                self.assertTrue(test_support.pump_until(lambda: not model._workers, 2.0), "the request went on")
                self.assertEqual((["Saved"], ["Saved"], []), (
                    titles(), [record.title for record in model._load_cache()], log.messages("refuse")))
            source.url = None    # the site answers again
            pane.online_context.menu_refresh([], None)
            test_support.pump_until(lambda: titles() == ["From Brick Works"])
            self.assertEqual((["From Brick Works"], None), (titles(), bar[-1]))

    def test_on27_generate_builds_one_material_in_one_undo_step_and_adds_nothing(self):
        library = test_support.library_state(self.pane.prefs.dir)
        builders = {node.path() for node in hou.node("/").allSubChildren() if node.comment()}
        undos = hou.undos.undoLabels()
        self.pane.loading.generate_random_material()
        made = [node for node in hou.node("/").allSubChildren()
                if node.comment() and node.path() not in builders]
        for node in made:
            self.addCleanup(test_support.drop_node, node)
        self.assertEqual(1, len(made), [node.path() for node in made])
        self.assertTrue(made[0].comment().startswith("Generated from "), made[0].comment())
        self.assertEqual(("Amaze Generate Material",), hou.undos.undoLabels()[:len(
            hou.undos.undoLabels()) - len(undos)])
        self.assertEqual(library, test_support.library_state(self.pane.prefs.dir))
        with self.subTest("only in a material network the editor shows"):
            self.assertEqual(*where_made(self, self.pane.loading.generate_random_material))


def where_made(test, command) -> tuple:
    """`command` with the editor on each kind of network: (expected, seen) places and messages."""
    with hou.undos.disabler():
        network = hou.node("/obj").createNode("matnet", "on_network")
        geometry = hou.node("/obj").createNode("geo", "on_geometry")
    for made in (network, geometry):
        test.addCleanup(test_support.drop_node, made)
    seen = {}
    for shown in (network, geometry, hou.node("/obj"), hou.node("/out"), None):    # None: no editor at all
        editors = [types.SimpleNamespace(pwd=lambda shown=shown: shown)] if shown is not None else []
        before, test.said[:] = {node.path() for node in hou.node("/").allSubChildren()}, []
        with mock.patch.object(nodes.NodeHandler, "network_editors", lambda editors=editors: editors):
            command()
            test_support.finish_imports()
        made = {node.path() for node in hou.node("/").allSubChildren()} - before
        tops = [path for path in made if path.rsplit("/", 1)[0] not in made]
        for path in tops:
            test.addCleanup(test_support.drop_node, hou.node(path))
        seen[shown.path() if shown is not None else "no editor"] = (
            sorted({path.rsplit("/", 1)[0] for path in tops}), [text for text, _details in test.said])
    refusal = ([], [messages.NO_MATERIAL_DESTINATION_NETWORK])
    return ({network.path(): ([network.path()], []), geometry.path(): refusal, "/obj": refusal,
             "/out": refusal, "no editor": refusal}, seen)

if __name__ == "__main__":
    unittest.main()
