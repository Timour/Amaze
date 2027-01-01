# Online sources: requirements

What importing from the online sources must do: the catalogues, a download saved into the library,
and a build in the scene. MaterialX Import is here too: it saves `.mtlx` files from a folder the same way. The engine is `core/matx_sources.py`, `core/stoppable.py`, `core/background.py`, `core/downloads.py`,
`core/matx_import.py`, `conversion/materials/mtlx_to_nodes.py`,
`conversion/materials/usd_to_mtlx.py`, `core/matx_library.py`,
`render/generator.py` and `pane/online_import.py`; the bar is in `pane/pane.py`. A store `.amazepkg` is in [packages](packages.md); the save is SL; the
folder and textures are LS-36 and LS-37 in [library storage](library-storage.md); a converted
import's report is MC-26. The levels and the rules for tests are in the [README](README.md).

## Catastrophe

- ON-01 Catastrophe: A download writes only into its own new folder, in the temporary folder for an import into the library or in `$HIP/tex` for Import to Scene, and the library takes its files only through the new material's save, never over a file already there; a path from a catalogue, archive or document that leads outside the download's folder is skipped and reported.
- ON-02 Catastrophe: A download arrives whole or not at all: cut off, short, over the size cap or stopped with the stop button, it leaves no row, no folder and no stray file.

## Severe

- ON-10 Severe: Only https is fetched, redirects included; a certificate is verified against certifi's list and the system's own certificates together, and one that cannot be verified refuses the fetch, never retried unverified.
- ON-11 Severe: An import into the library leaves the scene as it was: what it builds is off the undo list and removed when it ends.
- ON-12 Severe: An import never freezes Houdini: it shows its progress, the stop button stops it, and nothing over the cap is read into memory.
- ON-56 Severe: An online import looks up and downloads away from Houdini's main thread; Houdini takes one material in each turn of its own event loop, never from a Qt event, which can run inside a cook, and never while Amaze is at work. The bar shows the import's share, which never goes back, and the status line names the material in work.
- ON-57 Severe: After the stop button, or an Esc while a material is saved, no further material is taken, the import running and those waiting end once each, and every download not taken is removed. The next import then runs as if none was stopped.
- ON-13 Severe: The stop button is read before each material's resolution lookup, and a source that does not answer is asked once for a material, not once for each of its packages.
- ON-14 Severe: Closing a pane while Online lists its sources or loads their pictures returns at once: it waits for no request and ends no thread by force. The requests that pane made end, and nothing they bring is shown or told.
- ON-15 Severe: The bar shows the loading of the Online section as work the stop button stops, a request that hangs included. The list shown and the saved catalogue stay as they were, no source is named as not reached, and Refresh, or the next opening, loads again.
- ON-16 Severe: Esc with the pane in focus does what the stop button does, while that button shows. A running drag, open favourite icons, a menu and a filled text field take their Esc first; with nothing to stop, Esc stays Houdini's.
- ON-17 Severe: A request that is stopped ends at once, whether it waits for the name lookup, the connection, the answer or the rest of it, and leaves no file; Houdini's exit waits for none. One that nobody stops ends at its own time limit.

## Wrong output

- ON-20 Wrong output: Each source lists its materials; a source that cannot be reached is named, and the others still list.
- ON-21 Wrong output: The resolution chosen in Preferences is fetched; when a material lacks it, the nearest is fetched and the status line says so; a material with none is refused, named.
- ON-22 Wrong output: An import into the library is always its own download; Import to Scene reuses a download already in `$HIP/tex` only when it was made at the same resolution.
- ON-23 Wrong output: The new material is MaterialX, or the renderer picked, with its name, category, tags, licence, source and source id, and a comment crediting the source, author and page.
- ON-24 Wrong output: A texture the document names but the download lacks is matched by name where it can be; one that cannot is named, and the rest still imports.
- ON-25 Wrong output: One failing record does not stop the batch; one message names each failure; after the stop button, or an Esc during a save, the saved materials stay, with their pictures. An import renders the pictures of the materials it saved and of no other.
- ON-55 Wrong output: The summary of an online import, an Import to Scene, a package import or a Restore lists the first ten failures and, when there are more, says on a last line how many more.
- ON-26 Wrong output: Import to Scene builds into the network the editor shows when it is a Material Library, /mat or a Material Network, as one undo step; anywhere else it builds nothing and says why. The last one is current and selected; its download is kept in `$HIP/tex`, and texture paths are written as Write Paths As says.
- ON-27 Wrong output: Generate builds one random material, in the network the editor shows when it is a Material Library, /mat or a Material Network (else nothing, with the reason), as one undo step, its provenance in its comment, and adds nothing to the library.
- ON-28 Wrong output: A finished download whose folder Windows refuses to rename for a moment is put in place on a later try; a rename refused for good fails the import with the reason and leaves no folder behind.
- ON-29 Wrong output: A store package that cannot be read while the Amaze tab lists names the source as not reached and leaves its tiles and the saved catalogue as they were; a package in a format newer than this build reads is left out.
- ON-30 Wrong output: A source whose categories could not be read is named and its listing is shown but not saved over the catalogue; a later listing that differs only in categories shows them.
- ON-31 Wrong output: A material's download sizes are known whole or not at all: when one of them could not be looked up, nothing is fetched in its place, the source is named as not reached, and the next import looks again. A package the site answers it no longer has is left out.
- ON-32 Wrong output: An entry a source lists without a name is left out, and the rest of that source still lists.
- ON-33 Wrong output: A tile whose hosted picture did not come while the store could not be reached asks for it again when Online is opened again or refreshed, as every other failed picture does.
- ON-34 Wrong output: An Import to Scene whose download is stopped or fails leaves no `tex` folder it made beside the scene; a `tex` folder that was already there stays.
- ON-35 Wrong output: A source that cannot be reached has no tab and shows no materials until it lists again. Every other source shows what it lists now, and the saved catalogue holds what was listed.
- ON-63 Wrong output: GPUOpen is not offered: it has no tab, also with a saved catalogue that holds its materials, and a listing asks nothing of its site.
- ON-64 Wrong output: Online opens on the saved catalogue and lists every source again, once in a Houdini session, so a material a source has added since shows without Refresh. While no listing has come, the next opening asks again.
- ON-36 Wrong output: An import downloads up to the Parallel Downloads setting of files at once: a material's own files together, and the next materials' files while the one before them is built. No file is fetched twice, and no more files are started ahead than keep every connection busy.
- ON-37 Wrong output: A file that fails while fetched ahead fails only its own material, with the message a download of that file alone gives; the rest of the batch imports.
- ON-38 Wrong output: After the stop button, and when a batch ends, no further download starts and every file fetched and not used is removed.
- ON-58 Wrong output: A second import waits until the first has ended, and an import looks up and downloads no more materials ahead of the one being saved than the Parallel Downloads setting.
- ON-60 Wrong output: An online import stops before a library is opened, be it another one, another user's or the same one at Reload Library, and before Check Library fixes or repairs the open one; a check alone leaves it running. What it saved stays in the library and user it was started in. Closing a pane stops that pane's imports and no other's.
- ON-61 Wrong output: Import to Scene builds in the material network shown when it was asked for, once every download is here; when that network is gone, or after the stop button, it builds nothing, says so and removes the downloads it made.
- ON-62 Wrong output: The bar shows one kind of work at a time: an online import before thumbnail renders, those before the File section's pictures, those before the loading of the Online section, that before a library's USD files, and those before online previews. The stop button stops the kind shown and no other, a library's USD files and online previews not at all, and the bar then shows the next one still going on.
- ON-59 Wrong output: A message or status text that comes while an import works in the background is shown by Houdini on its main thread, as every other message.
- ON-66 Severe: Houdini's exit waits once for downloads still running, 3 seconds at most: a queue of background work that fetched nothing does not wait for them.
- ON-67 Wrong output: MaterialX Import saves each material of the picked `.mtlx` files as one new MaterialX material, named as in its file, in the category the Material sidebar shows, or in Uncategorized under All. It holds the nodes that material reads, with their values, and no others. Every texture it reads is copied into the library from wherever the file points. The files and their folders stay as they were.
- ON-68 Wrong output: A `.mtlx` file that cannot be read or holds no material is named in the import's one message, and the rest are imported. A texture that is not found is named too, and its material is still saved.
