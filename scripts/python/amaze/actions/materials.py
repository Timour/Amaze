"""Saving, loading, converting and rendering a Material in Houdini. ▸archive/actions/materials.py"""

import contextlib
import os

import hou
from PySide6 import QtCore

from amaze import messages
from amaze.core import debug, geo_library, guard, library_db, lop_assign, material, renderers, texstore
from amaze.core import versions
from amaze.helpers import helpers
from amaze.render import husk_job, material_usd, nodes
from amaze.render.material_conversion import engine as conversion_engine
from amaze.render.material_conversion import report as conversion_report


def connect(model) -> None:
    """`model`'s tile repainted at a render's end; a switch or a capture told to the queue: once."""
    if not model.renders_connected:
        husk_job.jobs.thumbnailWritten.connect(model.thumbnail_written)    # a bound method
        model.pictureReplaced.connect(husk_job.jobs.forget)    # they are older than its picture
        model.versionReplaced.connect(husk_job.jobs.keep_for)    # they are of the version before
        model.renders_connected = True


class Saved(str):
    """A save's renderer, "" when nothing was saved; `sequence`: its sentence on an image sequence."""

    sequence = ""    # told by whoever started the save, once for one save or a batch of them
    no_version = ""    # a save-over's sentence when its new version was not written, told the same way


def _saved(renderer: str, name: str, paths) -> Saved:
    """A save's answer: its renderer, and the sentence naming the image sequences in `paths`."""
    saved = Saved(renderer)
    if paths:
        saved.sequence = messages.MATERIAL_USES_IMAGE_SEQUENCE % (name, "\n".join(dict.fromkeys(paths)))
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
        return True
    saved = model.save_new(new_mat, save)    # per row, so each tile appears as soon as it is saved
    debug.event("save", "save_node result", ok=saved, name=new_mat.name, renderer=renderer,
                node=node.path(), node_type=node.type().name(), mat_id=new_mat.mat_id)
    if not saved:
        return Saved()
    nodes.stamp_asset_id(node, new_mat.mat_id)    # a later save can offer Update Existing
    return _saved(renderer, new_mat.name, handler.sequence_paths)


def keep_textures(mat, inventory) -> None:
    """The textures a save copied in, on the row in `_extra`, which old builds ignore."""
    mat._extra.pop("textures", None)
    if isinstance(inventory, (list, tuple)) and inventory:
        mat._extra["textures"] = list(inventory)


class UpdateRefused(Exception):
    """Raised when an update wrote nothing; its text goes in the one message after the save."""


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
            raise UpdateRefused(messages.UPDATE_REFUSED_NOT_KEPT)
    handler.save_node(node, mat.mat_id, True, mat.name)  # its two checks already ran above
    model.rebase_content(mat.mat_id)  # our own write is the new baseline for this id
    mat.cop_net = handler.cop_info
    keep_textures(mat, handler.texture_inventory)    # the new content's references replace the old
    if renderer:
        mat.renderer = renderer
    mat.node_color = nodes.custom_node_color(node)
    mat.set_current_date()
    if not mat.cop_net:  # the updated network no longer references a COP net, so the old <id>_cop.mat is stale
        cop_path = model.asset_files(mat.mat_id).get("cop", "")
        if cop_path and os.path.exists(cop_path):
            try:
                held = library_db.guard_of(model.preferences)
                change = held.change(library_db.user(model.preferences))
                change.trash(held.inside(cop_path))
                change.commit()
            except (OSError, guard.Refused) as exc:
                debug.event(
                    "library",
                    "stale cop file remove skipped",
                    file=cop_path,
                    error=str(exc),
                )
    model.content_updated(row)  # its labels are read again, the repaint fetches the new PNG
    model.save()    # the gate passed above: the row's change waits for the timer with the rest
    saved = _saved(renderer, mat.name, handler.sequence_paths)
    if keeps_versions:    # after the row and its companion are settled: the version keeps both
        made = versions.create_version(model.preferences, mat.mat_id)  # the new state, active
        model.versions_changed(mat.mat_id)
        if not made:
            saved.no_version = messages.NEW_VERSION_NOT_WRITTEN % (mat.name, made.why.rstrip("."))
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


def reference_file(preferences, mat, writer=material_usd):
    """The USD file of an asset set to Reference: None for a copy, "" once told it is not there."""
    if mat.import_as != material.REFERENCE:
        return None
    if not writer.ensure(preferences, mat):    # `material_usd`, or `setup_usd` for a LOP setup
        debug.refuse(messages.MATERIAL_USD_NOT_WRITTEN % mat.name)
        return ""
    return writer.usd_path(preferences, mat.mat_id)


def reference_network(network=None):
    """`network`, by default the one the editor shows, when its nodes are LOPs; else None."""
    if network is None:
        editors = nodes.NodeHandler.network_editors()
        network = editors[0].pwd() if editors else None
    try:
        return network if network.childTypeCategory() == hou.lopNodeTypeCategory() else None
    except (AttributeError, hou.Error):
        return None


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
def rebuilt_as(preferences, mat, target: str, report):
    """`mat` rebuilt from its files and converted to `target`; all of it is removed afterwards."""
    with hou.undos.disabler(), nodes.scratch_network("subnet") as holder:    # the WHOLE block ▸r/undo-groups
        scratch = holder.createNode("matnet")    # its COP network goes beside it in `holder`, away from the scene's
        with nodes.NodeHandler(preferences).rebuild_saved(mat, scratch) as source:
            yield conversion_engine.convert(source, mat.renderer, target, scratch, mat.name, report)


def convert(model, index: QtCore.QModelIndex, target: str, render: bool = True, report=None):
    """Convert this row to a `target` material, saved as a new row, same name: (ok, report)."""
    mat = model.assets[index.row()]
    report = report if report is not None else conversion_report.ConversionReport(mat.name)
    reason = conversion_engine.why_not(mat.renderer, target)
    if reason:    # before the rebuild: a missing plugin makes it raise
        report.skip(reason)
        return False, report
    with rebuilt_as(model.preferences, mat, target, report) as made:
        if made.shader is None:
            return False, report
        saved = add_asset(
            model, made.builder, ",".join(mat.categories), ",".join(mat.tags),
            name=mat.name, render=render, about=mat.about, license=mat.license)
        report.sequence = saved.sequence
        return bool(saved), report    # a refused save leaves nothing


def convert_rows(model, ids, target: str):
    """Convert to for the rows `ids` with a route: (message, details, all whole), or None."""
    lines, converted, eligible, sources, clean, told = [], 0, 0, set(), True, []
    for row in (model.find_asset_row_by_id(mat_id) for mat_id in ids):
        if row < 0:
            continue
        mat = model.assets[row]
        if not conversion_engine.has_route(mat.renderer, target):
            continue
        eligible += 1
        sources.add(renderers.normalized(mat.renderer))
        report = conversion_report.ConversionReport(mat.name)
        with debug.held_refusals() as refused:    # a save the database refused says why: its line
            try:
                ok, report = convert(model, model.index(row, 0), target, render=False, report=report)
                told += [report.sequence] if report.sequence else []
            except nodes.SaveRefused as refusal:    # nothing was saved: its reason is its line
                lines.append(messages.MATERIAL_NOT_UPDATED_LINE % (mat.name, refusal))
                continue
            except Exception as exc:                              # noqa: BLE001 - one crash costs its row
                lines.append(messages.CONVERSION_CRASHED_LINE % (mat.name, exc))
                continue
        converted += 1 if ok else 0
        clean = clean and report.is_clean() and not refused    # each is reported, as the node menu does
        lines.extend(str(reason) for reason, _data in refused)
        if ok or not refused:    # a copy the database refused has no conversion to report
            lines.extend(report.summary_lines())
    if not eligible:
        return None
    message = conversion_report.summary(converted, eligible, sources, renderers.label(target))
    return message, "\n".join(lines + told), converted == eligible and clean and not told
