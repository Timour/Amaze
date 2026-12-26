"""The only module that knows a database without the record of which assets have no USD file."""

from amaze.core import usd_files


def database(document: dict, section: str, library_dir: str) -> dict:
    """A database with an entry for each asset whose folder lacks the file: one look at the disk."""
    return usd_files.marked(document, section, library_dir)
