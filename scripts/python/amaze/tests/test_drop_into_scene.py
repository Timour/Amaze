"""Drop into the scene: one test per requirement in docs/requirements/drop-into-scene.md."""

import contextlib
import functools
import os
import shutil
import sys
import types
import unittest
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6 import QtCore, QtGui, QtQuick, QtWidgets  # noqa: E402

_app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])

from amaze import messages  # noqa: E402
from amaze.tests import test_support  # noqa: E402

try:    # without Houdini every test here skips
    import hou
    from pxr import UsdShade
    from amaze.core import debug, dragengine, lop_assign, scene_captures
    from amaze.helpers import helpers
    from amaze.pane import drag_session, drop_placement, file_imports, loading, menus
    from amaze.render import nodes
    from amaze.sections import code as code_section, file as file_section, material as material_section
    from amaze.sections import node as node_section
except ImportError:
    hou = None

CUBE = os.path.join(test_support.FILES_FIXTURE_DIR, "cube.bgeo")


def _host_insert(conn, chain, _every, remove_existing_connections=False):
    """What `insertItemsIntoWire` does for one chain, in its own group; the real one needs `hou.ui`."""
    with hou.undos.group("Insert items"):
        chain[0].setInput(0, conn.inputItem(), conn.inputItemOutputIndex())
        conn.outputItem().setInput(conn.inputIndex(), chain[-1])


class _Snippets(QtCore.QAbstractListModel):
    """The part of the code model a drop reads: one row per snippet, keyed by its id."""

    def __init__(self, assets):
        super().__init__()
        self.assets = assets

    def rowCount(self, parent=QtCore.QModelIndex()):
        return len(self.assets)

    def data(self, index, role=QtCore.Qt.ItemDataRole.DisplayRole):
        return self.assets[index.row()].name if role == QtCore.Qt.ItemDataRole.DisplayRole else None

    def tile_key(self, row: int) -> str:
        return self.assets[row].mat_id

    def find_asset_row_by_id(self, mat_id: str) -> int:
        return next((row for row, asset in enumerate(self.assets) if asset.mat_id == mat_id), -1)


HOUDINI_QT = types.SimpleNamespace(    # hou.qt, absent headless: what Houdini's drop script reads of it
    Icon=lambda *args, **kwargs: None,
    mimeType=types.SimpleNamespace(nodePath="application/sidefx-houdini-node.path",
                                   asset="application/sidefx-houdini-asset",
                                   usdPrimitivePath="application/sidefx-houdini-usd-primitive-path",
                                   galleryEntry="application/sidefx-houdini-gallery.entry.name"))


def _nodegraph(insert=None, room=None):
    """`nodegraphutils`, which needs `hou.ui`: `insert` for a wire splice, `room` for the overlap move."""
    module = types.ModuleType("nodegraphutils")
    module.insertItemsIntoWire, module.moveNodesToAvoidOverlap = insert, room or (lambda *args, **kwargs: None)
    return module


def _make_room(editor, nodes, update_graph=True):
    """Houdini's overlap move with no room: the nodes below move, by the editor's Make Room."""
    if editor.make_room:
        for below in {below for node in nodes for below in node.outputs()}:
            below.move(hou.Vector2(0, -1))


@functools.cache
def _houdini_drop_script():
    """Houdini's own `lop_dragdrop.py`, loaded once with the `hou.qt` its imports read."""
    with mock.patch.object(hou, "qt", HOUDINI_QT, create=True):
        return dragengine._load_stock_lop.__wrapped__()    # not the engine's cached load, made with none


class _Viewer:
    """A scene viewer showing `network`, the cursor at one point of it, over `under` there or nothing."""

    LOCAL, HEIGHT = QtCore.QPoint(40, 100), 300    # the cursor in the viewer's window, top-left origin
    POINT = (40, 200)    # the same point from the bottom left, as Houdini's picks take it

    def __init__(self, network, under=None, chosen=(), usd_view=None):
        self.network, self.under, self.lit, self.chosen = network, under, [], list(chosen)
        shows_lops = network.childTypeCategory() == hou.lopNodeTypeCategory()
        self.usd_view = shows_lops if usd_view is None else usd_view    # False on a LOP network: DD-30's viewer
        window = types.SimpleNamespace(mapFromGlobal=lambda _cursor: self.LOCAL, height=lambda: self.HEIGHT)
        self.qtWindow = lambda: window
        self.viewport = types.SimpleNamespace(geometry=lambda: (0, 0, 400, self.HEIGHT),
                                              queryNodeAtPixel=self.node_at)

    def pwd(self):
        return self.network

    def viewports(self):
        return (self.viewport,)

    def curViewport(self):
        return self.viewport

    def locateSceneGraphPrim(self, x, y):
        hit = (x, y) == self.POINT and isinstance(self.under, str)
        return (1.0, self.under + "[3]") if hit else (-1.0, "")    # Houdini's own: a point instance's ids

    def node_at(self, x, y):
        return self.under if (x, y) == self.POINT and isinstance(self.under, hou.Node) else None

    def setSceneGraphHighlight(self, prims):
        self.lit.append(list(prims))

    def isViewingSceneGraph(self):
        return self.usd_view

    def currentSceneGraphSelection(self):
        if not self.usd_view:    # Houdini's own refusal ▸r/viewer-selection
            raise TypeError("Specified view is not a scene graph view.")
        return list(self.chosen)    # the prims selected in the viewer


class _MenuHost:
    """The drop menu's host: it picks `label` (None dismisses) at once, as a modal one, or on `pick()`."""

    def __init__(self, label, at_once=True):
        self.label, self.at_once, self.offered, self.pick = label, at_once, [], None

    def ask_drop_choice(self, labels, then, at):
        self.offered, self.at = list(labels), at
        self.pick = lambda: then(labels.index(self.label) if self.label in labels else None)
        if self.at_once:
            self.pick()


class _Marks:
    """The name tag and the miss mark a drag shows, with no widgets: the miss mark is counted."""

    def __init__(self):
        self.misses = 0
        self.tag = None    # whether the tag was last shown or hidden; None: never said

    def show_tag(self, name):
        pass

    def move_tag(self):
        pass

    def tag_shown(self, shown):
        self.tag = shown

    def pointer_adds(self, shown, before):
        pass

    def pointer_back(self):
        pass

    def hide_tag(self):
        pass

    def show_miss(self):
        self.misses += 1

    @staticmethod
    def tag_picture(name):
        return QtGui.QPixmap()

    @staticmethod
    def arrow_picture():
        from amaze.helpers import ui_helpers
        return ui_helpers.DragMarks.arrow_picture()    # the real one: Houdini's own file, read


class _Editor:
    """A network editor whose drop radius holds `found()`: (item, connector name, index) each."""

    def __init__(self, found, make_room=False) -> None:
        self.found, self.make_room = found, make_room    # its Tools ▸ Make Room for New Nodes

    @staticmethod
    def posToScreen(position):
        return position

    @staticmethod
    def lengthToScreen(length):
        return length

    def networkItemsInBox(self, low, high, for_drop=False):
        return self.found()

    @staticmethod
    def itemRect(item, adjusted=True):
        return types.SimpleNamespace(contains=lambda position: False)


@unittest.skipUnless(hou, "Houdini is not loaded")
class _Drops(unittest.TestCase):
    """The pane's drop placement over a stub pane, what is refused recorded, a geo and a LOP network."""

    def setUp(self):
        self.refused, self.imported = [], []
        patcher = mock.patch.object(debug, "refuse", lambda reason, **k: self.refused.append(str(reason)))
        patcher.start()
        self.addCleanup(patcher.stop)
        self.pane = types.SimpleNamespace(prefs=types.SimpleNamespace(path_style="home"))
        self.ids = ["dd_mat", "dd_other"]    # the selection a material drag carries, the pressed one first
        self.pane.loading = types.SimpleNamespace(import_material_into_container=self.material_into,
                                                  material_reference=lambda asset_id: None,
                                                  material=lambda asset_id: None,
                                                  selected_material_ids=lambda index: list(self.ids))
        self.pane.material_model = _Snippets([types.SimpleNamespace(mat_id=aid, name=aid, import_as="copy")
                                              for aid in self.ids])
        self.pane.material_sorted_model = QtCore.QIdentityProxyModel()
        self.pane.material_sorted_model.setSourceModel(self.pane.material_model)
        self.pane.category_model = object()
        self.pane.material_selection_model = QtCore.QItemSelectionModel(self.pane.material_sorted_model)
        self.placement = drop_placement.DropPlacement(self.pane)
        self.pane.drop_placement = self.placement
        self.pane.code_model = _Snippets([types.SimpleNamespace(
            mat_id="s1", name="tint", renderer="VEX", code="@Cd = {1, 0, 0};")])
        self.pane.code_sorted_model = QtCore.QIdentityProxyModel()
        self.pane.code_sorted_model.setSourceModel(self.pane.code_model)
        self.pane.code_category_model = self.pane.code_selection_model = object()
        self.pane.sections = {"code": code_section.CodeSection(self.pane),
                              "material": material_section.MaterialSection(self.pane)}
        self.geo = hou.node("/obj").createNode("geo", "dd_geo")
        self.lopnet = hou.node("/stage").createNode("lopnet", "dd_lop")
        self.sphere = self.lopnet.createNode("sphere")
        self.sphere.parm("primpath").set("/world/ball")
        self.sphere.setDisplayFlag(True)
        for node in (self.geo, self.lopnet):
            self.addCleanup(test_support.drop_node, node)
        self.addCleanup(hou.undos.clear)

    def material_into(self, asset_id, library):
        """The material import a drop asks for: a material in `library`, or None for `fails`."""
        self.imported.append(asset_id)
        if asset_id == "fails":
            return None
        made = library.createNode("subnet", asset_id)
        made.setGenericFlag(hou.nodeFlag.Material, True)
        return made

    def release(self, node=None, network=None, spot=None, wire=None, tile=("code", "s1")):
        """`tile`, the snippet, released over `node`, or network space of `network` at `spot`, or a `wire`."""
        under = (wire, "", 0) if wire is not None else (None, "", -1)
        with mock.patch.object(self.placement, "node_under_cursor", return_value=node), \
                mock.patch.object(self.placement, "network_under_release", return_value=network), \
                mock.patch.object(self.placement, "release_position_in", return_value=spot), \
                mock.patch.object(dragengine, "wire_under_cursor", return_value=under), \
                mock.patch.object(dragengine, "connector_under_cursor", return_value=(None, "", -1)), \
                mock.patch.dict(sys.modules, {"nodegraphutils": _nodegraph(_host_insert)}):
            return self.placement.release(*tile, object(), hou.paneTabType.NetworkEditor)

    @contextlib.contextmanager
    def houdini_drop(self):
        """Houdini's own viewport drop script, run with what it needs of a UI headless."""
        script = _houdini_drop_script()    # first: the modules it loads must outlive the patch below
        with mock.patch.object(hou, "qt", HOUDINI_QT, create=True), \
                mock.patch.dict(sys.modules, {"nodegraphutils": _nodegraph()}), \
                mock.patch.object(dragengine, "stock_lop", return_value=script):
            yield

    def drag(self, viewer, host=None) -> int:
        """The material row dragged over `viewer` and released there: the miss marks shown."""
        self.pane.ui = host
        marks, kind = _Marks(), hou.paneTabType.SceneViewer
        session = drag_session.DragSession(QtWidgets.QWidget(), marks)
        self.addCleanup(session.cancel)
        with self.houdini_drop(), \
                mock.patch.object(dragengine, "pane_under_cursor_tracked", return_value=(viewer, kind, True)), \
                mock.patch.object(self.placement, "pane_and_kind_under_cursor", return_value=(viewer, kind)):
            session.begin(self.pane, "material", self.pane.material_sorted_model.index(0, 0), "dd_mat")
            session.move()
            session.release()
        return marks.misses

    @staticmethod
    def names(network) -> list:
        return sorted(child.name() for child in network.children())


class ADropIsWholeOrNothingTest(_Drops):

    def test_dd01_one_undo_takes_back_a_whole_drop(self):
        upstream, downstream = self.geo.createNode("box"), self.geo.createNode("null")
        downstream.setInput(0, upstream)
        wrangle, mat, spot = self.geo.createNode("attribwrangle"), hou.node("/mat"), hou.Vector2(3, -1)
        files = QtGui.QStandardItemModel()
        files.appendRow(QtGui.QStandardItem("cube.bgeo"))
        files.setData(files.index(0, 0), CUBE, file_section.file_library.FileFiles.PathRole)
        files.setData(files.index(0, 0), "geometry", file_section.file_library.FileFiles.KindRole)
        self.pane.file_files_model = file_section.file_library.FileFiles
        self.pane.cop_model, self.pane.cop_sorted_model = self.pane.material_model, self.pane.material_sorted_model
        self.pane.cop_category_model = object()
        self.pane.sections.update(file=file_section.FileSection(self.pane), cop=node_section.CopSection(self.pane))
        loads = loading.Loading(self.pane)
        loads._import_material_builder = lambda aid, target: mat.createNode("subnet", aid)
        loads.selected_material_ids = lambda index: list(self.ids)
        self.addCleanup(lambda: [test_support.drop_node(mat.node(aid)) for aid in self.ids if mat.node(aid)])

        def a_geometry_file():
            with mock.patch.object(self.placement, "tile_index", return_value=files.index(0, 0)):
                return self.release(network=self.geo, spot=spot, tile=("file", "cube"))

        def a_node_asset():    # the import stands in: two nodes, as a saved setup makes
            setup = lambda model, index, context_node: (True, "", [context_node.createNode("null") for _ in "ab"])
            with mock.patch.object(self.placement, "context_under_cursor", return_value=self.geo), \
                    mock.patch.object(node_section.node_actions, "import_asset_to_scene", setup):
                return self.release(network=self.geo, spot=spot, tile=("cop", "dd_mat"))

        def a_material_on_an_object():
            with mock.patch.object(self.pane, "loading", loads):
                return self.drag(_Viewer(hou.node("/obj"), self.geo)) == 0
        on_wire = lambda: self.release(network=self.geo, spot=spot, wire=downstream.inputConnections()[0])
        on_prim = lambda: self.drag(_Viewer(self.lopnet, "/world/ball"), _MenuHost("Set as Material on ball")) == 0
        kinds = lambda network: sorted(child.type().name() for child in network.children())
        drops = {    # per drop: (what it changes, the drop, whether it did all of its parts)
            "a snippet on a wire": ((self.geo,), on_wire, lambda: downstream.inputs()[0] != upstream),
            "a snippet on a node": ((self.geo,), lambda: self.release(node=wrangle, network=self.geo),
                                    lambda: wrangle.parm("snippet").eval() == "@Cd = {1, 0, 0};"),
            "a geometry file": ((self.geo,), a_geometry_file, lambda: "file" in kinds(self.geo)),
            "a node asset": ((self.geo,), a_node_asset, lambda: kinds(self.geo).count("null") == 3),
            "a material on a prim": ((self.lopnet,), on_prim, lambda: kinds(self.lopnet) == [
                "assignmaterial", "materiallibrary", "sphere"]),
            "a material on an object": ((mat, self.geo), a_material_on_an_object, lambda: (
                self.geo.parm("shop_materialpath").eval(), mat.node("dd_other") is None) == ("/mat/dd_mat", False)),
        }
        for name, (roots, drop, whole) in drops.items():
            with self.subTest(name):
                before = _digest(*roots)
                hou.undos.clear()
                self.assertTrue(drop() and whole(), "premise: the drop did not do all of its parts")
                hou.undos.performUndo()
                self.assertEqual(before, _digest(*roots), "one undo left part of the drop")

    def test_dd02_a_drop_that_fails_at_any_step_leaves_no_node_and_says_why(self):
        folder = test_support.scratch_dir("amaze_dd02_")
        self.addCleanup(shutil.rmtree, folder, True)
        hda = os.path.join(folder, "dd02.hda")
        self.addCleanup(hou.hda.uninstallFile, hda)
        locked = self.geo.createNode("subnet").createDigitalAsset(
            name="amaze_dd02_locked", hda_file_name=hda, description="dd02")
        self.addCleanup(test_support.drop_node, locked)
        locked.matchCurrentDefinition()    # its contents locked, as a saved asset's are
        inside, before_geo = self.names(locked), self.names(self.geo)
        wrangle = (locked, "attribwrangle", helpers.find_code_parm, "@Cd = 1;", "Amaze Create Code Node")
        self.assertFalse(self.placement.create_holder_node(*wrangle[:2], "dd02", None, *wrangle[2:]))
        self.assertIsNone(file_imports.FileImports(self.pane).into_network(CUBE, locked))
        self.assertEqual((inside, 2), (self.names(locked), len(self.refused)))
        real = hou.Parm.set

        def refused(parm, *args, **kwargs):
            if parm.name() == "snippet":
                raise hou.PermissionError("the parameter is locked")
            return real(parm, *args, **kwargs)
        with mock.patch.object(hou.Parm, "set", refused):
            self.assertFalse(self.placement.create_holder_node(
                self.geo, "attribwrangle", "dd02", None, *wrangle[2:]))
        self.assertIn("the parameter is locked", self.refused[-1])
        before, self.ids = self.names(self.lopnet), ["fails", "dd02_other"]
        self.drag(_Viewer(self.lopnet, "/world/ball"), _MenuHost("Set as Material on ball"))    # fails on the pick
        self.assertEqual((before, ["fails"]), (self.names(self.lopnet), self.imported))    # the real import says why
        self.assertEqual(before_geo, self.names(self.geo), "a node the failed drops made was left")
        with self.subTest("a Set as Material that fails takes back its material and library"):
            self.ids = ["dd02_mat"]
            with mock.patch.object(_houdini_drop_script(), "assignMat",
                                   side_effect=hou.OperationFailed("not assigned")):
                self.drag(_Viewer(self.lopnet, "/world/ball"), _MenuHost("Set as Material on ball"))
            self.assertEqual(before, self.names(self.lopnet), "the failed assign left its nodes")
            self.assertIn("not assigned", self.refused[-1])
        usd, failing = "/library/materials/dd02_ref__1/1.usd", mock.patch.object(
            _houdini_drop_script(), "assignMat", side_effect=hou.OperationFailed("not assigned"))
        self.pane.loading.material_reference = lambda asset_id: (
            (usd, types.SimpleNamespace(name=asset_id, mat_id=asset_id)) if asset_id == "dd02_ref" else None)
        for ids in (["dd02_mat", "dd02_ref"], ["dd02_ref", "dd02_mat"]):
            with self.subTest("a failed Set as Material brings in none of the other tiles", ids=ids), failing:
                self.ids, self.imported = ids, []
                self.drag(_Viewer(self.lopnet, "/world/ball"), _MenuHost("Set as Material on ball"))
                self.assertEqual((before, [aid for aid in ids[:1] if aid == "dd02_mat"]),    # the copy pressed
                                 (self.names(self.lopnet), self.imported), "a tile dragged with it came in")
        with self.subTest("a failed Set as Material empties a library that was there"), failing:
            library = self.sphere.createOutputNode("materiallibrary")
            library.setDisplayFlag(True)
            self.ids = ["dd02_mat", "dd02_two"]
            self.drag(_Viewer(self.lopnet, "/world/ball"), _MenuHost("Set as Material on ball"))
            self.assertEqual([], self.names(library), "a material of the failed drop stayed in the library")
        with self.subTest("an object whose Material parameter is locked keeps no imported material"):
            loads = self.pane.loading = loading.Loading(self.pane)
            loads._import_material_builder = lambda aid, target: hou.node("/mat").createNode("subnet", aid)
            loads.selected_material_ids = lambda index: ["dd02_a", "dd02_b"]
            self.addCleanup(lambda: [test_support.drop_node(made) for made in hou.node("/mat").children()
                                     if made.name().startswith("dd02_")])
            self.geo.parm("shop_materialpath").lock(True)
            in_mat, said = self.names(hou.node("/mat")), len(self.refused)
            self.assertEqual(1, self.drag(_Viewer(hou.node("/obj"), self.geo)), "no miss mark")
            self.assertEqual(in_mat, self.names(hou.node("/mat")), "the refused drop left its materials")
            self.assertEqual(said + 1, len(self.refused), "the refusal was not said once")
            self.placement.swap_material(None, ["dd02_a"], self.geo, "")
            self.assertEqual(in_mat, self.names(hou.node("/mat")), "the refused swap left its material")


class _Library:
    """A LOP network: two spheres, a library of mat_a and mat_b, the shown branch binding mat_b."""

    def __init__(self, test):
        self.lopnet = hou.node("/stage").createNode("lopnet")
        test.addCleanup(test_support.drop_node, self.lopnet)
        a = self.lopnet.createNode("sphere", "sphere_a")
        b = self.lopnet.createNode("sphere", "sphere_b")
        b.setFirstInput(a)
        self.library = self.lopnet.createNode("materiallibrary")
        self.library.setFirstInput(b)
        for index, name in enumerate(("mat_a", "mat_b"), 1):
            self.library.createNode("subnet", name).setGenericFlag(hou.nodeFlag.Material, True)
            self.library.parm("materials").set(index)
            self.library.parm("matnode%d" % index).set(name)
        self.shown = self.assign(self.library, "/sphere_a", "/materials/mat_b")
        self.shown.setDisplayFlag(True)

    def assign(self, after, prims, material):
        node = after.parent().createNode("assignmaterial")
        node.setFirstInput(after)
        node.parm("nummaterials").set(1)
        node.parm("primpattern1").set(prims)
        node.parm("matspecpath1").set(material)
        return node

    def removed(self) -> bool:
        return lop_assign.remove_unreferenced_material(self.lopnet, self.library, "/materials/mat_a")


class ASwapKeepsAUsedMaterialTest(_Drops):

    def test_dd03_a_swap_never_deletes_a_material_the_scene_still_uses(self):
        def another_branch(scene):
            branch = scene.lopnet.createNode("subnet", "other_branch")
            branch.setFirstInput(scene.library)
            inside = scene.assign(branch.indirectInputs()[0], "/sphere_b", "/materials/mat_a")
            branch.node("output0").setFirstInput(inside)

        def an_object(scene):
            self.geo.parm("shop_materialpath").set(scene.library.node("mat_a").path())

        def a_layer(scene):
            folder = test_support.scratch_dir("amaze_dd03_")
            self.addCleanup(shutil.rmtree, folder, True)
            path = test_support.put(folder, "layer.usda", '#usda 1.0\nover "sphere_b"\n{\n'
                                    '    rel material:binding = </materials/mat_a>\n}\n')
            layer = scene.lopnet.createNode("sublayer")
            layer.setFirstInput(scene.shown)
            layer.parm("filepath1").set(path)
        for use in (another_branch, an_object, a_layer):
            with self.subTest(use.__name__):
                self.geo.parm("shop_materialpath").set("")
                scene = _Library(self)
                use(scene)
                self.assertFalse(scene.removed(), "a material in use was removed")
                self.assertEqual(["mat_a", "mat_b"], self.names(scene.library))
        self.geo.parm("shop_materialpath").set("")
        self.assertTrue(_Library(self).removed(), "a material nothing uses was kept")
        with self.subTest("a /mat material a Material Library LOP loads"):
            old = nodes.make_karma_builder(hou.node("/mat"), "dd03_old")
            self.addCleanup(test_support.drop_node, old)
            reads = _Library(self).lopnet.createNode("materiallibrary", "reads_mat")
            reads.parm("materials").set(1)
            reads.parm("matnode1").set(old.path())    # its Material VOP names the /mat material
            reads.cook(force=True)
            self.assertTrue(lop_assign.used_by_a_node(old), "a material Solaris loads counted as unused")
        with self.subTest("a material inside the object that names it"):
            inner = self.geo.createNode("matnet", "dd03_net").createNode("subnet", "dd03_mat")
            self.geo.parm("shop_materialpath").set("dd03_net/dd03_mat")
            self.assertTrue(lop_assign.used_by_a_node(inner), "a material its own object names counted as unused")


def _digest(*roots) -> list:
    """Every node under `roots` and each root: its path, inputs and the raw value of each parm."""
    return [(node.path(), [str(wire) for wire in node.inputs()],
             [(parm.name(), str(parm.rawValue())) for parm in node.parms()])
            for root in roots for node in [root] + list(root.allSubChildren())]


class SwapMaterialTest(_Drops):
    """Swap Material in the tile menu, the one tile's library import making its material in place."""

    def setUp(self):
        super().setUp()
        loads = self.pane.loading = loading.Loading(self.pane)
        loads._import_material_builder = lambda aid, target, context_node=None: self.material_into(
            aid, context_node or hou.node("/mat"))
        kept = set(self.names(hou.node("/mat")))    # by name: an undo brings a node back as a new one
        self.addCleanup(lambda: [test_support.drop_node(node) for node in hou.node("/mat").children()
                                 if node.name() not in kept])
        self.addCleanup(hou.clearAllSelected)

    def swap(self, viewer, tiles=1, pick=True) -> bool:
        """Swap Material on the menu of `tiles` tiles, `viewer` the scene viewer: whether it is offered."""
        section, grid = self.pane.sections["material"], self.pane.material_sorted_model
        chosen = [grid.index(row, 0) for row in range(tiles)]
        entry, = [entry for entry in section.GRID_MENU if entry.handler == "menu_swap_material"]
        with self.houdini_drop(), mock.patch.object(scene_captures, "scene_viewer", return_value=viewer):
            menu = menus.Menu(section, (entry,), chosen, chosen[0])
            if pick and menu.rows[0]["enabled"]:    # a greyed row cannot be picked
                menu.run(menu.rows[0]["key"])
        return menu.rows[0]["enabled"]

    def bound(self):
        """(network, library): /world bound to old_a, /world/ball/cap to old_b, /world/other to old_c."""
        lopnet = hou.node("/stage").createNode("lopnet")
        self.addCleanup(test_support.drop_node, lopnet)
        last = None
        for path in ("/world/ball/body", "/world/ball/cap", "/world/other"):
            sphere = lopnet.createNode("sphere")
            sphere.parm("primpath").set(path)
            sphere.setFirstInput(last)
            last = sphere
        library = lopnet.createNode("materiallibrary")
        library.setFirstInput(last)
        assign = lopnet.createNode("assignmaterial")
        assign.setFirstInput(library)
        bindings = (("/world", "old_a"), ("/world/ball/cap", "old_b"), ("/world/other", "old_c"))
        assign.parm("nummaterials").set(len(bindings))
        for at, (prims, name) in enumerate(bindings, 1):
            nodes.make_karma_builder(library, name)    # lists itself as a dependent ▸r/material-self-dependent
            assign.parm("primpattern%d" % at).set(prims)
            assign.parm("matspecpath%d" % at).set("/materials/" + name)
        assign.setDisplayFlag(True)
        return lopnet, library

    def test_dd04_one_undo_takes_back_a_whole_swap_material(self):
        def an_object():    # the import into /mat, the Material parameter, the old material removed
            nodes.make_karma_builder(hou.node("/mat"), "dd04_old")
            self.geo.parm("shop_materialpath").set("/mat/dd04_old")
            self.geo.setSelected(True, clear_all_selected=True)
            return _Viewer(hou.node("/obj")), (hou.node("/mat"), self.geo), lambda: (
                self.geo.parm("shop_materialpath").eval(), hou.node("/mat/dd04_old")) == ("/mat/dd_mat", None)

        def a_prim_bound_from_a_library():    # the import into it, the binding, its old material removed
            scene = _Library(self)
            return _Viewer(scene.lopnet, chosen=["/sphere_a"]), (scene.lopnet,), lambda: (
                self.names(scene.library) == ["dd_mat", "mat_a"])

        def a_prim_bound_from_a_layer():    # a material library made for the import, the binding
            folder = test_support.scratch_dir("amaze_dd04_")
            self.addCleanup(shutil.rmtree, folder, True)
            layer = self.lopnet.createNode("sublayer")
            layer.setFirstInput(self.sphere)
            layer.parm("filepath1").set(test_support.put(folder, "look.usda", '#usda 1.0\n'
                                        'def Scope "looks"\n{\n    def Material "felt"\n    {\n    }\n}\n'
                                        'over "world"\n{\n    over "ball"\n    {\n'
                                        '        rel material:binding = </looks/felt>\n    }\n}\n'))
            layer.setDisplayFlag(True)
            return _Viewer(self.lopnet, chosen=["/world/ball"]), (self.lopnet,), lambda: sorted(
                node.type().name() for node in self.lopnet.children()) == [
                "assignmaterial", "materiallibrary", "sphere", "sublayer"]
        for scene in (an_object, a_prim_bound_from_a_library, a_prim_bound_from_a_layer):
            with self.subTest(scene.__name__):
                viewer, roots, swapped = scene()
                before = _digest(*roots)
                hou.undos.clear()
                self.swap(viewer)
                self.assertTrue(swapped(), "premise: the swap did not do all of its parts")
                hou.undos.performUndo()
                self.assertEqual(before, _digest(*roots), "one undo left part of the swap")

    def test_dd29_swap_material_replaces_the_material_of_the_one_object_or_prim_selected(self):
        camera = hou.node("/obj").createNode("cam", "dd29_cam")
        self.addCleanup(test_support.drop_node, camera)
        objects, prims = _Viewer(hou.node("/obj")), functools.partial(_Viewer, self.lopnet)
        offered = []
        for tiles, viewer, selected in ((1, objects, [self.geo]), (2, objects, [self.geo]), (1, objects, []),
                                        (1, objects, [self.geo, camera]), (1, None, [self.geo]),
                                        (1, prims(chosen=["/world/ball"]), []), (1, prims(), []),
                                        (1, prims(chosen=["/world/ball", "/world"]), []),
                                        (1, prims(chosen=["/world/ball"], usd_view=False), [])):    # no USD stage shown
            hou.clearAllSelected()
            for node in selected:
                node.setSelected(True)
            offered.append(self.swap(viewer, tiles, pick=False))
        self.assertEqual([True, False, False, False, False, True, False, False, False], offered)
        nodes.make_karma_builder(hou.node("/mat"), "dd29_old")    # lists itself as a dependent
        self.geo.parm("shop_materialpath").set("/mat/dd29_old")
        self.geo.setSelected(True, clear_all_selected=True)
        self.swap(objects)
        self.assertEqual(("/mat/dd_mat", None), (self.geo.parm("shop_materialpath").eval(),
                                                 hou.node("/mat/dd29_old")))
        lopnet, library = self.bound()
        self.swap(_Viewer(lopnet, chosen=["/world/ball"]))    # bound through /world, cap bound below it
        stage, api = lopnet.displayNode().stage(), UsdShade.MaterialBindingAPI
        self.assertEqual(["/materials/dd_mat", "/materials/dd_mat", "/materials/old_c"], [
            str(api(stage.GetPrimAtPath(path)).ComputeBoundMaterial()[0].GetPath())
            for path in ("/world/ball/body", "/world/ball/cap", "/world/other")])
        self.assertEqual(["dd_mat", "old_c"], self.names(library), "an old material nothing uses was kept")
        before, imported = self.names(self.lopnet), len(self.imported)
        self.swap(prims(chosen=["/world/ball"]))    # a prim with no material
        self.assertEqual((before, imported, [messages.NOTHING_TO_SWAP % "/world/ball"]),
                         (self.names(self.lopnet), len(self.imported), self.refused[-1:]))
        folder = test_support.scratch_dir("amaze_dd29_")
        self.addCleanup(shutil.rmtree, folder, True)
        looks = test_support.put(folder, "set.usda", '#usda 1.0\ndef Material "felt"\n{\n}\n'
                                 'def Material "wool"\n{\n}\ndef Xform "set" (\n'
                                 '    prepend apiSchemas = ["MaterialBindingAPI", "CollectionAPI:metal"]\n)\n{\n'
                                 '    rel collection:metal:includes = [</set/ball>, </set/cap>]\n'
                                 '    rel material:binding:collection:metal = [</set.collection:metal>, </felt>]\n'
                                 '    def Sphere "ball"\n    {\n    }\n    def Sphere "cap"\n    {\n    }\n}\n'
                                 'def Sphere "rim"\n{\n    rel material:binding:full = </wool>\n}\n')

        def full_render_after_swapping(prim) -> list:    # /set binds ball and cap by a collection
            layered = hou.node("/stage").createNode("lopnet")
            self.addCleanup(test_support.drop_node, layered)
            layer = layered.createNode("sublayer")
            layer.parm("filepath1").set(looks)
            layer.setDisplayFlag(True)
            self.swap(_Viewer(layered, chosen=[prim]))
            stage = layered.displayNode().stage()
            return [str(api(stage.GetPrimAtPath(path)).ComputeBoundMaterial("full")[0].GetPath())
                    for path in ("/set/ball", "/set/cap", "/rim")]
        self.assertEqual((["/materials/dd_mat", "/materials/dd_mat", "/wool"], ["/felt", "/felt", "/materials/dd_mat"]), (
            full_render_after_swapping("/set/ball"), full_render_after_swapping("/rim")))
        viewer, before = prims("/world/ball", chosen=["/world/ball"], usd_view=False), self.names(self.lopnet)
        self.assertEqual((1, [], before), (self.drag(viewer, _MenuHost("Set as Material on ball")),
                                           [lit for lit in viewer.lit if lit], self.names(self.lopnet)),
                         "a viewer on a LOP network that shows no USD stage took a drag")
        with self.subTest("Houdini refuses the new binding"):
            def registered(asset_id, library):    # entered in the library, as the real import enters it
                made = _Drops.material_into(self, asset_id, library)
                nodes.register_in_materiallibrary(library, made)
                return made
            scene = _Library(self)
            scene.shown.parm("primpattern1").lock(True)
            del self.refused[:]
            with mock.patch.object(self, "material_into", registered):
                self.swap(_Viewer(scene.lopnet, chosen=["/sphere_a"]))
            stage = scene.lopnet.displayNode().stage()
            self.assertEqual((["mat_a", "mat_b"], 2, "/materials/mat_b"), (
                self.names(scene.library), scene.library.parm("materials").eval(),
                str(api(stage.GetPrimAtPath("/sphere_a")).ComputeBoundMaterial()[0].GetPath())),
                "the material imported for a refused swap was left")
            self.assertEqual(1, len(self.refused), "a refused swap said nothing")
            self.assertTrue(self.refused[0].startswith(messages.SWAP_NOT_BOUND.split("%")[0]), self.refused)

    def test_dd32_swap_material_with_a_reference_material_wires_its_reference_lop_above_the_node_shown(self):
        folder = test_support.scratch_dir("amaze_dd32_")
        self.addCleanup(shutil.rmtree, folder, True)
        files = {name: test_support.put(folder, name + ".usda", '#usda 1.0\n(\n    defaultPrim = "%s"\n)\n'
                                        'def Material "%s"\n{\n}\n' % (name, name)) for name in self.ids}
        lopnet, library = self.bound()
        shown, assets, api = lopnet.displayNode(), self.pane.material_model.assets, UsdShade.MaterialBindingAPI

        def swapped() -> tuple:    # the pressed tile set to Reference, swapped in on /world/ball
            assets[0].import_as = "reference"
            with mock.patch.object(loading.material_actions, "reference_file", lambda prefs, mat: files[mat.name]):
                self.swap(_Viewer(lopnet, chosen=["/world/ball"]))
            stage = lopnet.displayNode().stage()
            made = [child for child in lopnet.children() if child.type().name() == "reference::2.0"]
            return ([str(api(stage.GetPrimAtPath(path)).ComputeBoundMaterial()[0].GetPath())
                     for path in ("/world/ball/body", "/world/ball/cap", "/world/other")],
                    [(node.userData("assetlib_id"), node.inputs(), node.outputs()) for node in made],
                    self.names(library), lopnet.displayNode(), self.imported)
        self.assertEqual((["/materials/dd_mat", "/materials/dd_mat", "/materials/old_c"],
                          [("dd_mat", (library,), (shown,))], ["old_c"], shown, []), swapped())
        assets.reverse()    # dd_other is the pressed tile: the old material is now a Reference LOP
        self.assertEqual((["/materials/dd_other", "/materials/dd_other", "/materials/old_c"],
                          [("dd_other", (library,), (shown,))], ["old_c"], shown, []), swapped(),
                         "the Reference LOP of an old material nothing uses was left in the network")
        hou.undos.performUndo()
        self.assertEqual(["dd_mat"], [node.userData("assetlib_id") for node in lopnet.children()
                                      if node.type().name() == "reference::2.0"], "one undo did not take the swap back")


class WhereADropGoesTest(_Drops):

    def outlined(self, network, section="code", row=None, marks=None) -> bool:
        """A tile, the snippet by default, dragged over space of `network`: whether it was outlined."""
        drawn, kind = [], hou.paneTabType.NetworkEditor
        editor = types.SimpleNamespace(pwd=lambda: network, cursorPosition=lambda: hou.Vector2(0, 0))
        session = drag_session.DragSession(QtWidgets.QWidget(), marks or _Marks())
        with mock.patch.object(dragengine, "pane_under_cursor_tracked", return_value=(editor, kind, True)), \
                mock.patch.object(self.placement, "node_under_cursor", return_value=None), \
                mock.patch.object(dragengine, "wire_under_cursor", return_value=(None, "", -1)), \
                mock.patch.object(dragengine, "wire_highlight", lambda *args: None), \
                mock.patch.object(dragengine, "ghost_show", lambda *args, **kwargs: drawn.append(args)):
            session.begin(self.pane, section, row or self.pane.code_sorted_model.index(0, 0), "tint")
            session.move()
            session.cancel()
        return bool(drawn)

    def file_tile(self, path: str, kind: str):
        """A File section over the stub pane, and the row of its one tile: the file at `path`, of `kind`."""
        roles = file_section.file_library.FileFiles
        self.files = QtGui.QStandardItemModel()    # kept: the row is an index into it
        item = QtGui.QStandardItem(os.path.basename(path))
        item.setData(path, roles.PathRole)
        item.setData(kind, roles.KindRole)
        self.files.appendRow(item)
        self.pane.file_files_model = roles
        self.pane.sections["file"] = file_section.FileSection(self.pane)
        return self.files.index(0, 0)

    def test_dd35_a_file_that_only_drops_on_a_node_is_not_outlined_over_network_space(self):
        seen = {}
        for kind in ("hip", "other", ""):
            marks = _Marks()
            tile = self.file_tile(os.path.join(test_support.FILES_FIXTURE_DIR, "empty.hip"), kind)
            seen[kind] = (self.outlined(self.geo, "file", tile, marks), marks.tag)
        self.assertEqual(dict.fromkeys(seen, (False, True)), seen,
                         "per kind of file: (outlined over network space, its name tag still shown)")
        marks = _Marks()
        self.assertEqual((True, False), (self.outlined(self.geo, marks=marks), marks.tag),
                         "(outlined, its name tag shown) for a snippet, which makes a node there")

    def across_parameters(self, over_network: bool, placed: bool = True, draws: bool = True,
                          option: bool = False) -> dict:
        """A File tile's drag over a Parameters pane, released on a field or over a network editor."""
        import nodegraphdrop
        parms, editor = hou.paneTabType.Parm, hou.paneTabType.NetworkEditor
        network = types.SimpleNamespace(pwd=lambda: self.geo, cursorPosition=lambda: hou.Vector2(0, 0))
        self.file_tile(CUBE, "geometry")
        proxy, marks, released, seen = QtCore.QIdentityProxyModel(), _Marks(), [], {}
        proxy.setSourceModel(self.files)
        self.pane.sections["file"].tile_models = lambda: (types.SimpleNamespace(tile_key=lambda row: CUBE), proxy)
        session = drag_session.DragSession(QtWidgets.QWidget(), marks)
        self.addCleanup(session.cancel)

        class QtDrag:
            """Qt's drag with Houdini's side of it: over a network editor Houdini asks its registry."""

            def __init__(self, source):
                pass

            def setMimeData(self, data):
                self.data = data

            def setPixmap(self, picture):
                pass

            def setDragCursor(self, picture, action):
                """Qt puts the pointer's active point at the picture's centre: the arrow's tip is there."""
                image, tip = picture.toImage(), QtCore.QPoint(picture.width() // 2, picture.height() // 2)
                seen.setdefault("pointer", {})[action.name] = (
                    image.pixelColor(tip).alpha() > 128, image.pixelColor(tip - QtCore.QPoint(2, 0)).alpha())

            def exec(self, action):
                source = types.SimpleNamespace(hasData=self.data.hasFormat)
                seen["text"], seen["formats"] = self.data.text(), list(self.data.formats())
                seen["asked"] = nodegraphdrop.dispatchTest(network, source, (5, 5))
                for under[0] in ((editor, parms, editor) if over_network else (parms,)):
                    QtWidgets.QApplication.sendEvent(window, QtGui.QDragMoveEvent(
                        QtCore.QPoint(5, 5), action, self.data, QtCore.Qt.MouseButton.LeftButton,
                        QtCore.Qt.KeyboardModifier.NoModifier))
                    outline.append(bool(drawn))
                    drawn.clear()
                if over_network:
                    tokens, labels, _helps = nodegraphdrop.dispatchChoices(network, source, (5, 5))
                    seen["choices"] = len(tokens) if all(tokens + labels) else "an empty choice"
                    seen["handled"] = bool(tokens[0]) and nodegraphdrop.dispatchAccept(
                        network, source, (5, 5), tokens[0])
                return action

        window, under, drawn, outline = QtGui.QWindow(), [parms], [], []
        with mock.patch.object(QtGui, "QDrag", QtDrag), \
                mock.patch.object(drag_session, "_draws_under_qt_drag", lambda: draws), \
                mock.patch.object(drag_session, "_alt_held", lambda: option), \
                mock.patch.object(dragengine, "pane_under_cursor_tracked",
                                  lambda: (network if under[0] == editor else object(), under[0], True)), \
                mock.patch.object(self.placement, "node_under_cursor", return_value=None), \
                mock.patch.object(dragengine, "wire_under_cursor", return_value=(None, "", -1)), \
                mock.patch.object(dragengine, "wire_highlight", lambda *args: None), \
                mock.patch.object(dragengine, "ghost_show", lambda *args, **kwargs: drawn.append(args)), \
                mock.patch.object(dragengine, "end", side_effect=dragengine.end) as ended, \
                mock.patch.object(self.placement, "release", lambda *args: released.append(args) or placed):
            session.begin(self.pane, "file", proxy.index(0, 0), "cube.bgeo")
            session.move()
        other = types.SimpleNamespace(hasData=lambda label: label == "text/plain")
        under[0] = editor
        other_data = QtCore.QMimeData()    # another drag, later
        QtWidgets.QApplication.sendEvent(window, QtGui.QDragMoveEvent(
            QtCore.QPoint(5, 5), QtCore.Qt.DropAction.CopyAction, other_data,
            QtCore.Qt.MouseButton.LeftButton, QtCore.Qt.KeyboardModifier.NoModifier))
        window.destroy()
        seen.update(outline=outline, listens=bool(drawn), cleared=ended.call_count,
                    released=released, misses=marks.misses, on=session.running,
                    left=len(nodegraphdrop.handlers()), later=nodegraphdrop.dispatchTest(network, other, (5, 5)))
        self.assertEqual((network, editor), released[0][2:] if released else (network, editor))
        seen["released"] = [args[:2] for args in released]
        return seen

    def test_dd36_a_file_dragged_over_a_parameters_pane_and_on_is_dropped_in_the_network_editor(self):
        field = {"text": self.placement.scene_path(CUBE), "formats": ["text/plain"], "asked": True,
                 "released": [], "misses": 0, "on": False, "left": 0, "later": False,
                 "outline": [False], "listens": False, "cleared": 2,    # at the hand-over and after Qt's drag
                 "pointer": dict.fromkeys(("CopyAction", "MoveAction", "LinkAction"), (True, 0))}
        dropped = dict(field, choices=1, handled=True, released=[("file", CUBE)], outline=[True, False, True])
        frozen = dict(field, asked=False, cleared=1)    # where Houdini draws nothing during Qt's drag
        del frozen["pointer"]
        for name, want, seen in (
                ("on a field", field, self.across_parameters(over_network=False)),
                ("on a field where nothing draws, Option held", frozen,
                 self.across_parameters(over_network=False, draws=False, option=True)),
                ("over the pane where nothing draws, no key held",
                 {"released": [], "misses": 0, "on": True, "left": 0, "later": False,
                  "outline": [], "listens": False, "cleared": 0},    # Amaze's own drag goes on
                 self.across_parameters(over_network=False, draws=False)),
                ("on to a network editor", dropped, self.across_parameters(over_network=True)),
                ("where nothing can be made", dict(dropped, misses=1),
                 self.across_parameters(over_network=True, placed=False))):
            with self.subTest(name):
                self.assertEqual(want, seen)

    def test_dd20_a_tile_goes_to_the_node_under_it_else_into_the_network_shown_else_nowhere(self):
        wrangle = self.geo.createNode("attribwrangle")
        self.assertTrue(self.release(node=wrangle, network=self.geo))
        self.assertEqual("@Cd = {1, 0, 0};", wrangle.parm("snippet").eval())
        self.assertTrue(self.release(network=self.geo, spot=hou.Vector2(5, -5)))
        made, = [node for node in self.geo.children() if node.name() == "tint"]
        self.assertLess((made.position() - hou.Vector2(5, -5)).length(), 1, "not at the outlined spot")
        objects = self.names(hou.node("/obj"))
        self.assertFalse(self.release(network=hou.node("/obj")), "a network that holds no wrangle")
        self.assertFalse(self.release(), "a release over nothing")
        self.assertEqual(objects, self.names(hou.node("/obj")))
        setups = node_section.CopSection(types.SimpleNamespace(    # a Node tile whose import is refused
            cop_model=self.pane.material_model, cop_category_model=object(),
            cop_sorted_model=self.pane.material_sorted_model, drop_placement=self.placement))
        with mock.patch.object(self.placement, "context_under_cursor", return_value=self.geo), \
                mock.patch.object(node_section.node_actions, "import_asset_to_scene",
                                  return_value=(False, "the network is locked", [])):
            self.assertFalse(setups.drop_cop_at_release(self.pane.material_sorted_model.index(0, 0)),
                             "a refused Node drop shows no miss")
        with self.subTest("a miss is said on the status line"):
            del self.refused[:]
            self.assertFalse(self.release(network=hou.node("/obj")))
            self.assertEqual([messages.DROP_CANCELED], self.refused)

        outlined = self.outlined
        with self.subTest("the outline only where the release makes a node"):
            self.assertEqual((True, False), (outlined(self.geo), outlined(hou.node("/obj"))))
        with self.subTest("a geometry file outlined only where its node is made"):
            cube = self.file_tile(CUBE, "geometry")
            self.assertEqual([True, True, False, False], [outlined(network, "file", cube) for network in (
                self.geo, hou.node("/obj"), hou.node("/mat"), hou.node("/out"))])
        with self.subTest("a material outlined only where the release makes it"):
            builder = nodes.make_karma_builder(hou.node("/mat"), "dd20_builder")
            network = hou.node("/obj").createNode("matnet", "dd20_matnet")
            for made in (builder, network):
                self.addCleanup(test_support.drop_node, made)
            tile = self.pane.material_sorted_model.index(0, 0)
            self.assertEqual([True, True, False, False], [outlined(where, "material", tile) for where in (
                hou.node("/mat"), network, builder, self.geo.createNode("attribvop"))])
        with self.subTest("a material released where it is not made, or refused, is a miss"):
            def released(where) -> tuple:
                """The miss marks shown and the first status line said for a release in `where`."""
                marks, self.refused[:] = _Marks(), []
                session = drag_session.DragSession(QtWidgets.QWidget(), marks)
                with mock.patch.object(self.placement, "context_under_cursor", return_value=where), \
                        mock.patch.object(self.placement, "release_position_in", return_value=None):
                    session.begin(self.pane, "material", self.pane.material_sorted_model.index(0, 0), "dd_mat")
                    session.release()
                return marks.misses, self.refused[0]
            refusal = (False, "the material file is missing", [])
            with mock.patch.object(self.pane, "loading", loading.Loading(self.pane)), \
                    mock.patch.object(self.pane.material_model, "find_asset_row_by_id",
                                      self.ids.index, create=True), \
                    mock.patch.object(loading.material_actions, "import_asset_to_scene", return_value=refusal):
                self.assertEqual([(1, messages.NO_MATERIAL_DESTINATION_NETWORK)] * 2 + [(1, refusal[1])], [
                    released(where) for where in (builder, self.geo.createNode("attribvop"), hou.node("/mat"))])
        with self.subTest("a pane covered by another window is no target"):
            houdini, cursor = QtGui.QWindow(), QtCore.QPoint(50, 50)    # the main window's own window
            main = types.SimpleNamespace(window=lambda: types.SimpleNamespace(windowHandle=lambda: houdini))
            viewer_tab = types.SimpleNamespace(name=lambda: "viewer", isCurrentTab=lambda: True,
                                               qtScreenGeometry=lambda: QtCore.QRect(0, 0, 500, 500),
                                               qtParentWindow=lambda: main)
            ui = types.SimpleNamespace(paneTabUnderCursor=lambda: None, paneTabs=lambda: (viewer_tab,))
            found = {}
            for front, window in (("nothing", houdini), ("a window of Houdini's", QtGui.QWindow()),
                                  ("another application", None)):
                with mock.patch.object(hou, "ui", ui, create=True), \
                        mock.patch.object(QtGui.QCursor, "pos", staticmethod(lambda: cursor)), \
                        mock.patch.object(QtGui.QGuiApplication, "topLevelAt",
                                          staticmethod(lambda point, window=window: window)):
                    found[front] = dragengine.pane_tab_under_cursor()
            self.assertEqual({"nothing": viewer_tab, "a window of Houdini's": None, "another application": None},
                             found)

    def released_by(self, found, make_room=False) -> bool:
        """The snippet released into network space where the editor's drop radius holds `found()`."""
        editor = _Editor(found, make_room)
        with mock.patch.object(self.placement, "node_under_cursor", return_value=None), \
                mock.patch.object(self.placement, "network_under_release", return_value=self.geo), \
                mock.patch.object(self.placement, "release_position_in",
                                  return_value=hou.Vector2(0, -3)), \
                mock.patch.dict(sys.modules, {"nodegraphutils": _nodegraph(_host_insert, _make_room)}):
            return self.placement.release("code", "s1", editor, hou.paneTabType.NetworkEditor)

    def test_dd21_on_a_wire_or_by_a_free_connector_the_new_nodes_are_wired_never_to_themselves(self):
        upstream, downstream = self.geo.createNode("box"), self.geo.createNode("null")
        downstream.setInput(0, upstream)
        wire = downstream.inputConnections()[0]
        self.assertTrue(self.released_by(lambda: [(wire, "", 0)]))
        made, = helpers.placed_nodes()
        self.assertEqual(([upstream], [made]), (list(made.inputs()), list(downstream.inputs())))
        free = self.geo.createNode("null", "free")
        self.assertTrue(self.released_by(lambda: [(helpers.placed_nodes()[0], "output", 0),
                                                  (free, "input", 0)]))    # its own connector first
        made, = helpers.placed_nodes()
        self.assertEqual(([made], []), (list(free.inputs()), [
            node for node in made.inputs() if node is not None]))
        with self.subTest("several wired nodes, placed in another order than their wires run"):
            top, bottom, aside = (self.geo.createNode("null", name) for name in ("top", "bottom", "aside"))
            bottom.setInput(0, top)
            before, after = self.geo.createNode("box", "before"), self.geo.createNode("null", "after")
            after.setInput(0, before)
            wire = after.inputConnections()[0]
            with mock.patch.object(helpers, "placed_nodes", return_value=[bottom, aside, top]):
                self.assertTrue(self.released_by(lambda: [(wire, "", 0)]))
                self.assertEqual(([before], [top], [bottom], []), tuple(
                    [node for node in end.inputs() if node is not None] for end in (top, bottom, after, aside)),
                    "the chain was not spliced by its wires")
                after.setInput(0, None)
                top.setInput(0, None)
                self.assertTrue(self.released_by(lambda: [(before, "output", 0)]))
                self.assertTrue(self.released_by(lambda: [(after, "input", 0)]))
            self.assertEqual(([before], [top], [bottom]), tuple(list(end.inputs()) for end in (top, bottom, after)),
                             "the chain's ends were not wired to the free connectors")

    def test_dd22_a_file_dropped_on_a_node_sets_its_first_file_parameter(self):
        pane = types.SimpleNamespace(file_files_model=file_section.file_library.FileFiles,
                                     drop_placement=self.placement)
        section = file_section.FileSection(pane)
        home = hou.text.expandString("$HOME")
        index = types.SimpleNamespace(isValid=lambda: True, data=lambda role: os.path.join(home, "rock.bgeo"))
        loader = self.geo.createNode("file")
        self.assertTrue(section.drop_file_path_on_node(index, loader))
        self.assertEqual("$HOME/rock.bgeo", loader.parm("file").unexpandedString())
        self.assertFalse(section.drop_file_path_on_node(index, self.geo.createNode("null", "plain")))
        self.assertEqual([messages.NODE_HAS_NO_FILE_PARM % ("plain", "rock.bgeo")], self.refused)
        with self.subTest("only a parameter that reads that kind of file"):
            rop = hou.node("/out").createNode("geometry", "dd22_rop")
            self.addCleanup(test_support.drop_node, rop)
            picture = types.SimpleNamespace(isValid=lambda: True, data=lambda role: os.path.join(home, "rock.png"))
            texture = self.geo.createNode("trace")    # its Image Input reads a picture
            parms = (self.geo.parm("pickscript"), rop.parm("sopoutput"), loader.parm("file"))
            before = [parm.rawValue() for parm in parms]
            taken = [section.drop_file_path_on_node(index, self.geo), section.drop_file_path_on_node(index, rop),
                     section.drop_file_path_on_node(picture, loader), section.drop_file_path_on_node(picture, texture)]
            self.assertEqual(([False, False, False, True], before, "$HOME/rock.png"), (
                taken, [parm.rawValue() for parm in parms], texture.parm("file").rawValue()),
                "a file went into a parameter that does not read it")
        with self.subTest("a chooser pattern that lists its endings with spaces"):
            usd = types.SimpleNamespace(isValid=lambda: True, data=lambda role: os.path.join(home, "proto.usd"))
            self.assertTrue(section.drop_file_path_on_node(usd, self.lopnet.createNode("assignprototypes")))
        network, parms = hou.paneTabType.NetworkEditor, hou.paneTabType.Parm
        plain, copy = self.geo.node("plain"), QtCore.Qt.CursorShape.DragCopyCursor
        began = QtCore.Qt.CursorShape.CrossCursor    # the pointer of the view the drag begins in
        for kind in ("geometry", "other"):    # a file that makes a node on space, and one that does not
            with self.subTest("the pointer over a node that takes the file, then a release", kind=kind):
                loader.parm("file").set("")
                over = ((network, None), (network, loader), (parms, loader), (network, None), (network, loader),
                        (network, plain), (parms, plain), (parms, loader))
                self.assertEqual(([None, copy, copy, began, copy, began, began, copy], 5, None),
                                 self.file_over(over, kind, began),
                                 "(Qt's application pointer per pane, lookups in the five networks, it at the end)")
                self.assertEqual(self.placement.scene_path(CUBE), loader.parm("file").unexpandedString())

    def file_over(self, over, kind, began) -> tuple:
        """A File tile dragged from a view with the pointer `began` over each (pane type, node) of `over`."""
        from amaze.helpers import ui_helpers
        def pointer():
            cursor = QtWidgets.QApplication.overrideCursor()
            return cursor.shape() if cursor is not None else None
        self.file_tile(CUBE, kind)
        self.files.tile_key, proxy = lambda row: CUBE, QtCore.QIdentityProxyModel()
        proxy.setSourceModel(self.files)
        self.pane.sections["file"].tile_models = lambda: (self.files, proxy)
        view, seen = QtWidgets.QWidget(), []
        view.setCursor(began)
        session = drag_session.DragSession(view, ui_helpers.DragMarks())
        self.addCleanup(session.cancel)
        with mock.patch.object(drag_session, "_field_drag_asked", lambda: False), \
                mock.patch.object(dragengine, "pane_under_cursor_tracked") as tracked, \
                mock.patch.object(self.placement, "pane_and_kind_under_cursor") as released, \
                mock.patch.object(self.placement, "first_node_at_cursor",
                                  side_effect=lambda pane_tab: pane_tab.node) as looked, \
                mock.patch.object(dragengine, "wire_under_cursor", return_value=(None, "", -1)), \
                mock.patch.object(dragengine, "wire_highlight", lambda *args: None), \
                mock.patch.object(dragengine, "ghost_show", lambda *args, **kwargs: None):
            session.begin(self.pane, "file", proxy.index(0, 0), "cube.bgeo")
            for pane_type, node in over:
                pane_tab = types.SimpleNamespace(node=node, currentNode=lambda node=node: node, pwd=lambda: self.geo,
                                                 cursorPosition=lambda: hou.Vector2(0, 0))
                tracked.return_value, released.return_value = (pane_tab, pane_type, True), (pane_tab, pane_type)
                session.move()
                seen.append(pointer())
            session.release()
        return seen, looked.call_count, pointer()

    def test_dd23_dropped_geometry_becomes_a_loader_a_sop_create_or_a_geo_shown_current_and_selected(self):
        section = file_section.FileSection(types.SimpleNamespace(
            file_files_model=file_section.file_library.FileFiles, drop_placement=self.placement))
        index = types.SimpleNamespace(isValid=lambda: True, data=lambda role: CUBE)
        for network, kind in ((self.geo, "file"), (self.lopnet, "sopcreate"), (hou.node("/obj"), "geo")):
            with self.subTest(kind):
                before = set(network.children())
                with mock.patch.object(self.placement, "context_under_cursor", return_value=network), \
                        mock.patch.object(self.placement, "release_position_in", return_value=None):
                    self.assertTrue(section.drop_geo_at_release(index))    # released over `network`
                made = [node for node in network.children() if node not in before]
                self.addCleanup(lambda made=made: [test_support.drop_node(node) for node in made])
                self.assertEqual([kind], [node.type().name() for node in made])
                self.assertTrue(made[0].isDisplayFlagSet() and made[0].isCurrent() and made[0].isSelected())
        self.assertEqual([self.sphere], list(hou.node("/stage/dd_lop/cube").inputs()),
                         "the SOP Create is not chained to the display node")
        self.assertEqual("cube", hou.node("/obj/cube").name())
        with self.subTest("over a network that holds no geometry"):
            before, spot = set(hou.node("/obj").children()), hou.Vector2(40, 40)
            with mock.patch.object(self.placement, "context_under_cursor", return_value=hou.node("/mat")), \
                    mock.patch.object(self.placement, "release_position_in", return_value=spot):
                self.assertTrue(section.drop_geo_at_release(index))
            made, = set(hou.node("/obj").children()) - before
            self.addCleanup(test_support.drop_node, made)
            self.assertGreater((made.position() - spot).length(), 5, "placed at the pointer's point in /mat")

    def test_dd24_a_material_dropped_on_a_prim_offers_its_rows_and_imports_only_on_the_pick(self):
        for at_once in (True, False):    # the menu answered at once, then later
            with self.subTest(at_once=at_once):
                lopnet = hou.node("/stage").createNode("lopnet")
                self.addCleanup(test_support.drop_node, lopnet)
                sphere = lopnet.createNode("sphere")
                sphere.parm("primpath").set("/world/ball")
                sphere.setDisplayFlag(True)
                viewer, host = _Viewer(lopnet, "/world/ball"), _MenuHost("Set as Material on ../world", at_once)
                self.assertEqual(0, self.drag(viewer, host), "a miss mark")
                self.assertEqual([["/world/ball"], []], viewer.lit, "the prim not lit while dragging, then off")
                self.assertEqual(["Set as Material on ball", "Set as Material on ../world"], host.offered)
                if not at_once:
                    self.assertEqual(["sphere1"], self.names(lopnet), "imported or assigned before the pick")
                    with self.houdini_drop():
                        host.pick()
                library = lopnet.node("materiallibrary1")
                self.assertEqual(([sphere], ["dd_mat", "dd_other"]), (list(library.inputs()), self.names(library)))
                assign, = [child for child in lopnet.children() if child.type().name() == "assignmaterial"]
                self.assertEqual(("/world", "/materials/dd_mat"),
                                 (assign.parm("primpattern1").eval(), assign.parm("matspecpath1").eval()))
        before, imported, host = self.names(self.lopnet), len(self.imported), _MenuHost(None)
        self.assertEqual(0, self.drag(_Viewer(self.lopnet, "/world/ball"), host))
        self.assertEqual((before, imported), (self.names(self.lopnet), len(self.imported)),
                         "a dismissed menu imported")
        host = _MenuHost("Set as Material on ball")
        self.assertEqual(1, self.drag(_Viewer(self.lopnet), host), "empty space is no miss")
        self.assertEqual((before, [], imported), (self.names(self.lopnet), host.offered, len(self.imported)))
        with self.subTest("the viewer inside a subnet LOP with no display flag in it"):
            lopnet = hou.node("/stage").createNode("lopnet")
            self.addCleanup(test_support.drop_node, lopnet)
            ball = lopnet.createNode("sphere")
            ball.parm("primpath").set("/world/ball")
            subnet = lopnet.createNode("subnet")
            subnet.setFirstInput(ball)
            later = lopnet.createNode("sphere")
            later.parm("primpath").set("/world/later")
            later.setFirstInput(subnet)
            later.setDisplayFlag(True)    # the viewport shows the LOP network's display node
            self.assertEqual(0, self.drag(_Viewer(subnet, "/world/later"), _MenuHost("Set as Material on later")))
            library, = [child for child in lopnet.children() if child.type().name() == "materiallibrary"]
            self.assertEqual([later], list(library.inputs()), "not after the node the viewport shows")
        with self.subTest("a selection that cannot be read"):
            broken = types.SimpleNamespace(selection=mock.Mock(side_effect=RuntimeError("selection unread")))
            with mock.patch.object(self.pane, "material_selection_model", broken), \
                    self.assertRaises(RuntimeError, msg="a drop went on with the pressed tile alone"):
                loading.Loading(self.pane).selected_material_ids(self.pane.material_sorted_model.index(0, 0))

    def test_dd31_a_reference_material_dropped_on_a_prim_is_a_reference_lop_assigned_to_it(self):
        usd = "/library/materials/dd_mat__1/1.usd"
        self.pane.loading.material_reference = lambda asset_id: (
            usd, types.SimpleNamespace(name="dd_mat", mat_id="dd_mat"))
        self.ids = ["dd_mat"]
        self.assertEqual(0, self.drag(_Viewer(self.lopnet, "/world/ball"), _MenuHost("Set as Material on ball", True)))
        made = [child for child in self.lopnet.children() if child.type().name() == "reference::2.0"]
        assigns = [child for child in self.lopnet.children() if child.type().name() == "assignmaterial"]
        self.assertEqual((1, 1), (len(made), len(assigns)), "premise: one Reference LOP, one assign")
        self.assertEqual(
            ([self.sphere], usd, "/materials/dd_mat", "dd_mat", ("/world/ball", "/materials/dd_mat"), [], []),
            (list(made[0].inputs()), made[0].parm("filepath1").rawValue(), made[0].parm("primpath1").eval(),
             made[0].userData("assetlib_id"),
             (assigns[0].parm("primpattern1").eval(), assigns[0].parm("matspecpath1").eval()),
             [child.name() for child in self.lopnet.children() if child.type().name() == "materiallibrary"],
             self.imported))
        self.assertEqual(assigns[0], self.lopnet.displayNode(), "the viewport does not show the assignment")
        library = self.sphere.createOutputNode("materiallibrary")    # a stage that has /materials/dd_mat
        nodes.make_karma_builder(library, "dd_mat")
        self.assertEqual(("/materials/dd_mat1", "/materials/free", "/materials/dd_mat"), (
            lop_assign.free_prim_path(library, "/materials/dd_mat"),
            lop_assign.free_prim_path(library, "/materials/free"), lop_assign.free_prim_path(None, "/materials/dd_mat")))

    def test_dd33_several_tiles_dropped_on_a_prim_each_come_in_by_their_own_import_as(self):
        usd, host = "/library/materials/dd_mat__1/1.usd", _MenuHost("Set as Material on ball", True)
        self.pane.loading.material_reference = lambda asset_id: (
            (usd, types.SimpleNamespace(name="dd_mat", mat_id="dd_mat")) if asset_id == "dd_mat" else None)

        def dropped(ids) -> tuple:    # (what was imported as nodes, the Reference LOPs, the material assigned)
            lopnet = hou.node("/stage").createNode("lopnet")
            self.addCleanup(test_support.drop_node, lopnet)
            sphere = lopnet.createNode("sphere")
            sphere.parm("primpath").set("/world/ball")
            sphere.setDisplayFlag(True)
            self.ids, self.imported = ids, []
            self.drag(_Viewer(lopnet, "/world/ball"), host)
            kinds = {kind: [node for node in lopnet.children() if node.type().name() == kind]
                     for kind in ("reference::2.0", "assignmaterial", "materiallibrary")}
            shown = lopnet.displayNode()    # every node made is in the one chain the viewport shows
            return (self.imported, [node.userData("assetlib_id") for node in kinds["reference::2.0"]],
                    [node.parm("matspecpath1").eval() for node in kinds["assignmaterial"]],
                    len(kinds["materiallibrary"]), set(lopnet.children()) - {shown, *shown.inputAncestors()})
        self.assertEqual((["dd_other"], ["dd_mat"], ["/materials/dd_mat"], 1, set()),
                         dropped(["dd_mat", "dd_other"]), "a Reference pressed, a copy dragged with it")
        self.assertEqual((["dd_other"], ["dd_mat"], ["/materials/dd_other"], 1, set()),
                         dropped(["dd_other", "dd_mat"]), "a copy pressed, a Reference dragged with it")

    def test_dd25_a_material_dropped_on_an_object_is_imported_into_mat_and_set_as_its_material(self):
        imported = []

        def into_mat(aid, target):
            imported.append((aid, target))
            made = hou.node("/mat").createNode("subnet", aid)
            self.addCleanup(test_support.drop_node, made)
            return made
        loads = self.pane.loading = loading.Loading(self.pane)
        loads._import_material_builder = into_mat
        loads.selected_material_ids = lambda index: ["dd25_a", "dd25_b"]
        camera = hou.node("/obj").createNode("cam", "dd25_cam")
        self.addCleanup(test_support.drop_node, camera)
        for viewer, why in ((_Viewer(self.geo, self.geo.createNode("null")), "a viewer inside a geo took it"),
                            (_Viewer(hou.node("/obj")), "empty space took it"),
                            (_Viewer(hou.node("/obj"), camera), "an object with no material parameter took it")):
            self.assertEqual((1, []), (self.drag(viewer), imported), why)
        self.assertEqual(0, self.drag(_Viewer(hou.node("/obj"), self.geo)), "a miss mark")
        self.assertEqual([("dd25_a", "mat"), ("dd25_b", "mat")], imported)
        self.assertEqual("/mat/dd25_a", self.geo.parm("shop_materialpath").eval())

    def test_dd26_a_drop_on_a_wire_or_by_a_free_input_makes_room_as_houdini_does_and_one_undo_puts_it_back(self):
        upstream, wired, free = [self.geo.createNode(kind) for kind in ("box", "null", "null")]
        wired.setInput(0, upstream)
        for below, found in ((wired, lambda: (wired.inputConnections()[0], "", 0)), (free, lambda: (free, "input", 0))):
            below.setPosition(hou.Vector2(0, -3))    # where the tile is released: no room for the new node
            for make_room in (True, False):
                with self.subTest(below=below.name(), make_room=make_room):
                    before = (below.position(), list(below.inputs()), self.names(self.geo))
                    hou.undos.clear()
                    self.assertTrue(self.released_by(lambda: [found()], make_room))
                    made, = helpers.placed_nodes()
                    self.assertEqual(([made], hou.Vector2(0, -1 if make_room else 0)),
                                     (list(below.inputs()), below.position() - before[0]),
                                     "(the new node wired above it, how far the node below moved)")
                    hou.undos.performUndo()
                    self.assertEqual(before, (below.position(), list(below.inputs()), self.names(self.geo)),
                                     "one undo did not put the node below back, or left part of the drop")
        mine = [self.geo.createNode("null") for _ in range(4)]
        for count, node in enumerate(mine):
            node.setPosition(hou.Vector2(count * 0.4, -3))
        before = [node.position() for node in mine]
        self.assertTrue(self.released_by(lambda: [], make_room=True))    # on no wire and by no connector
        made = file_imports.FileImports(self.pane).into_network(CUBE, self.geo)
        self.assertIsNotNone(made)
        self.assertEqual(before, [node.position() for node in mine])


def _send(view, kind, at, button, buttons):
    """A mouse event at `at` in the pane's view, as the view holding the mouse gets it."""
    event = QtGui.QMouseEvent(kind, at, QtCore.QPointF(view.mapToGlobal(at.toPoint())), button, buttons,
                              QtCore.Qt.KeyboardModifier.NoModifier)
    QtWidgets.QApplication.sendEvent(view, event)
    QtWidgets.QApplication.processEvents()


def _first_tile(view) -> QtCore.QPointF:
    """The middle of the first tile's picture, in the view's own coordinates."""
    grid = next(item for item in view.rootObject().findChildren(QtQuick.QQuickItem)
                if item.property("hotkeysFirst") and item.isVisible())
    side = grid.property("tileSize") / 2
    found = QtCore.QMetaObject.invokeMethod(grid, "rowAt", QtCore.Qt.ConnectionType.DirectConnection,
                                            QtCore.Q_RETURN_ARG("QVariant"), QtCore.Q_ARG("QVariant", side),
                                            QtCore.Q_ARG("QVariant", side))
    assert found == 0, "no first tile under the point: %r" % (found,)
    return grid.mapToScene(QtCore.QPointF(side, side))


@unittest.skipUnless(hou, "Houdini is not loaded")
class ADragEndedEarlyMakesNothingTest(unittest.TestCase):

    def test_dd27_esc_another_button_or_a_hidden_pane_ends_a_drag_and_its_release_makes_nothing(self):
        panel = test_support.fixture_qml_pane(self)
        view, kind, left = panel.view, QtCore.QEvent.Type, QtCore.Qt.MouseButton.LeftButton
        right, none = QtCore.Qt.MouseButton.RightButton, QtCore.Qt.MouseButton.NoButton
        at = _first_tile(view)
        ends = {"nothing": lambda: None,
                "Esc": lambda: QtWidgets.QApplication.sendEvent(view, QtGui.QKeyEvent(
                    kind.KeyPress, QtCore.Qt.Key.Key_Escape, QtCore.Qt.KeyboardModifier.NoModifier)),
                "a right click": lambda: (_send(view, kind.MouseButtonPress, at, right, left | right),
                                          _send(view, kind.MouseButtonRelease, at, right, left)),
                "the pane hidden": view.hide}
        seen, released = {}, []
        with mock.patch.object(panel.pane.drop_placement, "release",
                               lambda *args, **kwargs: released.append(args) or True):
            for name, end in ends.items():
                _send(view, kind.MouseButtonPress, at, left, left)
                for step in range(1, 7):    # past the drag distance, then out of the pane
                    _send(view, kind.MouseMove, at + QtCore.QPointF(0, step * 6), none, left)
                _send(view, kind.MouseMove, QtCore.QPointF(-400, -300), none, left)
                began = view.drag.running
                end()
                _send(view, kind.MouseButtonRelease, QtCore.QPointF(-400, -300), left, none)
                seen[name] = (began, len(released), view.drag.running)
                released.clear()
                view.show()
        self.assertEqual({name: (True, 1 if name == "nothing" else 0, False) for name in ends}, seen,
                         "per way out: (the drag began, drops made at the release, still running)")
        app = QtGui.QGuiApplication.instance()
        watching = lambda: app.receivers(QtCore.SIGNAL("applicationStateChanged(Qt::ApplicationState)"))
        before = watching()
        for _press in range(2):    # a second press moving past the drag distance while one drag runs
            panel.state.dragTile(0, 0)
        view.drag.cancel()
        self.assertEqual(before, watching(), "a drag begun over a running one is still watched after its end")
        from amaze.helpers import ui_helpers
        tip = QtGui.QPalette.ColorRole    # Houdini's theme sets its tooltip colours on these two
        want = [app.palette().color(role).name() for role in (tip.ToolTipBase, tip.ToolTipText)]
        style = ui_helpers.drag_tag_style()
        self.assertEqual(["background-color: " + want[0], "color: " + want[1]],
                         [part.strip() for part in style.split(";")[:2]],
                         "the drag name tag is not drawn in Qt's tooltip colours")


@unittest.skipUnless(hou, "Houdini is not loaded")
class ADragShowsWhereItIsTest(unittest.TestCase):

    def test_dd30_over_the_grid_a_drag_shows_a_small_tile_at_the_pointer(self):
        from amaze.qml import pane as qml_pane
        panel = test_support.fixture_qml_pane(self)
        view, root = panel.view, panel.view.rootObject()
        outline = root.findChild(QtQuick.QQuickItem, "dragOutline")
        sidebar = next(item for item in root.findChildren(QtQuick.QQuickItem)
                       if item.property("gapRow") is not None)
        tile = _first_tile(view).toPoint()
        side = sidebar.mapToScene(QtCore.QPointF(sidebar.width() / 2, 12)).toPoint()
        rows, seen = qml_pane.DropRows(view), []
        for at in (tile, side, tile + QtCore.QPoint(30, 20)):
            with mock.patch.object(QtGui.QCursor, "pos", return_value=view.mapToGlobal(at)):
                rows.hover()
            middle = outline.mapToScene(QtCore.QPointF(outline.width() / 2, outline.height() / 2)).toPoint()
            seen.append(outline.isVisible() and (middle - at).manhattanLength() <= 1)
        arts = [outline.property("file")]
        rows.clear()
        seen.append(outline.isVisible())
        holder, above = outline.parentItem(), sidebar
        while above is not None and above.parentItem() != holder:    # the sidebar's ancestor beside it
            above = above.parentItem()
        stacked = above is not None and holder.childItems().index(outline) > holder.childItems().index(above)
        state = panel.state
        state.clickTile(0, 0)
        state.clickTile(1, QtCore.Qt.KeyboardModifier.ControlModifier.value)
        state.dragTile(0, 0)    # two tiles carried
        self.addCleanup(view.drag.cancel)
        with mock.patch.object(QtGui.QCursor, "pos", return_value=view.mapToGlobal(tile)):
            view.drag._drop_rows.hover()
        arts.append(outline.property("file"))
        self.assertEqual(([True, True, True, False], True, (50, 65), ["drag_outline.svg", "drag_outline_multi.svg"]),
                         (seen, stacked, (outline.width(), outline.height()), arts),
                         "(centred on the pointer over the grid, the sidebar, the grid again, gone at the "
                         "end; drawn above the sidebar; its size; its art for one tile, then for two)")

    def test_dd34_a_release_on_a_window_lying_over_the_pane_is_not_taken_by_the_row_under_it(self):
        panel = test_support.fixture_qml_pane(self)
        view, pane, root = panel.view, panel.pane, panel.view.rootObject()
        sidebar = next(item for item in root.findChildren(QtQuick.QQuickItem)
                       if item.property("gapRow") is not None)
        outline = root.findChild(QtQuick.QQuickItem, "dragOutline")

        def row_at(point):
            return QtCore.QMetaObject.invokeMethod(
                root, "sidebarIndexAt", QtCore.Qt.ConnectionType.DirectConnection, QtCore.Q_RETURN_ARG("QVariant"),
                QtCore.Q_ARG("QVariant", point.x()), QtCore.Q_ARG("QVariant", point.y()))
        points = (sidebar.mapToScene(QtCore.QPointF(sidebar.width() / 2, y)).toPoint()
                  for y in range(12, int(sidebar.height()), 12))
        side = next(point for point in points if pane.sidebar.drop_target(row_at(point)) != (None, None))
        category = pane.sidebar.drop_target(row_at(side))[0]
        own = types.SimpleNamespace(activeInterfaceRootWidget=lambda: panel)    # the Amaze pane's own tab
        editor = types.SimpleNamespace()    # a floating network editor lying over the sidebar
        seen = {}
        for name, tab in (("the pane", own), ("a window over it", editor)):
            assigned, released = [], []
            panel.state.dragTile(0, 0)
            self.addCleanup(view.drag.cancel)
            with mock.patch.object(QtGui.QCursor, "pos", return_value=view.mapToGlobal(side)), \
                    mock.patch.object(dragengine, "pane_under_cursor_tracked", return_value=(tab, None, True)), \
                    mock.patch.object(dragengine, "pane_tab_under_cursor", return_value=tab), \
                    mock.patch.object(pane.sidebar, "assign_category", assigned.append), \
                    mock.patch.object(pane.drop_placement, "release",
                                      lambda *args, **kwargs: released.append(args) or True):
                view.drag.move()
                lit = (sidebar.property("dropRow") >= 0, outline.isVisible())
                view.drag.release()
            seen[name] = (lit, assigned, len(released))
        self.assertEqual({"the pane": ((True, True), [category], 0), "a window over it": ((False, False), [], 1)},
                         seen, "((the row lit, the outline shown), the category given, releases into the scene)")


if __name__ == "__main__":
    unittest.main()
