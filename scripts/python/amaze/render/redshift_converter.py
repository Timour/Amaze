"""Karma -> Redshift: a MaterialX network rebuilt as a Redshift material builder. ▸r/redshift-nodes"""

from __future__ import annotations

from typing import NamedTuple

import hou

from amaze.core import debug, material, renderers, texstore
from amaze.helpers import wording
from amaze.render import nodes
from amaze.render.material_conversion import materialx, walker
from amaze.render.material_conversion.report import ConversionReport
from amaze.render.material_converter import (    # the forward converter's tables
    COLOUR_INPUTS,
    OPENPBR_INPUTS,
    STANDARD_MATERIAL_PARM_MAP,
    TANGENT_SPACE_NORMAL,
)

GEOMETRY_TYPES = ("mtlxtexcoord", "mtlxtangent", "mtlxnormal", "mtlxposition")    # Redshift supplies these itself; nothing to build and nothing to report
SPLITTER = "redshift::RSColorSplitter"    # outR, outG, outB, outA: one output per channel


class RedshiftMaterial(NamedTuple):
    """Engine output read by NAME; `wired` False means it renders black."""

    builder: object
    shader: object
    wired: bool


def make_redshift_builder(parent: hou.Node, name: str) -> hou.Node:
    """An `rs_usd_material_builder` holding one `redshift_usd_material` terminal. ▸r/redshift-nodes"""
    builder = parent.createNode(renderers.REDSHIFT.usd_builder)    # a classic one is refused by the LOP import
    builder.setName(wording.sanitize_usd_path(name), unique_name=True)
    for child in list(builder.children()):
        if child.type().name() not in material.REDSHIFT_TERMINALS + ("suboutput",):    # the stock terminal and the suboutput it feeds are kept; the stock shader is removed
            child.destroy()
    if material.redshift_terminal(builder) is None:
        builder.createNode("redshift_usd_material")
    return builder


def build_redshift_material(parent, name, produce) -> RedshiftMaterial:
    """Redshift engine: `produce(builder)` returns (shader, displacement); this does the rest."""
    builder = make_redshift_builder(parent, name)
    result = produce(builder)
    if isinstance(result, tuple):
        shader, displacement = (result + (None,))[:2]
    else:
        shader, displacement = result, None
    if shader is not None:
        nodes.wire_builder_output(builder, shader, displacement)
    builder.layoutChildren()
    wired = shader is None or nodes.surface_terminal_wired(builder)
    if not wired:
        debug.event("redshift", "material has no wired surface terminal",
                    material=name, builder=builder.path())
    return RedshiftMaterial(builder, shader, wired)


def convert_karma_builder(source: hou.Node, parent: hou.Node, name: str, report=None):
    """A Karma container into a new Redshift builder under `parent`: (builder, shader, wired, report)."""
    report = report if report is not None else ConversionReport(name)

    def produce(builder):
        return convert_karma_network(source, builder, report)

    made = build_redshift_material(parent, name, produce)    # the engine reports an unwired copy
    return made.builder, made.shader, made.wired, report


def convert_karma_network(source: hou.Node, builder: hou.Node, report: ConversionReport):
    """The Redshift shader for `source`'s MaterialX surface inside `builder`: (shader, displacement)."""
    fed = materialx.surface(source, report)
    if fed is None:
        return None, None
    writer = RedshiftWriter(builder, report)
    made = writer.read(fed[0], "surface", fed[1])
    disp = nodes.terminal_feed(source, "displacement", materialx.RENDERS)
    displacement = writer.read(disp[0], "displacement", disp[1]) if disp is not None else None
    return (made[0] if made else None), (displacement[0] if displacement else None)


def _constant_behind(node) -> hou.Node | None:
    """The mtlxconstant feeding a wire, through mtlxdot pass-throughs; None for anything else."""
    for _hop in range(8):
        if node is None:
            return None
        kind = materialx.kind(node)
        if kind == "mtlxconstant":
            return node
        if kind != "mtlxdot":
            return None
        node = walker.named_inputs(node).get("in")
    return None


def _connect(w, target: hou.Node, name: str, fed: tuple, role: str) -> None:
    """`fed`, the (node, output) on a MaterialX input, onto `target`'s `name`; a constant's value."""
    made = w.read(fed[0], role, fed[1])
    if made is not None:
        w.wire(target, name, made)
        return
    constant = _constant_behind(fed[0])
    if constant is not None:
        _copy_signature_parm(constant, "value", target, name)


def _inputs_across(w, node, target, pairs, role) -> None:
    """Each (MaterialX input, Redshift input) of `pairs`: what feeds it, else its value."""
    fed = walker.feeds(node)
    for mtlx_name, rs_name in pairs:
        if mtlx_name in fed:
            _connect(w, target, rs_name, fed[mtlx_name], role)
        else:
            _copy_signature_parm(node, mtlx_name, target, rs_name)


def _surface(rs_type: str, pairs, normals):
    """A MaterialX surface's writer: `pairs` are (Redshift input, MaterialX input)."""
    def write(w, node, role):
        rs = w.make(rs_type, node)
        fed = walker.feeds(node)
        for rs_name, mtlx_name in pairs:
            walker.copy_constant_parm(node, mtlx_name, rs, rs_name)    # whether or not a texture is wired to it
            if mtlx_name in fed:
                _connect(w, rs, rs_name, fed[mtlx_name],
                         "color" if mtlx_name in COLOUR_INPUTS else "data")
        for normal_input, bump_input in normals:
            if normal_input in fed:
                _connect(w, rs, bump_input, fed[normal_input], "normal")
        mapped = ({mtlx_name for _rs_name, mtlx_name in pairs} | {karma for karma, _rs in normals}
                  | {"displacement", "tangent", "coat_normal"})
        for mtlx_name, (feeding, _output) in fed.items():    # a texture on an input the table does not map is reported, not dropped
            if mtlx_name not in mapped:
                w.report.skip('"%s" feeds %s, which the Redshift shader has no matching input for'
                              % (feeding.name(), mtlx_name))
        return rs
    return write


def _uv_scale(image: hou.Node) -> tuple:
    """The (u, v) scale the texcoord chain applies, (1, 1) when there is none."""
    feeding = walker.named_inputs(image).get("texcoord")
    if feeding is None or materialx.kind(feeding) != "mtlxmultiply":
        return (1.0, 1.0)
    return _pair(feeding, "in2", (1.0, 1.0))


def _pair(node: hou.Node, name: str, default: tuple) -> tuple:
    """A (u, v) input's value: a wired constant's when one feeds it, else the node's own parm."""
    constant = _constant_behind(walker.named_inputs(node).get(name))    # a wired constant takes precedence over the parm
    source, names = ((constant, _signature_slots(constant, "value"))
                     if constant is not None
                     else (node, _signature_slots(node, name)))
    for parm_name in names:
        tuple_parm = source.parmTuple(parm_name)
        if tuple_parm is not None:
            values = list(tuple_parm.eval())
            if len(values) >= 2:
                return (float(values[0]), float(values[1]))
            if len(values) == 1:
                return (float(values[0]), float(values[0]))
    return default


def convert_image(w, node: hou.Node, role: str):
    """mtlximage -> RS Texture Sampler on the unexpanded path; colour sRGB, data Raw. ▸r/redshift-nodes"""
    sampler = w.make("redshift::TextureSampler", node)
    file_parm = node.parm("file")
    if file_parm is not None:
        sampler.parm("tex0").set(texstore.raw_path(file_parm))
    colour = role == "color" and walker.effective_signature(node) in ("color3", "color4")
    sampler.parm("tex0_colorSpace").set("sRGB" if colour else "Raw")    # data types read raw, as in Karma
    sampler.parmTuple("scale").set(_uv_scale(node))
    return sampler


def convert_tiledimage(w, node: hou.Node, role: str):
    """mtlxtiledimage -> its image's sampler, the tiling and offset combined in. ▸r/rs-sampler-uv"""
    sampler = convert_image(w, node, role)
    tiling = _pair(node, "uvtiling", (1.0, 1.0))
    scale = tuple(c * t for c, t in zip(_uv_scale(node), tiling))
    offset = _pair(node, "uvoffset", (0.0, 0.0))
    sampler.parmTuple("scale").set(scale)
    sampler.parmTuple("offset").set(tuple(-o / s if s else 0.0 for o, s in zip(offset, scale)))
    return sampler


def convert_normalmap(w, node: hou.Node, role: str):
    """mtlxnormalmap -> RS Bump Map in tangent-space-normal mode, `scale` across. ▸r/redshift-nodes"""
    bump = w.make("redshift::BumpMap", node)
    bump.parm("inputType").set(TANGENT_SPACE_NORMAL)
    walker.copy_constant_parm(node, "scale", bump, "scale")
    fed = walker.feeds(node).get("in")
    if fed is None:
        w.report.skip('"%s": normal map has no texture to convert' % node.name())
        return bump
    _connect(w, bump, "input", fed, "normal")
    return bump


def convert_displacement(w, node: hou.Node, role: str):
    """mtlxdisplacement -> RS Displacement as a height field, `scale` copied. ▸r/redshift-nodes"""
    disp = w.make("redshift::Displacement", node)
    if walker.effective_signature(node) == "vector3":    # a tangent-space vector (encoding 0, space 2), not a height ▸r/redshift-nodes
        disp.parm("map_encoding").set("0")
        disp.parm("space_type").set("2")
        w.report.approximate('"%s": vector displacement written as a tangent-space vector map' % node.name())
    else:
        disp.parm("map_encoding").set("2")
    walker.copy_constant_parm(node, "scale", disp, "scale")
    fed = walker.feeds(node).get("displacement")
    if fed is None:
        w.report.skip('"%s": displacement has no texture to convert' % node.name())
        return disp
    _connect(w, disp, "texMap", fed, "data")
    return disp


def convert_mix(w, node: hou.Node, role: str):
    """mtlxmix -> RS Color Mix: `bg` to Input 1, `fg` to Input 2. ▸r/redshift-nodes"""
    mix = w.make("redshift::RSColorMix", node)
    _inputs_across(w, node, mix, (("bg", "input1"), ("fg", "input2")), role)
    _inputs_across(w, node, mix, (("mix", "mixAmount"),), "data")
    return mix


def convert_multiply(w, node: hou.Node, role: str):
    """mtlxmultiply -> RS Mul or RS Mul Vector, each input converted or copied."""
    mul = w.make("redshift::RSMathMul" if _is_scalar(node) else "redshift::RSMathMulVector", node)
    _inputs_across(w, node, mul, (("in1", "input1"), ("in2", "input2")), role)
    return mul


TWO_INPUT_MATH = {    # mtlx category -> (RS float node, RS vector node, (mtlx input, RS connector) pairs)
    "mtlxadd": ("redshift::RSMathAdd", "redshift::RSMathAddVector", (("in1", "input1"), ("in2", "input2"))),
    "mtlxsubtract": ("redshift::RSMathSub", "redshift::RSMathSubVector", (("in1", "input1"), ("in2", "input2"))),
    "mtlxdivide": ("redshift::RSMathDiv", "redshift::RSMathDivVector", (("in1", "input1"), ("in2", "input2"))),
    "mtlxmax": ("redshift::RSMathMax", "redshift::RSMathMaxVector", (("in1", "input1"), ("in2", "input2"))),
    "mtlxmin": ("redshift::RSMathMin", "redshift::RSMathMinVector", (("in1", "input1"), ("in2", "input2"))),
    "mtlxpower": ("redshift::RSMathPow", "redshift::RSMathPowVector", (("in1", "base"), ("in2", "exponent"))),
    "mtlxabsval": ("redshift::RSMathAbs", "redshift::RSMathAbsVector", (("in", "input"),)),
}


def _is_scalar(node: hou.Node) -> bool:
    return walker.effective_signature(node) in ("default", "float", "FA")


def convert_math(w, node: hou.Node, role: str):
    """A MaterialX math node -> the Redshift node of the same operation. ▸r/redshift-nodes"""
    scalar_type, vector_type, pairs = TWO_INPUT_MATH[materialx.kind(node)]
    made = w.make(scalar_type if _is_scalar(node) else vector_type, node)
    _inputs_across(w, node, made, pairs, role)
    return made


def convert_clamp(w, node: hou.Node, role: str):
    """mtlxclamp -> RS Change Range, clamp on; float only, a colour clamp is reported."""
    if not _is_scalar(node):
        w.report.skip('"%s" (mtlxclamp %s) has no Redshift equivalent - the input keeps '
                      "the shader's own value" % (node.name(), walker.effective_signature(node)))
        return None
    rng = w.make("redshift::RSMathRange", node)
    for mtlx_name, rs_names in (("low", ("old_min", "new_min")), ("high", ("old_max", "new_max"))):
        for rs_name in rs_names:
            walker.copy_constant_parm(node, mtlx_name, rng, rs_name)
    rng.parm("clamp").set(1)
    fed = walker.feeds(node).get("in")
    if fed is not None:
        _connect(w, rng, "input", fed, "data")
    return rng


def convert_remap(w, node: hou.Node, role: str):
    """mtlxremap -> RS Change Range, float only; a colour remap is reported."""
    signature = walker.effective_signature(node)
    if signature not in ("default", "float"):
        w.report.skip('"%s" (mtlxremap %s) has no Redshift equivalent - the input keeps '
                      "the shader's own value" % (node.name(), signature))
        return None
    rng = w.make("redshift::RSMathRange", node)
    for mtlx_name, rs_name in (("inlow", "old_min"), ("inhigh", "old_max"),
                               ("outlow", "new_min"), ("outhigh", "new_max")):
        walker.copy_constant_parm(node, mtlx_name, rng, rs_name)
    fed = walker.feeds(node).get("in")
    if fed is not None:
        _connect(w, rng, "input", fed, "data")
    return rng


def _splitter(w, node, role):
    """The RS Color Splitter for `node`'s input, built once for every channel read from it."""
    def build():
        splitter = w.make(SPLITTER, node)
        fed = walker.feeds(node).get("in")
        if fed is not None:
            _connect(w, splitter, "input", fed, "data")
        return splitter
    return w.shared((node.path(), role, SPLITTER), build)


def convert_extract(w, node: hou.Node, role: str):
    """mtlxextract -> RS Color Splitter, the channel picked as the output by `index`."""
    index_parm = node.parm("index")
    index = int(index_parm.eval()) if index_parm is not None else 0
    return (_splitter(w, node, role), max(0, min(index, 3)))


def convert_separate(w, node: hou.Node, role: str, output: int):
    """A MaterialX separate node -> RS Color Splitter, each channel's output by its index."""
    return (_splitter(w, node, role), max(0, min(output, 3)))


def convert_dot(w, node: hou.Node, role: str):
    """mtlxdot and mtlxconvert pass their input through: Redshift gets what feeds them."""
    fed = walker.feeds(node).get("in")
    return w.read(fed[0], role, fed[1]) if fed is not None else None


def convert_nothing(w, node: hou.Node, role: str):
    """A constant or a geometry input has no Redshift node: `_connect` copies a constant's value."""
    return None


def _signature_slots(node: hou.Node, name: str) -> tuple:
    """The parm names for one MaterialX input, current signature's first. ▸r/mtlx-vop-tuple-parms"""
    return ("%s_%s" % (name, walker.effective_signature(node)), name)


def _copy_signature_parm(src: hou.Node, src_name: str, dst: hou.Node, dst_name: str) -> None:
    """Copy a per-signature MaterialX input into a Redshift parm, width-aware. ▸r/mtlx-vop-tuple-parms"""
    for candidate in _signature_slots(src, src_name):
        if src.parmTuple(candidate) is not None:
            walker.copy_constant_parm(src, candidate, dst, dst_name)
            return


class RedshiftWriter(walker.Walker):
    """A MaterialX network written into a Redshift builder, each node once per output and role."""

    READERS = {    # MaterialX node type, version stripped -> writer; anything absent is reported
        "mtlxstandard_surface": _surface(
            "redshift::StandardMaterial", STANDARD_MATERIAL_PARM_MAP, (("normal", "bump_input"),)),
        "mtlxopen_pbr_surface": _surface(    # both normals take a Bump Map ▸r/redshift-nodes
            "redshift::OpenPBRMaterial", [(name, name) for name in OPENPBR_INPUTS],
            (("geometry_normal", "geometry_normal"),
             ("geometry_coat_normal", "geometry_coat_normal"))),
        "mtlximage": convert_image,
        "mtlxtiledimage": convert_tiledimage,
        "mtlxconvert": convert_dot,
        "mtlxnormalmap": convert_normalmap,
        "mtlxdisplacement": convert_displacement,
        "mtlxmix": convert_mix,
        "mtlxmultiply": convert_multiply,
        "mtlxremap": convert_remap,
        "mtlxextract": convert_extract,
        "mtlxconstant": convert_nothing,
        "mtlxdot": convert_dot,
        "mtlxclamp": convert_clamp,
        **{category: convert_math for category in TWO_INPUT_MATH},
        **{category: convert_nothing for category in GEOMETRY_TYPES},
    }
    OUTPUTS = {category: convert_separate for category in (
        "mtlxseparate2", "mtlxseparate3c", "mtlxseparate3v", "mtlxseparate4c", "mtlxseparate4v")}
    UNMAPPED = '"%s" (%s) has no Redshift equivalent - the input keeps the shader\'s own value'
    AREA = "redshift"

    def kind(self, node) -> str:
        return materialx.kind(node)


CLASSIC_TERMINAL = material.REDSHIFT_TERMINALS[0]    # `redshift_material`, the OBJ-only output the upgrade does not keep


def _bypass_dots(builder: hou.Node) -> None:
    """Remove every dot; destroying one wires its consumers to what fed it. ▸r/node-items"""
    for dot in [item for item in builder.allItems() if isinstance(item, hou.NetworkDot)]:
        try:
            dot.destroy()
        except hou.Error as exc:
            debug.event("redshift", "dot wire not carried", error=str(exc))


def upgrade_to_usd_builder(builder: hou.Node) -> hou.Node:
    """A legacy `redshift_vopnet` rebuilt as an `rs_usd_material_builder` in place. ▸r/redshift-nodes"""
    if builder.type().name() != renderers.REDSHIFT.classic_container:
        return builder
    name = builder.name()
    terminals = [c for c in builder.children()
                 if c.type().name() in material.REDSHIFT_TERMINALS]    # a legacy container may hold the classic output, a USD one, or both
    feeds = {}    # USD terminal input -> (source node name, output index); the USD terminal's own take precedence
    for terminal in sorted(terminals, key=lambda t: t.type().name() == CLASSIC_TERMINAL, reverse=True):
        for conn in terminal.inputConnections():
            if conn.inputNode() is None:    # an empty slot below a wired one is listed as a connection to nothing ▸r/redshift-nodes
                continue
            feeds[conn.outputName().replace("Bump Map", "BumpMap")] = (
                conn.inputNode().name(), conn.outputIndex())
    movers = [c for c in builder.children()
              if c.type().name() not in material.REDSHIFT_TERMINALS]
    fresh = make_redshift_builder(builder.parent(), name + "_usd")
    try:    # the container's colour and user data, which holds the row's id
        fresh.setColor(builder.color())
        fresh.setPosition(builder.position())
        for key, value in builder.userDataDict().items():
            fresh.setUserData(key, value)
    except hou.Error as exc:
        debug.event("redshift", "container look not carried", error=str(exc))
    try:    # and its interface: spare parms and container values
        nodes.apply_builder(fresh, nodes.capture_builder(builder))
    except Exception as exc:                          # noqa: BLE001
        debug.event("redshift", "container interface not carried", error=str(exc))
    _bypass_dots(builder)    # moveNodesTo takes nodes only, so a wire through a network dot would be lost with the old container
    if movers:
        hou.moveNodesTo(movers, fresh)
    terminal = material.redshift_terminal(fresh)
    for input_name, (source_name, index) in feeds.items():
        source = fresh.node(source_name)
        if source is None or terminal is None:
            continue
        try:
            terminal.setNamedInput(input_name, source, index)
        except hou.Error as exc:    # an input the USD terminal does not have (Shadow, Photon) is dropped, not fatal
            debug.event("redshift", "legacy feed not carried",
                        input=input_name, error=str(exc))
    builder.destroy()
    fresh.setName(name, unique_name=True)
    return fresh
