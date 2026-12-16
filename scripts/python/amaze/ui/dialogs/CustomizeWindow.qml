// Customize: a tile's name, category and tags, the picture it shows, and a custom icon's parts.
import QtQuick
import QtQuick.Layouts
import houdini.pluto
import houdini.ui
import "../shared"

DialogRoot {
    id: root

    readonly property var drawn: SharedState.drawn    // `amazetheme.drawn_customize`: the frame's gaps and boxes

    fills: true    // the icons take the window's height, which the user sets
    okText: SharedState.words.accept    // Accept commits and closes; Apply commits and keeps the window
    applyText: SharedState.words.apply
    cancelText: ""    // the frame draws none
    buttonWidth: drawn.buttons[0]
    okWidth: drawn.buttons[1]
    buttonGap: drawn.pair_gap
    marginTop: drawn.top
    rowsGap: drawn.button_gap
    marginBottom: drawn.bottom
    answer: ({name: form.name.text, tags: form.tags.text, category: form.category.currentValue ?? "",
              importAs: form.importAs.currentValue ?? ""})

    component Swatch: ColorChip {    // Houdini's colour chip as a button, as its Preferences' colour rows
        id: swatch

        property var box: [0, 0, 0, 0]    // where the frame draws it
        property string tip: ""
        signal picked()

        x: box[0]
        y: box[1]
        width: box[2]
        height: box[3]
        enabled: SharedState.custom
        opacity: enabled ? 1.0 : Theme.disabledAlpha
        ToolTip.text: swatch.tip
        ToolTip.visible: SharedState.tipsShown && over.hovered && swatch.tip !== ""
        ToolTip.delay: Config.toolTipDelay

        TapHandler {
            onTapped: swatch.picked()
        }
        HoverHandler {
            id: over
        }
    }

    ColumnLayout {
        width: parent.width
        height: parent.height
        spacing: 0

        AssetForm {    // Name, Category, Tags, Import As; a row the selection has no field for is left out
            id: form
            Layout.fillWidth: true
            columnSpacing: root.drawn.label_gap
            rowSpacing: root.drawn.row_gap
            labelWidth: root.drawn.label_width    // the frame's label column
            tips: SharedState.tips
            name.visible: SharedState.question.hasName
            name.enabled: SharedState.question.nameEnabled    // off for several tiles
            name.text: SharedState.question.name
            category.visible: SharedState.question.hasCategory
            category.model: SharedState.categories
            category.currentIndex: SharedState.categoryRow
            language.visible: false
            tags.visible: SharedState.question.hasTags
            tags.text: SharedState.question.tags
            importAs.visible: SharedState.question.hasImportAs
            importAs.model: SharedState.importChoices
            importAs.currentIndex: SharedState.importRow
            onEntered: root.accept()
            onCanceled: root.reject()
        }
        Item {    // the picture, and beside it the Image menu and a custom icon's colours, where the frame draws each
            Layout.fillWidth: true
            Layout.topMargin: root.drawn.block_gap
            implicitHeight: root.drawn.block

            Image {
                x: root.drawn.preview[0]
                y: root.drawn.preview[1]
                width: root.drawn.preview[2]
                height: root.drawn.preview[3]
                asynchronous: false    // the engine's picture, handed over on the main thread
                cache: false    // no decoded picture is kept
                fillMode: Image.PreserveAspectFit
                smooth: true
                source: SharedState.preview
            }
            Text {
                x: root.drawn.face_label
                anchors.verticalCenter: faceBox.verticalCenter
                text: SharedState.words.image
                color: Theme.label
            }
            MenuBox {
                id: faceBox
                x: root.drawn.face[0]
                y: root.drawn.face[1]
                width: root.drawn.face[2]
                model: SharedState.faces
                textRole: "text"
                valueRole: "value"
                enabledRole: "enabled"    // Image is greyed for a tile that can have no picture
                currentIndex: SharedState.faceRow
                ToolTip.text: SharedState.tips.image
                ToolTip.visible: SharedState.tipsShown && hovered
                ToolTip.delay: Config.toolTipDelay
                onActivated: SharedState.chooseFace(currentValue)
                onEntered: root.accept()
            }
            Switch {    // centred on the frame's switch, at Houdini's own size
                x: root.drawn.light[0]
                y: root.drawn.light[1] + Math.floor((root.drawn.light[3] - height) / 2)
                spacing: root.drawn.light_gap
                text: SharedState.words.light
                enabled: SharedState.custom
                checked: SharedState.light
                ToolTip.text: SharedState.tips.light
                ToolTip.visible: SharedState.tipsShown && hovered
                ToolTip.delay: Config.toolTipDelay
                onToggled: SharedState.setLight(checked)
            }
            Swatch {    // the background as it is; a click opens Houdini's colour picker on it
                id: chip
                box: root.drawn.chip
                color: SharedState.background
                tip: SharedState.tips.colour
                onPicked: SharedState.pickColour()
            }
            Text {
                x: chip.x + chip.width + root.drawn.chip_gap
                anchors.verticalCenter: chip.verticalCenter
                text: SharedState.words.colour
                color: Theme.label
            }
            Repeater {
                model: SharedState.presets
                delegate: Swatch {
                    required property var modelData
                    required property int index

                    box: root.drawn.presets[index]
                    color: modelData.value
                    tip: modelData.text
                    onPicked: SharedState.setBackground(modelData.value)
                }
            }
        }
        SearchField {
            Layout.fillWidth: true
            Layout.topMargin: root.drawn.search_gap
            enabled: SharedState.custom
            placeholderText: SharedState.words.search
            onTextChanged: SharedState.search(text)
            onEntered: root.accept()
            onEscapePressed: root.reject()    // Esc in an empty box; in a filled one Houdini's field empties it
        }
        ScrollArea {    // the icons the search lists; only those on screen are made
            Layout.fillWidth: true
            Layout.fillHeight: true
            Layout.topMargin: root.drawn.grid_gap
            enabled: SharedState.custom
            opacity: enabled ? 1.0 : Theme.disabledAlpha
            ScrollBar.horizontal.policy: ScrollBar.AlwaysOff

            GridView {
                id: icons

                clip: true
                interactive: false    // no drag scrolling, as Houdini's lists
                cacheBuffer: 0    // icons only while on screen
                cellWidth: root.drawn.cell + root.drawn.cell_gap
                cellHeight: cellWidth
                model: SharedState.icons

                WheelScroll {    // always: Qt's own wheel is off with its drag scrolling
                    view: icons
                }

                delegate: ToolButton {    // Houdini's tool button, checked on the icon chosen
                    id: cell

                    required property string modelData

                    width: root.drawn.cell
                    height: root.drawn.cell
                    flat: true
                    checked: cell.modelData === SharedState.icon
                    ToolTip.text: cell.modelData
                    ToolTip.visible: SharedState.tipsShown && hovered
                    ToolTip.delay: Config.toolTipDelay
                    onClicked: SharedState.chooseIcon(cell.modelData)
                    contentItem: Item {
                        AmazeIcon {
                            anchors.centerIn: parent
                            width: root.drawn.cell_art
                            height: width
                            file: "feather/" + cell.modelData + ".svg"
                            color: cell.effectiveTextColor
                        }
                    }
                }
            }
        }
    }

    Component.onCompleted: (form.name.visible && form.name.enabled ? form.name
                            : form.category.visible ? form.category : faceBox).forceActiveFocus()    // the first live row
}
