"""The only module that knows an add-on's manifest from before packages stated a license."""


def manifest(document: dict, _section: str) -> dict:
    """The manifest with an empty license: no file tells which Houdini licence built its nodes."""
    return dict(document, license=document.get("license") or "")
