"""The Amaze pane builds on the main thread and Qt deletes all of it when it closes."""
import os
import re
import tempfile
import time
import unittest
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")   # the first QApplication picks the platform ▸p/first-app-picks-the-platform
from PySide6 import QtCore, QtGui, QtQuick, QtTest, QtWidgets
import shiboken6

_app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])

import hou  # noqa: E402,F401
from amaze.core import grid_columns, matx_sources  # noqa: E402
from amaze.pane import pane as pane_mod  # noqa: E402
from amaze.qml import pane as qml_pane  # noqa: E402
from amaze.tests import test_support  # noqa: E402

REQUEST = matx_sources._request    # the real one: a fixture pane's tests block it

class _Listing(matx_sources.MatxSource):
    """An online source whose listing is one request to `url`."""

    name = "Listing"

    def __init__(self, url: str) -> None:
        self.url = url

    def list_materials(self, search="", offset=0, limit=60):
        matx_sources.get_text(self.url)
        return []


def drawn_below(item) -> list:
    """Every item drawn under `item`, a view's delegates included, which are not its QObject children."""
    found, left = [], list(item.childItems())
    while left:
        found.append(left.pop())
        left.extend(found[-1].childItems())
    return found


def show_as_a_window(panel) -> None:
    """The fixture pane as a real off-screen window: Qt activates it, a menu can open over it."""
    panel.hide()
    panel.setAttribute(QtCore.Qt.WidgetAttribute.WA_DontShowOnScreen, False)
    panel.show()
    QtWidgets.QApplication.processEvents()    # the platform's activation is a posted event


def list_in_a_window(panel) -> tuple:
    """The pane in list mode as a laid-out window: the list's heading row and its rows."""
    panel.state.setViewMode("list")    # the heading row is a view of its own over the rows
    panel.resize(840, 420)
    show_as_a_window(panel)
    panel.view.grabFramebuffer()    # a frame lays the list out
    return tuple(next(item for item in drawn_below(panel.view.rootObject())
                      if name in item.metaObject().className() and item.isVisible())
                 for name in ("HeaderView", "QQuickTableView"))


def drag_sideways(panel, item, x, by, held=lambda: None, y=None) -> tuple:
    """A press at `x` on `item`, moved `by` px, released: where, and `held()` before the release."""
    handle, button = panel.window().windowHandle(), QtCore.Qt.MouseButton.LeftButton
    none, y = QtCore.Qt.KeyboardModifier.NoModifier, item.height() / 2 if y is None else y
    at = handle.mapFromGlobal(panel.view.mapToGlobal(item.mapToScene(QtCore.QPointF(x, y)).toPoint()))
    QtTest.QTest.mouseMove(handle, at)
    QtTest.QTest.mousePress(handle, button, none, at)
    for moved in ([*range(4, abs(by), 4), abs(by)] if by else []):    # 4 px a step, then the rest
        QtTest.QTest.mouseMove(handle, at + QtCore.QPoint(moved if by > 0 else -moved, 0))
        QtWidgets.QApplication.processEvents()
    seen = held()
    QtTest.QTest.mouseRelease(handle, button, none, at + QtCore.QPoint(by, 0))
    return at, seen


class TheQmlPaneOpensAndCloses(unittest.TestCase):

    def test_qm15_qt_deletes_the_pane_and_its_engine_on_the_main_thread(self):
        panel = test_support.fixture_qml_pane(self)
        self.assertIsNotNone(panel.view.rootObject(), "the pane's QML did not load")

        online = panel.pane.matx_online_model
        host = test_support.HangingHost(self, REQUEST)
        online._sources = [_Listing(host.url)]
        online.reload(force=True)    # the pane is closed during this listing
        listing = online._workers[-1]
        self.assertTrue(test_support.pump_until(lambda: host.reached))
        parts = (panel, panel.view, panel.state, panel.pane, online, panel.pane.matx_source_model)
        main = QtWidgets.QApplication.instance().thread()
        self.assertTrue(all(part.thread() == main for part in parts), "a part lives off the main thread")
        panel.close()
        panel.deleteLater()
        QtCore.QCoreApplication.sendPostedEvents(None, QtCore.QEvent.Type.DeferredDelete)    # Qt's own loop, no collector
        self.assertTrue(test_support.pump_until(listing.isFinished, 2.0),
                        "the online listing ran on after its pane closed")
        self.assertEqual([False] * len(parts), [shiboken6.isValid(part) for part in parts],
                         "the pane, its QML view, its state, its engine or its online models outlived the close")

    def test_qm45_no_top_part_of_the_pane_or_a_window_is_a_control(self):
        panel = test_support.fixture_qml_pane(self)
        panel.state.show_prefs()
        panel.state.ask_name("Rename", "Wood", lambda _name: None)
        windows = [window for window in QtGui.QGuiApplication.topLevelWindows()
                   if isinstance(window, QtQuick.QQuickView)]
        tops = {type(window).__name__: window.rootObject() for window in windows}
        self.assertLessEqual({"AmazePrefsWindow", "NameWindow"}, set(tops), "premise: a window did not open")
        tops["the pane"] = panel.view.rootObject()
        for window in windows:
            self.addCleanup(window.close)
        self.assertEqual([], [name for name, top in tops.items() if top.inherits("QQuickControl")],
                         "Qt crashes on macOS as it deletes these with accessibility on")

    def test_qm25_the_progress_bar_is_amazes_own_and_fills_by_the_share_done(self):
        panel = test_support.fixture_qml_pane(self)
        panel.pane._work_going(pane_mod.RENDERS, 1, 4)
        QtWidgets.QApplication.processEvents()
        bar = panel.view.rootObject().findChild(QtCore.QObject, "progressBar")
        self.assertIsNotNone(bar, "the pane has no progress bar of Amaze's own")
        fill = bar.findChild(QtCore.QObject, "progressFill")
        houdinis = re.compile(r"^\s*(ProgressBar|BusyIndicator|Dial)\s*\{", re.MULTILINE)    # they need Qt's Basic style
        using = [name for folder, _dirs, names in os.walk(os.path.dirname(qml_pane.PANE_QML) + "/..")
                 for name in names if name.endswith(".qml")
                 and houdinis.search(open(os.path.join(folder, name), encoding="utf-8").read())]
        self.assertEqual((True, (6, 0, 1, 4, 0), bar.width() / 4, []),
                         (bar.isVisible(), (bar.height(), bar.property("radius"), fill.y(), fill.height(),
                                            fill.property("radius")), fill.width(), using),
                         "(shown, QML S03b's track height and radius with the fill's inset, height and radius, a "
                         "quarter filled, QML files using a Houdini control that loads Qt's Basic style plugin)")

    def test_tp46_a_tile_that_renders_shows_a_turning_ring_and_a_waiting_one_a_pulsing_ring(self):
        from amaze import amazetheme
        from amaze.core import renders
        self.addCleanup(renders.tiles.tell, renders.HUSK, ())
        panel = test_support.fixture_qml_pane(self)
        state, root = panel.state, panel.view.rootObject()
        state.tileSize = amazetheme.TILE_DRAWN_SIZE
        QtWidgets.QApplication.processEvents()

        def tiles() -> list:
            return [next(item for item in drawn_below(root) if item.metaObject().className().startswith("Tile_")
                         and item.property("index") == row) for row in (1, 2, 3)]    # each has a picture file

        def spokes(tile) -> list:
            return sorted((item for item in drawn_below(tile) if item.objectName() == "spoke"),
                          key=lambda spoke: spoke.property("index"))

        def colours(row) -> list:
            return [spoke.property("color").name() for spoke in spokes(tiles()[row])]

        def pictures() -> list:
            return [any("Image" in item.metaObject().className() and item.property("source").toString()
                        == tile.property("pictureUrl") for item in drawn_below(tile)) for tile in tiles()]
        rest = (state._busy_clock.isActive(), pictures(), [len(spokes(tile)) for tile in tiles()])
        model = state.gridModel
        renders.tiles.tell(renders.HUSK, [model.index(row, 0).data(model.sourceModel().IdRole) for row in (1, 2)])
        busy = (state._busy_clock.isActive(), pictures(), [len(spokes(tile)) for tile in tiles()])
        ring = spokes(tiles()[0])[0].parentItem()
        top = spokes(tiles()[0])[0]
        at = ring.mapToItem(tiles()[0], 0, 0)
        drawn = [round(value, 3) for value in (at.x(), at.y(), ring.width(), ring.height(), top.x(), top.y(),
                                               top.width(), top.height())]
        state._busy_clock.stop()    # its steps are taken here by hand
        state.busyStep = 0
        turns, pulses = [], []
        for _step in range(26):    # 2 seconds of the clock
            turns.append(colours(0))
            pulses.append(colours(1))
            state._busy_clock.timeout.emit()
        fade = ["#%02x%02x%02x" % ((round(255 - (255 - 32) * k / 13),) * 3) for k in range(13)]
        renders.tiles.tell(renders.HUSK, ())
        QtCore.QCoreApplication.sendPostedEvents(None, QtCore.QEvent.Type.DeferredDelete)
        self.assertEqual(((False, [True] * 3, [0, 0, 0]), (True, [False, False, True], [13, 13, 0])), (rest, busy),
                         "(the clock runs, each tile shows its picture, its spokes) at rest and while two render")
        self.assertEqual(rest, (state._busy_clock.isActive(), pictures(), [len(spokes(tile)) for tile in tiles()]))
        self.assertEqual([46, 46, 45, 45, 21.427, 0, 2.146, 9.729], drawn, "the ring's box, its first spoke")
        self.assertEqual([fade[-(step // 2):] + fade[:-(step // 2)] if step > 1 else fade for step in range(26)],
                         turns, "the bright spoke moves one spoke clockwise every second step")
        self.assertEqual([1] * 26, [len(set(pulse)) for pulse in pulses], "a waiting ring has one colour")
        self.assertEqual(("#202020", "#ffffff", pulses[1:13]), (pulses[0][0], pulses[13][0], pulses[:13:-1]))
        self.assertEqual(77, state._busy_clock.interval(), "13 steps a second")

    def test_qm42_the_strip_says_what_the_work_is_and_offers_stop_where_it_can_stop(self):
        panel = test_support.fixture_qml_pane(self)
        pane, drawn = panel.pane, panel.view.rootObject().findChildren(QtQuick.QQuickItem)
        label = next(item for item in drawn if item.objectName() == "work")
        refresh, stop, maximize = (next(item for item in drawn if item.property("node") == node)
                                   for node in ("btn_refresh", "btn_stop", "btn_image_view"))
        pane.choose_tab("file")
        test_support.listed(pane.file_files_model)
        test_support.pump_until(lambda: not panel.state.progressShown)

        def shown() -> tuple:
            QtWidgets.QApplication.processEvents()
            return (label.isVisible(), refresh.isVisible(), stop.isVisible(), label.property("text"),
                    maximize.isVisible(), label.x() + label.width())
        self.assertEqual((False, True, False, "", True), shown()[:5], "at rest")
        stops = {}
        for kind in pane_mod.WORK_KINDS:
            with self.subTest(kind.text):
                self.assertTrue(0 < len(kind.text) <= 30, len(kind.text))
                pane._work_going(kind, 1, 4)
                self.addCleanup(pane._work_ended, kind)
                stops[kind] = shown()[2]    # QML S05: beside Stop no other button, the text ends at 810
                self.assertEqual((True, not stops[kind], stops[kind], kind.text, not stops[kind],
                                  810 if stops[kind] else 784), shown())
                pane._work_ended(kind)
        self.assertEqual([pane_mod.IMPORTS, pane_mod.RENDERS, pane_mod.FILE_PICTURES, pane_mod.LISTING],
                         [kind for kind, offered in stops.items() if offered])
        self.assertEqual(len(pane_mod.WORK_KINDS), len({kind.text for kind in pane_mod.WORK_KINDS}))
        pane.choose_tab("material")    # no image button and no Refresh
        pane._work_going(pane_mod.USD_FILES, 1, 4)    # no Stop either: the text ends where QML S03C draws it
        self.assertEqual((True, False, False, pane_mod.USD_FILES.text, False, 832), shown())
        pane._work_ended(pane_mod.USD_FILES)
        pane._work_going(pane_mod.RENDERS, 1, 4)    # beside Stop the label ends where S03 draws it
        with mock.patch.object(pane, "cancel_work") as cancelled:
            at = stop.mapToScene(QtCore.QPointF(stop.width() / 2, stop.height() / 2)).toPoint()
            QtTest.QTest.mouseClick(panel.view, QtCore.Qt.MouseButton.LeftButton,
                                    QtCore.Qt.KeyboardModifier.NoModifier, at)
        self.assertEqual((840, (810, 6.5, 15, 12, "#a6a6a6"), (814, 3, 24, 24), 1, (True, False, True)), (
            stop.parentItem().width(), (label.x() + label.width(), label.y(), label.height(),
                                        label.property("font").pixelSize(), label.property("color").name()),
            (stop.x(), stop.y(), stop.width(), stop.height()), cancelled.call_count, shown()[:3]))
        tabs = next(item for item in drawn if item.metaObject().className().startswith("SectionTabs"))
        for width in range(840, 200, -20):
            panel.resize(width, 420)
            shown()
            ends = tabs.x() + tabs.property("implicitWidth")
            for item in (label, stop):
                self.assertTrue(not item.isVisible() or item.x() >= ends, "over a tab at %d" % width)
        self.assertEqual((False, False, False), shown()[:3], "premise: the last width has no room")

    def test_qm44_an_empty_grid_and_a_tabs_name_are_placed_as_their_frames_draw_them(self):
        panel = test_support.fixture_qml_pane(self)
        drawn = drawn_below(panel.view.rootObject())
        tabs, block = (next(item for item in drawn if item.metaObject().className().startswith(kind))
                       for kind in ("SectionTabs", "EmptyState"))
        names = sorted((item.mapToScene(QtCore.QPointF(0, 0)).x(), item.x()) for item in drawn_below(tabs)
                       if item.metaObject().className().startswith("AmazeText"))
        self.assertEqual([15, 17, 17, 17, 12], [at for _scene, at in names],
                         "each name after its icon: S01's icon widths 13, 15, 15, 15, 10 and its 2 px")
        panel.state.typeSearch("no-such-name-anywhere")
        test_support.pump_until(lambda: panel.state.emptyHeadline != "")
        seen = []
        for width in (1100, 500):    # a grid wider than E06's block, then a narrower one
            panel.resize(width, 420)
            QtWidgets.QApplication.processEvents()
            area, parts = block.parentItem().width(), [part for part in block.childItems() if part.isVisible()]
            seen.append((area > 468, block.width() if area > 468 else area - block.width(),
                         2 * block.x() + block.width() - area,
                         [below.y() - (above.y() + above.height()) for above, below in zip(parts, parts[1:])]))
        self.assertEqual([(True, 420, 0, [10, 10]), (False, 48, 0, [10, 10])], seen,
                         "wide: E06's block and gaps, in the middle; narrow: 24 px to each side")

    def test_qm16_qt_acts_once_on_a_click_on_a_sidebar_row(self):
        panel = test_support.fixture_qml_pane(self)
        tree = next(item for item in panel.view.rootObject().findChildren(QtQuick.QQuickItem)
                    if item.metaObject().className().startswith("SidebarTree"))
        taps = []    # the tree's drag scrolling each time Qt's own tap handler reports the release
        tree.findChild(QtCore.QObject, "tableViewTapHandler").singleTapped.connect(
            lambda *_point: taps.append(tree.property("interactive")))
        at = tree.mapToScene(QtCore.QPointF(tree.width() - 30, 1.5 * 20)).toPoint()    # the second row
        QtTest.QTest.mouseClick(panel.view, QtCore.Qt.MouseButton.LeftButton,
                                QtCore.Qt.KeyboardModifier.NoModifier, at)
        self.assertEqual(([False], 1), (taps, panel.state.sidebarSelection.currentIndex().row()),
                         "(drag scrolling at Qt's tap, the current row): on, Qt acts on the release too")
        pane = panel.pane
        model, kept = pane.material_model, [pane.category_model.check_add_category(name) for name in "AB"]
        for row, key in enumerate(kept):    # two categories, both shown as Metal
            model.edit_tiles([model.tile_key(row)], category=key)
            pane.category_model.set_name(key, "Metal")
        pane.sections["material"].select_sidebar_key(kept[1])
        for tab in ("code", "material"):
            pane.choose_tab(tab)
        restored = pane.sidebar.selected_category_name()
        pane.sections["material"].select_sidebar_key("")    # All, one tile a row: the grid scrolls
        panel.resize(400, 260)
        QtWidgets.QApplication.processEvents()
        grid = next(item for item in panel.view.rootObject().findChildren(QtQuick.QQuickItem)
                    if item.metaObject().className().startswith("QQuickGridView"))
        grid.setProperty("contentY", 40.0)
        scrolled = grid.property("contentY")
        pane.scroll_grid_to_top()    # what an Online category pick asks for
        self.assertEqual((kept[1], 40.0, 0.0), (restored, scrolled, grid.property("contentY")),
                         "(back on Material, the row chosen; the grid scrolled; after a category pick, its top)")
        heading, rows = list_in_a_window(panel)
        at, dragged = drag_sideways(panel, heading, 60, -40, lambda: rows.property("contentX"))    # on Name
        handle = panel.window().windowHandle()
        QtWidgets.QApplication.sendEvent(handle, QtGui.QWheelEvent(
            QtCore.QPointF(at), QtCore.QPointF(handle.mapToGlobal(at)), QtCore.QPoint(-60, 0), QtCore.QPoint(-120, 0),
            QtCore.Qt.MouseButton.NoButton, QtCore.Qt.KeyboardModifier.NoModifier,
            QtCore.Qt.ScrollPhase.NoScrollPhase, False))
        self.assertEqual((0.0, 60.0), (dragged, rows.property("contentX")),
                         "(the list after a drag on a heading; after a wheel of 60 px sideways over the headings)")

        panel = test_support.fixture_qml_pane(self)    # a click on a section tab, as Houdini lets it arrive
        show_as_a_window(panel)    # only an active window has a focus widget
        panel.view.setFocus(QtCore.Qt.FocusReason.MouseFocusReason)    # as Qt does at the click
        second = panel.state.tabs[1]["label"]
        tab = next(item for item in drawn_below(panel.view.rootObject())
                   if item.property("checkable") and item.property("text") == second)
        at = tab.mapToScene(QtCore.QPointF(tab.width() / 2, tab.height() / 2)).toPoint()
        QtTest.QTest.mousePress(panel.view, QtCore.Qt.MouseButton.LeftButton,
                                QtCore.Qt.KeyboardModifier.NoModifier, at)
        panel.setFocus()    # Houdini gives the frame the keyboard here, recorded live on Windows
        holder = QtWidgets.QApplication.focusWidget()
        QtTest.QTest.mouseRelease(panel.view, QtCore.Qt.MouseButton.LeftButton,
                                  QtCore.Qt.KeyboardModifier.NoModifier, at)
        QtWidgets.QApplication.processEvents()
        self.assertEqual((panel.view, 1), (holder, panel.state.currentTab),
                         "(the widget with the keyboard once the frame is given it, the pane's tab after the click)")

    def test_qm23_a_click_in_the_list_counts_with_a_moving_hand_and_a_border_drag_resizes(self):
        from PySide6 import QtQml
        panel = test_support.fixture_qml_pane(self)
        heading, rows = list_in_a_window(panel)
        shown = [column for column, drawn in enumerate(panel.state.listColumns) if drawn["width"]]
        first, second = shown[:2]
        table, dragged = rows.parentItem(), []
        while not table.metaObject().className().startswith("RowsTable"):
            table = table.parentItem()
        table.rowDragged.connect(lambda row, _modifiers: dragged.append(row))

        def width(column) -> float:    # the heading row's own figure: a cell Qt has put away stays visible
            return QtQml.QQmlExpression(QtQml.QQmlEngine.contextForObject(heading), heading,
                                        f"columnWidth({column})").evaluate()[0]

        def edge(column) -> float:    # where a heading ends in the heading row
            return sum(map(width, shown[:shown.index(column) + 1]))

        def sort() -> tuple:
            return panel.state.sortColumn, panel.state.sortDescending

        drag_sideways(panel, rows, 60, 1, y=30)    # a hand moves as it clicks: the second row, 1 px
        clicked = (panel.state.gridSelection.currentIndex().row(), list(dragged))
        sorts = []
        for column, moved in ((second, 1), (first, 0), (first, 3), (second, 1)):
            drag_sideways(panel, heading, edge(column) - width(column) / 2, moved)
            sorts.append(sort())
        at, _held = drag_sideways(panel, heading, edge(first) - width(first) / 2, 0)    # then a second click at once
        QtTest.QTest.mouseDClick(panel.window().windowHandle(), QtCore.Qt.MouseButton.LeftButton,
                                 QtCore.Qt.KeyboardModifier.NoModifier, at)
        sorts.append(sort())
        drag_sideways(panel, heading, edge(second) - width(second) / 2, -20)    # released on the same heading
        sorts.append(sort())
        drag_sideways(panel, heading, edge(first) - 20, 40)    # released on the next heading
        grown = {}
        for left in shown[:5]:    # each border from both sides; the fifth follows a hidden column
            start = width(left)
            for side in (-2, 2):
                drag_sideways(panel, heading, edge(left) + side, 10)
                panel.view.grabFramebuffer()
            grown[left] = width(left) - start
        self.assertEqual(
            ((1, []), [(second, False), (first, False), (first, True), (second, False), (first, False),
                       (second, False), (second, False)], dict.fromkeys(shown[:5], 20.0), rows),
            (clicked, sorts + [sort()], grown, panel.view.quickWindow().activeFocusItem()),
            "(the row a moving click chose and the drags it began; the sort after each heading click, the two"
            " drags and the border drags; each column's growth; who has the keys)")

    def test_qm17_show_tooltips_off_in_preferences_shows_no_tip_anywhere(self):
        """Each QML tip is `AmazeToolTip`, which reads `tipsShown` (check-code `tips_are_amaze_tooltips`)."""
        from unittest import mock
        from amaze.dialogs import versions_window
        from amaze.prefs import persistence, prefs as prefs_mod
        panel = test_support.fixture_qml_pane(self)
        self.assertTrue(panel.state.tipsShown, "a pane with Show Tooltips on hides its tips")
        self.assertEqual(2500, panel.state.tipDelay, "a pane's first tip does not wait the default delay")
        panel.state.show_prefs()
        prefs = panel.state._prefs_window.sharedState()
        self.assertEqual([500, 5000, 500], prefs.ranges["tooltip_delay"], "(the slider's ends and its step)")
        prefs.setPref("show_tooltips", "0")
        prefs.setPref("tooltip_delay", "1234")    # a typed value, between two steps
        with mock.patch.object(prefs_mod.Prefs, "save", persistence._Persistence.save):    # Apply re-reads it
            prefs.apply()
        self.assertFalse(panel.state.tipsShown, "Show Tooltips off and applied, the pane still tips")
        self.assertEqual(1000, panel.state.tipDelay, "1234 ms applied is not the nearest step")
        window = versions_window.ask(panel.state, "Wood", [{"n": 1}], 1, lambda _number: None)
        self.assertFalse(window.sharedState().tipsShown, "a window opened after it shows tips")
        self.assertEqual(1000, window.sharedState().tipDelay, "a window opened after waits another delay")
        panel.pane.prefs.tooltip_delay = 9000
        self.assertEqual(5000, panel.pane.prefs.tooltip_delay, "a delay past the slider's end is kept")
        with mock.patch("hutil.qt.tooltip.displayHtml") as houdini_tip:
            prefs.showHelpTip("", "", "sidebar_counts")
            self.assertFalse(houdini_tip.called, "a Preferences row showed its tip")
            prefs.ctrlHeld = True    # as Houdini's window: Control held shows a row's tip at once
            prefs.showHelpTip("", "", "sidebar_counts")
            self.assertTrue(houdini_tip.called, "Control held, the row's tip did not show")

        show_as_a_window(panel)
        scene = panel.view.quickWindow().contentItem()

        def tips() -> list:    # a tip is a popup's item in the window's overlay
            return [item for item in drawn_below(scene)
                    if item.isVisible() and "PopupItem" in item.metaObject().className()]

        button = next(item for item in drawn_below(panel.view.rootObject())
                      if item.property("node") == "btn_prefs")
        at = button.mapToScene(QtCore.QPointF(button.width() / 2, button.height() / 2)).toPoint()
        panel.state.tipDelay = 0    # a tip that is asked for shows at once
        QtTest.QTest.mouseMove(panel.window().windowHandle(), panel.view.mapTo(panel.window(), at))
        QtWidgets.QApplication.processEvents()
        self.assertEqual([], tips(), "Show Tooltips off, the Preferences button under the pointer tipped")
        panel.state.tipsShown = True
        self.assertTrue(test_support.pump_until(tips, 5.0),
                        "premise: Show Tooltips on, the button under that same pointer tips")

    def test_qm30_a_tooltip_setting_applied_in_preferences_reaches_an_open_window(self):
        """An open window's state follows the asking pane's `tipsShown` and `tipDelay`."""
        from unittest import mock
        from amaze.dialogs import versions_window
        from amaze.prefs import persistence, prefs as prefs_mod
        panel = test_support.fixture_qml_pane(self)
        window = versions_window.ask(panel.state, "Wood", [{"n": 1}], 1, lambda _number: None)
        shown = window.sharedState()
        self.assertEqual((True, 2500), (shown.tipsShown, shown.tipDelay), "(the window opens as the pane is)")
        panel.state.show_prefs()
        prefs = panel.state._prefs_window.sharedState()
        prefs.setPref("show_tooltips", "0")
        prefs.setPref("tooltip_delay", "1000")
        with mock.patch.object(prefs_mod.Prefs, "save", persistence._Persistence.save):    # Apply re-reads it
            prefs.apply()
        self.assertEqual((False, 1000), (shown.tipsShown, shown.tipDelay),
                         "(whether the open window tips, its delay) after Show Tooltips off and 1000 ms applied")

    def test_qm18_a_menu_rows_art_takes_its_text_colour_and_its_own_box(self):
        """The art at its file's box, centred in the row's 16 px icon slot, in the text's colour."""
        from PySide6 import QtQml
        import amaze
        from amaze.pane import menus
        panel = test_support.fixture_qml_pane(self)
        component = QtQml.QQmlComponent(panel.view.engine(), QtCore.QUrl.fromLocalFile(
            amaze.package_file("ui", "shared", "MenuRow.qml")))
        art = menus.row_art("filter_redshift")
        row = component.createWithInitialProperties({"text": "Redshift", "art": art})
        self.assertEqual([], [error.toString() for error in component.errors()], "MenuRow did not take its art")
        row.setParent(panel.view.rootObject())    # deleted with the pane, on the main thread
        row.setParentItem(panel.view.rootObject())
        drawn, words = (row.findChild(QtQuick.QQuickItem, name) for name in ("art", "words"))
        self.assertTrue(drawn and words, "the row has no art or no text item")
        colours = []
        for enabled, down in ((True, False), (True, True), (False, False), (False, True)):    # down: the pointer
            row.setProperty("enabled", enabled)
            row.setProperty("down", down)
            colours.append((drawn.property("color").name(), words.property("color").name()))
        self.assertEqual([(text, text) for _art, text in colours], colours,
                         "(art, text) at rest, under the pointer, greyed, greyed under it: not one colour")
        slot = words.x() - row.property("spacing") - 16    # the text follows the slot and the row's spacing
        self.assertEqual((art["width"], art["height"], slot + (16 - art["width"]) // 2),
                         (drawn.width(), drawn.height(), drawn.x()),
                         "(width, height, x): the art is not at its file's box, centred in the icon slot")

        root = panel.view.rootObject()    # Qt gives a row that opens a submenu the submenu's 0 x 0 icon
        QtCore.QMetaObject.invokeMethod(root, "openMenu", QtCore.Qt.ConnectionType.DirectConnection,
                                        QtCore.Q_ARG("QVariant", [
                                            {"key": "a0", "text": "Import", "enabled": True, "glyph": "upload_simple"},
                                            {"key": "a1", "text": "Convert", "enabled": True, "glyph": "copy_simple",
                                             "rows": [{"key": "a1.0", "text": "Octane", "enabled": True}]},
                                            {"key": "a2", "text": "Redshift", "enabled": True, "art": art}]),
                                        QtCore.Q_ARG("QVariant", None), QtCore.Q_ARG("QVariant", QtCore.QPointF(100, 100)))
        menu = next(o for o in root.findChildren(QtCore.QObject) if "AmazeMenu" in o.metaObject().className())
        self.addCleanup(QtCore.QMetaObject.invokeMethod, menu, "close")
        made = menu.findChildren(QtQuick.QQuickItem) + menu.property("contentItem").findChildren(QtQuick.QQuickItem)
        text_x = {item.property("text"): item.findChild(QtQuick.QQuickItem, "words").x() for item in made
                  if "MenuRow" in item.metaObject().className() and item.property("text") != "Octane"}
        self.assertEqual(dict.fromkeys(("Import", "Convert", "Redshift"), text_x.get("Redshift")), text_x,
                         "a glyph row's text, or a submenu row's, does not start where an art row's does")

        test_support.load_code_field()
        lines = ["int a = 1;", "", "// " + "a long comment that wraps " * 4, "float b = 2.0;", "return;"]
        component = QtQml.QQmlComponent(panel.view.engine(), QtCore.QUrl.fromLocalFile(
            amaze.package_file("ui", "shared", "CodeField.qml")))
        field = component.createWithInitialProperties({"text": "\n".join(lines), "width": 320, "height": 260})
        self.assertEqual([], [error.toString() for error in component.errors()], "CodeField did not load")
        field.setParent(root)
        field.setParentItem(root)
        area = next(item for item in field.findChildren(QtQuick.QQuickItem)
                    if "TextArea" in item.metaObject().className())

        def misplaced() -> list:
            """The line numbers not beside the first row of their line, in a frame as drawn."""
            panel.view.grabFramebuffer()    # a frame lays the column of numbers out, as on screen
            starts = [sum(len(line) + 1 for line in area.property("text").split("\n")[:n])
                      for n in range(len(area.property("text").split("\n")))]
            tops = [QtQml.QQmlExpression(QtQml.QQmlEngine.contextForObject(area), area,
                                         "positionToRectangle(%d).y" % at).evaluate()[0] for at in starts]
            numbers = {int(item.property("text")): item.mapToItem(area, QtCore.QPointF(0, 0)).y()
                       for item in drawn_below(area) if str(item.property("text") or "").isdigit()}
            return [n for n, top in enumerate(tops, 1) if abs(numbers.get(n, -1) - top) > 0.5]
        found = {"opened": misplaced()}
        field.setWidth(900)
        found["widened"] = misplaced()
        field.setWidth(320)
        area.setProperty("cursorPosition", 0)
        QtCore.QMetaObject.invokeMethod(area, "insert", QtCore.Q_ARG(int, 0), QtCore.Q_ARG(str, "// " * 40))
        found["typed into"] = misplaced()
        self.assertEqual(dict.fromkeys(found, []), found, "lines whose number is not beside their first row")

        panel.state.globalScale = 1.4    # every tile picture and Amaze icon read at the pixels it covers
        QtWidgets.QApplication.processEvents()
        soft = {}
        panel.view.grabFramebuffer()
        for item in drawn_below(root):
            if item.property("sidePixels") is not None:
                wanted, read = item.property("side") * 1.4, item.property("sidePixels")
            elif item.property("file") and item.isVisible() and item.width() > 0:
                wanted, read = item.width() * 1.4, item.property("sourceSize").width()
            else:
                continue
            if abs(wanted - read) > 1:
                soft[item.property("file") or "tile picture"] = (round(read), round(wanted))
        self.assertEqual({}, soft, "at UI scale 1.4, {art: (pixels read, pixels on screen)}")

        panel.state.showInSidePane("comments")    # the side band, the comment page and text, the cards, an on button
        panel.view.grabFramebuffer()
        fixed = {"#1b1b1b", "#cdc8bc", "#393939", "#a3abc5"}    # dark colours that ignore Houdini's theme
        kept = sorted({(item.metaObject().className().split("_")[0], item.property("color").name())
                       for item in drawn_below(root) if item.isVisible()
                       and isinstance(item.property("color"), QtGui.QColor) and item.property("color").name() in fixed})
        self.assertEqual([], kept, "parts drawn in a fixed colour, not the theme's")
        chip = next(item for item in drawn_below(root) if item.objectName() == "chip" and item.isVisible())
        ring = next(item for item in drawn_below(chip) if item.objectName() == "ring")
        def read(item, text):
            return QtQml.QQmlExpression(QtQml.QQmlEngine.contextForObject(item), item, text).evaluate()[0]
        self.assertEqual(("#383838", "#a3abc5", "#364269"), (
            chip.property("color").name(), read(chip, "border.color.toString()"),
            read(ring, "border.color.toString()")),
            "an on button's (middle, border, ring) in the Default theme, as B01c draws them")
        from amaze.core import code_library, tile_icons
        self.assertEqual((0, 0), (tile_icons.generic_image("face_material").pixelColor(0, 0).alpha(),
                                  code_library.paint_code_preview("x").pixelColor(0, 0).alpha()),
                         "a generic face or a painted snippet carries a ground of its own over the card")

    def test_qm19_a_menu_takes_whole_rows_and_its_button_closes_it(self):
        """A menu takes each row once it is complete; a menu button's second press closes its menu."""
        panel = test_support.fixture_qml_pane(self)
        root = panel.view.rootObject()
        menu = next(o for o in root.findChildren(QtCore.QObject) if "AmazeMenu" in o.metaObject().className())
        self.addCleanup(QtCore.QMetaObject.invokeMethod, menu, "close")
        taken_unmade = []    # Qt 6.8.3 reads a row's text padding as it takes it: a row taken half made aborts

        def taken():
            listed = menu.property("contentItem").findChildren(QtQuick.QQuickItem)
            taken_unmade.extend(item for item in listed
                                if "MenuRow" in item.metaObject().className() and not item.property("text"))
        QtCore.QObject.connect(menu, QtCore.SIGNAL("countChanged()"), taken)
        QtCore.QMetaObject.invokeMethod(root, "openMenu", QtCore.Qt.ConnectionType.DirectConnection,
                                        QtCore.Q_ARG("QVariant", [{"key": "b%d" % n, "text": "Row %d" % n,
                                                                   "enabled": True} for n in range(4)]
                                                     + [{"separator": True}, {"key": "b4", "text": "Last",
                                                                              "enabled": True}]),
                                        QtCore.Q_ARG("QVariant", None), QtCore.Q_ARG("QVariant", QtCore.QPointF(100, 100)))
        QtCore.QObject.disconnect(menu, QtCore.SIGNAL("countChanged()"), taken)
        QtCore.QMetaObject.invokeMethod(menu, "close")
        self.assertEqual(0, len(taken_unmade), "the menu took a row before its text was set")

        button = next(item for item in root.findChildren(QtQuick.QQuickItem) if item.property("opens") == "view")
        at = button.mapToScene(QtCore.QPointF(button.width() / 2, button.height() / 2)).toPoint()
        shown = []
        for _press in range(2):
            QtTest.QTest.mouseClick(panel.view, QtCore.Qt.MouseButton.LeftButton,
                                    QtCore.Qt.KeyboardModifier.NoModifier, at)
            QtWidgets.QApplication.processEvents()
            shown.append(button.property("on"))
        self.assertEqual([True, False], shown, "(menu open after the first press, after the second)")

        panel = test_support.fixture_qml_pane(self)    # the View menu, 127 px high, in a pane 100 high
        root = panel.view.rootObject()
        panel.resize(840, 100)
        self.assertTrue(test_support.pump_until(lambda: root.height() == 100, 2.0), "the pane was not made 100 high")
        panel.view.grabFramebuffer()    # a frame lays the toolbar out
        button = next(item for item in root.findChildren(QtQuick.QQuickItem) if item.property("opens") == "view")
        QtCore.QMetaObject.invokeMethod(button, "menuAsked", QtCore.Q_ARG(str, "view"))    # its press
        menus = [o for o in root.findChildren(QtCore.QObject) if "AmazeMenu" in o.metaObject().className()]
        self.assertTrue(test_support.pump_until(lambda: any(o.property("opened") for o in menus), 2.0),
                        "the View menu did not open")
        menu = next(o for o in menus if o.property("opened"))
        rows, ground = menu.property("contentItem"), menu.property("background")
        centre = ground.mapToScene(QtCore.QPointF(ground.width() / 2, min(ground.height(), 60) / 2))
        QtWidgets.QApplication.sendEvent(panel.view, QtGui.QWheelEvent(
            centre, QtCore.QPointF(panel.view.mapToGlobal(centre.toPoint())), QtCore.QPoint(0, -120),
            QtCore.QPoint(0, -120), QtCore.Qt.MouseButton.NoButton, QtCore.Qt.KeyboardModifier.NoModifier,
            QtCore.Qt.ScrollPhase.NoScrollPhase, False))    # a flick: the rows move on later frames ▸engines/menu.md
        self.assertEqual((True, True), (menu.property("height") <= 100, rows.property("moving")),
                         "(the menu no higher than the pane, one wheel step sets its rows moving)")

    def test_qm20_a_submenu_with_no_room_on_the_right_opens_against_its_menus_left(self):
        """UI scale 1.4: Qt places a submenu in its row's own units, so a row is drawn at scale 1."""
        panel = test_support.fixture_qml_pane(self)
        show_as_a_window(panel)    # a menu window needs a shown parent
        panel.state.globalScale = 1.4
        root = panel.view.rootObject()
        rows = [{"key": "a0", "text": "Import", "enabled": True},
                {"key": "a1", "text": "Convert", "enabled": True,
                 "rows": [{"key": "a1.0", "text": "Octane", "enabled": True}]}]

        def windows():
            return [window for window in QtGui.QGuiApplication.topLevelWindows()
                    if window.metaObject().className() == "QQuickPopupWindow" and window.isVisible()]

        def open_at(x, y):    # a menu at the pointer, its window shown
            QtGui.QCursor.setPos(x, y)
            menu = QtCore.QMetaObject.invokeMethod(
                root, "openMenu", QtCore.Qt.ConnectionType.DirectConnection, QtCore.Q_RETURN_ARG("QVariant"),
                QtCore.Q_ARG("QVariant", rows), QtCore.Q_ARG("QVariant", None),
                QtCore.Q_ARG("QVariant", QtCore.QPointF(x, y)))
            self.addCleanup(QtCore.QMetaObject.invokeMethod, menu, "close")
            self.assertTrue(test_support.pump_until(lambda: len(windows()) == 1, 5.0), "the menu's window did not show")
            return menu

        screen = QtGui.QGuiApplication.primaryScreen().availableGeometry()
        menu = open_at(100, 100)
        self.assertEqual((101, 101), windows()[0].position().toTuple(), "a menu opens one pixel on from the point asked")
        width = windows()[0].width()
        QtCore.QMetaObject.invokeMethod(menu, "close")
        self.assertTrue(test_support.pump_until(lambda: not windows(), 5.0), "the menu's window did not close")
        menu = open_at(screen.right() + 1 - width - 10, 100)    # it fits; its submenu has no room on the right
        menu_window = windows()[0]
        opener = QtCore.QMetaObject.invokeMethod(menu, "itemAt", QtCore.Q_RETURN_ARG("QQuickItem*"),
                                                 QtCore.Q_ARG(int, 1))
        centre = opener.mapToGlobal(QtCore.QPointF(opener.width() / 2, opener.height() / 2)).toPoint()
        QtTest.QTest.mouseClick(menu_window, QtCore.Qt.MouseButton.LeftButton,
                                QtCore.Qt.KeyboardModifier.NoModifier, menu_window.mapFromGlobal(centre))
        self.assertTrue(test_support.pump_until(lambda: len(windows()) == 2, 5.0), "the submenu's window did not show")
        sub = next(window for window in windows() if window.geometry() != menu_window.geometry())
        self.assertLess(sub.x(), menu_window.x(), "premise: the submenu did not open to the left")
        self.assertAlmostEqual(menu.property("overlap"), sub.x() + sub.width() - menu_window.x(), delta=1,
                               msg="how far the submenu reaches over its menu, in px")
        for where, x, y in (("moved up", 100, screen.bottom() - 30), ("moved left", screen.right() - 30, 100)):
            QtCore.QMetaObject.invokeMethod(menu, "close")
            self.assertTrue(test_support.pump_until(lambda: not windows(), 5.0), "the menu's window did not close")
            menu = open_at(x, y)
            self.assertTrue(screen.contains(windows()[0].geometry()), "premise: a menu %s is off the screen" % where)
            self.assertFalse(windows()[0].geometry().contains(QtCore.QPoint(x, y)),
                             "a menu %s holds the point it was asked at" % where)

        taken = []    # the presses the pane's widget gets: Qt hands on a press the menu's window did not keep

        class Presses(QtCore.QObject):
            def eventFilter(self, _view, event):
                if event.type() == QtCore.QEvent.Type.MouseButtonPress:
                    taken.append(event.button())
                return False
        presses = Presses()
        panel.view.installEventFilter(presses)
        self.addCleanup(panel.view.removeEventFilter, presses)
        handle = panel.window().windowHandle()    # a press as the system gives it: to the window under the pointer
        for button in (QtCore.Qt.MouseButton.RightButton, QtCore.Qt.MouseButton.LeftButton):
            QtCore.QMetaObject.invokeMethod(menu, "close")
            self.assertTrue(test_support.pump_until(lambda: not windows(), 5.0), "the menu's window did not close")
            corner = panel.view.mapToGlobal(QtCore.QPoint(40, 40))
            menu = open_at(corner.x(), corner.y())
            outside = handle.mapFromGlobal(panel.view.mapToGlobal(QtCore.QPoint(700, 380)))
            self.assertFalse(windows()[0].geometry().contains(handle.mapToGlobal(outside)), "premise: the press is on the menu")
            QtTest.QTest.mousePress(handle, button, QtCore.Qt.KeyboardModifier.NoModifier, outside)
            self.assertTrue(test_support.pump_until(lambda: not windows(), 5.0),
                            "a %s press outside the menu did not close it" % button.name)
            QtTest.QTest.mouseRelease(handle, button, QtCore.Qt.KeyboardModifier.NoModifier, outside)
            QtWidgets.QApplication.processEvents()
            self.assertEqual(([], 0), (taken, len(windows())),
                             "(presses the pane got, menus open) after a %s click that closed a menu" % button.name)

        menu = open_at(corner.x(), corner.y())    # a press on the menu, its submenu open, is still the menu's
        picked = []
        menu.picked.connect(picked.append)
        menu_window = windows()[0]
        for row in (1, 0):    # the opener, then the row above it
            item = QtCore.QMetaObject.invokeMethod(menu, "itemAt", QtCore.Q_RETURN_ARG("QQuickItem*"),
                                                   QtCore.Q_ARG(int, row))
            centre = item.mapToGlobal(QtCore.QPointF(item.width() / 2, item.height() / 2)).toPoint()
            QtTest.QTest.mouseClick(menu_window, QtCore.Qt.MouseButton.LeftButton,
                                    QtCore.Qt.KeyboardModifier.NoModifier, menu_window.mapFromGlobal(centre))
            if row:
                self.assertTrue(test_support.pump_until(lambda: len(windows()) == 2, 5.0),
                                "the submenu's window did not show")
        self.assertTrue(test_support.pump_until(lambda: not windows(), 5.0), "the pick did not close the menus")
        self.assertEqual(["a0"], picked, "a click on the menu's row, its submenu open")

        opens = []    # one spot; a press 160 ms after the last is a double-click's second, one 740 ms after is not
        for wait in (700, 120, 120, 700, 120, 700):
            QtTest.QTest.mousePress(handle, QtCore.Qt.MouseButton.RightButton,
                                    QtCore.Qt.KeyboardModifier.NoModifier, outside, wait)
            QtTest.QTest.mouseRelease(handle, QtCore.Qt.MouseButton.RightButton,
                                      QtCore.Qt.KeyboardModifier.NoModifier, outside, 40)
            QtWidgets.QApplication.processEvents()
            opens.append(len(windows()))
        self.assertEqual([1, 1, 1, 0, 1, 0], opens,
                         "menus open after: a click, two fast ones, a slow one, a fast one, a slow one")

        menu = open_at(corner.x(), corner.y())    # Qt 6.8.3 can give a move another event's screen position
        panel.state.closing_press.drops_false_moves = True    # the product: on Windows alone
        menu_window = windows()[0]
        on = []    # the middle of the row above the opener and of the opener, in the menu's window
        for row in (0, 1):
            item = QtCore.QMetaObject.invokeMethod(menu, "itemAt", QtCore.Q_RETURN_ARG("QQuickItem*"),
                                                   QtCore.Q_ARG(int, row))
            item.setProperty("hoverEnabled", True)    # off on the offscreen platform
            centre = item.mapToGlobal(QtCore.QPointF(item.width() / 2, item.height() / 2)).toPoint()
            on.append(menu_window.mapFromGlobal(centre))
        for step in (2, 1, 0):    # true moves onto the opener: its submenu opens under the pointer
            QtTest.QTest.mouseMove(menu_window, on[1] - QtCore.QPoint(step, 0))
        self.assertTrue(test_support.pump_until(lambda: len(windows()) == 2, 5.0),
                        "the submenu did not open under the pointer")
        sub = next(window for window in windows() if window.geometry() != menu_window.geometry())
        hidden = []    # each time the submenu's window is hidden or shown again
        sub.visibleChanged.connect(hidden.append)

        def false_move():    # on the opener; by its screen position, above it
            QtWidgets.QApplication.sendEvent(menu_window, QtGui.QMouseEvent(
                QtCore.QEvent.Type.MouseMove, QtCore.QPointF(on[1]), QtCore.QPointF(on[1]),
                QtCore.QPointF(menu_window.mapToGlobal(on[0])), QtCore.Qt.MouseButton.NoButton,
                QtCore.Qt.MouseButton.NoButton, QtCore.Qt.KeyboardModifier.NoModifier))
            QtWidgets.QApplication.processEvents()
        false_move()
        self.assertEqual(([], 2), (hidden, len(windows())),
                         "(the submenu's window hidden or shown, menu windows open) after a move whose screen position is the row above's")
        from amaze.helpers import hostos
        from amaze.qml import pane as qml_pane
        made = qml_pane.ClosingPress(panel.state).drops_false_moves
        panel.state.closing_press.drops_false_moves = False    # as on the Mac and Linux
        false_move()
        self.assertEqual((hostos.is_windows(), [False], 1), (made, hidden, len(windows())),
                         "(a new filter drops false moves, the submenu's window hidden or shown, menu windows open) "
                         "with the switch off")

    def test_qm24_a_tip_never_covers_what_it_is_about(self):
        """A toolbar tip opens below its button; with no room below, a tip opens beside its item."""
        from PySide6 import QtQml
        import amaze
        panel = test_support.fixture_qml_pane(self)
        show_as_a_window(panel)
        root, scene = panel.view.rootObject(), panel.view.quickWindow().contentItem()

        def area(item) -> QtCore.QRectF:
            return item.mapRectToScene(QtCore.QRectF(0, 0, item.width(), item.height()))

        def shown_tip():    # a tip is a popup's item in the window's overlay, whoever draws it
            found = next((item for item in drawn_below(scene) if item.isVisible() and item.opacity() > 0.99
                          and "PopupItem" in item.metaObject().className()), None)
            self.assertTrue(found is None or (found.width() > 20 and found.height() > 10),
                            "a tip's box is not the size it is drawn at")
            return found

        panel.state.uiScale = 2.0    # a scaled pane: its parts in design px, the window its tips open in not
        QtWidgets.QApplication.processEvents()
        panel.state.tipDelay = 1000    # Preferences' Tooltip Delay
        self.assertEqual([], [item for item in drawn_below(root)
                              if item.metaObject().className().startswith("AmazeToolTip")],
                         "a tip is an item in the pane: a layout spaces it, a list of children counts it")
        button = next(item for item in drawn_below(root) if item.property("node") == "btn_prefs")
        at = area(button).center().toPoint()
        QtTest.QTest.mouseMove(panel.window().windowHandle(), panel.view.mapTo(panel.window(), at))
        began = time.monotonic()
        self.assertTrue(test_support.pump_until(lambda: shown_tip() is not None, 5.0), "hovering Preferences tipped nothing")
        self.assertGreaterEqual(time.monotonic() - began, 0.95, "the first tip did not wait Tooltip Delay")
        tip, under = area(shown_tip()), area(button)
        self.assertFalse(tip.intersects(under), "the Preferences tip covers its button")
        self.assertGreaterEqual(tip.top(), under.bottom(), "the Preferences tip is not below its button")
        self.assertLessEqual(tip.top() - under.bottom(), 16, "the Preferences tip is far below its button")
        self.assertTrue(tip.left() < under.right() and tip.right() > under.left(),
                        "the Preferences tip is not under its button")
        QtTest.QTest.mouseMove(panel.window().windowHandle(), QtCore.QPoint(at.x(), panel.height() // 2))
        self.assertTrue(test_support.pump_until(lambda: shown_tip() is None, 5.0), "the tip stayed after the pointer left")

        component = QtQml.QQmlComponent(panel.view.engine())
        component.setData(b'import QtQuick\nimport "%s"\nItem { width: 40; height: 20\n'
                          b'    AmazeToolTip { objectName: "edgeTip"; text: "A tip near an edge of the pane" } }'
                          % QtCore.QUrl.fromLocalFile(amaze.package_file("ui", "shared")).toString().encode(),
                          QtCore.QUrl())
        sides = []
        for x in (4, scene.width() - 44):    # the bottom-left and the bottom-right corner
            item = component.create()
            self.assertEqual([], [error.toString() for error in component.errors()], "AmazeToolTip did not build")
            item.setParent(root)    # deleted with the pane, on the main thread
            item.setParentItem(scene)
            item.setPosition(QtCore.QPointF(x, scene.height() - 24))
            item.findChild(QtCore.QObject, "edgeTip").setProperty("hovered", True)    # the pointer arrives
            began = time.monotonic()
            self.assertTrue(test_support.pump_until(lambda: shown_tip() is not None, 5.0), "a tip near an edge never showed")
            self.assertLess(time.monotonic() - began, 0.9, "a tip right after another waited the first delay")
            tip, under = area(shown_tip()), area(item)
            self.assertFalse(tip.intersects(under), "a tip near the pane's bottom covers its item")
            sides.append("right" if tip.left() >= under.right() else "left" if tip.right() <= under.left() else "over")
            item.setProperty("visible", False)
            item.deleteLater()
            self.assertTrue(test_support.pump_until(lambda: shown_tip() is None, 5.0), "a tip stayed after its item went")
        self.assertEqual(["right", "left"], sides, "(beside the bottom-left item, beside the bottom-right one)")

    def test_qm28_a_menu_button_shows_no_tip_while_its_menu_is_open(self):
        """The press that opens a toolbar menu closes its button's tip; the menu closed, the tip is back."""
        panel = test_support.fixture_qml_pane(self)
        show_as_a_window(panel)
        panel.state.tipDelay = 500    # Preferences' shortest Tooltip Delay
        button = next(item for item in drawn_below(panel.view.rootObject()) if item.property("opens") == "view")
        tip = next(o for o in button.findChildren(QtCore.QObject)
                   if o.metaObject().className().startswith("AmazeToolTip"))
        at = button.mapToScene(QtCore.QPointF(button.width() / 2, button.height() / 2)).toPoint()
        QtTest.QTest.mouseMove(panel.window().windowHandle(), panel.view.mapTo(panel.window(), at))
        self.assertTrue(test_support.pump_until(lambda: tip.property("opened"), 5.0), "hovering View tipped nothing")

        def press() -> tuple:    # the pointer stays on the button
            QtTest.QTest.mouseClick(panel.view, QtCore.Qt.MouseButton.LeftButton,
                                    QtCore.Qt.KeyboardModifier.NoModifier, at)
            QtWidgets.QApplication.processEvents()
            return button.property("on"), button.property("hovered"), tip.property("asked"), tip.property("visible")
        self.assertEqual((True, True, False, False), press(),
                         "(the menu open, the pointer on its button, the tip asked for, the tip shown) after a press")
        self.assertEqual((False, True, True), press()[:3],
                         "(the menu open, the pointer on its button, the tip asked for) after a second press")
        self.assertTrue(test_support.pump_until(lambda: tip.property("opened"), 5.0),
                        "the menu closed, the pointer still on View, no tip came back")

    def test_qm26_the_tab_shown_checked_is_the_section_the_pane_shows(self):
        from unittest import mock
        panel = test_support.fixture_qml_pane(self)
        show_as_a_window(panel)
        tabs = {item.property("text"): item for item in drawn_below(panel.view.rootObject())
                if item.property("checkable") and item.property("text") in
                [row["label"] for row in panel.state.tabs]}

        def click(label) -> list:
            """A click on the tab called `label`: the pane's tab, and the tabs drawn checked."""
            at = tabs[label].mapToScene(QtCore.QPointF(tabs[label].width() / 2, tabs[label].height() / 2))
            QtTest.QTest.mouseClick(panel.view, QtCore.Qt.MouseButton.LeftButton,
                                    QtCore.Qt.KeyboardModifier.NoModifier, at.toPoint())
            QtWidgets.QApplication.processEvents()
            return [panel.state.tabs[panel.state.currentTab]["label"],
                    [name for name, tab in tabs.items() if tab.property("checked")]]
        first, second = (row["label"] for row in panel.state.tabs[:2])
        with mock.patch.object(panel.pane, "material_model", None):    # as with no library open
            refused = click(second)
        self.assertEqual(([first, [first]], [second, [second]]), (refused, click(second)),
                         "(a click the pane does not follow, a click it follows): each the pane's tab, the tabs checked")

    def test_qm27_an_arrow_key_moves_from_the_selected_tile_where_it_is_now(self):
        panel = test_support.fixture_qml_pane(self)
        state, section = panel.state, panel.pane.active_section()
        show_as_a_window(panel)
        panel.view.grabFramebuffer()    # a frame lays the grid out

        def current() -> int:
            return state.gridSelection.currentIndex().row()

        def key(name) -> int:    # an Amaze hotkey's move, then the row that is current
            state.run_key(name, False)
            QtWidgets.QApplication.processEvents()
            return current()

        last = state.gridModel.rowCount() - 1
        name = state.gridModel.index(last, 0).data(QtCore.Qt.ItemDataRole.DisplayRole)
        section.filter_text(name)    # a search: the last tile is now among the first
        found = next(row for row in range(state.gridModel.rowCount())
                     if state.gridModel.index(row, 0).data(QtCore.Qt.ItemDataRole.DisplayRole) == name)
        state.clickTile(found, 0)
        section.filter_text("")    # the search cleared: the tile is the last again, still selected
        QtWidgets.QApplication.processEvents()
        panel.view.grabFramebuffer()
        cleared, grid = current(), key("left")

        list_in_a_window(panel)
        state.clickTile(0, 0)
        state.sortList(state.sortColumn)    # the same heading again: the order turns round
        QtWidgets.QApplication.processEvents()
        panel.view.grabFramebuffer()
        turned, listed = current(), key("up")
        self.assertGreaterEqual(last, 2, "premise: the fixture has three tiles or more")
        self.assertEqual(((last, last - 1), (last, last - 1)), ((cleared, grid), (turned, listed)),
                         "(grid: the selected tile's row once the search is cleared, the row after Left;"
                         " list: the selected row once the sort is turned round, the row after Up)")

    def test_qm29_an_arrow_key_after_a_drag_on_the_size_slider_moves_through_the_tiles(self):
        from unittest import mock
        panel = test_support.fixture_qml_pane(self)
        show_as_a_window(panel)
        state = panel.state
        state.tileStepped = True    # Step Size on: one key step on the slider is a whole size
        state.clickTile(0, 0)
        slider = next(item for item in drawn_below(panel.view.rootObject())
                      if item.metaObject().className().startswith("Slider"))
        drag_sideways(panel, slider, slider.width() / 4, 8)
        QtWidgets.QApplication.processEvents()
        dragged_to = state.tileSize
        with mock.patch.object(qml_pane.hotkeys, "action", return_value=("right", False)):    # Houdini's Right
            QtTest.QTest.keyClick(panel.view, QtCore.Qt.Key.Key_Right)
        QtWidgets.QApplication.processEvents()
        self.assertEqual((dragged_to, 1), (state.tileSize, state.gridSelection.currentIndex().row()),
                         "(the tile size the drag left, the chosen tile after Right)")

    def test_qm32_an_arrow_key_after_a_click_on_a_section_tab_moves_through_the_tiles(self):
        from unittest import mock
        panel = test_support.fixture_qml_pane(self)
        show_as_a_window(panel)
        state, first = panel.state, panel.state.tabs[0]["label"]

        def tabs() -> dict:
            """{its label: each section tab drawn now}; a switch can make them again."""
            return {item.property("text"): item for item in drawn_below(panel.view.rootObject())
                    if item.property("checkable") and item.property("text") in
                    [row["label"] for row in state.tabs]}
        for label in (state.tabs[1]["label"], first):    # away and back: the Material section's tiles
            tab = tabs()[label]
            at = tab.mapToScene(QtCore.QPointF(tab.width() / 2, tab.height() / 2)).toPoint()
            QtTest.QTest.mouseClick(panel.view, QtCore.Qt.MouseButton.LeftButton,
                                    QtCore.Qt.KeyboardModifier.NoModifier, at)
            QtWidgets.QApplication.processEvents()
        state.clickTile(0, 0)
        panel.view.grabFramebuffer()    # a frame lays the grid out
        with mock.patch.object(qml_pane.hotkeys, "action", return_value=("right", False)):    # Houdini's Right
            QtTest.QTest.keyClick(panel.view, QtCore.Qt.Key.Key_Right)
        QtWidgets.QApplication.processEvents()
        self.assertEqual(([first], 1), ([name for name, tab in tabs().items() if tab.property("checked")],
                                        state.gridSelection.currentIndex().row()),
                         "(the tabs drawn checked, the chosen tile after Right)")

    def test_qm31_a_name_holding_a_tag_is_drawn_as_typed(self):
        name = "<b>Wood</b>"
        panel = test_support.fixture_qml_pane(self)
        show_as_a_window(panel)
        root, model = panel.view.rootObject(), panel.pane.material_model
        model.edit_tiles([model.tile_key(0)], name=name)

        def whole(below, owner) -> set:
            """Whether each text showing the name inside an `owner` item is as wide as every character typed."""
            def owned(item) -> bool:
                while item is not None and not item.metaObject().className().startswith(owner):
                    item = item.parentItem()
                return item is not None
            return {item.property("implicitWidth") >= QtGui.QFontMetricsF(item.property("font")).horizontalAdvance(name) - 1
                    for item in drawn_below(below) if item.property("text") == name
                    and item.metaObject().indexOfProperty("textFormat") >= 0 and owned(item)}
        panel.view.grabFramebuffer()    # a frame builds the tiles
        tile = whole(root, "Tile_")
        cell = whole(list_in_a_window(panel)[1], "QQuickTableView")
        self.assertEqual(({True}, {True}), (tile, cell),
                         "(the tile's name, the list's cell): narrower than the name typed, its tag is gone")

    def test_qm39_the_grid_and_the_list_keep_their_place_when_their_rows_are_sorted_again(self):
        panel = test_support.fixture_qml_pane(self)
        state, model = panel.state, panel.pane.material_model

        def add(*names) -> None:
            model._insert_records([model._asset_from_row({"id": name.replace(" ", "_"), "name": name}) for name in names])

        def in_view(view, owner) -> list:
            """(row, its name now, the texts drawn, whether it is lit) of each tile or Name cell drawn."""
            place = "index" if owner == "Tile_" else "row"
            return sorted((item.property(place), state.gridModel.index(item.property(place), 0).data(),
                           {below.property("text") for below in drawn_below(item)}, item.property("selected"))
                          for item in drawn_below(view)
                          if owner in item.metaObject().className() and item.isVisible()
                          and (owner == "Tile_" or item.property("column") == by_name))
        add(*("Tile %02d" % number for number in range(60)))
        show_as_a_window(panel)
        by_name = grid_columns.KEYS.index("name")
        steps = (("a heading's click", lambda: state.sortList(by_name)),
                 ("new rows", lambda: add("Aaa " + state.viewMode, "Zzz " + state.viewMode)),
                 ("a rename", lambda: model.set_tile_name(model.find_asset_row_by_id(
                     {"grid": "Tile_02", "list": "Tile_03"}[state.viewMode]), "Zzy " + state.viewMode)))
        folder = tempfile.mkdtemp(dir=panel.pane.prefs.dir)
        for number in range(60):
            test_support.put(folder, "m%02d.txt" % number, "x")

        def read_again() -> None:    # a file came and one is gone
            test_support.put(folder, "a_%s.txt" % state.viewMode, "x")
            test_support.put(folder, "b_%s.txt" % state.viewMode, "x")
            os.remove(os.path.join(folder, {"grid": "m00.txt", "list": "m01.txt"}[state.viewMode]))
            panel.pane.sections["file"].refresh_shown()
            test_support.listed(panel.pane.file_files_model)
        shown = (("grid", "QQuickGridView", "Tile_", steps), ("list", "QQuickTableView", "RowGround_", steps),
                 ("grid", "QQuickGridView", "Tile_", (("a folder read again", read_again),)),
                 ("list", "QQuickTableView", "RowGround_", (("a folder read again", read_again),)))
        for mode, view_name, owner, steps in shown:
            if steps[0][1] is read_again and panel.pane.active_section() is not panel.pane.sections.get("file"):
                test_support.file_section_on(panel.pane, folder)
            state.setViewMode(mode)
            QtWidgets.QApplication.processEvents()
            panel.view.grabFramebuffer()    # a frame lays the tiles out
            view = next(item for item in drawn_below(panel.view.rootObject())
                        if view_name in item.metaObject().className() and item.isVisible()
                        and any(owner in below.metaObject().className() for below in drawn_below(item)))
            for what, change in steps:
                view.setProperty("contentY", 400.0)
                panel.view.grabFramebuffer()
                drawn = in_view(view, owner)
                row, chosen = drawn[len(drawn) // 2][:2]    # in view: its highlight has to move with it
                state.clickTile(row, 0)
                panel.view.grabFramebuffer()
                change()
                QtWidgets.QApplication.processEvents()    # a rename sorts on the next turn
                panel.view.grabFramebuffer()
                drawn = in_view(view, owner)
                wrong = [(row, name, lit) for row, name, texts, lit in drawn
                         if name not in texts or lit != (name == chosen)]
                with self.subTest(mode=mode, after=what):
                    self.assertGreater(len(drawn), 3, "premise: tiles are drawn")
                    self.assertNotEqual(chosen, state.gridModel.index(row, 0).data(), "premise: its row changed")
                    self.assertEqual((400.0, [], [chosen]),
                                     (view.property("contentY"), wrong,
                                      [index.data() for index in state.gridSelection.selectedRows()]),
                                     "(the scroll position, the tiles drawn with another row's name or "
                                     "selection, the rows selected)")


class FavouriteIconsOverATile(unittest.TestCase):
    """The favourite icons a right-click on a tile's heart opens, drawn as QML T28."""

    def setUp(self):
        from amaze import amazetheme
        self.drawn = amazetheme.drawn_favourite_icons()
        self.panel = test_support.fixture_qml_pane(self)
        show_as_a_window(self.panel)
        self.panel.state.tileSize = amazetheme.TILE_DRAWN_SIZE
        QtWidgets.QApplication.processEvents()

    def tile(self, row: int):
        return next(item for item in drawn_below(self.panel.view.rootObject())
                    if item.metaObject().className().startswith("Tile_") and item.property("index") == row)

    def click(self, row: int, x: float, y: float, button=QtCore.Qt.MouseButton.LeftButton, modifiers=0, drag=0):
        """A click at (x, y) in tile `row` as the system gives it, moved `drag` px before its release."""
        handle = self.panel.window().windowHandle()
        at = handle.mapFromGlobal(self.panel.view.mapToGlobal(self.tile(row).mapToScene(QtCore.QPointF(x, y)).toPoint()))
        QtTest.QTest.mouseMove(handle, at)
        QtTest.QTest.mousePress(handle, button, QtCore.Qt.KeyboardModifier(modifiers), at)
        for step in range(5, drag + 1, 5):
            QtTest.QTest.mouseMove(handle, at + QtCore.QPoint(step, step))
        QtTest.QTest.mouseRelease(handle, button, QtCore.Qt.KeyboardModifier(modifiers), at + QtCore.QPoint(drag, drag))
        QtWidgets.QApplication.processEvents()

    def heart(self, row: int, button=QtCore.Qt.MouseButton.RightButton, modifiers=0):
        side, corner = self.tile(row).property("side"), self.panel.state.badges[0]
        fit = max(min(1, side / corner["picture"]), 12 / min(corner["width"], corner["height"]))    # as `Tile` fits it
        self.click(row, 4 + side - (corner["width"] - self.drawn["centreX"]) * fit, 4 + self.drawn["centreY"] * fit,
                   button, modifiers)

    def icons(self, row: int = 0) -> dict:
        """{name: (x, y, width) in tile `row`} of the open favourite icons, x and y to the half pixel."""
        tile = self.tile(row)
        return {item.property("file")[len("tile/favourite_icon_"):-len(".svg")]: (
            round(item.mapToItem(tile, 0, 0).x() * 2) / 2, round(item.mapToItem(tile, 0, 0).y() * 2) / 2,
            round(item.width(), 2))
            for item in drawn_below(self.panel.view.rootObject())
            if str(item.property("file") or "").startswith("tile/favourite_icon_")
            and item.parentItem().metaObject().className().startswith("QQuickRow")}

    def menus(self) -> int:
        return sum(1 for window in QtGui.QGuiApplication.topLevelWindows()
                   if window.metaObject().className() == "QQuickPopupWindow" and window.isVisible())

    def test_qm21_a_right_click_on_a_tiles_heart_opens_the_favourite_icons_over_its_picture(self):
        from amaze import amazetheme
        from amaze.helpers import ui_helpers
        from amaze.qml import pane as qml_pane
        state = self.panel.state
        before = state.gridSelection.selectedRows()
        self.heart(0)
        nodes = {amazetheme.drawn_name(node)[1]: node for node in amazetheme.drawn_nodes("QML T28", "favourite icon")}
        frame = {name: node[1:4] for name, node in nodes.items()}
        art = {name: ui_helpers.art_box("tile/favourite_icon_%s.svg" % name).size().toTuple() for name in nodes}
        drawn_size, chosen, menus = self.icons(), state.gridSelection.selectedRows() == before, self.menus()
        self.click(0, 60, 150, QtCore.Qt.MouseButton.RightButton)    # the tile's name: its menu
        after = (len(self.icons()), self.menus())
        for menu in self.panel.view.rootObject().findChildren(QtCore.QObject):
            if "AmazeMenu" in menu.metaObject().className():
                QtCore.QMetaObject.invokeMethod(menu, "close")
        state.tileSize = 64
        QtWidgets.QApplication.processEvents()
        self.heart(0)
        widths = {name: icon[2] for name, icon in self.icons().items()}
        online = qml_pane.badge_rows(test_support.section_class("OnlineContext"))
        self.assertEqual((frame, True, 0, (0, 1), {name: round(box[2] * 12 / 13, 2) for name, box in frame.items()}, [False],
                          {name: node[3:5] for name, node in nodes.items()}),
                         (drawn_size, chosen, menus, after, widths, [row["icons"]["offered"] for row in online], art),
                         "(icons at 128, selection kept, menus; after a right-click on the name: icons, menus; "
                         "every icon's scale at 64; Online offers the icons; each art file as large as its layer)")

    def test_qm22_a_pick_goes_to_the_selection_and_any_other_press_or_escape_closes(self):
        state = self.panel.state
        model, role = state.gridModel, state.gridModel.sourceModel().FavouriteIconRole
        state.clickTile(0, 0)
        state.clickTile(1, QtCore.Qt.KeyboardModifier.ControlModifier.value)
        self.heart(1)
        self.click(1, 7 + 6, 81 + 5)    # bookmark_red: at size 128 a tile's px are the frame's
        picked = ([model.index(row, 0).data(role) for row in range(3)], len(self.icons()))
        closes, dragged = [], []
        grid = next(item for item in drawn_below(self.panel.view.rootObject())
                    if item.metaObject().className().startswith("TileGrid"))
        QtCore.QObject.connect(grid, QtCore.SIGNAL("tileDragged(int,int)"), lambda *row: dragged.append(row))
        self.heart(2)
        self.click(2, 70, 70, drag=30)    # between the icons, then past the drag distance
        closes.append((len(self.icons()), sorted(i.row() for i in state.gridSelection.selectedRows()),
                       model.index(2, 0).data(role), dragged))
        self.heart(2)
        self.click(3, 60, 60)    # another tile's picture: closed, and that tile chosen
        closes.append((len(self.icons()), sorted(i.row() for i in state.gridSelection.selectedRows())))
        self.heart(2)
        QtTest.QTest.keyClick(self.panel.view, QtCore.Qt.Key.Key_Escape)
        closes.append(len(self.icons()))
        self.heart(2)
        self.panel.pane.choose_tab("code")
        self.panel.pane.choose_tab("material")
        QtCore.QCoreApplication.sendPostedEvents(None, QtCore.QEvent.Type.DeferredDelete)    # Qt's own loop
        QtWidgets.QApplication.processEvents()
        closes.append((len(self.icons()), grid.property("iconsTile")))
        self.assertEqual(((["bookmark_red", "bookmark_red", ""], 0), [(0, [0, 1], "", []), (0, [3]), 0, (0, None)]),
                         (picked, closes), "((icons of rows 0-2 after a pick on row 1, icons shown), after a drag "
                         "between the icons, a press on another tile, Escape, a tab switch and back)")

    def test_qm40_the_favourite_icons_close_when_the_rows_are_sorted_again(self):
        state = self.panel.state
        names = [state.gridModel.index(row, 0).data() for row in range(state.gridModel.rowCount())]
        self.heart(0)
        opened = len(self.icons())
        state.sortList(grid_columns.KEYS.index("name"))    # as another pane on the library sorts it
        QtWidgets.QApplication.processEvents()
        now = [state.gridModel.index(row, 0).data() for row in range(state.gridModel.rowCount())]
        self.assertGreater(opened, 0, "premise: the icons opened")
        self.assertNotEqual(names[0], now[0], "premise: another asset is the first tile")
        self.assertEqual(0, len(self.icons()), "the icons stayed open over another asset")


if __name__ == "__main__":
    unittest.main()
