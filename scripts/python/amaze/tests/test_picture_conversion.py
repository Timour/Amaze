"""File picture conversion: one test per requirement in docs/requirements/picture-conversion.md."""

import os
import shutil
import struct
import subprocess
import tempfile
import threading
import time
import unittest
import zlib
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6 import QtWidgets

_app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])

try:
    import OpenImageIO as oiio
except ImportError:    # Houdini's OpenImageIO loads only in Houdini's own process
    oiio = None

from amaze.conversion.pictures import file_to_tile  # noqa: E402
from amaze.core import file_library, houdini_tools, image_preview, thumbnails  # noqa: E402
from amaze.core import workers  # noqa: E402
from amaze.helpers import hostos  # noqa: E402
from amaze.tests import test_support  # noqa: E402

SLEEPER = [test_support.plain_python(), "-c", "import time; time.sleep(30)"]
REFUSER = [test_support.plain_python(), "-c", "raise SystemExit(3)"]


def picture(path: str, width: int = 64, height: int = 64, frame: tuple = (), **attributes) -> str:
    """A checker picture's path; `frame`: where its pixels start in a window, and that window's size."""
    spec = oiio.ImageSpec(width, height, 3, oiio.UINT8)
    if frame:
        spec.x, spec.y, spec.full_width, spec.full_height = frame
    for key, value in attributes.items():
        spec.attribute(key, value)
    pattern = oiio.ImageBuf(spec)
    assert oiio.ImageBufAlgo.checker(pattern, 8, 8, 1, (0.1, 0.2, 0.4), (0.9, 0.7, 0.1))
    assert pattern.write(path), oiio.geterror()
    return path


def huge_png(path: str, side: int = 20000) -> str:
    """A PNG whose header says `side` square and holds no pixels: 1.2 GB once decoded."""
    def chunk(kind: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))
    with open(path, "wb") as handle:
        handle.write(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", side, side, 8, 2, 0, 0, 0))
                     + chunk(b"IDAT", b"\x78\x9c") + chunk(b"IEND", b""))
    return path


def snapshot(folder: str) -> dict:
    """Each file in `folder`: when it last changed, and its bytes."""
    found = {}
    for name in sorted(os.listdir(folder)):
        with open(os.path.join(folder, name), "rb") as handle:
            found[name] = (os.stat(os.path.join(folder, name)).st_mtime_ns, handle.read())
    return found


def iconvert(command, started=None):
    """`command` started where iconvert would be, given its arguments; `started` keeps each start."""
    real = houdini_tools._spawn

    def spawn(program, args, *rest):
        if not os.path.basename(program).startswith("iconvert"):
            return real(program, args, *rest)
        child = real(command[0], command[1:] + list(args), *rest)
        if started is not None:
            started.append((program, list(args), child))
        return child
    return mock.patch.object(houdini_tools, "_spawn", spawn)


def writing(made: str, width: int = 64, height: int = 64) -> list:
    """An iconvert that writes a picture of that size, kept at `made`, as the PNG it is asked for."""
    return [test_support.plain_python(), "-c", "import shutil, sys; shutil.copy(sys.argv[1], sys.argv[3])",
            picture(made, width, height)]


class Undying:
    """iconvert stuck in a read of the file: a kill does nothing, every wait times out."""

    args = ["stuck converter"]

    def kill(self):
        pass

    def wait(self, timeout=None):
        time.sleep(timeout or 0)
        raise subprocess.TimeoutExpired(self.args, timeout)

    def poll(self):
        return None


@unittest.skipUnless(oiio, "OpenImageIO is Houdini's")
class ConversionTest(unittest.TestCase):
    """The user's files in a folder of their own, and conversion's temp folder apart."""

    def setUp(self):
        self.dir = test_support.scratch_dir("amaze_conversion_")
        self.addCleanup(shutil.rmtree, self.dir, True)
        self.temp, self.user = os.path.join(self.dir, "temp"), os.path.join(self.dir, "user")
        os.makedirs(self.temp)
        os.makedirs(self.user)
        self.hfs, self.made = os.path.join(self.dir, "hfs"), os.path.join(self.dir, "made.png")
        self.iconvert = test_support.put(self.hfs, "bin/iconvert", b"")    # found, never started
        patcher = mock.patch.object(houdini_tools, "_ABANDONED", [])
        patcher.start()
        self.addCleanup(patcher.stop)

    def user_file(self, name: str, data: bytes = b"no picture OpenImageIO reads") -> str:
        with open(os.path.join(self.user, name), "wb") as handle:
            handle.write(data)
        return os.path.join(self.user, name)

    def test_cv01_converting_only_reads_the_users_file(self):
        works = picture(os.path.join(self.user, "works.png"))
        converted, fails, cancelled = (self.user_file(name) for name in ("a.rat", "b.rat", "c.rat"))
        before, stop = snapshot(self.user), time.monotonic() + 0.3
        for path, command, answer in ((works, writing(self.made), True), (converted, writing(self.made), True),
                                      (fails, REFUSER, False), (cancelled, SLEEPER, False)):
            with self.subTest(os.path.basename(path)), iconvert(command), mock.patch.object(
                    tempfile, "tempdir", self.temp):
                image, _unfinished = file_to_tile.convert_image(
                    path, 64, render=True, hfs=self.hfs,
                    cancelled=lambda: path == cancelled and time.monotonic() > stop)
                self.assertEqual(answer, image is not None)
        self.assertEqual(before, snapshot(self.user), "a file beside the user's was changed")
        self.assertEqual([], os.listdir(self.temp), "a temporary file was left")

    def test_cv10_converting_never_crashes_or_holds_up_houdini(self):
        noise = test_support.noise_png(os.path.join(self.user, "noise.png"))
        share = test_support.stopped_share(lambda: file_to_tile.convert_image(noise, 64))
        self.assertLess(share, 0.5, "the UI thread could not run for %d%% of a read" % (100 * share))
        with test_support.pixel_reads() as reads:
            self.assertEqual((None, False), file_to_tile.convert_image(
                huge_png(os.path.join(self.user, "huge.png")), 64))
        self.assertEqual([], reads, "a picture over 1 GB decoded was read")

        self.assertEqual(30000, file_to_tile.ICONVERT_TIMEOUT_MS, "iconvert's limit is not 30 seconds")
        source, real_run = self.user_file("slow.rat"), houdini_tools.run
        for cancel, why in ((False, houdini_tools.TIMED_OUT), (True, houdini_tools.CANCELLED)):
            children, answers = [], []
            with self.subTest(why), iconvert(SLEEPER, children), mock.patch.object(
                    file_to_tile, "ICONVERT_TIMEOUT_MS", 300), mock.patch.object(
                    houdini_tools, "run", lambda *a: answers.append(real_run(*a)) or answers[-1]):
                started = time.monotonic()
                file_to_tile.convert_image(source, 64, cancelled=lambda: cancel and children, hfs=self.hfs,
                                           render=True)
            self.assertEqual([(False, why)], answers)
            self.assertLess(time.monotonic() - started, 5.0, "iconvert was not stopped")
            program, (read, written), child = children[0]
            self.assertIsNotNone(child.poll(), "iconvert outlived its stop")
            self.assertEqual((self.iconvert, source, ".png"), (program, read, os.path.splitext(written)[1]),
                             "iconvert was not this Houdini's, or not given the file and then a PNG to write")

        spawned = threading.Event()
        with mock.patch.object(houdini_tools, "_spawn", lambda *a: spawned.set() or Undying()), \
                mock.patch.object(file_to_tile, "ICONVERT_TIMEOUT_MS", 300):
            engine = thumbnails.ThumbnailEngine()
            engine._convert_queue.append(("key", source, 64, "", True, 0))
            loader = thumbnails._ConvertLoader(engine._convert_queue, engine._queue_lock, self.hfs)
            engine._threads.append(loader)
            loader.start()
            self.assertTrue(spawned.wait(10), "premise: the worker never started iconvert")
            started = time.monotonic()
            engine.shutdown()
            waited = time.monotonic() - started
        self.assertLess(waited, 1.5, "Houdini waited %.1f s on a stuck iconvert" % waited)
        self.assertTrue(loader.isFinished() and loader not in workers._unstoppable,
                        "the worker was not free when Houdini stopped waiting")

    def test_cv20_a_picture_is_no_larger_than_asked_in_its_own_shape_and_upright(self):
        sizes = {}
        for name, width, height, flags in (("wide.png", 400, 100, {}), ("tall.png", 100, 400, {}),
                                           ("strip.png", 2000, 2, {}), ("small.png", 40, 20, {}),
                                           ("turned.jpg", 400, 200, {"Orientation": 6})):
            image, _unfinished = file_to_tile.convert_image(
                picture(os.path.join(self.user, name), width, height, **flags), 128)
            sizes[name] = image.width(), image.height()
        with iconvert(writing(self.made, 900, 300)):
            image, _unfinished = file_to_tile.convert_image(self.user_file("wide.rat"), 128, hfs=self.hfs,
                                                            render=True)
            sizes["wide.rat"] = image.width(), image.height()
        self.assertEqual({"wide.png": (128, 32), "tall.png": (32, 128), "strip.png": (128, 1),
                          "small.png": (40, 20), "turned.jpg": (64, 128), "wide.rat": (128, 43)}, sizes)
        cropped = picture(os.path.join(self.user, "cropped.exr"), 800, 400, frame=(100, 50, 1920, 1080))
        image, _unfinished = file_to_tile.convert_image(cropped, 128)
        self.assertEqual((128, 64), (image.width(), image.height()))
        self.assertTrue(all(image.pixelColor(*corner).red() for corner in ((0, 0), (127, 63))),
                        "the pixels of a cropped render do not fill its picture")

    def test_cv22_a_conversion_that_did_not_finish_is_no_verdict(self):
        engine, source = thumbnails.ThumbnailEngine(), self.user_file("tex.rat")
        absent = [os.path.join(self.dir, "no-such-converter")]
        for key, command, cancel in (("timed out", SLEEPER, False), ("cancelled", SLEEPER, True),
                                     ("did not start", absent, False), ("refused", REFUSER, False)):
            with self.subTest(key), iconvert(command), mock.patch.object(
                    file_to_tile, "ICONVERT_TIMEOUT_MS", 300):
                engine._convert_queue.append((key, source, 64, "", True, 0))
                loader = thumbnails._ConvertLoader(engine._convert_queue, engine._queue_lock, self.hfs)
                loader.unfinished.connect(engine._on_unfinished)
                engine._states[key] = "pending"
                with mock.patch.object(loader, "_cancelled", lambda: cancel):
                    loader.run()
                self.assertEqual(key != "refused", engine.unfinished(key))
        with mock.patch.object(file_to_tile.hostos, "bundled_binary", lambda hfs, name: None):
            self.assertEqual((None, True), file_to_tile.convert_image(source, 64, render=True),
                             "a Houdini without iconvert marked the file unreadable")

    def test_cv23_only_render_image_runs_iconvert_on_a_format_openimageio_cannot_read(self):
        self.assertEqual((True, False, False), tuple(image_preview.can_read("plate" + ending)
                                                     for ending in (".exr", ".rat", ".pic")))
        rat, png, ran = self.user_file("plate.rat"), picture(os.path.join(self.user, "plate.png")), []
        rat_key, png_key = hostos.comparable_path(rat), hostos.comparable_path(png)    # the model lists `/` on Windows too
        made = iconvert(writing(self.made), ran)
        with made:
            self.assertEqual((None, False), file_to_tile.convert_image(rat, 64))
            self.assertIsNotNone(file_to_tile.convert_image(png, 64, render=True)[0])
        self.assertEqual([], ran,"iconvert ran without Render Image, or on a file OpenImageIO reads")

        grid, asked = file_library.FileFiles(test_support.fixture_prefs(self)), []
        real = thumbnails.engine.request_convert
        with mock.patch.object(thumbnails.engine, "request_convert",
                               lambda *a, **named: asked.append(hostos.comparable_path(a[1])) or real(*a, **named)):
            grid.set_folder(self.user)
            row = test_support.file_row(test_support.listed(grid), rat)
            self.assertTrue(test_support.pump_until(
                lambda: grid.picture_for_view(test_support.file_row(grid, png))["url"]))
            self.assertEqual(("face_rat", [png_key]), (grid.picture_for_view(row)["art"], asked))
            with made:
                grid.rerender_thumbnails([row])
                self.assertTrue(test_support.pump_until(lambda: grid.picture_for_view(row)["url"]),
                                "Render Image made no picture")
            self.assertEqual([rat_key], [hostos.comparable_path(read) for _tool, (read, _png), _child in ran])
            grid.refresh_current_folder()
            self.assertTrue(test_support.pump_until(lambda: not grid.reading()))
            self.assertTrue(grid.picture_for_view(test_support.file_row(grid, rat))["url"],
                            "the picture Render Image made was not kept")
            self.user_file("plate.rat", b"a file that changed since")
            grid.refresh_current_folder()
            self.assertTrue(test_support.pump_until(lambda: not grid.reading()))
            self.assertEqual("face_rat", grid.picture_for_view(test_support.file_row(grid, rat))["art"])
        self.assertEqual([png_key, rat_key], asked, "a conversion was asked for without Render Image")

    def test_cv24_pictures_asked_for_while_others_convert_use_every_slot(self):
        engine, lock, busy, most = thumbnails.ThumbnailEngine(), threading.Lock(), set(), [0]
        gates = {name: threading.Event() for name in ("first0", "first", "later")}
        self.addCleanup(engine.shutdown)
        self.addCleanup(lambda: [gate.set() for gate in gates.values()])    # runs before the shutdown

        def convert(path, size, cancelled=None, hfs=None, render=False):
            with lock:
                busy.add(path)
                most.append(sum(1 for name in busy if name.startswith("later")))
            gates.get(path, gates[path.rstrip("0123456789")]).wait(20)
            with lock:
                busy.discard(path)
            return None, False

        def later_pending() -> int:
            return sum(1 for number in range(8) if engine.is_pending("later%d" % number))

        engine.configure_convert("", 4)
        with mock.patch.object(file_to_tile, "convert_image", convert):
            for number in range(4):    # one folder's pictures fill the four slots
                engine.request_convert("first%d" % number, "first%d" % number, 64, "")
            self.assertTrue(test_support.pump_until(lambda: len(busy) == 4), "premise: four convert at once")
            for number in range(8):    # a second folder is asked for while they convert
                engine.request_convert("later%d" % number, "later%d" % number, 64, "")
            gates["first0"].set()
            self.assertTrue(test_support.pump_until(lambda: most[-1] == 1), "premise: the freed slot is used")
            gates["first"].set()
            test_support.pump_until(lambda: max(most) == 4, 3.0)
            at_once = max(most)
            gates["later"].set()
            test_support.pump_until(lambda: not later_pending())
        self.assertEqual((4, 0), (at_once, later_pending()),
                         "pictures asked for while others converted did not use every slot as it freed")


if __name__ == "__main__":
    unittest.main()
