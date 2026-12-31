"""Versions: one test per requirement in docs/requirements/versions.md."""

import os
import shutil
import types
import unittest
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")    # the first app picks the platform ▸p/first-app-picks-the-platform
from PySide6 import QtCore, QtWidgets  # noqa: E402
import hou  # noqa: E402

from amaze import messages, preview
from amaze.actions import materials as material_actions
from amaze.conversion.pictures import render_to_tile
from amaze.core import asset_files, asset_record, captures, documents, guard, library, library_db
from amaze.conversion import stored
from amaze.core import library_files, library_settings, notes, packages, texstore, usd_files, versions
from amaze.dialogs import versions_window
from amaze.pane import assets, saving
from amaze.render import asset_usd, husk_job, material_usd
from amaze.tests import faults, test_support

_app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])

MATERIALS = library_files.MATERIALS
GOLD, GLASS = "139888336889814930", "139888337058723210"    # two fixture materials
FIXED_DATE = types.SimpleNamespace(strftime=lambda *_args: "2026-11-24 10:00")
USD = material_usd.staged_for_version    # what a switch writes beside the version's files


def read(path: str) -> bytes:
    with open(path, "rb") as handle:
        return handle.read()


class StoreTest(unittest.TestCase):
    """A fixture library whose material GOLD has version 1 and version 2, two networks apart."""

    def setUp(self):
        test_support.reset_database_singletons()
        self.addCleanup(test_support.reset_database_singletons)
        patch = mock.patch.object(versions, "time", FIXED_DATE)    # a ledger row's date
        patch.start()
        self.addCleanup(patch.stop)
        self.prefs = self.library()

    def library(self):
        prefs = test_support.fixture_prefs(self)
        self.files = asset_files.asset_files_for(prefs, GOLD, MATERIALS)
        for number in (1, 2):
            self.network(b"network %d" % number, "builder %d" % number)
            self.assertEqual(number, versions.create_version(prefs, GOLD))
        return prefs

    def network(self, data: bytes, builder: str) -> None:
        """The material's network and builder on disk replaced, as a save over it writes them."""
        with open(self.files["mat"], "wb") as handle:
            handle.write(data)
        test_support.write_section(self.files["json"], asset_record.BUILDER,
                                   {"type": "subnet", "interface": builder, "values": {}})

    def archive(self, number: int, suffix: str) -> str:
        return os.path.join(versions.versions_dir(self.prefs, GOLD),
                            versions.file_stem(GOLD, number) + suffix)

    def ledger(self) -> str:
        return os.path.join(versions.versions_dir(self.prefs, GOLD), library_files.LEDGER)

    def builder(self, path: str) -> str:
        return asset_record.read(path)[asset_record.BUILDER].get("interface")

    def kept(self) -> dict:
        return {path: data for path, data in test_support.library_state(self.prefs.dir).items()
                if "/versions/" in path}

    def test_vs01_a_switch_keeps_what_no_version_holds_or_does_not_switch(self):
        self.network(b"edited", "edited")
        with open(self.files["thumbnail"], "wb") as handle:    # the edited material's own picture
            handle.write(b"its picture")
        before = test_support.library_state(self.prefs.dir)
        with test_support.full_disk_for(self.ledger()):
            self.assertFalse(versions.switch_active(self.prefs, GOLD, 1))
        self.assertEqual(before, test_support.library_state(self.prefs.dir))
        self.assertTrue(versions.switch_active(self.prefs, GOLD, 1))
        self.assertEqual((b"network 1", b"edited", "edited", b"its picture"), (
            read(self.files["mat"]), read(self.archive(3, ".mat")),
            self.builder(self.archive(3, ".json")), read(self.archive(3, ".png"))))
        self.assertEqual(read(self.archive(1, ".png")), read(self.files["thumbnail"]))
        model = library.MaterialLibrary(preferences=self.prefs)
        with open(self.files["thumbnail"], "wb") as handle:
            handle.write(b"a capture")
        captures.signal_capture_saved(GOLD)    # what a capture onto the tile ends with
        for number in (3, 1):
            self.assertTrue(model.switch_version(GOLD, number, USD))
        self.assertEqual(b"a capture", read(self.files["thumbnail"]))
        self.assertEqual(1, versions.active_version(self.prefs, GOLD), "premise: the files were compared once")
        was = os.stat(self.files["mat"]).st_mtime_ns
        with open(self.files["mat"], "wb") as handle:    # another save of the same size and time
            handle.write(b"network X")
        os.utime(self.files["mat"], ns=(was, was))
        self.assertTrue(versions.switch_active(self.prefs, GOLD, 2))
        self.assertEqual(b"network X", read(self.archive(4, ".mat")))

    def cut(self, act, disk) -> dict:
        """A new library's state after `act` ran on `disk` and the library was opened again."""
        self.prefs = self.library()
        library_db.guard_of(self.prefs).disk = disk
        try:
            act(self.prefs)
        except faults.Cut:
            pass
        faults.crash(self.prefs)
        return test_support.library_state(self.prefs.dir)

    def test_vs02_making_or_switching_a_version_is_applied_whole_or_not_at_all(self):
        for name, act in (("make", lambda prefs: versions.create_version(prefs, GOLD)),
                          ("switch", lambda prefs: versions.switch_active(prefs, GOLD, 1))):
            before = test_support.library_state(self.library().dir)
            counting = faults.FaultDisk()
            after = self.cut(act, counting)
            self.assertNotEqual(before, after, name)
            for torn in (False, True):
                for step in range(1, counting.steps + 1):
                    found = self.cut(act, faults.FaultDisk(cut_at=step, torn=torn))
                    self.assertIn(found, (before, after), "%s cut at step %d" % (name, step))
            for full_from in (1, 2, 3):
                self.assertEqual(before, self.cut(act, faults.FaultDisk(full_from=full_from)))
        self.prefs = self.library()
        held = faults.FaultDisk(busy=os.path.basename(self.files["mat"]))
        library_db.guard_of(self.prefs).disk = held
        self.assertTrue(versions.switch_active(self.prefs, GOLD, 1), "kept, waiting on the file")
        self.assertEqual((2, b"network 2"), (versions.active_version(self.prefs, GOLD),
                                             read(self.files["mat"])))
        held.free = True
        library_db.guard_of(self.prefs).recover()
        self.assertEqual(after, test_support.library_state(self.prefs.dir))

    def test_vs03_a_new_version_never_writes_over_a_version_file_on_disk(self):
        stray = self.archive(3, ".mat")
        with open(stray, "wb") as handle:
            handle.write(b"another computer's version 3")
        self.assertEqual(4, versions.create_version(self.prefs, GOLD))
        self.assertEqual(b"another computer's version 3", read(stray))
        self.assertEqual([1, 2, 4], [row["n"] for row in versions.list_versions(self.prefs, GOLD)])
        real = guard.Change.commit

        def raced(change, tell=None):    # another session makes its version between this read and commit
            if raced.once:
                raced.once = False
                self.assertEqual(5, versions.create_version(self.prefs, GOLD))
            return real(change, tell)
        raced.once = True
        with mock.patch.object(guard.Change, "commit", raced):
            self.assertEqual(6, versions.create_version(self.prefs, GOLD))
        self.assertEqual([1, 2, 4, 5, 6],
                         [row["n"] for row in versions.list_versions(self.prefs, GOLD)])

    def test_vs04_a_version_list_that_cannot_be_read_is_never_written_over(self):
        with open(self.ledger(), "wb") as handle:
            handle.write(b'{"active": 2, "versions": [')
        before = self.kept()
        self.network(b"edited", "edited")
        self.assertEqual(0, versions.create_version(self.prefs, GOLD))
        self.assertFalse(versions.keep_base(self.prefs, GOLD))
        self.assertFalse(versions.switch_active(self.prefs, GOLD, 1))
        self.assertFalse(versions.delete_version(self.prefs, GOLD, 1))
        self.assertEqual(before, self.kept())

    def test_vs05_losing_the_versions_never_touches_the_material(self):
        files = asset_files.asset_files_for(self.prefs, GLASS, MATERIALS)
        own = {kind: read(path) for kind, path in files.items() if os.path.exists(path)}
        self.assertEqual(1, versions.create_version(self.prefs, GLASS))
        os.remove(os.path.join(versions.versions_dir(self.prefs, GLASS), library_files.LEDGER))
        self.assertEqual((0, ""), (versions.version_count(self.prefs, GLASS),
                                   versions.active_version_name(self.prefs, GLASS)))
        shutil.rmtree(versions.versions_dir(self.prefs, GLASS))
        self.assertEqual(own, {kind: read(path) for kind, path in files.items()
                               if os.path.exists(path)})
        model = library.MaterialLibrary(preferences=self.prefs)
        ok, reason, created = material_actions.import_asset_to_scene(
            model, model.index(model.find_asset_row_by_id(GLASS), 0), target="mat")
        for node in created:
            self.addCleanup(test_support.drop_node, node)
        self.assertTrue(ok, reason)

    def test_vs06_deleting_a_version_takes_its_files_and_line_and_nothing_else(self):
        ledger = os.path.relpath(self.ledger(), self.prefs.dir).replace(os.sep, "/")
        before = test_support.library_state(self.prefs.dir)
        gone = {path for path in before if "/%s." % versions.file_stem(GOLD, 1) in path}
        self.assertEqual(3, len(gone), "premise: version 1 has its network, builder and picture")
        self.assertTrue(versions.delete_version(self.prefs, GOLD, 1))
        after = test_support.library_state(self.prefs.dir)
        trashed = {path for path in after if path.startswith(guard.TRASH_DIR + "/")}
        self.assertEqual([2], [row["n"] for row in versions.list_versions(self.prefs, GOLD)])
        self.assertEqual({path: data for path, data in before.items() if path not in gone | {ledger}},
                         {path: data for path, data in after.items()
                          if path not in trashed | {ledger}})
        self.assertEqual(sorted(before[path] for path in gone),
                         sorted(after[path] for path in trashed))

    def listed_in_place(self) -> bool:
        """Whether every version the list names has all of its files: none has a companion here."""
        return all(os.path.exists(self.archive(row["n"], suffix))
                   for row in versions.list_versions(self.prefs, GOLD)
                   for suffix in (".mat", ".json", ".png"))

    def test_vs07_deleting_a_version_is_applied_whole_or_not_at_all(self):
        def act(prefs):
            return versions.delete_version(prefs, GOLD, 1)
        before = test_support.library_state(self.library().dir)
        counting = faults.FaultDisk()
        after = self.cut(act, counting)
        self.assertNotEqual(before, after)
        for torn in (False, True):
            for step in range(1, counting.steps + 1):
                found = self.cut(act, faults.FaultDisk(cut_at=step, torn=torn))
                self.assertIn(found, (before, after), "cut at step %d" % step)
                self.assertTrue(self.listed_in_place(), "cut at step %d" % step)
        for full_from in range(1, counting.writes + 1):    # the disk full from each write on
            self.assertEqual(before, self.cut(act, faults.FaultDisk(full_from=full_from)))
            self.assertTrue(self.listed_in_place())
        for busy in [versions.file_stem(GOLD, 1) + suffix
                     for suffix in library_files.VERSION_SUFFIXES] + [library_files.LEDGER]:
            self.prefs = self.library()
            held = faults.FaultDisk(busy=busy)
            library_db.guard_of(self.prefs).disk = held
            self.assertTrue(act(self.prefs), "kept, waiting on %s" % busy)
            held.free = True
            library_db.guard_of(self.prefs).recover()
            self.assertEqual(after, test_support.library_state(self.prefs.dir), busy)
            self.assertTrue(self.listed_in_place(), "%s held" % busy)

    def test_vs11_a_switch_keeps_the_materials_name_category_tags_and_comments(self):
        held = library_db.document(self.prefs, MATERIALS)
        held.edit("assets", GOLD, name="Current", categories=["Metal"], tags=["shiny"])
        self.assertTrue(library_db.save(self.prefs, MATERIALS))
        key = notes.note_key("material", GOLD)
        self.assertTrue(notes.set_note(self.prefs, key, [{"t": "text", "text": "keep me"}]))
        self.files = asset_files.asset_files_for(self.prefs, GOLD, MATERIALS)    # renamed with it
        row, metadata = held.get("assets", GOLD), asset_record.read(self.files["json"])["metadata"]
        self.assertEqual("Current", metadata.get("name"))
        self.assertTrue(versions.switch_active(self.prefs, GOLD, 1))
        test_support.reset_database_singletons()
        self.assertEqual(("builder 1", metadata), (self.builder(self.files["json"]),
                                                   asset_record.read(self.files["json"])["metadata"]))
        self.assertEqual(row, library_db.document(self.prefs, MATERIALS).get("assets", GOLD))
        self.assertEqual("keep me", notes.note_for(self.prefs, key)["items"][0]["text"])

    def test_vs12_deleting_the_version_in_use_first_selects_the_newest_left(self):
        model = library.MaterialLibrary(preferences=self.prefs)
        network = read(self.archive(1, ".mat"))
        os.remove(self.archive(1, ".mat"))    # version 1 cannot be put on the material
        before = test_support.library_state(self.prefs.dir)
        self.assertFalse(model.delete_version(GOLD, 2, USD))
        self.assertEqual(before, test_support.library_state(self.prefs.dir))
        with open(self.archive(1, ".mat"), "wb") as handle:
            handle.write(network)
        with mock.patch.object(model, "switch_version", wraps=model.switch_version) as select:
            self.assertTrue(model.delete_version(GOLD, 2, USD))
        select.assert_called_once_with(GOLD, 1, USD)
        self.assertEqual((b"network 1", [1], 1), (
            read(self.files["mat"]), [entry["n"] for entry in versions.list_versions(self.prefs, GOLD)],
            versions.active_version(self.prefs, GOLD)))

    def moved_rows(self) -> tuple:
        """(a new library's model, the material whose row GOLD's takes once `peer_adds` is merged)."""
        self.prefs = self.library()
        model = library.MaterialLibrary(preferences=self.prefs)
        row = model.find_asset_row_by_id(GOLD)
        self.assertLess(0, row, "premise: a material sorts before GOLD")
        other = str(model.assets[row - 1].mat_id)
        for number in (1, 2, 3):    # version 2 is not in use, so a delete would take it
            self.assertEqual(number, versions.create_version(self.prefs, other))
        return model, other

    def peer_adds(self) -> None:
        """Another computer saves a material sorting first; a change here waits, so a save merges it."""
        peer = documents.Library(self.prefs.dir, test_support.FIXTURE_USER).document(MATERIALS)
        peer.put("assets", "PEER", {"name": "!first"})
        self.assertTrue(peer.save())
        library_db.document(self.prefs, MATERIALS).edit("assets", GLASS, tags=["new"])

    def numbers(self, mat_id: str) -> list:
        return [entry["n"] for entry in versions.list_versions(self.prefs, mat_id)]

    def test_vs65_a_version_action_keeps_to_its_material_when_the_rows_move(self):
        with self.subTest("the switch before the delete merges the other computer's save"):
            model, other = self.moved_rows()
            row = model.find_asset_row_by_id(GOLD)
            self.peer_adds()
            self.assertTrue(model.delete_version(GOLD, 2, USD))
            self.assertEqual((other, [1, 2, 3], [1]), (
                str(model.assets[row].mat_id), self.numbers(other), self.numbers(GOLD)))
            self.assertEqual("Version 1", model.data(model.index(
                model.find_asset_row_by_id(GOLD), 0), model.ActiveVersionRole))
        with self.subTest("the merge comes while the question is open"):
            model, other = self.moved_rows()
            row = model.find_asset_row_by_id(GOLD)

            def answer(_text, **_how):
                self.peer_adds()
                self.assertTrue(library_db.save(self.prefs, MATERIALS))
                model.apply_refresh()
                self.assertEqual(other, str(model.assets[row].mat_id), "premise: the rows moved")
                return 0
            with mock.patch.object(hou, "ui", types.SimpleNamespace(displayMessage=answer),
                                   create=True):
                shown = assets.Assets(None).delete_version(model, GOLD, 2)
            self.assertEqual(([1, 2, 3], [1], [1]), (
                self.numbers(other), self.numbers(GOLD), [entry["n"] for entry in shown["listed"]]))

    def test_vs13_a_capture_on_the_tile_is_the_picture_of_the_version_in_use(self):
        model = library.MaterialLibrary(preferences=self.prefs)
        row = model.find_asset_row_by_id(GOLD)
        with open(model.capture_path(row), "wb") as handle:
            handle.write(b"a capture")
        captures.signal_capture_saved(model.tile_key(row))    # what a capture tells every model
        self.assertTrue(model.switch_version(GOLD, 1, USD))
        self.assertTrue(model.switch_version(GOLD, 2, USD))
        self.assertEqual(b"a capture", read(model.capture_path(row)))

    def test_vs20_select_puts_the_whole_version_on_the_material(self):
        os.remove(self.files["thumbnail"])
        self.network(b"network 3", "builder 3")
        companion, net = test_support.put(os.path.dirname(self.files["cop"]), os.path.basename(
            self.files["cop"]), b"cops of 3"), {"name": "plate", "type": "copnet"}
        library_db.document(self.prefs, MATERIALS).edit("assets", GOLD, cop_net=net)
        self.assertTrue(library_db.save(self.prefs, MATERIALS))
        self.assertEqual(3, versions.create_version(self.prefs, GOLD))
        model, grid, shown = library.MaterialLibrary(preferences=self.prefs), QtCore.QSortFilterProxyModel(), []
        row = model.find_asset_row_by_id(GOLD)
        grid.setSourceModel(model)
        assets.Assets(types.SimpleNamespace(ui=types.SimpleNamespace(    # the window's host records it
            open_versions=lambda *opened: shown.append(opened)))).open_versions(
                grid.mapFromSource(model.index(row, 0)), grid, model)
        answer, before = shown[0][3], test_support.library_state(self.prefs.dir)
        with mock.patch.object(model, "switch_version", wraps=model.switch_version) as select:
            answer(None)    # Cancel
        self.assertEqual(([], before), (select.call_args_list, test_support.library_state(self.prefs.dir)))
        answer(2)    # Select on version 2
        self.assertEqual((b"network 2", "builder 2", read(self.archive(2, ".png")), False, {}), (
            read(self.files["mat"]), self.builder(self.files["json"]),
            read(self.files["thumbnail"]), os.path.exists(companion), model._assets[row].cop_net))
        answer(3)
        self.assertEqual((b"network 3", "builder 3", False, b"cops of 3", net, net), (
            read(self.files["mat"]), self.builder(self.files["json"]),
            os.path.exists(self.files["thumbnail"]), read(companion), model._assets[row].cop_net,
            library_db.guard_of(self.prefs).read(MATERIALS).document["assets"][GOLD]["cop_net"]))
        peer = documents.Library(self.prefs.dir, test_support.FIXTURE_USER).document(MATERIALS)
        peer.put("assets", "PEER", {"name": "Peer material"})    # another session's save
        self.assertTrue(peer.save())
        with mock.patch.object(library_db, "_call_listeners") as told:
            self.assertTrue(versions.switch_active(self.prefs, GOLD, 2))
        told.assert_any_call(library_db.key_of(self.prefs), MATERIALS)
        self.assertEqual(library_files.VERSION, library_files.classify(os.path.relpath(
            self.archive(3, library_files.COMPANION_TAIL + ".mat"), self.prefs.dir))[0])
        self.network(b"saved over with Versions off", "off")    # the list still says 2 is in use
        model, opened = library.MaterialLibrary(preferences=self.prefs), []
        pane = types.SimpleNamespace(ui=types.SimpleNamespace(
            open_versions=lambda *asked: opened.append(asked[-1])))
        assets.Assets(pane).open_versions(
            model.index(model.find_asset_row_by_id(GOLD), 0),
            types.SimpleNamespace(mapToSource=lambda index: index), model)
        opened[0](2)
        self.assertEqual((b"network 2", "builder 2"),
                         (read(self.files["mat"]), self.builder(self.files["json"])),
                         "Select on the version marked in use left the saved-over network")
        with mock.patch.object(versions, "switch_active") as switched:
            opened[0](2)    # the material holds it now: nothing to put on it
        switched.assert_not_called()

    def test_vs40_a_version_is_selected_while_a_rename_of_the_material_waits_to_be_saved(self):
        def usd(prefs, mat, _number):
            return asset_usd.staged(prefs, mat.mat_id, MATERIALS, lambda folder, path: test_support.put(
                folder, os.path.basename(path), b"its usd"))
        model = library.MaterialLibrary(preferences=self.prefs)
        with library_db.library_for(self.prefs).holding():
            library_db.document(self.prefs, MATERIALS).edit("assets", GOLD, name="Renamed")
        self.assertTrue(model.switch_version(GOLD, 1, usd))
        self.files = asset_files.asset_files_for(self.prefs, GOLD, MATERIALS)
        own = os.path.dirname(self.files["mat"])
        self.assertEqual(("Renamed__" + GOLD, b"network 1", b"its usd"), (
            os.path.basename(own), read(self.files["mat"]), read(os.path.join(own, GOLD + ".usd"))))
        self.assertEqual([], [name for name in os.listdir(own) if name.endswith(guard.SCRATCH)])

    def test_vs21_a_metadata_change_makes_no_version(self):
        library_db.document(self.prefs, MATERIALS).edit(
            "assets", GOLD, name="Renamed", categories=["Wood"], tags=["new"])
        self.assertTrue(library_db.save(self.prefs, MATERIALS))
        self.assertTrue(notes.set_note(self.prefs, notes.note_key("material", GOLD),
                                       [{"t": "text", "text": "a comment"}]))
        self.files = asset_files.asset_files_for(self.prefs, GOLD, MATERIALS)    # renamed with it
        self.assertEqual("Renamed", asset_record.read(self.files["json"])["metadata"]["name"])
        self.assertTrue(versions.keep_base(self.prefs, GOLD))
        self.assertEqual(2, versions.version_count(self.prefs, GOLD))

    def test_vs22_a_render_goes_into_the_active_version_while_it_holds_the_material(self):
        model, jobs = library.MaterialLibrary(preferences=self.prefs), husk_job.Jobs()
        with mock.patch.object(husk_job, "jobs", jobs):
            material_actions.connect(model)    # a finished render reaches the model, as in a panel
        self.assertTrue(model.switch_version(GOLD, 1, USD))
        other = read(self.archive(2, ".png"))
        with open(self.files["thumbnail"], "wb") as handle:
            handle.write(b"a fresh render")
        jobs.thumbnailWritten.emit(GOLD)    # what the render queue tells of a picture it wrote
        self.assertEqual((b"a fresh render", other),
                         (read(self.archive(1, ".png")), read(self.archive(2, ".png"))))
        self.network(b"saved over with Versions off", "off")
        with open(self.files["thumbnail"], "wb") as handle:
            handle.write(b"its render")
        jobs.thumbnailWritten.emit(GOLD)
        self.assertEqual(b"a fresh render", read(self.archive(1, ".png")))

    def delete_answered(self, model, number: int, answer: int) -> tuple:
        """(the questions asked, the question the window shows next) for Delete on `number`."""
        asked = []

        def message(text, **how):
            asked.append((text, how["help"], how["buttons"]))
            return answer
        with mock.patch.object(hou, "ui", types.SimpleNamespace(displayMessage=message),
                               create=True):
            shown = assets.Assets(None).delete_version(model, GOLD, number)
        return asked, shown

    def test_vs28_delete_asks_first_and_names_the_version(self):
        model = library.MaterialLibrary(preferences=self.prefs)
        asked, shown = self.delete_answered(model, 1, 1)
        self.assertEqual([(messages.VERSION_DELETE_CONFIRM % "Version 1",
                           messages.HELP_DELETE_VERSION % guard.TRASH_DAYS,
                           messages.BUTTONS_DELETE)], asked)
        self.assertEqual([1, 2], [entry["n"] for entry in shown["listed"]])
        self.assertEqual([1, 2], [row["n"] for row in versions.list_versions(self.prefs, GOLD)])

    def test_vs29_after_a_delete_the_versions_left_are_listed_and_no_number_is_given_again(self):
        self.assertEqual(3, versions.create_version(self.prefs, GOLD))
        model = library.MaterialLibrary(preferences=self.prefs)
        state = versions_window.VersionsState(question={
            "listed": versions.list_versions(self.prefs, GOLD), "active": 3})
        self.addCleanup(state.deleteLater)
        changes = []
        state.rows.rowsRemoved.connect(lambda _parent, first, last: changes.append(("-", first, last)))
        state.rows.rowsInserted.connect(lambda _parent, first, last: changes.append(("+", first, last)))
        _asked, shown = self.delete_answered(model, 3, 0)
        state.reasked(shown)
        self.assertEqual((["Version 2", "Version 1"], 2, [("-", 0, 0)]), (
            [row["name"] for row in state.rows.rows], state.picked, changes))
        self.assertEqual(4, versions.create_version(self.prefs, GOLD), "deleted version 3's number")

    def test_vs30_delete_is_off_while_one_version_is_left(self):
        listed = versions.list_versions(self.prefs, GOLD)
        state = versions_window.VersionsState(question={"listed": listed, "active": 2})
        self.addCleanup(state.deleteLater)
        self.assertTrue(state.deletable)
        state.reasked({"listed": listed[1:], "active": 2})
        self.assertFalse(state.deletable)

    def said_on_a_full_disk(self, act) -> list:
        """The messages shown by `act(the pane's assets, the model)` once the disk is full."""
        model = library.MaterialLibrary(preferences=self.prefs)
        said = []

        def message(text, **_how):
            said.append(text)
            return 0
        with mock.patch.object(hou, "ui", types.SimpleNamespace(displayMessage=message),
                               create=True):
            library_db.guard_of(self.prefs).disk = faults.FaultDisk(full_from=1)
            act(assets.Assets(None), model)
        return said

    def test_vs31_a_select_that_could_not_be_done_says_so_and_names_the_version(self):
        with mock.patch.object(library_db.debug, "alert") as alert, \
                mock.patch.object(library_db.debug, "status") as status:
            said = self.said_on_a_full_disk(
                lambda pane, model: pane.select_version(model, GOLD, 1))
        self.assertEqual(([], []), (alert.call_args_list, said), "the save alert was shown")
        status.assert_called_once_with(messages.VERSION_NOT_SELECTED_BECAUSE
                                       % ("Version 1", "the disk is full"))
        self.assertEqual(2, versions.active_version(self.prefs, GOLD))

    def test_vs39_a_version_or_material_in_another_amazes_format_is_not_selected_or_kept(self):
        model, record = library.MaterialLibrary(preferences=self.prefs), self.archive(1, ".json")
        self.network(b"edited", "edited")    # a select would keep this as a version first
        held, this = read(record), b'"format": %d' % asset_record.FORMAT
        for form, why in ((2, messages.SAVED_BY_OLDER), (None, messages.SAVED_BY_OLDER),
                          (asset_record.FORMAT + 1, messages.SAVED_BY_NEWER)):
            if form is None:
                os.remove(record)
            else:
                test_support.put(*os.path.split(record), held.replace(this, b'"format": %d' % form))
            before = test_support.library_state(self.prefs.dir)
            with mock.patch.object(library_db.debug, "status") as status:
                self.assertFalse(model.switch_version(GOLD, 1, USD))
            status.assert_called_once_with(messages.VERSION_NOT_SELECTED_BECAUSE % ("Version 1", why))
            self.assertEqual(before, test_support.library_state(self.prefs.dir), str(form))
            test_support.put(*os.path.split(record), held)
        test_support.put(*os.path.split(self.files["json"]), held.replace(this, b'"format": 2'))
        before = test_support.library_state(self.prefs.dir)
        made = versions.create_version(self.prefs, GOLD)
        self.assertEqual((0, messages.SAVED_BY_OLDER), (int(made), made.why))
        self.assertEqual(before, test_support.library_state(self.prefs.dir))

    def test_vs32_a_delete_that_could_not_be_done_says_so_and_lists_the_versions_as_they_are(self):
        shown = []
        said = self.said_on_a_full_disk(
            lambda pane, model: shown.append(pane.delete_version(model, GOLD, 1)))
        self.assertEqual([messages.VERSION_DELETE_CONFIRM % "Version 1",
                          messages.VERSION_NOT_DELETED % "Version 1"], said)
        self.assertEqual(([1, 2], 2), ([entry["n"] for entry in shown[0]["listed"]],
                                       shown[0]["active"]))

    def test_vs34_a_render_running_at_a_switch_goes_to_the_version_it_was_made_for(self):
        look = b"the look of version 2"

        def capture(model, row):
            test_support.put(os.path.dirname(model.capture_path(row)), GOLD + ".png", b"a capture")
            captures.signal_capture_saved(model.tile_key(row))

        def switch(number):
            return lambda model, row: self.assertTrue(model.switch_version(GOLD, number, USD))

        def delete(model, row):
            self.assertTrue(model.delete_version(GOLD, 2, USD))
        own = read(self.archive(1, ".png"))
        for steps, tile, first, second in (    # what is done while version 2's render runs, then each picture
                ((switch(1),), own, own, look),
                ((switch(1), capture), b"a capture", b"a capture", look),
                ((switch(1), switch(2)), look, own, look),
                ((switch(1), switch(2), capture), b"a capture", own, b"a capture"),
                ((delete,), own, own, None)):
            self.prefs = self.library()
            model, jobs = library.MaterialLibrary(preferences=self.prefs), husk_job.Jobs()
            with mock.patch.object(husk_job, "jobs", jobs):
                material_actions.connect(model)    # its signals reach the render queue, as in a panel
            job_dir = test_support.scratch_dir("amaze_job_")
            self.addCleanup(shutil.rmtree, job_dir, True)
            jobs._running = job = husk_job.HuskJob(
                {"renderer": "Karma", "ocio": None, "user": test_support.FIXTURE_USER}, job_dir,
                [(GOLD, self.files["thumbnail"])])
            test_support.put(job_dir, "f1.exr", b"exr")
            for step in steps:
                step(model, model.find_asset_row_by_id(GOLD))
            with mock.patch.object(render_to_tile, "exr_to_png", lambda exr, out, *_rest: test_support.put(
                    os.path.dirname(out), os.path.basename(out), look)):
                jobs._frame_done(job, 1)    # husk finished the frame after all that
            kept = self.archive(2, ".png")
            self.assertEqual((tile, first, second), (
                read(self.files["thumbnail"]), read(self.archive(1, ".png")),
                read(kept) if os.path.exists(kept) else None), "after %d steps" % len(steps))

    def with_textures(self, number: int, *names) -> list:
        """The material saved as version `number` with the files `names` as its textures: its list."""
        for name in names:
            test_support.put(os.path.dirname(self.files["mat"]), "textures/" + name, name.encode())
        listed = [texstore.OWN_PREFIX + "textures/" + name for name in names]
        self.network(b"network %d" % number, "builder %d" % number)
        held = library_db.document(self.prefs, MATERIALS)
        row = {field: value for field, value in held.get("assets", GOLD).items() if field != "textures"}
        held.put("assets", GOLD, dict(row, textures=listed) if listed else row)    # as a save does
        self.assertEqual(number, versions.create_version(self.prefs, GOLD))
        return listed

    def from_an_earlier_amaze(self, *numbers) -> None:
        """The records of versions `numbers` as an Amaze before VS-36 wrote them: no texture list."""
        for number in numbers:
            record = asset_record.read(self.archive(number, ".json"))
            test_support.put(*os.path.split(self.archive(number, ".json")), asset_record.encode(
                {"format": 2, "builder": record[asset_record.BUILDER]}))

    def listed(self, model) -> tuple:
        """The material's texture list: in the model, the database, its record and an export."""
        asset = model.assets[model.find_asset_row_by_id(GOLD)]
        packed, = packages.collect_assets(model, lambda: [asset])
        self.assertEqual([], packed["missing_textures"])
        return (asset.get_as_dict().get("textures"),
                library_db.guard_of(self.prefs).read(MATERIALS).document["assets"][GOLD].get("textures"),
                asset_record.read(self.files["json"])["metadata"].get("textures"),
                sorted(packed["textures"]))

    def test_vs36_select_puts_the_versions_own_texture_list_on_the_material(self):
        lists = {3: self.with_textures(3, "brick.png"),
                 4: self.with_textures(4, "oak.png", "bark1001.png"), 5: self.with_textures(5)}
        model = library.MaterialLibrary(preferences=self.prefs)
        for number in (3, 4, 5, 4):
            self.assertTrue(model.switch_version(GOLD, number, USD))
            self.assertEqual((lists[number],) * 3 + (sorted(lists[number]),), self.listed(model),
                             "version %d" % number)
        self.assertEqual([1, 2, 3, 4, 5], self.numbers(GOLD), "a switch made a version")

    def test_vs37_an_update_lists_every_file_not_amazes_own_for_a_version_without_a_list(self):
        own = os.path.dirname(self.files["mat"])
        test_support.put(own, "4K/wood.png", b"in place")    # outside `textures`
        library_db.document(self.prefs, MATERIALS).edit("assets", GOLD, textures=[
            texstore.OWN_PREFIX + "4K/wood.png"])
        self.assertTrue(library_db.save(self.prefs, MATERIALS))
        self.with_textures(3, "brick.png", "pack/oak.png")    # saved over: the row lists it no more
        self.with_textures(4)
        for name in ("comments/" + "a" * 32 + ".png", GOLD + ".usd", GOLD + ".usd.textures/baked.png",
                     "versions/note.txt", ".DS_Store", "textures/.DS_Store",    # Amaze's, the system's
                     "textures/oak.png.x1.writing"):    # and a write that stopped
            test_support.put(own, name, b"no texture")
        self.from_an_earlier_amaze(1)
        os.remove(self.archive(2, ".json"))    # as Check Library may put one back in the list
        test_support.put(*os.path.split(self.archive(3, ".json")), b"{ damaged")
        test_support.updated(self, self.prefs)
        self.assertEqual(b"{ damaged", read(self.archive(3, ".json")))
        model = library.MaterialLibrary(preferences=self.prefs)
        whole = [texstore.OWN_PREFIX + name
                 for name in ("4K/wood.png", "textures/brick.png", "textures/pack/oak.png")]
        self.assertEqual([whole, whole, []], [asset_record.read(self.archive(number, ".json"))[
            asset_record.METADATA]["textures"] for number in (1, 2, 4)])
        for number in (1, 4, 2, 1):
            self.assertTrue(model.switch_version(GOLD, number, USD))
            wanted = [] if number == 4 else whole
            self.assertEqual((wanted,) * 4, self.listed(model), "version %d" % number)
        self.assertEqual([1, 2, 3, 4], self.numbers(GOLD), "a switch made a version")

    def test_vs38_a_material_that_still_is_an_earlier_amazes_version_gets_no_extra_one(self):
        self.with_textures(3, "brick.png")
        oak = self.with_textures(4, "oak.png")
        self.from_an_earlier_amaze(1, 2, 3, 4)
        test_support.updated(self, self.prefs)
        self.assertEqual(4, versions.active_version(self.prefs, GOLD), "as it was saved")
        model = library.MaterialLibrary(preferences=self.prefs)
        whole = [texstore.OWN_PREFIX + "textures/" + name for name in ("brick.png", "oak.png")]
        for number in (3, 4, 1, 3):
            self.assertTrue(model.switch_version(GOLD, number, USD))
            self.assertEqual(oak if number == 4 else whole, self.listed(model)[0])
            self.assertEqual(number, versions.active_version(self.prefs, GOLD))
            self.assertTrue(versions.keep_base(self.prefs, GOLD))    # what a save over does first
        library_db.document(self.prefs, MATERIALS).edit("assets", GOLD, textures=oak)
        self.assertTrue(library_db.save(self.prefs, MATERIALS))    # an earlier Select left the last save's list
        self.from_an_earlier_amaze(1, 2, 3, 4)
        test_support.updated(self, self.prefs)
        self.assertEqual(3, versions.active_version(self.prefs, GOLD), "as Select put it")
        self.assertEqual((whole,) * 4, self.listed(library.MaterialLibrary(preferences=self.prefs)))
        self.assertTrue(versions.keep_base(self.prefs, GOLD))
        self.assertEqual([1, 2, 3, 4], self.numbers(GOLD))


class TileMarkTest(unittest.TestCase):
    """The Amaze pane on the fixture library, its Materials grid: GOLD keeps two versions, GLASS one."""

    def test_vs33_a_tile_shows_the_versions_mark_where_its_material_has_two_versions_or_more(self):
        counts = {GOLD: 2, GLASS: 1}
        with mock.patch.object(versions, "version_count", lambda _prefs, mat_id: counts.get(mat_id, 0)), \
                mock.patch.object(versions, "stored_ids", lambda _prefs: set(counts)):
            panel = test_support.fixture_qml_pane(self)
            panel.pane.choose_tab("material")
            QtWidgets.QApplication.processEvents()
            model = panel.pane.material_model
            names = {model.data(model.index(model.find_asset_row_by_id(key), 0)): key for key in counts}
            marked, cut, items = {}, {}, [panel.view.rootObject()]
            while items:    # the item tree: a view's delegates have no QObject parent to find them by
                item = items.pop()
                items.extend(item.childItems())
                marks = item.property("lineMarks")
                if marks is not None and item.property("model").property("display") in names:
                    key, marks, drawn = (names[item.property("model").property("display")],
                                         marks, item.property("drawn").toVariant())
                    marked[key] = any(mark["file"] == "tile/versions" for mark in marks)
                    line = next(t for t in item.childItems() if t.property("text") == item.property("subtitle"))
                    cut[key] = round(drawn["pad"] + item.property("side") - marks[-1]["right"]
                                     - drawn["text_inset"] - line.x() - line.width(), 3)
        self.assertEqual(({GOLD: True, GLASS: False}, {GOLD: 0, GLASS: 0}), (marked, cut),
                         "(the versions mark; the second line ends a text inset before the left-most mark)")


class SavedOverTest(unittest.TestCase):
    """GOLD loaded into the scene, changed and saved over, as Update Existing does."""

    def setUp(self):
        test_support.pin_env(self, "OCIO", "/dev/null")    # the save checks it; nothing renders
        test_support.reset_database_singletons()
        self.addCleanup(test_support.reset_database_singletons)
        self.prefs = test_support.fixture_prefs(self)
        self.prefs.render_on_import = 0
        self.model = library.MaterialLibrary(preferences=self.prefs)
        self.row = self.model.find_asset_row_by_id(GOLD)
        ok, reason, created = material_actions.import_asset_to_scene(
            self.model, self.model.index(self.row, 0), target="mat")
        self.assertTrue(ok, reason)
        for node in created:
            self.addCleanup(test_support.drop_node, node)
        self.node = next(node for node in created if node.userData("assetlib_id") == GOLD)
        self.mat = self.model.asset_files(GOLD)["mat"]

    def change(self) -> bytes:
        """A value of the scene node changed; the material's network on disk as it was."""
        parm = next(child.parm("specular_roughness") for child in self.node.allSubChildren()
                    if child.parm("specular_roughness") is not None)
        parm.set(parm.eval() / 2 + 0.25)
        return read(self.mat)

    def save_over(self):
        return material_actions.update_asset_content(self.model, self.row, self.node)

    def count(self) -> tuple:
        return (versions.version_count(self.prefs, GOLD), versions.active_version(self.prefs, GOLD))

    def test_vs10_a_save_over_keeps_the_old_material_as_a_version_or_is_refused(self):
        old = self.change()
        self.assertTrue(self.save_over())
        self.assertEqual((2, 2), self.count())
        self.assertEqual((old, read(self.mat)), tuple(read(os.path.join(versions.versions_dir(
            self.prefs, GOLD), versions.file_stem(GOLD, number) + library_files.NETWORK_SUFFIX))
            for number in (1, 2)))
        self.node.createNode("null", "added")
        self.assertTrue(self.save_over())
        self.assertEqual((3, 3), self.count())
        self.assertTrue(library_settings.set_allow_overwrite(self.prefs, False))
        self.change()
        self.assertTrue(self.save_over())
        self.assertTrue(library_settings.set_allow_overwrite(self.prefs, True))
        unkept = self.change()
        library_db.flush(self.prefs)
        before = test_support.library_state(self.prefs.dir)
        with test_support.full_disk_for(os.path.join(
                versions.versions_dir(self.prefs, GOLD), library_files.LEDGER)):
            with self.assertRaises(material_actions.UpdateRefused) as refused:
                self.save_over()
        self.assertEqual(messages.UPDATE_REFUSED_NOT_KEPT, str(refused.exception))
        library_db.flush(self.prefs)    # nothing of the save over waits for the timer either
        self.assertEqual(before, test_support.library_state(self.prefs.dir), "the message says nothing changed")
        self.assertEqual((unkept, (3, 0)), (read(self.mat), self.count()))    # VS-35: none in use
        for keeps in (True, False):    # a newer Amaze updated the library meanwhile: said as that alone
            self.assertTrue(library_settings.set_allow_overwrite(self.prefs, keeps))
            number, *others = library_settings.THIS_AMAZE
            others = dict(zip(list(stored.STORES)[1:], others))
            test_support.set_library_version(self.prefs.dir, number + 1, **others)
            before = test_support.library_state(self.prefs.dir)
            with mock.patch.object(library_db.debug, "refuse") as told, \
                    mock.patch.object(library_db.debug, "alert"):
                self.assertFalse(self.save_over())
            self.assertEqual(before, test_support.library_state(self.prefs.dir))
            told.assert_called_once_with(messages.LIBRARY_FORMAT_AHEAD_READ_ONLY)
            test_support.set_library_version(self.prefs.dir, number, **others)
            library_db.refresh(self.prefs)
        make = versions.create_version

        def updated_first(*args):    # between the material's own files and its new version
            test_support.set_library_version(self.prefs.dir, number + 1, **others)
            return make(*args)
        self.assertTrue(library_settings.set_allow_overwrite(self.prefs, True))
        self.assertTrue(versions.keep_base(self.prefs, GOLD), "premise: a version holds the material")
        with mock.patch.object(versions, "create_version", updated_first), \
                mock.patch.object(library_db.debug, "refuse") as told, \
                mock.patch.object(library_db.debug, "alert"):
            self.assertFalse(self.save_over().no_version, "a reason that reads as the material's")
        told.assert_called_with(messages.LIBRARY_FORMAT_AHEAD_READ_ONLY)

    def test_vs24_after_a_switch_saving_over_is_not_refused(self):
        self.change()
        self.assertTrue(self.save_over())
        self.assertTrue(self.model.switch_version(GOLD, 1, USD))
        self.change()
        self.assertTrue(self.save_over())

    def roughness(self):
        """The specular roughness the material's `<id>.usd` holds; None with no file."""
        path = os.path.splitext(self.mat)[0] + ".usd"
        values = test_support.usd_material(path)[1] if os.path.isfile(path) else {}
        return next((round(value, 4) for name, value in values.items()
                     if name.endswith(".specular_roughness")), None)

    def test_vs25_select_writes_the_materials_usd_from_that_version(self):
        first = next(child.parm("specular_roughness").eval() for child in self.node.allSubChildren()
                     if child.parm("specular_roughness") is not None)
        self.change()
        self.assertTrue(self.save_over())
        second = self.roughness()
        assets.Assets(None).select_version(self.model, GOLD, 1)
        self.assertEqual((round(first / 2 + 0.25, 4), round(first, 4)), (second, self.roughness()))
        self.assertEqual(([], []), (
            test_support.usd_material(os.path.splitext(self.mat)[0] + ".usd")[3],
            [name for name in os.listdir(versions.versions_dir(self.prefs, GOLD)) if ".usd" in name]))

        def recorded():
            return library_db.guard_of(self.prefs).read(MATERIALS).document.get("no_usd", {}).get(GOLD, {}).get("why")
        with mock.patch.object(preview, "write_material", side_effect=usd_files.NotWritten("no surface")):
            assets.Assets(None).select_version(self.model, GOLD, 2)
        self.assertEqual((None, "no surface"), (self.roughness(), recorded()))
        assets.Assets(None).select_version(self.model, GOLD, 1)
        self.assertEqual((round(first, 4), None), (self.roughness(), recorded()))
        with mock.patch.object(preview, "write_material", side_effect=usd_files.NotWritten("no surface")), \
                test_support.full_disk_for(os.path.join(self.prefs.dir, MATERIALS)):
            self.model.switch_version(GOLD, 2, USD)
        self.assertEqual((round(first, 4), None, None), (
            self.roughness(), recorded(), usd_files.listed(self.prefs, MATERIALS, GOLD)), "a switch not saved")
        self.assertTrue(self.model.delete_version(GOLD, 1, USD))    # the one in use: version 2 takes its place
        self.assertEqual((second, None), (self.roughness(), recorded()))

    def test_vs26_with_versions_off_a_save_over_makes_no_version(self):
        self.change()
        self.assertTrue(self.save_over())
        kept = {path: data for path, data in test_support.library_state(self.prefs.dir).items()
                if "/versions/" in path}
        self.assertTrue(library_settings.set_allow_overwrite(self.prefs, False))
        old = self.change()
        self.assertTrue(self.save_over())
        self.assertNotEqual(old, read(self.mat))
        self.assertEqual(kept, {path: data for path, data in test_support.library_state(
            self.prefs.dir).items() if "/versions/" in path})

    def test_vs55_a_save_over_whose_new_version_is_not_written_says_so_every_time(self):
        self.change()
        self.assertTrue(self.save_over())
        said, name = [], self.model.assets[self.row].name
        ui = types.SimpleNamespace(displayMessage=lambda text, **how: said.append((text, how.get("details"))))
        pane = types.SimpleNamespace(material_model=self.model, prefs=self.prefs, refresh_filter=lambda: None)
        told = '"%s" was saved, but its new version could not be written: the disk is full.' % name
        for number in (3, 4):    # the second time, the state no version holds becomes version 3 first
            old = self.change()
            with mock.patch.object(hou, "ui", ui, create=True), test_support.full_disk_for(os.path.join(
                    versions.versions_dir(self.prefs, GOLD),
                    versions.file_stem(GOLD, number) + library_files.NETWORK_SUFFIX)):
                saving.Saving(pane)._update_existing_assets([(GOLD, self.node)])
            self.assertNotEqual(old, read(self.mat), "the material was not saved")
            self.assertEqual((number - 1, 0), self.count(), "premise: the new version was written")
            self.assertEqual([(told, None)], said)
            said.clear()

    def saved_over_with_versions_off(self) -> bytes:
        """The material saved over with Preferences > Versions off: the network it now holds."""
        self.assertTrue(library_settings.set_allow_overwrite(self.prefs, False))
        self.change()
        self.assertTrue(self.save_over())
        return read(self.mat)

    def shown(self) -> tuple:
        """(the version numbers listed, the one in use, the Version column's text)."""
        listed, active = self.model.version_list(GOLD)
        return ([entry["n"] for entry in listed], active, self.model.data(
            self.model.index(self.row, 0), self.model.ActiveVersionRole))

    def test_vs35_after_a_save_over_that_made_no_version_none_is_in_use(self):
        self.change()
        self.assertTrue(self.save_over())
        self.assertEqual(([1, 2], 2, "Version 2"), self.shown())
        second, unkept = read(self.mat), self.saved_over_with_versions_off()
        self.assertEqual(([1, 2], 0, ""), self.shown())
        asked = []
        pane = types.SimpleNamespace(ui=types.SimpleNamespace(
            open_versions=lambda *question: asked.append(question)))
        assets.Assets(pane).open_versions(self.model.index(self.row, 0), types.SimpleNamespace(
            mapToSource=lambda index: index), self.model)
        self.assertEqual(0, asked[0][2], "the window was told a version is in use")
        asked[0][3](2)    # Version 2 picked, then Select
        self.assertEqual((second, unkept, ([1, 2, 3], 2, "Version 2")), (read(self.mat), read(
            os.path.join(versions.versions_dir(self.prefs, GOLD), versions.file_stem(GOLD, 3)
                         + library_files.NETWORK_SUFFIX)), self.shown()))
        unkept = self.saved_over_with_versions_off()
        self.assertTrue(self.model.delete_version(GOLD, 2, USD))
        self.assertEqual((unkept, ([1, 3], 0, "")), (read(self.mat), self.shown()))


class WindowTest(unittest.TestCase):
    """The Versions window opened from the pane over the fixture library."""

    def test_vs27_a_row_that_is_gone_opens_no_versions_window(self):
        pane = test_support.fixture_pane(self)
        model, grid, opened = pane.material_model, pane.material_sorted_model, []
        last = model.assets[-1].name
        self.assertNotEqual(last, model.assets[0].name, "premise: the fixture library holds materials")
        grid.setFilter(0, last)    # a search: the grid's first row is the model's last
        picked = grid.index(0, 0)
        with mock.patch.object(pane.ui, "open_versions", lambda *shown: opened.append(shown[:3])), \
                mock.patch.object(model, "version_list", lambda mat_id: (["v1", "v2"], "v1")):
            pane.assets.open_versions(QtCore.QModelIndex(), grid, model)
            self.assertEqual([], opened, "a row that is gone opened another material's versions")
            pane.assets.open_versions(picked, grid, model)
        self.assertEqual([(last, ["v1", "v2"], "v1")], opened)


if __name__ == "__main__":
    unittest.main()
