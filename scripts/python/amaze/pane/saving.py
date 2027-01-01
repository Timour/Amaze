"""Saving into the library: scene nodes through the Save dialog, new versions, snippets, galleries."""

import contextlib
import os

from PySide6 import QtCore
import hou

from amaze import branding, messages
from amaze.actions import materials as material_actions
from amaze.core import debug, renderers
from amaze.helpers import helpers
from amaze.pane import asks
from amaze import sections
from amaze.render import nodes as nodes_mod
from amaze.utils import rc_calls


class Saving:
    """Everything that adds to or overwrites the library; the pane holds it as `saving`."""

    def __init__(self, pane) -> None:
        self.pane = pane

    def save_from_node(self, node: hou.Node | None = None,
                       prefer: str = "", nodes=None) -> None:
        """THE function scene nodes are saved through: a right-click's `node`, a drop's `nodes`."""
        if nodes is None:    # a right-click: the selection of the node's own network, else the node alone
            node = node or next(iter(hou.selectedNodes()), None)    # ▸p/save-section-row
            nodes = helpers.chosen_with(node) if node is not None else []
            items = [node] if node is None or not node.isSelected() else [    # boxes and notes too
                item for item in hou.selectedItems() if item.parent() == node.parent()]
        else:    # a drop: what was dropped, the selection left as it is
            node, items = nodes[0], list(nodes)
        if node is None:
            rc_calls.warn(messages.NO_NODE_TO_SAVE)
            return
        keys = self._save_targets(nodes)
        debug.event("save", "save_from_node", node=node.path(), offered=keys,
                    prefer=prefer)
        if not keys:
            rc_calls.warn(messages.NODE_CANNOT_BE_SAVED % node.name())
            return
        key = sections.save_guess(keys, nodes, prefer)
        if key == "material":
            self.save_asset(nodes, node, items)    # the already-in-the-library prompt comes first
            return
        self._save_new(nodes, key, node, items)

    def _save_targets(self, nodes: list) -> list:
        """The keys of the sections, in tab order, that can save these nodes."""
        pane = self.pane
        able = [key for key, _ in pane.ALL_SECTIONS
                if key in pane.sections
                and getattr(pane, getattr(pane.sections[key], "model_attr", ""),
                            None) is not None
                and pane.sections[key].can_save(nodes)]
        shown = [key for key in able if key in pane.prefs.enabled_sections]
        return shown or able    # a hidden tab is still a place to save

    def _save_new(self, nodes: list, key: str, node: hou.Node, items: list) -> None:
        """D09 for these nodes, opened on section `key`, then that section's save of them."""
        from amaze.helpers import helpers
        pane = self.pane
        name = node.name()    # read now: the node may be gone at OK
        keys = self._save_targets(nodes) or [key]
        cats, current = pane.sections[key].save_categories()
        one = nodes[0] if len(nodes) == 1 else None
        code_parm = helpers.find_code_parm(one) if one is not None else None
        question = asks.SaveQuestion(
            categories=cats, current=current, name=one.name() if one is not None else "",
            name_enabled=one is not None,
            sections=[(k, pane.sections[k].label) for k in keys],
            section=key,
            categories_for=lambda k: pane.sections[k].save_categories(),
            language=(helpers.code_parm_language(code_parm)
                      if code_parm is not None else ""),
            language_sections=[k for k in keys
                               if pane.sections[k].takes_language])

        def saved(answer):
            chosen = (answer.section if answer is not None else "") or key
            debug.event(
                "save", "save dialog closed",
                accepted=answer is not None, section=chosen,
                category=answer.categories if answer is not None else "", preselected=current,
            )
            if answer is not None:
                self._commit(pane.sections[chosen], answer, nodes, node, items, name)

        pane.ui.open_save(question, saved)

    @staticmethod
    def _commit(section, answer, nodes, node, items, name: str) -> None:
        """`section`'s save of the nodes its window opened with, once they can still be saved."""
        try:
            savable = section.can_save(nodes)
        except hou.Error:    # hou.ObjectWasDeleted: a node deleted while the window was open
            savable = False
        if not savable:
            debug.refuse(messages.SAVED_NODE_GONE % name)    # ▸p/refuse-vs-alert
            return
        section.commit_save(nodes, node, answer, items)

    def save_asset(self, nodes: list, node: hou.Node, items: list) -> None:
        """Save `nodes` as materials; ones in the library get one save-over or new prompt."""
        from amaze.core import library_settings
        model = self.pane.material_model
        ui = getattr(hou, "ui", None)
        sel = list(nodes)
        debug.event("save", "save_asset entry", selected=len(sel))
        if not sel:
            rc_calls.warn(messages.NO_MATERIAL_SELECTED)
            return
        if not model:
            rc_calls.warn(messages.NO_LIBRARY_CONFIGURED_2)
            return
        if material_actions.found_newer(model):    # neither a save over nor a new material is taken
            return
        existing = []    # (asset id, node) per node in the library: ONE choice for all; ids, as saves move rows
        new_nodes = []
        for node in sel:
            row = self._find_existing_asset_row(node)
            if row >= 0:
                existing.append((model.tile_key(row), node))
            else:
                new_nodes.append(node)
        debug.event("save", "overwrite check",
                    existing=len(existing), new=len(new_nodes))
        if existing:
            if len(sel) == 1:
                name = model.data(
                    model.index(model.find_asset_row_by_id(existing[0][0]), 0),
                    QtCore.Qt.ItemDataRole.DisplayRole,
                )
                message = messages.MATERIAL_ALREADY_IN_LIBRARY % name
            else:
                message = messages.MATERIALS_ALREADY_IN_LIBRARY % (len(existing), len(sel))
            if not library_settings.policy_readable(model.preferences):
                message += messages.LIBRARY_UNREADABLE_SAVES_NEW
                buttons = messages.BUTTONS_SAVE_NEW    # no save-over, an option that would always fail
                cancel_at, overwrite_at = 1, -1
            elif library_settings.allow_overwrite(model.preferences):    # the UI calls it Versions
                buttons = messages.BUTTONS_SAVE_VERSION_OR_NEW
                cancel_at, overwrite_at = 2, 0
            else:
                message += messages.VERSIONS_OFF_KEEPS_NONE
                buttons = messages.BUTTONS_OVERWRITE_OR_NEW    # Versions off: saved over, no version kept
                cancel_at, overwrite_at = 2, 0
            choice = ui.displayMessage(
                message,
                buttons=buttons,
                default_choice=0,
                close_choice=cancel_at,
                title=messages.TITLE_SAVE_TO % branding.APP_NAME, severity=hou.severityType.Message,
            ) if ui is not None else cancel_at    # no UI to prompt, so the result is the close_choice - Cancel
            if choice == cancel_at:
                return
            if choice == overwrite_at:
                self._update_existing_assets(existing)
                if new_nodes:    # the window opens with what is left: no node that was saved over
                    left = [item for item in items if not any(item == done for _, done in existing)]
                    self.save_new_materials(new_nodes, node if node in new_nodes else new_nodes[0], left)
                return
        self.save_new_materials(sel, node, items)    # Save as New falls through to here with the FULL selection

    def _find_existing_asset_row(self, node: hou.Node) -> int:
        """The source row of the material this node came from, by its stored id alone; or -1."""
        mat_id = node.userData("assetlib_id")
        return self.pane.material_model.find_asset_row_by_id(mat_id) if mat_id else -1

    def _update_existing_assets(self, existing: list) -> None:
        """Save over each (id, node); failures are shown once, after the batch."""
        if not nodes_mod.ocio_set():    # every material would fail the same way, so it is shown once
            rc_calls.warn(messages.OCIO_NOT_SET)
            return
        model = self.pane.material_model

        def name_of(mat_id, node) -> str:
            """The library's name of the material, else the node's."""
            row = model.find_asset_row_by_id(mat_id)
            return model.assets[row].name if row >= 0 else node.name()    # read first: a save can remove the row
        no_version = []    # one sentence per material saved whose new version was not written

        def update(mat_id, node):
            saved = self._update_existing_asset(mat_id, node)
            if saved and saved.no_version:
                no_version.append(saved.no_version)
            return saved
        refused, _silent, told = self.save_batch(    # a save that did not complete showed its own message
            messages.UPDATING_MATERIALS, existing, update, material_actions.UpdateRefused, name_of)
        lines = [messages.MATERIAL_NOT_UPDATED_LINE % (name, reason) for name, reason in refused]
        if len(refused) == 1:    # once the progress window is gone
            self.tell_batch(messages.MATERIAL_NOT_UPDATED % (refused[0][0], refused[0][1]), no_version, told)
        elif refused:
            self.tell_batch(messages.MATERIALS_NOT_UPDATED, lines + no_version, told)
        else:
            self.tell_batch("\n\n".join(no_version), [], told)

    @staticmethod
    def tell_batch(failed: str, lines: list, told: list) -> None:
        """A batch's one closing window: `failed` over `lines` and what its saves tell, or those alone."""
        if failed:
            rc_calls.warn(failed, "\n".join(lines + told) or None)
        elif told:
            debug.alert("\n\n".join(told), key="\n".join(told))    # the same ones once a session

    @staticmethod
    def save_batch(title: str, steps, save, refusal, name_of=None) -> tuple:
        """`save(key, node)` per (key, node) in one progress window: (refused, incomplete, told)."""
        total, done, refused, incomplete, told = len(steps), 0, [], [], []
        try:
            with helpers.batch_operation(title) as step:
                for key, node in steps:
                    step(done, total, node.name())
                    name = name_of(key, node) if name_of is not None else node.name()    # before the save
                    try:
                        saved = save(key, node)
                        if not saved:    # falsy: a save that did not complete and told why itself
                            incomplete.append(name)
                        elif saved.told:
                            told.append(saved.told)
                    except hou.OperationInterrupted:
                        raise
                    except refusal as refused_save:
                        refused.append((name, str(refused_save)))
                    except Exception as exc:                        # noqa: BLE001 - an error becomes that material's line
                        debug.exception("save", exc, node=node.path())
                        refused.append((name, str(exc)))
                    done += 1
        except hou.OperationInterrupted:
            debug.status(messages.SAVE_STOPPED % (done, total))
        return refused, incomplete, told

    def _update_existing_asset(self, mat_id: str, node: hou.Node) -> str:
        """Overwrite asset `mat_id`'s files from the scene node: its renderer, "" when not saved."""
        model = self.pane.material_model
        renderer = material_actions.update_asset_content(    # NO layout pair: it saves, which merges rows from disk
            model, model.find_asset_row_by_id(mat_id), node)
        if not renderer:    # the save failed and showed its own message
            return ""
        model.row_changed(model.find_asset_row_by_id(mat_id))    # renderer and date changed IN PLACE
        self.enable_renderer_on_add(renderer)
        self.pane.prefs.save()
        self.pane.refresh_filter()
        return renderer

    def save_new_materials(self, sel: list[hou.Node], node: hou.Node, items: list) -> None:
        """The new-material save: D09 opened on Material, any section still choosable."""
        pane = self.pane
        if not pane.material_model or not pane.category_model or not sel:
            return
        self._save_new(sel, "material", node, items)

    def enable_renderer_on_add(self, renderer: str) -> None:
        """Switch a renderer on when its first material is saved, so the save shows in its own tab."""
        found = renderers.get(renderer)
        if found is not None:
            setattr(self.pane.prefs, found.switch, True)
        self.pane.prefs.save()

    def _current_code_category(self) -> str:
        """The sidebar's category while Code shows, "" for All; the code dialog's default."""
        if self.pane.current_section != "code":
            return ""
        return self.pane.sidebar.selected_category_name()

    def new_code_snippet(self) -> None:
        """New File: the code editor, empty; its first Apply adds the snippet."""
        pane = self.pane
        if not pane.code_model:
            rc_calls.warn(messages.NO_LIBRARY_CONFIGURED_2)
            return
        question = asks.CodeQuestion(
            categories=self.pane.code_category_model.choices(), name="", language="VEX",
            category=self._current_code_category(), code="", versions_on=False)    # no versions
        pane.sections["code"].run_code_editor(question, "")    # the first Apply adds the snippet

    def import_save(self, made=None):
        """The save an import calls with its category's NAME; each category it makes goes in `made`."""
        pane = self.pane

        def save(node, name, *args, **kwargs):
            listed = pane.category_model
            if made is not None and not listed.key_of(name):
                made.append((listed, name))
            key = listed.check_add_category(name)    # before the row, which names it
            return material_actions.add_asset(pane.material_model, node, key, *args, **kwargs)
        return save

    @contextlib.contextmanager
    def importing(self):
        """`import_save` for one import; a category it made that no material is in goes at the end."""
        from amaze.core import packages
        made = []
        try:
            yield self.import_save(made)
        finally:
            packages.drop_unused_categories({"material": self.pane.material_model}, made)

    def _pick_import(self, title: str, pattern: str, **how) -> str:
        """What Houdini's file dialog gives to import, "" for Cancel; without a library it says so."""
        ui = getattr(hou, "ui", None)
        if not self.pane.material_model:
            rc_calls.warn(messages.NO_LIBRARY_CONFIGURED)
            return ""
        picked = ui.selectFile(
            title=title, file_type=hou.fileType.Any, pattern=pattern,
            chooser_mode=hou.fileChooserMode.Read, **how) if ui is not None else ""
        return hou.text.expandString((picked or "").strip())

    def import_materialx(self) -> None:
        """Each material of the picked .mtlx files saved as one, in the category Material shows."""
        pane = self.pane
        picked = self._pick_import(messages.TITLE_IMPORT_MATERIALX, "*.mtlx", multiple_select=True)
        paths = [path.strip() for path in picked.split(";") if path.strip()]    # as Houdini joins several
        if paths:
            pane.online_import.import_files(
                paths, pane.category_model.name_of(pane.sections["material"].sidebar_category()))

    def import_galleries(self) -> None:
        """Every material preset in a .gal file saved as a material; ONE render batch after it."""
        from amaze.core import gallery_import
        picked = self._pick_import(    # opens where Houdini keeps its galleries
            messages.TITLE_IMPORT_GALLERY, "*.gal", start_directory=gallery_import.default_gallery_dir())
        if picked:
            with gallery_import.opened(picked) as entries:
                self._import_gallery(picked, entries)

    def _import_gallery(self, picked: str, entries) -> None:
        """The materials of one opened gallery, asked first, saved, then rendered in one batch."""
        from amaze.core import gallery_import
        pane = self.pane
        ui = getattr(hou, "ui", None)
        if not entries:
            rc_calls.warn(messages.MATERIAL_PRESETS_FOUND % picked)
            return
        types = {}
        for _entry, type_name, _cat in entries:
            types[type_name] = types.get(type_name, 0) + 1
        listing = "\n".join(
            "  %d x %s" % (count, name)
            for name, count in sorted(types.items(), key=lambda x: -x[1])
        )
        renders = pane.material_model.preferences.render_on_import    # what import_entries checks
        if renders:
            question = messages.IMPORT_MATERIAL_PRESETS_FROM_RENDERING % (
                len(entries), os.path.basename(picked), listing)
        else:
            question = messages.IMPORT_MATERIAL_PRESETS_FROM % (
                len(entries), os.path.basename(picked), listing)
        choice = ui.displayMessage(
            question, buttons=messages.BUTTONS_IMPORT,
            default_choice=0, close_choice=1,
            title=messages.TITLE_AMAZE, severity=hou.severityType.Message,
        ) if ui is not None else 1    # no UI to prompt, so the result is the close_choice - Cancel
        if choice != 0:
            return
        summary, interrupted = {}, False    # import_entries fills OUR dict: Esc keeps the counts so far
        try:
            with helpers.batch_operation("Importing gallery presets") as step, self.importing() as save:
                gallery_import.import_entries(
                    save, entries, progress=step, summary=summary,
                    library=pane.material_model)    # each save skips its render; ONE batch follows
        except hou.OperationInterrupted:
            interrupted = True
            debug.event("gallery", "import interrupted", **summary)
        not_rendered = summary.pop("not_rendered", "")
        if not_rendered:
            rc_calls.warn(not_rendered)
        imported, skipped, failed = (summary.get(key, 0) for key in ("imported", "skipped", "failed"))
        if interrupted:
            text = (messages.GALLERY_IMPORT_INTERRUPTED_RENDERING % (imported, skipped, failed) if renders
                    else messages.GALLERY_IMPORT_INTERRUPTED % (imported, skipped, failed))
        elif renders:
            text = messages.GALLERY_IMPORT_FINISHED_RENDERING % (imported, skipped, failed)
        else:
            text = messages.GALLERY_IMPORT_FINISHED_IMPORTED_SKIPPED % (imported, skipped, failed)
        told = (summary.get("failures") or []) + (summary.get("told") or [])
        if ui is not None:    # the one message, naming every failure and what a save told
            ui.displayMessage(text, details="\n".join(told), title=messages.TITLE_AMAZE,
                              severity=hou.severityType.Warning if told else hou.severityType.Message)
