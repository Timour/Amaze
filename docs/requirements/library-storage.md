# Library storage: requirements

What the library's storage must do. The engine is `core/guard.py`, `core/documents.py`,
`core/library_db.py`, `core/library_settings.py`, `core/library_policy.py`, the asset folders
in `core/material.py`, `core/texstore.py` and the comment pictures in `core/notes.py`, and
`conversion/stored/`, which brings an older library to this Amaze's format. Check Library is its own engine, with its own
[list](check-library.md). The levels and the rules for tests are in the [README](README.md).

## Catastrophe

- LS-01 Catastrophe: A write cut off at any moment leaves every file in the library whole, as it was before or as it was written: databases, records, pictures, textures and downloaded materials alike.
- LS-02 Catastrophe: A change of several files is applied whole or not at all; a change cut off halfway is finished the next time the library is opened.
- LS-03 Catastrophe: A save never overwrites what another session saved since it was read: the two are merged, and if the file keeps changing, nothing is written and the user is told. When two computers save in the same moment and one save replaces the other, the computer whose save was replaced puts its changes back at its next read or save.
- LS-04 Catastrophe: When two users change the same field at once, one value is kept and the other user is named in an alert; no change is lost without a word.
- LS-05 Catastrophe: A database that cannot be read is never written over or removed: it shows as damaged, takes no change, and one copy of it is kept in `backup/`.
- LS-06 Catastrophe: A database, or a change waiting in the library, from a newer Amaze is never written or applied by this one.
- LS-07 Catastrophe: A database that existed and is now gone shows as missing; it is never quietly started again empty. While `DataBase.json` is gone or cannot be read, a backup of the database, or an asset folder of Materials or Nodes, shows that it existed, and a `DataBase.json` restored or written new keeps it listed.
- LS-08 Catastrophe: Each database keeps backups of what its saves replaced: the newest 3, at least 30 minutes apart, and one a day for 30 days.
- LS-09 Catastrophe: A database that holds less than half of its newest backup is reported, so a mass loss is noticed.
- LS-10 Catastrophe: Restoring a backup keeps the file it replaces as an undo copy.
- LS-11 Catastrophe: A deleted file goes to the library's trash, in that day's folder under its old path, never over another trashed file, and is removed after 30 days.
- LS-12 Catastrophe: Nothing is written, moved or removed outside the library folder.
- LS-13 Catastrophe: Data this Amaze does not know, written by a newer one, is kept when it saves.
- LS-14 Catastrophe: An asset's `<id>.json` record gets its row's changes in the same save as the database, so a lost database can be rebuilt from the records.
- LS-15 Catastrophe: Two Amaze sessions on one computer never write the library at the same moment.
- LS-16 Catastrophe: A file another program holds delays a change instead of losing it: the change is kept and finished on a later read or save.
- LS-17 Catastrophe: A failed write, a full disk included, leaves the library as it was, leaves no stray files, and tells the user.
- LS-19 Catastrophe: A library made with an Amaze older than 2.0 is not opened and nothing in it is written, by an opening, an update, a save or any fix of Check Library, and the reason says so. The library version in its `DataBase.json` decides: below 6, or none. When that file is gone or damaged, another database in a format below 6 decides. A library Amaze 2.0.0 or later wrote is updated, also one whose `DataBase.json` says the version alone.
- LS-22 Catastrophe: An Amaze whose library version, database format or record format is below the library's does not open it. It offers the update instead.
- LS-23 Catastrophe: A database or an asset's record that an older Amaze wrote, brought back by a sync or by hand after the library was updated, is refused when it is read, with the reason: nothing of it is shown and nothing is written over it. Check Library updates it to what the library's own update gives. One that a newer Amaze wrote is refused too, and Check Library leaves it as it is; so it is with one from an Amaze older than 2.0, and with a backup from one.
- LS-48 Catastrophe: An Amaze of library format 3.7 that still has the library open can leave a record without a ramp's point count, a version without a texture list or without a record, and a `DataBase.json` with the old format numbers. Each record is refused until Check Library updates it, and the next open updates the library by the old numbers, also those of a restored `DataBase.json`, changing no record that is in this Amaze's format.
- LS-45 Catastrophe: Bringing a library to this Amaze's format is one change, its new format number included: a full disk, a file in use, a database that cannot be read or a crash at any step leaves every file as it was, or the whole change is finished at the next open.
- LS-46 Catastrophe: An Amaze of library format 3.7, the one before a version kept its own texture list and a ramp its point count, does not open a library that has them.
- LS-47 Catastrophe: A `DataBase.json` that Check Library writes new does not say that the library's records are in this Amaze's format, which it has not read: the next open converts them. An older Amaze does not open the library.
- LS-52 Catastrophe: Updating a library brings every database Amaze knows, `files.json` and any added later included, to the one database format, so an older Amaze that still has the library open writes into none of them. One an older Amaze left, brought back by a sync, is refused until Check Library updates it.
- LS-54 Catastrophe: Every change to a library, of databases or of other files, is refused whole when a newer Amaze updated the library while this one had it open, whichever of the three format numbers it raised: a tag edit, a new version, a deleted version, a tile picture and a pasted comment picture write nothing. The library's own numbers are compared by the one function the open uses. While they are this Amaze's, the same changes are written. The reason given is that the library was saved by a newer Amaze; one file from a newer Amaze is named as that file.
- LS-55 Catastrophe: The comparison at each write lets a change through when `DataBase.json` is missing, damaged or in use, so Check Library can repair it; when an older Amaze wrote the library, whose update is the conversion's; and when the change is that update, which writes the new numbers.

## Severe

- LS-20 Severe: When the library's policy cannot be read, saving over an existing asset is not allowed.
- LS-24 Severe: A file name that cannot be written as text is not stored with a favorite, an icon or a comment, so it never stops the user's other changes from being saved.

## Wrong output

- LS-30 Wrong output: With no user selected, no library opens or converts, and the library takes no change at all; the only exceptions are setting up a new library's `DataBase.json` and Check Library restoring `DataBase.json`, which holds the users, from its backup.
- LS-31 Wrong output: A user's favorites and folder list are their own: one user's change never alters another user's, except that a file's favorites go the same way as its comments, for everyone: moved with it, and dropped when it is deleted or the last user who has its folder removes it.
- LS-32 Wrong output: Every shared entry records which user changed it last, and when.
- LS-33 Wrong output: What another session saved appears here without a restart.
- LS-34 Wrong output: The library records the format this Amaze writes, and shows its format as 3.x.
- LS-35 Wrong output: Shared settings hold one plain value per name, and a cleared one is gone.
- LS-36 Wrong output: Every asset has its own folder, `<name>__<id>` in its section's folder, holding all its files: record, network, picture, textures, downloaded sources, the pictures pasted into its comments, and a material's versions. A material or node has it from its first save, a snippet or color from its first file; renaming it renames its folder in the same save.
- LS-37 Wrong output: A saved material keeps its own copy of every texture it uses and names it in its own folder, so a copy or an import of it never uses another material's texture.
- LS-39 Wrong output: Deleting an asset moves its whole folder to the trash.
- LS-40 Wrong output: A picture pasted into an asset's comment is kept in that asset's folder and still shows after the asset is renamed; the comment text stays in its section's database.
- LS-41 Wrong output: A save whose written file is no longer where it was written, because another session renamed the asset's folder meanwhile, writes nothing and fails with a message; it is never reported as saved.
- LS-42 Wrong output: A save that starts while another computer is applying a change of several files goes through; it does not fail because the other computer finished that change first.
- LS-43 Wrong output: A file named like an asset's folder, such as the `._<name>__<id>` file macOS writes beside a folder on a drive that is not its own, is never taken as that folder: the asset's network, record and picture are still found in its real folder.
- LS-88 Catastrophe: A save of an asset that fails takes back its own change and nothing else: what another session saved meanwhile stays, an asset it deleted stays deleted, and a change of this session still waiting to be saved is kept.
- LS-94 Wrong output: What another computer removed, or a restored backup no longer holds, is not put back by the computer that had saved it.
- LS-95 Wrong output: An Amaze that does not know the record of each computer's last saves keeps it as it is on disk when it saves.
- LS-97 Wrong output: The record of each computer's last saves names a computer by a random id kept in that computer's settings folder, never by the computer's name.
- LS-96 Wrong output: The record of each computer's last saves stays small: 10 saves for a computer, 50 computers, the one that saved longest ago dropped first.
- LS-53 Wrong output: The record of each computer's last saves is its own section, `saves`, in every database. Updating a library moves it there from `icons`, and from `marks` in `DataBase.json`, and leaves every other icon and mark as it is; a computer that saved in the new section already keeps that entry.
- LS-98 Wrong output: Bringing a library to this Amaze's format reads each asset's record, and each version's, once, however many steps apply to it, with one more read to check it before the write, and writes it at most once, only when its bytes change.
- LS-99 Wrong output: Updating a library whose records are already in this Amaze's format opens none of them, and a library in this Amaze's format is not updated again.
- LS-74 Wrong output: An asset that one session deleted while another was changing it comes back whole with the change: its row, its folder out of the trash, its comments, icon and favorites, all in the save that keeps the change. The user who changed it is told.
- LS-49 Wrong output: Updating a library rewrites what an earlier Amaze left in an asset's row, in its database and in its record: the renderer names MaterialX and MtlX become Karma, a node setup that names no context gets Cop, and a palette without a ramp gets its colours as bands. Every other field stays as it is, also a material's empty renderer.
- LS-50 Wrong output: Updating a library removes the shared settings no Amaze reads any more (`extension`, `img_extension`, `img_dir`) from its `DataBase.json`; every other shared setting stays as it is, also one this Amaze does not know.
- LS-56 Wrong output: A change reads `DataBase.json` once to compare the library's numbers, and a change of `DataBase.json` itself reads it no more often than that.
- LS-57 Wrong output: After a change is refused because a newer Amaze updated the library, every open view shows what the library's files hold: the refused tag edit, category name and tile icon are gone, a refused delete leaves each asset listed once, and no waiting change is kept for a later save. It is the same when a refused file write found the newer Amaze first. A change whose write failed for another reason, a full disk, stays, and the next save writes it. The File section keeps its locations, and its files their hearts.
- LS-58 Wrong output: An icon, a heart or a comment that differs once a database is read again, because another session saved it or because a newer Amaze refused this session's, shows at once in every open grid: exactly the rows it belongs to are told, and where nothing differs no row is.
- LS-59 Wrong output: The reason a save, an update or an opening gives for its failure carries no full stop of its own; the message it stands in sets the one there is.
- LS-51 Wrong output: While a library update writes, it reports each file on one count that only goes up: once before it is written and once before it is put in place. A report that fails, or that an Esc interrupts, stops nothing, and what is written, in what order, is the same with and without a report.
- LS-61 Wrong output: Updating a library records in its database every material and every LOP setup whose folder holds no `<id>.usd`, with one look at the disk and without Houdini. An asset that has its file, and a Node asset of another network, is not recorded. Check Library records the same for the assets it lists again from their records.
- LS-62 Wrong output: Once an updated library is open, Amaze writes the USD file of every asset recorded without one, one asset at a time, from the asset's saved nodes. Saving, importing and changing section work meanwhile. Amaze closed or killed partway leaves whole files only, and the next open writes the rest and none again.
- LS-63 Wrong output: An asset whose USD file cannot be written keeps the reason in the library. One that needs a node type this computer lacks is written by the next computer that has it. One whose own nodes give no USD file is not tried again until it is saved again. One whose nodes were sound and whose file could not be put on the disk is tried again at the next open.
- LS-64 Wrong output: The record of an asset without a USD file goes when the asset is deleted, and is back when the delete fails.
- LS-65 Wrong output: The USD file of an asset recorded without one goes into the library in the same save that removes its entry. When that save fails, the file is not there and the entry still is.
- LS-66 Wrong output: Why a USD file was not written is told by the nodes, not by the error Houdini raises: a node with an error, or a COP that gives no picture, is the asset's own failure and is not tried again. When the nodes are sound, the disk stopped it, and it is tried again at the next open.
- LS-67 Wrong output: What stops the writing of a library's USD files starts it again when that library is still the open one: Check Library, whatever its outcome, and an opening that fails. The writing for a library another pane has open goes on meanwhile.
- LS-68 Wrong output: An asset whose saved nodes hold a type this computer lacks is recorded with the name of that type, read from the warning Houdini gives when it loads them. A warning whose type cannot be read is no last word: the asset is tried again at the next open.
- LS-69 Wrong output: A reason kept in the library for an asset without a USD file is a sentence of Amaze's own. It holds no text of Houdini's and no path of a computer. What Houdini said goes to this computer's debug log with the asset's id.
- LS-70 Wrong output: A new asset that the library refuses leaves no record of a missing USD file.
- LS-71 Wrong output: A change flushes each file it writes to the disk once, a file Houdini wrote included, and all of them before the first is put in place, so a change that a power cut leaves half done is finished with whole files.
- LS-72 Wrong output: When the writing of a library's USD files ends or is stopped, Houdini's status line says how many of the files this run tried could not be written. It counts no asset the run did not reach and none that waits for a node type this computer lacks. A run that wrote every file it tried says nothing.
- LS-73 Wrong output: The reason of an asset whose own nodes give no USD file names one node: the first with an error that no node it reads has, or else the COP the material reads that gives no picture. A node inside a subnet of the asset is named by its path in the asset, a COP by its path in its COP network.
