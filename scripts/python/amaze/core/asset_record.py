"""The only module that reads and writes an asset's `<id>.json`: its metadata and its builder."""

import contextlib
import json
import threading

from amaze import messages
from amaze.conversion import stored
from amaze.core import debug, guard, material
from amaze.helpers import hostos

FORMAT = stored.STORES[stored.RECORD]
METADATA = "metadata"    # the row as its database holds it: what a lost database is rebuilt from
BUILDER = "builder"    # the container's type, its interface as a dialog script, its changed values
NAMES = "category_names"    # {id: name} of the row's categories, so a rebuild keeps their names
SECTIONS = (METADATA, BUILDER, NAMES)

LOCK = threading.RLock()    # two writers share the file: the asset save and the metadata writer


def path_for(preferences, mat_id, section: str) -> str:
    """The asset's `<id>.json` in its section's folder; PathOutsideBase for an unsafe id."""
    return material.payload_path(preferences, mat_id, material.RECORD_SUFFIX, section)


def load(path: str, older: bool = False) -> tuple:
    """(document, error, bytes): absent is ({}, "", None); OSError when held; `older`: read too."""
    found = hostos.peer_read(path)
    if found.verdict == hostos.PEER_IN_USE:
        raise found.exc    # there, but not to be opened now: not damage, and never written over
    if found.verdict == hostos.PEER_UNREADABLE:
        debug.event("library", "asset record corrupt - read as empty", file=path,
                    error=found.error)
        return {}, found.error, found.raw
    if found.verdict == hostos.PEER_ABSENT:
        return {}, "", None
    written = stored.format_of(found.document)
    if stored.before_2_0(stored.RECORD, found.document):
        return {}, messages.LIBRARY_BEFORE_2_0, found.raw
    if written > FORMAT or written < FORMAT and not older:    # only the conversion reads an older one
        return {}, messages.SAVED_BY_NEWER if written > FORMAT else messages.SAVED_BY_OLDER, found.raw
    return found.document, "", found.raw


def other_format(path: str) -> str:
    """Why the record at `path` is refused for its format alone; "" for any other record or none."""
    why = unreadable(path)
    return why if why in (messages.SAVED_BY_NEWER, messages.SAVED_BY_OLDER,
                          messages.LIBRARY_BEFORE_2_0) else ""


def checked(path: str) -> dict:
    """`read` for what is written from it: Refused when it does not read, OSError when it is held."""
    document, why, _raw = load(path)
    if why:
        raise guard.Refused(why)
    return sections_of(document)


def read(path: str) -> dict:
    """{metadata, builder}, each a dict, empty where absent; never raises into an import."""
    try:
        document = load(path)[0]
    except OSError as exc:
        debug.event("library", "asset record held - read as empty", file=path, error=str(exc))
        document = {}
    return sections_of(document)


def sections_of(document: dict) -> dict:
    """A record's sections, each a dict, empty where absent."""
    return {name: dict(document[name]) if isinstance(document.get(name), dict) else {}
            for name in SECTIONS}


def encode(document: dict) -> bytes:
    """The file's bytes, one spelling on every OS: the versions compare them."""
    return (json.dumps(document, indent=1, sort_keys=True) + "\n").encode("utf-8")


def put_sections(change, held, path: str, sections: dict) -> bool:
    """The record at `path` with `sections` replaced, checked against its read; False if same."""
    for section in sections:
        if section not in SECTIONS:
            raise ValueError("an asset record has no %r section" % section)
    found, why, raw = load(path)
    if why:    # an unreadable record is never written over: its metadata is the database's backup
        raise ValueError("%s does not read (%s), so it is not written over" % (path, why))
    document = dict(found)
    for section, data in sections.items():
        if data:
            document[section] = data
        else:
            document.pop(section, None)
    return put(change, path, document, raw)


def put(change, path: str, document: dict, raw) -> bool:
    """The whole record at `path`, checked against `raw`, the bytes it was read as; False if same."""
    data = encode(dict(document, format=FORMAT))
    if data == raw:
        return False
    change.put_file(change.guard.relative(path), data, was=raw)
    return True


def unreadable(path: str) -> str:
    """Why an existing record is refused; `""` when it reads, is absent, or is held a moment."""
    try:
        return load(path)[1]
    except OSError:    # held: a write of it raises, so its change waits for the next save
        return ""


TAKE, RECORD, TRASH = "take", "record", "trash"    # (TAKE, target, written), (RECORD, path, sections), (TRASH, path, None)


def staged_write(target: str, write) -> tuple:
    """`write(scratch)` fills a scratch beside `target`, staged as (TAKE, target, scratch)."""
    hostos.check_sandbox(target)
    material.make_folders(target)
    scratch = hostos.unique_scratch(target)
    try:
        write(scratch)
    except BaseException:
        hostos.discard_scratch(scratch)
        raise
    return (TAKE, target, scratch)


def add_staged(change, held, staged: list, sections=None) -> None:
    """Each staged file into `change`; `sections` fills these sections of every record."""
    for kind, target, what in staged:
        if kind == RECORD:
            put_sections(change, held, target, dict(what, **(sections or {})))
        elif kind == TRASH:
            change.trash(held.relative(target))
        else:
            change.take(held.relative(target), what)


def discard(staged: list) -> None:
    """Remove the written files a staged save leaves when its commit fails."""
    for kind, _target, what in staged:
        if kind == TAKE:
            hostos.discard_scratch(what)


@contextlib.contextmanager
def discarded_on_failure(changes: list, staged: list, claimed=()):
    """Its body commits `staged` in the last of `changes`; failing, they and empty `claimed` go."""
    try:
        yield
    except BaseException as exc:
        if not (changes and changes[-1].journaled):    # a written journal finishes it at the next open
            discard(staged)
            for folder in claimed:    # the asset folders the staging made
                material.release_folders(folder)
        if isinstance(exc, (guard.Refused, ValueError)):    # a refusal reads as a failed write
            raise OSError(str(exc)) from exc
        raise


def commit_staged_files(preferences, staged: list) -> None:
    """Commit an asset's staged files as one change, its row unchanged; OSError when it fails."""
    from amaze.core import library_db
    held, made = library_db.guard_of(preferences), []

    def attempt():    # a record that moved under it is read again
        made.append(held.change(library_db.user(preferences)))
        with LOCK:
            add_staged(made[-1], held, staged)
            made[-1].commit()
    with discarded_on_failure(made, staged):
        guard.retried(attempt)


def builder_section(found: dict) -> dict:
    """`found` in the section's shape; {} for none; a type that is not a string becomes empty."""
    if not isinstance(found, dict) or not found:
        return {}
    values = found.get("values")
    kind, script = found.get("type"), found.get("interface")
    return {"type": kind if isinstance(kind, str) else "",
            "interface": script if isinstance(script, str) else "",
            "values": dict(values) if isinstance(values, dict) else {}}


def saved_builder(preferences, mat_id, section: str) -> dict:
    """The asset's builder from its `<id>.json`; {} when it has none or the path is refused."""
    try:
        path = path_for(preferences, mat_id, section)
    except (hostos.PathOutsideBase, TypeError, KeyError) as exc:
        debug.event("import", "builder path refused", mat_id=str(mat_id)[:120], error=str(exc))
        return {}
    return builder_section(read(path)[BUILDER])
