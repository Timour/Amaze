"""Every text Amaze draws asks the one font definition, `helpers/fonts.py`, for its typeface."""
import os
import re
import sys
import unittest
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")   # the first QApplication picks the platform ▸p/first-app-picks-the-platform
from PySide6 import QtCore, QtGui, QtQml, QtQuick, QtWidgets

_app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])

import hou  # noqa: E402,F401
from amaze.helpers import fonts  # noqa: E402
from amaze.tests import test_support  # noqa: E402
from amaze.tests.test_qml_pane import drawn_below  # noqa: E402

INTERFACE, CODE = "DejaVu Serif", "DejaVu Sans Mono"    # families Houdini ships and Amaze never names
ICONS = "Phosphor"    # Houdini's icon font: each of its glyphs is a picture


def written_in(thing) -> str:
    """The QML file `thing` is made from and the Amaze file it is used in."""
    context, files = QtQml.qmlContext(thing), []
    while context is not None:
        files.append(context.baseUrl().toString())
        context = context.parentContext()
    amaze = next((os.path.basename(name) for name in files if "/amaze/ui/" in name), "?")
    own = os.path.basename(files[0]) if files else "?"
    return own if own == amaze else "%s in %s" % (own, amaze)


def asked(top) -> set:
    """(type, family, QML file, text) of every item with a font from `top` on, and every measure."""
    items = [top] + drawn_below(top)
    measures = [part for item in items for part in item.findChildren(
        QtCore.QObject, options=QtCore.Qt.FindChildOption.FindDirectChildrenOnly)
        if not isinstance(part, QtQuick.QQuickItem)]    # a FontMetrics or TextMetrics: no item, but a font
    found = set()
    for thing in items + measures:
        font = thing.property("font")
        if isinstance(font, QtGui.QFont) and not font.family().startswith(ICONS):
            kind = re.sub(r"(_QML(TYPE)?_\d+)+$", "", thing.metaObject().className())
            text = str(thing.property("text") or "").strip().replace("\n", " ")[:30]
            found.add((kind, font.family(), written_in(thing), text))
    return found


def others(read, *families) -> str:
    """A line per type, family and QML file in `read` that asks for none of `families`, with a text."""
    lines = {}
    for kind, family, file, text in sorted(set().union(*read.values())):
        picture = kind == "Button" and file.startswith("ButtonStrip.qml") and not text
        if family not in families and not picture:    # Houdini's strip button with an icon and no text
            lines["%-24s asks %-24s %s" % (kind, family, file)] = text
    return "\n".join("%-100s %s" % line for line in lines.items())


def opened(popup) -> set:
    """What a pop-up asks for while open: its items hang from their own top item."""
    QtCore.QMetaObject.invokeMethod(popup, "open")    # its rows are made at once; off screen, an event closes it
    top = popup.property("contentItem")
    while top.parentItem() is not None:
        top = top.parentItem()
    found = asked(top)
    QtCore.QMetaObject.invokeMethod(popup, "close")
    QtWidgets.QApplication.processEvents()
    return found


def made(things, kind: str) -> list:
    """The QML parts of `kind` under `things`; the caller keeps `things`, or PySide drops them."""
    return list(dict.fromkeys(part for thing in things for part in thing.findChildren(QtCore.QObject)
                              if part.metaObject().className().startswith(kind + "_QML")))


class EveryTextAsksTheDefinition(unittest.TestCase):

    def test_qm33_every_text_of_the_pane_and_its_windows_follows_the_font_definition(self):
        from amaze.pane import asks
        for name, family in (("INTERFACE_FAMILY", INTERFACE), ("CODE_FAMILY", CODE)):
            patch = mock.patch.object(fonts, name, family)
            patch.start()
            self.addCleanup(patch.stop)
        panel = test_support.fixture_qml_pane(self)
        panel.setAttribute(QtCore.Qt.WidgetAttribute.WA_DontShowOnScreen, False)
        panel.resize(1200, 700)
        panel.show()
        state, root = panel.state, panel.view.rootObject()
        scene, read = panel.view.quickWindow().contentItem(), {}

        def frame() -> None:
            QtWidgets.QApplication.processEvents()
            panel.view.grabFramebuffer()    # a frame lays the tiles and rows out

        for index in range(len(state.tabs)):
            state.chooseTab(index)
            for mode, side in (("grid", "info"), ("list", "comments")):
                state.setViewMode(mode)
                frame()
                state.clickTile(0, 0)    # a selection gives Comments and Info something to show
                state.showInSidePane(side)
                frame()
                read["%s, %s, %s" % (state.tabs[index]["label"], mode, side)] = asked(scene)
        self.assertEqual(10, len(read), "premise: five sections, each as a grid and as a list")
        listed = {key[2] for rows in read.values() for key in rows}
        for drawn in ("Tile.qml", "RowsTable.qml", "SectionTabs.qml", "HeaderBand.qml", "CommentsPane.qml"):
            self.assertTrue([name for name in listed if drawn in name], "premise: no text of %s was read" % drawn)

        QtCore.QMetaObject.invokeMethod(
            root, "openMenu", QtCore.Qt.ConnectionType.DirectConnection,
            QtCore.Q_ARG("QVariant", [{"key": "a", "text": "Import", "enabled": True, "glyph": "upload_simple"},
                                      {"key": "b", "text": "Convert", "enabled": True, "rows": [
                                          {"key": "b.0", "text": "Octane", "enabled": True}]}]),
            QtCore.Q_ARG("QVariant", None), QtCore.Q_ARG("QVariant", QtCore.QPointF(100, 100)))
        menu = made([root], "AmazeMenu")[0]
        read["menu"], read["submenu"] = opened(menu), opened(made([menu], "MenuFrame")[0])
        tip = made([root], "AmazeToolTip")[0]
        tip.setProperty("title", "Favourite")
        tip.setProperty("text", "Marks the tile")
        read["tooltip"] = opened(tip)
        for name, sample in (("menu", "Import"), ("submenu", "Octane"), ("tooltip", "Marks the tile")):
            self.assertIn(sample, {row[-1] for row in read[name]}, "premise: the %s was not read open" % name)

        test_support.load_code_field()
        state.chooseTab(0)
        frame()
        questions = {
            "Name": lambda: state.ask_name("Rename", "Wood", lambda _name: None),
            "Format": lambda: state.ask_format("Format", [("a", "Alpha"), ("b", "Beta")], "a", lambda _key: None),
            "Versions": lambda: state.open_versions("Wood", [{"n": 1}, {"n": 2}], 1, lambda _number: None),
            "Save": lambda: state.open_save(asks.SaveQuestion(
                categories=[("w", "Wood"), ("m", "Metal")], current="w", name="Oak", name_enabled=True,
                sections=[("material", "Material"), ("node", "Node")], section="material",
                categories_for={"material": [("w", "Wood"), ("m", "Metal")], "node": []}, language="vex",
                language_sections=("code",)), lambda _answer: None),
            "Code": lambda: state.open_code(asks.CodeQuestion(
                categories=[("w", "Wood")], name="Snippet", language="Code", category="w", code="int a = 1;\n",
                versions_on=False), lambda _answer: None),
            "Customize": lambda: panel.pane.assets.edit_tile_icon(
                panel.pane.material_model, None, [panel.pane.material_model.index(0, 0)]),
        }
        for name, ask in questions.items():
            before = set(QtGui.QGuiApplication.topLevelWindows())
            ask()
            window = next(shown for shown in QtGui.QGuiApplication.topLevelWindows()
                          if shown not in before and isinstance(shown, QtQuick.QQuickView))
            QtWidgets.QApplication.processEvents()
            window.grabWindow()
            read[name] = asked(window.contentItem())
            self.assertTrue(read[name], "premise: no text of the %s window was read" % name)
            for box in made([window.rootObject()], "MenuBox")[:1]:
                read[name + ", its drop-down"] = opened(made([box], "QQuickPopup")[0])
            window.close()
        self.assertIn("Beta", {row[-1] for row in read["Format, its drop-down"]},
                      "premise: the drop-down was not read open")
        strangers = others(read, INTERFACE, CODE)
        self.assertFalse(strangers, "texts that name a typeface or take Qt's default:\n" + strangers)
        coded = {(family == CODE, "CodeField.qml" in file) for _kind, family, file, text
                 in set().union(*read.values()) if text}
        self.assertEqual({(True, True), (False, False)}, coded,
                         "(asks for the code family, is in the code field): the code's text and line numbers only")

    def test_qm34_every_text_of_preferences_asks_for_the_interface_family_as_houdinis_parts_in_it(self):
        panel, read = test_support.fixture_qml_pane(self), {}
        panel.state.show_prefs()
        window = panel.state._prefs_window
        self.addCleanup(window.close)
        listed = made([window.rootObject()], "PrefRoot")[0].property("pageModel").toVariant()
        pages = [row["url"].fileName()[:-len("Page.qml")] for row in listed]    # every page the window lists
        self.assertLess({"Library", "About"}, set(pages), "premise: the window's list of pages was not read")
        for name in pages:
            window.setPageName(name)
            loaded = test_support.pump_until(lambda name=name: any(    # a page loads over several frames
                item.property("item") is not None and item.property("source").fileName() == name + "Page.qml"
                for item in drawn_below(window.contentItem())
                if item.metaObject().className().startswith("QQuickLoader_QML")))
            self.assertTrue(loaded, "premise: the %s page did not load" % name)
            window.grabWindow()
            read[name] = asked(window.contentItem())
            if name == "Library":    # the page with the two dialogs, and with drop-downs
                items = drawn_below(window.contentItem())
                for kind in ("ManageLibrariesDialog", "UserNameDialog"):
                    read[kind] = opened(made(items, kind)[0])
                read["a drop-down"] = opened(made([made(items, "MenuBox")[0]], "QQuickPopup")[0])
        strangers = others(read, fonts.INTERFACE_FAMILY)    # Houdini's parts in it write their own, and cannot follow
        self.assertFalse(strangers, "texts in another family than the definition's interface family:\n" + strangers)

    def test_qm35_the_definition_names_the_families_houdini_names_and_ships(self):
        from hutil.qt.common import qmlviews
        engine = QtQml.QQmlEngine()
        engine.addImportPath(qmlviews.BASE_URL.toString() if qmlviews.USE_QML_RESOURCE
                             else qmlviews.BASE_URL.toLocalFile())
        component = QtQml.QQmlComponent(engine)
        component.setData(b"import QtQuick\nimport houdini.ui\nQtObject {\n"
                          b"property string written: Typography.defaultFamily\n"
                          b"property string code: Typography.monospaceFamily\n}", QtCore.QUrl())
        houdini = component.create()
        self.assertIsNotNone(houdini, [error.toString() for error in component.errors()])
        self.assertEqual((houdini.property("written"), houdini.property("code")),
                         (fonts.INTERFACE_FAMILY, fonts.CODE_FAMILY),
                         "(the family Houdini's parts write, its code family) against the definition's")
        if sys.platform.startswith("linux"):    # Houdini's Qt there knows Houdini's font folder alone
            self.assertEqual(set(), {fonts.INTERFACE_FAMILY, fonts.CODE_FAMILY}
                             - set(QtGui.QFontDatabase.families()), "families Houdini does not ship")

    def test_qm36_the_painted_code_tile_and_the_drag_tag_ask_the_definition(self):
        from amaze.core import code_library
        from amaze.helpers import ui_helpers
        code = "float wide = 1.0;\nil"
        usual = code_library.paint_code_preview(code), ui_helpers.name_tag_pixmap("Willow").toImage()
        with mock.patch.object(fonts, "CODE_FAMILY", INTERFACE), \
                mock.patch.object(fonts, "INTERFACE_FAMILY", CODE):
            other = code_library.paint_code_preview(code), ui_helpers.name_tag_pixmap("Willow").toImage()
        self.assertEqual((usual[0], usual[1]), (code_library.paint_code_preview(code),
                                                ui_helpers.name_tag_pixmap("Willow").toImage()),
                         "premise: the same code and name paint the same picture twice")
        self.assertEqual((False, False), (usual[0] == other[0], usual[1] == other[1]),
                         "(the code tile, the drag's name tag) painted alike in another family")


if __name__ == "__main__":
    unittest.main()
