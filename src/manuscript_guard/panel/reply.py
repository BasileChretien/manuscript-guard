"""Reading what a model answered: one JSON object of the agreed shape, or nothing.

A reply is untrusted input. It is accepted when it is exactly one JSON object that fits the
reply schema, bare or inside a single code fence, and refused otherwise with a message that
says what was wrong. Nothing is repaired: prose around the object is not trimmed away, a
truncated object is not closed, a verdict outside the vocabulary is not mapped to the nearest
one, and a missing field is not filled in. Each of those would be this tool writing part of
the review, and a review nobody wrote must not be filed.

One thing is read as what it plainly says. A finding's `where`, `ask`, `missing`, `edits` and
`quote` may be left out, and a model that leaves a key out often writes `null` for it. Null
says what absence says, so the key is taken as absent (round 1 of #276: the prompt showing
`ask` drew a null, and the whole reply was refused). No other key may be null. A reader of
the manuscript is asked to quote every finding, and a finding that quotes nothing is still
filed: it is counted unanchored when the reading is filed (`run.py`), and the reply is not
refused for it. A quote that is not text, a list of two places say, is of the wrong type, and
refuses the reply as any such key does (round 2 of #581).

A design round reads the plan, and its readers are not offered edits: one that suggests
them anyway is refused, since an edit is to the manuscript's words and there are none in
what it read.
"""

from __future__ import annotations

import json
import re
from functools import cache

from jsonschema import Draft202012Validator

from manuscript_guard.contracts._schema import load_schema
from manuscript_guard.literature.topics import says_nothing

SCHEMA = "review_reply"
SHOWN_ERRORS = 5
TOO_DEEP = "the reply is nested too deeply to be a review"

#: The whole reply inside one fence: an opening line, a closing line, and between them what
#: has to be the one JSON object. Two fenced blocks do not parse as one object, so they are
#: refused by the parser rather than by looking for a second fence, which also refused a
#: reply that only quoted three backticks inside a finding.
_FENCED = re.compile(r"```(?:json)?[ \t]*\r?\n(?P<inside>.*)\r?\n```", re.DOTALL)


class ReplyRefused(Exception):
    """The reply cannot be filed, and the reason is in the message."""


@cache
def _schema() -> dict:
    return load_schema(SCHEMA)


def reply_schema() -> dict:
    """The schema every reply is validated against, from which a request's is made where
    the provider takes one (`sent_schema`, Drug_Japan D43), so that the two cannot differ.
    Not to be changed by a caller."""
    return _schema()


#: The annotations of the reply schema that a request leaves out. They say which draft the
#: schema is written in and where it lives, constrain nothing, and Gemini's endpoints have
#: refused unknown schema keys of this kind.
NOT_SENT = ("$schema", "$id")


@cache
def sent_schema() -> dict:
    """The schema a request sends where the provider takes one (`client.build_body`): the
    reply schema less its `NOT_SENT` annotations, every constraint as it is. The reply is
    validated against `reply_schema` itself. Not to be changed by a caller."""
    return {key: value for key, value in reply_schema().items() if key not in NOT_SENT}


def _no_repeats(pairs: list[tuple[str, object]]) -> dict:
    found: dict = {}
    for key, value in pairs:
        if key in found:
            raise ReplyRefused(
                f"the reply gives {key!r} twice; a parser would keep the second and say "
                "nothing, and which one was meant is a guess"
            )
        found[key] = value
    return found


def _unwritable(node: object) -> bool:
    """Whether any string in the reply holds a character a record cannot be written with: a
    NUL, or half of a surrogate pair, which is not text and cannot be encoded as UTF-8.

    Called on a reply that already fits the schema, so it is a few levels deep at most.
    """
    if isinstance(node, str):
        return any(ord(char) == 0 or 0xD800 <= ord(char) <= 0xDFFF for char in node)
    if isinstance(node, dict):
        return any(_unwritable(key) or _unwritable(value) for key, value in node.items())
    if isinstance(node, list):
        return any(_unwritable(item) for item in node)
    return False


def fitting(document: dict, schema: dict) -> dict:
    """The parsed reply if it fits `schema` and can be written, or `ReplyRefused`."""
    validator = Draft202012Validator(schema)
    errors = sorted(validator.iter_errors(document), key=lambda e: list(e.absolute_path))
    if errors:
        said = [
            f"{'/'.join(str(part) for part in error.absolute_path) or '(root)'}: "
            f"{error.message[:200]}"
            for error in errors[:SHOWN_ERRORS]
        ]
        more = f" (and {len(errors) - SHOWN_ERRORS} more)" if len(errors) > SHOWN_ERRORS else ""
        raise ReplyRefused("the reply does not fit the review schema: " + "; ".join(said) + more)
    if _unwritable(document):
        raise ReplyRefused(
            "the reply holds a character that is not text (a NUL, or half of a surrogate "
            "pair), so it cannot be written to a record"
        )
    return document


def _checked(document: dict) -> dict:
    """The parsed reply if it fits the review's schema, without the keys that say nothing."""
    fitting(document, reply_schema())
    document["findings"] = [
        {key: value for key, value in finding.items() if not _left_out(key, value)}
        for finding in document["findings"]
    ]
    return document


#: The keys of a finding a reply may write as null, meaning left out.
_MAY_BE_NULL = ("where", "ask", "missing", "edits", "quote")


def _left_out(key: str, value: object) -> bool:
    # And no edits, an empty list: the prompt shows the key on every finding, and a model
    # with no wording to offer writes `[]` (round 1 of #367: the whole reading was refused).
    # A quote of nothing but white space quotes nothing, as null does: the finding is filed
    # unanchored (Basile, 2026-11-07), and a record holds no quote that is no words.
    # A subject left out that is "none" or "n/a" is none, and the key is taken as absent: kept,
    # it was a topic no list could end.
    return (
        key in _MAY_BE_NULL
        and value is None
        or key == "edits"
        and value == []
        or key == "quote"
        and isinstance(value, str)
        and not value.strip()
        or key == "missing"
        and isinstance(value, str)
        and says_nothing(value)
    )


def one_object(text: str) -> dict:
    """The one JSON object that a reply is, or `ReplyRefused`."""
    body = text.strip()
    fenced = _FENCED.fullmatch(body)
    if fenced is not None:
        body = fenced.group("inside")
    if not body.strip():
        raise ReplyRefused("the reply is empty")
    try:
        document = json.loads(body, object_pairs_hook=_no_repeats)
    except RecursionError:
        raise ReplyRefused(TOO_DEEP) from None
    except ValueError as exc:
        raise ReplyRefused(
            f"the reply is not one JSON object and nothing else ({exc}); text before or "
            "after the object is not trimmed away"
        ) from None
    if not isinstance(document, dict):
        raise ReplyRefused("the reply is JSON, but not an object")
    return document


def parse_reply(text: str, *, design: bool = False) -> dict:
    """The reply as a validated dict, or `ReplyRefused`. A design reading may suggest no
    edits."""
    document = one_object(text)
    try:
        checked = _checked(document)
    except RecursionError:
        # Nesting that closes again parses. With the schema checked before anything walks
        # the reply, the jsonschema version this was written against refuses such a value
        # by its type without descending into it, and this is never reached. It is kept for
        # a version that does descend: the answer must be a refusal there too.
        raise ReplyRefused(TOO_DEEP) from None
    if design and any("edits" in finding for finding in checked["findings"]):
        raise ReplyRefused(
            "the reply suggests edits, and a design round reads the plan: an edit is to the "
            "manuscript's words, and there are none in what it read"
        )
    return checked


__all__ = ["NOT_SENT", "ReplyRefused", "fitting", "one_object", "parse_reply", "reply_schema",
           "sent_schema"]  # fmt: skip
