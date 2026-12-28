"""Saving, loading and rendering a Node asset in Houdini. ▸archive/actions/nodes.py"""

import hou

from amaze import messages
from amaze.actions import materials as material_actions
from amaze.core import debug, material, renderers, renders, tile_icons, usd_files
from amaze.helpers import helpers
from amaze.render import cop_nodes, nodes, setup_usd


def add_asset(model, node: hou.Node, cats: str, tags: str,
              items: list | None = None, name: str = "") -> str:
    """Save `node`, or `items` in it, with its row as one unit: its label, empty, or nodes.SaveRefused."""
    handler = nodes.NodeHandler(model.preferences)
    new_mat = material.Material()
    context = cop_nodes.context_of(node, items)
    label = (context or "NODE").upper()
    new_mat.set_data(name.strip() or node.name(), cats, tags, label)
    new_mat.node_color = nodes.custom_node_color(node)

    def save(staging, _own):
        handler.staging = staging    # the files are committed together with the row, as one change
        handler.save_node_cop(node, new_mat.mat_id, items=items)
        new_mat.cop_net = handler.cop_info    # holds `thumb_node`, read from the display flag
        material_actions.keep_textures(new_mat, handler.texture_inventory)    # its linked nodes' files
        usd_files.note(model.preferences, nodes.NODES, new_mat.mat_id, handler.no_usd)
        return True
    if not model.save_new(new_mat, save):
        return ""
    if handler.committed():
        row = model.find_asset_row_by_id(new_mat.mat_id)
        if row >= 0:
            model.repaint_tile(row)    # the thumbnail was rendered after the tile appeared
    nodes.stamp_asset_id(node, new_mat.mat_id)
    return label


def import_asset_to_scene(model, index, context_node=None):
    """Rebuild the saved network in the scene, in `context_node` when given: (ok, reason, created)."""
    asset, preferences = model.assets[index.row()], model.preferences
    lopnet = material_actions.reference_network(context_node)
    path = (material_actions.reference_file(preferences, asset, nodes.NODES)
            if lopnet is not None and setup_usd.is_setup(asset) else None)
    if path is not None:    # a LOP setup set to Reference, into a LOP network: its file, no nodes
        if not path:
            return False, "", []
        return True, "", [material_actions.file_lop(    # the LOP Import USD As names, as a USD file's
            preferences, lopnet, asset, path, preferences.usd_import, wired=context_node is None)]
    handler = nodes.NodeHandler(preferences)
    return handler.import_cop_asset(asset, context_node=context_node)


def _render_setup(model, asset) -> str:
    """Render Image on a LOP setup: its USD file through husk; the text to show, empty for none."""
    from amaze import preview
    from amaze.render import thumbs
    asset_id = str(asset.mat_id)
    why = usd_files.why_none(model.preferences, nodes.NODES, asset_id)
    if why:
        return messages.SETUP_HAS_NO_USD % (asset.name, why)
    if not preview.ocio_from_viewer():
        return messages.NO_SCENE_VIEWER_FOR_THUMBNAIL
    material_actions.connect(model)    # its tile is repainted when the picture is in
    thumbs.ThumbNailRenderer.render_usd_file(
        model.preferences, setup_usd.usd_path(model.preferences, asset_id), asset_id,
        tile_icons.thumbnail_path(model.preferences, asset_id, nodes.NODES))
    return ""


def render_thumbnail(model, row: int) -> str:
    """Re-render one asset's tile from saved files: the text to show, empty for none."""
    said = ""
    try:
        asset = model.assets[row]
        info = asset.cop_net or {}
        from amaze.render import thumbs
        thumber = thumbs.ThumbNailRenderer(model.preferences)
        context = str(asset.renderer or "").upper()
        if setup_usd.is_setup(asset):
            return _render_setup(model, asset)
        outcome = thumber.render_network_thumbnail(    # None for a context with no picture
            context, str(asset.mat_id),
            str(info.get("thumb_node", "")))
        if outcome is None:
            debug.note(
                "%s networks have no picture to render, so "
                "this tile keeps its node icon. Only "
                "Copernicus, SOP and LOP networks can be "
                "rerendered." % context)
    except hou.OperationInterrupted:    # Esc: the pass over the tiles stops, it is no failure
        raise
    except Exception as exc:
        debug.note(
            "the thumbnail could not be rerendered (%s). The tile "
            "keeps the picture it had, and the saved network is "
            "unchanged." % exc)
    finally:
        model.repaint_tile(row)
    return said


def render_thumbnails(model, rows) -> str:
    """Render Image on Node tiles, each row in turn until Esc: the text to show, empty for none."""
    rows = [row for row in rows if 0 <= row < model.rowCount()]
    if not rows or not model.takes_edits():    # the write gate, before any file or render
        return ""
    said = []
    left = [str(asset.mat_id) if renderers.can_hold_a_render(asset.renderer) else None
            for asset in (model.assets[row] for row in rows)]
    try:
        with helpers.render_operation() as operation:
            for done, row in enumerate(rows):
                renders.tiles.tell(renders.IN_HOUDINI, left[done:])
                operation.updateProgress(done / len(rows))    # raises after an Esc, in a render too
                said.append(render_thumbnail(model, row))
    except hou.OperationInterrupted:
        debug.event("thumb", "render image interrupted", done=len(said), total=len(rows))
    finally:
        renders.tiles.tell(renders.IN_HOUDINI, ())
    return next((text for text in said if text), "")
