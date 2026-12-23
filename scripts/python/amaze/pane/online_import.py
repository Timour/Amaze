"""The online import: catalogue records into the library or the scene, for one pane."""

import contextlib
import functools

import hou

from amaze import messages
from amaze.core import debug, downloads, matx_sources, renderers
from amaze.helpers import wording
from amaze.utils import rc_calls


class _Lookups:
    """A batch's records, each looked up once in order, the files of the next ones fetched ahead."""

    def __init__(self, command, records, on_disk=None) -> None:
        self.command, self.records = command, records
        self.on_disk = on_disk    # on_disk(record, resolution): a download the import will reuse
        self.found = {}    # by record number: `source_for`'s answer, or the exception it raised

    def turn(self, i, on_progress):
        """(source, resolution, error) of record `i`, its files and those of the next records queued."""
        connections, beyond = self.command.pane.prefs.matx_parallel_downloads, 0
        for number in range(i, len(self.records)):
            if beyond >= connections:    # enough to keep each connection busy while `i` is built
                break
            if number not in self.found:
                if number > i:
                    on_progress(0.0)    # Esc is read before each lookup
                self.found[number] = self._look_up(self.records[number])
            files = self._files(number)
            if files is None:    # it failed or lists none: the records past it wait for their turn
                break
            downloads.ahead(url for url, _path in files)
            beyond += len(files) if number > i else 0
        if isinstance(self.found[i], Exception):
            raise self.found[i]
        return self.found[i]

    def _look_up(self, record):
        try:
            return self.command.source_for(record)
        except hou.OperationInterrupted:
            raise
        except Exception as exc:                  # noqa: BLE001 - raised again at the record's own turn
            return exc

    def _files(self, number):
        """What to fetch ahead for a record: [] when it is on disk, None when nothing is known."""
        found, record = self.found[number], self.records[number]
        if isinstance(found, Exception) or found[2]:
            return None
        source, resolution, _error = found
        try:
            files = source.files(record, resolution)
        except Exception as exc:                  # noqa: BLE001 - its own fetch raises and reports it
            debug.event("online", "files not listed ahead", title=record.title, error=str(exc))
            return None
        if files and self.on_disk is not None and self.on_disk(record, resolution):
            return []
        return files or None


class OnlineImport:
    """One pane's online import commands; the pane holds it as `online_import`."""

    def __init__(self, pane) -> None:
        self.pane = pane
        self.downloading = False    # a download import uses the bar: a late preview signal must not repaint it

    @contextlib.contextmanager
    def download_operation(self, records):
        """The interruptable operation of an import; yields progress_for(i, name), which reads Esc."""
        total = max(len(records), 1)
        self.downloading = True
        try:
            with hou.InterruptableOperation(    # type: ignore
                messages.IMPORTING_ONLINE_MATERIALS, open_interrupt_dialog=True
            ) as op:
                def progress_for(i, name=""):
                    def on_progress(frac):
                        frac = 0.0 if frac < 0.0 else (1.0 if frac > 1.0 else frac)
                        op.updateLongProgress((i + frac) / total,
                                              "%d/%d  %s" % (i + 1, total, name))
                    on_progress(0.0)    # the record is named and Esc read before its lookup
                    return on_progress
                with downloads.pool(self.pane.prefs.matx_parallel_downloads):
                    yield progress_for
        finally:
            self.downloading = False

    def import_records(self, records, renderer=renderers.INTERMEDIATE.key) -> None:
        """Import online records into the LIBRARY, built as `renderer` through the conversion engine."""
        if not len(records):
            return
        total = len(records)
        failures, sequences = [], []
        before = {str(mat.mat_id) for mat in getattr(self.pane.material_model, "assets", ())}
        lookups = _Lookups(self, records)
        with self.download_operation(records) as progress_for:
            for i, rec in enumerate(records):
                try:    # one bad record must not abandon the batch
                    on_progress = progress_for(i, rec.title)
                    ok, reason = self.import_material(
                        rec, on_progress=on_progress, renderer=renderer, render=False,
                        look_up=functools.partial(lookups.turn, i, on_progress))
                except hou.OperationInterrupted:
                    debug.status(messages.ONLINE_IMPORT_STOPPED % (i, total))
                    break
                except Exception as exc:                  # noqa: BLE001
                    debug.exception("online import", exc, record=rec.title)
                    ok, reason = False, str(exc)
                if not ok:
                    failures.append("%s: %s" % (rec.title, reason))
                elif reason:
                    sequences.append(reason)
        if self.pane.material_model is not None:
            self.pane.assets.render_new_thumbnails(before)
        self.pane.saving.tell_batch(    # ONE dialog for the batch, never one per record
            messages.AMAZE_COULD_NOT % (len(failures), total) if failures else "",
            wording.first_lines(failures), sequences)

    def import_material(self, record, on_progress=None,
                        renderer=renderers.INTERMEDIATE.key, render=True, look_up=None):
        """Download and save one online material as `renderer`: (ok, why not, or the save's note)."""
        from amaze.core import matx_import
        if record is None or not self.pane.material_model:
            return (False, messages.NO_LIBRARY_TO_IMPORT_INTO)
        source, resolution, error = look_up() if look_up else self.source_for(record)    # a batch's own
        if error:
            return (False, error)
        if source is None:
            return (False, messages.ONLINE_SOURCE_UNKNOWN)
        if getattr(record, "kind", "") == "amazepkg":
            return self.pane.package_import.import_record(
                record, source, restore=False, on_progress=on_progress)
        with self.pane.saving.importing() as save:
            ok, reason = matx_import.import_record(    # NO layout pair: it ends in add_asset, an insert
                record, source, resolution, self.pane.material_model, self.pane.prefs,
                progress=on_progress, renderer=renderer, save=save,
                render=render,    # False: the caller renders its batch once
            )
        if not ok:
            return (False, reason or messages.ONLINE_IMPORT_FAILED)
        return (True, reason)

    def source_for(self, record):
        """The record's source and the resolution to fetch it at: (source, resolution, error)."""
        source = self.pane.matx_online_model.source_for(record)
        if source is None:
            return (None, None, messages.ONLINE_SOURCE_UNKNOWN_NAMED % record.source)
        if not source.needs_download(record):    # ask the source; sources override it
            return (source, None, "")     # nothing to download
        if not source.picks_resolution(record):
            return (source, None, "")     # downloads, but picks no resolution
        wanted = self.pane.prefs.matx_resolution
        available = source.resolutions(record)
        if not available:
            return (None, None,
                    messages.NO_DOWNLOADABLE_PACKAGE % record.title)
        resolution = matx_sources.pick_resolution(available, wanted)
        if resolution is None:
            refused = (messages.MATX_NO_RESOLUTION_OFFERED % record.title
                       if matx_sources.names_a_resolution(wanted)
                       else messages.MATX_RESOLUTION_SETTING_UNREADABLE % (wanted, record.title))
            debug.status(refused)
            return (None, None, refused)
        if not matx_sources.is_resolution(resolution, wanted):
            debug.status(messages.MATX_RESOLUTION_SUBSTITUTED % (wanted, record.title, resolution))
        return (source, resolution, "")

    def import_records_to_scene(self, records,
                                renderer=renderers.INTERMEDIATE.key) -> None:
        """Build online records into the scene, not the library; store tiles go to the library."""
        from amaze.core import matx_import
        packages_only = [r for r in records
                         if getattr(r, "kind", "") == "amazepkg"]
        if packages_only:
            self.import_records(packages_only)
            records = [r for r in records
                       if getattr(r, "kind", "") != "amazepkg"]
        total = len(records)
        if not total:
            return
        built, failures, last, stopped_after = [], [], None, None
        with self.download_operation(records) as progress_for:
            with hou.undos.group("Amaze Import to Scene"):    # one undo step, the destination included
                destination = self.pane.loading.scene_material_network()
                if destination is None:
                    return
                lookups = _Lookups(self, records, lambda record, resolution: matx_import.on_disk(
                    matx_import._scene_download(record, resolution or "")))
                for i, rec in enumerate(records):
                    try:
                        on_progress = progress_for(i, rec.title)
                        source, resolution, error = lookups.turn(i, on_progress)
                        if error:
                            failures.append("%s: %s" % (rec.title, error))
                            continue
                        builder, reason = matx_import.build_in_scene(
                            rec, source, resolution, destination,
                            progress=on_progress, renderer=renderer,
                            path_style=self.pane.prefs.path_style,
                        )
                    except hou.OperationInterrupted:
                        stopped_after = i
                        break
                    except Exception as exc:           # noqa: BLE001
                        debug.exception("import to scene", exc,
                                        title=rec.title)
                        builder, reason = None, str(exc)    # one bad record must not abandon the batch
                    if builder is None:
                        failures.append("%s: %s" % (rec.title, reason))
                        continue
                    built.append(builder.name())
                    last = builder
                if last is not None:
                    last.setCurrent(True, True)    # makes the new material the only selected node
        debug.event("import", "to scene finished", built=len(built),
                    failed=len(failures), stopped_after=stopped_after)
        if failures:
            rc_calls.warn(messages.SCENE_BUILD_PARTIAL_FAILURE % (len(failures), total),
                          "\n".join(wording.first_lines(failures)))
        elif last is not None and stopped_after is None:
            debug.status(messages.STATUS_BUILT_IN % (", ".join(built[:3]), last.parent().path()))
        if stopped_after is not None:
            debug.status(messages.ONLINE_IMPORT_STOPPED % (stopped_after, total))
