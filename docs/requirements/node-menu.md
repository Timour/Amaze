# Node menu: requirements

What the Amaze submenu of Houdini's node right-click menu must do: Save to Library, Show in Library,
Load Library Version and Convert to. The engine is `utils/rc_calls.py` and
`OPmenu.xml`. The copy is built by material conversion (MC); Save is the save of SL; the library
version is built by the material import of SL. The levels and the rules for tests are in the
[README](README.md).

## Severe

- NM-01 Severe: A swap deletes the old node only after its copy is built whole with its surface wired; when the copy fails at any step, the old node stays as it was.
- NM-02 Severe: One undo after a convert or a swap puts the scene back as it was: every old node with its name, place and wires, and no copy left.
- NM-03 Severe: A broken install or a missing plugin never breaks the right-click menu: an item that cannot run is hidden, and running one never stops Houdini.
- NM-04 Severe: Load Library Version removes the old node only after the library's material is built. When the build fails or the question is cancelled, the scene stays as it was.

## Wrong output

- NM-20 Wrong output: Convert to a renderer is offered only for a material with a route to it in this Houdini, never for the renderer it already is.
- NM-21 Wrong output: Convert builds the copy beside the source, named `<name>_<renderer>`, clear of other nodes, current and selected; the source is unchanged.
- NM-22 Wrong output: Swap puts the copy at the old node's exact name, path and position, so every reference by path reaches it.
- NM-23 Wrong output: A right-click on a selected node acts on the nodes selected in the network shown; on any other node, on that node alone.
- NM-24 Wrong output: Each command is one undo step, named after it.
- NM-25 Wrong output: A node that cannot be converted is skipped with its reason and the rest still convert; one dialog names each skipped node and each copy's report; a clean result is one status line.
- NM-26 Wrong output: Save opens the panel's save for the right-clicked node; with no Amaze panel open, nothing changes and the user is told to open one.
- NM-27 Wrong output: Show in Library is offered on a material node and on a material's Reference LOP that carry a library id. It selects the asset's tile in its section and scrolls to it. The search, the Favorite filter, the Filter menu and the category are cleared first. When the open library does not hold the id, the user is told and the pane stays as it was.
- NM-49 Wrong output: Show in Library on a material whose renderer is switched off in Preferences says so, naming the material and the renderer, and leaves the pane as it was. With the renderer on again it shows the tile.
- NM-28 Wrong output: Load Library Version is offered on a material node that carries a library id. It asks once before it changes anything, naming the node or the count. The library's material then takes the old node's name, path and position. A Material Library keeps the entries it had. One undo puts the old node back.
- NM-30 Wrong output: A copy that was made but could not be put in its place is kept and reported as made, with the real reason; it is never said to have stopped or not to be there.
- NM-29 Wrong output: Convert to a renderer asks once before it changes anything, naming the node or the count. New Material builds the copy beside the source. Swap puts the copy in the source's place. Cancel leaves the scene as it was.
