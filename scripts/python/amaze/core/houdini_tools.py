"""Houdini's command-line tools, iconvert, iinfo and ginfo, run as a child process with a timeout."""

import locale
import subprocess
import tempfile
import threading
import time

from PySide6 import QtCore

from amaze.core import debug
from amaze.helpers import hostos

CANCELLED = "cancelled"    # what `run` answers besides a tool's own error text
TIMED_OUT = "timed out"
ABANDONED = "timed out, and its child outlived the kill - the file's reads are stuck"
FAILED_TO_START = "failed to start"
UNFINISHED = (TIMED_OUT, ABANDONED, FAILED_TO_START)    # the tool gave no verdict on the file

POLL_SECONDS = 0.1    # how often a running tool's exit and the cancel callback are read
KILL_GRACE_SECONDS = 0.5    # how long a killed tool may take to exit before it is abandoned

_ABANDONED: list = []    # killed tools still running after the grace; `_collect_abandoned` drops them
_ABANDONED_GUARD = threading.Lock()    # tools run on several worker threads


def _spawn(program: str, args: list, errors, output=subprocess.DEVNULL):
    """Start a tool with its stderr in `errors`; posix_spawn on macOS. ▸r/qprocess-sigchld"""
    live = QtCore.QProcessEnvironment.systemEnvironment()    # os.environ misses what Houdini set later
    return subprocess.Popen(
        [program] + list(args), stdin=subprocess.DEVNULL, stdout=output,
        stderr=errors, env={key: live.value(key) for key in live.keys()},
        close_fds=not hostos.is_macos(),    # False is what makes Python use posix_spawn there
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))    # Windows: no console


def run(program: str, args: list, timeout_ms: int, cancelled=None,
        output=subprocess.DEVNULL) -> tuple:
    """(True, "") or (False, why): CANCELLED, one of UNFINISHED, or `exit N: <stderr>`."""
    _collect_abandoned()
    with tempfile.TemporaryFile() as errors:    # a file, so a tool that writes much never blocks on a pipe
        try:
            process = _spawn(program, args, errors, output)
        except OSError as exc:
            debug.event("convert", "a Houdini tool did not start", program=program, error=str(exc))
            return False, FAILED_TO_START
        deadline = time.monotonic() + timeout_ms / 1000.0
        while True:
            try:
                code = process.wait(POLL_SECONDS)    # asks the system about this one child
                break
            except subprocess.TimeoutExpired:
                pass
            if cancelled is not None and cancelled():
                _stop(process)
                return False, CANCELLED
            if time.monotonic() >= deadline:
                debug.event("convert", "a Houdini tool hit its timeout",    # the FULL path ▸r/conversion-internals
                            program=program, args=args, timeout_ms=timeout_ms)
                return False, TIMED_OUT if _stop(process) else ABANDONED
        if code == 0:
            return True, ""
        errors.seek(0)
        stderr = text_of(errors.read()).strip()
    return False, f"exit {code}: {stderr}"


def text_of(raw: bytes) -> str:
    """A Houdini tool's output as text: the ANSI codepage on Windows ▸r/conversion-internals"""
    try:
        return raw.decode(locale.getpreferredencoding(False))
    except (UnicodeDecodeError, LookupError):
        return raw.decode("utf-8", "replace")


def _stop(process) -> bool:
    """Kill a tool; True once it has exited, False when it is kept in `_ABANDONED`."""
    if _gone_after_kill(process):
        return True
    with _ABANDONED_GUARD:
        _ABANDONED.append(process)
    debug.event("convert", "helper kept in _ABANDONED until it exits",
                program=process.args[0], args=list(process.args[1:]))
    return False


def _gone_after_kill(process) -> bool:
    """Kill, then wait KILL_GRACE_SECONDS for the exit; a child in a stuck read outlives it."""
    try:
        process.kill()
        process.wait(KILL_GRACE_SECONDS)
    except subprocess.TimeoutExpired:
        return False
    except OSError:
        pass    # it had exited already
    return True


def _collect_abandoned() -> None:
    """Drop from `_ABANDONED` every tool that has exited since it was put there."""
    with _ABANDONED_GUARD:
        _ABANDONED[:] = [process for process in _ABANDONED if process.poll() is None]
