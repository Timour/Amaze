"""Text helpers for messages: joined lists of names, byte sizes, and names valid in USD."""

import re

from amaze import messages

SUMMARY_LINES = 10    # the detail lines a summary shows before it says how many more there are


def and_list(words) -> str:
    """`a`, `a and b`, `a, b and c` - the list punctuation every message uses, defined only here."""
    words = list(words)
    if len(words) <= 1:
        return "".join(words)
    return "%s and %s" % (", ".join(words[:-1]), words[-1])


def first_lines(lines) -> list:
    """The first ten of a summary's detail lines, then one saying how many more there are."""
    lines = list(lines)
    more = len(lines) - SUMMARY_LINES
    return lines[:SUMMARY_LINES] + ([messages.MORE_LINES % more] if more > 0 else [])


def count(number: int, noun: str, plural: str = "") -> str:
    """`1 file`, `3 files`, `2 copies` with `plural`: a number and its noun as messages show it."""
    return "%d %s" % (number, noun if number == 1 else plural or noun + "s")


def byte_size(count: int) -> str:
    """`16 GB`, `1.5 MB`, `4 KB`, `900 bytes`: a size as messages show it, one decimal at most."""
    for unit, scale in (("GB", 1024 ** 3), ("MB", 1024 ** 2), ("KB", 1024)):
        if count >= scale:
            return "%s %s" % (("%.1f" % (count / scale)).rstrip("0").rstrip("."), unit)
    return "%d bytes" % count


def sanitize_usd_path(path: str, digit_may_lead: bool = False) -> str:
    """`path` as a node or USD prim name: other characters become `_`; a digit leads only if allowed."""
    clean = re.sub("[^a-zA-Z0-9]", "_", path)
    if clean and clean[0].isdigit() and not digit_may_lead:
        clean = "_" + clean
    return clean
