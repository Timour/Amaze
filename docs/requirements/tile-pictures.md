# Tile pictures and captures: requirements

What giving an asset or a file its picture must do: rendering a material, a SOP or a COP network,
capturing the Scene View, and finding the picture a tile shows. The engine is `render/thumbs.py`,
`render/husk_job.py`, `preview/`, `conversion/pictures/render_to_tile.py`,
`core/scene_captures.py`, `core/captures.py`, the picture paths
in `core/tile_icons.py` and the loader in `core/thumbnails.py`. Where an asset's folder is, and how
a file is written whole, belong to the [library storage](library-storage.md) list (LS-01, LS-36).
Turning a user's picture file into a tile picture is its own [list](picture-conversion.md). The
levels and the rules for tests are in the [README](README.md).

## Catastrophe

- TP-01 Catastrophe: Every new picture, rendered, captured or brought in by an import, is put in place whole: a write cut off at any moment leaves the old picture or the whole new one.
- TP-02 Catastrophe: A render that is cancelled, stalls, fails or is stopped by quitting Houdini, and a capture that is refused or comes out one flat colour, leaves the old picture as it was.

## Severe

- TP-10 Severe: A picture goes only to the asset it was made for, as `<id>.png` in that asset's folder: an asset renamed during its render gets it in its new folder, a deleted one gets nothing and no folder is made for it, by a render or a capture, and an id that leads anywhere else writes nothing. A snippet's or color's first capture makes its folder; one that fails leaves none.
- TP-11 Severe: A render leaves the user's scene as it found it: no node left behind, nothing on the undo list, nothing imported into the user's own networks, the selection as it was, and a user's node with the same name untouched.
- TP-12 Severe: No render process outlives Houdini or the stop button: one that ignores the stop is killed after 5 seconds, one silent for 10 minutes is stopped, and no job folder is left. A conversion is stopped as CV-10 says: Houdini never waits more than half a second for a converter that will not die, and a stuck one is set aside.
- TP-13 Severe: A capture is taken only when the user asks for one, never when a scene opens, and never while a renderer other than Houdini's own draws the viewport; then the user is asked to stop the render. A Solaris viewport whose renderer cannot be read is not captured, and the user is told to set it to Houdini VK; an object viewport has no such renderer and is captured.
- TP-14 Severe: Quitting Houdini while pictures load never crashes it: no loader thread is freed while it runs.

## Wrong output

- TP-20 Wrong output: Each material in a render gets its own picture, in its own renderer with that renderer's samples setting; a selection renders in one background render per renderer.
- TP-21 Wrong output: With no Scene Viewer open nothing is imported or rendered and the user is told once; a material whose renderer is not loaded is named in one message, and the rest still render.
- TP-22 Wrong output: A material, SOP or geometry picture is a square PNG at Thumbnails ▸ Size in Pixels; a COP picture is the network's own image as a PNG; a capture is a PNG in the viewport's shape, its long side at most 1024 pixels.
- TP-23 Wrong output: Saving a material, SOP or COP renders its picture when Render Thumbnails on Import is on, an online import's own picture is used instead of a render, and Render Image renders again whatever the setting; other networks get no picture and no error.
- TP-24 Wrong output: A file's capture is kept in the library as `files/<hash of its key>.png`, one file for the shelf tool and the tile on every computer, and it stays when the scene is saved again.
- TP-25 Wrong output: A scene is captured only while it is the scene open in Houdini and saved on disk; otherwise the user is told why and nothing is written.
- TP-26 Wrong output: A new picture shows on its own tile, in every open panel, without a restart; a picture that arrives late never replaces a newer one.
- TP-27 Wrong output: Two libraries never show each other's picture for the same asset id.
- TP-28 Wrong output: Scrolling the grid never waits on the disk: a tile's picture path is worked out without touching it, and the picture loads in the background.
- TP-29 Wrong output: A file's generated preview (geometry, image) is kept in the user's cache, never in the library; a file that cannot be read is not tried again until it changes or the user asks Render Image.
- TP-30 Wrong output: A colour's picture runs top to bottom, the first colour at the top, for every interpolation.
- TP-31 Wrong output: A geometry file's picture shows the whole geometry in the middle of the picture, filling it but for a narrow margin.
- TP-33 Wrong output: After a save, a LOP setup's tile picture is made from its USD file, the same way as the picture of a USD file in the File section. A LOP setup without a USD file keeps the node icon, and Render Image on it gives the reason and writes nothing.
- TP-34 Wrong output: Render Image on a USD file in the File section, and on a LOP setup in the Node section, renders the file with Karma through husk, in the background, with the file's own materials. The camera frames the whole file in the same three-quarter view as a geometry file's picture. A file that holds no light is lit by a dome light. The pictures made without being asked for, after a save and for the files of a folder, stay the viewport ones.
- TP-32 Wrong output: A husk starts only its own renderer: it loads no other renderer's Houdini plugin, and keeps Redshift's cache and log in Amaze's own folder, never the open Houdini's.
- TP-36 Wrong output: A capture taken for a material while its render is still running stays the material's picture: the finished render is not put over it.
- TP-37 Wrong output: One Esc during Render Image on several SOP or COP tiles in the Node section stops the tiles not yet rendered too: they keep their pictures.
- TP-38 Wrong output: Render Image on several USD files, one of them empty or cut off, still renders the others; the file that cannot be opened keeps its picture. A Z-up file stands upright in its picture.
- TP-39 Wrong output: A Node tile's menu shows Render Image only when a selected tile is a COP, SOP or LOP network: a selection of DOP, TOP, CHOP or Object networks alone, which have no picture to render, does not show it.
- TP-40 Wrong output: After an asset or a file above it is removed, a tile that paints its own picture (a snippet's code, a colour, a custom icon, a system file icon) still shows its own picture at every tile size, never a neighbour's and never an empty tile.
- TP-41 Wrong output: Render Image on a library that takes no change, with no user picked or read-only, renders nothing and says why, as every other edit there does.
- TP-42 Wrong output: Capture Image is off on a tile that shows no capture: a Node tile of a DOP, TOP, CHOP or Object network. It is on for one tile of any other asset.
- TP-43 Wrong output: The list of cached file pictures says which format it is in. One from an older Amaze is brought to this Amaze's once, when it is first opened: every picture stays, a file this Amaze's converter could not read is not tried again, and one that only an earlier converter could not read is. A list from a newer Amaze is not written over.
- TP-44 Wrong output: While a thumbnail renders in the background, its tile says so: the tile whose picture is made now as rendering, each tile after it as waiting. A tile stops saying so when its picture is written or fails, when a capture takes its place, and when the renders are stopped.
- TP-45 Wrong output: Files and node setups rendered inside Houdini say the same on their tiles: one is rendering, the ones after it wait. After Esc no tile says so.
- TP-46 Wrong output: The tile that renders shows a ring of 13 spokes in place of its picture, and the ring turns clockwise, once around every 2 seconds. A waiting tile shows the ring standing still in one colour, which pulses every 2 seconds. When no tile renders or waits, the tiles show their pictures and nothing is redrawn.
- TP-47 Wrong output: The picture of a node setup is made from the nodes an import of the setup makes. A setup that needs a node type this Houdini lacks gets no picture, and the reason names the type.
