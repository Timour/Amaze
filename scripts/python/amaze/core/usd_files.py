"""The one record of which assets have no `<id>.usd`, and why: a section of their database."""

import os

from amaze import messages
from amaze.core import library_db, library_files, material
from amaze.core.guard import NO_USD
from amaze.helpers import hostos

WHY, NEEDS, AGAIN = "why", "needs", "again"    # the reason, the node type it waits for, not a last word
SETUP_CONTEXT = "Lop"    # the one context whose Node setups are written as USD


def entry(why: str = "", needs: str = "", again: bool = False) -> dict:
    """An asset's entry, all empty for not written yet; tried again unless `why` stands alone."""
    return {WHY: str(why or "").rstrip("."), NEEDS: str(needs or ""), AGAIN: bool(again)}


class NotWritten(Exception):
    """An asset gets no `<id>.usd`: its `entry`, in Amaze's words, and `error`, Houdini's for the log."""

    def __init__(self, why: str, needs: str = "", again: bool = False, error: str = "") -> None:
        super().__init__(why)
        self.entry, self.error = entry(why, needs, again), error


def stopped_by(exc: OSError) -> dict:
    """The entry of an asset the disk or a file stopped, no path in it: every computer reads it."""
    why = hostos.why_failed(exc)[1] if exc.errno else str(exc)    # without a number: a sentence of Amaze's own
    return entry(why.split("\n")[0], again=True)


def is_setup(renderer) -> bool:
    """Whether a Node asset's `renderer` says it was saved from a LOP network."""
    return str(renderer or "").strip().title() == SETUP_CONTEXT


def gets_one(section: str, renderer) -> bool:
    """Whether an asset of `section` is written as USD at all: a material, or a LOP setup."""
    return section == library_files.MATERIALS or (section == library_files.NODES and is_setup(renderer))


def marked(document: dict, section: str, library_dir: str, ids=None) -> dict:
    """A database with an entry for each row, or those of `ids`, whose folder holds no `<id>.usd`."""
    rows, found = document.get("assets") or {}, dict(document.get(NO_USD) or {})
    for asset_id in rows if ids is None else ids:
        row = rows.get(asset_id)
        if (isinstance(row, dict) and asset_id not in found and library_files.is_safe_id(asset_id)
                and gets_one(section, row.get("renderer"))
                and not os.path.isfile(os.path.join(material.folder_in(library_dir, section, asset_id),
                                                    asset_id + library_files.USD_SUFFIX))):
            found[asset_id] = entry()
    return dict(document, **{NO_USD: found}) if found else document


def note(preferences, section: str, asset_id, found) -> None:
    """The entry of an asset just written, None for one with its file; the caller's save writes it."""
    held = library_db.document(preferences, section)
    with library_db.library_for(preferences).holding():
        if found is None:
            held.drop(NO_USD, str(asset_id))
        else:
            held.put(NO_USD, str(asset_id), found)


def save_asset(preferences, section: str, asset_id, found, also=None, row=None):
    """The entry `found`, a new `row` and the files of `also` saved as ONE change, or none of them."""
    held, key = library_db.document(preferences, section), str(asset_id)
    was, lacked = held.get("assets", key), listed(preferences, section, key)

    def give(its_row, its_entry) -> None:
        with library_db.library_for(preferences).holding():    # the save is made here, at once
            if its_row is not None:
                held.put("assets", key, its_row)
            elif row is not None:    # another session deleted it meanwhile
                held.drop("assets", key)
            note(preferences, section, key, its_entry)
    give(row, found)
    saved = library_db.save(preferences, section, also=also, report=False)    # the caller tells
    if not saved:
        give(was, lacked)
    return saved


def listed(preferences, section: str, asset_id):
    """The entry of an asset, None for none."""
    return library_db.document(preferences, section).get(NO_USD, str(asset_id))


def waiting(preferences, section: str, has_type) -> list:
    """The assets to write here: `has_type` says whether this session has a node type."""
    known, found = {}, []
    for asset_id, held in library_db.document(preferences, section).table(NO_USD).items():
        needs = str(held.get(NEEDS) or "")
        if needs and needs not in known:
            known[needs] = has_type(needs)
        if (known[needs] if needs else held.get(AGAIN) or not held.get(WHY)) and os.path.isfile(
                material.payload_path(preferences, asset_id, library_files.NETWORK_SUFFIX, section)):
            found.append(asset_id)    # one whose network is not here yet is still being synced
    return found


def why_none(preferences, section: str, asset_id) -> str:
    """Why an asset has no `<id>.usd` to point at; "" when the file is there."""
    if os.path.isfile(material.payload_path(preferences, asset_id, library_files.USD_SUFFIX, section)):
        return ""
    held = listed(preferences, section, asset_id)
    if held is None:
        return messages.USD_NOT_IN_LIBRARY
    if held.get(NEEDS):
        return messages.USD_NEEDS_NODE_TYPE % held[NEEDS]
    return str(held.get(WHY) or "") or messages.USD_NOT_WRITTEN_YET
