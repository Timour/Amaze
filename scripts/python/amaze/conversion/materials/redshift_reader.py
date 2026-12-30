"""Redshift -> Karma/MaterialX conversion; anything unmapped is in the report. ▸r/rs-conversion"""

import hou

from amaze import messages
from amaze.conversion.materials import walker
from amaze.core import debug

from amaze.render import nodes

STANDARD_MATERIAL_PARM_MAP = [    # redshift::StandardMaterial -> mtlxstandard_surface; a bad name no-ops
    ("base_color", "base_color"),
    ("base_color_weight", "base"),
    ("diffuse_roughness", "diffuse_roughness"),
    ("metalness", "metalness"),
    ("refl_color", "specular_color"),
    ("refl_weight", "specular"),
    ("refl_roughness", "specular_roughness"),
    ("refl_ior", "specular_IOR"),
    ("refl_aniso", "specular_anisotropy"),
    ("refl_aniso_rotation", "specular_rotation"),
    ("refr_weight", "transmission"),
    ("refr_color", "transmission_color"),
    ("refr_roughness", "transmission_extra_roughness"),
    ("ms_amount", "subsurface"),
    ("ms_color", "subsurface_color"),
    ("ms_radius", "subsurface_radius"),
    ("ms_radius_scale", "subsurface_scale"),    # the radius distance's scalar multiplier
    ("sheen_weight", "sheen"),
    ("sheen_color", "sheen_color"),
    ("sheen_roughness", "sheen_roughness"),
    ("coat_weight", "coat"),
    ("coat_color", "coat_color"),
    ("coat_roughness", "coat_roughness"),
    ("coat_ior", "coat_IOR"),
    ("coat_aniso", "coat_anisotropy"),
    ("coat_aniso_rotation", "coat_rotation"),
    ("thinfilm_thickness", "thin_film_thickness"),    # nanometres on both; a thickness of 0 is off
    ("thinfilm_ior", "thin_film_IOR"),
    ("emission_color", "emission_color"),
    ("emission_weight", "emission"),
    ("opacity_color", "opacity"),
    ("ss_depth", "transmission_depth"),    # a distance, copied as the subsurface radius is
    ("ss_scatter_color", "transmission_scatter"),
    ("ss_phase", "transmission_scatter_anisotropy"),
    ("refr_abbe", "transmission_dispersion"),    # an Abbe number on both; 0 is off
    ("refr_thin_walled", "thin_walled"),
    ("ms_phase", "subsurface_anisotropy"),
]

OPENPBR_INPUTS = (    # redshift::OpenPBRMaterial and mtlxopen_pbr_surface: one specification, one name
    "base_weight", "base_color", "base_diffuse_roughness", "base_metalness",
    "specular_weight", "specular_color", "specular_ior", "specular_roughness",
    "specular_roughness_anisotropy", "transmission_weight", "transmission_color",
    "transmission_depth", "transmission_scatter", "transmission_scatter_anisotropy",
    "transmission_dispersion_scale", "transmission_dispersion_abbe_number",
    "subsurface_weight", "subsurface_color", "subsurface_radius", "subsurface_radius_scale",
    "subsurface_scatter_anisotropy", "fuzz_weight", "fuzz_color", "fuzz_roughness",
    "coat_weight", "coat_color", "coat_darkening", "coat_ior", "coat_roughness",
    "coat_roughness_anisotropy", "thin_film_weight", "thin_film_thickness", "thin_film_ior",
    "emission_luminance", "emission_color", "geometry_opacity", "geometry_thin_walled",
    "geometry_tangent", "geometry_coat_tangent",
)

CLASSIC_MATERIAL_PARM_MAP = [    # redshift::Material, the classic shader -> mtlxstandard_surface
    ("diffuse_color", "base_color"),
    ("diffuse_weight", "base"),
    ("diffuse_roughness", "diffuse_roughness"),
    ("refl_color", "specular_color"),
    ("refl_weight", "specular"),
    ("refl_roughness", "specular_roughness"),
    ("refl_ior", "specular_IOR"),
    ("refl_metalness", "metalness"),
    ("refl_aniso", "specular_anisotropy"),
    ("refl_aniso_rotation", "specular_rotation"),
    ("sheen_color", "sheen_color"),
    ("sheen_weight", "sheen"),
    ("sheen_roughness", "sheen_roughness"),
    ("refr_color", "transmission_color"),
    ("refr_weight", "transmission"),
    ("refr_roughness", "transmission_extra_roughness"),
    ("refr_abbe", "transmission_dispersion"),
    ("refr_thin_walled", "thin_walled"),
    ("ms_amount", "subsurface"),    # multiple-scattering layer 1 only; layers 2 and 3 are reported
    ("ms_color0", "subsurface_color"),
    ("ms_radius0", "subsurface_scale"),
    ("ms_radius_scale", "subsurface_radius"),
    ("coat_color", "coat_color"),
    ("coat_weight", "coat"),
    ("coat_roughness", "coat_roughness"),
    ("coat_ior", "coat_IOR"),
    ("emission_color", "emission_color"),
    ("emission_weight", "emission"),
    ("opacity_color", "opacity"),
]

NORMALS = {    # a shader's bump inputs: Redshift's name -> the MaterialX normal it feeds
    "mtlxstandard_surface": (("bump_input", "normal"), ("coat_bump_input", "coat_normal")),
    "mtlxopen_pbr_surface": (("geometry_normal", "geometry_normal"),
                             ("geometry_coat_normal", "geometry_coat_normal")),
}

_CLASSIC_REPORT_ONLY = (    # classic parms with no Standard Surface target, reported when not default
    ("transl_weight", 0.0, "back-lighting/translucency"),
    ("overall_color", (1.0, 1.0, 1.0), "the overall tint multiplier"),
    ("ms_weight1", 0.0, "subsurface layer 2"),
    ("ms_weight2", 0.0, "subsurface layer 3"),
    ("refr_transmittance", (1.0, 1.0, 1.0), "refraction transmittance"),
    ("refr_absorption_scale", 1.0, "absorption scale"),
    ("ss_amount", 0.0, "single-scatter subsurface"),
)

HEIGHT_FIELD = "0"    # redshift::BumpMap `inputType` is a STRING menu: this is its default
TANGENT_SPACE_NORMAL = "1"    # `2` is an object-space normal
BUMP_MAP = "redshift::BumpMap"
BUMP_SETTINGS = ("flipY", "unbiasedNormalMap", "factorInObjScale")    # its parms that are no input
SRGB, RAW = "sRGB", "Raw"    # redshift::TextureSampler `tex0_colorSpace`; "" picks by the file
RAW_COLOUR = "raw colour"    # the role of a colour map read untransformed: three channels, Raw
SAMPLER_CARRIED = frozenset({"scale", "color_multiplier", "color_offset"})    # unless wired
SAMPLER_SETTINGS = ("color_multiplier", "color_offset", "tex0_gamma",    # its parms checked by name
                    "mirrorU", "mirrorV", "wrapU", "wrapV")
DISPLACEMENT = "redshift::Displacement"
CONTROL = "parameter"    # Houdini's Promote Parameter node, in every renderer's builder
RENDERS = "Redshift"    # a Redshift shader's render mask ▸r/collect-render-mask
SHADER_TYPES = ("redshift::StandardMaterial", "redshift::OpenPBRMaterial", "redshift::Material",
                "redshift::MaterialBlender", "redshift::MaterialLayer")

COLOUR_INPUTS = frozenset({    # inputs of both MaterialX surfaces read as sRGB colour; the rest Raw
    "base_color",
    "specular_color",
    "coat_color",
    "emission_color",
    "subsurface_color",
    "sheen_color",
    "fuzz_color",
    "transmission_color",
})


SPLITTER = "redshift::RSColorSplitter"    # outR, outG, outB, outA: one output per channel
COLOR_MIX = "redshift::RSColorMix"
MIX_INPUTS = (("bg", "input1"), ("fg", "input2"))    # (MaterialX input, Redshift input), as in MATH
MIX_AMOUNT = (("mix", "mixAmount"),)
_BOTH = (("in1", "input1"), ("in2", "input2"))
MATH = {    # mtlx category -> (RS float node, RS vector node, (MaterialX input, Redshift input) pairs)
    "mtlxmultiply": ("redshift::RSMathMul", "redshift::RSMathMulVector", _BOTH),
    "mtlxadd": ("redshift::RSMathAdd", "redshift::RSMathAddVector", _BOTH),
    "mtlxsubtract": ("redshift::RSMathSub", "redshift::RSMathSubVector", _BOTH),
    "mtlxdivide": ("redshift::RSMathDiv", "redshift::RSMathDivVector", _BOTH),
    "mtlxmax": ("redshift::RSMathMax", "redshift::RSMathMaxVector", _BOTH),
    "mtlxmin": ("redshift::RSMathMin", "redshift::RSMathMinVector", _BOTH),
    "mtlxpower": ("redshift::RSMathPow", "redshift::RSMathPowVector", (("in1", "base"), ("in2", "exponent"))),
    "mtlxabsval": ("redshift::RSMathAbs", "redshift::RSMathAbsVector", (("in", "input"),)),
}
_MATH_BY_TYPE = {rs_type: (category, pairs)    # the same table read from the Redshift side
                 for category, (scalar, vector, pairs) in MATH.items() for rs_type in (scalar, vector)}


def _role(made, mtlx_name: str) -> str:
    """How a texture on `made`'s input `mtlx_name` is read: sRGB colour, raw colour or one float."""
    if mtlx_name in COLOUR_INPUTS:
        return "color"
    index = made.inputIndex(mtlx_name)    # -1 for a name the surface does not have
    return RAW_COLOUR if index >= 0 and made.inputDataTypes()[index] == "color" else "data"


def _read_input(w, fed: dict, name: str, role: str):
    """What feeds input `name` of a Redshift node, read for `role`; None when unwired."""
    return w.read(fed[name][0], role, fed[name][1]) if name in fed else None


def _inputs_across(w, rs_node, made, pairs, role) -> None:
    """Each (MaterialX input, Redshift input) of `pairs` onto `made`: what feeds it, else its value."""
    fed = walker.feeds(rs_node)
    for mtlx_name, rs_name in pairs:    # wiring first: it changes the signature whose parms get the values
        if rs_name in fed:
            w.wire(made, mtlx_name, _read_input(w, fed, rs_name, role))
    signature = walker.effective_signature(made)
    for mtlx_name, rs_name in pairs:
        held, target = rs_node.parmTuple(rs_name), walker.input_parm(made, mtlx_name, signature)
        if rs_name not in fed and held is not None and target is not None:
            walker.carry(held, target, w.report, "%s.%s" % (rs_node.name(), rs_name))


def read_math(w, rs_node, role):
    """A Redshift math node -> the MaterialX node of the same operation, by the writer's table."""
    category, pairs = _MATH_BY_TYPE[rs_node.type().name()]
    made = w.make(category, rs_node)
    _inputs_across(w, rs_node, made, pairs, role)
    return made


def read_color_mix(w, rs_node, role):
    """redshift::RSColorMix -> mtlxmix: Input 1 is `bg`, Input 2 is `fg`."""
    mix = w.make("mtlxmix", rs_node)
    _inputs_across(w, rs_node, mix, MIX_INPUTS, role)
    _inputs_across(w, rs_node, mix, MIX_AMOUNT, "data")
    return mix


def read_color_splitter(w, rs_node, role, output):
    """redshift::RSColorSplitter -> one mtlxseparate3v on its input read raw; alpha is reported."""
    if output > 2:
        w.report.skip(messages.CONVERSION_OUTPUT_UNMAPPED % (
            rs_node.name(), rs_node.outputNames()[output]))
        return None

    def build():
        separate = w.make("mtlxseparate3v", rs_node)
        _inputs_across(w, rs_node, separate, (("in", "input"),), "normal")    # three channels, Raw
        return separate
    return (w.shared((rs_node.path(), SPLITTER), build), output)


def _uv_chain(w, rs_node):
    """The UV multiply for the sampler's scale: one shared texcoord, one multiply per distinct scale."""
    held = tuple(rs_node.parmTuple("scale") or ())[:2]
    scale = walker.fitted(walker.now(held), 2) if held else (1.0, 1.0)

    def build():
        texcoord = w.shared("texcoord", lambda: w.make("mtlxtexcoord"))
        multiply = w.make("mtlxmultiply")
        multiply.setNamedInput("in1", texcoord, 0)
        if held:    # in2 defaults to 1
            walker.carry_poly(held, multiply, "in2", "vector2", w.report, rs_node.name() + ".scale")
        return (multiply, 0)
    return w.shared(("uv", "%.6g,%.6g" % scale, *(parm.path() for parm in held if walker.live(parm))), build)


def _by_second(w, made, category: str):
    """`made` into a new `category` node: (the node, its second input's parm at the width `made` has)."""
    node = w.make(category)
    w.wire(node, "in1", made)    # first: the wire sets the signature the values go on
    return node, walker.input_parm(node, "in2", walker.effective_signature(node))


def _apply_image_colorspace(image_node, role: str) -> None:
    """Set the image's signature by role: colour as sRGB, float and vector3 untransformed."""
    signature, colorspace = {
        "data": ("float", ""),
        "normal": ("vector3", ""),
        RAW_COLOUR: ("vector3", ""),
    }.get(role, ("color3", "srgb_texture"))
    image_node.parm("signature").set(signature)
    if colorspace:
        image_node.parm("filecolorspace").set(colorspace)


def _as_colour(w, image):
    """A vector3 `image` typed as a colour through mtlxconvert: a colour map read untransformed."""
    convert = w.make("mtlxconvert")
    w.wire(convert, "in", (image, 0))
    convert.parm("signature").set("vector3color3")    # after the wire, which picks an output type
    return (convert, 0)


def read_texture_sampler(w, rs_node, role):
    """redshift::TextureSampler -> mtlximage on its UV chain, then its multiplier and offset."""
    space = walker.token(w.report, rs_node, "tex0_colorSpace")
    if role == "color" and space == RAW:
        role = RAW_COLOUR
    image = w.make("mtlximage")
    walker.carry_path(rs_node, "tex0", image.parm("file"), w.report)
    _apply_image_colorspace(image, role)
    w.wire(image, "texcoord", _uv_chain(w, rs_node))
    fed = walker.feeds(rs_node)
    made = _as_colour(w, image) if role == RAW_COLOUR else (image, 0)
    for name, category, neutral in (("color_multiplier", "mtlxmultiply", 1.0), ("color_offset", "mtlxadd", 0.0)):
        held = () if name in fed else tuple(rs_node.parmTuple(name) or ())[:3]
        if any(walker.live(parm) or abs(parm.eval() - neutral) > 1e-6 for parm in held):
            node, target = _by_second(w, made, category)
            walker.carry(held, target, w.report, "%s.%s" % (rs_node.name(), name))
            made = (node, 0)
    w.shared((rs_node.path(), "settings"), lambda: walker.report_uncarried(
        w.report, rs_node, SAMPLER_CARRIED - set(fed), image, SAMPLER_SETTINGS))
    if space and (space == SRGB) != (role == "color"):    # the copy reads it the other way: named
        walker.report_uncarried(w.report, rs_node, rs_node.inputNames(), image, ("tex0_colorSpace",))
    return made


def read_maxon_noise(w, rs_node, role):
    """redshift::MaxonNoise -> a generic MaterialX fractal noise, always reported as approximated."""
    position = w.make("mtlxposition")
    fractal = w.make("mtlxfractal3d")
    fractal.setNamedInput("position", position, 0)
    w.report.approximate(messages.CONVERSION_NOISE % rs_node.name())
    return fractal


def read_bump_map(w, rs_node, role):
    """redshift::BumpMap: a height field through mtlxbump, a normal map through mtlxnormalmap."""
    kind = walker.token(w.report, rs_node, "inputType")
    fed = walker.feeds(rs_node).get("input")
    if fed is None:
        w.report.skip(messages.CONVERSION_NO_TEXTURE % (rs_node.name(), "bump map"))
    carried = {"input", "scale"}
    if kind == HEIGHT_FIELD:    # a height is one float; read as a normal it gives no relief
        made = walker.bump_from_height(
            w, w.read(fed[0], "data", fed[1]) if fed is not None else None,
            rs_node.parm("scale"), rs_node.name(), rs_node)
    else:
        made = w.make("mtlxnormalmap")
        carried.add("flipY")
        if kind == TANGENT_SPACE_NORMAL:    # a height scale like 0.001 flattens a normal map
            walker.copy_constant_parm(rs_node, "scale", made, "scale", w.report)
        if fed is not None:    # a normal map is data: Vector3, Raw
            texture = w.read(fed[0], "normal", fed[1])
            if texture is not None and walker.value(w.report, rs_node, "flipY"):    # DirectX: green is 1 - green
                for category, values in (("mtlxmultiply", (1.0, -1.0, 1.0)), ("mtlxadd", (0.0, 1.0, 0.0))):
                    node, target = _by_second(w, texture, category)
                    walker.set_values(target, values, w.report, rs_node.name() + ".flipY")
                    texture = (node, 0)
            w.wire(made, "in", texture)
    if made is not None:
        walker.report_uncarried(w.report, rs_node, carried, made, BUMP_SETTINGS)
    return made


def _normal_map(w, source, output=0):
    """A Redshift bump input as a MaterialX normal: a Bump Map's own, or a map around a texture."""
    if source.type().name() == BUMP_MAP:
        return w.read(source, "bump", output)
    return walker.normal_map(w, source, output, "normal")


def read_displacement(w, rs_node, role):
    """redshift::Displacement -> mtlxdisplacement, a Change Range rebuilt as mtlxremap."""
    disp = w.make("mtlxdisplacement")
    walker.copy_constant_parm(rs_node, "scale", disp, "scale", w.report)
    fed = walker.feeds(rs_node).get("texMap")
    height = w.read(fed[0], "data", fed[1]) if fed is not None else None
    if height is None:
        return disp
    ranges = [(name, mtlx_name, default, rs_node.parm(name)) for name, mtlx_name, default in (
        ("oldrange_min", "inlow", 0.0), ("oldrange_max", "inhigh", 1.0),
        ("newrange_min", "outlow", 0.0), ("newrange_max", "outhigh", 1.0))]
    if any(held is not None and (walker.live(held) or abs(held.eval() - default) > 1e-6)
           for _name, _mtlx, default, held in ranges):
        remap = w.make("mtlxremap")
        w.wire(remap, "in", height)    # first: the wire sets the signature the values go on
        signature = walker.effective_signature(remap)
        for name, mtlx_name, _default, held in ranges:
            if held is not None:
                walker.carry_poly((held,), remap, mtlx_name, signature, w.report,
                                  "%s.%s" % (rs_node.name(), name))
        height = (remap, 0)
    w.wire(disp, "displacement", height)
    return disp


def _displacement(w, source, output=0):
    """A Redshift Displacement input: its Displacement node's own, or one around a texture."""
    if source.type().name() == DISPLACEMENT:
        return w.read(source, "displacement", output)

    def build():
        disp = w.make("mtlxdisplacement")
        w.wire(disp, "displacement", w.read(source, "data", output))
        return (disp, 0)
    return w.shared((source.path(), output, "displacement"), build)


_RAMP_MAPPING_OUTPUT = {"0": 1, "1": 0}  # RSRamp inputMapping -> mtlxseparate2 output: Vertical V, Horizontal U
_RAMP_MAPPING_LABELS = {
    "0": "Vertical",
    "1": "Horizontal",
    "2": "Diagonal",
    "3": "Radial",
    "4": "Circular",
}


def _build_ramp_uv_driver(w, rs_node):
    """The UV driver for an unwired RSRamp as (node, output_index)."""
    mapping = str(walker.value(w.report, rs_node, "inputMapping", ""))
    if mapping not in _RAMP_MAPPING_OUTPUT:
        w.report.approximate(messages.CONVERSION_RAMP_MAPPING % (
            rs_node.name(), _RAMP_MAPPING_LABELS.get(mapping, mapping)))
    separate = w.make("mtlxseparate2")
    separate.setNamedInput("in", w.make("mtlxtexcoord"), 0)
    driver = (separate, _RAMP_MAPPING_OUTPUT.get(mapping, 1))
    if walker.value(w.report, rs_node, "inputInvert"):
        inverted = w.make("mtlxinvert")
        inverted.setNamedInput("in", *driver)
        driver = (inverted, 0)
    return driver


def read_ramp(w, rs_node, role):
    """redshift::RSRamp -> kma_rampconst; the builder must be a real Karma Material Builder."""
    try:
        node = w.make("kma_rampconst")
    except hou.Error as exc:
        w.report.skip(messages.CONVERSION_RAMP_NO_NODE % (rs_node.name(), exc))
        return None
    ramp = walker.ramp(w.report, rs_node, "ramp")
    if ramp is not None:
        node.parm("vramp" if ramp.isColor() else "framp").set(ramp)    # one slot for each kind of ramp
        if any(basis != hou.rampBasis.Linear for basis in ramp.basis()):    # the Karma ramp is linear-only
            w.report.approximate(messages.CONVERSION_GRADIENT_LINEAR % rs_node.name())
    fed = walker.feeds(rs_node)    # a wired input is converted; else the UV driver is built
    driver = _read_input(w, fed, "input", "data") if "input" in fed else _build_ramp_uv_driver(w, rs_node)
    if driver is None:
        w.report.approximate(messages.CONVERSION_RAMP_ONE_COLOUR % rs_node.name())
    w.wire(node, "t", driver)
    if str(walker.value(w.report, rs_node, "inputSource", "")) == "1":    # Alt; UV Map and Auto use UV
        w.report.approximate(messages.CONVERSION_RAMP_ALT % rs_node.name())
    return node


_LAYER_BLEND_NODES = {    # RSColorLayer blend mode -> the MaterialX node that performs it
    "0": None,               # Normal - the layer colour itself
    "2": "mtlxplus",         # Add
    "3": "mtlxminus",        # Subtract
    "4": "mtlxmultiply",     # Multiply
    "5": "mtlxdifference",   # Difference
    "6": "mtlxmax",          # Lighten
    "7": "mtlxmin",          # Darken
    "8": "mtlxscreen",       # Screen
    "11": "mtlxburn",        # Burn
    "12": "mtlxdodge",       # Dodge
    "13": "mtlxoverlay",     # Overlay
    "15": "mtlxdivide",      # Divide
}

_LAYER_BLEND_UNSUPPORTED = {    # modes MaterialX has no node for, named in the report
    "1": "Average", "9": "Hardlight", "10": "Softlight",
    "14": "Exclusion",
}

_LAYER_COUNT = 7    # how many layers an RSColorLayer exposes


def _input_or_constant(w, rs_node, fed, name, role, default, label):
    """Input `name` read for `role`, else the node's own colour as a constant; None if refused."""
    if name in fed:
        return _read_input(w, fed, name, role)
    constant, held = w.builder.createNode("mtlxconstant", label), rs_node.parmTuple(name)
    if held is None:
        walker.set_poly_parm(constant, "value", default, "color3")
    else:
        walker.carry_poly(tuple(held)[:3], constant, "value", "color3", w.report,
                          "%s.%s" % (rs_node.name(), name))
    return (constant, 0)


def read_color_layer(w, rs_node, role):
    """redshift::RSColorLayer -> a blend and a mask mix per layer; a mode with no node acts as Normal."""
    fed = walker.feeds(rs_node)
    current = _input_or_constant(w, rs_node, fed, "base_color", role, (0.0, 0.0, 0.0), "base_color")
    if current is None:
        return None

    used = 0
    for index in range(1, _LAYER_COUNT + 1):
        if not walker.value(w.report, rs_node, "layer%d_enable" % index):
            continue
        layer_node = _input_or_constant(w, rs_node, fed, "layer%d_color" % index, role,
                                        (0.0, 0.0, 0.0), "layer%d_color" % index)
        if layer_node is None:
            w.report.skip(messages.CONVERSION_LAYER_WITHOUT % (index, rs_node.name()))
            continue

        mode = str(walker.value(w.report, rs_node, "layer%d_blend_mode" % index, "0"))
        blended = layer_node
        if _LAYER_BLEND_NODES.get(mode):
            blend = w.make(_LAYER_BLEND_NODES[mode])
            names = [n for n in blend.inputNames() if n]    # compositing nodes take (fg, bg), the math ones (in1, in2) - both mean layer over result here
            if "fg" in names and "bg" in names:
                w.wire(blend, "fg", layer_node)
                w.wire(blend, "bg", current)
            else:
                w.wire(blend, names[0], current)
                w.wire(blend, names[1], layer_node)
            blended = (blend, 0)
        elif mode in _LAYER_BLEND_UNSUPPORTED:
            w.report.skip(messages.CONVERSION_LAYER_NORMAL % (
                index, rs_node.name(), _LAYER_BLEND_UNSUPPORTED[mode]))

        mask_name = "layer%d_mask" % index
        mask = rs_node.parm(mask_name)
        if mask_name not in fed and (mask is None or not walker.live(mask) and mask.eval() >= 0.999):
            current = blended          # fully opaque layer - no mix
        else:
            mix = w.make("mtlxmix")
            w.wire(mix, "fg", blended)
            w.wire(mix, "bg", current)
            if mask_name in fed:
                w.wire(mix, "mix", _read_input(w, fed, mask_name, "data"))
            else:
                walker.copy_constant_parm(rs_node, mask_name, mix, "mix", w.report)
            current = (mix, 0)
        used += 1

    debug.event("convert", "colour layer", node=rs_node.path(),
                layers=used)
    return current


def read_fresnel(w, rs_node, role):
    """redshift::Fresnel -> a facing-ratio blend: Schlick with an IOR, else the node's curve exponent."""
    fed = walker.feeds(rs_node)
    facing_node = _input_or_constant(w, rs_node, fed, "facing_color", role,
                                     (0.0, 0.0, 0.0), "fresnel_facing")
    perp_node = _input_or_constant(w, rs_node, fed, "perp_color", role,
                                   (1.0, 1.0, 1.0), "fresnel_perp")
    if facing_node is None or perp_node is None:
        return None

    ratio = w.make("mtlxfacingratio")
    inverted = w.make("mtlxsubtract")    # 1 - facingratio: the Fresnel term rises toward grazing angles
    inverted.parm("in1").set(1.0)
    inverted.setNamedInput("in2", ratio, 0)

    by_ior = bool(walker.value(w.report, rs_node, "fresnel_useior", 1))
    curve = 5.0 if by_ior else walker.value(w.report, rs_node, "user_curve", 5.0)
    term = w.make("mtlxpower")
    term.setNamedInput("in1", inverted, 0)
    term.parm("in2").set(max(float(curve), 0.001))
    if by_ior:
        ior = float(walker.value(w.report, rs_node, "ior", 1.4))
        f0 = ((ior - 1.0) / (ior + 1.0)) ** 2 if ior + 1.0 else 0.04
        for category, amount in (("mtlxmultiply", 1.0 - f0), ("mtlxadd", f0)):    # F0 + (1 - F0) * (1 - cos)^exponent
            step = w.make(category)
            step.setNamedInput("in1", term, 0)
            step.parm("in2").set(amount)
            term = step
        if walker.value(w.report, rs_node, "extinction_coeff", 0.0) > 0:
            w.report.skip(messages.CONVERSION_EXTINCTION % rs_node.name())

    mix = w.make("mtlxmix")
    w.wire(mix, "fg", perp_node)    # at grazing (term -> 1) the result is the perpendicular colour
    w.wire(mix, "bg", facing_node)
    mix.setNamedInput("mix", term, 0)
    debug.event("convert", "fresnel", node=rs_node.path(), mode="ior" if by_ior else "curve")
    return mix


def read_math_range(w, rs_node, role):
    """redshift::RSMathRange -> mtlxremap one-to-one, plus an mtlxclamp when its clamp is on."""
    remap = w.make("mtlxremap")
    _inputs_across(w, rs_node, remap, (
        ("in", "input"), ("inlow", "old_min"), ("inhigh", "old_max"),
        ("outlow", "new_min"), ("outhigh", "new_max")), role)
    if not walker.value(w.report, rs_node, "clamp"):
        return remap
    clamp = w.make("mtlxclamp")
    clamp.setNamedInput("in", remap, 0)
    signature = walker.effective_signature(clamp)
    ends = sorted(float(walker.value(w.report, rs_node, name)) for name in ("new_min", "new_max"))
    for name, value in zip(("low", "high"), ends):    # New Min is above New Max in an inverted range
        walker.set_poly_parm(clamp, name, value, signature)
    return clamp


def read_color_correction(w, rs_node, role):
    """redshift::RSColorCorrection -> hsvadjust, contrast and range nodes; contrast is approximated."""
    current = _input_or_constant(w, rs_node, walker.feeds(rs_node), "input", role,
                                 (0.0, 0.0, 0.0), "correction_input")
    if current is None:
        return None

    def changed(held, neutral) -> bool:
        return held is not None and (walker.live(held) or abs(held.eval() - neutral) > 1e-4)

    amounts = [(rs_node.parm(name), neutral) for name, neutral in (
        ("hue", 0.0), ("saturation", 1.0), ("level", 1.0))]
    if any(changed(held, neutral) for held, neutral in amounts):
        hsv = w.make("mtlxhsvadjust")
        w.wire(hsv, "in", current)
        target, named = walker.poly_parm(hsv, "amount", "vector3"), rs_node.name() + " (hue, saturation, level)"
        walker.set_values(target, [held.eval() if held is not None else neutral
                                   for held, neutral in amounts], w.report, named)
        walker.carry_channels([(held, parm) for (held, _neutral), parm in zip(amounts, target)
                               if held is not None], w.report, named)
        current = (hsv, 0)

    contrast = walker.value(w.report, rs_node, "contrast", 0.5)
    if abs(contrast - 0.5) > 1e-4:
        node = w.make("mtlxcontrast")
        w.wire(node, "in", current)
        signature = walker.effective_signature(node)    # after the wire: it picks the parms in use
        walker.set_poly_parm(node, "amount", contrast * 2.0, signature)
        walker.set_poly_parm(node, "pivot", 0.5, signature)
        w.report.approximate(messages.CONVERSION_CONTRAST % ("%.3g" % contrast, rs_node.name()))
        current = (node, 0)

    gamma = rs_node.parm("gamma")
    if changed(gamma, 1.0):
        node = w.make("mtlxrange")
        w.wire(node, "in", current)
        walker.carry_poly((gamma,), node, "gamma", walker.effective_signature(node), w.report,
                          rs_node.name() + ".gamma")
        current = (node, 0)
    return current


def read_particle_attribute(w, rs_node, role, output):
    """redshift::ParticleAttributeLookup -> mtlxgeompropvalue, a colour or a float by its output."""
    attribute = rs_node.parm("attribute")
    if attribute is None or not str(attribute.eval()).strip():
        w.report.skip(messages.CONVERSION_NO_ATTRIBUTE % rs_node.name())
        return None
    lookup = w.make("mtlxgeompropvalue")
    lookup.parm("signature").set("color3" if output == 0 else "default")    # outColor, then outScalar
    walker.copy_constant_parm(rs_node, "attribute", lookup, "geomprop", w.report)
    w.report.approximate(messages.CONVERSION_ATTRIBUTE % str(attribute.eval()).strip())
    return lookup


def _apply_glossiness_inversion(rs_node, mtlx, report) -> None:
    """Invert each roughness whose *_isGlossiness toggle is on; a textured one is reported."""
    for toggle, rs_name, mtlx_name in (
        ("refl_isGlossiness", "refl_roughness", "specular_roughness"),
        ("coat_isGlossiness", "coat_roughness", "coat_roughness"),
        ("refr_isGlossiness", "refr_roughness", "transmission_extra_roughness"),
    ):
        if not walker.value(report, rs_node, toggle):
            continue
        if mtlx_name in walker.feeds(mtlx):
            report.skip(messages.CONVERSION_GLOSSY_TEXTURE % (toggle, rs_name))
            continue
        gloss = walker.value(report, rs_node, rs_name, 0.0)
        if walker.set_values(mtlx.parmTuple(mtlx_name), (max(0.0, 1.0 - gloss),), report,
                             "%s.%s" % (rs_node.name(), rs_name)):
            report.approximate(messages.CONVERSION_GLOSSINESS % (toggle, mtlx_name))


def _surface(w, rs_node, kind, pairs, carried=()):
    """`rs_node` as a MaterialX `kind` per `pairs`; any other input in use is named in the report."""
    made = w.make(kind)
    fed = walker.feeds(rs_node)
    debug.event("convert", "shader connected inputs",
                node=rs_node.path(), inputs=list(fed))
    for rs_name, mtlx_name in pairs:
        if rs_name in fed:
            w.wire(made, mtlx_name, _read_input(w, fed, rs_name, _role(made, mtlx_name)))
        else:
            walker.copy_constant_parm(rs_node, rs_name, made, mtlx_name, w.report)
    for rs_name, mtlx_name in NORMALS[kind]:
        if rs_name in fed:
            w.wire(made, mtlx_name, _normal_map(w, *fed[rs_name]))
    walker.report_uncarried(w.report, rs_node, {rs_name for rs_name, _mtlx in pairs}
                            | {rs for rs, _mtlx in NORMALS[kind]} | set(carried), made)
    return made


def read_standard_material(w, rs_node, role):
    """redshift::StandardMaterial -> mtlxstandard_surface."""
    mtlx = _surface(w, rs_node, "mtlxstandard_surface", STANDARD_MATERIAL_PARM_MAP)
    _apply_glossiness_inversion(rs_node, mtlx, w.report)
    return mtlx


def read_openpbr_material(w, rs_node, role):
    """redshift::OpenPBRMaterial -> mtlxopen_pbr_surface, every input by its own name."""
    return _surface(w, rs_node, "mtlxopen_pbr_surface",
                    [(name, name) for name in OPENPBR_INPUTS])


def read_classic_material(w, rs_node, role):
    """redshift::Material (the classic Redshift shader) -> mtlxstandard_surface."""
    fed = walker.feeds(rs_node)    # a wired one is named by the surface's own check, the rest here
    valued = [row for row in _CLASSIC_REPORT_ONLY if row[0] not in fed]
    mtlx = _surface(w, rs_node, "mtlxstandard_surface", CLASSIC_MATERIAL_PARM_MAP,
                    [name for name, _default, _what in valued])
    _apply_glossiness_inversion(rs_node, mtlx, w.report)
    for parm_name, default, what in valued:
        held = rs_node.parmTuple(parm_name)
        if held is None:
            continue
        value = walker.now(held)
        expected = default if isinstance(default, tuple) else (default,)
        if tuple(round(float(v), 4) for v in value) != tuple(
                round(float(v), 4) for v in expected):
            w.report.skip(messages.CONVERSION_CLASSIC_SET % (
                parm_name, ", ".join("%.3g" % float(v) for v in value), what))
    for parm_name, default in (    # only the default Fresnel/BRDF modes map onto GGX + IOR
            ("refl_fresnel_mode", "3"), ("refl_brdf", "0"), ("coat_brdf", "0")):
        if str(walker.value(w.report, rs_node, parm_name, default)) != default:
            w.report.skip(messages.CONVERSION_CLASSIC_MODEL % parm_name)
    return mtlx


def _shader_input(w, fed, name):
    """A material wired into a blend's input `name`, read as a surface; None for anything else."""
    if name not in fed:
        return None
    kind = fed[name][0].type().name()
    if kind not in SHADER_TYPES:
        w.report.skip(messages.CONVERSION_BLEND_WITHOUT % (fed[name][0].name(), kind))
        return None
    return _read_input(w, fed, name, "surface")


def _blend_weight(w, rs_node, fed, name, mix) -> None:
    """A blend mask onto `mix`'s one float: a texture or a colour by its luminance, a number as it is."""
    held = rs_node.parmTuple(name)
    if name in fed:
        converted = _read_input(w, fed, name, "data")
        if converted is None:
            mix.parm("mix").set(1.0)
            return
        luminance = w.make("mtlxluminance")
        w.wire(luminance, "in", converted)
        w.wire(mix, "mix", (luminance, 0))
    elif held is not None and len(held) == 1:
        walker.copy_constant_parm(rs_node, name, mix, "mix", w.report)
    else:
        red, green, blue = walker.values(w.report, rs_node, name, (1.0, 1.0, 1.0))[:3]
        if max(red, green, blue) - min(red, green, blue) > 0.01:
            w.report.approximate(messages.CONVERSION_BLEND_LUMINANCE % (
                name, "%.2g, %.2g, %.2g" % (red, green, blue)))
        mix.parm("mix").set(max(0.0, min(1.0, 0.2126 * red + 0.7152 * green + 0.0722 * blue)))


def read_material_blend(w, rs_node, role):
    """redshift::MaterialBlender or MaterialLayer -> an mtlxmix chain; additive layers are reported."""
    fed = walker.feeds(rs_node)
    if "baseColor" not in fed:
        w.report.skip(messages.CONVERSION_BLEND_NO_BASE % rs_node.name())
        return None
    current = _shader_input(w, fed, "baseColor")
    if current is None:
        return None

    is_layer = rs_node.type().name() == "redshift::MaterialLayer"
    layers = (("layerColor", "layerMask", ""),) if is_layer else tuple(
        ("layerColor%d" % i, "blendColor%d" % i, "additiveMode%d" % i)
        for i in range(1, 7)
    )
    blended = 0
    for layer_input, blend_input, additive_parm in layers:
        layer_shader = _shader_input(w, fed, layer_input)
        if layer_shader is None:
            continue
        if additive_parm and walker.value(w.report, rs_node, additive_parm):
            w.report.approximate(messages.CONVERSION_BLEND_ADDS % (rs_node.name(), layer_input))
        mix = w.make("mtlxmix")
        if not (w.wire(mix, "fg", layer_shader) and w.wire(mix, "bg", current)):
            continue
        _blend_weight(w, rs_node, fed, blend_input, mix)
        current = (mix, 0)
        blended += 1
    debug.event("convert", "material blend", node=rs_node.path(),
                layers=blended)
    if not blended:
        w.report.approximate(messages.CONVERSION_BLEND_BASE_ONLY % rs_node.name())
    return current


class RedshiftReader(walker.Walker):
    """A Redshift network read into a MaterialX builder, each node once per output and role."""

    READERS = {
        "redshift::RSMathRange": read_math_range,
        **{rs_type: read_math for rs_type in _MATH_BY_TYPE},
        COLOR_MIX: read_color_mix,
        "redshift::RSColorLayer": read_color_layer,
        "redshift::Fresnel": read_fresnel,
        "redshift::TextureSampler": read_texture_sampler,
        "redshift::MaxonNoise": read_maxon_noise,
        "redshift::RSRamp": read_ramp,
        "redshift::RSColorCorrection": read_color_correction,
        BUMP_MAP: read_bump_map,
        DISPLACEMENT: read_displacement,
        "redshift::StandardMaterial": read_standard_material,
        "redshift::OpenPBRMaterial": read_openpbr_material,
        "redshift::Material": read_classic_material,
        "redshift::MaterialBlender": read_material_blend,
        "redshift::MaterialLayer": read_material_blend,
        CONTROL: walker.read_control,
    }
    OUTPUTS = {"redshift::ParticleAttributeLookup": read_particle_attribute,
               SPLITTER: read_color_splitter}
    REFUSED = {    # Redshift nodes MaterialX can never express, each with the reason shown
        "redshift::Flakes": "a flake generator for car paint, which MaterialX has no node for",
        "redshift::rsOSL": "an OSL node, and MaterialX reads no shader source code",
        "redshift::RSShaderSwitch": "a switch between whole networks, which MaterialX has no node for",
        "redshift::RaySwitch": "a switch by ray type, and MaterialX shades every ray one way",
        "redshift::CameraMap": "a camera projection, and a MaterialX material reads no camera",
        "redshift::WireFrame": "a wireframe shader, and MaterialX reads no primitive edges",
        "redshift::ToonMaterial": "a Toon material, and Standard Surface has no cel or outline model",
        "redshift::Hair2": "a hair shader, and Standard Surface has no hair model",
        "redshift::Volume": "a volume shader, and this conversion is for surfaces",
        "redshift::AmbientOcclusion": "an ambient-occlusion shader, not a surface material",
        "redshift::Sprite": "a sprite or cutout shader, not a surface material",
    }


def convert_redshift_container(vopnet, builder, report):
    """A rebuilt Redshift container's network as MaterialX nodes: (shader, displacement)."""
    fed = nodes.terminal_feed(vopnet, "surface", RENDERS)
    if fed is None:
        report.skip(messages.CONVERSION_NO_WIRED_SURFACE)
        return None, None
    kind = fed[0].type().name()
    if kind not in SHADER_TYPES and kind not in RedshiftReader.REFUSED:
        report.skip(messages.CONVERSION_NO_MAPPING % (fed[0].name(), kind))
        return None, None
    reader = RedshiftReader(builder, report)
    made = reader.read(fed[0], "surface", fed[1])
    if made is None:    # refused, or a blend with no convertible base; the reason is in the report
        return None, None
    shader = made[0]
    bump = nodes.terminal_feed(vopnet, "bump", RENDERS)    # the shader's own bump takes precedence
    normal = NORMALS.get(shader.type().name().split("::")[0], (("", "normal"),))[0][1]
    if bump is not None and normal not in walker.feeds(shader):
        reader.wire(shader, normal, _normal_map(reader, *bump))
    elif bump is not None:
        report.skip(messages.CONVERSION_OUTPUT_BUMP_LEFT_OUT % bump[0].name())
    disp = nodes.terminal_feed(vopnet, "displacement", RENDERS)
    displacement = _displacement(reader, *disp) if disp is not None else None
    nodes.name_after_material(shader, report.mat_name)
    return shader, displacement[0] if displacement else None    # no collect: the connector refuses one
