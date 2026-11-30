"""Houdini's version, read here and nowhere else in Amaze."""

import hou


def houdini_version():
    """(major, minor, build), or () if hou.applicationVersion fails."""
    try:
        return tuple(int(v) for v in hou.applicationVersion()[:3])
    except Exception:                                    # noqa: BLE001
        return ()


def houdini_version_string() -> str:
    """Houdini's version as Houdini writes it, such as 22.0.508."""
    return hou.applicationVersionString()
