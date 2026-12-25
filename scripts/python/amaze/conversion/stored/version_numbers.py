"""The only module that knows a version list without its highest number; it gives it one."""


def ledger(document: dict) -> dict:
    """A `versions.json` with the highest number ever given out: its last version's when it has none."""
    if isinstance(document.get("highest"), int):
        return document
    numbers = [row.get("n") for row in document["versions"] if isinstance(row, dict)]
    return dict(document, highest=max([number for number in numbers if isinstance(number, int)] + [0]))
