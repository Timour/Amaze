// Every click in Amaze's QML: it takes the press, so Qt sends no hover while the button is down.
import QtQuick

TapHandler {
    gesturePolicy: TapHandler.WithinBounds    // as Houdini's own parts; a release inside is the click
}
