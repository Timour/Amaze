"""The `<id>.usd` of each asset recorded without one, written while the library is open."""

import functools
import os

import hou

from amaze import conversion, messages
from amaze.conversion import stored
from amaze.core import background, library_db, library_files, material, usd_files
from amaze.render import nodes

TITLE = messages.WORK_LIBRARY_USD % stored.CURRENT    # on the pane's bar and in the status line


def write_waiting(preferences) -> None:
    """Write what waits and can be written here, one asset a turn of Houdini's loop."""
    works, library = background.library_works, library_db.key_of(preferences)
    queued = works.items_of(library)
    items = [(section, asset_id) for section in library_files.ASSET_SECTIONS
             for asset_id in usd_files.waiting(preferences, section, nodes.node_type_available)
             if (section, asset_id) not in queued]
    if items:
        works.submit(background.Work(
            TITLE, items, None, functools.partial(_write, preferences),
            functools.partial(_save, preferences), parallel=1,
            name=functools.partial(_name, preferences), owner=library))


def stop() -> None:
    """Stop the writing, before the library changes; what is left is still recorded."""
    background.library_works.cancel(now=True)


def _row(preferences, item) -> dict:
    """The asset's row as it is now; {} once it was deleted."""
    section, asset_id = item
    return library_db.document(preferences, section).get("assets", asset_id) or {}


def _name(preferences, item) -> str:
    return str(_row(preferences, item).get("name") or "")


def _write(preferences, item, _outcome) -> None:
    """One asset's file, and what is recorded of it; it stays recorded as it was after an Esc."""
    section, asset_id = item
    if not library_db.accepts(preferences, section):    # updated by a newer Amaze, or gone away
        background.library_works.cancel(library_db.key_of(preferences))
        return
    row = _row(preferences, item)
    if not row or usd_files.listed(preferences, section, asset_id) is None:
        return    # deleted, or saved with its file, since it was queued
    lacks = None
    if not os.path.isfile(material.payload_path(    # there already: Houdini ended before this was saved
            preferences, asset_id, library_files.USD_SUFFIX, section)):
        asset = material.Material.from_dict(dict(row, id=asset_id))
        try:
            lacks = conversion.convert_one(conversion.ASSET, conversion.Item(
                (section, asset), conversion.NETWORK, asset.name), conversion.USD, {"preferences": preferences})
        except hou.OperationInterrupted:
            return
        except OSError as exc:    # no verdict on its nodes
            lacks = usd_files.entry(str(exc), again=True)
    usd_files.note(preferences, section, asset_id, lacks)


def _save(preferences, _stopped) -> None:
    """The record as the work left it, saved once for all its assets."""
    for section in library_files.ASSET_SECTIONS:
        if library_db.document(preferences, section).dirty:
            library_db.save(preferences, section)
