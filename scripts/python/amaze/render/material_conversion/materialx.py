"""MaterialX, the intermediate step: its builder is the Material Engine's; every route uses it."""

from __future__ import annotations

import hou

from amaze import messages
from amaze.helpers import wording
from amaze.render import nodes
from amaze.render.material_conversion import engine, walker

SHADERS = ("mtlxstandard_surface", "mtlxopen_pbr_surface")
CONDUCTOR = "mtlxconductor_bsdf"
RENDERS = "mtlx"    # a MaterialX shader's render mask ▸r/collect-render-mask
SURFACE = "mtlxsurface"    # the surface a BSDF such as the conductor is wired through


def kind(node) -> str:
    """A MaterialX node's type name without its version."""
    return node.type().name().split("::")[0]


def surface(container, report):
    """(shader, output) a MaterialX material renders: its terminal's, else its one loose shader."""
    if nodes.terminals(container):
        fed = nodes.terminal_feed(container, "surface", RENDERS)
        if fed is None:
            report.skip(messages.CONVERSION_NO_WIRED_SURFACE)
        return fed
    if kind(container) in SHADERS:    # a loose shader converts itself
        return (container, 0)
    shaders = [child for child in container.children() if kind(child) in SHADERS]
    if len(shaders) != 1:
        report.skip(messages.CONVERSION_NO_SURFACE % len(shaders))
        return None
    return (shaders[0], 0)


def normal_incidence_reflectance(n: float, k: float) -> float:
    """A conductor's Fresnel reflectance head-on, from its complex index n + ik. ▸r/redshift-nodes"""
    return ((n - 1.0) ** 2 + k ** 2) / ((n + 1.0) ** 2 + k ** 2)


def metals(container, report) -> None:
    """Each measured conductor in `container` rebuilt in place as a metalness-1 Standard Surface."""
    for conductor in [node for node in container.allSubChildren(recurse_in_locked_nodes=False)
                      if kind(node) == CONDUCTOR]:
        _metal(conductor, report)


def _metal(conductor, report) -> None:
    """A measured metal as a Standard Surface where a surface takes it; in a BSDF mix it is named."""
    consumers = [consumer for consumer, _slot in walker.consumers(conductor)
                 if isinstance(consumer, hou.Node)]
    for consumer in consumers:
        if kind(consumer) != SURFACE:
            report.skip(messages.CONVERSION_METAL_IN_MIX % (conductor.name(), consumer.name()))
    surfaces = [consumer for consumer in consumers if kind(consumer) == SURFACE]
    if surfaces:
        _standard_metal(conductor, surfaces, report)
    walker.rewire(conductor, None, 0, "convert")    # destroy() alone hands its input wire on
    conductor.destroy()


def _standard_metal(conductor, surfaces, report) -> None:
    """A measured metal coloured by its head-on reflectance, with its weight, thin film and normal."""
    metal = conductor.parent().createNode("mtlxstandard_surface")
    metal.setName(wording.sanitize_usd_path(conductor.name()) + "_metal", unique_name=True)
    metal.setPosition(conductor.position())
    metal.parmTuple("base_color").set(tuple(
        normal_incidence_reflectance(float(n), float(k)) for n, k in zip(
            conductor.parmTuple("ior").eval(), conductor.parmTuple("extinction").eval())))
    metal.parm("base").set(conductor.parm("weight").eval())
    metal.parm("metalness").set(1.0)
    alpha = conductor.parmTuple("roughness").eval()    # roughness squared per axis ▸r/conductor-roughness
    metal.parm("specular_roughness").set((alpha[0] * alpha[1]) ** 0.25)
    if conductor.parm("thinfilm_thickness").eval():
        metal.parm("thin_film_thickness").set(conductor.parm("thinfilm_thickness").eval())
        metal.parm("thin_film_IOR").set(conductor.parm("thinfilm_ior").eval())
    fed = walker.feeds(conductor)
    if "normal" in fed:
        metal.setInput(metal.inputIndex("normal"), *fed["normal"])
    for name in ("weight", "ior", "extinction", "roughness", "thinfilm_thickness",
                 "thinfilm_ior", "tangent"):
        if name in fed:
            report.skip('"%s" feeds %s on the measured metal "%s", which the rebuilt metal '
                        "takes as a value" % (fed[name][0].name(), name, conductor.name()))
    report.approximate(messages.CONVERSION_METAL % conductor.name())
    for consumer in surfaces:
        carried = walker.feeds(consumer)
        for name in ("edf", "opacity"):
            if name in carried:
                report.skip('"%s" feeds %s on "%s", which the rebuilt metal does not carry'
                            % (carried[name][0].name(), name, consumer.name()))
        walker.rewire(consumer, metal, 0, "convert")
        consumer.destroy()


class MaterialXAPI(engine.RendererAPI):
    """The intermediate step: the engine routes every other pair through its builder."""

    name = engine.INTERMEDIATE

    def available(self) -> bool:
        return True

    def build(self, parent, name, produce):
        return nodes.build_material(parent, name, nodes.make_karma_builder, produce)

    def for_writers(self, middle, report) -> None:
        """The middle step as every writer takes it: each measured metal a Standard Surface."""
        metals(middle, report)

    def to_materialx(self, container, builder, report):
        raise TypeError("MaterialX is the intermediate step: the engine never converts it to itself")

    def from_materialx(self, container, parent, name, report):
        raise TypeError("MaterialX is the intermediate step: the engine never converts it to itself")


API = MaterialXAPI()
