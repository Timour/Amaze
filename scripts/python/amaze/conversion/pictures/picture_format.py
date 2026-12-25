"""A picture written in another format by Houdini's hoiiotool; the mipmapped ones by its -otex."""

import errno
import os

from amaze import messages
from amaze.conversion import Stopped
from amaze.conversion.pictures import LINEAR, SRGB, Format, by_key
from amaze.core import file_info, houdini_tools
from amaze.helpers import hostos

TIMEOUT_MS = 600000    # one picture's longest run; a 4096 px EXR took 2 to 5 s
_FLOAT_TYPES = ("half", "float", "double")    # OpenImageIO's names for its float pixel types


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


def convert_one(item, stopped, to: str, path: str) -> str:
    """The Conversion Engine's call: hoiiotool writes the file `item.source` at `path` as format `to`."""
    program = hostos.bundled_binary(os.environ.get("HFS", ""), "hoiiotool")
    if program is None:
        raise OSError(errno.ENOENT, messages.CONVERT_NO_TOOL)
    fmt = by_key(to)
    space = source_space(item.source) if fmt.space else ""
    made, why = houdini_tools.run(program, arguments(item.source, path, fmt, space), TIMEOUT_MS, stopped)
    if why == houdini_tools.CANCELLED:
        raise Stopped()
    if not made:
        raise OSError(errno.EIO, reason(why, item.source))
    return path


def reason(why: str, source: str) -> str:
    """hoiiotool's first error line, its prefixes cut and `source` by its name alone."""
    line = why.split("\n", 1)[0]    # `exit 1: oiiotool ERROR: read : "<path>" is not ...`
    if line.startswith("exit "):
        line = line.split(": ", 1)[-1]
    line = line.replace("oiiotool ERROR: ", "").replace(source, os.path.basename(source))
    step, _sep, rest = line.partition(" : ")    # the step that failed, as `read`
    return (rest if rest and " " not in step else line).strip() or why
