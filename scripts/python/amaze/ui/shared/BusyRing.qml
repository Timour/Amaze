// A ring of spokes, frame QML T50: it turns for work going on, or pulses in one colour for waiting work.
import QtQuick

Item {
    id: root

    property var drawn: ({})    // `amazetheme.drawn_busy_ring`
    property bool turning: false    // it turns; otherwise it stands still and pulses
    property int step: 0    // the pane's `busyStep`
    readonly property color bright: root.drawn.bright
    readonly property color dark: root.drawn.dark
    readonly property real fit: root.width / root.drawn.box
    readonly property int first: root.drawn.direction * Math.floor(root.step / root.drawn.spokeSteps)    // the bright spoke
    // the pulse's way from bright, 0, to dark, 1
    readonly property real dimmed: Math.abs(2 * (root.step % root.drawn.pulseSteps) / root.drawn.pulseSteps - 1)

    function fade(spoke) {    // how far `spoke`, clockwise from the top, is past the bright one: 0 to 1
        const count = root.drawn.count
        return ((spoke - root.first) % count + count) % count / count
    }
    function shade(part) {    // the colour `part` of the way from bright to dark
        return Qt.rgba(root.bright.r + (root.dark.r - root.bright.r) * part,
                       root.bright.g + (root.dark.g - root.bright.g) * part,
                       root.bright.b + (root.dark.b - root.bright.b) * part, 1)
    }

    height: width
    Repeater {
        model: root.drawn.count
        Rectangle {
            id: spoke
            required property int index
            objectName: "spoke"
            x: (root.width - width) / 2
            width: root.drawn.spokeWidth * root.fit
            height: root.drawn.spokeLength * root.fit
            radius: root.drawn.spokeRadius * root.fit
            antialiasing: true
            color: root.shade(root.turning ? root.fade(index) : root.dimmed)
            transform: Rotation {    // about the ring's centre
                origin.x: spoke.width / 2
                origin.y: root.height / 2
                angle: 360 / root.drawn.count * spoke.index
            }
        }
    }
}
