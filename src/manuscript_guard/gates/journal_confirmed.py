"""G4: the rules of the journal's profile that no person has confirmed.

That a rule's words are on the journal's page, and the number in them, `journal_quotes` holds. It
cannot see that they are the rule of another type of article, and an agent that filled the profile
may have taken them for this one's. Only somebody who reads the sentence where it stands can say,
and the profile keeps who did (`journal_rules`).

* `journal-rule-unconfirmed`: the rules nobody has confirmed as they are, named together. A note
  while the paper is written and a warning at submission, and never a failure (Basile, 2027-01-01):
  each rule is held against the paper all the same, and the profiles written before a person could
  say so stop nobody.
"""

from __future__ import annotations

from manuscript_guard.contracts.project import Project
from manuscript_guard.findings import INFO, WARN, Finding, Report
from manuscript_guard.said import say

GATE = "G4"
CODE = "journal-rule-unconfirmed"


def check_rules_confirmed(project: Project, stage: str) -> Report:
    """`journal-rule-unconfirmed` for the target journal's profile. Nothing is said of a profile
    that is not there or not valid, which G4 says apart."""
    from manuscript_guard.gates.journal import _profile, profile_path
    from manuscript_guard.journal_rules import unconfirmed
    from manuscript_guard.policy import SUBMISSION

    document = _profile(project)
    rules = unconfirmed(document) if document is not None else []
    if not rules:
        return Report()
    slug = str(project.target_journal)
    return Report((
        Finding(
            gate=GATE,
            code=CODE,
            severity=WARN if stage == SUBMISSION else INFO,
            message=say(
                "no person has confirmed {count} rule(s) of the {slug} profile: {rules}",
                count=len(rules),
                slug=slug,
                rules=rules,
            ),
            path=profile_path(project, slug),
            subject=slug,
            hint="read each beside its words on the journal's page, and confirm those that are the "
            "rules for this paper: `manuscript-guard journal --confirm --as <your name>` asks "
            "about them one at a time",
        ),
    ))  # fmt: skip


__all__ = ["CODE", "check_rules_confirmed"]
