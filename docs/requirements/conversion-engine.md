# Conversion Engine: requirements

What every conversion shares, whatever it converts. The engine is `conversion/__init__.py`:
`convert(request)`, `convert_one(kind, item, to, options)` for one item inside a caller's own work,
and `why_not(kind, form, to)`. What one kind must do is in its own list:
[pictures](picture-conversion.md) and [materials](material-conversion.md). The levels and the rules
for tests are in the [README](README.md).

## Wrong output

- CE-01 Wrong output: An item that fails is reported with its reason and does not stop the others.
- CE-02 Wrong output: An item that cannot be converted is refused with its reason before any work on it is begun.
- CE-03 Wrong output: A stop, Houdini's Esc included, ends the conversion between items: what was made is kept, the item in work is not counted as failed and leaves nothing behind, and no other is begun.
- CE-04 Wrong output: Progress gives how many are done, of how many, and the name of the item about to begin, in the form Houdini's progress pop-up takes.
- CE-05 Wrong output: One item converted inside a caller's own work gives what was made, or raises: the refusal with its reason before any work, else the item's own error unchanged.
- CE-06 Wrong output: Every converter is reached through the route table: each has a route, and each route's converter is there.
