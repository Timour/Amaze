# Saving and loading assets: requirements

What saving a scene node as a material or node asset, saving over one (Update Existing), and loading one
back must do. The engine is `render/nodes.py` (`NodeHandler`), `actions/materials.py`, `actions/nodes.py`
and `core/asset_record.py`, with `core/texstore.py` at save and load, `pane/saving.py` and the right-click
`Save to Amaze` in `utils/rc_calls.py`. Where files go and how they are written is
[library storage](library-storage.md); what a save over a material keeps as a version is
[versions](versions.md) (VS-10, VS-26). The levels and the rules for tests are in the [README](README.md).

## Catastrophe

- SL-01 Catastrophe: A new asset is saved whole or not at all: its row, network, record, USD file, textures and COP network arrive together, and a save that fails leaves no row, no file and no folder.
- SL-02 Catastrophe: Saving over an asset replaces its network, record, USD file and COP network together; a save that fails at any step leaves the old ones as they were, and one the library refuses writes nothing and says why.
- SL-03 Catastrophe: Saving over an asset is refused when another session changed its network since this one read it, and their files stay as they are.
- SL-04 Catastrophe: An asset's record that cannot be read is never written over by a save.

## Severe

- SL-10 Severe: Saving leaves the scene as it was: the saved nodes, their texture paths, the selection and the undo list.
- SL-11 Severe: Update Existing is offered only for the asset a node was saved as or imported from: an imported node carries that asset's id, and the nodes inside it carry none.
- SL-12 Severe: An import that fails leaves the scene as it was: nothing it made is left, a Material Library, network or COP network included, and nothing already there is changed.

## Wrong output

- SL-20 Wrong output: A saved material loads back with the same nodes, wires, values, expressions, keyframes and builder controls, with its surface output wired. A surface saved without a builder keeps the displacement it is joined with, whether a Collect, a MaterialX Surface Material or a subnet's output joins them, and so does its USD file.
- SL-21 Wrong output: A saved node setup loads back with its nodes, notes, boxes and dots, wires through dots included; into a network of its own kind it lands loose in its saved layout, elsewhere in a new container.
- SL-22 Wrong output: A material that uses a COP network loads with that network beside it and its references pointing at it; saving it over without one removes the old one.
- SL-23 Wrong output: A loaded material's texture paths point into its own folder, written as Write Paths As says.
- SL-24 Wrong output: An import that cannot work says why before it makes anything: an id that leads outside the library, a missing or empty network file, or a node type whose plugin is not loaded.
- SL-25 Wrong output: Every save of a material writes the file `<id>.usd` into the material's folder. The material is the file's default prim, and the prim has the material's name. The file reads its textures, and the pictures made from the material's COP network, from that same folder.
- SL-26 Wrong output: A picture that fails to render costs only the picture: the asset is still saved and listed.
- SL-27 Wrong output: An import goes into the network open in the editor when it is a Material Library, /mat or a Material Network; anywhere else nothing is made and the reason is said.
- SL-28 Wrong output: Import in a tile's right-click menu does what a double-click on that tile does, in every section. The one exception is an image file while Double-Click Maximizes Images is on (FI-44).
- SL-29 Wrong output: Current File, under All in the Material section's Filter menu, shows the library's materials that the open scene file uses. A material is found by the id stored on its nodes, wherever they are in the scene. The sidebar counts only those materials. The scene is read when Current File is picked and when Houdini opens, clears or saves a scene.
- SL-31 Wrong output: A material set to Reference comes into a LOP network as one Reference LOP that points at the material's USD file. Dropped on empty space in the network, the Reference LOP is placed where it was dropped and is not wired. On Import it is wired below the node with the display flag and takes the display flag. The Reference LOP stores the material's id. Inside a Material Library LOP, in `/mat` and in a Material Network, the material comes in as nodes, the same as a material set to Copy.
- SL-32 Wrong output: Saving a LOP setup in the Node section also writes the file `<id>.usd` into the setup's folder. The file holds what the saved nodes produce by themselves, without the nodes above them in the scene. It is one file: geometry made in a SOP Create is inside it, and a reference to another USD file stays a reference. When the setup has one root prim, that prim is the file's default prim. If the saved nodes make no stage by themselves, the setup is saved without the file. A Render Geometry Settings LOP saved without its input is one such case.
- SL-33 Wrong output: The Settings window shows Import As for a LOP setup, and for no other node setup. Setting a LOP setup to Reference writes its USD file if the setup has none. A LOP setup set to Reference comes into a LOP network as one LOP that points at its USD file: a Reference LOP or a Sublayer LOP, the way Import USD As is set in Preferences. The LOP stores the setup's id. In a network that holds no LOPs, the setup comes in as nodes.
- SL-34 Wrong output: Saving a node setup also saves the materials and the COP networks that its nodes point to outside themselves. The same is done for each material and COP network saved this way. They are written to the file `<id>_links.mat` in the setup's folder, and the files they read are copied into that folder's `textures` folder. A setup that points to none has no such file. Every other path in the setup is saved as it is written, and the scene is left as it was.
- SL-35 Wrong output: A node setup loads with each linked material and COP network in the network it was saved from, under the name it had. When that name is taken, the linked node gets the next free number. A path in the loaded nodes that names a linked node, or a node of the setup, then names the one this load made. The file paths of a linked node point into the setup's folder, written as Write Paths As says. When the network a linked node was saved from is not in the scene, it is made with the type and name it had, and so is each missing network above it. When it cannot be made, nothing is made and the network is named.
- SL-36 Wrong output: A network saved whole in the Node section loads as a new node with the values and the parameter layout it was saved with. A selection of nodes that loads into a new network gives that network the values and the parameter layout of the network it was saved from. A setup loaded into a network that is already there changes no value of that network.
- SL-37 Wrong output: The sidebar counts follow every change to a section's assets at once: a save, a delete, a move to another category, an import, and a change made in another session.
- SL-38 Wrong output: A MaterialX surface saved without a builder loads into a new MaterialX Builder that has every parameter such a builder is made with. Saving it over a material that was saved from a builder leaves none of that builder's parameter layout in the record.
- SL-39 Wrong output: A node setup that loads into a new network holds each saved node under the name it was saved with. A saved node takes the place of the node of that name that Houdini makes with a new network, such as the scheduler of a TOP network or the output of a DOP network, so the network uses the saved one.
- SL-40 Wrong output: A selection of nodes loads with each path to a node outside the selection as it was written. A full path to another node of the network the selection was saved from still names that node, and a full path to a node of the selection names the one this load made.
- SL-41 Wrong output: A node setup whose linked material or COP network holds a node type whose plugin is not loaded is not imported: nothing is made, and the node type is named.
- SL-42 Wrong output: A Collect that joins one shader for each renderer, saved without a builder, loads into a MaterialX Builder with the shader the Collect gives Karma wired to the builder's surface output.
- SL-43 Wrong output: Material builders saved together with selected sticky notes and network boxes keep those notes and boxes when Node is chosen in the Save window, and the setup takes the name of the builder that was right-clicked.
- SL-44 Wrong output: While several materials are saved, a gallery is imported, geometry pictures render, or the materials of an online import are built in the scene, Houdini's pop-up shows the share done and the number and name of the item in work, as `3/15  Oak`. Esc stops the work at that item.
- SL-45 Wrong output: A ramp among the controls of a saved node, a ramp of numbers or of colours, loads back with every point it was saved with: its position, value and interpolation. A point with keyframes or an expression keeps them.
- SL-46 Wrong output: Updating a library gives each ramp in a record that holds only its points' changed values, as records were written before a ramp's point count was stored, a count of as many points as the record names, also a ramp inside a row; it then loads with them, and every value the record does not name is at its default. Points at the end of the ramp that were wholly at their defaults are not in such a record, so they are not made.
- SL-47 Wrong output: An import uses a COP network of the same material already in the scene only when that network was loaded from the file the library holds now. Otherwise it loads the network anew beside the older one, which stays as it is with the materials that read it.
- SL-49 Wrong output: A material or a node setup whose record an older or a newer Amaze wrote is not imported, rendered or converted without its builder: nothing is made in the scene, and the reason is told.
- SL-48 Wrong output: A list of rows among the controls of a saved node, one that grows and shrinks with its count, loads back with its count and with every value of every row, whatever the names of the list and its rows. A list or a ramp inside a row does too. A record written before this holds all of it, and loads the same way.
- SL-30 Wrong output: A material saved before library format 3.5 has no USD file, and its folder stays as it is. The file is written when the material is next saved, when one of its versions is selected, or when it is set to Reference.
- SL-50 Wrong output: Updating a library writes each expression that Amaze 2.8.0 or earlier saved in a record as this Amaze saves one, and it loads with the same expression, language and value.
