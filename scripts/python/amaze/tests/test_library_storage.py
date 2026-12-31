"""Library storage: one test per requirement in docs/requirements/library-storage.md."""

import collections
import contextlib
import datetime
import errno
import hashlib
import itertools
import json
import os
import re
import shutil
import tempfile
import types
import unittest
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")    # the first app picks the platform

from PySide6 import QtWidgets

from amaze import branding, conversion, messages
from amaze.actions import library as library_actions
from amaze.conversion import stored
from amaze.core import asset_record, check_library, documents, guard, library_db
from amaze.core import library_files, library_policy, library_settings
from amaze.core import material, texstore, tile_icons
from amaze.core import usd_files, versions
from amaze.helpers import hostos
from amaze.prefs import prefs as prefs_mod
from amaze.tests import faults, test_support

try:    # without Houdini the tests that write USD files skip
    import hou
except ImportError:
    hou = None

MATERIALS, NODES, CODE, COLORS = "materials.json", "nodes.json", "code.json", "colors.json"
ASSETS, STARS = "assets", "favorites"
ANNA, ERIK = "u-anna", "u-erik"
AMAZE_2_22_2 = {stored.VERSION: 10, stored.DATABASE: 6, stored.RECORD: 2}    # the numbers it writes


class Clock:
    """A fake clock that a test moves on with `forward`."""

    def __init__(self) -> None:
        self.at = datetime.datetime(2026, 11, 16, 10, 0, 0)

    def __call__(self):
        return self.at

    def forward(self, **how) -> None:
        self.at += datetime.timedelta(**how)


put, state = test_support.put, test_support.library_state


def assets(count: int, word: str = "brick") -> dict:
    return {ASSETS: {"A%03d" % n: {"name": "%s %d" % (word, n)} for n in range(count)}}


def lay_out(folder: str) -> None:
    """A small library: its master, a materials database, and asset files of each kind."""
    put(folder, guard.MASTER, {guard.MANIFEST: {MATERIALS: {"created": "x", "by": "u1"}},
                               "policy": {"library": {"version": library_policy.LIBRARY_VERSION}},
                               "users": {"u1": {"name": "Anna"}}})
    put(folder, MATERIALS, assets(6))
    put(folder, "materials/A001.mat", b"nodes of A001")
    put(folder, "materials/A001.json", b'{"metadata": {}}')
    put(folder, "materials/A002.mat", b"nodes of A002")
    put(folder, "materials/A003.png", b"picture of A003")


class _Library(unittest.TestCase):
    """A small library in a temp folder, a clock, and a guard on the real disk."""

    def setUp(self):
        self.dir = tempfile.mkdtemp(prefix="amaze_storage_")
        self.addCleanup(shutil.rmtree, self.dir, True)
        self.clock = Clock()
        lay_out(self.dir)
        self.guard = guard.Guard(self.dir, now=self.clock)

    def at(self, *parts) -> str:
        return os.path.join(self.dir, *parts)

    def bytes_of(self, *parts) -> bytes:
        with open(self.at(*parts), "rb") as handle:
            return handle.read()

    def save(self, name: str, document: dict, user: str = "u1") -> dict:
        change = self.guard.change(user)
        change.put(self.guard.read(name).ticket, document)
        return change.commit()

    def journal(self, steps) -> None:
        put(self.dir, guard.JOURNAL, json.dumps({"steps": steps}))


class CutOffTest(unittest.TestCase):
    """Each kind of change, cut off at each of its steps in turn."""

    def one_database(self, g):
        change = g.change("u1")
        change.put(g.read(MATERIALS).ticket, assets(7, "stone"))
        change.commit()

    def a_new_database(self, g):
        change = g.change("u1")
        change.put(g.read(NODES).ticket, assets(2, "node"))
        change.commit()

    def many_files(self, g):
        change = g.change("u1")
        change.put(g.read(MATERIALS).ticket, assets(3, "tile"))
        change.put_file("materials/A009.mat", b"nodes of A009")
        change.put_file("materials/A001.json", b'{"metadata": {"name": "new"}}')
        change.remove("materials/A002.mat")
        change.trash("materials/A003.png")
        change.commit()

    def a_restore(self, g):
        g.restore(MATERIALS, g.backups(MATERIALS)[0][0], "u1")

    def a_taken_file(self, g):
        written = put(g.dir, "materials/A009.mat.houdini" + guard.SCRATCH, b"nodes Houdini wrote")
        change = g.change("u1")
        change.put(g.read(MATERIALS).ticket, assets(7, "saved"))
        change.take("materials/A009.mat", written)
        change.put_file("materials/A009.json", b'{"metadata": {"name": "saved 6"}}')
        change.commit()

    def a_trashed_path_written_again(self, g):
        change = g.change("u1")
        change.trash("materials/A001.json")
        change.put_file("materials/A001.json", b'{"metadata": {"name": "written again"}}')
        change.put_file("materials/A009.mat", b"nodes of A009")
        change.commit()

    OPERATIONS = ("one_database", "a_new_database", "many_files", "a_restore", "a_taken_file",
                  "a_trashed_path_written_again")

    def library(self) -> str:
        folder = tempfile.mkdtemp(prefix="amaze_storage_cut_")
        self.addCleanup(shutil.rmtree, folder, True)
        lay_out(folder)
        put(folder, "backup/%s.2026-11-01_090000.bak" % MATERIALS, assets(5, "older"))
        return folder

    def run_one(self, operation: str, disk) -> str:
        folder = self.library()
        try:
            getattr(self, operation)(guard.Guard(folder, disk=disk, now=Clock()))
        except faults.Cut:
            pass
        return folder

    def test_ls01_a_write_cut_off_anywhere_leaves_every_file_old_or_new(self):
        for operation in self.OPERATIONS:
            before = state(self.library())
            counting = faults.FaultDisk()
            after = state(self.run_one(operation, counting))
            self.assertNotEqual(before, after, "%s changed nothing" % operation)
            for torn in (False, True):
                for step in range(1, counting.steps + 1):
                    folder = self.run_one(operation, faults.FaultDisk(cut_at=step, torn=torn))
                    reopened = guard.Guard(folder, now=Clock())
                    where = "%s cut at step %d of %d%s" % (
                        operation, step, counting.steps, " mid-write" if torn else "")
                    self.assertIn(state(folder), (before, after), where + ": neither old nor new")
                    for reading in reopened.health():
                        self.assertIn(reading.verdict, (guard.FINE, guard.FRESH),
                                      "%s: %s reads %s" % (where, reading.name, reading.verdict))

    def test_ls02_a_change_cut_off_halfway_is_finished_at_the_next_open(self):
        before = state(self.library())
        counting = faults.FaultDisk()
        after = state(self.run_one("many_files", counting))
        last = self.run_one("many_files", faults.FaultDisk(cut_at=counting.steps))
        self.assertTrue(os.path.exists(os.path.join(last, guard.JOURNAL)),
                        "the cut fell before the journal was removed, so the change is half done")
        guard.Guard(last, now=Clock())
        self.assertFalse(os.path.exists(os.path.join(last, guard.JOURNAL)))
        self.assertEqual(after, state(last))
        self.assertNotEqual(before, after)


def convert(folder: str, disk=None) -> int:
    """The library brought to this Amaze's format by the Conversion Engine, its stamp left as it is."""
    form = library_settings.version_label(library_settings.library_formats(folder))
    change = guard.Guard(folder, disk=disk, now=Clock()).change("u1")
    count = conversion.convert_one(conversion.LIBRARY, conversion.Item(change, form, folder), stored.CURRENT, {})
    change.commit()
    return count


class BeforeTest(unittest.TestCase):
    """A library made with an Amaze older than 2.0, as it was left and with its master damaged."""

    def everything(self, folder: str) -> dict:
        """Every file of the library with its bytes, backups and scratch files among them."""
        return {os.path.join(root, name): bytes_at(os.path.join(root, name))
                for root, _dirs, names in os.walk(folder) for name in names}

    def test_ls19_a_library_from_before_2_0_is_not_opened_and_nothing_in_it_is_written(self):
        why, users = messages.LIBRARY_BEFORE_2_0, {"users": {"u-anna": {"name": "Anna"}}}
        self.assertEqual("it was made with an Amaze older than 2.0, which this Amaze does not open", why)
        policy = {"policy": {"library": {"version": 4}}}
        for what, master, others in (
                ("as 1.48 left it", None, {}), ("version 4", dict(users, **policy), {}),
                ("a newer format number", dict(users, format=6, **policy), {}), ("no version", users, {}),
                ("a database that does not read", None, {MATERIALS: b"{ ruined"}),
                ("its master damaged", b"{ ruined", {}), ("its master gone", b"", {})):
            old = test_support.old_library(self)
            if master is not None:
                put(old, guard.MASTER, master if isinstance(master, bytes) else as_given(master))
            for relative, data in others.items():
                put(old, relative, data)
            if master == b"":
                os.remove(os.path.join(old, guard.MASTER))
            before, preferences = self.everything(old), types.SimpleNamespace(dir=old, library_user="u-anna")
            self.addCleanup(library_db.release, preferences)
            with self.subTest(what):
                self.assertEqual(why, library_actions.index_unopenable(old))
                self.assertTrue(library_actions.stays_closed(old))
                self.assertFalse(library_actions.folder_not_empty_without_library(old))
                self.assertEqual(why, library_settings.bring_to_format(preferences))
                self.assertEqual([None, None], [guard.Guard(old).read(name).ticket
                                                for name in (guard.MASTER, MATERIALS)])
                for write in (lambda change: change.put_file("materials/new.txt", b"new"),
                              lambda change: change.trash("materials/Brick__A1/A1.mat"),
                              lambda change: change.replace(guard.MASTER, {})):
                    change = guard.Guard(old).change("u-anna")
                    write(change)
                    with self.assertRaises(guard.Refused) as said:
                        change.commit()
                    self.assertEqual(why, str(said.exception))
                self.assertEqual(before, self.everything(old))
        fresh = test_support.empty_folder(self)
        self.assertTrue(prefs_mod.create_library(fresh))
        self.assertEqual("", library_actions.index_unopenable(fresh))
        self.assertEqual(library_settings.THIS_AMAZE, library_settings.library_formats(fresh))
        later = test_support.empty_folder(self)
        lay_out_2_0_0(later)
        put(later, guard.MASTER, as_given(dict(users, format=6, policy={"library": {"version": 6}})))
        self.assertEqual("", library_actions.index_unopenable(later))
        preferences = types.SimpleNamespace(dir=later, library_user="u-anna")
        self.addCleanup(library_db.release, preferences)
        self.assertEqual("", library_settings.bring_to_format(preferences), "a version alone, as 2.0.0 repaired it")
        self.assertEqual(library_settings.THIS_AMAZE, library_settings.library_formats(later))


BUILT = {"type": "subnet", "interface": "", "values": {}}
RECORDS = {"materials/Oak__A1/A1": ("Oak", "c-wood", "Wood"),
           "materials/Steel__A2/A2": ("Steel", "c-metal", "Metal"), "nodes/Rig__N1/N1": ("Rig", "c-rigs", "Rigs")}
RAMPED = {"type": "subnet", "interface": 'parm {\n name "fade"\n type ramp_flt\n}\n',
          "values": {"fade2pos": {"val": 0.5}, "fade3pos": {"val": 1.0}}}    # three points, no count
OAK_1 = "materials/Oak__A1/versions/A1_1"
VERSIONED = {    # a version of Oak without texture list and point count, as Amaze 2.0.0 wrote it
    OAK_1 + ".mat": b"nodes of Oak before", "materials/Oak__A1/textures/oak.png": b"oak",
    OAK_1 + ".json": json.dumps({"format": 2, "builder": RAMPED, "metadata": {}}).encode(),
    "materials/Oak__A1/versions/" + library_files.LEDGER: json.dumps(
        {"active": 1, "highest": 1, "versions": [{"n": 1}]}).encode()}


def as_given(document: dict) -> bytes:
    """A database or record as another Amaze wrote it, its format as given."""
    return (json.dumps(document, indent=1, sort_keys=True) + "\n").encode("utf-8")


def bytes_at(path: str) -> bytes:
    with open(path, "rb") as handle:
        return handle.read()


def lay_out_2_0_0(folder: str) -> None:
    """A library as Amaze 2.0.0 wrote it, with a backup saved a minute before the clock."""
    put(folder, guard.MASTER, as_given({"format": 6, "policy": {"library": {
        "version": 6, "database": 6, "record": 2}}, "users": {"u1": {"name": "Anna"}}}))
    put(folder, MATERIALS, as_given({"format": 6, "categories": {
        "c-metal": {"name": "Metal", "order": 0}, "c-empty": {"name": "Empty", "order": 2},
        "c-wood": {"name": "Wood", "order": 1, "color": "#aa5500"}},
        ASSETS: {"A1": {"name": "Oak", "categories": ["c-wood"]},
                 "A2": {"name": "Steel", "categories": ["c-metal"]}}}))
    put(folder, NODES, as_given({"format": 6, "categories": {"c-rigs": {"name": "Rigs", "order": 0}},
                                 ASSETS: {"N1": {"name": "Rig", "categories": ["c-rigs"]}}}))
    for relative, (name, key, named) in RECORDS.items():
        put(folder, relative + ".mat", b"nodes of " + name.encode())
        put(folder, relative + ".json", as_given({"format": 2, "builder": BUILT, "metadata": {
            "name": name, "categories": [key]}, "category_names": {key: named}}))
    put(folder, "backup/%s.2026-11-16_095900.bak" % MATERIALS, as_given({"format": 6}))


class UpdateTest(unittest.TestCase):
    """A library as Amaze 2.0.0 wrote it brought to this Amaze's format."""

    def library(self) -> str:
        folder = tempfile.mkdtemp(prefix="amaze_storage_update_")
        self.addCleanup(shutil.rmtree, folder, True)
        lay_out_2_0_0(folder)
        return folder

    def test_ls22_an_older_amaze_does_not_open_a_library_whose_numbers_are_above_its_own(self):
        folder = self.library()
        test_support.with_fixture_user(folder)
        preferences = types.SimpleNamespace(dir=folder, library_user=test_support.FIXTURE_USER)
        self.addCleanup(library_db.release, preferences)
        self.assertEqual("", library_settings.bring_to_format(preferences))
        self.assertEqual(library_settings.THIS_AMAZE, library_settings.library_formats(folder))
        this = library_settings.THIS_AMAZE
        for at in range(3):    # an Amaze one behind in the version, the database or the record format
            behind = {list(stored.STORES)[at]: this[at] - 1}
            with mock.patch.dict(stored.STORES, behind):
                self.assertEqual(this[0], library_actions.newer_version(preferences),
                                 "an Amaze behind in number %d would open it" % at)
        with mock.patch.object(branding, "LIBRARY_FORMAT", this[1] - 1):
            self.assertEqual([guard.NEWER] * 2, [guard.Guard(folder).read(name).verdict
                                                 for name in (MATERIALS, NODES)])

    def test_ls61_an_update_records_each_material_and_lop_setup_without_its_usd_file(self):
        folder = self.library()
        held = json.loads(bytes_at(os.path.join(folder, NODES)))
        for key, context in (("N2", "Lop"), ("N3", "SOP")):
            held[ASSETS][key] = {"name": context, "categories": ["c-rigs"], "renderer": context}
            put(folder, "nodes/%s__%s/%s.json" % (context, key, key), as_given({
                "format": 2, "builder": BUILT, "metadata": held[ASSETS][key], "category_names": {}}))
        put(folder, NODES, as_given(held))
        put(folder, "materials/Oak__A1/A1.usd", b"usd")
        convert(folder)

        def recorded() -> dict:
            return {name: json.loads(bytes_at(os.path.join(folder, name))).get(usd_files.NO_USD)
                    for name in (MATERIALS, NODES)}
        lacking = {MATERIALS: {"A2": usd_files.entry()}, NODES: {"N2": usd_files.entry()}}
        self.assertEqual(lacking, recorded())
        os.remove(os.path.join(folder, "materials/Oak__A1/A1.usd"))
        convert(folder)
        self.assertEqual(lacking, recorded(), "the disk was looked at again")
        put(folder, "materials/Oak__A1/A1.usd", b"usd")
        put(folder, MATERIALS, b"{ not a database")
        check_library.rebuild(folder, MATERIALS, "u1")
        self.assertEqual({"A2"}, set(recorded()[MATERIALS]), "Check Library")

    def fixed(self, folder: str) -> None:
        """Check Library's Fix Safe on `folder`, by its own report."""
        done = check_library.fix_safe(folder, None, check_library.survey(folder), "u1")
        self.assertNotIn("refused", done)

    def test_ls23_an_older_amazes_database_or_record_is_refused_until_check_library_updates_it(self):
        folder, oak = self.library(), "materials/Oak__A1/A1.json"
        old = state(folder)
        convert(folder)
        whole, record = state(folder), os.path.join(folder, *oak.split("/"))
        held = documents.Library(folder, "u1", now=Clock()).document(MATERIALS)
        held.edit(ASSETS, "A1", name="Mine")
        put(folder, MATERIALS, old[MATERIALS])    # synced back from an older Amaze
        put(folder, oak, old[oak])
        saved, change = held.save(), guard.Guard(folder, now=Clock()).change("u1")
        self.assertEqual((False, guard.OLDER, messages.SAVED_BY_OLDER), (saved.ok, saved.reason, saved.detail))
        reading = guard.Guard(folder).read(MATERIALS)
        self.assertEqual((guard.OLDER, None, None), (reading.verdict, reading.document, reading.ticket))
        self.assertEqual({}, documents.Library(folder, "u1").document(MATERIALS).table(ASSETS))
        self.assertEqual(({}, messages.SAVED_BY_OLDER, old[oak]), asset_record.load(record))
        with self.assertRaises(ValueError):
            asset_record.put_sections(change, change.guard, record, {asset_record.METADATA: {"name": "x"}})
        self.assertEqual((old[MATERIALS], old[oak]), (state(folder)[MATERIALS], bytes_at(record)))
        self.fixed(folder)
        self.assertEqual(whole, state(folder))
        newer = json.dumps({"format": asset_record.FORMAT + 1, "metadata": {"name": "Oak"}}).encode()
        put(folder, oak, newer)
        self.assertEqual(({}, messages.SAVED_BY_NEWER, newer), asset_record.load(record))
        self.assertEqual([], check_library.survey(folder)["older"])
        self.fixed(folder)
        convert(folder)
        self.assertEqual(newer, bytes_at(record))
        test_support.with_fixture_user(folder)
        before_2_0, backup = json.dumps({"format": 5, ASSETS: {}}).encode(), MATERIALS + ".2026-10-01_090000.bak"
        put(folder, MATERIALS, before_2_0)    # what an Amaze older than 2.0 wrote, brought back by hand
        put(folder, oak, json.dumps({"format": 1, "metadata": {"name": "Oak"}}))
        put(folder, guard.BACKUP_DIR + "/" + backup, before_2_0)
        reading, kept = guard.Guard(folder).read(MATERIALS), state(folder)
        self.assertEqual((guard.BEFORE_2_0, None, None, messages.LIBRARY_BEFORE_2_0),
                         (reading.verdict, reading.document, reading.ticket, reading.why))
        self.assertEqual(messages.LIBRARY_BEFORE_2_0, asset_record.load(record, older=True)[1])
        with self.assertRaises(guard.Refused) as said:
            guard.Guard(folder).restore(MATERIALS, backup, "u1")
        self.assertEqual(messages.LIBRARY_BEFORE_2_0, str(said.exception))
        self.assertEqual("", library_actions.index_unopenable(folder), "one such file is not a library from before 2.0")
        shown = check_library.survey(folder)
        self.assertIn("Materials: %s." % messages.LIBRARY_BEFORE_2_0, " ".join(check_library.report_lines(shown)))
        self.assertIn(messages.LIBRARY_BEFORE_2_0, check_library.fix_all(folder, None, shown, [], "u1")["refused"])
        self.assertEqual(kept, state(folder))

    def test_ls48_what_a_3_7_amaze_still_running_leaves_is_refused_and_then_updated(self):
        _said, preferences = self.brought(faults.FaultDisk())
        folder, new, versions_of = preferences.dir, state(preferences.dir), "materials/Oak__A1/versions/"
        master = json.loads(new[guard.MASTER])
        ledger = json.dumps({"active": 1, "highest": 2, "versions": [{"n": 1}, {"n": 2}]}).encode()
        late = {OAK_1 + ".json": VERSIONED[OAK_1 + ".json"], versions_of + "A1_2.mat": b"no record",
                versions_of + library_files.LEDGER: ledger, "nodes/Rig__N1/N1.json": json.dumps(
                    dict(json.loads(new["nodes/Rig__N1/N1.json"]), format=2, builder=RAMPED)).encode(),
                guard.MASTER: guard.encode(dict(master, policy={"library": {
                    "version": 10, "database": 6, "record": 2}}))}
        put(folder, versions_of + "A1_2.mat", late[versions_of + "A1_2.mat"])
        self.assertEqual(["materials/Oak__A1"], check_library.survey(folder)["older"], "no record")
        for relative, data in late.items():
            put(folder, relative, data)
        for relative in (OAK_1 + ".json", "nodes/Rig__N1/N1.json"):
            self.assertEqual(messages.SAVED_BY_OLDER, asset_record.unreadable(os.path.join(folder, relative)))
        self.assertEqual(["materials/Oak__A1", "nodes/Rig__N1"], check_library.survey(folder)["older"])
        self.fixed(folder)
        fixed = state(folder)
        self.assertEqual(new[OAK_1 + ".json"], fixed[OAK_1 + ".json"])
        self.assertEqual(["$AMAZEASSET/textures/oak.png"], json.loads(
            fixed[versions_of + "A1_2.json"])["metadata"]["textures"])
        self.assertEqual({"val": 3}, json.loads(
            fixed["nodes/Rig__N1/N1.json"])["builder"]["values"]["fade"])
        self.assertEqual([], check_library.survey(folder)["older"])
        for copy in ("", guard.MASTER + ".2026-11-01_090000.bak"):    # as it was left, then restored
            if copy:
                put(folder, "%s/%s" % (guard.BACKUP_DIR, copy), late[guard.MASTER])
                check_library.restore(folder, guard.MASTER, copy, "u1")
            self.assertTrue(library_settings.older_than_this_amaze(folder), "the old numbers were not seen")
            library_db.release(preferences)
            self.assertEqual("", library_settings.bring_to_format(preferences))
            self.assertEqual(library_settings.THIS_AMAZE, library_settings.library_formats(folder))
            self.assertEqual({path: data for path, data in fixed.items() if path != guard.MASTER},
                             {path: data for path, data in state(folder).items() if path != guard.MASTER})

    def update_counting(self, stamped: dict, files=None) -> tuple:
        """The open's update of a library stamped so: {record: reads}, {record: writes}, the library."""
        folder = self.library()
        for relative, data in (files or {}).items():
            put(folder, relative, data)
        master = json.loads(bytes_at(os.path.join(folder, guard.MASTER)))
        put(folder, guard.MASTER, as_given(dict(master, policy={"library": stamped})))
        preferences = types.SimpleNamespace(dir=folder, library_user="u1")
        self.addCleanup(library_db.release, preferences)
        reads, writes = collections.Counter(), collections.Counter()
        real, records = open, {relative.split("/")[-1] + ".json" for relative in RECORDS} | {"A1_1.json"}

        def counted(path, mode="r", *args, **how):
            name = os.path.basename(str(path)).partition(".json")[0] + ".json"
            if name in records:
                (reads if "r" in mode else writes)[name] += 1
            return real(path, mode, *args, **how)

        with mock.patch("builtins.open", counted):
            self.assertEqual("", library_settings.bring_to_format(preferences))
        self.assertEqual(library_settings.THIS_AMAZE, library_settings.library_formats(folder))
        self.assertFalse(library_settings.older_than_this_amaze(folder), "it would be updated again")
        return reads, writes, folder

    def test_ls98_an_update_reads_each_record_once_and_writes_it_at_most_once(self):
        older = {"version": 6, "database": 6, "record": 2}
        reads, writes, folder = self.update_counting(older, VERSIONED)
        records = {relative.split("/")[-1] + ".json" for relative in RECORDS} | {"A1_1.json"}
        self.assertEqual(dict.fromkeys(records, 2), reads, "one read, and the guard's check of it")
        self.assertEqual(dict.fromkeys(records, 1), writes)
        current = bytes_at(os.path.join(folder, "materials/Oak__A1/A1.json"))
        reads, writes, _folder = self.update_counting(older, {"materials/Oak__A1/A1.json": current})
        self.assertEqual((1, 0), (reads["A1.json"], writes["A1.json"]), "a record already current")

    def test_ls99_a_library_whose_records_are_current_is_updated_without_opening_one(self):
        this = dict(stored.STORES)
        reads, writes, _folder = self.update_counting(dict(this, version=this["version"] - 1))
        self.assertEqual(({}, {}), (reads, writes))

    def test_ls49_an_update_rewrites_what_an_earlier_amaze_left_in_an_assets_row(self):
        colours = [{"name": "red", "hex": "#ff0000"}, {"hex": "none"}, {"hex": "#0000ff"}]
        bands = {"keys": [0.0, 0.5], "values": [[1.0, 0.0, 0.0], [0.0, 0.0, 1.0]], "bases": ["Constant"] * 2}
        made, oak = {"keys": [0.2], "values": [[1, 1, 1]], "bases": ["Linear"]}, {"name": "Oak", "later": [1]}
        rows = {    # section: {id: (the row before, the row after)}
            MATERIALS: {"A1": (dict(oak, renderer="MaterialX", categories=["c1"]),
                               dict(oak, renderer="Karma", categories=["c1"])),
                        "A2": ({"name": "Steel", "renderer": "MtlX"}, {"name": "Steel", "renderer": "Karma"}),
                        "A3": ({"name": "Slate", "renderer": ""},) * 2},
            NODES: {"N1": ({"name": "Rig", "renderer": ""}, {"name": "Rig", "renderer": "Cop"}),
                    "N2": ({"name": "Bare"}, {"name": "Bare", "renderer": "Cop"}),
                    "N3": ({"name": "Lit", "renderer": "Lop"},) * 2},
            COLORS: {"K1": ({"name": "Flag", "colors": colours}, {"name": "Flag", "colors": colours, "ramp": bands}),
                     "K2": ({"name": "Fade", "colors": colours, "ramp": made},) * 2}}
        folder = tempfile.mkdtemp(prefix="amaze_storage_rows_")
        self.addCleanup(shutil.rmtree, folder, True)
        put(folder, guard.MASTER, as_given({"format": 6, "users": {"u1": {"name": "Anna"}}, "policy": {
            "library": {"version": 11, "database": 6, "record": 3}}}))    # as Amaze 2.23.0 leaves it
        for section, held in rows.items():
            put(folder, section, as_given({"format": 6, ASSETS: {key: old for key, (old, _new) in held.items()}}))
            for key, (old, _new) in held.items():
                put(folder, "%s/%s__%s/%s.json" % (library_files.SECTION_FOLDERS[section], old["name"], key, key),
                    as_given({"format": 3, "metadata": old}))
        put(folder, "nodes/Empty__N4/N4.json", as_given({"format": 3, "metadata": {}}))    # nothing to rewrite
        preferences = types.SimpleNamespace(dir=folder, library_user="u1")
        self.addCleanup(library_db.release, preferences)
        self.assertEqual("", library_settings.bring_to_format(preferences))
        found = state(folder)
        for section, held in rows.items():
            table, base = json.loads(found[section])[ASSETS], library_files.SECTION_FOLDERS[section]
            for key, (old, new) in held.items():
                with self.subTest(section=section, asset=key):
                    self.assertEqual(new, table[key])
                    self.assertEqual({"format": asset_record.FORMAT, "metadata": new}, json.loads(
                        found["%s/%s__%s/%s.json" % (base, old["name"], key, key)]))
        self.assertEqual({}, json.loads(found["nodes/Empty__N4/N4.json"])["metadata"])

    def test_ls52_an_update_brings_every_database_the_guard_knows_to_the_one_format(self):
        added = {"later.json": guard.Kind({"things": guard.SHARED})}    # a database a later Amaze adds
        with mock.patch.dict(guard.DATABASES, added):
            preferences = self.older()
            folder, others = preferences.dir, [name for name in guard.DATABASES if name != guard.MASTER]
            for name in others:
                if not os.path.exists(os.path.join(folder, name)):
                    put(folder, name, as_given({"format": 6, "things": {"kept": {"name": name}}}))
            before = state(folder)
            self.assertEqual([guard.OLDER] * len(others), [guard.Guard(folder).read(name).verdict for name in others])
            self.assertEqual("", library_settings.bring_to_format(preferences))
            after = state(folder)
            self.assertEqual({branding.LIBRARY_FORMAT}, {json.loads(after[name])["format"] for name in guard.DATABASES})
            for name in (library_files.FILES, "later.json"):
                self.assertEqual({"kept": {"name": name}}, json.loads(after[name])["things"])
                put(folder, name, before[name])    # a late sync from an older Amaze
                self.assertEqual(guard.OLDER, guard.Guard(folder).read(name).verdict)
            self.fixed(folder)
            self.assertEqual({name: after[name] for name in others}, {name: state(folder)[name] for name in others})

    def test_ls53_an_update_moves_the_record_of_saves_into_its_own_section(self):
        preferences, own, kept = self.older(), hostos.computer_id(), {"kept": {"face": "x"}}
        folder, holders = preferences.dir, {name: "marks" if name == guard.MASTER else "icons" for name in guard.DATABASES}
        record = {one: {"at": "2026-01-01_000000", "saves": ["old"]} for one in ("other", own)}
        for name, holder in holders.items():
            path = os.path.join(folder, name)
            document = json.loads(bytes_at(path)) if os.path.exists(path) else {"format": 6}
            put(folder, name, as_given(dict(document, **{holder: dict(kept, **{"amaze:saves": record})})))
        before = state(folder)
        master = library_db.document(preferences, guard.MASTER)    # saved once before the update, as a new user is
        self.assertTrue(master.put("users", "u2", {"name": "Second"}) and library_db.save(preferences, guard.MASTER))
        first = json.loads(bytes_at(os.path.join(folder, guard.MASTER)))["saves"][own]
        self.assertNotIn("old", first["saves"])
        self.assertEqual("", library_settings.bring_to_format(preferences))

        def check(name: str, saves: dict) -> None:
            found = json.loads(bytes_at(os.path.join(folder, name)))
            self.assertEqual((kept, saves), (found[holders[name]], found["saves"]), name)
            held = documents.Library(folder, "u1").document(name)
            self.assertEqual((kept, saves), (held.table(holders[name]), guard.saves_in(found)), name)
            self.assertNotIn("saves", held.kind.sections)
        for name in holders:
            check(name, dict(record, **{own: first}) if name == guard.MASTER else record)
        put(folder, library_files.FILES, before[library_files.FILES])    # a late sync from an older Amaze
        self.fixed(folder)
        check(library_files.FILES, record)

    def test_ls50_an_update_removes_the_shared_settings_nothing_reads_and_keeps_the_others(self):
        kept = {"rendersize": {"value": 512, documents.BY: "u1"}, "later": {"value": "x"}}
        gone = {"extension": {"value": ".mat"}, "img_extension": {"value": ".png"}, "img_dir": {"value": "/img/"}}
        for version in (6, 11):
            with self.subTest(version=version):
                preferences = self.older()
                master = json.loads(bytes_at(os.path.join(preferences.dir, guard.MASTER)))
                policy = {"library": {"version": version, "database": 6, "record": 2}}
                put(preferences.dir, guard.MASTER, as_given(dict(master, policy=policy, settings=dict(kept, **gone))))
                self.assertEqual("", library_settings.bring_to_format(preferences))
                found = json.loads(bytes_at(os.path.join(preferences.dir, guard.MASTER)))
                self.assertEqual(kept, found["settings"])
                self.assertEqual({"rendersize": 512, "later": "x"}, library_settings.all_values(preferences))

    def test_ls51_an_update_reports_each_file_it_writes_and_a_failing_report_stops_nothing(self):
        class Logged(guard.Disk):
            """The real disk, with each change it makes noted without the random part of a scratch's name."""

            def __init__(self) -> None:
                self.log = []

            def __getattribute__(self, name):
                real = super().__getattribute__(name)
                if name not in ("write", "swap", "move", "remove"):
                    return real

                def noted(*args):
                    named = [re.sub(r"\.[0-9a-f]{8}\.writing$", "", os.path.basename(one)) if isinstance(
                        one, str) else len(one) for one in args]
                    self.log.append((name, *named))
                    return real(*args)
                return noted

        def failing(*_told) -> None:
            raise RuntimeError("Esc")
        plain, told = Logged(), []
        said, preferences = self.brought(plain)
        whole = state(preferences.dir)
        self.assertEqual("", said)
        for tell in (lambda *one: told.append(one), failing):
            disk = Logged()
            said, preferences = self.brought(disk, tell)
            self.assertEqual("", said)
            self.assertEqual(whole, state(preferences.dir))
            self.assertEqual(plain.log, disk.log, "the report changed what was written, or its order")
        self.assertEqual(list(range(told[0][1])), [done for done, _total, _name in told])
        self.assertEqual({len(told)}, {total for _done, total, _name in told})
        named = collections.Counter(name for _done, _total, name in told)
        for relative in (guard.MASTER, MATERIALS, OAK_1 + ".json"):
            self.assertEqual(2, named[relative], relative)

    def older(self) -> types.SimpleNamespace:
        """The settings of a library whose version has no texture list and whose ramp has no count."""
        folder = self.library()
        for relative, data in VERSIONED.items():
            put(folder, relative, data)
        preferences = types.SimpleNamespace(dir=folder, library_user="u1")
        library_db.release(preferences)
        self.addCleanup(library_db.release, preferences)
        held = library_db.guard_of(preferences)
        held._now = Clock()    # the stamp names the time: the same in every run
        return preferences

    def brought(self, disk, tell=None) -> tuple:
        """`bring_to_format` of a new older library on `disk`: (what it said, the library's settings)."""
        preferences, said = self.older(), None
        library_db.guard_of(preferences).disk = disk
        try:
            said = library_settings.bring_to_format(preferences, tell=tell)
        except faults.Cut:
            pass
        return said, preferences

    def test_ls71_a_change_flushes_each_file_it_writes_once_before_the_first_is_put_in_place(self):
        self.maxDiff = None
        flushed, placed, late = [], {}, []    # each file by its number on the disk, which a rename keeps
        fsync, replace = os.fsync, os.replace

        def flush(handle) -> None:
            number = os.fstat(handle).st_ino
            flushed.append(number)
            late.extend([number] if placed else [])
            fsync(handle)

        def put_in_place(source, target) -> None:
            if os.path.isfile(source) and guard.TRASH_DIR not in target \
                    and not target.endswith(guard.SCRATCH):    # USD fills the scratch by a rename of its own
                placed[os.stat(source).st_ino] = os.path.basename(target)
            replace(source, target)

        def an_asset_save() -> None:
            from amaze.actions import materials as material_actions
            from amaze.core import library
            test_support.pin_env(self, "OCIO", "/dev/null")    # a save checks it
            prefs = test_support.fixture_prefs(self)
            self.addCleanup(library_db.release, prefs)
            model = library.MaterialLibrary(prefs)
            _ok, _why, made = material_actions.import_asset_to_scene(
                model, model.index(model.find_asset_row_by_id("139888336889814930"), 0), target="mat")
            for node in made:
                self.addCleanup(test_support.drop_node, node)
            for name in ("Saved first", "Saved again"):    # the first save also sets the library up
                flushed.clear(), placed.clear(), late.clear()
                self.assertEqual("Karma", material_actions.add_asset(
                    model, made[0], "", "", name=name, render=False))
        cut_off = CutOffTest()
        self.addCleanup(cut_off.doCleanups)
        steps = {"the update": lambda: self.brought(guard.Disk()), **{
            name: lambda name=name: cut_off.run_one(name, guard.Disk()) for name in CutOffTest.OPERATIONS}}
        if hou is not None:
            steps["an asset save"] = an_asset_save
        for name, step in steps.items():
            flushed.clear(), placed.clear(), late.clear()
            with self.subTest(name), mock.patch("os.fsync", flush), mock.patch("os.replace", put_in_place):
                step()
                counted = sorted((placed[number], flushed.count(number)) for number in placed)
                self.assertTrue(counted, "nothing was written")
                self.assertEqual(([(file, 1) for file, _times in counted], []), (
                    counted, [placed.get(number, "") for number in late]),
                    "(each file and its flushes, the files flushed after one was put in place)")

    def test_ls45_an_update_that_fails_or_is_cut_off_leaves_every_file_old_or_every_file_new(self):
        old, counting = state(self.older().dir), faults.FaultDisk()
        said, preferences = self.brought(counting)
        new = state(preferences.dir)
        self.assertEqual("", said)
        self.assertEqual({"format": asset_record.FORMAT, "builder": dict(
            RAMPED, values=dict(RAMPED["values"], fade={"val": 3})), "metadata": {
            "textures": ["$AMAZEASSET/textures/oak.png"]}}, json.loads(new[OAK_1 + ".json"]))
        self.assertEqual(library_settings.THIS_AMAZE, library_settings.library_formats(preferences.dir))
        for torn in (False, True):
            for step in range(1, counting.steps + 1):
                _said, preferences = self.brought(faults.FaultDisk(cut_at=step, torn=torn))
                guard.Guard(preferences.dir, now=Clock())    # the next open
                self.assertIn(state(preferences.dir), (old, new), "cut at step %d" % step)
        for write in range(1, counting.writes + 1):
            said, preferences = self.brought(faults.FaultDisk(full_from=write))
            self.assertEqual(("the disk is full", old), (said, state(preferences.dir)), "write %d" % write)
        disk = faults.FaultDisk(busy="A2.json")
        said, preferences = self.brought(disk)
        self.assertIn("a file that is in use", said, "opened with some of its files still old")
        disk.free = True
        library_db.guard_of(preferences).read(MATERIALS)
        self.assertEqual(new, state(preferences.dir), "finished once the file was free")
        preferences = self.older()
        put(preferences.dir, NODES, b"{ ruined")
        before = state(preferences.dir)
        self.assertEqual(messages.DATABASE_NOT_READ % "Nodes", library_settings.bring_to_format(preferences))
        self.assertEqual(before, state(preferences.dir))

    def test_ls46_the_amaze_before_texture_lists_does_not_open_a_library_that_has_them(self):
        _said, preferences = self.brought(faults.FaultDisk())
        with mock.patch.dict(stored.STORES, AMAZE_2_22_2):
            self.assertEqual("3.7", library_settings.version_label(tuple(stored.STORES.values())))
            self.assertTrue(library_actions.newer_version(preferences))
            self.assertTrue(library_actions.stays_closed(preferences.dir))

    def test_ls47_a_master_written_new_leaves_the_records_to_be_converted(self):
        preferences = self.older()
        folder, master = preferences.dir, os.path.join(preferences.dir, guard.MASTER)
        self.assertEqual("", library_settings.bring_to_format(self.older()), "premise: it converts")
        put(folder, guard.MASTER, b"{ ruined")
        self.assertEqual(guard.CORRUPT, guard.Guard(folder).read(guard.MASTER).verdict)
        check_library.start_empty(folder, guard.MASTER, "u1")
        entry = json.loads(bytes_at(master))["policy"]["library"]
        self.assertEqual({"version", "database", "record", documents.BY, documents.AT}, set(entry))
        with mock.patch.dict(stored.STORES, AMAZE_2_22_2):
            self.assertTrue(library_actions.newer_version(preferences), "an older Amaze would open it")
        self.assertTrue(library_settings.older_than_this_amaze(folder), "its records count as converted")
        library_db.release(preferences)    # the users went with the old one: one is made anew
        preferences = types.SimpleNamespace(dir=test_support.with_fixture_user(folder),
                                            library_user=test_support.FIXTURE_USER)
        self.assertEqual("", library_settings.bring_to_format(preferences))
        self.assertEqual(library_settings.THIS_AMAZE, library_settings.library_formats(folder))
        self.assertIn("textures", json.loads(bytes_at(os.path.join(folder, OAK_1 + ".json")))["metadata"])


class LibraryFilesTest(_Library):
    """Requirements read and written at the level of the library's files."""

    def test_ls05_an_unreadable_database_is_never_written_over_and_one_copy_is_kept(self):
        for broken in (b'{"assets": {"A001": ', guard.encode({ASSETS: ["a", "list"]})):
            put(self.dir, MATERIALS, broken)
            reading = self.guard.read(MATERIALS)
            self.guard.read(MATERIALS)
            self.assertEqual((guard.CORRUPT, None), (reading.verdict, reading.ticket))
            kept = [name for name in os.listdir(self.at(guard.BACKUP_DIR))
                    if guard.UNREADABLE_MARK in name and broken[:8] in self.bytes_of(
                        guard.BACKUP_DIR, name)]
            self.assertEqual(1, len(kept), "one copy per content, however often it is read")
            document = documents.Library(self.dir, "u1", now=self.clock).document(MATERIALS)
            self.assertFalse(document.put(ASSETS, "A9", {"name": "lost"}))
            self.assertFalse(document.save(also=lambda change: change.put_file("x.mat", b"x")))
            self.assertEqual(broken, self.bytes_of(MATERIALS))
            self.assertFalse(os.path.exists(self.at("x.mat")))
        broken = b'{"cut": "while its copy was written"'
        put(self.dir, MATERIALS, broken)
        with self.assertRaises(faults.Cut):
            guard.Guard(self.dir, disk=faults.FaultDisk(cut_at=1, torn=True)).read(MATERIALS)
        self.guard.read(MATERIALS)
        self.assertEqual(broken, self.bytes_of(guard.BACKUP_DIR, MATERIALS + guard.UNREADABLE_MARK
                                               + hashlib.sha256(broken).hexdigest()[:8]))
        put(self.dir, NODES, b"")
        self.assertEqual(guard.CORRUPT, self.guard.read(NODES).verdict)
        self.assertFalse(any(name.startswith(NODES) for name in os.listdir(
            self.at(guard.BACKUP_DIR))), "an empty file is not worth a copy")

    def test_ls06_what_a_newer_amaze_saved_is_never_written_by_this_one(self):
        put(self.dir, MATERIALS, dict(assets(2), format=branding.LIBRARY_FORMAT + 1))
        reading = self.guard.read(MATERIALS)
        self.assertEqual((guard.NEWER, None, 2),
                         (reading.verdict, reading.ticket, len(reading.document[ASSETS])))
        document = documents.Library(self.dir, "u1", now=self.clock).document(MATERIALS)
        self.assertEqual("brick 1", document.get(ASSETS, "A001")["name"])
        self.assertFalse(document.put(ASSETS, "A001", {"name": "changed"}))
        self.journal([{"op": "move", "from": "materials/A003.png", "to": "trash/x/A003.png"},
                      {"op": "link", "from": "materials/A001.mat", "to": "materials/A011.mat"}])
        before = state(self.dir)
        held = guard.Guard(self.dir, now=self.clock)
        self.assertEqual(guard.HELD, held.read(NODES).verdict)
        change = held.change("u1")
        change.put_file("materials/A009.mat", b"nodes of A009")
        with self.assertRaises(OSError):
            change.commit()
        self.assertEqual(before, state(self.dir), "a newer Amaze's waiting change was touched")

    def test_ls07_a_database_that_is_gone_shows_missing_and_is_not_started_again(self):
        self.assertEqual(guard.FRESH, self.guard.read(NODES).verdict, "never there: a fresh start")
        put(self.dir, "backup/%s.2026-11-01_090000.bak" % NODES, assets(3))
        self.assertEqual(guard.FRESH, self.guard.read(NODES).verdict, "a backup alone proves nothing")
        self.save(NODES, assets(2, "node"))
        os.remove(self.at(NODES))
        self.assertEqual((guard.MISSING, None),
                         (self.guard.read(NODES).verdict, self.guard.read(NODES).ticket))
        document = documents.Library(self.dir, "u1", now=self.clock).document(MATERIALS)
        document.put(ASSETS, "A9", {"name": "mine"})
        os.remove(self.at(MATERIALS))
        saved = document.save()
        self.assertEqual((False, guard.MISSING), (saved.ok, saved.reason))
        self.assertFalse(os.path.exists(self.at(MATERIALS)), "it was made again from memory")
        put(self.dir, MATERIALS, assets(1))
        os.remove(self.at(guard.MASTER))
        self.assertEqual(guard.MISSING, self.guard.read(guard.MASTER).verdict,
                         "the master is known to have existed beside the other databases")
        self.shown_missing_without_the_master()
        older =tempfile.mkdtemp(prefix="amaze_storage_old_")
        self.addCleanup(shutil.rmtree, older, True)
        put(older, "code.json", {"format": 3, "assets": [{"id": "C1"}], "categories": ["_All"]})
        self.assertEqual(guard.FRESH, guard.Guard(older, now=Clock()).read(guard.MASTER).verdict,
                         "an older library's code.json does not prove a master existed")
        test_support.reset_database_singletons()
        self.addCleanup(test_support.reset_database_singletons)
        library = os.path.join(older, "on a drive")
        lay_out(library)
        prefs = types.SimpleNamespace(dir=library, library_user="u1")
        model = types.SimpleNamespace(preferences=prefs, DB_FILENAME=MATERIALS)
        document = library_db.document(prefs, MATERIALS)
        self.assertTrue(library_db.takes_change(model))
        os.rename(library, library + " away")    # its drive or share went away
        with mock.patch.object(library_db.debug, "alert") as alert:
            document.put(ASSETS, "A9", {"name": "mine"})    # saved at once: no panel's timer here
        self.assertFalse(os.path.exists(library), "a library folder was made at the old path")
        self.assertIn("cannot be reached", alert.call_args[0][0])
        library_db.refresh(prefs)
        self.assertEqual(guard.HELD, document.verdict, "the missing folder read as an empty library")
        self.assertEqual(7, len(document.table(ASSETS)), "the rows left memory while it was away")
        with mock.patch.object(library_db.debug, "refuse") as told:
            self.assertFalse(library_db.takes_change(model, tell=True))
        told.assert_called_once_with(messages.CHANGE_REFUSED_FOLDER_AWAY)
        os.rename(library + " away", library)
        self.assertTrue(library_db.takes_change(model), "the folder is back and takes changes")
        self.assertTrue(library_db.save(prefs, MATERIALS).ok)
        self.assertEqual("mine", json.loads(self.bytes_of(library, MATERIALS))[ASSETS]["A9"]["name"])

    def shown_missing_without_the_master(self) -> None:
        """No `DataBase.json` that reads: what a gone database left in the library shows it existed."""
        left = {MATERIALS: "materials/Brick__A1/A1.mat", NODES: "nodes/Rig__N1/N1.mat",
                CODE: "backup/%s.2026-11-01_090000.bak" % CODE,
                library_files.FILES: "backup/%s.2026-11-01_090000.bak" % library_files.FILES,
                COLORS: "colors/Sunset__K1/K1.png"}    # a color's folder proves no database
        shown = dict.fromkeys(left, guard.MISSING)
        shown[COLORS] = guard.FRESH
        old_master = "%s.2026-11-01_090000.bak" % guard.MASTER

        def verdicts(folder: str) -> dict:
            held = guard.Guard(folder, now=Clock())
            return {name: held.read(name).verdict for name in left}
        for master in (None, "{ ruined"):
            for how in ("left", "written new", "restored"):
                folder = tempfile.mkdtemp(prefix="amaze_storage_left_")
                self.addCleanup(shutil.rmtree, folder, True)
                self.assertEqual({guard.FRESH}, set(verdicts(folder).values()), "an empty folder")
                for relative in left.values():
                    put(folder, relative, b"{}")
                put(folder, "backup/" + old_master, {"users": {"u1": {"name": "Anna"}}, "policy": {
                    "library": {"version": 6}}})
                if master:
                    put(folder, guard.MASTER, master)
                with self.subTest(master=master, how=how):
                    self.assertEqual(guard.CORRUPT if master else guard.MISSING,
                                     guard.Guard(folder).read(guard.MASTER).verdict)
                    if how == "written new":
                        check_library.start_empty(folder, guard.MASTER, "u1")
                    elif how == "restored":
                        guard.Guard(folder, now=Clock()).restore(guard.MASTER, old_master, "u1")
                    self.assertEqual(shown, verdicts(folder))

    def test_ls08_backups_keep_the_newest_three_and_one_a_day_for_thirty_days(self):
        old = self.bytes_of(MATERIALS)
        self.save(MATERIALS, assets(2, "one"))
        name, _when = self.guard.backups(MATERIALS)[0]
        self.assertEqual(old, self.bytes_of(guard.BACKUP_DIR, name))
        self.clock.forward(minutes=5)
        self.save(MATERIALS, assets(2, "two"))
        self.assertEqual(1, len(self.guard.backups(MATERIALS)), "saves close together make one")
        self.clock.forward(minutes=40)
        self.save(MATERIALS, assets(2, "three"))
        self.assertEqual(2, len(self.guard.backups(MATERIALS)))
        for day in range(40):
            for hour in (0, 2, 4):
                self.save(MATERIALS, assets(2, "day %d hour %d" % (day, hour)))
                self.clock.forward(hours=2)
            self.clock.forward(hours=18)
        kept = self.guard.backups(MATERIALS)
        self.assertEqual(1, len({when.date() for _name, when in kept[:3]}),
                         "the newest three are one day's")
        days = [when.date() for _name, when in kept]
        self.assertEqual(len(set(days)) + 2, len(days), "one a day, plus the newest day's two")
        self.assertLessEqual((self.clock.at.date() - min(days)).days, guard.DAILY_BACKUP_DAYS)
        self.assertGreaterEqual(len(set(days)), guard.DAILY_BACKUP_DAYS - 1)

    def test_ls09_a_database_under_half_of_its_newest_backup_is_reported(self):
        self.save(MATERIALS, assets(12))
        self.clock.forward(hours=1)
        self.save(MATERIALS, assets(2))
        self.assertEqual((2, 12), self.guard.read(MATERIALS).shrunk)
        prefs = types.SimpleNamespace(dir=self.dir, library_user="u1")
        self.addCleanup(library_db.release, prefs)
        told = messages.DATABASE_SHRUNK % ("Materials", 2, "materials", 12, "materials")
        with mock.patch.object(library_db.debug, "alert") as alert:
            library_db.document(prefs, MATERIALS)    # the library in use: its user is told, once
            library_db.refresh(prefs)
            self.assertEqual([told], [one.args[0] for one in alert.call_args_list])
            self.clock.forward(hours=1)
            self.save(MATERIALS, assets(11))
            self.assertIsNone(self.guard.read(MATERIALS).shrunk)
            library_db.refresh(prefs)
            self.assertIsNone(library_db.document(prefs, MATERIALS).shrunk)
        self.assertEqual(1, alert.call_count, "told again after the database grew back")

        def locations(count):    # a per-user section: one user's table holds the locations
            return {"locations": {"u1": {"L%02d" % n: {"path": "/p%d" % n} for n in range(count)}}}
        self.save("files.json", locations(40))
        self.clock.forward(hours=1)
        self.save("files.json", locations(2))
        self.assertEqual((2, 40), self.guard.read("files.json").shrunk)

    def test_ls10_a_restore_keeps_the_file_it_replaces_as_an_undo_copy(self):
        old = self.bytes_of(MATERIALS)
        self.save(MATERIALS, assets(2, "mistake"))
        mistake = self.bytes_of(MATERIALS)
        self.clock.forward(minutes=1)
        self.guard.restore(MATERIALS, self.guard.backups(MATERIALS)[0][0], "u1")
        self.assertEqual(old, self.bytes_of(MATERIALS))
        undo = [name for name, _when in self.guard.backups(MATERIALS)
                if name.endswith(guard.UNDO_TAIL)]
        self.assertEqual(1, len(undo))
        self.assertEqual(mistake, self.bytes_of(guard.BACKUP_DIR, undo[0]))
        put(self.dir, "backup/%s.2026-11-01_090000.bak" % MATERIALS, b"not json")
        with self.assertRaises(guard.Refused):
            self.guard.restore(MATERIALS, "%s.2026-11-01_090000.bak" % MATERIALS, "u1")
        self.assertEqual(old, self.bytes_of(MATERIALS), "an unreadable backup replaced the file")

    def test_ls11_a_deleted_file_goes_to_the_days_trash_and_leaves_after_thirty_days(self):
        def trash(relative):
            change = self.guard.change("u1")
            change.trash(relative)
            change.commit()
        trash("materials/A003.png")
        self.assertFalse(os.path.exists(self.at("materials", "A003.png")))
        day = self.at(guard.TRASH_DIR, "2026-11-16", "materials")
        self.assertEqual(b"picture of A003", self.bytes_of(day, "A003.png"))
        put(self.dir, "materials/A003.png", b"another")
        trash("materials/A003.png")
        self.assertEqual(["A003 2.png", "A003.png"], sorted(os.listdir(day)))
        self.clock.forward(days=guard.TRASH_DAYS - 1)
        self.assertEqual(0, self.guard.expire_trash())
        self.clock.forward(days=2)
        self.assertEqual(1, self.guard.expire_trash())
        self.assertEqual([], os.listdir(self.at(guard.TRASH_DIR)))

    def test_ls12_nothing_is_written_moved_or_removed_outside_the_library(self):
        before = state(self.dir)
        change = self.guard.change("u1")
        change.put_file("materials/ok.mat", b"fine")
        change.put_file("../outside.mat", b"escaped")
        with self.assertRaises(hostos.PathOutsideBase):
            change.commit()
        self.assertEqual(before, state(self.dir))
        self.assertFalse(os.path.exists(os.path.join(os.path.dirname(self.dir), "outside.mat")))
        self.journal([{"op": "remove", "to": "../outside"}])
        guard.Guard(self.dir, now=self.clock)
        self.assertFalse(os.path.exists(self.at(guard.JOURNAL)), "the journal was not set aside")
        self.assertEqual(guard.FINE, self.guard.read(MATERIALS).verdict)
        from amaze.core import notes
        prefs = types.SimpleNamespace(dir=self.dir, library_user="u1")
        shot = put(self.dir, "shot.png", b"pasted")
        before = state(self.dir)
        for unsafe in ("..", "../..", "../../outside", "a/b"):
            for path_of in (lambda: material.asset_dir(prefs, CODE, unsafe),
                            lambda: versions.versions_dir(prefs, unsafe),
                            lambda: material.payload_path(prefs, unsafe, ".mat", MATERIALS),
                            lambda: tile_icons.thumbnail_path(prefs, unsafe, COLORS)):
                with self.assertRaises(hostos.PathOutsideBase, msg=unsafe):
                    path_of()
            self.assertEqual("", notes.copy_image_into_library(prefs, shot, "material:" + unsafe))
        self.assertEqual(before, state(self.dir))

    def test_ls15_two_sessions_on_one_computer_never_write_at_the_same_moment(self):
        before = state(self.dir)
        change = self.guard.change("u1")
        change.put_file("materials/A009.mat", b"nodes of A009")
        with hostos.file_lock(self.at(guard.JOURNAL)) as other_session:
            self.assertTrue(other_session)
            with self.assertRaises(OSError):
                change.commit()
        self.assertEqual(before, state(self.dir))
        other_cache = tempfile.mkdtemp(prefix="amaze_other_cache_")
        self.addCleanup(shutil.rmtree, other_cache, True)
        own_cache = hostos.cache_root()
        self.addCleanup(hostos.set_cache_override, own_cache)
        hostos.set_cache_override(other_cache)    # the other session's Cache Path differs
        with hostos.file_lock(self.at(guard.JOURNAL)) as other_session:
            hostos.set_cache_override(own_cache)
            self.assertTrue(other_session)
            with self.assertRaises(OSError, msg="two cache folders, two locks: both wrote"):
                change.commit()
        self.assertEqual(before, state(self.dir))
        change.commit()
        self.assertEqual(b"nodes of A009", self.bytes_of("materials", "A009.mat"))

    def test_ls16_a_file_another_program_holds_delays_the_change_without_losing_it(self):
        disk = faults.FaultDisk(busy="materials/A002.mat")
        held = guard.Guard(self.dir, disk=disk, now=self.clock)
        before = state(self.dir)
        alone = held.change("u1")
        alone.remove("materials/A002.mat")
        with self.assertRaises(OSError):
            alone.commit()
        self.assertEqual(before, state(self.dir), "a one-file change failed and changed something")
        change = held.change("u1")
        change.put(held.read(MATERIALS).ticket, assets(3, "tile"))
        change.put_file("materials/A009.mat", b"nodes of A009")
        change.remove("materials/A002.mat")
        tickets = change.commit()
        self.assertTrue(change.waiting)
        self.assertEqual(guard.HELD, held.read(MATERIALS).verdict)
        disk.free = True
        read = disk.read

        def journal_held(path):
            if os.path.basename(path) == guard.JOURNAL:
                raise PermissionError(13, "in use", path)
            return read(path)
        with mock.patch.object(disk, "read", journal_held):
            self.assertEqual(guard.HELD, held.read(MATERIALS).verdict)
            with self.assertRaises(PermissionError):
                held.recover()
        self.assertTrue(os.path.exists(self.at(guard.JOURNAL)), "a journal in use was given up")
        reading = held.read(MATERIALS)
        self.assertEqual((guard.FINE, tickets[MATERIALS].raw), (reading.verdict, reading.ticket.raw))
        self.assertFalse(os.path.exists(self.at("materials", "A002.mat")))
        self.assertFalse(os.path.exists(self.at(guard.JOURNAL)))

    def test_ls17_a_failed_write_leaves_the_library_as_it_was_and_says_so(self):
        for disk in [faults.FaultDisk(full_from=one) for one in (2, 3, 4)] + [
                faults.FaultDisk(busy=guard.JOURNAL)]:    # the last: no journal put in place
            held = guard.Guard(self.dir, disk=disk, now=self.clock)
            before = state(self.dir)
            change = held.change("u1")
            change.put(held.read(MATERIALS).ticket, assets(3, "tile"))
            change.put_file("materials/A009.mat", b"nodes of A009")
            change.put_file("materials/A010.mat", b"nodes of A010")
            with self.assertRaises(OSError):
                change.commit()
            scratches = [name for _root, _dirs, names in os.walk(self.dir)
                         for name in names if name.endswith(guard.SCRATCH)]
            self.assertEqual([], scratches, "write %d failed and left a scratch" % disk.writes)
            self.assertEqual(before, state(self.dir))
        library = documents.Library(self.dir, "u1", now=self.clock,
                                    disk=faults.FaultDisk(full_from=1))
        document = library.document(MATERIALS)
        document.put(ASSETS, "A9", {"name": "mine"})
        saved = document.save()
        self.assertEqual((False, documents.DENIED), (saved.ok, saved.reason))
        busy = documents.Library(self.dir, "u1", now=self.clock).document(MATERIALS)
        busy.put(ASSETS, "A8", {"name": "mine"})
        with hostos.file_lock(self.at(guard.JOURNAL)):    # another session here is saving
            refused = busy.save()
        for failed, said in ((saved, "the disk is full"),
                             (documents.Saved(False, documents.MOVED),
                              messages.SAVE_KEPT_MOVING % "Materials"),
                             (refused, messages.LIBRARY_BUSY_HERE)):
            with mock.patch.object(library_db.debug, "alert") as alert:
                library_db.report_save(failed, MATERIALS)
            self.assertEqual(messages.LIBRARY_WRITE_FAILED % said, alert.call_args[0][0])
        held = guard.Guard(self.dir, now=self.clock)
        path = held.path(MATERIALS)
        with mock.patch.object(held.disk, "read", side_effect=PermissionError(13, "denied", path)):
            reading = held.read(MATERIALS)    # this account may not read the file
        self.assertEqual((guard.HELD, "the file cannot be read:\n%s" % path),
                         (reading.verdict, reading.why))

    def test_ls41_a_save_whose_written_file_was_moved_away_writes_nothing_and_fails(self):
        put(self.dir, "materials/Oak__A7/A7.mat", b"old nodes")
        scratch = hostos.unique_scratch(self.at("materials", "Oak__A7", "A7.mat"))
        with open(scratch, "wb") as handle:
            handle.write(b"new nodes")
        os.rename(self.at("materials", "Oak__A7"), self.at("materials", "Pine__A7"))    # another session's rename
        before = state(self.dir)
        for with_record in (False, True):
            change = self.guard.change("u1")
            change.take("materials/Oak__A7/A7.mat", scratch)
            if with_record:    # the record is read as absent at the old path
                change.put_file("materials/Oak__A7/A7.json", b"{}", was=None)
            with self.assertRaises(guard.Moved, msg="a save of a file that is gone was reported done"):
                change.commit()
            self.assertEqual(before, state(self.dir))
        self.assertFalse(os.path.exists(self.at("materials", "Oak__A7")), "a second folder was made")

    def test_ls42_a_save_goes_through_when_another_computer_finished_the_waiting_change(self):
        class Raced(guard.Disk):
            """The other computer removes the journal just before this one does."""

            def remove(self, path):
                if os.path.basename(path) == guard.JOURNAL:
                    os.unlink(path)
                super().remove(path)
        held = guard.Guard(self.dir, now=self.clock)
        held.disk = Raced()
        for own_steps in (1, 2):    # 2: this save's own journal is removed by the other computer too
            put(self.dir, "materials/A005.mat.x" + guard.SCRATCH, b"the other computer's A005")
            self.journal([{"op": "swap", "from": "materials/A005.mat.x" + guard.SCRATCH,
                           "to": "materials/A005.mat"},
                          {"op": "remove", "to": "materials/A002.mat"}])
            change = held.change("u1")
            for name in ("A009", "A010")[:own_steps]:
                change.put_file("materials/%s.mat" % name, b"nodes of " + name.encode())
            change.commit()
            self.assertEqual("", change.waiting)
            self.assertEqual((b"the other computer's A005", b"nodes of A009"),
                             (self.bytes_of("materials", "A005.mat"),
                              self.bytes_of("materials", "A009.mat")))
            self.assertFalse(os.path.exists(self.at(guard.JOURNAL)))
        self.assertTrue(held.recover() is False and guard.FINE == held.read(MATERIALS).verdict)



@unittest.skipUnless(hou, "Houdini is not loaded")
class TheUsdFilesTest(unittest.TestCase):
    """A pane on the fixture library in the format before this one, none of its USD files there."""

    def setUp(self):
        from amaze.core import background
        self.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])    # its events run the work
        self.works = background.library_works
        test_support.pin_env(self, "OCIO", "/dev/null")    # a save checks it
        self.pane = test_support.fixture_pane(self)
        self.prefs = self.pane.prefs
        self.ids = {asset.name: str(asset.mat_id) for asset in self.pane.material_model.assets if asset.name}
        library_db.flush()
        folder = self.prefs.dir
        for asset_id in self.ids.values():
            os.remove(self.usd(asset_id))
        rows = json.loads(bytes_at(os.path.join(folder, MATERIALS)))
        rows.pop(usd_files.NO_USD)
        put(folder, MATERIALS, as_given(dict(rows, format=7)))
        for name in guard.DATABASES:    # the numbers of Amaze 2.25.0
            path = os.path.join(folder, name)
            held = json.loads(bytes_at(path)) if os.path.isfile(path) else None
            if name == guard.MASTER:
                held["policy"]["library"].update(version=12, database=7, record=4)
            if held is not None:
                put(folder, name, as_given(dict(held, format=7)))

    def usd(self, asset_id: str, folder: str = "") -> str:
        return material.payload_path(types.SimpleNamespace(dir=folder or self.prefs.dir), asset_id,
                                     library_files.USD_SUFFIX, MATERIALS)

    def open(self) -> None:
        """The library read from disk and opened, as after a restart."""
        from amaze.actions import check
        check.reload_after_check(self.pane)

    def recorded(self, folder: str = "") -> dict:
        """{asset name: its entry on disk}."""
        held = json.loads(bytes_at(os.path.join(folder or self.prefs.dir, MATERIALS)))[usd_files.NO_USD]
        return {name: {key: held[asset_id][key] for key in ("why", "needs", "again")}
                for name, asset_id in self.ids.items() if asset_id in held}

    def written(self, folder: str = "") -> set:
        return {name for name, asset_id in self.ids.items() if os.path.isfile(self.usd(asset_id, folder))}

    def finish(self) -> None:
        test_support.finish_imports(works=self.works)

    def test_ls62_the_open_library_gets_its_usd_files_while_the_pane_is_used(self):
        from amaze import preview
        from amaze.actions import materials as material_actions
        self.open()
        self.assertEqual((set(self.ids), set()), (set(self.recorded()), self.written()), "the open waited")
        self.assertTrue(test_support.pump_until(lambda: len(self.written()) == 2))
        self.assertTrue(self.works.busy(), "premise: it is still writing")
        killed = test_support.scratch_dir("amaze_ls62_") + "/library"    # the disk as a kill leaves it here
        self.addCleanup(shutil.rmtree, os.path.dirname(killed), True)
        shutil.copytree(self.prefs.dir, killed)
        first = self.written()
        model, before = self.pane.material_model, len(self.pane.material_model.assets)
        ok, reason, created = material_actions.import_asset_to_scene(    # one still without its file
            model, model.index(model.find_asset_row_by_id(self.ids["plastic"]), 0), target="mat")
        self.assertTrue(ok, reason)
        for node in created:
            self.addCleanup(test_support.drop_node, node)
        self.pane.choose_tab("code")
        saved = material_actions.add_asset(model, created[0], "", "", name="Meanwhile", render=False)
        self.pane.choose_tab("material")
        self.assertEqual(("Karma", before + 1, True), (str(saved), len(model.assets), self.works.busy()))
        self.finish()
        self.assertEqual((set(self.ids), {}), (self.written(), self.recorded()))
        for asset_id in self.ids.values():
            _prim, values, _assets, unresolved = test_support.usd_material(self.usd(asset_id))
            self.assertTrue(values and not unresolved)
        left = set(self.ids) - first
        self.assertEqual((first, left), (self.written(killed), left & set(self.recorded(killed))))
        settings = json.loads(bytes_at(os.path.join(self.prefs.path, "settings.json")))
        put(self.prefs.path, "settings.json", json.dumps(dict(settings, directory=killed)))
        with mock.patch.object(preview, "write_material", side_effect=preview.write_material) as writing:
            self.open()
            self.assertEqual(hostos.comparable_path(killed), hostos.comparable_path(self.prefs.dir),
                             "the open took another library")    # the settings list `/` on Windows too
            self.finish()
            self.assertEqual((set(self.ids), {}), (self.written(killed), self.recorded(killed)))
            self.assertEqual({self.ids[name] for name in left},
                             {str(call.args[3]) for call in writing.call_args_list}, "one was written again")
            self.open()
            self.assertFalse(self.works.busy(), "a library with all its files is written again")
        self.assertEqual([], [name for name in state(killed) if "scratch" in name or name.endswith(guard.SCRATCH)])

    def test_ls63_an_asset_that_cannot_be_written_keeps_why_and_is_tried_where_it_can_help(self):
        from amaze import preview
        from amaze.render import nodes
        record = os.path.splitext(self.usd(self.ids["Metal"]))[0] + ".json"
        whole = bytes_at(record)
        lacking = json.loads(whole)
        lacking["builder"]["type"] = "a_renderers_own_builder"
        put(os.path.dirname(record), os.path.basename(record), as_given(lacking))
        real, outcomes = preview.write_material, {
            self.ids["Bricks"]: hou.OperationFailed("no surface"), self.ids["gold"]: OSError("the disk is full")}
        asked = []

        def write(source, path, prim_name, asset_id, preferences):
            asked.append(next(name for name, key in self.ids.items() if key == str(asset_id)))
            if str(asset_id) in outcomes:
                raise outcomes[str(asset_id)]
            real(source, path, prim_name, asset_id, preferences)
        with mock.patch.object(preview, "write_material", write):
            self.open()
            self.finish()
            found = self.recorded()
            self.assertEqual({"Metal", "Bricks", "gold"}, set(found))
            self.assertEqual((usd_files.entry(messages.USD_NO_FILE_MADE),
                              usd_files.entry("the disk is full", again=True), "a_renderers_own_builder"),
                             (found["Bricks"], found["gold"], found["Metal"]["needs"]), found["Metal"])
            self.assertIn("a_renderers_own_builder", found["Metal"]["why"])
            self.assertEqual(messages.USD_NEEDS_NODE_TYPE % "a_renderers_own_builder", usd_files.why_none(
                self.prefs, MATERIALS, self.ids["Metal"]))
            del asked[:]
            self.open()    # the disk is still full, the renderer still missing
            self.finish()
            self.assertEqual((["gold"], found), (asked, self.recorded()))
            outcomes.clear()
            del asked[:]
            put(os.path.dirname(record), os.path.basename(record), whole)
            with mock.patch.object(nodes, "node_type_available", return_value=True):    # it is installed here
                self.open()
                self.finish()
        self.assertEqual((["Metal", "gold"], {"Bricks": usd_files.entry(messages.USD_NO_FILE_MADE)}),
                         (sorted(asked), self.recorded()))

    def test_ls64_the_record_goes_with_its_asset_and_is_back_when_the_delete_fails(self):
        self.open()
        self.works.cancel(now=True)
        model, gold = self.pane.material_model, self.ids["gold"]
        with test_support.full_disk_for(os.path.join(self.prefs.dir, MATERIALS)), \
                mock.patch.object(library_db.debug, "refuse"):
            self.assertEqual(0, model.remove_rows([model.find_asset_row_by_id(gold)]))
        self.assertEqual(usd_files.entry(), {key: usd_files.listed(self.prefs, MATERIALS, gold)[key]
                                             for key in ("why", "needs", "again")})
        self.assertEqual(1, model.remove_rows([model.find_asset_row_by_id(gold)]))
        self.assertEqual((None, set(self.ids) - {"gold"}),
                         (usd_files.listed(self.prefs, MATERIALS, gold), set(self.recorded())))

    def test_ls65_a_usd_file_and_its_entry_change_in_one_save(self):
        self.open()
        before = {path: data for path, data in state(self.prefs.dir).items() if path.startswith("materials")}
        with test_support.full_disk_for(os.path.join(self.prefs.dir, MATERIALS)), \
                mock.patch.object(library_db.debug, "alert") as told:
            self.finish()
        self.assertEqual((before, set(self.ids), True), (
            {path: data for path, data in state(self.prefs.dir).items() if path.startswith("materials")},
            set(self.recorded()), told.called), "(the files, the entries on disk, an alert)")
        self.assertEqual({asset_id: usd_files.entry() for asset_id in self.ids.values()}, {
            asset_id: {key: usd_files.listed(self.prefs, MATERIALS, asset_id)[key] for key in usd_files.entry()}
            for asset_id in self.ids.values()}, "the entries held")
        self.open()
        self.finish()
        self.assertEqual((set(self.ids), {}), (self.written(), self.recorded()))

    def builder(self, name: str, texture=None):
        """A Karma material in /mat, its base colour read from `texture`, a COP or a path."""
        from amaze.render import nodes

        def produce(builder):
            surface = builder.createNode("mtlxstandard_surface", "surface")
            if texture is not None:
                image = builder.createNode("mtlximage", "image")
                image.parm("file").set("op:" + texture.path())
                surface.setNamedInput("base_color", image, 0)
            return surface
        with hou.undos.disabler():
            made = nodes.build_material(hou.node("/mat"), name, nodes.make_karma_builder, produce).builder
        self.addCleanup(test_support.drop_node, made)
        return made

    def test_ls66_the_nodes_tell_an_assets_own_failure_from_the_disks(self):
        import signal
        import subprocess
        from amaze import preview
        from amaze.render import asset_usd
        gold, found = self.ids["gold"], {}
        with hou.undos.disabler():
            cops, setup = (hou.node("/obj").createNode(kind, "ls66_" + kind) for kind in ("copnet", "lopnet"))
            for made in (cops, setup):
                self.addCleanup(test_support.drop_node, made)
            picture, gone = cops.createNode("fractalnoise"), cops.createNode("file")
            gone.parm("filename").set("/nowhere/none.exr")
            broken, bad_lop = self.builder("ls66_broken"), setup.createNode("cube", "bad")
            broken.node("surface").parm("specular_roughness").setExpression("1/0", hou.exprLanguage.Python)
            bad_lop.parm("size").setExpression("1/0", hou.exprLanguage.Python)

        def locked(folder):
            if hostos.is_windows():    # a mode bit closes no folder there: its list of rights does, for everyone
                subprocess.run(["icacls", folder, "/deny", "*S-1-1-0:(WD,AD)"], check=True, capture_output=True)
            else:
                os.chmod(folder, 0o555)

        def full(_folder):
            import resource    # not on Windows, which has no file size limit for one process
            kept = signal.signal(signal.SIGXFSZ, signal.SIG_IGN), resource.getrlimit(resource.RLIMIT_FSIZE)
            resource.setrlimit(resource.RLIMIT_FSIZE, (20000, kept[1][1]))    # the picture is larger
            return lambda: (resource.setrlimit(resource.RLIMIT_FSIZE, kept[1]),
                            signal.signal(signal.SIGXFSZ, kept[0]))

        def written(name, source, disk=lambda folder: None) -> None:
            def write(folder, path):
                put_back = disk(folder)
                try:
                    if source.type().category() == hou.lopNodeTypeCategory():
                        preview.write_stage(source, path)
                    else:
                        preview.write_material(source, path, "ls66", gold, self.prefs)
                finally:
                    if put_back:
                        put_back()
            staged, entry = asset_usd.staged(self.prefs, gold, MATERIALS, write)
            asset_record.discard(staged)
            found[name] = entry and (bool(entry["why"]), entry["again"], self.prefs.dir in entry["why"])
        written("a sound material", self.builder("ls66_sound", picture))
        written("a node with an error", broken)
        written("a COP with no picture", self.builder("ls66_gone", gone))
        written("a folder that takes no file", self.builder("ls66_locked"), locked)
        if not hostos.is_windows():
            written("a disk full at the picture", self.builder("ls66_full", picture), full)
        written("a sound setup", setup.createNode("cube", "good"))
        written("a setup with an error", bad_lop)
        written("a setup, a folder that takes no file", setup.node("good"), locked)
        own, disk = (True, False, False), (True, True, False)    # (a reason, tried again, the library's path)
        full_disk = {} if hostos.is_windows() else {"a disk full at the picture": disk}
        self.assertEqual({
            "a sound material": None, "a node with an error": own, "a COP with no picture": own,
            "a folder that takes no file": disk, "a sound setup": None,
            "a setup with an error": own, "a setup, a folder that takes no file": disk, **full_disk}, found)

    def copied(self) -> str:
        """A second library as this one is on disk now."""
        folder = test_support.scratch_dir("amaze_ls67_") + "/library"
        self.addCleanup(shutil.rmtree, os.path.dirname(folder), True)
        shutil.copytree(self.prefs.dir, folder)
        return folder

    def named(self, folder: str) -> None:
        """settings.json names `folder`, as another pane's Apply leaves it."""
        settings = json.loads(bytes_at(os.path.join(self.prefs.path, "settings.json")))
        put(self.prefs.path, "settings.json", json.dumps(dict(settings, directory=folder)))

    def test_ls67_the_writing_goes_on_when_the_library_stays_open_and_in_every_other(self):
        from amaze.dialogs import check_dialog, prefs_window
        from amaze.prefs import persistence
        home, other, third = self.prefs.dir, self.copied(), self.copied()
        self.open()
        ours, theirs = (library_db.folder_key(folder) for folder in (home, other))
        waiting = self.works.items_of(ours)
        self.assertEqual(len(self.ids), len(waiting), "premise: every file is still to write")
        shown, during = prefs_window.AmazePrefsState(self.prefs, pane=self.pane), []
        shown._check_button = check_library.REPAIR
        with mock.patch.object(check_dialog, "show", lambda *args, **how: during.append(self.works.items_of(ours))):
            shown.checkOrRepair()    # Cancel: nothing changed, no reload
        self.assertEqual(([set()], waiting), (during, self.works.items_of(ours)), "Check Library, closed")
        gone = os.path.dirname(third) + "/gone"
        os.mkdir(gone)
        self.prefs.libraries.append(gone)
        self.named(gone)
        with mock.patch.object(library_db.debug, "refuse") as refused:
            self.pane.library.reload()
        self.assertEqual((1, True, waiting), (
            refused.call_count, self.pane.library.serves(home), self.works.items_of(ours)), "a reload that fails")
        self.named(other)
        beside = test_support.another_pane(self)
        self.assertEqual((waiting, waiting), (self.works.items_of(ours), self.works.items_of(theirs)))
        going = self.works.work_of(theirs)
        with mock.patch.object(type(self.prefs), "save", persistence._Persistence.save):
            self.assertTrue(self.pane.library.switch_to(third))
        self.assertEqual((set(), True, True), (self.works.items_of(ours), self.works.work_of(theirs) is going,
                                               beside.library.serves(other)), "a switch in the other pane")
        self.finish()
        self.assertEqual((set(), set(self.ids), set(self.ids)),
                         tuple(self.written(folder) for folder in (home, other, third)))

    def test_qm43_a_pane_shows_the_writing_of_its_own_library_named_by_what_started_it(self):
        from amaze.pane import pane as pane_mod
        home, other = self.prefs.dir, self.copied()
        self.open()
        self.finish()
        self.named(other)
        beside = test_support.another_pane(self)
        self.assertEqual((None, pane_mod.LIBRARY_UPDATE), (self.pane._shown_work(), beside._shown_work()))
        self.finish()
        self.assertEqual((None, None), (self.pane._shown_work(), beside._shown_work()))
        library_db.document(self.prefs, MATERIALS)
        usd_files.note(self.prefs, MATERIALS, self.ids["gold"], usd_files.entry())    # as Import Package leaves it
        library_db.flush(self.prefs)
        self.assertTrue(self.pane.library.serves(home))
        self.named(home)
        self.open()
        self.assertEqual((pane_mod.USD_FILES, None), (self.pane._shown_work(), beside._shown_work()))
        self.finish()
        self.assertEqual((None, None), (self.pane._shown_work(), beside._shown_work()))

    def test_ls68_a_type_this_computer_lacks_is_read_from_houdinis_own_warning(self):
        from amaze.render import nodes, setup_usd
        folder, type_name = test_support.scratch_dir("amaze_ls68_"), "amaze.probe::ls68_lop::2.0"
        self.addCleanup(shutil.rmtree, folder, True)
        archive, tool = (os.path.join(folder, name) for name in ("setup.mat", "probe.hda"))
        with hou.undos.disabler():
            network = hou.node("/obj").createNode("lopnet", "ls68")
            self.addCleanup(test_support.drop_node, network)
            network.createNode("subnet").createDigitalAsset(type_name, tool, "Probe")
            network.saveItemsToFile(network.allItems(), archive)
            for child in network.children():
                child.destroy()
            hou.hda.uninstallFile(tool)
            self.assertFalse(nodes.node_type_available(type_name), "premise: the type is not installed")
            missing = nodes.load_items(network, archive)
        self.assertEqual(type_name, nodes.lacked_type(missing), missing)
        asset, found = types.SimpleNamespace(mat_id=self.ids["gold"], cop_net={}), []
        for line in (missing, "Warning: Bad node type"):    # the second: a wording this Amaze cannot read
            with mock.patch.object(nodes, "load_items", return_value=line):
                found.append(setup_usd.staged_from_saved(self.prefs, asset)[1])
        self.assertEqual([usd_files.entry(messages.USD_NEEDS_NODE_TYPE % type_name, type_name),
                          usd_files.entry(messages.USD_LACKS_NODE_TYPE, again=True)],
                         found)

    def test_ls69_no_reason_in_the_library_holds_a_path_of_a_computer(self):
        from amaze import preview
        put(os.path.dirname(self.usd(self.ids["Metal"])), self.ids["Metal"] + ".mat", b"")    # still being synced
        raised = {self.ids["gold"]: PermissionError(errno.EACCES, "Permission denied", self.prefs.dir + "x.usd"),
                  self.ids["Bricks"]: OSError(errno.EIO, "Input/output error", self.prefs.dir + "x.usd")}
        real = preview.write_material

        def write(source, path, prim_name, asset_id, preferences):
            if str(asset_id) in raised:
                raise raised[str(asset_id)]
            real(source, path, prim_name, asset_id, preferences)
        with mock.patch.object(preview, "write_material", write):
            self.open()
            self.finish()
        found = self.recorded()
        self.assertEqual({"Metal", "gold", "Bricks"}, set(found))
        for name, held in found.items():
            with self.subTest(name):
                self.assertEqual((True, False, False), (
                    held["again"], self.prefs.dir.strip("/") in held["why"], "\n" in held["why"]), held)
        self.assertEqual(("its folder is read-only", "the disk reported: Input/output error"),
                         (found["gold"]["why"], found["Bricks"]["why"]))
        self.the_nodes_reasons()
        self.a_damaged_networks_reasons()

    def reason(self, source) -> tuple:
        """(the reason kept for a scene node, or for what `source(lib)` places, the log's words for it)."""
        from amaze import preview
        from amaze.core import debug
        from amaze.render import asset_usd

        def write(_folder, path):
            if not callable(source) and source.type().category() == hou.lopNodeTypeCategory():
                preview.write_stage(source, path)
            else:
                preview.write_material(source, path, "probe", self.ids["gold"], self.prefs)
        with mock.patch.object(debug, "ledger") as logged:
            staged, entry = asset_usd.staged(self.prefs, self.ids["gold"], MATERIALS, write)
        asset_record.discard(staged)
        return (entry or {}).get("why"), self.in_the_log(logged)

    def in_the_log(self, logged) -> str:
        """Houdini's words in the one event of an asset not written, which names the asset."""
        told = [call.kwargs for call in logged.call_args_list if call.args[1] == "usd not written"]
        self.assertEqual([self.ids["gold"]], [data["asset_id"] for data in told])
        return told[0].get("error", "")

    def the_nodes_reasons(self) -> None:
        """Nodes whose error text holds a path: the reason has none, the log has the text."""
        python, home = hou.exprLanguage.Python, "/home/someone/pictures"
        with hou.undos.disabler():
            setup = hou.node("/obj").createNode("lopnet", "ls69")
            self.addCleanup(test_support.drop_node, setup)
            layer, code, sop = (setup.createNode(kind) for kind in ("reference", "pythonscript", "sopcreate"))
            layer.parm("filepath1").set(home + "/none.usd")
            code.parm("python").set("open('%s/v.txt')" % home)
            read = sop.node("sopnet/create").createNode("file")
            read.parm("file").set(home + "/none.bgeo.sc")
            read.setDisplayFlag(True)
            opens, module = self.builder("ls69_opens"), self.builder("ls69_module")
            for made, expression in ((opens, "float(open('%s/v.txt').read())"),
                                     (module, "__import__('hou').readBinaryFile('%s/v.txt')")):
                made.node("surface").parm("specular_roughness").setExpression(expression % home, python)
        for name, source, path in (
                ("a missing layer file", layer, home), ("a File SOP", sop, home), ("a Python LOP", code, home),
                ("an expression that opens a file", opens, home), ("a traceback in a module", module, "hou.py")):
            with self.subTest(name):
                why, logged = self.reason(source)
                self.assertFalse([word for word in (home, "hou.py", "/obj") if word in why], why)
                self.assertRegex(why, "^" + messages.USD_NODE_HAS_ERROR % r"[\w/]+" + "$")
                self.assertIn(path, logged, "Houdini's text is not in the log")

    def a_damaged_networks_reasons(self) -> None:
        """A `.mat` that is no network: a material's and a setup's reason, and the import's sentence."""
        from amaze.core import debug
        from amaze.render import material_usd, nodes, setup_usd
        gold = self.pane.material_model.assets[self.pane.material_model.find_asset_row_by_id(self.ids["gold"])]
        for module, section in ((material_usd, MATERIALS), (setup_usd, NODES)):
            path = material.payload_path(self.prefs, gold.mat_id, library_files.NETWORK_SUFFIX, section)
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with self.subTest(section):
                put(os.path.dirname(path), os.path.basename(path), b"garbage" * 50)
                with mock.patch.object(debug, "ledger") as logged:
                    staged, entry = module.staged_from_saved(self.prefs, gold)
                asset_record.discard(staged)
                self.assertEqual(usd_files.entry(messages.USD_MAT_DAMAGED), entry)
                self.in_the_log(logged)
        ok, told, _made = nodes.NodeHandler(self.prefs).import_asset_to_scene(gold, target="mat")
        self.assertEqual((False, True, True), (ok, messages.USD_MAT_DAMAGED in told, self.prefs.dir in told), told)

    def test_ls73_the_reason_names_the_node_as_the_asset_holds_it(self):
        python = hou.exprLanguage.Python

        def spoilt(node, parm="specular_roughness"):
            node.parm(parm).setExpression("1/0", python)
            return node
        with hou.undos.disabler():
            cops, setup = (hou.node("/obj").createNode(kind, "ls73_" + kind) for kind in ("copnet", "lopnet"))
            for made in (cops, setup):
                self.addCleanup(test_support.drop_node, made)
            gone, inner_cop = cops.createNode("file", "gone"), cops.createNode("subnet", "inner")
            within = inner_cop.createNode("file", "within")
            for each in (gone, within):
                each.parm("filename").set("/nowhere/none.exr")
            surface, nested, pair = (self.builder("ls73_" + name) for name in ("surface", "nested", "pair"))
            spoilt(surface.node("surface"))
            subnet = nested.collapseIntoSubnet((nested.node("surface"),), "inner")
            spoilt(subnet.node("surface"))
            first = spoilt(pair.createNode("mtlxconstant", "first"), "value")
            pair.node("surface").setNamedInput("specular_roughness", first, 0)
            spoilt(pair.node("surface"), "metalness")
            nowhere, ticks = (self.builder("ls73_" + name, gone) for name in ("nowhere", "ticks"))
            nowhere.node("image").parm("file").set("op:/obj/nowhere/lost")
            ticks.node("image").parm("file").set("`nosuchfunc(`")
            loose = [self.builder("ls73_loose").createNode(kind, kind) for kind in (
                "mtlxstandard_surface", "mtlxdisplacement")]
            spoilt(loose[1], "scale")
            bad = spoilt(setup.createNode("cube", "bad"), "size")
            below = bad.createOutputNode("xform", "below")
            box = setup.createNode("subnet", "box")
            inside = box.createNode("reference", "inside")
            inside.parm("filepath1").set("/nowhere/none.usd")
            box.node("output0").setInput(0, inside)
            sop = setup.createNode("sopcreate", "sop")
            read = sop.node("sopnet/create").createNode("file", "read")
            read.parm("file").set("/nowhere/none.bgeo.sc")
            read.setDisplayFlag(True)
        node, cop = messages.USD_NODE_HAS_ERROR, messages.USD_COP_NO_PICTURE
        for name, source, expected in (
                ("in the material", surface, node % "surface"),
                ("in a subnet of it", nested, node % "inner/surface"),
                ("two, one reads the other", pair, node % "first"),
                ("an expression in backticks", ticks, node % "image"),
                ("nodes saved loose", lambda lib: hou.copyNodesTo(loose, lib), node % "mtlxdisplacement"),
                ("a COP", self.builder("ls73_gone", gone), cop % "gone"),
                ("a COP in a subnet", self.builder("ls73_within", within), cop % "inner/within"),
                ("a COP that is not there", nowhere, cop % "lost"),
                ("the node shown", bad, node % "bad"), ("above the node shown", below, node % "bad"),
                ("in a LOP subnet", box, node % "box/inside"),
                ("in a SOP Create", sop, node % "sop/sopnet/create/read")):
            with self.subTest(name):
                self.assertEqual(expected, self.reason(source)[0])

    def test_ls70_a_refused_new_asset_leaves_no_entry(self):
        from amaze.core import material as material_mod
        self.open()
        self.finish()
        model, new = self.pane.material_model, material_mod.Material()
        new.set_data("Refused", "", "", "Karma")

        def save(_staging, _own):
            usd_files.note(self.prefs, MATERIALS, new.mat_id, usd_files.entry("no surface"))
            return True
        with mock.patch.object(library_db, "takes_change", return_value=False), \
                mock.patch.object(library_db, "refuse"):
            self.assertFalse(model.save_new(new, save))
        self.assertIsNone(usd_files.listed(self.prefs, MATERIALS, new.mat_id))
        library_db.flush(self.prefs)
        self.assertNotIn(new.mat_id, json.loads(bytes_at(os.path.join(self.prefs.dir, MATERIALS))).get(
            usd_files.NO_USD, {}))

    def test_ls72_a_run_says_at_its_end_how_many_files_it_could_not_write(self):
        from amaze import preview
        from amaze.actions import usd_files as usd_actions
        from amaze.core import debug
        real, asked, told, at = preview.write_material, [], [], {}
        bricks, gold, metal = (self.ids[name] for name in ("Bricks", "gold", "Metal"))
        failing = {bricks: hou.OperationFailed("no surface"), gold: OSError("the disk is full")}

        def write(source, path, prim_name, asset_id, preferences):
            asked.append(str(asset_id))
            at.get(len(asked), lambda: None)()
            if str(asset_id) in failing:
                raise failing[str(asset_id)]
            real(source, path, prim_name, asset_id, preferences)

        def run() -> str:
            """What the status line shows once the writing an open starts has ended."""
            del asked[:]
            self.open()
            self.finish()
            return told[-1]

        def all_to_write_again() -> None:
            for asset_id in self.ids.values():
                usd_files.note(self.prefs, MATERIALS, asset_id, usd_files.entry())
            library_db.flush(self.prefs)
        with mock.patch.object(preview, "write_material", write), \
                mock.patch.object(debug, "status", side_effect=told.append):
            self.assertEqual(messages.USD_FILES_NOT_WRITTEN % (2, len(self.ids)), run())
            usd_files.note(self.prefs, MATERIALS, metal, usd_files.entry("a type", "a_type_no_houdini_has"))
            library_db.flush(self.prefs)
            self.assertEqual((messages.USD_FILES_NOT_WRITTEN % (1, 1), [gold]), (run(), asked))
            failing.clear()
            self.assertEqual(("", [gold]), (run(), asked), "a run that wrote its files said something")

            all_to_write_again()
            failing.update(dict.fromkeys(self.ids.values(), hou.OperationFailed("no surface")))
            at[2] = self.works.cancel    # the stop button, in the second asset's turn
            self.assertEqual((messages.USD_FILES_NOT_WRITTEN % (2, 2), 2), (run(), len(asked)))
            at.clear()
            all_to_write_again()
            del asked[:]
            self.open()
            self.assertTrue(test_support.pump_until(lambda: asked))
            home, self.prefs.dir = self.prefs.dir, self.copied()    # a switch: the settings name the next one
            try:
                usd_actions.stop(home)
                self.assertEqual(messages.USD_FILES_NOT_WRITTEN % (len(asked), len(asked)), told[-1])
            finally:
                self.prefs.dir = home


class _TwoUsers(unittest.TestCase):
    """One library folder opened by two users, each in a session of their own."""

    def setUp(self):
        self.dir = tempfile.mkdtemp(prefix="amaze_storage_two_")
        self.addCleanup(shutil.rmtree, self.dir, True)
        self.now = datetime.datetime(2026, 11, 16, 10, 0, 0)
        seed = self.open(ANNA).document(MATERIALS)
        seed.put(ASSETS, "A1", {"name": "Brick", "tags": ["wall"], "renderer": "Karma"})
        seed.put(ASSETS, "A2", {"name": "Oak", "renderer": "Redshift"})
        self.assertTrue(seed.save())
        self.anna = self.open(ANNA).document(MATERIALS)
        self.erik = self.open(ERIK).document(MATERIALS)

    def open(self, user, **how) -> documents.Library:
        return documents.Library(self.dir, user, now=lambda: self.now, **how)

    def on_disk(self) -> dict:
        with open(os.path.join(self.dir, MATERIALS), encoding="utf-8") as handle:
            return json.load(handle)

    def both_save(self) -> dict:
        self.assertTrue(self.anna.save())
        self.assertTrue(self.erik.save())
        return self.on_disk()

    def overwrite(self, change, *first) -> None:
        """A `change` saved over the saves `first`, which reach the file after its check of it."""
        late = self.open(ERIK, disk=faults.FaultDisk(
            between=lambda: [self.assertTrue(save()) for save in first])).document(MATERIALS)
        change(late)
        with mock.patch.object(hostos, "file_lock",    # two computers: neither sees the other's lock
                               lambda path: contextlib.nullcontext(True)):
            self.assertTrue(late.save())


class TwoSessionsTest(_TwoUsers):
    """Requirements on what two users or two sessions do to one database."""

    def test_ls03_a_save_never_overwrites_what_another_session_saved_since_its_read(self):
        self.anna.put(ASSETS, "A3", {"name": "Anna's"})
        self.erik.edit(ASSETS, "A1", renderer="Octane")
        saved = self.both_save()[ASSETS]
        self.assertEqual({"A1", "A2", "A3"}, set(saved))
        self.assertEqual("Octane", saved["A1"]["renderer"])
        self.anna.put_mine(STARS, "A1", True)
        self.assertTrue(self.anna.save())
        here, there = (self.open(ANNA).document(MATERIALS) for _ in range(2))    # one user, two sessions
        here.put_mine(STARS, "A2", True)
        there.put_mine(STARS, "A1", None)
        self.assertTrue(here.save() and there.save())
        self.assertEqual({"A2": True}, self.on_disk()[STARS][ANNA],
                         "a session's heart change was lost")
        self.anna.refresh()    # two computers save in the same moment: Erik's replaces Anna's two
        self.anna.put(ASSETS, "A4", {"name": "Anna's fourth"})
        self.anna.edit(ASSETS, "A2", name="Anna's oak")
        self.anna.put_mine(STARS, "A4", True)

        def again():
            self.anna.drop(ASSETS, "A3")
            return self.anna.save()
        self.overwrite(lambda late: (late.put(ASSETS, "E4", {"name": "Erik's fourth"}),
                                     late.edit(ASSETS, "A2", renderer="Octane")),
                       self.anna.save, again)
        lost = self.on_disk()
        self.assertEqual({"A1", "A2", "A3", "E4"}, set(lost[ASSETS]), "premise: no save was replaced")
        self.anna.refresh()
        self.assertTrue(self.anna.save())
        both = self.on_disk()
        self.assertEqual({"A1", "A2", "A4", "E4"}, set(both[ASSETS]),
                         "a save another computer replaced in the same moment was lost")
        self.assertEqual(("Anna's oak", "Octane", True), (
            both[ASSETS]["A2"]["name"], both[ASSETS]["A2"]["renderer"], both[STARS][ANNA].get("A4")))
        self.anna.put(ASSETS, "A5", {"name": "Anna's fifth"})
        self.overwrite(lambda late: late.drop(ASSETS, "E4"), self.anna.save)
        self.anna.put(ASSETS, "A6", {"name": "Anna's sixth"})    # found by the next save, not a read
        self.assertTrue(self.anna.save())
        self.assertEqual({"A1", "A2", "A4", "A5", "A6"}, set(self.on_disk()[ASSETS]))
        disk = faults.FaultDisk()
        racing = self.open(ERIK, disk=disk).document(MATERIALS)
        racing.put(ASSETS, "E9", {"name": "Erik's"})
        disk.racing = MATERIALS
        outcome = racing.save()
        self.assertEqual((False, documents.MOVED), (outcome.ok, outcome.reason))
        self.assertNotIn("E9", self.on_disk()[ASSETS], "a save overwrote a file that kept changing")
        self.assertIn("R%d" % disk.races, self.on_disk()[ASSETS])
        prefs = types.SimpleNamespace(dir=test_support.with_fixture_user(self.dir),
                                      library_user=test_support.FIXTURE_USER)
        self.addCleanup(library_db.release, prefs)
        own = material.claim_asset_dir(prefs, MATERIALS, "A1", "Brick")
        put(own, "A1.json", asset_record.encode({
            "format": asset_record.FORMAT, asset_record.BUILDER: {"type": "old"}}))
        real = guard.Change.commit

        def raced(change):    # another session saves the network between this read and commit
            if not raced.done:
                raced.done = put(own, "A1.json", asset_record.encode(
                    {"format": asset_record.FORMAT, asset_record.BUILDER: {"type": "new"}}))
            return real(change)
        raced.done = ""
        with library_db.library_for(prefs).holding():    # saved below, not at once
            library_db.document(prefs, MATERIALS).edit(ASSETS, "A1", tags=["mine"])
        with mock.patch.object(guard.Change, "commit", raced):
            self.assertTrue(library_db.save(prefs, MATERIALS))
        found = asset_record.read(os.path.join(own, "A1.json"))
        self.assertEqual(("new", ["mine"]), (found[asset_record.BUILDER]["type"],
                                             found[asset_record.METADATA]["tags"]))
        from amaze.core import library    # a delete meets another session's edit of that asset
        held = library_db.document(prefs, MATERIALS)
        held.put("comments", "A1", {"text": "keep"})
        self.assertTrue(library_db.save(prefs, MATERIALS))
        model = library.MaterialLibrary(prefs)
        other = self.open(ERIK).document(MATERIALS)
        other.edit(ASSETS, "A1", renderer="Arnold")
        self.assertTrue(other.save())
        self.assertEqual(0, model.remove_rows([model.find_asset_row_by_id("A1")]),
                         "an asset another session edited since was counted as deleted")
        self.assertTrue(os.path.isfile(os.path.join(own, "A1.json")),
                        "the asset's row was kept by the merge and its folder went to the trash")
        kept = self.on_disk()
        self.assertEqual(("Arnold", "keep"),
                         (kept[ASSETS]["A1"]["renderer"], kept["comments"]["A1"]["text"]))

    def test_ls74_an_edit_of_an_asset_another_session_deleted_brings_it_back_whole(self):
        prefs = types.SimpleNamespace(dir=test_support.with_fixture_user(self.dir),
                                      library_user=test_support.FIXTURE_USER)
        self.addCleanup(library_db.release, prefs)
        held = library_db.document(prefs, MATERIALS)
        builder = {"format": asset_record.FORMAT, asset_record.BUILDER: {"type": "karma"}}
        commits, real = [], guard.Change.commit

        def counted(change):
            commits.append(change)
            return real(change)

        def another_session_deletes(asset_id: str, folder: str) -> None:
            other = self.open(ERIK).document(MATERIALS)
            for section in (ASSETS, "comments"):
                self.assertTrue(other.drop(section, asset_id))
            self.assertTrue(other.take_everyones(STARS, asset_id))
            self.assertTrue(other.save(also=lambda change: change.trash("materials/" + folder)))
            self.assertFalse(os.path.exists(os.path.join(self.dir, "materials", folder)))
        for asset_id, name, reread in (("A1", "Brick", False), ("A2", "Oak", True)):
            own = material.claim_asset_dir(prefs, MATERIALS, asset_id, name)
            folder = os.path.basename(own)
            for relative, data in ((".json", asset_record.encode(builder)), (".mat", b"nodes")):
                put(own, asset_id + relative, data)
            put(own, "textures/wall.png", b"texture")
            put(own, "versions/old.mat", b"a version deleted earlier that day")
            with library_db.library_for(prefs).holding():
                held.put("comments", asset_id, {"text": "keep"})
                held.put_mine(STARS, asset_id, True)
            self.assertTrue(library_db.save(prefs, MATERIALS))
            earlier = self.open(ERIK).guard.change(ERIK)
            earlier.trash("materials/%s/versions/old.mat" % folder)
            earlier.commit()
            with library_db.library_for(prefs).holding():
                held.edit(ASSETS, asset_id, name="New " + name)
            another_session_deletes(asset_id, folder)
            if reread:    # the delete is read before the save, and a picture is pasted into a comment
                held.refresh()
                put(material.claim_asset_dir(prefs, MATERIALS, asset_id, name), "comments/new.png", b"new")
            commits.clear()
            with mock.patch.object(library_db.debug, "alert") as alert, \
                    mock.patch.object(guard.Change, "commit", counted):
                self.assertTrue(library_db.save(prefs, MATERIALS))
            self.assertEqual(1 if reread else 2, len(commits), "the refused try, and one change")
            own = os.path.join(self.dir, "materials", "New %s__%s" % (name, asset_id))
            found = {os.path.relpath(os.path.join(here, one), own).replace(os.sep, "/")
                     for here, _folders, names in os.walk(own) for one in names}
            self.assertEqual({asset_id + ".json", asset_id + ".mat", "textures/wall.png"}
                             | ({"comments/new.png"} if reread else set()), found,
                             "the asset's row came back without its files")
            record = asset_record.read(os.path.join(own, asset_id + ".json"))
            self.assertEqual(("karma", "New " + name), (record[asset_record.BUILDER]["type"],
                                                        record[asset_record.METADATA]["name"]))
            disk = self.on_disk()
            self.assertEqual(("New " + name, "keep", True), (
                disk[ASSETS][asset_id]["name"], disk["comments"].get(asset_id, {}).get("text"),
                disk[STARS].get(test_support.FIXTURE_USER, {}).get(asset_id)))
            self.assertEqual([messages.EDIT_KEPT_OVER_DELETE % ("New " + name)],
                             [told.args[0] for told in alert.call_args_list])

    def test_ls94_what_another_computer_removed_after_this_ones_save_is_not_put_back(self):
        self.anna.put(ASSETS, "A3", {"name": "Anna's"})
        self.assertTrue(self.anna.save())
        self.erik.refresh()
        self.erik.drop(ASSETS, "A3")
        self.assertTrue(self.erik.save())
        self.anna.refresh()
        self.assertEqual((None, False), (self.anna.get(ASSETS, "A3"), self.anna.dirty))
        for count in range(guard.SAVES_KEPT + 2):    # Anna's save leaves the record, and is no lost one
            self.erik.put(ASSETS, "E%d" % count, {"name": "Erik's"})
            self.assertTrue(self.erik.save())
            self.anna.refresh()
        self.erik.drop(ASSETS, "E0")
        self.assertTrue(self.erik.save())
        self.anna.refresh()
        self.assertEqual((None, False), (self.anna.get(ASSETS, "E0"), self.anna.dirty))
        self.now += datetime.timedelta(hours=1)
        self.anna.put(ASSETS, "A4", {"name": "Anna's mistake"})
        self.assertTrue(self.anna.save())    # its backup is the file before the mistake
        self.now += datetime.timedelta(hours=1)
        held = guard.Guard(self.dir, now=lambda: self.now)
        held.restore(MATERIALS, held.plain_backups(MATERIALS)[0][0], ERIK)
        third = self.open(ERIK).document(MATERIALS)    # saved after the restore, before Anna reads
        third.put(ASSETS, "E99", {"name": "Erik's"})
        self.assertTrue(third.save())
        self.anna.refresh()
        self.assertEqual((None, False), (self.anna.get(ASSETS, "A4"), self.anna.dirty),
                         "a restored backup was undone")

    def test_ls88_a_failed_save_of_an_asset_takes_back_its_own_change_only(self):
        prefs = types.SimpleNamespace(dir=test_support.with_fixture_user(self.dir),
                                      library_user=test_support.FIXTURE_USER)
        self.addCleanup(library_db.release, prefs)
        held, seen = library_db.document(prefs, MATERIALS), []
        held.put("comments", "A2", {"text": "grain"})
        self.assertTrue(library_db.save(prefs, MATERIALS))
        with library_db.library_for(prefs).holding():
            held.edit(ASSETS, "A1", name="Brick, unsaved")
        other = self.open(ERIK).document(MATERIALS)

        def deleted():
            other.drop("comments", "A2")
            return other.drop(ASSETS, "A2")
        library_db.guard_of(prefs).disk = faults.FaultDisk(full_from=1)
        with mock.patch.object(library_db.debug, "alert") as alert, \
                mock.patch.dict(library_db._listeners, {"test": lambda _key, _name: seen.append(
                    held.get(ASSETS, "A1")["renderer"])}):
            for key, change in (("A1", lambda: other.edit(ASSETS, "A1", tags=["erik"], renderer="Arnold")),
                                ("A2", deleted)):
                self.assertTrue(change() and other.save())
                saved = usd_files.save_asset(prefs, MATERIALS, key, usd_files.entry("no"),
                                             row=dict(held.get(ASSETS, key), renderer="Octane"))
                self.assertEqual((False, documents.DENIED), (saved.ok, saved.reason))
            library_db.guard_of(prefs).disk = faults.FaultDisk()
            self.assertTrue(library_db.save(prefs, MATERIALS))
            library_db.flush(prefs)
        disk = self.on_disk()
        self.assertEqual(("Brick, unsaved", ["erik"], "Arnold"),
                         tuple(disk[ASSETS]["A1"][field] for field in ("name", "tags", "renderer")))
        self.assertEqual(["A1"], list(disk[ASSETS]))
        self.assertEqual(({}, {}), (disk["comments"], disk[usd_files.NO_USD]))
        self.assertEqual({"Arnold"}, set(seen), "the models were given the change that failed")
        alert.assert_not_called()

    def test_ls95_an_amaze_without_the_record_of_saves_keeps_it_when_it_saves(self):
        with mock.patch.object(guard, "SAVES", "unknown:here"):    # keeps the record as any unknown key
            older = self.open(ERIK).document(MATERIALS)
        self.anna.put(ASSETS, "A3", {"name": "Anna's"})
        self.assertTrue(self.anna.save())

        def record():
            return self.on_disk()["saves"]
        written = record()
        with mock.patch.object(guard, "SAVES", "unknown:here"):
            older.put(ASSETS, "E1", {"name": "Erik's"})
            self.assertTrue(older.save())
            self.assertEqual("Anna's", older.get(ASSETS, "A3")["name"], "premise: not merged")
            older.drop(ASSETS, "A3")
            self.assertTrue(older.save())
        self.assertEqual(written, record(), "an older Amaze wrote back an older record")
        self.anna.refresh()
        self.assertEqual((None, False), (self.anna.get(ASSETS, "A3"), self.anna.dirty))

    def test_ls97_the_record_names_a_computer_by_a_random_id_kept_in_its_settings(self):
        self.anna.edit(ASSETS, "A1", name="Brick 2")
        self.assertTrue(self.anna.save())
        kept = os.path.join(hostos.config_root(), hostos.COMPUTER_ID)
        with open(kept, encoding="ascii") as handle:
            ident = handle.read()
        self.assertRegex(ident, "^[0-9a-f]{12}$")
        self.assertEqual([ident], list(self.on_disk()[guard.SAVES]))
        self.assertNotIn(hostos.machine_name(), json.dumps(self.on_disk()))
        self.addCleanup(test_support.put, os.path.dirname(kept), hostos.COMPUTER_ID, ident.encode())
        test_support.put(os.path.dirname(kept), hostos.COMPUTER_ID, b"0123456789ab")
        self.assertEqual("0123456789ab", hostos.computer_id(), "the id is the one kept, not derived")
        os.remove(kept)
        made = hostos.computer_id()    # none kept: one is made and kept
        self.assertRegex(made, "^[0-9a-f]{12}$")
        self.assertEqual((made, True), (hostos.computer_id(), os.path.isfile(kept)))

    def test_ls96_the_record_of_saves_stays_small(self):
        for number in range(guard.COMPUTERS_KEPT + 5):
            self.now += datetime.timedelta(minutes=1)
            with mock.patch.object(hostos, "computer_id", lambda: "computer-%d" % number):
                self.anna.edit(ASSETS, "A1", name="Brick %d" % number)
                self.assertTrue(self.anna.save())
        for number in range(guard.SAVES_KEPT + 5):
            self.now += datetime.timedelta(minutes=1)
            self.anna.edit(ASSETS, "A2", name="Oak %d" % number)
            self.assertTrue(self.anna.save())
        record = self.on_disk()[guard.SAVES]
        self.assertEqual((guard.COMPUTERS_KEPT, guard.SAVES_KEPT),
                         (len(record), len(record[hostos.computer_id()]["saves"])))
        self.assertNotIn("computer-0", record, "the computer that saved longest ago goes first")
        self.assertRaises(KeyError, self.anna.table, guard.SAVES)    # no section of entries

    def test_ls04_one_field_changed_by_two_users_keeps_one_and_names_the_other(self):
        self.anna.edit(ASSETS, "A1", name="Anna's name")
        self.erik.edit(ASSETS, "A1", name="Erik's name")
        self.assertEqual("Erik's name", self.both_save()[ASSETS]["A1"]["name"])
        self.assertEqual([documents.Collision(MATERIALS, ASSETS, "A1", "name", ANNA, "Anna's name")],
                         self.erik.take_collisions())
        self.anna.put("comments", "A1", {"items": [{"t": "text", "text": "one", "id": "t1"}]})
        self.assertTrue(self.anna.save())
        self.erik.refresh()
        for held, text in ((self.anna, "Anna's text"), (self.erik, "Erik's text")):
            held.put("comments", "A1", {"items": [{"t": "text", "text": text, "id": "t1"}]})
        self.assertEqual("Erik's text", self.both_save()["comments"]["A1"]["items"][0]["text"])
        self.assertEqual(
            [documents.Collision(MATERIALS, "comments", "A1", "items", ANNA, "Anna's text")],
            self.erik.take_collisions(), "one field of one comment item lost a text without a word")
        roster = self.open(ANNA).document(library_files.MASTER)
        for user, name in ((ANNA, "Anna B."), (ERIK, "Erik S.")):
            roster.put("users", user, {"name": name})
        self.assertTrue(roster.save())
        prefs = types.SimpleNamespace(dir=self.dir, library_user=ERIK)    # Erik in the panel
        self.addCleanup(library_db.release, prefs)
        with mock.patch.object(library_db.debug, "alert") as alert:
            with library_db.library_for(prefs).holding():    # saved below, not at once
                library_db.document(prefs, MATERIALS).edit(ASSETS, "A2", name="Erik's oak")
            self.anna.edit(ASSETS, "A2", name="Anna's oak")
            self.assertTrue(self.anna.save())
            self.assertTrue(library_db.save(prefs, MATERIALS))
        self.assertEqual("Erik's oak", self.on_disk()[ASSETS]["A2"]["name"])
        self.assertEqual([messages.EDIT_CONFLICT_KEPT_YOURS_BY % ("Anna B.", "Erik's oak")],
                         [told.args[0] for told in alert.call_args_list])

    def test_ls30_with_no_user_selected_the_library_takes_no_change(self):
        nobody = self.open("").document(MATERIALS)
        self.assertFalse(nobody.put(ASSETS, "A9", {"name": "Ghost"}))
        self.assertFalse(nobody.put_mine(STARS, "A1", True))
        self.assertEqual(documents.UNCHANGED, nobody.save().reason)
        self.assertNotIn("A9", self.on_disk()[ASSETS])
        held, outside = guard.Guard(self.dir), tempfile.mkdtemp(prefix="amaze_storage_nobody_")
        self.addCleanup(shutil.rmtree, outside, True)
        for name, data in ((guard.MASTER, {"users": {}, "policy": {"library": {"version": 6}}}), (MATERIALS, {ASSETS: {}})):
            put(self.dir, "%s/%s.2026-11-01_090000.bak" % (guard.BACKUP_DIR, name), data)
        before, own = state(self.dir), os.path.join(self.dir, "materials", "Brick__A1")
        change = held.change("")
        change.put_file("materials/Brick__A1/A1.mat", b"nodes")
        with self.assertRaises(guard.Refused):
            change.commit()
        with self.assertRaises(OSError):
            held.put_whole(os.path.join(own, "A1.png"), data=b"picture")
        prefs = types.SimpleNamespace(dir=self.dir, library_user="")
        self.assertEqual(0, versions.create_version(
            prefs, "A1", source_paths={".mat": put(outside, "A1.mat", b"nodes")}))
        with self.assertRaises(guard.Refused):
            held.restore(MATERIALS, "%s.2026-11-01_090000.bak" % MATERIALS)
        self.assertEqual(before, state(self.dir), "a write with no user changed the library")
        held.restore(guard.MASTER, "%s.2026-11-01_090000.bak" % guard.MASTER)    # its users list
        self.assertTrue(prefs_mod.create_library(outside), "a new library is set up with no user")

    def test_ls31_favorites_are_each_users_own_and_follow_their_file_moved_or_deleted(self):
        self.erik.put_mine(STARS, "A2", True)
        self.erik.put_mine(STARS, "old", True)
        self.assertTrue(self.erik.save())
        self.anna.put_mine(STARS, "A1", True)
        self.anna.put_mine(STARS, "A2", None)
        self.anna.put_mine(STARS, "old", True)
        self.assertTrue(self.anna.save())
        self.assertEqual({"A2": True, "old": True}, self.on_disk()[STARS][ERIK])
        self.assertEqual(2, self.anna.rekey_everyones(STARS, "old", "new"))
        self.assertEqual({ERIK: True}, self.anna.take_everyones(STARS, "A2"))
        self.assertTrue(self.anna.save())
        stars = self.on_disk()[STARS]
        self.assertEqual(({"A1": True, "new": True}, {"new": True}), (stars[ANNA], stars[ERIK]))

    def test_ls24_a_name_that_cannot_be_written_is_not_stored_and_later_saves_work(self):
        unnamed = "loc:photos/caf\udce9.png"    # a Linux file name that is not UTF-8, as scandir gives it
        self.assertFalse(self.erik.put_mine(STARS, unnamed, True))
        self.assertFalse(self.erik.put(ASSETS, "A7", {"name": unnamed}))
        self.assertEqual(0, self.erik.put_everyones(STARS, unnamed, {ERIK: True}))
        self.assertFalse(self.erik.put_mine(STARS, unnamed, None), "nothing was stored to remove")
        self.assertTrue(self.erik.put_mine(STARS, "A1", True))
        self.assertTrue(self.erik.save(), "one name that cannot be written stopped a later save")
        self.assertEqual({"A1": True}, self.on_disk()[STARS][ERIK])
        self.assertNotIn("A7", self.on_disk()[ASSETS])

    def test_ls32_every_shared_entry_records_who_changed_it_last_and_when(self):
        entry = self.on_disk()[ASSETS]["A1"]
        self.assertEqual((ANNA, "2026-11-16_100000"), (entry[documents.BY], entry[documents.AT]))
        self.now += datetime.timedelta(hours=1)
        self.erik.edit(ASSETS, "A1", name="Red Brick")
        self.assertTrue(self.erik.save())
        entry = self.on_disk()[ASSETS]["A1"]
        self.assertEqual((ERIK, "2026-11-16_110000"), (entry[documents.BY], entry[documents.AT]))

    def test_ls33_what_another_session_saved_appears_without_a_restart(self):
        self.anna.edit(ASSETS, "A1", name="Changed")
        self.assertTrue(self.anna.save())
        self.assertTrue(self.erik.refresh())
        self.assertEqual("Changed", self.erik.get(ASSETS, "A1")["name"])
        self.assertFalse(self.erik.refresh(), "nothing changed on disk since")

        from amaze.core import library, material_files    # a material another session updated
        test_support.reset_database_singletons()
        self.addCleanup(test_support.reset_database_singletons)
        prefs = test_support.fixture_prefs(self)
        model = library.MaterialLibrary(prefs)
        row = next(n for n, asset in enumerate(model.assets) if str(asset.renderer or "").strip())
        mat_id = str(model.assets[row].mat_id)
        roles = (model.VersionsRole, model.ActiveVersionRole, model.RendererLabelRole)

        def files_say(count, name, shader):
            return (mock.patch.object(versions, "version_count", lambda *a: count),
                    mock.patch.object(versions, "active_version_name", lambda *a: name),
                    mock.patch.object(material_files, "shader_type_table", lambda *a: {"x": 1}),
                    mock.patch.object(material_files, "get_shader_type_label", lambda *a: shader))
        for one in files_say(1, "Version 1", "Standard"):
            self.enterContext(one)
        before = [model.row_data(row, role) for role in roles]
        for one in files_say(3, "Version 3", "PBR"):
            self.enterContext(one)
        library_db.document(prefs, MATERIALS).edit(ASSETS, mat_id, date="2026-12-03 03:02")
        self.assertTrue(model.apply_refresh())
        row = model.find_asset_row_by_id(mat_id)
        self.assertEqual([3, "Version 3", before[2].replace("Standard", "PBR")],
                         [model.row_data(row, role) for role in roles],
                         "a material another session updated kept its old versions and Type")
        held, repainted = library_db.document(prefs, MATERIALS), set()
        model.dataChanged.connect(lambda first, last, roles=(): repainted.add(first.row()))
        for key, row in list(held.table(ASSETS).items()):    # no tags, spelled as older rows spell it
            if not material.tag_list(row.get("tags")):
                held.edit(ASSETS, key, tags=[""])
        held.edit(ASSETS, mat_id, name="Renamed by the other session")
        self.assertTrue(model.apply_refresh())
        self.assertEqual({model.find_asset_row_by_id(mat_id)}, repainted,
                         "rows the other session did not change were repainted")


class _Settings(unittest.TestCase):
    """A library reached the way the pane reaches it: through its preferences."""

    def setUp(self):
        test_support.reset_database_singletons()
        self.addCleanup(test_support.reset_database_singletons)
        self.dir = tempfile.mkdtemp(prefix="amaze_storage_lib_") + os.sep
        self.addCleanup(shutil.rmtree, self.dir, True)
        self.prefs = types.SimpleNamespace(dir=self.dir, library_user=test_support.FIXTURE_USER)
        prefs_mod.create_library(self.dir)
        test_support.with_fixture_user(self.dir)    # a library takes changes from its own users


class ThroughThePreferencesTest(_Settings):
    """Requirements met through `library_db` and `library_settings`."""

    def test_ls14_a_rows_changes_reach_its_record_in_the_same_save(self):
        record = os.path.join(material.claim_asset_dir(self.prefs, MATERIALS, "A1", "Brick"), "A1.json")
        put(os.path.dirname(record), "A1.json", asset_record.encode(
            {"format": asset_record.FORMAT, asset_record.METADATA: {"name": "old"}}))
        held = library_db.document(self.prefs, MATERIALS)
        held.put(ASSETS, "A1", {"name": "Brick", "renderer": "Karma"})
        library_db.flush(self.prefs)
        self.assertEqual({"name": "Brick", "renderer": "Karma"},
                         asset_record.read(record)[asset_record.METADATA])
        self.assertEqual("Brick", library_db.guard_of(self.prefs).read(
            MATERIALS).document[ASSETS]["A1"]["name"])
        with test_support.refused_at_open(record), mock.patch.object(library_db.debug, "alert"):
            held.put(ASSETS, "A1", {"name": "Wall", "renderer": "Karma"})    # saved at once
        library_db.flush(self.prefs)    # the record opens again: this save writes it
        moved = os.path.join(os.path.dirname(os.path.dirname(record)),
                             material.folder_name("Wall", "A1"), "A1.json")
        self.assertEqual("Wall", asset_record.read(moved)[asset_record.METADATA].get("name"),
                         "a row renamed while its record could not be opened never reached it")

    def test_ls13_data_a_newer_amaze_wrote_is_kept_by_a_save(self):
        from amaze.core import notes
        newer = {"t": "sketch", "id": "s1", "author": ERIK, "strokes": [[0, 1]]}
        put(self.dir, MATERIALS, {"later": {"new": 1}, notes.SECTION: {"A1": {"items": [
            {"t": "text", "text": "one", "id": "t1", "author": ERIK}, newer,
            {"t": "todo", "label": "two", "id": "t2", "author": ERIK, "due": "12-01"}]}},
            ASSETS: {"A1": {"name": "Brick", "later_field": [1, 2]}, "A2": {"name": "Oak"}}})
        library_db.document(self.prefs, MATERIALS).edit(ASSETS, "A2", name="Touched")
        self.assertTrue(notes.set_note(self.prefs, notes.note_key("material", "A1"), [
            {"t": "text", "text": "one", "id": "t1"},
            {"t": "todo", "label": "two", "done": True, "id": "t2"}]))
        library_db.flush(self.prefs)
        after = library_db.guard_of(self.prefs).read(MATERIALS).document
        items = {item["id"]: item for item in after[notes.SECTION]["A1"]["items"]}
        self.assertEqual(({"new": 1}, [1, 2], "Touched"), (
            after["later"], after[ASSETS]["A1"]["later_field"], after[ASSETS]["A2"]["name"]))
        self.assertEqual((["t1", "s1", "t2"], newer, "12-01"),
                         (list(items), items.get("s1"), items["t2"].get("due")))
        other = guard.Guard(self.dir)    # a newer Amaze in another session changes its own data
        change = other.change(test_support.FIXTURE_USER)
        change.put(other.read(MATERIALS).ticket, dict(after, later={"new": 2}))
        change.commit()
        library_db.document(self.prefs, MATERIALS).edit(ASSETS, "A2", name="Again")
        library_db.flush(self.prefs)
        after = library_db.guard_of(self.prefs).read(MATERIALS).document
        self.assertEqual(({"new": 2}, "Again"), (after["later"], after[ASSETS]["A2"]["name"]),
                         "a save wrote this session's older copy over the newer Amaze's data")

    def test_ls20_saving_over_an_asset_is_refused_when_the_policy_cannot_be_read(self):
        self.assertTrue(library_settings.allow_overwrite(self.prefs))
        self.assertTrue(library_settings.set_allow_overwrite(self.prefs, False))
        self.assertFalse(library_settings.allow_overwrite(self.prefs))
        self.assertTrue(library_settings.policy_readable(self.prefs),
                        "with Versions off, saving over is refused although the policy reads")
        test_support.reset_database_singletons()
        with open(os.path.join(self.dir, library_files.MASTER), "w", encoding="utf-8") as handle:
            handle.write("{ ruined")
        self.assertFalse(library_settings.policy_readable(self.prefs))
        self.assertFalse(library_settings.allow_overwrite(self.prefs))
        self.assertFalse(library_settings.set_allow_overwrite(self.prefs, True))
        import hou
        from amaze.actions import materials as material_actions
        from amaze.core import library
        from amaze.pane import saving
        test_support.pin_env(self, "OCIO", "/dev/null")    # the save checks it; nothing renders
        prefs = test_support.fixture_prefs(self)
        prefs.render_on_import = 0
        model = library.MaterialLibrary(preferences=prefs)
        row = next(row for row, asset in enumerate(model.assets) if asset.name == "gold")
        ok, reason, created = material_actions.import_asset_to_scene(
            model, model.index(row, 0), target="mat")
        self.assertTrue(ok, reason)
        for node in created:
            self.addCleanup(test_support.drop_node, node)
        node = next(node for node in created if node.userData("assetlib_id"))
        put(prefs.dir, library_files.MASTER, "{ ruined")    # while the library is open
        asked = []
        ui = types.SimpleNamespace(displayMessage=lambda text, **how: asked.append(
            (text, how["buttons"])) or how["close_choice"])
        with mock.patch.object(library_db.debug, "alert"), \
                mock.patch.object(hou, "ui", ui, create=True):
            library_db.refresh(prefs)
            before = state(prefs.dir)
            saving.Saving(types.SimpleNamespace(material_model=model)).save_asset([node], node, [node])
            with self.assertRaises(material_actions.UpdateRefused) as refused:
                material_actions.update_asset_content(model, row, node)
        self.assertEqual(messages.UPDATE_REFUSED_LIBRARY_UNREADABLE, str(refused.exception))
        self.assertEqual([(messages.MATERIAL_ALREADY_IN_LIBRARY % "gold"
                           + messages.LIBRARY_UNREADABLE_SAVES_NEW, messages.BUTTONS_SAVE_NEW)], asked)
        self.assertEqual(before, state(prefs.dir), "a save over wrote without the policy")

    def test_ls34_the_library_records_this_amazes_format_and_shows_it_as_3_x(self):
        self.assertEqual((library_policy.LIBRARY_VERSION, branding.LIBRARY_FORMAT,
                          asset_record.FORMAT), library_settings.THIS_AMAZE,
                         "library_policy.py names a number the code does not write")
        self.assertTrue(prefs_mod.create_library(self.dir))
        self.assertEqual(library_settings.THIS_AMAZE, library_settings.library_formats(self.dir))
        self.assertEqual("3.13", library_settings.version_label(
            library_settings.library_formats(self.dir)), "no USD file recorded: thirteen steps up")
        test_support.set_library_version(test_support.with_fixture_user(self.dir), 10)    # one behind
        test_support.reset_database_singletons()
        before = {path: data for path, data in state(self.dir).items() if path != guard.MASTER}
        self.assertEqual("", library_settings.bring_to_format(self.prefs))
        self.assertEqual((library_settings.THIS_AMAZE, before), (
            library_settings.library_formats(self.dir),
            {path: data for path, data in state(self.dir).items() if path != guard.MASTER}))
        version, database, record = library_policy.FORMAT_3_0
        for found, shown in (((version, database + 1, record), "3.1"),
                             ((version + 1, database + 1, record + 2), "3.4")):
            self.assertEqual(shown, library_settings.version_label(found), found)

    def test_ls54_an_open_library_takes_no_change_once_a_newer_amaze_updated_it(self):
        from amaze.core import library, notes
        prefs, gold, turn = test_support.fixture_prefs(self), "139888336889814930", itertools.count(1)
        model = library.MaterialLibrary(prefs)
        self.assertEqual([1, 2], [versions.create_version(prefs, gold) for _ in range(2)])
        shot = put(tempfile.mkdtemp(prefix="amaze_storage_shot_"), "shot.png", b"pasted")
        self.addCleanup(shutil.rmtree, os.path.dirname(shot), True)
        picture = os.path.join(material.asset_dir(prefs, MATERIALS, gold), gold + ".png")

        def drawn(scratch):
            with open(scratch, "wb") as handle:
                handle.write(b"picture %d" % next(turn))
        acts = {"tag edit": lambda: model.set_tile_tags(model.find_asset_row_by_id(gold), "tag%d" % next(turn)),
                "new version": lambda: versions.create_version(prefs, gold),
                "deleted version": lambda: versions.delete_version(
                    prefs, gold, versions.list_versions(prefs, gold)[0]["n"]),
                "tile picture": lambda: guard.put_rendered(picture, drawn, prefs.library_user),
                "pasted picture": lambda: notes.copy_image_into_library(
                    prefs, shot, notes.note_key("material", gold))}
        this, told = dict(stored.STORES), []
        with mock.patch.object(library_db.debug, "alert", lambda text, **_how: told.append(text)):
            for number in this:
                for what, act in acts.items():
                    with self.subTest(what, raised=number):
                        test_support.set_library_version(prefs.dir, **this)    # it takes changes again
                        library_db.refresh(prefs)
                        before = state(prefs.dir)
                        self.assertTrue(act())
                        library_db.flush(prefs)
                        self.assertNotEqual(before, state(prefs.dir), "premise: it writes")
                        test_support.set_library_version(prefs.dir, **dict(this, **{number: this[number] + 1}))
                        before = state(prefs.dir)
                        act()
                        library_db.flush(prefs)
                        self.assertEqual(before, state(prefs.dir), "written into a newer Amaze's library")
        self.assertEqual([messages.LIBRARY_FORMAT_AHEAD_READ_ONLY], told, "not said once")
        held = guard.Guard(prefs.dir)
        self.assertEqual([messages.LIBRARY_SAVED_BY_NEWER] * 2, [
            library_db.commit(prefs, lambda change, _held: change.put_file("materials/x.png", b"x"), "test"),
            held.read(MATERIALS).why], "the library's refusal, told as one file's")
        test_support.set_library_version(prefs.dir, **this)
        put(prefs.dir, MATERIALS, dict(held.read(MATERIALS).document, format=branding.LIBRARY_FORMAT + 1))
        self.assertEqual((guard.NEWER, messages.SAVED_BY_NEWER), (held.read(MATERIALS).verdict,
                                                                  held.read(MATERIALS).why))

    def test_ls59_the_reason_of_a_failure_carries_no_full_stop_of_its_own(self):
        path, folder = os.path.join(self.dir, MATERIALS), hostos.why_not_there(self.dir)
        causes = {cause: hostos.why_failed(OSError(number, "Odd", path), path) for number, cause in (
            (errno.ENOENT, hostos.FAILED_UNREACHABLE), (errno.EROFS, hostos.FAILED_READ_ONLY),
            (errno.ENOSPC, hostos.FAILED_FULL), (errno.EBUSY, hostos.FAILED_IN_USE),
            (errno.EIO, hostos.FAILED_UNKNOWN))}
        self.assertEqual({cause: cause for cause in causes}, {cause: found[0] for cause, found in causes.items()})
        with mock.patch.object(hostos, "_windows_file_cause", lambda _path: hostos.FAILED_READ_ONLY):
            read_only_file = hostos.why_failed(PermissionError(errno.EACCES, "denied"), path)[1]
        reasons = [found[1] for found in causes.values()] + [
            read_only_file, folder, hostos.why_not_read(PermissionError(errno.EACCES, "denied"), path),
            messages.SAVE_KEPT_MOVING % "Materials", messages.LIBRARY_BUSY_HERE,
            messages.SAVED_BY_OLDER, messages.SAVED_BY_NEWER, messages.LIBRARY_SAVED_BY_NEWER,
            messages.LIBRARY_INDEX_READ_NOT_PERMITTED % path, messages.LIBRARY_LIST_NOT_LOADED % "x",
            messages.LIBRARY_BEFORE_2_0,messages.DATABASE_NOT_READ % "Nodes",
            messages.LIBRARY_NOT_UPDATED % "the disk is full"]
        for reason in reasons:
            with self.subTest(reason=reason):
                self.assertNotRegex(reason, r"[.\s]$")
        with mock.patch.object(library_db.debug, "alert") as alert:
            library_db.report_save(documents.Saved(False, documents.DENIED, causes[hostos.FAILED_FULL][1]), MATERIALS)
        self.assertEqual("Amaze could not save the library: the disk is full.\nChanges you still see in Amaze "
                         "are kept in memory, and Amaze writes them with the next save that works. "
                         "They are lost if Houdini closes first.",
                         alert.call_args[0][0])
        self.assertEqual("The library could not be opened because it could not be updated for this Amaze: the "
                         "disk is full.\n\nOnce that is solved, open the library again.\n\nAmaze keeps the "
                         "library you have open.", messages.LIBRARY_NOT_OPENED_SWITCHING % reasons[-1])

    def test_ls57_a_change_a_newer_amaze_refuses_leaves_every_view_as_the_files_are(self):
        app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])    # its events list a folder
        self.addCleanup(app.processEvents)
        pane, gold = test_support.fixture_pane(self), "139888336889814930"
        prefs, model, sidebar = pane.prefs, pane.material_model, pane.category_model
        this, told, repainted = dict(stored.STORES), [], []
        pane.choose_tab("file")
        files = pane.file_files_model
        pane.sections["file"].select_sidebar_key(prefs.file_folders[0])
        test_support.listed(files)
        files.toggle_favs([0])
        for grid in (model, files):
            grid.dataChanged.connect(lambda _first, _last, roles=(), grid=grid: repainted.extend(
                grid for role in roles if role == grid.PictureRole))
        held, key = library_db.document(prefs, MATERIALS), sidebar.top_keys()[0]
        picture = os.path.join(material.asset_dir(prefs, MATERIALS, gold), gold + ".png")
        library_db.set_scheduler(lambda: None)    # the save timer of a panel, not yet fired

        def row() -> int:
            return model.find_asset_row_by_id(gold)

        def shown() -> tuple:
            return ([str(asset.mat_id) for asset in model.assets].count(gold), model.tile_tags(row()),
                    sidebar.data(sidebar.index_of(key)), model.tile_icon(row()), files.tile_icon(0),
                    files.data(files.index(0, 0), files.FavoriteRole), len(prefs.file_folders))

        def edit() -> None:
            self.assertTrue(model.set_tile_tags(row(), "refused"))
            sidebar.set_name(key, "Refused")
            self.assertEqual((0, 0), (model.set_tile_icons([row()], {"face": "generic"}),
                                      files.set_tile_icons([0], {"face": "generic"})))

        def refused_file() -> None:
            guard.put_rendered(picture, lambda scratch: put(os.path.dirname(scratch), os.path.basename(
                scratch), b"picture"), prefs.library_user)
        stored_state = shown()
        with mock.patch.object(library_db.debug, "alert", lambda text, **_how: told.append(text)), \
                mock.patch.object(library_db.debug, "refuse"):
            for what, act in {"the save": lambda: None, "a file write first": refused_file,
                              "a delete": lambda: self.assertEqual(0, model.remove_rows([row()]))}.items():
                with self.subTest(what):
                    test_support.set_library_version(prefs.dir, **this)
                    library_db.refresh(prefs)
                    edit()
                    self.assertNotEqual(stored_state, shown(), "premise: the edit shows")
                    test_support.set_library_version(prefs.dir, **dict(this, version=this["version"] + 1))
                    before = state(prefs.dir)
                    repainted.clear()
                    act()
                    self.assertFalse(any(library_db.flush(prefs).values()), "a dropped change told as saved")
                    self.assertEqual((stored_state, False), (shown(), held.dirty))
                    self.assertEqual((what != "a delete", True), (model in repainted, files in repainted),
                                     "a refused icon stayed painted")    # a deleted row comes back whole
                    self.assertFalse(model.set_tile_tags(row(), "later"))
                    self.assertEqual((stored_state, before), (shown(), state(prefs.dir)))
            self.assertEqual([messages.LIBRARY_FORMAT_AHEAD_READ_ONLY], told, "not said once")
            test_support.set_library_version(prefs.dir, **this)
            library_db.refresh(prefs)
            edit()
            with test_support.full_disk_for(os.path.join(prefs.dir, MATERIALS)):
                library_db.flush(prefs)
            self.assertEqual(("refused", True), (model.tile_tags(row()), held.dirty))
        library_db.flush(prefs)
        self.assertEqual(["refused"], guard.Guard(prefs.dir).read(MATERIALS).document[ASSETS][gold]["tags"])

    def test_ls58_a_reread_tells_exactly_the_rows_whose_icon_heart_or_comment_differs(self):
        from amaze.core import model_registry, notes
        app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])    # its events list a folder
        self.addCleanup(app.processEvents)
        pane, gold = test_support.fixture_pane(self), "139888336889814930"
        prefs, model, files, told = pane.prefs, pane.material_model, pane.file_files_model, []
        pane.choose_tab("file")
        pane.sections["file"].select_sidebar_key(prefs.file_folders[0])
        test_support.listed(files)
        for grid in (model, files):
            grid.dataChanged.connect(lambda first, last, _roles=(), grid=grid: told.append(
                (grid, first.row(), last.row())))
        page = {"items": [{"t": "text", "text": "theirs", "id": "t1", "author": ERIK}]}

        def theirs(name: str, change) -> None:
            held = documents.Library(prefs.dir, prefs.library_user).document(name)
            self.assertTrue(change(held) and held.save())

        def merged(name: str, turn=itertools.count()) -> None:
            library_db.document(prefs, name).put_mine(STARS, "elsewhere%d" % next(turn), True)
            library_db.save(prefs, name)

        def reread(_name: str) -> None:
            model_registry.refresh_all(prefs)

        def told_by(name: str, change, how) -> list:
            theirs(name, change)
            told.clear()
            how(name)
            return list(told)
        outside = test_support.scratch_dir("amaze_outside_")    # its files are keyed by path
        self.addCleanup(shutil.rmtree, outside, True)
        for name in ("a.png", "b.png"):
            put(outside, name, b"png")
        rows = {MATERIALS: (model, model.find_asset_row_by_id(gold)), library_files.FILES: (files, 1)}
        for place in ("a location", "a folder outside every location"):
            for name, (grid, row) in rows.items():
                key = grid.tile_key(row)
                star = key if name == MATERIALS else hostos.storage_path_key(key) if key[:1] == "/" else key
                for what, change in {"icon": lambda held: held.put(tile_icons.SECTION, key, {"face": "generic"}),
                                     "heart": lambda held: held.put_mine(STARS, star, True),
                                     "comment": lambda held: held.put(notes.SECTION, key, page)}.items():
                    with self.subTest(what, place=place, database=name):
                        self.assertEqual([(grid, row, row)], told_by(name, change, merged))
                for undo in (lambda held: held.drop(tile_icons.SECTION, key),
                             lambda held: held.put_mine(STARS, star, None),
                             lambda held: held.drop(notes.SECTION, key)):
                    with self.subTest("undone", place=place, database=name):
                        self.assertEqual([(grid, row, row)], told_by(name, undo, reread))
                with self.subTest("nothing shown differs", place=place, database=name):
                    self.assertEqual([], told_by(name, lambda held: held.put(
                        tile_icons.SECTION, "gone", {"face": "generic"}), reread))
                    self.assertTrue(library_db.document(prefs, name).drop(tile_icons.SECTION, "gone"))
                    library_db.save(prefs, name)
                    told.clear()
                    reread(name)
                    self.assertEqual([], told)
            files.set_folder(outside + "/")
            test_support.listed(files)

    def test_ls55_a_damaged_missing_or_older_master_stops_no_change_and_the_update_writes(self):
        master, user = os.path.join(self.dir, guard.MASTER), test_support.FIXTURE_USER
        held, whole = guard.Guard(self.dir), bytes_at(master)
        put(self.dir, MATERIALS, {ASSETS: {"A1": {"name": "Brick"}}})    # so a missing master is no folder gone

        def pictured(name: str) -> bool:
            held.put_whole(held.path("materials", name), data=b"picture", user=user)
            return os.path.isfile(held.path("materials", name))
        put(self.dir, guard.MASTER, b"{ ruined")
        self.assertTrue(pictured("damaged.png"))
        check_library.start_empty(self.dir, guard.MASTER, user)
        self.assertEqual(guard.FINE, held.read(guard.MASTER).verdict)
        os.remove(master)
        self.assertTrue(pictured("missing.png"))
        put(self.dir, guard.MASTER, whole)
        with test_support.refused_at_open(master):    # another program has it
            self.assertTrue(pictured("held.png"))
        test_support.set_library_version(self.dir, 10)
        self.assertTrue(pictured("older.png"))
        self.assertEqual("", library_settings.bring_to_format(self.prefs))
        self.assertEqual(library_settings.THIS_AMAZE, library_settings.library_formats(self.dir))

    def test_ls56_a_change_reads_the_master_once(self):
        class Counted(guard.Disk):
            """The real disk, with each read of `DataBase.json` counted."""

            reads = 0

            def read(self, path):
                self.reads += os.path.basename(path) == guard.MASTER
                return super().read(path)
        disk = Counted()
        held, reads = guard.Guard(self.dir, disk), []
        reading = held.read(guard.MASTER)
        picture, shared = (held.change(test_support.FIXTURE_USER) for _ in range(2))
        picture.put_file("materials/x.png", b"picture")
        shared.put(reading.ticket, dict(reading.document, settings={"rendersize": {"value": 256}}))
        for change in (picture, shared):
            disk.reads = 0
            change.commit()
            reads.append(disk.reads)
        self.assertEqual([1, 1], reads)

    def test_ls36_each_asset_has_its_own_named_folder_and_a_rename_moves_it(self):
        for ident, still in (("A1", False), ("A2", True)):    # NTFS keeps a folder's time ▸r/ntfs-folder-mtime
            with self.subTest(folder_time_held_still=still), mock.patch.object(
                    material, "_stamp_of",
                    (lambda base: int(os.path.isdir(base))) if still else material._stamp_of):
                self.named_folder_follows_a_rename(ident)

    def named_folder_follows_a_rename(self, ident: str) -> None:
        own = material.claim_asset_dir(self.prefs, MATERIALS, ident, "Brick")
        self.assertEqual(os.path.join(self.dir, "materials", "Brick__" + ident), own)
        self.assertEqual((own, own, os.path.join(own, library_files.VERSIONS)), (
            os.path.dirname(material.payload_path(self.prefs, ident, ".mat", MATERIALS)),
            os.path.dirname(tile_icons.thumbnail_path(self.prefs, ident, MATERIALS)),
            versions.versions_dir(self.prefs, ident)))
        put(own, ident + ".mat", b"nodes of " + ident.encode())
        put(own, ident + ".json", asset_record.encode({"format": asset_record.FORMAT,
                                                       asset_record.METADATA: {"name": "Brick"}}))
        held = library_db.document(self.prefs, MATERIALS)
        held.put(ASSETS, ident, {"name": "Stone"})
        self.assertTrue(library_db.save(self.prefs, MATERIALS))
        moved = os.path.join(self.dir, "materials", "Stone__" + ident)
        self.assertEqual((False, moved), (os.path.exists(own),
                                          material.asset_dir(self.prefs, MATERIALS, ident)))
        self.assertEqual("Stone", asset_record.read(os.path.join(moved, ident + ".json"))[
            asset_record.METADATA]["name"])
        snippets, row, snippet = self.snippet("Loop")
        loop = os.path.join(snippets.preferences.dir, "code", "Loop__" + snippet)
        self.assertEqual((False, os.path.join(loop, snippet + ".png")),
                         (os.path.exists(loop), snippets.capture_path(row)),
                         "a snippet has no folder before its first file, then one named for it")
        picture = self.pasted(snippets, snippet)
        self.assertEqual(os.path.join(loop, library_files.COMMENT_FOLDER), os.path.dirname(picture))
        self.assertTrue(snippets.save_from_editor(snippet, "print(2)", "Spin", "Python", "", ""))
        spin = os.path.join(snippets.preferences.dir, "code", "Spin__" + snippet)
        self.assertEqual((False, True), (os.path.exists(loop), os.path.isfile(
            os.path.join(spin, library_files.COMMENT_FOLDER, os.path.basename(picture)))))

    def snippet(self, name: str) -> tuple:
        """(the Code model on a fixture library, the row and the id of a new snippet `name`)."""
        from amaze.core import code_library
        model = code_library.CodeLibrary(preferences=test_support.fixture_prefs(self))
        model.add_asset("print(1)", name, "Python", "", "")
        row = next(row for row, asset in enumerate(model.assets) if asset.name == name)
        return model, row, str(model.assets[row].mat_id)

    def pasted(self, snippets, snippet: str) -> str:
        """A picture pasted into the snippet's comment: its first file; the picture's path."""
        from amaze.core import notes
        shot = put(tempfile.mkdtemp(prefix="amaze_storage_shot_"), "shot.png", b"pasted")
        self.addCleanup(shutil.rmtree, os.path.dirname(shot), True)
        key = notes.note_key("code", snippet)
        src = notes.copy_image_into_library(snippets.preferences, shot, key)
        return notes.image_path(snippets.preferences.dir, key, src)

    def test_ls39_deleting_an_asset_moves_its_whole_folder_to_the_trash(self):
        snippets, row, snippet = self.snippet("Loop")
        self.pasted(snippets, snippet)
        own = material.asset_dir(snippets.preferences, CODE, snippet)
        held = set(os.listdir(own))
        self.assertEqual(1, snippets.remove_rows([row]))
        self.assertFalse(os.path.exists(own))
        trashed = [os.path.join(root, name) for root, names, _files in os.walk(
            os.path.join(snippets.preferences.dir, guard.TRASH_DIR)) for name in names
            if name == os.path.basename(own)]
        self.assertEqual([held], [set(os.listdir(path)) for path in trashed])

    def test_ls40_a_comment_picture_is_kept_in_its_assets_folder_and_found_after_a_rename(self):
        from amaze.core import notes
        own = material.claim_asset_dir(self.prefs, MATERIALS, "A1", "Brick")
        put(own, "A1.mat", b"nodes of A1")
        held = library_db.document(self.prefs, MATERIALS)
        held.put(ASSETS, "A1", {"name": "Brick"})
        self.assertTrue(library_db.save(self.prefs, MATERIALS))
        shot = put(tempfile.mkdtemp(prefix="amaze_storage_shot_"), "shot.png", b"pasted")
        self.addCleanup(shutil.rmtree, os.path.dirname(shot), True)
        key = notes.note_key("material", "A1")
        src = notes.copy_image_into_library(self.prefs, shot, key)
        self.assertTrue(src.startswith(texstore.OWN_PREFIX + library_files.COMMENT_FOLDER + "/"), src)
        self.assertEqual(os.path.join(own, library_files.COMMENT_FOLDER),
                         os.path.dirname(notes.image_path(self.dir, key, src)))
        held.put(ASSETS, "A1", {"name": "Stone"})
        self.assertTrue(library_db.save(self.prefs, MATERIALS))
        found = notes.image_path(self.dir, key, src)
        self.assertEqual((os.path.join(self.dir, "materials", "Stone__A1"), b"pasted"),
                         (os.path.dirname(os.path.dirname(found)), open(found, "rb").read()))

    def test_ls43_a_file_named_like_an_asset_folder_is_never_taken_as_the_folder(self):
        own = material.claim_asset_dir(self.prefs, MATERIALS, "A1", "Brick")
        put(own, "A1.mat", b"nodes of A1")
        base = os.path.dirname(own)
        for side in ("._Brick__A1", "._Oak__B2", "Pine__C3"):    # macOS's side files, and a stray file
            put(base, side, b"\x00\x05\x16\x07")
        material.forget_folders()
        self.assertEqual({"A1": own}, material.asset_ids_with_folders(self.prefs, MATERIALS),
                         "a file was listed as an asset's folder")
        self.assertEqual((own, os.path.join(own, "A1.mat")),
                         (material.listed_dir(self.dir, MATERIALS, "A1"),
                          material.payload_path(self.prefs, "A1", ".mat", MATERIALS)))
        gone = os.path.join(base, "Oak__B2", "B2.mat")    # its folder was removed, the side file left
        renamed = os.path.join(base, "Stone__A1", "A1.mat")
        self.assertEqual(("", os.path.join(own, "A1.mat")),
                         (library_files.where_now(gone), library_files.where_now(renamed)))

    def test_ls37_a_saved_material_keeps_its_own_copy_of_each_texture(self):
        other = material.claim_asset_dir(self.prefs, MATERIALS, "B1", "Oak")
        shared = put(other, "textures/oak.png", b"oak grain")
        own = material.claim_asset_dir(self.prefs, MATERIALS, "A1", "Oak copy")
        token = texstore.copy_file_into_library(shared, self.prefs, own)
        self.assertEqual(texstore.OWN_PREFIX + "textures/oak.png", token)
        copy = texstore.resolve(token, self.prefs, own)
        self.assertEqual((os.path.join(own, "textures", "oak.png"), b"oak grain"),
                         (copy, open(copy, "rb").read()))
        self.assertEqual(token, texstore.copy_file_into_library(copy, self.prefs, own))
        with self.subTest("every tile of a <UDIM> path is copied, and the path keeps its token"):
            tiles = {"bark%d.exr" % tile: b"tile %d" % tile for tile in (1001, 1002, 1011)}
            for name, content in dict(tiles, **{"bark1000.exr": b"no tile"}).items():
                put(other, "textures/" + name, content)
            token = texstore.copy_file_into_library(
                os.path.join(other, "textures", "bark<UDIM>.exr"), self.prefs, own)
            self.assertEqual(texstore.OWN_PREFIX + "textures/bark<UDIM>.exr", token)
            self.assertEqual(tiles, {name: open(os.path.join(own, "textures", name), "rb").read()
                                     for name in os.listdir(os.path.join(own, "textures"))
                                     if name.startswith("bark")})
        with self.subTest("<UVTILE> and %(UDIM)d tiles are copied as <UDIM> tiles are"):
            for spelling, numbers in (("<UVTILE>", ("u1_v1", "u2_v1")), ("%(UDIM)d", ("1001", "1002"))):
                tiles = {"stone%s.exr" % tile: tile.encode() for tile in numbers}
                for name, content in tiles.items():
                    put(other, "textures/" + name, content)
                token = texstore.copy_file_into_library(
                    os.path.join(other, "textures", "stone%s.exr" % spelling), self.prefs, own)
                self.assertEqual(texstore.OWN_PREFIX + "textures/stone%s.exr" % spelling, token)
                self.assertEqual(tiles, {name: open(os.path.join(own, "textures", name), "rb").read()
                                         for name in tiles
                                         if os.path.isfile(os.path.join(own, "textures", name))})
        with self.subTest("two pictures whose names differ only in capitals stay two files"):
            staged = []    # one save stages every texture before any is written
            tokens = [texstore.copy_file_into_library(put(other, folder + "/" + name, content),
                                                      self.prefs, own, staged)
                      for folder, name, content in (("setA", "Wood.png", b"picture A"),
                                                    ("setB", "wood.png", b"picture B"))]
            asset_record.commit_staged_files(self.prefs, staged)
            self.assertEqual([b"picture A", b"picture B"], [
                open(texstore.resolve(token, self.prefs, own), "rb").read() for token in tokens])

    def test_ls35_shared_settings_hold_plain_values_one_per_name(self):
        self.assertTrue(library_settings.set_values(self.prefs, {"rendersize": 512,
                                                                 "geometry_bg": "grey"}))
        self.assertEqual({"rendersize": 512, "geometry_bg": "grey"},
                         library_settings.all_values(self.prefs))
        library_settings.clear(self.prefs, ["rendersize"])
        self.assertEqual({"geometry_bg": "grey"}, library_settings.all_values(self.prefs))
        with self.assertRaises(TypeError):
            library_settings.set_values(self.prefs, {"bad": [1, 2]})


if __name__ == "__main__":
    unittest.main()
