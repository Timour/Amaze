# File picture conversion: requirements

What turning a user's picture file into a tile picture must do. OpenImageIO reads the file through
`core/image_preview.py`, the reader the image view uses too. Only Render Image hands a format
OpenImageIO has no reader for to iconvert first. The engine is
`conversion/pictures/file_to_tile.py`, run through the [Conversion Engine](conversion-engine.md) by
the convert worker in `core/thumbnails.py`, cached by `core/texture_library.py`. Where pictures are
kept and when a file is tried again is TP-29; a late picture is TP-26; a reload while converting is
TP-14, in the [tile pictures](tile-pictures.md) list. The levels and the rules for tests are in the
[README](README.md).

## Catastrophe

- CV-01 Catastrophe: Converting only reads the user's file: nothing is written, moved or removed beside it, and iconvert's temporary file is removed, whether it works, fails or is cancelled.

## Severe

- CV-10 Severe: Converting never crashes or holds up Houdini: the file is read off the UI thread without stopping it, a picture over 1 GB once decoded is declined, iconvert is stopped after 30 seconds or on cancel, and Houdini never waits more than half a second for one that will not die.

## Wrong output

- CV-20 Wrong output: A file gets a picture no larger than asked, in its own shape and upright.
- CV-22 Wrong output: A conversion that was cancelled, or whose iconvert timed out or did not start, is not a verdict: the file is not marked unreadable.
- CV-23 Wrong output: A file OpenImageIO has no reader for, by its own list and Houdini's .pic, shows its generic file icon. Only Render Image runs iconvert on it, and the picture it makes is kept until the file changes.
- CV-24 Wrong output: Pictures asked for while others convert are made on every Parallel Conversions slot as it frees, never all on the first one.
