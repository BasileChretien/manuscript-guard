# The journal's citation style is used by every build

A profile names the journal's citation style as the CSL style repository and Zotero name it
(`references: {csl: the-lancet}`). Only the live build used it, by handing the name to
Zotero. The offline build, which is what CI and a co-author without Zotero get, formatted in
pandoc's default style unless `--csl` named a file. `manuscript-guard style` now fetches the
style once from the repository's own files and keeps it in the project, under
`profiles/journals/styles/`. A name is asked for at the repository's root, where its
independent styles are, and then under `dependent/`. A name with `.csl`, a file's, is
refused with the name to give instead, and G4 says the same (round 1 of #322: it was asked
for as `vancouver.csl.csl`). A dependent style holds no formatting of
its own and names the style it formats like (`<link rel="independent-parent">`), so that
style is fetched from the root and kept beside it. A record, `<name>.yaml`, holds each
file's address, the SHA-256 of its bytes, the licence it names, the day, and the style's
citation format.

An offline build without `--csl` formats with the stored style, and `--csl` still wins. The
folder of whatever style the build is given is put on pandoc's resource path after the
working directory, because pandoc looks there for a dependent style's parent, by its name,
before it would fetch it: an offline build of a stored dependent style opens no connection. A
style given by `--csl` whose parent is in none of the places pandoc looks is refused, with the
parent's address and the name to keep it under (Basile, 2026-12-27): built in pandoc's default
style instead, the document would not be in the style the person asked for by name.
A live build hands the same name to Zotero, as before, so both format alike where Zotero
has the style installed. G4 warns where the profile names a style and the project holds no
copy (`journal-style-not-stored`); where a stored file is not what was fetched
(`journal-style-changed`), which the build then does not use; and where the style's
citation format, the dependent style's own or else its parent's, disagrees with the
profile's `numbered:` (`journal-style-format`). The styles are the CSL project's, under
CC BY-SA 3.0, and live in the author's project: nothing of them is in this package, and the
tests write their own.
