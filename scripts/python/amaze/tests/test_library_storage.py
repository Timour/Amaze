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
from amaze.conversion.stored import category_ids
from amaze.core import asset_record, check_library, documents, guard, library_db
from amaze.core import library_files, library_policy, library_settings
from amaze.core import material, texstore, tile_icons
from amaze.core import versions
from amaze.helpers import hostos
from amaze.prefs import prefs as prefs_mod
from amaze.tests import faults, test_support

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
    """A small 2.0 library: its master, a materials database, and asset files of each kind."""
    put(folder, guard.MASTER, {guard.MANIFEST: {MATERIALS: {"created": "x", "by": "u1"}},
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


PASTED = "a" * 32 + ".png"    # a picture pasted into a comment


def lay_out_2_0(folder: str) -> dict:
    """A 2.0 library: flat files, version stores, `matX/` folders and a comment picture, each shared."""
    put(folder, guard.MASTER, {"policy": {"library": {"version": library_policy.LAYOUT_2_0}}})
    shown = {"items": [{"t": "image", "src": "materials/comments/" + PASTED}]}
    put(folder, MATERIALS, {ASSETS: {
        "A1": {"name": "Brick", "textures": ["$AMAZELIB/matX/Brick__a1/textures/brick.png"]},
        "A2": {"name": "Brick Red", "textures": ["$AMAZELIB/matX/Brick__a1/textures/brick.png",
                                                 "$AMAZELIB/matX/Dl__x/textures/d.png"]}},
        "comments": {"A1": shown, "A2": shown}})
    put(folder, NODES, {ASSETS: {"N1": {"name": "Rig"}}})
    put(folder, CODE, {ASSETS: {"C1": {"name": "Loop"}}})
    put(folder, COLORS, {ASSETS: {"K1": {"name": "Sunset"}, "K2": {"name": "Plain"}}})
    files = {"materials/A1.mat": b"nodes of A1", "materials/A1.png": b"picture of A1",
             "materials/A2.mat": b"nodes of A2", "materials/versions/A1/A1_1.mat": b"A1 before",
             "nodes/N1.mat": b"nodes of N1", "matX/Brick__a1/textures/brick.png": b"brick",
             "matX/Dl__x/d.mtlx": b"<materialx/>", "matX/Dl__x/textures/d.png": b"d",
             "matX/Unused__z/textures/u.png": b"unused", "materials/comments/" + PASTED: b"pasted",
             "code/C1.png": b"picture of C1", "code/versions/C1/C1_1.txt": b"print(0)",
             "colors/K1.png": b"picture of K1"}
    for relative, data in files.items():
        put(folder, relative, data)
    return files


def convert(folder: str, disk=None) -> int:
    """The library brought to this Amaze's format by the Conversion Engine, its stamp left as it is."""
    form = library_settings.version_label(library_settings.library_formats(folder))
    change = guard.Guard(folder, disk=disk, now=Clock()).change("u1")
    count = conversion.convert_one(conversion.LIBRARY, conversion.Item(change, form, folder), stored.CURRENT, {})
    change.commit()
    return count


class ConversionTest(unittest.TestCase):
    """The 2.0 library converted to 3.0, and cut off at each of its steps."""

    def library(self) -> str:
        folder = tempfile.mkdtemp(prefix="amaze_storage_convert_")
        self.addCleanup(shutil.rmtree, folder, True)
        self.files = lay_out_2_0(folder)
        return folder

    def converted(self, folder: str, disk=None) -> dict:
        try:
            convert(folder, disk)
        except faults.Cut:
            pass
        return state(folder)

    def test_ls18_a_2_0_library_converts_whole_and_a_cut_off_conversion_finishes(self):
        counting = faults.FaultDisk()
        whole = self.converted(self.library(), counting)
        own = {path: data for path, data in whole.items() if not path.startswith("trash/")}
        self.assertEqual({
            "materials/Brick__A1/A1.mat": b"nodes of A1", "materials/Brick__A1/A1.png": b"picture of A1",
            "materials/Brick__A1/versions/A1_1.mat": b"A1 before",
            "materials/Brick__A1/versions/A1_1.json": asset_record.encode({
                "format": asset_record.FORMAT, "metadata": {"textures": ["$AMAZEASSET/textures/brick.png"]}}),
            "materials/Brick__A1/textures/brick.png": b"brick",
            "materials/Brick Red__A2/A2.mat": b"nodes of A2",
            "materials/Brick Red__A2/textures/brick.png": b"brick",
            "materials/Brick Red__A2/textures/Dl__x/d.mtlx": b"<materialx/>",
            "materials/Brick Red__A2/textures/Dl__x/textures/d.png": b"d",
            "materials/Brick__A1/comments/" + PASTED: b"pasted",
            "materials/Brick Red__A2/comments/" + PASTED: b"pasted",
            "nodes/Rig__N1/N1.mat": b"nodes of N1",
            "code/Loop__C1/C1.png": b"picture of C1", "code/Loop__C1/versions/C1_1.txt": b"print(0)",
            "colors/Sunset__K1/K1.png": b"picture of K1"},
            {path: data for path, data in own.items() if path not in library_files.DATABASES})
        self.assertEqual([b"unused"], [found for path, found in whole.items() if path.startswith(
            "trash/") and path.endswith("matX/Unused__z/textures/u.png")])
        pages = json.loads(whole[MATERIALS])["comments"]
        self.assertEqual({texstore.OWN_PREFIX + "comments/" + PASTED}, {
            item["src"] for page in pages.values() for item in page["items"]})
        for step in range(1, counting.steps + 1):
            folder = self.library()
            cut = self.converted(folder, faults.FaultDisk(cut_at=step))
            self.assertLessEqual(set(self.files.values()), set(cut.values()),
                                 "a file was lost when the conversion was cut at step %d" % step)
            self.assertEqual(whole, self.converted(folder), "cut at step %d" % step)
        unread = self.library()
        put(unread, MATERIALS, b"{ not a database")
        before = state(unread)
        with self.assertRaises(OSError, msg="a library with a database that does not read converted"):
            convert(unread)
        self.assertEqual(before, {path: data for path, data in state(unread).items()
                                  if guard.UNREADABLE_MARK not in path},
                         "a conversion that was refused moved or trashed files")

    def test_ls19_a_2_0_library_is_not_opened_until_it_is_converted(self):
        old = self.library()
        self.assertTrue(library_settings.needs_conversion(old))
        before = state(test_support.with_fixture_user(old))
        preferences = types.SimpleNamespace(dir=old, library_user=test_support.FIXTURE_USER)
        self.addCleanup(library_db.release, preferences)
        with self.assertRaises(guard.Refused, msg="stamped without the user's yes"):
            library_settings.bring_to_format(preferences)
        self.assertEqual(before, state(old), "a 2.0 library was written without the user's yes")
        fresh = tempfile.mkdtemp(prefix="amaze_storage_3_")
        self.addCleanup(shutil.rmtree, fresh, True)
        self.assertTrue(prefs_mod.create_library(fresh))
        self.assertFalse(library_settings.needs_conversion(fresh), "a new library is 3.0")

    def test_ls44_a_conversion_that_fails_leaves_no_copies_and_no_empty_folders(self):
        def left(folder: str) -> tuple:    # its scratch files, and every folder it holds
            walked = list(os.walk(folder))
            return (sorted(name for _root, _dirs, names in walked for name in names
                           if name.endswith(guard.SCRATCH)),
                    sorted(os.path.relpath(os.path.join(root, name), folder)
                           for root, dirs, _names in walked for name in dirs))
        copy, copied = shutil.copyfile, []

        def full_at_the_second(source, target):
            copied.append(source)
            if len(copied) == 2:
                raise OSError(28, "No space left on device", target)
            return copy(source, target)
        for what, disk, copier in (("the commit", faults.FaultDisk(full_from=1), copy),
                                   ("the second copy", None, full_at_the_second)):
            folder = self.library()
            before = left(folder)
            with mock.patch.object(shutil, "copyfile", copier), self.assertRaises(OSError):
                convert(folder, disk)
            self.assertEqual(before, left(folder), "the disk was full at " + what)
            self.assertEqual(self.files, {path: data for path, data in state(folder).items()
                                          if path not in library_files.DATABASES})


WOOD_RED = "#aa5500"
BUILT = {"type": "subnet", "interface": "", "values": {}}
RECORDS = {"materials/Oak__A1/A1": ("Oak", "Wood"), "materials/Steel__A2/A2": ("Steel", "Metal"),
           "nodes/Rig__N1/N1": ("Rig", "Rigs")}
RAMPED = {"type": "subnet", "interface": 'parm {\n name "fade"\n type ramp_flt\n}\n',
          "values": {"fade2pos": {"val": 0.5}, "fade3pos": {"val": 1.0}}}    # three points, no count
OAK_1 = "materials/Oak__A1/versions/A1_1"
VERSIONED = {    # a version of Oak without texture list and point count, in a list without its highest number
    OAK_1 + ".mat": b"nodes of Oak before", "materials/Oak__A1/textures/oak.png": b"oak",
    OAK_1 + ".json": json.dumps({"format": 2, "builder": RAMPED, "metadata": {}}).encode(),
    "materials/Oak__A1/versions/" + library_files.LEDGER: json.dumps(
        {"active": 1, "versions": [{"n": 1}]}).encode()}


def by_name(document: dict) -> bytes:
    """A database or record as an Amaze before category ids wrote it, its format as given."""
    return (json.dumps(document, indent=1, sort_keys=True) + "\n").encode("utf-8")


def bytes_at(path: str) -> bytes:
    with open(path, "rb") as handle:
        return handle.read()


def lay_out_by_name(folder: str) -> None:
    """A 3.0 library that names its categories, with a backup saved a minute before the clock."""
    put(folder, guard.MASTER, by_name({"format": 5, "policy": {"library": {
        "version": 5, "database": 5, "record": 1}}, "users": {"u1": {"name": "Anna"}}}))
    put(folder, MATERIALS, by_name({"format": 5, "categories": {
        "Metal": {"order": 0}, "Wood": {"order": 1, "color": WOOD_RED}, "Empty": {"order": 2}},
        ASSETS: {"A1": {"name": "Oak", "categories": ["Wood"]},
                 "A2": {"name": "Steel", "categories": ["Metal"]},
                 "A3": {"name": "Slate", "categories": ["Stone"]}}}))
    put(folder, NODES, by_name({"format": 5, "categories": {"Rigs": {"order": 0}},
                                ASSETS: {"N1": {"name": "Rig", "categories": ["Rigs"]}}}))
    for relative, (name, named) in RECORDS.items():
        put(folder, relative + ".mat", b"nodes of " + name.encode())
        put(folder, relative + ".json", by_name({"format": 1, "builder": BUILT, "metadata": {
            "name": name, "categories": [named]}}))
    put(folder, "backup/%s.2026-11-16_095900.bak" % MATERIALS, by_name({"format": 5}))


class CategoryIdsTest(unittest.TestCase):
    """A library whose categories are stored by name given ids, and cut off at each step."""

    def library(self) -> str:
        folder = tempfile.mkdtemp(prefix="amaze_storage_ids_")
        self.addCleanup(shutil.rmtree, folder, True)
        lay_out_by_name(folder)
        return folder

    def converted(self, folder: str, disk=None) -> dict:
        try:
            convert(folder, disk)
        except faults.Cut:
            pass
        return state(folder)

    def test_ls21_converting_categories_to_ids_keeps_them_whole_and_finishes_when_cut_off(self):
        folder, key = self.library(), category_ids.id_for
        old, counting = state(folder), faults.FaultDisk()
        whole = self.converted(folder, counting)
        lists = {name: json.loads(whole[name]) for name in (MATERIALS, NODES)}
        self.assertEqual({key("Metal"): ("Metal", 0, None), key("Wood"): ("Wood", 1, WOOD_RED),
                          key("Empty"): ("Empty", 2, None), key("Stone"): ("Stone", 3, None)}, {
            found: (entry["name"], entry["order"], entry.get("color"))
            for found, entry in lists[MATERIALS]["categories"].items()})
        self.assertEqual({"A1": "Wood", "A2": "Metal", "A3": "Stone", "N1": "Rigs"}, {
            asset_id: listed["categories"][row["categories"][0]]["name"]
            for listed in lists.values() for asset_id, row in listed[ASSETS].items()})
        for relative, (name, named) in RECORDS.items():
            context = {"renderer": "Cop"} if relative.startswith("nodes/") else {}    # none was saved
            self.assertEqual({"format": asset_record.FORMAT, "builder": BUILT, "category_names": {key(named): named},
                              "metadata": {"name": name, "categories": [key(named)], **context}},
                             json.loads(whole[relative + ".json"]), relative)
        self.assertEqual({path: data for path, data in old.items() if not path.endswith(".json")},
                         {path: data for path, data in whole.items() if not path.endswith(".json")})
        self.assertIn(old[MATERIALS], [bytes_at(os.path.join(folder, "backup", name))
                                       for name in os.listdir(os.path.join(folder, "backup"))],
                      "the list as it was is kept, however recent the last backup")
        for step in range(1, counting.steps + 1):
            folder = self.library()
            cut = self.converted(folder, faults.FaultDisk(cut_at=step))
            for path, data in old.items():
                self.assertIn(cut.get(path), (data, whole[path]),
                              "cut at step %d: %s" % (step, path))
            self.assertEqual(whole, self.converted(folder), "cut at step %d" % step)

    def test_ls22_an_older_amaze_does_not_open_a_library_with_category_ids(self):
        folder = self.library()
        test_support.with_fixture_user(folder)
        preferences = types.SimpleNamespace(dir=folder, library_user=test_support.FIXTURE_USER)
        self.addCleanup(library_db.release, preferences)
        self.assertEqual("", library_settings.bring_to_format(preferences))
        self.assertEqual(library_settings.THIS_AMAZE, library_settings.library_formats(folder))
        this = library_settings.THIS_AMAZE
        for at in range(3):    # an Amaze one behind in the version, the database or the record format
            behind = {library_settings.STAMPED[at]: this[at] - 1}
            with mock.patch.dict(stored.STORES, behind):
                self.assertEqual(this[0], library_actions.newer_version(preferences),
                                 "an Amaze behind in number %d would open it" % at)
        with mock.patch.object(branding, "LIBRARY_FORMAT", library_policy.FORMAT_3_0[1]):
            self.assertEqual([guard.NEWER] * 2, [guard.Guard(folder).read(name).verdict
                                                 for name in (MATERIALS, NODES)])

    def fixed(self, folder: str) -> None:
        """Check Library's Fix Safe on `folder`, by its own report."""
        done = check_library.fix_safe(folder, None, check_library.survey(folder), "u1")
        self.assertNotIn("refused", done)

    def test_ls23_an_older_amazes_database_or_record_is_refused_until_check_library_updates_it(self):
        folder, oak = self.library(), "materials/Oak__A1/A1.json"
        old, whole = state(folder), self.converted(folder)
        record, key = os.path.join(folder, *oak.split("/")), category_ids.id_for
        self.assertEqual({key(name) for name in ("Metal", "Wood", "Empty", "Stone")},
                         set(json.loads(whole[MATERIALS])["categories"]), "premise: the conversion's ids")
        held = documents.Library(folder, "u1", now=Clock()).document(MATERIALS)
        held.edit(ASSETS, "A1", name="Mine")
        put(folder, MATERIALS, old[MATERIALS])    # synced back from an Amaze before ids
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
        put(folder, guard.MASTER, by_name(dict(master, policy={"library": stamped})))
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
        older = {"version": 5, "database": 5, "record": 1}
        reads, writes, folder = self.update_counting(older, VERSIONED)
        records = {relative.split("/")[-1] + ".json" for relative in RECORDS} | {"A1_1.json"}
        self.assertEqual(dict.fromkeys(records, 2), reads, "one read, and the guard's check of it")
        self.assertEqual(dict.fromkeys(records, 1), writes)
        current = bytes_at(os.path.join(folder, "materials/Oak__A1/A1.json"))
        reads, writes, _folder = self.update_counting(older, {"materials/Oak__A1/A1.json": current})
        self.assertEqual((1, 0), (reads["A1.json"], writes["A1.json"]), "a record already current")

    def test_ls99_a_library_whose_records_are_current_is_updated_without_opening_one(self):
        this = dict(zip(library_settings.STAMPED, library_settings.THIS_AMAZE))
        reads, writes, _folder = self.update_counting(dict(this, version=this["version"] - 1))
        self.assertEqual(({}, {}), (reads, writes))

    def test_ls49_an_update_rewrites_what_an_earlier_amaze_left_in_an_assets_row(self):
        gone = {"favorite": 1, "icon": "x.png", "builder": "subnet", "uid": "A1", "mat_id": "A1"}
        colours = [{"name": "red", "hex": "#ff0000"}, {"hex": "none"}, {"hex": "#0000ff"}]
        bands = {"keys": [0.0, 0.5], "values": [[1.0, 0.0, 0.0], [0.0, 0.0, 1.0]], "bases": ["Constant"] * 2}
        made, oak = {"keys": [0.2], "values": [[1, 1, 1]], "bases": ["Linear"]}, {"name": "Oak", "later": [1]}
        rows = {    # section: {id: (the row before, the row after)}
            MATERIALS: {"A1": (dict(oak, renderer="MaterialX", categories=["c1", "c2"], **gone),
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
        put(folder, guard.MASTER, by_name({"format": 6, "users": {"u1": {"name": "Anna"}}, "policy": {
            "library": {"version": 11, "database": 6, "record": 3}}}))    # as Amaze 2.23.0 leaves it
        for section, held in rows.items():
            put(folder, section, by_name({"format": 6, ASSETS: {key: old for key, (old, _new) in held.items()}}))
            for key, (old, _new) in held.items():
                put(folder, "%s/%s__%s/%s.json" % (library_files.SECTION_FOLDERS[section], old["name"], key, key),
                    by_name({"format": 3, "metadata": old}))
        put(folder, "nodes/Empty__N4/N4.json", by_name({"format": 3, "metadata": {}}))    # nothing to rewrite
        put(folder, "nodes/Two__N5/N5.json", by_name({"format": 3, "metadata": {
            "name": "Two", "renderer": "Sop", "categories": ["c1", "c2"]}, "category_names": {"c1": "Wood", "c2": "Old"}}))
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
        self.assertEqual({"c1": "Wood"}, json.loads(found["nodes/Two__N5/N5.json"])["category_names"])

    def test_ls52_an_update_brings_every_database_the_guard_knows_to_the_one_format(self):
        added = {"later.json": guard.Kind({"things": guard.SHARED})}    # a database a later Amaze adds
        with mock.patch.dict(guard.DATABASES, added):
            preferences = self.older()
            folder, others = preferences.dir, [name for name in guard.DATABASES if name != guard.MASTER]
            for name in others:
                if not os.path.exists(os.path.join(folder, name)):
                    put(folder, name, by_name({"format": 6, "things": {"kept": {"name": name}}}))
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
            put(folder, name, by_name(dict(document, **{holder: dict(kept, **{"amaze:saves": record})})))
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
        for version in (library_policy.FORMAT_3_0[0], 11):
            with self.subTest(version=version):
                preferences = self.older()
                master = json.loads(bytes_at(os.path.join(preferences.dir, guard.MASTER)))
                policy = {"library": {"version": version, "database": 5, "record": 1}}
                put(preferences.dir, guard.MASTER, by_name(dict(master, policy=policy, settings=dict(kept, **gone))))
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
        self.assertEqual(1, json.loads(bytes_at(os.path.join(
            folder, "materials/Oak__A1/versions", library_files.LEDGER))).get("highest"))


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
                put(folder, "backup/" + old_master, {"users": {"u1": {"name": "Anna"}}})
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
        library_db.flush(prefs)
        kept = self.on_disk()
        self.assertEqual(("Arnold", "keep"),
                         (kept[ASSETS]["A1"]["renderer"], kept["comments"]["A1"]["text"]))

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
        for name, data in ((guard.MASTER, {"users": {}}), (MATERIALS, {ASSETS: {}})):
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
        self.assertEqual("3.12", library_settings.version_label(
            library_settings.library_formats(self.dir)), "one form for every row: twelve steps up")
        test_support.set_library_version(test_support.with_fixture_user(self.dir), 10)    # one behind
        test_support.reset_database_singletons()
        before = {path: data for path, data in state(self.dir).items() if path != guard.MASTER}
        self.assertEqual("", library_settings.bring_to_format(self.prefs))
        self.assertEqual((library_settings.THIS_AMAZE, before), (
            library_settings.library_formats(self.dir),
            {path: data for path, data in state(self.dir).items() if path != guard.MASTER}))
        version, database, record = library_policy.FORMAT_3_0
        for found, shown in (((version, database + 1, record), "3.1"),
                             ((version + 1, database + 1, record + 2), "3.4"),
                             ((library_policy.LAYOUT_2_0, 0, 0), "2.0")):
            self.assertEqual(shown, library_settings.version_label(found), found)

    def test_ls54_an_open_library_takes_no_change_once_a_newer_amaze_updated_it(self):
        from amaze.core import library, notes
        prefs, gold, turn = test_support.fixture_prefs(self), "139888336889814930", itertools.count(1)
        model = library.MaterialLibrary(prefs)
        self.assertEqual(1, versions.create_version(prefs, gold))
        shot = put(tempfile.mkdtemp(prefix="amaze_storage_shot_"), "shot.png", b"pasted")
        self.addCleanup(shutil.rmtree, os.path.dirname(shot), True)
        picture = os.path.join(material.asset_dir(prefs, MATERIALS, gold), gold + ".png")

        def drawn(scratch):
            with open(scratch, "wb") as handle:
                handle.write(b"picture %d" % next(turn))
        acts = {"tag edit": lambda: model.set_tile_tags(model.find_asset_row_by_id(gold), "tag%d" % next(turn)),
                "new version": lambda: versions.create_version(prefs, gold),
                "renamed version": lambda: versions.rename_version(prefs, gold, 1, "Hero %d" % next(turn)),
                "tile picture": lambda: guard.put_rendered(picture, drawn, prefs.library_user),
                "pasted picture": lambda: notes.copy_image_into_library(
                    prefs, shot, notes.note_key("material", gold))}
        this, told = dict(zip(library_settings.STAMPED, library_settings.THIS_AMAZE)), []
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
            messages.LIBRARY_OLDER_THAN_2_0, messages.DATABASE_NOT_READ % "Nodes",
            messages.LIBRARY_NOT_UPDATED % "the disk is full"]
        for reason in reasons:
            with self.subTest(reason=reason):
                self.assertNotRegex(reason, r"[.\s]$")
        with mock.patch.object(library_db.debug, "alert") as alert:
            library_db.report_save(documents.Saved(False, documents.DENIED, causes[hostos.FAILED_FULL][1]), MATERIALS)
        self.assertEqual("Amaze could not save the library: the disk is full.\nThe change is kept in memory and "
                         "Amaze writes it with the next save that works. It is lost if Houdini closes first.",
                         alert.call_args[0][0])
        self.assertEqual("The library could not be opened because it could not be updated for this Amaze: the "
                         "disk is full.\n\nOnce that is solved, open the library again.\n\nAmaze keeps the "
                         "library you have open.", messages.LIBRARY_NOT_OPENED_SWITCHING % reasons[-1])

    def test_ls57_a_change_a_newer_amaze_refuses_leaves_every_view_as_the_files_are(self):
        app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])    # its events list a folder
        self.addCleanup(app.processEvents)
        pane, gold = test_support.fixture_pane(self), "139888336889814930"
        prefs, model, sidebar = pane.prefs, pane.material_model, pane.category_model
        this, told, repainted = dict(zip(library_settings.STAMPED, library_settings.THIS_AMAZE)), [], []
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

    def test_ls38_a_texture_path_of_the_2_0_layout_is_read_in_the_materials_folder(self):
        own = material.claim_asset_dir(self.prefs, MATERIALS, "A1", "Brick")
        kept = put(own, "textures/brick.png", b"brick")
        apart = put(own, "textures/Dl__x/textures/brick.png", b"another brick")
        self.assertEqual((kept, apart), tuple(texstore.resolve(
            "$AMAZELIB/matX/%s/textures/brick.png" % folder, self.prefs, own)
            for folder in ("Brick__a1", "Dl__x")))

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
