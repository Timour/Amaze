"""A picture file read by OpenImageIO into an image no larger than asked; Qt only draws it."""

from __future__ import annotations

import functools
import json
import os

from PySide6 import QtGui

from amaze.core import debug, file_info
from amaze.helpers import hostos

HOUDINI_PIC = ".pic"    # Houdini's own format: the .pic OpenImageIO reads is Softimage's ▸r/image-preview
SCALE_FILTER = "box"    # ten times faster than the default filter on an 8192 px EXR ▸r/image-preview
TURNED = (5, 6, 7, 8)    # the rotation flags that turn a photo a quarter ▸r/image-view-reads
FLAG = "Orientation"    # the text key of a picture read as stored: its file's rotation flag, 1 to 8
HISTOGRAM = "Histogram"    # the text key of a picture read counted: its counts, as JSON
STEPS = 256    # a histogram's steps from its lowest value to its highest
COLOURS = ("red", "green", "blue")    # a histogram's colour rows, by the picture's first three channels
BRIGHTNESS = (0.2126, 0.7152, 0.0722)    # Houdini's HDTV luminance, BT 709's weights ▸r/image-histogram
FORMS = {1: QtGui.QImage.Format.Format_Grayscale8, 3: QtGui.QImage.Format.Format_RGB888,
         4: QtGui.QImage.Format.Format_RGBA8888_Premultiplied}    # by channels ▸r/image-preview


@functools.cache
def endings() -> tuple:
    """Every ending OpenImageIO has a reader for, by its own lists, but Houdini's `.pic`."""
    import OpenImageIO as oiio

    readers = set(oiio.get_string_attribute("input_format_list").split(","))
    found = set()
    for entry in oiio.get_string_attribute("extension_list").split(";"):
        name, _, listed = entry.partition(":")
        if name in readers:
            found.update("." + ending for ending in listed.split(",") if ending)
    found.discard(HOUDINI_PIC)
    return tuple(sorted(found))


def can_read(path: str) -> bool:
    """Whether OpenImageIO reads `path`, by its ending."""
    return hostos.has_extension(os.path.basename(path), endings())


def _fitted(width: int, height: int, wide: int, high: int) -> tuple:
    """A `width` by `height` picture made to fit `wide` by `high` (any height when 0), never larger."""
    scale = min(1.0, wide / width, high / height if high else 1.0)
    return max(1, round(width * scale)), max(1, round(height * scale))


def _failed(path: str, why: str):
    debug.event("picture", "OpenImageIO could not read a picture", path=path, error=why)


def _counted(picture) -> dict:
    """The picture's values in `STEPS` steps from `low` to `high`: red, green, blue and brightness."""
    import OpenImageIO as oiio

    spec = picture.spec()
    colours = COLOURS if spec.nchannels >= 3 else ()    # one channel: its grey, as the brightness
    low, high = 0.0, 1.0
    if spec.format.basetype in (oiio.HALF, oiio.FLOAT, oiio.DOUBLE):    # scene values reach past 0 and 1
        stats = oiio.ImageBufAlgo.computePixelStats(picture)    # inf and NaN left out ▸r/image-histogram
        low = min([low] + list(stats.min[:len(colours) or 1]))
        high = max([high] + list(stats.max[:len(colours) or 1]))
    grey = picture
    if colours:
        shape = oiio.ImageSpec(spec.width, spec.height, 1, spec.format)
        shape.x, shape.y = spec.x, spec.y    # an EXR's pixels can start away from 0, 0
        grey = oiio.ImageBuf(shape)
        oiio.ImageBufAlgo.channel_sum(grey, picture, BRIGHTNESS + (0.0,) * (spec.nchannels - len(colours)))
    count = functools.partial(oiio.ImageBufAlgo.histogram, bins=STEPS, min=low, max=high)
    counts = {"low": low, "high": high, "brightness": list(count(grey, 0))}
    counts.update((name, list(count(picture, channel))) for channel, name in enumerate(colours))
    return counts


def _read(path: str, wide: int, high: int, cancelled, largest_mb: float, upright: bool, counted: bool):
    """The colour and alpha of the smallest MIP level big enough, made small, upright if asked, shown."""
    import OpenImageIO as oiio

    source = oiio.ImageInput.open(path)
    if source is None:
        return _failed(path, oiio.geterror())
    try:
        spec = source.spec()
        orientation = spec.get_int_attribute("Orientation", 1)
        turned = orientation in TURNED    # stored lying down: its width is shown as its height
        stored = (spec.width, spec.height)
        width, height = _fitted(*(stored[::-1] if turned else stored), wide, high)
        if turned:
            width, height = height, width
        level = 0
        while source.seek_subimage(0, level + 1) and source.spec().width >= width:
            level, spec = level + 1, source.spec()
    finally:
        source.close()
    if spec.deep or spec.width < 1 or spec.height < 1 or cancelled():
        return None
    colours = 1 if spec.nchannels < 3 else 3
    channels = colours + (spec.alpha_channel == colours)    # the alpha right after the colour is read too
    decoded_mb = spec.width * spec.height * channels * spec.format.size() / 1e6
    if largest_mb and decoded_mb > largest_mb:
        debug.event("picture", "a picture too large to read - declined", path=path,
                    decoded_mb=round(decoded_mb), ceiling_mb=largest_mb)
        return None
    picture = oiio.ImageBuf()
    picture.init_spec(path, 0, level)    # the header: the read below lets other threads run ▸r/image-view-reads
    if not picture.read(0, level, 0, channels, True, oiio.TypeDesc(oiio.UNKNOWN)):
        return _failed(path, picture.geterror())
    if cancelled():
        return None
    picture.roi_full = picture.roi    # the picture is the pixels the file holds: a resize maps this window
    counts = _counted(picture) if counted else None   # the file's own values, before anything changes them
    linear = spec.format.basetype in (oiio.HALF, oiio.FLOAT, oiio.DOUBLE)    # scene values
    if picture.nchannels == 2:    # grey with alpha: its grey as red, green and blue, drawn as RGBA
        picture = oiio.ImageBufAlgo.channels(picture, (0, 0, 0, 1), ("R", "G", "B", "A"))
    if (width, height) != (spec.width, spec.height):
        small = oiio.ImageBuf(oiio.ImageSpec(width, height, picture.nchannels,
                                             oiio.FLOAT if linear else oiio.UINT8))
        if not oiio.ImageBufAlgo.resize(small, picture, filtername=SCALE_FILTER) or cancelled():
            return None
        picture = small
    if orientation != 1 and upright:    # the made-small picture lost the flag ▸r/image-view-reads
        picture.specmod().attribute("Orientation", orientation)
        picture = oiio.ImageBufAlgo.reorient(picture)
    if linear:
        shown = oiio.ImageBuf()    # the default display and view of the OCIO setup Houdini runs with
        if oiio.ImageBufAlgo.ociodisplay(shown, picture, "", "", ""):
            picture = shown
    pixels = picture.get_pixels(oiio.UINT8)
    if pixels is None or cancelled():
        return None
    high, wide, kept = pixels.shape[0], pixels.shape[1], picture.nchannels
    image = QtGui.QImage(pixels.tobytes(), wide, high, wide * kept, FORMS[kept]).copy()    # its own memory
    if not upright:
        image.setText(FLAG, str(orientation))
    if counts is not None:
        image.setText(HISTOGRAM, json.dumps(counts))
    return image


def read(path: str, width: int, cancelled=None, height: int = 0, largest_mb: float = 0,
         upright: bool = True, counted: bool = False):    # counted: `counts_of` gives its histogram
    """`path` at most `width` by `height` px (any height when 0), or None; declines past `largest_mb`."""
    cancelled = cancelled or (lambda: False)
    try:
        image = _read(path, max(1, int(width)), max(0, int(height)), cancelled, largest_mb, upright, counted)
    except Exception as exc:                                  # noqa: BLE001 - the picture is left out
        _failed(path, str(exc))
        return None
    return None if cancelled() else image


def turn_of(image) -> int:
    """The rotation flag, 1 to 8, of a picture read as stored; 1 for an upright one or none."""
    return int(image.text(FLAG) or 1) if image is not None else 1


def counts_of(image):
    """A picture read counted: its `low`, `high`, `COLOURS` and `brightness` rows; else None."""
    text = image.text(HISTOGRAM) if image is not None else ""
    return json.loads(text) if text else None


class Reader(file_info.Reader):
    """Reads one picture at a time off the UI thread, as stored; `ready` is (path, image or None)."""

    def ask(self, path: str, width: int, counted: bool = False) -> None:
        """Start reading `path` at `width`; a read still on its way for an earlier ask is dropped."""
        self.start(path, functools.partial(read, path, width, upright=False, counted=counted))
