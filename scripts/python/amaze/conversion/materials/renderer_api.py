"""Each renderer's API: its plugin, its builder and its form in /stage. ▸p/one-engine-shared-base"""

from __future__ import annotations

import importlib

import hou

from amaze.conversion.materials import Converted
from amaze.core import renderers

API_MODULES = tuple(renderer.converter for renderer in renderers.ALL)


class RendererAPI:
    """The calls every renderer answers; the engine asks nothing else of one."""

    name = ""    # the renderer value records store

    def available(self) -> bool:
        """Whether this Houdini has the renderer's plugin loaded."""
        raise NotImplementedError

    def build(self, parent, name, produce) -> Converted:
        """This renderer's builder built by `nodes.build_material` around `produce(builder)`."""
        raise NotImplementedError

    def to_materialx(self, container, builder, report):
        """Inside a MaterialX `builder`: (shader, displacement) for this renderer's `container`."""
        raise NotImplementedError

    def from_materialx(self, container, parent, name, report) -> Converted:
        """This renderer's material for the MaterialX `container`, built under `parent`."""
        raise NotImplementedError

    def for_solaris(self, container, without: list):
        """`container` for a LOP material library, a classic one rebuilt; `without` gets what it lost."""
        return container

    def classic_into(self, parent, classic):
        """A `classic` container's copy inside the LOP material library `parent`, ready for it."""
        return self.for_solaris(hou.copyNodesTo((classic,), parent)[0], [])


_registry: dict = {}


def apis() -> dict:
    """Each renderer's API by stored name, in menu order, imported on first use."""
    if not _registry:
        for module_name in API_MODULES:
            module = importlib.import_module("amaze.conversion.materials." + module_name)
            _registry[module.API.name] = module.API
    return _registry


def api(renderer):
    """The API for a stored renderer value; None if none."""
    return apis().get(renderer)


def ready_for_solaris(container, renderer, without: list):
    """`container`, a `renderer` material, as a LOP material library renders it; see `for_solaris`."""
    each = api(renderer)
    return each.for_solaris(container, without) if each is not None else container
