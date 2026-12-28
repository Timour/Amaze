# Drop into the scene: requirements

What releasing a tile over Houdini must do. The engine is `core/dragengine.py`, `pane/drop_placement.py`,
`core/lop_assign.py`, `render/cop_nodes.py`, the drag and its release in `pane/drag_session.py` and each
section's drop handlers. What an import builds is SL (SL-12, SL-27); a drop on a sidebar folder is a
file move (FM). The levels and the rules for tests are in the [README](README.md).

## Severe

- DD-01 Severe: One undo takes back a whole drop: every node it made, wire it spliced, parameter or material it set, and any material library made for it.
- DD-02 Severe: A drop that fails at any step, a locked network included, leaves no node it made, never stops Houdini, and says why.
- DD-03 Severe: A material Swap never deletes a material the scene still uses: a binding on any branch, layer or node keeps it.
- DD-04 Severe: One undo takes back a whole Swap Material: the import, any material library made for it, the new binding or Material parameter, and the old material it removed.

## Wrong output

- DD-20 Wrong output: Over a node that takes the tile, the tile goes to that node; over network space, a node is made in the network shown, at the outlined spot; over a network that cannot hold it, or over nothing, nothing is made and the miss is shown.
- DD-21 Wrong output: Released on a wire, the new nodes are inserted into it; near a free connector, they are wired to it; a new node is never wired to itself.
- DD-22 Wrong output: A file dropped on a node sets the first parameter that reads that kind of file, written as Write Paths As says: never a parameter that writes a file, such as a ROP's Output File, and never a script parameter, such as an object's Select Script. A snippet sets its code parameter, a gradient its colour ramp. A node without one is a miss with the reason.
- DD-23 Wrong output: Geometry dropped into a network goes into a SOP network as a loader, into Solaris as a new SOP Create chained to the display node (a USD file as FI-29 says), elsewhere as a new geo named after the file; the new node is displayed, current and selected.
- DD-24 Wrong output: While a material is dragged over a Solaris viewport, the prim under the pointer is highlighted. Dropped on a prim, a menu opens at the drop point with Set as Material on that prim and on each parent, worded as Houdini words them. The row picked imports the material into the material library Houdini picks and assigns it; closing the menu imports nothing. On empty space nothing is made and the miss is shown.
- DD-31 Wrong output: Dropping a material set to Reference on a prim imports no material nodes and makes no Material Library LOP. Picking a row in the menu that opens adds one Reference LOP below the node with the display flag and assigns its material to the prim. The Reference LOP points at the material's USD file, and the path is written the way Write Paths As is set. On the stage the material is the prim `/materials/<name>`; if the stage already has a prim there, a number is added to the name. The Reference LOP stores the material's id.
- DD-25 Wrong output: While a material is dragged over an object viewport, the object under the pointer glows as in Houdini's own drag. Dropped on an object, it is imported into `/mat` and set as that object's material, with no menu. An object with no material parameter, or empty space, gets nothing and shows the miss. In a viewport showing any other network, the drop does nothing.
- DD-26 Wrong output: Placing dropped nodes moves the user's own nodes only as Houdini's own drop does: a tile dropped on a wire, or by a node's free input, where there is no room for the new node moves the nodes below it out of the way when the network editor's Tools ▸ Make Room for New Nodes is on, and nothing moves when it is off. One undo puts them back.
- DD-27 Wrong output: Esc, a right or middle click, or the panel hidden ends a drag, and its release makes nothing.
- DD-29 Wrong output: Swap Material is offered only with one tile chosen and exactly one object or prim selected in the scene viewer. An object gets the material, imported into `/mat`, as its Material. A prim gets it in place of the material bound to it or to its nearest parent, and of every material bound below it. The old material is removed from the scene when nothing else uses it. A prim with no material imports nothing and says why. A scene viewer is a Solaris viewer only when the viewer itself says it shows a USD stage: one that shows a LOP network and is not gets no Swap Material, no prim highlight and no drop, and nothing fails.
- DD-32 Wrong output: Swap Material with a material set to Reference imports no material nodes. One Reference LOP is wired in above the node with the display flag, and the prims that had the old material get the new one. An old material that nothing uses any more is removed from the scene: its nodes from a Material Library LOP above that node, or its Reference LOP if Amaze made it.
- DD-33 Wrong output: When several tiles are dropped on a prim, every tile comes into the network by its own Import As. The tiles set to Copy come in as nodes in one Material Library LOP. Each tile set to Reference comes in as its own Reference LOP. Only the tile that was pressed is assigned to the prim.
- DD-30 Wrong output: While a tile is dragged over the sidebar, the grid or the list, a small tile's outline follows the pointer, centred on it and drawn above them, and two stacked tiles when several are dragged. Anywhere else, and once the drag ends, it is not shown.
- DD-34 Wrong output: A tile released on a window that lies over the Amaze pane is not taken by the sidebar row or folder tile hidden under that window: no category is given and no file is moved, and the drop goes to what is under the pointer.
- DD-35 Wrong output: A file that can only be dropped on a node, such as a `.hip` or a file of a kind Amaze does not know, shows no new-node outline over network space, where its release makes nothing; its name tag stays at the pointer.
- DD-36 Wrong output: A file dragged over a Parameters pane can be dropped on a parameter field, which gets its path. Dragged on from there with the button still held and released over a network editor, it is dropped there as a file dragged straight to that place is.
