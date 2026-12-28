"""Houdini calls the File models use, and their geometry render. ▸archive/actions/files.py"""

import functools
import os

import hou
from PySide6 import QtCore, QtGui

from amaze import messages, preview
from amaze.core import debug, file_library, geo_library, renders, scene_captures, scene_files, thumbnails
from amaze.helpers import helpers, hostos
from amaze.render import thumbs

GEO_PASS_LOG = "geo thumbnails"  # per-item records one pass may write; the budget is per pass
GEO_PASS_FAIL_LOG = "geo thumbnails failed"
GEO_PASS_LOG_BUDGET = 20


def connect(files_model, os_icon=None) -> None:
    """Give a pane's File list $HFS, the open scene, the geometry render and its system icons."""
    files_model.hfs = hou.text.expandString("$HFS")
    files_model.open_scene = lambda: scene_captures.current_scene_path()
    files_model.render_geo = lambda misses: render_geo_misses(files_model, misses)
    files_model.render_usd = lambda paths: render_usd_files(files_model, paths)
    files_model.os_icon = os_icon


def save_scene_as(folder: str, name: str) -> str:
    """The open scene saved as `name` in `folder`, which becomes the open scene: "", or why not."""
    refusal = file_library.new_name_refusal(name)
    if refusal:
        return refusal
    typed = scene_files.matched_extension(name)    # `shot.hip` names the scene `shot`
    path = os.path.join(folder, name[:len(name) - len(typed)] + scene_captures.scene_extension())
    try:
        open(path, "x").close()    # the name taken first, so the save never goes over a file
    except FileExistsError:
        return messages.SAVE_SCENE_TAKEN % (os.path.basename(path), folder)
    except OSError as exc:
        return messages.SAVE_SCENE_FAILED % (path, exc)
    try:
        hou.hipFile.save(path)
    except hou.Error as exc:    # OperationFailed: the file cannot be written
        os.remove(path)
        return messages.SAVE_SCENE_FAILED % (path, exc)
    debug.event("hip", "scene saved as new", file=path)
    return ""


def scene_folder() -> str:
    """`$HIP` with a trailing slash, Houdini's own for an unsaved scene too. ▸r/hip-and-scene-events"""
    hip = hou.getenv("HIP") or ""
    if not hip:
        return ""
    hip = hostos.canonical_path_key(hip)
    return hip if hip.endswith("/") else hip + "/"


def watch_scene(folders_model, changed):
    """On Save, Open and New: the sidebar's scene row, then `changed()`; returns the callback."""
    folders_model.set_scene_folder(scene_folder())
    moves = (hou.hipFileEventType.AfterSave, hou.hipFileEventType.AfterLoad,
             hou.hipFileEventType.AfterClear)    # the three events that change $HIP ▸r/hip-and-scene-events

    @debug.guarded("files.watch_scene")
    def on_scene_event(event_type, **_kwargs):
        if event_type in moves:
            folders_model.set_scene_folder(scene_folder())
            changed()
    hou.hipFile.addEventCallback(on_scene_event)
    return on_scene_event


def unwatch_scene(callback, *_destroyed) -> None:
    """Remove a `watch_scene` callback; one already removed is no error."""
    try:
        hou.hipFile.removeEventCallback(callback)
    except hou.OperationFailed:    # the manual: raised for a callback that is not registered
        pass


def _pictured(model, cache, full: str, seen, tmp_path: str, ok: bool, failed: list) -> bool:
    """The picture at `tmp_path` put in `cache` for the file `seen` was, and shown; whether it was."""
    pictured, png = False, ""
    try:
        if ok and not QtGui.QImage(tmp_path).isNull():    # a PNG Qt cannot read gets the failed face
            png = cache.png_path(full)
            hostos.replace_with_scratch(tmp_path, png)
            pictured = cache.record_png(full, png, seen)
    except (OSError, hostos.WriteOutsideSandbox) as exc:    # the cache folder cannot take it
        failed.append(full)
        debug.event("file", "geo thumbnail not written", file=full, error=str(exc))
    finally:  # deleted before the next item, so no later render reads it
        hostos.discard_scratch(tmp_path)
    if pictured:
        thumbnails.engine.discard(("geo", full, cache.cache_dir))    # over an older one: views load it again
        model.picture_made(("geo", full, cache.cache_dir), png)    # its rows read the PNG alone
        thumbnails.engine.picture_made(("geo", full, cache.cache_dir))
    return pictured


def render_usd_files(model, paths: list) -> str:
    """Render Image on USD files, each by Karma in a background husk: the text to show, or none."""
    if not preview.ocio_from_viewer():    # as a material's render: its colours come from a viewer
        return messages.NO_SCENE_VIEWER_FOR_THUMBNAIL
    cache = model.geo_cache()
    cache.ensure_dir()

    def put(full, seen, _target, write) -> bool:    # husk's picture in: over the one the cache holds
        tmp_path = hostos.render_scratch(os.path.join(cache.cache_dir, "geo_render.png"))
        ok = write(tmp_path) is not False
        pictured = _pictured(model, cache, full, seen, tmp_path, ok, [])
        cache.save()
        return pictured
    for full in paths:    # one that shows nothing starts no husk and keeps its picture
        thumbs.ThumbNailRenderer.render_usd_file(
            model.preferences, full, full, cache.png_path(full),
            functools.partial(put, full, cache.seen(full)))
    return ""


def render_geo_misses(model, misses: list) -> None:
    """Render `model`'s missing geometry thumbnails: blocking, Esc stops it, each shown at once."""
    waiting = [full for _row, full in misses  # a CACHE file gets no thumbnail unless requested
               if not geo_library.is_cache(full)]
    if model.geo_waiting is not None:    # asked for from inside its running pass, which goes on with this list
        model.geo_waiting = waiting
        return
    if not waiting:
        return
    cache = model.geo_cache()
    size = model.preferences.rendersize
    thumber = thumbs.ThumbNailRenderer(model.preferences)
    cache.ensure_dir()
    scratch_seed = os.path.join(cache.cache_dir, "geo_render.png")  # one unique scratch per item
    total = len(waiting)
    done = 0
    failed = []
    debug.begin_pass(GEO_PASS_LOG)  # reset the limit on per-item records for this pass
    debug.begin_pass(GEO_PASS_FAIL_LOG)
    model.progress_changed.emit(0, total)
    tmp_path = ""    # bound before the try: an interrupt on the first tick reaches the finally
    model.geo_waiting = waiting    # the pass runs from here to the finally
    renders.tiles.tell(renders.IN_HOUDINI, waiting)
    try:
        with helpers.batch_operation("Rendering geometry thumbnails") as step:
            while model.geo_waiting:
                full = model.geo_waiting.pop(0)
                total = done + 1 + len(model.geo_waiting)    # a listing during the pass replaced the list
                step(done, total, os.path.basename(full))
                if debug.pass_budget(GEO_PASS_LOG, GEO_PASS_LOG_BUDGET):
                    debug.event("file", "geo thumbnail",
                                i=done + 1, total=total, file=full)
                ok = False
                seen = cache.seen(full)    # before the render reads the file
                tmp_path = hostos.render_scratch(scratch_seed)
                try:
                    ok = thumber.create_thumb_geo_file(
                        full, tmp_path, size)
                except hou.OperationInterrupted:
                    raise
                except Exception as exc:             # noqa: BLE001
                    failed.append(full)
                    if debug.pass_budget(GEO_PASS_FAIL_LOG,
                                         GEO_PASS_LOG_BUDGET):
                        debug.event("file", "geo thumbnail failed",
                                    file=full, error=str(exc))
                if not _pictured(model, cache, full, seen, tmp_path, ok, failed):
                    step(done, total, os.path.basename(full))    # a render stopped by Esc has no image either; this raises
                    if cache.remember_failure(full, seen):    # a file that has a picture keeps it
                        model.mark_missing(("geo", full, cache.cache_dir), full)
                done += 1
                model.progress_changed.emit(done, total)
                renders.tiles.tell(renders.IN_HOUDINI, model.geo_waiting)
                QtCore.QCoreApplication.processEvents(  # repaint only: user input is skipped, so the panel is not re-entered
                    QtCore.QEventLoop.ProcessEventsFlag
                    .ExcludeUserInputEvents
                )
    except hou.OperationInterrupted:
        debug.event("file", "geo pass interrupted",
                    done=done, total=total)
    finally:
        model.geo_waiting = None
        renders.tiles.tell(renders.IN_HOUDINI, ())
        debug.event("file", "geo pass done", done=done, total=total,  # one record per pass, always
                    failed=len(failed), files=failed)
        if not model.converting():
            model.progress_changed.emit(0, 0)
        cache.save()
        try:
            if os.path.exists(tmp_path):
                os.remove(tmp_path)
        except OSError:
            pass
