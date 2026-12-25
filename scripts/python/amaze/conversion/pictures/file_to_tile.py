"""A picture file to a tile picture: OpenImageIO reads it, iconvert first only on Render Image."""

import contextlib
import os
import tempfile

from amaze.conversion import Stopped
from amaze.core import debug, houdini_tools, image_preview
from amaze.helpers import hostos

MAX_DECODED_MB = 1024    # a tile picture whose read would decode more is declined ▸o/conversion
ICONVERT_TIMEOUT_MS = 30000    # how long iconvert may run before it is killed


class NoVerdict(Exception):
    """No converter could say whether the file can be read, so it is tried again."""


def convert_one(item, stopped, _to, size: int, hfs=None, render=False):
    """The Conversion Engine's call: the picture file `item.source` as an image within `size` px."""
    image, unfinished = convert_image(item.source, size, cancelled=stopped, hfs=hfs, render=render)
    if unfinished:
        raise Stopped() if stopped() else NoVerdict("iconvert timed out or did not start")
    return image


def convert_image(path: str, size: int, cancelled=None, hfs=None, render=False) -> tuple:
    """(image or None, unfinished): `path` within `size` px; `render` lets iconvert read it."""
    cancelled = cancelled or (lambda: False)
    if image_preview.can_read(path):
        return _read(path, size, cancelled)
    if not render:    # a format OpenImageIO has no reader for: only the user's Render Image makes it
        return None, False
    with _scratch_png() as png:
        made, why = _iconvert(path, png, hfs, cancelled)
        if not made:
            if why != houdini_tools.CANCELLED:    # browsing away is not a failure and is not logged
                debug.event("convert", "iconvert made no picture", path=path, why=why)
            return None, why == houdini_tools.CANCELLED or why in houdini_tools.UNFINISHED
        return _read(png, size, cancelled)


def _read(path: str, size: int, cancelled) -> tuple:
    """OpenImageIO's picture of `path` within a `size` square; unfinished only when cancelled."""
    image = image_preview.read(path, size, cancelled, height=size, largest_mb=MAX_DECODED_MB)
    return image, image is None and cancelled()


def _iconvert(source: str, png: str, hfs, cancelled) -> tuple:
    """Houdini's own converter writes `source` as the PNG `png`: (True, "") or (False, why)."""
    iconvert = hostos.bundled_binary(os.environ.get("HFS", "") if hfs is None else hfs, "iconvert")
    if iconvert is None:
        return False, houdini_tools.FAILED_TO_START
    return houdini_tools.run(iconvert, [source, png], ICONVERT_TIMEOUT_MS, cancelled)


@contextlib.contextmanager
def _scratch_png():
    """The PNG iconvert writes, in the system's temp folder, removed whatever happens."""
    fd, path = tempfile.mkstemp(suffix=".png")
    os.close(fd)
    try:
        yield path
    finally:
        if os.path.exists(path):
            try:    # a temp file that cannot be removed never changes the result
                os.remove(path)
            except OSError:
                debug.event("convert", "temp png cleanup skipped", path=path)
