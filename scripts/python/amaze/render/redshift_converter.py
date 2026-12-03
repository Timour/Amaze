"""Karma -> Redshift: a MaterialX network rebuilt as a Redshift material builder. ▸r/redshift-nodes"""

from __future__ import annotations

import math

import hou

from amaze import messages
from amaze.core import debug, renderers, texstore
from amaze.helpers import wording
from amaze.render import nodes
from amaze.render.material_conversion import materialx, walker
from amaze.render.material_conversion.report import ConversionReport
from amaze.render.material_converter import (    # the forward converter's tables
    BUMP_MAP,
    COLOUR_INPUTS,
    CONTROL,
    HEIGHT_FIELD,
    NORMALS,
    OPENPBR_INPUTS,
    STANDARD_MATERIAL_PARM_MAP,
    TANGENT_SPACE_NORMAL,
)

GEOMETRY_TYPES = ("mtlxtexcoord", "mtlxtangent", "mtlxnormal", "mtlxposition")    # Redshift supplies these itself; nothing to build and nothing to report
SPLITTER = "redshift::RSColorSplitter"    # outR, outG, outB, outA: one output per channel


def make_redshift_builder(parent: hou.Node, name: str) -> hou.Node:
    """An `rs_usd_material_builder` holding one `redshift_usd_material` terminal. ▸r/redshift-nodes"""
    builder = parent.createNode(renderers.REDSHIFT.usd_builder)    # a classic one is refused by the LOP import
    builder.setName(wording.sanitize_usd_path(name), unique_name=True)
    for child in list(builder.children()):
        if child.type().name() not in nodes.REDSHIFT_TERMINALS + ("suboutput",):    # the stock terminal and the suboutput it feeds are kept; the stock shader is removed
            child.destroy()
    if nodes.redshift_terminal(builder) is None:
        builder.createNode("redshift_usd_material")
    return builder


def convert_karma_builder(source: hou.Node, parent: hou.Node, name: str, report=None):
    """A Karma container into a new Redshift builder under `parent`, as `engine.Converted`."""
    report = report if report is not None else ConversionReport(name)

    def produce(builder):
        return convert_karma_network(source, builder, report)

    made = nodes.build_material(parent, name, make_redshift_builder, produce)    # the engine reports an unwired copy
    return made._replace(report=report)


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


def _value_behind(node) -> tuple | None:
    """The value a constant or a promoted control feeds a wire, through mtlxdot; None for others."""
    for _hop in range(8):
        if node is None:
            return None
        kind = materialx.kind(node)
        if kind == "mtlxconstant":
            held = walker.input_parm(node, "value", walker.effective_signature(node))
            return tuple(held.eval()) if held is not None else None
        if kind == CONTROL:
            return walker.control_value(node)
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
    values = _value_behind(fed[0])
    held = target.parmTuple(name)
    if values and held is not None:
        walker.set_values(held, values, w.report, "%s.%s" % (fed[0].name(), name))


def _inputs_across(w, node, target, pairs, role) -> None:
    """Each (MaterialX input, Redshift input) of `pairs`: what feeds it, else its value."""
    fed = walker.feeds(node)
    for mtlx_name, rs_name in pairs:
        if mtlx_name in fed:
            _connect(w, target, rs_name, fed[mtlx_name], role)
        else:
            _copy_signature_parm(w, node, mtlx_name, target, rs_name)


def _surface(rs_type: str, pairs, normals):
    """A MaterialX surface's writer: `pairs` are (Redshift input, MaterialX input)."""
    def write(w, node, role):
        rs = w.make(rs_type, node)
        fed = walker.feeds(node)
        for rs_name, mtlx_name in pairs:
            walker.copy_constant_parm(node, mtlx_name, rs, rs_name, w.report)    # wired or not
            if mtlx_name in fed:
                _connect(w, rs, rs_name, fed[mtlx_name],
                         "color" if mtlx_name in COLOUR_INPUTS else "data")
        for normal_input, bump_input in normals:
            if normal_input in fed:
                _connect(w, rs, bump_input, fed[normal_input], "normal")
        walker.report_uncarried(w.report, node, {mtlx_name for _rs, mtlx_name in pairs}
                                | {karma for karma, _rs in normals}, rs)
        return rs
    return write


CHAIN_INPUT = {"mtlxmultiply": "in1", "mtlxadd": "in1", "mtlxsubtract": "in1",
               "mtlxrotate2d": "in", "mtlxplace2d": "texcoord"}    # where the UVs come in


def _affine(node: hou.Node) -> tuple | None:
    """The UV step of `node` as (matrix, shift), new uv = matrix uv + shift; None when it is none."""
    kind, fed = materialx.kind(node), walker.named_inputs(node)
    if kind in ("mtlxmultiply", "mtlxadd", "mtlxsubtract"):
        if "in2" in fed and _value_behind(fed["in2"]) is None:
            return None
        u, v = _pair(node, "in2", (1.0, 1.0) if kind == "mtlxmultiply" else (0.0, 0.0))
        if kind == "mtlxmultiply":
            return (u, 0.0, 0.0, v), (0.0, 0.0)
        sign = 1.0 if kind == "mtlxadd" else -1.0
        return (1.0, 0.0, 0.0, 1.0), (sign * u, sign * v)
    if kind == "mtlxrotate2d" and "amount" not in fed:    # clockwise, in degrees ▸r/rs-sampler-uv
        return _turn(-node.parm("amount").eval()), (0.0, 0.0)
    if kind == "mtlxplace2d" and not set(fed) - {"texcoord"}:
        return _place2d(node)
    return None


def _turn(degrees: float) -> tuple:
    """The counter-clockwise rotation by `degrees` as a matrix (a, b, c, d)."""
    cos, sin = math.cos(math.radians(degrees)), math.sin(math.radians(degrees))
    return (cos, -sin, sin, cos)


def _times(m: tuple, n: tuple) -> tuple:
    """The 2x2 product m n, each matrix as (a, b, c, d) row by row."""
    return (m[0] * n[0] + m[1] * n[2], m[0] * n[1] + m[1] * n[3],
            m[2] * n[0] + m[3] * n[2], m[2] * n[1] + m[3] * n[3])


def _apply(m: tuple, xy: tuple) -> tuple:
    """The matrix `m` applied to the point `xy`."""
    return (m[0] * xy[0] + m[1] * xy[1], m[2] * xy[0] + m[3] * xy[1])


def _place2d(node: hou.Node) -> tuple:
    """mtlxplace2d as (matrix, shift): it divides by scale and subtracts offset. ▸r/rs-sampler-uv"""
    pivot, scale, offset = (tuple(node.parmTuple(name).eval()) for name in ("pivot", "scale", "offset"))
    divide = (1.0 / scale[0] if scale[0] else 0.0, 0.0, 0.0, 1.0 / scale[1] if scale[1] else 0.0)
    turn = _turn(-node.parm("rotate").eval())
    if node.parm("operationorder").eval() == 0:    # SRT: rotate((uv - pivot) / scale) - offset + pivot
        matrix = _times(turn, divide)
        moved = _apply(matrix, pivot)
        return matrix, (pivot[0] - moved[0] - offset[0], pivot[1] - moved[1] - offset[1])
    matrix = _times(divide, turn)    # TRS: rotate(uv - pivot - offset) / scale + pivot
    moved = _apply(matrix, (pivot[0] + offset[0], pivot[1] + offset[1]))
    return matrix, (pivot[0] - moved[0], pivot[1] - moved[1])


def _sampler_placement(matrix: tuple, shift: tuple) -> tuple | None:
    """(scale, offset, rotate) giving uv' = matrix uv + shift on a sampler; None when none does."""
    sx = math.hypot(matrix[0], matrix[1])
    if sx < 1e-9:
        return None
    cos, sin = matrix[0] / sx, -matrix[1] / sx    # Scale * (Rotate(uv - 0.5) + 0.5 + Offset) ▸r/rs-sampler-uv
    sy = matrix[2] * sin + matrix[3] * cos
    near = 1e-6 * max(1.0, abs(sy))
    if abs(sy) < 1e-9 or abs(matrix[2] - sy * sin) > near or abs(matrix[3] - sy * cos) > near:
        return None    # a shear, or a scale along turned axes: the sampler scales after it turns
    turned = _apply((cos, -sin, sin, cos), (0.5, 0.5))
    offset = (shift[0] / sx - 0.5 + turned[0], shift[1] / sy - 0.5 + turned[1])
    return (sx, sy), offset, math.degrees(math.atan2(sin, cos))


def _placement(w, image: hou.Node, matrix: tuple, shift: tuple):
    """The image's UV chain after (matrix, shift) as sampler (scale, offset, rotate); None if not."""
    first = feeding = walker.named_inputs(image).get("texcoord")
    while feeding is not None and materialx.kind(feeding) != "mtlxtexcoord":
        step = _affine(feeding)
        if step is None:
            w.report.skip(messages.CONVERSION_PLACEMENT_NOT_CARRIED % (image.name(), feeding.name()))
            return None
        moved = _apply(matrix, step[1])
        matrix, shift = _times(matrix, step[0]), (shift[0] + moved[0], shift[1] + moved[1])
        feeding = walker.named_inputs(feeding).get(CHAIN_INPUT[materialx.kind(feeding)])
    index = feeding.parm("index") if feeding is not None else None
    if index is not None and index.eval():
        w.report.skip(messages.CONVERSION_UV_SET_NOT_CARRIED % (image.name(), index.eval()))
    placed = _sampler_placement(matrix, shift)
    if placed is None:
        w.report.skip(messages.CONVERSION_PLACEMENT_NOT_CARRIED % (
            image.name(), (first or image).name()))
    return placed


def _pair(node: hou.Node, name: str, default: tuple) -> tuple:
    """A (u, v) input's value: a wired constant's or control's when one feeds it, else its parm."""
    values = _value_behind(walker.named_inputs(node).get(name))    # a wire takes precedence
    if values is None:
        held = walker.input_parm(node, name, walker.effective_signature(node))
        values = tuple(held.eval()) if held is not None else ()
    return walker.fitted([float(value) for value in values], 2) if values else default


def convert_image(w, node: hou.Node, role: str, matrix=(1.0, 0.0, 0.0, 1.0), shift=(0.0, 0.0)):
    """mtlximage -> RS Texture Sampler, its UV chain as the sampler's placement. ▸r/redshift-nodes"""
    sampler = w.make("redshift::TextureSampler", node)
    file_parm = node.parm("file")
    if file_parm is not None:
        sampler.parm("tex0").set(texstore.raw_path(file_parm))
    colour = role == "color" and walker.effective_signature(node) in ("color3", "color4")
    sampler.parm("tex0_colorSpace").set("sRGB" if colour else "Raw")    # data types read raw, as in Karma
    placed = _placement(w, node, matrix, shift)
    if placed is not None:
        scale, offset, rotate = placed
        sampler.parmTuple("scale").set(scale)
        sampler.parmTuple("offset").set(offset)
        sampler.parm("rotate").set(rotate)
    return sampler


def convert_tiledimage(w, node: hou.Node, role: str):
    """mtlxtiledimage -> a sampler placed by uv * uvtiling - uvoffset. ▸r/rs-sampler-uv"""
    tiling, offset = _pair(node, "uvtiling", (1.0, 1.0)), _pair(node, "uvoffset", (0.0, 0.0))
    return convert_image(w, node, role, (tiling[0], 0.0, 0.0, tiling[1]), (-offset[0], -offset[1]))


def convert_normalmap(w, node: hou.Node, role: str):
    """mtlxnormalmap -> RS Bump Map in tangent-space-normal mode, `scale` across. ▸r/redshift-nodes"""
    bump = w.make("redshift::BumpMap", node)
    bump.parm("inputType").set(TANGENT_SPACE_NORMAL)
    walker.copy_constant_parm(node, "scale", bump, "scale", w.report)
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
    walker.copy_constant_parm(node, "scale", disp, "scale", w.report)
    fed = walker.feeds(node).get("displacement")
    if fed is None:
        w.report.skip('"%s": displacement has no texture to convert' % node.name())
        return disp
    _connect(w, disp, "texMap", fed, "data")
    return disp


def convert_bump(w, node: hou.Node, role: str):
    """mtlxbump -> RS Bump Map in Height Field mode, `scale` across and named as approximated."""
    bump = w.make(BUMP_MAP, node)
    bump.parm("inputType").set(HEIGHT_FIELD)
    walker.copy_constant_parm(node, "scale", bump, "scale", w.report)
    fed = walker.feeds(node).get("height")
    if fed is None:
        w.report.skip('"%s": bump has no height to convert' % node.name())
    else:
        _connect(w, bump, "input", fed, "data")
    w.report.approximate(walker.BUMP_APPROXIMATED % node.name())
    walker.report_uncarried(w.report, node, {"height", "scale"}, bump)
    return bump


def convert_mix(w, node: hou.Node, role: str):
    """mtlxmix -> RS Color Mix (`bg` Input 1, `fg` Input 2); two surfaces -> a Material Blender."""
    if role == "surface":
        return _surface_mix(w, node)
    mix = w.make("redshift::RSColorMix", node)
    _inputs_across(w, node, mix, (("bg", "input1"), ("fg", "input2")), role)
    _inputs_across(w, node, mix, (("mix", "mixAmount"),), "data")
    return mix


def _surface_mix(w, node: hou.Node):
    """A mix of two surfaces -> RS Material Blender: `bg` the base, `fg` layer 1 at the mix weight."""
    blender = w.make("redshift::MaterialBlender", node)
    _inputs_across(w, node, blender, (("bg", "baseColor"), ("fg", "layerColor1")), "surface")
    _inputs_across(w, node, blender, (("mix", "blendColor1"),), "data")
    return blender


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
            walker.copy_constant_parm(node, mtlx_name, rng, rs_name, w.report)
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
        walker.copy_constant_parm(node, mtlx_name, rng, rs_name, w.report)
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


def convert_control(w, node: hou.Node, role: str):
    """A promoted control has no Redshift node: `_connect` copies the value it holds, named here."""
    w.report.skip(messages.CONVERSION_CONTROL_NOT_CARRIED % node.name())
    return None


def _copy_signature_parm(w, src: hou.Node, src_name: str, dst: hou.Node, dst_name: str) -> None:
    """Copy a MaterialX input under the node's signature into a Redshift parm, width-aware."""
    held, target = walker.input_parm(src, src_name, walker.effective_signature(src)), dst.parmTuple(dst_name)
    if held is not None and target is not None:
        walker.set_values(target, held.eval(), w.report, "%s.%s" % (src.name(), held.name()))


class RedshiftWriter(walker.Walker):
    """A MaterialX network written into a Redshift builder, each node once per output and role."""

    READERS = {    # MaterialX node type, version stripped -> writer; anything absent is reported
        "mtlxstandard_surface": _surface(
            "redshift::StandardMaterial", STANDARD_MATERIAL_PARM_MAP,
            tuple((karma, rs) for rs, karma in NORMALS["mtlxstandard_surface"])),
        "mtlxopen_pbr_surface": _surface(    # both normals take a Bump Map ▸r/redshift-nodes
            "redshift::OpenPBRMaterial", [(name, name) for name in OPENPBR_INPUTS],
            (("geometry_normal", "geometry_normal"),
             ("geometry_coat_normal", "geometry_coat_normal"))),
        "mtlximage": convert_image,
        "mtlxtiledimage": convert_tiledimage,
        "mtlxconvert": convert_dot,
        "mtlxnormalmap": convert_normalmap,
        "mtlxbump": convert_bump,
        CONTROL: convert_control,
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


CLASSIC_TERMINAL = nodes.REDSHIFT_TERMINALS[0]    # `redshift_material`, the OBJ-only output the upgrade does not keep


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
    terminals = [node for node, _roles in nodes.terminals(builder)
                 if node.type().name() in nodes.REDSHIFT_TERMINALS]    # a legacy container may hold the classic output, a USD one, or both
    feeds = {}    # USD terminal input -> (source node name, output index); the USD terminal's own take precedence
    for terminal in sorted(terminals, key=lambda t: t.type().name() == CLASSIC_TERMINAL, reverse=True):
        for conn in terminal.inputConnections():
            if conn.inputNode() is None:    # an empty slot below a wired one is listed as a connection to nothing ▸r/redshift-nodes
                continue
            feeds[conn.outputName().replace("Bump Map", "BumpMap")] = (
                conn.inputNode().name(), conn.outputIndex())
    movers = [c for c in builder.children() if c not in terminals]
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
    terminal = nodes.redshift_terminal(fresh)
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
