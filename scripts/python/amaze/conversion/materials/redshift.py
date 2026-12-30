"""Redshift through the engine: its two converters, unchanged, behind the one API."""

from __future__ import annotations

from amaze.conversion.materials import redshift_reader, redshift_writer, renderer_api
from amaze.core import renderers
from amaze.render import nodes


class RedshiftAPI(renderer_api.RendererAPI):
    """Reads with `redshift_reader`, writes with `redshift_writer`."""

    name = renderers.REDSHIFT.key

    def available(self) -> bool:
        """Both containers the converters read and write can be made here."""
        return all(nodes.node_type_available(name) for name in (
            renderers.REDSHIFT.classic_container, renderers.REDSHIFT.usd_builder))

    def build(self, parent, name, produce):
        return nodes.build_material(parent, name, redshift_writer.make_redshift_builder, produce)

    def to_materialx(self, container, builder, report):
        return redshift_reader.convert_redshift_container(container, builder, report)

    def from_materialx(self, container, parent, name, report):
        return redshift_writer.convert_karma_builder(container, parent, name, report=report)

    def for_solaris(self, container, without):
        return redshift_writer.upgrade_to_usd_builder(container, without)


API = RedshiftAPI()
