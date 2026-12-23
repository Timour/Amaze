import functools
import os
import shutil
import tempfile
import hou

from amaze.core import debug, guard, library_db, library_files
from amaze.core import material
from amaze.core import renderers
import amaze
from amaze.core import tile_icons
from amaze.render import husk_job
from amaze.render import nodes
from amaze.render.material_conversion import engine as conversion_engine
from amaze import messages
from amaze import preview
from amaze.prefs import prefs
from amaze.helpers import helpers, hostos


def _leaves_no_trace(method):
    """Run `method` in one undo disabler, the selection put back: its nodes leave no trace."""
    @functools.wraps(method)
    def run(*args, **kwargs):
        with helpers.preserving_selection_and_current(), hou.undos.disabler():    # ▸r/undo-groups
            return method(*args, **kwargs)
    return run


def render_operation():
    """The Esc and progress operation of a render in Houdini: one tile's, or a pass over many."""
    return hou.InterruptableOperation("Rendering", "Performing Tasks", open_interrupt_dialog=True)


def _shading_menu():
    """The flipbook ROP's shading menu as this Houdini ships it, read off the node type."""
    return hou.ropNodeTypeCategory().nodeTypes()["flipbook"].parmTemplateGroup().find("shadingmode")


def shading_options() -> list:
    """The flipbook ROP's shading choices as Preferences rows, {text, value} per menu item."""
    menu = _shading_menu()
    return [{"text": label, "value": token}
            for token, label in zip(menu.menuItems(), menu.menuLabels())]


def shading_token(stored: str) -> str:
    """`stored` when it is one of the flipbook ROP's shading tokens, else the default."""
    return stored if stored in _shading_menu().menuItems() else prefs.GEOMETRY_SHADING


def _imported_into(handler, mat, refused: list, library) -> list:
    """`mat` imported into the batch stage's `library` LOP: the nodes made, [] with the reason kept."""
    ok, reason, created = handler.import_asset_to_scene(mat, context_node=library, verify=False)
    if not ok and reason:
        refused.append(reason)
    return created


def stage_source(handler, mat, refused: list, handlers: list):
    """What a stage places for `mat`: built in its library LOP, else the /mat import; None for neither."""
    if "lop" in handler.import_targets(mat):    # built once, in the stage
        return functools.partial(_imported_into, handler, mat, refused)
    ok, reason, _created = handler.import_asset_to_scene(mat, target="mat")
    handlers.append(handler)    # a /mat-only container: copied into the stage, then cleaned up
    if not ok and reason:
        refused.append(reason)
    return handler.builder_node if ok else None


def usd_renderer(mat) -> str:
    """`Karma`, `Octane` or `Redshift`: the husk a material renders in; "" for a renderer with none."""
    if renderers.is_karma(mat.renderer):
        return "Karma"
    for name in ("Octane", "Redshift"):
        if name in str(mat.renderer):
            return name
    return ""


class ThumbNailRenderer:
    def __init__(self, preferences: prefs.Prefs) -> None:
        self._preferences = preferences  # the caller's own Prefs, not reloaded here

    def _user(self) -> str:
        """The library's selected user, whom every picture this renderer writes is by."""
        return library_db.user(self._preferences)

    @staticmethod
    def render_batch(preferences, renderer: str, items) -> bool:
        """Every (asset_id, node) in ONE background husk, a frame each; False if none can start."""
        items = [(str(asset_id), node) for asset_id, node in items if node is not None]
        if not items:
            return False
        try:
            scaffold = preview.build_usd_scaffold(preferences, renderer)    # one stage for the whole batch
        except hou.Error as exc:    # a renderer this Houdini lacks cannot create its settings node
            debug.exception("thumbnail stage", exc, renderer=renderer, materials=len(items))
            return False
        if scaffold is None:    # no Scene Viewer to read OCIO from
            return False
        job_dir = tempfile.mkdtemp(prefix="amaze_thumbs_",
                                   dir=hou.getenv("HOUDINI_TEMP_DIR") or None)
        try:
            batch = preview.write_batch(scaffold, items, job_dir)
        except hou.Error as exc:
            debug.exception("thumbnail batch", exc, renderer=renderer, materials=len(items))
            shutil.rmtree(job_dir, ignore_errors=True)
            return False
        except BaseException:
            shutil.rmtree(job_dir, ignore_errors=True)    # not handled here, but the folder is still removed
            raise
        finally:
            with hou.undos.disabler():    # a bare destroy brings the scaffold back on Ctrl+Z
                scaffold["net"].destroy()
        frames = [(asset_id, tile_icons.thumbnail_path(preferences, asset_id, nodes.MATERIALS))
                  for (asset_id, _node), prim in zip(items, batch["prims"]) if prim]
        batch["prims"] = [prim for prim in batch["prims"] if prim]
        batch["user"] = library_db.user(preferences)    # who the pictures are by
        if not frames:    # no material node in any of them
            shutil.rmtree(job_dir, ignore_errors=True)
            return False
        husk_job.jobs.submit(husk_job.HuskJob(batch, job_dir, frames),
                             blocking=not hou.isUIAvailable())
        return True

    @staticmethod
    def render_usd_file(preferences, path: str, key: str, png: str, put=None) -> bool:
        """`path` rendered by Karma in a background husk into `png`; False when none can start."""
        job_dir = tempfile.mkdtemp(prefix="amaze_thumbs_",
                                   dir=hou.getenv("HOUDINI_TEMP_DIR") or None)
        batch = None
        try:
            batch = preview.write_file_batch(path, job_dir, preferences)
        except hou.Error as exc:    # a file Houdini cannot load, or a stage it cannot write
            debug.exception("file stage", exc, file=path)
        finally:
            if batch is None:
                shutil.rmtree(job_dir, ignore_errors=True)
        if batch is None:    # no Scene Viewer to read OCIO from, or nothing in the file to show
            return False
        batch["user"], batch["put"] = library_db.user(preferences), put
        husk_job.jobs.submit(husk_job.HuskJob(batch, job_dir, [(key, png)]),
                             blocking=not hou.isUIAvailable())
        return True

    @staticmethod
    def render_assets(preferences, mats) -> str:
        """Re-render materials, each renderer's in ONE husk: why some were not, empty for none."""
        groups = {}
        refused = []
        for mat in mats:
            renderer = usd_renderer(mat)
            if renderer:
                groups.setdefault(renderer, []).append(mat)
            else:
                refused.append(messages.THUMBNAIL_RENDERER_NOT_LOADED
                               % (mat.name, renderers.label(mat.renderer)))
        if not preview.ocio_from_viewer():    # every renderer takes its OCIO from a Scene Viewer
            debug.event("thumb", "no scene viewer - the batch renders nothing")
            return messages.NO_SCENE_VIEWER_FOR_THUMBNAIL
        for renderer, group in groups.items():
            refused += ThumbNailRenderer._render_group(preferences, renderer, group)
        return "\n".join(refused)    # ONE message for every row that was not rendered

    @staticmethod
    def _render_group(preferences, renderer: str, mats) -> list:
        """Import each into its library LOP in the batch stage, else into /mat; why each was not."""
        handlers = []
        items = []
        refused = []
        api = conversion_engine.api(renderer)
        if api is not None and not api.available():    # its stage cannot be built here
            refused = [messages.THUMBNAIL_RENDERER_NOT_LOADED % (mat.name, renderers.label(renderer))
                       for mat in mats]
            mats = ()    # nothing imported, so render_batch has nothing to stage
        with helpers.preserving_selection_and_current(), hou.undos.disabler():    # ▸r/undo-groups
            try:    # the imports select what they load; the stage goes with what is built in it
                for mat in mats:
                    source = stage_source(nodes.NodeHandler(preferences), mat, refused, handlers)
                    if source is not None:
                        items.append((mat.mat_id, source))
                ThumbNailRenderer.render_batch(preferences, renderer, items)
            finally:
                for handler in handlers:
                    handler.cleanup()    # the stage is written: husk reads the file, not these
        return refused

    def create_thumb(self, renderer: str, node, asset_id: str) -> bool:
        """One material's thumbnail in its `renderer`'s stage, in the background: a batch of one."""
        return self.render_batch(self._preferences, renderer, [(asset_id, node)])

    @_leaves_no_trace
    def create_thumb_geo_file(
        self, file_path: str, out_path: str, size: int
    ) -> bool:
        """A geometry file's picture at `out_path`, by the flipbook ROP; False: none, no error."""
        from amaze.core import geo_library  # lazy: geo_library imports this module at top level
        loader_type = geo_library.loader_sop_for(file_path)

        base = os.path.basename(file_path)
        geo = None
        cam = None
        light = None
        rop = None
        try:
            geo = hou.node("/obj").createNode("geo")
            try:
                loader = geo.createNode(loader_type)
            except hou.Error:
                debug.note("geometry thumbnail - no '%s' SOP available"
                    " for %s" % (loader_type, base))
                return False
            file_parm = helpers.find_file_parm(loader)
            if file_parm is None:
                debug.note("geometry thumbnail - no file parm on the "
                    + loader_type
                    + " SOP")
                return False
            file_parm.set(file_path)
            loader.setDisplayFlag(True)
            try:
                loader.setRenderFlag(True)
            except AttributeError:
                pass

            bbox = None
            try:
                geometry = loader.geometry()
                if geometry is not None:
                    bbox = geometry.boundingBox()
            except hou.Error:
                bbox = None
            if bbox is None or bbox.sizevec().length() == 0:
                debug.event("geo", "thumb failed", file=base,
                            reason="no cookable geometry")
                return False
            view = preview.thumbnail_scene
            preview.safe_set(geo, "rOrd", view.VIEW_ORDER)  # turned, then tilted: vertical lines stay vertical
            preview.safe_set(geo, "rx", view.VIEW_TILT)  # tilted toward the camera, so it is seen from slightly above
            preview.safe_set(geo, "ry", view.VIEW_TURN)  # the 3/4 view rotates the geo container; the camera only moves
            rot = geo.worldTransform()  # the container's rotation above

            cam = hou.node("/obj").createNode("cam")
            preview.safe_set(cam, "resx", size)
            preview.safe_set(cam, "resy", size)
            preview.safe_set(cam, "focal", 100.0)  # a long lens: little convergence
            min_vec = bbox.minvec()  # world x/y are the image axes
            max_vec = bbox.maxvec()
            corners = [hou.Vector3(x, y, z) * rot  # the turned box's corners in world space
                       for x in (min_vec[0], max_vec[0])
                       for y in (min_vec[1], max_vec[1])
                       for z in (min_vec[2], max_vec[2])]
            slope = cam.evalParm("aperture") * 0.5 / cam.evalParm("focal")  # half view width per unit away
            x, y, z = view.framed(corners, slope)
            distance = z - min(c[2] for c in corners)    # to the farthest corner

            preview.safe_set(cam, "tx", x)
            preview.safe_set(cam, "ty", y)
            preview.safe_set(cam, "tz", z)  # in front of the geometry on +Z, translation only
            preview.safe_set(cam, "near", max(distance * 0.001, 0.00001))  # near/far scale off the fitted distance; Vulkan honours clip planes strictly
            preview.safe_set(cam, "far", distance * 2.0)
            light = hou.node("/obj").createNode("envlight")

            rop = None
            renderer_used = ""
            try:
                candidate = hou.node("/out").createNode("flipbook")  # the viewport's own renderer
                if candidate.parm("camera") is not None:  # no camera parm: destroyed below, and the Karma CPU ROP is used instead
                    rop = candidate
                    renderer_used = "flipbook ROP (viewport renderer)"
                    preview.safe_set(rop, "vobjects", geo.path())  # scoped to our nodes, not the user's whole /obj scene and lights
                    preview.safe_set(rop, "alights", light.path())
                    wanted = shading_token(self._preferences.geometry_shading_mode)
                    preview.safe_set(rop, "shadingmode", wanted)    # the ROP's own token
                    preview.safe_set(rop, "wireblend", 1.0)  # full strength, so wires read against a solid background
                    preview.safe_set(rop, "wirewidth", 1.0)
                    bg_mode = getattr(  # background from Preferences: the flipbook's sky, or a solid bgimage
                        self._preferences, "geometry_bg", "black"
                    )
                    if bg_mode in ("black", "white"):
                        bg_file = amaze.package_file(
                            "res", "img", "geo_bg_%s.png" % bg_mode)
                        if os.path.exists(bg_file):
                            preview.safe_set(rop, "bgimage", bg_file)
                            preview.safe_set(rop, "skyusesky", 0)
                        else:
                            debug.note("geometry thumbnail - bg image "
                                "missing at " + bg_file)
                    look_key = (wanted, bg_mode)  # logs the look whenever it changes; debug.event only
                    if look_key != getattr(
                        ThumbNailRenderer, "_geo_look_announced", None
                    ):
                        ThumbNailRenderer._geo_look_announced = look_key
                        debug.event(
                            "geo", "look in effect", shading=rop.parm("shadingmode").evalAsString(),
                            wireblend=rop.parm("wireblend").eval()
                            if rop.parm("wireblend") else "?",
                            bg=bg_mode,
                        )
                else:
                    candidate.destroy()
            except hou.OperationFailed:
                rop = None
            if rop is None:
                try:
                    rop = hou.node("/out").createNode("karma")
                    renderer_used = "karma ROP (CPU)"
                except hou.Error:
                    debug.note("geometry thumbnail - neither flipbook "
                        "nor karma ROP available, skipped")
                    return False
                preview.safe_set(rop, "engine", "cpu")
                preview.safe_set(rop, "samplesperpixel", 9)
            if renderer_used != getattr(
                ThumbNailRenderer, "_geo_rop_announced", None
            ):
                ThumbNailRenderer._geo_rop_announced = renderer_used
                parms = {}  # once per session: the renderer and every parm value, into the debug log
                for p in rop.parms():
                    try:
                        parms[p.name()] = str(p.eval())
                    except hou.Error:
                        parms[p.name()] = "?"
                debug.event("geo", "rop in effect", rop=renderer_used,
                            rop_type=rop.type().name(), parms=parms)
            preview.safe_set(rop, "trange", 0)    # either ROP renders at the camera's resx and resy
            cam_parm = rop.parm("camera")
            if cam_parm is None:
                debug.note("geometry thumbnail - ROP has no camera "
                    "parm, skipped")
                return False
            cam_parm.set(cam.path())
            picture_parm = rop.parm("picture") or helpers.find_file_parm(rop)
            if picture_parm is None:
                debug.note("geometry thumbnail - no output picture parm "
                    "found on the " + rop.type().name() + " ROP, skipped")
                return False
            picture_parm.set(out_path)    # the caller's scratch, extension last ▸r/image-extension
            rop.render()
            if not os.path.isfile(out_path) or not os.path.getsize(out_path):    # so does an ESC
                debug.note("geometry thumbnail - render ended without "
                    "an image for " + base + " (interrupted mid-"
                    "render, or the renderer declined the file)")
                return False
            return True
        finally:    # off the undo stack like their creation, by `_leaves_no_trace` ▸r/undo-groups
            for node in (rop, light, cam, geo):
                if node is not None:
                    try:
                        node.destroy()
                    except hou.ObjectWasDeleted:
                        pass

    def render_network_thumbnail(self, context, asset_id: str,
                                 thumb_node: str = "") -> bool | None:
        """Render a Cop, Sop or Lop thumbnail: None when the context has no image, else success."""
        ctx = str(context or "").strip().lower()
        if not renderers.can_hold_a_render(ctx):
            return None
        with render_operation():    # inside the pass's own when Render Image runs over many tiles
            if ctx == "sop":  # an empty ctx falls through to the COP renderer below
                return bool(self.create_thumb_sop(str(asset_id)))
            if ctx == "lop":
                return bool(self.create_thumb_lop(str(asset_id)))
            return bool(self.create_thumb_cop(str(asset_id),
                                              str(thumb_node)))

    def create_thumb_lop(self, asset_id: str) -> bool:
        """Thumbnail for a saved LOP setup, from its `<id>.usd`; False means no thumbnail."""
        from amaze.render import setup_usd    # late: it imports this module's package
        usd = setup_usd.usd_path(self._preferences, asset_id)
        if not os.path.isfile(usd):
            debug.note("LOP thumbnail - the setup has no USD file")
            return False
        out_path = tile_icons.thumbnail_path(self._preferences, asset_id, nodes.NODES)
        size = int(self._preferences.rendersize)    # not thumbsize, the grid's size slider
        return guard.put_rendered(out_path, lambda scratch: self.create_thumb_geo_file(
            usd, scratch, size), self._user())

    @_leaves_no_trace
    def create_thumb_sop(self, asset_id: str) -> bool:
        """Thumbnail for a saved SOP asset, from the archive; False means no thumbnail, not a failure."""
        out_path = tile_icons.thumbnail_path(self._preferences, asset_id, nodes.NODES)
        file_name = material.payload_path(
            self._preferences, str(asset_id), library_files.NETWORK_SUFFIX, nodes.NODES)
        if not os.path.exists(file_name):
            debug.note("SOP thumbnail - asset file missing")
            return False
        tmp_geo = ""
        try:
            with nodes.scratch_network("geo") as temp:
                for child in temp.children():
                    child.destroy()      # the default file SOP
                try:
                    temp.loadItemsFromFile(file_name)
                except (OSError, hou.Error) as exc:
                    debug.note("SOP thumbnail - could not load the asset "
                        "(%s)" % exc)
                    return False
                children = [c for c in temp.children()
                            if isinstance(c, hou.SopNode)]
                if not children:
                    debug.note("SOP thumbnail - no SOP nodes in the asset")
                    return False
                target = next((c for c in children if c.isDisplayFlagSet()), None)  # the display node if the archive kept one
                if target is None:
                    terminals = [c for c in children if not c.outputs()]  # else a terminal - nothing consumes its output
                    target = terminals[-1] if terminals else children[-1]  # else simply the last
                tmp_geo = hostos.unique_scratch(  # a unique name: the scratch directory is shared by every Houdini process
                    os.path.join(hostos.cache_root(),
                                 "sop_thumb_%s.bgeo" % asset_id),
                    suffix=".geo", create=False)
                try:
                    target.geometry().saveToFile(tmp_geo)
                except (hou.Error, AttributeError) as exc:
                    debug.note("SOP thumbnail - %s produced no geometry "
                        "(%s)" % (target.name(), exc))
                    return False
                size = int(self._preferences.rendersize)    # not thumbsize, the grid's size slider
                return guard.put_rendered(out_path, lambda scratch: self.create_thumb_geo_file(
                    tmp_geo, scratch, size), self._user())
        except Exception as exc:                        # noqa: BLE001
            debug.note("SOP thumbnail failed (%s)" % exc)
            return False
        finally:
            if tmp_geo and os.path.exists(tmp_geo):
                try:
                    os.remove(tmp_geo)
                except OSError:
                    pass

    @_leaves_no_trace
    def create_thumb_cop(self, asset_id: str, source_name: str = "") -> bool:
        """Thumbnail for a COP asset: its own output image; False means no thumbnail, not a failure."""
        out_path = tile_icons.thumbnail_path(self._preferences, asset_id, nodes.NODES)
        file_name = material.payload_path(
            self._preferences, str(asset_id), library_files.NETWORK_SUFFIX, nodes.NODES)
        with nodes.scratch_network("copnet") as temp:
            temp.loadItemsFromFile(file_name, ignore_load_warnings=True)

            out = temp.node(source_name) if source_name else None    # the node the save recorded, by name
            if out is None:
                debug.note("COP thumbnail - the recorded output node '%s' is not in the saved "
                           "network, so the tile keeps its icon" % source_name)
                return False

            rop = temp.createNode("rop_image")
            out_index = 0  # multi-output nodes: prefer an output named like a color image
            out_name = ""
            try:
                names = list(out.outputNames())
                for i, name in enumerate(names):
                    lowered = name.lower()
                    if "color" in lowered or "rgb" in lowered or lowered == "c":
                        out_index = i
                        out_name = name
                        break
                if not out_name and names:
                    out_name = names[0]
            except AttributeError:
                pass
            debug.event("thumb", "cop render", source=out.name(),
                        output=out_name or "")
            try:
                rop.setInput(0, out, out_index)
            except hou.InvalidInput:
                debug.note("COP thumbnail - rop_image would not accept "
                    "the output node as input, skipped")
                return False
            picture_parm = helpers.find_file_parm(rop)  # the first FileReference string parm
            if picture_parm is None:
                debug.note("COP thumbnail - no file parm found on "
                    "rop_image, skipped")
                return False
            execute_parm = None if isinstance(rop, hou.RopNode) else rop.parm("execute")  # render(), else press it
            if execute_parm is None and not isinstance(rop, hou.RopNode):
                debug.note("COP thumbnail - rop_image has no "
                    "execute parm to press, skipped")
                return False

            def render(scratch):
                picture_parm.set(scratch)
                if execute_parm is None:
                    rop.render()
                else:
                    execute_parm.pressButton()
            if not guard.put_rendered(out_path, render, self._user()):
                debug.note("COP thumbnail - render finished but wrote "
                    "no image at " + out_path)
                return False
            return True
