"""The only module that knows settings nothing reads any more, a computer's and a library's."""

_UNREAD_SHARED = ("extension", "img_extension", "img_dir")    # the folder layout, which is fixed
_UNREAD_VIEW = ("thumbsize_list",)    # list mode has one size
_ALL = "All"    # the File sidebar's first row until 2.0.30


def settings(document: dict, _section: str) -> dict:
    """The settings without what nothing reads, the library folder with its last slash."""
    document = dict(document)
    folder = document.get("directory")
    if folder and not folder.endswith("/"):
        document["directory"] = folder.replace("\\", "/").rstrip("/") + "/"
    if "shared_settings" in document:
        document["shared_settings"] = _without(document["shared_settings"], _UNREAD_SHARED)
    if "users" in document:
        document["users"] = {uid: _view(block) if isinstance(block, dict) else block
                             for uid, block in document["users"].items()}
    return document


def master(document: dict, _section: str) -> dict:
    """A library's DataBase.json without the shared settings nothing reads."""
    shared = document.get("settings")
    return dict(document, settings=_without(shared, _UNREAD_SHARED)) if shared else document


def _view(block: dict) -> dict:
    """A user's view state; a File folder left on All is none."""
    block = _without(block, _UNREAD_VIEW)
    if block.get("last_file_folder") == _ALL:
        block["last_file_folder"] = ""
    return block


def _without(table: dict, keys: tuple) -> dict:
    return {key: value for key, value in table.items() if key not in keys}
