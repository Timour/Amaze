"""Octane through the engine: MaterialX copied into Octane's builder, classic containers rebuilt."""

from __future__ import annotations

import hou

from amaze.conversion.materials import Converted, materialx, octane_reader, renderer_api, walker
from amaze.core import debug, renderers
from amaze.render import nodes

BUILDER_SHADER = "octane::NT_MAT_STANDARD_SURFACE"    # what Octane's own builder starts with
SUBNET_IO = ("subinput", "suboutput")
PASS_THROUGH = "mtlxdot"
SURELY_ADMITTED = "mtlxstandard_surface"    # refused only where the filter cannot answer
DROPPED = {    # inputs Octane has no place for when it renders MaterialX, by its own log
    "mtlxstandard_surface": ("tangent", "coat_affect_color", "coat_affect_roughness"),
    "mtlximage": ("filtertype", "framerange", "frameoffset", "frameendaction"),
}
WIRED_ONLY = {    # parameters Octane reads from a wire alone, its own default otherwise
    "mtlxstandard_surface": ("normal", "coat_normal"),
    "mtlximage": ("texcoord",),
    "mtlxnormalmap": ("normal", "tangent", "bitangent"),
}

_answers: dict = {}


def admitted(type_name: str) -> bool:
    """Whether Octane's builder keeps a child of `type_name`; True when its filter can't be asked."""
    if type_name not in _answers:
        try:
            said = hou.hscript("Octane_isMaterialBuilderChildAllowed " + type_name)[0]
        except hou.OperationFailed:
            said = ""
        _answers[type_name] = said.strip() != "0"    # fails open, as Octane's own filter does
    return _answers[type_name]


def mark(builder: hou.Node) -> None:
    """Octane's mark and Tab menu on a MaterialX builder, which Octane then reads as its own."""
    builder.setUserData(renderers.OCTANE.builder_mark, "1")
    try:
        import octane_material_builder    # Octane's own, on its plugin's script path
        octane_material_builder.refreshTabMenuMask(builder)
    except (ImportError, hou.Error) as exc:
        debug.event("octane", "tab menu not refreshed", builder=builder.path(), error=str(exc))


def _drop(node: hou.Node, report) -> None:
    """A child Octane's builder refuses, removed and named; what it fed keeps its own value."""
    fed = ['"%s" %s' % (consumer.name(), consumer.inputNames()[slot])
           for consumer, slot in walker.consumers(node) if isinstance(consumer, hou.Node)]
    report.skip('"%s" is a %s, which Octane\'s builder does not take, so it was left out%s' % (
        node.name(), node.type().name(),
        " and %s keeps its own value" % ", ".join(fed) if fed else ""))
    walker.rewire(node, None, 0, "octane")    # destroy() alone hands the node's input wire on
    node.destroy()


def _node_exists(node: hou.Node) -> bool:
    try:
        node.path()
        return True
    except hou.ObjectWasDeleted:
        return False


def resolve(container: hou.Node, report) -> None:
    """Each child Octane's builder refuses wired through, or reported and removed."""
    if not admitted(SURELY_ADMITTED):
        debug.event("octane", "the builder filter cannot answer here; nothing removed",
                    container=container.path())
        return
    for node in [n for n in container.allSubChildren(recurse_in_locked_nodes=False)
                 if materialx.kind(n) == PASS_THROUGH]:
        walker.rewire(node, *walker.feeds(node).get("in", (None, 0)), "octane")
        node.destroy()
    for node in container.allSubChildren(recurse_in_locked_nodes=False):
        if _node_exists(node) and not admitted(node.type().name()):
            _drop(node, report)


def _mixes_surfaces(node: hou.Node) -> bool:
    """An mtlxmix whose inputs are surfaces, directly or through further mixes."""
    return any(upstream is not None and (
        upstream.type().name() in materialx.SHADERS + ("mtlxsurface", "mtlxsurface_unlit")
        or (upstream.type().name() == "mtlxmix" and _mixes_surfaces(upstream)))
        for upstream in node.inputs())


def report_ignored(container: hou.Node, report) -> None:
    """Each input in use that Octane ignores when it renders MaterialX, named in the report."""
    for node in container.allSubChildren(recurse_in_locked_nodes=False):
        kind = node.type().name().split("::")[0]
        if kind == "mtlxmix" and _mixes_surfaces(node):
            report.skip('"%s" mixes two surfaces, which Octane cannot render - it shows its '
                        "error colour there" % node.name())
        if kind not in DROPPED and kind not in WIRED_ONLY:
            continue
        names = node.inputNames()
        wired = {names[conn.inputIndex()] for conn in node.inputConnections()
                 if conn.inputIndex() < len(names)}
        for name in DROPPED.get(kind, ()):
            if name in wired or not octane_reader.at_default(node, name):
                report.skip('"%s" uses %s, which Octane has no place for, so it renders '
                            "without it" % (node.name(), name))
        for name in WIRED_ONLY.get(kind, ()):
            if name not in wired and not octane_reader.at_default(node, name):
                report.skip('"%s" sets %s by value, which Octane reads only from a wire, so '
                            "it uses its own default" % (node.name(), name))


def classic_into(parent: hou.Node, vopnet: hou.Node, name: str = "") -> hou.Node:
    """A classic `octane_vopnet` rebuilt inside `parent` into the container a LOP renders."""
    builder = parent.createNode(renderers.OCTANE.usd_builder, name or vopnet.name())    # wired at creation ▸r/octane-builder
    terminal, slot = nodes.terminal_slot(builder)    # its `octane_material`, surface on input 0
    stock = [c for c in builder.children()
             if c != terminal and c.type().name() not in SUBNET_IO]
    items = [item for item in vopnet.allItems()    # dots too, or wires through them break
             if not (isinstance(item, hou.Node)
                     and item.type().name() in SUBNET_IO)]
    copies = dict(zip((item.path() for item in items), builder.copyItems(items)))
    out = next((c for c in vopnet.children() if c.type().name() == "suboutput"), None)
    surface = next((c for c in (out.inputConnections() if out is not None else ())
                    if c.inputIndex() == 0), None)
    copy = copies.get(surface.inputNode().path()) if surface is not None else None
    terminal.setInput(slot, copy, surface.outputIndex() if copy is not None else 0)
    for child in stock:    # last: never leave the terminal wired to a deleted node
        child.destroy()
    return builder


def upgrade_to_solaris_builder(container: hou.Node) -> hou.Node:
    """A classic container rebuilt beside itself as the Solaris one, which takes its name."""
    if container.type().name() != renderers.OCTANE.classic_container:
        return container
    name = container.name()
    fresh = classic_into(container.parent(), container, name + "_usd")
    try:    # its look and stamps come along: the row's colour and id ride the container
        fresh.setColor(container.color())
        fresh.setPosition(container.position())
        for key, value in container.userDataDict().items():
            fresh.setUserData(key, value)
    except hou.Error as exc:
        debug.event("octane", "container look not carried", error=str(exc))
    container.destroy()
    fresh.setName(name, unique_name=True)
    return fresh


class OctaneAPI(renderer_api.RendererAPI):
    """Writes by copying MaterialX into Octane's builder, which renders MaterialX itself."""

    name = renderers.OCTANE.key

    def available(self) -> bool:
        """Octane's builder shader can be made here."""
        return nodes.node_type_available(BUILDER_SHADER)

    def build(self, parent, name, produce):
        made = nodes.build_material(parent, name, nodes.make_karma_builder, produce)
        mark(made.builder)
        return made

    def to_materialx(self, container, builder, report):
        return octane_reader.to_materialx(nodes.terminal_feed(container), builder, report)

    def from_materialx(self, container, parent, name, report):
        copy = hou.copyNodesTo((container,), parent)[0]
        nodes.name_after_material(copy, name)
        resolve(copy, report)
        report_ignored(copy, report)
        mark(copy)
        fed = materialx.surface(copy, report)
        return Converted(copy, fed[0] if fed else None, nodes.surface_terminal_wired(copy), report)

    def for_solaris(self, container):
        return upgrade_to_solaris_builder(container)

    def classic_into(self, parent, classic):
        return classic_into(parent, classic)    # rebuilt from its own network, never copied whole first


API = OctaneAPI()
