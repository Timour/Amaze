"""The debug engine: a structured session log, off unless asked for. ▸o/debug-engine"""

from __future__ import annotations

import datetime
import json
import os
import platform
import shutil
import sys
import threading
import time
import traceback
from contextlib import contextmanager

from amaze.helpers import hostos

DEFAULT_DIR = os.environ.get("AMAZE_LOG_DIR", "").strip() or hostos.log_root()
DEFAULT_NAME = "amaze_debug.jsonl"

import atexit  # noqa: E402 - registered once, below the log path setup

MAX_BYTES = 32 * 1024 * 1024

_enabled = False
_path = os.path.join(DEFAULT_DIR, DEFAULT_NAME)
_session = ""
_seq = 0
_excepthook_installed = globals().get("_excepthook_installed", False)
_crash_counts: dict = globals().get("_crash_counts", {})    # kept across a module reload, like the two counters below

REPEAT_VERBATIM = 5
REPEAT_MARKER_EVERY = 1000
REPEAT_DECAY_SECONDS = 300

_crash_recorded: dict = globals().get("_crash_recorded", {})
_crash_last_seen: dict = globals().get("_crash_last_seen", {})
_repeat_lock = globals().get("_repeat_lock") or threading.RLock()    # the three counters, together; re-entrant


def _repeat_key(kind: str, exc_type_name: str, tb_text: str) -> str:
    """One failure's key: its kind, its type and the file and line that raised it."""
    frames = [line.strip() for line in tb_text.splitlines() if line.lstrip().startswith('File "')]
    frame = frames[-1] if frames else ""    # the innermost frame: never the caret line below it
    return "%s|%s|%s" % (kind, exc_type_name, frame)


def _repeat_check(kind: str, exc_type_name: str, tb_text: str):
    """Rate-limit an identical, repeating failure; (record_it, count). ▸o/debug-engine"""
    key = _repeat_key(kind, exc_type_name, tb_text)
    with _repeat_lock:    # never `_write_lock`: `_flush_repeat` takes that one inside
        now = time.monotonic()
        last = _crash_last_seen.get(key)
        if last is not None and now - last > REPEAT_DECAY_SECONDS:
            _flush_repeat(key)
            _crash_counts.pop(key, None)
            _crash_recorded.pop(key, None)
        _crash_last_seen[key] = now

        count = _crash_counts.get(key, 0) + 1
        _crash_counts[key] = count
        if count <= REPEAT_VERBATIM:
            _crash_recorded[key] = _crash_recorded.get(key, 0) + 1
            return True, count
        power_of_ten = count == 10 ** (len(str(count)) - 1)
        if power_of_ten or count % REPEAT_MARKER_EVERY == 0:
            _crash_recorded[key] = _crash_recorded.get(key, 0) + 1
            return True, count
        return False, count


def _suppressed_for(kind: str, exc_type_name: str, tb_text: str, count: int) -> int:
    """How many of this key's occurrences never reached the log - counted, never inferred."""
    key = _repeat_key(kind, exc_type_name, tb_text)
    return max(count - _crash_recorded.get(key, 0), 0)


def _record_crash(kind: str, exc_type_name: str, tb_text: str, msg: str,
                  data: dict) -> None:
    """Write one exception record unless `_repeat_check` rate-limits it; a repeat includes its counts."""
    keep, count = _repeat_check(kind, exc_type_name, tb_text)
    if not keep:
        return
    data = dict(data)
    if count > REPEAT_VERBATIM:
        data["repeat_count"] = count
        data["suppressed"] = _suppressed_for(kind, exc_type_name, tb_text,
                                             count)
    _write({"cat": "exception", "msg": msg, "data": data,
            "traceback": tb_text})


def _flush_repeat(key: str) -> None:
    """Write a key's exact total, in the key's category so ordinary events never count as crashes."""
    count = _crash_counts.get(key)
    if not count:
        return
    recorded = _crash_recorded.get(key, 0)
    if count <= REPEAT_VERBATIM:
        return
    kind, _, rest = key.partition("|")
    exc_name, _, frame = rest.partition("|")
    _ensure_session()
    cat = "flood"
    if kind.startswith("event:"):
        cat = kind.split(":", 1)[1].strip() or "flood"
    elif kind:
        cat = kind.strip()
    _write({
        "cat": cat,
        "msg": "%s: %s (final count)" % (kind, exc_name),
        "data": {
            "repeat_count": count,
            "suppressed": count - recorded,
            "frame": frame,
        },
    })


def flush_repeats() -> None:
    """Every rate-limited failure's final count, registered at exit."""
    for key in list(_crash_counts):
        try:
            _flush_repeat(key)
        except Exception:               # noqa: BLE001 - never block exit
            pass
        _crash_counts.pop(key, None)
        _crash_recorded.pop(key, None)
_previous_excepthook = globals().get("_previous_excepthook")
_installed = globals().get("_installed", False)
_rotation_blocked = False

_pass_spent: dict = globals().get("_pass_spent", {})


def begin_pass(name: str) -> None:
    """Start a pass, giving its per-item records a fresh allowance."""
    _pass_spent[name] = 0


def pass_budget(name: str, cap: int) -> bool:
    """True while this pass may still record a per-item diagnostic; `begin_pass` refreshes it."""
    if _pass_spent.get(name, 0) >= cap:
        return False
    _pass_spent[name] = _pass_spent.get(name, 0) + 1
    return True


def guarded(where: str):
    """Wrap a Qt slot: PySide SWALLOWS its exceptions, so record always - crash tier - then re-raise."""
    def _wrap(fn):
        import functools

        @functools.wraps(fn)
        def _inner(*args, **kwargs):
            try:
                return fn(*args, **kwargs)
            except Exception:
                exc_type, exc_value, exc_tb = sys.exc_info()
                _ensure_session()
                tb_text = "".join(
                    traceback.format_exception(exc_type, exc_value, exc_tb)
                )
                _record_crash("slot:%s" % where, exc_type.__name__, tb_text,
                              "slot crash in %s: %s"
                              % (where, exc_type.__name__),
                              {"value": str(exc_value)})
                raise
        return _inner
    return _wrap


def probe() -> dict:
    """Live log state; a `module_id` unlike the header's means two module copies ▸r/module-reload"""
    return {
        "module_id": id(sys.modules.get(__name__)),
        "module_name": __name__,
        "enabled": _enabled,
        "session_id": _session,
        "path": _path,
    }


class ExportRefused(Exception):
    """The export could not be made; carries the reason."""


def export_log(dest_dir: str) -> str:
    """Snapshot the log into `dest_dir` as amaze-...-<stamp>.jsonl; raises ExportRefused."""
    source = log_path()
    if not dest_dir:
        raise ExportRefused("No destination folder was chosen.")
    if not os.path.exists(source):
        raise ExportRefused(
            "There is no log yet at %s - turn Debug Mode on, reproduce "
            "the problem, then export." % source)
    try:
        if os.path.getsize(source) == 0:
            raise ExportRefused(
                "The log exists but is empty - turn Debug Mode on and "
                "reproduce the problem first.")
    except OSError as exc:
        raise ExportRefused("Could not read the log: %s" % exc)

    try:
        version = _houdini_version_tag()
        stamp = datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
        name = "amaze-%s-%s-hou%s-%s.jsonl" % (
            hostos.machine_name(), hostos.os_tag(), version, stamp)
        os.makedirs(dest_dir, exist_ok=True)
        target = _copy_beside_others(source, dest_dir, name)
    except OSError as exc:
        raise ExportRefused(
            "Could not write to %s: %s" % (dest_dir, exc))
    event("prefs", "log exported",
          to=target, bytes=os.path.getsize(target))
    return target


def _copy_beside_others(source: str, dest_dir: str, name: str) -> str:
    """Copy `source` into a new file `name` in `dest_dir`, numbered past any file there; its path."""
    suffix = 0
    while True:
        target = os.path.join(dest_dir, name if not suffix else name[:-6] + "-%d.jsonl" % suffix)
        try:
            writing = open(target, "xb")    # made new, or it fails: never another file written over
        except FileExistsError:
            suffix += 1
            continue
        try:
            with writing, open(source, "rb") as reading:
                shutil.copyfileobj(reading, writing)
        except OSError:
            os.remove(target)    # a copy cut short is no export
            raise
        return target


def _houdini_version_tag() -> str:
    """The running Houdini version, filename-safe, or `unknown`."""
    try:
        return str(_ui.houdini_version()).replace(".", "-")
    except Exception:                                    # noqa: BLE001
        return "unknown"


def log_path() -> str:
    """Where the log is written (shown in Preferences)."""
    return _path


def _blank_slate(forget_alerts: bool = False) -> None:
    """Reset to the state of a new log file; only clear_log clears alerts ▸p/list-written-three-times"""
    global _session, _seq, _rotation_blocked
    _session = ""
    _seq = 0
    _rotation_blocked = False
    _crash_counts.clear()
    _crash_recorded.clear()
    _crash_last_seen.clear()
    if forget_alerts:
        _alerted.clear()


def clear_log() -> tuple:
    """Empty the log and start a new session in it; (ok, reason), reason empty on success."""
    try:
        if os.path.exists(_path):
            os.remove(_path)
    except OSError as exc:
        return False, str(exc)
    _blank_slate(forget_alerts=True)
    _ensure_session()
    return True, ""


def is_on() -> bool:
    """Guard expensive data-gathering at the call site with this."""
    return _enabled


def install() -> None:
    """Install the crash recorder once; it records uncaught exceptions with Debug Mode on or off."""
    global _installed
    if _installed:
        return
    _installed = True
    _install_excepthook()


def _ensure_session() -> None:
    """Start a session and write its header, if none has begun."""
    global _session
    if not _session:
        _session = datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
        _rotate()
        _write_session_header()


def configure(enabled: bool, path: str = "") -> None:
    """The user's verbose switch; a changed path starts a new file. Crash capture stays on."""
    global _enabled, _path
    was_on = _enabled
    enabled = bool(enabled)
    if path and path != _path:
        _path = path
        _blank_slate()
    elif path:
        _path = path
    if was_on and not enabled:
        event("session", "debug mode turned off")
    _enabled = enabled
    install()
    if _enabled and not _session:
        _ensure_session()
        event("session", "debug mode on")


def redirect(path: str) -> None:
    """Move the log to another file without touching Debug Mode."""
    global _path
    _path = str(path)
    _blank_slate()


def _rotate() -> None:
    global _rotation_blocked
    try:
        if not (os.path.exists(_path) and os.path.getsize(_path) > MAX_BYTES):
            return
    except OSError:
        return
    try:
        os.replace(_path, _path + ".1")
        return
    except OSError:
        pass
    # A Windows reader's handle blocks the rename; a deny-write one blocks this too ▸r/failed-write
    try:
        shutil.copyfile(_path, _path + ".1")
        open(_path, "w", encoding="utf-8", newline="\n").close()
    except OSError:
        _rotation_blocked = True


def _write(record: dict) -> None:
    """Every record's one way into the log; dropped once the log is full and cannot be rotated."""
    global _seq
    if _rotation_blocked:
        return
    with _write_lock:
        _seq += 1
        record["n"] = _seq
        _write_locked(record)
    _maybe_rotate_inline()


def _write_locked(record: dict) -> None:
    """The write itself; call with `_write_lock` held ▸r/platform-files"""
    record["t"] = round(
        datetime.datetime.now().timestamp(), 3
    )
    record["clock"] = datetime.datetime.now().strftime("%H:%M:%S.%f")[:-3]
    record["session"] = _session
    try:
        os.makedirs(os.path.dirname(_path), exist_ok=True)
        with open(_path, "a", encoding="utf-8", newline="\n") as handle:
            handle.write(json.dumps(record, default=_stringify) + "\n")
    except Exception:
        pass


_SIZE_CHECK_EVERY = 500

_write_lock = globals().get("_write_lock") or threading.Lock()


def _maybe_rotate_inline() -> None:
    """Enforce MAX_BYTES during a session, not only at its start."""
    if _seq % _SIZE_CHECK_EVERY:
        return
    try:
        if os.path.getsize(_path) > MAX_BYTES:
            _rotate()
    except OSError:
        pass


def _stringify(value):
    """Anything not JSON-native (hou.Node, QImage, Sdf.Path...) as its repr."""
    try:
        return str(value)
    except Exception:
        return "<unserialisable>"


def _app_version() -> str:
    """The released version, imported late because `debug` sits below `branding` in the import order."""
    try:
        from amaze import branding

        return str(branding.APP_VERSION)
    except Exception:                                       # noqa: BLE001
        return "unknown"


def _write_session_header() -> None:
    """The environment, once per session: build, Python, platform, Houdini, UI scales, renderers."""
    info = {
        "module_id": id(sys.modules.get(__name__)),
        "amaze_version": _app_version(),
        "python": sys.version.split()[0],
        "platform": platform.platform(),
        "amaze_env": os.environ.get("AMAZE", ""),
    }
    try:
        _ui.describe(info)    # fills in what it can before anything fails
    except Exception as exc:
        info["houdini_probe_failed"] = str(exc)
    info["debug_mode"] = _enabled
    _write({"cat": "session", "msg": "session start", "data": info})


def prefs_snapshot(preferences) -> None:
    """The complete settings state, always on; the restore source when settings.json is lost."""
    if preferences is None:
        return
    _ensure_session()
    data = {}
    try:
        refresh = getattr(preferences, "refresh_data", None)
        snapshot = refresh() if callable(refresh) else getattr(
            preferences, "data", {}
        )
        data.update(dict(snapshot or {}))
    except Exception as exc:
        data["snapshot_failed"] = str(exc)
    for key in ("dir", "view_mode"):
        try:
            data["live_" + key] = getattr(preferences, key)
        except Exception:
            pass
    try:
        data["live_section_filters"] = dict(
            getattr(preferences, "_section_filters", {}))
    except Exception:
        pass
    _write({"cat": "session", "msg": "preferences", "data": data})


def event(category: str, message: str, /, **data) -> None:
    """A structured entry, not written with Debug Mode off; **data may reuse category and message."""
    if not _enabled:
        return
    keep, count = _repeat_check("event:%s" % category, message, "")
    if not keep:
        return
    if count > REPEAT_VERBATIM:
        data = dict(data, repeat_count=count)
    _write({"cat": category, "msg": message, "data": data})


def ledger(category: str, message: str, /, **data) -> None:
    """An `event` never rate-limited: for a record that must appear once per occurrence."""
    if not _enabled:
        return
    _write({"cat": category, "msg": message, "data": data})


def note(message: str, /, **data) -> None:
    """Print `Amaze: ...` and record it; never prints on Windows ▸r/platform-files"""
    if _enabled:
        _write({"cat": "note", "msg": message, "data": data})
    _print(message)


def _print(message: str) -> None:
    """`Amaze: ...` to stdout, except on Windows, where a print opens the Console ▸r/platform-files"""
    try:
        from amaze.helpers import hostos
        if hostos.is_windows():
            return
    except Exception:                                    # noqa: BLE001
        pass
    print("Amaze: " + message)


_alerted: set = globals().get("_alerted", set())
_ui = globals().get("_ui")    # what `set_ui` was given, kept across a reload


def set_ui(ui) -> None:
    """Set the object that shows alerts and refusals and describes the host; until then, they print."""
    global _ui
    _ui = ui


def alert(message: str, /, key: str = "", **data) -> bool:
    """Show once per key, True if shown; pass a stable `key` ▸p/dialogs-interrupt ▸p/queue-time-needs"""
    stable = key or message
    if _enabled:
        _write({"cat": "alert", "msg": message,
                "data": dict(data, key=stable,
                             repeat=stable in _alerted)})
    if stable in _alerted:
        return False
    _alerted.add(stable)
    try:
        _ui.dialog(message)
        return True
    except Exception:                                    # noqa: BLE001 - no UI set, or no screen
        _print(message)
        return True


class Damage(str):
    """A refusal meaning the library is broken; `%` drops it, so wrap formatted text ▸p/refuse-vs-alert"""

    __slots__ = ()


_held = None    # the list `held_refusals` collects into while its block runs, else None


@contextmanager
def held_refusals():
    """Refusals made in the block are kept, not shown, as (reason, data); damage is still shown."""
    global _held
    outer, _held = _held, []
    try:
        yield _held
    finally:
        _held = outer


def refuse(reason: str, /, **data) -> bool:
    """Report that a user action failed, True when shown; repeats and never raises ▸p/refuse-vs-alert"""
    damage = isinstance(reason, Damage)
    if _held is not None and not damage:
        _held.append((reason, data))
        return False
    if _enabled:
        _write({"cat": "refuse", "msg": str(reason),
                "data": dict(data, damage=damage)})
    try:
        if damage:
            _ui.dialog(str(reason))
        else:
            _ui.status(str(reason))
        return True
    except Exception:                                    # noqa: BLE001 - no UI set, or no screen
        _print(str(reason))
        return True


def status(message: str, /) -> bool:
    """Show on the status line what a user action is doing, True when shown; never logged or raised."""
    try:
        _ui.status(str(message))
        return True
    except Exception:                                    # noqa: BLE001 - no UI set, or no screen
        return False


def exception(where: str, exc: BaseException | None = None, /, **data) -> None:
    """A full traceback for a handled exception, Debug-Mode gated."""
    if not _enabled:
        return
    text = traceback.format_exc() if exc is None else "".join(
        traceback.format_exception(type(exc), exc, exc.__traceback__)
    )
    _record_crash("handled:%s" % where,
                  type(exc).__name__ if exc is not None else "Exception",
                  text, where, data)


@contextmanager
def timed(category: str, message: str, /, **data):
    """Time a block and record the duration in `ms`, with `failed` set if it raised."""
    if not _enabled:
        yield
        return
    start = datetime.datetime.now()
    failed = None
    try:
        yield
    except BaseException as exc:      # noqa: BLE001 - re-raised below
        failed = exc
        raise
    finally:
        ms = (datetime.datetime.now() - start).total_seconds() * 1000.0
        payload = dict(data)
        payload["ms"] = round(ms, 1)
        if failed is not None:
            payload["failed"] = str(failed)
        _write({"cat": category, "msg": message, "data": payload})


def material_snapshot(shader, builder=None) -> dict:
    """A shading network's inputs and what drives each; `builder` flags promoted parms that differ."""
    if shader is None:
        return {}
    info = {}
    try:
        info["shader"] = shader.name()
        info["shader_type"] = shader.type().name()
        inputs = {}
        for name, source in zip(shader.inputNames(), shader.inputs()):  # zip stops at the connected prefix ▸r/inputs-contract
            parm = shader.parmTuple(name) or shader.parm(name)
            entry = {"driven_by": source.name() if source else None}
            if parm is not None:
                try:
                    entry["value"] = str(parm.eval())
                except Exception:
                    pass
            if builder is not None and source is not None and \
                    source.type().name() == "parameter":
                promoted = builder.parmTuple(name) or builder.parm(name)
                if promoted is not None:
                    try:
                        promoted_value = str(promoted.eval())
                        if promoted_value != entry.get("value"):
                            entry["promoted_DIFFERS"] = promoted_value
                    except Exception:
                        pass
            if source is not None or entry.get("value") not in (None, "(0.0,)"):
                inputs[name] = entry
        info["inputs"] = inputs
    except Exception as exc:
        info["snapshot_failed"] = str(exc)
    return info


def node_snapshot(node, depth: int = 1) -> dict:
    """A node's type, shader language, children and their wiring, `depth` levels down."""
    if node is None:
        return {}
    try:
        info = {
            "path": node.path(),
            "type": node.type().name(),
            "is_network": node.isNetwork(),
        }
        try:
            info["shader_language"] = node.shaderLanguageName()
        except Exception:
            pass
        for parm_name in ("shader_rendercontextname", "tabmenumask"):
            parm = node.parm(parm_name)
            if parm is not None:
                info[parm_name] = parm.eval()
        if depth > 0 and node.isNetwork():
            children = []
            for child in node.children():
                entry = {
                    "name": child.name(),
                    "type": child.type().name(),
                }
                try:
                    entry["inputs"] = [
                        i.name() if i else None for i in child.inputs()
                    ]
                except Exception:
                    pass
                children.append(entry)
            info["children"] = children
            info["child_count"] = len(children)
        return info
    except Exception as exc:
        return {"snapshot_failed": str(exc)}


def _install_excepthook() -> None:
    """Capture propagating exceptions; its state is kept across a reload ▸r/module-reload"""
    global _excepthook_installed, _previous_excepthook
    if _excepthook_installed:
        return
    if getattr(sys.excepthook, "__module__", "") == __name__:
        _excepthook_installed = True
        return
    _previous_excepthook = sys.excepthook

    def hook(exc_type, exc_value, exc_tb):
        """Record ALWAYS, rate-limited, then call the previous `sys.excepthook`."""
        try:
            _ensure_session()
            tb_text = "".join(
                traceback.format_exception(exc_type, exc_value, exc_tb)
            )
            _record_crash("unhandled", exc_type.__name__, tb_text,
                          "unhandled: %s" % exc_type.__name__,
                          {"value": str(exc_value)})
        finally:
            if _previous_excepthook is not None:
                _previous_excepthook(exc_type, exc_value, exc_tb)

    sys.excepthook = hook
    _excepthook_installed = True


atexit.register(flush_repeats)
