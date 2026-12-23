"""DialogWindow: Amaze's separate dialog windows, made as Houdini makes its own windows."""

import math

from PySide6 import QtCore, QtQml

from amaze import amazetheme
from amaze.core import debug
from amaze.helpers import fonts
from hutil.qt.common import qmlviews    # Houdini's own QML windows' base ▸r/qml-widget-blackout

_open: dict = {}    # the one open window of each kind, by its class
FORM_WORDS = {"section": amazetheme.LABEL_SECTION, "name": amazetheme.LABEL_NAME,    # AssetForm's labels
              "category": amazetheme.LABEL_CATEGORY, "language": amazetheme.LABEL_LANGUAGE,
              "tags": amazetheme.LABEL_TAGS, "importAs": amazetheme.LABEL_IMPORT_AS}


def menu_rows(choices, current: str) -> tuple:
    """(key, name) `choices` as a `MenuBox`'s rows, and the row `current` is on, else the first."""
    keys = [key for key, _shown in choices]
    rows = [{"text": shown, "value": key} for key, shown in choices]
    return rows, keys.index(current) if current in keys else (0 if keys else -1)


class DialogState(qmlviews.SharedState):
    """What a dialog window's QML reads, its `question`, and its ends: OK or Apply with an answer."""

    question: dict = {}    # what the window opens with; each kind names its own fields
    tipsShown: bool = True    # the asking pane's, followed while the window is open
    tipDelay: int = 0    # the asking pane's, followed with `tipsShown`
    _asker = None    # the pane state whose tooltip settings this window follows

    answered = QtCore.Signal("QVariant")    # OK, with what the window's QML hands on
    applied = QtCore.Signal("QVariant")    # Apply, with the same: the window stays open

    def follow_tips(self, asker) -> None:
        """`asker`'s Show Tooltips and Tooltip Delay, now and at each change Preferences applies."""
        self._asker = asker
        asker.tipsShownChanged.connect(self._take_tips)    # Qt ends both with this state
        asker.tipDelayChanged.connect(self._take_tips)
        self._take_tips()

    def _take_tips(self) -> None:
        self.tipsShown = self._asker.tipsShown
        self.tipDelay = self._asker.tipDelay

    def refused(self, answer) -> bool:
        """Whether the kind refuses `answer`, having said why; the window then stays as it is."""
        return False

    def reasked(self, question: dict) -> None:
        """The asker's reply to an Apply, a new `question` the kind then shows."""
        self.question = question

    @QtCore.Slot("QVariant")
    def accept(self, answer) -> None:
        """OK: the window closes, then its asker gets `answer`, a JavaScript object as a dict."""
        answer = answer.toVariant() if isinstance(answer, QtQml.QJSValue) else answer
        if not self.refused(answer):
            self.answered.emit(answer)

    @QtCore.Slot("QVariant")
    def apply(self, answer) -> None:
        """Apply: the asker gets `answer` and the window stays open."""
        answer = answer.toVariant() if isinstance(answer, QtQml.QJSValue) else answer
        if not self.refused(answer):
            self.applied.emit(answer)

    @QtCore.Slot()
    def reject(self) -> None:
        """Cancel, as Esc and the window's own close: it closes and its asker gets None."""
        self.windowCloseRequested.emit()


class ScreenView(qmlviews.BaseQmlView):
    """Houdini's QML window with `screenRoom`, its screen's usable height: a `MenuBox` list's limit."""

    screenRoomChanged = QtCore.Signal()
    _watched = None    # the screen whose usable height is followed

    def __init__(self, **kwargs) -> None:
        super().__init__(**kwargs)
        self.screenChanged.connect(self._follow)
        self._follow(self.screen())

    def _follow(self, screen) -> None:
        if self._watched is not None:
            self._watched.availableGeometryChanged.disconnect(self.screenRoomChanged)
        self._watched = screen
        if screen is not None:
            screen.availableGeometryChanged.connect(self.screenRoomChanged)
        self.screenRoomChanged.emit()

    def _room(self) -> int:
        return self._watched.availableGeometry().height() if self._watched is not None else 0

    screenRoom =QtCore.Property(int, _room, notify=screenRoomChanged)

    def setupEngine(self) -> None:
        """The font definition for the window's QML."""
        fonts.hand_to(self.engine())


class DialogWindow(ScreenView):
    """A dialog window, each kind a subclass naming its QML and width: not modal, one open per kind."""

    STATE = DialogState    # what the kind's QML reads: a kind with more to show names its own
    _content_height = 0.0    # the QML's own height, in design px, once it has loaded
    _then = None    # the asker's, called once at the close
    _answer = None    # OK's answer; any other close leaves None, a Cancel

    def __init__(self, title: str, question: dict, then) -> None:
        super().__init__(state=self.STATE(question=question))
        self._then = then
        self.sharedState().setParent(self)    # deleted by Qt with the window, on the main thread
        self.sharedState().answered.connect(self._accept)
        self.sharedState().applied.connect(self._apply)
        self.setTitle(title)

    @classmethod
    def ask(cls, owner, title: str, question: dict, then) -> "DialogWindow":
        """`question` in this kind, replacing an open one: `then` at each Apply, once at the close."""
        shown = _open.get(cls)
        if shown is not None:
            try:
                shown.close()    # its asker's Cancel, as Houdini's Create Asset replaces its open window
            except RuntimeError:    # deleted already
                pass
        window = _open[cls] = cls(title, question, then)
        window.sharedState().follow_tips(owner)
        owner.destroyed.connect(window.close)    # it never outlives the pane it answers
        owner.library_switching.connect(window.close)    # nor its library: a Cancel, as at a close
        window.show()    # as Houdini shows its Preferences window
        window.raise_()
        window.requestActivate()
        return window

    def setupEngine(self) -> None:
        """Followed from before the QML loads, so its first height sizes the window."""
        super().setupEngine()
        self.sharedState().contentHeightChanged.connect(self._fit_height)

    def unscaledDefaultSize(self) -> QtCore.QSize:
        """The kind's width, and its content's height, as Houdini's Create Asset window follows it."""
        return QtCore.QSize(self.DEFAULT_SIZE.width(),
                            math.ceil(self._content_height) or self.DEFAULT_SIZE.height())

    def _fit_height(self, height: float) -> None:
        self._content_height = height
        self.resize(self.width(), self.scaledDefaultSize().height())

    def _accept(self, answer) -> None:
        self._answer = answer
        self.close()

    @debug.guarded("DialogWindow.apply")
    def _apply(self, answer) -> None:
        reply = self._then(answer) if self._then is not None else None
        if reply is not None:    # the asker's new question: the window stays open on it
            self.sharedState().reasked(reply)

    def closeEvent(self, event) -> None:
        super().closeEvent(event)
        if _open.get(type(self)) is self:
            del _open[type(self)]
        self.deleteLater()    # as Houdini's windows do: Qt deletes it, on the main thread

    def event(self, event) -> bool:
        """After Qt's close has hidden the window, its asker gets the answer: a window it opens is on top."""
        closing = event.type() == QtCore.QEvent.Type.Close
        done = super().event(event)
        if closing and event.isAccepted():
            self._hand_on()
        return done

    @debug.guarded("DialogWindow.answer")
    def _hand_on(self) -> None:
        then, self._then = self._then, None
        if then is not None:
            then(self._answer)
