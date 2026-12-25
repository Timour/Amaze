"""A whole library to this Amaze's format: one walk over its files for every step it still needs."""

import os

from amaze.conversion import Stopped, stored
from amaze.core import asset_record, library_files, library_settings


def convert_one(item, stopped, _to, user: str) -> int:
    """The Conversion Engine's call: the library of the guard `item.source`; how many files changed."""
    held, changed = item.source, 0
    steps = stored.standing(library_settings.library_formats(held.dir))
    for step in steps:
        if step.store == stored.VERSION:    # it moves files, so before the walk that looks for them
            changed += stored.function(step)(held, user)
    stores, change = {step.store for step in steps}, held.change(user)
    for section, folder in library_files.SECTION_FOLDERS.items():
        if stored.DATABASE in stores:
            _database(change, held, section)
        for path in _records(held.path(folder)) if stored.RECORD in stores else ():
            if stopped():
                raise Stopped()    # before the commit: nothing of the walk is written
            changed += asset_record.put_converted(change, held, path)
    return changed + len(change.commit())


def _database(change, held, section: str) -> None:
    reading = held.read(section)
    if reading.writable and reading.document:
        change.put(reading.ticket, reading.document)    # the read converts it; unchanged bytes are kept
        change.keep_old(section)


def _records(base: str):
    """The path of each `<id>.json` in the asset folders under `base`."""
    for owned in sorted(os.listdir(base)) if os.path.isdir(base) else ():
        owner = library_files.folder_id(owned)
        path = os.path.join(base, owned, owner + library_files.RECORD_SUFFIX) if owner else ""
        if path and os.path.isfile(path):
            yield path
