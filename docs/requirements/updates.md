# Updates and the library's version: requirements

What Check for Updates, installing an update, and what the user is told about the library's format
must do. The engine is `core/updater.py`, `dialogs/update_dialog.py`, the version steps of
`actions/library.py` and `pane/library.py`, and the Library page's format line in
`dialogs/prefs_window.py`. The update of a library's files and the format shown as 3.x are in
[library storage](library-storage.md). The levels and the rules for tests are in the
[README](README.md).

## Catastrophe

- UP-01 Catastrophe: An update that fails before the new files are written, by Esc, a full disk or a wrong download, changes nothing. One that fails or is cut off while they are written is completed by installing it again, and a failure says so.
- UP-02 Catastrophe: A download is installed only when it is complete and matches the size and checksum the release published.
- UP-03 Catastrophe: Nothing from a release is written outside the update's own folder, and a download or archive bigger than a release can be is refused before it fills the disk.
- UP-04 Catastrophe: An update installs only Amaze's own files (`scripts`, `python_panels`, `toolbar`, `OPmenu.xml`), and a release missing one of them is not installed.
- UP-05 Catastrophe: An update leaves the installed add-ons, and every file in the install folder that is not Amaze's own, as they are.
- UP-06 Catastrophe: An update that changes the library's format is installed only after a warning naming the oldest Amaze that can still open the library, and only on Continue, wherever it was started; Cancel, Esc and Return install nothing.
- UP-07 Catastrophe: An older Amaze can always learn which library format a release brings: `core/library_policy.py` keeps its path and its `LIBRARY_VERSION`, `LIBRARY_VERSION_SINCE`, `DATABASE_FORMAT` and `RECORD_FORMAT` lines.

## Severe

- UP-10 Severe: After an update is installed, the running Houdini keeps working until it restarts, and the user is told to restart.
- UP-27 Severe: An update is installed when another program holds one of Amaze's files for a moment, as a virus scanner does.
- UP-60 Severe: An update writes only the files that differ and deletes only the files the release no longer has. An unchanged file is not touched, and nothing is made beside the install folder. iCloud Drive makes duplicates of files that are removed and made again.
- UP-99 Severe: An update is reported as installed when files of the old version cannot be deleted, and it names them. They block no later update, which deletes them once it can. On Windows, read-only files are replaced and deleted like any other.
- UP-98 Severe: An update is refused, with nothing changed, while another Houdini on this computer has this Amaze open, one that opens it during the download too; the Houdini that updates never refuses because of itself, and one that ended or crashed blocks nothing.

## Wrong output

- UP-20 Wrong output: Amaze looks for an update only when the user asks, with one call to the release list, and a check never installs anything.
- UP-31 Wrong output: Houdini keeps responding while Amaze looks for an update or for newer add-ons. The button is busy until the answer arrives, a second press asks nothing more, and closing Preferences ends the check.
- UP-21 Wrong output: Only a release newer than this Amaze is offered, versions compared as numbers (1.10 is newer than 1.9); a release list that cannot be reached, or holds no release, says so.
- UP-22 Wrong output: The offer says whether the library's format will change and to which, counting a step in the database or record format too; when the release's format cannot be read, no change is announced.
- UP-23 Wrong output: Opening a 3.x library that an older Amaze wrote records this Amaze's format at once, with no question.
- UP-30 Wrong output: While a library is updated at its opening, the one progress pop-up shows `Updating the library` with the files done of all, counted as LS-51 counts them. Esc stops nothing, and without a Houdini window nothing is shown and the update runs the same. A library that needs no update shows none.
- UP-24 Wrong output: A library a newer Amaze wrote is not opened; the library open before stays open and named in the settings, and Update Amaze is offered once Houdini is idle.
- UP-29 Wrong output: When a write is refused because a newer Amaze updated the open library, the library stays open read-only: one window, once per library and session and once Houdini is idle, says so and offers Update Amaze. A later edit says it on the status line. No message promises a later save, or advises Check, a new material or the folder's permissions, for it. Once the library's format is this Amaze's again, it takes changes again.
- UP-25 Wrong output: Before Apply, Preferences ▸ Library says what Apply will do to the picked library: nothing, update it to this Amaze's format, or nothing until Amaze is updated, in which case Apply is refused; an open Preferences shows the new format after an update.
- UP-26 Wrong output: An update installs no test suite and no material of its test library, from any release.
- UP-28 Wrong output: An update downloads and unpacks in the temporary folder, and leaves nothing there.
