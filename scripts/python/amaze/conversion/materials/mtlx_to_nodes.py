"""A .mtlx to flat `mtlx*` VOP nodes translator, on Houdini's MaterialX Python API."""

from __future__ import annotations

import os

import hou

from amaze.conversion.materials import walker
from amaze.core import debug
from amaze.helpers import hostos


_TYPE_OVERRIDES = {  # categories whose VOP type is not mtlx<category> or its ::2.0
    "surfacematerial": None,       # the material prim - the builder node is the material, none is made
}

_BY_INPUT_TYPE = {  # (category, type of input `in`) -> VOP type: Houdini has one VOP per type here
    ("separate3", "color3"): "mtlxseparate3c", ("separate3", "vector3"): "mtlxseparate3v",
    ("separate4", "color4"): "mtlxseparate4c", ("separate4", "vector4"): "mtlxseparate4v",
}

_TYPE_TO_SIGNATURE = {  # mtlx `type` -> mtlximage `signature`; a color3 image reads sRGB, others raw
    "color3": "color3",
    "color4": "color4",
    "float": "default",
    "vector2": "vector2",
    "vector3": "vector3",
    "vector4": "vector4",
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


def _signature(mnode) -> str | None:
    """A node's VOP signature; for `convert`, its input type then its own type. ▸r/simready-graph"""
    inp = mnode.getInput("in") if mnode.getCategory() == "convert" else None
    if inp is not None:
        return inp.getType() + mnode.getType()
    return _TYPE_TO_SIGNATURE.get(mnode.getType())


def _holder(inp):
    """The input holding `inp`'s value or connection: its nodegraph's input it names, or itself."""
    return inp.getInterfaceInput() if inp.getInterfaceName() else inp


def _resolve_file(value: str, mtlx_dir: str, prefix: str) -> str:
    """A .mtlx file value as a path inside `mtlx_dir`; empty when outside it, logged, never raised."""
    if not value:
        return value
    value = value.replace("\\", "/")    # a Windows-authored `textures\map.png` must resolve on Unix
    candidates = [os.path.join(mtlx_dir, prefix, value) if prefix else None,
                  os.path.join(mtlx_dir, value)]
    contained = []
    for base in candidates:
        if not base:
            continue
        try:
            contained.append(hostos.contained_join(mtlx_dir, base))
        except hostos.PathOutsideBase:
            continue
    for base in contained:
        if os.path.exists(base):
            return os.path.normpath(base)
    if contained:
        return os.path.normpath(contained[-1])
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
        held = walker.input_parm(node, parm_name, mtlx_type, len(values))
        if held is not None:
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


def convert_one(item, _stopped, _to, builder: hou.Node):
    """The Conversion Engine's call: the .mtlx `item.source` in `builder`: (shader, displacement)."""
    built = build_material(item.source, builder, item.name)
    return built if built[0] is not None else None


def build_material(mtlx_path: str, builder: hou.Node, name: str):
    """Translate a .mtlx into VOP nodes inside `builder`; (shader, displacement), either may be None."""
    _DROPPED.clear()  # an early return below must not carry entries into the next material's report
    try:
        import MaterialX as mx
    except ImportError as exc:
        debug.note(
            "Houdini's MaterialX support could not be loaded (%s), so "
            "this material could not be built. Your scene is "
            "unchanged." % exc)
        return (None, None)

    doc = mx.createDocument()
    try:
        mx.readFromXmlFile(doc, mtlx_path)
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

        sig = _signature(mnode)
        sig_parm = vnode.parm("signature")
        if sig is not None and sig_parm is not None:
            try:
                sig_parm.set(sig)
            except hou.Error as exc:    # a type this node has no signature for
                _DROPPED.append("%s signature %s (%s)" % (vnode.name(), sig, exc))

        for inp in mnode.getInputs():
            held = _holder(inp)
            if held is None:    # an interfacename its nodegraph has no input for
                _DROPPED.append("%s.%s (%s)" % (vnode.name(), inp.getName(), inp.getInterfaceName()))
                continue
            if held.getValue() is None:
                continue            # a connection, handled in pass 2
            if inp.getType() == "filename":
                resolved = _resolve_file(
                    held.getValueString(), mtlx_dir, held.getActiveFilePrefix()
                )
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

    material = next(iter(doc.getMaterialNodes()), None)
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
