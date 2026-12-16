// Section, Name, Category, Language, Tags, Import As: the Save, Code and Customize windows' rows.
// Each label at the right of its column, as Houdini's Create Asset window; a hidden row is left out.
import QtQuick
import QtQuick.Layouts
import houdini.pluto
import houdini.ui

GridLayout {
    id: form

    property var words: SharedState.words    // the labels: section, name, category, language, tags, importAs
    property real labelWidth: 0    // the labels' column at least this wide, where a frame draws it
    property var tips: ({})    // name, category, tags, importAs: their tooltips; a row with none shows none
    property alias section: sectionBox    // hidden unless a window shows it
    property alias name: nameField
    property alias category: categoryBox
    property alias language: languageBox
    property alias tags: tagsField
    property alias importAs: importAsBox    // hidden unless a window shows it

    signal entered()    // Return in a field, or in a menu while its list is closed
    signal canceled()    // Esc in a field
    signal sectionChosen(var key)

    columns: 2    // a label and its row; four puts two rows side by side
    columnSpacing: 8
    rowSpacing: 4

    component RowLabel: Text {
        Layout.alignment: Qt.AlignRight
        Layout.preferredWidth: form.labelWidth > 0 ? Math.max(implicitWidth, form.labelWidth) : -1    // -1: its own
        horizontalAlignment: form.labelWidth > 0 ? Text.AlignRight : Text.AlignLeft    // in the drawn column
        color: Theme.label
    }

    RowLabel {
        text: form.words.section
        visible: sectionBox.visible
    }
    MenuBox {
        id: sectionBox
        Layout.fillWidth: true
        Layout.horizontalStretchFactor: 1
        visible: false
        textRole: "text"
        valueRole: "value"
        onActivated: form.sectionChosen(currentValue)    // the categories follow it
        onEntered: form.entered()
    }
    RowLabel {
        text: form.words.name
        visible: nameField.visible
    }
    TextField {
        id: nameField
        Layout.fillWidth: true
        Layout.horizontalStretchFactor: 1
        ToolTip.text: form.tips.name || ""
        ToolTip.visible: SharedState.tipsShown && hovered && ToolTip.text !== ""
        ToolTip.delay: Config.toolTipDelay
        onEntered: form.entered()
        onCanceled: form.canceled()    // Esc in Houdini's field
    }
    RowLabel {
        text: form.words.category
        visible: categoryBox.visible
    }
    MenuBox {    // a list, not a field: a category is made in the sidebar
        id: categoryBox
        Layout.fillWidth: true
        Layout.horizontalStretchFactor: 1
        textRole: "text"
        valueRole: "value"
        ToolTip.text: form.tips.category || ""
        ToolTip.visible: SharedState.tipsShown && hovered && ToolTip.text !== ""
        ToolTip.delay: Config.toolTipDelay
        onEntered: form.entered()
    }
    RowLabel {
        text: form.words.language
        visible: languageBox.visible
    }
    MenuBox {
        id: languageBox
        Layout.fillWidth: true
        Layout.horizontalStretchFactor: 1
        onEntered: form.entered()
    }
    RowLabel {
        text: form.words.tags
        visible: tagsField.visible
    }
    TextField {
        id: tagsField
        Layout.fillWidth: true
        Layout.horizontalStretchFactor: 1
        ToolTip.text: form.tips.tags || ""
        ToolTip.visible: SharedState.tipsShown && hovered && ToolTip.text !== ""
        ToolTip.delay: Config.toolTipDelay
        onEntered: form.entered()
        onCanceled: form.canceled()
    }
    RowLabel {
        text: form.words.importAs
        visible: importAsBox.visible
    }
    MenuBox {
        id: importAsBox
        Layout.fillWidth: true
        Layout.horizontalStretchFactor: 1
        visible: false
        textRole: "text"
        valueRole: "value"
        ToolTip.text: form.tips.importAs || ""
        ToolTip.visible: SharedState.tipsShown && hovered && ToolTip.text !== ""
        ToolTip.delay: Config.toolTipDelay
        onEntered: form.entered()
    }
}
