"""The hook on an edit: what may not be written, and what is said after one.

`guard_write` refuses an edit to a file that something else generates, and puts to the
author an edit that makes a statement only they can make: who attested a value, who judged
a finding, who decided or answered. `after_edit` says what an edit left to do. Neither loads
the gates: both fire on every edit. `hooks.py` has the rules and the other handlers.
"""

from __future__ import annotations

import re
import sys
from collections import Counter
from collections.abc import Callable
from pathlib import Path

from manuscript_guard.hooks_base import (
    _PATCH_ADD,
    _PATCH_DELETE,
    _PATCH_MOVE,
    _PATCH_UPDATE,
    ALLOWED,
    ASSISTANT_RECORD,
    BESIDE_RECORDS,
    COPIED,
    FORBIDDEN,
    PATCH_TOOL,
    RECORD_SAYS,
    ROUND_NOTE,
    SENT_COPY,
    _ask,
    _context,
    _deny,
    _edited_paths,
    _or_nothing,
    _relative_to_project,
    _relocated,
)
from manuscript_guard.hooks_patch import text_after


def guard_write(payload: dict) -> int:
    """Refuse edits to files that something else generates, and put to the author an edit
    that names who attested a value.

    A patch is applied whole, so one generated file in it refuses all of it, and the reason
    names each generated file and none of the others.
    """
    # A patch may write many files of one project, and where that project keeps `results/`
    # is asked of it once.
    projects: dict[Path, dict[str, str]] = {}
    paths = _edited_paths(payload)
    refusals = [
        why
        for path in paths
        if (why := _or_nothing(lambda file: _refusal(file, projects), path)
            or _or_nothing(lambda file: _baseline(file, payload), path)
            or _or_nothing(lambda file: _records_the_assistant(file, payload), path))
    ]
    if refusals:
        return _deny("PreToolUse", "\n".join(refusals))
    named = [
        said for path in paths if (said := _or_nothing(lambda file: _attests(file, payload), path))
    ]
    named += [
        said for path in paths if (said := _or_nothing(lambda file: _excepts(file, payload), path))
    ]
    named += [
        said for path in paths if (said := _or_nothing(lambda file: _judges(file, payload), path))
    ]
    named += [
        said for path in paths if (said := _or_nothing(lambda file: _decides(file, payload), path))
    ]
    named += [
        said for path in paths if (said := _or_nothing(lambda file: _answers(file, payload), path))
    ]
    named += [
        said for path in paths if (said := _or_nothing(lambda file: _drops(file, payload), path))
    ]
    named += [said for path in paths if (said := _or_nothing(_an_approval, path))]
    named += [
        said for path in paths if (said := _or_nothing(lambda file: _reserves(file, payload), path))
    ]
    named += [
        said for path in paths if (said := _or_nothing(lambda file: _declares(file, payload), path))
    ]
    if not named:
        return 0
    return _ask("PreToolUse", "\n".join(named), payload)


#: `doi` as a key, on a line that is not a comment, in block or flow style.
_DOI_KEY = re.compile(r"""(?m)^(?![ \t]*#).*?\bdoi["']?[ \t]*:""")


def _package_doi(text: str) -> object:
    """`package.doi` of a paper.yaml's text, None where it has none, and the text itself
    where YAML cannot read it, so that two unreadable texts differ unless they are equal."""
    import yaml

    try:
        document = yaml.safe_load(text)
    except Exception:  # noqa: BLE001 - `2026-02-30` is a ValueError, not a YAML error
        return ("unreadable", text) if _DOI_KEY.search(text) else None
    package = document.get("package") if isinstance(document, dict) else None
    return package.get("doi") if isinstance(package, dict) else None


def _reserves(path: Path, payload: dict) -> str | None:
    """Why an edit of paper.yaml that adds, changes or takes away `package.doi` is put to the
    person: it is the DOI a repository reserved for the deposit, which `deposit
    --reserve-doi` writes from the repository's answer, and the statement and the package
    name it. G4 holds it to the receipt once there is one, and before that it is the
    author's word that the deposit has it. None where the edit leaves it as it was."""
    found = _relative_to_project(path)
    if found is None or found[1] != "paper.yaml":
        return None
    before, after = _whole_texts(payload, path)
    if after is None:
        # A patch, or an edit whose text is not in the file: only the lines it changes.
        if not any(_DOI_KEY.search(text) for text in before[1:]):
            return None
        was, now = "a line with `doi:` in it", "what it changes"
    else:
        held = _package_doi(before[0]), _package_doi(after)
        if held[0] == held[1]:
            return None
        was, now = ("not set" if value is None else "a text YAML cannot read"
                    if isinstance(value, tuple) else str(value) for value in held)  # fmt: skip
    return (
        f"paper.yaml: this edit changes package.doi ({was} to {now}). It is the DOI the "
        "repository gave the deposit, which `manuscript-guard deposit --reserve-doi` writes from "
        "the repository's answer; one typed by an agent is no repository's answer."
    )


#: `ai_use` as a key, on a line that is not a comment, in block or flow style.
_AI_USE_KEY = re.compile(r"""(?m)^(?![ \t]*#).*?\bai_use["']?[ \t]*:""")


def _ai_use(text: str) -> str | None:
    """What an authors.yaml's text declares under `ai_use`, spelt out, so that `1` is not `true`;
    None where it declares nothing; and the text itself where YAML cannot read it, so that two
    unreadable texts differ unless they are equal."""
    import yaml

    try:
        document = yaml.safe_load(text)
    except Exception:  # noqa: BLE001 - `2026-02-30` is a ValueError, not a YAML error
        return text if _AI_USE_KEY.search(text) else None
    held = document.get("ai_use") if isinstance(document, dict) else None
    return None if held is None else repr(held)


def _declares(path: Path, payload: dict) -> str | None:
    """Why an edit of authors.yaml that adds, changes or takes away `ai_use` is put to the person:
    it is an author's word, under their name and a day, for the AI use no record shows, and the
    paper prints it. No gate can tell a name an agent typed from the author's own. None where the
    edit leaves it as it was."""
    found = _relative_to_project(path)
    if found is None or found[1] != "authors.yaml":
        return None
    before, after = _whole_texts(payload, path)
    if after is None:
        # A patch, or an edit whose text is not in the file: a line of the block may name no key.
        if not any(_AI_USE_KEY.search(text) for text in before):
            return None
    elif _ai_use(before[0]) == _ai_use(after):
        return None
    return (
        "authors.yaml: this edit adds, changes or takes away `ai_use`, or may: an author's word, "
        "under their name, for which AI tools were used beyond what the records show. The paper "
        "prints it. Only that author can say so, with `manuscript-guard declare ai-use --as "
        "<author>`."
    )


#: Why a write of a vault's release record, or a command naming their folder, is the person's.
_RELEASE_RECORD = (
    "approvals/vault-releases/ holds the records of a person's release of what a run on the "
    "data held in the vault wrote. Only that person makes one, with `manuscript-guard vault "
    "release <run> --as <them>` at a terminal; G1 and `vault run` take a record as their word."
)
#: The folder of those records, named in a shell command in either shell's spelling.
_RELEASES_NAMED = re.compile(r"(?i)\bapprovals[\\/]+vault-releases\b")


def _names_releases(command: str) -> str | None:
    """Why a command that names the folder of the vault's release records is put to the
    person: a copy into it, a redirection or a move writes a person's statement (round 1 of
    #490). A command that only reads one is asked too: the guard reads words, not effects."""
    return _RELEASE_RECORD if _RELEASES_NAMED.search(command) else None


def _an_approval(path: Path) -> str | None:
    """Why an edit of an author's approval, or of a named person's sign-off, is put to the
    person: the file is their statement, written by `approve` or `sign` when they run it. A
    record of a vault's release is JSON, and any file under its folder is put to the person
    (round 1 of #490)."""
    found = _relative_to_project(path)
    if found is None:
        return None
    parts = found[1].split("/")
    # In the case the system compares names in: on Windows and macOS `Approvals/Vault-Releases`
    # is the folder (round 2 of #490).
    folded = [part.casefold() for part in parts] if sys.platform in ("win32", "darwin") \
        else parts  # fmt: skip
    if folded[:2] == ["approvals", "vault-releases"]:
        return f"{path.name}: {_RELEASE_RECORD}"
    if parts[0] != "approvals":
        return None
    if path.suffix.lower() not in {".yaml", ".yml"}:
        return None
    if found[1].split("/")[1:2] == ["sign-offs"]:
        return (
            f"{path.name} records a named person's sign-off of a finding. Only that person "
            "can give it, with `manuscript-guard sign --as <them> --finding <id>`."
        )
    return (
        f"{path.name} records an author's approval of the manuscript. Only that author can "
        "give it, with `manuscript-guard approve --as <author>`."
    )


#: An attester written in `attested.yaml`, in block or flow style, quoted or not.
_ATTESTER = re.compile(
    r"""\battested_by["']?[ \t]*:[ \t]*(?P<name>"[^"\n]*"|'[^'\n]*'|[^,}\n#]*)"""
)


#: Who signs an exception in `exceptions.yaml`, `by:` at a line's start or in a flow mapping,
#: and not `entered_by:`, which an agent writes of itself.
_EXCEPTION_SIGNER = re.compile(
    r"""(?m)(?:^|[{,])[ \t-]*["']?by["']?[ \t]*:[ \t]*(?P<name>"[^"\n]*"|'[^'\n]*'|[^,}\n#]*)"""
)


def _signers(text: str) -> list[str]:
    """The names an exceptions.yaml text gives as signers, each as often as it is given."""
    return _attesters(text, _EXCEPTION_SIGNER)


def _attesters(text: str, pattern: re.Pattern = _ATTESTER) -> list[str]:
    """The names an attested.yaml text gives as attesters, each as often as it is given."""
    names = []
    for found in pattern.finditer(text):
        written = found["name"].strip()
        if written in _NO_NAME:
            continue
        name = written.strip("\"'").strip()
        if name:
            names.append(name)
    return names


#: What YAML reads as no value at all, written unquoted.
_NO_NAME = frozenset({"null", "Null", "NULL", "~"})


def _attests(path: Path, payload: dict) -> str | None:
    """Why an edit of the project's attested.yaml is the author's to make, or None where it
    names no attester it did not name before.

    An attester is the author's statement that they read the value in its source. G7 refuses
    a model's name there, and cannot tell a person's name typed by an agent from the
    person's own. So an edit that adds a name, or changes one, is put to the author; one that
    leaves the names as they were, a value or a comment changed beside them, is not.
    """
    if path.name != "attested.yaml":
        return None
    found = _relative_to_project(path)
    if found is None:
        return None
    root, relative = found
    from manuscript_guard.contracts import ContractError, load_paths
    from manuscript_guard.contracts.literature import ATTESTED_FILE

    try:
        project, _said = load_paths(root)
        attested = project.path("literature") / ATTESTED_FILE
    except (ContractError, ValueError, OSError):
        attested = root / "literature" / ATTESTED_FILE
    if path.resolve() != attested.resolve():
        return None
    before, after = _texts_of(payload, path)
    added = list(after)
    for name in before:
        if name in added:
            added.remove(name)
    if not added:
        return None
    names = ", ".join(dict.fromkeys(added))
    return (
        f"{relative}: this edit names who attested a value read in its source ({names}). "
        f"That is the author's statement that they read it, and G7 cannot tell a name an "
        f"agent typed from the author's own."
    )


def _excepts(path: Path, payload: dict) -> str | None:
    """Why an edit of the project's exceptions.yaml is the author's to make, or None where it
    names no signer it did not name before.

    A signer says that a cited work's document cannot be had (Basile, 2026-12-11), and G7
    refuses a model's name there as in attested.yaml; it cannot tell a person's name typed by an
    agent from the person's own. So an edit that adds a name, or changes one, is put to the
    author, as for an attester."""
    if path.name != "exceptions.yaml":
        return None
    found = _relative_to_project(path)
    if found is None:
        return None
    root, relative = found
    from manuscript_guard.contracts import ContractError, load_paths
    from manuscript_guard.literature.exceptions import FILE

    try:
        project, _said = load_paths(root)
        exceptions = project.path("literature") / FILE
    except (ContractError, ValueError, OSError):
        exceptions = root / "literature" / FILE
    if path.resolve() != exceptions.resolve():
        return None
    before, after = _texts_of(payload, path, _signers)
    added = list(after)
    for name in before:
        if name in added:
            added.remove(name)
    if not added:
        return None
    names = ", ".join(dict.fromkeys(added))
    return (
        f"{relative}: this edit names who says a cited work's document cannot be had ({names}). "
        f"That is the author's statement, and G7 cannot tell a name an agent typed from the "
        f"author's own."
    )


def _judges(path: Path, payload: dict) -> str | None:
    """Why an edit of the project's passages.yaml is a person's to make, or None where it
    leaves every judgement as it was, over the words it was of.

    Whether a passage supports its sentence is the judgement of the person `judged_by` names.
    G7 refuses a model's name there, and cannot tell a person's name typed by an agent from
    the person's own; nor a judgement left standing while an agent changes the sentence, the
    work or the passage it was of, nor one taken away (round 1 of #374: deleting the lines of
    a `does-not` cleared its failure, unasked). So an edit after which the judged entries are
    not the ones the file held before, word for word, is put to the person. A patch, which
    holds only the lines it changes, is put to them where it touches a judgement or the file
    has one."""
    if path.name != "passages.yaml":
        return None
    found = _relative_to_project(path)
    if found is None:
        return None
    root, relative = found
    from manuscript_guard.contracts import ContractError, load_paths
    from manuscript_guard.literature.passages import PASSAGES_FILE

    try:
        project, _said = load_paths(root)
        passages = project.path("literature") / PASSAGES_FILE
    except (ContractError, ValueError, OSError):
        passages = root / "literature" / PASSAGES_FILE
    if path.resolve() != passages.resolve():
        return None
    before, after = _whole_texts(payload, path)
    if after is None:
        if not any(_JUDGED_BY.search(text) for text in before):
            return None
        names = "a judgement it touches or keeps"
    elif (unread := _unread(_JUDGED_BY, after, before[0])) is not None:
        if not unread:
            return None
        names = unread
    else:
        judged = _judgements(after) ^ _judgements(before[0])
        if not judged:
            return None
        names = ", ".join(dict.fromkeys(str(entry[-2]) for entry in sorted(judged)))
    return (
        f"{relative}: this edit records, takes away, or leaves standing over words it changes, "
        f"a person's judgement of whether a passage supports its sentence ({names}). That is "
        f"the person's judgement, and G7 cannot tell a name an agent typed from theirs."
    )


#: A judge named in passages.yaml, in block or flow style, on a line that is not a comment:
#: the example shows the fields in one (round 1 of #374).
_JUDGED_BY = re.compile(r"""(?m)^(?![ \t]*#).*?\bjudged_by["']?[ \t]*:""")


def _unread(named_by: re.Pattern[str], *texts: str) -> str | None:
    """Where a text before or after an edit is one YAML cannot read, who the texts name by
    `named_by`, or "" where they name nobody: the edit is put to them, since what a decision
    or a judgement there is of cannot be told (round 2 of #386). None where both can be read."""
    import yaml

    def unreadable(text: str) -> bool:
        try:
            yaml.safe_load(text)
        except Exception:  # noqa: BLE001 - `2026-02-30` is a ValueError, not a YAML error
            return True
        return False

    if not any(unreadable(text) for text in texts):
        return None
    found = [(text, match) for text in texts for match in named_by.finditer(text)]
    return ", ".join(dict.fromkeys(
        _named_after(text, match, "a person named in a text YAML cannot read")
        for text, match in found
    ))  # fmt: skip


def _named_after(text: str, match: re.Match[str], otherwise: str) -> str:
    """Who a `judged_by:` or `decided_by:` that `match` found names, read off the rest of its
    line, for a text YAML cannot read: the person is told it is their name (round 1 of
    #386). A quoted scalar is read whole, a plain one up to a comma, a closing brace or a
    comment; anything else, a block scalar or an anchor, is `otherwise` (round 2)."""
    rest = text[match.end():].split("\n", 1)[0].strip()
    quoted = re.match(r"""(["'])(.*?)\1""", rest)
    if quoted:
        return quoted[2].strip() or otherwise
    if rest[:1] in ("", ">", "|", "&", "*", "!", "[", "{"):
        return otherwise
    return re.split(r"[,}]|\s#", rest, maxsplit=1)[0].strip() or otherwise


def _judgements(text: str) -> set[tuple]:
    """Each judged entry of a passages.yaml text, as the words it judges and who judged them
    when. A text YAML cannot read is taken to judge whatever it names a judge in, so that an
    edit leaving the file unreadable is put to the person where it names one."""
    import yaml

    try:
        document = yaml.safe_load(text)
    except Exception:  # noqa: BLE001 - `2026-02-30` is a ValueError (round 1 of #386)
        return {
            ("", "", str(match.start()), "",
             _named_after(text, match, "a judge in a text YAML cannot read"), "")
            for match in _JUDGED_BY.finditer(text)
        }  # fmt: skip
    entries = document.get("passages") if isinstance(document, dict) else None
    judged = set()
    for entry in entries if isinstance(entries, list) else []:
        if not isinstance(entry, dict) or entry.get("judged_by") in (None, ""):
            continue
        judged.add(tuple(
            str(entry.get(field)) for field in
            ("sentence", "citekey", "passage", "support", "judged_by", "judged_on")
        ))  # fmt: skip
    return judged


def _decides(path: Path, payload: dict) -> str | None:
    """Why an edit of the project's design/methods_review.yaml is a person's to make, or None
    where it leaves every decision as it was, over the method it was of.

    Whether this study takes a method from another is the decision of the person
    `decided_by` names. G12 refuses a model's name there, and cannot tell a person's name
    typed by an agent from the person's own; nor a decision left standing while an agent
    changes the method it was of, nor one taken away. So an edit after which the decided
    methods are not the ones the file held before, word for word, is put to the person, as an
    edit of a passage's judgement is (`_judges`)."""
    from manuscript_guard.methods_review import REVIEW

    found = _relative_to_project(path)
    if found is None or found[1] != REVIEW.as_posix():
        return None
    relative = found[1]
    before, after = _whole_texts(payload, path)
    if after is None:
        if not any(_DECIDED_BY.search(text) for text in before):
            return None
        names = "a decision it touches or keeps"
    elif (unread := _unread(_DECIDED_BY, after, before[0])) is not None:
        if not unread:
            return None
        names = unread
    else:
        now, then = _decisions(after), _decisions(before[0])
        decided = (now - then) + (then - now)
        if not decided:
            return None
        names = ", ".join(dict.fromkeys(str(entry[-2]) for entry in sorted(decided)))
    return (
        f"{relative}: this edit records, takes away, or leaves standing over a method it "
        f"changes, a person's decision to adopt, adapt or reject a method of another study "
        f"({names}). That is the person's decision, and G12 cannot tell a name an agent typed "
        f"from theirs."
    )


#: A decider named in a methods review, in block or flow style, on a line that is not a
#: comment.
_DECIDED_BY = re.compile(r"""(?m)^(?![ \t]*#).*?\bdecided_by["']?[ \t]*:""")


def _decisions(text: str) -> Counter:
    """Each decided method of a methods review's text, as the study, the method's field,
    label and words, and the decision, counted: two like methods are two (round 1 of #386).
    A text YAML cannot read, a date that is not one among them, is taken to decide whatever
    it names a decider in."""
    import yaml

    try:
        document = yaml.safe_load(text)
    except Exception:  # noqa: BLE001 - `2026-02-30` is a ValueError, not a YAML error
        return Counter(
            ("", "", "", str(match.start()), "", "",
             _named_after(text, match, "a decider in a text YAML cannot read"), "")
            for match in _DECIDED_BY.finditer(text)
        )  # fmt: skip
    studies = document.get("studies") if isinstance(document, dict) else None
    decided: Counter = Counter()
    for study in studies if isinstance(studies, list) else []:
        methods = study.get("methods") if isinstance(study, dict) else None
        for method in methods if isinstance(methods, list) else []:
            decision = method.get("decision") if isinstance(method, dict) else None
            if not isinstance(decision, dict) or decision.get("decided_by") in (None, ""):
                continue
            decided[(
                str(study.get("citekey")), str(method.get("field")), str(method.get("label")),
                str(method.get("passage")), str(decision.get("choice")),
                str(decision.get("why")), str(decision.get("decided_by")),
                str(decision.get("decided_on")),
            )] += 1  # fmt: skip
    return decided


def _answers(path: Path, payload: dict) -> str | None:
    """Why an edit of the project's literature/currency.yaml is a person's to make, or None
    where it leaves every person's decision and every answer as they were, over the sentence
    and the work they were of.

    The rules decide an entry from its readings (`by: rules`); a person may overrule them,
    with why, and only a person answers a proposed change. G7 refuses a model's name under
    `by`, and cannot tell a person's name typed by an agent from the person's own, nor one
    taken away. So an edit after which those are not the ones the file held before, word for
    word, is put to the person, as an edit of a passage's judgement is (`_judges`)."""
    relative = _in_literature(path, "currency.yaml")
    if relative is None:
        return None
    before, after = _whole_texts(payload, path)
    if after is None:
        if not any(_SAID_BY.search(text) for text in before):
            return None
        names = "a decision or an answer it touches or keeps"
    elif (unread := _unread(_SAID_BY, after, before[0])) is not None:
        if not unread:
            return None
        names = unread
    else:
        now, then = _persons_said(after), _persons_said(before[0])
        changed = (now - then) + (then - now)
        if not changed:
            return None
        names = ", ".join(dict.fromkeys(entry[-1] for entry in sorted(changed)))
    return (
        f"{relative}: this edit records, takes away, or leaves standing over a sentence it "
        f"changes, a person's decision on a cited work or their answer to a proposed change "
        f"({names}). That is the person's, and G7 cannot tell a name an agent typed from "
        f"theirs."
    )


def _in_literature(path: Path, name: str) -> object:
    """The project's own `literature/<name>`, as it is written from the project's folder, or
    None where `path` is another file."""
    if path.name != name:
        return None
    found = _relative_to_project(path)
    if found is None:
        return None
    root, relative = found
    from manuscript_guard.contracts import ContractError, load_paths

    try:
        project, _said = load_paths(root)
        wanted = project.path("literature") / name
    except (ContractError, ValueError, OSError):
        wanted = root / "literature" / name
    return relative if path.resolve() == wanted.resolve() else None


#: A `by:` of literature/currency.yaml, in block or flow style, on a line that is not a
#: comment; not `marked_by`, which an agent may write.
_SAID_BY = re.compile(r"""(?m)^(?![ \t]*#).*?(?<![\w-])["']?by["']?[ \t]*:""")


def _persons_said(text: str) -> Counter:
    """Each person's decision and each answer of a currency.yaml text, with the entry, the
    sentence and the work it is of, counted. A decision the rules wrote is left out: the
    gate holds it to the readings."""
    import yaml

    document = yaml.safe_load(text)
    entries = document.get("entries") if isinstance(document, dict) else None
    said: Counter = Counter()
    for entry in entries if isinstance(entries, list) else []:
        if not isinstance(entry, dict):
            continue
        for part in ("decision", "answer"):
            given = entry.get(part)
            if not isinstance(given, dict) or given.get("by") in (None, ""):
                continue
            # A decision the rules wrote is held to the readings by the gate; an answer is a
            # person's whatever it names, `rules` included, which the gate refuses there.
            if part == "decision" and given.get("by") == "rules":
                continue
            said[(
                str(entry.get("id")), str(entry.get("sentence")), str(entry.get("citekey")),
                part, tuple(sorted((str(key), str(value)) for key, value in given.items())),
                str(given.get("by")),
            )] += 1  # fmt: skip
    return said


#: A topic left out, and a topic's id, as literature/topics.yaml writes the keys, in block or
#: flow style, on a line that is not a comment.
_LEFT_OUT = re.compile(r"""(?m)^(?![ \t]*#).*?(?<![\w-])["']?left_out["']?[ \t]*:""")
_TOPIC_ID = re.compile(r"""(?m)^(?![ \t]*#).*?(?<![\w-])["']?id["']?[ \t]*:""")
#: What a patch's line says of a topic left out: the key itself, or one under it.
_LEAVING = re.compile(
    r"""(?m)^(?![ \t]*#).*?(?<![\w-])["']?(?:left_out|why|by|decided_on)["']?[ \t]*:"""
)


def _drops(path: Path, payload: dict) -> str | None:
    """Why an edit of the project's literature/topics.yaml is an author's to make, or None
    where it leaves out no topic, and leaves each one left out as it was, with its reason.

    What a paper leaves out is its authors' to decide (Basile, 2026-12-20). G7 refuses a model's
    name under `left_out`, and cannot tell a name an agent typed from the author's word, nor see
    a topic taken out of the list, which is one dropped with nothing recorded. An agent adds a
    topic, and gives one its sections or its searches, without asking."""
    relative = _in_literature(path, "topics.yaml")
    if relative is None:
        return None
    before, after = _whole_texts(payload, path)
    command = payload.get("tool_input", {}).get("command")
    if payload.get("tool_name") == PATCH_TOOL and isinstance(command, str):
        after = text_after(command, path, Path(payload.get("cwd") or Path.cwd()))
    if after is None:
        if not _patch_drops(before[0], before[1::2], before[2::2]):
            return None
        names = "a topic it touches"
    else:
        then, now = _topics_kept(before[0]), _topics_kept(after)
        if then is None or now is None:
            if not any(_LEFT_OUT.search(text) for text in (before[0], after)):
                return None
            names = "a topic of a text YAML cannot read"
        else:
            changed = [one for one in dict.fromkeys((*then, *now))
                       if (one not in now) or then.get(one, ("", None))[1] != now[one][1]]
            if not changed:
                return None
            names = ", ".join(repr((now.get(one) or then[one])[0]) for one in changed)
    return (
        f"{relative}: this edit leaves a topic out of the paper, changes why one was left out, or "
        f"takes one off the list ({names}). What the paper leaves out is its authors' to decide, "
        f"and G7 cannot tell a name an agent typed from theirs."
    )


def _patch_drops(text: str, removed: list[str], added: list[str]) -> bool:
    """Whether the stretches a change takes away and writes are of a topic left out, or take one
    off the list, where the change does not fit the file, so that what it leaves is not known. The
    tool refuses such a change itself; read by its lines, a key of the decision, a topic's id
    taken away, or a line of a reason that runs over several is enough."""
    if any(_LEAVING.search(one) for one in (*removed, *added)) or \
            any(_TOPIC_ID.search(one) for one in removed):  # fmt: skip
        return True
    kept = _topics_kept(text)
    if kept is None:
        return _LEFT_OUT.search(text) is not None
    reasons = [" ".join(str(said.get("why") or "").split())
               for _name, said in kept.values() if isinstance(said, dict)]  # fmt: skip
    lines = [" ".join(line.split()) for one in removed for line in one.splitlines()]
    return any(line and line in reason for line in lines for reason in reasons)


def _topics_kept(text: str) -> dict[str, tuple[str, object]] | None:
    """Each topic of a topics.yaml text by its id, with its name and what is said of leaving it
    out; None where YAML cannot read the text."""
    import yaml

    try:
        document = yaml.safe_load(text)
    except Exception:  # noqa: BLE001 - `2026-02-30` is a ValueError, not a YAML error
        return None
    topics = document.get("topics") if isinstance(document, dict) else None
    return {
        str(topic.get("id")): (str(topic.get("name") or topic.get("id")), topic.get("left_out"))
        for topic in (topics if isinstance(topics, list) else []) if isinstance(topic, dict)
    }  # fmt: skip


def _whole_texts(payload: dict, path: Path) -> tuple[list[str], str | None]:
    """The file as it is and as the edit leaves it, where the edit says that whole; where it
    says only the lines or stretches it changes (a patch, an edit whose text is not in the
    file), those stretches and the file as it is, and None for after."""
    tool_input = payload.get("tool_input", {})
    on_disk = path.read_text(encoding="utf-8", errors="replace") if path.is_file() else ""
    if "content" in tool_input:
        return [on_disk], str(tool_input["content"])
    edits = tool_input.get("edits") or [tool_input]
    if any("new_string" in edit for edit in edits):
        after = on_disk
        for edit in edits:
            old, new = str(edit.get("old_string", "")), str(edit.get("new_string", ""))
            if not old or old not in after:
                stretches = [str(one.get(part, "")) for one in edits
                             for part in ("old_string", "new_string")]  # fmt: skip
                return [on_disk, *stretches], None
            after = after.replace(old, new, -1 if edit.get("replace_all") else 1)
        return [on_disk], after
    command = tool_input.get("command")
    if payload.get("tool_name") == PATCH_TOOL and isinstance(command, str):
        removed, added = _patch_lines(command, path, Path(payload.get("cwd") or Path.cwd()))
        if removed or added:
            return [on_disk, "\n".join(removed), "\n".join(added)], None
    return [on_disk], on_disk


def _texts_of(
    payload: dict, path: Path, names: Callable[[str], list[str]] | None = None
) -> tuple[list[str], list[str]]:
    """The attesters a file named before an edit and after it, or the names `names` reads.

    A Write replaces the file, so before is the file on disk and after is what is written. An
    Edit is applied to the file on disk, so that a name changed on its own, `"Ada"` to
    `"Bo"`, with no `attested_by:` in the stretch, is read as the change it is (round 1 of
    #264). Where an edit's text is not in the file, the tool will refuse it, and the two
    stretches are compared. A patch removes and adds whole lines, and before and after are
    those lines of this file's part of it.
    """
    read = names or _attesters
    tool_input = payload.get("tool_input", {})
    on_disk = path.read_text(encoding="utf-8", errors="replace") if path.is_file() else ""
    if "content" in tool_input:
        return read(on_disk), read(str(tool_input["content"]))
    edits = tool_input.get("edits") or [tool_input]
    if any("new_string" in edit for edit in edits):
        after = on_disk
        for edit in edits:
            old, new = str(edit.get("old_string", "")), str(edit.get("new_string", ""))
            if not old or old not in after:
                return (
                    [name for one in edits for name in read(str(one.get("old_string", "")))],
                    [name for one in edits for name in read(str(one.get("new_string", "")))],
                )
            after = after.replace(old, new, -1 if edit.get("replace_all") else 1)
        return read(on_disk), read(after)
    command = tool_input.get("command")
    if payload.get("tool_name") == PATCH_TOOL and isinstance(command, str):
        removed, added = _patch_lines(command, path, Path(payload.get("cwd") or Path.cwd()))
        return read("\n".join(removed)), read("\n".join(added))
    return [], []


def _patch_lines(patch: str, path: Path, base: Path) -> tuple[list[str], list[str]]:
    """The lines a patch removes from `path` and the lines it adds to it."""
    removed: list[str] = []
    added: list[str] = []
    mine = False
    for line in patch.replace("\r\n", "\n").split("\n"):
        header = line.strip()
        for marker in (_PATCH_ADD, _PATCH_UPDATE, _PATCH_DELETE, _PATCH_MOVE):
            if header.startswith(marker):
                named = (base / header[len(marker) :]).resolve()
                mine = named == path.resolve() and marker != _PATCH_DELETE
                break
        else:
            if mine and line.startswith("+"):
                added.append(line[1:])
            elif mine and line.startswith("-"):
                removed.append(line[1:])
    return removed, added


def _refusal(path: Path, projects: dict[Path, dict[str, str]]) -> str | None:
    """Why this file may not be written by hand, or None where it may."""
    found = _relative_to_project(path)
    if found is None:
        return None
    root, relative = found

    if any(relative.startswith(prefix) for prefix in ALLOWED):
        return None

    if root not in projects:
        projects[root] = _relocated(root)
    for name, configured in projects[root].items():
        relative = relative.replace(f"{configured}/", f"{name}/", 1)

    for prefix, suffix, why in FORBIDDEN:
        if relative.startswith(prefix) and relative.endswith(suffix):
            return f"{relative} is generated, not written. {why}."
    for pattern, why in (COPIED, SENT_COPY, ASSISTANT_RECORD):
        if pattern.match(relative):
            return f"{relative} is generated, not written. {why}."
    return None


#: A line of a round's note that says something of the manuscript sent: one of its fields, or
#: a digest under one.
_RECORDED_LINE = re.compile(r"\bsubmitted_(?:files|paragraphs|copy|sha256)\b|\b[0-9a-f]{64}\b")


def _records_the_assistant(path: Path, payload: dict) -> str | None:
    """Why a file beside the writing assistant's records may not be written, or None where it may:
    it says that it is one, or would, and whatever its name it is then read as one."""
    found = _relative_to_project(path)
    if found is None or not BESIDE_RECORDS.match(found[1]):
        return None
    before, after = _whole_texts(payload, path)
    if any(RECORD_SAYS in text for text in (*before, after or "")):
        return f"{found[1]} is generated, not written. {ASSISTANT_RECORD[1]}."
    return None


def _keeps_the_record(before: str, after: str) -> bool:
    """Whether two texts of a round's note record the same of the manuscript sent. Where YAML
    cannot read one of them, as with a colon typed bare in a reply, both are read by their
    lines: a mapping is never equal to a list of lines, and an edit of a point was refused."""
    import yaml

    from manuscript_guard.sent_copy import RECORDED, SEAL

    texts = (before, after)
    try:
        documents = [yaml.safe_load(text) for text in texts]
    except Exception:  # noqa: BLE001 - `2026-02-30` is a ValueError, not a YAML error
        old, new = ([line.strip() for line in text.splitlines() if _RECORDED_LINE.search(line)]
                    for text in texts)  # fmt: skip
        return old == new
    old, new = ({key: one[key] for key in (*RECORDED, SEAL) if one.get(key)}
                if isinstance(one, dict) else {} for one in documents)  # fmt: skip
    return old == new


def _baseline(path: Path, payload: dict) -> str | None:
    """Why an edit of a round's note may not be made, or None where it may: it changes what
    the note records of the manuscript as submitted, which a claimed revision is checked
    against. The points under it are the authors' to write, and an agent's with them."""
    found = _relative_to_project(path)
    if found is None or not ROUND_NOTE.match(found[1]):
        return None
    before, after = _whole_texts(payload, path)
    if after is None:
        command = payload.get("tool_input", {}).get("command")
        if isinstance(command, str):
            after = text_after(command, path, Path(payload.get("cwd") or Path.cwd()))
    if after is None:
        # An edit whose text is not in the file, which the tool will refuse: only what it
        # would change.
        if not any(_RECORDED_LINE.search(text) for text in before[1:]):
            return None
    elif _keeps_the_record(before[0], after):
        return None
    return (
        f"{found[1]}: this edit changes what the round records of the manuscript as submitted, "
        f"which every claimed revision is checked against. `manuscript-guard respond --open` "
        f"writes it. Write the points under `reviewers:` and leave the `submitted_` lines as "
        f"they are; where they are of the wrong version, `respond --sent <folder>` or `respond "
        f"--open --sent <folder>` takes the version that was sent."
    )


def after_edit(payload: dict) -> int:
    """Classify the numbers in a manuscript file the moment it is saved."""
    notes = [
        note
        for path in _edited_paths(payload, after=True)
        if (note := _or_nothing(_note_on, path))
    ]
    if not notes:
        return 0
    return _context("PostToolUse", "\n".join(notes))


def _note_on(path: Path) -> str | None:
    """What to say about a file that was just written, or None where there is nothing."""
    if path.suffix.lower() == ".tex":
        # A `.tex` outside the manuscript, under `analysis/`, is noted as any file there is
        # (round 1 of step 12).
        return _latex_note(path) or _analysis_note(path)
    if path.suffix.lower() != ".md":
        return _analysis_note(path)
    found = _relative_to_project(path)
    if found is None:
        return None
    root, relative = found

    from manuscript_guard.classify import UNCLASSIFIED, Classifier
    from manuscript_guard.contracts import load_paths
    from manuscript_guard.text.masking import mask
    from manuscript_guard.text.tokens import find_atoms

    project, said = load_paths(root)
    if not _in_manuscript(path, project):
        return None

    classifier = Classifier.load(project.extra_conventions, project.extra_terms)
    text = path.read_text(encoding="utf-8", errors="replace")
    loose = [
        (atom.line, atom.text)
        for atom in find_atoms(text, mask(text))
        if classifier.classify(atom).kind == UNCLASSIFIED
    ]
    if not loose:
        return _stopped(said) or None

    listed = "; ".join(f"line {line}: {text!r}" for line, text in loose[:6])
    more = f" (+{len(loose) - 6} more)" if len(loose) > 6 else ""
    # A trial's name, "MA.17R", is no number and no writing convention (HTA B6).
    named = next((text for _line, text in loose if text[:1].isalpha()), None)
    name = (f" If {named!r} is a name, a trial's or a gene's, declare it under `terms:` "
            "instead." if named else "")  # fmt: skip
    return (
        f"{relative} has {len(loose)} number(s) bound to nothing — {listed}{more}. "
        f"Bind each with {{{{results.<key>}}}} or {{{{lit.<key>}}}}, or add it to "
        f"`conventions:` in paper.yaml with a reason.{name}" + _stopped(said, " ")
    )


def _in_manuscript(path: Path, project) -> bool:
    """Whether `path` is under the project's manuscript folder, wherever `paths:` puts it."""
    try:
        path.resolve().relative_to(project.path("manuscript").resolve())
    except (ValueError, OSError):
        return False
    return True


def _stopped(said: str | None, before: str = "") -> str:
    """The sentence `check` stops on for an entry under `paths`, to say after an edit of the
    manuscript, or nothing where every entry names a folder it can read (`load_paths`). The note
    said nothing in such a project: the numbers it names are found with that entry's usual
    folder, and the sentence says why `check` will not report them until it is put right."""
    if not said:
        return ""
    return f"{before}{said}. `manuscript-guard check` stops there until it is put right."


def _latex_note(path: Path) -> str | None:
    """What to say of a LaTeX manuscript's file just saved: its numbers bound to nothing, as
    G2 reads them through the include tree (step 12)."""
    found = _relative_to_project(path)
    if found is None:
        return None
    root, relative = found

    from manuscript_guard.binding import unbound
    from manuscript_guard.contracts import load_namespace, load_paths
    from manuscript_guard.gates.numbers import _is_latex

    project, said = load_paths(root)
    if not _is_latex(project):
        return None
    wanted = path.resolve()
    namespace = load_namespace(project)[0]
    loose = [(item.line, item.text) for item in unbound(project, namespace, offers=False)
             if item.path.resolve() == wanted]  # fmt: skip
    if not loose:
        return (_in_manuscript(path, project) and _stopped(said)) or None
    listed = "; ".join(f"line {line}: {text!r}" for line, text in loose[:6])
    more = f" (+{len(loose) - 6} more)" if len(loose) > 6 else ""
    return (
        f"{relative} has {len(loose)} number(s) bound to nothing — {listed}{more}. "
        f"Bind each with \\mg{{results.<key>}} or \\mg{{lit.<key>}}, or add it to "
        f"`conventions:` in paper.yaml with a reason." + _stopped(said, " ")
    )


def _analysis_note(path: Path) -> str | None:
    found = _relative_to_project(path)
    if found is None:
        return None
    _root, relative = found
    if not relative.startswith("analysis/"):
        return None
    return (
        f"{relative} changed. The results it wrote are now stale until it is re-run, and "
        f"the Methods may no longer describe it (`manuscript-guard methods`)."
    )
