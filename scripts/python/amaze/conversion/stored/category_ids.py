"""The only module that knows categories stored by name; it gives each one an id."""

import uuid

from amaze.core import category_list, material

NAMESPACE = uuid.UUID("def650ab-1698-4075-ace9-21aacbfa95f3")    # never changed: ids follow it


def id_for(name: str) -> str:
    """The id a category stored as `name` gets, the same on every computer."""
    return uuid.uuid5(NAMESPACE, name).hex


def _names(value) -> list:
    """The category names a row holds, All left out."""
    return [name for name in material.category_names(value) if not category_list.is_all(name)]


def database(document: dict, _section: str) -> dict:
    """A section database that names its categories, with them under ids."""
    table, rows = document.get("categories"), document.get("assets")
    listed = {}
    for name, entry in (table.items() if isinstance(table, dict) else ()):
        named = str(name).strip()
        if named and not category_list.is_all(named) and id_for(named) not in listed:
            listed[id_for(named)] = dict(entry if isinstance(entry, dict) else {}, name=named)
    after = max([category_list._order(entry) for entry in listed.values()] + [-1]) + 1
    found = dict(document, categories=listed)
    if isinstance(rows, dict):
        found["assets"] = {}
        for asset_id, row in rows.items():
            if isinstance(row, dict) and "categories" in row:
                names = _names(row["categories"])
                for named in names:
                    if id_for(named) not in listed:    # a name its rows use and its list lacks
                        listed[id_for(named)] = {"name": named, "order": after}
                        after += 1
                row = dict(row, categories=[id_for(named) for named in names])
            found["assets"][asset_id] = row
    return found


def record(document: dict, _section: str) -> dict:
    """An `<id>.json` that names its categories, with their ids, the names kept beside them."""
    found = dict(document)
    metadata = document.get("metadata")
    if isinstance(metadata, dict) and "categories" in metadata:
        names = _names(metadata["categories"])
        found["metadata"] = dict(metadata, categories=[id_for(name) for name in names])
        if names:
            found["category_names"] = {id_for(name): name for name in names}
    return found
