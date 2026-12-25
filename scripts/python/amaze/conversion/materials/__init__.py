"""Material converters, via MaterialX, and what a caller needs of them that is no conversion."""

from __future__ import annotations

from typing import NamedTuple

from amaze.conversion.materials.report import ConversionReport, summary  # noqa: F401 - for the callers

RENDERS = "mtlx"    # a MaterialX shader's render mask ▸r/collect-render-mask


class Converted(NamedTuple):
    """A build's or conversion's result; `wired` False renders black; a build has no report."""

    builder: object
    shader: object
    wired: bool
    report: ConversionReport = None
