"""The package import: `.amazepkg` files and store tiles into the library, for one pane."""

import os

import hou

from amaze import messages
from amaze.actions import usd_files as usd_actions
from amaze.core import debug
from amaze.helpers import hostos, wording
from amaze import sections
from amaze.utils import rc_calls


class PackageImport:
    """One pane's package import commands; the pane holds it as `package_import`."""

    def __init__(self, pane) -> None:
        self.pane = pane

    def import_file(self, path: str, restore: bool = False) -> dict:
        """Import a whole package; `restore=True` replaces curated presets. Returns packages' summary."""
        from amaze.core import packages
        summary = packages.import_package(self.models(), self.categories(),
                                          self.pane.prefs, path,
                                          restore=restore)
        self._after_import(summary)
        return summary

    def _after_import(self, summary) -> None:
        """The imported files' folder shown, and the USD files the imported assets lack written."""
        self.show_import_folder(summary)
        usd_actions.write_waiting(self.pane.prefs)

    def import_package(self) -> None:
        """Package Import: the picker, the import, then one summary; no dialog when headless."""
        from amaze.core import packages
        ui = getattr(hou, "ui", None)
        if not self.pane.prefs.dir or getattr(self.pane, "material_model", None) is None:
            rc_calls.warn(messages.NO_LIBRARY_CONFIGURED)    # no library open, none set or left closed
            return
        picked = ui.selectFile(
            title=messages.TITLE_IMPORT_PACKAGE,
            file_type=hou.fileType.Any,
            pattern="*" + packages.SUFFIX,
            chooser_mode=hou.fileChooserMode.Read,
        ) if ui is not None else ""
        picked = (picked or "").strip()
        if not picked:
            return
        try:
            summary = self.import_file(
                hou.text.expandString(picked))
        except packages.PackageError as exc:
            rc_calls.warn(str(exc))
            return
        if ui is not None:
            held_back = summary.get("refused") or summary.get("skipped")    # the reasons go in the details
            ui.displayMessage(
                messages.PACKAGE_IMPORT_SUMMARY % (summary["imported"], summary["files"]),
                details="\n".join(wording.first_lines(summary.get("problems") or [])), title=messages.TITLE_AMAZE,
                severity=hou.severityType.Warning if held_back else hou.severityType.Message)

    def ask_destination(self) -> str:
        """The `.amazepkg` export path, suffix ensured; "" when headless or cancelled."""
        from amaze.core import packages
        ui = getattr(hou, "ui", None)
        if ui is None:
            return ""
        picked = ui.selectFile(
            title=messages.TITLE_EXPORT_PACKAGE,
            file_type=hou.fileType.Any,
            pattern="*" + packages.SUFFIX,
            default_value="package" + packages.SUFFIX,
            chooser_mode=hou.fileChooserMode.Write,
        )
        picked = (picked or "").strip()
        if not picked:
            return ""
        picked = hou.text.expandString(picked)
        if not picked.endswith(packages.SUFFIX):
            picked += packages.SUFFIX
        return picked

    def models(self) -> dict:
        """{section key: library model} for every asset section that has one."""
        models = {}
        for cls in sections.SECTION_CLASSES:
            attr = getattr(cls, "model_attr", "")
            model = getattr(self.pane, attr, None) if attr else None
            if model is not None:
                models[cls.key] = model
        return models

    def categories(self) -> dict:
        """{section key: its category list} for every section `models` names."""
        found = {}
        for key in self.models():
            section = self.pane.sections.get(key)
            stack = section.stack() if section is not None else None
            if stack is not None:
                found[key] = stack.categories
        return found

    def show_import_folder(self, summary) -> None:
        """A package import's plain files: its import folder in the File sidebar."""
        if summary.get("files"):
            folder = hostos.canonical_path_key(
                os.path.join(self.pane.prefs.dir, "import"))
            folders = getattr(self.pane, "file_folders_model", None)
            listed = {hostos.canonical_path_key(path)
                      for path in self.pane.prefs.file_folders}
            if folder not in listed:
                self.pane.prefs.set_file_folder_name(folder, "Import")    # before the row is added, and only here: a user rename is kept
                if folders is None:
                    self.pane.prefs.add_file_folder(folder)
                else:
                    folders.add_folder(folder)
            elif folders is not None:
                folders.refresh_counts()    # already listed: files were added to it, so its count changed
                row = folders.row_of(folder)
                if row is not None:
                    folders.dataChanged.emit(folders.index(0),
                                             folders.index(row))

    @staticmethod
    def fetch(record, source, progress, restore: bool = False):
        """On any thread: a store tile's package, all `import_fetched` reads of it already here."""
        from amaze.core import matx_import, matx_sources, packages
        url, entry = record.payload.get("package"), record.payload.get("entry")
        debug.event("import", "package tile start", title=record.title,
                    package=str(url), restore=bool(restore))
        if not entry:
            raise matx_import.NotFetched(messages.STORE_TILE_HAS_NO_ENTRY)
        try:
            bundle = source.import_reader(url)    # a separate reader: a preview may be using the shared one
            matx_sources.prefetch_members(bundle, packages.members_read(bundle, [entry]), progress)
        except Exception as exc:                          # noqa: BLE001
            debug.exception("package import", exc, record=record.title)
            raise matx_import.NotFetched(str(exc)) from exc
        return bundle

    def import_fetched(self, record, bundle, restore: bool = False) -> tuple:
        """Import one fetched store tile, new or restored: (ok, reason, packages' summary)."""
        from amaze.core import packages
        summary = {}
        try:
            try:
                entries = packages.checked_entries(
                    bundle, record.payload["package"], [record.payload["entry"]])
            except packages.PackageError as exc:
                return (False, str(exc), summary)
            summary = packages.import_entries(
                self.models(), self.categories(), self.pane.prefs, bundle, entries,
                restore=restore)
            self._after_import(summary)
        except hou.OperationInterrupted:
            raise    # Esc stops the whole import, not only this tile
        except Exception as exc:                          # noqa: BLE001
            debug.exception("package import", exc, record=record.title)
            return (False, str(exc), summary)
        if summary.get("refused"):
            return (False, "; ".join(summary.get("problems") or ())
                    or messages.STORE_TILE_NOT_IMPORTED, summary)
        if not summary.get("imported") and not summary.get("files"):
            return (False, messages.STORE_TILE_IMPORTED_NOTHING, summary)
        return (True, "", summary)

    def restore(self, records) -> None:
        """Restore the selected store tiles in the background, with one summary for them all."""
        totals, failures = {"imported": 0, "replaced": 0}, []

        def take(record, outcome) -> None:
            if isinstance(outcome, Exception):
                failures.append("%s: %s" % (record.title, outcome))
                return
            ok, reason, summary = self.import_fetched(record, outcome, restore=True)
            for key in totals:
                totals[key] += summary.get(key, 0)
            if not ok:
                failures.append("%s: %s" % (record.title, reason))

        def finished(stopped_after) -> None:
            if stopped_after is not None:
                debug.status(messages.ONLINE_IMPORT_STOPPED % (stopped_after, len(records)))
            ui = getattr(hou, "ui", None)
            if ui is not None:
                ui.displayMessage(
                    messages.STORE_RESTORE_SUMMARY % (totals["imported"], totals["replaced"]),
                    details="\n".join(wording.first_lines(failures)), title=messages.TITLE_AMAZE,
                    severity=hou.severityType.Warning if failures else hou.severityType.Message)
        self.pane.online_import.submit(
            records, lambda record, source, _resolution, progress: self.fetch(
                record, source, progress, restore=True), take, finished)
