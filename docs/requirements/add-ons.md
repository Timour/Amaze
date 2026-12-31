# Add-ons: requirements

What installing, updating and turning off add-ons must do. An add-on is a Houdini package in Amaze's
own install, `addons/<folder>`, outside the library. The engine is `core/addons.py`,
`actions/addons.py` and the Add-On page; the container is shared with [packages](packages.md); an
Amaze update keeps them (UP-05, in [updates](updates.md)). The levels and the rules for tests are
in the [README](README.md).

## Catastrophe

- AO-01 Catastrophe: An install, update or switch writes and removes only inside `addons/`: its own folder and its package file; a member path that leaves its folder refuses the package.

## Severe

- AO-10 Severe: An install or update that fails before its files are written changes nothing. One that is cut off while they are written is completed by installing it again.
- AO-26 Severe: Installing an add-on again or updating it writes only the files of its folder that differ and deletes only those the new version no longer has. Nothing is made beside its folder and its package file.
- AO-11 Severe: A package that cannot be installed whole changes nothing: a damaged zip, a missing or unlisted member, a newer format, a wrong field, more than 512 MB unpacked, or a Houdini older than it needs is refused with the reason before the first write.
- AO-12 Severe: A package never replaces an installed add-on of another name: it is refused, naming both, and the installed one stays.

## Wrong output

- AO-20 Wrong output: Check offers each add-on whose store version is newer than the one installed, or of the other kind when the Betas switch is set; releases and betas are never offered together.
- AO-21 Wrong output: Update installs what Check found and names each one installed; an error or Esc stops the rest and still names those installed. An old file that could not be deleted is named.
- AO-22 Wrong output: Turning a row off moves all its node files where Houdini does not load them, and on moves them all back; an update keeps an off row off; both apply at Houdini's next start, which the page says.
- AO-23 Wrong output: Houdini loads each installed add-on once, through its package file in `addons/`.
- AO-24 Wrong output: The page lists one row per group, or per node in no group; an add-on whose manifest does not read is not listed.
- AO-25 Wrong output: An install or update is refused, with nothing changed, while another Houdini on this computer has Amaze open. One that opens it during the download counts too.
