"""Add-ons: Houdini packages shipped as `.amazepkg`, installed inside Amaze, one folder each."""

import contextlib
import json
import os
import re
import shutil
import zipfile
import zlib

from amaze import branding, messages
from amaze.conversion import stored
from amaze.core import debug, guard, packages
from amaze.helpers import hostos, wording

MAX_UNPACKED_BYTES = 512 * 1024 * 1024    # the largest unpacked size of an add-on, as of a release ▸r/zip-declared-size
ROOT = "addons"    #: the add-ons' folder, in Amaze's install and in the package store alike
REQUIRED = ("name", "folder", "version", "license", "houdini", "houdini_min", "changelog")    # `license`: the Houdini licence that built its nodes
NODE_KEYS = ("label", "type", "file", "addon_icon", "short_description", "description")
SHOWN = ("addon_icon", "short_description")    #: what a group's row shows; its nodes must match
PICTURES = (".svg", ".png")    #: what the Add-On tab draws; a node's Houdini icon stays in its .hda
OFF = "off"    #: a switched-off row's files are moved here, where Houdini does not load them
BETA = "-beta"    #: a beta's version ends in it, `1.2.4-beta`, and may exist beside the release `1.2.4`
_LACKS = "no %s"    # a required field that is missing
NO_LICENSE = _LACKS % "license"    #: what an add-on from before packages stated one shows
_FOLDER = re.compile(r"[a-z0-9_]+$")
_STORE_NAME = re.compile(r"(?P<name>.+)-(?P<version>\d+\.\d+\.\d+(?:-beta)?)\.amazepkg$")
_VERSION = re.compile(r"\d+\.\d+\.\d+(?:-beta)?$")
_MAJOR_MINOR = re.compile(r"\d+\.\d+$")


def _relative(member) -> bool:
    """Whether `member` is a plain relative path that stays inside its add-on folder."""
    if not isinstance(member, str) or not member or member == packages.MANIFEST:
        return False
    if member.startswith(("/", "\\")) or ":" in member or "\\" in member:
        return False
    return all(part not in ("", ".", "..") for part in member.split("/"))


def problems(manifest) -> list:
    """What keeps `manifest` from being an installable add-on, one sentence each; [] when it is one."""
    found = [] if manifest.get("kind") == packages.ADDON_KIND else ["not an add-on package"]
    for key in REQUIRED:
        value = manifest.get(key)
        if value is not None and not isinstance(value, str):
            found.append(messages.ADDON_FIELD_NOT_TEXT % key)
        elif not (value or "").strip():
            found.append(_LACKS % key)
    text = {key: value for key, value in manifest.items() if isinstance(value, str) and value}
    if "version" in text and not _VERSION.match(text["version"]):
        found.append("version %r is not X.Y.Z or X.Y.Z-beta" % text["version"])
    if "houdini_min" in text and not _MAJOR_MINOR.match(text["houdini_min"]):
        found.append("houdini_min %r is not MAJOR.MINOR" % text["houdini_min"])
    if "folder" in text and not _FOLDER.match(text["folder"]):
        found.append("folder %r is not a plain lowercase name" % text["folder"])
    files = manifest.get("files")
    if not isinstance(files, list) or not files:
        return found + ["no files"]
    found += ["%r is not a plain relative path" % (member,) for member in files
              if not _relative(member)]
    return found + _node_problems(manifest.get("nodes"), _texts(files))


def _texts(values) -> set:
    """The members of a list that are text, as a set; other members are rejected by name elsewhere."""
    return {value for value in values if isinstance(value, str)}


def _node_problems(nodes, files) -> list:
    """What is wrong with the node list, against the package's own files, and its groups."""
    if not isinstance(nodes, list) or not nodes:
        return ["no nodes"]
    found = []
    for node in nodes:
        missing = [key for key in NODE_KEYS if not isinstance(node, dict) or key not in node]
        if missing:
            found.append("a node lacks %s" % ", ".join(missing))
            continue
        label = node["label"]
        wrong = [key for key in NODE_KEYS if not isinstance(node[key], str)]
        if wrong:    # every node field is text: a path, a type name, or words the tab shows
            found += [messages.ADDON_NODE_FIELD_NOT_TEXT % (label, key) for key in wrong]
            continue
        found += ["%s: %s %r is not in files" % (label, key, node[key])
                  for key in ("file", "addon_icon") if node[key] not in files]
        if not node["addon_icon"].lower().endswith(PICTURES):
            found.append("%s: addon_icon %r is not an .svg or .png" % (label, node["addon_icon"]))
        if not isinstance(node.get("group", ""), str):
            found.append("%s: group is not text" % label)
    return found + _group_problems(nodes)


def _group(node) -> str:
    """The group `node` is in, or empty when it is in none and has a row of its own."""
    group = node.get("group") if isinstance(node, dict) else ""
    return group.strip() if isinstance(group, str) else ""


def _group_problems(nodes) -> list:
    """A group is one row showing one icon and one short description, so its nodes must match."""
    first, found = {}, []
    for node in nodes:
        if not _group(node):
            continue
        shown = tuple(node.get(key) for key in SHOWN)
        label, seen = first.setdefault(_group(node), (node.get("label"), shown))
        differ = [key for key, mine, theirs in zip(SHOWN, shown, seen) if mine != theirs]
        if differ:
            found.append("%s and %s share group %r but differ in %s"
                         % (label, node.get("label"), _group(node), " and ".join(differ)))
    return found


def rows(manifest) -> list:
    """The Add-On tab's rows in package order: a group is listed once under its name, others one each."""
    found, index = [], {}
    for node in manifest["nodes"]:
        key = ("group", _group(node)) if _group(node) else ("node", node["type"])
        if key not in index:
            index[key] = len(found)
            found.append(dict({k: node[k] for k in SHOWN},
                              name=_group(node) or node["label"], nodes=[]))
        found[index[key]]["nodes"].append(node)
    return found


def file_name(manifest) -> str:
    """`<name>-<X.Y.Z>.amazepkg`, the name the store finds the newest version by."""
    return "%s-%s%s" % (manifest["name"], manifest["version"], packages.SUFFIX)


def write(out_dir: str, fields: dict, root: str, files) -> str:
    """The ONE add-on package writer: `files`, relative to `root`, into `out_dir`; returns the path."""
    manifest = dict(fields, format=packages.ADDON_FORMAT, kind=packages.ADDON_KIND,
                    app=branding.APP_VERSION, files=sorted(set(files)))
    found = problems(manifest)
    found += ["no file %s under %s" % (member, root) for member in manifest["files"]
              if _relative(member) and not os.path.isfile(os.path.join(root, *member.split("/")))]
    if found:
        raise packages.PackageError("not an add-on Amaze can install: %s" % "; ".join(found))
    out_path = os.path.join(out_dir, file_name(manifest))
    hostos.check_sandbox(out_path)
    with hostos.scratch_beside(out_path) as scratch:
        with zipfile.ZipFile(scratch, "w", zipfile.ZIP_DEFLATED) as bundle:
            bundle.writestr(packages.MANIFEST, json.dumps(manifest, indent=2))
            for member in manifest["files"]:
                bundle.write(os.path.join(root, *member.split("/")), member)
    return out_path


def _checked(bundle, path) -> dict:
    """The manifest of an OPEN package; PackageError unless it is a complete, installable add-on."""
    manifest = packages.manifest_from(bundle, path)
    found = problems(manifest)
    files = manifest.get("files")
    listed = _texts(files) if isinstance(files, list) else set()
    members = {name for name in bundle.namelist()
               if not name.endswith("/") and name != packages.MANIFEST}
    found += ["missing member %s" % member for member in sorted(listed - members)]
    found += ["member %s is not listed" % member for member in sorted(members - listed)]
    needed = packages.unpacked_bytes(bundle, listed)
    if needed > MAX_UNPACKED_BYTES:    # read from the zip before any file is written ▸r/zip-declared-size
        found.append(messages.ADDON_TOO_LARGE % (
            wording.byte_size(needed), wording.byte_size(MAX_UNPACKED_BYTES)))
    if found:
        raise packages.PackageError("%s is not an add-on Amaze can install: %s"
                                    % (os.path.basename(path), "; ".join(found)))
    return manifest


def read(path: str) -> dict:
    """An add-on package's manifest, opening the file once; PackageError unless it is one."""
    with packages.open_bundle(path) as bundle:
        return _checked(bundle, path)


def install_lock(amaze_root: str):
    """The lock on one Amaze install, held by an update or an add-on install; yields True when held."""
    return hostos.file_lock(amaze_root.rstrip("/\\"))


def install(path: str, amaze_root: str, running=None, disk=None) -> dict:
    """Install `path` as `<amaze_root>/addons/<folder>`, all or nothing; `running`: Houdini's version."""
    with packages.open_bundle(path) as bundle:
        manifest = _checked(bundle, path)
        needed = tuple(int(part) for part in manifest["houdini_min"].split("."))
        if running and tuple(running[:2]) < needed:    # an unknown Houdini version is allowed
            raise packages.PackageError("%s %s needs Houdini %s or newer" % (
                manifest["name"], manifest["version"], manifest["houdini_min"]))
        target = os.path.join(amaze_root, ROOT, manifest["folder"])
        staging = target + ".installing"
        hostos.check_sandbox(staging)
        with install_lock(amaze_root) as locked:    # the updater's lock
            if not locked:
                raise packages.PackageError(messages.ADDON_INSTALL_RUNNING % manifest["name"])
            try:
                guard.finish_swap(target, disk)
                held = installed(amaze_root, manifest["folder"]) or {}
                if held and held.get("name") != manifest["name"]:
                    raise packages.PackageError(messages.ADDON_FOLDER_TAKEN % (
                        manifest["name"], manifest["folder"], held.get("name")))
                shutil.rmtree(staging, ignore_errors=True)
                _unpack(bundle, manifest, staging, _off_types(amaze_root, manifest["folder"]))
                guard.swap_folder(staging, target, disk)
            except (OSError, zipfile.BadZipFile, zlib.error) as exc:
                shutil.rmtree(staging, ignore_errors=True)
                raise packages.PackageError("%s did not install: %s"
                                            % (manifest["name"], exc)) from None
            try:
                folder = manifest["folder"]
                hostos.write_json_atomic(package_file(amaze_root, folder),
                                         {"hpath": ["$HOUDINI_PACKAGE_PATH/" + folder]})
            except OSError as exc:
                raise packages.PackageError("%s is installed, but Houdini will not load it: %s"
                                            % (manifest["name"], exc)) from None
    return manifest


def _unpack(bundle, manifest, staging: str, off: set) -> None:
    """The package's files into `staging`; a row with a node type in `off` stays off, in `off/`."""
    kept_off = {node["file"] for row in rows(manifest) for node in row["nodes"]
                if off & {one["type"] for one in row["nodes"]}}
    for member in manifest["files"]:
        dest = os.path.join(staging, *([OFF] if member in kept_off else []) + member.split("/"))
        os.makedirs(os.path.dirname(dest), exist_ok=True)
        with open(dest, "wb") as handle:
            packages.copy_member(bundle, member, handle)
    with open(os.path.join(staging, packages.MANIFEST), "w", encoding="utf-8",
              newline="\n") as handle:
        json.dump(manifest, handle, indent=2)


def package_file(amaze_root: str, folder: str) -> str:
    """The Houdini package file beside an add-on's folder, which the template's package_path reads."""
    return os.path.join(amaze_root, ROOT, folder + ".json")


def _manifest_of(amaze_root: str, folder: str) -> tuple:
    """An installed add-on's manifest (as its file has it, in this Amaze's form); Nones if unread."""
    try:
        with open(os.path.join(amaze_root, ROOT, folder, packages.MANIFEST),
                  encoding="utf-8") as handle:
            manifest = json.load(handle)
    except (OSError, ValueError):
        return None, None
    return (manifest, stored.brought(stored.ADDON, manifest)) if isinstance(manifest, dict) else (None, None)


def installed(amaze_root: str, folder: str):
    """The manifest of the add-on installed as `<amaze_root>/addons/<folder>`, or None."""
    return _manifest_of(amaze_root, folder)[1]


def _convert_manifest(amaze_root: str, folder: str) -> None:
    """An older manifest's file in this Amaze's form; not while an install or an update runs."""
    with install_lock(amaze_root) as locked:
        kept, manifest = _manifest_of(amaze_root, folder) if locked else (None, None)
        if manifest == kept:
            return
        try:
            hostos.write_json_atomic(
                os.path.join(amaze_root, ROOT, folder, packages.MANIFEST), manifest, indent=2)
        except OSError as exc:    # a read-only install: read in this form each time
            debug.event("addons", "manifest not updated", folder=folder, error=str(exc))


def license_line(manifest) -> str:
    """The Add-On tab's line for an add-on's license, or that it states none."""
    return messages.ADDON_LICENSE % manifest["license"] if manifest.get("license") else NO_LICENSE


def installed_all(amaze_root: str) -> list:
    """(folder, manifest) for every add-on under `<amaze_root>/addons/` whose manifest is valid."""
    try:
        folders = sorted(os.listdir(os.path.join(amaze_root, ROOT)))
    except OSError:
        return []
    for aside in (name for name in folders if name.endswith(guard.ASIDE)):
        try:    # a swap a crash cut off: one whole version is put back in place
            guard.finish_swap(os.path.join(amaze_root, ROOT, aside[:-len(guard.ASIDE)]))
        except OSError as exc:
            debug.event("addons", "swap not finished", folder=aside, error=str(exc))
    folders = sorted(os.listdir(os.path.join(amaze_root, ROOT)))
    found = []
    for folder in filter(_FOLDER.match, folders):
        kept, manifest = _manifest_of(amaze_root, folder)
        if manifest and problems(manifest) in ([], [NO_LICENSE]):
            found.append((folder, manifest))
            if manifest != kept:
                _convert_manifest(amaze_root, folder)
    return sorted(found, key=lambda pair: str(pair[1]["name"]).lower())


def copy_missing(old_root: str, new_root: str) -> list:
    """Copy each item, and each add-on, `new_root` lacks out of `old_root`, all or none; their paths."""
    if not os.path.isdir(old_root):
        return []
    hostos.check_sandbox(new_root)
    names = []
    for folder in ("", ROOT):    # an `addons` both hold is compared one add-on at a time
        source, dest = os.path.join(old_root, folder), os.path.join(new_root, folder)
        if os.path.isdir(source) and os.path.isdir(dest):
            names += [os.path.join(folder, name) for name in sorted(os.listdir(source))
                      if not os.path.lexists(os.path.join(dest, name))]
    copied = []
    try:
        for name in names:
            copied.append(name)
            src, dst = os.path.join(old_root, name), os.path.join(new_root, name)
            if os.path.isdir(src) and not os.path.islink(src):
                shutil.copytree(src, dst, symlinks=True)
            else:
                shutil.copy2(src, dst, follow_symlinks=False)
    except OSError as exc:
        for path in [os.path.join(new_root, name) for name in copied]:
            if os.path.isdir(path) and not os.path.islink(path):
                shutil.rmtree(path, ignore_errors=True)
            elif os.path.lexists(path):
                with contextlib.suppress(OSError):
                    os.remove(path)
        gathered = exc.args[0] if isinstance(exc, shutil.Error) and exc.args else None
        if isinstance(gathered, list) and gathered:    # copytree's (src, dst, why) per file
            raise OSError(gathered[0][-1]) from exc
        raise
    return names


def is_beta(version) -> bool:
    """Whether `version` is a beta's, `X.Y.Z-beta`."""
    return str(version).endswith(BETA)


def number(version) -> tuple:
    """`version`'s X.Y.Z as integers, for ordering versions of one kind."""
    text = str(version)
    return tuple(int(part) for part in (text[:-len(BETA)] if is_beta(text) else text).split("."))


def wanted(installed, offer: str) -> bool:
    """Whether Update installs `offer` over `installed`: always if just one is a beta, else if newer."""
    if not installed or is_beta(installed) != is_beta(offer):
        return True
    return number(offer) > number(installed)


def store_versions(betas: bool = False) -> dict:
    """{add-on name: (version, url)}: each add-on's newest release in the store, or newest beta."""
    from amaze.core import matx_sources
    newest = {}
    for path in matx_sources.store_files(ROOT):
        parts = path.split("/")
        found = _STORE_NAME.match(parts[-1])
        if len(parts) != 2 or not found:
            continue
        name, version = found["name"], found["version"]
        if is_beta(version) == betas and (
                name not in newest or number(version) > number(newest[name][0])):
            newest[name] = (version, matx_sources.store_url(path))
    return newest


def fetch_and_install(url: str, amaze_root: str, running=None, temp_dir=None,
                      downloading=contextlib.nullcontext) -> dict:
    """Download one package into `temp_dir` and install it; `downloading()` wraps only the download."""
    import tempfile
    from amaze.core import matx_sources
    scratch = tempfile.mkdtemp(prefix="amaze_addon_", dir=temp_dir or None)
    try:
        with downloading() as on_bytes:
            path = matx_sources.download(url, os.path.join(scratch, url.rsplit("/", 1)[-1]),
                                         on_bytes)
        return install(path, amaze_root, running)
    finally:
        shutil.rmtree(scratch, ignore_errors=True)


def _place(amaze_root: str, folder: str, node, on: bool) -> str:
    """Where `node`'s file is when its row is on, or when off: in `off/`, which Houdini does not load."""
    parts = node["file"].split("/")
    return os.path.join(amaze_root, ROOT, folder, *([] if on else [OFF]) + parts)


def _off_types(amaze_root: str, folder: str) -> set:
    """The node types of the installed `folder` whose files are in `off/`."""
    manifest = installed(amaze_root, folder) or {}
    return {node.get("type") for node in manifest.get("nodes") or ()
            if isinstance(node, dict) and isinstance(node.get("file"), str)
            and os.path.isfile(_place(amaze_root, folder, node, False))}


def is_on(amaze_root: str, folder: str, row) -> bool:
    """Whether Houdini loads `row` at its next start: off once every one of its files is in `off/`."""
    return not all(os.path.isfile(_place(amaze_root, folder, node, False)) for node in row["nodes"])


def set_on(amaze_root: str, folder: str, row, on: bool) -> None:
    """Move all the row's node files into place, or into `off/`, or none; applied at Houdini's start."""
    moved = []
    try:
        for node in row["nodes"]:
            source, dest = (_place(amaze_root, folder, node, not on),
                            _place(amaze_root, folder, node, on))
            if not os.path.isfile(source):
                continue
            hostos.check_sandbox(dest)
            os.makedirs(os.path.dirname(dest), exist_ok=True)
            os.replace(source, dest)
            moved.append((source, dest))
    except OSError as exc:
        for source, dest in reversed(moved):    # a row is never left half on
            with contextlib.suppress(OSError):
                os.replace(dest, source)
        raise packages.PackageError("%s could not be turned %s: %s" % (
            row["name"], "on" if on else "off", exc)) from None
