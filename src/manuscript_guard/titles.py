"""The paper's title and short title as they print.

`paper.yaml`'s `title` and `short_title` may hold the bindings a sentence of the manuscript
holds, `{{results.key}}` and `{{lit.key}}`, so that a study period in the title is the one the
analysis emitted: "Drug use in Japan, {{results.first_year}}-{{results.last_year}}". Without
them a year range typed in the title was a number no source backs, which G2 reported and the
author could only exempt, with nothing tying it to the data (Drug_Japan D4).

G2 reads the bindings as it reads the manuscript's (`gates/numbers.py`), and every place that
prints the title takes it from here, each binding its display: the built documents, the title
page and the rest of the submission pack, the co-author's page, the deposits. A binding of
another kind, a table, a figure, a pointer or an anchor, prints nothing in a title, and is
left as written, which G2 reports.
"""

from __future__ import annotations

from typing import Any

from manuscript_guard.text.placeholders import parse

#: What in `paper.yaml` may hold a binding. A keyword is a word a database indexes, and holds
#: none.
BOUND_SETTINGS = ("title", "short_title")


def printed_setting(project: Any, key: str = "title", namespace: dict | None = None) -> str:
    """`paper.yaml`'s `key` as it prints: each value binding its display, anything else as
    written. Empty where the setting is not given.

    The values are loaded only where the setting holds a binding and `namespace` is not given,
    so a title with none costs nothing. A binding to a key that does not exist is left as
    written, as the build leaves one in the text; `check` fails it first."""
    raw = project.paper.get(key)
    if raw is None:
        return ""
    return printed(str(raw), project, namespace)


def printed(text: str, project: Any, namespace: dict | None = None) -> str:
    """`text`, a setting of `project`'s `paper.yaml`, with each value binding its display."""
    if "{{" not in text:
        return text
    placeholders, _ = parse(text)
    values = [one for one in placeholders if one.is_value]
    if not values:
        return text
    if namespace is None:
        from manuscript_guard.contracts import load_namespace

        namespace = load_namespace(project)[0]
    out = text
    for placeholder in sorted(values, key=lambda one: one.start, reverse=True):
        value = namespace.get(placeholder.ref)
        if value is not None:
            out = out[: placeholder.start] + str(value.display) + out[placeholder.end :]
    return out
