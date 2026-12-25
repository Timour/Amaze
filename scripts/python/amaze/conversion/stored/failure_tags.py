"""The only module that knows a failed picture marked with the converter that could not read it."""

_CURRENT = ("openimageio", "png-scratch")    # the marks of this Amaze's converters: images, geometry


def entries(document: dict, _section: str) -> dict:
    """A thumbnail list with only its converters' failures, unmarked; a new converter is a new step."""
    return {path: {key: value for key, value in entry.items() if key != "tag"}
            for path, entry in document.items()
            if isinstance(entry, dict) and (not entry.get("failed") or entry.get("tag") in _CURRENT)}
