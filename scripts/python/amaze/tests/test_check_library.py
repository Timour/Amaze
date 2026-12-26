"""Check Library: one test per requirement in docs/requirements/check-library.md."""

import contextlib
import json
import os
import pathlib
import shutil
import subprocess
import sys
import tempfile
import time
import types
import unittest
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6 import QtWidgets  # noqa: E402

from amaze import messages  # noqa: E402
from amaze.core import asset_record, check_library, guard, library_db, library_files  # noqa: E402
from amaze.core import library_policy, locations, users, versions  # noqa: E402
from amaze.helpers import hostos  # noqa: E402
from amaze.tests import faults, test_support  # noqa: E402

try:
    import hou
    HOUDINI = True
except ImportError:    # without Houdini: the dialog imports it, and every test here gives it a fake ui
    sys.modules["hou"] = hou = types.SimpleNamespace()
    HOUDINI = False
from amaze.dialogs import check_dialog  # noqa: E402

put, state = test_support.put, test_support.library_state
MATERIALS, NODES, CODE = library_files.MATERIALS, library_files.NODES, library_files.CODE
USER = test_support.FIXTURE_USER
WALLS, RIGS, EXAMPLES = ("c-walls", "Walls"), ("c-rigs", "Rigs"), ("c-examples", "Examples")
WOOD, METAL = ("c-wood-oak", "Wood, Oak"), ("c-metal", "Metal")    # categories by (id, name)
AUDIT = os.path.join(os.path.dirname(__file__), *[os.pardir] * 4, "tools", "library-audit.py")
FOLDER_ICONS = ["materials/" + hostos.WINDOWS_FOLDER_ICON] + (    # Windows takes no file named `Icon\r`
    [] if os.name == "nt" else ["materials/" + hostos.FOLDER_ICON_FILE])


BACKUP = "%s/%s.2026-11-01_090000.bak" % (guard.BACKUP_DIR, MATERIALS)
VERSION_RECORD = asset_record.encode({
    "format": asset_record.FORMAT, asset_record.METADATA: {versions.TEXTURE_LIST: []}})
RAMPED = {"type": "subnet", "interface": 'parm {\n name "fade"\n type ramp_flt\n}\n',
          "values": {"fade3pos": {"val": 1.0}}}    # a ramp of three points that does not say so


def older(document: dict) -> bytes:
    """A database or record as an older Amaze wrote it, its format as given."""
    return json.dumps(document).encode("utf-8")


def record(name: str, *categories) -> bytes:
    """An asset's record, its `categories` (id, name) pairs: their ids, their names beside."""
    found = {"format": asset_record.FORMAT, asset_record.METADATA: {
        "name": name, "categories": [key for key, _named in categories]}}
    return asset_record.encode(dict(found, **({asset_record.NAMES: dict(categories)}
                                               if categories else {})))


def listed(*categories) -> dict:
    return {key: {"name": named, "order": order} for order, (key, named) in enumerate(categories)}


def lay_out(folder: str) -> None:
    """A 3.0 library holding one of each thing Check Library reports, and things it must leave."""
    put(folder, guard.MASTER, {"policy": {"library": {"version": library_policy.LIBRARY_VERSION}},
                               "users": {USER: {"name": test_support.FIXTURE_USER_NAME}},
                               guard.MANIFEST: {name: {"created": "x", "by": ""}
                                                for name in (MATERIALS, NODES, CODE)}})
    put(folder, MATERIALS, {"assets": {"A1": {"name": "Brick", "categories": [WALLS[0]]},
                                       "A2": {"name": "Gone", "categories": [WALLS[0]]},
                                       "A3": {"name": "Loose"}},
                            "categories": listed(WALLS)})
    put(folder, NODES, {"assets": {"N1": {"name": "Rig", "categories": [RIGS[0]],
                                          "renderer": "LOP"}}, "categories": listed(RIGS)})
    put(folder, CODE, {"assets": {"C1": {"name": "Snippet", "categories": [EXAMPLES[0]]}},
                       "categories": listed(EXAMPLES)})
    for asset_id, name, categories in (("A1", "Brick", (WALLS,)), ("A3", "Loose", ())):
        for suffix, data in ((".mat", b"nodes"), (".json", record(name, *categories)),
                             (".png", b"picture")):
            put(folder, "materials/%s__%s/%s%s" % (name, asset_id, asset_id, suffix), data)
    put(folder, "nodes/Rig__N1/N1.mat", b"nodes")
    put(folder, "nodes/Rig__N1/N1.json", record("Rig", RIGS))
    put(folder, "materials/Found__U1/U1.mat", b"nodes")
    put(folder, "materials/Found__U1/U1.json", record("Found", WOOD))
    put(folder, "materials/Bare__U2/U2.mat", b"nodes")    # no record: it cannot be recovered
    put(folder, "materials/notes.txt", b"mine")    # a file Amaze does not write
    put(folder, "stuff/thing.bin", b"?")    # a folder Amaze does not write
    put(folder, "import/yarn.lock", b"the user's")
    put(folder, "materials/Brick__A1/comments/%s.png" % ("a" * 32), b"pasted")
    put(folder, "files/comments/%s.png" % ("b" * 32), b"pasted")
    put(folder, "colors/Old__K9/K9.png", b"picture")    # a color's folder no database lists
    for icon in FOLDER_ICONS:
        put(folder, icon, b"")
    put(folder, "materials/Brick__A1/versions/versions.json", json.dumps(
        {"highest": 1, "versions": [{"n": 1}]}))
    put(folder, "materials/Brick__A1/versions/A1_1.mat", b"first")
    put(folder, "materials/Brick__A1/versions/A1_9.mat", b"no ledger row")
    for number in (1, 9):    # as this Amaze writes a version's record
        put(folder, "materials/Brick__A1/versions/A1_%d.json" % number, VERSION_RECORD)
    put(folder, "materials/Brick__A1/versions/A1_8.png", b"a picture with no network")
    put(folder, "materials/Brick__A1/A1 2.png", b"picture")    # a sync copy that matches
    put(folder, "materials/Brick__A1/A1 2.mat", b"other nodes")    # a sync copy that differs
    old = put(folder, "materials/Brick__A1/A1.mat.x1" + guard.SCRATCH, b"half")
    os.utime(old, (time.time() - 2 * check_library.SCRATCH_MIN_AGE,) * 2)


class Houdini:
    """`hou` for the dialog: each message is answered with the next of `answers`, else Cancel."""

    def __init__(self, *answers) -> None:
        self.answers, self.asked, self.keys = list(answers), [], []
        self.severityType = types.SimpleNamespace(Message=0, Warning=1, Error=2)
        self.ui = types.SimpleNamespace(displayMessage=self._message)

    def _message(self, text, buttons=("OK",), default_choice=0, close_choice=-1, **_how):
        """As `hou.ui.displayMessage`; `keys`: the buttons Return and Esc pick in each question."""
        self.asked.append((text, tuple(buttons)))
        if len(buttons) > 1:
            self.keys.append((buttons[default_choice], buttons[close_choice] if close_choice >= 0
                              else None))
        return self.answers.pop(0) if self.answers else len(buttons) - 1


class Prefs(types.SimpleNamespace):
    """The preferences Check Library reads: the library, the user, the File section's locations."""


class _Library(unittest.TestCase):

    def setUp(self):
        test_support.reset_database_singletons()
        self.addCleanup(test_support.reset_database_singletons)
        self.dir = tempfile.mkdtemp(prefix="amaze_check_")
        self.addCleanup(shutil.rmtree, self.dir, True)
        lay_out(self.dir)

    def at(self, *parts) -> str:
        return os.path.join(self.dir, *parts)

    def rows(self, name: str = MATERIALS) -> dict:
        return guard.Guard(self.dir).read(name).document["assets"]

    @contextlib.contextmanager
    def mounts(self, mounted, configured: str = "", automounted=()):
        """Linux's list of mounts holding `mounted`, `automounted` waiting for use; its fstab."""
        folder = test_support.scratch_dir("amaze_mounts_")
        self.addCleanup(shutil.rmtree, folder, True)
        rows = ["map %s autofs rw 0 0" % point for point in automounted] + [
            "drive %s ext4 rw 0 0" % point.replace(" ", "\\040") for point in ("/", *mounted)]
        with mock.patch.object(hostos, "_MOUNTED", put(folder, "mounts", "\n".join(rows))), \
                mock.patch.object(hostos, "_CONFIGURED", put(folder, "fstab", configured)):
            yield

    def named(self, name: str = MATERIALS) -> dict:
        """{row id: the names of its categories} of a database on disk."""
        document = guard.Guard(self.dir).read(name).document
        return {asset_id: [document["categories"][key]["name"] for key in row.get("categories", ())
                           if key in document["categories"]]
                for asset_id, row in document["assets"].items()}

    def fix_all(self, named: bool, prefs=None) -> dict:
        shown = check_library.survey(self.dir, prefs)
        keys = [key for key, _label in check_library.confirmable(shown)] if named else []
        return check_library.fix_all(self.dir, prefs, shown, keys, USER)

    def prefs(self) -> Prefs:
        return Prefs(dir=self.dir, library_user=USER)

    def stopped_anywhere(self, fix, whole) -> None:
        """`fix(folder)` on a copy of the library, stopped at each of its steps: `whole(folder)`."""
        def run(disk) -> str:
            folder = tempfile.mkdtemp(prefix="amaze_check_cut_")
            self.addCleanup(shutil.rmtree, folder, True)
            shutil.copytree(self.dir, folder, dirs_exist_ok=True)
            with mock.patch.object(guard, "Disk", lambda: disk):    # the disk each fix writes through
                try:
                    fix(folder)
                except (faults.Cut, OSError, guard.Refused):
                    pass
            return folder

        counting = faults.FaultDisk()
        self.assertTrue(whole(run(counting)) and counting.steps, "premise: the fix ran whole")
        for disk in [faults.FaultDisk(cut_at=step, torn=torn) for torn in (False, True)
                     for step in range(1, counting.steps + 1)] + [
                faults.FaultDisk(full_from=write) for write in range(1, counting.writes + 1)]:
            self.assertTrue(whole(run(disk)), "half a fix was left: cut at step %d of %d%s, disk full "
                            "from write %d" % (disk.cut_at, counting.steps,
                                               " mid-write" if disk.torn else "", disk.full_from))


class NothingIsLostTest(_Library):

    def test_cl01_checking_changes_nothing(self):
        before = state(self.dir)
        found = check_library.survey(self.dir)
        self.assertTrue(check_library.report_lines(found), "premise: the library holds findings")
        self.assertEqual(before, state(self.dir))

    def test_cl02_a_fix_moves_to_the_trash_and_keeps_a_replaced_database_in_backup(self):
        before = state(self.dir)
        self.fix_all(named=True)
        after = state(self.dir)
        trashed = {path.split("/", 2)[2]: data for path, data in after.items()
                   if path.startswith(guard.TRASH_DIR + "/")}
        gone = {path: data for path, data in before.items() if path not in after}
        self.assertTrue(gone, "premise: the fix took files away")
        for path, data in gone.items():
            if path not in (MATERIALS,):
                self.assertEqual(data, trashed.get(path), "%s was not kept in the trash" % path)
        put(self.dir, NODES, b"{ not a database")
        self.fix_all(named=True)
        kept = [name for name in os.listdir(self.at(guard.BACKUP_DIR)) if name.startswith(NODES)]
        self.assertTrue(any(pathlib.Path(self.at(guard.BACKUP_DIR, name)).read_bytes() == b"{ not a database"
                            for name in kept), "the unreadable database was not kept in backup/")

    def test_cl03_a_fix_acts_only_on_what_the_check_showed(self):
        twin = tempfile.mkdtemp(prefix="amaze_check_twin_")
        self.addCleanup(shutil.rmtree, twin, True)
        shutil.copytree(self.dir, twin, dirs_exist_ok=True)
        document = guard.Guard(self.dir).read(MATERIALS).document
        document["assets"]["H1"] = {"name": "Half", "categories": [WALLS[0]]}    # its .mat is gone
        put(self.dir, MATERIALS, document)
        put(self.dir, "materials/Half__H1/H1.json", record("Half", WALLS))
        os.utime(put(self.dir, "materials/Half__H1/H1.mat.x2" + guard.SCRATCH, b"half"),
                 (time.time() - 2 * check_library.SCRATCH_MIN_AGE,) * 2)
        shown = check_library.survey(self.dir)
        late = put(self.dir, "materials/late.txt", b"made after the check")
        keys = [key for key, _label in check_library.confirmable(check_library.survey(self.dir))]

        def rows(folder: str) -> dict:
            return guard.Guard(folder).read(MATERIALS).document["assets"]

        def filed(folder: str) -> bool:    # Loose's category is in its row and its record, or neither
            listed = rows(folder)["A3"].get("categories", [])    # read first: it finishes a cut change
            kept = asset_record.read(os.path.join(folder, "materials", "Loose__A3", "A3.json"))
            return listed == kept[asset_record.METADATA]["categories"]
        self.stopped_anywhere(lambda folder: list(check_library.remove_rows(folder, keys, USER)),
                              lambda folder: ("H1" in rows(folder)) == os.path.isdir(
                                  os.path.join(folder, "materials", "Half__H1")))
        self.stopped_anywhere(lambda folder: list(check_library.uncategorized(folder, USER)), filed)
        put(self.dir, "materials/Gone__A2/A2.mat", b"nodes")    # Gone's network came back since
        done = check_library.fix_all(self.dir, None, shown, keys, USER)
        self.assertTrue(os.path.exists(late), "a file the check never showed was trashed")
        self.assertEqual({"A1", "A2", "A3", "U1", "U2"}, set(self.rows()),
                         "a named row whose files came back since the check was removed")
        self.dir = twin    # the same library without the row Half, and Gone's files still missing
        alike = self.fix_all(named=True)["trashed"]
        self.assertEqual((1, alike), (done["removed"], done["trashed"]),
                         "a leftover trashed with its row's folder was trashed again")

    def test_cl04_nothing_is_trashed_while_the_check_is_incomplete(self):
        def unlistable(folder: str) -> None:
            path = os.path.join(folder, "materials", "Loose__A3")
            os.chmod(path, 0)
            self.addCleanup(os.chmod, path, 0o700)    # before the library is removed

        incomplete = {
            "a database that does not read": lambda folder: put(folder, NODES, b"{ not a database"),
            "a database that is missing": lambda folder: os.remove(os.path.join(folder, NODES)),
            "a database from a newer Amaze": lambda folder: put(folder, NODES, {
                "format": guard.branding.LIBRARY_FORMAT + 1, "assets": {}}),
            "an empty database beside asset folders": lambda folder: put(folder, MATERIALS, {}),
            "a change still being written": lambda folder: put(folder, guard.JOURNAL, json.dumps(
                {"steps": [{"op": "a step of a newer Amaze", "from": "a", "to": "b"}]}))}
        if os.name != "nt" and os.geteuid():    # Windows and root list a folder whatever its mode
            incomplete["an asset folder that cannot be listed"] = unlistable
        keys = [("row", MATERIALS, "A2"), ("path", "materials/notes.txt")]
        for why, damage in incomplete.items():
            with self.subTest(why):
                folder = tempfile.mkdtemp(prefix="amaze_check_incomplete_")
                self.addCleanup(shutil.rmtree, folder, True)
                lay_out(folder)
                damage(folder)
                shown = check_library.survey(folder)
                self.assertTrue(shown["holding_back"])
                self.assertTrue(shown["leftovers"], "premise: the check showed files to trash")
                before = state(folder)
                with self.assertRaises(check_library.Refused):
                    check_library.trash(folder, shown, keys, USER)
                with self.assertRaises(check_library.Refused):
                    list(check_library.remove_rows(folder, keys, USER))
                self.assertEqual(before, state(folder))

    def test_cl05_a_listed_or_recoverable_asset_folder_is_never_trashed(self):
        self.fix_all(named=True)
        for folder in ("Brick__A1", "Loose__A3", "Found__U1"):
            self.assertTrue(os.path.isdir(self.at("materials", folder)), folder)
        self.assertIn("U1", self.rows(), "the recoverable folder was not recovered")

    def test_cl06_a_row_whose_files_are_missing_goes_only_once_named(self):
        self.fix_all(named=False)
        self.assertIn("A2", self.rows(), "a row was removed without being named")
        brick = self.at("materials", "Brick__A1", "A1.json")
        os.remove(brick)    # its record lost, its network still there
        offered = [key for key, _label in check_library.confirmable(check_library.survey(self.dir))]
        self.assertNotIn(("row", MATERIALS, "A1"), offered, "a row with its network was offered")
        self.fix_all(named=True)
        self.assertNotIn("A2", self.rows())
        self.assertIn("A1", self.rows())
        self.assertEqual("Brick", asset_record.read(brick)[asset_record.METADATA].get("name"),
                         "the record was not written again from the row")

    def test_cl07_unknown_files_and_unlisted_code_or_colors_folders_go_only_once_named(self):
        unnamed = ("materials/notes.txt", "stuff/thing.bin",
                   "materials/Brick__A1/versions/A1_8.png", "colors/Old__K9/K9.png")
        shown = check_library.survey(self.dir)
        offered = {key[1] for key, _label in check_library.confirmable(shown)}
        self.assertNotIn("materials/Bare__U2", offered, "a folder Recover lists was offered")
        self.fix_all(named=False)
        for path in unnamed:
            self.assertTrue(os.path.exists(self.at(*path.split("/"))), path + " went unnamed")
        self.assertFalse(os.path.exists(self.at("materials", "Brick__A1", "A1 2.png")),
                         "Amaze's own leftover stayed")
        self.fix_all(named=True)
        for path in unnamed:
            self.assertFalse(os.path.exists(self.at(*path.split("/"))), path + " stayed")

    def test_cl08_no_fix_runs_unless_chosen_and_cancel_changes_nothing(self):
        before, keyed = state(self.dir), []    # keyed: what Return and Esc pick in each question
        for answers in ((), (0,)):    # Cancel at the report; Fix All, then Cancel at the named list
            houdini = Houdini(*answers)
            with mock.patch.object(check_dialog, "hou", houdini):
                self.assertFalse(check_dialog.show(self.dir))
            self.assertEqual(before, state(self.dir), answers)
            self.assertTrue(houdini.asked)
            keyed += houdini.keys
        os.remove(self.at(CODE))    # late from a sync service
        self.assertEqual([messages.MEND_EMPTY % "Code"], check_library.mend_lines(self.dir))
        prefs, missing = self.prefs(), state(self.dir)
        for answer, written in ((2, None), (1, False), (0, True)):    # Cancel, Leave, Write
            houdini, changed = Houdini(0, answer, 0), mock.Mock()    # Fix All; missing; Move to Trash
            with mock.patch.object(check_dialog, "hou", houdini):
                shown = check_dialog.show(self.dir, prefs, changed)
            self.assertIn((messages.CONFIRM_FIX_ALL_MISSING, messages.BUTTONS_FIX_ALL_MISSING),
                          houdini.asked, "Fix All did not ask before writing a missing database")
            keyed += houdini.keys
            if written is None:
                self.assertEqual(missing, state(self.dir), "Cancel at the question fixed something")
                continue
            self.assertEqual(written, os.path.exists(self.at(CODE)), answer)
            if not written:    # the safe fixes ran; removing Gone waits for the missing database
                closing = houdini.asked[-1][0].split("\n")
                self.assertEqual((True, messages.FIXED_RECOVERED % "2 assets",
                                  messages.FIX_REST_REFUSED % (messages.CHECK_DATABASE_MISSING
                                                               % "Code").rstrip(".")),
                                 (shown, closing[0], closing[-1]))
                changed.assert_called_once_with()
                self.assertIn("A2", self.rows())
        os.remove(self.at(MATERIALS))    # left with Leave Them: its section skipped, the rest done
        put(self.dir, "materials/Brick__A1/versions/A1_7.mat", b"not in the list")
        put(self.dir, "materials/Brick__A1/versions/A1_7.json", VERSION_RECORD)
        houdini, changed = Houdini(0, 1, 0), mock.Mock()
        with mock.patch.object(check_dialog, "hou", houdini):
            self.assertTrue(check_dialog.show(self.dir, prefs, changed), houdini.asked[-1][0])
        changed.assert_called_once_with()
        closing = houdini.asked[-1][0].split("\n")
        self.assertEqual([messages.FIXED_RELISTED % "1 version", messages.FIX_LEFT_MISSING
                          % "Materials"], closing[:2])
        self.assertFalse(os.path.exists(self.at(MATERIALS)))
        self.assertEqual({(messages.BUTTON_FIX_CANCEL,) * 2}, set(keyed + houdini.keys),
                         "Return or Esc picked something other than Cancel in a question")

    def test_cl09_a_library_this_houdini_has_open_is_only_reported(self):
        prefs = self.prefs()
        library_db.use(prefs)
        library_db.document(prefs, MATERIALS)
        self.assertTrue(check_library.held_here(self.dir))
        before, houdini = state(self.dir), Houdini(0, 0)
        with mock.patch.object(check_dialog, "hou", houdini):
            check_dialog.run(prefs)
        self.assertEqual([("OK",)], [buttons for _text, buttons in houdini.asked])
        self.assertEqual(before, state(self.dir))

    def test_cl10_a_restore_brings_back_what_was_saved_after_the_backup(self):
        put(self.dir, "%s/%s.2026-11-01_090000.bak" % (guard.BACKUP_DIR, MATERIALS),
            {"assets": {"A1": {"name": "Brick before its rename", "categories": [WALLS[0]]}},
             "categories": listed(WALLS)})
        check_library.restore(self.dir, MATERIALS, "%s.2026-11-01_090000.bak" % MATERIALS, USER)
        rows = self.rows()
        self.assertEqual("Brick", rows["A1"]["name"], "an asset changed after the backup is old")
        self.assertEqual("Loose", rows["A3"]["name"], "an asset saved after the backup is lost")
        self.assertEqual("Found", rows["U1"]["name"])

    def test_cl11_a_rebuild_keeps_every_asset_whose_record_reads(self):
        put(self.dir, MATERIALS, b"{ not a database")
        check_library.rebuild(self.dir, MATERIALS, USER)
        rows = self.rows()
        self.assertEqual({"A1", "A3", "U1", "U2"}, set(rows))
        self.assertEqual(("Brick", "Found"), (rows["A1"]["name"], rows["U1"]["name"]))
        self.assertNotIn("N1", rows, "a node's record was read into Materials")

    def in_an_older_form(self) -> None:
        """Files an older Amaze wrote: every asset's record, a backup, a version its list lacks."""
        for section, folder, name, (key, named) in ((MATERIALS, "Brick__A1", "Brick", WALLS),
                                                    (MATERIALS, "Found__U1", "Found", WOOD),
                                                    (NODES, "Rig__N1", "Rig", RIGS)):
            put(self.dir, "%s/%s/%s.json" % (library_files.SECTION_FOLDERS[section], folder,
                                             folder.split("__")[1]), older({
                "format": 2, "builder": RAMPED, "metadata": {"name": name, "categories": [key]},
                "category_names": {key: named}}))
        put(self.dir, "materials/Brick__A1/versions/A1_9.json", older({"format": 2, "builder": RAMPED}))
        put(self.dir, BACKUP, older({"format": 6, "categories": listed(WALLS), "assets": {
            "A1": {"name": "Brick", "categories": [WALLS[0]]}}}))

    def test_cl38_what_a_fix_brings_in_from_an_older_amaze_is_in_this_format_first(self):
        put(self.dir, BACKUP.replace("2026-11-01", "2026-11-02"), older({
            "format": guard.branding.LIBRARY_FORMAT + 1, "assets": {}}))    # a newer Amaze's: passed over
        put(self.dir, BACKUP.replace("2026-11-01", "2026-11-03"), older({"format": 5, "assets": {}}))    # before 2.0
        self.in_an_older_form()

        def whole(folder: str) -> bool:
            """Whether a fix run again finishes what one stopped: every name, category and builder."""
            shown = check_library.survey(folder)
            done = check_library.fix_all(folder, None, shown, [], USER, write_missing=True)
            document = guard.Guard(folder).read(MATERIALS).document
            named = {key: document["categories"][row["categories"][0]]["name"]
                     for key, row in document["assets"].items() if row.get("categories")}
            records = [json.loads(data) for path, data in state(folder).items()
                       if path.endswith(("/A1.json", "/U1.json", "/N1.json", "/A1_9.json"))]
            return ("refused" not in done and [] == check_library.survey(folder)["older"]
                    and ("Walls", "Wood, Oak") == (named["A1"], named["U1"])
                    and "Found" == document["assets"]["U1"]["name"]
                    and [3] * 4 == [one["builder"]["values"]["fade"]["val"] for one in records]
                    and [1, 9] == [row["n"] for row in versions.ledger_in(os.path.join(
                        folder, "materials", "Brick__A1", "versions", library_files.LEDGER))["versions"]])

        def fixed(folder: str) -> None:
            check_library.fix_all(folder, None, check_library.survey(folder), [], USER)
        kept = shutil.copytree(self.dir, os.path.join(tempfile.mkdtemp(prefix="amaze_check_"), "kept"))
        self.addCleanup(shutil.rmtree, os.path.dirname(kept), True)
        put(self.dir, MATERIALS, b"{ ruined")    # the older backup is restored
        self.stopped_anywhere(fixed, whole)
        check_library.restore(self.dir, MATERIALS, os.path.basename(BACKUP), USER)
        self.assertEqual(["Wood, Oak"], self.named()["U1"], "its records were not read")
        before = state(self.dir)
        for day, why in (("-02_", messages.SAVED_BY_NEWER), ("-03_", messages.LIBRARY_BEFORE_2_0)):
            with self.assertRaises(check_library.Refused) as refused:
                check_library.restore(self.dir, MATERIALS, os.path.basename(BACKUP).replace("-01_", day), USER)
            self.assertEqual(why, str(refused.exception))
        self.assertEqual(before, state(self.dir), "a backup this Amaze does not take was put in place")
        self.dir = kept
        os.remove(self.at(*BACKUP.split("/")))
        put(self.dir, MATERIALS, b"{ ruined")    # no backup reads: it is made from the records
        check_library.rebuild(self.dir, MATERIALS, USER)
        self.assertEqual((["Walls"], ["Wood, Oak"]), (self.named()["A1"], self.named()["U1"]))
        self.assertTrue(whole(self.dir))

    def test_cl39_the_report_names_what_an_older_amaze_wrote_and_fix_safe_updates_it(self):
        self.in_an_older_form()
        put(self.dir, CODE, older({"format": 6, "categories": listed(EXAMPLES), "assets": {
            "C1": {"name": "Snippet", "categories": [EXAMPLES[0]]}}}))
        shown = check_library.survey(self.dir)
        lines = check_library.report_lines(shown)
        self.assertIn("%s %s" % (messages.CHECK_DATABASE_OLDER % "Code", messages.CHECK_NO_BACKUP), lines)
        self.assertIn(messages.CHECK_ASSETS_OLDER % "3 assets", lines)
        self.assertEqual((check_library.FOUND, check_library.REPAIR), tuple(
            check_library.summary(shown)[key] for key in ("state", "button")))
        put(self.dir, "materials/Loose__A3/A3.json", older({"format": 2, "metadata": {"name": "Loose"}}))
        self.assertEqual((1, 3), check_library.convert(self.dir, shown, USER), "one it did not show")
        self.in_an_older_form()
        houdini = Houdini(1)    # Fix Safe
        with mock.patch.object(check_dialog, "hou", houdini):
            check_dialog.show(self.dir, self.prefs())
        self.assertEqual(messages.BUTTON_FIX_SAFE, houdini.asked[0][1][1])
        self.assertIn(messages.FIXED_CONVERTED % "4 assets", houdini.asked[1][0])
        self.assertEqual(["Examples"], self.named(CODE)["C1"])
        self.assertEqual([], check_library.survey(self.dir)["older"])

    def test_cl40_a_library_from_before_2_0_shows_only_why_and_every_fix_refuses_it(self):
        why, line = messages.LIBRARY_BEFORE_2_0, messages.NOTHING_CHANGED_REASON % messages.LIBRARY_BEFORE_2_0
        for master in (guard.MASTER, None):    # as it was left, and with its DataBase.json gone
            old = test_support.old_library(self)
            put(old, "materials/Brick__A1/A1.mat.x1" + guard.SCRATCH, b"half")
            put(old, BACKUP, older({"format": 5, "assets": {}}))
            if not master:
                os.remove(os.path.join(old, guard.MASTER))
            before, prefs = state(old), Prefs(dir=old, library_user="u-anna")
            shown = check_library.survey(old, prefs)
            found = check_library.summary(shown)
            self.assertEqual(([line], [], [], check_library.UNCHECKED, check_library.CHECK), (
                check_library.report_lines(shown), check_library.confirmable(shown), shown["databases"],
                found["state"], found["button"]))
            for fix in (lambda: check_library.restore(old, MATERIALS, os.path.basename(BACKUP), "u-anna"),
                        lambda: check_library.rebuild(old, MATERIALS, "u-anna"),
                        lambda: check_library.start_empty(old, guard.MASTER, "u-anna"),
                        lambda: check_library.convert(old, shown, "u-anna"),
                        lambda: check_library.fix_light(old, "u-anna"),
                        lambda: check_library.trash(old, shown, [], "u-anna")):
                with self.assertRaises(check_library.Refused) as refused:
                    fix()
                self.assertEqual(why, str(refused.exception))
            for done in (check_library.fix_safe(old, prefs, shown, "u-anna"),
                         check_library.fix_all(old, prefs, shown, [], "u-anna", write_missing=True)):
                self.assertEqual(why, done["refused"])
            houdini = Houdini(0)    # Fix All, were it offered
            with mock.patch.object(check_dialog, "hou", houdini):
                self.assertFalse(check_dialog.show(old, prefs))
            (said, buttons), = houdini.asked
            self.assertIn(line, said)
            self.assertEqual(("OK",), buttons)
            self.assertEqual(before, state(old))

    def test_cl12_repairing_another_library_never_writes_the_open_one(self):
        other = tempfile.mkdtemp(prefix="amaze_check_open_")
        self.addCleanup(shutil.rmtree, other, True)
        lay_out(other)
        os.remove(os.path.join(other, "materials", "Loose__A3", "A3.mat"))
        shutil.rmtree(os.path.join(other, "materials", "Found__U1"))
        opened = Prefs(dir=other, library_user=USER)
        self.assertTrue(locations.register(opened, os.path.join(other, "gone")))
        library_db.use(opened)
        before = state(other)
        self.fix_all(named=True, prefs=opened)
        self.assertEqual(before, state(other))

    def test_cl13_only_the_file_sections_favorites_are_checked(self):
        prefs = self.prefs()
        here = os.path.join(self.dir, "import")
        self.assertTrue(locations.register(prefs, here))
        gone, other = (hostos.canonical_path_key(os.path.join(here, name))    # as the library keeps a path
                       for name in ("gone.png", "other.png"))
        self.assertTrue(locations.set_favourites(prefs, {gone: True, other: True}))
        self.assertTrue(locations.set_favourites(prefs, {"A1": True}, MATERIALS))

        def kept() -> tuple:
            return (locations.is_favourite(prefs, gone), locations.is_favourite(prefs, other),
                    locations.is_favourite(prefs, "A1", MATERIALS))
        shown = check_library.survey(self.dir, prefs)
        self.assertEqual([gone, other], shown["favorites_gone"])
        check_library.fix_safe(self.dir, prefs, shown, USER)
        self.assertEqual((True, True, True), kept(), "Fix Safe removed a favorite")
        check_library.fix_all(self.dir, prefs, shown, [], USER)
        self.assertEqual((True, True, True), kept(), "Fix All removed a favorite it did not name")
        named = check_library.confirmable(shown)
        self.assertEqual([(("favorite", gone), gone + " (Favorite)"), (("favorite", other), other + " (Favorite)")],
                         [one for one in named if one[0][0] == "favorite"],
                         "Fix All's question does not name the favorites")
        self.assertEqual(
            "Fix All moves these to the trash. An asset named here is removed from its database. "
            "A favorite named here is only removed from your favorites; its file may still be on "
            "another computer.", check_library.fix_all_question([key for key, _label in named]))
        self.assertEqual(messages.CONFIRM_FIX_ALL_TRASH, check_library.fix_all_question([("path", "x")]))
        check_library.fix_all(self.dir, prefs, shown, [("favorite", gone)], USER)
        self.assertEqual((False, True, True), kept())

    def test_cl14_a_location_not_here_is_set_aside_with_its_annotations(self):
        prefs = self.prefs()
        folder, drive = (hostos.canonical_path_key(self.at(*parts))    # as the library keeps a path
                         for parts in (("import", "shots"), ("unplugged",)))
        os.makedirs(folder)
        for path in (folder, drive):
            self.assertTrue(locations.register(prefs, path))
        lid = locations.location_id(prefs, folder)
        self.assertTrue(locations.set_favourites(prefs, {os.path.join(folder, "a.png"): True}))
        shutil.rmtree(folder)
        real = check_library.hostos.volume_unreachable
        with mock.patch.object(check_library.hostos, "volume_unreachable",
                               lambda path: path == drive or real(path)):
            check_library.fix_safe(self.dir, prefs, check_library.survey(self.dir, prefs), USER)
        self.assertEqual([drive], locations.registered_paths(prefs), "the unplugged drive was set aside")
        self.assertEqual(lid, locations.location_id(prefs, folder), "the location's id was lost")
        os.makedirs(folder)
        self.assertTrue(locations.register(prefs, folder))
        self.assertTrue(locations.is_favourite(prefs, os.path.join(folder, "a.png")))

        mounted = {"/run/media/ann/STICK", "/media/NAS", "/mnt/render"}
        there = {"/Volumes/HERE", "D:\\"}    # a macOS volume and a Windows drive that are connected
        paths = ["/run/media/ann/STICK/lib", "/run/media/ann/GONE/lib", "/media/NAS/lib", "/media/GONE/lib",
                 "/mnt/render/lib", "/mnt/gone/lib", "/home/ann/deleted",
                 "/Volumes/HERE/lib", "/Volumes/GONE/lib", "E:\\lib"]
        with self.mounts(mounted), mock.patch.object(os.path, "exists", lambda path: path in there):
            if hostos.is_windows():    # drive letters; a path in another system's form is never deleted
                self.assertEqual([False, True, True], [hostos.volume_unreachable(path) for path in (
                    "D:\\lib", "E:\\lib", "/Volumes/GONE/lib")])
                return
            self.assertEqual([False, True, False, True, False, True, False, False, True, True],
                             [hostos.volume_unreachable(path) for path in paths],
                             "(a missing folder on a mounted drive is deleted, on a drive not mounted it is not "
                             "connected: /run/media, /media, /mnt, /Volumes; a Windows path cannot be checked "
                             "here, so it is never deleted; a folder anywhere else is deleted)")

    def test_cl36_a_deleted_location_on_a_drive_mounted_at_any_depth_is_gone(self):
        if hostos.is_windows():    # where Linux mounts a drive; Windows has drive letters
            return
        mounted = {"/mnt/nas/projects", "/media/ann/box/data", "/mnt"}
        paths = ["/mnt/nas/projects/refs", "/media/ann/gone/refs", "/media/ann/box/data/a/b", "/mnt/refs"]
        with self.mounts(mounted):
            self.assertEqual([False, True, False, False], [hostos.volume_unreachable(path) for path in paths],
                             "(a mount point anywhere between the folder and the root that holds drives "
                             "means the drive is connected, so the missing folder is deleted)")

    def test_cl47_a_location_on_a_configured_share_that_is_not_mounted_is_kept(self):
        if hostos.is_windows():    # Linux's own lists; Windows has drive letters
            return
        prefs, link = self.prefs(), self.at("nas")
        os.symlink("/srv/my nas", link)
        share, behind = "/srv/my nas/refs", hostos.canonical_path_key(os.path.join(link, "refs"))
        paths = [share, behind, "/net/farm/refs", "/srv/other/refs"]
        for path in paths:
            self.assertTrue(locations.register(prefs, path))
        self.assertTrue(locations.set_favourites(prefs, {share + "/a.png": True}))
        configured = "# the farm\nnas:/refs /srv/my\\040nas nfs noauto 0 0\n/swap.img none swap sw 0 0\n"
        for mounted, kept in (((), paths[:3]), (("/srv/my nas", "/net/farm"), [])):
            with self.mounts(mounted, configured, automounted=("/net",)):
                found = check_library.survey(self.dir, prefs)
                self.assertEqual((kept, [path for path in paths if path not in kept]), (
                    [path for path in paths if path in found["locations_unreachable"]],
                    [path for path in paths if path in found["locations_gone"]]), "mounted: %s" % (mounted,))
                if not mounted:
                    check_library.fix_safe(self.dir, prefs, found, USER)
                    self.assertTrue(set(kept) <= set(locations.registered_paths(prefs)))
                    self.assertTrue(locations.register(prefs, paths[3]))    # gone both times

    def test_cl15_the_users_and_amazes_own_kept_files_are_never_leftovers_or_unknown(self):
        usd = ["materials/Brick__A1/A1.usd", "materials/Brick__A1/A1.usd.textures/obj/c/p.1.exr"]
        linux = [".directory", "materials/.nfs00000001", "materials/.fuse_hidden0001",    # Linux's own
                 ".Trash-1000/files/old.png", "lost+found/found"]
        for path in usd + linux:
            put(self.dir, path, b"written by the USD ROP")
        found = check_library.survey(self.dir)
        flagged = set(found["leftovers"]) | set(found["unknown"]) | set(found["orphans"])
        self.assertEqual([], sorted(path for path in flagged if path.startswith(
            (".directory", "materials/.nfs", "materials/.fuse_hidden", ".Trash-1000", "lost+found"))),
            "a file or folder Linux itself keeps in a library was reported")
        for kept in usd + ["import/yarn.lock", "materials/Brick__A1/comments/%s.png" % ("a" * 32),
                           "files/comments/%s.png" % ("b" * 32),
                     "materials/Brick__A1/versions/A1_1.mat",
                     "materials/Brick__A1/versions/versions.json"] + FOLDER_ICONS:
            self.assertNotIn(kept, flagged)
        named = {"materials": ("materials/comments/old shot.png", MATERIALS, "A1"),    # a 2.0 place
                 "nodes": ("nodes/comments/%s.png" % ("c" * 32), NODES, "deleted"),
                 "files": ("files/comments/old shot.png", library_files.FILES, "loc/plate.exr")}
        for relative, _database, _ident in named.values():
            put(self.dir, relative, b"pasted before the conversion")
        offered = {"materials/comments", "nodes/comments", "files/comments/old shot.png"}
        self.assertLessEqual(offered, set(check_library.survey(self.dir)["unknown"]),
                             "a picture no comment names is still offered")
        for relative, database, ident in named.values():
            document = {} if database == library_files.FILES else guard.Guard(self.dir).read(database).document
            put(self.dir, database, dict(document, comments={ident: {"items": [
                {"t": "text", "text": "see"}, {"t": "image", "src": relative}]}}))
        found = check_library.survey(self.dir)
        self.assertEqual(set(), offered & set(found["unknown"]), "a picture a comment names was offered")
        self.assertIn("materials/notes.txt", found["unknown"])

    def test_cl16_code_and_colors_rows_are_never_checked_or_changed(self):
        found = check_library.survey(self.dir)
        self.assertNotIn(CODE, found["missing_files"])
        before = pathlib.Path(self.at(CODE)).read_bytes()
        self.fix_all(named=True)
        self.assertEqual(before, pathlib.Path(self.at(CODE)).read_bytes())


class WhatTheReportSaysTest(_Library):

    def test_cl20_the_report_gives_each_databases_trouble_and_a_shrunk_one(self):
        put(self.dir, NODES, b"{ not a database")
        put(self.dir, "%s/%s.2026-11-01_090000.bak" % (guard.BACKUP_DIR, MATERIALS),
            {"assets": {"B%d" % n: {"name": "b"} for n in range(10)}})
        lines = check_library.report_lines(check_library.survey(self.dir))
        self.assertTrue(any(line.startswith(check_library.messages.CHECK_DATABASE_CORRUPT % "Nodes")
                            for line in lines), lines)
        self.assertIn(check_library.messages.CHECK_DATABASE_SHRUNK % ("Materials", 3, 10), lines)

    def test_cl21_the_report_names_each_kind_of_finding_and_what_the_trash_holds(self):
        prefs, said = self.prefs(), check_library.messages
        gone, kept = self.at("import", "shots"), self.at("import")
        os.makedirs(gone)
        for path in (gone, kept):
            self.assertTrue(locations.register(prefs, path))
        self.assertTrue(locations.set_favourites(prefs, {os.path.join(kept, "lost.png"): True}))
        shutil.rmtree(gone)
        put(self.dir, "%s/2026-11-20/materials/old.png" % guard.TRASH_DIR, b"trashed")
        os.remove(self.at("materials", "Brick__A1", "A1.json"))
        os.remove(self.at("materials", "Loose__A3", "A3.mat"))
        found = check_library.survey(self.dir, prefs)
        lines = check_library.report_lines(found)
        missing = [path for path in locations.registered_paths(prefs) if not os.path.isdir(path)]
        for line in (said.CHECK_ROWS_WITHOUT_FILES % ("Gone", "Materials", "has"),
                     said.CHECK_ROWS_WITHOUT_NETWORK % ("Loose", "Materials", "has"),
                     said.CHECK_ROWS_WITHOUT_RECORD % ("Brick", "Materials", "has"),
                     said.CHECK_NO_CATEGORY % "1 material",
                     said.CHECK_UNLISTED_FOLDERS % ("3 asset folders", 1),
                     said.CHECK_LEFTOVERS_FOUND % "2 files", said.CHECK_CONFLICTS_KEPT % "1 copy",
                     said.CHECK_LOCATIONS_GONE % missing[0],
                     said.CHECK_FAVORITES_GONE % "1 favorite"):
            self.assertIn(line, lines)
        self.assertIn(said.CHECK_UNKNOWN_FOUND % "stuff and materials/notes.txt", lines)
        self.assertEqual(said.CHECK_TRASH_HOLDS % ("1 file", "7 bytes", "2026-12-21"),
                         check_library.trash_line(self.dir))

    def test_cl22_fix_all_recovers_each_folder_from_its_record_or_as_recovered(self):
        self.assertEqual(2, self.fix_all(named=True)["recovered"])
        rows, named = self.rows(), self.named()
        self.assertEqual(("Found", [WOOD[0]], ["Wood, Oak"]),
                         (rows["U1"]["name"], rows["U1"]["categories"], named["U1"]))
        self.assertEqual(("Recovered U2", ["Recovered"]), (rows["U2"]["name"], named["U2"]))
        self.assertTrue(os.path.exists(self.at("materials", "Bare__U2", "U2.mat")), "it was trashed")
        put(self.dir, "nodes/Lost__N7/N7.mat", b"nodes")    # the one folder Recover can list, with no record
        houdini = Houdini()
        with mock.patch.object(check_dialog, "hou", houdini):
            check_dialog.show(self.dir)
        self.assertIn(check_library.messages.BUTTON_FIX_SAFE, houdini.asked[0][1], "no Fix Safe")

    def test_cl48_a_node_setup_listed_without_a_record_gets_the_context_cop(self):
        put(self.dir, "nodes/Lost__N7/N7.mat", b"nodes")
        self.fix_all(named=False)
        self.assertEqual("Cop", self.rows(NODES)["N7"].get("renderer"), "Recover")
        self.assertNotIn("renderer", self.rows()["U2"], "a material's renderer was made up")
        put(self.dir, NODES, b"{ not a database")
        check_library.rebuild(self.dir, NODES, USER)
        self.assertEqual("Cop", self.rows(NODES)["N7"].get("renderer"), "a rebuild")

    def test_cl23_a_sync_copy_is_a_leftover_only_when_it_matches_and_a_scratch_once_old(self):
        put(self.dir, "materials/Loose__A3/A3.png.y2" + guard.SCRATCH, b"a live write")
        found = check_library.survey(self.dir)
        self.assertIn("materials/Brick__A1/A1 2.png", found["leftovers"])
        self.assertIn(("materials/Brick__A1/A1 2.mat", "differs"), found["conflicts"])
        self.assertEqual(1, sum(1 for path in found["leftovers"] if path.endswith(guard.SCRATCH)))

    def test_cl24_a_version_its_list_does_not_name_is_put_back_and_any_other_file_reported(self):
        folder, stamp = self.at("materials", "Brick__A1", "versions"), time.time() - 86400
        os.utime(os.path.join(folder, "A1_9.mat"), (stamp, stamp))
        found = check_library.survey(self.dir)
        self.assertEqual(["materials/Brick__A1/versions/A1_8.png"], found["orphans"])
        check_library.fix_safe(self.dir, None, found, USER)
        dated = time.strftime(versions.DATE, time.localtime(stamp))    # no name: Version 9
        self.assertEqual([{"n": 1}, {"n": 9, "date": dated}], versions.ledger_in(
            os.path.join(folder, library_files.LEDGER))["versions"])
        self.assertEqual(found["orphans"], check_library.survey(self.dir)["orphans"])

    def test_cl25_uncategorized_fills_rows_without_a_category_and_their_records(self):
        self.assertEqual([1], list(check_library.uncategorized(self.dir, USER)))
        key, = self.rows()["A3"]["categories"]
        found = asset_record.read(self.at("materials", "Loose__A3", "A3.json"))
        self.assertEqual((["Uncategorized"], [key], {key: "Uncategorized"}), (
            self.named()["A3"], found[asset_record.METADATA]["categories"],
            found[asset_record.NAMES]))

    def test_cl31_a_restore_or_a_rebuild_keeps_each_asset_in_its_records_category(self):
        put(self.dir, "materials/Steel__A4/A4.mat", b"nodes")    # saved after the backup, in Metal
        put(self.dir, "materials/Steel__A4/A4.json", record("Steel", METAL))
        put(self.dir, "materials/Hinge__A5/A5.mat", b"nodes")    # in a Rigs that was deleted
        put(self.dir, "materials/Hinge__A5/A5.json", record("Hinge", ("c-rigs-deleted", "Rigs")))
        put(self.dir, "%s/%s.2026-11-01_090000.bak" % (guard.BACKUP_DIR, MATERIALS),
            {"assets": {"A1": {"name": "Brick", "categories": [WALLS[0]]}},
             "categories": listed(WALLS, RIGS)})
        check_library.restore(self.dir, MATERIALS, "%s.2026-11-01_090000.bak" % MATERIALS, USER)
        self.assertEqual({"A1": ["Walls"], "A3": [], "U1": ["Wood, Oak"], "A4": ["Metal"],
                          "A5": ["Recovered"]}, self.named(), "joined the other Rigs by its name")
        put(self.dir, MATERIALS, b"{ not a database")
        check_library.rebuild(self.dir, MATERIALS, USER)
        self.assertEqual({"A1": ["Walls"], "A3": [], "U1": ["Wood, Oak"], "A4": ["Metal"],
                          "A5": ["Rigs"], "U2": ["Recovered"]}, self.named())

    def test_cl32_a_row_whose_category_is_not_listed_counts_as_none_and_fix_files_it(self):
        document = guard.Guard(self.dir).read(MATERIALS).document
        document["assets"]["A1"]["categories"] = ["c-gone"]    # its category is not in the list
        put(self.dir, MATERIALS, document)
        self.assertEqual([("A1", "Brick"), ("A3", "Loose")],
                         check_library.survey(self.dir)["no_category"][MATERIALS])
        check_library.fix_light(self.dir, USER)
        key, = self.rows()["A1"]["categories"]
        self.assertEqual((["Uncategorized"], ["Uncategorized"], {key: "Uncategorized"}), (
            self.named()["A1"], self.named()["A3"], asset_record.read(self.at(
                "materials", "Brick__A1", "A1.json"))[asset_record.NAMES]))

    def test_cl33_a_favorite_on_a_drive_not_connected_is_kept(self):
        prefs = self.prefs()
        stub = hostos.canonical_path_key(self.at("stub"))    # the folder an unmounted drive leaves
        os.makedirs(stub)
        star = os.path.join(stub, "a.png")
        self.assertTrue(locations.register(prefs, stub))
        self.assertTrue(locations.set_favourites(prefs, {star: True}))
        with mock.patch.object(check_library.hostos, "volume_unreachable",
                               lambda path: path.startswith(stub)):
            self.assertEqual([], check_library.survey(self.dir, prefs)["favorites_gone"])
            check_library.drop_favorites(prefs, {"favorites_gone": [star]}, [("favorite", star)])
        self.assertTrue(locations.is_favourite(prefs, star), "the favorite was removed")

    def test_cl34_a_location_set_aside_keeps_its_name_and_colour(self):
        prefs = self.prefs()
        folder = hostos.canonical_path_key(self.at("import", "shots"))
        os.makedirs(folder)
        self.assertTrue(locations.register(prefs, folder))
        for field, value in (("name", "Shots"), ("color", "red")):
            self.assertTrue(locations.set_field(prefs, folder, field, value))
        shutil.rmtree(folder)
        check_library.fix_safe(self.dir, prefs, check_library.survey(self.dir, prefs), USER)
        self.assertEqual([], locations.registered_paths(prefs))
        os.makedirs(folder)
        self.assertTrue(locations.register(prefs, folder))
        self.assertEqual({"registered": True, "name": "Shots", "color": "red"},
                         locations.record(prefs, folder))

    def test_cl35_an_asset_folder_is_its_assets_whatever_its_name_holds(self):
        document = guard.Guard(self.dir).read(MATERIALS).document
        names = {"D1": "sky.capturing.test", "D2": "x.Rendering.y", "D3": "._mac",
                 "D4": library_files.SCRATCH_PREFIX}
        old = time.time() - 2 * check_library.SCRATCH_MIN_AGE
        for asset_id, name in names.items():
            document["assets"][asset_id] = {"name": name, "categories": [WALLS[0]]}
            folder = "materials/%s__%s" % (name, asset_id)
            put(self.dir, "%s/%s.mat" % (folder, asset_id), b"nodes")
            put(self.dir, "%s/%s.json" % (folder, asset_id), record(name, WALLS))
            os.utime(self.at(*folder.split("/")), (old, old))
        put(self.dir, MATERIALS, document)
        found = check_library.survey(self.dir)
        self.assertEqual([("A2", "Gone")], found["missing_files"][MATERIALS])
        self.assertFalse([path for path in found["leftovers"] if path.split("__")[-1] in names])
        self.fix_all(named=False)
        for asset_id, name in names.items():
            self.assertTrue(os.path.exists(self.at(
                "materials", "%s__%s" % (name, asset_id), asset_id + ".mat")), name + " was trashed")

    def test_cl37_a_row_with_two_folders_has_its_files_when_either_holds_its_network(self):
        document = guard.Guard(self.dir).read(MATERIALS).document
        document["assets"]["D1"] = {"name": "Oak Dark", "categories": [WALLS[0]]}
        put(self.dir, MATERIALS, document)
        put(self.dir, "materials/Oak Dark__D1/D1.mat", b"nodes")    # renamed on one computer
        put(self.dir, "materials/Oak Dark__D1/D1.json", record("Oak Dark", WALLS))
        put(self.dir, "materials/Oak__D1/D1.png", b"a picture another computer wrote")
        for folder in ("Gone__A2", "Was__A2"):    # a row with no network in either folder
            put(self.dir, "materials/%s/A2.png" % folder, b"picture")
        self.assertEqual([("A2", "Gone")], check_library.survey(self.dir)["missing_files"][MATERIALS])
        self.fix_all(named=True)
        self.assertIn("D1", self.rows())
        self.assertNotIn("A2", self.rows())
        self.assertEqual(["Oak Dark__D1", "Oak__D1"], sorted(
            name for name in os.listdir(self.at("materials")) if name.endswith(("__D1", "__A2"))))

    def test_cl49_removing_a_row_removes_its_record_of_a_missing_usd_file(self):
        document = guard.Guard(self.dir).read(MATERIALS).document
        self.assertIn("A2", document["assets"], "premise: a row with no files")
        entry = {"why": "no surface", "needs": "", "again": False}
        put(self.dir, MATERIALS, dict(document, no_usd={"A2": entry, "A1": entry}))
        self.fix_all(named=True)
        after = guard.Guard(self.dir).read(MATERIALS).document
        self.assertEqual((False, False, True), (
            "A2" in after["assets"], "A2" in after["no_usd"], "A1" in after["no_usd"]))

    def test_cl28_the_audit_tool_lists_what_does_not_belong_by_kind_and_changes_nothing(self):
        def whole():    # scratch files and backups too
            return {path: path.read_bytes() for path in pathlib.Path(self.dir).rglob("*")
                    if path.is_file()}

        before = whole()
        done = subprocess.run([test_support.plain_python(), "-I", AUDIT, self.dir],
                              capture_output=True, text=True, timeout=60)    # -I: no Amaze, no hou
        self.assertEqual(0, done.returncode, done.stderr)
        listed = {tuple(line.split(None, 1)) for line in done.stdout.splitlines()
                  if line.startswith("    ")}
        self.assertLessEqual({("unknown", "materials/notes.txt"), ("unknown", "stuff/"),
                              ("duplicate", "materials/Brick__A1/A1 2.png"),
                              ("scratch", "materials/Brick__A1/A1.mat.x1" + guard.SCRATCH)},
                             listed, done.stdout)
        self.assertEqual(before, whole())

    def test_cl29_a_folder_holding_only_scratch_or_nothing_is_a_leftover(self):
        spent = {"materials/Half__S1": ("S1.mat.x1", "textures/brick.png.x2"),
                 "nodes/Half__S2": ("S2.json.x3",), "materials/Bare__S3": ()}
        for folder, names in spent.items():
            os.makedirs(self.at(*folder.split("/")), exist_ok=True)
            for name in names:
                put(self.dir, "%s/%s%s" % (folder, name, guard.SCRATCH), b"a save cut off")
            old = time.time() - 2 * check_library.SCRATCH_MIN_AGE
            for here, _folders, files in os.walk(self.at(*folder.split("/")), topdown=False):
                for path in [os.path.join(here, name) for name in files] + [here]:
                    os.utime(path, (old, old))
        live = put(self.dir, "materials/Live__S4/S4.mat.x4" + guard.SCRATCH, b"another first save")
        self.fix_all(named=False)
        rows = set(self.rows()) | set(self.rows(NODES))
        self.assertFalse({"S1", "S2", "S3", "S4"} & rows, "a folder holding no asset became a row")
        for folder in spent:
            self.assertFalse(os.path.exists(self.at(*folder.split("/"))), folder + " stayed")
        trashed = pathlib.Path(self.at(guard.TRASH_DIR)).glob("*/materials/Half__S1/textures/*")
        self.assertTrue(list(trashed), "the folder did not go to the trash whole")
        self.assertTrue(os.path.exists(live), "a scratch younger than an hour was trashed")
        put(self.dir, MATERIALS, b"{ not a database")
        check_library.rebuild(self.dir, MATERIALS, USER)
        self.assertNotIn("S4", self.rows(), "a rebuild made a row of a folder holding no asset")


    def test_cl30_the_check_row_offers_fix_for_light_findings_and_repair_for_the_rest(self):
        light = tempfile.mkdtemp(prefix="amaze_check_light_")
        self.addCleanup(shutil.rmtree, light, True)
        put(light, guard.MASTER, {"policy": {"library": {"version": library_policy.LIBRARY_VERSION}},
                                  "users": {USER: {"name": test_support.FIXTURE_USER_NAME}},
                                  guard.MANIFEST: {MATERIALS: {"created": "x", "by": ""}}})
        put(light, MATERIALS, {"assets": {"A1": {"name": "Brick"}}})    # no category, its one finding
        put(light, "materials/Brick__A1/A1.mat", b"nodes")
        put(light, "materials/Brick__A1/A1.json", record("Brick"))
        prefs = Prefs(dir=light, library_user=USER)
        shown = check_library.summary(check_library.survey(light, prefs))
        self.assertTrue(shown["lines"], "premise: the check found the row with no category")
        self.assertEqual((check_library.UNCHECKED, check_library.FIX),
                         (shown["state"], shown["button"]), "a light finding was not offered Fix")
        check_library.fix_light(light, USER)
        shown = check_library.summary(check_library.survey(light, prefs))
        self.assertEqual((check_library.CLEAN, check_library.CHECK, []),
                         (shown["state"], shown["button"], shown["lines"]), "Fix left a finding")
        shown = check_library.summary(check_library.survey(light))    # no preferences: no File section
        self.assertEqual((check_library.UNCHECKED, check_library.CHECK, []),
                         (shown["state"], shown["button"], shown["lines"]), "a part went unchecked")
        put(light, "materials/Brick__A1/A1 2.mat", b"other nodes")    # a sync copy that differs: kept
        shown = check_library.summary(check_library.survey(light, prefs))
        self.assertEqual((check_library.UNCHECKED, check_library.CHECK, [messages.CHECK_CONFLICTS_KEPT % "1 copy"]),
                         (shown["state"], shown["button"], shown["lines"]), "no fix puts it right")
        os.makedirs(os.path.join(light, "import"))
        self.assertTrue(locations.register(prefs, os.path.join(light, "import")))
        self.assertTrue(locations.set_favourites(prefs, {os.path.join(light, "import", "gone.png"): True}))
        shown = check_library.summary(check_library.survey(light, prefs))
        self.assertEqual((check_library.FOUND, check_library.REPAIR,
                          [messages.CHECK_CONFLICTS_KEPT % "1 copy",
                           messages.CHECK_FAVORITES_GONE % "1 favorite"]),
                         (shown["state"], shown["button"], shown["lines"]),
                         "Fix All can remove the favorite once it is named")
        found = check_library.survey(self.dir, self.prefs())
        shown = check_library.summary(found)
        self.assertEqual((check_library.FOUND, check_library.REPAIR, check_library.report_lines(found)),
                         (shown["state"], shown["button"], shown["lines"]))


@unittest.skipUnless(HOUDINI, "Houdini is not loaded")
class InThePaneTest(unittest.TestCase):
    """Repair as a pane on a fixture library offers it, and what the pane shows after a fix."""

    def setUp(self):
        self.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
        self.pane = test_support.fixture_pane(self)

    def answering(self, *answers):
        """`hou.ui` answering each message with the next of `answers`; the buttons asked, kept."""
        self.asked, left = [], list(answers)

        def message(text, buttons=("OK",), **_how):
            self.asked.append(tuple(buttons))
            return left.pop(0) if left else len(buttons) - 1
        return mock.patch.object(hou, "ui", types.SimpleNamespace(displayMessage=message),
                                 create=True)

    def test_cl26_a_corrupt_materials_or_nodes_database_is_offered_repair_at_open_or_switch(self):
        other = test_support.seeded_library(self)
        users.create(types.SimpleNamespace(dir=other, library_user=""), "Sage", library=other)
        library_db.release(types.SimpleNamespace(dir=other))
        kept = guard.Guard(other).read(MATERIALS).document
        put(other, "%s/%s.2026-11-01_090000.bak" % (guard.BACKUP_DIR, MATERIALS), kept)
        put(other, MATERIALS, b"{ not a database")
        with self.answering(0, 0):    # Repair, then Restore Backup
            self.assertTrue(test_support.apply_library(self, types.SimpleNamespace(
                pane=self.pane), other, user="Sage"), "the switch did not open it")
        self.assertEqual([messages.BUTTONS_REPAIR_OR_CANCEL, messages.BUTTONS_RESTORE_OR_REBUILD],
                         self.asked)
        self.assertEqual(set(kept["assets"]), test_support.asset_ids(self.pane.material_model))
        put(other, MATERIALS, b"{ not a database")    # the restore's undo copy is the newest file
        houdini = Houdini(0)    # Restore Backup
        with mock.patch.object(check_dialog, "hou", houdini):
            check_dialog.repair_failed(other, lambda: self.pane.prefs.library_user)
        self.assertEqual((1, guard.FINE), (len(houdini.asked), guard.Guard(other).read(
            MATERIALS).verdict), "the backup offered does not read: %s" % houdini.asked[-1][0])
        put(other, NODES, b"{ not a database")
        opening = type(self.pane)(type(self.pane.ui)())    # a second pane, opening at start
        self.addCleanup(test_support.dispose_panel, opening)
        self.addCleanup(test_support.stop_panel_workers, types.SimpleNamespace(pane=opening))
        with self.answering(0, 0):    # Repair, then Rebuild: no backup
            opening.library.start()
            self.assertEqual((None, None), tuple(getattr(opening, name, "absent") for name in (
                "gradient_model", "gradient_categories_model")), "the pane with no library yet lacks one")
            test_support.pump_until(lambda: opening.library.serves(other), 5)
        self.assertEqual([messages.BUTTONS_REPAIR_OR_CANCEL, messages.BUTTONS_REBUILD_ONLY],
                         self.asked)    # the library opens without its Nodes either way
        self.assertNotEqual(guard.CORRUPT, guard.Guard(other).read(NODES).verdict)

    def test_cl27_after_a_fix_the_pane_shows_the_library_as_it_is_now(self):
        from amaze.dialogs import prefs_window
        model, shown = self.pane.material_model, prefs_window.AmazePrefsState(
            self.pane.prefs, pane=self.pane)
        self.assertNotEqual(-1, model.find_asset_row_by_id("-1"), "premise: a row with no files")
        shown.checkOrRepair()    # Check
        with self.answering(0, 0):    # Repair runs Fix All, which removes the row it names
            shown.checkOrRepair()
        self.assertEqual(-1, model.find_asset_row_by_id("-1"), "the pane shows a removed row")
        self.assertEqual([], [asset.name for asset in model.assets if not asset.categories])
        other = tempfile.mkdtemp(prefix="amaze_check_")
        self.addCleanup(shutil.rmtree, other, True)
        lay_out(other)
        put(other, NODES, b"{ not a database")    # Fix Safe lists Materials, then Nodes refuses
        houdini, changed = Houdini(1), mock.Mock()    # Fix Safe
        with mock.patch.object(check_dialog, "hou", houdini):
            fixed = check_dialog.show(other, Prefs(dir=other, library_user=USER), changed)
        closing = houdini.asked[-1][0].split("\n")
        self.assertIn("U1", guard.Guard(other).read(MATERIALS).document["assets"], "premise")
        self.assertEqual((True, messages.FIXED_RECOVERED % "2 assets", messages.FIX_REST_REFUSED
                          % (messages.CHECK_DATABASE_CORRUPT % "Nodes").rstrip(".")),
                         (fixed, closing[0], closing[-1]), "a section written before a refusal")
        changed.assert_called_once_with()

if __name__ == "__main__":
    unittest.main()
