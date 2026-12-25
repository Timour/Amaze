"""The gate scripts' slower cases, each a hook in a throwaway git repo. ▸p/gate-fixture-safety"""

import ast
import importlib.util
import json
import os
import subprocess
import unittest
from unittest import mock

from amaze.tests import impact_map
from amaze.tests import test_support  # importing it arms the sandbox
from amaze.tests.test_shell_gates import (
    GateFixture,
    PUSH_END,
    PUSH_GREEN_MSG,
    PUSH_RED_END,
    REPO,
    SYNC_END,
    SYNC_SHIPPED_MSG,
    _write)


class SyncInstallGateTest(GateFixture):
    """`sync-install.sh`'s slower cases; its checks on the real install stay in the default run."""

    def test_gt26_it_copies_and_runs_no_suite(self):
        """The push and `run-tests.sh` test the commit; a sync only copies it and checks the copy."""
        result = self.sync("crash")
        self.assertEqual(result.returncode, 0, self.both(result))
        self.assertIn(SYNC_SHIPPED_MSG, result.stdout)
        self.assertEqual(self.suite_calls(), [], "the sync ran the suite")
        lines = [line for line in result.stdout.splitlines() if line.strip()]
        self.assertEqual(lines[-1], SYNC_END,    # an exit status cannot tell a full run from an early `set -e` exit
                         "sync-install stopped early:\n%s" % result.stdout)
        for relative in (os.path.join("scripts", "python", "amaze", "widget.py"),
                         "OPmenu.xml",
                         os.path.join("toolbar", "Amaze.shelf")):    # the shelf file defines the hotkey
            self.assertTrue(
                os.path.isfile(os.path.join(self.install, relative)),
                "%s was not copied to the install" % relative)

    def test_gt27_a_scratch_destination_accepts_a_dirty_tree(self):
        """A sabotage is a dirty tree, so it gets a different DESTINATION rather than an exemption."""
        _write(os.path.join(self.repo, "scripts", "python", "amaze",
                            "stray.py"), "# sabotaged, never committed\n")
        scratch = self._scratch()

        result = self.sync("green", AMAZE_SCRATCH_INSTALL=scratch)

        self.assertEqual(result.returncode, 0, self.both(result))
        self.assertTrue(
            os.path.exists(os.path.join(scratch, "scripts", "python",
                                        "amaze", "stray.py")),
            "the dirty tree was not copied to the scratch install, so a "
            "sabotage would be tested on code that does not contain it")
        self.assertFalse(
            os.path.exists(os.path.join(self.install, "OPmenu.xml")),
            "the REAL install was written during a scratch sync - "
            "knowingly-broken code was copied to the folder a running Houdini "
            "reads")

    def test_gt01_a_populated_directory_is_not_treated_as_scratch(self):
        """Without the marker, a scratch destination holding somebody's files would be mirrored over."""
        scratch = self._scratch()
        _write(os.path.join(scratch, "someones_work.txt"), "do not lose me\n")

        result = self.sync("green", AMAZE_SCRATCH_INSTALL=scratch)

        self.assertEqual(result.returncode, 1, self.both(result))
        self.assertIn("not empty", self.both(result))
        self.assertTrue(
            os.path.exists(os.path.join(scratch, "someones_work.txt")),
            "it exited with an error and overwrote the directory anyway")

    def test_gt29_a_committed_change_ships_without_being_pushed(self):
        """Committed, not pushed: the runner syncs before it tests, so a push cannot be required."""
        _write(os.path.join(self.repo, "scripts", "python", "amaze",
                            "widget.py"), "# edited\n")
        self._git("add", "-A")
        self._git("commit", "-q", "-m", "an unpushed commit")
        self.assertNotEqual(
            self.base_sha, self._git("rev-parse", "HEAD"),
            "the fixture did not actually commit anything")

        result = self.sync("green")

        self.assertEqual(result.returncode, 0, self.both(result))
        self.assertIn(SYNC_SHIPPED_MSG, result.stdout)

    def test_gt30_it_sets_core_hooks_path_in_a_fresh_clone(self):
        """A fresh clone has no hook until the sync sets it; without that, no push is checked."""
        self.assertEqual(
            subprocess.run(("git", "-C", self.repo, "config", "--get",
                            "core.hooksPath"), capture_output=True, text=True,
                           env=self.git_env).returncode, 1,
            "the fixture already had a hooksPath")
        absent = os.path.join(self.tmp, "no-checks-here")    # a contributor's clone has none
        result = self.sync("green", AMAZE_PRIVATE_HOOKS=absent)
        self.assertEqual(result.returncode, 0, self.both(result))
        self.assertNotIn("wired the pre-push gate", result.stdout)
        self.assertEqual("", self._git("config", "--default", "", "--get", "core.hooksPath"),
                         "hooks that can only refuse were set in a clone without the checks")
        result = self.sync("green")
        self.assertIn("wired the pre-push gate", result.stdout)
        self.assertEqual(self._git("config", "--get", "core.hooksPath"),
                         "tools/git-hooks")
        self.assertNotIn("wired the pre-push gate", self.sync("green").stdout)


class PrePushGateTest(GateFixture):
    """`pre-push`'s slower cases; the process gate and failing-suite check run by default."""

    def test_gt36_green_suite_allows_the_push_and_prints_so(self):
        self._commit(os.path.join("scripts", "python", "amaze", "widget.py"))
        result = self.push("green")
        self.assertEqual(result.returncode, 0, self.both(result))
        self.assertIn("203 " + PUSH_GREEN_MSG, result.stdout)
        self.assertEqual(len(self.suite_calls()), 1,
                         "the suite ran %r times" % self.suite_calls())
        lines = [line for line in result.stdout.splitlines() if line.strip()]
        self.assertEqual(lines[-1], PUSH_END,
                         "pre-push stopped early:\n%s" % result.stdout)

    def test_gt37_a_suite_that_cannot_run_blocks_the_push(self):
        self._commit(os.path.join("scripts", "python", "amaze", "widget.py"))
        for mode, reason in (("crash", "unable to obtain a licence"), ("no_tests", "Ran 0 tests"),
                             ("silent", "no test ran"), ("leak", "LOG LEAK")):
            with self.subTest(mode=mode):
                result = self.push(mode)
                self.assertIn(reason, result.stderr, "the refusal does not say why")
                self.assertNotEqual(result.returncode, 0,
                                    "the push gate passed a %s suite:\n%s"
                                    % (mode, self.both(result)))
                self.assertNotIn(PUSH_END, result.stdout)
                self.assertIn("PUSH REFUSED", result.stderr)
                self.assertReachedEnd(result, PUSH_RED_END)

    def test_gt90_a_whole_run_whose_copy_to_the_install_fails_says_why(self):
        """The tests pass, so no failing test names the reason: it is what the sync printed."""
        self._commit(os.path.join("scripts", "python", "amaze", "widget.py"))
        result = self.push("green", AMAZE=self.repo)
        self.assertEqual(result.returncode, 1, self.both(result))
        self.assertIn("the tests passed and the run failed", result.stderr)
        self.assertIn("the install is this checkout", result.stderr)
        self.assertReachedEnd(result, PUSH_RED_END)

    def test_gt35_a_stale_amaze_skip_tests_does_not_skip_the_suite(self):
        """Exported and forgotten - set, but to a sha that is no longer HEAD, so the suite still runs."""
        self._commit(os.path.join("scripts", "python", "amaze", "widget.py"))
        result = self.push("red", AMAZE_SKIP_TESTS=self.base_sha)
        self.assertEqual(result.returncode, 1, self.both(result))
        self.assertEqual(len(self.suite_calls()), 1,
                         "a stale AMAZE_SKIP_TESTS disabled the gate")


WIDGET = "scripts/python/amaze/widget.py"
BRANDING = "scripts/python/amaze/branding.py"
SIZE = "test_widget.W.test_size"


class PrePushSelectionTest(GateFixture):
    """A push runs the tests its change reaches, else the whole suite. ▸p/suite-selects"""

    def _mapped(self):
        """A committed widget with two defs, and the map a green full run of it wrote."""
        _write(os.path.join(self.repo, *WIDGET.split("/")),
               "def size():\n    return 1\n\n\ndef label():\n    return 'a'\n")
        _write(os.path.join(self.repo, *BRANDING.split("/")), 'APP_VERSION = "1.0.0"\n')
        self._git("add", "-A")
        self._git("commit", "-q", "-m", "widget")
        self.base_sha = self._git("rev-parse", "HEAD")
        recorder = impact_map.Recorder(self.repo)
        recorder.tests = [SIZE, "test_widget.W.test_label", "test_other.O.test_x"]
        recorder.ran = {SIZE: {WIDGET: {"size"}}, "test_widget.W.test_label": {WIDGET: {"label"}}}
        files = impact_map.snapshot(self.repo, impact_map.repository_files(self.repo))
        with open(os.path.join(self.repo, ".git", "amaze-test-impact.json"), "w",
                  encoding="utf-8") as handle:
            json.dump(recorder.build(files, 3), handle)

    def _change(self, old, new, path=WIDGET):
        full = os.path.join(self.repo, *path.split("/"))
        with open(full, encoding="utf-8") as handle:
            text = handle.read()
        self.assertIn(old, text)
        _write(full, text.replace(old, new, 1))
        self._git("add", "-A")
        self._git("commit", "-q", "-m", "change " + path)

    def assertWhole(self, result, why):
        self.assertIn("running the suite (%s)" % why, result.stdout, self.both(result))
        self.assertEqual(["green"], [call.strip() for call in self.suite_calls()],
                         "the whole suite was not what ran")

    def _houdinis(self, *names):
        """Fake installs in the copied houdini-env.sh, committed by `_mapped`: never this machine's."""
        roots = [os.path.join(self.tmp, name) for name in names]
        with open(os.path.join(self.repo, "tools", "houdini-env.sh"), "a",
                  encoding="utf-8") as handle:
            handle.write("amaze_houdini_roots() { printf '%%s\\n' %s; }\n"
                         % " ".join("'%s'" % root for root in roots))
        return roots

    def test_gt38_a_push_runs_only_the_tests_its_change_reaches(self):
        self._mapped()
        self._change("return 1", "return 2")
        result = self.push("green")
        self.assertEqual(result.returncode, 0, self.both(result))
        self.assertIn("running the tests this push reaches", result.stdout)
        self.assertEqual(["green " + SIZE], self.suite_calls())
        self.assertFalse(os.path.exists(os.path.join(self.install, *WIDGET.split("/"))),
                         "a run of some tests updated the live install")
        self.assertIn(PUSH_END, result.stdout)

    def test_gt39_a_red_selection_blocks_the_push(self):
        self._mapped()
        self._change("return 1", "return 2")
        result = self.push("red")
        self.assertEqual(result.returncode, 1, self.both(result))
        self.assertIn("PUSH REFUSED", result.stderr)
        self.assertEqual(["red " + SIZE], self.suite_calls())

    def test_gt40_a_push_that_reaches_no_test_runs_none(self):
        self._mapped()
        self._commit(os.path.join("docs", "a.md"))
        result = self.push("green")
        self.assertEqual(result.returncode, 0, self.both(result))
        self.assertIn("reaches no test", result.stdout)
        self.assertEqual([], self.suite_calls())
        self.assertIn(PUSH_END, result.stdout)

    def test_gt42_a_new_minor_version_runs_the_whole_suite_on_one_houdini(self):
        """An older major installed beside it is not run: only the newest is tested."""
        self._houdinis("Houdini21", "Houdini22")
        self._mapped()
        self._change('"1.0.0"', '"1.1.0"', BRANDING)
        self.assertWhole(self.push("green"), "a new minor or major version")

    def test_gt43_a_new_major_version_runs_the_whole_suite_on_one_houdini(self):
        self._houdinis("Houdini21", "Houdini22")
        self._mapped()
        self._change('"1.0.0"', '"2.0.0"', BRANDING)
        self.assertWhole(self.push("green"), "a new minor or major version")

    def test_gt56_a_run_by_hand_on_every_houdini_fails_on_a_test_skipped_on_all(self):
        """The push no longer runs every Houdini; `run-tests.sh --all-versions` keeps the check."""
        self._houdinis("Houdini21", "Houdini22")
        self._mapped()
        script = os.path.join(self.repo, "tools", "run-tests.sh")
        result = subprocess.run(
            [test_support.bash(), script, "--all-versions"], capture_output=True, text=True,
            cwd=self.tmp,
            env=self._env("green", FAKE_SKIPPED='[["%s", "needs a GPU"]]' % SIZE))
        self.assertNotEqual(result.returncode, 0, self.both(result))
        self.assertIn("DEAD COVER", result.stdout + result.stderr)

    def test_gt87_run_tests_leaves_nothing_in_the_temp_folder(self):
        """Its scratch install and the skip reports go when it ends, with `--all-versions` too."""
        self._houdinis("Houdini21", "Houdini22")
        self._mapped()
        script = os.path.join(self.repo, "tools", "run-tests.sh")
        for args in ([], ["--all-versions"]):
            with self.subTest(args=args):
                temp = os.path.join(self.tmp, "temp folder" + "".join(args))
                os.makedirs(temp)
                result = subprocess.run([test_support.bash(), script] + args, capture_output=True, text=True,
                                        cwd=self.tmp, env=self._env("green", TMPDIR=temp))
                self.assertEqual(result.returncode, 0, self.both(result))
                self.assertEqual(os.listdir(temp), [], self.both(result))

    def test_gt51_a_whole_run_for_any_other_reason_tests_one_houdini(self):
        self._houdinis("Houdini21", "Houdini22")
        self._mapped()
        self._commit(os.path.join("scripts", "python", "amaze", "fresh.py"))
        self.assertWhole(self.push("green"), "the map cannot answer")

    def test_gt41_a_patch_runs_only_what_it_reaches(self):
        self._mapped()
        self._change('"1.0.0"', '"1.0.1"', BRANDING)
        result = self.push("green")
        self.assertEqual(result.returncode, 0, self.both(result))
        self.assertNotIn("running the suite", result.stdout)
        self.assertIn(PUSH_END, result.stdout)

    def test_gt44_a_change_the_map_cannot_answer_runs_the_whole_suite(self):
        self._mapped()
        self._commit(os.path.join("scripts", "python", "amaze", "fresh.py"))
        self.assertWhole(self.push("green"), "the map cannot answer")

    def test_gt45_no_map_runs_the_whole_suite(self):
        self._commit(os.path.join("scripts", "python", "amaze", "widget.py"))
        self.assertWhole(self.push("green"), "the map cannot answer")

    def test_gt46_uncommitted_files_refuse_the_push_before_any_test_runs(self):
        """The tests read the folder, not the commit; a whole run ended in a refused sync anyway."""
        self._mapped()
        self._change("return 1", "return 2")
        for path, text in (("docs/draft.md", "draft\n"), (WIDGET, "VALUE = 3\n")):    # new, then edited
            with self.subTest(path=path):
                _write(os.path.join(self.repo, *path.split("/")), text)
                result = self.push("green")
                self.assertEqual(result.returncode, 1, self.both(result))
                self.assertEqual([], self.suite_calls(), "tests ran before the refusal")
                self.assertIn("PUSH REFUSED - uncommitted files", result.stderr)
                self.assertIn(path, result.stderr, "the refusal did not name the file")

    def test_gt47_a_commit_that_is_not_checked_out_is_refused_before_any_test(self):
        self._mapped()
        self._change("return 1", "return 2")
        for extra in ({}, {"AMAZE_SKIP_TESTS": self._git("rev-parse", "HEAD")}):
            with self.subTest(extra=sorted(extra)):
                result = self.push("green", stdin=self.ref_line(self.base_sha), **extra)
                self.assertEqual(result.returncode, 1, self.both(result))
                self.assertEqual([], self.suite_calls(), "tests ran on files the push does not carry")
                self.assertIn("PUSH REFUSED - a pushed commit is not the checked-out one", result.stderr)
                self.assertIn(self.base_sha, result.stderr, "the refusal did not name the commit")

    def test_gt94_a_push_that_only_deletes_a_branch_runs_no_test(self):
        result = self.push("red", stdin=self.ref_line("0" * 40, local_ref="(delete)"))
        self.assertEqual(result.returncode, 0, self.both(result))
        self.assertEqual([], self.suite_calls(), "a deletion ran the tests")
        self.assertIn("pre-push: DONE", result.stdout)

    def test_gt48_a_new_branch_runs_the_whole_suite(self):
        self._mapped()
        self._change("return 1", "return 2")
        stdin = self.ref_line(self._git("rev-parse", "HEAD"), remote_sha="0" * 40)
        self.assertWhole(self.push("green", stdin=stdin), "a new branch")

    def test_gt49_no_refs_run_the_whole_suite(self):
        self._mapped()
        self._change("return 1", "return 2")
        self.assertWhole(self.push("green", stdin=""), "no refs on stdin")

    def test_gt50_a_selector_that_fails_runs_the_whole_suite(self):
        self._mapped()
        self._git("rm", "-q", os.path.join("tools", "select-tests.py"))
        self._git("commit", "-q", "-m", "no selector")
        self.assertWhole(self.push("green"), "the selection failed")


class CheckCodeFilesTest(GateFixture):
    """`check-code.py` on the fixture's repository."""

    @staticmethod
    def check_code():
        spec = importlib.util.spec_from_file_location(
            "check_code", os.path.join(REPO, "tools", "check-code.py"))
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return module

    def test_gt95_a_typeface_named_outside_the_font_definition_is_refused(self):
        check_code = self.check_code()
        cases = {    # a file under the package: its lines, and whether each is refused
            "ui/pane/Bad.qml": (("Text { text: 'x' }", True), ("component Label: Text {", True),
                                ("Button {", True), ("AmazeText { size: Typography.large }", False),
                                ("AmazeButton { text: 'OK' }", False), ("ToolButton {", False),
                                ("font.family: Typography.defaultFamily", True),
                                ("readonly property string code: Typography.monospaceFamily", True),
                                ("font.family: \"Lato\"", True), ("family: other.family", True),
                                ("font.family: AmazeFont.interfaceFamily", False),
                                ("family: AmazeFont.codeFamily", False), ("font: tab.font", False),
                                ("font.pixelSize: Typography.medium", False)),
            "ui/shared/AmazeText.qml": (("Text {", False), ("font.family: \"Lato\"", True)),
            "ui/shared/AmazeButton.qml": (("Button {", False),),
            "core/bad.py": (("QtGui.QFont(\"Courier New\")", True), ("QFont(['Lato', 'Arial'])", True),
                            ("font.setFamily('Lato')", True), ("font.setFamilies(['Lato'])", True),
                            ("QtGui.QFont(fonts.CODE_FAMILY)", False), ("QtGui.QFont()", False),
                            ("font.setFamily(fonts.CODE_FAMILY)", False)),
            "helpers/fonts.py": (("QtGui.QFont('Lato')", False),),
            "tests/test_bad.py": (("QtGui.QFont('Lato')", False),),
        }
        package = os.path.join(self.repo, "scripts", "python", "amaze")
        for path, lines in cases.items():
            _write(os.path.join(package, *path.split("/")), "".join(line + "\n" for line, _refused in lines))
        with mock.patch.object(check_code, "ROOT", self.repo), mock.patch.object(check_code, "PACKAGE", package):
            found = [line.split(" ")[0] for line in check_code.typefaces_come_from_the_definition()]
        self.assertEqual(sorted("%s:%d" % (path, number) for path, lines in cases.items()
                                for number, (_line, refused) in enumerate(lines, 1) if refused),
                         sorted(place.replace("scripts/python/amaze/", "") for place in found))

    def test_gt91_the_code_rules_read_what_git_tracks_and_new_files_never_ignored_ones(self):
        check_code = self.check_code()
        long = "# %s\n" % ("x" * 120)
        _write(os.path.join(self.repo, ".gitignore"), "__pycache__/\nother/\n")
        for path in ("tracked.py", "deleted.py"):
            _write(os.path.join(self.repo, path), long)
        self._git("add", "-A")
        self._git("commit", "-q", "-m", "long comments")
        os.remove(os.path.join(self.repo, "deleted.py"))
        for path in (("new.py",), ("other", "ignored.py")):
            _write(os.path.join(self.repo, *path), long)
        with mock.patch.object(check_code, "ROOT", self.repo):
            self.assertEqual(["new.py", "tracked.py"],
                             [line.split(":")[0] for line in check_code.comment_length()])

    def test_gt96_a_thread_started_without_the_shared_function_is_refused(self):
        spec = importlib.util.spec_from_file_location(
            "check_code", os.path.join(REPO, "tools", "check-code.py"))
        check_code = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(check_code)
        worker = "class _Worker(QtCore.QThread):\n    pass\n"
        for refused, text in (
                (True, "threading.Thread(target=work).start()"),
                (True, "self._reader = threading.Thread(target=read)\nself._reader.start()"),
                (True, worker + "worker = _Worker()\nworker.start()"),
                (True, worker + "def start(worker: _Worker):\n    worker.start()"),
                (False, worker + "worker = _Worker()\nworkers.start(worker)"),
                (False, "workers.start(threading.Thread(target=work))"),
                (False, "self._timer = QtCore.QTimer()\nself._timer.start()")):
            with self.subTest(text.splitlines()[-1]):
                tree = ast.parse(text)
                found = check_code.threads_of_their_own({"core.some": ("core/some.py", tree, list(ast.walk(tree)))})
                self.assertEqual(refused, bool(found), found)

    @staticmethod
    def code(**texts) -> dict:
        """`shipped()`'s answer for modules given as `core__some="its text"`."""
        found = {}
        for name, text in texts.items():
            tree, path = ast.parse(text), name.replace("__", "/")
            found[name.replace("__", ".")] = (
                path + ("/__init__.py" if name == "conversion" else ".py"), tree, list(ast.walk(tree)))
        return found

    def test_gt97_a_route_that_hides_a_houdini_module_is_refused(self):
        check_code = self.check_code()
        for refused, route in (
                (False, "Route(K, F, T, 'materials.engine', houdini=True)"),
                (False, "Route(K, F, T, 'pictures.file_to_tile', houdini=False)"),
                (True, "Route(K, F, T, 'materials.engine', houdini=False)"),
                (True, "Route(K, F, T, 'materials.gone', houdini=True)"),
                (True, "Route(K, F, T, 'materials.engine')"),
                (True, "Route(K, F, T, NAME, houdini=True)"),
                (True, "")):
            with self.subTest(route):
                found = check_code.conversion_routes(self.code(
                    conversion=route, conversion__materials__engine="", conversion__pictures__file_to_tile=""))
                self.assertEqual(refused, bool(found), found)

    def test_gt98_a_converters_module_imported_outside_the_package_is_refused(self):
        check_code = self.check_code()
        parts = {"conversion": "", "conversion__materials": "", "conversion__materials__engine": ""}
        direct = "core/some.py imports conversion/materials/engine.py"
        taken = "from amaze.conversion.materials import engine"
        for refused, accepted, text in (
                (True, set(), taken), (True, set(), "import amaze.conversion.materials.engine"),
                (True, set(), "def late():\n    from amaze.conversion.materials.engine import convert"),
                (False, set(), "from amaze import conversion"), (False, {direct}, taken),
                (True, {direct}, "from amaze import conversion")):
            with self.subTest(text, accepted=accepted), \
                    mock.patch.object(check_code, "CONVERSION_DIRECT", accepted):
                found = check_code.conversion_entry(self.code(core__some=text, **parts))
                self.assertEqual(refused, bool(found), found)
        inside = dict(parts, conversion__materials__redshift=taken)
        with mock.patch.object(check_code, "CONVERSION_DIRECT", set()):
            self.assertEqual([], check_code.conversion_entry(self.code(**inside)))


class RunTestsWrapperTest(GateFixture):

    def test_gt52_it_syncs_then_runs_the_suite_exactly_once(self):
        """Without `AMAZE_SYNC_NO_VERIFY` the suite runs twice on every push."""
        result = self._run(os.path.join("tools", "run-tests.sh"), "green",
                           cwd=self.tmp)
        self.assertEqual(result.returncode, 0, self.both(result))
        self.assertEqual(len(self.suite_calls()), 1,
                         "the suite ran %r times" % self.suite_calls())
        self.assertTrue(os.path.isfile(os.path.join(
            self.install, "scripts", "python", "amaze", "widget.py")),
            "run-tests.sh did not sync before testing")

    def test_gt53_a_green_whole_run_leaves_a_newer_install_as_it_is_and_stays_green(self):
        """The run proved the commit, so a push goes on; only the copy into the install is left out."""
        self._versions(checkout="1.35.1", installed="1.36.0")
        result = self._run(os.path.join("tools", "run-tests.sh"), "green", cwd=self.tmp)
        self.assertEqual(result.returncode, 0, self.both(result))
        self.assertEqual(len(self.suite_calls()), 1, "the suite ran %r times" % self.suite_calls())
        self.assertIn("the live install holds a newer Amaze and was left as it is", result.stdout)
        self.assertIn("the install holds Amaze 1.36.0", result.stderr)
        self.assertEqual("1.36.0", self._installed_version())
        self.assertFalse(os.path.isfile(os.path.join(
            self.install, "scripts", "python", "amaze", "widget.py")),
            "a checkout that is behind was copied over the newer install")

    def test_gt54_it_passes_its_arguments_through(self):
        script = os.path.join(self.repo, "tools", "run-tests.sh")
        result = subprocess.run([test_support.bash(), script, "--isolated"],
                                capture_output=True, text=True, cwd=self.tmp,
                                env=self._env("green"))
        self.assertEqual(result.returncode, 0, self.both(result))
        self.assertEqual(self.suite_calls(), ["green --isolated"])

    def test_gt55_a_red_suite_propagates(self):
        result = self._run(os.path.join("tools", "run-tests.sh"), "red",
                           cwd=self.tmp)
        self.assertNotEqual(result.returncode, 0, self.both(result))


if __name__ == "__main__":
    unittest.main()
