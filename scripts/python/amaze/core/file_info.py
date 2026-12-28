"""What the info pane shows: a selection's rows, and a file's facts from its header or a tool."""

from __future__ import annotations

import dataclasses
import functools
import itertools
import os
import re
import tempfile
import time

from PySide6 import QtCore

from amaze.core import debug, geo_library, houdini_tools, workers
from amaze.helpers import hostos, wording

KIND_IMAGE = "image"
KIND_GEOMETRY = "geometry"
KIND_USD = "usd"
KIND_TEXTURES = "textures"
KIND_SIZES = "sizes"

IMAGE_ENDINGS = (".exr", ".hdr", ".jpg", ".jpeg", ".png", ".pic", ".rat",    # each read measured;
                 ".tif", ".tiff", ".tga", ".bmp", ".gif", ".tx")    # another ending: file rows only
GEOMETRY_ENDINGS = (".bgeo.sc", ".bgeo.gz", ".bgeo", ".geo", ".obj")


@dataclasses.dataclass(frozen=True)
class Request:
    """One background read. `kind`: "image", "geometry", "usd", "textures" or "sizes"."""

    kind: str
    paths: tuple
    folders: tuple = ()    # each read whole by the worker: the size of every file in them is added up


@dataclasses.dataclass(frozen=True)
class Subject:
    """What the pane shows for a selection: the header, the rows known at once, one optional read."""

    key: str    # identifies the selection; an answer that arrives for another key is dropped
    name: str
    type: str
    before: tuple = ()    # (label, value) rows above the read's; a value None is the read's to give
    after: tuple = ()    # rows shown at once, below them
    request: Request | None = None

    def rows(self, read=()) -> tuple:
        """The rows shown with the `read` rows known so far; a row without a value is left out."""
        waiting = {label for label, value in self.before if value is None}
        given = {label: value for label, value in read if label in waiting}
        above = ((label, given.get(label) if value is None else value) for label, value in self.before)
        return (tuple(row for row in above if row[1] is not None)
                + tuple(row for row in read if row[0] not in waiting) + tuple(self.after))


def date_text(timestamp: float) -> str:
    """A time as the pane writes it, local time: "2021-08-10"."""
    return time.strftime("%Y-%m-%d", time.localtime(timestamp))


def _stat_rows(path: str, size: bool) -> list:
    """Created, Modified, and Size if asked, from one `os.stat`; none for a path it cannot read."""
    try:
        info = os.stat(path)
    except OSError:
        return []
    rows = []
    created = getattr(info, "st_birthtime", None)    # macOS and Windows keep one; Linux does not
    if created:
        rows.append(("Created", date_text(created)))
    rows.append(("Modified", date_text(info.st_mtime)))
    if size:
        rows.append(("Size", wording.byte_size(info.st_size)))
    return rows


def file_rows(path: str, name: str, form: str) -> tuple:
    """(before, after) for a file named and formatted by the caller: Name, dates, Size, Format; Folder."""
    before = [("Name", name)] + _stat_rows(path, size=True)    # one `os.stat`
    if form:
        before.append(("Format", form))
    return tuple(before), (("Folder", os.path.dirname(path)),)


def folder_rows(path: str) -> tuple:
    """(before, after) for a folder: Name, Created, Modified; Folder. No Size: that is all it holds."""
    before = [("Name", os.path.basename(path))] + _stat_rows(path, size=False)
    return tuple(before), (("Folder", os.path.dirname(path)),)


def request_for_file(path: str) -> Request | None:
    """The read that adds a file's own rows, or None for a format that has none."""
    name = os.path.basename(path)
    for kind, endings in ((KIND_IMAGE, IMAGE_ENDINGS), (KIND_GEOMETRY, GEOMETRY_ENDINGS),
                          (KIND_USD, geo_library.USD_ENDINGS)):
        if hostos.has_extension(name, endings):
            return Request(kind, (path,))
    return None


def request_for_textures(paths, folders=()) -> Request | None:
    """The read of a material's texture files and of its folder's size, or None for no texture."""
    found = tuple(path for path in paths if path)
    return Request(KIND_TEXTURES, found, tuple(folders)) if found else None


def request_for_sizes(paths, folders=()) -> Request | None:
    """The read that adds up the sizes of files and of whole folders, or None for neither."""
    found, whole = tuple(path for path in paths if path), tuple(folders)
    return Request(KIND_SIZES, found, whole) if found or whole else None


TOOL_TIMEOUT_MS = 10000    # how long one call of a Houdini tool may run before it is killed
PATHS_PER_CALL = 100    # the most files one `iinfo` call is given
SIZE_CHECK_EVERY = 100    # files added up between two reads of the cancel callback
PRIM_CHECK_EVERY = 1000    # prims counted between two reads of the cancel callback


def run_tool(program: str, args: list, cancelled) -> str | None:
    """The tool's stdout at any exit code; None if it did not start, timed out or was cancelled."""
    with tempfile.TemporaryFile() as output:    # a file, so a tool that writes much never blocks
        _ok, why = houdini_tools.run(program, args, TOOL_TIMEOUT_MS, cancelled, output)
        if why == houdini_tools.CANCELLED or why in houdini_tools.UNFINISHED:
            return None
        output.seek(0)
        return houdini_tools.text_of(output.read())


def _lines(text: str):
    """(key, value) for every `key: value` line, stripped, in order."""
    for line in text.splitlines():
        key, colon, value = line.strip().partition(":")
        if colon:
            yield key.strip(), value.strip()


def _resolution(value: str):
    """(width, height) from "2048 x 2048", or None."""
    match = re.match(r"(\d+)\s*x\s*(\d+)", value)
    return (int(match.group(1)), int(match.group(2))) if match else None


_COLOR_SPACES = {"linear": "Linear", "srgb": "sRGB"}


def parse_image(text: str) -> list:
    """The rows of one file's plain `iinfo` output; the first plane's values when it has several."""
    found = {}
    for key, value in _lines(text):
        if key not in found:    # the first plane comes first
            found[key] = value
    rows = []
    size = _resolution(found.get("Resolution", ""))
    if size:
        rows.append(("Dimensions", "%d x %d" % size))
    if found.get("Color Space"):
        rows.append(("Color Space", _COLOR_SPACES.get(found["Color Space"], found["Color Space"])))
    if found.get("Data"):
        rows.append(("Bit Depth", found["Data"]))
    if found.get("Color Model"):
        rows.append(("Channels", found["Color Model"]))
    if found.get("Compression"):
        rows.append(("Compression", found["Compression"].split()[0].rstrip(",")))
    if found.get("MipMaps") in ("true", "false"):
        rows.append(("MIP Maps", "Yes" if found["MipMaps"] == "true" else "No"))
    elif "MIP Resolutions" in found:
        rows.append(("MIP Maps", "Yes"))
    return rows


def parse_sizes(text: str) -> list:
    """(width, height) of every file in several files' `iinfo` output."""
    sizes = [_resolution(value) for key, value in _lines(text) if key == "Resolution"]
    return [size for size in sizes if size]


def largest_row(sizes) -> list:
    """The `Largest Texture` row for (width, height) pairs, by pixel count; [] for none."""
    if not sizes:
        return []
    return [("Largest Texture", "%d x %d" % max(sizes, key=lambda size: size[0] * size[1]))]


MIP_LEVEL_LIMIT = 64    # the most MIP levels counted in one picture
_FLOAT_FORMATS = ("half", "float", "double")    # OpenImageIO's names for its float pixel types


def open_header(path: str):
    """The picture opened by OpenImageIO, which reads its header only; None when it has no reader."""
    import OpenImageIO

    source = OpenImageIO.ImageInput.open(path)
    if source is None:
        OpenImageIO.geterror()    # the reason is kept until it is read
    return source


def header_rows(source) -> list:
    """The rows of a picture `open_header` returned, its first part's values; does not close it."""
    spec = source.spec()
    rows = [("Dimensions", "%d x %d" % (spec.width, spec.height))]
    space = spec.get_string_attribute("oiio:ColorSpace")
    if space:
        rows.append(("Color Space", _COLOR_SPACES.get(space, space)))
    bits = spec.get_int_attribute("oiio:BitsPerSample") or spec.format.size() * 8
    kind = "float" if str(spec.format) in _FLOAT_FORMATS else "integer"
    rows.append(("Bit Depth", "%d bit %s" % (bits, kind)))
    names = list(spec.channelnames)
    if names:    # "RGBA" for one-letter names, "R, G, B, depth.Z" otherwise
        rows.append(("Channels", ("" if all(len(name) == 1 for name in names) else ", ").join(names)))
    compression = spec.get_string_attribute("compression")
    if compression:
        rows.append(("Compression", "None" if compression == "none" else compression.upper()))
    levels = 0
    while levels < MIP_LEVEL_LIMIT and source.seek_subimage(0, levels):
        levels += 1
    if levels > 1 or source.format_name() == "openexr":    # an EXR says No; other formats say nothing
        rows.append(("MIP Maps", "Yes" if levels > 1 else "No"))
    return rows


def header_size(path: str):
    """(width, height) from the picture's header; None when OpenImageIO has no reader for it."""
    source = open_header(path)
    if source is None:
        return None
    try:
        spec = source.spec()
        return spec.width, spec.height
    finally:
        source.close()


_COUNT = re.compile(r"^([\d,]+) (Points|Vertices|Primitives)$")
_TYPE = re.compile(r"^([\d,]+) (\S.*)$")
_ATTRIBUTES = re.compile(r"^\d+ (point|vertex|primitive|global) attributes:\s*(.*)$")
_ATTRIBUTE_ORDER = ("point", "vertex", "primitive", "global")


def parse_geometry(text: str) -> list:
    """The rows of `ginfo -S` output."""
    counts, types, attributes = {}, [], {}
    size = software = None
    in_types = False
    for raw in text.splitlines():
        line = raw.strip()
        if line.startswith("_"):    # the separator line ends the primitive types
            in_types = False
            continue
        count = _COUNT.match(line)
        if count:
            counts[count.group(2)] = count.group(1)
            in_types = count.group(2) == "Primitives"
            continue
        if in_types and _TYPE.match(line):
            types.append(line)
            continue
        attribute = _ATTRIBUTES.match(line)
        if attribute:
            names = [name.strip() for name in attribute.group(2).split(",") if name.strip()]
            attributes.setdefault(attribute.group(1), []).extend(names)
        elif line.startswith("Size:"):
            size = line[len("Size:"):]
        elif line.startswith("software -"):
            software = line[len("software -"):].strip()
    rows = [(label, counts[label]) for label in ("Points", "Vertices") if label in counts]
    if "Primitives" in counts:
        if len(types) == 1:
            rows.append(("Primitives", types[0]))
        elif types:
            rows.append(("Primitives", "%s (%s)" % (counts["Primitives"], ", ".join(types))))
        else:
            rows.append(("Primitives", counts["Primitives"]))
    names = [name for kind in _ATTRIBUTE_ORDER for name in attributes.get(kind, ())]
    if names:
        rows.append(("Attributes", ", ".join(names)))
    if size:
        try:
            sides = [float(side) for side in size.split(",")]
        except ValueError:
            sides = []
        if len(sides) == 3:
            rows.append(("Dimensions", " x ".join("%g" % round(side, 2) for side in sides)))
    if software:
        rows.append(("Saved With", software))
    return rows


def _missing_layers(stage) -> list:
    """The paths of the sublayers, references and payloads the stage's layers name that are not there."""
    from pxr import Ar

    resolver = Ar.GetResolver()
    paths = (layer.ComputeAbsolutePath(named) for layer in stage.GetUsedLayers()
             for named in layer.GetCompositionAssetDependencies())    # a payload not loaded is listed too
    return [path for path in paths if not resolver.Resolve(path)]


def _missing_textures(shader) -> list:
    """The paths a Shader prim's inputs name that are not there; a UDIM path needs one tile."""
    from pxr import Sdf, Usd, UsdShade

    missing = []
    for attribute in shader.GetAuthoredAttributes():
        if attribute.GetTypeName() != Sdf.ValueTypeNames.Asset:
            continue
        value = attribute.Get()
        if value is None or not value.path or value.resolvedPath:
            continue
        stack = attribute.GetPropertyStack(Usd.TimeCode.Default())
        if not stack:
            missing.append(value.path)
        elif not (UsdShade.UdimUtils.IsUdimIdentifier(value.path)    # ▸r/usd-file-facts
                  and UsdShade.UdimUtils.ResolveUdimPath(value.path, stack[0].layer)):
            missing.append(stack[0].layer.ComputeAbsolutePath(value.path))    # beside the layer naming it
    return missing


def _read_usd(path: str, cancelled) -> list:
    """The rows of a USD stage opened without its payloads; [] on any error or a cancel."""
    try:
        from pxr import Usd, UsdGeom

        stage = Usd.Stage.Open(path, Usd.Stage.LoadNone)
        if stage is None or cancelled():
            return []
        count, materials, sets, missing = 0, 0, {}, []
        walked = Usd.PrimIsActive & Usd.PrimIsDefined & ~Usd.PrimIsAbstract    # a closed payload's prim too
        for prim in Usd.PrimRange.Stage(stage, walked):
            count += 1
            if count % PRIM_CHECK_EVERY == 0 and cancelled():
                return []
            kind = prim.GetTypeName()
            materials += kind == "Material"
            if kind == "Shader":
                missing += _missing_textures(prim)
            if prim.HasVariantSets():
                for name in prim.GetVariantSets().GetNames():    # a name met again keeps its first count
                    sets.setdefault(name, len(prim.GetVariantSet(name).GetVariantNames()))
        rows = [("Prims", "{:,}".format(count)), ("Layers", str(len(stage.GetUsedLayers())))]
        default = stage.GetDefaultPrim()
        if default:
            rows.append(("Default Prim", str(default.GetPath())))
        rows.append(("Up Axis", str(UsdGeom.GetStageUpAxis(stage))))
        rows.append(("Meters Per Unit", "%g" % UsdGeom.GetStageMetersPerUnit(stage)))
        if stage.HasAuthoredTimeCodeRange():
            rows.append(("Frames", "%g - %g, %g fps" % (
                stage.GetStartTimeCode(), stage.GetEndTimeCode(), stage.GetTimeCodesPerSecond())))
        kind = str(Usd.ModelAPI(default).GetKind()) if default else ""
        missing = [os.path.basename(each)    # each file once, by its path; shown by its name
                   for each in dict.fromkeys(_missing_layers(stage) + missing)]
        return rows + [row for row in (
            ("Kind", kind),
            ("Variant Sets", ", ".join("%s (%d)" % each for each in sets.items())),
            ("Materials", "{:,}".format(materials) if materials else ""),
            ("Missing Files", "%d: %s" % (len(missing), ", ".join(missing)) if missing else ""),
        ) if row[1]]
    except Exception as exc:                                  # noqa: BLE001 - a stage USD cannot open
        debug.event("info", "a USD stage could not be read", path=path, error=str(exc))
        return []


def _read_image(path: str, hfs: str, cancelled) -> list:
    """A picture's rows from its header; from `iinfo` when OpenImageIO has no reader for it."""
    source = open_header(path)
    if source is None:
        return _read_one("iinfo", [path], parse_image, hfs, cancelled)
    try:
        return header_rows(source)
    finally:
        source.close()


def _read_textures(paths, hfs: str, cancelled) -> list:
    """`Textures`, how many files exist, and `Largest Texture`: headers first, the rest by `iinfo`."""
    sizes, rest, there = [], [], 0
    for path in paths:
        if cancelled():
            return []
        if os.path.isfile(path):
            there += 1
            size = header_size(path)
            if size:
                sizes.append(size)
            else:
                rest.append(path)
    iinfo = hostos.bundled_binary(hfs, "iinfo") if rest else None
    if iinfo is not None:
        for start in range(0, len(rest), PATHS_PER_CALL):
            text = run_tool(iinfo, rest[start:start + PATHS_PER_CALL], cancelled)
            if cancelled():
                return []
            sizes.extend(parse_sizes(text or ""))
    return ([("Textures", wording.count(there, "file"))] if there else []) + largest_row(sizes)


def _files_in(folders, cancelled):
    """Every file in each folder and its subfolders; a cancel ends it before the next folder."""
    for folder in folders:
        for here, _folders, names in os.walk(folder):
            if cancelled():
                return
            for name in names:
                yield os.path.join(here, name)


def size_rows(paths, folders, cancelled) -> list:
    """The `Size` row: every existing file in `paths` and in `folders` added up; [] for none."""
    total, seen = 0, False
    for number, path in enumerate(itertools.chain(paths, _files_in(folders, cancelled))):
        if number % SIZE_CHECK_EVERY == 0 and cancelled():
            return []
        try:
            total += os.path.getsize(path)
            seen = True
        except (OSError, ValueError):    # a missing file adds nothing; ValueError: a NUL in the path
            pass
    return [("Size", wording.byte_size(total))] if seen else []


def _read_one(program: str, args: list, parse, hfs: str, cancelled) -> list:
    """`parse` of one Houdini tool's output; [] when the tool is missing or gave no output."""
    tool = hostos.bundled_binary(hfs, program)
    if tool is None:
        return []
    text = run_tool(tool, args, cancelled)
    return parse(text) if text else []


def read(request: Request, hfs: str = "", cancelled=None) -> list:
    """The rows `request` adds; blocks, so it runs off the UI thread; [] when nothing could be read."""
    hfs = hfs or os.environ.get("HFS", "")
    cancelled = cancelled or (lambda: False)
    paths = list(request.paths)
    try:
        if request.kind == KIND_IMAGE and paths:
            rows = _read_image(paths[0], hfs, cancelled)
        elif request.kind == KIND_GEOMETRY and paths:
            rows = _read_one("ginfo", ["-S", paths[0]], parse_geometry, hfs, cancelled)
        elif request.kind == KIND_USD and paths:
            rows = _read_usd(paths[0], cancelled)
        elif request.kind == KIND_TEXTURES:
            rows = size_rows((), request.folders, cancelled) + _read_textures(paths, hfs, cancelled)
        elif request.kind == KIND_SIZES:
            rows = size_rows(paths, request.folders, cancelled)
        else:
            rows = []
    except Exception as exc:                                  # noqa: BLE001 - the pane shows no rows
        debug.event("info", "a file read failed", kind=request.kind, error=str(exc))
        return []
    return [] if cancelled() else rows


def _rows(request: Request, cancelled) -> list:
    """`read` as a Reader's job: `read` is looked up when the job runs."""
    return read(request, cancelled=cancelled)


class _ReadWorker(QtCore.QThread):
    """Runs one read off the UI thread and emits its answer unless it was cancelled."""

    answered = QtCore.Signal(int, str, object)    # (token, key, answer)

    def __init__(self, token: int, key: str, job) -> None:
        super().__init__()
        self.token, self.key, self.job = token, key, job
        self._canceled = False    # the stop flag workers.stop() sets, the name every worker uses

    def cancel(self) -> None:
        self._canceled = True

    def _stopped(self) -> bool:
        return self._canceled or self.isInterruptionRequested()

    def run(self) -> None:
        answer = self.job(self._stopped)
        if not self._stopped():
            self.answered.emit(self.token, self.key, answer)


class ReadEngine(QtCore.QObject):
    """Keeps every running read's thread until it ends; stops them on quit. ▸r/model-contracts"""

    def __init__(self, label: str) -> None:
        super().__init__()
        self.label = label    # what the log calls its threads
        self._threads = []    # a running QThread must keep a reference until it ends ▸r/model-contracts
        self.stops = 0    # how often shutdown stopped every read: a Reader starts no ask kept before it

    def start(self, worker: QtCore.QThread) -> None:
        """Start `worker` and keep it until its `finished` arrives on this thread."""
        worker.finished.connect(    # bound here, never sender(): ordering is per sender ▸r/model-contracts
            functools.partial(self._finished, worker))
        self._threads.append(worker)
        workers.start(worker)

    def _finished(self, worker) -> None:
        self._threads = [t for t in self._threads if t is not worker and not workers.gone(t)]

    def shutdown(self) -> None:
        """Stop every read, THEN wait for each; safe twice and with nothing running."""
        workers.stop(self._threads, self.label)
        self._threads = []
        self.stops += 1


engine = workers.install(__name__, functools.partial(ReadEngine, "info"), QtCore.QCoreApplication.instance())


class Reader(QtCore.QObject):
    """Runs one read at a time off the UI thread and emits its answer with the key it is for."""

    ready = QtCore.Signal(str, object)    # (key, answer), on the UI thread

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self._token = 0    # the newest ask's number; an answer with another number is dropped
        self._worker = None    # the one running read, kept until its thread ends
        self._pending = None    # (key, job) of the newest ask, started once the running read ends
        self._stops = 0    # engine.stops when the running read started

    def ask(self, key: str, request: Request) -> None:
        """Read `request` for `key`; an answer on its way for an earlier key is dropped."""
        self.start(key, functools.partial(_rows, request))

    def start(self, key: str, job) -> None:
        """Run `job(cancelled)` off the UI thread for `key`, after the running read ends."""
        self.stop()
        self._pending = (key, job)    # replaces an older ask that has not started
        self._next()

    def _next(self) -> None:
        """Start the pending ask when no read runs: a read no cancel reaches never runs beside another."""
        if self._worker is not None or self._pending is None:
            return
        (key, job), self._pending = self._pending, None
        worker = _ReadWorker(self._token, key, job)
        worker.answered.connect(self._answered)    # queued: the worker emits on its own thread
        worker.finished.connect(self._ended)    # one read at a time, so it is this worker's
        self.destroyed.connect(worker.cancel)    # a deleted Reader stops its read
        self._worker, self._stops = worker, engine.stops
        engine.start(worker)

    def _ended(self) -> None:
        """The running read ended: the pending ask starts, unless a quit stopped every read."""
        worker, self._worker = self._worker, None
        try:
            self.destroyed.disconnect(worker.cancel)
        except (AttributeError, RuntimeError, TypeError):
            pass    # no worker, its C++ side is gone, or it was never connected
        if self._stops != engine.stops:
            self._pending = None    # engine.shutdown ran: no thread starts after it
        self._next()

    def stop(self) -> None:
        """Drop every read on its way; nothing is emitted afterwards."""
        self._token += 1
        self._pending = None
        if self._worker is not None:
            try:
                self._worker.cancel()    # it stays the running read until its thread ends
            except RuntimeError:
                pass    # its C++ side is gone

    def _answered(self, token: int, key: str, answer) -> None:
        if token == self._token:
            self.ready.emit(key, answer)
