"""The only module that knows an expression saved with its language beside it; it makes it a key."""

_LANGUAGES = ("Hscript", "Python")


def record(document: dict, _section: str) -> dict:
    """An `<id>.json` whose builder holds expressions, each as the one key Houdini makes of it."""
    builder = document.get("builder")
    values = builder.get("values") if isinstance(builder, dict) else None
    if not isinstance(values, dict):
        return document
    keyed = {name: {"keys": [{"time": 0.0, "expression": spec["expr"], "language": spec["lang"]}]}
             for name, spec in values.items() if _spoken(spec)}
    return dict(document, builder=dict(builder, values=dict(values, **keyed))) if keyed else document


def _spoken(spec) -> bool:
    """Whether a value is an expression with its language; one without waits for Houdini."""
    return (isinstance(spec, dict) and "keys" not in spec and isinstance(spec.get("expr"), str)
            and spec.get("lang") in _LANGUAGES)
