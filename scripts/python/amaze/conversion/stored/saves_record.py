"""The only module that knows the record of saves kept among a database's icons or marks."""

from amaze.core import guard, library_files

_KEY = "amaze:saves"    # its entry there


def database(document: dict, section: str) -> dict:
    """A database with the record in its own section; a computer already recorded there keeps that."""
    holder = "marks" if section == library_files.MASTER else "icons"
    entries = dict(document.get(holder) or {})
    if _KEY not in entries:
        return document
    old = guard.saves_in({guard.SAVES: entries.pop(_KEY)})
    return dict(document, **{holder: entries, guard.SAVES: dict(old, **guard.saves_in(document))})
