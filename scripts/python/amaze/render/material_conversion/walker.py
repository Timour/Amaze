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


def copy_constant_parm(src_node, src_name: str, dst_node, dst_name: str) -> None:
    """Copy a plain value across tuple widths: a scalar broadcasts, a vector takes its first value."""
    src_parm = src_node.parmTuple(src_name)
    dst_parm = dst_node.parmTuple(dst_name)
    if src_parm is None or dst_parm is None:
        return
    try:
        src_vals = list(src_parm.eval())
        dst_len = len(dst_parm)
        if len(src_vals) != dst_len:
            if len(src_vals) == 1:
                src_vals = src_vals * dst_len          # scalar -> vector
            elif dst_len == 1:
                src_vals = src_vals[:1]                # vector -> scalar
            else:
                src_vals = (src_vals + [src_vals[-1]] * dst_len)[:dst_len]
        dst_parm.set(tuple(src_vals))
    except (hou.Error, TypeError, ValueError):
        pass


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
    for parm_name in (base_name + "_" + signature, base_name):
        parm = node.parmTuple(parm_name)
        if parm is None:
            continue
        vals = (tuple(float(v) for v in values) + (float(values[-1]),) * len(parm))[: len(parm)]
        try:
            parm.set(vals)
            return True
        except (hou.Error, TypeError, ValueError):
            continue
    return False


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
