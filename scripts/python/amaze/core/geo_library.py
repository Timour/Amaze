"""What counts as a geometry file and how one loads; the longest matching extension is used."""

from amaze.helpers import hostos

GEO_EXTENSIONS = (
    ".bgeo.sc",
    ".bgeo.gz",
    ".bgeo",
    ".geo",
    ".obj",
    ".fbx",
    ".abc",
    ".usd",
    ".usda",
    ".usdc",
    ".usdz",
    ".gltf",
    ".glb",
    ".dxf",
    ".iges",
    ".igs",
    ".ply",
    ".stl",
    ".vdb",
    ".off",
    ".pdb",
    ".poly",
    ".bpoly",
)


CACHE_EXTENSIONS = (
    ".bgeo.sc",
    ".bgeo.gz",
    ".vdb",
)

USD_ENDINGS = (".usd", ".usda", ".usdc", ".usdz")
USD_LAYERS = {    # Import USD As -> the LOP a USD file becomes, as Houdini's Create File Node makes it
    "reference": "reference::2.0",
    "sublayer": "sublayer",
}
LAYER_PARM = "filepath1"    # where both take the file; the Reference LOP's is no file-type parameter


def matched_extension(name: str) -> str:
    """The extension entry the filename ends with, longest first, or empty."""
    return hostos.matched_extension(name, GEO_EXTENSIONS)


def is_cache(name: str) -> bool:
    """Is this a cache file, and so not something to render unasked?"""
    return bool(hostos.matched_extension(name, CACHE_EXTENSIONS))


def is_usd(path: str) -> bool:
    """A USD file, by its ending."""
    return path.lower().endswith(USD_ENDINGS)


def loader_sop_for(path: str) -> str:
    """The SOP that reads a geometry file: Alembic's, USD's, else the File SOP. ▸r/file-sop-formats"""
    if path.lower().endswith(".abc"):
        return "alembic"
    if is_usd(path):
        return "usdimport"
    return "file"
