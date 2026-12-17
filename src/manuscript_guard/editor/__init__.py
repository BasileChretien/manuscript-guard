"""The language server `manuscript-guard lsp`: `check`'s findings in the editor.

The design is in docs/design/the-editor-shows-check-s-findings-on-save-and-as-the-author.md.
Nothing here decides whether a manuscript is clean: the whole check runs as a child process,
`check --json`, and the reading while the author types is G2's own pass over one file
(`gates.numbers_file`). pygls and lsprotocol, the `[editor]` extra, are imported by the
modules that speak the protocol, and only once `lsp` runs.
"""
