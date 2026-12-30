"""The update's question and result messages, shared by the About tab, Updates tool and panel."""

import functools

import hou

from amaze import messages
from amaze.core import background, updater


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


def check_and_install(library_dir: str, offer: bool = True) -> None:
    """Check on a thread, then show what was found, offer it and install it; one check at a time."""
    background.ask(messages.CHECKING_FOR_UPDATES, updater.check,
                   functools.partial(_offer_found, library_dir, offer), owner="updates")


def _offer_found(library_dir: str, offer: bool, found) -> None:
    """Show what the check found; offer it, ask Continue if the library changes, install it."""
    if not found:    # up to date, no release, or unreachable: that message is all that is shown
        hou.ui.displayMessage(found.sentence, title=messages.TITLE_AMAZE, severity=(
            hou.severityType.Warning if found.verdict == updater.UNREACHABLE
            else hou.severityType.Message))
        return
    if offer and hou.ui.displayMessage(
            messages.UPDATE_OFFER % updater.offer_line(found, library_dir),
            buttons=messages.BUTTONS_INSTALL_UPDATE, close_choice=1,
            title=messages.TITLE_AMAZE, severity=hou.severityType.Message) != 0:
        return
    if confirmed(found, library_dir):
        install_and_report(found)
