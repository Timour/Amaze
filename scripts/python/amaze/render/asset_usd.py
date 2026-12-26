"""An asset's `<id>.usd` in its own folder: written into a scratch folder, staged with a save."""

import functools
import os
import shutil
import tempfile

import hou

from amaze import messages
from amaze.core import asset_record, debug, library_files, material, usd_files
from amaze.render import nodes


class NotWritten(Exception):
    """Why an asset gets no `<id>.usd`; `needs`: the node type this session lacks, when that is why."""

    def __init__(self, why: str, needs: str = "") -> None:
        super().__init__(why)
        self.needs = needs or nodes.lacked_type(why)
        self.again = not self.needs and bool(nodes.missing_node_type(why))    # a type is lacking, its name unread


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


def staged(preferences, asset_id, section: str, write) -> tuple:
    """(`<id>.usd` by `write(folder, path)` staged, an older one's files to go; its entry or None)."""
    target = usd_path(preferences, asset_id, section)
    own, usd_name = os.path.split(target)
    older = files_under(own, usd_name)    # before any scratch file is put beside them
    scratch = tempfile.mkdtemp(prefix=library_files.SCRATCH_PREFIX, dir=preferences.dir)
    entries = []
    try:
        out = os.path.join(scratch, os.path.basename(own))    # the asset folder's depth: paths out agree
        os.mkdir(out)
        lacks = _written(write, out, os.path.join(out, usd_name))
        if lacks is not None:    # the asset is saved without the file
            debug.event("save", "usd not written", asset_id=str(asset_id), **lacks)
        written = files_under(out, usd_name) if lacks is None else []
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
                      for relative in older if relative not in written], lacks


def _written(write, folder: str, path: str):
    """None once `write(folder, path)` made the file, else the asset's `usd_files` entry."""
    try:
        write(folder, path)
    except hou.OperationInterrupted:    # an Esc is no verdict
        raise
    except NotWritten as exc:
        return usd_files.entry(str(exc), exc.needs, exc.again)
    except hou.Error as exc:    # its nodes give none
        return usd_files.entry(exc.instanceMessage().strip() or str(exc).strip())
    except OSError as exc:    # a full disk, or a file still being synced: another time it may go
        return usd_files.stopped_by(exc)
    return None if os.path.isfile(path) else usd_files.entry(messages.USD_NO_FILE_MADE)
