"""Making the calls of a plan, and filing or refusing what comes back.

By the time anything here runs, the author has been shown the plan and has said yes. What
is left to get right is what is written down:

* **A reading is filed whole or not at all.** A reply becomes a record only after it has
  come back finished, parsed as one JSON object, fitted the reply schema, and the record
  built from it has fitted the review schema and reads back as it was written. The record
  is written to a temporary file and linked into place, so an interrupted run leaves no
  half-written record for G11 to read.
* **Nothing of the review is written by this tool.** The verdict, the summary, the tests and
  the findings are the model's words. The tool adds what the model cannot know: who read,
  when, which version of the manuscript, and how the reading can be traced. It numbers the
  findings, and says which of their quotes stand in the manuscript as it was sent
  (`quotes`, `anchoring.py`). It writes no `resolution`: answering a finding is the author's.
* **A reply that is refused is kept to read, and counted nowhere.** It goes under
  `refused/` as text, where no gate looks. The author paid for it and may want to see what
  the model said; it is not a review record and cannot become one.
* **One provider failing does not undo the others.** Their readings are filed. The panel
  names every reader that was asked, so G11 reports the round as incomplete until the rest
  report, and running the command again asks only for what is missing.
* **A record is never overwritten**, by a run any more than by hand.
"""

from __future__ import annotations

import contextlib
import os
import threading
import time
from collections.abc import Callable, Iterator, Mapping, Sequence
from concurrent.futures import Future, ThreadPoolExecutor
from dataclasses import dataclass
from datetime import date
from pathlib import Path

import yaml

from manuscript_guard import __version__
from manuscript_guard.anchoring import read_of, sort_quotes, too_short
from manuscript_guard.contracts._schema import validate
from manuscript_guard.contracts.project import Project
from manuscript_guard.gates.review import reading_digest, reading_slug
from manuscript_guard.panel import client
from manuscript_guard.panel.client import CallFailed, Reply, Transport
from manuscript_guard.panel.plan import Call, Plan
from manuscript_guard.panel.providers import Provider, key_is_set, read_key
from manuscript_guard.panel.reply import ReplyRefused, parse_reply
from manuscript_guard.quote_places import place_quotes
from manuscript_guard.record import RecordError, panel_lock

REFUSED_DIR = "refused"
#: The longest thing a provider says of itself that is filed.
MAX_SAID = 200
#: How many characters of a key, in a row, a review is refused for, and the shortest key
#: that is looked for at all.
KEY_RUN = 12
KEY_LEAST = 8
#: What a call that was never made is reported as.
NOT_SENT = "not sent: the run was stopped"

STARTER_RATIONALE = (
    "Starter panel, written by manuscript-guard because this round had none. It assumes "
    "nothing about the paper: the remits are those any empirical paper needs somebody to "
    "hold. Edit the reviewers to fit this paper and this journal, and say why here."
)
STARTER_DESIGN_RATIONALE = (
    "Starter design panel, written by manuscript-guard because this design round had none. "
    "It assumes nothing about the study: a methodologist and a statistician read the plan "
    "before its analysis is run. Edit the reviewers to fit this study's design and its "
    "risks, and say why here."
)


@dataclass(frozen=True)
class Outcome:
    call: Call
    #: The record, when the reading was filed.
    path: Path | None = None
    verdict: str = ""
    findings: int = 0
    major: int = 0
    #: Of the findings, how many quote words of the manuscript as it was sent, and how many
    #: do not or quote nothing.
    anchored: int = 0
    unanchored: int = 0
    #: Of the unanchored, how many quote too few words to be looked for (`anchoring.too_short`).
    short: int = 0
    #: Why the reading was not filed, in words.
    failure: str = ""
    #: Where the refused reply was kept, when there was text to keep.
    kept: Path | None = None
    #: False for a call that was never made, because the run was stopped first.
    sent: bool = True

    @property
    def filed(self) -> bool:
        return self.path is not None


def providers_of(plan: Plan) -> list[Provider]:
    """The providers this plan's calls go to, in the order the models are listed."""
    return list(dict.fromkeys(call.model.provider for call in plan.calls))


def missing_keys(plan: Plan, environ: Mapping[str, str] | None = None) -> list[Provider]:
    """The providers whose key is not set. Checked before anything is sent or written."""
    return [p for p in providers_of(plan) if key_is_set(p, environ) is False]


def _dump(document: dict) -> str:
    return yaml.safe_dump(document, sort_keys=False, allow_unicode=True, width=88)


def _write_new(path: Path, text: str | bytes) -> None:
    """Write a file that must not exist yet, whole: to a temporary name, then linked into
    place. A link refuses a name that is taken, where a move would replace what is there,
    and somebody can file a record between a look for one and the move."""
    if path.exists():
        raise FileExistsError(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    data = text.encode("utf-8") if isinstance(text, str) else text
    temporary = path.with_name(f"{path.name}.{os.getpid()}.{threading.get_ident()}.tmp")
    try:
        temporary.write_bytes(data)
        try:
            os.link(temporary, path)
        except FileExistsError:
            raise FileExistsError(path) from None
        except OSError:
            # A file system with no hard links. Exclusive create refuses a taken name as
            # well; what it cannot promise is that a write cut short leaves nothing behind.
            try:
                with open(path, "xb") as handle:
                    handle.write(data)
            except FileExistsError:
                raise FileExistsError(path) from None
    finally:
        # Once the link is made the record is filed, whatever becomes of the other name.
        with contextlib.suppress(OSError):
            temporary.unlink(missing_ok=True)


# -------------------------------------------------------------------------------- the panel


def _readers_asked(plan: Plan) -> dict[str, list[str]]:
    asked: dict[str, list[str]] = {}
    for reviewer, reader in plan.pairs:
        asked.setdefault(reviewer, []).append(reader)
    return asked


def write_panel(project: Project, plan: Plan, today: date | None = None) -> Path:
    """Record who was asked to read each remit, before any call is made.

    A round with no panel gets the starter panel the author was shown. An existing panel
    keeps every word of its own and gains, for each reviewer, the readers this run asks. It
    is written first so that a run which is interrupted, or in which a provider fails,
    leaves a round G11 can see is incomplete.

    The panel is held while it is read and written, as `review --record` holds it: a
    reading filed by hand at the same moment adds its reader to the same file. Raises
    `RecordError` when somebody else holds it for too long.
    """
    today = today or date.today()
    with panel_lock(plan.panel):
        return _write_panel(project, plan, today)


def _write_panel(project: Project, plan: Plan, today: date) -> Path:
    asked = _readers_asked(plan)
    path = plan.panel
    if path.exists():
        document = yaml.safe_load(path.read_text(encoding="utf-8"))
        listed = document.get("reviewers") if isinstance(document, dict) else None
        named_now = {
            reviewer.get("id") for reviewer in listed or () if isinstance(reviewer, dict)
        }
        gone = sorted(set(asked) - named_now)
        if gone:
            # The statement the author agreed to named the reviewers of the panel as it
            # was. A reading filed for a reviewer the panel no longer names is read by no
            # gate, and it would have been paid for.
            raise RecordError(
                f"{path.name} has changed since the plan was shown: it no longer names "
                f"{', '.join(gone)}. Run the command again to see the plan for the panel "
                "as it is now"
            )
        changed = False
        for reviewer in document["reviewers"]:
            readers = list(reviewer.get("readers") or [])
            # A reader is known by the name of its file, as the gate knows it: the panel's
            # `OpenAI/Model-A` is the reader this run asks as `openai/model-a`.
            named = {reading_slug(str(reader)) for reader in readers}
            added = [
                name
                for name in asked.get(reviewer["id"], [])
                if reading_slug(name) not in named
            ]
            if added and readers:
                # A remit that lists its readers is asked of those alone (Drug_Japan D44), so
                # a model it does not name was not in the plan: the list was written since.
                # A model the author left out is never written back into it.
                raise RecordError(
                    f"{path.name} has changed since the plan was shown: {reviewer['id']}'s "
                    f"readers no longer name {', '.join(added)}. Run the command again to see "
                    "the plan for the panel as it is now"
                )
            if added:
                reviewer["readers"] = added
                changed = True
        if changed:
            path.write_bytes(_dump(document).encode("utf-8"))
        return path

    document = {
        "schema": "manuscript-guard/panel/1",
        "round": plan.round,
        "opened_on": today.isoformat(),
        # A design round reads the plan; what it read is in each reading's digest.
        **({} if plan.design else {"manuscript_sha256": plan.material.manuscript_sha256}),
        # A model's request carries nothing from an earlier round: it is built from a fixed
        # list of inputs, and the records are not on it.
        "blinded": plan.round > 1,
        "rationale": STARTER_DESIGN_RATIONALE if plan.design else STARTER_RATIONALE,
        "reviewers": [
            {**reviewer, "readers": asked[reviewer["id"]]} for reviewer in plan.reviewers
        ],
    }
    path.parent.mkdir(parents=True, exist_ok=True)
    plan.round_dir(project).mkdir(parents=True, exist_ok=True)
    _write_new(path, _dump(document))
    return path


# ------------------------------------------------------------------------------ one reading


def _plain(said: str | None, keys: Sequence[str]) -> str | None:
    """What a provider says of itself, when it is fit to commit: one short line of printable
    characters with nothing of a key in it. Otherwise nothing, and the record does without.

    The response id and the served model's name are the provider's words, not checked
    against any schema of ours, and they go into a file that is committed and shown.
    """
    if not said or len(said) > MAX_SAID or not said.isprintable():
        return None
    if any(client.without_key(said, key) != said for key in keys):
        return None
    return said


def _strings(value: object) -> Iterator[str]:
    """Every string a reply holds as a value. The names of its fields are the schema's."""
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for inner in value.values():
            yield from _strings(inner)
    elif isinstance(value, list):
        for inner in value:
            yield from _strings(inner)


def _repeats_a_key(parsed: dict, keys: Sequence[str]) -> bool:
    """Whether a review holds a key of this run, or `KEY_RUN` characters of one in a row.

    A model is never sent the key, so it cannot repeat one; a gateway between could put it
    in the reply. A shorter run is not looked for, and a key shorter than `KEY_LEAST` is
    not looked for at all. A key begins with its vendor's prefix, and at four characters
    every review that said `project` was refused for a key beginning `sk-proj-`. A server on
    the same machine is given a word for a key: `test` refused every review, since the
    record has a field called `rejection_tests`, and `sk-no-key-required` refused the ones
    that said `required`.
    """
    for key in keys:
        if len(key) < KEY_LEAST:
            continue
        width = min(len(key), KEY_RUN)
        parts = {key[start : start + width] for start in range(len(key) - width + 1)}
        for text in _strings(parsed):
            if any(part in text for part in parts):
                return True
    return False


def _record(
    plan: Plan, call: Call, reply: Reply, parsed: dict, today: date, keys: Sequence[str] = ()
) -> dict:
    """The review record for one reply. Every word of the review is the model's."""
    provider = call.model.provider
    provenance = {
        "provider": provider.name,
        "model": call.model.name,
        "model_reported": _plain(reply.model, keys),
        "host": provider.host,
        "prompt_sha256": call.prompt_sha256,
        "response_id": _plain(reply.response_id, keys),
        # One of the endings the client takes for a finished reply, so not free text.
        "finish": reply.finish,
        "input_tokens": reply.input_tokens,
        "output_tokens": reply.output_tokens,
        "tool_version": __version__,
    }
    # What was read: the manuscript's files, or in a design round the plan and the
    # feasibility results, by the digest G12 holds a reading to.
    read = (
        {"plan_sha256": plan.material.plan_sha256}
        if plan.design
        else {
            "manuscript_sha256": plan.material.manuscript_sha256,
            "file_sha256": dict(sorted(plan.material.file_sha256.items())),
        }
    )
    findings = [
        {"id": f"{'d' if plan.design else 'r'}{plan.round}-{index:02d}", **finding}
        for index, finding in enumerate(parsed["findings"], start=1)
    ]
    record = {
        "schema": f"manuscript-guard/{plan.schema}/1",
        "round": plan.round,
        "reviewer": call.reviewer,
        "reader": call.model.reader,
        "reviewed_by": call.model.reader,
        "reviewed_on": today.isoformat(),
        **read,
        "verdict": parsed["verdict"],
        "summary": parsed["summary"],
        "rejection_tests": parsed["rejection_tests"],
        "findings": findings,
    }
    if findings and not plan.design:
        # Each quote looked for in the manuscript as this model was sent it, and a finding
        # with none counted unanchored: a model reader must quote (D1.2). A design round's
        # reader was not asked to, and its quotes are kept unchecked (Known gaps).
        # paper.yaml's title and short title were sent too, and are looked in beside the
        # files, each a text of its own (Drug_Japan D41).
        texts = {**plan.material.texts, **plan.material.titles}
        sent = read_of(texts.values(), latex=plan.material.latex)
        quotes = sort_quotes(findings, sent, must_quote=True)
        # And the sentence each anchored quote stands in, in what this model was sent, for
        # `review` to show which readers quote one place (`quote_places.py`).
        quotes["places"] = place_quotes(findings, quotes["anchored"], texts,
                                        latex=plan.material.latex)  # fmt: skip
        record["quotes"] = quotes
    return {
        **record,
        "reading_sha256": reading_digest(record),
        "provenance": {key: value for key, value in provenance.items() if value is not None},
    }


HEADER = (
    "# Filed by `manuscript-guard review --run` from the reply of the reader named below.\n"
    "# Answer each major finding by adding `resolution:` (what was done) or `overridden:`\n"
    "# (why it was not) to it. Nothing else here is yours to edit: the digests say which\n"
    "# version was read, `quotes` which findings quote words of it, `reading_sha256` seals\n"
    "# what the reader wrote, and a second reading is a further round.\n"
)
#: A design reading is filed by its own command (round 1 of #316: it named the other).
DESIGN_HEADER = HEADER.replace("`manuscript-guard review --run`",
                               "`manuscript-guard review --design --run`")


def file_reading(
    project: Project,
    plan: Plan,
    call: Call,
    reply: Reply,
    parsed: dict,
    today: date,
    keys: Sequence[str] = (),
) -> Path:
    """Write the record for one validated reply. Raises `ReplyRefused` rather than file a
    record the review schema does not accept or one that repeats a key, and
    `FileExistsError` rather than replace one."""
    path = plan.reading_path(project, call.reviewer, call.model.reader)
    document = _record(plan, call, reply, parsed, today, keys)
    report = validate(document, plan.schema, path)
    if not report.ok:
        said = "; ".join(finding.message for finding in report.findings[:3])
        raise ReplyRefused(f"the record built from the reply does not fit the schema: {said}")
    if _repeats_a_key(parsed, keys):
        raise ReplyRefused(
            "the reply repeats the key it was called with, or part of it; a record is "
            "committed, so this one is not filed"
        )
    text = (DESIGN_HEADER if plan.design else HEADER) + _dump(document)
    # The record has to say what the model said. YAML writes U+0085 as it is and reads it
    # back as a line break, so a finding came back with its words changed; whatever else
    # does not survive the trip is caught the same way, by making the trip.
    try:
        kept = yaml.safe_load(text) == document
    except yaml.YAMLError:
        kept = False
    if not kept:
        raise ReplyRefused(
            "the reply holds a character a record does not keep as written (U+0085, a "
            "line break from another system, is one); it is not filed, since the record "
            "would say something the reader did not"
        )
    _write_new(path, text)
    return path


#: A reply with nothing in it, to try a record's own fields with before anything is sent.
_NOTHING_SAID = {
    "verdict": "pass",
    "summary": "-",
    "rejection_tests": [{"test": "-", "holds": False, "evidence": "-"}],
    "findings": [],
}


def unfileable(project: Project, plan: Plan, today: date | None = None) -> str | None:
    """Why no reply of this plan could be filed, where that is known before sending.

    A record carries more than the reply: the round, the reader, the digest of every file
    that was read. If those do not fit the review schema, every reply would be refused
    after it was paid for. A manuscript file with `..` in its name is one such case.
    """
    today = today or date.today()
    empty = Reply(
        text="", response_id=None, model=None, finish="stop", input_tokens=None, output_tokens=None
    )
    for call in plan.calls:
        path = plan.reading_path(project, call.reviewer, call.model.reader)
        report = validate(_record(plan, call, empty, _NOTHING_SAID, today), plan.schema, path)
        if not report.ok:
            return "; ".join(finding.message for finding in report.findings[:3])
    return None


def refused_path(project: Project, plan: Plan, call: Call) -> Path:
    return plan.round_dir(project) / REFUSED_DIR / f"{call.filename}.txt"


#: Held while the `refused/` folder is written to or tidied away. Providers are asked side
#: by side: one provider's reading was filed, and the folder, empty, taken away, between the
#: moment another made the folder and the moment it wrote its refused reply there, which
#: was lost. The lock is this process's; another run of the same round can still take the
#: folder away, so the write is tried once more in a folder made again.
_REFUSED_FOLDER = threading.Lock()


def _keep(
    project: Project,
    plan: Plan,
    call: Call,
    why: str,
    text: str,
    today: date,
    usage: Mapping[str, int] | None = None,
    reasoning: int | None = None,
) -> Path:
    """Keep a refused reply where the author can read it and no gate will, with the
    provider's count of the tokens it used and the length of any reasoning that came beside
    it, which say where it stopped (Drug_Japan D45)."""
    path = refused_path(project, plan, call)
    spent = ""
    if usage:
        spent += "The provider counted: " + ", ".join(
            f"{name} {count:,}" for name, count in usage.items()) + ".\n"  # fmt: skip
    if reasoning is not None:
        spent += f"Its reasoning beside the reply, not kept here: {reasoning:,} characters.\n"
    note = (
        f"This is not a review record. It is the reply {call.model.reader} gave when asked "
        f"to read {call.reviewer}'s remit\nin {plan.name} on {today.isoformat()}, "
        f"kept so that it can be read. It was not filed: {why}\n{spent}"
        "Nothing here is counted by any check. Delete it when you have read it.\n"
        f"{'-' * 72}\n{text}\n"
    )
    # A reply can hold half of a surrogate pair, which no file can: it is kept as `?`.
    data = note.encode("utf-8", errors="replace")
    with _REFUSED_FOLDER:
        path.parent.mkdir(parents=True, exist_ok=True)
        try:
            path.write_bytes(data)
        except FileNotFoundError:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)
    return path


def _forget(project: Project, plan: Plan, call: Call) -> None:
    """A reading that is now filed has no refused reply worth keeping."""
    path = refused_path(project, plan, call)
    with _REFUSED_FOLDER:
        path.unlink(missing_ok=True)
        if path.parent.is_dir() and not any(path.parent.iterdir()):
            path.parent.rmdir()


def _clean(text: str, keys: list[str]) -> str:
    """`text` without any key of this run, whole or in part: a reply or an error
    that repeats one is still printed and kept."""
    for key in keys:
        text = client.without_key(text, key)
    return text


def _one(
    project: Project,
    plan: Plan,
    call: Call,
    key: str | None,
    keys: list[str],
    transport: Transport | None,
    today: date,
    stop: threading.Event | None = None,
    waiting: Waiting | None = None,
) -> Outcome:
    """Make one call and file its reading, or say why not. Never raises."""

    def pause(seconds: float) -> None:
        # The wait before a provider is tried again. A stop ends it, and the call with it:
        # the command has said that no further call is sent, and a retry is one.
        if stop is None:
            time.sleep(seconds)
        elif stop.wait(seconds):
            raise CallFailed(
                "stopped",
                f"{call.model.provider.name} asked to be tried again, and the run was "
                "stopped before it was",
            )

    why, text = "", ""
    usage: dict[str, int] = {}
    reasoning: int | None = None
    try:
        with _progress(call, plan.timeout_seconds, waiting):
            reply = client.call(call.model, call.body, of=project.folders, key=key,
                                transport=transport, sleep=pause,
                                timeout=plan.timeout_seconds,
                                max_output_tokens=plan.max_output_tokens)  # fmt: skip
        text = reply.text
        parsed = parse_reply(reply.text, design=plan.design)
        path = file_reading(project, plan, call, reply, parsed, today, keys)
    except CallFailed as exc:
        why, text, usage, reasoning = str(exc), exc.text, exc.usage, exc.reasoning
    except ReplyRefused as exc:
        why = str(exc)
    except FileExistsError:
        name = plan.reading_path(project, call.reviewer, call.model.reader).name
        why = f"{name} already exists, and a record is not replaced; the reply was not filed"
    except Exception as exc:  # noqa: BLE001 - one reading failing must not lose the others
        why = f"{type(exc).__name__}: {exc}"
    else:
        with contextlib.suppress(OSError):
            _forget(project, plan, call)
        majors = sum(1 for finding in parsed["findings"] if finding["severity"] == "major")
        quotes, filed = _filed_quotes(path)
        anchored, unanchored = (len(quotes.get(key) or ()) for key in ("anchored", "unanchored"))
        missed = set(map(str, quotes.get("unanchored") or ()))
        short = sum(1 for finding in filed
                    if str(finding.get("id")) in missed and too_short(finding) is not None)
        return Outcome(
            call, path, parsed["verdict"], len(parsed["findings"]), majors, anchored, unanchored,
            short=short,
        )

    # Printed, so nothing in it that a terminal would act on or could not show.
    why = "".join(char if char.isprintable() else " " for char in _clean(why, keys))
    kept = None
    # A reply with no text is kept too where the provider said what it spent on it: all of
    # it on reasoning, say (Drug_Japan D45).
    if text.strip() or usage or reasoning is not None:
        try:
            kept = _keep(project, plan, call, why, _clean(text, keys), today, usage, reasoning)
        except OSError as exc:
            why += f" (and the reply could not be kept to read: {type(exc).__name__})"
    return Outcome(call, failure=why, kept=kept)


#: What is told while a call is waited for: the call, the seconds since it was sent and how
#: long it may be waited for.
Waiting = Callable[[Call, float, float], None]
#: How often a call still waited for is said to be, in seconds (Basile, 2026-12-15,
#: "Progress lines": a model Ollama ran on the author's machine took minutes, in silence).
PROGRESS_SECONDS = 60.0


@contextlib.contextmanager
def _progress(call: Call, timeout: float, waiting: Waiting | None) -> Iterator[None]:
    """Tell `waiting` every `PROGRESS_SECONDS` that `call` is still waited for, until what
    it holds returns or raises."""
    if waiting is None:
        yield
        return
    done = threading.Event()
    sent = time.monotonic()
    every = PROGRESS_SECONDS

    def tell() -> None:
        while not done.wait(every):
            waiting(call, time.monotonic() - sent, timeout)

    thread = threading.Thread(target=tell, name="manuscript-guard-waiting", daemon=True)
    thread.start()
    try:
        yield
    finally:
        done.set()
        thread.join()


def _filed_quotes(path: Path) -> tuple[dict, list[dict]]:
    """What the record just filed at `path` says of its findings' quotes, and its findings
    as filed, with their ids; or nothing."""
    try:
        document = yaml.safe_load(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, yaml.YAMLError):
        return {}, []
    if not isinstance(document, dict):
        return {}, []
    quotes, findings = document.get("quotes"), document.get("findings")
    return (quotes if isinstance(quotes, dict) else {},
            [f for f in findings if isinstance(f, dict)] if isinstance(findings, list) else [])


def run_plan(
    project: Project,
    plan: Plan,
    *,
    environ: Mapping[str, str] | None = None,
    transport: Transport | None = None,
    today: date | None = None,
    say: Callable[[Outcome], None] | None = None,
    stopping: Callable[[], None] | None = None,
    waiting: Waiting | None = None,
) -> list[Outcome]:
    """Make every call of the plan. Providers are asked side by side, each one call at a
    time, so one slow provider does not hold the others and none is flooded.

    An interrupt stops the sending: no call is begun after it. The calls already made
    cannot be recalled, so they are waited for and their replies filed, and every call not
    made comes back as an outcome with `sent` false. A second interrupt is not caught.
    `waiting` is told, every `PROGRESS_SECONDS`, of each call still waited for.
    """
    today = today or date.today()
    held = {provider: read_key(provider, environ) for provider in providers_of(plan)}
    keys = [key for key in held.values() if key]
    told = threading.Lock()
    stop = threading.Event()
    # No call is made until every provider's thread is waiting, so that an interrupt while
    # they are being started stops all of them and not only the ones already listed.
    go = threading.Event()

    def waited(call: Call, seconds: float, timeout: float) -> None:
        with told:
            waiting(call, seconds, timeout)

    def ask(provider: Provider) -> list[Outcome]:
        go.wait()
        outcomes = []
        for call in plan.calls:
            if call.model.provider != provider:
                continue
            if stop.is_set():
                outcomes.append(Outcome(call, failure=NOT_SENT, sent=False))
                continue
            outcome = _one(
                project, plan, call, held[provider], keys, transport, today, stop,
                waited if waiting is not None else None,
            )
            outcomes.append(outcome)
            if say is not None:
                with told:
                    say(outcome)
        return outcomes

    pool = ThreadPoolExecutor(max_workers=max(1, len(held)))
    futures: list[Future] = []
    try:
        try:
            for provider in held:
                futures.append(pool.submit(ask, provider))
            go.set()
            _until_done(futures)
        except KeyboardInterrupt:
            stop.set()
            go.set()
            if stopping is not None:
                with told:
                    stopping()
            _until_done(futures)
    finally:
        stop.set()
        go.set()
        pool.shutdown(wait=False, cancel_futures=True)
    done = [outcome for future in futures for outcome in future.result()]
    # A provider whose thread was never listed made no call: the stop came first.
    reported = {id(outcome.call) for outcome in done}
    done += [
        Outcome(call, failure=NOT_SENT, sent=False)
        for call in plan.calls
        if id(call) not in reported
    ]
    order = {id(call): index for index, call in enumerate(plan.calls)}
    return sorted(done, key=lambda outcome: order[id(outcome.call)])


def _until_done(futures: Sequence[Future]) -> None:
    """Wait in short sleeps, so that an interrupt reaches the main thread on every system:
    a wait on a lock is not interrupted on Windows."""
    while not all(future.done() for future in futures):
        time.sleep(0.05)


__all__ = [
    "REFUSED_DIR",
    "Outcome",
    "file_reading",
    "missing_keys",
    "providers_of",
    "run_plan",
    "unfileable",
    "write_panel",
]
