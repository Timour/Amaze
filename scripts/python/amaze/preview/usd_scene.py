"""The USD preview scene for every renderer: one stage per batch, written for husk to render."""
import os

import hou

import amaze
from amaze import messages
from amaze.conversion.materials import renderer_api
from amaze.core import debug, renderers, texstore, usd_files
from amaze.helpers import helpers
from amaze.preview import thumbnail_scene

RENDER_CAMERA = "/shaderBallScene/cameras/RenderCam"
BALL = "/shaderBallScene/geo/ball"    # the prim every thumbnail material is bound to
BATCH_MATERIAL = "/materials/amaze_thumb_%d"    # one per material in a batch's stage
FILE_CAMERA = "/amaze_render/camera"    # the camera a USD file's picture is taken with
FILE_LIGHT = "/amaze_render/light"    # the dome light given to a file that holds no light
FILE_FOCAL = 100.0    # a long lens, as the geometry picture's: little convergence
FLOOR_TEXTURE = {    # Octane and Redshift read no `.rat` here ▸r/octane-thumbnail ▸r/redshift-thumbnail-paths
    "Karma": "$AMAZE/scripts/python/amaze/res/img/FloorTexture.rat",
    "Octane": "$AMAZE/scripts/python/amaze/res/img/FloorTexture.exr",
    "Redshift": "$AMAZE/scripts/python/amaze/res/img/FloorTexture.exr",
}
USD_BUILDERS = (renderers.OCTANE.usd_builder,    # Octane's is wired at creation ▸r/octane-builder
                renderers.REDSHIFT.usd_builder)    # Redshift's ▸r/stage-karma-to-redshift
COPIED_WHOLE = ("subnet",) + USD_BUILDERS + (renderers.REDSHIFT.classic_container,)    # copied whole


def _karma_settings(net, preferences) -> tuple:
    """Karma CPU's render properties and ROP: (settings, rop); husk's `-o` names the image."""
    render_props = net.createNode("karmarenderproperties")
    render_props.parm("camera").set(RENDER_CAMERA)
    render_props.parm("res_mode").set("manual")
    render_props.parm("res_mode").pressButton()
    render_props.parm("resolutionx").set(preferences.rendersize)
    render_props.parm("resolutiony").deleteAllKeyframes()
    render_props.parm("resolutiony").set(preferences.rendersize)
    render_props.parm("engine").set("cpu")    # CPU, not XPU ▸r/karma-thumbnail-cost
    render_props.parm("engine").pressButton()
    render_props.parm("samplesperpixel").set(    # the CPU sample count; `pathtracedsamples` is XPU's
        preferences.karma_rendersamples)
    render_props.parm("enabledof").set(0)
    render_props.parm("enablemblur").set(0)

    rop = net.createNode("usdrender_rop")
    rop.parm("renderer").set("BRAY_HdKarma")    # Karma CPU
    rop.setFirstInput(render_props)
    rop.parm("soho_foreground").set(1)
    return render_props, rop


OCTANE_SETTINGS = "otoy::Octane"    # Octane's render settings LOP ▸r/octane-thumbnail
OCTANE_PATH_TRACING_CAP = "xn__octaneglobalmaxsamples4_jebg"    # `maxsamples4` here, not 3


def _octane_settings(net, preferences) -> tuple:
    """Octane's render settings and a USD Render ROP through its delegate, lit by the stage."""
    settings = net.createNode(OCTANE_SETTINGS)
    settings.parm("camera").set(RENDER_CAMERA)
    settings.parm("res_mode").set("manual")
    settings.parm("res_mode").pressButton()    # unlocks the height, as Karma's does
    for name in ("resolution1", "resolution2"):
        settings.parm(name).deleteAllKeyframes()
        settings.parm(name).set(preferences.rendersize)
    settings.parm("xn__octaneglobalParmKernel_wcbg").set("NT_KERN_PATHTRACING")
    settings.parm("xn__octaneglobalParmEnvironment_1kbg").set("NONE")    # the stage's own lights
    settings.parm(OCTANE_PATH_TRACING_CAP).set(preferences.octane_rendersamples)
    settings.parm("xn__octaneglobalociocolorspace_fjbg").set("ACEScg")    # as Karma's EXR
    settings.parm("disableMotionBlur").set(1)    # a still picture, as Karma's `enablemblur` 0

    rop = net.createNode("usdrender_rop")
    rop.parm("renderer").set("HdOctaneRendererPlugin")
    rop.setFirstInput(settings)
    rop.parm("soho_foreground").set(1)
    return settings, rop


REDSHIFT_SETTINGS = "redshift::1.1"    # Redshift's render settings LOP ▸r/redshift-thumbnail-paths


def _redshift_settings(net, preferences) -> tuple:
    """Redshift's render settings and a USD Render ROP through its delegate, lit by the stage."""
    settings = net.createNode(REDSHIFT_SETTINGS)
    settings.parm("RS_renderCamera").set(RENDER_CAMERA)
    settings.parm("res_mode").set("manual")
    for name in ("RS_overrideRes1", "RS_overrideRes2"):
        settings.parm(name).set(preferences.rendersize)
    settings.parm("redshiftglobalEnableAutomaticSampling").set(0)    # on, it writes no samples ▸r/render-in-session
    settings.parm("redshiftglobalUnifiedMaxSamples").set(preferences.rendersamples)
    settings.parm("rs_rendersettings_instantaneousShutter").set(1)    # Disable Motion Blur: a still
    settings.parm("redshiftglobalBlockSize").set("3")    # 512: one bucket up to 512 px, not four of 128

    rop = net.createNode("usdrender_rop")
    rop.parm("renderer").set("HdRedshiftRendererPlugin")
    rop.setFirstInput(settings)
    rop.parm("soho_foreground").set(1)
    return settings, rop


RENDER_SETTINGS = {"Karma": _karma_settings, "Octane": _octane_settings,
                   "Redshift": _redshift_settings}

LIGHT_SCALE = {"Octane": 0.5, "Redshift": 0.86}    # lights scaled to Karma's, f-stop off ▸r/octane-thumbnail
STAGE_EDIT = (    # the camera's f-stop off, as Karma's settings turn DOF off; the lights scaled
    "from pxr import UsdLux\n"
    "stage = hou.pwd().editableStage()\n"
    "stage.GetPrimAtPath(%r).GetAttribute('fStop').Set(0.0)\n"
    "for prim in stage.Traverse():\n"
    "    if prim.HasAPI(UsdLux.LightAPI):\n"
    "        intensity = UsdLux.LightAPI(prim).GetIntensityAttr()\n"
    "        intensity.Set(intensity.Get() * %r)\n")


def _edited_stage(net, upstream, renderer: str):
    """The stage as `renderer` needs it, edited after `upstream`: no depth of field, lights scaled."""
    edit = net.createNode("pythonscript", renderer.lower() + "_stage")
    edit.parm("python").set(STAGE_EDIT % (RENDER_CAMERA, LIGHT_SCALE[renderer]))
    edit.setFirstInput(upstream)
    return edit


def build_usd_scaffold(preferences, renderer="Karma"):
    """The thumbnail stage for `renderer`, built once; None with no Scene Viewer to read OCIO from."""
    ocio = thumbnail_scene.ocio_from_viewer()
    if not ocio:
        return None

    display = ocio["display"]
    view = ocio["view"]

    with hou.undos.disabler():    # the whole build, not just the container ▸r/undo-groups
        net = hou.node("/obj").createNode("lopnet")
        try:
            ref = net.createNode("reference::2.0")
            ref.parm("filepath1").set(
                amaze.package_file("res", "usd",
                                   "shaderBallScene_Simple.usd"))
            ref.parm("primpath1").set("/shaderBallScene")
            lib1 = net.createNode("materiallibrary")
            lib1.setFirstInput(
                _edited_stage(net, ref, renderer) if renderer in LIGHT_SCALE else ref)
            surf = lib1.createNode("mtlxstandard_surface")
            tex = lib1.createNode("mtlxtiledimage")
            tex.parm("file").set(FLOOR_TEXTURE[renderer])
            surf.setInput(1, tex, 0)
            surf.setGenericFlag(hou.nodeFlag.Material, True)
            lib1.parm("materials").set(1)
            lib1.parm("matnode1").set("mtlxstandard_surface1")
            lib1.parm("matpath1").set("/thumb/bg_material")
            lib1.parm("geopath1").set("/shaderBallScene/geo/plane/mesh_0")
            lib1.parm("assign1").set(1)

            render_props, rop = RENDER_SETTINGS[renderer](net, preferences)
        except Exception:
            net.destroy()    # a half-built scaffold is never returned
            raise
    return {
        "renderer": renderer,
        "net": net,
        "lib1": lib1,
        "render_props": render_props,
        "rop": rop,
        "display": display,
        "view": view,
    }


def _copied_into(lib, node, asset_id) -> list:
    """The copy of a scene material `node`, or of a loose save's list of nodes, made in `lib`."""
    curr_items = node
    if not isinstance(node, list):
        if curr_items.type().name() in COPIED_WHOLE:
            curr_items = (node,)
        elif "mtlxopen_pbr_surface" in curr_items.type().name():
            curr_items = (node,)
        else:
            curr_items = node.children()

    with debug.timed("batch", "copy nodes into lib", asset_id=str(asset_id)):
        if isinstance(node, list):    # a loose save's nodes, with their dots ▸r/node-items
            from amaze.render import nodes    # late: `render/` imports this package
            return [item for item in nodes.copy_with_dots(curr_items, lib)
                    if isinstance(item, hou.Node)]    # a dot is no material candidate
        for renderer in renderers.ALL:
            if node.type().name() == renderer.classic_container:    # its copy, as the USD builder
                return [renderer_api.api(renderer.key).classic_into(lib, node)]
        return hou.copyNodesTo(curr_items, lib)  # type: ignore


def _joined(lib, surface, displacement):
    """A new Collect in `lib` that joins `surface` and `displacement` into one material."""
    join = lib.createNode("collect")
    join.setInput(0, surface)
    join.setInput(1, displacement)
    return join


def _stage_material(lib, curr_nodes, asset_id, prim_path: str) -> str:
    """Make the material in `curr_nodes`, inside `lib`, its only entry at `prim_path`; `""` for none."""
    if curr_nodes:    # empty for a builder subnet with no children: nothing to render
        curr_nodes[0].setSelected(True)

    from amaze.render import nodes    # late, as above
    mat_node = None
    for n in curr_nodes:
        if n.type().name() in nodes.JOINS:
            n.setGenericFlag(hou.nodeFlag.Material, True)
            mat_node = n

    if mat_node is None:
        for n in curr_nodes:
            if nodes.is_loose_surface(n):    # OpenPBR too, saved loose; no join is left here
                height = next((each for each in curr_nodes if each.type().name() == "mtlxdisplacement"), None)
                if height is not None:    # joined at a subnet's output, which is not among the nodes
                    n = _joined(lib, n, height)
                n.setGenericFlag(hou.nodeFlag.Material, True)
                mat_node = n
                break
            elif ("subnet" in n.type().name()
                  or n.type().name() in USD_BUILDERS):
                n.setGenericFlag(hou.nodeFlag.Material, True)
                mat_node = n
                break

    debug.event(
        "thumb", "karma material node chosen",
        asset_id=str(asset_id),
        mat_node=mat_node.name() if mat_node else None,
        mat_type=mat_node.type().name() if mat_node else None,
        candidates=[(n.name(), n.type().name()) for n in curr_nodes],
    )
    if mat_node is not None:
        lib.parm("materials").set(1)    # ONE entry: auto-fill's extra entries never generate
        lib.parm("matnode1").set(mat_node.name())
        lib.parm("matpath1").set(prim_path)
    else:
        lib.parm("fillmaterials").pressButton()    # no recognisable material node: auto-fill
    lib.parm("assign1").set(0)    # husk binds each frame's material itself ▸r/husk-startup
    if not lib.parm("materials").evalAsInt():
        return ""
    path = lib.parm("matpath1").evalAsString()
    if path and not path.startswith("/"):    # auto-fill's entry is relative to the container
        path = lib.parm("containerpath").evalAsString().rstrip("/") + "/" + path
    return path


def _placed(lib, source, asset_id) -> list:
    """What `source` puts in `lib`: a callable builds it there, a scene node or list is copied."""
    return list(source(lib)) if callable(source) else _copied_into(lib, source, asset_id)


def _gives_no_picture(cop) -> bool:
    """Whether the COP a file parameter reads, None once it is gone, gives no picture."""
    if cop is None:
        return True
    try:
        cop.cook(force=True)    # a failed write leaves its errors on the COP until then
    except hou.OperationFailed:
        return True
    return isinstance(cop, hou.CopNode) and cop.layer() is None    # a missing file cooks without an error


def _own_expression(parm) -> bool:
    """Whether `parm` has an expression, one in backticks too, and does not only name another parm."""
    text = isinstance(parm.parmTemplate(), hou.StringParmTemplate)
    return (bool(parm.keyframes()) or (text and "`" in parm.unexpandedString())) and parm.getReferencedParm() == parm


def _has_error(node) -> bool:
    """Whether `node` has an error; a VOP's own cook evaluates no expression, so each is evaluated."""
    if node.errors() or not isinstance(node, hou.VopNode):    # this cooks it: a cook after `eval` clears
        return bool(node.errors())
    for parm in node.parms():
        if _own_expression(parm):
            parm.eval()    # raises nothing: the error stays on the node
    return bool(node.errors())


def _broken(held):
    """The first node with an error of `held` and all inside them, none it reads or holds having one."""
    failed = [node for top in held for node in (top, *top.allSubChildren())
              if not node.isInsideLockedHDA() and _has_error(node)]
    return next((node for node in failed if not any(
        other in failed for other in (*node.inputAncestors(), *node.allSubChildren()))), None)


def _own_failure(lop, held, root: str) -> str:
    """Which of the nodes `held` stops `lop`, named below the path `root`; "" when they are sound."""
    from pxr import Sdf

    from amaze.render import node_paths    # late, as above
    if lop.errors() or lop.stage() is None:
        node = _broken(held)
        return messages.USD_NODE_HAS_ERROR % _named(node, root) if node else messages.USD_NO_FILE_MADE
    read = dict.fromkeys(path for prim in lop.stage().TraverseAll() for attr in prim.GetAuthoredAttributes()
                         if attr.GetTypeName() == Sdf.ValueTypeNames.Asset and attr.Get()
                         for path in node_paths.op_paths(attr.Get().path))
    for path in read:
        cop = hou.node(path)
        if _gives_no_picture(cop):
            return messages.USD_COP_NO_PICTURE % (_named(cop, root) if cop else path.rsplit("/", 1)[-1])
    return ""


def _named(node, root: str) -> str:
    """`node` as its asset shows it: its path below `root`, a COP's in its COP network, or its name."""
    from amaze.render import cop_nodes    # late, as above
    if node.path().startswith(root + "/"):
        return node.path()[len(root) + 1:]
    top = node
    while cop_nodes.context_of(top.parent()) in cop_nodes.COP_CATEGORIES:
        top = top.parent()
    return node.name() if top == node else top.relativePathTo(node)


def _render(rop, lop, held, root: str) -> None:
    """The USD ROP `rop` writes what `lop` gives; NotWritten: `held` give none, OSError: the disk."""
    try:
        rop.render()
    except hou.OperationFailed as exc:    # raised for both: the nodes tell them apart
        errors = "\n".join(lop.errors() or rop.errors())    # read first: the asking changes them
        why = _own_failure(lop, held, root)
        if why:
            raise usd_files.NotWritten(why, error=errors) from exc
        debug.event("save", "usd not written to the disk", errors=errors)
        raise OSError(messages.USD_NOT_ON_DISK) from exc


def write_material(source, path: str, prim_name: str, asset_id, preferences) -> None:
    """What `source` places as the USD file `path`, the material its default prim; NotWritten, OSError."""
    from amaze.render import nodes    # late, as above
    with helpers.preserving_selection_and_current(), hou.undos.disabler(), \
            nodes.scratch_network("lopnet") as net:    # copyNodesTo clears the selection ▸r/node-graph
        lib = net.createNode("materiallibrary")
        placed = _placed(lib, source, asset_id)
        prim = _stage_material(lib, placed, asset_id, "/" + prim_name)
        if not prim:
            raise usd_files.NotWritten(messages.USD_NO_MATERIAL_NODE)
        texstore.resolve_parms(lib, preferences, None, os.path.dirname(path))    # `$AMAZEASSET/` beside it
        rop = net.createNode("usd_rop")
        rop.setFirstInput(lib)
        rop.parm("lopoutput").set(path)
        rop.parm("defaultprim").set("/" + prim.strip("/").split("/")[0])    # a reference names no prim
        with debug.timed("save", "write material usd", asset_id=str(asset_id)):
            _render(rop, lib, placed, (placed[0] if len(placed) == 1 else lib).path())


def write_stage(node, path: str) -> None:
    """The LOP `node`'s stage as the one USD file `path`; NotWritten for no stage or prim, OSError."""
    from amaze.render import nodes    # late, as above
    stage, held, root = node.stage(), (node, *node.inputAncestors()), node.parent().path()
    if stage is None:    # a LOP with an error has no stage
        errors = "\n".join(node.errors())    # read first, as above
        raise usd_files.NotWritten(_own_failure(node, held, root), error=errors)
    roots = [prim.GetName() for prim in stage.GetPseudoRoot().GetChildren()
             if prim.GetTypeName() != "HoudiniLayerInfo"]
    if not roots:
        raise usd_files.NotWritten(messages.USD_NO_PRIM)
    with hou.undos.disabler(), nodes.scratch_network("ropnet") as net:
        rop = net.createNode("usd")
        rop.parm("loppath").set(node.path())
        rop.parm("lopoutput").set(path)
        rop.parm("savestyle").set("flattenalllayers")    # one file, references kept ▸r/lop-setup-usd
        if len(roots) == 1:    # a reference then names no prim
            rop.parm("defaultprim").set("/" + roots[0])
        with debug.timed("save", "write setup usd", node=node.path()):
            _render(rop, node, held, root)


def write_batch(scaffold, items, out_dir: str) -> dict:
    """Write each (asset_id, source) to ONE USD file for husk, a prim each. ▸r/husk-startup"""
    net = scaffold["net"]
    render_props = scaffold["render_props"]
    rop = scaffold["rop"]
    libs = []
    prims = []
    with helpers.preserving_selection_and_current():    # copyNodesTo clears it ▸r/node-graph
        with hou.undos.disabler():    # every node operation is an undo entry ▸r/undo-groups
            try:
                upstream = scaffold["lib1"]
                for i, (asset_id, source) in enumerate(items):
                    lib = net.createNode("materiallibrary")
                    lib.setFirstInput(upstream)
                    libs.append(lib)
                    placed = _placed(lib, source, asset_id)
                    if debug.is_on():
                        debug.event("thumb", "karma material content", asset_id=str(asset_id),
                                    textures=texture_snapshot(placed))
                    prims.append(_stage_material(lib, placed, asset_id, BATCH_MATERIAL % i))
                    upstream = lib
                render_props.setFirstInput(upstream)
                rop.parm("runcommand").set(0)    # the caller starts husk, in the background
                rop.parm("savetodirectory_directory").set(out_dir)
                with debug.timed("batch", "write batch usd", materials=len(items)):
                    rop.render()
            finally:
                render_props.setFirstInput(scaffold["lib1"])
                for lib in reversed(libs):
                    lib.destroy()
    return {
        "usd": os.path.join(out_dir, rop.parm("lopoutput").evalAsString()),
        "prims": prims,
        "ball": BALL,
        "renderer": scaffold["renderer"],
        "ocio": (scaffold["display"], scaffold["view"]),
    }


def _placed_camera(camera, stage, up_axis: str) -> bool:
    """Place the Camera LOP `camera` to show all of `stage` in the 3/4 view; False: nothing to show."""
    from pxr import UsdGeom

    from amaze.render import husk_job    # late, as above
    purposes = [UsdGeom.Tokens.default_, UsdGeom.Tokens.render]
    box = UsdGeom.BBoxCache(husk_job.FIRST_FRAME, purposes).ComputeWorldBound(    # at the frame rendered
        stage.GetPseudoRoot()).ComputeAlignedRange()
    if box.IsEmpty():
        return False
    turn = thumbnail_scene.view_rotation()
    if up_axis == "Z":    # a Z-up file stands upright in the picture too
        turn = hou.hmath.buildRotate(-90.0, 0.0, 0.0) * turn
    low, high = box.GetMin(), box.GetMax()
    corners = [hou.Vector3(x, y, z) * turn for x in (low[0], high[0]) for y in (low[1], high[1])
               for z in (low[2], high[2])]
    camera.parm("focalLength").set(FILE_FOCAL)
    x, y, z = thumbnail_scene.framed(corners, camera.evalParm("horizontalAperture") * 0.5 / FILE_FOCAL)
    placed = hou.hmath.buildTranslate(x, y, z) * turn.inverted()    # out of the turned frame again
    camera.parmTuple("t").set(tuple(placed.extractTranslates()))
    camera.parmTuple("r").set(tuple(placed.extractRotates()))
    distance = z - min(corner[2] for corner in corners)    # to the farthest corner
    camera.parm("clippingRange_control").set("set")
    camera.parm("clippingRange1").set(max(distance * 0.001, 0.00001))
    camera.parm("clippingRange2").set(distance * 2.0)
    return True


def write_file_batch(path: str, out_dir: str, preferences):
    """The USD file `path` as a Karma stage for husk, camera framed on it; None: nothing to render."""
    from pxr import UsdGeom, UsdLux

    from amaze.render import nodes    # late, as above
    ocio = thumbnail_scene.ocio_from_viewer()
    if not ocio:
        return None
    with helpers.preserving_selection_and_current(), hou.undos.disabler(), \
            nodes.scratch_network("lopnet") as net:
        layer = net.createNode("sublayer")    # a Reference LOP would take one root prim ▸r/lop-setup-usd
        layer.parm("filepath1").set(path)
        stage = layer.stage()
        if stage is None:    # a file USD cannot open: the LOP has an error and no stage
            return None
        camera = layer.createOutputNode("camera")
        camera.parm("primpath").set(FILE_CAMERA)
        if not _placed_camera(camera, stage, str(UsdGeom.GetStageUpAxis(stage))):
            return None
        last = camera
        if not any(prim.HasAPI(UsdLux.LightAPI) for prim in stage.Traverse()):
            last = camera.createOutputNode("domelight")
            last.parm("primpath").set(FILE_LIGHT)
        render_props, rop = _karma_settings(net, preferences)
        render_props.parm("camera").set(FILE_CAMERA)
        render_props.setFirstInput(last)
        rop.parm("runcommand").set(0)    # the caller starts husk, in the background
        rop.parm("savetodirectory_directory").set(out_dir)
        with debug.timed("batch", "write file stage", file=path):
            rop.render()
        return {"usd": os.path.join(out_dir, rop.parm("lopoutput").evalAsString()),
                "renderer": "Karma", "ocio": (ocio["display"], ocio["view"])}


def texture_snapshot(placed) -> list:
    """Each file or COP node named under the nodes `placed`, and whether it is there."""
    from amaze.render import node_paths    # late, as above
    out = []
    try:
        for parm in (each for node in placed for each in texstore.file_parms(node)):
            path = parm.eval()
            if path:
                there = (hou.node(path[len(node_paths.OP):]) if path.startswith(node_paths.OP)
                         else texstore.files_of(path))
                out.append({"node": parm.node().name(), "parm": parm.name(), "path": path, "exists": bool(there)})
    except Exception as exc:    # a diagnosis aid never changes the outcome
        out.append({"snapshot_failed": str(exc)})
    return out
