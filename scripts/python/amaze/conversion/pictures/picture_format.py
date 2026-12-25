"""A picture written in another format by Houdini's hoiiotool; the mipmapped ones by its -otex."""

import collections
import errno
import os

from amaze import messages
from amaze.core import file_info, file_moves, houdini_tools
from amaze.helpers import hostos

LINEAR, SRGB = "linear", "sRGB"    # OpenImageIO's names: linear Rec.709, sRGB ▸r/image-convert
TIMEOUT_MS = 600000    # one picture's longest run; a 4096 px EXR took 2 to 5 s
_FLOAT_TYPES = ("half", "float", "double")    # OpenImageIO's names for its float pixel types

Format = collections.namedtuple("Format", "key label ending mipmapped space")
FORMATS = (    # the Format window's rows; space: what a picture is turned into, None keeps it
    Format("exr", "OpenEXR (.exr)", ".exr", False, None),
    Format("exr_mip", "OpenEXR mipmapped (.exr)", ".exr", True, None),
    Format("tx", "TX mipmapped (.tx)", ".tx", True, None),
    Format("tif", "TIFF (.tif)", ".tif", False, None),
    Format("png", "PNG (.png)", ".png", False, SRGB),
    Format("jpg", "JPEG (.jpg)", ".jpg", False, SRGB),
    Format("tga", "Targa (.tga)", ".tga", False, SRGB),
    Format("hdr", "Radiance HDR (.hdr)", ".hdr", False, None),
    Format("bmp", "BMP (.bmp)", ".bmp", False, SRGB),
)
CHOICES = tuple((fmt.key, fmt.label) for fmt in FORMATS)    # the Format window's (key, row text)
_BY_KEY = {fmt.key: fmt for fmt in FORMATS}


def by_key(key) -> Format | None:
    return _BY_KEY.get(key)


def destination(source: str, fmt: Format) -> str:
    """The new file beside `source`: its name with the format's ending."""
    return os.path.splitext(source)[0] + fmt.ending


def source_space(path: str) -> str:
    """The picture's own colour space, else linear for float pixels and sRGB for whole numbers."""
    header = file_info.open_header(path)    # an untagged 8 bit TGA is not linear ▸r/image-convert
    if header is None:
        return ""
    try:
        spec = header.spec()
        return (spec.get_string_attribute("oiio:ColorSpace")
                or (LINEAR if str(spec.format) in _FLOAT_TYPES else SRGB))
    finally:
        header.close()


def arguments(source: str, part: str, fmt: Format, space: str) -> list:
    """hoiiotool's arguments: `source` read as `space`, turned to the format's, written to `part`."""
    args = [source]
    if fmt.space and space and space.lower() != fmt.space.lower():
        args += ["--iscolorspace", space, "--tocolorspace", fmt.space]
    return args + ["-otex" if fmt.mipmapped else "-o", part]


def writer(fmt: Format, hfs=None):
    """`write(source, part, stopped)` for `file_moves.make`: hoiiotool writes `source` as `fmt`."""
    program = hostos.bundled_binary(os.environ.get("HFS", "") if hfs is None else hfs, "hoiiotool")

    def write(source: str, part: str, stopped) -> None:
        if program is None:
            raise OSError(errno.ENOENT, messages.CONVERT_NO_TOOL)
        space = source_space(source) if fmt.space else ""
        made, why = houdini_tools.run(program, arguments(source, part, fmt, space),
                                      TIMEOUT_MS, stopped)
        if why == houdini_tools.CANCELLED:
            raise file_moves.Stopped()
        if not made:
            raise OSError(errno.EIO, reason(why, source))
    return write


def reason(why: str, source: str) -> str:
    """hoiiotool's first error line, its prefixes cut and `source` by its name alone."""
    line = why.split("\n", 1)[0]    # `exit 1: oiiotool ERROR: read : "<path>" is not ...`
    if line.startswith("exit "):
        line = line.split(": ", 1)[-1]
    line = line.replace("oiiotool ERROR: ", "").replace(source, os.path.basename(source))
    step, _sep, rest = line.partition(" : ")    # the step that failed, as `read`
    return (rest if rest and " " not in step else line).strip() or why
