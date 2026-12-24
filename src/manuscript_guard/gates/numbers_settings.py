"""G2 on the bindings of `paper.yaml`'s title and short title.

The two may hold a value's binding, `{{results.key}}` or `{{lit.key}}`, which every place
that prints the title resolves (`titles.py`; Drug_Japan D4). Each is held as a binding in the
manuscript is: to a key that exists, and to a display that does not break the line it prints
in. A binding of another kind prints nothing there and is left as written, and so is any
binding in a keyword, so each is reported as a binding that will be printed literally.
"""

from __future__ import annotations

from manuscript_guard import statement
from manuscript_guard.contracts.project import Project
from manuscript_guard.contracts.values import Value
from manuscript_guard.findings import Finding, Report, cut
from manuscript_guard.gates.numbers_said import GATE, _nearest_hint, _statement_hint
from manuscript_guard.keys import MAIN, digest
from manuscript_guard.roundtrip import splits_a_paragraph
from manuscript_guard.said import say
from manuscript_guard.text.placeholders import parse
from manuscript_guard.titles import BOUND_SETTINGS

#: What a setting that takes a binding takes.
_TAKES = say(
    "a title takes a value's binding, {{{{results.key}}}} or {{{{lit.key}}}}, and nothing else"
)


def setting_bindings(project: Project, namespace: dict[str, Value]) -> tuple[Report, set[str]]:
    """The findings on the bindings of the settings the build prints, and the refs of the
    values they quote, which count as quoted as the manuscript's do."""
    report, quoted = Report(), set()
    for key in (*BOUND_SETTINGS, "keywords"):
        raw = project.paper.get(key)
        for value in raw if isinstance(raw, list) else [raw] if raw else []:
            text = str(value)
            if "{{" not in text:
                continue
            found, refs = _judged(project, key, text, namespace)
            report = report.with_findings(*found)
            quoted |= refs
    return report, quoted


def _judged(
    project: Project, key: str, text: str, namespace: dict[str, Value]
) -> tuple[list[Finding], set[str]]:
    placeholders, malformed = parse(text)
    path = project.root / "paper.yaml"
    sentence = digest(MAIN, f"{key}: {text}")
    takes = key in BOUND_SETTINGS
    found: list[Finding] = []
    refs: set[str] = set()

    def finding(code: str, message: str, hint: str, subject: str, at: int) -> Finding:
        return Finding(gate=GATE, code=code, message=message, path=path, context=cut(text, 160),
                       hint=hint, subject=subject, at=at, sentence=sentence)  # fmt: skip

    for raw, offset, _line in malformed:
        found.append(finding(
            "malformed-placeholder",
            say(
                "{raw} in paper.yaml `{key}` is not a valid binding and will be printed literally",
                raw=raw,
                key=key,
            ),
            say("the form is {{{{results.key}}}} or {{{{lit.key}}}}; {takes}", takes=_TAKES),
            raw, offset,
        ))  # fmt: skip
    for one in placeholders:
        if not (takes and one.is_value):
            found.append(finding(
                "malformed-placeholder",
                say("{raw} in paper.yaml `{key}` will be printed literally", raw=one.raw, key=key),
                _TAKES if takes else "a keyword takes no binding: write the word itself",
                one.ref, one.start,
            ))  # fmt: skip
            continue
        refs.add(one.ref)
        value = namespace.get(one.ref)
        if value is None:
            found.append(finding(
                "unresolved-binding",
                say(
                    "{raw} in paper.yaml `{key}` refers to a key that does not exist",
                    raw=one.raw,
                    key=key,
                ),
                _statement_hint(project, one.key) if one.namespace == statement.NAMESPACE
                else _nearest_hint(one.ref, namespace),
                one.ref, one.start,
            ))  # fmt: skip
        elif "\n" in value.display or "\r" in value.display or splits_a_paragraph(value.display):
            found.append(finding(
                "value-splits-paragraph",
                say(
                    "{raw} in paper.yaml `{key}` prints what cannot stand in a title, {display}",
                    raw=one.raw,
                    key=key,
                    display=repr(cut(value.display, 60)),
                ),
                "a title is one line of text; bind only a number or a short label in it",
                one.ref, one.start,
            ))  # fmt: skip
    return found, refs
