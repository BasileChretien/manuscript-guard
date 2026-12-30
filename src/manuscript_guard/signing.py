"""What stands to be signed off, and who may sign it: for `sign` and for what `sign --json` prints.

Each place that raises a finding only a named person may close offers it as a `Signable`
(`sign_offs.py`). This gathers them. Most are read from the paper as it is, and `asked` lists
those. The rest are worked out from more than the paper, every file a package would hold or a
run in the vault, so they are worked out only where one is named (`NAMED`), and a list says
that it leaves them out.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from manuscript_guard.approvals import NoSuchAuthor, authors_of, find_author, name_of
from manuscript_guard.contracts.project import Project
from manuscript_guard.contracts.results import Results
from manuscript_guard.sign_offs import (
    ANY_AUTHOR,
    CORRESPONDING,
    Holder,
    Signable,
    holder,
    is_holder,
)


@dataclass(frozen=True)
class Named:
    """A kind of sign-off that is worked out only where one is named: what its ids start with,
    what is signed, and the command that says the id, where one does."""

    starts: str
    says: str
    command: str | None


NAMED = (
    Named("PACKAGE/", "what the package to deposit would share", "package"),
    Named("DEPOSIT/", "a bundle for a repository or a preprint server", "deposit"),
    Named("VAULT/", "what is released from the vault", "vault"),
    Named("G11/custodian/", "what the app's assistant may send to a provider that review.models "
          "does not send to, and the analysis code to any", None),
)  # fmt: skip


class NotWorkedOut(Exception):
    """A named sign-off cannot be worked out: `str` says why, or nothing where it was said, and
    `status` is what the command ends with."""

    def __init__(self, why: str, status: int) -> None:
        super().__init__(why)
        self.status = status


def _read_from_the_paper(project: Project, results: Results) -> list[Signable]:
    from manuscript_guard.gates.design_review import override_signables
    from manuscript_guard.gates.journal_quotes import manual_signables
    from manuscript_guard.gates.models import signables
    from manuscript_guard.panel.custodian import send_signables

    return [*signables(project, results), *override_signables(project),
            *manual_signables(project), *send_signables(project)]  # fmt: skip


def asked(project: Project, results: Results, literature) -> list[Signable]:
    """Each sign-off the checks of the paper ask for, those given among them, and none of
    `NAMED`. An identifier key that a co-author's answer or a passage confirms asks for none."""
    from manuscript_guard.gates.identifier_confirmation import signables_asked
    from manuscript_guard.gates.revision import signables as round_signables

    return [*_read_from_the_paper(project, results), *signables_asked(project, literature),
            *round_signables(project)]  # fmt: skip


def standing_for(project: Project, results: Results, finding: str,
                 retrospective: str | None = None,
                 note: Callable[[str], None] = lambda _said: None) -> list[Signable]:  # fmt: skip
    """What stands to be signed where `finding` is asked for: what is read from the paper, and
    the kind `finding` names, worked out only then. `note` is told what stops one being worked
    out. Raises `NotWorkedOut`."""
    found = _read_from_the_paper(project, results)
    # An identifier key's work is read from its record.
    if finding.startswith("G7/identifier/"):
        from manuscript_guard.gates.identifier_confirmation import identifier_signables

        found += identifier_signables(project)
    # The manuscript is read for a revision round's.
    if finding.startswith("G13/"):
        from manuscript_guard.gates.revision import signables as round_signables

        found += round_signables(project)
    # What the app's assistant may send: its provider is chosen in the app, so `review.models`
    # need not name it.
    if finding.startswith("G11/custodian/"):
        from manuscript_guard.panel.assistant.custodian import assistant_signables

        found += assistant_signables(project, finding)
    # The package's are worked out from every file it would hold.
    if finding.startswith("PACKAGE/"):
        from manuscript_guard.deposit import package_signables

        notes: list[str] = []
        found += package_signables(project, results, notes)
        for one in dict.fromkeys(notes):
            note(one)
    # The vault's: a run's small counts are worked out from its outbox, inside the vault, and
    # said without the counts.
    if finding.startswith("VAULT/"):
        from manuscript_guard.vault.release import vault_signables

        vaulted, notes = vault_signables(project, finding)
        for one in notes:
            note(f"{finding} cannot be worked out: {one}")
        found += vaulted
    # A bundle's is worked out from every file it holds.
    if finding.startswith("DEPOSIT/"):
        from manuscript_guard.deposit.bundles import DepositError
        from manuscript_guard.deposit.command import deposit_signable

        try:
            bundled = deposit_signable(project, results, finding, retrospective)
        except DepositError as exc:
            why = f"{finding} cannot be planned: {exc}" if str(exc) else ""
            raise NotWorkedOut(why, exc.status) from exc
        found += [bundled] if bundled is not None else []
    return found


# ------------------------------------------------------------------------------ who signs


def signers(project: Project, signable: Signable) -> tuple[tuple[Holder, ...], str | None]:
    """Who may sign it as `authors.yaml` stands: the person it names for the role, or every
    author for a finding any of them signs. Where it is nobody, why."""
    if signable.role == ANY_AUTHOR:
        listed = tuple(Holder(name_of(one), one.get("orcid"), one.get("email"))
                       for one in authors_of(project))  # fmt: skip
        return listed, None if listed else "authors.yaml lists no author"
    try:
        person = holder(project, signable.role)
    except NoSuchAuthor as exc:
        return (), f"roles: {signable.role} in authors.yaml: {exc}"
    if person is not None:
        return (person,), None
    # The corresponding author is marked on an author, not named under `roles:`, whose
    # schema refuses the key (round 1 of #318).
    if signable.role == CORRESPONDING:
        return (), "authors.yaml marks no single author `corresponding: true`"
    return (), f"authors.yaml names no {signable.role} under `roles:`"


def author_as(project: Project, author: dict) -> str | None:
    """What `--as` takes for this author and no other: their ORCID iD, name or e-mail address,
    the first that does; None where nothing tells them from another."""
    def names(said: str) -> bool:
        try:
            return find_author(project, said) is author
        except NoSuchAuthor:
            return False

    return _first(names, author.get("orcid"), name_of(author), author.get("email"))


def signer_as(project: Project, signable: Signable, person: Holder) -> str | None:
    """What `sign --as` takes for a person `signers` gives."""
    if signable.role != ANY_AUTHOR:
        return _first(lambda said: is_holder(project, person, said), person.orcid, person.name,
                      person.email)  # fmt: skip
    mine = [one for one in authors_of(project)
            if (name_of(one), one.get("orcid"), one.get("email"))
            == (person.name, person.orcid, person.email)]  # fmt: skip
    return author_as(project, mine[0]) if len(mine) == 1 else None


def _first(names: Callable[[str], bool], *given: object) -> str | None:
    return next((str(said) for said in given if said and names(str(said))), None)


__all__ = ["NAMED", "Named", "NotWorkedOut", "asked", "author_as", "signer_as", "signers",
           "standing_for"]  # fmt: skip
