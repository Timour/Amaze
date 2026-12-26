"""What the grid does to library assets: favourite, delete, render, convert, edit, export."""

from PySide6 import QtCore
import hou

from amaze import conversion, messages
from amaze.actions import materials as material_actions
from amaze.core import captures, debug, grid_columns, guard, library_db, material, tile_icons, versions
from amaze.helpers import wording
from amaze.pane import asks
from amaze.render import material_usd
from amaze.utils import rc_calls


def rows_of(model, tile_keys) -> list:
    """The rows that hold `tile_keys` now: a prompt or a save can move rows, never a tile key."""
    return [row for row in range(model.rowCount()) if model.tile_key(row) in tile_keys]


class Assets:
    """The grid selection's library work; the pane holds it as `assets`."""

    def __init__(self, pane) -> None:
        self.pane = pane

    def toggle_favourite(self, indexes, icon: str = "") -> None:
        """Toggle the favourite on the grid's selection, or give it `icon`, via the section."""
        context = self.pane.active_section()
        if context is None:
            return
        context.toggle_favourite(list(indexes), icon)

    def click_badge(self, handler: str, index, payload=None) -> None:
        """A tile badge's click: the section's `handler` on the grid selection if the tile is in it."""
        context = self.pane.active_section()
        if context is None or not hasattr(context, handler):
            return
        rows = context.grid_selection()
        getattr(context, handler)(rows if index in rows else [index], index, payload)

    def update_preview(self, indexes) -> None:
        """Re-render the grid selection's thumbnails, through the active context."""
        context = self.pane.active_section()
        if context is None:
            return
        context.update_preview(list(indexes))

    def delete(self, indexes) -> None:
        """Delete the grid selection after the context's prompt; not where `deletes_rows` is off."""
        context = self.pane.active_section()
        if context is None or not context.deletes_rows:
            return
        proxy = getattr(self.pane, context.proxy_attr, None) if context.proxy_attr else None
        sources = [proxy.mapToSource(index) if proxy is not None else index for index in indexes]
        sources = [source for source in sources if source.isValid()]
        if not sources:
            return
        model = sources[0].model()
        tile_keys = {model.tile_key(source.row()) for source in sources}    # tile keys, never rows
        name = sources[0].data(QtCore.Qt.ItemDataRole.DisplayRole) or ""    # for a prompt that quotes it
        ui = getattr(hou, "ui", None)
        if ui is None or ui.displayMessage(
            context.delete_prompt(len(tile_keys), name),
            buttons=messages.BUTTONS_DELETE,
            default_choice=1, close_choice=1,
            title=messages.TITLE_AMAZE, severity=hou.severityType.Warning,
        ) != 0:
            return
        context.delete_rows([model.index(row, 0) for row in rows_of(model, tile_keys)])

    def convert_selected(self, target: str) -> None:
        """`Convert to`: a converted copy of each selected material with a route to `target`."""
        pane = self.pane
        if not pane.material_model or target not in conversion.targets(conversion.MATERIAL):
            return
        indexes = grid_columns.selected_rows(pane.material_selection_model)
        if not indexes:
            return
        model = pane.material_model
        ids = [model.tile_key(pane.material_sorted_model.mapToSource(index).row())
               for index in indexes]    # by ID, with no layout pair: each converted copy inserts and saves
        before = {str(mat.mat_id) for mat in model.assets}    # the converted copies are the rows added after this
        done = material_actions.convert_rows(model, ids, target)
        self.render_new_thumbnails({str(mat.mat_id) for mat in model.assets} - before)
        if done is None:
            return
        message, details, complete = done
        if complete:    # every copy converted whole: the status line, as the node menu does
            debug.status(message)
            return
        rc_calls.warn(message, details)    # refused saves and image sequences are lines in it

    def render_new_thumbnails(self, saved) -> None:
        """ONE render batch for the materials whose ids are in `saved` and that have no thumbnail yet."""
        model = self.pane.material_model
        if not model.preferences.render_on_import:    # the setting each save checked when it rendered alone
            return
        rows = []
        for row, mat in enumerate(model.assets):
            if str(mat.mat_id) not in saved:
                continue
            path = tile_icons.tile_read_path(model.preferences, str(mat.mat_id), model.DB_FILENAME)
            if path and not captures.exists(path):    # a hosted image is already the thumbnail
                rows.append(row)
        said = material_actions.render_thumbnails(model, rows)    # one husk per renderer ▸r/husk-startup
        if said:
            rc_calls.warn(said)

    def open_versions(self, index, proxy, model) -> None:
        """The Versions dialog over `model`'s row at `index`: Select makes the picked one active."""
        row = proxy.mapToSource(index).row()    # `index` is the proxy's
        if not 0 <= row < len(model.assets):    # -1 would index the LAST asset ▸r/model-contracts
            return
        mat_id, name = str(model.assets[row].mat_id), model.assets[row].name
        listed, active = model.version_list(mat_id)
        if len(listed) < 2:
            return

        def chosen(picked):
            if model.find_asset_row_by_id(mat_id) < 0:    # deleted while the window was open
                return None
            if isinstance(picked, dict):    # Delete in the QML window: the question to show next
                return self.delete_version(model, mat_id, int(picked["delete"]))
            if picked is not None:    # the model skips a version the material holds already
                self.select_version(model, mat_id, picked)
            return None

        self.pane.ui.open_versions(name, listed, active, chosen)

    def select_version(self, model, mat_id: str, number: int) -> None:
        """Version `number` put on `mat_id`; a refused switch says so on the status line itself."""
        model.switch_version(mat_id, number, material_usd.staged_for_version)

    def delete_version(self, model, mat_id: str, number: int) -> dict:
        """`mat_id`'s version `number` deleted once the question is answered Delete; those left."""
        listed = model.version_list(mat_id)[0]
        entry = next((entry for entry in listed if int(entry.get("n", 0)) == number), None)
        if entry is not None and hou.ui.displayMessage(
                messages.VERSION_DELETE_CONFIRM % versions.version_label(entry),
                help=messages.HELP_DELETE_VERSION % guard.TRASH_DAYS,
                buttons=messages.BUTTONS_DELETE, default_choice=1, close_choice=1,
                title=messages.TITLE_AMAZE, severity=hou.severityType.Warning) == 0:
            if not model.delete_version(mat_id, number, material_usd.staged_for_version):
                rc_calls.warn(messages.VERSION_NOT_DELETED % versions.version_label(entry))
        listed, active = model.version_list(mat_id)
        return {"listed": listed, "active": active}

    def edit_tile_icon(self, model, proxy, proxy_indexes, categories=(), offers_import_as: bool = False,
                       noun: str = "material", import_tip: str = "") -> None:
        """Customize on any tile: one handler for every section, applied to the WHOLE selection."""
        if model is None or not proxy_indexes:
            return
        tile_keys = []    # tile keys, never rows: rows can change while the dialog is open
        rows = []
        for proxy_index in proxy_indexes:
            source = proxy.mapToSource(proxy_index) if proxy is not None \
                else proxy_index
            if not source.isValid() or source.row() in rows:
                continue
            key = model.tile_key(source.row())
            if key:
                rows.append(source.row())
                tile_keys.append(key)
        if not tile_keys:
            return
        single = len(rows) == 1    # Name only where the model renames, disabled on a multi-selection
        tile_name = None
        if "name" in model.TILE_FIELDS:
            tile_name = model.tile_name(rows[0]) if single else ""
        tile_tags = None    # no field without tags; a multi-selection opens empty
        if "tags" in model.TILE_FIELDS:
            tile_tags = model.tile_tags(rows[0]) if single else ""
        offered = None    # no field at all where the model cannot hold a category
        tile_category = ""
        if "category" in model.TILE_FIELDS:
            offered = list(categories)    # the OWNING section's list, passed in by its menu
            shared = {model.tile_category(row) for row in rows}
            tile_category = shared.pop() if len(shared) == 1 else ""    # mixed: the field starts empty

        def import_as_of(rows) -> str:
            """The Import As `rows` share, "" when they differ."""
            shared = {model.tile_import_as(row) for row in rows}
            return shared.pop() if len(shared) == 1 else ""
        import_as = import_as_of(rows) if offers_import_as else None    # None: no row
        question = asks.CustomizeQuestion(
            icon=model.tile_icon(rows[0]),
            stroke=tile_icons.stroke_for(self.pane.prefs),
            tile_name=tile_name,
            tile_name_enabled=single,
            tile_tags=tile_tags,
            categories=offered,
            tile_category=tile_category,
            face=tile_icons.face_for(model, rows[0]),
            faces={face: model.shown_picture(rows[0], face) for face in ("image", "generic")},
            can_preview=any(model.can_preview(row) for row in rows),
            import_as=import_as,
            import_tip=import_tip,
        )

        def apply(answer, tile_keys=frozenset(tile_keys)):
            """The answer as written, Import As as the tiles hold it now; False when refused."""
            if model.TILE_FIELDS and not model.edit_tiles(
                    tile_keys, answer.name, answer.tags, answer.category, answer.import_as):
                return False    # refused, and the user told: the icon is not written either
            kept = [why for why in (model.why_no_usd(row) for row in rows_of(model, tile_keys)
                                    if model.tile_import_as(row) != material.REFERENCE) if why
                    ] if answer.import_as == material.REFERENCE else []
            if kept:
                debug.refuse(messages.IMPORT_AS_KEPT_COPY % (
                    wording.count(len(kept), noun), "; ".join(dict.fromkeys(kept))))
            rows = rows_of(model, tile_keys)    # after that save: rows move
            if rows and answer.spec is not None \
                    and not self.apply_icon_spec(model, rows, answer.spec):
                return False    # an icon refused, and the user told: the next commit writes it
            return answer if answer.import_as is None else answer._replace(import_as=import_as_of(rows))

        self.pane.ui.open_customize(question, apply)

    def apply_icon_spec(self, model, rows, spec) -> bool:
        """One icon-store write for the selection's new icons; False, shown once, when one failed."""
        failed = model.set_tile_icons(rows, spec)    # one icon-store write for the whole selection
        model.commit_tile_icons(rows)    # once per selection, never per row
        if failed and library_db.guard_of(model.preferences).newer:
            debug.refuse(messages.LIBRARY_FORMAT_AHEAD_READ_ONLY)
        elif failed:
            rc_calls.warn(messages.TILE_ICON_SAVE_FAILED % wording.count(failed, "tile icon"))
        return not failed

    def exportable_selection(self) -> tuple:
        """(the shown context, its grid selection) when that selection can be exported."""
        section = self.pane.active_section()
        if section is None or not section.exports_selection:
            return section, []
        return section, section.grid_selection()

    def exportable_category(self):
        """The shown context when its sidebar holds categories and at most one row is selected, else None."""
        section = self.pane.active_section()
        if section is None or not section.exports_categories or len(section.sidebar_selection()) > 1:
            return None
        return section

    def export_package(self) -> None:
        """View ▸ Export Asset: the shown grid's selected tiles are exported as one `.amazepkg`."""
        section, indexes = self.exportable_selection()
        if indexes:
            section.export_selection(indexes)

    def export_category(self) -> None:
        """View ▸ Export Category: the sidebar's selected category, or the whole section on All."""
        section = self.exportable_category()
        if section is not None:
            section.export_category(section.selected_category())
