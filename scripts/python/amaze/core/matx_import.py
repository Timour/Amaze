"""Turn an online MaterialX record, a package or measured values, into a library material."""

from __future__ import annotations

import contextlib
import os
import shutil
import tempfile

import hou

from amaze import messages
from amaze.core import debug, library_files, material, matx_sources, matx_translate, renderers
from amaze.core import texstore
from amaze.helpers import helpers, hostos, wording
from amaze.render import nodes as nodes_mod
from amaze.render.material_conversion import engine as conversion_engine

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


def _scene_download(record, resolution: str = "") -> str:
    """Where a package built in the scene is kept, one per resolution: `$HIP/tex/`, not the library."""
    return os.path.join(hou.text.expandString("$HIP"), SCENE_DOWNLOADS,
                        package_dirname(record, resolution))


def on_disk(dest: str) -> bool:
    """Whether a record's download is already in the folder `dest`, where an import reuses it."""
    return os.path.isdir(dest) and bool(os.listdir(dest))


@contextlib.contextmanager
def _download_folder(record):
    """A temporary folder for one record's download; it is removed with all it holds."""
    folder = tempfile.mkdtemp(prefix="amaze_download_")
    try:
        yield os.path.join(folder, package_dirname(record))
    finally:
        shutil.rmtree(folder, ignore_errors=True)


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


def _unreached(source, exc) -> str:
    """The message naming `source` when `exc` is a request it did not answer, else ""."""
    return messages.ONLINE_SOURCES_NOT_REACHED % source.name if isinstance(exc, matx_sources.NO_ANSWER) else ""


def _producer_for(record, source, resolution, dest, progress=None):
    """Download a record into `dest`, resolved to a Karma `produce` callback: (produce, note, error)."""
    name = record_name(record)
    if record.kind == "values":   # may download too: a measurement the shipped table lacks
        try:
            fetched_values = source.fetch(record, None, None, progress)
        except hou.OperationInterrupted:
            raise    # Esc is handled by the batch loop, not per record
        except Exception as exc:                        # noqa: BLE001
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
            except hou.OperationInterrupted:
                raise    # Esc is handled by the batch loop, not per record
            except Exception as exc:                        # noqa: BLE001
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

    def produce(builder):
        return matx_translate.build_material(mtlx_path, builder, name)

    return (produce, "", "")


def to_renderer(builder, scratch, name: str, renderer: str):
    """MaterialX's builder, or its `renderer` copy made in `scratch`: (builder, shader, wired, report)."""
    if renderers.normalized(renderer) == conversion_engine.INTERMEDIATE:
        return builder, None, None, None
    made = conversion_engine.convert(builder, conversion_engine.INTERMEDIATE, renderer, scratch, name)
    builder.destroy()
    if made.builder is not None:
        try:
            nodes_mod.name_after_material(made.builder, name)    # it was built beside the MaterialX one
        except hou.Error as exc:
            debug.event("import", "second builder not renamed", error=str(exc))
    report = made.report
    if report.skipped or report.approximated:
        debug.alert("\n".join(report.summary_lines()),
                    key=renderer.lower() + "-conversion")    # on screen: `note` shows nothing on Windows
    return made.builder, made.shader, made.wired, report


@contextlib.contextmanager
def _staged_build(record, source, resolution, dest, progress,
                  renderer):
    """Download into `dest`, build in a staging matnet, convert, warn: yields (builder, note, error)."""
    name = record_name(record)
    produce, note, error = _producer_for(
        record, source, resolution, dest, progress)
    if error:
        yield None, note, error
        return
    with nodes_mod.scratch_network() as scratch:    # in the caller's undo ▸r/undo-groups
        builder, shader, wired, _report = nodes_mod.build_material(
            scratch, name, nodes_mod.make_karma_builder, produce)
        if shader is None:
            yield None, note, "Could not build a shading network for " + name
            return
        if renderers.normalized(renderer) != conversion_engine.INTERMEDIATE:    # every import is built in MaterialX first
            builder, shader, wired, _report = to_renderer(
                builder, scratch, name, renderer)
            if shader is None:
                yield None, note, "Could not convert %s to %s" % (
                    name, renderers.label(renderer))
                return
        if not wired:    # a warning on a success: the artist can wire it by hand
            debug.note(
                "\"%s\" was imported, but its surface output is not "
                "wired, so it renders black until it is connected."
                % name)
        yield builder, note, ""


def build_in_scene(record, source, resolution, destination,
                   progress=None, renderer: str = renderers.INTERMEDIATE.key,
                   path_style: str = "home"):
    """One online record built under `destination` in the scene, the library untouched: (builder, why)."""
    if destination is None:
        return (None, "No destination network for the material.")
    name = record_name(record)
    debug.event("import", "start to scene", title=record.title, name=name,
                source=record.source, kind=record.kind,
                destination=destination.path(), resolution=resolution)
    folder = _scene_download(record, resolution or "")    # a repeat reuses it only at one resolution
    with _staged_build(record, source, resolution, folder, progress,
                       renderer) as (builder, note, error):
        if error:
            return (None, error)
        builder, _registered = nodes_mod.place_built(builder, destination)
        if builder is None:
            return (None, "Could not move %s into %s" % (name, destination.path()))
        texstore.write_paths_under(builder, folder, helpers.houdini_path, path_style)    # Write Paths As
        try:
            comment = _credit_text(record, source)   # the node comment holds credit and licence
            if record.licence:
                comment += "\nLicense: %s" % record.licence
            if note:
                comment += "\n\n%s" % note
            builder.setComment(comment)
        except hou.Error as exc:
            debug.event("import", "comment not set", error=str(exc))
        debug.event("import", "built in scene", name=name,
                    path=builder.path())
        return (builder, "")


@contextlib.contextmanager
def hosted_picture(record, source, renderer):
    """Yields the hosted render of `record` in a temp file, or ""; the file is removed on exit."""
    if renderers.normalized(renderer) != conversion_engine.INTERMEDIATE \
            or not (getattr(record, "payload", None) or {}).get("preview"):
        yield ""
        return
    folder = tempfile.mkdtemp(prefix="amaze_hosted_picture_")
    path = os.path.join(folder, "picture.jpg")
    try:
        try:
            source.read_thumb_to(record, path)
        except Exception as exc:                            # noqa: BLE001
            debug.event("import", "hosted picture not read - rendering instead",
                        title=record.title, error=str(exc))
            path = ""
        yield path
    finally:
        shutil.rmtree(folder, ignore_errors=True)


def import_record(record, source, resolution, library, preferences,
                  progress=None, renderer: str = renderers.INTERMEDIATE.key, *, save, render=True):
    """One record and its download saved by `save` into `library`: (ok, why not, or the save's note)."""
    name = record_name(record)
    debug.event("import", "start", title=record.title, name=name,
                source=record.source, kind=record.kind,
                category=record.category, resolution=resolution)
    with hou.undos.disabler(), _download_folder(record) as dest, \
            _staged_build(record, source, resolution, dest, progress,
                          renderer) as (builder, measurement_note, error):    # all scratch ▸r/undo-groups
        if error:
            return (False, error)
        sources = _downloaded_sources(dest, builder)    # the save copies each file the network reads
        with hosted_picture(record, source, renderer) as picture:
            saved = save(   # the new row is found by its stamped id, never by position
                builder,
                record.category,
                ",".join(record.tags or []),
                **({"picture": picture} if picture else {}),
                **({"sources": sources} if sources else {}),
                **({} if render else {"render": False}),    # its caller renders the batch once
            )
        stamped = builder.userData("assetlib_id") or ""
        row = library.find_asset_row_by_id(stamped) if stamped else -1
        if row == -1:
            return (False, "%s could not be saved to your library, so "
                           "it was not added. Your scene is unchanged."
                           % name)
        try:
            credited = library.assets[row]
            credited.license = record.licence or ""
            extra = credited._extra
            extra["source"] = record.source or ""    # where it came from and which one, on the row
            extra["online_uid"] = str(record.uid or "")    # not `uid`: that spelling is the pre-connector id, which packages.py strips on import
            library.save()    # stages the credit; the add has just passed the same write gate
            from amaze.core import notes
            notes.set_note(preferences, notes.note_key(library.NOTES_SECTION, stamped), [
                {"t": "text", "text": text}
                for text in (_credit_text(record, source), measurement_note) if text])    # ▸p/d03-retired
        except Exception as exc:
            debug.exception("credit the import", exc)
            debug.event("import", "credit not written", error=str(exc))
        debug.event("import", "registered", name=name, rows=library.rowCount())
        return (True, getattr(saved, "sequence", ""))    # a save's `Saved` names its image sequence
