"""The Conversion Engine: one test per requirement in docs/requirements/conversion-engine.md."""

import contextlib
import os
import unittest
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6 import QtWidgets

_app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])

import hou  # noqa: E402

from amaze import conversion  # noqa: E402
from amaze.conversion.materials import Converted, ConversionReport, engine  # noqa: E402
from amaze.conversion.pictures import file_to_tile  # noqa: E402
from amaze.helpers import helpers  # noqa: E402
from amaze.tests import test_support  # noqa: E402
from amaze.utils import rc_calls  # noqa: E402

TARGET = "Redshift"


class EngineTest(unittest.TestCase):
    """The entry point over the material route, its plugins reported loaded and its walker replaced."""

    def setUp(self):
        self.opened, self.breaks = [], {}    # the items begun; name -> what its conversion raises
        for patcher in (test_support.plugins_loaded(TARGET),
                        mock.patch.object(engine, "convert", self.converted)):
            patcher.__enter__()
            self.addCleanup(patcher.__exit__, None, None, None)

    def converted(self, _container, _source, _target, parent, name, report=None):
        """A copy is begun in `parent`, when there is one, before the conversion can break."""
        copy = parent.createNode("subnet", name) if parent is not None else name
        if name in self.breaks:
            raise self.breaks[name]
        return Converted(copy, copy, True, report)

    def request(self, *names, form="Karma", to=TARGET):
        @contextlib.contextmanager
        def opened(item):
            self.opened.append(item.name)
            yield None, None, item.name
        return conversion.Request(
            conversion.MATERIAL, [conversion.Item(None, form, name) for name in names], to,
            {"opened": opened, "keep": lambda _item, made: made.builder})

    def test_ce01_an_item_that_fails_is_its_own_outcome_and_the_others_are_converted(self):
        self.breaks["b"] = RuntimeError("boom")
        self.assertEqual(([("a", "", False), (None, "boom", True), ("c", "", False)], False),
                         conversion.convert(self.request("a", "b", "c")))
        with mock.patch.object(file_to_tile, "convert_image",
                               side_effect=[OSError("unreadable"), ("image", False)]):
            outcomes = conversion.convert(conversion.Request(
                conversion.PICTURE, [conversion.Item(name, conversion.FILE, name) for name in "ab"],
                conversion.TILE, {"size": 64})).outcomes
        self.assertEqual([(None, "unreadable", True), ("image", "", False)], outcomes)

    def test_ce02_a_refused_item_has_its_reason_and_nothing_of_it_is_begun(self):
        for form, to in (("Karma", "Karma"), ("", TARGET), ("Karma", "Octane")):    # Octane is not loaded
            with self.subTest(form=form, to=to):
                why = conversion.why_not(conversion.MATERIAL, form, to)
                self.assertTrue(why, "premise: it can be converted")
                self.assertEqual([(None, why, False)],
                                 conversion.convert(self.request("a", form=form, to=to)).outcomes)
        self.assertEqual([], self.opened, "work was begun on a refused item")

    def test_ce03_a_stop_ends_the_loop_between_items_and_keeps_what_was_made(self):
        def told(done, _total, _name):
            if done == 1:
                raise conversion.Stopped()

        self.breaks["esc"] = hou.OperationInterrupted()    # Houdini's Esc, while an item is converted
        for how, names, signals in (
                ("asked between items", "abc", {"stopped": lambda: len(self.opened) == 1}),
                ("by the progress", "abc", {"tell": told}),
                ("inside an item", ("a", "esc", "c"), {})):
            with self.subTest(how):
                self.opened = []
                self.assertEqual(([("a", "", False)], True),
                                 conversion.convert(self.request(*names), **signals))
                self.assertNotIn("c", self.opened)
        with self.subTest("the node menu keeps the first copy and leaves no half of the second"):
            network = hou.node("/obj").createNode("matnet", "ce03")
            self.addCleanup(test_support.drop_node, network)
            self.breaks["b_redshift"] = hou.OperationInterrupted()
            items = [conversion.Item(network.createNode("subnet", name), "Karma", name, ConversionReport(name))
                     for name in "abc"]
            before = {node.name() for node in network.children()}
            result, copies = rc_calls._copies(items, TARGET, TARGET, False)
            self.assertTrue(result.stopped)
            self.assertEqual((["a_redshift"], {"a_redshift"}),
                             ([copy.name() for copy in copies.values()],
                              {node.name() for node in network.children()} - before))

    def test_ce04_progress_names_each_item_before_it_begins_and_houdinis_pop_up_takes_it(self):
        told = []
        with helpers.batch_operation("Converting") as step:
            def tell(*state):
                told.append(state + (list(self.opened),))
                step(*state)
            conversion.convert(self.request("a", "b"), tell=tell)
        self.assertEqual([(0, 2, "a", []), (1, 2, "b", ["a"])], told)

    def test_ce05_one_item_in_a_callers_own_work_gives_what_was_made_or_raises_its_own_error(self):
        def one(name, to=TARGET):
            request = self.request(name, to=to)
            return conversion.convert_one(request.kind, request.items[0], request.to, request.options)

        self.assertEqual("a", one("a"))
        self.opened = []
        with self.assertRaises(conversion.Refused) as refused:
            one("a", to="Octane")    # not loaded
        self.assertEqual((conversion.why_not(conversion.MATERIAL, "Karma", "Octane"), []),
                         (str(refused.exception), self.opened), "(the reason; the work begun)")
        for error in (hou.OperationFailed("broke"), hou.OperationInterrupted(), conversion.Stopped()):
            self.breaks["b"] = error
            with self.subTest(type(error).__name__), self.assertRaises(type(error)) as raised:
                one("b")
            self.assertIs(error, raised.exception)

    def test_ce06_every_converter_is_a_route_and_every_route_has_its_converter(self):
        package = os.path.dirname(conversion.__file__)
        converters = set()
        for part in ("pictures", "materials", "stored"):
            for name in os.listdir(os.path.join(package, part)):
                if name.endswith(".py"):
                    with open(os.path.join(package, part, name), encoding="utf-8") as handle:
                        if "\ndef convert_one(" in handle.read():
                            converters.add("%s.%s" % (part, name[:-3]))
        self.assertEqual(converters, {route.module for route in conversion.ROUTES})
        for route in conversion.ROUTES:
            with self.subTest(route.module):
                self.assertEqual(route.plugins, hasattr(conversion._module(route), "why_not"))


if __name__ == "__main__":
    unittest.main()
