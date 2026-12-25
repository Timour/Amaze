"""Node menu: one test per requirement in docs/requirements/node-menu.md."""

import os
import textwrap
import types
import unittest
import xml.etree.ElementTree as ET
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6 import QtWidgets  # noqa: E402

_app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])

from amaze import branding, messages  # noqa: E402
from amaze.tests import test_support  # noqa: E402

try:    # without Houdini every test here skips
    import hou
    from amaze.actions import materials as material_actions
    from amaze.pane import saving as pane_saving
    from amaze.render import material_usd, nodes
    from amaze.conversion.materials import Converted, engine, renderer_api
    from amaze.utils import rc_calls
except ImportError:
    hou = None

MENU = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.dirname(os.path.abspath(__file__)))))), "OPmenu.xml")


def _offered(item_id: str, node) -> bool:
    """A context expression run as Houdini runs a multi-line one: a function body that returns."""
    item = ET.parse(MENU).getroot().find(".//scriptItem[@id='%s']" % item_id)
    body = textwrap.indent(item.find("context").find("expression").text.strip("\n"), "    ")
    scope = {}
    exec("def _f(kwargs, hou):\n" + body, scope)
    return scope["_f"]({"node": node}, hou)


def _overlaps(a, b) -> bool:
    (ax, ay), (aw, ah) = a.position(), a.size()
    (bx, by), (bw, bh) = b.position(), b.size()
    return ax < bx + bw and bx < ax + aw and ay < by + bh and by < ay + ah


@unittest.skipUnless(hou, "Houdini is not loaded")
class _Menu(unittest.TestCase):
    """`hou.ui` recording what is said, Redshift loaded, and test materials in /mat."""

    def setUp(self):
        self.said, self.bar, self.asked, self.answer = [], [], [], 0

        def say(text, *args, **kwargs):
            """A message goes to `said`; one with buttons is a question: to `asked`, answered."""
            if "buttons" in kwargs:
                self.asked.append((text, kwargs.get("help"), kwargs["buttons"]))
                return self.answer
            self.said.append((text, kwargs.get("details", "")))
            return 0
        ui = types.SimpleNamespace(
            displayMessage=say,
            setStatusMessage=lambda text, *a, **k: self.bar.append(text), paneTabs=lambda: ())
        for patcher in (mock.patch.object(hou, "ui", ui, create=True),
                        test_support.plugins_loaded("Redshift")):
            patcher.__enter__()
            self.addCleanup(patcher.__exit__, None, None, None)
        self.addCleanup(hou.undos.clear)
        self.addCleanup(lambda: [test_support.drop_node(node) for node in hou.node("/mat").children()
                                 if node.name().startswith("nm")])

    def material(self, name: str, parent=None):
        """A MaterialX material, its surface wired, in /mat or `parent`."""
        return nodes.build_material(parent or hou.node("/mat"), name, nodes.make_karma_builder,
                                    lambda builder: builder.createNode("mtlxstandard_surface")).builder

    def converter(self, outcome: str = "whole"):
        """The converter builds a real copy, then: whole, unwired, no shader, or raises."""
        def convert(container, source, target, parent, name, report=None):
            copy = parent.createNode("subnet", name)
            copy.createNode("null")
            if outcome == "raises":
                raise hou.OperationFailed("the converter failed")
            shader = None if outcome == "no shader" else copy
            return Converted(copy, shader, outcome != "unwired", report)
        patcher = mock.patch.object(engine, "convert", convert)
        patcher.start()
        self.addCleanup(patcher.stop)

    def writer(self) -> None:
        """The engine itself converts, its middle copy and all: only Redshift's writer is a stand-in."""
        class Writer(renderer_api.RendererAPI):
            name = "Redshift"
            available = staticmethod(lambda: True)

            def from_materialx(self, container, parent, name, report):
                copy = parent.createNode("subnet", name)
                return Converted(copy, copy, True, report)
        patcher = mock.patch.dict(renderer_api._registry, {"Redshift": Writer()})
        patcher.start()
        self.addCleanup(patcher.stop)

    def opened(self, panel) -> None:
        """`panel` found as the open Amaze pane, under a tab the user renamed."""
        tab = types.SimpleNamespace(
            type=lambda: hou.paneTabType.PythonPanel, label=lambda: "Library",
            activeInterface=lambda: types.SimpleNamespace(name=lambda: branding.APP_NAME),
            activeInterfaceRootWidget=lambda: panel)
        patcher = mock.patch.object(hou.ui, "paneTabs", lambda: (tab,))
        patcher.start()
        self.addCleanup(patcher.stop)

    def gold(self, pane, **where):
        """The fixture library's gold and its nodes imported, in /mat or `context_node`."""
        model = pane.material_model
        row = next(row for row, asset in enumerate(model.assets) if asset.name == "gold")
        ok, reason, created = material_actions.import_asset_to_scene(
            model, model.index(row, 0), **(where or {"target": "mat"}))
        self.assertTrue(ok, reason)
        path = created[0].path()    # the node at this path at the end, which a change replaced
        self.addCleanup(lambda: hou.node(path) and test_support.drop_node(hou.node(path)))
        created[0].createNode("null", "changed_here")    # a change made in the scene
        return model.assets[row], created[0]

    @staticmethod
    def inside(path: str) -> list:
        return sorted(child.name() for child in hou.node(path).children())

    def children(self) -> list:
        return sorted(child.name() for child in hou.node("/mat").children())


class SwapTest(_Menu):

    def test_nm01_a_swap_keeps_the_old_node_when_its_copy_fails_at_any_step(self):
        for outcome in ("unwired", "no shader", "raises"):
            with self.subTest(outcome):
                source = self.material("nm01_" + outcome.replace(" ", "_"))
                path, inside = source.path(), self.inside(source.path())
                self.converter(outcome)
                self.said = []
                rc_calls.convert(source, "Redshift", swap=True)
                self.assertEqual(inside, self.inside(path), "the old node was replaced")
                copy = hou.node(path + "_redshift")
                self.assertEqual(outcome == "unwired", copy is not None, "a failed copy was left")
                self.assertEqual(1, len(self.said), "the failure was not shown")

    def test_nm02_one_undo_puts_the_scene_back_after_a_convert_or_a_swap(self):
        for swap in (False, True):
            with self.subTest(swap=swap):
                source = self.material("nm02_%d" % swap)
                source.setPosition(hou.Vector2(3, -2))
                after = hou.node("/mat").createNode("null", "nm02_after_%d" % swap)
                after.setInput(0, source)
                path, before = source.path(), self.children()
                inside = self.inside(path)
                self.writer()
                hou.undos.clear()
                with mock.patch.object(hou, "copyNodesTo", wraps=hou.copyNodesTo) as middle:
                    rc_calls.convert(source, "Redshift", swap=swap)
                self.assertEqual(1, middle.call_count, "premise: the engine made no middle copy")
                self.assertNotEqual((before, inside), (self.children(), self.inside(path)),
                                    "premise: nothing was made")
                hou.undos.performUndo()
                back = hou.node(path)
                self.assertEqual(before, self.children(), "a copy was left, or a node lost")
                self.assertEqual((inside, hou.Vector2(3, -2)), (self.inside(path), back.position()))
                self.assertEqual([back], list(after.inputs()), "the old node's wire was lost")

    def test_nm03_a_broken_install_or_a_missing_plugin_never_breaks_the_menu(self):
        source = self.material("nm03")
        with mock.patch.object(rc_calls, "convertible", side_effect=ImportError("broken install")):
            self.assertFalse(_offered("amazeConvertToRedshift", source), "a broken install showed it")
        with test_support.plugins_loaded():
            self.assertFalse(_offered("amazeConvertToRedshift", source), "offered with no plugin")
        self.converter("raises")
        rc_calls.convert(source, "Redshift", swap=True)    # a raise out of it stops the menu
        self.assertEqual(1, len(self.said), "the failure was not shown")


class ConvertTest(_Menu):

    def test_nm20_only_a_renderer_the_material_can_reach_here_is_offered(self):
        source = self.material("nm20")
        self.assertTrue(_offered("amazeConvertToRedshift", source))
        self.assertFalse(_offered("amazeConvertToKarma", source), "offered the renderer it is")
        with test_support.plugins_loaded():
            self.assertFalse(_offered("amazeConvertToRedshift", source), "offered with no plugin")
        self.assertFalse(_offered("amazeConvertToRedshift", hou.node("/obj")), "offered on no material")
        holder = hou.node("/obj").createNode("subnet", "nm20_objects")
        self.addCleanup(test_support.drop_node, holder)
        self.material("nm20_inside", holder.createNode("matnet"))
        self.assertFalse(_offered("amazeConvertToRedshift", holder), "an object subnet read as a material")
        shader = next(child for child in source.children() if "standard_surface" in child.type().name())
        self.assertFalse(_offered("amazeConvertToRedshift", shader), "a shader inside a material offered")
        self.converter()
        rc_calls.convert(shader, "Redshift", swap=True)    # as one of a selection: skipped, nothing built
        self.assertEqual([(messages.NODE_NOT_A_MATERIAL % shader.name(), "")], self.said)
        self.assertIsNone(source.node(shader.name() + "_redshift"), "a material built inside a material")

    def test_nm21_convert_builds_the_copy_beside_the_source(self):
        source = self.material("nm21")
        source.setPosition(hou.Vector2(7, -3))
        neighbour = hou.node("/mat").createNode("null", "nm21_neighbour")
        neighbour.setPosition(source.position() + hou.Vector2(2.5236, -0.9624))    # the next free tile
        inside = sorted(child.name() for child in source.children())
        self.converter()
        rc_calls.convert(source, "Redshift")
        copy = hou.node("/mat/nm21_redshift")
        self.assertFalse(_overlaps(copy, source) or _overlaps(copy, neighbour), "the copy lies on a node")
        self.assertLess((copy.position() - source.position()).length(), 8, "the copy is far away")
        self.assertTrue(copy.isCurrent() and copy.isSelected())
        self.assertEqual(inside, sorted(child.name() for child in source.children()))

    def test_nm22_swap_puts_the_copy_at_the_old_nodes_name_path_and_position(self):
        source = self.material("nm22")
        source.setPosition(hou.Vector2(4, 1))
        geo = hou.node("/obj").createNode("geo", "nm22_geo")
        self.addCleanup(test_support.drop_node, geo)
        geo.parm("shop_materialpath").set(source.path())
        self.converter()
        rc_calls.convert(source, "Redshift", swap=True)
        copy = hou.node(geo.parm("shop_materialpath").eval())
        self.assertEqual((True, "nm22", hou.Vector2(4, 1)),
                         ("null1" in self.inside(copy.path()), copy.name(), copy.position()))

    def test_nm23_a_right_click_acts_on_the_selection_in_the_network_shown(self):
        a, b, c = self.material("nm23_a"), self.material("nm23_b"), self.material("nm23_c")
        hidden_net = hou.node("/obj").createNode("matnet", "nm23_net")
        self.addCleanup(test_support.drop_node, hidden_net)
        hidden = self.material("nm23_hidden", hidden_net)
        for node in (a, b, hidden):
            node.setSelected(True, clear_all_selected=node is a)
        saving, taken = pane_saving.Saving(types.SimpleNamespace()), []
        with mock.patch.object(saving, "_save_targets", lambda nodes: ["material"]), \
                mock.patch.object(saving, "save_asset", lambda nodes, *_: taken.append(list(nodes))):
            saving.save_from_node(b)
            saving.save_from_node(c)
        self.assertEqual([[a, b], [c]], taken, "Save took a selection of a network not shown")
        self.converter()
        rc_calls.convert(b, "Redshift")
        self.assertEqual(["nm23_a_redshift", "nm23_b_redshift"],
                         [name for name in self.children() if name.endswith("_redshift")])
        self.assertEqual(["nm23_hidden"], [child.name() for child in hidden_net.children()],
                         "a material selected in a network not shown was converted")
        rc_calls.convert(c, "Redshift")
        self.assertEqual(["nm23_a_redshift", "nm23_b_redshift", "nm23_c_redshift"],
                         [name for name in self.children() if name.endswith("_redshift")])

    def test_nm24_each_command_is_one_undo_step_named_after_it(self):
        for swap in (False, True):
            with self.subTest(swap=swap):
                source = self.material("nm24_%d" % swap)
                self.converter()
                hou.undos.clear()
                rc_calls.convert(source, "Redshift", swap=swap)
                self.assertEqual(("Convert to Redshift",), hou.undos.undoLabels())

    def test_nm25_a_node_that_cannot_convert_is_skipped_and_the_rest_convert(self):
        a, b = self.material("nm25_a"), self.material("nm25_b")
        plain = hou.node("/mat").createNode("null", "nm25_null")
        for node in (a, plain, b):
            node.setSelected(True, clear_all_selected=node is a)
        self.converter()
        rc_calls.convert(a, "Redshift")
        self.assertIn("nm25_b_redshift", self.children(), "the rest stopped at the skipped node")
        (text, details), = self.said
        self.assertIn("2 of 3", text)
        self.assertIn(messages.NODE_NOT_A_MATERIAL % "nm25_null", details)
        self.said = []
        rc_calls.convert(self.material("nm25_clean"), "Redshift")
        self.assertEqual(([], ["Amaze: " + messages.NODE_CONVERTED % ("nm25_clean", "Redshift")]),
                         (self.said, self.bar))

    def test_nm30_a_copy_that_could_not_be_placed_is_kept_and_reported_with_the_reason(self):
        self.converter()
        for swap, step in ((False, "auto_place"), (True, "take_place")):
            with self.subTest(step):
                self.said = []
                source = self.material("nm30_" + step.replace("_", ""))
                with mock.patch.object(rc_calls.helpers, step, side_effect=hou.OperationFailed("locked")):
                    rc_calls.convert(source, "Redshift", swap=swap)
                self.assertIn(source.name() + "_redshift", self.children(), "the copy was removed")
                (text, details), = self.said
                self.assertIn("1 of 1", text)
                self.assertIn(messages.COPY_NOT_PLACED.split("%")[0], details)
                self.assertIn("locked", details)
                self.assertNotIn("stopped", details)

    def test_nm29_convert_asks_new_material_or_swap_before_it_changes_anything(self):
        a, b = self.material("nm29_a"), self.material("nm29_b")
        hou.clearAllSelected()
        self.converter()
        before = self.children()
        self.answer = 2    # Cancel
        rc_calls.convert(a, "Redshift")
        self.assertEqual(
            (before, [(messages.CONVERT_ASK % ("nm29_a", "Redshift"), messages.HELP_CONVERT,
                       messages.BUTTONS_NEW_OR_SWAP)]),
            (self.children(), self.asked), "(the scene after Cancel; the question)")
        self.answer = 0    # New Material
        rc_calls.convert(a, "Redshift")
        self.assertEqual((sorted(before + ["nm29_a_redshift"]), False),
                         (self.children(), "null1" in self.inside("/mat/nm29_a")),
                         "(the copy beside the source; the source replaced)")
        for node in (a, b):
            node.setSelected(True, clear_all_selected=node is a)
        self.answer, self.asked = 1, []    # Swap
        rc_calls.convert(b, "Redshift")
        self.assertEqual(([messages.CONVERT_ASK_MANY % (2, "Redshift")], [True, True]),
                         ([text for text, _help, _buttons in self.asked],
                          ["null1" in self.inside("/mat/" + name) for name in ("nm29_a", "nm29_b")]),
                         "(asked once for both; both swapped)")

    def test_nm26_save_with_no_amaze_panel_open_tells_the_user_and_changes_nothing(self):
        source, other = self.material("nm26"), self.material("nm26_other")
        other.setSelected(True, clear_all_selected=True)
        rc_calls.save(source)
        self.assertEqual([messages.PANEL_NOT_OPEN % branding.APP_NAME],
                         [text for text, _details in self.said])
        self.assertEqual([other], list(hou.selectedNodes()))
        saved = []
        self.opened(types.SimpleNamespace(pane=types.SimpleNamespace(
            saving=types.SimpleNamespace(save_from_node=saved.append))))
        rc_calls.save(source)
        self.assertEqual([source], saved, "the pane was looked for by its tab's label")
        from amaze.sections import color
        pane = types.SimpleNamespace(
            gradient_model=types.SimpleNamespace(user_categories=lambda: [("k1", "Wada"),
                                                                          ("k2", "Warm")]),
            sidebar=types.SimpleNamespace(selected_category_name=lambda: "k2"))
        colors = color.GradientSection(pane)
        pane.active_section = lambda: colors
        self.assertEqual("k2", colors.save_categories()[1],
                         "the Colors Save window opens on another row than the sidebar's")


def _entries(library) -> list:
    """Each entry of a Material Library LOP: (its node pattern, its material path)."""
    return [(library.parm("matnode%d" % row).eval(), library.parm("matpath%d" % row).eval())
            for row in range(1, library.parm("materials").evalAsInt() + 1)]


def _material_prims(lop) -> list:
    return sorted(str(prim.GetPath()) for prim in lop.stage().Traverse()
                  if prim.GetTypeName() == "Material")


class FromTheLibraryTest(_Menu):
    """A fixture pane found as the open one, and its material gold imported into the scene."""

    def test_nm04_a_change_keeps_the_old_node_when_the_build_fails_or_is_cancelled(self):
        pane = test_support.fixture_pane(self)
        self.opened(types.SimpleNamespace(pane=pane))
        _gold, node = self.gold(pane)
        path, before, inside = node.path(), self.children(), self.inside(node.path())
        self.answer = 1    # Cancel
        rc_calls.change_to_library(node)
        self.assertEqual((before, inside, 1), (self.children(), self.inside(path), len(self.asked)),
                         "a cancelled question changed the scene")
        self.answer = 0
        failures = {
            "refused": mock.patch.object(nodes.NodeHandler, "_load_saved", lambda *a, **k: (False, "no")),
            "raises": mock.patch.object(nodes, "apply_node_color",
                                        side_effect=hou.OperationFailed("the build failed"))}
        for outcome, failure in failures.items():
            with self.subTest(outcome), failure:
                self.said = []
                rc_calls.change_to_library(node)
                self.assertEqual((before, inside), (self.children(), self.inside(path)),
                                 "the old node was replaced, or a half-built one was left")
                self.assertEqual(1, len(self.said), "the failure was not shown")

    def test_nm27_show_in_library_selects_the_tile_with_every_filter_cleared(self):
        from PySide6 import QtQuick
        from amaze.core import grid_columns
        with mock.patch.object(hou, "ui", None):    # built as with no Houdini window, as every pane test
            panel = test_support.fixture_qml_pane(self)
        pane, state, root = panel.pane, panel.state, panel.view.rootObject()
        self.opened(panel)
        gold, node = self.gold(pane)
        lopnet = hou.node("/stage").createNode("lopnet", "nm27")
        self.addCleanup(test_support.drop_node, lopnet)
        reference, _prim = material_actions.reference_into(
            pane.prefs, lopnet, gold, material_usd.usd_path(pane.prefs, gold.mat_id), wired=False)
        unsaved, plain = self.material("nm27_unsaved"), hou.node("/mat").createNode("null", "nm27_plain")
        nodes.stamp_asset_id(plain, gold.mat_id)
        self.assertEqual([True, True, False, False],
                         [_offered("amazeShowInLibrary", each) for each in (node, reference, unsaved, plain)],
                         "offered on: (a material node, its Reference LOP, one never saved, a plain node)")
        section, items = pane.sections["material"], root.findChildren(QtQuick.QQuickItem)
        field = next(item for item in items if item.metaObject().className().startswith("SearchField"))
        grid = next(item for item in items if item.metaObject().className().startswith("QQuickGridView"))

        def narrowed() -> tuple:
            """The pane on Code after Material was narrowed four ways; what it shows of that."""
            pane.choose_tab("material")
            key = pane.category_model.check_add_category("nm27")
            section.select_sidebar_key(key)
            pane.choose_filter(pane.filter_entries()[-1].id)
            state.showFavouritesOnly(True)
            field.setProperty("text", "no such tile")
            test_support.pump_until(lambda: pane.material_sorted_model.rowCount() == 0)
            pane.choose_tab("code")
            return shown()

        def shown() -> tuple:
            pane_tab = pane.current_section
            filtered = pane.prefs.section_filter("material")
            return (pane_tab, field.property("text"), state.favouritesOnly, pane.favourites_only,
                    filtered, section.shown_sidebar_key() if pane_tab == "material" else None)
        panel.resize(400, 200)    # one tile a row, so the grid scrolls
        before = narrowed()
        self.assertNotIn("", before[1:2] + before[4:5], "premise: no search or no Filter choice was set")
        rc_calls.show_in_library(reference)
        QtWidgets.QApplication.processEvents()
        chosen = [pane.material_sorted_model.mapToSource(index).row()
                  for index in grid_columns.selected_rows(section.grid_selection_model())]
        self.assertEqual((("material", "", False, False, section.ALL_ID, ""), [gold.mat_id]),
                         (shown(), [pane.material_model.assets[row].mat_id for row in chosen]),
                         "((tab, search, heart, Favorite filter, Filter menu, category), the tiles selected)")
        row = section.grid_selection_model().currentIndex().row()
        top = (row // max(1, int(grid.width() // grid.property("cellWidth")))) * grid.property("cellHeight")
        self.assertGreater(top, grid.height(), "premise: the tile is in view with the grid at its top")
        self.assertTrue(grid.property("contentY") <= top < grid.property("contentY") + grid.height(),
                        "the tile is not in view: it is at %s, the grid shows %s to %s" % (
                            top, grid.property("contentY"), grid.property("contentY") + grid.height()))
        before, self.said = narrowed(), []
        nodes.stamp_asset_id(unsaved, "not-in-this-library")
        rc_calls.show_in_library(unsaved)
        self.assertEqual((before, [messages.NOT_IN_OPEN_LIBRARY % "nm27_unsaved"]),
                         (shown(), [text for text, _details in self.said]),
                         "an id the library does not hold changed the pane, or was not told")

    def test_nm49_show_in_library_names_a_renderer_switched_off_and_leaves_the_pane(self):
        from amaze.core import grid_columns, renderers
        pane = test_support.fixture_pane(self)
        self.opened(types.SimpleNamespace(pane=pane))
        gold, node = self.gold(pane)
        node.setName("nm49_renamed", unique_name=True)    # the message names the library's material
        renderer, section = renderers.get(gold.renderer), pane.sections["material"]
        setattr(pane.prefs, renderer.switch, False)
        pane.refresh_filter()
        pane.choose_tab("code")
        rc_calls.show_in_library(node)
        self.assertEqual(
            (["\"gold\" is a %s material, and %s is switched off in Preferences. Switch it on to see "
              "its tile." % (renderer.label, renderer.label)], "code"),
            ([text for text, _details in self.said], pane.current_section), "(what was said; the tab shown)")
        self.said = []
        setattr(pane.prefs, renderer.switch, True)
        rc_calls.show_in_library(node)
        chosen = [pane.material_sorted_model.mapToSource(index).row()
                  for index in grid_columns.selected_rows(section.grid_selection_model())]
        self.assertEqual(([], "material", [gold.mat_id]),
                         (self.said, pane.current_section,
                          [pane.material_model.assets[row].mat_id for row in chosen]))

    def test_nm28_change_to_library_version_puts_the_librarys_material_in_the_nodes_place(self):
        pane = test_support.fixture_pane(self)
        self.opened(types.SimpleNamespace(pane=pane))
        gold, node = self.gold(pane)
        lopnet = hou.node("/stage").createNode("lopnet", "nm28")
        geo = hou.node("/obj").createNode("geo", "nm28_geo")
        for made in (lopnet, geo):
            self.addCleanup(test_support.drop_node, made)
        reference, _prim = material_actions.reference_into(
            pane.prefs, lopnet, gold, material_usd.usd_path(pane.prefs, gold.mat_id), wired=False)
        self.assertEqual([True, False, False],
                         [_offered("amazeChangeToLibrary", each)
                          for each in (node, reference, self.material("nm28_unsaved"))],
                         "offered on: (a material node, its Reference LOP, one never saved)")
        node.setPosition(hou.Vector2(4, 1))
        geo.parm("shop_materialpath").set(node.path())
        name, path = node.name(), node.path()
        hou.undos.clear()
        rc_calls.change_to_library(node)
        changed = hou.node(geo.parm("shop_materialpath").eval())
        self.assertEqual(
            ([(messages.CHANGE_TO_LIBRARY_ASK % name, messages.HELP_CHANGE_TO_LIBRARY, messages.BUTTONS_REPLACE)],
             (path, hou.Vector2(4, 1), gold.mat_id, False),
             ["Amaze: " + messages.NODE_CHANGED_TO_LIBRARY % name]),
            (self.asked, (changed.path(), changed.position(), changed.userData("assetlib_id"),
                          "changed_here" in self.inside(path)), self.bar),
            "(the question; the node's path, position, id, the scene's change kept; the status line)")
        hou.undos.performUndo()
        self.assertIn("changed_here", self.inside(path), "one undo did not put the old node back")

        library = lopnet.createNode("materiallibrary")
        library.parm("matnode1").set("")    # its entries name each material one by one
        _gold, held = self.gold(pane, context_node=library)
        library.parm("matpath1").set("/materials/renamed_here")
        entries = _entries(library)
        others = [self.gold(pane)[1], self.gold(pane)[1]]    # in /mat, another network
        paths = [held.path()] + [each.path() for each in others]
        for each in [held] + others:
            each.setSelected(True, clear_all_selected=each is held)
        rc_calls.change_to_library(held)    # its own network's selection: itself
        self.assertEqual((entries, ["/materials/renamed_here"], [False, True, True]),
                         (_entries(library), _material_prims(library),
                          ["changed_here" in self.inside(path) for path in paths]),
                         "(the library's entries, its materials, which nodes still hold the scene's change)")
        for each in others:
            each.setSelected(True, clear_all_selected=each is others[0])
        self.asked, self.bar = [], []
        rc_calls.change_to_library(others[1])
        self.assertEqual(([messages.CHANGE_TO_LIBRARY_ASK_MANY % 2], [False, False],
                          ["Amaze: " + messages.NODES_CHANGED_TO_LIBRARY % 2]),
                         ([text for text, _help, _buttons in self.asked],
                          ["changed_here" in self.inside(path) for path in paths[1:]], self.bar),
                         "(asked once for both, both changed, one status line)")


if __name__ == "__main__":
    unittest.main()
