"""Utility functions used in and around Houdini."""

import contextlib
import fnmatch
import functools
import sys

import hou

from amaze import messages
from amaze.helpers import hostos

_STYLE_VARS = {"hip": "$HIP", "job": "$JOB", "home": "$HOME"}
_selection_block_depth = 0    # open preserving_selection_and_current blocks; only the outermost defers a restore
_RETRY_MS = 100


def houdini_path(path: str, style: str = "home") -> str:
    """`path` written as Houdini writes it, under `style`'s variable; the absolute path otherwise."""
    path = hostos.canonical_path_key(path or "")
    if not path or style == "absolute":
        return path
    var = _STYLE_VARS.get(style, "$HOME")
    try:
        expanded = hostos.canonical_path_key(hou.text.expandString(var))
    except Exception:                                    # noqa: BLE001
        return path
    if not expanded or expanded in ("/", "."):
        return path
    prefix = expanded.rstrip("/") + "/"
    if path.startswith(prefix):
        return var + "/" + path[len(prefix):]
    return path


def node_pattern_match(pattern: str, name: str) -> bool:
    """Houdini node-pattern match (`*`, `mat_*`) for matnode-style parm values."""
    return bool(hou.text.patternMatch(pattern, name))


def find_file_parm(node: hou.Node) -> hou.Parm | None:
    """The node's first FileReference string parm in definition order, or None; any node type."""
    return _first_parm_where(
        node,
        lambda t: (t.type() == hou.parmTemplateType.String
                   and t.stringType() == hou.stringParmType.FileReference))


def find_reading_file_parm(node: hou.Node, name: str, file_type) -> hou.Parm | None:
    """The node's first file parm that reads the file `name` of hou.fileType `file_type`, or None."""
    return _first_parm_where(node, lambda t: _reads_file(t, name, file_type))


def _reads_file(template, name: str, file_type) -> bool:
    """Whether a file parm reads `name`: no output, by its chooser pattern, else by its file type."""
    if template.type() != hou.parmTemplateType.String or \
            template.stringType() != hou.stringParmType.FileReference:
        return False
    tags = template.tags()
    if tags.get("filechooser_mode") == "write":    # an output, as a ROP's Output File
        return False
    pattern = tags.get("filechooser_pattern", "")    # its chooser's endings: commas or spaces
    if pattern:
        return any(fnmatch.fnmatch(name.lower(), each) for each in pattern.lower().replace(",", " ").split())
    return template.fileType() == file_type    # Any, as a script parm has, reads no kind


def _first_parm_where(node: hou.Node, matches) -> hou.Parm | None:
    """The node's first parm, in definition order, whose template satisfies `matches`, or None."""
    for parm in node.parms():
        if matches(parm.parmTemplate()):
            return parm
    return None


CODE_PARM_NAMES = ("snippet", "vexpression", "kernelcode", "python", "code")  # code parms are known by name only, most common first

CODE_PARM_BY_TYPE = {    # a node type whose code parm is not, or not first, in CODE_PARM_NAMES
    "Top/pythonscript": "script",    # Python Code; its `python` is the Custom Python Bin
    "Cop/wrangle": "vexsnippet",
}

CODE_PARM_LANGUAGE = {
    "snippet": "VEX",
    "vexpression": "VEX",
    "vexsnippet": "VEX",
    "kernelcode": "OpenCL",
    "python": "Python",
    "script": "Python",
    "code": "Code",
}


def find_code_parm(node: hou.Node) -> hou.Parm | None:
    """The node's code parm: by its type in CODE_PARM_BY_TYPE, else the first of CODE_PARM_NAMES."""
    by_type = CODE_PARM_BY_TYPE.get(node.type().nameWithCategory())
    if by_type is not None:
        return node.parm(by_type)
    for name in CODE_PARM_NAMES:
        parm = node.parm(name)
        if parm is not None:
            return parm
    return None


def code_parm_language(parm: hou.Parm) -> str:
    """Best-effort language label (`VEX`/`OpenCL`/`Python`/`Code`) for a code parm, from its name."""
    if parm is None:
        return "Code"
    return CODE_PARM_LANGUAGE.get(parm.name(), "Code")


def pick_cop_display_child(
    net: hou.Node, children: list | None = None
) -> hou.Node | None:
    """The child that best shows a COP network's picture, among `children` when given; None if none."""
    kids = list(children) if children is not None else list(net.children())
    if not kids:
        return None
    display = None
    try:
        display = net.displayNode()
    except AttributeError:
        display = None
    if display is not None and display not in kids:
        display = None
    if display is None:
        for child in kids:
            try:
                if child.isGenericFlagSet(hou.nodeFlag.Display):
                    display = child
                    break
            except (AttributeError, TypeError, hou.OperationFailed):
                break
    if display is not None:
        return display
    outs = [c for c in kids if c.name().lower().startswith("out")]
    for child in outs:
        lowered = child.name().lower()
        if "color" in lowered or "rgb" in lowered:
            return child
    if outs:
        return outs[0]
    for child in kids:
        if "output" in child.type().name().lower():
            return child
    terminals = [c for c in kids if not c.outputConnections()]
    if terminals:
        return terminals[-1]
    return kids[-1]


def find_color_ramp_parm(node: hou.Node) -> hou.Parm | None:
    """The node's first colour ramp parm in definition order, or None; any node type."""
    return _first_parm_where(
        node,
        lambda t: (t.type() == hou.parmTemplateType.Ramp
                   and t.parmType() == hou.rampParmType.Color))


_RAMP_BASIS = {
    "Constant": hou.rampBasis.Constant,
    "Linear": hou.rampBasis.Linear,
    "CatmullRom": hou.rampBasis.CatmullRom,
    "MonotoneCubic": hou.rampBasis.MonotoneCubic,
    "Bezier": hou.rampBasis.Bezier,
    "BSpline": hou.rampBasis.BSpline,
    "Hermite": hou.rampBasis.Hermite,
}


def ramp_to_data(ramp: hou.Ramp) -> dict:
    """A hou.Ramp as JSON-able data: basis names, key positions and values."""
    reverse = {v: k for k, v in _RAMP_BASIS.items()}
    return {
        "bases": [reverse.get(b, "Linear") for b in ramp.basis()],
        "keys": list(ramp.keys()),
        "values": [list(v) for v in ramp.values()],
    }


def data_to_ramp(data: dict) -> hou.Ramp:
    """Inverse of ramp_to_data, never raising: bad data gives a colour ramp ▸r/ramp-and-walk-edges"""
    bases = [
        _RAMP_BASIS.get(name, hou.rampBasis.Linear)
        for name in data.get("bases", [])
    ]
    keys = list(data.get("keys", []))
    values = [tuple(v) for v in data.get("values", [])]
    width = min(len(keys), len(values))    # hou.Ramp raises InvalidSize when the lengths disagree
    if not width:
        return hou.Ramp([hou.rampBasis.Linear], [0.0], [(0.0, 0.0, 0.0)])
    keys, values = keys[:width], values[:width]
    bases = (bases + [hou.rampBasis.Linear] * width)[:width]
    return hou.Ramp(bases, keys, values)


def _hex_to_rgb(hex_color: str) -> tuple:
    h = hex_color.lstrip("#")
    return (
        int(h[0:2], 16) / 255.0,
        int(h[2:4], 16) / 255.0,
        int(h[4:6], 16) / 255.0,
    )


def build_stepped_ramp(hex_colors: list) -> hou.Ramp:
    """A stepped, constant-basis colour ramp from a list of hex strings."""
    if not hex_colors:    # an empty palette gives one black key ▸r/ramp-and-walk-edges
        return hou.Ramp([hou.rampBasis.Constant], [0.0], [(0.0, 0.0, 0.0)])
    n = len(hex_colors)
    bases = [hou.rampBasis.Constant] * n
    keys = [i / n for i in range(n)]
    values = [_hex_to_rgb(c) for c in hex_colors]
    return hou.Ramp(bases, keys, values)


RAMP_BASES = tuple(_RAMP_BASIS)  # the Interpolation submenu's entries, in Houdini's own order


def get_connected_nodes(node: hou.Node) -> list[hou.Node]:
    """Input and output nodes of `node`, itself included, deduped by path in discovery order."""
    in_nodes = _walk_connected([node], [], "inputs")
    out_nodes = _walk_connected([node], [], "outputs")
    seen = set()
    unique = []
    for n in in_nodes + out_nodes:
        path = n.path()
        if path not in seen:
            seen.add(path)
            unique.append(n)
    return unique


def _walk_connected(
    nodes: list[hou.Node], selected: list[hou.Node], step: str
) -> list[hou.Node]:
    """Every node reached from `nodes` by `step` ("inputs"/"outputs"), seeds included, into `selected`."""
    visited = set()
    stack = [n for n in reversed(list(nodes)) if n is not None]    # iterative ▸r/ramp-and-walk-edges
    while stack:
        node = stack.pop()
        if node is None or node.path() in visited:
            continue
        visited.add(node.path())
        selected.append(node)
        stack.extend(
            n for n in reversed(list(getattr(node, step)())) if n is not None)
    return selected


def consumers(node) -> list:
    """(consumer, input index) for each wire leaving `node`; a network dot is a consumer too."""
    return [(wire.outputItem(), wire.inputIndex()) for wire in node.outputConnections()]


def rewire(node, source, index: int, area: str) -> None:
    """Every wire leaving `node` fed instead from `source`'s output `index`; None cuts them."""
    from amaze.core import debug
    for consumer, slot in consumers(node):
        try:
            if isinstance(consumer, hou.NetworkDot):
                consumer.setInput(source, index)
            elif consumer is not None:
                consumer.setInput(slot, source, index)
        except hou.Error as exc:    # InvalidInput is a sibling ▸r/hou-errors
            debug.event(area, "wire not carried", node=node.path(), error=str(exc))


def wire_above(node, below) -> None:
    """`node` wired in between `below` and what feeds its first input."""
    feed = [wire for wire in below.inputConnections() if wire.inputIndex() == 0]
    if feed:
        node.setInput(0, feed[0].inputItem(), feed[0].outputIndex())
    below.setInput(0, node)


def unwire(node, area: str) -> None:
    """`node` taken out of its chain: what it fed is fed by its own first input instead."""
    feed = [wire for wire in node.inputConnections() if wire.inputIndex() == 0]
    rewire(node, *((feed[0].inputItem(), feed[0].outputIndex()) if feed else (None, 0)), area)


def take_place(node, old) -> None:
    """`node` at `old`'s name and position, so a reference by path reaches it; `old` is destroyed."""
    name, position = old.name(), old.position()
    old.destroy()
    node.setName(name)
    node.setPosition(position)


def selected_in(networks) -> list:
    """The selected nodes inside `networks`: `hou.selectedNodes()` also holds other networks'."""
    return [node for node in hou.selectedNodes() if node.parent() in networks]


def chosen_with(node) -> list:
    """The nodes selected in `node`'s network when it is one of them, else `node` alone."""
    selected = selected_in((node.parent(),))
    return selected if node in selected else [node]


@contextlib.contextmanager
def preserving_selection_and_current():
    """Restore the selection and the Network Editors after Amaze's temporary nodes changed them."""
    try:
        before = list(hou.selectedNodes())
    except hou.Error:
        before = []
    editors = []
    ui = getattr(hou, "ui", None)
    if ui is not None:
        try:
            for pane_tab in ui.paneTabs():
                if pane_tab.type() == hou.paneTabType.NetworkEditor:
                    editors.append((pane_tab, pane_tab.currentNode(),
                                    pane_tab.pwd()))
        except (AttributeError, hou.Error):
            editors = []
    global _selection_block_depth
    _selection_block_depth += 1
    try:
        yield
    finally:
        _selection_block_depth -= 1
        with hou.undos.disabler():
            try:
                after = hou.selectedNodes()
            except hou.Error:
                after = ()
            kept = set(before)    # hou.Node hashes: one lookup per node, not a compare per pair
            for node in after:
                if node not in kept:
                    try:
                        node.setSelected(False)
                    except (hou.OperationFailed, hou.ObjectWasDeleted):
                        pass
            for node in before:    # all, in order: setSelected makes its node the last selected, current
                try:
                    node.setSelected(True)
                except (hou.OperationFailed, hou.ObjectWasDeleted):
                    pass
            _restore_editors(editors, "immediate")
        if not _selection_block_depth:    # an inner block's restore would run last and apply a mid-operation state
            run_at_top_of_loop(functools.partial(_restore_editors, editors, "deferred"),
                               "editor restore")    # Houdini's posted dive runs after the first restore ▸r/editor-put-back


@contextlib.contextmanager
def download_operation(name: str):
    """Esc and a progress bar around a download: yields on_bytes(read, total); an Esc is OSError."""
    try:
        with hou.InterruptableOperation(name, open_interrupt_dialog=True) as op:
            def on_bytes(read, total):
                op.updateProgress(min(read / total, 1.0) if total else -1.0)
            yield on_bytes
    except hou.OperationInterrupted:
        raise OSError(messages.DOWNLOAD_STOPPED) from None


@contextlib.contextmanager
def batch_operation(title: str):
    """Esc and a named bar around many items: yields step(done, total, name, part), an Esc raises."""
    with hou.InterruptableOperation(title, title, open_interrupt_dialog=True) as op:    # two names: two bars
        def step(done, total, name="", part=0.0):    # `part`: the share of the item in work, 0 to 1
            total = max(total, 1)
            share = (done + min(max(part, 0.0), 1.0)) / total
            op.updateLongProgress(min(share, 1.0), "%d/%d  %s" % (min(done + 1, total), total, name))
        yield step


def render_operation():
    """The Esc and progress operation of a render in Houdini: one tile's, or a pass over many."""
    return hou.InterruptableOperation("Rendering", "Performing Tasks", open_interrupt_dialog=True)


def run_in_houdini_loop(fn) -> None:
    """Run `fn` next in Houdini's own event loop; at once with no UI. ▸r/qt-event-inside-a-cook"""
    if hou.isUIAvailable():
        hou.ui.postEventCallback(fn)
    else:
        fn()


def run_at_top_of_loop(fn, what: str, houdini_loop: bool = False) -> None:
    """Run `fn` at the top of the event loop, outside Amaze's work. ▸p/deferred-ui-at-top-level"""
    _try_when_idle(fn, what, 0, houdini_loop)


def _try_when_idle(fn, what: str, waited: int, houdini_loop: bool) -> None:
    """One try of `_run_when_idle` from Qt's loop, or with `houdini_loop` from Houdini's own."""
    try:
        from PySide6 import QtCore
    except Exception:                                    # noqa: BLE001
        return
    attempt = functools.partial(_run_when_idle, fn, what, waited, houdini_loop)
    if houdini_loop:    # a Qt event can run inside a cook, where the scene may not be touched
        attempt = functools.partial(run_in_houdini_loop, attempt)
    QtCore.QTimer.singleShot(_RETRY_MS if waited else 0, attempt)


def _run_when_idle(fn, what: str, waited: int, houdini_loop: bool) -> None:
    """Run `fn` with no Amaze block open and no Amaze frame below; otherwise retry in 100 ms."""
    below = sys._getframe(0).f_back
    if below is not None and below.f_code is run_in_houdini_loop.__code__:    # it calls this itself with no UI
        below = below.f_back
    if _selection_block_depth or inside_amaze_work(below):
        if not waited:
            from amaze.core import debug
            debug.event("interact", "%s waits" % what, open_blocks=_selection_block_depth)
        _try_when_idle(fn, what, waited + _RETRY_MS, houdini_loop)
        return
    fn()


def inside_amaze_work(frame) -> bool:
    """True when a non-test Amaze frame is below `frame`: Qt events running inside Amaze code."""
    while frame is not None:
        name = frame.f_globals.get("__name__", "")
        if name.startswith("amaze.") and not name.startswith("amaze.tests"):
            return True
        frame = frame.f_back
    return False


def _restore_editors(editors, pass_name: str) -> None:
    """Return each editor to the network and current node it had."""
    from amaze.core import debug
    moved = []
    with hou.undos.disabler():
        for pane_tab, current, pwd in editors:
            try:
                if (current is not None and pwd is not None
                        and current != pwd
                        and current.parent() == pwd):  # current first, and only from inside pwd, or the editor dives
                    pane_tab.setCurrentNode(current)
            except (AttributeError, hou.OperationFailed,
                    hou.ObjectWasDeleted):
                pass
            try:
                showing = pane_tab.pwd()
                if pwd is not None and showing != pwd:
                    moved.append((showing.path(), pwd.path()))
                    pane_tab.setPwd(pwd)
            except (AttributeError, hou.OperationFailed,
                    hou.ObjectWasDeleted):
                pass
    if moved:
        debug.event("interact", "editor restored after a dive",
                    pass_name=pass_name, moves=moved)


_last_placed: list = []  # the nodes the last place_nodes or auto_place call positioned


def placed_nodes() -> list:
    """The nodes the most recent place_nodes or auto_place call positioned."""
    return [n for n in _last_placed if n is not None]


def forget_placed() -> None:
    """Clear the list of placed nodes before a new user action."""
    del _last_placed[:]


def _remember_placed(nodes) -> None:
    del _last_placed[:]
    _last_placed.extend(n for n in nodes if n is not None)


def auto_place(node) -> None:
    """Place a new node with no drop point, leaving every other node where it is."""
    if node is None:
        return
    _remember_placed([node])
    try:
        node.moveToGoodPosition(move_inputs=False, move_outputs=False,
                                move_unconnected=False)
    except (hou.OperationFailed, hou.ObjectWasDeleted):
        pass


def new_node_half():
    """The host's new-node half size; its own default where `nodegraphutils` cannot import (headless)."""
    try:
        import nodegraphutils
        return nodegraphutils.getNewNodeHalfSize()
    except (ImportError, AttributeError):
        return hou.Vector2(0.5, 0.15)


def centred_on(position):
    """The setPosition value that centres a node's body on `position`; None for None."""
    if position is None:
        return None
    half = new_node_half()
    return hou.Vector2(position.x() - half.x(), position.y() - half.y())


def _box_depth(item) -> int:
    """How many network boxes hold `item`: an outer box moves before the boxes inside it."""
    depth = 0
    try:
        box = item.parentNetworkBox()
        while box is not None:
            depth += 1
            box = box.parentNetworkBox()
    except (AttributeError, hou.ObjectWasDeleted):
        pass
    return depth


def shift_items(items, shift) -> None:
    """Move every item by `shift`, keeping their arrangement."""
    targets = [(item, item.position() + shift) for item in items]
    boxes = sorted((pair for pair in targets if isinstance(pair[0], hou.NetworkBox)),
                   key=lambda pair: _box_depth(pair[0]))
    rest = [pair for pair in targets if not isinstance(pair[0], hou.NetworkBox)]
    for item, target in boxes + rest:    # a box moves its contents, so each item gets its absolute target
        try:
            item.setPosition(target)
        except (hou.OperationFailed, hou.ObjectWasDeleted):
            pass


def bounds(items):
    """(left, bottom, right, top) around the items' rectangles, or None for none."""
    rects = []
    for item in items:
        try:
            (x, y), (w, h) = item.position(), item.size()
        except (AttributeError, hou.ObjectWasDeleted):
            continue
        rects.append((x, y, x + w, y + h))
    if not rects:
        return None
    return (min(r[0] for r in rects), min(r[1] for r in rects),
            max(r[2] for r in rects), max(r[3] for r in rects))


def clear_of(items, others, gap: float = 1.0) -> None:
    """Move `items` as one group beside `others`, top-aligned, when their bounds overlap one."""
    group = bounds(items)
    there = [bounds((other,)) for other in others]
    if group is None or not any(
            b and b[0] < group[2] and group[0] < b[2] and b[1] < group[3] and group[1] < b[3]
            for b in there):
        return
    right = max(b[2] for b in there if b)
    top = max(b[3] for b in there if b)
    shift_items(items, hou.Vector2(right + gap - group[0], top - group[3]))


def place_nodes(nodes, position) -> None:
    """Move created items so the NODES' centroid is at `position`; notes, boxes, dots move too."""
    from amaze.core import debug
    items = [item for item in nodes if item is not None]
    nodes = [item for item in items if isinstance(item, hou.Node)]
    if not nodes:
        return
    _remember_placed(nodes)
    position = centred_on(position)
    if position is None:
        debug.event("interact", "placed by the import, no drop point",
                    nodes=len(nodes), first=nodes[0].path())
        return
    centroid_x = sum(n.position().x() for n in nodes) / len(nodes)
    centroid_y = sum(n.position().y() for n in nodes) / len(nodes)
    shift_items(items, hou.Vector2(position.x() - centroid_x, position.y() - centroid_y))
    try:
        after_x = sum(n.position().x() for n in nodes) / len(nodes)  # the resulting centroid, logged beside the requested one
        after_y = sum(n.position().y() for n in nodes) / len(nodes)
    except hou.ObjectWasDeleted:
        return
    debug.event("interact", "placed at the drop point",
                asked=[round(position.x(), 3), round(position.y(), 3)],
                placed=[round(after_x, 3), round(after_y, 3)],
                drift=[round(after_x - position.x(), 3),
                       round(after_y - position.y(), 3)],
                nodes=len(nodes), other_items=len(items) - len(nodes),
                first=nodes[0].path())
