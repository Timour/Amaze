"""The only module that knows a builder without its ramps' point counts; it gives each its count."""

import re

_POINT = re.compile(r"(.+?)(\d+)(?:pos|value|cr|cg|cb|interp)")    # a ramp, a point of it, its part
_LINE = re.compile(r'^\s*(?:name\s+"([^"]+)"|(?:type\s+(?:ramp_flt|ramp_rgb)|baseparm)\b)', re.MULTILINE)


def record(document: dict, _section: str) -> dict:
    """An `<id>.json` whose builder names a ramp's points, with their count: the highest number."""
    builder = document.get("builder")
    values = builder.get("values") if isinstance(builder, dict) else None
    script = builder.get("interface") if isinstance(builder, dict) else None
    if not isinstance(values, dict) or not isinstance(script, str):
        return document
    points = {name: found for name, found in ((name, _POINT.fullmatch(name)) for name in values) if found}
    if not points:
        return document
    ramps, named = _declared(script)
    counts = {}
    for name, found in points.items():
        ramp = found.group(1)
        if re.search(r"\d_$", ramp):    # `_` parts a name that ends in a digit from the point
            ramp = ramp[:-1]
        if named(name):
            continue    # a parm of its own: a script never names a ramp's points
        if ramps(ramp) or not named(ramp) and found.group(1) + "2pos" in values:    # in an unnamed row
            counts[ramp] = max(counts.get(ramp, 0), int(found.group(2)))
    counted = dict({ramp: {"val": count} for ramp, count in counts.items()}, **values)
    return dict(document, builder=dict(builder, values=counted)) if counts else document


def _declared(script: str) -> tuple:
    """Two tests of a parm's name: may it be a ramp's, and does the dialog script name it at all."""
    ramps, names, last = [], [], ""
    for found in _LINE.finditer(script):
        if found.group(1):
            last = found.group(1)
            names.append(last)
        else:    # `baseparm`: of the node's own type, which alone knows what it is
            ramps.append(last)
    return _among(ramps), _among(names)


def _among(names: list):
    """A test for one of `names`, each `#` in it the number of a row."""
    plain = {name for name in names if "#" not in name}
    rows = [re.compile(r"\d+".join(map(re.escape, name.split("#")))) for name in names if "#" in name]
    return lambda name: name in plain or any(row.fullmatch(name) for row in rows)
