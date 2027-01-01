"""A .mtlx to flat `mtlx*` VOP nodes translator, on Houdini's MaterialX Python API."""

from __future__ import annotations

import functools
import os

import hou

from amaze.conversion.materials import walker
from amaze.core import debug, matx_sources, texstore
from amaze.helpers import hostos


_TYPE_OVERRIDES = {  # categories whose VOP type is not mtlx<category> or its ::2.0
    "surfacematerial": None,       # the material prim - the builder node is the material, none is made
}

_BY_INPUT_TYPE = {  # (category, type of input `in`) -> VOP type: Houdini has one VOP per type here
    ("separate3", "color3"): "mtlxseparate3c", ("separate3", "vector3"): "mtlxseparate3v",
    ("separate4", "color4"): "mtlxseparate4c", ("separate4", "vector4"): "mtlxseparate4v",
}


def _vop_type_for(mnode, parent: hou.Node) -> str | None:
    """The VOP node type for a MaterialX node, by its category and the type of its input."""
    category, source = mnode.getCategory(), mnode.getInput("in")
    if category in _TYPE_OVERRIDES:
        return _TYPE_OVERRIDES[category]
    split = _BY_INPUT_TYPE.get((category, source.getType() if source is not None else ""))
    if split:
        return split
    for candidate in ("mtlx" + category, "mtlx" + category + "::2.0"):
        try:
            if parent.type().childTypeCategory().nodeType(candidate) is not None:
                return candidate
        except Exception:
            pass
    return "mtlx" + category      # let createNode fail and be reported


@functools.lru_cache(maxsize=1)
def _definitions():
    """The node definitions of Houdini and its plugins, read once."""
    import MaterialX as mx
    library = mx.createDocument()
    mx.loadLibraries([], mx.FileSearchPath(), library)    # by folder name, only the first plugin's is read
    return library


def _signature(mnode, vnode: hou.Node) -> str | None:
    """The signature of `vnode` with the input types of `mnode`; None when it has none."""
    definition = mnode.getNodeDef("", True)    # an exact match of the types, else the nearest
    name = definition.getName() if definition is not None else ""
    return next((token for token in ("default", "".join(name.split("_")[2:]))    # ND_mix_color3: color3
                 if name and vnode.shaderNameForSignature(token) == name), None)


def _holder(inp):
    """The input holding `inp`'s value or connection: its nodegraph's input it names, or itself."""
    return inp.getInterfaceInput() if inp.getInterfaceName() else inp


def _resolve_file(value: str, mtlx_dir: str, prefix: str, anywhere: bool = False) -> str:
    """A .mtlx file value as a path, of a download only inside `mtlx_dir`: else empty and logged."""
    if not value:
        return value
    value = value.replace("\\", "/")    # a Windows-authored `textures\map.png` must resolve on Unix
    allowed = []
    for base in ([os.path.join(mtlx_dir, prefix, value)] if prefix else []) + [os.path.join(mtlx_dir, value)]:
        try:
            allowed.append(os.path.normpath(base if anywhere else hostos.contained_join(mtlx_dir, base)))
        except hostos.PathOutsideBase:
            continue
    if allowed:
        return next((path for path in allowed if texstore.files_of(path)), allowed[0])
    debug.event("matx", "texture reference refused - outside the "
                        "downloaded package", value=str(value)[:120])
    return ""


_TUPLE_TYPES = ("color3", "vector3", "color4", "vector4", "vector2")
_TYPED = {    # a MaterialX value type -> how one of its parts is read; everything else is a float
    "integer": lambda part: int(float(part)),
    "string": str,
    "filename": str,
    "boolean": lambda part: 1 if part.strip().lower() in ("true", "1") else 0,
}


def _set_value(node: hou.Node, parm_name: str, mtlx_type: str, value_str: str):
    """Set a constant input value on the parm that holds it for its MaterialX type."""
    if value_str is None:
        return
    parts = value_str.split(",") if mtlx_type in _TUPLE_TYPES else [value_str]
    try:
        values = [_TYPED.get(mtlx_type, float)(part) for part in parts]
        held = walker.input_parm(node, parm_name, walker.effective_signature(node), len(values))
        if held is None:
            _DROPPED.append("%s.%s" % (node.name(), parm_name))
        else:
            held.set(tuple(values[: len(held)]))
    except (hou.Error, ValueError) as exc:  # collected in _DROPPED for the caller to report
        _DROPPED.append("%s.%s (%s)" % (node.name(), parm_name, exc))


_DROPPED: list = []  # inputs _set_value dropped during the current build; build_material reports and clears them


def _named_by(material, slot: str, vop_by_path: dict):
    """The VOP built for the node the document's `material` names in `slot`; None if none was."""
    held = material.getInput(slot) if material is not None else None
    source = held.getConnectedNode() if held is not None else None
    return vop_by_path.get(source.getNamePath()) if source is not None else None


def _named_few(items, limit: int = 6) -> str:
    """The first few names, then a count of the rest."""
    names = [str(item) for item in items]
    shown = ", ".join(names[:limit])
    if len(names) <= limit:
        return shown
    return "%s, and %d more" % (shown, len(names) - limit)


def convert_one(item, _stopped, _to, builder: hou.Node, only: str = ""):
    """The Conversion Engine's call: the .mtlx `item.source` in `builder`: (shader, displacement)."""
    built = build_material(item.source, builder, item.name, only)
    return built if built[0] is not None else None


def _read_by(material) -> set:
    """The name paths of the nodes `material` reads, directly or through others."""
    found, waiting = set(), [material]
    while waiting:
        for inp in waiting.pop().getInputs():
            source = inp.getConnectedNode()
            if source is not None and source.getNamePath() not in found:
                found.add(source.getNamePath())
                waiting.append(source)
    return found


def build_material(mtlx_path: str, builder: hou.Node, name: str, only: str = ""):
    """A download's .mtlx, or `only` that material of a local one, as VOPs: (shader, displacement)."""
    _DROPPED.clear()  # an early return below must not carry entries into the next material's report
    try:
        doc = matx_sources.mtlx_document(mtlx_path)
    except ImportError as exc:
        debug.note(
            "Houdini's MaterialX support could not be loaded (%s), so "
            "this material could not be built. Your scene is "
            "unchanged." % exc)
        return (None, None)
    except Exception as exc:
        debug.note(  # the path goes in the data, not the sentence
            "the downloaded MaterialX file for this material could "
            "not be read (%s), so nothing was built. Your scene is "
            "unchanged." % exc, path=mtlx_path)
        return (None, None)

    mtlx_dir = os.path.dirname(mtlx_path)

    all_mtlx_nodes = [node for node in doc.getNodes()    # every graph flattened; key by getNamePath()
                      if node.getCategory() != "surfacematerial"]
    for graph in doc.getNodeGraphs():
        all_mtlx_nodes.extend(graph.getNodes())
    material = doc.getNode(only) if only else next(iter(doc.getMaterialNodes()), None)
    if only:
        wanted = _read_by(material)
        all_mtlx_nodes = [node for node in all_mtlx_nodes if node.getNamePath() in wanted]
    doc.setDataLibrary(_definitions())    # after the lists: it adds its own nodegraphs to them

    vop_by_path = {}               # mtlx name path -> VOP node
    skipped = []                   # name (category) pairs with no VOP type here
    for mnode in all_mtlx_nodes:  # pass 1: create a VOP node for each, set constant values + signature
        vtype = _vop_type_for(mnode, builder)
        if vtype is None:
            continue
        try:
            vnode = builder.createNode(vtype)
        except hou.Error:
            skipped.append("%s (%s)"
                           % (mnode.getName(), mnode.getCategory()))
            continue
        try:
            vnode.setName(mnode.getName(), unique_name=True)
        except hou.OperationFailed:
            pass
        vop_by_path[mnode.getNamePath()] = vnode

        sig_parm = vnode.parm("signature")
        if sig_parm is not None:
            signature = _signature(mnode, vnode)
            if signature is None:
                _DROPPED.append("%s.signature (%s %s)" % (vnode.name(), mnode.getCategory(), mnode.getType()))
            else:
                sig_parm.set(signature)

        for inp in mnode.getInputs():
            held = _holder(inp)
            if held is None:    # an interfacename its nodegraph has no input for
                _DROPPED.append("%s.%s (%s)" % (vnode.name(), inp.getName(), inp.getInterfaceName()))
                continue
            if held.getValue() is None:
                continue            # a connection, handled in pass 2
            if inp.getType() == "filename":
                resolved = _resolve_file(held.getValueString(), mtlx_dir, held.getActiveFilePrefix(),
                                         anywhere=bool(only))
                fp = vnode.parm(inp.getName())
                if fp is not None:
                    fp.set(resolved)
                cs = held.getAttribute("colorspace")    # the input's own; without one, the signature sets it
                csp = vnode.parm("filecolorspace")
                if cs and csp is not None:
                    try:
                        csp.set(cs)
                    except hou.Error as exc:    # a colour space the menu does not hold
                        _DROPPED.append("%s.filecolorspace %s (%s)" % (vnode.name(), cs, exc))
            else:
                _set_value(vnode, inp.getName(), inp.getType(),
                           held.getValueString())

    if skipped:
        debug.event("import", "vop nodes skipped", nodes=skipped)
        debug.note(
            "left out %d node%s with no Houdini equivalent: %s. "
            "Everything else in the material was built."
            % (len(skipped), "" if len(skipped) == 1 else "s",
               _named_few(skipped)))

    def _wire_from(mnode):
        """Each connected input of `mnode` wired from the VOP output its connection names."""
        vnode = vop_by_path.get(mnode.getNamePath())
        if vnode is None:
            return
        for inp in mnode.getInputs():
            held, source = _holder(inp), inp.getConnectedNode()    # MaterialX's own lookup
            if held is None or source is None:
                continue
            passed = held.getConnectedOutput()    # a nodegraph output names the node output it passes
            output = passed.getOutputString() if passed is not None else held.getOutputString()
            src = vop_by_path.get(source.getNamePath())
            at = (src.outputIndex(output) if output else 0) if src is not None else -1
            if at < 0:    # outputIndex answers -999 for an output the VOP does not have
                _DROPPED.append("%s.%s (%s.%s)" % (vnode.name(), inp.getName(), source.getName(),
                                                   output or "out"))
                continue
            try:
                vnode.setNamedInput(inp.getName(), src, at)
            except hou.Error as exc:    # InvalidInput is a sibling of OperationFailed ▸r/hou-errors
                _DROPPED.append("%s.%s (%s)" % (vnode.name(), inp.getName(), exc))

    for mnode in all_mtlx_nodes:  # pass 2: wire connections, now that every node exists
        _wire_from(mnode)
    if _DROPPED:  # note() is the message the user sees with Debug Mode off
        debug.event("import", "mtlx inputs dropped", inputs=list(_DROPPED))
        debug.note(
            "left %d MaterialX input%s at the default value: %s. The "
            "material was built, but may not look exactly like the "
            "original." % (len(_DROPPED),
                           "" if len(_DROPPED) == 1 else "s",
                           _named_few(_DROPPED)))
        _DROPPED.clear()

    shader, displacement = (_named_by(material, slot, vop_by_path)
                            for slot in ("surfaceshader", "displacementshader"))

    builder.layoutChildren()
    debug.event(
        "import", "translated mtlx",
        material=name, nodes=len(vop_by_path),
        shader=shader.name() if shader else None,
        displacement=displacement.name() if displacement else None,
    )
    if shader is None:
        debug.note(
            "no surface shader was found in this MaterialX material, "
            "so its nodes were built but nothing is connected to the "
            "surface output.", path=mtlx_path)
    return (shader, displacement)
