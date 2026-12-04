# Empirical findings (verified 2026-08-03 on the author's machine)

These were tested, not assumed, and they determine the architecture.

- **pandoc + `zotero.lua` produces a .docx with live Zotero citations.** Real
  `ADDIN ZOTERO_ITEM CSL_CITATION` field codes, built by querying the running Zotero
  through Better BibTeX's JSON-RPC. Confirmed in Word: Zotero adopts the citations after
  Document Preferences, and the file is not reported as corrupt.
  **Consequence: Markdown is the permanent source of truth and the .docx is a disposable
  build artifact.** No surgical patching, no md/docx drift.
- `zotero.lua` emits no `ZOTERO_PREF` properties and no `ZOTERO_BIBL` field for .docx (it
  does for .odt), so a Word build had live citations, no reference list, and a style dialog on
  the first Refresh. `build/zotero_word.lua`, run after it on a live build, now adds both: the
  bibliography field where the manuscript writes a `refs` div (or at the end), and the
  preferences for the target journal's `references.csl`. Verified in Word 16 with Zotero
  9.0.6 on a 57-reference manuscript: Refresh formatted every citation in the preset style
  without a dialog, filled the bibliography, and Add/Edit Citation worked on the document.
  (Narrative `@key` citations also produced no field at the time of the first note; that
  was fixed with `author-in-text: true` — see "The build" below.)
- **Zotero's local API (`/api/`) is disabled** on this machine — returns
  `403 Local API is not enabled`. Not needed: **Better BibTeX's JSON-RPC works** and
  returns CSL-JSON including citation keys.
- **Zotero replies HTTP/1.0 with a close-delimited body.** .NET's HTTP client rejects this
  (`response ended prematurely`); Python's `urllib` handles it. All Zotero access must go
  through Python, never PowerShell.
- **The agent tool sandbox blocks localhost.** Any step touching Zotero needs the sandbox
  disabled, which has consequences for how hooks are written and permissioned.
- **Never ask Better BibTeX for the whole library.** `item.search("")` serialises every item
  as CSL: 51 s for 4,688 items (Better BibTeX 9.0.64), against G7's 20 s budget, so G7 passed
  or failed on how busy Zotero was. G7 now asks `item.pandoc_filter` about the cited keys
  (0.2 s; an unresolvable key comes back with the number of items carrying it, 0 or a
  duplicate count) and finds pinned items with one condition search,
  `item.search([["extra", "contains", "Citation Key:"]])` (0.7 s).
- **A pinned key comes back as `citation-key: xyz`**, in the CSL `note`, although it is typed
  in Extra as `Citation Key: xyz`. `item.search` keeps that line; `item.pandoc_filter` and
  `item.export` strip it, so they cannot tell pinned from unpinned.
- **From Better BibTeX 8, every key is pinned and none is in Extra** (Zotero 9.0.6 with
  9.0.77, the athlete-leakage study, 2026-11-06). Its 8.0.0 changelog: "keys are always
  pinned now. Zotero doesn't have a place I can store whether a key is pinned or not." Every
  key is in Zotero's own Citation Key field, pinned from the menu or not, and Extra stays
  empty, so the Extra search found no pin at all and G7 failed every cited key. `api.ready`
  answered `{"zotero": "9.0.6", "betterbibtex": "9.0.77"}`, and the JSON export of an item
  (`item.export([key], "BetterBibTeX JSON")`) carries Better BibTeX's preferences under
  `config.preferences`, among them `resetKeyOnChange` (false there), under which a key is
  given anew when its item changes; 9.0.77 lists no `autoPinOverwrite`, the setting its
  8.0.38 changelog names. `lookup` takes every found key as pinned from 8 on unless
  `resetKeyOnChange` is true; a Better BibTeX that gives no version or no preferences is
  held to Extra, as before. Nothing here was probed with that preference on: that a key
  then changes is the preference's own description, not something seen; nor is any other
  setting read that renews keys, such as the `autoPinOverwrite` of 8.0.38. The export is
  asked of a key the user's own library resolved, since it names no library, and a timeout
  in it stops the Zotero side of G7 as a timeout of any other call does.
- **Word does not carry a paragraph's identifier when it cuts the paragraph** (Word 365,
  driven over COM on the example's build, 2026-09-24). The identifier is an empty bookmark,
  and Word leaves an empty bookmark where it stood. With Track Changes on, it stays in the
  moved-from copy; without, it moves onto the next paragraph. That is the first paragraph
  of what it cuts: the bookmarks of the paragraphs after it go with them (2026-09-28).
  Text pasted or typed at the
  start of a paragraph, Enter included, goes in behind that paragraph's bookmark. And
  pandoc's reference document sets `w:doNotTrackMoves`, so a move made with Track Changes on
  came back as a deletion and an unrelated insertion. See "A move, the way Word makes one".
- Environment: Zotero 9.0.6, Better BibTeX installed, `Zotero.dotm` in Word's STARTUP,
  pandoc 3.9.0.2, Word 16, R 4.3.3–4.6.0, Python 3.12.3.
