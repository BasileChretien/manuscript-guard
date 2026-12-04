# An exemption has to prove itself

The recurring defect of this project is not a wrong regex. It is an escape hatch whose first
version *believed its own claim*.

`composed` exempted a table cell without checking that the exemption described it, so an
entry declaring an empty template exempted whatever the cell actually said. `Verbatim`'s
docstring asserted that a script could not build one; it was an ordinary importable
dataclass. `file_sha256` scoping was a way to review one file and pass until
`review-uncovered` was invented alongside it. Composed `parts` were folded into one
project-wide allowlist, so a phantom entry in a table with no rows whitelisted its strings
in a different fragment. Every one of those was found by a reviewer or by opening a file,
never by a test — because nothing required an exemption to be self-verifying.

`tests/data/exemptions.yaml` lists every place the toolkit agrees not to look, what each one
stops checking, and the test that claims it falsely and expects to be caught. The build
fails if an entry has no such test, if the test it names does not exist, or if that test
does not pass. It is the countermeasure `rule_cases.yaml` already applies to classifier
rules, raised to the whole toolkit.

The check runs in both directions, and the second is the one that rots: a list that only
grows when somebody remembers to add to it is the same "not checked looks like checked" this
repository keeps finding. So each exemption's spelling is looked for in the source — grant
one in code and leave it off the list, and the build says so. It earned its place on its
first run, by finding that the code-list exemption had no abuse test at all.
