# Changelog

## 2.38.1

- **MaterialX Import (.mtlx)** puts the materials in Uncategorized when **All** is selected in the sidebar. Before, they got no category.

## 2.38.0

- **MaterialX Import (.mtlx)**, in the Import/Export menu, adds the materials in your `.mtlx` files to the library. Their textures are copied into the library too.
- An online MaterialX material keeps the single numbers set on its color and vector inputs, such as a texture tiling. Before, they were left at their default.
- An online import names the materials that use an image sequence in its closing message. Before, that part was missing.

## 2.37.2

- A file saved again while it is being moved to another drive stays where it is, and so does the folder it is in. Before, the older version was moved and the new save was deleted.
- A folder with both `Plate.exr` and `plate.exr` in it stays where it is when the other drive reads the two names as one. Before, one of the two files was lost.
- **Undo Move** stays in the menu for a file that could not go back.
- A save that was cut off is finished later when another program has its recovery file open. Before, the rest of that save was dropped.
- Switching versions keeps your changes as a new version, also when the changed file has the same size and date as before.
- **Check for Updates** offers an add-on again when it was not installed completely. Before, it could count as up to date while Houdini did not load it.
- **Update** installs no add-ons when a second Houdini opens Amaze during the download. After an update, the line names the old files that could not be deleted.

## 2.37.1

- An update or an add-on install writes only the files that changed and deletes those the new version no longer has. Before, it replaced the whole folder. With Amaze in iCloud Drive, that left duplicates such as `name 2.py`.
- If an update stops before every file is written, a message says so. Installing it again completes it.

## 2.37.0

- Files and folders in the File grid have the same right-click menu. Before, a folder had the sidebar's menu, with **Add Location** in it.
- The menu acts on everything selected. **Move To Trash** and **Copy Path** take files and folders together.
- **Rename** also renames files. The file keeps its ending, its favorite, its comments and its tile icon.

## 2.36.1

- After an import, the network editors are put back once. A second pass that waited for Houdini is removed.

## 2.36.0

- Pasting a file or folder where it already is makes a duplicate beside it. `wood` gives `wood copy`, then `wood copy 2`. Before, it was not pasted.

## 2.35.0

- **Rename** renames the folder on disk. It works on a location, on a folder inside one and on a folder tile. Everyone who has the location sees the new name.
- A location always shows its folder's name. A name you had given a location in Amaze is no longer shown, and **Set to Default** is gone.
- Folder tiles can be dragged to another folder, and so can the folders inside a location in the sidebar. Selected files and folders move together, and **Undo Move** puts them back.
- **Move To Trash** also works on a folder tile and on a folder inside a location.
- **Copy** and **Paste** work the same for files and folders, in the grid and in the sidebar. They replace **Copy Folder** and **Paste Folder**.
- Files in a folder that was moved or renamed keep their favorites, comments, tile icons, captures and thumbnails.

## 2.34.0

- A converted material keeps the keyframes, expressions and links of its values. A link to one of the material's own controls goes to the same control on the copy. A value that has to be calculated for the new renderer is set as a number, and the report gives that number and its frame.
- The conversion report says what the new material has in place of each input that differs.
- Saving a classic Redshift or Octane builder names the outputs and controls that the Solaris builder in the library has none for.
- With several network editors open, an import goes into the first network that can hold the asset. The editors in front come first.
- When Houdini refuses to make a node setup in a network, the message gives Houdini's reason.
- The picture of a saved selection of nodes shows the node its own wires end in. Before, it could show another one, depending on the order they were selected in.
- When saving an asset fails, only that change is undone. Before, a change saved from another Houdini at the same time could be lost.
- Selecting a version works while a rename of its material is still being saved.
- Houdini keeps responding while Amaze checks for an update or for new add-ons.
- When the renderer of a Solaris viewport cannot be read, Capture Image asks you to set the viewport to Houdini VK.
- In Colors, the category menu on the All row shows Rename, Delete and Label greyed out, as in the other sections.

## 2.33.0

- A selected tile with a label is highlighted in its label colour. Tiles without a label are highlighted as before. On a light colour, the name and the small icons beside it are dark.
- When the library cannot be saved, the alert says that the changes you still see in Amaze are kept in memory. The old text said it of every change, also of a new asset or a delete that Amaze had undone.

## 2.32.3

- Closing Preferences no longer crashes Houdini on macOS. It could happen since 2.22.1, also when Houdini was quit with Preferences open.

## 2.32.2

- When the old version's folder cannot be deleted, an update says that it is installed and names that folder. Before, it reported a failure although it was installed, and it blocked the next update. The next update now deletes the folder once it can.
- On Windows, an old version's folder marked read-only is deleted like any other.

## 2.32.1

- The icon of a node tile with no thumbnail has gaps around its dots instead of dark rings. In a light theme the rings stood out as black.

## 2.32.0

- Comments and Info open below the grid instead of to its right. The pane keeps its height between sessions.
- Dragged to the bottom, the pane snaps to its header bar, which shows the selected tile's full name and its type. Dragging the bar up opens Comments or Info again.

## 2.31.1

- The plus at the pointer goes away again when a dragged file tile leaves the node. On macOS it stayed.

## 2.31.0

- While a file tile is dragged over a node that takes its path, the pointer shows the system's plus. That is a node in the network editor, or the node a Parameters pane shows.

## 2.30.0

- On macOS and Windows, a file tile is dropped on a parameter field with **Option** or **Alt** held over the Parameters pane. Without the key, the drag passes over the pane and goes on as a drag straight from the grid.

## 2.29.4

- On macOS and Windows, a file dragged over a Parameters pane is dropped on a parameter field, as before 2.28.0. Dragging on from there into the network editor works on Linux only.

## 2.29.3

- The message in an empty grid has more space between its lines, and its sentence is grey. A long sentence wraps into a block in the middle of the grid instead of running across it.

## 2.29.2

- Some sizes in the pane's and Preferences' code are now read from the file that holds the design's values. Nothing changes in the app.

## 2.29.1

- **Stop** in the tab row has a new icon.
- While **Stop** shows, the image button is hidden, as **Refresh** is. **G** maximizes the selected image while the button is hidden.
- The text in the tab row ends closer to **Stop**. With no button in the row, it sits at the row's right end.

## 2.29.0

- While a thumbnail renders, its tile shows a turning ring in place of the picture. A tile that waits for its render shows the ring standing still and pulsing.
- While Houdini itself renders a geometry file or a node's picture, the ring shows and stands still.
- The progress bar has square ends.

## 2.28.0

- A file dragged from the File section over a Parameters pane can be dragged on and dropped in the network editor. Before, it could only be dropped on a parameter field after it had touched that pane.
- **Stop** and **Esc** also stop the loading of the online materials. A stopped request ends at once.
- Closing the panel no longer waits for an online request to end.
- Selecting assets no longer waits for the disk. Size and the texture count in Info appear when the folders have been read.
- An asset edited in one Houdini after it was deleted in another keeps its files: the save brings its folder back from the trash and says so.
- A copy that Houdini crashed during leaves no part file behind. The next start removes it.
- On Linux, downloads work when Houdini does not find the system's certificates.

## 2.27.1

- While a second Amaze panel is open, Preferences does not switch the user. A line on the Library page says to close one panel.

## 2.27.0

- While another Houdini on the same computer has Amaze open, Preferences does not switch the library or the user. A line on the Library page says to quit that Houdini.
- While another Houdini on the same computer has Amaze open, Update on the Add-On page installs nothing and says so.

## 2.26.2

- When a material or LOP setup has no USD file, the reason names the node that has an error. Before, it was Houdini's error text, which could hold folder paths of the computer that tried.
- When the writing of USD files ends, the status line says how many could not be written.

## 2.26.1

- A folder added to the File section in another Houdini, or on another computer, shows in the sidebar of a panel that is already open.
- Remove and Locate in the File section act on the folder that was chosen, also when another Houdini changed the list meanwhile.
- A Package Import that is refused no longer leaves an empty `import` folder in the library.
- A save writes each file to the disk once. Before, some were written out twice.

## 2.26.0

- A library update writes the USD file of every material and LOP setup. It runs after the library opens, and the panel can be used meanwhile. An asset that needs a renderer this computer lacks is written by a computer that has it.
- Import Package writes the USD file of what it imports.
- Import As Reference and Render Image give the reason when an asset has no USD file.
- The tab row shows a text for the work in progress, and a stop button for work that can be stopped.
- Libraries updated by this version open in Amaze 2.26.0 and later.

## 2.25.0

- A library made with an Amaze older than 2.0 is no longer opened or converted. Amaze says so when such a library is chosen, and writes nothing into it.
- A library update no longer asks before it starts.
- A new library gets its format numbers when it is created.

## 2.24.0

- A library update now also brings older entries to today's form: renderer names, assets with several categories, palettes without a ramp and fields no longer used. The library format is now 3.12, and an Amaze older than 2.24.0 does not open an updated library.
- While a library is updated, a progress window shows **Updating the library** and the files done.
- A save is refused once a newer Amaze on another computer has updated the library. The panel then shows what the library holds and offers **Update Amaze**. Before, the open session kept saving in the older form.
- An icon, a favorite or a comment saved by another session shows on the open panel's tiles. Before, it showed after the panel was opened again.
- The File section keeps its locations in a library that is read-only.
- When a save over a material cannot keep the old state as a version, the message says that nothing was changed. Before, it advised saving as a new material.
- The message for a failed save of the library reads as two sentences, with the reason first.

## 2.23.0

- A library saved by an older Amaze is updated when it is opened, before anything is read from it. The library format is now 3.9, and an Amaze older than 2.23.0 does not open an updated library.
- A library that cannot be updated stays closed, and the message gives the reason.
- Each version of a material keeps its own list of texture files, and an export of a version packs that version's files.
- A ramp on a material's builder loads with all its points. Before, a ramp with four points loaded with two.
- A list of rows on a builder loads with all its rows, at any depth.
- A material's COP network in the scene is used again only when it comes from the same file.
- **Check Library** lists databases and assets saved by an older Amaze, and **Fix** updates them.
- A restored backup, an imported package and a version put back are updated as they come in.
- Esc during **Convert to** on several materials stops and keeps the materials already converted. Before, it skipped one material and went on.
- When a converted copy of a node cannot be put in its place, the message says the copy was made and gives the reason.

## 2.22.3

- Opening **Online** lists the sources again, once in a Houdini session, so new materials show without **Refresh**. Since 2.21.5 it only showed the list saved on the computer.

## 2.22.2

- The grid and the list keep their scroll position when their rows are sorted again: after a click on a heading, a new asset, a rename or a folder read again. Before, the view jumped to the top.
- Removing a File location that another user of the library also has keeps the comments, icons and favorites of its files, and the question says so. Before, they were removed for every user.
- A File location on the same folder as `$HIP` stays selected when File is opened again or its rows are sorted. Before, the `$HIP` row was selected instead.
- **Locate** onto a folder that is already a location of another user is refused, and nothing moves. Before, the folder ended up with two locations.
- A snippet set on a parameter Houdini will not write shows Houdini's own reason, and a double-click no longer makes a new node instead.
- A file named like one of the library's databases, such as `colors.json`, is imported as a plain file into `import/`.
- A capture for an asset that was deleted meanwhile no longer makes a folder for it.
- **Check Library** no longer lists a comment's picture as a leftover when it lies outside the comment folder.
- A database whose file is gone still shows as missing after `DataBase.json` was lost and written new. Before, it could start again empty.

## 2.22.1

- All text in the Amaze panel, its menus, tooltips and windows is in Lato, the typeface of Houdini's Preferences and node info windows. Before, controls that named no typeface took Qt's default, which on Linux drew the section tabs in Courier.
- The picture on a Code tile is drawn in Source Code Pro, Houdini's code typeface. Before, it was drawn in Courier New, or in Courier on Linux.

## 2.22.0

- An import from PolyHaven downloads several files at once: a material's files together, and the next materials' files while one is being saved. Before, each file waited for the one before it. **Parallel Downloads** in Preferences sets how many files; before, it set only how many previews.
- An online import runs in the background. Houdini stays usable while the files download and is busy only while each material is built and saved. The bar in the Amaze panel shows the progress, and the status line names the material in work, as `3/15  Rock Wall`. **Cancel** beside the bar stops the import once the material in work is saved; the materials already saved stay. Before, Houdini's progress window held Houdini for the whole import, and its second bar was empty.
- **Import to Scene** downloads in the background and then builds every material as one undo step, in the network that was open when it was started.
- A second import starts when the first has ended. Opening another library or user, **Reload** in Preferences, a fix or repair in **Check Library**, and closing the panel it was started in stop a running import.
- Houdini's progress window names the item in work and shows the share done, as `3/15  Oak`, when several scene materials are saved, a gallery is imported or geometry pictures render.
- **GPUOpen** is no longer one of the online sources. Its site refuses Amaze's requests.
- Fixes a Houdini crash that came when Online was opened after one of Houdini's own windows, such as **Start Here**, had been closed.

## 2.21.6

- **Check Library:** **Fix All** removes a favorite whose file is gone, and its question names each one. Before, no fix removed such a favorite.
- **Install Update:** the message shown while another Houdini has Amaze open now says to quit that Houdini.

## 2.21.5

- An online source that cannot be reached has no tab and shows no materials until it answers again. The other sources show what they list now. Before, its tiles stayed as last listed and could not be imported.

## 2.21.4

- **Install Update** keeps your own files and folders in the install folder. It is refused while another Houdini on the computer has Amaze open.
- **Check Library:** **Fix Safe** never removes a favorite. Folders on a Linux share that is not mounted are kept.
- A library whose drive is not mounted is reported as not reachable. Before, it could be started as a new, empty library.
- **Saving with several computers:** two computers that save the same database in the same moment both keep their changes.
- **Versions:** deleting, renaming or selecting a version acts on the material it was opened for, also when the tiles re-sort meanwhile. A render that finishes after a version switch goes to the version it was made for. A save over a material says when its new version could not be written.
- **Comments:** text that cannot be saved stays on the page, marked **Not saved**.
- **Preferences:** **Apply** says when the settings file cannot be read and keeps your changes. A new user can repair a library whose Materials cannot be read.
- **Show in Library** says when the material's renderer is switched off in Preferences.
- **File section:** **Render Image** is offered only on files Amaze can render. On Windows, **New Folder** and **Save Scene** refuse a name Windows does not take.
- **Capture Image** is grey on Node tiles that never show a capture.
- Arrow keys move through the tiles after a click on a section tab. Joining categories with **Hide Empty Categories** on no longer fails.
- Import summaries with more than ten failures say how many more there are.
- **Conversion:** a Karma surface saved without a material builder keeps its displacement. Redshift inverted ranges, contrast and gamma convert with their own values.

## 2.21.3

- A bug hunt across all of Amaze. About 110 fixes; the ones a user meets most:
- **Versions:** a picture captured onto a tile stays with its version. A render that finishes after another version is selected is no longer put on that version. A material saved over with no version made shows no version in use.
- **File section:** **Undo Move** leaves the open scene where it is and is offered only in the library the move was made in. Two files pasted or converted to one name never replace each other. **Paste Folder** names a linked subfolder it leaves out. **Render Image** keeps the old picture until the new one is in, and one Esc stops it on all selected tiles.
- **Check Library:** favorites and locations on a drive that is not connected are kept. A location set aside keeps its name and colour. An asset with two folders is no longer reported as missing its files.
- **Saving with several computers:** a save no longer fails when another computer finished the same change, and a delete keeps the folder of an asset another session edited since.
- **2.0 libraries:** a 2.0 library picked in Preferences is unchanged until **Convert** is chosen, and a conversion that fails leaves nothing half made.
- **Online:** a source that cannot be reached keeps its tiles while the others show new ones. Esc stops an import before each lookup. A failed **Import to Scene** leaves no empty `tex` folder.
- **Conversion:** Redshift Color Mix, Color Splitter and math nodes convert to MaterialX. A Redshift texture's tint, offset, Raw choice and a Bump Map's Flip Y cross to Karma.
- **Panel:** arrow keys move from the selected tile after a sort or a drag on the size slider. A name that holds a tag is shown as typed. Tooltip settings reach windows already open.
- On Linux, **Check Library** keeps an unplugged drive and Linux's own files.

## 2.21.2

- An online source that gives no answer reads `GPUOpen cannot be reached at the moment.`, with its own name, in the status line and in the import's message. Before, an import showed the error of its request.

## 2.21.1

- On Linux in Houdini 22.0.541 the Amaze panel was a white field. Amaze now draws its own progress bar, so the panel loads.
- On Linux, **Undo Move** after **Move To Trash** also takes the file off the trash's list. Before, the trash kept a record of the file, and the next file trashed under that name got a number added to its name.

## 2.21.0

- **Move To Trash** in the File section's menu moves the selected files to the system's trash. **Undo Move** puts them back. On macOS the Finder moves the files, so the first time, macOS asks whether Houdini may control the Finder.
- The counts in the sidebar change as soon as an asset is saved, deleted or moved to another category. Before, a category in the **Node** and **Color** sections kept its old count after a save.

## 2.20.0

- A tooltip opens below the control it is about, or beside it where the panel has no room below, drawn as Houdini draws its own tooltips. Before, a tooltip at the top of the panel could cover its button.
- **Tooltip Delay** in Preferences, under **Show Tooltips**, is how long the pointer rests on a control before its first tooltip shows: half a second to five seconds, 2.5 seconds by default. A tooltip that follows another shows sooner.

## 2.19.0

- **Convert Image** in the File section's menu writes each selected picture beside itself in another format. OpenEXR and TX can be written tiled and mipmapped.
- A drop-down list in a window one row high, such as **Convert Image**, shows its rows as far as the screen allows. Before, it showed one or two of them.
- The **Node** section saves a LOP setup that has an error on its own, such as a Render Geometry Settings LOP without its input. It is saved without its USD file. Before, the save stopped with an error.

## 2.18.0

- Amaze downloads its packages, add-ons, preview pictures and updates from amazelib.com. Before, they came from GitHub.
- The tabs of the Online section start with GPUOpen, and Amaze is the last one. The section opens on GPUOpen.

## 2.17.3

- When an import makes a new container for a selection of nodes, the container gets the values of the network the nodes were saved from, its transform among them. A selection saved with 2.17.0 to 2.17.2 has no such values and comes in plain.

## 2.17.2

- A node setup whose linked material or COP network was saved from a network that is not in the scene: the import makes that network, with the type and name it had, and each missing network above it. In 2.17.0 the import was refused.

## 2.17.1

- A material whose COP network holds a sticky note or a network box is saved with its texture paths intact. Before, such a path could name no node after an import.
- A node setup imported twice into the same network reads its own nodes each time. In 2.17.0 the second import's materials read the first import's COP network.
- A node setup's `op:` paths to its own nodes follow the setup when it comes in under another name. In 2.17.0 they did so only for a setup with linked materials or COP networks.

## 2.17.0

- A node setup saved in the **Node** section takes along the materials and the COP networks that its nodes point to in other networks. A material in `/mat` that a Material SOP names is one, and so is a material in the object's own **Material** parameter. The files they read are copied into the setup's folder in the library.
- An import puts each of these materials and COP networks back in the network it was saved from, under the name it had. When a node there already has that name, the new one gets the next number, and the imported nodes read the new one.
- An object saved whole in the **Node** section comes back with the values it was saved with, its transform and its **Material** among them.
- Library format 3.7: a node setup keeps its linked materials and COP networks in the file `<id>_links.mat` in its folder. A setup saved before 2.17.0 has no such file and stays as it is. A library at format 3.7 opens in Amaze 2.17.0 and later.

## 2.16.4

- In list mode, a click on a column heading sorts the list also when the pointer moves a little while the button is down.
- In list mode, a click on a row selects it also when the pointer moves a little while the button is down. Before, such a click started a drag of the row.

## 2.16.3

- An online material with no preview shows the material icon.

## 2.16.2

- The RAT file icon is redrawn.
- A `.tex` file shows its own icon. It shows it whether **Show Generic File Icons** is on or off.

## 2.16.1

- In list mode, a click on a column heading sorts the list on every click. In 2.15.1 and 2.16.0 the click did nothing when the pointer moved while the button was down.

## 2.16.0

- The **Amaze** menu on a node's right-click is in a new order: **Save to Library**, **Show in Library**, **Load Library Version**, **Convert to Redshift**, **Convert to Karma**. A divider separates **Amaze** from Houdini's own entries above it.
- **Save** is renamed **Save to Library**. **Change to Library Version** is renamed **Load Library Version**.
- **Convert to Redshift** and **Convert to Karma** ask first. **New Material** builds the converted material beside the old one, and **Swap** puts it in the old one's place. The two **Convert and Swap** entries are removed.

## 2.15.1

- In list mode, dragging the edge of a column heading sets the column's width on every drag. Before, every second drag did nothing.
- Dragging on a column heading no longer moves the list sideways.

## 2.15.0

- A material node that was saved to the library or imported from it has **Show in Library** on its right-click menu, under **Amaze**. It selects the material's tile in the Amaze pane and scrolls to it, with the search and the filters cleared. A Reference LOP that Amaze made has the entry too.
- **Change to Library Version**, on the same menu, replaces the node with the material as the library holds it. Amaze asks first. The new node has the old node's name and place, and one undo puts the old node back.
- A material import that fails after its node was made removes that node.

## 2.14.0

- A USD file's Info shows four more rows when the file has them: **Kind**, **Variant Sets**, **Materials** and **Missing Files**. Missing Files counts and names the layers and textures the file refers to that are not on disk.
- **Render Image** on a USD file in the File section renders it with Karma and the file's own materials, in the background. Before, it made the viewport picture.
- **Render Image** on a LOP setup in the Node section renders its USD file the same way.

## 2.13.0

- Library format 3.6: a LOP setup in the Node section is also saved as a USD file, `<id>.usd`, in its folder. The file holds what the saved nodes produce by themselves, at the frame of the save. A LOP setup saved before 2.13.0 gets its file the next time it is saved, set to Reference or rendered with Render Image. A library at format 3.6 opens in Amaze 2.13.0 and later.
- A LOP setup's **Settings** window has **Import As**, with **Copy** and **Reference**. Copy builds the nodes in the scene, as before. Reference brings the setup's USD file into Solaris as a Reference or a Sublayer, as **Import USD As** in Preferences ▸ Library is set.
- A LOP setup's tile shows a picture of its geometry, and **Render Image** is offered for it.

## 2.12.0

- Library format 3.5: every material is also saved as a USD file, `<id>.usd`, in its folder. The file is written again each time the material is saved. A material saved before 2.12.0 gets its file the next time it is saved or set to Reference. A library at format 3.5 opens in Amaze 2.12.0 and later.
- A material's **Settings** window has a new menu, **Import As**, with **Copy** and **Reference**. Copy builds the material in the scene, as before. Reference brings the material into Solaris as a Reference LOP that points at its USD file in the library.
- A material set to Reference comes in as a Reference LOP on a drop on a prim, a drop in a LOP network, **Import** and **Swap Material**. In a Material Library LOP, in `/mat` and in a Material Network it is imported as nodes.
- The Material section's Filter menu entry **Scene** is now called **Current File** and has an icon of its own. MaterialX has a new icon in the menus.

## 2.11.0

- The Material section's Filter menu has **Scene**, which shows the library's materials that the open scene holds.
- An image from the File section makes an RS Texture node in a Redshift material builder and an image texture node in an Octane material builder. Before, it made a MaterialX Image node there, and no node in a classic Redshift builder.
- **Customize** on a tile's right-click menu is now called **Settings**.
- Preferences: the **UI** page is now called **General**.

## 2.10.3

- The Favorite icons are redrawn. A speaker, a cloud and an eye replace the sun, the triangle and the play triangle, and the bookmarks come in eight new colors.
- A Favorite set to an icon that is gone shows the heart.

## 2.10.2

- On Windows, an online import no longer stops with `The download could not be put in place` when Windows refuses to rename the download's folder for a moment. Amaze tries the rename again.

## 2.10.1

- On Windows, a submenu of the right-click menu stays open while the pointer moves along its row. Before, a gradient's **Interpolation** and **Copy Color** submenus closed and opened again as the pointer moved.
- On Windows, the File section no longer lists hidden files and folders such as `desktop.ini` and `Thumbs.db`, and folder counts leave them out.
- On Windows, Preferences ▸ Open Log shows the log selected in Explorer when its path has a space. Before, Explorer opened Documents.
- Check for Updates, the online library and Add-Ons also trust the certificates installed on the computer. Before, they could not connect on a network whose proxy uses its own certificate.
- List view: a right-click on the column headings no longer clears the selection or opens a menu.
- A right-drag zoom on a maximized picture no longer opens the sidebar's menu when it ends over the sidebar.

## 2.10.0

- A right-click on a tile's heart shows 16 icons over the picture. Click one to use it as that tile's Favorite icon in place of the heart.
- The icons are the heart, a sun, a triangle, a box, a lightning bolt, a person, a star, a play triangle and a bookmark in eight colors.
- With several tiles selected, the icon goes to all of them. A click on the icon turns the Favorite off, as before.
- An Amaze before 2.10.0 shows these Favorites with a heart.

## 2.9.0

- Preferences ▸ Add-On shows the Houdini license an add-on's nodes were built with under its version, where it showed the author. Shapes reads `license: Indie`.
- An add-on package carries that license and no author. An Amaze before 2.9.0 refuses such a package and says to update Amaze. An add-on installed before 2.9.0 has no row on the page until Check for Updates has installed its new version. Houdini loads its nodes as before.

## 2.8.2

- Tiles show their second line of text again, for example `MaterialX` under a material's name. It was missing on every tile that has an icon on that line.
- Switching tabs, scrolling, searching and picking a category are faster. Refresh in the File section no longer redraws the tiles of files that didn't change.
- File section: the selected file stays selected after Refresh, New Folder, a move or a paste. Info, Comments and the maximized picture stay on it.
- File section: `.psd`, `.sgi`, `.dds` and the other image formats whose tiles show a picture can now be maximized.
- Swap Material no longer deletes a material that another object still uses.
- Files can now be dropped on a USD Import TOP, an Assign Prototypes LOP and a Component Output.
- Dropping a material where it can't be built shows the miss indicator, and the status line gives the reason.
- Convert to copies the material's COP network from the library, not the edited one in the scene.
- Saving several materials, Convert to, Gallery Import and an online import each end with one message. It lists refused saves and materials that use an image sequence, which used to open a window each.
- Gallery Import continues with the rest of a Material Library entry when one material can't be saved. A refused Gallery Import or online import removes the categories it added.
- When a material can't be imported, the message gives the real reason. Before, it always named a missing node type.
- Check Library: Fix All and Fix Safe now do the other fixes when you choose Leave Them for a missing database. Repair offers the newest backup that can be read.
- When a version can't be selected, the status line gives the reason. The message for a database file that can't be read names the file.
- Info pane: Format shows `Hip`, `Hipnc` or `Hiplc` for a scene file, as its tile does, and `PIC.GZ` for a `.pic.gz` file.
- A material imported into a material network inside an object subnet gets its COP network next to it. Before, it was created in `/obj`.
- Swap Material in Solaris is faster on large stages. So are quick clicks between large File folders and the right-click menu with thousands of files selected.

## 2.8.1

- A scene without a capture shows its spiral cut out of a square, light while the scene is open in Houdini and dark otherwise. The ball in the file icon and the rat in the `.rat` icon are smaller. The Material Filter menu lists its renderers right under All, like the other Filter menus.

## 2.8.0

- A maximized picture can show its histogram. The pulse button in the bottom-left corner swaps the picture for four lines, blue, green, red and brightness, and the X brings the picture back at the zoom it had. The lines fill the view at any size. They count the file's own values, so an EXR shows how far it goes below 0 or above 1.

## 2.7.0

- The File section shows the folders inside the folder you are looking at as tiles, before the files. A double-click opens a folder and selects it in the sidebar. Its right-click menu is the sidebar's: Copy Folder, Paste Folder, Copy Path and Show Location. Files dragged onto a folder tile move into that folder. A folder can be a favorite and have comments, and it stays in the grid whichever kind the Filter shows.
- While a tile is dragged over the sidebar, the grid or the list, a small tile outline follows the pointer, and two stacked tiles when several are dragged.
- A scene with no captured picture shows a new icon, a spiral that is light while the scene is open in Houdini.
- Zooming out of a maximized picture stops at the whole picture. Press `G` to maximize the selected image, and `G` again for the grid. The key is Maximize Image in Edit > Hotkeys, under Houdini > Panes > Amaze.
- With Double-Click Maximizes Images on in Preferences ▸ UI ▸ File Tab, a double-click on an image file shows its picture across the grid area, as `G` does. A double-click on a maximized picture shows the grid again, as `G` does.
- A maximized portrait photo opens as fast as a landscape one. Before, a photo that its camera stored turned took longer to appear.

## 2.6.0

- OpenImageIO reads the pictures of the File section, the tiles and the maximized picture alike. Tiles of EXR, HDR and other float files are shown with the OCIO display view, as the maximized picture is.
- A file OpenImageIO cannot read, such as `.rat`, `.pic`, `.gif` or `.dng`, shows its file icon. Render Image on its tile makes its thumbnail with Houdini's iconvert. The Render RAT Files switch is gone from Preferences.
- Thumbnails made by earlier versions stay until their file changes or Render Image makes them again.

## 2.5.1

- Tiles with no picture show new icons. A file is a page with a ball, a `.rat` file is a rat in a page, and the page outline of the file icons is 2 px. An Online material is a filled ball, and the Colors and material icons have a shadow.

## 2.5.0

- Comments and Info share one pane on the right. The new button at the right end of the toolbar opens and closes it, and the two buttons in its header switch between Comments and Info. Press `I` or `C` to open it on Info or Comments, and again to close it. The Info pane no longer shows a picture of an image file. The Online button has a new icon, and the Favorites heart a new colour.

## 2.4.0

- An image file in the File section can be maximized. Select one image and press the new button left of Refresh, and the picture fills the grid area. The mouse wheel or a right drag zooms in to the file's own pixels, a left or middle drag pans, and `H` shows the whole picture again. Left and Right show the image before and after it. A second press on the button shows the grid again.

## 2.3.0

- The File section knows more formats Houdini reads. `.vdb`, `.off`, `.pdb`, `.poly` and `.bpoly` are geometry files, and thirteen picture formats such as `.psb`, `.sgi` and `.dds` are image files. These, `.bgeo.sc` and `.bgeo.gz` have their own generic file icon.
- Amaze never renders `.bgeo.sc`, `.bgeo.gz` or `.vdb` files, so a folder of thousands of cache files starts no rendering. Before, `.bgeo.gz` files were rendered one by one, and a `.bgeo.sc` tile was empty.
- Geometry pictures in the File section are taken by a perspective camera with a 100 mm lens, from slightly above. Before, an orthographic camera took them, and in Houdini 22.0.522 and 22.0.523 they came out black.

## 2.2.0

- The File section has a Refresh button at the right end of the section tabs. A press lists the folder shown again, so a file that another program saved there shows in the grid.

## 2.1.4

- Amaze no longer keeps a File tile's converted picture in memory as well as on disk. Before, each one stayed in memory for the session, up to 256 MB in all.

## 2.1.3

- Customize shows the tile's own picture when **Image** is chosen. Before, a file's tile often showed the generic file icon there instead.

## 2.1.2

- On Windows, the first click on a section tab after the network editor changed network switches the section. Before, it only marked the tab, and a second click was needed.

## 2.1.1

- Preferences ▸ UI ▸ **Hide Empty Categories** is off on a new install. Before, it was on, which hid a new category until an asset was in it. An existing install keeps its setting.

## 2.1.0

**Materials: saving and importing**

- A double-click or **Import** on a material, **Import to Scene** and **Generate Material** build the material only in the Material Library, `/mat` or Material Network the network editor shows. In any other network a message says where to go. Before, from `/obj` or `/out` they built it in `/mat`, and inside a geometry object a double-click made a Material Network there.
- A texture path that changes over time, such as an image sequence, stays as written when the material is saved, and a message says that its images are not copied into the library. Before, the current frame's image was copied and the path was changed to that one file.
- A material saved with a `<UVTILE>` or `%(UDIM)d` texture takes every tile with it into the library. Before, only `<UDIM>` did.
- A picture read by a File node in a material's Copernicus network is copied into the library with the material. Before, the saved material kept reading it from where it was.
- An imported material gets its own Copernicus network. Before, it could take a network of the same name that belonged to another material, and Convert to could save that network into the copy.
- Two textures of one material whose names differ only in capital letters are both kept in the library. Before, the second replaced the first.
- A control with a single keyframe is saved with it. Before, its value came back as 0 with a key at frame 1.
- A node setup that holds a node of a plugin this Houdini does not have is refused with the node type named, and nothing of it stays in the scene. Before, it was imported with another node in that node's place.
- **Gallery Import** makes a material of each material in a Material Library entry. Before, such an entry was skipped.
- **Gallery Import** and an online import name every material that could not be saved in their closing message. Before, each one opened a window of its own first.
- An online material is built with the surface its MaterialX file names for it. Before, a file with two surfaces gave the first one, and a file whose surface is a glTF PBR or a USD Preview Surface was refused.
- An online material that wires an input Houdini's node does not have is imported without that input, and the input is named. Before, the whole material was refused.

**Convert to**

- A conversion between MaterialX and Redshift carries dispersion, transmission depth, scatter colour and its anisotropy, Thin Walled, subsurface anisotropy and the coat's bump. An input that is wired or changed and has no counterpart is named in the report. Before, these were left out and nothing said so.
- A conversion to Redshift keeps where a texture sits: a Place2D, or a scale, offset or rotation in front of an image, goes onto the Texture Sampler, and a placement the sampler cannot hold is named in the report. Before, the texture came out unplaced.
- A Redshift displacement converted to MaterialX keeps its Change Range. Before, the range was lost.
- A value set on a promoted control crosses, and the report says that the control itself did not. Before, the input got the default.
- A material that mixes two surfaces becomes a Redshift Material Blender. Before, it became a Color Mix.
- A bump node converts to a Redshift Bump Map. Before, it was left out.
- A Redshift ramp that Octane cannot take is left out and named. Before, the node that drove it was wired into the colour the ramp fed, and the copy showed a black-to-white gradient.
- The report names a second Bump Map on a Redshift output and a measured metal inside a mix when they are left out.

**Drag and drop, double-click**

- A file dropped on a node goes only into a parameter that reads that kind of file. Before, an image dropped on an object went into its Select Script, and a file dropped on a Geometry ROP into its Output File.
- An image dropped or double-clicked in a Copernicus network makes a File node. Before, it made nothing.
- A Python snippet makes a Python Script node in Solaris and in a TOP network, and a VEX snippet a Wrangle in a Copernicus network. Before, they made nothing there.
- A Python snippet dropped on a Python Script TOP goes into its script. Before, it went into Custom Python Bin.
- The outline of a dragged tile shows only where the release will make a node. Before, a snippet, a ramp, an image or a geometry file showed it over networks that cannot hold it.
- A geometry file dropped on `/mat`, `/out` or a Copernicus network is made in `/obj` and placed by Houdini. Before, it was put at the pointer's coordinates of the other network.
- A tile released over a window that covers a pane is not dropped into that pane.
- **Swap Material** that Houdini refuses changes nothing and says why on the status line. Before, the new material was imported and the prim kept its old one.
- **Swap Material** on an object keeps the old `/mat` material while a Material Library in Solaris still loads it. Before, it was deleted, and those prims lost their material.
- A material dropped on a prim while the viewer is inside a LOP subnet with no display flag gets its menu. Before, the drop was a miss with no reason, or made its nodes inside the subnet.
- A Code, Colors or image tile released where nothing takes it says so on the status line.
- **Amaze ▸ Save** saves the rest when a network box, sticky note or dot of the selection is deleted while the Save window is open. Before, nothing was saved and nothing said why.
- The Save window for a ramp opens on the category the Colors tab shows. Before, on the first one in its list.

**File, Colors, Online**

- The size limit for a picture in a File location holds for Photoshop, TIFF and DNG files too. One over the limit is skipped before it is read into memory.
- With two panes on File, a folder click or Cancel in one pane leaves the other pane's conversions running, and a tile whose conversion was stopped shows its file icon. Before, the other pane's stopped too, and its tiles stayed empty.
- A Colors tile draws its ramp as Houdini's ramp gives it, for every interpolation. Before, a Constant ramp was drawn as equal bands and every other ramp as straight blends between its keys.
- An Online tile whose picture could not be fetched shows the online icon, and the picture is asked for again when Online is opened again. Before, the tile stayed empty.
- A source that answers a request for part of a file with the whole file is stopped after the part asked for. Before, the whole file was read into memory, and SimReady's list and imports failed.
- A SimReady import holds less memory: 36 MB at its peak with 16 MB textures, where it was 92 MB.
- With two Houdinis on one library, a material the other one updates shows its new version count, Version and Type here. Before, they stayed as they were until the library was read afresh.
- Another session's save is taken in faster: 3 ms for a library of 10,000 materials, where it took 344 ms.

**The library**

- When the library's drive or share goes away while Houdini is open, the grid keeps what it showed and a change is refused with the reason. Before, a rename showed the raw error and emptied the grid.
- A save that fails says why in plain words, such as `the disk is full`. Before, the alert held the raw error.
- Two Houdinis on one computer with different Cache Paths share one lock for a library. Before, each took its own, both could write at once, and one save could overwrite the other.
- Quitting Houdini during a move of several files keeps the comment, icon, capture and heart of the files already moved. Before, they stayed under the old place.
- A file's capture stays where it is when a move fails. Before, it was deleted.
- A material renamed while its record file cannot be opened is caught up at the next save. Before, its folder kept the old name.
- Selecting a version shows the other sessions' changes in every pane, and a Select that fails says why.
- **Check Library**: **Fix All** asks before it writes a new database for one that is missing. A material that has its network file but no record file is reported as that, and a fix writes the record again. Before, Fix All wrote the database unasked, and removed such a material.
- When a fix is refused part way, Check Library lists what was done and says why the rest was not. Before, it said that nothing was changed.
- A comment is saved faster: 6 ms with 1,000 comments, where it took 58 ms.
- Check Library is faster on a large library: Fix All with nothing to fix takes 136 ms at 5,000 materials, where it took 218 ms.

**Add-ons, packages, updates**

- An add-on is not installed while another Houdini on the computer is installing an add-on or an Amaze update, and the Add-On page says so. Before, both ran at once and the add-on could end up with files missing.
- After an Amaze update is installed, the Python parts of Amaze not yet used in the session keep working until the restart. Before, they were read from the new release into the old running code and could fail.
- A package from the store goes through the same checks as **Import Package**.
- A package whose `package.json` unpacks to more than 64 MB is refused.

**The interface**

- The side panes' header, the Comments page and its text, a tile's card, a toolbar button that is on and the drag name tag take their colours from Houdini's theme. Before, they kept the default theme's colours under every theme.
- Tile pictures and Amaze's icons are sharp at a Global UI Size above normal. Before, they were read at the normal size and stretched.
- With Comments or Info open, a Shift-click shows the tile clicked. Before, the pane stayed one tile behind.
- A comment line typed just before a library switch is saved in the library it was typed in. Before, it was lost.
- Closing Preferences on the File tab keeps the selection and the place in the grid. Before, every close rebuilt the folder's tiles.
- In the code window, the line numbers stay beside their lines below a line that wraps.
- A toolbar menu taller than the pane scrolls. Before, its rows past the pane's edge could not be reached.
- The size slider is faster: a step takes 21 ms with 168 marks on screen, where it took 55 ms.

## 2.0.40

- A material saved with a UDIM texture takes every tile with it into the library. Before, no tile was copied, and the saved material kept reading the tiles from where they were.
- Customize on several tiles changes their image, icon or colour only when you pick one in the dialog. Before, every selected tile took the first tile's image, even when only a tag was typed.
- **Amaze ▸ Save** on a node saves the nodes selected in that node's network. Before, it also took nodes selected in other networks, and the save could be refused.
- A double-click on a tile makes its node without a refusal on the status line. Before, with a node selected that could not take the tile, the status line said so although the node was made.
- **Convert to** keeps a material's COP network. Before, the converted copy was saved without it, and its textures from that network read nothing.
- A File location is listed in the background. Before, Houdini waited until the folder was read, which took long on a slow or disconnected network drive.
- A comment saved from one pane keeps what another pane or another user added, changed or removed in it meanwhile. Before, the save could delete it.
- With two Houdinis open on one computer, a library switch in one leaves the other on its own library. Before, the other one took the new library into its settings while still showing the old one, so a rename there was not saved and a comment went to the other library.

## 2.0.39

- A Redshift Bump Map set to Height Field is converted to a bump node. Before, its height texture was read as a normal map, and the converted material came out smooth.

## 2.0.38

- A geometry or USD file dropped into a network is made at the drop point, and the network's display node stays the one it was. Before, it was wired below the display node and took the display, as Import does.

## 2.0.37

- A click outside an open right-click menu only closes the menu. Before, a right-click elsewhere opened a new menu at once, and a left-click also reached the tile under it.
- A double-click while a menu is open leaves the menu open.
- A right-click made straight after another click on the same spot opens the menu. Before, it opened nothing.

## 2.0.36

- A USD file brought into Solaris becomes a Reference node, or a Sublayer node if Preferences ▸ Library ▸ Import USD As says so. Before, it was wrapped in a SOP Create.

## 2.0.35

- Fixes a submenu that could stay on screen after its menu closed.

## 2.0.34

- The File sidebar's right-click menu has Copy Path and Show Location for the folder on the row.

## 2.0.33

- Fixes the right-click menu on Material tiles not opening when the Scene View was on a LOP network without showing a USD stage.
- A second right-click on the same spot closes the open menu and opens it again. Before, it did nothing.

## 2.0.32

- Fixes a submenu that opened over its own menu at the right edge of the screen, at a UI scale above 1.

## 2.0.31

- Paste Folder on the folder that was copied puts a copy inside it, made from what the folder held before the paste.
- A File sidebar row's count includes its subfolders, so a folder of five folders reads (5).

## 2.0.30

- The File sidebar has no All row. `$HIP` is its first row, for a scene not saved yet too, and its name is orange while another row is selected.
- Fixes the File sidebar's right-click menu not opening below the last row.

## 2.0.29

- The File sidebar's right-click menu has Copy Folder and Paste Folder. A pasted folder comes with everything in it. When a folder of that name is already there, the two are merged.
- In the same menu, Rename opens its window directly, and Set to Default is a row of its own.

## 2.0.28

- Fixes a temporary folder left behind on Windows after a picture render, when a program the renderer started was still running.

## 2.0.27

- A right-click menu opens when the button is let go, as Houdini's own menus do. It stays open until you pick a row, press Escape or click elsewhere.
- Fixes a Houdini crash on the Mac that came after opening many menus.
- The Import/Export, Filter and Comments pane + menus open inside the Amaze pane. A second press on the button closes its menu.

## 2.0.26

- Import Package refuses a package made by an Amaze older than 2.0.6 and names the file.
- A COP network's picture renders from the output node its save recorded. When that node is gone, the tile keeps its icon.
- Check Library puts a recovered material whose category was deleted in Recovered.

## 2.0.25

- Menus and drop-down lists are their right size at every UI scale, and a click just beside or below one now closes it.
- A menu opens at once, without a fade.
- Hold the right button to open a menu, move onto a row and let go to pick it. Let go off the menu to close it.
- A menu that does not fit below or right of the pointer opens above or left of it.

## 2.0.24

- The search box in the pane's toolbar is Houdini's own search field.
- The Info pane writes file sizes the way the rest of Amaze does, such as `1.5 KB`.

## 2.0.23

- A material's picture renders faster. Each render starts only the renderer it uses, not Karma, Octane and Redshift every time.
- A render keeps Redshift's cache and log in Amaze's own folder, apart from the open Houdini's.
- Redshift renders with the samples set for it in Preferences.
- Redshift renders a picture as one bucket. Pictures render without motion blur in every renderer.

## 2.0.22

- Render Image on several materials builds each material once, straight into the stage it renders in, instead of in /mat and again in the stage.
- Renaming or editing one tile saves that tile's record, not every record in its database.
- Amaze reads and saves its databases without copying them in memory.
- A new library adds its starter palettes and snippets in one step.
- Fix All reads the library folder once.
- Moving files in File moves their captures in one step, and each pane updates their tiles once.
- With Info open, selecting many tiles reads each selected row once instead of once per column.
- After a render, a save or a geometry thumbnail, the node selection is put back with one check per node.
- A tile picture waiting to load starts as soon as a loader is free.
- Convert to on tiles shows a window only when a material was not converted whole. A whole conversion is reported on Houdini's status line.

## 2.0.21

- Converting between Redshift and Karma makes one image node for a texture that feeds several inputs, and wires each input from the output it comes from. An alpha wired to opacity stays the alpha.
- Converting from Karma takes the surface wired to the material's output. From a Collect, a conversion takes the shader made for the renderer it converts from, not a USD Preview Surface wired beside it.
- A converted metal keeps its roughness, weight, thin film and normal.
- A Redshift OpenPBR material converts to Karma as an OpenPBR surface.
- A converted Redshift copy with only its displacement wired is reported as rendering black.
- Importing a `.mtlx` file wires each connection from the output it names, and reads inputs set on a node graph's interface.
- Swap Material changes the material where it is bound. For a prim in a Collection Based assignment, every prim in that collection changes and nothing outside it does. A binding made for Full Render can be swapped too.
- Save saves the nodes it was opened with. A node deleted while the Save window is open is named in the status line and is not saved.
- Dropping nodes on the Amaze pane leaves your network selection as it was.
- A Node tile dropped into a network that refuses it shows the miss indicator.
- Convert to Redshift is offered on materials only, not on an object subnet that holds a material network.
- Going back to a section selects the category you had, also when two categories share a name.
- Online: choosing a category scrolls the grid to the top. Refresh during the first listing starts a new listing.
- A thumbnail render ends when husk exits, also when a process husk started keeps running.
- Geometry Style in Preferences lists the flipbook's own shading choices. A Geometry Style chosen in an earlier Amaze, other than Hidden Line Ghost, is used as Hidden Line Ghost.

## 2.0.20

- An icon in a menu is drawn in the colour of its name, so it turns dark on the row under the pointer and grey on a greyed row.
- The MaterialX, Redshift and Octane icons in menus are drawn at their own size, 6 px left of their name.

## 2.0.19

- The Amaze folder no longer holds Amaze's tests and their six test materials. Installing this update removes them.
- Windows: an update waits a moment for a program that is reading one of its new files, such as a virus scanner, instead of stopping with `Access is denied`.

## 2.0.18

- With two Amaze panes open on one library, a library switch in Preferences moves both panes and closes the Save, Code, Customize, Versions and Name windows of each.
- Each Amaze pane's sidebar counts follow its own Filter, and each pane browses its own folder in File.
- A heart, icon, comment or capture set in one pane shows in the other at once.

## 2.0.17

- Library format 3.4: a material's versions keep its COP network. Switching to an older version brings back the COP network it was saved with. A library at format 3.4 opens in Amaze 2.0.17 and later.
- Two Houdinis adding a version to one material at the same moment both keep their version.
- Check Library puts a version file back in the material's version list when the list does not name it, with its number and date.
- A comment you edit keeps the name of the person who wrote it.
- A `settings.json` this Amaze cannot read, such as one from a newer Amaze, is copied beside itself as `settings.json.unreadable`, and Amaze saves no settings over it.
- If another Houdini on the computer is installing an Amaze update, Install Update says so and installs nothing.
- Quitting Houdini during a file move keeps the hearts, comments, icons and captures of the files already moved.
- Closing the Amaze pane while Online is loading stops its downloads first.
- The Info pane reads one file at a time. Stepping through large images reads the one you stop on.
- An Online preview appears on its tile once it has been downloaded whole.

## 2.0.16

- Windows: a new material's files are saved in the one folder named for it. A save could put them in a second folder, named `asset__` and the material's id.
- Windows: a comment picture whose path leads outside the library is not shown.

## 2.0.15

- The comment in `toolbar/Amaze.shelf` says why the Amaze actions are shelf tools: a shelf tool's hotkey works anywhere in Houdini, the viewport too.

## 2.0.14

- Tooltips are shorter, and Preferences ▸ UI ▸ Show Tooltips turns them off. The Versions window has no tooltip over its list or on its Delete button.
- The sidebar, View, Filter and Comments menus have an icon on each row, as the tile menus do.
- In the sidebar menus, Add is now Add Category, and Add Location in File.
- A greyed-out menu row keeps its icon the same grey as its text under the pointer.

## 2.0.13

- Save to Amaze and Customize: Return accepts the window while a drop-down menu has the focus, as it does from a text field.

## 2.0.12

- Geometry and USD previews fill their picture again. On Houdini 22.0.504 and later they were drawn small in the lower left corner. A preview made before this update stays until you use Render Image on it.
- Tile pictures are sharp on Retina screens.
- A material with two or more versions shows a versions mark on its tile.
- The tile's favourite, run and renderer icons are redrawn.

## 2.0.11

- The code of the old widget panel is removed.

## 2.0.10

- The Amaze pane is the QML pane. The pane type Amaze (QML) is gone, and a desktop saved with it has to be saved again.
- File: a folder in the sidebar shows its path as a tooltip.

## 2.0.9

- Amaze (QML): Customize, opened from a tile's menu, with the tile's name, category, tags, and its picture or a custom icon.
- Amaze (QML): a drop-down menu with a long list shows as many rows as its window is tall and scrolls the rest. A scroll bar sits beside the rows.
- Customize: when the library refuses an Apply, the next Apply or Accept writes the same edits.

## 2.0.8

- Amaze (QML): the Info pane and the Comments pane, each opened from its toolbar button.
- Amaze (QML): I opens and closes Info, and C opens and closes Comments. Both keys can be changed in Edit > Hotkeys, under Houdini > Panes > Amaze.
- Amaze (QML): a grid or list that shows everything has no scroll bar.
- Comments: Undo gives back a to-do that Backspace turned into plain text.
- Comments: the add button has a new icon.

## 2.0.7

- Categories: when a sync leaves two categories with the same name in a section, Amaze asks once: Join, Keep Both or Cancel.
- Categories: when you and someone else rename one category two ways, Amaze asks which name to use.

## 2.0.6

- A library saved by a newer Amaze stays closed until Amaze is updated, whichever of its three format numbers is newer.
- Online: an import names the textures that were not downloaded.
- Packages: an asset package exported by this Amaze is format 5. An older Amaze refuses it and says to update.

## 2.0.5

- Amaze (QML): the tab bar has no outline.

## 2.0.4

- Amaze (QML): a menu opened near the bottom of the screen moves up and shows every row.

## 2.0.3

- With two panes open, a pane that saves twice keeps the settings the other changed.

## 2.0.2

- Color: every tile runs top to bottom, whatever its interpolation.
- Amaze (QML), File: a click on a folder shows that folder.
- Amaze (QML): the views scroll by the wheel, not by dragging.
- Amaze (QML): the sidebar's move line shows whole.
- Preferences ▸ UI: Qt Mouse Scroll Wheel Fix is removed.

## 2.0.1

- Versions window: a Select or a Delete that could not be done shows a message naming the version.
- Amaze (QML): the Versions window's Select and Delete buttons are narrower, with more room around the list.
- With two panes open, saving in one keeps the settings the other changed.

## 2.0.0

- Library format 3.3: each material, node setup, snippet and color keeps everything it owns in one folder named after it: its network, record, picture, textures, versions and the pictures pasted into its comments. Renaming an asset renames its folder, and deleting it moves the folder to the library's trash.
- Opening a 2.0 library asks once to convert it to 3.3. Until then this Amaze does not open or change it. An older Amaze cannot open a 3.3 library.
- Each material keeps its own copy of every texture it uses, in its folder.
- Versions are for materials only. In the code editor, Apply saves the snippet.
- Check Library: one report, then Fix Safe or Fix All. Fix Safe changes nothing that could be lost. Fix All also moves the files it names to the library's trash.
- Info: Size counts every file in the asset's folder.
- Convert to keeps the material's licence.
- A save that fails or is stopped leaves no files behind, and an asset's record that cannot be read is never written over.
- A library opens only with a user selected.
- Categories are stored by id. A rename changes the name in one place, and every asset in the category follows.
- An imported package puts each asset in the category the package names.
- Saving over a material keeps the state it had as a version. With Versions off, the save replaces the material and makes no version.
- Versions is a row in the right-click menu of a material with two or more versions.
- Tile menus: Import replaces Load Asset, and the rows have icons.
- Material menu: Swap Material puts the material on the one object or prim selected in the scene viewer, in one undo step.
- Color menu: Interpolation sets every key of a palette to the curve picked.
- A material dragged into a Solaris viewer opens Houdini's own menu where it is dropped, and the row picked imports and assigns it.
- Geometry: a double-click or Import does what Houdini's File ▸ Import ▸ Geometry does.
- File: the open scene's tile follows Save, Open and New.
- File: a location is the same location for every user of the library, and each user keeps their own name for it.
- Comments are saved at once, and they follow their files when a location changes.
- Online: a downloaded material's files are kept in the material's own folder. Import to Scene downloads into $HIP/tex.
- Check Library: a database that cannot be read is offered Repair when the library opens. In Preferences ▸ Library the light is red with Repair, yellow with Fix and green with Check.
- One message names every material whose renderer is not loaded. Online Materials names each site it could not reach, and an export names each texture it could not find.
- Preferences ▸ UI: Qt Mouse Scroll Wheel Fix, off by default. Scroll Speed and MB of RAM Cache are removed.
- A renderer switched off in Preferences hides its materials under All too. Hide Empty Categories hides them under the Filter's All too.
- New pictures for RAT files and for a drop that misses.
- Amaze (QML): a second pane, with the interface rebuilt on Houdini's QML controls. It has the toolbar, the section tabs, the sidebar, the grid and list, the menus and the Name, Versions, Save and Code windows. Info, Comments and Customize are in the Amaze pane only.
- Amaze (QML): Favorite sits in the tile's corner, and Run in the middle of a Python snippet's tile. A comment, the open scene and a running snippet show as marks on the tile's second line.
- Amaze (QML): the Versions window has Delete. It moves the version to the library's trash, where it is deleted after 30 days.

## 1.48.3

- Moving files: the scene open in Houdini is still never moved; the move itself now checks it.

## 1.48.2

- A favorite follows its file for every user of the library: when the file is moved, and when it is deleted or its folder is removed, it goes the same way as the file's comments and tile picture.

## 1.48.1

- A render, viewport capture or download that is stopped or fails leaves the library as it was: tile pictures, downloaded materials, package files and copied textures are written whole or not at all.
- Saving a material whose save fails leaves no copied texture files behind.

## 1.48.0

- Preferences: Houdini's own Preferences window, with the pages listed on the left, the settings in groups, and Search, which finds a setting on every page.
- Preferences: the pages are Library, Render, UI, Add-On and About. UI holds what was on Look and Show/Hide; Write Paths As is on Library, and Add-On beta versions on Add-On.
- Preferences: every setting takes effect with Apply or Accept, including the library and user picked, Cache Path, Versions and the add-on switches. Cancel closes without them, and the arrows undo and redo changes not yet applied.

## 1.47.1

- Sidebar: a category moved by dragging is the one you picked up, even if the list changes during the drag.
- Versions: the date is never cut short, even with a large interface font.
- Info pane: a click on the line under the preview no longer saves anything; dragging it still does.
- Amaze follows a colour theme switch in Houdini at once: the toolbar, size slider, sidebar, grid and tiles change with it.
- Manage Libraries: a library that cannot be reached is shown in the theme's dim text colour.

## 1.47.0

- Section tabs: Houdini's own tab bar, each tab with its section's icon beside its name. Cancel is a standard button.

## 1.46.1

- Sidebar: dragging a row to reorder it works again.
- Sidebar: Ctrl-clicking the selected row keeps it selected, and clicking the selected row shows it again.
- Sidebar: holding an arrow key shows the row it stops on, instead of listing every folder on the way.
- Preferences: System File Icons and Render RAT Files change the File tab in every open panel.
- After Esc ends a drag, moving the mouse no longer starts Qt's own drag of the tile.
- A category moved in a library that won't save the change goes back to its place.

## 1.46.0

- Dragging a material over an OBJ viewport lights the object the way Houdini's own drags do. The selection is not changed, so the scene view and the network editor stay where they are.
- Esc cancels a drag.
- The name tag of a drag is hidden while another application is in front.
- Preferences: OBJ Drag Outline is removed.

## 1.45.1

- Section tabs: a tab under the pointer has a highlight behind it, and the tabs' highlights meet in the middle, like Houdini's own tabs.

## 1.45.0

- File: **System File Icons** in Preferences ▸ Look. On, a file with no preview shows its system icon. Off, it shows the generic file icon.

## 1.44.0

- Every list is the same kind of table, painted by Houdini: the sidebar, List mode, the Info pane's rows, Versions and Manage Libraries.
- Sidebar: a row's colour sits first, then Houdini's arrow and the name. A category is shown as soon as it is selected, by mouse or by the arrow keys.
- Sidebar: drag a row to reorder it. A line shows where it will go. The half-second press is gone.
- Info pane: label and value are plain table cells; a long value is cut in the middle and its tooltip shows all of it.
- Versions and Manage Libraries: two columns, and the selected row has Houdini's selection colour.
- Section tabs: the icons keep their outlines, the Color tab has a new icon, and the tab strip has Houdini's tab bar colour.
- Tiles: the default pictures are redrawn and share one dark ground.
- Preferences: one line runs under the tab bar from edge to edge.

## 1.43.0

- Section tabs: each tab shows its section's icon before its name.
- Info pane: the picture and the table scroll together as one page.

## 1.42.0

- Info pane: drag the line under the picture to set the height of the preview.
- Comments and Info share one pane: switching keeps the width and nothing moves.
- Fixed a crash at some pane heights with an image file selected.
- List mode: rows, headline and the space under the rows are painted by Houdini, like every other list.
- Info pane: a photo stored turned is sharp in the preview. EXR and TIFF previews appear sooner.
- The line under the section tabs has the tabs' background colour.
- Redrawn icons: add comment, show preview, hide preview.

## 1.41.1

- Toolbar: the Search box keeps 6 px from the Comments button in a narrow panel.

## 1.41.0

- Toolbar: Preferences and Capture sit after Favorites, and Comments and Info are at the right end. Online is green while it is on. The comment icon is redrawn.
- The section tabs have a line along the bottom.
- Info pane: a new button to show and hide image preview.
- Versions and Manage Libraries: the lists have rows like the sidebar's, and the selected row is a bar across the whole row, green in Versions and red in Manage Libraries.
- Tiles: a category's colour is a thin strip under the picture. The name and type keep their own colours.
- Tiles: the default pictures for code, material, node, color and file tiles are redrawn. An online material with no picture has a pink one.
- Every list's rows and every panel colour come from Houdini's colour theme, so Amaze follows the theme set in Edit ▸ Color Theme.

## 1.40.0

- Info pane: when one image file is selected, the pane shows the picture above the rows. The picture fills the width of the pane, and its height depends on its aspect ratio. EXR, HDR and other float files are shown with the OCIO display view. `.rat` and `.pic` files have no picture.
- Info pane: the row stripes run to the bottom of the pane. The line between the two columns is thinner and also runs to the bottom.

## 1.39.1

- Material: the renderer icons on a tile are redrawn. MaterialX is smaller, Redshift is taller, and all three have a darker shadow. Each icon now sits where its own drawing puts it.

## 1.39.0

- File: the Show submenu is gone from the sidebar's right-click menu. A location lists every file in its own folder, and the Filter menu narrows the list to images, geometry or scenes.
- File: a location no longer lists the files in the folders below it. Each folder has its own row under the location.
- File: a location is named by its rename or its folder name. Pathname is gone.

## 1.38.1

- File: a folder in the sidebar opens and closes at once, as in Houdini's Scene Graph Tree. The rows used to slide for a quarter of a second, and the stripes moved with them.

## 1.38.0

- Sidebar: every section's list now runs on the same code. A list in any section can hold rows under a row and show arrows, as File does. Nothing looks or works differently.
- File: with two Amaze panels open, a new order of the locations is saved whichever panel you made it in. Before, a reorder made in the panel opened first was back in the old order at the next start.

## 1.37.3

- Material: on a tile, the MaterialX and Redshift icons are now in colour, and the MaterialX one is wider. All three renderer icons have a soft shadow.
- Sidebar: the row stripes run to the bottom of the sidebar in every section, as in Houdini's Scene Graph Tree. In File they used to flash there while a folder opened or closed.

## 1.37.2

- Material: the MaterialX and Redshift icons on a tile have new drawings.

## 1.37.1

- Info pane: picture info now shows right away. Amaze reads it from the file with OpenImageIO, so it no longer starts Houdini's `iinfo` for every picture. `.rat`, `.pic` and `.gif` files still go through `iinfo` and take a moment.
- Info pane: **MIP Maps** said Yes for EXR files with no MIP maps. That is fixed. **Channels** now lists all the channels in the file, and **Color Space** shows the color space the file is tagged with.

## 1.37.0

- New **Info pane**. The Info button in the toolbar opens a pane that lists facts about the selected tile: an image's dimensions, bit depth and color space, a geometry file's point count and attributes, a USD file's prims and frame range, a material's textures, and each file's dates, size and folder. It sits where the Comments pane sits, and opening one closes the other. Files are read while the pane is open.
- **Generate Material** moved from the toolbar to the top of the Import/Export menu.

## 1.36.2

- File: on Windows, Houdini crashed when the sidebar listed a folder that has subfolders. The sidebar now draws that folder's arrow.

## 1.36.1

- Material: the renderer is no longer a badge on the picture. Its icon sits at the right of the tile's second line, and that line gives only the renderer's name: MaterialX, Redshift or Octane. The full type, such as `USD Redshift:PBR`, is in list mode's Type column.
- The name on a tile sits a little higher, with more room between it and the line below.
- File: RAT files have a new rat drawing.
- The Run badge is redrawn, and so is the versions badge under the pointer.

## 1.36.0

- File: a RAT file shows a rat and is not converted. **Render RAT Files** in Preferences ▸ Look turns thumbnails for RAT files back on.

## 1.35.2

- Code: the Run badge is an outline play mark. It turns green under the pointer and fills when you press it.

## 1.35.1

- `.rat` files and other images that need a converter get their thumbnails again after a Redshift render has been started in the viewport.
- A thumbnail that timed out is tried again the next time you start Houdini. Only a file the converters cannot read is remembered as unreadable, and files marked by earlier versions get one more try.
- File: Show Location tells you on the status line if the file is gone or the file browser will not open.

## 1.35.0

- File: the right-click menu gets **Copy** and **Paste**. Copy puts the selected files on the system clipboard, and Paste copies the files on the clipboard into the folder you are looking at. When a name is already in the folder, Paste asks once: Overwrite, Skip or Cancel.
- File: **Show Location** opens Finder on macOS again.

## 1.34.12

- Internal names in the code are reworded.

## 1.34.11

- Internal names in the code are reworded.

## 1.34.10

- The delete prompts say that the files are deleted permanently.
- Clearer wording when a save fails, when a folder cannot be reached or is read-only, in Recover, and when a capture finds no viewport.

## 1.34.9

- The library format shown in Preferences counts every format change: 2.1, 2.2 and so on.

## 1.34.8

- Fix All lists what it moves to the trash before it does, with `Skip These`.
- A corrupt or missing database with no backup starts empty.
- Converting an old library keeps its old databases in the trash, and stops with a message when a file is in use.
- A database that could not be read for a moment takes changes again.
- A folder added inside a File location keeps its files' favorites, comments and icons, for every user.
- Deleting an asset removes its comments and icon with it.

## 1.34.7

- Preferences ▸ About: the logo is no longer squeezed.

## 1.34.6

- Comments and test names in the code are reworded.

## 1.34.5

- Preferences ▸ About shows the main logo, with the version under it.

## 1.34.4

- Preferences ▸ Add-On: the list no longer moves sideways, and its scroll bar sits beside the rows.

## 1.34.3

- A Python snippet's tile has its run button in the lower-right corner. **Edit** is on the right-click menu.
- The Code section's default tile picture is new.
- Tile buttons keep the same background at rest, under the pointer and when clicked.
- The **Repair** button has a standard button's corners and its own red.

## 1.34.2

- **Check Library** is in Preferences ▸ Library. **Check** shows three lights, **Errors**, **Files** and **Ref**, each with a count. When it finds something the button reads **Repair** and opens a list of what was found, with **Fix All** and **Fix Safe**.
- **Fix Safe** adds unlisted assets to their database and removes favorites and Files folders whose target is gone. **Fix All** also restores or rebuilds a corrupt or missing database, removes listed assets whose files are gone, and moves leftover and unknown files to the trash.
- **Generate Material** is live in every section.
- The `matX` folder shows its own icon. On Windows the library folder and `matX` show their icons too.
- A 2.0 library no longer holds `policy.json`.
- The Check Library shelf tool's help points to **Check** in Preferences ▸ Library.

## 1.34.1

- **Sort by name** is in the File sidebar's right-click menu too. It sorts the locations alphabetically by the name each shows, below All and $HIP.

## 1.34.0

- **Library format 2.0.** A material or node is three files in its section's folder: `<id>.mat`, `<id>.json` and `<id>.png`. Each section has one database that also holds its comments, tile icons and stars. `DataBase.json` holds the library's users and shared settings. Backups are in `backup/`, deleted items in `trash/` for 30 days.
- A library from before 1.40 is converted with **Convert pre-1.40** in Preferences ▸ About. Amaze older than 1.40 cannot open a converted library.
- A new library is made in an empty folder.
- An asset has one picture. **Render Image** and **Capture Scene** each replace it. The Image menu in Customize offers **Image**, **Generic Icon** and **Custom Icon**.
- A classic Redshift or Octane builder is saved as its USD builder.
- A picture pasted into a comment is kept in that section's `comments` folder, and a file's capture in `files/`.
- Check Library: **Recover** replaces Add Back.
- **Test Library** is removed from Preferences ▸ About.
- The File section's right-click menu gains **Open Scene**, **Save Scene**, **New Folder**, **Undo Move** and **Show Location**.
- macOS: the library folder shows the Amaze library icon.

## 1.33.34

- Every right-click menu has a **Thumbnail** submenu holding **Render Image** (was Update Render), **Capture Scene** (was Capture) and **Customize**.
- **Export Category (.amazepkg)** is in the Import/Export menu and no longer in the sidebar's right-click menu. It exports the category selected in the sidebar, or the whole section when All is selected.
- Export Package (.amazepkg) is named **Export Asset (.amazepkg)**.
- **Generate Material** is a toolbar button, live in the Material section, and no longer in the Import/Export menu.

## 1.33.33

- The right-click entry that brings a tile into the scene is named **Load Asset** in every section: it replaces Load in Node and Code, Import in File, and Apply in Color. Color's Apply as is **Load Asset as**.
- In Material, Copy To is named **Load Asset to** and Convert to is named **Convert**.
- In File, the entry that opens a scene file is named **Open Scene** and sits above Save Scene.

## 1.33.32

- The Code section's right-click **Apply** is named **Load**.

## 1.33.31

- **Export Package (.amazepkg)** is in the Import/Generate menu, next to the import, and no longer in the right-click menus. It exports the selected tiles.
- Package Import is named **Import Package (.amazepkg)**.

## 1.33.30

- Check Library says backup and restore: **Restore Backup**, **Restore** and **Older Backups...** replace Put a Saved Copy Back, Put This Copy Back and Older Copies....
- Messages use the usual words for these things: metadata, corrupt, conflict copy, temporary files, read-only, session, not synced, and preview cache.

## 1.33.29

- Check Library calls its 30-day folder the trash: **Move Files to Trash**, **Move Unknown Files to Trash** and **Show Trash** replace Move Files Aside, Move Unknown Files Aside and Show Holding Folder.
- Files that no database names are called orphaned files.

## 1.33.28

- Check Library and the messages that point to it use the word `database` for the file that records what a section holds, in place of `list` and `index`.

## 1.33.27

- Check Library no longer offers to move the pictures pasted into comments aside.

## 1.33.26

- Export Package and Export Category say how many items they exported, and say so when there was nothing to export or the file could not be saved.

## 1.33.25

- Locate and Add Folder say so when the folder is already a location.
- When the library changed between a check and its fix, Check Library says so and asks for a new check.

## 1.33.24

- Esc during an online download or a package import stops the whole batch.
- Package Import shows why entries were left out, and is refused while no library is open.
- Locate is refused on a folder that is already a location.
- In the File tab, folder counts update right after a move, New Folder or a Show change, and a geometry file that could not be rendered shows the file icon at once.
- Check Library no longer offers to move the `import` folder aside.
- Check Library looks at the library's lists again before it moves files aside or adds files back, and Repair waits for a list that is still arriving.

## 1.33.23

- In the File tab, pressing a folder's arrow shows its subfolders' counts and arrows faster, and the sidebar redraws faster.
- Folders with many files are counted and listed faster.
- The $HIP row is listed only once the scene has been saved.

## 1.33.22

- A message whose list of names sits under Show Details ends its sentence with a period.

## 1.33.21

- A loose OpenPBR material gets its thumbnail when it is saved.

## 1.33.20

- Loading a saved node network keeps the layout it was saved with instead of re-arranging it.
- A loose Karma material keeps its saved node layout; only its input and output connectors are placed, beside it.
- A network imported from the menu into a network that already has nodes lands beside them, not on top of them.
- With a Material Network open, in /obj, inside a geo or anywhere else outside Solaris, an imported, downloaded or generated material lands there instead of in /mat.
- Houdini's Global UI Size now applies on a Retina Mac when it is set near 2.
- The Amaze.json package template carries `"load_package_once": true`, so Houdini loads only the first Amaze.json in its package folders. An installed Amaze.json keeps its own text; add the line to it, or copy the template again.

## 1.33.19

- A node network loaded at the drop point brings its sticky notes, network boxes and dots with it.
- Dropping nodes on the panel to save them no longer adds a selection step to Houdini's undo history.
- A saved material builder keeps each parameter's expression language, and an animated parameter keeps its keyframes.
- Every Amaze message is titled Amaze and shows a warning or error icon when something failed. Long lists of names sit under Show Details.
- Downloading an update or add-ons shows a progress bar, and Esc stops the download.
- Show in Folder opens Houdini's own file browser call, which selects the file on Linux too.
- Preferences ▸ Save Log uses Houdini's folder picker and message boxes.
- The panel follows Houdini's preset color themes, not only a theme edited by hand.
- The Amaze pane tab shows the Amaze icon.
- Add-on downloads use Houdini's temp folder, `HOUDINI_TEMP_DIR`.
- A material whose name has no letters or digits is named `material` instead of failing to load.
- On Windows, Amaze no longer opens Houdini's console window before the panel has loaded.

## 1.33.18

- `.rat` textures get thumbnails again, without a 30-second wait first. A converter that hangs on one picture no longer stops the others from trying.

## 1.33.17

- A thumbnail render starts with the same settings Houdini gives its own renders, and no longer switches off any renderer's plugins. 1.33.15 and 1.33.16 switched off Redshift's shader plugins in Karma and Octane thumbnail renders.

## 1.33.16

- Saving a material whose texture path is linked to a parameter elsewhere in the scene no longer rewrites that parameter. Only the saved material's own copy takes the library path.
- Convert to no longer fails on a material whose texture path is keyframed or an expression. The path is taken as it evaluates at the current frame.
- Gallery Import reads only the .gal you chose. A file that is not a gallery now finds nothing, where it used to bring in another gallery's materials, and the imported gallery is no longer left installed afterwards.
- On macOS, a thumbnail render no longer switches off Houdini's own shader plugins, MaterialX's among them. 1.33.15 switched them off along with other renderers'.

## 1.33.15

- Karma and Octane material thumbnails render again on Windows when Redshift is installed. Redshift's shader plugin crashed every such render before its first picture; a thumbnail render now leaves out the shader plugins of renderers it does not use.
- On Windows, saving over a read-only file, or a file another program has open, now says which of the two it is. Both used to be blamed on a read-only folder.
- Check Library shows paths with Windows' own backslashes.

## 1.33.14

- When a code snippet is saved but the library list cannot be, the status bar now says `"<name>" was added, but the library could not be saved.`, or `was updated` for a new version. It replaces an alert that told you to restart Houdini and save again, and a restart would have lost the snippet.
- The online import, Gallery Import and Convert to now end on the same status bar line when a material landed but the library list could not be saved. They used to say nothing.

## 1.33.13

- A material imported from an online source no longer carries the line `Please credit the creator as the license requires.` on its node comment. The comment's `License:` line already names the licence the source itself states, and most of those sources ask for no credit.
- `Licence` is spelled `License` everywhere Amaze shows it: an imported material's node comment, and the About box.

## 1.33.12

- When saving a new material or node setup cannot save the library list, the status bar says so once the save is done: `"<name>" was added, but the library could not be saved.`, or how many materials were, for several. It replaces an alert whose advice, to restart Houdini and run Check Library, ended with Check Library offering to move the new files aside.
- Save Version names each material it did not update, with the reason, in one message after the save. Until now it showed `Update failed` after each refusal's own message. An unset $OCIO is said once, before anything is written, and an error in one material no longer stops the rest.

## 1.33.11

- Package Import and the Add-On tab's Update refuse a package whose `package.json` Amaze cannot read, before anything is written, and say which file it was; the Amaze store shows no tiles for one. Some of these stopped with a Python error until now, one of them after part of the package was already in the library.
- Packages and add-ons are written to disk a piece at a time instead of being read into memory whole first. A package that would unpack to more than 16 GB, or an add-on to more than 512 MB, is refused before anything is written.
- A download from an online material source or the Amaze store stops at 16 GB, and a GPUOpen package that would unpack to more than that is refused before anything is unpacked.

## 1.33.10

- File: on a drive without hard links, such as an exFAT or FAT32 drive or a network share, moving a file onto a folder no longer checks the name and moves the file in two separate steps. Where the system can, the move itself refuses a name in use, as Linux does on FAT32 drives and network shares. Where it cannot, as on a Mac, Amaze first takes the name with an empty file and then moves the file over it. A file of that name saved there a moment before is kept, and the move is skipped.

## 1.33.9

- When Save Version cannot save the library list, Houdini's status bar says so once the save is done: `"<name>" was updated, but the library could not be saved.`, or how many materials were, for several. Until now only the library's own message said so, once each Houdini session. The material's new files are in place, and the list takes the change with the next save that works.

## 1.33.8

- When a switch to another library fails and Repair cannot fix its list, the message offers Check This Library, which looks at that library and offers the fixes that apply.

## 1.33.7

- Amaze's messages are reworded in shorter, plainer English.

## 1.33.6

- Seven values Amaze works out once, among them the theme's colours and the certificate check for online sources, are kept by the same code, and Customize asks each section which of a tile's name, category and tags it can change. Nothing changes in use.

## 1.33.5

- The test that checks the panel reloads every module it imports also sees a module whose import line carries a comment. Nothing changes in use.

## 1.33.4

- The panel's code is split up: each section saves through its own method, and the online import, the package import, drop placement and capture each have a module of their own. Nothing changes in use.

## 1.33.3

- A material imported into the scene refers to its textures as Preferences ▸ Look ▸ Write Paths As says: by default under `$HOME` when the library is in the home folder, in full otherwise. Until now the setting was not used for textures. Materials already in a scene keep the paths they have.

## 1.33.2

- Every renderer's materials are saved by the same code, and saving, loading and importing look up each renderer's node types in one table. Nothing changes in use.

## 1.33.1

- Every comment in the tests is one line, and the GitHub check now refuses a comment over 100 characters anywhere in the repository; one test helper and three test classes are named for what they do. Nothing changes in use.

## 1.33.0

- Check Library replaces Clean Up and the shelf's Repair. Preferences ▸ Library ▸ Check opens it on the open library: one report on the lists, the folders and the File section, with a button for each fix that applies. Each fix asks first, and the panel shows the change at once, with no restart.
- The shelf tool is now called Check Library and runs the same check when the panel will not open. With the panel open, it says to use the panel.
- The report names materials and node setups whose files are missing, those with no render, files no list claims, materials and node setups with no category, File locations not on this computer and favorites of files that are gone.
- Check Library finds files Amaze made that nothing needs any more: scratch from a save that did not finish, the backups kept from before an earlier texture update, and a sync service's second copies, such as `notes.json 2.bak-3`. Move N Files Aside moves them. A second copy of a list or an asset file goes only when it matches the original; one that differs is named and left.
- Files and folders whose names Amaze does not write are named with their size and date, and move only with Move N Unknown Files Aside, after their own confirmation.
- Every file moved goes to Amaze's holding folder on this computer and is kept there for 30 days; every check removes the days older than that. The report ends with the holding folder's path and what it holds, and Show Holding Folder opens it.
- The holding folder follows the library by an id stored in the library, so a library moved to a new folder keeps it.
- Putting a saved copy of the Material or Node list back also adds back what was saved after the copy, in the panel and in the shelf tool alike.
- When the Material list cannot be read as a library opens, Repair puts back the newest saved copy that holds materials, and a message says what it did.
- A list that holds under half of what its newest saved copy holds is reported when the library opens.
- `tools/library-audit.py` reads the same naming rules as Check Library and names each misplaced file by its kind.

## 1.32.2

- The list of sections lives in a file of its own, and the Preferences window reads it there, so the window opens without Houdini and all of its tests run on GitHub. Nothing changes in use.

## 1.32.1

- The GitHub check covers ten more test modules, and the tests that need Houdini are skipped where it is absent. Nothing changes in use.
- The theme module loads without Houdini and falls back to the built-in colours and scale, as it already did without a Houdini UI.

## 1.32.0

- The File section makes previews for usdz, gltf, glb, dxf and iges geometry and for psd, pic, gif and tx images.
- A new location lists Other Files as well; its Show menu starts with every kind on.
- Clean Up Library counts a missing render only for materials and node setups that can have one, and says node setups where it means them.

## 1.31.2

- The test fixture for the git hooks ignores Python's bytecode cache, so the GitHub check passes.

## 1.31.1

- Every comment and docstring in the source is one line, saying what the thing does and what to watch when calling it. Nothing changes in use.
- The tools and hooks read without the maintainer's notes, and the README has a For developers section.

## 1.31.0

- File: the right-click menu gets New Folder and Save Scene. New Folder asks for a name and makes that folder in the folder you are looking at. Save Scene asks for a name and saves the open scene as a new file there, with the extension your licence writes, and that file becomes the one you are working in. Both are greyed while All is showing.
- The preview bar climbs once over a whole batch. It used to run from empty to full for every material in turn.

## 1.30.0

- Redshift previews render in the background, in the same husk as Karma's and Octane's: one render per renderer for a whole selection, the progress bar above the grid, and Cancel stops it. A preview no longer runs inside Houdini. A classic Redshift material is rebuilt into the USD builder for its render, as it is for a LOP import.
- Redshift's preview husk keeps its own cache and log under Amaze's cache folder, apart from the Redshift in your session.
- A background render that prints nothing for ten minutes is ended, and one that ignores Cancel is killed five seconds later. The tiles it finished stay.
- The /obj thumbnail scene, its shader ball geometry and the studio HDRI are gone from the package.

## 1.29.2

- Viewport Preview is removed from the node menu's Amaze submenu. Neither of the two previews it built showed in the viewport on a Redshift USD material. A material that got one keeps what was added, a MaterialX preview node or viewport properties, until it is deleted by hand.

## 1.29.1

- Viewport Preview now builds a MaterialX USD Preview Surface inside the Redshift material, wired as its second output and filled from the shader and its textures. The 1.29.0 version added viewport properties the viewport does not read on a Redshift USD material builder; running Viewport Preview on such a material removes them.

## 1.29.0

- Convert, Convert and Swap and the new Viewport Preview act on all selected materials, in one undo step.
- Viewport Preview, on the Amaze submenu of a Redshift material, adds Houdini's viewport properties to the material, following the shader's colours, roughness, metalness, emission, opacity and textures.

## 1.28.0

- Convert and Swap to Redshift and Convert and Swap to Karma, on the node menu's Amaze submenu, convert a material, delete the old one and give the new one its exact name and place. One undo puts the old material back.
- A converted material now lands beside the node it came from.

## 1.27.0

- The node right-click menu has an Amaze submenu in place of Save to Amaze: Convert to Redshift, Convert to Karma and Save. The converts build the converted material beside the node, through the same converters as the panel's Convert to.

## 1.26.0

- The File sidebar has $HIP as a fixed location under All, showing the folder of the current open .hip file. All does not include it.

## 1.25.0

- A new preference on the Render page, OBJ Drag Outline, switches off the outline of the object under the pointer while a material drags over an OBJ viewport. It is on by default.

## 1.24.0

- Importing online materials, restoring a package and saving several materials at once now show their progress in Houdini's status line, and Esc stops the batch after the current one.
- The panel's own progress bar no longer shows for downloads. It still shows for texture conversions and online previews.

## 1.23.0

- A material imported into Solaris goes into the Material Library you are in. Outside a library the import says so in the status line and makes nothing.
- Dropping a material on an object in a Solaris viewport picks or makes the Material Library the way Houdini's own drop does, and the assign node follows it.
- A material's COP network lands beside the material: in /stage next to a Material Library, in /obj for a /mat material, inside the geometry for a material in a geometry's matnet. The Amaze subnet in /obj is no longer made.

## 1.22.0

- Whatever you import from the panel, a material, a geometry file or a node setup, is selected after the import.
- Dropping a material on an object in the viewport leaves the material library and the assign node it made selected.
- Dragging a scene file out of the panel no longer opens it. A double-click does.
- Imported MaterialX materials no longer force roughness, normal and other data textures to Raw. Karma reads them untransformed by their type.
- Amaze no longer turns off Python's compiled-file cache for the whole Houdini session and no longer builds its own. Python compiles Amaze on first import, as it does Houdini's own tools.

## 1.21.3

- A warning dialog, or a save started by dropping a node on the panel, now waits until a running import has finished, as the network editor restore does.

## 1.21.2

- A double-click import of an online material now leaves the selection and the network editor where they were, as the menu import does.

## 1.21.1

- Importing an online material built as Redshift no longer freezes Houdini. The step that puts the network editor back after an import now waits until the import has finished.

## 1.21.0

- Quitting Houdini while online pictures are downloading, a folder is being counted, files are moving or thumbnails are loading waits one window of three seconds for all of them together, not three seconds each: sixteen stalled downloads cost 3 s instead of 30. A worker that will not stop is kept until Houdini exits instead of being freed while it runs.
- The sidebar highlight stays on the grid's row when a merge from another computer resets the list, when a second panel sorts or deletes, and after Esc; a browsed subfolder deleted on disk stands on its location.
- The first save of a session no longer re-reads every recovery stamp before it returns: the stamps of what the save changed are written at once, the rest are checked in the background. At 1,500 materials the first save takes 50 ms instead of 116, and 46 ms instead of 723 when no stamps exist yet.
- Swapping a material on a prim keeps the old material when a referenced or sublayered USD file still binds it somewhere on the stage.
- A category typed with a comma in its name is one category; before, the sidebar split it in two.
- A dropped material or geometry that cannot be placed says so in the status line; a scene file that cannot be opened still gets its dialog.
- Switching libraries reads the settings file once instead of once per list, and the panel that switched keeps its own settings on the new library; they could stay on the old one when a second panel had opened the lists last.
- List mode checks whether the library is reachable once per change instead of at every row.
- The online preview cache drops pictures that a refreshed listing no longer names.
- Updating a material's content leaves no empty temporary folder behind.
- The status line no longer repeats the Amaze: prefix when a network cannot take a Material Library.
- The test suite's source scans read their folder filters relative to the package, so a checkout under a folder named tests is scanned too.

## 1.20.0

- Clean Up sets aside a registered folder that is not on this computer and keeps its comments, tile icons and favorites; they are back when the folder is added again. Removing a folder from the sidebar still clears them.
- Repair's Put a Saved Copy Back takes each material's own newer record over the copy's, and names the materials the copy lists whose files are gone.
- A library whose list cannot be opened on this computer, or holds no material rows, stays closed with the reason, and Amaze opens without it.
- A setting changed on another computer, or a library switched in another pane, is kept when this one saves.
- Moving a file keeps its comment, tile icon and favorite in one write. A part file left by an interrupted move across drives no longer blocks later moves of that name, and a move between two mounts of one disk copies instead of failing.
- Switching a material's version replaces every file of the version, and switching back and forth adds no extra versions.
- Locate on a folder that contains another registered folder moves both.
- A category name with a comma in it stays one category in Clean Up, Customize and the Colors list.
- In the sidebar, the highlighted row and what the grid shows agree after every path in every section: a menu closed without a pick, a reorder taken back, a press dragged onto another row, a folder still unfolding, a Clean Up or a Locate.
- A file move or an online refresh that lands while a right-click menu is open, or while a tile is being dragged, no longer acts on another file or crashes Houdini.
- File: Load on a scene file in the right-click menu works again.
- A comment picture whose file has not arrived yet stays in the comment; before, the next edit turned it into text.
- Gallery Import stopped with Esc keeps the materials it imported, with their categories, and reports the real counts. Its thumbnails render in one batch afterwards when Render Thumbs on Import is on.
- Convert to and the online import render their new thumbnails in one husk per renderer instead of one per material.
- Update Render on a converted Octane material in a Houdini without Octane says so and renders the rest; a Redshift conversion is refused before it starts when Redshift's builder is missing.
- Dropping a code snippet on a node Houdini will not let you edit says so instead of raising an error.
- A Node asset whose file holds no node is refused, and nothing is left in the network.
- Saving a Karma material whose nodes are wired through a network dot keeps the wire, in the library and in its thumbnail.
- Swapping a material on a prim keeps a material its library entry still assigns to geometry.
- Convert to, online imports and thumbnail renders leave nothing on the undo stack.
- Online: a hosted picture that fails to download shows the material's own picture instead of a blank tile for the session; a damaged cached RGL measurement is fetched again.
- Opening a folder of many images no longer freezes Houdini while their thumbnails are made: a folder of 1,000 images holds it 67 ms instead of 5 s.
- A thumbnail re-render shows the new picture, never an older one that was still loading.
- A file whose reading stalls costs one converter attempt instead of two, and the log names the file; an EXR too large to convert is declined before any attempt.
- An update whose add-ons cannot be carried over is refused and leaves the installed Amaze as it is, instead of losing the add-ons at the next update.
- Thumbnail husks leave no folders behind when Houdini quits, and a frame that produced no picture is logged.
- The panel opens about 20 ms faster at 1,500 materials.

## 1.19.4

- The test suite runs on the lowest Houdini build installed of the newest major, and a newer build beside it runs only when asked for; nothing changes in the app.

## 1.19.3

- Amaze's own test suite runs in about half the time on Windows. Nothing changes in how Amaze works.

## 1.19.2

- File: on Windows, a file that something is reading for a moment, such as Amaze making its thumbnail, now moves when dropped on a folder instead of failing.
- File: on Windows, moving to another drive no longer copies a file another program has open, and a read-only file now moves instead of leaving a copy behind.
- File: on Windows, large folders and folders with many subfolders list faster.
- A material saved on Windows now writes exactly the same files as on a Mac, so saving on one machine does not make it look changed on the other.

## 1.19.1

- File: a moved file's thumbnail moves with it, so the file is not rendered again in its new folder, and Undo Move brings back the same picture.

## 1.19.0

- File: files dragged from the grid onto a folder in the sidebar move into that folder on disk. A file whose name is already taken there stays where it is, and the status line names it. A move to another drive copies in the background, with the progress on the status line. A moved file keeps its favorite, comment, tile icon and capture, and Undo Move on the right-click menu puts the files back.

## 1.18.1

- Repair adds back materials that no list names, as when the Materials list is missing, each with the name, category and tags saved beside its files. Before, it offered only saved copies of the list, which can all be older than every material in it.
- Put a Saved Copy Back offers the newest saved copy of the damaged list. Older copies are under Older Copies..., newest first, and copies that hold nothing are not offered.
- Moving files aside leaves the files of materials Repair can add back.

## 1.18.0

- File: the sidebar shows the folders inside each location. The arrow before a folder's name opens and closes it, as do a double-click and the Right and Left arrow keys. Clicking a folder lists its files by its location's Show settings, and the File tab reopens on the last folder clicked.

## 1.17.1

- Online materials: the thin bar above the grid fills while the online sources list, from opening Online until the pictures start to fill in. Nothing showed during those seconds before.

## 1.17.0

- GPUOpen: each material's tile shows a picture of the material, rendered in Amaze's own thumbnail scene, in place of GPUOpen's own. Import to Materials ▸ MaterialX keeps that picture as the thumbnail.

## 1.16.0

- PolyHaven: each material's tile shows a picture of the material, rendered in Amaze's own thumbnail scene, in place of PolyHaven's own. Import to Materials ▸ MaterialX keeps that picture as the thumbnail.
- RGL: imports carry each material's measured roughness. It was read too wide, so most came out rougher than measured and the brushed steel fully rough; the tile pictures are rendered again to match.
- RGL: the blue, gold, purple and rosaline satin films take the colour they reflect at the mirror angle as their base colour and their reflection's colour. On average they reflect a near-white, which is how they imported before.

## 1.15.0

- RGL: each material's tile shows a picture of the material, rendered in Amaze's own thumbnail scene, in place of the swatch drawn from its measured values. Import to Materials ▸ MaterialX keeps that picture as the thumbnail.

## 1.14.0

- PhysicallyBased: each material's tile shows a picture of the material, rendered in Amaze's own thumbnail scene, in place of the swatch drawn from its numbers.
- Import to Materials ▸ MaterialX from SimReady or PhysicallyBased keeps the tile's picture as the thumbnail instead of rendering one.

## 1.13.0

- SimReady: each material's tile shows a picture of the material, rendered in Amaze's own thumbnail scene. A material without one keeps the Material face.

## 1.12.6

- SimReady: Plastic Green, Light Gray, Sky Blue, Teal and Yellow Orange now import. A colour in their files holds numbers too small for MaterialX, which refused the whole material; such a number now comes in as 0.

## 1.12.5

- Karma and Octane thumbnails: a render that finishes every tile is done, whatever code husk exits with. Houdini 22.0.482's husk exits with code 139 after the last tile. The note that a thumbnail render stopped now appears only when some tiles keep their old picture.

## 1.12.4

- Customize: the strip at the top is gone. The menu that sets what the tile shows is now called Image, and the toggle that draws the symbol light is called Light Icons.

## 1.12.3

- Code editor: the window behind the fields is the colour of the tab in front, so the tab and the window read as one.

## 1.12.2

- Versions and Manage Libraries: the strip at the top that named the current version or library is gone. The list's background is Houdini's own list colour, with rounded corners, and the picked row has rounded corners too.

## 1.12.1

- Code editor: each version opens in a tab of its own, with a close button, and the + after the tabs opens a version or a new one. The highlighted line is centred on the text. With Versions off in Preferences, the + is gone.

## 1.12.0

- Code: snippets keep versions. A snippet's tile shows the versions badge in the lower-left corner, which opens the list of versions, and the pencil moves to the lower-right corner.

## 1.11.22

- Code editor: a version tab and a + above the fields list New Version and the snippet's versions; Apply saves and the editor stays open. Code shows in Houdini's code font and syntax colours. Preferences ▸ Library: Material Versions is now Versions, and it turns code versions on and off too.

## 1.11.21

- The version store keeps code snippets' versions too, in the library's `code/versions` folder; nothing changes in the app.

## 1.11.20

- Versions: the dialog lists the versions newest first with the day each was saved; pick one and press Select. Renaming a version is gone with the old dialog.

## 1.11.19

- Preferences ▸ Show/Hide: lines along the top and right of the sub-tab page.

## 1.11.18

- File: the badge on the scene open in Houdini is a filled green dot.

## 1.11.17

- Material tiles show the renderer's icon in the lower-right corner.

## 1.11.16

- Preferences ▸ Library: Apply and Accept are each sized to its word. Manage Libraries: Close is now Cancel.

## 1.11.15

- Save to Amaze and Name Input: narrower, with OK and Cancel each sized to its word.

## 1.11.14

- Customize: the header band is lower and Apply is sized to its word.

## 1.11.13

- A test checks that every drawn button is wide enough for its label; nothing changes in the app.

## 1.11.12

- The drawn Add-On tab lists the store's eight add-ons; nothing changes in the app.

## 1.11.11

- The code's own notes call Update Render by its name; nothing changes in the app.

## 1.11.10

- The Material section's Houdini code is kept apart from its list of materials; nothing changes in the app.

## 1.11.9

- Other files in the File section now show their system icon by default instead of the generic file icon.

## 1.11.8

- The File section's Houdini code is kept apart from its list of files; nothing changes in the app.

## 1.11.7

- The Node section's Houdini code is kept apart from its list of assets; nothing changes in the app.

## 1.11.6

- Long tooltips on tiles, list rows and sidebar rows now wrap at one width, file and folder paths included.

## 1.11.5

- The Capture, Updates and Reload shelf tools run their steps inside Amaze, where the test suite checks them.

## 1.11.4

- The message shown when Amaze starts with no user picked now only says what to do.

## 1.11.3

- Manage Libraries names the open library at its top, and a library picked for removal shows in red.

## 1.11.2

- The old user picker is removed; nothing changes in the app.

## 1.11.1

- Amaze opens a library only with a user picked. When it starts without one, it says so and offers Open Preferences, where a user is picked or created on the Library tab. Amaze no longer names a user itself.

## 1.11.0

- Preferences ▸ Library picks a library and its user together. Library lists the libraries this computer has opened, the most recent first; Add puts a library folder in the list, or an empty folder for a new library, and Manage takes libraries off it. Apply opens the picked library with the picked user, and Accept does the same and closes Preferences.
- The User list shows the picked library's users and picks the one with the same name as the current user, or the library's only user. A new user is made when you press Apply.
- Format shows the picked library's version. The line beside Apply says when applying updates an older library; a library from a newer Amaze cannot be applied.
- Library ▸ Set Library opens Preferences on the Library tab.
- Test Library uses the user with the same name in the test library, and creates it there when it is missing.

## 1.10.25

- Amaze keeps a list of the libraries it opens, for the Library list coming to Preferences; nothing changes in the app yet.

## 1.10.24

- Two users in one library can no longer have the same name; Preferences says so when you try.

## 1.10.23

- Picking a library whose index has not arrived yet now says so every time, and leaves the folder untouched.

## 1.10.22

- A library with a missing index no longer shows an error. Amaze opens without a library, and switching to one keeps your current library.

## 1.10.21

- Switching to a library with a damaged index now asks Repair or Cancel. Cancel keeps your current library.

## 1.10.20

- You can no longer choose the root of a disk as the Library Path.

## 1.10.19

- When the library index cannot be read, the pane opens first and then asks whether to Repair it or Open Without Library.

## 1.10.18

- Turning Test Library on or off now says when the library's list has not arrived yet, as opening the pane already did.

## 1.10.17

- After changing the Library Path or turning Test Library on or off, closing Preferences no longer reads the library a second time.

## 1.10.16

- After changing the Library Path or turning Test Library on or off, a thumbnail rendered while Preferences is still open takes its textures from the new library.

## 1.10.15

- A refused drag writes `Amaze: The action was canceled.` in Houdini's status bar, as information rather than a warning.

## 1.10.14

- A drag that ends in the red cross says why in Houdini's status bar: `Nothing here takes a material`, or a node asset, snippet, file or palette.

## 1.10.13

- The list of the files an asset owns has one home, which the library and its versions both read; nothing changes in the app.

## 1.10.12

- With developer reloading on, reopening the pane also reloads the code that opens a library; nothing changes in the app.

## 1.10.11

- Repair's dialogs call its checks' helpers by their public names; nothing changes in the app.

## 1.10.10

- Installing an add-on checks it against the running Houdini, which Update on the Add-On tab passes in; nothing changes in the app.

## 1.10.9

- Repair's questions and messages are kept apart from its checks; nothing changes in the app.

## 1.10.8

- Clean Up Library's work is kept apart from the pane that asks first and reports after; nothing changes in the app.

## 1.10.7

- The debug log no longer opens dialogs itself: the pane and each shelf tool give it Houdini's dialog and status line when they start; nothing changes in the app.

## 1.10.6

- The steps that ready, update and seed a library when it opens are kept apart from the pane; nothing changes in the app.

## 1.10.5

- Checking for and installing add-ons is kept apart from the Add-On tab that shows it; nothing changes in the app.

## 1.10.4

- The questions and messages around installing an update are kept apart from the code that installs it; nothing changes in the app.

## 1.10.3

- The test suite checks that each part of Amaze uses only the parts below it; nothing changes in the app.

## 1.10.2

- The manual's slider picture is no longer part of the install; it sits with the manual's other pictures.

## 1.10.1

- The Reload tool on the Amaze shelf has its own icon.

## 1.10.0

- Amaze updates a library to version 2 the first time it opens it, without asking. 1.9.0 asked first: its dialog could come up black, with the pane waiting behind it until it was closed, and Later left the library on version 1.
- A library that a newer Amaze has updated does not open. Amaze offers to update itself instead.
- When a newer Amaze would also update the library, Check for Updates turns Install Update red, and the version line names the library version it updates to. Install Update, and the Updates tool on the shelf, then ask to Continue or Cancel.
- Preferences ▸ Library shows the library's new version as soon as an update finishes, also while the window is open.

## 1.9.0

- Any tile can show a capture, a picture of the Scene View. Capture on a tile's right-click menu takes one, and so does the Capture button, which the toolbar now shows in every section. A scene can be captured while it is the open scene.
- Customize ▸ Icon lists Render, Capture, Generic and Custom. Render was called Preview.
- Update Preview on the right-click menus is called Update Render.
- The Capture button has a new icon.
- Captures are stored in the library's `captures` folder, so every computer using the library shows them.
- Libraries have a version of their own, on Preferences ▸ Library. Amaze 1.9.0 updates a library to version 2: on a computer with scene captures from an older Amaze, it asks before moving them into the library, and the originals go to Amaze's holding folder for 30 days.
- Show ▸ Pathname shows a renamed folder's path.
- The Capture tool on the Amaze shelf works again.

## 1.8.2

- Online source tabs open their lists faster; SimReady's, the longest, opens about thirty times faster.
- In every section, going back to All after a category, clearing a search and clicking a column heading are many times faster.
- SimReady's list updates from NVIDIA's site in about a third of the time: only the archives that changed are read again.
- Two Amaze panes on the same library share each section's sort order.
- In List view, pointing at any cell of a row shows that row's tooltip.

## 1.8.1

- Preferences ▸ Show/Hide has two sub-tabs: Renderer holds the renderer switches, Sections the section switches.

## 1.8.0

- Preferences ▸ About ▸ Add-On beta versions: when on, Check for Updates on the Add-On tab installs the newest beta of each add-on instead of its release; when off, it installs the release again.
- The Test Library folder sits beside its switch in Preferences ▸ About.

## 1.7.0

- Preferences ▸ Add-On, a new tab between Look and About, lists the nodes of each installed add-on with a picture, version, author and short description. Each has a switch that turns it off or on from the next Houdini start.
- Check for Updates on the Add-On tab finds new add-ons and newer versions in the Amaze store, and Update installs them.
- The `Amaze.json` template loads Amaze's add-ons with one `package_path` line, written out in full; copy the new template from the README.

## 1.6.3

- The `Amaze.json` template lists the folder Amaze's add-ons will install into, and uses `hpath` in place of the retired `path` key; copy the new template from the README.
- An Octane material's thumbnail no longer comes out black when it is saved or re-rendered.

## 1.6.2

- A renderer switched off in Preferences ▸ Show/Hide is gone from the Filter menu, Convert to, Import to Materials and Import to Scene, and its Samples row leaves the Render tab.
- Opening the Amaze pane builds the panel in about half the time.
- Amaze's code loads about five times faster when the pane first opens: it stays compiled after an update, and the dialogs, converters and render code load only when used.
- A library folder written without its trailing slash in the settings file opens.
- Amaze is developed and tested on Houdini 22.0.

## 1.6.1

- The Label and Copy Color submenus draw their colour chips 2 px lower.
- Convert to, Import to Materials and Import to Scene show each renderer with the icon the Material Filter menu gives it.

## 1.6.0

- Convert to ▸ Octane: a MaterialX or Redshift material becomes an Octane material, built in Octane's own material builder.
- Convert to ▸ MaterialX and ▸ Redshift take Octane materials too.
- The online Import to Materials and Import to Scene can build a material as Octane.
- Copy To ▸ /stage takes an Octane material saved in the classic Octane container, rebuilt into Octane's Solaris builder on the way in.
- Convert to greys a renderer whose plugin is not loaded, whether it is the material's own or the one it would become.

## 1.5.0

- The category menu in the Material, Color, Node and Code sidebars reads Add, Rename, Delete, Sort by name, Label and Export Category. Label colours a category Red, Yellow, Blue, Green or a Custom colour; Remove takes the colour off.
- The File sidebar menu reads Add, Locate, Rename, Remove, Show and Label. Rename ▸ Edit names a location, and Set to Default goes back to the folder's own name.
- Show ▸ sets what a location lists: Pathname names it by its full path, Subfolder lists the folders inside it, and Other Files, Images, Geometry and HIP are the kinds of file, in any combination. A new location lists Images, Geometry and HIP, the Import location a package creates lists every kind, and a location added before keeps what it listed.
- Preferences ▸ Look no longer has All show unknown files; Show ▸ Other Files sets it per location.
- The edit badge's underline is thinner at rest and wider under the pointer, and the comment badge's outline turns a brighter purple under the pointer.

## 1.4.1

- The test suite starts each Houdini version with its own setup; nothing in the app changes.

## 1.4.0

- Materials built in Octane's own material builder save and import as Octane materials, and their tiles name the shader.
- Octane thumbnails render with Octane in Solaris, with a Samples (Octane) row in Preferences ▸ Render.
- Karma and Octane thumbnails render in the background, one render per batch: the bar shows progress, Cancel stops it, and each tile fills in as its picture lands.
- An Octane material saved as loose nodes imports into its holder.
- A MaterialX material saved with its own output connectors imports with one set of wires.

## 1.3.0

- A SimReady tab in the online browser: NVIDIA's OpenPBR materials, imported as MaterialX or Redshift materials with their textures and tags.
- Online tiles with no preview show the Generic icon.
- Imports to Redshift keep a texture's tiling and offset, and an OpenPBR material's normal maps.
- In a Redshift import, a texture Karma reads as data stays Raw.

## 1.2.1

- PolyHaven materials in the online browser show their previews again.

## 1.2.0

Amaze 1.2.0 adds Run and Edit buttons to Code tiles, new tile badges, a reworked Comments pane, Step Size, and a Reload tool on the shelf.

### Tiles

- Code tiles have an Edit button. Python snippets also have a Run button, which runs the snippet with the arguments a shelf tool receives.
- Every badge has new art, and the favourite badge is a heart. Badges take their colour under the pointer.
- Every tile shows a comment badge: filled when the tile has comments, an outline when it has none. Clicking it shows or hides the Comments pane, the same as the Comments button in the toolbar.
- A tile with no picture shows its section's face. Customize picks the face from its Icon menu.
- Two quick clicks on a badge are two clicks, and no longer import the tile.

### Comments

- The Comments pane has a one-row header. Its + button adds a bullet point or an image.
- The Comments button in the toolbar is purple while the pane is open.
- With nothing selected, the pane goes back to its empty state.

### Browsing

- Step Size, in Preferences ▸ Look, makes the tile size slider move from mark to mark: every 64 pixels, from 64 to 512.
- Karma is shown as MaterialX in the Filter menu, Convert to, the online Import menus and Preferences.
- The Material Filter menu shows an icon for each renderer, with All set apart.
- The File sidebar lists a package's Import folder with a live count, and counts folders in the background.
- An empty category or File location shows its empty grid, where right-clicking opens the menu.

### Saving and the shelf

- Save to Amaze is one entry on every node. The save dialog's Section row picks where the save goes.
- After a save, the saved node stays selected, and the save adds nothing to the undo stack.
- Reload, on the shelf, installs any new asset file from the packages on the Houdini path and reloads every loaded asset definition without a restart.
- Repair can restore settings.json from its saved copies.

### Libraries shared between machines

- Saves merge the edits, deletions, categories, colours, comments and thumbnails made on another machine.

### Fixes

- Clean Up Library keeps the stars on Material, Node, Code and Color assets.
- A half-written library file no longer empties stars, comments or users.
- Removing a nested File location keeps its comments, stars and icons.
- Fixed crashes in Houdini 21 during converts, imports and category edits, and when importing an online tile while previews load.
- Converting a Redshift material to MaterialX keeps its normal map's strength, and a blend with no base material is reported instead of failing the convert.
- Ctrl+Z after Update Preview no longer puts the material back into /mat. Without a Scene Viewer, Update Preview says what it needs.
- A node dropped into a network lands where its outline snapped, and a drop onto a wire undoes in one step.
- A failed material import leaves nothing in the scene or the library.
- A bad render size or sample count in the settings no longer breaks Preferences.
- Starring, customizing or deleting a selection saves each library file once.
