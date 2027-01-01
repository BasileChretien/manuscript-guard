"""Sending the one request of `journal --propose`, and keeping what comes back.

The person has said yes by the time anything here runs. The answer is kept whole or not at all, as a
reading: each entry that says what the page says, and each that does not with the reason
(`journal_proposals`). It is no rule, and nothing of the profile is touched. An answer that is no
list of rules is kept as text beside the dry run, in the folder of what is built, for the person who
paid for it to read.

A reading is never written over. A second one of the same day by the same model is a file beside the
first, and the same request is not sent twice while its answer is on file (`Ask.on_file`).
"""

from __future__ import annotations

import json
import threading
import time
from collections.abc import Callable, Iterator, Mapping, Sequence
from contextlib import contextmanager
from datetime import date
from pathlib import Path
from typing import Any

import yaml

from manuscript_guard import __version__
from manuscript_guard.contracts._schema import validate
from manuscript_guard.findings import cut
from manuscript_guard.gates.journal_quotes import page_digest
from manuscript_guard.gates.review import reading_slug
from manuscript_guard.journal_confirm import NotSaid
from manuscript_guard.journal_proposals import SCHEMA, Held, folder, sorted_out, typed
from manuscript_guard.journal_rules import pages_digest
from manuscript_guard.journal_told import NO_ANSWER, NOT_SENT, _where
from manuscript_guard.panel import client, run
from manuscript_guard.panel.client import CallFailed, Reply, Transport
from manuscript_guard.panel.journal import Ask
from manuscript_guard.panel.providers import ConfigError, key_is_set, read_key
from manuscript_guard.panel.reply import ReplyRefused, fitting, one_object

#: The most of an entry that is no proposal that is kept.
KEPT = 600
#: The most entries an answer may have. The list has some thirty rules.
MOST = 200
#: What an answer is, before each of its entries is held to the page on its own.
_LIST = {
    "type": "object",
    "required": ["rules"],
    "properties": {"rules": {"type": "array", "maxItems": MOST}},
}

HEADER = (
    "# What a model read on the journal's stored pages, kept by `manuscript-guard journal\n"
    "# --propose`. None of it is a rule of the journal: nothing is checked against it, and a\n"
    "# person confirms what is right with `manuscript-guard journal --confirm`. Once it is\n"
    "# deleted, the model can be asked the same again.\n"
)

#: Told every minute that the answer is waited for: the seconds so far, and the most there are.
Waiting = Callable[[float, float], None]


def key_of(one: Ask, environ: Mapping[str, str] | None = None) -> str | None:
    """The key the request is sent with. Raises NotSaid where the one it needs is not there."""
    to = one.model.provider
    if key_is_set(to, environ) is False:
        raise NotSaid(NOT_SENT, f"nothing was sent: {to.key_env} (for {to.name}) is not set in "
                                "the environment")  # fmt: skip
    try:
        return read_key(to, environ)
    except ConfigError as exc:
        raise NotSaid(NOT_SENT, f"nothing was sent: {exc}") from None


def propose(one: Ask, *, key: str | None, transport: Transport | None = None,
            waiting: Waiting | None = None, today: date | None = None) -> Path:  # fmt: skip
    """Send the request and keep the answer. The file it is kept in. Raises NotSaid where nothing
    can be kept."""
    keys = [key] if key else []
    try:
        with _told(waiting, one.timeout):
            reply = client.call(one.model, one.body, of=one.project.folders, key=key,
                                transport=transport, timeout=one.timeout,
                                max_output_tokens=one.cap)  # fmt: skip
    except CallFailed as exc:
        code = NOT_SENT if exc.kind == "confidential" else NO_ANSWER
        raise NotSaid(code, _unkept(one, str(exc), exc.text, keys)) from None
    try:
        return _file(one, reply, _entries(reply.text), keys, today or date.today())
    except ReplyRefused as exc:
        raise NotSaid(NO_ANSWER, _unkept(one, str(exc), reply.text, keys)) from None


def _entries(text: str) -> list[object]:
    try:
        return fitting(one_object(text), _LIST)["rules"]
    except RecursionError:
        raise ReplyRefused("the reply is nested too deeply to be read") from None


def _file(one: Ask, reply: Reply, entries: Sequence[object], keys: list[str],
          today: date) -> Path:  # fmt: skip
    if run._repeats_a_key({"rules": list(entries)}, keys):
        raise ReplyRefused("the answer repeats the key it was called with, or part of it; a "
                           "reading is committed, so this one is not kept")  # fmt: skip
    document = _reading(one, reply, entries, keys, today)
    where = folder(one.project, one.slug)
    path = _free(where, f"{today.isoformat()}.{reading_slug(one.model.reader)}")
    report = validate(document, "journal-reading", path)
    if not report.ok:
        said = "; ".join(str(finding.message) for finding in report.findings[:3])
        raise ReplyRefused(f"the reading made from the answer does not fit its schema: {said}")
    text = HEADER + run._dump(document)
    try:
        kept = yaml.safe_load(text) == document
    except yaml.YAMLError:
        kept = False
    if not kept:
        raise ReplyRefused("the answer holds a character that a file does not keep as written")
    run._write_new(path, text)
    return path


def _free(where: Path, name: str) -> Path:
    """The first name of the day's that no file has."""
    path, number = where / f"{name}.yaml", 1
    while path.exists():
        number += 1
        path = where / f"{name}.{number}.yaml"
    return path


def _reading(one: Ask, reply: Reply, entries: Sequence[object], keys: list[str],
             today: date) -> dict[str, Any]:  # fmt: skip
    """The answer as it is kept: what a person would type of each entry, and why each of the others
    is no proposal."""
    holds: list[dict[str, Any]] = []
    refused: list[dict[str, str]] = []
    seen: set[tuple[str, str]] = set()
    for entry in entries:
        found, gone = sorted_out([entry], one.profile.pages, one.profile.path)
        refused += [{"why": why, "answered": cut(_as_said(given), KEPT)} for given, why in gone]
        for held in found:
            if _is_new(held, seen):
                rule, values, _quote = typed(entry)
                holds.append({"rule": rule, "values": values, "quote": held.quote})
    to = one.model.provider
    texts = [(page, text) for page, text in one.pages]
    return {
        "schema": SCHEMA,
        "journal": one.slug,
        "article_type": one.article_type,
        "reader": one.model.reader,
        "read_on": today.isoformat(),
        "pages_sha256": str(pages_digest(texts)),
        "pages": [{"path": _where(one.project, page.path), "sha256": page_digest(text)}
                  for page, text in texts],
        "provenance": {
            "provider": to.name,
            "model": one.model.name,
            "model_reported": run._plain(reply.model, keys),
            "host": to.host,
            "prompt_sha256": one.sha256,
            "response_id": run._plain(reply.response_id, keys),
            "finish": reply.finish,
            "input_tokens": reply.input_tokens,
            "output_tokens": reply.output_tokens,
            "tool_version": __version__,
        },
        "proposals": holds,
        "refused": refused,
    }  # fmt: skip


def _is_new(held: Held, seen: set[tuple[str, str]]) -> bool:
    new = (held.rule, held.digest) not in seen
    seen.add((held.rule, held.digest))
    return new


def _as_said(entry: object) -> str:
    """An entry as the model wrote it, on one line."""
    return " ".join(json.dumps(entry, ensure_ascii=False).split())


def _unkept(one: Ask, why: str, text: str, keys: list[str]) -> str:
    """Why there is no reading, on one line, and where the answer is to be read where there was
    one."""
    said = run._clean(why, keys)
    said = "".join(char if char.isprintable() else " " for char in said)
    if not text.strip():
        return said
    path = one.dry_run.parent.parent / "refused" / f"{one.dry_run.name}.txt"
    note = (f"The answer {one.model.reader} gave when asked what the pages of {one.slug} require. "
            f"It was not kept as a reading: {said}\n{'-' * 72}\n")  # fmt: skip
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes((note + run._clean(text, keys) + "\n").encode("utf-8", "replace"))
    except OSError as exc:
        return f"{said} (and the answer could not be written to be read: {type(exc).__name__})"
    return f"{said}. What it wrote is in {_where(one.project, path)}"


@contextmanager
def _told(waiting: Waiting | None, most: float) -> Iterator[None]:
    """Tell `waiting` every minute that the answer is still waited for."""
    if waiting is None:
        yield
        return
    done, sent = threading.Event(), time.monotonic()

    def tell() -> None:
        while not done.wait(run.PROGRESS_SECONDS):
            waiting(time.monotonic() - sent, most)

    thread = threading.Thread(target=tell, name="manuscript-guard-waiting", daemon=True)
    thread.start()
    try:
        yield
    finally:
        done.set()
        thread.join()


__all__ = ["key_of", "propose"]
