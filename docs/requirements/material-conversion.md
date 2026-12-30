# Material conversion: requirements

What Convert to must do. The engine is `conversion/materials/`, run by the
[Conversion Engine](conversion-engine.md) for `convert` and `convert_rows` in
`actions/materials.py`; the pane only shows the message. The node menu's Convert to runs the same
engine and has its own list, [node menu](node-menu.md). The levels and the rules for tests are in the [README](README.md).

## Catastrophe

- MC-01 Catastrophe: Converting never changes the source material: its row, record, network, picture, textures, versions and comments stay as they were.
- MC-02 Catastrophe: A conversion that fails at any step, its save included, adds nothing to the library: no row, no folder, no file.

## Severe

- MC-10 Severe: The converted copy is saved as a new material with its own id and folder; it never saves over the source or another material.
- MC-11 Severe: Converting leaves the open scene as it was: what it builds is removed when it ends, and none of it is on Houdini's undo list.

## Wrong output

- MC-20 Wrong output: A material is converted only when both renderers' plugins are loaded and it is not already the target; otherwise nothing is built and the reason is given.
- MC-21 Wrong output: Every renderer converts to every other, through MaterialX.
- MC-22 Wrong output: The copy is saved as the target renderer's own builder, so it reads as that renderer and loads into /mat and into a material library in /stage.
- MC-23 Wrong output: The copy's surface output is wired; when it cannot be, the report says the material renders black.
- MC-24 Wrong output: The copy uses every texture file the source uses, from its own copies in its own folder.
- MC-25 Wrong output: The copy keeps the source's name, categories, tags and licence; it is not a favorite and has no comments.
- MC-26 Wrong output: The report names every input that is different in the copy or that the copy has none for, and says what the copy has there.
- MC-27 Wrong output: After Convert to, one message says how many selected materials were converted, with each one's report, each refused save and each image sequence. One that fails does not stop the others.
- MC-28 Wrong output: A Redshift material's Color Mix, Color Splitter and math nodes convert to their MaterialX nodes, so a material converted to Redshift converts back with its packed texture's channels and its products wired.
- MC-29 Wrong output: A math, mix or channel-split node that Redshift cannot be given every input of is left out of the Redshift copy, so the input it fed keeps the shader's own value as the report says, and a geometry input lost this way is named.
- MC-30 Wrong output: A MaterialX remap converts to a Redshift Change Range that does not clamp, so values outside the input range run past the output range as they do in Karma; a clamp converts to one that does.
- MC-31 Wrong output: A Redshift Bump Map with Flip Y on converts with its green channel flipped, so a DirectX normal map keeps its relief, and every other Bump Map setting the copy does not carry is named in the report.
- MC-32 Wrong output: A Redshift Texture Sampler's colour multiplier and colour offset convert to a multiply and an add after the image, a colour map set to Raw is read untransformed, and each other sampler setting the copy does not carry is named in the report once.
- MC-33 Wrong output: A texture wired into an input of the classic Redshift Material that Standard Surface has no input for, such as the overall tint, is named in the report once, as a value set there is.
- MC-44 Wrong output: A Redshift Change Range with Clamp on whose New Min is above its New Max converts with its inverted range: it is clamped between the lower and the higher of the two, not to one value.
- MC-45 Wrong output: A Redshift Color Correction on a colour converts with its contrast and gamma set on the values the MaterialX colour nodes use.
- MC-34 Wrong output: A Redshift texture on an input that is a colour but not colour-managed, such as the subsurface radius, the transmission scatter or the opacity, converts with its three channels read untransformed, not as one grey value.
- MC-46 Wrong output: A value that goes unchanged into the new material keeps its keyframes, its expression or its link. A link to a control of the material goes to the same control on the copy, so the copy works after the source is deleted.
- MC-47 Wrong output: A value that is animated or linked and has to be calculated for the new material is set as a number, and the report names the input, that number and the frame it was read at.
- MC-48 Wrong output: Saving a classic Redshift or Octane builder says, with the save's other messages, which of its outputs and controls the builder for Solaris in the library has none for.
