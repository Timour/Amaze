"""An asset saved without its `<id>.usd` gets the file, written from its saved network."""

from amaze.core import library_files
from amaze.render import material_usd, nodes, setup_usd

WRITERS = {library_files.MATERIALS: material_usd, library_files.NODES: setup_usd}


def convert_one(item, _stopped, _to, preferences):
    """`item.source`, (section, asset), as `asset_usd.staged`: the caller saves its files and entry."""
    section, asset = item.source
    problem = nodes.NodeHandler(preferences).unreadable_payload(asset, section)
    if problem:    # still syncing, or in another format: no verdict on its nodes
        raise OSError(problem)
    return WRITERS[section].staged_from_saved(preferences, asset)
