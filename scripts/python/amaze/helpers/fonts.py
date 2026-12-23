"""The Font Engine: the families every text Amaze draws asks for. ▸r/qml-default-family"""

from PySide6 import QtCore

INTERFACE_FAMILY = "Lato"    # the one Houdini's QML parts write inside themselves, Preferences' among them
CODE_FAMILY = "SideFX Source Code Pro"


class Fonts(QtCore.QObject):
    """What a view's QML reads as `AmazeFont`: the interface family and the code family."""

    def __init__(self, parent: QtCore.QObject) -> None:
        super().__init__(parent)
        self._interface, self._code = INTERFACE_FAMILY, CODE_FAMILY

    interfaceFamily = QtCore.Property(str, lambda self: self._interface, constant=True)
    codeFamily = QtCore.Property(str, lambda self: self._code, constant=True)


def hand_to(engine) -> None:
    """Give `engine`'s QML `AmazeFont`, before it loads; the engine is its parent, so it stays valid."""
    engine.rootContext().setContextProperty("AmazeFont", Fonts(engine))
