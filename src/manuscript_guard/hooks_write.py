"""The hook on an edit: what may not be written, and what is said after one.

`guard_write` refuses an edit to a file that something else generates, and puts to the
author an edit that makes a statement only they can make, as the guard answers (`guard.py`).
`after_edit` says what an edit left to do. Neither loads the gates: both fire on every edit.
`hooks.py` has the rules and the other handlers.
"""

from __future__ import annotations

from pathlib import Path

from manuscript_guard import guard
from manuscript_guard.hooks_base import (
    _ask,
    _context,
    _deny,
    _edited_paths,
    _or_nothing,
    _relative_to_project,
)


def guard_write(payload: dict) -> int:
    """The guard's answer to an edit, as the agent tool reads one. What the guard cannot tell
    goes through: a hook must never break the session."""
    answer = guard.asked(payload)
    if answer.says == guard.REFUSED:
        return _deny("PreToolUse", answer.why)
    return 0 if answer.allowed else _ask("PreToolUse", answer.why, payload)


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
    letter = _letter_at(path, project)
    if letter is None and not _in_manuscript(path, project):
        return None

    classifier = Classifier.load(project.extra_conventions, project.extra_terms)
    text = path.read_text(encoding="utf-8", errors="replace")
    if letter is not None:
        from manuscript_guard.covering_letter import facts
        from manuscript_guard.gates.covering_letter import typed_numbers

        loose = [(atom.line, atom.text)
                 for atom in typed_numbers(text, classifier, facts(project, letter))]  # fmt: skip
    else:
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


def _letter_at(path: Path, project):
    """The covering letter of the next submission, where `path` is its file."""
    from manuscript_guard import covering_letter

    if path.parent.name != covering_letter.FOLDER:
        return None
    letter = covering_letter.of(project)
    return letter if letter is not None and letter.path.resolve() == path.resolve() else None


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
