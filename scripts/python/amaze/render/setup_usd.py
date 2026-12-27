"""A LOP setup's `<id>.usd`: what its saved nodes produce alone, staged with the save."""

import contextlib

import hou

from amaze import messages, preview
from amaze.core import library_files, material, usd_files
from amaze.helpers import helpers
from amaze.render import asset_usd, nodes

NODES = library_files.NODES
CONTEXT = usd_files.SETUP_CONTEXT


def usd_path(preferences, asset_id) -> str:
    """The setup's `<id>.usd` in its own folder; PathOutsideBase for an unsafe id."""
    return asset_usd.usd_path(preferences, asset_id, NODES)


def is_setup(asset) -> bool:
    """Whether the Node asset `asset` was saved from a LOP network."""
    return usd_files.is_setup(getattr(asset, "renderer", ""))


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


def _write(shown, path: str) -> None:
    if shown is None:
        raise usd_files.NotWritten(messages.USD_SETUP_IS_EMPTY)
    preview.write_stage(shown, path)


def staged(preferences, asset_id, items, shown) -> tuple:
    """`asset_usd.staged` for the LOP nodes in `items`: the stage of `shown`, one of them or None."""
    def write(_folder, path):
        with _alone(items, shown) if shown is not None else contextlib.nullcontext() as node:
            _write(node, path)
    return asset_usd.staged(preferences, asset_id, NODES, write)


def staged_from_saved(preferences, asset) -> tuple:
    """`staged` for the setup `asset` loaded from its saved network."""
    archive = material.payload_path(preferences, asset.mat_id, library_files.NETWORK_SUFFIX, NODES)
    named = str((asset.cop_net or {}).get("thumb_node", ""))    # the node shown when it was saved

    def write(_folder, path):
        with helpers.preserving_selection_and_current(), hou.undos.disabler(), \
                nodes.scratch_network("lopnet") as net:
            try:
                missing = nodes.load_items(net, archive)
            except hou.OperationInterrupted:    # an Esc is no verdict
                raise
            except hou.Error as exc:
                raise usd_files.NotWritten(messages.USD_MAT_DAMAGED, error=str(exc)) from exc
            if missing:
                raise asset_usd.lacks_type(missing)
            if not net.children():    # a setup is saved with a node in it ▸r/node-items
                raise usd_files.NotWritten(messages.USD_MAT_DAMAGED)
            _write((net.node(named) if named else None) or helpers.pick_cop_display_child(net), path)
    return asset_usd.staged(preferences, asset.mat_id, NODES, write)
