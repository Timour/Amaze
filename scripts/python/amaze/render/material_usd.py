"""A material's `<id>.usd`: written from its nodes, staged with the save that changes its `.mat`."""

import copy
import functools
import os
import shutil
import tempfile

import hou

from amaze import preview
from amaze.core import asset_record, debug, library_files, material, versions
from amaze.helpers import helpers
from amaze.render import nodes, thumbs

MATERIALS = library_files.MATERIALS


def usd_path(preferences, mat_id) -> str:
    """The material's `<id>.usd` in its own folder; PathOutsideBase for an unsafe id."""
    return material.payload_path(preferences, mat_id, library_files.USD_SUFFIX, MATERIALS)


def _files_under(folder: str, usd_name: str) -> list:
    """The files of `<id>.usd` in `folder`, relative with `/`: the file and the pictures it bakes."""
    found = [usd_name] if os.path.isfile(os.path.join(folder, usd_name)) else []
    baked = os.path.join(folder, usd_name + library_files.BAKED_TAIL)
    for here, _folders, names in os.walk(baked):
        found += [os.path.relpath(os.path.join(here, name), folder).replace(os.sep, "/")
                  for name in names]
    return found


def staged(preferences, mat_id, name: str, source_of) -> list:
    """`<id>.usd` written from `source_of(folder)` and staged; an older write's files staged to go."""
    target = usd_path(preferences, mat_id)
    own, usd_name = os.path.split(target)
    older = _files_under(own, usd_name)    # before any scratch file is put beside them
    scratch = tempfile.mkdtemp(prefix=library_files.SCRATCH_PREFIX, dir=preferences.dir)
    entries = []
    try:
        out = os.path.join(scratch, os.path.basename(own))    # the asset folder's depth: paths out agree
        os.mkdir(out)
        try:
            preview.write_material(source_of(out), os.path.join(out, usd_name),
                                   nodes.usd_name(name), mat_id, preferences)
        except hou.OperationFailed as exc:    # the material is saved without the file
            debug.event("save", "material usd not written", mat_id=str(mat_id), error=str(exc))
        written = _files_under(out, usd_name)
        for relative in written:
            entries.append(asset_record.staged_write(os.path.join(own, *relative.split("/")),
                                                     functools.partial(os.replace, os.path.join(
                                                         out, *relative.split("/")))))
    except BaseException:
        asset_record.discard(entries)
        raise
    finally:
        shutil.rmtree(scratch, ignore_errors=True)
    return entries + [(asset_record.TRASH, os.path.join(own, *relative.split("/")), None)
                      for relative in older if relative not in written]


def staged_from_saved(preferences, mat, files=None) -> list:
    """`staged` for `mat` loaded from its saved files, or from `files` such as a version's."""
    handler, refused, handlers = nodes.NodeHandler(preferences), [], []
    handler.files = dict(files or {})

    def source_of(folder):
        handler.own_dir = folder
        source = thumbs.stage_source(handler, mat, refused, handlers)
        if source is None:
            raise hou.OperationFailed("; ".join(refused) or "it could not be loaded")
        return source
    with helpers.preserving_selection_and_current(), hou.undos.disabler():    # ▸r/undo-groups
        try:
            return staged(preferences, mat.mat_id, mat.name, source_of)
        finally:
            for each in handlers:
                each.cleanup()


def staged_for_version(preferences, mat, number: int) -> list:
    """`staged` for version `number` of `mat`: its network, builder and COP companion."""
    files, fields = versions.archived(preferences, mat.mat_id, number)
    version = copy.copy(mat)
    for field, value in fields.items():
        setattr(version, field, value)
    return staged_from_saved(preferences, version, files)


def ensure(preferences, mat) -> bool:
    """Write `mat`'s `<id>.usd` from its saved files when it has none; True when it is there."""
    if os.path.isfile(usd_path(preferences, mat.mat_id)):
        return True
    try:
        asset_record.commit_staged_files(preferences, staged_from_saved(preferences, mat))
    except OSError as exc:
        debug.event("save", "material usd not committed", mat_id=str(mat.mat_id), error=str(exc))
        return False
    return os.path.isfile(usd_path(preferences, mat.mat_id))
