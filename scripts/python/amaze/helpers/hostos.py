"""OS integration and atomic writes: the only module that tests sys.platform. ▸r/platform-files"""

import atexit
import contextlib
import errno
import filecmp
import functools
import hashlib
import itertools
import json
import os
import platform
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import time
import typing
import urllib.parse
import uuid

APP_DIR = "Amaze"


def is_macos() -> bool:
    return sys.platform == "darwin"


def is_windows() -> bool:
    return sys.platform == "win32"


def is_linux() -> bool:
    return sys.platform.startswith("linux")


def _home(*parts: str) -> str:
    return os.path.join(os.path.expanduser("~"), *parts)


_DRIVE_RE = re.compile(r"^[A-Za-z]:[\\/]")    # `C:\` or `C:/`, the Windows absolute

_UNC_RE = re.compile(r"^[\\/]{2}[^\\/]")    # a Windows share, `\\server` or `//server` as the library stores it


def foreign_path(path: str) -> bool:
    """Whether `path` is in another platform's form; `os.path` gives wrong results for one."""
    raw = str(path or "")
    if not raw:
        return False
    windows_spelled = bool(_DRIVE_RE.match(raw) or _UNC_RE.match(raw))
    if is_windows():
        return raw.startswith("/") and not windows_spelled
    return windows_spelled


_MOUNTED, _CONFIGURED = "/proc/self/mounts", "/etc/fstab"    # Linux's mounts now, and those it is to make
_AUTOMOUNTER = "autofs"    # the type of a mount point whose share is mounted when it is used
_DRIVE_ROOTS = ("/run/media", "/media", "/mnt")    # where Linux mounts a drive that no list names


def _mount_points(table: str) -> list:
    """(mount point, file system type) of each line of `table`; none where the system has no such file."""
    try:
        with open(table, encoding="utf-8", errors="surrogateescape") as lines:
            fields = [line.split() for line in lines if not line.lstrip().startswith("#")]
    except OSError:
        return []
    return [(os.path.normpath(re.sub(r"\\([0-7]{3})", lambda code: chr(int(code[1], 8)), one[1])), one[2])
            for one in fields if len(one) > 2]    # a space in a path is written `\040`


def volume_unreachable(path: str) -> bool:
    """The path's volume is not mounted, which `os.path.isdir` cannot tell from a deleted folder."""
    if foreign_path(path):
        return True    # another platform's path cannot be checked here: unreachable, never deleted
    path = os.path.abspath(path)
    if is_windows():
        drive = os.path.splitdrive(path)[0]
        return bool(drive) and not os.path.exists(drive + os.sep)
    if path.startswith("/Volumes/"):
        return not os.path.exists("/".join(path.split("/")[:3]))      # /Volumes/<name>
    table = _mount_points(_MOUNTED)
    mounted = {point for point, kind in table if kind != _AUTOMOUNTER}
    awaited = {point for point, _kind in table + _mount_points(_CONFIGURED)}.union(_DRIVE_ROOTS) - mounted
    path = os.path.realpath(path)    # the lists name real folders, a location may be behind a link
    while path not in mounted and path != os.path.dirname(path):    # the nearest mount point decides
        if path in awaited:
            return True    # its folder stays when its drive is not mounted
        path = os.path.dirname(path)
    return False


_CERTIFICATE_BUNDLES = (    # the file with the system's certificates: Red Hat, Debian, SUSE
    "/etc/pki/ca-trust/extracted/pem/tls-ca-bundle.pem",
    "/etc/ssl/certs/ca-certificates.crt",
    "/etc/ssl/ca-bundle.pem")


def certificate_bundles() -> tuple:
    """Where Linux may keep its certificates; none elsewhere, where Python's own default is used."""
    return _CERTIFICATE_BUNDLES if is_linux() else ()


def _ensure_dir(new_dir: str) -> str:
    """`new_dir`, created if missing; a failure raises at the later write, not here."""
    check_sandbox(new_dir)
    try:
        os.makedirs(new_dir, exist_ok=True)
    except OSError:
        pass
    return new_dir


_cache_override = ""  # user-chosen cache root, "" for the OS default

CACHE_DIR_ENV = "AMAZE_CACHE_DIR"  # environment override; used when the user preference is empty


_cache_generation = 0  # incremented when the cache root changes; cached paths recompute on change


def cache_generation() -> int:
    """How many times the cache root has been changed this session."""
    return _cache_generation


def set_cache_override(path: str) -> None:
    global _cache_override, _cache_generation
    _cache_override = str(path or "").strip()
    _cache_generation += 1


def cache_root() -> str:
    """The per-user cache directory: the user's override, then $AMAZE_CACHE_DIR, else the OS's."""
    return cache_root_for(_cache_override)


def cache_root_for(override: str) -> str:
    """The cache directory with `override` as the user's folder; empty is none chosen."""
    for candidate in (str(override or "").strip(),
                      os.environ.get(CACHE_DIR_ENV, "").strip(),
                      _sandboxed_root("cache")):
        if not candidate:
            continue
        check_sandbox(candidate)
        try:
            os.makedirs(candidate, exist_ok=True)
            return candidate
        except OSError:
            continue  # unusable - fall through to the next
    return _ensure_dir(_real_cache_root())


def _real_cache_root() -> str:
    """This OS's own per-user cache folder, never made here."""
    if is_macos():
        return _home("Library", "Caches", APP_DIR)
    if is_windows():
        local = os.environ.get("LOCALAPPDATA") or _home("AppData", "Local")
        return os.path.join(local, APP_DIR, "Cache")
    base = os.environ.get("XDG_CACHE_HOME") or _home(".cache")
    return os.path.join(base, APP_DIR)


def config_root() -> str:
    """The per-user settings folder: inside sandbox_home() when sandboxed, else this OS's own."""
    return _ensure_dir(_sandboxed_root("config") or real_config_root())


def log_root() -> str:
    """The per-user log folder: inside sandbox_home() when sandboxed, else this OS's own."""
    return _ensure_dir(_sandboxed_root("logs") or real_log_root())


def real_config_root() -> str:
    """This OS's own per-user settings folder, never inside the install, and never made here."""
    if is_macos():
        new = _home("Library", "Preferences", APP_DIR)  # where Houdini keeps its own, so it is the familiar place to look
    elif is_windows():
        roaming = os.environ.get("APPDATA") or _home("AppData", "Roaming")
        new = os.path.join(roaming, APP_DIR)
    else:
        base = os.environ.get("XDG_CONFIG_HOME") or _home(".config")
        new = os.path.join(base, APP_DIR)
    return new


def real_log_root() -> str:
    """This OS's own per-user log folder, never made here."""
    if is_macos():
        new = _home("Library", "Logs", APP_DIR)
    elif is_windows():
        local = os.environ.get("LOCALAPPDATA") or _home("AppData", "Local")
        new = os.path.join(local, APP_DIR, "Logs")
    else:
        base = os.environ.get("XDG_STATE_HOME") or _home(".local", "state")
        new = os.path.join(base, APP_DIR)
    return new


def os_tag() -> str:
    """Short filename-safe name for this OS, for naming exported files; never branch on it."""
    if is_macos():
        return "macos"
    if is_windows():
        return "windows"
    if is_linux():
        return "linux"
    return "unknown-os"


def machine_name() -> str:
    """This computer's name, filename-safe and capped at 32 characters, for naming exported logs."""
    raw = ""
    for source in (lambda: platform.node(),
                   lambda: os.environ.get("COMPUTERNAME", ""),
                   lambda: os.environ.get("HOSTNAME", "")):
        try:
            raw = (source() or "").strip()
        except Exception:                                # noqa: BLE001
            raw = ""
        if raw:
            break
    raw = raw.split(".")[0]
    cleaned = re.sub(r"[^A-Za-z0-9_-]+", "-", raw).strip("-")
    return cleaned[:32] or os_tag()  # the OS tag when no character is left


COMPUTER_ID = "computer-id"    # the file in the settings folder that holds this computer's random id
_UNKEPT_ID = uuid.uuid4().hex[:12]    # this Houdini's id where the settings folder takes no file


def computer_id() -> str:
    """This computer's random id, made at the first call and kept in the settings folder."""
    path = os.path.join(config_root(), COMPUTER_ID)
    for write in (False, True):
        try:
            if write:    # two Houdinis starting at once both write: the next read gives both one id
                with scratch_beside(path) as scratch, open(scratch, "w", encoding="ascii") as made:
                    made.write(_UNKEPT_ID)
            with open(path, encoding="ascii") as kept:
                found = kept.read().strip()
        except (OSError, ValueError):
            found = ""
        if re.fullmatch(r"[0-9a-f]{12}", found):
            return found
    return _UNKEPT_ID


def open_path(path: str) -> None:
    """Open a file or folder with its default app, else reveal it in the file browser. Never raises."""
    if is_macos():
        if _call(["open", path]) != 0:  # no handler is a non-zero exit code here, not a raise
            reveal_path(path)
    elif is_windows():
        try:
            os.startfile(os.path.normpath(path))  # type: ignore[attr-defined]
        except OSError:
            reveal_path(path)  # `os.startfile` raises for an extension with no associated app
    else:
        if _call(["xdg-open", path]) != 0:
            reveal_path(path)


FOLDER_ICON_FILE = "Icon\r"    # macOS: the file inside a folder that holds the folder's own icon
_SET_FOLDER_ICON = (    # NSWorkspace writes that file and marks the folder, through the system's own JavaScript
    'ObjC.import("AppKit"); function run(argv) { return $.NSWorkspace.sharedWorkspace'
    ".setIconForFileOptions($.NSImage.alloc.initWithContentsOfFile(argv[0]), argv[1], 0); }")


WINDOWS_FOLDER_ICON = "amaze_folder.ico"    # Windows: the icon, copied into the folder it is for
WINDOWS_FOLDER_INI = "desktop.ini"    # Windows: the file inside a folder that names the folder's icon
_READONLY, _HIDDEN, _SYSTEM = 0x1, 0x2, 0x4    # Windows file attributes


_LISTING_HAS_ATTRIBUTES = is_windows()    # only a Windows listing carries attributes ▸r/windows-files


def is_hidden(entry) -> bool:
    """Whether a listed `os.DirEntry` is hidden: a leading dot, or Windows' hidden attribute."""
    if entry.name.startswith("."):
        return True
    if not _LISTING_HAS_ATTRIBUTES:
        return False    # elsewhere reading it would cost a call per entry
    try:
        return bool(entry.stat(follow_symlinks=False).st_file_attributes & _HIDDEN)    # from the listing
    except (OSError, AttributeError):
        return False


def _add_attributes(path: str, attributes: int) -> bool:
    """Windows: add `attributes` to those `path` has; whether they were set."""
    import ctypes
    kernel = ctypes.windll.kernel32    # type: ignore[attr-defined]
    kernel.GetFileAttributesW.restype = ctypes.c_uint32
    held = kernel.GetFileAttributesW(str(path))
    if held == 0xFFFFFFFF:
        return False
    return bool(kernel.SetFileAttributesW(str(path), held | attributes))


def _give_windows_folder_icon(folder: str, ico: str) -> bool:
    """Copy in the icon and a `desktop.ini` naming it, both hidden; not when `folder` has an ini."""
    ini = os.path.join(folder, WINDOWS_FOLDER_INI)
    if not os.path.isfile(ico) or os.path.lexists(ini):
        return False
    icon = os.path.join(folder, WINDOWS_FOLDER_ICON)
    try:
        shutil.copyfile(ico, icon)
        with open(ini, "w", encoding="utf-8", newline="\r\n") as handle:
            handle.write("[.ShellClassInfo]\nIconResource=%s,0\n" % WINDOWS_FOLDER_ICON)
        _add_attributes(icon, _HIDDEN)
        _add_attributes(ini, _HIDDEN | _SYSTEM)
        return _add_attributes(folder, _READONLY)    # Explorer reads the ini of a read-only folder
    except (OSError, AttributeError):
        return False


def give_folder_icon(folder: str, artwork: str) -> bool:
    """Give `folder` `artwork`.icns on macOS or `artwork`.ico on Windows, unless it has an icon."""
    if not os.path.isdir(folder):
        return False
    if is_windows():
        return _give_windows_folder_icon(folder, artwork + ".ico")
    icns = artwork + ".icns"
    if not is_macos() or not os.path.isfile(icns) \
            or os.path.lexists(os.path.join(folder, FOLDER_ICON_FILE)):
        return False
    try:
        return subprocess.run(
            ["/usr/bin/osascript", "-l", "JavaScript", "-e", _SET_FOLDER_ICON, icns, folder],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=10).returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


FINDER_NOT_ALLOWED = -1743    # AppleScript's error when macOS does not let Houdini control the Finder
_FINDER_TRASH = (    # the Finder's own Move to Trash, file by file: "+" and its place, or "-" and why
    "on run argv",
    "set out to {}",
    "repeat with each in argv",
    "try",
    'tell application "Finder" to set gone to delete (POSIX file (contents of each) as alias)',
    'set end of out to "+" & POSIX path of (gone as alias)',
    "on error why number code",
    'set end of out to "-" & code & " " & why',
    "end try",
    "end repeat",
    "set AppleScript's text item delimiters to linefeed",
    "return out as text",
    "end run")


def finder_trash(paths: list) -> dict:
    """macOS: each of `paths` moved to the trash by the Finder, in one call; its place or an OSError."""
    if not paths:
        return {}
    argv = ["/usr/bin/osascript"]
    for line in _FINDER_TRASH:
        argv += ["-e", line]
    try:
        done = subprocess.run(argv + list(paths), capture_output=True, text=True, encoding="utf-8")
    except OSError as exc:
        return {path: exc for path in paths}
    lines = done.stdout.splitlines() if done.returncode == 0 else []
    if len(lines) != len(paths):
        failed = OSError(errno.EIO, done.stderr.strip() or "the Finder gave no answer")
        return {path: failed for path in paths}
    return {path: os.path.normpath(line[1:]) if line.startswith("+") else _finder_error(line[1:])
            for path, line in zip(paths, lines)}


def _finder_error(text: str) -> OSError:
    """The OSError for one file the Finder did not trash: `<AppleScript error number> <message>`."""
    code, _, why = text.partition(" ")
    try:
        return OSError(int(code), why.rstrip("."))    # the message it goes into has its own
    except ValueError:
        return OSError(errno.EIO, text)


def forget_trashed(place: str, restored: str) -> None:
    """Remove a FreeDesktop trash's record of the file moved from `place` in it to `restored`."""
    files, name = os.path.split(place)
    trash = os.path.dirname(files)
    record = os.path.join(trash, "info", name + ".trashinfo")
    if os.path.basename(files) != "files" or not os.path.isfile(record):
        return    # Windows and macOS keep their own records
    tops = (os.path.dirname(trash), os.path.dirname(os.path.dirname(trash)))    # a drive's trash: from its top
    try:
        with open(record, encoding="utf-8") as held:
            named = [urllib.parse.unquote(line[5:].strip()) for line in held if line.startswith("Path=")]
        was = [os.path.join(top, path) for path in named[:1] for top in tops]    # joined, a whole path stays
        if any(os.path.exists(path) and os.path.samefile(path, restored) for path in was):
            os.unlink(record)
    except OSError:
        pass    # the record stays, and the trash keeps the name taken


def _call(argv: list) -> int:
    """`subprocess.call` that cannot raise: the exit code, or 1 when the program is missing."""
    try:
        return subprocess.call(argv)
    except OSError as exc:
        try:
            from amaze.core import debug  # imported HERE, not at module level: debug imports hostos, so the other direction would be circular

            debug.note("could not run %s" % argv[0], error=str(exc))
        except Exception:                           # noqa: BLE001
            print("Amaze: could not run %s (%s)" % (argv[0], exc))
        return 1


def reveal_path(path: str) -> None:
    """Show a file selected in the system file browser, or a directory itself."""
    path = os.path.normpath(path)
    if is_macos():
        _call(["open", "-R", path])
    elif is_windows():
        _call(["explorer", "/select,", path])  # two arguments: one would be quoted whole for a space ▸r/show-in-file-browser-macos
    else:
        target = path if os.path.isdir(path) else os.path.dirname(path)
        _call(["xdg-open", target])


def preserve_unreadable(path: str, why: str = "") -> str:
    """Copy an unparseable file to `<path>.unreadable`, write-once; the copy's path or ""."""
    if not path or not os.path.isfile(path):
        return ""
    try:
        if os.path.getsize(path) == 0:  # a 0-byte file is a sync placeholder, never preserved
            _record("rescue", "nothing preserved - the file is 0 bytes, "
                    "which is a sync placeholder rather than damaged "
                    "content, so the one rescue copy is left free for the "
                    "real thing", path=path, why=why)
            return ""
    except OSError:
        return ""
    keep = path + ".unreadable"
    check_sandbox(keep)
    try:
        existing = os.path.getsize(keep) if os.path.exists(keep) else -1
    except OSError:
        existing = -1
    if existing > 0:  # write-once, except that a 0-byte `.unreadable` is replaced
        _record("rescue", "a copy of an earlier unreadable file is already "
                "beside it and is never overwritten - the SECOND failure is "
                "usually a write we caused, so the first copy is the one "
                "that holds the original", path=path, kept=keep, why=why)
        return keep
    try:
        with scratch_beside(keep) as scratch:    # whole or not at all: a cut copy is never kept
            shutil.copyfile(path, scratch)    # bytes only: a read-only mode stops the write open
    except OSError as exc:
        _record("rescue", "nothing preserved - the copy itself failed",
                path=path, why=why, error=str(exc))
        return ""
    _record("rescue", "kept a copy of the unreadable file", path=path,
            kept=keep, why=why, replaced_empty=existing == 0)
    return keep


def _record(kind: str, message: str, **data) -> None:
    """`debug.event` that never raises to the caller."""
    try:
        from amaze.core import debug  # imported here: debug imports hostos
        debug.event(kind, message, **data)
    except Exception:                                    # noqa: BLE001
        pass


PEER_ABSENT = "absent"          # nothing there to merge with
PEER_UNCHANGED = "unchanged"    # the same bytes this caller last saw
PEER_CHANGED = "changed"        # `document` holds what is on disk now
PEER_UNREADABLE = "unreadable"  # it exists and does not parse - never write over it
PEER_IN_USE = "held"              # it exists and could not be opened now - keep the copy in memory


class PeerFile(typing.NamedTuple):
    verdict: str
    document: dict | None
    fingerprint: tuple | None
    error: str = ""
    raw: bytes | None = None    # the bytes read: a write is checked against them
    exc: OSError | None = None    # what opening a held file raised


def file_fingerprint(raw: bytes) -> tuple:
    """`(size, sha256)` of these bytes - the one value every merge path compares. ▸r/peer-read"""
    return (len(raw), hashlib.sha256(raw).hexdigest())


def peer_read(path: str, fingerprint=None) -> PeerFile:
    """Whether `path` changed since `fingerprint`, with the document; one read per call. ▸r/peer-read"""
    try:
        with open(path, "rb") as handle:
            raw = handle.read()
    except (FileNotFoundError, NotADirectoryError):
        return PeerFile(PEER_ABSENT, None, None)
    except OSError as exc:    # a lock or a permission: the file is still there
        return PeerFile(PEER_IN_USE, None, None, str(exc), exc=exc)
    current = file_fingerprint(raw)
    if fingerprint is not None and tuple(fingerprint) == current:
        return PeerFile(PEER_UNCHANGED, None, current, raw=raw)
    try:
        loaded = json.loads(raw.decode("utf-8-sig"))
    except (UnicodeDecodeError, ValueError) as exc:
        return PeerFile(PEER_UNREADABLE, None, current, str(exc), raw)
    if not isinstance(loaded, dict):
        return PeerFile(PEER_UNREADABLE, None, current,
                        "document is %s, not an object" % type(loaded).__name__, raw)
    return PeerFile(PEER_CHANGED, loaded, current, raw=raw)


LOCK_TRIES = 20             # ~1s at 50ms
LOCK_WAIT = 0.05


def lock_path(path: str) -> str:
    """Where the lock for `path` lives: the settings folder, one place whatever the Cache Path."""
    digest = hashlib.sha256(
        canonical_path_key(path).encode("utf-8")).hexdigest()[:16]
    folder = os.path.join(config_root(), "locks")
    os.makedirs(folder, exist_ok=True)
    return os.path.join(folder, digest + ".lock")


def _take_lock(handle) -> None:
    """One non-blocking exclusive attempt; OSError when held, or when the filesystem cannot lock."""
    try:
        import fcntl
    except ImportError:
        import msvcrt
        handle.seek(0)    # msvcrt locks at the current position; _drop_lock must use the same byte
        msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
        return
    fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)


def _drop_lock(handle) -> None:
    try:
        import fcntl
    except ImportError:
        import msvcrt
        handle.seek(0)
        msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
        return
    fcntl.flock(handle.fileno(), fcntl.LOCK_UN)


def held_lock(path: str, wait: bool = True):
    """The open file that holds the lock on `path` until it is closed or its process ends, or None."""
    try:
        handle = open(lock_path(path), "a+", encoding="utf-8", newline="\n")    # never written: the lock is a byte range
    except OSError:
        return None
    tries = LOCK_TRIES if wait else 1
    for attempt in range(tries):
        try:
            _take_lock(handle)
            return handle
        except OSError:
            if attempt + 1 < tries:
                time.sleep(LOCK_WAIT)
    handle.close()
    return None


@contextlib.contextmanager
def file_lock(path: str, wait: bool = True):
    """Lock `path` on this machine for the body, yielding whether it was taken. ▸p/merge-needs-a-base"""
    handle = held_lock(path, wait)
    try:
        yield handle is not None
    finally:
        if handle is not None:
            try:
                _drop_lock(handle)
            except OSError:
                pass
            try:
                handle.close()
            except OSError:
                pass


HELD_WAITS = (0.05, 0.15, 0.35)    # seconds between tries at a file another program holds a moment


def while_held(call, *args, retry: bool = True):
    """`call(*args)`, tried again after each wait on PermissionError; the last try raises."""
    for wait in HELD_WAITS if retry else ():
        try:
            return call(*args)
        except PermissionError:  # Windows: a scanner or a thumbnail read holds the file open
            time.sleep(wait)
    return call(*args)


def replace_file(src: str, dst: str) -> None:
    """`os.replace` with a brief retry, then a final attempt that raises to the caller."""
    check_sandbox(dst)
    while_held(os.replace, src, dst)


class NoExclusiveRename(OSError):
    """This drive has no rename that fails when the destination exists. ▸r/no-replace-rename"""


_RENAME_EXCL = 0x4    # macOS sys/stdio.h, for renamex_np
_RENAME_NOREPLACE = 0x1    # Linux linux/fs.h, for renameat2
_AT_FDCWD = -100    # Linux fcntl.h: a relative path resolves from the working folder, as in os.rename
_NO_SUCH_FLAG = frozenset((errno.ENOTSUP, errno.EOPNOTSUPP, errno.EINVAL, errno.ENOSYS))


@functools.lru_cache(maxsize=None)
def _libc():
    import ctypes
    return ctypes.CDLL(None, use_errno=True)


def _flagged_rename(source: bytes, dest: bytes) -> int:
    """0 when the no-replace rename succeeded, else its errno. ▸r/no-replace-rename"""
    import ctypes
    try:
        if is_macos():
            code = _libc().renamex_np(source, dest, ctypes.c_uint(_RENAME_EXCL))
        elif is_linux():
            code = _libc().renameat2(_AT_FDCWD, source, _AT_FDCWD, dest,
                                     ctypes.c_uint(_RENAME_NOREPLACE))
        else:
            return errno.ENOTSUP
    except AttributeError:    # no such call in this C library: glibc before 2.28
        return errno.ENOTSUP
    return 0 if code == 0 else ctypes.get_errno()


def rename_exclusive(source: str, dest: str) -> bool:
    """Rename in one call that never replaces; False when `dest` exists. ▸r/no-replace-rename"""
    if is_windows():
        try:
            os.rename(source, dest)    # on Windows os.rename itself fails when `dest` exists
        except FileExistsError:
            return False
        return True
    code = _flagged_rename(os.fsencode(source), os.fsencode(dest))
    if code in (0, errno.EEXIST):
        return code == 0
    if code in _NO_SUCH_FLAG:    # the drive or the kernel has no such rename: exFAT, FAT32
        raise NoExclusiveRename(code, os.strerror(code), dest)
    raise OSError(code, os.strerror(code), source, None, dest)


_MKSTEMP_MODE = 0o600  # what `tempfile.mkstemp` creates with; replace_with_scratch recognises it


def _default_file_mode() -> int:
    """The mode a new file gets from the process umask, as `open(path, "w")` does. ▸r/atomic-writes"""
    mask = os.umask(0)  # briefly sets mask 0 for every thread, so call it once
    os.umask(mask)
    return 0o666 & ~mask


_DEFAULT_FILE_MODE = _default_file_mode()  # read once at import


def unique_scratch(path: str, suffix: str = ".writing",
                   create: bool = True) -> str:
    """A unique scratch path beside `path`, created empty unless `create=False`. ▸r/atomic-writes"""
    check_sandbox(path)
    directory = os.path.dirname(path) or "."  # same directory always: a rename cannot cross drives
    handle, scratch = tempfile.mkstemp(
        dir=directory, prefix=os.path.basename(path) + ".", suffix=suffix)  # `suffix` goes last, so it sets the extension
    os.close(handle)
    if not create:
        discard_scratch(scratch)  # keep only the name, for a writer that cannot write to an existing file
    return scratch


def render_scratch(path: str, tag: str = "rendering") -> str:
    """A unique name for a renderer to write `path` to, its extension kept LAST ▸r/image-extension."""
    ext = os.path.splitext(path)[1] or ".png"
    return unique_scratch(path, suffix="." + tag + ext, create=False)


def replace_with_scratch(scratch: str, path: str) -> None:
    """fsync `scratch`, then rename it over `path` with its mode; may raise. ▸r/atomic-writes"""
    check_sandbox(path)
    flush_file(scratch)  # before the rename, so `path` never names a partial file
    rename_over(scratch, path)


def flush_file(path: str) -> None:
    """Write what the system still holds of file `path` to the disk; may raise."""
    handle = os.open(path, os.O_RDWR)  # on Windows `os.fsync` needs a writable handle
    try:
        os.fsync(handle)
    finally:
        os.close(handle)


def rename_over(scratch: str, path: str) -> None:
    """Rename `scratch`, a file already flushed, over `path`, keeping that file's mode; may raise."""
    check_sandbox(path)
    mode = _DEFAULT_FILE_MODE
    try:
        existing = os.stat(path).st_mode & 0o7777
    except OSError:
        existing = -1
    if existing >= 0 and existing != _MKSTEMP_MODE:
        mode = existing  # keep the replaced file's mode; a 0600 one widens to the umask default
    _set_mode(scratch, mode | stat.S_IWUSR)    # a read-only scratch is one Windows will not delete
    replace_file(scratch, path)
    if not mode & stat.S_IWUSR:
        _set_mode(path, mode)


def _set_mode(path: str, mode: int) -> None:
    """`os.chmod`, best-effort: a filesystem with no permission bits must not fail a save."""
    try:
        os.chmod(path, mode)
    except OSError:
        pass


def check_deletable(path: str) -> None:
    """Raise the OSError a delete would hit while another program holds `path`; Windows only."""
    if not is_windows():
        return
    import ctypes
    from ctypes import wintypes
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.CreateFileW.argtypes = (wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD,
                                     wintypes.LPVOID, wintypes.DWORD, wintypes.DWORD,
                                     wintypes.HANDLE)
    kernel32.CreateFileW.restype = wintypes.HANDLE
    kernel32.CloseHandle.argtypes = (wintypes.HANDLE,)
    delete, share_all, open_existing = 0x00010000, 0x7, 3
    handle = kernel32.CreateFileW(os.path.abspath(path), delete, share_all, None,
                                  open_existing, 0, None)
    if handle in (None, wintypes.HANDLE(-1).value):    # opened by a program without delete sharing: Python's own open() is one
        code = ctypes.get_last_error()
        raise OSError(errno.EACCES, ctypes.FormatError(code).strip(), path, code)
    kernel32.CloseHandle(handle)


def remove_file(path: str) -> None:
    """`os.unlink`, first clearing a read-only flag on Windows and restoring it if the delete fails."""
    if not is_windows():
        os.unlink(path)
        return
    mode = os.stat(path).st_mode
    if not mode & stat.S_IWRITE:
        os.chmod(path, mode | stat.S_IWRITE)
    try:
        os.unlink(path)
    except OSError:
        _set_mode(path, mode)
        raise


def remove_folder(path: str) -> None:
    """Delete a folder, read-only items on Windows too; raises when something in it stays."""
    kept = []

    def refused(call, name, why) -> None:
        try:
            if not is_windows() or call not in (os.unlink, os.rmdir):
                raise why
            os.chmod(name, stat.S_IWRITE, follow_symlinks=False)
            call(name)
        except OSError as exc:
            kept.append(exc)

    shutil.rmtree(path, onexc=refused)    # past an item that stays, the rest still goes
    if kept:
        raise kept[0]


def discard_scratch(scratch: str) -> None:
    """Remove a scratch file if it is still there. Never raises."""
    if not scratch or not os.path.exists(scratch):
        return
    try:
        remove_file(scratch)
    except OSError as exc:
        _record("write", "a scratch file could not be removed",
                path=scratch, error=str(exc))


@contextlib.contextmanager
def scratch_beside(path: str, suffix: str = ".writing"):
    """Yield a unique scratch beside `path`; promote it on exit, remove it on any exception."""
    scratch = unique_scratch(path, suffix)
    try:
        yield scratch
        replace_with_scratch(scratch, path)
    finally:
        discard_scratch(scratch)  # saving several files as one change uses unique_scratch and replace_with_scratch instead


SANDBOX_VAR = "AMAZE_SANDBOX"  # the environment variable that turns on the sandbox below


class WriteOutsideSandbox(RuntimeError):
    """Raised for a write outside the temp folder, only while the sandbox is on."""


def sandboxed() -> bool:
    return os.environ.get(SANDBOX_VAR, "") in ("1", "true", "yes")


SANDBOX_HOME_VAR = "AMAZE_SANDBOX_HOME"  # read only while sandboxed; the test suite sets it to a folder in its temp dir


def sandbox_home() -> str:
    """The temp folder used as home while sandboxed, created on first call; `""` otherwise."""
    if not sandboxed():
        return ""
    home = os.environ.get(SANDBOX_HOME_VAR, "").strip()
    if not home:
        home = tempfile.mkdtemp(prefix="amaze_sandbox_home_")
        os.environ[SANDBOX_HOME_VAR] = home  # set in the environment, so a reload and a child process use the same one
        atexit.register(shutil.rmtree, home, True)
    return home


def _sandboxed_root(kind: str) -> str:
    home = sandbox_home()
    return os.path.join(home, kind) if home else ""


def check_sandbox(path: str) -> None:
    """Sandboxed: raise WriteOutsideSandbox for writes outside temp. ▸p/hand-run-script-is-unguarded"""
    if not sandboxed():
        return
    resolved = os.path.realpath(path)
    root = os.path.realpath(tempfile.gettempdir()) + os.sep
    if not resolved.startswith(root):
        raise WriteOutsideSandbox(
            "%s is armed, so this run may only write inside %s - refusing "
            "to write %s. If this is a real library or a real settings "
            "file, the script is pointed at live data."
            % (SANDBOX_VAR, root, resolved))


class _Recorded:
    """A text stream that keeps every piece written through it."""

    def __init__(self, stream) -> None:
        self._stream = stream
        self.pieces: list = []

    def write(self, text: str) -> int:
        self.pieces.append(text)
        return self._stream.write(text)


def write_json_atomic(path: str, data, indent: int = 4,
                      sort_keys: bool = False, serialised=None) -> tuple:
    """Write JSON atomically; `serialised`, when given, is the caller's utf-8 dumps of `data`."""
    check_sandbox(path)
    with scratch_beside(path) as scratch:
        if serialised is not None:
            with open(scratch, "wb") as stream:
                stream.write(serialised)
            return file_fingerprint(serialised)
        with open(scratch, "w", encoding="utf-8", newline="\n") as stream:  # LF on Windows too, or no json.dumps compare ever matches
            recorded = _Recorded(stream)
            json.dump(data, recorded, indent=indent, sort_keys=sort_keys)
    return file_fingerprint("".join(recorded.pieces).encode("utf-8"))


FAILED_UNREACHABLE = "unreachable"  # the cause of a failed write in one word, to branch on
FAILED_READ_ONLY = "read-only"
FAILED_FULL = "full"
FAILED_IN_USE = "held"
FAILED_UNKNOWN = "unknown"

_FAILURE_CAUSES = {  # errno -> cause; an unlisted errno is FAILED_UNKNOWN ▸r/failed-write
    errno.ENOENT: FAILED_UNREACHABLE,
    errno.ENOTDIR: FAILED_UNREACHABLE,
    errno.EACCES: FAILED_READ_ONLY,
    errno.EPERM: FAILED_READ_ONLY,
    errno.EROFS: FAILED_READ_ONLY,
    errno.ENOSPC: FAILED_FULL,
    errno.EBUSY: FAILED_IN_USE,  # Windows reports a held file as EACCES, see _IN_USE_WINERRORS
    errno.ETXTBSY: FAILED_IN_USE,
}

_IN_USE_WINERRORS = frozenset((  # native Windows codes for a held destination, which `errno` cannot express ▸r/failed-write
    32,  # ERROR_SHARING_VIOLATION - in use by another process
    33,  # ERROR_LOCK_VIOLATION - another process locked part of it
))


def _windows_file_cause(path: str):
    """FAILED_READ_ONLY or FAILED_IN_USE when Windows refused because of the FILE, else None."""
    if not is_windows() or not path or not os.path.isfile(path):
        return None
    try:
        if os.stat(path).st_file_attributes & stat.FILE_ATTRIBUTE_READONLY:
            return FAILED_READ_ONLY
        with open(path, "r+b"):
            return None
    except OSError:
        return FAILED_IN_USE


def why_failed(exc: OSError, path: str = "") -> tuple:
    """(cause, sentence without its full stop) for a write that raised: what to fix. ▸r/failed-write"""
    cause = _FAILURE_CAUSES.get(getattr(exc, "errno", None),
                                FAILED_UNKNOWN)
    if getattr(exc, "winerror", None) in _IN_USE_WINERRORS:
        cause = FAILED_IN_USE  # the native code takes precedence over the errno, which is EACCES for a file in use
    target = _windows_file_cause(path) if cause == FAILED_READ_ONLY else None
    cause = FAILED_IN_USE if target == FAILED_IN_USE else cause
    where = os.path.dirname(path) or path
    if target == FAILED_READ_ONLY:
        sentence = ("the file is read-only" + (":\n" + path if path else "")
                    + "\n\nClear Read-only in its Properties and save again")
    elif cause == FAILED_UNREACHABLE:
        sentence = ("its folder cannot be reached right now"
                    + (":\n" + where if where else "")
                    + "\n\nIf it is in a synced or network folder, it "
                      "will work again once that folder is available")
    elif cause == FAILED_READ_ONLY:
        sentence = ("its folder is read-only"
                    + (":\n" + where if where else "")
                    + "\n\nThe file itself being read-only would not "
                      "stop this - it is the folder's permissions")
    elif cause == FAILED_FULL:
        sentence = "the disk is full"
    elif cause == FAILED_IN_USE:
        sentence = ("another program is holding the file open"
                    + (":\n" + path if path else ""))
    else:
        sentence = ("the disk reported: %s"
                    % (getattr(exc, "strerror", None) or exc))
    return cause, sentence


def why_not_there(folder: str) -> str:
    """The sentence of `why_failed` for a library folder that is not there now."""
    return why_failed(FileNotFoundError(errno.ENOENT, "", folder), os.path.join(folder, ""))[1]


def why_not_read(exc: OSError, path: str) -> str:
    """The sentence for a read that raised: a permission names the file, else as `why_failed`."""
    cause, sentence = why_failed(exc, path)
    return "the file cannot be read:\n%s" % path if cause == FAILED_READ_ONLY else sentence


def disk_state(path: str):
    """`(mtime_ns, size)` for `path`, or None if it is not there - the per-asset content stat."""
    try:
        stat = os.stat(path)
    except OSError:
        return None
    return (stat.st_mtime_ns, stat.st_size)  # mtime and size together: cheap, not sound


def same_bytes(one: str, other: str) -> bool:
    """Whether two files hold the same bytes, both read now; OSError when one cannot be read."""
    filecmp.clear_cache()    # it answers from memory for files of the same size and time
    return filecmp.cmp(one, other, shallow=False)


def canonical_path_key(path: str) -> str:
    """A path as a stable dict or prefs key: normalized, with forward slashes on every OS."""
    return os.path.normpath(path).replace(os.sep, "/")


def comparable_path(path: str) -> str:
    """One spelling per file on THIS platform, for comparing paths: separators and case folded."""
    return os.path.normcase(os.path.normpath(path))


def _home_root() -> str:
    """Home in canonical form, its own function so a test can patch it."""
    return canonical_path_key(os.path.expanduser("~"))


def storage_path_key(path: str) -> str:
    """A path as the library stores it: `$AMAZE/...`, `~/...`, else the canonical absolute."""
    if not path:
        return ""  # empty stays empty, never "."
    trailing = "/" if str(path).endswith(("/", "\\")) else ""  # a trailing separator is kept
    path = canonical_path_key(path)
    amaze = os.environ.get("AMAZE", "")  # a Houdini package's `env` entries are set in `os.environ`, so $AMAZE resolves here without `hou`
    for var, root in (("$AMAZE", canonical_path_key(amaze) if amaze else ""),  # $AMAZE first: the install may live under home
                      ("~", _home_root())):  # Python's home, not Houdini's $HOME ▸p/home-spelling-unproven
        if not root or root in ("/", "."):
            continue
        trimmed = root.rstrip("/")
        if path == trimmed:
            return var + trailing
        if path.startswith(trimmed + "/"):
            return var + path[len(trimmed):] + trailing
    if path != "/" and trailing and not path.endswith("/"):
        return path + trailing
    return path


def expand_storage_path(path: str) -> str:
    """The inverse: a stored spelling to this machine's canonical absolute, trailing separator kept."""
    if not path:
        return ""
    trailing = "/" if path.endswith("/") else ""
    if path == "$AMAZE" or path.startswith("$AMAZE/"):
        root = os.environ.get("AMAZE", "")
        if not root:
            return path  # returned untouched when $AMAZE is not set
        expanded = canonical_path_key(
            root.rstrip("/\\") + path[len("$AMAZE"):])
    elif path == "~" or path.startswith("~/"):
        expanded = canonical_path_key(_home_root() + path[1:])
    else:
        expanded = canonical_path_key(path)
    if trailing and expanded != "/" and not expanded.endswith("/"):
        return expanded + trailing
    return expanded


def matched_extension(name: str, extensions) -> str:
    """The entry of `extensions` that `name` ends with, or "", case-insensitively."""
    lowered = name.lower()
    best = ""
    for ext in extensions:
        ext = ext.lower()
        if lowered.endswith(ext) and len(ext) > len(best):
            best = ext  # the longest match is used, so `x.bgeo.sc` gives `.bgeo.sc`
    return best


_endings: dict = {}    # an extensions tuple -> its entries lower-cased, as `str.endswith` takes them


def has_extension(name: str, extensions) -> bool:
    """`matched_extension` as a yes or no, in one C call: for a per-file loop."""
    try:
        endings = _endings.get(extensions)
    except TypeError:    # a list is unhashable, so it is not cached
        return bool(matched_extension(name, extensions))
    if endings is None:
        endings = _endings[extensions] = tuple(ext.lower() for ext in extensions if ext)
    return name.lower().endswith(endings)


class PathOutsideBase(ValueError):
    """A joined path resolved outside the directory it must stay inside."""


@functools.lru_cache(maxsize=64)
def _real_base(base: str) -> str:
    """`base` with its links resolved, cached: if `base` later points elsewhere, joins only fail."""
    return os.path.realpath(base)


def _under_real_base(real_base: str, parts):
    """realpath(join(base, *parts)) from the real base, one lstat per name; None: use realpath."""
    names = []
    for part in parts:
        if os.path.isabs(part) or os.path.splitdrive(part)[0]:
            return None
        names += part.replace(os.altsep or os.sep, os.sep).split(os.sep)
    if not names or any(name in ("", ".", "..") for name in names):
        return None
    current = real_base
    for index, name in enumerate(names):
        current = os.path.join(current, name)
        try:
            st = os.lstat(current)
        except OSError:
            return os.path.join(current, *names[index + 1:])    # realpath appends what it cannot stat
        if (stat.S_ISLNK(st.st_mode)
                or getattr(st, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT):
            return None    # a link or a junction: only realpath can resolve its target
    return current


def contained_join(base: str, *parts: str) -> str:
    """`os.path.join(base, *parts)`, raising `PathOutsideBase` for a result outside `base`."""
    composed = os.path.join(base, *parts)
    real_base = _real_base(base)
    real_composed = _under_real_base(real_base, parts) or os.path.realpath(composed)
    if real_composed != real_base and not real_composed.startswith(
            real_base.rstrip(os.sep) + os.sep):
        raise PathOutsideBase(
            "%r does not stay inside %r" % (composed, base))
    return composed


_WIN_RESERVED_NAMES = re.compile(
    r"^(CON|PRN|AUX|NUL|COM[1-9]|LPT[1-9])$", re.IGNORECASE
)

WINDOWS_FORBIDS = '<>:"/\\|?*'    # the printable characters no Windows file or folder name can hold


def safe_filename(name: str, fallback: str = "unnamed") -> str:
    """A string made safe as a file or directory name on every OS, else `fallback`."""
    cleaned = re.sub(r"[%s\x00-\x1f]" % re.escape(WINDOWS_FORBIDS), "_", str(name))
    cleaned = cleaned.rstrip(". ")  # Windows silently DROPS a trailing dot or space, which changes the name without telling the caller
    if not cleaned:
        return fallback
    if _WIN_RESERVED_NAMES.match(cleaned.split(".")[0]):
        cleaned = "_" + cleaned  # the reserved device names are invalid with any extension, so the split is on the stem
    return cleaned


def free_name(folder: str, name: str, taken=os.path.exists) -> str:
    """`folder/name`, else `name_1`, `name_2`... before the extension: the first `taken` says is free."""
    stem, ext = os.path.splitext(name)
    numbered = ("%s_%d%s" % (stem, number, ext) for number in itertools.count(1))
    return first_free(folder, itertools.chain([name], numbered), taken)


def first_free(folder: str, names, taken=os.path.exists) -> str:
    """The path in `folder` of the first of `names` that `taken` says is free."""
    return next(path for path in (os.path.join(folder, name) for name in names) if not taken(path))


def bundled_binary(hfs: str, name: str) -> str | None:
    """Absolute path of a binary in Houdini's own bin folder, or None."""
    path = os.path.join(hfs or "", "bin", name)
    if os.path.exists(path):
        return path
    exe = path + ".exe"  # Windows ships them with an .exe suffix
    if os.path.exists(exe):
        return exe
    return None
