"""The only module that knows what earlier Amazes left in an asset's row; it rewrites the row."""

import re

from amaze.core import asset_record, library_files, material, renderers

_KARMA = ("MaterialX", "MtlX")    # names a material's renderer had before Karma
_RETIRED = frozenset({"favorite", "icon", "builder", "uid", "mat_id"})    # fields nothing reads
_HEX = re.compile(r"#?[0-9a-fA-F]{6}")


def database(document: dict, section: str) -> dict:
    """A section database with each row rewritten."""
    rows = document.get("assets")
    if not isinstance(rows, dict):
        return document
    return dict(document, assets={key: rewritten(row, section) for key, row in rows.items()})


def record(document: dict, section: str) -> dict:
    """An `<id>.json` with its copy of the row rewritten."""
    if not document.get("metadata"):
        return document    # no row in it: a version's, or one saved without
    found = dict(document, metadata=rewritten(document["metadata"], section))
    names, row = document.get(asset_record.NAMES), found["metadata"]
    if isinstance(names, dict) and isinstance(row, dict):    # a name is kept only for a category of the row
        found[asset_record.NAMES] = {key: name for key, name in names.items() if key in row.get("categories", ())}
    return found


def rewritten(row, section: str):
    """One asset's row of `section` as this Amaze writes it; every field not named here is kept."""
    if not isinstance(row, dict):
        return row
    row = {key: value for key, value in row.items() if key not in _RETIRED}
    if "categories" in row:
        row["categories"] = material.category_names(row["categories"])[:1]
    if section == library_files.MATERIALS and row.get("renderer") in _KARMA:
        row["renderer"] = renderers.KARMA.key
    if section == library_files.NODES and not str(row.get("renderer") or "").strip():
        row["renderer"] = renderers.UNKNOWN_CONTEXT
    if section == library_files.COLORS and "colors" in row and not (
            isinstance(row.get("ramp"), dict) and row["ramp"]):
        row["ramp"] = material.banded_ramp([one for one in row["colors"] if _is_colour(one)]
                                           if isinstance(row["colors"], list) else [])
    return row


def _is_colour(one) -> bool:
    return isinstance(one, dict) and _HEX.fullmatch(str(one.get("hex"))) is not None
