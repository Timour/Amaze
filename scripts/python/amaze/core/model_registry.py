"""One set of source models per library per process; proxies are per panel. ▸p/one-model-set"""

from __future__ import annotations

import functools

from PySide6 import QtCore

from amaze.core import (captures, category, code_library, cop_library, debug, file_library,
                        gradient_library, library, library_db, library_files, locations,
                        sidebar_model)
from amaze.helpers import hostos

SOURCE_MODELS = (    # attribute on the pane engine -> the class that builds it, each taking `preferences` alone
    ("category_model", category.Categories),
    ("material_model", library.MaterialLibrary),
    ("file_folders_model", file_library.FileFolders),
    ("gradient_model", gradient_library.GradientLibrary),
    ("gradient_categories_model", gradient_library.GradientCategories),
    ("cop_model", cop_library.CopLibrary),
    ("cop_category_model", cop_library.CopCategories),
    ("code_model", code_library.CodeLibrary),
    ("code_category_model", code_library.CodeCategories),
)


class SharedModels(QtCore.QObject):
    """One library's source models, which every pane on it shows, and what those panes follow."""

    moved = QtCore.Signal(object, object)    # (the switching pane's Prefs, the set its panes use now)
    scene_changed = QtCore.Signal()    # Houdini saved, opened or cleared a scene: each File grid follows

    def __init__(self, preferences) -> None:
        super().__init__()    # parentless, as the models are ▸r/model-parent
        self.models = {attr: cls(preferences) for attr, cls in SOURCE_MODELS}
        for categories in self.models.values():
            if isinstance(categories, category.Categories):    # each counts the rows of its database's grid
                categories.count_rows_of(next(
                    model for model in self.models.values() if isinstance(model, library.AssetLibrary)
                    and model.DB_FILENAME == categories.DB_FILENAME))
        self.scene_watch = None    # the one Houdini scene callback of this set, from its first pane
        self._unwatch = None
        self._panes = set()    # the id of each pane that shows this set

    def shown_by(self, pane) -> None:
        """`pane` shows this set from now on, until it is destroyed or shows another set."""
        if id(pane) not in self._panes:
            self._panes.add(id(pane))
            pane.destroyed.connect(functools.partial(self._left, id(pane)))

    def left_by(self, pane) -> None:
        """`pane` shows another set now."""
        self._left(id(pane))

    def _left(self, pane_id: int, *_destroyed) -> None:
        self._panes.discard(pane_id)

    def panes(self) -> int:
        """How many panes show this set."""
        return len(self._panes)

    def watch_scene(self, callback, remove) -> None:
        """Keep `callback`, the set's scene callback; `remove(callback)` runs when the set is released."""
        self.scene_watch, self._unwatch = callback, remove

    def unwatch_scene(self) -> None:
        """Remove the scene callback; the models stay usable by whoever still holds them."""
        watch, self.scene_watch = self.scene_watch, None
        if watch is not None:
            self._unwatch(watch)


_models: dict = globals().get("_models", {})    # library key -> SharedModels; survives the panel's module reload ▸r/module-reload


def shared(preferences) -> SharedModels:
    """The set for this library - built once, then handed to every panel."""
    key = library_db.key_of(preferences)
    library_db.library_for(preferences)    # stores the Prefs each database reads its user name from
    library_db.use(preferences)
    found = _models.get(key)
    if found is None:
        found = _models[key] = SharedModels(preferences)
    else:
        for model in found.models.values():
            model.preferences = preferences    # the panel that built these may be closed; use the caller's Prefs
    return found


def registered(preferences):
    """The set open on the library `preferences` names, or None."""
    return _models.get(library_db.key_of(preferences))


def rebind(preferences, moving: SharedModels) -> SharedModels:
    """`moving` reads `preferences.dir` now: re-keyed, or joined to the set open there."""
    key = library_db.key_of(preferences)
    library_db.use(preferences)
    for old in [held for held, found in _models.items() if found is moving and held != key]:
        del _models[old]
        library_db.unuse(old)    # no model uses the old key any more
    target = _models.setdefault(key, moving)    # a set open there stays: one set per library
    moving.moved.emit(preferences, target)    # every pane on `moving` follows
    if target is not moving:    # its panes have left it; a pane's own disconnects still hold its models
        moving.unwatch_scene()
    return target


def sidebars_first(models) -> list:
    """`models` with the sidebar models first: a grid's signal handler may read one."""
    return sorted(models, key=lambda model: not isinstance(model, sidebar_model.SidebarModel))


def apply_merged(preferences, name: str, also=None) -> list:
    """Run `apply_refresh` on each model of this library on database `name`; return those that changed."""
    sharing = [] if also is None else [also]
    found = _models.get(library_db.key_of(preferences))
    for model in (found.models if found is not None else {}).values():
        if getattr(model, "DB_FILENAME", None) == name and not any(
                model is held for held in sharing):
            sharing.append(model)
    moved = []
    for model in sidebars_first(sharing):
        apply_refresh = getattr(model, "apply_refresh", None)
        if apply_refresh is None:
            continue
        try:
            if apply_refresh():
                moved.append(model)
        except Exception as exc:                             # noqa: BLE001
            debug.event("database", "model refresh failed", model=type(model).__name__,
                        store=name, error=str(exc))
    reread = library_db.document(preferences, name).take_reread()
    for model in sharing:
        if isinstance(model, library.AssetLibrary):
            model.stored_reread(reread)
    if name == library_files.FILES:    # the File grids are the panes' own: the relay reaches each
        for roles, keys in file_library.FileFiles.reread_roles(reread).items():
            captures.signal_tiles_changed([hostos.expand_storage_path(key) for key in keys], roles)
    return moved


def refresh_all(preferences=None) -> list:
    """Read other sessions' saves into every database and model; return what changed. ▸r/peer-read"""
    moved = []
    for key, changed in library_db.refresh(preferences).items():
        held = library_db.preferences_of(key)
        found = _models.get(key)
        models = found.models if found is not None else {}
        for name in changed:
            moved.append(name)
            if name == library_files.FILES:
                locations.touch()    # Files keys and records are recomputed on next use
            if held is None:
                continue
            if name == library_files.FILES:
                locations.fold_duplicate_ids(held)
            refreshed = apply_merged(held, name)
            moved.extend(attr for attr, model in models.items()
                         if any(model is one for one in refreshed))
    return moved


def _after_save(key: str, name: str) -> None:
    """After a save merged another session's changes, refresh every model on that database."""
    held = library_db.preferences_of(key)
    if name == library_files.FILES:
        locations.touch()    # as in `refresh_all`: a merge may have changed the location ids
        if held is not None:
            locations.fold_duplicate_ids(held)
    if held is not None and key in _models:
        apply_merged(held, name)


library_db.on_saved(_after_save)


def release(preferences=None) -> None:
    """Drop the cached sets and databases - a library switch onto a different tree, or a test."""
    if preferences is None:
        dropped = list(_models.values())
        _models.clear()
    else:
        dropped = [found for found in (_models.pop(library_db.key_of(preferences), None),) if found]
    for found in dropped:
        found.unwatch_scene()
    library_db.release(preferences)
