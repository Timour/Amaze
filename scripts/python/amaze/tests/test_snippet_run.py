"""Snippet run: one test per requirement in docs/requirements/snippet-run.md."""

import os
import sys
import types
import unittest
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6 import QtCore, QtGui, QtWidgets  # noqa: E402

_app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])

from amaze import messages  # noqa: E402
from amaze.helpers import hostos  # noqa: E402
from amaze.tests import test_support  # noqa: E402

try:    # without Houdini every test here skips
    import hou
    from amaze.actions import code as code_actions
    from amaze.core import debug
    from amaze.pane import drop_placement, loading
    from amaze.render import nodes as render_nodes
    from amaze.sections import code as code_section
    REFUSE = debug.refuse    # the real one: `_Snippets` puts a list in its place
except ImportError:
    hou = None

KEYS = QtCore.Qt.KeyboardModifier
SHELF_KEYS = {"pane", "viewport", "panename", "toolname", "shiftclick", "ctrlclick", "altclick",
              "cmdclick", "requestnew", "branch", "autoplace", "inputs", "inputnodename",
              "outputindex", "outputs", "outputnodename", "inputindex"}    # ▸r/shelf-kwargs


@unittest.skipUnless(hou, "Houdini is not loaded")
class _Snippets(unittest.TestCase):
    """A SOP network with two wrangles, and the Code section over one snippet."""

    def setUp(self):
        self.geo = hou.node("/obj").createNode("geo", "cd_geo")
        self.addCleanup(test_support.drop_node, self.geo)
        self.wrangle, self.other = (self.geo.createNode("attribwrangle") for _ in range(2))
        self.addCleanup(hou.undos.clear)
        self.refused = []
        patcher = mock.patch.object(debug, "refuse", lambda reason, **k: self.refused.append(reason))
        patcher.start()
        self.addCleanup(patcher.stop)

    def section(self, code: str, language: str = "VEX"):
        """The Code section over one snippet, and the index a drop or a double-click gives it."""
        snippet = types.SimpleNamespace(code=code, name="cd snippet", renderer=language, mat_id="cd-id")
        self.marks, self.drawn = [], []    # each running mark as set; what waits for the tile to be drawn
        model = types.SimpleNamespace(assets=[snippet], running=lambda: (self.marks or [""])[-1],
                                      set_running=self.marks.append)
        pane = types.SimpleNamespace(
            code_model=model, code_category_model=object(), prefs=types.SimpleNamespace(),
            ui=types.SimpleNamespace(after_drawn=self.drawn.append),
            code_sorted_model=types.SimpleNamespace(mapToSource=lambda index: index))
        pane.drop_placement = drop_placement.DropPlacement(pane)
        index = types.SimpleNamespace(isValid=lambda: True, row=lambda: 0)
        return code_section.CodeSection(pane), index

    def click_run(self, code: str, held=KEYS.NoModifier) -> None:
        """Run clicked on a Python snippet with `held` keys down, let go before the run starts."""
        section, index = self.section(code, "Python")
        with mock.patch.object(QtGui.QGuiApplication, "keyboardModifiers", return_value=held):
            section.menu_run([index], index)
        self.drawn.pop()()

    @staticmethod
    def values(node) -> dict:
        return {parm.name(): parm.eval() for parm in node.parms()}


class RunTest(_Snippets):

    def test_cd01_a_failing_snippet_shows_its_last_line_and_its_changes_are_one_undo_step(self):
        ran = ("Run cd snippet",)    # a snippet that does not compile changes nothing: no undo step
        for ending, said, steps in (("1 / 0", "ZeroDivisionError: division by zero", ran),
                                    ("raise SystemExit(3)", "SystemExit: 3", ran),
                                    ("def:", "line 3: invalid syntax", ())):
            with self.subTest(ending):
                hou.undos.clear()
                del self.refused[:]
                code = "for name in ('cd01_a', 'cd01_b'):\n    hou.node('/obj').createNode('null', name)\n"
                self.click_run(code + ending)
                shown = [messages.SNIPPET_RUN_FAILED % ("cd snippet", said)]    # on the status line
                self.assertEqual((shown, ["cd-id", ""]), (self.refused, self.marks))
                self.assertEqual(steps, hou.undos.undoLabels())
                for _step in steps:
                    hou.undos.performUndo()
                self.assertEqual((None, None), (hou.node("/obj/cd01_a"), hou.node("/obj/cd01_b")))

    def test_cd20_run_gives_the_snippet_a_shelf_clicks_kwargs_as_one_named_undo_step(self):
        probe = types.ModuleType("_amaze_cd20")
        self.addCleanup(sys.modules.pop, probe.__name__, None)
        sys.modules[probe.__name__] = probe
        hou.undos.clear()
        code = "import sys\nsys.modules['_amaze_cd20'].seen = dict(kwargs)\nhou.node('/obj/cd_geo').setComment('ran')"
        self.click_run(code, KEYS.ShiftModifier)
        self.assertEqual((["cd-id", ""], []), (self.marks, self.refused))    # marked running, then not
        self.assertEqual(SHELF_KEYS, set(probe.seen))
        self.assertEqual(("cd snippet", True), (probe.seen["toolname"], probe.seen["shiftclick"]))
        self.assertEqual(("Run cd snippet",), hou.undos.undoLabels())
        for held, mac, swapped, flags in ((KEYS.ControlModifier, False, True, {"ctrlclick"}),
                                          (KEYS.ControlModifier, True, True, {"cmdclick"}),
                                          (KEYS.MetaModifier, True, True, {"ctrlclick"}),
                                          (KEYS.MetaModifier, True, False, {"cmdclick"})):
            with mock.patch.object(hostos, "is_macos", return_value=mac), \
                    mock.patch.object(QtCore.QCoreApplication, "testAttribute", return_value=not swapped):
                given = code_actions.shelf_kwargs("cd20", held)
            self.assertEqual(flags, {key for key in ("ctrlclick", "cmdclick") if given[key]})

    def test_cd21_only_a_python_snippet_runs(self):
        for language in ("VEX", "OpenCL", "Code", ""):
            with self.subTest(language):
                problem = code_actions.run("cd21", "hou.node('/obj/cd_geo').setComment('ran')", language)
                self.assertEqual(messages.SNIPPET_NOT_PYTHON % ("cd21", language or "Code"), problem)
                self.assertEqual("", self.geo.comment(), "a snippet in another language ran")


class SetTest(_Snippets):

    def test_cd02_setting_a_snippet_changes_only_the_code_parameter_as_one_undo_step(self):
        section, index = self.section("@Cd = 0.5;")
        before, other = self.values(self.wrangle), self.values(self.other)
        hou.undos.clear()
        self.assertTrue(section.drop_code_at_release(index, self.wrangle))
        after = self.values(self.wrangle)
        self.assertEqual({"snippet": "@Cd = 0.5;"},
                         {name: value for name, value in after.items() if before[name] != value})
        self.assertEqual((other, ("Amaze Apply Code Snippet",)), (self.values(self.other), hou.undos.undoLabels()))
        self.wrangle.parm("snippet").lock(True)
        with self.assertRaises(hou.PermissionError) as locked:
            self.wrangle.parm("snippet").set("@P = 0;")
        section, index = self.section("@P = 0;")
        placement, click = section.pane.drop_placement, loading.Loading(section.pane)
        section.pane.sections = {"code": section}
        nodes = set(self.geo.children())
        with mock.patch.object(placement, "tile_index", lambda *_a: index), \
                mock.patch.object(placement, "node_under_cursor", lambda *_a: self.wrangle), \
                mock.patch.object(click, "_visible_selected_nodes", lambda: [self.wrangle]), \
                mock.patch.object(render_nodes.NodeHandler, "shown_networks", lambda: [self.geo]):
            for how, act in (("drop", lambda: placement.release("code", "cd-id")),
                             ("double-click", lambda: click.click_on_row(section, index))):
                with self.subTest(how):
                    del self.refused[:]
                    act()
                    self.assertEqual(nodes, set(self.geo.children()), "a node was made instead")
                    self.assertEqual([str(locked.exception)], self.refused)
        self.assertEqual("@Cd = 0.5;", self.wrangle.parm("snippet").eval())

    def test_cd22_a_snippet_replaces_a_nodes_code_or_makes_a_node_for_its_language(self):
        saved = "  // kept as saved\n@Cd = {1, 0, 0};\n\n"
        self.wrangle.parm("snippet").set("@P = 0;")
        section, index = self.section(saved)
        with mock.patch.object(hou, "ui", create=True) as asked:
            self.assertTrue(section.drop_code_at_release(index, self.wrangle))
        self.assertEqual((saved, []), (self.wrangle.parm("snippet").eval(), asked.mock_calls))
        objects = set(hou.node("/obj").children())
        self.assertFalse(section.create_code_node_in(index, hou.node("/obj")))
        self.assertEqual(objects, set(hou.node("/obj").children()))
        click = loading.Loading(section.pane)    # a double-click with one node selected
        rule = types.SimpleNamespace(click_on_node="drop_code_at_release", click_resolve="",
                                     on_space="create_code_node_in")
        said = []
        shown = types.SimpleNamespace(status=said.append, dialog=said.append)
        for network, made_there in ((self.geo, True), (hou.node("/obj"), False)):
            with mock.patch.object(debug, "refuse", REFUSE), mock.patch.object(debug, "_ui", shown), \
                    mock.patch.object(click, "_visible_selected_nodes", lambda: [self.geo.createNode("box")]), \
                    mock.patch.object(render_nodes.NodeHandler, "shown_networks", lambda network=network: [network]):
                del said[:]
                self.assertEqual(made_there, click._apply_click_rule(section, rule, index))
            self.assertEqual(not made_there, bool(said), "a refusal shown though the node was made")
        from amaze.helpers import helpers
        networks = {"Lop": hou.node("/stage").createNode("lopnet", "cd_lopnet"),
                    "Cop": hou.node("/obj").createNode("copnet"), "Top": hou.node("/obj").createNode("topnet")}
        for network in networks.values():
            self.addCleanup(test_support.drop_node, network)
        networks["Sop"] = self.geo
        holders = (    # language, network kind, the node made there, the parameter that holds the code
            ("VEX", "Sop", "attribwrangle", "snippet"), ("VEX", "Lop", "attribwrangle", "snippet"),
            ("VEX", "Cop", "wrangle", "vexsnippet"),
            ("OpenCL", "Sop", "opencl", "kernelcode"), ("OpenCL", "Cop", "opencl", "kernelcode"),
            ("Python", "Sop", "python", "python"), ("Python", "Lop", "pythonscript", "python"),
            ("Python", "Top", "pythonscript", "script"))
        for language, kind, type_name, parm_name in holders:
            with self.subTest(language=language, kind=kind):
                section, index = self.section(saved, language)
                before = set(networks[kind].children())
                self.assertTrue(section.create_code_node_in(index, networks[kind]))
                made, = set(networks[kind].children()) - before
                parm = helpers.find_code_parm(made)
                self.assertEqual((type_name, parm_name, language, saved), (
                    made.type().name(), parm.name(), helpers.code_parm_language(parm), parm.eval()))
        self.assertEqual(    # every pair the section lists was made above
            {(language.lower(), kind): made for language, kind, made, _parm in holders},
            {(language, kind): made for language, kinds in section.CODE_HOLDER_NODE_TYPES.items()
             for kind, made in kinds.items()})


if __name__ == "__main__":
    unittest.main()
