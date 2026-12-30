# Updates and the library's version: requirements

What Check for Updates, installing an update, and what the user is told about the library's format
must do. The engine is `core/updater.py`, `dialogs/update_dialog.py`, the version steps of
`actions/library.py` and `pane/library.py`, and the Library page's format line in
`dialogs/prefs_window.py`. The update of a library's files and the format shown as 3.x are in
[library storage](library-storage.md). The levels and the rules for tests are in the
[README](README.md).

## Catastrophe

- UP-01 Catastrophe: An update that fails or is cut off at any moment, by Esc, a full disk or a crash, leaves one whole Amaze installed, the old one or the new one, and no half-copied files; only a crash in the instant between the swap's two renames leaves the old one whole beside the install, as `<install>.replacing`, numbered while an older one is still there.
- UP-02 Catastrophe: A download is installed only when it is complete and matches the size and checksum the release published.
- UP-03 Catastrophe: Nothing from a release is written outside the update's own folder, and a download or archive bigger than a release can be is refused before it fills the disk.
- UP-04 Catastrophe: An update installs only Amaze's own files (`scripts`, `python_panels`, `toolbar`, `OPmenu.xml`), and a release missing one of them is not installed.
- UP-05 Catastrophe: An update keeps every installed add-on; when they cannot be copied, nothing is installed.
- UP-06 Catastrophe: An update that changes the library's format is installed only after a warning naming the oldest Amaze that can still open the library, and only on Continue, wherever it was started; Cancel, Esc and Return install nothing.
- UP-07 Catastrophe: An older Amaze can always learn which library format a release brings: `core/library_policy.py` keeps its path and its `LIBRARY_VERSION`, `LIBRARY_VERSION_SINCE`, `DATABASE_FORMAT` and `RECORD_FORMAT` lines.
- UP-58 Catastrophe: An update keeps every file and folder in the install folder beside the release's own items, such as the `.git` of a clone or a file of the user's; when one cannot be copied, nothing is installed.

## Severe

- UP-10 Severe: After an update is installed, the running Houdini keeps working until it restarts, and the user is told to restart.
- UP-27 Severe: An update is installed when another program holds one of its new files for a moment, as a virus scanner does.
- UP-99 Severe: An update whose old folder cannot be deleted is reported as installed and names the folder that stays. It blocks no later update, which deletes that folder once it can. A read-only install folder on Windows is deleted like any other.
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
- UP-28 Wrong output: The next update removes the work folder (`<install>.update.<random>`) that an update cut off by a crash left beside the install, and no folder of an update still running or of another install.
