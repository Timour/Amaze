"""The design's fixed values; sizes are halved, scaled by `theme.ui_px`. ▸p/one-design-document"""

from __future__ import annotations

D02_CELL = 34            # ▸ D02 Settings (Tile Icon): one icon button in the chooser grid
D02_CELL_ART = 20        # the icon's art inside its button
D02_GRID_SPACING = 2     # the chooser grid's cell gap, unscaled

CODE_SYNTAX = {    # ▸ token kind: Houdini's own colour name, and its value in UIDark.hcs headless
    "plain": ("ParmSyntaxPlainColor", "#bcbec3"),
    "comment": ("ParmSyntaxCommentColor", "#7b7e84"),
    "string": ("ParmSyntaxStringColor", "#79a978"),
    "attrib": ("ParmSyntaxVarColor", "#c892ca"),       # @P, v@center
    "number": ("ParmSyntaxNumberColor", "#ebb845"),
    "keyword": ("ParmSyntaxKeywordColor", "#6799c0"),  # if, for, return
    "type": ("ParmSyntaxTypeColor", "#93d4eb"),        # vector, int, float
    "function": ("ParmSyntaxFuncColor", "#8888c1"),    # point, addpoint
}

P01_LIGHT_IDLE = "#787878"      # ▸ P01's Check Database light before a check, filled, no stroke
P01_LIGHT_CLEAN = "#3fc28a"     # the check found nothing
P01_LIGHT_FOUND = "#ff3600"     # the check found something
P01_LIGHT_UNCHECKED = "#ffae00"  # a part could not be checked now

LABEL_COLOURS = (              # ▸ the sidebar's Label submenu (C09c): its four chips
    ("Red", "#e0693e"),
    ("Yellow", "#f6ca6d"),
    ("Blue", "#93b9e7"),
    ("Green", "#a4c18a"),
)

COMMENT_ICON_COLOR = "#765d99"   # ▸ the Comments pane (N01): its header icon, and its toolbar button while open
COMMENT_DONE_COLOR = "#4af2a1"   # a done to-do
COMMENT_OPEN_COLOR = "#ff7760"   # an open to-do
COMMENT_PLACEHOLDER = "Write a comment..."    # the empty comment's grey text
SIDE_PANE_MIN_WIDTH = 220    # the narrowest a pane with a header is dragged
COMMENT_DIM_NAME = "Nothing Selected"   # ▸ nothing selected (N01B): the header's two labels,
COMMENT_DIM_TYPE = "Type"
COMMENT_DIM_TEXT_OPACITY = 0.5          # drawn at half their usual opacity
COMMENT_DIM_ICON_OPACITY = 0.25         # the speech bubble,
COMMENT_DIM_ICON_COLOR = "#ffffff"        # in white
COMMENT_DIM_ADD_COLOR = "#565656"         # the + art with its menu triangle

ONLINE_ICON_COLOR = "#fdba00"    # ▸ B01c: the toolbar's Online button while the online world is open
SCENE_ROW_COLOR = "#ff6600"    # ▸ G02b: the File sidebar's `$HIP` name while another row is selected
ABOUT_REPO = {"row": 55, "mark": {"x": 6, "y": 15, "w": 26, "h": 25}, "gap": 10, "text": "#979797"}    # ▸ P06: GitHub's mark, its address
TOOLBAR_SEARCH_END_GAP = 6    # the least space between the Search box and the right-end buttons, narrow
STRIP_TAB_GAP = 8    # ▸ S01: the least space after the last tab before a button or the work text
STRIP_LINE_WEIGHT = 1    # px: the stroke of S01's bottom line, which its node box omits
EMPTY_SIDE_MARGIN = 24    # the empty state's least space to each side of the grid, in a narrow pane
INFO_ICON_COLOR = "#b69c51"      # ▸ the info pane (N02): its header icon, and its toolbar button while open
INFO_DIVIDER_WEIGHT = 2             # px: the stroke of N02J's divider line, which its node box omits
SIDE_PANE_ART_TURN = 180    # ▸ B01: the right pane's button draws the sidebar's art turned round
HISTOGRAM_GROUND = "#000000"    # ▸ QML V01B: the histogram in the picture's place,
HISTOGRAM_TRACES = {"blue": "#bf889cff", "green": "#528d59", "red": "#bfff8888", "brightness": "#ffffff"}    # 75%
HISTOGRAM_MARKER = "#171717"    # the line across each band at half its height
HISTOGRAM_LINE_WIDTH = 1    # px, traces and markers
HISTOGRAM_HOVER_BORDER = "#575757"    # ▸ QML V01 and V01B: its two buttons' border while hovered


CODE_TEXT_OPACITY = 0.5         # ▸ T05B: a code tile's text at half strength, under its run button
GRID_BACK = "#272726"               # the QML grid headless; with an interface, Houdini's own
BADGE_LEAST = 12                # px: a corner badge is never smaller, at any tile size
TILE_SIZES = (64, 128, 192, 256, 320, 384, 448, 512)    # the slider's steps; a tile below 64 is smaller than its badges
LIST_TILE_SIZE = 16             # list mode's one size
LIST_TEXT_COLOR = "#d8d6d4"            # a table is read down its columns, so every column is drawn in this except Category


SIDEBAR_PICKER_START = "#4af2a1"    # the colour picker's starting colour for a row that has none

BTN_APPLY = "Apply"                 # ▸ THE WORDS, from here down. Buttons first
WORK_LABEL_COLOR, WORK_LABEL_SIZE = "#a6a6a6", 12    # ▸ the tab strip's work label (QML S03), its size in px
BTN_ACCEPT = "Accept"               # commits and CLOSES; Apply commits and stays open - Houdini's own pair (ref ▸ windows/optype)
LABEL_CUSTOM_COLOR = "Custom Color"      # a LABEL since the 2026-08-27 overhaul: the chip beside it is the button
BTN_CLEAR_SEARCH = "Clear Search"
BTN_SHOW_ALL = "Show All"
BTN_LOCATE = "Locate"
BTN_REMOVE_FROM_LIST = "Remove from List"
BTN_SELECT = "Select"

LABEL_TAGS = "Tags"                 # ▸ field labels and placeholders
LABEL_CATEGORY = "Category"
LABEL_ICON = "Image"                # the D02 menu choosing the tile's face
FACE_LABELS = ("Image", "Generic Icon", "Custom Icon")    # its items, in `tile_icons.FACES` order
LABEL_LIGHT_ICON = "Light Icons"    # the D02 toggle that replaced the Lines dropdown: OFF = dark lines, ON = light
LABEL_NAME = "Name"
LABEL_SECTION = "Section"
LABEL_LANGUAGE = "Language"
LABEL_IMPORT_AS = "Import As"    # the D02 menu after Tags
IMPORT_AS_LABELS = ("Copy", "Reference")    # its items, in `material.IMPORT_AS` order
PLACEHOLDER_SEARCH_ICONS = "Search"     # D02 drew the count in it; it does not any more
LABEL_NOT_CONNECTED = "not connected"    # D15: a listed library whose folder cannot be reached
LABEL_LIBRARY_FORMAT = "Current Library Format: %s"    # ▸ P01, beside Check
LABEL_UPGRADES_LIBRARY ="Apply/Accept will upgrade your library to v%s"   # beside Apply
LABEL_LIBRARY_TOO_NEW = "You need to update Amaze to use this library"
LABEL_LIBRARY_UNREACHABLE = "Amaze cannot reach this library"
LABEL_SWITCH_LOCKED = "Another Houdini on this computer has Amaze open. Quit that Houdini, then switch the library or the user."
LABEL_USER_LOCKED = "Please close one Amaze panel to switch user"
BTN_CHECK = "Check"                 # the row's button, until a check finds what can be fixed
BTN_REPAIR = "Repair"
BTN_FIX = "Fix"                     # when the light fixes alone put right what the check found

TITLE_TILE_ICON = "Tile Icon"    # what D02 shows when the selection has no ONE name to show
TITLE_MANAGE_LIBRARIES = "Manage Libraries"

EMPTY_SHARED = {    # ▸ E06 E08 E09, the empty states every section shares, read by `EmptyState.words`
    "nothing-matches": (
        'Nothing matches "%s"',
        "No saved %s has that in its name, tags or category.",
        BTN_CLEAR_SEARCH, "clear_filter_box"),
    "no-favourites": (
        "No favorites yet",
        "Click the favorites button on a tile to favorite it.",
        BTN_SHOW_ALL, "clear_favourites_filter"),
    "unreachable": (
        "Can't find the folder",
        "“%s” is not available at the current location.",
        BTN_LOCATE, "locate_unreadable_folder"),
}

DIALOG_LAYOUT = {    # ▸ every drawn figure: (kind, x, y, w, h, text) per node, per frame ▸p/one-design-document
    "QML D01": {   # the QML Versions window: Select, Delete and Cancel under the list
        "frame": (269, 344),
        "nodes": (
            ("QListWidget", 8, 12, 253, 286, None),
            ("QListWidget ▸ row ▸ 2", 8, 31, 253, 19, None),
            ("QListWidget ▸ row ▸ 4", 8, 69, 253, 19, None),
            ("QListWidget ▸ row ▸ 6", 8, 107, 253, 19, None),
            ("QListWidget ▸ row ▸ 8", 8, 145, 253, 19, None),
            ("QListWidget ▸ row ▸ 10", 8, 183, 253, 19, None),
            ("QListWidget ▸ row ▸ 12", 8, 221, 253, 19, None),
            ("QListWidget ▸ row ▸ 14", 8, 259, 253, 19, None),
            ("QListWidget ▸ row ▸ 16", 8, 297, 253, 19, None),
            ("QListWidget ▸ item ▸ selected", 8, 31, 253, 19, None),
            ("QPushButton", 130, 311, 60, 21, None),
            ("QPushButton", 64, 311, 60, 21, None),
            ("QPushButton", 196, 311, 65, 21, None),
            ("QListWidget ▸ item", 19, 14, 90, 15, "Version 2 with red "),
            ("QListWidget ▸ item ▸ path", 194, 14, 56, 15, "2026-10-23"),
            ("QListWidget ▸ item ▸ path", 194, 33, 56, 15, "2026-10-22"),
            ("QListWidget ▸ item ▸ path", 194, 52, 56, 15, "2026-10-22"),
            ("QListWidget ▸ item", 19, 33, 168, 15, "Johns version more saturated w..."),
            ("QListWidget ▸ item", 19, 52, 116, 15, "Look Development test"),
            ("QPushButton ▸ text", 144, 314, 33, 15, "Delete"),
            ("QPushButton ▸ text", 211, 314, 34, 15, "Cancel"),
            ("QPushButton ▸ text", 79, 314, 31, 15, "Select"),
        ),
    },
    "D02": {   # Settings (Tile Icon)
        "frame": (335, 617),
        "nodes": (
            ("QLineEdit", 71, 12, 256, 22, None),
            ("QLabel", 33, 16, 30, 15, "Name"),
            ("QLineEdit ▸ text", 76, 16, 72, 15, "brushed_steel"),
            ("QComboBox", 71, 43, 255, 22, None),
            ("QLabel", 18, 47, 45, 15, "Category"),
            ("QLineEdit", 71, 74, 255, 22, None),
            ("QLabel", 40, 77, 23, 15, "Tags"),
            ("QComboBox", 71, 105, 255, 22, None),
            ("QLabel", 14, 109, 49, 15, "Import As"),
            ("QLabel", 8, 138, 150, 150, None),
            ("QLabel", 171, 140, 31, 15, "Image"),
            ("QComboBox", 208, 136, 118, 22, None),
            ("QLabel", 202, 196, 55, 15, "Light Icons"),
            ("ToggleSwitch", 171, 196, 23, 15, None),
            ("QToolButton", 171, 221, 35, 28, None),
            ("QLabel", 212, 227, 68, 15, "Custom Color"),
            ("QToolButton", 171, 259, 35, 28, None),
            ("QToolButton", 212, 259, 34, 28, None),
            ("QToolButton", 252, 259, 35, 28, None),
            ("QToolButton", 293, 259, 34, 28, None),
            ("QLineEdit", 8, 297, 319, 22, None),
            ("QLineEdit ▸ text", 14, 301, 35, 15, "Search"),
            ("icon grid ▸ 287 cells (collapsed)", 8, 325, 319, 250, None),
            ("QScrollBar", 311, 330, 16, 240, None),
            ("icon grid ▸ note", 16, 412, 136, 11, "287 icon cells, 34×34 — scrolls"),
            ("QPushButton", 184, 583, 65, 22, None),
            ("QPushButton", 255, 583, 72, 22, None),
            ("QPushButton ▸ text", 202, 586, 29, 15, "Apply"),
            ("QPushButton ▸ text", 274, 586, 34, 15, "Accept"),
        ),
    },
    "P01": {   # Preferences - Library
        "frame": (498, 451),
        "nodes": (
            ("QTabBar", 12, 12, 466, 22, None),
            ("QTabBar::tab ▸ Library (selected)", 12, 12, 64, 22, None),
            ("QTabBar::tab ▸ Library", 26, 16, 36, 15, "Library"),
            ("QTabBar::tab ▸ Render", 91, 16, 36, 15, "Render"),
            ("QTabBar::tab ▸ Show/Hide", 155, 16, 56, 15, "Show/Hide"),
            ("QTabBar::tab ▸ Look", 239, 16, 25, 15, "Look"),
            ("QTabBar::tab ▸ Add-On", 292, 16, 39, 15, "Add-On"),
            ("QTabBar::tab ▸ About", 359, 16, 31, 15, "About"),
            ("QComboBox", 148, 42, 199, 22, None),
            ("QPushButton", 353, 42, 58, 22, None),
            ("QPushButton", 417, 42, 56, 22, None),
            ("QLabel", 104, 46, 36, 15, "Library"),
            ("QComboBox ▸ text", 153, 46, 99, 15, "Library folder name"),
            ("QPushButton ▸ text", 362, 46, 40, 15, "Manage"),
            ("QPushButton ▸ text", 435, 46, 20, 15, "Add"),
            ("QPushButton", 148, 70, 48, 22, None),
            ("QPushButton ▸ text", 155, 74, 35, 15, "Reload"),
            ("QPushButton", 202, 70, 76, 22, None),
            ("QPushButton ▸ text", 209, 74, 63, 15, "Show Folder"),
            ("QLabel", 20, 74, 120, 15, "Format: v1"),
            ("QLabel", 83, 102, 31, 15, "Errors"),
            ("QLabel", 130, 102, 23, 15, "Files"),
            ("QLabel", 170, 102, 17, 15, "Ref"),
            ("QLabel", 25, 124, 52, 15, "Databases"),
            ("CheckLight", 94, 127, 9, 9, None),
            ("QLabel", 108, 124, 6, 15, "0"),
            ("CheckLight", 132, 127, 9, 9, None),
            ("QLabel", 147, 124, 6, 15, "8"),
            ("CheckLight", 171, 127, 9, 9, None),
            ("QLabel", 186, 124, 4, 15, "-"),
            ("QLabel", 207, 124, 172, 15, "Info box maximum info you can ss"),
            ("QPushButton", 398, 121, 75, 22, None),
            ("QPushButton ▸ text", 422, 124, 31, 15, "Check"),
            ("QWidget ▸ group divider", 20, 155, 450, 1, None),
            ("QComboBox", 148, 168, 196, 22, None),
            ("QPushButton", 352, 168, 56, 22, None),
            ("QPushButton", 414, 168, 56, 22, None),
            ("QLabel", 117, 172, 23, 15, "User"),
            ("QComboBox ▸ text", 153, 172, 27, 15, "Plum"),
            ("QPushButton ▸ text", 360, 172, 42, 15, "Rename"),
            ("QPushButton ▸ text", 422, 172, 33, 15, "Delete"),
            ("QWidget ▸ group divider", 21, 202, 450, 1, None),
            ("QLineEdit", 148, 215, 180, 22, None),
            ("QPushButton", 336, 215, 28, 22, None),
            ("QPushButton", 366, 215, 52, 22, None),
            ("QPushButton", 424, 215, 46, 22, None),
            ("QLabel", 83, 219, 57, 15, "Cache Path"),
            ("QLineEdit ▸ text", 153, 219, 35, 15, "<path>"),
            ("QPushButton ▸ text", 346, 219, 9, 15, "..."),
            ("QPushButton ▸ text", 374, 219, 37, 15, "Default"),
            ("QPushButton ▸ text", 432, 219, 33, 15, "Delete"),
            ("QWidget ▸ group divider", 20, 249, 450, 1, None),
            ("ToggleSwitch", 148, 262, 23, 15, None),
            ("ToggleSwitch ▸ text", 179, 262, 43, 15, "Versions"),
            ("QLabel", 20, 415, 301, 15, "Apply/Accept will upgrade your library to v3"),
            ("QPushButton", 327, 412, 65, 22, None),
            ("QPushButton", 398, 412, 72, 22, None),
            ("QPushButton ▸ text", 345, 415, 29, 15, "Apply"),
            ("QPushButton ▸ text", 417, 415, 34, 15, "Accept"),
        ),
    },
    "P02": {   # Preferences - Render
        "frame": (498, 451),
        "nodes": (
            ("QTabBar", 12, 12, 466, 22, None),
            ("QTabBar::tab ▸ Render (selected)", 76, 12, 65, 22, None),
            ("QTabBar::tab ▸ Library", 26, 16, 36, 15, "Library"),
            ("QTabBar::tab ▸ Render", 91, 16, 36, 15, "Render"),
            ("QTabBar::tab ▸ Show/Hide", 155, 16, 56, 15, "Show/Hide"),
            ("QTabBar::tab ▸ Look", 239, 16, 25, 15, "Look"),
            ("QTabBar::tab ▸ Add-On", 292, 16, 39, 15, "Add-On"),
            ("QTabBar::tab ▸ About", 359, 16, 31, 15, "About"),
            ("QSpinBox", 148, 42, 64, 24, None),
            ("QLineEdit", 149, 43, 62, 22, None),
            ("ClickSlider", 220, 43, 250, 22, None),
            ("QLabel", 83, 47, 57, 15, "RenderSize"),
            ("QSpinBox ▸ text", 153, 47, 18, 15, "256"),
            ("QLineEdit ▸ text", 154, 47, 18, 15, "256"),
            ("QSpinBox", 148, 72, 64, 24, None),
            ("QLineEdit", 149, 73, 62, 22, None),
            ("ClickSlider", 220, 73, 250, 22, None),
            ("QLabel", 46, 77, 94, 15, "Samples (Redshift)"),
            ("QSpinBox ▸ text", 153, 77, 18, 15, "256"),
            ("QLineEdit ▸ text", 154, 77, 18, 15, "256"),
            ("QSpinBox", 148, 102, 64, 24, None),
            ("QLineEdit", 149, 103, 62, 22, None),
            ("ClickSlider", 220, 103, 250, 22, None),
            ("QLabel", 54, 107, 86, 15, "Samples (Karma)"),
            ("QSpinBox ▸ text", 153, 107, 6, 15, "9"),
            ("QLineEdit ▸ text", 154, 107, 6, 15, "9"),
            ("QSpinBox", 148, 132, 64, 24, None),
            ("QLineEdit", 149, 133, 62, 22, None),
            ("ClickSlider", 220, 133, 250, 22, None),
            ("QLabel", 51, 137, 89, 15, "Samples (Octane)"),
            ("QSpinBox ▸ text", 153, 137, 18, 15, "256"),
            ("QLineEdit ▸ text", 154, 137, 18, 15, "256"),
            ("QSpinBox", 148, 162, 64, 24, None),
            ("QLineEdit", 149, 163, 62, 22, None),
            ("ClickSlider", 220, 163, 250, 22, None),
            ("QLabel", 59, 167, 81, 15, "RAM Cache (MB)"),
            ("QSpinBox ▸ text", 153, 167, 18, 15, "256"),
            ("QLineEdit ▸ text", 154, 167, 18, 15, "256"),
            ("QComboBox", 148, 192, 165, 22, None),
            ("QLabel", 46, 196, 94, 15, "Geometry Shading"),
            ("QComboBox ▸ text", 153, 196, 93, 15, "Hidden Line Ghost"),
            ("QComboBox", 148, 220, 165, 22, None),
            ("QLabel", 27, 224, 113, 15, "Geometry Background"),
            ("QComboBox ▸ text", 153, 224, 28, 15, "Black"),
            ("ToggleSwitch", 148, 250, 23, 15, None),
            ("ToggleSwitch ▸ text", 179,250, 132, 15, "Render Thumbs on Import"),
            ("QWidget ▸ group divider", 20, 281, 450, 1, None),
            ("QSpinBox", 148, 294, 64, 24, None),
            ("QLineEdit", 149, 295, 62, 22, None),
            ("ClickSlider", 220, 295, 250, 22, None),
            ("QLabel", 40, 299, 100, 15, "Conversion Threads"),
            ("QSpinBox ▸ text", 153, 299, 6, 15, "4"),
            ("QLineEdit ▸ text", 154, 299, 6, 15, "4"),
            ("QWidget ▸ group divider", 20, 332, 450, 1, None),
            ("QComboBox", 148, 345, 72, 22, None),
            ("QLabel", 32, 349, 108, 15, "Download Resolution"),
            ("QComboBox ▸ text", 153, 349, 12, 15, "2k"),
            ("QSpinBox", 148, 373, 64, 24, None),
            ("QLineEdit", 149, 374, 62, 22, None),
            ("ClickSlider", 220, 374, 250, 22, None),
            ("QLabel", 44, 378, 96, 15, "Parallel Downloads"),
            ("QSpinBox ▸ text", 153, 378, 6, 15, "8"),
            ("QLineEdit ▸ text", 154, 378, 6, 15, "8"),
        ),
    },
    "P03a": {   # Preferences - Show/Hide ▸ Renderer
        "frame": (498, 451),
        "nodes": (
            ("QTabBar", 12, 12, 466, 22, None),
            ("QTabBar::tab ▸ Show/Hide (selected)", 141, 12, 84, 22, None),
            ("QTabBar::tab ▸ Library", 26, 16, 36, 15, "Library"),
            ("QTabBar::tab ▸ Render", 91, 16, 36, 15, "Render"),
            ("QTabBar::tab ▸ Show/Hide", 155, 16, 56, 15, "Show/Hide"),
            ("QTabBar::tab ▸ Look", 239, 16, 25, 15, "Look"),
            ("QTabBar::tab ▸ Add-On", 292, 16, 39, 15, "Add-On"),
            ("QTabBar::tab ▸ About", 359, 16, 31, 15, "About"),
            ("QTabBar", 12, 44, 129, 22, None),
            ("QTabBar::tab ▸ Renderer (selected)", 12, 44, 71, 22, None),
            ("QTabBar::tab ▸ Renderer", 26, 48, 46, 15, "Renderer"),
            ("QTabBar::tab ▸ Sections", 91, 48, 43, 15, "Sections"),
            ("ToggleSwitch", 148, 76, 23, 15, None),
            ("ToggleSwitch ▸ text", 179, 76, 47, 15, "MaterialX"),
            ("ToggleSwitch", 148, 101, 23, 15, None),
            ("ToggleSwitch ▸ text", 179, 101, 41, 15, "Redshift"),
            ("ToggleSwitch", 148, 126, 23, 15, None),
            ("ToggleSwitch ▸ text", 179, 126, 36, 15, "Octane"),
            ("Line 1", 12, 67, 474, 0, None),
            ("Line 2", 486, 66, 0, 373, None),
        ),
    },
    "P03b": {   # Preferences - Show/Hide ▸ Sections
        "frame": (498, 451),
        "nodes": (
            ("QTabBar", 12, 12, 466, 22, None),
            ("QTabBar::tab ▸ Show/Hide (selected)", 141, 12, 84, 22, None),
            ("QTabBar::tab ▸ Library", 26, 16, 36, 15, "Library"),
            ("QTabBar::tab ▸ Render", 91, 16, 36, 15, "Render"),
            ("QTabBar::tab ▸ Show/Hide", 155, 16, 56, 15, "Show/Hide"),
            ("QTabBar::tab ▸ Look", 239, 16, 25, 15, "Look"),
            ("QTabBar::tab ▸ Add-On", 292, 16, 39, 15, "Add-On"),
            ("QTabBar::tab ▸ About", 359, 16, 31, 15, "About"),
            ("QTabBar", 12, 44, 129, 22, None),
            ("QTabBar::tab ▸ Sections (selected)", 81, 44, 60, 22, None),
            ("QTabBar::tab ▸ Renderer", 26, 48, 46, 15, "Renderer"),
            ("QTabBar::tab ▸ Sections", 91, 48, 43, 15, "Sections"),
            ("ToggleSwitch", 148, 76, 23, 15, None),
            ("ToggleSwitch ▸ text", 179, 76, 41, 15, "Material"),
            ("ToggleSwitch", 148, 101, 23, 15, None),
            ("ToggleSwitch ▸ text", 179, 101, 28, 15, "Color"),
            ("ToggleSwitch", 148, 126, 23, 15, None),
            ("ToggleSwitch ▸ text", 179, 126, 27, 15, "Node"),
            ("ToggleSwitch", 148, 151, 23, 15, None),
            ("ToggleSwitch ▸ text", 179, 151, 26, 15, "Code"),
            ("ToggleSwitch", 148, 176, 23, 15, None),
            ("ToggleSwitch ▸ text", 179, 176, 18, 15, "File"),
            ("Line 1", 12, 67, 474, 0, None),
            ("Line 2", 486, 66, 0, 373, None),
        ),
    },
    "P04": {   # Preferences - Look
        "frame": (498, 451),
        "nodes": (
            ("QTabBar", 12, 12, 466, 22, None),
            ("QTabBar::tab ▸ Look (selected)", 225, 12, 53, 22, None),
            ("QTabBar::tab ▸ Library", 26, 16, 36, 15, "Library"),
            ("QTabBar::tab ▸ Render", 91, 16, 36, 15, "Render"),
            ("QTabBar::tab ▸ Show/Hide", 155, 16, 56, 15, "Show/Hide"),
            ("QTabBar::tab ▸ Look", 239, 16, 25, 15, "Look"),
            ("QTabBar::tab ▸ Add-On", 292, 16, 39, 15, "Add-On"),
            ("QTabBar::tab ▸ About", 359, 16, 31, 15, "About"),
            ("ToggleSwitch", 148, 44, 23, 15, None),
            ("ToggleSwitch ▸ text", 179,44, 137, 15, "Show Counts on Categories"),
            ("ToggleSwitch", 148, 69, 23, 15, None),
            ("ToggleSwitch ▸ text", 179,69, 114, 15, "Hide Empty Categories"),
            ("ToggleSwitch", 148, 94, 23, 15, None),
            ("ToggleSwitch ▸ text", 179,94, 46, 15, "Step Size"),
            ("ToggleSwitch", 148, 119, 23, 15, None),
            ("ToggleSwitch ▸ text", 179, 119, 83, 15, "Render RAT Files"),
            ("ToggleSwitch", 148, 144, 23, 15, None),
            ("ToggleSwitch ▸ text", 179, 144, 86, 15, "System File Icons"),
            ("QComboBox", 148, 167, 105, 22, None),
            ("QLabel", 69, 171, 71, 15, "Write Paths As"),
            ("QComboBox ▸ text", 153, 171, 37, 15, "$HOME"),
            ("QComboBox", 148, 195, 145, 22, None),
            ("QLabel", 74, 199, 66, 15, "Tile Icon Line"),
            ("QComboBox ▸ text", 153, 199, 23, 15, "Thin"),
            ("QSpinBox", 148, 223, 64, 24, None),
            ("QLineEdit", 149, 224, 62, 22, None),
            ("ClickSlider", 220, 224, 250, 22, None),
            ("QLabel", 57, 228, 83, 15, "Scroll Speed (%)"),
            ("QSpinBox ▸ text", 153, 228, 12, 15, "75"),
            ("QLineEdit ▸ text", 154, 228, 12, 15, "75"),
        ),
    },
    "P05": {   # Preferences - Add-On: drawn 885 tall in FIGMA ONLY
        "frame": (498, 885),
        "nodes": (
            ("QTabBar", 12, 12, 466, 22, None),
            ("QTabBar::tab ▸ Add-On (selected)", 278, 12, 67, 22, None),
            ("QTabBar::tab ▸ Library", 26, 16, 36, 15, "Library"),
            ("QTabBar::tab ▸ Render", 84, 16, 36, 15, "Render"),
            ("QTabBar::tab ▸ Show/Hide", 155, 16, 56, 15, "Show/Hide"),
            ("QTabBar::tab ▸ Look", 239, 16, 25, 15, "Look"),
            ("QTabBar::tab ▸ Add-On", 292, 16, 39, 15, "Add-On"),
            ("QTabBar::tab ▸ About", 359, 16, 31, 15, "About"),
            ("QTextBrowser", 20, 38, 446, 801, None),
            ("QScrollBar", 466, 38, 16, 801, None),    # right of the list, not over it
            ("add-on picture", 20, 38, 54, 54, None),
            ("ToggleSwitch", 118, 57, 23, 15, None),
            ("ToggleSwitch ▸ text", 149, 57, 79, 15, None),
            ("add-on version", 20, 94, 63, 15, None),
            ("add-on author", 20, 109, 87, 15, None),
            ("add-on short description", 280, 38, 165, 94, None),
            ("QWidget ▸ group divider", 20, 139, 434, 1, None),
            ("add-on picture", 20, 147, 54, 54, None),
            ("ToggleSwitch", 118, 167, 23, 15, None),
            ("ToggleSwitch ▸ text", 149, 167, 103, 15, None),
            ("add-on version", 20, 203, 63, 15, None),
            ("add-on author", 20, 218, 87, 15, None),
            ("add-on short description", 280, 147, 165, 86, None),
            ("QPushButton", 118, 849, 108, 22, None),
            ("QPushButton ▸ text", 126, 853, 92, 15, "Check for Updates"),
            ("QLabel", 239, 853, 231, 15, None),
        ),
    },
    "P06": {   # Preferences - About
        "frame": (498, 451),
        "nodes": (
            ("QTabBar", 12, 12, 466, 22, None),
            ("QTabBar::tab ▸ About (selected)", 345, 12, 59, 22, None),
            ("QTabBar::tab ▸ Library", 26, 16, 36, 15, "Library"),
            ("QTabBar::tab ▸ Render", 91, 16, 36, 15, "Render"),
            ("QTabBar::tab ▸ Show/Hide", 155, 16, 56, 15, "Show/Hide"),
            ("QTabBar::tab ▸ Look", 239, 16, 25, 15, "Look"),
            ("QTabBar::tab ▸ Add-On", 292, 16, 39, 15, "Add-On"),
            ("QTabBar::tab ▸ About", 359, 16, 31, 15, "About"),
            ("QTextBrowser", 20, 42, 450, 227, None),
            ("QScrollBar", 454, 42, 16, 227, None),
            ("QLabel", 148, 274, 322, 15, "Amaze v x.x.x is available. The library will be updated to v x"),
            ("QPushButton", 148, 295, 108, 22, None),
            ("QPushButton", 264, 295, 90, 22, None),
            ("QPushButton ▸ text", 156, 299, 92, 15, "Check for Updates"),
            ("QPushButton ▸ text", 272, 299, 74, 15, "Report a Bug..."),
            ("QPushButton", 362, 295, 108, 22, None),
            ("QPushButton ▸ text", 374, 299, 84, 15, "Convert pre-1.40"),
            ("QPushButton", 260, 323, 64, 22, None),
            ("QPushButton", 332, 323, 70, 22, None),
            ("QPushButton", 408, 323, 62, 22, None),
            ("ToggleSwitch", 148, 326, 23, 15, None),
            ("ToggleSwitch ▸ text", 179, 326, 63, 15, "Debug Mode"),
            ("QPushButton ▸ text", 268, 327, 48, 15, "Open Log"),
            ("QPushButton ▸ text", 340, 327, 54, 15, "Save Log..."),
            ("QPushButton ▸ text", 416, 327, 47, 15, "Clear Log"),
            ("QWidget ▸ group divider", 20, 359, 450, 1, None),
            ("ToggleSwitch", 148, 374, 23, 15, None),
            ("ToggleSwitch ▸ text", 179, 374, 107, 15, "Add-On beta versions"),
        ),
    },
    "D09": {   # Save to Amaze - the Section row picks the section saved to
        "frame": (293, 185),
        "nodes": (
            ("QComboBox", 67, 14, 218, 22, None),
            ("QLabel", 22, 18, 38, 15, "Section"),
            ("QComboBox ▸ text", 72, 18, 41, 15, "Material"),
            ("QLineEdit", 67, 40, 218, 22, None),
            ("QLabel", 30, 44, 30, 15, "Name"),
            ("QLineEdit ▸ text", 72, 44, 33, 15, "rocks1"),
            ("QComboBox", 67, 66, 218, 22, None),
            ("QLabel", 15, 69.5, 45, 15, "Category"),
            ("QComboBox ▸ text", 72, 69.5, 28, 15, "Metal"),
            ("QComboBox", 67, 92, 218, 22, None),
            ("QLabel", 11, 96, 49, 15, "Language"),
            ("QComboBox ▸ text", 72, 96, 19, 15, "VEX"),
            ("QLineEdit", 67, 118, 218, 22, None),
            ("QLabel", 37, 121.5, 23, 15, "Tags"),
            ("QPushButton", 179, 151, 35, 22, None),
            ("QPushButton", 220, 151, 65, 22, None),
            ("QPushButton ▸ text", 189, 154, 15, 15, "OK"),
            ("QPushButton ▸ text", 236, 154, 34, 15, "Cancel"),
        ),
    },
    "D11": {   # Code snippet - New Snippet and Edit; a node's code saves through D09
        "frame": (638, 516),
        "nodes": (
            ("header band", 0, 0, 638, 22, None),
            ("header band ▸ tab", 0, 0, 128, 22, None),
            ("header band ▸ tab", 129, 0, 128, 22, None),    # drawn selected
            ("QLabel", 13, 3, 93, 15, "[name of Version] "),
            ("QLabel", 142, 3, 93, 15, "[name of Version] "),
            ("icon ▸ close ▸ icon_tab_close.svg", 106, 0, 22, 22, None),
            ("icon ▸ close ▸ icon_tab_close.svg", 235, 0, 22, 22, None),
            ("icon ▸ add ▸ icon_version_add.svg", 257, 0, 22, 22, None),
            ("QLineEdit", 70, 36, 245, 22, None),
            ("QComboBox", 385, 36, 245, 22, None),
            ("QLabel", 33, 36.5, 30, 15, "Name"),
            ("QLineEdit ▸ text", 75, 36.5, 33, 15, "helper"),
            ("QLabel", 333, 39.5, 45, 15, "Category"),
            ("QComboBox ▸ text", 390, 40, 28, 15, "Metal"),
            ("QComboBox", 70, 67, 245, 22, None),
            ("QLineEdit", 385, 67, 245, 22, None),
            ("QLabel", 14, 70.5, 49, 15, "Language"),
            ("QComboBox ▸ text", 75, 70.5, 19, 15, "VEX"),
            ("QLabel", 355, 70.5, 23, 15, "Tags"),
            ("CodeEditor", 8, 109, 622, 364, None),
            ("CodeEditor ▸ line numbers", 11, 109, 22, 363, "1\n2\n3\n4\n5\n6"),
            ("CodeEditor ▸ text", 33, 109, 548, 253,
             "// Facing ratio toward the camera\n"
             "vector camP = point(1, \"P\", 0);            // 2nd input: a single cam point,\n"
             "if (@numpt < 0) camP = getbbox_center(0);  // or wire nothing and edit here\n"
             "vector toCam = normalize(camP - @P);\n"
             "f@facing = fit(abs(dot(normalize(@N), toCam)), 0, 1, 0, 1);\n"
             "@Cd = f@facing;"),
            ("CodeEditor ▸ current line", 14, 129, 610, 16, None),
            ("QPushButton", 494, 482, 65, 22, None),
            ("QPushButton", 565, 482, 65, 22, None),
            ("QPushButton ▸ text", 512, 485, 29, 15, "Apply"),
            ("QPushButton ▸ text", 581, 485, 34, 15, "Cancel"),
        ),
    },
    "D13": {   # Name Input
        "frame": (293, 81),
        "nodes": (
            ("QLineEdit", 57, 14, 228, 22, None),
            ("QLabel", 20, 17.5, 30, 15, "Name"),
            ("QLineEdit ▸ text", 62, 17.5, 30, 15, "Warm"),
            ("QPushButton", 179, 47, 35, 22, None),
            ("QPushButton", 220, 47, 65, 22, None),
            ("QPushButton ▸ text", 189, 50, 15, 15, "OK"),
            ("QPushButton ▸ text", 236, 50, 34, 15, "Cancel"),
        ),
    },
    "D15": {   # Manage Libraries - the Library list, opened from Preferences ▸ Library
        "frame": (420, 227),
        "nodes": (
            ("QListWidget", 8, 12, 404, 171, None),
            ("QListWidget ▸ row ▸ 2", 8, 31, 404, 19, None),
            ("QListWidget ▸ row ▸ 4", 8, 69, 404, 19, None),
            ("QListWidget ▸ row ▸ 6", 8, 107, 404, 19, None),
            ("QListWidget ▸ row ▸ 8", 8, 145, 404, 19, None),
            ("QListWidget ▸ item ▸ selected", 8, 31, 404, 19, None),
            ("QListWidget ▸ item", 19, 14, 71, 15, "Studio Library"),
            ("QListWidget ▸ item ▸ path", 130, 14, 158, 15, "/Volumes/Server/Amaze/Studio"),
            ("QListWidget ▸ item", 19, 33, 69, 15, "Client Archive"),
            ("QListWidget ▸ item ▸ path", 130, 33, 170, 15, "/Volumes/Projects/Archive/Amaze"),
            ("QListWidget ▸ item", 19, 52, 95, 15, "Look Development"),
            ("QListWidget ▸ item ▸ path", 130, 52, 91, 15, "~/Amaze/LookDev"),
            ("QListWidget ▸ item", 19, 71, 56, 15, "Old Library"),
            ("QListWidget ▸ item ▸ path", 130, 71, 148, 15, "/Volumes/Backup/Amaze/Old"),
            ("QListWidget ▸ item ▸ not connected", 327, 71, 72, 15, "not connected"),
            ("QPushButton", 237, 193, 104, 22, None),
            ("QPushButton", 347, 193, 65, 22, None),
            ("QPushButton ▸ text", 363, 196, 34, 15, "Cancel"),
            ("QPushButton ▸ text", 245, 197, 88, 15, "Remove from List"),
        ),
    },
    "T01": {   # the grid tile, drawn at TILE_DRAWN_SIZE - its spacing is what the delegate paints
        "frame": (138, 177),
        "nodes": (
            ("tile card", 4, 4, 130, 173, None),
            ("thumbnail", 4, 4, 130, 130, None),
            ("tile name", 9, 139, 74, 15, "brushed_steel"),
            ("tile subtitle", 9, 157, 49, 15, "MaterialX"),
        ),
    },
    "T20": {   # the button badges at rest, each in its corner: favourite, comment, versions, Run
        "frame": (138, 177),
        "nodes": (
            ("tile card", 4, 4, 130, 173, None),
            ("thumbnail", 4, 4, 130, 130, None),
            ("tile name", 9, 139, 38, 15, "Badges"),
            ("tile subtitle", 9, 157, 20, 15, "rest"),
            ("badge favourite (top-right) ▸ badge_favourite_off", 110, 6, 22, 22, None),
            ("badge comment (lower-right) ▸ badge_comment", 6, 6, 22, 22, None),
            ("badge versions (lower-left) ▸ badge_versions", 6, 110, 22, 22, None),
            ("badge execute (lower-right) ▸ badge_execute", 110, 110, 22, 22, None),
            ("category strip (example colour)", 4, 134, 130, 4, None),
        ),
    },
    "QML T08": {   # the QML tile's frames from here. A scene, open: its picture light, the spiral cut out
        "frame": (138, 177),
        "nodes": (
            ("tile card", 4, 4, 130, 173, None),
            ("CheckCircle", 113, 155, 16, 16, None),
            ("face ▸ icon_hip_open.svg", 4, 4, 130, 130, None),
            ("tile name", 9, 139, 47, 15, "shot_010"),
            ("tile subtitle", 9, 157, 18, 15, "HIP"),
        ),
    },
    "QML T08b": {   # the same tile, the scene not open: the check circle and the picture dark
        "frame": (138, 177),
        "nodes": (
            ("tile card", 4, 4, 130, 173, None),
            ("CheckCircle", 113, 155, 16, 16, None),
            ("thumbnail", 4, 4, 130, 130, None),
            ("face ▸ icon_hip.svg", 4, 4, 130, 130, None),
            ("tile name", 9, 139, 47, 15, "shot_010"),
            ("tile subtitle", 9, 157, 18, 15, "HIP"),
        ),
    },
    "QML T05": {   # a Python snippet at rest: the running mark in dark grey (layer named CheckCircle)
        "frame": (138, 177),
        "nodes": (
            ("tile card", 4, 4, 130, 173, None),
            ("thumbnail", 4, 4, 130, 130, None),
            ("face ▸ face_code.svg", 4, 4, 130, 130, None),
            ("tile name", 9, 139, 52, 15, "Mtxl to RS"),
            ("tile subtitle", 9, 157, 37, 15, "Python"),
            ("CheckCircle", 113, 155, 16, 16, None),
        ),
    },
    "QML T05B": {   # the same snippet while it runs: the running mark in green, the code under the pointer
        "frame": (138, 177),
        "nodes": (
            ("tile card", 4, 4, 130, 173, None),
            ("thumbnail", 4, 4, 130, 130, None),
            ("bg", 4, 4, 130, 130, None),
            ("tile name", 9, 139, 52, 15, "Mtxl to RS"),
            ("tile subtitle", 9, 157, 37, 15, "Python"),
            ("code preview ▸ Amaze's painter, text at 50%", 4, 4, 130, 130, None),
            ("CheckCircle", 113, 155, 16, 16, None),
        ),
    },
    "QML T20": {   # the buttons on the picture at rest: Favorite in its corner, Run in the middle
        "frame": (138, 177),
        "nodes": (
            ("tile card", 4, 4, 130, 173, None),
            ("thumbnail", 4, 4, 130, 130, None),
            ("badge favourite (top-right) ▸ badge_favourite", 95, 4, 39, 36, None),
            ("tile name", 9, 139, 38, 15, "Badges"),
            ("tile subtitle", 9, 157, 20, 15, "rest"),
            ("badge execute (lower-right) ▸ badge_execute", 43, 42, 52, 52, None),
            ("category strip (example colour)", 4, 134, 130, 4, None),
            ("CheckCircle", 113, 155, 16, 16, None),
        ),
    },
    "QML T23": {   # a favourite, and the versions and comment marks left of the renderer icon
        "frame": (138, 177),
        "nodes": (
            ("tile card", 4, 4, 130, 173, None),
            ("renderer_materialx.svg", 111, 161, 17, 10, None),
            ("thumbnail", 4, 4, 130, 130, None),
            ("tile name", 9, 139, 38, 15, "Badges"),
            ("tile subtitle", 9, 157, 14, 15, "on"),
            ("message-circle", 92, 160, 11, 11, None),
            ("badge favourite (top-right) ▸ badge_favourite", 95, 4, 39, 36, None),
            ("Stack", 73, 160, 11, 11, None),
        ),
    },
    "QML T24": {   # the MaterialX icon at the subtitle's right end
        "frame": (138, 177),
        "nodes": (
            ("tile card", 4, 4, 130, 173, None),
            ("thumbnail", 4, 4, 130, 130, None),
            ("tile name", 9, 139, 120, 15, "Badges, long name te..."),
            ("tile subtitle", 9, 157, 49, 15, "MaterialX"),
            ("renderer_materialx.svg", 111, 161, 17, 10, None),
        ),
    },
    "QML T25": {   # the Redshift icon
        "frame": (138, 177),
        "nodes": (
            ("tile card", 4, 4, 130, 173, None),
            ("thumbnail", 4, 4, 130, 130, None),
            ("tile name", 9, 139, 120, 15, "Badges, long name te..."),
            ("tile subtitle", 9, 157, 43, 15, "Redshift"),
            ("icon ▸ filter_redshift.svg", 117, 159, 11, 12, None),
        ),
    },
    "QML T26": {   # the Octane icon
        "frame": (138, 177),
        "nodes": (
            ("tile card", 4, 4, 130, 173, None),
            ("thumbnail", 4, 4, 130, 130, None),
            ("tile name", 9, 139, 120, 15, "Badges, long name te..."),
            ("tile subtitle", 9, 157, 37, 15, "Octane"),
            ("renderer icon ▸ renderer_octane", 118, 160, 10, 11, None),
        ),
    },
    "L01": {   # the list table from the live panel - its header, widths and ticks are read
        "frame": (1542, 96),
        "nodes": (
            ("column ▸ name", 0, 0, 176, 20, None),
            ("divider ▸ name", 175, 0, 2, 20, None),
            ("heading ▸ name", 5, 2.5, 30, 15, "Name"),
            ("sort arrow ▸ name (Qt's own, traced)", 155, 2, 16, 16, None),
            ("column ▸ type", 176, 0, 59, 20, None),
            ("divider ▸ type", 234, 0, 2, 20, None),
            ("heading ▸ type", 181, 2.5, 25, 15, "Type"),
            ("column ▸ category", 235, 0, 76, 20, None),
            ("divider ▸ category", 310, 0, 2, 20, None),
            ("heading ▸ category", 240, 2.5, 45, 15, "Category"),
            ("column ▸ favorite", 311, 0, 69, 20, None),
            ("divider ▸ favorite", 379, 0, 2, 20, None),
            ("heading ▸ favorite", 316, 2.5, 41, 15, "Favorite"),
            ("column ▸ version", 380, 0, 66, 20, None),
            ("divider ▸ version", 445, 0, 2, 20, None),
            ("heading ▸ version", 385, 2.5, 38, 15, "Version"),
            ("column ▸ open", 446, 0, 54, 20, None),
            ("divider ▸ open", 499, 0, 2, 20, None),
            ("heading ▸ open", 451, 2.5, 28, 15, "Open"),
            ("column ▸ comments", 500, 0, 85, 20, None),
            ("divider ▸ comments", 584, 0, 2, 20, None),
            ("heading ▸ comments", 505, 2.5, 55, 15, "Comments"),
            ("column ▸ tags", 585, 0, 300, 20, None),
            ("divider ▸ tags", 884, 0, 2, 20, None),
            ("heading ▸ tags", 590, 2.5, 23, 15, "Tags"),
            ("column ▸ license", 885, 0, 287, 20, None),
            ("divider ▸ license", 1171, 0, 2, 20, None),
            ("heading ▸ license", 890, 2.5, 38, 15, "License"),
            ("column ▸ date", 1172, 0, 130, 20, None),
            ("divider ▸ date", 1301, 0, 2, 20, None),
            ("heading ▸ date", 1177, 2.5, 24, 15, "Date"),
            ("column ▸ id", 1302, 0, 240, 20, None),
            ("divider ▸ id", 1541, 0, 2, 20, None),
            ("heading ▸ id", 1307, 2.5, 11, 15, "ID"),
            ("row ▸ plain", 0, 20, 1542, 19, None),
            ("cell ▸ name", 5, 22, 72, 15, "brushed_steel"),
            ("cell ▸ type", 181, 22, 48, 15, "USD Re…"),
            ("cell ▸ category", 240, 22, 28, 15, "Metal"),
            ("cell ▸ version", 385, 22, 46, 15, "Version 2"),
            ("cell ▸ tags", 590, 22, 55, 15, "steel, worn"),
            ("cell ▸ license", 890, 22, 20, 15, "CC0"),
            ("cell ▸ date", 1177, 22, 100, 15, "2026-09-04 01:51:48"),
            ("cell ▸ id", 1307, 22, 188, 15, "8f3c2a71d4e94b0c9a6e1f5b2d7c3e90"),
            ("tick box ▸ favorite", 316, 20, 12, 19, None),
            ("tick box ▸ comments", 505, 20, 12, 19, None),
            ("row ▸ plain", 0, 39, 1542, 19, None),
            ("cell ▸ name", 5, 41, 58, 15, "oak_planks"),
            ("cell ▸ type", 181, 41, 48, 15, "USD Re…"),
            ("cell ▸ category", 240, 41, 30, 15, "Wood"),
            ("cell ▸ date", 1177, 41, 100, 15, "2026-08-21 14:02:10"),
            ("cell ▸ id", 1307, 41, 189, 15, "1b7e9d0c3a5f4e2b8c6d9a0f7e3b5c1d"),
            ("row ▸ selected", 0, 58, 1542, 19, None),
            ("cell ▸ name", 5, 60, 33, 15, "rocks1"),
            ("cell ▸ type", 181, 60, 48, 15, "USD Re…"),
            ("cell ▸ category", 240, 60, 30, 15, "Stone"),
            ("cell ▸ tags", 590, 60, 64, 15, "rock, ground"),
            ("cell ▸ license", 890, 60, 94, 15, "MIT Public Domain"),
            ("cell ▸ date", 1177, 60, 100, 15, "2026-10-12 22:41:05"),
            ("cell ▸ id", 1307, 60, 189, 15, "c4d2e8f1a9b3470d8e6f2a5c1b9d7e30"),
            ("tick box ▸ favorite", 316, 58, 12, 19, None),
            ("tick box ▸ open", 451, 58, 12, 19, None),
            ("row ▸ plain", 0, 77, 1542, 19, None),
            ("cell ▸ name", 5, 79, 53, 15, "red_velvet"),
            ("cell ▸ type", 181, 79, 48, 15, "USD Re…"),
            ("cell ▸ category", 240, 79, 31, 15, "Fabric"),
            ("cell ▸ date", 1177, 79, 100, 15, "2026-07-30 09:15:33"),
            ("cell ▸ id", 1307, 79, 188, 15, "e5a1c7b3d9f2468a0c4e8b2d6f1a3c57"),
            ("tick box ▸ comments", 505, 77, 12, 19, None),
        ),
    },
    "B01": {   # the toolbar, the QML frame (list mode, at rest) - its height, edges, gaps and sizes are read
        "frame": (840, 30),
        "nodes": (
            ("bottom border", 0, 29, 840, 1, None),
            ("button ▸ btn_categories", 2, 3, 24, 24, None),
            ("button ▸ btn_menu_view", 28, 3, 24, 24, None),
            ("button ▸ btn_menu_filter", 54, 3, 24, 24, None),
            ("button ▸ btn_online", 80, 3, 24, 24, None),
            ("button ▸ cb_favsonly", 106, 3, 24, 24, None),
            ("buttons list-grid ▸ cb_viewmode", 132, 3, 50, 24, None),    # Houdini's button strip
            ("segment 1 ▸ cb_viewmode", 132, 3, 24, 24, None),
            ("segment 3 ▸ cb_viewmode", 158, 3, 24, 24, None),
            ("slider ▸ click_slider (disabled)", 249, 3, 200, 23, None),
            ("groove ▸ click_slider", 249, 13, 200, 3, None),
            ("handle ▸ click_slider", 249, 9, 11, 11, None),
            ("snap mark ▸ click_slider", 280, 13, 3, 3, None),    # one at every inner step, 27 apart
            ("snap mark ▸ click_slider", 307, 13, 3, 3, None),
            ("snap mark ▸ click_slider", 334, 13, 3, 3, None),
            ("snap mark ▸ click_slider", 361, 13, 3, 3, None),
            ("snap mark ▸ click_slider", 388, 13, 3, 3, None),
            ("snap mark ▸ click_slider", 415, 13, 3, 3, None),
            ("label ▸ filter_label", 469, 0, 40, 30, None),
            ("text ▸ filter_label", 471, 7, 35, 15, "Search"),
            ("field ▸ line_filter", 521, 5, 200, 20, None),
            ("button ▸ btn_prefs", 790, 3, 24, 24, None),
            ("button ▸ btn_side_pane", 814, 3, 24, 24, None),
            ("icon ▸ btn_categories ▸ icon_categories.svg", 6, 7, 16, 16, None),
            ("icon ▸ btn_menu_view ▸ icon_renderer.svg", 31, 6, 18, 18, None),
            ("icon ▸ btn_menu_filter ▸ icon_view.svg", 57, 6, 18, 18, None),
            ("icon ▸ btn_online ▸ icon_online.svg", 84, 8, 16, 16, None),    # the 14 x 12 layer's ink
            ("icon ▸ cb_favsonly ▸ favourite_on.svg", 110.5, 7, 15, 15, None),
            ("icon ▸ cb_viewmode ▸ list.svg", 136, 7, 16, 16, None),
            ("icon ▸ cb_viewmode ▸ grid.svg", 162, 7, 16, 16, None),
            ("icon ▸ line_filter ▸ icon_search.svg", 525, 8, 13, 13, None),
            ("icon ▸ btn_prefs ▸ icon_library.svg", 793, 6, 18, 18, None),
            ("icon ▸ btn_side_pane ▸ icon_categories.svg", 818, 7, 16, 16, None),    # turned round
        ),
    },
    "S01": {   # the section tab strip - its height and tab icons are read
        "frame": (840, 29),
        "nodes": (
            ("tray", 3, 5, 304, 23, None),
            ("chip ▸ material", 6, 8, 72, 17, None),
            ("chip ▸ gradient", 78, 8, 61, 17, None),
            ("chip ▸ cop", 139, 8, 60, 17, None),
            ("chip ▸ code", 199, 8, 59, 17, None),
            ("chip ▸ file", 258, 8, 46, 17, None),
            ("text box ▸ material", 29, 9, 41, 15, None),
            ("text box ▸ gradient", 103, 9, 28, 15, None),
            ("text box ▸ cop", 164, 9, 27, 15, None),
            ("text box ▸ code", 224, 9, 26, 15, None),
            ("text box ▸ file", 278, 9, 18, 15, None),
            ("Line 3", 0, 28.5, 840, 0, None),
            ("label ▸ file", 278, 9, 18, 15, "File"),
            ("icon ▸ file ▸ tab_file.svg", 266, 10, 10, 12, None),
            ("label ▸ material", 29, 9, 41, 15, "Material"),
            ("icon ▸ material ▸ tab_material.svg", 14, 10, 13, 13, None),
            ("label ▸ code", 224, 9, 26, 15, "Code"),
            ("icon ▸ code ▸ tab_code.svg", 207, 10, 15, 13, None),
            ("label ▸ gradient", 103, 9, 28, 15, "Color"),
            ("icon ▸ gradient ▸ tab_color.svg", 86, 10, 15, 13, None),
            ("label ▸ cop", 164, 9, 27, 15, "Node"),
            ("icon ▸ cop ▸ tab_cop.svg", 147, 10, 15, 13, None),
        ),
    },
    "G01": {   # the sidebar at its design width - its width, colour bar and splitter handle are read
        "frame": (226, 190),
        "nodes": (
            ("list", 0, 0, 220, 190, None),
            ("row ▸ selected", 0, 0, 220, 19, None),
            ("text ▸ All", 13, 2, 44, 15, "All (128)"),
            ("row ▸ plain", 0, 19, 220, 19, None),
            ("bar ▸ Metal", 3, 21, 4, 15, None),
            ("text ▸ Metal", 13, 21, 50, 15, "Metal (12)"),
            ("row ▸ plain", 0, 38, 220, 19, None),
            ("bar ▸ Wood", 3, 40, 4, 15, None),
            ("text ▸ Wood", 13, 40, 45, 15, "Wood (9)"),
            ("row ▸ plain", 0, 57, 220, 19, None),
            ("text ▸ Stone", 13, 59, 45, 15, "Stone (4)"),
            ("row ▸ plain", 0, 76, 220, 19, None),
            ("bar ▸ Fabric", 3, 78, 4, 15, None),
            ("text ▸ Fabric", 13, 78, 53, 15, "Fabric (21)"),
            ("row ▸ plain", 0, 95, 220, 19, None),
            ("text ▸ Glass", 13, 97, 43, 15, "Glass (6)"),
            ("row ▸ plain", 0, 114, 220, 19, None),
            ("text ▸ Plastic", 13, 116, 55, 15, "Plastic (17)"),
            ("row ▸ plain", 0, 133, 220, 19, None),
            ("bar ▸ Paint", 3, 135, 4, 15, None),
            ("text ▸ Paint", 13, 135, 48, 15, "Paint (11)"),
            ("splitter handle", 220, 0, 6, 190, None),
            ("grip ▸ Houdini's own, traced", 221.5, 89, 3, 2.5, None),
            ("grip ▸ Houdini's own, traced", 221.5, 94, 3, 2.5, None),
            ("grip ▸ Houdini's own, traced", 221.5, 98.5, 3, 2.5, None),
        ),
    },
    "N01": {   # the comments pane over an invented comment - its spacing and glyph sizes are read
        "frame": (450, 210),
        "nodes": (
            ("header", 0, 0, 450, 30, None),
            ("body", 0, 30, 450, 180, None),
            ("text ▸ name", 66, 7, 76, 15, "brushed_steel"),
            ("text ▸ type", 148, 7, 71, 15, "USD MaterialX"),
            ("button ▸ add", 419, 1, 28, 27, None),
            ("button ▸ btn_menu_filter", 421, 3, 24, 24, None),    # inside the toolbar's hover look, as drawn
            ("buttons list-grid ▸ side_pane", 10, 3, 50, 24, None),    # Houdini's button strip
            ("segment 1 ▸ side_pane", 10, 3, 24, 24, None),
            ("segment 3 ▸ side_pane", 36, 3, 24, 24, None),
            ("line ▸ 1", 12, 42, 185.36, 16, None),
            ("text ▸ 1", 12, 42.5, 186, 15, "The rust reads too orange in daylight."),
            ("line ▸ 2", 36, 68, 109.41, 16, None),
            ("text ▸ 2", 36, 68.5, 109, 15, "Darken the edge wear"),
            ("line ▸ 3", 36, 94, 122.56, 16, None),
            ("text ▸ 3", 36, 94.5, 123, 15, "Render a new thumbnail"),
            ("line ▸ 4", 12, 120, 151.94, 16, None),
            ("text ▸ 4", 12, 120.5, 153, 15, "The scale is right at one metre."),
            ("icon ▸ add ▸ icon_comments_add.svg", 424, 6, 18, 18, None),
            ("glyph ▸ 2 ▸ circle.svg", 16, 69, 14, 14, None),
            ("glyph ▸ 3 ▸ check-circle.svg", 16, 95, 14, 14, None),
        ),
    },
    "N01B": {   # the same pane with nothing selected - its labels and icons dim, nothing moves
        "frame": (450, 210),
        "nodes": (
            ("header", 0, 0, 450, 30, None),
            ("body", 0, 30, 450, 180, None),
            ("text ▸ name", 66, 7, 91, 15, "Nothing Selected"),
            ("text ▸ type", 163, 7, 25, 15, "Type"),
            ("button ▸ add", 419, 1, 28, 27, None),
            ("buttons list-grid ▸ side_pane", 10, 3, 50, 24, None),    # Houdini's button strip, dimmed
            ("segment 1 ▸ side_pane", 10, 3, 24, 24, None),
            ("segment 3 ▸ side_pane", 36, 3, 24, 24, None),
            ("icon ▸ add ▸ icon_comments_add.svg", 424, 6, 18, 18, None),
        ),
    },
    "N02J": {   # the info pane over an image file: the header, then the rows, their columns and divider
        "frame": (450, 315),
        "nodes": (
            ("header", 0, 0, 450, 30, None),
            ("body", 0, 30, 450, 291, None),
            ("row ▸ 2", 0, 49, 450, 19, None),
            ("row ▸ 4", 0, 87, 450, 19, None),
            ("row ▸ 6", 0, 125, 450, 19, None),
            ("row ▸ 8", 0, 163, 450, 19, None),
            ("row ▸ 10", 0, 201, 450, 19, None),
            ("row ▸ 12", 0, 239, 450, 19, None),
            ("row ▸ 14", 0, 277, 450, 19, None),
            ("row ▸ 16", 0, 315, 450, 19, None),
            ("text ▸ name", 66, 7, 37, 15, "Flower"),
            ("text ▸ type", 109, 7, 20, 15, "JPG"),
            ("buttons list-grid ▸ side_pane", 10, 3, 50, 24, None),    # Houdini's button strip
            ("segment 1 ▸ side_pane", 10, 3, 24, 24, None),
            ("segment 3 ▸ side_pane", 36, 3, 24, 24, None),
            ("icon ▸ side_pane ▸ icon_info.svg", 38, 5, 20, 20, None),    # each pane's header art
            ("label ▸ 1", 12, 32, 30, 15, "Name"),
            ("value ▸ 1", 109, 32, 112, 15, "Name of selected item"),
            ("label ▸ 2", 12, 51, 40, 15, "Created"),
            ("value ▸ 2", 109, 51, 56, 15, "2021-08-10"),
            ("label ▸ 3", 12, 70, 44, 15, "Modified"),
            ("value ▸ 3", 109, 70, 56, 15, "2024-03-02"),
            ("label ▸ 4", 12, 89, 21, 15, "Size"),
            ("label ▸ 5", 12, 108, 37, 15, "Format"),
            ("label ▸ 6", 12, 127, 59, 15, "Dimensions"),
            ("label ▸ 7", 12, 146, 60, 15, "Color Space"),
            ("value ▸ 4", 109, 89, 35, 15, "840 KB"),
            ("value ▸ 5", 109, 108, 20, 15, "EXR"),
            ("value ▸ 6", 109, 127, 58, 15, "2048 x 2048"),
            ("value ▸ 7", 109, 146, 32, 15, "Linear"),
            ("divider", 100, 30, 0, 291, None),
            ("label ▸ 8", 12, 165, 47, 15, "Bit Depth"),
            ("value ▸ 8", 109, 165, 54, 15, "16 bit float"),
            ("label ▸ 9", 12, 184, 47, 15, "Channels"),
            ("value ▸ 9", 109, 184, 28, 15, "RGBA"),
            ("label ▸ 10", 12, 203, 67, 15, "Compression"),
            ("value ▸ 10", 109, 203, 17, 15, "ZIP"),
            ("label ▸ 11", 12, 222, 48, 15, "MIP Maps"),
            ("value ▸ 11", 109, 222, 17, 15, "Yes"),
            ("label ▸ 12", 12, 241, 33, 15, "Folder"),
            ("value ▸ 12", 109, 241, 160, 15, "/Projects/library/textures/metal"),
        ),
    },
}
DIALOG_LAYOUT["QML S04"] = {    # the File section's strip: S01's nodes, the image button and Refresh at its right end
    "frame": DIALOG_LAYOUT["S01"]["frame"],
    "nodes": DIALOG_LAYOUT["S01"]["nodes"] + (
        ("button ▸ btn_image_view", 788, 3, 24, 24, None),
        ("icon ▸ btn_image_view ▸ icon_maximize.svg", 794, 9, 12, 12, None),
        ("button ▸ btn_refresh", 814, 3, 24, 24, None),
        ("icon ▸ btn_refresh ▸ icon_refresh.svg", 819, 9, 14, 12, None),
    ),
}
DIALOG_LAYOUT["QML S03"] = {    # the strip while work that can be stopped runs: the stop button in Refresh's place
    "frame": DIALOG_LAYOUT["S01"]["frame"],
    "nodes": DIALOG_LAYOUT["S01"]["nodes"] + (
        ("label ▸ work", 810, 6.5, 0, 15, None),    # right aligned: x is its right edge, whatever its width
        ("button ▸ btn_stop", 814, 3, 24, 24, None),
        ("icon ▸ btn_stop ▸ icon_stop.svg", 817, 6, 18, 18, None),
    ),
}
DIALOG_LAYOUT["QML S03C"] = {    # the strip while its work text stands alone: no button shows
    "frame": DIALOG_LAYOUT["S01"]["frame"],
    "nodes": DIALOG_LAYOUT["S01"]["nodes"] + (
        ("label ▸ work", 832, 6.5, 0, 15, None),    # right aligned, as S03's: x is its right edge
    ),
}
DIALOG_LAYOUT["QML S04B"] = {    # S04 while an image is maximized: the image button checked, with its other art
    "frame": DIALOG_LAYOUT["QML S04"]["frame"],
    "nodes": tuple(("icon ▸ btn_image_view ▸ icon_minimize.svg",) + node[1:]
                   if node[0].startswith("icon ▸ btn_image_view") else node
                   for node in DIALOG_LAYOUT["QML S04"]["nodes"]),
}

DIALOG_LAYOUT["QML T27"] = {    # what a drag of one tile shows at the pointer: a small tile
    "frame": (50, 65),
    "nodes": (("drag outline ▸ drag_outline.svg", 0, 0, 50, 65, None),),
}
DIALOG_LAYOUT["QML T27B"] = {    # what a drag of several tiles shows at the pointer: two, stacked
    "frame": (50, 65),
    "nodes": (("drag outline ▸ drag_outline_multi.svg", 0, 0, 50, 65, None),),
}
DIALOG_LAYOUT["QML T28"] = {    # the favourite icons over a tile's picture, opened by a right-click on its heart
    "frame": (138, 177),
    "nodes": (("tile card", 4, 4, 130, 173, None),
              ("thumbnail", 4, 4, 130, 130, None),
              ("tile name", 9, 139, 38, 15, "Badges"),
              ("tile subtitle", 9, 157, 30, 15, "hover"),
              ("CheckCircle", 113, 155, 16, 16, None),
              ("favourite icons (overlay on the picture)", 4, 4, 130, 130, None),
              ("picture dim (black 75%)", 4, 4, 130, 130, None),
              ("icon rows (5 rows of 4)", 7, 9, 124, 120, None),
              ("row 1 (symbols, heart)", 7, 9, 124, 11, None),
              ("row 2 (symbols)", 7, 45, 124, 11, None),
              ("row 3 (bookmarks)", 7, 81, 124, 11, None),
              ("row 4 (bookmarks)", 7, 117, 124, 11, None),
              ("favourite icon ▸ speaker", 7, 9, 13, 11, None),
              ("favourite icon ▸ cloud", 44, 9, 13, 11, None),
              ("favourite icon ▸ box", 81, 9, 13, 11, None),
              ("favourite icon ▸ heart", 118, 9, 13, 11, None),
              ("favourite icon ▸ zap", 7, 45, 13, 11, None),
              ("favourite icon ▸ user", 44.5,45, 13, 11, None),
              ("favourite icon ▸ star", 81.5,45, 13, 11, None),
              ("favourite icon ▸ eye", 119, 46, 12, 9, None),
              ("favourite icon ▸ bookmark_red", 7, 81, 13, 11, None),
              ("favourite icon ▸ bookmark_orange", 44, 81, 13, 11, None),
              ("favourite icon ▸ bookmark_yellow", 81, 81, 13, 11, None),
              ("favourite icon ▸ bookmark_green", 118, 81, 13, 11, None),
              ("favourite icon ▸ bookmark_blue", 7, 117, 13, 11, None),
              ("favourite icon ▸ bookmark_magenta", 44, 117, 13, 11, None),
              ("favourite icon ▸ bookmark_purple", 81, 117, 13, 11, None),
              ("favourite icon ▸ bookmark_cyan", 118, 117, 13, 11, None)),
}
DIALOG_LAYOUT["QML T29"] = {    # a Favorite with another icon than the heart on its black corner
    "frame": (138, 177),
    "nodes": (("tile card", 4, 4, 130, 173, None),
              ("renderer_materialx.svg", 111, 161, 17, 10, None),
              ("thumbnail", 4, 4, 130, 130, None),
              ("tile name", 9, 139, 38, 15, "Badges"),
              ("tile subtitle", 9, 157, 22, 15, "icon"),
              ("message-circle", 92, 160, 11, 11, None),
              ("badge favourite (top-right) ▸ favourite_corner", 95, 4, 39, 36, None),
              ("Stack", 73, 160, 11, 11, None),
              ("favourite icon ▸ bookmark_red", 118, 10, 13, 11, None)),
}
DIALOG_LAYOUT["QML T50"] = {    # a tile whose thumbnail renders: the ring in place of its picture
    "frame": (138, 177),
    "nodes": (("thumbnail", 4, 4, 130, 130, None), ("ring", 46, 46, 45, 45, None)),
}
BUSY_RING = {    # QML T50's ring: what its box does not say
    "count": 13, "spokeWidth": 2.146, "spokeLength": 9.729, "spokeRadius": 2,    # a spoke, from the ring's edge inwards
    "bright": "#ffffff", "dark": "#202020",    # the first spoke, and what the others fade to clockwise
    "direction": 1,    # the way the bright spoke moves: 1 clockwise, -1 counter-clockwise
    "turn": 2000, "pulse": 2000,    # ms for one turn, and for one pulse from dark to bright and back
    "rate": 13,    # steps a second of the pane's one clock
}
DIALOG_LAYOUT["QML V01"] = {    # the image view: an image maximized, the histogram button bottom left
    "frame": (614, 501),
    "nodes": (("button ▸ btn_histogram", 8, 470, 23, 23, None),
              ("icon ▸ btn_histogram ▸ icon_histogram.svg", 14, 476, 12, 10, None),
              ("chip ▸ zoom (padding 4, 8 from the right and bottom edges)", 576, 470, 30, 23, None),
              ("label ▸ zoom", 580, 474, 22, 15, "97%")),
}
DIALOG_LAYOUT["QML V01B"] = {    # the histogram in the picture's place: four bands and the close button
    "frame": (614, 493),
    "nodes": (("button ▸ btn_histogram_close", 8, 462, 23, 23, None),
              ("icon ▸ btn_histogram_close ▸ icon_histogram_close.svg", 16, 470, 8, 8, None),
              ("band ▸ blue", 0, 12, 614, 100, None), ("band ▸ green", 0, 135, 614, 100, None),
              ("band ▸ red", 0, 258, 614, 100, None), ("band ▸ brightness", 0, 381, 614, 100, None),
              ("trace ▸ blue", 32, 12, 550, 100, None), ("trace ▸ green", 32, 135, 550, 100, None),
              ("trace ▸ red", 32, 258, 550, 100, None), ("trace ▸ brightness", 32, 381, 550, 100, None),
              ("marker ▸ blue", 32, 62, 550, 0, None), ("marker ▸ green", 32, 185, 550, 0, None),
              ("marker ▸ red", 32, 308, 550, 0, None), ("marker ▸ brightness", 32, 431, 550, 0, None)),
}
DIALOG_LAYOUT["QML E06"] = {    # the grid's empty state: a headline, a sentence and a button in a block
    "frame": (847, 244),
    "nodes": (("empty state", 214, 71, 420, 84, None),
              ('Nothing matches "brick"', 214, 71, 420, 19, 'Nothing matches "brick"'),
              ("No saved material has that in its name, tags or category.", 214, 100, 420, 18,
               "No saved material has that in its name, tags or category."),
              ("button", 378.5, 128, 91, 27, None),
              ("Clear Search", 392.5, 134, 63, 15, "Clear Search"),
              ("E06 SHARED · nothing matches", 12, 10, 129, 13, "E06 SHARED · nothing matches")),
}
DIALOG_LAYOUT["QML S03b"] = {    # the progress bar over the top of the grid, drawn 40% done
    "frame": (1000, 6),
    "nodes": (("track", 0, 0, 1000, 6, None), ("fill", 0, 1, 400, 4, None)),
}

SAVE_WIDTH = DIALOG_LAYOUT["D09"]["frame"][0]    # D09 and D13 alike, whatever their labels

_NODE_MARK = " ▸ "       # what separates a node's kind from the note after it
_TEXT_SUFFIX = _NODE_MARK + "text"
_DRAWN_BOXES: dict = {}
_DRAWN_REPEATS: dict = {}


def drawn_boxes(frame_key: str) -> dict:
    """A frame's boxes by `(kind, text)` or `(kind, None)`; `{}` if unknown. Shared: never edit it."""
    cached = _DRAWN_BOXES.get(frame_key)
    if cached is not None:
        return cached
    nodes = (DIALOG_LAYOUT.get(frame_key) or {}).get("nodes", ())
    rects: dict = {}
    for kind, x, y, w, h, text in nodes:
        if text is None and _NODE_MARK not in kind:   # PLAIN, so a `QWidget ▸ group divider` or a tab chip is not a box any widget is sized from
            rects.setdefault(kind, []).append((x, y, w, h))
    boxes = {(kind, None): tuple(found) for kind, found in rects.items()}
    for kind, x, y, w, h, text in nodes:
        if text is not None and _NODE_MARK not in kind:   # a drawn QLabel: nothing encloses it, so its own rect is what a widget is sized from
            boxes.setdefault((kind, text), (x, y, w, h))
    repeats: dict = {}
    for kind, x, y, w, h, text in nodes:
        if text is None or not kind.endswith(_TEXT_SUFFIX):
            continue
        plain = kind[:-len(_TEXT_SUFFIX)]
        holding = [box for box in rects.get(plain, ())
                   if box[0] <= x and box[1] <= y
                   and box[0] + box[2] >= x + w
                   and box[1] + box[3] >= y + h]
        if holding:
            repeats.setdefault((plain, text), []).append(   # the smallest rect around this node
                min(holding, key=lambda box: box[2] * box[3]))
            boxes.setdefault((plain, text), repeats[(plain, text)][0])
    _DRAWN_BOXES[frame_key] = boxes
    _DRAWN_REPEATS[frame_key] = {key: tuple(found)
                                 for key, found in repeats.items()}
    return boxes


def drawn_repeats(frame_key: str, kind: str, text) -> tuple:
    """Every box for `(kind, text)` in drawn order, one per drawing; `drawn_boxes` has the first."""
    boxes = drawn_boxes(frame_key)
    if text is None:
        return tuple(sorted(boxes.get((kind, None), ()),
                            key=lambda box: (box[1], box[0])))
    found = _DRAWN_REPEATS[frame_key].get((kind, text))
    if found is not None:
        return found
    box = boxes.get((kind, text))
    return () if box is None else (box,)


def drawn_name(node) -> list:
    """A node's name as its `▸` parts, each without its `(note)`: kind, owner, art."""
    return [part.split(" (")[0] for part in node[0].split(_NODE_MARK)]


def drawn_nodes(frame_key: str, kind: str, owner=None) -> list:
    """A frame's `kind` nodes in drawn order, or only `owner`'s - the lookup every reader uses."""
    return [n for n in DIALOG_LAYOUT[frame_key]["nodes"]
            if drawn_name(n)[0] == kind and (owner is None or drawn_name(n)[1:2] == [owner])]


def drawn_node(frame_key: str, kind: str, owner=None) -> tuple:
    """The first of `drawn_nodes`."""
    return drawn_nodes(frame_key, kind, owner)[0]


def drawn_by_owner(frame_key: str, kind: str) -> dict:
    """{owner: node} for a frame's `kind` nodes; for an owner drawn twice, the later node."""
    return {drawn_name(n)[1]: n for n in drawn_nodes(frame_key, kind)}


def drawn_pair_gap(frame_key: str):
    """The drawn gap between a frame's two buttons, left to right; None unless it draws two."""
    nodes = (DIALOG_LAYOUT.get(frame_key) or {}).get("nodes", ())
    pair = sorted((n for n in nodes if n[0] == "QPushButton" and n[5] is None),
                  key=lambda n: n[1])
    if len(pair) != 2:
        return None
    return pair[1][1] - (pair[0][1] + pair[0][3])


TILE_DRAWN_SIZE = 128    # the size-slider value the T frames are drawn at


def drawn_tile(frame_key: str = "T01") -> dict:
    """The grid tile's spacing, read off its frame drawn at TILE_DRAWN_SIZE. ▸r/tile-from-frame"""
    layout = DIALOG_LAYOUT[frame_key]
    thumb, name, sub = (drawn_node(frame_key, kind)
                        for kind in ("thumbnail", "tile name", "tile subtitle"))
    return {
        "pad": thumb[1],
        "width_extra": layout["frame"][0] - TILE_DRAWN_SIZE,
        "img_text_gap": name[2] - (thumb[2] + thumb[4]),
        "line_gap": sub[2] - (name[2] + name[4]),
        "text_inset": name[1] - thumb[1],
        "bottom_pad": layout["frame"][1] - (sub[2] + sub[4]),
        "thumb": thumb[3],
    }


def drawn_category_strip(frame_key: str = "T20") -> int:
    """The height of the category colour's strip, drawn across the card under the thumbnail."""
    return drawn_node(frame_key, "category strip")[4]


def drawn_drag_outline() -> dict:
    """The outline a drag shows at the pointer: QML T27's size and art, and QML T27B's for several."""
    one, many = drawn_node("QML T27", "drag outline"), drawn_node("QML T27B", "drag outline")
    if one[3:5] != many[3:5]:
        raise ValueError("QML T27 and T27B are drawn at two sizes")
    return {"width": one[3], "height": one[4], "art": drawn_name(one)[-1], "many": drawn_name(many)[-1]}


def drawn_progress(frame_key: str = "QML S03b") -> dict:
    """For `AmazeProgressBar`: the track's height and how far inside it the fill sits, above and below."""
    return {"height": drawn_node(frame_key, "track")[4], "inset": drawn_node(frame_key, "fill")[2]}


def drawn_busy_ring(frame_key: str = "QML T50") -> dict:
    """For `BusyRing`: the ring's box, its spokes, colours and direction, its times in clock steps."""
    steps = {name: BUSY_RING[name] * BUSY_RING["rate"] / 1000 for name in ("turn", "pulse")}
    return dict(BUSY_RING, box=drawn_node(frame_key, "ring")[3],
                spokeSteps=steps["turn"] / BUSY_RING["count"], pulseSteps=steps["pulse"])


def _badge_edge(at, size, start, span):
    """("start"|"end", inset from that edge), or ("centre", its middle's offset) if it straddles."""
    middle = start + span / 2
    if at < middle < at + size:
        return "centre", at + size / 2 - middle
    if at + size / 2 > middle:
        return "end", start + span - at - size
    return "start", at - start


def drawn_qml_buttons(frame_keys=("QML T20", "QML T23")) -> dict:
    """{button: place} on the QML tile's picture, each axis as `_badge_edge`; repeats must match."""
    out = {}
    for key in frame_keys:
        thumb = drawn_node(key, "thumbnail")
        for node in DIALOG_LAYOUT[key]["nodes"]:
            kind, x, y, w, h = drawn_name(node)[0], node[1], node[2], node[3], node[4]
            if not kind.startswith("badge "):
                continue
            (edge_x, inset_x), (edge_y, inset_y) = (_badge_edge(x, w, thumb[1], thumb[3]),
                                                    _badge_edge(y, h, thumb[2], thumb[4]))
            place = {"edgeX": edge_x, "insetX": inset_x, "edgeY": edge_y, "insetY": inset_y,
                     "width": w, "height": h, "picture": thumb[3]}
            if out.setdefault(kind[len("badge "):], place) != place:
                raise ValueError("button %s is drawn in two places" % kind)
    return out


def drawn_favourite_icons(frame_key: str = "QML T28", corner_frame: str = "QML T29") -> dict:
    """The favourite icons: row insets, rows of {name, width, height}, an icon's centre in the corner."""
    thumb, icons = drawn_node(frame_key, "thumbnail"), drawn_nodes(frame_key, "favourite icon")
    lines = sorted((n for n in DIALOG_LAYOUT[frame_key]["nodes"] if drawn_name(n)[0].startswith("row ")),
                   key=lambda n: n[2])    # the rows' own boxes, not the layer around them
    rows = [[{"name": drawn_name(icon)[1], "width": icon[3], "height": icon[4]}
             for icon in sorted(icons, key=lambda icon: icon[1]) if line[2] <= icon[2] < line[2] + line[4]]
            for line in lines]
    shown, corner = drawn_node(corner_frame, "favourite icon"), drawn_node(corner_frame, "badge favourite")
    return {"picture": thumb[3], "left": lines[0][1] - thumb[1], "top": lines[0][2] - thumb[2],
            "right": thumb[1] + thumb[3] - lines[0][1] - lines[0][3],
            "bottom": thumb[2] + thumb[4] - lines[-1][2] - lines[-1][4],
            "rows": [{"height": max(icon["height"] for icon in row), "icons": row} for row in rows],
            "heartWidth": drawn_node(frame_key, "favourite icon", "heart")[3],
            "centreX": shown[1] + shown[3] / 2 - corner[1], "centreY": shown[2] + shown[4] / 2 - corner[2]}


def favourite_icon_names() -> tuple:
    """The favourite icons' names in the frame's reading order."""
    return tuple(icon["name"] for row in drawn_favourite_icons()["rows"] for icon in row["icons"])


def drawn_line_mark(frame_keys, kind) -> dict:
    """A mark on the QML tile's second line: its size, inset from the card's right edge and drop."""
    places = []
    for key in frame_keys:
        card, sub, mark = (drawn_node(key, part) for part in ("tile card", "tile subtitle", kind))
        places.append({"width": mark[3], "height": mark[4],
                       "inset": card[1] + card[3] - (mark[1] + mark[3]),
                       "below": mark[2] + mark[4] - (sub[2] + sub[4])})    # its bottom under the subtitle's
    if any(place != places[0] for place in places):
        raise ValueError("%s is drawn in two places" % kind)
    return places[0]


def drawn_mark_gap(frame_key: str, left: str, right: str):
    """The drawn gap between two marks side by side on the QML tile's second line."""
    first, second = drawn_node(frame_key, left), drawn_node(frame_key, right)
    return second[1] - (first[1] + first[3])


def drawn_list(frame_key: str = "L01") -> dict:
    """The list's header, widths, text inset and tick box, off its frame. ▸r/list-from-frame"""
    columns, cells = (drawn_by_owner(frame_key, kind) for kind in ("column", "cell"))
    tick = drawn_node(frame_key, "tick box")
    first = next(iter(columns))
    return {
        "header_h": columns[first][4],
        "text_inset": cells[first][1] - columns[first][1],
        "widths": {key: n[3] for key, n in columns.items()},
        "tick_pad": tick[1] - columns[drawn_name(tick)[1]][1],
        "tick_side": tick[3],
    }


def drawn_customize(frame_key: str = "D02") -> dict:
    """Customize's margins and gaps for QML, and each fixed part's box from the Image menu's corner."""
    height = DIALOG_LAYOUT[frame_key]["frame"][1]

    def boxes(kind):
        return drawn_repeats(frame_key, kind, None)    # top to bottom, then left to right

    def label(text):
        return drawn_boxes(frame_key)[("QLabel", text)]

    def gap(box, other):
        """From `box`'s right edge to `other`'s left."""
        return other[0] - (box[0] + box[2])

    (name, _tags, search), (category, import_as, face) = boxes("QLineEdit"), boxes("QComboBox")
    (preview,), (light,), (chip, *presets) = boxes("QLabel"), boxes("ToggleSwitch"), boxes("QToolButton")
    apply, accept = boxes("QPushButton")
    grid = drawn_node(frame_key, "icon grid")
    left, top = preview[0], face[1]    # the fixed parts are placed from here
    bottom = max(box[1] + box[3] for box in (preview, *presets))

    def placed(box):
        return [box[0] - left, box[1] - top, box[2], box[3]]    # a list, which QML reads as an array
    label_gap = gap(label(LABEL_NAME), name)
    return {
        "top": name[1],
        "bottom": height - (apply[1] + apply[3]),
        "label_width": name[0] - label_gap - left,    # the labels' column, which ends label_gap left of a field
        "label_gap": label_gap,
        "row_gap": category[1] - (name[1] + name[3]),
        "block_gap": top - (import_as[1] + import_as[3]),    # the last row to the fixed parts
        "block": bottom - top,    # the fixed parts' height
        "preview": placed(preview),
        "face_label": label(LABEL_ICON)[0] - left,
        "face": placed(face),
        "light": placed(light),
        "light_gap": gap(light, label(LABEL_LIGHT_ICON)),
        "chip": placed(chip),
        "chip_gap": gap(chip, label(LABEL_CUSTOM_COLOR)),
        "presets": [placed(box) for box in presets],
        "search_gap": search[1] - bottom,
        "grid_gap": grid[2] - (search[1] + search[3]),
        "cell": D02_CELL,
        "cell_gap": D02_GRID_SPACING,
        "cell_art": D02_CELL_ART,
        "button_gap": apply[1] - (grid[2] + grid[4]),
        "buttons": [apply[2], accept[2]],
        "pair_gap": drawn_pair_gap(frame_key),
    }


def drawn_list_rows(frame_key: str = "D15") -> dict:
    """A dialog list's margins, its size, the gap to its buttons and where its second column starts."""
    layout = DIALOG_LAYOUT[frame_key]

    def named(name):
        return sorted((n for n in layout["nodes"] if n[0] == name),
                      key=lambda n: (n[2], n[1]))

    view, = named("QListWidget")
    paths = named("QListWidget ▸ item ▸ path")
    buttons = named("QPushButton")
    width, height = layout["frame"]
    return {
        "margins": (view[1], view[2],                    # left, top: neither list has a header band
                    width - (view[1] + view[3]),         # right, bottom
                    height - (buttons[0][2] + buttons[0][4])),
        "view": (view[3], view[4]),
        "button_top": buttons[0][2] - (view[2] + view[4]),    # the list's bottom to the buttons
        "button_gap": buttons[1][1] - (buttons[0][1] + buttons[0][3]),
        "button_widths": [n[3] for n in buttons],    # left to right
        "button_height": buttons[0][4],
        "second_x": min(n[1] for n in paths) - view[1],    # the name column's width
    }


def drawn_button_icons(frame_key: str) -> dict:
    """A frame's icons by their owner: each one's width, its height and its place in its button."""
    buttons, icons = drawn_by_owner(frame_key, "button"), drawn_by_owner(frame_key, "icon")
    return {"icons": {owner: n[3] for owner, n in icons.items()},
            "icon_heights": {owner: n[4] for owner, n in icons.items()},
            "icon_at": {owner: {"x": n[1] - buttons[owner][1], "y": n[2] - buttons[owner][2]}
                        for owner, n in icons.items() if owner in buttons}}


def drawn_strip_buttons(frame_key: str = "QML S04") -> dict:
    """A frame's buttons by owner, each in `drawn_toolbar`'s form: the strip's, the image view's."""
    (width, height), icons = DIALOG_LAYOUT[frame_key]["frame"], drawn_by_owner(frame_key, "icon")
    return {owner: dict(drawn_button_icons(frame_key), node=owner, button=button[3], top=button[2],
                        left=button[1], right=width - (button[1] + button[3]),
                        bottom=height - (button[2] + button[4]), art=drawn_name(icons[owner])[2])
            for owner, button in drawn_by_owner(frame_key, "button").items()}


def drawn_work_label(frame_key: str = "QML S03", alone_key: str = "QML S03C") -> dict:
    """The strip's work label: its gap to a button beside it, its right margin alone, its text."""
    label, button = drawn_node(frame_key, "label", "work"), drawn_node(frame_key, "button", "btn_stop")
    return {"gap": button[1] - label[1],
            "alone": DIALOG_LAYOUT[alone_key]["frame"][0] - drawn_node(alone_key, "label", "work")[1],
            "top": label[2], "height": label[4], "size": WORK_LABEL_SIZE, "color": WORK_LABEL_COLOR}


def drawn_histogram() -> dict:
    """QML V01B's histogram in the picture's place, its figures to be scaled to the view: its bands."""
    width, height = DIALOG_LAYOUT["QML V01B"]["frame"]
    traces, markers = drawn_by_owner("QML V01B", "trace"), drawn_by_owner("QML V01B", "marker")
    bands = [{"name": name, "top": band[2], "height": band[4], "colour": HISTOGRAM_TRACES[name],
              "left": traces[name][1], "right": width - traces[name][1] - traces[name][3],
              "marker": markers[name][2] - band[2]}
             for name, band in drawn_by_owner("QML V01B", "band").items()]
    return {"width": width, "height": height, "bands": bands, "ground": HISTOGRAM_GROUND,
            "markerColour": HISTOGRAM_MARKER, "lineWidth": HISTOGRAM_LINE_WIDTH, "hoverBorder": HISTOGRAM_HOVER_BORDER}


def drawn_empty_state(frame_key: str = "QML E06") -> dict:
    """The grid's empty state: its block's width, the gap between its lines, its least side margin."""
    block = drawn_node(frame_key, "empty state")
    headline, sentence = sorted((n for n in DIALOG_LAYOUT[frame_key]["nodes"]    # the two texts as wide as the block
                                 if n[5] is not None and n[1] == block[1] and n[3] == block[3]), key=lambda n: n[2])
    return {"width": block[3], "gap": sentence[2] - (headline[2] + headline[4]), "side": EMPTY_SIDE_MARGIN}


def drawn_zoom_chip(frame_key: str = "QML V01") -> dict:
    """The image view's zoom chip: its space to the right and bottom edges, and its padding."""
    (width, height), chip = DIALOG_LAYOUT[frame_key]["frame"], drawn_node(frame_key, "chip", "zoom")
    return {"right": width - (chip[1] + chip[3]), "bottom": height - (chip[2] + chip[4]),
            "pad": drawn_node(frame_key, "label", "zoom")[1] - chip[1]}


def drawn_toolbar(frame_key: str = "B01") -> dict:
    """The toolbar's height, edges, gaps and control sizes, off its frame. ▸r/toolbar-from-frame"""
    layout = DIALOG_LAYOUT[frame_key]

    def node(kind, owner=None):
        return drawn_node(frame_key, kind, owner)

    def right(n):
        return n[1] + n[3]

    slider, label = node("slider", "click_slider"), node("label", "filter_label")
    field = node("field", "line_filter")
    switch = node("buttons list-grid")    # grid and list: two segments, one control
    segments = (node("segment 1"), node("segment 3"))
    buttons = sorted(drawn_by_owner(frame_key, "button").items(), key=lambda item: item[1][1])
    controls = sorted(buttons + [(drawn_name(switch)[1], switch)], key=lambda item: item[1][1])
    left = [(owner, n) for owner, n in controls if n[1] < slider[1]]
    right_end = [(owner, n) for owner, n in controls if n[1] > field[1]]
    (_, first), (_, second) = left[0], left[1]
    art = drawn_button_icons(frame_key)
    return {
        "height": layout["frame"][1],
        "border": node("bottom border")[4],    # the line along the row's bottom
        "edge": first[1],
        "right_edge": layout["frame"][0] - right(right_end[-1][1]),
        "right_gap": right_end[-1][1][1] - right(right_end[-2][1]),    # between the right end's two
        "gap": second[1] - right(first),
        "segment": segments[0][3],    # each segment of the grid and list switch
        "segment_gap": segments[1][1] - right(segments[0]),
        "slider_gap": slider[1] - right(left[-1][1]),
        "slider_top": slider[2],    # B01 centres it above the bottom border, the buttons in the whole row
        "search_gap": label[1] - right(slider),
        "label_w": label[3],
        "label_inset": node("text", "filter_label")[1] - label[1],    # the word inside its label
        "label_gap": field[1] - right(label),
        "button": first[3],
        **art,
        "slider_w": slider[3],
        "slider_h": slider[4],
        "track": node("groove", "click_slider")[4],    # the groove's thickness
        "handle": node("handle", "click_slider")[3],
        "field_w": field[3],
    }


def drawn_tabs(frame_key: str = "S01") -> dict:
    """The strip's height and left edge, each tab icon's art, size and gap. ▸r/tabs-from-frame"""
    names = drawn_by_owner(frame_key, "label")
    icons = {key: (drawn_name(icon)[2], icon[3], icon[4], names[key][1] - (icon[1] + icon[3]))
             for key, icon in drawn_by_owner(frame_key, "icon").items()}    # {key: (art, width, height, gap)}
    return {"height": DIALOG_LAYOUT[frame_key]["frame"][1], "left": drawn_node(frame_key, "tray")[1],
            "icons": icons}


def drawn_sidebar(frame_key: str = "G01") -> dict:
    """The sidebar's width, colour bar and splitter handle, off its frame. ▸r/sidebar-from-frame"""
    bar, row = drawn_node(frame_key, "bar"), drawn_node(frame_key, "row")
    return {"width": drawn_node(frame_key, "list")[3], "bar": bar[3],
            "bar_x": bar[1], "bar_inset": (row[4] - bar[4]) / 2,    # the bar's left edge, its gap above and below
            "handle": drawn_node(frame_key, "splitter handle")[3]}


def drawn_side_band(frame_key: str = "N02J") -> dict:
    """The right pane's header band, Info's and Comments' alike: its switch, then the name."""
    header, name = drawn_node(frame_key, "header"), drawn_node(frame_key, "text", "name")
    first, second = drawn_node(frame_key, "segment 1", "side_pane"), drawn_node(frame_key, "segment 3", "side_pane")
    return {
        "header": header[4],
        "pad": first[1] - header[1],
        "segment": first[3],    # each pane's button in the switch
        "segment_gap": second[1] - (first[1] + first[3]),
        "icon": drawn_node(frame_key, "icon", "side_pane")[3],    # a pane's header art, centred in its button
        "gap": name[1] - (second[1] + second[3]),
    }


def drawn_comments(frame_key: str = "N01") -> dict:
    """The comments pane's width, header, margins and glyphs, off its frame. ▸r/comments-from-frame"""
    width = DIALOG_LAYOUT[frame_key]["frame"][0]

    def node(kind, owner=None):
        return drawn_node(frame_key, kind, owner)

    glyph = node("glyph", "2")
    chip = node("button", "btn_menu_filter")    # the toolbar's Filter button, drawn hovered on the add button
    plain, todo, plus = node("line", "1"), node("line", "2"), node("icon", "add")
    return {
        **drawn_side_band(),
        "width": width,
        "chip": chip[3],    # the QML pane's add button, the toolbar's chip
        "chip_pad": width - (chip[1] + chip[3]),
        "plus_at": plus[1] - chip[1],    # the art's inset in the chip
        "plus": plus[3],
        "doc_margin": plain[1] - node("body")[1],
        "todo_indent": todo[1] - plain[1],
        "todo_pad": todo[2] - (plain[2] + plain[4]),
        "glyph": glyph[3],
        "glyph_inset": glyph[1] - plain[1],
    }


def drawn_info(frame_key: str = "N02J") -> dict:
    """The info pane's width, header, row height and label column, off N02J."""
    width = DIALOG_LAYOUT[frame_key]["frame"][0]

    def node(kind, owner=None):
        return drawn_node(frame_key, kind, owner)

    row = node("row", "2")
    return {
        **drawn_side_band(frame_key),
        "width": width,
        "row": row[4],
        "label_width": node("divider")[1] - row[1],    # the value column starts at the drawn divider
        "label_inset": node("label", "1")[1] - row[1],    # each column's text inside it
        "value_inset": node("value", "1")[1] - node("divider")[1],
        "divider": INFO_DIVIDER_WEIGHT,    # centred on the column edge, in the page colour
    }
