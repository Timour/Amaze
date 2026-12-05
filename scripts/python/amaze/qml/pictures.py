"""StatePictures: a QML image provider whose pictures its state gives on the main thread."""

import itertools

from PySide6 import QtCore, QtGui, QtQml, QtQuick

_shown = itertools.count(1)    # every picture url's number, so no two urls are the same


def url(provider: str, picture) -> str:
    """A url of its own for `picture` under `provider`, so the QML reads it again; "" for None."""
    return "image://%s/%d" % (provider, next(_shown)) if picture is not None else ""


class StatePictures(QtQuick.QQuickImageProvider):
    """A picture the state gives on the main thread, kept nowhere; `give()` or `picture(key)` finds it."""

    def __init__(self, state, give=lambda: None) -> None:
        super().__init__(QtQml.QQmlImageProviderBase.ImageType.Image)
        self._state, self._give = state, give    # give(): the one picture this provider shows

    def picture(self, key: str):
        """The QImage for `key`, or None."""
        return self._give()

    def requestImage(self, key: str, size: QtCore.QSize, requested: QtCore.QSize) -> QtGui.QImage:
        try:
            image = self.picture(key)
        except (RuntimeError, ValueError):    # the pane closed, or a url not made by this pane
            image = None
        if image is None or image.isNull():    # a null image is an error in the QML log: a clear dot instead
            image = QtGui.QImage(1, 1, QtGui.QImage.Format.Format_ARGB32_Premultiplied)
            image.fill(QtCore.Qt.GlobalColor.transparent)
        elif requested.isValid() and (image.width() > requested.width() or image.height() > requested.height()):
            image = image.scaled(requested, QtCore.Qt.AspectRatioMode.KeepAspectRatio,
                                 QtCore.Qt.TransformationMode.SmoothTransformation)
        size.setWidth(image.width())
        size.setHeight(image.height())
        return image
