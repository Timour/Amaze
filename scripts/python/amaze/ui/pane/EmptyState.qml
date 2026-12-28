// The grid's empty state: the engine's words and their button, in the middle of the grid's area.
import QtQuick
import houdini.ui
import "../shared"

Column {
    id: root

    readonly property var drawn: SharedState.empty    // `amazetheme.drawn_empty_state`, off QML E06

    visible: SharedState.emptyHeadline !== ""
    spacing: drawn.gap

    AmazeText {
        width: root.width
        horizontalAlignment: Text.AlignHCenter
        wrapMode: Text.Wrap
        size: Typography.large
        font.bold: true
        text: SharedState.emptyHeadline
    }
    AmazeText {
        width: root.width
        visible: text !== ""
        horizontalAlignment: Text.AlignHCenter
        wrapMode: Text.Wrap
        color: Theme.secondarySurfaceFg    // E06's grey, by Houdini's own role
        text: SharedState.emptySentence
    }
    AmazeButton {
        anchors.horizontalCenter: parent.horizontalCenter
        visible: text !== ""
        text: SharedState.emptyButton
        onClicked: SharedState.pressEmptyButton()
    }
}
