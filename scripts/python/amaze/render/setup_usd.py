"""A LOP setup's `<id>.usd`: what its saved nodes produce alone, staged with the save."""

import contextlib

import hou

from amaze import preview
from amaze.core import library_files, material
from amaze.helpers import helpers
from amaze.render import asset_usd, nodes

NODES = library_files.NODES
CONTEXT = "Lop"    # the one context whose setups are written as USD


def usd_path(preferences, asset_id) -> str:
    """The setup's `<id>.usd` in its own folder; PathOutsideBase for an unsafe id."""
    return asset_usd.usd_path(preferences, asset_id, NODES)


def is_setup(asset) -> bool:
    """Whether the Node asset `asset` was saved from a LOP network."""
    return str(getattr(asset, "renderer", "") or "").strip().title() == CONTEXT


@contextlib.contextmanager
def _alone(items, shown):
    """The node whose stage `items` produce alone: `shown`, or its copy when other nodes feed them."""
    held = [item for item in items if isinstance(item, hou.Node)]
    if not any(source is not None and source not in held for node in held for source in node.inputs()):
        yield shown
        return
    with helpers.preserving_selection_and_current(), hou.undos.disabler(), \
            nodes.scratch_network("lopnet") as net:    # copyNodesTo clears the selection ▸r/node-graph
        hou.copyNodesTo(held, net)
        yield net.node(shown.name())


def staged(preferences, asset_id, items, shown) -> list:
    """`<id>.usd` of the LOP nodes in `items`, the stage of `shown` among them: staged with a save."""
    def write(_folder, path):
        with _alone(items, shown) as node:
            preview.write_stage(node, path)
    return asset_usd.staged(preferences, asset_id, NODES, write)


def staged_from_saved(preferences, asset) -> list:
    """`staged` for the setup `asset` loaded from its saved network."""
    archive = material.payload_path(preferences, asset.mat_id, library_files.NETWORK_SUFFIX, NODES)
    named = str((asset.cop_net or {}).get("thumb_node", ""))    # the node shown when it was saved

    def write(_folder, path):
        with helpers.preserving_selection_and_current(), hou.undos.disabler(), \
                nodes.scratch_network("lopnet") as net:
            try:
                net.loadItemsFromFile(archive)
            except OSError as exc:
                raise hou.OperationFailed(str(exc)) from exc
            shown = (net.node(named) if named else None) or helpers.pick_cop_display_child(net)
            if shown is None:
                raise hou.OperationFailed("the setup holds no node")
            preview.write_stage(shown, path)
    return asset_usd.staged(preferences, asset.mat_id, NODES, write)


def ensure(preferences, asset) -> bool:
    """Write the setup's `<id>.usd` from its saved network when it has none; True when it is there."""
    return asset_usd.ensure(preferences, asset.mat_id, NODES,
                            lambda: staged_from_saved(preferences, asset))
