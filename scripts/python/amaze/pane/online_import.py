"""The online import: catalogue records into the library or the scene, for one pane."""

import contextlib
import os

import hou

from amaze import messages
from amaze.core import background, debug, downloads, matx_import, matx_sources, renderers
from amaze.helpers import helpers, wording
from amaze.pane import package_import
from amaze.render import nodes
from amaze.utils import rc_calls


class _Lookups:
    """A batch's records, each looked up once in order, the files of the next ones fetched ahead."""

    def __init__(self, pane, records, on_disk=None) -> None:
        self.records = records
        self.sources = [pane.matx_online_model.source_for(record) for record in records]
        self.wanted, self.connections = pane.prefs.matx_resolution, pane.prefs.matx_parallel_downloads
        self.on_disk = on_disk    # on_disk(record, resolution): a download the import will reuse
        self.found = {}    # by record number: its source and resolution, or the exception raised
        self.told = []    # what the status line says of a resolution, when the import ends

    def turn(self, i, on_progress):
        """On the worker: the (source, resolution) of record `i`, its files and the next ones queued."""
        beyond = 0
        for number in range(i, len(self.records)):
            if beyond >= self.connections:    # enough to keep each connection busy while `i` is fetched
                break
            if number not in self.found:
                if number > i:
                    on_progress(0.0)    # a stop is read before each lookup
                self.found[number] = self._look_up(self.sources[number], self.records[number])
            files = self._files(number)
            if files is None:    # it failed or lists none: the records past it wait for their turn
                break
            downloads.ahead(url for url, _path in files)
            beyond += len(files) if number > i else 0
        if isinstance(self.found[i], Exception):
            raise self.found[i]
        return self.found[i]

    def _look_up(self, source, record):
        try:
            return source, self._resolution(source, record)
        except Exception as exc:                  # noqa: BLE001 - raised again at the record's own turn
            return exc

    def _resolution(self, source, record):
        """The resolution to fetch a record at, None where it has none; NotFetched when refused."""
        if source is None:
            raise matx_import.NotFetched(messages.ONLINE_SOURCE_UNKNOWN_NAMED % record.source)
        if not source.needs_download(record) or not source.picks_resolution(record):
            return None
        available = source.resolutions(record)
        if not available:
            raise matx_import.NotFetched(messages.NO_DOWNLOADABLE_PACKAGE % record.title)
        resolution = matx_sources.pick_resolution(available, self.wanted)
        if resolution is None:
            self.told.append(
                messages.MATX_NO_RESOLUTION_OFFERED % record.title
                if matx_sources.names_a_resolution(self.wanted)
                else messages.MATX_RESOLUTION_SETTING_UNREADABLE % (self.wanted, record.title))
            raise matx_import.NotFetched(self.told[-1])
        if not matx_sources.is_resolution(resolution, self.wanted):
            self.told.append(
                messages.MATX_RESOLUTION_SUBSTITUTED % (self.wanted, record.title, resolution))
        return resolution

    def _files(self, number):
        """What to fetch ahead for a record: [] when it is on disk, None when nothing is known."""
        found, record = self.found[number], self.records[number]
        if isinstance(found, Exception):
            return None
        source, resolution = found
        try:
            files = source.files(record, resolution)
        except Exception as exc:                  # noqa: BLE001 - its own fetch raises and reports it
            debug.event("online", "files not listed ahead", title=record.title, error=str(exc))
            return None
        if files and self.on_disk is not None and self.on_disk(record, resolution):
            return []
        return files or None


class _LibraryImport:
    """One import into the library: how a record is fetched and saved, and what the end tells."""

    def __init__(self, pane, records, renderer) -> None:
        self.pane, self.total, self.renderer = pane, len(records), renderer
        self.failures, self.sequences = [], []
        self.saved = []    # the id of each asset this import saved
        self.importing = contextlib.ExitStack()    # open until the import ends
        self.import_save = self.importing.enter_context(pane.saving.importing())

    def fetch(self, record, source, resolution, progress):
        """On the worker: the record's download, a store tile's package among them."""
        if record.kind == "amazepkg":
            return package_import.PackageImport.fetch(record, source, progress)
        return matx_import.fetch_for_library(record, source, resolution, self.renderer, progress)

    def take(self, record, outcome) -> None:
        """Save one fetched record; one that fails is a line of the closing window."""
        try:
            ok, reason = self._save(record, outcome)
        except hou.OperationInterrupted:
            raise
        except Exception as exc:                  # noqa: BLE001
            debug.exception("online import", exc, record=record.title)
            ok, reason = False, str(exc)
        if not ok:
            self.failures.append("%s: %s" % (record.title, reason))
        elif reason:
            self.sequences.append(reason)

    def _save(self, record, outcome) -> tuple:
        """(ok, why not, or the save's note)."""
        if isinstance(outcome, matx_import.NotFetched):
            return (False, str(outcome))
        if isinstance(outcome, Exception):
            raise outcome
        if record.kind == "amazepkg":
            ok, reason, summary = self.pane.package_import.import_fetched(record, outcome)
            self.saved += summary.get("saved", ())
            return (ok, reason)
        return matx_import.save_fetched(    # NO layout pair: it ends in add_asset, an insert
            outcome, self.pane.material_model, self.pane.prefs, self.renderer,
            save=self._save_node, render=False)    # the end renders them all once

    def _save_node(self, node, *args, **kwargs):
        saved = self.import_save(node, *args, **kwargs)
        if saved:
            self.saved.append(node.userData("assetlib_id"))
        return saved

    def finished(self, stopped_after) -> None:
        self.importing.close()
        if stopped_after is not None:
            debug.status(messages.ONLINE_IMPORT_STOPPED % (stopped_after, self.total))
        self.pane.assets.render_new_thumbnails(self.saved)
        self.pane.saving.tell_batch(    # ONE dialog for the import, never one per record
            messages.AMAZE_COULD_NOT % (len(self.failures), self.total) if self.failures else "",
            wording.first_lines(self.failures), self.sequences)


class _SceneImport:
    """One import into the scene: every record fetched first, then built in one undo step."""

    def __init__(self, pane, records, renderer, network) -> None:
        self.total, self.renderer = len(records), renderer
        self.path_style = pane.prefs.path_style
        self.network, self.shown_as = network, network.path()    # where the editor was when it was asked
        self.folder = matx_import.SceneFolder()
        self.fetched = []    # (record, its download or the exception) of each one taken

    def fetch(self, record, source, resolution, progress):
        return matx_import.fetch_for_scene(
            record, source, resolution, self.folder, self.shown_as, progress)

    def take(self, record, outcome) -> None:
        self.fetched.append((record, outcome))

    def finished(self, stopped_after) -> None:
        """Build what was fetched; after the stop button, or without the network, only remove it."""
        built, failures, destination = [], [], nodes.material_destination(self.network)
        if stopped_after is not None:
            stopped_after = 0    # none is built until all are here
        elif destination is None:
            rc_calls.warn(messages.NO_MATERIAL_DESTINATION_NETWORK)
        else:
            stopped_after = self._build(destination, built, failures)
        matx_import.discard(outcome for _record, outcome in self.fetched)    # those not built
        debug.event("import", "to scene finished", built=len(built),
                    failed=len(failures), stopped_after=stopped_after)
        if failures:
            rc_calls.warn(messages.SCENE_BUILD_PARTIAL_FAILURE % (len(failures), self.total),
                          "\n".join(wording.first_lines(failures)))
        elif built and stopped_after is None:
            debug.status(messages.STATUS_BUILT_IN % (", ".join(built[:3]), destination.path()))
        if stopped_after is not None:
            debug.status(messages.ONLINE_IMPORT_STOPPED % (stopped_after, self.total))

    def _build(self, destination, built, failures):
        """Every download built in `destination` as one undo step; the count done when Esc stops it."""
        last = stopped_after = None
        with helpers.batch_operation(messages.IMPORTING_MATERIALS) as step, \
                hou.undos.group("Amaze Import to Scene"):
            for number in range(self.total):
                record, outcome = self.fetched[0]
                try:
                    step(number, self.total, record.title)
                    builder, reason = self._build_one(outcome, destination)
                except hou.OperationInterrupted:
                    stopped_after = number
                    break
                except Exception as exc:           # noqa: BLE001 - the others are still built
                    debug.exception("import to scene", exc, title=record.title)
                    builder, reason = None, str(exc)
                del self.fetched[0]    # its download stays, a failed build's too
                if builder is None:
                    failures.append("%s: %s" % (record.title, reason))
                    continue
                built.append(builder.name())
                last = builder
            if last is not None:
                last.setCurrent(True, True)    # makes the new material the only selected node
        return stopped_after

    def _build_one(self, outcome, destination) -> tuple:
        if isinstance(outcome, matx_import.NotFetched):
            return (None, str(outcome))
        if isinstance(outcome, Exception):
            raise outcome
        return matx_import.build_in_scene(outcome, destination, self.renderer, self.path_style)


class OnlineImport:
    """One pane's online import commands; the pane holds it as `online_import`."""

    def __init__(self, pane) -> None:
        self.pane = pane

    def submit(self, records, fetch, take, finished, on_disk=None) -> None:
        """One import as background work: `fetch` on the worker; `finished` gets the count taken at a stop."""
        lookups = _Lookups(self.pane, records, on_disk)

        def outside(item, progress):
            number, record = item
            progress(0.0)    # a stop is read before its lookup
            source, resolution = lookups.turn(number, progress)
            return fetch(record, source, resolution, progress)

        def ended(stopped) -> None:
            for text in lookups.told:
                debug.status(text)
            finished(work.taken if stopped else None)
        work = background.Work(
            messages.IMPORTING_MATERIALS, enumerate(records), outside,
            lambda item, outcome: take(item[1], outcome), ended,
            parallel=lookups.connections, name=lambda item: item[1].title,
            discard=matx_import.discard, owner=id(self.pane))
        background.works.submit(work)

    def import_records(self, records, renderer=renderers.INTERMEDIATE.key) -> None:
        """Import online records into the LIBRARY, built as `renderer` through the conversion engine."""
        if not len(records):
            return
        if not self.pane.material_model:
            rc_calls.warn(messages.NO_LIBRARY_TO_IMPORT_INTO)
            return
        steps = _LibraryImport(self.pane, records, renderer)
        self.submit(records, steps.fetch, steps.take, steps.finished)

    def import_files(self, paths, category: str) -> None:
        """Every material of the local .mtlx files `paths` into the library, as background work."""
        records, unread = [], []
        for path in paths:
            try:
                records += matx_import.materials_in(path, category)
            except Exception as exc:                  # noqa: BLE001 - its line in the closing window
                debug.event("import", "materialx file not read", path=path, error=str(exc))
                unread.append("%s: %s" % (os.path.basename(path), exc))
        steps = _LibraryImport(self.pane, records, renderers.INTERMEDIATE.key)
        steps.total, steps.failures = len(records) + len(unread), unread
        work = background.Work(
            messages.IMPORTING_MATERIALS, records, None,    # nothing to fetch
            lambda record, _none: steps.take(record, matx_import.from_folder(record)),
            lambda stopped: steps.finished(work.taken if stopped else None),
            parallel=1, name=lambda record: record.title, owner=id(self.pane))
        background.works.submit(work)

    def import_records_to_scene(self, records,
                                renderer=renderers.INTERMEDIATE.key) -> None:
        """Build online records into the scene, not the library; store tiles go to the library."""
        packages_only = [r for r in records if r.kind == "amazepkg"]
        if packages_only:
            self.import_records(packages_only)
            records = [r for r in records if r.kind != "amazepkg"]
        if not records:
            return
        network = self.pane.loading.scene_material_network()
        if network is None:
            return
        steps = _SceneImport(self.pane, records, renderer, network)
        self.submit(records, steps.fetch, steps.take, steps.finished, steps.folder.holds)
