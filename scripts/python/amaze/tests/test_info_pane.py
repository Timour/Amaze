"""Info pane: one test per requirement in docs/requirements/info-pane.md."""

import contextlib
import datetime
import json
import os
import shutil
import tempfile
import threading
import time
import types
import unittest
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")    # BEFORE the app ▸p/first-app-picks-the-platform
from PySide6 import QtCore, QtGui, QtWidgets

_app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])

import hou  # noqa: E402
import numpy  # noqa: E402
import OpenImageIO as oiio  # noqa: E402

from amaze.core import code_library, cop_library, file_info, file_library, gradient_library  # noqa: E402
from amaze.core import houdini_tools  # noqa: E402
from amaze.core import image_preview, library, library_files, material, texstore  # noqa: E402
from amaze.core import thumbnails, versions  # noqa: E402
from amaze.helpers import hostos, wording  # noqa: E402
from amaze.sections import code as code_section, color as color_section  # noqa: E402
from amaze.sections import material as material_section, node as node_section  # noqa: E402
from amaze.tests import test_support  # noqa: E402

METAL, BRICKS = "139888336268658010", "139888336377945550"    # fixture materials
put = test_support.put


def picture(path, width, height, channels=3, kind=oiio.UINT8, value=0.5, names=None, mips=False,
            **attributes):
    """A flat picture of `value`; with `mips` a tiled file holding every smaller level."""
    spec = oiio.ImageSpec(width, height, channels, kind)
    if names:
        spec.channelnames = names
    for key, value_of in attributes.items():
        spec.attribute(key, value_of)
    buffer = oiio.ImageBuf(spec)
    buffer.set_pixels(oiio.ROI(0, width, 0, height),
                      numpy.full((height, width, channels), value, dtype=numpy.float32))
    written = (oiio.ImageBufAlgo.make_texture(oiio.MakeTxTexture, buffer, path) if mips
               else buffer.write(path))
    assert written, oiio.geterror()
    return path


def every_file(folder: str) -> dict:
    """Every file under `folder` and its bytes, scratch and backups included."""
    found = {}
    for here, _folders, names in os.walk(folder):
        for name in names:
            with open(os.path.join(here, name), "rb") as handle:
                found[os.path.relpath(os.path.join(here, name), folder)] = handle.read()
    return found


def section(cls, model):
    """A section over `model` behind a sorting proxy, so a proxy row is not its source row."""
    proxy = QtCore.QSortFilterProxyModel()
    proxy.setSourceModel(model)
    proxy.sort(0, QtCore.Qt.SortOrder.DescendingOrder)
    pane = types.SimpleNamespace(**{cls.model_attr: model, cls.proxy_attr: proxy,
                                    cls.category_attr: object()})
    made = cls(pane)
    made.proxy = proxy    # kept alive with the section
    made.index = lambda row: proxy.mapFromSource(model.index(row, 0))
    return made


class Gate:
    """A stand-in read on the reader's thread: waits for `release` or a cancel, and records both."""

    def __init__(self, answer):
        self.answer, self.calls, self.release = answer, [], threading.Event()

    def __call__(self, what, *rest, cancelled=None, **_named):
        cancelled, seen = cancelled or rest[-1], threading.Event()
        self.calls.append((what, threading.current_thread(), seen))
        deadline = time.monotonic() + 5.0
        while time.monotonic() < deadline and not self.release.is_set():
            if cancelled():
                seen.set()
                return None
            time.sleep(0.01)
        return self.answer


class _Info(unittest.TestCase):
    """A fixture library and a scratch folder of files."""

    def setUp(self):
        test_support.reset_database_singletons()
        self.addCleanup(test_support.reset_database_singletons)
        self.prefs = test_support.fixture_prefs(self)
        self.dir = tempfile.mkdtemp(prefix="amaze_info_")
        self.addCleanup(shutil.rmtree, self.dir, True)

    def at(self, name: str) -> str:
        return os.path.join(self.dir, name)

    def materials(self):
        model = library.MaterialLibrary(self.prefs)
        return model, section(material_section.MaterialSection, model)

    def folder_of(self, model, mat_id: str) -> str:
        return model.asset_directories(mat_id)["folder"]

    def gated(self, module, answer):
        """`module.read` replaced by a Gate until the test ends, its threads waited for."""
        gate = Gate(answer)
        patch = mock.patch.object(module, "read", gate)
        patch.start()
        self.addCleanup(patch.stop)
        self.addCleanup(test_support.pump_until, lambda: not file_info.engine._threads, 5.0)
        self.addCleanup(gate.release.set)
        return gate

    def late_answer(self, reader, first, second) -> list:
        """The keys `reader` emits when the first answer is on its way as the second ask comes."""
        got = []
        reader.ready.connect(lambda key, _answer: got.append(key))
        first()
        self.assertTrue(file_info.engine._threads[-1].wait(3000), "the first read did not end")
        second()    # before the first answer, already sent, reaches the UI thread
        self.assertTrue(test_support.pump_until(lambda: not file_info.engine._threads, 3.0))
        test_support.pump_until(lambda: False, 0.2)
        return got

    def usd_with_payload(self) -> str:
        put(self.dir, "inner.usda", '#usda 1.0\n(\n    defaultPrim = "root"\n)\n'
            'def Xform "root"\n{\n    def Xform "b" {}\n    def Xform "c" {}\n}\n')
        return put(self.dir, "shot.usda", '#usda 1.0\n(\n    defaultPrim = "a"\n'
                   '    startTimeCode = 1\n    endTimeCode = 240\n    timeCodesPerSecond = 24\n'
                   '    upAxis = "Z"\n    metersPerUnit = 0.01\n)\n'
                   'def Xform "a" (\n    payload = @./inner.usda@\n)\n{\n}\ndef Xform "d" {}\n')

    def box(self, name: str = "box.bgeo.sc") -> str:
        geometry = hou.Geometry()
        hou.sopNodeTypeCategory().nodeVerbs()["box"].execute(geometry, [])
        geometry.saveToFile(self.at(name))
        return self.at(name)


class FactsTest(_Info):

    def test_in01_showing_facts_or_a_picture_writes_nothing(self):
        files = [picture(self.at("a.exr"), 64, 32, kind=oiio.HALF), picture(self.at("b.png"), 8, 8),
                 picture(self.at("c.tx"), 64, 64, mips=True), self.box(), self.usd_with_payload()]
        model, materials = self.materials()
        row = model.find_asset_row_by_id(METAL)
        os.makedirs(os.path.join(self.folder_of(model, METAL), "textures"))
        shutil.copy(files[1], os.path.join(self.folder_of(model, METAL), "textures", "t.png"))
        model._assets[row]._extra["textures"] = [texstore.OWN_PREFIX + "textures/t.png"]
        before = every_file(self.dir), every_file(self.prefs.dir)
        for path in files:
            file_info.read(file_info.request_for_file(path))
            image_preview.read(path, 32)
        subject = materials.info_subject(materials.index(row))
        file_info.read(subject.request)
        rows = [materials.index(r) for r in range(model.rowCount())]
        file_info.read(materials.info_subject_for(rows).request)
        self.assertEqual(before, (every_file(self.dir), every_file(self.prefs.dir)))

    @contextlib.contextmanager
    def disk_touches(self, folders):
        """(call, path, thread) of every folder read or stat inside `folders` while the block runs."""
        seen, real = [], {name: getattr(os, name) for name in ("scandir", "listdir", "stat")}

        def recorded(name):
            def call(path=".", *args, **named):
                if isinstance(path, (str, os.PathLike)) and os.fspath(path).startswith(tuple(folders)):
                    seen.append((name, os.fspath(path), threading.current_thread()))
                return real[name](path, *args, **named)
            return call
        with contextlib.ExitStack() as patches:
            for name in real:
                patches.enter_context(mock.patch.object(os, name, recorded(name)))
            yield seen

    def folders_are_read_on_the_worker_only(self):
        """One material, one node and several materials: no folder read while the request is made."""
        model, materials = self.materials()
        cops = cop_library.CopLibrary(self.prefs)
        nodes = section(node_section.CopSection, cops)
        node = cops._append_record(cops._asset_from_row({"id": "node01", "name": "Rig"}))
        metal, bricks = (model.find_asset_row_by_id(mat_id) for mat_id in (METAL, BRICKS))
        os.makedirs(os.path.join(self.folder_of(model, METAL), "textures"))
        picture(os.path.join(self.folder_of(model, METAL), "textures", "t.png"), 8, 8)
        model._assets[metal]._extra["textures"] = [texstore.OWN_PREFIX + "textures/t.png"]
        put(self.folder_of(cops, "node01"), "node01.mat", b"n")
        folders = [self.folder_of(model, METAL), self.folder_of(model, BRICKS), self.folder_of(cops, "node01")]
        for what, make in (
                ("one material", lambda: materials.info_subject(materials.index(metal))),
                ("one node", lambda: nodes.info_subject(nodes.index(node))),
                ("two materials", lambda: materials.info_subject_for(
                    [materials.index(metal), materials.index(bricks)]))):
            with self.subTest(selected=what), self.disk_touches(folders) as seen:
                subject = make()
                self.assertEqual([], [touch[:2] for touch in seen], "the disk was read to make the request")
                got, reader = [], file_info.Reader()
                reader.ready.connect(lambda key, rows, got=got: got.append(dict(rows)))
                reader.ask(subject.key, subject.request)
                self.assertTrue(test_support.pump_until(lambda: got, 3.0))
                self.assertIn("Size", got[0])
                self.assertTrue([touch for touch in seen if touch[0] == "scandir"], "premise: no folder read")
                self.assertNotIn(threading.main_thread(), [touch[2] for touch in seen])

    def test_in10_reading_facts_never_holds_up_houdini(self):
        self.folders_are_read_on_the_worker_only()
        self.assertEqual(10000, file_info.TOOL_TIMEOUT_MS)
        hung = [test_support.plain_python(), "-c", "import time; time.sleep(30)"]
        with mock.patch.object(file_info, "TOOL_TIMEOUT_MS", 300):
            start = time.monotonic()
            self.assertIsNone(file_info.run_tool(hung[0], hung[1:], lambda: False))
        self.assertLess(time.monotonic() - start, 3.0, "a hung tool held the read up")
        self.assertFalse([p for p in houdini_tools._ABANDONED if list(p.args) == hung], "not killed")
        rows = dict(file_info.read(file_info.request_for_file(self.usd_with_payload())))
        self.assertEqual("2", rows["Prims"], "the USD file was opened with its payload")    # /a and /d

        gate = self.gated(file_info, [("Read", "rows")])
        got, reader = [], file_info.Reader()
        reader.ready.connect(lambda key, rows: got.append(key))
        reader.ask("a", file_info.Request(file_info.KIND_SIZES, ("/a",)))
        self.assertTrue(test_support.pump_until(lambda: gate.calls, 2.0))
        reader.ask("b", file_info.Request(file_info.KIND_SIZES, ("/b",)))
        self.assertTrue(gate.calls[0][2].wait(2.0), "a changed selection did not stop the read")
        self.assertTrue(test_support.pump_until(lambda: len(gate.calls) == 2, 2.0))
        self.assertIsNot(threading.main_thread(), gate.calls[1][1], "read on the UI thread")
        file_info.engine.shutdown()    # what quitting Houdini runs
        self.assertTrue(gate.calls[1][2].is_set(), "quitting did not stop the read")
        test_support.pump_until(lambda: False, 0.2)
        self.assertEqual([], got)
        for key in "xy":    # y is kept while x ends, and the quit comes first
            reader.ask(key, file_info.Request(file_info.KIND_SIZES, ("/" + key,)))
            self.assertTrue(test_support.pump_until(lambda: len(gate.calls) == 3, 2.0))
        file_info.engine.shutdown()
        test_support.pump_until(lambda: False, 0.2)
        self.assertEqual(3, len(gate.calls), "a read started after the quit stopped every read")

        stepping, release, asked, shown = file_info.Reader(), threading.Event(), [], []
        stepping.ready.connect(lambda key, rows: shown.append(key))
        self.addCleanup(release.set)

        def decode(request, cancelled=None):    # a large EXR's decode, which no cancel reaches
            asked.append(request.paths[0])
            release.wait(5.0)
            return []
        with mock.patch.object(file_info, "read", decode):
            for key in "def":    # stepping through three files while the first decodes
                stepping.ask(key, file_info.Request(file_info.KIND_SIZES, ("/" + key,)))
                test_support.pump_until(lambda: asked, 2.0)
            test_support.pump_until(lambda: False, 0.2)
            self.assertEqual((["/d"], 1), (asked, len(file_info.engine._threads)),
                             "a second decode ran beside the first")
            release.set()
            self.assertTrue(test_support.pump_until(lambda: shown, 3.0))
        self.assertEqual((["/d", "/f"], ["f"]), (asked, shown))

        gate = self.gated(file_info, [("Read", "rows")])
        panel = test_support.fixture_qml_pane(self)
        info, state = panel.pane.info, panel.state
        state.showInSidePane("info")
        state.snapSidePane(True)
        state.clickTile(1, 0)
        name = state.gridModel.index(1, 0).data()
        test_support.pump_until(lambda: False, 0.2)
        self.assertEqual((name, []), (info.header()["name"], gate.calls), "the header bar alone read a file")
        state.snapSidePane(False)
        self.assertTrue(test_support.pump_until(lambda: gate.calls, 2.0), "the pane opened again read nothing")
        state.showSidePane(False)
        self.assertTrue(gate.calls[0][2].wait(2.0), "closing the pane did not stop the read")
        gate.calls.clear()
        subject = file_info.Subject("c", "c", "", request=file_info.Request(file_info.KIND_SIZES, ("/c",)))
        info.set_subject(subject)
        test_support.pump_until(lambda: False, 0.2)
        self.assertEqual([], gate.calls, "the closed pane read a file")
        info.set_open(True)
        info.set_subject(subject)
        self.assertTrue(test_support.pump_until(lambda: gate.calls, 2.0))
        info.set_open(False)
        self.assertTrue(gate.calls[0][2].wait(2.0), "closing the pane did not stop the read")

    def test_in20_facts_for_an_earlier_selection_are_never_shown(self):
        reader, sizes = file_info.Reader(), file_info.Request(file_info.KIND_SIZES, (self.box(),))
        self.assertEqual(["b"], self.late_answer(reader, lambda: reader.ask("a", sizes),
                                                 lambda: reader.ask("b", sizes)))
        for name in ("one.png", "two.png"):
            picture(self.at(name), 8, 8)
        panel = test_support.fixture_qml_pane(self)
        pane, state, folder = panel.pane, panel.state, hostos.canonical_path_key(self.dir).rstrip("/") + "/"
        self.assertTrue(pane.file_folders_model.add_folder(folder))
        pane.choose_tab("file")
        pane.sections["file"].select_sidebar_key(folder)
        files = test_support.listed(pane.file_files_model)
        pane.info.set_open(True)
        pane.comments.set_open(True)
        one = files.index(test_support.file_row(files, self.at("one.png")), 0)
        state.clickTile(state.gridModel.mapFromSource(one).row(), 0)
        state.toggleImageView()
        seen = []
        for gone in (False, True):    # Refresh with the file still there, then with it deleted
            if gone:    # after every read of it: Windows deletes no file a read has open
                engines = (file_info.engine, thumbnails.engine)
                self.assertTrue(test_support.pump_until(lambda: not thumbnails.engine._convert_queue
                                                        and not any(e._threads for e in engines)),
                                "a read of one.png never ended")
                os.remove(self.at("one.png"))
            state.refreshSection()
            test_support.listed(files)
            seen.append((len(pane.sections["file"].grid_selection()), pane.info.header()["name"],
                         pane.comments.header()["name"], pane.image_view.is_open()))
        nothing = pane.info.NOTHING[0]
        self.assertEqual([(1, "one", "one.png", True), (0, nothing, nothing, False)], seen,
                         "(after each Refresh: selected tiles, Info's name, Comments' name, the image view open)")

    def test_in21_a_materials_or_nodes_size_is_its_whole_folder(self):
        model, materials = self.materials()
        cops = cop_library.CopLibrary(self.prefs)
        nodes = section(node_section.CopSection, cops)
        node_row = cops._append_record(cops._asset_from_row({"id": "node01", "name": "Rig"}))
        for (model_of, chosen, mat_id) in ((model, materials, METAL), (cops, nodes, "node01")):
            folder = self.folder_of(model_of, mat_id)
            for name, size in (("%s.json" % mat_id, 89), ("%s.mat" % mat_id, 120), ("%s.png" % mat_id, 70),
                               ("versions/%s_1.mat" % mat_id, 200), ("versions/versions.json", 90),
                               ("%s.usd" % mat_id, 50), ("textures/wood.png", 100), ("source.zip", 170),
                               ("comments/shot.png", 60)):
                put(folder, name, b"x" * size)    # under 1 KB the row counts bytes: every file shows
            whole = sum(len(data) for data in every_file(folder).values())
            row = model_of.find_asset_row_by_id(mat_id) if model_of is model else node_row
            with self.subTest(section=model_of.DB_FILENAME):
                self.assertEqual(949, whole, "a file of the folder is not counted above")
                subject = chosen.info_subject(chosen.index(row))
                shown = subject.rows(file_info.read(subject.request))
                self.assertEqual(("Size", wording.byte_size(whole)), shown[2 if "Date" in dict(shown) else 1],
                                 "Size is not below the name and the date")
                self.assertNotIn("Size", dict(subject.rows()), "Size has a row before it is known")
                info = test_support.fixture_pane(self).info
                info.set_open(True)
                info.set_subject(subject)
                self.assertTrue(test_support.pump_until(lambda: info.rows() == shown, 3.0))
                put(folder, "versions/late.mat", b"x" * 20)
                info.set_subject(chosen.info_subject(chosen.index(row)))    # what a Refresh runs
                self.assertEqual(shown, info.rows(), "the rows went away while the folder is read again")
                self.assertTrue(test_support.pump_until(
                    lambda: dict(info.rows()).get("Size") == wording.byte_size(whole + 20), 3.0),
                    "a Refresh kept the old Size")
                info.set_open(False)

    def test_in22_a_material_shows_its_textures_and_the_largest(self):
        model, materials = self.materials()
        row = model.find_asset_row_by_id(METAL)
        folder = self.folder_of(model, METAL)
        os.makedirs(os.path.join(folder, "textures"))
        picture(os.path.join(folder, "textures", "a.png"), 64, 32)
        picture(os.path.join(folder, "textures", "b.exr"), 40, 40, kind=oiio.HALF)
        model._assets[row]._extra["textures"] = [
            texstore.OWN_PREFIX + "textures/" + name for name in ("a.png", "b.exr", "gone.png")]
        subject = materials.info_subject(materials.index(row))
        self.assertEqual([("Textures", "2 files"), ("Largest Texture", "64 x 32")],
                         file_info.read(subject.request)[1:])    # below Size

    def test_in23_an_asset_shows_its_name_date_licence_version_and_id(self):
        model, materials = self.materials()
        row = model.find_asset_row_by_id(METAL)
        before = materials.info_subject(materials.index(row))
        self.assertEqual((("Name", "Metal"), ("Date", "2026-01-27")), before.before[:2])
        self.assertEqual((("ID", METAL),), before.after, "an empty licence or version has a row")
        self.assertEqual(1, versions.create_version(self.prefs, METAL), "premise: no version in use")
        for named, shown in (("glossy", (("Version", "glossy"),)), ("Metal", ())):
            self.assertTrue(versions.rename_version(self.prefs, METAL, 1, named))
            model, materials = self.materials()
            model._assets[model.find_asset_row_by_id(METAL)].license = "MIT"
            after = materials.info_subject(materials.index(model.find_asset_row_by_id(METAL))).after
            with self.subTest(version=named):
                self.assertEqual(shown + (("License", "MIT"), ("ID", METAL)), after)

    def test_in24_each_section_shows_its_own_facts(self):
        model, materials = self.materials()
        facts = materials.info_subject(materials.index(model.find_asset_row_by_id(METAL))).before
        self.assertIn(("Renderer", "MaterialX"), facts)
        cops = cop_library.CopLibrary(self.prefs)
        row = cops._append_record(cops._asset_from_row({"id": "n1", "name": "Rig", "renderer": "Cop"}))
        nodes = section(node_section.CopSection, cops)
        self.assertIn(("Context", "Cop"), nodes.info_subject(nodes.index(row)).before)
        snippets = code_library.CodeLibrary(self.prefs)
        mat_id = snippets.add_snippet("int a = 1;\n\nf@x = a;\n", "Sum", "VEX", "", "")
        code = section(code_section.CodeSection, snippets)
        self.assertEqual((("Language", "VEX"), ("Lines", "3")), code.info_subject(
            code.index(snippets.find_asset_row_by_id(mat_id))).before[2:])
        colors = gradient_library.GradientLibrary(self.prefs)
        swatches = [{"name": "Ink", "hex": "#1b1b1b"}, {"name": "Sky", "hex": "#5d7abd"}]
        row = colors._append_record(colors._asset_from_row(
            {"name": "Dusk", "colors": swatches, "ramp": {"keys": [0.0, 1.0], "bases": ["Linear"] * 2,
                                                          "values": [[0, 0, 0], [1, 1, 1]]}}))
        palette = section(color_section.GradientSection, colors)
        self.assertEqual((("Colors", "2"), ("Values", "#1B1B1B  #5D7ABD"), ("Interpolation", "Linear")),
                         palette.info_subject(palette.index(row)).before[1:])

    def test_in25_a_file_shows_its_name_dates_size_format_and_folder(self):
        path = put(self.dir, "cache.bgeo.sc", b"g" * 1536)
        before, after = file_info.file_rows(path, *file_library.name_and_format("cache.bgeo.sc"))
        dated = [("Created", datetime.date.today().isoformat())] if hasattr(os.stat(path),
                                                                         "st_birthtime") else []
        self.assertEqual([("Name", "cache")] + dated + [
            ("Modified", datetime.date.today().isoformat()), ("Size", "1.5 KB"),
            ("Format", "BGEO.SC")], list(before))
        self.assertEqual((("Folder", self.dir),), after)
        self.assertEqual(((("Name", "gone"), ("Format", "PNG")), (("Folder", self.dir),)),
                         file_info.file_rows(self.at("gone.png"), *file_library.name_and_format("gone.png")))

    def test_in26_a_picture_adds_its_header_facts(self):
        exr = picture(self.at("a.exr"), 16, 8, kind=oiio.HALF, compression="zip")
        self.assertEqual({"Dimensions": "16 x 8", "Color Space": "Linear", "Bit Depth": "16 bit float",
                          "Channels": "RGB", "Compression": "ZIP", "MIP Maps": "No"},
                         dict(file_info.read(file_info.request_for_file(exr))))
        tx = dict(file_info.read(file_info.request_for_file(picture(self.at("b.tx"), 64, 64, mips=True))))
        self.assertEqual(("64 x 64", "Yes"), (tx["Dimensions"], tx["MIP Maps"]))
        rat = os.path.join(os.environ["HFS"], "houdini", "pic", "Mandril.rat")    # iinfo reads it
        self.assertEqual([("Dimensions", "256 x 256"), ("Color Space", "sRGB"),
                          ("Bit Depth", "8 bit integer"), ("Channels", "RGBA"), ("MIP Maps", "Yes")],
                         file_info.read(file_info.request_for_file(rat)))

    def test_in27_a_geometry_or_usd_file_adds_its_facts(self):
        rows = dict(file_info.read(file_info.request_for_file(self.box())))
        self.assertEqual(("8", "24", "6 Polygons", "P", "1 x 1 x 1"),
                         (rows["Points"], rows["Vertices"], rows["Primitives"],
                          rows["Attributes"], rows["Dimensions"]))
        self.assertTrue(rows["Saved With"].startswith("Houdini "))
        self.assertEqual([("Prims", "2"), ("Layers", "2"), ("Default Prim", "/a"), ("Up Axis", "Z"),
                          ("Meters Per Unit", "0.01"), ("Frames", "1 - 240, 24 fps")],
                         file_info.read(file_info.request_for_file(self.usd_with_payload())))

    def test_in29_a_usd_file_adds_its_kind_variant_sets_materials_and_missing_files(self):
        for name in ("here.png", "tiles.1001.png"):
            put(self.dir, "tex/" + name, b"x")
        put(self.dir, "part.usda", '#usda 1.0\n(\n    defaultPrim = "part"\n)\ndef Xform "part" {}\n')
        shaders = "".join('            def Shader "%s"\n            {\n                asset inputs:file = @%s@\n'
                          '            }\n' % pair for pair in (
                              ("a", "./tex/here.png"), ("b", "./tex/gone.png"), ("c", "./tex/tiles.<UDIM>.png"),
                              ("d", "./tex/none.<UDIM>.png"), ("e", ""),
                              ("f", "./other/gone.png"), ("g", "./tex/gone.png")))    # another file, b's again
        chair = put(self.dir, "chair.usda", '#usda 1.0\n(\n    defaultPrim = "chair"\n'
                    '    subLayers = [@./gone_layer.usda@]\n)\n'
                    'def Xform "chair" (\n    kind = "component"\n    prepend payload = @./gone_payload.usda@\n'
                    '    prepend variantSets = ["model", "look"]\n)\n{\n'    # the usual asset: both on one prim
                    '    variantSet "model" = {\n        "tall" {\n        }\n        "low" {\n        }\n'
                    '        "wide" {\n        }\n    }\n'
                    '    variantSet "look" = {\n        "oak" {\n        }\n        "pine" {\n        }\n    }\n'
                    '    def "leg" (\n        prepend references = @./part.usda@\n    )\n    {\n    }\n'
                    '    def "seat" (\n        prepend references = @./gone_part.usda@\n    )\n    {\n    }\n'
                    '    def Scope "mtl"\n    {\n        def Material "wood"\n        {\n' + shaders
                    + '        }\n        def Material "cloth"\n        {\n        }\n    }\n}\n')
        rows = dict(file_info.read(file_info.request_for_file(chair)))
        self.assertEqual(("component", "model (3), look (2)", "2",
                          "6: gone_layer.usda, gone_part.usda, gone_payload.usda, gone.png, none.<UDIM>.png, "
                          "gone.png"),
                         tuple(rows.get(label) for label in ("Kind", "Variant Sets", "Materials", "Missing Files")))
        plain = [label for label, _value in file_info.read(file_info.request_for_file(self.usd_with_payload()))]
        self.assertEqual([], [label for label in ("Kind", "Variant Sets", "Materials", "Missing Files")
                              if label in plain], "a file without the fact shows its row")

    def test_in28_several_items_show_their_count_and_their_whole_size(self):
        model, materials = self.materials()
        rows = [model.find_asset_row_by_id(mat_id) for mat_id in (METAL, BRICKS)]
        put(self.folder_of(model, BRICKS), "versions/old.mat", b"v" * 4096)
        subject = materials.info_subject_for([materials.index(row) for row in rows])
        self.assertEqual(("2 items selected", (("Items", "2"),)), (subject.name, subject.before))
        whole = sum(len(data) for mat_id in (METAL, BRICKS)
                    for data in every_file(self.folder_of(model, mat_id)).values())
        self.assertEqual([("Size", wording.byte_size(whole))], file_info.read(subject.request))


class PictureTest(_Info):    # the image view's picture reader, the File section's FI-36 to FI-39

    def test_fi36_reading_a_picture_never_holds_up_houdini(self):
        names = ["R", "G", "B", "A"] + ["pass%d" % n for n in range(6)]
        path = picture(self.at("passes.exr"), 512, 512, 10, oiio.HALF, names=names, mips=True)
        with test_support.pixel_reads() as reads:
            self.assertIsNotNone(image_preview.read(path, 100))
        self.assertEqual([(0, 2, 0, 4)], [read[:4] for read in reads], "512, 256, 128: level 2, RGBA only")
        noise = test_support.noise_png(self.at("noise.png"))
        share = test_support.stopped_share(lambda: image_preview.read(noise, 64))
        self.assertLess(share, 0.5, "the UI thread could not run for %d%% of a read" % (100 * share))

        gate = self.gated(image_preview, None)
        got, reader = [], image_preview.Reader()
        reader.ready.connect(lambda key, image: got.append(key))
        reader.ask("/a.exr", 100)
        self.assertTrue(test_support.pump_until(lambda: gate.calls, 2.0))
        reader.ask("/b.exr", 100)
        self.assertTrue(gate.calls[0][2].wait(2.0), "another picture asked for did not stop the read")
        self.assertTrue(test_support.pump_until(lambda: len(gate.calls) == 2, 2.0))
        self.assertIsNot(threading.main_thread(), gate.calls[1][1], "read on the UI thread")
        file_info.engine.shutdown()    # what quitting Houdini runs
        self.assertTrue(gate.calls[1][2].is_set(), "quitting did not stop the read")
        self.assertEqual([], got)

    def test_fi37_a_picture_is_read_at_the_width_asked_upright_in_its_own_shape(self):
        shaped = image_preview.read(picture(self.at("a.exr"), 400, 200, kind=oiio.HALF), 100)
        self.assertEqual((100, 50), (shaped.width(), shaped.height()))
        picture(self.at("turned.jpg"), 400, 200, Orientation=6)    # stored lying down, turned by its flag
        upright = image_preview.read(self.at("turned.jpg"), 100)
        self.assertEqual((100, 200), (upright.width(), upright.height()))
        stored = image_preview.read(self.at("turned.jpg"), 100, upright=False)    # as the file holds it
        self.assertEqual((200, 100, 6), (stored.width(), stored.height(), image_preview.turn_of(stored)))
        alpha = image_preview.read(picture(self.at("cut.png"), 8, 8, 4), 8)
        self.assertTrue(alpha.hasAlphaChannel())
        mask = picture(self.at("mask.png"), 8, 8, 2, names=["Y", "A"])    # grey with alpha
        self.assertEqual([True, True], [image_preview.read(mask, width).hasAlphaChannel() for width in (8, 4)])
        grey = image_preview.read(picture(self.at("y.exr"), 8, 8, 1, oiio.HALF, names=["Y"]), 8)
        self.assertEqual(QtGui.QImage.Format.Format_Grayscale8, grey.format())
        scene = image_preview.read(picture(self.at("s.exr"), 8, 8, kind=oiio.HALF, value=0.18), 8)
        shown = image_preview.read(picture(self.at("s.tif"), 8, 8, value=0.18), 8)
        self.assertAlmostEqual(46, shown.pixelColor(4, 4).red(), delta=1)    # 0.18 of 255, as it is
        self.assertGreater(scene.pixelColor(4, 4).red(), 80, "scene values skipped the display view")

    def test_fi38_a_late_picture_of_another_file_is_dropped(self):
        first, second = picture(self.at("a.png"), 8, 8), picture(self.at("b.png"), 8, 8)
        reader = image_preview.Reader()
        self.assertEqual([second], self.late_answer(reader, lambda: reader.ask(first, 8),
                                                    lambda: reader.ask(second, 8)))

    def test_fi39_no_decoded_picture_is_kept(self):
        path, widths = self.at("a.png"), []
        reader = image_preview.Reader()
        reader.ready.connect(lambda _path, image: widths.append(image.width()))
        for count, width in enumerate((40, 60), 1):
            picture(path, width, 20)    # the same file, changed
            reader.ask(path, 100)
            self.assertTrue(test_support.pump_until(lambda: len(widths) == count, 3.0))
        self.assertEqual([40, 60], widths, "the picture read before was kept")

if __name__ == "__main__":
    unittest.main()
