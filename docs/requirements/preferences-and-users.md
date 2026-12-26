# Preferences and users: requirements

What this computer's settings and the library's users must do. The engine is `prefs/prefs.py`,
`prefs/persistence.py`, `prefs/settings_store.py` and `core/users.py`. Shared settings are LS-35,
per-user stars and folder lists LS-31, no change without a user LS-30. The levels and the rules
for tests are in the [README](README.md).

## Catastrophe

- PR-01 Catastrophe: A write of settings.json cut off at any moment leaves it whole; one that cannot be read is kept as a copy and never written over.
- PR-02 Catastrophe: Deleting a user removes their favourites and folder list; it never removes or changes an asset, comment, picture or shared setting.

## Wrong output

- PR-20 Wrong output: Every setting saved reads back the same.
- PR-21 Wrong output: Two panes or two Houdini sessions on one computer saving settings keep each other's changes; neither undoes the other's library switch.
- PR-22 Wrong output: A damaged or unknown settings.json never stops the pane: Amaze opens without a library, and keys it does not know stay in the file.
- PR-48 Wrong output: While settings.json cannot be read, Apply says so with the reason, sets nothing and keeps the changes pending, and every other save of the settings says it on the status line. Once the file is repaired or removed, the next Apply or save works, and a repaired file keeps every value not changed here.
- PR-23 Wrong output: View state is per user on this computer: each user gets their own back, a first pick keeps what is on screen, and with no user nothing per user is saved.
- PR-24 Wrong output: A user is an id with a name: no two users of a library share a name, ignoring case, and a rename changes the name only.
- PR-25 Wrong output: A deleted user's view state leaves this computer's settings at once and other computers' at their next save; a user of another library, or any user while the roster cannot be read, is never dropped.
- PR-26 Wrong output: The Library list holds each folder once, the last opened first; Add stops at 20; Remove from List never removes the open library and never touches a folder.
- PR-27 Wrong output: A computer that started while the library could not be reached takes the library's shared settings at its next save; it never writes its own older copy over them.
- PR-50 Wrong output: A shared setting changed after a newer Amaze updated the open library goes back to the library's value, in this session and in an open Preferences window, the first refused change and every later one, and the status line says why; Enable Asset Versions shows the library's value too. When a write failed for another reason, a full disk, the changed value stays and the next save writes it.
- PR-28 Wrong output: The Cache Path row shows the folder the cache will use once applied: Default shows this computer's own cache folder at once.
- PR-49 Wrong output: settings.json says which format it is in. One from an older Amaze is brought to this Amaze's as it is read, before anything uses it: what no Amaze reads any more goes (`extension`, `img_extension`, `img_dir`, `thumbsize_list`), a File folder left on All is none, and the library folder ends in a slash. Every other value stays, and the next save writes the new form with its number. A higher number is never lowered.
