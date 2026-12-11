"""Whether Quarto renders a document with knitr, and so runs R, as Quarto itself decides it.

Quarto reads the document's front matter first. A key named for one of its engines
(`knitr:`, `jupyter:`, `markdown:`) whose value is not empty, or `engine:` at the top or
under `execute:`, binds the document to that engine, the engines taken in Quarto's order,
knitr first. Failing that, the first chunk whose language an engine claims binds it: knitr
claims R and nothing else, Jupyter claims Julia. A document with neither goes to Jupyter
where it has a chunk in another language and to the markdown engine where it has none, and
neither runs R. Inline code, `` `r x` `` or `` `{r} x` ``, binds nothing.

Taken from quarto-cli: `markdownExecutionEngine` in src/execute/engine.ts,
`partitionYamlFrontMatter` in src/core/yaml.ts, `languagesWithClasses` in
src/core/pandoc/pandoc-partition.ts and `metadataAsFormat` in src/config/metadata.ts.
"""

from __future__ import annotations

import math
import re

import yaml

#: Quarto's own engines, in the order it asks the front matter about them.
ENGINES = ("knitr", "jupyter", "markdown")
KNITR = "knitr"
#: The engine that claims a chunk's language; a language none claims binds nothing.
CLAIMS = {"r": "knitr", "julia": "jupyter"}
#: A chunk to run and its language, as Quarto finds them: "```{r}", "``` {r, echo=FALSE}",
#: "> ```{python}". A chunk written as `{.r}` or `{{r}}` is shown, not run.
CHUNK = re.compile(r"^[\t >]*`{3,}\s*\{([a-zA-Z][a-zA-Z0-9_.]*)([^}]*)?\}\s*$", re.MULTILINE)
BEGIN = re.compile(r"---[ \t]*")
END = re.compile(r"(?:---|\.\.\.)[ \t]*")


def runs_r(text: str) -> bool:
    """Whether Quarto renders `text`, a .qmd document, with knitr."""
    named = _named(front_matter(text))
    if named is not None:
        return named == KNITR
    for match in CHUNK.finditer(text):
        claimed = CLAIMS.get(match.group(1).lower())
        if claimed is not None:
            return claimed == KNITR
    return False


def front_matter(text: str) -> dict:
    """The mapping of `text`'s front matter: a block that opens on its first line that is not
    blank, with no blank line next, and closes on `---` or `...`. Empty where there is none, or
    where it is not a mapping or not YAML, which Quarto refuses."""
    lines = re.split(r"\r?\n", re.sub(r"^[\s\ufeff]+", "", text))
    if len(lines) < 3 or not BEGIN.fullmatch(lines[0]):
        return {}
    if not lines[1].strip() or END.fullmatch(lines[1]):
        return {}
    end = next((at for at in range(1, len(lines)) if END.fullmatch(lines[at])), None)
    if end is None:
        return {}
    try:
        read = yaml.safe_load("\n".join(line.rstrip() for line in lines[1:end]))
    except yaml.YAMLError:
        return {}
    return read if isinstance(read, dict) else {}


def _named(front: dict) -> str | None:
    """The engine `front` binds the document to, or None. `engine:` is read where Quarto reads
    it, at the top or under `execute:`, the later of the two winning."""
    declared = None
    for key, value in front.items():
        if key == "engine":
            declared = value
        elif key == "execute" and isinstance(value, dict) and "engine" in value:
            declared = value["engine"]
    for engine in ENGINES:
        if _truthy(front.get(engine)) or declared == engine:
            return engine
    return None


def _truthy(value: object) -> bool:
    """As JavaScript, Quarto's language, has it: an empty mapping or list is true."""
    if isinstance(value, (dict, list)):
        return True
    if isinstance(value, float) and math.isnan(value):
        return False
    return bool(value)
