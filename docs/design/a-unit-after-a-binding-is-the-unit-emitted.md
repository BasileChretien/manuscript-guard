# A unit after a binding is the unit emitted

The analysis records a value's unit, and only G8 read it, to keep a count of 56 apart from a
share of 56.0%. "{{results.dose}} mg" printed "250 mg" of a dose emitted in micrograms, and
nothing said so. G2 now reads the symbol written right after each binding, from the list of
symbols G14 knows a number is not to run into, and `%` and `‰`, with a power after it or a
slash and what it divides by, and warns (`unit-differs-from-emitted`) where it is not the unit
emitted. Spellings of one unit are one: µg, μg and mcg; mL and ml; °C and ℃; a litre after
a slash, mmol/l and mmol/L (round 1 of #279). A value emitted with no unit, or with one that
is no symbol ("years"), has nothing to compare it with. The gap between the binding and its
unit may be spaces of any width, pandoc's escaped space (`\ `), the entity of a no-break
space in any of its spellings, an HTML comment, which is not printed and ends at its own
`-->`, and one line break, which pandoc prints as a space; a blank line, or a word between,
ends the unit's claim to the binding, also between two comments (round 1 of #341).
