"""A material's `<id>.usd`: written from its nodes, staged with the save that changes its `.mat`."""

import copy

import hou

from amaze import messages, preview
from amaze.core import library_files, usd_files, versions
from amaze.helpers import helpers
from amaze.render import asset_usd, nodes, thumbs

MATERIALS = library_files.MATERIALS


def usd_path(preferences, mat_id) -> str:
    """The material's `<id>.usd` in its own folder; PathOutsideBase for an unsafe id."""
    return asset_usd.usd_path(preferences, mat_id, MATERIALS)


def staged(preferences, mat_id, name: str, source_of) -> tuple:
    """`asset_usd.staged` for a material: written from `source_of(folder)`."""
    return asset_usd.staged(preferences, mat_id, MATERIALS, lambda folder, path: preview.write_material(
        source_of(folder), path, nodes.usd_name(name), mat_id, preferences))


def staged_from_saved(preferences, mat, files=None) -> tuple:
    """`staged` for `mat` loaded from its saved files, or from `files` such as a version's."""
    handler, refused, handlers = nodes.NodeHandler(preferences), [], []
    handler.files = dict(files or {})

    def loaded(made):
        """What the load made; NotWritten when it was refused, the import's own sentence for the log."""
        if refused or made is None:
            told = "; ".join(refused)
            if handler.lacks or nodes.missing_node_type(told):
                raise asset_usd.lacks_type(told, handler.lacks)
            raise usd_files.NotWritten(
                messages.USD_MAT_DAMAGED if handler.damaged else messages.USD_NO_FILE_MADE, error=told)
        return made

    def source_of(folder):
        handler.own_dir = folder
        source = loaded(thumbs.stage_source(handler, mat, refused, handlers))
        return (lambda library: loaded(source(library))) if callable(source) else source
    with helpers.preserving_selection_and_current(), hou.undos.disabler():    # ▸r/undo-groups
        try:
            return staged(preferences, mat.mat_id, mat.name, source_of)
        finally:
            for each in handlers:
                each.cleanup()


def staged_for_version(preferences, mat, number: int) -> tuple:
    """`staged` for version `number` of `mat`: its network, builder and COP companion."""
    files, fields = versions.archived(preferences, mat.mat_id, number)
    version = copy.copy(mat)
    for field, value in fields.items():
        setattr(version, field, value)
    return staged_from_saved(preferences, version, files)
