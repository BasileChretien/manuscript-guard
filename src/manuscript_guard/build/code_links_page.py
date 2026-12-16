"""`build/code-links.html`: each value, table and figure the build placed, by the script and
commit that made it.

One file, with no script of any kind and nothing fetched, so it opens from the disk and can be
sent as it is. It says, for each item, where it is bound (the source file and the line), the
script that made it, linked at the commit its link names, the first nine characters of that
commit, linked to the commit, whether anything in the tree differed from the commit when the
script ran, and the inputs its results file names, by path: an input marked restricted or
synthetic says so, and none is linked. Where an item has no link the page says why.

Its bytes depend on what the build read and nothing else: the sources, the results files and
the records of drawing, origin's address and its branches, HEAD and the files at each commit.
No time, no path of the machine.
"""

from __future__ import annotations

from html import escape
from pathlib import Path, PurePosixPath

from manuscript_guard.build.code_links import CodeLinks, Item, Link

#: Where the page is written, in the build folder.
NAME = "code-links.html"

_CSS = """body{font-family:system-ui,sans-serif;max-width:72rem;margin:2rem auto;padding:0 1rem;
line-height:1.45;color:#1b1b1b;background:#fff}
h1{font-size:1.5rem}h2{font-size:1.15rem;margin-top:2rem}
table{border-collapse:collapse;width:100%;font-size:.92rem}
th,td{border-bottom:1px solid #d4d4d4;padding:.35rem .5rem;text-align:left;vertical-align:top}
th{background:#f2f2f2}code{font-size:.9em}.none{color:#7a2e0e}.note{color:#444}
@media (prefers-color-scheme:dark){body{color:#e6e6e6;background:#151515}
th{background:#262626}th,td{border-color:#3a3a3a}.none{color:#f0a37c}.note{color:#bbb}
a{color:#8ab4f8}}"""

_KINDS = {"value": "Value", "table": "Table", "figure": "Figure"}


def page(links: CodeLinks, title: str | None) -> str:
    """The page, as text with LF line endings."""
    heading = "Code behind each number, table and figure"
    named = f": {escape(title)}" if title else ""
    ordered = links.items if links.in_order else _in_printed_order(links.items)
    main = [item for item in ordered if not item.supplementary]
    supplement = [item for item in ordered if item.supplementary]
    origin = links.linker.repository
    where = (f'<a href="{escape(origin.address)}">{escape(origin.address)}</a>'
             if origin is not None else escape(links.linker.none or ""))  # fmt: skip
    lines = [
        "<!DOCTYPE html>", '<html lang="en">', "<head>", '<meta charset="utf-8">',
        '<meta name="viewport" content="width=device-width, initial-scale=1">',
        f"<title>{heading}{named}</title>", f"<style>\n{_CSS}\n</style>", "</head>", "<body>",
        f"<h1>{heading}{named}</h1>",
        f'<p class="note">Repository: {where}. {links.linked()} of {len(links.items)} items '
        "are linked to their script at a commit that holds it as it ran and is on a branch "
        "of origin. A link shows the code that made the item; it does not show that the "
        "code is right.</p>",
        *_section("Main text", main), *_section("Supplementary material", supplement),
        '<p class="note">Written by <code>manuscript-guard build</code> with '
        "<code>code_links: true</code>.</p>", "</body>", "</html>",
    ]  # fmt: skip
    return "\n".join(line for line in lines if line) + "\n"


def _in_printed_order(items: list[Item]) -> list[Item]:
    """The items as the documents print them: the files in the order the build prints them,
    `main.md` first in the main text (`printed_order`), and within a file backwards, since the
    build places a file's bindings from its end. The files came in the order of their paths,
    which put `01_intro.md` before `main.md` (round 1 of #1116)."""
    from manuscript_guard.gates.numbers import printed_order

    at = {id(item): index for index, item in enumerate(items)}
    ordered: list[Item] = []
    for supplementary in (False, True):
        part = [item for item in items if item.supplementary is supplementary]
        files = printed_order(sorted({PurePosixPath(item.file) for item in part}),
                              supplementary=supplementary)  # fmt: skip
        rank = {path: index for index, path in enumerate(files)}
        ordered += sorted(part, key=lambda item: (rank[PurePosixPath(item.file)], -at[id(item)]))
    return ordered


def _section(heading: str, items: list[Item]) -> list[str]:
    if not items:
        return []
    rows = [_row(item) for item in items]
    return [f"<h2>{heading}</h2>", "<table>",
            "<thead><tr><th>Item</th><th>Where</th><th>Script</th><th>Commit</th>"
            "<th>Tree</th><th>Inputs</th></tr></thead>", "<tbody>", *rows, "</tbody>",
            "</table>"]  # fmt: skip


def _row(item: Item) -> str:
    kind = _KINDS.get(item.kind, item.kind)
    cells = [f"{kind} <code>{escape(item.key)}</code>",
             f"<code>{escape(item.file)}:{item.line}</code>", _script(item), _commit(item),
             _tree(item.dirty), _inputs(item)]  # fmt: skip
    return "<tr>" + "".join(f"<td>{cell}</td>" for cell in cells) + "</tr>"


def _script(item: Item) -> str:
    if item.script is None:
        return '<span class="none">none recorded</span>'
    name = f"<code>{escape(item.script)}</code>"
    declared = " (declared: taken in by <code>harvest</code>)" if item.harvested else ""
    if isinstance(item.link, Link):
        return f'<a href="{escape(item.link.url)}">{name}</a>{declared}'
    return f"{name}{declared}"


def _commit(item: Item) -> str:
    if isinstance(item.link, Link):
        return (f'<a href="{escape(item.link.commit_url)}"><code>{escape(item.link.sha[:9])}'
                "</code></a>")  # fmt: skip
    return f'<span class="none">no link: {escape(item.link)}</span>'


def _tree(dirty: bool | None) -> str:
    if dirty is None:
        return "not recorded"
    return "changed files" if dirty else "clean"


def _inputs(item: Item) -> str:
    if item.kind == "figure":
        return "not recorded for a figure"
    if not item.inputs:
        return "none recorded"
    said = []
    for path, restricted, synthetic in item.inputs:
        marks = [word for word, on in (("restricted", restricted), ("synthetic", synthetic))
                 if on]  # fmt: skip
        mark = f" ({', '.join(marks)})" if marks else ""
        said.append(f"<code>{escape(path)}</code>{mark}")
    return "<br>".join(said)


def write(links: CodeLinks, build: Path, title: str | None) -> Path:
    """Write the page into the build folder, and return its path."""
    build.mkdir(parents=True, exist_ok=True)
    target = build / NAME
    target.write_bytes(page(links, title).encode("utf-8"))
    return target
