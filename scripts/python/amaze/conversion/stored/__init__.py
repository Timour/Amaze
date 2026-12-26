"""Saved data: each store of a library and file of a computer, its format, the steps from an older."""

from __future__ import annotations

import importlib
from typing import NamedTuple

from amaze.core import library_files
from amaze.core import library_policy as policy

VERSION, DATABASE, RECORD = "version", "database", "record"    # the stores, as the policy names them
STORES = {    # store: the format this Amaze writes; an older Amaze reads the numbers in that file
    VERSION: policy.LIBRARY_VERSION,    # which files a library holds, and where
    DATABASE: policy.DATABASE_FORMAT,    # each section's database
    RECORD: policy.RECORD_FORMAT,    # each asset's `<id>.json`
}
SETTINGS, THUMBNAILS = "settings", "thumbnails"
FILES = {    # file outside a library, on one computer: the format this Amaze writes
    SETTINGS: 1,    # `settings.json`
    THUMBNAILS: 1,    # a thumbnail cache's `manifest.json`
}
POLICY, VERSION_ENTRY = "policy", "library"    # DataBase.json's section and its entry of a library's numbers
CURRENT = policy.format_label(*STORES.values())
FORMS = tuple("3.%d" % step for step in range(    # what a library is converted from, Amaze 2.0.0's first
    sum(policy.FORMAT_2_0_0) - sum(policy.FORMAT_3_0), sum(STORES.values()) - sum(policy.FORMAT_3_0)))


MATERIAL = "material"    # what a step takes: a material's records and version list, as the walk has them
DOCUMENT, ROWS, MASTER = "document", "rows", "master"    # any file, one of assets' rows, DataBase.json
FOLDERS = "folders"    # a database whose assets have folders, with the library's folder beside it


class Step(NamedTuple):
    """`store`, at a format from `since` up to `to`, brought to `to` by `function` of `module`."""

    store: str
    since: int
    to: int
    module: str    # imported on first use: the guard, below these modules, asks for them too
    function: str
    takes: str = DOCUMENT    # a file's own document comes with its section


STEPS = (    # in the order they run; a library's start at what Amaze 2.0.0 wrote
    Step(VERSION, 6, 12, "old_settings", "master", MASTER),
    Step(DATABASE, 6, 7, "old_rows", "database", ROWS),
    Step(DATABASE, 6, 7, "saves_record", "database"),
    Step(DATABASE, 6, 8, "no_usd", "database", FOLDERS),
    Step(RECORD, 2, 3, "ramp_counts", "record", ROWS),
    Step(RECORD, 2, 4, "expression_keys", "record", ROWS),
    Step(RECORD, 2, 4, "old_rows", "record", ROWS),
    Step(RECORD, 2, 3, "version_textures", "material", MATERIAL),    # compares builders: after their steps
    Step(SETTINGS, 0, 1, "old_settings", "settings"),
    Step(THUMBNAILS, 0, 1, "failure_tags", "entries"),
)


def stamped(master) -> tuple:
    """A library's three numbers, in the order of STORES, from its DataBase.json; zeros for none."""
    entry = ((master or {}).get(POLICY) or {}).get(VERSION_ENTRY)
    found = [entry.get(store) if isinstance(entry, dict) else None for store in STORES]
    found = [one if isinstance(one, int) and not isinstance(one, bool) and one > 0 else 0
             for one in found]
    if not found[0]:
        return 0, 0, 0
    if found[0] < policy.FORMAT_2_0_0[0]:
        return tuple(found)
    return tuple(max(pair) for pair in zip(found, policy.FORMAT_2_0_0))    # a repaired one says its version alone


def before_2_0(store: str, document) -> bool:
    """Whether an Amaze older than 2.0 wrote it: DataBase.json for VERSION, a database or a record."""
    number = stamped(document)[0] if store == VERSION else format_of(document)
    return number < dict(zip(STORES, policy.FORMAT_2_0_0))[store]


def written_by_newer(found) -> bool:
    """Whether any of a library's three numbers is above this Amaze's: asked at open and at each write."""
    return any(one > ours for one, ours in zip(found, STORES.values()))


def standing(formats) -> tuple:
    """The steps a library of these format numbers, in the order of STORES, still needs."""
    found = dict(zip(STORES, formats))
    return tuple(step for step in STEPS
                 if step.store in found and step.since <= found[step.store] < step.to)


def function(step: Step):
    return getattr(importlib.import_module("amaze.conversion.stored." + step.module), step.function)


def brought(store: str, document, section: str = "", library_dir: str = ""):
    """A database, with its library's folder, a record or a file, in this Amaze's format."""
    this, was = {**STORES, **FILES}[store], format_of(document)
    if not isinstance(document, dict) or was >= this:
        return document
    steps = [step for step in STEPS if step.store == store and was < step.to]
    return dict(through(steps, document, section, library_dir), format=this)    # no step: in the form already


def through(steps, document: dict, section: str = "", library_dir: str = "") -> dict:
    """A document through those of `steps` that take one of its section."""
    taken = [DOCUMENT] + [ROWS] * (section in library_files.LISTS) + [MASTER] * (section == library_files.MASTER)
    for step in steps:
        if step.takes in taken:
            document = function(step)(document, section)
        elif step.takes == FOLDERS and section in library_files.ASSET_SECTIONS:
            document = function(step)(document, section, library_dir)
    return document


def brought_row(row: dict, section: str) -> dict:
    """A package's row in this Amaze's form; it names its categories and says no format."""
    return importlib.import_module("amaze.conversion.stored.old_rows").rewritten(row, section)


def format_of(document) -> int:
    """The format a database or record says it is in; 0 when it says none."""
    try:
        return int(document.get("format", 0) or 0)
    except (TypeError, ValueError, AttributeError):
        return 0
