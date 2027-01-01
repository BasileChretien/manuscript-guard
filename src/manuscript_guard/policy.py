"""Which gates bind, at which point in the work.

A paper is not written in one pass, and a checker that demands everything from the first
day is a checker that gets switched off on the second. Someone still writing the analysis
should not be told the figures are unreviewed and no journal has been chosen; those are true
and useless.

So each finding declares the **stage at which it starts to matter**. Before that stage it is
reported and demoted; from that stage on it fails. The stage comes from `paper.yaml`, or
from `--stage` for a one-off run.

Two rules keep this from becoming a way to hide problems.

**Nothing is skipped.** Every gate runs at every stage; only severity changes. A deferred
finding is still printed, still counted, and the summary says how many are waiting and for
what. A check that quietly stopped looking would be worse than no check.

**Unlisted codes always bind.** A finding this table does not know about is a failure at
every stage. Adding a gate cannot accidentally make it optional; the author of the gate has
to decide, in this file, when it should start to matter.
"""

from __future__ import annotations

from dataclasses import replace

from manuscript_guard.contracts import ContractError
from manuscript_guard.contracts.project import PAPER_FILE
from manuscript_guard.findings import FAIL, INFO, Report
from manuscript_guard.said import ours, say

DESIGN = "design"
ANALYSIS = "analysis"
DRAFTING = "drafting"
INTERNAL_REVIEW = "internal-review"
SUBMISSION = "submission"

STAGES = (DESIGN, ANALYSIS, DRAFTING, INTERNAL_REVIEW, SUBMISSION)

DESCRIPTIONS = {
    DESIGN: "writing the analysis plan; no analysis or manuscript yet",
    ANALYSIS: "writing and running the analysis; the manuscript can wait",
    DRAFTING: "writing the manuscript against results that exist",
    INTERNAL_REVIEW: "draft complete; panels, checklists and the journal's rules apply",
    SUBMISSION: "the version you send anywhere",
}

# When each finding starts to fail. Everything not listed fails from the beginning.
BINDS_AT = {
    # -- the communicate group ----------------------------------------------------
    # `communicate check` reads no stage: a post, a summary or a graphical abstract is held to
    # the paper whenever it is written, since it is read outside the team the day it is
    # shared. Each code is listed where an unlisted one binds, so that the decision is
    # written down (`communicate/checking.py`); its warnings stay warnings, the words that
    # read as the paper being out among them (`comm-status-words`, Basile, 2026-10-29). A
    # text shared before the embargo lifts, or an upload the journal's sharing policy does
    # not allow or does not record, fails whenever it is written, as the rest do; the paper's
    # DOI unknown to Crossref, or another title, only warns.
    **dict.fromkeys(
        (
            "comm-embargo", "comm-sharing-not-allowed", "comm-sharing-unknown",
            "brief-invalid", "brief-missing", "brief-quote-not-in-source",
            "comm-binding-unknown", "comm-not-reported", "comm-number-unbound",
            "comm-primary-missing", "comm-claim-unanchored", "comm-anchor-unknown",
            "comm-fact-not-in-source", "comm-claim-stronger", "comm-claim-moved",
            "comm-limitation-dropped", "comm-status-ahead", "comm-doi-malformed",
            "comm-front-matter", "comm-over-limit", "comm-ga-stale",
            "comm-ga-text-not-in-statement", "comm-ga-unreadable",
        ),
        DESIGN,
    ),  # fmt: skip
    # -- analysis ---------------------------------------------------------------
    # Results must be trustworthy as soon as they exist. Their *existence* is a drafting
    # requirement, not an analysis one: results appear at the end of the analysis stage,
    # not at its start.
    "input-missing": ANALYSIS,
    "input-changed": ANALYSIS,
    "script-missing": ANALYSIS,
    "script-newer": ANALYSIS,
    "results-edited": ANALYSIS,
    # An output harvested is held as an input is, and a site's receipt as a results file is:
    # changed or gone since the harvest, the results are not the output's or the site's run.
    "harvested-output-changed": ANALYSIS,
    "harvested-output-missing": ANALYSIS,
    "receipt-changed": ANALYSIS,
    "receipt-output-mismatch": ANALYSIS,
    # A dataset dated as extracted on one day, and the results computed from other data.
    "dataset-pin-mismatch": ANALYSIS,
    "dataset-read-differs": ANALYSIS,
    "dataset-value-unrecorded": ANALYSIS,
    "no-digest": ANALYSIS,
    # A parameter the analysis declares and never reads is wrong as soon as it is written.
    "parameter-unread": ANALYSIS,
    # So is arithmetic the analysis declares and its own numbers break. A relation naming a
    # key may wait for the other script to run, as a binding waits for its key.
    "relation-broken": ANALYSIS,
    "flow-broken": ANALYSIS,
    "relation-unresolved": DRAFTING,
    # A model that is the wrong model is wrong as soon as it is fitted.
    "model-variable-undeclared": ANALYSIS,
    "model-outcome-kind": ANALYSIS,
    "model-categories-as-number": ANALYSIS,
    "model-binary-as-number": ANALYSIS,
    "model-level-undeclared": ANALYSIS,
    "model-reference": ANALYSIS,
    "model-not-converged": ANALYSIS,
    "model-empty-level": ANALYSIS,
    "variable-level-undeclared": ANALYSIS,
    "variable-not-binary": ANALYSIS,
    # A methods review is a design record, read while the plan is written; the plan built on
    # it is frozen at the first results, and from then a passage not in its study, or a
    # decision a model signed, fails (Basile, 2026-10-21).
    "similar-passage-not-in-source": ANALYSIS,
    "similar-decision-not-human": ANALYSIS,
    # -- drafting ---------------------------------------------------------------
    # Numbers in prose only exist once there is prose.
    "no-results-dir": DRAFTING,
    "no-results": DRAFTING,
    # A manuscript folder with nothing in it the gates read: from the stage there is prose.
    "manuscript-empty": DRAFTING,
    "authors-incomplete": DRAFTING,
    "unclassified-number": DRAFTING,
    # A count the custodian forbids may be read inside the team; not outside it, which a
    # panel sent to a model provider already is.
    "count-below-minimum": INTERNAL_REVIEW,
    # Results from the data held in the vault that no person released: copied from its
    # outbox by hand, edited since, or from a run outside `vault run`. A warning before, as
    # G1 says it (`gates/vault.py`), and a failure where a small count would be one.
    "vault-result-unreleased": INTERNAL_REVIEW,
    # From data other than those registered, or a file the registry does not name: the
    # results are not from the data the paper says, at every stage.
    "vault-input-changed": DESIGN,
    "vault-input-unregistered": DESIGN,
    # A count held back that a total beside it gives away is printed all the same. It fails
    # only where the analysis declares the total a sum; a table's total read from its label
    # is a warning, and warnings bind at no stage (Basile, 2026-10-29).
    "count-recoverable": INTERNAL_REVIEW,
    # A minimum or a ban on sending that the record of data sources holds and paper.yaml
    # does not declare: the check above never runs. Said as a warning before (gates/
    # data_sources.py), and failing where the count would.
    "custodian-rule-undeclared": INTERNAL_REVIEW,
    "code-block-text-number": DRAFTING,
    "raw-block": DRAFTING,
    # TeX in the text that the Word writer leaves out, and words that pandoc takes for HTML.
    # Pandoc is asked for it, and what it takes is a number as often as not: it binds with
    # the numbers.
    "tex-in-the-text": DRAFTING,
    "hand-authored-table": DRAFTING,
    "malformed-placeholder": DRAFTING,
    "unresolved-binding": DRAFTING,
    # A ref the build cannot number: it would print nothing where a pointer stands.
    "ref-number-unknown": DRAFTING,
    "pointer-form-unread": DRAFTING,
    "unquoted-result": DRAFTING,
    # A LaTeX document's values file: a PDF compiled from a stale one shows old numbers.
    "values-file-missing": DRAFTING,
    "values-file-stale": DRAFTING,
    "value-not-printable": DRAFTING,
    "typed-parameter": DRAFTING,
    "typed-software-version": DRAFTING,
    "typed-dictionary-release": DRAFTING,
    "typed-model-kind": DRAFTING,
    "unplaced-table": DRAFTING,
    # Figures are still being redrawn while the text is drafted; their numbers must
    # nevertheless be real from the moment they are rendered.
    "figure-number-unbound": DRAFTING,
    "figure-on-another-computer": DRAFTING,
    "figure-source-text-number": DRAFTING,
    "figure-source-hardcoded-data": DRAFTING,
    "figure-source-unclassified-number": DRAFTING,
    "figure-script-ignores-results": DRAFTING,
    # Alternative text is read as prose is: a number in it is a result or a convention, and
    # a binding in it prints a value.
    "figure-alt-number": DRAFTING,
    "figure-alt-binding": DRAFTING,
    # A quoted source has to be a real source as soon as it is quoted.
    "quote-not-in-source": DRAFTING,
    "value-not-in-quote": DRAFTING,
    "literature-source-missing": DRAFTING,
    # A note, at every stage: a recorded copy kept out of git and not on this computer, as in
    # CI (Basile, 2026-10-20). Listed so that its stage is written down if it ever fails.
    "literature-source-not-here": DRAFTING,
    # The same, for the other readers of a copy (Basile, 2026-11-05).
    "related-source-not-here": DRAFTING,
    "passage-not-here": DRAFTING,
    "similar-passage-not-here": DRAFTING,
    "quotation-not-here": DRAFTING,
    "attestation-not-human": DRAFTING,
    # Drafted by an agent and waiting for the person who read the source to sign it (HTA B1).
    "attestation-unsigned": DRAFTING,
    # So does a passage recorded as a cited work's words, and only a person judges one.
    "passage-not-in-source": DRAFTING,
    "judgement-not-human": DRAFTING,
    "citation-unresolved": DRAFTING,
    # A DOI, PMID, arXiv identifier or ISBN cited as the key, malformed or cut short where
    # pandoc ends a plain key: pandoc finds no entry for it, or prints part of it as text.
    "identifier-key-malformed": DRAFTING,
    "identifier-key-cut": DRAFTING,
    # One whose identifier holds a character pandoc cannot read in a `.bib` key: no entry can
    # be written under it, and the build would read none of references.bib.
    "identifier-key-unreadable": DRAFTING,
    # One biber cannot read, where it reads references.bib: the LaTeX build cites nothing.
    "identifier-key-latex": DRAFTING,
    # An identifier key with no entry: never looked up, or looked up and no entry could be
    # written; and the written entries not what the records write.
    "identifier-key-not-looked-up": DRAFTING,
    "identifier-key-unwritten": DRAFTING,
    "identifier-entries-stale": DRAFTING,
    # A book's entry written from one catalogue's word: the author holds it against the book
    # before the co-authors read the draft.
    "isbn-unconfirmed": INTERNAL_REVIEW,
    # An identifier key's written entry no person has confirmed is the work cited: a passage,
    # a co-author's "ok" or an author's sign-off, before the paper is sent.
    "identifier-key-unconfirmed": SUBMISSION,
    # Model artefacts are never acceptable in text anyone will read.
    "model-artefact": DRAFTING,
    # A cited work with neither a stored copy nor an exception that counts, an exception no
    # person signs, or one whose stand-in is not there: G7 notes it while the paper is drafted,
    # warns at internal review, when the co-authors' pages go out, and fails at submission
    # (Basile, 2026-12-11).
    **dict.fromkeys(
        ("source-not-gathered", "source-exception-unsigned",
         "source-exception-stand-in-missing"),
        SUBMISSION,
    ),  # fmt: skip
    # A cited work that was retracted is not evidence, whatever stage the draft is at,
    # and a record edited by hand may be hiding one.
    "reference-retracted": DRAFTING,
    "lookup-record-edited": DRAFTING,
    # So is one a currency decision keeps or proposes; and the records it rests on are the
    # tool's, a quote is the work's words, and only the rules or a named person decide.
    "currency-candidate-retracted": DRAFTING,
    "currency-record-edited": DRAFTING,
    "currency-reading-invalid": DRAFTING,
    "currency-quote-not-found": DRAFTING,
    "currency-decision-mismatch": DRAFTING,
    "currency-decision-not-human": DRAFTING,
    # An answer from a reply in Word rests on the reply as filed, its words and its author.
    "currency-reply-missing": DRAFTING,
    "currency-reply-quote-not-found": DRAFTING,
    "currency-reply-not-a-person": DRAFTING,
    # What a registry said is not the author's to edit, as a lookup's is not.
    "registration-record-edited": DRAFTING,
    # An earlier output's numbers are compared as they were copied or quoted: a copy edited
    # by hand, or a quote not in its source, compares an invented number.
    "related-snapshot-edited": DRAFTING,
    "related-source-missing": DRAFTING,
    "related-quote-not-in-source": DRAFTING,
    "related-value-not-in-quote": DRAFTING,
    # -- internal review --------------------------------------------------------
    # The draft is finished; now it is held to the journal's rules and read properly.
    "figure-unreviewed": INTERNAL_REVIEW,
    "figure-review-stale": INTERNAL_REVIEW,
    "figure-review-incomplete": INTERNAL_REVIEW,
    "figure-review-check-failed": INTERNAL_REVIEW,
    "figure-review-concerns": INTERNAL_REVIEW,
    "figure-review-finding": INTERNAL_REVIEW,
    # An answer in the author's reply to a figure review that names no finding of it.
    "figure-review-reply-unmatched": INTERNAL_REVIEW,
    # A figure with no alternative text is a note while drafting and a warning from internal
    # review (`gates/figure_alt.py` reads the stage); it fails only at submission, and only
    # where the journal's profile requires one.
    "figure-alt-missing": SUBMISSION,
    # A claim in scope with no decided entry is a note while drafting and a warning from
    # internal review; it fails at submission only where paper.yaml sets `references.currency:
    # required`. A search older than six months, and a proposed change nobody answered, warn
    # until submission (`gates/currency.py` reads the stage).
    "currency-record-missing": SUBMISSION,
    "currency-record-stale": SUBMISSION,
    "currency-change-unanswered": SUBMISSION,
    # A claim of novelty or absence with no recorded search, or one more than six months old,
    # warns from drafting and fails at submission (D4.2; `gates/novelty.py` reads the stage).
    "novelty-unsearched": SUBMISSION,
    "novelty-search-stale": SUBMISSION,
    # A topic the paper means to cover with no ending that holds is a note before drafting, a
    # warning from it and a failure at submission; one a reviewer says the paper leaves out, on
    # no topic's record, warns until then (Basile, 2026-12-20; `gates/topics.py` reads the
    # stage).
    "topic-open": SUBMISSION,
    "topic-not-where-said": SUBMISSION,
    "topic-not-searched": SUBMISSION,
    "topic-decision-not-human": SUBMISSION,
    "topic-unlisted": SUBMISSION,
    # A run of a search changed since it was filed is not the author's to edit; one whose files
    # hold another number of records than the source showed, unexplained, is a note before
    # drafting and a warning from it (`gates/searches.py` reads the stage).
    "search-record-edited": DRAFTING,
    "search-count-mismatch": SUBMISSION,
    "journal-profile-missing": INTERNAL_REVIEW,
    # How many rows a model lost to missing values is for the finished draft to say.
    "model-rows-dropped": INTERNAL_REVIEW,
    "over-journal-limit": INTERNAL_REVIEW,
    # A rule of the profile read wrong, or never on the journal's page.
    "journal-quote-not-on-page": INTERNAL_REVIEW,
    "journal-limit-not-in-quote": INTERNAL_REVIEW,
    "journal-format-not-in-quote": INTERNAL_REVIEW,
    "missing-required-section": INTERNAL_REVIEW,
    "missing-abstract": INTERNAL_REVIEW,
    "abstract-headings-missing": INTERNAL_REVIEW,
    "missing-required-statement": INTERNAL_REVIEW,
    # A heading with nothing under it, and a statement every paper makes that the manuscript
    # lacks where no profile lists the journal's: a note before drafting, a warning while
    # drafting, a failure from internal review (`gates/statements.py` reads the stage;
    # Basile, 2026-11-26). Listed so that a run at drafting says when they bind.
    "section-empty": INTERNAL_REVIEW,
    "declaration-missing": INTERNAL_REVIEW,
    # What only the authors can answer, still open in authors.yaml: the same ladder.
    "author-question-open": INTERNAL_REVIEW,
    # A box the profile asks for (highlights, key points): G4 warns while the paper is
    # written and fails at submission where the box is required, as the author decided
    # (2026-10-28). Listed so that a run at submission says when they bind.
    "box-missing": SUBMISSION,
    "box-items": SUBMISSION,
    "box-item-long": SUBMISSION,
    "box-over-limit": SUBMISSION,
    "box-headings-missing": SUBMISSION,
    # A box's heading that is no regular expression: the profile is wrong.
    "box-heading-invalid": INTERNAL_REVIEW,
    # What the journal's data policy, as its profile records it, does not accept: binding when
    # the statement is, since a draft's statement is often written last.
    "data-statement-forbidden": INTERNAL_REVIEW,
    "data-identifier-missing": INTERNAL_REVIEW,
    "english-variant-mismatch": INTERNAL_REVIEW,
    "checklist-not-retrieved": INTERNAL_REVIEW,
    "checklist-not-started": INTERNAL_REVIEW,
    "checklist-item-missing": INTERNAL_REVIEW,
    "checklist-item-unanswered": INTERNAL_REVIEW,
    "checklist-non-reason": INTERNAL_REVIEW,
    # An answer with no quote of the sentence that addresses it, or one not under the heading
    # it names: G5 notes it while drafting, warns from internal review and fails it at
    # submission (`gates/reporting.py` reads the stage; Basile, 2026-11-12).
    "checklist-quote-missing": SUBMISSION,
    "checklist-quote-not-found": SUBMISSION,
    "methods-drift": INTERNAL_REVIEW,
    # The same reading kept pair by pair: a step and the text pointing at it.
    "method-pair-unread": INTERNAL_REVIEW,
    "method-step-changed": INTERNAL_REVIEW,
    "method-claim-changed": INTERNAL_REVIEW,
    # The code a code step names, edited or gone since the run read it: held as a step whose
    # code changed is, from internal review, as Basile decided on round 1 of #564.
    "method-code-changed": INTERNAL_REVIEW,
    "method-code-missing": INTERNAL_REVIEW,
    # A stale build is normal while drafting — you rebuild when you need the document. It
    # stops being normal once the draft is something other people read.
    "document-stale": INTERNAL_REVIEW,
    "document-unstamped": INTERNAL_REVIEW,
    # A pointer to a table or a figure the document does not place, or out of ICMJE's order:
    # tables move and are renumbered while the draft is written (Basile, 2026-10-14).
    "pointer-to-nothing": INTERNAL_REVIEW,
    # The words around a ref or num binding point at another kind or the other document:
    # "Figures {{num.table.a}}". The binding's number is right; the words go stale as the
    # display moves, as a typed pointer does.
    "pointer-word-mismatch": INTERNAL_REVIEW,
    # A caption beside a table or a figure, typed or emitted, that names another one.
    "caption-names-another": INTERNAL_REVIEW,
    "cited-out-of-order": INTERNAL_REVIEW,
    "display-not-cited": INTERNAL_REVIEW,
    # A reference list is printed for others to read from the finished draft on. While
    # drafting, an entry can be a placeholder still to be filled in from Zotero.
    "identifier-malformed": INTERNAL_REVIEW,
    "reference-field-missing": INTERNAL_REVIEW,
    # An entry of any type with no year or date, which prints the style's "n.d." or "In
    # press" (Basile, 2026-12-11, athlete-leakage-study A4).
    "reference-undated": INTERNAL_REVIEW,
    # Whether each identifier names the work the entry describes: read from the lookup
    # records, which a draft may not have yet.
    "doi-unregistered": INTERNAL_REVIEW,
    "reference-not-the-work": INTERNAL_REVIEW,
    "reference-title-mismatch": INTERNAL_REVIEW,
    "reference-year-mismatch": INTERNAL_REVIEW,
    "pmid-names-another-work": INTERNAL_REVIEW,
    "pmid-unknown": INTERNAL_REVIEW,
    # A reference with no identifier that no registry has, and one whose authors are none
    # of those the registries list for its title (Basile, 2026-10-20).
    "reference-not-found": INTERNAL_REVIEW,
    "reference-authors-disjoint": INTERNAL_REVIEW,
    "lookup-date-future": INTERNAL_REVIEW,
    "lookup-record-unreadable": INTERNAL_REVIEW,
    "lookup-record-misfiled": INTERNAL_REVIEW,
    # A registration the paper cannot be held to: none for a trial, an identifier that names
    # no registry, one the manuscript does not give, one with no record or one the registry
    # does not know. A draft may not have its records yet, as with the lookups.
    "registration-missing": INTERNAL_REVIEW,
    "registration-id-malformed": INTERNAL_REVIEW,
    "registration-not-in-manuscript": INTERNAL_REVIEW,
    "registration-not-looked-up": INTERNAL_REVIEW,
    "registration-unknown": INTERNAL_REVIEW,
    "registration-record-unreadable": INTERNAL_REVIEW,
    "registration-record-misfiled": INTERNAL_REVIEW,
    "registration-date-future": INTERNAL_REVIEW,
    # A paper that is not the study registered: G12 warns while it is drafted and fails it
    # at submission, as the author decided (2026-10-21). Listed so that a run at submission
    # says when they bind; before it they are warnings, which the stage leaves as they are.
    "registration-late": SUBMISSION,
    "registration-retrospective-unsaid": SUBMISSION,
    "registration-withdrawn": SUBMISSION,
    "registration-design-differs": SUBMISSION,
    "registration-outcomes-undeclared": SUBMISSION,
    "registration-outcome-not-registered": SUBMISSION,
    "registration-outcome-added-later": SUBMISSION,
    "registration-outcome-role-changed": SUBMISSION,
    "registration-outcome-dropped": SUBMISSION,
    "registration-outcome-unplanned": SUBMISSION,
    "registration-outcome-unreported": SUBMISSION,
    "registration-primary-unquoted": SUBMISSION,
    # A control or a held-out input the plan's YAML block declares in a form it does not read:
    # what it declares is then checked by nothing. G12 warns while the paper is written and
    # fails it at submission (items 5 and 11, Basile, 2026-11-09).
    "plan-declarations-unreadable": SUBMISSION,
    # A control that failed, is missing, was chosen after the first results, changed since,
    # is undeclared, ran in another script or is not reported: G12 warns while the paper is
    # written and fails it at submission (D5.3; Basile, 2026-11-09).
    **dict.fromkeys(
        ("control-failed", "control-missing", "control-declared-late", "control-changed",
         "control-undeclared", "control-other-script", "control-unreported"),
        SUBMISSION,
    ),  # fmt: skip
    # A held-out input another script read, or a model written again after the validation
    # first read it: a leak changes the result, and fails from the analysis stage (D11.2).
    # What the record cannot tell, a held-out input unread, declared late or changed, and a
    # record that does not read warn while the paper is written and fail at submission.
    "held-out-read-elsewhere": ANALYSIS,
    "held-out-read-before-model": ANALYSIS,
    **dict.fromkeys(
        ("held-out-order-unknown", "held-out-unread", "held-out-declared-late",
         "held-out-changed", "first-reads-unreadable"),
        SUBMISSION,
    ),  # fmt: skip
    # One work cited under two keys is printed twice in the reference list.
    "reference-duplicate": INTERNAL_REVIEW,
    # A sentence a person judged the cited work does not support: a draft may hold one while
    # it is reworded, and a draft others read may not (Basile, 2026-10-20).
    "passage-does-not-support": INTERNAL_REVIEW,
    # -- submission -------------------------------------------------------------
    # The panel's verdict is the last thing to bind, because a panel reviews a draft
    # that is otherwise finished.
    # A gate not yet taught LaTeX read nothing of a LaTeX manuscript: a note while it is
    # written, a failure for the version sent anywhere.
    "not-read-in-latex": SUBMISSION,
    "no-review": SUBMISSION,
    "rounds-outstanding": SUBMISSION,
    "review-missing": SUBMISSION,
    "reading-missing": SUBMISSION,
    "point-unanswered": SUBMISSION,
    # A number typed into a reply to the reviewers: the letter is written while the
    # analysis is still being run again, and goes to the journal only at resubmission.
    "reply-unbound-number": SUBMISSION,
    # The covering letter is written last, and a gap in it is where its authors are to write: a
    # note until it is sent, and what stops the pack then (Basile, 2026-12-31).
    **dict.fromkeys(
        ("letter-gap", "letter-unbound-number", "letter-empty", "letter-unreadable"), SUBMISSION
    ),
    # Words to the reviewers left in the manuscript: G6 warns on them until submission, and
    # fails there on those that answer one reviewer or point at this manuscript.
    "revision-residue": SUBMISSION,
    # A zero-width character inside a word of the source: G6 warns until submission and
    # fails there; the build refuses the document it is printed in at every stage.
    "zero-width-in-word": SUBMISSION,
    # A name from the code in the prose, a results key, a dictionary's variable or a word
    # with underscores: G14 warns until submission and fails there (Basile, D12.2).
    "code-name-in-prose": SUBMISSION,
    # An AI-use statement that leaves out a model the records show at work, or a tool the
    # authors declare: G4 warns, and fails at submission where the journal's profile asks
    # for the statement (Basile, D6.5). Its two notes are notes at every stage.
    "ai-use-model-unnamed": SUBMISSION,
    # A record of the writing assistant's work cut short or changed: the statement cannot be made
    # from it, and goes with the paper. Bound where a panel's altered reading is.
    "ai-use-record-damaged": SUBMISSION,
    # The manuscript's funding, competing interests, ethics and author contributions held to
    # authors.yaml: G4 warns while the paper is written and fails at submission (Basile). Its
    # two notes, a record with no statement of its kind, are notes at every stage.
    **dict.fromkeys(
        (
            "funding-grant-missing", "funding-denied", "interests-author-missing",
            "interests-none-contradicted", "interests-unfilled", "ethics-approval-missing",
            "ethics-approval-denied", "credit-author-missing", "credit-role-missing",
        ),
        SUBMISSION,
    ),  # fmt: skip
    "response-claims-nothing": SUBMISSION,
    "claimed-change-did-not-happen": SUBMISSION,
    # The copy a round keeps of the manuscript sent, or the note's record of it, changed: no
    # claim of the letter can be held to it, and the letter goes at resubmission.
    "submitted-copy-altered": SUBMISSION,
            "review-stale": SUBMISSION,
    "open-major-finding": SUBMISSION,
    # A sealed reading whose words changed: a major finding softened or deleted binds
    # nothing any more, so this binds where the major findings do.
    "reading-altered": SUBMISSION,
    # A co-author's comment from Word, filed by `import`: answered before the paper goes
    # anywhere, whatever its severity, and its record held to what was filed.
    "comment-unanswered": SUBMISSION,
    "comments-altered": SUBMISSION,
    # `package.doi` that is not the DOI the release's receipt records: G4 warns while the
    # paper is written and fails it at submission, as it does a DOI no statement names. A
    # test DOI (`package-doi-test-prefix`) is listed nowhere, and fails at every stage.
    "deposit-doi-differs": SUBMISSION,
    # A DOI the paper gives, as package.doi or a cited work's, that the project reserved and
    # has not published: registered nowhere until it is, so a note while the paper is
    # written, and a failure at submission (Basile, 2026-12-11, athlete-leakage-study A1-A2).
    "deposit-unpublished": SUBMISSION,
}


def stage_index(stage: str) -> int:
    try:
        return STAGES.index(stage)
    except ValueError as exc:
        raise ValueError(f"unknown stage {stage!r}; expected one of {', '.join(STAGES)}") from exc


def binds_at(code: str) -> str:
    """The stage at which this finding becomes a failure. Unknown codes bind immediately."""
    return BINDS_AT.get(code, DESIGN)


def apply_stage(report: Report, stage: str) -> tuple[Report, dict[str, int]]:
    """Demote failures that do not bind yet. Returns the report and what was deferred.

    Demoted to INFO rather than WARN: a warning is something to look at now, and these are
    things that are not yet due. Mixing them would drown the warnings that are.
    """
    here = stage_index(stage)
    deferred: dict[str, int] = {}
    out = []

    for finding in report.findings:
        if finding.severity != FAIL:
            out.append(finding)
            continue
        due = binds_at(finding.code)
        if stage_index(due) <= here:
            out.append(finding)
            continue
        deferred[due] = deferred.get(due, 0) + 1
        out.append(
            replace(
                finding,
                severity=INFO,
                message=say("{said}  [not due until {due}]", said=ours(finding.message), due=due),
            )
        )

    return replace(report, findings=tuple(out)), deferred


def summarise_deferred(deferred: dict[str, int]) -> str:
    if not deferred:
        return ""
    in_order = sorted(deferred.items(), key=lambda item: stage_index(item[0]))
    parts = [f"{count} at {stage}" for stage, count in in_order]
    total = sum(deferred.values())
    return (
        f"{total} finding{'' if total == 1 else 's'} not due yet ({'; '.join(parts)}). "
        f"They are listed above as INFO, not hidden."
    )


def resolve_stage(project, override: str | None, submission: bool) -> str:
    """--submission wins, then --stage, then paper.yaml, then a sensible default."""
    if submission:
        return SUBMISSION
    if override:
        stage_index(override)  # validate
        return override
    declared = project.paper.get("stage")
    if declared:
        if declared not in STAGES:
            # The schema reports this too, as a finding, but the stage decides which findings
            # fail, so there is no report to put it in. It was a `ValueError` and a traceback.
            raise ContractError(
                f"{project.root / PAPER_FILE}: `stage` is {declared!r}, which is not a stage; "
                f"write one of {', '.join(STAGES)}"
            )
        return declared
    return DRAFTING


__all__ = [
    "ANALYSIS",
    "BINDS_AT",
    "DESCRIPTIONS",
    "DESIGN",
    "DRAFTING",
    "INTERNAL_REVIEW",
    "STAGES",
    "SUBMISSION",
    "apply_stage",
    "binds_at",
    "resolve_stage",
    "stage_index",
    "summarise_deferred",
]
