"""Node paths written in parameters: found, and set to where their nodes are now. ▸r/node-links"""

import posixpath
import re

import hou

from amaze.core import debug

OP = "op:"    # what a file parameter starts with when it reads a node instead of a file
_OP_PATH = re.compile(r"op:(/[\w/.\-]+)")    # absolute, as Houdini asks of a COP path
_NODE_PATHS = (hou.stringParmType.NodeReference, hou.stringParmType.NodeReferenceList)
_PATTERN = re.compile(r"[*?\[\]^@`$]")    # a token that is a pattern or an expression, not one path


def _texts(nodes):
    """(parm, unexpanded text) for each string parm with text on `nodes` and all under them."""
    for node in nodes:
        for owner in (node,) + tuple(node.allSubChildren()):
            for parm in owner.parms():
                if parm.parmTemplate().type() != hou.parmTemplateType.String:
                    continue    # asked first: a number's refusal costs far more ▸r/node-links
                try:
                    raw = parm.unexpandedString()    # read, never evaluated ▸r/node-links
                except hou.OperationFailed:    # a string with keyframes
                    continue
                if raw:
                    yield parm, raw


def op_path_parms(nodes):
    """(parm, unexpanded text) for each parm on `nodes` and everything under them holding `op:`."""
    return ((parm, raw) for parm, raw in _texts(nodes) if OP in raw)


def op_paths(text: str) -> list:
    """Each node path `text` names after `op:`."""
    return _OP_PATH.findall(text)


def _moved(path: str, table: dict, alone=()) -> str:
    """`path` with the longest key of `table` that is it, or above it unless in `alone`, replaced."""
    for key in sorted(table, key=len, reverse=True):
        if path == key or (key not in alone and path.startswith(key + "/")):
            return table[key] + path[len(key):]
    return path


def _named_now(token: str, here: str, moved: dict, back: dict, alone) -> str:
    """The spelling of node path `token`, written on the node at `here`, once `moved` is applied."""
    if _PATTERN.search(token):
        return token
    if token.startswith("/"):    # a full path names one node, wherever the network it is in went
        named = posixpath.normpath(token)
        now = _moved(named, moved, alone)
        return now if now != named else token
    now = _moved(posixpath.normpath(posixpath.join(_moved(here, back), token)), moved)
    return token if posixpath.normpath(posixpath.join(here, token)) == now else posixpath.relpath(now, here)


def repoint(nodes, moved: dict, alone=()) -> int:
    """Set the paths on `nodes` by `moved`, {saved: now}; a full path under an `alone` key stays."""
    if all(was == now for was, now in moved.items()):    # `moved` holds the unmoved too ▸r/node-links
        return 0    # every node is where it was saved: no path can need another spelling
    back, count = {now: was for was, now in moved.items()}, 0
    for parm, raw in list(_texts(nodes)):
        here = parm.node().path()
        if OP in raw:
            new = _OP_PATH.sub(lambda found: OP + _moved(found.group(1), moved, alone), raw)
        elif parm.parmTemplate().stringType() in _NODE_PATHS:
            new = " ".join(_named_now(token, here, moved, back, alone) for token in raw.split())
            new = new if new != " ".join(raw.split()) else raw
        else:
            continue
        if new == raw:
            continue
        try:
            parm.set(new)
            count += 1
        except (hou.OperationFailed, hou.PermissionError) as exc:    # locked ▸r/hou-errors
            debug.event("links", "path not set", parm=parm.path(), error=str(exc))
    return count
