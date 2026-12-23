// A tip on Amaze's own QML, drawn as Houdini draws its tooltips (pluto SuperTooltip.qml), placed so it never
// covers the item it is about. Declare it inside that item: `AmazeToolTip { text: ...; hovered: ... }`.
// A popup, never an item: no layout and no item's children hold it. ▸r/amaze-tooltip
import QtQuick
import QtQuick.Templates as T
import houdini.ui
import "AmazeToolTip.js" as TipClock

T.ToolTip {
    id: tip

    // ── Settings: tune here ─────────────────────────────────────────────────────────────────────────
    // When, in milliseconds the pointer rests on the item.
    property int firstDelay: SharedState.tipDelay    // the first tip: Preferences' Tooltip Delay
    property int nextDelay: 100    // a tip that follows another: one asked within `followFor` of the last closing
    property int followFor: 2000    // how long after a tip closes the next one counts as following it
    // Where. The sides are tried in this order; the first one the tip fits on whole, inside the pane, is used.
    property var sides: ["below", "right", "left", "above"]
    property real gap: 4    // design px between the tip and its item
    property string alignBelow: "center"    // below or above the item: "start", "center" or "end" of it
    property string alignBeside: "start"    // right or left of the item: "start", "center" or "end" of it
    property real edge: 6    // design px the tip keeps from the pane's edges
    property real maxWidth: 400    // design px, Houdini's; a longer text wraps
    // Look: Houdini's tooltip, in design px.
    property real padLeft: 8
    property real padRight: 8
    property real padTopBottom: 4
    property real corner: 4

    // ── What it shows, besides `text` ──────────────────────────────────────────────────────────────
    property string title: ""    // bold, above the text; empty shows none
    property bool hovered: false    // the pointer is on the item
    property bool busy: false    // the item shows something of its own where the tip opens, as its menu

    readonly property real uiScale: SharedState?.uiScale || 1.0    // its window's scale, as Houdini's Menu reads it
    // Preferences' Show Tooltips on, the pointer on an item still shown: Qt closes no popup whose item is hidden
    readonly property bool asked: SharedState.tipsShown && hovered && !busy && text !== "" && !!tip.parent
                                  && tip.parent.visible
    property string side: ""    // where `place` put it, for a reader

    function place() {
        const item = tip.parent
        const scene = item && item.Window.window ? item.Window.window.contentItem : null
        if (!scene)
            return
        const gap = tip.gap * tip.uiScale, edge = tip.edge * tip.uiScale
        const w = tip.width, h = tip.height
        const at = item.mapToItem(scene, 0, 0, item.width, item.height)
        const along = (align, start, length, size) => align === "start" ? start
            : align === "end" ? start + length - size : start + (length - size) / 2
        const spots = {
            below: [along(tip.alignBelow, at.x, at.width, w), at.y + at.height + gap],
            above: [along(tip.alignBelow, at.x, at.width, w), at.y - gap - h],
            right: [at.x + at.width + gap, along(tip.alignBeside, at.y, at.height, h)],
            left: [at.x - gap - w, along(tip.alignBeside, at.y, at.height, h)]
        }
        const fits = (name, spot) => name === "below" || name === "above"
            ? spot[1] >= edge && spot[1] + h <= scene.height - edge && w <= scene.width - 2 * edge
            : spot[0] >= edge && spot[0] + w <= scene.width - edge && h <= scene.height - 2 * edge
        const known = tip.sides.filter(name => spots[name] !== undefined)
        const chosen = known.find(name => fits(name, spots[name])) ?? known[0] ?? "below"
        const clamp = (value, low, high) => Math.max(low, Math.min(value, high))
        // the spot is in window px; the tip's x and y are in its item's own, scaled with the pane's parts
        const spot = item.mapFromItem(scene, clamp(spots[chosen][0], edge, scene.width - edge - w),
                                      clamp(spots[chosen][1], edge, scene.height - edge - h))
        tip.x = spot.x
        tip.y = spot.y
        tip.side = chosen
    }

    // The wait is chosen as the tip is asked for, then the tip is shown after it, or closed at once
    onAskedChanged: {
        if (asked)
            tip.delay = TipClock.following(tip.followFor) ? tip.nextDelay : tip.firstDelay
        tip.visible = asked
    }
    onAboutToShow: tip.place()
    onImplicitWidthChanged: if (tip.opened) tip.place()
    onImplicitHeightChanged: if (tip.opened) tip.place()
    onAboutToHide: TipClock.mark()

    popupType: T.Popup.Item    // drawn in the pane, as Amaze's menus are
    margins: -1    // `place` keeps it inside the pane, so Qt pushes nothing
    padding: 0
    implicitWidth: contentItem.implicitWidth    // Qt's template has no size; its styles add one
    implicitHeight: contentItem.implicitHeight
    closePolicy: T.Popup.CloseOnEscape | T.Popup.CloseOnPressOutsideParent | T.Popup.CloseOnReleaseOutsideParent

    enter: Transition {
        NumberAnimation { property: "opacity"; from: 0.0; to: 1.0; duration: Chronology.normal }
    }
    background: null
    contentItem: Loader {    // the drawn tip exists only while asked for or still open
        active: tip.asked || tip.opened
        sourceComponent: Item {
            implicitWidth: box.width * tip.uiScale
            implicitHeight: box.height * tip.uiScale

            Rectangle {    // laid out in design px, scaled once
                id: box
                width: words.width + tip.padLeft + tip.padRight + 2 * border.width
                height: words.height + 2 * tip.padTopBottom + 2 * border.width
                transformOrigin: Item.TopLeft
                scale: tip.uiScale
                radius: tip.corner
                color: Theme.tooltipSurface
                border.color: Theme.dimFg

                Column {
                    id: words

                    readonly property real most: tip.maxWidth - tip.padLeft - tip.padRight - 2 * box.border.width

                    x: tip.padLeft + box.border.width
                    y: tip.padTopBottom + box.border.width

                    Text {
                        visible: tip.title !== ""
                        width: Math.min(implicitWidth, words.most)
                        text: tip.title
                        textFormat: Text.PlainText
                        wrapMode: Text.Wrap
                        font.family: Typography.defaultFamily
                        font.pixelSize: Typography.medium
                        font.bold: true
                        color: Theme.label
                    }
                    Text {
                        width: Math.min(implicitWidth, words.most)
                        text: tip.text
                        textFormat: Text.PlainText
                        wrapMode: Text.Wrap
                        font.family: Typography.defaultFamily
                        font.pixelSize: Typography.medium
                        color: Theme.tooltipFg
                    }
                }
            }
        }
    }
}
