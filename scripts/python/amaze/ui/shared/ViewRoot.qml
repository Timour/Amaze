// The top part of the pane and of every window. An Item: Qt crashes on macOS as it deletes a Control there.
import QtQuick
import QtQuick.Templates as T

Item {
    default property alias parts: family.data    // what the pane or the window shows

    T.Control {    // hands its font down to every control in it
        id: family
        anchors.fill: parent
        font.family: AmazeFont.interfaceFamily
    }
}
