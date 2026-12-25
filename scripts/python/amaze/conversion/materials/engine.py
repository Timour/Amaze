"""Every material conversion, via MaterialX, the intermediate step. ▸p/one-engine-shared-base"""

from __future__ import annotations

import hou

from amaze.conversion.materials import Converted, ConversionReport
from amaze.conversion.materials.renderer_api import api, apis
from amaze.core import renderers
from amaze.render import nodes

INTERMEDIATE = renderers.INTERMEDIATE.key
UNWIRED = ("the surface output is not wired, so this material renders black until "
           "it is connected by hand")


def why_not(source, target) -> str:
    """Which renderer's plugin is missing to make a `target` of a `source` material, or ""."""
    for each in (api(source), api(target)):
        if not each.available():
            return ("%s isn't loaded in this Houdini, so the conversion "
                    "can't run" % renderers.label(each.name))
    return ""


def convert_one(item, _stopped, target, opened, keep):
    """The Conversion Engine's call: `opened(item)` gives (node, network, name), `keep` takes the copy."""
    with opened(item) as (container, parent, name):
        made = convert(container, item.form, target, parent, name, item.notes)
        return keep(item, made) if made.shader is not None else None


def convert(container, source, target, parent, name, report=None) -> Converted:
    """`container`, a `source` material, rebuilt as `target` under `parent`, via MaterialX."""
    report = report if report is not None else ConversionReport(name)
    reading, writing, intermediate = api(source), api(target), apis()[INTERMEDIATE]

    def read_into_materialx():
        return intermediate.build(parent, name, lambda builder: reading.to_materialx(
            container, builder, report))._replace(report=report)

    if writing is intermediate:
        return _said_unwired(read_into_materialx(), report)
    with hou.undos.disabler():    # the MaterialX step is scaffolding: a copy the writers start from
        if reading is intermediate:
            middle, read = hou.copyNodesTo((container,), parent)[0], True
        else:
            built = read_into_materialx()
            middle, read = built.builder, built.shader is not None
    try:
        if not read:
            return Converted(None, None, False, report)
        with hou.undos.disabler():
            intermediate.for_writers(middle, report)
        made = writing.from_materialx(middle, parent, name, report)
    finally:
        with hou.undos.disabler():
            middle.destroy()
    if made.builder is not None:
        nodes.name_after_material(made.builder, name)
    return _said_unwired(made, report)


def _said_unwired(made: Converted, report) -> Converted:
    """`made`, its report saying it renders black when its surface output is not wired."""
    if made.shader is not None and not made.wired and UNWIRED not in report.skipped:
        report.skip(UNWIRED)
    return made
