// The Info pane, as N02J draws it: the selection's header, then its facts.
import QtQuick
import QtQuick.Layouts
import houdini.pluto
import houdini.ui
import "../shared"

SidePane {
    id: root

    pane: "info"
    drawn: SharedState.info    // N02J's figures and the info pane's colours
    header: SharedState.infoHeader
    color: Theme.viewSurface    // N02J's page is its rows' own ground

    ScrollArea {    // the rows, a page that scrolls
        anchors.fill: parent

        Flickable {
            id: page

            interactive: false    // no drag scrolling, as Houdini's lists
            contentWidth: width
            contentHeight: table.height

            Connections {
                target: SharedState
                function onInfoAnother() {    // another selection starts at the top of the page
                    page.contentY = 0
                }
            }
            WheelScroll {
                view: page
            }

            RowsTable {
                id: table
                objectName: "infoRows"
                width: page.width
                height: Math.max(table.contentHeight, page.height)    // the stripes reach the bottom
                headings: false
                scrolls: false
                model: SharedState.infoRows
                rowHeight: root.drawn.row
                drawn: SharedState.table
                columns: [{width: root.drawn.label_width, tick: false, inset: root.drawn.label_inset},
                          {width: Math.max(1, page.width - root.drawn.label_width), tick: false,
                           inset: root.drawn.value_inset, whole: true}]    // cut in the middle, tipped whole
            }
            Rectangle {    // N02J's divider between the two columns, down the whole table
                x: root.drawn.label_width - root.drawn.divider / 2    // the drawn line's middle
                width: root.drawn.divider
                height: table.height
                color: Theme.viewSurface    // the page's colour, so it shows on the bright rows only
            }
        }
    }
}
