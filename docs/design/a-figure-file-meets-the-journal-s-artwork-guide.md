# A figure file meets the journal's artwork guide

A journal states the formats it takes, the resolution each kind of figure needs at the width
it prints, the largest file and the longest legend. These were free text in a profile's
`notes`, and the first anyone heard of them was the portal refusing the upload. A profile
now carries them under `figures:`, read from the journal's own artwork guide, with the date
it was read and whether every value was found on it (`confirmed`). G4 holds each figure the
manuscript places to them: its formats (`figure-format`), a raster's resolution at the width
it prints for its kind (`figure-resolution`), its printed height (`figure-height`), the size
of each file (`figure-file-size`), and the paragraph that labels it (`legend-words`). A
raster drawn much larger than it prints is said too (`figure-shrinks`): a figure drawn 165 mm
wide and printed at 89 mm prints the 10 pt text a plotting library draws at 5.4 pt, though
its resolution passes. The size of a raster is read from its own header, PNG, JPEG or TIFF,
with the standard library.

An SVG figure is scaled to the width it prints at, and its text and lines with it, so its
smallest text and its thinnest line are held to the journal's least at that width
(`figure-text-small`, `figure-line-thin`), and a text anchored outside what it shows, its
`viewBox`, is said to be cut off (`figure-text-clipped`). Each text's size and each line's
width is read from the SVG (`gates/figure_svg.py`): set on the element, by the figure's own
stylesheet (svglite strokes every black line there, Illustrator sets sizes through
classes) or inherited, in units whatever unit it is written in, SVG's 16 where none is
set, an em or a percentage of the size around it. It is carried through every transform around the element, a `<use>`
read where it is used and nothing in `<defs>` where it is defined, and a `<tspan>` is a text
of its own, as a sub- or superscript is drawn. A text's size is its height through the
transforms, the length its upright takes: under `scale(2, 0.5)` a text is half its size,
turned a quarter it is twice it. A line is widened by the square root of the transforms'
determinant. The printed size is that, times the printed width over the `viewBox`'s; where
no width is given, at the figure's own width, a width with no unit read as pixels.

A PDF figure is held the same way, read with the standard library (`gates/figure_pdf.py`):
its objects where they stand and inside object streams, its streams where they are
Flate-compressed, which is how plotting libraries write them. A text's size is the size
`Tf` sets, through the text matrix (`Tm`, `Td`), every `cm` around it and a form's
`/Matrix`, as the height that takes on the page; a line's width is the `w` it is stroked
at, through the same, and a path only filled is no line. A form draws with the line width
and the font size of what draws it, as matplotlib's markers do, and a page's content
streams draw as one. The printed size is that times the printed width over the page's: its
CropBox where it has one, else its MediaBox, its height where `/Rotate` turns it a quarter.
A text in a composite (Type 0) font is measured and not quoted, since its bytes may be
glyph numbers. And each font the page uses is said where it is Type 3
(`figure-font-type3`), which matplotlib writes unless `pdf.fonttype` is 42 (its
`rcParamsDefault` says 3, read on 3.9.0), or where its file is not in the PDF
(`figure-font-not-embedded`), as R's `pdf()` leaves Helvetica: a printer then sets the text
in a font of its own.

A figure's print width and kind are in its `<name>.guard.yaml` (`print_width_mm`, `kind`).
Without them the narrowest width the journal prints at is taken, so that a resolution found
too low is too low at any width, and the kind is halftone. A figure placed only in the
supplement is held to the profile's `supplementary:` rules where it has them. All of it is a
warning, and a note where the journal applies the rules only once the paper is accepted
(`applies_from: acceptance`).
