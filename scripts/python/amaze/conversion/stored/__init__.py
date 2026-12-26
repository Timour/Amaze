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
SETTINGS, ADDON, THUMBNAILS = "settings", "add-on", "thumbnails"
FILES = {    # file outside a library, on one computer: the format this Amaze writes
    SETTINGS: 1,    # `settings.json`
    ADDON: 6,    # an installed add-on's `package.json`, and the package it came in
    THUMBNAILS: 1,    # a thumbnail cache's `manifest.json`
}
POLICY, VERSION_ENTRY = "policy", "library"    # DataBase.json's section and its entry of a library's numbers
CURRENT = policy.format_label(*STORES.values())
FORMS = ("0", "2.0") + tuple(    # what a library is converted from; "0" records no format
    "3.%d" % step for step in range(sum(STORES.values()) - sum(policy.FORMAT_3_0)))


LIBRARY, LEDGER, MATERIAL = "library", "ledger", "material"    # what a step takes: as the walk calls it
DOCUMENT, ROWS, MASTER = "document", "rows", "master"    # any file, one of assets' rows, DataBase.json


class Step(NamedTuple):
    """`store`, at a format from `since` up to `to`, brought to `to` by `function` of `module`."""

    store: str
    since: int
    to: int
    module: str    # imported on first use: the guard, below these modules, asks for them too
    function: str
    takes: str = DOCUMENT    # a file's own document comes with its section
    asked: bool = False    # only once the user said yes


STEPS = (    # in the order they run; each store's in the order of its formats
    Step(VERSION, policy.LAYOUT_2_0, 5, "layout", "convert", LIBRARY, asked=True),
    Step(VERSION, policy.LAYOUT_2_0, 12, "version_numbers", "ledger", LEDGER),
    Step(VERSION, 0, 12, "old_settings", "master", MASTER),
    Step(DATABASE, 0, 6, "category_ids", "database", ROWS),
    Step(DATABASE, 0, 7, "old_rows", "database", ROWS),
    Step(DATABASE, 0, 7, "saves_record", "database"),
    Step(RECORD, 0, 2, "category_ids", "record", ROWS),
    Step(RECORD, 0, 3, "ramp_counts", "record", ROWS),
    Step(RECORD, 0, 4, "expression_keys", "record", ROWS),
    Step(RECORD, 0, 4, "old_rows", "record", ROWS),
    Step(RECORD, 0, 3, "version_textures", "material", MATERIAL),    # compares builders: after their steps
    Step(SETTINGS, 0, 1, "old_settings", "settings"),
    Step(ADDON, 0, 6, "addon_license", "manifest"),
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
    return tuple(one or base for one, base in zip(found, policy.FORMAT_3_0))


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


def brought(store: str, document, section: str = ""):
    """A `section`'s database or record, or a file, in this Amaze's format; one in it as it is."""
    this, was = {**STORES, **FILES}[store], format_of(document)
    if not isinstance(document, dict) or was >= this:
        return document
    steps = [step for step in STEPS if step.store == store and was < step.to]
    return dict(through(steps, document, section), format=this)    # a file no step takes is in the form already


def through(steps, document: dict, section: str = "") -> dict:
    """A document through those of `steps` that take one of its section."""
    taken = [DOCUMENT] + [ROWS] * (section in library_files.LISTS) + [MASTER] * (section == library_files.MASTER)
    for step in steps:
        if step.takes in taken:
            document = function(step)(document, section)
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
