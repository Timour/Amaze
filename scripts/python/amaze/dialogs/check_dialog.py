"""Check Library's one flow, from Preferences and the shelf: the report, its fixes, what they did."""

import os

import hou

from amaze import messages
from amaze.core import check_library, debug, guard, library_files
from amaze.helpers import wording


def _say(text: str, details: str = "", warn: bool = False) -> None:
    hou.ui.displayMessage(text, details=details or None, details_expanded=bool(details),
                          title=messages.TITLE_CHECK_LIBRARY,
                          severity=hou.severityType.Warning if warn else hou.severityType.Message)


def _ask(text: str, buttons: tuple, details: str = "") -> int:
    """The button picked; the last one, Cancel, for Return, Esc and closing the window."""
    return hou.ui.displayMessage(text, buttons=buttons, default_choice=len(buttons) - 1,
                                 close_choice=len(buttons) - 1, details=details or None,
                                 details_expanded=bool(details), title=messages.TITLE_CHECK_LIBRARY,
                                 severity=hou.severityType.Warning)


def show(library_dir: str, preferences=None, changed=None, report_only: bool = False) -> bool:
    """The report of one library and its fixes; `changed()` after a fix; True when one ran."""
    findings = check_library.survey(library_dir, preferences)
    lines = check_library.report_lines(findings)
    trash = check_library.trash_line(library_dir)
    if not lines or report_only or findings["before_2_0"]:    # no fix is offered
        _say("\n".join([messages.CHECK_FOUND_HEAD, ""] + (lines or [messages.CHECK_NOTHING_TO_REPAIR])
                       + ([messages.CHECK_LIBRARY_ONLY_A_REPORT] if report_only and lines else [])),
             details=trash)
        return False
    safe = bool(check_library.recoverable(findings) or findings["unlisted_versions"] or
                findings["locations_gone"] or any(findings["no_record"].values()) or
                findings["older"] or any(entry["state"] == "older" for entry in findings["databases"]))
    buttons = ((messages.BUTTON_FIX_ALL,) + ((messages.BUTTON_FIX_SAFE,) if safe else ())
               + (messages.BUTTON_FIX_CANCEL,))
    picked = buttons[_ask("\n".join([messages.CHECK_FOUND_HEAD, ""] + lines), buttons, trash)]
    if picked == messages.BUTTON_FIX_CANCEL:
        return False
    user = str(getattr(preferences, "library_user", "") or "")
    try:
        if picked == messages.BUTTON_FIX_SAFE:
            done = check_library.fix_safe(library_dir, preferences, findings, user)
        else:
            write_missing, missing = False, check_library.mend_lines(library_dir)
            if missing:    # a missing database may still be on its way from a sync service
                answer = _ask(messages.CONFIRM_FIX_ALL_MISSING, messages.BUTTONS_FIX_ALL_MISSING,
                              "\n".join(missing))
                if answer == 2:
                    return False
                write_missing = answer == 0
            named = check_library.confirmable(findings)
            keys = [key for key, _label in named]
            if named:
                answer = _ask(check_library.fix_all_question(keys), messages.BUTTONS_FIX_ALL_TRASH,
                              "\n".join(label for _key, label in named))
                if answer == 2:
                    return False
                keys = keys if answer == 0 else []
            done = check_library.fix_all(library_dir, preferences, findings, keys, user,
                                         write_missing)
    except (guard.Refused, OSError) as exc:    # a fix refused, or no user selected
        debug.event("check", "a fix was refused", error=str(exc))
        _say(messages.NOTHING_CHANGED_REASON % str(exc).rstrip("."), warn=True)
        return False
    lines, refused = done_lines(done), str(done.get("refused") or "").rstrip(".")
    left = [library_files.section_label(name) for name in done.get("left") or ()]
    if not lines and (refused or left):    # nothing was written
        _say(messages.NOTHING_CHANGED_REASON % (
            refused or (messages.CHECK_DATABASE_MISSING % left[0]).rstrip(".")), warn=True)
        return False
    if changed is not None:
        changed()    # the library read again: the panel shows the change without a restart
    lines += [messages.FIX_LEFT_MISSING % label for label in left]
    if refused:
        lines.append(messages.FIX_REST_REFUSED % refused)
    _say("\n".join(lines) or messages.LIBRARY_CHANGED_SINCE_CHECK, warn=bool(refused or left))
    return True


def done_lines(done: dict) -> list:
    """What the fixes did, one line each."""
    lines = []
    for name, how in sorted(done.get("mended", {}).items()):
        label = library_files.section_label(name)
        lines.append(messages.FIXED_RESTORED % label if how == "restored"
                     else messages.FIXED_REBUILT % label if how == "rebuilt"
                     else messages.FIXED_EMPTIED % label)
    if any(done.get("converted") or ()):
        lines.append(messages.FIXED_CONVERTED % wording.and_list([
            wording.count(number, noun) for number, noun
            in zip(done["converted"], ("database", "asset")) if number]))
    if done.get("recovered"):
        lines.append(messages.FIXED_RECOVERED % wording.count(done["recovered"], "asset"))
    if done.get("records"):
        lines.append(messages.FIXED_RECORDS % wording.count(done["records"], "record"))
    if done.get("relisted"):
        lines.append(messages.FIXED_RELISTED % wording.count(done["relisted"], "version"))
    if done.get("uncategorized"):
        lines.append(messages.FIXED_UNCATEGORIZED % wording.count(done["uncategorized"], "asset"))
    if done.get("removed"):
        lines.append(messages.FIXED_REMOVED % wording.count(done["removed"], "asset"))
    if any(done.get("trashed") or ()):
        lines.append(messages.FIXED_TRASHED % check_library.files_and_folders(*done["trashed"]))
    if done.get("favorites"):
        lines.append(messages.FIXED_FAVORITES % wording.count(done["favorites"], "favorite"))
    if done.get("folders"):
        lines.append(messages.FIXED_FOLDERS % wording.count(done["folders"], "folder"))
    return lines


def run(preferences=None) -> None:
    """The shelf tool: the library the settings name, checked; only a report while a panel has it."""
    if preferences is None:
        from amaze.prefs import prefs as prefs_module
        preferences = prefs_module.Prefs()
        preferences.load()
    folder = str(getattr(preferences, "dir", "") or "")
    if not folder:
        _say(messages.NO_LIBRARY_FOLDER_CONFIGURED, warn=True)
    elif not os.path.isdir(folder):
        _say(messages.LIBRARY_FOLDER_UNREACHABLE % folder, warn=True)
    else:
        show(folder, preferences, report_only=check_library.held_here(folder))


def repair_failed(library_dir: str, user) -> None:
    """An unreadable Material or Node database restored or rebuilt, as picked; `user()` writes it."""
    findings, held = check_library.survey(library_dir), guard.Guard(library_dir)
    for entry in findings["databases"]:
        name, label = entry["name"], library_files.section_label(entry["name"])
        if name not in library_files.ASSET_SECTIONS or entry["state"] not in ("unreadable", "missing"):
            continue
        backup = check_library.restorable(held, name)
        try:
            if backup is not None:
                answer = _ask(messages.CHECK_PICK_REPAIR % (label, backup[1].strftime("%Y-%m-%d %H:%M")),
                              messages.BUTTONS_RESTORE_OR_REBUILD)
                if answer == 0:
                    check_library.restore(library_dir, name, backup[0], user())
                elif answer == 1:
                    check_library.rebuild(library_dir, name, user())
            elif _ask(messages.CHECK_PICK_REBUILD % label, messages.BUTTONS_REBUILD_ONLY) == 0:
                check_library.rebuild(library_dir, name, user())
        except (guard.Refused, OSError) as exc:    # a fix refused, or no user selected
            debug.event("check", "a repair was refused", database=name, error=str(exc))
            _say(messages.NOTHING_CHANGED_REASON % str(exc).rstrip("."), warn=True)
