"""Reading the YAML files the package ships: its word lists, rules and tables under `data/`.

PyYAML parses in Python unless it was built with libyaml, whose parser is written in C. The
21 YAML files under `data/` took 1.39 s of CPU to parse with PyYAML's own loader and 0.09 s
with libyaml's, and a `check` of a typical paper parsed a dozen of them, about a second of
its fourteen.

A file an author writes (paper.yaml, the records, a sidecar) is read with PyYAML's own
loader as before: what its readers say of a mistake in one was written against that
loader's errors. So is `data/evidence_hierarchies.yaml`, whose reader reads a project's own
hierarchy too.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from manuscript_guard.said import Said, ours

if TYPE_CHECKING:
    from importlib.resources.abc import Traversable
    from pathlib import Path

#: The fields of the files under `data/` whose texts a finding says, each a sentence of ours to
#: translate (`said.ours`): `[]` is each of a list, `*` each value of a mapping. They are marked
#: as the file is read, and `tools/finding_patterns.py` lists them with the patterns of the
#: source. What a workspace's own file says in the same words is its author's, and is never read
#: by this loader. `tests/test_our_words.py` shows a finding that says each.
FIELDS: dict[str, tuple[str, ...]] = {
    "ai_writing.yaml": ("artefacts.[].why", "residue.[].why", "to_a_model.[].why",
                        "phrases.[].why", "density.[].why", "structure.[].why"),
    "author_questions.yaml": ("questions.[].ask", "questions.[].why", "questions.[].answered_in"),
    "claim_strength.yaml": ("ladder.[].rung",),
    "figure_bars.yaml": ("python.[].what", "r.[].what"),
    "figure_estimates.yaml": ("python.[].what", "r.[].what", "r.[].settle"),
    "journal_abbreviations.yaml": ("sources.*.name",),
    "models.yaml": ("engines.[].kind",),
    "statistical_methods.yaml": ("methods.[].name",),
    "study_types.yaml": ("every_plan.[].id", "every_plan.[].says", "types.*.label",
                         "types.*.sections.[].id", "types.*.sections.[].says",
                         "types.*.sections.[].source"),
}  # fmt: skip


def shipped_yaml(source: Path | Traversable) -> Any:
    """The YAML file `source`, one the package ships, read with libyaml's safe loader where
    PyYAML has it and with PyYAML's own where it has not. Both give equal objects for every
    file the package ships (`tests/test_shipped_yaml.py`). A text of `FIELDS` is a sentence to
    translate, and is equal to the plain one."""
    import yaml

    loader = getattr(yaml, "CSafeLoader", yaml.SafeLoader)
    read = yaml.load(source.read_text(encoding="utf-8"), Loader=loader)
    for field in FIELDS.get(source.name, ()):
        read = marked(read, field)
    return read


def marked(held: Any, field: str) -> Any:
    """`held` with each text at `field` made a sentence of ours, the rest as it was: an entry
    may have no such field."""
    step, _, rest = field.partition(".")
    if not step:
        return ours(held) if isinstance(held, str) else held
    if step == "[]":
        return [marked(one, rest) for one in held or ()]
    if step == "*":
        return {name: marked(one, rest) for name, one in (held or {}).items()}
    return {**held, step: marked(held[step], rest)} if step in held else held


def texts_at(held: Any, field: str) -> list[Said]:
    """The sentences `marked` made of the texts at `field`."""
    step, _, rest = field.partition(".")
    if not step:
        return [held] if isinstance(held, Said) else []
    inner = (held or () if step == "[]" else (held or {}).values() if step == "*"
             else [held[step]] if step in held else [])  # fmt: skip
    return [text for one in inner for text in texts_at(one, rest)]
