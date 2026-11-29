// Save to Amaze: the section, name, category, language and tags a scene node is saved with.
import QtQuick
import "../shared"

DialogRoot {
    id: root

    answer: ({section: SharedState.section, name: form.name.text, category: form.category.currentValue ?? "",
              tags: form.tags.text, language: SharedState.languageOn ? form.language.currentText : ""})

    AssetForm {
        id: form
        width: parent.width
        tips: ({name: SharedState.nameTip})
        section.visible: true
        section.model: SharedState.sections
        section.currentIndex: SharedState.sectionRow
        section.enabled: SharedState.sections.length > 1
        name.text: SharedState.question.name
        name.enabled: SharedState.question.nameEnabled    // off for a save of several nodes
        category.model: SharedState.categories
        category.currentIndex: SharedState.categoryRow
        language.model: SharedState.languages
        language.currentIndex: SharedState.languageRow
        language.enabled: SharedState.languageOn    // only for a section that stores one
        onSectionChosen: key => SharedState.chooseSection(key)
        onEntered: root.accept()
        onCanceled: root.reject()
    }

    Component.onCompleted: (form.section.enabled ? form.section : form.name.enabled ? form.name : form.category)
        .forceActiveFocus()    // the first row that takes input, as a dialog's first field
}
