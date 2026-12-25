"""A render's EXR to the tile's PNG, through the Scene Viewer's OCIO display and view."""
import datetime
import os

import hou

from amaze.core import debug


def convert_one(item, _stopped, _to, path: str, ocio) -> str | None:
    """The Conversion Engine's call: the EXR `item.source` as a PNG at `path`, its path when written."""
    return path if exr_to_png(item.source, path, ocio, item.name) else None


def exr_to_png(exr_path: str, png_path: str, ocio, asset_id: str = "") -> bool:
    """Convert husk's ACEScg EXR to the tile's PNG, through the viewer's OCIO display and view."""
    from amaze.render import nodes    # late: `render/` imports this module
    display, view = ocio
    with hou.undos.disabler(), nodes.scratch_network("copnet") as copnet:    # off the undo stack
        cop_file = copnet.createNode("file")
        cop_file.parm("filename").set(exr_path)
        cop_file.parm("aovs").set(1)
        cop_file.parm("aov1").set("C")
        cop_out = copnet.createNode("rop_image")
        cop_out.parm("trange").set(0)
        cop_out.setInput(0, cop_file)
        cop_out.parm("colorconversion").set(1)    # Bake OpenColorIO
        cop_out.parm("ociodisplay").set(display)
        cop_out.parm("ocioview").set(view)
        cop_out.parm("copoutput").set(png_path)
        with debug.timed("batch", "exr->png conversion", asset_id=str(asset_id)):
            cop_out.parm("execute").pressButton()

    if debug.is_on():
        debug.event("thumb", "karma thumbnail written",    # a black, empty or stale PNG look alike
                    asset_id=str(asset_id), **image_stats(png_path))
    if not os.path.exists(png_path) or os.path.getsize(png_path) == 0:
        debug.event("thumb", "karma produced no PNG",    # checked, never assumed: the previous PNG is kept
                    asset_id=str(asset_id), path=png_path)
        return False
    return True


def image_stats(path: str) -> dict:
    """Measure a rendered image: is a black-looking tile all black, transparent or content."""
    info = {"path": path}
    try:
        info["exists"] = os.path.exists(path)
        if not info["exists"]:
            return info
        info["bytes"] = os.path.getsize(path)
        info["mtime_age_s"] = round(
            datetime.datetime.now().timestamp() - os.path.getmtime(path), 1
        )
        from PySide6 import QtGui

        image = QtGui.QImage(path)
        if image.isNull():
            info["unreadable"] = True
            return info
        info["size"] = "%dx%d" % (image.width(), image.height())
        info["has_alpha"] = image.hasAlphaChannel()
        step = max(1, min(image.width(), image.height()) // 32)
        total = black = transparent = 0
        lum_sum = 0.0
        lum_max = 0.0
        for y in range(0, image.height(), step):
            for x in range(0, image.width(), step):
                colour = image.pixelColor(x, y)
                lum = (
                    0.2126 * colour.redF()
                    + 0.7152 * colour.greenF()
                    + 0.0722 * colour.blueF()
                )
                lum_sum += lum
                lum_max = max(lum_max, lum)
                if lum < 0.004:
                    black += 1
                if colour.alphaF() < 0.004:
                    transparent += 1
                total += 1
        if total:
            info["mean_luminance"] = round(lum_sum / total, 4)
            info["max_luminance"] = round(lum_max, 4)
            info["percent_black"] = round(100.0 * black / total, 1)
            info["percent_transparent"] = round(100.0 * transparent / total, 1)
            info["verdict"] = (
                "fully transparent" if transparent == total
                else "all black" if black == total
                else "mostly black" if black > total * 0.95
                else "has content"
            )
    except Exception as exc:
        info["stats_failed"] = str(exc)
    return info
