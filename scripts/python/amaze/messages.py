"""Every dialog message; a button set puts the accepting one first. ▸p/messages-in-three-places"""

from __future__ import annotations

DATABASE_CORRUPT_READ_ONLY = "Your %s database is corrupt/unreadable, so Amaze has opened it read-only; changes made now stay in memory only. Restore a backup with Check in Preferences ▸ Library."
DATABASE_MISSING_READ_ONLY = "Your %s database is missing from the library folder, though Amaze can see it was there before. If the folder syncs, it may not have finished yet. Until it is back the database is read-only; if it does not come back, use Check in Preferences ▸ Library."
DATABASE_SHRUNK = "Your %s database holds %d %s, but its newest backup holds %d %s. If you did not remove them yourself, use Check in Preferences ▸ Library before you change anything - it can restore that backup."
LIBRARY_FORMAT_AHEAD_READ_ONLY = "This library was saved by a newer Amaze, so this machine opens it read-only to protect it. Update Amaze to work with it normally."
DATABASE_OLDER_READ_ONLY = "Your %s database was saved by an older Amaze, so Amaze does not show or change it yet. Use Check in Preferences ▸ Library to update it."
SAVED_BY_OLDER = "it was saved by an older Amaze; use Check in Preferences ▸ Library to update it"
SAVED_BY_NEWER = "it was saved by a newer Amaze"
LIBRARY_SAVED_BY_NEWER = "the library was saved by a newer Amaze"
LIBRARY_WRITE_FAILED = "Amaze could not save the library: %s.\nChanges you still see in Amaze are kept in memory, and Amaze writes them with the next save that works. They are lost if Houdini closes first."
PALETTE_NOT_DELETED = "\"%s\" was not deleted because the colors database is read-only right now. Use Check in Preferences ▸ Library, then try again."
ASSET_NOT_SAVED_DATABASE_REFUSED = "\"%s\" was not saved: its database is read-only right now, so neither its files nor its entry were written. Use Check in Preferences ▸ Library, then save again."
ASSET_NOT_DELETED_LIST_NOT_UPDATED = "\"%s\" was not deleted because its database could not be updated. Use Check in Preferences ▸ Library, then try again."
SAVE_KEPT_MOVING = "another Amaze session kept saving the %s database at the same moment"
LIBRARY_BUSY_HERE = "another Amaze session on this computer is saving to the library right now"
CHANGE_REFUSED_READ_ONLY = "The change was not made: your %s database is read-only right now. Use Check in Preferences ▸ Library, then try again."
COMMENT_NOT_SAVED = "Not saved"
CHANGE_REFUSED_FOLDER_AWAY = "The change was not made: Amaze cannot reach the library folder. Connect its drive or network folder, then try again."
EDIT_CONFLICT_KEPT_YOURS = "Someone else changed \"%s\" while you had it open.\n\nAmaze kept your version and discarded theirs."
EDIT_CONFLICT_KEPT_YOURS_BY = "%s changed \"%s\" while you had it open.\n\nAmaze kept your version and discarded theirs."
EDIT_KEPT_OVER_DELETE = "Someone else deleted \"%s\" while you were changing it.\n\nAmaze kept your version, and it is back in the library."
UNSAFE_ARCHIVE_PATHS_SKIPPED = "%d file(s) in this download tried to write outside your library folder and were skipped. Nothing outside the library was touched; the rest imported normally. If the material looks wrong, delete it and download again."
NO_LIBRARY_FOLDER_CONFIGURED = "Amaze has no library folder set. Pick one in Preferences (Amaze panel), then run Check Library again."
LIBRARY_FOLDER_UNREACHABLE = "Amaze can't reach its library folder:\n%s\nIf it's on a drive or in a synced folder, connect it and run Check Library again. If you moved the library, point Preferences at the new location."
NOTHING_CHANGED_REASON = 'Amaze changed nothing: %s.'
FIX_REST_REFUSED = 'The rest was not done: %s.'
FIX_LEFT_MISSING = 'The %s database is missing and was left as it is.'
LIBRARY_CHANGED_SINCE_CHECK = "Something changed in the library since the check. Run Check Library again."

USER_DELETE_CONFIRM = "Delete user \"%s\" from this library?"
VERSION_DELETE_CONFIRM = 'Delete the version "%s"?'
VERSION_NOT_SELECTED = 'The version "%s" could not be selected.'
VERSION_NOT_SELECTED_BECAUSE = 'The version "%s" could not be selected: %s.'
VERSION_NOT_DELETED = 'The version "%s" could not be deleted.'
USER_NAME_TAKEN = "A user named \"%s\" already exists in this library. Choose another name."
NO_USER_PICKED = "No user is picked for this library. Open Preferences, pick or create your user, and press Apply."
MATERIAL_VERSIONS_TURN_ON_CONFIRM = "Turn on Material Versions for this library?"
SETTINGS_NOT_READ = "Amaze could not read its settings file (%s), so nothing was changed. Repair or remove the file and try again."
LIBRARY_SETTING_NOT_WRITTEN = "The setting could not be written to the library folder, so it was not changed."
PICTURE_NOT_COPIED_TO_LIBRARY = "That picture could not be copied into the library, so it was not added."
PICTURE_COPIED_BUT_UNREADABLE = "That file was copied but couldn't be read as a picture, so it was not added."
DATABASE_NOT_READ = "The %s database in this library cannot be read"    # as a reason; the next one is the same said alone
LIBRARY_INDEX_UNREADABLE = DATABASE_NOT_READ + "."
DATABASE_REFUSED = "%s: %s."    # a database and the reason it is refused
DATABASE_STILL_UNREADABLE = "The %s database cannot be read. Check Library on the Amaze shelf can restore a backup or rebuild it."
DATABASE_STILL_UNREADABLE_SWITCHING = "The %s database cannot be read."
LIBRARY_INDEX_READ_NOT_PERMITTED = 'this account is not allowed to read it:\n%s\n\nThe permissions on the file, or on a folder above it, have to let this account read it'

LIBRARY_NOT_OPENED = 'The library could not be opened because %s.\n\nAmaze will open without a library.'

LIBRARY_NOT_OPENED_SWITCHING = 'The library could not be opened because %s.\n\nAmaze keeps the library you have open.'

LIBRARY_NOT_UPDATED = 'it could not be updated for this Amaze: %s.\n\nOnce that is solved, open the library again'

LIBRARY_LIST_NOT_LOADED = 'one of its databases could not be loaded (%s)'

LIBRARY_FOLDER_NOT_EMPTY = "This folder is not empty. Pick an empty folder for a new library."
NO_FOLDER_SELECTED_TO_RELOCATE = "Select the registered folder to re-point first (\"All\" is not a real folder)."
RELOCATE_TARGET_NOT_A_FOLDER = "That location isn't a folder."
LOCATION_ALREADY_ADDED = "That location is already added."
LOCATION_OF_ANOTHER_USER = "Another user already has that folder as a location. Remove this missing location and add the folder with Add Location."
REMOVE_LOCATION_CONFIRM = "Remove %s from the File section? The files stay on disk. Their comments, icons and favorites in Amaze are removed for every user."
REMOVE_SHARED_LOCATION_CONFIRM = "Remove %s from the File section? The files stay on disk. Their comments, icons and favorites in Amaze stay, because another user has the location too."
REMOVE_SOME_SHARED_CONFIRM = "Remove %s from the File section? The files stay on disk. Their comments, icons and favorites in Amaze are removed for every user, except those of %s, which another user has too."
NO_LIBRARY_CONFIGURED = "Set up a library first."
PACKAGE_IMPORT_SUMMARY = "Imported %d asset(s) and %d file(s)."
PACKAGE_COMMENTS_NOT_WRITTEN = "The comments of %s could not be saved."
PACKAGE_EXPORTED = "Exported %d items to %s."
PACKAGE_EXPORTED_ONE = "Exported 1 item to %s."
PACKAGE_EXPORT_EMPTY = "Nothing to export. This category is empty."
PACKAGE_NOT_SAVED = "The package could not be saved: %s"
PACKAGE_TEXTURES_NOT_FOUND = "These textures were not found and are not in the package: %s."
PACKAGE_NOT_READABLE ='"%s" is not a package Amaze can read.'
PACKAGE_TOO_OLD = '"%s" was made by an Amaze older than 2.0.6, and this Amaze imports packages from 2.0.6 on.'
PACKAGE_MANIFEST_TOO_LARGE = '"%s" is not a package Amaze can read: its package.json unpacks to %s, more than the %s Amaze reads.'
PACKAGE_TOO_LARGE = "This package unpacks to %s, more than the %s Amaze imports at once."
DOWNLOAD_TOO_LARGE = "This download is larger than the %s Amaze imports at once."
DOWNLOAD_TEXTURES_MISSING = "These textures for %s were not downloaded and could not be matched, so their inputs render black: %s. The rest of the material came through."
MATERIALX_FILE_EMPTY = "There is no material in this file."
MATERIAL_TEXTURES_NOT_FOUND = "These textures of %s were not found:\n%s"
MATERIAL_PRESETS_FOUND = "No material presets found in: %s"
IMPORT_MATERIAL_PRESETS_FROM = "Import %d material presets from:\n%s\n\n%s\n\nPreviews aren't generated during import — select the new materials afterwards and use Render Image."
IMPORT_MATERIAL_PRESETS_FROM_RENDERING = 'Import %d material presets from:\n%s\n\n%s\n\nNote: Thumbnails are rendered in one batch once the import finishes.'

GALLERY_IMPORT_FINISHED_IMPORTED_SKIPPED = "Gallery import complete.\nImported: %d\nSkipped: %d\nFailed: %d\n\nSelect the new materials and use Render Image to render them."
GALLERY_IMPORT_FINISHED_RENDERING = 'Gallery import complete.\n\nImported: %d\nSkipped: %d\nFailed: %d\n\nTheir thumbnails are rendering now.'

GALLERY_IMPORT_INTERRUPTED = 'Gallery import stopped.\n\nImported: %d\nSkipped: %d\nFailed: %d\n\nTo render them, select the new materials and use Render Image.'
GALLERY_IMPORT_INTERRUPTED_RENDERING = 'Gallery import stopped.\n\nImported: %d\nSkipped: %d\nFailed: %d\n\nTheir thumbnails are rendering now.'
GALLERY_NOT_PUT_BACK = "Amaze read the gallery %s, but could not put it back in Houdini's gallery list."

NO_LIBRARY_OPEN = "Open a library first."
AMAZE_COULD_NOT = "%d of %d items could not be imported."
USD_FILES_NOT_WRITTEN = "%d of %d USD files could not be written."    # ▸ the end of their writing
MORE_LINES = "... and %d more."
SCENE_BUILD_PARTIAL_FAILURE = "%d of %d could not be built."
TILE_ICON_SAVE_FAILED = "%s could not be saved - check that the library folder is writable."
IMPORT_AS_KEPT_COPY = "Import As stays Copy for %s without a USD file: %s."
CAPTURE_NO_FILE = "No file was given for the capture."
CAPTURE_NO_ASSETUTILS = "This Houdini has no husd.assetutils (%s), so the viewport cannot be captured."
CAPTURE_NO_VIEWER = "No scene viewer is open - the capture needs a visible viewport to capture."
CAPTURE_VIEWPORT_UNMEASURED = "Could not measure the viewport: %s"
CAPTURE_VIEWPORT_ZERO = "The viewport reports a zero size - it may be hidden or collapsed."
CAPTURE_FOLDER_FAILED = "Could not create %s: %s"
CAPTURE_WRITE_FAILED = "Houdini could not write the thumbnail: %s: %s"
CAPTURE_WROTE_NOTHING = "Houdini reported the capture finished but no image was written.\n\nThe debug log has the viewport details - Preferences > Save Log... if you want to send them on."
CAPTURE_FLAT = "The captured frame was a single flat colour, so nothing was stored. The existing thumbnail is untouched."
CAPTURE_NOT_STORED = "The capture could not be stored in the library, so the existing thumbnail is untouched. The debug log says why."
CAPTURE_NO_SCENE = "No scene is open, so there is nothing to capture."
CAPTURE_OTHER_SCENE = "Houdini has a different scene open, so the capture would be filed under the wrong name.\n\nOpen this scene first."
CAPTURE_SCENE_UNSAVED = "This scene has not been saved yet, so there is nothing to file a thumbnail against.\n\nSave the scene first."
CAPTURE_VIEWPORT_RENDERING = "Please stop the viewport render before capturing."
CAPTURE_RENDERER_DETECTED = "\n\nDetected: %s"
CAPTURE_RENDERER_NOT_READ = "The viewport's renderer could not be read. Set the viewport to Houdini VK, then capture again."
NO_LIBRARY_CONFIGURED_2 = "Set up a library first: open Preferences, add one under Library, press Apply."
NO_NODE_TO_SAVE = "Right-click the node or network you want to save."
RESTART_TO_FINISH_UPDATE = "Amaze was updated while Houdini was running. Restart Houdini to finish."
NODE_CANNOT_BE_SAVED = "\"%s\" can't be saved — it's not a material, color ramp, code node or network."
NODE_SAVE_FAILED_WITH_REASON = "\"%s\" could not be saved: %s"
NODE_SAVE_FAILED = "\"%s\" could not be saved."
SAVED_NODE_GONE = "\"%s\" was deleted or changed while the Save window was open, so it was not saved."
OBJECT_HAS_NO_MATERIAL_PARM = "\"%s\" has no material parameter, so nothing was imported."
NOTHING_TO_SWAP = "No material is bound to \"%s\", so nothing was swapped."
SWAP_NOT_BOUND = "Houdini refused the new binding, so nothing was swapped: %s"
DROP_CANCELED = 'The action was canceled.'

MOVE_DONE = 'Moved %s to %s.'

MOVE_BACK = 'Moved %s back.'

MOVE_PROGRESS = 'Moving %s to %s: %d%%'

MOVE_TAKEN = '%s is already in %s, so it was not moved.'

MOVE_TAKEN_MANY = '%s are already in %s, so they were not moved.'

MOVE_MORE = '%d more'

MOVE_FAILED = '%s could not be moved: %s.'

COPY_LINKED_FOLDER = 'a linked folder is not copied'    # ▸ MOVE_FAILED's reason for a folder that is a link

COPY_CHANGED = 'it was saved again while it was being copied'

COPY_SAME_NAME = "its name differs from another file's only in capitals, and the other drive reads them as one"

MOVE_KEPT_BOTH ='the copy is in place, but the original could not be removed (%s)'

MOVE_OPEN_SCENE = '%s is the scene open in Houdini, so it stays as it is.'

FOLDER_IS_LOCATION = '%s is a location, so it stays as it is.'

FOLDER_HOLDS = '%s holds %s, so it stays as it is.'    # a folder not moved, renamed or trashed, and why

FOLDER_OF_LIBRARY = '%s is a folder of the library open in Amaze, so it stays as it is.'

HOLDS_SCENE = 'the scene open in Houdini'

HOLDS_LIBRARY = 'the library open in Amaze'

HOLDS_LOCATION = 'the location %s'

RENAME_DONE = 'Renamed %s to %s.'

RENAME_TAKEN = 'The name %s is already used in %s.'

RENAME_FAILED = '%s could not be renamed: %s.'

MOVE_BUSY = 'Another move is still running.'

TRASH = 'the Trash'

TRASH_WINDOWS = 'the Recycle Bin'

TRASH_NOT_ALLOWED = 'Houdini is not allowed to control the Finder (System Settings ▸ Privacy & Security ▸ Automation)'

PASTE_DONE = 'Pasted %s into %s.'

PASTE_PROGRESS = 'Pasting into %s: %d%%'

PASTE_TAKEN = '%s is already in %s, so it was not pasted.'

PASTE_TAKEN_MANY = '%s are already in %s, so they were not pasted.'

PASTE_FAILED = '%s could not be pasted: %s.'

PASTE_ASK = '%s is already in %s.'

PASTE_ASK_MANY = '%s are already in %s.'

PASTE_MERGE = ('A pasted folder is merged into the one already there. '
               'Overwrite replaces the files in it that have the same names.')

BUTTONS_OVERWRITE_OR_SKIP = ('Overwrite', 'Skip', 'Cancel')

TITLE_CONVERT_IMAGE = 'Convert Image'

CONVERT_DONE = 'Converted %s to %s.'

CONVERT_PROGRESS = 'Converting %s to %s: %d%%'

CONVERT_TAKEN = '%s is already in %s, so it was not converted.'

CONVERT_TAKEN_MANY = '%s are already in %s, so they were not converted.'

CONVERT_FAILED = '%s could not be converted: %s.'

CONVERT_NO_READER = 'OpenImageIO cannot read %s, so it was not converted.'

CONVERT_NO_TOOL = "Houdini's hoiiotool was not found"

STOCK_LOP_HELPERS_UNAVAILABLE = "Could not load Houdini's material-assignment helpers — material not imported."
NETWORK_REFUSED_MATERIAL_LIBRARY = "%s can't take a Material Library, so the material was not imported.\n\n%s"
MATERIAL_ASSIGN_FAILED = "Imported, but assigning failed: %s"
REFERENCE_HAS_NO_USD = '"%s" is set to Reference and has no USD file: %s.'
SETUP_HAS_NO_USD = '"%s" has no USD file to render: %s.'

USD_NOT_WRITTEN_YET = 'the file is not written yet'    # ▸ the reasons in the messages above

USD_NOT_IN_LIBRARY = 'the file is missing from the library folder'

USD_NEEDS_NODE_TYPE = 'it needs the node type %s, and no computer that has it has written the file yet'

USD_NO_FILE_MADE = 'its nodes gave no USD file'

USD_NOT_ON_DISK = 'the USD file could not be written to the disk'

USD_SETUP_IS_EMPTY = 'the setup holds no node'

USD_NODE_HAS_ERROR = 'the node %s has an error'

USD_COP_NO_PICTURE = 'the COP node %s gives no picture'

USD_MAT_DAMAGED = 'its .mat file looks corrupt or empty'

USD_NO_MATERIAL_NODE = 'no material node to write'

USD_NO_PRIM = 'the nodes produce no prim'

USD_LACKS_NODE_TYPE = 'a node type in it is not available on the computer that tried to write the file'

NO_MATERIAL_DESTINATION_NETWORK = "No place to create the material — dive into a Material Library, /mat or a Material Network first."

IMPORTING_MATERIALS = 'Importing materials'

SAVING_MATERIALS = 'Saving materials'

UPDATING_MATERIALS = 'Updating materials'

UPDATING_LIBRARY = 'Updating the library'

WORK_IMPORTS = IMPORTING_MATERIALS    # ▸ the tab strip's work label, at most 30 characters each

WORK_RENDERS = 'Rendering thumbnails'

WORK_FILE_PICTURES = 'Converting pictures'

WORK_LIBRARY_USD = 'Updating library to %s'

WORK_USD_FILES = 'Writing USD files'

WORK_LISTING = 'Loading online materials'

WORK_PREVIEWS = 'Loading online previews'

ONLINE_IMPORT_STOPPED = 'Import stopped after %d of %d.'

SAVE_STOPPED = 'Saving stopped after %d of %d.'

MATERIAL_GENERATION_FAILED = "Generation failed — see the debug log."
GENERATED_MATERIAL_MOVE_FAILED = "The generated material could not be moved into %s."
GENERATED_MATERIAL_NOT_REGISTERED = "\"%s\" was created in %s but is not on the library node's material list — check that list."
MATERIAL_GENERATION_ERROR = "Material generation failed (%s)."
NO_MATERIAL_SELECTED = "No material selected."
MATERIAL_NOT_UPDATED = "\"%s\" was not updated: %s"
NEW_VERSION_NOT_WRITTEN = '"%s" was saved, but its new version could not be written: %s.'
MATERIALS_NOT_UPDATED = "Some materials were not updated."
MATERIAL_NOT_UPDATED_LINE = "\"%s\": %s"
UPDATE_REFUSED_GONE = "it is no longer in the library."
UPDATE_REFUSED_LIBRARY_UNREADABLE = "the Library database cannot be read."
UPDATE_REFUSED_NOT_KEPT = "its current state could not be kept as a version, so nothing was changed."
UPDATE_REFUSED_CHANGED_ON_DISK = "it was changed on disk since this session read it. Save it as a new material, or reopen the Amaze panel to load the other version first."
UPDATE_REFUSED_NOT_A_BUILDER = "the node is not a Material Builder."
SCENE_FILE_MISSING = "That scene file no longer exists: %s"
SCENE_OPEN_FAILED = "Could not open that scene: %s\n\n%s"
REVEAL_MISSING = "That file or folder no longer exists: %s"
REVEAL_FAILED = "Could not open the file browser: %s"
LIBRARY_PATH_INVALID = "Invalid path — try again."
LIBRARY_LIST_FULL = "The library list is full (%d). Remove one in Manage to add another."
TITLE_CHOOSE_LIBRARY_FOLDER = 'Choose a folder for your Amaze library'

IMPORTED_MATERIAL_MAY_NOT_APPEAR = "\"%s\" was imported into %s but may not appear as a material: %s."
MATERIAL_FAILED_TO_IMPORT = "\"%s\" failed to import."
MATERIAL_COULD_NOT_BE_IMPORTED = "\"%s\" could not be imported: %s"
MATERIAL_NEEDS_NODE_TYPE = "\"%s\" needs the \"%s\" node type, which is not available in this session - is the %s plugin installed?"
MATERIAL_NODE_TYPE_MISSING = "\"%s\" could not be imported - a node type in it is not available in this session (is the %s plugin installed?). %s"
NO_NODES_SELECTED_TO_SAVE = "No nodes selected — nothing to save."
NETWORK_EMPTY_NOTHING_TO_SAVE = "The network is empty — nothing to save."
OCIO_NOT_SET = "Set $OCIO first."
MATERIAL_USES_IMAGE_SEQUENCE = "\"%s\" uses an image sequence. Its images are not copied into the library, and the material reads them where they are:\n%s"

REBUILT_WITHOUT = '"%s" is in the library as a builder for Solaris, which has no %s.'

REBUILT_OUTPUT = '%s output (fed by "%s")'

REBUILT_CONTROLS = 'control %s'
NODE_TYPE_NOT_AVAILABLE = "\"%s\" was not imported: a node type in it is not available in this session. %s"
LINKED_NETWORK_MISSING = "\"%s\" was not imported: its linked nodes were saved from %s, and that network could not be made in this scene."
NODE_IS_NOT_A_MATERIAL_BUILDER = "The selected node is not a Material Builder."
PANEL_NOT_OPEN = "Open the %s panel first."
AMAZE_NOT_IMPORTABLE = "Amaze can't be imported in this session (%s).\n\nCheck that $AMAZE points at the install and that Houdini was restarted after it changed."
NO_RELEASE_TO_INSTALL = "No release to install — check for updates first."
INSTALL_LOCATION_UNKNOWN = "Amaze can't tell where it's installed, so it can't replace itself. Check that $AMAZE points at the install."
UPDATE_ALREADY_RUNNING = "Another Houdini on this computer is installing an add-on or an Amaze update. Try again once it has finished."
UPDATE_AMAZE_OPEN_ELSEWHERE = "Another Houdini on this computer has Amaze open. Quit that Houdini, then install the update."
UPDATE_OFFER = "%s\n\nRestart Houdini after installing."
UPDATE_LIBRARY_AVAILABLE = "Amaze v%s is available. The library will be updated to v%s."
LIBRARY_UPDATE_WARNING = "The library will be updated and won't work with Amaze versions older than %s."
LIBRARY_NEEDS_NEWER_AMAZE = "This library is version %s and needs a newer Amaze. Update Amaze to open it."
LIBRARY_BEFORE_2_0 = "it was made with an Amaze older than 2.0, which this Amaze does not open"
UPDATE_INSTALLED = "Amaze %s installed. Restart Houdini to use it."
UPDATE_OLD_FILES_STAY = " These files of the old version couldn't be deleted: %s"
UPDATE_NOT_COMPLETE = "The update stopped before every file was written (%s). Install it again before you quit Houdini."
UPDATE_FAILED_UNEXPECTED = "The update couldn't be installed (%s)."
CHECKING_FOR_UPDATES = 'Checking for updates'
CHECKING_FOR_ADDONS = 'Checking for add-ons'
DOWNLOADING_UPDATE = 'Downloading the Amaze update'
DOWNLOADING_ADDONS = 'Downloading add-ons'
DOWNLOAD_STOPPED = 'The download was stopped.'
ADDONS_NONE = "No add-ons installed. Check for Updates finds them in the Amaze store."
ADDONS_UP_TO_DATE = "All add-ons are up to date."
ADDONS_AVAILABLE = "Available: %s."
ADDONS_INSTALLED = "Installed. Restart Houdini to load %s."
ADDONS_REST_STOPPED = "The download of the rest was stopped."
ADDONS_TURNED = "Restart Houdini to turn %s %s."
ADDONS_STORE_UNREACHABLE = "The Amaze store couldn't be reached (%s)."
ADDONS_LOCATION_UNKNOWN = "Amaze can't tell where it's installed, so it can't install add-ons. Check that $AMAZE points at the install."
ADDONS_AMAZE_OPEN_ELSEWHERE = "Another Houdini on this computer has Amaze open. Quit that Houdini, then install the add-ons."
ADDON_VERSION = 'version %s'
ADDON_FIELD_NOT_TEXT = '%s is not text'
ADDON_NODE_FIELD_NOT_TEXT = '%s: %s is not text'
ADDON_TOO_LARGE = 'it unpacks to %s, more than the %s an add-on may hold'
ADDON_INSTALL_RUNNING = "%s was not installed: another Houdini on this computer is installing an add-on or an Amaze update. Try again once it has finished."
ADDON_FOLDER_TAKEN = "%s was not installed: its folder %s holds the add-on %s, which it may not replace."

ADDON_LICENSE = 'license: %s'

CANNOT_LOAD_HERE = "This content can't be loaded into this context."
MATERIAL_ALREADY_IN_LIBRARY = '"%s" already exists in the library.'

MATERIALS_ALREADY_IN_LIBRARY = '%d of %d dropped materials already exist in the library.'

LIBRARY_UNREADABLE_SAVES_NEW = '\n\nThe Library database cannot be read, so the existing material stays as it is. Saving will add a new material.'

VERSIONS_OFF_KEEPS_NONE = '\n\nVersions is off for this library, so Overwrite keeps no version.'

SAVE_DID_NOT_COMPLETE_LINE = '"%s": the save did not complete'

CONVERSION_CRASHED_LINE = '"%s": crashed - %s'

MATX_RESOLUTION_SUBSTITUTED = '%s is not available for "%s"; %s was downloaded.'

MATX_NO_RESOLUTION_OFFERED = 'None of the downloads offered for "%s" names a resolution, so it was not imported.'

MATX_RESOLUTION_SETTING_UNREADABLE = 'The texture resolution set in Preferences, %s, is not a resolution, so "%s" was not imported.'

CONVERSION_NO_WIRED_SURFACE = "nothing is wired into the material's surface output, so there is no surface to convert"

CONVERSION_NO_SURFACE = 'the network has no surface output and holds %d surface shaders, so there is no one surface to convert'

CONVERSION_NO_MAPPING = '"%s" (%s) has no MaterialX form'

CONVERSION_NO_REDSHIFT = '"%s" (%s) has no Redshift equivalent'

CONVERSION_REFUSED = '"%s" is %s'

CONVERSION_FEEDS_DEFAULT = ': the input it feeds has the MaterialX default'

CONVERSION_FEEDS_SHADER_VALUE = ": the input it feeds has the shader's own value"

CONVERSION_OUTPUT_UNMAPPED = '"%s" feeds from its %s output, which has no MaterialX form: the input it feeds has its default value'

CONVERSION_OPERATION = '"%s" runs operation %s, which has no MaterialX form: the input it feeds has the MaterialX default'

CONVERSION_NO_FORM = '"%s" uses %s, which MaterialX has no form for: the new material is made without it'

CONVERSION_NOT_CORRECTED = '"%s" corrects by %s, which MaterialX has no form for: the new texture is uncorrected'

CONVERSION_METAL = '"%s": the measured complex index of refraction became a metalness-1 Standard Surface with its normal-incidence reflectance as base colour'

CONVERSION_METAL_IN_MIX = '"%s" is a measured metal mixed in "%s", and the rebuilt metal is a whole surface: the new material has that mix without it'

CONVERSION_METAL_VALUE = '"%s" feeds %s on the measured metal "%s": the rebuilt metal has the value set there'

CONVERSION_METAL_WITHOUT = '"%s" feeds %s on "%s": the rebuilt metal is made without it'

CONVERSION_INPUT_WIRED_NOT_CARRIED = '"%s" feeds %s: %s has no such input, so the new material is made without it'

CONVERSION_INPUT_SET_NOT_CARRIED = '"%s" sets %s: %s has no such input, so the new material is made without it'

CONVERSION_CLASSIC_SET = '"%s" is set (%s): Standard Surface has no input for %s, so the new material is made without it'

CONVERSION_CLASSIC_MODEL = '"%s" is not at its default, and Standard Surface shades it by its own GGX model'

CONVERSION_VALUE_NOT_COPIED = '%s: "%s" has its own value there, as Houdini refused this one: %s'

CONVERSION_VALUE_AT_FRAME = '"%s" is animated or linked: the new material is made from %s, its value at frame %s'

CONVERSION_RAMP_AT_FRAME = 'the ramp of "%s" is animated or linked: the new material is made from the ramp at frame %s'

CONVERSION_CONTROL_VALUE = '"%s" is a promoted control: the new material has its value on the input it feeds'

CONVERSION_WIRE_REFUSED = '"%s" cannot be wired to %s on "%s", so that input has its own value'

CONVERSION_PLACEMENT_NOT_CARRIED = '"%s" is placed by "%s", which the Texture Sampler has no setting for: the new texture has the sampler\'s default placement'

CONVERSION_UV_SET_NOT_CARRIED = '"%s" reads UV set %d, and the Texture Sampler reads the UVs its UV Channel names'

CONVERSION_OUTPUT_BUMP_LEFT_OUT = 'the new material has the shader\'s own bump and is made without the bump "%s" on the material output'

CONVERSION_BUMP_SCALE = 'the bump height of "%s" is the same number in the copy, and the two may not mean the same distance'

CONVERSION_NO_TEXTURE = '"%s" (%s) has no texture, so the new one has none either'

CONVERSION_NOISE = '"%s" (Maxon Noise) is now a MaterialX fractal noise, which has another pattern'

CONVERSION_RAMP_MAPPING = '"%s" (RS Ramp) has a %s input mapping, and the Karma ramp runs along V in its place'

CONVERSION_RAMP_ALT = '"%s" (RS Ramp) reads the Alt input source, and the Karma ramp reads the UVs in its place'

CONVERSION_RAMP_NO_NODE = '"%s" (RS Ramp): Houdini made no Karma ramp (%s), so the input it feeds has the MaterialX default'

CONVERSION_RAMP_ONE_COLOUR = '"%s" (RS Ramp): what feeds its input has no MaterialX form, so the new ramp shows one colour'

CONVERSION_GRADIENT_LINEAR = '"%s" has a curved gradient, and the new one runs straight from knot to knot'

CONVERSION_LAYER_WITHOUT = 'what feeds layer %d of "%s" has no MaterialX form, so the new material is made without that layer'

CONVERSION_LAYER_NORMAL = 'layer %d of "%s" blends by %s, which MaterialX has no node for: the new layer blends as Normal'

CONVERSION_EXTINCTION = '"%s" has an extinction coefficient, which MaterialX has no form for: the new blend goes by the index of refraction alone'

CONVERSION_CONTRAST = "the contrast %s of \"%s\" is now MaterialX's own contrast around 0.5, which has another curve"

CONVERSION_ATTRIBUTE = 'the particle attribute "%s" is now read by a MaterialX geometry property, from the geometry that has it'

CONVERSION_NO_ATTRIBUTE = '"%s" (Particle Attribute Lookup) names no attribute, so the input it feeds has the MaterialX default'

CONVERSION_GLOSSY_TEXTURE = '"%s" is on, and "%s" has a texture: the new material reads that texture as roughness'

CONVERSION_GLOSSINESS = '"%s" is on, so the new "%s" is one minus the glossiness'

CONVERSION_BLEND_WITHOUT = '"%s" (%s) feeds a material blend and has no MaterialX form, so the new blend is made without it'

CONVERSION_BLEND_LUMINANCE = 'the blend colour "%s" is not grey (%s), and MaterialX mixes surfaces by one weight: the new weight is its luminance'

CONVERSION_BLEND_NO_BASE = '"%s" blends materials and has no base material, so there is no surface to convert'

CONVERSION_BLEND_ADDS = '"%s" adds the layer %s, and MaterialX mixes it in by its weight'

CONVERSION_BLEND_BASE_ONLY = 'no layer of the material blend "%s" has a MaterialX form, so the new material is its base material'

CONVERSION_MIX_ONE = '"%s" mixes two materials and not both have a MaterialX form, so the new material is the one that has'

CONVERSION_VECTOR_MAP = '"%s" displaces by a vector, written as a tangent-space vector map'

CONVERSION_VECTOR_AXES = '"%s" displaces by a vector map, read with the axes and the space of MaterialX'

CONVERSION_BARE_DISPLACEMENT = '"%s" displaces "%s" without a displacement node: the new displacement has height 1'

CONVERSION_LOBES = "\"%s\": %s is now a Standard Surface, lobe by lobe"

CONVERSION_LEGACY_GAMMA = '"%s" has a legacy gamma of %s, and the new image is read as linear'

CONVERSION_COLOUR_SPACE = '"%s" reads its file as %s, and the new image has the default colour space'

CONVERSION_PROJECTION = '"%s" is a %s projection, and the new image reads the UVs of the mesh'

CONVERSION_TRANSFORM = '"%s" is a %s, which MaterialX has no form for: the new image is placed without it'

CONVERSION_INVERT_LINEAR = '"%s" inverts before it is made linear, and MaterialX inverts the linear value'

CONVERSION_RANGE_LINEAR = '"%s" interpolates by %s, and MaterialX\'s range is linear'

CONVERSION_CHANNELS_AS_READ = '"%s" converts colour spaces (%s), which MaterialX has no node for: the new channels are as they were read'

CONVERSION_MODULO = '"%s" keeps the sign of a negative remainder, and MaterialX\'s modulo is always positive'

CONVERSION_NORMAL_WORLD = '"%s" reads the normal in a space MaterialX has no node for: the new one reads it in world space'

CONVERSION_OCTANE_WITHOUT = '"%s" is a %s, which Octane\'s builder does not take: the new material is made without it'

CONVERSION_OCTANE_OWN_VALUE = ', and %s has its own value'

CONVERSION_OCTANE_MIX = '"%s" mixes two surfaces, which Octane shows in its error colour'

CONVERSION_OCTANE_IGNORES = '"%s" uses %s, which Octane has no place for: it renders without it'

CONVERSION_OCTANE_WIRE_ONLY = '"%s" sets %s by value, and Octane reads that from a wire alone: it renders with its own default'

CONVERSION_DIFFERS_LINE = '  [differs] %s'

CONVERSION_APPROXIMATED_LINE = '  [approximated] %s'

CONVERSION_WHOLE_LINE = '  every input is converted'

ASSET_FAILED_TO_IMPORT_LINE = '"%s" failed to import: %s'

NAMELESS_NODE_ASSET = 'node asset'

NAMELESS_MATERIAL = 'material'

NO_LIBRARY_TO_IMPORT_INTO = 'No library to import into.'

ONLINE_SOURCE_UNKNOWN_NAMED = 'Unknown source %s'

ONLINE_SOURCES_NOT_REACHED = "%s cannot be reached at the moment."

NO_DOWNLOADABLE_PACKAGE = '"%s" has no downloadable package.'

STORE_TILE_HAS_NO_ENTRY = 'the record carries no manifest entry'

STORE_TILE_NOT_IMPORTED = 'the tile could not be imported'

STORE_TILE_IMPORTED_NOTHING = 'nothing in this tile could be imported'

STORE_RESTORE_SUMMARY = 'Restored %d, %d replaced.'

NODE_HAS_NO_FILE_PARM = '%s has no file parameter to take %s'

NODE_HAS_NO_COLOR_RAMP = '%s has no color ramp to take the gradient'

LOG_SAVED_AS = 'Saved as:\n%s'

LOG_NOT_CLEARED = 'the debug log could not be cleared (%s). It is still there, and Debug Mode keeps writing to it.'

CHECK_LIBRARY_ONLY_A_REPORT = 'This Houdini session has already read this library, so this is only a report: open Amaze and use Check in Preferences ▸ Library to act on it.'

BUTTON_SHOW_IN_FOLDER = 'Show in Folder'



TITLE_AMAZE = 'Amaze'

TITLE_CHECK_LIBRARY = 'Check Library'

CHECK_FOUND_HEAD = 'Check Library found:'

BUTTON_FIX_ALL = 'Fix All'

BUTTON_FIX_SAFE = 'Fix Safe'

BUTTON_FIX_CANCEL = 'Cancel'

CHECK_NOTHING_TO_REPAIR = 'Nothing to repair.'

CHECK_DATABASE_CORRUPT = 'The %s database is corrupt.'

CHECK_DATABASE_MISSING = 'The %s database is missing.'

CHECK_DATABASE_NEWER = 'The %s database is from a newer Amaze.'

CHECK_DATABASE_OLDER = 'The %s database is from an older Amaze. Fix updates it.'

CHECK_DATABASE_IN_USE = 'The %s database is in use.'

CHECK_FOLDER_UNREAD = 'The %s folder cannot be read.'

CHECK_DRIVE_NOT_CONNECTED = "A folder's drive is not connected."

FIXED_RESTORED = '%s restored from its newest backup.'

FIXED_REBUILT = "%s rebuilt from the assets' own files."

FIXED_EMPTIED = '%s starts empty.'

CONFIRM_FIX_ALL_TRASH = 'Fix All moves these to the trash. An asset named here is removed from its database.'
CONFIRM_FIX_ALL_FAVORITE = "A favorite named here is only removed from your favorites; its file may still be on another computer."
CHECK_FAVORITE_LABEL = "%s (Favorite)"

BUTTONS_FIX_ALL_TRASH = ('Move to Trash', 'Skip These', 'Cancel')

FIXED_RECOVERED = '%s added to the database.'

FIXED_RECORDS = '%s written again from the database.'

FIXED_CONVERTED = '%s updated for this Amaze.'

MEND_FROM_BACKUP = '%s: from its backup of %s'

MEND_REBUILT = "%s: rebuilt from the assets' own files"

MEND_EMPTY = '%s: empty'

CONFIRM_FIX_ALL_MISSING = 'Fix All writes a new file for each database below that is missing. If the library folder syncs, the file may still be on its way: then press Leave Them and wait for it.'

BUTTONS_FIX_ALL_MISSING = ('Write Them', 'Leave Them', 'Cancel')

FIXED_RELISTED = '%s put back in the version list.'

FIXED_UNCATEGORIZED = '%s put in Uncategorized.'

FIXED_REMOVED = '%s removed from the database.'

FIXED_TRASHED = '%s moved to the trash.'

FIXED_FAVORITES = '%s removed.'

FIXED_FOLDERS = '%s removed from the Files section.'

CHECK_DATABASE_EMPTY_KEEPS = 'The %s database holds nothing, so the files that may be its stay where they are.'
CHECK_BACKUPS = 'It has %s.'
CHECK_NO_BACKUP = 'It has no backup.'
CHECK_DATABASE_SHRUNK = 'The %s database holds %d, under half of the %d its newest backup holds.'
CHECK_ROWS_WITHOUT_FILES = '%s in %s %s no files. A file still syncing looks the same.'
CHECK_ROWS_WITHOUT_NETWORK = '%s in %s %s no network file (.mat). A file still syncing looks the same.'
CHECK_ROWS_WITHOUT_RECORD = '%s in %s %s no record file (.json). Fix writes it again from the database.'
CHECK_ASSETS_OLDER = '%s with files from an older Amaze. Fix updates them.'
CHECK_UNLISTED_FOLDERS = '%s in no database; %d of them can be recovered from their own record.'
CHECK_ORPHANS = '%s that no database or version list names.'
CHECK_UNLISTED_VERSIONS = '%s on disk that the version list does not name.'
CHECK_LEFTOVERS_FOUND = "%s left over from Amaze's own work."
CHECK_CONFLICTS_KEPT = '%s from a sync service, left where they are: each differs from its original, or has none.'
CHECK_UNKNOWN_FOUND = 'Not known to Amaze: %s.'
CHECK_NO_CATEGORY = '%s with no category, shown only under All.'
CHECK_LOCATIONS_GONE = 'Files section folders not on this computer: %s.'
CHECK_FAVORITES_GONE = '%s of files that are gone.'
CHECK_TRASH_EMPTY = "The library's trash is empty."
CHECK_TRASH_HOLDS = "The library's trash holds %s (%s); its oldest day is deleted on %s."
CHECK_REBUILD_REFUSED = 'The %s database reads, so it was left as it is.'
CHECK_FAVORITES_NOT_SAVED = 'The favorites could not be saved.'
CHECK_PICK_REPAIR = ("The %s database cannot be read. Restore its newest backup, from %s, or rebuild it "
                     "from the record in each asset's folder?")
CHECK_PICK_REBUILD = ("The %s database cannot be read and has no backup that reads. Rebuild it from the "
                      "record in each asset's folder?")
BUTTONS_RESTORE_OR_REBUILD = ('Restore Backup', 'Rebuild', 'Cancel')
BUTTONS_REBUILD_ONLY = ('Rebuild', 'Cancel')

TITLE_LOG_NOT_SAVED = 'Log not saved'

TITLE_LOG_SAVED = 'Log saved'

TITLE_SAVE_LOG_TO_FOLDER = 'Save Amaze log to folder'

TITLE_EMPTY_SNIPPET = 'Empty snippet'

TITLE_SAVE_TO = 'Save to %s'

TITLE_ADD_COMMENT_PICTURE = 'Add a picture to this comment'
TITLE_IMPORT_PACKAGE = 'Import Amaze Package'
TITLE_EXPORT_PACKAGE = 'Export Amaze Package'
TITLE_IMPORT_GALLERY = 'Import Gallery (.gal)'
TITLE_IMPORT_MATERIALX = 'Import MaterialX (.mtlx)'

DELETE_ONE = 'Delete %s? %s deleted permanently. %s not affected.'    # a section's DeleteWords fill it
DELETE_MANY = 'Delete %d %s? %s deleted permanently. %s not affected.'
DELETE_ROW_NAMED = '"%s"'    # the row a delete prompt names

STATUS_LINE = 'Amaze: %s'    # every status line names its sender
STATUS_GENERATED = 'generated %s in %s'
STATUS_BUILT_IN = '%s in %s'
STATUS_COLOR_COPIED = 'copied %s (%s)'


BUTTONS_REPAIR_OR_OPEN_WITHOUT = ('Repair', 'Open Without Library')

BUTTONS_REPAIR_OR_CANCEL = ('Repair', 'Cancel')

BUTTONS_IMPORT = ('Import', 'Cancel')

BUTTONS_DELETE = ('Delete', 'Cancel')
CATEGORIES_SAME_NAME = '%s has %s named "%s".\n\nJoin puts their assets in one category. Keep Both renames the lower one to %s.'
BUTTONS_SAME_NAME = ('Join', 'Keep Both', 'Cancel')
CATEGORY_RENAMED_TWICE = 'Someone else renamed a category in %s to "%s" while you renamed it to "%s".'
CATEGORY_RENAMED_TWICE_BY = '%s renamed a category in %s to "%s" while you renamed it to "%s".'
BUTTON_USE_NAME = 'Use %s'
BUTTON_KEEP_NAME = 'Keep %s'

BUTTONS_REMOVE = ('Remove', 'Cancel')

BUTTONS_DELETE_USER = ('Delete User', 'Cancel')

BUTTONS_OPEN_PREFERENCES = ('Open Preferences', 'Close')

BUTTONS_SHOW_IN_FOLDER = (BUTTON_SHOW_IN_FOLDER, 'Close')

BUTTONS_TURN_ON = ('Turn On', 'Cancel')

BUTTONS_INSTALL_UPDATE = ('Install Update', 'Later')

BUTTONS_CONTINUE = ('Continue', 'Cancel')

BUTTONS_UPDATE_AMAZE = ('Update Amaze', 'Cancel')

BUTTONS_SAVE_VERSION_OR_NEW = ('Save Version', 'Save New', 'Cancel')

BUTTONS_OVERWRITE_OR_NEW = ('Overwrite', 'Save New', 'Cancel')

BUTTONS_SAVE_NEW = ('Save New', 'Cancel')

BUTTONS_NEW_OR_SWAP = ('New Material', 'Swap', 'Cancel')

BUTTONS_REPLACE = ('Replace', 'Cancel')


HELP_MATERIAL_VERSIONS = "This is shared: everyone working from this library gets the same setting.\n\nWith it on, saving over an existing material keeps the previous version."
HELP_DELETE_USER = 'Their favorites and registered folders are removed from this library everywhere it syncs. A machine signed in as "%s" will ask who is using the library the next time it opens. This cannot be undone.'
HELP_DELETE_VERSION = 'Moves the version to the library trash. It will be deleted after %d days.'

HELP_LOG_SAVED = 'It contains your file paths, asset and material names - check before sharing it.'

HELP_CONVERT = ('New Material builds the converted material beside the old one. '
                "Swap puts it in the old one's place, with the same name.")

HELP_CHANGE_TO_LIBRARY = ('The node keeps its name and its place. '
                          'Changes made to it in this scene are replaced.')


SNIPPET_HAS_NO_CODE = "No code to save."

SNIPPET_RUN_FAILED = "\"%s\" stopped: %s"
SNIPPET_NOT_PYTHON = "\"%s\" was not run: it is %s, and only a Python snippet runs in Houdini."
CONFIRM_CLEAR_THUMBNAIL_CACHE = "This deletes all cached thumbnails from disk. They regenerate as you browse."
NO_SCENE_VIEWER_FOR_THUMBNAIL = "Thumbnails render with a Scene Viewer's color settings, and none is open. Open one, then use Render Image."
THUMBNAIL_RENDERER_NOT_LOADED = '"%s" was not rendered because %s isn\'t loaded in this Houdini session.'

NEW_NAME_HAS_A_SLASH = '"%s" cannot be a name here: a slash divides folders.'
NEW_NAME_NOT_FOR_WINDOWS = 'A name on Windows cannot hold any of these: \\ / : * ? " < > |'
NEW_FOLDER_TAKEN = 'A folder named %s is already in %s.'
NEW_FOLDER_FAILED = 'The folder %s could not be made: %s'
SAVE_SCENE_TAKEN = 'A file named %s is already in %s, so the scene was not saved.'
SAVE_SCENE_FAILED = 'Houdini could not save the scene as %s: %s'

LOG_NOT_SAVED_UNEXPECTED = "The log couldn't be saved: %s"
CONVERSION_SUMMARY = "Converted %d of %d %s material(s) to %s."
NODE_CONVERTED = 'Converted "%s" to %s.'

NODE_SWAPPED = 'Converted "%s" to %s in its place.'

NODES_CONVERTED = 'Converted %d materials to %s.'

NODES_SWAPPED = 'Converted %d materials to %s in their place.'

NODE_NOT_A_MATERIAL = '"%s" is not a material Amaze can convert.'

CONVERSION_FAILED = 'the conversion failed, so no copy was made: %s'

COPY_NOT_PLACED = 'the copy was made, but it could not be put in its place: %s'

SWAP_KEPT_OLD_NODE = 'the old node is kept, and the copy is beside it'

CONVERT_ASK = 'Convert "%s" to %s?'

CONVERT_ASK_MANY = 'Convert %d materials to %s?'

NOT_IN_OPEN_LIBRARY = '"%s" is not in the open library.'

RENDERER_SWITCHED_OFF = '"%s" is a %s material, and %s is switched off in Preferences. Switch it on to see its tile.'

CHANGE_TO_LIBRARY_ASK = 'Replace "%s" with the library version?'

CHANGE_TO_LIBRARY_ASK_MANY = 'Replace %d materials with their library versions?'

NODE_CHANGED_TO_LIBRARY = '"%s" changed to the library version.'

NODES_CHANGED_TO_LIBRARY = '%d materials changed to their library versions.'

CHANGED_TO_LIBRARY_SUMMARY = '%d of %d materials changed to their library versions.'

NODE_ASSETS_IMPORT_FAILURES = "Some node assets couldn't be imported."
MATERIALS_SAVE_FAILURES = "Some materials could not be saved."
MATERIALS_IMPORT_FAILURES = "Some materials could not be imported."
LOADER_SOP_HAS_NO_FILE_PARM = "The \"%s\" SOP has no file parameter to set."
GEOMETRY_IMPORT_FAILED = "Could not import %s: %s"
HOLDER_NOT_MADE = "No %s node was made in %s: %s"
