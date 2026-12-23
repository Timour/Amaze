// The Format window: one format picked in its menu; OK or Return hands it on, Cancel or Esc not.
import QtQuick
import QtQuick.Layouts
import houdini.pluto
import houdini.ui
import "../shared"

DialogRoot {
    id: root

    answer: box.currentValue

    RowLayout {
        width: parent.width
        spacing: 8

        AmazeText {
            text: "Format"
            color: Theme.label
        }
        MenuBox {
            id: box
            Layout.fillWidth: true
            textRole: "text"
            valueRole: "value"
            model: SharedState.question.rows
            currentIndex: SharedState.question.row
            onEntered: root.accept()
            Component.onCompleted: box.forceActiveFocus()    // the keys go to the menu
        }
    }
}
