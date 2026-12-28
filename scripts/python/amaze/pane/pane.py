"""The pane engine object: what one pane shows, its sections, and the signals its host follows."""

import contextlib
import typing

from PySide6 import QtCore

from amaze import amazetheme, messages
from amaze.actions import usd_files
from amaze.core import background, debug, library_db, section_list
from amaze.helpers import hostos
from amaze.pane import (assets, comments, drop_placement, empty_state, files, image_view, info, library,
                        loading, online_import, package_import, saving, sidebar, tile_capture, toolbar_menus)
from amaze.prefs import prefs
from amaze.render import husk_job

FILTER_DEBOUNCE_MS = 180    #: the search box's pause before it filters ▸p/filter-pass-cost


class WorkKind(typing.NamedTuple):
    """A kind of background work that uses the bar: its work label, and `stop(pane)`, None without one."""

    text: str
    stop: typing.Callable | None = None


IMPORTS = WorkKind(messages.WORK_IMPORTS, lambda pane: background.works.cancel())
RENDERS = WorkKind(messages.WORK_RENDERS, lambda pane: husk_job.jobs.cancel())
FILE_PICTURES = WorkKind(messages.WORK_FILE_PICTURES, lambda pane: pane.file_files_model.cancel_conversions())
LISTING = WorkKind(messages.WORK_LISTING, lambda pane: pane.matx_online_model.stop_listing())
LIBRARY_UPDATE = WorkKind(usd_files.UPDATE)    # what is left when Houdini closes is written at the next open
USD_FILES = WorkKind(usd_files.OTHER)
PREVIEWS = WorkKind(messages.WORK_PREVIEWS)
WORK_KINDS = (    # the first one going on is shown
    IMPORTS, RENDERS, FILE_PICTURES, LISTING, LIBRARY_UPDATE, USD_FILES, PREVIEWS)


class _QueueShown(QtCore.QObject):
    """All that `queue` does, on `pane`'s bar as `kind`; the pane's child, so Qt disconnects it."""

    def __init__(self, pane, kind: WorkKind, queue) -> None:
        super().__init__(pane)
        self.pane, self.kind = pane, kind
        queue.progressed.connect(self._moved)
        queue.activeChanged.connect(self._active)

    def _moved(self, done: int, total: int) -> None:
        self.pane._work_going(self.kind, done, total)

    def _active(self, active: bool) -> None:
        """It uses the bar from the first work's start until the last one ends."""
        if active:
            self._moved(0, 100)
        else:
            self.pane._work_ended(self.kind)


class Pane(QtCore.QObject):
    """One pane's engine: prefs, library models, sections, and the work they do; no widget."""

    models_built = QtCore.Signal()    # a library's models exist: the host builds what shows them
    library_shown = QtCore.Signal()    # the first section of a newly opened library is shown
    library_switching = QtCore.Signal()    # the models are about to read another library
    library_switched = QtCore.Signal()    # the models now read the library in `prefs.dir`
    library_updated = QtCore.Signal()    # the library was updated to this Amaze's version
    context_bound = QtCore.Signal(object)    # this section's models go on the sidebar and grid
    context_shown = QtCore.Signal(object)    # this section, or online, is shown and filtered
    tabs_changed = QtCore.Signal()    # the tab list changed: `tabs()` and `current_tab()`
    online_changed = QtCore.Signal()    # online opened, closed, or became possible
    filter_changed = QtCore.Signal()    # the Filter menu's entries or its choice changed
    sidebar_highlight = QtCore.Signal(QtCore.QModelIndex)    # the app moves the sidebar's highlight
    sidebar_reveal = QtCore.Signal(str)    # unfold the sidebar down to this folder
    grid_reordered = QtCore.Signal()    # a grid proxy was sorted, maybe by another pane
    grid_to_top = QtCore.Signal()    # the grid shows its first row
    asset_shown = QtCore.Signal()    # one tile is selected and every filter cleared: the host follows
    work_shown = QtCore.Signal(object, int, int)    # the `WorkKind` on the bar or None, done, of total
    empty_changed = QtCore.Signal()    # the shown grid's rows changed: `empty_state.verdict()` may differ
    grid_selection_changed = QtCore.Signal()    # a grid's selection changed, or its rows were reset

    ALL_SECTIONS = section_list.SECTIONS    # (key, label) in order; keys are stored, never rename one

    def __init__(self, ui, parent=None) -> None:
        super().__init__(parent)
        self.ui = ui    # the host: an `asks.Asks`
        self.prefs = prefs.Prefs()
        self.prefs_loaded = self.prefs.load()    # False when nothing usable is on disk; populated either way
        debug.configure(self.prefs.debug_mode)    # before the library opens, so a crash there is logged
        debug.prefs_snapshot(self.prefs)
        hostos.set_cache_override(self.prefs.cache_dir)    # set before any cache is touched
        self.sections = {}    # one object per tab, built with the models
        self.online_context = None    # a Section's interface, not in `sections`; `active_section()` returns it
        self.current_section = self.ALL_SECTIONS[0][0]
        self.online_mode = False
        self.online_source = None
        self.search_text = ""
        self.favourites_only = False
        self._sidebar_choice = {}    # section key -> the key of the sidebar row it was left on
        self._search_timer = QtCore.QTimer(self)    # only typing starts it ▸p/filter-pass-cost
        self._search_timer.setSingleShot(True)
        self._search_timer.setInterval(FILTER_DEBOUNCE_MS)
        self._search_timer.timeout.connect(self._apply_search)
        self._grid_selections = set()    # each section's grid selection followed already
        self.models_built.connect(self._follow_grid_selections)
        self.library = library.Library(self)
        self.sidebar = sidebar.Sidebar(self)
        self.assets = assets.Assets(self)
        self.loading = loading.Loading(self)
        self.saving = saving.Saving(self)
        self.files = files.Files(self)
        self.online_import = online_import.OnlineImport(self)
        self.package_import = package_import.PackageImport(self)
        self.drop_placement = drop_placement.DropPlacement(self)
        self.tile_capture = tile_capture.TileCapture(self)
        self.empty_state = empty_state.EmptyState(self)
        self.info = info.Info(self)
        self.image_view = image_view.ImageView(self)
        self.comments = comments.Comments(self)
        self.toolbar_menus = toolbar_menus.ToolbarMenus(self)
        self._work = {}    # the kinds of background work going on -> (done, total)
        for kind, queue in ((IMPORTS, background.works), (RENDERS, husk_job.jobs)):
            _QueueShown(self, kind, queue)
        for signal in (background.library_works.progressed, background.library_works.activeChanged,
                       self.library_switched):
            signal.connect(self._follow_library_work)    # bound: the queue outlives the pane

    def active_section(self):
        """The active context: a Section, or the online section while it is shown."""
        if self.online_mode:
            return self.online_context
        return self.sections.get(self.current_section)

    def _follow_grid_selections(self) -> None:
        """Each grid's selection changes and row resets reach `grid_selection_changed`, once each."""
        for section in self.sections.values():
            selection = section.grid_selection_model()
            if selection is None or selection in self._grid_selections:
                continue
            self._grid_selections.add(selection)
            selection.selectionChanged.connect(self.grid_selection_changed)
            selection.model().modelReset.connect(self.grid_selection_changed)    # Qt clears a selection there, unsaid

    def show_side_pane(self, on: bool, shows: str = "") -> None:
        """Remember the right pane as open or closed, and which pane it shows when `shows` names one."""
        self.prefs.show_side_pane = bool(on)
        if shows:
            self.prefs.side_pane = shows
        self.prefs.save()

    def is_online(self) -> bool:
        """Whether the online section is shown; the one check every handler uses."""
        return bool(self.online_mode)    # `current_section` still names the local section underneath

    def tile_icon_models(self) -> tuple:
        """Every model whose tiles can show an icon, once, from each section's `tile_models()`."""
        found = []
        for section in self.sections.values():
            model = section.tile_models()[0]
            if model is not None and model not in found:
                found.append(model)
        return tuple(found)

    def online_tabs(self) -> list:
        """The online strip: one tab per source that lists materials; enabled_sections does not apply."""
        return [(source.name, source.name) for source in self.matx_online_model.shown_sources()]

    def tabs(self) -> list:
        """The tab strip's (key, label): the enabled sections, or the online sources while online."""
        if self.is_online():
            segments = self.online_tabs()
        else:
            enabled = self.prefs.enabled_sections
            segments = [(k, lbl) for (k, lbl) in self.ALL_SECTIONS if k in enabled]
        return segments or list(self.ALL_SECTIONS[:1])

    def current_tab(self) -> str:
        """The tab shown checked: the source online, else the section, else the first tab."""
        keys = [key for key, _ in self.tabs()]
        current = self.online_source if self.is_online() else self.current_section
        return current if current in keys else keys[0]

    def choose_tab(self, key: str) -> None:
        """A tab was clicked: a source online, else a section; an unbuilt section changes nothing."""
        if self.is_online():
            self.open_online_source(key)
            return
        if self.material_model is None:    # no library yet
            return
        self._leave_context()    # the outgoing section's, before anything changes
        self.current_section = key
        debug.event("section", "switched", to=key, online=self.is_online())
        section = self.sections.get(key)
        if section is None:
            debug.event("section", "section not built yet - the view "
                        "below will not change", section=key)
            return
        self.show_context(section)

    def show_context(self, context) -> None:
        """Show a context and all that follows; the only path, for every section and online."""
        proxy = context.tile_models()[1]
        with proxy.one_pass() if proxy is not None else contextlib.nullcontext():    # one filter pass ▸p/filter-pass-cost
            context.activate()
            context.filter_text(self.search_text)
            context.filter_favorites(self.favourites_only)
            self._apply_filter_choice()    # each section keeps its own menu choice
            self._restore_sidebar_choice(context)
        self.context_shown.emit(context)
        self.empty_state.watch()

    def bind(self, section) -> None:
        """Show `section`'s models on the host's sidebar and grid; the bar drops the last one's work."""
        listed = getattr(self, section.sidebar_attr, None) if section.sidebar_attr else None
        if listed is not None:
            self.sidebar.show_model(listed)
        self.context_bound.emit(section)
        self._work_ended(FILE_PICTURES, LISTING, PREVIEWS)    # until this section's own grid reports

    def _leave_context(self) -> None:
        """Remember the shown section's sidebar row by its key, for `_restore_sidebar_choice`."""
        section, current = self.active_section(), self.sidebar.current()    # a fresh index
        self._sidebar_choice[self.current_section] = (
            section.sidebar_key(current) if section is not None and current is not None else "")

    def _restore_sidebar_choice(self, context) -> None:
        """Re-select the context's last sidebar row by its key, unless it restores its own."""
        key = self._sidebar_choice.get(context.key)
        if key and not context.restores_own_sidebar_row:
            context.select_sidebar_key(key)    # a row since removed gives All

    def enter_online(self, source: str = "") -> None:
        """Switch to the online tab strip; leaving returns to the section shown before."""
        if self.is_online():
            return
        if getattr(self, "matx_online_model", None) is None:    # no online model: online cannot open
            self.online_changed.emit()
            return
        self._leave_context()    # what leaving restores
        self.online_mode = True
        first = source or self.online_tabs()[0][0]
        self.tabs_changed.emit()
        self.open_online_source(first)
        self.online_changed.emit()

    def online_sources_changed(self) -> None:
        """Other sources have a tab: the strip again, and the first tab if the shown one is gone."""
        if not self.is_online():
            return
        self.tabs_changed.emit()
        shown = [key for key, _label in self.online_tabs()]
        if self.online_source not in shown:
            self.open_online_source(shown[0])

    def leave_online(self) -> None:
        """Return to the local sections: the one left, or the first shown if it was hidden."""
        if not self.is_online():
            return
        self.online_mode = False
        self.online_changed.emit()
        debug.event("online", "exited")
        self.tabs_changed.emit()    # the strip checks the tab of `current_section`
        section = self.active_section()    # the section underneath: no tab click re-points the views here
        if section is not None:
            self.show_context(section)

    def open_online_source(self, source_name: str) -> None:
        """Show one source in the online section; a tab click, as the tabs are the sources."""
        if not self.is_online():
            self.enter_online(source_name)    # `enter_online` does the entering, for any caller
            return
        self.online_source = source_name
        debug.event("online", "source opened", source=source_name)
        self.matx_online_model.set_source(source_name)
        self.show_context(self.online_context)
        self._select_online_all()    # a source pick starts on "All"

    def _select_online_all(self) -> None:
        """Select the online sidebar's "All" row and clear any category filter."""
        if self.matx_source_model.rowCount() == 0:
            return
        self.sidebar.highlight(self.matx_source_model.index(0, 0))
        self.sidebar.show_row()

    def enabled_sections_changed(self) -> None:
        """The enabled sections changed: new tabs, and a hidden current section gives way to the first."""
        enabled = self.prefs.enabled_sections
        self.tabs_changed.emit()
        if self.current_section not in enabled and self.material_model:
            keys = [k for k, _ in self.ALL_SECTIONS if k in enabled] or [self.ALL_SECTIONS[0][0]]
            if self.is_online():
                self.current_section = keys[0]    # a tab here is a SOURCE; leaving Online shows this one
            else:
                self.choose_tab(keys[0])

    def set_view_mode(self, mode: str) -> None:
        """Grid or list, saved at once; the host shows it."""
        self.prefs.view_mode = mode
        self.prefs.save()

    def tile_size(self, mode: str = "") -> int:
        """The tile size of `mode`, by default the one in use: list's one size, else the saved one."""
        if (mode or self.prefs.view_mode) == "list":
            return amazetheme.LIST_TILE_SIZE
        if self.prefs.step_size:
            return min(amazetheme.TILE_SIZES, key=lambda size: abs(size - self.prefs.thumbsize))
        return self.prefs.thumbsize

    def scroll_grid_to_top(self) -> None:
        self.grid_to_top.emit()

    def show_asset(self, asset_id: str, name: str) -> str:
        """Select the tile of node `name`'s asset, every filter cleared: "", or why it cannot be shown."""
        held = ((self.sections[key], self.sections[key].asset_row(asset_id)) for key, _label in self.ALL_SECTIONS
                if key in self.sections and key in self.prefs.enabled_sections)
        section, row = next((found for found in held if found[1] >= 0), (None, -1))
        why = messages.NOT_IN_OPEN_LIBRARY % name if section is None else section.why_hidden(row)
        if why:    # before anything changes: the pane stays as it was
            return why
        self.leave_online()
        if self.current_section != section.key:
            self.choose_tab(section.key)
        model, proxy = section.tile_models()
        with proxy.one_pass():    # search, heart, Filter menu and category, as one filter pass
            self._search_timer.stop()
            self.search_text, self.favourites_only = "", False
            section.filter_text("")
            section.filter_favorites(False)
            entries = self.filter_entries()
            if entries and self.filter_choice() != entries[0].id:
                self.choose_filter(entries[0].id)
            section.select_sidebar_key("")
        flag = QtCore.QItemSelectionModel.SelectionFlag
        section.grid_selection_model().setCurrentIndex(
            proxy.mapFromSource(model.index(row, 0)), flag.ClearAndSelect | flag.Rows)
        self.asset_shown.emit()
        return ""

    def type_search(self, text: str) -> None:
        """The search box was typed in: the shown context is filtered once typing pauses."""
        self.search_text = text
        self._search_timer.start()

    def _apply_search(self) -> None:
        section = self.active_section()
        if section is not None:
            section.filter_text(self.search_text)

    def show_favourites_only(self, on: bool) -> None:
        """The Favourites star: the shown context shows only favourites, or everything."""
        self.favourites_only = bool(on)
        section = self.active_section()
        if section is not None:
            section.filter_favorites(self.favourites_only)

    def double_click(self, index) -> None:
        """A row double-clicked: the section's action, or an image file maximized if the switch is on."""
        if index is not None and index.isValid():
            index = index.siblingAtColumn(0)    # the row, not the clicked cell ▸r/row-selection
        section = self.active_section()
        if section is None:
            return
        if self.prefs.double_click_maximizes and index is not None and section.image_path(index):
            debug.event("section", "image view toggled", maximized=self.image_view.is_open(), by="double-click")
            self.image_view.toggle()    # the double-clicked row is the selection, as G shows it
            return
        section.double_click(index)

    def filter_entries(self) -> tuple:
        """The active section's FilterEntry rows, everything-entry first; () for none."""
        section = self.active_section()
        return tuple(section.filter_entries()) if section is not None else ()

    def filter_choice(self) -> str:
        """The id of the Filter entry in force: the one remembered for this tab, else the first."""
        entries = self.filter_entries()
        if not entries:
            return ""
        remembered = self.prefs.section_filter(self.current_section)
        return remembered if any(entry.id == remembered for entry in entries) else entries[0].id

    def choose_filter(self, entry_id: str) -> None:
        """An entry was picked: apply it and remember it for this tab."""
        self._apply_filter_choice(entry_id)
        self.prefs.set_section_filter(self.current_section, entry_id)
        self.prefs.save()

    def refresh_filter(self) -> None:
        """A renderer was enabled or disabled: the choice applied again, the menu rebuilt whole."""
        self._apply_filter_choice()
        self.filter_changed.emit()

    def scene_changed(self) -> None:
        """Houdini opened, cleared or saved a scene: a choice that reads the scene is applied again."""
        section = self.active_section()
        if section is not None and self.filter_choice() in section.SCENE_FILTERS:
            self._apply_filter_choice()

    def _apply_filter_choice(self, entry_id=None) -> None:
        """Apply the entry `entry_id`, by default the one in force, to the active section."""
        section = self.active_section()
        entries = self.filter_entries()
        if section is None or not entries:
            return
        entry_id = self.filter_choice() if entry_id is None else entry_id
        value = next((entry.value for entry in entries if entry.id == entry_id), None)
        section.apply_filter(value)
        proxy = getattr(self, section.proxy_attr, None) if section.proxy_attr else None
        debug.event(
            "filter", "section filter applied",
            section=self.current_section, entry=entry_id, value=str(value),
            visible=proxy.rowCount() if proxy is not None else -1,
        )

    def apply_preferences(self) -> None:
        """Preferences applied: the filter, the settings read again, and all that follows."""
        if not self.material_model or not self.category_model:    # still no library: nothing applies
            return
        self.refresh_filter()    # a renderer may have been enabled or disabled
        self.library.reread_settings()
        self.settings_applied()

    def settings_applied(self) -> None:
        """The settings were read again, at Apply or a switch: the sidebars and the tabs follow them."""
        for proxy in self.sidebar.proxies():
            proxy.set_hide_empty(self.prefs.hide_empty_categories)
        self.enabled_sections_changed()    # the enabled sections may be others now

    def _shown_work(self):
        """The kind of background work the bar shows: the first in WORK_KINDS that is going on."""
        return next((kind for kind in WORK_KINDS if kind in self._work), None)

    def _work_going(self, kind: str, done: int, total: int) -> None:
        """`kind` is at `done` of `total`; the bar follows when it is the kind shown."""
        self._work[kind] = (done, total)
        self._show_work()

    def _work_ended(self, *kinds) -> None:
        """These kinds use the bar no more; it shows the next kind still going on, if any."""
        for kind in kinds:
            self._work.pop(kind, None)
        self._show_work()

    def _show_work(self) -> None:
        kind = self._shown_work()
        self.work_shown.emit(kind, *self._work.get(kind, (0, 0)))

    def cancel_work(self) -> None:
        """The stop button: stop the kind of work the bar shows, when that kind can be stopped."""
        kind = self._shown_work()
        if kind is not None and kind.stop is not None:
            kind.stop(self)

    def _follow_library_work(self, *_told) -> None:
        """The USD files of this pane's own library, on the bar whichever tab shows."""
        work = background.library_works.work_of(library_db.key_of(self.prefs))
        self._work_ended(*(kind for kind in (LIBRARY_UPDATE, USD_FILES)
                           if work is None or kind.text != work.title))
        if work is not None:
            self._work_going(LIBRARY_UPDATE if work.title == LIBRARY_UPDATE.text else USD_FILES,
                             *work.progress())

    def _on_pictures_progress(self, kind: str, done: int, total: int) -> None:
        """The shown context's own work, `kind`: it uses the bar until none of `total` is left."""
        if total <= 0 or done >= total:
            self._work_ended(kind)
        else:
            self._work_going(kind, done, total)

    def _on_online_preview_progress(self, done: int, total: int) -> None:
        """The online preview pool's progress, only while the online browser shows."""
        if self.is_online():
            self._on_pictures_progress(PREVIEWS, done, total)

    def _on_online_listing_progress(self, listed: int, sources: int) -> None:
        """The loading of the Online section, only while it is shown."""
        if self.is_online():
            self._on_pictures_progress(LISTING, listed, sources)

    def _on_file_folder_progress(self, done: int, total: int) -> None:
        """The File model's progress, only while File is shown, not online."""
        if not self.is_online() and self.current_section == "file":    # online, it can still be File
            self._on_pictures_progress(FILE_PICTURES, done, total)
