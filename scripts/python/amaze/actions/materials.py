"""Saving, loading, converting and rendering a Material in Houdini. ▸archive/actions/materials.py"""

import contextlib
import os

import hou
from PySide6 import QtCore

from amaze import conversion, messages
from amaze.core import asset_record, debug, geo_library, library, library_db, lop_assign, material
from amaze.core import renderers, texstore, usd_files, versions
from amaze.helpers import helpers
from amaze.render import asset_usd, cop_nodes, husk_job, nodes
from amaze.conversion.materials import ConversionReport, summary


def connect(model) -> None:
    """`model`'s tile repainted at a render's end; a switch or a capture told to the queue: once."""
    if not model.renders_connected:
        husk_job.jobs.thumbnailWritten.connect(model.thumbnail_written)    # a bound method
        model.pictureReplaced.connect(husk_job.jobs.forget)    # they are older than its picture
        model.versionReplaced.connect(husk_job.jobs.keep_for)    # they are of the version before
        model.renders_connected = True


class Saved(str):
    """A save's renderer, "" when nothing was saved; `told`: what the user is told of it."""

    told = ""    # shown by whoever started the save, once for one save or a batch of them
    no_version = ""    # a save-over's sentence when its new version was not written, told the same way


def _saved(renderer: str, name: str, handler) -> Saved:
    """A save's answer: its renderer, and what the user is told of the copy `handler` wrote."""
    saved, told = Saved(renderer), []
    if handler.sequence_paths:
        told.append(messages.MATERIAL_USES_IMAGE_SEQUENCE % (
            name, "\n".join(dict.fromkeys(handler.sequence_paths))))
    if handler.rebuilt_without:
        told.append(messages.REBUILT_WITHOUT % (name, ", ".join(handler.rebuilt_without)))
    saved.told = "\n\n".join(told)
    return saved


def add_asset(model, node: hou.Node, cats: str, tags: str,
              name: str | None = None, picture: str = "", render: bool = True,
              about: str | None = None, license: str | None = None, sources=()) -> Saved:
    """Save `node` and `sources` as one material: a `Saved`, empty if not saved; raises SaveRefused."""
    handler = nodes.NodeHandler(model.preferences)
    handler.supplied_thumbnail = picture    # a hosted picture, which replaces the render
    handler.render_after_save = render    # False: the caller renders its rows in one batch
    renderer = nodes.renderer_of(node)
    new_mat = material.Material()
    new_mat.set_data(name or node.name(), cats, tags, renderer, about=about, license=license)
    new_mat.node_color = nodes.custom_node_color(node)

    def save(staging, own):
        handler.staging = staging    # the files are committed together with the row, as one change
        handler.save_node(node, new_mat.mat_id, False, new_mat.name)
        for path in sources:    # a download's own files, at the folder's top level
            texstore.copy_file_into_library(path, model.preferences, own, staging, "")
        new_mat.cop_net = handler.cop_info
        keep_textures(new_mat, handler.texture_inventory)
        usd_files.note(model.preferences, nodes.MATERIALS, new_mat.mat_id, handler.no_usd)
        return True
    saved = model.save_new(new_mat, save)    # per row, so each tile appears as soon as it is saved
    debug.event("save", "save_node result", ok=saved, name=new_mat.name, renderer=renderer,
                node=node.path(), node_type=node.type().name(), mat_id=new_mat.mat_id)
    if not saved:
        return Saved()
    handler.committed()
    nodes.stamp_asset_id(node, new_mat.mat_id)    # a later save can offer Update Existing
    return _saved(renderer, new_mat.name, handler)


def keep_textures(mat, inventory) -> None:
    """The textures a save copied in, on the row in `_extra`, which old builds ignore."""
    mat._extra.pop("textures", None)
    if isinstance(inventory, (list, tuple)) and inventory:
        mat._extra["textures"] = list(inventory)


class UpdateRefused(Exception):
    """Raised when an update wrote nothing; its text goes in the one message after the save."""


def found_newer(model) -> bool:
    """Whether a write found the library updated by a newer Amaze; the write gate tells the user."""
    return library_db.guard_of(model.preferences).newer and not model.takes_edits()


def _saved_over(model, mat, node: hou.Node, handler):
    """`mat` as the save in `handler` leaves it, a new record; a COP file it needs no more is staged."""
    new = material.Material.from_dict(mat.get_as_dict())
    new.cop_net = handler.cop_info
    keep_textures(new, handler.texture_inventory)    # the new content's references replace the old
    new.renderer = nodes.renderer_of(node)
    new.node_color = nodes.custom_node_color(node)
    new.set_current_date()
    cop_path = model.asset_files(mat.mat_id).get("cop", "")
    if not new.cop_net and cop_path and os.path.exists(cop_path):
        handler.staging.append((asset_record.TRASH, cop_path, None))
    return new


def update_asset_content(model, row: int, node: hou.Node) -> Saved:
    """Rewrite `row`'s files from `node`: its `Saved`, empty when it was not saved; refusals raise."""
    from amaze.core import library_settings
    if row < 0 or row >= len(model.assets):
        raise UpdateRefused(messages.UPDATE_REFUSED_GONE)
    if not model.takes_edits():    # the write gate, before any file: refused, nothing is written
        return Saved()
    mat = model.assets[row]
    if not library_settings.policy_readable(model.preferences):  # every caller is checked here
        debug.event("library", "overwrite refused - the library's "
                    "policy cannot be read", mat_id=str(mat.mat_id),
                    name=mat.name)
        raise UpdateRefused(messages.UPDATE_REFUSED_LIBRARY_UNREADABLE)
    if model.content_changed_on_disk(mat.mat_id):    # content files are not merged like the index: the last write would overwrite
        debug.event("library", "content update refused - the files "
                    "changed since this session read them",
                    mat_id=str(mat.mat_id), name=mat.name)
        raise UpdateRefused(messages.UPDATE_REFUSED_CHANGED_ON_DISK)
    handler = nodes.NodeHandler(model.preferences)
    renderer = nodes.renderer_of(node)
    if not nodes.ocio_set():    # the two checks `save_node` makes, run before a version is kept
        raise UpdateRefused(messages.OCIO_NOT_SET)
    if not renderer:
        raise UpdateRefused(messages.UPDATE_REFUSED_NOT_A_BUILDER)

    keeps_versions = library_settings.allow_overwrite(model.preferences)  # Preferences > Versions
    if keeps_versions:
        kept = versions.keep_base(model.preferences, mat.mat_id)  # the material as it was, unless a version holds it
        model.versions_changed(mat.mat_id)
        if not kept:
            debug.event("versions", "overwrite refused - the material as it was "
                        "could not be kept as a version", mat_id=str(mat.mat_id), name=mat.name)
            if found_newer(model):
                return Saved()
            raise UpdateRefused(messages.UPDATE_REFUSED_NOT_KEPT)
    library_db.flush(model.preferences)    # a rename waiting to be saved moves the material's folder
    staged = handler.staging = []
    try:
        handler.save_node(node, mat.mat_id, True, mat.name)  # its two checks already ran above
        new = _saved_over(model, mat, node, handler)
    except BaseException as exc:
        asset_record.discard(staged)
        if isinstance(exc, OSError) and found_newer(model):
            return Saved()
        raise
    held, content = library_db.document(model.preferences, nodes.MATERIALS), library.as_stored(new.get_as_dict())
    done = usd_files.save_asset(
        model.preferences, nodes.MATERIALS, mat.mat_id, handler.no_usd,
        lambda change: asset_record.add_staged(change, held.guard, staged,
                                               library_db.record_sections(held, content)), content)
    if not done:
        asset_record.discard(staged)
        if found_newer(model):
            return Saved()
        raise UpdateRefused(library_db.why_not_saved(done, nodes.MATERIALS))
    mat.__dict__.update(new.__dict__)    # the record every view holds
    model.apply_refresh()    # and what another session changed, read by the save
    model.rebase_content(mat.mat_id)  # our own write is the new baseline for this id
    handler.committed()
    model.content_updated(model.find_asset_row_by_id(mat.mat_id))    # the save may have moved the row
    saved = _saved(renderer, mat.name, handler)
    if keeps_versions:    # after the row and its companion are settled: the version keeps both
        made = versions.create_version(model.preferences, mat.mat_id)  # the new state, active
        model.versions_changed(mat.mat_id)
        if not made and not found_newer(model):
            saved.no_version = messages.NEW_VERSION_NOT_WRITTEN % (mat.name, made.why)
    nodes.stamp_asset_id(node, mat.mat_id)
    return saved


def render_thumbnails(model, rows) -> str:
    """Re-render `rows`, each renderer's in ONE husk: the text to show, empty for none. ▸r/husk-startup"""
    from amaze.render import thumbs
    rows = [row for row in rows if 0 <= row < model.rowCount()]
    if not rows or not model.takes_edits():    # the write gate, before any import or husk
        return ""
    said = thumbs.ThumbNailRenderer.render_assets(
        model.preferences, [model.assets[row] for row in rows])
    for row in rows:
        model.repaint_tile(row)
    return said


def reference_file(preferences, mat, section=nodes.MATERIALS):
    """The USD file of an asset set to Reference: None for a copy, "" once told why it has none."""
    if mat.import_as != material.REFERENCE:
        return None
    why = usd_files.why_none(preferences, section, mat.mat_id)
    if why:
        debug.refuse(messages.REFERENCE_HAS_NO_USD % (mat.name, why))
        return ""
    return asset_usd.usd_path(preferences, mat.mat_id, section)


def reference_network(network=None):
    """`network`, by default the first shown, when its nodes are LOPs; else None."""
    shown = [network] if network is not None else nodes.NodeHandler.shown_networks()
    return next((network for network in shown if cop_nodes.context_of(network) == "Lop"), None)


def goes_in_as_reference(network, mat) -> bool:
    """Whether `mat` is brought into `network` as a Reference LOP: set to Reference, a LOP network."""
    return (mat is not None and network is not None and mat.import_as == material.REFERENCE
            and reference_network(network) is not None)


def file_lop(preferences, lopnet, asset, path: str, kind: str, wired: bool = True, above=None):
    """A `kind` LOP ("reference", "sublayer") on the USD file `path`, carrying `asset`'s id."""
    below = above is None and wired    # below the display node; `above`: wired in above that LOP
    node = nodes.make_node(lopnet, geo_library.USD_LAYERS[kind], nodes.usd_name(asset.name), below)
    if above is not None:
        helpers.wire_above(node, above)
    elif below:    # what is made after it takes the flag from it, so the viewport shows it
        node.setDisplayFlag(True)
    node.parm(geo_library.LAYER_PARM).set(
        helpers.houdini_path(path, getattr(preferences, "path_style", "home")))    # as Write Paths As says
    nodes.stamp_asset_id(node, asset.mat_id)
    helpers.auto_place(node)
    return node


def reference_into(preferences, lopnet, mat, path: str, wired: bool = True, above=None) -> tuple:
    """A Reference LOP to `mat`'s USD file `path`, its prim free on the stage it joins: (node, prim)."""
    joined = above if above is not None else (lopnet.displayNode() if wired else None)
    prim = lop_assign.free_prim_path(joined, "/materials/" + nodes.usd_name(mat.name))
    node = file_lop(preferences, lopnet, mat, path, "reference", wired, above)
    node.parm("primpath1").set(prim)
    return node, prim


def import_asset_to_scene(
    model,
    index: QtCore.QModelIndex,
    target: str = "auto",
    context_node=None,
):
    """Load `index` into the scene by `target`: (ok, reason, created). ▸p/material-import-entry"""
    mat = model.assets[index.row()]
    lopnet = reference_network(context_node) if target == "auto" else None
    path = reference_file(model.preferences, mat) if lopnet is not None else None
    if path is not None:    # set to Reference, into a LOP network: no nodes
        if not path:
            return False, "", []
        node, _prim = reference_into(model.preferences, lopnet, mat, path, wired=context_node is None)
        node.setCurrent(True, True)    # Import wires and shows it; a drop on the network's space moves no flag
        return True, "", [node]
    importer = nodes.NodeHandler(model.preferences)
    ok, reason, created = importer.import_asset_to_scene(
        mat, target, context_node=context_node
    )
    for node in created:
        node.setCurrent(True, True)    # current and selected, as a node from the Tab menu is
    return ok, reason, created


def replace_node(model, node) -> tuple:
    """The library material whose id `node` carries, built in its place: (the new node or None, why)."""
    row = model.find_asset_row_by_id(node.userData("assetlib_id") or "") if model else -1
    if row < 0:    # no library open, or another one than the node came from
        return None, messages.NOT_IN_OPEN_LIBRARY % node.name()
    ok, reason, created = nodes.NodeHandler(model.preferences).import_asset_to_scene(
        model.assets[row], context_node=node.parent(), verify=False, replacing=node)
    return (created[0] if ok and created else None), reason


@contextlib.contextmanager
def rebuilt(preferences, mat):
    """`mat` rebuilt from its files: (its node, the network it is in), both removed afterwards."""
    with hou.undos.disabler(), nodes.scratch_network("subnet") as holder:    # the WHOLE block ▸r/undo-groups
        scratch = holder.createNode("matnet")    # its COP network goes beside it in `holder`, away from the scene's
        with nodes.NodeHandler(preferences).rebuild_saved(mat, scratch) as source:
            yield source, scratch


def convert(model, mats, target: str) -> list:
    """Each of `mats` saved again as a new `target` row, same name: (its item, its outcome) pairs."""
    @contextlib.contextmanager
    def opened(item):
        with debug.held_refusals() as refused:    # a save the database refused says why: its line
            with rebuilt(model.preferences, item.source) as (source, scratch):
                yield source, scratch, item.name
            item.notes.refused += [str(reason) for reason, _data in refused]

    def keep(item, made):
        mat = item.source
        try:
            return add_asset(
                model, made.builder, ",".join(mat.categories), ",".join(mat.tags),
                name=mat.name, render=False, about=mat.about, license=mat.license) or None
        except nodes.SaveRefused as refusal:    # nothing was saved: its reason is its line
            item.notes.refused.append(messages.MATERIAL_NOT_UPDATED_LINE % (mat.name, refusal))
            return None

    items = [conversion.Item(mat, mat.renderer, mat.name,
                             ConversionReport(mat.name)) for mat in mats]
    return list(zip(items, conversion.convert(conversion.Request(
        conversion.MATERIAL, items, target, {"opened": opened, "keep": keep})).outcomes))


def convert_rows(model, ids, target: str):
    """Convert to for the rows `ids` with a route: (message, details, all whole), or None."""
    rows = [row for row in map(model.find_asset_row_by_id, ids) if row >= 0]
    mats = [mat for mat in (model.assets[row] for row in rows) if conversion.has_route(
        conversion.MATERIAL, mat.renderer, target)]
    if not mats:
        return None
    lines, converted, clean, told = [], 0, True, []
    for item, outcome in convert(model, mats, target):
        report = item.notes
        if outcome.unfinished:
            lines.append(messages.CONVERSION_CRASHED_LINE % (item.name, outcome.why))
            continue
        if outcome.why:
            report.skip(outcome.why)
        if outcome.made is not None:
            converted += 1
            told += [outcome.made.told] if outcome.made.told else []
        clean = clean and report.is_clean() and not report.refused    # as the node menu does
        lines += report.refused
        if outcome.made is not None or not report.refused:    # a refused copy has no conversion to report
            lines += report.summary_lines()
    message = summary(
        converted, len(mats), {mat.renderer for mat in mats}, renderers.label(target))
    return message, "\n".join(lines + told), converted == len(mats) and clean and not told
