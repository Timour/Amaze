"""Saving and loading: one test per requirement in docs/requirements/saving-and-loading.md."""

import json
import os
import shutil
import types
import unittest
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")    # the first app picks the platform ▸p/first-app-picks-the-platform
from PySide6 import QtCore, QtWidgets  # noqa: E402

import hou

from amaze import messages, preview
from amaze.actions import materials as material_actions, nodes as node_actions
from amaze.core import asset_record, guard, library, library_db, library_files, library_settings
from amaze.core import cop_library, debug, material, renderers, usd_files
from amaze.pane import asks, menus, node_drop, pane as pane_mod
from amaze.prefs import prefs as prefs_mod
from amaze.render import husk_job, nodes, thumbs
from amaze.tests import faults, test_support
from amaze.utils import rc_calls

_app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])

MATERIALS = library_files.MATERIALS
state = test_support.library_state


def read(path: str) -> bytes:
    with open(path, "rb") as handle:
        return handle.read()


def scene() -> set:
    return {node.path() for node in hou.node("/").allSubChildren()}


def digest(node) -> list:
    """Every node under `node`, its inputs and the raw value of each parm."""
    return [(each.path(), [str(wire) for wire in each.inputs()],
             [(parm.name(), str(parm.rawValue())) for parm in each.parms()])
            for each in [node] + list(node.allSubChildren())]


class Accepting(asks.Asks):
    """The window a pane engine is shown in, accepting each Save dialog as it opens."""

    def open_save(self, question, then) -> None:
        then(asks.SaveAnswer(question.section, question.name, "", "", ""))


class Holding(asks.Asks):
    """The window a pane engine is shown in, holding each Save dialog open until `ok`."""

    def open_save(self, question, then) -> None:
        self.question, self.then = question, then

    def ok(self) -> str:
        """OK as the window's slot runs it: what it raised, which Qt would swallow, or nothing."""
        try:
            self.then(asks.SaveAnswer(self.question.section, self.question.name, "", "", ""))
        except Exception as exc:    # noqa: BLE001
            return "%s: %s" % (type(exc).__name__, exc)
        return ""


class SavingTest(unittest.TestCase):
    """A fixture library, and a Karma material reading a texture and a COP network in the scene."""

    def setUp(self):
        test_support.pin_env(self, "OCIO", "/dev/null")    # the save checks it; nothing renders
        self.addCleanup(test_support.reset_database_singletons)
        self.fresh()
        folder = test_support.scratch_dir("amaze_sl_texture_")
        self.addCleanup(shutil.rmtree, folder, True)
        self.texture = test_support.put(folder, "brick.png", b"brick")
        with hou.undos.disabler():
            self.cops = hou.node("/obj").createNode("copnet", "sl_cops")
            self.plate = self.cops.createNode("constant", "plate")
            self.cops.createStickyNote()    # a note and a box: a copy of the network holds them too
            self.cops.createNetworkBox().addItem(self.plate)
        self.addCleanup(test_support.drop_node, self.cops)
        self.node = self.karma("sl_brick")
        self.changes = 0

    def fresh(self) -> None:
        """A new library and its model, as a session that just opened it."""
        test_support.reset_database_singletons()
        self.prefs = test_support.fixture_prefs(self)
        self.prefs.render_on_import = 0
        self.model = library.MaterialLibrary(preferences=self.prefs)

    def karma(self, name: str):
        def produce(builder):
            surface = builder.createNode("mtlxstandard_surface", "surface")
            surface.parm("specular_roughness").set(0.321)
            for name, path, used_as in (("texture", self.texture, "base_color"),
                                        ("plate", "op:" + self.plate.path(), "specular_color")):
                image = builder.createNode("mtlximage", name)
                image.parm("file").set(path)
                surface.setNamedInput(used_as, image, 0)
            return surface
        with hou.undos.disabler():
            made = nodes.build_material(hou.node("/mat"), name, nodes.make_karma_builder, produce).builder
        self.addCleanup(test_support.drop_node, made)
        return made

    def add(self):
        return material_actions.add_asset(self.model, self.node, "", "")

    def saved(self) -> tuple:
        """(the id, the row, the files) of the asset the scene node was saved as."""
        asset_id = self.node.userData("assetlib_id")
        return (asset_id, self.model.find_asset_row_by_id(asset_id),
                self.model.asset_files(asset_id))

    def save_over(self):
        return material_actions.update_asset_content(self.model, self.saved()[1], self.node)

    def change(self) -> None:
        """A value, a builder control and the COP network changed in the scene."""
        self.changes += 1
        group = self.node.parmTemplateGroup()
        group.append(hou.FloatParmTemplate("control%d" % self.changes, "Control", 1))
        self.node.setParmTemplateGroup(group)
        self.node.node("surface").parm("specular_roughness").set(0.5 / self.changes)
        self.cops.createNode("constant", "extra%d" % self.changes)

    def rows(self) -> set:
        return set(library_db.guard_of(self.prefs).read(MATERIALS).document["assets"])

    def imported(self, **where) -> hou.Node:
        """The saved asset loaded into the scene."""
        _id, row, _files = self.saved()
        ok, reason, created = material_actions.import_asset_to_scene(
            self.model, self.model.index(row, 0), **where)
        for made in created:
            self.addCleanup(test_support.drop_node, made)
        self.assertTrue(ok, reason)
        return created[0]

    def arrived(self, disk) -> tuple:
        """(new rows, new files with each new id spelled <id>) once a save ran on `disk`."""
        self.fresh()
        rows, files = self.rows(), set(state(self.prefs.dir))
        library_db.guard_of(self.prefs).disk = disk
        try:
            self.add()
        except faults.Cut:
            pass
        faults.crash(self.prefs)
        added = self.rows() - rows
        found = set(state(self.prefs.dir)) - files
        for asset_id in added:
            found = {path.replace(asset_id, "<id>") for path in found}
        return len(added), found

    def test_sl01_a_new_asset_is_saved_whole_or_leaves_nothing(self):
        for still in (False, True):    # NTFS mostly leaves a folder's time as it was ▸r/ntfs-folder-mtime
            with self.subTest(folder_time_held_still=still), mock.patch.object(
                    material, "_stamp_of", lambda base: int(os.path.isdir(base))) if still \
                    else mock.patch.object(material, "_stamp_of", material._stamp_of):
                self.saved_whole_or_nothing()

    def saved_whole_or_nothing(self) -> None:
        counting = faults.FaultDisk()
        whole = self.arrived(counting)
        own = "materials/sl_brick__<id>/"
        self.assertEqual((1, {own + "<id>.mat", own + "<id>.json", own + "<id>_cop.mat",
                              own + "textures/brick.png", own + "<id>.usd",
                              own + "<id>.usd.textures/obj/sl_cops/plate.1.exr"}), whole)
        for step in range(1, counting.steps + 1):
            self.assertIn(self.arrived(faults.FaultDisk(cut_at=step)), ((0, set()), whole), step)
        self.fresh()
        before, folders = state(self.prefs.dir), sorted(os.listdir(
            material.section_folder(self.prefs.dir, MATERIALS)))
        real, calls = nodes.hda_fallbacks_needed, []

        def fails_at_the_network(items):
            calls.append(items)
            if len(calls) == 2:    # the COP network was written, the network's own file fails
                raise hou.OperationFailed("the disk went away")
            return real(items)
        with mock.patch.object(nodes, "hda_fallbacks_needed", fails_at_the_network):
            with self.assertRaises(hou.OperationFailed):
                self.add()
        library_db.guard_of(self.prefs).disk = faults.FaultDisk(full_from=1)
        self.assertEqual("", self.add())
        self.assertEqual((before, folders), (state(self.prefs.dir), sorted(os.listdir(
            material.section_folder(self.prefs.dir, MATERIALS)))))

    def test_sl02_a_save_over_replaces_network_record_and_cop_together_or_not_at_all(self):
        def unchanged(disk) -> list:
            self.fresh()
            self.assertTrue(library_settings.set_allow_overwrite(self.prefs, False))    # VS's part
            self.add()
            own = self.saved()[2]
            parts = (lambda: (read(own["mat"]), read(own["cop"]), read(self.usd()[0]),
                              asset_record.read(own["json"])[asset_record.BUILDER]))
            old = parts()
            self.change()
            library_db.guard_of(self.prefs).disk = disk
            try:
                self.save_over()
            except (faults.Cut, OSError, material_actions.UpdateRefused):
                pass
            faults.crash(self.prefs)
            return [now == was for now, was in zip(parts(), old)]
        counting = faults.FaultDisk()
        self.assertEqual([False] * 4, unchanged(counting))
        for step in range(1, counting.steps + 1):
            self.assertIn(unchanged(faults.FaultDisk(cut_at=step)), ([False] * 4, [True] * 4), step)
        self.assertEqual([True] * 4, unchanged(faults.FaultDisk(full_from=1)))
        self.assertEqual([], [name for _here, _dirs, names in os.walk(self.prefs.dir)
                              for name in names if name.endswith(guard.SCRATCH)])
        self.fresh()
        self.add()
        before = state(self.prefs.dir)
        self.change()
        with test_support.refused_at_open(os.path.join(self.prefs.dir, MATERIALS)), \
                test_support.captured_log() as log:
            library_db.refresh(self.prefs)    # another program holds the list now
            answer = self.save_over()
        self.assertEqual(before, state(self.prefs.dir), "a save over the library refused wrote")
        self.assertEqual(("", [messages.CHANGE_REFUSED_READ_ONLY % library_files.section_label(
            MATERIALS)]), (answer, log.messages("refuse")))

    def test_sl03_a_save_over_is_refused_when_another_session_changed_the_network(self):
        self.add()
        own = self.saved()[2]
        theirs = b"the network another session saved"
        with open(own["mat"], "wb") as handle:
            handle.write(theirs)
        self.change()
        with self.assertRaises(material_actions.UpdateRefused) as refused:
            self.save_over()
        self.assertEqual(messages.UPDATE_REFUSED_CHANGED_ON_DISK, str(refused.exception))
        self.assertEqual(theirs, read(own["mat"]))
        self.fresh()
        late = library.MaterialLibrary(preferences=self.prefs)    # open before the asset was saved
        self.add()
        asset_id, _row, own = self.saved()
        self.assertTrue(late.apply_refresh())    # the row another session added arrives
        with open(own["mat"], "wb") as handle:
            handle.write(theirs)
        self.change()
        with self.assertRaises(material_actions.UpdateRefused, msg="an asset added since the open"):
            material_actions.update_asset_content(
                late, late.find_asset_row_by_id(asset_id), self.node)
        self.assertEqual(theirs, read(own["mat"]))
        self.fresh()    # the same for an asset another session saved, then saved over
        other = library.MaterialLibrary(preferences=self.prefs)
        material_actions.add_asset(other, self.node, "", "")
        self.assertTrue(self.model.apply_refresh())
        self.change()
        self.assertTrue(material_actions.update_asset_content(
            other, other.find_asset_row_by_id(self.saved()[0]), self.node))
        before = state(self.prefs.dir)
        self.change()
        with self.assertRaises(material_actions.UpdateRefused) as refused:
            self.save_over()
        self.assertEqual((messages.UPDATE_REFUSED_CHANGED_ON_DISK, before),
                         (str(refused.exception), state(self.prefs.dir)))

    def test_sl04_an_unreadable_record_is_never_written_over(self):
        self.add()
        asset_id, _row, own = self.saved()
        broken = read(own["json"])[:20]
        with open(own["json"], "wb") as handle:
            handle.write(broken)
        self.change()
        with self.assertRaises(material_actions.UpdateRefused):    # no version can be made of it
            self.save_over()
        library_db.document(self.prefs, MATERIALS).edit("assets", asset_id, tags=["edited"])
        library_db.flush(self.prefs)
        self.assertEqual(broken, read(own["json"]))

    def test_sl10_saving_leaves_the_scene_as_it_was(self):
        patch = mock.patch.object(prefs_mod.Prefs, "save")    # the settings stay as set here
        patch.start()
        self.addCleanup(patch.stop)
        pane = pane_mod.Pane(Accepting())
        self.addCleanup(test_support.dispose_panel, pane)
        self.addCleanup(test_support.stop_panel_workers, types.SimpleNamespace(pane=pane))
        pane.prefs.dir = test_support.with_fixture_user(test_support.fresh_library(self))
        pane.prefs.library_user, pane.prefs.render_on_import = test_support.FIXTURE_USER, 0
        self.assertTrue(pane.library.open_library())
        hou.clearAllSelected()
        self.cops.setSelected(True)
        before, held = digest(self.node), test_support.asset_ids(pane.material_model)
        hou.undos.clear()
        self.addCleanup(hou.undos.clear)
        with mock.patch.object(rc_calls, "start"), mock.patch.object(
                rc_calls, "_find_panel", return_value=types.SimpleNamespace(pane=pane)):
            rc_calls.save(self.node)
        self.assertEqual(1, len(test_support.arrived(pane.material_model, held)))
        self.maxDiff = None
        self.assertEqual(([self.cops], before, ()), (
            list(hou.selectedNodes()), digest(self.node), hou.undos.undoLabels()))
        with hou.undos.disabler():
            dropped = hou.node("/obj").createNode("geo", "sl_dropped")
            dropped.createNode("box")
        self.addCleanup(test_support.drop_node, dropped)
        self.cops.setSelected(True, clear_all_selected=True)    # a new node is selected as it is made
        mime, setups = QtCore.QMimeData(), test_support.asset_ids(pane.cop_model)
        mime.setText(dropped.path())    # what a node dragged onto the pane carries
        self.assertTrue(node_drop.save(pane, mime))
        self.assertTrue(test_support.pump_until(lambda: test_support.arrived(pane.cop_model, setups)))
        after_drop = [node.path() for node in hou.selectedNodes()]
        self.cops.setSelected(True, clear_all_selected=True)
        pane.ui, setups, refused = Holding(), test_support.asset_ids(pane.cop_model), []
        with mock.patch.object(rc_calls, "start"), mock.patch.object(
                rc_calls, "_find_panel", return_value=types.SimpleNamespace(pane=pane)), \
                mock.patch.object(debug, "refuse", lambda reason, **data: refused.append(str(reason))):
            rc_calls.save(dropped)    # the window opens on the node alone, the copnet still selected
            said = pane.ui.ok()
            rc_calls.save(dropped)
            test_support.drop_node(dropped)    # deleted while its Save window is open
            gone = pane.ui.ok()
        self.assertEqual(([self.cops.path()], "", ["SOP"], "", [messages.SAVED_NODE_GONE % "sl_dropped"]), (
            after_drop, said, [made.renderer for made in test_support.arrived(pane.cop_model, setups)],
            gone, refused), "(the selection after a drop, then a Save window's OK on what it opened with)")
        for kind in ("network box", "sticky note", "dot"):
            with self.subTest("a %s deleted while its Save window is open" % kind):
                with hou.undos.disabler():
                    setup = hou.node("/obj").createNode("geo")
                    box = setup.createNode("box")
                    setup.createNode("xform").setInput(0, box)
                    self.addCleanup(test_support.drop_node, setup)
                    item = {"network box": setup.createNetworkBox, "dot": setup.createNetworkDot,
                            "sticky note": setup.createStickyNote}[kind]()
                hou.clearAllSelected()
                for each in list(setup.children()) + [item]:
                    each.setSelected(True)
                setups = test_support.asset_ids(pane.cop_model)
                with mock.patch.object(rc_calls, "start"), mock.patch.object(
                        rc_calls, "_find_panel", return_value=types.SimpleNamespace(pane=pane)):
                    rc_calls.save(box)
                    with hou.undos.disabler():
                        item.destroy()
                    self.assertEqual("", pane.ui.ok())
                self.assertTrue(test_support.pump_until(
                    lambda: test_support.arrived(pane.cop_model, setups)), "the rest was not saved")

    def test_sl11_an_import_carries_its_assets_id_and_the_nodes_inside_carry_none(self):
        self.node.node("surface").setUserData("assetlib_id", "an_older_asset")
        self.add()
        asset_id = self.saved()[0]
        self.assertNotIn(asset_id, ("", None, "an_older_asset"))
        loaded = self.imported(target="mat")
        self.assertEqual((asset_id, []), (loaded.userData("assetlib_id"), [
            node.path() for node in loaded.allSubChildren() if node.userData("assetlib_id")]))

    def test_sl12_a_failed_import_leaves_the_scene_as_it_was(self):
        self.add()
        _id, row, own = self.saved()
        with open(own["mat"], "wb") as handle:
            handle.write(b"no network Houdini can load")
        with hou.undos.disabler():
            library_node = hou.node("/stage").createNode("materiallibrary", "sl_library")
            geometry = hou.node("/obj").createNode("geo", "sl_geometry")
        for made in (library_node, geometry):
            self.addCleanup(test_support.drop_node, made)
        for context in (library_node, geometry):
            before = scene()
            ok, _reason, created = material_actions.import_asset_to_scene(
                self.model, self.model.index(row, 0), context_node=context)
            self.assertEqual((False, [], before), (ok, created, scene()), context.path())
        with self.subTest("a node setup whose linked nodes do not load"):
            networks = cop_library.CopLibrary(preferences=self.prefs)
            vase = self.vase()
            node_actions.add_asset(networks, vase, "", "")
            with open(networks.asset_files(vase.userData("assetlib_id"))["links"], "wb") as handle:
                handle.write(b"no network Houdini can load")
            index = networks.index(networks.find_asset_row_by_id(vase.userData("assetlib_id")), 0)
            for context in (geometry, hou.node("/obj")):
                before = scene()
                ok, _reason, created = node_actions.import_asset_to_scene(networks, index, context_node=context)
                self.assertEqual((False, [], before), (ok, created, scene()), context.path())

    def test_sl20_a_saved_material_loads_back_as_it_was_saved(self):
        from pxr import Usd, UsdShade
        surface = self.node.node("surface")
        surface.parm("metalness").setExpression("0.25 + 0.5", hou.exprLanguage.Hscript)
        for frame, value in ((1, 1.2), (24, 1.8)):
            key = hou.Keyframe()
            key.setFrame(frame)
            key.setValue(value)
            surface.parm("specular_IOR").setKeyframe(key)
        self.change()
        self.node.parm("control1").set(0.75)
        self.add()
        loaded = self.imported(target="mat")
        self.assertEqual(sorted(child.name() for child in self.node.children()),
                         sorted(child.name() for child in loaded.children()))
        again = loaded.node("surface")

        def wires(node) -> list:
            return sorted((node.inputNames()[wire.inputIndex()], wire.inputNode().name())
                          for wire in node.inputConnections())
        self.assertEqual([("base_color", "texture"), ("specular_color", "plate")], wires(again))
        self.assertEqual(("0.25 + 0.5", [1.2, 1.8], 0.75, True), (
            again.parm("metalness").expression(),
            [key.value() for key in again.parm("specular_IOR").keyframes()],
            loaded.parm("control1").eval(), nodes.surface_terminal_wired(loaded)))
        self.assertAlmostEqual(0.5, again.parm("specular_roughness").eval())
        with hou.undos.disabler():    # a loose surface whose collect also takes a displacement
            loose = hou.node("/mat").createNode("mtlxstandard_surface", "sl_loose")
            collect = hou.node("/mat").createNode("collect", "sl_collect")
            collect.setInput(0, loose)
            collect.setInput(1, hou.node("/mat").createNode("mtlxdisplacement", "sl_height"))
            dot = hou.node("/mat").createNetworkDot()    # on the wire of an image into the surface
            dot.setInput(hou.node("/mat").createNode("mtlximage", "sl_dotted"))
            loose.setInput(loose.inputIndex("base_color"), dot)
        for made in [dot, loose, dot.inputItem()] + list(collect.inputs()[1:]) + [collect]:
            self.addCleanup(test_support.drop_node, made)
        self.node = loose
        self.add()
        loaded = self.imported(target="mat")
        self.assertIn("mtlxdisplacement", [child.type().name() for child in loaded.children()],
                      "the displacement branch was not saved")
        self.assertEqual(([("base_color", "sl_dotted")], 1, True), (
            wires(loaded.node("sl_loose")), len(loaded.networkDots()), nodes.surface_terminal_wired(loaded)),
            "(the wire through the dot, the dot, the surface output wired)")
        for kind, slot in (("mtlxsurfacematerial", 2), ("suboutput", 1)):    # the others that take both shaders
            with self.subTest("a loose surface whose %s also takes a displacement" % kind):
                with hou.undos.disabler():
                    network = nodes.emptied(hou.node("/mat").createNode("subnet", "sl20_network"))
                    self.addCleanup(test_support.drop_node, network)
                    surface = network.createNode("mtlxstandard_surface", "sl20_surface")
                    height = network.createNode("mtlxdisplacement", "sl20_height")
                    height.setInput(0, network.createNode("mtlxfractal3d", "sl20_noise"))
                    join = network.createNode(kind, "sl20_join")
                    join.setInput(0, surface)
                    join.setInput(slot, height)
                self.node = surface
                self.add()
                stage = Usd.Stage.Open(material.payload_path(
                    self.prefs, self.saved()[0], library_files.USD_SUFFIX, nodes.MATERIALS))
                outputs = [each.GetFullName() for prim in stage.Traverse() if prim.IsA(UsdShade.Material)
                           for each in UsdShade.Material(prim).GetDisplacementOutputs() if each.HasConnectedSource()]
                self.assertEqual(["outputs:mtlx:displacement"], outputs, "the USD file has no displacement")
                loaded = self.imported(target="mat")
                fed = [nodes.terminal_feed(loaded, role) for role in ("surface", "displacement")]
                self.assertEqual(["sl20_surface", "sl20_height"], [each and each[0].name() for each in fed])
                self.assertIsNotNone(loaded.node("sl20_noise"), "the displacement's own inputs were not saved")
        with self.subTest("a builder control keyed once comes back with its frame and value"):
            builder = self.karma("sl_keyed")
            group = builder.parmTemplateGroup()
            group.append(hou.FloatParmTemplate("keyed_once", "Keyed Once", 1))
            builder.setParmTemplateGroup(group)
            key = hou.Keyframe()
            key.setFrame(24)
            key.setValue(0.7)
            builder.parm("keyed_once").setKeyframe(key)
            saved = nodes.capture_builder(builder)    # the record a builder's controls are saved in
            builder.parm("keyed_once").deleteAllKeyframes()
            nodes.apply_builder(builder, saved)
            self.assertEqual([(24.0, 0.7)], [(round(each.frame(), 3), round(each.value(), 3))
                                             for each in builder.parm("keyed_once").keyframes()])

    def test_sl38_a_surface_saved_without_a_builder_loads_into_a_whole_materialx_builder(self):
        with hou.undos.disabler():
            loose = hou.node("/mat").createNode("mtlxstandard_surface", "sl38_loose")
            new = nodes.make_karma_builder(hou.node("/mat"), "sl38_new")
        for made in (loose, new):
            self.addCleanup(test_support.drop_node, made)
        made_with = [parm.name() for parm in new.parms()]
        self.assertIn("tabmenumask", made_with, "premise: a new builder has no Tab menu mask")
        self.change()
        self.add()    # from a builder, with a control of its own
        row, own = self.saved()[1:]
        self.assertIn("control1", asset_record.read(own["json"])[asset_record.BUILDER]["interface"])
        material_actions.update_asset_content(self.model, row, loose)
        loaded = self.imported(target="mat")
        self.assertEqual(made_with, [parm.name() for parm in loaded.parms()])
        self.assertEqual((new.evalParm("tabmenumask"), "mtlx"), (
            loaded.evalParm("tabmenumask"), loaded.evalParm("shader_rendercontextname")))
        self.assertEqual({}, asset_record.read(own["json"])[asset_record.BUILDER],
                         "the record keeps a builder the saved surface does not have")

    def test_sl42_a_collect_of_two_shaders_loads_with_the_materialx_one_wired(self):
        with hou.undos.disabler():    # the preview shader made first, and first on the collect
            preview = hou.node("/mat").createNode("usdpreviewsurface", "sl42_preview")
            surface = hou.node("/mat").createNode("mtlxstandard_surface", "sl42_surface")
            collect = hou.node("/mat").createNode("collect", "sl42_collect")
            collect.setInput(0, preview)
            collect.setInput(1, surface)
        for made in (preview, surface, collect):
            self.addCleanup(test_support.drop_node, made)
        self.assertEqual((True, False, True), (
            "surface" in preview.outputDataTypes(), "mtlx" in preview.renderMask().split(),
            "mtlx" in surface.renderMask().split()), "premise: both are surfaces, one is Karma's")
        self.node = collect
        self.add()
        loaded = self.imported(target="mat")
        fed = nodes.terminal_feed(loaded, "surface")
        self.assertEqual("sl42_surface", fed[0].name() if fed else None,
                         "the builder's surface output is not fed by the MaterialX shader")

    def test_sl32_a_lop_setup_saves_what_its_nodes_produce_as_one_usd_file(self):
        from pxr import Usd
        model = cop_library.CopLibrary(preferences=self.prefs)
        with hou.undos.disabler():
            setup = hou.node("/stage").createNode("lopnet", "sl32_setup")
            above = setup.createNode("sphere", "above")    # feeds the saved nodes, and is not saved
            above.parm("primpath").set("/above")
            crate = above.createOutputNode("sopcreate", "crate")
            crate.node("sopnet/create").createNode("box").setDisplayFlag(True)
            ball = crate.createOutputNode("sphere", "ball")
            ball.parm("primpath").set("/ball")
            ball.setDisplayFlag(True)
            alone = hou.node("/stage").createNode("lopnet", "sl32_alone")
            alone.createNode("sphere", "ball").parm("primpath").set("/ball")
            settings = above.createOutputNode("rendergeometrysettings", "settings")    # errors alone
        for made in (setup, alone):
            self.addCleanup(test_support.drop_node, made)
        beside = os.path.join(hou.text.expandString("$HIP"), "usd", "crate.usd")    # a SOP Create's own layer
        self.assertFalse(os.path.exists(beside), "premise: no layer of an earlier run")

        def written(node, items=None) -> tuple:    # (root prims, default prim, layers used, a mesh under /crate)
            self.assertEqual("LOP", node_actions.add_asset(model, node, "", "", items=items))
            asset_id = node.userData("assetlib_id")
            path = material.payload_path(self.prefs, asset_id, library_files.USD_SUFFIX, nodes.NODES)
            self.assertTrue(os.path.isfile(path), "the setup has no <id>.usd")
            stage = Usd.Stage.Open(path)
            default = stage.GetDefaultPrim()
            return (sorted(prim.GetName() for prim in stage.GetPseudoRoot().GetChildren()),
                    default.GetName() if default else "",
                    len([layer for layer in stage.GetUsedLayers() if layer != stage.GetSessionLayer()]),
                    bool(stage.GetPrimAtPath("/crate") and stage.GetPrimAtPath("/crate").GetChildren()),
                    sorted(name for name in os.listdir(os.path.dirname(path)) if name.endswith(".usd")))
        roots, _default, layers, mesh, files = written(ball, [crate, ball])
        self.assertEqual((["ball", "crate"], 1, True, 1, False),
                         (roots, layers, mesh, len(files), os.path.exists(beside)),
                         "(root prims, layers used, the box's mesh, USD files in the folder, a layer in $HIP/usd)")
        self.assertEqual((["ball"], "ball"), written(alone)[:2], "one root prim is not the default prim")
        self.assertEqual("LOP", node_actions.add_asset(model, settings, "", "", items=[settings]))
        self.assertFalse(os.path.exists(material.payload_path(
            self.prefs, settings.userData("assetlib_id"), library_files.USD_SUFFIX, nodes.NODES)),
            "nodes with no stage by themselves are saved without the file")

    def test_sl33_a_lop_setup_set_to_reference_comes_into_a_lop_network_as_its_usd_file(self):
        from amaze.sections import node as node_section
        model = cop_library.CopLibrary(preferences=self.prefs)
        with hou.undos.disabler():
            setup = hou.node("/stage").createNode("lopnet", "sl33_setup")
            setup.createNode("sphere", "ball").parm("primpath").set("/ball")
            sops = hou.node("/obj").createNode("geo", "sl33_sops")
            sops.createNode("box")
            into = hou.node("/stage").createNode("lopnet", "sl33_into")
            into.createNode("sphere", "shown").setDisplayFlag(True)
        for made in (setup, sops, into):
            self.addCleanup(test_support.drop_node, made)
        self.assertEqual(("LOP", "SOP"), (node_actions.add_asset(model, setup, "", ""),
                                          node_actions.add_asset(model, sops, "", "")))
        lop, sop = (model.find_asset_row_by_id(node.userData("assetlib_id")) for node in (setup, sops))
        section = types.SimpleNamespace(_model_and_rows=lambda rows: (model, rows))
        self.assertEqual([True, False, False],
                         [node_section.CopSection.offers_import_as(section, rows)
                          for rows in ([lop], [sop], [lop, sop])], "Import As is for LOP setups alone")
        asset_id = model.assets[lop].mat_id
        usd = material.payload_path(self.prefs, asset_id, library_files.USD_SUFFIX, nodes.NODES)
        os.rename(usd, usd + ".away")
        model.edit_tiles({model.tile_key(lop)}, import_as="reference")
        self.assertEqual(("copy", messages.USD_NOT_IN_LIBRARY, False),
                         (model.assets[lop].import_as, model.why_no_usd(lop), os.path.isfile(usd)))
        os.rename(usd + ".away", usd)
        model.edit_tiles({model.tile_key(lop)}, import_as="reference")
        self.assertEqual("reference", model.assets[lop].import_as)

        def brought_in(where) -> tuple:    # (the node types made, its file is the setup's, the id it carries)
            ok, reason, created = node_actions.import_asset_to_scene(model, model.index(lop, 0), context_node=where)
            self.assertTrue(ok, reason)
            for node in created:
                self.addCleanup(test_support.drop_node, node)
            file_parm = created[0].parm("filepath1")
            return ([node.type().name() for node in created],
                    bool(file_parm) and os.path.samefile(file_parm.eval(), usd), created[0].userData("assetlib_id"))
        made = []
        for kind in ("reference", "sublayer"):
            self.prefs.usd_import = kind
            made.append(brought_in(into))
        self.assertEqual([(["reference::2.0"], True, asset_id), (["sublayer"], True, asset_id)], made)
        self.assertEqual((["lopnet"], False), brought_in(hou.node("/obj"))[:2], "outside Solaris it is not nodes")

    def test_sl21_a_node_setup_loads_back_with_its_notes_boxes_and_dots(self):
        model = cop_library.CopLibrary(preferences=self.prefs)
        with hou.undos.disabler():
            setup = hou.node("/obj").createNode("geo", "sl_setup")
            box = setup.createNode("box", "the_box")
            mountain = setup.createNode("mountain", "the_mountain")
            dot = setup.createNetworkDot()
            dot.setInput(box)
            mountain.setInput(0, dot)
            mountain.setPosition(box.position() + hou.Vector2(5.0, -3.0))
            setup.createStickyNote()
            setup.createNetworkBox().addItem(box)
        self.addCleanup(test_support.drop_node, setup)
        self.assertEqual("SOP", node_actions.add_asset(model, setup, "", ""))
        loose = hou.node("/obj").createNode("geo", "sl_loose")
        self.addCleanup(test_support.drop_node, loose)
        for where in (loose, hou.node("/obj")):
            ok, reason, created = node_actions.import_asset_to_scene(
                model, model.index(model.find_asset_row_by_id(setup.userData("assetlib_id")), 0),
                context_node=where)
            self.assertTrue(ok, reason)
            held = created[0].parent() if where == loose else created[0]
            if where != loose:
                self.addCleanup(test_support.drop_node, held)
            again = {node.name().rstrip("0123456789"): node for node in held.children()}
            self.assertEqual((again["the_box"], hou.Vector2(5.0, -3.0), 1, 1, 1), (
                again["the_mountain"].input(0),
                again["the_mountain"].position() - again["the_box"].position(),
                len(held.networkDots()), len(held.stickyNotes()), len(held.networkBoxes())))

    def test_sl22_a_cop_network_loads_beside_its_material_and_goes_when_unused(self):
        self.add()
        loaded = self.imported(target="mat")
        companion = hou.node(loaded.node("plate").parm("file").eval()[len("op:"):]).parent()
        self.addCleanup(test_support.drop_node, companion)
        self.assertEqual(("/obj", False), (companion.parent().path(), companion == self.cops))
        self.node.node("plate").destroy()
        cop = self.saved()[2]["cop"]
        self.assertTrue(self.save_over())
        self.assertFalse(os.path.exists(cop))

    def test_sl23_a_loaded_materials_textures_point_into_its_own_folder(self):
        scene_before = set(hou.node("/obj").children())

        def drop_companions():
            for node in set(hou.node("/obj").children()) - scene_before:    # earlier imports' COP networks
                test_support.drop_node(node)
        self.addCleanup(drop_companions)

        def companion_of_a_fresh_import():
            drop_companions()
            loaded = self.imported(target="mat")
            return loaded, hou.node(loaded.node("plate").parm("file").eval()[len("op:"):]).parent()
        self.add()
        own = os.path.dirname(self.saved()[2]["mat"])
        self.prefs.path_style = "job"    # Write Paths As
        self.addCleanup(hou.putenv, "JOB", hou.getenv("JOB") or "")
        hou.putenv("JOB", os.path.dirname(os.path.normpath(self.prefs.dir)))
        raw = self.imported(target="mat").node("texture").parm("file").unexpandedString()
        self.assertTrue(raw.startswith("$JOB/"), raw)
        self.assertEqual(os.path.realpath(os.path.join(own, "textures", "brick.png")),
                         os.path.realpath(hou.text.expandString(raw)))
        with self.subTest("a <UDIM> texture keeps its token, and every tile is copied and listed"):
            folder = os.path.dirname(self.texture)
            for tile in (1001, 1002):
                test_support.put(folder, "bark%d.png" % tile, b"tile %d" % tile)
            self.node.node("texture").parm("file").set(os.path.join(folder, "bark<UDIM>.png"))
            self.assertTrue(self.save_over())
            listed = self.model.assets[self.saved()[1]]._extra.get("textures") or []
            raw = self.imported(target="mat").node("texture").parm("file").unexpandedString()
            self.assertEqual((["bark1001.png", "bark1002.png"], "bark<UDIM>.png", True), (
                sorted(os.path.basename(token) for token in listed if "bark" in token),
                os.path.basename(raw),
                all(os.path.isfile(os.path.join(own, "textures", "bark%d.png" % tile))
                    for tile in (1001, 1002))))
            self.assertEqual(os.path.realpath(os.path.join(own, "textures")),
                             os.path.realpath(os.path.dirname(hou.text.expandString(raw))))
        folder = os.path.dirname(self.texture)
        with hou.undos.disabler():
            picture = self.cops.createNode("file", "picture")
        with self.subTest("a picture a File COP reads is copied, and the restored COP network reads it"):
            picture.parm("filename").set(test_support.put(folder, "cop_picture.png", b"cop picture"))
            self.assertTrue(self.save_over())
            listed = self.model.assets[self.saved()[1]]._extra.get("textures") or []
            _loaded, companion = companion_of_a_fresh_import()
            self.assertEqual((True, os.path.realpath(os.path.join(own, "textures", "cop_picture.png"))), (
                any(token.endswith("/cop_picture.png") for token in listed),
                os.path.realpath(companion.node("picture").parm("filename").eval())))
        with self.subTest("an image sequence is not copied, its path is kept, and one message says so"):
            for frame in (1, 2):
                test_support.put(folder, "seq%04d.png" % frame, b"frame %d" % frame)
            sequence, said = os.path.join(folder, "seq$F4.png"), []
            self.node.node("texture").parm("file").set(sequence)
            picture.parm("filename").set(os.path.join(folder, "seq`padzero(4, $F)`.png"))
            with mock.patch.object(debug, "alert", lambda text, **how: said.append(text)):
                saved = self.save_over()    # the save hands its sentence to whoever started it
            self.assertTrue(saved)
            loaded, companion = companion_of_a_fresh_import()
            self.assertEqual((sequence, os.path.join(folder, "seq`padzero(4, $F)`.png"), [], []), (
                loaded.node("texture").parm("file").unexpandedString(),
                companion.node("picture").parm("filename").unexpandedString(),
                [name for name in os.listdir(os.path.join(own, "textures")) if name.startswith("seq")],
                said))
            self.assertIn(sequence, saved.told)
            from amaze.pane import saving
            with mock.patch.object(debug, "alert", lambda text, **how: said.append(text)):
                saving.Saving.tell_batch("", [], [saved.told, "another material's"])    # a batch of two
            self.assertEqual([saved.told + "\n\nanother material's"], said, "(one window for the batch)")

    def test_sl49_a_record_in_another_amazes_format_is_not_loaded_without_its_builder(self):
        self.add()
        _id, row, own = self.saved()
        held = json.loads(read(own["json"]))
        for form, why in ((2, messages.SAVED_BY_OLDER),
                          (asset_record.FORMAT + 1, messages.SAVED_BY_NEWER)):
            test_support.put(*os.path.split(own["json"]), json.dumps(dict(held, format=form)))
            before = scene()
            for target in ("mat", None):
                ok, reason, created = material_actions.import_asset_to_scene(
                    self.model, self.model.index(row, 0), **({"target": target} if target else {}))
                self.assertEqual((False, [], before), (ok, created, scene()))
                self.assertIn(why, str(reason))
            with self.assertRaises(hou.OperationFailed) as refused, nodes.NodeHandler(
                    self.prefs).rebuild_saved(self.model.assets[row], hou.node("/mat")):
                self.fail("rebuilt without its builder")
            self.assertIn(why, str(refused.exception))
            self.assertEqual(before, scene())

    def test_sl24_an_import_that_cannot_work_says_why_and_makes_nothing(self):
        self.add()
        _id, row, own = self.saved()
        asset = self.model.assets[row]

        def refused(why: str) -> None:
            before = scene()
            ok, reason, created = material_actions.import_asset_to_scene(
                self.model, self.model.index(row, 0), target="mat")
            self.assertEqual((False, [], before), (ok, created, scene()))
            self.assertIn(why, str(reason))
            return str(reason)
        with open(own["mat"], "rb") as handle:
            held = handle.read()
        with open(own["mat"], "wb") as handle:
            handle.write(b"not a material file")
        self.assertNotIn("node type", refused(messages.MATERIAL_COULD_NOT_BE_IMPORTED % (asset.name, "")))
        with open(own["mat"], "wb") as handle:
            handle.write(held)
        test_support.write_section(own["json"], asset_record.BUILDER, {
            "type": "a_builder_no_plugin_here", "interface": "", "values": {}})
        refused("a_builder_no_plugin_here")
        with open(own["mat"], "wb"):
            pass
        refused("empty")
        os.remove(own["mat"])
        refused("could not be read")
        asset._mat_id = "../../outside"    # an id read from a database another program wrote
        refused("its id")
        with self.subTest("a Node setup holding a node type this session lacks makes nothing"):
            networks = cop_library.CopLibrary(preferences=self.prefs)
            with hou.undos.disabler():
                setup = hou.node("/obj").createNode("geo", "sl_plugin_setup")
                setup.createNode("xform", "from_a_plugin").setInput(0, setup.createNode("box"))
                shown = hou.node("/obj").createNode("geo", "sl_shown")
            for made in (setup, shown):
                self.addCleanup(test_support.drop_node, made)
            self.assertEqual("SOP", node_actions.add_asset(networks, setup, "", ""))
            payload = networks.asset_files(setup.userData("assetlib_id"))["mat"]
            with open(payload, "rb") as handle:    # as a session without the plugin reads it
                held = handle.read()
            with open(payload, "wb") as handle:
                handle.write(held.replace(b"type = xform", b"type = xforQ"))
            row = networks.index(networks.find_asset_row_by_id(setup.userData("assetlib_id")), 0)
            for where in (shown, hou.node("/obj")):
                before = scene()
                ok, reason, created = node_actions.import_asset_to_scene(networks, row, context_node=where)
                self.assertEqual((False, [], before), (ok, created, scene()), where.path())
                self.assertIn("xforQ", str(reason))
        with self.subTest("a Node setup whose linked material holds a node type this session lacks"):
            vase = self.vase()
            node_actions.add_asset(networks, vase, "", "")
            links = networks.asset_files(vase.userData("assetlib_id"))["links"]
            with open(links, "rb") as handle:    # as a session without the plugin reads it
                held = handle.read()
            self.assertIn(b"type = mtlxstandard_surface", held)
            with open(links, "wb") as handle:
                handle.write(held.replace(b"type = mtlxstandard_surface", b"type = mtlxstandard_surfacQ"))
            row = networks.index(networks.find_asset_row_by_id(vase.userData("assetlib_id")), 0)
            before = scene()
            ok, reason, created = node_actions.import_asset_to_scene(networks, row, context_node=hou.node("/obj"))
            self.assertEqual((False, [], before), (ok, created, scene()))
            self.assertEqual(messages.NODE_TYPE_NOT_AVAILABLE.split(":")[0] % "sl_vase",
                             str(reason).split(":")[0])
            self.assertIn("mtlxstandard_surfacQ", str(reason))

    def test_sl27_an_import_goes_into_the_network_the_editor_shows_one_reused_each_time(self):
        self.add()
        asset_id, row, _files = self.saved()
        with hou.undos.disabler():
            library_node = hou.node("/stage").createNode("materiallibrary", "sl_library")
            geometry = hou.node("/obj").createNode("geo", "sl_geometry")
            network = hou.node("/obj").createNode("matnet", "sl_network")
        for made in (library_node, geometry, network):
            self.addCleanup(test_support.drop_node, made)
        placed, refused = {}, {}
        for shown in (library_node, network, hou.node("/mat"), geometry, hou.node("/obj"), hou.node("/out")):
            editor = types.SimpleNamespace(pwd=lambda shown=shown: shown)
            before = scene()
            with mock.patch.object(nodes.NodeHandler, "network_editors",
                                   lambda editor=editor: [editor]):
                for _time in range(2):
                    ok, reason, created = material_actions.import_asset_to_scene(
                        self.model, self.model.index(row, 0))
                    for made in created:
                        self.addCleanup(test_support.drop_node, made)
                    if not ok:
                        refused[shown.path()] = (str(reason), before == scene())
            placed[shown.path()] = sorted({shown.path() for node in shown.children()
                                           if node.userData("assetlib_id") == asset_id})
        self.assertEqual({library_node.path(): [library_node.path()], network.path(): [network.path()],
                          "/mat": ["/mat"], geometry.path(): [], "/obj": [], "/out": []}, placed)
        self.assertEqual({where: (messages.NO_MATERIAL_DESTINATION_NETWORK, True)
                          for where in (geometry.path(), "/obj", "/out")}, refused,
                         "outside a material network an import made something or said another thing")
        with self.subTest("no network editor at all"):
            before = scene()
            with mock.patch.object(nodes.NodeHandler, "network_editors", lambda: []):
                ok, reason, created = material_actions.import_asset_to_scene(self.model, self.model.index(row, 0))
            for made in created:
                self.addCleanup(test_support.drop_node, made)
            self.assertEqual((False, messages.NO_MATERIAL_DESTINATION_NETWORK, True),
                             (ok, str(reason), before == scene()), "with no editor an import was made")

    def test_sl52_a_saved_selection_shows_the_node_its_own_wires_end_in(self):
        model = cop_library.CopLibrary(preferences=self.prefs)
        with hou.undos.disabler():
            net = hou.node("/obj").createNode("copnet", "sl52")
            first = net.createNode("constant", "outer_shell")
            second = first.createOutputNode("blur", "second")
            second.createOutputNode("blur", "third").setDisplayFlag(True)
        self.addCleanup(test_support.drop_node, net)

        def shown(node, items=None) -> str:
            node_actions.add_asset(model, node, "", "", items=items)
            return model.assets[model.find_asset_row_by_id(
                node.userData("assetlib_id"))].cop_net["thumb_node"]
        self.assertEqual(["second", "second", "third"], [
            shown(first, [first, second]), shown(second, [second, first]), shown(net)],
            "(either order of picking, the whole network)")

    def test_sl53_a_setup_houdini_refuses_a_network_for_is_not_put_elsewhere(self):
        model = cop_library.CopLibrary(preferences=self.prefs)
        with hou.undos.disabler():
            setup = hou.node("/obj").createNode("copnet", "sl53")
            setup.createNode("constant")
            geo = hou.node("/obj").createNode("geo", "sl53_geo")
            locked = geo.createNode("testgeometry_pighead")
        for made in (setup, geo):
            self.addCleanup(test_support.drop_node, made)
        node_actions.add_asset(model, setup, "", "")
        index = model.index(model.find_asset_row_by_id(setup.userData("assetlib_id")), 0)
        before = scene()
        ok, reason, created = node_actions.import_asset_to_scene(model, index, context_node=locked)
        for made in created:
            self.addCleanup(test_support.drop_node, made)
        self.assertEqual((False, [], True), (ok, created, before == scene()), reason)
        self.assertTrue(reason.startswith(messages.HOLDER_NOT_MADE % ("copnet", locked.path(), "")), reason)

    def test_sl54_an_import_takes_the_first_network_shown_that_can_hold_it(self):
        from amaze.pane import file_imports
        pane = test_support.fixture_pane(self)
        with hou.undos.disabler():
            made = {kind: hou.node("/obj").createNode(kind, "sl54_" + kind)
                    for kind in ("geo", "matnet", "copnet", "lopnet")}
            made["copnet"].createNode("constant")
        for node in made.values():
            self.addCleanup(test_support.drop_node, node)
        node_actions.add_asset(pane.cop_model, made["copnet"], "", "")
        setup = pane.cop_model.index(pane.cop_model.find_asset_row_by_id(
            made["copnet"].userData("assetlib_id")), 0)
        gold = next(row for row, asset in enumerate(pane.material_model.assets) if asset.name == "gold")

        def placed(action, *shown) -> str:
            """The type of the network `action` adds a node to, the editors showing `shown`."""
            before = {kind: set(node.children()) for kind, node in made.items()}
            editors = [types.SimpleNamespace(pwd=lambda kind=kind: made[kind]) for kind in shown]
            with mock.patch.object(nodes.NodeHandler, "network_editors", staticmethod(lambda: editors)):
                action()
            return " ".join(kind for kind, node in made.items() if set(node.children()) - before[kind])

        def material_import():
            material_actions.import_asset_to_scene(pane.material_model, pane.material_model.index(gold, 0))

        def as_reference():
            pane.material_model.assets[gold].import_as = "reference"
            material_import()
        for what, action, holds, first in (
                ("material", material_import, "matnet", "geo"),
                ("setup", lambda: node_actions.import_asset_to_scene(pane.cop_model, setup), "copnet", "geo"),
                ("file", lambda: file_imports.FileImports(pane).import_files(["/no/cube.bgeo"]), "geo", "matnet"),
                ("Reference", as_reference, "lopnet", "geo")):
            with self.subTest(what):
                self.assertEqual((holds, holds), (placed(action, holds, first), placed(action, first, holds)))

    def test_sl26_a_picture_that_fails_to_render_costs_only_the_picture(self):
        self.prefs.render_on_import = 1
        with mock.patch.object(thumbs.ThumbNailRenderer, "create_thumb",
                               side_effect=hou.OperationFailed("the render stopped")):
            self.assertTrue(self.add())
        asset_id, _row, own = self.saved()
        self.assertIn(asset_id, self.rows())
        self.assertTrue(os.path.isfile(own["mat"]))

    def test_lg26_the_log_says_which_textures_of_a_rendered_material_are_there(self):
        ocio, submitted = {"display": "sRGB - Display", "view": "ACES 1.0 - SDR Video"}, []
        for patcher in (
                mock.patch.object(preview.thumbnail_scene, "ocio_from_viewer", lambda: ocio),
                mock.patch.object(preview, "ocio_from_viewer", lambda: ocio),
                mock.patch.object(husk_job.jobs, "submit", lambda job, **k: submitted.append(job))):
            patcher.start()
            self.addCleanup(patcher.stop)
        self.addCleanup(lambda: [job.discard() for job in submitted])

        def logged(work) -> list:
            """{node: whether its texture is there} of each material the log names in `work`."""
            with test_support.captured_log() as log:
                work()
            return [{one["node"]: one["exists"] for one in record["data"]["textures"]}
                    for record in log.records("thumb") if "textures" in record["data"]]

        def render():
            self.assertEqual("", thumbs.ThumbNailRenderer.render_assets(
                self.prefs, [self.model.assets[self.saved()[1]]]))
        self.assertEqual([], logged(self.add), "a save, whose textures are not in place yet, named them")
        self.assertEqual([{"texture": True, "plate": True}], logged(render))
        os.remove(os.path.join(os.path.dirname(self.saved()[2]["mat"]), "textures", "brick.png"))
        self.assertEqual([{"texture": False, "plate": True}], logged(render))
        with self.subTest("a texture of several tiles"):
            folder = os.path.dirname(self.texture)
            test_support.put(folder, "bark.1001.png", b"bark")
            self.texture = os.path.join(folder, "bark.<UDIM>.png")
            self.node = self.karma("sl_bark")
            self.add()
            self.assertEqual([{"texture": True, "plate": True}], logged(render))

    def usd(self) -> tuple:
        """(the saved material's USD file, what `test_support.usd_material` reads in it)."""
        path = os.path.splitext(self.saved()[2]["mat"])[0] + ".usd"
        return path, (test_support.usd_material(path) if os.path.isfile(path) else None)

    def test_sl25_a_saved_material_holds_its_usd_written_again_at_each_save_over(self):
        self.add()
        prim, values, assets, unresolved = self.usd()[1]
        self.assertEqual(("sl_brick", 0.321, []),
                         (prim, round(values["surface.specular_roughness"], 4), unresolved))
        self.assertIn("./textures/brick.png", assets)
        self.change()
        self.assertTrue(self.save_over())
        self.assertEqual(0.5, round(self.usd()[1][1]["surface.specular_roughness"], 4))
        with self.subTest("a builder of a renderer that keeps no mark, holding a note and a box"):
            self.node = self.karma("sl_copper")
            with hou.undos.disabler():
                self.node.createStickyNote()
                self.node.createNetworkBox().addItem(self.node.node("surface"))
            with mock.patch.object(nodes, "renderer_of", lambda node: renderers.REDSHIFT.key), \
                    mock.patch.object(preview, "write_material", wraps=preview.write_material) as write:
                self.assertTrue(self.add())
            self.assertIsInstance(write.call_args[0][0], hou.Node, "the USD writer was not handed the builder itself")
            prim, values, _assets, unresolved = self.usd()[1]
            self.assertEqual(("sl_copper", 0.321, []),
                             (prim, round(values["surface.specular_roughness"], 4), unresolved))
        with hou.undos.disabler():    # a loose surface: the writer is handed its nodes, not a builder
            loose = hou.node("/mat").createNode("mtlxstandard_surface", "sl_loose")
            loose.parm("specular_roughness").set(0.123)
            image = hou.node("/mat").createNode("mtlximage", "sl_loose_texture")
            image.parm("file").set(self.texture)
            loose.setNamedInput("base_color", image, 0)
            collect = loose.createOutputNode("collect", "sl_collect")
        for made in (image, loose, collect):
            self.addCleanup(test_support.drop_node, made)
        self.node = loose
        self.add()
        prim, values, assets, unresolved = self.usd()[1]
        self.assertEqual(("sl_loose", 0.123, {"./textures/brick.png"}, []), (
            prim, round(values["sl_loose.specular_roughness"], 4), set(assets), unresolved))

    def test_sl30_a_reference_without_its_usd_file_is_refused_with_the_reason_a_save_left(self):
        with hou.undos.disabler():
            stage = hou.node("/stage").createNode("lopnet", "sl30_into")
        self.addCleanup(test_support.drop_node, stage)
        with mock.patch.object(preview, "write_material", side_effect=usd_files.NotWritten("no surface")):
            self.add()
        asset_id, row, _files = self.saved()
        self.model.assets[row].import_as = material.REFERENCE
        before, files = scene(), state(self.prefs.dir)
        with mock.patch.object(debug, "refuse") as told:
            brought = material_actions.import_asset_to_scene(
                self.model, self.model.index(row, 0), context_node=stage)
        self.assertEqual(((False, "", []), [mock.call(messages.REFERENCE_HAS_NO_USD % ("sl_brick", "no surface"))]),
                         (brought, told.call_args_list))
        self.assertEqual((before, files), (scene(), state(self.prefs.dir)), "something was made or written")
        self.assertTrue(self.save_over())
        self.assertEqual((True, None), (self.usd()[1] is not None,
                                        usd_files.listed(self.prefs, MATERIALS, asset_id)))
        self.change()
        with mock.patch.object(preview, "write_material", side_effect=OSError("the disk is full")):
            self.assertTrue(self.save_over())
        library_db.flush(self.prefs)
        held = library_db.guard_of(self.prefs).read(MATERIALS).document[usd_files.NO_USD]
        self.assertEqual((None, usd_files.entry("the disk is full", again=True)),
                         (self.usd()[1], {key: held[asset_id][key] for key in ("why", "needs", "again")}))

    def test_sl51_a_save_over_that_fails_leaves_the_material_as_it_was(self):
        self.add()
        asset_id, row, files = self.saved()
        own = os.path.dirname(files["mat"])

        def kept() -> tuple:
            record = self.model.assets[self.model.find_asset_row_by_id(asset_id)]
            return ({name: read(os.path.join(own, name)) for name in os.listdir(own)
                     if os.path.isfile(os.path.join(own, name))}, record.get_as_dict(),
                    usd_files.listed(self.prefs, MATERIALS, asset_id))
        before = kept()
        self.assertIn(asset_id + ".usd", before[0], "premise: it has its USD file")
        self.change()
        full = test_support.full_disk_for(os.path.join(self.prefs.dir, MATERIALS))
        with mock.patch.object(preview, "write_material", side_effect=usd_files.NotWritten("no surface")), full, \
                mock.patch.object(thumbs.ThumbNailRenderer, "render_batch") as rendered, \
                mock.patch.object(debug, "alert"), self.assertRaises(material_actions.UpdateRefused) as refused:
            self.save_over()
        self.assertEqual((before, 0, "the disk is full"), (kept(), rendered.call_count, str(refused.exception)))
        with mock.patch.object(preview, "write_material", side_effect=usd_files.NotWritten("no surface")):
            self.assertTrue(self.save_over())
        entry = usd_files.listed(self.prefs, MATERIALS, asset_id)
        self.assertEqual((False, "no surface"), (os.path.isfile(self.usd()[0]), entry and entry["why"]))

    def vase(self):
        """A geo that names the scene material twice; the material reads a COP network inside it."""
        with hou.undos.disabler():
            vase = hou.node("/obj").createNode("geo", "sl_vase")
            vase.parmTuple("t").set((3.0, 0.5, -2.0))
            vase.parm("shop_materialpath").set(self.node.path())    # on the object, by its full path
            canvas = vase.createNode("copnet", "paint").createNode("constant", "canvas")
            assign = vase.createNode("box", "the_box").createOutputNode("material", "assign")
            assign.parm("shop_materialpath1").set("../../../mat/" + self.node.name())    # by a relative one
            self.node.createNode("mtlximage", "back").parm("file").set("op:" + canvas.path())
        self.addCleanup(test_support.drop_node, vase)
        return vase

    def test_sl34_a_node_setup_is_saved_with_the_materials_and_cop_networks_it_points_to(self):
        model = cop_library.CopLibrary(preferences=self.prefs)
        vase = self.vase()
        with hou.undos.disabler():
            plain = hou.node("/obj").createNode("geo", "sl_plain")
            plain.createNode("box")
        self.addCleanup(test_support.drop_node, plain)
        before = [digest(node) for node in (vase, self.node, self.cops)]
        self.assertEqual(("SOP", "SOP"), (node_actions.add_asset(model, vase, "", ""),
                                          node_actions.add_asset(model, plain, "", "")))
        self.assertEqual(before, [digest(node) for node in (vase, self.node, self.cops)],
                         "the save changed a node in the scene")
        asset_id = vase.userData("assetlib_id")
        own, bare = (model.asset_files(node.userData("assetlib_id")) for node in (vase, plain))
        textures = os.path.join(os.path.dirname(own["links"]), library_files.TEXTURES)
        self.assertEqual((True, False, ["brick.png"], ["$AMAZEASSET/textures/brick.png"]), (
            os.path.isfile(own["links"]), os.path.exists(bare["links"]),
            os.listdir(textures) if os.path.isdir(textures) else [],
            model.assets[model.find_asset_row_by_id(asset_id)]._extra.get("textures")),
            "(a links file, none for a setup with no links, the texture's copy, the row's texture list)")

    def test_sl35_a_node_setup_loads_with_its_linked_nodes_where_they_were_saved_from(self):
        model = cop_library.CopLibrary(preferences=self.prefs)
        vase = self.vase()
        node_actions.add_asset(model, vase, "", "")
        asset_id = vase.userData("assetlib_id")
        index = model.index(model.find_asset_row_by_id(asset_id), 0)
        textures = os.path.realpath(os.path.join(
            os.path.dirname(model.asset_files(asset_id)["links"]), library_files.TEXTURES))
        for gone in (vase, self.node, self.cops):    # a scene that never held them
            test_support.drop_node(gone)

        def dropped(number: str) -> list:
            """The node each path of a dropped vase and of its material names, read as text."""
            before = scene()
            ok, reason, created = node_actions.import_asset_to_scene(model, index, context_node=hou.node("/obj"))
            self.assertTrue(ok, reason)
            for path in sorted(scene() - before):
                if os.path.dirname(path) in before:
                    self.addCleanup(test_support.drop_node, hou.node(path))
            brick = hou.node("/mat/sl_brick" + number)
            self.assertEqual("/obj/sl_vase" + number, created[0].path())
            self.assertIsNotNone(brick, "the material is not at its saved path")
            texture = hou.text.expandString(brick.node("texture").parm("file").unexpandedString())
            return [created[0].node("assign").parm("shop_materialpath1").evalAsNode().path(),
                    created[0].parm("shop_materialpath").unexpandedString(),
                    brick.node("plate").parm("file").unexpandedString(),
                    brick.node("back").parm("file").unexpandedString(),
                    os.path.realpath(os.path.dirname(texture)) == textures and os.path.isfile(texture),
                    hou.node("/obj/sl_cops%s/plate" % number) is not None]
        self.assertEqual(["/mat/sl_brick", "/mat/sl_brick", "op:/obj/sl_cops/plate",
                          "op:/obj/sl_vase/paint/canvas", True, True], dropped(""))
        self.assertEqual(["/mat/sl_brick1", "/mat/sl_brick1", "op:/obj/sl_cops1/plate",
                          "op:/obj/sl_vase1/paint/canvas", True, True], dropped("1"),
                         "with the names taken, a path does not name the copy this load made")
        self.assertEqual(("op:/obj/sl_cops/plate", "/mat/sl_brick"), (
            hou.node("/mat/sl_brick/plate").parm("file").unexpandedString(),
            hou.node("/obj/sl_vase").parm("shop_materialpath").unexpandedString()),
            "the second load changed a path of the first")
        with hou.undos.disabler():
            into = hou.node("/obj").createNode("geo", "sl_into")
        self.addCleanup(test_support.drop_node, into)
        for number, paint in (("2", "paint"), ("3", "paint1")):    # twice among one network's own nodes
            before = scene()
            ok, reason, created = node_actions.import_asset_to_scene(model, index, context_node=into)
            self.assertTrue(ok, reason)
            for path in sorted(scene() - before):
                if os.path.dirname(path) in before and not path.startswith(into.path() + "/"):
                    self.addCleanup(test_support.drop_node, hou.node(path))
            assign = next(node for node in created if node.type().name() == "material")
            self.assertEqual(("/mat/sl_brick" + number, "op:%s/%s/canvas" % (into.path(), paint)), (
                assign.parm("shop_materialpath1").evalAsNode().path(),
                hou.node("/mat/sl_brick%s/back" % number).parm("file").unexpandedString()),
                "a load among a network's own nodes names another load's node")
        with hou.undos.disabler():    # no linked node, and a path to a node of its own by its full path
            own = hou.node("/obj").createNode("geo", "sl_own")
            canvas = own.createNode("copnet", "paint").createNode("constant", "canvas")
            own.createNode("attribfrommap", "read").parm("filename").set("op:" + canvas.path())
        self.addCleanup(test_support.drop_node, own)
        node_actions.add_asset(model, own, "", "")
        ok, reason, created = node_actions.import_asset_to_scene(model, model.index(
            model.find_asset_row_by_id(own.userData("assetlib_id")), 0), context_node=hou.node("/obj"))
        self.assertTrue(ok, reason)
        self.addCleanup(test_support.drop_node, created[0])
        self.assertEqual("op:%s/paint/canvas" % created[0].path(),
                         created[0].node("read").parm("filename").unexpandedString())
        with hou.undos.disabler():    # a material two networks down, which the scene then lacks
            kit = hou.node("/obj").createNode("subnet", "sl_kit")
            glaze = kit.createNode("matnet", "shaders").createNode("subnet", "glaze")
            pot = hou.node("/obj").createNode("geo", "sl_pot")
            pot.createNode("box").createOutputNode("material", "assign").parm(
                "shop_materialpath1").set(glaze.path())
        self.addCleanup(test_support.drop_node, pot)
        node_actions.add_asset(model, pot, "", "")
        index = model.index(model.find_asset_row_by_id(pot.userData("assetlib_id")), 0)
        test_support.drop_node(kit)
        ok, reason, created = node_actions.import_asset_to_scene(model, index, context_node=hou.node("/obj"))
        self.assertTrue(ok, reason)
        self.addCleanup(test_support.drop_node, created[0])
        made = hou.node("/obj/sl_kit")
        self.assertIsNotNone(made, "the network above the material's own was not made")
        self.addCleanup(test_support.drop_node, made)
        self.assertEqual(("subnet", "matnet", "/obj/sl_kit/shaders/glaze"), (
            made.type().name(), made.node("shaders").type().name(),
            created[0].node("assign").parm("shop_materialpath1").evalAsNode().path()))
        test_support.drop_node(made)
        links = model.asset_files(pot.userData("assetlib_id"))["links"]
        with open(links, "rb") as handle:    # as a session that lacks the network's type reads it
            held = handle.read()
        with open(links, "wb") as handle:
            handle.write(held.replace(b'shaders": "matnet"', b'shaders": "matneQ"'))
        before = scene()
        ok, reason, created = node_actions.import_asset_to_scene(model, index, context_node=hou.node("/obj"))
        self.assertEqual((False, [], before, messages.LINKED_NETWORK_MISSING % ("sl_pot", "/obj/sl_kit/shaders")),
                         (ok, created, scene(), str(reason)))

    def test_sl41_a_setup_whose_linked_nodes_need_a_plugin_not_loaded_is_not_imported(self):
        model = cop_library.CopLibrary(preferences=self.prefs)
        vase = self.vase()
        node_actions.add_asset(model, vase, "", "")
        asset_id = vase.userData("assetlib_id")
        index = model.index(model.find_asset_row_by_id(asset_id), 0)
        links = model.asset_files(asset_id)["links"]
        held = read(links)
        self.assertIn(b"type = mtlxstandard_surface", held, "premise: the links file holds the material")
        with open(links, "wb") as handle:    # as a session without the material's plugin reads it
            handle.write(held.replace(b"type = mtlxstandard_surface", b"type = mtlxstandard_surfacQ"))
        with hou.undos.disabler():
            shown = hou.node("/obj").createNode("geo", "sl_shown")
        self.addCleanup(test_support.drop_node, shown)
        for where in (shown, hou.node("/obj")):
            before = scene()
            ok, reason, created = node_actions.import_asset_to_scene(model, index, context_node=where)
            for path in sorted(scene() - before):
                if os.path.dirname(path) in before:
                    self.addCleanup(test_support.drop_node, hou.node(path))
            self.assertEqual((False, [], before), (ok, created, scene()), where.path())
            self.assertIn("mtlxstandard_surfacQ", str(reason))

    def test_sl36_a_new_node_gets_the_values_saved_from_the_node(self):
        model = cop_library.CopLibrary(preferences=self.prefs)
        with hou.undos.disabler():
            setup = hou.node("/obj").createNode("geo", "sl_placed")
            setup.createNode("box")
            setup.parmTuple("t").set((3.0, 0.5, -2.0))
            setup.parm("ry").setExpression("$F * 2")
            group = setup.parmTemplateGroup()    # the parameter layout: one no geo has of its own
            group.append(hou.FloatParmTemplate("sl_spare", "Spare", 1))
            setup.setParmTemplateGroup(group)
            setup.parm("sl_spare").set(0.4)
            loose = hou.node("/obj").createNode("geo", "sl_loose")
        for made in (setup, loose):
            self.addCleanup(test_support.drop_node, made)

        def spare(node):
            return None if node.parm("sl_spare") is None else round(node.parm("sl_spare").eval(), 3)
        node_actions.add_asset(model, setup, "", "")
        index = model.index(model.find_asset_row_by_id(setup.userData("assetlib_id")), 0)
        ok, reason, created = node_actions.import_asset_to_scene(model, index, context_node=hou.node("/obj"))
        self.assertTrue(ok, reason)
        self.addCleanup(test_support.drop_node, created[0])
        self.assertEqual(((3.0, 0.5, -2.0), ["$F * 2"], 0.4), (
            created[0].parmTuple("t").eval(), [key.expression() for key in created[0].parm("ry").keyframes()],
            spare(created[0])))
        ok, reason, _created = node_actions.import_asset_to_scene(model, index, context_node=loose)
        self.assertTrue(ok, reason)
        self.assertEqual(((0.0, 0.0, 0.0), None), (loose.parmTuple("t").eval(), spare(loose)),
                         "a network already there took the values or the parameter layout")
        box = setup.children()[0]
        node_actions.add_asset(model, box, "", "", items=[box])
        index = model.index(model.find_asset_row_by_id(box.userData("assetlib_id")), 0)
        ok, reason, created = node_actions.import_asset_to_scene(model, index, context_node=hou.node("/obj"))
        self.assertTrue(ok, reason)
        self.addCleanup(test_support.drop_node, created[0])
        self.assertEqual(((3.0, 0.5, -2.0), 0.4), (created[0].parmTuple("t").eval(), spare(created[0])),
                         "a selection's new network lacks the values or layout of the one it was saved from")


    def test_sl39_a_saved_node_takes_the_place_of_the_one_houdini_makes_with_a_new_network(self):
        model = cop_library.CopLibrary(preferences=self.prefs)

        def loaded(node, items=None):
            """The new network `node`'s saved setup loads into from /obj."""
            node_actions.add_asset(model, node, "", "", items=items)
            ok, reason, created = node_actions.import_asset_to_scene(model, model.index(
                model.find_asset_row_by_id(node.userData("assetlib_id")), 0), context_node=hou.node("/obj"))
            self.assertTrue(ok, reason)
            self.addCleanup(test_support.drop_node, created[0])
            return created[0]
        with hou.undos.disabler():
            farm = hou.node("/obj").createNode("topnet", "sl39_farm")
            solver = hou.node("/obj").createNode("dopnet", "sl39_solver")
            for made in (farm, solver):
                self.addCleanup(test_support.drop_node, made)
                made.children()[0].setComment("the saved one")
            work = farm.createNode("genericgenerator", "work")
            work.setDisplayFlag(True)
        own = [(farm.children()[0].name(), ""), ("work", "")]
        for made in (farm, solver):    # whole: Houdini's own node of a new network is in the file
            again = loaded(made)
            self.assertEqual(sorted((node.name(), node.comment()) for node in made.children()),
                             sorted((node.name(), node.comment()) for node in again.children()))
            if made is farm:
                self.assertEqual("the saved one", again.parm("topscheduler").evalAsNode().comment(),
                                 "the new network does not use the saved scheduler")
        again = loaded(work, [work])    # a selection without one keeps the new network's own
        self.assertEqual(own, sorted((node.name(), node.comment()) for node in again.children()))

    def test_sl40_a_path_to_a_node_outside_a_saved_selection_stays_as_written(self):
        model = cop_library.CopLibrary(preferences=self.prefs)
        with hou.undos.disabler():
            source = hou.node("/obj").createNode("geo", "sl40_source")
            other = source.createNode("null", "OUT_other")
            box = source.createNode("box", "the_box")
            read = source.createNode("object_merge", "read")
            read.parm("numobj").set(3)
            for number, path in enumerate((other.path(), box.path(), "../OUT_other"), 1):
                read.parm("objpath%d" % number).set(path)
            into = hou.node("/obj").createNode("geo", "sl40_into")
        for made in (source, into):
            self.addCleanup(test_support.drop_node, made)
        node_actions.add_asset(model, read, "", "", items=[box, read])
        index = model.index(model.find_asset_row_by_id(read.userData("assetlib_id")), 0)
        for where in (into, hou.node("/obj")):    # among a network's nodes, and in a new network
            ok, reason, created = node_actions.import_asset_to_scene(model, index, context_node=where)
            self.assertTrue(ok, reason)
            held = into if where == into else created[0]
            if where != into:
                self.addCleanup(test_support.drop_node, held)
            self.assertEqual([other.path(), held.path() + "/the_box", "../OUT_other"], [
                held.node("read").parm("objpath%d" % number).unexpandedString() for number in (1, 2, 3)],
                where.path())

    def with_ramps(self):
        """A network with a ramp of numbers, `fade`, and one of colours, `tint`, among its controls."""
        with hou.undos.disabler():
            setup = hou.node("/obj").createNode("geo", "sl_ramps")
            setup.createNode("box")
            group = setup.parmTemplateGroup()
            group.append(hou.RampParmTemplate("fade", "Fade", hou.rampParmType.Float))
            group.append(hou.RampParmTemplate("tint", "Tint", hou.rampParmType.Color))
            setup.setParmTemplateGroup(group)
        self.addCleanup(test_support.drop_node, setup)
        return setup

    def loaded_again(self, setup, values=None):
        """`setup` saved in the Node section and loaded; with `values`, from an older record of those."""
        model = cop_library.CopLibrary(preferences=self.prefs)
        node_actions.add_asset(model, setup, "", "")
        asset_id = setup.userData("assetlib_id")
        if values is not None:    # a ramp without a count, as an Amaze before SL-45 wrote it
            record = model.asset_files(asset_id)["json"]
            found = asset_record.load(record)[0]
            test_support.put(*os.path.split(record), asset_record.encode(dict(
                found, format=2, builder=dict(found["builder"], values=values))))
            test_support.updated(self, self.prefs)
            self.assertEqual(asset_record.FORMAT, asset_record.load(record)[0]["format"])
        ok, reason, created = node_actions.import_asset_to_scene(
            model, model.index(model.find_asset_row_by_id(asset_id), 0), context_node=hou.node("/obj"))
        self.assertTrue(ok, reason)
        self.addCleanup(test_support.drop_node, created[0])
        return created[0]

    @staticmethod
    def points(node, name: str) -> list:
        """(parm name, value) of every point of `node`'s ramp `name`: by number, as `eval` sorts them."""
        return [(parm.name(), round(parm.eval(), 3)) for parm in node.parm(name).multiParmInstances()]

    def test_sl45_a_ramp_among_the_controls_loads_back_with_every_point(self):
        basis = hou.rampBasis
        setup = self.with_ramps()
        setup.parm("fade").set(hou.Ramp((basis.Linear, basis.Constant, basis.BSpline, basis.Linear),
                                        (0, 0.3, 0.6, 1), (0, 0.8, 0.2, 0)))
        setup.parm("tint").set(hou.Ramp((basis.Linear, basis.CatmullRom, basis.Linear), (0, 0.5, 1),
                                        ((1, 0, 0), (0, 1, 0), (0, 0, 1))))
        loaded = self.loaded_again(setup)
        for name in ("fade", "tint"):
            with self.subTest(name):
                self.assertEqual(self.points(setup, name), self.points(loaded, name))
        with self.subTest("points out of position order keep their numbers"):
            setup.parm("fade2pos").set(0.9)
            self.assertEqual(self.points(setup, "fade"), self.points(self.loaded_again(setup), "fade"))
        with self.subTest("set back to what a new ramp has"):
            fresh = self.points(self.with_ramps(), "fade")
            setup.parm("fade").set(hou.Ramp((basis.Linear,) * 2, (0, 1), (0.0, 1.0)))
            self.assertEqual((fresh, fresh), (
                self.points(setup, "fade"), self.points(self.loaded_again(setup), "fade")))
        for count in (2, 1):
            with self.subTest("%d points, all at their defaults" % count):
                setup.parm("fade").set(1)    # the points added next are at their defaults
                setup.parm("fade").set(count)
                saved = self.points(setup, "fade")
                self.assertEqual((3 * count, {0.0, 1}), (len(saved), {value for _name, value in saved}))
                self.assertEqual(saved, self.points(self.loaded_again(setup), "fade"))
        with self.subTest("a point with a keyframe, and one with an expression"):
            setup.parm("fade").set(hou.Ramp((basis.Linear,) * 4, (0, 0.5, 0.6, 1), (0, 0.8, 1, 0.3)))
            key = hou.Keyframe()
            key.setFrame(24)
            key.setValue(0.7)
            setup.parm("fade3value").setKeyframe(key)
            setup.parm("fade4pos").setExpression("$F/100")
            loaded = self.loaded_again(setup)
            self.assertEqual(self.points(setup, "fade"), self.points(loaded, "fade"))
            for name in ("fade3value", "fade4pos"):
                self.assertEqual([each.asJSON() for each in setup.parm(name).keyframes()],
                                 [each.asJSON() for each in loaded.parm(name).keyframes()], name)

    def test_sl46_a_ramp_of_an_older_record_gets_the_points_the_record_names(self):
        named = {"fade2pos": 0.3, "fade2value": 0.8, "fade2interp": 0,    # none at its default, no count
                 "fade3pos": 0.6, "fade3value": 0.2, "fade3interp": 5, "fade10pos": 1.0, "fade10value": 1.0,
                 "tint1cr": 1.0, "tint2pos": 0.5, "tint2cg": 1.0, "tint3pos": 1.0, "tint3cb": 1.0}
        loaded = self.loaded_again(self.with_ramps(), {name: {"val": value} for name, value in named.items()})
        for ramp, count, parts in (("fade", 10, ("pos", "value", "interp")),
                                   ("tint", 3, ("pos", "cr", "cg", "cb", "interp"))):
            with self.subTest(ramp):
                names = ["%s%d%s" % (ramp, number, part) for number in range(1, count + 1) for part in parts]
                self.assertEqual([(name, named.get(name, 1 if name.endswith("interp") else 0)) for name in names],
                                 self.points(loaded, ramp))

    def test_sl50_an_expression_an_older_record_holds_is_updated_and_loads_the_same(self):
        setup, language = self.with_ramps(), hou.exprLanguage
        written = {"tx": ("$F * 2", language.Hscript), "ty": ("hou.frame() + 1", language.Python),
                   "fade2pos": ("bezier()", language.Hscript), "shop_materialpath": ("opfullpath('.')", language.Hscript)}
        for name, (expression, spoken) in written.items():
            setup.parm(name).setExpression(expression, spoken)
        older = {name: {"expr": expression, "lang": spoken.name()} for name, (expression, spoken) in written.items()}
        loaded = self.loaded_again(self.with_ramps(), older)
        values = asset_record.load(cop_library.CopLibrary(preferences=self.prefs).asset_files(
            loaded.userData("assetlib_id"))["json"])[0]["builder"]["values"]
        for name, (expression, spoken) in written.items():
            with self.subTest(name):
                saved, again = setup.parm(name), loaded.parm(name)
                self.assertEqual({"keys": [{"time": 0.0, "expression": expression, "language": spoken.name()}]},
                                 values[name])
                self.assertEqual([each.asJSON() for each in saved.keyframes()],
                                 [each.asJSON() for each in again.keyframes()])
                self.assertEqual((expression, spoken), (again.expression(), again.expressionLanguage()))

    def test_sl48_a_list_of_rows_loads_back_with_every_value_of_every_row(self):
        def listed(name: str, *held, count=0):
            made = hou.FolderParmTemplate(name, name, folder_type=hou.folderType.MultiparmBlock,
                                          default_value=count)
            for template in held:
                made.addParmTemplate(template)
            return made

        def rows_of(node) -> dict:
            """Every parm of a row, of a list in a row and of a ramp in a row, as it is written."""
            return {parm.name(): parm.rawValue() for parm in node.parms() if parm.isMultiParmInstance()}

        def with_rows():    # in the record, sorted by name, each row and inner list is before its list
            setup = self.with_ramps()
            group = setup.parmTemplateGroup()
            group.append(listed(
                "rows", hou.FloatParmTemplate("amount#", "Amount", 1), hou.StringParmTemplate("word#", "Word", 1),
                listed("cells#", hou.FloatParmTemplate("a_cell#_#", "Cell", 1), count=1),
                hou.RampParmTemplate("curve#", "Curve", hou.rampParmType.Float), count=2))
            setup.setParmTemplateGroup(group)
            return setup
        setup = with_rows()
        with self.subTest("the count at its default"):
            setup.parm("amount2").set(1.5)
            self.assertEqual(rows_of(setup), rows_of(self.loaded_again(setup)))
        with self.subTest("fewer rows than a new node has"):
            setup.parm("rows").set(1)
            self.assertEqual(rows_of(setup), rows_of(self.loaded_again(setup)))
        setup.parm("rows").set(3)
        setup.parm("amount3").setExpression("$F * 2")
        setup.parm("word1").set("$HIP/one")
        setup.parm("cells2").set(3)
        setup.parm("a_cell2_3").set(0.25)
        setup.parm("cells3").set(0)
        setup.parm("cells3").set(1)
        setup.parm("curve3").set(4)
        setup.parm("curve3_4value").set(0.4)
        saved = rows_of(setup)
        self.assertEqual({"a_cell1_1", "a_cell2_1", "a_cell2_2", "a_cell2_3", "a_cell3_1"},
                         {name for name in saved if name.startswith("a_cell")}, "premise")
        with self.subTest("lists and a ramp in the rows"):
            self.assertEqual(saved, rows_of(self.loaded_again(setup)))
        with self.subTest("a count with an expression"):
            setup.parm("rows").setExpression("1 + 2")
            loaded = self.loaded_again(setup)
            self.assertEqual((saved, "1 + 2"), (rows_of(loaded), loaded.parm("rows").expression()))
        with self.subTest("an older record: a ramp in a row has no count there"):
            loaded = self.loaded_again(with_rows(), {name: {"val": value} for name, value in {
                "rows": 3, "amount1": 1.5, "amount3": 2.5, "curve3_2pos": 0.5, "curve3_3value": 0.4}.items()})
            self.assertEqual([1.5, 0.0, 2.5], [loaded.evalParm("amount%d" % row) for row in (1, 2, 3)])
            self.assertEqual([("curve3_1pos", 0.0), ("curve3_1value", 0.0), ("curve3_1interp", 1),
                              ("curve3_2pos", 0.5), ("curve3_2value", 0.0), ("curve3_2interp", 1),
                              ("curve3_3pos", 0.0), ("curve3_3value", 0.4), ("curve3_3interp", 1)],
                             self.points(loaded, "curve3"))

    def test_sl47_a_cop_network_in_the_scene_is_used_again_only_while_its_file_is_the_same(self):
        in_scene = set(hou.node("/obj").children())
        self.addCleanup(lambda: [test_support.drop_node(node)
                                 for node in set(hou.node("/obj").children()) - in_scene])

        def read_by(material_node):
            """The COP network the loaded material reads."""
            return hou.node(material_node.node("plate").parm("file").eval()[len("op:"):]).parent()
        self.add()
        first = self.imported(target="mat")
        older = read_by(first)
        self.assertEqual(older, read_by(self.imported(target="mat")), "the same file was loaded twice")
        self.change()
        self.assertTrue(self.save_over())
        newer = read_by(self.imported(target="mat"))
        self.assertEqual((False, True), (newer == older, newer.node("extra1") is not None),
                         "(the older network was used, it holds the node saved since)")
        self.assertEqual(older, read_by(first), "the material imported before lost its network")
        self.assertEqual(newer, read_by(self.imported(target="mat")), "the same file was loaded twice")
        for made in (older, newer):    # as a scene saved before holds them: named by the asset alone
            for key in made.userDataDict():
                if key != nodes.COMPANION_OF:
                    made.destroyUserData(key)
        again = read_by(self.imported(target="mat"))
        self.assertNotIn(again, (older, newer))
        self.assertEqual(again, read_by(self.imported(target="mat")), "the same file was loaded twice")


class ImportIsTheDoubleClickTest(unittest.TestCase):
    """The pane engine on the fixture library, a tile in every section, two networks shown."""

    CASES = (    # (section, tile, the one node selected that takes the tile: (network, type))
        ("material", "gold", None), ("cop", "plate", None),
        ("gradient", "dusk", None), ("gradient", "dusk", ("matnet", "hmtlxrampc")),
        ("code", "tint", None), ("code", "tint", ("geo", "attribwrangle")),
        ("file", "ramp.png", None), ("file", "ramp.png", ("matnet", "mtlximage")),
        ("file", "cube.bgeo", None), ("file", "cube.bgeo", ("geo", "file")))

    def test_sl28_import_in_a_tiles_menu_does_what_a_double_click_on_that_tile_does(self):
        pane = test_support.fixture_pane(self)
        pane.code_model.add_snippet("@Cd = {1, 0, 0};", "tint", "VEX", "", "")
        pane.gradient_model.add_user_gradient("dusk", "", {"keys": [0.0, 1.0], "values": [[1, 0, 0], [0, 0, 1]],
                                                            "bases": ["Linear", "Linear"]})
        plate = material.Material()
        plate.set_data("plate", "", "", "Cop")
        pane.cop_model.add_saved(plate)
        pane.file_files_model.set_folder(pane.prefs.file_folders[0])    # the fixture's files
        test_support.listed(pane.file_files_model)
        shown, imports, told = {}, [], []
        self.addCleanup(lambda: [test_support.drop_node(network) for network in shown.values()])

        def imported(model, index, *args, **kwargs):    # the library's own import is proved by SL-20
            imports.append((model.assets[index.row()].name, args, kwargs))
            return True, "", []

        def effect(key, tile, taker, gesture) -> tuple:
            """(the nodes and set parameters, the imports, the refusals) of `gesture` on `tile`."""
            shown.update((kind, hou.node("/obj").createNode(kind, "sl28_" + kind)) for kind in ("geo", "matnet"))
            hou.clearAllSelected()
            if taker:
                shown[taker[0]].createNode(taker[1], "taker").setSelected(True)
            section, pane.current_section = pane.sections[key], key
            proxy, flag = getattr(pane, section.proxy_attr), QtCore.QItemSelectionModel.SelectionFlag
            names = [proxy.index(row, 0).data() for row in range(proxy.rowCount())]
            self.assertIn(tile, names, "premise: the tile is not shown")
            index = proxy.index(names.index(tile), 0)
            section.grid_selection_model().select(index, flag.ClearAndSelect | flag.Rows)    # as a click does
            del imports[:], told[:]
            gesture(section, index)
            done = [(node.path(), node.type().name(), [(parm.name(), str(parm.rawValue())) for parm in node.parms()
                                                       if not parm.isAtDefault()])
                    for network in shown.values() for node in network.allSubChildren()]
            for network in shown.values():
                test_support.drop_node(network)
            return done, list(imports), list(told)

        def import_row(section, index) -> None:
            """The tile menu's Import row picked, as the pane's menu runs it."""
            entry, = [entry for entry in section.GRID_MENU if entry.label == "Import"]
            menu = menus.Menu(section, (entry,), [index], index)
            self.assertTrue(menu.rows[0]["enabled"], "Import is greyed")
            menu.run(menu.rows[0]["key"])
        editors = staticmethod(lambda: [types.SimpleNamespace(pwd=lambda net=net: net) for net in shown.values()])
        with mock.patch.object(nodes.NodeHandler, "network_editors", editors), \
                mock.patch.object(material_actions, "import_asset_to_scene", imported), \
                mock.patch.object(node_actions, "import_asset_to_scene", imported), \
                mock.patch.object(debug, "refuse", lambda reason, **kwargs: told.append(str(reason))):
            for key, tile, taker in self.CASES:
                with self.subTest(section=key, tile=tile, selected=taker):
                    clicked = effect(key, tile, taker, lambda section, index: pane.double_click(index))
                    self.assertNotEqual(effect(key, tile, taker, lambda *_: None), clicked,
                                        "premise: the double-click did nothing")
                    self.assertEqual(clicked, effect(key, tile, taker, import_row))
        self.assertEqual({key for key, section in pane.sections.items()
                          if any(entry.label == "Import" for entry in section.GRID_MENU)},
                         {key for key, _tile, _taker in self.CASES}, "a section with Import has no case")


class WhatTheSceneHoldsTest(unittest.TestCase):

    def test_sl31_a_material_set_to_reference_goes_into_a_lop_network_as_a_reference_lop(self):
        from amaze.helpers import helpers
        from amaze.render import material_usd
        pane = test_support.fixture_pane(self)
        model, prefs = pane.material_model, pane.prefs
        row = next(row for row in range(model.rowCount()) if model.assets[row].name == "gold")
        gold, index = model.assets[row], model.index(row, 0)
        gold.import_as = "reference"
        lopnet = hou.node("/stage").createNode("lopnet", "sl31")
        matnet = hou.node("/obj").createNode("matnet", "sl31")
        for made in (lopnet, matnet):
            self.addCleanup(test_support.drop_node, made)
        sphere = lopnet.createNode("sphere")
        sphere.setDisplayFlag(True)
        written = helpers.houdini_path(material_usd.usd_path(prefs, gold.mat_id), prefs.path_style)

        def brought(**where) -> tuple:
            """(type, inputs, file, prim, id) of what an import of gold makes."""
            ok, _reason, created = material_actions.import_asset_to_scene(model, index, **where)
            node = created[0] if ok and created else None
            if node is None or node.type().name() != "reference::2.0":
                return (node.type().category().name() if node is not None else None,)
            return (node.type().name(), list(node.inputs()), node.parm("filepath1").rawValue(),
                    node.parm("primpath1").eval(), node.userData("assetlib_id"))
        dropped = brought(context_node=lopnet)    # on the network's space: placed by the drop, unwired
        shown = staticmethod(lambda: [types.SimpleNamespace(pwd=lambda: lopnet)])
        with mock.patch.object(nodes.NodeHandler, "network_editors", shown):
            imported = brought()    # Import: below the node shown
        reference = ("reference::2.0", [], written, "/materials/gold", gold.mat_id)
        self.assertEqual((reference, reference[:1] + ([sphere],) + reference[2:], ("Vop",), True),
                         (dropped, imported, brought(context_node=matnet),
                          os.path.isfile(material_usd.usd_path(prefs, gold.mat_id))))
        pane.choose_tab("material")
        section, pressed = pane.sections["material"], pane.material_sorted_model.mapFromSource(index)
        flag = QtCore.QItemSelectionModel.SelectionFlag
        section.grid_selection_model().select(pressed, flag.ClearAndSelect | flag.Rows)    # as a press does
        with mock.patch.object(pane.drop_placement, "context_under_cursor", return_value=lopnet), \
                mock.patch.object(pane.drop_placement, "release_position_in", return_value=hou.Vector2(3, 4)):
            released = section.drop_material_at_release(pressed)
        self.assertEqual((True, 3, "reference::2.0", nodes.BUILDER_TYPE),
                         (released, len([made for made in lopnet.children() if made.type().name() == "reference::2.0"]),
                          section.material_holder_node_type(pressed, lopnet),
                          section.material_holder_node_type(pressed, matnet)), "(the drop on the network's space)")

    def test_sl29_scene_in_the_filter_menu_shows_the_materials_the_scene_holds(self):
        from amaze.core import category
        pane = test_support.fixture_pane(self)
        pane.choose_tab("material")
        section, grid, sidebar = pane.sections["material"], pane.material_sorted_model, pane.category_sorted_model
        gold = next(asset for asset in pane.material_model.assets if asset.name == "gold")

        def shown() -> tuple:
            """(the tiles' names, the count on the All row)"""
            return (sorted(grid.index(row, 0).data() for row in range(grid.rowCount())),
                    sidebar.index(0, 0).data(category.SIDEBAR_COUNT_ROLE))
        every = shown()
        self.assertGreater(len(every[0]), 1, "premise: the fixture holds more than gold")
        matnet = hou.node("/obj").createNode("geo", "sl29").createNode("matnet")
        self.addCleanup(test_support.drop_node, matnet.parent())
        held = matnet.createNode("subnet", "held")
        nodes.stamp_asset_id(held, gold.mat_id)
        nodes.stamp_asset_id(matnet.createNode("subnet", "other"), "no_such_asset")
        glass = next(asset for asset in pane.material_model.assets if asset.name == "glass")
        lopnet = hou.node("/stage").createNode("lopnet", "sl29")
        self.addCleanup(test_support.drop_node, lopnet)
        referenced = lopnet.createNode("reference::2.0")    # as a material dropped as a Reference
        nodes.stamp_asset_id(referenced, glass.mat_id)
        pane.choose_filter("Scene")
        with_gold = shown()
        held.destroy()
        referenced.destroy()
        pane.library.shared.scene_changed.emit()    # as Houdini opening another scene tells it
        without = shown()
        pane.choose_filter(section.ALL_ID)
        self.assertEqual(([section.ALL_ID, "Scene"], (["glass", "gold"], 2), ([], 0), every),
                         ([entry.id for entry in section.filter_entries()][:2], with_gold, without, shown()))

    def test_sl37_the_sidebar_counts_follow_every_change_to_a_sections_assets(self):
        from amaze.core import category
        pane = test_support.fixture_qml_pane(self).pane
        pane.choose_tab("cop")
        model, sidebar = pane.cop_model, pane.cop_category_sorted_model
        objects, other = (pane.cop_category_model.check_add_category(name) for name in ("Objects", "Other"))
        pane.prefs.hide_empty_categories = False
        pane.settings_applied()

        def counts() -> tuple:
            """(All, Objects, Other) as the sidebar shows them, None for a hidden row"""
            rows = [sidebar.index_of(key) for key in ("", objects, other)]
            return tuple(row.data(category.SIDEBAR_COUNT_ROLE) if row.isValid() else None for row in rows)
        every = counts()[0]
        with hou.undos.disabler():
            dropped = hou.node("/obj").createNode("geo", "sl37")
            dropped.createNode("box")
        self.addCleanup(test_support.drop_node, dropped)
        mime, setups = QtCore.QMimeData(), test_support.asset_ids(model)
        mime.setText(dropped.path())    # what a node dragged onto the pane carries
        with mock.patch.object(pane.ui, "open_save", lambda question, then: then(
                asks.SaveAnswer("cop", "sl37", objects, "", ""))):
            self.assertTrue(node_drop.save(pane, mime))
            self.assertTrue(test_support.pump_until(lambda: test_support.arrived(model, setups)))
        saved = counts()
        asset_id = str(test_support.arrived(model, setups)[0].mat_id)
        self.assertTrue(category.assign(model, pane.cop_category_model, {asset_id}, other))
        moved = counts()
        pane.prefs.hide_empty_categories = True
        pane.settings_applied()
        pane.sections["cop"].select_sidebar_key(other)
        hidden = (counts(), pane.sidebar.selected_category_name())
        self.assertEqual(1, model.remove_rows([model.find_asset_row_by_id(asset_id)]))
        self.assertEqual(((every + 1, 1, 0), (every + 1, 0, 1), ((every + 1, None, 1), other),
                          ((every, None, None), "")),
                         (saved, moved, hidden, (counts(), pane.sidebar.selected_category_name())),
                         "(after a save, a move, Hide Empty Categories, a delete): the delete's row hidden, All")

    def test_sl43_builders_saved_as_node_from_the_save_window_keep_their_notes_and_boxes(self):
        pane = test_support.fixture_qml_pane(self).pane
        with hou.undos.disabler():
            net = hou.node("/obj").createNode("matnet", "sl43")
            first, clicked = (nodes.build_material(
                net, name, nodes.make_karma_builder,
                lambda builder: builder.createNode("mtlxstandard_surface", "surface")).builder
                for name in ("sl43_a", "sl43_b"))
            note, box = net.createStickyNote(), net.createNetworkBox()
            box.addItem(first)
        self.addCleanup(test_support.drop_node, net)
        for item in (first, clicked, note, box):
            item.setSelected(True, clear_all_selected=item is first)
        opened, taken = [], []

        def choose_node(question, then) -> None:
            """The Save window as it opened, then Node chosen in it and OK."""
            opened.append(question.section)
            then(asks.SaveAnswer("cop", "", "", "", ""))
        with mock.patch.object(pane.ui, "open_save", choose_node), \
                mock.patch.object(pane.sections["cop"], "commit_save",
                                  lambda nodes, node, answer, items: taken.append((node, items))):
            pane.saving.save_from_node(clicked)
        self.assertEqual(["material"], opened, "the window did not open on Material")
        (node, items), = taken
        self.assertEqual((clicked.path(), [True] * 4),
                         (node.path(), [any(item == held for held in items)
                                        for item in (first, clicked, note, box)]),
                         "(the node the setup is named after, [builder, builder, note, box] in the save)")

    def test_sl44_the_pop_up_names_each_item_with_the_share_done_and_esc_stops_there(self):
        from amaze.actions import files as files_actions
        from amaze.core import matx_import
        from amaze.pane import online_import
        pane, names = test_support.fixture_pane(self, render_geometry=True), ("Ash", "Oak", "Elm")
        opened, shown, esc_from = [], [], [2.0]

        class PopUp:
            """`hou.InterruptableOperation`: its second bar is there only with a second name."""

            def __init__(self, name, long_name=None, open_interrupt_dialog=False) -> None:
                self.long_name = long_name
                opened.append((bool(name), bool(long_name), open_interrupt_dialog))

            def __enter__(self):
                return self

            def __exit__(self, *exc) -> bool:
                return False

            def updateProgress(self, fraction=-1.0) -> None:
                self.read_esc(fraction)

            def updateLongProgress(self, fraction=-1.0, text=None) -> None:
                if self.long_name:
                    shown.append((round(fraction, 2), text))
                self.read_esc(fraction)

            @staticmethod
            def read_esc(fraction) -> None:
                if fraction >= esc_from[0]:
                    raise hou.OperationInterrupted()

        def save() -> None:
            pane.saving.save_batch("Saving", [
                (name, types.SimpleNamespace(name=lambda name=name: name, path=lambda: "/mat"))
                for name in names], lambda key, node: types.SimpleNamespace(sequence=""), ValueError)

        def build_in_scene() -> None:    # the end of an online import into the scene, all of it fetched
            steps = online_import._SceneImport(pane, names, "Karma", hou.node("/mat"))
            for name in names:
                steps.take(types.SimpleNamespace(title=name), matx_import.NotFetched("not here"))
            steps.finished(None)

        def import_gallery() -> None:
            entries = [mock.Mock(**{"canCreateChildNode.return_value": False}) for _name in names]
            for entry, name in zip(entries, names):
                entry.name.return_value = name
            pane.saving._import_gallery("any.gal", [(entry, "subnet", "Gallery") for entry in entries])

        def render_geometry() -> None:
            model = mock.Mock(geo_waiting=None)
            model.geo_cache.return_value.cache_dir = test_support.scratch_dir("amaze_sl44_")
            files_actions.render_geo_misses(model, [(0, "/files/" + name) for name in names])

        every = [(0.0, "1/3  Ash"), (0.33, "2/3  Oak"), (0.67, "3/3  Elm")]
        ui = types.SimpleNamespace(displayMessage=lambda *a, **k: 0, setStatusMessage=lambda *a, **k: None)
        with mock.patch.object(hou, "InterruptableOperation", PopUp), \
                mock.patch.object(hou, "ui", ui, create=True), \
                mock.patch.object(files_actions.thumbs, "ThumbNailRenderer"), \
                mock.patch.object(files_actions, "_pictured", lambda *a: True):
            for work in (save, build_in_scene, import_gallery, render_geometry):
                for esc_from[0], expected in ((2.0, every), (0.3, every[:2])):
                    with self.subTest(work.__name__, esc_from=esc_from[0]):
                        opened.clear()
                        shown.clear()
                        work()
                        self.assertEqual(([(True, True, True)], expected), (opened, shown))
            esc_from[0] = 2.0
            with self.subTest("a share inside an item, and a count past the total"):
                from amaze.helpers import helpers
                shown.clear()
                with helpers.batch_operation("Working") as step:
                    step(1, 4, "Oak", 0.5)
                    step(1, 4, "Oak", -1.0)
                    step(4, 4)
                    step(0, 0)
                self.assertEqual([(0.38, "2/4  Oak"), (0.25, "2/4  Oak"), (1.0, "4/4  "), (0.0, "1/1  ")], shown)


if __name__ == "__main__":
    unittest.main()
