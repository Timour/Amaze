"""File section: one test per requirement in docs/requirements/file-section.md."""

import contextlib
import json
import os
import shutil
import stat
import sys
import threading
import time
import types
import unittest
import urllib.parse
import uuid
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6 import QtCore, QtGui, QtWidgets  # noqa: E402

_app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])

import amaze  # noqa: E402
from amaze import amazetheme, messages  # noqa: E402
from amaze.conversion import pictures  # noqa: E402
from amaze.conversion.pictures import file_to_tile  # noqa: E402
from amaze.core import category, documents, file_library, file_moves, folders, grid_columns  # noqa: E402
from amaze.core import grid_engine, guard  # noqa: E402
from amaze.core import image_preview, locations, notes, texture_library, tile_icons, users  # noqa: E402
from amaze.helpers import hostos  # noqa: E402
from amaze.prefs import persistence, prefs as prefs_mod  # noqa: E402
from amaze.tests import test_support  # noqa: E402

try:    # without Houdini the tests that need it skip
    import hou
    import numpy
    import OpenImageIO as oiio
    import soptoolutils
    from amaze.actions import files as files_actions
    from amaze.core import captures, debug, scene_captures
    from amaze.helpers import helpers
    from amaze.pane import drag_session, drop_placement, files as pane_files, loading
    from amaze.render import nodes
    from amaze.sections import file as file_section
except ImportError:
    hou = None

CUBE = os.path.join(test_support.FILES_FIXTURE_DIR, "cube.bgeo")
GEOMETRY_ADDED = (".vdb", ".off", ".pdb", ".poly", ".bpoly")    # FI-32's endings
PICTURES_ADDED = (".psb", ".sgi", ".rgb", ".cin", ".kdk", ".rla", ".rlb", ".tif3", ".tif16", ".pic.gz",
                  ".vst", ".dds", ".pgm")


def _tree(root: str) -> dict:
    """Every folder and file under `root`, a file with its bytes and its modified time."""
    found = {}
    for here, dirs, files in os.walk(root):
        for name in dirs:
            found[os.path.relpath(os.path.join(here, name), root) + "/"] = None
        for name in files:
            path = os.path.join(here, name)
            with open(path, "rb") as handle:
                found[os.path.relpath(path, root)] = (handle.read(), os.stat(path).st_mtime_ns)
    return found


def _counts(model, timeout=10.0) -> list:
    """Every sidebar row's count, once no walk is queued or running."""
    deadline = time.monotonic() + timeout
    while True:
        counts = [model.index(row, 0).data(category.SIDEBAR_COUNT_ROLE) for row in range(model.rowCount())]
        if not getattr(model, "_walking", None) and None not in counts:
            return counts
        if time.monotonic() > deadline:
            raise AssertionError("the counts never landed: %s" % counts)
        _app.processEvents()
        time.sleep(0.002)


class _MarkedHidden:
    """A listed entry carrying Windows' hidden attribute, for a system whose listing has none."""

    def __init__(self, entry) -> None:
        self._entry, self.name, self.path = entry, entry.name, entry.path

    def is_dir(self, follow_symlinks=True) -> bool:
        return self._entry.is_dir(follow_symlinks=follow_symlinks)

    def is_file(self, follow_symlinks=True) -> bool:
        return self._entry.is_file(follow_symlinks=follow_symlinks)

    def is_symlink(self) -> bool:
        return self._entry.is_symlink()

    def stat(self, follow_symlinks=True):
        found = self._entry.stat(follow_symlinks=follow_symlinks)
        if follow_symlinks:
            return found
        return types.SimpleNamespace(st_mode=found.st_mode, st_file_attributes=stat.FILE_ATTRIBUTE_HIDDEN)


class _Listing(list):
    """A folder's entries, used as `os.scandir`'s answer is: in a `with`, then iterated."""

    def __enter__(self):
        return self

    def __exit__(self, *_exc) -> bool:
        return False


def _hidden_by_windows(paths):
    """(an `os.scandir`, a patch to list under) that list `paths` as hidden by Windows."""
    if hostos.is_windows():    # the real attribute, read from the real listing
        for path in paths:
            assert hostos._add_attributes(path, hostos._HIDDEN), "premise: %s was not marked hidden" % path
        return os.scandir, contextlib.nullcontext()
    names, scandir = {os.path.basename(path) for path in paths}, os.scandir

    def listing(path):
        with scandir(path) as found:
            return _Listing(_MarkedHidden(entry) if entry.name in names else entry for entry in found)
    return listing, mock.patch.object(hostos, "_LISTING_HAS_ATTRIBUTES", True)


class _Folders(unittest.TestCase):
    """The user's folders `a`, `b` and `c` under one scratch root, real preferences over a library."""

    def setUp(self):
        self.root = test_support.scratch_dir("amaze_fi_")
        self.addCleanup(shutil.rmtree, self.root, True)
        self.a, self.b, self.c = (os.path.join(self.root, name) for name in "abc")
        for relative, text in (("a/top.png", "png"), ("a/notes.txt", "notes"), ("a/shot.hip", "hip"),
                               ("a/.hidden", "hidden"), ("a/sub/buried.txt", "buried"),
                               ("b/plate.exr", "exr"), ("c/", "")):
            test_support.put(self.root, relative, text) if text else os.makedirs(self.at(relative))
        shutil.copy(CUBE, self.a)
        self.prefs = test_support.fixture_prefs(self)

    def at(self, *parts) -> str:
        return os.path.join(self.root, *parts)

    def key(self, path: str) -> str:
        return hostos.canonical_path_key(path).rstrip("/") + "/"


class TheUsersFilesAreSafeTest(_Folders):

    def test_fi01_browsing_and_every_location_change_leave_the_users_files_as_they_were(self):
        before = _tree(self.root)
        sidebar, grid = file_library.FileFolders(self.prefs), file_library.FileFiles(self.prefs)
        for path in (self.a, self.b):
            self.assertTrue(sidebar.add_folder(self.key(path)))
        grid.set_folder(self.a)
        grid.set_folder(self.b)
        self.assertEqual(6, sum(_counts(sidebar)), "premise: the locations were not counted")    # a: 4 + sub
        sidebar.sort_folders()
        sidebar.commit_order()
        self.assertGreaterEqual(sidebar.relocate_folder(sidebar.row_of(self.key(self.b)), self.c), 0)
        self.assertTrue(sidebar.remove_folder(sidebar.row_of(self.key(self.a))))
        self.assertEqual(before, _tree(self.root))

    @unittest.skipUnless(hou, "Houdini is not loaded")
    def test_fi02_new_folder_and_save_scene_never_write_over_anything(self):
        scene = "shot" + scene_captures.scene_extension()
        test_support.put(self.a, scene, "a scene of the user's")
        before, path = _tree(self.root), hou.hipFile.path()
        taken = messages.NEW_FOLDER_TAKEN % ("sub", self.a)
        self.assertEqual(taken, file_library.make_folder(self.a, "sub"))
        self.assertEqual(messages.SAVE_SCENE_TAKEN % (scene, self.a), files_actions.save_scene_as(self.a, scene))
        self.assertEqual(messages.SAVE_SCENE_TAKEN % (scene, self.a), files_actions.save_scene_as(self.a, "shot"))
        with mock.patch.object(hostos, "is_windows", return_value=False):    # FI-81 has Windows' answer
            for name in ("x/y", "x" + os.sep + "y"):
                self.assertEqual(messages.NEW_NAME_HAS_A_SLASH % name, file_library.make_folder(self.a, name))
                self.assertEqual(messages.NEW_NAME_HAS_A_SLASH % name, files_actions.save_scene_as(self.a, name))
        with mock.patch.object(os.path, "lexists", return_value=False):    # taken a moment ago
            self.assertEqual(taken, file_library.make_folder(self.a, "sub"))
            self.assertIn(scene, files_actions.save_scene_as(self.a, "shot"))
        self.assertEqual((before, path), (_tree(self.root), hou.hipFile.path()))

    @unittest.skipUnless(hou, "Houdini is not loaded")
    def test_fi81_on_windows_a_name_windows_does_not_take_is_refused_and_nothing_is_made(self):
        before, path = _tree(self.root), hou.hipFile.path()
        for mark in '\\/:*?"<>|':
            name = "take%s1" % mark
            with self.subTest(name), mock.patch.object(hostos, "is_windows", return_value=True):
                refused = 'A name on Windows cannot hold any of these: \\ / : * ? " < > |'
                self.assertEqual((refused, refused), (file_library.make_folder(self.a, name),
                                                      files_actions.save_scene_as(self.a, name)))
        self.assertEqual((before, path), (_tree(self.root), hou.hipFile.path()))
        for windows, name in ((True, "take 1"), (False, 'take:*?"<>|1')):
            with mock.patch.object(hostos, "is_windows", return_value=windows):
                self.assertEqual("", file_library.new_name_refusal(name))


@unittest.skipUnless(hou, "Houdini is not loaded")
class TheOpenSceneIsSafeTest(_Folders):

    def setUp(self):
        super().setUp()
        self.addCleanup(hou.hipFile.clear, suppress_save_prompt=True)
        self.node = hou.node("/obj").createNode("geo", "fi_scene")

    def test_fi10_opening_a_scene_asks_houdinis_own_save_prompt_first(self):
        pane = types.SimpleNamespace(files=types.SimpleNamespace(hip_path_for=lambda index: self.at("a", "shot.hip")))
        with mock.patch.object(hou.hipFile, "load") as load:
            file_section.FileSection(pane).open_hip_scene(object())
        self.assertEqual(False, load.call_args.kwargs.get("suppress_save_prompt"))

    def test_fi11_save_scene_saves_the_scene_whole_as_the_open_one_and_a_failure_says_why(self):
        extension = scene_captures.scene_extension()
        for typed, saved in (("take1", "take1" + extension), ("take2" + extension, "take2" + extension),
                             ("take3.hip", "take3" + extension)):
            with self.subTest(typed):
                self.assertEqual("", files_actions.save_scene_as(self.b, typed))
                path = os.path.join(self.b, saved)
                self.assertEqual(self.key(path).rstrip("/"), hostos.canonical_path_key(hou.hipFile.path()))
                self.assertIn(self.node.path(), [n.path() for n in hou.hipFile.collisionNodesIfMerged(path)])
        before, listed = hou.hipFile.path(), sorted(os.listdir(self.b))
        blocked = self.at("b", "plate.exr")    # a file, so no folder can be made under it
        self.assertTrue(files_actions.save_scene_as(blocked, "take4").startswith(
            messages.SAVE_SCENE_FAILED.split("%s")[0]))
        with mock.patch.object(hou.hipFile, "save", side_effect=hou.OperationFailed("the disk is full")):
            self.assertIn("the disk is full", files_actions.save_scene_as(self.b, "take5"))
        self.assertEqual((before, listed), (hou.hipFile.path(), sorted(os.listdir(self.b))))


class LocationsTest(_Folders):

    def test_fi28_removing_a_location_leaves_one_whose_path_starts_the_same(self):
        near = self.at("a2")
        os.makedirs(near)
        a, a2 = self.key(self.a), self.key(near)
        for path, color in ((a, "#111111"), (a2, "#222222")):
            self.assertTrue(locations.set_record(self.prefs, path, {"registered": True, "color": color}))
        self.prefs.remove_file_folder(a)
        self.assertEqual(({}, "#222222"), (locations.record(self.prefs, a),
                                           locations.record(self.prefs, a2).get("color")))

    def test_fi20_a_location_lists_its_own_files_and_folders_but_hidden_ones_by_their_kind(self):
        os.makedirs(self.at("a", ".cache"))
        hidden = [test_support.put(self.a, name, "hidden by Windows")
                  for name in ("desktop.ini", "Thumbs.db", hostos.WINDOWS_FOLDER_ICON)]
        hidden.append(self.at("a", "My Music"))    # as Documents' hidden junctions
        os.makedirs(hidden[-1])
        scandir, marked = _hidden_by_windows(hidden)
        grid, sidebar = file_library.FileFiles(self.prefs), file_library.FileFolders(self.prefs)
        read_on_main, shown = [], []

        def noted(path):
            if path in (self.a, self.b):
                read_on_main.append(threading.current_thread() is threading.main_thread())
            return scandir(path)
        grid.modelReset.connect(lambda: shown.append(
            [grid.index(row, 0).data() for row in range(grid.rowCount())]))
        with mock.patch.object(os, "scandir", noted), marked:
            grid.set_folder(self.b)
            grid.set_folder(self.a)    # the first is left before its files are listed
            self.assertTrue(test_support.pump_until(
                lambda: not grid.reading() and len(read_on_main) == 2, 5.0), "never listed")
            self.assertTrue(sidebar.add_folder(self.key(self.a)))
            counted = (_counts(sidebar)[-1], sidebar.child_keys(self.key(self.a)))
        self.assertEqual([False, False], read_on_main, "a folder read on Houdini's main thread")
        self.assertNotIn(["plate.exr"], shown, "the files of a folder that was left were shown")
        listed = {grid.index(row, 0).data(): grid.index(row, 0).data(grid.KindRole)
                  for row in range(grid.rowCount())}
        self.assertEqual({"cube.bgeo": locations.KIND_GEO, "notes.txt": locations.KIND_OTHER,
                          "shot.hip": locations.KIND_HIP, "sub": locations.KIND_FOLDER,
                          "top.png": locations.KIND_IMAGE}, listed)
        self.assertEqual((5, [self.key(self.a) + "sub"]), counted,
                         "(the sidebar's count of a, its subfolders) took in a hidden entry")

    def test_fi32_more_formats_houdini_reads_are_geometry_and_image_files(self):
        kinds = [file_library.kind_for("plate" + ending) for ending in GEOMETRY_ADDED + PICTURES_ADDED]
        self.assertEqual([locations.KIND_GEO] * 5 + [locations.KIND_IMAGE] * 13, kinds)

    def test_fi33_a_file_with_no_picture_shows_its_kinds_generic_file_icon(self):
        icons = {"cloud.vdb": "face_vdb", "box.off": "face_mesh", "box.poly": "face_mesh",
                 "box.bpoly": "face_mesh", "atoms.pdb": "face_pdb", "sim.bgeo.sc": "face_sc",
                 "sim.bgeo.gz": "face_sc", "box.obj": "face_file", "plate.tex": "face_tex"}
        for name in icons:
            test_support.put(self.root, "c/" + name, "geometry")
        grid = file_library.FileFiles(self.prefs)
        grid.set_folder(self.c)
        test_support.listed(grid)
        for system_icons in (True, False):    # a `.tex` shows its own icon either way
            self.prefs.system_file_icons = system_icons
            self.assertEqual(icons, {grid.index(row, 0).data(): grid.picture_for_view(row)["art"]
                                     for row in range(grid.rowCount())}, "system icons: %s" % system_icons)
        self.assertEqual({"face_image"}, {file_library.FACE_ART[ending] for ending in PICTURES_ADDED})
        for art in set(icons.values()) | {"face_image"}:
            self.assertTrue(os.path.isfile(amaze.package_file("ui", art + ".svg")), art)

    def test_fi45_a_scene_with_no_capture_shows_the_spiral_light_while_it_is_open(self):
        test_support.put(self.root, "c/shot.hip", "hip")
        grid, opened, repainted = file_library.FileFiles(self.prefs), [""], []
        grid.open_scene = lambda: opened[0]
        grid.set_folder(self.c)
        test_support.listed(grid)
        grid.dataChanged.connect(lambda _top, _bottom, roles: repainted.append(grid.PictureRole in roles))
        arts = [grid.picture_for_view(0)["art"]]
        opened[0] = hostos.canonical_path_key(self.at("c", "shot.hip"))
        grid.open_scene_changed()    # Houdini opened it
        arts.append(grid.picture_for_view(0)["art"])
        self.assertEqual((["icon_hip", "icon_hip_open"], [True]), (arts, repainted),
                         "(the spiral not open, then open; its picture repainted when the scene opened)")
        for art in arts:
            self.assertTrue(os.path.isfile(amaze.package_file("ui", art + ".svg")), art)

    @unittest.skipUnless(hou, "Houdini is not loaded")
    def test_fi34_no_render_starts_for_a_cache_file(self):
        grid = file_library.FileFiles(self.prefs)
        misses = [(row, os.path.join(self.c, "sim.0001" + ending))
                  for row, ending in enumerate((".bgeo.sc", ".bgeo.gz", ".vdb"))]
        with mock.patch.object(files_actions.thumbs, "ThumbNailRenderer") as renderer:
            files_actions.render_geo_misses(grid, misses)
        renderer.assert_not_called()

    def test_fi48_render_image_on_a_usd_file_goes_to_husk_and_keeps_its_picture_until_then(self):
        usd = test_support.put(self.a, "chair.usda", '#usda 1.0\ndef Xform "chair" {}\n')
        grid = file_library.FileFiles(self.prefs)
        grid.set_folder(self.a)
        test_support.listed(grid)
        rows = {os.path.basename(grid._full_path(row)): row for row in range(grid.rowCount())}
        cube = grid._full_path(rows["cube.bgeo"])
        asked, viewport = [], []
        grid.render_geo = lambda misses: viewport.append([full for _row, full in misses])
        grid.render_usd = lambda paths: asked.append(list(paths)) or "told"
        cache = grid.geo_cache()
        said = grid.rerender_thumbnails([rows["chair.usda"], rows["cube.bgeo"]])
        self.assertEqual(("told", [[grid._full_path(rows["chair.usda"])]], [[cube]]), (said, asked, viewport),
                         "(what it says, sent to husk, sent to the viewport render)")
        started = []
        with mock.patch.object(files_actions.preview, "ocio_from_viewer", lambda: None), \
                mock.patch.object(files_actions.thumbs.ThumbNailRenderer, "render_usd_file",
                                  lambda *args: started.append(args) or True):
            unseen = files_actions.render_usd_files(grid, [usd])
            with mock.patch.object(files_actions.preview, "ocio_from_viewer", lambda: {"display": "d"}):
                seen = files_actions.render_usd_files(grid, [usd])
        self.assertEqual((messages.NO_SCENE_VIEWER_FOR_THUMBNAIL, "", 1), (unseen, seen, len(started)))
        put = started[0][4]    # how husk's picture comes in: over the one the cache holds

        def painted(path) -> bool:
            image = QtGui.QImage(8, 8, QtGui.QImage.Format.Format_RGB32)
            image.fill(QtGui.QColor("orange"))
            return image.save(path, "PNG")
        self.assertTrue(put(started[0][3], painted), "husk's picture was not put in the cache")
        self.assertEqual(cache.png_path(usd), cache.valid_path(usd))

    @unittest.skipUnless(hou, "Houdini is not loaded")
    def test_fi50_render_image_keeps_the_picture_a_file_has_until_the_new_one_is_in(self):
        from amaze.core import thumbnails

        def painted(path) -> bool:
            image = QtGui.QImage(8, 8, QtGui.QImage.Format.Format_RGB32)
            image.fill(QtGui.QColor("orange"))
            return image.save(path, "PNG")
        self.assertTrue(painted(self.at("a", "plate.png")))
        grid = file_library.FileFiles(self.prefs)
        grid.set_folder(self.a)
        test_support.listed(grid)
        plate, cube = (test_support.file_row(grid, self.at("a", name)) for name in ("plate.png", "cube.bgeo"))
        self.assertTrue(test_support.pump_until(lambda: grid.picture_for_view(plate)["url"]),
                        "premise: the image has no picture")
        images, renders = grid._get_image_cache(), grid.geo_cache()
        image, geometry = grid._full_path(plate), grid._full_path(cube)
        self.assertTrue(painted(renders.png_path(geometry)) and renders.record_png(
            geometry, renders.png_path(geometry), renders.seen(geometry)))

        def kept() -> tuple:    # (the image's picture, the geometry's): in the cache and on the tile
            return tuple(bool(cache.valid_path(path) and not cache.known_failure(path)
                              and grid.picture_for_view(row)["url"])
                         for cache, path, row in ((images, image, plate), (renders, geometry, cube)))
        self.assertEqual((True, True), kept(), "premise: a file has no picture")
        grid.render_geo = lambda misses: None    # Esc before the pass reaches the file
        grid.rerender_thumbnails([plate, cube])
        self.assertTrue(thumbnails.engine.is_pending(grid._row_specs[plate][0]), "premise: no conversion waits")
        grid.cancel_conversions()    # Cancel while the conversion waits
        self.assertEqual((True, True), kept(), "a Render Image that was stopped took the picture")
        grid.render_geo = lambda misses: files_actions.render_geo_misses(grid, misses)
        with mock.patch.object(file_to_tile, "convert_image", lambda *args, **named: (None, False)), \
                mock.patch.object(files_actions.thumbs, "ThumbNailRenderer") as renderer:
            renderer.return_value.create_thumb_geo_file.return_value = False
            grid.rerender_thumbnails([plate, cube])
            self.assertTrue(test_support.pump_until(lambda: not grid.converting()), "the conversion never ended")
        renderer.return_value.create_thumb_geo_file.assert_called_once()
        self.assertEqual((True, True), kept(), "a Render Image that failed took the picture")
        grid.refresh_current_folder()
        test_support.listed(grid)
        plate, cube = (test_support.file_row(grid, path) for path in (image, geometry))
        self.assertEqual((True, True), kept(), "the picture was gone on the next visit")

    def pictures_made(self, during=lambda path: None):
        """Converter and geometry render replaced: `during(path)` runs mid-work, a `part.*` file fails."""
        made = []

        def picture(path):    # an image, or None for a file named `part.*`
            made.append(os.path.basename(path))
            during(path)
            image = QtGui.QImage(8, 8, QtGui.QImage.Format.Format_RGB32)
            image.fill(QtGui.QColor("orange"))
            return None if os.path.basename(path).startswith("part") else image

        def convert(path, *_args, **_named) -> tuple:
            return picture(path), False

        def render(path, png, _size) -> bool:
            image = picture(path)
            return image is not None and image.save(png, "PNG")
        for patch in (mock.patch.object(file_to_tile, "convert_image", convert),
                      mock.patch.object(files_actions.thumbs, "ThumbNailRenderer")):
            renderer = patch.start()
            self.addCleanup(patch.stop)
        renderer.return_value.create_thumb_geo_file.side_effect = render
        return made

    def shown(self, grid, folder: str) -> dict:
        """`grid` showing `folder`, its pictures made: name -> (has a picture, marked unreadable)."""
        grid.render_geo = lambda misses: files_actions.render_geo_misses(grid, misses)
        grid.set_folder(folder)
        test_support.listed(grid)
        self.assertTrue(test_support.pump_until(lambda: not grid.converting()), "the conversion never ended")
        caches = {locations.KIND_IMAGE: grid._get_image_cache(), locations.KIND_GEO: grid.geo_cache()}
        return {os.path.basename(path): (bool(cache.valid_path(path)), cache.known_failure(path))
                for path, cache in ((grid._full_path(row), caches.get(grid.kind(row)))
                                    for row in range(grid.rowCount())) if cache}

    @unittest.skipUnless(hou, "Houdini is not loaded")
    def test_fi51_a_file_changed_while_its_picture_is_made_is_pictured_again(self):
        for name in ("whole.bgeo", "part.bgeo"):
            shutil.copy(CUBE, self.at("c", name))
        for name in ("whole.png", "part.png"):
            test_support.put(self.c, name, "the first half")
        changing = [True]

        def written_on(path) -> None:    # the other program ends its write while Amaze reads the file
            if changing[0]:
                with open(path, "ab") as handle:
                    handle.write(b" and the rest")
        made = self.pictures_made(written_on)
        grid = file_library.FileFiles(self.prefs)
        self.assertEqual(dict.fromkeys(("part.bgeo", "part.png", "whole.bgeo", "whole.png"), (False, False)),
                         self.shown(grid, self.c), "(has a picture, marked unreadable) of a file changed since")
        changing[0] = False
        del made[:]
        self.assertEqual({"part.bgeo": (False, True), "part.png": (False, True),
                          "whole.bgeo": (True, False), "whole.png": (True, False)}, self.shown(grid, self.c))
        self.assertEqual(["part.bgeo", "part.png", "whole.bgeo", "whole.png"], sorted(made),
                         "the files made again on the next visit")

    @unittest.skipUnless(hou, "Houdini is not loaded")
    def test_fi52_a_folder_pictured_in_one_pane_is_not_pictured_again_in_another(self):
        made = self.pictures_made()
        first, second = (file_library.FileFiles(self.prefs) for _pane in range(2))
        for grid in (first, second):
            self.assertEqual({}, self.shown(grid, self.c), "premise: the folder is not empty")
        for name in ("whole.bgeo", "part.bgeo"):
            shutil.copy(CUBE, self.at("c", name))
        for name in ("whole.png", "part.png"):
            test_support.put(self.c, name, "a picture")
        pictured = self.shown(first, self.c)
        self.assertEqual({"part.bgeo": (False, True), "part.png": (False, True),
                          "whole.bgeo": (True, False), "whole.png": (True, False)}, pictured)
        once = sorted(made)
        self.assertEqual((pictured, once), (self.shown(second, self.c), sorted(made)),
                         "(the second pane's pictures, every picture made)")

    @unittest.skipUnless(hou, "Houdini is not loaded")
    def test_fi53_delete_cache_pictures_the_folder_shown_again_in_every_pane(self):
        from amaze.dialogs import prefs_window
        made = self.pictures_made()
        shutil.copy(CUBE, self.at("c", "whole.bgeo"))
        test_support.put(self.c, "whole.png", "a picture")
        panes = [file_library.FileFiles(self.prefs) for _pane in range(2)]

        def pictured() -> list:    # per pane: each file with a picture on its tile
            return [sorted(os.path.basename(grid._full_path(row)) for row in range(grid.rowCount())
                           if grid.picture_for_view(row)["url"]) for grid in panes]
        for grid in panes:
            self.shown(grid, self.c)
        self.assertEqual([["whole.bgeo", "whole.png"]] * 2, pictured(), "premise: a file has no picture")
        del made[:]
        confirmed = types.SimpleNamespace(displayConfirmation=lambda *_args, **_named: True)
        with mock.patch.object(hou, "ui", confirmed, create=True):
            prefs_window.AmazePrefsState.deleteCache(None)    # the slot reads nothing of its window
        for grid in panes:
            test_support.listed(grid)
        test_support.pump_until(lambda: pictured() == [["whole.bgeo", "whole.png"]] * 2, timeout=5.0)
        self.assertEqual(([["whole.bgeo", "whole.png"]] * 2, ["whole.bgeo", "whole.png"]),
                         (pictured(), sorted(set(made))),
                         "(the files with a picture per pane after Delete Cache, the pictures made again)")

    @unittest.skipUnless(hou, "Houdini is not loaded")
    def test_fi54_a_pane_closed_or_a_quit_while_images_convert_keeps_the_pictures_made(self):
        from amaze.core import thumbnails
        held = threading.Event()    # `slow.png` converts until the test ends
        self.pictures_made(lambda path: os.path.basename(path) == "slow.png" and held.wait(30))
        for folder in (self.b, self.c):
            for name in ("quick.png", "slow.png"):
                test_support.put(folder, name, "a picture")
        pane = test_support.fixture_pane(self)
        self.addCleanup(held.set)    # first, so the workers a cleanup stops can end

        def converting(grid, folder: str) -> tuple:
            """`grid` on `folder` once `quick.png` has its picture: (its path, `slow.png`'s key)."""
            grid.set_folder(folder)
            quick, slow = (test_support.file_row(test_support.listed(grid), os.path.join(folder, name))
                           for name in ("quick.png", "slow.png"))
            self.assertTrue(test_support.pump_until(lambda: grid.picture_for_view(quick)["url"]),
                            "premise: the first image got no picture")
            self.assertTrue(grid.converting(), "premise: the batch has ended")
            return grid._full_path(quick), grid._row_specs[slow][0]

        def recorded(path: str) -> bool:    # as the next visit reads it: from the manifest on disk
            return bool(texture_library.ThumbnailCache(self.prefs.rendersize).valid_path(path))
        other = file_library.FileFiles(self.prefs)    # another pane's list, open when Houdini quits
        (closed, waiting), (quit_on, _key) = converting(pane.file_files_model, self.c), converting(other, self.b)
        self.assertEqual((False, False), (recorded(closed), recorded(quit_on)), "premise: saved mid-batch")
        pane.deleteLater()
        QtWidgets.QApplication.sendPostedEvents(None, QtCore.QEvent.Type.DeferredDelete)
        self.assertEqual((True, False), (recorded(closed), thumbnails.engine.is_pending(waiting)),
                         "(the closed pane's picture is recorded, its other conversion still waits)")
        texture_library.save_live_caches()    # what Houdini's quit runs
        self.assertTrue(recorded(quit_on), "a picture made before the quit was not recorded")

    @unittest.skipUnless(hou, "Houdini is not loaded")
    def test_fi55_a_folder_listed_again_during_its_geometry_pass_renders_each_file_once(self):
        names = ["one.bgeo", "three.bgeo", "two.bgeo"]
        for name in names:
            shutil.copy(CUBE, self.at("c", name))
        grid, again = file_library.FileFiles(self.prefs), []

        def listed_again(path) -> None:    # as a move ending while the first file renders
            if not again:
                again.append(grid.refresh_current_folder())
                grid._listing.wait(5000)    # its answer waits for the pass's next look at the events
        made = self.pictures_made(listed_again)
        pictured = self.shown(grid, self.c)
        self.assertEqual((names, dict.fromkeys(names, (True, False)), [None]), (sorted(made), pictured, again),
                         "(every render started, (has a picture, marked unreadable) per file, listed again once)")

    def test_fi21_one_id_for_every_user_its_folders_name_and_each_users_own_colour_and_place(self):
        second = prefs_mod.Prefs()
        second.dir, second.path = self.prefs.dir, test_support.scratch_dir("amaze_fi_second_")
        self.addCleanup(shutil.rmtree, second.path, True)
        second.library_user = users.create(self.prefs, "Second")
        a, b = self.key(self.a), self.key(self.b)
        for prefs, order in ((self.prefs, (a, b)), (second, (b, a))):
            sidebar = file_library.FileFolders(prefs)
            for path in order:
                self.assertTrue(sidebar.add_folder(path))
        self.assertEqual(locations.location_id(self.prefs, a), locations.location_id(second, a))
        held = locations._files(self.prefs)    # a name stored before 2.34: the folder's own is shown
        held.put_mine(locations.LOCATIONS, locations.LOC_PREFIX + locations.location_id(self.prefs, a),
                      {"registered": True, "name": "Shots"})
        self.prefs.set_file_folder_color(a, "#123456")
        sidebar = file_library.FileFolders(self.prefs)
        self.assertEqual(([a, b], {"registered": True, "color": "#123456"}, "a"),
                         (self.prefs.file_folders, locations.record(self.prefs, a), sidebar.index_of(a).data()))
        self.assertEqual(([b, a], [{"registered": True}] * 2),
                         (second.file_folders, [locations.record(second, path) for path in (a, b)]))
        ident = locations.file_ident(self.prefs, self.at("a", "notes.txt"))
        self.assertTrue(notes.set_note(self.prefs, notes.note_key("file", ident),
                                       [{"t": "text", "text": "the first user's"}]))
        self.assertTrue(locations.register(second, self.root))    # a location around it
        self.assertEqual(ident, locations.file_ident(second, self.at("a", "notes.txt")))
        self.assertTrue(notes.has_note(second, notes.note_key("file", ident)))

    def test_fi22_locate_keeps_the_locations_id_and_data_and_refuses_a_location(self):
        sidebar = file_library.FileFolders(self.prefs)
        for path in (self.a, self.b):
            sidebar.add_folder(self.key(path))
        a = self.key(self.a)
        self.assertTrue(locations.set_favourites(self.prefs, {a + "notes.txt": True}))
        lid = locations.location_id(self.prefs, a)
        self.assertEqual(folders.ALREADY_A_LOCATION, sidebar.relocate_folder(sidebar.row_of(a), self.b))
        self.assertEqual(1, sidebar.relocate_folder(sidebar.row_of(a), self.c))
        c = self.key(self.c)
        self.assertEqual(lid, locations.location_id(self.prefs, c))
        self.assertIn(c + "notes.txt", self.prefs.file_favorites)

        sidebar.add_folder(self.key(self.at("c", "sub")))
        theirs = [self.key(self.at(*parts)) for parts in (("d",), ("e", "sub"))]    # another user's
        for path in theirs + [self.at("c", "sub")]:
            os.makedirs(path)
        self.locations_of_another_user(theirs)
        before = (self.prefs.file_folders, self.paths_on_disk())
        for name in "de":    # another user's location, and a folder where `sub` inside it would meet one
            self.assertEqual((folders.ALREADY_A_LOCATION, before), (
                sidebar.relocate_folder(sidebar.row_of(c), self.at(name)),
                (self.prefs.file_folders, self.paths_on_disk())), "Locate at %s: its answer, the locations" % name)
        said, pane = [], types.SimpleNamespace(sidebar=types.SimpleNamespace(show_row=lambda index: None))
        for picked in (self.at("c", "sub"), self.at("d")):    # this user's location, then another user's
            ui = types.SimpleNamespace(selectFile=lambda picked=picked, **k: picked,
                                       displayMessage=lambda text, **k: said.append(text))
            with mock.patch.object(hou, "ui", ui, create=True):
                pane_files.Files(pane).locate_folder(sidebar, sidebar.row_of(c))
        self.assertEqual([messages.LOCATION_ALREADY_ADDED, messages.LOCATION_OF_ANOTHER_USER], said)

    def locations_of_another_user(self, paths) -> None:
        """`paths` made locations of another user, in a session this one has not read."""
        other = documents.Library(self.prefs.dir, "u-other").document(locations.FILES)
        for path in paths:
            lid = locations.location_id(self.prefs, path) or uuid.uuid4().hex
            other.put(locations.PATHS, lid, {"path": hostos.storage_path_key(path)})
            other.put_mine(locations.LOCATIONS, locations.LOC_PREFIX + lid, {"registered": True})
        self.assertTrue(other.save())

    def paths_on_disk(self) -> list:
        """The path of every location id in the library's file."""
        table = guard.Guard(self.prefs.dir).read(locations.FILES).document[locations.PATHS]
        return sorted(row["path"] for row in table.values())

    @unittest.skipUnless(hou, "Houdini is not loaded")
    def test_fi23_removing_a_location_asks_first_then_sweeps_its_tile_pictures_and_keeps_captures(self):
        sidebar = file_library.FileFolders(self.prefs)
        beside = test_support.put(self.root, "a2/top.png", "png")    # no location's: a name starting as `a`'s
        for path in (self.a, self.at("a", "sub")):    # `a/sub` stays: it covers its own file
            sidebar.add_folder(self.key(path))
        files = (self.at("a", "top.png"), beside, self.at("a", "sub", "buried.txt"))
        cache = texture_library.ThumbnailCache(64)
        for path in files:
            test_support.write_text(cache.png_path(path), "picture")
            self.assertTrue(cache.record_png(path, cache.png_path(path), cache.seen(path)),
                            "premise: no picture was cached")
        cache.save()
        capture = captures.file_path(self.prefs, captures.file_key(self.prefs, self.at("a", "shot.hip")))
        test_support.write_text(capture, "capture")

        def cached() -> list:
            """Per file: its picture is in the cache folder, and the manifest on disk lists it."""
            with open(cache.manifest_path, encoding="utf-8") as handle:
                manifest = json.load(handle)
            return [(os.path.exists(cache.png_path(path)), cache._key(path) in manifest) for path in files]
        row = sidebar.row_of(self.key(self.a))
        pane = types.SimpleNamespace(file_folders_model=sidebar, sidebar=types.SimpleNamespace(
            rows=lambda: [sidebar.index(row, 0)]))
        asked = []
        for answer, removed, pictures in ((1, [], [(True, True)] * 3),
                                          (0, [self.key(self.a)], [(False, False), (True, True), (True, True)])):
            ui = types.SimpleNamespace(displayMessage=lambda text, **k: asked.append(text) or answer)
            with mock.patch.object(hou, "ui", ui, create=True):
                self.assertEqual(removed, pane_files.Files(pane).remove_locations())
            self.assertEqual(pictures, cached(), "(picture, manifest entry) of a's, a2's and a/sub's file")
        self.assertEqual([messages.REMOVE_LOCATION_CONFIRM % '"a"'] * 2, asked)
        self.assertNotIn(self.key(self.a), self.prefs.file_folders)
        self.assertEqual([None, cache.png_path(beside)], [cache.valid_path(path) for path in files[:2]])
        self.assertTrue(captures.exists(capture), "the capture went with the location")
        for path in (self.a, self.b, self.c):
            sidebar.add_folder(self.key(path))
        self.locations_of_another_user([self.key(self.a), self.key(self.b)])
        said = []
        for names in ("a", "ab", "abc"):
            rows = [sidebar.index(sidebar.row_of(self.key(self.at(name))), 0) for name in names]
            pane.sidebar.rows = lambda rows=rows: rows
            ui = types.SimpleNamespace(displayMessage=lambda text, **k: said.append(text) or 1)
            with mock.patch.object(hou, "ui", ui, create=True):
                pane_files.Files(pane).remove_locations()
        self.assertEqual([messages.REMOVE_SHARED_LOCATION_CONFIRM % '"a"',
                          messages.REMOVE_SHARED_LOCATION_CONFIRM % '"a" and "b"',
                          messages.REMOVE_SOME_SHARED_CONFIRM % ('"a", "b" and "c"', '"a" and "b"')], said)

    def in_another_session(self, prefs, path: str, record, at: str = "") -> None:
        """The same user elsewhere saves `record` for the location at `path`, or puts it `at`."""
        held = documents.Library(prefs.dir, prefs.library_user).document(locations.FILES)
        stored_path = hostos.storage_path_key(path)
        lid = next((lid for lid, row in held.table(locations.PATHS).items()
                    if locations.path_identity(row["path"]) == locations.path_identity(stored_path)),
                   uuid.uuid4().hex)
        held.put(locations.PATHS, lid, {"path": hostos.storage_path_key(at) if at else stored_path})
        held.put_mine(locations.LOCATIONS, locations.LOC_PREFIX + lid, record)
        self.assertTrue(held.save())

    @unittest.skipUnless(hou, "Houdini is not loaded")
    def test_fi64_what_another_session_did_to_a_location_shows_in_an_open_sidebar(self):
        from amaze.core import library_db, model_registry
        pane = test_support.fixture_qml_pane(self).pane
        prefs, rows, told = pane.prefs, pane.file_folders_model, []
        a, b, c = (self.key(path) for path in (self.a, self.b, self.c))
        self.assertTrue(rows.add_folder(a))
        pane.choose_tab("file")
        pane.sections["file"].select_sidebar_key(a)
        rows.rowsInserted.connect(lambda _up, first, last: told.append(("added", first, last)))
        rows.rowsRemoved.connect(lambda _up, first, last: told.append(("removed", first, last)))
        rows.modelReset.connect(lambda: told.append(("reset",)))
        rows.dataChanged.connect(lambda first, last, roles=(): told.append(
            ("changed", first.row(), last.row())) if rows.COUNT_ROLE not in roles else None)
        turn = iter(range(100))

        def merged() -> None:
            library_db.document(prefs, locations.FILES).put_mine(
                locations.FAVORITES, "elsewhere%d" % next(turn), True)
            library_db.save(prefs, locations.FILES)
        plain = {"registered": True}
        at = rows.rowCount()    # the row a location added elsewhere gets: after those of this computer
        for how, read in (("read again", lambda: model_registry.refresh_all(prefs)), ("a save here", merged),
                          ("asked who has it", lambda: locations.held_by_another(prefs, a))):
            for what, change, signal, shown in (
                    ("added", (b, plain), ("added", at, at), ("b", "")),
                    ("coloured", (b, dict(plain, color="#123456")), ("changed", at, at), ("b", "#123456")),
                    ("located or renamed", (b, dict(plain, color="#123456"), c), ("changed", at, at), ("c", "#123456")),
                    ("removed", (c, None), ("removed", at, at), None),
                    ("back at its first folder", (c, None, b), None, None)):
                with self.subTest(what, how=how):
                    self.in_another_session(prefs, *change)
                    told.clear()
                    read()
                    row = rows.index(at, 0)
                    self.assertEqual(
                        ([signal] if signal else [], shown, ["a"]),
                        (told, (row.data(), row.data(category.SIDEBAR_COLOR_ROLE)) if rows.rowCount() > at
                         else None, [index.data() for index in pane.sidebar.rows()]),
                        "(the signals, the row's name and colour, the selected row)")

    @unittest.skipUnless(hou, "Houdini is not loaded")
    def test_fi65_remove_and_locate_act_on_the_location_picked_whatever_is_read_in_meanwhile(self):
        sidebar = file_library.FileFolders(self.prefs)
        a, b, c = (self.key(path) for path in (self.a, self.b, self.c))
        elsewhere = self.key(test_support.scratch_dir("amaze_fi_elsewhere_"))
        self.addCleanup(shutil.rmtree, elsewhere, True)
        pane = types.SimpleNamespace(file_folders_model=sidebar)

        def picked() -> int:
            """`a`, `b` and `c` are the rows, `b` is picked; then another session removes `a`."""
            for path in sidebar.top_keys():
                sidebar.remove_folder(sidebar.row_of(path))
            for path in (a, b, c):
                sidebar.add_folder(path)
            row = sidebar.row_of(b)
            pane.sidebar = types.SimpleNamespace(rows=lambda: [sidebar.index(row, 0)],
                                                 show_row=lambda index: None)
            return row

        def answer(result):
            """The dialog's answer, given once this session has read the other one's removal."""
            def shown(*_args, **_how):
                self.in_another_session(self.prefs, a, None)
                locations.held_by_another(self.prefs, a)
                return result
            return shown
        picked()
        with mock.patch.object(hou, "ui", types.SimpleNamespace(displayMessage=answer(0)), create=True):
            removed = pane_files.Files(pane).remove_locations()
        self.assertEqual(([b], [c]), (removed, self.prefs.file_folders))
        row = picked()
        with mock.patch.object(hou, "ui", types.SimpleNamespace(
                selectFile=answer(elsewhere), displayMessage=mock.Mock()), create=True):
            pane_files.Files(pane).locate_folder(sidebar, row)
        self.assertEqual({c, elsewhere}, set(self.prefs.file_folders))


@unittest.skipUnless(hou, "Houdini is not loaded")
class IntoTheSceneTest(_Folders):

    def setUp(self):
        super().setUp()
        self.geo = hou.node("/obj").createNode("geo", "fi_geo")
        self.addCleanup(test_support.drop_node, self.geo)
        self.addCleanup(hou.undos.clear)
        self.pane = types.SimpleNamespace(prefs=types.SimpleNamespace(path_style="home"),
                                          file_files_model=file_library.FileFiles)
        self.pane.drop_placement = drop_placement.DropPlacement(self.pane)

    @staticmethod
    def rows(*paths) -> list:
        """Grid rows of `paths`, each with its path and its kind."""
        kind = file_library.FileFiles.KindRole
        return [types.SimpleNamespace(isValid=lambda: True, data=lambda role, path=path: (
            file_library.kind_for(os.path.basename(path)) if role == kind else path)) for path in paths]

    @staticmethod
    def shown(network):
        """A network editor showing `network`, where a click looks for the one node selected."""
        return mock.patch.object(nodes.NodeHandler, "network_editors",
                                 staticmethod(lambda: [types.SimpleNamespace(pwd=lambda: network)]))

    def test_fi24_double_click_and_import_put_geometry_where_houdinis_own_import_puts_it(self):
        section = file_section.FileSection(self.pane)
        self.pane.loading = loading.Loading(self.pane)
        cube, = rows = self.rows(self.at("a", "cube.bgeo"))
        written = self.pane.drop_placement.scene_path(self.at("a", "cube.bgeo"))
        ui = types.SimpleNamespace(selectFile=lambda **kwargs: written, paneTabs=lambda: (),    # absent headless
                                   paneTabOfType=lambda *args: None, orientationUpAxis=lambda: hou.orientUpAxis.Y)
        nodegraph = types.ModuleType("nodegraphutils")
        nodegraph.moveNodesToAvoidOverlap = lambda *args, **kwargs: None
        shown = self.shown

        def scene(where, in_context, gesture) -> list:
            """Every node `gesture` leaves, a File SOP selected in /obj/fi24; the viewer shows `where`."""
            roots = (hou.node("/obj"), hou.node("/stage"))
            before = {node for root in roots for node in root.children()}
            geo = hou.node("/obj").createNode("geo", "fi24")
            taker = geo.createNode("file", "taker")
            taker.setDisplayFlag(True)
            taker.setSelected(True, clear_all_selected=True)
            lopnet = hou.node("/stage").createNode("lopnet", "fi24")
            lopnet.createNode("sphere").setDisplayFlag(True)
            viewer = mock.Mock(spec=hou.SceneViewer, **{    # a viewer as Houdini's own tool asks it
                "pwd.return_value": {"geo": geo, "obj": geo.parent(), "lop": lopnet}[where],
                "isCreateInContext.return_value": in_context, "curViewport.return_value": None,
                "isWorldSpaceLocal.return_value": False})
            with mock.patch.object(hou, "ui", ui, create=True), \
                    mock.patch.dict(sys.modules, {"nodegraphutils": nodegraph}), \
                    mock.patch.object(scene_captures, "scene_viewer", return_value=viewer), shown(geo):
                gesture(viewer)
            left = [(node.path(), node.type().name(), node.isSelected(), node.isCurrent(),
                     [flag for flag in ("isDisplayFlagSet", "isRenderFlagSet", "isSelectableTemplateFlagSet")
                      if getattr(node, flag, lambda: False)()],
                     [str(item.path()) for item in node.inputs() if item is not None],
                     (helpers.find_file_parm(node) or types.SimpleNamespace(rawValue=str)).rawValue())
                    for root in roots for node in root.allSubChildren()]
            for node in {node for root in roots for node in root.children()} - before:
                test_support.drop_node(node)
            return left

        def houdinis(viewer) -> None:    # File ▸ Import ▸ Geometry, its file chooser answered
            soptoolutils.chooseAndOpenGeoFile({"pane": viewer}, False)
        made = {}
        for where in ("geo", "obj", "lop"):
            for in_context in (True, False):
                with self.subTest(where=where, in_context=in_context):
                    made[where, in_context] = scene(where, in_context, houdinis)
                    self.assertNotEqual(scene(where, in_context, lambda _viewer: None), made[where, in_context],
                                        "premise: Houdini's import made nothing")
                    self.assertEqual(made[where, in_context],
                                     scene(where, in_context, lambda _viewer: section.double_click(cube)))
                    self.assertEqual(made[where, in_context],
                                     scene(where, in_context, lambda _viewer: section.menu_import(rows, cube)))
        self.assertNotEqual(made["geo", True], made["geo", False], "premise: the setting changed nothing")
        taker = self.geo.createNode("file", "taker")
        taker.setSelected(True, clear_all_selected=True)
        path = taker.parm("file").rawValue()
        hou.undos.clear()
        with mock.patch.object(scene_captures, "scene_viewer", return_value=None), shown(self.geo):
            section.double_click(cube)    # no scene viewer: into the network shown
            section.menu_import(self.rows(CUBE, self.at("a", "cube.bgeo")), cube)
        self.assertEqual((["cube", "cube1", "cube2", "taker"], path),
                         (sorted(node.name() for node in self.geo.children()), taker.parm("file").rawValue()))
        self.assertEqual(("Amaze Import Geometry",) * 2, hou.undos.undoLabels())
        hou.undos.performUndo()
        self.assertEqual(["cube", "taker"], sorted(node.name() for node in self.geo.children()))
        with self.subTest("an image double-clicked with an object selected"):
            image, = self.rows(self.at("a", "top.png"))
            self.geo.setSelected(True, clear_all_selected=True)
            with shown(hou.node("/obj")):
                section.double_click(image)
            self.assertEqual("", self.geo.parm("pickscript").rawValue(), "the path went into its Select Script")
        image, = self.rows(self.at("a", "top.png"))
        for kind, parm in (("copnet", "filename"), ("cop2net", "filename1")):    # as Houdini's file drop
            with self.subTest("an image double-clicked in a %s" % kind):
                network = hou.node("/obj").createNode(kind)
                self.addCleanup(test_support.drop_node, network)
                hou.clearAllSelected()
                with mock.patch.object(scene_captures, "scene_viewer", return_value=None), \
                        shown(network):
                    section.double_click(image)
                self.assertEqual([("file", self.pane.drop_placement.scene_path(self.at("a", "top.png")))],
                                 [(node.type().name(), node.parm(parm).rawValue())
                                  for node in network.children()])
        with self.subTest("an image double-clicked with a node that reads images selected"):
            matnet = hou.node("/obj").createNode("matnet")
            self.addCleanup(test_support.drop_node, matnet)
            matnet.createNode("mtlximage").setSelected(True, clear_all_selected=True)
            with shown(matnet):
                section.double_click(image)
            self.assertEqual([("mtlximage", self.pane.drop_placement.scene_path(self.at("a", "top.png")))],
                             [(node.type().name(), node.parm("file").rawValue()) for node in matnet.children()])
        self.pane.files = pane_files.Files(self.pane)
        scene, other = self.rows(self.at("a", "shot.hip"), self.at("a", "notes.txt"))
        with mock.patch.object(hou.hipFile, "load") as load, shown(self.geo):
            section.double_click(scene)
            section.double_click(other)
        self.assertEqual([self.at("a", "shot.hip")], [call.args[0] for call in load.call_args_list])
        self.assertEqual(self.pane.drop_placement.scene_path(self.at("a", "notes.txt")),
                         QtGui.QGuiApplication.clipboard().text())

    def test_fi47_a_new_image_node_is_the_networks_own(self):
        import voptoolutils
        section = file_section.FileSection(self.pane)
        self.pane.loading = loading.Loading(self.pane)
        image, = self.rows(self.at("a", "top.png"))
        written = self.pane.drop_placement.scene_path(self.at("a", "top.png"))
        matnet = hou.node("/obj").createNode("matnet", "fi47")
        self.addCleanup(test_support.drop_node, matnet)
        voptoolutils._setupMtlXBuilderSubnet(destination_node=matnet, name="materialx")
        networks = {"a material network": (matnet, "mtlximage", "file"),
                    "a USD MaterialX Builder": (matnet.node("materialx"), "mtlximage", "file")}
        if test_support.renderer_loaded("Redshift"):
            classic = matnet.createNode("redshift_vopnet")
            networks.update({
                "a classic Redshift builder": (classic, "redshift::TextureSampler", "tex0"),
                "a subnet inside it": (classic.createNode("subnet"), "redshift::TextureSampler", "tex0"),
                "a Redshift USD builder": (matnet.createNode("rs_usd_material_builder"),
                                           "redshift::TextureSampler", "tex0")})
        if test_support.renderer_loaded("Octane"):
            voptoolutils._setupMtlXBuilderSubnet(destination_node=matnet, name="converted")
            matnet.node("converted").setUserData("octane_material_builder", "1")
            networks.update({
                "a classic Octane builder": (matnet.createNode("octane_vopnet"),
                                             "octane::NT_TEX_IMAGE", "A_FILENAME"),
                "an Octane USD builder": (matnet.createNode("octane_solaris_material_builder"),
                                          "octane::NT_TEX_IMAGE", "A_FILENAME"),
                "an Octane builder holding MaterialX": (matnet.node("converted"), "mtlximage", "file")})
        made = {}
        for name, (network, _kind, parm) in networks.items():
            before = set(network.children())
            hou.clearAllSelected()
            with mock.patch.object(scene_captures, "scene_viewer", return_value=None), self.shown(network):
                section.double_click(image)
            made[name] = [(node.type().name(), node.parm(parm).rawValue() if node.parm(parm) else None)
                          for node in network.children() if node not in before]
        self.assertEqual({name: [(kind, written)] for name, (_network, kind, _parm) in networks.items()}, made)

    def test_fi29_a_usd_file_in_solaris_is_a_reference_or_a_sublayer_never_a_sop_create(self):
        section = file_section.FileSection(self.pane)
        self.pane.loading = loading.Loading(self.pane)
        lopnet = hou.node("/stage").createNode("lopnet", "fi29")
        self.addCleanup(test_support.drop_node, lopnet)
        lopnet.createNode("sphere").setDisplayFlag(True)
        path = test_support.put(self.root, "a/set.usda", "#usda 1.0\n")
        usd, = self.rows(path)
        viewer = mock.Mock(spec=hou.SceneViewer, **{"pwd.return_value": lopnet})
        placement = self.pane.drop_placement

        def made(gesture) -> tuple:
            """What `gesture` adds to the LOP network, and what it should have added."""
            before, shown_before = set(lopnet.children()), lopnet.displayNode()
            gesture()
            return ([(node.type().name(), node.inputs(), node.isDisplayFlagSet(), node.parm("filepath1").rawValue())
                     for node in lopnet.children() if node not in before],
                    [(kind, (shown_before,), True, placement.scene_path(path))])
        for choice, kind in (("reference", "reference::2.0"), ("sublayer", "sublayer")):
            self.pane.prefs.usd_import = choice
            with self.subTest(choice):
                with mock.patch.object(scene_captures, "scene_viewer", return_value=viewer):
                    self.assertEqual(*made(lambda: section.menu_import([usd], usd)), "Import")
                with mock.patch.object(scene_captures, "scene_viewer", return_value=None), self.shown(lopnet):
                    self.assertEqual(*made(lambda: section.double_click(usd)), "double-click")
                with mock.patch.object(placement, "context_under_cursor", return_value=lopnet), \
                        mock.patch.object(placement, "release_position_in", return_value=None):
                    self.assertEqual(*made(lambda: section.drop_geo_at_release(usd)), "drop")
        self.assertEqual("reference", persistence.SHARED_KEYS["usd_import"][2])

    def test_fi30_a_file_dropped_on_network_space_is_made_there_wired_to_nothing(self):
        section = file_section.FileSection(self.pane)
        self.pane.loading = loading.Loading(self.pane)
        usd, = self.rows(test_support.put(self.root, "a/set.usda", "#usda 1.0\n"))
        cube, = self.rows(self.at("a", "cube.bgeo"))
        self.pane.prefs.usd_import = "reference"
        placement = self.pane.drop_placement
        spots = (hou.Vector2(3, 4), hou.Vector2(-5, 2))
        for name, parent, kind, shown_type, row in (("fi30usd", "/stage", "lopnet", "sphere", usd),
                                                    ("fi30geo", "/stage", "lopnet", "sphere", cube),
                                                    ("fi30sop", "/obj", "geo", "box", cube)):
            net = hou.node(parent).createNode(kind, name)
            self.addCleanup(test_support.drop_node, net)
            shown = net.createNode(shown_type)
            shown.setDisplayFlag(True)
            made = []
            for spot in spots:
                before = set(net.children())
                with mock.patch.object(placement, "context_under_cursor", return_value=net), \
                        mock.patch.object(placement, "release_position_in", return_value=spot):
                    self.assertTrue(section.drop_geo_at_release(row), name)
                node, = set(net.children()) - before
                made.append((node.inputs(), net.displayNode() == shown, (node.position() - spot).length() < 1.5))
            self.assertEqual([((), True, True)] * 2, made, "%s: (inputs, the display node kept, at its point)" % name)

    def test_fi25_copy_path_spells_each_path_as_write_paths_as_one_per_line(self):
        home = hou.text.expandString("$HOME")
        b, under = hostos.canonical_path_key(self.b), self.key(home)    # Windows keeps temp under home
        for style, first in (("home", "$HOME/plate.exr"), ("absolute", self.key(home) + "plate.exr")):
            self.pane.prefs.path_style = style
            pane_files.Files(self.pane).copy_as_paths([os.path.join(home, "plate.exr"), self.b])
            second = "$HOME/" + b[len(under):] if style == "home" and b.startswith(under) else b
            self.assertEqual(first + "\n" + second, QtGui.QGuiApplication.clipboard().text())

    def test_fi26_the_hip_row_follows_save_open_and_new(self):
        self.addCleanup(hou.hipFile.clear, suppress_save_prompt=True)
        sidebar = file_library.FileFolders(self.prefs)
        sidebar.add_folder(self.key(self.a))
        hou.hipFile.clear(suppress_save_prompt=True)    # a scene not yet saved
        watch = files_actions.watch_scene(sidebar, lambda: None)
        self.addCleanup(files_actions.unwatch_scene, watch)
        path = os.path.join(self.c, "shot.hip")
        for step, folder in ((lambda: None, lambda: hou.getenv("HIP")),
                             (lambda: hou.hipFile.save(path, save_to_recent_files=False), lambda: self.c),
                             (lambda: hou.hipFile.clear(suppress_save_prompt=True), lambda: hou.getenv("HIP")),
                             (lambda: hou.hipFile.load(path, suppress_save_prompt=True), lambda: self.c)):
            step()
            self.assertTrue(folder(), "premise: Houdini named no folder")
            self.assertEqual(    # an unsaved scene's row stays, at its $HIP; the location is under it
                [("$HIP", self.key(folder())), ("a", self.key(self.a))],
                [(sidebar.index(row, 0).data(QtCore.Qt.ItemDataRole.DisplayRole),
                  sidebar.index(row, 0).data(sidebar.BrowseRole)) for row in range(sidebar.rowCount())])

    def test_fi27_new_folder_and_save_scene_act_on_the_folder_shown_and_are_off_without_one(self):
        grid = file_library.FileFiles(self.prefs)
        pane = types.SimpleNamespace(file_files_model=grid,
                                     ui=types.SimpleNamespace(ask_name=lambda title, default, then: then("New")))
        section = file_section.FileSection(pane)
        grid.set_folder(self.c)
        self.assertTrue(section.menu_new_enabled([], None))
        section.menu_new_folder([], None)
        self.assertTrue(os.path.isdir(os.path.join(self.c, "New")))
        grid.set_folder("")
        self.assertFalse(section.menu_new_enabled([], None))
        for licence, extension in (("Commercial", ".hip"), ("Indie", ".hiplc"), ("Apprentice", ".hipnc")):
            with mock.patch.object(hou, "licenseCategory", return_value=types.SimpleNamespace(name=lambda: licence)):
                self.assertEqual(extension, scene_captures.scene_extension())


@unittest.skipUnless(hou, "Houdini is not loaded")
class TheRefreshButtonTest(_Folders):

    def test_fi31_the_strips_refresh_button_lists_the_folder_shown_again_in_file_only(self):
        from PySide6 import QtQuick, QtTest
        panel = test_support.fixture_qml_pane(self)
        pane, drawn = panel.pane, panel.view.rootObject().findChildren(QtQuick.QQuickItem)
        button = next(item for item in drawn if item.property("node") == "btn_refresh")
        stop = next(item for item in drawn if item.property("node") == "btn_stop")
        offered = [button.property("visible")]    # Material, the section a pane opens on
        self.assertTrue(pane.file_folders_model.add_folder(self.key(self.c)))
        pane.choose_tab("file")
        pane.sections["file"].select_sidebar_key(self.key(self.c))
        files = test_support.listed(pane.file_files_model)
        offered.append(button.property("visible"))
        test_support.put(self.root, "c/late.txt", "late")    # another program saves a file there
        at = button.mapToScene(QtCore.QPointF(button.width() / 2, button.height() / 2)).toPoint()
        with mock.patch.object(pane.file_folders_model, "refresh_counts") as sidebar_read:
            QtTest.QTest.mouseClick(panel.view, QtCore.Qt.MouseButton.LeftButton,
                                    QtCore.Qt.KeyboardModifier.NoModifier, at)
        test_support.listed(files)
        test_support.pump_until(lambda: not panel.state.progressShown)    # the folder's own pictures
        shown = [(button.isVisible(), stop.isVisible())]
        files.progress_changed.emit(1, 4)    # pictures are being made
        shown.append((button.isVisible(), stop.isVisible()))
        self.assertEqual(([False, True], True, 1, [(True, False), (False, True)], (button.x(), button.y())),
                         (offered, test_support.file_row(files, self.at("c", "late.txt")) >= 0,
                          sidebar_read.call_count, shown, (stop.x(), stop.y())),
                         "(offered on Material then File, the late file listed, sidebar reads, "
                         "(Refresh, the stop button) at rest then working, the one place of both)")


@unittest.skipUnless(hou, "Houdini is not loaded")
class TheImageViewTest(_Folders):

    def test_fi35_the_strips_image_button_shows_the_selected_image_file_over_the_grid(self):
        from PySide6 import QtGui, QtQuick, QtTest
        for name, width in (("one.png", 600), ("two.png", 500)):    # plain.txt sorts between them
            image = QtGui.QImage(width, 300, QtGui.QImage.Format.Format_RGB32)
            image.fill(QtGui.QColor("red"))
            self.assertTrue(image.save(self.at("c", name)))
        test_support.put(self.root, "c/plain.txt", "text")
        quarter = numpy.zeros((20, 40, 3), numpy.float32)    # red, green, blue and white, a quarter each
        quarter[:10, :20, 0] = quarter[:10, 20:, 1] = quarter[10:, :20, 2] = quarter[10:, 20:] = 1.0
        for flag in range(1, 9):    # each way a file stores a picture turned or mirrored; before one.png
            spec = oiio.ImageSpec(40, 20, 3, oiio.UINT8)
            spec.attribute("Orientation", flag)
            stored = oiio.ImageBuf(spec)
            stored.set_pixels(oiio.ROI(0, 40, 0, 20), quarter)
            self.assertTrue(stored.write(self.at("c", "a%d.tif" % flag)), oiio.geterror())
        panel = test_support.fixture_qml_pane(self)
        pane, state, root = panel.pane, panel.state, panel.view.rootObject()
        button = next(item for item in root.findChildren(QtQuick.QQuickItem)
                      if item.property("node") == "btn_image_view")
        offered = [button.property("visible")]    # Material, the section a pane opens on
        self.assertTrue(pane.file_folders_model.add_folder(self.key(self.c)))
        pane.choose_tab("file")
        pane.sections["file"].select_sidebar_key(self.key(self.c))
        files = test_support.listed(pane.file_files_model)
        test_support.pump_until(lambda: not panel.state.progressShown)    # no button beside Stop (QM-42)
        offered.append(button.property("visible"))

        def row(name):
            return state.gridModel.mapFromSource(files.index(test_support.file_row(files, self.at("c", name)), 0)).row()

        def press():
            at = button.mapToScene(QtCore.QPointF(button.width() / 2, button.height() / 2)).toPoint()
            QtTest.QTest.mouseClick(panel.view, QtCore.Qt.MouseButton.LeftButton,
                                    QtCore.Qt.KeyboardModifier.NoModifier, at)

        def shown():    # the width of the picture the view holds once the file is read, 0 for none
            test_support.pump_until(lambda: state.imagePicture != "" or not state.imageViewOpen)
            picture = pane.image_view.picture()
            return picture.width() if picture is not None else 0

        ready = [button.property("enabled")]
        state.clickTile(row("plain.txt"), 0)
        ready.append(button.property("enabled"))
        state.clickTile(row("one.png"), 0)
        ready.append(button.property("enabled"))
        press()
        widths = [shown()]
        view = root.findChild(QtQuick.QQuickItem, "imageView")

        def zoom(scale):    # whether the view is whole once zoomed about a point to this scale
            QtCore.QMetaObject.invokeMethod(view, "zoomAt", QtCore.Q_ARG("QVariant", 10), QtCore.Q_ARG("QVariant", 10),
                                            QtCore.Q_ARG("QVariant", scale))
            return view.property("whole")

        fitted = [view.property("whole"), zoom(3.0)]
        state.run_key("home_image", False)
        homed = view.property("zoom")
        fitted += [view.property("whole"), zoom(3.0), zoom(0.0001), view.property("zoom") == homed]
        for name in ("right", "right", "left", "up",    # no image after two.png; Up is no step
                     "maximize_image", "maximize_image"):
            state.run_key(name, False)
            widths.append(shown())
        view = root.findChild(QtQuick.QQuickItem, "imageView")    # a right drag zooms, let go on the sidebar
        tree = next(item for item in root.findChildren(QtQuick.QQuickItem)
                    if item.metaObject().className().startswith("SidebarTree"))
        start = view.mapToScene(QtCore.QPointF(view.width() / 2, view.height() / 2)).toPoint()
        end = tree.mapToScene(QtCore.QPointF(30, 10)).toPoint()
        QtTest.QTest.mousePress(panel.view, QtCore.Qt.MouseButton.RightButton, QtCore.Qt.KeyboardModifier.NoModifier, start)
        QtTest.QTest.mouseMove(panel.view, end)
        QtTest.QTest.mouseRelease(panel.view, QtCore.Qt.MouseButton.RightButton, QtCore.Qt.KeyboardModifier.NoModifier, end)
        menu_after_zoom = state._menu
        press()
        self.assertEqual(([False, True], [False, False, True], [600, 500, 500, 600, 600, 0, 600],
                          [True, False, True, False, True, True], None, (False, "", None)),
                         (offered, ready, widths, fitted, menu_after_zoom,
                          (state.imageViewOpen, state.imagePicture, pane.image_view.picture())),
                         "(offered on Material then File; ready for nothing, a text file, a picture; the file "
                         "shown after the press, each key and G twice; whole at first, zoomed, homed, zoomed, "
                         "zoomed out far below the fit, at the homed zoom; the menu a right drag from the "
                         "picture to the sidebar opened; all gone when closed)")

        def quarters(image, left, top, wide, high):    # the colour in the middle of each quarter of a rectangle
            return [image.pixelColor(int(left + wide * x), int(top + high * y)).name()
                    for y in (0.25, 0.75) for x in (0.25, 0.75)]

        state.clickTile(row("a1.tif"), 0)
        state.run_key("maximize_image", False)
        drawn = []
        for flag in range(1, 9):
            shown()
            upright = image_preview.read(self.at("c", "a%d.tif" % flag), 1 << 30)    # turned by OpenImageIO
            wide, high, held = upright.width(), upright.height(), pane.image_view.picture()
            view = next(item for item in root.findChildren(QtQuick.QQuickItem, "imageView") if item.isVisible())
            scale = min(view.width() / wide, view.height() / high)
            at = view.mapToScene(QtCore.QPointF((view.width() - wide * scale) / 2, (view.height() - high * scale) / 2))
            shot = panel.view.grabFramebuffer()
            ratio = shot.width() / panel.view.width()
            drawn.append(((held.width(), held.height()), state.imageTurn,
                          quarters(shot, at.x() * ratio, at.y() * ratio, wide * scale * ratio, high * scale * ratio)
                          == quarters(upright, 0, 0, wide, high)))
            state.run_key("right", False)
        state.run_key("maximize_image", False)
        self.assertEqual([((40, 20), flag, True) for flag in range(1, 9)], drawn,
                         "(per Orientation flag: the picture held as its file stores it, its flag, drawn as "
                         "OpenImageIO turns it)")
        self.assertTrue(oiio.ImageBuf(oiio.ImageSpec(30, 20, 3, oiio.UINT8)).write(self.at("c", "z.sgi")))
        state.refreshSection()    # an ending OpenImageIO reads that the Info pane does not measure
        test_support.listed(files)
        test_support.pump_until(lambda: not panel.state.progressShown)    # the button is back
        state.clickTile(row("z.sgi"), 0)
        sgi = [button.property("enabled")]
        press()
        sgi.append(shown())
        for name in ("left", "right"):
            state.run_key(name, False)
            sgi.append(shown())
        press()
        self.assertEqual([True, 30, 500, 30], sgi, "(an SGI file: ready, shown, Left to two.png, Right back)")

    def test_fi46_the_histogram_shows_the_files_values_in_four_bands_in_the_pictures_place(self):
        from PySide6 import QtQuick, QtTest
        quarter = numpy.zeros((20, 40, 3), numpy.uint8)    # red, green, blue and white, a quarter each
        quarter[:10, :20, 0] = quarter[:10, 20:, 1] = quarter[10:, :20, 2] = quarter[10:, 20:] = 255
        values = numpy.full((20, 40, 3), 0.5, numpy.float32)    # scene values, one below 0 and one past 1
        values[0, 0], values[0, 1] = -0.5, 2.0
        for name, kind, pixels in (("a.png", oiio.UINT8, quarter), ("b.exr", oiio.HALF, values)):
            stored = oiio.ImageBuf(oiio.ImageSpec(40, 20, 3, kind))
            stored.set_pixels(oiio.ROI(0, 40, 0, 20), pixels)
            self.assertTrue(stored.write(self.at("c", name)), oiio.geterror())
        panel = test_support.fixture_qml_pane(self)
        pane, state, root = panel.pane, panel.state, panel.view.rootObject()
        self.assertTrue(pane.file_folders_model.add_folder(self.key(self.c)))
        pane.choose_tab("file")
        pane.sections["file"].select_sidebar_key(self.key(self.c))
        files = test_support.listed(pane.file_files_model)
        state.clickTile(state.gridModel.mapFromSource(
            files.index(test_support.file_row(files, self.at("c", "a.png")), 0)).row(), 0)
        state.run_key("maximize_image", False)
        test_support.pump_until(lambda: state.imagePicture != "")
        view = root.findChild(QtQuick.QQuickItem, "imageView")
        opener, closer, bands = (view.findChild(QtQuick.QQuickItem, name) for name in (
            "histogramButton", "histogramClose", "histogramView"))

        def click(item):    # a press in the middle of the item, then the count it opened or closed
            at = item.mapToScene(QtCore.QPointF(item.width() / 2, item.height() / 2)).toPoint()
            QtTest.QTest.mouseClick(panel.view, QtCore.Qt.MouseButton.LeftButton,
                                    QtCore.Qt.KeyboardModifier.NoModifier, at)
            test_support.pump_until(lambda: (pane.image_view.histogram() is None) != state.histogramShown)
            return pane.image_view.histogram()

        def steps(row):    # the steps that counted something, and how many
            return {step: n for step, n in enumerate(row) if n}

        QtCore.QMetaObject.invokeMethod(view, "zoomAt", QtCore.Q_ARG("QVariant", 10), QtCore.Q_ARG("QVariant", 10),
                                        QtCore.Q_ARG("QVariant", 3.0))
        zoom = view.property("zoom")
        seen = [(opener.isVisible(), closer.isVisible(), bands.isVisible(), pane.image_view.histogram())]
        url, counts = state.imagePicture, click(opener)
        seen.append((opener.isVisible(), closer.isVisible(), bands.isVisible(), state.imagePicture == url))
        heights = state.imageHistogram
        tall = amazetheme.DIALOG_LAYOUT["QML V01B"]["frame"][1]    # the drawn view's height, which the layout scales by
        fitted = ([(round(item.y(), 1), round(item.height(), 1)) for item in bands.childItems() if item.property("row")],
                  [(round(node[2] * bands.height() / tall, 1), round(node[4] * bands.height() / tall, 1))
                   for node in amazetheme.drawn_by_owner("QML V01B", "band").values()], bands.height() != tall)
        seen.append((click(closer), opener.isVisible(), bands.isVisible(), view.property("zoom") == zoom))
        click(opener)
        state.run_key("right", False)    # b.exr, counted in the read that shows it
        test_support.pump_until(lambda: pane.image_view.histogram() is not None)
        exr = pane.image_view.histogram()
        click(closer)
        self.assertEqual([(True, False, False, None), (False, True, True, True), (None, True, False, True)], seen,
                         "(at first the button, no histogram, no count; open: the close button and the bands "
                         "over the same picture; closed: no count, the button, the picture at its zoom)")
        self.assertEqual(
            ([{0: 400, 255: 400}] * 3, {18: 200, 54: 200, 182: 200, 255: 200}, 0.0, 1.0, 1.0, 1.0, 256),
            ([steps(counts[name]) for name in ("red", "green", "blue")], steps(counts["brightness"]), counts["low"],
             counts["high"], heights["red"][255], heights["brightness"][18], len(heights["brightness"])),
            "(red, green and blue each half off and half full; the brightness of each quarter; 0 to 1; each band "
            "scaled to its own tallest step)")
        self.assertEqual((-0.5, 2.0, 798), (exr["low"], exr["high"], max(exr["red"])),
                         "(an EXR's range reaches its lowest and highest values; 798 pixels of 0.5)")
        self.assertEqual((fitted[1], fitted[1], True), fitted,
                         "(each band's place and height, the drawn ones scaled to a view of another height)")

    def test_fi44_with_double_click_maximizes_images_on_a_double_click_shows_an_image_file(self):
        from PySide6 import QtQuick, QtTest
        image = QtGui.QImage(600, 300, QtGui.QImage.Format.Format_RGB32)
        image.fill(QtGui.QColor("red"))
        self.assertTrue(image.save(self.at("c", "one.png")))
        test_support.put(self.root, "c/plain.txt", "text")
        panel = test_support.fixture_qml_pane(self)
        pane, state, section = panel.pane, panel.state, panel.pane.sections["file"]
        self.assertTrue(pane.file_folders_model.add_folder(self.key(self.c)))
        pane.choose_tab("file")
        section.select_sidebar_key(self.key(self.c))
        files = test_support.listed(pane.file_files_model)

        def row(name):
            return state.gridModel.mapFromSource(files.index(test_support.file_row(files, self.at("c", name)), 0)).row()

        def double_click_picture(button):    # in the middle of the maximized picture; the view open after it
            view = panel.view.rootObject().findChild(QtQuick.QQuickItem, "imageView")
            at = view.mapToScene(QtCore.QPointF(view.width() / 2, view.height() / 2)).toPoint()
            for send in (QtTest.QTest.mouseDClick, QtTest.QTest.mouseRelease):    # Qt's own sends no release
                send(panel.view, button, QtCore.Qt.KeyboardModifier.NoModifier, at)
            return state.imageViewOpen

        maximized, own, back = [], [], []    # the view after each double-click; the section's own action; the picture's
        left, right = QtCore.Qt.MouseButton.LeftButton, QtCore.Qt.MouseButton.RightButton
        with mock.patch.object(section, "double_click", lambda index: own.append(index.data())):
            for on in (False, True):
                pane.prefs.double_click_maximizes = on
                for name in ("one.png", "plain.txt"):
                    state.clickTile(row(name), 0)
                    state.doubleClickTile(row(name))
                    maximized.append(state.imageViewOpen)
                    if state.imageViewOpen:
                        back.append((double_click_picture(right), double_click_picture(left)))
        pane.prefs.double_click_maximizes = False
        state.clickTile(row("one.png"), 0)
        state.toggleImageView()    # the image button, with the switch off
        back.append((state.imageViewOpen, double_click_picture(left)))
        self.assertEqual(([False, False, True, False], ["one.png", "plain.txt", "plain.txt"],
                          [(True, False), (True, False)]), (maximized, own, back),
                         "(maximized after each double-click, the switch off then on, on the image file then the "
                         "text file; the files the File section's own double-click took; the picture still shown "
                         "after a right double-click and gone after a left one, opened by a double-click and by "
                         "the image button)")


class FolderTilesTest(_Folders):
    """Folder `a` holds the folder `sub`; File tiles over it, alone or in the pane."""

    @staticmethod
    def names(model) -> list:
        return [model.index(row, 0).data() for row in range(model.rowCount())]

    def grid(self, folder: str):
        grid = file_library.FileFiles(self.prefs)
        grid.set_folder(folder)
        return test_support.listed(grid)

    def pane_on(self, folder: str):
        """The Amaze pane on File, showing `folder`; its state and the section."""
        panel = test_support.fixture_qml_pane(self)
        return panel, panel.state, test_support.file_section_on(panel.pane, folder)

    def tile(self, state, name: str):
        """The grid's index of the tile named `name`."""
        return state.gridModel.index(self.names(state.gridModel).index(name), 0)

    def list_heading(self, panel):
        """The pane in list view, its rows scrolled half a row under the headings; a point on them."""
        from PySide6 import QtQuick
        panel.state.setViewMode("list")
        panel.resize(700, 200)
        root = panel.view.rootObject()
        self.assertTrue(test_support.pump_until(lambda: root.height() == 200, 2.0), "the pane was not made 200 high")
        panel.view.grabFramebuffer()    # a frame lays the list out
        table = next(item for item in root.findChildren(QtQuick.QQuickItem)
                     if item.property("sortColumn") is not None and item.isVisible())    # the RowsTable shown
        views = {"HeaderView" in item.metaObject().className(): item for item in table.findChildren(QtQuick.QQuickItem)
                 if "TableView" in item.metaObject().className() or "HeaderView" in item.metaObject().className()}
        heading, rows = views[True], views[False]
        rows.setProperty("contentY", 10.0)
        QtWidgets.QApplication.processEvents()
        self.assertEqual(10.0, rows.property("contentY"), "premise: the list did not scroll")
        return heading.mapToScene(QtCore.QPointF(heading.width() / 2, heading.height() - 2)).toPoint()

    def test_fi40_a_folder_is_a_tile_first_in_either_order_and_kept_by_the_filters_kinds(self):
        for relative in ("c/zz/", "c/aa/", "c/b.png", "c/y.txt"):
            test_support.put(self.root, relative, "x") if "." in relative else os.makedirs(self.at(relative))
        grid = self.grid(self.c)
        up = self.names(grid)
        grid.sort(grid_engine.NAME, grid_engine.DESCENDING)
        down = self.names(grid)
        row = down.index("aa")
        tile = (grid.picture_for_view(row)["art"], grid.index(row, 0).data(grid.TileSubtitleRole),
                grid.cell_data(row, grid_columns.KEYS.index("type"), QtCore.Qt.ItemDataRole.DisplayRole))
        proxy = texture_library.TextureFilterProxyModel()
        proxy.setSourceModel(grid)
        proxy.set_kind_filter(locations.KIND_IMAGE)
        self.assertEqual((["aa", "zz", "b.png", "y.txt"], ["zz", "aa", "y.txt", "b.png"],
                          ("face_folder", "Folder", "Folder"), ["zz", "aa", "b.png"], True),
                         (up, down, tile, self.names(proxy),
                          os.path.isfile(amaze.package_file("ui", "face_folder.svg"))),
                         "(by Name A to Z, then Z to A; the tile's art, second line and Type; under Images)")

    @unittest.skipUnless(hou, "Houdini is not loaded")
    def test_fi41_a_folder_tile_opens_on_a_double_click_and_its_menu_is_the_files(self):
        panel, state, section = self.pane_on(self.a)
        pane, sub = panel.pane, hostos.canonical_path_key(self.at("a", "sub"))

        def menu(name) -> dict:
            return {row["text"]: row for row in state.tileMenu(self.tile(state, name).row()) if "text" in row}
        rows = menu("sub")
        offered, greyed = list(rows), [text for text, row in rows.items() if not row["enabled"] and text != "Paste"]
        with mock.patch.object(pane.files, "copy_as_paths") as paths:
            state.pickMenu(rows["Copy Path"]["key"])
            state.clickTile(self.tile(state, "notes.txt").row(), 0)
            state.clickTile(self.tile(state, "sub").row(), QtCore.Qt.KeyboardModifier.ControlModifier.value)
            state.pickMenu(menu("sub")["Copy Path"]["key"])
        with mock.patch.object(file_section.pane_files, "copy_files", return_value=True) as copied:
            state.pickMenu(menu("notes.txt")["Copy"]["key"])
            state.pickMenu(menu("sub")["Copy"]["key"])
        with mock.patch.object(pane.assets, "edit_tile_icon") as settings:
            state.pickMenu(menu("sub")["Settings"]["key"])
        settled = [index.data() for index in settings.call_args.args[2]]
        same = list(menu("sub")) == list(menu("notes.txt"))
        exported = section.export_package_to(section.grid_selection(), self.at("out.amaze"))
        state.doubleClickTile(self.tile(state, "sub").row())
        opened = test_support.pump_until(lambda: pane.file_files_model.browsing() == sub and [
            index.data(folders.FolderTreeModel.BrowseRole) for index in pane.sidebar.rows()] == [sub])
        both = sorted(os.path.normpath(self.at("a", name)) for name in ("notes.txt", "sub"))
        self.assertEqual((["New Folder", "Rename", "Copy", "Paste", "Move To Trash", "Save Scene Here", "Copy Path",
                           "Show Location", "Favorite"], [], [[os.path.normpath(sub)], both], [both, both],
                          ["notes.txt"], True, 1, True),
                         (offered, greyed, [sorted(call.args[0]) for call in paths.call_args_list],
                          [sorted(call.args[0]) for call in copied.call_args_list],
                          settled, same, exported, opened),
                         "(the folder's rows, those greyed; Copy Path of the folder, then of the file and folder "
                         "selected; Copy of both, from the menu of either; Settings of the file alone; one menu for "
                         "both; Export Package; the double-click shows it, its sidebar row selected)")

        panel, state, _section = self.pane_on(self.a)    # the list's headings are no row: no menu, no pick
        state.clickTile(self.tile(state, "notes.txt").row(), 0)
        panel.view._context_menu(self.list_heading(panel))
        self.assertEqual((["notes.txt"], None),
                         ([index.data() for index in state.gridSelection.selectedRows()], state._menu),
                         "(the selection, the menu built) after a right-click on the list's headings")

    @unittest.skipUnless(hou, "Houdini is not loaded")
    def test_fi59_the_sidebar_scrolls_to_the_row_of_a_folder_tile_opened(self):
        from PySide6 import QtQuick
        for number in range(40):    # more folders than the sidebar shows, all sorted above `sub`
            os.makedirs(self.at("a", "d%02d" % number))
        panel, state, _section = self.pane_on(self.a)
        pane, sub = panel.pane, hostos.canonical_path_key(self.at("a", "sub"))
        tree = next(item for item in panel.view.rootObject().findChildren(QtQuick.QQuickItem)
                    if item.metaObject().className().startswith("SidebarTree"))

        def in_view() -> list:
            """For the drawn row of `sub`, the tree's last and its current one, whether all of it shows."""
            top, last = tree.property("contentY"), tree.property("rows") - 1
            return [top <= row.y() and row.y() + row.height() <= top + tree.height()
                    for row in tree.property("contentItem").childItems()    # Qt parents its rows there
                    if row.property("current") is True and row.property("row") == last and row.isVisible()]

        state.doubleClickTile(self.tile(state, "sub").row())
        selected = test_support.pump_until(lambda: [
            index.data(folders.FolderTreeModel.BrowseRole) for index in pane.sidebar.rows()] == [sub])
        test_support.pump_until(lambda: in_view() == [True], 3.0)
        scrolled = tree.property("contentY")
        self.assertEqual((True, [True], True), (selected, in_view(), scrolled > 0),
                         "(the folder's sidebar row selected, that row whole inside the tree, the tree scrolled)")
        pane.sidebar.highlight(pane.sidebar.rows()[0])    # a row in view already: nothing moves
        QtWidgets.QApplication.processEvents()
        self.assertEqual(scrolled, tree.property("contentY"), "the tree's scroll after its shown row is selected again")

    @unittest.skipUnless(hou, "Houdini is not loaded")
    def test_fi42_files_and_folders_dropped_on_a_folder_tile_move_into_it(self):
        from PySide6 import QtQuick
        from amaze.qml import pane as qml_pane
        os.makedirs(self.at("a", "wood", "oak"))
        panel, state, section = self.pane_on(self.a)
        folder, text = self.tile(state, "sub"), self.tile(state, "notes.txt")
        self.assertEqual(0, folder.row(), "premise: the folder is the first tile")
        grid = next(item for item in panel.view.rootObject().findChildren(QtQuick.QQuickItem)
                    if item.property("tileSize") is not None and item.property("dropRow") is not None)
        cells = next(item for item in grid.findChildren(QtQuick.QQuickItem)
                     if item.property("cellWidth") is not None)
        at = cells.mapToScene(QtCore.QPointF(cells.property("cellWidth") / 2,
                                             cells.property("cellHeight") / 2)).toPoint()
        rows = qml_pane.DropRows(panel.view)
        with mock.patch.object(QtGui.QCursor, "pos", return_value=panel.view.mapToGlobal(at)):
            target = rows.target()
            rows.hover()
            lit = grid.property("dropRow") == folder.row()
            rows.clear()
            on_itself = qml_pane.DropRows(panel.view, folders=[self.at("a", "sub")]).target()
        state.clickTile(text.row(), 0)
        for name in ("wood", "sub"):    # the folder dropped on is selected too: it stays
            state.clickTile(self.tile(state, name).row(), QtCore.Qt.KeyboardModifier.ControlModifier.value)
        moved = bool(target[1]) and section.move_files_to(target[1])
        test_support.pump_until(lambda: not file_moves.mover.busy())
        self.assertEqual(((None, hostos.canonical_path_key(self.at("a", "sub"))), True, (None, None), True,
                          [".hidden", "cube.bgeo", "shot.hip", "sub", "top.png"],
                          ["buried.txt", "notes.txt", "wood"], ["oak"]),
                         (target, lit, on_itself, moved, sorted(os.listdir(self.a)),
                          sorted(os.listdir(self.at("a", "sub"))), os.listdir(self.at("a", "sub", "wood"))),
                         "(the tile under the pointer takes the drop, lit, but not of itself; the file and the "
                         "folder moved in whole)")

        panel, state, _section = self.pane_on(self.a)    # over the list's headings, the folder row under them
        at = self.list_heading(panel)
        rows = qml_pane.DropRows(panel.view)
        table = next(item for item in panel.view.rootObject().findChildren(QtQuick.QQuickItem)
                     if item.property("sortColumn") is not None and item.isVisible())
        with mock.patch.object(QtGui.QCursor, "pos", return_value=panel.view.mapToGlobal(at)):
            rows.hover()
            self.assertEqual(((None, None), -1), (rows.target(), table.property("dropRow")),
                             "(the drop's target, the row lit) with a file dragged over the list's headings")

    def on_disk(self, act) -> list:
        """What the user is told once `act()` and the move it started are done."""
        said = []
        with mock.patch.object(debug, "status", said.append), mock.patch.object(debug, "refuse", said.append):
            act()
            test_support.pump_until(lambda: not file_moves.mover.busy())
        return said

    def sidebar_row(self, pane, path: str):
        """The sidebar's index of the folder `path`, once the folder above it is read."""
        model = pane.file_folders_model
        self.assertTrue(test_support.pump_until(lambda: model.index_of(hostos.canonical_path_key(path)).isValid()),
                        "premise: %s has no sidebar row" % path)
        return model.index_of(hostos.canonical_path_key(path))

    @unittest.skipUnless(hou, "Houdini is not loaded")
    def test_fi66_rename_gives_a_file_or_folder_its_new_name_on_disk_wherever_it_is_picked(self):
        panel, state, section = self.pane_on(self.a)
        pane, asked = panel.pane, []

        def rename(index, name) -> list:
            def ask(title, start, then):
                asked.append((title, start))
                then(name)
            with mock.patch.object(pane.ui, "ask_name", ask):
                return self.on_disk(lambda: section.menu_rename([index], index))
        section.toggle_favourite([self.tile(state, "cube.bgeo")])
        said = []
        for old, name in (("notes.txt", "text"), ("cube.bgeo", "box.bgeo")):    # the ending is kept, typed or not
            said += rename(self.tile(state, old), name)
            test_support.listed(pane.file_files_model)
        hearts = [locations.is_favourite(pane.prefs, self.at("a", "box.bgeo"))]
        self.on_disk(lambda: section.menu_undo_move([], None))
        test_support.listed(pane.file_files_model)
        hearts += [locations.is_favourite(pane.prefs, self.at("a", name)) for name in ("cube.bgeo", "box.bgeo")]
        self.assertEqual(([True, True, False], True), (hearts, "cube.bgeo" in self.names(state.gridModel)),
                         "(the heart on the renamed file, on it after Undo Move, on the name given up; its tile)")
        rename(self.tile(state, "cube.bgeo"), "box")
        test_support.listed(pane.file_files_model)
        del asked[2:]
        self.assertEqual(([("Rename File", "notes"), ("Rename File", "cube")], True, True, False,
                          [messages.RENAME_DONE % ("notes.txt", "text.txt"),
                           messages.RENAME_DONE % ("cube.bgeo", "box.bgeo")]),
                         (asked, os.path.isfile(self.at("a", "text.txt")), os.path.isfile(self.at("a", "box.bgeo")),
                          section.can_rename([self.tile(state, "text.txt"), self.tile(state, "sub")],
                                             self.tile(state, "sub")), said),
                         "(each window's title and name, the two files under their new names, Rename offered on "
                         "two tiles, what the user was told)")
        said = rename(self.tile(state, "sub"), "wood")
        test_support.listed(pane.file_files_model)
        said += rename(self.sidebar_row(pane, self.a), "shots")    # the location shown
        test_support.listed(pane.file_files_model)
        self.assertEqual((["b", "c", "shots"], ["buried.txt"], self.key(self.at("shots")),
                          [self.key(self.at("shots"))], "shots", True,
                          [messages.RENAME_DONE % ("sub", "wood"), messages.RENAME_DONE % ("a", "shots")]),
                         (sorted(set(os.listdir(self.root)) & {"a", "b", "c", "shots"}),
                          os.listdir(self.at("shots", "wood")), pane.file_files_model.browsing(),
                          [path for path in pane.prefs.file_folders if os.path.basename(self.root) in path],
                          self.sidebar_row(pane, self.at("shots")).data(),
                          "wood" in self.names(state.gridModel), said),
                         "(the folders on disk, the subfolder's files, the folder shown, the locations, the "
                         "location's row, the grid lists the new name, what the user was told)")
        location = self.sidebar_row(pane, self.at("shots"))
        self.assertEqual([[messages.RENAME_TAKEN % ("b", os.path.basename(self.root))],
                          [messages.NEW_NAME_HAS_A_SLASH % "x/y"], []],
                         [rename(location, name) for name in ("b", "x/y", "")])
        self.on_disk(lambda: section.menu_undo_move([], None))
        self.assertTrue(os.path.isdir(self.a), "Undo Move did not give the folder its old name back")
        pane.file_folders_model.set_scene_folder(self.b)
        scene = pane.file_folders_model.index(pane.file_folders_model.scene_row(), 0)
        self.assertFalse(section.can_rename([scene], scene), "$HIP offers Rename")

    @unittest.skipUnless(hou, "Houdini is not loaded")
    def test_fi67_a_subfolder_has_move_to_trash_and_is_dragged_and_a_location_has_neither(self):
        os.makedirs(self.at("a", "wood", "oak"))
        os.makedirs(self.at("a", "plates.exr"))
        panel, state, section = self.pane_on(self.a)
        pane = panel.pane
        self.assertTrue(pane.file_folders_model.add_folder(self.key(self.at("a", "wood", "oak"))))
        pane.file_folders_model.set_scene_folder(self.b)
        location, sub = self.sidebar_row(pane, self.a), self.sidebar_row(pane, self.at("a", "sub"))
        scene = pane.file_folders_model.index(pane.file_folders_model.scene_row(), 0)

        def offered(index) -> list:
            return [(row["text"], row["enabled"]) for row in state.sidebarMenu(index)
                    if row.get("text") in ("Remove", "Move To Trash")]
        started = []
        state.reorder, state.drag = (types.SimpleNamespace(running=False, source=panel.view, begin=(
            lambda *args, kind=kind, **options: started.append((kind, options.get("paths"))))) for kind in (
                "sorted", "moved"))
        for index in (location, sub):
            state.dragSidebarRow(index)
        plates = self.tile(state, "plates.exr")
        state.dragTile(plates.row(), 0)
        self.assertEqual(([("Remove", True)], [("Move To Trash", True)], [("Remove", False)],
                          [("sorted", None), ("moved", [self.at("a", "sub")]), ("moved", None)]),
                         (offered(location), offered(sub), offered(scene), started),
                         "(a location's, a subfolder's and `$HIP`'s entry; what a drag of the first two and of a "
                         "folder tile does)")
        with mock.patch.object(file_moves, "to_trash", self._trashed):
            tiles = [self.tile(state, name) for name in ("wood", "plates.exr", "notes.txt")]
            said = self.on_disk(lambda: section.menu_trash(tiles, tiles[1]))    # a location is in `wood`
            self.on_disk(lambda: section.menu_undo_move([], None))
            back = os.path.isdir(self.at("a", "plates.exr")) and os.path.isfile(self.at("a", "notes.txt"))
            self.on_disk(lambda: section.menu_trash([sub], sub))
        trash = messages.TRASH_WINDOWS if hostos.is_windows() else messages.TRASH
        self.assertEqual(([messages.MOVE_DONE % ("1 file and 1 folder", trash) + " "
                           + messages.FOLDER_HOLDS % ("wood", messages.HOLDS_LOCATION % "oak")], True, True, False),
                         (said[-1:], back, os.path.isdir(self.at("a", "wood")), os.path.exists(self.at("a", "sub"))),
                         "(what the user was told of a file and two folders trashed, one with a location in it; "
                         "the file and the folder back; the folder that stayed, the trashed folder still on disk)")
        self.on_disk(lambda: section.menu_undo_move([], None))
        self.assertEqual(["buried.txt"], os.listdir(self.at("a", "sub")))
        test_support.file_section_on(pane, self.at("a", "wood"))
        oak = self.tile(state, "oak")
        with mock.patch.object(file_moves, "to_trash", self._trashed):
            said = self.on_disk(lambda: section.menu_trash([oak], oak))
        self.assertEqual((False, [messages.FOLDER_IS_LOCATION % "oak"], True),
                         ("Move To Trash" in [row.get("text") for row in state.tileMenu(oak.row())], said,
                          os.path.isdir(self.at("a", "wood", "oak"))),
                         "(a location's tile: Move To Trash in its menu, what the user is told, still on disk)")

    @unittest.skipUnless(hou, "Houdini is not loaded")
    def test_fi68_the_librarys_own_folders_are_never_renamed_moved_or_trashed(self):
        panel, _state, section = self.pane_on(self.a)
        library = os.path.normpath(panel.pane.prefs.dir)
        kept = {os.path.dirname(library): messages.FOLDER_HOLDS % (os.path.basename(os.path.dirname(library)),
                                                                   messages.HOLDS_LIBRARY),
                os.path.join(library, "materials"): messages.FOLDER_OF_LIBRARY % "materials",
                os.path.join(library, "import"): messages.FOLDER_OF_LIBRARY % "import",
                os.path.join(library, "import", "mine"): ""}
        for folder in kept:
            os.makedirs(folder, exist_ok=True)
        with mock.patch.object(section, "_start_job", return_value=True) as started:
            said = [self.on_disk(lambda folder=folder: section._start_moves([(folder, folder + "2")], [], "b"))
                    for folder in kept]
        self.assertEqual(([[text] if text else [] for text in kept.values()], 1), (said, started.call_count))

    def test_fi43_a_folder_tile_takes_a_heart_and_comments_and_shows_its_folders_info(self):
        grid = self.grid(self.a)
        row = self.names(grid).index("sub")
        grid.toggle_favs([row])
        proxy = texture_library.TextureFilterProxyModel()
        proxy.setSourceModel(grid)
        proxy.set_favorites_only(True)
        self.assertTrue(notes.set_note(self.prefs, notes.note_key("file", grid.file_key(row)),
                                       [{"t": "text", "text": "plates"}]))
        grid.set_tile_icons([row], {"name": tile_icons.icon_names()[0]})
        before, after, request = grid.info_rows(row)
        parent = os.path.dirname(hostos.canonical_path_key(self.at("a", "sub")))
        self.assertEqual((["sub"], True, "face_folder", False, ["Name", "Modified"], [("Folder", parent)], None,
                          ("sub", "Folder")),
                         (self.names(proxy), grid.index(row, 0).data(grid.NotesRole),
                          grid.picture_for_view(row)["art"], grid.renders_thumbnail(row),
                          [label for label, _value in before if label != "Created"], list(after), request,
                          grid.info_header(row)),
                         "(Favorites only; its comment; its art with a custom icon stored; no Render Image; "
                         "its Info rows and heading)")

    def test_fi49_undo_move_after_move_to_trash_takes_the_file_out_of_the_trash(self):
        panel, state, section = self.pane_on(self.a)
        text = self.tile(state, "notes.txt")
        record = self.at("trash", "info", "notes.txt.trashinfo")
        with mock.patch.object(file_moves, "to_trash", self._trashed):
            section.menu_trash([text], text)
            test_support.pump_until(lambda: not file_moves.mover.busy())
        self.assertEqual((False, True), (os.path.exists(self.at("a", "notes.txt")), os.path.exists(record)),
                         "premise: (the file still in its folder, the trash's record of it)")
        section.menu_undo_move([], None)
        test_support.pump_until(lambda: not file_moves.mover.busy())
        self.assertEqual((True, False, False),
                         (os.path.exists(self.at("a", "notes.txt")), os.path.exists(record),
                          section.can_undo_move([], None)),
                         "(the file back in its folder, the trash's record of it, Undo Move still offered)")

    def _trashed(self, paths: list) -> dict:
        """`file_moves.to_trash` into a trash under the scratch root, laid out as Linux lays its own."""
        places = {}
        for path in paths:
            name = os.path.basename(path)
            places[path] = self.at("trash", "files", name)
            os.makedirs(os.path.dirname(places[path]), exist_ok=True)
            os.replace(path, places[path])
            test_support.put(self.root, "trash/info/%s.trashinfo" % name,
                             "[Trash Info]\nPath=%s\n" % urllib.parse.quote(path))
        return places

    def test_fi56_a_folder_with_no_name_of_its_own_is_not_pasted(self):
        panel, state, section = self.pane_on(self.a)
        into, drive = self.tile(state, "sub"), os.path.abspath(os.sep)    # `/`, or the drive's root
        with mock.patch.object(pane_files, "clipboard_files", return_value=[drive]), \
                mock.patch.object(section, "_ask_overwrite", return_value="skip"), \
                mock.patch.object(file_moves.mover, "start") as started:
            offered = section.can_paste([into], into)
            section.menu_paste([into], into)
        self.assertEqual((False, 0), (offered, started.call_count),
                         "(Paste offered with a drive on the clipboard, the pastes started)")

    def test_fi57_undo_move_is_offered_only_in_the_library_the_move_was_made_in(self):
        panel, state, section = self.pane_on(self.a)
        here, there = self.at("a", "notes.txt"), self.at("b", "notes.txt")
        self.assertTrue(section._start_moves([(here, there)], [], "b"))
        test_support.pump_until(lambda: not file_moves.mover.busy())
        self.assertEqual((True, True), (os.path.exists(there), section.can_undo_move([], None)),
                         "premise: (the file moved, Undo Move offered)")
        with mock.patch.object(prefs_mod.Prefs, "dir", self.at("other") + os.sep):    # another library is open
            offered = section.can_undo_move([], None)
            section.menu_undo_move([], None)
            test_support.pump_until(lambda: not file_moves.mover.busy())
        self.assertEqual((False, True, True), (offered, os.path.exists(there), section.can_undo_move([], None)),
                         "(Undo Move offered in the other library, the file still where it was moved to, "
                         "Undo Move offered back in the move's library)")

    def test_fi58_convert_image_is_off_while_a_move_runs_and_one_picked_anyway_is_refused(self):
        panel, state, section = self.pane_on(self.a)
        picture, release = self.tile(state, "top.png"), threading.Event()
        self.assertTrue(section.menu_convert_enabled([picture], picture), "premise: the picture converts")

        def held_copy(pairs, *args, **kwargs):
            release.wait(5)
            return file_moves.Result([], [], [])
        self.addCleanup(release.set)
        with mock.patch.object(file_moves, "copy", held_copy), mock.patch.object(debug, "refuse") as refused:
            self.assertTrue(file_moves.mover.start([(self.at("a", "notes.txt"), self.at("c", "notes.txt"))],
                                                   self.prefs, lambda *_: None, lambda _r: None, copying=True))
            offered = section.menu_convert_enabled([picture], picture)
            section._convert([self.at("a", "top.png")], pictures.FORMATS[0].key, [])    # the Format window's OK
            said = [call.args[0] for call in refused.call_args_list]
            release.set()
            test_support.pump_until(lambda: not file_moves.mover.busy())
        self.assertEqual((False, [messages.MOVE_BUSY]), (offered, said),
                         "(Convert Image offered while a copy runs, what its OK said)")

    @unittest.skipUnless(hou, "Houdini is not loaded")
    def test_fi61_a_move_in_which_no_file_moved_leaves_undo_move_for_the_move_before_it(self):
        test_support.put(self.a, "plate.exr", "a second plate")    # `b` holds that name already
        panel, state, section = self.pane_on(self.a)
        for name in ("notes.txt", "plate.exr"):
            state.clickTile(self.tile(state, name).row(), 0)
            self.assertTrue(section.move_files_to(self.b), "premise: the move of %s did not start" % name)
            test_support.pump_until(lambda: not file_moves.mover.busy())
            test_support.listed(panel.pane.file_files_model)
        self.assertEqual((["notes.txt", "plate.exr"], True),
                         (sorted(os.listdir(self.b)), os.path.exists(self.at("a", "plate.exr"))),
                         "premise: (the files in `b`, the refused file still in `a`)")
        offered, back = [section.can_undo_move([], None)], self.at("a", "notes.txt")
        test_support.write_text(back, "another file")    # Undo Move is refused while its name is taken
        self.on_disk(lambda: section.menu_undo_move([], None))
        offered.append(section.can_undo_move([], None))
        os.remove(back)
        self.on_disk(lambda: section.menu_undo_move([], None))
        offered.append(section.can_undo_move([], None))
        self.assertEqual(([True, True, False], True), (offered, os.path.exists(back)),
                         "(Undo Move offered after the refused move, after its own refusal and once done; "
                         "the first move's file back in `a`)")

    @unittest.skipUnless(hou, "Houdini is not loaded")
    def test_fi62_render_image_is_shown_only_where_a_selected_file_can_be_rendered(self):
        caches = ("sim.bgeo.sc", "sim.bgeo.gz", "smoke.vdb")
        for name in caches:
            test_support.write_text(self.at("a", name), "cache")
        _panel, state, section = self.pane_on(self.a)
        tiles = {name: self.tile(state, name) for name in caches + ("cube.bgeo", "top.png")}
        self.assertEqual([False] * 4 + [True] * 3, [section.menu_offers_preview(indexes, indexes[0]) for indexes in (
            [tiles[caches[0]]], [tiles[caches[1]]], [tiles[caches[2]]], [tiles[name] for name in caches],
            [tiles["cube.bgeo"]], [tiles["top.png"]], [tiles[caches[0]], tiles["cube.bgeo"]])],
                         "(each cache file, the three together, a .bgeo, a picture, a cache file with a .bgeo)")

    @unittest.skipUnless(hou, "Houdini is not loaded")
    def test_fi60_locate_points_the_right_clicked_location_of_several_selected_at_the_folder(self):
        panel, state, section = self.pane_on(self.a)
        rows = panel.pane.file_folders_model
        self.assertTrue(rows.add_folder(self.key(self.b)))
        flag = QtCore.QItemSelectionModel.SelectionFlag
        first, clicked = (rows.index(rows.row_of(self.key(path)), 0) for path in (self.a, self.b))
        state.sidebarSelection.select(first, flag.ClearAndSelect | flag.Rows)
        state.sidebarSelection.select(clicked, flag.Select | flag.Rows)
        indexes = section.sidebar_selection()
        self.assertEqual([first, clicked], indexes, "premise: both locations are selected, `a` first")
        with mock.patch.object(hou, "ui", types.SimpleNamespace(selectFile=lambda **_k: self.c), create=True):
            section.menu_locate_location(indexes, clicked)
        self.assertEqual(["a", "c"], [name for name in "abc" if self.key(self.at(name))
                                      in panel.pane.prefs.file_folders],
                         "which of a, b and c are locations after Locate on `b`, picked to be `c`")

    def test_fi63_a_location_at_the_scenes_folder_and_the_hip_row_each_stay_selected(self):
        panel, _state, section = self.pane_on(self.a)
        pane, rows = panel.pane, panel.pane.file_folders_model
        a, b = self.key(self.a), self.key(self.b)
        self.assertTrue(rows.add_folder(b))
        rows.set_scene_folder(a)
        again = {"read again": section.reselect_sidebar_row,
                 "sorted": lambda: (rows.restore_order([b, a]), section.menu_sort_locations([], None)),
                 "File opened again": section.restore_sidebar_selection}
        kept = {}
        for picked in ("$HIP", "a"):
            for name, step in again.items():
                pane.sidebar.highlight(next(index for index in (rows.index(row, 0) for row in range(3))
                                            if index.data() == picked))
                pane.sidebar.show_row()
                step()
                kept[picked, name] = [index.data() for index in pane.sidebar.rows()]
        with self.subTest("the row picked stays selected"):
            self.assertEqual({(picked, name): [picked] for picked in ("$HIP", "a") for name in again}, kept)

        def order() -> list:    # `files` is the fixture's own location
            return [os.path.basename(path.rstrip("/")) for path in pane.prefs.file_folders]
        section.select_sidebar_key(a)
        by_path, sorted_first = [index.data() for index in pane.sidebar.rows()], order()
        dragged = rows.mimeData([index for index in (rows.index(row, 0) for row in range(3))
                                 if index.data() == "a"])
        rows.dropMimeData(dragged, QtCore.Qt.DropAction.MoveAction, -1, 0, QtCore.QModelIndex())
        dropped, painted = order(), []
        rows.dataChanged.connect(lambda first, *_rest: painted.append(first.data()))
        rows.set_color(a, "#123456")
        coloured = "a" in painted
        with mock.patch.object(hou, "ui", types.SimpleNamespace(selectFile=lambda **_k: self.c), create=True):
            pane.files.locate_unreadable(a)
        self.assertEqual((["a"], ["a", "b", "files"], ["b", "files", "a"], True, ["b", "files", "c"]),
                         (by_path, sorted_first, dropped, coloured, order()), "(selected by its path; the order "
                         "sorted, then dragged last; its row painted; located from the empty state)")


if __name__ == "__main__":
    unittest.main()
