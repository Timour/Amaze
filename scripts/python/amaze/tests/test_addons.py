"""Add-ons: one test per requirement in docs/requirements/add-ons.md."""

import contextlib
import json
import os
import shutil
import tempfile
import unittest
import zipfile
from unittest import mock

from amaze import messages
from amaze.actions import addons as addon_actions
from amaze.core import addons, guard, packages, updater
from amaze.tests import faults, test_support

HOUDINI = (22, 0, 466)
REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), *[os.pardir] * 4))


def _node(label, kind, group=None):
    node = {"label": label, "type": "Sop/example::%s" % kind, "file": "otls/%s.hda" % kind,
            "addon_icon": "icons/one.svg", "short_description": "Does one thing.",
            "description": ""}
    return dict(node, group=group) if group else node


class _AddOns(unittest.TestCase):
    """An Amaze install holding one other add-on and its own files."""

    def setUp(self):
        self.dir = tempfile.mkdtemp(prefix="amaze_addons_")
        self.addCleanup(shutil.rmtree, self.dir, True)
        self.amaze = os.path.join(self.dir, "Amaze")
        test_support.put(self.amaze, "scripts/python/amaze/__init__.py", "# Amaze itself")
        test_support.put(self.amaze, "addons/other/otls/other.hda", "another add-on")
        test_support.put(self.amaze, "addons/other.json", "{}")

    def package(self, version="1.2.3", name="Example") -> str:
        """An add-on package of three nodes, One and Two grouped as Pair; its file's path."""
        nodes = [_node("One", "one", "Pair"), _node("Two", "two", "Pair"), _node("Three", "three")]
        root = os.path.join(self.dir, "source", version)
        files = ["icons/one.svg"] + [node["file"] for node in nodes]
        for member in files:
            test_support.put(root, member, "%s of %s" % (member, version))
        made = {"name": name, "folder": "example", "version": version, "license": "Indie",
                "houdini": "22.0.466", "houdini_min": "22.0", "changelog": "-", "nodes": nodes}
        store = os.path.join(self.dir, "store", version)
        os.makedirs(store, exist_ok=True)
        return addons.write(store, made, root, files)

    def rewritten(self, path, change=None, extra=None) -> str:
        """A copy of a package whose manifest `change` alters, with `extra` members added."""
        copy = tempfile.mkstemp(".amazepkg", dir=os.path.dirname(path))[1]
        with zipfile.ZipFile(path) as source, zipfile.ZipFile(copy, "w") as target:
            manifest = json.loads(source.read(packages.MANIFEST))
            (change or (lambda m: None))(manifest)
            target.writestr(packages.MANIFEST, json.dumps(manifest))
            for name in source.namelist():
                if name != packages.MANIFEST:
                    target.writestr(name, source.read(name))
            for name, data in (extra or {}).items():
                target.writestr(name, data)
        return copy

    def install(self, path, running=HOUDINI, disk=None) -> dict:
        return addons.install(path, self.amaze, running, disk=disk)[0]

    def state(self) -> dict:
        return test_support.library_state(self.dir)

    def hda(self, kind, off=False) -> str:
        return os.path.join(self.amaze, addons.ROOT, "example", *(["off"] if off else []),
                            "otls", "%s.hda" % kind)


class AddOnTest(_AddOns):

    def test_ao01_an_install_update_or_switch_writes_only_its_own_add_on(self):
        def outside():
            return {name: data for name, data in self.state().items()
                    if not name.startswith(("Amaze/addons/example", "source/", "store/"))}

        before = outside()
        pair = addons.rows(self.install(self.package()))[0]
        self.install(self.package("1.3.0"))
        addons.set_on(self.amaze, "example", pair, False)
        addons.set_on(self.amaze, "example", pair, True)
        self.assertEqual(before, outside(), "an add-on wrote or removed a file outside its own")
        escaping = self.rewritten(self.package("1.4.0"), lambda m: m["files"].append("../x.hda"),
                                  {"../x.hda": "escaped"})
        with self.assertRaises(packages.PackageError):
            self.install(escaping)
        self.assertEqual(before, outside(), "a member path left the add-on's folder")
        self.assertEqual("1.3.0", addons.installed(self.amaze, "example")["version"])

    def test_ao10_an_update_that_fails_changes_nothing_or_is_finished_by_the_next_one(self):
        old, new = self.package("1.0.0"), self.package("2.0.0")
        counting = faults.FaultDisk()
        self.install(old)
        self.install(new, disk=counting)
        for step in range(1, counting.steps + 1):
            with self.subTest(crash_at=step):
                self.install(old)
                with self.assertRaises(faults.Cut):
                    self.install(new, disk=faults.FaultDisk(cut_at=step))
                self.assertEqual("1.0.0", addons.installed(self.amaze, "example")["version"])
                self.install(new)
                self.assertEqual("2.0.0", addons.installed(self.amaze, "example")["version"])
                with open(self.hda("three"), encoding="utf-8") as handle:
                    self.assertEqual("otls/three.hda of 2.0.0", handle.read())
        for write in range(1, 7):    # a first install: four files, the package file and the manifest
            with self.subTest(disk_full_at=write):
                shutil.rmtree(os.path.join(self.amaze, addons.ROOT))
                with self.assertRaises(packages.PackageError):
                    self.install(old, disk=faults.FaultDisk(full_from=write))
                self.assertIsNone(addons.installed(self.amaze, "example"), "Update would not offer it again")
        self.install(old)
        before = self.state()
        with mock.patch.object(packages, "copy_member", side_effect=faults.Cut), \
                self.assertRaises(faults.Cut):    # while unpacking
            self.install(new)
        self.assertEqual(before, self.state())
        from amaze.helpers import hostos
        with self.subTest(cut="another Houdini installs into this Amaze"):
            shutil.rmtree(os.path.join(self.amaze, addons.ROOT, "example"), True)
            self.install(old)
            with hostos.file_lock(self.amaze) as held, \
                    mock.patch.object(hostos, "LOCK_TRIES", 1):
                self.assertTrue(held)
                with self.assertRaises(packages.PackageError) as refused:
                    self.install(new)
            self.assertEqual(messages.ADDON_INSTALL_RUNNING % "Example", str(refused.exception))
            self.assertEqual("1.0.0", addons.installed(self.amaze, "example")["version"])

    def test_ao26_an_update_touches_only_the_files_that_differ(self):
        icon = os.path.join(self.amaze, addons.ROOT, "example", "icons", "one.svg")
        self.install(self.package())
        test_support.put(os.path.dirname(icon), "one 2.svg", "a copy iCloud made")
        before = os.stat(icon).st_ino, os.stat(icon).st_mtime_ns
        self.install(self.package())
        self.assertEqual(before, (os.stat(icon).st_ino, os.stat(icon).st_mtime_ns))
        self.assertEqual(["one.svg"], os.listdir(os.path.dirname(icon)))
        self.assertEqual(["example", "example.json", "other", "other.json"],
                         sorted(os.listdir(os.path.join(self.amaze, addons.ROOT))))

    def test_ao11_a_package_that_cannot_install_whole_changes_nothing(self):
        self.install(self.package())
        newer = self.package("1.3.0")
        damaged = test_support.put(self.dir, "damaged.amazepkg", b"PK\x03\x04 not a zip")
        stored = self.rewritten(newer)
        with open(stored, "r+b") as handle:    # a member that does not read back whole
            handle.seek(handle.read().index(b"otls/three.hda of 1.3.0"))
            handle.write(b"X")
        cases = {
            "damaged zip": (damaged, HOUDINI),
            "damaged member": (stored, HOUDINI),
            "missing member": (self.rewritten(newer, lambda m: m["files"].append("otls/no.hda")),
                               HOUDINI),
            "unlisted member": (self.rewritten(newer, extra={"otls/extra.hda": "x"}), HOUDINI),
            "newer format": (self.rewritten(newer, lambda m: m.update(format=99)), HOUDINI),
            "wrong field": (self.rewritten(newer, lambda m: m.update(version=5)), HOUDINI),
            "no license": (self.rewritten(newer, lambda m: m.pop("license")), HOUDINI),
            "older Houdini": (newer, (21, 0, 0)),
        }
        for name, (path, running) in cases.items():
            with self.subTest(name):
                before = self.state()
                with self.assertRaises(packages.PackageError) as caught:
                    self.install(path, running)
                self.assertTrue(str(caught.exception))
                self.assertEqual(before, self.state(), "a refused package changed a file")
        with self.subTest("over the size cap"), \
                mock.patch.object(addons, "MAX_UNPACKED_BYTES", 10), \
                self.assertRaises(packages.PackageError):
            self.install(newer)
        self.assertEqual("1.2.3", addons.installed(self.amaze, "example")["version"])

    def test_ao12_a_package_never_replaces_an_add_on_of_another_name(self):
        self.install(self.package())
        intruder = self.package("9.0.0", name="Intruder")
        before = self.state()
        with self.assertRaises(packages.PackageError) as caught:
            self.install(intruder)
        self.assertEqual(messages.ADDON_FOLDER_TAKEN % ("Intruder", "example", "Example"),
                         str(caught.exception))
        self.assertEqual(before, self.state())

    def test_ao25_no_install_or_update_while_another_houdini_has_amaze_open(self):
        self.install(self.package())
        with open(self.package("2.0.0"), "rb") as handle:
            store = {"store/Example.amazepkg": handle.read()}
        test_support.serve(self, lambda url, headers: store[url])
        found, before, asked = [("Example", "2.0.0", "store/Example.amazepkg")], self.state(), []
        with mock.patch.object(updater, "open_elsewhere", lambda root: asked.append(root) or True):
            self.assertEqual(messages.ADDONS_AMAZE_OPEN_ELSEWHERE,
                             addon_actions.install(found, self.amaze))
        self.assertEqual(([self.amaze], before), (asked, self.state()))
        answers = iter((False, True))    # a Houdini that opens Amaze during the download
        with mock.patch.object(updater, "open_elsewhere", lambda _root: next(answers)):
            self.assertEqual(messages.ADDONS_AMAZE_OPEN_ELSEWHERE, addon_actions.install(found, self.amaze))
        self.assertEqual(before, self.state())
        self.assertEqual(messages.ADDONS_INSTALLED % "Example 2.0.0",
                         addon_actions.install(found, self.amaze), "that Houdini has quit")

    def test_ao20_check_offers_the_newer_ones_of_one_kind(self):
        index = {"files": [{"path": "%s/Example-%s.amazepkg" % (folder, version), "size": 1}
                           for folder, version in (("addons", "1.2.4"), ("addons", "1.10.0"),
                                                   ("addons", "1.11.0-beta"), ("addons", "1.2.9-beta"),
                                                   ("packages", "9.0.0"))]}
        asked = test_support.serve(self, lambda url, headers: index)
        releases, betas = addons.store_versions(), addons.store_versions(betas=True)
        self.assertEqual(["https://amazelib.com/store/index.json"], sorted(set(asked)))
        self.assertEqual(("1.10.0", "https://amazelib.com/store/addons/Example-1.10.0.amazepkg"),
                         releases["Example"])
        self.assertEqual("1.11.0-beta", betas["Example"][0])
        self.assertTrue(addons.wanted("1.9.0", "1.10.0"))
        self.assertFalse(addons.wanted("1.10.0", "1.10.0"))
        self.assertTrue(addons.wanted("1.12.0", "1.11.0-beta"), "the other kind is offered")
        self.install(self.package())

        def offered(version):
            url = "https://amazelib.com/store/addons/Example-%s.amazepkg" % version
            return [("Example", version, url)], messages.ADDONS_AVAILABLE % ("Example " + version)

        with mock.patch.object(updater, "install_root", lambda: self.amaze):
            self.assertEqual(offered("1.10.0"), addon_actions.check(False, self.amaze))
            self.assertEqual(offered("1.11.0-beta"), addon_actions.check(True, self.amaze))
            self.install(self.package("1.10.0"))
            self.assertEqual(([], messages.ADDONS_UP_TO_DATE), addon_actions.check(False, self.amaze))

    def test_ao21_update_names_each_one_installed_when_an_error_or_esc_stops_the_rest(self):
        import hou
        old = self.package()
        later = self.rewritten(self.package("9.0.0", name="Later"),
                               lambda m: m.update(folder="later", houdini_min="99.0"))
        refused = "Later 9.0.0 needs Houdini 99.0 or newer"
        store = {}
        for url, path in (("store/Example.amazepkg", self.package("1.3.0")),
                          ("store/Later.amazepkg", later)):
            with open(path, "rb") as handle:
                store[url] = handle.read()
        test_support.serve(self, lambda url, headers: store[url])
        found = [("Example", "1.3.0", "store/Example.amazepkg"),
                 ("Later", "9.0.0", "store/Later.amazepkg")]
        stops = {"an error": (store["store/Later.amazepkg"], refused),
                 "Esc": (hou.OperationInterrupted(), messages.ADDONS_REST_STOPPED)}
        for stopped_by, (answer, rest) in stops.items():
            with self.subTest(stopped_by=stopped_by):
                self.install(old)
                store["store/Later.amazepkg"] = answer
                self.assertEqual("%s %s" % (messages.ADDONS_INSTALLED % "Example 1.3.0", rest),
                                 addon_actions.install(found, self.amaze))
                self.assertEqual("1.3.0", addons.installed(self.amaze, "example")["version"])
                self.assertIsNone(addons.installed(self.amaze, "later"))
        store["store/Later.amazepkg"] = stops["an error"][0]
        self.assertEqual(refused, addon_actions.install(found[1:], self.amaze))
        self.install(old)
        held = test_support.put(os.path.dirname(self.hda("one")), "retired.hda", "of the old version")
        with mock.patch.object(guard.Disk, "remove", side_effect=PermissionError(13, "in use")):
            self.assertEqual(messages.ADDONS_INSTALLED % "Example 1.3.0" + messages.UPDATE_OLD_FILES_STAY % held,
                             addon_actions.install(found[:1], self.amaze))

    def test_ao22_off_moves_a_rows_files_and_an_update_keeps_it_off(self):
        pair = addons.rows(self.install(self.package()))[0]

        def places(off):
            """Whether each of Pair's two node files is in `off/`, or in the place Houdini loads."""
            return [os.path.isfile(self.hda(kind, off)) for kind in ("one", "two")]

        addons.set_on(self.amaze, "example", pair, False)
        self.assertEqual(([True, True], [False, False]), (places(True), places(False)))
        self.assertFalse(addons.is_on(self.amaze, "example", pair))
        self.install(self.package("1.3.0"))
        self.assertEqual(([True, True], [False, False]), (places(True), places(False)),
                         "the update turned Pair on")
        self.assertTrue(os.path.isfile(self.hda("three")), "the update turned Three off")
        addons.set_on(self.amaze, "example", pair, True)
        self.assertEqual(([False, False], [True, True]), (places(True), places(False)))

    def test_ao23_houdini_loads_each_add_on_once_through_its_package_file(self):
        self.install(self.package())
        with open(addons.package_file(self.amaze, "example"), encoding="utf-8") as handle:
            self.assertEqual({"hpath": ["$HOUDINI_PACKAGE_PATH/example"]}, json.load(handle))
        with open(os.path.join(REPO, "Amaze.json"), encoding="utf-8") as handle:
            template = json.load(handle)
        self.assertEqual(template["env"][0]["AMAZE"] + "/" + addons.ROOT,
                         template["package_path"])
        self.assertIs(True, template.get("load_package_once"))

    def test_ao24_one_row_per_group_and_an_unreadable_add_on_is_not_listed(self):
        manifest = self.install(self.package())
        self.assertEqual(["Pair", "Three"], [row["name"] for row in addons.rows(manifest)])
        test_support.put(self.amaze, "addons/other/package.json", "{not json")
        unlicensed = {key: value for key, value in manifest.items() if key != "license"}
        test_support.put(self.amaze, "addons/older/package.json", json.dumps(unlicensed))
        self.assertEqual(["example"], [folder for folder, _m in addons.installed_all(self.amaze)])


if __name__ == "__main__":
    unittest.main()
