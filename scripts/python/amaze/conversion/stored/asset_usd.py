"""An asset saved without its `<id>.usd` gets the file, written from its saved network."""

from amaze.core import asset_record, library_files
from amaze.render import material_usd, nodes, setup_usd

WRITERS = {library_files.MATERIALS: material_usd, library_files.NODES: setup_usd}


def convert_one(item, _stopped, _to, preferences):
    """`item.source`, (section, asset), written: its `usd_files` entry, None once the file is there."""
    section, asset = item.source
    problem = nodes.NodeHandler(preferences).unreadable_payload(asset, section)
    if problem:    # still syncing, or in another format: no verdict on its nodes
        raise OSError(problem)
    staged, lacks = WRITERS[section].staged_from_saved(preferences, asset)
    asset_record.commit_staged_files(preferences, staged)
    return lacks
