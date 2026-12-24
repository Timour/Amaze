"""Comments: one page per asset or file, in the `comments` section of the database it belongs to."""

from __future__ import annotations

import functools
import os
import uuid

from amaze.core import debug, documents, guard, library_db, library_files, material, texstore
from amaze.helpers import hostos

SECTION = "comments"
KINDS = ("text", "todo", "image")    # the item kinds this Amaze shows and edits

DATABASE_OF = {    # a note key's section prefix -> the database its comments are stored in
    "material": library_files.MATERIALS,
    "cop": library_files.NODES,
    "code": library_files.CODE,
    "gradient": library_files.COLORS,
    "file": library_files.FILES,
}


def note_key(section: str, ident) -> str:
    """The key for one asset's or file's comments: `<section>:<id-or-file-key>`."""
    return "%s:%s" % (section, ident)


def _split(key: str) -> tuple:
    """(database, key in it) for a note key; two empty strings for a key of no known section."""
    section, _sep, ident = str(key).partition(":")
    return DATABASE_OF.get(section, ""), ident


def normalise_items(items) -> list:
    """The valid text, todo and image items, each with its own id and author; others dropped."""
    kept, ids = [], set()
    for item in items if isinstance(items, list) else []:
        if not isinstance(item, dict):
            continue
        kind = item.get("t")
        if kind == "todo":
            label = item.get("label", "")
            if not isinstance(label, str) or not label.strip():
                continue
            one = {"t": "todo", "label": label.strip(), "done": bool(item.get("done", False))}
        elif kind == "image":
            src = item.get("src", "")
            if not isinstance(src, str) or not src.strip():
                continue    # an image with no src is dropped ▸p/comment-images
            fallback = item.get("text", "")
            one = {"t": "image", "src": src.strip(),
                   "text": fallback if isinstance(fallback, str) else ""}
        elif kind == "text":
            text = item.get("text", "")
            if not isinstance(text, str) or not text.strip():
                continue
            one = {"t": "text", "text": text}
        else:
            continue
        one["id"] = str(item.get("id") or "")
        if not one["id"] or one["id"] in ids:    # an id names one item: a second one is new
            one["id"] = uuid.uuid4().hex
        ids.add(one["id"])
        one["author"] = str(item.get("author") or "")
        kept.append(one)
    return kept


def _document(preferences, database: str):
    return library_db.document(preferences, database)


def takes_change(preferences, key: str, tell: bool = False) -> bool:
    """Whether the page of `key` can be changed now, by its database's write gate; `tell` says why not."""
    database, _ident = _split(key)
    return bool(database) and library_db.accepts(preferences, database, tell)


def _items(preferences, key: str) -> list:
    """The items of one page that are tables; a page of any other shape has none."""
    database, ident = _split(key)
    page = _document(preferences, database).get(SECTION, ident) if database else None
    items = page.get("items") if isinstance(page, dict) else None
    return [item for item in items if isinstance(item, dict)] if isinstance(items, list) else []


def note_for(preferences, key: str) -> dict:
    """One page, `{"items": [...]}` - {} when it has none."""
    items = _items(preferences, key)
    return {"items": [dict(item) for item in items]} if items else {}


def has_note(preferences, key: str) -> bool:
    """Whether this asset or file has a comment; cheap enough per repaint."""
    return bool(_items(preferences, key))


def _newer(item: dict) -> bool:
    """Whether an item is of a kind only a newer Amaze knows: kept as it is, never edited here."""
    kind = item.get("t")
    return isinstance(kind, str) and bool(kind) and kind not in KINDS


def _by_id(items) -> dict:
    return {str(item.get("id")): item for item in items}


def _stage(held, ident: str, items, read=None) -> bool:
    """Put a page into a document; with `read`, only what its saver changed ▸r/comment-save-stale"""
    author = held.user()
    if not author or not held.writable:
        return False
    stored = [item for item in ((held.get(SECTION, ident) or {}).get("items") or [])
              if isinstance(item, dict)]
    was = _by_id(item for item in (stored if read is None else read)    # what the saver had
                 if isinstance(item, dict) and not _newer(item))
    mine = {}
    for item in normalise_items([dict(item) for item in (items or [])
                                 if isinstance(item, dict)]):
        same = was.get(item["id"])
        if same is not None:    # edited or not: its author, and fields only a newer Amaze knows
            item = dict(same, **dict(item, author=str(same.get("author") or "")))
        else:    # a new item: an imported one keeps its author, a typed one is the user's
            item["author"] = item["author"] or author
        mine[item["id"]] = item
    merged = documents.merge_table(mine, _by_id(stored), was, None)
    kept = [merged[key] for key in mine if key in merged]
    for at, old in enumerate(stored):    # an item the saver never had stays, after its neighbour
        key = str(old.get("id"))
        if key in merged and key not in mine:
            before = {str(one.get("id")) for one in stored[:at]}
            kept.insert(max((n + 1 for n, one in enumerate(kept) if str(one.get("id")) in before),
                            default=0), merged[key])
    if not kept:
        if held.get(SECTION, ident) is not None:
            held.drop(SECTION, ident)
        return True
    held.put(SECTION, ident, {"items": kept})
    return True


def set_note(preferences, key: str, items: list) -> bool:
    """Store one page; an empty page removes it. Whether the database accepted it."""
    database, ident = _split(key)
    if not database:
        return False
    return _stage(_document(preferences, database), ident, items)


def set_notes(preferences, pages: dict, read=None) -> bool:
    """Store many pages, `{key: items}`, as one change per database; `read[key]` as in `_stage`."""
    taken = True
    held = library_db.library_for(preferences)
    touched = set()
    with held.holding():
        for key, items in (pages or {}).items():
            database, ident = _split(key)
            if not database:
                continue
            taken = _stage(_document(preferences, database), ident, items,
                           (read or {}).get(key)) and taken
            touched.add(database)
    for database in touched:
        taken = bool(library_db.save(preferences, database)) and taken
    return taken


def _shown(library: guard.Guard, database: str, ident: str, page) -> set:
    """The library-relative path of each picture `page` shows; none outside the library."""
    prefix = next((name for name, one in DATABASE_OF.items() if one == database), "")
    found = set()
    for item in normalise_items(page.get("items")) if isinstance(page, dict) else ():
        path = image_path(library.dir, note_key(prefix, ident), item["src"]) \
            if item["t"] == "image" else ""
        if path and library.inside(path):
            found.add(library.inside(path))
    return found


def pictures_shown(library: guard.Guard, database: str, document: dict) -> set:
    """The library-relative path of each picture the comments in one database's document show."""
    return set().union(*(_shown(library, database, ident, page)
                         for ident, page in (document.get(SECTION) or {}).items()))


def pictures_follow(held):
    """`also` for a save: a picture no comment shows is trashed, one shown again comes back."""
    if SECTION not in held.kind.sections:
        return None
    pages = [ident for ident in held.changed(SECTION)    # a deleted asset's folder is trashed whole
             if held.name == library_files.FILES or held.get("assets", ident) is not None]
    if not pages:
        return None

    shown_on = functools.partial(_shown, held.guard, held.name)

    def follow(change):
        now = {ident: shown_on(ident, held.get(SECTION, ident)) for ident in pages}
        shown = set().union(*now.values())
        dropped = set().union(*(shown_on(ident, held.was(SECTION, ident))
                                for ident in pages)) - shown
        for ident, page in held.table(SECTION).items():    # read only while a picture was dropped
            if not dropped:
                break
            dropped -= shown_on(ident, page)    # another page still shows it: kept
        for relative in sorted(dropped):
            if os.path.isfile(held.guard._relative(relative)):
                change.trash(relative)
        for ident in pages:
            for relative in now[ident]:
                kept = "" if os.path.exists(held.guard._relative(relative)) \
                    else held.guard.in_trash(relative)    # taken out, then put back by an undo
                if kept:
                    change.move(kept, relative)
    return follow


def copy_image_into_library(preferences, source: str, key: str) -> str:
    """Copy image `source` into the comments folder of the asset `key` names, or of Files; its src."""
    library = str(getattr(preferences, "dir", "") or "")
    database, ident = _split(key)
    if not library or not database or not source or not os.path.isfile(source):
        return ""
    name = uuid.uuid4().hex + (os.path.splitext(source)[1].lower() or ".png")
    try:
        held = library_db.guard_of(preferences)
        if database == library_files.FILES:
            src = relative = "%s/%s/%s" % (library_files.FILES_FOLDER, library_files.COMMENT_FOLDER, name)
        else:
            row = _document(preferences, database).get("assets", ident) or {}
            folder = material.folder_in(library, database, ident, row.get("name", ""))
            relative = held.inside(os.path.join(folder, library_files.COMMENT_FOLDER, name))
            src = texstore.OWN_PREFIX + library_files.COMMENT_FOLDER + "/" + name
        with open(source, "rb") as handle:
            data = handle.read()
        change = held.change(library_db.user(preferences))
        change.put_file(relative, data)
        change.commit()
    except (OSError, hostos.PathOutsideBase, guard.Refused) as exc:
        debug.event("notes", "image not copied", source=source, error=str(exc))
        return ""
    return src


def image_path(library_dir: str, key: str, src: str) -> str:
    """A comment picture's file, in its asset's folder for `$AMAZEASSET/`; "" for one outside."""
    if not src or os.path.isabs(src) or ".." in src.replace("\\", "/").split("/"):
        return ""
    folder, parts = library_dir or "", [src]
    if src.startswith(texstore.OWN_PREFIX):
        database, ident = _split(key)
        if not database or not material.is_safe_asset_id(ident):
            return ""
        folder, parts = (material.listed_dir(library_dir, database, ident),
                         src[len(texstore.OWN_PREFIX):].split("/"))
    try:    # Windows: `/x` is not isabs from Python 3.13 and `Z:` restarts a join ▸r/isabs-rooted
        return hostos.contained_join(folder, *parts)
    except hostos.PathOutsideBase:
        return ""
