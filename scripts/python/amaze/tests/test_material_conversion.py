"""Material conversion: one test per requirement in docs/requirements/material-conversion.md."""

import os
import shutil
import tempfile
import unittest
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")    # BEFORE the app ▸p/first-app-picks-the-platform
from PySide6 import QtGui, QtWidgets

_app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])

import hou  # noqa: E402

from amaze import conversion, messages  # noqa: E402
from amaze.actions import materials as material_actions  # noqa: E402
from amaze.core import guard, library, library_db, library_files, locations, notes  # noqa: E402
from amaze.render import node_paths, nodes  # noqa: E402
from amaze.conversion.materials import Converted, ConversionReport, engine, renderer_api  # noqa: E402
from amaze.tests import faults, test_support  # noqa: E402

TARGET = next((key for key in ("Redshift", "Octane") if test_support.renderer_loaded(key)), "")
needs_a_plugin = unittest.skipUnless(TARGET, "neither Redshift nor Octane is loaded")
BASE = (0.123, 0.456, 0.789)


def every_file(folder: str) -> dict:
    """Every folder and file under `folder`, a file with its bytes; backups keep what a save replaced."""
    found = {}
    for here, folders, names in os.walk(folder):
        relative = os.path.relpath(here, folder).replace(os.sep, "/") + "/"
        found.update((relative + name + "/", None) for name in folders)
        for name in names:
            with open(os.path.join(here, name), "rb") as handle:
                found[relative + name] = handle.read()
    return {path: data for path, data in found.items()
            if not path.startswith(("./" + guard.BACKUP_DIR + "/", guard.BACKUP_DIR + "/"))}


def textured(parent, texture: str):
    """A Karma material: a colour map, and a Karma-only ramp no other renderer takes."""
    builder = nodes.make_karma_builder(parent, "brick_source")
    shader = builder.createNode("mtlxstandard_surface")
    shader.parmTuple("base_color").set(BASE)
    image = builder.createNode("mtlximage")
    image.parm("signature").set("color3")
    image.parm("file").set(texture)
    shader.setNamedInput("base_color", image, 0)
    shader.setNamedInput("coat_color", builder.createNode("kma_rampconst", "karma_ramp"), 0)
    nodes.wire_builder_output(builder, shader)
    return builder


def wires(node) -> dict:
    """{input name: (source node, its output index)} for every wired input of `node`."""
    return {wire.outputName(): (wire.inputNode(), wire.outputIndex())
            for wire in node.inputConnections()}


def redshift_material(parent, shader_type: str = "redshift::StandardMaterial"):
    """A Redshift builder with a `shader_type` shader wired to its surface: (builder, shader)."""
    from amaze.conversion.materials import redshift_writer
    builder = redshift_writer.make_redshift_builder(parent, "rs_source")
    shader = builder.createNode(shader_type)
    nodes.wire_builder_output(builder, shader)
    return builder, shader


ROUGH = 0.37
SMALL = {    # renderer: its shader, roughness and colour input, its image node and that one's file
    "Karma": ("mtlxstandard_surface", "specular_roughness", "base_color", "mtlximage", "file"),
    "Redshift": ("redshift::StandardMaterial", "refl_roughness", "base_color",
                 "redshift::TextureSampler", "tex0"),
    "Octane": ("octane::NT_MAT_STANDARD_SURFACE", "roughness", "baseColor",
               "octane::NT_TEX_IMAGE", "A_FILENAME"),
}
WRITTEN = dict(SMALL, Octane=SMALL["Karma"])    # Octane renders MaterialX in its own builder


def small_material(parent, renderer: str, texture: str):
    """`renderer`'s own builder: a rough surface whose colour is an image of `texture`."""
    from amaze.core import renderers
    from amaze.conversion.materials import redshift_writer
    kind, rough, colour, image_kind, file_parm = SMALL[renderer]
    builder = {"Karma": lambda: nodes.make_karma_builder(parent, "small"),
               "Redshift": lambda: redshift_writer.make_redshift_builder(parent, "small"),
               "Octane": lambda: parent.createNode(renderers.OCTANE.usd_builder)}[renderer]()
    shader, image = builder.createNode(kind), builder.createNode(image_kind)
    shader.parm(rough).set(ROUGH)
    image.parm(file_parm).set(texture)
    shader.setNamedInput(colour, image, 0)
    nodes.wire_builder_output(builder, shader)
    return builder


def crossed(made, renderer: str) -> tuple:
    """What a conversion to `renderer` made: (shader, roughness, the colour's image, its file)."""
    _kind, rough, colour, _image_kind, file_parm = WRITTEN[renderer]
    image = wires(made.shader).get(colour, (None, 0))[0] if made.shader is not None else None
    return (made.shader.type().name() if made.shader is not None else None,
            round(made.shader.parm(rough).eval(), 3) if made.shader is not None else None,
            image.type().name() if image is not None else None,
            image.parm(file_parm).rawValue() if image is not None else None)


class _RedshiftNode:
    """A Redshift node as the reader sees it, for a Houdini without Redshift: type, values, wires."""

    def __init__(self, kind: str, name: str, values=None, wired=None, settings=None):
        self.kind, self._name = kind, name
        self.values, self.wired = values or {}, wired or {}    # {input: tuple}, {input: (node, output)}
        self.settings = settings or {}    # {a parm that is no input: tuple}, each off its default

    def type(self):
        return mock.Mock(**{"name.return_value": self.kind})

    def name(self) -> str:
        return self._name

    def path(self) -> str:
        return "/redshift/" + self._name

    def inputNames(self) -> tuple:
        return tuple(dict.fromkeys((*self.values, *self.wired)))

    def outputNames(self) -> tuple:
        return ("outR", "outG", "outB", "outA")

    def inputConnections(self) -> list:
        return [mock.Mock(**{"inputIndex.return_value": self.inputNames().index(name),
                             "inputNode.return_value": node, "outputIndex.return_value": output})
                for name, (node, output) in self.wired.items()]

    @staticmethod
    def _held(value):
        """One parameter holding the plain `value`, off its default."""
        return mock.Mock(**{"eval.return_value": value, "evalAsString.return_value": str(value),
                            "rawValue.return_value": str(value), "unexpandedString.return_value": str(value),
                            "keyframes.return_value": (), "isAtDefault.return_value": False})

    def parmTuple(self, name: str):
        held = {**self.settings, **self.values}
        return tuple(self._held(value) for value in held[name]) if name in held else None

    def parm(self, name: str):
        return (self.parmTuple(name) or (None,))[0]


class _RedshiftBuilt:
    """What the Redshift writer makes, for a Houdini without Redshift: the builder and each node."""

    def __init__(self, kind: str = "builder"):
        self.kind, self._name, self.removed = kind, kind, False
        self.values, self.wired = {}, {}    # {parm: what was set}, {input: (node, output)}

    def createNode(self, kind: str):
        return _RedshiftBuilt(kind)

    def setName(self, name: str, unique_name: bool = False) -> None:
        self._name = name

    def name(self) -> str:
        return self._name

    def parmTuple(self, name: str):
        held = mock.MagicMock(**{"set.side_effect": lambda value, **how: self.values.update({name: value})})
        held.__len__.return_value = 3
        return held

    parm = parmTuple

    def setNamedInput(self, name: str, node, output: int) -> None:
        self.wired[name] = (node, output)

    def destroy(self) -> None:
        self.removed = True


class _Reader(renderer_api.RendererAPI):
    name = "Reader"

    def available(self):
        return True

    def to_materialx(self, container, builder, report):
        return builder.createNode("mtlxstandard_surface"), None


class _Writer(renderer_api.RendererAPI):
    name = "Writer"

    def available(self):
        return True

    def from_materialx(self, container, parent, name, report):
        self.middle, self.fed = container, nodes.terminal_feed(container)[0].type().name()
        written = parent.createNode("subnet", "written")
        return Converted(written, written, False, report)    # wired False: renders black


class _Convert(unittest.TestCase):
    """A fixture library holding a saved, textured Karma material with a comment and a star."""

    @classmethod
    def setUpClass(cls):
        test_support.pin_env(test_support.class_scope(cls), "OCIO", "/dev/null")    # save_node asks

    def setUp(self):
        test_support.reset_database_singletons()
        self.addCleanup(test_support.reset_database_singletons)
        self.prefs = test_support.fixture_prefs(self)
        self.prefs.render_on_import = 0
        self.model = library.MaterialLibrary(preferences=self.prefs)
        scratch = tempfile.mkdtemp(prefix="amaze_convert_")
        self.addCleanup(shutil.rmtree, scratch, True)
        self.texture = os.path.join(scratch, "brick_albedo.png")
        picture = QtGui.QImage(16, 16, QtGui.QImage.Format.Format_RGB888)
        picture.fill(QtGui.QColor("#a0522d"))
        self.assertTrue(picture.save(self.texture))
        self.source = self.saved()
        self.model.toggle_favs([self.row(self.source)])
        notes.set_note(self.prefs, self.note_key(self.source), [{"t": "text", "text": "keep"}])
        library_db.flush(self.prefs)

    def saved(self, texture: str = ""):
        builder = textured(hou.node("/mat"), texture or self.texture)
        self.addCleanup(test_support.drop_node, builder)
        held = test_support.asset_ids(self.model)
        self.assertEqual("Karma", material_actions.add_asset(
            self.model, builder, "Bricks", "rough,red", name="Brick Wall", license="CC0"))
        return test_support.arrived(self.model, held)[0]

    def row(self, asset) -> int:
        return self.model.find_asset_row_by_id(asset.mat_id)

    def folder(self, asset) -> str:
        return self.model.asset_directories(asset.mat_id)["folder"]

    def note_key(self, asset) -> str:
        return notes.note_key("material", asset.mat_id)

    def convert(self, target: str = ""):
        """Convert the source: (ok, report, the rows it added)."""
        held = test_support.asset_ids(self.model)
        (item, outcome), = material_actions.convert(
            self.model, [self.model.assets[self.row(self.source)]], target or TARGET)
        self.why = outcome.why
        return outcome.made is not None, item.notes, test_support.arrived(self.model, held)

    def as_stored(self) -> dict:
        """The source as the library holds it: its row on disk, its files, its comment."""
        stored = guard.Guard(self.prefs.dir).read(library_files.MATERIALS).document
        return {"row": stored["assets"][str(self.source.mat_id)],
                "files": every_file(self.folder(self.source)),
                "comment": notes.note_for(self.prefs, self.note_key(self.source))}

    def scratch(self):
        """A material network for scene conversions; Redshift's own checks skip without it."""
        if not test_support.renderer_loaded("Redshift"):
            self.skipTest("Redshift is not loaded")
        scratch = hou.node("/obj").createNode("matnet")
        self.addCleanup(test_support.drop_node, scratch)
        return scratch


@needs_a_plugin
class ConvertTest(_Convert):

    def test_mc01_converting_never_changes_the_source(self):
        before = self.as_stored()
        self.assertTrue(self.convert()[0])
        with test_support.full_disk_for(os.path.join(self.prefs.dir, library_files.MATERIALS)):
            self.assertFalse(self.convert()[0])
        held = library_db.guard_of(self.prefs)
        counting = held.disk = faults.FaultDisk()
        self.convert()
        for step in range(1, counting.steps + 1):    # a crash at each step, the write torn
            held.disk = faults.FaultDisk(cut_at=step, torn=True)
            try:
                self.convert()
            except faults.Cut:
                pass
            held.disk = guard.Disk()
            with self.subTest(step=step):
                self.assertEqual(before, self.as_stored())

    def test_mc02_a_conversion_that_fails_adds_nothing(self):
        real_save = nodes.NodeHandler.save_node

        def saved_then_failed(handler, *args, **kwargs):
            real_save(handler, *args, **kwargs)    # the network and the texture copy are staged
            raise OSError("the disk went away")

        failures = {
            "no copy built": mock.patch.object(engine, "convert", return_value=Converted(
                None, None, False, ConversionReport("x"))),
            "the save raised": mock.patch.object(nodes.NodeHandler, "save_node", saved_then_failed),
            "the database is full": test_support.full_disk_for(
                os.path.join(self.prefs.dir, library_files.MATERIALS)),
            "every write fails": mock.patch.object(library_db.guard_of(self.prefs), "disk",
                                                   faults.FaultDisk(full_from=1)),
        }
        before = every_file(self.prefs.dir)
        for why, failing in failures.items():
            with self.subTest(failure=why):
                with failing:
                    ok, _report, added = self.convert()
                self.assertFalse(ok)
                self.assertEqual([], added)
                self.assertEqual(before, every_file(self.prefs.dir))

    def test_mc10_the_copy_is_a_new_material_with_its_own_folder(self):
        folders = {asset.mat_id: self.model.asset_directories(asset.mat_id).get("folder")
                   for asset in self.model.assets}
        others = {mat_id: every_file(folder) for mat_id, folder in folders.items() if folder}
        ok, _report, added = self.convert()
        self.assertTrue(ok)
        copy, = added
        self.assertNotIn(copy.mat_id, folders)
        self.assertNotIn(self.folder(copy), folders.values())
        self.assertTrue(os.path.isfile(os.path.join(self.folder(copy), copy.mat_id + library_files.NETWORK_SUFFIX)))
        self.assertEqual(others, {mat_id: every_file(folders[mat_id]) for mat_id in others})

    def test_mc11_converting_leaves_the_scene_and_its_undo_list_as_they_were(self):
        self.assertTrue(hou.undos.areEnabled(), "premise: this Houdini records undo")

        def scene():
            return sorted(node.path() for node in hou.node("/").allSubChildren())

        before, undo = scene(), hou.undos.undoLabels()
        self.assertTrue(self.convert()[0])
        with mock.patch.object(engine, "convert", side_effect=RuntimeError("the converter broke")):
            self.assertFalse(self.convert()[0])
        self.assertEqual("the converter broke", self.why)
        self.assertEqual(before, scene(), "a scratch network was left in the scene")
        self.assertEqual(undo, hou.undos.undoLabels(), "the conversion is on the undo list")

    def test_mc22_the_copy_is_the_target_renderers_own_builder(self):
        copy, = self.convert()[2]
        handler = nodes.NodeHandler(self.prefs)
        self.assertEqual(TARGET, copy.renderer)
        self.assertEqual({"mat", "lop"}, handler.import_targets(copy))
        ok, reason, made = handler.import_asset_to_scene(copy, target="mat")
        self.assertTrue(ok, reason)
        self.addCleanup(test_support.drop_node, made[0])
        self.assertEqual(TARGET, nodes.renderer_of(made[0]))
        stage = hou.node("/obj").createNode("lopnet", "convert_probe")
        self.addCleanup(test_support.drop_node, stage)
        shelf = stage.createNode("materiallibrary")
        ok, reason, _made = handler.import_asset_to_scene(copy, target="lop", context_node=shelf)
        self.assertTrue(ok, reason)
        self.assertTrue([prim for prim in shelf.stage().Traverse() if prim.GetTypeName() == "Material"])

    def test_mc23_the_copys_surface_is_wired_or_the_report_says_it_renders_black(self):
        with material_actions.rebuilt(self.prefs, self.source) as (source, scratch):
            made = engine.convert(source, self.source.renderer, TARGET, scratch, "x")
            self.assertTrue(made.wired and nodes.surface_terminal_wired(made.builder))
        registry = {engine.INTERMEDIATE: renderer_api.apis()[engine.INTERMEDIATE],
                    "Reader": _Reader(), "Writer": _Writer()}
        scratch = hou.node("/obj").createNode("matnet")
        self.addCleanup(test_support.drop_node, scratch)
        with mock.patch.dict(renderer_api._registry, registry, clear=True):
            made = engine.convert(scratch, "Reader", "Writer", scratch, "Unwired")
        self.assertEqual([engine.UNWIRED], made.report.skipped)
        with self.subTest("the surface converted is the one wired to the surface output"):
            scratch = self.scratch()
            karma = nodes.make_karma_builder(scratch, "two_surfaces")
            karma.createNode("mtlxstandard_surface", "decoy")
            wired = karma.createNode("mtlxstandard_surface", "wired")
            wired.parmTuple("base_color").set(BASE)
            nodes.wire_builder_output(karma, wired)
            made = engine.convert(karma, "Karma", "Redshift", scratch, "wired")
            self.assertEqual(BASE, tuple(round(v, 3) for v in made.shader.parmTuple("base_color").eval()))
            unwired = nodes.make_karma_builder(scratch, "unwired")
            unwired.createNode("mtlxstandard_surface")
            made = engine.convert(unwired, "Karma", "Redshift", scratch, "unwired")
            self.assertEqual((None, [messages.CONVERSION_NO_WIRED_SURFACE]),
                             (made.shader, made.report.skipped))
            loose = scratch.createNode("subnet", "loose")
            for child in loose.children():
                child.destroy()
            loose.createNode("mtlxstandard_surface")
            self.assertIsNotNone(engine.convert(loose, "Karma", "Redshift", scratch, "loose").shader)
            both = scratch.createNode("collect", "both")    # a preview surface above the MaterialX one
            both.setInput(0, scratch.createNode("usdpreviewsurface"))
            mtlx = scratch.createNode("mtlxstandard_surface")
            mtlx.parmTuple("base_color").set(BASE)
            both.setInput(1, mtlx)
            made = engine.convert(both, "Karma", "Redshift", scratch, "both")
            self.assertEqual(BASE, tuple(round(v, 3) for v in made.shader.parmTuple("base_color").eval()))
            displaced, shader = redshift_material(scratch)
            shader.destroy()
            nodes.wire_builder_output(displaced, None, displaced.createNode("redshift::Displacement"))
            self.assertFalse(nodes.surface_terminal_wired(displaced), "displacement alone read as wired")

    def test_mc24_the_copy_uses_its_own_copies_of_the_textures(self):
        copy, = self.convert()[2]
        own, theirs = self.model.texture_paths(copy), self.model.texture_paths(self.source)
        self.assertEqual(1, len(own))
        self.assertTrue(own[0].startswith(self.folder(copy) + os.sep), own)
        with open(own[0], "rb") as mine, open(theirs[0], "rb") as source:
            self.assertEqual(source.read(), mine.read())
        with self.subTest("a texture read from a COP network: the copy saves its own"):
            cops = hou.node("/obj").createNode("copnet", "mc_cops")
            self.addCleanup(test_support.drop_node, cops)
            self.source = self.saved("op:" + cops.createNode("constant", "plate").path())
            cops.destroy()    # the conversion reads the library's own copy of the network
            scene = set(hou.node("/obj").children())
            copy, = self.convert()[2]
            self.assertEqual(scene, set(hou.node("/obj").children()), "the conversion left a node")
            self.assertTrue(copy.cop_net, "the copy has no COP network of its own")
            self.assertTrue(os.path.isfile(os.path.join(
                self.folder(copy), copy.mat_id + nodes.COMPANION_SUFFIX)))
            ok, reason, made = nodes.NodeHandler(self.prefs).import_asset_to_scene(copy, target="mat")
            self.assertTrue(ok, reason)
            for node in set(hou.node("/obj").children()) - scene:    # the copy's COP network
                self.addCleanup(test_support.drop_node, node)
            self.addCleanup(test_support.drop_node, made[0])
            read = [raw.split("op:", 1)[1] for _parm, raw in node_paths.op_path_parms(made)]
            self.assertTrue(read)
            self.assertEqual([], [path for path in read if not hou.node(path)], "reads nothing")
        with self.subTest("another material's COP network of the same name is not saved into the copy"):
            scene = set(hou.node("/obj").children())
            self.addCleanup(lambda: [test_support.drop_node(node)
                                     for node in set(hou.node("/obj").children()) - scene])

            def colour_saved(colour: str):
                """A material read from a COP network whose plate says `colour`, saved from `brick_source`."""
                cops = hou.node("/obj").createNode("copnet", "mc_" + colour)
                plate = cops.createNode("constant", "plate")
                plate.setComment(colour)
                network = hou.node("/obj").createNode("matnet")    # its own, so the name repeats
                builder = textured(network, "op:" + plate.path())
                held = test_support.asset_ids(self.model)
                material_actions.add_asset(self.model, builder, "", "", name=colour)
                for made in (network, cops):
                    made.destroy()
                return test_support.arrived(self.model, held)[0]

            def plate_read_by(asset) -> str:
                ok, reason, made = nodes.NodeHandler(self.prefs).import_asset_to_scene(asset, target="mat")
                self.assertTrue(ok, reason)
                self.addCleanup(test_support.drop_node, made[0])
                path = next(raw for _parm, raw in node_paths.op_path_parms(made)).split("op:", 1)[1]
                return hou.node(path).comment() if hou.node(path) else "nothing"
            red, blue = colour_saved("red"), colour_saved("blue")
            self.assertEqual("red", plate_read_by(red))
            self.source = blue    # red's network stays in the scene, under the name blue's has too
            copy, = self.convert()[2]
            self.assertEqual(("blue", "blue"), (plate_read_by(copy), plate_read_by(blue)),
                             "(the copy, then the import)")
            in_scene = next(node for node in hou.node("/obj").children()
                            if node.userData(nodes.COMPANION_OF) == str(blue.mat_id))
            in_scene.node("plate").setComment("edited in the scene")
            copy, = self.convert()[2]
            self.assertEqual("blue", plate_read_by(copy), "the copy holds the network edited in the scene")

    def test_mc25_the_copy_keeps_name_categories_tags_and_licence_only(self):
        copy, = self.convert()[2]
        self.assertEqual(("Brick Wall", ["Bricks"], ["rough", "red"], "CC0"),
                         (copy.name, list(copy.categories), list(copy.tags), copy.license))
        self.assertTrue(locations.is_favourite(self.prefs, self.source.mat_id, self.model.DB_FILENAME))
        self.assertFalse(locations.is_favourite(self.prefs, copy.mat_id, self.model.DB_FILENAME))
        self.assertEqual({}, notes.note_for(self.prefs, self.note_key(copy)))

    def test_mc26_what_the_conversion_leaves_out_is_named_in_its_report(self):
        _ok, report, _added = self.convert()
        self.assertTrue([line for line in report.skipped + report.approximated if "karma_ramp" in line],
                        report.summary_lines())
        with self.subTest("a measured metal keeps its weight, thin film and normal"):
            scratch = self.scratch()
            karma = nodes.make_karma_builder(scratch, "metal")
            conductor = karma.createNode("mtlxconductor_bsdf", "gold")
            for name, value in (("weight", 0.8), ("thinfilm_thickness", 500.0), ("thinfilm_ior", 1.6)):
                conductor.parm(name).set(value)
            conductor.parmTuple("roughness").set((0.09, 0.09))    # roughness 0.3, squared
            normal = karma.createNode("mtlxnormalmap")
            normal.setNamedInput("in", karma.createNode("mtlximage"), 0)
            conductor.setNamedInput("normal", normal, 0)
            surface = karma.createNode("mtlxsurface")
            surface.setNamedInput("bsdf", conductor, 0)
            nodes.wire_builder_output(karma, surface)
            made = engine.convert(karma, "Karma", "Redshift", scratch, "gold")
            rs = made.shader
            self.assertEqual((0.8, 500.0, 1.6, 0.3, "redshift::BumpMap"), (
                round(rs.parm("base_color_weight").eval(), 3), round(rs.parm("thinfilm_thickness").eval(), 3),
                round(rs.parm("thinfilm_ior").eval(), 3), round(rs.parm("refl_roughness").eval(), 3),
                wires(rs).get("bump_input", (normal,))[0].type().name()))
            self.assertTrue([line for line in made.report.approximated if "gold" in line])
            self.assertIsNotNone(karma.node("gold"), "the source's conductor was changed")
        with self.subTest("a Redshift height bump goes through the bump node and is named"):
            scratch = self.scratch()
            builder, shader = redshift_material(scratch)
            dents = builder.createNode("redshift::BumpMap", "dents")
            dents.parm("inputType").set("0")    # Height Field, the node's default
            dents.parm("scale").set(0.25)
            dents.setNamedInput("input", builder.createNode("redshift::TextureSampler"), 0)
            shader.setNamedInput("bump_input", dents, 0)
            made = engine.convert(builder, "Redshift", "Karma", scratch, "dented")
            bump = wires(made.shader)["normal"][0]
            self.assertEqual(("mtlxbump", 0.25, "mtlximage"), (
                bump.type().name().split("::")[0], round(bump.parm("scale").eval(), 3),
                wires(bump).get("height", (bump,))[0].type().name().split("::")[0]))
            self.assertTrue([line for line in made.report.approximated if "dents" in line])
            with self.subTest("and back to Redshift as a Bump Map in Height Field mode"):
                back = engine.convert(made.builder, "Karma", "Redshift", scratch, "dented_again")
                dents = wires(back.shader).get("bump_input", (back.shader,))[0]
                self.assertEqual(("redshift::BumpMap", "0", 0.25, "redshift::TextureSampler"), (
                    dents.type().name(), dents.parm("inputType").evalAsString(),
                    round(dents.parm("scale").eval(), 3),
                    wires(dents).get("input", (dents,))[0].type().name()))
                self.assertTrue([line for line in back.report.approximated
                                 if "may not mean the same distance" in line])
        with self.subTest("every Standard Surface input with a Redshift twin crosses both ways"):
            scratch = self.scratch()
            karma = nodes.make_karma_builder(scratch, "glass")
            surface = karma.createNode("mtlxstandard_surface", "glass")
            for name, value in (("transmission_depth", 0.08), ("transmission_dispersion", 54.0),
                                ("thin_walled", 1), ("transmission_scatter_anisotropy", 0.5),
                                ("subsurface_anisotropy", 0.3), ("coat_affect_color", 0.6)):
                surface.parm(name).set(value)
            surface.parmTuple("transmission_scatter").set((0.2, 0.3, 0.4))
            coat = karma.createNode("mtlxnormalmap", "coat_bumps")
            coat.setNamedInput("in", karma.createNode("mtlximage", "coat_texture"), 0)
            surface.setNamedInput("coat_normal", coat, 0)
            surface.setNamedInput("tangent", karma.createNode("mtlxtangent", "brush"), 0)
            nodes.wire_builder_output(karma, surface)
            made = engine.convert(karma, "Karma", "Redshift", scratch, "glass")
            rs = made.shader
            self.assertEqual((0.08, 54.0, 1, (0.2, 0.3, 0.4), 0.5, 0.3, "redshift::BumpMap"), (
                round(rs.parm("ss_depth").eval(), 3), round(rs.parm("refr_abbe").eval(), 3),
                rs.parm("refr_thin_walled").eval(),
                tuple(round(v, 3) for v in rs.parmTuple("ss_scatter_color").eval()),
                round(rs.parm("ss_phase").eval(), 3), round(rs.parm("ms_phase").eval(), 3),
                wires(rs).get("coat_bump_input", (rs,))[0].type().name()))
            for name in ("coat_affect_color", "tangent"):
                self.assertTrue([line for line in made.report.skipped if name in line],
                                (name, made.report.summary_lines()))
            back = engine.convert(made.builder, "Redshift", "Karma", scratch, "glass_again").shader
            self.assertEqual((0.08, 54.0, 1, 0.5, 0.3), (
                round(back.parm("transmission_depth").eval(), 3),
                round(back.parm("transmission_dispersion").eval(), 3), back.parm("thin_walled").eval(),
                round(back.parm("transmission_scatter_anisotropy").eval(), 3),
                round(back.parm("subsurface_anisotropy").eval(), 3)))
            builder, shader = redshift_material(scratch)
            shader.parmTuple("overall_color").set((0.5, 0.5, 0.5))
            made = engine.convert(builder, "Redshift", "Karma", scratch, "tinted")
            self.assertTrue([line for line in made.report.skipped if "overall_color" in line],
                            made.report.summary_lines())
        with self.subTest("a Place2D crosses onto the Texture Sampler, or is named"):
            self.place2d_to_sampler()
        with self.subTest("a Change Range reaches Karma on the slots the remap uses"):
            scratch = self.scratch()
            builder, shader = redshift_material(scratch)
            displace = builder.createNode("redshift::Displacement", "centred")
            displace.parm("newrange_min").set(-0.5)
            displace.parm("newrange_max").set(0.5)
            displace.setNamedInput("texMap", builder.createNode("redshift::TextureSampler"), 0)
            nodes.wire_builder_output(builder, shader, displace)
            remap = engine.convert(builder, "Redshift", "Karma", scratch, "centred").builder
            remap, = [node for node in remap.allSubChildren() if node.type().name() == "mtlxremap"]
            self.assertEqual(("default", -0.5, 0.5), (    # the float height makes it a float remap
                remap.parm("signature").eval(), remap.parm("outlow").eval(), remap.parm("outhigh").eval()))
        with self.subTest("a promoted control crosses with its value and is named"):
            scratch = self.scratch()
            builder, shader = redshift_material(scratch)
            shader.parm("refl_roughness").set(0.45)
            shader.insertParmGenerator("refl_roughness", hou.vopParmGenType.Parameter, True)
            made = engine.convert(builder, "Redshift", "Karma", scratch, "controlled")
            held = wires(made.shader).get("specular_roughness", (made.shader,))[0]    # a constant
            self.assertEqual(0.45, round((held.parm("value") or made.shader.parm(
                "specular_roughness")).eval(), 3))
            self.assertTrue([line for line in made.report.skipped if "promoted control" in line])
            karma = nodes.make_karma_builder(scratch, "controlled_karma")
            surface = karma.createNode("mtlxstandard_surface")
            nodes.wire_builder_output(karma, surface)
            control = surface.insertParmGenerator("specular_roughness", hou.vopParmGenType.Parameter, True)
            control.parm("parmscope").set("subnet")    # the control is the builder's own
            karma.parm(control.parm("parmname").eval()).set(0.9)
            made = engine.convert(karma, "Karma", "Redshift", scratch, "controlled_rs")
            rough = round(made.shader.parm("refl_roughness").eval(), 3)
            made.builder.parm(control.parm("parmname").eval()).set(0.2)    # the copy has the same control
            self.assertEqual((0.9, 0.2), (rough, round(made.shader.parm("refl_roughness").eval(), 3)))
            self.assertEqual([], [line for line in made.report.skipped if "promoted control" in line])
        with self.subTest("a mix of two surfaces becomes a Material Blender"):
            scratch = self.scratch()
            karma = nodes.make_karma_builder(scratch, "blend")
            red, blue = (karma.createNode("mtlxstandard_surface", name) for name in ("red", "blue"))
            blend = karma.createNode("mtlxmix", "blend")
            blend.setNamedInput("bg", red, 0)
            blend.setNamedInput("fg", blue, 0)
            blend.parm("mix").set(0.3)
            nodes.wire_builder_output(karma, blend)
            blender = engine.convert(karma, "Karma", "Redshift", scratch, "blend").shader
            self.assertEqual(("redshift::MaterialBlender", "red", "blue", (0.3, 0.3, 0.3)), (
                blender.type().name(), wires(blender)["baseColor"][0].name(),
                wires(blender)["layerColor1"][0].name(),
                tuple(round(v, 3) for v in blender.parmTuple("blendColor1").eval())))
        with self.subTest("a second bump on the Redshift output is named"):
            scratch = self.scratch()
            builder, shader = redshift_material(scratch)
            scratches = builder.createNode("redshift::BumpMap", "scratches")
            scratches.setNamedInput("input", builder.createNode("redshift::TextureSampler"), 0)
            shader.setNamedInput("bump_input", scratches, 0)
            dents = builder.createNode("redshift::BumpMap", "dents")
            dents.setNamedInput("input", builder.createNode("redshift::TextureSampler"), 0)
            terminal = nodes.redshift_terminal(builder)
            terminal.setNamedInput(next(name for name in terminal.inputNames() if "ump" in name), dents, 0)
            made = engine.convert(builder, "Redshift", "Karma", scratch, "two_bumps")
            self.assertTrue([line for line in made.report.skipped if "dents" in line],
                            made.report.summary_lines())
        with self.subTest("a measured metal in a BSDF mix is named, not orphaned"):
            from amaze.conversion.materials import materialx
            scratch = self.scratch()
            karma = nodes.make_karma_builder(scratch, "worn")
            gold = karma.createNode("mtlxconductor_bsdf", "gold")
            mix = karma.createNode("mtlxmix", "worn_gold")
            mix.setNamedInput("fg", gold, 0)
            mix.setNamedInput("bg", karma.createNode("mtlxoren_nayar_diffuse_bsdf", "paint"), 0)
            report = ConversionReport("worn")
            materialx.metals(karma, report)
            self.assertEqual([], [node.name() for node in karma.children()
                                  if node.type().name() == "mtlxstandard_surface"])
            self.assertTrue([line for line in report.skipped if "gold" in line and "worn_gold" in line])
        with self.subTest("a node Octane's builder refuses takes its wires with it"):
            if not test_support.renderer_loaded("Octane"):
                self.skipTest("Octane is not loaded")
            from amaze.conversion.materials import octane
            scratch = hou.node("/obj").createNode("matnet")
            self.addCleanup(test_support.drop_node, scratch)
            karma = nodes.make_karma_builder(scratch, "ramped")
            surface = karma.createNode("mtlxstandard_surface")
            ramp = karma.createNode("kma_rampconst", "ramp")
            split = karma.createNode("mtlxseparate2", "split")
            split.setNamedInput("in", karma.createNode("mtlxtexcoord"), 0)
            ramp.setNamedInput("t", split, 1)
            surface.setNamedInput("base_color", ramp, 0)
            nodes.wire_builder_output(karma, surface)
            octane.resolve(karma, ConversionReport("ramped"))
            self.assertNotIn("base_color", wires(surface), "the ramp's driver took its place")

    def place2d_to_sampler(self):
        """A Place2D and a rotate on a Karma image, against the sampler formula. ▸r/rs-sampler-uv"""
        import math

        def turn(degrees, xy):
            cos, sin = math.cos(math.radians(degrees)), math.sin(math.radians(degrees))
            return (cos * xy[0] - sin * xy[1], sin * xy[0] + cos * xy[1])

        def sampler_uv(sampler, uv):
            scale, offset = sampler.parmTuple("scale").eval(), sampler.parmTuple("offset").eval()
            turned = turn(sampler.parm("rotate").eval(), (uv[0] - 0.5, uv[1] - 0.5))
            return tuple(s * (t + 0.5 + o) for s, t, o in zip(scale, turned, offset))

        def place2d_uv(scale, rotate, offset, uv):    # SRT: rotate((uv - pivot) / scale) - offset
            turned = turn(-rotate, (uv[0] / scale[0], uv[1] / scale[1]))
            return (turned[0] - offset[0], turned[1] - offset[1])

        scratch = self.scratch()
        for scale, rotate, offset, index, holds in (((2.0, 2.0), 45.0, (0.1, 0.2), 0, True),
                                                    ((2.0, 1.0), 30.0, (0.0, 0.0), 0, False),
                                                    ((1.0, 1.0), 0.0, (0.0, 0.0), 1, True)):
            karma = nodes.make_karma_builder(scratch, "placed")
            surface = karma.createNode("mtlxstandard_surface")
            image = karma.createNode("mtlximage", "bricks")
            place = karma.createNode("mtlxplace2d", "placement")
            place.parmTuple("scale").set(scale)
            place.parm("rotate").set(rotate)
            place.parmTuple("offset").set(offset)
            texcoord = karma.createNode("mtlxtexcoord")
            texcoord.parm("index").set(index)
            place.setNamedInput("texcoord", texcoord, 0)
            image.setNamedInput("texcoord", place, 0)
            surface.setNamedInput("base_color", image, 0)
            nodes.wire_builder_output(karma, surface)
            made = engine.convert(karma, "Karma", "Redshift", scratch, "placed")
            sampler = wires(made.shader)["base_color"][0]
            named = [line for line in made.report.skipped if '"bricks"' in line]
            with self.subTest(scale=scale, rotate=rotate, index=index):
                if holds:
                    for uv in ((0.0, 0.0), (1.0, 0.0), (0.3, 0.7)):
                        self.assertEqual(tuple(round(v, 4) for v in place2d_uv(scale, rotate, offset, uv)),
                                         tuple(round(v, 4) for v in sampler_uv(sampler, uv)))
                self.assertEqual(not holds or bool(index), bool(named), made.report.summary_lines())

    def animated(self, shader_type: str = "redshift::StandardMaterial"):
        """A Redshift material in motion, with controls of its own: (network, builder, shader)."""
        scratch = self.scratch()
        self.addCleanup(hou.setFrame, hou.frame())
        hou.setFrame(1)
        builder, shader = redshift_material(scratch, shader_type)
        controls = builder.parmTemplateGroup()
        controls.append(hou.FloatParmTemplate("wear", "Wear", 1))
        controls.append(hou.StringParmTemplate("map", "Map", 1))
        builder.setParmTemplateGroup(controls)
        for frame, value in ((1, 0.1), (25, 0.7)):
            for parm in (builder.parm("wear"), shader.parm("refl_roughness")):
                parm.setKeyframe(hou.Keyframe(value, hou.frameToTime(frame)))
        return scratch, builder, shader

    def test_mc46_an_animated_or_linked_value_stays_animated_or_linked(self):
        scratch, builder, shader = self.animated()
        outside = hou.node("/obj").createNode("null", "mc46")
        self.addCleanup(test_support.drop_node, outside)
        builder.parm("map").set(self.texture)
        shader.parm("refl_weight").setExpression("$F/100")
        shader.parm("coat_weight").set(builder.parm("wear"))
        shader.parm("sheen_weight").setExpression('ch("../wear")*0.5')
        shader.parm("ms_amount").set(outside.parm("tx"))
        sampler = builder.createNode("redshift::TextureSampler")
        sampler.parm("tex0").set('`chs("../map")`')
        sampler.parm("color_multiplierr").setExpression("$F/50")
        shader.setNamedInput("base_color", sampler, 0)

        def values(material, names) -> list:
            """The material's own values at two frames, its outside link moved in between."""
            found = []
            for frame, moved in ((1, 0.2), (25, 0.4)):
                hou.setFrame(frame)
                outside.parm("tx").set(moved)
                found.append([round(material.parm(name).eval(), 3) for name in names])
            hou.setFrame(1)
            return found
        moving = [[0.1, 0.01, 0.1, 0.05, 0.2], [0.7, 0.25, 0.7, 0.35, 0.4]]
        names = {"Karma": ("specular_roughness", "specular", "coat", "sheen", "subsurface"),
                 "Redshift": ("refl_roughness", "refl_weight", "coat_weight", "sheen_weight", "ms_amount")}
        self.assertEqual(moving, values(shader, names["Redshift"]), "premise")
        for source, target in (("Redshift", "Karma"), ("Karma", "Redshift")):
            with self.subTest(target=target):
                made = engine.convert(builder, source, target, scratch, "moving_" + target)
                builder.destroy()    # as a swap does
                builder = made.builder
                self.assertEqual(moving, values(made.shader, names[target]), made.report.summary_lines())
                self.assertEqual([], [line for line in made.report.approximated if "frame" in line])
                images = [node.parm({"Karma": "file", "Redshift": "tex0"}[target])
                          for node in builder.children()
                          if node.type().name() in ("mtlximage", "redshift::TextureSampler")]
                self.assertEqual([self.texture], [parm.evalAsString() for parm in images])
                builder.parm("map").set("other.png")
                self.assertEqual(["other.png"], [parm.evalAsString() for parm in images])
                builder.parm("map").set(self.texture)
                if target == "Karma":
                    tint = next(node for node in builder.children() if node.type().name() == "mtlxmultiply"
                                and "in1" in wires(node) and "image" in wires(node)["in1"][0].type().name())
                    self.assertEqual("$F/50", tint.parm("in2_color3r").expression())

    def test_mc47_a_calculated_value_is_reported_with_the_frame_it_was_read_at(self):
        scratch, builder, shader = self.animated()
        shader.parm("refl_isGlossiness").set(1)
        made = engine.convert(builder, "Redshift", "Karma", scratch, "glossy")
        self.assertEqual((0.9, ()), (round(made.shader.parm("specular_roughness").eval(), 3),
                                     made.shader.parm("specular_roughness").keyframes()))
        self.assertIn(messages.CONVERSION_VALUE_AT_FRAME % (shader.name() + ".refl_roughness", "0.1", 1),
                      made.report.approximated)

    def test_mc48_a_save_names_what_the_builder_for_solaris_has_no_input_for(self):
        classic = self.scratch().createNode("redshift_vopnet", "lit")
        terminal = next(node for node in classic.children() if node.type().name() == "redshift_material")
        glow = classic.createNode("redshift::StandardMaterial", "glow")
        for name in ("Surface", "Shadow"):
            terminal.setNamedInput(name, glow, 0)
        saved = material_actions.add_asset(self.model, classic, "", "", name="Lit")
        self.assertEqual("Redshift", saved)
        self.assertEqual(messages.REBUILT_WITHOUT % ("Lit", messages.REBUILT_OUTPUT % ("Shadow", "glow")), saved.told)

    def test_mc27_one_message_for_the_selection_and_a_failure_stops_nothing(self):
        second, real = self.saved(), material_actions.add_asset

        def failing_the_first(error):
            """The first copy's save raises `error`, the others are saved."""
            errors = [error]

            def save(*args, **kwargs):
                if errors:
                    raise errors.pop()
                return real(*args, **kwargs)
            return mock.patch.object(material_actions, "add_asset", save)

        held = test_support.asset_ids(self.model)
        with failing_the_first(RuntimeError("boom")):
            message, details, complete = material_actions.convert_rows(
                self.model, [self.source.mat_id, second.mat_id, "gone"], TARGET)
        self.assertEqual(messages.CONVERSION_SUMMARY % (1, 2, "MaterialX", TARGET), message)
        self.assertFalse(complete)
        self.assertIn(messages.CONVERSION_CRASHED_LINE % ("Brick Wall", "boom"), details)
        self.assertEqual(1, len(test_support.arrived(self.model, held)), "the second was not converted")
        with self.subTest("an image sequence and a refused save are in that message, no window each"):
            sequence = self.saved(os.path.join(os.path.dirname(self.texture), "brick.$F4.png"))

            with failing_the_first(nodes.SaveRefused("refused")), \
                    mock.patch.object(material_actions.debug, "alert") as alert:
                details = material_actions.convert_rows(
                    self.model, [self.source.mat_id, sequence.mat_id], TARGET)[1]
            alert.assert_not_called()
            self.assertIn(messages.MATERIAL_NOT_UPDATED_LINE % ("Brick Wall", "refused"), details)
            self.assertIn("brick.$F4.png", details)
        with self.subTest("a save the database refused is its line, not a whole conversion"), \
                test_support.full_disk_for(os.path.join(self.prefs.dir, library_files.MATERIALS)), \
                mock.patch.object(material_actions.debug, "_ui") as shown:
            message, details, complete = material_actions.convert_rows(
                self.model, [self.source.mat_id, second.mat_id], TARGET)
            self.assertEqual(messages.CONVERSION_SUMMARY % (0, 2, "MaterialX", TARGET), message)
            self.assertFalse(complete)
            self.assertEqual([messages.ASSET_NOT_SAVED_DATABASE_REFUSED % "Brick Wall"] * 2,
                             details.splitlines())
            shown.status.assert_not_called()

    def test_mc28_redshifts_mix_splitter_and_math_nodes_convert_to_materialx(self):
        from amaze.conversion.materials import redshift_reader
        from amaze.conversion.materials import walker
        scratch = hou.node("/obj").createNode("matnet")
        self.addCleanup(test_support.drop_node, scratch)
        builder = nodes.make_karma_builder(scratch, "from_redshift")

        def colour(name):    # a real source node every Houdini has: a promoted colour
            control = builder.createNode("parameter", name)
            control.parm("parmtype").set("color")
            return control, 0

        def kind(made):
            return made[0].type().name().split("::")[0]

        def held(node, name):
            return tuple(round(value, 4) for value in walker.input_parm(
                node, name, walker.effective_signature(node)).eval())

        split = _RedshiftNode("redshift::RSColorSplitter", "channels", wired={"input": colour("packed")})
        tint = _RedshiftNode("redshift::RSMathMulVector", "tint", {"input2": (0.5, 0.25, 0.125)},
                             {"input1": colour("albedo")})
        blend = _RedshiftNode("redshift::RSColorMix", "blend",
                              {"input1": (0.1, 0.2, 0.3, 1.0), "mixAmount": (0.3,)}, {"input2": colour("dirt")})
        curve = _RedshiftNode("redshift::RSMathPow", "curve", {"exponent": (2.0,)}, {"base": (split, 0)})
        report = ConversionReport("from_redshift")
        reader = redshift_reader.RedshiftReader(builder, report)
        rough, metal = reader.read(split, "data", 1), reader.read(split, "data", 2)
        self.assertIsNotNone(rough, report.summary_lines())
        self.assertEqual(("mtlxseparate3v", 1, 2, "mtlxconstant"), (
            kind(rough), rough[1], metal[1], kind(wires(rough[0])["in"])))
        self.assertEqual(rough[0], metal[0], "one splitter became two")
        self.assertIsNone(reader.read(split, "data", 3))
        self.assertTrue([line for line in report.skipped if "outA" in line], report.summary_lines())
        multiply, mix, power = (reader.read(node, role)[0] for node, role in (
            (tint, "color"), (blend, "color"), (curve, "data")))
        self.assertEqual(
            ("mtlxmultiply", ["in1"], (0.5, 0.25, 0.125), "mtlxmix", ["fg"], (0.1, 0.2, 0.3), (0.3,),
             "mtlxpower", {"in1": (rough[0], 0)}, (2.0,)),
            (kind((multiply,)), sorted(wires(multiply)), held(multiply, "in2"), kind((mix,)),
             sorted(wires(mix)), held(mix, "bg"), held(mix, "mix"),
             kind((power,)), wires(power), held(power, "in2")))
        for category, operation in (("mtlxmultiply", "Mul"), ("mtlxadd", "Add"), ("mtlxsubtract", "Sub"),
                                    ("mtlxdivide", "Div"), ("mtlxmax", "Max"), ("mtlxmin", "Min"),
                                    ("mtlxpower", "Pow"), ("mtlxabsval", "Abs")):
            for form in ("", "Vector"):
                source = _RedshiftNode("redshift::RSMath" + operation + form, operation + form)
                with self.subTest(source=source.kind):
                    self.assertEqual(category, kind(reader.read(source, "data") or (builder,)))
        self.assertEqual([], [line for line in report.skipped if "MaterialX default" in line])
        with self.subTest("a material converted to Redshift converts back node for node"):
            scratch = self.scratch()
            karma = nodes.make_karma_builder(scratch, "sums")
            surface = karma.createNode("mtlxstandard_surface")
            sums = dict(zip(
                ("base_color", "specular_color", "coat_color", "emission_color", "subsurface_color",
                 "sheen_color", "transmission_color", "opacity"),
                ("mtlxmultiply", "mtlxadd", "mtlxsubtract", "mtlxdivide", "mtlxmax", "mtlxmin",
                 "mtlxpower", "mtlxabsval")))
            for name, category in sums.items():
                image, node = karma.createNode("mtlximage"), karma.createNode(category)
                image.parm("signature").set("color3")
                node.setInput(0, image, 0)
                surface.setNamedInput(name, node, 0)
            nodes.wire_builder_output(karma, surface)
            there = engine.convert(karma, "Karma", "Redshift", scratch, "sums")
            back = engine.convert(there.builder, "Redshift", "Karma", scratch, "sums_back")
            self.assertEqual(sums, {name: node.type().name().split("::")[0]
                                    for name, (node, _output) in wires(back.shader).items()},
                             back.report.summary_lines())


class RouteTest(_Convert):

    def test_mc20_a_material_is_converted_only_when_it_can_be(self):
        with mock.patch.object(nodes.NodeHandler, "rebuild_saved",
                               side_effect=AssertionError("built before the reason")):
            with test_support.plugins_loaded():
                ok, _report, added = self.convert("Octane")
            self.assertEqual((False, []), (ok, added))
            self.assertEqual("Octane isn't loaded in this Houdini, so the conversion can't run", self.why)
            ok, _report, added = self.convert("Karma")
        self.assertEqual((False, [], "the material is already MaterialX"), (ok, added, self.why))

    def test_mc21_every_renderer_converts_to_every_other_through_materialx(self):
        keys = conversion.targets(conversion.MATERIAL)
        self.assertEqual(tuple(renderer_api.apis()), keys, "the route table and the renderers' APIs differ")
        with test_support.plugins_loaded(*keys):
            for source in keys:
                for target in keys:
                    with self.subTest(source=source, target=target):
                        self.assertEqual(
                            source != target, not conversion.why_not(conversion.MATERIAL, source, target))
        writer = _Writer()
        registry = {engine.INTERMEDIATE: renderer_api.apis()[engine.INTERMEDIATE],
                    "Reader": _Reader(), "Writer": writer}
        scratch = hou.node("/obj").createNode("matnet")
        self.addCleanup(test_support.drop_node, scratch)
        with mock.patch.dict(renderer_api._registry, registry, clear=True):
            engine.convert(scratch, "Reader", "Writer", scratch, "Through")
        self.assertEqual("mtlxstandard_surface", writer.fed, "the writer was not given MaterialX")
        with self.assertRaises(hou.ObjectWasDeleted):
            writer.middle.path()    # the MaterialX step is removed
        loaded = [key for key in keys if test_support.renderer_loaded(key)]
        for source, target in ((a, b) for a in loaded for b in loaded if a != b):
            with self.subTest("a real material crosses", source=source, target=target):
                made = engine.convert(small_material(scratch, source, self.texture), source,
                                      target, scratch, "%s_to_%s" % (source, target))
                kind, _rough, _colour, image_kind, _file = WRITTEN[target]
                self.assertEqual((kind, ROUGH, image_kind, self.texture), crossed(made, target),
                                 made.report.summary_lines())
                self.assertTrue(made.wired, "the converted surface is not wired to its output")
        with self.subTest("each node crosses once, wired from the output it comes from"):
            scratch = self.scratch()
            rs, shader = redshift_material(scratch)
            sampler = rs.createNode("redshift::TextureSampler")
            for name in ("base_color", "refl_color"):
                shader.setNamedInput(name, sampler, 0)
            made = wires(engine.convert(rs, "Redshift", "Karma", scratch, "from_rs").shader)
            self.assertEqual(made["base_color"], made["specular_color"], "one texture became two")
            karma = nodes.make_karma_builder(scratch, "to_rs")
            surface = karma.createNode("mtlxstandard_surface")
            image, alpha = karma.createNode("mtlximage"), karma.createNode("mtlximage")
            alpha.parm("signature").set("color4")
            split = karma.createNode("mtlxseparate4c")
            split.setNamedInput("in", alpha, 0)
            for name, source, output in (("base_color", image, 0), ("specular_color", image, 0),
                                         ("opacity", split, 3)):
                surface.setNamedInput(name, source, output)
            nodes.wire_builder_output(karma, surface)
            made = wires(engine.convert(karma, "Karma", "Redshift", scratch, "to_rs").shader)
            self.assertEqual(made["base_color"], made["refl_color"], "one texture became two")
            opacity = made.get("opacity_color", (karma, 0))
            self.assertEqual(("redshift::RSColorSplitter", 3), (opacity[0].type().name(), opacity[1]))
            rs, shader = redshift_material(scratch, "redshift::OpenPBRMaterial")
            shader.parm("thin_film_thickness").set(0.7)
            made = engine.convert(rs, "Redshift", "Karma", scratch, "open_pbr").shader
            self.assertEqual(("mtlxopen_pbr_surface", 0.7), (
                made.type().name(), round(made.parm("thin_film_thickness").eval(), 3)))


class RedshiftWriterTest(unittest.TestCase):
    """Karma nodes written through the Redshift writer into stand-ins, so no plugin is needed."""

    def setUp(self):
        from amaze.conversion.materials import redshift_writer
        scratch = hou.node("/obj").createNode("matnet")
        self.addCleanup(test_support.drop_node, scratch)
        self.karma = nodes.make_karma_builder(scratch, "written")
        self.report = ConversionReport("written")
        self.writer = redshift_writer.RedshiftWriter(_RedshiftBuilt(), self.report)

    def fed(self, kind: str, name: str, **inputs):
        """A `kind` node named `name`, each of `inputs` wired from (node, output) or a new image."""
        node = self.karma.createNode(kind, name)
        for input_name, source in inputs.items():
            source = source or (self.karma.createNode("mtlximage"), 0)
            node.setNamedInput(input_name, source[0], source[1])
        return node

    def named(self, name: str) -> list:
        return [line for line in self.report.skipped
                if '"%s"' % name in line and "shader's own value" in line]

    def test_mc29_a_redshift_node_missing_an_input_is_left_out_and_named(self):
        flipped = self.karma.createNode("mtlxinvert", "flipped"), 0
        tint = self.karma.createNode("mtlxconstant", "tint"), 0
        split = self.fed("mtlxseparate2", "split", **{"in": (self.karma.createNode("mtlxtexcoord", "uvs"), 0)})
        for name, node, output in (
                ("a product of a node Redshift has none for",
                 self.fed("mtlxmultiply", "lost", in1=None, in2=flipped), 0),
                ("a channel of the geometry's own UVs", split, 0),
                ("a mix by that channel", self.fed("mtlxmix", "blend", fg=None, bg=None, mix=(split, 1)), 0),
                ("a sum of a product left out",
                 self.fed("mtlxadd", "sum", in1=None, in2=(self.karma.node("lost"), 0)), 0)):
            with self.subTest(name):
                self.assertIsNone(self.writer.read(node, "color", output), self.report.summary_lines())
        self.assertTrue(self.named("flipped"), self.report.summary_lines())
        self.assertTrue(self.named("uvs"), self.report.summary_lines())
        with self.subTest("a product by a constant or by its own value is kept"):
            for name, second in (("tinted", {"in2": tint}), ("plain", {})):
                kept = self.writer.read(self.fed("mtlxmultiply", name, in1=None, **second), "color")[0]
                self.assertEqual((False, "redshift::TextureSampler", True), (
                    kept.removed, kept.wired["input1"][0].kind, "input2" in kept.values))
        with self.subTest("the geometry's normal into a normal is Redshift's own: not named"):
            self.assertIsNone(self.writer.read(self.karma.createNode("mtlxnormal", "facing"), "normal"))
            self.assertEqual([], self.named("facing"))

    def test_mc30_a_remap_becomes_a_change_range_that_does_not_clamp(self):
        height = self.karma.createNode("mtlximage", "height")
        height.parm("signature").set("float")
        ranges = [self.writer.read(self.fed(kind, kind + "_height", **{"in": (height, 0)}), "data")
                  for kind in ("mtlxremap", "mtlxclamp")]
        self.assertEqual([("redshift::RSMathRange", 0), ("redshift::RSMathRange", 1)],
                         [made and (made[0].kind, made[0].values.get("clamp")) for made in ranges],
                         self.report.summary_lines())


class RedshiftReaderTest(unittest.TestCase):
    """Redshift stand-ins read through the Redshift reader into a Karma builder: no plugin needed."""

    def setUp(self):
        from amaze.conversion.materials import redshift_reader
        scratch = hou.node("/obj").createNode("matnet")
        self.addCleanup(test_support.drop_node, scratch)
        self.report = ConversionReport("read")
        self.reader = redshift_reader.RedshiftReader(nodes.make_karma_builder(scratch, "read"), self.report)

    def upstream(self, node, *names) -> list:
        """The node on each input of `names` in turn, walking up from `node`; ends at an unwired one."""
        found = []
        for name in names:
            node = wires(node).get(name, (None,))[0]
            if node is None:
                break
            found.append(node)
        return found

    def kinds(self, found) -> list:
        return [node.type().name().split("::")[0] for node in found]

    def held(self, node, name: str) -> tuple:
        from amaze.conversion.materials import walker
        return tuple(round(value, 4) for value in walker.input_parm(
            node, name, walker.effective_signature(node)).eval())

    def named(self, word: str) -> list:
        return [line for line in self.report.skipped + self.report.approximated if word in line]

    def test_mc31_a_directx_normal_map_is_flipped_and_unread_bump_settings_are_named(self):
        relief = _RedshiftNode("redshift::TextureSampler", "relief", settings={"tex0": ("relief_dx.png",)})
        bump = _RedshiftNode("redshift::BumpMap", "directx", wired={"input": (relief, 0)}, settings={
            "inputType": ("1",), "flipY": (1,), "unbiasedNormalMap": (1,)})
        normal = self.reader.read(bump, "bump")[0]
        chain = self.upstream(normal, "in", "in1", "in1")
        self.assertEqual(["mtlxnormalmap", "mtlxadd", "mtlxmultiply", "mtlximage"],
                         self.kinds([normal] + chain), self.report.summary_lines())
        self.assertEqual(((0.0, 1.0, 0.0), (1.0, -1.0, 1.0)),
                         (self.held(chain[0], "in2"), self.held(chain[1], "in2")))
        self.assertTrue(self.named("unbiasedNormalMap"), self.report.summary_lines())
        self.assertEqual([], self.named("flipY"))
        with self.subTest("a map with Flip Y off goes straight in"):
            plain = _RedshiftNode("redshift::BumpMap", "opengl", wired={"input": (relief, 0)},
                                  settings={"inputType": ("1",)})
            made = self.reader.read(plain, "bump")[0]
            self.assertEqual(["mtlximage"], self.kinds(self.upstream(made, "in")))
            self.assertEqual([], self.named("opengl"))

    def test_mc32_a_samplers_tint_offset_and_raw_choice_cross_and_the_rest_is_named(self):
        tinted = _RedshiftNode("redshift::TextureSampler", "tinted", settings={
            "tex0": ("albedo.png",), "color_multiplier": (0.5, 0.4, 0.3), "color_offset": (0.1, 0.0, 0.0),
            "tex0_colorSpace": ("Raw",), "tex0_gamma": (1.8,)})
        made = self.reader.read(tinted, "color")[0]
        chain = [made] + self.upstream(made, "in1", "in1", "in")
        self.assertEqual(["mtlxadd", "mtlxmultiply", "mtlxconvert", "mtlximage"], self.kinds(chain),
                         self.report.summary_lines())
        self.assertEqual(((0.1, 0.0, 0.0), (0.5, 0.4, 0.3), "vector3color3", "vector3"), (
            self.held(chain[0], "in2"), self.held(chain[1], "in2"),
            chain[2].parm("signature").evalAsString(), chain[3].parm("signature").evalAsString()))
        self.reader.read(tinted, "data")
        self.assertEqual((1, [], []), (len(self.named("tex0_gamma")), self.named("color_multiplier"),
                                       self.named("tex0_colorSpace")), self.report.summary_lines())
        with self.subTest("a sampler left as it comes is one sRGB image and no line"):
            plain = _RedshiftNode("redshift::TextureSampler", "plain", settings={"tex0": ("albedo.png",)})
            image = self.reader.read(plain, "color")[0]
            self.assertEqual((["mtlximage"], "color3", "srgb_texture", []), (
                self.kinds([image]), image.parm("signature").evalAsString(),
                image.parm("filecolorspace").evalAsString(), self.named("plain")))
        with self.subTest("sRGB chosen on a map the copy reads raw is named"):
            rough = _RedshiftNode("redshift::TextureSampler", "rough", settings={
                "tex0": ("rough.png",), "tex0_colorSpace": ("sRGB",)})
            self.reader.read(rough, "data")
            self.assertTrue(self.named("tex0_colorSpace"), self.report.summary_lines())

    def test_mc33_a_texture_on_a_classic_input_the_copy_has_none_for_is_named(self):
        shade = _RedshiftNode("redshift::TextureSampler", "occlusion", settings={"tex0": ("ao.png",)})
        classic = _RedshiftNode("redshift::Material", "classic", wired={"overall_color": (shade, 0)}, values={
            "overall_color": (0.5, 0.5, 0.5), "transl_weight": (0.4,)})
        self.assertIsNotNone(self.reader.read(classic, "surface"))
        self.assertEqual((1, 1, 1), (len(self.named("occlusion")), len(self.named("overall_color")),
                                     len(self.named("transl_weight"))), self.report.summary_lines())

    def test_mc44_a_change_range_that_inverts_and_clamps_keeps_its_range(self):
        height = _RedshiftNode("redshift::TextureSampler", "height", settings={"tex0": ("height.png",)})
        for new_min, new_max in ((1.0, 0.0), (0.25, 0.75)):
            with self.subTest(new_min=new_min):
                ranged = _RedshiftNode(
                    "redshift::RSMathRange", "range%d" % (new_min * 100), wired={"input": (height, 0)},
                    settings={"clamp": (1,)}, values={"old_min": (0.0,), "old_max": (1.0,),
                                                      "new_min": (new_min,), "new_max": (new_max,)})
                clamp = self.reader.read(ranged, "data")[0]
                remap = self.upstream(clamp, "in")[0]
                self.assertEqual(((new_min,), (new_max,)), (self.held(remap, "outlow"), self.held(remap, "outhigh")))
                self.assertEqual(((min(new_min, new_max),), (max(new_min, new_max),)),
                                 (self.held(clamp, "low"), self.held(clamp, "high")),
                                 "a low above the high makes every value the high")

    def test_mc45_a_color_correction_keeps_its_contrast_and_gamma_on_a_colour(self):
        albedo = _RedshiftNode("redshift::TextureSampler", "albedo", settings={"tex0": ("albedo.png",)})
        corrected = _RedshiftNode("redshift::RSColorCorrection", "corrected", wired={"input": (albedo, 0)},
                                  settings={"contrast": (0.75,), "gamma": (2.2,), "hue": (0.25,)})
        gamma = self.reader.read(corrected, "color")[0]
        contrast, hsv = self.upstream(gamma, "in", "in")
        self.assertEqual(["mtlxrange", "mtlxcontrast", "mtlxhsvadjust"], self.kinds([gamma, contrast, hsv]))
        self.assertEqual((0.25, 1.0, 1.0), self.held(hsv, "amount"), "both count a hue shift in full turns")
        self.assertEqual(((2.2,) * 3, (1.5,) * 3, (0.5,) * 3), (
            self.held(gamma, "gamma"), self.held(contrast, "amount"), self.held(contrast, "pivot")),
            "(gamma, contrast, pivot) that the colour nodes use")

    def test_mc34_a_colour_map_on_a_colour_typed_data_input_keeps_three_channels(self):
        maps = {name: (_RedshiftNode("redshift::TextureSampler", name, settings={"tex0": (name + ".png",)}), 0)
                for name in ("radius", "rough", "albedo")}
        raw, one, srgb = ("mtlxconvert", "mtlximage", "vector3"), ("mtlximage", "default"), ("mtlximage", "color3")
        self.maxDiff = None
        for kind, wired, expected in (
                ("redshift::StandardMaterial", {
                    "ms_radius": "radius", "opacity_color": "radius", "ss_scatter_color": "radius",
                    "refl_roughness": "rough", "base_color": "albedo"},
                 {"subsurface_radius": raw, "opacity": raw, "transmission_scatter": raw,
                  "specular_roughness": one, "base_color": srgb}),
                ("redshift::OpenPBRMaterial", {
                    "subsurface_radius_scale": "radius", "transmission_scatter": "radius",
                    "subsurface_radius": "rough", "geometry_opacity": "rough", "base_color": "albedo"},
                 {"subsurface_radius_scale": raw, "transmission_scatter": raw,
                  "subsurface_radius": one, "geometry_opacity": one, "base_color": srgb})):
            with self.subTest(kind):
                shader = _RedshiftNode(kind, kind.split("::")[1], wired={name: maps[fed] for name, fed in wired.items()})
                read = {}
                for name, (node, _output) in wires(self.reader.read(shader, "surface")[0]).items():
                    chain = [node] + self.upstream(node, "in")
                    read[name] = (*self.kinds(chain), chain[-1].parm("signature").evalAsString())
                self.assertEqual(expected, read, self.report.summary_lines())


if __name__ == "__main__":
    unittest.main()
