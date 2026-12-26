"""The Conversion Engine: one entry point, route table and loop for every kind. ▸o/conversion"""

from __future__ import annotations

import importlib
import sys
from typing import Callable, NamedTuple

from amaze.conversion import pictures, stored
from amaze.core import debug, renderers

PICTURE, MATERIAL, MATERIAL_FILE, LIBRARY = "picture", "material", "material file", "library"    # kinds
FILE, RENDER, TILE, PNG = "file", "render", "tile", "png"    # a picture's forms, with the file formats'
USD, MTLX = "usd", "mtlx"    # a material file's forms; a material's are the renderers' keys
ASSET, NETWORK = "asset", "network"    # a library's asset, from its saved nodes to its `<id>.usd`
_FORMATS = tuple(fmt.key for fmt in pictures.FORMATS)
_RENDERERS = tuple(renderer.key for renderer in renderers.ALL)


class Route(NamedTuple):
    """`kind` from any of `sources` to any of `targets`, by `module`'s `convert_one`."""

    kind: str
    sources: tuple
    targets: tuple
    module: str    # imported on first use, so this module and its callers need no Houdini
    houdini: bool    # the module needs Houdini
    plugins: bool = False    # it needs a plugin too: the module's `why_not` says which is missing


ROUTES = (
    Route(PICTURE, (FILE,), (TILE,), "pictures.file_to_tile", houdini=False),
    Route(PICTURE, (FILE,), _FORMATS, "pictures.picture_format", houdini=False),
    Route(PICTURE, (RENDER,), (PNG,), "pictures.render_to_tile", houdini=True),
    Route(MATERIAL, _RENDERERS, _RENDERERS, "materials.engine", houdini=True, plugins=True),
    Route(MATERIAL_FILE, (USD,), (MTLX,), "materials.usd_to_mtlx", houdini=False),
    Route(MATERIAL_FILE, (MTLX,), (renderers.INTERMEDIATE.key,), "materials.mtlx_to_nodes", houdini=True),
    Route(LIBRARY, stored.FORMS, (stored.CURRENT,), "stored.library", houdini=False),
    Route(ASSET, (NETWORK,), (USD,), "stored.asset_usd", houdini=True),
)


class Stopped(Exception):
    """The one stop signal raised from inside: the item in work did not fail, and none follows."""


class Refused(Exception):
    """The item cannot be converted, for the reason in its text; nothing of it was begun."""


class Item(NamedTuple):
    """One thing to convert: what its module reads, the form it has, its name and its report."""

    source: object
    form: str
    name: str
    notes: object = None    # what its module says about it while it works, kept when it fails


class Request(NamedTuple):
    """Convert `items` of `kind` to `to`; `options` go to the route's module as they are."""

    kind: str
    items: list
    to: str
    options: dict


class Outcome(NamedTuple):
    """One item's result: `made`, or None with `why`; `unfinished`: it broke, which is no verdict."""

    made: object
    why: str = ""
    unfinished: bool = False


class Result(NamedTuple):
    """The outcomes in the items' order; `stopped`: the items after the last one were not begun."""

    outcomes: list
    stopped: bool


def _route(kind: str, form: str, to: str) -> Route | None:
    return next((route for route in ROUTES if route.kind == kind and form in route.sources
                 and to in route.targets), None)


def _module(route: Route):
    return importlib.import_module("amaze.conversion." + route.module)


def targets(kind: str) -> tuple:
    """Every form a `kind` can become, in menu order."""
    return tuple(target for route in ROUTES if route.kind == kind for target in route.targets)


def has_route(kind: str, form: str, to: str) -> bool:
    """Whether a `form` becomes `to` at all, the plugins it needs loaded or not."""
    return form != to and _route(kind, form, to) is not None


def why_not(kind: str, form: str, to: str) -> str:
    """Why a `form` cannot become `to` in this session, or "" when it can."""
    if form == to:
        return "the %s is already %s" % (kind, renderers.label(to))
    route = _route(kind, form, to)
    if route is None:
        return "%s %ss have no conversion to %s" % (renderers.label(form), kind, renderers.label(to))
    return _module(route).why_not(form, to) if route.plugins else ""


def convert_one(kind: str, item: Item, to: str, options: dict, stopped: Callable | None = None):
    """One item in the caller's own work: what was made or None; Refused, Stopped or its own error."""
    reason = why_not(kind, item.form, to)
    if reason:
        raise Refused(reason)
    return _module(_route(kind, item.form, to)).convert_one(
        item, stopped or (lambda: False), to, **options)


def convert(request: Request, tell: Callable | None = None, stopped: Callable | None = None) -> Result:
    """Each item in turn: `tell(done, total, name)` before it, `stopped()` asked between items."""
    outcomes = []
    try:
        for item in request.items:
            if stopped is not None and stopped():
                return Result(outcomes, True)
            if tell is not None:
                tell(len(outcomes), len(request.items), item.name)
            outcomes.append(_outcome(item, request, stopped))
    except Exception as exc:                                  # noqa: BLE001 - a stop, or raised again
        if not _is_stop(exc):
            raise
        return Result(outcomes, True)
    return Result(outcomes, False)


def _outcome(item: Item, request: Request, stopped: Callable | None) -> Outcome:
    """One item's `convert_one` as an outcome, so that a failure does not stop the others."""
    try:
        return Outcome(convert_one(request.kind, item, request.to, request.options, stopped))
    except Refused as refused:
        return Outcome(None, str(refused))
    except Exception as exc:                                  # noqa: BLE001 - one item fails, no other
        if _is_stop(exc):
            raise
        debug.exception("conversion", exc, kind=request.kind, item=item.name, to=request.to)
        return Outcome(None, str(exc), True)


def _is_stop(exc: Exception) -> bool:
    """Whether `exc` is a stop: ours, or Houdini's Esc, which is an ordinary exception."""
    return isinstance(exc, (Stopped, getattr(sys.modules.get("hou"), "OperationInterrupted", Stopped)))
