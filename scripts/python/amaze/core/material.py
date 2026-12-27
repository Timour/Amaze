"""One asset record (Material) and constants shared by the library modules."""

from __future__ import annotations
import datetime
import itertools
import os
import uuid
from typing import NamedTuple

from amaze.core import guard, library_files
from amaze.helpers import hostos

DATE_FORMAT = "%Y-%m-%d %H:%M:%S"    # the stored `date`, seconds always present

CM_TO_SCENE_UNITS = 0.01    # a measured scattering radius is in cm, a scene in metres ▸r/rgl-values

COPY, REFERENCE = "copy", "reference"
IMPORT_AS = (COPY, REFERENCE)    # what a drop in Solaris makes of an asset; COPY when none is stored


def is_safe_asset_id(raw) -> bool:
    """True when this id can be used in a filename: no separators, no `.` or `..`."""
    return library_files.is_safe_id(raw)


RECORD_SUFFIX = library_files.RECORD_SUFFIX    # `<id>.json`, read and written only by `core/asset_record.py`


def section_folder(library_dir: str, section: str, area: str = "") -> str:
    """`<library>/<section folder>[/<area>]`; KeyError for a database that has no folder."""
    folder = os.path.join(str(library_dir), library_files.SECTION_FOLDERS[section])
    return os.path.join(folder, area) if area else folder


FOLDER_NAME_LENGTH = 40    # of a folder's name part, so a texture path stays short enough for Windows


class _Listed(NamedTuple):
    """A section folder's asset folders: the folder's time when listed, {id: name}, a change number."""
    time: int
    names: dict    # replaced, never changed in place: another thread may be reading it
    change: int


_folder_index: dict = {}    # section folder -> _Listed; Amaze's own changes settle it ▸r/ntfs-folder-mtime
_changes = itertools.count(1)


def folder_name(name, asset_id) -> str:
    """`<name>__<id>`: the folder an asset gets, named by its name and found by its id."""
    head = hostos.safe_filename(str(name or ""), "asset")[:FOLDER_NAME_LENGTH].rstrip(". ")
    return "%s%s%s" % (head or "asset", library_files.FOLDER_SEPARATOR, asset_id)


def _folders(base: str) -> dict:
    """{asset id: folder name} in a section folder: as Amaze changed it, listed again on another's."""
    stamp = _stamp_of(base)
    if not stamp:
        return {}
    key = hostos.comparable_path(base)
    held = _folder_index.get(key)
    if held is not None and held.time == stamp:
        return held.names
    found = library_files.asset_folders(base)
    _folder_index[key] = _Listed(stamp, found, next(_changes))
    return found


def _settle(base: str, name: str) -> None:
    """The listing of `base` with its asset folder `name` as the disk has it now."""
    key, owner = hostos.comparable_path(base), library_files.folder_id(name)
    held = _folder_index.get(key)
    if held is None or not owner:
        return    # never listed: the next lookup lists the folder as it is
    known = held.names.get(owner)
    there = os.path.isdir(os.path.join(base, name))
    if there and (known is None or (known != name and not os.path.isdir(os.path.join(base, known)))):
        names = dict(held.names, **{owner: name})
    elif not there and known == name:
        names = {held_id: held_name for held_id, held_name in held.names.items() if held_id != owner}
    else:
        return
    _folder_index[key] = held._replace(names=names, change=next(_changes))


def _settle_path(path: str) -> None:
    """The asset folder `path` is, or is in, settled in its section's listing."""
    here = os.path.normpath(str(path))
    for _depth in range(6):    # an asset's deepest file is a few folders down
        parent = os.path.dirname(here)
        if parent == here:
            return
        if hostos.comparable_path(parent) in _folder_index:
            _settle(parent, os.path.basename(here))
            return
        here = parent


def _steps_applied(library_dir: str, steps: list) -> None:
    for step in steps:
        for end in ("from", "to"):
            if step.get(end):
                _settle_path(os.path.join(library_dir, step[end]))


guard.after_steps(_steps_applied)    # a rename, a trash or a file put through Guard


def make_folders(path: str) -> None:
    """Make the folders file `path` goes in; an asset folder made here is in the listing at once."""
    os.makedirs(os.path.dirname(path), exist_ok=True)
    _settle_path(os.path.dirname(path))


def forget_folders() -> None:
    """List every section folder again on its next lookup: another session's change was read."""
    _folder_index.clear()


def folders_stamp(preferences, section: str) -> int:
    """A number that changes whenever a section's asset folders are added, renamed or removed."""
    base = section_folder(preferences.dir, section)
    _folders(base)
    held = _folder_index.get(hostos.comparable_path(base))
    return held.change if held is not None else 0


def asset_ids_with_folders(preferences, section: str) -> dict:
    """{asset id: its folder} for every asset folder of a section, by one listing."""
    base = section_folder(preferences.dir, section)
    return {owner: os.path.join(base, name) for owner, name in _folders(base).items()}


def _stamp_of(base: str) -> int:
    try:
        return os.stat(base).st_mtime_ns
    except OSError:
        return 0


def asset_dir(preferences, section: str, asset_id, name: str = "") -> str:
    """The asset's own folder, `<section folder>/<name>__<id>`; `PathOutsideBase` for an unsafe id."""
    return folder_in(preferences.dir, section, asset_id, name)


def folder_in(library_dir: str, section: str, asset_id, name: str = "") -> str:
    """`asset_dir` for a library folder: the folder there, or the one a first write names `name`."""
    if not is_safe_asset_id(asset_id):
        raise hostos.PathOutsideBase("%r cannot name a folder" % (asset_id,))
    base = section_folder(library_dir, section)
    return hostos.contained_join(base, _own_name(base, asset_id, name))


def listed_dir(library_dir: str, section: str, asset_id) -> str:
    """The asset's folder from the held listing, no disk touched once listed: for a tile's picture."""
    base = section_folder(library_dir, section)
    held = _folder_index.get(hostos.comparable_path(base))    # settled by every change Amaze reads
    names = held.names if held is not None else _folders(base)
    return os.path.join(base, names.get(str(asset_id)) or folder_name("", asset_id))


def _own_name(base: str, asset_id, name: str = "") -> str:
    return _folders(base).get(str(asset_id)) or folder_name(name, asset_id)


def claim_asset_dir(preferences, section: str, asset_id, name) -> str:
    """The asset's folder, made as `<name>__<id>` when it has none: a first save names it."""
    found = asset_dir(preferences, section, asset_id, name)
    os.makedirs(found, exist_ok=True)
    _settle_path(found)
    return found


def release_asset_dir(preferences, section: str, asset_id) -> None:
    """Remove the folder a first save claimed, once that save failed: its empty folders, no file."""
    try:
        release_folders(asset_dir(preferences, section, asset_id))
    except ValueError:
        return


def first_missing(folder: str) -> str:
    """The topmost folder on the way to `folder` that is not there yet; "" when `folder` is."""
    missing = ""
    while folder != missing and not os.path.isdir(folder):    # a drive that is away is its own parent
        missing, folder = folder, os.path.dirname(folder)
    return missing


def release_folders(folder: str) -> None:
    """Remove asset folder `folder` and the folders in it that are empty; one with a file stays."""
    for here, _folders, _files in os.walk(folder, topdown=False):    # the deepest first
        try:
            os.rmdir(here)    # only an empty folder goes
        except OSError:
            pass
    _settle_path(folder)


def payload_path(preferences, asset_id, suffix: str, section: str, name: str = "") -> str:
    """`<asset folder>/<id><suffix>`, checked whole: `PathOutsideBase` for a path or link leaving it."""
    if not is_safe_asset_id(asset_id):
        raise hostos.PathOutsideBase("%r cannot name a file" % (asset_id,))
    base = section_folder(preferences.dir, section)
    return hostos.contained_join(base, _own_name(base, asset_id, name), str(asset_id) + suffix)


def category_names(value) -> list:
    """A `categories` value as a list, of ids or names; a string is one, commas kept."""
    if not isinstance(value, (list, tuple)):
        value = [value] if isinstance(value, str) else []
    return [name.strip() for name in value if isinstance(name, str) and name.strip()]


def tag_list(value) -> list:
    """Tags from a comma line or a list: trimmed, in order, with no blanks or repeats."""
    parts = value if isinstance(value, (list, tuple)) else str(value or "").split(",")
    return list(dict.fromkeys(tag for tag in (str(part).strip() for part in parts) if tag))


def banded_ramp(colors: list) -> dict:
    """A palette's hex colours as a ramp of equal bands, shaped like a saved user ramp."""
    n = len(colors)
    values = [[int(one["hex"].lstrip("#")[at:at + 2], 16) / 255.0 for at in (0, 2, 4)] for one in colors]
    return {"keys": [at / n for at in range(n)], "values": values, "bases": ["Constant"] * n}


class Material:
    """One asset record; keys it does not know are kept."""

    def __init__(
        self,
        name: str = "",
        cats: list[str] | None = None,
        tags: list[str] | None = None,
        renderer: str = "MatX",
        date: str = "",
        usd: int = 1,
        mat_id: str = "",
    ):

        self._name = name
        self._renderer = renderer
        self.date = date
        self._usd = usd

        # cats and tags go through their setters; a new id is uuid4 hex
        self.categories = cats if cats else ""
        self.tags = tags
        self._mat_id = uuid.uuid4().hex if mat_id == "" else mat_id
        self._cop_net = {}
        self._code = ""
        self._description = ""
        self._about = ""
        self._license = ""
        self._node_color: list = []
        self._import_as = COPY
        self._extra: dict = {}

    _KNOWN_KEYS = frozenset({
        "id", "name", "categories", "tags", "date",
        "renderer", "usd", "cop_net", "code", "description",
        "about", "license", "node_color", "import_as",
    })

    @classmethod
    def from_dict(cls, material_dict: dict) -> Material:
        """A row into a Material, defaults for missing fields, unknown keys kept in `_extra`."""
        name = material_dict.get("name", "")
        cats = material_dict.get("categories", [])
        tags = material_dict.get("tags", [])
        mat_id = material_dict.get("id", "")
        date = material_dict.get("date", "")
        renderer = material_dict.get("renderer", "")
        usd = material_dict.get("usd", False)

        mat = cls(name, cats, tags, renderer, date, usd, mat_id)
        mat.cop_net = material_dict.get("cop_net", {})
        mat.code = material_dict.get("code", "")
        mat.description = material_dict.get("description", "")
        mat.about = material_dict.get("about", "")
        mat.license = material_dict.get("license", "")
        mat.node_color = material_dict.get("node_color", [])
        mat.import_as = material_dict.get("import_as", COPY)
        mat._extra = {
            key: value for key, value in material_dict.items()
            if key not in cls._KNOWN_KEYS
        }
        return mat

    def get_as_dict(self) -> dict:
        """The record as saved: known fields, `import_as` only when not COPY, then `_extra` unless known."""
        material_dict = {
            "id": self._mat_id,
            "name": self._name,
            "categories": self._cats,
            "tags": self._tags,
            "date": self._date,
            "renderer": self._renderer,
            "usd": self._usd,
            "cop_net": self._cop_net,
            "code": self._code,
            "description": self._description,
            "about": self._about,
            "license": self._license,
            "node_color": self._node_color,
        }
        if self._import_as != COPY:
            material_dict["import_as"] = self._import_as
        for key, value in self._extra.items():
            material_dict.setdefault(key, value)

        return material_dict

    @property
    def cop_net(self) -> dict:
        """COP companion network info ({} if the material has none)"""
        return self._cop_net

    @cop_net.setter
    def cop_net(self, val: dict) -> None:
        self._cop_net = val if val else {}

    @property
    def code(self) -> str:
        """Code section snippet text ('' for other asset types)."""
        return self._code

    @code.setter
    def code(self, val: str) -> None:
        self._code = val or ""

    @property
    def description(self) -> str:
        """Optional human description shown on hover ('' if none)."""
        return self._description

    @description.setter
    def description(self, val: str) -> None:
        self._description = val or ""

    @property
    def about(self) -> str:
        """Credit/about text (author, source, link) - '' if not from an online library."""
        return self._about

    @about.setter
    def about(self, val: str) -> None:
        self._about = val or ""

    @property
    def license(self) -> str:
        """The license the material is released under - '' if unknown."""
        return self._license

    @license.setter
    def license(self, val: str) -> None:
        self._license = val or ""

    @property
    def mat_id(self) -> str:
        """The asset id, as str."""
        return str(self._mat_id)

    @property
    def name(self) -> str:
        """The display name."""
        return self._name

    @name.setter
    def name(self, new_name: str) -> None:
        self._name = new_name

    @property
    def date(self) -> str:
        """The save-time date string; assigning an empty string stores the current time."""
        return self._date

    @date.setter
    def date(self, date: str = "") -> None:
        self._date = date if date != "" else datetime.datetime.now().strftime(
            DATE_FORMAT)

    def set_current_date(self) -> None:
        self.date = ""

    @property
    def node_color(self) -> list:
        """[r, g, b] the node was colored with at save time, [] for the default grey."""
        return self._node_color

    @node_color.setter
    def node_color(self, val) -> None:
        self._node_color = list(val) if val else []

    @property
    def renderer(self) -> str:
        """The stored renderer; a node setup's context, a snippet's language."""
        return self._renderer

    @renderer.setter
    def renderer(self, value: str) -> None:
        self._renderer = value

    @property
    def tags(self) -> list[str]:
        """The tag list, `[]` for none; takes a comma string or a list. ▸p/no-tags-is-empty"""
        return self._tags

    @tags.setter
    def tags(self, tags) -> None:
        self._tags = tag_list(tags)

    @property
    def usd(self) -> int:
        """The stored `usd` flag."""
        return self._usd

    @property
    def import_as(self) -> str:
        """What a drop in Solaris makes of this asset: COPY or REFERENCE, the one reader of the field."""
        return self._import_as

    @import_as.setter
    def import_as(self, value) -> None:
        self._import_as = value if value in IMPORT_AS else COPY    # a value no build knows is a copy

    @property
    def categories(self) -> list[str]:
        """The one category as a list, empty for none."""
        return self._cats

    @categories.setter
    def categories(self, cats) -> None:
        self._cats = category_names(cats)

    def remove_category(self, cat: str) -> None:
        if cat in self._cats:
            self._cats.remove(cat)

    def rename_category(self, old: str, new: str) -> None:
        for index, cat in enumerate(self._cats):
            if old == cat:
                self._cats[index] = new

    def set_data(
        self, name: str | None, cats: str, tags: str, renderer: str | None,
        about: str | None = None, license: str | None = None,
    ) -> None:
        """Apply edited fields and stamp the date; None keeps about/license."""
        self.categories = cats
        self.tags = tags
        if renderer:
            self._renderer = renderer
        if name:
            self.name = name
        if about is not None:
            self.about = about
        if license is not None:
            self.license = license
        self.set_current_date()
