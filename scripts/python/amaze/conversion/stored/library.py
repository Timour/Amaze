"""A library, or a few of its files, to this Amaze's format: one walk, every step they still need."""

import os
from typing import NamedTuple

from amaze.conversion import Stopped, stored
from amaze.core import asset_record, guard, library_db, library_files, library_settings, versions


class Folder(NamedTuple):
    """An asset's folder; `kept`: its `versions/`, empty for none."""

    section: str
    path: str
    owner: str
    kept: str


def convert_one(item, stopped, _to, only=None) -> int:
    """Into the change `item.source`, which the caller commits; `only`: these databases, folders."""
    change, held, count = item.source, item.source.guard, 0
    steps = stored.standing(library_settings.library_formats(held.dir)) if only is None else [
        step for step in stored.STEPS if step.takes != stored.LIBRARY]    # each file says its own format
    for step in steps:
        if step.takes == stored.LIBRARY:    # it moves files, so before the walk that looks for them
            stored.function(step)(held, change.user)
    stores = {step.store for step in steps}
    whole = [stored.function(step) for step in steps if step.takes == stored.MATERIAL]
    listed = any(step.takes == stored.LEDGER for step in steps)
    for section in guard.DATABASES:    # every one the library has, those without asset folders too
        if section == guard.MASTER:
            continue    # `bring_to_format` puts it, converted, with the new stamp
        rows = {}
        read = section in library_files.SECTION_FOLDERS and (
            stored.RECORD in stores or listed and section == library_files.MATERIALS)
        for folder in _folders(held, section, only) if read else ():
            if stopped():
                raise Stopped()
            ledger = _ledger(change, folder) if folder.kept else {}
            if stored.RECORD in stores:
                count += _records(change, folder, ledger, whole, rows)
        asked = stored.DATABASE in stores if only is None else section in only
        if rows and only is not None and not asked and held.read(section).verdict == guard.CORRUPT:
            continue    # it is made again from the records just converted
        if rows or asked:
            _database(change, section, rows)
    return count


def _folders(held, section: str, only=None):
    """Each asset folder of a section, or those `only` names."""
    top = library_files.SECTION_FOLDERS[section]
    base = held.path(top)
    for name in sorted(os.listdir(base)) if os.path.isdir(base) else ():
        owner = library_files.folder_id(name)
        if (owner and (only is None or top + "/" + name in only)
                and os.path.isdir(os.path.join(base, name))):
            path = os.path.join(base, name)
            kept = os.path.join(path, library_files.VERSIONS)
            yield Folder(section, path, owner, kept if section == library_files.MATERIALS
                         and os.path.isdir(kept) else "")    # only a material keeps versions


def _ledger(change, folder: Folder) -> dict:
    """The folder's version list, which says no format: through its steps, and put if it changed."""
    path = os.path.join(folder.kept, library_files.LEDGER)
    found, raw = versions.ledger_read(path, folder.owner, older=True)
    ledger = found
    if raw is not None and not found.get("unreadable"):    # a damaged one is left as it is
        for step in stored.STEPS:
            if step.takes == stored.LEDGER:
                ledger = stored.function(step)(ledger)
        if ledger != found:
            versions.put_ledger(change, change.guard, path, ledger, raw)
    return ledger


def _records(change, folder: Folder, ledger: dict, whole: list, rows: dict) -> int:
    """One asset's records, each read once and put if its bytes change; how many were put."""
    section, own, owner, kept = folder
    paths = [os.path.join(own, owner + library_files.RECORD_SUFFIX)]
    if kept:
        paths += [os.path.join(kept, name) for name in sorted(os.listdir(kept))
                  if library_files.version_number(name, owner, (library_files.RECORD_SUFFIX,)) is not None]
    read = {path: asset_record.load(path, older=True) for path in paths if os.path.isfile(path)}
    documents = {path: None if why else stored.brought(stored.RECORD, found, section)
                 for path, (found, why, _raw) in read.items()}
    for function in whole if kept else ():    # it fills `documents`, and says what changes in the material's row
        fields = function(own, owner, documents, ledger)
        if fields:
            rows[owner] = fields
    return sum(asset_record.put(change, path, document, read[path][2] if path in read else None)
               for path, document in documents.items() if document is not None)


def _database(change, section: str, rows: dict) -> None:
    """A section's database converted, with the changed fields `rows` of its rows."""
    if change.guard.read(section).verdict in (guard.FRESH, guard.MISSING):
        return    # no file: nothing to convert
    ticket, document = database(change.guard, section)
    if rows:
        table = dict(document.get("assets") or {})
        table.update({asset_id: dict(table[asset_id], **fields) for asset_id, fields in rows.items()
                      if isinstance(table.get(asset_id), dict)})
        document = dict(document, assets=table)
    change.put(ticket, document)
    change.keep_old(section)


def database(held, section: str) -> tuple:
    """(ticket, document) of a section's database, converted; Refused unless it reads."""
    reading = library_db.readable(held, section, older=True)
    return reading.ticket, stored.brought(stored.DATABASE, reading.document, section)
