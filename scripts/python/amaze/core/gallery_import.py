"""Gallery Import: .gal entries into the library, each through the normal save. ▸r/gallery-entries"""

import contextlib
import os

import hou

from amaze import messages
from amaze.core import debug

_MATERIAL_CATEGORIES = ("Vop", "Lop")    # anything else is skipped ▸r/gallery-entries


def default_gallery_dir() -> str:
    """Where Houdini keeps the user's own galleries, for a file dialog to open at."""
    pref_dir = hou.getenv("HOUDINI_USER_PREF_DIR") or ""
    if pref_dir:
        candidate = os.path.join(pref_dir, "gallery")
        if os.path.isdir(candidate):
            return candidate
        return pref_dir
    return os.path.expanduser("~")


@contextlib.contextmanager
def opened(gallery_path: str):
    """(entry, type_name, category) per material in one .gal, live until the gallery is put back."""
    gallery_path = os.path.abspath(os.path.expanduser(gallery_path))
    was_installed = bool(hou.galleries.removeGallery(gallery_path))    # False: not registered; neither call raises ▸r/gallery-entries
    gallery = hou.galleries.installGallery(gallery_path)    # the file's own gallery, or None
    if gallery is None:
        debug.event("gallery", "install failed", file=gallery_path,
                    error="not a gallery, or missing")
        if was_installed and hou.galleries.installGallery(gallery_path) is None:    # put the user's gallery back ▸r/gallery-entries
            debug.event("gallery", "could NOT put the user's gallery back", file=gallery_path)
            debug.alert(messages.GALLERY_NOT_PUT_BACK % gallery_path, key="gallery-not-put-back")
        yield []
        return
    try:    # an entry is dead once its gallery is removed, so the import runs inside this block
        entries = gallery.galleryEntries()
        found = [(entry, node_type.name(), _category_of(entry))
                 for entry, node_type in ((e, _best_type(e)) for e in entries)
                 if node_type is not None
                 and node_type.category().name() in _MATERIAL_CATEGORIES]
        debug.event("gallery", "read file", file=gallery_path,
                    entries=len(entries), materials=len(found))
        yield found
    finally:
        if not was_installed:    # leave the user's gallery path as it was found
            hou.galleries.removeGallery(gallery_path)


def _best_type(entry):
    try:
        return entry.bestNodeType()
    except hou.Error:
        return None


def _category_of(entry) -> str:
    """The last component of the entry's gallery category, or `Gallery` when it has none."""
    try:
        cats = entry.categories()
    except hou.Error:
        cats = ()
    for raw in cats:
        leaf = str(raw).rstrip("/").split("/")[-1].strip()
        if leaf:
            return leaf
    return "Gallery"


def import_entries(save, entries, progress=None, summary=None, library=None) -> dict:
    """Each (entry, type_name, category) saved through `save`, staged and undo-free. ▸r/gallery-entries"""
    from amaze.render import nodes as nodes_mod
    summary = summary if summary is not None else {}    # the caller's dict: after Esc it keeps the counts so far
    for key in ("imported", "skipped", "failed"):
        summary.setdefault(key, 0)
    summary.setdefault("failures", [])    # one line per failure, for the closing message
    summary.setdefault("sequences", [])    # one line per material reading an image sequence, too
    asked = {} if library is None else {"render": False}    # `library`: one batch render after
    saved_ids = []
    if save is None or not entries:
        return summary
    try:
        with hou.undos.disabler(), nodes_mod.scratch_network() as materials, \
                nodes_mod.scratch_network("lopnet") as stages:    # undo-free, or Ctrl+Z restores it ▸r/undo-groups
            for index, (entry, type_name, category) in enumerate(entries):
                if progress is not None:
                    progress(index, len(entries), entry.name())
                _import_entry(save, entry, type_name, category, (materials, stages),
                              summary, saved_ids, asked)
    finally:
        debug.event("gallery", "import finished", **{key: value for key, value in summary.items()
                                                      if key not in ("failures", "sequences")})
        summary["not_rendered"] = _render_saved(library, saved_ids)    # after Esc too: what was saved gets its picture
    return summary


def _import_entry(save, entry, type_name, category, parents, summary, saved_ids, asked) -> None:
    """One entry made in the first of `parents` that takes it; each material in it saved."""
    from amaze.render import nodes as nodes_mod
    node = None
    try:
        parent = next((each for each in parents if entry.canCreateChildNode(each)), None)
        if parent is not None:
            node = entry.createChildNode(parent)    # a node, or raises ▸r/gallery-entries
        made = _materials_in(node) if node is not None else []
        if not made:
            summary["skipped"] += 1
            debug.event("gallery", "entry not instantiable",
                        entry=entry.name(), type=type_name)
            return
        for each in made:
            name = entry.name() if each is node else "%s/%s" % (entry.name(), each.name())
            try:
                each.setGenericFlag(hou.nodeFlag.Material, True)
                saved = save(each, category, "gallery", **asked)
                why = "" if saved else messages.SAVE_DID_NOT_COMPLETE_LINE % name
            except (nodes_mod.SaveRefused, hou.Error, OSError) as exc:    # this one fails, the rest go on
                why = messages.MATERIAL_NOT_UPDATED_LINE % (name, exc)
            if why:
                summary["failed"] += 1    # a refused save counts as failed ▸r/gallery-entries
                summary["failures"].append(why)
                debug.event("gallery", "entry was not saved", entry=name, type=type_name)
                continue
            if getattr(saved, "sequence", ""):    # a save's `Saved` names its image sequence
                summary["sequences"].append(saved.sequence)
            summary["imported"] += 1
            saved_ids.append(each.userData("assetlib_id") or "")    # the id the save wrote on the node
    except (AttributeError, hou.Error) as exc:    # one entry fails, not the run ▸r/gallery-entries
        summary["failed"] += 1
        summary["failures"].append(messages.MATERIAL_NOT_UPDATED_LINE % (entry.name(), exc))
        debug.event("gallery", "entry import failed",
                    entry=entry.name(), type=type_name, error=str(exc))
    finally:
        if node is not None:
            try:
                node.destroy()
            except hou.Error:
                pass


def _materials_in(node) -> list:
    """The materials a made entry holds: a VOP entry itself, each material in a Material Library."""
    if node.type().category().name() != "Lop":
        return [node]
    return [child for child in node.children() if child.isGenericFlagSet(hou.nodeFlag.Material)]


def _render_saved(library, saved_ids) -> str:
    """One render batch of the saved rows when Render on Import is on: why some were not, or empty."""
    if library is None or not library.preferences.render_on_import:
        return ""
    try:
        from amaze.render import thumbs
        rows = [library.find_asset_row_by_id(key) for key in saved_ids if key]
        mats = [library.assets[row] for row in rows if row != -1]
        return thumbs.ThumbNailRenderer.render_assets(library.preferences, mats) if mats else ""
    except Exception as exc:                          # noqa: BLE001 - never masks the import's own end
        debug.exception("gallery render", exc)
        return ""
