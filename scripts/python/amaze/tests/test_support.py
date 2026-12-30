"""Test plumbing keeping tests off the real library, settings, caches and log. ▸p/harness-isolation"""

import atexit
import contextlib
import io
import json
import os
import shutil
import socket
import ssl
import sys
import tempfile
import threading
import time
import types

from amaze.helpers import hostos

os.environ[hostos.SANDBOX_VAR] = "1"    # set at IMPORT, however the test was started ▸p/hand-run-script-is-unguarded
os.environ.setdefault("QT_QUICK_CONTROLS_HOVER_ENABLED", "1")    # Qt's controls take hover, as on a desktop


def call_as_amaze(fn):
    """Call `fn` from a frame whose `__name__` is an Amaze module, as during an import."""
    def inside():
        return _fn()    # noqa: F821 - bound by the globals handed to FunctionType below

    return types.FunctionType(inside.__code__, {"__name__": "amaze.render.nodes", "_fn": fn})()


def settle(done, timeout=3.0) -> None:
    """Pump the event loop from a test frame, which counts as idle, until `done()` or `timeout`."""
    from PySide6 import QtWidgets
    deadline = time.monotonic() + timeout
    while not done() and time.monotonic() < deadline:
        QtWidgets.QApplication.processEvents()
        time.sleep(0.01)


def pump_until(done, timeout=10.0) -> bool:
    """Run the event loop until `done()` is true or the time is up; return `done()`."""
    from PySide6 import QtWidgets
    deadline = time.monotonic() + timeout
    while not done() and time.monotonic() < deadline:
        QtWidgets.QApplication.processEvents()
        time.sleep(0.002)
    return bool(done())


@contextlib.contextmanager
def pixel_reads():
    """Every pixel read asked of an OpenImageIO ImageBuf while inside, as a list of its arguments."""
    import OpenImageIO as oiio
    from unittest import mock
    reads = []

    class Watched(oiio.ImageBuf):
        def read(self, *args):
            reads.append(args)
            return super().read(*args)
    with mock.patch.object(oiio, "ImageBuf", Watched):
        yield reads


def noise_png(path: str, side: int = 2048) -> str:
    """A PNG of random colours, slow to decode for its size; its path."""
    import numpy
    from PySide6 import QtGui
    noise = numpy.random.default_rng(1).integers(0, 256, (side, side, 3), dtype=numpy.uint8)
    image = QtGui.QImage(noise.tobytes(), side, side, side * 3, QtGui.QImage.Format.Format_RGB888)
    assert image.save(path, "PNG", 90), "premise: the picture was not written"
    return path


def stopped_share(work, runs: int = 3) -> float:
    """The least share of `work`'s time on another thread that the main thread could not run."""
    import threading
    shares = []
    for _ in range(runs):
        done = threading.Event()

        def run():
            try:
                work()
            finally:
                done.set()
        last = start = time.perf_counter()
        longest = 0.0
        threading.Thread(target=run, daemon=True).start()
        while not done.is_set():
            time.sleep(0.0005)    # lets the worker run; waking late means it held Python's lock
            now = time.perf_counter()
            longest, last = max(longest, now - last), now
        shares.append(longest / max(time.perf_counter() - start, 1e-6))
    return min(shares)


def scratch_dir(prefix: str) -> str:
    """Make a directory in the system temp folder, where all test dirs go. ▸p/suite-scratch-folders"""
    return tempfile.mkdtemp(prefix=prefix)


def isolate_user_folders() -> str:
    """Point the sandbox's settings, cache and log folders into this run's temp dir."""
    directory = scratch_dir("amaze_test_home_")
    atexit.register(shutil.rmtree, directory, True)
    os.environ[hostos.SANDBOX_HOME_VAR] = directory
    if not os.path.realpath(hostos.config_root()).startswith(
            os.path.realpath(directory)):
        raise RuntimeError(
            "test settings isolation failed - config_root() is %s, not "
            "under %s" % (hostos.config_root(), directory))
    return directory


TEST_HOME = isolate_user_folders()    # before anything asks for a per-user folder

from amaze.core import debug                            # noqa: E402
from amaze.prefs import prefs                           # noqa: E402


FIXTURE_DIR = os.path.join(os.path.dirname(__file__), "assets", "library")

FIXTURE_USER = "0f1e2d3c4b5a69788796a5b4c3d2e1f0"    # the fixture library's owner: a constant in the format of a generated UID


def isolate_debug_log() -> str:
    """Send the debug log to a throwaway file, never the real log dir. ▸p/harness-isolation"""
    directory = os.environ.get("AMAZE_LOG_DIR", "").strip()
    if not directory:
        directory = scratch_dir("amaze_test_log_")
        atexit.register(shutil.rmtree, directory, True)
        os.environ["AMAZE_LOG_DIR"] = directory
    path = os.path.join(directory, "test_debug.jsonl")
    debug.redirect(path)
    real = os.path.realpath(hostos.real_log_root())
    if os.path.realpath(os.path.dirname(path)).startswith(real):
        raise RuntimeError(
            "test log isolation failed - %s is inside the real log dir %s"
            % (path, real)
        )
    return path


TEST_LOG = isolate_debug_log()    # redirected at IMPORT, deliberately not left to each test to remember


def isolate_cache_root() -> str:
    """Send the thumbnail cache to a throwaway dir via the environment. ▸p/harness-isolation"""
    directory = os.environ.get(hostos.CACHE_DIR_ENV, "").strip()
    if not directory:
        directory = scratch_dir("amaze_test_cache_")
        atexit.register(shutil.rmtree, directory, True)
        os.environ[hostos.CACHE_DIR_ENV] = directory
    hostos.set_cache_override(directory)
    resolved = os.path.realpath(hostos.cache_root())
    if not resolved.startswith(os.path.realpath(directory)):
        raise RuntimeError(
            "test cache isolation failed - cache_root() is %s, not %s"
            % (resolved, directory)
        )
    return directory


TEST_CACHE = isolate_cache_root()    # redirected at IMPORT for the same reason as the log


def reset_database_singletons() -> None:
    """Release every model and library database this session holds, after saving pending writes."""
    from amaze.core import library_db, model_registry
    library_db.flush()
    library_db.drop_scheduler()    # a panel left from the last test must not hold this one's saves
    model_registry.release()    # a kept model would carry the last test's rows into this one


def settle_stamps() -> None:
    """Save every pending change now, each asset's metadata included."""
    from amaze.core import library_db
    library_db.flush()


def flush_pending_saves() -> None:
    """Flush pending saves, so nothing writes into a test's library after the test ends."""
    from amaze.core import library_db
    library_db.flush()


FILES_FIXTURE_DIR = os.path.join(os.path.dirname(__file__), "assets", "files")    # one tiny synthetic file per kind, built by make_file_fixtures.py


def posix_relpath(path: str, start: str) -> str:
    """A relative path with forward slashes on every OS. ▸p/harness-isolation"""
    return os.path.relpath(path, start).replace(os.sep, "/")


def posix_path(path: str) -> str:
    """An absolute path as the databases store it, via `storage_path_key`. ▸p/harness-isolation"""
    return hostos.expand_storage_path(hostos.storage_path_key(path))


def fresh_files_folder(testcase) -> str:
    """A throwaway copy of the File-section fixture, for a fixture panel. ▸p/harness-isolation"""
    tmp = scratch_dir("amaze_test_files_")
    testcase.addCleanup(shutil.rmtree, tmp, True)
    dest = os.path.join(tmp, "files")
    shutil.copytree(FILES_FIXTURE_DIR, dest)
    return posix_path(dest) + "/"


def pin_scene_folder(testcase) -> str:
    """Set `$HIP` to a new folder of two files for the test; its old value is restored after."""
    import hou
    scene = scratch_dir("amaze_test_scene_")
    testcase.addCleanup(shutil.rmtree, scene, True)
    for name in ("shot.hip", "notes.txt"):
        open(os.path.join(scene, name), "w").close()
    testcase.addCleanup(hou.putenv, "HIP", hou.getenv("HIP"))    # always set: `pin_env` would skip it
    hou.putenv("HIP", scene)
    return posix_path(scene) + "/"


def fresh_library(testcase, source=None) -> str:
    """A throwaway copy of the fixture library, as a `prefs.dir` path. ▸p/harness-isolation"""
    tmp = scratch_dir("amaze_test_lib_")
    testcase.addCleanup(shutil.rmtree, tmp, True)
    testcase.addCleanup(flush_pending_saves)    # runs first: no check writes into a copy being removed
    dest = os.path.join(tmp, "library")
    shutil.copytree(source or FIXTURE_DIR, dest)
    return posix_path(dest) + "/"


_SEEDED = []    # the first seeded panel library, which later fixture panels copy
_PER_PANEL = ("files.json",)    # each panel writes its own locations


def _keep_seeded(library: str) -> None:
    """The first seeded panel library, minus its Files database: what later panels copy."""
    import json
    from amaze.core import gradient_library, guard, library_db
    library_db.flush()
    try:
        with open(os.path.join(library, "DataBase.json"), encoding="utf-8") as handle:
            marks = json.load(handle).get("marks") or {}
    except (OSError, ValueError):
        marks = {}
    if _SEEDED or gradient_library.GradientLibrary._SEED_MARK not in marks:
        return
    keep = os.path.join(scratch_dir("amaze_seeded_fixture_"), "library")
    atexit.register(shutil.rmtree, os.path.dirname(keep), True)
    shutil.copytree(library, keep)
    for name in _PER_PANEL:    # emptied, not deleted: the manifest lists it, so a missing file reads as lost
        if os.path.exists(os.path.join(keep, name)):
            with open(os.path.join(keep, name), "wb") as handle:
                handle.write(guard.encode({}))
    _SEEDED.append(keep)


def seeded_library(testcase) -> str:
    """`fresh_library`, already seeded, so switching to it skips adding the curated palettes."""
    return fresh_library(testcase, _SEEDED[0] if _SEEDED else None)


def empty_folder(testcase) -> str:
    """A new empty folder, as a `prefs.dir` path."""
    folder = scratch_dir("amaze_new_library_")
    testcase.addCleanup(shutil.rmtree, folder, True)
    return posix_path(folder) + "/"


def old_library(testcase) -> str:
    """A library as Amaze 1.48.3 left it: one material in its folder, and the user Anna."""
    from amaze.core import guard, library_files
    folder = empty_folder(testcase)
    put(folder, guard.MASTER, json.dumps({"format": 5, "policy": {"library": {
        "version": 5, "database": 5, "record": 1}}, "users": {"u-anna": {"name": "Anna"}}}))
    put(folder, library_files.MATERIALS, json.dumps({"format": 5, "categories": {"Walls": {
        "order": 0}}, "assets": {"A1": {"name": "Brick", "categories": ["Walls"]}}}))
    put(folder, "materials/Brick__A1/A1.mat", b"nodes of A1")
    put(folder, "materials/Brick__A1/A1.json", json.dumps({"format": 1, "metadata": {
        "name": "Brick", "categories": ["Walls"]}}))
    return folder


class _RecordedLog:
    """The records a `captured_log()` block wrote, read per record. ▸p/harness-isolation"""

    def __init__(self, path: str) -> None:
        self.path = path
        self._drained = None

    def _drain(self) -> None:
        out = []
        try:
            with open(self.path, encoding="utf-8") as handle:
                lines = handle.readlines()
        except OSError:
            lines = []
        for line in lines:
            line = line.strip()
            if not line:
                continue
            try:
                out.append(json.loads(line))
            except ValueError:
                continue
        self._drained = out

    def records(self, category: str = "note") -> list:
        if self._drained is None:
            self._drain()
        return [r for r in self._drained
                if category is None or r.get("cat") == category]

    def messages(self, category: str = "note") -> list:
        return [str(r.get("msg", "")) for r in self.records(category)]

    def matching(self, needle: str, category: str = "note") -> list:
        """The messages that themselves contain `needle`, lowercased."""
        return [m for m in self.messages(category)
                if needle.lower() in m.lower()]


def asset_ids(model) -> set:
    """Every asset id `model` holds now - taken before an action that adds rows."""
    return {str(asset.mat_id) for asset in model.assets}


def arrived(model, before) -> list:
    """The assets added since `before`, in row order, as sorted. ▸p/grid-engine"""
    return [asset for asset in model.assets if str(asset.mat_id) not in before]


def refused_at_open(path, error=None):
    """Patch `open` to fail for `path` only, by default as for a file another account owns."""
    import errno
    from unittest import mock
    error = error or PermissionError(errno.EACCES, "Permission denied", path)
    real_open = open
    wanted = os.path.realpath(path)

    def failing_open(name, *args, **kwargs):
        if isinstance(name, (str, os.PathLike)) and os.path.realpath(name) == wanted:
            raise error
        return real_open(name, *args, **kwargs)

    return mock.patch("builtins.open", failing_open)


@contextlib.contextmanager
def full_disk_for(path):
    """Make every write of `path`, or of its scratch file beside it, fail with a full-disk error."""
    import errno
    from unittest import mock
    from amaze.core import guard
    real_write, real_disk_write = hostos.write_json_atomic, guard.Disk.write
    wanted = os.path.realpath(path)

    def _is_target(name) -> bool:
        name = os.path.realpath(name)
        return name == wanted or (os.path.dirname(name) == os.path.dirname(wanted)
                                  and os.path.basename(name).startswith(
                                      os.path.basename(wanted) + ".")
                                  and name.endswith(guard.SCRATCH))

    def failing_write(name, *args, **kwargs):
        if _is_target(name):
            raise OSError(errno.ENOSPC, "No space left on device", name)
        return real_write(name, *args, **kwargs)

    def failing_disk_write(disk, name, data):
        if _is_target(name):
            raise OSError(errno.ENOSPC, "No space left on device", name)
        return real_disk_write(disk, name, data)

    with mock.patch.object(hostos, "write_json_atomic", failing_write), \
            mock.patch.object(guard.Disk, "write", failing_disk_write):
        yield


class Reply(io.BytesIO):
    """What the one network call returns: a body with headers, usable in a `with`."""

    def __init__(self, body, headers=None) -> None:
        super().__init__(body if isinstance(body, bytes) else json.dumps(body).encode("utf-8"))
        self.headers = dict(headers or {})

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()
        return False


def serve(testcase, answer) -> list:
    """Every request through `matx_sources._request` answered by `answer(url, headers)`; the URLs."""
    from unittest import mock
    from amaze.core import matx_sources
    asked = []

    def request(url, headers=None):
        asked.append(url)
        reply = answer(url, headers or {})
        if isinstance(reply, BaseException):
            raise reply
        return reply if isinstance(reply, Reply) else Reply(reply, {
            "Content-Length": str(len(reply))} if isinstance(reply, bytes) else None)

    patcher = mock.patch.object(matx_sources, "_request", request)
    patcher.start()
    testcase.addCleanup(patcher.stop)
    return asked


class HangingHost:
    """A local https host that sends `sends` to each request, then nothing; None: no greeting even."""

    CIPHER = "AECDH-AES256-SHA:@SECLEVEL=0"    # needs no certificate

    def __init__(self, testcase, request, sends=None) -> None:
        """`request`: the real `matx_sources._request`, which this test's requests go through."""
        from unittest import mock
        from amaze.core import matx_sources
        self.sends, self.reached, self._held = sends, 0, []
        self._listener = socket.create_server(("127.0.0.1", 0))
        self.url = "https://127.0.0.1:%d/" % self._listener.getsockname()[1]
        testcase.addCleanup(self.close)
        for name, value in (("_request", request),
                            ("_ssl_context", lambda: self._context(ssl.PROTOCOL_TLS_CLIENT))):
            patcher = mock.patch.object(matx_sources, name, value)
            patcher.start()
            testcase.addCleanup(patcher.stop)
        threading.Thread(target=self._serve, daemon=True).start()

    def _context(self, protocol):
        context = ssl.SSLContext(protocol)
        if protocol == ssl.PROTOCOL_TLS_CLIENT:
            context.check_hostname, context.verify_mode = False, ssl.CERT_NONE
        context.maximum_version = ssl.TLSVersion.TLSv1_2
        context.set_ciphers(self.CIPHER)
        return context

    def _serve(self) -> None:
        while True:
            try:
                sock = self._listener.accept()[0]
            except OSError:
                return    # closed
            self._held.append(sock)
            try:
                if self.sends is not None:
                    sock = self._context(ssl.PROTOCOL_TLS_SERVER).wrap_socket(sock, server_side=True)
                    self._held.append(sock)
                    sock.recv(4096)
                    sock.sendall(self.sends)
            except OSError:
                continue    # its client went away
            self.reached += 1

    def close(self) -> None:
        """Every connection ends, so a request still waiting ends too."""
        for sock in [self._listener] + self._held:
            with contextlib.suppress(OSError):
                socket.socket.shutdown(sock, socket.SHUT_RDWR)
            sock.close()


def ranges_of(blob: bytes):
    """An `answer` for `serve` giving `blob` as a host does, a `Range` header honoured."""
    def answer(url, headers):
        spec = str(headers.get("Range") or "").replace("bytes=", "")
        if spec.startswith("-"):
            start = max(0, len(blob) - int(spec[1:]))
            return Reply(blob[start:], {"Content-Range": "bytes %d-%d/%d" % (
                start, len(blob) - 1, len(blob))})
        if spec:
            low, _, high = spec.partition("-")
            return Reply(blob[int(low):min(int(high), len(blob) - 1) + 1])
        return blob
    return answer


@contextlib.contextmanager
def captured_log():
    """Capture what `debug` records in the block; state restored on exit. ▸p/harness-isolation"""
    directory = scratch_dir("amaze_test_capture_")
    path = os.path.join(directory, "captured.jsonl")
    recorded = _RecordedLog(path)
    was_on = debug.is_on()
    debug.redirect(path)
    debug.configure(True)
    try:
        with contextlib.redirect_stdout(io.StringIO()):
            yield recorded
    finally:
        debug.configure(was_on)
        debug.redirect(TEST_LOG)
        recorded._drain()    # BEFORE the file is deleted, or every later assertion finds no records
        shutil.rmtree(directory, True)


@contextlib.contextmanager
def row_moves_inside_a_layout_change(*models):
    """Every row insert, removal, move or reset emitted while that model's layout change was open."""
    caught = []
    wired = []

    def recorder(model, name, depth):
        def record(*_args):
            if depth[0]:
                caught.append("%s.%s" % (type(model).__name__, name))
        return record

    for model in models:
        depth = [0]    # open layout changes; the H21 segfault comes from a row move at depth > 0

        def opened(*_args, depth=depth):
            depth[0] += 1

        def closed(*_args, depth=depth):
            depth[0] = max(0, depth[0] - 1)

        slots = [(model.layoutAboutToBeChanged, opened),
                 (model.layoutChanged, closed)]
        for name in ("rowsInserted", "rowsRemoved", "rowsMoved", "modelReset"):
            slots.append((getattr(model, name),
                          recorder(model, name, depth)))
        for signal, slot in slots:
            signal.connect(slot)
            wired.append((signal, slot))
    try:
        yield caught
    finally:
        for signal, slot in wired:
            try:
                signal.disconnect(slot)
            except (RuntimeError, TypeError):
                pass             # the model was already deleted


def plugins_loaded(*renderers):
    """Each material conversion API reports loaded only for `renderers`, MaterialX always."""
    from unittest import mock
    from amaze.conversion.materials import renderer_api
    from amaze.core.renderers import INTERMEDIATE
    stack = contextlib.ExitStack()
    for each in renderer_api.apis().values():
        if each.name != INTERMEDIATE.key:
            stack.enter_context(mock.patch.object(
                each, "available", lambda name=each.name: name in renderers))
    return stack


def renderer_loaded(key: str) -> bool:
    """Whether `key`'s plugin is loaded, via `renderer_api.api`: the check `plugins_loaded` patches."""
    from amaze.conversion.materials import renderer_api
    return renderer_api.api(key).available()


def pin_env(scope, name: str, value: str) -> None:
    """Set `$name` to `value` for `scope` if Amaze reads it as unset; its old state is restored."""
    import hou
    previous = hou.getenv(name)
    if previous:    # Amaze's check is `not hou.getenv(name)`, so an empty `OCIO =` is unset
        return
    if previous is None:
        scope.addCleanup(hou.unsetenv, name)
    else:
        scope.addCleanup(hou.putenv, name, previous)
    hou.putenv(name, value)


def hip_in_scratch(scope) -> str:
    """`$HIP` set to a scratch folder for `scope`, so a scene download lands in no repository."""
    import hou
    folder = scratch_dir("amaze_hip_")
    scope.addCleanup(shutil.rmtree, folder, True)
    scope.addCleanup(hou.putenv, "HIP", hou.text.expandString("$HIP"))
    hou.putenv("HIP", folder)
    return folder


def network_editor(network):
    """A stand-in network editor pane tab showing `network`, for a stand-in `hou.ui.paneTabs`."""
    import hou
    return types.SimpleNamespace(type=lambda: hou.paneTabType.NetworkEditor, isCurrentTab=lambda: True,
                                 pwd=lambda: network)


def drop_node(node) -> None:
    """Destroy `node` off the undo stack; one the test already destroyed is fine."""
    import hou
    with hou.undos.disabler():
        try:
            node.destroy()
        except hou.ObjectWasDeleted:
            pass


def write_text(path: str, text: str) -> None:
    """`text` into `path` as UTF-8, its folder made first."""
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as handle:
        handle.write(text)


def put(folder: str, relative: str, content) -> str:
    """bytes, text, or a database document as the guard writes it, at `folder/relative`; the path."""
    from amaze.core import guard
    path = os.path.join(folder, *relative.split("/"))
    os.makedirs(os.path.dirname(path), exist_ok=True)
    data = content if isinstance(content, bytes) else (
        content.encode("utf-8") if isinstance(content, str) else guard.encode(content))
    with open(path, "wb") as handle:
        handle.write(data)
    return path


def library_state(folder: str) -> dict:
    """Every file of a library and its bytes, without backups and scratch files."""
    from amaze.core import guard
    found = {}
    for root, _dirs, files in os.walk(folder):
        for name in files:
            relative = os.path.relpath(os.path.join(root, name), folder).replace(os.sep, "/")
            if relative.startswith(guard.BACKUP_DIR + "/") or name.endswith(guard.SCRATCH):
                continue
            with open(os.path.join(root, name), "rb") as handle:
                found[relative] = handle.read()
    return found


def usd_material(path: str) -> tuple:
    """(default prim, {`<shader>.<input>`: value}, asset paths, those not a file beside it)."""
    from pxr import Sdf, Usd, UsdShade
    stage = Usd.Stage.Open(path)
    values, assets = {}, []
    for prim in stage.Traverse():
        for attr in prim.GetAttributes():
            value = attr.Get()
            if isinstance(value, Sdf.AssetPath):
                assets.append(value.path)
            elif prim.IsA(UsdShade.Shader) and attr.GetName().startswith("inputs:"):
                values["%s.%s" % (prim.GetName(), attr.GetName()[len("inputs:"):])] = value
    return stage.GetRootLayer().defaultPrim, values, assets, [
        one for one in assets
        if not one.startswith("./") or not os.path.isfile(os.path.join(os.path.dirname(path), one))]


def source_of(relative: str) -> str:
    """The text of a package file, named relative to the package: `core/notes.py`."""
    package = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    with open(os.path.join(package, relative), encoding="utf-8") as handle:
        return handle.read()


def load_code_field() -> None:
    """The parts `CodeField.qml` needs of Houdini's code editor, whose package needs hou.ui to import."""
    try:
        from hutil.qt.editors import syntax
    except AttributeError:    # no hou.ui: the module alone, read from its file, stands for its package
        import importlib.util
        import hutil.qt
        spec = importlib.util.spec_from_file_location(
            "houdini_syntax", os.path.join(os.path.dirname(hutil.qt.__file__), "editors", "syntax.py"))
        syntax = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(syntax)
        package = sys.modules["hutil.qt.editors"] = types.ModuleType("hutil.qt.editors")
        package.syntax = syntax


def bash() -> str:
    """The `bash` first on PATH; Windows by itself starts System32's, which is WSL's."""
    return shutil.which("bash") or "bash"


def plain_python() -> str:
    """The plain Python under this hython, which starts in under a second; hython takes 20 s."""
    for name in (os.path.join("bin", "python3"), "python.exe"):
        path = os.path.join(sys.base_prefix, name)
        if os.path.isfile(path):
            return path
    return sys.executable


def fixture_prefs(testcase):
    """Preferences with .dir and .path on a fresh fixture copy, user set. ▸p/harness-isolation"""
    p = prefs.Prefs()
    p.dir = with_fixture_user(fresh_library(testcase))
    p.path = scratch_dir("amaze_fixture_prefs_")
    testcase.addCleanup(shutil.rmtree, p.path, True)
    p.library_user = FIXTURE_USER
    return p


def class_scope(testcase_class):
    """A per-class stand-in for `self`, routing `addCleanup` to `addClassCleanup`."""
    class _Scope:
        @staticmethod
        def addCleanup(function, *args, **kwargs):
            testcase_class.addClassCleanup(function, *args, **kwargs)
    return _Scope


ALL_SECTION_KEYS = ("material", "gradient", "cop", "code", "file")    # every section key, so a fixture panel can drive any tab regardless of the machine's own settings


FIXTURE_USER_NAME = "Fixture"    # the fixture user's name, in a library a panel opens


def with_fixture_user(library) -> str:
    """Add the fixture user to `library`, which takes changes only from one of its own users."""
    import types
    from amaze.core import guard, library_db, users
    held = guard.Guard(str(library))
    reading = held.read("DataBase.json")
    roster = dict((reading.document or {}).get(users.SECTION) or {})
    roster[FIXTURE_USER] = {"name": FIXTURE_USER_NAME}
    change = held.change(FIXTURE_USER)    # a new user writes their own entry, as `users.create` does
    change.put(reading.ticket, dict(reading.document or {}, **{users.SECTION: roster}))
    change.commit()
    library_db.release(types.SimpleNamespace(dir=library))
    return library


def serves(name: str, library) -> bool:
    """Whether a shared model for database `name` reads `library`."""
    from amaze.core import model_registry
    wanted = os.path.realpath(str(library).rstrip("/\\"))
    return any(os.path.realpath(str(model.preferences.dir).rstrip("/\\")) == wanted
               for found in model_registry._models.values() for model in found.models.values()
               if getattr(model, "DB_FILENAME", None) == name)


def set_library_version(library, version: int, **others) -> None:
    """The library stamped `version`, and `database` and `record`, as another Amaze leaves it."""
    from amaze.core import guard
    document = dict(guard.Guard(str(library)).read("DataBase.json").document or {})
    policy = dict(document.get("policy") or {}, library=dict(others, version=int(version)))
    put(str(library), "DataBase.json", dict(document, policy=policy))    # not a change of this Amaze


def updated(testcase, preferences) -> None:
    """The library marked as Amaze 2.22.2 left it, then brought to this format, as its open does."""
    from amaze.core import library_db, library_settings
    library_db.flush()
    set_library_version(preferences.dir, 10)
    testcase.assertEqual("", library_settings.bring_to_format(preferences))


def write_section(path: str, section: str, data: dict) -> None:
    """One section of an asset record replaced as the fixture user, through the guard."""
    from amaze.core import asset_record, guard, library_files
    held = guard.Guard(library_files.library_of_file(path))
    change = held.change(FIXTURE_USER)
    asset_record.put_sections(change, held, path, {section: data})
    change.commit()


def listed(files):
    """`files`, a Files list, once the worker has listed the folder it shows; raises if it never does."""
    if not pump_until(lambda: not files.reading()):
        raise AssertionError("%s was never listed" % files.browsing())
    return files


def file_row(files, path: str) -> int:
    """The row of a Files list that is the file at `path`; -1 when it is not listed."""
    wanted = [hostos.canonical_path_key(path)]
    return next((row for row in range(files.rowCount()) if files.info_paths(row) == wanted), -1)


def file_section_on(pane, folder: str):
    """`pane` on File showing `folder`, added as a location and listed; its File section."""
    key = hostos.canonical_path_key(folder).rstrip("/") + "/"
    if not pane.file_folders_model.add_folder(key):
        raise AssertionError("%s was not added as a File location" % folder)
    pane.choose_tab("file")
    section = pane.sections["file"]
    section.select_sidebar_key(key)
    listed(pane.file_files_model)
    return section


def with_fixture_location(library, folder) -> None:
    """`folder` registered as the fixture user's one File location in `library`."""
    import types
    from amaze.core import library_db, locations
    holder = types.SimpleNamespace(dir=library, library_user=FIXTURE_USER,
                                   last_known_folders=[folder],
                                   keep_last_known=lambda *_args: None)
    locations.forget()
    if not locations.set_record(holder, folder, {"registered": True}):
        raise RuntimeError("the fixture location could not be registered in %s" % library)
    library_db.flush(holder)
    library_db.release(holder)
    locations.forget()


def _fixture_world(testcase, render_geometry: bool) -> str:
    """Settings, library, File folder and scene of a fixture pane, network off; the scene folder."""
    from amaze.helpers import hostos as hostos_mod
    from amaze.core import matx_sources
    from amaze.actions import files as files_actions

    if not render_geometry:    # the fixture's three geometry files cost ~1.2 s a render, every panel, every folder shown
        real_render = files_actions.render_geo_misses
        files_actions.render_geo_misses = lambda model, misses: None
        testcase.addCleanup(setattr, files_actions, "render_geo_misses", real_render)

    def _no_network(url, *args, **kwargs):
        raise OSError(
            "the test suite blocks the network - a fixture panel reached "
            "out to %s" % url
        )

    real_request = matx_sources._request
    matx_sources._request = _no_network
    testcase.addCleanup(setattr, matx_sources, "_request", real_request)

    real_save = prefs.Prefs.save
    prefs.Prefs.save = lambda self, *a, **k: None
    testcase.addCleanup(setattr, prefs.Prefs, "save", real_save)

    config = scratch_dir("amaze_fixture_panel_")
    testcase.addCleanup(shutil.rmtree, config, True)
    library = with_fixture_user(fresh_library(testcase, _SEEDED[0] if _SEEDED else None))
    files = fresh_files_folder(testcase)
    with_fixture_location(library, files)
    scene = pin_scene_folder(testcase)    # before the panel: its cleanup then runs after the panel's
    with open(os.path.join(config, "settings.json"), "w",
              encoding="utf-8") as handle:
        json.dump({"directory": library,
                   "library_user": FIXTURE_USER,    # in the settings file: the panel builds and loads its own Prefs
                   "users": {FIXTURE_USER: {
                       "enabled_sections": list(ALL_SECTION_KEYS),
                       "file_folders": [files],
                       "file_location_records": {files: {"registered": True}},
                       "last_file_folder": files}}}, handle)

    real_config_root = hostos_mod.config_root
    hostos_mod.config_root = lambda: config
    testcase.addCleanup(setattr, hostos_mod, "config_root", real_config_root)
    reset_database_singletons()
    return scene


def _isolated(pane, scene: str) -> None:
    """Raise unless every folder a fixture pane uses is in temp and its library opened."""
    from amaze.core import matx_library
    checked = [("settings", pane.prefs.path),
               ("library", pane.prefs.dir),
               ("catalogue cache", matx_library.catalogue_cache()),
               ("preview cache", matx_library.preview_cache()),
               ("scene folder", scene)]
    for folder in pane.prefs.file_folders or ():    # NAMED field, not a defaulting getattr - a default would narrow this check silently
        checked.append(("file_folders", str(folder)))
    for label, path in checked:
        if not os.path.realpath(path).startswith(
                os.path.realpath(tempfile.gettempdir())):
            raise RuntimeError(
                "fixture panel isolation failed - %s is %s, outside the "
                "temp directory" % (label, path)
            )
    if pane.material_model is None:
        raise RuntimeError(
            "the fixture panel did not load its library, so setup() never "
            "ran - this fixture is not building the panel tests need"
        )
    _keep_seeded(pane.prefs.dir)


def fixture_pane(testcase, render_geometry=False):
    """The pane engine with no window over a private fixture library; `pane.ui.asked`: its asks."""
    scene = _fixture_world(testcase, render_geometry)
    pane = another_pane(testcase)
    _isolated(pane, scene)
    return pane


def another_pane(testcase):
    """A pane engine with no window, opened on the library the fixture's settings name now."""
    from PySide6 import QtGui
    from amaze.core import library_db
    from amaze.pane import asks, pane as pane_mod

    class Host(asks.Asks):
        """The window a pane engine is shown in, here none: each Preferences ask is recorded."""

        def __init__(self) -> None:
            self.asked = []

        def show_prefs(self, page: str = "") -> None:
            self.asked.append(page)

        @staticmethod
        def os_file_icon(path: str, side: int):
            return QtGui.QImage()

    pane = pane_mod.Pane(Host())
    testcase.addCleanup(dispose_panel, pane)
    testcase.addCleanup(stop_panel_workers, types.SimpleNamespace(pane=pane))
    pane.library.start()
    library_db.drop_scheduler()    # a test reads what it changed at once, never after a timer
    return pane


def fixture_qml_pane(testcase):
    """The Amaze pane over a private fixture library, shown off screen; a pane engine opens it first."""
    fixture_pane(testcase)
    return another_qml_pane(testcase)


def another_qml_pane(testcase):
    """An Amaze pane shown off screen, opened on the library the fixture's settings name now."""
    from PySide6 import QtCore, QtWidgets
    from amaze.qml import pane as qml_pane

    panel = qml_pane.QmlPanel()
    testcase.addCleanup(dispose_panel, panel)
    testcase.addCleanup(stop_panel_workers, panel)    # after deleteLater, so it runs first
    panel.setAttribute(QtCore.Qt.WidgetAttribute.WA_DontShowOnScreen)
    panel.resize(840, 420)
    panel.show()
    QtWidgets.QApplication.processEvents()
    return panel


def pick_user(state, name: str) -> None:
    """Pick the user called `name` in Preferences' User row, as its menu does."""
    from amaze.dialogs import prefs_window
    named = {row["text"]: row["value"] for row in state.userOptions}
    state.setPref(prefs_window.USER, named[name])


def apply_library(testcase, panel, folder, user: str = "", state=None) -> bool:
    """Switch `panel` to `folder` as Preferences does: pick it and a user, then Apply, saves real."""
    from unittest import mock
    from amaze.dialogs import prefs_window
    from amaze.prefs import persistence
    if state is None:
        state = prefs_window.AmazePrefsState(panel.pane.prefs, pane=panel.pane)
    state.pick_library(folder)
    if user and any(row["text"] == user for row in state.userOptions):
        pick_user(state, user)
    elif user or not state.getPref(prefs_window.USER):
        state.create_user(user or "Tester")
    with mock.patch.object(prefs.Prefs, "save", persistence._Persistence.save):    # a switch re-reads it
        state.apply()
    return state.changeCount == 0    # a pick Apply could not open stays pending


def dispose_panel(panel) -> None:
    """The fixture's deleteLater, tolerating a panel the test already destroyed."""
    try:
        panel.deleteLater()
    except RuntimeError:
        pass                     # already gone, which is the point


def finish_imports(timeout=60.0, works=None) -> None:
    """Run Houdini's loop until every work of the queue `works`, online imports by default, has ended."""
    from amaze.core import background
    works = works or background.works
    if not pump_until(lambda: not works.busy() and not works._cancelled and works._thread is None, timeout):
        raise AssertionError("background work did not end in %s s" % timeout)


def import_into_library(record, source, resolution, model, preferences, renderer="Karma", **how):
    """One record fetched and saved at once, as an online import does it in two steps: (ok, why)."""
    from amaze.core import matx_import
    try:
        fetched = matx_import.fetch_for_library(record, source, resolution, renderer)
    except matx_import.NotFetched as exc:
        return False, str(exc)
    return matx_import.save_fetched(fetched, model, preferences, renderer, **how)


def stop_panel_workers(panel) -> None:
    """Every thread a panel may have started, stopped as quitting would. ▸p/harness-isolation"""
    from amaze.core import background, matx_library, thumbnails

    for works in (background.works, background.library_works, background.checks):
        works.cancel(now=True)
        finish_imports(works=works)
    try:
        model = getattr(panel.pane, "matx_online_model", None)
    except RuntimeError:
        model = None             # the panel is already deleted
    if model is not None:
        try:
            model.withdraw()
        except Exception:                                # noqa: BLE001
            pass
    matx_library.engine.shutdown()
    try:
        thumbnails.engine.shutdown()
    except Exception:                                    # noqa: BLE001
        pass
    try:
        flush_pending_saves()
    except Exception:                                    # noqa: BLE001
        pass
    try:
        from amaze.core import model_registry
        held = model_registry.registered(panel.pane.prefs)
        if held is not None:
            held.unwatch_scene()    # its set's Houdini callback, which no later test may receive
    except Exception:                                    # noqa: BLE001
        pass


def section_files() -> list:
    """Every section file's path relative to the package, `sections/base.py` first."""
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    names = sorted(name for name in os.listdir(os.path.join(root, "sections"))
                   if name.endswith(".py") and name != "__init__.py")
    return ["sections/" + name for name in sorted(names, key=lambda name: name != "base.py")]

def section_classes() -> dict:
    """{class name: class} for every Section class, base classes included, across the section files."""
    from amaze.sections import base, code, color, file, material, node, online
    return {name: value for module in (base, material, node, code, color, file, online)
            for name, value in vars(module).items()
            if isinstance(value, type) and issubclass(value, base.Section)}


def section_class(name: str):
    """The Section class called `name`, from whichever section file holds it."""
    return section_classes()[name]

def art_colours(name: str) -> set:
    """Every colour an SVG in ui/ declares, so tests avoid literal hexes. ▸p/harness-isolation"""
    import os
    import re

    path = os.path.join(
        os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
        "ui", name if name.endswith(".svg") else name + ".svg")
    with open(path, encoding="utf-8") as handle:
        body = handle.read().lower()
    found = set(re.findall(r'(?:fill|stroke)="(#[0-9a-f]{3,8})"', body))
    found |= set(re.findall(r'(?<![-\w])(?:fill|stroke)\s*:\s*(#[0-9a-f]{3,8})', body))    # style-declared paints too: style outranks the presentation attribute ▸r/svg-style-overrides
    return {c for c in found if c != "none"}
