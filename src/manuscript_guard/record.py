"""Writing a review record, so that G11 is a checklist rather than a wall.

G11 blocks submission until a panel exists and every reviewer in it has filed a record, and
there was no command that produced one. An author reaching that gate had to read the schema,
work out where the file goes, compute a SHA-256 of a canonical join of their own manuscript,
and get all of it right — for a file the toolkit could write. The predictable outcome is not
a carefully hand-written record; it is `--skip-checks`.

What this deliberately does *not* offer is a way to re-stamp a record after the manuscript
has changed. That one keystroke would turn the whole review system into theatre: the digest
is the only thing distinguishing "somebody read this version" from "somebody read a version".
When the manuscript moves, G11 says to re-review or to accept that the finding list describes
a version nobody will read, and both of those are decisions for a person.
"""

from __future__ import annotations

import contextlib
import os
import time
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Any

VERDICTS = ("pass", "minor-revision", "major-revision", "reject")
#: A reader's name is part of a file name, and file systems stop at 255 bytes for the whole
#: of it. Counted in bytes of UTF-8, which is what those limits count.
MAX_READER_NAME = 120
FIGURE_VERDICTS = ("pass", "concerns")
#: How long one writer waits for another to finish with a panel file, and how old a lock
#: has to be before it is taken for one a writer left behind when it died. Writing a panel
#: takes milliseconds.
LOCK_WAIT_SECONDS = 30.0
LOCK_STALE_SECONDS = 120.0
#: How long a lock that cannot be made, with none there to wait for, is tried for.
LOCK_DENIED_SECONDS = 2.0


class RecordError(Exception):
    """The record cannot be written, and saying why is more use than writing it wrongly."""


@dataclass(frozen=True)
class Written:
    """The record written, and the panel its reviewer is on; of a figure read before, where the
    reading it had is kept, and that reading's record."""

    path: Path
    panel: Path | None
    earlier: Path | None = None
    was: dict[str, Any] | None = None


@contextlib.contextmanager
def panel_lock(panel: Path) -> Iterator[None]:
    """Hold a panel file for one writer while it is read, changed and written back.

    Several models' readings are filed by several processes at the same moment, and each
    adds its reader to the panel. With nothing between them, six writers at once left the
    panel naming two, three or five of the six readers, and the gate does not read a reading
    the panel does not name. The lock is a file beside the panel, made with exclusive
    create, which every file system this runs on does atomically.

    Every way round the loop pauses and looks at the clock. A folder that cannot be written
    to made no lock and left none to wait for, and the first version waited for it without
    a pause and without an end.

    The folder made for the lock is left where it is, empty or not. A version that took it
    away again when its writer was refused took it from under a writer waiting for the same
    lock, which ended in a traceback. The one refusal that would make a folder, a reviewer
    with no remit in a project with no `review/` yet, is made before the lock is asked for;
    otherwise `review --record` reads its round's panel only while holding this lock.
    Earlier rounds' panels, read for a returning reviewer's remit, are read without
    theirs: DESIGN.md, Known gaps.
    """
    lock = panel.with_name(panel.name + ".lock")
    lock.parent.mkdir(parents=True, exist_ok=True)
    _take(lock, panel)
    try:
        yield
    finally:
        with contextlib.suppress(OSError):
            lock.unlink()


def _take(lock: Path, panel: Path) -> None:
    started = time.monotonic()
    denied_since: float | None = None
    while True:
        denied: PermissionError | None = None
        try:
            os.close(os.open(lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY))
            return
        except FileExistsError:
            pass
        except FileNotFoundError:
            # The folder went while this writer waited: somebody tidied it away.
            lock.parent.mkdir(parents=True, exist_ok=True)
        except PermissionError as exc:
            # Windows says this while another writer is removing its lock, for an instant.
            # Any system says it for a folder that cannot be written to, and goes on
            # saying it, with no lock there to wait for.
            denied = exc
        now = time.monotonic()
        try:
            age: float | None = time.time() - lock.stat().st_mtime
        except OSError:
            age = None
        if denied is None or age is not None:
            denied_since = None
        elif denied_since is None:
            denied_since = now
        elif now - denied_since > LOCK_DENIED_SECONDS:
            raise RecordError(
                f"{lock.parent.name}/ cannot be written to ({denied.strerror or 'refused'}), "
                f"so {panel.name} was not changed and nothing was written"
            )
        if age is not None and age > LOCK_STALE_SECONDS:
            with contextlib.suppress(OSError):
                lock.unlink()
        if now - started > LOCK_WAIT_SECONDS:
            there = "is there" if age is None else f"has been there for {age:.0f} s"
            raise RecordError(
                f"{panel.name} is being written by another manuscript-guard, or one that "
                f"stopped part way: {lock.name} {there}. Nothing was written. Run the "
                "command again, or delete that file if nothing else is running"
            )
        time.sleep(0.05)


def _yaml_dump(document: dict) -> str:
    import yaml

    return yaml.safe_dump(document, sort_keys=False, allow_unicode=True, width=88)


def _ensure_panel(project, round_number: int, reviewer: str, remit: str, today: date) -> Path:
    """The reviewer belongs to a declared panel, or the record is a note nobody asked for.

    A panel names who is responsible for noticing what. Extending an existing one rather than
    replacing it, because the other reviewers' remits are the round's design.
    """
    path, document, reviewers, joins_with = _joining(project, round_number, reviewer, remit)
    if joins_with is None:
        return path

    reviewers.append({"id": reviewer, "remit": joins_with})
    if document is None:
        document = {
            "schema": "manuscript-guard/panel/1",
            "round": round_number,
            "opened_on": today.isoformat(),
        }
    document["reviewers"] = reviewers
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(_yaml_dump(document), encoding="utf-8", newline="\n")
    return path


def _joining(
    project, round_number: int, reviewer: str, remit: str
) -> tuple[Path, dict | None, list, str | None]:
    """The panel as it stands, and the remit this reviewer joins it with: None when the
    reviewer is on it already. Raises when there is no remit to join with. Writes nothing,
    so it is also asked before the panel's lock is, where a refusal leaves nothing behind.
    """
    from manuscript_guard.contracts._schema import read_structured
    from manuscript_guard.gates.review import panel_path

    path = panel_path(project, round_number)
    document = (read_structured(path) or {}) if path.exists() else None
    reviewers = list((document or {}).get("reviewers") or [])
    if any(entry.get("id") == reviewer for entry in reviewers):
        return path, document, reviewers, None

    # A reviewer who was on an earlier panel keeps their remit unless the caller states a
    # new one. Asking again for every round is friction that teaches people to type
    # anything, and "same reviewer, next round" is the ordinary case a revision produces.
    if not remit:
        remit = _remit_from_earlier_panels(project, reviewer, round_number)
    if not remit:
        where = f"in {path.name}" if document else f"on any panel before round {round_number}"
        raise RecordError(
            f"{reviewer!r} is not {where}. Pass --remit to say what this reviewer is "
            f"responsible for noticing; two reviewers with the same remit are one reviewer, "
            f"which is the question the panel file exists to make somebody answer"
        )
    return path, document, reviewers, remit


def _name_reader(panel: Path, reviewer: str, reader: str) -> str:
    """List `reader` among the readers the panel asks of `reviewer`, if it is not there, and
    give the reader's name as the panel now spells it.

    The panel says who reads each remit, and G11 reads a named file only when the panel
    names its reader. So filing a named reading names the reader, the way filing a record
    puts the reviewer on the panel: a reading the gate would then not count is not filed.
    A reader already listed under another spelling of the same name is left as the panel
    has it, and the reading takes that spelling: a printed command names a reader whose
    name no shell reads alike by the name its file is filed under (`reading_word`), and
    `--reading dr-bob-smith` would otherwise have filed `Dr "Bob" Smith` as `dr-bob-smith`.
    Where two names the panel lists make that one file name, which G11 reports, the name
    typed is kept.
    """
    from manuscript_guard.contracts._schema import read_structured
    from manuscript_guard.gates.review import reading_slug

    document = read_structured(panel) or {}
    for entry in document.get("reviewers") or []:
        if entry.get("id") != reviewer:
            continue
        listed = [str(name) for name in entry.get("readers") or []]
        spelled = [name for name in listed if reading_slug(name) == reading_slug(reader)]
        if spelled:
            return spelled[0] if len(spelled) == 1 else reader
        entry["readers"] = [*listed, reader]
        panel.write_text(_yaml_dump(document), encoding="utf-8", newline="\n")
        return reader
    return reader


def _remit_from_earlier_panels(project, reviewer: str, before: int) -> str:
    from manuscript_guard.contracts._schema import read_structured
    from manuscript_guard.gates.review import panels

    for number, path in sorted(panels(project), reverse=True):
        if number >= before:
            continue
        for entry in (read_structured(path) or {}).get("reviewers") or []:
            if entry.get("id") == reviewer:
                return str(entry.get("remit") or "")
    return ""


def write_review(
    project,
    reviewer: str,
    *,
    verdict: str,
    round_number: int = 1,
    reviewed_by: str | None = None,
    remit: str = "",
    summary: str = "",
    reading: str | None = None,
    today: date | None = None,
) -> Written:
    """Record that `reviewer` has read the manuscript as it now stands.

    Written after the reading, not before it: the verdict is required, because a record with
    a placeholder verdict is a claim that somebody looked. Findings are prose and are added
    by editing the file; the point of this command is the part a person cannot be expected to
    get right by hand, which is the digest of what they read.

    `reading` names who made this reading, where the remit is read more than once: a model
    and a co-author, or several models. It is a record of its own beside the reviewer's plain
    one, so a second reader never needs the first one's record to be overwritten.
    """
    import re

    from manuscript_guard.gates.review import (
        file_digests,
        manuscript_digest,
        panel_path,
        reading_path,
    )

    if not re.fullmatch(r"[a-z][a-z0-9-]*", reviewer):
        raise RecordError(
            f"{reviewer!r} names a file, so it must be lowercase letters, digits and hyphens"
        )
    if verdict not in VERDICTS:
        raise RecordError(f"verdict must be one of {', '.join(VERDICTS)}")
    if round_number < 1:
        raise RecordError("rounds are numbered from 1")
    reading = _reader_named(reading)

    today = today or date.today()
    path = reading_path(project, round_number, reviewer, reading)
    exists = RecordError(
        f"{path.name} already exists in round {round_number}. If the manuscript has "
        f"changed since, re-read it and record the new reading as a further round rather "
        f"than restamping this one — the digest is the only thing separating 'somebody "
        f"read this version' from 'somebody read a version'"
    )
    if path.exists():
        raise exists

    held = panel_path(project, round_number)
    if not held.parent.exists():
        # No `review/` yet: a reviewer with no remit is refused here, before a folder is
        # made for the lock. Only then. Where the folder exists a panel may, and a writer
        # that holds it empties the file before filling it: read in that instant, outside
        # the lock, it named no reviewers, and a reading for a reviewer who was on the
        # panel was refused for want of a remit it did not need.
        _joining(project, round_number, reviewer, remit)
    with panel_lock(held):
        panel = _ensure_panel(project, round_number, reviewer, remit, today)
        if reading:
            reading = _name_reader(panel, reviewer, reading)

    document = {
        "schema": "manuscript-guard/review/1",
        "round": round_number,
        "reviewer": reviewer,
        **({"reader": reading} if reading else {}),
        "reviewed_by": reviewed_by or reading or reviewer,
        "reviewed_on": today.isoformat(),
        "manuscript_sha256": manuscript_digest(project),
        "file_sha256": dict(sorted(file_digests(project).items())),
        "verdict": verdict,
    }
    if summary:
        document["summary"] = summary
    document["findings"] = []

    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        # Exclusive create. Two calls for one reader at the same moment both found no file
        # above, and the second to write replaced the first: a record re-stamped.
        with open(path, "x", encoding="utf-8", newline="\n") as handle:
            handle.write(
                "# Findings go below, each with an id, a severity and the finding itself. "
                "An empty\n"
                "# list is a reviewer who found nothing, which is a claim in its own right.\n"
                + _yaml_dump(document)
            )
    except FileExistsError:
        raise exists from None
    return Written(path=path, panel=panel)


def _reader_named(reading: str | None) -> str | None:
    """The reader `--reading` names, stripped, or a refusal where it cannot name a file."""
    from manuscript_guard.gates.review import reading_slug

    if reading is None:
        return None
    reading = reading.strip()
    if not reading_slug(reading):
        raise RecordError(
            "--reading names who made this reading and becomes part of the file's name, "
            "so it needs a letter or a digit: openai/<model>, or a person's name"
        )
    if len(reading_slug(reading).encode("utf-8")) > MAX_READER_NAME:
        raise RecordError(
            f"--reading becomes part of the file's name, and this one is over "
            f"{MAX_READER_NAME} bytes; name the reader more shortly"
        )
    return reading


def _panel_read(path: Path, read) -> dict:
    """A design panel's document, refused where it is not a mapping: a panel written as a
    YAML list raised an AttributeError from inside (F15 of the Known-gaps triage)."""
    document = read(path)
    if document is None:
        return {}
    if not isinstance(document, dict):
        raise RecordError(
            f"{path.as_posix()} is not a panel: it holds a {type(document).__name__} where "
            "a panel is a mapping with its `reviewers`. Put it right, and record again"
        )
    return document


def write_design_review(
    project,
    reviewer: str,
    *,
    verdict: str,
    round_number: int = 1,
    reviewed_by: str | None = None,
    remit: str = "",
    summary: str = "",
    reading: str | None = None,
    today: date | None = None,
) -> Written:
    """Record that `reviewer` has read the analysis plan, and the feasibility results, as
    they now stand: a design round's reading, under `review/design/`, with the digest of
    the plan it read. The panel is extended as `write_review` extends a manuscript round's,
    and a reviewer new to the design rounds needs a remit. `reading` names who made it, as
    for a manuscript round, and the panel then lists that reader for the reviewer."""
    import re

    from manuscript_guard.contracts._schema import read_structured
    from manuscript_guard.gates.design_review import (
        SCHEMA,
        design_panel_path,
        design_panels,
        design_record_path,
        plan_digest,
    )

    if not re.fullmatch(r"[a-z][a-z0-9-]*", reviewer):
        raise RecordError(
            f"{reviewer!r} names a file, so it must be lowercase letters, digits and hyphens"
        )
    if verdict not in VERDICTS:
        raise RecordError(f"verdict must be one of {', '.join(VERDICTS)}")
    if round_number < 1:
        raise RecordError("rounds are numbered from 1")
    reading = _reader_named(reading)
    today = today or date.today()
    path = design_record_path(project, round_number, reviewer, reading)
    if path.exists():
        raise RecordError(
            f"{path.name} already exists in design round {round_number}. If the plan has "
            "changed since, record the new reading as a further design round"
        )

    held = design_panel_path(project, round_number)
    refused = RecordError(
        f"{reviewer!r} is on no design panel yet. Pass --remit to say what this reviewer is "
        "to judge of the design: whether it supports the inference the plan intends, and "
        "which of its risks"
    )
    if not remit and not design_panels(project):
        raise refused  # before a folder is made for the lock
    held.parent.mkdir(parents=True, exist_ok=True)
    with panel_lock(held):
        if not remit:
            # A reviewer who was on an earlier design panel keeps their remit. Looked up
            # under the round's lock, as `review --record` looks up a manuscript round's
            # (F15 of the Known-gaps triage): before it, a panel being written was read.
            for _number, earlier in reversed(design_panels(project)):
                for entry in _panel_read(earlier, read_structured).get("reviewers") or []:
                    if isinstance(entry, dict) and entry.get("id") == reviewer and not remit:
                        remit = str(entry.get("remit") or "")
        panel = _panel_read(held, read_structured) if held.exists() else {}
        reviewers = list(panel.get("reviewers") or [])
        if not any(isinstance(entry, dict) and entry.get("id") == reviewer
                   for entry in reviewers):  # fmt: skip
            if not remit:
                raise refused
            reviewers.append({"id": reviewer, "remit": remit})
            panel = panel or {
                "schema": "manuscript-guard/panel/1",
                "round": round_number,
                "opened_on": today.isoformat(),
            }
            panel["reviewers"] = reviewers
            held.write_text(_yaml_dump(panel), encoding="utf-8", newline="\n")
        if reading:
            reading = _name_reader(held, reviewer, reading)

    document = {
        "schema": SCHEMA,
        "round": round_number,
        "reviewer": reviewer,
        **({"reader": reading} if reading else {}),
        "reviewed_by": reviewed_by or reading or reviewer,
        "reviewed_on": today.isoformat(),
        "plan_sha256": plan_digest(project),
        "verdict": verdict,
    }
    if summary:
        document["summary"] = summary
    document["findings"] = []
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        with open(path, "x", encoding="utf-8", newline="\n") as handle:
            handle.write(
                "# Findings go below, each with an id, a severity and the finding itself. "
                "An empty\n"
                "# list is a reviewer who found nothing, which is a claim in its own right.\n"
                + _yaml_dump(document)
            )
    except FileExistsError:
        raise RecordError(f"{path.name} already exists in design round {round_number}") from None
    return Written(path=path, panel=held)


@dataclass(frozen=True)
class Sealed:
    """A reading sealed, and what was found of its findings' quotes: empty where none of
    them quotes anything."""

    path: Path
    said: str = ""


def seal_review(
    project, reviewer: str, *, round_number: int = 1, reading: str | None = None
) -> Sealed:
    """Seal a reading filed by hand, once its findings are written: add `reading_sha256`.

    `review --run` seals each reading it files. One started by `review --record` has no
    findings when it is written, and they are typed in afterwards, so there is nothing to
    seal until then. This writes the seal once and refuses a reading that has one: a seal
    written again after an edit would hide the edit.

    The line is added at the end of the file, and nothing else in it is touched, so the
    reader's comments and wrapping stay as they were. The file is read again with the line
    added, and if it does not then say the same with the seal beside it, nothing is written.

    Where a finding quotes the manuscript, its quote is looked for first, now that the
    findings are complete, in the files whose digests the reading carries, and what was
    found is written before the seal as `quotes` (D1.3); and in paper.yaml's title and short
    title, which every reader read (Drug_Japan D41). Where one of those files has
    changed since, what was read is not here to read again: no check is made, and `said`
    says so. A finding that quotes nothing is in neither list, as a person may not quote.
    """
    from manuscript_guard.gates.review import reading_path

    if round_number < 1:
        raise RecordError("rounds are numbered from 1")
    path = reading_path(project, round_number, reviewer, reading)
    if not path.exists():
        raise RecordError(f"there is no {path.name} in round {round_number} to seal")
    return _seal(path, "review", lambda document: _quotes_read(project, document))


def seal_design_review(
    project, reviewer: str, *, round_number: int = 1, reading: str | None = None
) -> Path:
    """Seal a design round's reading once its findings are written, as `seal_review` seals
    a reading of the manuscript."""
    from manuscript_guard.gates.design_review import design_record_path

    if round_number < 1:
        raise RecordError("rounds are numbered from 1")
    path = design_record_path(project, round_number, reviewer, reading)
    if not path.exists():
        raise RecordError(f"there is no {path.name} in design round {round_number} to seal")
    return _seal(path, "design-review").path


def _quotes_read(project, document: dict) -> tuple[dict | None, str]:
    """What was found of a hand-filed reading's quotes in the files it carries the digests
    of, and the line that says it; None and why where no check could be made, and None and
    nothing where no finding quotes anything."""
    from manuscript_guard.anchoring import quoted, short_said, too_short
    from manuscript_guard.gates.review import file_digests, manuscript_digest

    findings = document.get("findings") or []
    if not findings or not ("provenance" in document or any(map(quoted, findings))):
        return None, ""
    carried = document.get("file_sha256")
    current = file_digests(project)
    if isinstance(carried, dict) and carried:
        names = sorted(carried)
        changed = [name for name in names if current.get(name) != carried[name]]
    else:
        names = sorted(current)
        whole = document.get("manuscript_sha256") == manuscript_digest(project)
        changed = [] if whole else ["the manuscript"]
    if changed:
        return None, (
            f"quotes not looked for: {', '.join(changed)} changed since the reading was "
            "filed, so what it read is not here to read again, and none of its findings is "
            "counted anchored or unanchored"
        )
    # A model must quote, a person may not (D1.2): a reading `review --run` filed, whose seal
    # was taken out, is a model's still (round 1 of #581).
    quotes, why = look_for(project, names, findings, every=set(names) == set(current),
                           must_quote="provenance" in document)  # fmt: skip
    # A quote too short to be looked for is told so, apart from one not found (Basile,
    # 2026-12-15, "Whole cells count").
    short = short_said(findings, quotes["unanchored"])
    counted = {str(finding["id"]): too_short(finding) for finding in findings}
    missed = [ident for ident in quotes["unanchored"] if counted.get(ident) is None]
    said = (
        f"quotes: {len(quotes['anchored'])} found in what the reading read, {len(missed)} not"
        + (f" ({', '.join(missed)})" if missed else "")
        + (f", {short}" if short else "")
        + why
    )
    return quotes, said


def look_for(
    project, names: list[str], findings: list[dict[str, Any]], *, every: bool, must_quote: bool
) -> tuple[dict[str, Any], str]:
    """What is found of the findings' quotes in the files `names` as they are now, as a record
    keeps it (`quotes` of the review schema); and, where the printed text could not be made,
    why. `every`: they are all the files of the manuscript."""
    from manuscript_guard.anchoring import read_of, sort_quotes, titles_read
    from manuscript_guard.quote_places import place_quotes

    written, printed, latex, why = _texts_read(project, names, every=every)
    # And paper.yaml's title and short title, which every reader read with the paper, each
    # a text of its own (Drug_Japan D41: the title in no file, a quote of it unanchored).
    titles = titles_read(project.paper)
    texts = [*written.values(), *printed.values(), *titles.values()]
    quotes: dict[str, Any] = sort_quotes(findings, read_of(texts, latex=latex),
                                         must_quote=must_quote)  # fmt: skip
    # The sentence each anchored quote stands in, as printed, or as written where a person
    # copied it so (`quote_places.py`).
    quotes["places"] = place_quotes(findings, quotes["anchored"], {**printed, **titles}, written,
                                    latex=latex)  # fmt: skip
    return quotes, why


#: What is said where the printed text could not be made, before the reason.
NOT_PRINTED = "the manuscript as the build prints it could not be made"


def _texts_read(
    project, names: list[str], *, every: bool
) -> tuple[dict[str, str], dict[str, str], bool, str]:
    """The files `names` under the manuscript directory as a person reads them, by name:
    Markdown without its front matter and comments and LaTeX as it is written, comments in,
    and as the build prints them, values and tables in; whether they are LaTeX; and, where the
    printed text could not be made, why. A LaTeX manuscript is printed as whole documents,
    named by their entry files, which count where the reading read every file."""
    from manuscript_guard.build.assemble import strip_front_matter
    from manuscript_guard.panel.prompt import PromptError, gather
    from manuscript_guard.text.masking import blank_comments
    from manuscript_guard.text.reader import LATEX, manuscript_format

    root = project.path("manuscript")
    latex = manuscript_format(root) == LATEX
    written: dict[str, str] = {}
    for name in names:
        try:
            text = (root / name).read_bytes().decode("utf-8", errors="replace")
        except OSError:
            continue
        text = text.replace("\r\n", "\n")
        written[name] = text if latex else blank_comments(strip_front_matter(text)[0])
    try:
        printed = gather(project).texts
    except PromptError as exc:
        return written, {}, latex, (
            f"; {NOT_PRINTED} ({exc}), so the quotes were looked for as the files are written only"
        )
    if latex:
        shown = dict(printed) if every else {}
    else:
        shown = {name: printed[name] for name in names if name in printed}
    return written, shown, latex, ""


def _no_yaml(path: Path, exc: Exception) -> str:
    """Why a record cannot be read, by the place where YAML stops: the parser's own message is
    several lines, with the reader's sentence and a caret under it."""
    mark = getattr(exc.__cause__, "problem_mark", None)
    if mark is None:
        return str(exc)
    return (
        f"{path.name} cannot be read as YAML: line {mark.line + 1}, column {mark.column + 1}: "
        f"{exc.__cause__.problem}. It is not sealed. A value that holds a colon and a space goes "
        "in quotes"
    )


def _key_twice(text: str) -> tuple[str, int] | None:
    """The first key that stands twice in one mapping of `text`, and the line of the second."""
    import yaml

    found, met, nodes = [], set(), [yaml.compose(text, Loader=yaml.SafeLoader)]
    while nodes:
        node = nodes.pop()
        if id(node) in met or not isinstance(node, yaml.CollectionNode):
            continue
        met.add(id(node))  # an alias leads to a node again
        if isinstance(node, yaml.SequenceNode):
            nodes += node.value
            continue
        keys: set[object] = set()
        for key, value in node.value:
            if key.value in keys:
                found.append((key.start_mark.line + 1, key.value))
            keys.add(key.value)
            nodes.append(value)
    line, key = min(found, default=(0, ""))
    return (key, line) if line else None


def _seal(path: Path, schema: str, quotes_check=None) -> Sealed:
    """Add `reading_sha256` to the reading at `path`, which fits `schema`, and before it what
    `quotes_check` finds of its quotes, where it is given and finds anything."""
    import yaml

    from manuscript_guard.contracts._schema import ContractError, read_structured, validate
    from manuscript_guard.gates.review import reading_digest

    try:
        document = read_structured(path)
    except ContractError as exc:
        raise RecordError(_no_yaml(path, exc)) from None
    twice = _key_twice(path.read_bytes().decode("utf-8"))
    if twice:
        raise RecordError(
            f"{path.name}: `{twice[0]}` is written twice in one place, on line {twice[1]} the "
            "second time. YAML keeps the last and drops the other, so it is not sealed: keep one, "
            "or make two findings of them"
        )
    report = validate(document, schema, path)
    if not report.ok or not isinstance(document, dict):
        said = "; ".join(finding.message for finding in report.findings[:3])
        raise RecordError(
            f"{path.name} does not fit the {schema} schema ({said}); put it right first"
        )
    if "reading_sha256" in document:
        raise RecordError(
            f"{path.name} is sealed already. A seal is written once: written again after an "
            "edit, it would hide the edit"
        )
    if "quotes" in document:
        raise RecordError(
            f"{path.name} holds `quotes`, which is what the seal finds of the findings' quotes "
            "and is the tool's to write. Take it out and seal again"
        )

    quotes, said = (None, "") if quotes_check is None else quotes_check(document)
    added = {} if quotes is None else {"quotes": quotes}
    digest = reading_digest({**document, **added})
    data = path.read_bytes()
    newline = b"\r\n" if b"\r\n" in data else b"\n"
    if data and not data.endswith(b"\n"):
        data += newline
    block = b""
    if quotes is not None:
        dumped = yaml.safe_dump(added, sort_keys=False, allow_unicode=True,
                                default_flow_style=None, width=10**6)  # fmt: skip
        block = dumped.encode("utf-8").replace(b"\n", newline)
    sealed = data + block + b"reading_sha256: " + digest.encode("ascii") + newline
    try:
        same = yaml.safe_load(sealed.decode("utf-8")) == {
            **yaml.safe_load(path.read_bytes().decode("utf-8")),
            **added,
            "reading_sha256": digest,
        }
    except (yaml.YAMLError, UnicodeDecodeError, TypeError):
        same = False
    if not same:
        raise RecordError(
            f"{path.name} does not end where a line can be added to it, so it is not sealed. "
            "Write it as a block of `key: value` lines, as `review --record` does"
        )
    path.write_bytes(sealed)
    return Sealed(path, said)


def write_figure_review(
    project,
    figure: str,
    *,
    verdict: str,
    reviewed_by: str | None = None,
    today: date | None = None,
) -> Written:
    """Record that someone has looked at a rendered figure.

    `content_sha256` is a digest of the figure's *content* rather than of the file, and there
    was no way to obtain it: G10 blocked the build asking for a number the toolkit computed
    and never printed.

    A reading the figure had is kept beside the new one (`earlier_readings`).
    """
    from manuscript_guard.contracts._schema import ContractError
    from manuscript_guard.earlier_readings import before, file_over
    from manuscript_guard.gates.figure_review import REQUIRED_CHECKS, review_path
    from manuscript_guard.gates.figures import content_digest

    if verdict not in FIGURE_VERDICTS:
        raise RecordError(f"verdict must be one of {', '.join(FIGURE_VERDICTS)}")
    if not (reviewed_by or "").strip():
        # Required, unlike a manuscript review, which falls back to the reviewer's panel id.
        # A figure review has no id to fall back to, and the record's whole content is that
        # a particular person looked at a particular rendering.
        raise RecordError("--by is required: a figure review records who looked at it")

    # The same choice the gate makes. A review recorded against the PNG when the gate reads
    # the SVG is a review the gate cannot find, and the figure still reports as unreviewed.
    candidates = _figure_named(project, figure)

    try:
        was = before(candidates[0])
    except ContractError as error:
        raise RecordError(str(error)) from None

    # Every required check, listed with `ok: false` and the question it asks. Writing them
    # as passed would be the command doing the review; writing none at all produced a file
    # the schema rejects, which reads as a bug rather than as work outstanding. Listed
    # false, the gate names each one that is still false and the file is a to-do list.
    today = today or date.today()
    text = (
        "# One entry per check. Set `ok: true` and write in the note what you actually saw -\n"
        "# a check recorded ok with no note is a tick, and the note is the review.\n"
        + _yaml_dump(
            {
                "schema": "manuscript-guard/figure-review/1",
                "figure": candidates[0].name,
                "content_sha256": content_digest(candidates[0]),
                "reviewed_by": reviewed_by,
                "reviewed_on": today.isoformat(),
                "verdict": verdict,
                "checks": [
                    {"id": check, "ok": False, "note": str(question)}
                    for check, question in REQUIRED_CHECKS.items()
                ],
            }
        )
    )
    try:
        file_over(candidates[0], text, was)
    except ContractError as error:
        raise RecordError(str(error)) from None
    return Written(review_path(candidates[0]), None, was.path if was else None,
                   was.record if was else None)  # fmt: skip


def _figure_named(project, figure: str) -> list[Path]:
    """The file G10 reads for `figure`. A figure in `figures/` as main matched it, by its
    name, `forest`, `forest.svg` or `km/curve` (round 1 of #630: `km/curve` was read as a
    path from the project's root, and refused); a figure the manuscript places elsewhere by
    its path from the project's root, `manuscript/figs/fig1.pdf`, or by its name where no
    other figure has it. A name with a folder that names a placed file outright is that file;
    a bare name that an emitted figure and a placed one both have names both."""
    from manuscript_guard.gates.figure_review import reviewable, under

    figures = reviewable(project)
    names = dict(figures)
    folder_of = project.path("figures")
    given = Path(figure.replace("\\", "/"))
    emitted = [path for path, _name in figures
               if under(path, folder_of) and path.stem == given.stem]  # fmt: skip
    placed = [path for path, _name in figures
              if not under(path, folder_of) and path.stem == given.stem]  # fmt: skip
    if len(given.parts) > 1:
        folder = _resolved(project.root / given.parent)
        exact = [path for path in placed if _resolved(path.parent) == folder]
        found = exact or emitted[:1]
    elif placed and (emitted or len(placed) > 1):
        both = [*emitted, *placed]
        named = ", ".join(sorted(names[path] if path in placed
                                 else Path(os.path.relpath(path, project.root)).as_posix()
                                 for path in both))  # fmt: skip
        raise RecordError(f"{len(both)} figures are called {figure!r}: {named}; name the "
                          "one you read by its path from the project's root")  # fmt: skip
    else:
        found = emitted[:1] or placed
    if not found:
        known = ", ".join(sorted(name for _path, name in figures)) or "none"
        raise RecordError(f"no reviewable figure called {figure!r}; figures here: {known}")
    return found


def _resolved(path: Path) -> Path:
    try:
        return path.resolve()
    except (OSError, RuntimeError, ValueError):
        return path


def answer_finding(path: Path, finding: str, answer: dict[str, object]) -> None:
    """Add `answer` (`resolution`, `resolved_on`, `overridden`, `overridden_by`) to the
    finding `finding` of the review record at `path`, and change nothing else in the file.

    What the reader wrote is sealed and an answer is outside the seal, so the lines are put
    in after the finding's last line, at its keys' indentation, and the rest of the file,
    its comments and wrapping, stays as it was. The file is read again with the lines in,
    and if it does not then say what it said with the answer added to that finding,
    nothing is written: the author answers it by hand.
    """
    import yaml

    data = path.read_bytes()
    try:
        text = data.decode("utf-8")
        before = yaml.safe_load(text)
        root = yaml.compose(text)
    except (UnicodeDecodeError, yaml.YAMLError) as exc:
        raise RecordError(f"{path.name} cannot be read: {exc}") from None
    newline = "\r\n" if "\r\n" in text else "\n"
    target = _finding_node(root, finding)
    if target is None or target.flow_style or not target.value:
        raise RecordError(f"{path.name} has no finding {finding} written as a block of keys")
    indent = target.value[0][0].start_mark.column
    # After the line the finding's last value ends on: its last scalar's, since a block's
    # end is where the next thing starts, which may be the next finding's dash or a comment.
    last = target.value[-1][1]
    while isinstance(last, (yaml.MappingNode, yaml.SequenceNode)) and last.value:
        last = last.value[-1][1] if isinstance(last, yaml.MappingNode) else last.value[-1]
    at = last.end_mark.index
    while at > 0 and text[at - 1] in " \t\r\n":
        at -= 1
    line_end = text.find("\n", at)
    at = len(text) if line_end < 0 else line_end + 1
    lines = "".join(
        " " * indent
        + yaml.safe_dump({key: value}, allow_unicode=True, width=10**6, sort_keys=False)
        .rstrip("\n")
        .replace("\n", newline + " " * indent)
        + newline
        for key, value in answer.items()
    )
    head = text[:at]
    if head and not head.endswith("\n"):
        head += newline
    written = head + lines + text[at:]
    expected = _answered_copy(before, finding, answer)
    try:
        same = expected is not None and yaml.safe_load(written) == expected
    except yaml.YAMLError:
        same = False
    if not same:
        raise RecordError(
            f"{path.name}: the answer to {finding} could not be added without changing "
            "anything else in the file"
        )
    path.write_bytes(written.encode("utf-8"))


def _finding_node(root, finding: str):
    import yaml

    if not isinstance(root, yaml.MappingNode):
        return None
    for key, value in root.value:
        if key.value == "findings" and isinstance(value, yaml.SequenceNode):
            for item in value.value:
                if isinstance(item, yaml.MappingNode) and any(
                    k.value == "id" and isinstance(v, yaml.ScalarNode) and v.value == finding
                    for k, v in item.value
                ):
                    return item
    return None


def _answered_copy(document: object, finding: str, answer: dict[str, object]) -> dict | None:
    """The record as it should read with the answer added, or None where the finding is
    not there once, or has an answer already."""
    if not isinstance(document, dict) or not isinstance(document.get("findings"), list):
        return None
    hits = [f for f in document["findings"] if isinstance(f, dict) and f.get("id") == finding]
    if len(hits) != 1 or any(key in hits[0] for key in answer):
        return None
    return {
        **document,
        "findings": [
            {**f, **answer} if f is hits[0] else f for f in document["findings"]
        ],
    }
