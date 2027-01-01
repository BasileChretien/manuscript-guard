"""`manuscript-guard set`: one setting of `paper.yaml` written, and every other byte kept.

`paper.yaml` is the author's file, and most of it is comments: what each setting means,
why a convention was added, what the stage ladder is. A YAML library that loads it and
writes it back drops every one of them. So `set` edits the text, in one of three ways:

- the key is written at the top level: its value, and nothing else, is replaced, and a
  comment after it on the same line stays;
- it is not, and one line at the left margin reads `# key: ...`, the commented example
  `init` writes: that line becomes the setting;
- neither: the setting is added at the end of the file.

`review.models` and the settings of `package` are keys under another: the value is replaced, or
its line is added under `review:`, or both lines at the end. How to ask for the inputs a package
withholds (`package.request`) is sentences, which a person may have written over several lines:
those are replaced too.

Then the result is read back. It has to be the settings that were there with that one key
changed, and the schema must find nothing in it that it did not find before. Only then is
the file written, and atomically. Whatever the edit could get wrong is refused before it:
a file of one mapping between braces, anchors and aliases (an edit of one place can change
another), a key written twice (YAML keeps the second, and which one was meant is not for
`set` to guess), and a value over several lines, other than a list of names one to a line
with nothing between them.
"""

from __future__ import annotations

import os
import re
from dataclasses import dataclass, replace
from functools import cache
from pathlib import Path
from typing import TYPE_CHECKING, Any

import yaml

from manuscript_guard import _lazy
from manuscript_guard.contracts._schema import _not_utf8, _plain, load_schema
from manuscript_guard.text_files import beside

if TYPE_CHECKING:
    from jsonschema import Draft202012Validator
else:
    # `cli_setup` imports this module for `KEYS` at every start of the command line, which
    # validates nothing: jsonschema is imported at its first call (`contracts._schema`).
    _lazy.bind(globals(), {"jsonschema": ("Draft202012Validator",)})

#: The models that read the panel's remits, a key `set` writes under another.
MODELS = "review.models"
#: What a deposit is under, what of the data it may hold, how to obtain the rest, and its DOI
#: (`deposit/settings.py` holds each to what it names).
LICENCE, SHARE, REQUEST, DOI = PACKAGE_KEYS = (
    "package.licence", "package.share", "package.request", "package.doi")  # fmt: skip
#: The keys `set` writes, of them those that hold a list, the one that is a yes or no, and the
#: one that is sentences.
KEYS = ("stage", "target_journal", "english_variant", "reporting_guideline", "study_type",
        "code_links", MODELS, *PACKAGE_KEYS)  # fmt: skip
LIST_KEYS = frozenset({"reporting_guideline", MODELS, SHARE})
BOOLEAN_KEYS = frozenset({"code_links"})
SENTENCES = frozenset({REQUEST})
#: What no line of text holds: a control character, a line break, and what YAML refuses. The
#: spaces of other scripts are text: French sets one before a colon.
_NOT_ON_A_LINE = re.compile("[\x00-\x1f\x7f-\x9f\u2028\u2029\ud800-\udfff\ufffe\uffff]")
#: The top-level keys `setup` writes as values, each only where it is blank (`setup/apply.py`).
SETUP_KEYS = ("stage", "target_journal", "english_variant", "reporting_guideline", "study_type",
              "title")  # fmt: skip

#: What is written without quotation marks: a name, read back by YAML as the same text.
_PLAIN = re.compile(r"[A-Za-z0-9][A-Za-z0-9._+-]*\Z")
#: What a YAML 1.2 reader types as other than text, by the core schema's own patterns: a
#: name PyYAML, a YAML 1.1 reader, keeps as text (`1e3`, `0o17`) is quoted all the same,
#: since another tool that reads the file may take it for a number.
_YAML_12 = re.compile(
    r"(?:null|Null|NULL|~|true|True|TRUE|false|False|FALSE"
    r"|[-+]?[0-9]+|0o[0-7]+|0x[0-9a-fA-F]+"
    r"|[-+]?(?:\.[0-9]+|[0-9]+(?:\.[0-9]*)?)(?:[eE][-+]?[0-9]+)?"
    r"|[-+]?\.(?:inf|Inf|INF)|\.(?:nan|NaN|NAN)"
    # The YAML 1.1 booleans as its type repository lists them, in any case: PyYAML leaves
    # `y` and `n` as text, and a reader that follows the list does not.
    r"|(?i:y|n|yes|no|on|off|true|false))\Z"
)
_BOM = chr(0xFEFF)
#: What one edit could reach another setting through.
_UNSAFE = (yaml.AnchorToken, yaml.AliasToken)
#: What PyYAML reads as the end of a line and an editor, or this module, may not: a file
#: that holds one has lines `set` cannot count as YAML does.
_OTHER_BREAKS = {chr(0x85): "U+0085", chr(0x2028): "U+2028", chr(0x2029): "U+2029"}


class Refused(Exception):
    """Why `set` wrote nothing, in a sentence for the author."""


@dataclass(frozen=True)
class Edited:
    """The file's text after the edit, how the key was written, what it held, and what
    `set_key` made of the words it was given."""

    text: str
    how: str  # "replaced", "uncommented", "appended" or "unchanged"
    before: Any
    now: Any = None


def written(value: Any) -> str:
    """A value as `set` writes it: a name plain, other text in single quotation marks, a
    list between brackets; and, for `setup` and `journal`, a number as its digits and a yes or
    no as `true` or `false`."""
    if isinstance(value, list):
        return "[" + ", ".join(written(entry) for entry in value) + "]"
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, int):
        return str(value)
    if isinstance(value, float):
        return f"{value:.10f}".rstrip("0").rstrip(".")
    plain = _PLAIN.match(value) and not _YAML_12.match(value)
    if plain and yaml.safe_load(f"k: {value}") == {"k": value}:
        return value
    return "'" + value.replace("'", "''") + "'"


def _loaded(text: str) -> dict:
    try:
        document = _plain(yaml.safe_load(text))
    except Exception as exc:  # noqa: BLE001 - whatever the parser raises is about the text
        raise Refused(f"it cannot be read as YAML: {exc}") from exc
    if document is None:
        return {}
    if not isinstance(document, dict):
        raise Refused("it holds no settings, one `key: value` to a line")
    return document


def _structure(text: str) -> tuple[yaml.Node | None, list[tuple[int, int]]]:
    """The file as YAML composes it, and where each scalar stands; refused where an edit
    of one line cannot be trusted."""
    try:
        tokens = list(yaml.scan(text, Loader=yaml.SafeLoader))
        root = yaml.compose(text, Loader=yaml.SafeLoader)
    except yaml.YAMLError as exc:
        raise Refused(f"it cannot be read as YAML: {exc}") from exc
    for token in tokens:
        if isinstance(token, _UNSAFE):
            raise Refused(
                f"line {token.start_mark.line + 1} holds an anchor or an alias, through which "
                "one edit can change another setting; write the value out where it is used"
            )
    if root is not None and not isinstance(root, yaml.MappingNode):
        raise Refused("it holds no settings, one `key: value` to a line")
    if root is not None and root.flow_style:
        raise Refused(
            "its settings are one mapping between braces, which cannot be edited a line at a "
            "time; write them one `key: value` to a line"
        )
    _no_key_twice(root)
    scalars = [
        (token.start_mark.index, token.end_mark.index)
        for token in tokens
        if isinstance(token, yaml.ScalarToken)
    ]
    return root, scalars


def _no_key_twice(root: yaml.Node | None) -> None:
    stack = [root] if root is not None else []
    while stack:
        node = stack.pop()
        if isinstance(node, yaml.SequenceNode):
            stack.extend(node.value)
        if not isinstance(node, yaml.MappingNode):
            continue
        seen: dict[str, int] = {}
        for key, value in node.value:
            line = key.start_mark.line + 1
            if isinstance(key, yaml.ScalarNode) and key.value in seen:
                raise Refused(
                    f"`{key.value}` is written twice, on lines {seen[key.value]} and {line}: "
                    "YAML keeps the second, and which one is meant is not for `set` to "
                    "guess; take one out"
                )
            if isinstance(key, yaml.ScalarNode):
                seen[key.value] = line
            stack += [key, value]


def _line_start(text: str, at: int) -> int:
    return max(text.rfind("\n", 0, at), text.rfind("\r", 0, at)) + 1


def _line_end(text: str, at: int) -> int:
    ends = [found for found in (text.find("\n", at), text.find("\r", at)) if found >= 0]
    return min(ends, default=len(text))


def _line_break(text: str) -> str:
    found = re.search(r"\r\n|\n|\r", text)
    return found[0] if found else "\n"


def _replaced(text: str, key: yaml.Node, value: yaml.Node, new: Any, *,
              sentences: bool = False) -> str:  # fmt: skip
    """The text with the value `key` holds replaced by `new`. `sentences`: a text over several
    lines is one a person wrote so, and is replaced as well."""
    start, end = value.start_mark.index, value.end_mark.index
    one_line = value.start_mark.line == value.end_mark.line
    if isinstance(value, yaml.ScalarNode) and value.style not in ("|", ">") and one_line:
        if start == end:  # nothing after the colon: what follows it on the line is kept
            return text[:start] + " " + written(new) + text[start:]
        return text[:start] + written(new) + text[end:]
    if isinstance(value, yaml.SequenceNode) and value.flow_style and one_line:
        return text[:start] + written(new) + text[end:]
    if isinstance(value, yaml.SequenceNode) and not value.flow_style and isinstance(new, list):
        return _block_replaced(text, key, value, new)
    if sentences and isinstance(value, yaml.ScalarNode):
        return _sentences_replaced(text, value, new)
    raise Refused(
        f"`{key.value}` holds a value over several lines, which `set` does not rewrite; "
        "put it on one line, or edit it by hand"
    )


def _sentences_replaced(text: str, value: yaml.ScalarNode, new: str) -> str:
    """A text over several lines replaced by one on the key's line. What follows it stays: the
    blank lines a block's end takes in, and the comment beside its `>` or `|`."""
    start = value.start_mark.index
    old = text[start : value.end_mark.index].rstrip(" \t\r\n")
    beside_it = ""
    if value.style in ("|", ">"):
        beside_it = re.sub(r"\A[|>][-+0-9]*", "", old[: _line_end(old, 0)]).rstrip()
    return text[:start] + written(new) + beside_it + text[start + len(old) :]


def _block_replaced(text: str, key: yaml.Node, value: yaml.SequenceNode, new: list) -> str:
    """A list written one entry to a line, replaced by `new` in the same layout: each
    entry a name on its own line, one after another, with nothing between them."""
    items = value.value
    lines = []
    for item in items:
        if not isinstance(item, yaml.ScalarNode) or item.start_mark.line != item.end_mark.line:
            lines = []
            break
        begin = _line_start(text, item.start_mark.index)
        finish = _line_end(text, item.end_mark.index)
        raw = re.escape(text[item.start_mark.index : item.end_mark.index])
        if not re.fullmatch(rf"[ \t]*-[ \t]+{raw}[ \t]*", text[begin:finish]):
            lines = []
            break
        lines.append((begin, finish))
    key_end = _line_end(text, key.end_mark.index)
    after_key = text[key_end : key_end + 2]
    breaks = ("\r\n",) if after_key == "\r\n" else (after_key[:1],)
    joined = lines and all(
        text[previous_end:next_begin] in breaks
        for previous_end, next_begin in zip(
            [key_end, *(end for _begin, end in lines[:-1])],
            [begin for begin, _end in lines],
            strict=True,
        )
    )
    if not joined:
        raise Refused(
            f"`{key.value}` is a list with a comment, a blank line or an entry over several "
            "lines among its entries, which `set` would lose; edit it by hand"
        )
    first, last = lines[0][0], lines[-1][1]
    if new:
        prefix = text[first : items[0].start_mark.index]
        entries = breaks[0].join(prefix + written(entry) for entry in new)
        return text[:first] + entries + text[last:]
    colon = text.index(":", key.end_mark.index)
    return text[: colon + 1] + " []" + text[colon + 1 : key_end] + text[last:]


def _uncommented(text: str, key: str, new: Any, scalars: list[tuple[int, int]]) -> str | None:
    """The text with the one line `# key: ...` at the left margin made the setting, or
    None where there is no such line or more than one."""
    pattern = re.compile(rf"^#[ \t]?{re.escape(key)}:(?=[ \t\r\n]|\Z)[^\r\n]*", re.MULTILINE)
    found = [
        line
        for line in pattern.finditer(text)
        if not any(start < line.start() < end for start, end in scalars)
    ]
    if len(found) != 1:
        return None
    line = found[0]
    # The line without its `#`, read as a setting, has its value replaced as a setting's
    # is: a note after it on the line stays. Where it is not one line of YAML, it is left.
    rest = line[0][1:]
    inner = rest[1:] if rest[:1] in (" ", "\t") else rest
    try:
        entry = yaml.compose(inner, Loader=yaml.SafeLoader)
        name, value = entry.value[0]
        made = _replaced(inner, name, value, new)
    except (yaml.YAMLError, AttributeError, IndexError, TypeError, Refused):
        return None
    return text[: line.start()] + made + text[line.end() :]


def _appended(text: str, key: str, new: Any) -> str:
    end = _line_break(text)
    body = text if not text or text.endswith(("\n", "\r")) else text + end
    return f"{body}{key}: {written(new)}{end}"


@cache
def _validator(schema: str) -> Draft202012Validator:
    """The file's schema, made into a validator at the first edit and not at import."""
    return Draft202012Validator(load_schema(schema))


def _errors(document: dict, schema: str = "paper") -> set[tuple[str, str]]:
    return {
        ("/".join(str(part) for part in error.absolute_path), error.message)
        for error in _validator(schema).iter_errors(document)
    }


def edit(text: str, key: str, new: Any, *, keys: tuple[str, ...] = KEYS) -> Edited:
    """`text`, a `paper.yaml`, with `key` set to `new`; `Refused` where that cannot be done
    with nothing else changed. `keys` are those that may be written: `set`'s, and `setup`
    adds the title (`SETUP_KEYS`)."""
    if key not in keys:
        raise Refused(f"`set` writes {', '.join(keys)}, and not `{key}`")
    if "." in key:
        return edit_child(text, *key.split("."), new, by="set")
    held = Draft202012Validator(load_schema("paper")["properties"][key])
    wrong = next(iter(held.iter_errors(new)), None)
    if wrong is not None:
        raise Refused(f"`{key}` cannot be {written(new)}: {wrong.message}")
    other = next((name for character, name in _OTHER_BREAKS.items() if character in text), None)
    if other is not None:
        raise Refused(
            f"it holds {other}, which YAML reads as the end of a line where an editor may show "
            "none, so the lines `set` would edit are not the lines YAML reads; take it out, "
            "or write it as an escape between double quotation marks"
        )
    root, scalars = _structure(text)
    before = _loaded(text)
    if key in before and before[key] == new:
        return Edited(text, "unchanged", before[key])
    present = [
        (name, value)
        for name, value in (root.value if root is not None else ())
        if isinstance(name, yaml.ScalarNode) and name.value == key
    ]
    if present:
        tries = [("replaced", _replaced(text, *present[0], new))]
    else:
        uncommented = _uncommented(text, key, new, scalars)
        tries = [("uncommented", uncommented)] if uncommented is not None else []
        # Where the commented line stands inside another setting's block, made a setting it
        # would end that block: it is left, and the setting is added at the end instead.
        tries.append(("appended", _appended(text, key, new)))
    expected = {**before, key: new}
    for how, candidate in tries:
        try:
            after = _loaded(candidate)
            _structure(candidate)
        except Refused:
            continue
        if after == expected:
            written_as = how
            break
    else:
        raise Refused(
            f"the file, written, would not read back as its settings with only `{key}` "
            "changed; edit it by hand"
        )
    added = _errors(after) - _errors(before)
    if added:
        where, said = sorted(added)[0]
        raise Refused(f"the schema would refuse the file: {where or '(root)'}: {said}")
    return Edited(candidate, written_as, before.get(key))


# --------------------------------------------------------------------------- the file


def read(path: Path) -> tuple[str, str]:
    """The text of `paper.yaml` with its line endings as they are, and a byte-order mark
    taken off and given apart."""
    try:
        data = path.read_bytes()
    except OSError as exc:
        raise Refused(f"it cannot be read: {exc.strerror or exc}") from exc
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError as exc:
        said = _not_utf8(data, exc)[0].replace("cannot read as", "it cannot be read as", 1)
        raise Refused(said) from exc
    return (_BOM, text[1:]) if text.startswith(_BOM) else ("", text)


def write(path: Path, text: str) -> None:
    """Replace `path` by `text` at once: a file in the same folder, then a rename over it,
    so that a reader sees the old file or the new one and never half of one."""
    with beside(path, text.encode("utf-8")) as made:
        os.replace(made, path)


def _writable(path: Path) -> None:
    """Refuse a `paper.yaml` its owner made read-only: `set` would replace it anyway on a
    POSIX system, where the folder is what a rename asks, and on Windows the copy of its
    mode left the new file read-only and the rename refused."""
    if path.exists() and not os.access(path, os.W_OK):
        raise Refused("it is read-only; make it writable first if it is to be changed")


def _one_file(path: Path) -> None:
    """Refuse a `paper.yaml` that is a link: replacing it would write a file of its own in
    its place, and the file it points to, or shares its contents with, would keep the old
    text."""
    if path.is_symlink():
        raise Refused(
            "it is a symbolic link, which `set` would replace by a file; run it on the file "
            "the link points to"
        )
    try:
        links = path.stat().st_nlink
    except OSError:
        return  # `read` says why it cannot be read
    if links > 1:
        raise Refused(
            "it has more than one hard link, and `set` would write a new file under this "
            "name only; edit it by hand"
        )


def _on_a_line(key: str, word: str) -> bool:
    """Whether `word` is on one line: a sentence or a file's path in the author's language, or
    another setting's name, which holds no space but the usual one."""
    if key in (REQUEST, SHARE):
        return not _NOT_ON_A_LINE.search(word)
    return word.isprintable()


def value_of(key: str, words: list[str], root: Path | None = None) -> Any:
    """What the words given on the command line set `key` to. `root` is the project's, whose
    analysis says which inputs `package.share` may list."""
    for word in words:
        if not word or word != word.strip() or not _on_a_line(key, word):
            if key in (REQUEST, SHARE):
                raise Refused(
                    f"`{key}` cannot be {word!r}: it takes one line of text, with no tab or "
                    "other control character in it, and no space before or after it"
                )
            raise Refused(
                f"{word!r} is not a name: a value is one line of text, with no space before "
                "or after it"
            )
    if key == LICENCE:
        from manuscript_guard.deposit import settings

        return settings.licence(words)
    if key in LIST_KEYS:
        twice = sorted({word for word in words if words.count(word) > 1})
        if twice:
            raise Refused(f"{', '.join(twice)} is given twice")
        if key == SHARE and root is not None:
            from manuscript_guard.deposit import settings

            return settings.shared(root, words)
        return list(words)
    if len(words) != 1:
        raise Refused(f"`{key}` takes one value, and {len(words)} were given")
    if key in (REQUEST, DOI):
        from manuscript_guard.deposit import settings

        return settings.doi(words[0]) if key == DOI else settings.request(words[0])
    if key in BOOLEAN_KEYS:
        if words[0] not in ("true", "false"):
            raise Refused(f"`{key}` takes true or false, not {words[0]!r}")
        return words[0] == "true"
    return words[0]


def journals(root: Path) -> list[str]:
    """The journals `target_journal` can name: each profile the project or the toolkit
    holds, and each profile the shortlist gives one of its candidates."""
    from manuscript_guard.contracts import ContractError, Project, read_structured
    from manuscript_guard.gates.journal import available_profiles
    from manuscript_guard.shortlist import shortlist_path

    project = Project(root, {}, None)  # neither reads a setting
    named = set(available_profiles(project))
    try:
        shortlist = read_structured(shortlist_path(project))
    except ContractError:
        shortlist = None  # the shortlist's own check says what is wrong with it
    candidates = shortlist.get("candidates") if isinstance(shortlist, dict) else None
    for candidate in candidates if isinstance(candidates, list) else ():
        profile = candidate.get("profile") if isinstance(candidate, dict) else None
        if isinstance(profile, str) and profile:
            named.add(profile)
    return sorted(named)


def _choices(root: Path, key: str) -> list[str] | None:
    """The values `key` may take in this project, or None where any name will do."""
    from manuscript_guard.policy import STAGES

    if key == "stage":
        return list(STAGES)
    if key == "target_journal":
        return journals(root)
    if key in ("english_variant", "study_type"):
        return list(load_schema("paper")["properties"][key]["enum"])
    return None


def _readers(text: str, models: list[str]) -> None:
    """Refuse a model the panel could not be read by: one not named `provider/model`, of a
    provider that neither the toolkit nor this `paper.yaml` knows, or filed as another is. An
    empty list asks nothing of the providers."""
    if not models:
        return
    from manuscript_guard.panel.plan import PlanError, one_file_each
    from manuscript_guard.panel.providers import ConfigError, configured_models

    paper = _loaded(text)
    review = paper.get("review")
    held = review if isinstance(review, dict) else {}
    try:
        one_file_each(configured_models({**paper, "review": {**held, "models": models}}))
    except (ConfigError, PlanError) as exc:
        raise Refused(str(exc)) from exc


def set_key(path: Path, key: str, words: list[str]) -> Edited:
    """Set `key` of the `paper.yaml` at `path` from the words given, and write the file;
    `Refused`, with the file as it was, where that cannot be done."""
    new = value_of(key, words, path.parent)
    # Before the file is read: the choices are the policy's, the schema's, and for a
    # journal the profiles and the shortlist of the project, none of them in paper.yaml.
    choices = _choices(path.parent, key)
    if choices is not None and new not in choices:
        said = (
            f"it takes one of {', '.join(choices)}"
            if choices
            else "no journal profile is in this project or the toolkit, and the shortlist "
            "names none"
        )
        if key == "target_journal":
            said += (
                f"; start a profile with `manuscript-guard journal --template {new}`, or give "
                "the journal's candidate in journals/shortlist.yaml its `profile`"
            )
        raise Refused(f"`{key}` cannot be {new!r}: {said}")
    mark, text = read(path)
    if key == MODELS:
        _readers(text, new)
    if key == LICENCE and isinstance(new, str) and _is_a_list(text, key):
        new = [new]  # one licence of a list is written as that list's one entry
    done = replace(edit(text, key, new), now=new)
    if done.how == "unchanged":
        return done  # nothing is written, so a read-only or linked file is no matter
    _writable(path)
    _one_file(path)
    try:
        write(path, mark + done.text)
    except OSError as exc:
        raise Refused(f"it could not be written: {exc.strerror or exc}") from exc
    return done


def _is_a_list(text: str, key: str) -> bool:
    """Whether `text` holds a list as `key`, a setting under another."""
    parent, child = key.split(".")
    held = _loaded(text).get(parent)
    return isinstance(held, dict) and isinstance(held.get(child), list)


# --------------------------------------------------------------------------- package.doi

#: The prefix DataCite gives test DOIs, which Zenodo's sandbox mints.
TEST_PREFIX = "10.5072/"


def _doi_inserted(text: str, root: yaml.Node | None, doi: str) -> str:
    """The text with `doi` written under `package` (`_child_inserted`)."""
    return _child_inserted(
        text, root, "package", "doi", doi,
        refusal="`package` is not written one key to a line, which `deposit` does not "
        "rewrite; add `doi:` under it by hand",
    )  # fmt: skip


def _child_inserted(text: str, root: yaml.Node | None, parent: str, child: str, new: Any, *,
                    refusal: str) -> str:  # fmt: skip
    """The text with `child` written under `parent`: its value replaced where it is a line of
    its own, a line added under `parent:` at its keys' indent where it is not, and the two
    lines added at the end where there is no `parent`."""
    found = [(name, value) for name, value in (root.value if root is not None else ())
             if isinstance(name, yaml.ScalarNode) and name.value == parent]  # fmt: skip
    end = _line_break(text)
    if not found:
        body = text if not text or text.endswith(("\n", "\r")) else text + end
        return f"{body}{parent}:{end}  {child}: {written(new)}{end}"
    key, value = found[0]
    if isinstance(value, yaml.MappingNode) and not value.flow_style:
        inner = [(name, held) for name, held in value.value
                 if isinstance(name, yaml.ScalarNode) and name.value == child]  # fmt: skip
        if inner:
            return _replaced(text, *inner[0], new, sentences=f"{parent}.{child}" in SENTENCES)
        indent = " " * value.value[0][0].start_mark.column
    elif isinstance(value, yaml.ScalarNode) and value.value == "" and value.style is None:
        indent = "  "  # `parent:` with nothing under it
    else:
        raise Refused(refusal)
    after_key = _line_end(text, key.end_mark.index)
    line = f"{indent}{child}: {written(new)}"
    if after_key == len(text):
        return f"{text}{end}{line}{end}"
    breaks = "\r\n" if text[after_key : after_key + 2] == "\r\n" else text[after_key]
    return text[: after_key + len(breaks)] + line + breaks + text[after_key + len(breaks) :]


def edit_package_doi(text: str, doi: str) -> Edited:
    """`text`, a `paper.yaml`, with `package.doi` set to `doi` and nothing else changed;
    `Refused` where that cannot be done, or `doi` is a test DOI or no DOI."""
    from manuscript_guard.deposit.settings import not_a_test

    not_a_test(doi)
    held = Draft202012Validator(load_schema("paper")["properties"]["package"])
    wrong = next(iter(held.iter_errors({"doi": doi})), None)
    if wrong is not None:
        raise Refused(f"`package.doi` cannot be {doi!r}: {wrong.message}")
    if any(character in text for character in _OTHER_BREAKS):
        raise Refused("it holds a character YAML reads as the end of a line where an editor "
                      "may show none; take it out first")  # fmt: skip
    root, _scalars = _structure(text)
    before = _loaded(text)
    package = before.get("package")
    if package is not None and not isinstance(package, dict):
        raise Refused("`package` is not a mapping of settings")
    was = (package or {}).get("doi")
    if was == doi:
        return Edited(text, "unchanged", was)
    candidate = _doi_inserted(text, root, doi)
    try:
        after = _loaded(candidate)
        _structure(candidate)
    except Refused:
        after = None
    if after != {**before, "package": {**(package or {}), "doi": doi}}:
        raise Refused("the file, written, would not read back as its settings with only "
                      "`package.doi` changed; add it by hand")  # fmt: skip
    added = _errors(after) - _errors(before)
    if added:
        where, said = sorted(added)[0]
        raise Refused(f"the schema would refuse the file: {where or '(root)'}: {said}")
    return Edited(candidate, "replaced" if was is not None else "appended", was)


def set_package_doi(path: Path, doi: str) -> Edited:
    """Set `package.doi` of the `paper.yaml` at `path`, every comment and other line kept;
    `Refused`, with the file as it was, where that cannot be done."""
    mark, text = read(path)
    done = edit_package_doi(text, doi)
    if done.how == "unchanged":
        return done
    _writable(path)
    _one_file(path)
    try:
        write(path, mark + done.text)
    except OSError as exc:
        raise Refused(f"it could not be written: {exc.strerror or exc}") from exc
    return done


# --------------------------------------------------------------------------- setup's writes


def _checked_text(text: str) -> tuple[yaml.Node | None, dict]:
    """The file's structure and settings, refused as `edit` refuses a file it cannot edit."""
    other = next((name for character, name in _OTHER_BREAKS.items() if character in text), None)
    if other is not None:
        raise Refused(f"it holds {other}, which YAML reads as the end of a line where an "
                      "editor may show none; take it out first")  # fmt: skip
    root, _scalars = _structure(text)
    return root, _loaded(text)


def _read_back(candidate: str, before: dict, expected: dict, what: str,
               schema: str = "paper") -> None:  # fmt: skip
    try:
        after = _loaded(candidate)
        _structure(candidate)
    except Refused:
        after = None
    if after != expected:
        raise Refused(f"the file, written, would not read back as its settings with only "
                      f"`{what}` changed; edit it by hand")  # fmt: skip
    added = _errors(after, schema) - _errors(before, schema)
    if added:
        where, said = sorted(added)[0]
        raise Refused(f"the schema would refuse the file: {where or '(root)'}: {said}")


def edit_child(text: str, parent: str, child: str, new: Any, *, by: str = "setup") -> Edited:
    """`text`, a `paper.yaml`, with `parent.child` set to `new` (`custodian:
    {minimum_cell_count: 5}`, `literature: {sources_in_git: true}`) and nothing else changed;
    `Refused` where that cannot be done, in words that name the command it is done `by`."""
    schema = load_schema("paper")["properties"][parent]["properties"][child]
    wrong = next(iter(Draft202012Validator(schema).iter_errors(new)), None)
    if wrong is not None:
        raise Refused(f"`{parent}.{child}` cannot be {written(new)}: {wrong.message}")
    root, before = _checked_text(text)
    held = before.get(parent)
    if held is not None and not isinstance(held, dict):
        raise Refused(f"`{parent}` is not a mapping of settings")
    was = (held or {}).get(child)
    if was == new:
        return Edited(text, "unchanged", was)
    candidate = _child_inserted(
        text, root, parent, child, new,
        refusal=f"`{parent}` is not written one key to a line, which `{by}` does not "
        f"rewrite; add `{child}:` under it by hand",
    )  # fmt: skip
    expected = {**before, parent: {**(held or {}), child: new}}
    _read_back(candidate, before, expected, f"{parent}.{child}")
    return Edited(candidate, "replaced" if was is not None else "appended", was)


def _block(value: Any, indent: str, end: str) -> list[str]:
    """`value`, a list of mappings of names (the registrations), as lines of a block."""
    lines = []
    for entry in value:
        pairs = list(entry.items())
        first, *rest = pairs
        lines.append(f"{indent}- {first[0]}: {written(first[1])}")
        lines += [f"{indent}  {name}: {written(held)}" for name, held in rest]
    return lines


def edit_block(text: str, key: str, new: list) -> Edited:
    """`text`, a `paper.yaml`, with the top-level `key` written as a block, one entry of `new`
    to a line (`registration`): added at the end where the file does not hold the key, and in
    place of `key: []` where it holds an empty list. `Refused` where the key holds anything
    else, or the file would not read back as its settings with it written."""
    schema = load_schema("paper")["properties"][key]
    wrong = next(iter(Draft202012Validator(schema).iter_errors(new)), None)
    if wrong is not None:
        raise Refused(f"`{key}` cannot be {new!r}: {wrong.message}")
    root, before = _checked_text(text)
    end = _line_break(text)
    if key in before:
        if before[key] == new:
            return Edited(text, "unchanged", before[key])
        if before[key] != []:
            raise Refused(f"`{key}` is set already, and `setup` replaces no setting")
        candidate = _empty_list_filled(text, root, key, _block(new, "  ", end), end)
        how = "replaced"
    else:
        body = text if not text or text.endswith(("\n", "\r")) else text + end
        candidate = body + end.join([f"{key}:", *_block(new, "  ", end)]) + end
        how = "appended"
    _read_back(candidate, before, {**before, key: new}, key)
    return Edited(candidate, how, before.get(key))


def _empty_list_filled(text: str, root: yaml.Node, key: str, lines: list[str], end: str) -> str:
    """The text with `key: []`, an empty list on one line, followed by `lines` in its place."""
    _name, value = next((name, value) for name, value in root.value
                       if isinstance(name, yaml.ScalarNode) and name.value == key)  # fmt: skip
    if not (isinstance(value, yaml.SequenceNode) and value.flow_style
            and value.start_mark.line == value.end_mark.line):  # fmt: skip
        raise Refused(f"`{key}` is an empty list over several lines; write it as `{key}: []`")
    after = _line_end(text, value.end_mark.index)
    kept = text[: value.start_mark.index].rstrip(" \t") + text[value.end_mark.index : after]
    return kept + end + end.join(lines) + text[after:]


__all__ = [
    "DOI",
    "KEYS",
    "LICENCE",
    "LIST_KEYS",
    "MODELS",
    "PACKAGE_KEYS",
    "REQUEST",
    "SETUP_KEYS",
    "SHARE",
    "TEST_PREFIX",
    "Edited",
    "Refused",
    "edit",
    "edit_block",
    "edit_child",
    "edit_package_doi",
    "journals",
    "read",
    "set_key",
    "set_package_doi",
    "value_of",
    "write",
]
