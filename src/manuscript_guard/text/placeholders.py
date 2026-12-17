"""The binding syntax: `{{results.key}}`, `{{lit.key}}`, `{{table.key}}`, `{{figure.key}}`,
`{{method.step}}`, the anchor that points a Methods claim at the code step it describes,
`{{ref.table.key}}` and `{{num.table.key}}`, which print the number the document gives a
table or a figure (`crossref.py`), and `{{statement.ai_use}}`, which prints the AI-use
statement the project's records make (`statement.py`).

There is deliberately no formatting option. How a value is written is decided once, at emit
time, by the script that computed it, and every place that quotes the value gets the same
string. An author who genuinely needs a coarser form in the abstract emits a second key for
it, which makes the second rounding a visible decision rather than an accident.
"""

from __future__ import annotations

import re
from bisect import bisect_right
from dataclasses import dataclass

from manuscript_guard.text.masking import blank_comments
from manuscript_guard.text.once import read_once

VALUE_NAMESPACES = ("results", "lit")
#: What prints a statement the build writes from the project's records: a value to what binds and
#: prints one, and neither a number of the paper's nor a word of a communication's.
STATEMENT_NAMESPACE = "statement"
BLOCK_NAMESPACES = ("table", "figure")
#: An anchor prints nothing. It says which step of the analysis the text before it describes,
#: back to the anchor before it or the start of its paragraph (`gates/methods.py`).
ANCHOR_NAMESPACE = "method"
#: A pointer the build numbers: `ref` prints "Table 2", `num` the number alone, "2", for a
#: list the author writes ("Tables {{num.table.a}} and {{num.table.b}}"). The key is the
#: kind, then the display's own key.
REF_NAMESPACES = ("ref", "num")
NAMESPACES = (VALUE_NAMESPACES + (STATEMENT_NAMESPACE,) + BLOCK_NAMESPACES
              + (ANCHOR_NAMESPACE,) + REF_NAMESPACES)  # fmt: skip
#: What prints text into its paragraph, a number or a pointer, rather than a block.
INLINE_NAMESPACES = VALUE_NAMESPACES + (STATEMENT_NAMESPACE,) + REF_NAMESPACES

PLACEHOLDER = re.compile(
    r"\{\{\s*(?P<ns>[a-z]+)\.(?P<key>[a-z][a-z0-9_]*(?:\.[a-z0-9_]+)*)\s*\}\}"
)
#: An anchor as the renderer reads one, spaced or not. The build prints it as nothing, so a
#: reader of sentences has to see nothing there either: read as words, it made a cited
#: sentence no longer the one its passage was recorded for, and one after a full stop joined
#: two sentences into one (found linking a real paper's Methods to its code).
ANCHOR = re.compile(
    r"\{\{\s*" + ANCHOR_NAMESPACE + r"\.[a-z][a-z0-9_]*(?:\.[a-z0-9_]+)*\s*\}\}"
)


def without_anchors(text: str) -> str:
    """`text` as it prints: each anchor gone, as the build takes it out, and nothing else
    changed. The spaces either side of one are left for the reader to fold, as pandoc folds
    them in print."""
    return ANCHOR.sub("", text) if "{{" in text else text
# Anything with the shape of a placeholder. Used to catch typos that the strict pattern
# would otherwise skip in silence, which is the worst possible outcome for a binding.
#
# The closing brace is optional because a missing one is the typo most worth catching:
# `{{results.ror.point}` required `}}` to be recognised at all, so it was neither a binding
# nor "malformed" — it travelled all the way into the built document as literal text, in
# the place where a number was supposed to be. A stray `{{` on its own line is left alone;
# this needs the namespace-and-key shape before it will call anything a placeholder.
#
# The last alternative takes no closing brace at all. A binding cut in half by a bad merge -
# `{{lit.agency.withdrawnWhether the signal extends` - has none on its line, so the first
# alternative never matched it and `check` passed a paragraph that `build` then printed.
LOOSE = re.compile(
    r"\{\{\s*[a-z]+\.[^}\n]*\}{1,2}|\{\{[^}\n]*\}\}|\{\{\s*[a-z]+\.[A-Za-z0-9_.]+"
)


@dataclass(frozen=True)
class Placeholder:
    namespace: str
    key: str
    raw: str
    start: int
    end: int
    line: int
    col: int

    @property
    def ref(self) -> str:
        return f"{self.namespace}.{self.key}"

    @property
    def is_value(self) -> bool:
        return self.namespace in VALUE_NAMESPACES or self.namespace == STATEMENT_NAMESPACE

    @property
    def is_anchor(self) -> bool:
        return self.namespace == ANCHOR_NAMESPACE

    @property
    def is_ref(self) -> bool:
        return self.namespace in REF_NAMESPACES


@read_once
def _without_comments(text: str) -> str:
    """The same text with HTML comments blanked, offsets and line breaks intact.

    Pandoc deletes an HTML comment, so a binding inside one is never rendered and never
    substituted — and requiring it to resolve made an ordinary editing habit fail the gate.
    Commenting out a draft paragraph and then removing the key it quoted reported
    `unresolved-binding` against text that reaches no document. The project's own `init`
    scaffold hit this on its first run: its guidance names `{{results.some_key}}` to explain
    the syntax, and the explanation failed the check it was explaining.

    Blanked rather than removed so every offset, line and column still refers to the file
    the author is looking at. Only what pandoc drops is blanked: `` `<!--` `` is code, and
    so is a `<!--` in a listing, and a binding after either is printed like any other. A
    comment opened in the front matter ends with it, as pandoc reads it: run on to the next
    comment in the body, it took every binding between out of G2, and a reversed interval
    passed.
    """
    if "<!--" not in text:
        return text
    return blank_comments(text)


@read_once
def parse(text: str) -> tuple[list[Placeholder], list[tuple[str, int, int]]]:
    """Return well-formed placeholders and the malformed ones, with positions.

    A line is looked up among the starts of the lines, by bisection, and the column is
    counted from the start found. Each binding had its line breaks counted from the top of
    the file: 5,000 bindings took 0.35 seconds and 40,000 took 18.5, on every `check`.
    """
    good: list[Placeholder] = []
    spans: set[tuple[int, int]] = set()
    text = _without_comments(text)
    # A line ends at a line feed and nowhere else: a form feed or a carriage return alone,
    # where `str.splitlines` starts another line, is a character of its line.
    starts = [0, *(found.end() for found in re.finditer("\n", text))]
    for match in PLACEHOLDER.finditer(text):
        namespace = match.group("ns")
        if namespace not in NAMESPACES:
            continue
        line = bisect_right(starts, match.start())
        good.append(
            Placeholder(
                namespace=namespace,
                key=match.group("key"),
                raw=match.group(0),
                start=match.start(),
                end=match.end(),
                line=line,
                col=match.start() - starts[line - 1] + 1,
            )
        )
        spans.add((match.start(), match.end()))

    malformed = [
        (m.group(0), m.start(), bisect_right(starts, m.start()))
        for m in LOOSE.finditer(text)
        if (m.start(), m.end()) not in spans
    ]
    return good, malformed


def substitute(text: str, rendered: dict[str, str]) -> str:
    """Replace every placeholder whose ref is in `rendered`, and every anchor with nothing.
    Others are left untouched.

    Substitution walks backwards so that earlier offsets stay valid.
    """
    placeholders, _ = parse(text)
    out = text
    for placeholder in sorted(placeholders, key=lambda p: p.start, reverse=True):
        if placeholder.is_anchor:
            out = out[: placeholder.start] + out[placeholder.end :]
        elif placeholder.ref in rendered:
            out = out[: placeholder.start] + rendered[placeholder.ref] + out[placeholder.end :]
    return out
