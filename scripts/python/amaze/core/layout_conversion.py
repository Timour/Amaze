"""The only module that knows the 2.0 layout: flat asset files and `matX/`; it converts to 3.0."""

import functools
import os
import shutil
from typing import NamedTuple

from amaze.core import asset_record, debug, guard, library_files, library_policy
from amaze.core import library_settings, material, notes, texstore

KINDS = (library_files.NETWORK_SUFFIX, library_files.RECORD_SUFFIX, library_files.PICTURE_SUFFIX,
         library_files.COMPANION_TAIL + library_files.NETWORK_SUFFIX)    # a 2.0 asset's files, side by side


def needs_conversion(library_dir: str) -> bool:
    """Whether the library is in the 2.0 layout, which this Amaze opens only once converted."""
    return library_settings.library_formats(library_dir)[0] == library_policy.LAYOUT_2_0


def convert(held: guard.Guard, user: str = "") -> int:
    """Each asset's files into its folder, `matX/` into the materials using it; the count moved."""
    change, staging, moved = held.change(user), Staging([], set()), 0
    with asset_record.discarded_on_failure([change], staging.copies, staging.claimed):
        for section in library_files.SECTION_FOLDERS:
            moved += _assets_into_folders(held, change, section)
        _store_into_materials(held, change, staging)
        kept = {section for section in library_files.SECTION_FOLDERS
                if _comments_into_folders(held, change, staging, section)}
        for _kind, target, scratch in staging.copies:
            change.take(held.inside(target), scratch)
        change.commit()    # from its journal on, the copies are the guard's to finish or remove
    leftover = held.change(user)    # second: a trash step runs before the moves of its own change
    for name in (texstore.OLD_STORE,) + tuple(
            "%s/%s" % (folder, sub) for section, folder in library_files.SECTION_FOLDERS.items()
            for sub in (library_files.VERSIONS, library_files.COMMENT_FOLDER)
            if sub == library_files.VERSIONS or section not in kept):
        if os.path.exists(held.path(*name.split("/"))):
            leftover.trash(name)
    leftover.commit()
    debug.event("library", "converted to 3.0", dir=held.dir, assets=moved)
    return moved


def _reading(held, section: str):
    """A section's database as it reads now; refused unless it reads, so no row is taken as gone."""
    reading = held.read(section)
    if not reading.writable:
        raise guard.Refused("%s does not read: %s" % (section, reading.why))
    return reading


class Staging(NamedTuple):
    """The copies a conversion staged, and the asset folders that staging may have made."""
    copies: list
    claimed: set

    def copy(self, own: str, source: str, target: str) -> None:
        """`source` copied to a scratch beside `target`, a file of the asset folder `own`."""
        self.claimed.add(own)    # first: a copy that fails has made its folders all the same
        self.copies.append(asset_record.staged_write(
            target, functools.partial(shutil.copyfile, source)))


def _rows(held, section: str) -> dict:
    return dict(_reading(held, section).document.get("assets") or {})


def _folder_of(held, section: str, asset_id: str, rows: dict) -> str:
    row = rows.get(asset_id) if isinstance(rows.get(asset_id), dict) else {}
    return os.path.join(material.section_folder(held.dir, section),
                        material.folder_name(row.get("name"), asset_id))


def _assets_into_folders(held, change, section: str) -> int:
    """Every flat `<id>.*` file and `versions/<id>/` of a section moved into `<name>__<id>/`."""
    base, rows, owners = material.section_folder(held.dir, section), _rows(held, section), set()
    names = sorted(os.listdir(base)) if os.path.isdir(base) else []
    for name in names:
        owner = next((library_files.asset_id(name, (kind,)) for kind in KINDS
                      if library_files.asset_id(name, (kind,))), None)
        if owner and os.path.isfile(os.path.join(base, name)):
            change.move(held.inside(os.path.join(base, name)),
                        held.inside(os.path.join(_folder_of(held, section, owner, rows), name)))
            owners.add(owner)
    stores = os.path.join(base, library_files.VERSIONS)    # a snippet's too: kept for a new code store
    for owner in sorted(os.listdir(stores)) if os.path.isdir(stores) else ():
        if material.is_safe_asset_id(owner) and os.path.isdir(os.path.join(stores, owner)):
            change.move(held.inside(os.path.join(stores, owner)), held.inside(os.path.join(
                _folder_of(held, section, owner, rows), library_files.VERSIONS)))
            owners.add(owner)
    return len(owners)


def _comments_into_folders(held, change, staging: Staging, section: str) -> bool:
    """Each comment picture into its asset's folder; True while a comment still names the old one."""
    reading = _reading(held, section)
    document = reading.document
    pages = document.get(notes.SECTION)
    if not isinstance(pages, dict):
        return False
    rows, placed, changed, kept = _rows(held, section), set(), False, False
    shared = "%s/%s/" % (library_files.SECTION_FOLDERS[section], library_files.COMMENT_FOLDER)
    for asset_id, page in sorted(pages.items()):
        items = page.get("items") if isinstance(page, dict) else None
        for item in items if isinstance(items, list) else ():
            src = item.get("src") if isinstance(item, dict) else None
            if not (isinstance(src, str) and src.startswith(shared)):
                continue
            name = src[len(shared):]
            source = held.path(*src.split("/")) if library_files.is_safe_id(name) else ""
            if not (source and asset_id in rows and material.is_safe_asset_id(asset_id)
                    and os.path.isfile(source)):
                kept = True    # an odd path, a page with no asset, a file not here yet: left as is
                continue
            own = _folder_of(held, section, asset_id, rows)
            target = os.path.join(own, library_files.COMMENT_FOLDER, name)
            if source not in placed:
                change.move(held.inside(source), held.inside(target))    # its first comment's
                placed.add(source)
            else:
                staging.copy(own, source, target)
            item["src"] = texstore.OWN_PREFIX + library_files.COMMENT_FOLDER + "/" + name
            changed = True
    if changed:
        change.put(reading.ticket, document)
    return kept


def _store_into_materials(held, change, staging: Staging) -> None:
    """Each `matX/` folder a material lists: moved into its first user, copied into the others."""
    rows, users = _rows(held, library_files.MATERIALS), {}
    for asset_id, row in sorted(rows.items()):
        for token in (row.get("textures") if isinstance(row, dict) else None) or ():
            old = texstore.old_store_parts(token)
            if old:
                owned = users.setdefault(old[0], [])
                if asset_id not in owned:
                    owned.append(asset_id)
    firsts = {}    # material -> its first store folder, whose files keep their places in it
    for folder in sorted(users):
        source = held.path(texstore.OLD_STORE, folder)
        if not os.path.isdir(source):
            continue
        for number, owner in enumerate(users[folder]):
            own = _folder_of(held, library_files.MATERIALS, owner, rows)
            first = firsts.setdefault(owner, folder) == folder
            for path in _files_under(source):
                rest = os.path.relpath(path, source).split(os.sep)
                target = texstore.old_store_target(own, folder, rest, first)
                if number == 0:
                    change.move(held.inside(path), held.inside(target))
                else:
                    staging.copy(own, path, target)


def _files_under(folder: str) -> list:
    found = []
    for root, _dirs, files in os.walk(folder):
        found += [os.path.join(root, name) for name in sorted(files)
                  if not library_files.is_os_noise(name)]
    return sorted(found)
