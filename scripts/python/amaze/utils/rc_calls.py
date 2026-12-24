import functools
import glob
import os
import sys

import hou
from PySide6 import QtCore, QtGui

from amaze import branding
from amaze import messages
from amaze.core import debug, updater, workers
from amaze.helpers import helpers, hostver

updater.hold_session_lock()    # the pane, the shelf and the node menu all import this module


def warn(text: str, details: str | None = None) -> None:
    """THE plain Amaze warning window, opened at once; nothing in a session without a UI."""
    ui = getattr(hou, "ui", None)
    if ui is not None:
        ui.displayMessage(text, title=messages.TITLE_AMAZE, severity=hou.severityType.Warning,
                          **({} if details is None else {"details": details}))


class _MainThread(QtCore.QObject):
    """Runs a call on the thread it was made on, the main one: at once there, else queued."""

    _asked = QtCore.Signal(object)

    def __init__(self) -> None:
        super().__init__()
        self._asked.connect(self._call)

    @QtCore.Slot(object)
    def _call(self, fn) -> None:
        fn()

    def run(self, fn) -> None:
        if QtCore.QThread.currentThread() == self.thread():
            fn()
        else:
            self._asked.emit(fn)


_main_thread = _MainThread()


def _set_status(text: str) -> None:
    """Houdini's status line, with `Amaze:` as the sender; "" clears it. ▸r/status-bar"""
    hou.ui.setStatusMessage(messages.STATUS_LINE % text if text else "",
                            severity=hou.severityType.Message)  # type: ignore


class HoudiniUI:
    """Shows the log's dialogs and status line in Houdini, and records Houdini's details."""

    @staticmethod
    def dialog(text: str) -> None:
        """From any thread: a warning at the top of the event loop, outside a mouse release or pump."""
        if getattr(hou, "ui", None) is None:
            raise AttributeError("no hou.ui in this session")
        _main_thread.run(functools.partial(
            helpers.run_at_top_of_loop, functools.partial(warn, text), "alert dialog"))

    @staticmethod
    def status(text: str) -> None:
        """Set Houdini's status line, from any thread."""
        if getattr(hou, "ui", None) is None:
            raise AttributeError("no hou.ui in this session")
        _main_thread.run(functools.partial(_set_status, text))

    @staticmethod
    def houdini_version() -> str:
        return hostver.houdini_version_string()

    @staticmethod
    def describe(info: dict) -> None:
        """The session header's Houdini, UI scales and renderer plugins, filled into `info`."""
        info["houdini"] = hostver.houdini_version_string()
        info["product"] = hou.applicationName()
        try:
            info["ui_scale"] = float(getattr(hou, "ui", None).globalScaleFactor())
        except Exception:
            pass
        try:
            screen = QtGui.QGuiApplication.primaryScreen()
            if screen is not None:
                info["device_pixel_ratio"] = float(screen.devicePixelRatio())
        except Exception:
            pass
        try:
            from amaze.helpers import theme

            info["effective_ui_scale"] = float(theme.UI_SCALE)
        except Exception:
            pass
        from amaze.core import renderers
        for label, type_name in (
            ("redshift", renderers.REDSHIFT.classic_container),
            ("octane", renderers.OCTANE.classic_container),
            ("mtlx", "mtlxstandard_surface"),
        ):
            info["has_" + label] = bool(
                hou.vopNodeTypeCategory().nodeTypes().get(type_name)
            )


class HoudiniLoop:
    """Houdini's main loop, which calls a function about every 50 ms while it is idle."""

    @staticmethod
    def add(call) -> bool:
        """False in a session without a UI, which has no loop."""
        if not hou.isUIAvailable():
            return False
        hou.ui.addEventLoopCallback(call)
        return True

    @staticmethod
    def remove(call) -> None:
        hou.ui.removeEventLoopCallback(call)


def start() -> None:
    """The first call of the pane and every shelf tool: gives the log and the threads their Houdini."""
    debug.set_ui(HoudiniUI)
    workers.set_loop(HoudiniLoop)


def _find_panel():
    """An open Amaze pane's root widget; None after telling the user to open one."""
    ui = getattr(hou, "ui", None)
    if ui is None:
        return None
    found = next((pane_tab for pane_tab in ui.paneTabs()    # by its interface: a tab's label can be renamed
                  if pane_tab.type() == hou.paneTabType.PythonPanel
                  and pane_tab.activeInterface() is not None
                  and pane_tab.activeInterface().name() == branding.APP_NAME), None)
    panel = found.activeInterfaceRootWidget() if found is not None else None
    if not panel:
        warn(messages.PANEL_NOT_OPEN % branding.APP_NAME)
    return panel


def save(node=None) -> None:
    """Right-click `Save to Library`. ▸p/save-section-row"""
    start()
    panel = _find_panel()   # first: a refused save must not change the selection
    if not panel:
        return
    save_from_node = getattr(getattr(getattr(panel, "pane", None), "saving", None), "save_from_node", None)
    if save_from_node is None:    # the menu is reloaded from disk, the panel is not: an update needs a restart
        ui = getattr(hou, "ui", None)
        if ui is not None:
            ui.displayMessage(messages.RESTART_TO_FINISH_UPDATE,
                              title=messages.TITLE_AMAZE, severity=hou.severityType.Message)
        return
    save_from_node(node)    # the node alone when it is not selected; the selection stays as it is


def library_id(node, reference: bool = True) -> str:
    """The library id on a material node, with `reference` on a material's Reference LOP too."""
    from amaze.core import lop_assign
    try:
        asset_id = node.userData("assetlib_id") or ""
    except (AttributeError, hou.ObjectWasDeleted):
        return ""
    material = asset_id and (node_renderer(node) or (reference and lop_assign.own_reference(node)))
    return asset_id if material else ""


def show_in_library(node=None) -> None:
    """Right-click `Show in Library`: the tile of the asset `node` came from, selected and in view."""
    start()
    pane = getattr(_find_panel(), "pane", None)
    why = pane.show_asset(library_id(node), node.name()) if pane is not None else ""
    if why:
        warn(why)


def change_to_library(node=None) -> None:
    """Right-click `Load Library Version`: each chosen material built again in its place."""
    start()
    pane, ui = getattr(_find_panel(), "pane", None), getattr(hou, "ui", None)
    chosen = [each for each in helpers.chosen_with(node) if library_id(each, reference=False)] if node else []
    if pane is None or ui is None or not chosen:
        return
    question = (messages.CHANGE_TO_LIBRARY_ASK % chosen[0].name() if len(chosen) == 1
                else messages.CHANGE_TO_LIBRARY_ASK_MANY % len(chosen))
    if ui.displayMessage(question, buttons=messages.BUTTONS_REPLACE, default_choice=0, close_choice=1,
                         help=messages.HELP_CHANGE_TO_LIBRARY, title=messages.TITLE_AMAZE,
                         severity=hou.severityType.Message) != 0:
        return
    from amaze.actions import materials
    names, made, refused = [each.name() for each in chosen], [], []
    with hou.undos.group("Load Library Version"):    # one undo step; it covers the destroys
        for name, each in zip(names, chosen):
            new, reason = materials.replace_node(pane.material_model, each)
            if new is None:
                refused.append((name, reason))
            else:
                made.append(new)
        for index, new in enumerate(made):
            new.setSelected(True, clear_all_selected=not index)
    if not refused:
        HoudiniUI.status(messages.NODE_CHANGED_TO_LIBRARY % names[0] if len(names) == 1
                         else messages.NODES_CHANGED_TO_LIBRARY % len(made))
    elif len(names) == 1:    # one node refused: its reason is the only message
        warn(refused[0][1])
    else:
        warn(messages.CHANGED_TO_LIBRARY_SUMMARY % (len(made), len(names)),
             "\n".join(messages.NODE_SKIPPED_LINE % (name, reason) for name, reason in refused))


def node_renderer(node) -> str:
    """The renderer of a scene node's type, `""` for none, detected as Save to Amaze does."""
    if node is None:
        return ""
    from amaze.render import nodes
    return nodes.renderer_of(node)


def _source_renderer(node) -> str:
    """The renderer Convert reads `node` as: `""` where its copy, a material, cannot be made beside it."""
    from amaze.render import nodes
    renderer = node_renderer(node)    # a shader inside a material has a renderer and is no material
    return renderer if renderer and nodes.material_destination(node.parent()) is not None else ""


def convertible(node, target) -> bool:
    """Whether the right-click offers `Convert to <target>`: no dialog, no panel, as context code must."""
    from amaze.core import renderers
    from amaze.render.material_conversion import engine
    renderer = _source_renderer(node)
    return bool(renderer) and renderers.normalized(renderer) != target \
        and engine.can_convert(renderer, target)    # a target whose plugin is not loaded is not offered


def _refusal(node, renderer, target) -> str:
    """Why `node` cannot be converted to `target`, or `""` when it can."""
    from amaze.render.material_conversion import engine
    if not renderer:
        return messages.NODE_NOT_A_MATERIAL % node.name()
    return engine.why_not(renderer, target)


def _convert_one(node, renderer, target, word, swap, report):
    """One node's copy beside it, or with `swap` in its place once whole; a failed copy is removed."""
    from amaze.render.material_conversion import engine
    parent, old_name, old_position = node.parent(), node.name(), node.position()
    before = set(parent.children())
    try:
        made = engine.convert(node, renderer, target, parent,
                              "%s_%s" % (old_name, word.lower()), report)
    except Exception as exc:                              # noqa: BLE001 - any error skips this node
        debug.exception("node menu conversion stopped", exc, node=node.path(), target=target)
        report.skip(messages.CONVERSION_STOPPED % exc)
        made = engine.Converted(None, None, False, report)
    if made.shader is None:    # nothing converted: no empty or half-built copy is left
        for left in set(parent.children()) - before:
            left.destroy()
        return engine.Converted(None, None, False, report)
    made.builder.setPosition(old_position)    # a scripted createNode is placed at the origin
    helpers.auto_place(made.builder)    # to a free position beside it, moving no other node
    if swap and made.wired:    # only a whole copy replaces the old node
        helpers.take_place(made.builder, node)
    elif swap:
        report.skip(messages.SWAP_KEPT_OLD_NODE)
    made.builder.setCurrent(True, True)    # current and selected, as a node from the Tab menu is
    return made


def _new_or_swap(chosen, word):
    """`Convert to <word>` asked: False for a new material, True for a swap, None for Cancel."""
    ui = getattr(hou, "ui", None)
    if ui is None:    # no UI to ask in: the new material, which changes no node of the scene
        return False
    question = (messages.CONVERT_ASK % (chosen[0].name(), word) if len(chosen) == 1
                else messages.CONVERT_ASK_MANY % (len(chosen), word))
    answer = ui.displayMessage(question, buttons=messages.BUTTONS_NEW_OR_SWAP, default_choice=0,
                               close_choice=2, help=messages.HELP_CONVERT, title=messages.TITLE_AMAZE,
                               severity=hou.severityType.Message)
    return None if answer == 2 else answer == 1


def convert(node, target, swap=None) -> None:
    """Right-click `Convert to <target>`: asked first, then each chosen node's twin or its swap."""
    start()
    if node is None:
        return
    from amaze.core import renderers
    from amaze.render.material_conversion import engine
    from amaze.render.material_conversion.report import ConversionReport, summary
    ui = getattr(hou, "ui", None)
    chosen = helpers.chosen_with(node)
    word = renderers.get(target).engine    # the menu item's name, Karma, where the library label shows MaterialX
    if swap is None:    # the menu's call: the user says which
        swap = _new_or_swap(chosen, word)
        if swap is None:
            return
    skipped, reports, sources, twins = [], [], set(), []
    with hou.undos.group("Convert to %s" % word):    # one undo step per menu command; it covers the destroys
        for each in chosen:
            renderer = _source_renderer(each)
            reason = _refusal(each, renderer, target)    # before the build: a missing plugin makes it raise
            if reason:
                skipped.append(reason if not renderer
                               else messages.NODE_SKIPPED_LINE % (each.name(), reason))
                continue
            sources.add(renderers.normalized(renderer))
            report = ConversionReport(each.name())
            made = _convert_one(each, renderer, target, word, swap, report)
            reports.append((made, report))
            if made.builder is not None:
                twins.append(made.builder)
        for twin in twins:
            twin.setSelected(True)    # setCurrent(True, True) cleared the copies made before it
    if ui is None:    # no UI to show a message in: the converted nodes are the result
        return
    made_count = sum(1 for made, _report in reports if made.shader is not None)
    if len(chosen) == 1 and skipped:    # one node refused: its reason is the only message
        warn(_refusal(node, _source_renderer(node), target))
    elif not skipped and made_count == len(chosen) \
            and all(report.is_clean() for _made, report in reports):    # summary_lines always holds the name line
        if len(chosen) > 1:
            HoudiniUI.status(messages.NODES_SWAPPED % (made_count, word) if swap
                                  else messages.NODES_CONVERTED % (made_count, word))
        else:
            name = reports[0][1].mat_name    # the source's name, which a swapped copy now has
            HoudiniUI.status(messages.NODE_SWAPPED % (name, word) if swap
                                  else messages.NODE_CONVERTED % (name, word))
    else:
        lines = skipped + [line for _made, report in reports for line in report.summary_lines()]
        ui.displayMessage(
            summary(made_count, len(chosen), sources, word),
            details="\n".join(lines), title=messages.TITLE_AMAZE,
            severity=(hou.severityType.Message if made_count == len(chosen)
                      else hou.severityType.Warning))



def _shelf_tool(*names):
    """A shelf tool's prologue: (ui, each of `names` imported), or None when it must stop there."""
    start()
    ui = getattr(hou, "ui", None)
    if ui is None:    # a shelf tool runs only where there is a UI to show messages
        return None
    try:
        for name in names:
            __import__(name)    # what the import statement calls, so a broken install shows a message
    except ImportError as exc:
        warn(messages.AMAZE_NOT_IMPORTABLE % exc)
        return None
    return (ui,) + tuple(sys.modules[name] for name in names)


def capture() -> None:
    """The shelf's Capture: the open scene onto its File tile, a refusal shown in a dialog."""
    tool = _shelf_tool("amaze.core.scene_captures", "amaze.prefs.prefs")
    if tool is None:
        return
    _ui, scene_captures, prefs_module = tool
    preferences = prefs_module.Prefs()
    preferences.load()
    try:
        scene_captures.capture_open_scene(preferences)
    except scene_captures.CaptureRefused as exc:
        warn(str(exc))
    else:
        HoudiniUI.status("thumbnail captured for %s"
                              % hou.hipFile.basename())    # "untitled.hip" when unsaved, never ""


def check_for_updates() -> None:
    """The shelf's Updates: the About tab's result and confirmations, in Houdini's message box."""
    tool = _shelf_tool("amaze.core.updater", "amaze.dialogs.update_dialog")
    if tool is None:
        return
    _ui, updater, update_dialog = tool
    update_dialog.check_and_install(updater.configured_library())


def reload_asset_files() -> None:
    """The shelf's Reload: package asset files installed or re-read, so their install scripts run."""
    tool = _shelf_tool("amaze.helpers.hostos")
    if tool is None:
        return
    _ui, hostos = tool
    hfs = os.path.realpath(hou.getenv("HFS") or "")
    loaded = {hostos.comparable_path(p): p for p in hou.hda.loadedFiles()}    # one path form per file
    new, again = [], []
    for root in hou.houdiniPath():
        if hfs and os.path.realpath(root).startswith(hfs):
            continue    # Houdini's own otls, not a package's
        for path in sorted(glob.glob(os.path.join(root, "otls", "*.hda"))):
            known = loaded.get(hostos.comparable_path(path))
            if known:
                hou.hda.reloadFile(known)    # its install script registers any embedded viewer state
                again.append(known)
            else:
                hou.hda.installFile(path)
                new.append(path)
    HoudiniUI.status("%d asset files reloaded, %d new" % (len(again), len(new)))
