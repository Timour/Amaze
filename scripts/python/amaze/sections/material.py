"""The Material section: saved materials, their renderers, conversion and the drop."""

from __future__ import annotations

import hou

from amaze import messages
from amaze.actions import materials as material_actions
from amaze.core import debug, geo_library, renderers, section_list
from amaze.render import cop_nodes, material_usd, nodes as nodes_mod
from amaze.sections import base
from amaze.utils import rc_calls

IN_SCENE = "Scene"    # the id, kept in preferences, of the Filter entry Current File


class MaterialSection(base.AssetSection):
    key = "material"
    label = section_list.label(key)
    kind_filter_label, kind_filter_glyph = "Materials", base.Glyph("sphere")
    empty_noun = "material"

    delete_words = base.DeleteWords(
        "this material", "materials", "Its saved files and thumbnails are",
        "Their saved files and thumbnails are", "Materials already used in a scene are")

    GRID_MENU = (    # Import is the double-click: into the network the editor shows
        base.MenuEntry("Import", handler="menu_import", glyph="upload_simple"),
        base.MenuEntry("Convert", handler="menu_convert_to", children="convert_targets",
                       needs="selection_is_convertible", glyph="copy_simple"),
        base.MenuEntry("Swap Material", handler="menu_swap_material", needs="swap_offered",
                       glyph="swap"),
        base.SEPARATOR,
    ) + base.GRID_MENU_TAIL

    DROP = base.DropRule(resolve="drop_material_at_release",    # made only where material_destination allows
                    click_resolve="click_import_material",
                    holder_node_type="material_holder_node_type",    # the outline asks where it is made
                    on_viewer="drop_material_in_viewer")    # an object gets it; a prim, Houdini's rows

    @staticmethod
    def reference_file(preferences, asset) -> bool:
        """Import As Reference points at the material's `<id>.usd`: written when it has none."""
        return material_usd.ensure(preferences, asset)

    def material_holder_node_type(self, index, dest) -> str:
        """What a release makes in `dest`: a builder, a Reference LOP, or "" where neither goes."""
        if nodes_mod.material_destination(dest) is not None:
            return nodes_mod.BUILDER_TYPE
        ids = self.pane.loading.selected_material_ids(index) if index is not None else []
        return geo_library.USD_LAYERS["reference"] if self._dropped_as_reference(dest, ids) else ""

    def _dropped_as_reference(self, dest, ids) -> bool:
        """Whether the pressed material of `ids` goes into `dest` as a Reference LOP."""
        mat = self.pane.loading.material(ids[0]) if ids else None
        return material_actions.goes_in_as_reference(dest, mat)

    def click_import_material(self, _index) -> bool:
        """The material import reads the selection and the network under the cursor itself."""
        self.pane.loading.import_materials()
        return True

    def drop_material_in_viewer(self, index, viewer) -> bool:
        """Released over a scene viewer: set on the object, or Houdini's rows for the prim; else a miss."""
        from amaze.core import dragengine
        pane = self.pane
        if not pane.material_model or index is None or not index.isValid():
            return False
        ids = pane.loading.selected_material_ids(index)
        if dragengine.viewer_world(viewer) == "obj":
            node = dragengine.object_under_cursor(viewer)
            debug.event("drag", "material release", target="object",
                        node=node.path() if node is not None else "", count=len(ids))
            if node is None:    # empty viewport space is a miss: nothing is made
                return self.reject_drop()
            with dragengine.drop_group("Amaze Assign Material"):
                return bool(pane.loading.assign_material_to_obj(ids, node))    # False: no material parameter
        hit = dragengine.prim_under_cursor(viewer)
        debug.event("drag", "material release", target="prim",
                    prim=hit.prim if hit is not None else "", count=len(ids))
        if hit is None or not hit.prim:
            return self.reject_drop()
        return pane.drop_placement.drop_materials_on_prim(ids, viewer, hit)

    def drop_material_at_release(self, index) -> bool:
        """Import a dropped material into the network under the cursor: True, or False on none."""
        pane = self.pane
        if not pane.material_model or index is None or not index.isValid():
            return False
        ids = pane.loading.selected_material_ids(index)
        context = pane.drop_placement.context_under_cursor("materiallibrary")
        if (nodes_mod.material_destination(context) is None    # the outline asks the same rule
                and not self._dropped_as_reference(context, ids)):
            debug.event("drag", "material release", target="miss",
                        context=context.path() if context else "")
            if not cop_nodes.accepts_context(context, "Vop"):
                return self.reject_drop()
            debug.refuse(messages.NO_MATERIAL_DESTINATION_NETWORK)    # inside a builder or a VOP network
            return False
        debug.event("drag", "material release", target="network",
                    context=context.path(), count=len(ids))
        position = pane.drop_placement.release_position_in(context)
        return pane.drop_placement.import_materials_into_context(context, ids, position)

    @staticmethod
    def _viewer_selection():
        """(viewer, object, prim): the ONE object or prim selected in the viewer ▸r/viewer-selection"""
        from amaze.core import dragengine, scene_captures
        viewer = scene_captures.scene_viewer()    # the one Capture Image takes
        world = dragengine.viewer_world(viewer) if viewer is not None else None
        if world == "obj":    # as Houdini's own object tools read it: the selected object nodes
            objects = [node for node in hou.selectedNodes()
                       if node.type().category() == hou.objNodeTypeCategory()]
            return (viewer, objects[0], "") if len(objects) == 1 else None
        if world == "lop":
            prims = viewer.currentSceneGraphSelection()
            return (viewer, None, prims[0]) if len(prims) == 1 else None
        return None

    def swap_offered(self, indexes, current) -> bool:
        """One tile, and one object or prim selected in the scene viewer."""
        return len(indexes) == 1 and self._viewer_selection() is not None

    def menu_swap_material(self, indexes, current, payload=None) -> None:
        chosen = self._viewer_selection()    # read again: the selection may have changed since the menu opened
        ids = self.pane.loading.selected_material_ids(current) if current is not None else []
        if chosen is not None and len(ids) == 1:
            viewer, obj, prim = chosen
            self.pane.drop_placement.swap_material(viewer, ids, obj, prim)

    def _convertible_renderers(self, indexes) -> frozenset:
        """The renderers among these rows that convert: one loop over the rows per menu."""
        from amaze.render.material_conversion import engine as conversion_engine
        cached = getattr(self, "_convertible_cache", None)
        if cached is not None and cached[0] is indexes:
            return cached[1]
        wanted = set(conversion_engine.targets())
        found = set()
        st = self.stack()
        for index in (indexes if st is not None else ()):
            renderer = st.model.assets[st.proxy.mapToSource(index).row()].renderer
            if renderers.normalized(renderer) in wanted:
                found.add(renderers.normalized(renderer))
            if found == wanted:
                break
        self._convertible_cache = (indexes, frozenset(found))
        return self._convertible_cache[1]

    def selection_is_convertible(self, indexes, current) -> bool:
        """The parent is disabled when no child is enabled: an empty submenu looks broken."""
        return any(live for *_child, live in self.convert_targets(indexes, current))

    def convert_targets(self, indexes, current) -> tuple:
        """Renderers to convert TO: a child is enabled when a selected material converts to it."""
        from amaze.render.material_conversion import engine as conversion_engine
        convertible = self._convertible_renderers(indexes)
        return tuple(
            (renderer.label, renderer.key, renderer.icon,
             any(conversion_engine.can_convert(source, renderer.key) for source in convertible))
            for renderer in renderers.offered(self.pane.prefs)
            if renderer.key in conversion_engine.targets())

    def menu_convert_to(self, indexes, current, payload=None) -> None:
        self.pane.assets.convert_selected(payload or renderers.INTERMEDIATE.key)

    library_model_attrs = ("material_model", "category_model")
    model_attr = "material_model"
    proxy_attr = "material_sorted_model"
    selection_attr = "material_selection_model"
    category_attr = "category_model"
    sidebar_attr = "category_sorted_model"
    tile_badges = ("favourite",)
    list_columns = ("name", "type", "category", "favorite", "version", "comments", "tags",
                    "license", "date", "id")
    filter_tooltip = "Show materials for one renderer."
    SCENE_FILTERS = (IN_SCENE,)

    def _offered_kinds(self):
        """All's kinds: None when every renderer is switched on, else those that are."""
        offered = renderers.offered(self.pane.prefs)
        return None if len(offered) == len(renderers.ALL) else tuple(r.key for r in offered)

    def why_hidden(self, row: int) -> str:
        """A material whose renderer is switched off has no tile under any Filter entry."""
        material = self.pane.material_model.assets[row]
        renderer = renderers.get(material.renderer)
        if renderer is None or renderer in renderers.offered(self.pane.prefs):
            return ""
        return messages.RENDERER_SWITCHED_OFF % (material.name, renderer.label, renderer.label)

    def filter_entries(self) -> tuple:
        """Rebuilt, never hidden: the pane uses All for a saved choice no longer offered."""
        return (base.FilterEntry(self.ALL_ID, self.ALL_LABEL, self._offered_kinds(), base.ALL_GLYPH),
                base.FilterEntry(IN_SCENE, "Current File", IN_SCENE, "filter_current_file")) + tuple(
            base.FilterEntry(renderer.key, renderer.label, renderer.key, renderer.icon)
            for renderer in renderers.offered(self.pane.prefs))

    def apply_filter(self, value, ids=None) -> None:
        """Scene narrows All to the materials the open scene holds, read as it is picked."""
        if value == IN_SCENE:
            value, ids = self._offered_kinds(), nodes_mod.scene_asset_ids()
        super().apply_filter(value, ids)

    def can_save(self, nodes) -> bool:
        return bool(nodes) and all(nodes_mod.renderer_of(n) for n in nodes)

    def commit_save(self, nodes, node, answer, items) -> None:
        renderers = []

        def save(_key, asset) -> str:
            """One node saved as a new material: its renderer, "" when the save did not complete."""
            renderer = material_actions.add_asset(
                self.pane.material_model, asset, answer.categories, answer.tags,
                name=answer.name or None)
            if renderer:
                renderers.append(renderer)
            return renderer
        refused, incomplete, sequences = self.pane.saving.save_batch(
            messages.SAVING_MATERIALS, [(None, asset) for asset in nodes], save, nodes_mod.SaveRefused)
        failures = [messages.MATERIAL_NOT_UPDATED_LINE % (name, why) for name, why in refused] + [
            messages.SAVE_DID_NOT_COMPLETE_LINE % name for name in incomplete]
        self.pane.saving.tell_batch(messages.MATERIALS_SAVE_FAILURES if failures else "", failures, sequences)
        for renderer in renderers:
            self.pane.saving.enable_renderer_on_add(renderer)
        self.pane.prefs.save()
        self.pane.refresh_filter()

    def update_preview(self, indexes) -> None:
        """Update Render on Material tiles: the whole selection in one render batch."""
        model, rows = self._model_and_rows(indexes)
        said = material_actions.render_thumbnails(model, rows) if rows else ""
        if said:
            rc_calls.warn(said)

    @classmethod
    def save_rank(cls, nodes) -> int:
        try:
            inside = nodes[0].parent().childTypeCategory().name() == "Vop"
        except (AttributeError, IndexError, hou.OperationFailed):
            inside = False
        return 0 if inside else 4
