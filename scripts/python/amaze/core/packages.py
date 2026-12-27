"""The `.amazepkg` container: one zip whose `package.json` lists asset entries and file entries."""

import json
import os
import shutil
import zipfile

from amaze import branding, messages
from amaze.conversion import stored
from amaze.core import asset_record, debug, library_files, material, notes
from amaze.core import texstore, usd_files
from amaze.helpers import hostos, wording

FORMAT = 5    # the newest this build reads, and what it writes for assets; 5: `$AMAZEASSET/` textures
OLDEST_FORMAT = 5    # the oldest an import reads: 1.x and 2.0.0 to 2.0.5 wrote assets as 1 or 2
ADDON_KIND = "houdini-package"    # the `kind` of an add-on package, which core/addons.py writes and installs
ADDON_FORMAT = 6    # the newest add-on package this build reads, and what it writes; 6: `license` in place of `author`
SUFFIX = ".amazepkg"
MANIFEST = "package.json"
RECORD_KIND = "json"    # `<id>.json` holding the builder alone: the row is stored in the manifest
DERIVED = (RECORD_KIND,)    # composed for the package, never copied: the library's copy holds the metadata
MAX_UNPACKED_BYTES = 16 * 1024 ** 3    # the largest one import may unpack, by the sizes the zip declares ▸r/zip-declared-size
MAX_MANIFEST_BYTES = 64 * 1024 ** 2    # the largest `package.json` read; the store's largest is 0.5 MB
OBJECTS = ("record", "note", "files", "textures", "comment_pictures")    # an entry's objects, or left out
MEMBER_MAPS = ("files", "textures", "comment_pictures")    # the objects naming bundle members
PICTURES = texstore.OWN_PREFIX + library_files.COMMENT_FOLDER + "/"    # a comment's picture in its asset


class PackageError(Exception):
    """A package this build cannot read or write - the message holds the complete reason."""


class PackageTooNew(PackageError):
    """A whole package in a format newer than this build reads: unreadable until Amaze is updated."""


def collect_assets(model, chosen) -> list:
    """The assets `chosen()` gives, as an export packs them; it is called after pending saves."""
    from amaze.core import library_db
    library_db.flush(model.preferences)    # each `<id>.json` holds every change made before the export
    return [_collected(model, asset) for asset in chosen()]


def _collected(model, asset) -> dict:
    """One exportable entry for a library asset: its record, its existing files, textures and note."""
    mat_id = str(asset.mat_id)
    sources = {kind: path
               for kind, path in model.asset_files(mat_id).items()
               if kind not in DERIVED and os.path.exists(path)}
    refused = asset_record.other_format(model.asset_files(mat_id).get(RECORD_KIND, ""))
    if refused:    # its builder is not read, so the package would hold the asset without it
        raise PackageError("%s: %s" % (asset.name, refused))
    record = dict(asset.get_as_dict(), categories=model.named_categories(asset))    # names travel
    textures, missing = {}, []
    own = model.asset_directories(mat_id).get("folder", "")
    for token in (record.get("textures") or ()):
        source = texstore.resolve(str(token), model.preferences, own)
        if os.path.isfile(source):
            textures[texstore.tokenize(source, model.preferences, own)] = source    # where it is in its folder
        else:
            missing.append("%s (%s)" % (os.path.basename(str(token)), asset.name))
            debug.event("packages", "inventory texture missing",
                        token=str(token), mat_id=mat_id)
    if sorted(textures) != list(record.get("textures") or ()):
        record = dict(record)    # the packed record lists exactly the textures the package holds
        record["textures"] = sorted(textures)
    key = notes.note_key(model.NOTES_SECTION, mat_id)
    page = notes.note_for(model.preferences, key)
    pictures = {}
    for item in page.get("items") or ():
        src = item.get("src") if item.get("t") == "image" else ""
        if not _picture_name(src):
            continue
        source = notes.image_path(model.preferences.dir, key, src)
        if os.path.isfile(source):
            pictures[src] = source
        else:
            debug.event("packages", "comment picture missing", src=src, mat_id=mat_id)
    builder = (asset_record.saved_builder(model.preferences, mat_id, model.DB_FILENAME)
               if model.DB_FILENAME in library_files.ASSET_SECTIONS else {})
    return {"type": "asset", "section": model.NOTES_SECTION,
            "id": mat_id, "record": record, "note": page, "sources": sources,
            "textures": textures, "comment_pictures": pictures, "builder": builder,
            "missing_textures": missing}


def _picture_name(src) -> str:
    """The file name in `comments/` a comment's `$AMAZEASSET/comments/<name>` gives; "" for others."""
    src = str(src or "")
    name = src[len(PICTURES):] if src.startswith(PICTURES) else ""
    return name if library_files.is_safe_id(name) else ""


def collect_file(path: str, kind: str) -> dict:
    """One exportable entry for a plain file row - the whole file is stored under its kind."""
    if not os.path.isfile(path):
        raise PackageError("not a file: %s" % path)
    return {"type": "file", "kind": str(kind or "other"),
            "name": os.path.basename(path), "source": path}


def write_package(out_path: str, items) -> int:
    """Write collector items as one package, in one atomic step; how many went in, 0 writes nothing."""
    items = list(items)
    if not items:
        return 0
    hostos.check_sandbox(out_path)
    entries = []
    payload = []
    written = []    # (arc, bytes) composed here rather than copied from a file
    missing = []    # each texture a record lists that was not found, named for the user
    for n, item in enumerate(items):
        entry = dict(item)
        if entry.get("type") == "asset":
            missing.extend(entry.pop("missing_textures", ()))
            arcs = {}
            for kind, source in entry.pop("sources", {}).items():
                arc = "assets/%s/%s/%s" % (
                    entry["section"], entry["id"],
                    os.path.basename(source))
                arcs[kind] = arc
                payload.append((arc, source))
            builder = entry.pop("builder", None)
            if builder:
                arcs[RECORD_KIND] = "assets/%s/%s/%s%s" % (
                    entry["section"], entry["id"], entry["id"], material.RECORD_SUFFIX)
                written.append((arcs[RECORD_KIND], asset_record.encode(
                    {"format": asset_record.FORMAT, asset_record.BUILDER: builder})))
            entry["files"] = arcs
            texarcs = {}
            for t, (token, source) in enumerate(
                    sorted(entry.pop("textures", {}).items())):
                arc = "assets/%s/%s/textures/%d_%s" % (    # the index keeps equal basenames apart; import places by token
                    entry["section"], entry["id"], t,
                    os.path.basename(source))
                texarcs[token] = arc
                payload.append((arc, source))
            if texarcs:
                entry["textures"] = texarcs
            picarcs = {}
            for src, source in sorted(entry.pop("comment_pictures", {}).items()):
                arc = "assets/%s/%s/%s/%s" % (
                    entry["section"], entry["id"], library_files.COMMENT_FOLDER,
                    os.path.basename(source))
                picarcs[src] = arc
                payload.append((arc, source))
            if picarcs:
                entry["comment_pictures"] = picarcs
        elif entry.get("type") == "file":
            arc = "files/%d_%s" % (n, entry["name"])    # the index keeps two exports of one basename apart
            entry["arc"] = arc
            payload.append((arc, entry.pop("source")))
        else:
            raise PackageError("unknown entry type %r"
                               % entry.get("type"))
        entries.append(entry)
    manifest = {"format": FORMAT, "app": branding.APP_VERSION,
                "entries": entries}
    with hostos.scratch_beside(out_path) as scratch:
        with zipfile.ZipFile(scratch, "w", zipfile.ZIP_DEFLATED,
                             strict_timestamps=False) as bundle:    # a file dated before 1980 packs as 1980
            bundle.writestr(MANIFEST, json.dumps(manifest, indent=2))
            for arc, source in payload:
                bundle.write(source, arc)
            for arc, raw in written:
                bundle.writestr(arc, raw)
    if missing:
        debug.refuse(messages.PACKAGE_TEXTURES_NOT_FOUND % wording.and_list(missing))
    return len(entries)


def manifest_from(bundle, path: str) -> dict:
    """The manifest of an open bundle; PackageError when missing, unreadable, too new or malformed."""
    try:
        declared = bundle.getinfo(MANIFEST).file_size    # a read stops at it ▸r/zip-declared-size
        if declared > MAX_MANIFEST_BYTES:
            raise PackageError(messages.PACKAGE_MANIFEST_TOO_LARGE % (
                os.path.basename(path), wording.byte_size(declared),
                wording.byte_size(MAX_MANIFEST_BYTES)))
        raw = bundle.read(MANIFEST)
    except KeyError:
        raise PackageError("%s carries no %s - not an Amaze package"
                           % (os.path.basename(path), MANIFEST)) from None
    except (OSError, zipfile.BadZipFile) as exc:
        raise PackageError("cannot read %s: %s" % (path, exc)) from None
    try:
        manifest = json.loads(raw)
    except ValueError as exc:
        raise PackageError("unreadable %s: %s"
                           % (MANIFEST, exc)) from None
    fields = manifest if isinstance(manifest, dict) else {}
    got = fields.get("format")
    newest = ADDON_FORMAT if fields.get("kind") == ADDON_KIND else FORMAT    # each kind has its own number
    if _whole_number(got) and got > newest:
        raise PackageTooNew(
            "package format %s is newer than the %s this build reads "
            "- update Amaze to import it" % (got, newest))
    problems = _shape_problems(manifest)
    if problems:
        debug.event("packages", "manifest not valid",
                    package=os.path.basename(path), problems=problems[:20])
        raise PackageError(messages.PACKAGE_NOT_READABLE
                           % os.path.basename(path))
    return manifest


def _whole_number(value) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _shape_problems(manifest) -> list:
    """What in a parsed manifest would make a reader fail, one phrase each; [] when nothing."""
    if not isinstance(manifest, dict):
        return ["the manifest is not an object"]
    found = [] if _whole_number(manifest.get("format")) \
        else ["format is not a whole number"]
    entries = manifest.get("entries", [])
    if not isinstance(entries, list):
        return found + ["entries is not a list"]
    for n, entry in enumerate(entries, 1):
        found += ["entry %d: %s" % (n, problem)
                  for problem in _entry_problems(entry)]
    return found


def _entry_problems(entry) -> list:
    """What in one manifest entry would make a reader fail: the fields it reads, by their types."""
    if not isinstance(entry, dict):
        return ["not an object"]
    found = ["%s is not an object" % key for key in OBJECTS
             if entry.get(key) is not None and not isinstance(entry[key], dict)]
    for key in MEMBER_MAPS:
        named = entry.get(key)
        if isinstance(named, dict) and not all(
                isinstance(arc, str) for arc in named.values()):
            found.append("%s names a member that is not text" % key)
    if entry.get("type") == "file" and not isinstance(entry.get("arc"), str):
        found.append("arc is not text")
    record = entry.get("record") if isinstance(entry.get("record"), dict) else {}
    cats = record.get("categories")
    if cats is not None and not isinstance(cats, str) and not (
            isinstance(cats, list) and all(isinstance(c, str) for c in cats)):
        found.append("categories is not text or a list of text")
    if record.get("colors") is not None and not isinstance(record["colors"], list):
        found.append("colors is not a list")
    note = entry.get("note") if isinstance(entry.get("note"), dict) else {}
    if note.get("items") is not None and not isinstance(note["items"], list):
        found.append("note items is not a list")
    return found


def unmarked(entries) -> list:
    """The name of every asset entry without its `curated` mark, which Amaze's own packages need."""
    return [str((entry.get("record") or {}).get("name") or entry.get("id") or "?")
            for entry in entries if entry.get("type") == "asset"
            and not str((entry.get("record") or {}).get("curated") or "")]


def unpacked_bytes(bundle, members) -> int:
    """What `members` of an open bundle unpack to, by the sizes the zip declares. ▸r/zip-declared-size"""
    sizes = {info.filename: info.file_size for info in bundle.infolist()}
    return sum(sizes.get(name, 0) for name in set(members))


def copy_member(bundle, member, handle) -> None:
    """One member of an open bundle into an open file, a piece at a time, never whole in memory."""
    with bundle.open(member) as source:
        shutil.copyfileobj(source, handle)


def open_bundle(path: str):
    """The one way a package or add-on file is opened; PackageError when it is no readable zip."""
    try:
        return zipfile.ZipFile(path)
    except (OSError, zipfile.BadZipFile) as exc:
        raise PackageError("cannot read %s: %s" % (path, exc)) from None


def import_package(models, categories, prefs, path: str, restore: bool = False) -> dict:
    """Import a package with new ids, `restore` replacing curated presets; PackageError if incomplete."""
    with open_bundle(path) as bundle:    # one open file for the manifest, the check and the import
        return import_entries(models, categories, prefs, bundle,
                              checked_entries(bundle, path), restore)


def checked_entries(bundle, path: str, entries=None) -> list:
    """`entries`, or all, of an open package once Import Package's checks pass; else PackageError."""
    manifest = manifest_from(bundle, path)
    if manifest.get("kind"):
        raise PackageError("%s is an add-on, not library assets"
                           % os.path.basename(path))
    if manifest["format"] < OLDEST_FORMAT:
        raise PackageError(messages.PACKAGE_TOO_OLD % os.path.basename(path))
    entries = list(manifest.get("entries", ()) if entries is None else entries)
    problems = _verify(bundle, entries)
    if problems:
        raise PackageError("%s is not whole: %s"
                           % (os.path.basename(path),
                              "; ".join(problems)))
    return entries


def members_read(bundle, entries) -> list:
    """The members importing `entries` reads, manifest first; PackageError when they are too large."""
    members = [arc for entry in entries for arc in _arcs(entry)]
    needed = unpacked_bytes(bundle, members)
    if needed > MAX_UNPACKED_BYTES:
        raise PackageError(messages.PACKAGE_TOO_LARGE % (
            wording.byte_size(needed), wording.byte_size(MAX_UNPACKED_BYTES)))
    return [MANIFEST] + members


def import_entries(models, categories, prefs, bundle, entries,
                   restore: bool = False) -> dict:
    """Import entries of an open package; `categories` is each section's list. A failure is alone."""
    from amaze.core import library_db
    if not getattr(prefs, "dir", ""):
        raise PackageError("no library set - nowhere to import into")
    members_read(bundle, entries)    # before the first write: one too large leaves the library as it was
    summary = {"imported": 0, "skipped": 0, "replaced": 0, "files": 0, "refused": 0,
               "problems": [], "saved": []}    # `saved`: the id of each asset imported
    staged = []    # appended rows and their written files, committed once per model by `_commit_assets`
    made = []    # (category list, name) of each category the import made
    closed = {section:library_db.why_refused(prefs, models[section].DB_FILENAME)    # asked once a model
              for section in {str(entry.get("section") or "") for entry in entries
                              if entry.get("type") == "asset"} & set(models)}
    for entry in entries:
        name = str((entry.get("record") or {}).get("name")
                   or entry.get("name") or "?")
        try:
            if entry.get("type") == "asset":
                reason = closed.get(str(entry.get("section") or ""))
                if reason:    # refused before a file is unpacked
                    raise PackageError(reason)
                appended = _import_asset(models, categories, prefs, bundle, entry, summary, made)
                if appended is not None:
                    staged.append(appended)
            elif entry.get("type") == "file":
                _import_file(prefs, bundle, entry, summary)
        except zipfile.BadZipFile as exc:
            debug.event("packages", "entry not imported", error=str(exc),
                        name=name)
            summary["refused"] += 1
            summary["problems"].append(
                "%s did not read back whole" % name)
        except Exception as exc:                          # noqa: BLE001
            debug.event("packages", "entry not imported", error=str(exc),
                        name=name)
            summary["refused"] += 1
            summary["problems"].append("%s: %s" % (name, exc))    # the real cause, as raised
    _commit_assets(prefs, staged, summary, restore)
    drop_unused_categories(models, made)
    return summary


def drop_unused_categories(models, made) -> None:
    """Remove each `(list, name)` category the import made that no asset is in: its assets failed."""
    used = {key for model in models.values() for asset in model.assets
            for key in (asset.categories or ())}
    for listed, name in made:
        key = listed.key_of(name)
        if key and key not in used:
            listed.remove_category(key)


def _save_model_rows(prefs, model, items, going=()) -> str:
    """One model's appended rows, their files and the rows they replace, as ONE change; why not."""
    from amaze.core import library_db
    reason = library_db.why_refused(prefs, model.DB_FILENAME)
    if reason:
        return reason
    held = library_db.guard_of(prefs)
    trash, taken = None, {}
    if going:
        trash, taken = model._unlist_for_delete(going)    # the model's own delete; it stages every row
    else:
        with library_db.library_for(prefs).holding():
            model._stage_rows(model._doc())
    for _model, asset, _entry, _row, _written in items:
        if usd_files.gets_one(model.DB_FILENAME, asset.renderer):    # no package holds one
            usd_files.note(prefs, model.DB_FILENAME, asset.mat_id, usd_files.entry())

    def files(change):
        if trash is not None:
            trash(change)
        for _model, asset, _entry, _row, written in items:
            asset_record.add_staged(change, held, written, {
                asset_record.METADATA: json.loads(json.dumps(asset.get_as_dict()))})
    saved = None
    try:
        saved = library_db.save(prefs, model.DB_FILENAME, also=files)
    finally:
        if going and not saved:
            model._restore_unsaved_removals(going, taken)    # nothing on disk changed
    if not saved:
        return library_db.why_not_saved(saved, model.DB_FILENAME)
    model.relist_kept(taken)
    return ""


def _replaced(model, items) -> list:
    """`(row, record)` of every other asset in the model sharing a restored entry's curated tag."""
    tags = {str(row.get("curated") or "") for _model, _asset, _entry, row, _written in items}
    tags.discard("")
    fresh = {id(asset) for _model, asset, _entry, _row, _written in items}
    return [(at, asset) for at, asset in enumerate(model.assets)
            if id(asset) not in fresh and str(asset._extra.get("curated") or "") in tags]


def _commit_assets(prefs, staged, summary, restore: bool = False) -> None:
    """Save each model's rows and files once, then the saved ones' notes; failed rows are removed."""
    pages = {}
    by_model = {}
    for item in staged:
        by_model.setdefault(id(item[0]), []).append(item)
    for items in by_model.values():
        model = items[0][0]
        going = _replaced(model, items) if restore else []
        try:
            reason = _save_model_rows(prefs, model, items, going)
            saved = not reason
        except Exception as exc:                          # noqa: BLE001
            debug.event("packages", "entry not imported", error=str(exc),
                        name=model.DB_FILENAME)
            reason = str(exc)
            saved = None    # raised mid-save: a journal may name its files, so they stay the guard's
        if not saved:
            summary["problems"].extend("%s: %s" % (item[1].name or "?", reason) for item in items)
            for _model, asset, _entry, _row, written in reversed(items):
                if saved is not None:
                    asset_record.discard(written)
                model._remove_unsaved_record(asset)
                material.release_asset_dir(prefs, model.DB_FILENAME, asset.mat_id)
            summary["refused"] += len(items)
            continue
        summary["replaced"] += len(going)
        for _model, asset, entry, _row, _written in items:
            model.rebase_content(asset.mat_id)    # saved now
            page = entry.get("note") or {}
            section = str(entry.get("section") or "")
            if page.get("items"):
                pages[notes.note_key(section, asset.mat_id)] = page["items"]
            summary["imported"] += 1
            summary["saved"].append(str(asset.mat_id))
    if not pages:
        return
    try:    # the assets are already saved - a failed note write must not recount them as refused
        written = notes.set_notes(prefs, pages)
    except Exception as exc:                          # noqa: BLE001
        debug.event("packages", "note not written", error=str(exc), names=sorted(pages))
        written = False
    if not written:
        summary["problems"].append(messages.PACKAGE_COMMENTS_NOT_WRITTEN % ", ".join(
            str(item[1].name or "?") for items in by_model.values() for item in items
            if notes.note_key(str(item[2].get("section") or ""), item[1].mat_id) in pages))


def _import_asset(models, categories, prefs, bundle, entry, summary, made):
    """One asset entry's row and files staged, unsaved; a category it makes goes into `made`."""
    section = str(entry.get("section") or "")
    model, listed = models.get(section), categories.get(section)
    if model is None or listed is None:
        summary["skipped"] += 1
        return
    row = stored.brought_row(dict(entry.get("record") or {}), model.DB_FILENAME)
    row.pop("id", None)
    names = material.category_names(row.get("categories"))
    made.extend((listed, name) for name in names if not listed.key_of(name))
    row["categories"] = [listed.check_add_category(name)    # the category it names, made if new
                         for name in names]
    asset = model._asset_from_row(row)
    pictures = entry.get("comment_pictures") or {}
    own = (material.claim_asset_dir(prefs, model.DB_FILENAME, asset.mat_id, asset.name)
           if model.DB_FILENAME in library_files.ASSET_SECTIONS or entry.get("files") or pictures
           else "")
    targets = model.asset_files(asset.mat_id)
    record = b""    # the builder's member, read into `<id>.json` rather than written as a file
    written = []    # (asset_record.TAKE, target, scratch) and the record: committed with the row
    try:
        for kind, arcname in (entry.get("files") or {}).items():
            if kind == RECORD_KIND:
                record = _small_member(bundle, arcname)
                continue
            target = targets.get(kind)
            if not target:
                continue
            written.append(_staged_member(bundle, arcname, target))
        for token, arcname in (entry.get("textures") or {}).items():
            if not own or not str(token).startswith(texstore.OWN_PREFIX):
                raise PackageError("not a texture of the material's own: %r" % token)
            target = texstore.resolve(str(token), prefs, own)
            hostos.contained_join(own, os.path.relpath(target, own))    # PathOutsideBase on `..`: refused
            written.append(_staged_member(bundle, arcname, target))
        for src, arcname in pictures.items():
            name = _picture_name(src)
            if not own or not name:
                raise PackageError("not a picture of the asset's own comments: %r" % src)
            written.append(_staged_member(bundle, arcname, hostos.contained_join(
                own, library_files.COMMENT_FOLDER, name)))
        written.extend(_staged_builder(model, asset.mat_id, record))
    except BaseException:
        asset_record.discard(written)
        material.release_asset_dir(prefs, model.DB_FILENAME, asset.mat_id)
        raise
    model._append_record(asset)
    return model, asset, entry, row, written


def _staged_member(bundle, member, target) -> tuple:
    """`member` written whole into a scratch beside `target`, staged to replace it on commit."""
    def write(scratch):
        with open(scratch, "wb") as handle:
            copy_member(bundle, member, handle)
    return asset_record.staged_write(target, write)


BUILDER_MEMBER_MAX = 16 * 1024 * 1024    # a builder is text; anything larger is not one


def _small_member(bundle, member) -> bytes:
    """A builder member's bytes, read through a bounded stream; PackageError past the bound."""
    with bundle.open(member) as source:
        raw = source.read(BUILDER_MEMBER_MAX + 1)
    if len(raw) > BUILDER_MEMBER_MAX:
        raise PackageError("%s is too large to be a builder" % member)
    return raw


def _staged_builder(model, mat_id, record: bytes) -> list:
    """The asset's `<id>.json`, with the builder the package's member holds, in this Amaze's format."""
    if model.DB_FILENAME not in library_files.ASSET_SECTIONS:
        return []
    try:
        document = json.loads(record.decode("utf-8-sig")) if record else {}
    except ValueError as exc:
        debug.event("packages", "builder member unreadable", error=str(exc))
        document = {}
    if stored.format_of(document) > asset_record.FORMAT:
        raise PackageError(messages.SAVED_BY_NEWER)
    if document and stored.before_2_0(stored.RECORD, document):    # an empty one has no builder to read
        raise PackageError(messages.LIBRARY_BEFORE_2_0)
    document = stored.brought(stored.RECORD, document, model.preferences.dir, model.DB_FILENAME)
    builder = asset_record.builder_section(document.get(asset_record.BUILDER)) \
        if isinstance(document, dict) else {}
    sections = {asset_record.BUILDER: builder} if builder else {}
    return [(asset_record.RECORD, asset_record.path_for(
        model.preferences, mat_id, model.DB_FILENAME), sections)]


def _import_file(prefs, bundle, entry, summary) -> None:
    """One plain-file entry into `<library>/import/` at a free name; refused, no folder it made stays."""
    folder = os.path.join(prefs.dir, "import")
    made = material.first_missing(folder)
    target = hostos.free_name(folder, os.path.basename(str(entry.get("name") or "package_file")))
    try:
        asset_record.commit_staged_files(prefs, [_staged_member(bundle, entry["arc"], target)])
    except BaseException:
        if made:
            material.release_folders(made)
        raise
    summary["files"] += 1


def _arcs(entry) -> list:
    """The members one entry writes: a file entry its `arc`, an asset entry its files and pictures."""
    if entry.get("type") == "file":
        return [entry.get("arc")]
    return [arc for key in MEMBER_MAPS for arc in (entry.get(key) or {}).values()]


def _verify(bundle, entries) -> list:
    """Every member of `entries` an open bundle lacks, one sentence each; [] means none is missing."""
    problems = []
    held = set(bundle.namelist())
    for entry in entries:
        for arc in _arcs(entry):
            if arc and arc not in held:
                problems.append("missing member %s" % arc)
    return problems


def verify_package(path: str) -> list:
    """Missing members, one sentence each, opening the file once; [] means none is missing."""
    with open_bundle(path) as bundle:
        return _verify(bundle, manifest_from(bundle, path).get("entries", ()))
