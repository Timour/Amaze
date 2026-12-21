// A tip on Amaze's own QML, drawn as Houdini draws its tooltips (pluto SuperTooltip.qml), placed so it never
// covers the item it is about. Put it inside that item: `AmazeToolTip { text: ...; hovered: ... }`.
// Every QML tip is one (check-code's `tips_are_amaze_tooltips`); Preferences' row tips are Houdini's own.
import QtQuick
import QtQuick.Templates as T
import houdini.ui
import "AmazeToolTip.js" as TipClock

Item {
    id: root

    // ── Settings: tune here ─────────────────────────────────────────────────────────────────────────
    // When, in milliseconds the pointer rests on the item.
    property int delay: SharedState.tipDelay    // the first tip: Preferences' Tooltip Delay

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

    // ── What it shows ──────────────────────────────────────────────────────────────────────────────
    property string text: ""
    property string title: ""    // bold, above the text; empty shows none
    property bool hovered: false    // the pointer is on the item

    readonly property real uiScale: SharedState?.uiScale || 1.0    // its window's scale, as Houdini's Menu reads it
    // Preferences' Show Tooltips on, the pointer on an item still shown: Qt closes no popup whose item is hidden
    readonly property bool asked: SharedState.tipsShown && hovered && text !== "" && root.visible

    Loader {    // the tip exists while asked for and until it has closed: one per item, made only on hover
        id: holder
        active: root.asked || (holder.item !== null && holder.item.opened)
        sourceComponent: T.ToolTip {
            id: tip

            readonly property Item item: root.parent
            property string side: ""    // where `place` put it, for a reader

            function place() {
                const scene = root.Window.window ? root.Window.window.contentItem : null
                if (!tip.item || !scene)
                    return
                const scale = root.uiScale, gap = root.gap * scale, edge = root.edge * scale
                const w = tip.width, h = tip.height
                const at = tip.item.mapToItem(scene, 0, 0, tip.item.width, tip.item.height)
                const along = (align, start, length, size) => align === "start" ? start
                    : align === "end" ? start + length - size : start + (length - size) / 2
                const spots = {
                    below: [along(root.alignBelow, at.x, at.width, w), at.y + at.height + gap],
                    above: [along(root.alignBelow, at.x, at.width, w), at.y - gap - h],
                    right: [at.x + at.width + gap, along(root.alignBeside, at.y, at.height, h)],
                    left: [at.x - gap - w, along(root.alignBeside, at.y, at.height, h)]
                }
                const fits = (name, spot) => name === "below" || name === "above"
                    ? spot[1] >= edge && spot[1] + h <= scene.height - edge && w <= scene.width - 2 * edge
                    : spot[0] >= edge && spot[0] + w <= scene.width - edge && h <= scene.height - 2 * edge
                const known = root.sides.filter(name => spots[name] !== undefined)
                const chosen = known.find(name => fits(name, spots[name])) ?? known[0] ?? "below"
                const clamp = (value, low, high) => Math.max(low, Math.min(value, high))
                tip.x = clamp(spots[chosen][0], edge, scene.width - edge - w) - at.x
                tip.y = clamp(spots[chosen][1], edge, scene.height - edge - h) - at.y
                tip.side = chosen
            }

            parent: tip.item
            popupType: T.Popup.Item    // drawn in the pane, as Amaze's menus are
            margins: -1    // `place` keeps it inside the pane, so Qt pushes nothing
            padding: 0
            implicitWidth: contentItem.implicitWidth    // Qt's template has no size; its styles add one
            implicitHeight: contentItem.implicitHeight
            text: root.text
            delay: TipClock.following(root.followFor) ? root.nextDelay : root.delay
            visible: root.asked    // shown after `delay`; closed at once when no longer asked, deleted after
            closePolicy: T.Popup.CloseOnEscape | T.Popup.CloseOnPressOutsideParent
                         | T.Popup.CloseOnReleaseOutsideParent
            onAboutToShow: tip.place()
            onImplicitWidthChanged: if (tip.opened) tip.place()
            onImplicitHeightChanged: if (tip.opened) tip.place()
            onAboutToHide: TipClock.mark()    // not onClosed: the Loader drops the tip before Qt sends it

            enter: Transition {
                NumberAnimation { property: "opacity"; from: 0.0; to: 1.0; duration: Chronology.normal }
            }
            background: null
            contentItem: Item {
                implicitWidth: box.width * root.uiScale
                implicitHeight: box.height * root.uiScale

                Rectangle {    // laid out in design px, scaled once
                    id: box
                    width: words.width + root.padLeft + root.padRight + 2 * border.width
                    height: words.height + 2 * root.padTopBottom + 2 * border.width
                    transformOrigin: Item.TopLeft
                    scale: root.uiScale
                    radius: root.corner
                    color: Theme.tooltipSurface
                    border.color: Theme.dimFg

                    Column {
                        id: words

                        readonly property real most: root.maxWidth - root.padLeft - root.padRight
                                                     - 2 * box.border.width

                        x: root.padLeft + box.border.width
                        y: root.padTopBottom + box.border.width

                        Text {
                            visible: root.title !== ""
                            width: Math.min(implicitWidth, words.most)
                            text: root.title
                            textFormat: Text.PlainText
                            wrapMode: Text.Wrap
                            font.family: Typography.defaultFamily
                            font.pixelSize: Typography.medium
                            font.bold: true
                            color: Theme.label
                        }
                        Text {
                            width: Math.min(implicitWidth, words.most)
                            text: root.text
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
}
