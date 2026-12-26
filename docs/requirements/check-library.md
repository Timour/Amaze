# Check Library: requirements

What checking and repairing a library must do. Preferences ▸ Library ▸ Check and the Check Library
shelf tool show one report with the same fixes. The levels and the rules for tests are in the [README](README.md).

## Catastrophe

- CL-01 Catastrophe: Checking changes nothing: the report alone writes, moves and removes nothing.
- CL-02 Catastrophe: No fix deletes: everything a fix takes away goes to the library's trash under its old path, and a database it replaces, an unreadable one included, is kept in `backup/` first.
- CL-03 Catastrophe: Each fix is applied whole or not at all, and only to what the check showed: a file or row that changed or appeared since is left alone.
- CL-04 Catastrophe: Nothing is trashed while the check is incomplete: while any database or asset folder cannot be read, is missing or empty, or a change is still being written to the library.
- CL-05 Catastrophe: A listed asset's folder is never trashed, nor an unlisted asset folder whose record can still recover it.
- CL-06 Catastrophe: A row whose files are missing stays, with the files it still has; it is removed only after a confirmation that names it.
- CL-07 Catastrophe: Unknown files and folders, and Code and Colors folders no database lists, are trashed only after a confirmation that names each one; Skip These keeps them and does the rest. A Materials or Nodes folder no database lists is never named there: Recover lists it.
- CL-08 Catastrophe: No fix runs unless the user chose it; Cancel, Return and Esc change nothing at any step.
- CL-09 Catastrophe: While this Houdini has the library open in a panel, Check Library from the shelf only reports.
- CL-10 Catastrophe: Restoring a backup brings back every asset saved after it from its record, and brings assets changed after it up to date.
- CL-11 Catastrophe: Rebuilding a database from records keeps every asset whose record can be read, in the section whose folder holds it.
- CL-12 Catastrophe: Repairing a library other than the open one never writes to the open one.
- CL-13 Catastrophe: Only the File section's favorites are checked against the disk; a material, node, code or color favorite is never removed. A favorite of a missing file, which another computer may still have, is never removed by Fix Safe, and by Fix All only after a confirmation that names it.
- CL-14 Catastrophe: A File location whose folder is not on this computer is set aside, keeping its id, comments, tile pictures and favorites, which come back with the folder; a location on a drive that is not connected is left as it is.
- CL-15 Catastrophe: The user's files in `import/`, comment pictures, wherever in the library the comment names them, version stores, a material's `<id>.usd` and the pictures baked beside it, and the system's folder-icon files are never leftovers or unknown.
- CL-16 Catastrophe: Code and Colors rows are never checked for files, and never changed.
- CL-38 Catastrophe: What Check Library brings in from an older Amaze's files is in this Amaze's format before it counts: a restored backup, the records a rebuild reads, a folder that Recover lists and a version put back in its list keep their names, categories and builder. A fix stopped at any moment is finished when it runs again. A backup that a newer Amaze wrote, or one older than 2.0, is never restored.
- CL-40 Catastrophe: Check Library changes nothing in a library made with an Amaze older than 2.0: the report holds one line, why it does not open, no fix is offered, and each one refuses it.

## Wrong output

- CL-39 Wrong output: The report names each database, and counts the assets, with files from an older Amaze; the light is red. Fix Safe and Fix All update those the check showed, and say how many.
- CL-20 Wrong output: The report gives each database's state and what it holds, its backups when it is in trouble, and a database holding under half of its newest backup.
- CL-21 Wrong output: The report names rows whose files are missing (a file still syncing looks the same), rows with no category, unlisted asset folders and which can be recovered, leftovers, conflict copies left where they are, unknown files and folders, locations not on this computer, favorites of missing files, and what the trash holds.
- CL-22 Wrong output: Recover, which Fix All runs first, lists every Materials or Nodes asset folder no database lists in its section's database, with the name, category and tags of its record; one whose record cannot be read becomes "Recovered <id>" in the category Recovered. Fix Safe, which runs Recover, is offered whenever there is such a folder, its record read or not.
- CL-23 Wrong output: A sync service's copy is a leftover only when it matches its original, and a scratch file only once it is an hour old.
- CL-24 Wrong output: A version its ledger does not list, such as one whose list another computer's sync replaced, is put back in the list by Fix Safe and Fix All, with its number and its file's date and no name. A version file that cannot be read as a version, with no network or with a record that does not read, is an orphaned file.
- CL-25 Wrong output: Put in Uncategorized gives every item with no category the category Uncategorized; a name with a comma is kept whole.
- CL-26 Wrong output: When a library with a corrupt Materials or Nodes database opens, or is switched to, Repair is offered: restore a backup or rebuild from records, whichever the user picks.
- CL-27 Wrong output: After a fix, the library is read again and the panel shows the change without a restart.
- CL-28 Wrong output: `tools/library-audit.py` lists what does not belong in a library, by kind; it changes nothing and runs without Houdini.
- CL-29 Wrong output: An asset folder no database lists that holds only scratch files, or nothing, is a leftover, not an asset: Recover and a rebuild never make it a row, and Fix All trashes it whole once it is an hour old.
- CL-30 Wrong output: Preferences' Check Database row shows one state of the check: a red light and Repair, which runs Fix All, when Repair has something to fix; a yellow light and Fix, which only puts rows with no category in Uncategorized, when that is all it found; a yellow light and Check when it found only what no fix puts right, or could not check a part; a green light and Check when it found nothing. The light's tip names every finding.
- CL-31 Wrong output: Restoring a backup or rebuilding from records keeps each asset in its category, made again from the category id and name in its record. An asset whose category was deleted, while another category now has its name, goes to Recovered.
- CL-32 Wrong output: An asset whose category is missing from the list counts as having no category, and Fix puts it in Uncategorized.
- CL-33 Wrong output: A favorite of a file on a drive that is not connected is kept: it is not reported as a favorite of a missing file, and no fix removes it.
- CL-34 Wrong output: A File location that is set aside keeps the name and colour the user gave it, which come back when the folder is added again.
- CL-35 Wrong output: An asset's folder is read as its folder whatever its name holds: an asset named like a scratch file or a system file keeps its files in the report, and no fix trashes its folder as a leftover.
- CL-36 Wrong output: On Linux a deleted File location on a drive mounted at any depth under `/run/media`, `/media` or `/mnt` is listed as gone and a fix sets it aside; it is not reported as on a drive that is not connected.
- CL-37 Wrong output: An asset whose id two folders carry has its files when either folder holds its network: its row is not reported as missing files, and removing a row whose files are missing trashes every folder of its id and no other.
- CL-47 Wrong output: On Linux a File location on a share that `/etc/fstab` or an automounter mounts, at any folder and also behind a symbolic link, is on a drive that is not connected while that mount is down: it is kept, and so are the favorites in it. While the share is mounted, a folder that is not on it is gone.
- CL-48 Wrong output: A node setup that Recover or a rebuild lists without a record it can read gets the context Cop, so its row is in the form every other row has.
- CL-49 Wrong output: Removing a row whose files are missing removes, in the same change, the record that the asset has no USD file.
