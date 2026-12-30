"""One source network read into a target builder, node by node: the walker every converter shares."""

from __future__ import annotations

import math

import hou

from amaze import messages
from amaze.core import debug, texstore
from amaze.helpers import helpers, wording


def feeds(node) -> dict:
    """{input name: (upstream node, its output index)} for each wired input of `node`."""
    names = node.inputNames()
    return {names[wire.inputIndex()]: (wire.inputNode(), wire.outputIndex())
            for wire in node.inputConnections()
            if wire.inputNode() is not None and wire.inputIndex() < len(names)}


def named_inputs(node) -> dict:
    """{input name: upstream node} for each wired input of `node`."""
    return {name: upstream for name, (upstream, _output) in feeds(node).items()}


consumers, rewire = helpers.consumers, helpers.rewire    # the converters' names for them


def effective_signature(node) -> str:
    """The node's current signature; wiring changes it, so read it after the connections."""
    parm = node.parm("signature")
    if parm is None:
        return "default"
    try:
        return parm.evalAsString() or "default"
    except hou.Error:
        return "default"


def input_parm(node, name: str, signature: str, width: int = 0):
    """The parm of MaterialX input `name`: `<name>_<signature>`, else `<name>`; one `width` wide first."""
    found = [parm for parm in (node.parmTuple("%s_%s" % (name, signature)), node.parmTuple(name))
             if parm is not None]    # ▸r/mtlx-vop-tuple-parms
    return next((parm for parm in found if len(parm) >= width), found[0] if found else None)


def fitted(values, width: int) -> tuple:
    """`values` at `width`: a scalar broadcasts, a longer tuple is cut, a shorter one repeats its last."""
    values = tuple(values)
    return (values + values[-1:] * width)[:width]


def live(parm) -> bool:
    """Whether `parm` holds keyframes, an expression or a link instead of one plain value."""
    return bool(parm.keyframes()) or "`" in str(parm.rawValue())


def now(held) -> tuple:
    """The values the parameters `held` have at this frame."""
    return tuple(parm.eval() for parm in held)


def _say_value(report, named: str, held) -> None:
    """The report's line for an animated or linked `held` that went across as its value now."""
    shown = ", ".join(value if isinstance(value, str) else "%.4g" % value for value in now(held))
    report.approximate(messages.CONVERSION_VALUE_AT_FRAME % (named, shown, "%g" % hou.frame()))


def numbers(held, report, named: str) -> tuple:
    """The values of `held` to calculate with; an animated or linked one is reported with its frame."""
    if any(live(parm) for parm in held):
        _say_value(report, named, held)
    return now(held)


def values(report, node, name: str, default=()) -> tuple:
    """`numbers` of `node`'s parameter `name`, `default` where it has none."""
    held = node.parmTuple(name)
    return numbers(held, report, "%s.%s" % (node.name(), name)) if held is not None else tuple(default)


def value(report, node, name: str, default=None):
    """The first of `values`; `default` where `node` has no parameter `name`."""
    return next(iter(values(report, node, name)), default)


def token(report, node, name: str) -> str:
    """A menu's token on `node`'s parameter `name`, read as `values` reads a number; "" without one."""
    value(report, node, name)
    parm = node.parm(name)
    return parm.evalAsString() if parm is not None else ""


def ramp(report, node, name: str):
    """`node`'s ramp `name` as a hou.Ramp, None without one; an animated or linked one is reported."""
    parm = node.parm(name)
    if parm is None:
        return None
    if any(live(point) for point in parm.multiParmInstances()):
        report.approximate(messages.CONVERSION_RAMP_AT_FRAME % (node.name(), "%g" % hou.frame()))
    return parm.evalAsRamp()


def _references(parm) -> set:
    """Every parameter the expression on `parm` reads, by Houdini's own list."""
    return {each for node in parm.node().references(include_children=False) for each in node.parms()
            if parm in each.parmsReferencingThis()}


def _source_network(src, dst):
    """The material holding `src`'s node, which `dst`'s builder replaces; None for a loose node."""
    home, builder = src.node().parent(), dst.node().parent()
    return None if home in (builder, builder.parent()) else home


def _new_place(parm, src, dst, report):
    """What `dst` reads for `parm`: its own builder's control, or `parm`; None when that is replaced."""
    source, node = _source_network(src, dst), parm.node()
    if node == source:
        return control(parm, dst.node().parent(), report)
    if node == src.node() or (source is not None and node.path().startswith(source.path() + "/")):
        return None
    return parm


def control(parm, builder, report):
    """The control `parm` on `builder`, made if needed; None if its name is taken or it is in a list."""
    if parm.isMultiParmInstance():
        return None
    theirs = parm.tuple()
    ours = builder.parmTuple(theirs.name())
    if ours is None:
        ours = builder.addSpareParmTuple(theirs.parmTemplate())
        carry(theirs, ours, report, theirs.name())
    elif now(ours) != now(theirs):
        return None
    return ours[parm.componentIndex()]


def _carried(src, dst, report) -> bool:
    """The keyframes, expression or link of `src` put on `dst`; False when `dst` has the value now."""
    end = src.getReferencedParm()    # the last parameter of a chain of links
    if end != src:
        place = _new_place(end, src, dst, report)
        if place is None:    # on a node that is replaced: its own keyframes are taken
            return live(end) and _carried(end, dst, report)
        dst.set(place)    # Houdini writes the relative path
        return True
    value, places = src.eval(), {_new_place(each, src, dst, report) for each in _references(src)}
    dst.setFromParm(src)
    if _references(dst) == places and _same(dst.eval(), value):
        return True
    dst.deleteAllKeyframes()
    dst.set(value, follow_parm_reference=False)
    return False


def _same(one, other) -> bool:
    if isinstance(one, str) or isinstance(other, str):
        return one == other
    return math.isclose(one, other, rel_tol=1e-6, abs_tol=1e-6)


def carry(held, target, report, named: str) -> bool:
    """The parameters `held` onto the tuple `target`: values, keyframes and links; False when refused."""
    if not set_values(target, now(held), report, named):
        return False
    carry_channels(zip(fitted(held, len(target)), target), report, named)
    return True


def carry_channels(pairs, report, named: str) -> None:
    """The keyframes or link of each (source, target) in `pairs`; one that stays a value is reported."""
    fixed = [src for src, dst in pairs if live(src) and not _carried(src, dst, report)]
    if fixed:
        _say_value(report, named, fixed)


def carry_path(node, name: str, target, report) -> None:
    """`node`'s file parameter `name` onto `target` as it is written, `$HIP` and its like included."""
    held = node.parm(name)
    if held is None:
        return
    if live(held):
        carry((held,), target.tuple(), report, "%s.%s" % (node.name(), name))
    else:
        target.set(texstore.raw_path(held))


def copy_constant_parm(src_node, src_name: str, dst_node, dst_name: str, report) -> None:
    """`carry` by name, where both nodes have the parameter."""
    held, target = src_node.parmTuple(src_name), dst_node.parmTuple(dst_name)
    if held is not None and target is not None:
        carry(held, target, report, "%s.%s" % (src_node.name(), src_name))


def set_values(parm, values, report, named: str) -> bool:
    """`values` onto the parm tuple `parm` at its width; a refused value is named in `report`."""
    try:
        parm.deleteAllKeyframes()    # set() on a link writes to the parameter it reads
        parm.set(fitted(values, len(parm)), follow_parm_references=False)
        return True
    except (hou.Error, TypeError, ValueError) as exc:    # a locked parm, or text into a number
        report.skip(messages.CONVERSION_VALUE_NOT_COPIED % (named, parm.node().name(), exc))
        return False


def poly_parm(node, name: str, signature: str):
    """The parm of input `name` once `node` has `signature`, on a node whose inputs change type."""
    chosen = node.parm("signature")
    try:
        if chosen is not None:
            chosen.set(signature)
    except hou.Error:    # a signature this node does not have
        pass
    return input_parm(node, name, signature)


def set_poly_parm(node, base_name: str, values, signature: str) -> bool:
    """Calculated `values` on input `base_name` of a MaterialX node whose inputs change type."""
    if not isinstance(values, (tuple, list)):
        values = (values,)
    parm = poly_parm(node, base_name, signature)
    if parm is None:
        return False
    try:
        parm.set(fitted((float(v) for v in values), len(parm)))
        return True
    except (hou.Error, TypeError, ValueError):
        return False


def carry_poly(held, node, name: str, signature: str, report, named: str) -> None:
    """`carry` onto input `name` of a MaterialX node whose inputs change type."""
    target = poly_parm(node, name, signature)
    if target is not None:
        carry(held, target, report, named)


def control_parm(node):
    """What a Parameter VOP reads: the builder's own control, else its default; None for neither."""
    name = node.parm("parmname").evalAsString()
    held = node.parent().parmTuple(name) if name else None
    return held if held is not None else node.parmTuple(node.parm("parmtype").evalAsString() + "def")


def carry_control(node, target, report) -> bool:
    """`target` linked to the control of the Parameter VOP `node`, made on its builder; else its value."""
    held = control_parm(node)
    if held is None:
        return False
    if held.node() != node and set_values(target, now(held), report, node.name()):
        places = [control(parm, target.node().parent(), report) for parm in held]
        if None not in places:
            for place, dst in zip(fitted(places, len(target)), target):
                dst.set(place)
            return True
    report.skip(messages.CONVERSION_CONTROL_VALUE % node.name())
    return carry(held, target, report, node.name())


CONSTANT_SIGNATURES = {1: "default", 2: "vector2", 3: "color3", 4: "color4"}


def read_control(w, node, role):
    """A promoted control (Parameter VOP) as an mtlxconstant linked to the control on the new builder."""
    held = control_parm(node)
    if held is None:
        w.lost(w.unmapped(node.name(), node.type().name()), role)
        return None
    constant = w.make("mtlxconstant", node)
    carry_control(node, poly_parm(constant, "value", CONSTANT_SIGNATURES.get(len(held), "default")),
                  w.report)
    return constant


def report_uncarried(report, source, carried, target, settings=()) -> None:
    """Each input, and each parm of `settings`, outside `carried` that is wired or set, named."""
    wired = feeds(source)
    for name in dict.fromkeys((*source.inputNames(), *settings)):
        if name in carried:
            continue
        held = source.parmTuple(name)
        if name in wired:
            report.skip(messages.CONVERSION_INPUT_WIRED_NOT_CARRIED % (
                wired[name][0].name(), name, target.type().description()))
        elif held is not None and not all(parm.isAtDefault() for parm in held):
            report.skip(messages.CONVERSION_INPUT_SET_NOT_CARRIED % (
                source.name(), name, target.type().description()))


def normal_map(reader, source, output: int, role: str):
    """`source`'s texture through one mtlxnormalmap named after it; None when the texture is not read."""
    image = reader.read(source, role, output)
    if image is None:
        return None

    def build():
        normalmap = reader.make("mtlxnormalmap", source)
        normalmap.setName(wording.sanitize_usd_path(source.name()) + "_normalmap", unique_name=True)
        reader.wire(normalmap, "in", image)
        return (normalmap, 0)
    return reader.shared((source.path(), output, "normal map"), build)


def bump_from_height(reader, height, scale, named: str, after=None):
    """A float `height` through `mtlxbump` at the parameter `scale`; None for no height."""
    if height is None:
        return None
    bump = reader.make("mtlxbump", after)
    reader.wire(bump, "height", height)
    if scale is not None:
        carry((scale,), bump.parmTuple("scale"), reader.report, named)
    reader.report.approximate(messages.CONVERSION_BUMP_SCALE % named)
    return bump


class Walker:
    """A source network read into `builder`: each (node, output, role) built once, from its output."""

    READERS: dict = {}    # source type -> reader(walker, node, role), for a node with one output
    OUTPUTS: dict = {}    # source type -> reader(walker, node, role, output), read by its output
    REFUSED: dict = {}    # source type -> why it never converts
    INPUT_HAS = messages.CONVERSION_FEEDS_DEFAULT    # what an input has whose feed is not converted
    AREA = "convert"    # the debug log's area for a refused wire

    def __init__(self, builder, report) -> None:
        self.builder = builder
        self.report = report
        self.displacement = None    # set by a reader that meets a displacement on its way
        self._made = {}

    def kind(self, node) -> str:
        """The key a source node's reader is found by: its type name."""
        return node.type().name()

    def read(self, node, role: str, output: int = 0):
        """`node`'s `output` as built for an input of `role`: (node, output index), or None."""
        return self.shared((node.path(), output, role), lambda: self._dispatch(node, role, output))

    def shared(self, key, build):
        """What `build` made the first time `key` was asked for; it is built only that once."""
        if key not in self._made:
            self._made[key] = build()
        return self._made[key]

    def unmapped(self, name: str, kind: str) -> str:
        """The report's start of a line on the node `name`, whose `kind` this converter has no node for."""
        return messages.CONVERSION_NO_MAPPING % (name, kind)

    def lost(self, line: str, role: str) -> None:
        """`line` said of a node that is not converted, and what the input it feeds has instead."""
        self.report.skip(line + ("" if role == "surface" else self.INPUT_HAS))

    def _dispatch(self, node, role, output):
        kind = self.kind(node)
        if kind in self.REFUSED:
            self.lost(messages.CONVERSION_REFUSED % (node.name(), self.REFUSED[kind]), role)
            return None
        if kind in self.OUTPUTS:
            made = self.OUTPUTS[kind](self, node, role, output)
        elif kind in self.READERS and output == 0:
            made = self.READERS[kind](self, node, role)
        elif kind in self.READERS:
            self.report.skip(messages.CONVERSION_OUTPUT_UNMAPPED % (
                node.name(), node.outputNames()[output]))
            return None
        else:
            self.lost(self.unmapped(node.name(), node.type().name()), role)
            return None
        return made if made is None or isinstance(made, tuple) else (made, 0)

    def make(self, kind: str, after=None):
        """A node of `kind` in the builder, named after the source node it stands for."""
        made = self.builder.createNode(kind)
        if after is not None:
            made.setName(wording.sanitize_usd_path(after.name()), unique_name=True)
        return made

    def wire(self, target, name: str, made) -> bool:
        """`made`, a (node, output index), onto `target`'s input `name`; a refused wire is said."""
        if made is None:
            return False
        try:
            target.setNamedInput(name, made[0], made[1])
            return True
        except hou.Error as exc:    # InvalidInput is a sibling ▸r/hou-errors
            self.report.skip(messages.CONVERSION_WIRE_REFUSED % (
                made[0].name(), name, target.name()))
            debug.event(self.AREA, "wire refused", input=name, error=str(exc))
            return False
