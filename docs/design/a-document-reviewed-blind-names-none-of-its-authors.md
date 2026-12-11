# A document reviewed blind names none of its authors

A journal whose review is double-blind asks for a manuscript that does not say who wrote it,
and the profile said so only in its free-text notes. The profile now says it (`blinding:
double`, or `triple`), and the build looks for the authors in the document it made: their
names, ORCID iDs and e-mail addresses from `authors.yaml`, and the institutions of their
affiliations. It reads the text, the notes, the comments, the headers and the footers, the
text a tracked change deleted, the text of the figures, Word's author fields and its company
field, the author of each tracked change and comment, the list of people Word keeps, the
address behind a link and the code of a field that holds one (`HYPERLINK`,
`INCLUDEPICTURE`, `INCLUDETEXT`, and `LINK` or `DDE` for a table pasted as a link to its
file), a `mailto:` or an ORCID iD behind words (round 1 of
#273). Not a citation's field code, which holds the cited work's data: a self-citation
of a thesis names the author's school there (round 1 of #349). A name found is a
`BUILD` failure (`blind-document-names-author`): `build` writes the document, says so and
exits 1, and `submit` does not assemble the pack. `submit --document` reads the copy it is
given, which is the one that comes back from a co-author with Word's fields filled in.

A name is looked for as one is written: the given and the family name, the initial with its
stop before the family name ("A. Example"), and after it behind a comma ("Example, A."), any
space between the words and either apostrophe, since pandoc prints a typed one curly. A bare
initial is not read: "A Cross-sectional study" does not name Anna Cross, nor "Ward A" Alice
Ward. The family name alone, as `authors.yaml` writes it and a word of its own, is a warning
(`blind-document-family-name`) that stops neither the build nor `submit`, because many are
ordinary words or another person's name (F12 of the Known-gaps triage; Basile, 2026-12-10):
not inside a longer word or joined to one by a hyphen, not in another case, and not in an
address, which holds many words that are no name. An institution is the
part of an affiliation between its commas that has three words or more, in any case, because
a city or a country names many other things. So an institution of two words ("Example
Institute") is not looked for, and an initial with its stop before a word that is a family
name reads as that author, "Panel A. Example" as Ada Example
(`test_what_the_blind_check_reads_wrongly_is_pinned`). The reference list, a paragraph
whose style is named "Bibliography", is not read, nor the addresses it links to, wherever
else they are linked, by a link or a field (so a link Word adds in the body to one of them
is not read either; the list prints that address anyway): the journals that review blind
mostly ask for the authors' own work to be cited in the third person, not taken out, and a
self-citation prints their names there.
