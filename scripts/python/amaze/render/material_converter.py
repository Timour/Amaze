"""Redshift -> Karma/MaterialX conversion; anything unmapped is in the report. ▸r/rs-conversion"""

import hou

from amaze import messages
from amaze.core import debug
from amaze.core import texstore

from amaze.render import nodes
from amaze.render.material_conversion import walker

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
            walker.set_values(target, held.eval(), w.report, "%s.%s" % (rs_node.name(), rs_name))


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


def _uv_chain(w, scale: tuple):
    """The UV multiply for `scale`: one shared mtlxtexcoord, one mtlxmultiply per distinct scale."""
    def build():
        texcoord = w.shared("texcoord", lambda: w.make("mtlxtexcoord"))
        multiply = w.make("mtlxmultiply")
        multiply.setNamedInput("in1", texcoord, 0)
        if (not walker.set_poly_parm(multiply, "in2", scale, "vector2")
                and tuple(scale) != (1.0, 1.0)):    # in2 defaults to 1
            w.report.approximate(
                "couldn't set UV scale %.6g,%.6g on the texture-scale multiply - "
                "set its second input by hand" % scale)
        return (multiply, 0)
    return w.shared(("uv", "%.6g,%.6g" % scale), build)


def _multiply_add(w, made, factor, offset, named: str):
    """`made` times `factor` plus `offset`, at the width `made` has; a neutral one adds no node."""
    for category, values, neutral in (("mtlxmultiply", factor, 1.0), ("mtlxadd", offset, 0.0)):
        if made is not None and any(abs(value - neutral) > 1e-6 for value in values):
            node = w.make(category)
            w.wire(node, "in1", made)    # first: the wire sets the signature the values go on
            walker.set_values(walker.input_parm(node, "in2", walker.effective_signature(node)),
                              values, w.report, named)
            made = (node, 0)
    return made


def _apply_image_colorspace(image_node, role: str, report, label: str) -> None:
    """Set the image's signature by role: colour as sRGB, float and vector3 untransformed."""
    signature, colorspace = {
        "color": ("color3", "srgb_texture"),
        "data": ("float", None),
        "normal": ("vector3", None),
        RAW_COLOUR: ("vector3", None),
    }.get(role, ("color3", "srgb_texture"))
    for parm_name, value in (
        ("signature", signature),
        ("filecolorspace", colorspace),
    ):
        parm = image_node.parm(parm_name)
        if parm is None or value is None:
            continue
        try:
            parm.set(value)
        except hou.Error:
            report.approximate(
                f'{label}: could not set the texture {parm_name}={value} '
                "- it may be read in the wrong colour space"
            )


def _as_colour(w, image):
    """A vector3 `image` typed as a colour through mtlxconvert: a colour map read untransformed."""
    convert = w.make("mtlxconvert")
    w.wire(convert, "in", (image, 0))
    convert.parm("signature").set("vector3color3")    # after the wire, which picks an output type
    return (convert, 0)


def _tint(rs_node, fed: dict, name: str, neutral: float) -> tuple:
    """The sampler's colour setting `name` as three values; `neutral` when it is wired or absent."""
    held = rs_node.parmTuple(name)
    if held is None or name in fed:
        return (neutral,)
    return tuple(float(value) for value in held.eval())[:3]


def read_texture_sampler(w, rs_node, role):
    """redshift::TextureSampler -> mtlximage on its UV chain, then its multiplier and offset."""
    space = rs_node.parm("tex0_colorSpace")
    space = space.evalAsString() if space is not None else ""
    if role == "color" and space == RAW:
        role = RAW_COLOUR
    image = w.make("mtlximage")
    path_parm = rs_node.parm("tex0")
    if path_parm is not None:
        image.parm("file").set(texstore.raw_path(path_parm))
    _apply_image_colorspace(image, role, w.report, f'"{rs_node.name()}"')
    scale = (1.0, 1.0)
    scale_parm = rs_node.parmTuple("scale")
    if scale_parm is not None:
        try:
            vals = scale_parm.eval()
            if len(vals) >= 2:
                scale = (float(vals[0]), float(vals[1]))
            elif len(vals) == 1:
                scale = (float(vals[0]), float(vals[0]))
        except hou.Error:
            pass
    w.wire(image, "texcoord", _uv_chain(w, scale))
    fed = walker.feeds(rs_node)
    made = _multiply_add(w, _as_colour(w, image) if role == RAW_COLOUR else (image, 0),
                         _tint(rs_node, fed, "color_multiplier", 1.0),
                         _tint(rs_node, fed, "color_offset", 0.0), rs_node.name() + "'s colour")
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
    w.report.approximate(
        f'"{rs_node.name()}" (redshift::MaxonNoise) has no MaterialX equivalent - '
        "substituted a generic fractal noise; review visually, it will not match exactly"
    )
    return fractal


def read_bump_map(w, rs_node, role):
    """redshift::BumpMap: a height field through mtlxbump, a normal map through mtlxnormalmap."""
    input_type = rs_node.parm("inputType")
    kind = input_type.evalAsString() if input_type is not None else ""
    fed = walker.feeds(rs_node).get("input")
    if fed is None:
        w.report.skip(f'"{rs_node.name()}": bump map has no texture input to convert')
    carried = {"input", "scale"}
    if kind == HEIGHT_FIELD:    # a height is one float; read as a normal it gives no relief
        scale = rs_node.parm("scale")
        made = walker.bump_from_height(
            w, w.read(fed[0], "data", fed[1]) if fed is not None else None,
            scale.eval() if scale is not None else 1.0, rs_node.name(), rs_node)
    else:
        made = w.make("mtlxnormalmap")
        carried.add("flipY")
        if kind == TANGENT_SPACE_NORMAL:    # a height scale like 0.001 flattens a normal map
            walker.copy_constant_parm(rs_node, "scale", made, "scale", w.report)
        if fed is not None:    # a normal map is data: Vector3, Raw
            texture, flip = w.read(fed[0], "normal", fed[1]), rs_node.parm("flipY")
            if flip is not None and flip.eval():    # a DirectX map: green is 1 - green
                texture = _multiply_add(w, texture, (1.0, -1.0, 1.0), (0.0, 1.0, 0.0),
                                        rs_node.name() + ".flipY")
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
    defaults = (("oldrange_min", 0.0), ("oldrange_max", 1.0),
                ("newrange_min", 0.0), ("newrange_max", 1.0))
    ranges = {}
    for pname, default in defaults:
        parm = rs_node.parm(pname)
        ranges[pname] = parm.eval() if parm is not None else default
    fed = walker.feeds(rs_node).get("texMap")
    height = w.read(fed[0], "data", fed[1]) if fed is not None else None
    if height is None:
        return disp
    if any(abs(ranges[p] - d) > 1e-6 for p, d in defaults):    # oldrange -> in, newrange -> out
        remap = w.make("mtlxremap")
        wired = w.wire(remap, "in", height)    # first: the wire sets the signature the values go on
        signature = walker.effective_signature(remap)
        ok = all([walker.set_poly_parm(remap, base, ranges[key], signature) for base, key in (
            ("inlow", "oldrange_min"), ("inhigh", "oldrange_max"),
            ("outlow", "newrange_min"), ("outhigh", "newrange_max"))]) and wired
        if wired:
            height = (remap, 0)
        if not ok:
            w.report.approximate(
                f'"{rs_node.name()}" uses a Change Range remap that '
                "couldn't be fully rebuilt as mtlxremap - check the remap "
                "node's values (or displacement levels) by hand"
            )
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
    """The UV driver for an unwired RSRamp as (node, output_index), or None if it cannot be built."""
    mapping = ""
    parm = rs_node.parm("inputMapping")
    if parm is not None:
        try:
            mapping = str(parm.eval())
        except hou.Error:
            mapping = ""
    out_index = _RAMP_MAPPING_OUTPUT.get(mapping)
    if out_index is None:
        w.report.approximate(
            f'"{rs_node.name()}" (RSRamp) uses a '
            f"{_RAMP_MAPPING_LABELS.get(mapping, mapping)} input mapping - "
            "MaterialX has no direct equivalent, so the ramp is driven by "
            "V instead; adjust by hand if it matters"
        )
        out_index = 1
    try:
        texcoord = w.make("mtlxtexcoord")
        separate = w.make("mtlxseparate2")
        separate.setNamedInput("in", texcoord, 0)
    except hou.Error:
        w.report.skip(
            f'"{rs_node.name()}" (RSRamp): could not build the UV driver - '
            "wire the ramp's input by hand"
        )
        return None
    driver = (separate, out_index)
    invert = rs_node.parm("inputInvert")
    try:
        if invert is not None and invert.eval():
            inv = w.make("mtlxinvert")
            inv.setNamedInput("in", separate, out_index)
            driver = (inv, 0)
    except hou.Error:
        w.report.approximate(
            f'"{rs_node.name()}" (RSRamp) has Invert Input enabled - it '
            "couldn't be reproduced; flip the ramp by hand"
        )
    return driver


def read_ramp(w, rs_node, role):
    """redshift::RSRamp -> kma_rampconst; the builder must be a real Karma Material Builder."""
    ramp = None
    src_parm = rs_node.parm("ramp")
    if src_parm is not None:
        try:
            ramp = src_parm.evalAsRamp()
        except hou.Error:
            ramp = None

    try:
        node = w.make("kma_rampconst")
    except hou.Error as exc:
        w.report.skip(
            f'"{rs_node.name()}" (RSRamp): the Karma ramp node could not '
            f"be created here ({exc}) - rebuild the ramp by hand"
        )
        return None

    is_color = True    # colour ramps use `vramp`, float ramps use `framp`
    if ramp is not None:
        try:
            values = ramp.values()
            if values:
                is_color = isinstance(values[0], (tuple, list))
        except hou.Error:
            pass
    if ramp is not None:
        target = "vramp" if is_color else "framp"
        parm = node.parm(target)
        if parm is not None:
            try:
                parm.set(ramp)
            except hou.Error:
                w.report.approximate(
                    f'"{rs_node.name()}" (RSRamp): the gradient could not '
                    "be copied - rebuild the ramp by hand"
                )
        try:
            if any(b != hou.rampBasis.Linear for b in ramp.basis()):    # the Karma ramp is linear-only
                w.report.approximate(
                    f'"{rs_node.name()}" (RSRamp) uses non-linear knot '
                    "interpolation - the Karma ramp only supports Linear, "
                    "so the gradient is rebuilt as linear"
                )
        except (hou.Error, AttributeError):
            pass

    fed = walker.feeds(rs_node)    # a wired input is converted; else the UV driver is built
    driver = (_read_input(w, fed, "input", "data") if "input" in fed
              else _build_ramp_uv_driver(w, rs_node))
    if driver is not None:
        w.wire(node, "t", driver)
    else:
        w.report.approximate(
            f'"{rs_node.name()}" (RSRamp): nothing drives the gradient - '
            "wire the ramp's t input by hand or it reads flat"
        )

    source = rs_node.parm("inputSource")    # "Alt" has no MaterialX equivalent; UV Map and Auto use UV
    try:
        if source is not None and str(source.eval()) == "1":
            w.report.approximate(
                f'"{rs_node.name()}" (RSRamp) uses the "Alt" input source '
                "- no Karma equivalent, so it is driven by UV instead"
            )
    except hou.Error:
        pass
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


def _constant_color(w, values, name="layer_color"):
    """A colour constant as a (node, output), for feeding blend inputs."""
    const = w.builder.createNode("mtlxconstant", name)
    walker.set_poly_parm(const, "value", tuple(values)[:3], "color3")
    return (const, 0)


def _input_or_constant(w, rs_node, fed, name, role, default, label):
    """Input `name` read for `role`, else the node's own colour as a constant; None if refused."""
    if name in fed:
        return _read_input(w, fed, name, role)
    parm = rs_node.parmTuple(name)
    return _constant_color(w, parm.eval() if parm else default, label)


def read_color_layer(w, rs_node, role):
    """redshift::RSColorLayer -> a blend and a mask mix per layer; a mode with no node acts as Normal."""
    fed = walker.feeds(rs_node)
    current = _input_or_constant(w, rs_node, fed, "base_color", role, (0.0, 0.0, 0.0), "base_color")
    if current is None:
        return None

    used = 0
    for index in range(1, _LAYER_COUNT + 1):
        enable = rs_node.parm("layer%d_enable" % index)
        if enable is None or not enable.eval():
            continue
        layer_node = _input_or_constant(w, rs_node, fed, "layer%d_color" % index, role,
                                        (0.0, 0.0, 0.0), "layer%d_color" % index)
        if layer_node is None:
            w.report.skip(
                "colour layer %d's input could not be converted - "
                "the layer was dropped" % index
            )
            continue

        mode_parm = rs_node.parm("layer%d_blend_mode" % index)
        mode = str(mode_parm.eval()) if mode_parm is not None else "0"
        blended = layer_node
        if mode in _LAYER_BLEND_NODES and _LAYER_BLEND_NODES[mode]:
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
            w.report.skip(
                'colour layer %d uses blend mode "%s", which MaterialX '
                "has no node for - converted as Normal"
                % (index, _LAYER_BLEND_UNSUPPORTED[mode])
            )

        mask_name = "layer%d_mask" % index
        mask_parm = rs_node.parm(mask_name)
        mask_value = float(mask_parm.eval()) if mask_parm is not None else 1.0
        if mask_name not in fed and mask_value >= 0.999:
            current = blended          # fully opaque layer - no mix
        else:
            mix = w.make("mtlxmix")
            w.wire(mix, "fg", blended)
            w.wire(mix, "bg", current)
            if mask_name in fed:
                w.wire(mix, "mix", _read_input(w, fed, mask_name, "data"))
            else:
                mix_parm = mix.parm("mix")
                if mix_parm is not None:
                    mix_parm.set(mask_value)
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
    in1 = inverted.parm("in1")
    if in1 is not None:
        in1.set(1.0)
    inverted.setNamedInput("in2", ratio, 0)

    use_ior = rs_node.parm("fresnel_useior")
    curve = rs_node.parm("user_curve")
    exponent = 5.0
    if use_ior is not None and not use_ior.eval() and curve is not None:
        exponent = max(float(curve.eval()), 0.001)
    power = w.make("mtlxpower")
    power.setNamedInput("in1", inverted, 0)
    in2 = power.parm("in2")
    if in2 is not None:
        in2.set(exponent)

    term = power
    if use_ior is None or use_ior.eval():
        ior_parm = rs_node.parm("ior")
        ior = float(ior_parm.eval()) if ior_parm is not None else 1.4
        f0 = ((ior - 1.0) / (ior + 1.0)) ** 2 if ior + 1.0 else 0.04
        scaled = w.make("mtlxmultiply")    # F = F0 + (1 - F0) * (1 - cos)^exponent
        scaled.setNamedInput("in1", power, 0)
        scaled_in2 = scaled.parm("in2")
        if scaled_in2 is not None:
            scaled_in2.set(1.0 - f0)
        biased = w.make("mtlxadd")
        biased.setNamedInput("in1", scaled, 0)
        biased_in2 = biased.parm("in2")
        if biased_in2 is not None:
            biased_in2.set(f0)
        term = biased
        if rs_node.parm("extinction_coeff") is not None and \
                float(rs_node.parm("extinction_coeff").eval()) > 0:
            w.report.skip(
                "the Fresnel node's extinction coefficient (metallic "
                "medium) has no MaterialX facing-ratio equivalent"
            )

    mix = w.make("mtlxmix")
    w.wire(mix, "fg", perp_node)    # at grazing (term -> 1) the result is the perpendicular colour
    w.wire(mix, "bg", facing_node)
    mix.setNamedInput("mix", term, 0)
    debug.event("convert", "fresnel", node=rs_node.path(),
                mode="ior" if (use_ior is None or use_ior.eval()) else "curve")
    return mix


def read_math_range(w, rs_node, role):
    """redshift::RSMathRange -> mtlxremap one-to-one, plus an mtlxclamp when its clamp is on."""
    remap = w.make("mtlxremap")
    _inputs_across(w, rs_node, remap, (
        ("in", "input"), ("inlow", "old_min"), ("inhigh", "old_max"),
        ("outlow", "new_min"), ("outhigh", "new_max")), role)
    result = remap
    clamp_parm = rs_node.parm("clamp")
    if clamp_parm is not None and clamp_parm.eval():
        clamp = w.make("mtlxclamp")
        clamp.setNamedInput("in", remap, 0)
        signature = walker.effective_signature(clamp)
        new_min, new_max = rs_node.parm("new_min"), rs_node.parm("new_max")
        if new_min is not None:
            walker.set_poly_parm(clamp, "low", float(new_min.eval()), signature)
        if new_max is not None:
            walker.set_poly_parm(clamp, "high", float(new_max.eval()), signature)
        result = clamp
    return result


def read_color_correction(w, rs_node, role):
    """redshift::RSColorCorrection -> hsvadjust, contrast and range nodes; contrast is approximated."""
    current = _input_or_constant(w, rs_node, walker.feeds(rs_node), "input", role,
                                 (0.0, 0.0, 0.0), "correction_input")
    if current is None:
        return None

    def _value(name, default):
        parm = rs_node.parm(name)
        try:
            return float(parm.eval()) if parm is not None else default
        except hou.Error:
            return default

    hue = _value("hue", 0.0)
    saturation = _value("saturation", 1.0)
    level = _value("level", 1.0)
    if (hue, saturation, level) != (0.0, 1.0, 1.0):
        hsv = w.make("mtlxhsvadjust")
        w.wire(hsv, "in", current)
        walker.set_poly_parm(hsv, "amount", (hue, saturation, level), "vector3")
        current = (hsv, 0)

    contrast = _value("contrast", 0.5)
    if abs(contrast - 0.5) > 1e-4:
        node = w.make("mtlxcontrast")
        w.wire(node, "in", current)
        amount = node.parm("amount")
        pivot = node.parm("pivot")
        if amount is not None:
            amount.set(contrast * 2.0)
        if pivot is not None:
            pivot.set(0.5)
        w.report.approximate(
            "colour-correction contrast %.3g mapped onto MaterialX's "
            "contrast around a 0.5 pivot - the two curves are not "
            "identical" % contrast
        )
        current = (node, 0)

    gamma = _value("gamma", 1.0)
    if abs(gamma - 1.0) > 1e-4:
        node = w.make("mtlxrange")
        w.wire(node, "in", current)
        gamma_parm = node.parm("gamma")
        if gamma_parm is not None:
            gamma_parm.set(gamma)
        current = (node, 0)
    return current


def read_particle_attribute(w, rs_node, role, output):
    """redshift::ParticleAttributeLookup -> mtlxgeompropvalue, a colour or a float by its output."""
    attribute = rs_node.parm("attribute")
    name = str(attribute.eval()).strip() if attribute is not None else ""
    if not name:
        w.report.skip(
            "a particle-attribute lookup has no attribute name set"
        )
        return None
    lookup = w.make("mtlxgeompropvalue")
    signature = lookup.parm("signature")
    if signature is not None:
        try:
            signature.set("color3" if output == 0 else "default")    # outColor, then outScalar
        except hou.Error:
            pass
    prop = lookup.parm("geomprop")
    if prop is not None:
        prop.set(name)
    w.report.approximate(
        'particle attribute "%s" reads through mtlxgeompropvalue - it '
        "resolves only where the geometry actually carries that "
        "attribute" % name
    )
    return lookup


def _apply_glossiness_inversion(rs_node, mtlx, report) -> None:
    """Invert each roughness whose *_isGlossiness toggle is on; a textured one is reported."""
    for toggle, mtlx_name in (
        ("refl_isGlossiness", "specular_roughness"),
        ("coat_isGlossiness", "coat_roughness"),
        ("refr_isGlossiness", "transmission_extra_roughness"),
    ):
        parm = rs_node.parm(toggle)
        if parm is None or not parm.eval():
            continue
        target = mtlx.parm(mtlx_name)
        if target is None:
            continue
        if mtlx_name in walker.feeds(mtlx):
            report.skip(
                '"%s" is on and "%s" is textured - the glossiness->'
                "roughness inversion was NOT applied to the texture"
                % (toggle, mtlx_name)
            )
            continue
        if walker.set_values(target.tuple(), (max(0.0, 1.0 - float(target.eval())),), report,
                             "%s.%s" % (mtlx.name(), mtlx_name)):
            report.approximate('"%s" was on - "%s" inverted to roughness' % (toggle, mtlx_name))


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
        parm = rs_node.parmTuple(parm_name)
        if parm is None:
            continue
        try:
            value = parm.eval()
        except hou.Error:
            continue
        expected = default if isinstance(default, tuple) else (default,)
        if tuple(round(float(v), 4) for v in value) != tuple(
                round(float(v), 4) for v in expected):
            w.report.skip(
                '"%s" is set (%s) - %s has no Standard Surface '
                "equivalent and was not converted"
                % (parm_name, ", ".join("%.3g" % float(v) for v in value),
                   what)
            )
    for parm_name, default, what in (    # only the default Fresnel/BRDF modes map onto GGX + IOR
        ("refl_fresnel_mode", "3", "reflection Fresnel mode"),
        ("refl_brdf", "0", "reflection BRDF"),
        ("coat_brdf", "0", "coat BRDF"),
    ):
        parm = rs_node.parm(parm_name)
        if parm is not None and str(parm.eval()) != default:
            w.report.skip(
                '"%s" is not the default - %s cannot be reproduced '
                "exactly by Standard Surface's GGX model"
                % (parm_name, what)
            )
    return mtlx


def _shader_input(w, fed, name):
    """A material wired into a blend's input `name`, read as a surface; None for anything else."""
    if name not in fed:
        return None
    kind = fed[name][0].type().name()
    if kind not in SHADER_TYPES:
        w.report.skip("%s feeds a material blend but has no conversion mapping" % kind)
        return None
    return _read_input(w, fed, name, "surface")


def _blend_weight(w, rs_node, fed, name):
    """A blend mask as mtlxmix's float, by luminance: ((node, out), None) or (None, weight)."""
    if name in fed:
        converted = _read_input(w, fed, name, "data")
        if converted is None:
            return None, 1.0
        lum = w.make("mtlxluminance")
        w.wire(lum, "in", converted)
        return (lum, 0), None
    parm = rs_node.parmTuple(name)
    values = tuple(float(v) for v in parm.eval())[:3] if parm else (1.0,)
    if len(values) == 3:
        if max(values) - min(values) > 0.01:
            w.report.approximate(
                'blend colour "%s" is not grey (%s) - MaterialX mixes '
                "surfaces by a single weight, so its luminance was used"
                % (name, ", ".join("%.2g" % v for v in values))
            )
        weight = 0.2126 * values[0] + 0.7152 * values[1] + 0.0722 * values[2]
    else:
        weight = values[0] if values else 1.0
    return None, weight


def read_material_blend(w, rs_node, role):
    """redshift::MaterialBlender or MaterialLayer -> an mtlxmix chain; additive layers are reported."""
    fed = walker.feeds(rs_node)
    if "baseColor" not in fed:
        w.report.skip(
            "a material blend has no base material connected - nothing "
            "to convert"
        )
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
        weight_node, weight_value = _blend_weight(w, rs_node, fed, blend_input)
        if additive_parm:
            additive = rs_node.parm(additive_parm)
            if additive is not None and additive.eval():
                w.report.approximate(
                    "layer %s is ADDITIVE - MaterialX's surface mix "
                    "interpolates rather than sums, so it converted as "
                    "a blend" % layer_input
                )
        mix = w.make("mtlxmix")
        if not (w.wire(mix, "fg", layer_shader) and w.wire(mix, "bg", current)):
            continue
        if weight_node is not None:
            w.wire(mix, "mix", weight_node)
        else:
            mix_parm = mix.parm("mix")
            if mix_parm is not None:
                mix_parm.set(max(0.0, min(1.0, float(weight_value))))
        current = (mix, 0)
        blended += 1
    debug.event("convert", "material blend", node=rs_node.path(),
                layers=blended)
    if not blended:
        w.report.approximate(
            "a material blend had no convertible layers - only its base "
            "material was converted"
        )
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
        "redshift::Flakes":
            "a procedural metallic-flake generator (car paint) - it "
            "perturbs the specular normal with its own flake distribution, "
            "which MaterialX has no node for; approximating it with noise "
            "would invent a different look rather than convert this one",
        "redshift::rsOSL":
            "an OSL node - its behaviour lives in shader source code, "
            "which has no parameter-level equivalent to convert",
        "redshift::RSShaderSwitch":
            "a shader switch selects between whole networks at render "
            "time; MaterialX has no runtime switch, so the chosen branch "
            "would have to be baked in by hand",
        "redshift::RaySwitch":
            "a ray switch feeds different shading to camera, reflection "
            "and refraction rays - MaterialX shades one way for all rays",
        "redshift::CameraMap":
            "camera-projected mapping depends on a scene camera, which a "
            "material-level MaterialX graph cannot reference",
        "redshift::WireFrame":
            "wireframe shading needs primitive-edge data MaterialX does "
            "not expose",
        "redshift::ToonMaterial":
            "a non-photorealistic Toon material - MaterialX Standard "
            "Surface has no cel/outline model, so there is nothing "
            "faithful to convert it to",
        "redshift::Hair2":
            "a hair shader - Standard Surface has no hair BSDF (Karma's "
            "own kma_fur would be the target, not standard_surface)",
        "redshift::Volume":
            "a volume shader - this converter handles surfaces only",
        "redshift::AmbientOcclusion":
            "an ambient-occlusion utility shader, not a surface material",
        "redshift::Sprite":
            "a sprite/cutout shader, not a surface material",
    }
    REFUSED_LINE = '"%s": %s'


def convert_redshift_container(vopnet, builder, report):
    """A rebuilt Redshift container's network as MaterialX nodes: (shader, displacement)."""
    fed = nodes.terminal_feed(vopnet, "surface", RENDERS)
    if fed is None:
        report.skip(messages.CONVERSION_NO_WIRED_SURFACE)
        return None, None
    kind = fed[0].type().name()
    if kind not in SHADER_TYPES and kind not in RedshiftReader.REFUSED:
        report.skip(f"shader is {kind}, which has no conversion mapping yet")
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
