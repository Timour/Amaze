"""Material thumbnails rendered by ONE husk in the background, a frame each. ▸r/husk-startup"""
import atexit
import collections
import os
import shutil
import subprocess
import time

import hou
from PySide6 import QtCore

from amaze.core import debug, guard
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
LOG = "husk.log"    # husk's output: whole once husk exits, whatever its children hold open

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
        self.status = ""
        self._proc = None
        self._log = None    # husk's output, read as it grows
        self._partial = b""    # the log's last line, until its newline is written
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

    def command(self) -> list:
        """husk's arguments: the frames, both scripts, progress lines, the stage."""
        prefr = os.path.join(self.job_dir, "preframe.py")
        postfr = os.path.join(self.job_dir, "postframe.py")
        cmd = [os.path.join(hou.getenv("HFS"), "bin", "husk"), "-V", "1a",
               "-R", DELEGATES[self.renderer],
               "--purpose", "geometry,render", "--complexity", "veryhigh",    # the ROP's own
               "-f", "1", "-n", str(len(self.frames)),
               "--preframe-script", _script_arg(prefr),
               "--postframe-script", _script_arg(postfr),
               "-o", os.path.join(self.job_dir, "frame.$F4.exr")]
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
        with open(os.path.join(self.job_dir, "preframe.py"), "w", encoding="utf-8",
                  newline="\n") as fh:    # husk reads Python source as UTF-8, and a prim or a path may not be ASCII
            fh.write(PREFRAME % {"prims": self.batch["prims"], "ball": self.batch["ball"]})
        with open(os.path.join(self.job_dir, "postframe.py"), "w", encoding="utf-8",
                  newline="\n") as fh:
            fh.write(POSTFRAME % {"dir": self.job_dir, "done": DONE})

    def _spawn(self) -> None:
        self._write_scripts()
        log = os.path.join(self.job_dir, LOG)
        with open(log, "wb") as out:    # husk holds its own handle
            self._proc = subprocess.Popen(
                self.command(), stdout=out, stderr=subprocess.STDOUT,
                env=self.environment(), cwd=self.job_dir,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))    # Windows: no console
        self._log = open(log, "rb")
        debug.event("thumb", "husk started", renderer=self.renderer,
                    frames=len(self.frames), pid=self._proc.pid)
        self._last_line = time.monotonic()

    def _new_lines(self, ended: bool) -> list:
        """The lines husk wrote since the last call; once it has `ended`, its unfinished last one too."""
        *lines, self._partial = (self._partial + self._log.read()).split(b"\n")
        if ended and self._partial:
            lines.append(self._partial)
        return [raw.decode(errors="replace").rstrip() for raw in lines]

    def start(self) -> None:
        """In the background: the main thread reads the log on a timer."""
        self._spawn()
        self._timer = QtCore.QTimer(self)
        self._timer.timeout.connect(self._drain)
        self._timer.start(100)

    def run_blocking(self) -> None:
        """With no event loop (hython, tests): the same lines, read each second or at husk's exit."""
        self._spawn()
        ended = False
        while not ended:
            try:
                self._proc.wait(timeout=1.0)
            except subprocess.TimeoutExpired:
                pass
            ended = self._read_log()
        self._finish()

    def _read_log(self) -> bool:
        """Each line husk wrote since the last read handled; whether husk has exited."""
        ended = self._watch()    # asked first: after husk's exit the log holds all it wrote
        for line in self._new_lines(ended):
            self._handle(line)
        return ended

    def cancel(self, why: str = "cancelled") -> None:
        self._cancelled = True
        self._stop_reason = self._stop_reason or why
        if self._proc is not None and self._proc.poll() is None:
            self._proc.terminate()    # husk stops within 0.05 s ▸r/husk-startup
            self._terminated_at = time.monotonic()

    def _watch(self) -> bool:
        """Kill a husk that ignored its terminate, or went silent; True once husk has exited."""
        if self._proc is None or self._finished:
            return self._finished
        if self._proc.poll() is not None:
            return True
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
        return False

    def _drain(self) -> None:
        if self._read_log():
            self._timer.stop()
            self._finish()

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
        code = self._proc.returncode    # set: the job finishes once _watch sees husk exited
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
        if self._log is not None:
            self._log.close()    # Windows removes no file that is open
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

    def cancel(self) -> None:
        """Stop the running husk and drop the waiting ones; finished thumbnails stay."""
        waiting, self._waiting = self._waiting, []
        for job in waiting:
            job.discard()
        if self._running is not None:
            self._running.cancel()

    def _next(self) -> None:
        if not self._waiting:
            self._running = None
            self.activeChanged.emit(False)
            return
        self._running = self._waiting.pop(0)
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
        from amaze import preview
        if os.path.exists(exr) and guard.put_rendered(
                png, lambda scratch: preview.exr_to_png(exr, scratch, job.batch["ocio"], asset_id),
                job.batch.get("user", "")):
            self.thumbnailWritten.emit(asset_id)
        else:    # the tile keeps its old image: this log record is the only one
            debug.event("thumb", "frame done without a picture", asset_id=asset_id,
                        frame=frame, exr_found=os.path.exists(exr), renderer=job.renderer)
        try:
            os.remove(exr)
        except OSError:
            pass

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
