# File section: requirements

What the File section must do with the user's own folders: browse them, bring a file into the scene,
New Folder, Save Scene, Copy Path and its locations. The engine is `core/file_library.py`,
`core/locations.py`, `core/folders.py`, `actions/files.py`, `pane/files.py` and `sections/file.py`;
what a file becomes in the scene is `pane/file_imports.py`; an image file's picture is `pane/image_view.py`
and its reader `core/image_preview.py`.
Moves and Paste are [file moves](file-moves.md); a file's data following it is FM-20, CM-25, CM-26
and LS-31; a location not on this computer is CL-14; a drop is DD. The levels and the rules for tests
are in the [README](README.md).

## Catastrophe

- FI-01 Catastrophe: Browsing, counting, and adding, locating, sorting or removing a location never writes, moves or removes a file in the user's folders.
- FI-02 Catastrophe: New Folder and Save Scene never write over anything: a name in use, or one with a slash, is refused and nothing is made.

## Severe

- FI-10 Severe: Opening a scene never drops unsaved work in the open scene: Houdini's own save prompt comes first.
- FI-11 Severe: Save Scene saves the open scene whole under the new name in the folder shown, and the new file becomes the open scene; a typed scene extension is not added twice; a save that fails leaves the open scene as it was and says why.

- FI-34 Severe: Amaze starts no thumbnail render for a `.bgeo.sc`, `.bgeo.gz` or `.vdb` file, since a folder can hold thousands of them.
- FI-36 Severe: Reading an image file's picture never holds up or crashes Houdini: off the UI thread, reading only the smallest MIP level as wide as asked and only colour and alpha, and stopped when another picture is asked for or Houdini quits.
- FI-68 Severe: The library open in Amaze, a folder it is in and the folders Amaze keeps in it are never renamed, moved or put in the trash, and the user is told why. The user's own folders in `import/` can be.
- FI-65 Severe: Remove Location and Locate act on the locations the user picked, also when another session's changes to the locations are read in while the question or the folder picker is open.

## Wrong output

- FI-20 Wrong output: A location lists every file and folder in its own folder, hidden ones excepted, and nothing below them; its sidebar row's subfolders and count leave out the same ones. Hidden is a name that starts with a dot, or an entry Windows marks hidden. A file's kind follows its extension.
- FI-21 Wrong output: A location keeps one id for every user, so renaming, locating or adding a location around it keeps its files' data. It shows its folder's name; its colour and place in the list are each user's own.
- FI-22 Wrong output: Locate points a location at another folder, keeping its id and its files' data. A folder that is already a location, of this user or of any other, is refused and nothing moves; so is one that would bring a location inside it onto another location. The refusal says the folder is already added when this user has it, and otherwise that another user has it.
- FI-60 Wrong output: With several sidebar rows selected, Locate points the location that was right-clicked at the new folder and leaves the other selected locations as they were.
- FI-63 Wrong output: When a location is the same folder as `$HIP`, the row picked, the location's or `$HIP`'s, stays the one selected when the rows are read again or sorted and when File is opened again. Whatever asks for that folder by its path, a drag, Locate and a colour included, gets the location.
- FI-64 Wrong output: A location that another session of the same user added, renamed, coloured, located or removed shows so in the sidebar of an open pane once this session reads the library or saves to it. The row selected stays selected, and no other row is drawn again.
- FI-23 Wrong output: Removing a location asks first, saying whether its files' comments, icons and favorites go or, as another user has it too (CM-26), stay; then it unregisters the location for this user and sweeps its cached tile pictures; captures stay.
- FI-24 Wrong output: Double-click and Import on a geometry file, a USD file in Solaris excepted (FI-29), do exactly what Houdini's File ▸ Import ▸ Geometry does: it follows the scene viewer's Create at Object Level or Create in Context, and a selected node's file is not changed. With no scene viewer it goes into the network shown, as DD-23. One undo step per command. An image goes to the one selected node that has a parameter reading images, else a new image node; a scene opens; any other file copies its path.
- FI-48 Wrong output: Render Image on a USD file starts a render of it through husk. The file keeps the picture it has until the new one is in. With no Scene Viewer open, Render Image starts nothing and says that one is needed. Other geometry files keep the viewport render.
- FI-50 Wrong output: Render Image on an image file or a geometry file keeps the picture the file has until the new one is in: after the stop button, Esc or a render that fails, the tile shows the old picture, also on the next visit.
- FI-51 Wrong output: A file another program changes while its picture is made is pictured again on the next visit: neither the picture of its earlier content nor a mark that it cannot be read is kept for it.
- FI-52 Wrong output: A folder whose pictures were made in one pane, or in another Houdini, shows them in every other pane without making them again.
- FI-53 Wrong output: After Delete Cache, the folder each pane shows is listed again and its pictures are made again: no tile is left with neither a picture nor its generic file icon.
- FI-54 Wrong output: A pane closed, or Houdini quit, while a folder's images convert keeps every picture made so far, so the next visit makes only the rest, and the closed pane's waiting conversions stop.
- FI-55 Wrong output: A folder listed again while its geometry pictures render, as when a move or a paste ends, goes on in the one pass: each file is rendered once, and Esc stops all of it.
- FI-47 Wrong output: A new image node is the network's own: a File node in Copernicus, an RS Texture in a Redshift material builder and Octane's image texture in an Octane one, classic or USD, and a MaterialX Image anywhere else, an Octane builder that holds MaterialX nodes included.
- FI-25 Wrong output: A path written into the scene, and Copy Path's text, are spelled as Write Paths As says, one path per line.
- FI-26 Wrong output: The `$HIP` row is the first row and shows the folder Houdini's `$HIP` names, for a scene not yet saved too, and follows Save, Open and New.
- FI-49 Wrong output: Undo Move after Move To Trash takes each file back out of the trash, and where the trash keeps a record of the file, that record goes too.
- FI-56 Wrong output: A folder with no name of its own, a whole drive, is not pasted: Paste is off while the clipboard holds nothing else.
- FI-57 Wrong output: Undo Move is offered only while the library the move was made in is open, so a file moved back keeps its comments, tile picture, capture and hearts.
- FI-61 Wrong output: A move or a Move To Trash in which no file moved leaves Undo Move offered for the move before it.
- FI-62 Wrong output: A File tile's menu shows Render Image only when a selected file can be rendered: `.bgeo.sc`, `.bgeo.gz` and `.vdb` files alone, which Amaze never renders (FI-34), do not show it.
- FI-59 Wrong output: A sidebar row Amaze selects itself, as after a double-click on a folder tile, is scrolled into view: a row already in view stays where it is, and one out of view is scrolled just far enough to show.
- FI-58 Wrong output: Convert Image is off while a move, paste or conversion runs, and a format picked while one runs is refused with a message.
- FI-27 Wrong output: New Folder and Save Scene act on the folder shown and are off while no folder is shown; the scene's extension follows the licence.
- FI-81 Wrong output: On Windows, New Folder and Save Scene refuse a name that holds a character Windows does not take, say which characters those are, and make nothing. On macOS and Linux only a slash is refused.
- FI-28 Wrong output: Removing a location leaves every other location, one whose path starts the same included.
- FI-29 Wrong output: A USD file brought into Solaris by Import, double-click or a drop becomes a Reference LOP, or a Sublayer LOP when Import USD As says so, its path spelled as Write Paths As says; never a SOP Create. Reference is the default. By Import, by double-click and dropped on a scene viewer it is chained to the display node and displayed.
- FI-30 Wrong output: A geometry or USD file dropped on network space is made at the drop point and wired to nothing, and the network's display node stays the one it was.
- FI-31 Wrong output: In the File section the tab strip ends in a Refresh button. A press lists the folder shown again and reads the sidebar's folders again, so a file another program saved there shows. No other section shows the button, and the stop button takes its place while work that can be stopped runs.
- FI-32 Wrong output: `.vdb`, `.off`, `.pdb`, `.poly` and `.bpoly` files are geometry files, and `.psb`, `.sgi`, `.rgb`, `.cin`, `.kdk`, `.rla`, `.rlb`, `.tif3`, `.tif16`, `.pic.gz`, `.vst`, `.dds` and `.pgm` files are image files.
- FI-33 Wrong output: A geometry or image file with no picture, and none being made, shows its generic file icon: a `.vdb` its volume, a `.bgeo.sc` or `.bgeo.gz` its cache, an `.off`, `.poly` or `.bpoly` its mesh, a `.pdb` its particles, a picture format of FI-32 the image file, any other the plain file. A `.tex` file shows its own generic file icon, whether Show Generic File Icons is on or off.
- FI-35 Wrong output: In the File section the tab strip holds an image button left of Refresh, lit while one image file Amaze reads a picture of is selected. A press shows that file's picture in the grid's area at the file's own size, and a second press shows the grid again. H shows the whole picture; Left and Right show the image file before and after it. G does what a press on the button does. Zooming out never makes the picture smaller than whole. A right drag on the picture zooms it and opens no menu, wherever it is let go. A picture its file stores turned or mirrored is shown upright, its pixels as stored. No other section shows the button.
- FI-37 Wrong output: A picture is read at the width asked, upright or, when asked so, as its file stores it with its rotation flag, in its own shape, with alpha, one channel as grey, scene values through Houdini's display view.
- FI-38 Wrong output: The picture shown is always of the file asked for last; a late one for another file is dropped.
- FI-39 Wrong output: No decoded picture is kept: a file read again is read from disk again.
- FI-40 Wrong output: A folder inside the folder shown is a tile with the folder icon and its name, and Folder on its second line and in the list's Type column. Folders come first, and the sort picked orders the folders among themselves and the files among themselves. The Filter's kinds keep folders shown.
- FI-41 Wrong output: A double-click on a folder tile shows that folder in the grid and selects its row in the sidebar, with the tree opened down to it. A file and a folder have the same right-click menu, and Rename, Copy, Copy Path, Show Location, Move To Trash and Favorite act on both. Capture Image and Settings are not offered on folders alone; Settings, Import, Convert Image and Export Package act on the selected files. In the list, a right-click on the column headings opens no menu and leaves the selection as it is, also with the list scrolled part of a row under them.
- FI-66 Wrong output: Rename on a location, a subfolder, a folder tile or a file renames it on disk, and the sidebar and the grid show it under its new name. A file keeps its ending, typed or not. A name that is taken or not allowed is refused with a message. Rename is off while more than one is selected. Undo Move gives the old name back. `$HIP` has no Rename.
- FI-67 Wrong output: A subfolder's row and a folder tile drag to another folder. A subfolder's menu has Move To Trash where a location's has Remove, and the grid's moves all the selected files and folders. A location is only sorted and removed: its tile has no Move To Trash. A folder with a location in it is not moved to the trash, the other selected ones are, and the user is told why.
- FI-42 Wrong output: Files and folders dropped on a folder tile move into that folder, as on its sidebar row, and a folder is never dropped into itself. Files dragged over the list's column headings light no row and drop on none, also with a folder row scrolled part way under them.
- FI-43 Wrong output: A folder tile takes a heart and comments as a file does, and Favorites only shows it while it is hearted. It has no custom icon, capture or Render Image. The Info pane shows its Name, Created, Modified and the folder it is in.
- FI-44 Wrong output: With Double-Click Maximizes Images on in Preferences ▸ General, a double-click on an image file shows its picture in the grid's area, as the image button does. On any other tile, and on every tile while the switch is off, a double-click does the section's own action. A left double-click on the shown picture shows the grid again, with the switch on or off.
- FI-45 Wrong output: A scene with no captured picture shows the spiral: light while it is the scene open in Houdini, dark otherwise. Opening, saving or clearing a scene changes the spiral on its tile at once.
- FI-46 Wrong output: While an image is maximized, a button in the view's bottom-left corner shows the file's histogram in the picture's place, and its close button shows the picture again at the zoom it had. The histogram counts the file's own values in 256 steps and draws four bands of one line each, blue, green, red and brightness, each scaled to its own tallest step, from 0 to 1, or from the file's lowest to its highest value when it goes past them. The bands fill the view at any size. A picture is counted only while its histogram is shown.
