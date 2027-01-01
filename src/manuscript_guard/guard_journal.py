"""The guard's rule on a journal's profile: an edit that writes what a person said of a rule, or
takes it away, is put to the person (`guard.py` asks it).

An agent fills a profile, and its rules are `unconfirmed`. Who confirmed one, under `confirmed:`,
and who looked for one and found none, under `no_rule:`, are a named person's word, which `journal
--confirm` and `--no-rule` write. No check can tell a name an agent typed from the person's own.
"""

from __future__ import annotations

import re
from pathlib import Path

from manuscript_guard.guard_rules import _whole_texts
from manuscript_guard.hooks_base import _relative_to_project

BLOCKS = ("confirmed", "no_rule")
_PROFILE = re.compile(r"profiles/journals/.+\.yaml", re.IGNORECASE)
#: Either block as a key, on a line that is not a comment, in block or flow style. The artwork
#: rules have a `confirmed: true` of their own, which is no person's word: with a yes or a no after
#: it, it is that one's.
_KEY = re.compile(
    r"""(?m)^(?![ \t]*#).*?\b(?:confirmed|no_rule)["']?[ \t]*:"""
    r"""(?![ \t]*["']?(?:true|false|yes|no)\b)""",
    re.IGNORECASE,
)


def said_by_a_person(text: str) -> str | None:
    """What a profile's text has under the two blocks, spelt out; None where it has neither; and
    the text itself where YAML cannot read it, so that two unreadable texts differ unless they are
    equal."""
    import yaml

    try:
        document = yaml.safe_load(text)
    except Exception:  # noqa: BLE001 - `2026-02-30` is a ValueError, not a YAML error
        return text if _KEY.search(text) else None
    held = {block: document[block] for block in BLOCKS if document.get(block)} \
        if isinstance(document, dict) else {}  # fmt: skip
    return repr(held) if held else None


def confirms(path: Path, payload: dict) -> str | None:
    """Why an edit of a journal's profile that adds, changes or takes away a person's word on a
    rule is put to them, or None where it leaves each as it was. A patch, which holds only the
    lines it changes, is put to them where one of those lines names a block, or the file has
    one."""
    found = _relative_to_project(path)
    if found is None or not _PROFILE.fullmatch(found[1]):
        return None
    before, after = _whole_texts(payload, path)
    if after is None:
        if not any(_KEY.search(text) for text in before):
            return None
    elif said_by_a_person(before[0]) == said_by_a_person(after):
        return None
    return (
        f"{found[1]}: this edit adds, changes or takes away what a named person said of the "
        "journal's rules, under `confirmed` or `no_rule`, or may. Whether a rule is the journal's "
        "for this paper is that person's to say, with `manuscript-guard journal --confirm <rule> "
        "--as <name>`. An agent fills the rules and leaves them unconfirmed."
    )


__all__ = ["BLOCKS", "confirms", "said_by_a_person"]
