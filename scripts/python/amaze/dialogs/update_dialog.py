"""The update's question and result messages, shared by the About tab, Updates tool and panel."""

import hou

from amaze import messages
from amaze.core import updater


def install_and_report(found) -> bool:
    """Install `found` and show the result in a message; True once it is installed."""
    ok, sentence = updater.try_install(found)
    hou.ui.displayMessage(sentence, title=messages.TITLE_AMAZE,
                          severity=hou.severityType.Message if ok else hou.severityType.Warning)
    return ok


def confirmed(found, library_dir: str) -> bool:
    """Continue or Cancel, asked only when installing `found` updates the library."""
    if not updater.updates_library(found, library_dir):
        return True
    return hou.ui.displayMessage(
        messages.LIBRARY_UPDATE_WARNING % found.library_since,
        buttons=messages.BUTTONS_CONTINUE, default_choice=1, close_choice=1,
        severity=hou.severityType.Warning, title=messages.TITLE_AMAZE) == 0


def check_and_install(library_dir: str, offer: bool = True) -> bool:
    """Check, show what was found, offer it, ask Continue if the library changes, install it."""
    found = updater.check()
    if not found:    # up to date, no release, or unreachable: that message is all that is shown
        hou.ui.displayMessage(found.sentence, title=messages.TITLE_AMAZE, severity=(
            hou.severityType.Warning if found.verdict == updater.UNREACHABLE
            else hou.severityType.Message))
        return False
    if offer and hou.ui.displayMessage(
            messages.UPDATE_OFFER % updater.offer_line(found, library_dir),
            buttons=messages.BUTTONS_INSTALL_UPDATE, close_choice=1,
            title=messages.TITLE_AMAZE, severity=hou.severityType.Message) != 0:
        return False
    return confirmed(found, library_dir) and install_and_report(found)
