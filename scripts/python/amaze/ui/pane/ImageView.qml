// The image view: one picture in the grid's area, zoomed and panned as Houdini's colour dialog does.
import QtQuick
import QtQuick.Window
import houdini.pluto
import houdini.ui

Item {
    id: root

    objectName: "imageView"
    property string source: ""    // the engine's picture as a url, "" while the file is read
    property color ground: "black"
    readonly property bool hotkeysFirst: true    // Amaze's hotkeys before any key handling here
    // design px a screen pixel: at this scale one picture pixel covers one screen pixel
    readonly property real pixel: 1 / (SharedState.uiScale * Screen.devicePixelRatio)
    readonly property real zoom: picture.factor / root.pixel    // 1 is 100%
    readonly property real least: 0.01
    readonly property real most: 64
    property bool whole: true    // shown whole, so a resize fits it again; a zoom or pan ends it

    function home() {    // the whole picture, centred, as large as the area takes
        if (picture.status !== Image.Ready || picture.implicitWidth <= 0 || picture.implicitHeight <= 0)
            return
        picture.factor = Math.min(root.width / picture.implicitWidth, root.height / picture.implicitHeight)
        picture.x = (root.width - picture.implicitWidth * picture.factor) / 2
        picture.y = (root.height - picture.implicitHeight * picture.factor) / 2
        root.whole = true
    }
    function zoomAt(x, y, scale) {    // zoom so that the picture point under (x, y) stays under it
        const next = Math.max(root.least, Math.min(root.most, scale / root.pixel)) * root.pixel
        picture.x = x - (x - picture.x) * next / picture.factor
        picture.y = y - (y - picture.y) * next / picture.factor
        picture.factor = next
        root.whole = false
    }

    clip: true
    onWidthChanged: if (root.whole) root.home()
    onHeightChanged: if (root.whole) root.home()

    Rectangle {
        anchors.fill: parent
        color: root.ground
    }
    Image {
        id: picture

        property real factor: 1.0    // design px a picture pixel

        asynchronous: false    // the engine's picture, handed over on the main thread
        cache: false    // no decoded picture is kept
        mipmap: true    // a picture shown smaller than it is, without shimmer
        smooth: root.zoom < 1    // at 100% and above each picture pixel is a sharp square
        source: root.source
        transform: Scale {
            xScale: picture.factor
            yScale: picture.factor
        }
        onStatusChanged: if (status === Image.Ready) root.home()
    }
    MouseArea {    // left or middle drag pans, right drag zooms about the press, the wheel about the pointer
        property real pressX: 0
        property real pressY: 0
        property real startX: 0    // the picture's place, or its scale, at the press
        property real startY: 0
        property real startScale: 1
        property int held: Qt.NoButton    // the one button a drag follows

        anchors.fill: parent
        acceptedButtons: Qt.LeftButton | Qt.MiddleButton | Qt.RightButton
        cursorShape: held === Qt.RightButton ? Qt.SizeVerCursor
                     : held !== Qt.NoButton ? Qt.SizeAllCursor : Qt.ArrowCursor
        onPressed: mouse => {
            root.forceActiveFocus(Qt.MouseFocusReason)
            if (held !== Qt.NoButton)
                return
            held = mouse.button
            pressX = mouse.x
            pressY = mouse.y
            startX = picture.x
            startY = picture.y
            startScale = picture.factor
        }
        onReleased: mouse => {
            if (mouse.button === held)
                held = Qt.NoButton
        }
        onCanceled: held = Qt.NoButton
        onPositionChanged: mouse => {
            if (held === Qt.RightButton) {    // right or up zooms in, 0.5% a pixel, as Houdini's
                const moved = (mouse.x - pressX) + (pressY - mouse.y)
                root.zoomAt(pressX, pressY, startScale * Math.pow(1.005, moved))
            } else if (held !== Qt.NoButton) {
                picture.x = startX + mouse.x - pressX
                picture.y = startY + mouse.y - pressY
                root.whole = false
            }
        }
        onWheel: wheel => {    // 10% a notch, as Houdini's; a trackpad's finer steps in proportion
            if (held === Qt.NoButton)
                root.zoomAt(wheel.x, wheel.y, picture.factor * Math.pow(1.1, wheel.angleDelta.y / 120))
        }
    }
    Label {    // the zoom, as Houdini's image viewers write it
        anchors.right: parent.right
        anchors.bottom: parent.bottom
        anchors.margins: 8
        visible: picture.status === Image.Ready
        padding: 4
        text: Math.round(root.zoom * 100) + "%"
        background: Rectangle {
            radius: 4
            color: Qt.alpha(Theme.surfaceLowest, 0.7)
        }
    }
}
