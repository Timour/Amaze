"""A library, or a few of its files, to this Amaze's format: one walk, every step they still need."""

import os

from amaze.conversion import Stopped, stored
from amaze.core import asset_record, guard, library_db, library_files, library_settings


def convert_one(item, stopped, _to, only=None) -> int:
    """Into the change `item.source`, which the caller commits; `only`: these databases, folders."""
    change, held, count = item.source, item.source.guard, 0
    steps = stored.standing(library_settings.library_formats(held.dir)) if only is None else [
        step for step in stored.STEPS if step.takes != stored.LIBRARY]    # each file says its own format
    for step in steps:
        if step.takes == stored.LIBRARY:    # it moves files, so before the walk that looks for them
            stored.function(step)(held, change.user)
    stores = {step.store for step in steps}
    for section in library_files.SECTION_FOLDERS:
        rows = {}
        whole = [stored.function(step) for step in steps
                 if step.takes == stored.MATERIAL and section == library_files.MATERIALS]
        for own, owner in _folders(held, section, only) if stored.RECORD in stores else ():
            if stopped():
                raise Stopped()
            count += _records(change, own, owner, whole, rows)
        asked = stored.DATABASE in stores if only is None else section in only
        if only is not None and not asked and held.read(section).verdict == guard.CORRUPT:
            continue    # it is made again from the records just converted
        if rows or asked:
            _database(change, section, rows)
    return count


def _folders(held, section: str, only=None):
    """(path, id) of each asset folder of a section, or of those `only` names."""
    top = library_files.SECTION_FOLDERS[section]
    base = held.path(top)
    for name in sorted(os.listdir(base)) if os.path.isdir(base) else ():
        owner = library_files.folder_id(name)
        if (owner and (only is None or top + "/" + name in only)
                and os.path.isdir(os.path.join(base, name))):
            yield os.path.join(base, name), owner


def _records(change, own: str, owner: str, whole: list, rows: dict) -> int:
    """One asset's records, each read once and put if its bytes change; how many were put."""
    paths = [os.path.join(own, owner + library_files.RECORD_SUFFIX)]
    kept = os.path.join(own, library_files.VERSIONS)
    if whole and os.path.isdir(kept):
        paths += [os.path.join(kept, name) for name in sorted(os.listdir(kept))
                  if library_files.version_number(name, owner, (library_files.RECORD_SUFFIX,)) is not None]
    read = {path: asset_record.load(path, older=True) for path in paths if os.path.isfile(path)}
    documents = {path: None if why else stored.brought(stored.RECORD, found)
                 for path, (found, why, _raw) in read.items()}
    for function in whole:    # it fills `documents`, and says what changes in the material's row
        fields = function(own, owner, documents)
        if fields:
            rows[owner] = fields
    return sum(asset_record.put(change, path, document, read[path][2] if path in read else None)
               for path, document in documents.items() if document is not None)


def _database(change, section: str, rows: dict) -> None:
    """A section's database converted, with the changed fields `rows` of its rows."""
    if change.guard.read(section).verdict in (guard.FRESH, guard.MISSING):
        return    # no file: nothing to convert
    ticket, document = database(change.guard, section)
    table = dict(document.get("assets") or {})
    table.update({asset_id: dict(table[asset_id], **fields) for asset_id, fields in rows.items()
                  if isinstance(table.get(asset_id), dict)})
    change.put(ticket, dict(document, assets=table) if rows else document)
    change.keep_old(section)


def database(held, section: str) -> tuple:
    """(ticket, document) of a section's database, converted; Refused unless it reads."""
    reading = library_db.readable(held, section, older=True)
    return reading.ticket, stored.brought(stored.DATABASE, reading.document)
