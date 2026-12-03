"""One source network read into a target builder, node by node: the walker every converter shares."""

from __future__ import annotations

import hou

from amaze import messages
from amaze.core import debug
from amaze.helpers import wording


def feeds(node) -> dict:
    """{input name: (upstream node, its output index)} for each wired input of `node`."""
    names = node.inputNames()
    return {names[wire.inputIndex()]: (wire.inputNode(), wire.outputIndex())
            for wire in node.inputConnections()
            if wire.inputNode() is not None and wire.inputIndex() < len(names)}


def named_inputs(node) -> dict:
    """{input name: upstream node} for each wired input of `node`."""
    return {name: upstream for name, (upstream, _output) in feeds(node).items()}


def consumers(node) -> list:
    """(consumer, input index) for each wire leaving `node`; a network dot is a consumer too."""
    return [(wire.outputItem(), wire.inputIndex()) for wire in node.outputConnections()]


def rewire(node, source, index: int, area: str) -> None:
    """Every wire leaving `node` fed instead from `source`'s output `index`; None cuts them."""
    for consumer, slot in consumers(node):
        try:
            if isinstance(consumer, hou.NetworkDot):
                consumer.setInput(source, index)
            elif consumer is not None:
                consumer.setInput(slot, source, index)
        except hou.Error as exc:    # InvalidInput is a sibling ▸r/hou-errors
            debug.event(area, "wire not carried", node=node.path(), error=str(exc))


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


def copy_constant_parm(src_node, src_name: str, dst_node, dst_name: str, report) -> None:
    """Copy a plain value across tuple widths; a value the target refuses is named in `report`."""
    src_parm = src_node.parmTuple(src_name)
    dst_parm = dst_node.parmTuple(dst_name)
    if src_parm is None or dst_parm is None:
        return
    set_values(dst_parm, src_parm.eval(), report, "%s.%s" % (src_node.name(), src_name))


def set_values(parm, values, report, named: str) -> bool:
    """`values` onto the parm tuple `parm` at its width; a refused value is named in `report`."""
    try:
        parm.set(fitted(values, len(parm)))
        return True
    except (hou.Error, TypeError, ValueError) as exc:    # a locked parm, or text into a number
        report.skip(messages.CONVERSION_VALUE_NOT_COPIED % (named, parm.node().name(), exc))
        return False


def set_poly_parm(node, base_name: str, values, signature: str) -> bool:
    """Set a parm on a signature-polymorphic MaterialX node: the suffixed variant first, then plain."""
    if not isinstance(values, (tuple, list)):
        values = (values,)
    try:
        sig = node.parm("signature")
        if sig is not None:
            sig.set(signature)
    except hou.Error:
        pass
    parm = input_parm(node, base_name, signature)
    if parm is None:
        return False
    try:
        parm.set(fitted((float(v) for v in values), len(parm)))
        return True
    except (hou.Error, TypeError, ValueError):
        return False


def control_value(node):
    """The value a Parameter VOP's control holds: the builder's own control, else its default."""
    name = node.parm("parmname").evalAsString()
    held = node.parent().parmTuple(name) if name else None
    if held is None:
        held = node.parmTuple(node.parm("parmtype").evalAsString() + "def")
    return tuple(held.eval()) if held is not None else None


CONSTANT_SIGNATURES = {1: "default", 2: "vector2", 3: "color3", 4: "color4"}


def read_control(w, node, role):
    """A promoted control (Parameter VOP) as an mtlxconstant holding its value, named in the report."""
    values = control_value(node)
    if not values:
        w.report.skip(w.UNMAPPED % (node.name(), node.type().name()))
        return None
    constant = w.make("mtlxconstant", node)
    set_poly_parm(constant, "value", values, CONSTANT_SIGNATURES.get(len(values), "default"))
    w.report.skip(messages.CONVERSION_CONTROL_NOT_CARRIED % node.name())
    return constant


def report_uncarried(report, source, carried, target) -> None:
    """Each input of `source` outside `carried` that is wired or off its default, named in `report`."""
    wired = feeds(source)
    for name in source.inputNames():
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


BUMP_APPROXIMATED = ('"%s": the bump height crossed as MaterialX bump scale - the '
                     "two may not mean the same distance")


def bump_from_height(reader, height, scale: float, named: str, after=None):
    """A float `height` through `mtlxbump` at `scale`, named in the report; None for no height."""
    if height is None:
        return None
    bump = reader.make("mtlxbump", after)
    reader.wire(bump, "height", height)
    bump.parm("scale").set(float(scale))
    reader.report.approximate(BUMP_APPROXIMATED % named)
    return bump


class Walker:
    """A source network read into `builder`: each (node, output, role) built once, from its output."""

    READERS: dict = {}    # source type -> reader(walker, node, role), for a node with one output
    OUTPUTS: dict = {}    # source type -> reader(walker, node, role, output), read by its output
    REFUSED: dict = {}    # source type -> why it never converts
    REFUSED_LINE = '"%s" is %s'
    UNMAPPED = '"%s" (%s) has no conversion mapping yet - left at the MaterialX default'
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

    def _dispatch(self, node, role, output):
        kind = self.kind(node)
        if kind in self.REFUSED:
            self.report.skip(self.REFUSED_LINE % (node.name(), self.REFUSED[kind]))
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
            self.report.skip(self.UNMAPPED % (node.name(), node.type().name()))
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
            self.report.skip('"%s" could not be wired to %s on "%s"' % (
                made[0].name(), name, target.name()))
            debug.event(self.AREA, "wire refused", input=name, error=str(exc))
            return False
