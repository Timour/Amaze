# Amaze — Manual

Amaze is an asset library in a Houdini pane tab. It holds materials,
colour palettes, node setups, code snippets and files on disk. Assets
are dragged straight onto viewport objects, networks and parameter
fields.

Installation is described in the [README](README.md).

- [First run](#first-run)
- [The panel at a glance](#the-panel-at-a-glance)
- [Material](#material)
- [Online materials](#online-materials)
- [Generate Material](#generate-material)
- [Color](#color)
- [Node](#node)
- [Code](#code)
- [File](#file)
- [Packages](#packages)
- [Add-ons](#add-ons)
- [Tile icons](#tile-icons)
- [Category colors](#category-colors)
- [Comments](#comments)
- [Info](#info)
- [Drag and drop](#drag-and-drop)
- [Preferences](#preferences)
- [Housekeeping and troubleshooting](#housekeeping-and-troubleshooting)
- [Credits and license](#credits-and-license)

---

## First run
<!-- {#m/first-run} -->

**New Pane Tab Type ▸ Amaze**, on the **+** menu at the right of a pane
tab strip, adds the Amaze panel.

**Shelves ▸ Amaze**, on the **+** menu at the right of the shelf tab
strip, adds the Amaze shelf. Houdini stores shelf tabs per machine and
per Houdini build, so the shelf is added again after an upgrade.

**Preferences ▸ Library ▸ Add** picks the library folder, where saved
assets are kept: an existing library, or an empty folder for a new one.
Pick your user or create one, then press **Apply**. The library belongs
outside the plugin folder, which updates replace. Cloud-synced folders
are supported.

The library holds a JSON database per section. Each material or node
setup has a folder in `materials/` or `nodes/` with a standard Houdini
node archive (`.mat`), a `.json` holding its metadata and builder, and
a material's textures.

The **Amaze shelf** has five tools:

| tool | function |
|---|---|
| **Amaze** | Opens the panel. |
| **Capture** | Captures the Scene View as the open scene's picture. |
| **Check Library** | Checks the library when the Amaze panel will not open. See [Housekeeping](#housekeeping-and-troubleshooting). |
| **Updates** | Checks for a newer Amaze and installs it after confirmation. |
| **Reload** | Installs new asset files from the packages on the Houdini path and reloads all loaded asset definitions without a restart. |

<img src="docs/images/shelf_tools.png" width="280">

---

## The panel at a glance

<img src="docs/images/material_grid.png" width="820">

The **section tabs** at the top switch between Material, Color, Node,
Code and File. Each tab shows the section's icon before its name. Each
section keeps its own category, view mode and scroll position. Preferences ▸ General ▸ Sections sets which sections are
shown.

At the right end of the tab row, a short text names the work while its
progress bar shows. **Stop** and **Esc** stop an online import, a
thumbnail render, a conversion of pictures or the loading of the online
materials. The File section adds two
buttons there: one shows the selected image across the grid area and
the grid again, as **G** does (see [Image view](#image-view)), and
**Refresh** lists the folder again.

The **toolbar**, from left to right:

| | | |
|:--:|---|---|
| <img src="scripts/python/amaze/ui/icon_categories.svg" width="20"> | **Show Categories** | Shows and hides the sidebar. |
| <img src="scripts/python/amaze/ui/icon_renderer.svg" width="20"> | **Import/Export** | [Generate Material](#generate-material), Gallery Import (.gal), [MaterialX Import (.mtlx)](#materialx-import-mtlx), Import Package (.amazepkg), Export Asset (.amazepkg) and Export Category (.amazepkg). |
| <img src="scripts/python/amaze/ui/icon_view.svg" width="20"> | **Filter** | Filters the grid: Material by renderer, Color by the number of colors, Node by network type, Code by language and File by kind. |
| <img src="scripts/python/amaze/ui/icon_online.svg" width="20"> | **Online** | Switches between the library and the online sources. Yellow while the online sources are showing. |
| <img src="scripts/python/amaze/ui/favourite_on.svg" width="20"> | **Favorites** | Shows favorites only. |
| <img src="scripts/python/amaze/ui/list.svg" width="20"> <img src="scripts/python/amaze/ui/grid.svg" width="20"> | **List / Grid** | Switches between list view and grid view. |
| <img src="docs/images/Icon-slider.svg" width="20"> | **Size slider** | Sets the tile size, 64–512 px. It is greyed in list view. |
| <img src="scripts/python/amaze/ui/icon_search.svg" width="20"> | **Search** | Searches names and tags in the current section. A leading colon searches tags only: `:metal` finds everything tagged metal. |
| <img src="scripts/python/amaze/ui/icon_library.svg" width="20"> | **Preferences** | Opens [Preferences](#preferences). |
| <img src="docs/images/Icon-side-pane.svg" width="20"> | **Comments and Info** | Opens and closes the pane below the grid, which shows [Comments](#comments) or [Info](#info). |

The **Import/Export** and **Filter** menus:

<img src="docs/images/menu_import_export.png" width="202">
<img src="docs/images/menu_filter.png" width="202">

In Material, **Current File** shows the library's materials that the open
scene file uses.

The Filter menu in Color, Node, Code and File:

<img src="docs/images/menu_filter_color.png" width="202">
<img src="docs/images/menu_filter_node.png" width="202">
<img src="docs/images/menu_filter_code.png" width="202">
<img src="docs/images/menu_filter_file.png" width="202">

**Favorites** shows only the assets marked as favorites.

<img src="docs/images/favorites_filter.png" width="820">

**List view** shows the assets as rows.

<img src="docs/images/material_list.png" width="820">

**Name** and **Type** are always shown. **Category**, **Favorite**,
**Version**, **Open**, **Comments**, **Tags**, **License**, **Date** and
**ID** are shown where the section has them. Favorite, Open and Comments
are shown as ticks, and Category takes the
[category colour](#category-colors). Clicking a column heading sorts by
that column, and dragging the edge of a heading sets its width.

The **sidebar** holds categories (Material, Node, Code), registered
folders and the folders inside them (File) or palette groups (Color). Its right-click menu holds
**Add Category**, **Rename**, **Delete**, **Sort by name** and
**Label ▸**, which [colours](#category-colors) a category; File's
folders have a menu of [their own](#locations). **Sort by name**, in
every section, sorts the rows alphabetically, with All at the top. Preferences ▸ General
sets the category counts and hides empty categories.

<img src="docs/images/menu_sidebar.png" width="202">

Sidebar rows are reordered by dragging. A line shows where the row
will go, and releasing it sets the new order. **All** stays at the top,
and new categories are added at the bottom. Category order is stored in the library; folder order is stored
per machine.

The sidebar keeps its width between sessions.

The **heart** in a tile's top-right corner shows while the pointer is
over the tile, and always on a favorite, where it is filled pink. A
click toggles the favorite; on a selected tile, it toggles every
selected tile. A right-click on it shows 16 icons over the picture:
click one to use it in place of the heart.

The second line under the picture names the asset's type, and marks at
its right show what the asset has:

| | | |
|:--:|---|---|
| <img src="scripts/python/amaze/ui/tile/versions.svg" width="16"> | Versions | The material has [versions](#versions). |
| <img src="scripts/python/amaze/ui/tile/comment.svg" width="16"> | Comments | The asset has [comments](#comments). |
| <img src="scripts/python/amaze/ui/tile/materialx.svg" width="16"> | Renderer | The material's renderer: MaterialX, Redshift or Octane. |
| <img src="scripts/python/amaze/ui/tile/running.svg" width="16"> | Running | A Python snippet (Code): grey, and green while the snippet runs. |
| <img src="scripts/python/amaze/ui/tile/open.svg" width="16"> | Open | A scene (File): green while the scene is open in Houdini, grey otherwise. |

List mode's **Type** column adds the builder and shader: `USD Redshift:PBR`.

---

## Material

Stores material networks with a rendered preview. Supported renderers
are Redshift, Karma (MaterialX) and Octane.

### Saving

**Amaze ▸ Save to Library**, on the right-click menu of a material node in the
network editor, opens the save dialog. The dialog sets the name,
category and tags, and **Section** sets the section the material is
saved to. Amaze renders a preview and adds the material to the library.

Saving a material that is already in the library offers **Save Version**
and **Save New**; see [Versions](#versions).

A save copies the material's textures into its folder in the library:
every tile of a `<UDIM>` or `<UVTILE>` texture, and the pictures a File
node in its Copernicus network reads. A texture path that changes over
time, such as an image sequence, stays as written. Its images are not
copied, and a message after the save names the path.

A save also writes the material as `<id>.usd` in its folder, with the
material as the file's default prim and its textures read relative to
the file.

Previews use the display and view transform of the Scene Viewer and
require `$OCIO`.

### Preview rendering

Previews render in the background, one render per renderer for the
whole selection. A progress bar above the grid follows the render, and
each tile updates when its preview is done. The tile that is rendering
shows a turning ring in place of its picture. A tile that waits shows
the ring standing still and pulsing.

**Render Image**, on the tile menu, renders the selected materials
again. **Stop**, at the right end of the tab row, stops the render.

### Versions

**Save Version** saves over a material and keeps the previous one as a
version. A tile with versions shows the
<img src="scripts/python/amaze/ui/tile/versions.svg" width="14">
mark on its second line. **Versions**, on the tile menu, opens the list
of versions, newest first. **Select** makes the picked version current.
**Delete** moves the picked version to the library's trash after a
confirmation; it is greyed while one version is left.

<img src="docs/images/dialog_versions.png" width="269">

When the previous material cannot be kept as a version, on a full disk
for example, the material is not saved over. A message says why, and
**Save New** saves it as a new material instead.

Only materials keep versions. **Enable Asset Versions** in Preferences ▸
Library turns them on and off; turning them on asks first. With versions
off, the save offers **Overwrite** in place of **Save Version**, which
saves over the material and keeps no version.

### Loading

- **Double-click**, or **Import** on the tile menu, imports the selected
  materials into the Material Library, `/mat` or Material Network the
  network editor shows. With several editors open, the first that fits
  is used. In any other network nothing is built, and a
  message says where to go.
- **Dragging** the tile onto an object assigns the material; dragging it
  into a network imports it there. See [Drag and drop](#drag-and-drop).
- A material whose **Import As** is **Reference** comes into Solaris as a
  Reference LOP that points at its USD file in the library. Dropped on a
  prim, it is assigned to the prim. **Import** adds the Reference LOP below
  the node with the display flag. A drop on empty space in a LOP network
  adds it at the drop point. Inside a Material Library LOP, in `/mat` and
  in a Material Network the material is imported as nodes. The file's path
  is written the way [Write Paths As](#write-paths-as) is set.
- **Swap Material** replaces the material on the object or prim selected
  in the Scene View with this one, and removes the old material when
  nothing else uses it. It is offered with one tile and one object or
  prim selected, and one undo puts the old material back.

### Tile menu

**Import**, **Convert ▸**, **Swap Material**, **Render Image**,
**Capture Image**, **Settings**, **Versions**, **Favorite** and
**Delete**.

<img src="docs/images/menu_material_tile.png" width="202">
<img src="docs/images/menu_convert.png" width="202">

[Settings](#tile-icons) sets the name, category and tags. Dragging a
tile onto a category in the sidebar moves it to that category.

### Converting

**Convert ▸ MaterialX**, **Redshift** or **Octane** builds a copy of
the material for that renderer next to the original, with the same name
and textures. Keyframes, expressions and links are kept. A report lists
every input that is different in the copy.

**Amaze ▸ Convert to Redshift** and **Amaze ▸ Convert to Karma**, on the
right-click menu of a material node in the network editor, convert the
material. Amaze asks first. **New Material** builds the converted
material beside the node and selects it. **Swap** deletes the old
material and gives the new one its exact name and place, so every
reference by path still finds it. One undo puts the old material back.
Each entry is offered when the node's material has a route to that
renderer and its plugin is loaded. With several materials selected, an
entry acts on all of them, in one undo step.

**Amaze ▸ Show in Library**, on the right-click menu of a material node
that was saved to the library or imported from it, shows that material
in the Amaze pane. The pane clears the search, **Favorites**, the
**Filter** menu and the category, selects the material's tile and
scrolls to it. A Reference LOP that Amaze made for a library asset has
the entry too.

**Amaze ▸ Load Library Version** replaces the material node with
the material as the library holds it. Amaze asks first. The new node has
the old node's name and place, so every reference by path still finds
it, and one undo puts the old node back. With several materials
selected, the entry acts on all of them.

All conversions go through MaterialX. Redshift to Octane, for example,
converts Redshift to MaterialX and then MaterialX to Octane. Octane
materials are built in Octane's own material builder.

---

## Online materials

The <img src="scripts/python/amaze/ui/icon_online.svg" width="16">
**Online** button switches the panel to the online material sources,
shown as tabs in place of the section tabs. A second press returns to
the library. A thin bar above the grid fills while the sources are
listed and again while their pictures load.

<img src="docs/images/online_browser.png" width="820">

| Source | Content | License |
|---|---|---|
| **PolyHaven** | Photoscanned PBR materials with textures | CC0 |
| **SimReady** | NVIDIA's OpenPBR materials with textures | MIT-0 |
| **PhysicallyBased** | 86 measured reference materials, such as copper, water and skin | CC0 1.0 |
| **RGL** | 62 laboratory-measured materials from the Realistic Graphics Lab (EPFL) | CC0 1.0 |
| **Amaze** | The official [packages](#packages), for import or restore | per package |

The right-click menu acts on one material or a selection:

- **Import to Materials ▸ MaterialX**, **Redshift** or **Octane**
  downloads the material, builds it for that renderer and saves it to
  the library, with a preview when renders are on. The import runs in the
  background. The bar in the panel shows its progress, and Houdini's
  status line names the material in work. **Stop**, at the right end of
  the tab row, stops it after the current material and keeps the
  materials already saved. A MaterialX import
  from SimReady, PhysicallyBased, RGL or PolyHaven keeps the
  tile's picture as its preview instead. A renderer is available when its
  plugin is loaded.
- **Import to Scene ▸ MaterialX**, **Redshift** or **Octane** builds the
  material in the Material Library, `/mat` or Material Network the
  network editor shows. A selection is built once every material is
  downloaded, as one undo step; after **Stop** none is built. Its textures
  download into `$HIP/tex`, the `tex` folder beside the scene file, and
  their paths follow **Write Paths As**.
- **Restore**, on Amaze packages, puts Amaze's presets back as the
  package holds them; see [Packages](#packages).
- **Refresh** reloads the source.

**Double-click** imports a material into the scene.

Every import records its source, author, link and license.

### Gallery Import (.gal)

**Import/Export ▸ Gallery Import (.gal)** reads a Houdini gallery
file, including the Material Palette's own, and adds every material
preset in it to the library. **Render Image**, on the tile menu, renders
their previews.

### MaterialX Import (.mtlx)

**Import/Export ▸ MaterialX Import (.mtlx)** adds the materials in one or
more `.mtlx` files to the library as MaterialX materials. A file with
several materials gives one tile for each. They go into the category
selected in the Material sidebar, or into Uncategorized when **All** is
selected.

The textures a material uses are copied into the library with it, also
when they are in another folder than the `.mtlx` file. When the import
ends, a message names the textures that were not found and the files that
could not be read. With **Render Thumbnails on Import** on, the previews
render then.

**Convert ▸**, on the tile menu, makes a Redshift or Octane copy.

---

## Generate Material

**Generate Material**, the first item in the toolbar's Import/Export
menu, builds a test material in the Material Library, `/mat` or
Material Network the network editor shows.

Generation starts from one of 148 measured materials, 86 PhysicallyBased
reference values and 62 RGL measurements, and varies it within its
physical class:

- **Metals** keep their measured reflectance. The colour drifts by a few
  percent or blends toward another measured metal, and the finish comes
  from a measured metal surface.
- **Glass and liquids** keep their measured IOR.
- **Skin, marble and milk** keep their measured scattering distance.
- **Opaque dielectrics** take a free hue, with roughness from the
  measurement.

Clearcoat, sheen and emission follow the rates of a set of 287 authored
materials: about a third have a clearcoat, and very few emit.

The **node comment** of a generated material records the measurement it
started from and what was varied. Generated materials are scene nodes,
added to the library with **Amaze ▸ Save to Library**.

---

## Color

Stores colour palettes. A new library includes palettes from Sanzo
Wada's *A Dictionary of Color Combinations*, Paul Klee, Josef Albers and
Johannes Itten.

<img src="docs/images/color_grid.png" width="820">

The right-click menu:

- **Import** applies the palette to the ramp of the selected node. With
  no node selected, it makes a MaterialX ramp node in the network
  editor, as a double-click on the tile does.
- **Interpolation ▸** sets the palette's interpolation: Constant,
  Linear, CatmullRom, MonotoneCubic, Bezier, BSpline or Hermite. The
  palette keeps it in the library, and Import uses it. The tick marks
  the palette's current interpolation.
- **Copy Color ▸** lists the swatches by name and hex code, and copies
  the chosen hex code to the clipboard.
- **Capture Image** and **Settings**.
- **Favorite** and **Delete**.

<img src="docs/images/menu_color_tile.png" width="202">
<img src="docs/images/menu_interpolation.png" width="202">
<img src="docs/images/menu_copy_color.png" width="202">

**Amaze ▸ Save to Library** on a node with a colour ramp, with **Section** set to
Color, saves the ramp as a palette.

---

## Node

Stores node setups: a whole network, a selection or a single node.
Supported contexts are SOP, Copernicus, LOP, DOP, TOP, CHOP, object level
and material networks. Each asset records its context, shown on its
tile.

<img src="docs/images/node_grid.png" width="820">

**Amaze ▸ Save to Library**, with **Section** set to Node, saves the contents of a
network container (a `geo`, `copnet`, `lopnet` or `subnet`) or the
selected nodes.

**Double-click**, or **Import** on the right-click menu, imports the
nodes into the first open network that can hold them, or into a new
container of the right type there. A drag imports them into the network
under the pointer.

<img src="docs/images/menu_node_tile.png" width="202">

Assets load only into networks of their own context.

A node setup is saved with the materials and the COP networks that its
nodes point to in other networks. A material in `/mat` that a Material
SOP names is one, and so is a material in the object's own **Material**
parameter. The materials and COP networks that these point to are saved
too. The files they read are copied into the setup's folder in the
library. Every other path in the setup is saved as it is written.

An import puts each of these materials and COP networks back in the
network it was saved from, under the name it had. A network that is
missing from the scene is made first, with the type and name it had.
When a node in the network already has the name, the new one gets the
next number, and the imported nodes read the new one.

An object saved whole comes in with the values it was saved with, its
transform and its **Material** among them. When an import makes a new
container for a selection of nodes, the container gets the values of the
network the nodes were saved from.

Previews follow the context: a Copernicus asset shows its output image,
a SOP asset shows its geometry, a LOP asset shows the geometry of its USD
file, and other contexts show the node icon. **Render Image** on a LOP
asset renders its USD file with Karma and its materials.

A LOP setup is also saved as a USD file, `<id>.usd`, in its folder in the
library. The file holds what the saved nodes produce by themselves, at
the frame of the save. In the **Settings** window, **Import As** decides
what an import to Solaris creates. **Copy**, the default, builds the
nodes in the scene. **Reference** brings in the USD file as a Reference
or a Sublayer, as **Import USD As** in Preferences ▸ Library is set.

---

## Code

A snippet library for VEX, OpenCL and Python, with syntax-highlighted
previews on the tiles. A new library includes a set of **examples**.

<img src="docs/images/code_grid.png" width="820">

The right-click menu:

- **New File** opens the editor on a new snippet.
- **Import** writes the snippet into the selected node's code parameter.
  With no node selected, it makes a node for the snippet's language: a
  wrangle for VEX, an OpenCL node for OpenCL, or a Python node.
- **Edit** opens the snippet in the editor, with Name, Language,
  Category and Tags above the code. In the editor, **Apply** saves the
  snippet and the editor stays open.
- **Capture Image** and **Settings**.
- **Favorite** and **Delete**.

<img src="docs/images/menu_code_tile.png" width="202">
<img src="docs/images/dialog_edit_snippet.png" width="638">

**Double-click** does what Import does, and a drag onto a node writes
the snippet into it. **Save to Amaze** on a node with a code parameter
saves its code as a snippet; **Language** is read from the node and can
be changed.

A Python snippet's tile shows a run button over its picture while the
pointer is on the tile. It runs the snippet with the same `kwargs` a
shelf tool receives, as one step in **Edit ▸ Undo**. The running mark on
the tile's second line is grey, and green while the snippet runs.
Errors show in Houdini's status bar with the snippet's name.

---

## File

Browses folders on disk.

<img src="docs/images/file_grid.png" width="820">

- **Folders** in the folder you are looking at come first, each a tile with
  the folder icon. **Double-click** opens the folder in the grid and selects
  it in the sidebar. Files and folders have the same right-click menu, and
  it acts on everything selected. Files and folders dragged
  onto a folder tile move into that folder.
  A folder can be a favorite and have comments, like a file, and it stays in
  the grid whichever kind the Filter shows.
- **Images** (PNG, JPG, EXR, HDR, TGA, TIFF, PSD and more) get cached
  thumbnails, made in the background by OpenImageIO. **Conversion
  Threads** in Preferences ▸ Render sets how many are made at once.
  **Double-click** or **Import** sets the file on the selected node's
  image parameter. With no node selected, it makes an image node there:
  a File node in a Copernicus network, an RS Texture node in a Redshift
  material builder, an image texture node in an Octane material builder,
  and a MaterialX Image node anywhere else. A drag sets
  the file on any parameter field. On macOS and Windows, hold **Option** or **Alt**
  while the tile is over the Parameters pane. With
  **Double-Click Maximizes Images** on in Preferences ▸ General, a double-click
  shows the picture across the grid area instead, and a double-click on
  the picture shows the grid again. **Stop**,
  at the right end of the tab row, stops the conversion and keeps the
  thumbnails already made. EXR, HDR and other float files are shown with
  the OCIO display view. A format OpenImageIO cannot read, such as RAT,
  PIC, GIF or DNG, shows its file icon until **Render Image** in the
  tile's right-click menu makes its thumbnail with Houdini's iconvert.
- **Geometry** (.bgeo, .obj, .fbx, .abc, .usd, .usdz, .glb, .vdb and
  more) gets viewport-rendered thumbnails, wireframe over shaded. Cache
  files, `.bgeo.sc`, `.bgeo.gz` and `.vdb`, are not rendered and show
  their file icon. **Render Image** on a USD file renders it with Karma
  and the file's own materials, in the background. **Double-click**
  or **Import** imports it as Houdini's **File ▸ Import ▸ Geometry**
  does, into the Scene View's network. In Solaris, a USD file becomes a
  Reference or a Sublayer, as **Import USD As** in Preferences ▸ Library
  sets. A drag into a network imports it there. Esc interrupts a long
  first scan, which resumes later.
- **Scenes** (.hip, .hiplc, .hipnc) open on **double-click** or **Open
  Scene**, with Houdini's own prompt for unsaved changes. The open scene
  has a green tick on its tile's second line. A scene's picture is a
  capture: **Capture Image** on the right-click menu takes one from the
  Scene View while that scene is open, and so does the **Capture** tool
  on the Amaze shelf.
- **Other files** show their system icon, or the generic file icon when
  **Show Generic File Icons** is on. A `.tex` file always shows its own
  icon. A double-click, or **Copy Path**, copies the path to the
  clipboard, written as set in [Write Paths As](#write-paths-as).
- **New Folder** asks for a name and makes that folder in the folder you
  are looking at. **Save Scene Here** asks for a name and saves the open
  scene as a new file there, with the extension your license writes, and
  that file becomes the one you are working in.
- **Rename** renames the selected file or folder on disk. The window shows
  a file's name without its ending, and the ending is kept. Rename is greyed
  while more than one is selected.
- **Copy** puts the selected files and folders on the system clipboard.
  **Paste** copies what is on the clipboard into the folder you are
  looking at, or into the folder you right-clicked. The clipboard is the
  system's: files and folders copied in Finder or Explorer paste here, and
  those copied here paste there. When a name is already in the folder,
  Paste asks once: **Overwrite** replaces those files, **Skip** pastes the
  others and **Cancel** pastes nothing. A folder whose name is taken is
  merged into the one already there. Pasting a file or folder where it
  already is makes a duplicate beside it: `wood` gives `wood copy`, then
  `wood copy 2`. A pasted file starts without the original's favorite,
  comment and tile icon. Paste is greyed while the clipboard holds no
  files or folders.

The right-click menu: **New Folder**, **Rename**, **Copy**, **Paste**,
**Move To Trash**, **Open Scene**, **Save Scene Here**, **Import**,
**Copy Path**, **Convert Image**, **Show Location**, **Render Image**,
**Capture Image**, **Settings** and **Favorite**. Open Scene is offered on
scenes, Import and Render Image on images and geometry, and Convert Image
on images. Capture Image and Settings are offered on files. Move To Trash
is not offered on a folder that is itself a location.
The menu of a scene:

<img src="docs/images/menu_file_tile.png" width="202">

**Convert Image** writes the selected images in the format picked in
its **Format** menu: OpenEXR, OpenEXR mipmapped, TX mipmapped, TIFF,
PNG, JPEG, Targa, Radiance HDR or BMP. Each new file is written beside
its image, with the same name and the format's ending. A mipmapped file
is tiled and holds every MIP level. A float image written as PNG, JPEG,
Targa or BMP is converted to sRGB; the other formats keep the values.
When a name is already in the folder, Convert Image asks as Paste does.
Houdini's `hoiiotool` does the conversion, and an image it cannot read
is named in the status line.

### Image view

The image button at the right end of the tab row, or **G**, shows the
selected image across the grid area, and the grid again. A double-click
on the picture also shows the grid again. The button is hidden while
**Stop** shows in the tab row. The wheel zooms about the
pointer, a right drag zooms about the press, and a left or middle drag
pans. Zooming out stops at the whole picture, and **H** shows it whole
again. Left and Right show the image before and after it in the grid.
The button at the bottom left shows the picture's histogram in its
place.

### Locations

The sidebar's right-click menu:

- **Add Location** registers a folder.
- **Locate** points a registered folder at its new place on disk and
  keeps its favorites and settings.
- **Rename** renames the folder on disk, whether it is a location or a folder
  inside one. Everyone who has the location sees the new name.
- **Remove** unregisters the folder for you and clears the
  colour you gave it and its cached thumbnails. The favorites, comments
  and tile icons of its files are cleared for every user. While another
  user of the library has the folder as a location too, they are kept.
  Captures are kept.
- **Move To Trash** is there instead of Remove on a folder inside a
  location. It moves the folder to the system's trash.
- **Copy** puts the folder on the system clipboard, and **Paste** copies the
  files and folders on the clipboard into it.
- **Copy Path** copies the folder's path, and **Show Location** opens it
  in the system's file browser.
- **Sort by name** sorts the locations alphabetically by the name each
  shows, below $HIP.
- **Label ▸** colours the location, as on a
  [category](#category-colors).

<img src="docs/images/menu_location.png" width="202">

A location lists every file in its own folder. The **Filter** menu
narrows the list to images, geometry or scenes.

A location that holds folders has an arrow before its name. Clicking the
arrow shows the folders inside it, and each of those opens the same way;
a double-click and the Right and Left arrow keys also open and close a
folder. Clicking a folder lists the files in it. Locate and Label act on
locations and are greyed out on the folders inside them. Folders stay open
until the panel closes, and the File tab reopens on the last folder clicked.

**$HIP**, the first row of the sidebar, shows the folder of the scene
open in Houdini: Houdini's `$HIP`. Its folders open as a location's do.
Locate, Rename, Remove and Label are greyed out on it, and it cannot be
dragged.

Dragging files and folders from the grid onto a folder in the sidebar, or onto
a folder tile, moves them into that folder on disk. All the selected files and
folders move together. A folder inside a location can also be dragged from the
sidebar. A location itself is only sorted: dragging its row changes its place
in the list.

A file or folder whose name is already taken in that folder stays where it is,
and the status line names it. The scene open in Houdini also stays, and so does
a folder it is in. On another drive the files are copied first, with the
progress on the status line, and the originals are removed once the copy is
complete. A file saved again during the copy stays where it is, and so does the
folder it is in. A moved file keeps its favorite, comment, tile icon, capture
and thumbnail, also when the folder it is in was moved or renamed. Its path
changes, so a scene that reads it from the old path finds nothing there. After
a move or a rename, **Undo Move** at the top of the right-click menu puts
everything back. If the old name of a file is in use, that file stays, and
**Undo Move** can be chosen again.

**Move To Trash** on the right-click menu moves the selected files and
folders to the system's trash: the Trash on macOS and Linux, the Recycle Bin on Windows.
On macOS the Finder moves them, so the first time, macOS asks whether
Houdini may control the Finder. The answer is kept in System Settings ▸
Privacy & Security ▸ Automation.
The scene open in Houdini stays where it is, and so does a folder that holds
it. A folder with a location inside it stays too. **Undo Move** puts back
what was moved. A file put back, by Undo Move or from the trash itself,
still has its favorite, comment, tile icon and capture.

Each user has their own list of locations. Removing one takes it off
your list only. An Amaze that is running on another computer shows the
removal after a restart.

### Write Paths As

Preferences ▸ Library ▸ **Write Paths As** sets how Copy Path writes paths,
and how a material imported into the scene refers to its textures: **$HOME** (the default), **$JOB**, **$HIP** or
**Absolute**. A variable is used when the path is under it; other paths
are written in full.

---

## Packages

A **package** is a single `.amazepkg` file that carries assets with their
files, previews, categories, tags and comments. Packages move assets
between machines, libraries and people.

**Import/Export ▸ Export Asset (.amazepkg)** writes the selected tiles
to a package. It is greyed while nothing is selected, and in the online
browser. **Import/Export ▸ Export Category (.amazepkg)** writes the
category selected in the sidebar, or the whole section when All is
selected. It is greyed in the File section and in the online browser.

**Import/Export ▸ Import Package (.amazepkg)** adds a package to the
library. Imported assets get new identities and are filed under the
**Import** category, so a package imported twice gives two copies. The
package's files go into an **Import** folder in the library, which the
File sidebar lists as a location with every kind of file shown.

**Restore**, on the right-click menu of a package in the **Amaze** source
of the [online browser](#online-materials), puts Amaze's presets back as
the package holds them: the default palettes and code snippets. Each one
replaces the copy already in the library, which goes to the library's
trash. Restored presets keep their own categories.

---

## Add-ons

An **add-on** is a set of Houdini nodes that Amaze installs from the
Amaze store and keeps up to date, such as Shapes. Each add-on is
installed in its own folder inside Amaze's.

**Preferences ▸ Add-On** lists the nodes of the installed add-ons, each
row with a picture, the version and license, a switch and a short
description. Nodes that belong together share a row and a switch.

A switch takes effect with **Apply** and at the next start of Houdini;
the line at the top of the page says so. Switched off, the row's nodes
are left out when Houdini starts; scenes that use them keep their values
and show the nodes as incomplete until they are switched on again.

**Check for Updates** lists new add-ons and newer versions from the store
in the line under it, and turns into **Update**, which installs them.
They load at the next start of Houdini. Rows that are off stay off.
**Update** installs nothing while a second Houdini on this computer has
Amaze open, and the line says to quit that Houdini.

**Preferences ▸ Add-On ▸ Add-On beta versions** sets which version Check
for Updates installs: the newest beta of each add-on when on, the newest
release when off. It takes effect with **Apply**.

Houdini loads add-ons through the `package_path` line in `Amaze.json`,
described in the [README](README.md)'s installation steps.

---

## Tile icons

**Settings**, on every tile's right-click menu, opens the Settings
window.

<img src="docs/images/dialog_customize.png" width="335">

<img src="docs/images/menu_icon.png" width="118">

The **Image** menu sets what the tile shows:

- **Image**: the tile's own picture. That is a material's or a node
  network's render, a snippet's code, a palette's swatches or a file's
  preview, or a capture of the Scene View taken with **Capture Image**.
  A render and a capture replace each other.
- **Generic Icon**: the section's icon.
- **Custom Icon**: one of 287 Feather icons on a background colour, from four
  presets or any colour through the chip next to **Custom Color**.
  **Light Icons** draws the symbol light.

Image is the default, and a tile shows its Generic icon until its
picture exists. Node networks outside SOP, COP and LOP default to Generic
Icon, with Image greyed. A scene's image is its capture; any other
file's is its preview, which is the system icon for the file type, or
the generic file icon.
Taking a capture switches the tile to Image. The preview square shows
the finished tile.

A material's or node setup's picture is `<id>.png` beside its files in
the library, so every computer using the library shows it.

The window also sets the asset's **Name**, **Category** and **Tags**. On
a multi-selection, Category moves every selected tile and Tags adds to
each tile's tags. An image, icon or colour picked in the window goes to
every selected tile. With none picked, each tile keeps its own.
**Apply** saves and keeps the window open; **Accept** saves and closes it.

For a material, **Import As** after Tags decides what an import to
Solaris creates. **Copy**, the default, builds the material in the scene.
**Reference** points at the material's USD file in the library. A
library update writes each material's `<id>.usd`. A material without the
file stays Copy, and the status line gives the reason.

- Changes apply to the whole selection.
- A custom icon is stored next to the render, and a capture in the
  `captures` folder.
- Tile icons are stored in the library.

Preferences ▸ General ▸ **Custom Icons Line Width** sets the line weight:
Thin, or Regular (Feather).

---

## Category colors

**Label**, on a category's right-click menu in the sidebar, colours the
category **Red**, **Yellow**, **Blue** or **Green**, or any colour
through **Custom**. Every tile in the category shows the colour in the
strip under its thumbnail, and a selected tile is highlighted in it. The
category's sidebar row gets a matching bar on its left edge. In
[list view](#the-panel-at-a-glance), the Category column takes the
colour. **Label ▸ Remove** removes it.

A renamed category keeps its colour; a deleted category takes its
colour with it.

An asset has one category. Tags place an asset in several groups at
once.

**Import/Export ▸ Export Category (.amazepkg)** writes the whole category to a
[package](#packages).

---

## Comments

The <img src="docs/images/Icon-side-pane.svg" width="16"> button at
the right end of the toolbar opens and closes the pane below the grid.
The switch at the top of the pane shows
<img src="scripts/python/amaze/ui/icon_comments.svg" width="16">
**Comments** or <img src="scripts/python/amaze/ui/icon_info.svg" width="16">
**Info**. **C** opens Comments and **I** opens Info; the same key
closes the pane again. Edit ▸ Hotkeys lists both keys under Houdini ▸
Panes ▸ Amaze.

Dragging the divider under the grid changes the pane's height. Dragged
to the bottom, the pane snaps to its header bar, which shows the
selected tile's full name and its type. Dragging the bar up opens
Comments or Info again, whichever was open before. The pane comes back
at the same height, or as the bar, the next time Houdini starts.

<img src="docs/images/comments_pane.png" width="820">

The page is one document per asset. The **+** button inserts at the
cursor:

- **Bullet point**: a framed line for a to-do.
- **Image**: a picture, copied into the library and scaled to the width
  of the pane.

In a to-do, Enter adds another to-do, and Enter on an empty to-do
returns to plain text. A click on a to-do's marker checks it off. A
to-do with no text is removed. Changes are saved as they are typed.

Backspace at the start of a to-do turns it into plain text. Deleting
across the line above or below a to-do joins the lines, and the to-do
keeps its marker.

Comments are stored in the library and shared across machines. A tile
whose asset has comments shows the
<img src="scripts/python/amaze/ui/tile/comment.svg" width="14"> mark on
its second line.

Every section takes comments: materials, palettes, nodes, snippets and
files.

---

## Info

**Info**, on the switch at the top of the pane below the grid, lists
facts about the selected tile; [Comments](#comments) says how the pane
opens.

<img src="docs/images/info_pane.png" width="820">

The pane lists facts about the selected tile, one per row:

| Selection | Rows |
|---|---|
| Material | Name, Date, Size, Renderer, Textures, Largest Texture, Version, License, ID |
| Color | Name, Date, Colors, Values, Interpolation, License, ID |
| Node | Name, Date, Size, Context, License, ID |
| Code | Name, Date, Language, Lines, License, ID |
| File | Name, Created, Modified, Size, Format, the rows of its kind, Folder |
| Several tiles | Items, Size |

**Date** is the day the asset was last saved. **Size** of a material or
a node setup is the size of its files in the library, a material's
textures included.

A file gets more rows by its kind:

| Kind | Rows |
|---|---|
| Image | Dimensions, Color Space, Bit Depth, Channels, Compression, MIP Maps |
| Geometry, `.bgeo` and `.geo` | Points, Vertices, Primitives, Attributes, Dimensions, Saved With |
| Geometry, `.obj` | Points, Vertices, Primitives, Dimensions |
| USD | Prims, Layers, Default Prim, Up Axis, Meters Per Unit, Frames, Kind, Variant Sets, Materials, Missing Files |

Some rows only show when they apply: **Compression** on EXR and TIFF
files, **MIP Maps** on EXR files and on other pictures that have MIP
maps, and **Frames** on a USD file with a frame range. On a USD file,
**Kind** is the kind of its default prim, **Variant Sets** lists each
variant set with the number of its variants, and **Materials** is the
number of its materials. **Missing Files** counts and names the layers
and textures the file refers to that are not on disk. Scene files and
all other files show the six rows every file has.

Picture info and a material's **Largest Texture** are read from the file
with OpenImageIO and show right away. **Channels** lists all the
channels in the file. **Color Space** is the color space the file is
tagged with. Without a tag, PNG and JPEG files show sRGB, EXR files
show Linear, and TIFF files have no Color Space row.

`.rat`, `.pic` and `.gif` pictures and geometry files go through
Houdini's `iinfo` and `ginfo`, so their rows take a moment to appear.
Files are read while the pane is open.

---

## Drag and drop

Dragging works the same way in every section and onto every
destination.

**Materials**

- Onto an **OBJ viewport** object: assigns the material.
- Onto a **Solaris (LOP) viewport** object: opens a menu at the drop
  point, with **Set as Material on ‹prim›** and a row for each of the
  prim's parents. The pick imports the material into a Material Library
  LOP and assigns it to that prim, in one undo step. Closing the menu
  imports nothing.
- Onto a **materiallibrary LOP** in the network editor: imports the
  material into it, wired and registered.
- Onto the **network editor**: imports the material there.

During a drag over a Solaris viewport, the prim under the pointer is
highlighted with Houdini's scene graph highlight. Over an OBJ viewport
the object under the pointer lights up the way it does for Houdini's own
drags, and the selection is not changed. A drop on an invalid target shows
a miss indicator
<img src="scripts/python/amaze/ui/icon_drop_miss.svg" width="14">.

**Other assets**

- **Images and other files** onto a parameter field: set the file, as a
  file from the OS file browser does. On macOS and Windows, hold **Option** or
  **Alt** while the tile is over the Parameters pane. Onto a node in the network editor:
  set the node's first file parameter that reads that kind of file. The
  pointer shows a plus while the tile is over a node that takes the file. On
  macOS and Windows, a release on the Parameters pane without the key sets the
  same parameter of the node the pane shows. When the node has none, the status
  line says so.
- **Geometry** into a network or viewport: imports it in context at the
  drop point.
- **Code** onto a node: writes the snippet into the node's code
  parameter.
- **Any asset** onto a sidebar category: files it in that category.

---

## Preferences

The <img src="scripts/python/amaze/ui/icon_library.svg" width="16">
gear button opens Preferences, a floating window that stays open next to
the scene. Its pages are listed on the left: Library, Render, UI, Add-On
and About. **Search** at the top finds a setting by its name on every
page. A changed setting takes effect with **Apply**, or with **Accept**,
which also closes the window; **Cancel** closes it without the changes.
The arrows at the bottom left undo and redo changes not yet applied.
Buttons such as **Reload** or **Check for Updates** act at once.

### Library

**Libraries**

**Active Library** lists the libraries this computer has opened, the
most recent first. Picking one shows its users and its format; **Apply**
opens it with the user picked, and **Accept** does the same and closes
Preferences. Until then the open library stays open. A pick that cannot
be opened stays picked after **Apply**, and **Accept** keeps the window
open on it. **Add** puts a library folder in the list, or an empty
folder for a new library. The list holds 20 libraries; **Manage** takes
libraries off it. **Reload** and **Show Folder** act on the open
library.

**Check Database** checks the open library's databases and folders. The
light beside it shows the result, and its tooltip lists what the check
found. Before a check, the line beside the button shows the library's
format. After a check, it shows the
first finding, or that there is nothing to repair. The light is green
when the check found nothing, and yellow when it found something no fix
covers or could not read part of the library. It is red when the check
found something it can repair: the button is then **Repair**, which
opens [Check Library](#housekeeping-and-troubleshooting). When the only
finding is assets with no category, the light is yellow and the button
is **Fix**, which puts them in Uncategorized.

For a library from an older Amaze, the line at the bottom of the page
says that applying updates it; Amaze updates it to the current format
when it opens. A library made with an Amaze older than 2.0 is not
opened. A library from a newer Amaze cannot be applied, and the line
says to update Amaze. The library and the user cannot be changed while a
second Houdini on this computer has Amaze open, and the line says to
quit that Houdini. The user cannot be switched while a second Amaze
panel is open, and the line says to close one.

**Users**

**Active User** lists the users in the picked library. Favorites, File
folders and saved versions belong to the user, so the same user on
another computer sees the same items. Pick one, or **Create a new
user...**. Two users in one library cannot share a name. **Rename**
renames the user shown, and **Delete** removes them from the library,
after a confirmation. Amaze opens a library only with a user picked:
when it starts without one, it shows a message with **Open
Preferences**, which opens this page. A computer still signed in as a
deleted user shows the same message the next time Amaze opens.

**Enable Asset Versions** turns [versions](#versions) on and off, for
materials.

**Paths**

**Cache Path** is the thumbnail cache on this machine, the cache and log
of Redshift's preview renders included. **...** picks another folder and
**Default** goes back to the default one; both take effect with
**Apply**. **Delete** deletes the cache, after a confirmation.

**Write Paths As** sets how Amaze writes paths; see [Write Paths
As](#write-paths-as).

**Import USD As** sets what a USD file imported from the File section
becomes in Solaris: a **Reference** or a **Sublayer**.

### Render

- **Thumbnails**: **Size in Pixels**, a **Samples** row for each
  renderer switched on (**Karma Samples**, **Octane Samples**,
  **Redshift Samples**), **Geometry Style**, **Geometry Background** and
  **Render Thumbnails on Import**.
- **Image Generation**: **Conversion Threads**, for texture conversion.
- **Downloads**: **Download Resolution** and **Parallel Downloads**, for
  the online sources.

### General

- **Tooltips**: **Show Tooltips** turns the tooltips of the panel and
  its windows on and off. **Tooltip Delay** is how long the pointer
  rests on a control before its first tooltip shows, from half a
  second to five seconds.
- **Categories**: **Show Counts on Categories** and **Hide Empty
  Categories**. Hide Empty Categories hides the categories that have
  nothing to show under the [Filter](#the-panel-at-a-glance)'s choice.
- **Grid**: **Step Size** (the size slider moves in steps of 64 px) and
  **Custom Icons Line Width** (Thin, or Regular (Feather)).
- **File Tab**: **Show Generic File Icons** (on: files with no preview
  show the generic file icon) and **Double-Click Maximizes Images** (on:
  a double-click on an image file shows its picture across the grid area).
- **Renderer** has a switch for each renderer. A renderer that is
  switched off is removed from the [Filter](#the-panel-at-a-glance)
  menu, Convert, Import to Materials and Import to Scene, its Samples
  row is removed from the Render page, and its materials are hidden,
  under All too.
- **Sections** has a switch for each section. A section that is
  switched off has no tab in the panel. At least one section stays on.

### Add-On

**Installed** lists the installed add-ons, with a switch for each.
**Updates** holds **Add-On beta versions** and **Check for Updates** for
the Amaze store. See [Add-ons](#add-ons).

### About

Credits and licenses, then two groups.

**Updates**: the version line shows the running version and the answer
to each update check. **Check for Updates** checks for a newer Amaze;
when there is one, the button changes to **Install Update**, which
installs it. When the newer Amaze also updates the library, **Install
Update** is shown in red, the version line names the library version it
updates to, and installing asks to **Continue** or **Cancel** first. The
**Updates** tool on the shelf asks the same.

**Developer**: **Debug Mode**, **Open Log**, **Save Log...** and **Clear
Log** control the debug log. **Report a Bug...** opens the Amaze bug
page in the browser with the Amaze, Houdini and OS versions filled in;
the report is sent with **Submit** on that page.

> **Where settings are stored.** Render settings, renderer choices,
> conversion and download settings, and Write Paths As are stored in the
> library and shared by everyone who opens it. Settings for this machine,
> such as view mode, icon sizes, panel widths and visible tabs, are
> stored in the OS preferences folder (`~/Library/Preferences/Amaze` on
> macOS, `%APPDATA%\Amaze` on Windows, `$XDG_CONFIG_HOME/Amaze` on
> Linux), which updates and reinstalls leave in place. When the library
> is unreachable, Amaze uses the last values it read.

---

## Housekeeping and troubleshooting

**Check Database** (Preferences ▸ Library) checks the open library;
when the check finds something it can fix, **Repair** opens Check
Library. Check Library reads every database and folder in the library
and shows a report. When it found something, the report has **Fix All**,
**Fix Safe** and **Cancel**. The report covers:

- **The databases.** The library keeps six: one for each section
  (`materials.json`, `nodes.json`, `code.json`, `colors.json` and
  `files.json`), holding its items with their comments, tile icons and
  favorites, and `DataBase.json` for the library's users, shared
  settings and policy. The report gives what each database holds, and
  names a database that is empty, corrupt, missing or saved by a newer
  Amaze, with its backups. A database that holds under half of what its
  newest backup holds is named as well.
- **Missing files.** A material or node setup in a database whose
  `.mat` or `.json` file is not in the library is named and stays in the
  database; **Fix All** removes it after a confirmation that names it.
- **Orphaned files.** Asset folders that no database lists, and version
  files that no version list names.
- **Leftovers.** Files Amaze made that nothing needs any more:
  temporary files from a save that did not finish, once they are an
  hour old, and conflict copies a sync service made of a file still in the
  library, such as `materials 2.json`. A conflict copy of a database
  or an asset file counts only when its contents match the original's.
  One that differs is named with its date and size and left in place,
  and so is a conflict copy whose original is not there.
- **Unknown files.** Files and folders with a name Amaze does not
  write, each named with its folder, size and date.
- **No category.** Materials and node setups with no category, which
  show only under All.
- **The File section.** File locations whose folder is not on this
  computer, and favorited files gone from a folder that is. Locations on
  a drive that is not connected are named and left as they are.
- **The trash.** The library's `trash` folder: what it holds, and when
  its oldest files are deleted.

**Fix Safe** runs the fixes that remove nothing. It is shown when one of
them applies:

- Each orphaned folder in `materials` or `nodes` goes back in the
  database of its section, with the metadata saved in its folder: name,
  category and tags. One whose metadata cannot be read is recovered in a
  category called Recovered, named Recovered followed by its id.
- A version file that its version list does not name is put back in the
  list.
- An asset whose metadata file is missing gets it written again from
  the database.
- Materials and node setups with no category go in Uncategorized.
- File locations whose folder is not on this computer are taken out of
  the sidebar. Their comments, tile icons and favorites are kept and
  come back when the folder is added again.

**Fix All** runs those fixes and these:

- A corrupt database is restored from its newest backup that reads.
  With no such backup, the Material and Node databases are rebuilt from
  the metadata saved beside each asset, and any other database starts
  empty. The file it replaces is kept in the library's `backup` folder
  first. For a database that is missing, Fix All asks first, since a
  synced file may still be on its way: **Write Them** writes it,
  **Leave Them** does the other fixes.
- One confirmation names each asset whose files are missing, each
  unknown file and folder, and each favorite of a file that is gone.
  **Move to Trash** removes the assets from their databases, moves the
  files to the trash and removes the favorites. **Skip These** keeps
  them and does the other fixes.
- Orphaned files and leftovers move to the trash. Orphaned files stay
  while a database that may own them is corrupt or holds nothing.

**Cancel** changes nothing. After a fix, a message says what was done,
and Amaze reads the library again, so the panel shows the change without
a restart.

Moved files go to the library's `trash` folder, in one folder per day,
each file under the path it had in the library. Each day's files are
deleted after 30 days; every check, and every time the library opens,
deletes the days older than that. To restore a file, copy it from the
trash back to its folder. Deleting an asset moves its folder to the
trash too.

**Check Library**, on the Amaze shelf, runs the same check when the
Amaze panel will not open. With an Amaze panel open, it says to use the
panel instead. When this Houdini session has already read the library,
it shows the report without the fixes. When `settings.json`, the
settings file that names the library, is corrupt, it says where the
file is and how to start fresh.

When the Material database is corrupt as a library opens, Amaze asks
first. **Repair** restores the newest backup that holds materials, else
the newest that reads. With no such backup, it rebuilds the database
from the metadata saved beside each material; category names are kept,
and their order and colors may change. A copy of the corrupt file is
kept in the library's `backup` folder. **Open Without
Library** leaves the folder unchanged. A message then says what Repair
did, or why it could not.

`tools/library-audit.py`, in the Amaze folder, lists what a library
folder holds that does not belong there, by kind: scratch, second
copies, unknown files, and folders that cannot be read.
It changes nothing and runs with Python 3 alone, without Houdini:
`python3 tools/library-audit.py <library folder>`. `--strict` makes it
exit with 1 when it finds anything, and `--quiet` prints only what it
finds. It also looks for scratch in the folders Check Library leaves
alone, such as each material's `textures` folder.

Amaze keeps backups of each database in the library's `backup` folder:
the newest three, and one a day for 30 days. A change is saved a moment
after it is made, and always when the panel closes; it is merged with
what another session or another user saved since. When two users
change the same field of the same item at once, your change is kept
and Amaze names the other user.

**Enable Asset Versions** (Preferences ▸ Library) is stored in the library,
and every computer that uses the library shares it.

**Debug Mode** (Preferences ▸ About) records a session log. **Save
Log...** writes a copy to attach to a bug report.

**A material renders black.** The usual causes are a texture that failed
to download, or a material library node whose material list no longer
includes the material. The log names both.

**A changed Python file** loads after a restart of Houdini, which caches
modules per session.

---

## Credits and license

Amaze uses code from [egMatLib](https://github.com/eglaubauf/egMatLib)
for its material preview engine. Thank you.

Colour palette sources: Sanzo Wada (public domain, via
dblodorn/sanzo-wada), Paul Klee, Josef Albers and Johannes Itten
(interpretive palettes from public-domain works).

Tile icons are [Feather](https://feathericons.com) by Cole Bemis (MIT).

Online material sources: [Poly Haven](https://polyhaven.com/) (CC0),
[NVIDIA PhysicalAI-SimReady-Materials](https://github.com/NVIDIA-Omniverse/PhysicalAI-SimReady-Materials) (MIT-0),
[Physically Based](https://physicallybased.info/) by Anton Palmqvist
(CC0 1.0) and [EPFL RGL](https://rgl.epfl.ch/materials) measured
materials (CC0 1.0).

Amaze is **GPLv3**. See [LICENSE](LICENSE).
