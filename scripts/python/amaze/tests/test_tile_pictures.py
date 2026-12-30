"""Tile pictures and captures: one test per requirement in docs/requirements/tile-pictures.md."""

import errno
import json
import os
import shutil
import sys
import threading
import time
import types
import unittest
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6 import QtCore, QtGui, QtWidgets

_app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])

try:
    import hou
    HOUDINI = True
except ImportError:    # without Houdini: the engine modules import it; no test here runs it
    hou = sys.modules["hou"] = types.ModuleType("hou")
    HOUDINI = False

import amaze  # noqa: E402
from amaze import messages  # noqa: E402
from amaze.conversion.pictures import file_to_tile, render_to_tile  # noqa: E402
from amaze.core import debug, guard, library_files, scene_captures, thumbnails, tile_icons  # noqa: E402
from amaze.core import library_policy, texture_library, workers  # noqa: E402
from amaze.helpers import hostos  # noqa: E402
from amaze.render import husk_job  # noqa: E402
from amaze.tests import faults, test_support  # noqa: E402

needs_houdini = unittest.skipUnless(HOUDINI, "renders and scenes need Houdini")
ANNA = "u-anna"
OLD = b"the picture the tile showed before"


def png(*colours: str, size: int = 8) -> bytes:
    """A PNG's bytes: the first colour, with one pixel of each other."""
    image = QtGui.QImage(size, size, QtGui.QImage.Format.Format_RGB32)
    image.fill(QtGui.QColor(colours[0]))
    for n, colour in enumerate(colours[1:]):
        image.setPixelColor(n, n, QtGui.QColor(colour))
    data = QtCore.QBuffer()
    data.open(QtCore.QIODevice.OpenModeFlag.WriteOnly)
    image.save(data, "PNG")
    return bytes(data.data())


NEW, FLAT = png("#204060", "#f0c020"), png("#000000")


def write(data: bytes):
    """A renderer that writes `data` whole to its output, and says so."""
    def made(path, *_args, **_kwargs):
        with open(path, "wb") as handle:
            handle.write(data)
        return True
    return made


def torn(path, *_args, **_kwargs):
    """A renderer cut off halfway through its output, as when Houdini crashes."""
    with open(path, "wb") as handle:
        handle.write(NEW[: len(NEW) // 2])
    raise faults.Cut()


def full(path, *_args, **_kwargs):
    raise OSError(errno.ENOSPC, "No space left on device", path)


class Viewer:
    """A Scene View: its size, and the renderer drawing its stage; `renderer` None: it is not read."""

    def __init__(self, size=(600, 300), renderer="Houdini VK", stage=True):
        self.size, self.renderer, self.stage = size, renderer, stage

    def curViewport(self):
        return types.SimpleNamespace(resolutionInPixels=lambda: self.size, name=lambda: "persp1",
                                     camera=lambda: None)

    def isViewingSceneGraph(self):
        return self.stage

    def currentHydraRenderer(self):
        if self.renderer is None or not self.stage:
            raise hou.OperationFailed("Specified view is not a scene graph view.")
        return self.renderer


def capturing(made):
    """Houdini's viewport capture, which writes through `made(path)`; its calls are recorded."""
    calls = []

    def save(sceneviewer=None, output="", croptocamera=True, res=(0, 0)):
        calls.append(res)
        made(output)
    utils = types.ModuleType("husd.assetutils")
    utils.saveThumbnailFromViewer = save
    package = types.ModuleType("husd")
    package.assetutils = utils
    return mock.patch.dict(sys.modules, {"husd": package, "husd.assetutils": utils}), calls


def batch() -> dict:
    """What a job's batch holds, for a stand-in husk that reads none of it."""
    return {"renderer": "Karma", "prims": [], "ball": "", "ocio": None, "user": ANNA}


def on(disk):
    """Every guard made meanwhile writes through `disk`."""
    real = guard.Disk
    return mock.patch.object(guard, "Disk", lambda: disk or real())


class _Library(unittest.TestCase):
    """A library whose material A1 has a picture, and Anna as its user."""

    def setUp(self):
        self.dir = test_support.scratch_dir("amaze_pictures_")
        self.addCleanup(shutil.rmtree, self.dir, True)
        test_support.put(self.dir, guard.MASTER, {"users": {ANNA: {"name": "Anna"}}, "policy": {
            "library": {"version": library_policy.LIBRARY_VERSION}}})
        test_support.put(self.dir, "materials/Brick__A1/A1.mat", b"nodes of A1")
        self.picture = test_support.put(self.dir, "materials/Brick__A1/A1.png", OLD)
        self.prefs = types.SimpleNamespace(dir=self.dir, library_user=ANNA)

    def shown(self, path: str = "") -> bytes:
        with open(path or self.picture, "rb") as handle:
            return handle.read()

    def scratch_left(self) -> list:
        return [name for _here, _dirs, names in os.walk(self.dir) for name in names
                if library_files.is_scratch(name)]

    def husk(self, job_dir: str, frames, script: str):
        """A job whose stand-in husk runs `script`; the EXR to PNG converter writes NEW."""
        job = husk_job.HuskJob(batch(), job_dir, frames)
        for patcher in (mock.patch.object(job, "command", lambda: [
                test_support.plain_python(), "-c", script]),
                mock.patch.object(render_to_tile, "exr_to_png", lambda exr, out, *a: write(NEW)(out))):
            patcher.start()
            self.addCleanup(patcher.stop)
        self.addCleanup(lambda: job._proc and job._proc.poll() is None and job._proc.kill())
        return job


class PicturesTest(_Library):

    def rendered(self, made):
        """The render route: husk finished frame 1, whose EXR is turned into the picture."""
        job_dir = test_support.scratch_dir("amaze_job_")
        self.addCleanup(shutil.rmtree, job_dir, True)
        job = husk_job.HuskJob(batch(), job_dir, [("A1", self.picture)])
        test_support.put(job_dir, "f1.exr", b"exr")
        with mock.patch.object(render_to_tile, "exr_to_png", lambda exr, out, *a: made(out)):
            husk_job.Jobs()._frame_done(job, 1)

    def captured(self, made):
        patcher, _calls = capturing(made)
        with patcher:
            scene_captures.capture_viewport(self.picture, Viewer(), ANNA)

    def imported(self, made):
        """An online import's own picture, saved as the asset's."""
        from amaze.render import nodes
        image = QtGui.QImage.fromData(NEW)
        with mock.patch.object(QtGui.QImage, "save", lambda _image, path, *a: made(path) or True):
            nodes.NodeHandler(self.prefs)._put_picture(image, lambda: self.picture)

    @needs_houdini
    def test_tp01_every_new_picture_is_put_in_place_whole(self):
        faulted = (("cut mid-write", torn, None), ("full disk", full, None),
                   ("cut at the swap", write(NEW), lambda: faults.FaultDisk(cut_at=1)),
                   ("held by a program", write(NEW), lambda: faults.FaultDisk(busy="A1.png")),
                   ("no fault", write(NEW), None))
        for route in (self.rendered, self.captured, self.imported):
            for fault, made, disk in faulted:
                with self.subTest(route=route.__name__, fault=fault):
                    test_support.put(self.dir, "materials/Brick__A1/A1.png", OLD)
                    with on(disk and disk()):
                        try:
                            route(made)
                        except (faults.Cut, scene_captures.CaptureRefused):
                            pass
                    guard.Guard(self.dir)    # opened again, as after a crash
                    self.assertEqual(NEW if fault == "no fault" else OLD, self.shown())
                    self.assertEqual([], self.scratch_left())

    @needs_houdini
    def test_tp02_a_stopped_render_or_a_refused_capture_leaves_the_old_picture(self):
        second = test_support.put(self.dir, "materials/Stone__A2/A2.png", OLD)
        frames = [("A1", self.picture), ("A2", second)]
        script = ("import os, sys, time\nopen(os.path.join(%r, 'f1.exr'), 'wb').write(b'x')\n"
                  "print('%s 1', flush=True)\n"
                  "open(os.path.join(%r, 'f2.exr'), 'wb').write(b'ha')\n%s\n")
        for how, ending in (("cancelled", "time.sleep(60)"), ("stalled", "time.sleep(60)"),
                            ("failed", "sys.exit(1)"), ("quit", "time.sleep(60)")):
            with self.subTest(how), mock.patch.object(husk_job, "KILL_AFTER", 1.0), \
                    mock.patch.object(husk_job, "STALL_SECONDS", 2 if how == "stalled" else 600):
                for path in (self.picture, second):
                    test_support.put(os.path.dirname(path), os.path.basename(path), OLD)
                job_dir = test_support.scratch_dir("amaze_job_")
                job, jobs = self.husk(job_dir, frames, script % (
                    job_dir, husk_job.DONE, job_dir, ending)), husk_job.Jobs()
                if how == "quit":
                    jobs.submit(job)
                    test_support.pump_until(lambda: self.shown() == NEW)
                    jobs.stop_now()
                else:
                    if how == "cancelled":
                        threading.Timer(2.0, job.cancel).start()
                    jobs.submit(job, blocking=True)
                self.assertEqual((NEW, OLD), (self.shown(), self.shown(second)))
                self.assertFalse(os.path.exists(job_dir), "the job folder was left")
        for why, viewer, made, user in (
                ("rendering", Viewer(renderer="Karma XPU"), write(NEW), ANNA),
                ("flat", Viewer(), write(FLAT), ANNA), ("no user", Viewer(), write(NEW), "")):
            patcher, _calls = capturing(made)
            with self.subTest(why), patcher, mock.patch.object(
                    scene_captures, "scene_viewer", lambda: viewer):
                with self.assertRaises(scene_captures.CaptureRefused):
                    scene_captures.capture_tile(self.picture, "A1", user)
                self.assertEqual(NEW, self.shown(), "a refused capture changed the picture")

    @needs_houdini    # its capture part goes through the pane, which loads only in Houdini
    def test_tp10_a_picture_goes_only_to_the_asset_it_was_made_for(self):
        target = tile_icons.thumbnail_path(self.prefs, "A1", library_files.MATERIALS)
        self.assertEqual(self.picture, target)
        renamed = os.path.join(self.dir, "materials", "Granite__A1")
        os.rename(os.path.dirname(self.picture), renamed)    # during its render
        self.assertTrue(guard.put_rendered(target, write(NEW), ANNA))
        self.assertEqual(NEW, self.shown(os.path.join(renamed, "A1.png")))
        shutil.rmtree(renamed)    # deleted during its render
        self.assertFalse(guard.put_rendered(target, write(NEW), ANNA))
        self.assertEqual([], os.listdir(os.path.join(self.dir, "materials")),
                         "a deleted asset got a picture, or a folder")
        self.captures_go_only_to_a_tile_that_is_there()
        outside =test_support.scratch_dir("amaze_outside_")
        self.addCleanup(shutil.rmtree, outside, True)
        try:
            os.symlink(outside, os.path.join(self.dir, "materials", "Away__A3"))
            unsafe = ("../../outside", "..", "a/b", "A3")
        except (OSError, NotImplementedError):    # Windows without the right to make a link
            unsafe = ("../../outside", "..", "a/b")
        for asset_id in unsafe:
            with self.subTest(asset_id), self.assertRaises(hostos.PathOutsideBase):
                tile_icons.thumbnail_path(self.prefs, asset_id, library_files.MATERIALS)

    def captures_go_only_to_a_tile_that_is_there(self) -> None:
        """Capture Image on a tile with no folder: a deleted material or node, a new snippet or color."""
        from amaze.pane import tile_capture
        icons = []
        pane = types.SimpleNamespace(assets=types.SimpleNamespace(
            apply_icon_spec=lambda *_args: icons.append(1)))
        index = types.SimpleNamespace(isValid=lambda: True, row=lambda: 0)
        for section, made, kept in (
                (library_files.MATERIALS, write(NEW), False), (library_files.NODES, write(NEW), False),
                (library_files.CODE, write(FLAT), False), (library_files.CODE, write(NEW), True),
                (library_files.COLORS, write(NEW), True)):
            base = os.path.join(self.dir, library_files.SECTION_FOLDERS[section])
            os.makedirs(base, exist_ok=True)
            model = types.SimpleNamespace(
                DB_FILENAME=section, preferences=self.prefs, tile_key=lambda row: "Z1",
                capture_path=lambda row, section=section: tile_icons.thumbnail_path(
                    self.prefs, "Z1", section, "Tile"))
            context = types.SimpleNamespace(key="", tile_models=lambda model=model: (model, None))
            patcher, _calls = capturing(made)
            del icons[:]
            with self.subTest(section, kept=kept), patcher, mock.patch.object(
                    scene_captures, "scene_viewer", lambda: Viewer()), \
                    mock.patch.object(tile_capture.rc_calls, "warn"):
                tile_capture.TileCapture(pane).onto_tile(context, index)
                self.assertEqual((["Tile__Z1"], [1]) if kept else ([], []), (os.listdir(base), icons))
                if kept:
                    self.assertEqual(NEW, self.shown(os.path.join(base, "Tile__Z1", "Z1.png")))

    @needs_houdini
    def test_tp47_a_node_setups_picture_is_made_from_what_an_import_of_it_makes(self):
        from amaze.actions import nodes as node_actions
        from amaze.core import cop_library
        from amaze.render import nodes, thumbs
        test_support.reset_database_singletons()
        self.addCleanup(test_support.reset_database_singletons)
        prefs = test_support.fixture_prefs(self)
        prefs.render_on_import, prefs.rendersize = 0, 16
        model, thumber = cop_library.CopLibrary(preferences=prefs), thumbs.ThumbNailRenderer(prefs)
        asset = os.path.join(self.dir, "tool.hda")
        with hou.undos.disabler():
            sops = hou.node("/obj").createNode("geo", "tp47_sops")
            tool = sops.createNode("subnet").createDigitalAsset("tp47_tool", asset, "Tool")
            tool.createNode("box").setDisplayFlag(True)
            kind = tool.type().definition()
            kind.updateFromNode(tool)
            controls = kind.parmTemplateGroup()
            controls.append(hou.FloatParmTemplate("amount", "Amount", 1))
            kind.setParmTemplateGroup(controls)
            tool.parm("amount").set(3)
            cops = hou.node("/obj").createNode("copnet", "tp47_cops")
            cops.createNode("subnet").createDigitalAsset("tp47_cop", asset, "Cop").setDisplayFlag(True)
        for node in (sops, cops):
            self.addCleanup(test_support.drop_node, node)
            with mock.patch.object(nodes, "hda_fallbacks_needed", return_value=False):
                node_actions.add_asset(model, node, "", "")
        setup, plate = (node.userData("assetlib_id") for node in (sops, cops))
        for node in (sops, cops):
            test_support.drop_node(node)
        controls.remove("amount")
        kind.setParmTemplateGroup(controls)    # the asset has lost a control the setup had set
        self.assertTrue(thumber.render_network_thumbnail("SOP", setup), "the SOP setup has no picture")
        hou.hda.uninstallFile(asset)
        with self.assertRaisesRegex(hou.OperationFailed, "tp47_cop"):
            thumber.render_network_thumbnail("COP", plate, "tp47_cop1")

    @needs_houdini
    def test_tp11_a_render_leaves_the_users_scene_as_it_found_it(self):
        from pxr import Usd, UsdGeom
        from amaze import preview
        from amaze.actions import nodes as node_actions
        from amaze.core import cop_library, library, renderers
        from amaze.helpers import wording
        from amaze.render import nodes, thumbs
        test_support.reset_database_singletons()
        self.addCleanup(test_support.reset_database_singletons)
        prefs = test_support.fixture_prefs(self)
        prefs.render_on_import, prefs.rendersize = 0, 16
        ocio = {"display": "sRGB - Display", "view": "ACES 1.0 - SDR Video"}
        submitted = []
        for patcher in (
                mock.patch.object(preview.thumbnail_scene, "ocio_from_viewer", lambda: ocio),
                mock.patch.object(preview, "ocio_from_viewer", lambda: ocio),
                mock.patch.object(husk_job.jobs, "submit", lambda job, **k: submitted.append(job))):
            patcher.start()
            self.addCleanup(patcher.stop)
        self.addCleanup(lambda: [job.discard() for job in submitted])
        material = next(m for m in library.MaterialLibrary(preferences=prefs).assets
                        if renderers.is_karma(m.renderer))
        nodes_model = cop_library.CopLibrary(preferences=prefs)
        with hou.undos.disabler():
            box = hou.node("/obj").createNode("geo", "user_box")
            box.createNode("box").setDisplayFlag(True)
            cops = hou.node("/obj").createNode("copnet", "user_cops")
            cops.createNode("constant").setDisplayFlag(True)
        saved = {}
        for kind, node in (("SOP", box), ("COP", cops)):
            held = test_support.asset_ids(nodes_model)
            node_actions.add_asset(nodes_model, node, "", "", name=node.name())
            saved[kind], = test_support.arrived(nodes_model, held)
        crate = Usd.Stage.CreateNew(os.path.join(prefs.path, "crate.usda"))    # a USD file of the File section
        UsdGeom.Cube.Define(crate, "/crate")
        crate.Save()
        with hou.undos.disabler():
            own = hou.node("/mat").createNode("subnet", wording.sanitize_usd_path(material.name))
            own.createNode("null", "keep_me")
            hou.node("/stage").createNode("materiallibrary", "user_materials")
        for node in (own, box, cops, hou.node("/stage/user_materials")):
            self.addCleanup(test_support.drop_node, node)
        box.setSelected(True, clear_all_selected=True)
        scene = {node.path(): node.sessionId() for node in hou.node("/").allSubChildren()}
        hou.undos.clear()
        thumber = thumbs.ThumbNailRenderer(prefs)

        def into_mat():    # as a classic Redshift or Octane container: imported into /mat, then removed
            with mock.patch.object(nodes.NodeHandler, "import_targets", lambda *a, **k: {"mat"}):
                return thumbs.ThumbNailRenderer.render_assets(prefs, [material])

        def frame_done() -> bool:    # husk ended a frame: its EXR becomes the picture, in a COP network
            job = submitted[0]
            picture, old = job.frames[0][1], self.shown(job.frames[0][1])
            shutil.copy(os.path.join(test_support.FILES_FIXTURE_DIR, "ramp.exr"), job.exr(1))
            husk_job.Jobs()._frame_done(job, 1)
            return self.shown(picture) != old
        for what, render in (
                ("material", lambda: thumbs.ThumbNailRenderer.render_assets(prefs, [material])),
                ("material by /mat", into_mat),
                ("SOP", lambda: thumber.render_network_thumbnail("SOP", str(saved["SOP"].mat_id))),
                ("COP", lambda: thumber.render_network_thumbnail(
                    "COP", str(saved["COP"].mat_id), saved["COP"].cop_net["thumb_node"])),
                ("USD file", lambda: thumber.render_usd_file(
                    prefs, crate.GetRootLayer().realPath, "crate", os.path.join(prefs.path, "crate.png"))),
                ("frame done", frame_done)):
            self.assertIn(render(), ("", True), "premise: the %s did not render" % what)
            self.assertEqual(scene, {node.path(): node.sessionId()
                                     for node in hou.node("/").allSubChildren()}, what)
            self.assertEqual((), hou.undos.undoLabels(), "the %s render is on the undo list" % what)
            self.assertEqual([box], list(hou.selectedNodes()), "the %s render changed the selection" % what)
        self.assertEqual(3, len(submitted), "premise: a material or the USD file did not render")

    def test_tp12_no_render_process_outlives_houdini_or_its_cancel(self):
        deaf = ("import signal, time\nsignal.signal(signal.SIGTERM, signal.SIG_IGN)\n"
                "print('ready', flush=True)\ntime.sleep(60)\n")
        held = ("import subprocess, sys\nprint('ready', flush=True)\n"    # its child keeps the output
                "subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(15)'])\n"
                "print('%s 1', flush=True)\n" % husk_job.DONE)
        with mock.patch.object(husk_job, "KILL_AFTER", 1.0):
            for how in ("cancel", "silent", "quit", "held"):
                job_dir = test_support.scratch_dir("amaze_job_")
                job = husk_job.HuskJob(batch(), job_dir, [("A1", "")])
                started, jobs = time.monotonic(), husk_job.Jobs()
                self.addCleanup(lambda job=job: job._timer and job._timer.stop())
                with self.subTest(how), mock.patch.object(job, "command", lambda how=how: [
                        test_support.plain_python(), "-c", held if how == "held" else deaf]), \
                        mock.patch.object(
                        husk_job, "STALL_SECONDS", 2 if how == "silent" else 600):
                    if how == "quit":
                        jobs.submit(job)
                        waiting = husk_job.HuskJob(
                            batch(), test_support.scratch_dir("amaze_job_"), [])
                        jobs._waiting.append(waiting)
                        jobs.stop_now()
                        self.assertFalse(os.path.exists(waiting.job_dir), "a waiting job was left")
                    else:
                        if how == "cancel":
                            threading.Timer(1.0, job.cancel).start()
                        jobs.submit(job, blocking=True)
                    self.assertIsNotNone(job._proc.poll(), "husk outlived its stop")
                    if how == "held":
                        self.assertEqual({1}, job._done, "husk's last line was not read")
                        self.assertLess(time.monotonic() - started, 1.0, "the job outlived husk")
                    self.assertFalse(os.path.exists(job_dir), "the job folder was left")
                    self.assertLess(time.monotonic() - started, 12.0, "the stop waited too long")

    @needs_houdini
    def test_tp13_a_capture_is_taken_only_when_the_user_asks(self):
        from amaze.actions import files as files_actions
        from amaze.sections import file as file_section
        scene = os.path.join(test_support.scratch_dir("amaze_scene_"), "shot.hip")
        self.addCleanup(shutil.rmtree, os.path.dirname(scene), True)
        hou.hipFile.save(scene)
        self.addCleanup(hou.hipFile.clear, suppress_save_prompt=True)
        patcher, calls = capturing(write(NEW))
        folders = types.SimpleNamespace(set_scene_folder=lambda folder: None)
        watch = files_actions.watch_scene(folders, lambda: None)
        self.addCleanup(files_actions.unwatch_scene, watch)
        section = file_section.FileSection.__new__(file_section.FileSection)
        files = types.SimpleNamespace(hip_path_for=lambda index: scene)
        section.pane = types.SimpleNamespace(files=files)
        asked = []
        with patcher:
            with mock.patch.object(scene_captures, "capture_viewport",
                                   lambda *a, **k: asked.append(a)):
                section.open_hip_scene(None)
                QtWidgets.QApplication.processEvents()
            self.assertEqual([], asked + calls, "opening a scene took a capture")
            for name, viewer, refusal in (
                    ("Karma XPU", Viewer(renderer="Karma XPU"), messages.CAPTURE_VIEWPORT_RENDERING),
                    ("a renderer not read", Viewer(renderer=None), messages.CAPTURE_RENDERER_NOT_READ),
                    ("Houdini VK", Viewer(), None), ("an object view", Viewer(stage=False), None)):
                del calls[:]
                with mock.patch.object(scene_captures, "scene_viewer", lambda: viewer), \
                        mock.patch.object(debug, "event") as logged, self.subTest(name):
                    try:
                        scene_captures.capture_tile(self.picture, "A1", ANNA)
                    except scene_captures.CaptureRefused as refused:
                        self.assertTrue(str(refused).startswith(refusal or "none"), refused)
                    self.assertEqual(refusal is None, bool(calls), "a capture was drawn through " + name)
                    self.assertNotIn("could not read the viewport renderer",
                                     [call.args[1] for call in logged.call_args_list] if refusal is None else ())

    def test_tp14_quitting_while_pictures_load_frees_no_running_thread(self):
        from amaze.core import houdini_tools

        def slow(_path, _size, cancelled, **_options):
            """A conversion that runs until its loader stops; it needs no OpenImageIO."""
            houdini_tools.run(test_support.plain_python(), ["-c", "import time; time.sleep(30)"],
                              30000, cancelled)
            return None, True
        with mock.patch.object(file_to_tile, "convert_image", slow):
            engine = thumbnails.engine
            engine.request_convert(("quit", self.picture), self.picture, 64,
                                   os.path.join(self.dir, "plate.png"))
            test_support.pump_until(lambda: any(t.isRunning() for t in engine._threads))
            loaders = list(engine._threads)
            self.assertTrue(loaders, "premise: no loader was running")
            engine.shutdown()    # what a quit runs
        freed = [t for t in loaders if t.isRunning() and t not in workers._unstoppable]
        self.assertEqual([], freed, "a loader still running lost its last reference")
        stuck = mock.Mock(isRunning=lambda: True, wait=lambda ms: False)
        with mock.patch.object(workers, "WAIT_MS", 10), \
                mock.patch.object(workers, "TERMINATE_MS", 10):
            workers.stop([stuck], "test")
        self.addCleanup(workers._unstoppable.remove, stuck)
        self.assertIn(stuck, workers._unstoppable, "a thread that would not stop was let go")

    @needs_houdini
    def test_tp20_each_material_its_own_picture_in_its_renderer_with_its_samples_one_job_each(self):
        from amaze import preview
        from amaze.actions import materials as material_actions
        from amaze.core import library
        from amaze.preview import thumbnail_scene
        from amaze.render import thumbs
        test_support.pin_env(self, "OCIO", "/dev/null")    # a conversion's save checks it
        prefs = test_support.fixture_prefs(self)
        prefs.karma_rendersamples, prefs.rendersamples, prefs.octane_rendersamples = 7, 9, 11
        model = library.MaterialLibrary(prefs)
        mats = [model.assets[model.find_asset_row_by_id(key)]
                for key in ("139888336889814930", "139888337058723210")]
        target = next((key for key in ("Redshift", "Octane") if test_support.renderer_loaded(key)), "")
        if target:    # a second renderer, where one is loaded
            held = test_support.asset_ids(model)
            (_item, outcome), = material_actions.convert(model, [mats[1]], target)
            self.assertTrue(outcome.made, outcome.why)
            mats += test_support.arrived(model, held)
        jobs, samples, write = [], {}, preview.write_batch
        names = {"Karma": "karma:global:samplesperpixel", "Redshift": "redshift:global:UnifiedMaxSamples",
                 "Octane": "octane:global:maxsamples4"}

        def written(scaffold, items, out_dir):    # the samples the stage hands the renderer
            settings = next(prim for prim in scaffold["render_props"].stage().Traverse()
                            if prim.GetTypeName() == "RenderSettings")
            authored = settings.GetAttribute(names[scaffold["renderer"]])
            samples[scaffold["renderer"]] = [authored.Get() if authored.IsAuthored() else None]
            return write(scaffold, items, out_dir)

        viewer = {"display": "sRGB", "view": "Raw"}
        with mock.patch.object(thumbnail_scene, "ocio_from_viewer", lambda: viewer), \
                mock.patch.object(preview, "ocio_from_viewer", lambda: viewer), \
                mock.patch.object(preview, "write_batch", written), \
                mock.patch.object(husk_job.jobs, "submit", lambda job, **how: jobs.append(job)):
            thumbs.ThumbNailRenderer.render_assets(prefs, mats)
        wanted = {thumbs.usd_renderer(mat): [] for mat in mats}
        for mat in mats:
            wanted[thumbs.usd_renderer(mat)].append((str(mat.mat_id), tile_icons.thumbnail_path(
                prefs, str(mat.mat_id), library_files.MATERIALS)))
        self.assertEqual(wanted, {job.renderer: sorted(job.frames) for job in jobs})
        self.assertEqual(len(wanted), len(jobs), "not one background render per renderer")
        self.assertEqual({renderer: [{"Karma": 7, "Redshift": 9, "Octane": 11}[renderer]]
                          for renderer in wanted}, samples)

    @needs_houdini
    def test_tp21_no_viewer_renders_nothing_and_a_renderer_not_loaded_is_named_once(self):
        from amaze import preview
        from amaze.core import library
        from amaze.preview import thumbnail_scene
        from amaze.render import thumbs
        from amaze.sections import material as material_section
        prefs = test_support.fixture_prefs(self)
        model = library.MaterialLibrary(prefs)
        gold = model.assets[model.find_asset_row_by_id("139888336889814930")]
        mats = [gold] + [types.SimpleNamespace(mat_id=key, name=name, renderer=renderer)
                         for key, name, renderer in (("R1", "Ruby", "Redshift"),
                                                     ("O1", "Opal", "Octane"))]
        said, jobs = [], []
        scene = sorted(node.path() for node in hou.node("/").allSubChildren())
        ui = types.SimpleNamespace(displayMessage=lambda text, **how: said.append(text),
                                   curDesktop=lambda: types.SimpleNamespace(
                                       paneTabOfType=lambda kind: None))
        section = material_section.MaterialSection.__new__(material_section.MaterialSection)
        section._model_and_rows = lambda indexes: (model, [model.assets.index(gold)])
        with mock.patch.object(hou, "ui", ui, create=True), test_support.plugins_loaded(), \
                mock.patch.object(husk_job.jobs, "submit", lambda job, **how: jobs.append(job)):
            section.update_preview([None])    # Update Render, which shows what the render returns
            self.assertEqual(([messages.NO_SCENE_VIEWER_FOR_THUMBNAIL], [], scene), (said, jobs, sorted(
                node.path() for node in hou.node("/").allSubChildren())), "no viewer, yet it went on")
            viewer = {"display": "sRGB", "view": "Raw"}    # one is open now
            with mock.patch.object(thumbnail_scene, "ocio_from_viewer", lambda: viewer), \
                    mock.patch.object(preview, "ocio_from_viewer", lambda: viewer):
                refused = thumbs.ThumbNailRenderer.render_assets(prefs, mats)
        self.assertEqual(1, len(said), said)
        self.assertTrue("Ruby" in refused and "Opal" in refused, refused)
        self.assertEqual([str(gold.mat_id)], [key for job in jobs for key, _path in job.frames])

    @needs_houdini
    def test_tp33_a_lop_setups_picture_is_made_from_its_usd_file(self):
        from amaze.actions import nodes as node_actions
        from amaze.core import cop_library
        from amaze.render import setup_usd, thumbs
        test_support.pin_env(self, "OCIO", "/dev/null")    # the save checks it
        prefs = test_support.fixture_prefs(self)
        prefs.rendersize, prefs.render_on_import = 96, 1
        networks = cop_library.CopLibrary(preferences=prefs)
        with hou.undos.disabler():
            setup = hou.node("/stage").createNode("lopnet", "tp33_setup")
            setup.createNode("sopcreate", "crate").node("sopnet/create").createNode("box").setDisplayFlag(True)
        self.addCleanup(test_support.drop_node, setup)
        node_actions.add_asset(networks, setup, "", "")    # the save renders its picture
        asset_id = setup.userData("assetlib_id")
        picture = tile_icons.thumbnail_path(prefs, asset_id, library_files.NODES)
        self.assertTrue(os.path.isfile(picture), "the save made no picture")
        self.assertEqual((b"\x89PNG", (96, 96)), (self.shown(picture)[:4], QtGui.QImage(picture).size().toTuple()))
        row, usd = networks.find_asset_row_by_id(asset_id), setup_usd.usd_path(prefs, asset_id)
        self.assertEqual(messages.NO_SCENE_VIEWER_FOR_THUMBNAIL, node_actions.render_thumbnail(networks, row))
        for gone in (picture, usd):
            os.remove(gone)
        self.assertIs(False, thumbs.ThumbNailRenderer(prefs).render_network_thumbnail("LOP", asset_id),
                      "a setup with no USD file was pictured")
        said = node_actions.render_thumbnail(networks, row)    # Render Image
        self.assertEqual((messages.SETUP_HAS_NO_USD % ("tp33_setup", messages.USD_NOT_IN_LIBRARY), False, False),
                         (said, os.path.isfile(usd), os.path.isfile(picture)))

    @needs_houdini
    def test_tp34_render_image_on_a_lop_setup_renders_its_usd_file_through_husk(self):
        from pxr import Usd, UsdGeom, UsdLux, UsdShade
        from amaze import preview
        from amaze.actions import nodes as node_actions
        from amaze.core import cop_library
        from amaze.preview import thumbnail_scene, usd_scene
        from amaze.render import thumbs
        test_support.pin_env(self, "OCIO", "/dev/null")    # the save checks it
        prefs = test_support.fixture_prefs(self)
        prefs.render_on_import, prefs.rendersize = 0, 16
        ocio, submitted = {"display": "sRGB - Display", "view": "ACES 1.0 - SDR Video"}, []
        for patcher in (
                mock.patch.object(preview.thumbnail_scene, "ocio_from_viewer", lambda: ocio),
                mock.patch.object(preview, "ocio_from_viewer", lambda: ocio),
                mock.patch.object(husk_job.jobs, "submit", lambda job, **k: submitted.append(job)),
                mock.patch.object(thumbs.ThumbNailRenderer, "create_thumb_geo_file",
                                  side_effect=AssertionError("the viewport picture was made"))):
            patcher.start()
            self.addCleanup(patcher.stop)
        self.addCleanup(lambda: [job.discard() for job in submitted])
        networks = cop_library.CopLibrary(preferences=prefs)
        with hou.undos.disabler():
            setup = hou.node("/stage").createNode("lopnet", "tp34_setup")
            crate = setup.createNode("sopcreate", "crate")
            crate.node("sopnet/create").createNode("box").setDisplayFlag(True)
            lit = hou.node("/stage").createNode("lopnet", "tp34_lit")
            lit.createNode("sphere", "ball").createOutputNode("light", "lamp").setDisplayFlag(True)
        for made in (setup, lit):
            self.addCleanup(test_support.drop_node, made)

        def asked(node) -> tuple:    # Render Image on the saved setup: (its job's frame, what its stage holds)
            node_actions.add_asset(networks, node, "", "")
            asset_id = node.userData("assetlib_id")
            del submitted[:]
            node_actions.render_thumbnail(networks, networks.find_asset_row_by_id(asset_id))
            self.assertEqual(1, len(submitted), "Render Image started no husk")
            job = submitted[0]
            stage = Usd.Stage.Open(job.batch["usd"])
            lights = [str(prim.GetPath()) for prim in stage.Traverse() if prim.HasAPI(UsdLux.LightAPI)]
            return (job.frames == [(asset_id, tile_icons.thumbnail_path(prefs, asset_id, library_files.NODES))],
                    job.renderer, bool(job.batch.get("ball")),
                    stage.GetPrimAtPath(usd_scene.FILE_CAMERA).IsA(UsdGeom.Camera), lights)

        def framing(up) -> tuple:    # how the last job's camera sees its file, whose up axis is `up`
            stage, when = Usd.Stage.Open(submitted[-1].batch["usd"]), Usd.TimeCode.EarliestTime()
            camera = UsdGeom.Camera(stage.GetPrimAtPath(usd_scene.FILE_CAMERA))
            lens, seen = camera.GetCamera(when), camera.ComputeLocalToWorldTransform(when).GetInverse()
            box = UsdGeom.BBoxCache(when, [UsdGeom.Tokens.default_]).ComputeWorldBound(
                stage.GetPseudoRoot()).ComputeAlignedRange()
            corners = [seen.Transform(box.GetCorner(n)) for n in range(8)]
            slope = lens.horizontalAperture * 0.5 / lens.focalLength    # the frame's edge
            spans = [[c[axis] / -c[2] / slope for c in corners] for axis in (0, 1)]
            return (round(max(max(span) for span in spans), 2),    # the widest corner, 1.0 the edge
                    round(max(abs(max(span) + min(span)) for span in spans), 2),    # off the middle
                    all(lens.clippingRange.min < -c[2] < lens.clippingRange.max for c in corners),
                    [tuple(round(v, 3) for v in seen.TransformDir(axis)) for axis in (up, (1, 0, 0))])
        turn = thumbnail_scene.view_rotation()    # the geometry picture's view
        whole = (0.91, 0.0, True, [tuple(round(v, 3) for v in hou.Vector3(axis) * turn)
                                   for axis in ((0, 1, 0), (1, 0, 0))])
        self.assertEqual((True, "Karma", False, True, [usd_scene.FILE_LIGHT]), asked(setup))
        self.assertEqual(whole, framing((0, 1, 0)), "(widest corner, off centre, unclipped, up and right)")
        self.assertEqual(["/lights/lamp"], asked(lit)[4], "a file with a light of its own was given another")
        tall = Usd.Stage.CreateNew(os.path.join(prefs.path, "tall.usda"))    # a Z-up file with a material
        UsdGeom.SetStageUpAxis(tall, UsdGeom.Tokens.z)
        post = UsdGeom.Cube.Define(tall, "/post")
        post.AddScaleOp().Set((1.0, 1.0, 4.0))
        UsdShade.MaterialBindingAPI.Apply(post.GetPrim()).Bind(UsdShade.Material.Define(tall, "/paint"))
        tall.Save()
        self.assertTrue(thumbs.ThumbNailRenderer.render_usd_file(
            prefs, tall.GetRootLayer().realPath, "tall", os.path.join(prefs.path, "tall.png")))
        self.assertEqual(whole, framing((0, 0, 1)), "a Z-up file does not stand upright in the frame")
        written = Usd.Stage.Open(submitted[-1].batch["usd"])    # held in a name while its prim is read
        bound = UsdShade.MaterialBindingAPI(written.GetPrimAtPath("/post")).GetDirectBinding()
        self.assertEqual("/paint", str(bound.GetMaterialPath()), "the file's own material is not on it")

        def camera_of(name: str, sampled: tuple) -> list:    # where the file's picture is taken from
            path = os.path.join(prefs.path, name + ".usda")
            stage = Usd.Stage.CreateNew(path)
            moved = UsdGeom.Xform.Define(stage, "/moved")
            points = UsdGeom.Mesh.Define(stage, "/moved/tri").CreatePointsAttr()
            for attr, value in ((moved.AddTranslateOp(), (50.0, 0.0, 0.0)),
                                (points, [(0, 0, 0), (1, 0, 0), (0, 2, 0)])):
                if attr.GetName() in sampled:    # as a cache written over a frame range
                    attr.Set(value, 1001)
                else:
                    attr.Set(value)
            stage.GetRootLayer().Save()
            del submitted[:]
            thumbs.ThumbNailRenderer.render_usd_file(prefs, path, name, path + ".png")
            self.assertEqual(1, len(submitted), "Render Image started no husk on %s" % name)
            camera = Usd.Stage.Open(submitted[0].batch["usd"]).GetPrimAtPath(usd_scene.FILE_CAMERA)
            return [round(v, 3) for row in UsdGeom.XformCache(husk_job.FIRST_FRAME).GetLocalToWorldTransform(
                camera) for v in row]
        still = camera_of("tp34_still", ())
        self.assertEqual([still, still], [camera_of("tp34_moving", ("xformOp:translate",)),
                                          camera_of("tp34_deforming", ("xformOp:translate", "points"))],
                         "an animated file is not framed where husk renders it")

    @needs_houdini
    def test_tp37_one_esc_stops_render_image_on_the_node_tiles_not_yet_rendered(self):
        from amaze.actions import nodes as node_actions
        from amaze.render import thumbs
        pressed, rendered = [], []

        class Operation:
            """`hou.InterruptableOperation` after an Esc: its next updateProgress raises."""

            def __init__(self, *args, **how) -> None:
                pass

            def __enter__(self):
                return self

            def __exit__(self, *exc) -> bool:
                return False

            @staticmethod
            def updateProgress(fraction=-1.0) -> None:
                if pressed:
                    raise hou.OperationInterrupted()

        def render(renderer, context, asset_id, thumb_node=""):    # Esc during the second tile's render
            rendered.append(asset_id)
            if asset_id == "1":
                pressed.append(asset_id)
                if context == "COP":    # a COP render stopped by Esc raises, a SOP one has no picture
                    raise hou.OperationInterrupted()
            return not pressed
        for kind in ("SOP", "COP"):
            del pressed[:], rendered[:]
            repainted = []
            model = types.SimpleNamespace(
                preferences=None, rowCount=lambda: 4, takes_edits=lambda: True, repaint_tile=repainted.append,
                assets=[types.SimpleNamespace(mat_id=str(row), renderer=kind, cop_net={}) for row in range(4)])
            with self.subTest(kind), test_support.captured_log(), \
                    mock.patch.object(hou, "InterruptableOperation", Operation), \
                    mock.patch.object(thumbs.ThumbNailRenderer, "render_network_thumbnail", render):
                self.assertEqual("", node_actions.render_thumbnails(model, [0, 1, 2, 3]))
                self.assertEqual((["0", "1"], [0, 1]), (rendered, repainted),
                                 "the tiles after the Esc were rendered")

    @needs_houdini
    def test_tp38_a_usd_file_that_cannot_be_opened_does_not_stop_the_files_after_it(self):
        from pxr import Usd, UsdGeom
        from amaze import preview
        from amaze.actions import files as files_actions
        from amaze.preview import usd_scene
        prefs = test_support.fixture_prefs(self)
        prefs.rendersize = 16
        ocio, submitted = {"display": "sRGB - Display", "view": "ACES 1.0 - SDR Video"}, []
        for patcher in (
                mock.patch.object(preview.thumbnail_scene, "ocio_from_viewer", lambda: ocio),
                mock.patch.object(preview, "ocio_from_viewer", lambda: ocio),
                mock.patch.object(husk_job.jobs, "submit", lambda job, **k: submitted.append(job))):
            patcher.start()
            self.addCleanup(patcher.stop)
        self.addCleanup(lambda: [job.discard() for job in submitted])
        empty = test_support.put(prefs.path, "empty.usd", "")
        cut_off = test_support.put(prefs.path, "cut_off.usda", '#usda 1.0\ndef Cube "box" {\n')
        tall = test_support.put(prefs.path, "tall.usda", '#usda 1.0\n(\n    upAxis = "Z"\n)\n'
                                'def Cube "box" {\n    float3 xformOp:scale = (1, 1, 4)\n'
                                '    uniform token[] xformOpOrder = ["xformOp:scale"]\n}\n')
        cache = types.SimpleNamespace(cache_dir=prefs.path, ensure_dir=lambda: None, seen=lambda full: None,
                                      png_path=lambda full: full + ".png")
        grid = types.SimpleNamespace(preferences=prefs, geo_cache=lambda: cache)
        self.assertEqual("", files_actions.render_usd_files(grid, [empty, cut_off, tall]))
        self.assertEqual([[(tall, tall + ".png")]], [job.frames for job in submitted],
                         "the file after the unreadable ones started no husk, or an unreadable one did")
        written = Usd.Stage.Open(submitted[0].batch["usd"])    # held in a name: its prims die with it
        camera = written.GetPrimAtPath(usd_scene.FILE_CAMERA)
        up = UsdGeom.Xformable(camera).ComputeLocalToWorldTransform(Usd.TimeCode.Default()).GetRow(1)
        self.assertGreater(up[2], abs(up[1]), "the Z-up file lies on its side in the picture")

    @needs_houdini
    def test_tp39_render_image_is_shown_only_where_a_selected_node_tile_renders(self):
        from amaze.actions import nodes as node_actions
        from amaze.core import cop_library
        from amaze.render import thumbs
        from amaze.sections import node as node_section
        prefs = test_support.fixture_prefs(self)
        prefs.render_on_import = 0
        networks = cop_library.CopLibrary(preferences=prefs)
        with hou.undos.disabler():
            made = {"SOP": hou.node("/obj").createNode("geo", "tp39_geo"),
                    "DOP": hou.node("/obj").createNode("dopnet", "tp39_solver"),
                    "TOP": hou.node("/obj").createNode("topnet", "tp39_farm")}
            made["SOP"].createNode("box")
        for context, node in made.items():
            self.addCleanup(test_support.drop_node, node)
            self.assertEqual(context, node_actions.add_asset(networks, node, "", ""))
            if context != "SOP":
                self.assertIsNone(thumbs.ThumbNailRenderer(prefs).render_network_thumbnail(
                    context, node.userData("assetlib_id")), "premise: this context has a picture to render")
        row = {context: networks.find_asset_row_by_id(node.userData("assetlib_id"))    # a save moves rows
               for context, node in made.items()}
        section = types.SimpleNamespace(offers_preview_update=True,
                                        _model_and_rows=lambda rows: (networks, rows))
        self.assertEqual([True, False, False, True, False],
                         [node_section.CopSection.menu_offers_preview(section, rows, None)
                          for rows in ([row["SOP"]], [row["DOP"]], [row["DOP"], row["TOP"]],
                                       [row["DOP"], row["SOP"]], [])],
                         "(a SOP, a DOP, a DOP and a TOP, a DOP with a SOP, no tile)")

    @needs_houdini
    def test_tp42_capture_image_is_on_only_where_the_tile_shows_a_capture(self):
        from amaze.core import captures, cop_library, material
        from amaze.sections import node as node_section
        networks = cop_library.CopLibrary(preferences=test_support.fixture_prefs(self))
        section = types.SimpleNamespace(_model_and_rows=lambda rows: (networks, rows))
        offered, shown = {}, {}
        for context in ("SOP", "COP", "LOP", "DOP", "TOP", "CHOP", "Object"):
            self.assertTrue(networks.add_saved(material.Material(name="tp42 " + context, renderer=context)))
            row = next(row for row, asset in enumerate(networks.assets) if asset.name == "tp42 " + context)
            offered[context] = node_section.CopSection.menu_capture_enabled(section, [row], None)
            asset = networks.assets[row]
            material.claim_asset_dir(networks.preferences, networks.DB_FILENAME, asset.mat_id, asset.name)
            path = networks.capture_path(row)
            write(NEW)(path)
            captures.signal_capture_saved(networks.tile_key(row))    # what a capture ends with
            shown[context] = os.path.basename(path) in networks.picture_for_view(row)["url"]
        self.assertEqual({"SOP", "COP", "LOP"}, {context for context, seen in shown.items() if seen},
                         "premise: the networks whose tile shows a capture")
        self.assertEqual(shown, offered, "Capture Image is offered where no capture shows, or the reverse")
        self.assertFalse(node_section.CopSection.menu_capture_enabled(section, [0, 1], None), "two tiles")

    @needs_houdini
    def test_tp22_each_picture_is_a_png_of_its_own_shape_and_size(self):
        from amaze import preview
        from amaze.actions import nodes as node_actions
        from amaze.core import cop_library, library
        from amaze.preview import thumbnail_scene
        from amaze.render import thumbs
        test_support.pin_env(self, "OCIO", "/dev/null")    # the save checks it
        prefs = test_support.fixture_prefs(self)
        prefs.rendersize, prefs.render_on_import = 96, 1
        networks = cop_library.CopLibrary(preferences=prefs)
        with hou.undos.disabler():
            made = {"SOP": hou.node("/obj").createNode("geo", "tp_geo"),
                    "COP": hou.node("/obj").createNode("copnet", "tp_cops")}
            made["SOP"].createNode("box")
            orange = made["COP"].createNode("constant")
            orange.parm("signature").set("f4")
            orange.parmTuple("f4").set((1.0, 0.5, 0.0, 1.0))
            orange.setDisplayFlag(True)
        for node in made.values():
            self.addCleanup(test_support.drop_node, node)
            node_actions.add_asset(networks, node, "", "")    # each renders its picture
        geometry = os.path.join(prefs.path, "cube.png")
        self.assertTrue(thumbs.ThumbNailRenderer(prefs).create_thumb_geo_file(os.path.join(
            test_support.FILES_FIXTURE_DIR, "cube.bgeo"), geometry, prefs.rendersize))
        pictures = {kind: tile_icons.thumbnail_path(prefs, node.userData("assetlib_id"),
                                                    library_files.NODES)
                    for kind, node in made.items()}
        pictures["geometry"] = geometry
        shapes = {kind: (self.shown(path)[:4], QtGui.QImage(path).size().toTuple())
                  for kind, path in pictures.items()}
        cop = QtGui.QImage(pictures["COP"])
        self.assertEqual({"SOP": (b"\x89PNG", (96, 96)), "geometry": (b"\x89PNG", (96, 96))},
                         {kind: shape for kind, shape in shapes.items() if kind != "COP"})
        self.assertEqual(b"\x89PNG", shapes["COP"][0])
        self.assertNotEqual((96, 96), shapes["COP"][1], "the network's image was made square")
        centre = cop.pixelColor(cop.width() // 2, cop.height() // 2)
        self.assertEqual((255, True, 0), (centre.red(), 64 < centre.green() < 224, centre.blue()),
                         "not the network's own orange")
        orange_png, cop_id = self.shown(pictures["COP"]), made["COP"].userData("assetlib_id")
        for recorded in ("not_in_the_network", ""):    # the saved output node, by its recorded name
            with self.subTest(recorded=recorded):
                self.assertFalse(thumbs.ThumbNailRenderer(prefs).create_thumb_cop(cop_id, recorded),
                                 "another node of the network was rendered")
                self.assertEqual(orange_png, self.shown(pictures["COP"]), "the picture was replaced")
        model, sizes, batch_of = library.MaterialLibrary(prefs), [], preview.write_batch
        viewer = {"display": "sRGB", "view": "Raw"}

        def written(scaffold, items, out_dir):    # the stage as husk will render it
            sizes.append(tuple(scaffold["render_props"].parm(name).eval()
                               for name in ("resolutionx", "resolutiony")))
            return batch_of(scaffold, items, out_dir)

        jobs = []
        with mock.patch.object(thumbnail_scene, "ocio_from_viewer", lambda: viewer), \
                mock.patch.object(preview, "ocio_from_viewer", lambda: viewer), \
                mock.patch.object(preview, "write_batch", written), \
                mock.patch.object(husk_job.jobs, "submit", lambda job, **how: jobs.append(job)):
            thumbs.ThumbNailRenderer.render_assets(prefs, model.assets[1:2])
        self.assertEqual(([(96, 96)], [".png"]), (sizes, [os.path.splitext(path)[1]
                                                          for job in jobs for _key, path in job.frames]))
        patcher, calls = capturing(write(NEW))
        with patcher:
            scene_captures.capture_viewport(self.picture, Viewer(size=(2048, 1024)), ANNA)
        self.assertEqual(([(1024, 512)], b"\x89PNG"), (calls, self.shown()[:4]))

    @needs_houdini
    def test_tp23_a_save_renders_when_on_a_hosted_picture_wins_and_render_image_always(self):
        from amaze.actions import materials as material_actions, nodes as node_actions
        from amaze.core import cop_library, library
        from amaze.render import nodes, thumbs
        test_support.pin_env(self, "OCIO", "/dev/null")    # the save checks it
        prefs = test_support.fixture_prefs(self)
        materials, networks = library.MaterialLibrary(prefs), cop_library.CopLibrary(preferences=prefs)
        rendered = []
        spies = [mock.patch.object(thumbs.ThumbNailRenderer, name, lambda renderer, key, *a, kind=kind: (
            rendered.append((kind, key)) or True)) for name, kind in (
                ("create_thumb_sop", "SOP"), ("create_thumb_cop", "COP"))] + [
            mock.patch.object(thumbs.ThumbNailRenderer, "render_assets", lambda prefs, mats: (
                rendered.extend(("material", str(mat.mat_id)) for mat in mats))),
            mock.patch.object(thumbs.ThumbNailRenderer, "create_thumb", lambda renderer, kind, node,
                              key: rendered.append(("material", key)) or True)]
        for spy in spies:    # a save renders a material through `create_thumb`, Render Image a batch
            spy.start()
            self.addCleanup(spy.stop)
        with hou.undos.disabler():
            made = {"material": nodes.build_material(hou.node("/mat"), "tp_brick", nodes.make_karma_builder,
                                                     lambda b: b.createNode("mtlxstandard_surface", "surface")).builder,
                    "SOP": hou.node("/obj").createNode("geo", "tp_geo"),
                    "COP": hou.node("/obj").createNode("copnet", "tp_cops"),
                    "other": hou.node("/obj").createNode("subnet", "tp_other")}
            made["SOP"].createNode("box")
            made["COP"].createNode("constant").setDisplayFlag(True)
            made["other"].createNode("null")    # an Object network: saved, of no kind with a picture
        for node in made.values():
            self.addCleanup(test_support.drop_node, node)

        def save_each() -> dict:
            """Each network saved anew: {kind: its id}."""
            material_actions.add_asset(materials, made["material"], "", "")
            for kind in ("SOP", "COP", "other"):
                node_actions.add_asset(networks, made[kind], "", "")
            return {kind: node.userData("assetlib_id") for kind, node in made.items()}

        def other_picture() -> str:
            return tile_icons.thumbnail_path(prefs, saved["other"], library_files.NODES)

        for on in (1, 0):
            prefs.render_on_import, rendered[:] = on, []
            with test_support.captured_log() as log:
                saved = save_each()
            self.assertEqual([(kind, saved[kind]) for kind in ("material", "SOP", "COP")] if on
                             else [], rendered, "Render Thumbnails on Import is %d" % on)
            self.assertLessEqual(0, networks.find_asset_row_by_id(saved["other"]), "premise: not saved")
            self.assertEqual(([], False), (log.matching("thumbnail"), os.path.exists(other_picture())),
                             "(what the save said of a picture, the other network's picture)")
        hosted = test_support.put(self.dir, "hosted.png", NEW)
        prefs.render_on_import, rendered[:] = 1, []
        before = test_support.asset_ids(materials)
        material_actions.add_asset(materials, made["material"], "", "", picture=hosted)
        online, = test_support.arrived(materials, before)
        self.assertEqual([], rendered, "rendered over the hosted picture")
        self.assertTrue(self.shown(tile_icons.thumbnail_path(prefs, str(online.mat_id),
                                                             library_files.MATERIALS)).startswith(b"\x89PNG"))
        prefs.render_on_import = 0
        material_actions.render_thumbnails(materials, [materials.find_asset_row_by_id(online.mat_id)])
        with test_support.captured_log() as log:
            said = node_actions.render_thumbnails(networks, [networks.find_asset_row_by_id(saved[kind])
                                                             for kind in ("SOP", "COP", "other")])
        self.assertEqual([("material", str(online.mat_id)), ("SOP", saved["SOP"]),
                          ("COP", saved["COP"])], rendered, "Render Image did not render again")
        self.assertEqual(("", [], False), (said, log.matching("could not"), os.path.exists(other_picture())),
                         "(what Render Image showed, its error, the other network's picture)")

    @needs_houdini
    def test_tp41_render_image_on_a_library_that_takes_no_change_renders_nothing_and_says_why(self):
        from amaze.actions import materials as material_actions, nodes as node_actions
        from amaze.core import cop_library, library, library_db
        from amaze.render import thumbs
        prefs = test_support.fixture_prefs(self)
        materials, networks = library.MaterialLibrary(prefs), cop_library.CopLibrary(preferences=prefs)
        networks._append_record(networks._asset_from_row({"id": "node01", "name": "Rig"}))
        self.assertTrue(materials.rowCount() and networks.rowCount(), "no tile to render")
        prefs.library_user = ""    # the 'No user is picked' prompt was closed
        rendered = []
        with mock.patch.object(thumbs.ThumbNailRenderer, "render_assets",
                               lambda prefs, mats: rendered.append("materials") or ""), \
                mock.patch.object(node_actions, "render_thumbnail",
                                  lambda model, row: rendered.append("nodes") or ""), \
                mock.patch.object(library_db.debug, "refuse") as told:
            said = (material_actions.render_thumbnails(materials, [0]),
                    node_actions.render_thumbnails(networks, [0]))
        self.assertEqual(([], ("", ""), [mock.call(messages.NO_USER_PICKED)] * 2),
                         (rendered, said, told.call_args_list),
                         "(what rendered; the text returned; what the status line was told)")

    @needs_houdini
    def test_tp24_a_files_capture_is_one_file_in_the_library_and_stays_through_a_save(self):
        import hashlib
        from amaze.core import captures, file_library, locations
        from amaze.prefs import prefs as prefs_mod
        self.prefs = prefs_mod.Prefs()    # what the File grid reads too
        self.prefs.dir, self.prefs.library_user = self.dir, ANNA
        self.prefs.path = test_support.scratch_dir("amaze_settings_")
        self.addCleanup(shutil.rmtree, self.prefs.path, True)
        shots = test_support.scratch_dir("amaze_shots_")
        self.addCleanup(shutil.rmtree, shots, True)
        self.addCleanup(hou.hipFile.clear, suppress_save_prompt=True)
        scene = os.path.join(shots, "shot" + scene_captures.scene_extension())
        self.assertTrue(locations.register(self.prefs, shots))
        hou.hipFile.save(scene)
        patcher, _calls = capturing(write(NEW))
        with patcher, mock.patch.object(scene_captures, "scene_viewer", lambda: Viewer()):
            taken = scene_captures.capture_open_scene(self.prefs)    # the shelf tool
        key = captures.file_key(self.prefs, scene)
        self.assertEqual(hostos.comparable_path(os.path.join(self.dir, "files", hashlib.sha1(
            key.encode()).hexdigest() + ".png")), hostos.comparable_path(taken))
        grid = file_library.FileFiles(self.prefs)
        grid.set_folder(shots)
        test_support.listed(grid)
        self.assertEqual(taken, grid.capture_path(test_support.file_row(grid, scene)), "the tile reads another")
        elsewhere = test_support.scratch_dir("amaze_shots_")    # the same folder on another computer
        self.addCleanup(shutil.rmtree, elsewhere, True)
        os.rmdir(elsewhere)
        os.rename(shots, elsewhere)
        self.assertTrue(locations.relocate_record(self.prefs, shots, elsewhere))
        moved = os.path.join(elsewhere, os.path.basename(scene))
        self.assertEqual(taken, captures.file_path(self.prefs, captures.file_key(self.prefs, moved)))
        hou.hipFile.save(moved)
        self.assertEqual(NEW, self.shown(taken), "the capture went when the scene was saved again")

    def test_tp25_only_the_open_saved_scene_is_captured(self):
        saved = test_support.put(self.dir, "shots/saved.hip", b"scene")
        taken = []
        with mock.patch.object(scene_captures, "capture_tile",
                               lambda out, key, user: taken.append(out)):
            for opened, target, refused in (
                    ("", "", messages.CAPTURE_NO_SCENE),
                    (saved, "/elsewhere/other.hip", messages.CAPTURE_OTHER_SCENE),
                    (saved + ".unsaved", "", messages.CAPTURE_SCENE_UNSAVED)):
                with self.subTest(refused), mock.patch.object(
                        scene_captures, "current_scene_path", lambda: opened):
                    with self.assertRaises(scene_captures.CaptureRefused) as caught:
                        scene_captures.capture_open_scene(self.prefs, target)
                    self.assertEqual(refused, str(caught.exception))
            self.assertEqual([], taken)
            with mock.patch.object(scene_captures, "current_scene_path", lambda: saved), \
                    mock.patch("amaze.core.locations.file_ident", lambda prefs, path: ""):
                scene_captures.capture_open_scene(self.prefs)
        self.assertEqual(os.path.join(self.dir, "files"), os.path.dirname(taken[0]))

    @needs_houdini
    def test_tp26_a_new_picture_shows_and_a_late_one_never_replaces_it(self):
        from amaze import preview
        from amaze.actions import nodes as node_actions
        from amaze.core import captures
        test_support.pin_env(self, "OCIO", "/dev/null")    # the save checks it
        pane = test_support.fixture_pane(self)    # an open panel, and a second one on its library
        prefs, model, networks = pane.prefs, pane.material_model, pane.cop_model
        prefs.render_on_import = 0
        self.assertIs(model, test_support.another_pane(self).material_model,
                      "a second panel has a model of its own, which no new picture reaches")

        def repaints(grid) -> list:
            rows = []
            grid.dataChanged.connect(lambda first, last, roles=(): rows.append(first.row()))
            return rows
        painted, shown = repaints(model), model._thumb_key(0)
        before = thumbnails.engine.generation(shown)
        captures.signal_capture_saved(model.tile_key(0))
        self.assertIn(0, painted, "the tile was not repainted")
        self.assertGreater(thumbnails.engine.generation(shown), before, "the old picture stays")
        with hou.undos.disabler():
            setup = hou.node("/stage").createNode("lopnet", "tp26_setup")
            setup.createNode("sopcreate", "crate").node("sopnet/create").createNode("box").setDisplayFlag(True)
        self.addCleanup(test_support.drop_node, setup)
        node_actions.add_asset(networks, setup, "", "")
        ocio, asked = {"display": "sRGB - Display", "view": "ACES 1.0 - SDR Video"}, []
        with mock.patch.object(preview.thumbnail_scene, "ocio_from_viewer", lambda: ocio), \
                mock.patch.object(preview, "ocio_from_viewer", lambda: ocio), \
                mock.patch.object(husk_job.jobs, "submit", lambda job, **k: asked.append(job)):
            node_actions.render_thumbnail(networks, networks.find_asset_row_by_id(
                setup.userData("assetlib_id")))    # Render Image on a LOP setup: a background render
        self.addCleanup(lambda: [job.discard() for job in asked])
        self.assertEqual(1, len(asked), "premise: Render Image started no husk")
        job_dir = test_support.scratch_dir("amaze_job_")
        self.addCleanup(shutil.rmtree, job_dir, True)
        gold = next(str(asset.mat_id) for asset in model.assets if asset.name == "gold")
        material_job = husk_job.HuskJob(dict(batch(), user=prefs.library_user), job_dir, [(
            gold, tile_icons.thumbnail_path(prefs, gold, library_files.MATERIALS))])
        for grid, job in ((model, material_job), (networks, asked[0])):    # each background render ends
            (asset_id, picture), painted = job.frames[0], repaints(grid)
            row = grid.find_asset_row_by_id(asset_id)
            before = thumbnails.engine.generation(grid._thumb_key(row))
            test_support.put(job.job_dir, "f1.exr", b"exr")
            with self.subTest(grid=type(grid).__name__), mock.patch.object(
                    render_to_tile, "exr_to_png", lambda exr, out, *a: write(NEW)(out)):
                husk_job.jobs._frame_done(job, 1)
                self.assertEqual((NEW, True, True), (
                    self.shown(picture), row in painted,
                    thumbnails.engine.generation(grid._thumb_key(row)) > before),
                    "(the picture on disk, its tile repainted, the old picture dropped)")
        engine = thumbnails.ThumbnailEngine()
        self.addCleanup(engine.shutdown)
        key, cached = ("tex", "A1"), os.path.join(self.dir, "cache", "A1.png")
        with mock.patch.object(engine, "_dispatch_converts"):    # the pictures are handed in below
            engine.request_convert(key, self.picture, 64, cached)
            late = (key, engine.generation(key), (test_support.put(self.dir, "cache/old", FLAT), cached))
            engine.discard(key)    # a new picture was asked for
            engine.request_convert(key, self.picture, 64, cached)
            engine._on_made(key, engine.generation(key), (test_support.put(self.dir, "cache/new", NEW), cached))
            engine._on_made(*late)    # the old one arrives last
        self.assertEqual(NEW, self.shown(cached), "a late picture won")
        from amaze.core import file_library
        pictures = test_support.scratch_dir("amaze_shown_")
        self.addCleanup(shutil.rmtree, pictures, True)
        for name in ("a.png", "b.png"):
            test_support.put(pictures, name, NEW)
        here, there = file_library.FileFiles(prefs), file_library.FileFiles(prefs)    # two panels
        with mock.patch.object(thumbnails, "engine", engine), mock.patch.object(
                engine, "_dispatch_converts"):    # the conversions wait in the queue
            there.set_folder(pictures)
            test_support.listed(there)
            here.set_folder(self.dir)
            test_support.listed(here)
            waiting = [thumbnails.engine.is_pending(spec[0]) for spec in there._row_specs]
            self.assertEqual(([True, True], True), (waiting, there.converting()),
                             "a folder shown in one panel stopped another panel's conversions")
            here.cancel_conversions()
            self.assertTrue(there.converting(), "Cancel in one panel stopped another's")
            there.cancel_conversions()
            faces = [there.picture_for_view(row)["art"] for row in range(there.rowCount())]
        self.assertEqual(["face_file"] * 2, faces, "a tile whose conversion was stopped is empty")

    @needs_houdini
    def test_tp36_a_capture_taken_during_a_render_is_not_replaced_by_it(self):
        from amaze.actions import materials as material_actions
        from amaze.core import captures, model_registry
        test_support.reset_database_singletons()
        self.addCleanup(test_support.reset_database_singletons)
        prefs = test_support.fixture_prefs(self)
        self.addCleanup(model_registry.release, prefs)
        model = model_registry.shared(prefs).models["material_model"]
        material_actions.connect(model)    # its signals reach the render queue, as in a panel
        self.addCleanup(husk_job.jobs.thumbnailWritten.disconnect, model.thumbnail_written)
        target = model.capture_path(0)
        job_dir = test_support.scratch_dir("amaze_job_")
        self.addCleanup(shutil.rmtree, job_dir, True)
        job = husk_job.HuskJob({"renderer": "Karma", "ocio": None, "user": test_support.FIXTURE_USER},
                               job_dir, [(model.tile_key(0), target)])
        test_support.put(job_dir, "f1.exr", b"exr")
        with mock.patch.object(husk_job.jobs, "_running", job), mock.patch.object(
                render_to_tile, "exr_to_png", lambda exr, out, *_rest: test_support.put(
                    os.path.dirname(out), os.path.basename(out), FLAT)):
            test_support.put(os.path.dirname(target), os.path.basename(target), NEW)    # the capture
            captures.signal_capture_saved(model.tile_key(0))
            husk_job.jobs._frame_done(job, 1)    # husk finished the frame after the capture
        self.assertEqual(NEW, self.shown(target), "the render replaced the capture taken after it began")

    def test_tp27_two_libraries_never_share_a_picture(self):
        from amaze.core import library
        test_support.reset_database_singletons()
        self.addCleanup(test_support.reset_database_singletons)
        one = test_support.fixture_prefs(self)
        model = library.MaterialLibrary(preferences=one)
        here = (model._thumb_key(0), tile_icons.tile_read_path(one, model.assets[0].mat_id,
                                                                library_files.MATERIALS))
        one.dir = test_support.fresh_library(self)
        there = (model._thumb_key(0), tile_icons.tile_read_path(one, model.assets[0].mat_id,
                                                                 library_files.MATERIALS))
        self.assertNotEqual(here[0], there[0], "one cache key for two libraries")
        self.assertNotEqual(here[1], there[1], "one picture file for two libraries")

    def test_tp28_a_tile_finds_its_picture_without_touching_the_disk(self):
        from amaze.core import model_registry
        test_support.reset_database_singletons()
        self.addCleanup(test_support.reset_database_singletons)
        prefs = test_support.fixture_prefs(self)
        self.addCleanup(model_registry.release, prefs)
        model = model_registry.shared(prefs).models["material_model"]
        touched = []

        def counted(real):
            return lambda *a, **k: touched.append(a[:1]) or real(*a, **k)
        with mock.patch.object(os, "stat", counted(os.stat)), \
                mock.patch.object(os, "lstat", counted(os.lstat)), \
                mock.patch.object(os, "listdir", counted(os.listdir)), \
                mock.patch.object(os, "scandir", counted(os.scandir)):
            for row in range(model.rowCount()):
                model.tile_picture(row)
        self.assertEqual([], touched, "painting the tiles touched the disk")
        row = next(n for n, asset in enumerate(model.assets) if asset.name == "Bricks")
        model.set_tile_name(row, "Renamed Brick")    # its folder follows, in the save
        folder = os.path.dirname(model.tile_picture(row).files[0][0])
        self.assertTrue(os.path.basename(folder).startswith("Renamed Brick__"), folder)
        self.assertTrue(os.path.isdir(folder), "the tile names a folder that is gone")
        with open(amaze.package_file("ui", "shared", "Tile.qml"), encoding="utf-8") as handle:
            self.assertRegex(handle.read(), r'Image \{[^}]*asynchronous: true[^}]*startsWith\("file:"\)',
                             "the tile reads its picture file on the main thread")

    def test_tp29_a_file_preview_is_kept_in_the_users_cache(self):
        cache = texture_library.ThumbnailCache(size=64)
        self.assertTrue(os.path.realpath(cache.cache_dir).startswith(
            os.path.realpath(hostos.cache_root())), cache.cache_dir)
        broken = test_support.put(self.dir, "user/broken.exr", b"no picture")
        cache.remember_failure(broken, cache.seen(broken))
        self.assertTrue(cache.known_failure(broken), "a file that cannot be read is tried again")
        cache.forget_failure(broken)    # Render Image
        self.assertFalse(cache.known_failure(broken), "Render Image did not try it again")
        cache.remember_failure(broken, cache.seen(broken))
        test_support.put(self.dir, "user/broken.exr", b"a file that changed since")
        self.assertFalse(cache.known_failure(broken), "a changed file is not tried again")

    def test_tp43_an_older_list_of_cached_pictures_is_brought_to_this_form_once(self):
        made = texture_library.ThumbnailCache(size=65)
        shown, unread, earlier = (test_support.put(self.dir, "user/%s.exr" % name, name.encode())
                                  for name in ("shown", "unread", "earlier"))
        test_support.put(made.cache_dir, os.path.basename(made.png_path(shown)), NEW)

        def entry(path, **more) -> dict:
            seen = made.seen(path)
            return dict(more, mtime=seen.st_mtime, size=seen.st_size)
        failed = {"failed": True, "tag": "openimageio"}
        test_support.put(made.cache_dir, "manifest.json", json.dumps({
            made._key(shown): entry(shown), made._key(unread): entry(unread, **failed),
            made._key(earlier): entry(earlier, failed=True)}))

        def on_disk() -> dict:
            with open(made.manifest_path, encoding="utf-8") as handle:
                return json.load(handle)
        cache = texture_library.ThumbnailCache(size=65)
        self.assertEqual((made.png_path(shown), True, False), (
            cache.valid_path(shown), cache.known_failure(unread), cache.known_failure(earlier)))
        whole = {"format": texture_library.FORMAT, made._key(shown): entry(shown),
                 made._key(unread): entry(unread, failed=True)}
        self.assertEqual(whole, on_disk())
        with mock.patch.object(hostos, "write_json_atomic", side_effect=AssertionError("written twice")):
            again = texture_library.ThumbnailCache(size=65)
        newer = dict(whole, format=texture_library.FORMAT + 1)
        test_support.put(made.cache_dir, "manifest.json", json.dumps(newer))
        for held in (again, texture_library.ThumbnailCache(size=65)):    # open before it came, and after
            held.remember_failure(earlier, held.seen(earlier))
            held.save()
            self.assertEqual(newer, on_disk())

    def test_tp30_a_colours_picture_runs_top_to_bottom_for_every_interpolation(self):
        from amaze.core import gradient_library, material
        colours = [{"hex": "#ff0000"}, {"hex": "#00ff00"}, {"hex": "#0000ff"}]
        stored = material.banded_ramp(colours)
        curved = dict(stored, bases=["Linear"] * len(colours))
        last = gradient_library.THUMB_SIZE - 2

        def nearest(pixel) -> int:
            return max(range(3), key=lambda channel: (pixel.red(), pixel.green(), pixel.blue())[channel])
        for name, colors, ramp in (("a palette", colours, {}), ("a palette with a curve", colours, curved),
                                   ("a saved ramp", [], curved), ("a saved ramp of steps", [], stored)):
            image = gradient_library.paint_swatch(colors, ramp)
            found = [[nearest(image.pixelColor(x, y)) for x in (1, last)] for y in (1, last)]
            self.assertEqual([[0, 0], [2, 2]], found, "%s: the first colour is not along the top" % name)
        size, (white, green, blue) = gradient_library.THUMB_SIZE, ([1, 1, 1], [0, 0.8, 0.2], [0, 0.2, 1])
        for name, ramp, houdini in (    # keys in their places, each key's own interpolation
                ("Constant, uneven keys", {"keys": [0, 0.7, 0.9], "bases": ["Constant"] * 3},
                 lambda at: white if at < 0.7 else green if at < 0.9 else blue),
                ("Linear, then Constant", {"keys": [0, 0.5, 1], "bases": ["Linear", "Constant", "Linear"]},
                 lambda at: [w + (g - w) * at / 0.5 for w, g in zip(white, green)] if at < 0.5 else green)):
            image = gradient_library.paint_swatch(colours, dict(ramp, values=[white, green, blue]))
            off = [y for y in range(size) if max(abs(round(255 * want) - got) for want, got in zip(
                houdini((y + 0.5) / size), image.pixelColor(size // 2, y).getRgb()[:3])) > 2]
            self.assertEqual([], off, "%s: the rows where the picture is not Houdini's ramp" % name)
        if not HOUDINI:
            self.skipTest("the curved bases are drawn by Houdini's own ramp")
        from amaze.helpers import helpers    # the lookup the panel hands the Colors grid
        test_support.fixture_pane(self)
        four, keys = ([0.9, 0.1, 0.1], white, green, blue), [0.0, 0.2, 0.6, 1.0]
        for basis in ("CatmullRom", "MonotoneCubic", "Bezier", "BSpline", "Hermite", "Constant"):
            data = {"keys": keys, "values": four, "bases": [basis] * 4}
            ramp = helpers.data_to_ramp(data)
            image = gradient_library.paint_swatch(colours, data)
            off = [y for y in range(size) if max(
                abs(min(255, max(0, round(255 * want))) - got) for want, got in zip(
                    ramp.lookup((y + 0.5) / size), image.pixelColor(size // 2, y).getRgb()[:3])) > 2]
            self.assertEqual([], off, "%s: the rows where the picture is not Houdini's ramp" % basis)

    @needs_houdini
    def test_tp31_a_geometry_picture_shows_the_whole_geometry_in_its_middle(self):
        from amaze.render import thumbs
        prefs = test_support.fixture_prefs(self)
        prefs.geometry_shading_mode = "hiddenlineghost"    # no flipbook token: read as the default
        picture, shown, render = os.path.join(prefs.path, "cube.png"), [], hou.RopNode.render

        def rendering(rop, *args, **kwargs):
            shown.append(rop.parm("shadingmode").evalAsString())
            return render(rop, *args, **kwargs)
        with mock.patch.object(hou.RopNode, "render", rendering):
            self.assertTrue(thumbs.ThumbNailRenderer(prefs).create_thumb_geo_file(
                os.path.join(test_support.FILES_FIXTURE_DIR, "cube.bgeo"), picture, 96))
        self.assertEqual(["ghost"], shown, "not drawn in the default Hidden Line Ghost")
        image = QtGui.QImage(picture)
        ground = image.pixelColor(0, 0).rgb()
        lit = [(x, y) for y in range(96) for x in range(96) if image.pixelColor(x, y).rgb() != ground]
        self.assertTrue(lit, "the geometry picture shows nothing")
        xs, ys = [x for x, _y in lit], [y for _x, y in lit]
        middle = ((min(xs) + max(xs)) / 2.0, (min(ys) + max(ys)) / 2.0)
        span = max(max(xs) - min(xs), max(ys) - min(ys)) + 1
        self.assertTrue(abs(middle[0] - 47.5) <= 2 and abs(middle[1] - 47.5) <= 2 and span >= 80,
                        "the cube sits at %s, %d pixels across, in a 96 pixel picture" % (middle, span))

    def test_tp40_a_painted_tile_keeps_its_own_picture_after_a_row_above_is_removed(self):
        from amaze.core import code_library, grid_engine, matx_library, matx_sources
        from amaze.qml import pane as qml_pane
        model = code_library.CodeLibrary(preferences=test_support.fixture_prefs(self))
        code = {name: "print('%s')" % name for name in ("Alpha", "Brick", "Copper")}
        for name, text in code.items():
            model.add_asset(text, name, "Python", "", "")
        rows = {asset.name: row for row, asset in enumerate(model.assets) if asset.name in code}
        above = min(rows, key=rows.get)
        urls = {name: model.picture_for_view(row)["url"] for name, row in rows.items() if name != above}
        shown = qml_pane.TilePictures(types.SimpleNamespace(    # the pane's provider over this model
            gridModel=types.SimpleNamespace(sourceModel=lambda: model)))
        self.assertEqual(1, model.remove_rows([rows[above]]), "the snippet above was not deleted")
        for name, url in urls.items():    # what a tile below asks for at its next tile size
            asked = shown.picture(url.split(grid_engine.PAINTED + "/", 1)[1])
            self.assertEqual(code_library.paint_code_preview(code[name]), asked,
                             "%s's tile does not show its own code after %s was deleted" % (name, above))
        online = matx_library.MatxOnlineLibrary()    # two sources that list a material under one id
        self.addCleanup(matx_library.engine.shutdown)
        online._all = [matx_sources.MatxRecord(source=source, uid="Gold", title="Gold", kind="values")
                       for source in ("One", "Two")]
        online._apply_filter()
        self.assertEqual([0, 1], [online.row_of_key(online.tile_key(row)) for row in (0, 1)],
                         "a tile shows the picture of another source's material")

    def test_tp32_a_husk_starts_only_its_own_renderer(self):
        for renderer in ("Karma", "Octane", "Redshift"):
            job = husk_job.HuskJob(dict(batch(), renderer=renderer), self.dir, [])
            with mock.patch.dict(os.environ, {"REDSHIFT_LOCALDATAPATH": self.dir}):    # the open Houdini's
                env = job.environment()
            self.assertEqual(husk_job.local_data_path("Redshift"), env.get("REDSHIFT_LOCALDATAPATH"),
                             renderer)
            left_out = [other for other, files in husk_job.PLUGIN_FILES.items()
                        if files in env.get("HOUDINI_DSO_EXCLUDE_PATTERN", "")]
            self.assertEqual(sorted(set(husk_job.PLUGIN_FILES) - {renderer}), sorted(left_out), renderer)

    def test_tp44_a_tile_says_that_its_picture_renders_in_the_background_or_waits(self):
        from amaze.core import library
        test_support.reset_database_singletons()
        self.addCleanup(test_support.reset_database_singletons)
        model, jobs, seen, repainted = library.MaterialLibrary(
            preferences=test_support.fixture_prefs(self)), husk_job.Jobs(), {}, []
        self.addCleanup(jobs._tell_renders)    # after the last cancel: no tile renders
        ids = [model.tile_key(row) for row in range(4)]

        def shown() -> list:
            return [model.data(model.index(row, 0), model.RenderingRole) for row in range(4)]
        model.dataChanged.connect(lambda first, _last, roles=(): repainted.append(first.row())
                                  if model.RenderingRole in roles else None)
        first, second = (husk_job.HuskJob(batch(), test_support.scratch_dir("amaze_job_"), [
            (asset_id, "") for asset_id in some]) for some in (ids[:3], ids[3:]))
        with mock.patch.object(husk_job.HuskJob, "start"):    # its output is handed in below
            jobs.submit(first)
            jobs.submit(second)
            seen["asked for"] = shown()
            del repainted[:]
            first._handle("%s 1" % husk_job.DONE)
            seen["first done"], rows = shown(), sorted(repainted)
            jobs.forget(ids[1], 0)    # a capture, while husk renders it
            seen["captured"] = shown()
            first._handle("%s 2" % husk_job.DONE)
            seen["second done"] = shown()
            first._handle("%s 3" % husk_job.DONE)
            jobs._job_finished(first)
            seen["next job"] = shown()
            first._done.clear()
            jobs.submit(first)    # behind the second one
            jobs.cancel()
            seen["stopped"] = shown()
        now, waits = "rendering", "waiting"
        self.assertEqual({"asked for": [now, waits, waits, waits], "first done": ["", now, waits, waits],
                          "captured": ["", "", waits, waits], "second done": ["", "", now, waits],
                          "next job": ["", "", "", now], "stopped": [""] * 4}, seen)
        self.assertEqual([0, 1], rows, "the tiles repainted when the first picture was done")

    @needs_houdini
    def test_tp45_a_tile_says_that_its_picture_renders_inside_houdini_or_waits(self):
        from amaze.actions import files as files_actions, nodes as node_actions
        from amaze.core import file_library, renders
        from amaze.render import thumbs
        folder, seen = test_support.scratch_dir("amaze_shown_"), []
        self.addCleanup(shutil.rmtree, folder, True)
        for name in ("a.bgeo", "b.bgeo", "c.bgeo"):
            test_support.put(folder, name, b"geometry")
        grid = file_library.FileFiles(test_support.fixture_prefs(self))
        grid.set_folder(folder)
        test_support.listed(grid)
        setups = types.SimpleNamespace(
            preferences=None, rowCount=lambda: 4, takes_edits=lambda: True, repaint_tile=lambda row: None,
            assets=[types.SimpleNamespace(mat_id="tp45_%d" % row, renderer=kind, cop_net={})
                    for row, kind in enumerate(("SOP", "DOP", "COP", "SOP"))])

        def files() -> list:
            return [grid.data(grid.index(row, 0), grid.RenderingRole) for row in range(3)]

        def nodes() -> list:
            return [renders.tiles.state(asset.mat_id) for asset in setups.assets]

        def render(shown):    # Esc during the second render
            def made(*_args):
                seen.append(shown())
                if len(seen) == 2:
                    raise hou.OperationInterrupted()
                return False
            return made
        now, waits = "rendering", "waiting"
        for shown, method, run, expected in (
                (files, "create_thumb_geo_file", lambda: files_actions.render_geo_misses(
                    grid, [(row, grid._full_path(row)) for row in range(3)]),
                 [[now, waits, waits], ["", now, waits], [""] * 3]),
                (nodes, "render_network_thumbnail", lambda: node_actions.render_thumbnails(setups, [0, 2, 1, 3]),
                 [[now, "", waits, waits], ["", "", now, waits], [""] * 4])):
            del seen[:]
            with self.subTest(method), test_support.captured_log(), mock.patch.object(
                    thumbs.ThumbNailRenderer, method, side_effect=render(shown)):
                run()
                self.assertEqual(expected, seen + [shown()], "(during each render, then after the Esc)")


if __name__ == "__main__":
    unittest.main()
