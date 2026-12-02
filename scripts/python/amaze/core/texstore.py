"""A material's textures: its own copies in its folder, saved as `$AMAZEASSET/...`. ▸r/texture-refs"""

import filecmp
import functools
import os
import shutil

from amaze.core import asset_record, debug, library_files
from amaze.helpers import hostos


TOKEN_VAR = "AMAZELIB"
TOKEN_PREFIX = "$" + TOKEN_VAR + "/"    # a path anywhere in the library
OWN_PREFIX = "$AMAZEASSET/"    # a path in the material's own folder, written out when it loads
OLD_STORE = "matX"    # the 2.0 texture store: a path into it is read in the material's own folder
TILE = "<UDIM>"    # in a file's name, where Houdini reads a tile's number ▸r/udim-tiles
TILE_NUMBERS = range(1001, 10000)    # the numbers a tile can have, four digits
_MARK = chr(0xE000)    # stands in for TILE while a name is made safe: `<` and `>` are not


def publish_env(prefs) -> None:
    """Set $AMAZELIB to the library directory, so Houdini resolves store references."""
    import hou
    directory = str(getattr(prefs, "dir", "") or "")
    if directory:
        hou.putenv(TOKEN_VAR, os.path.normpath(directory))


def _inside(path: str, folder: str) -> str:
    """`path` relative to `folder` with `/`, or "" when it is not inside it."""
    folder = os.path.normpath(str(folder or ""))
    normal = os.path.normpath(str(path or ""))
    if not folder or normal == folder or not normal.startswith(folder + os.sep):
        return ""
    return os.path.relpath(normal, folder).replace(os.sep, "/")


def tokenize(path: str, prefs, own_dir: str = "") -> str:
    """`$AMAZEASSET/...` in `own_dir`, `$AMAZELIB/...` elsewhere in the library, else unchanged."""
    if not path or path.startswith("$"):
        return path
    rest = _inside(path, own_dir)
    if rest:
        return OWN_PREFIX + rest
    rest = _inside(path, getattr(prefs, "dir", ""))
    return TOKEN_PREFIX + rest if rest else path


def resolve(path: str, prefs, own_dir: str = "") -> str:
    """The absolute path of an own, an old store or a library path; any other is unchanged."""
    path = str(path or "")
    if path.startswith(OWN_PREFIX) and own_dir:
        return os.path.join(own_dir, *path[len(OWN_PREFIX):].split("/"))
    if not path.startswith(TOKEN_PREFIX):
        return path
    old = old_store_parts(path)
    if own_dir and old:
        return old_store_place(own_dir, old[0], old[1:])
    return os.path.join(os.path.normpath(str(prefs.dir)), *path[len(TOKEN_PREFIX):].split("/"))


def old_store_target(own_dir: str, folder: str, rest: list, first: bool) -> str:
    """Where a file of the 2.0 store's `folder` goes in a material: in place for its first, else apart."""
    if first:
        return os.path.join(own_dir, *rest)
    return os.path.join(own_dir, library_files.TEXTURES, folder, *rest)    # two folders, one name


def old_store_place(own_dir: str, folder: str, rest: list) -> str:
    """Where a file of the old store's `folder` is in a converted material: apart, or in place."""
    apart = old_store_target(own_dir, folder, rest, False)
    return apart if os.path.exists(apart) else old_store_target(own_dir, folder, rest, True)


def old_store_parts(token: str) -> list:
    """[folder, *rest] of a `$AMAZELIB/matX/<folder>/<rest>` path; [] for any other."""
    parts = str(token)[len(TOKEN_PREFIX):].split("/") if str(token).startswith(TOKEN_PREFIX) else []
    return parts[1:] if len(parts) > 2 and parts[0] == OLD_STORE else []


def _read_in_own_folder(path: str, prefs, own_dir: str) -> str:
    """A full path into the 2.0 store, as a 2.0 load wrote it, read the way `resolve` reads one."""
    rest = _inside(path, getattr(prefs, "dir", "")).split("/")
    if own_dir and len(rest) > 2 and rest[0] == OLD_STORE and not os.path.exists(path):
        return old_store_place(own_dir, rest[1], rest[2:])
    return path


def file_parms(node) -> list:
    """Every FileReference string parm on the node and everything under it. ▸r/texture-refs"""
    import hou
    parms = []
    for owner in [node] + list(node.allSubChildren()):
        for parm in owner.parms():
            template = parm.parmTemplate()
            if (template.type() == hou.parmTemplateType.String
                    and template.stringType()
                    == hou.stringParmType.FileReference):
                parms.append(parm)
    return parms


def raw_path(parm) -> str:
    """The parm's raw spelling, or its evaluated path where it has keyframes. ▸r/texture-refs"""
    import hou
    try:
        return parm.unexpandedString()
    except (hou.OperationFailed, hou.PermissionError):    # keyframes: a reference or an expression; PermissionError is a SIBLING ▸r/hou-errors
        return parm.evalAsString()


def references(node) -> list:
    """(parm, raw unexpanded value) for every non-empty file reference under the node."""
    refs = []
    for parm in file_parms(node):
        raw = raw_path(parm)
        if raw:
            refs.append((parm, raw))
    return refs


def files_of(path: str) -> dict:
    """{tile: file} a texture path names: one file under "", or each `<UDIM>` tile on the disk."""
    folder, name = os.path.split(str(path or ""))
    if TILE not in name:
        return {"": path} if os.path.isfile(path) else {}
    head, tail = name.split(TILE, 1)
    try:
        with os.scandir(folder or os.curdir) as listing:
            names = [entry.name for entry in listing]
    except OSError:
        return {}
    digits, found = len(str(TILE_NUMBERS[0])), {}
    for listed in names:
        tile, rest = listed[len(head):len(head) + digits], listed[len(head) + digits:]
        if (tile.isascii() and tile.isdigit() and int(tile) in TILE_NUMBERS
                and (listed[:len(head)] + rest).lower() == (head + tail).lower()):
            file = os.path.join(folder, head + tile + tail)    # as the path spells it: the disk decides
            if os.path.isfile(file):
                found[tile] = file
    return dict(sorted(found.items()))


def _listed(token: str, found) -> list:
    """What the texture list keeps for an own path: the path, or each tile of a `<UDIM>` one."""
    return [token.replace(TILE, tile) for tile in found] if TILE in token else [token]


def copy_file_into_library(source: str, prefs, own_dir: str, staged=None,
                           folder: str = library_files.TEXTURES) -> str:
    """One file, or each tile of a `<UDIM>` path, into `own_dir/<folder>/`; its own path, or ""."""
    return _copied(files_of(source), source, prefs, own_dir, staged, folder)


def _copied(found: dict, source: str, prefs, own_dir: str, staged, folder: str) -> str:
    """`found`, the files `source` names, under one name in `own_dir/<folder>/`: the own path."""
    rest = _inside(source, own_dir)
    if rest:
        return OWN_PREFIX + rest
    if not found:
        return ""
    waiting = {target: written for _kind, target, written in (staged or ())}
    target = _target_path(os.path.join(own_dir, folder) if folder else own_dir, source, found, waiting)
    entries = []
    try:
        for tile, file in found.items():
            place = target.replace(TILE, tile)
            if not os.path.exists(place) and place not in waiting:
                entries.append(asset_record.staged_write(place, functools.partial(shutil.copyfile, file)))
    except BaseException:
        for _kind, _place, scratch in entries:
            hostos.discard_scratch(scratch)
        raise
    if staged is not None:
        staged.extend(entries)
    elif entries:
        asset_record.commit_staged_files(prefs, entries)
    return OWN_PREFIX + _inside(target, own_dir)


def copy_into_library(node, prefs, own_dir: str, staged=None) -> list:
    """Every file the node references, own copies in `own_dir`, its parms rewritten; the paths."""
    import hou
    inventory = []
    for parm, raw in references(node):
        if raw.startswith(OWN_PREFIX):
            tiles = files_of(resolve(raw, prefs, own_dir)) if TILE in raw else ()
            for kept in _listed(raw, tiles):
                _remember(inventory, kept)
            continue
        source = (resolve(raw, prefs, own_dir) if raw.startswith(TOKEN_PREFIX)
                  else _read_in_own_folder(hou.text.expandString(raw), prefs, own_dir))
        found = files_of(source)
        token = _copied(found, source, prefs, own_dir, staged, library_files.TEXTURES)
        if not token:
            debug.event("texstore", "referenced file missing",
                        parm=parm.path(), raw=raw)
            continue
        if _set(parm, token, node):    # a parm that was not rewritten is not added to the inventory
            for kept in _listed(token, found):
                _remember(inventory, kept)
    return inventory


def resolve_parms(node, prefs, write_path=None, own_dir: str = "") -> int:
    """Each own or library path under the node set to the `write_path` result; the count."""
    style = getattr(prefs, "path_style", "home")    # Write Paths As, which needs Houdini to apply
    changed = 0
    for parm, raw in references(node):
        if raw.startswith((OWN_PREFIX, TOKEN_PREFIX)):
            path = resolve(raw, prefs, own_dir)
            _set(parm, write_path(path, style) if write_path is not None else path, node)
            changed += 1
    return changed


def write_paths_under(node, folder: str, write_path, style: str) -> int:
    """Each path under the node that points into `folder`, written as `write_path` spells it."""
    changed, inside = 0, os.path.normpath(folder) + os.sep
    for parm, raw in references(node):
        if os.path.normpath(raw).startswith(inside):
            changed += bool(_set(parm, write_path(raw, style), node))
    return changed


def _target_path(destination: str, source: str, found: dict, waiting=None) -> str:
    """`source`'s name, numbered while a different file has it or a tile's: on disk or `waiting`."""
    def taken(target):
        for tile, file in found.items():
            place = target.replace(TILE, tile)
            there = (waiting or {}).get(place) or (place if os.path.exists(place) else "")
            if there and not filecmp.cmp(file, there, shallow=False):
                return True
        return False
    name = hostos.safe_filename(os.path.basename(source).replace(TILE, _MARK)).replace(_MARK, TILE)
    return hostos.free_name(destination, name, taken)


def _set(parm, value: str, root) -> bool:
    """Write `value`; follow a reference only to a parm under `root`. ▸r/texture-refs"""
    import hou
    try:
        parm.set(value, follow_parm_reference=_reference_ends_under(parm, root))
        return True
    except (hou.OperationFailed, hou.PermissionError) as exc:    # locked or keyframed: the reference stands ▸r/hou-errors
        debug.event("texstore", "parm not rewritten", parm=parm.path(),
                    error=str(exc))
        return False


def _reference_ends_under(parm, root) -> bool:
    """Whether the end of `parm`'s reference chain is `root` or a node under it."""
    seen = {parm.path()}
    target = parm.getReferencedParm()
    while target.path() not in seen:    # a chain, as `set()` follows it; a cycle ends it
        seen.add(target.path())
        target = target.getReferencedParm()
    owner = target.node().path()
    return owner == root.path() or owner.startswith(root.path().rstrip("/") + "/")


def _remember(inventory: list, token: str) -> None:
    if token not in inventory:
        inventory.append(token)
