"""Turn an online MaterialX record, a package or measured values, into a library material."""

from __future__ import annotations

import contextlib
import functools
import os
import shutil
import tempfile

import hou

from amaze import conversion, messages
from amaze.conversion.materials import ConversionReport
from amaze.core import check_library, debug, library_files, material, matx_sources, renderers
from amaze.core import texstore
from amaze.helpers import helpers, hostos, wording
from amaze.render import nodes as nodes_mod

SCENE_DOWNLOADS = "tex"    # in `$HIP`: the packages built in the scene, which reads them there


def _credit_text(record, source) -> str:
    """Source, author and a link back; it asserts no licence requirement ▸r/online-source-licences"""
    lines = ['"%s" from the %s library.' % (record.title, record.source)]
    if record.author:
        lines.append("Created by %s." % record.author)
    url = ""
    try:
        url = source.page_url(record) or ""
    except Exception:
        url = ""
    if url:
        lines.append(url)
    return "\n".join(lines)



def _values_to_standard_surface(values: dict, builder: hou.Node) -> hou.Node:
    """Measured values as an mtlxstandard_surface; absent values keep the default ▸r/rgl-values."""
    shader = builder.createNode("mtlxstandard_surface")

    def _set(parm_name, value):
        nodes_mod.set_shader_value(shader, parm_name, value, "import")

    _set("base_color", values.get("color"))
    _set("metalness", values.get("metalness"))
    _set("specular_roughness", values.get("roughness"))
    _set("specular_IOR", values.get("ior"))
    _set("specular_color", values.get("specularColor"))
    _set("transmission", values.get("transmission"))   # a transmissive material is tinted by its base color
    if values.get("transmission"):
        _set("transmission_color", values.get("color"))
    _set("transmission_depth", values.get("transmissionDepth"))
    _set("transmission_dispersion", values.get("transmissionDispersion"))
    radius = values.get("subsurfaceRadius")   # a radius turns subsurface fully on, tinted by base color
    if radius:
        _set("subsurface", 1)
        _set("subsurface_color", values.get("color"))
        _set("subsurface_radius", radius)             # physical cm values
        _set("subsurface_scale", material.CM_TO_SCENE_UNITS)   # cm -> scene metres

    if debug.is_on():
        debug.event(
            "import", "preset values applied",
            base_color=values.get("color"),
            transmission=values.get("transmission"),
            subsurfaceRadius=values.get("subsurfaceRadius"),
            metalness=values.get("metalness"),
            roughness=values.get("roughness"),
        )
    _set("thin_film_thickness", values.get("thinFilmThickness"))
    _set("thin_film_IOR", values.get("thinFilmIor"))
    return shader


def _values_to_conductor_surface(values: dict, builder: hou.Node) -> hou.Node:
    """A measured metal, complexIor [nR, kR, nG, kG, nB, kB], as a conductor BSDF in an mtlxsurface."""
    ci = values.get("complexIor") or []
    conductor = builder.createNode("mtlxconductor_bsdf")

    def _set_tuple(parm_name, value):
        try:
            pt = conductor.parmTuple(parm_name)
            if pt is not None:
                pt.set(tuple(float(v) for v in value)[: len(pt)])
        except hou.Error as exc:
            debug.event("import", "shader parm not set",
                        parm=parm_name, error=str(exc))

    if len(ci) >= 6:
        _set_tuple("ior", (ci[0], ci[2], ci[4]))          # n per channel
        _set_tuple("extinction", (ci[1], ci[3], ci[5]))   # k per channel
    roughness = values.get("roughness")
    if roughness is not None:
        alpha = float(roughness) ** 2    # the conductor takes roughness squared ▸r/conductor-roughness
        _set_tuple("roughness", (alpha, alpha))

    surface = builder.createNode("mtlxsurface")
    surface.setNamedInput("bsdf", conductor, 0)   # the caller wires this mtlxsurface to the terminal

    if debug.is_on():
        debug.event(
            "import", "conductor metal applied",
            name=values.get("name"),
            ior=(ci[0], ci[2], ci[4]) if len(ci) >= 6 else None,
            extinction=(ci[1], ci[3], ci[5]) if len(ci) >= 6 else None,
            roughness=roughness,
        )
    return surface




def record_name(record) -> str:
    """The node and USD name a record is built with; not unique, so never a directory name."""
    return hostos.safe_filename(
        wording.sanitize_usd_path(record.title) or "Material")


def package_dirname(record, resolution: str = "") -> str:
    """The folder a record's package is downloaded into: title, then source, uid and resolution."""
    tail = hostos.safe_filename("-".join(str(part) for part in (
        record.source or "src", record.uid or "0", resolution) if part))
    return "%s__%s" % (record_name(record), tail)


def on_disk(dest: str) -> bool:
    """Whether a record's download is already in the folder `dest`, where an import reuses it."""
    return os.path.isdir(dest) and bool(os.listdir(dest))


class SceneFolder:
    """`$HIP/tex` as one import to the scene finds it: where its downloads are kept."""

    def __init__(self) -> None:
        self.path = os.path.join(hou.text.expandString("$HIP"), SCENE_DOWNLOADS)
        self.was_there = os.path.isdir(self.path)

    def download_of(self, record, resolution) -> str:
        """The folder of one record's download, one per resolution."""
        return os.path.join(self.path, package_dirname(record, resolution or ""))

    def holds(self, record, resolution) -> bool:
        return on_disk(self.download_of(record, resolution))

    def drop_if_empty(self) -> None:
        """Remove `tex` when this import made it and nothing is left in it."""
        if not self.was_there:
            try:
                os.rmdir(self.path)
            except OSError:
                pass


class NotFetched(Exception):
    """Why a record has nothing to build; its text goes in the import's one message."""


class Fetched:
    """One record's download, made on a thread by the two `fetch_` functions and built in Houdini."""

    def __init__(self, record, source, dest: str, remove) -> None:
        self.record, self.source, self.dest = record, source, dest
        self.remove = remove    # remove(): the download goes; harmless when repeated
        self.produce = None    # produce(builder): its nodes, for `build_material`
        self.note = ""    # how a measurement's derived numbers were derived
        self.picture = ""    # the source's own render of it, a file; "" when Amaze renders one

    def __enter__(self):
        return self

    def __exit__(self, *exc) -> None:
        self.remove()


def discard(outcomes) -> None:
    """Remove the downloads among `outcomes` which no import takes any more."""
    for outcome in outcomes:
        if isinstance(outcome, Fetched):
            outcome.remove()


def _log_start(message: str, record, **facts) -> None:
    debug.event("import", message, title=record.title, name=record_name(record),
                source=record.source, kind=record.kind, **facts)


def fetch_for_library(record, source, resolution, renderer: str, progress=None) -> Fetched:
    """On any thread: a record's own download in a temporary folder, for `save_fetched`."""
    _log_start("start", record, category=record.category, resolution=resolution)
    folder = tempfile.mkdtemp(prefix="amaze_download_")
    fetched = Fetched(record, source, os.path.join(folder, package_dirname(record)),
                      functools.partial(shutil.rmtree, folder, ignore_errors=True))
    try:
        fetched.produce, fetched.note, error = _producer_for(
            record, source, resolution, fetched.dest, progress)
        if error:
            raise NotFetched(error)
        fetched.picture = _hosted_picture(record, source, renderer, folder)
    except BaseException:    # a stop too: no import takes this folder
        fetched.remove()
        raise
    return fetched


def fetch_for_scene(record, source, resolution, folder: SceneFolder, destination: str,
                    progress=None) -> Fetched:
    """On any thread: a record's download in `$HIP/tex`, for `build_in_scene` in `destination`."""
    _log_start("start to scene", record, destination=destination, resolution=resolution)
    dest = folder.download_of(record, resolution)    # a repeat reuses it only at one resolution
    kept = on_disk(dest)    # downloaded before: no Cancel removes it

    def remove() -> None:
        if not kept:
            shutil.rmtree(dest, ignore_errors=True)
        folder.drop_if_empty()
    fetched = Fetched(record, source, dest, remove)
    try:
        fetched.produce, fetched.note, error = _producer_for(
            record, source, resolution, dest, progress)
        if error:
            raise NotFetched(error)
    except BaseException:    # what it fetched so far is gone already, `_scratch_beside` sees to it
        folder.drop_if_empty()
        raise
    return fetched


@contextlib.contextmanager
def _scratch_beside(dest: str):
    """A folder to fetch into beside `dest`; on exit what is left of it goes, with a parent it made."""
    scratch, parent = dest + ".downloading", os.path.dirname(dest)
    made_parent = not os.path.isdir(parent)
    shutil.rmtree(scratch, ignore_errors=True)
    try:
        yield scratch
    finally:
        shutil.rmtree(scratch, ignore_errors=True)
        if made_parent:
            try:
                os.rmdir(parent)    # only an empty folder goes: a download put in place keeps it
            except OSError:
                pass


def _downloaded_sources(folder: str, builder) -> list:
    """Each file downloaded into `folder` that `builder` does not read; the save copies the rest."""
    read = {os.path.normcase(os.path.normpath(hou.text.expandString(raw)))
            for _parm, raw in texstore.references(builder)}
    found = []
    for root, _dirs, names in os.walk(folder):
        found += [os.path.join(root, name) for name in names if not library_files.is_os_noise(name)
                  and os.path.normcase(os.path.normpath(os.path.join(root, name))) not in read]
    return sorted(found)


def _textures_not_found(builder) -> list:
    """Each path `builder` reads that is no file on the disk, nor a tile of one."""
    paths = {hou.text.expandString(raw) for _parm, raw in texstore.references(builder)}
    return sorted(path for path in paths if not texstore.files_of(path))


def _unreached(source, exc) -> str:
    """The message naming `source` when `exc` is a request it did not answer, else ""."""
    return messages.ONLINE_SOURCES_NOT_REACHED % source.name if isinstance(exc, matx_sources.NO_ANSWER) else ""


def _producer_for(record, source, resolution, dest, progress=None):
    """Download a record into `dest`, resolved to a Karma `produce` callback: (produce, note, error)."""
    name = record_name(record)
    if record.kind == "values":   # may download too: a measurement the shipped table lacks
        try:
            fetched_values = source.fetch(record, None, None, progress)
        except Exception as exc:                       # noqa: BLE001
            debug.exception("measurement download", exc, uid=record.uid)
            return (None, "", _unreached(source, exc) or "Could not read the measurement for %s: %s"
                    % (record.title, exc))
        values = fetched_values.get("values", {})
        if not values.get("color"):
            return (None, "", "%s has no usable measurement" % record.title)
        note = fetched_values.get("note", "")   # how derived numbers were derived; stored on the material

        def produce(builder):
            if values.get("complexIor"):   # measured metals become a conductor BSDF
                return _values_to_conductor_surface(values, builder)
            return _values_to_standard_surface(values, builder)

        return (produce, note, "")

    if on_disk(dest):   # already downloaded: reused, never extracted over
        debug.event("import", "package already on disk - reusing",
                    dest=dest)
        found = matx_sources._find_mtlx(dest)    # the only function that finds the first .mtlx under a folder, also used after a new download
        if found:
            fetched = {"mtlx": found}
        else:
            return (None, "", "%s is already on disk but holds no "
                              ".mtlx - remove %s and try again"
                    % (record.title, dest))
    else:
        with _scratch_beside(dest) as scratch:   # fetched here, renamed to dest only once complete
            try:
                fetched = source.fetch(record, resolution, scratch,
                                       progress=progress)
            except Exception as exc:                       # noqa: BLE001
                debug.exception("download", exc, url=record.payload, dest=dest)
                return (None, "", _unreached(source, exc) or "Download failed: %s" % exc)
            scratch_mtlx = (fetched or {}).get("mtlx")   # checked before the move, so a failure leaves dest unchanged
            if not scratch_mtlx or not os.path.exists(scratch_mtlx):
                debug.event("import", "download held no .mtlx - scratch "
                                      "dropped, destination untouched",
                            dest=dest)
                return (None, "", "No .mtlx document in the downloaded package")
            if os.path.isdir(scratch):
                if os.path.isdir(dest):
                    shutil.rmtree(dest, ignore_errors=True)   # dest is empty here
                try:
                    hostos.while_held(os.rename, scratch, dest)    # refused for a moment ▸r/hip-change-rename-refused
                except OSError as exc:
                    return (None, "", "The download could not be put in place: %s" % exc)
            fetched = {   # the fetch returned scratch paths; the files are at dest now
                key: (dest + value[len(scratch):]
                      if isinstance(value, str) and value.startswith(scratch)
                      else value)
                for key, value in (fetched or {}).items()
            }
    mtlx_path = fetched.get("mtlx")
    if not mtlx_path or not os.path.exists(mtlx_path):
        return (None, "", "No .mtlx document in the downloaded package")
    repairs = matx_sources.repair_mtlx_references(mtlx_path, dest)
    if repairs:
        debug.event("import", "mtlx references repaired",
                    material=name, repairs=repairs)
        unresolved = sorted(os.path.basename(r["reference"]) for r in repairs if not r["fixed_to"])
        if unresolved:    # the only message about the effect; repair_mtlx_references reports the cause
            debug.note(messages.DOWNLOAD_TEXTURES_MISSING % (name, wording.and_list(unresolved)))
    return (functools.partial(_build_file, mtlx_path, name), "", "")


def _build_file(mtlx_path: str, name: str, builder, **options):
    """The nodes of a .mtlx file in `builder`, by the Conversion Engine."""
    return conversion.convert_one(
        conversion.MATERIAL_FILE, conversion.Item(mtlx_path, conversion.MTLX, name),
        renderers.INTERMEDIATE.key, {"builder": builder, **options})


def materials_in(path: str, category: str) -> list:
    """A record for each material of the local .mtlx file `path`; raises the reason when it gives none."""
    names = [each.getName() for each in matx_sources.mtlx_document(path).getMaterialNodes()]
    if not names:
        raise NotFetched(messages.MATERIALX_FILE_EMPTY)
    return [matx_sources.MatxRecord(source="", uid=path, title=name, kind="file",
                                    category=category or check_library.UNCATEGORIZED)
            for name in names]


def from_folder(record) -> Fetched:
    """A record of `materials_in` for `save_fetched`: no source to credit, no download to remove."""
    fetched = Fetched(record, None, "", lambda: None)
    fetched.produce = functools.partial(_build_file, record.uid, record_name(record), only=record.title)
    return fetched


def to_renderer(builder, scratch, name: str, renderer: str):
    """The MaterialX `builder` replaced by its `renderer` copy in `scratch`: a Converted, or None."""
    report, made = ConversionReport(name), None
    try:
        made = conversion.convert_one(
            conversion.MATERIAL, conversion.Item(builder, renderers.INTERMEDIATE.key, name, report),
            renderer, {
                "opened": lambda item: contextlib.nullcontext((item.source, scratch, item.name)),
                "keep": lambda _item, made: made})
    except conversion.Refused as refused:
        report.skip(str(refused))
    builder.destroy()
    if made is not None:
        try:
            nodes_mod.name_after_material(made.builder, name)    # it was built beside the MaterialX one
        except hou.Error as exc:
            debug.event("import", "second builder not renamed", error=str(exc))
    if not report.is_clean():
        debug.alert("\n".join(report.summary_lines()),
                    key=renderer.lower() + "-conversion")    # on screen: `note` shows nothing on Windows
    return made


@contextlib.contextmanager
def _staged_build(fetched: Fetched, renderer):
    """A download built in a staging matnet, converted, with its warning: yields (builder, error)."""
    name = record_name(fetched.record)
    with nodes_mod.scratch_network() as scratch:    # in the caller's undo ▸r/undo-groups
        builder, shader, wired, _report = nodes_mod.build_material(
            scratch, name, nodes_mod.make_karma_builder, fetched.produce)
        if shader is None:
            yield None, "Could not build a shading network for " + name
            return
        if not renderers.is_karma(renderer):    # every import is built in MaterialX first
            made = to_renderer(builder, scratch, name, renderer)
            if made is None:
                yield None, "Could not convert %s to %s" % (
                    name, renderers.label(renderer))
                return
            builder, wired = made.builder, made.wired
        if not wired:    # a warning on a success: the artist can wire it by hand
            debug.note(
                "\"%s\" was imported, but its surface output is not "
                "wired, so it renders black until it is connected."
                % name)
        yield builder, ""


def build_in_scene(fetched: Fetched, destination, renderer: str = renderers.INTERMEDIATE.key,
                   path_style: str = "home"):
    """One download built under `destination` in the scene, the library untouched: (builder, why)."""
    record, name = fetched.record, record_name(fetched.record)
    with _staged_build(fetched, renderer) as (builder, error):
        if error:
            return (None, error)
        builder, _registered = nodes_mod.place_built(builder, destination)
        if builder is None:
            return (None, "Could not move %s into %s" % (name, destination.path()))
        texstore.write_paths_under(    # Write Paths As
            builder, fetched.dest, helpers.houdini_path, path_style)
        try:
            comment = _credit_text(record, fetched.source)   # the node comment holds credit and licence
            if record.licence:
                comment += "\nLicense: %s" % record.licence
            if fetched.note:
                comment += "\n\n%s" % fetched.note
            builder.setComment(comment)
        except hou.Error as exc:
            debug.event("import", "comment not set", error=str(exc))
        debug.event("import", "built in scene", name=name,
                    path=builder.path())
        return (builder, "")


def _hosted_picture(record, source, renderer, folder: str) -> str:
    """The source's own render of `record`, read into a file in `folder`; "" when Amaze renders one."""
    if not renderers.is_karma(renderer) \
            or not (getattr(record, "payload", None) or {}).get("preview"):
        return ""
    path = os.path.join(folder, "picture.jpg")
    try:
        source.read_thumb_to(record, path)
    except Exception as exc:                            # noqa: BLE001
        debug.event("import", "hosted picture not read - rendering instead",
                    title=record.title, error=str(exc))
        return ""
    return path


def save_fetched(fetched: Fetched, library, preferences,
                 renderer: str = renderers.INTERMEDIATE.key, *, save, render=True):
    """A download saved by `save` into `library`, then removed: (ok, why not, or the save's note)."""
    record, name = fetched.record, record_name(fetched.record)
    with fetched, hou.undos.disabler(), \
            _staged_build(fetched, renderer) as (builder, error):    # all scratch ▸r/undo-groups
        if error:
            return (False, error)
        local = fetched.source is None    # `from_folder`
        sources = [record.uid] if local else _downloaded_sources(fetched.dest, builder)    # the save copies each file the network reads
        missing = _textures_not_found(builder) if local else []    # a download's were told when it was fetched
        saved = save(   # the new row is found by its stamped id, never by position
            builder,
            record.category,
            ",".join(record.tags or []),
            **({"picture": fetched.picture} if fetched.picture else {}),
            **({"sources": sources} if sources else {}),
            **({} if render else {"render": False}),    # its caller renders the batch once
        )
        stamped = builder.userData("assetlib_id") or ""
        row = library.find_asset_row_by_id(stamped) if stamped else -1
        if row == -1:
            return (False, "%s could not be saved to your library, so "
                           "it was not added. Your scene is unchanged."
                           % name)
        if not local:
            _credit(fetched, library, preferences, row)
        debug.event("import", "registered", name=name, rows=library.rowCount())
        told = [messages.MATERIAL_TEXTURES_NOT_FOUND % (name, "\n".join(missing))] if missing else []
        return (True, "\n\n".join(told + ([saved.told] if saved.told else [])))


def _credit(fetched: Fetched, library, preferences, row: int) -> None:
    """The source, the licence and the credit comment of a saved download, on its row."""
    record = fetched.record
    try:
        credited = library.assets[row]
        credited.license = record.licence or ""
        extra = credited._extra
        extra["source"] = record.source or ""    # where it came from and which one, on the row
        extra["online_uid"] = str(record.uid or "")    # not `uid`: that spelling is the pre-connector id, which packages.py strips on import
        library.save()    # stages the credit; the add has just passed the same write gate
        from amaze.core import notes
        notes.set_note(preferences, notes.note_key(library.NOTES_SECTION, str(credited.mat_id)), [
            {"t": "text", "text": text}
            for text in (_credit_text(record, fetched.source), fetched.note) if text])    # ▸p/d03-retired
    except Exception as exc:
        debug.exception("credit the import", exc)
        debug.event("import", "credit not written", error=str(exc))
