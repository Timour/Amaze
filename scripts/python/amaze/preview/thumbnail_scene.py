"""Shared by every thumbnail path: a parm set that skips failures, and the Scene Viewer's OCIO."""

import hou
from amaze.core import debug

VIEW_TILT, VIEW_TURN, VIEW_ORDER = 20.0, 35.0, "yxz"    # a picture's 3/4 view: turned, then tilted


def view_rotation() -> hou.Matrix4:
    """The rotation that turns geometry into a picture's 3/4 view; the camera looks down -Z."""
    return hou.hmath.buildRotate(VIEW_TILT, VIEW_TURN, 0.0, VIEW_ORDER)


def framed(corners, slope: float) -> tuple:
    """Camera x, y, z looking down -Z that shows `corners` centred with a 10% margin."""
    reach = slope / 1.1
    fits = [(max(c[axis] + reach * c[2] for c in corners)
             - min(c[axis] - reach * c[2] for c in corners)) / (2.0 * reach) for axis in (0, 1)]
    z = max(fits + [max(c[2] for c in corners) + 0.0005])

    def middle(axis):
        """The camera's place along `axis` that centres the corners' picture, found by halving."""
        low, high = min(c[axis] for c in corners), max(c[axis] for c in corners)
        for _ in range(40):
            mid = (low + high) * 0.5
            shown = [(c[axis] - mid) / (z - c[2]) for c in corners]
            low, high = (mid, high) if max(shown) + min(shown) > 0 else (low, mid)
        return (low + high) * 0.5
    return middle(0), middle(1), z


def safe_set(node: hou.Node, parm_name: str, value, **kwargs) -> None:
    """Set a parm, skipping one this renderer build does not expose. ▸r/hou-errors"""
    parm = node.parm(parm_name)
    if parm is None:
        debug.event(
            "thumb", "parm skipped", parm=parm_name, node=node.path()
        )
        return
    try:
        parm.set(value, **kwargs)
    except (hou.Error, TypeError) as e:
        debug.event(
            "thumb", "parm skipped", parm=parm_name, node=node.path(),
            error=str(e)
        )


def ocio_from_viewer():
    """The Scene Viewer's OCIO display and view; None with no GUI or viewer."""
    ui = getattr(hou, "ui", None)
    if ui is None:
        return None
    viewer = ui.curDesktop().paneTabOfType(hou.paneTabType.SceneViewer)
    if not viewer:
        return None
    return {
        "display": viewer.getOCIODisplay(),
        "view": viewer.getOCIOView(),
    }
