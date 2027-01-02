"""Which skill answers a finding, and which command does the work: `next`'s routing table.

A key is a finding code, or a prefix of codes where it ends in `-`. A code is looked up as
itself first, then by the longest prefix it begins with. A code that neither names goes to
its gate's skill, with `check` (`GATE_SKILLS`): it is never dropped, and the test that every
code the package reports is in this table, in `NO_ACTION` or in `NO_ROUTE`, says when one is
added without a route (tests/test_guide.py). Where a skill's description says it answers a
code, the code routes to that skill, and a test holds that as well. A code two contracts
raise is told apart by the file its finding names (`route_for`). What `audit` finds in a
paper that is in no project has routes of its own (`audited_route`).

`argv` is the command's words after the program's name, the project's folder left out: `next`
puts it where the command takes it. None where the skill does the work and no command does.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Any

from manuscript_guard.contracts.literature import ATTESTED_FILE, LEDGER_FILE
from manuscript_guard.findings import Finding
from manuscript_guard.gates.harvested import RECEIPT_CONTEXT
from manuscript_guard.literature.exceptions import FILE as EXCEPTIONS_FILE

if TYPE_CHECKING:
    from manuscript_guard.auditing.report import Item


@dataclass(frozen=True)
class Route:
    skill: str | None
    argv: tuple[str, ...] | None = None
    who: str = "agent"

    def as_dict(self) -> dict[str, Any]:
        """The route as the capabilities document and each finding's `--json` give it."""
        return {"skill": self.skill, "command": list(self.argv) if self.argv else None,
                "who": self.who}  # fmt: skip


#: What stops a gate from checking anything: tier 0.
CANNOT_CHECK = frozenset({"gate-errored", "manuscript-unreadable", "schema-violation",
                          "duplicate-key"})  # fmt: skip

#: The gates upstream first: what the others rest on, then what they read.
GATE_RANK = ("G0", "G1", "G12", "G2", "G3", "G7", "G8", "G8r", "G5", "G16", "G9", "G15",
             "G10", "G4", "G14", "G6", "G13", "G11", "BUILD")  # fmt: skip

#: The skill of each gate, for a code no route names: coarser than a code's own.
GATE_SKILLS = {
    "G0": "project-setup", "G1": "results-binding", "G2": "results-binding",
    "G3": "results-binding", "G4": "journal-profile", "G5": "reporting-checklist",
    "G6": "manuscript-writing", "G7": "literature-verify", "G8": "results-binding",
    "G8r": "reporting-checklist", "G9": "methods-writer", "G10": "figure-review",
    "G11": "review-panel", "G12": "analysis-plan", "G13": "reviewer-response",
    "G14": "manuscript-writing", "G15": "methods-writer", "G16": "results-binding",
    "BUILD": "project-setup", "REWORDED": "manuscript-writing", "PACKAGE": "submission-pack",
    "VERIFY": "results-binding",
}  # fmt: skip


def _all(skill: str | None, argv: tuple[str, ...] | None, *keys: str, who: str = "agent"
         ) -> dict[str, Route]:  # fmt: skip
    route = Route(skill, argv, who)
    return dict.fromkeys(keys, route)


#: The codes no command answers and whose finding's hint says what to do, which `next` then
#: gives with the action.
HINT_IS_THE_STEP = frozenset({"reference-uncited", "bib-entries-uncited", "r-emitter-older",
                              "r-package-older", "isbn-unconfirmed",
                              "identifier-key-unconfirmed"})  # fmt: skip

_VERIFY = ("verify",)
_BIND = ("bind",)

ROUTES: dict[str, Route] = {
    # -- what stops a gate --------------------------------------------------------------
    **_all("project-setup", ("check",), "gate-errored", "manuscript-unreadable",
           "schema-violation", "authors-incomplete", "two-formats", "other-format-file",
           "not-read-in-latex", "tex-", "pandoc-warning", "record-not-written",
           "rule-opens-a-block", "unclear-comment", "unclear-fence", "two-titles",
           "front-matter-unprinted"),
    # -- the plan, the data and the design ----------------------------------------------
    **_all("analysis-plan", None, "no-analysis-plan", "plan-", "planned-", "feasibility-not-run",
           "not-in-dictionary", "registration-", "control-", "held-out-", "first-reads-"),
    **_all("data-sources", None, "data-source-", "data-sources-schema",
           "custodian-rule-undeclared", "plan-source-unnamed", "data-statement-source-unnamed",
           "data-statement-route-differs", "dataset-not-chosen", "count-below-minimum",
           "count-recoverable", "restricted-input-tracked"),
    **_all("data-dictionary", None, "dictionary-", "plan-variable-undefined"),
    **_all("methods-review", None, "similar-", "appraisal-", "adopted-",
           "standard-redescribed"),
    # -- the results ----------------------------------------------------------------------
    **_all("results-binding", _VERIFY, "results-edited", "script-", "input-",
           "analysis-newer", "environment-changed", "no-digest", "no-results",
           "no-results-dir", "rerun-", "dataset-", "data-date-not-declared",
           "synthetic-input-quoted"),
    # R's emitter is installed by the person, in R; the hint has the command.
    **_all("results-binding", None, "r-emitter-older", "r-package-older", who="author"),
    # An output harvested is taken in again from the file; what the script writes is shown by
    # `verify`, and a site's receipt is the site's to write again (`verify --receipt SITE`).
    **_all("results-binding", ("harvest",), "harvested-output-"),
    **_all("results-binding", _VERIFY, "harvest-declared"),
    **_all("results-binding", None, "receipt-"),
    # A mean (SD) of skewed data: the script emits a median and IQR, or the reason.
    **_all("results-binding", None, "mean-sd-skewed"),
    # A key in a script is read from the environment instead, and revoked; a path on the
    # author's computer is named from the project's root (`gates/sent_scripts.py`).
    **_all("results-binding", None, "key-in-script", "absolute-path-in-script"),
    **_all("results-binding", None, "input-at-site", who="author"),
    # A run on the vault and its release are the person's, at a terminal (docs/vault.md).
    **_all("results-binding", None, "vault-", who="author"),
    **_all("results-binding", _BIND, "unclassified-number", "unresolved-binding",
           "unquoted-result", "typed-", "parameter-unread", "hand-authored-table",
           "value-splits-paragraph", "duplicate-quantity", "malformed-placeholder",
           "code-block-", "raw-block", "tex-in-the-text", "unplaced-table", "divergent-display",
           "figure-number-unbound", "figure-source-", "figure-script-ignores-results",
           "figure-render-unproven", "figure-not-inspectable", "figure-no-text-layer",
           "figure-unreadable", "figure-estimates", "figure-missing", "table-missing",
           "unit-differs-from-emitted", "comparison-contradicted",
           "estimate-outside-interval", "interval-",
           "threshold-undeclared", "prose-as-value", "quoted-alone",
           "project-exemption", "code-list-does-not-match", "composition-does-not-match",
           "unemitted-table-number", "relation-", "flow-broken", "declared-same-",
           "same-as-unresolved", "family-uncorrected", "p-against-interval",
           "ratio-interval-asymmetric", "spread-label-differs", "quality-not-run",
           "entry-unchecked", "rule-unchecked", "manuscript-empty", "p-decision-error",
           "p-inconsistent", "summary-not-reported", "discussion-not-reported",
           "discussion-in-supplement"),
    # A trial's table of baseline characteristics with P values: the script that emits it,
    # or the table typed, drops the column; no command does it.
    **_all("results-binding", None, "baseline-p-values"),
    # What the results' contract refuses is put right in the script that emits it, so `bind`
    # does nothing for it. The literature's own `duplicate-key` and `no-display` are told
    # apart by the file they name (`route_for`).
    **_all("results-binding", ("check",), "binding-in-table",
           "duplicate-key", "duplicate-table", "duplicate-step",
           "step-file-outside",
           "duplicate-model", "no-display", "variable-declared-twice", "bound-dangling",
           "bound-duplicated", "bound-uncheckable"),
    **_all("project-setup", ("check",), "front-matter-unreadable"),
    **_all("manuscript-writing", None, "front-matter-abstract"),
    # A range between two nums is the author's to read: `bind` has nothing to offer it.
    **_all("results-binding", ("check",), "num-range-covers"),
    **_all("results-binding", ("bind", "--pointers"), "pointer-", "display-not-cited",
           "cited-out-of-order", "ref-number-unknown", "caption-names-another"),
    **_all("results-binding", ("values",), "values-file-", "value-not-printable"),
    **_all(None, ("build",), "document-stale", "document-unstamped"),
    **_all("submission-pack", ("submit",), "pack-stale"),
    # What a covering letter says is its authors'.
    **_all("submission-pack", ("covering-letter",), "letter-", who="author"),
    # A live build cannot print what a file's `nocite` names; the offline build does.
    **_all(None, ("build", "--offline"), "nocite-not-live"),
    # The journal's own LaTeX template is the author's to give the `nocite-ids` block.
    **_all("journal-profile", None, "nocite-not-in-template"),
    # -- the prose ------------------------------------------------------------------------
    **_all("manuscript-writing", None, "summary-claim-stronger"),
    **_all("manuscript-writing", None, "ai-", "vague-attribution", "model-artefact",
           "revision-residue", "zero-width-in-word", "abbreviation-", "term-avoided",
           "vocabulary-conflict",
           "spelling-", "notation-", "code-name-in-prose", "recycled-",
           "earlier-output-not-compared", "no-headings",
           "fact-", "order-changed", "sign-lost", "sign-moved", "sign-new", "sign-unsure",
           "verbatim-",
           "claim-", "significance-beyond-interval", "no-effect-from-interval", "file-lost",
           "file-new"),
    **_all("methods-writer", ("methods",), "methods-", "method-", "quality-not-reported"),
    # The RRIDs the Methods type: `lookup --resources` asks the resolver, and Cellosaurus for a
    # cell line; a problematic line or an unknown RRID is put right in the Methods.
    **_all("methods-writer", ("lookup", "--resources"), "rrid-", "cell-line-problematic"),
    **_all("methods-writer", ("models",), "model-", "models-on-different-rows", "variable-",
           "typed-model-kind", "poisson-binary-variance", "unit-rows-independent"),
    # G12's, of the Methods: each package the analysis uses, named there and cited.
    **_all("methods-writer", None, "software-unnamed", "software-uncited"),
    # An analysis the Results name and the Methods never do: the Methods say what it is.
    **_all("methods-writer", None, "analysis-not-in-methods"),
    # -- the literature -------------------------------------------------------------------
    **_all("literature-verify", None, "literature-source-missing", "quote-",
           "value-not-in-quote", "quotation-", "statements-without-passage",
           "judgement-not-human", "attestation-", "source-unreadable", "unused-literature",
           "literature-read-by-analysis",
           "value-from-abstract", "no-reference-source", "zotero-unreadable",
           "pinning-unchecked", "no-live-citations", "citations-not-live", "citation-",
           "identifier-key-"),
    **_all("literature-verify", ("passages",), "passage-"),
    # A quote recorded as a table's row: its label, its column's heading, its value once.
    **_all("literature-verify", None, "row-not-in-quote", "column-not-in-source",
           "value-twice-in-row"),
    # A recorded copy kept out of git: the command takes again a copy it took; one the author
    # saved by hand comes from whoever saved it, as the finding's hint says.
    **_all("literature-verify", ("sync-sources",), "literature-source-not-here"),
    # A cited work neither stored nor excepted: the command takes what it can, and the skill
    # says how to get the rest by hand or write why it cannot be had. An exception whose
    # stand-in is missing, or that names a work no longer cited, is put right in the file.
    **_all("literature-verify", ("sync-sources",), "source-not-gathered"),
    **_all("literature-verify", None, "source-exception-stand-in-missing",
           "source-exception-stored", "source-exception-uncited"),
    # Only the person who says a cited work cannot be had signs its exception.
    **_all("literature-verify", None, "source-exception-unsigned", who="author"),
    # The sentence is reworded, hedged or given a study that can show the effect: no command.
    **_all("literature-verify", None, "effect-claim-weak-source"),
    **_all("literature-verify", ("lookup",), "reference-", "lookup-", "doi-unregistered",
           "pmid-", "preprint-", "pages-placeholder", "identifier-malformed"),
    # An identifier key with no entry, and the entries `lookup` writes: it looks the key up,
    # or asks again for an answer that did not come, and writes the entries again.
    **_all("literature-verify", ("lookup",), "identifier-key-not-looked-up",
           "identifier-key-unwritten", "identifier-entries-stale"),
    # A book's entry from one catalogue's word is held against the book itself: its hint is
    # the step (`HINT_IS_THE_STEP`).
    **_all("literature-verify", None, "isbn-unconfirmed"),
    # An identifier key no person has confirmed names the work cited: a passage the agent may
    # record, or a co-author's answer or an author's sign-off, which its hint names.
    **_all("literature-verify", None, "identifier-key-unconfirmed"),
    # None is answered by asking the registries. An entry no key points to may be a work the
    # text cites in words, which `sync-bib` would drop, so no command is offered and its hint
    # is the step (`HINT_IS_THE_STEP`), for one entry or in one note for a file's; the other
    # two are put right in Zotero.
    **_all("literature-verify", None, "reference-uncited", "bib-entries-uncited",
           "reference-duplicate", "reference-title-duplicate"),
    # A later version, a correction, a number quoted from a review: what the registries said
    # is read, and the citation or the quote is put right in Zotero and the ledger.
    **_all("literature-verify", None, "reference-updated", "reference-corrected",
           "number-from-secondary-source"),
    # Whether a cited work is still the one to cite: `references` lists the claims, runs the
    # searches, explains an entry and files a reading.
    **_all("literature-currency", ("references",), "currency-"),
    # A claim of novelty or absence: `references --novelty` marks it and `--search` runs and
    # records the search for the earlier study, as the same skill says.
    **_all("literature-currency", ("references",), "novelty-"),
    # The topics the paper means to cover: the list, how each ended, and those a reviewer says
    # are missing (`literature/topics.yaml`).
    **_all("literature-topics", None, "topic-", "topics-not-kept"),
    # The searches it rests on, each run filed with what it brought (`literature/searches.yaml`).
    **_all("literature-topics", ("record", "search"), "search-record-edited",
           "search-count-mismatch"),
    # A reply in Word to a proposal's comment is filed by `import` and read by
    # `references --assess`, as the word-roundtrip skill says.
    **_all("word-roundtrip", ("references",), "currency-reply-missing",
           "currency-reply-quote-not-found"),
    **_all("related-outputs", ("related",), "related-"),
    # -- figures --------------------------------------------------------------------------
    **_all("figure-review", None, "figure-unreviewed", "figure-review-", "figure-alt-",
           "figure-outside-project", "figure-on-another-computer"),
    # A placed figure whose numbers are not traced: rendered from the analysis and bound.
    **_all("results-binding", None, "figure-untraced"),
    **_all("figure-design", ("palettes",), "figure-colours-", "figure-greyscale-confused",
           "figure-file-size", "figure-font-", "figure-format", "figure-height",
           "figure-resolution", "figure-shrinks", "figure-text-clipped", "figure-text-small",
           "figure-line-thin", "legend-words"),
    # Bars of means with no points: the skill advises points over the summary.
    **_all("figure-design", None, "figure-bars-"),
    # -- the journal and the checklist ----------------------------------------------------
    **_all("journal-profile", ("journal",), "journal-", "no-journal-chosen",
           "over-journal-limit", "near-journal-limit", "missing-", "abstract-headings-missing",
           "abstract-not-found", "data-statement-forbidden", "data-identifier-missing",
           "data-link-temporary", "data-doi-uncited", "pointer-form-unread", "english-variant-",
           "shortlist-", "latex-"),
    **_all("journal-profile", ("style",), "journal-style-"),
    # A box the journal prints beside the abstract, held to the profile's rule for it, and
    # the graphical abstract it asks for: the skill reads the rule and says what to write.
    **_all("journal-profile", ("check",), "box-", "graphical-abstract-missing"),
    **_all("reporting-checklist", ("checklist",), "checklist-", "guideline-",
           "reporting-guideline-for-design"),
    # -- the panel, the co-authors and the journal's reviewers -----------------------------
    **_all("review-panel", ("review",), "no-review", "panel-misnamed", "review-", "reading-",
           "open-major-finding", "rounds-outstanding", "round-", "duplicate-reader",
           "duplicate-reading", "duplicate-reviewer", "figures-not-seen",
           "provider-not-authorised", "finding-unanchored"),
    **_all("review-panel", ("review", "--design"), "design-"),
    # The sentences are listed by `explain <file>`, and the skill says how a reader is sent them.
    **_all("review-panel", None, "interpretation-sentences", "interpretation-unread"),
    # What `review --report-check` says of a reviewer's report, never `check`'s: the skill's
    # page on the report says how each is answered.
    **_all("review-panel", None, "report-"),
    # A caption that points at a line it never names: the figure's marks are said in it.
    **_all("figure-review", None, "caption-line-unnamed"),
    **_all("reviewer-response", ("respond",), "point-unanswered", "claimed-change-",
           "anchor-unrecorded", "quoted-text-", "submitted-copy-", "response-",
           "reply-unbound-number"),
    **_all("word-roundtrip", None, "comment-unanswered", "comments-", "docx-unreadable"),
    # -- what is sent ---------------------------------------------------------------------
    **_all("submission-pack", ("package",), "package-"),
    # Said by `deposit` itself, which takes a target and a bundle; a custodian signs off.
    **_all("submission-pack", None, "deposit-"),
    **_all("submission-pack", None, "deposit-not-authorised", who="author"),
    # Published by a person at a terminal: the hook refuses `deposit --publish` to an agent.
    **_all("submission-pack", None, "deposit-unpublished", who="author"),
    # The DOI is put right in paper.yaml, as the receipt has it: not by writing the package
    # again, which `package-` would offer.
    **_all("submission-pack", None, "package-doi-test-prefix", "deposit-doi-differs"),
    **_all("submission-pack", ("build",), "blind-document-names-author",
           "blind-document-family-name"),
    # The pack's main document in a format the journal does not take: the skill says which
    # route makes the one it does (`submit --latex`, or the .docx saved as PDF from Word).
    **_all("submission-pack", None, "main-document-format"),
    # Taken out of the source, its raw Word markup or the reference document, and built again.
    **_all("submission-pack", ("build",), "document-hides-text", "document-addresses-a-model",
           "document-unread-for-hidden-text"),
    **_all("submission-pack", None, "approval-", who="author"),
    # The AI-use statement, drafted from what the records show; the skill asks the author
    # for what no record can (`authors.yaml`, `ai_use`). Before `ai-`, the writing's.
    **_all("submission-pack", ("review", "--ai-use"), "ai-use-"),
    # The toolkit's own reference, which the author adds where they keep theirs.
    **_all("submission-pack", ("cite",), "toolkit-entry-missing", who="author"),
    **_all("submission-pack", ("sync-bib",), "toolkit-entry-outdated"),
    # The declarations held to authors.yaml: the statement is written, or the record put
    # right, each author's own entries asked of them, as the setup skill has the author fill
    # authors.yaml. No command fixes either.
    **_all("project-setup", None, "funding-", "interests-", "ethics-approval-", "credit-"),
    # A statement every paper makes, missing: drafted from authors.yaml, what it lacks asked of
    # the authors; and a heading with nothing under it, written or taken out.
    **_all("submission-pack", None, "declaration-missing"),
    # What an audited paper's statements say, whatever the journal (`auditing.statements`):
    # one still to come, a deposit promised and not named, one printed twice. The skill says
    # what a statement holds when it is sent.
    **_all("submission-pack", None, "statement-placeholder", "data-deposit-promised",
           "statement-printed-twice"),
    # What an audit asks the author: a number of the Abstract found only where the paper
    # reports nothing, a Background figure given nowhere, no Abstract or no Results found
    # (`auditing.abstract`), a P or a share that may be an adjusted one (`auditing.adjusted`);
    # and a heading named with `--results` that is not read as the Results. The skill puts
    # each to the author as it is written, and never chooses the heading (its step 2).
    **_all("paper-audit", None, "question-number-only-in", "question-background-unsourced",
           "question-no-abstract", "question-no-results", "question-p-adjusted",
           "question-p-one-sided", "question-share-weighted", "results-heading-unmatched",
           "results-heading-not-read", who="author"),
    # What an audit says of its own (`auditing.report`), by the step of the skill that says
    # what to do about it. Step 1: what the paper is held to, and the rows named.
    **_all("paper-audit", None, "output-not-read", "whole-numbers-unfound", "binary-unfound",
           "non-negative-unfound"),
    # Step 2: what could not be read or was passed over, what `--dry-run` would send, and a
    # registry that did not answer.
    **_all("paper-audit", None, "unreadable", "nothing-read", "passed-over", "would-ask",
           "registration-would-ask", "lookup-unanswered", "title-search-unanswered"),
    # Step 3: the Arithmetic, the Abstract against the Results, the reference list held to
    # its citations, and what is found only as a rounding or a percentage.
    **_all("paper-audit", None, "sum-off", "over-header-n", "does-not-fit", "sd-not-possible",
           "binary-not-possible", "flow-note", "abstract-conflict", "abstract-rounded",
           "abstract-not-compared", "found-only-as-a-rounding", "found-only-as-a-percentage",
           "citation-beyond-list", "citation-not-listed", "entry-never-cited"),
    # Step 4: a number in no output, and the ranges no number was read in.
    **_all("paper-audit", None, "not-found", "not-found-in-a-name",
           "not-found-on-a-reference-line", "not-audited"),
    # What only the authors can answer, put to them in its exact words (`ask-authors`).
    **_all("project-setup", None, "author-question-open", who="author"),
    **_all("manuscript-writing", ("check",), "section-empty"),
    # -- what is said of the paper outside it ---------------------------------------------
    # `communicate check` says these, never `check`: the text, the brief or the graphical
    # abstract is put right and the check run again, as the research-communication skill
    # says. The paper's DOI is asked of Crossref again, and the embargo waited out.
    **_all("research-communication", ("communicate", "check"), "comm-", "brief-"),
    **_all("research-communication", ("lookup", "--paper"), "comm-doi-unknown",
           "comm-doi-title-differs", "comm-doi-not-looked-up"),
    **_all("research-communication", ("communicate", "status"), "comm-embargo"),
    # -- what only a named person may do ----------------------------------------------------
    # Last, so that each overrides its prefix: an agent may draft, and only the person the
    # hint names signs, judges, attests, approves or reads. An agent that wrote the name
    # would pass the gate with no person behind it.
    **_all("literature-verify", None, "attestation-not-human", "attestation-thin",
           "attestation-unsigned", "judgement-not-human", who="author"),
    # A proposed change to a citation is answered by a person, and only a person overrules
    # the rules (`references --refuse`, or `by` and `why` in literature/currency.yaml).
    **_all("literature-currency", ("references",), "currency-change-unanswered",
           "currency-decision-not-human", who="author"),
    # What the paper leaves out is its authors' to decide.
    **_all("literature-topics", None, "topic-decision-not-human", who="author"),
    # A refusal from a reply is a person's of authors.yaml, under their name.
    **_all("word-roundtrip", ("references",), "currency-reply-not-a-person", who="author"),
    **_all("methods-review", None, "similar-decision-not-human", who="author"),
    **_all("data-sources", None, "data-source-not-a-person", who="author"),
    **_all("review-panel", None, "design-override-unsigned", "figures-not-seen", who="author"),
    **_all("journal-profile", None, "journal-manual-unsigned", who="author"),
    # That a rule is the journal's for this paper is a person's to say, an author or not, and the
    # finding's hint has the command they run at a terminal.
    **_all("journal-profile", None, "journal-rule-unconfirmed", who="author"),
    # A reviewer's or a co-author's finding left as it stands records who decided
    # (`overridden_by`, the manifest's `decided_by`): the decision is the author's.
    **_all("word-roundtrip", None, "comment-unanswered", who="author"),
    **_all("review-panel", ("review",), "open-major-finding", who="author"),
    **_all("review-panel", ("review", "--design"), "design-major-open", who="author"),
    # A co-author's flag is closed by the text or code put right and their later answer:
    # the author settles it with them, and the recap shows what each flag says.
    **_all("co-author-checking", ("checker", "recap"), "coauthor-flag-open", who="author"),
}

#: The codes whose answer is a person's own attestation, judgement, approval, reading or
#: sign-off, or a decision to leave a finding as it stands: each routes with
#: `who="author"`, and a test holds the list to that.
PERSON_ONLY = frozenset({
    "attestation-not-human", "attestation-thin", "attestation-unsigned", "judgement-not-human",
    "currency-change-unanswered", "currency-decision-not-human", "currency-reply-not-a-person",
    "similar-decision-not-human", "data-source-not-a-person", "design-override-unsigned",
    "figures-not-seen", "journal-manual-unsigned", "approval-missing", "approval-stale",
    "comment-unanswered", "open-major-finding", "design-major-open",
    "source-exception-unsigned", "topic-decision-not-human", "journal-rule-unconfirmed",
})  # fmt: skip

#: A code both the literature's contract and the results' raise. The literature's names its
#: ledger or attested.yaml, and is put right there; the results' is put right in the script.
_LITERATURE_FILES = frozenset({LEDGER_FILE, ATTESTED_FILE, EXCEPTIONS_FILE})
LITERATURE_ROUTES = {
    "duplicate-key": Route("literature-verify", ("check",)),
    "no-display": Route("literature-verify", ("check",)),
}

#: What answers a finding of a paper `audit` read, which is in no project: the skill that reads
#: the audit's report, whose first step asks whether the paper came to the person in confidence.
#: Never the route its code has in a project, whose skill and command act on that project.
AUDITED = Route("paper-audit")
#: And a question of the audit's, which the author answers.
AUDIT_ASKS = Route("paper-audit", who="author")

#: What `compare` says of two versions of someone else's paper, to its editor or referee: facts
#: in its own report, which `check` and `next` never see and the author has nothing to do about.
_COMPARED = frozenset({
    *(f"{part}-{what}" for part in ("section", "table", "figure")
      for what in ("same", "changed", "new", "gone")),
    "fact-changed", "fact-gone",
    "section-moved", "table-not-read", "version-not-numbered", "version-read", "file-read",
    "quotation-unpaired",
    # And of a LaTeX version's own commands and displayed formulas (`comparing.commands`).
    "command-changed", "section-command", "section-formula", "table-command", "figure-command",
    "version-commands",
    # And of a version that is a PDF (`auditing.pdf`).
    "version-pdf", "displays-not-compared", "tables-read-as-prose",
    # And of the authors' letter and the referee's own comments (`comparing.letters`).
    "quote-new-in-v2", "quote-of-v1", "quote-of-your-comments", "named", "comment-named",
    "comment-quote-unchanged", "comment-quote-changed", "comment-quote-gone",
    "comment-quote-in-v2", "comment-quote-in-neither",
})  # fmt: skip

#: Codes that ask something of whoever reads the report, and that no skill and no command
#: answers: said with no route, never with one a prefix gives by accident. Most are an editor's
#: or a referee's, of someone else's paper, which no agent may be given to read (the
#: paper-audit skill's step 0).
NO_ROUTE = frozenset({
    # `audit --journal`, `--design` and `--cited`: what a document holds besides its text, the
    # authors not looked for, a claim of a cause, and what was not read for it.
    "document-holds", "document-unreadable", "authors-not-looked-for",
    "causal-word-observational", "causal-words-not-read", "baseline-tables-not-read",
    "cited-not-listed",
    # `compare`: a quotation of the letter that is not what it says it is, and a comment that
    # nothing in the paper could be matched to.
    "quote-in-neither", "quote-in-v1-already", "comment-not-matched",
    # A reference to check by hand, which no registry was asked of or has by its title.
    "not-found-by-title", "found-twice-by-title", "title-not-searchable", "reference-not-sorted",
    # The writing and the language of an audited paper not read, with why.
    "gates-not-run",
})  # fmt: skip

#: Codes that are only ever said as a note and ask nothing: no action is built for them,
#: and the test that every code is routed takes them as answered.
NO_ACTION = frozenset({"plan-complete", "reference-found", "pointers-unchecked",
                       # The build's note that it added the toolkit's own reference.
                       "toolkit-entry-added",
                       # The build's note that citeproc formats a paper that cites a work
                       # by its identifier.
                       "citations-by-citeproc",
                       "tex-not-judged", "tex-words-not-read",
                       # What `audit` passed over for its list of journals' style guides
                       # (`auditing.undefined`): a note in its own report, never `check`'s.
                       "abbreviations-passed-over",
                       # A kind of an audited paper's tables or figures its legends do not
                       # number (`auditing.displays`): a note in the audit's own report, which
                       # a project's bindings never give.
                       "displays-not-counted",
                       # What an audit read and found, and what it could hold to nothing
                       # (`auditing.report`, `auditing.spreads`, `auditing.skew`).
                       "headings-read", "looked-up", "abstract-found", "mean-not-assessable",
                       "non-negative-unread",
                       # On an answer given: the paper's own heading taken over it, a heading
                       # read as the Results as it was given.
                       "abstract-answer-contradicted", "results-heading-reports-nothing",
                       # What `audit` counts and lists for an editor, and accuses nobody of.
                       "self-citation-read", "self-citation-author", "self-citation-journal",
                       "self-citation-not-counted", "document-person", "cited-written",
                       "journal-not-main-document",
                       # And of a PDF's reference list (`auditing.references`).
                       "identifier-not-sent", "entries-not-told-apart",
                       "not-found-as-printed", *_COMPARED})  # fmt: skip


#: A finding of a run at the site that holds the data: answered there, by a new run and its
#: receipt, which nothing at the centre runs (`gates/harvested.py`).
_AT_SITE = RECEIPT_CONTEXT
SITE_ROUTE = Route("results-binding", None, who="author")


def route_of(code: str) -> Route | None:
    """The route for `code`: its own, else the longest prefix it begins with; none for what
    only `compare` says, nor for what nothing answers, whatever it begins with."""
    if code in ROUTES:
        return ROUTES[code]
    if code in _COMPARED or code in NO_ROUTE:
        return None
    prefixes = [key for key in ROUTES if key.endswith("-") and code.startswith(key)]
    return ROUTES[max(prefixes, key=len)] if prefixes else None


def route_for(finding: Finding) -> Route | None:
    """The route for a finding: the literature's where its code is one the literature and
    the results both raise and it names a literature file, else its code's."""
    if (finding.context or "").startswith(_AT_SITE):
        return SITE_ROUTE
    named = Path(finding.path).name if finding.path is not None else None
    if finding.code in LITERATURE_ROUTES and named in _LITERATURE_FILES:
        return LITERATURE_ROUTES[finding.code]
    return route_of(finding.code)


def said_route(finding: Finding) -> dict[str, Any] | None:
    """A finding's route as its `--json` gives it, or none (`Route.as_dict`)."""
    route = route_for(finding)
    return None if route is None else route.as_dict()


def audited_route(item: Item) -> dict[str, Any] | None:
    """The route of an item of `audit`'s report, as its `--json` gives it: none where it asks
    nothing or nothing answers it. A report on a paper read in confidence gives no item one
    (`AuditReport.in_confidence`), nor does a comparison."""
    if item.code in NO_ACTION or item.code in NO_ROUTE:
        return None
    if item.question:
        return AUDIT_ASKS.as_dict()
    # The audit's own code says whose it is: a heading named with `--results` is the author's.
    own = ROUTES.get(item.code)
    return (own if own is not None and own.skill == AUDITED.skill else AUDITED).as_dict()
