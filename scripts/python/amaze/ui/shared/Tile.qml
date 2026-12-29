// A tile as T01 and QML T20-T26 draw it, no tooltip: picture, name, subtitle, strip, buttons, marks.
import QtQuick
import houdini.pluto
import houdini.ui

Item {
    id: root

    required property int index
    required property var model    // the row's roles by name: display, tileSubtitle, picture, the buttons'
    property bool selected: false
    property var drawn: ({})    // `drawn_tile`: T01's spacing, the strip, the mark gap, the renderer icons
    property var badges: []    // `badge_rows`: the section's buttons on the picture
    // its marks on the second line, right to left, each `right` px inside the picture's right edge
    property var lineMarks: []
    property real nameHeight: 15    // the two lines' heights, by the font, as the cell reserves them
    property real subtitleHeight: 15
    property string iconsOpen: ""    // the button whose favourite icons are open over the picture, "" for none
    signal clicked(int modifiers)    // the user's click on the tile, away from a button
    signal doubleClicked()
    signal badgeClicked(string name)
    signal dragged(int modifiers)    // a press on the tile moved past the drag distance
    signal iconPicked(string icon)
    signal iconsClosed()    // the release of a press on the open icons

    readonly property real side: width - 2 * root.drawn.pad    // the picture's side; the card is as wide
    readonly property real sidePixels: root.side * SharedState.uiScale * Screen.devicePixelRatio    // on screen
    readonly property real textTop: root.drawn.pad + root.side + root.drawn.img_text_gap
    readonly property real lineBottom: root.textTop + root.nameHeight + root.drawn.line_gap + root.subtitleHeight
    readonly property var picture: root.model.picture || ({})
    readonly property string pictureUrl: root.picture.url || ""
    readonly property string rendering: root.model.rendering || ""    // `core/renders.py`'s state of its picture
    readonly property string subtitle: root.model.tileSubtitle || ""
    readonly property string categoryColor: root.model.categoryColor || ""    // asked for once
    readonly property color selection: root.categoryColor || Theme.highlightSurface    // a selected tile's colour
    readonly property bool darkText: root.selected && root.categoryColor !== ""    // on a light label colour
        && 0.2126 * root.selection.r + 0.7152 * root.selection.g + 0.0722 * root.selection.b > 0.45
    readonly property color selectionFg: root.darkText ? Theme.surfaceLowest : Theme.highlightSurfaceFg

    function place(edge, inset, size) {    // a button's offset in the picture: from its edge, or from the middle
        return edge === "end" ? root.side - size - inset : edge === "centre" ? (root.side - size) / 2 + inset : inset
    }
    function iconsBadgeAt(at) {    // the shown button under `at` in the tile that offers favourite icons, or ""
        for (let i = 0; buttons.item && i < buttons.item.count; i++) {
            const badge = buttons.item.itemAt(i)
            if (badge.visible && badge.modelData.icons?.offered && badge.contains(root.mapToItem(badge, at.x, at.y)))
                return badge.modelData.name
        }
        return ""
    }
    function onIcons(at) {    // `at` in the tile is on its open favourite icons
        return icons.item !== null && icons.item.contains(root.mapToItem(icons.item, at.x, at.y))
    }

    HoverHandler {
        id: hover
    }
    Click {    // it takes the press, so a badge's own click is not also a click on the tile
        id: tap
        onTapped: root.clicked(point.modifiers)
        onDoubleTapped: root.doubleClicked()
    }
    DragOut {    // past the drag distance it takes the press from the tap: no click
        id: drag
        onStarted: (at, modifiers) => root.dragged(modifiers)
    }

    Rectangle {    // a selected tile's label colour, else Houdini's selection, around its picture and under its text
        anchors.fill: parent
        visible: root.selected
        color: root.selection
    }
    Rectangle {    // the card under the picture and both lines
        x: root.drawn.pad
        y: root.drawn.pad
        width: root.side
        height: root.textTop + root.nameHeight + root.drawn.line_gap + root.subtitleHeight
                + root.drawn.bottom_pad - root.drawn.pad
        color: Theme.surfaceLowest    // as the ground under a thumbnail in Houdini's Node Info
        Rectangle {    // the text's part of it is the selection's colour on a selected tile
            y: root.side
            width: parent.width
            height: parent.height - root.side
            visible: root.selected
            color: root.selection
        }
    }
    Rectangle {    // the category's colour under the picture, as T20 draws it; a selected tile is that colour
        x: root.drawn.pad
        y: root.drawn.pad + root.side
        width: root.side
        height: root.drawn.strip
        visible: !root.selected && root.categoryColor !== ""
        color: root.categoryColor || "transparent"
    }

    Loader {    // the picture's square: only the part its picture needs is made
        x: root.drawn.pad
        y: root.drawn.pad
        width: root.side
        height: root.side
        // cut only where the picture reaches past the square: a clip costs as much when it cuts nothing
        clip: root.picture.crop === true && item !== null
              && (item.paintedWidth > width + 0.5 || item.paintedHeight > height + 0.5)
        sourceComponent: root.rendering !== "" ? busyPicture : root.picture.art ? artPicture : root.pictureUrl.startsWith("file:") ? filePicture
                         : root.pictureUrl.startsWith("image:") ? paintedPicture : null
    }
    Component {
        id: busyPicture
        Item {    // on the card, the ring drawn for the drawn picture, smaller in proportion below it
            BusyRing {
                anchors.centerIn: parent
                width: root.drawn.ring.box * Math.min(1, root.side / root.drawn.thumb)
                drawn: root.drawn.ring
                turning: root.rendering === "rendering"
                step: SharedState.busyStep
            }
        }
    }
    Component {
        id: artPicture
        AmazeIcon {
            file: root.picture.art ? root.picture.art + ".svg" : ""
        }
    }
    Component {
        id: filePicture
        Image {    // a picture file, read in the background while the tile is on screen, then let go
            asynchronous: true
            cache: false
            source: root.pictureUrl.startsWith("file:") ? root.pictureUrl : ""
            sourceSize: Qt.size(root.sidePixels, root.sidePixels)
            fillMode: root.picture.crop ? Image.PreserveAspectCrop : Image.PreserveAspectFit
            verticalAlignment: Image.AlignTop    // a wide picture sits at the top
        }
    }
    Component {
        id: paintedPicture
        Image {    // a painted picture: Python paints on the main thread, as on Qt's reader thread it deadlocks
            asynchronous: false
            cache: false
            source: root.pictureUrl.startsWith("image:") ? root.pictureUrl : ""
            sourceSize: Qt.size(root.sidePixels, root.sidePixels)
            fillMode: Image.PreserveAspectFit
            verticalAlignment: Image.AlignTop
        }
    }

    Loader {    // the buttons: made under the pointer, and while one is on
        id: buttons
        anchors.fill: parent
        visible: root.iconsOpen === ""    // QML T28 draws no button under the favourite icons
        active: hover.hovered || root.badges.some(badge => badge.on !== "" && !!root.model[badge.role])
        sourceComponent: Repeater {
            model: root.badges
            AmazeIcon {
                id: badge
                required property var modelData
                readonly property var value: root.model[modelData.role]
                readonly property bool on: modelData.on !== "" && !!value
                readonly property bool offered: !modelData.equals || value === modelData.equals    // Run: Python alone
                // the drawn size from the drawn picture up, in proportion below it, never under the least
                readonly property real fit: Math.max(Math.min(1, root.side / modelData.picture),
                                                     root.drawn.least / Math.min(modelData.width, modelData.height))
                readonly property string icon: on && modelData.icons ? root.model[modelData.icons.role] || "" : ""
                readonly property bool iconShown: icon !== "" && icon !== modelData.icons.own && !press.pressed
                visible: offered && (on || (modelData.button && hover.hovered))
                width: modelData.width * fit
                height: modelData.height * fit
                x: root.drawn.pad + root.place(modelData.edgeX, modelData.insetX, width)
                y: root.drawn.pad + root.place(modelData.edgeY, modelData.insetY, height)
                file: (modelData.button && press.pressed ? modelData.press : iconShown ? modelData.icons.corner
                       : on ? modelData.on : overBadge.hovered ? modelData.hover : modelData.art) + ".svg"

                Loader {    // a favourite icon other than the button's own, centred where its own is drawn
                    active: badge.iconShown
                    sourceComponent: AmazeIcon {
                        readonly property var drawn: badge.modelData.icons
                        width: drawn.sizes[badge.icon].width * badge.fit
                        height: drawn.sizes[badge.icon].height * badge.fit
                        x: drawn.centreX * badge.fit - width / 2
                        y: drawn.centreY * badge.fit - height / 2
                        file: drawn.art + badge.icon + ".svg"
                    }
                }
                HoverHandler {
                    id: overBadge
                    enabled: badge.modelData.button
                }
                Click {
                    id: press
                    enabled: badge.modelData.button
                    onTapped: root.badgeClicked(badge.modelData.name)
                }
            }
        }
    }

    Loader {    // the favourite icons over the picture, QML T28, on the one tile they are open on
        id: icons
        x: root.drawn.pad
        y: root.drawn.pad
        width: root.side
        height: root.side
        active: root.iconsOpen !== ""
        sourceComponent: Rectangle {
            id: dim
            readonly property var drawn: root.badges.find(badge => badge.name === root.iconsOpen).icons
            // icons and insets: drawn size, smaller in proportion below it, the heart never under the least
            readonly property real fit: Math.min(1, Math.max(root.side / drawn.picture,
                                                             root.drawn.least / drawn.heartWidth))
            color: Qt.rgba(0, 0, 0, 0.75)

            MouseArea {    // a left click on an icon picks it and any release closes; no right press, no drag
                id: area
                property string held: ""
                function iconAt(x, y) {
                    const at = mapToItem(lines, x, y)
                    const line = lines.childAt(at.x, at.y)
                    const icon = line ? line.childAt(at.x - line.x, at.y - line.y) : null
                    return icon ? icon.name : ""
                }
                anchors.fill: parent
                acceptedButtons: Qt.AllButtons
                preventStealing: true
                onPressed: mouse => {
                    mouse.accepted = mouse.button !== Qt.RightButton
                    area.held = mouse.button === Qt.LeftButton ? area.iconAt(mouse.x, mouse.y) : ""
                }
                onReleased: mouse => {
                    if (area.held !== "" && area.held === area.iconAt(mouse.x, mouse.y))
                        root.iconPicked(area.held)
                    root.iconsClosed()
                }
            }
            Column {    // the frame's rows lie "space between" in both directions
                id: lines
                x: dim.drawn.left * dim.fit
                y: dim.drawn.top * dim.fit
                width: dim.width - (dim.drawn.left + dim.drawn.right) * dim.fit
                height: dim.height - (dim.drawn.top + dim.drawn.bottom) * dim.fit
                spacing: (height - dim.drawn.rows.reduce((sum, row) => sum + row.height, 0) * dim.fit)
                         / (dim.drawn.rows.length - 1)
                Repeater {
                    model: dim.drawn.rows
                    Row {
                        id: line
                        required property var modelData
                        width: lines.width
                        height: modelData.height * dim.fit
                        spacing: (width - modelData.icons.reduce((sum, icon) => sum + icon.width, 0) * dim.fit)
                                 / (modelData.icons.length - 1)
                        Repeater {
                            model: line.modelData.icons
                            AmazeIcon {    // centred in its row
                                required property var modelData
                                readonly property string name: modelData.name
                                width: modelData.width * dim.fit
                                height: modelData.height * dim.fit
                                y: (line.height - height) / 2
                                file: dim.drawn.art + name + ".svg"
                            }
                        }
                    }
                }
            }
        }
    }
    Repeater {    // the marks on the second line at their drawn size: the renderer, the open scene, a comment, versions
        model: root.lineMarks
        AmazeIcon {
            required property var modelData
            x: root.drawn.pad + root.side - modelData.right
            y: root.lineBottom + modelData.below - height
            width: modelData.width
            height: modelData.height
            file: modelData.file + ".svg"
            color: root.darkText && !modelData.state ? root.selectionFg : "transparent"    // as the text
        }
    }
    AmazeText {    // the name, bold; alone, it sits in the middle of the two lines' room
        x: root.drawn.pad + root.drawn.text_inset
        y: root.textTop + (root.subtitle ? 0 : (root.drawn.line_gap + root.subtitleHeight) / 2)
        width: root.side - root.drawn.text_inset
        height: root.nameHeight
        verticalAlignment: Text.AlignVCenter
        elide: Text.ElideRight
        font.bold: true
        color: root.selected ? root.selectionFg : Theme.secondarySurfaceFg
        text: root.model.display || ""
        textFormat: Text.PlainText    // a name from the library or the disk, not markup
    }
    AmazeText {    // the subtitle, eliding a text inset before the left-most mark
        x: root.drawn.pad + root.drawn.text_inset
        y: root.textTop + root.nameHeight + root.drawn.line_gap
        width: Math.max(root.drawn.pad + root.side - (root.lineMarks.length
                        ? root.lineMarks[root.lineMarks.length - 1].right + root.drawn.text_inset : 0) - x, 1)
        height: root.subtitleHeight
        visible: root.subtitle !== ""
        verticalAlignment: Text.AlignVCenter
        elide: Text.ElideRight
        font.bold: root.selected
        color: root.selected ? root.selectionFg : Theme.dimFg
        text: root.subtitle
        textFormat: Text.PlainText
    }
}
