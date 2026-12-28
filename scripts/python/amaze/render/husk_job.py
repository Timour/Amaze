"""Material thumbnails rendered by ONE husk in the background, a frame each. ▸r/husk-startup"""
import atexit
import collections
import os
import queue
import shutil
import subprocess
import threading
import time
import types

import hou
from PySide6 import QtCore

from amaze import conversion
from amaze.core import debug, guard, library_files, renders, versions, workers
from amaze.helpers import hostos

DELEGATES ={"Karma": "BRAY_HdKarma", "Octane": "HdOctaneRendererPlugin",
             "Redshift": "HdRedshiftRendererPlugin"}    # ▸r/redshift-thumbnail-paths
RESTART_EVERY = {"Octane": 1}    # Octane keeps frame 1's material unless restarted
KILL_AFTER = 5.0    # seconds a husk may outlive its terminate ▸r/redshift-thumbnail-paths
STALL_SECONDS = 600    # silent this long, a husk is killed; finished tiles are kept ▸r/redshift-thumbnail-stall
LOCAL_DATA = {"Redshift": "REDSHIFT_LOCALDATAPATH"}    # a renderer's cache and log, Amaze's own in every husk
PLUGIN_FILES = {"Redshift": "redshift4houdini.*", "Octane": "Houdini_Octane*"}    # ▸r/husk-startup
PROGRESS = "ALF_PROGRESS"
DONE = "AMAZE_FRAME_DONE"
FIRST_FRAME = 1    # the frame husk starts at: a file's picture is its stage at this time

PREFRAME = '''from pxr import UsdShade
import hou
_prims = %(prims)r
_mat = UsdShade.Material(stage.GetPrimAtPath(_prims[int(hou.frame()) - 1]))
UsdShade.MaterialBindingAPI.Apply(stage.GetPrimAtPath(%(ball)r)).Bind(
    _mat, UsdShade.Tokens.weakerThanDescendants)
'''

POSTFRAME = '''import os
import hou
_frame = int(hou.frame())
for _name in ("frame.%%04d.exr" %% _frame, "frame.$F4.exr"):    # Karma expands $F4, Octane not
    _path = os.path.join(%(dir)r, _name)
    if os.path.exists(_path):
        os.replace(_path, os.path.join(%(dir)r, "f%%d.exr" %% _frame))
        break
print("%(done)s %%d" %% _frame, flush=True)
'''


def local_data_path(renderer: str) -> str:
    """A `renderer` husk's own cache and log folder, under Amaze's cache ▸r/redshift-thumbnail-stall"""
    path = os.path.join(hostos.cache_root(), renderer.lower())
    os.makedirs(path, exist_ok=True)
    return path


def _script_arg(path: str) -> str:
    """husk splits a script argument like a command line, so a path with a space is quoted."""
    return '"%s"' % path if any(c.isspace() for c in path) else path


class HuskJob(QtCore.QObject):
    """One husk: frame N renders `frames[N-1]`, an (asset_id, png_path) pair."""

    progressed = QtCore.Signal(int, int)    # (percent, 100) as husk reports it
    frameDone = QtCore.Signal(int)    # a 1-based frame whose EXR is in place
    finished = QtCore.Signal(str)    # "done", "cancelled" or "failed: <why>"

    def __init__(self, batch: dict, job_dir: str, frames: list) -> None:
        super().__init__()
        self.batch = batch
        self.renderer = batch["renderer"]
        self.job_dir = job_dir
        self.frames = list(frames)
        self.versions = {}    # asset id -> the version its picture is of, once another took its place; 0: none
        self.status = ""
        self._proc = None
        self._lines = queue.Queue()    # husk's output lines from the reader, then None at husk's exit
        self._reader = None
        self._stop_reading = threading.Event()
        self._tail = collections.deque(maxlen=30)
        self._done = set()    # the frames the post-frame script reported done
        self._timer = None
        self._cancelled = False
        self._stop_reason = ""    # "cancelled", or what the watchdog found
        self._last_line = 0.0    # when husk last printed anything
        self._terminated_at = None    # when it was asked to stop
        self._finished = False

    def exr(self, frame: int) -> str:
        return os.path.join(self.job_dir, "f%d.exr" % frame)

    def tiles_left(self) -> list:
        """The asset of each frame not done, in order; None where its tile gets no picture of it."""
        if self._cancelled:
            return []
        return [None if asset_id in self.versions else asset_id
                for frame, (asset_id, _png) in enumerate(self.frames, FIRST_FRAME) if frame not in self._done]

    def command(self) -> list:
        """husk's arguments: the frames, both scripts, progress lines, the stage."""
        prefr = os.path.join(self.job_dir, "preframe.py")
        postfr = os.path.join(self.job_dir, "postframe.py")
        cmd = [os.path.join(hou.getenv("HFS"), "bin", "husk"), "-V", "1a",
               "-R", DELEGATES[self.renderer],
               "--purpose", "geometry,render", "--complexity", "veryhigh",    # the ROP's own
               "-f", str(FIRST_FRAME), "-n", str(len(self.frames)),
               "--postframe-script", _script_arg(postfr),
               "-o", os.path.join(self.job_dir, "frame.$F4.exr")]
        if self.batch.get("ball"):    # the script that binds each frame's material
            cmd += ["--preframe-script", _script_arg(prefr)]
        restart = RESTART_EVERY.get(self.renderer)
        if restart:
            cmd += ["--restart-delegate", str(restart)]
        return cmd + [self.batch["usd"]]

    def environment(self) -> dict:
        """Houdini's own, read live as its USD Render ROP passes it ▸r/husk-foreign-shader-plugins"""
        live = QtCore.QProcessEnvironment.systemEnvironment()    # os.environ misses what Houdini set later
        env = {key: live.value(key) for key in live.keys()}
        for renderer, variable in LOCAL_DATA.items():    # its plugin starts in every husk ▸r/render-in-session
            env[variable] = local_data_path(renderer)    # separate from the session's own
        others = [files for renderer, files in PLUGIN_FILES.items() if renderer != self.renderer]
        others += [env["HOUDINI_DSO_EXCLUDE_PATTERN"]] if env.get("HOUDINI_DSO_EXCLUDE_PATTERN") else []
        env["HOUDINI_DSO_EXCLUDE_PATTERN"] = "{%s}" % ",".join(others)    # only its own renderer starts
        return env

    def _write_scripts(self) -> None:
        if self.batch.get("ball"):    # a USD file's stage binds nothing: no pre-frame script ▸r/usd-file-facts
            with open(os.path.join(self.job_dir, "preframe.py"), "w", encoding="utf-8",
                      newline="\n") as fh:    # husk reads Python source as UTF-8, and a prim or a path may not be ASCII
                fh.write(PREFRAME % {"prims": self.batch["prims"], "ball": self.batch["ball"]})
        with open(os.path.join(self.job_dir, "postframe.py"), "w", encoding="utf-8",
                  newline="\n") as fh:
            fh.write(POSTFRAME % {"dir": self.job_dir, "done": DONE})

    def _spawn(self) -> None:
        """husk starts outside the job folder, writing to a pipe ▸r/job-folder-held"""
        self._write_scripts()
        self._proc = subprocess.Popen(    # a process husk starts inherits its folder and its output
            self.command(), stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
            env=self.environment(), cwd=local_data_path(self.renderer),
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))    # Windows: no console
        os.set_blocking(self._proc.stdout.fileno(), False)    # a read returns what the pipe holds
        debug.event("thumb", "husk started", renderer=self.renderer,
                    frames=len(self.frames), pid=self._proc.pid)
        self._last_line = time.monotonic()
        self._reader = threading.Thread(target=self._read, daemon=True)
        workers.start(self._reader)

    def _read(self) -> None:
        """The reader thread: each line husk writes onto the queue, then None once husk has exited."""
        fd, partial = self._proc.stdout.fileno(), b""
        while not self._stop_reading.is_set():
            exited = self._proc.poll() is not None    # asked first: the pipe then holds all husk wrote
            try:
                chunk = os.read(fd, 65536)
            except BlockingIOError:    # nothing written since the last read
                chunk = b""
            except OSError:    # the pipe was closed
                return
            if chunk:
                *lines, partial = (partial + chunk).split(b"\n")
                for raw in lines:
                    self._lines.put(raw.decode(errors="replace").rstrip())
            elif exited:    # not the pipe's end: a process husk started may hold it open
                break
            else:
                time.sleep(0.01)
        if partial:
            self._lines.put(partial.decode(errors="replace").rstrip())
        self._lines.put(None)

    def start(self) -> None:
        """In the background: the main thread handles the reader's lines on a timer."""
        self._spawn()
        self._timer = QtCore.QTimer(self)
        self._timer.timeout.connect(self._drain)
        self._timer.start(100)

    def run_blocking(self) -> None:
        """With no event loop (hython, tests): the same lines, handled as they come."""
        self._spawn()
        while not self._take_lines(wait=1.0):
            self._watch()
        self._finish()

    def _take_lines(self, wait: float = 0.0) -> bool:
        """Each queued line handled, the first waited for up to `wait` seconds; True at husk's exit."""
        while True:
            try:
                line = self._lines.get(timeout=wait) if wait else self._lines.get_nowait()
            except queue.Empty:
                return False
            if line is None:
                return True
            self._handle(line)
            wait = 0.0

    def cancel(self, why: str = "cancelled") -> None:
        self._cancelled = True
        self._stop_reason = self._stop_reason or why
        if self._proc is not None and self._proc.poll() is None:
            self._proc.terminate()    # husk stops within 0.05 s ▸r/husk-startup
            self._terminated_at = time.monotonic()

    def _watch(self) -> None:
        """Kill a husk that ignored its terminate, or went silent."""
        if self._proc is None or self._finished or self._proc.poll() is not None:
            return
        now = time.monotonic()
        if self._terminated_at is not None:
            if now - self._terminated_at > KILL_AFTER:
                self._proc.kill()
                debug.event("thumb", "husk killed", renderer=self.renderer,
                            pid=self._proc.pid, why=self._stop_reason)
        elif now - self._last_line > STALL_SECONDS:
            debug.event("thumb", "husk stalled", renderer=self.renderer, pid=self._proc.pid,
                        quiet_s=int(now - self._last_line), done=len(self._done),
                        frames=len(self.frames))
            debug.note("%s thumbnail render stopped: husk printed nothing for %d minutes. "
                       "The tiles it did not finish keep their old picture"
                       % (self.renderer, STALL_SECONDS // 60))
            self.cancel("stalled")

    def _drain(self) -> None:
        if self._take_lines():    # read first, so a line that waited counts before the silence does
            self._timer.stop()
            self._finish()
        else:
            self._watch()

    def batch_percent(self, frame_percent: int) -> int:
        """The whole batch's percent: the frames done, plus this frame's share of the rest."""
        total = max(1, len(self.frames))
        return min(100, int((len(self._done) * 100 + frame_percent) / total))

    def _handle(self, line: str) -> None:
        self._last_line = time.monotonic()
        self._tail.append(line)
        if line.startswith(PROGRESS):    # husk counts each frame from 0 to 100; the bar must not
            try:
                self.progressed.emit(self.batch_percent(int(line.split()[1].rstrip("%"))), 100)
            except (IndexError, ValueError):
                pass
        elif line.startswith(DONE):
            try:
                frame = int(line.split()[1])
            except (IndexError, ValueError):
                return
            self._done.add(frame)
            self.frameDone.emit(frame)

    def _finish(self) -> None:
        """All frames done is success, any exit code: 22.0.482's husk exits 139 after the last."""
        if self._finished:
            return
        self._finished = True
        code = self._proc.returncode    # set: the reader ends once it saw husk exited
        if self._cancelled:
            self.status = ("cancelled" if self._stop_reason == "cancelled"
                           else "failed: " + self._stop_reason)
        elif code != 0 and len(self._done) < len(self.frames):
            self.status = "failed: husk exit %d" % code
            debug.event("thumb", "husk failed", renderer=self.renderer, code=code,
                        tail=list(self._tail))
            debug.note("%s thumbnail render stopped (husk exit %d) - the tiles it did not "
                       "finish keep their old picture" % (self.renderer, code))
        else:
            self.status = "done"
        debug.event("thumb", "husk finished", renderer=self.renderer, status=self.status,
                    code=code)
        self.finished.emit(self.status)

    def discard(self) -> None:
        if self._timer is not None:
            self._timer.stop()    # a discarded job has nothing left to read
        self._stop_reading.set()
        if self._reader is not None:
            self._reader.join(1.0)    # it ends within one read, before its pipe is closed
        if self._proc is not None:
            self._proc.stdout.close()
        shutil.rmtree(self.job_dir, ignore_errors=True)

    def stop(self, timeout: float = KILL_AFTER) -> None:
        """Cancel, wait for husk to exit, kill it if it will not, then discard: for quitting."""
        self.cancel()
        if self._proc is not None:
            try:
                self._proc.wait(timeout=timeout)
            except subprocess.TimeoutExpired:
                self._proc.kill()    # a stuck Redshift husk outlived a terminate by 35 min once
                debug.event("thumb", "husk killed at stop", pid=self._proc.pid)
                try:
                    self._proc.wait(timeout=timeout)
                except subprocess.TimeoutExpired:    # its files may still be open: the folder is kept
                    debug.event("thumb", "husk outlived its stop", pid=self._proc.pid)
        self.discard()


class Jobs(QtCore.QObject):
    """The single queue of thumbnail husk jobs, run one at a time."""

    activeChanged = QtCore.Signal(bool)
    progressed = QtCore.Signal(int, int)
    thumbnailWritten = QtCore.Signal(str)    # the asset id whose PNG was just written

    def __init__(self) -> None:
        super().__init__()
        self._waiting = []
        self._running = None

    def busy(self) -> bool:
        return self._running is not None or bool(self._waiting)

    def submit(self, job: HuskJob, blocking: bool = False) -> None:
        """Run `job` after any before it; `blocking` runs it here and now (no event loop)."""
        job.progressed.connect(self.progressed)
        job.frameDone.connect(lambda frame, job=job: self._frame_done(job, frame))
        if blocking:
            self.activeChanged.emit(True)
            try:
                job.run_blocking()
            finally:
                job.discard()
                self.activeChanged.emit(self.busy())
            return
        job.finished.connect(lambda status, job=job: self._job_finished(job))
        self._waiting.append(job)
        if self._running is None:
            self._next()
        else:
            self._tell_renders()

    def _tell_renders(self) -> None:
        """Tell the grids which tiles are left: the frame husk is on first, then those after it."""
        now = self._running.tiles_left() if self._running is not None else []
        renders.tiles.tell(renders.HUSK, (now or [None]) + [    # None: husk is on no frame
            asset_id for job in self._waiting for asset_id in job.tiles_left()])

    def cancel(self) -> None:
        """Stop the running husk and drop the waiting ones; finished thumbnails stay."""
        waiting, self._waiting = self._waiting, []
        for job in waiting:
            job.discard()
        if self._running is not None:
            self._running.cancel()
        self._tell_renders()

    def _submitted(self) -> list:
        """The jobs not finished yet, the running one included."""
        return [job for job in self._waiting + [self._running] if job is not None]

    def keep_for(self, asset_id: str, version: int) -> None:
        """`asset_id` held `version` until now: the pictures of the jobs so far are that version's."""
        for job in self._submitted():
            job.versions.setdefault(asset_id, version)    # an earlier switch already named its own
        self._tell_renders()

    def forget(self, asset_id: str, version: int) -> None:
        """`asset_id`, which holds `version`, has a newer picture: the jobs so far write none for it."""
        for job in self._submitted():
            if job.versions.get(asset_id, version) == version:    # not one kept for another version
                job.versions[asset_id] = 0
        self._tell_renders()

    def _next(self) -> None:
        if not self._waiting:
            self._running = None
            self._tell_renders()
            self.activeChanged.emit(False)
            return
        self._running = self._waiting.pop(0)
        self._tell_renders()
        self.activeChanged.emit(True)
        try:
            self._running.start()
        except OSError as exc:    # no husk to start: log a note, and start the next
            debug.event("thumb", "husk did not start", error=str(exc))
            debug.note("thumbnail render did not start: %s" % exc)
            self._running.discard()
            self._next()

    def _frame_done(self, job: HuskJob, frame: int) -> None:
        if not 1 <= frame <= len(job.frames):
            return
        asset_id, png = job.frames[frame - 1]
        exr = job.exr(frame)
        put = job.batch.get("put") or (    # a picture outside a library has its own way in
            lambda target, write: guard.put_rendered(target, write, job.batch.get("user", "")))
        version = job.versions.get(asset_id)
        if version is not None:    # another version took its place, or a newer picture did
            png = versions.picture_path(types.SimpleNamespace(
                dir=library_files.library_of_file(png)), asset_id, version)
        if png and os.path.exists(exr) and put(
                png, lambda scratch: bool(conversion.convert_one(
                    conversion.PICTURE, conversion.Item(exr, conversion.RENDER, asset_id), conversion.PNG,
                    {"path": scratch, "ocio": job.batch["ocio"]}))):
            self.thumbnailWritten.emit(asset_id)
        else:    # the tile keeps its old image: this log record is the only one
            debug.event("thumb", "frame done without a picture", asset_id=asset_id, frame=frame,
                        exr_found=os.path.exists(exr), renderer=job.renderer, version=version)
        try:
            os.remove(exr)
        except OSError:
            pass
        self._tell_renders()

    def _job_finished(self, job: HuskJob) -> None:
        job.discard()
        if job is self._running:
            self._next()

    def stop_now(self) -> None:
        """At Houdini's exit: no husk keeps running after it, and no job folder is left."""
        waiting, self._waiting = self._waiting, []
        for job in waiting:
            job.discard()
        if self._running is not None:
            self._running.stop()


jobs = Jobs()
atexit.register(jobs.stop_now)
