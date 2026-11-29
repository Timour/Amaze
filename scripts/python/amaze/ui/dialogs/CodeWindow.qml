// Save Code to Amaze and Edit Snippet: a snippet's name, language, category, tags and code.
import QtQuick
import QtQuick.Layouts
import houdini.pluto
import houdini.ui
import "../shared"

DialogRoot {
    id: root

    fills: true    // the code takes the window's height, which the user sets
    okText: ""
    applyText: SharedState.applyText    // Apply saves and keeps the window; Cancel keeps what it saved
    answer: ({name: form.name.text, language: form.language.currentText, category: form.category.currentValue ?? "",
              tags: form.tags.text, code: codeField.text})

    ColumnLayout {
        width: parent.width
        height: parent.height
        spacing: 12

        AssetForm {
            id: form
            Layout.fillWidth: true
            columns: 4    // two columns of rows, each label at the right of its own
            tips: ({name: SharedState.nameTip})
            name.text: SharedState.question.name
            category.model: SharedState.categories
            category.currentIndex: SharedState.categoryRow
            language.model: SharedState.languages
            language.currentIndex: SharedState.languageRow
            tags.text: SharedState.question.tags
            onCanceled: root.reject()
        }
        CodeField {
            id: codeField
            Layout.fillWidth: true
            Layout.fillHeight: true
            text: SharedState.question.code
            language: SharedState.highlighter    // the snippet's language as it opened: Houdini's own
            ground: SharedState.codeGround || Theme.field
        }
    }

    Component.onCompleted: form.name.forceActiveFocus()    // the first field, as the dialog's
}
