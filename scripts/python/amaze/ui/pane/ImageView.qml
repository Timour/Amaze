// The image view: one picture in the grid's area, zoomed and panned as Houdini's colour dialog does.
import QtQuick
import QtQuick.Shapes
import QtQuick.Window
import houdini.pluto
import houdini.ui

Item {
    id: root

    objectName: "imageView"
    property string source: ""    // the engine's picture as a url, "" while the file is read
    property int turn: 1    // its file's rotation flag, 1 to 8: the stored picture is drawn turned by it
    property var histogram: ({})    // the engine's `imageHistogram`: each row's steps, 0 to 1
    property bool histogramShown: false    // the histogram in the picture's place, the picture kept below
    property string caption: ""    // the shown file's name and size, written up the histogram's left edge
    readonly property var drawn: SharedState.histogram    // QML V01B's bands and label, V01's and V01B's buttons
    readonly property color chip: Qt.alpha(Theme.surfaceLowest, 0.7)    // the zoom's chip; both buttons are one
    readonly property var plate: ({rest: [root.chip, "transparent"], hover: [root.chip, root.drawn.hoverBorder]})
    property color ground: "black"
    readonly property bool hotkeysFirst: true    // Amaze's hotkeys before any key handling here
    // design px a screen pixel: at this scale one picture pixel covers one screen pixel
    readonly property real pixel: 1 / (SharedState.uiScale * Screen.devicePixelRatio)
    readonly property real zoom: picture.factor / root.pixel    // 1 is 100%
    readonly property real most: 64
    property bool whole: true    // shown whole, so a resize fits it again; a zoom in or a pan ends it

    function fitted() {    // design px a picture pixel with the whole picture as large as the area takes
        return Math.min(root.width / picture.implicitWidth, root.height / picture.implicitHeight)
    }
    function home() {    // the whole picture, centred, as large as the area takes
        if (picture.status !== Image.Ready || picture.implicitWidth <= 0 || picture.implicitHeight <= 0)
            return
        picture.factor = root.fitted()
        picture.x = (root.width - picture.implicitWidth * picture.factor) / 2
        picture.y = (root.height - picture.implicitHeight * picture.factor) / 2
        root.whole = true
    }
    function fits(factor) {    // whether the picture at this factor fits the area, to within Qt's qFuzzyCompare
        const least = root.fitted()
        return (factor - least) * 1e12 <= least
    }
    function zoomAt(x, y, scale) {    // zoom so that the picture point under (x, y) stays under it, never below whole
        const next = Math.min(root.most * root.pixel, scale)
        if (root.fits(next)) {
            root.home()
            return
        }
        picture.x = x - (x - picture.x) * next / picture.factor
        picture.y = y - (y - picture.y) * next / picture.factor
        picture.factor = next
        root.whole = false
    }
    function resized() {    // a picture shown whole, or one that now fits the area, is fitted again
        if (root.whole || root.fits(picture.factor))
            root.home()
    }

    clip: true
    onWidthChanged: root.resized()
    onHeightChanged: root.resized()

    Rectangle {
        anchors.fill: parent
        color: root.ground
    }
    Item {    // the picture as shown: its place, its zoom, and its shape once turned
        id: picture

        property real factor: 1.0    // design px a picture pixel
        readonly property int status: stored.status
        readonly property bool lying: root.turn > 4    // stored a quarter turned: its width is shown as its height

        implicitWidth: lying ? stored.implicitHeight : stored.implicitWidth
        implicitHeight: lying ? stored.implicitWidth : stored.implicitHeight
        transform: Scale {
            xScale: picture.factor
            yScale: picture.factor
        }
        onStatusChanged: root.home()    // another picture, or the same one a quarter turned, opens whole
        onImplicitWidthChanged: root.home()
        onImplicitHeightChanged: root.home()

        Image {    // the pixels as the file stores them, mirrored and rotated as its flag says
            id: stored

            anchors.centerIn: parent
            asynchronous: false    // the engine's picture, handed over on the main thread
            cache: false    // no decoded picture is kept
            mipmap: true    // a picture shown smaller than it is, without shimmer
            smooth: root.zoom < 1    // at 100% and above each picture pixel is a sharp square
            source: root.source
            mirror: [2, 4, 5, 7].includes(root.turn)    // flag by flag as OpenImageIO turns ▸r/image-view-reads
            rotation: [0, 0, 180, 180, 90, 90, 270, 270][root.turn - 1] ?? 0
        }
    }
    MouseArea {    // left or middle drag pans, right drag zooms about the press, the wheel about the pointer
        property real pressX: 0
        property real pressY: 0
        property real startX: 0    // the picture's place, or its scale, at the press
        property real startY: 0
        property real startScale: 1
        property int held: Qt.NoButton    // the one button a drag follows

        anchors.fill: parent
        enabled: !root.histogramShown    // the picture under the histogram keeps its zoom and place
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
        onDoubleClicked: mouse => {    // a left double-click shows the grid again, as G does
            if (mouse.button === Qt.LeftButton)
                SharedState.toggleImageView()
        }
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
    Rectangle {    // QML V01B: the histogram in the picture's place, each row of counts one band of one line
        id: bands

        readonly property real across: width / root.drawn.width    // the drawn layout scaled to fit the view
        readonly property real down: height / root.drawn.height

        objectName: "histogramView"
        anchors.fill: parent
        visible: root.histogramShown
        color: root.drawn.ground
        Repeater {
            model: root.drawn.bands
            Item {    // a band: its row's steps as a line, and a line across at half its height
                id: band

                required property var modelData
                readonly property string row: modelData.name
                readonly property var steps: root.histogram[modelData.name] ?? []    // none for a grey picture

                x: modelData.left * bands.across
                y: modelData.top * bands.down
                width: (root.drawn.width - modelData.left - modelData.right) * bands.across
                height: modelData.height * bands.down
                Rectangle {
                    y: band.modelData.marker * bands.down - height / 2    // centred on the line, as Figma strokes one
                    width: band.width
                    height: root.drawn.lineWidth
                    color: root.drawn.markerColour
                }
                Shape {
                    anchors.fill: parent
                    preferredRendererType: Shape.CurveRenderer
                    ShapePath {
                        strokeColor: band.modelData.colour
                        strokeWidth: root.drawn.lineWidth
                        fillColor: "transparent"
                        PathPolyline {
                            path: band.steps.map((tall, at) => Qt.point(
                                at * band.width / Math.max(1, band.steps.length - 1), band.height * (1 - tall)))
                        }
                    }
                }
            }
        }
        Label {    // the file's name and size, turned to read up the left edge from its drawn box's foot
            readonly property var box: root.drawn.label
            readonly property real foot: (box.y + box.height) * bands.down

            objectName: "histogramLabel"
            x: (box.x + box.width / 2) * bands.across - width / 2
            y: foot - width / 2 - height / 2    // turned about its middle, its end stands at the foot
            width: Math.min(implicitWidth, foot)
            rotation: -90
            text: root.caption
            elide: Text.ElideMiddle
            color: root.drawn.labelColour
            font.pixelSize: root.drawn.labelSize
        }
    }
    Label {    // the zoom, as Houdini's image viewers write it
        anchors.right: parent.right
        anchors.bottom: parent.bottom
        anchors.margins: 8
        visible: picture.status === Image.Ready && !root.histogramShown
        padding: 4
        text: Math.round(root.zoom * 100) + "%"
        background: Rectangle {
            radius: 4
            color: root.chip
        }
    }
    component ChipButton: ToolbarButton {    // drawn as the zoom's chip, at its frame's top right
        node: drawn.node
        art: drawn.art
        plate: root.plate
        anchors.right: parent.right
        anchors.rightMargin: drawn.right
        y: drawn.top
        onClicked: SharedState.toggleHistogram()
    }
    ChipButton {    // QML V01's button: the histogram in the picture's place
        objectName: "histogramButton"
        drawn: root.drawn.open
        visible: !root.histogramShown && picture.status === Image.Ready
        tip: SharedState.tips.showHistogram
    }
    ChipButton {    // QML V01B's close button: the picture again, at the zoom it had
        objectName: "histogramClose"
        drawn: root.drawn.close
        visible: root.histogramShown
        tip: SharedState.tips.hideHistogram
    }
}
