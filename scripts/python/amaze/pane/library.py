"""Opening the pane's library: the checks, the models built or switched, and updates."""

import functools
import os
import threading
import types

from PySide6 import QtCore
import hou

import amaze
from amaze import messages
from amaze.actions import files as files_actions
from amaze.actions import library as library_actions
from amaze.actions import materials as material_actions
from amaze.core import (background, category, debug, documents, file_library, gradient_library, library_db,
                        library_files, library_settings, locations, matx_library, model_registry,
                        multifilterproxy_model, texstore, texture_library, users, workers)
from amaze.helpers import helpers, hostos
from amaze import sections
from amaze.utils import rc_calls
from amaze.sections import color as color_section
from amaze.sections import online as online_section
_FOLDERS_GIVEN_ICONS = globals().get("_FOLDERS_GIVEN_ICONS", set())    # library folders given their icon this session


def _give_folder_icons(library_dir: str) -> None:
    """The library folder and its `materials` folder each shown with their own icon."""
    hostos.give_folder_icon(library_dir, amaze.package_file("ui", "library_folder"))
    hostos.give_folder_icon(os.path.join(library_dir, library_files.SECTION_FOLDERS[
        library_files.MATERIALS]), amaze.package_file("ui", "matx_folder"))


def _flush_saves_on_close(schedule, offer, *_destroyed) -> None:
    """On pane close: drop its save timer and its update offer, and save every pending change now."""
    library_db.drop_scheduler(schedule)
    library_db.drop_offer(offer)
    library_db.flush()


def _stop_conversions_on_close(files, *_destroyed) -> None:
    """On pane close: its File list records the pictures made and withdraws its conversions."""
    files.stop_conversions("pane closed")    # no repaint: the pane's views are going


def _stop_imports_on_close(owner, *_destroyed) -> None:
    """On pane close: its online imports, which end in Houdini's next turn on the models that stay."""
    background.works.cancel(owner)


def _stop_online_on_close(online, *_destroyed) -> None:
    """On pane close: stop its Online model's workers and wait, before Qt deletes the model with it."""
    online.shutdown()    # a QThread freed while it runs aborts Houdini ▸r/model-contracts


class Library(QtCore.QObject):
    """Every way onto a library, one sequence; the pane holds it as `library`. ▸o/section-api"""

    def __init__(self, pane) -> None:
        super().__init__(pane)    # deleted with the pane, which ends its connections to the shared set
        self.pane = pane
        self.shared = None    # the set of source models this pane shows, from `model_registry`
        self.models_dir = None    # the library the models use, for closing Preferences and for a Cancel
        self.models_user = ""    # the user they show the stars and locations of
        self._conversion_for = ("", "", "")    # the waiting conversion offer's folder, user, new user's name
        self._update_for = ""    # the folder the waiting Update Amaze offer is for
        self._save_timer = None
        self._idle_timers = {}    # {slot name: its zero-interval timer}, by `_when_idle`

    def start(self) -> bool:
        """The library at the pane's start, its dialogs deferred; False when no settings were read."""
        prefs = self.pane.prefs
        if not self.pane.prefs_loaded:
            self._open_libraryless()
            return False
        if (any(library_actions.index_unreadable(prefs.dir, name)
                for name in library_files.ASSET_SECTIONS)
                or library_actions.folder_not_empty_without_library(prefs.dir)):
            self._when_idle(self.open_library)    # a dialog opened during the build blocks the pane
            opened = False    # the pane opens without a library; its dialog comes later
        else:
            opened = self.open_library()
        if not opened:
            self._open_libraryless()    # still a finished construction, so `panel ready` is logged
        return True

    def _open_libraryless(self) -> None:
        """The no-library shape: every model attribute present and None, so the gear still works."""
        pane = self.pane
        for cls in sections.SECTION_CLASSES:    # a right-click save reads every model before one is built
            for attr in cls.library_model_attrs + (cls.files_attr,):    # Preferences reads the files model
                if attr:
                    setattr(pane, attr, None)
        pane.matx_online_model = None    # setup() builds the online world; `enter_online` refuses without it
        pane.online_changed.emit()

    def _when_idle(self, slot) -> None:
        """Call `slot` once Qt is idle, so its dialog can draw; calls before then run it once."""
        timer = self._idle_timers.get(slot.__name__)
        if timer is None:    # owned, so it is deleted with the pane ▸r/model-parent
            timer = self._idle_timers[slot.__name__] = QtCore.QTimer(self.pane)
            timer.setSingleShot(True)
            timer.setInterval(0)    # a modal inside onCreateInterface draws black ▸r/modal-in-pane-build
            timer.timeout.connect(slot)
        timer.start()

    def serves(self, folder: str) -> bool:
        """Whether the models are open on `folder`."""
        return (getattr(self.pane, "material_model", None) is not None
                and hostos.comparable_path(str(self.models_dir or ""))
                == hostos.comparable_path(str(folder or "")))

    def _repaired(self, folder: str, user, name: str = library_files.MATERIALS) -> bool:
        """Offer a repair of `folder`'s unreadable `name`, written as `user()`; True once it reads."""
        from amaze.dialogs import check_dialog
        switching = getattr(self.pane, "material_model", None) is not None    # a library is open
        debug.event("session", "library index unreadable", dir=folder, switching=switching,
                    database=name)
        ui = getattr(hou, "ui", None)
        if ui is None:
            return False
        label = library_files.section_label(name)
        blocks = name == library_files.MATERIALS    # without Nodes the library still opens
        choice = ui.displayMessage(
            messages.LIBRARY_INDEX_UNREADABLE % label,
            buttons=messages.BUTTONS_REPAIR_OR_CANCEL if switching or not blocks
            else messages.BUTTONS_REPAIR_OR_OPEN_WITHOUT,
            severity=hou.severityType.Warning,
            default_choice=0, close_choice=1,
            title=messages.TITLE_AMAZE)
        if choice != 0:
            debug.event("session", "index repair declined")
            return False
        check_dialog.repair_failed(folder, user)    # the fix is picked there
        if library_actions.index_unreadable(folder, name):
            debug.event("session", "index still unreadable after Check Library", dir=folder)
            rc_calls.warn(messages.DATABASE_STILL_UNREADABLE_SWITCHING % label if switching
                          else messages.DATABASE_STILL_UNREADABLE % label)
            return False
        debug.event("session", "index repaired", dir=folder)
        return True

    @staticmethod
    def stop_imports() -> None:
        """Every online import stopped and ended in the library it saved into, before that changes."""
        background.works.cancel(now=True)

    def reload(self) -> None:
        """Reload Library: save, re-read the settings, then open the library they name."""
        pane = self.pane
        if not pane.material_model or not pane.category_model:
            return
        self.stop_imports()
        pane.material_model.save()
        pane.prefs.load()
        self.open_library()

        debug.event("session", "library reloaded")

    def takes_library(self, folder: str, user) -> bool:
        """Accept a picked folder only once its index reads: Repair first, written as `user()`."""
        if library_actions.folder_not_empty_without_library(folder):
            debug.event("session", "library not opened - the folder is not empty and holds no library", dir=folder)
            rc_calls.warn(messages.LIBRARY_FOLDER_NOT_EMPTY)
            return False
        return not library_actions.index_unreadable(folder) or self._repaired(folder, user)

    def switch_to(self, folder: str, user: str = "", new_user: str = "") -> bool:
        """Open `folder` as `user`, "" for this computer's; both are put back when it does not open."""
        prefs = self.pane.prefs
        if (user or new_user) and self._library_to_convert(folder, user, new_user):
            return False    # asked before anything is written; Convert makes the user `new_user` names
        before = (prefs.dir, str(prefs.library_user or ""))
        self.stop_imports()
        library_db.flush()    # the open library's pending changes, saved as the user who made them
        if user:
            prefs.library_user = user    # before the models switch, so they read this user's favourites
        prefs.dir = folder
        prefs.save()    # the models' switch re-reads settings.json
        if self.open_library():
            return True
        prefs.dir, prefs.library_user = before    # with no library open, `_stay_closed` put nothing back
        prefs.save()
        return False

    def open_library(self) -> bool:
        """Every library opening runs these steps in this order; False when it stays closed."""
        prefs = self.pane.prefs
        refused = (library_actions.known_but_gone(prefs, prefs.dir)
                   or library_actions.index_unopenable(prefs.dir))
        if refused:    # first: every later step reads the library's database
            return self._stay_closed(refused)
        if self._library_too_new():
            return self._stay_closed()    # the update is offered once Qt is idle
        if users.current(prefs) is None:    # no library opens, converts or is set up without one
            debug.event("session", "library not opened - no user picked", dir=prefs.dir)
            return self._stay_closed()    # it is opened from Preferences, where its user is picked
        if self._library_to_convert(str(prefs.dir or ""), str(prefs.library_user or "")):
            return self._stay_closed()    # the conversion is offered once Qt is idle
        if (library_actions.index_unreadable(prefs.dir)
                and not self._repaired(prefs.dir, lambda: prefs.library_user)):
            return self._stay_closed()
        if library_actions.index_unreadable(prefs.dir, library_files.NODES):
            self._repaired(prefs.dir, lambda: prefs.library_user, library_files.NODES)    # declined: read-only
        library_actions.prepare(prefs)
        if not library_actions.index_present(prefs.dir):    # prepare could not set one up
            return self._stay_closed()
        older = library_settings.older_than_this_amaze(prefs.dir)
        why = self._bring_to_format(prefs) if older else ""
        if why:
            return self._stay_closed(messages.LIBRARY_NOT_UPDATED % why)
        why = self._open_models()    # after the conversion: it reads one form
        if why:
            return self._stay_closed(why)
        texstore.publish_env(prefs)    # $AMAZELIB is set to the library the models now use
        self._tidy()    # before any tile paints
        if older:
            self.pane.library_updated.emit()
        self._seed_curated_content()    # once per library, marker-guarded
        if prefs.note_library_opened(prefs.dir):
            prefs.save()    # the Library list, the most recently opened first
        if hou.isUIAvailable() and prefs.dir not in _FOLDERS_GIVEN_ICONS:    # once a session, off the UI thread
            _FOLDERS_GIVEN_ICONS.add(prefs.dir)
            workers.start(threading.Thread(target=_give_folder_icons, daemon=True, args=(prefs.dir,)))
        return True

    def reread_settings(self) -> bool:
        """Preferences applied: read the settings again, and open the library if it is another."""
        prefs = self.pane.prefs
        if background.works.busy() and self._settings_name_another():
            self.stop_imports()
        prefs.load()    # the debug log and the cache folder follow on Apply, where they change
        switched = prefs.dir != self.models_dir
        if switched:    # only a library the models do not hold yet gets a full re-read
            self.open_library()
        elif str(prefs.library_user or "") != self.models_user:    # the same library, another user
            self._user_switched()
        return switched

    def _settings_name_another(self) -> bool:
        """Whether settings.json names another library or user than the models use, `prefs` unread."""
        stored = type(self.pane.prefs)()
        stored.path = self.pane.prefs.path
        stored.load()
        return (stored.dir, str(stored.library_user or "")) != (self.models_dir, self.models_user)

    def _user_switched(self) -> None:
        """Each model showing one user's rows, stars or locations, reads them for the user now current."""
        self.models_user = str(self.pane.prefs.library_user or "")
        shown = list(self.models())
        for section in self.pane.sections.values():
            tiles = section.tile_models()[0]
            if tiles is not None and tiles not in shown:
                shown.append(tiles)
        for model in shown:
            changed = getattr(model, "user_changed", None)
            if changed is not None:
                changed()

    def _open_models(self) -> str:
        """The models' step of `open_library`: "" once they use `prefs.dir`, else the reason."""
        prefs = self.pane.prefs
        try:
            if getattr(self.pane, "material_model", None) is None:
                self.setup()    # with no library open there are no models to switch
            else:
                self.switch_all_models()
        except (OSError, ValueError, KeyError) as exc:    # an index that exists but cannot be opened
            debug.exception("library open", exc, dir=prefs.dir)
            return (library_actions.index_unopenable(prefs.dir)
                    or messages.LIBRARY_LIST_NOT_LOADED % exc)
        return ""

    def _stay_closed(self, why: str = "") -> bool:
        """False; an open library stays open, its folder and user put back, `why` shown."""
        prefs = self.pane.prefs
        switching = getattr(self.pane, "material_model", None) is not None
        if library_db.key_of(prefs) != library_db.key_of(
                types.SimpleNamespace(dir=self.models_dir or "")):
            library_db.release(prefs)    # read during the checks, never opened: released
        if switching:    # put back what Reload or Apply changed
            prefs.dir, prefs.library_user = self.models_dir, self.models_user
            prefs.save()
            debug.event("session", "previous library left open", dir=prefs.dir)
        if why:    # `debug.refuse` defers it: a modal in the pane's build draws black ▸r/modal-in-pane-build
            debug.refuse(debug.Damage(messages.LIBRARY_NOT_OPENED_SWITCHING % why if switching
                                      else messages.LIBRARY_NOT_OPENED % why))
        return False

    def _note_models_library(self) -> None:
        """Record the library and user the models now use, for closing Preferences and for a Cancel."""
        self.models_dir = self.pane.prefs.dir
        self.models_user = str(self.pane.prefs.library_user or "")

    def models(self) -> tuple:
        """Every library-backed model that exists now, from each section's `library_model_attrs`."""
        found = []
        for section in self.pane.sections.values():
            for attr in getattr(section, "library_model_attrs", ()):
                model = getattr(self.pane, attr, None)
                if model is not None and model not in found:
                    found.append(model)
        return tuple(found)

    def switch_all_models(self) -> None:
        """The models' step of `open_library`: the shared set re-pointed at `prefs.dir`, or joined."""
        pane = self.pane
        pane.library_switching.emit()    # a pending comment is saved to its own library first
        self.stop_imports()
        library_db.flush()    # pending saves are written to the library they were made in
        library_db.refresh()    # a switch reads every database as it is on disk now
        locations.forget()
        models = self.models()
        if not models:
            return
        pane.prefs.load()    # the switch's one read of the settings; every model takes this Prefs
        open_there = model_registry.registered(pane.prefs)
        if open_there is None or open_there is self.shared:    # else the set open there is joined
            for m in model_registry.sidebars_first(models):    # each resets itself; no layout pair around a reset
                m.preferences = pane.prefs    # a shared model may hold another pane's ▸p/one-model-set
                m.switch_model_data()
        self._switched(model_registry.rebind(pane.prefs, self.shared))    # the other panes follow first

    @debug.guarded("Library.follow_switch")
    def _follow_switch(self, preferences, shared) -> None:
        """Another pane switched the set this one shows: this pane's typing saved, then the same steps."""
        pane = self.pane
        if preferences is pane.prefs:
            return    # the pane that switched runs them in `switch_all_models`
        pane.library_switching.emit()
        pane.prefs.load()    # the library and user that pane's switch saved
        self._switched(shared)

    def _switched(self, shared) -> None:
        """The end of a switch in each pane on the set: `shared` shown, and the section shown again."""
        pane = self.pane
        if shared is not self.shared:
            self._join(shared)
        pane.library_switched.emit()
        self._note_models_library()
        debug.event("session", "library switched", dir=self.models_dir)
        pane.settings_applied()    # every switch read the settings again: a section they hide gives way
        section = pane.active_section()
        if section is not None:
            section.library_switched()

    def _join(self, shared) -> None:
        """Show `shared`, the set another pane has open on this library, through this pane's proxies."""
        pane = self.pane
        swapped = [(getattr(pane, attr), model) for attr, model in shared.models.items()]
        for attr, model in shared.models.items():
            setattr(pane, attr, model)
        for proxy in pane.findChildren(QtCore.QAbstractProxyModel):
            source = proxy.sourceModel()
            for old, new in swapped:
                if source is old:
                    proxy.setSourceModel(new)
        material_actions.connect(pane.material_model)
        for section in pane.sections.values():
            section.follow_models()
        pane.sidebar.watch_names()
        self._follow(shared)

    def _follow(self, shared) -> None:
        """Show and follow `shared`: a switch made in another pane, and Houdini's scene events."""
        self.shared = shared
        shared.moved.connect(self._follow_switch)
        shared.scene_changed.connect(self.pane.file_files_model.open_scene_changed)
        shared.scene_changed.connect(self.pane.scene_changed)

    @staticmethod
    def _bring_to_format(preferences, agreed: bool = False) -> str:
        """An older library's files in this Amaze's format, counted in the pop-up: "", or why not."""
        try:
            with helpers.batch_operation(messages.UPDATING_LIBRARY) as step:    # its Esc stops nothing here
                return library_settings.bring_to_format(preferences, agreed, step)
        except Exception as exc:                          # noqa: BLE001 - any failure: it stays closed
            debug.exception("library update", exc)
            return str(exc) or type(exc).__name__

    def _tidy(self) -> None:
        """The library's housekeeping, which never keeps the pane from opening."""
        try:
            library_actions.tidy(self.pane.prefs)
        except Exception as exc:                          # noqa: BLE001 - never blocks the pane
            debug.exception("library tidy", exc)

    def offer_update(self, folder: str) -> bool:
        """A newer Amaze updated `folder` while this pane shows it: the offer an open makes, or False."""
        return (self.serves(folder) and getattr(hou, "ui", None) is not None
                and self._library_too_new())

    def _library_too_new(self) -> bool:
        """Whether a newer Amaze updated the library; if so the update is offered once Qt is idle."""
        from amaze.core import library_policy
        found = library_actions.newer_version(self.pane.prefs)
        if not found:
            return False
        debug.event("session", "library is newer than this Amaze",
                    open=self.serves(self.pane.prefs.dir), found=found, known=library_policy.LIBRARY_VERSION)
        self._update_for = str(self.pane.prefs.dir)    # `_stay_closed` resets prefs
        self._when_idle(self._offer_amaze_update)
        return True

    def _library_to_convert(self, folder: str, user: str, new_user: str = "") -> bool:
        """A 2.0 library is not opened; converting it to 3.0 is offered once Qt is idle."""
        if not library_settings.needs_conversion(folder):
            return False
        debug.event("session", "library is 2.0 - not opened until converted", dir=folder)
        self._conversion_for = (folder, user, new_user)    # `_stay_closed` resets prefs
        self._when_idle(self._offer_conversion)
        return True

    def _offer_conversion(self) -> None:
        """Convert or Cancel, for the 2.0 library left closed: that one converted and opened."""
        folder, user, new_user = self._conversion_for
        ui = getattr(hou, "ui", None)
        if ui is None or ui.displayMessage(
                messages.LIBRARY_NEEDS_CONVERSION, buttons=messages.BUTTONS_CONVERT_LIBRARY,
                default_choice=1, close_choice=1, severity=hou.severityType.Warning,
                title=messages.TITLE_AMAZE) != 0:
            return
        offered = types.SimpleNamespace(dir=folder, library_user=user)
        if new_user:    # made only now: Convert is the first thing that writes to a 2.0 library
            user = offered.library_user = users.create(offered, new_user, library=folder)
            if not user:
                debug.event("library", "not converted - its new user was not made", dir=folder)
                return
        why = self._bring_to_format(offered, agreed=True)
        if why:
            ui.displayMessage(messages.LIBRARY_CONVERSION_FAILED % why, title=messages.TITLE_AMAZE,
                              severity=hou.severityType.Error)
            return
        prefs = self.pane.prefs
        self.stop_imports()
        prefs.dir, prefs.library_user = folder, user
        prefs.save()    # the open re-reads the settings
        self.open_library()
        self.pane.library_updated.emit()    # stamped here, so the open's own update finds no change

    def _offer_amaze_update(self) -> None:
        """Update Amaze or Cancel, for the library left closed or now read-only; headless, no dialog."""
        from amaze.dialogs import update_dialog
        ui = getattr(hou, "ui", None)
        if ui is None:
            return
        library_dir = self._update_for
        if ui.displayMessage(
                messages.LIBRARY_FORMAT_AHEAD_READ_ONLY if self.serves(library_dir)
                else messages.LIBRARY_NEEDS_NEWER_AMAZE % library_settings.version_label(
                    library_settings.library_formats(library_dir)),
                buttons=messages.BUTTONS_UPDATE_AMAZE, default_choice=0, close_choice=1,
                severity=hou.severityType.Warning, title=messages.TITLE_AMAZE) != 0:
            return
        update_dialog.check_and_install(library_dir, offer=False)    # Update Amaze was the offer

    def _seed_curated_content(self) -> None:
        """Add the shipped starters, on construction and on a switch. ▸archive/actions/library.py"""
        pane = self.pane
        library_actions.seed_starters(pane.code_model, pane.code_category_model,
                                      pane.gradient_model, pane.gradient_categories_model)

    def ensure_library_user(self) -> str:
        """After the first paint: this computer's user, or a prompt to open Preferences."""
        preferences = self.pane.prefs
        uid = users.current(preferences)
        if uid or not library_actions.index_present(preferences.dir):
            return uid or ""    # no library: the pane's empty state shows where to set one
        debug.event("users", "no user picked for this library", dir=preferences.dir)
        ui = getattr(hou, "ui", None)
        if ui is not None and ui.displayMessage(
                messages.NO_USER_PICKED, buttons=messages.BUTTONS_OPEN_PREFERENCES,
                default_choice=0, close_choice=1,
                title=messages.TITLE_AMAZE, severity=hou.severityType.Warning) == 0:
            self.pane.ui.show_prefs(page="Library")    # where a library is picked with its user
        return ""

    def open_folder(self) -> None:
        """Open the Library Folder in the system's file browser."""
        if not self.pane.material_model:
            rc_calls.warn(messages.NO_LIBRARY_OPEN)
            return
        hostos.open_path(self.pane.prefs.dir)

    def _start_save_timer(self) -> None:
        """This pane's save timer: a burst of changes is one save, written when it fires or at close."""
        if self._save_timer is not None:
            return
        timer = self._save_timer = QtCore.QTimer(self.pane)    # owned, so it is deleted with the pane ▸r/model-parent
        timer.setSingleShot(True)
        timer.setInterval(documents.SAVE_DELAY_MS)
        timer.timeout.connect(library_db.flush)
        schedule, offer = timer.start, self.offer_update
        library_db.set_scheduler(schedule)
        library_db.set_offer(offer)
        self.pane.destroyed.connect(functools.partial(_flush_saves_on_close, schedule, offer))
        app = QtCore.QCoreApplication.instance()
        if app is not None and not getattr(app, "_amaze_flush_at_quit", False):
            app.aboutToQuit.connect(library_db.flush)
            app.aboutToQuit.connect(texture_library.save_live_caches)    # pictures of a batch still running
            app._amaze_flush_at_quit = True

    def _grid_proxy(self, proxy, model) -> tuple:
        """`proxy` set up over `model` the one way grid proxies are, and its selection model."""
        proxy.setSourceModel(model)
        proxy.layoutChanged.connect(self.pane.grid_reordered)    # another pane may sort the model
        return proxy, QtCore.QItemSelectionModel(proxy, self.pane)

    def _sidebar_proxy(self, model):
        """A sidebar proxy over `model`: never sorted, as the stored order is the sidebar's."""
        proxy = category.CategoriesSidebarProxy(self.pane)
        proxy.setSourceModel(model)
        proxy.set_hide_empty(self.pane.prefs.hide_empty_categories)
        proxy.rowsRemoved.connect(self.pane.sidebar.rows_hidden)    # owned by the pane, as the sidebar is
        return proxy

    def setup(self) -> None:
        """Build the models, this pane's proxies and selections, and the sections; show the first."""
        pane = self.pane
        self._start_save_timer()
        shared = model_registry.shared(pane.prefs)
        for attr, model in shared.models.items():
            setattr(pane, attr, model)    # shared with every pane on this library; the proxies below are this pane's
        pane.file_files_model = file_library.FileFiles(pane.prefs, pane)    # the folder it lists is this pane's
        files_actions.connect(pane.file_files_model, os_icon=pane.ui.os_file_icon)
        pane.destroyed.connect(functools.partial(_stop_imports_on_close, id(pane)))
        pane.destroyed.connect(functools.partial(_stop_conversions_on_close, pane.file_files_model))
        if shared.scene_watch is None:    # one callback per set, however many panes show it
            shared.watch_scene(files_actions.watch_scene(pane.file_folders_model,
                                                         shared.scene_changed.emit),
                               files_actions.unwatch_scene)
        self._follow(shared)
        material_actions.connect(pane.material_model)
        gradient_library.ramp_lookup = color_section.GradientSection.ramp_lookup    # every palette tile
        self._note_models_library()

        pane.category_sorted_model = self._sidebar_proxy(pane.category_model)
        pane.material_sorted_model, pane.material_selection_model = self._grid_proxy(
            multifilterproxy_model.MultiFilterProxyModel(pane), pane.material_model)
        pane.file_sorted_model, pane.file_selection_model = self._grid_proxy(
            texture_library.TextureFilterProxyModel(pane), pane.file_files_model)
        pane.file_files_model.progress_changed.connect(pane._on_file_folder_progress)
        pane.gradient_category_sorted_model = self._sidebar_proxy(pane.gradient_categories_model)
        pane.gradient_sorted_model, pane.gradient_selection_model = self._grid_proxy(
            gradient_library.GradientFilterProxyModel(pane), pane.gradient_model)
        pane.cop_category_sorted_model = self._sidebar_proxy(pane.cop_category_model)
        pane.cop_sorted_model, pane.cop_selection_model = self._grid_proxy(
            multifilterproxy_model.MultiFilterProxyModel(pane), pane.cop_model)
        pane.code_category_sorted_model = self._sidebar_proxy(pane.code_category_model)
        pane.code_sorted_model, pane.code_selection_model = self._grid_proxy(
            multifilterproxy_model.MultiFilterProxyModel(pane), pane.code_model)

        pane.matx_online_model = matx_library.MatxOnlineLibrary(    # the online MaterialX browser, with MaterialLibrary's role numbers
            pane, preferences=pane.prefs)    # this pane's own, so Qt deletes it with the pane
        pane.destroyed.connect(functools.partial(_stop_online_on_close, pane.matx_online_model))
        pane.matx_sorted_model, pane.matx_selection_model = self._grid_proxy(
            multifilterproxy_model.MultiFilterProxyModel(pane), pane.matx_online_model)
        pane.matx_source_model = matx_library.MatxSidebarModel(pane.matx_online_model, pane)
        pane.matx_online_model.progress_changed.connect(    # preview downloads update the same bar as texture/geo thumbs
            pane._on_online_preview_progress
        )
        pane.matx_online_model.sources_changed.connect(pane.online_sources_changed)
        pane.online_mode = False
        pane.online_source = None
        pane.online_context = online_section.OnlineContext(pane)
        pane.sections = sections.build_sections(pane)    # one object per tab; shared handlers dispatch through active_section()
        pane.models_built.emit()    # the host's delegates exist before the first section binds them

        pane.current_section = next(    # the first enabled section, else the first
            (k for k, _ in pane.ALL_SECTIONS if k in pane.prefs.enabled_sections),
            pane.ALL_SECTIONS[0][0],
        )
        pane.show_context(pane.sections[pane.current_section])    # the path a tab click takes
        pane.library_shown.emit()
        pane.sidebar.watch_names()
        pane.online_changed.emit()    # the online models exist from here on
