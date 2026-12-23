"""The Node section: node setups saved from any context, loaded where the context allows."""

from __future__ import annotations

import hou

from amaze import messages, tooltips
from amaze.actions import nodes as node_actions
from amaze.core import debug, section_list
from amaze.render import cop_nodes, nodes as nodes_mod, setup_usd
from amaze.sections import base
from amaze.utils import rc_calls


def _parent_of(item):
    """The network `item` is in; None once it was deleted, as a box, note or dot can be at OK."""
    try:
        return item.parent()
    except hou.ObjectWasDeleted:
        return None


class CopSection(base.AssetSection):
    delete_words = base.DeleteWords(
        "this node asset", "node assets", "Its saved files and thumbnail are",
        "Their saved files and thumbnails are", "Networks already built in a scene are")

    key = "cop"
    label = section_list.label(key)
    kind_filter_label, kind_filter_glyph = "Nodes", base.Glyph("git_fork")
    empty_noun = "node asset"
    GRID_MENU = (    # the material menu without renderer-specific entries; Import takes a multi-selection
        base.MenuEntry("Import", handler="menu_import", glyph="upload_simple"),
        base.SEPARATOR,
    ) + base.GRID_MENU_TAIL

    DROP = base.DropRule(resolve="drop_cop_at_release",    # a saved network is built where its context allows, so the method finds the destination
                    click_resolve="click_import_cop")

    import_as_tip = tooltips.CUSTOMIZE_IMPORT_AS_SETUP

    @staticmethod
    def reference_file(preferences, asset) -> bool:
        """Import As Reference points at a LOP setup's `<id>.usd`: written when it has none."""
        return setup_usd.ensure(preferences, asset)

    def import_as_writer(self, indexes):
        """Import As is for LOP setups: `reference_file` when every tile at `indexes` is one."""
        model, rows = self._model_and_rows(indexes)
        lops = rows and all(setup_usd.is_setup(model.assets[row]) for row in rows)
        return self.reference_file if lops else None

    def click_import_cop(self, _index) -> bool:
        self.pane.loading.import_cop_assets()
        return True

    def drop_cop_at_release(self, index) -> bool:
        """Load a dropped Nodes asset into the network under the cursor, if its context matches."""
        from amaze.core import dragengine
        from amaze.helpers import helpers
        pane = self.pane
        model, rows = self._model_and_rows([index])
        if not rows:
            return False    # a drag started on empty grid space has an invalid index
        context = pane.drop_placement.context_under_cursor(
            cop_nodes.is_container)
        if context is None:
            return self.reject_drop()
        with dragengine.drop_group("Amaze Import COP Network"):
            ok, reason, created = node_actions.import_asset_to_scene(
                model, model.index(rows[0], 0), context_node=context
            )
        if not ok and reason:
            debug.refuse(reason, net=context.path())    # the import marks library damage, so a dialog shows, not the status line ▸p/refuse-vs-alert
        if ok:
            helpers.place_nodes(created,
                                pane.drop_placement.release_position_in(context))
        return ok

    library_model_attrs = ("cop_model", "cop_category_model")
    model_attr = "cop_model"
    proxy_attr = "cop_sorted_model"
    selection_attr = "cop_selection_model"
    category_attr = "cop_category_model"
    sidebar_attr = "cop_category_sorted_model"
    tile_badges = ("favourite",)
    list_columns = ("name", "type", "category", "favorite", "comments", "tags", "license", "date",
                    "id")
    filter_tooltip = "Show setups saved from one context."

    FILTER_CHOICES = (    # the contexts cop_nodes.SAVE_CONTEXTS saves, spelled as Houdini's network tabs show them
        base.FilterEntry("SOP", "SOP", "Sop", base.Glyph("git_fork")),
        base.FilterEntry("COP", "COP", "Cop", base.Glyph("git_fork")),
        base.FilterEntry("LOP", "LOP", "Lop", base.Glyph("git_fork")),
        base.FilterEntry("DOP", "DOP", "Dop", base.Glyph("git_fork")),
        base.FilterEntry("TOP", "TOP", "Top", base.Glyph("git_fork")),
        base.FilterEntry("CHOP", "CHOP", "Chop", base.Glyph("git_fork")),
        base.FilterEntry("Object", "Object", "Object", base.Glyph("cube")),
    )

    def can_save(self, nodes) -> bool:
        return (bool(nodes) and len({n.parent() for n in nodes}) == 1
                and cop_nodes.can_save(nodes[0]))

    def commit_save(self, nodes, node, answer, items) -> None:
        """Works in any context the Nodes section supports; the asset records which one."""
        net = node.parent()
        items = [i for i in items if _parent_of(i) == net]    # what the window opened with, in one network
        if not any(i == node for i in items):
            items.append(node)
        if len(items) == 1 and cop_nodes.saves_whole_network(node):    # a container alone saves its network
            items = None

        result = None
        save_error = None    # no layout wrapper: add_asset emits its own row-insert signals
        try:
            result = node_actions.add_asset(
                self.pane.cop_model,
                node,
                answer.categories,
                answer.tags,
                items=items,
                name=answer.name,
            )
        except nodes_mod.SaveRefused as refusal:    # its message, then the not-saved one below
            rc_calls.warn(str(refusal))
        except Exception as exc:                        # noqa: BLE001
            debug.exception("_commit_cop_save", exc, node=node.path())
            save_error = str(exc)
        if save_error is not None:
            rc_calls.warn(messages.NODE_SAVE_FAILED_WITH_REASON % (node.name(), save_error))
            return
        if not result:
            rc_calls.warn(messages.NODE_SAVE_FAILED % node.name())

    def menu_offers_preview(self, indexes, current) -> bool:
        """Render Image where a selected tile's context renders; a DOP or TOP network has no picture."""
        model, rows = self._model_and_rows(indexes)
        return bool(self.offers_preview_update and model is not None
                    and any(model.can_preview(row) for row in rows))

    def update_preview(self, indexes) -> None:
        """Render Image on Node tiles: each network's picture made again by `node_actions`."""
        model, rows = self._model_and_rows(indexes)
        said = node_actions.render_thumbnails(model, rows) if rows else ""
        if said:
            rc_calls.warn(said)

    @classmethod
    def save_rank(cls, nodes) -> int:
        return 3
