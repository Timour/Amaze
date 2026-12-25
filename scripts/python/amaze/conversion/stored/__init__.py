"""Saved data: each store of a library and file of a computer, its format, the steps from an older."""

from __future__ import annotations

import importlib
from typing import NamedTuple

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
CURRENT = policy.format_label(*STORES.values())
FORMS = ("0", "2.0") + tuple(    # what a library is converted from; "0" records no format
    "3.%d" % step for step in range(sum(STORES.values()) - sum(policy.FORMAT_3_0)))


LIBRARY, LEDGER, MATERIAL, DOCUMENT = "library", "ledger", "material", "document"    # what a step is given
MASTER = "master"    # a step given the library's DataBase.json, which is put with the new stamp


class Step(NamedTuple):
    """`store`, at a format from `since` up to `to`, brought to `to` by `function` of `module`."""

    store: str
    since: int
    to: int
    module: str    # imported on first use: the guard, below these modules, asks for them too
    function: str
    takes: str = DOCUMENT    # it and its section; LEDGER: a version list; else as the walk calls it
    asked: bool = False    # only once the user said yes


STEPS = (    # in the order they run; each store's in the order of its formats
    Step(VERSION, policy.LAYOUT_2_0, 5, "layout", "convert", LIBRARY, asked=True),
    Step(VERSION, policy.LAYOUT_2_0, 12, "version_numbers", "ledger", LEDGER),
    Step(VERSION, 0, 12, "old_settings", "master", MASTER),
    Step(DATABASE, 0, 6, "category_ids", "database"),
    Step(DATABASE, 0, 7, "old_rows", "database"),
    Step(RECORD, 0, 2, "category_ids", "record"),
    Step(RECORD, 0, 3, "ramp_counts", "record"),
    Step(RECORD, 0, 4, "expression_keys", "record"),
    Step(RECORD, 0, 4, "old_rows", "record"),
    Step(RECORD, 0, 3, "version_textures", "material", MATERIAL),    # compares builders: after their steps
    Step(SETTINGS, 0, 1, "old_settings", "settings"),
    Step(ADDON, 0, 6, "addon_license", "manifest"),
    Step(THUMBNAILS, 0, 1, "failure_tags", "entries"),
)


def standing(formats) -> tuple:
    """The steps a library of these format numbers, in the order of STORES, still needs."""
    found = dict(zip(STORES, formats))
    return tuple(step for step in STEPS
                 if step.store in found and step.since <= found[step.store] < step.to)


def function(step: Step):
    return getattr(importlib.import_module("amaze.conversion.stored." + step.module), step.function)


def brought(store: str, document, section: str = ""):
    """A `section`'s database or record, or a file, in this Amaze's format; one in it as it is."""
    if isinstance(document, dict):
        was = format_of(document)
        for step in STEPS:
            if (step.store, step.takes) == (store, DOCUMENT) and was < step.to:
                document = dict(function(step)(document, section), format=step.to)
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
