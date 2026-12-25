"""Picture converters, and the file formats Convert Image offers: what a caller needs of them."""

import collections
import os

LINEAR, SRGB = "linear", "sRGB"    # OpenImageIO's names: linear Rec.709, sRGB ▸r/image-convert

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
