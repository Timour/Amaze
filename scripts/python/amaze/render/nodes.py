"""Node interaction with Houdini: save, import, convert. ▸r/node-items"""

import contextlib
import json
import os
import re
import hou


from amaze import messages
from amaze.core import asset_record, library_db, library_files, material, material_files
from amaze.core import renderers
from amaze.core import texstore
from amaze.prefs import prefs
from amaze.core import debug
from amaze.helpers import hostos, wording
from amaze.render import cop_nodes
from amaze.render.material_conversion import engine


def make_karma_builder(parent: hou.Node, name: str) -> hou.Node:
    """Make the mtlx builder: default shader nodes removed, connectors KEPT for wiring."""
    import voptoolutils
    builder = parent.createNode("subnet")
    builder.setName(wording.sanitize_usd_path(name) or "material", unique_name=True)
    builder = voptoolutils._setupMtlXBuilderSubnet(
        subnet_node=builder,
        name=name,
        mask=voptoolutils.MTLX_TAB_MASK,
        folder_label="MaterialX Builder",
        render_context="mtlx",
    )
    for child in builder.children():
        if child.type().name() in ("mtlxstandard_surface", "mtlxdisplacement"):
            child.destroy()
    return builder


@contextlib.contextmanager
def scratch_network(kind: str = "matnet"):
    """A `kind` network in /obj for Amaze's own work, removed on every path; undo is the caller's."""
    network = hou.node("/obj").createNode(kind)
    try:
        yield network
    finally:
        try:
            network.destroy()
        except hou.Error as exc:    # never hides the error the work itself raised
            debug.event("scratch", "network not removed", kind=kind, error=str(exc))


REDSHIFT_TERMINALS = ("redshift_material", "redshift_usd_material")
TERMINAL_INPUTS = {    # a Redshift terminal's input spellings per role
    "surface": ("Surface",),
    "displacement": ("Displacement",),
    "bump": ("Bump Map", "BumpMap"),
}
OCTANE_TERMINAL = "octane_material"    # Octane's Solaris builder's terminal, its surface on input 0
TERMINAL_SHAPES = (REDSHIFT_TERMINALS, (OCTANE_TERMINAL,), ("subnetconnector",),
                   ("collect",), ("suboutput",))    # in precedence: a builder may hold several


def _shader_for(source, renders) -> bool:
    """Whether Houdini's render mask makes `source` a shader for the renderer `renders`."""
    mask = source.renderMask().split() if source is not None else []
    return renders in mask or "*" in mask    # ▸r/collect-render-mask


def _terminal_roles(node, renders=None) -> dict:
    """{role: input index} a terminal-shaped node takes, for `renders` if named; {} for others."""
    kind = node.type().name()
    if kind in REDSHIFT_TERMINALS:
        names = node.inputNames()
        return {role: names.index(spelling) for role, spellings in TERMINAL_INPUTS.items()
                for spelling in spellings if spelling in names}
    if kind == OCTANE_TERMINAL:
        return {"surface": 0}
    if kind == "subnetconnector":
        output, role = node.parm("connectorkind"), node.parm("parmname")
        return ({role.eval(): 0} if output is not None and output.eval() == 1
                and role is not None else {})
    if kind == "collect":    # one shader per renderer: by the data type, and the mask of what feeds it
        typed = [(index, str(each)) for index, each in enumerate(node.inputDataTypes())
                 if renders is None or _shader_for(node.input(index), renders)]
        return {name: index for index, name in reversed(typed) if name in ("surface", "displacement")}
    if kind == "suboutput":
        return {"surface": 0, "displacement": 1}
    return {}


def terminals(container, renders=None) -> list:
    """(terminal, roles) of the first shape `container` holds; a collect is its own; [] for none."""
    held = (container,) if container.type().name() == "collect" else container.children()
    for shape in TERMINAL_SHAPES:
        found = [(node, _terminal_roles(node, renders)) for node in held if node.type().name() in shape]
        if found:
            return found
    return []


def redshift_terminal(container):
    """The first Redshift terminal of either form among `container`'s children, or None."""
    return next((node for node, _roles in terminals(container)
                 if node.type().name() in REDSHIFT_TERMINALS), None)


def terminal_slot(container, role: str = "surface", renders=None):
    """(terminal, input index) that takes `role` in `container`, for `renders` if named, or None."""
    return next(((node, roles[role]) for node, roles in terminals(container, renders)
                 if role in roles), None)


def terminal_feed(container, role: str = "surface", renders=None):
    """(node, output index) wired into `container`'s `role` input, for `renders` if named, or None."""
    slot = terminal_slot(container, role, renders)
    if slot is None:
        return None
    return next(((wire.inputNode(), wire.outputIndex()) for wire in slot[0].inputConnections()
                 if wire.inputIndex() == slot[1] and wire.inputNode() is not None), None)


def wire_builder_output(builder, surface_node, displacement_node=None):
    """Wire shader and displacement into the builder's terminal; whether the surface was wired."""
    wired = False
    for role, node in (("surface", surface_node), ("displacement", displacement_node)):
        slot = terminal_slot(builder, role) if node is not None else None
        if slot is None:
            continue
        try:
            slot[0].setInput(slot[1], node)
            wired = wired or role == "surface"
        except hou.Error as exc:      # InvalidInput is not an OperationFailed ▸r/hou-errors
            debug.event("karma", "could not wire builder output", role=role, error=str(exc))
            debug.note("could not wire builder output: %s" % exc)
    return wired


def _connector_role(node):
    """What a connector or subnet input/output is for: equal roles mean the same output."""
    tname = node.type().name()
    if tname == "subnetconnector":
        kind, name = node.parm("connectorkind"), node.parm("parmname")
        return (tname, kind.eval() if kind else None, name.eval() if name else "")
    if tname in ("subinput", "suboutput"):
        return (tname,)
    return None


def replace_stock_connectors(builder, loaded) -> int:
    """Saved connectors replace the builder's own of the same role, keeping their wiring."""
    saved = {}
    for node in loaded:
        role = _connector_role(node)
        if role is not None:
            saved.setdefault(role, node)
    replaced = 0
    for stock in [c for c in builder.children() if c not in loaded]:
        keeper = saved.get(_connector_role(stock))
        if keeper is None:
            continue
        name = stock.name()
        stock.destroy()
        keeper.setName(name)    # the stock name, so the network looks like a new builder
        replaced += 1
    return replaced


def place_connectors_beside(connectors, saved, gap: float = 1.0) -> None:
    """Amaze's own connectors beside the saved nodes, left in place: inputs left, outputs right."""
    from amaze.helpers import helpers
    around = helpers.bounds(saved)
    if around is None:
        return
    outputs = [node for node in connectors if _is_output_connector(node)]
    inputs = [node for node in connectors if node not in outputs]
    for side, edge in ((outputs, around[2] + gap), (inputs, around[0] - gap)):
        own = helpers.bounds(side)
        if own is None:
            continue
        x = edge - own[0] if side is outputs else edge - own[2]
        helpers.shift_items(side, hou.Vector2(x, around[3] - own[3]))    # their stock order, top-aligned


def _is_output_connector(node) -> bool:
    kind = node.type().name()
    if kind == "subnetconnector":
        parm = node.parm("connectorkind")
        return parm is not None and parm.eval() == 1
    return kind != "subinput"


def custom_node_color(node) -> list:
    """The node's chosen color as [r, g, b]; [] when it is default grey."""
    try:
        rgb = [float(c) for c in node.color().rgb()]
    except (AttributeError, TypeError, ValueError, hou.Error):
        return []
    if all(abs(c - 0.8) < 0.001 for c in rgb):
        return []
    return [round(c, 4) for c in rgb]


def apply_node_color(node, color) -> None:
    """Restore a captured color; a bad triple must never fail an import."""
    if not color or node is None:
        return
    try:
        node.setColor(hou.Color((color[0], color[1], color[2])))
    except (IndexError, TypeError, hou.Error):
        pass


KARMA_SURFACES = ("mtlxopen_pbr_surface", "mtlxstandard_surface")    # saved loose, without a builder
CONNECTORS = ("subnetconnector", "suboutput")    # a container's plumbing, not the material's
COMPANION_OF = "assetlib_companion_of"    # user data on a restored COP network: the asset it is for


def is_loose_surface(node) -> bool:
    """Whether `node` is a MaterialX surface or a collect, saved loose without a builder."""
    kind = node.type().name()
    return kind == "collect" or any(surface in kind for surface in KARMA_SURFACES)


def is_marked_builder(node, renderer) -> bool:
    """`renderer`'s own builder: a plain subnet with its mark, tested as the renderer tests it."""
    try:
        return (bool(renderer.builder_mark) and node.type().name() == "subnet"
                and node.userData(renderer.builder_mark) == "1")
    except (AttributeError, hou.Error):
        return False


def _holds_materialx(node) -> bool:
    """Whether a MaterialX node is inside `node`, breadth first, stopping at the first one."""
    queue = list(node.children())
    for child in queue:    # extended while it is read
        if "mtlx" in child.type().name():
            return True
        queue.extend(child.children())
    return False


def loose_root(node):
    """The collect a loose surface feeds, every input of which is the material's; else `node`."""
    return next((out for out in node.outputs() if out.type().name() == "collect"), node)


def saved_as_own_builder(renderer, saved_type) -> bool:
    """A `renderer` asset whose saved builder is a plain subnet: its own builder, saved whole."""
    return bool(renderer.builder_mark) and saved_type == "subnet"


def copy_network(nodes, staging) -> hou.Node:
    """A loose surface's `nodes` and the dots on their wires, copied into a fresh subnet."""
    holder = staging.createNode("subnet")
    for child in holder.children():    # the subnet's own default plumbing
        child.destroy()
    copy_with_dots(nodes, holder)
    return holder


def surface_terminal_wired(builder) -> bool:
    """Whether something is wired into the builder's surface terminal input. ▸r/save-shape"""
    return terminal_feed(builder, "surface") is not None


def activate_shader_inputs(builder) -> int:
    """Turn ON every `__activate__*` toggle, recursively. ▸r/activate-inputs"""
    count = 0
    for node in builder.allSubChildren():
        for parm in node.parms():
            if "__activate__" in parm.name():
                try:
                    if parm.eval() != 1:
                        parm.set(1)
                        count += 1
                except hou.Error:
                    pass
    return count


MATERIALS, NODES = library_files.MATERIALS, library_files.NODES    # the two sections this module saves
COMPANION_SUFFIX = library_files.COMPANION_TAIL + library_files.NETWORK_SUFFIX    # `<id>_cop.mat`


def ensure_asset_folder(preferences, path: str) -> None:
    """Make `path`'s folder if inside the library; raise if not. ▸p/library-creation"""
    folder = os.path.dirname(path)
    if not folder:
        return
    root = preferences.dir
    try:
        inside = os.path.relpath(folder, root)
    except ValueError:  # another drive, a UNC share or an empty path: never inside ▸r/relpath-valueerror
        raise hostos.PathOutsideBase("%r does not stay inside %r" % (folder, root))
    hostos.contained_join(root, inside)  # also checks a library folder not created yet
    material.make_folders(path)


def capture_builder(node) -> dict:
    """The `builder` section: type, interface, non-default values. ▸p/structure-signature"""
    values = {}
    for parm in node.parms():
        try:
            keys = parm.keyframes()
        except hou.Error:
            keys = ()
        if keys:      # one key too: its `expression()` is the curve's name, without frame or value
            try:
                values[parm.name()] = _keyed_spec(parm, keys)
            except (hou.Error, TypeError, ValueError) as exc:
                debug.event("save", "parm could not be captured",
                            parm=parm.name(), error=str(exc))
            continue
        expression = None
        try:
            expression = parm.expression()
            language = parm.expressionLanguage().name()
        except hou.Error:      # no expression; the exception class matters ▸r/hou-errors
            expression = None
        if expression is not None:
            values[parm.name()] = {"expr": expression, "lang": language}
            continue
        try:
            if parm.isAtDefault():
                continue
            if parm.parmTemplate().type() == hou.parmTemplateType.String:
                values[parm.name()] = {"str": parm.unexpandedString()}
            else:
                value = parm.eval()
                json.dumps(value)      # serialisable HERE, not at the dump
                values[parm.name()] = {"val": value}
        except (hou.Error, TypeError, ValueError) as exc:
            debug.event("save", "parm could not be captured",
                        parm=parm.name(), error=str(exc))
    return {
        "type": node.type().name(),
        "interface": node.parmTemplateGroup().asDialogScript(),
        "values": values,
    }


def _keyed_spec(parm, keys) -> dict:
    """Every keyframe as Houdini writes it, plus the value now for a reader that knows no keys."""
    now = parm.eval()
    json.dumps(now)
    spec = {"keys": [key.asJSON() for key in keys]}
    spec["str" if parm.parmTemplate().type() == hou.parmTemplateType.String else "val"] = now
    return spec


def _restore_keys(parm, keys) -> None:
    """`keys` as `_keyed_spec` wrote them, set on `parm` in one call."""
    kind = (hou.StringKeyframe if parm.parmTemplate().type() == hou.parmTemplateType.String
            else hou.Keyframe)
    made = []
    for spec in keys:
        key = kind()
        key.fromJSON(spec)
        made.append(key)
    parm.setKeyframes(made)


def apply_builder(node, data: dict) -> None:
    """Restore a `builder` section's interface then values, in that order; failures are per-parm."""
    script = data.get("interface") or ""
    if script:
        try:
            group = node.parmTemplateGroup()
            group.setToDialogScript(script)
            node.setParmTemplateGroup(group)
        except hou.Error as exc:
            debug.event("import", "builder interface could not be applied",
                        node=node.path(), error=str(exc))
    for name, spec in (data.get("values") or {}).items():
        parm = node.parm(name)
        if parm is None:
            continue
        try:
            if "keys" in spec:
                _restore_keys(parm, spec["keys"])
            elif "expr" in spec:
                language = getattr(hou.exprLanguage, spec.get("lang") or "", None)    # absent in records saved before the field existed
                parm.setExpression(spec["expr"], language=language)
            elif "str" in spec:
                parm.set(spec["str"])
            else:
                parm.set(spec["val"])
        except (hou.Error, TypeError, ValueError, KeyError, AttributeError) as exc:    # a value it cannot set
            debug.event("import", "builder parm could not be restored",
                        node=node.path(), parm=name, error=str(exc))


def op_path_parms(nodes):
    """(parm, unexpanded text) for each parm on `nodes` and everything under them holding `op:`."""
    scan = []
    for node in nodes:
        scan.append(node)
        scan.extend(node.allSubChildren())
    for n in scan:
        for parm in n.parms():
            try:
                raw = parm.unexpandedString()
            except hou.OperationFailed:
                continue
            if "op:" in raw:
                yield parm, raw


def stamp_asset_id(node, asset_id) -> bool:
    """Name on `node` the asset it was saved as or loaded from, off the undo list; False if gone."""
    try:
        with hou.undos.disabler():    # the artist's next Ctrl+Z undoes their own change, not this
            node.setUserData("assetlib_id", str(asset_id))
        return True
    except (hou.OperationFailed, hou.ObjectWasDeleted):    # ▸r/node-vanished
        return False


def clear_inherited_stamps(container: hou.Node, include_self=False) -> int:
    """Strip `assetlib_id` from what a load brought in; returns the count ▸r/inherited-asset-ids"""
    cleared = 0
    items = list(container.allSubChildren())
    if include_self:
        items.append(container)
    for item in items:
        try:
            if item.userData("assetlib_id") is None:
                continue
            item.destroyUserData("assetlib_id")
        except (AttributeError, hou.OperationFailed, hou.ObjectWasDeleted):
            continue    # a dot or box carries no userData at all, and a deleted node has nothing left to clear
        cleared += 1
    return cleared


def empty_file_reason(file_name: str) -> str:
    """"" or why `file_name` cannot be loaded at all: empty, or unreadable. ▸r/node-items"""
    try:
        if os.path.getsize(file_name) == 0:
            return ("its material file is empty (%s) - the save that "
                    "produced it did not finish" % file_name)
    except OSError as exc:
        return "its material file could not be read (%s)" % exc
    return ""


def nothing_loaded(name: str, file_name: str) -> str:
    """The error text for a load that raised nothing and added no node. ▸r/node-items"""
    return ('nothing could be loaded for "%s" - its .mat file looks '
            "corrupt or empty (%s)" % (name, file_name))


def missing_node_type(warning) -> str:
    """The line of a load warning naming a node type this session lacks, such as a plugin's; or ""."""
    return next((line.strip() for line in str(warning).splitlines() if "Bad node type" in line), "")


def load_items_strict(node: hou.Node, file_name: str) -> str:
    """Strict load: "" or the fatal reason. ▸r/node-items"""
    problem = empty_file_reason(file_name)
    if problem:
        return problem
    try:
        node.loadItemsFromFile(file_name)
    except hou.LoadWarning as warning:    # before hou.Error, its base class
        missing = missing_node_type(warning)
        if missing:
            return missing
        debug.event("import", "load warning (non-fatal)",
                    file=file_name, warning=str(warning)[:300])
    except hou.Error as failure:
        return ("its material file could not be loaded (%s) - %s"
                % (file_name, str(failure).strip()
                   or "Houdini gave no reason"))
    clear_inherited_stamps(node)    # the file's inner nodes have stale stamps ▸r/inherited-asset-ids
    return ""


def copy_with_dots(nodes, parent) -> tuple:
    """`nodes` and the dots on their input wires copied into `parent`: every copy, dots too."""
    nodes = list(nodes)
    if len({node.parent().path() for node in nodes}) != 1:    # copyItems takes one network
        return hou.copyNodesTo(nodes, parent)    # a wire through a dot is lost here ▸r/node-items
    dots, seen = [], set()
    for node in nodes:
        for connection in node.inputConnections():
            item = connection.inputItem()
            while isinstance(item, hou.NetworkDot) and item.path() not in seen:
                seen.add(item.path())
                dots.append(item)
                item = item.inputItem()
    return parent.copyItems(nodes + dots,    # copyNodesTo drops a wire through a dot ▸r/node-items
                            connect_outputs_to_multi_inputs=False)    # never wires the originals' consumers


def node_type_available(type_name: str) -> bool:
    """Is this type instantiable here? EVERY category is searched, as types span several."""
    if not type_name:
        return True
    try:
        for category in hou.nodeTypeCategories().values():
            if category.nodeType(type_name) is not None:
                return True
    except (AttributeError, hou.Error):
        return True
    return False


def place_built(builder, destination) -> tuple:
    """A builder made in staging, moved into `destination`, placed and registered: (node, registered)."""
    from amaze.helpers import helpers
    moved = hou.moveNodesTo((builder,), destination)
    if not moved:
        return None, False
    builder = moved[0]
    helpers.auto_place(builder)
    registered = (destination.type().name() != "materiallibrary"
                  or register_in_materiallibrary(destination, builder))    # or it may not render
    return builder, registered


def register_in_materiallibrary(library, builder) -> bool:
    """Make ONE library entry match `builder`; True when one does. ▸r/matlib-entries"""
    from amaze.helpers import helpers
    if library is None or builder is None:
        return False
    lib_parm = library.parm("materials")
    if lib_parm is None:
        return False
    relpath = library.relativePathTo(builder)
    covered = False
    empty_index = 0
    for i in range(1, lib_parm.evalAsInt() + 1):
        en = library.parm("enable%d" % i)
        if en is not None and not en.eval():
            continue
        pat = library.parm("matnode%d" % i)
        if pat is None:
            continue
        if pat.eval() and helpers.node_pattern_match(pat.eval(), relpath):
            covered = True
            break
        mp = library.parm("matpath%d" % i)
        if not empty_index and not pat.eval() and \
                mp is not None and not mp.eval():
            empty_index = i
    if covered:
        return True
    if empty_index:
        index = empty_index
    else:
        index = lib_parm.evalAsInt() + 1
        lib_parm.set(index)
    node_parm = library.parm("matnode%d" % index)
    path_parm = library.parm("matpath%d" % index)
    if node_parm is None or path_parm is None:
        return False
    node_parm.set(relpath)
    container = library.parm("containerpath").eval().rstrip("/")
    path_parm.set(container + "/" + builder.name())
    assign_parm = library.parm("assign%d" % index)
    if assign_parm is not None:
        assign_parm.set(0)
    return True


def karma_destination(prefs):
    """The Material Library the editor is in, else the Material Network it is in, else /mat; or None."""
    handler = NodeHandler(prefs)
    try:
        world = handler._network_context()
    except AttributeError:
        world = "mat"      # no UI (headless): /mat is always valid
    if world == "lop":
        if handler._set_lop_import_path():
            return None
    else:
        handler._import_path = handler.open_material_network() or hou.node("/mat")
    return handler._import_path


def is_material_library(node) -> bool:
    """A LOP Material Library, by type name; any version of it."""
    try:
        return "materiallibrary" in node.type().name()
    except (AttributeError, hou.ObjectWasDeleted):
        return False


def hda_fallbacks_needed(saved_items) -> bool:
    """True when a saved node is an HDA from outside Houdini's install."""
    hfs = (hou.getenv("HFS") or "").rstrip("/")
    for item in saved_items:
        if not isinstance(item, hou.Node):
            continue
        for node in (item,) + tuple(item.allSubChildren()):
            try:
                definition = node.type().definition()
            except AttributeError:
                continue
            if definition is None:
                continue
            lib = definition.libraryFilePath() or ""
            if lib and hfs and not lib.startswith(hfs):
                return True
    return False


def set_shader_value(shader, name: str, value, area: str) -> bool:
    """One plain value onto a shader parm, a list onto its tuple; None keeps the default. ▸r/hou-errors"""
    if value is None:
        return False
    tuple_parm = shader.parmTuple(name)
    if tuple_parm is None:
        debug.event(area, "parm not on the shader", parm=name,
                    shader=shader.type().name())
        return False
    try:
        if isinstance(value, (list, tuple)):
            tuple_parm.set(tuple(float(v) for v in value)[:len(tuple_parm)])
        elif shader.parm(name) is not None:
            shader.parm(name).set(float(value))
        else:
            return False
    except (hou.Error, TypeError, ValueError) as exc:
        debug.event(area, "shader parm not set", parm=name, error=str(exc))
        return False
    return True


def build_material(parent, name, make, produce) -> engine.Converted:
    """THE Material Engine: `make(parent, name)` makes the builder, `produce(builder)` its shader."""
    builder = make(parent, name)
    result = produce(builder)
    if isinstance(result, tuple):
        shader, displacement = (result + (None,))[:2]
    else:
        shader, displacement = result, None

    if shader is not None:
        wire_builder_output(builder, shader, displacement)

    activated = activate_shader_inputs(builder)    # none on a Redshift builder, measured 22.0.508
    if activated:
        debug.event("material", "activated shader inputs",
                    material=name, count=activated)

    builder.layoutChildren()

    wired = shader is None or surface_terminal_wired(builder)
    if not wired:
        debug.event(
            "material", "material has no wired surface terminal",
            material=name, builder=builder.path(),
            children=[c.type().name() for c in builder.children()],
        )
        debug.note("WARNING - '%s' has no wired surface terminal and "
            "will render black (see karma-material-builder.md)" % name)
    return engine.Converted(builder, shader, wired)


def ocio_set() -> bool:
    """Whether $OCIO names a configuration, which every material save renders through; empty is unset."""
    return bool(hou.getenv("OCIO"))


class SaveRefused(Exception):
    """Raised by a save that wrote nothing; its text is the message the interface shows."""


class NodeHandler:
    """Save, import and convert, in the user's open scene."""

    def save_asset_pair(self, mat_path, write_mat, builder_node=None, asset_id="",
                        section=MATERIALS, files=()) -> None:
        """Write `.mat`, `<id>.json`'s builder and the staged `files` as one unit ▸p/asset-write-unit"""
        record_path, builder = "", {}
        preferences = getattr(self, "_preferences", None)    # a partial handler writes no builder
        if builder_node is not None and asset_id and preferences is not None:
            try:
                record_path = asset_record.path_for(
                    preferences, str(asset_id), section)
                builder = capture_builder(builder_node)
            except (hou.Error, hostos.PathOutsideBase, OSError) as exc:
                debug.event("save", "builder not captured - the asset keeps its .mat",
                            asset_id=str(asset_id), error=str(exc))
                record_path, builder = "", {}

        tmp_mat, handed = "", False
        try:
            for destination in (mat_path, record_path):
                if destination and preferences is not None:  # the section folder may not exist yet
                    ensure_asset_folder(preferences, destination)
            tmp_mat = hostos.unique_scratch(mat_path)
            write_mat(tmp_mat)
            if not os.path.exists(tmp_mat) or os.path.getsize(tmp_mat) == 0:
                raise hou.OperationFailed(
                    "the material file was not written (%s)" % mat_path
                )
            staged = list(files)    # (target, a completely written file) and (record, its sections): one change
            pending = getattr(self, "_pending_cop_promote", None)
            if pending:
                staged.append((asset_record.TAKE, pending[1], pending[0]))
                self._pending_cop_promote = None
            staged.append((asset_record.TAKE, mat_path, tmp_mat))
            if record_path:    # read-replace-write: the metadata beside it is kept
                staged.append((asset_record.RECORD, record_path, {asset_record.BUILDER: builder}))
            tmp_mat, handed = "", True    # each staged file is the commit's now, kept or discarded
            if getattr(self, "staging", None) is not None:
                self.staging.extend(staged)    # the caller commits them with the row
            elif preferences is not None:
                asset_record.commit_staged_files(preferences, staged)
            else:
                for kind, target, held in staged:
                    hostos.replace_with_scratch(held, target)
        finally:
            if tmp_mat:
                hostos.discard_scratch(tmp_mat)
            if not handed:
                asset_record.discard(list(files))
            self._discard_pending_cop_promote()

    def after_save_thumbnail(self, update: bool, label: str, asset_id,
                             node_path: str, render, section=MATERIALS) -> None:
        """Render a saved asset's thumbnail: True, False, or None ▸p/after-save-thumbnail"""
        if self.supplied_thumbnail and self._supply_thumbnail(asset_id, section):
            return
        if not update and not (self.render_after_save and self._preferences.render_on_import):
            return
        try:
            rendered = render()
        except Exception as exc:
            debug.exception("%s thumbnail" % label, exc,
                            asset_id=str(asset_id), node=node_path)
            debug.note("%s thumbnail failed (%s) - asset saved and "
                       "registered without one." % (label, exc))
            return
        if rendered is False:
            debug.event("save", "thumbnail did not render",
                        asset_id=str(asset_id), node=node_path, kind=label)
            debug.note("%s thumbnail did not render - asset saved and "
                       "registered without one." % label)

    def _supply_thumbnail(self, asset_id, section=MATERIALS) -> bool:
        """The hosted picture an import supplied, as the asset's picture; False if not."""
        from PySide6 import QtGui
        from amaze.core import tile_icons
        saved = self._put_picture(
            QtGui.QImage(self.supplied_thumbnail),
            lambda: tile_icons.thumbnail_path(self._preferences, str(asset_id), section))
        debug.event("save", "thumbnail from the hosted picture",
                    asset_id=str(asset_id), saved=saved)
        return saved

    def _put_picture(self, image, target_of) -> bool:
        """`image` as a PNG at `target_of()`, staged with the row or put whole; False if not."""
        from amaze.core import guard

        def write(scratch):
            if image.isNull() or not image.save(scratch, "PNG"):
                raise OSError("the picture could not be written as a PNG")
        try:
            target = target_of()
            if not isinstance(self.staging, list):
                return guard.put_rendered(target, write,
                                          library_db.user(self._preferences))
            self.staging.append(asset_record.staged_write(target, write))    # with the row
            return True
        except (OSError, hostos.PathOutsideBase) as exc:
            debug.event("save", "picture not written", error=str(exc))
            return False

    def __init__(self, preferences: prefs.Prefs) -> None:
        self._preferences = preferences
        self.staging = None    # a list: an asset's files stay there until the caller commits them with its row
        self.after_commit = []    # callables that read the staged files, run by the caller after the commit
        self.supplied_thumbnail = ""    # an image an import supplied, saved instead of a render
        self.render_after_save = True    # False: a new save skips its render, a batch follows
        self._builder_node = None
        self._renderer = ""
        self._import_path = None
        self._hou_parent = None
        self._use_existing_node = False
        self._cop_info = {}
        self.texture_inventory, self.sequence_paths = [], []    # what the last save copied and left
        # Promoted with the .mat/.json unit ▸p/asset-write-unit
        self._pending_cop_promote = None
        self._context_override = None

    @staticmethod
    def network_editors() -> list:
        """Every Network Editor pane tab, current tabs first; empty when headless."""
        ui = getattr(hou, "ui", None)
        if ui is None:
            return []
        editors = [pt for pt in ui.paneTabs()
                   if pt.type() == hou.paneTabType.NetworkEditor]
        editors.sort(key=lambda editor: not editor.isCurrentTab())
        return editors

    def get_active_network_editor(self):
        """The visible NetworkEditor, else any, else None when headless."""
        editors = self.network_editors()
        return editors[0] if editors else None

    def get_current_network_node(self) -> None | hou.Node:
        """The displayed network: an explicit override if set, else pwd()."""
        if self._context_override is not None:
            return self._context_override
        editor = self.get_active_network_editor()
        if editor is None:
            return None
        return editor.pwd()

    @property
    def builder_node(self) -> hou.Node:
        return self._builder_node

    @property
    def renderer(self) -> str:
        return self._renderer

    def get_renderer_from_node(self, node: hou.Node) -> str:
        """The renderer a node's type implies, else `_renderer` unchanged: `""` on a new handler."""
        kind = node.type().name()
        for each in renderers.ALL:    # before the MaterialX walk: a marked builder may hold MaterialX
            if ((each.classic_container and kind == each.classic_container)
                    or (each.usd_builder and each.usd_builder in kind)
                    or is_marked_builder(node, each)):
                self._renderer = each.key
                return self._renderer
        if (is_loose_surface(node)
                or (kind == "subnet" and node.type().category() == hou.vopNodeTypeCategory()
                    and _holds_materialx(node))):    # a VOP subnet: an object subnet is no material
            self._renderer = renderers.KARMA.key
        return self._renderer

    def import_targets(self, mat: material.Material, saved_type=None) -> set:
        """Which of {"mat", "lop"} this material can be imported into; `saved_type` saves a read."""
        if renderers.is_karma(mat.renderer):
            return {"mat", "lop"}
        if saved_type is None:
            saved_type = self._saved_builder(mat).get("type", "")
        if saved_type in material_files.LOP_CAPABLE_NODE_TYPES:
            return {"mat", "lop"}
        found = renderers.get(mat.renderer)
        if found is None:
            return {"mat"}
        if saved_as_own_builder(found, saved_type):    # works in both, as Karma's does
            return {"mat", "lop"}
        return {"mat"}

    def _payload_or_refusal(self, mat, section=MATERIALS) -> tuple:
        """(path, `""`) or (`""`, message): the ONLY check. ▸p/material-import-entry"""
        if not material.is_safe_asset_id(mat.mat_id):
            debug.event("import", "refused unsafe asset id",
                        material=mat.name, mat_id=str(mat.mat_id)[:120])
            return ("",
                    debug.Damage(
                        '"%s" cannot be imported: its id is not a usable file '
                        "name, so the files it points at cannot be trusted to "
                        "be inside your library" % mat.name))
        try:
            return (material.payload_path(
                self._preferences, mat.mat_id, library_files.NETWORK_SUFFIX, section), "")
        except hostos.PathOutsideBase:
            debug.event("import", "refused escaping asset path",
                        material=mat.name, mat_id=str(mat.mat_id)[:120])
            return ("",
                    debug.Damage(
                        '"%s" cannot be imported: its files resolve to '
                        "somewhere outside your library" % mat.name))

    def import_asset_to_scene(
        self,
        mat: material.Material,
        target: str = "auto",
        context_node: hou.Node | None = None,
        verify: bool = True,
    ):
        """Import `mat`: (ok, reason or warning, created); `verify` False to stage."""
        self._builder_node = None
        self._context_override = context_node    # the network the target is read from, this import only
        self._builder_cache = {}    # the builder is read once for this import, and only for it
        try:
            ok, reason = self._import_asset_to_scene_inner(mat, target)
            if ok and verify:    # a staging import gets no warning and no cook of its library
                reason = self._verify_import_registration(mat)
        finally:
            self._context_override = None
            self._builder_cache = None
        created = ([self._builder_node]
                   if ok and self._builder_node is not None else [])
        return ok, reason, created

    def _import_asset_to_scene_inner(self, mat: material.Material, target: str = "auto"):
        """Import to `auto`, `mat`, `lop` or `context_node`: (ok, why) ▸p/material-import-entry"""
        from amaze.helpers import helpers
        payload, refusal = self._payload_or_refusal(mat)
        if refusal:
            return (False, refusal)
        problem = empty_file_reason(payload)
        if problem:
            return (False, debug.Damage('"%s" cannot be imported: %s' % (mat.name, problem)))

        saved_type = self._saved_builder(mat).get("type", "")
        if saved_type and not node_type_available(saved_type):
            return (False,
                    '"%s" needs the "%s" node type, which is not '
                    "available in this session - is the %s plugin "
                    "installed?" % (mat.name, saved_type, mat.renderer))

        try:
            ok, reason = self.update_context(mat, target, saved_type)
        except hou.Error as exc:
            return (False, "cannot import here: %s" % exc)
        if not ok:
            return (False, reason)

        self._created_cop_net = None
        self._hou_parent = None
        completed = False
        try:
            with scratch_network() as self._hou_parent:    # in the caller's undo group
                if debug.is_on():
                    debug.event(
                        "import", "routing by renderer",
                        material=mat.name, renderer=mat.renderer,
                        karma_family=renderers.is_karma(mat.renderer),
                        targets=sorted(self.import_targets(mat, saved_type)),
                        saved_node_type=saved_type,
                    )
                rebuilt, refusal = self._load_saved_with_companion(mat, saved_type)
                if not rebuilt:
                    return (False, refusal)

                loaded_ok = True
                if (
                    renderers.is_karma(mat.renderer)
                    and self._builder_node.parent() == self._hou_parent
                ):
                    with debug.timed("import", "move builder to destination"):
                        moved = hou.moveNodesTo(
                            (self._builder_node,), self._import_path
                        )
                        if moved:
                            self._builder_node = moved[0]
                            helpers.auto_place(self._builder_node)

                if self._import_path.type().name() == "materiallibrary":
                    with debug.timed("import", "amaze wiring"):
                        self._entry_covered = register_in_materiallibrary(
                            self._import_path, self._builder_node
                        )

                stamp_asset_id(self._builder_node, mat.mat_id)
                apply_node_color(self._builder_node, mat.node_color)
                completed = True
        except hou.Error as exc:
            if self._hou_parent is None:    # the staging failed before any load
                debug.event("import", "failed", material=mat.name,
                            phase="staging", error=str(exc))
                return (False,
                        messages.MATERIAL_FAILED_TO_IMPORT % mat.name)
            debug.event("import", "failed", material=mat.name,
                        phase="load" if not locals().get("loaded_ok")
                        else "placement", error=str(exc))
            first_line = str(exc).strip().splitlines()[0] if str(exc) else ""
            if locals().get("loaded_ok"):
                return (False,
                        '"%s" was loaded but could not be placed: %s'
                        % (mat.name, first_line or exc))
            return (False,
                    '"%s" could not be imported - a node type in it is '
                    "not available in this session (is the %s plugin "
                    "installed?). %s"
                    % (mat.name, mat.renderer, first_line))
        finally:
            self._hou_parent = None    # removed by `scratch_network`
            if not completed:
                self._undo_cop_companion()
                self._drop_created_container()
        return (True, "")

    def _drop_created_container(self) -> None:
        """Delete the library or matnet THIS import made, only while it is still empty."""
        container = self._import_path
        if container is None or self._use_existing_node:
            return
        try:
            if container.children():
                return
            container.destroy()
            self._import_path = None
        except hou.Error as exc:
            debug.event("import", "could not undo the import container",
                        error=str(exc))

    def _verify_import_registration(self, mat) -> str:
        """Will it SHOW as a material? The warning to show, or empty. Parms only. ▸r/matlib-entries"""
        node = self._builder_node
        if node is None or self._import_path is None:
            return ""
        try:
            if self._import_path.type().name() != "materiallibrary":
                return ""
            problem = ""
            if not node.isMaterialFlagSet():
                problem = "its Material flag is not set"
            elif not getattr(self, "_entry_covered", False):
                problem = "no enabled entry in the library covers it"
            if not problem and debug.is_on():
                import loputils

                hit = any(
                    node in loputils.getEditorNodes(self._import_path, p)
                    for p in loputils.globPrimPaths(
                        self._import_path, "%type(Material)"
                    )
                )
                if not hit:
                    problem = "USD reports no material prim for it"
            if problem:
                debug.event("import", "material may not appear",
                            material=mat.name, reason=problem,
                            library=self._import_path.path())
                return messages.IMPORTED_MATERIAL_MAY_NOT_APPEAR % (
                    mat.name, self._import_path.path(), problem)
        except Exception as exc:
            debug.event("import", "registration check failed",
                        error=str(exc))
        return ""

    def cleanup(self):
        """Remove what THIS import created, its COP companion too; never a context node."""
        try:
            self._remove_import_target()
        finally:
            self._undo_cop_companion()    # one already in the scene for this asset is kept

    def _remove_import_target(self) -> None:
        """Destroy the builder, or the container this import made - never a context node."""
        if not self._import_path:
            return
        target = (self._builder_node if self._use_existing_node
                  else self._import_path)
        if target is None:
            return
        try:
            if target.parent() is None or target.parent().path() == "/":
                debug.event("import", "cleanup refused a context node",
                            node=target.path())
                return
            target.destroy()
        except hou.Error as exc:
            debug.event("import", "cleanup could not remove a node",
                        node=str(target), error=str(exc))

    def update_context(self, mat: material.Material, target: str = "auto",
                       saved_type=None):
        """Set _import_path for target auto|mat|lop; only lop can fail."""
        allowed = self.import_targets(mat, saved_type)

        if target == "mat":
            world = "mat"
        elif target == "lop":
            world = "lop"
        else:  # auto
            world = self._network_context()

        if world == "lop" and "lop" not in allowed:
            return (
                False,
                '"'
                + mat.name
                + '" is a '
                + mat.renderer
                + " VOP material and cannot be imported into a LOP/Solaris "
                + "context. Open /mat in the network editor and import it there.",
            )

        self._use_existing_node = False    # each branch sets whether it reused a node, for THIS import
        if world == "lop":
            refusal = self._set_lop_import_path()
            if refusal:
                return (False, refusal)
        elif world == "sop":
            self._set_sop_import_path()
        else:  # "mat" (and any fallback)
            self._import_path = ((target == "auto" and self.open_material_network())
                                 or hou.node("/mat"))
            self._use_existing_node = True
        return (True, "")

    def _network_context(self) -> str:
        """The editor's context as 'lop', 'sop', or 'mat' (the default), by what the network holds."""
        curr = self.get_current_network_node()
        if curr is None:
            return "mat"
        try:
            holds = curr.childTypeCategory()
        except (AttributeError, hou.OperationFailed):
            return "mat"
        if holds == hou.lopNodeTypeCategory() or is_material_library(curr):
            return "lop"
        if holds == hou.sopNodeTypeCategory():
            return "sop"
        return "mat"

    def open_material_network(self):
        """The Material Network the editor is in, outside LOPs, else None."""
        try:
            curr = self.get_current_network_node()
            if (curr is None or not curr.isMaterialManager()    # /mat and every matnet; not an attribvop
                    or curr.type().category() == hou.lopNodeTypeCategory()):
                return None
        except (AttributeError, hou.ObjectWasDeleted):
            return None
        return curr

    def _set_lop_import_path(self) -> str:
        """The Material Library the editor is in, else the refusal text, creating nothing."""
        from amaze import messages
        curr = self.get_current_network_node()
        if curr is not None and is_material_library(curr):
            self._import_path = curr
            self._use_existing_node = True
            return ""
        return messages.LOP_IMPORT_OUTSIDE_LIBRARY

    def _set_sop_import_path(self) -> None:
        """Reuse or create ONE matnet in the current geo/SOP network."""
        curr = self.get_current_network_node()
        if curr is not None:
            existing = next(
                (child for child in curr.children()
                 if child.type().name() == "matnet"),
                None,
            )
            if existing is not None:
                self._import_path = existing
                self._use_existing_node = True
            else:
                self._import_path = curr.createNode("matnet")
        else:
            self._import_path = hou.node("/mat")
            self._use_existing_node = True

    def _saved_builder(self, mat: material.Material) -> dict:
        """A material's `builder`, `<id>.json` first; cached only during one import or rebuild."""
        held = getattr(self, "_builder_cache", None)
        if held is None:    # outside an import nothing is cached, so nothing can be stale
            return asset_record.saved_builder(self._preferences, mat.mat_id, MATERIALS)
        key = str(mat.mat_id)
        if key not in held:
            held[key] = asset_record.saved_builder(self._preferences, mat.mat_id, MATERIALS)
        return held[key]

    def _load_saved(self, mat: material.Material, saved_type=None) -> tuple:
        """Rebuild the saved builder under `_hou_parent` by its renderer's record: (ok, refusal)."""
        found = renderers.get(mat.renderer)
        if found is None:
            return (False, debug.Damage(
                '"%s" has an unrecognised renderer (%r), so there is '
                "no way to rebuild it. Re-save it from a material "
                "builder, or set its renderer in Info."
                % (mat.name, mat.renderer)))
        if found is renderers.KARMA:
            self.load_interface_mtlx(mat)
            self.load_items_file_mtlx(mat)
            return (True, "")
        if found.builder_mark and saved_type is None:    # only a renderer with its own builder needs it
            saved_type = self._saved_builder(mat).get("type", "")
        if saved_as_own_builder(found, saved_type):
            self.load_own_builder(mat)
        else:
            self.load_interface_other(mat, found.usd_builder, saved_type)
            self.load_items_file(mat)
        return (True, "")

    def _load_saved_with_companion(self, mat: material.Material, saved_type=None) -> tuple:
        """`_load_saved` with the COP companion restored and the builder's op: paths pointed at it."""
        self._created_cop_net = self.restore_cop_companion(mat, self._import_path)
        ok, refusal = self._load_saved(mat, saved_type)
        if ok and self._builder_node is not None:
            self.rewrite_cop_refs((self._builder_node,), self.companion_ref_map(mat))
        return ok, refusal

    @contextlib.contextmanager
    def rebuild_saved(self, mat: material.Material, scratch: hou.Node):
        """A saved asset rebuilt in `scratch` to read: yields its builder, then removes its COP companion."""
        self._hou_parent = scratch
        self._import_path = scratch
        self._use_existing_node = True
        self._created_cop_net = None
        self._builder_cache = {}
        try:
            try:
                ok, refusal = self._load_saved_with_companion(mat)
            finally:
                self._builder_cache = None
            if not ok:
                raise hou.OperationFailed(refusal)
            yield self._builder_node
        finally:
            self._undo_cop_companion()    # one already in the scene for this asset is kept

    def load_interface_mtlx(self, mat: material.Material) -> None:
        """Rebuild the mtlx builder, no exec. ▸p/material-import-entry"""
        self._builder_node = make_karma_builder(
            self._hou_parent, mat.name
        )
        apply_builder(self._builder_node, self._saved_builder(mat))

    def load_interface_other(self, mat: material.Material, builder_name: str,
                             saved_type=None) -> None:
        """Rebuild the saved container bare, no exec; a type this session lacks gets `builder_name`."""
        if saved_type is None:
            saved_type = self._saved_builder(mat).get("type", "")
        saved_type = saved_type or builder_name
        known = node_type_available(saved_type)
        builder = self._hou_parent.createNode(saved_type if known else builder_name)
        for node in builder.children():
            node.destroy()
        if known:
            apply_builder(builder, self._saved_builder(mat))

        builder.setName(      # `setName` takes node names only, so a display name is sanitized
            wording.sanitize_usd_path(mat.name) or "material", unique_name=True)
        builder.setGenericFlag(hou.nodeFlag.Material, True)

        self._builder_node = builder

    def load_items_file(self, mat: material.Material) -> None:
        """Load the .mat into the builder and move the builder, never its children, into place."""
        file_name = material.payload_path(
            self._preferences, mat.mat_id, library_files.NETWORK_SUFFIX, MATERIALS)

        problem = load_items_strict(self._builder_node, file_name)  # names an unreadable file; it raises no OSError
        from amaze.helpers import helpers
        if problem:
            raise hou.OperationFailed(problem)

        texstore.resolve_parms(    # the whole container, before it moves
            self._builder_node, self._preferences, helpers.houdini_path, os.path.dirname(file_name))

        new_mat = hou.moveNodesTo((self._builder_node,), self._import_path)  # type: ignore
        if not new_mat:
            raise hou.OperationFailed(
                'nothing could be moved into place for "%s" - its '
                "saved files look corrupt" % mat.name
            )
        self._builder_node = new_mat[0]
        helpers.auto_place(self._builder_node)

    def _load_into_holder(self, mat: material.Material) -> list:
        """Load the .mat into the holder `_builder_node`: the nodes it added, textures resolved."""
        file_name = material.payload_path(
            self._preferences, mat.mat_id, library_files.NETWORK_SUFFIX, MATERIALS)
        pre_existing = set(self._builder_node.children())
        problem = load_items_strict(self._builder_node, file_name)
        if problem:
            raise hou.OperationFailed(problem)
        loaded = [
            c for c in self._builder_node.children() if c not in pre_existing
        ]
        if not loaded:
            raise hou.OperationFailed(nothing_loaded(mat.name, file_name))
        from amaze.helpers import helpers
        texstore.resolve_parms(    # before any move, spelled as Write Paths As says
            self._builder_node, self._preferences, helpers.houdini_path, os.path.dirname(file_name))
        return loaded

    def _place_whole_builder(self, mat: material.Material, inner) -> None:
        """The .mat held the builder itself: move it out of its holder into place, drop the holder."""
        from amaze.helpers import helpers
        moved = hou.moveNodesTo((inner,), self._import_path)[0]  # type: ignore
        holder = self._builder_node
        self._builder_node = moved
        holder.destroy()
        moved.setName(wording.sanitize_usd_path(mat.name) or "material", unique_name=True)
        moved.setGenericFlag(hou.nodeFlag.Material, True)
        helpers.auto_place(moved)
        if not surface_terminal_wired(moved):
            debug.note('Amaze: "%s" imported, but nothing is wired to its '
                "surface output - it will render black."
                % mat.name)
            debug.event("import", "surface terminal not wired",
                        material=mat.name, node=moved.path())

    def load_own_builder(self, mat: material.Material) -> None:
        """A renderer's own builder is saved whole, so one loaded subnet IS the material. ▸r/octane-builder"""
        from amaze.helpers import helpers
        self._builder_node = self._hou_parent.createNode("subnet")    # the holder
        loaded = self._load_into_holder(mat)
        if len(loaded) == 1 and loaded[0].type().name() == "subnet":
            self._place_whole_builder(mat, loaded[0])
            return
        holder = self._builder_node    # loose nodes: the holder is their container, as before
        holder.setName(wording.sanitize_usd_path(mat.name) or "material", unique_name=True)
        holder.setGenericFlag(hou.nodeFlag.Material, True)
        self._builder_node = hou.moveNodesTo((holder,), self._import_path)[0]  # type: ignore
        helpers.auto_place(self._builder_node)

    def load_items_file_mtlx(self, mat: material.Material) -> None:
        """Karma's load: the wrap is kept and the terminal picked by output data type ▸r/node-items"""
        loaded = self._load_into_holder(mat)
        from amaze.helpers import helpers
        if len(loaded) == 1 and loaded[0].type().name() == "subnet":
            self._place_whole_builder(mat, loaded[0])
            return
        replace_stock_connectors(self._builder_node, loaded)    # one wired set, not two ▸r/save-shape

        shader_node = None
        displacement_node = None
        collect_nodes = []
        for child in loaded:
            tname = child.type().name()
            if tname == "collect":
                collect_nodes.append(child)
            elif tname == "mtlxdisplacement" and displacement_node is None:
                displacement_node = child
            elif tname in CONNECTORS:
                continue
            elif shader_node is None and (
                "surface" in child.outputDataTypes()
                or tname == "subnet"
            ):
                shader_node = child
                child.setGenericFlag(hou.nodeFlag.Material, True)
        wire_builder_output(self._builder_node, shader_node, displacement_node)
        if shader_node is not None and not surface_terminal_wired(
            self._builder_node
        ):
            debug.event(
                "karma", "loaded material has no wired surface terminal",
                material=mat.name, builder=self._builder_node.path(),
            )
            debug.note("WARNING - loaded '%s' has no wired surface "
                "terminal and will render black" % mat.name)
        kept = [c for c in loaded if c not in collect_nodes]
        for collect in collect_nodes:
            collect.destroy()
        place_connectors_beside(
            [c for c in self._builder_node.children() if c not in kept], kept)
        helpers.auto_place(self._builder_node)

    COP_LIB_ROOT = "/obj/Amaze"    # the token written in saved files; the import maps it to the companion

    @property
    def cop_info(self) -> dict:
        """COP companion info from the last save ({} if none)"""
        return self._cop_info

    def _find_cop_container(self, cop_node):
        """Walk up from a COP node to the network node containing it"""
        n = cop_node
        while n is not None:
            try:
                cat = n.type().category().name().lower()
            except AttributeError:
                return None
            if cat not in ("cop2", "cop"):
                return n
            n = n.parent()
        return None

    def _collect_cop_refs(self, nodes) -> list:
        """op: parms referencing COPs, as (parm, cop_node, container)."""
        refs = []
        for parm, raw in op_path_parms(nodes):
            for p in re.findall(r"op:(/[\w/\.\-]+)", raw):
                target = hou.node(p)
                if target is None:
                    continue
                try:
                    cat = target.type().category().name().lower()
                except AttributeError:
                    continue
                if cat not in ("cop2", "cop"):
                    continue
                container = self._find_cop_container(target)
                if container is None:
                    continue
                refs.append((parm, target, container))
        return refs

    def _discard_pending_cop_promote(self) -> None:
        """Drop a staged companion that will never be promoted."""
        pending = getattr(self, "_pending_cop_promote", None)
        self._pending_cop_promote = None
        if pending:
            hostos.discard_scratch(pending[0])

    def prepare_cop_companion(self, nodes, asset_id: str, net_name: str, textures: list) -> dict:
        """op: COP networks saved as a companion, their pictures staged in `textures`: the rewrite map"""
        self._cop_info = {}
        self._discard_pending_cop_promote()
        refs = self._collect_cop_refs(nodes)
        if not refs:
            return {}

        net_name = wording.sanitize_usd_path(net_name, digit_may_lead=True)    # the token existing libraries already contain
        containers = []
        for _parm, _target, container in refs:
            if container not in containers:
                containers.append(container)

        file_name = material.payload_path(
            self._preferences, asset_id, COMPANION_SUFFIX, MATERIALS)

        rename_map = {}
        net_type = containers[0].type().name()
        with scratch_network("subnet") as staging_parent:    # in `save_node`'s undo disabler
            try:
                staging = staging_parent.createNode(net_type)
            except hou.Error:
                category = ""
                try:
                    category = containers[0].childTypeCategory().name()
                except (AttributeError, hou.OperationFailed):
                    pass
                net_type = cop_nodes.CONTAINER_FOR.get(
                    category, "copnet")
                staging = staging_parent.createNode(net_type)
            for container in containers:
                items = container.allItems()
                try:
                    copies = staging.copyItems(items)
                except (AttributeError, hou.OperationFailed):
                    items = container.children()
                    copies = hou.copyNodesTo(items, staging)
                for orig, copy in zip(items, copies):
                    if isinstance(orig, hou.Node):
                        rename_map[orig.path()] = copy.name()
            ensure_asset_folder(self._preferences, file_name)  # staged before save_asset_pair runs ▸p/asset-write-unit
            self._copy_textures(staging, os.path.dirname(file_name), textures)    # a File COP's picture
            scratch = hostos.unique_scratch(file_name)
            self._pending_cop_promote = (scratch, file_name)
            try:
                staging.saveItemsToFile(
                    staging.allItems(), scratch,
                    save_hda_fallbacks=hda_fallbacks_needed(
                        staging.allItems())
                )
                if not os.path.exists(scratch) or \
                        os.path.getsize(scratch) == 0:
                    raise hou.OperationFailed(
                        "the companion network file was not written (%s)"
                        % file_name)
            except Exception:
                self._discard_pending_cop_promote()
                raise

        path_map = {}
        for _parm, target, container in refs:
            rel = target.path()[len(container.path()) + 1 :]
            parts = rel.split("/")
            top_orig = container.path() + "/" + parts[0]
            parts[0] = rename_map.get(top_orig, parts[0])
            path_map["op:" + target.path()] = (
                "op:" + self.COP_LIB_ROOT + "/" + net_name + "/" + "/".join(parts)
            )

        self._cop_info = {"name": net_name, "type": net_type}
        debug.event("save", "cop networks saved",
                    count=len(containers),
                    root=self.COP_LIB_ROOT, name=net_name)
        return path_map

    def rewrite_cop_refs(self, nodes, path_map: dict) -> None:
        """Rewrite op: refs on Amaze's own copies, never on the artist's nodes."""
        if not path_map:
            return
        keys = sorted(path_map.keys(), key=len, reverse=True)
        for parm, raw in list(op_path_parms(nodes)):
            new = raw
            for key in keys:
                new = new.replace(key, path_map[key])
            if new != raw:
                try:
                    parm.set(new)
                except (hou.OperationFailed, hou.PermissionError) as exc:    # locked or keyframed ▸r/hou-errors
                    debug.event("cop", "op: path not rewritten", parm=parm.path(), error=str(exc))

    def _undo_cop_companion(self) -> None:
        """Remove a companion THIS import created; a reused one is left."""
        created = getattr(self, "_created_cop_net", None)
        self._created_cop_net = None
        if created is not None:
            try:
                created.destroy()
            except hou.Error as exc:
                debug.event("import", "could not undo the COP companion",
                            error=str(exc))

    @staticmethod
    def _companion_parent_network(beside):
        """The companion's network: /stage beside a library, /obj for /mat, the geo for a matnet."""
        obj = hou.node("/obj")
        if beside is None:
            return obj
        type_name = beside.type().name()
        parent = beside.parent()
        if "materiallibrary" in type_name and parent is not None:
            return parent
        if type_name == "matnet" and parent is not None and parent.type().name() == "geo":
            return parent
        return obj

    def companion_ref_map(self, mat) -> dict:
        """The token path in saved files, mapped to where this import put the COP network."""
        info = getattr(mat, "cop_net", {}) or {}
        companion_path = getattr(self, "_cop_companion_path", None)
        if not info.get("name") or not companion_path:
            return {}
        return {"op:" + self.COP_LIB_ROOT + "/" + info["name"]: "op:" + companion_path}

    def restore_cop_companion(self, mat: material.Material, beside):
        """Restore the saved COP network beside `beside`; returns only what THIS call made."""
        from amaze.helpers import helpers
        self._cop_companion_path = None
        info = getattr(mat, "cop_net", {}) or {}
        if not info or not info.get("name"):
            return
        file_name = material.payload_path(      # the same call the writer uses
            self._preferences, mat.mat_id, COMPANION_SUFFIX, MATERIALS)
        if not os.path.exists(file_name):
            debug.note("COP companion file missing for " + mat.name + " - skipped")
            return
        parent_network = self._companion_parent_network(beside)
        if parent_network is None:
            debug.note("no network for the COP companion of " + mat.name + " - skipped")
            return
        existing = next((child for child in parent_network.children()    # by asset id, never by name
                         if child.userData(COMPANION_OF) == str(mat.mat_id)
                         and child.childTypeCategory() is not None
                         and child.childTypeCategory().name() in ("Cop", "Cop2")), None)
        if existing is not None:
            self._cop_companion_path = existing.path()
            debug.event("import", "cop restored",
                        name=existing.name(), reused=True)
            return
        try:
            copnet = parent_network.createNode(info.get("type", "copnet"))
        except hou.Error:
            copnet = parent_network.createNode("copnet")
        try:
            copnet.setName(info["name"], unique_name=True)
        except hou.OperationFailed:
            pass
        try:
            copnet.loadItemsFromFile(file_name)
        except hou.LoadWarning as warning:    # a load that SUCCEEDED: destroying it would break the references
            debug.event("import", "cop companion load warning (non-fatal)",
                        material=mat.name, node=copnet.path(),
                        warning=str(warning)[:300])
        except (OSError, hou.Error) as exc:
            debug.event("import", "cop companion load failed",
                        material=mat.name, error=str(exc))
            copnet.destroy()
            return
        clear_inherited_stamps(copnet)    # ▸r/inherited-asset-ids
        texstore.resolve_parms(    # a File COP's own copy, spelled as Write Paths As says
            copnet, self._preferences, helpers.houdini_path, os.path.dirname(file_name))
        copnet.setUserData(COMPANION_OF, str(mat.mat_id))    # reused only for this asset
        helpers.auto_place(copnet)
        self._cop_companion_path = copnet.path()
        debug.event("import", "cop restored",
                    name=info["name"], reused=False)
        return copnet

    def save_node_cop(
        self,
        node: hou.Node,
        asset_id: str,
        update: bool = False,
        items: list | None = None,
    ) -> None:
        """Save a COP network, or a selection in one; SaveRefused when it is empty. ▸r/node-items"""
        from amaze.helpers import helpers
        from amaze.render import thumbs
        if items is not None:
            net = node.parent()
            selection_nodes = [i for i in items if isinstance(i, hou.Node)]
            if not selection_nodes:
                raise SaveRefused(messages.NO_NODES_SELECTED_TO_SAVE)
        else:
            net = node
            selection_nodes = None
            if not node.children():
                raise SaveRefused(messages.NETWORK_EMPTY_NOTHING_TO_SAVE)
        file_name = material.payload_path(
            self._preferences, str(asset_id), library_files.NETWORK_SUFFIX, NODES)
        saved_items = items if items is not None else net.allItems()
        self.save_asset_pair(
            file_name,
            lambda path: net.saveItemsToFile(
                saved_items, path,
                save_hda_fallbacks=hda_fallbacks_needed(saved_items),
            ),
            builder_node=net, asset_id=str(asset_id), section=NODES,
        )

        self._cop_info = {}
        source = helpers.pick_cop_display_child(      # by NAME, read NOW from the scene
            net, children=selection_nodes)
        if source is not None:
            self._cop_info = {"thumb_node": source.name()}
            debug.event("save", "cop thumb source", source=source.name())
        else:
            debug.event("save", "cop thumb source", source=None)

        context = cop_nodes.context_of(node, items)
        thumb_node = self._cop_info.get("thumb_node", "")

        def render_later():    # a SOP thumbnail is rendered from the saved archive, so it runs after the commit
            self.after_save_thumbnail(
                update, "Network", asset_id, node.path(),
                lambda: thumbs.ThumbNailRenderer(self._preferences).render_network_thumbnail(
                    context, asset_id, thumb_node), NODES)
        if self.staging is None:
            render_later()
        else:
            self.after_commit.append(render_later)

    def import_cop_asset(
        self,
        mat: material.Material,
        context_node: hou.Node | None = None,
    ):
        """The COP import seam: (ok, reason, created), nodes then notes, boxes, dots; [] on refusal."""
        self._imported_cop_nodes = []
        self._imported_cop_notes_boxes_dots = []    # notes, boxes and dots, after the nodes
        ok, reason = self._import_cop_asset_inner(
            mat, context_node=context_node)
        created = (list(self._imported_cop_nodes)
                   + list(self._imported_cop_notes_boxes_dots)) if ok else []
        return ok, reason, created

    def _import_cop_asset_inner(
        self,
        mat: material.Material,
        context_node: hou.Node | None = None,
    ):
        """Rebuild a COP asset: directly into a matching context, else in a new container."""
        from amaze.helpers import helpers
        file_name, refusal = self._payload_or_refusal(mat, NODES)
        if refusal:
            return (False, refusal)
        if not os.path.exists(file_name):
            return (False, debug.Damage(
                '"%s": asset file is missing on disk.' % mat.name))
        problem = empty_file_reason(file_name)
        if problem:
            return (False, debug.Damage('"%s": %s.' % (mat.name, problem)))
        context = str(getattr(mat, "renderer", "") or "").strip().title() \
            or "Cop"
        net_type = material_files.get_saved_node_type(self._preferences, mat, NODES) or \
            cop_nodes.CONTAINER_FOR.get(context, "copnet")

        dest = context_node
        if dest is None:
            editor = self.get_active_network_editor()
            dest = editor.pwd() if editor is not None else None

        dest_context = ""
        if dest is not None:
            try:
                dest_context = dest.childTypeCategory().name()
            except (AttributeError, hou.OperationFailed):
                dest_context = ""

        if dest is not None:
            if dest_context == context:
                before = set(dest.children())
                held = {item.path() for item in dest.allItems()}    # notes, boxes and dots too
                missing = ""
                try:
                    dest.loadItemsFromFile(file_name)
                except hou.LoadWarning as warning:    # before hou.Error: loaded, with warnings ▸r/node-items
                    missing = missing_node_type(warning)    # a stand-in of another type was made
                    debug.event("import", "network load warning",
                                file=file_name, node=dest.path(),
                                warning=str(warning)[:300])
                except (OSError, hou.Error) as exc:
                    return (
                        False,
                        debug.Damage(
                            '"%s": failed to load into %s (%s).'
                            % (mat.name, dest.path(), exc)),
                    )
                new_children = [
                    c for c in dest.children() if c not in before
                ]
                if missing or not new_children:    # the load added no node, whatever its messages ▸r/node-items
                    for item in dest.allItems():
                        if item.path() not in held:
                            try:
                                item.destroy()    # the refusal leaves the artist's network as it was
                            except hou.ObjectWasDeleted:
                                pass
                    return (False, messages.NODE_TYPE_NOT_AVAILABLE % (mat.name, missing) if missing
                            else debug.Damage(nothing_loaded(mat.name, file_name)))
                for loaded in new_children:    # only what this load added ▸r/inherited-asset-ids
                    clear_inherited_stamps(loaded, include_self=True)
                self._imported_cop_nodes = list(new_children)
                self._imported_cop_notes_boxes_dots = [    # moved with the nodes, as a paste moves them
                    item for item in dest.allItems()
                    if item.path() not in held and not isinstance(item, hou.Node)]
                helpers.clear_of(    # saved arrangement kept, as a paste keeps it; a drop point moves it after
                    self._imported_cop_nodes + self._imported_cop_notes_boxes_dots,
                    [item for item in dest.allItems() if item.path() in held])
                return (True, "")

        container = None
        if dest is not None:
            build_type = cop_nodes.container_type_in(
                dest, context, net_type
            )
            if build_type is None:
                return (
                    False,
                    '"%s" holds %s nodes and a %s network cannot hold '
                    "them - open a matching context first."
                    % (mat.name, context.upper(),
                       (dest_context or "that").upper()),
                )
            try:
                container = dest.createNode(build_type)
            except hou.Error:
                container = None
        if container is None:
            home = hou.node("/obj")
            fallback = cop_nodes.container_type_in(
                home, context, net_type) or net_type
            try:
                container = home.createNode(fallback)
            except hou.Error:
                return (
                    False,
                    '"%s": could not create a %s node in the current '
                    "network or /obj." % (mat.name, fallback),
                )
        try:
            try:
                container.setName(
                    wording.sanitize_usd_path(mat.name), unique_name=True
                )
            except hou.OperationFailed:
                pass
            target = cop_nodes.load_target_in(container, context)    # ▸r/hda-wrappers
            held = set(target.children())
            target.loadItemsFromFile(file_name)
        except hou.LoadWarning as warning:    # before hou.Error: the load succeeded
            debug.event("import", "network load warning",
                        file=file_name, node=container.path(),
                        warning=str(warning)[:300])
            missing = missing_node_type(warning)    # a stand-in of another type was made
            if missing:
                container.destroy()
                return (False, messages.NODE_TYPE_NOT_AVAILABLE % (mat.name, missing))
        except (OSError, hou.Error) as exc:
            container.destroy()
            return (
                False,
                debug.Damage(
                    '"%s": failed to load the saved network (%s).'
                    % (mat.name, exc)),
            )
        if not [child for child in target.children() if child not in held]:
            container.destroy()    # created here and empty: never left in the scene with a stamp
            return (False, debug.Damage(nothing_loaded(mat.name, file_name)))
        clear_inherited_stamps(container)    # before the container's own stamp below ▸r/inherited-asset-ids
        helpers.auto_place(container)
        stamp_asset_id(container, mat.mat_id)
        apply_node_color(container, mat.node_color)
        container.setCurrent(True, True)    # current and selected, as a node from the Tab menu is
        self._imported_cop_nodes = [container]
        return (True, "")

    def save_node(self, node: hou.Node, asset_id: str, update: bool) -> None:
        """Save a material node's files and its thumbnail, else SaveRefused; the library is untouched."""
        from amaze.helpers import helpers
        self.texture_inventory = []    # filled by the save; add_asset/update copy it onto the row
        self.sequence_paths = []    # the paths that change over time, left as written and not copied
        if not ocio_set():
            raise SaveRefused(messages.OCIO_NOT_SET)
        renderer = renderers.get(self._renderer)
        if renderer is None:
            raise SaveRefused(messages.NODE_IS_NOT_A_MATERIAL_BUILDER)
        try:
            with helpers.preserving_selection_and_current(), \
                    hou.undos.disabler(), \
                    hou.InterruptableOperation(    # the staging copies select themselves
                        "Rendering", "Performing Tasks",
                        open_interrupt_dialog=True):
                self._save_copy(node, asset_id, update, renderer)    # all scratch work ▸r/undo-groups
        finally:
            self._discard_pending_cop_promote()    # a save that never reached `save_asset_pair` keeps no companion

    def _copy_textures(self, copy: hou.Node, own_dir: str, textures: list) -> None:
        """The files Amaze's `copy` reads, staged into `own_dir`; its own paths kept on the save."""
        for token in texstore.copy_into_library(
                copy, self._preferences, own_dir, textures, self.sequence_paths):
            if token not in self.texture_inventory:    # a picture both the material and its COPs read
                self.texture_inventory.append(token)

    def _save_copy(self, node: hou.Node, asset_id: str, update: bool, renderer) -> None:
        """Every material save: a scratch copy, its textures copied in, the pair written, a render."""
        from amaze.helpers import helpers
        from amaze.render import thumbs
        asset_id = str(asset_id)
        kind = node.type().name()
        loose = renderer is renderers.KARMA and is_loose_surface(node)
        whole = not loose and (renderer is renderers.KARMA or is_marked_builder(node, renderer))
        sources = ([n for n in helpers.get_connected_nodes(loose_root(node))
                    if n.type().name() not in CONNECTORS]
                   if loose else [node])    # kept as a list: the thumbnail stage reads it as one
        file_name = material.payload_path(
            self._preferences, asset_id, library_files.NETWORK_SUFFIX, MATERIALS)
        textures, handed = [], False    # the save owns the staged textures once it is called
        try:    # the staged textures are discarded on every path that does not hand them on
            path_map = self.prepare_cop_companion(tuple(sources), asset_id, node.name(), textures)
            with scratch_network() as staging:    # in `save_node`'s undo disabler
                root = (copy_network(sources, staging) if loose
                        else hou.copyNodesTo((node,), staging)[0])  # type: ignore
                if kind == renderer.classic_container:    # saved as the USD builder; the scene node stays
                    root = engine.ready_for_solaris(root, renderer.key)
                    if root.type().name() != renderer.usd_builder:
                        raise hou.OperationFailed("it could not be rebuilt as %s" % renderer.usd_builder)
                if path_map:
                    self.rewrite_cop_refs((root,), path_map)
                self._copy_textures(    # on the copy: the scene node stays untouched
                    root, os.path.dirname(file_name), textures)
                holder, items = ((staging, (root,)) if whole    # a builder subnet keeps its own data
                                 else (root, root.allItems()))    # NOT children(): a dot is no child ▸r/node-items
                handed = True
                self.save_asset_pair(
                    file_name,
                    lambda path: holder.saveItemsToFile(
                        items, path, save_hda_fallbacks=hda_fallbacks_needed(items)),
                    builder_node=root, asset_id=asset_id, files=textures)
        finally:
            if not handed:
                asset_record.discard(textures)
        self.after_save_thumbnail(
            update, renderer.key, asset_id, node.path(),
            lambda: thumbs.ThumbNailRenderer(self._preferences).create_thumb(
                renderer.key, sources if loose else node, asset_id))
