# Info pane: requirements

What the info pane must show about the selection: its facts. The engine is `core/file_info.py`,
`info_rows` and `_info_facts` in each section's model, `info_subject` in `sections/base.py` and
`pane/info.py`. The levels and the rules for tests are in the [README](README.md).

## Catastrophe

- IN-01 Catastrophe: Showing facts only reads: no file is written, moved or removed.

## Severe

- IN-10 Severe: Reading facts never holds up or crashes Houdini: it runs in the background, the folders of the selected materials and nodes included, reads nothing while the pane is hidden or only its header bar shows, stops a Houdini tool after 10 seconds, opens a USD file without its payloads, and stops when the selection changes or Houdini quits.

## Wrong output

- IN-20 Wrong output: Facts read for an earlier selection are never shown for the current one.
- IN-21 Wrong output: A material's or node's Size is every file in its folder added up: record, network, picture, versions, textures and downloaded sources.
- IN-22 Wrong output: A material shows how many of its textures exist and the size in pixels of the largest one.
- IN-23 Wrong output: An asset shows its name, date, licence and id, and its version when that is not just its name; a fact with no value has no row.
- IN-24 Wrong output: A material shows its renderer, a node its context, a snippet its language and lines, a color its colors, values and interpolation.
- IN-25 Wrong output: A file shows its name without its ending, its dates, size, format and folder; a missing file only its name, format and folder.
- IN-26 Wrong output: A picture adds its size in pixels, colour space, bit depth, channels, compression and MIP maps.
- IN-27 Wrong output: A geometry file adds its counts, attributes, bounds and the Houdini that saved it; a USD file its prims, layers, default prim, up axis, units and frames.
- IN-29 Wrong output: A USD file also adds four rows. Kind is the kind of its default prim. Variant Sets lists each variant set with the number of its variants. Materials is the number of materials in the file. Missing Files is the number of files the file names that are not on disk, followed by their names: its sublayers, references, payloads and textures. Each row shows only when the file has that fact.
- IN-28 Wrong output: Several selected items show how many they are and the size of all their files, a shared file counted once.
