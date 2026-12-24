"""Qt model contracts: one test per requirement in docs/requirements/qt-models.md."""

import contextlib
import gc
import os
import threading
import types
import unittest
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")    # the first app picks the platform ▸p/first-app-picks-the-platform
from PySide6 import QtCore, QtWidgets  # noqa: E402
import hou  # noqa: E402

from amaze.core import (category, debug, documents, grid_columns, library_files, material,
                        model_registry, workers)
from amaze.tests import test_support
from amaze.utils import rc_calls

_app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
MATERIALS = library_files.MATERIALS


class _Models(unittest.TestCase):
    """The fixture library's shared models, as every pane on it gets them."""

    def setUp(self):
        test_support.reset_database_singletons()
        self.addCleanup(test_support.reset_database_singletons)
        self.prefs = test_support.fixture_prefs(self)
        self.models = model_registry.shared(self.prefs).models
        self.model, self.sidebar = self.models["material_model"], self.models["category_model"]

    def key(self, name: str) -> str:
        return next(str(asset.mat_id) for asset in self.model.assets if asset.name == name)

    def row(self, name: str) -> int:
        return self.model.find_asset_row_by_id(self.key(name))


class ModelContractTest(_Models):
    """Requirements on the grid and sidebar models, which crash Houdini when broken."""

    def peer_adds(self, key: str) -> None:
        """Another session saves a new row, which the next save here brings in: an insert."""
        held = documents.Library(self.prefs.dir, "u-peer").document(MATERIALS)
        held.put("assets", key, {"name": key, "categories": [], "tags": []})
        self.assertTrue(held.save(), "premise: the other session's save")

    def test_qm10_no_action_moves_a_row_inside_a_layout_change(self):
        actions = (
            ("a save", lambda: self.model.set_tile_name(self.row("gold"), "Golden")),
            ("an add, as a convert and an import end",
             lambda: self.model.add_saved(material.Material(name="Added"))),
            ("a delete", lambda: self.model.remove_rows([self.row("glass")])),
            ("a drop on a category", lambda: category.assign(
                self.model, self.sidebar, {self.key("Golden")}, self.sidebar.key_of("Karma_Mats"))),
            ("a move, as a drag to reorder ends", lambda: self.assertTrue(
                self.sidebar.move_category(1, 2) and self.sidebar.save(), "premise: it moved")),
            ("a rename", lambda: category.rename(
                self.model, self.sidebar, [self.sidebar.key_of("usds")], "Shiny")),
            ("a join", lambda: category.rename(
                self.model, self.sidebar, [self.sidebar.key_of("Shiny")], "karma_mats")),
            ("a removal", lambda: category.remove(
                self.model, self.sidebar, [self.sidebar.key_of("Karma_Mats")])),
            ("a sort", lambda: (self.sidebar.check_add_category("Aaa"),
                                self.sidebar.sort_categories())))
        for number, (what, action) in enumerate(actions):
            self.peer_adds("P%d" % number)
            with test_support.row_moves_inside_a_layout_change(self.model, self.sidebar) as caught:
                action()
            self.assertEqual([], caught, what)
            self.assertIn("P%d" % number, test_support.asset_ids(self.model),
                          "%s: premise, the other session's row came in" % what)

        pane = test_support.fixture_qml_pane(self).pane    # a shown pane: its own proxies follow the lists
        assets, lists, grid = pane.material_model, pane.category_model, pane.material_sorted_model
        join, removal = (lambda key: category.rename(assets, lists, [key], "karma_mats"),
                         lambda key: category.remove(assets, lists, [key]))
        for what, action, hidden in (("a join", join, False), ("a removal", removal, False),
                                     ("a join", join, True), ("a removal", removal, True)):
            pane.category_sorted_model.set_hide_empty(hidden)    # on, the emptied category's row goes too
            key = lists.check_add_category("Shown")
            category.assign(assets, lists, {str(assets.assets[0].mat_id)}, key)
            pane.sections["material"].select_sidebar_key(key)
            self.assertEqual(key, grid.filter_value(assets.CategoryRole),
                             "%s: premise, the grid shows the category" % what)
            with test_support.row_moves_inside_a_layout_change(
                    assets, lists, grid, pane.category_sorted_model) as caught:
                action(key)
            self.assertEqual([], caught, "%s of the category the pane's grid shows, Hide Empty "
                             "Categories %s" % (what, "on" if hidden else "off"))

    def test_qm11_a_change_that_replaces_every_row_is_one_reset_closed_even_when_it_fails(self):
        self.sidebar.check_add_category("Aaa")
        resets = []
        for model in (self.model, self.sidebar):
            model.modelAboutToBeReset.connect(lambda: resets.append("open"))
            model.modelReset.connect(lambda: resets.append("closed"))
        for what, change, fault in (
                ("a sort", self.sidebar.sort_categories, None),
                ("a switch", self.model.switch_model_data, None),
                ("a sidebar switch", self.sidebar.switch_model_data, None),
                ("a failed switch", self.model.switch_model_data,
                 mock.patch.object(self.model, "_read_rows", side_effect=OSError("cut"))),
                ("a failed sidebar switch", self.sidebar.switch_model_data,
                 mock.patch.object(category, "stored_order", side_effect=OSError("cut")))):
            del resets[:]
            with fault or contextlib.nullcontext(), contextlib.suppress(OSError):
                change()
            self.assertEqual(["open", "closed"], resets, what)

        from amaze.core import file_library, texture_library
        files = file_library.FileFiles(self.prefs)
        files.modelAboutToBeReset.connect(lambda: resets.append("open"))
        files.modelReset.connect(lambda: resets.append("closed"))
        a_file = os.stat(__file__)    # a folder's stat would list these names as folders
        found = [(self.prefs.dir, name, a_file) for name in ("a.png", "b.txt")]
        unnamed = UnicodeEncodeError("utf-8", "caf\udce9.png", 3, 4, "surrogates not allowed")
        for what, fault, told in (
                ("a File list whose sort fails", mock.patch.object(
                    files, "order_rows", side_effect=OSError("cut")), ["open", "closed"]),
                ("a File list with a picture it cannot name", mock.patch.object(
                    texture_library.ThumbnailCache, "valid_path", side_effect=unnamed), [])):
            del resets[:]
            with fault, contextlib.suppress(OSError, UnicodeEncodeError):
                files._show(found)
            self.assertEqual(told, resets, what)
            self.assertEqual([files.rowCount()] * 3, [len(getattr(files, name))
                                                      for name in files.GRID_ROWS], what)

        from amaze.core import captures    # a Latin-1 name, as os.listdir gives it on Linux
        odd = "caf\udce9.png"
        del resets[:]
        files._show([(self.prefs.dir, odd, a_file), found[1]])    # b.txt stays: its row is kept, so no reset
        self.assertEqual(([], 2), (resets, files.rowCount()),
                         "a folder with a name that is not UTF-8 did not list")
        full = next(files._full_path(row) for row, (_folder, name) in enumerate(files._files)
                    if name == odd)
        captures.file_path(self.prefs, full)
        cache = texture_library.ThumbnailCache(64)
        self.addCleanup(cache.forget, [cache._key(full)])
        cache._manifest[cache._key(full)], cache._dirty = {"failed": True}, True
        cache.save()
        self.assertIn(cache._key(full), texture_library.ThumbnailCache(64)._load_manifest(),
                      "the manifest did not keep the entry of a name that is not UTF-8")

    def test_qm12_no_view_uses_an_index_from_a_model_since_reset_or_replaced(self):
        proxy = category.CategoriesSidebarProxy()
        proxy.setSourceModel(self.sidebar)
        selection = QtCore.QItemSelectionModel(proxy)
        current = QtCore.QItemSelectionModel.SelectionFlag.NoUpdate
        selection.setCurrentIndex(proxy.index(2, 0), current)
        live = grid_columns.live_current_index(selection)
        usds = self.sidebar.key_of("usds")
        self.assertEqual(usds, live.data(category.SIDEBAR_KEY_ROLE), "premise: a live index")
        self.sidebar.switch_model_data()
        self.assertIsNone(grid_columns.live_current_index(selection), "kept across a reset")
        replaced, other = proxy.index(1, 0), category.CategoriesSidebarProxy()
        other.setSourceModel(self.sidebar)
        held = self.sidebar.index(2, 0)
        self.sidebar.remove_category(usds)
        for model, index in ((other, replaced), (self.sidebar, held)):
            shown = types.SimpleNamespace(model=lambda model=model: model,
                                          currentIndex=lambda index=index: index)
            self.assertIsNone(grid_columns.live_current_index(shown), type(model).__name__)


class PaneTest(_Models):
    """A pane engine as the QML pane builds one, with no window."""

    def pane(self):
        from amaze.core import matx_sources
        from amaze.pane import asks, pane as pane_mod
        with mock.patch.object(matx_sources, "_request", side_effect=OSError("no network")):
            built = pane_mod.Pane(mock.Mock(spec=asks.Asks))
            built.prefs = self.prefs
            built.library.setup()
        self.addCleanup(test_support.dispose_panel, built)
        self.addCleanup(test_support.stop_panel_workers, types.SimpleNamespace(pane=built))
        return built

    def connected(self, shared=None) -> dict:
        """{(model, signal): how many connections} of the shared models' and their set's signals."""
        found, shared = {}, shared or model_registry.shared(self.prefs)
        for attr, model in dict(shared.models, set=shared).items():
            meta = model.metaObject()
            for method in map(meta.method, range(meta.methodCount())):
                if method.methodType() == QtCore.QMetaMethod.MethodType.Signal:
                    signal = bytes(method.methodSignature()).decode()
                    found[attr, signal] = model.receivers(QtCore.SIGNAL(signal))
        return found

    def test_qm13_a_closed_pane_leaves_nothing_connected_and_nothing_scheduled(self):
        self.pane()
        alone = self.connected()
        second = self.pane()
        self.assertNotEqual(alone, self.connected(), "premise: the second pane is connected")
        online, fetched = second.matx_online_model, []    # Online pictures still wait for a worker
        self.enterContext(mock.patch.object(online, "_start_fetches", fetched.append))
        online._pending.append(("waiting", "https://pictures.example/a.png", "a.png"))
        online._pending_scheduled = True
        QtCore.QTimer.singleShot(0, online._flush_pending)
        test_support.stop_panel_workers(types.SimpleNamespace(pane=second))
        second.deleteLater()
        QtWidgets.QApplication.sendPostedEvents(None, QtCore.QEvent.Type.DeferredDelete)
        QtWidgets.QApplication.processEvents()
        self.assertEqual([], fetched, "an Online picture download started after the pane closed")
        self.assertEqual({}, {key: count for key, count in self.connected().items()
                              if count != alone[key]}, "left connected by the closed pane")
        self.assertTrue(self.model.set_tile_name(self.row("gold"), "Golden"),
                        "a change after the close reached the closed pane's save timer")

        shared = model_registry.shared(test_support.fixture_pane(self).prefs)
        alone = self.connected(shared)
        panel = test_support.another_qml_pane(self)    # the pane as Houdini shows it, on that library
        for key, _label in panel.pane.ALL_SECTIONS:    # each section's rows on its views, File's too
            panel.pane.choose_tab(key)
        panel.pane.enter_online()
        panel.pane.leave_online()
        QtWidgets.QApplication.processEvents()
        self.assertNotEqual(alone, self.connected(shared), "premise: the shown pane is connected")
        test_support.stop_panel_workers(panel)
        panel.close()
        panel.deleteLater()
        QtWidgets.QApplication.sendPostedEvents(None, QtCore.QEvent.Type.DeferredDelete)
        QtWidgets.QApplication.processEvents()
        self.assertEqual({}, {key: count for key, count in self.connected(shared).items()
                              if count != alone[key]}, "left connected by the closed QML pane")


class _QtWorker(QtCore.QThread):
    """A QThread running `work`, as Amaze's engines have theirs."""

    def __init__(self, work) -> None:
        super().__init__()
        self._work = work

    def run(self) -> None:
        self._work()

    def join(self, seconds: int) -> None:
        self.wait(seconds * 1000)


class CleanupThreadTest(unittest.TestCase):
    """Python's cleanup deletes a Qt object nobody holds on the thread that runs it."""

    def setUp(self):
        self.turns = []    # what Houdini's loop calls every turn
        ui = types.SimpleNamespace(addEventLoopCallback=self.turns.append,
                                   removeEventLoopCallback=self.turns.remove)
        self.enterContext(mock.patch.object(hou, "ui", ui, create=True))
        self.enterContext(mock.patch.object(hou, "isUIAvailable", lambda: True))
        self.enterContext(mock.patch.object(debug, "_ui"))
        self.enterContext(mock.patch.object(workers, "_loop"))
        rc_calls.start()    # as the pane and every shelf tool do first
        self.addCleanup(gc.set_threshold, *gc.get_threshold())
        self.addCleanup(self.until_quiet)
        gc.set_threshold(2000, 2, 2)
        self.stop = threading.Event()
        self.addCleanup(self.stop.set)

    def until_quiet(self) -> None:
        """Houdini's loop, turning, until nothing is left for it to do."""
        self.stop.set()
        test_support.pump_until(lambda: [call() for call in list(self.turns)] == [])

    def left_over(self) -> list:
        """A Qt object only its own cycle holds, as a closed window can be: True once main deletes it."""
        deleted, held = [], QtCore.QObject()
        held.destroyed.connect(lambda *_: deleted.append(threading.current_thread() is threading.main_thread()),
                               QtCore.Qt.ConnectionType.DirectConnection)
        held.itself = held.objectName
        gc.collect()    # as old as a window that was open for a while
        for _ in range(3):
            gc.collect(1)    # the full cleanup, the only one that reaches it, is now due
        return deleted

    def test_qm37_a_qt_object_nobody_holds_is_never_deleted_on_a_thread_of_amaze(self):
        for kind in (lambda work: threading.Thread(target=work, daemon=True), _QtWorker):
            made = threading.Event()

            def work():
                self.lists = [[] for _ in range(len(gc.get_objects()) // 2)]    # Python cleans up by a share
                made.set()
                self.stop.wait(20)
            self.stop.clear()
            thread = kind(work)
            with self.subTest(type(thread).__name__), contextlib.ExitStack() as ends:
                ends.callback(thread.join, 20)    # a running QThread that is let go ends the process
                ends.callback(self.stop.set)
                deleted = self.left_over()
                workers.start(thread)
                self.assertTrue(made.wait(20), "premise: the thread ran")
                self.assertEqual(([], 1), (deleted, len(self.turns)), "deleted while the thread ran")
                self.turns[0]()
                self.assertEqual(([True], False), (deleted, gc.isenabled()),
                                 "(deleted by the main loop, the cleanup left to any thread)")
                self.until_quiet()
                self.assertEqual((True, []), (gc.isenabled(), self.turns), "not given back at the end")

    def test_qm38_the_cleanup_is_given_back_when_the_last_thread_has_ended(self):
        first, second = threading.Event(), threading.Event()
        for ends in (first, second):
            self.addCleanup(ends.set)
        threads = [threading.Thread(target=ends.wait, args=(20,), daemon=True) for ends in (first, second)]
        for thread in threads:
            workers.start(thread)
        self.assertEqual(1, len(self.turns), "asked for more than one call a turn")
        first.set()
        threads[0].join(20)
        self.turns[0]()
        self.assertFalse(gc.isenabled(), "given back with a thread still running")
        second.set()
        threads[1].join(20)
        self.turns[0]()
        self.assertEqual((True, []), (gc.isenabled(), self.turns))
        with self.subTest("turned off by someone else: it stays theirs"):
            self.addCleanup(gc.enable)
            gc.disable()
            workers.start(threading.Thread(target=int))
            self.assertEqual((False, []), (gc.isenabled(), self.turns))
            gc.enable()
        with self.subTest("a session without a UI has no loop to call it"), \
                mock.patch.object(hou, "isUIAvailable", lambda: False):
            workers.start(threading.Thread(target=int))
            self.assertTrue(gc.isenabled())


if __name__ == "__main__":
    unittest.main()
