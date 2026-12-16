"""The file-import engine: what a file becomes in Houdini, for Import, double-click and a drop."""

import os

import hou

from amaze import messages
from amaze.core import debug, dragengine, file_library, geo_library, locations, scene_captures
from amaze.helpers import helpers, wording
from amaze.render import nodes

FILE_TYPES = {    # the hou.fileType of a parameter that reads a file of each kind
    locations.KIND_IMAGE: hou.fileType.Image,
    locations.KIND_GEO: hou.fileType.Geometry,
    locations.KIND_HIP: hou.fileType.Hip,
}

USD_LAYERS = {    # Import USD As -> the LOP a USD file becomes, as Houdini's Create File Node makes it
    "reference": "reference::2.0",
    "sublayer": "sublayer",
}
LAYER_PARM = "filepath1"    # where both take the file; the Reference LOP's is no file-type parameter

MAKERS = {    # a geometry file, by the child category of the network it goes into; any other: a geo at /obj
    "Sop": "_loader",
    "Object": "_geo",
    "Lop": "_sop_create",
}
USD_MAKERS = dict(MAKERS, Lop="_layer")    # a USD file the same, but a Reference or Sublayer in Solaris


def category_of(network) -> str:
    """The child category name of `network`, or "" for None or a node that holds no network."""
    try:
        found = network.childTypeCategory() if network is not None else None
    except (AttributeError, hou.OperationFailed):
        return ""
    return found.name() if found is not None else ""


def holds_sops(node) -> bool:
    """True for anything whose children are SOPs: where a loader can go inside a holder."""
    return category_of(node) == "Sop"


def shown_network():
    """The network the editor the user most likely looks at shows, or None."""
    editors = nodes.NodeHandler.network_editors()
    try:
        return editors[0].pwd() if editors else None
    except AttributeError:
        return None


def image_node_type(network) -> str:
    """The node an image makes on `network`'s space: a File node in Copernicus, else a builder's own."""
    return "file" if category_of(network) in ("Cop", "Cop2") else nodes.image_node_type(network)


def node_name(path: str, fallback: str = "geo") -> str:
    """The name a node made from `path` gets: the file's name without its ending."""
    return wording.sanitize_usd_path(os.path.splitext(os.path.basename(path))[0]) or fallback


class FileImports:
    """Every way a File tile becomes a node: Import, double-click, a drop on a network or on a node."""

    def __init__(self, pane) -> None:
        self.pane = pane

    def scene_path(self, path: str) -> str:
        return self.pane.drop_placement.scene_path(path)

    def import_files(self, paths) -> None:
        """Import and double-click, one undo step: by the scene viewer, else into the network shown."""
        viewer = scene_captures.scene_viewer()    # the one Capture Image and Swap Material use
        with hou.undos.group("Amaze Import Geometry"):
            for path in filter(None, paths):
                if viewer is None:    # no scene viewer: into the network the editor shows, as a drop
                    self.into_network(path, shown_network())
                else:
                    self.by_viewer(path, viewer)

    def by_viewer(self, path: str, viewer) -> hou.Node | None:
        """Houdini's own File ▸ Import ▸ Geometry, by the viewer's setting ▸r/houdini-geo-import"""
        if geo_library.is_usd(path) and category_of(viewer.pwd()) == "Lop":    # that Import makes a SOP Create
            return self.into_network(path, viewer.pwd())
        import soptoolutils
        name = node_name(path)
        at_objects = viewer.pwd().childTypeCategory() == hou.objNodeTypeCategory()
        try:
            loader = soptoolutils.genericSopNodeGeneratorTool(    # what that Import runs for each file
                {"pane": viewer, "ctrlclick": True, "cmdclick": True}, geo_library.loader_sop_for(path),
                name, merge_context=at_objects and viewer.isCreateInContext(), exact_node_type=False)
        except hou.Error as exc:    # a locked network, or one that cannot hold geometry
            return self._refused(path, exc)
        helpers.find_file_parm(loader).set(self.scene_path(path))
        if len(loader.parent().children()) == 1:    # that Import names a holder of one loader after the file
            loader.parent().setName(name, unique_name=True)
        return loader

    def drop(self, path: str) -> bool:
        """A drop on network space or a scene viewer: into the network under it; False, and why in the log."""
        placement = self.pane.drop_placement
        network = placement.network_under_release(include_viewports=True)
        if network is None:
            debug.event("drag", "file drop missed", why="no network editor or scene viewer under the pointer")
            return False
        with dragengine.drop_group("Amaze Import Geometry"):
            here = category_of(network) in MAKERS    # elsewhere the geo goes to /obj, placed by Houdini
            spot = placement.release_position_in(network) if here else None    # None over a scene viewer too
            made = self.into_network(path, network, wired=spot is None)
            if made is None:    # refused, and the reason shown: the miss shows too
                return False
            helpers.place_nodes([made], spot)
        return True

    def into_network(self, path: str, network, wired: bool = True) -> hou.Node | None:
        """`path` as MAKERS says. `wired`: below the display node and displayed. None once refused."""
        name = node_name(path)
        makers = USD_MAKERS if geo_library.is_usd(path) else MAKERS
        holders = []    # what a maker made to hold the loader; removed if the import fails
        try:
            loader, parm = getattr(self, makers.get(category_of(network), "_geo_at_objects"))(
                network, name, path, holders, wired)
        except hou.Error as exc:    # hou.Error: a locked asset raises PermissionError, not OperationFailed
            _remove(holders)
            return self._refused(path, exc)
        if parm is None:
            _remove(holders or [loader])
            debug.refuse(messages.LOADER_SOP_HAS_NO_FILE_PARM % loader.type().name())
            return None
        parm.set(self.scene_path(path))
        try:
            loader.setName(name, unique_name=True)
        except hou.OperationFailed:
            pass
        made = holders[0] if holders else loader
        if wired or loader is not made:    # dropped at a point, the node moves no flag in that network
            loader.setDisplayFlag(True)
            try:
                loader.setRenderFlag(True)
            except AttributeError:    # a LOP has no render flag
                pass
        helpers.auto_place(loader)
        for holder in holders:
            helpers.auto_place(holder)
            if wired:
                holder.setDisplayFlag(True)    # createOutputNode wires but does not flag
        made.setCurrent(True, True)    # current and selected, as a node from the Tab menu is
        return made

    def made_type(self, path: str, network) -> str:
        """The node a drop of `path` makes in `network`, as MAKERS says; "" where it makes a geo at /obj."""
        maker = (USD_MAKERS if geo_library.is_usd(path) else MAKERS).get(category_of(network), "")
        if maker == "_layer":    # as Import USD As says
            return USD_LAYERS[self.pane.prefs.usd_import]
        return {"_loader": geo_library.loader_sop_for(path), "_geo": "geo", "_sop_create": "sopcreate"}.get(
            maker, "")

    def _loader(self, network, _name, path, _holders, _wired):
        """In a SOP network: the loader SOP itself."""
        return _with_file_parm(network.createNode(self.made_type(path, network)))

    def _geo(self, network, name, path, holders, _wired=True):
        """In an object network: a geo named after the file, holding the loader."""
        holders.append(network.createNode(self.made_type(path, network), name))
        return _with_file_parm(holders[0].createNode(geo_library.loader_sop_for(path)))

    def _geo_at_objects(self, _network, name, path, holders, _wired):
        """In a network that holds no geometry: a geo at /obj."""
        objects = hou.node("/obj")
        if objects is None:
            raise hou.OperationFailed("no /obj network")
        return self._geo(objects, name, path, holders)

    def _sop_create(self, network, name, path, holders, wired):
        """In Solaris: a SOP Create, the loader inside it."""
        holders.append(make_node(network, self.made_type(path, network), name, wired))
        return _with_file_parm(_loader_inside(holders[0], geo_library.loader_sop_for(path)))

    def _layer(self, network, name, path, _holders, wired):
        """A USD file in Solaris: a Reference or a Sublayer, as Import USD As says."""
        layer = make_node(network, self.made_type(path, network), name, wired)
        return layer, layer.parm(LAYER_PARM)

    def image_into(self, path: str, network, type_name: str, position) -> bool:
        """An image on network space: a `type_name` node holding its path, where the network takes one."""
        placement = self.pane.drop_placement
        return placement.create_holder_node(
            network, type_name, node_name(path, "image"), position, helpers.find_file_parm,
            self.scene_path(path), "Amaze Create Image Node")

    def onto_node(self, path: str, node) -> bool:
        """A file on a node sets its first parameter that reads that kind; False, and why, if none."""
        name = os.path.basename(path)
        parm = helpers.find_reading_file_parm(node, name, FILE_TYPES.get(file_library.kind_for(name)))
        if parm is None:
            debug.refuse(messages.NODE_HAS_NO_FILE_PARM % (node.name(), os.path.basename(path)))
            return False
        with dragengine.drop_group("Amaze Set File Path"):
            parm.set(self.scene_path(path))
        return True

    @staticmethod
    def _refused(path: str, exc) -> None:
        """A network that refused the import: logged, and shown in Houdini's words ▸p/refuse-vs-alert"""
        base = os.path.basename(path)
        debug.event("import", "geometry import failed", file=base, error=str(exc))
        debug.refuse(messages.GEOMETRY_IMPORT_FAILED % (base, exc))
        return None


def _with_file_parm(loader) -> tuple:
    return loader, helpers.find_file_parm(loader)


def make_node(network, type_name: str, name: str, wired: bool):
    """A new node; `wired`, it goes below the display node, as Houdini's Create File Node wires one."""
    shown = network.displayNode() if wired else None
    return shown.createOutputNode(type_name, name) if shown is not None else network.createNode(type_name, name)


def _loader_inside(container, loader_type: str):
    """The loader in the deepest SOP network under the container, else a higher one."""
    candidates = []

    def walk(node, depth):
        if holds_sops(node):
            candidates.append((depth, node))
        if depth < 3:
            for child in node.children():
                walk(child, depth + 1)

    walk(container, 0)
    last_error = None
    for _depth, net in sorted(candidates, key=lambda c: -c[0]):    # deepest first; a locked level raises
        try:
            return net.createNode(loader_type)
        except hou.Error as exc:
            last_error = exc
    raise last_error or hou.OperationFailed("no SOP network found")


def _remove(made) -> None:
    """Take back what a failed import made, the outermost node first."""
    if made:
        try:
            made[0].destroy()
        except (hou.OperationFailed, hou.ObjectWasDeleted):
            pass
