"""LOP material assignment: find, rebind and remove bindings; no Qt here."""

import hou

from amaze.core import debug
from amaze.helpers import helpers, wording


def name_new_assign(lopnet, before, assign_path) -> None:
    """Name the one assignmaterial not in `before` after the path it assigns; others are not renamed."""
    new = [
        n for n in lopnet.children()
        if n.type().name() == "assignmaterial" and n not in before
    ]
    if len(new) != 1:
        return
    parts = [p for p in str(assign_path).split("/") if p]
    if not parts:
        return
    name = "_".join(parts[-2:]) if len(parts) > 1 else parts[0]
    try:
        new[0].setName(
            wording.sanitize_usd_path(name), unique_name=True
        )
    except hou.OperationFailed:
        pass


def bound_materials_under(stage, primpath):
    """`[(material, purpose, [(pattern, entry parms)])]`: where USD binds `primpath` and below."""
    try:
        from pxr import Usd, UsdShade
    except Exception:
        return []
    root = stage.GetPrimAtPath(primpath) if stage else None
    if root is None or not root.IsValid():
        return []
    api = UsdShade.MaterialBindingAPI    # ▸r/usd-binding-resolution
    prims = list(Usd.PrimRange(root))
    found, every_purpose = {}, {}    # (material, purpose) -> places; prim -> its all-purpose binding
    for purpose in sorted(api.GetMaterialPurposes(), key=bool):    # the all-purpose one first
        for prim, rel in zip(prims, api.ComputeBoundMaterials(prims, purpose)[1]):
            path = str(prim.GetPath())
            if not purpose:
                every_purpose[path] = rel
            elif rel == every_purpose.get(path):
                continue    # the all-purpose binding, found already
            material = str(api.GetResolvedTargetPathFromBindingRel(rel)) if rel else ""
            if not material:
                continue
            if api.CollectionBinding.IsCollectionBindingRel(rel):    # the collection owns it ▸r/collection-binding
                strong = api.GetMaterialBindingStrength(rel) == UsdShade.Tokens.strongerThanDescendants
                place = (str(api.CollectionBinding(rel).GetCollectionPath()), (
                    ("bindmethod", "collection"), ("bindpath", str(rel.GetPrim().GetPath())),
                    ("bindname", rel.GetBaseName()), ("bindstrength", "strong" if strong else "fallback")))
            else:
                place = (str(rel.GetPrim().GetPath()), ())    # the prim the winning binding is authored on
            places = found.setdefault((material, purpose), [])
            if place not in places:
                places.append(place)
    return [(material, purpose, places) for (material, purpose), places in found.items()]


def _bind(stock, lopnet, anchor, pattern, matpath, parms):
    """`pattern` bound to `matpath` by Houdini's assignMat, or an entry of its own with `parms`."""
    assigns = anchor is not None and anchor.type().name() == "assignmaterial"
    if assigns and not parms:
        stock.assignMat(pattern, matpath, anchor)    # takes `pattern` out of the entries naming it
        return anchor
    if assigns:    # assignMat sets no binding parms: an entry of its own
        node, at = anchor, anchor.parm("nummaterials").eval() + 1
        node.parm("nummaterials").set(at)
        node.parm("primpattern%d" % at).set(pattern)
        node.parm("matspecpath%d" % at).set(matpath)
    else:
        before = set(lopnet.children())
        stock.assignMat(pattern, matpath, anchor)    # a new assignmaterial after `anchor`, `pattern` its entry
        made = [node for node in lopnet.children()
                if node not in before and node.type().name() == "assignmaterial"]
        if not made:
            return anchor
        node, at = made[0], 1
    for name, value in parms:
        node.parm("%s%d" % (name, at)).set(value)
    return node


def swap_assignments(stock, lopnet, liblop, anchor, targets, vop):
    """Rebind `targets` to `vop`'s material, drop unreferenced old ones; None, or a reason string."""
    try:
        matpath = str(stock.getMaterialPrimPathForNode(liblop, vop))
    except Exception as exc:
        debug.event("drag", "swap failed", error=str(exc))
        return "imported, but the swap failed: %s" % exc
    for _old, purpose, places in sorted(targets, key=lambda target: bool(target[1])):
        for pattern, parms in places:    # all-purpose first: assignMat adds to the last entry naming it
            try:
                anchor = _bind(stock, lopnet, anchor, pattern, matpath,
                               parms + ((("bindpurpose", purpose),) if purpose else ()))
            except Exception as exc:
                debug.event("drag", "swap assign failed",
                            prim=pattern, purpose=purpose, error=str(exc))
    olds = list(dict.fromkeys(old for old, _purpose, _prims in targets))
    removed = [old for old in olds if remove_unreferenced_material(lopnet, liblop, old)]
    debug.event("drag", "swap", new=matpath, old=olds, removed=removed)


def _assigns_geometry(liblop, index: int) -> bool:
    """Whether material entry `index` binds its material itself: Assign on, a geometry path set."""
    assign, geopath = liblop.parm("assign%d" % index), liblop.parm("geopath%d" % index)
    return bool(assign is not None and assign.eval()
                and geopath is not None and geopath.eval().strip())


def _bound_on_stage(node, matprimpath) -> bool:
    """Whether any prim on `node`'s cooked stage resolves to `matprimpath`; True if it cannot be read."""
    try:
        from pxr import UsdShade
        prims = list(node.stage().Traverse())
    except Exception as exc:                         # noqa: BLE001
        debug.event("lop", "stage unreadable - material kept",
                    error="%s: %s" % (type(exc).__name__, exc), material=matprimpath)
        return True
    api = UsdShade.MaterialBindingAPI
    for purpose in api.GetMaterialPurposes():
        _materials, rels = api.ComputeBoundMaterials(prims, purpose)
        if any(rel and str(api.GetResolvedTargetPathFromBindingRel(rel)) == matprimpath
               for rel in rels):
            return True
    return False


def _branch_ends(node) -> list:
    """The last node of every branch below `node`: the stages that can bind its materials."""
    ends, seen, todo = [], set(), [node]
    while todo:
        each = todo.pop()
        if each not in seen:
            seen.add(each)
            after = list(each.outputs())
            todo.extend(after)
            if not after:
                ends.append(each)
    return ends


def used_by_a_node(vop) -> bool:
    """Whether a node outside the material libraries refers to `vop`, as an object's material does."""
    return any(node != vop    # a VOP in a Material Library LOP lists itself ▸r/material-self-dependent
               and node.type().name() != "materiallibrary" and not node.path().startswith(vop.path() + "/")
               for node in vop.dependents())


def remove_unreferenced_material(lopnet, liblop,
                                  matprimpath) -> bool:
    """Delete a material's explicit entries and VOP when nothing still uses it; whether it did."""
    matsparm = liblop.parm("materials")
    if matsparm is None:
        return False
    container = liblop.parm("containerpath").eval().rstrip("/")
    name = matprimpath.rsplit("/", 1)[-1]
    vop = None
    explicit = []
    covering = []
    for i in range(1, matsparm.eval() + 1):
        mp = liblop.parm("matpath%d" % i)
        np = liblop.parm("matnode%d" % i)
        if mp is None or np is None:
            continue
        if mp.eval() == matprimpath:
            explicit.append(i)
            if vop is None and np.eval():
                vop = liblop.node(np.eval())
        elif not mp.eval() and container + "/" + name == matprimpath:
            cand = liblop.node(name)
            if cand is not None and np.eval() and \
                    helpers.node_pattern_match(
                        np.eval(), liblop.relativePathTo(cand)):
                covering.append(i)
                if vop is None:
                    vop = cand
    if not explicit and not covering:
        return False
    if any(_assigns_geometry(liblop, i) for i in explicit + covering):
        return False    # the entry's own Assign to Geometry still binds it
    for node in lopnet.children():
        if node.type().name() != "assignmaterial":
            continue
        num = node.parm("nummaterials")
        for j in range(1, (num.eval() if num else 0) + 1):
            spec = node.parm("matspecpath%d" % j)
            pat = node.parm("primpattern%d" % j)
            if spec is not None and spec.eval() == matprimpath \
                    and pat is not None and pat.eval().strip():
                return False
    if any(_bound_on_stage(node, matprimpath)    # a file a branch loads may bind it: only its stage shows it
           for node in _branch_ends(liblop) + [lopnet.displayNode()] if node is not None):
        debug.event("lop", "material kept - a stage still binds it", material=matprimpath)
        return False
    if vop is not None and not vop.path().startswith(
            liblop.path() + "/"):
        vop = None
    if vop is not None and used_by_a_node(vop):
        debug.event("lop", "material kept - a node refers to it", material=matprimpath)
        return False
    if vop is not None:
        for node in lopnet.children():
            if node.type().name() != "materiallibrary":
                continue
            num = node.parm("materials")
            for j in range(1, (num.eval() if num else 0) + 1):
                if node == liblop and j in explicit:
                    continue
                mp2 = node.parm("matpath%d" % j)
                rp = node.parm("matnode%d" % j)
                if mp2 is None or rp is None:
                    continue
                if mp2.eval() and mp2.eval() != matprimpath and \
                        rp.eval() and node.node(rp.eval()) == vop:
                    vop = None
                    break
            if vop is None:
                break
    for i in sorted(explicit, reverse=True):
        try:
            matsparm.removeMultiParmInstance(i - 1)
        except (hou.OperationFailed, TypeError) as exc:
            debug.event("lop", "could not remove a material entry",
                        error="%s: %s" % (type(exc).__name__, exc),
                        instance=i, node=matsparm.node().path(),
                        removed_so_far=sorted(explicit, reverse=True).index(i))
            return False
    if vop is not None:
        try:
            vop.destroy()
        except hou.OperationFailed as exc:
            debug.event("lop", "entries removed but the VOP survived",
                        error=str(exc), vop=vop.path())
            return False
    return True


def drop_choices(stage, primpath):
    """A prim's drop rows `("assign", label, path)`: Set as Material on it and each parent."""
    choices = []
    if not primpath or stage is None:
        return choices
    prim = stage.GetPrimAtPath(primpath)    # labels as `lop_dragdrop.dropGetChoices` words them
    first = True
    while prim is not None and prim.IsValid() \
            and prim != stage.GetPseudoRoot():
        label = "Set as Material on "
        if not first:
            label += "../"
        label += prim.GetName()
        kind = prim.GetMetadata("kind")
        if kind:
            label += " (%s)" % kind
        choices.append(("assign", label, str(prim.GetPath())))
        prim = prim.GetParent()
        first = False
    return choices
