"""`manuscript-guard approve` and `sign`: what a person says of the paper in their own name.

Each writes one record (`approvals.py`, `sign_offs.py`), and each says where the records stand as
data with `--json`, which writes nothing and takes nobody's name: a program shows it, asks the
person, and gives what it showed back as `--agreed`.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from manuscript_guard.text.shown import printable

_ACTS = ("as_", "note", "agreed")


def _refused(why: str, status: int = 2) -> int:
    print(f"manuscript-guard: {printable(why)}", file=sys.stderr)
    return status


def _with_an_act(args: argparse.Namespace, command: str) -> int | None:
    """The refusal of `--json` with what goes with an approval or a sign-off, or None."""
    if not any(getattr(args, name) is not None for name in _ACTS):
        return None
    return _refused(f"`{command} --json` says how things stand and writes nothing: it goes "
                    "without --as, --note and --agreed")  # fmt: skip


def _say_found(project, report) -> None:
    """What was found wrong as the project was read, for who is about to put their name to it.
    It stops nothing."""
    if not report.ok:
        _refused("as the project was read, this was found wrong with it:")
        print(report.render(project.root), file=sys.stderr)


def cmd_approve(args: argparse.Namespace) -> int:
    """Record an author's approval of the manuscript as it stands. The author's own act."""
    from manuscript_guard.approvals import (
        ChangedSinceShown,
        NoSuchAuthor,
        approve,
        find_author,
        name_of,
    )
    from manuscript_guard.contracts import load_project

    if args.json:
        from manuscript_guard import approvals_told

        refusal = _with_an_act(args, "approve")
        if refusal is not None:
            return refusal
        project, found = load_project(args.path)
        _say_found(project, found)
        print(approvals_told.as_json(approvals_told.told(project)))
        return 0
    if args.as_ is None:
        return _refused("say who approves the manuscript with --as; `approve --json` says who has")
    project, found = load_project(args.path)
    _say_found(project, found)
    try:
        author = find_author(project, args.as_)
        path = approve(project, author, args.note, args.agreed)
    except NoSuchAuthor as exc:
        return _refused(str(exc))
    except ChangedSinceShown as exc:
        return _refused(f"nothing was approved: {exc}")
    print(f"{name_of(author)} approved the manuscript as it stands: {path}")
    return 0


def cmd_sign(args: argparse.Namespace) -> int:
    """Record a named person's sign-off of a finding only they may close. Their own act."""
    from manuscript_guard.contracts import load_namespace, load_project

    # As `deposit` refuses it where it labels nothing (round 2 of #460).
    if args.retrospective is not None and not (args.finding or "").startswith("DEPOSIT/"):
        return _refused("--retrospective is for a plan's deposit, DEPOSIT/custodian/<target>/"
                        f"preregistration, and {args.finding} is not a deposit's")  # fmt: skip
    if args.json:
        refusal = _with_an_act(args, "sign")
        if refusal is not None:
            return refusal
    elif args.as_ is None or args.finding is None:
        return _refused("say who signs with --as and what with --finding; `sign --json` says "
                        "what stands to be signed, and by whom")  # fmt: skip
    project, found = load_project(args.path)
    _namespace, results, literature, loaded = load_namespace(project)
    _say_found(project, found.merge(loaded))
    if args.json:
        return _told(args, project, results, literature)
    return _signed(args, project, results)


def _note(said: str) -> None:
    _refused(said)


def _named(args: argparse.Namespace, project, results):
    """What `--finding` names, where it stands to be signed; otherwise None, and the status to
    end with, why having been said."""
    from manuscript_guard.signing import NotWorkedOut, standing_for

    try:
        standing = standing_for(project, results, args.finding, args.retrospective, _note)
    except NotWorkedOut as exc:
        if str(exc):
            _refused(str(exc))
        return None, exc.status
    for signable in standing:
        if signable.id == args.finding:
            return signable, 0
    ids = ", ".join(signable.id for signable in standing) or "none"
    return None, _refused(f"no finding {args.finding} stands to be signed off "
                          f"(those that do: {ids})")  # fmt: skip


def _told(args: argparse.Namespace, project, results, literature) -> int:
    """What can be signed, as data: every one the paper asks for, or the one named."""
    from manuscript_guard import sign_offs_told, signing

    if args.finding is None:
        found = signing.asked(project, results, literature)
    else:
        signable, status = _named(args, project, results)
        if signable is None:
            return status
        found = [signable]
    print(sign_offs_told.as_json(sign_offs_told.told(project, found)))
    return 0


def _signed(args: argparse.Namespace, project, results) -> int:
    """The person's sign-off, written where they may give it and what they were shown stands."""
    from manuscript_guard.sign_offs import ROLES, sign
    from manuscript_guard.sign_offs_told import fingerprint_of

    signable, status = _named(args, project, results)
    if signable is None:
        return status
    person, refusal = _signer(args, project, signable)
    if refusal is not None:
        return refusal
    if args.agreed is not None and args.agreed != fingerprint_of(project, signable):
        return _refused(f"nothing was signed: {signable.id}, or the sign-off there was of it, has "
                        "changed since it was shown; look at it again before you sign")  # fmt: skip
    path = sign(project, signable, person, args.note)
    print(f"{person.name}, {ROLES[signable.role]}, signed off {signable.id} as it stands: {path}")
    return 0


def _signer(args: argparse.Namespace, project, signable):
    """The person `--as` names, where they may sign it; otherwise None, and the refusal said."""
    from manuscript_guard.approvals import NoSuchAuthor
    from manuscript_guard.sign_offs import ANY_AUTHOR, ROLES, author_named, is_holder
    from manuscript_guard.signing import signers

    if signable.role == ANY_AUTHOR:
        # Any author authors.yaml lists signs that an identifier key names the work cited.
        try:
            return author_named(project, args.as_), None
        except NoSuchAuthor as exc:
            return None, _refused(f"{exc}; any author signs off {signable.id}")
    role = ROLES[signable.role]
    who, nobody = signers(project, signable)
    if not who:
        return None, _refused(f"{nobody}; only {role} signs off {signable.id}")
    if not is_holder(project, who[0], args.as_):
        return None, _refused(f"{args.as_!r} is not {role}; authors.yaml names {who[0].name}")
    return who[0], None


def add_approve_and_sign(sub: argparse._SubParsersAction) -> None:
    """Add `approve` and `sign`."""
    approve = sub.add_parser(
        "approve",
        help="record an author's approval of the manuscript as it stands; the author's own act",
    )
    approve.add_argument("path", nargs="?", type=Path, default=Path("."))
    approve.add_argument(
        "--as", dest="as_",
        help="the author: ORCID iD, e-mail address, full name or family name",
    )  # fmt: skip
    approve.add_argument("--note", help="anything the author says with the approval")
    approve.add_argument(
        "--json", action="store_true",
        help="print which authors have approved the paper as it is, and whose approval is of an "
        "earlier version, as data; writes nothing, and goes without --as",
    )  # fmt: skip
    approve.add_argument(
        "--agreed", metavar="FINGERPRINT",
        help="write nothing unless the paper is still the version `approve --json` gave this "
        "fingerprint of, for a program that shows it to the author itself",
    )  # fmt: skip
    approve.set_defaults(func=cmd_approve)

    sign = sub.add_parser(
        "sign",
        help="record a named person's sign-off of a finding only they may close, such as a "
        "G15 warning for the statistician; that person's own act",
    )
    sign.add_argument("path", nargs="?", type=Path, default=Path("."))
    sign.add_argument(
        "--as", dest="as_",
        help="the person authors.yaml names for the role, or any author for an identifier "
        "key's finding or a revised sentence's: ORCID iD, e-mail address or name",
    )  # fmt: skip
    sign.add_argument(
        "--finding", help="the id the finding's hint names, such as G15/model-few-events/adjusted",
    )  # fmt: skip
    sign.add_argument("--note", help="anything the person says with the sign-off")
    sign.add_argument("--retrospective", metavar="WHY",
                      help="for a plan deposited after its first results "
                      "(DEPOSIT/custodian/<target>/preregistration): the reason `deposit` was "
                      "given, which its README holds")  # fmt: skip
    sign.add_argument(
        "--json", action="store_true",
        help="print what can be signed off, why, who may sign it and where its sign-off stands, "
        "as data; with --finding, that one alone. Writes nothing, and goes without --as",
    )  # fmt: skip
    sign.add_argument(
        "--agreed", metavar="FINGERPRINT",
        help="write nothing unless the finding and its sign-off are still those `sign --json` "
        "gave this fingerprint of, for a program that shows them to the person itself",
    )  # fmt: skip
    sign.set_defaults(func=cmd_sign)


__all__ = ["add_approve_and_sign", "cmd_approve", "cmd_sign"]
