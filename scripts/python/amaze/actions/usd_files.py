"""The `<id>.usd` of each asset recorded without one, written while the library is open."""

import functools

import hou

from amaze import conversion, messages
from amaze.conversion import stored
from amaze.core import asset_record, background, debug, library_db, library_files, material, usd_files
from amaze.core.library import row_of
from amaze.render import nodes

UPDATE = messages.WORK_LIBRARY_USD % stored.CURRENT    # the run an update of the library starts
OTHER = messages.WORK_USD_FILES    # any other run


def write_waiting(preferences, updated: bool = False) -> None:
    """Write what waits and can be written here, an asset a turn; `updated`: an update left it."""
    works, library = background.library_works, library_db.key_of(preferences)
    queued = works.items_of(library)
    items = [(section, asset_id) for section in library_files.ASSET_SECTIONS
             for asset_id in usd_files.waiting(preferences, section, nodes.node_type_available)
             if (section, asset_id) not in queued]
    if items:
        lacking = []    # for each asset tried, whether the library still records it without its file
        works.submit(background.Work(
            UPDATE if updated else OTHER, items, None, functools.partial(_take, preferences, lacking),
            functools.partial(_tell, lacking), parallel=1,    # each asset is saved as it is written
            name=functools.partial(_name, preferences), owner=library))


def stop(library_dir) -> bool:
    """End the writing in one library, what is left still recorded; whether an update's run ended."""
    library = library_db.folder_key(library_dir)
    going = background.library_works.work_of(library)
    background.library_works.cancel(library, now=True)
    return going is not None and going.title == UPDATE


def _row(preferences, item) -> dict:
    """The asset's row as it is now; {} once it was deleted."""
    section, asset_id = item
    return library_db.document(preferences, section).get("assets", asset_id) or {}


def _name(preferences, item) -> str:
    return str(_row(preferences, item).get("name") or "")


def _tell(lacking: list, _stopped: bool) -> None:
    """The run's end on the status line, when a file it tried is not there."""
    if any(lacking):
        debug.status(messages.USD_FILES_NOT_WRITTEN % (sum(lacking), len(lacking)))


def _take(preferences, lacking: list, item, _outcome) -> None:
    """One asset's turn, and into `lacking` what the record says of it after."""
    section, asset_id = item
    library_db.flush(preferences)    # a rename waiting to be saved moves the asset's folder
    if not library_db.accepts(preferences, section):    # updated by a newer Amaze, or gone away
        background.library_works.cancel(library_db.key_of(preferences))
        return
    row = _row(preferences, item)
    if not row or usd_files.listed(preferences, section, asset_id) is None:
        return    # deleted, or saved with its file, since it was queued
    try:
        _write(preferences, item, row)
    finally:    # read now: at the end the settings may name another library
        lacking.append(usd_files.listed(preferences, section, asset_id) is not None)


def _write(preferences, item, row: dict) -> None:
    """One asset's file and entry, saved as one change; both stay as they were after an Esc."""
    section, asset_id = item
    asset, staged = material.Material.from_dict(row_of(asset_id, row)), ()
    try:
        staged, found = conversion.convert_one(conversion.ASSET, conversion.Item(
            (section, asset), conversion.NETWORK, asset.name), conversion.USD, {"preferences": preferences})
    except hou.OperationInterrupted:
        return
    except OSError as exc:    # no verdict on its nodes
        found = usd_files.stopped_by(exc)
    guard = library_db.guard_of(preferences)
    saved = usd_files.save_asset(preferences, section, asset_id, found,
                                 lambda change: asset_record.add_staged(change, guard, staged))
    if saved:
        return
    asset_record.discard(staged)
    if staged and saved.raised is not None:    # its file did not go: why, for the next open
        saved = usd_files.save_asset(preferences, section, asset_id, usd_files.stopped_by(saved.raised))
    if not saved:    # the database takes nothing either, so no other asset's would be saved
        background.library_works.cancel(library_db.key_of(preferences))
        library_db.report_save(saved, section)
