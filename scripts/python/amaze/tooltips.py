"""Every hover text Amaze shows, in one document. ▸p/messages-in-three-places"""

from __future__ import annotations


PREFS_LIBRARY = 'The library Amaze shows.'   # ▸ P01

PREFS_ADD_LIBRARY = 'Add a library folder, or an empty folder for a new library.'

PREFS_MANAGE_LIBRARIES = 'Remove libraries from the list.'

PREFS_CHECK_LIBRARY = "Check the library's databases and folders and fix what you choose."

PREFS_RELOAD_LIBRARY = 'Reload the library from disk.'

PREFS_OPEN_LIBRARY_FOLDER = 'Open the library folder.'

PREFS_MATERIAL_VERSIONS = 'Keep the old material as a version when saving over it, for everyone using this library.'

PREFS_LIBRARY_USER = 'Your name in this library, which your favorites and folders follow.'

PREFS_RENAME_USER = 'Rename this user.'

PREFS_DELETE_USER = 'Remove this user with their favorites and folders.'

PREFS_CACHE_PATH = 'Where the preview cache is kept on this machine.'

PREFS_DEFAULT_CACHE = 'Use the default location for the preview cache.'

PREFS_DELETE_LOCAL_CACHE = 'Delete the preview cache, which rebuilds as you browse.'

PREFS_RENDER_SIZE = 'Thumbnail size in pixels.'   # ▸ Preferences - Render tab (P02)

PREFS_SAMPLES_REDSHIFT = 'Render quality for Redshift thumbnails.'

PREFS_SAMPLES_KARMA = "Render quality for Karma thumbnails. Karma's default is 9."

PREFS_SAMPLES_OCTANE = 'Render quality for Octane thumbnails.'


PREFS_GEOMETRY_SHADING = 'How geometry thumbnails are drawn.'

PREFS_GEOMETRY_BACKGROUND = 'The background behind geometry thumbnails.'

PREFS_RENDER_ON_IMPORT = 'Render thumbnails as soon as materials are imported.'

PREFS_GENERIC_FILE_ICONS = 'Files without a preview show the generic icon instead of the system icon.'
PREFS_DOUBLE_CLICK_MAXIMIZES = ('A double-click on an image file maximizes it in the grid area, as G does, '
                                'instead of setting it on the selected node.')

PREFS_CONVERSION_THREADS = 'How many EXR and HDR thumbnails are made at once.'

PREFS_DOWNLOAD_RESOLUTION = 'The texture size to download, else the largest available.'

PREFS_PARALLEL_DOWNLOADS = 'How many files download at once.'


PREFS_RENDERER_SWITCH = 'Offer this renderer in Amaze.'   # ▸ Preferences - UI ▸ Renderer (P03a)

PREFS_SECTION_SWITCH = 'Show this section as a tab in the pane.'   # ▸ UI ▸ Sections (P03b)

PREFS_SHOW_TOOLTIPS = 'Show a tip when the pointer rests on an Amaze control.'   # ▸ Preferences - UI tab (P04)
PREFS_TOOLTIP_DELAY = 'How long, in milliseconds, the pointer rests on a control before its first tip shows.'   # ▸ Preferences - UI tab (P04)

PREFS_SIDEBAR_COUNTS = 'Show how many items each category has.'

PREFS_HIDE_EMPTY_CATEGORIES = 'Hide the categories the Filter leaves empty.'

PREFS_STEP_SIZE = 'Step the tile size slider from mark to mark.'

PREFS_WRITE_PATHS_AS = 'Paths inside this variable are written with it, others in full.'

PREFS_IMPORT_USD_AS = 'The node a USD file becomes in Solaris: a Reference or a Sublayer.'

PREFS_TILE_ICON_LINE = 'Line weight of the tile icons.'


PREFS_ADDON_SWITCH = 'Load these nodes from the next Houdini start.'   # ▸ Preferences - Add-On tab (P05)

PREFS_ADDONS_CHECK = 'Look in the Amaze store for new add-ons and versions.'

PREFS_ADDONS_UPDATE = 'Install what the check found, then restart Houdini.'

PREFS_INSTALL_UPDATE = 'Install the new release, then restart Houdini.'   # ▸ Preferences - About tab (P06)

PREFS_CHECK_FOR_UPDATES = 'Check for a newer Amaze.'

PREFS_REPORT_A_BUG = 'Open the bug page with your versions filled in.'

PREFS_DEBUG_MODE = 'Write a session log to help diagnose problems.'

PREFS_OPEN_LOG = 'Open the debug log.'

PREFS_SAVE_LOG = 'Save a copy of the debug log, which holds your file paths and asset names.'

PREFS_CLEAR_LOG = 'Clear the debug log.'

PREFS_ADDON_BETAS = 'Install add-on betas instead of releases.'

CUSTOMIZE_TILE_NAME = 'Rename this tile.'   # ▸ Settings window (D02)

CUSTOMIZE_CATEGORY = 'Move every selected tile to this category.'

CUSTOMIZE_TAGS_ONE_TILE = 'Tags for this tile, separated by commas.'

CUSTOMIZE_TAGS_MANY_TILES = 'Tags to add to every selected tile, separated by commas.'

CUSTOMIZE_IMPORT_AS = ('Decides what an import to Solaris creates: Copy builds the material in the '
                       'scene, Reference points at its USD file in the library.')
CUSTOMIZE_IMPORT_AS_SETUP = ('Decides what an import to Solaris creates: Copy builds the nodes in the '
                             'scene, Reference points at their USD file in the library.')

CUSTOMIZE_ICON = 'What the tile shows.'

CUSTOMIZE_LIGHT_ICON = 'Draw the icon lines light for a dark background.'

CUSTOMIZE_CUSTOM_COLOR = "Pick any background color in Houdini's color picker."

SAVE_NAME = 'The name it is saved under.'   # ▸ Save dialogs (D09, D11)

PANEL_FAVORITES = 'Show favorites.'   # ▸ Panel toolbar

PANEL_COMMENTS = 'Comments for the selected tile.'

PANEL_ONLINE = 'Browse materials online.'

PANEL_VIEW_MENU = 'Import a gallery, a MaterialX file or a package, or export a package.'

PANEL_INFO = 'Details of the selected tile.'

PANEL_KIND_FILTER = 'Show one kind of tile.'

PANEL_PREFERENCES = 'Open preferences.'

PANEL_REFRESH = 'Refresh this folder.'   # ▸ the section tab strip, File only

PANEL_STOP = 'Stop'   # ▸ the section tab strip, in Refresh's place while work that can be stopped runs

PANEL_IMAGE_MAXIMIZE = 'Maximize the selected image.'   # ▸ the section tab strip, File only

PANEL_IMAGE_MINIMIZE = 'Minimize the image.'   # ▸ the same button while an image is maximized

PANEL_HISTOGRAM_SHOW = 'Show the histogram.'   # ▸ the image view's histogram button

PANEL_HISTOGRAM_HIDE = 'Show the image again.'   # ▸ the histogram's close button

PANEL_CATEGORIES = 'Show the category sidebar.'

PANEL_SIDE_PANE = 'Show the Comments and Info pane.'   # ▸ the toolbar's right end

PANEL_VIEW_MODE = 'Show tiles as a grid or a list.'

PANEL_SEARCH = 'Search names, or tags with a colon first: :metal.'   # ▸ Panel filter row

PANEL_TILE_SIZE = 'Tile size.'

PANEL_TILE_SIZE_LIST = 'Tile size, in the grid only.'

NOTES_ADD_TODO = 'Add a bullet point or an image.'   # ▸ Comments pane
