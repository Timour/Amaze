"""The Amaze pane's keys as Houdini hotkeys, in Edit > Hotkeys under Houdini > Panes > Amaze."""
import hou

CONTEXT = "h.pane.amaze"    # under Houdini's pane contexts, so its keys override the top-level ones
MOVES = (    # (name, label, key): each also with Shift, which extends the selection, as Qt's views do
    ("left", "Left", "LeftArrow"),
    ("right", "Right", "RightArrow"),
    ("up", "Up", "UpArrow"),
    ("down", "Down", "DownArrow"),
    ("home", "First", "Home"),
    ("end", "Last", "End"),
    ("page_up", "Page Up", "PageUp"),
    ("page_down", "Page Down", "PageDown"),
)
SELECT_ALL = "select_all"    # Ctrl+A, which Houdini maps to Cmd on a Mac
EXTEND = "extend_"
PANES = (    # (name, label, key): each opens the right pane on its pane, or closes it there
    ("info", "Info", "I"),
    ("comments", "Comments", "C"),
)
HOME_IMAGE = "home_image"    # H, as Houdini's image viewers home: the maximized image shown whole
MAXIMIZE_IMAGE = "maximize_image"    # G, the strip's image button: the selected image, or the grid again
IMAGE_STEPS = {"left": -1, "right": 1}    # the moves that choose the image before or after it
_installed = False    # Houdini keeps installed definitions for the session


def _add(definitions, name: str, label: str, about: str, key: str) -> None:
    """One Amaze command: its label and description in Edit > Hotkeys, and its default key."""
    symbol = "%s.%s" % (CONTEXT, name)
    definitions.addCommand(symbol, label, about)
    definitions.addDefaultBinding(CONTEXT, symbol, (key,))


def _definitions():
    """Amaze's category, context, commands and default keys, in a `hou.PluginHotkeyDefinitions`."""
    definitions = hou.PluginHotkeyDefinitions()
    about = "The keys of the Amaze pane."
    definitions.addCommandCategory(CONTEXT, "Amaze", about)
    definitions.addContext(CONTEXT, "Amaze", about)
    for name, label, key in MOVES:
        _add(definitions, name, "Move %s" % label, "Choose the item: %s." % label, key)
        _add(definitions, EXTEND + name, "Extend %s" % label, "Extend the selection: %s." % label, "Shift+" + key)
    _add(definitions, SELECT_ALL, "Select All", "Select every item the grid or list shows.", "Ctrl+A")
    for name, label, key in PANES:
        _add(definitions, name, label, "Show %s in the right pane, or close the pane." % label, key)
    _add(definitions, HOME_IMAGE, "Home Image", "Fit the maximized image to the grid area.", "H")
    _add(definitions, MAXIMIZE_IMAGE, "Maximize Image",
         "Show the selected image in the grid area, or the grid again.", "G")
    return definitions


def _resolve_info(**_kwargs) -> dict:
    return {"contexts": [CONTEXT]}


def watch(widget) -> None:
    """Install Amaze's hotkeys once a session and make their context active for `widget`."""
    global _installed
    if not hou.isUIAvailable():
        return    # Houdini's hotkeys exist only with its UI
    if not _installed:
        hou.hotkeys.installDefinitions(_definitions())
        _installed = True
    hou.qt.registerKeyResolveInfoCallback(widget, _resolve_info)


def unwatch(widget) -> None:
    """The pane is closing: Houdini stops asking `widget` for its contexts."""
    if hou.isUIAvailable():
        hou.qt.unregisterKeyResolveInfoCallback(widget)


def action(event):
    """(name, extend) of the Amaze action a key press resolves to in Houdini's hotkeys, or None."""
    if not hou.isUIAvailable():
        return None
    symbol = hou.qt.resolveKeyEvent(event)
    if not symbol.startswith(CONTEXT + "."):
        return None
    name = symbol[len(CONTEXT) + 1:]
    return (name[len(EXTEND):], True) if name.startswith(EXTEND) else (name, False)
