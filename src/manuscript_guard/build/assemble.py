"""Turning manuscript source into a document pandoc can read.

Three substitutions, all of which resolve to something machine-written, and one removal:

* `{{results.key}}` and `{{lit.key}}` become the value's display string;
* `{{table.key}}` becomes a pipe table built from the emitted table;
* `{{figure.key}}` becomes an image reference to the rendered figure, its description the
  alternative text its `<key>.guard.yaml` gives (`gates/figure_alt.py`);
* `{{ref.table.key}}` and `{{num.table.key}}` become the number the document gives that
  table or figure, as "Table 2" and as "2" (`crossref.py`);
* `{{method.key}}`, an anchor pointing Methods text at a step of the code, prints nothing.

Citations are left exactly as they are. `[@key]` has to survive into pandoc untouched, so
that the Zotero filter can turn it into a live field.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from manuscript_guard.build.code_links import ATTRIBUTE, CodeLinks, code_paragraph
from manuscript_guard.contracts._schema import read_text
from manuscript_guard.contracts.project import Project
from manuscript_guard.contracts.results import Results, Table
from manuscript_guard.contracts.values import Value
from manuscript_guard.findings import WARN, Finding, Report, cut
from manuscript_guard.gates.numbers import (
    abstract_in_header,
    is_supplementary,
    source_files,
    unreadable_header,
)
from manuscript_guard.said import say
from manuscript_guard.text.comments import unclear_comment_lines
from manuscript_guard.text.fences import unclear_fence_lines
from manuscript_guard.text.masking import (
    FRONTMATTER,
    folded,
    front_matter_abstract,
    front_matter_end,
    front_matter_problem,
    front_matter_said,
    front_matter_title,
    front_matter_unprinted,
)
from manuscript_guard.text.placeholders import parse
from manuscript_guard.text.sections import rules_opening_blocks

GATE = "BUILD"

# For a Word document, a raster or PDF beats SVG: Word's SVG support is uneven and a
# journal's production system is worse.
FIGURE_PREFERENCE = (".png", ".pdf", ".tif", ".tiff", ".jpg", ".jpeg", ".eps", ".svg")
#: The class of the span a figure with alternative text is placed in; `figure_caption.lua`
#: names it too.
FIGURE_SPAN = "mg-figure"


@dataclass(frozen=True)
class Assembled:
    path: Path
    text: str
    #: The strings the file's front matter holds under `nocite`, read as G7 reads them
    #: (`front_matter_said`). The header is stripped from `text`, and the build writes them
    #: into the header it writes (`document.nocite_lines`).
    nocite: tuple[str, ...] = ()
    #: The file's text as written, where the build made the document of less than the file
    #: holds: a box set apart cut from it as from `text` (`build/apart.py`). None, the file.
    read: str | None = None


def render_table(table: Table, label: str | None = None) -> str:
    """A pandoc pipe table. Column widths are padded only so the source stays readable.

    `label` is the table's pointer, "Table 2", printed before its caption ("Table 2. Reports
    by drug group."), or as the caption of a table that emits none (`caption_label`)."""
    columns = list(table.columns)
    widths = [len(c) for c in columns]
    for row in table.rows:
        for index, cell in enumerate(row):
            widths[index] = max(widths[index], len(cell))

    def line(cells: tuple[str, ...] | list[str]) -> str:
        return "| " + " | ".join(c.ljust(widths[i]) for i, c in enumerate(cells)) + " |"

    rule = []
    for index, alignment in enumerate(table.align):
        dashes = "-" * max(3, widths[index])
        if alignment == "right":
            rule.append(dashes[:-1] + ":")
        elif alignment == "center":
            rule.append(":" + dashes[1:-1] + ":")
        else:
            rule.append(dashes)

    out = [line(columns), "| " + " | ".join(rule) + " |"]
    out.extend(line(row) for row in table.rows)
    caption = table.caption
    if label:
        caption = f"{label}. {caption}" if caption else label
    if caption:
        # The caption is a paragraph, which a heading on the next line does not interrupt:
        # without the blank line after it, the heading the source means was printed inside
        # the caption.
        out += ["", f": {caption}", ""]
    return "\n".join(out)


def find_figure(project: Project, key: str) -> Path | None:
    figures = project.path("figures")
    for suffix in FIGURE_PREFERENCE:
        candidate = figures / f"{key}{suffix}"
        if candidate.exists():
            return candidate
    return None


def strip_front_matter(text: str) -> tuple[str, str]:
    """The body without its YAML header, and the title the header declared.

    `init` scaffolds a `title:` into both `paper.yaml` and `manuscript/main.md`, and only
    the first is used — while the second was never removed from the body. Every document
    this tool has ever built therefore opens with a line of raw YAML rendered as prose, and
    when the two titles differ the paper is uploaded under the wrong one: `submit` writes
    the title page and the manifest from `paper.yaml`, so nothing anywhere reports the
    contradiction. It reproduces in the shipped example, where the two happen to match and
    the stray line reads as a harmless duplicate.

    The block is found by the pattern the gates mask it with, so the build and the gates
    agree on where the front matter ends. The title is the one YAML reads there
    (`front_matter_title`), on one line, and empty where the header declares none.
    """
    found = FRONTMATTER.match(text)
    if not found:
        return text, ""
    declared = front_matter_title(text)
    return text[found.end():].lstrip("\n"), declared[1] if declared else ""


def rule_findings(path: Path, text: str) -> tuple[Finding, ...]:
    """A refusal for each line of dashes below the front matter with a line directly above
    or under it (`sections.rules_opening_blocks`).

    With a line under it, pandoc may read YAML metadata there, merged over the build's
    header with the later value winning: a `title:` in it replaced paper.yaml's on the
    title page. Pandoc prints no heading from that, nor from a table, and under a line it
    reads a heading the gates may not. Refused in the build as well as in `check`, so no
    document is made from a source the gates misread.
    """
    lines = text.split("\n")

    def beside(line: int) -> str:
        # `line` counts from 1: `lines[line - 2]` is the line above the rule, quoted unless
        # it is blank, and `lines[line]` the one under it.
        above = lines[line - 2].strip() if line >= 2 else ""
        under = lines[line].strip() if line < len(lines) else ""
        return cut(above or under, 120)

    return tuple(
        Finding(
            gate=GATE,
            code="rule-opens-a-block",
            message=say(
                "{file}: a line of dashes with a line directly above or under it, which pandoc "
                "may read as a heading's underline, YAML metadata or a table",
                file=path.name,
            ),
            path=path,
            line=line,
            context=beside(line),
            hint="write a heading with `#`, as `## Methods`; put a blank line above and "
            "under a thematic break; move metadata into paper.yaml; a table is emitted and "
            "placed with `{{table.key}}`",
        )
        for line in rules_opening_blocks(text)
    )


def fence_findings(path: Path, text: str) -> tuple[Finding, ...]:
    """A refusal for each line of backticks or tildes below the front matter that is not a
    plain fenced listing's (`fences.unclear_fence_lines`).

    Pandoc may read such a line as text, as inline code running on to a later fence, or
    as a listing the gates do not see, and the gates then read prose as code or code as
    prose. An R Markdown chunk header is the common one: pandoc opens no listing on it.
    """
    lines = text.split("\n")
    return tuple(
        Finding(
            gate=GATE,
            code="unclear-fence",
            message=say(
                "{file}: a line of backticks or tildes that is not a plain fenced listing, which "
                "pandoc may read as text, inline code or a listing the gates do not see",
                file=path.name,
            ),
            path=path,
            line=line,
            context=cut(lines[line - 1].strip(), 120),
            hint="open a listing at the margin, under a blank line, outside any comment or "
            "raw block, with at most a language word or `{.class}` attributes after the "
            "fence on the same line, and close it; move a listing out of a list item, "
            "whose indentation pandoc takes off before it looks for the closer; to comment "
            "a listing out, put the comment's `-->` on a line of its own after the closer; "
            "knit R Markdown first, since pandoc prints a `{r ...}` chunk as text",
        )
        for line in unclear_fence_lines(text, front_matter_end(text))
    )


def comment_findings(path: Path, text: str) -> tuple[Finding, ...]:
    """A refusal for each comment the gates mask that opens in a list item, a quotation, a
    definition, a footnote or a line block, and that reading the item alone does not find
    (`comments.unclear_comment_lines`). Pandoc reads the item on its own, and prints the
    comment there, or the part of it the gates hid."""
    lines = text.split("\n")
    return tuple(
        Finding(
            gate=GATE,
            code="unclear-comment",
            message=say(
                "{file}: an HTML comment opened in a list item, a quotation, a definition, a "
                "footnote or a line block that the gates read past the item, or across items; "
                "pandoc may print it as text",
                file=path.name,
            ),
            path=path,
            line=line,
            context=cut(lines[line - 1].strip(), 120),
            hint="put the `<!--` at the margin under a blank line, outside the list, "
            "quotation or definition, or close the comment on the item's own lines, before "
            "a blank line or a marker short of the item's text; a backtick left unpaired in "
            "an item above can pair with one before the `<!--`",
        )
        for line in unclear_comment_lines(text)
    )


def refused_shapes(path: Path, text: str) -> tuple[Finding, ...]:
    """Every shape the build refuses in a source file: `rule_findings`, `fence_findings`
    and `comment_findings`."""
    return (
        *rule_findings(path, text),
        *fence_findings(path, text),
        *comment_findings(path, text),
    )


def title_findings(project: Project, path: Path, text: str) -> tuple[Finding, ...]:
    """A warning where the title a source file's own header declares is not paper.yaml's.

    The document and the submission pack take paper.yaml's, so nothing wrong is printed, and
    the header goes on saying what the paper was called before. A warning, since the title
    printed is the one meant. The header's title is the one YAML reads in `text`
    (`front_matter_title`), and the two are set side by side with the white space of each
    folded: a title is wrapped in one file and not in the other, and a folded block ends
    with a line break that YAML keeps.

    A supplementary file is told something else. A title of its own is an ordinary thing
    to type there and is not meant to be the paper's, so making the two agree is advice
    nobody should take; what the author needs to hear is that the title is printed nowhere.
    """
    supplementary = is_supplementary(project.path("manuscript"), path)
    unprinted = _unprinted(path, text, supplementary=supplementary)
    found = front_matter_title(text)
    if found is None:
        return unprinted
    line, declared = found
    # As written or as printed: a title in paper.yaml may hold bindings (Drug_Japan D4).
    from manuscript_guard.titles import printed_setting

    written = str(project.paper.get("title", ""))
    if declared in (folded(written), folded(printed_setting(project, "title"))):
        return unprinted
    if supplementary:
        hint = (
            "nothing prints this title: the supplement's is made from paper.yaml's; "
            "delete the title from its header"
        )
    else:
        hint = (
            "paper.yaml is the one the document and the submission pack use; "
            "delete the title from the manuscript or make them agree"
        )
    return (
        Finding(
            gate=GATE,
            code="two-titles",
            severity=WARN,
            message=say("{file} declares a different title from paper.yaml", file=path.name),
            path=path,
            line=line,
            context=cut(declared, 120),
            hint=hint,
        ),
        *unprinted,
    )


#: What to do with a key of a file's header the build does not print. The build writes
#: the document's header from paper.yaml, which prints `keywords` and `short_title`
#: (`build/document.py`): words moved into the text as well would be printed twice
#: (round 1 of #1032). Each sentence is written whole, for a translation: the four open alike.
_UNPRINTED_ELSEWHERE = (
    "the build writes the document's header from paper.yaml and leaves this block out: "
    "paper.yaml has no key for these words, so move them into the text where the journal asks "
    "for them, or delete the key"
)
_SHORT_TITLE = (
    "the build writes the document's header from paper.yaml and leaves this block out: the "
    "short title it prints is paper.yaml's `short_title`, so put the words there and delete the "
    "key"
)
_UNPRINTED_HINTS = {
    "keywords": "the build writes the document's header from paper.yaml and leaves this block "
    "out: the keywords it prints are paper.yaml's `keywords`, so put them there and delete the "
    "key",
    "short_title": _SHORT_TITLE,
    "running_title": _SHORT_TITLE,
}
#: The same keys in a supplementary file. The short title and the keywords belong to
#: the paper, and a supplementary document is given neither (`build/document.py`):
#: put in paper.yaml they would be printed in the paper and never here (round 2 of
#: #1032).
_UNPRINTED_IN_SUPPLEMENT = (
    "the build writes the document's header from paper.yaml and leaves this block out: a "
    "supplement prints no keywords and no short title, and paper.yaml's are the paper's, so "
    "move the words into the supplement's text if they are wanted there, or delete the key"
)


def _unprinted_hint(key: str, *, supplementary: bool) -> str:
    """What to do with the key of a file's header that the build does not print."""
    if key not in _UNPRINTED_HINTS:
        return _UNPRINTED_ELSEWHERE
    return _UNPRINTED_IN_SUPPLEMENT if supplementary else _UNPRINTED_HINTS[key]


def _unprinted(path: Path, text: str, *, supplementary: bool) -> tuple[Finding, ...]:
    """A warning for each key of a file's header that pandoc could print and the build
    prints from nowhere (`front_matter_unprinted`): a subtitle or keywords typed there were
    dropped from the document without a word. The hint of a key paper.yaml prints is
    another one in a `supplementary` file, whose document is given no such line."""
    return tuple(
        Finding(
            gate=GATE,
            code="front-matter-unprinted",
            severity=WARN,
            message=say(
                "{file} has `{key}` in its front matter, which the build does not print",
                file=path.name,
                key=key,
            ),
            path=path,
            line=line,
            hint=_unprinted_hint(key, supplementary=supplementary),
        )
        for line, key in front_matter_unprinted(text)
    )


def check_shapes(project: Project) -> Report:
    """What assembling would find in each source file without the results: `refused_shapes`,
    so `check` refuses what the build would, and `title_findings`, so it warns of what the
    build warns of."""
    report = Report()
    for path in source_files(project.path("manuscript")):
        text = read_text(path)
        report = report.with_findings(
            *refused_shapes(path, text), *title_findings(project, path, text)
        )
    return report


def assemble(
    project: Project, namespace: dict[str, Value], results: Results, *, mark: bool = False,
    links: CodeLinks | None = None,
) -> tuple[list[Assembled], Report]:
    """Substitute every binding in every source file. Nothing is written to disk here.

    `mark` wraps each binding and citation in a bookmark of its own, for the build `import`
    compares with and for nothing else; see `roundtrip.tag`.

    `links`, where `code_links` is on, is given each table, figure and value as it is placed:
    a table it links is followed by a paragraph holding the link, and a figure's image
    carries the address for `figure_caption.lua` to place (`build/code_links.py`).
    """
    from manuscript_guard.crossref import Refused
    from manuscript_guard.gates.pointers import caption_label, display_numbers

    report = Report()
    out: list[Assembled] = []
    # Counted once, over every file: Table 2 is the main text's second, whichever file
    # places it.
    numbers = display_numbers(project)

    for path in source_files(project.path("manuscript")):
        # Tagged before substitution, so each identifier names a *source* paragraph. They
        # become invisible Word bookmarks, and they are how a paragraph a co-author moved is
        # recognised when the document comes back.
        from manuscript_guard.roundtrip import tag

        relative = path.relative_to(project.path("manuscript")).as_posix()
        source = read_text(path)
        report = report.with_findings(*refused_shapes(path, source))
        # Built anyway, the header printed as text: the identifier in front of it hid it
        # from pandoc, which would have refused the file. `--skip-checks` does not reach this.
        problem = front_matter_problem(source)
        if problem is not None:
            report = report.with_findings(unreadable_header(path, *problem, GATE))
        # Stripped below and printed nowhere else, so refused; `--skip-checks` does not
        # reach this either.
        abstract = front_matter_abstract(source)
        if abstract is not None:
            report = report.with_findings(abstract_in_header(path, *abstract, GATE))
        report = report.with_findings(*title_findings(project, path, source))
        raw, _declared = strip_front_matter(source)
        # The lines the front matter took, so that a binding's line is the file's.
        offset = source[: len(source) - len(raw)].count("\n")
        supplementary = is_supplementary(project.path("manuscript"), path)
        text = tag(raw, relative, mark=mark)
        placeholders, _ = parse(text)
        rendered = text

        for placeholder in sorted(placeholders, key=lambda p: p.start, reverse=True):
            replacement: str | None = None

            if placeholder.is_value:
                value = namespace.get(placeholder.ref)
                if value is not None:
                    replacement = value.display
                    if links is not None and placeholder.namespace == "results":
                        links.value(placeholder.key, relative, placeholder.line + offset,
                                    supplementary)  # fmt: skip
            elif placeholder.is_anchor:
                replacement = ""
            elif placeholder.is_ref:
                display = numbers.display(placeholder)
                if isinstance(display, Refused):
                    # Refused in the build as in `check`: the pointer would print as the
                    # binding's own text.
                    report = report.with_findings(
                        Finding(
                            gate=GATE,
                            code=display.code,
                            message=display.message,
                            path=path,
                            line=placeholder.line,
                            hint=display.hint,
                        )
                    )
                    continue
                replacement = numbers.printed(placeholder)
            elif placeholder.namespace == "table":
                table = results.tables.get(placeholder.key)
                if table is None:
                    report = report.with_findings(
                        Finding(
                            gate=GATE,
                            code="table-missing",
                            message=say(
                                "{binding} refers to a table nothing emits", binding=placeholder.raw
                            ),
                            path=path,
                            line=placeholder.line,
                            hint="emit it from the analysis with em.table(...)",
                        )
                    )
                    continue
                label = caption_label(numbers, placeholder.key, table.caption)
                replacement = render_table(table, label)
                if links is not None:
                    link = links.table(placeholder.key, relative, placeholder.line + offset,
                                       supplementary)  # fmt: skip
                    if link is not None:
                        replacement += code_paragraph(link)
            elif placeholder.namespace == "figure":
                figure = find_figure(project, placeholder.key)
                if figure is None:
                    report = report.with_findings(
                        Finding(
                            gate=GATE,
                            code="figure-missing",
                            message=say(
                                "{binding} refers to a figure that is not rendered",
                                binding=placeholder.raw,
                            ),
                            path=path,
                            line=placeholder.line,
                            hint=say(
                                "run the script that produces figures/{figure}",
                                figure=placeholder.key,
                            ),
                        )
                    )
                    continue
                # Relative to the project root, which pandoc runs from. It was absolute, and
                # pandoc records an image's path as the picture's description - so every
                # document sent to a co-author carried the builder's home directory.
                from manuscript_guard.build.document import relative_to_root
                from manuscript_guard.gates.figure_alt import alt_markdown

                image = relative_to_root(project, figure)
                alt = alt_markdown(project, placeholder.key, namespace)
                link = None if links is None else links.figure(
                    placeholder.key, figure, relative, placeholder.line + offset, supplementary)
                # The address of the script that drew it, for `figure_caption.lua` to place
                # after the caption: on the image, which every figure has, since only one
                # with alternative text is placed in a span.
                code = "" if link is None else f'{{{ATTRIBUTE}="{link.url}"}}'
                # Pandoc writes an image's description as its alternative text in Word, and
                # makes an image alone in its paragraph a figure whose caption is that
                # description. In a span it is not alone, and no caption is printed; the
                # class is how `figure_caption.lua` still knows the paragraph for a figure.
                replacement = (
                    f"[![{alt}]({image}){code}]{{.{FIGURE_SPAN}}}" if alt
                    else f"![]({image}){code}"
                )

            if replacement is not None:
                rendered = (
                    rendered[: placeholder.start] + replacement + rendered[placeholder.end :]
                )

        out.append(
            Assembled(path=path, text=rendered, nocite=front_matter_said(source, "nocite"))
        )

    return out, report.with_counts(assembled_files=len(out))
