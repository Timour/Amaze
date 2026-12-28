"""The file and folder names of a library folder; stdlib only, the audit tool loads it by path."""

import os
import posixpath
import re

MASTER = "DataBase.json"    # policy, shared settings, users, the manifest, the starter marks
MATERIALS = "materials.json"
NODES = "nodes.json"
CODE = "code.json"
COLORS = "colors.json"
FILES = "files.json"
LISTS = (MATERIALS, NODES, CODE, COLORS)    # the sections whose rows are assets
DATABASES = (MASTER,) + LISTS + (FILES,)    # `guard.DATABASES`, held equal by a test
JOURNAL = ".amaze-journal"    # `guard.JOURNAL`: there only while a change is being applied
BACKUP_FOLDER = "backup"    # `guard.BACKUP_DIR`
TRASH_FOLDER = "trash"    # `guard.TRASH_DIR`, one folder per day

SECTION_FOLDERS = {    # THE table: each section database, and the folder for the files of its rows
    MATERIALS: "materials",
    NODES: "nodes",
    CODE: "code",
    COLORS: "colors",
}
LABELS = {MASTER: "Library", MATERIALS: "Materials", NODES: "Nodes", CODE: "Code",
          COLORS: "Colors", FILES: "Files"}    # what the user reads for each database
NOUNS = {MASTER: "user", MATERIALS: "material", NODES: "node", CODE: "snippet",
         COLORS: "color", FILES: "location"}    # what one counted entry is called
ASSET_SECTIONS = (MATERIALS, NODES)    # whose rows have asset files

VERSIONS = "versions"    # a material folder's sub-folder of archives: only materials keep versions
TEXTURES = "textures"    # an asset folder's textures, every one its own copy
FOLDER_SEPARATOR = "__"    # an asset folder is `<name>__<id>`, found by the id after the last one
FILES_FOLDER = "files"    # the Files section's: `files/<sha1 of the file's key>.png`, a file's capture
COMMENT_FOLDER = "comments"    # pictures pasted into comments: `<asset folder>/comments/`, `files/comments/`
DATABASE_FOLDERS = dict(SECTION_FOLDERS, **{FILES: FILES_FOLDER})    # every database, and its folder
IMPORT_FOLDER = "import"    # where Package Import writes plain files: a File location, its contents the user's
LEDGER = "versions.json"

NETWORK_SUFFIX = ".mat"    # `<id>.mat`: the asset's saved network, the one name Amaze reads it by
RECORD_SUFFIX = ".json"    # `<id>.json`: metadata and builder, `core/asset_record.py`
PICTURE_SUFFIX = ".png"    # `<id>.png`: the asset's one picture, rendered or captured
COMPANION_TAIL = "_cop"    # `<id>_cop.mat`, a material's companion COP network
LINKS_TAIL = "_links"    # `<id>_links.mat`, the materials and COP networks a node setup points to
USD_SUFFIX = ".usd"    # `<id>.usd`: a material or a LOP setup written as USD, by `render/asset_usd.py`
BAKED_TAIL = ".textures"    # `<id>.usd.textures/`: the pictures the USD ROP bakes from COP nodes
VERSION_SUFFIXES = (NETWORK_SUFFIX, RECORD_SUFFIX, PICTURE_SUFFIX,
                    COMPANION_TAIL + NETWORK_SUFFIX)    # `<id>_<n>`

SCRATCH_TAILS = (".writing", ".capturing", ".tmp", ".temp", ".new", ".part",    # a write by Amaze that stopped partway
                 ".partial", ".lock", ".swp", "~", ".repairing", ".rollback")
SCRATCH_INFIXES = (".rendering.", ".capturing.")    # a render or capture scratch keeps its image extension last
SCRATCH_PREFIX = ".amaze_scratch"

OS_NOISE = (".DS_Store", "Thumbs.db", "desktop.ini", ".Spotlight-V100",    # the system's own, left alone and not reported
            ".fseventsd", ".TemporaryItems", "Icon\r",    # `Icon\r` stores a folder's icon on macOS,
            "amaze_folder.ico",    # and this with `desktop.ini` on Windows: `hostos.WINDOWS_FOLDER_ICON`
            "lost+found", ".directory")    # Linux: a drive's recovered files, KDE's folder settings
OS_NOISE_STARTS = ("._",    # macOS's second file beside one on a drive that is not its own
                   ".Trash-",    # Linux: a drive's own trash, per user
                   ".nfs", ".fuse_hidden")    # Linux: a file deleted while a program still has it open

LIST = "list"    # the kinds that belong in a library
JOURNAL_FILE = "journal"
BACKUP = "backup"            # anything in `backup/`
ASSET = "asset"              # `materials/<name>__<id>/<id>.mat`
RECORD = "record"            # `materials/<name>__<id>/<id>.json`
COMPANION = "companion"
RENDER = "render"            # `<section>/<name>__<id>/<id>.png`, the asset's one picture
TEXTURE = "texture"          # anything under an asset folder's `textures/`
SOURCE = "source"            # any other file in an asset's folder: its comments' pictures, a download's
FILE_CAPTURE = "file-capture"    # `files/<40 hex>.png`
COMMENT_IMAGE = "comment-image"    # `files/comments/<32 hex>.<ext>`
VERSION = "version"
VERSION_LEDGER = "ledger"
PACKAGE = "package"
FOLDER = "folder"            # a folder the convention names
SCRATCH = "scratch"    # and the kinds that do not
DUPLICATE = "duplicate"      # a known name with ` <n>` before its last suffix: a sync service's second copy
UNKNOWN = "unknown"
OS_NOISE_KIND = "os-noise"
UNREADABLE = "unreadable"    # a folder `walk` could not list; its detail is the error

KNOWN = frozenset((LIST, JOURNAL_FILE, BACKUP, ASSET, RECORD, COMPANION, RENDER, TEXTURE, SOURCE,
                   FILE_CAPTURE, COMMENT_IMAGE, VERSION, VERSION_LEDGER, PACKAGE, FOLDER))
COPIES = frozenset((BACKUP,))    # a duplicate of one of these is removed without comparing contents
ANY_NAME = frozenset((TEXTURE, SOURCE))    # kinds of any name: `A1 2.mat` beside them is still a copy
OUT_OF_PLACE = frozenset((SCRATCH, DUPLICATE, UNKNOWN))    # `walk` stats these, and only these

_SAFE_ID = re.compile(r"[0-9A-Za-z._-]{1,64}\Z")    # an id that can name a file: `is_safe_id`
_VERSION_STEM = re.compile(r"^([^\W_]+)_(\d+)$")    # `<id>_<n>`, the id its folder's name
_FILE_CAPTURE = re.compile(r"^[0-9a-f]{40}\.png$")
_COMMENT_IMAGE = re.compile(r"^[0-9a-f]{32}\.\w+$")
_COPY_NUMBER = re.compile(r" \d+(?=\.|$)")


def section_label(database: str) -> str:
    """What the user reads for a database, like `Nodes`; the name itself for one unknown."""
    return LABELS.get(database, database)


def section_noun(database: str, count: int = 2) -> str:
    """What one of its entries is called, singular or plural by `count`: `material`, `nodes`."""
    noun = NOUNS.get(database, "saved thing")
    return noun if count == 1 else noun + "s"


def section_of_folder(name: str) -> str:
    """The section database whose folder is called `name`, or ""."""
    return next((db for db, folder in SECTION_FOLDERS.items() if folder == name), "")


def owns_assets(top: str) -> bool:
    """Whether top folder `top` is a section's folder, where each asset's files are in its own."""
    return bool(section_of_folder(top))


def is_safe_id(raw) -> bool:
    """True when this id can name a file: letters, digits, `.`, `_` and `-`, never `.` or `..`."""
    text = str(raw)
    return text not in (".", "..") and bool(_SAFE_ID.match(text))


def folder_id(name: str) -> str:
    """The asset id an asset folder `<name>__<id>` is named by, or "" for any other folder name."""
    head, separator, found = str(name).rpartition(FOLDER_SEPARATOR)
    return found if separator and head and is_safe_id(found) else ""


def trashed_id(name: str) -> str:
    """`folder_id` of a folder in the trash, whose name may have a number added."""
    return folder_id(_COPY_NUMBER.sub("", name))


def holds_asset(folder: str, owner: str) -> bool:
    """Whether `folder` holds asset `owner`'s record or its network, the files it is rebuilt from."""
    return any(os.path.exists(os.path.join(folder, str(owner) + suffix))
               for suffix in (RECORD_SUFFIX, NETWORK_SUFFIX))


def asset_id(name: str, extensions: tuple, tail: str = ""):
    """The asset id `name` belongs to, or None: the stem must be one run of letters and digits."""
    lowered = name.lower()
    matched = next((e for e in extensions if lowered.endswith(e.lower())), None)
    if matched is None:
        return None
    stem = name[: -len(matched)]
    if tail and stem.endswith(tail):
        stem = stem[: -len(tail)]
    if not stem.isalnum():    # a dot, a space, a dash or an underscore: not a name Amaze writes
        return None
    return stem


def is_scratch(name: str) -> bool:
    lowered = name.lower()
    return (lowered.endswith(SCRATCH_TAILS) or name.startswith(SCRATCH_PREFIX)
            or any(infix in lowered for infix in SCRATCH_INFIXES))


def is_os_noise(name: str) -> bool:
    return name in OS_NOISE or name.startswith(OS_NOISE_STARTS)


def is_database(relative) -> bool:
    """Whether a path in the library is one of its databases: they are files at its root."""
    return posixpath.normpath(join(split(str(relative)))) in DATABASES


def _root(name: str):
    if name in DATABASES:
        return LIST, name
    if name == JOURNAL:
        return JOURNAL_FILE, name
    return None


def _backup(name: str):
    """(BACKUP, the database it copies) for a file in `backup/`; None for one of no database."""
    base = next((one for one in DATABASES if name.startswith(one + ".")), "")
    return (BACKUP, base) if base else None


def _in_asset_folder(rest: list, owner: str):
    """(kind, id) for a file inside the folder of asset `owner`: everything there is the asset's."""
    name = rest[-1]
    if rest[0] == TEXTURES and len(rest) > 1:
        return TEXTURE, owner
    if len(rest) == 2 and rest[0] == VERSIONS:
        return _version_folder(name, VERSION_SUFFIXES, owner) or (SOURCE, owner)
    found = _asset_file(name) if len(rest) == 1 else None
    return found if found and found[1] == owner else (SOURCE, owner)    # a download's own files


def _asset_file(name: str):
    for tail in (COMPANION_TAIL, LINKS_TAIL):
        if name[: -len(NETWORK_SUFFIX)].endswith(tail):
            found = asset_id(name, (NETWORK_SUFFIX,), tail)
            if found:
                return COMPANION, found
    for suffix, kind in ((NETWORK_SUFFIX, ASSET), (RECORD_SUFFIX, RECORD), (PICTURE_SUFFIX, RENDER)):
        found = asset_id(name, (suffix,))
        if found:
            return kind, found
    return None



def version_number(name: str, owner: str, suffixes: tuple):
    """The version number `<owner>_<n><suffix>` names, or None for any other name."""
    for suffix in suffixes:
        if name.endswith(suffix):
            found = _VERSION_STEM.match(name[: -len(suffix)])
            if found and found.group(1) == owner:
                return int(found.group(2))
    return None


def _version_folder(name: str, suffixes: tuple, owner: str):
    if name == LEDGER:
        return VERSION_LEDGER, name
    if version_number(name, owner, suffixes) is not None:
        return VERSION, name[: name.rindex(".")]
    return None


def _owner(parts: list) -> str:
    """The id of the asset whose folder `parts` is, or is inside; "" for any other place."""
    return folder_id(parts[1]) if len(parts) > 1 and owns_assets(parts[0]) else ""


def _folder(parts: list) -> bool:
    """Whether the folder at `parts` is one the convention names."""
    depth = len(parts)
    top = parts[0]
    if depth == 1:
        return top in tuple(DATABASE_FOLDERS.values()) + (
            IMPORT_FOLDER, BACKUP_FOLDER, TRASH_FOLDER)
    if top == TRASH_FOLDER:
        return True
    if depth == 2 and parts[1] == COMMENT_FOLDER and top == FILES_FOLDER:
        return True
    return bool(_owner(parts))    # an asset folder, and all in it


def _plain(parts: list):
    """(kind, detail) for a file name the convention allows at its location, else None."""
    name, depth = parts[-1], len(parts)
    if depth == 1:
        return _root(name)
    top = parts[0]
    if depth == 2 and top == BACKUP_FOLDER:
        return _backup(name)
    if depth >= 3 and _owner(parts):
        return _in_asset_folder(parts[2:], _owner(parts))
    if depth == 2 and owns_assets(top):
        return None    # an asset's files are in its own folder
    if depth == 2 and top == FILES_FOLDER:
        return (FILE_CAPTURE, "") if _FILE_CAPTURE.match(name) else None
    if depth == 3 and parts[1] == COMMENT_FOLDER and top == FILES_FOLDER:
        return (COMMENT_IMAGE, "") if _COMMENT_IMAGE.match(name.lower()) else None
    return None


def split(relative: str) -> list:
    return [part for part in relative.replace("\\", "/").split("/") if part]


def library_of_file(path: str) -> str:
    """The library holding a file: the folder above the nearest library folder it is in."""
    tops = set(DATABASE_FOLDERS.values()) | {IMPORT_FOLDER}
    start = os.path.dirname(os.path.abspath(str(path)))
    folder = start
    while os.path.basename(folder) not in tops:
        parent = os.path.dirname(folder)
        if parent == folder:    # in no library folder: the one above its own, as before
            return os.path.dirname(start)
        folder = parent
    return os.path.dirname(folder)


def where_now(path: str) -> str:
    """`path`, or its name in its asset's folder as now named; "" when that asset has no folder."""
    folder = os.path.dirname(str(path))
    owner = folder_id(os.path.basename(folder))
    if not owner or os.path.isdir(folder):
        return str(path)
    base = os.path.dirname(folder)
    found = asset_folders(base).get(owner, "")
    return os.path.join(base, found, os.path.basename(str(path))) if found else ""


def asset_folders(base: str) -> dict:
    """{asset id: folder name} of section folder `base`: folders only, never a file named like one."""
    found = {}
    try:
        with os.scandir(base) as listing:
            for entry in listing:
                owner = folder_id(entry.name)
                if owner and _is_folder(entry):
                    found[owner] = entry.name
    except OSError:
        pass    # a folder that cannot be listed holds none
    return found


def _is_folder(entry) -> bool:
    try:
        return entry.is_dir()
    except OSError:
        return False


def join(parts) -> str:
    return "/".join(parts)


def classify(relative: str, is_dir: bool = False) -> tuple:
    """(kind, detail) for a relative path: detail is the asset id, the copied file, or `folder`."""
    parts = split(relative)
    if not parts:
        return FOLDER, ""
    name = parts[-1]
    if is_dir and len(parts) == 2 and _owner(parts):
        return FOLDER, ""    # an asset's folder, by its id: the name before it is the user's
    if is_os_noise(name):
        return OS_NOISE_KIND, ""
    if parts[0] == IMPORT_FOLDER and len(parts) > 1:    # the user's own files, whatever their names
        return (FOLDER if is_dir else PACKAGE), ""
    if is_scratch(name):
        return SCRATCH, ""
    if parts[0] == TRASH_FOLDER and len(parts) > 1:
        return (FOLDER if is_dir else PACKAGE), ""
    if is_dir:
        return (FOLDER, "") if _folder(parts) else (UNKNOWN, "folder")
    found = _plain(parts)
    if found and found[0] not in ANY_NAME:
        return found
    for match in _COPY_NUMBER.finditer(name):
        original = parts[:-1] + [name[:match.start()] + name[match.end():]]
        known = _plain(original)
        if known and known[0] not in ANY_NAME:
            return DUPLICATE, join(original)
    return found or (UNKNOWN, "")


def came_with_asset(relative: str) -> bool:
    """Whether a file in an asset's folder is a texture or a download's file, not Amaze's own."""
    parts = split(relative)
    owner = _owner(parts)
    if not owner or classify(relative)[0] not in ANY_NAME:
        return False
    usd = owner + USD_SUFFIX    # these places hold files of any name, so `classify` calls them SOURCE
    return parts[2] not in (VERSIONS, COMMENT_FOLDER, usd, usd + BAKED_TAIL)


def walk(library_dir: str, packages: bool = False):
    """Yield (relative, kind, detail, stat) per entry; inside import/ only with `packages`."""
    pending = [[]]
    while pending:
        parts = pending.pop(0)
        try:
            with os.scandir(os.path.join(library_dir, *parts)) as listing:
                entries = sorted(listing, key=lambda entry: entry.name)
        except OSError as exc:
            yield join(parts), UNREADABLE, str(exc), None
            continue
        for entry in entries:
            here = parts + [entry.name]
            is_dir = _is_folder(entry)
            kind, detail = classify(join(here), is_dir)
            if is_dir and kind == FOLDER:
                if here[0] == TRASH_FOLDER:
                    pass    # `trash/` is counted by guard.py; `walk` never lists its contents
                elif (here[0] != IMPORT_FOLDER
                      and TEXTURES not in here[2:3]) or packages:    # textures are listed only on request
                    pending.append(here)
                yield join(here), kind, detail, None
                continue
            info = None
            if kind in OUT_OF_PLACE:
                try:
                    info = entry.stat()
                except OSError:
                    info = None
            yield join(here), kind, detail, info
