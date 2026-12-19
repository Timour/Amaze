"""The Format window: one file format picked in a menu, a dialog window like the Name window."""

from PySide6 import QtCore

import amaze
from amaze import amazetheme
from amaze.qml import dialog_window

FORMAT_QML = amaze.package_file("ui", "dialogs", "FormatWindow.qml")


class FormatWindow(dialog_window.DialogWindow):
    """The Format window: the Format menu, OK and Cancel."""

    SOURCE_URL = QtCore.QUrl.fromLocalFile(FORMAT_QML).toString()
    DEFAULT_SIZE = QtCore.QSize(amazetheme.SAVE_WIDTH, 0)    # D13's width; as tall as its content
    MINIMUM_SIZE = QtCore.QSize(amazetheme.SAVE_WIDTH, 0)


def ask(owner, title: str, choices, current: str, then) -> FormatWindow:
    """The Format window on `current`: `then(the key picked)` once, None for Cancel."""
    rows, row = dialog_window.menu_rows(choices, current)
    return FormatWindow.ask(owner, title, {"rows": rows, "row": row},
                            lambda key: then(None if key is None else str(key)))
