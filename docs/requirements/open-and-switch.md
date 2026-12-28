# Open and switch library: requirements

What opening a library, and switching to another, must do. The engine is the open sequence in
`pane/library.py`, `actions/library.py` and `core/model_registry.py`, with Apply in
`dialogs/prefs_window.py`. A newer library is LS-06, one from before 2.0 LS-19, no change without a user
LS-30, Repair CL-26. The levels and the rules for tests are in the [README](README.md).

## Catastrophe

- SW-01 Catastrophe: After a switch, every write goes to the library now open: no row, category, icon, star or delete read from one library is written into another.
- SW-02 Catastrophe: A change still waiting to be saved when the library or the user is switched is saved in the library it was made in, as the user who made it.
- SW-03 Catastrophe: A new library is made only in an empty folder; a folder holding other files is refused and nothing is written to it.
- SW-05 Catastrophe: A switch in one panel switches every panel on that library: what was typed in each is saved to the library it was typed in, and from then on each panel reads and writes the new one.
- SW-06 Catastrophe: A switch closes every Save, Code, Settings, Versions and Name window of every panel on that library, as Cancel does, so nothing answered in one is written into the new library.

## Wrong output

- SW-20 Wrong output: A library opens only with one of its own users selected, a new library's new user included; a user of another library counts as none, and nothing is written to it: no starters, no version stamp, no trash expiry, no folder icon. A repair on the way in is written as the user picked, a new one made when the repair is chosen.
- SW-21 Wrong output: A library that does not open, for any reason, or a Cancel, leaves the open library, its user and the settings as they were, and writes nothing.
- SW-22 Wrong output: Picking another library or user in Preferences changes nothing until Apply; Apply switches both together, once.
- SW-23 Wrong output: After a switch, every section's grid and sidebar show the new library as it is on disk, the grid filtered on the row its sidebar shows.
- SW-24 Wrong output: Panels on one library share one set of rows: one panel's save never undoes another's edit or delete, and a panel opened later, or switched to that library, joins the same set.
- SW-25 Wrong output: One section's database that cannot be read does not stop a switch: the others open, and saving into that one says why. The Materials database is the exception: a switch to a library whose Materials database cannot be read is refused, and the open library stays.
- SW-26 Wrong output: The kind picked in one panel's Filter menu changes only that panel's sidebar counts.
- SW-27 Wrong output: The folder one panel's File grid lists is its own: another panel's File grid keeps listing its folder.
- SW-28 Wrong output: A heart or an icon set on a file in one panel shows at once in every panel that lists the file.
- SW-29 Wrong output: Houdini holds one scene callback for a library however many panels show it, and a save repaints every panel's File grid once.
- SW-30 Wrong output: A panel that reads the settings again, at a switch or Reload Library, shows the section tabs and sidebar rows those settings ask for: a section turned off in another panel gives way to the first one shown.
- SW-31 Wrong output: A library made with an Amaze older than 2.0 stays exactly as it was, and the message says why it does not open: at Apply in Preferences, with one of its users or a new one, at Reload Library and at the panel's start, with its `DataBase.json` or without. The settings saved while they name it write nothing into it.
- SW-32 Wrong output: Enable Asset Versions is the open library's: while another library is picked in Preferences the switch takes no change, and Apply changes it in neither library.
- SW-33 Wrong output: A new user named in Preferences for a library that did not open at that Apply is that one user from then on: once made, the next Apply or Accept opens the library as them, and it is never answered as a name already taken or listed twice.
- SW-43 Wrong output: A library this computer has opened before, whose folder is there without any of its databases, as a drive that is not mounted leaves it, is said not to be reachable: it is not opened, no new library is started in the folder, and nothing is written to it.
- SW-44 Wrong output: A library from an earlier Amaze is brought to this Amaze's format before any of it is shown. When that fails, on a file in use, a folder without write access or a database that cannot be read, the library stays closed and the message says why.
- SW-45 Wrong output: Preferences switches to no other library or user while another Houdini on this computer has Amaze open, and the line under the pick says why.
- SW-46 Wrong output: Preferences switches to no other user of the open library while a second Amaze panel shows it, and the line under the pick says to close one panel.
