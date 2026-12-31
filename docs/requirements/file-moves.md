# File moves: requirements

What moving and copying the user's own files must do. The engine is `core/file_moves.py`, with
`locations.files_moved` in `core/locations.py`, which keeps a moved file's data with it.
The levels and the rules for tests are in the [README](README.md).

## Catastrophe

- FM-01 Catastrophe: A move or copy never writes over a file already at the destination unless the user chose to replace it, and never replaces a file with itself.
- FM-02 Catastrophe: A move or copy cut off at any moment, by a stop, Houdini quitting, a full disk or a drive unplugged, leaves every file whole: at its source, or complete at its destination.
- FM-03 Catastrophe: A move to another drive removes the original only after the copy is complete on disk. A file saved again while it is copied stays where it is. When the original cannot be removed, both are kept and the user is told.
- FM-04 Catastrophe: A folder pasted into itself, or into a folder inside it, gets a copy of what it held before the paste and nothing more.
- FM-33 Catastrophe: A folder moves or is renamed whole, on every kind of drive and to another drive, and only to a name that is free. One that cannot be copied whole to another drive stays where it is, and so does one with a file saved again during the copy. A new file saved into the folder while it is copied is kept.
- FM-05 Catastrophe: The hidden part file of a copy that a crash cut off is removed at the next start. No other file is removed, and neither is the part file of a copy another Houdini is running.

## Severe

- FM-10 Severe: The scene open in Houdini is never moved, and neither is a folder it is in. The user is told why.
- FM-11 Severe: A file another program has open is tried again for a moment; still held, it is left where it is and reported.

## Wrong output

- FM-20 Wrong output: A moved file keeps its comments, tile picture, capture and every user's heart; a copy gets none of them.
- FM-34 Wrong output: The files in a moved or renamed folder keep their comments, tile pictures, captures and every user's hearts. A location in that folder follows it for every user who has it.
- FM-21 Wrong output: After a move, the user is told which files moved, which were skipped because the name was taken, and which failed and why.
- FM-22 Wrong output: Undo moves the last move's files back to where they were. It is still offered for a file that could not go back.
- FM-23 Wrong output: Only one move or copy runs at a time; a second one started while the first runs is refused with a message.
- FM-24 Wrong output: A file already in the destination folder is left where it is.
- FM-25 Wrong output: A moved or copied file keeps its dates.
- FM-26 Wrong output: A pasted folder arrives whole, with every file and subfolder in it. When its name is taken, it is merged, and the names in use are asked about as they are for files. A subfolder that is a link is left out and named as not copied.
- FM-35 Wrong output: A file or folder pasted into the folder it is already in is copied beside itself. `plate.exr` gives `plate copy.exr`, then `plate copy 2.exr`.
- FM-27 Wrong output: Convert Image writes each picture it can read beside the original, with the original's name and the new format's ending. The original is kept.
- FM-28 Wrong output: A float picture converted to PNG, JPEG, TGA or BMP is turned into sRGB. Every other conversion keeps the picture's values.
- FM-29 Wrong output: Move To Trash sends each selected file to the system's trash. Undo Move brings the files back to where they were, and the trash no longer lists them.
- FM-30 Wrong output: A file moved while the user switches to another library keeps its comments, tile picture, capture and hearts in the library the move was started in.
- FM-31 Wrong output: Two files of one paste or convert that get the same name never replace each other: the first is written, and the others are reported as a name in use.
- FM-32 Wrong output: A copy gets its original's dates and flags only once it has its own name, so a locked original is copied and no hidden part file is left behind.
