"""An asset's `<id>.usd` in its own folder: written into a scratch folder, staged with a save."""

import functools
import os
import shutil
import tempfile

import hou

from amaze.core import asset_record, debug, library_files, material


def usd_path(preferences, asset_id, section: str) -> str:
    """The asset's `<id>.usd` in its own folder; PathOutsideBase for an unsafe id."""
    return material.payload_path(preferences, asset_id, library_files.USD_SUFFIX, section)


def files_under(folder: str, usd_name: str) -> list:
    """The files of `<id>.usd` in `folder`, relative with `/`: the file and the pictures it bakes."""
    found = [usd_name] if os.path.isfile(os.path.join(folder, usd_name)) else []
    baked = os.path.join(folder, usd_name + library_files.BAKED_TAIL)
    for here, _folders, names in os.walk(baked):
        found += [os.path.relpath(os.path.join(here, name), folder).replace(os.sep, "/")
                  for name in names]
    return found


def staged(preferences, asset_id, section: str, write) -> list:
    """`<id>.usd` written by `write(folder, path)` and staged; an older write's files staged to go."""
    target = usd_path(preferences, asset_id, section)
    own, usd_name = os.path.split(target)
    older = files_under(own, usd_name)    # before any scratch file is put beside them
    scratch = tempfile.mkdtemp(prefix=library_files.SCRATCH_PREFIX, dir=preferences.dir)
    entries = []
    try:
        out = os.path.join(scratch, os.path.basename(own))    # the asset folder's depth: paths out agree
        os.mkdir(out)
        try:
            write(out, os.path.join(out, usd_name))
        except hou.OperationFailed as exc:    # the asset is saved without the file
            debug.event("save", "usd not written", asset_id=str(asset_id), error=str(exc))
        written = files_under(out, usd_name)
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


def ensure(preferences, asset_id, section: str, staged_from_saved) -> bool:
    """Commit `staged_from_saved()` when the asset has no `<id>.usd`; True when it is there."""
    path = usd_path(preferences, asset_id, section)
    if os.path.isfile(path):
        return True
    try:
        asset_record.commit_staged_files(preferences, staged_from_saved())
    except OSError as exc:
        debug.event("save", "usd not committed", asset_id=str(asset_id), error=str(exc))
        return False
    return os.path.isfile(path)
