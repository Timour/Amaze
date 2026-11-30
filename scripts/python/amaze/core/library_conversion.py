"""The only module that knows format 3: the builder an old package's members hold."""

import json
import re

from amaze.core import asset_record, debug

OLD_MEMBER_KINDS = ("builder", "interface", "stamp", "tile_icon", "capture")    # an old package's

_CREATE_NODE = re.compile(rb'createNode\(\s*[\'"]([^\'"]+)[\'"]')


def interface_type(raw: bytes) -> str:
    """The builder type a format 3 `.interface` creates first, or ""."""
    match = _CREATE_NODE.search(raw or b"")
    return match.group(1).decode("utf-8", "replace") if match else ""


def builder_from_bytes(raw: bytes, interface, stale: bool = False, where: str = "") -> dict:
    """The builder section from `.builder.json`'s bytes; `interface()` returns `.interface`'s."""
    data = {}
    if raw:
        try:
            data = json.loads(raw.decode("utf-8-sig"))
        except ValueError as exc:
            debug.event("convert", "builder sidecar unreadable", path=where, error=str(exc))
            data = {}
        if not isinstance(data, dict) or "dialog_script" not in data:
            debug.event("convert", "builder sidecar has the wrong shape", path=where)
            data = {}
    found = asset_record.builder_section(dict(data, interface=data.get("dialog_script"))) \
        if data else {}
    if not found.get("type") or stale:    # re-saved by an Amaze that wrote no sidecar
        typed = interface_type(interface())
        if typed:
            found = dict(found or {"interface": "", "values": {}}, type=typed)
    return found


def builder_from_members(held: dict) -> dict:
    """The builder in a package's members: a new `json`, else format 3's `builder`/`interface`."""
    if held.get("json"):
        try:
            document = json.loads(held["json"].decode("utf-8-sig"))
        except (ValueError, AttributeError) as exc:
            debug.event("packages", "builder member unreadable", error=str(exc))
            document = {}
        found = asset_record.builder_section((document or {}).get(asset_record.BUILDER)) \
            if isinstance(document, dict) else {}
        if found:
            return found
    return builder_from_bytes(held.get("builder", b""), lambda: held.get("interface", b""))

