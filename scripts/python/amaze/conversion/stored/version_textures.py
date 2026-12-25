"""The only module that knows a material's version without its own texture list; it gives it one."""

import os

from amaze.core import asset_record, library_files, texstore, versions

_FILES = (library_files.NETWORK_SUFFIX, library_files.RECORD_SUFFIX)    # either one shows a version


def material(own: str, owner: str, records: dict) -> dict:
    """Each version in the folder `own` its list, in `records`; the fields its row changes, or {}."""
    folder = os.path.join(own, library_files.VERSIONS)
    numbers = sorted({library_files.version_number(name, owner, _FILES) for name in (
        os.listdir(folder) if os.path.isdir(folder) else ())} - {None})
    paths = {number: os.path.join(folder, versions.file_stem(owner, number) + library_files.RECORD_SUFFIX)
             for number in numbers}
    lacking = [number for number in numbers if _says_none(records.get(paths[number], {}))]
    if not lacking:
        return {}
    every, base = _files_not_amazes(own), os.path.join(own, owner + library_files.RECORD_SUFFIX)
    lists, changed = dict.fromkeys(lacking, every), {}
    ledger = versions.ledger_in(os.path.join(folder, library_files.LEDGER), owner)
    active = int(ledger.get("active", 0) or 0)
    if active in lists and _still_is(own, owner, active, records.get(base), records.get(paths[active], {})):
        listed = _metadata(records[base]).get(versions.TEXTURE_LIST) or []
        if listed and active == versions.highest(ledger):    # the row's list is of its last save: this one
            lists[active] = listed
        elif listed != every:    # else another version's: both get the same, so the row still is its version
            changed = {versions.TEXTURE_LIST: every}
            records[base] = _with(records[base], every)
    for number, listed in lists.items():
        records[paths[number]] = _with(records.get(paths[number], {}), listed)
    return changed


def _metadata(document: dict) -> dict:
    return asset_record.sections_of(document)[asset_record.METADATA]


def _says_none(document) -> bool:
    """Whether a version's record has no list; a damaged one, None, is left as it is."""
    return document is not None and not isinstance(_metadata(document).get(versions.TEXTURE_LIST), list)


def _with(document: dict, listed: list) -> dict:
    return dict(document, metadata=dict(_metadata(document), **{versions.TEXTURE_LIST: listed}))


def _still_is(own: str, owner: str, number: int, base, version) -> bool:
    """Whether the material's own files are those of version `number`, its texture list aside."""
    if not base or version is None:
        return False
    one, other = (versions.document_of(asset_record.sections_of(_with(found, []))) for found in (base, version))
    return one == other and versions.same_files(*(
        {kind: stem + kind for kind in library_files.VERSION_SUFFIXES} for stem in (
            os.path.join(own, owner),
            os.path.join(own, library_files.VERSIONS, versions.file_stem(owner, number)))))


def _files_not_amazes(own: str) -> list:
    """Every file in the asset's folder that is not Amaze's own, as a texture list spells it."""
    library_dir = os.path.dirname(os.path.dirname(own))
    paths = [os.path.join(here, name) for here, _folders, names in os.walk(own) for name in names]
    return sorted(texstore.OWN_PREFIX + os.path.relpath(path, own).replace(os.sep, "/") for path in paths
                  if library_files.came_with_asset(os.path.relpath(path, library_dir)))
