"""A drag of tiles out of a pane into Houdini. ▸o/section-api"""

from PySide6 import QtCore, QtGui
import hou
import nodegraphdrop

from amaze import sections
from amaze.core import debug, dragengine
from amaze.helpers import hostos
from amaze.sections import base as section_base


def drags(pane, section_key: str, row=None) -> bool:
    """Whether a press on `row` of `section_key` may start a drag: its section declares a drop for it."""
    cls = sections.SECTION_INDEX.get(section_key)    # online is no section: its rows have no node or file
    if cls is None or not (cls.DROP or cls.DROP_BY_KIND) or pane.is_online():
        return False
    section = pane.sections.get(section_key)
    return row is None or (section_base.drop_rule(section, pane, row) is not None and section.drags_row(row))


def _draws_under_qt_drag() -> bool:
    """Whether Houdini's panes draw while Qt runs a drag: on Linux only. ▸r/qt-drag-can-be-left"""
    return hostos.is_linux()


def _alt_held() -> bool:
    """Whether Alt, Option on macOS, is down now, read from the keyboard itself."""
    held = QtGui.QGuiApplication.queryKeyboardModifiers()
    return bool(held & QtCore.Qt.KeyboardModifier.AltModifier)


def _field_drag_asked() -> bool:
    """Whether a drag over a Parameters pane becomes Qt's drag at this move."""
    return _draws_under_qt_drag() or _alt_held()


class _NetworkDrop:
    """What Houdini's network editor asks while Qt's drag has Amaze's row. ▸r/houdini-drop-hooks"""

    def __init__(self, mime_data, drop) -> None:
        self.mime_type = mime_data.formats()[0]    # the type Houdini looks for before it asks
        self._drop = drop
        self.asked = 0    # for the debug log: how often Houdini asked, and what the drop made
        self.dropped = None

    def accepts(self, _source) -> bool:
        self.asked += 1
        return True    # registered only while that drag runs

    def choices(self, _pane, _source):
        """One named choice: Houdini opens no menu for one, and makes no drop for an empty one."""
        return ["amaze"], ["Amaze"], ["Amaze"]

    @debug.guarded("_NetworkDrop.accept")
    def accept(self, pane, _source, _position, _token) -> bool:
        """Houdini's drop on the network editor `pane`: Amaze's, made or missed."""
        self.dropped = False    # stays so if the drop raises
        self.dropped = bool(self._drop(pane))
        return True


class _QtDragMoves(QtCore.QObject):
    """An application event filter while Qt's drag runs: `moved` is called on each of its moves."""

    def __init__(self, moved) -> None:
        super().__init__()
        self._moved = moved
        self.count = 0
        self.panes = []    # for the debug log: the kinds of pane passed, in order

    def eventFilter(self, watched, event) -> bool:
        if event.type() == QtCore.QEvent.Type.DragMove and watched.isWindowType():
            self.count += 1
            kind = str(self._moved()).rpartition(".")[2]
            if self.panes[-1:] != [kind]:
                self.panes.append(kind)
        return False


class DragSession:
    """One view's drag: `begin`, a `move` per move, one end, `release` or `cancel`. ▸r/pick-boundary"""

    def __init__(self, source, marks) -> None:
        self.source = source    # the view: it holds the keyboard for Esc, and a real QDrag starts from it
        self.marks = marks    # `ui_helpers.DragMarks`: the tag and the miss mark, the widgets the engine has none of
        self.running = False
        self.pane = None
        self.section = ""
        self._row = QtCore.QPersistentModelIndex()    # the pressed row; persistent, so a removed row is a miss
        self._drop_rows = None    # the host's rows a tile drops on, or None: none under the cursor
        self._paths = ()    # what a sidebar folder's drag moves on disk; () for tiles: the selection

    def begin(self, pane, section_key: str, row, name: str, drop_rows=None, paths=()) -> None:
        """Start dragging `row`, the pressed row at column 0, or a sidebar row's `paths`."""
        self.pane, self.section, self._drop_rows = pane, section_key or "", drop_rows
        self._paths = paths
        self._row = QtCore.QPersistentModelIndex(row)
        self.running = True
        dragengine.begin(self.section)
        self.source.grabKeyboard()    # Esc reaches the view whatever has the focus; released at the end
        QtGui.QGuiApplication.instance().applicationStateChanged.connect(self._on_application_state)
        self.marks.show_tag(name)

    def move(self) -> None:
        """One move of the pointer: the tag, the sidebar row, the hover and the outline follow it."""
        if not self.running:
            return
        try:
            self._follow()
        except Exception:    # the host's guard logs it: the drag does not stay half on
            self.cancel(miss=True)
            raise

    def release(self) -> None:
        """The left button let go: the drop, one undo step; a miss or a refusal shows the miss mark."""
        if not self.running:
            return
        self._end()    # before any drop work: the tag and every highlight are gone
        row = self._pressed_row()    # None when the row was removed during the drag: a miss
        outcome = False
        try:
            if row is not None:
                outcome = self._drop(row)    # a locked network is told by `DropPlacement.release`
        finally:
            if not outcome:
                self.marks.show_miss()

    def cancel(self, miss: bool = False) -> None:
        """End with no drop: Esc and a hidden view quietly, another button or an error with the miss mark."""
        if self.running:
            self._end(miss)

    def _follow(self) -> None:
        """The tag, the drop targets, the viewer's highlight and the outline, from one pane lookup."""
        pane_tab, pane_kind, _fresh = dragengine.pane_under_cursor_tracked()    # ▸p/drag-move-cost
        if self._switch_to_native_drag(pane_tab, pane_kind):
            return
        self.marks.move_tag()
        if self._on_own_pane(pane_tab):
            self._drop_rows.hover()
        elif self._drop_rows is not None:
            self._drop_rows.clear()
        self._update_viewer_hover(pane_tab, pane_kind)    # the glow or the prim highlight; the end clears it
        asked, node = self._ask_node(pane_tab, pane_kind)
        self._update_drop_outline(pane_tab, pane_kind, asked, node)    # the outline; the end clears it
        if asked:    # between two asks the pointer stays as it is
            self.marks.pointer_adds(self._node_takes(node), self.source.cursor())

    def _drop(self, row):
        """Onto a sidebar category or folder or a folder tile, else into Houdini by the row's own rule."""
        on_pane = self._on_own_pane(dragengine.pane_tab_under_cursor())
        category, folder = self._drop_rows.target() if on_pane else (None, None)
        if category is not None:
            self.pane.sidebar.assign_category(category)
            return True
        if folder is not None:    # File: the selection, or the sidebar's folder, moves in there on disk
            return self.pane.files.move_files(folder, self._paths)
        if self._paths:    # nothing in Houdini takes a sidebar's folder
            return self.pane.sections.get(self.section).reject_drop()
        model, proxy = self.pane.sections.get(self.section).tile_models()
        return self.pane.drop_placement.release(self.section, model.tile_key(proxy.mapToSource(row).row()))

    def _on_own_pane(self, pane_tab) -> bool:
        """Whether `pane_tab`, the pane tab under the cursor, holds the view and its rows take drops."""
        try:
            panel = pane_tab.activeInterfaceRootWidget() if self._drop_rows is not None else None
        except (AttributeError, hou.OperationFailed, hou.ObjectWasDeleted):    # no pane, or no Python panel
            return False
        return panel is not None and panel.isAncestorOf(self.source)

    def _end(self, miss: bool = False) -> None:
        """The one end of a drag, for every way out: what the drag set is taken back."""
        self.running = False
        self.source.releaseKeyboard()
        try:
            QtGui.QGuiApplication.instance().applicationStateChanged.disconnect(self._on_application_state)
        except (RuntimeError, TypeError):
            pass    # not connected
        dragengine.end()
        if self._drop_rows is not None:
            self._drop_rows.clear()
        self.marks.hide_tag()
        self.marks.pointer_back()
        if miss:
            self.marks.show_miss()

    def _pressed_row(self):
        """The pressed row as an index, None once it was removed from the model during the drag."""
        return QtCore.QModelIndex(self._row) if self._row.isValid() else None

    def _on_application_state(self, state) -> None:
        """The tag is hidden while another application is in front."""
        self.marks.tag_shown(state == QtCore.Qt.ApplicationState.ApplicationActive)

    def _switch_to_native_drag(self, pane_tab, pane_kind) -> bool:
        """Over a pane whose own drop takes this row, Qt's drag runs on from here. ▸r/material-palette-drag"""
        row = self._pressed_row()    # the PRESSED row: the current one can name another
        rule = self._drop_rule(row) if row is not None and pane_tab is not None else None
        if rule is None or not rule.native_drag:
            return False
        if pane_kind == hou.paneTabType.Parm and not _field_drag_asked():
            return False    # Amaze's own drag goes on over the pane
        section = self.pane.sections.get(self.section)
        native = section_base.drop_handler(section, rule.native_drag)(row, pane_tab, pane_kind)
        if native is None:    # the handler's answer: None, False, or (mime data, drop action)
            return False    # Amaze's own drag goes on over this pane
        self._end(miss=native is False)    # False: the work before the drag failed, its reason shown
        if native is not False:
            self._run_native_drag(row, *native)
        return True

    def _run_native_drag(self, row, mime_data, action) -> None:
        """The one real `QDrag`, run by Qt to its drop on a parameter field."""
        drag = QtGui.QDrag(self.source)
        drag.setMimeData(mime_data)
        drag.setPixmap(self.marks.tag_picture(row.data(QtCore.Qt.ItemDataRole.DisplayRole) or ""))
        debug.event("interact", "qt drag started", formats=list(mime_data.formats()))
        if _draws_under_qt_drag():
            self._run_with_network_drop(drag, row, mime_data, action)
        else:    # nothing in Houdini draws until the release
            debug.event("interact", "qt drag ended", action=str(drag.exec(action)))

    def _run_with_network_drop(self, drag, row, mime_data, action) -> None:
        """Qt's drag where Houdini draws during it: a network editor takes the drop and shows the outline."""
        self._keep_houdini_arrow(drag)
        takes_drop = _NetworkDrop(mime_data, lambda pane_tab: self._drop_from_qt(row, pane_tab))
        moves = _QtDragMoves(self._outline_under_qt_drag)
        app = QtGui.QGuiApplication.instance()
        nodegraphdrop.registerHandler(takes_drop)    # for this drag only ▸r/houdini-drop-hooks
        app.installEventFilter(moves)
        try:
            done = drag.exec(action)
        finally:
            app.removeEventFilter(moves)
            nodegraphdrop.unregisterHandler(takes_drop)
            dragengine.end()    # the outline drawn under Qt's drag
        debug.event("interact", "qt drag ended", action=str(done), moves=moves.count,
                    panes=moves.panes, asked=takes_drop.asked, dropped=takes_drop.dropped)

    def _keep_houdini_arrow(self, drag) -> None:
        """Where `drag` can drop, the pointer stays Houdini's arrow, as in Amaze's own drag."""
        arrow = self.marks.arrow_picture()
        takes = QtCore.Qt.DropAction
        for action in (takes.CopyAction, takes.MoveAction, takes.LinkAction):
            drag.setDragCursor(arrow, action)    # a null picture leaves Qt's own pointer

    @debug.guarded("DragSession._outline_under_qt_drag")
    def _outline_under_qt_drag(self):
        """One move of Qt's drag: the outline where a release would make a node; the pane's kind."""
        pane_tab, pane_kind, _fresh = dragengine.pane_under_cursor_tracked()    # ▸p/drag-move-cost
        self._update_drop_outline(pane_tab, pane_kind, *self._ask_node(pane_tab, pane_kind))
        return pane_kind

    def _drop_from_qt(self, row, pane_tab) -> bool:
        """Qt's drag released over the network editor `pane_tab`: the row's own drop there, or a miss."""
        model, proxy = self.pane.sections.get(self.section).tile_models()
        key = model.tile_key(proxy.mapToSource(row).row())
        made = self.pane.drop_placement.release(self.section, key, pane_tab, hou.paneTabType.NetworkEditor)
        if not made:
            self.marks.show_miss()
        return made

    def _preview_node_type(self, dest, row) -> str:
        """The node type an on_space drop would create in `dest`; `""` is none: a plain box."""
        try:
            return section_base.holder_node_type(self.pane.sections.get(self.section), row, dest) or ""
        except hou.OperationFailed:
            return ""

    def _update_viewer_hover(self, pane_tab, pane_type) -> None:
        """Per move, over a scene viewer, for a row whose rule takes a viewer: what it would drop on."""
        row = self._pressed_row()
        rule = self._drop_rule(row) if row is not None else None
        takes = rule is not None and rule.on_viewer and pane_type == hou.paneTabType.SceneViewer
        dragengine.viewer_hover(pane_tab if takes else None)

    def _ask_node(self, pane_tab, pane_type) -> tuple:
        """(whether this move asks for its targets again, the node then under the pointer or None)."""
        asked = dragengine.ghost_tick(pane_tab)    # one node lookup for the outline and the pointer
        row = self._pressed_row()
        rule = self._drop_rule(row) if row is not None else None
        if not asked or pane_tab is None or rule is None or not rule.on_node:
            return asked, None
        return asked, self.pane.drop_placement.node_under_cursor(pane_tab, pane_type)

    def _node_takes(self, node) -> bool:
        """Whether a drop of the pressed row on `node` sets something, by its rule's `node_takes`."""
        row = self._pressed_row()
        rule = self._drop_rule(row) if row is not None and node is not None else None
        if rule is None or not rule.node_takes:
            return False
        return section_base.drop_handler(self.pane.sections.get(self.section), rule.node_takes)(row, node)

    def _update_drop_outline(self, pane_tab, pane_type, asked: bool, node) -> None:
        """Per move: outline where the node would go, by `_ask_node`'s answers. ▸p/drag-move-cost"""
        row = self._pressed_row()
        rule = self._drop_rule(row) if row is not None else None
        if rule is None:
            dragengine.ghost_clear()
            return
        makes_node = bool(rule.on_space or rule.resolve)    # else the row drops on a node only: no outline
        outlines = makes_node and pane_type == hou.paneTabType.NetworkEditor
        self.marks.tag_shown(not outlines)    # there the outline shows it
        try:
            if pane_tab is None or not outlines:
                dragengine.ghost_clear()
                return
            spot = pane_tab.cursorPosition()
            if asked:
                placement = self.pane.drop_placement
                blocked = node is not None
                target = (None, "", -1)    # a wire under the cursor is an insert, asked only where a chain can take it
                type_name = "" if blocked else self._preview_node_type(pane_tab.pwd(), row)
                if rule.holder_node_type and not placement.holds_node_type(pane_tab.pwd(), type_name):
                    blocked = True    # the release would make no node here
                if not blocked:
                    target = dragengine.wire_under_cursor(pane_tab, spot)
                dragengine.set_ghost_tick_results(blocked, target, type_name)
                dragengine.wire_highlight(pane_tab, target)
            blocked, target, type_name = dragengine.ghost_tick_results()
            if blocked:
                dragengine.ghost_clear()    # over a node Houdini's own highlight shows it; elsewhere none
                return
            dragengine.ghost_show(pane_tab, spot, type_name, connection=target[0])
        except hou.OperationFailed:
            dragengine.ghost_clear()

    def _drop_rule(self, row):
        """This row's declared drop behaviour by section key; None for a sidebar row's drag."""
        return None if self._paths else section_base.drop_rule(sections.SECTION_INDEX.get(self.section), self.pane, row)
