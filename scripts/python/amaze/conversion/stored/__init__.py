"""Saved data: each store a library keeps, its format, and the steps from an older one."""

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
CURRENT = policy.format_label(*STORES.values())
FORMS = ("0", "2.0") + tuple(    # what a library is converted from; "0" records no format
    "3.%d" % step for step in range(sum(STORES.values()) - sum(policy.FORMAT_3_0)))


LIBRARY, MATERIAL, DOCUMENT = "library", "material", "document"    # what a step is given


class Step(NamedTuple):
    """`store`, at a format from `since` up to `to`, brought to `to` by `function` of `module`."""

    store: str
    since: int
    to: int
    module: str    # imported on first use: the guard, below these modules, asks for them too
    function: str
    takes: str = DOCUMENT    # LIBRARY: the guard, the user; MATERIAL: its folder, its id, its records
    asked: bool = False    # only once the user said yes


STEPS = (    # in the order they run; each store's in the order of its formats
    Step(VERSION, policy.LAYOUT_2_0, 5, "layout", "convert", LIBRARY, asked=True),
    Step(DATABASE, 0, 6, "category_ids", "database"),
    Step(RECORD, 0, 2, "category_ids", "record"),
    Step(RECORD, 0, 3, "ramp_counts", "record"),
    Step(RECORD, 0, 3, "version_textures", "material", MATERIAL),    # compares builders: after the ramps
)


def standing(formats) -> tuple:
    """The steps a library of these format numbers, in the order of STORES, still needs."""
    found = dict(zip(STORES, formats))
    return tuple(step for step in STEPS if step.since <= found[step.store] < step.to)


def function(step: Step):
    return getattr(importlib.import_module("amaze.conversion.stored." + step.module), step.function)


def brought(store: str, document):
    """A database or record in this Amaze's format; one already in it is returned as it is."""
    if isinstance(document, dict):
        for step in STEPS:
            if (step.store, step.takes) == (store, DOCUMENT) and format_of(document) < step.to:
                document = dict(function(step)(document), format=step.to)
    return document


def format_of(document) -> int:
    """The format a database or record says it is in; 0 when it says none."""
    try:
        return int(document.get("format", 0) or 0)
    except (TypeError, ValueError, AttributeError):
        return 0
