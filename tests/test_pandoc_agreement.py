"""What the toolkit thinks the document is, against what pandoc actually makes of it.

Two of the worst holes so far were disagreements with the renderer, not bugs in isolation:

* a `# Methods` comment inside a fenced listing became a heading, popped the real one, and
  let a fabricated `p < 0.001` in the Results pass as the pre-specified alpha;
* a setext heading underlined with two dashes was invisible, because the toolkit demanded
  three and pandoc accepts one — so Results content inherited the enclosing Methods chain.

Both were found by a person comparing the code against the CommonMark spec. Neither could
have been caught by a unit test of the regex, because the regex was self-consistent; what it
disagreed with was pandoc. So this asks pandoc directly, for every structural construct
worth arguing about, and fails when the two views differ.

A third came from asking pandoc: a `## Methods` line directly under a line of Results prose.
Pandoc does not let a heading interrupt a paragraph and printed it as text. The toolkit took
it for a heading, and the `p < 0.001` below it passed as the alpha chosen in advance.

The point is not that pandoc is a specification. It is that pandoc is *the thing that builds
the document the reader receives*, so where the toolkit and pandoc disagree about what is a
heading or what is code, the toolkit is wrong by definition.
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

from manuscript_guard.text.fences import fenced_spans, unclear_fence_lines
from manuscript_guard.text.masking import FRONTMATTER
from manuscript_guard.text.sections import headings

PANDOC = shutil.which("pandoc")
pytestmark = pytest.mark.skipif(PANDOC is None, reason="pandoc is not installed")

FENCE = "`" * 3


def _inline_text(nodes) -> str:
    out = []
    for node in nodes:
        if not isinstance(node, dict):
            continue
        if node.get("t") == "Str":
            out.append(node["c"])
        elif node.get("t") == "Space":
            out.append(" ")
        elif isinstance(node.get("c"), list):
            out.append(_inline_text(node["c"]))
    return "".join(out)


# Containers whose contents are quoted or set apart rather than being this document's own
# structure. See `test_a_quoted_heading_is_deliberately_not_a_section`.
NESTED = {"BlockQuote", "Note", "Figure"}


def _collect(node, out: list) -> None:
    if isinstance(node, dict):
        if node.get("t") in NESTED:
            return
        if node.get("t") == "Header":
            out.append(_inline_text(node["c"][2]).strip())
        for value in node.values():
            _collect(value, out)
    elif isinstance(node, list):
        for value in node:
            _collect(value, out)


def pandoc_headings(markdown: str) -> list[str]:
    finished = subprocess.run(
        [PANDOC, "-f", "markdown", "-t", "json"],
        input=markdown,
        capture_output=True,
        text=True,
        encoding="utf-8",
    )
    assert finished.returncode == 0, finished.stderr
    found: list[str] = []
    _collect(json.loads(finished.stdout)["blocks"], found)
    return found


# ---------------------------------------------------------------- headings

CONSTRUCTS = {
    "atx level 1": "# Methods\n\nProse.\n",
    "atx level 3": "### Statistical analysis\n\nProse.\n",
    "atx indented one space": " # Methods\n\nProse.\n",
    "atx indented three spaces": "   # Methods\n\nProse.\n",
    "setext with equals": "Methods\n=======\n\nProse.\n",
    "setext one dash": "Methods\n-\n\nProse.\n",
    "setext two dashes": "Methods\n--\n\nProse.\n",
    "setext many dashes": "Methods\n----------\n\nProse.\n",
    "hash inside a fenced listing": f"## Real\n\n{FENCE}python\n# Fake\n{FENCE}\n\nProse.\n",
    "hash inside an html comment": "## Real\n\n<!--\n## Fake\n-->\n\nProse.\n",
    "hash after comment markers in code": (
        "## Real\n\nStrip `<!--` first.\n\n## Also real\n\nThen `-->`.\n"
    ),
    "hash after a comment closed in a listing": (
        f"<!-- draft\n{FENCE}r\nx # -->\n{FENCE}\n\n## Real\n\nProse. <!-- a -->\n"
    ),
    "hash after a comment opened in the front matter": (
        '---\nnote: "<!-- legacy"\n---\n\n## Real\n\nProse. <!-- a -->\n'
    ),
    "hash before a fence line that ends in a comment": (
        f"## Real\n\nWe used\n{FENCE}\n\n## Also real\n\nProse.\n\n{FENCE}<!-- TODO -->\n"
    ),
    "setext inside a blockquote": "## Real\n\n> Fake\n> ----\n\nProse.\n",
    "front matter closing delimiter": "---\ntitle: T\nlang: en-GB\n---\n\n# Real\n\nProse.\n",
    "thematic break after a paragraph": "# Real\n\nSome prose.\n\n***\n\nMore prose.\n",
    "no headings at all": "Just a paragraph with 42 in it.\n",
    # An attribute block is not printed, so it is not part of the title.
    "atx unnumbered": "# References {-}\n\nProse.\n",
    "atx identifier and class": "# References {#refs .unnumbered}\n\nProse.\n",
    "atx key and quoted value": '## Results {#sec-results lang="en-GB"}\n\nProse.\n',
    "atx attributes after closing hashes": "## Results ## {#sec-results}\n\nProse.\n",
    "setext with attributes": "Methods {#sec-methods}\n-------\n\nProse.\n",
    # Braces pandoc prints: not an attribute block, or not the last thing on the line.
    "atx braces that are not attributes": "# Results {and more}\n\nProse.\n",
    "atx closing hashes after braces": "# Results {-} ##\n\nProse.\n",
    "atx two blocks": "# Results {.a} {-}\n\nProse.\n",
    # A value may hold backslash escapes, as pandoc reads them.
    "atx escaped quote in a quoted value": (
        '# Results {#sec-results title="the \\"main\\" results"}\n\nProse.\n'
    ),
    "atx escaped quote in a single-quoted value": "# Results {k='a\\'b'}\n\nProse.\n",
    "atx escaped space in a value": "# Results {k=a\\ b}\n\nProse.\n",
    "atx escaped closing brace in a value": "# Results {#sec-results note=a\\}b}\n\nProse.\n",
    "atx escaped opening brace in a value": "# Results {k=a\\{b}\n\nProse.\n",
    # An unquoted value ends at a space, a tab, a line break or `}`, and at no other space.
    "atx no-break space in a value": "# Results {#sec-results lang=fr\u00a0FR}\n\nProse.\n",
    "atx thin space in a value": "# Results {#sec-results lang=fr\u2009FR}\n\nProse.\n",
    "atx form feed in a value": "# Results {#sec-results lang=fr\fFR}\n\nProse.\n",
    "atx empty quoted value": '# References {title=""}\n\nProse.\n',
    "atx empty single-quoted value": "# References {title=''}\n\nProse.\n",
    "atx quoted value ending in a space": '# References {title="Works "}\n\nProse.\n',
    # Only spaces and tabs may follow a block or closing `#`s; any other space is printed.
    "atx no-break space after the block": "# References {-}\N{NO-BREAK SPACE}\n\nProse.\n",
    "atx ideographic space after the block": "# References {-}\N{IDEOGRAPHIC SPACE}\n\nProse.\n",
    "atx form feed after the block": "# References {-}\f\n\nProse.\n",
    "atx no-break space after a closing hash": "# References #\N{NO-BREAK SPACE}\n\nProse.\n",
    "atx no-break space between a hash and the block": (
        "# References #\N{NO-BREAK SPACE}{-}\n\nProse.\n"
    ),
    # A class or a key opens with a letter, and a number that is not a digit is not one.
    "atx class opening with a superscript": "# References {.\N{SUPERSCRIPT TWO}}\n\nProse.\n",
    "atx key opening with a roman numeral": (
        "# References {\N{ROMAN NUMERAL EIGHT}=1}\n\nProse.\n"
    ),
    "atx class opening with a titlecase letter": (
        "# References {.\N{LATIN CAPITAL LETTER D WITH SMALL LETTER Z WITH CARON}}\n\nProse.\n"
    ),
    "atx class opening with a modifier letter": (
        "# References {.\N{MODIFIER LETTER SMALL H}}\n\nProse.\n"
    ),
    "atx identifier opening with a superscript": (
        "# References {#\N{SUPERSCRIPT TWO}}\n\nProse.\n"
    ),
    # A quoted value may open with any character pandoc's `isSpace` refuses, which is not
    # every character Python's `\s` takes.
    "atx quoted value opening with a next line": (
        '# Results {title="\N{NEXT LINE}x y"}\n\nProse.\n'
    ),
    "atx quoted value opening with a line separator": (
        '# Results {title="\N{LINE SEPARATOR}x y"}\n\nProse.\n'
    ),
    "atx quoted value opening with a file separator": (
        '# Results {title="\N{INFORMATION SEPARATOR FOUR}x y"}\n\nProse.\n'
    ),
    "atx quoted value opening with a unit separator": (
        '# Results {title="\N{INFORMATION SEPARATOR ONE}x y"}\n\nProse.\n'
    ),
    "atx quoted value opening with a zero-width space": (
        '# Results {title="\N{ZERO WIDTH SPACE}x y"}\n\nProse.\n'
    ),
    # A heading cannot interrupt a paragraph (pandoc's `blank_before_header`), so each of
    # these is printed as text inside the paragraph above it.
    "atx continuing a paragraph": (
        "## Results\n\nThe excess was significant\n## Methods\n(p < 0.001).\n"
    ),
    "setext continuing a paragraph": (
        "## Results\n\nThe excess was significant\nMethods\n-------\n\n(p < 0.001).\n"
    ),
    "setext with equals continuing a paragraph": (
        "## Results\n\nThe excess was significant\nMethods\n=======\n\n(p < 0.001).\n"
    ),
    "atx continuing a list item": "- An item\n## Methods\n",
    "atx continuing a list paragraph": "- An item\n\n  More of it\n## Methods\n",
    "atx continuing a block quote": "> A quotation\n## Methods\n",
    "atx continuing a block quote past an html tag": "> A quotation\n<p>\n## Methods\n",
    "atx directly under a fence after a block quote": (
        f"> A quotation\n{FENCE}\nx\n{FENCE}\n## Results\n"
    ),
    "atx continuing a caption": "| a |\n|---|\n| 1 |\n\n: A caption\n## Methods\n",
    "setext continuing a caption under its table": "| a |\n|---|\n| 1 |\n: A caption\n-------\n",
    "atx after an inline html comment": "Prose.\n<!-- a note -->\n## Methods\n",
    "atx after an inline tex command": "Prose.\n\\newpage\n## Methods\n",
    "atx after a line of inline tex": "\\textbf{Note}\n## Methods\n",
    "atx after a tilde fence inside a paragraph": "Prose.\n~~~\nx\n~~~\n## Methods\n",
    # A lone `#` is an empty heading, not the first half of one spread over two lines.
    "lone hash above a line": "#\nMethods\n\nProse.\n",
    # ...and needs no blank line after any block that is not a paragraph.
    "atx directly under atx": "# Title\n## Methods\n\nProse.\n",
    "atx directly under a table": "| a | b |\n|---|---|\n| 1 | 2 |\n## Results\n\nProse.\n",
    "atx directly under a fenced listing": f"{FENCE}r\nx <- 1\n{FENCE}\n## Results\n\nProse.\n",
    "atx directly under a fence after prose": f"Prose.\n{FENCE}\nx\n{FENCE}\n## Results\n",
    "atx directly under a tilde fence after a list item": "- An item\n~~~\nx\n~~~\n## Results\n",
    "atx directly under an html comment": "<!-- a note -->\n## Results\n\nProse.\n",
    "atx directly under front matter": "---\ntitle: T\n---\n## Results\n\nProse.\n",
    "atx directly under a thematic break": "Prose.\n\n***\n## Results\n\nProse.\n",
    "atx directly under a setext heading": "Title\n=====\n## Results\n\nProse.\n",
    "atx directly under a fenced div": "::: note\nProse.\n:::\n## Results\n\nProse.\n",
    "atx directly under a page break": "\\newpage\n## Results\n\nProse.\n",
    "atx directly under an indented listing": "Prose.\n\n    x <- 1\n## Results\n\nProse.\n",
    "atx directly under an html block": "<div>\nProse.\n</div>\n## Results\n\nProse.\n",
    "atx directly under an html tag after prose": "Prose.\n<p>\n## Results\n",
    "atx directly under a line block": "| A line of verse\n## Results\n\nProse.\n",
    "atx directly under a tex environment after prose": (
        "Prose.\n\\begin{landscape}\nx\n\\end{landscape}\n## Results\n"
    ),
    "atx inside a tex environment": "\\begin{landscape}\n## Methods\n\\end{landscape}\n",
    "setext directly under atx": "# Title\nMethods\n-------\n\nProse.\n",
    "setext directly under a table": "| a |\n|---|\n| 1 |\nMethods\n-------\n",
    "setext directly under a page break": "\\newpage\nMethods\n-------\n",
    # Pandoc tries a setext heading before an ATX one, and takes any line as its title.
    "setext titled like atx": "## Methods\n-------\n\nProse.\n",
    "setext titled like a quotation": "> Methods\n-------\n",
    # Found by review: what ends a paragraph, a list item or a block quote, and what only
    # looks as though it might.
    "atx under a div closing a list": (
        '## Methods\n\n<div custom-style="Key points">\n- One\n- Two\n</div>\n## Results\n'
    ),
    "atx under a div closing a block quote": "<div>\n> A quotation\n</div>\n## Results\n",
    "atx under a line ending in a block tag": (
        'Prose. <div style="page-break-after: always"></div>\n## Results\n'
    ),
    "atx under prose ending in a closing tag": "<div>\nSome text</div>\n## Results\n",
    "atx under a block tag inside a line of prose": "Prose <div>x</div> more\n## Methods\n",
    "atx under a textarea tag": "Prose.\n<textarea>\n## Results\n",
    "atx under a noscript tag": "Prose.\n<noscript>\n## Methods\n",
    "atx under an indented fence in a paragraph": (
        f"The excess\n  {FENCE}\n  x\n  {FENCE}\n## Methods\n"
    ),
    "atx under a comment holding a blank line": "The excess\n<!--\n\n-->\n## Methods\n",
    "atx under a block comment holding a blank line": "<!--\n\n-->\n## Results\n",
    "atx under a line of no-break spaces": f"The excess\n{chr(0xA0)}\n## Methods\n",
    "atx under a line starting with a plus": "+12% more reports\n## Methods\n",
    "atx under a line starting with a pipe": "|d| exceeded the bound\n## Methods\n",
    "atx under colons that open no div": "::: note text here\nThe excess\n:::\n## Methods\n",
    "atx under a citation shaped like a link": "[@smith2020]: they found it\n## Methods\n",
    "atx under a link definition with a title": '[a]: http://x.org "T"\n## Results\n',
    "atx under a page reference": "\\pageref{x}\n## Results\n",
    "atx under a fence closing a roman list item": "(ii) An item\n~~~\nx\n~~~\n## Results\n",
    "atx under a fence in a paragraph starting A.": "A. Smith agreed\n~~~\nx\n~~~\n## Methods\n",
    # Found by the second review.
    "atx under a link definition with attributes": "[f]: fig.png {width=80%}\n## Results\n",
    "atx under a link definition in angle brackets": "[a]: <my file.png>\n## Results\n",
    "atx under an inline tag after a block tag": "The excess.<hr><br>\n## Methods\n",
    "atx under a closing span after a closing div": "<div>\nIt was.</div></span>\n## Methods\n",
    "atx inside a pre block opened after prose": "The excess.<pre>\n## Methods\n</pre>\n",
    "atx inside a textarea": "<textarea>\n## Methods\n</textarea>\n",
    "atx under a closed style block": "<style>\n## Methods\n</style>\n## Results\n",
    "atx under an unclosed style tag": "<style>\n## Results\n",
    "atx under a noscript tag at the margin": "<noscript>\n## Results\n",
    "atx under a quote after a div in inline code": (
        "Wrap it in `<div>` tags.\n\n> A quotation\n</div>\n## Methods\n"
    ),
    "atx under an indented closing div in a quote": "<div>\n> A quotation\n </div>\n## Methods\n",
    "atx under a section closing a block quote": (
        "<section>\n> A quotation\n</section>\n## Results\n"
    ),
    "atx under a list item ending in a block tag": "- An item <hr>\n## Results\n",
    "atx under a fence ending a lettered item": "(A) An item\n~~~\nx\n~~~\n## Results\n",
    "atx under a fence ending a roman item": "II. An item\n~~~\nx\n~~~\n## Results\n",
    "atx under a fence in a paragraph starting dim.": "dim. light\n~~~\nx\n~~~\n## Methods\n",
    "atx under a fence in a paragraph starting p. 12": "p. 12 of it\n~~~\nx\n~~~\n## Methods\n",
    "atx under a div with a colon in its class": "::: fig:one\nProse.\n:::\n## Results\n",
    "setext titled with a block tag": "Some text.<pre>\n-------\n",
    "atx past a tilde fence in a definition in a list item": (
        "- An item\n: a definition\n~~~\nx\n~~~\n## Methods\n"
    ),
    "atx under a fence opened in the front matter": (
        f"---\ntitle: T\nabstract: |\n  {FENCE}\n---\n\n## Results\n\n{FENCE}\n"
    ),
    # Found by the review of the pushed head.
    "atx under an either-tag block": "## Methods\n\n<ins>\nThe new text\n</ins>\n## Results\n",
    "atx under prose closing an either-tag block": "<ins>\nThe new text</ins>\n## Results\n",
    "atx under seven hashes": "####### Note\n## Results\n",
    "atx under prose after a comment at a line's start": (
        "## Results\n\n<!-- check this --> The excess was significant\n## Methods\n"
    ),
    "atx after a comment on the same line": "<!-- x -->## Results\n",
    "atx under a plus-minus at a line's start": (
        "## Results\n\n+-0.3 SD was the spread\n## Methods\n"
    ),
    "atx under a grid table": "+---+---+\n| a | b |\n+---+---+\n## Results\n",
    "atx under a footnote's second paragraph": (
        "## Results\n\nText.[^1]\n\n[^1]: A note.\n\n    More of the note.\n## Methods\n"
    ),
    "atx under a stray colon fence after a four-colon div": (
        "## Results\n\n:::: {.box}\nText.\n::::\n\nThe excess was significant\n:::\n## Methods\n"
    ),
    "atx under a pandoc title block": "% Title\n% Author\n# Abstract\n",
    "atx under a title block's continuation": "% Title\n  continued\n% Author\n# Abstract\n",
    "atx under a fourth percent line": "% a\n% b\n% c\n% d\n# Abstract\n",
    "atx under a title block after front matter": "---\ntitle: x\n---\n% Title\n# Abstract\n",
    # A tag at the margin is a block, and the rest of its line starts the next one.
    "atx under text after a block tag": "<div>Text\n## Results\n",
    "atx under text after an either tag": "<ins>Text\n## Results\n",
    "atx under text closing the either tag it follows": "<ins>Text</ins>\n## Results\n",
    "atx after a block tag on the same line": "<div>## Results\n",
    "atx under a grid border nothing closes": "+---+---+\n| a | b |\n## Results\n",
    "atx under a closed grid table": "+---+---+\n| a | b |\n+---+---+\n## Results\n",
    # A footnote takes every line up to a blank one.
    "atx under a block tag in a footnote": "T.[^1]\n\n[^1]: A note.\n<div>\n## Methods\n",
    "atx under a fence in a footnote": (
        f"T.[^1]\n\n[^1]: A note.\n{FENCE}\nx\n{FENCE}\n## Methods\n"
    ),
    "atx under code in a footnote": "T.[^1]\n\n[^1]: A note.\n\n        code\n## Methods\n",
    "atx after a footnote and a blank line": "T.[^1]\n\n[^1]: A note.\n\n## Methods\n",
    "atx under a footnote's three-space line": (
        "T.[^1]\n\n[^1]: A note.\n\n   Three.\n## Methods\n"
    ),
    # Found by the fourth review. A note with nothing on its marker line takes the next
    # stretch of lines after the blank as its first paragraph, indented or not.
    "atx in an empty footnote's first paragraph": "T.[^1]\n\n[^1]:\n\n## Methods\n",
    "atx after an empty footnote's first paragraph": (
        "T.[^1]\n\n[^1]:\n\nNote text.\n\n## Methods\n"
    ),
    # Indented one to three spaces, a comment is inline and starts a paragraph.
    "atx under an indented comment": "## Results\n\n <!-- TODO -->\n## Methods\n",
    "atx under an indented comment and text": "## Results\n\n  <!-- x --> Text\n## Methods\n",
    "setext from an indented comment and text": "## Results\n\n  <!-- x --> Text\n=====\n",
    "atx under an indented comment under an either tag": "<ins>\n <!-- c -->\n## Methods\n",
    "atx under an indented comment under a div": "<div>\n <!-- c -->\n## Methods\n",
    # A `<del>` closed in the middle of a line is closed: a later line ending in `</del>`
    # is inline text, and the paragraph goes on.
    "atx under a deletion closed mid-line earlier": (
        "## Results\n\n<del>Not\nsignificant.</del> It was.\n\nIt was <del>not</del>\n"
        "## Methods\n"
    ),
    # Found by the fifth review. What follows a comment on its line is text, not an underline
    # or a rule; the rest of a tag's line over an underline is a setext title.
    "setext under an underline after a comment": "## Results\n\nMethods\n<!-- -->===\n",
    "atx under a rule with a comment after it": (
        "## Results\n\nText.\n\n--- <!-- revised -->\n## Methods\n"
    ),
    "setext from the rest of a tag's line": "## Results\n\n<div># Methods\n-\n\nText.\n\n</div>\n",
    # `</pre>` does not close a `<p>`: counted as one, the quote below ran on past the `</p>`
    # that ends its lazy lines, and took the heading under it.
    "atx under a quote stopped by a p closer after a pre closer": (
        "<p>\nIntro </pre> here\n\n> Quote\n</p>\n## Results\n"
    ),
    "atx under inline latex qty": "\\qty{1}{m}\n## Methods\n",
    "atx under inline latex ac": "\\ac{ROR}\n## Methods\n",
    "atx under inline latex acrshort": "\\acrshort{x}\n## Methods\n",
    "atx under inline latex bfseries": "\\bfseries\n## Methods\n",
    "atx under inline latex colorbox": "\\colorbox{red}{x}\n## Methods\n",
    "atx under inline latex vref": "\\vref{x}\n## Methods\n",
    "atx under inline latex pilcrow": "\\P\n## Methods\n",
    "atx under latex texttrademark": "\\texttrademark\n## Methods\n",
    "atx under latex hypertarget": "\\hypertarget{a}{b}\n## Methods\n",
    # A definition indented to a list item's text is a definition list inside the item, so
    # the fence after it ends the item and the heading under the fence is printed.
    "atx under a fence after an indented definition in a list item": (
        "## Methods\n\n- Disproportionality\n  : a reporting odds ratio above one\n~~~\n"
        "x <- 1\n~~~\n## Results\n"
    ),
    "atx under a fence after a definition in a list item": (
        "## Methods\n\n- Disproportionality\n: a reporting odds ratio above one\n~~~\n"
        "x <- 1\n~~~\n## Results\n"
    ),
    # An indented listing runs on to its last indented line: a rule under it is a rule.
    "setext under the second line of an indented listing": "    code\n    Results\n---\n",
    "setext under an indented listing after a wide list item": (
        "1.   First\n\n    code\n    412 Results\n---\n"
    ),
    "atx under an indented comment after an indented listing": (
        "    code\n <!-- c -->\n## Methods\n"
    ),
    "atx under an inline latex index": "\\index{x}\n## Methods\n",
    "atx under an inline latex si unit": "\\SI{1}{m}\n## Methods\n",
}


def test_an_html_tag_read_inline_over_an_underline_is_a_heading() -> None:
    """Pandoc looks for a heading before an HTML block, `<div>` apart, so `<noscript>` over
    an underline is a heading with the tag as its raw title. Compared by count: pandoc's
    title has no text in it, the toolkit's is the tag."""
    markdown = "<noscript>\n-------\n\nProse.\n"
    assert len(headings(markdown)) == len(pandoc_headings(markdown)) == 1


@pytest.mark.parametrize("name", sorted(CONSTRUCTS))
def test_the_toolkit_sees_the_headings_pandoc_renders(name: str) -> None:
    """Where these disagree, the toolkit is wrong: pandoc builds what the reader receives."""
    markdown = CONSTRUCTS[name]
    assert headings(markdown) == pandoc_headings(markdown), (
        f"{name}: toolkit saw {headings(markdown)}, pandoc renders "
        f"{pandoc_headings(markdown)}"
    )


# Where pandoc prints the braces, it also typesets what is between them, `\}` as `}` and a
# straight quote as a curly one, and the toolkit does neither to a title. So these are
# compared on the one thing in question: whether the heading still ends in its braces.
BRACES = {
    "escaped closing brace ends no block": "# References {k=\\}\n\nProse.\n",
    "escaped closing brace after a value": "# Results {k=a\\}\n\nProse.\n",
    "escaped quote in a quoted value": '# Results {title="the \\"main\\" results"}\n',
    "escaped closing brace in a value": "# Results {#sec-results note=a\\}b}\n",
    "escaped backslash before a closing brace": "# Results {k=a\\\\}\n",
    "escaped quote that leaves a quote open": '# Results {k="a\\"}\n',
    "escaped opening brace before the block": "# Results \\{-}\n",
    # A quoted value may not open with a space or a tab.
    "space after an opening quote": '# References {title=" Works cited"}\n',
    "space after an opening single quote": "# References {k=' a'}\n",
    "tab after an opening quote": '# References {title="\tWorks"}\n',
    "no-break space after an opening quote": '# References {title="\u00a0Works"}\n',
    # Every space pandoc's `isSpace` takes, after an opening quote.
    "ideographic space after an opening quote": '# Results {title="\N{IDEOGRAPHIC SPACE}x y"}\n',
    "ogham space mark after an opening quote": '# Results {title="\N{OGHAM SPACE MARK}x y"}\n',
    "en quad after an opening quote": '# Results {title="\N{EN QUAD}x y"}\n',
    "hair space after an opening quote": '# Results {title="\N{HAIR SPACE}x y"}\n',
    "narrow no-break space after an opening quote": (
        '# Results {title="\N{NARROW NO-BREAK SPACE}x y"}\n'
    ),
    "medium mathematical space after an opening quote": (
        '# Results {title="\N{MEDIUM MATHEMATICAL SPACE}x y"}\n'
    ),
    "vertical tab after an opening quote": '# Results {title="\vx y"}\n',
    "no-break space after the block": "# References {-}\N{NO-BREAK SPACE}\n",
    "thin space after the block": "# References {-}\N{THIN SPACE}\n",
    "class opening with a roman numeral": "# References {.\N{ROMAN NUMERAL EIGHT}}\n",
}


@pytest.mark.parametrize("name", sorted(BRACES))
def test_the_toolkit_takes_off_the_attribute_blocks_pandoc_takes_off(name: str) -> None:
    markdown = BRACES[name]
    (toolkit,) = headings(markdown)
    (printed,) = pandoc_headings(markdown)
    assert toolkit.endswith("}") == printed.endswith("}"), (
        f"{name}: toolkit saw {toolkit!r}, pandoc renders {printed!r}"
    )


# Blocks pandoc takes off a heading and the toolkit keeps in its title: an unescaped `{` in
# a value, and a block or a quoted value carried on to the next line. Each beside the same
# block written plainly on one line, which both take off.
KEPT_BLOCKS = {
    "an opening brace in a quoted value": ('# Results {title="a{b"}', 'Results {title="a{b"}'),
    "an opening brace in a bare value": ("# Results {k=a{b}", "Results {k=a{b}"),
    "a quoted value plainly": ('# Results {title="ab"}', "Results"),
    "a block continued on the next line": (
        "# Results {#sec-results\n.unnumbered}",
        "Results {#sec-results",
    ),
    "a quoted value broken across two lines": ('# Results {title="a\nb"}', 'Results {title="a'),
    "a block on one line": ("# Results {#sec-results .unnumbered}", "Results"),
}


@pytest.mark.parametrize("name", sorted(KEPT_BLOCKS))
def test_some_attribute_blocks_pandoc_takes_off_stay_in_the_title(name: str) -> None:
    """A known gap (DESIGN.md, Known gaps, "A heading loses its attribute block as pandoc
    reads it, and nothing else"): pandoc titles each of these "Results", and the toolkit
    keeps the block in the title where a `{` in a value is taken for the block's opening
    brace, or the block is looked for on the heading's own line alone."""
    heading, title = KEPT_BLOCKS[name]
    markdown = f"{heading}\n\nProse.\n"
    assert pandoc_headings(markdown) == ["Results"]
    assert headings(markdown) == [title]


def test_a_quoted_heading_is_deliberately_not_a_section() -> None:
    """One divergence from pandoc, chosen rather than overlooked.

    Pandoc emits a `Header` for `> ## Methods` — it is nested inside a `BlockQuote`, but it
    is a header. The toolkit does not treat it as one, and should not: a heading inside a
    quotation is part of the thing being quoted, not a section of this paper. Recognising it
    would let `> ## Methods` above a Results paragraph re-admit every `methods_only` rule,
    which is a spoof; ignoring it leaves those numbers unclassified, which is strict.

    Every other divergence found so far ran the other way — the toolkit failing to see
    something pandoc renders — and each was a hole. This one is the exception, so it is
    written down as a test rather than left as a silent difference.
    """
    markdown = "## Real\n\n> Fake\n> ----\n\nThe excess was significant (p < 0.001).\n"
    assert "Fake" not in headings(markdown)

    from manuscript_guard.classify import UNCLASSIFIED, Classifier
    from manuscript_guard.text.masking import mask
    from manuscript_guard.text.sections import section_chain
    from manuscript_guard.text.tokens import find_atoms

    atom = next(a for a in find_atoms(markdown, mask(markdown)) if a.text == "0.001")
    chain = section_chain(markdown, atom.start)
    assert Classifier.load().classify(atom, chain).kind == UNCLASSIFIED


@pytest.mark.parametrize("command", ["\\newpage", "\\clearpage", "\\pagebreak"])
def test_a_numbered_title_under_a_page_break_is_still_a_heading(command: str) -> None:
    """Pandoc folds the digits opening the line under a bare LaTeX command into the raw
    block, so "412. Of these" there is no list item. A title over an underline is still a
    heading: pandoc prints it as ". Results", and the gates keep its number. Read as a
    paragraph, it lost the Results heading and left a p-value under it in the Methods."""
    from manuscript_guard.text.blocks import find_headings

    markdown = f"## 1. Methods\n\nText.\n\n{command}\n2. Results\n----------\n\nText.\n"
    assert pandoc_headings(markdown) == ["1. Methods", ". Results"]
    assert [(h.level, h.title) for h in find_headings(markdown)] == [
        (2, "1. Methods"),
        (2, "2. Results"),
    ]


def test_a_heading_in_a_list_item_ends_a_section_and_opens_none() -> None:
    """A second divergence, for the same reason as the quoted one.

    Pandoc reads `- Results` over an underline as a list item holding a heading titled
    "Results". The toolkit keeps the marker in the title. It still ends the section above,
    and is printed as a heading, so the p-value under it is not taken for Methods. But a
    title of "- Methods" never matches Methods, so `- Methods` over an underline cannot
    re-admit the `methods_only` rules below a Results section.
    """
    from manuscript_guard.classify import UNCLASSIFIED, Classifier
    from manuscript_guard.text.masking import mask
    from manuscript_guard.text.sections import section_chain
    from manuscript_guard.text.tokens import find_atoms

    ended = "## Methods\n\n- Results\n---------\n\nThe excess was significant (p < 0.001).\n"
    opened = "## Results\n\n- Methods\n---------\n\nThe excess was significant (p < 0.001).\n"
    for markdown in (ended, opened):
        atom = next(a for a in find_atoms(markdown, mask(markdown)) if a.text == "0.001")
        chain = section_chain(markdown, atom.start)
        assert chain[-1].startswith("- ")
        assert Classifier.load().classify(atom, chain).kind == UNCLASSIFIED


@pytest.mark.parametrize(
    "inside",
    [
        "- An item.\n\n  Results\n  -------\n",
        "- An item.\n- Results\n  -------\n",
        "- # Results\n",
        "Term\n:   # Results\n",
        "Term\n:   Results\n    -------\n",
    ],
    ids=[
        "indented",
        "later item underlined",
        "on the marker's line",
        "definition",
        "definition underlined",
    ],
)
def test_a_heading_further_into_a_list_item_is_not_seen(inside: str) -> None:
    """A known gap (DESIGN.md, Known gaps, "A heading nested in a list item is read with its
    marker, or not at all"): pandoc prints a heading in each of these, and the gates see
    none, so the Methods above runs on and the p-value under it passes as the alpha. The
    other side is the setext title on the item's own line, above, read marker and all."""
    from manuscript_guard.classify import UNCLASSIFIED, Classifier
    from manuscript_guard.text.masking import mask
    from manuscript_guard.text.sections import section_chain
    from manuscript_guard.text.tokens import find_atoms

    markdown = f"## Methods\n\nAlpha.\n\n{inside}\nThe excess was significant (p < 0.001).\n"
    assert pandoc_headings(markdown) == ["Methods", "Results"]
    assert headings(markdown) == ["Methods"]
    atom = next(a for a in find_atoms(markdown, mask(markdown)) if a.text == "0.001")
    chain = section_chain(markdown, atom.start)
    assert chain == ("Methods",)
    assert Classifier.load().classify(atom, chain).kind != UNCLASSIFIED


@pytest.mark.parametrize(
    ("caption", "label"),
    [(None, None), ("Reports by arm.", None), ("Reports by arm.", "Table 1"), (None, "Table 1")],
)
def test_a_heading_under_a_table_placeholder_is_read_as_the_build_prints_it(
    caption: str | None, label: str | None
) -> None:
    """The gates read `{{table.t}}`; pandoc reads the pipe table the build puts in its place,
    and a table ends at its last row. Read as a line of prose, the placeholder hid the
    `## Results` under it: the heading the document prints was lost to G2, and a p-value
    below it would have passed as Methods. With a caption the table ended in a paragraph,
    which a heading does not interrupt, and the heading was printed inside the caption
    (Known gaps): the build writes a blank line after it."""
    from pathlib import Path

    from manuscript_guard.build.assemble import render_table
    from manuscript_guard.contracts.results import Table

    table = Table(
        key="t",
        columns=("Arm", "Reports"),
        rows=(("Drug", "412"),),
        caption=caption,
        align=("left", "right"),
        quoted=True,
        source=Path("t.json"),
    )
    source = "## Methods\n\n{{table.t}}\n## Results\n\nProse.\n"
    built = source.replace("{{table.t}}", render_table(table, label))
    assert headings(source) == pandoc_headings(built) == ["Methods", "Results"]


# A pipe table's row as pandoc reads it, which the walk takes for no row, each reading
# naively one of math, a backslash escape, an escaped backtick and a code span; and a row
# both read as one, the other side.
PIPE_ROWS = {
    "dollars around a pipe": ("Results $ | $", False),
    "an escaped backslash before a pipe": ("Results \\\\| x", False),
    "an escaped backtick": ("Results \\` | ` x", False),
    "a code span opened by two backticks": ("Results ``a` | `b x", False),
    "a plain row": ("Results | x", True),
}


@pytest.mark.parametrize("name", sorted(PIPE_ROWS))
def test_a_pipe_table_row_is_found_more_simply_than_pandoc_finds_it(name: str) -> None:
    """A known gap (DESIGN.md, Known gaps, "A pipe table's rows are found more simply than
    pandoc finds them"): pandoc reads each line as a row of the table, and the walk ends the
    table above it and reads it as a title over the rule under it."""
    row, agreed = PIPE_ROWS[name]
    markdown = f"# Methods\n\nAlpha.\n\n| a | b |\n|---|---|\n| 1 | 2 |\n{row}\n===\n\nText.\n"
    assert pandoc_headings(markdown) == ["Methods"]
    assert headings(markdown) == (["Methods"] if agreed else ["Methods", row])


# Tables written with lines of dashes that the walk reads as paragraphs: a row reading
# `# Top` and a title over the closing dashes taken for headings, a heading pandoc prints
# under the table taken for text, and `# Methods` between spaced dashes, a table cell.
DASH_TABLES = {
    "a headerless table's row": ("------  -----\n# Top   1\n------  -----\n", ["Top   1"], []),
    "a multiline table's title over its dashes": (
        "----------------\nName    Value\n------  --------\na       1\n\nTitle\n"
        "----------------\n",
        ["Title"],
        [],
    ),
    "a heading under a headerless table": (
        "------  -----\na       1\n------  -----\n# Outcomes\n",
        [],
        ["Outcomes"],
    ),
    "a methods row between spaced dashes": ("- - - - -\n# Methods\n- - - - -\n", ["Methods"], []),
    # A simple table under a `Table:` caption: its header over the dashes is a heading to
    # the gates and a table to pandoc. The other side, the same lines with no caption, are
    # a heading to both.
    "a captioned table's header over its dashes": (
        "Table: Counts.\n\n# Name  Value\n------  -----\na       1\n",
        ["Name  Value"],
        [],
    ),
    "an uncaptioned table's header over its dashes": (
        "# Name  Value\n------  -----\na       1\n",
        ["Name  Value"],
        ["Name Value"],
    ),
}


@pytest.mark.parametrize("name", sorted(DASH_TABLES))
def test_a_table_written_with_lines_of_dashes_is_read_as_a_paragraph(name: str) -> None:
    """A known gap (DESIGN.md, Known gaps, "A table written with lines of dashes is read as
    a paragraph"): the gates' headings and pandoc's differ in these, and the row read as a
    Methods heading admits the Methods rules: the p-value under the table passes."""
    from manuscript_guard.classify import UNCLASSIFIED, Classifier
    from manuscript_guard.text.masking import mask
    from manuscript_guard.text.sections import section_chain
    from manuscript_guard.text.tokens import find_atoms

    table, gates, printed = DASH_TABLES[name]
    markdown = f"# Results\n\nText.\n\n{table}\nThe excess was significant (p < 0.001).\n"
    assert headings(markdown) == ["Results", *gates]
    assert pandoc_headings(markdown) == ["Results", *printed]
    atom = next(a for a in find_atoms(markdown, mask(markdown)) if a.text == "0.001")
    passed = Classifier.load().classify(atom, section_chain(markdown, atom.start)).kind
    assert (passed != UNCLASSIFIED) is (gates == ["Methods"])


# ---------------------------------------------------------------- list items


def pandoc_list_items(markdown: str) -> list[str]:
    """The first line of every list item pandoc makes, outside quotations, in order."""
    finished = subprocess.run(
        [PANDOC, "-f", "markdown", "-t", "json"],
        input=markdown,
        capture_output=True,
        text=True,
        encoding="utf-8",
    )
    assert finished.returncode == 0, finished.stderr
    found: list[str] = []

    def first_line(item: list) -> str:
        inlines = item[0]["c"] if item and item[0].get("t") in {"Plain", "Para"} else []
        if item and item[0].get("t") == "DefinitionList":
            # An item whose first line is a term: `- Term` over `  : its definition`.
            inlines = item[0]["c"][0][0]
        cut = next(
            (i for i, n in enumerate(inlines) if n.get("t") in {"SoftBreak", "LineBreak"}),
            len(inlines),
        )
        return _inline_text(inlines[:cut]).strip()

    def walk(node) -> None:
        if isinstance(node, dict):
            if node.get("t") in NESTED:
                return
            items = {"OrderedList": lambda c: c[1], "BulletList": lambda c: c}.get(node.get("t"))
            if items is not None:
                for item in items(node["c"]):
                    found.append(first_line(item))
                    walk(item)
                return
            for value in node.values():
                walk(value)
        elif isinstance(node, list):
            for value in node:
                walk(value)

    walk(json.loads(finished.stdout)["blocks"])
    return found


def toolkit_list_items(markdown: str) -> list[str]:
    import re

    from manuscript_guard.text.blocks import list_items

    lines = [markdown[start:].split("\n", 1)[0] for start in list_items(markdown)]
    return [re.sub(r"^\s*\S+\s*", "", line, count=1).strip() for line in lines]


# Where a list may start. Pandoc does not let one interrupt a paragraph
# (`lists_without_preceding_blankline` is off), so a count that a hard wrap put at the start
# of a line is prose, and `ordered-list-marker` exempted it as list numbering.
LIST_CONSTRUCTS = {
    "a count at a wrap point": "The number of reports was\n412. Of these, most were hepatic.\n",
    "a bracketed count at a wrap point": "The number of reports was\n412) of them hepatic.\n",
    "a count at a wrap point past a comment": "The number was\n<!-- note -->\n412. Of these.\n",
    "a count at a wrap point past a tilde fence": "The number was\n~~~\nx\n~~~\n412. Of these.\n",
    "a count at a wrap point in a block quote": "> The number was\n412. Of these.\n",
    "a count at a wrap point in a caption": "| a |\n|---|\n| 1 |\n: Counts were\n412. Of these.\n",
    "a numbered list after a blank line": "Criteria:\n\n1. First\n2. Second\n",
    "a numbered list under a heading": "# Methods\n1. First\n2. Second\n",
    "a numbered list under a table": "| a |\n|---|\n| 1 |\n1. First\n",
    "a numbered list under a fence": f"{FENCE}\nx\n{FENCE}\n1. First\n",
    "a numbered list in a div": "::: note\n1. First\n:::\n",
    "a numbered list under a block tag": "Prose.<hr>\n1. First\n",
    "a numbered item under a bullet item": "- First\n1. Second\n",
    "a nested numbered item": "1. First\n   1. Inner\n",
    # Found by the seventh review. A nested item is read from its outer item's text column,
    # so one indented with a tab, as an editor indents a list level, or four spaces under
    # `1.`, is an item: the walk read its marker from the margin, and took neither.
    "a nested numbered item after a tab": (
        "- Inclusion criteria:\n\t1. Age 18 or over\n\t2. Confirmed diagnosis\n"
    ),
    "a nested numbered item after a tab under a numbered item": (
        "1. Adults\n\t7. aged over 65 years\n2. Children\n"
    ),
    "a nested numbered item after a tab and a blank line": (
        "1. Adults\n\n\t7. aged over 65 years\n\n2. Children\n"
    ),
    "a nested numbered item indented four": "1. Adults\n    7. aged over 65 years\n2. Children\n",
    "a nested bullet after a tab two deep": "- a\n\t- b\n\t\t- c\n",
    "a count wrapped inside a list item": "1. The count was\n412. Of these\n",
    "numbered items apart": "1. First\n\n2. Second\n",
    "an underlined numbered line": "1. Methods\n---\n",
    "a numbered line in a fence": f"{FENCE}\n1. First\n{FENCE}\n",
    # Pandoc folds the digits after a bare LaTeX command into the raw block: `\newpage` over
    # "1. First" is the raw "\newpage\n1" and a paragraph ". First".
    "a numbered line under a bare latex command": "\\newpage\n412. Of these.\n",
    "a numbered line under a latex command with an argument": "\\vspace{1cm}\n1. First\n",
    # A definition in a list item's lazy lines turns the rest into its paragraph.
    "a count after a definition in a list item": "- An item\n: a definition\n412. Of these\n",
    "a numbered item after a term in a list item": "1. First\nTerm\n:   Def\n2. Second\n",
    "a numbered line past a tilde fence in a definition": (
        "- An item\n: a definition\n~~~\nx\n~~~\n2. Second\n"
    ),
    # A paragraph after a blank line stays in the list only indented to the item's text.
    "a count under a paragraph indented short of its item": "1. First\n\n  More\n2. Second\n",
    "a count under a paragraph indented to its item": "1. First\n\n   More\n2. Second\n",
    "a count under a paragraph short of a wide marker": "10. First\n\n   More\n2. Second\n",
    # Found by the review of the pushed head. A tab after the marker reaches the next tab
    # stop, so the item's text starts at column 4, and a paragraph indented three is not in
    # it. A Word list pasted as plain text is written `1.<tab>`.
    "a count under a paragraph short of a tabbed item": (
        "1.\tFirst\n\n   Of the rest, the count was\n412. Of these\n"
    ),
    "a count under a paragraph short of a tabbed bullet": (
        "-\tFirst\n\n  Of the rest, the count was\n412. Of these\n"
    ),
    "a count under a paragraph short of a tabbed letter": (
        "a.\tFirst\n\n   Of the rest, the count was\n412. Of these\n"
    ),
    "a count under a paragraph indented to a tabbed item": (
        "1.\tFirst\n\n    Of the rest, the count was\n412. Of these\n"
    ),
    # A thematic break under an item is a rule, not an item, and ends the list.
    "a count under a thematic break after an item": (
        "1. First\n* * *\n\n  The count was\n412. Of these\n"
    ),
    # A definition indented to the item's text is a definition list inside the item.
    "a numbered line past a fence under an indented definition": (
        "- An item\n  : a definition\n~~~\nx\n~~~\n2. Second\n"
    ),
    # Found by the second review. A bare `:` or `~` is a definition marker too.
    "a count after a bare definition marker in a list item": "1. First\n:\n412. Of these\n",
    "a count after a bare tilde marker in a list item": "1. First\n~\n412. Of these\n",
    "a count after a bare marker under an indented definition": (
        "1. First\n   : a definition\n:\n412. Of these\n"
    ),
    # A rule between items closes the list, and a definition ends the item.
    "a count under a paragraph after a rule after a list": (
        "- First\n\n* * *\n\n  The count was\n412. Of these\n"
    ),
    "a count under a paragraph after a definition in an item": (
        "1. First\n: a definition\n\n   More text\n412. Of these\n"
    ),
    # Indented, a comment is inline, and starts a paragraph a marker cannot interrupt.
    "a count under an indented comment": "Intro.\n\n <!-- note -->\n412. Of these\n",
    # Pandoc numbers a list with ASCII digits only. Full-width ones are prose.
    "a full-width count at a block start": (
        "Intro.\n\n" + "".join(map(chr, (0xFF14, 0xFF11, 0xFF12))) + ". reports\n"
    ),
}


@pytest.mark.parametrize("name", sorted(LIST_CONSTRUCTS))
def test_the_toolkit_sees_the_list_items_pandoc_renders(name: str) -> None:
    """`ordered-list-marker` holds only where one of these starts."""
    markdown = LIST_CONSTRUCTS[name]
    assert toolkit_list_items(markdown) == pandoc_list_items(markdown), (
        f"{name}: toolkit saw {toolkit_list_items(markdown)}, pandoc renders "
        f"{pandoc_list_items(markdown)}"
    )


# ---------------------------------------------------------------- a sentence at a block's mark

#: A line opening on a quotation's ">", a heading's "#", a list's marker or a table's "|", under
#: a line of words: where pandoc opens a block there and where it reads the line as the text
#: above it. Each `W` is a word of its own, `w1`, `w2` and on.
MARKED_LINES = {
    "a quotation's mark under a paragraph": "Prose W\n> W more",
    "a heading's hashes under a paragraph": "Prose W\n# W more",
    "hashes with no space": "Prose W\n#W more",
    "a bullet under a paragraph": "Prose W\n- W more",
    "a star under a paragraph": "Prose W\n* W more",
    "a plus under a paragraph": "Prose W\n+ W more",
    "a number and a stop under a paragraph": "Prose W\n2019. W more",
    "a number and a bracket under a paragraph": "Prose W\n1) W more",
    "a pipe under a paragraph": "Prose W\n|W| more",
    "a pipe table under a paragraph": "Prose W\n| W | W |\n|---|---|\n| W | W |",
    "a mark indented three spaces": "Prose W\n   > W more",
    "a mark indented four spaces": "Prose W\n    > W more",
    "a quotation's second line": "> W one\n> W two",
    "a quotation's lazy line": "> W one\n- W two",
    "a nested quotation's second line": "> > W one\n> > W two",
    "a nested quotation's line one mark short": "> > W one\n> W two",
    "a deeper mark in a quotation": "> W one\n> > W two",
    "a list item's line": "- W one\n> W two",
    "a numbered item's indented mark": "1. W one\n   > W two",
    "a line under a list's item, in a quotation": "> - W one\n> # W two",
    "a quotation under a heading": "# W head\n> W more",
    "a heading under a heading": "# W head\n# W two",
    "a list under a heading": "# W head\n- W item",
    "a list's next item": "- W one\n- W two",
    "a nested item": "- W one\n  - W two",
    "another kind of list": "1. W one\n- W two",
    "a table's rows": "| W | W |\n|---|---|\n| W | W |",
    "a line block's lines": "| W one\n| W two",
    "a quotation's paragraphs": "> W one\n>\n> W two",
    "a list in a quotation": "> - W one\n> - W two",
    "a heading in a quotation": "> # W head\n> - W item",
    "a quotation in a quotation's second paragraph": "> W one\n>\n> > W two",
    "a quotation under a setext heading": "W head\n====\n> W more",
    "a quotation under a table": "| W | W |\n|---|---|\n| W | W |\n> W more",
    "a quotation under a comment under a heading": "# W head\n<!-- c -->\n> W more",
    "a quotation under a fenced div's close": "::: note\nW text\n:::\n> W more",
    "a quotation under a line block": "| W line\n> W more",
    "a quotation's line opening on a list's marker": "> W one\n- W two\n> W three",
    "an item's indented hashes": "- W one\n  # W two",
    "an item's indented pipe": "- W one\n  |W| two",
    "an item's hashes at the margin": "- W one\n# W two",
    "a numbered item's quotation's mark at the margin": "1. W one\n> W two",
    "a nested quotation's list marker": "> > W one\n> > - W two",
    "a deeper mark in a quotation's list item": "> - W one\n> > W two",
    "a table under a heading": "# W head\n| W | W |\n|---|---|\n| W | W |",
    "a numbered list under a heading": "# W head\n1. W item",
    "a line block under a heading": "# W head\n| W line",
    "a list in a quotation's second paragraph": "> W one\n>\n> - W two\n> - W three",
    # A list item's block that is no paragraph: what opens under it opens a block of its own
    # (round 1 of #1134).
    "a table in a list item": "- W one\n\n  | W | W |\n  |---|---|\n  | W | W |",
    "a heading and a quotation in a list item": "1. W one\n\n   ## W head\n   > W more",
    "a line block in a list item": "- W one\n\n  | W line\n  | W two",
    "a table opening a list item": "- | W | W |\n  |---|---|\n  | W | W |",
    "a heading opening a list item": "- # W head\n  > W more",
    "a table with no outer pipes in a list item": "- W one\n\n  W | W\n  ---|---\n  | W | W |",
    "a setext heading in a list item": "- W one\n\n  W head\n  ----\n  > W more",
    "a setext heading on an item's marker": "- W head\n  ---\n  > W more",
    "a rule's shape under an item's two lines": "- W one\n  W two\n  ---\n  > W more",
    "a grid table in a list item": (
        "- W one\n\n  +---+---+\n  | W | W |\n  +---+---+\n  | W | W |\n  +---+---+"
    ),
    "a nested item's heading": "- W one\n  - ## W head\n    > W more",
    "an item's paragraph under its heading": "- W one\n\n  ## W head\n\n  W two\n  > W more",
}
#: Where pandoc reads the line as the text above it and the walk does not look inside the block,
#: so the sentence is still cut there (Known gaps): a list item's block that opens no paragraph
#: is read as one block to the item's next blank line.
CUT_WHERE_PANDOC_GOES_ON = {
    "a footnote's line": "Prose W[^1]\n\n[^1]: W note\n> W more",
    "a quotation's line in a list item": "1. W one\n\n   > W two\n   > W three",
    "a quotation's line on an item's marker": "- > W one\n  > W two",
    "a paragraph under a heading in a list item": "- W one\n\n  ## W head\n  W two\n  > W more",
}
#: A line opening on a mark, as `claims._BLOCK` finds one.
_MARKED = re.compile(r"[ \t]*(?:#|>|[-*+][ \t]|\d+[.)][ \t]|\|)")


def _worded(markdown: str) -> str:
    """`markdown` with each `W` made a word of its own, `w1` and on."""
    count = iter(range(1, 1000))
    return re.sub("W", lambda _found: f"w{next(count)}", markdown)


def pandoc_units(markdown: str) -> dict[str, int]:
    """Which paragraph, item text, heading, table cell or line of a line block each word `wN`
    of `markdown` stands in, as pandoc reads it, by a number of its own."""
    units: dict[str, int] = {}
    count = iter(range(10**6))

    def walk(node, unit: int) -> None:
        if isinstance(node, list):
            for item in node:
                walk(item, unit)
        elif isinstance(node, dict):
            kind, content = node.get("t"), node.get("c")
            if kind in ("Para", "Plain"):
                walk(content, next(count))
            elif kind == "Header":
                walk(content[2], next(count))
            elif kind == "LineBlock":
                for line in content:
                    walk(line, next(count))
            elif kind == "Str":
                units.update((word, unit) for word in re.findall(r"w\d+", content))
            else:
                walk(content, unit)

    walk(pandoc_ast(markdown), -1)
    return units


def _marked_lines(text: str) -> list[tuple[str, str, int, int]]:
    """Each line of `text` opening on a mark under a line of words with no blank line
    between: its first word, the last word above it, its number and the number above."""
    lines = text.split("\n")
    found, above = [], None
    for number, line in enumerate(lines):
        if not line.strip():
            above = None
            continue
        words = re.findall(r"w\d+", line)
        if not words:
            continue
        if above is not None and _MARKED.match(line):
            found.append((words[0], re.findall(r"w\d+", lines[above])[-1], number, above))
        above = number
    return found


def _apart(text: str) -> dict[int, tuple[bool, bool]]:
    """For each marked line of `text`, whether pandoc and the toolkit part it from the words
    above it: pandoc by putting them in two blocks, the toolkit by cutting a sentence on a
    line between."""
    from manuscript_guard.claims import block_cuts, readable

    cuts = block_cuts(text, readable(text))
    starts = [0]
    for line in text.split("\n"):
        starts.append(starts[-1] + len(line) + 1)
    units = pandoc_units(text)
    return {number: (units.get(first) != units.get(last),
                     any(starts[n] in cuts for n in range(above + 1, number + 1)))
            for first, last, number, above in _marked_lines(text)}  # fmt: skip


@pytest.mark.parametrize("name", sorted(MARKED_LINES))
def test_a_sentence_is_cut_at_a_marked_line_exactly_where_pandoc_opens_a_block(name: str) -> None:
    """Pandoc lets no quotation, heading, list or table interrupt a paragraph, and reads a
    quotation's lines as a document of their own: cut at every such line, the audit quoted a
    hard wrap's "> 0.05 in the cohort" as a sentence (round 2 of #1114)."""
    found = _apart(_worded(MARKED_LINES[name]))
    assert found, name
    assert all(pandoc == toolkit for pandoc, toolkit in found.values()), found


@pytest.mark.parametrize("name", sorted(CUT_WHERE_PANDOC_GOES_ON))
def test_a_marked_line_the_walk_does_not_read_into_is_still_cut(name: str) -> None:
    found = _apart(_worded(CUT_WHERE_PANDOC_GOES_ON[name]))
    last = max(found)
    assert found[last] == (False, True), found


# ---------------------------------------------------------------- fences

FENCE_CASES = {
    "equal closer": f"{FENCE}python\nx = 1\n{FENCE}\n\nProse 9.99.\n",
    "longer closer": f"{FENCE}python\nx = 1\n{'`' * 4}\n\nProse 9.99.\n",
    "tilde fence": "~~~r\nx <- 1\n~~~\n\nProse 9.99.\n",
    "tilde closed by more tildes": "~~~r\nx <- 1\n~~~~~\n\nProse 9.99.\n",
    "backticks cannot close tildes": "~~~r\nx <- 1\n```\ny <- 2\n~~~\n\nProse 9.99.\n",
    "indented three spaces is still a fence": (
        f"   {FENCE}python\nx = 1\n   {FENCE}\n\nProse 9.99.\n"
    ),
    "unterminated fence": f"{FENCE}python\nx = 1\n\nProse 9.99.\n",
}

# Characters that end a line for Python, or are space to it, and what pandoc makes of each.
_ODD = {
    "a vertical tab": 0x0B,
    "a form feed": 0x0C,
    "a lone carriage return": 0x0D,
    "a file separator": 0x1C,
    "a group separator": 0x1D,
    "a record separator": 0x1E,
    "a next-line control": 0x85,
    "a no-break space": 0xA0,
    "an en quad": 0x2000,
    "a line separator": 0x2028,
    "a paragraph separator": 0x2029,
    "an ideographic space": 0x3000,
}
# What may follow an opening fence. Pandoc takes a raw `{=format}`, or a word and
# `{attributes}`, either or both; anything more and the lines are a paragraph.
_INFOS = [
    "", "r", " r", "r ", "\tr\t", "r foo", "r`x", "r{x}", "r{.x}", "r {.x}", "r {r}",
    "{}", "{-}", "{.r}", "{ .r }", "{.r}\t", "{#id .r}", '{.r .numberLines startFrom="5"}',
    "{.r key='a b'}", '{.r k=""}', "{.r k=}", '{.r k="a"b}', '{.r k=" a"}', "{.r k=a`b}",
    "{.r k=a\\}b}", "{.r k=a\\ b}", "{.r k=a\\bc}", '{.r k="a\\"b"}', '{.r k="a\\\\"}',
    "{.r k=a\\é}", "{.é}", "{.x²}", "{.²x}", "{.2x}", "{r}", "{r, echo=FALSE}",
    "{r echo=FALSE}", "{.r} x", "{.r}x", "{.r}}", "{.r", "{=html}", " {=html} ", "{= html}",
    "{=openxml} x", "{ =openxml}", "{#1 .r}", "{#1}", "{#_x}", "{#-x}", "{#.x}", "{#}",
]
FENCE_CASES.update(
    {
        **{
            f"opener {FENCE}{info!r}": f"Prose.\n\n{FENCE}{info}\nProse 9.99.\n{FENCE}\n\nEnd.\n"
            for info in _INFOS
        },
        "tilde opener with a backtick": "Prose.\n\n~~~r`x\nProse 9.99.\n~~~\n\nEnd.\n",
        # A chunk header pandoc rejects, and its closer, which then paired with the next.
        "two R Markdown chunks": (
            f"{FENCE}{{r setup}}\nx <- 1\n{FENCE}\n\nProse 9.99.\n\n{FENCE}{{r plot}}\ny\n{FENCE}\n"
        ),
        # Straight under a line of text: pandoc opens a backtick fence there, not a tilde one
        # or an indented one.
        "backtick fence under a line": f"We used:\n{FENCE}r\nProse 9.99.\n{FENCE}\n",
        "tilde fence under a line": "We used:\n~~~\n\nProse 9.99.\n\n~~~r\ny\n~~~\n",
        "indented fence under a line": (
            f"We used:\n  {FENCE}r\nx\n{FENCE}\n\nProse 9.99.\n\n{FENCE}r\ny\n{FENCE}\n"
        ),
        "fence behind a byte-order mark": (
            f"{chr(0xFEFF)}{FENCE}r\nx\n{FENCE}\n\nProse 9.99.\n\n{FENCE}r\ny\n{FENCE}\n"
        ),
        # Pandoc lets attributes, and a quoted value, run on while no line between is blank.
        **{
            f"attributes over lines {opener!r}": (
                f"Prose.\n\n{FENCE}{opener}\nProse 9.99.\n{FENCE}\n\nEnd.\n"
            )
            for opener in (
                "{.r\n.x}",
                "{.r\n  .x\n  k=v}",
                "{\n.r}",
                "r {.x\n}",
                '{.r k="a\nb"}',
                "{.r\n\n.x}",
                '{.r k="a\n\nb"}',
                "{.r\nThe excess}",
                "{.r\n.x} y",
            )
        },
        "tilde opener with a backtick in a value": (
            "Prose.\n\n~~~{.r k=a`b}\nProse 9.99.\n~~~\n\nEnd.\n"
        ),
        **{
            f"opener {FENCE}r then {name}": (
                f"Prose.\n\n{FENCE}r{chr(code)}\nProse 9.99.\n{FENCE}\n\nEnd.\n"
            )
            for name, code in _ODD.items()
        },
        **{
            f"closer {where}": f"{FENCE}r\nx\n{closer}\n\nProse 9.99.\n\n{FENCE}\ny\n{FENCE}\n"
            for where, closer in {
                "after three spaces": "   " + FENCE,
                "after a tab": "\t" + FENCE,
                "after a space and a tab": " \t" + FENCE,
                "then spaces and a tab": FENCE + "  \t",
                "then a word": FENCE + " x",
                **{f"then {name}": FENCE + chr(code) for name, code in _ODD.items()},
                **{f"after {name}": chr(code) + FENCE for name, code in _ODD.items()},
            }.items()
        },
        **{
            f"a fence after {name} on one line": (
                f"We found it.{chr(code)}{FENCE}\n\nProse 9.99.\n\nThe end.{chr(code)}{FENCE}\n"
            )
            for name, code in _ODD.items()
        },
    }
)


def pandoc_code_text(markdown: str) -> str:
    """Everything pandoc puts inside a CodeBlock, or a RawBlock, which a fence opens as well
    and the gates treat the same, concatenated."""
    finished = subprocess.run(
        [PANDOC, "-f", "markdown", "-t", "json"],
        input=markdown,
        capture_output=True,
        text=True,
        encoding="utf-8",
    )
    assert finished.returncode == 0, finished.stderr
    blocks: list[str] = []

    def walk(node) -> None:
        if isinstance(node, dict):
            if node.get("t") in ("CodeBlock", "RawBlock"):
                blocks.append(node["c"][1])
            for value in node.values():
                walk(value)
        elif isinstance(node, list):
            for value in node:
                walk(value)

    walk(json.loads(finished.stdout)["blocks"])
    return "\n".join(blocks)


# ---------------------------------------------------------------- front matter

FRONT_MATTER_CASES = {
    "closed by dashes": "---\ntitle: T\n---\n\nProse 9.99.\n",
    "closed by dots": "---\ntitle: T\n...\n\nProse 9.99.\n",
    "trailing spaces on both delimiters": "--- \ntitle: T\n---  \n\nProse 9.99.\n",
    "a blank line after the opening": "---\n\ntitle: T\n---\n\nProse 9.99.\n",
    "a line of spaces after the opening": "---\n  \ntitle: T\n---\n\nProse 9.99.\n",
    "a rule, prose, and a rule": "---\n\nProse 9.99.\n\n---\n\nMore prose.\n",
    "closed by dots, then a rule": "---\ntitle: T\n...\n\nProse 9.99.\n\n---\n\nMore prose.\n",
    "closed by dots on the last line": "---\ntitle: T\n...",
    "closed by dashes on the last line": "---\ntitle: T\n---",
    "a list between the delimiters": "---\n- a\n- b\n---\n\nProse 9.99.\n",
    "a sentence closed by dots": "---\nJust a sentence.\n...\n\nProse 9.99.\n",
    "never closed": "---\ntitle: T\n\nProse 9.99.\n",
    "behind a byte-order mark": "\N{ZERO WIDTH NO-BREAK SPACE}---\ntitle: T\n---\n\nProse 9.99.\n",
    "after a blank first line": "\n---\ntitle: T\n---\n\nProse 9.99.\n",
    "after a line of spaces": "   \n---\ntitle: T\n---\n\nProse 9.99.\n",
    "a blank first line, then a rule": "\n---\n\nProse 9.99.\n\n---\n\nMore prose.\n",
    "a tab after a key": "---\ntitle:\tT\n---\n\nProse 9.99.\n",
    "a tab indenting a value": "---\nabstract: |\n\tA tabbed line.\n---\n\nProse 9.99.\n",
    # PyYAML refuses both; pandoc lets an anchor be defined again, and reads the first of
    # two documents.
    "an anchor defined twice": "---\na: &x 1\nb: &x 2\n---\n\nProse 9.99.\n",
    "a second document": "---\ntitle: T\n--- # a note\n---\n\nProse 9.99.\n",
    # Pandoc reads every document, and an anchor in one can be used in the next.
    "an alias to an anchor in an earlier document": "---\ntitle: &x T\n--- *x\n---\n\nProse.\n",
}
# Pandoc keeps a header holding only a comment, or nothing, as empty metadata: nothing in
# `meta`, and nothing printed either.
STRIPPED_CASES = {
    **FRONT_MATTER_CASES,
    "only a comment": "---\n# a note\n---\n\nProse 9.99.\n",
    # A line that reads as YAML between the empty header and the rule: run on to the rule,
    # the header took it as metadata.
    "empty, closed by dashes, then a rule": (
        "---\n---\n\nNote: 9.99 in the pilot.\n\n---\n\nMore prose.\n"
    ),
    "empty, closed by dots, then a rule": (
        "---\n...\n\nNote: 9.99 in the pilot.\n\n---\n\nMore prose.\n"
    ),
    # Metadata only when the first document is a mapping, or there is nothing at all.
    "a comment document, then a mapping": "---\n--- # a note\n--- {a: 1}\n---\n\nProse.\n",
    "two documents of comments": "---\n# a note\n--- # another\n---\n\nProse.\n",
}
# Headers pandoc refuses to build, and the toolkit must report; and some it reads, which
# the toolkit must not.
REFUSED_OR_NOT = {
    **STRIPPED_CASES,
    "a comment on its first line": "---\n<!-- a note -->\ntitle: T\n---\n\nProse.\n",
    "an unquoted colon in a value": "---\ntitle: A study: of things\n---\n\nProse.\n",
    "never closed before a rule": "---\ntitle: T\n\n# Methods\n\nProse.\n\n---\n\nMore.\n",
    "prose between two rules": "---\nNote: this draft: not final\n---\n\nProse.\n",
    # An anchor exists only once its node is finished.
    "an alias inside its own anchor": "---\na: &x [*x]\n---\n\nProse.\n",
    "an alias to the whole document": "---\n&t\na: 1\nb: *t\n---\n\nProse.\n",
}


def pandoc_meta(markdown: str) -> dict:
    finished = subprocess.run(
        [PANDOC, "-f", "markdown", "-t", "json"],
        input=markdown,
        capture_output=True,
        text=True,
        encoding="utf-8",
    )
    assert finished.returncode == 0, finished.stderr
    return json.loads(finished.stdout)["meta"]


@pytest.mark.parametrize("name", sorted(FRONT_MATTER_CASES))
def test_the_toolkit_finds_the_front_matter_pandoc_reads(name: str) -> None:
    """The gates mask the front matter and the build strips it, both where `FRONTMATTER`
    says it ends. Taking too much hides prose that prints from every gate; the build having
    a pattern of its own let G2 read a heading the document never printed."""
    markdown = FRONT_MATTER_CASES[name]
    toolkit = FRONTMATTER.match(markdown) is not None
    assert toolkit == bool(pandoc_meta(markdown)), (
        f"{name}: pandoc {'reads' if not toolkit else 'does not read'} front matter here; "
        f"the toolkit thinks the opposite"
    )


def pandoc_blocks(markdown: str) -> list:
    finished = subprocess.run(
        [PANDOC, "-f", "markdown", "-t", "json"],
        input=markdown,
        capture_output=True,
        text=True,
        encoding="utf-8",
    )
    assert finished.returncode == 0, finished.stderr
    return json.loads(finished.stdout)["blocks"]


@pytest.mark.parametrize("name", sorted(STRIPPED_CASES))
def test_the_build_strips_only_what_pandoc_does_not_print(name: str) -> None:
    """The build takes each file's front matter off before pandoc sees it, so what it takes
    must be exactly what pandoc would not have printed. A list or a sentence between two
    delimiters is not metadata to pandoc, which prints it; stripped, it vanished."""
    from manuscript_guard.build.assemble import strip_front_matter

    markdown = STRIPPED_CASES[name]
    body, _title = strip_front_matter(markdown)
    assert pandoc_blocks(body) == pandoc_blocks(markdown), f"{name}: stripped {markdown!r}"


@pytest.mark.parametrize("name", sorted(REFUSED_OR_NOT))
def test_a_header_is_reported_exactly_when_pandoc_refuses_it(name: str) -> None:
    """G2 and the build stop on a header pandoc cannot read. Stopping on one it reads blocks
    a build for nothing, and PyYAML refuses some pandoc takes: an anchor defined twice, or a
    second document after the first."""
    from manuscript_guard.text.masking import front_matter_problem

    markdown = REFUSED_OR_NOT[name]
    finished = subprocess.run(
        [PANDOC, "-f", "markdown", "-t", "json"],
        input=markdown,
        capture_output=True,
        text=True,
        encoding="utf-8",
    )
    refused = finished.returncode != 0
    assert (front_matter_problem(markdown) is not None) == refused, (
        f"{name}: pandoc {'refuses' if refused else 'reads'} it; the toolkit thinks otherwise"
    )


def test_front_matter_pandoc_refuses_is_left_for_pandoc_to_refuse() -> None:
    """A header that is never closed, with a rule further down, is YAML to pandoc up to the
    rule; with prose in it, it is not valid YAML, and pandoc refuses the file. Stripped to
    the rule, the file built, without the Introduction between."""
    from manuscript_guard.build.assemble import strip_front_matter

    markdown = "---\ntitle: T\n\n# Introduction\n\nProse 9.99.\n\n---\n\nMore prose.\n"
    finished = subprocess.run(
        [PANDOC, "-f", "markdown", "-t", "json"],
        input=markdown,
        capture_output=True,
        text=True,
        encoding="utf-8",
    )
    assert finished.returncode != 0, "pandoc read this front matter; the test assumes not"
    assert strip_front_matter(markdown) == (markdown, "")


@pytest.mark.parametrize("name", sorted(FENCE_CASES))
def test_prose_outside_a_fence_is_prose_to_both(name: str) -> None:
    """The specific failure: a longer closing fence made the toolkit swallow a paragraph.

    Asked as "is the prose after the block inside code, according to each of us?" rather
    than by comparing spans, because pandoc reports content and the toolkit reports offsets.
    A fence the toolkit does not claim to read as pandoc does is refused instead
    (`unclear_fence_lines`), so either the two agree or `check` and the build stop.
    """
    markdown = FENCE_CASES[name]
    in_code_for_pandoc = "9.99" in pandoc_code_text(markdown)

    masked = list(markdown)
    for fence in fenced_spans(markdown):
        for index in range(fence.start, fence.end):
            masked[index] = " "
    in_code_for_toolkit = "9.99" not in "".join(masked)

    if in_code_for_toolkit == in_code_for_pandoc:
        return
    # The refusal must be of the fence that misreads, not of any line: the toolkit's listing
    # over the prose, or, where only pandoc's code holds it, a fence above it.
    refused = set(unclear_fence_lines(markdown))
    prose = markdown.index("9.99")
    if in_code_for_toolkit:
        covering = next(f for f in fenced_spans(markdown) if f.start <= prose < f.end)
        wanted = {markdown.count("\n", 0, covering.start) + 1}
    else:
        wanted = set(range(1, markdown.count("\n", 0, prose) + 1))
    assert refused & wanted, (
        f"{name}: pandoc puts the prose {'inside' if in_code_for_pandoc else 'outside'} a "
        f"code block; the toolkit thinks the opposite, and does not refuse the fence"
    )


# ---------------------------------------------------------------- comments

BACKSLASH = "\\"
COMMENT_CASES = {
    "comment markers in code": "Strip `<!--` first. The ROR was 9.99. Then `-->`.\n",
    "double-backtick code": "Strip ``<!--`` first. The ROR was 9.99, and ``-->`` last.\n",
    "code across a line break": "a `<!--\nb` 9.99 -->\n",
    "a longer opener gives up one backtick": "a ```<!--`` 9.99 -->\n",
    "escaped backtick": f"a {BACKSLASH}`x` <!-- 9.99 --> `y`\n",
    "escaped backslash": f"a {BACKSLASH * 2}`<!--` 9.99 `-->`\n",
    "escaped angle bracket": f"a {BACKSLASH}<!-- 9.99 --> b\n",
    "comment after code": "`x` <!-- 9.99 --> y\n",
    "backticks inside a comment": "<!-- `a` 9.99 `b` -->\n",
    "stray backtick": "A stray ` then <!-- 9.99 --> hidden.\n",
    "code does not cross a blank line": "A `x\n\ny` <!-- 9.99 --> z\n",
    "comment across a blank line": "a <!-- x\n\n9.99 --> b\n",
    "first --> ends the comment": "<!-- 1.23 `-->` 9.99\n",
    "<!--> opens nothing": "a <!--> 9.99 --> b\n",
    "<!---> opens nothing": "a <!---> 9.99 --> b\n",
    "<!----> is a comment": "a <!----> b <!-- 9.99 ---> c\n",
    "cut short by -- >": "a <!-- was 9.99 -- > 5 --> b\n",
    "cut short by --, a newline and >": "<!-- Cut --\n> The pilot ROR was 9.99.\n-->\n",
    "cut short by --!>": "a <!-- x --!> 9.99 --> b\n",
    "-- then other text and > is no end": "a <!-- x --x> 9.99 --> b\n",
    "commented-out blockquote": "<!--\n> quoted 9.99\n-->\n\nafter\n",
    "opened in a listing": f"{FENCE}html\n<!-- a template\n{FENCE}\n\nROR 9.99. -->\n",
    "closed in a listing": f"<!-- draft\n{FENCE}r\nx # -->\n{FENCE}\n\nROR 9.99. <!-- a -->\n",
    "around a listing": f"<!--\n{FENCE}r\nx <- 1\n{FENCE}\n9.99 -->\n",
    "opened in the title": "---\ntitle: Strip <!-- markers\n---\n\nROR 9.99. <!-- note -->\n",
    "code across a fence line": f"Set `<!-- ROR 9.99\n{FENCE}\n-->\n{FENCE}\n` in it.\n",
    "code across a listing": f"a `<!--\n{FENCE}\ncode\n{FENCE}\nb`\n\nROR 9.99. -->\n",
    "no-break space is not an end": "a <!-- x -- > 9.99 --> b\n",
}


def pandoc_comment_text(markdown: str) -> str:
    """Every HTML comment pandoc drops from the document, concatenated."""
    finished = subprocess.run(
        [PANDOC, "-f", "markdown", "-t", "json"],
        input=markdown,
        capture_output=True,
        text=True,
        encoding="utf-8",
    )
    assert finished.returncode == 0, finished.stderr
    comments: list[str] = []

    def walk(node) -> None:
        if isinstance(node, dict):
            if node.get("t") in ("RawInline", "RawBlock"):
                fmt, raw = node["c"]
                if fmt == "html" and raw.startswith("<!--"):
                    comments.append(raw)
            for value in node.values():
                walk(value)
        elif isinstance(node, list):
            for value in node:
                walk(value)

    walk(json.loads(finished.stdout)["blocks"])
    return "\n".join(comments)


@pytest.mark.parametrize("name", sorted(COMMENT_CASES))
def test_a_number_is_in_a_comment_for_both_or_for_neither(name: str) -> None:
    """`` `<!--` `` is code to pandoc, and the regex this replaced took it for a comment and
    hid the prose after it up to the next `-->`."""
    from manuscript_guard.text.masking import masked_spans

    markdown = COMMENT_CASES[name]
    at = markdown.index("9.99")
    in_comment_for_pandoc = "9.99" in pandoc_comment_text(markdown)
    spans = masked_spans(markdown).get("html-comment", [])
    in_comment_for_toolkit = any(start <= at < end for start, end in spans)
    assert in_comment_for_toolkit == in_comment_for_pandoc, (
        f"{name}: pandoc {'drops' if in_comment_for_pandoc else 'prints'} 9.99; the toolkit "
        f"thinks the opposite"
    )


#: A link's target, and what follows it on its line. The mask took an address up to the next
#: space, the link's `)` and stop with it, and then the link's target ran on from its `](` to
#: the next `)` on the line: "Data (n = 9.99" after a link was read by no gate (#587).
LINK_CASES = {
    "after a link": "Code is at [the code](https://example.org/a/b). Data (n = 9.99) are kept.\n",
    "after a link, no stop": "See [the code](https://example.org/a) and (n = 9.99) more.\n",
    "after a link with brackets in its address":
        "See [A](https://example.org/wiki/A_(b)). Data (n = 9.99) are kept.\n",
    "after a link with a title": 'See [A](https://example.org/a "The title"). Data (9.99) here.\n',
    "after a link with a title in brackets":
        "See [A](https://example.org/a (The title)). Data (9.99) here.\n",
    "after a link to www": "See [A](www.example.org/a). Data (n = 9.99) are kept.\n",
    "after a link to a DOI": "See [A](doi:10.1000/xyz). Data (n = 9.99) are kept.\n",
    "after a link to a bare DOI": "See [A](10.1000/xyz). Data (n = 9.99) are kept.\n",
    "after a link in angle brackets": "See [A](<https://example.org/a b>). Data (9.99) here.\n",
    "after a link spaced inside": "See [A]( https://example.org/a ). Data (9.99) here.\n",
    "after an image": "As ![a figure](https://example.org/f.png) shows (n = 9.99) here.\n",
    "after a link to a file": "See [the notes](notes.md). Data (n = 9.99) are kept.\n",
    "after two links": "[A](https://example.org/a) and [B](https://example.org/b) (9.99).\n",
    "in a link's text": "See [9.99 reports](https://example.org/a) (b).\n",
    "in a link's address": "See [A](https://example.org/9.99) now (b).\n",
    "in a link's title": 'See [A](https://example.org/a "Title 9.99") now (b).\n',
    "in a link's title in brackets": "See [A](https://example.org/a (Title 9.99)) now (b).\n",
    # A binding in a file link's target is masked before the target is looked for (round 1
    # of #589): the target is found where it is typed, and hidden whole, as `main` hid it.
    "in a link's target after a binding": "See [c]({{u}}/tree/v9.99) now (b).\n",
    "after a link whose target is a binding": "See [c]({{u}}). Data (n = 9.99) are kept.\n",
    # A `](` hidden in a comment uses up nothing: the link after it is found (round 2).
    "in a link's target after a comment": "See <!-- old [b]( --> and [c](v9.99/code.md) (b).\n",
    # Pandoc prints an address that is no link, and the mask hides it all the same: an
    # address is no claim. What follows it is read.
    "after a bare address": "Code: https://example.org/a). Data (n = 9.99) are kept.\n",
}


def pandoc_prints(markdown: str) -> str:
    """The text pandoc prints of `markdown`: a link's text and not its target or title."""
    finished = subprocess.run(
        [PANDOC, "-f", "markdown", "-t", "plain", "--wrap=none"],
        input=markdown,
        capture_output=True,
        text=True,
        encoding="utf-8",
    )
    assert finished.returncode == 0, finished.stderr
    return finished.stdout


#: What may stand between `[^` and `]`: a note's label, and what pandoc prints as it stands, the
#: isotope of a tracer, or words that follow a letter set high.
NOTE_LABELS = (
    "1", "note", "a*b", "a_b", "a~b", "1,2", "1-2", "a:b", "a(b)", "a`b", "a$b", "\u00e9",
    "\u65e5\u672c", "18^F", "99m^Tc", "2+^", "^F", "a^, in 45 of 90", "a b", "a\tb", " 45", "a[b",
)  # fmt: skip


@pytest.mark.parametrize("label", NOTE_LABELS)
def test_a_note_s_mark_is_hidden_exactly_when_pandoc_makes_a_note_of_it(label: str) -> None:
    from manuscript_guard.text.masking import masked_spans

    mark = f"[^{label}]"
    markdown = f"The tracer{mark} was given.\n\n{mark}: The note.\n"
    notes = "Note" in json.dumps(pandoc_blocks(markdown))
    at = markdown.index(mark)
    hidden = (at, at + len(mark)) in masked_spans(markdown).get("footnote", [])
    assert hidden is notes


@pytest.mark.parametrize("name", sorted(LINK_CASES))
def test_a_number_by_a_link_is_read_exactly_when_pandoc_prints_it(name: str) -> None:
    """Where pandoc prints 9.99 the mask leaves it to be read, and where pandoc does not, in
    a link's address or title, the mask hides it."""
    from manuscript_guard.text.masking import mask

    markdown = LINK_CASES[name]
    at = markdown.index("9.99")
    printed = "9.99" in pandoc_prints(markdown)
    read = mask(markdown)[at : at + 4] == "9.99"
    assert read == printed, (
        f"{name}: pandoc {'prints' if printed else 'does not print'} 9.99, and the mask "
        f"{'leaves' if read else 'hides'} it"
    )


#: Comments in and around the blocks pandoc reads on their own: a list item, a quotation, a
#: definition, a footnote. Where pandoc prints 9.99 the gates mask, `check` refuses the line
#: of the `<!--`; where it drops 9.99 as the gates do, nothing is refused.
BLOCK_COMMENT_CASES = {
    "under a list item": "Intro.\n\n- item above\n<!--\nThe hidden odds ratio was 9.99.\n\n"
    "more -->\n\nAfter 3.33.\n",
    "code across list items": "- a stray ` tick\n- b `<!--` note 9.99 -->\n",
    "under a quotation": "> quote\n<!--\nhidden 9.99.\n\nmore -->\n",
    "under a definition": "Term\n:   def\n<!--\nhidden 9.99.\n\nmore -->\n",
    "under an example": "(@) ex\n<!--\nhidden 9.99.\n\nmore -->\n",
    "in a term": "Term <!-- x\n\n:   def 9.99 -->\n",
    "in a footnote": "Text.[^1]\n\n[^1]: note <!-- x\n\nmore 9.99 -->\n",
    "past a stray div fence": "- item\n:::\nlazy <!-- x\n\n9.99 -->\n",
    "on its own line after a blank line": "Intro.\n\n<!--\nhidden 9.99.\n\nmore -->\n\nAfter.\n",
    "under a paragraph": "Intro.\n<!--\nhidden 9.99.\n\nmore -->\n\nAfter.\n",
    "after a list and a blank line": "- item\n\n<!--\nhidden 9.99.\n\nmore -->\n\nAfter.\n",
    "a list commented out": "<!--\n- item 9.99\n- item\n-->\n",
    "on an item's line": "- item <!-- hidden 9.99 -->\n",
    "on an item's lines": "- item\n<!-- hidden 9.99\nstill -->\n",
    "on a quoted item's lines": "> - a\n> - b <!-- x\n> 9.99 -->\n",
    # Round 1 of #115. Inside a comment an item opened, a marker at or past the item's text
    # is the item's, and one short of it ends the item; a table or a line block ends at a
    # line at the margin.
    "sub-list commented out": "- Reporting bias\n  <!--\n  - notoriety bias 9.99\n"
    "  - duplicates\n  -->\n- Missing data\n",
    "note with bullets on an item": "- Reporting bias. <!-- note to self:\n"
    "  - check notoriety bias 9.99\n  - ask the second reviewer -->\n- Missing data.\n",
    "numbered step, sub-step commented": "1. Step one\n   <!--\n   a. detail 9.99\n   -->\n"
    "2. Step two\n",
    "sub-item at a wide number's text": "10. Step <!-- x\n    - y 9.99 -->\n",
    "sub-item short of a wide number's text": "10. Step <!-- x\n   - y 9.99 -->\n",
    "sub-item short of its item's text": "- A\n  - A.1 <!-- x\n   - y 9.99 -->\n",
    "sub-item commented out among sub-items": "- A\n  - A.1\n  <!--\n  - A.2 9.99\n  -->\n"
    "- B\n",
    "item commented out between items": "- A\n<!--\n- B 9.99\n-->\n- C\n",
    "code paired across a sub-item": "- a `x\n  - b `<!--` 9.99 -->\n",
    "table rows commented out": "| Analysis | Included |\n|---|---|\n| Primary | yes |\n"
    "<!--\n| Excluding duplicates | 9.99 |\n-->\n\nText after.\n",
    "a table in an item, then the margin": "- a\n\n  | x |\n<!-- y\n\nz 9.99 -->\n",
    "line block spilling onto the margin": "| Department of Pharmacology\n"
    "| University Hospital <!-- old address\nRoom 9.99 -->\n",
    "under an empty quotation": ">\n<!-- x 9.99\n\n-->\n",
    "under a `>` in an item": "(@) ex\n>\n<!-- 9.99\n   - sub3\n\n  -->\n",
    "an item continuing a quoted list": ">   - qsub\nx -->\n- a <!-- x 9.99\n  - sub\n  -->\n",
    "items continuing a quoted list": "> - qitem\n10. ten\n- a <!-- x 9.99\n  - b\n  -->\n",
    "a line block's indented line, then the margin": "| a | b |\n  - a <!-- x\ntext 9.99\n"
    "x -->\n",
    "under a `>` that is an item's text": "- item\n>   - q\n</div>\n>\n<!-- 9.99\n"
    "  - a <!-- x\nx -->\n",
    "a line block's indented marker, then the margin": "| a | b |\n    - sub\n  - a <!-- x\n"
    "`tick 9.99\n  -->\n",
    "a line block after a closing tag": "(@) ex\n</div>\n| a | b |\n  <!--\n9.99\n  -->\n",
    "an item's text past a `|` line": "- a\n| b\nc <!-- x\n\n9.99 -->\n",
    "sub-items under a paragraph line": "Results\n- a <!-- x 9.99\n  - sub\n  -->\n",
    "quoted sub-items after a lazy line": "> - q\n> x\n> - a <!-- x 9.99\n>   - sub\n>   -->\n",
}


@pytest.mark.parametrize("name", sorted(BLOCK_COMMENT_CASES))
def test_a_comment_in_a_block_is_read_as_pandoc_reads_it_or_refused(name: str) -> None:
    from manuscript_guard.text.comments import unclear_comment_lines
    from manuscript_guard.text.masking import masked_spans

    markdown = BLOCK_COMMENT_CASES[name]
    at = markdown.index("9.99")
    spans = masked_spans(markdown).get("html-comment", [])
    in_comment_for_toolkit = any(start <= at < end for start, end in spans)
    in_comment_for_pandoc = "9.99" in pandoc_comment_text(markdown)
    refused = unclear_comment_lines(markdown)
    if in_comment_for_toolkit and not in_comment_for_pandoc:
        assert refused == [markdown[: markdown.index("<!--")].count("\n") + 1], name
    else:
        assert in_comment_for_toolkit == in_comment_for_pandoc, name
        assert refused == [], f"{name}: pandoc drops the comment as the gates do"


# ---------------------------------------------------------------- paragraph identifiers

#: Every block construct pandoc's markdown reader distinguishes, and prose openings that
#: look like one and are not. `tag` may mark a paragraph and nothing else.
TAGGING = {
    "prose": "Just prose, with a figure of 3.84.\n",
    "prose opening with emphasis": "*Emphasis* opens this.\n",
    "prose opening with a plus sign": "+/- two units either way.\n",
    "prose opening with a negative number": "-5 is below zero.\n",
    "prose opening with a decimal": "1.5 mg was given.\n",
    "prose opening with an initial": "C. difficile was isolated.\n",
    "prose with a tag pandoc does not know": "Concentrations <LLOQ and >ULOQ were excluded.\n",
    "prose opening with a tag pandoc does not know": "<LOQ values> were imputed as half.\n",
    "prose with an escaped angle": "Concentrations \\<LLOQ and >ULOQ were excluded.\n",
    "prose with an escaped brace": "Alpha beta \\{ gamma delta.\n",
    "prose with a DocBook tag": "Doses were adjusted <note>see it</note> as needed.\n",
    "prose with an EPUB tag": "In the <case>x</case> group.\n",
    "a DocBook tag line over a multiline table": (
        "Some prose.\n\n<example>\n----------  -----------\nFirst       A row.\n\n"
        "Second      another row.\n\nThird       the last row.\n----------  -----------\n"
    ),
    # A tag that opens a raw block only where a block starts does here, and a table opens
    # straight under it.
    "an opening-only tag line over a multiline table": (
        "Some prose.\n\n<del>\n----------  -----------\nFirst       A row.\n\n"
        "Second      another row.\n\nThird       the last row.\n----------  -----------\n"
    ),
    "a video tag line over a multiline table": (
        "Some prose.\n\n<video>\n----------  -----------\nFirst       A row.\n\n"
        "Second      another row.\n\nThird       the last row.\n----------  -----------\n"
    ),
    "a colon alone under a paragraph": "Some prose here.\n:\n",
    "a tilde alone under a paragraph": "Some prose here.\n~\n",
    "prose opening with a capital roman one": "I. first, in one sense.\n",
    "prose opening with i.e.": "i.e. this one.\n",
    "prose opening with a citation": "[@k] reported this.\n",
    "prose opening with an in-text citation": "@k reported this.\n",
    "prose opening with a quotation mark": '"Quoted" words open this.\n',
    "prose opening with inline html": "<span>x</span> and <sup>a</sup> text.\n",
    "prose opening with an autolink": "<https://example.org> is a link.\n",
    "prose opening with a less-than": "<0.001 was the smallest value.\n",
    "prose with a hard line break": "line one  \nline two\n",
    "prose with an inline footnote": "Text^[a note] here.\n",
    "prose with display math": "The model:\n$$y = x$$\n",
    "a line starting with a dash does not end a paragraph": "text\n- item\n",
    "a line starting with a number does not end a paragraph": "text\n1. item\n",
    "a line starting with > does not end a paragraph": "text\n> quote\n",
    "a three-line paragraph ending in a colon line": "one\ntwo\n: three\n",
    "an image with text is not a figure": "![a](x.png) and text.\n",
    "bullet list": "- item one\n- item two\n",
    "bullet list with stars": "* item one\n* item two\n",
    "bullet list with pluses": "+ item one\n+ item two\n",
    "bullet list after a tab": "-\titem\n",
    "loose bullet list": "- item one\n\n- item two\n",
    "nested list": "- a\n    - b\n- c\n",
    "list item continued at two spaces": "- item\n\n  continuation\n",
    "list item continued at four spaces": "- item\n\n    continuation\n",
    "numbered list": "1. first\n2. second\n",
    "numbered list with parentheses": "1) first\n2) second\n",
    "numbered list in parentheses": "(1) first\n(2) second\n",
    "lettered list": "a. first\nb. second\n",
    "capital letters with two spaces": "A.  first\nB.  second\n",
    "capital letter with a parenthesis": "C) first\n",
    "roman numerals": "i. first\nii. second\n",
    "capital roman numerals": "II. first\nIII. second\n",
    "example list": "(@) first\n(@good) second\n",
    "a year is a list marker to pandoc": "2020. was a year\n",
    "block quote": "> quoted\n> more\n",
    "block quote, lazy": "> quoted\nlazy\n",
    "block quotes, loose": "> a\n\n> b\n",
    "line block": "| line one\n| line two\n",
    "pipe table": "| a | b |\n|---|---|\n| 1 | 2 |\n",
    "pipe table without edges": "a | b\n--|--\n1 | 2\n",
    "simple table": "  a     b\n ---   ---\n  1     2\n",
    "grid table": "+---+---+\n| a | b |\n+===+===+\n| 1 | 2 |\n+---+---+\n",
    "multiline table": "-------------\n a     b\n------ ------\n 1     2\n-------------\n",
    "table with a caption above": "Table: Cap\n\n| a | b |\n|---|---|\n| 1 | 2 |\n",
    "table with a caption below": "| a | b |\n|---|---|\n| 1 | 2 |\n\n: Cap\n",
    "definition list": "Term\n: definition\n",
    "definition list with tildes": "Term\n~ definition\n",
    "definition list, loose": "Term\n\n:   definition\n",
    "setext heading": "Title\n=====\n",
    "setext heading, short underline": "Title\n--\n",
    "thematic break": "---\n",
    "thematic break with stars": "* * *\n",
    "thematic break with underscores": "___\n",
    "yaml block mid-document": "---\nkey: v\n---\n",
    "footnote definition": "Text[^1].\n\n[^1]: A footnote.\n",
    "link definition": "[a link][r]\n\n[r]: https://example.org\n",
    "figure": "![A figure](fig.png)\n",
    "figure with attributes": "![Cap [@k]](f.png){width=50%}\n",
    "indented code": "    code line\n    more\n",
    "fenced code with a blank line": f"{FENCE}\ncode\n\nmore code\n{FENCE}\n",
    "paragraph interrupted by a fence": f"text\n{FENCE}\ncode\n{FENCE}\n",
    "fenced div": "::: note\n\nInner paragraph.\n\n:::\n",
    "html block": "<div>\nhello\n</div>\n",
    "html block around markdown": "<div>\n\nInner paragraph.\n\n</div>\n",
    "html block opened by a tag pandoc treats as block": "<del>x</del> text\n",
    "paragraph interrupted by an html block": "text\n<div>\nx\n</div>\n",
    "html comment": "<!-- a note -->\n",
    "html comment across a blank line": "Before.\n\n<!--\nA note.\n\nMore of it.\n-->\n\nAfter.\n",
    "comment opened inside a paragraph": "text <!-- note\n\nmore -->\n\nafter\n",
    "raw openxml": f"{FENCE}{{=openxml}}\n<w:p/>\n{FENCE}\n",
    # Found by review after the first version of the fix, each by running pandoc.
    "fenced div closed without a blank line": (
        "::: {.note}\n\nInner paragraph here.\n:::\n\nAfter the note.\n"
    ),
    "nested fenced divs closed without a blank line": "::: a\n::: b\n\nInner.\n:::\n:::\n",
    "nested list straight after a continuation": (
        "- Reports were deduplicated.\n\n  Duplicates were matched on case identifier:\n"
        "  - by age\n  - by sex\n- Drugs were mapped.\n"
    ),
    "next item after a lazy continuation": "- a\n\n  cont\nlazy\n- b\n",
    "numbered item after a continuation": "1. a\n\n   cont\n3. three\n",
    "figure with brackets two deep": "![Caption^[Source: [@k].]](f.png)\n",
    "figure with a parenthesis in its path": "![A](fig(1).png)\n",
    "figure with a title": '![A](fig.png "Figure (a)")\n',
    "page break": "\\newpage\n",
    "page break then prose": "\\newpage\ntext after\n",
    "latex environment across a blank line": (
        "\\begin{figure}\nx\n\nmiddle\n\n\\end{figure}\n\nAfter.\n"
    ),
    "pre across a blank line": "<pre>\ncode\n\nmore\n</pre>\n\nAfter.\n",
    "a comment opened in the block where another closes": (
        "Before.\n\n<!-- one\n\nmore --> text <!-- two\n\ninside two\n\n-->\n\nAfter.\n"
    ),
    "latex environment opened after a paragraph's first line": (
        "Results are shown below.\n\\begin{table}\nrow one\n\nrow two\n\\end{table}\n\n"
        "After the table.\n"
    ),
    "latex environment opened mid-line": "text \\begin{x}\nrow\n\nrow two\n\\end{x}\n\nAfter.\n",
    "latex environment closed inside a paragraph": (
        "text \\begin{x}\nrow one\n\\end{x} more text\n\nAfter.\n"
    ),
    "nested latex environments of one name": (
        "\\begin{itemize}\n\\begin{itemize}\na\n\\end{itemize}\n\nb\n\n\\end{itemize}\n\n"
        "After.\n"
    ),
    "pre on a paragraph's second line": "text\n<pre>\ncode\n\nmore\n</pre>\n\nAfter.\n",
    "pre indented": "Before.\n\n  <pre>\na\n\nb\n\nc\n</pre>\n\nAfter.\n",
    "a closing tag that only starts like the right one": (
        "<pre>\ncode\n</preamble>\n\nmore\n</pre>\n\nAfter.\n"
    ),
    "a latex environment opened where a comment closes": (
        "<!-- one\n\nmore --> \\begin{x}\n\nrow\n\n\\end{x}\n\nAfter.\n"
    ),
    # Found by the review standing in for CodeRabbit on the PR, the first two only in the .docx.
    "display math inside a paragraph": (
        "The fitted model is\n$$\ny = a + bx\n$$\nwhere b is the slope.\n"
    ),
    "display math within a sentence": "The model: $$y = x$$ inline.\n",
    "a block html tag mid-line": (
        "The signal was stronger in women. <div>See the note below.</div> It was weaker.\n"
    ),
    "a paragraph tag mid-line": "text <p>x</p> more\n",
    "a rule tag mid-line": "text <hr> more\n",
    "tags pandoc keeps inline mid-line": "text <del>x</del> and <style>y</style> more\n",
    "a less-than before a word": "Values <LOQ were imputed as half the limit.\n",
    "latex environment written with a space": (
        "Results are shown below.\n\\begin {table}\nrow one\n\\end{table}\n\nAfter.\n"
    ),
    "latex environment closed with a space": (
        "Results are shown below.\n\\begin{table}\nrow one\n\\end {table}\n\nAfter.\n"
    ),
    "html block inside a list item's continuation": (
        "- item\n\n  para\n    <div>\n    x\n    </div>\n"
    ),
    "pre opened mid-line": "text <pre>code\n\nmore</pre>\n\nAfter.\n",
    "raw tex argument across a blank line": (
        "The signal was confirmed \\footnote{In the sensitivity analysis.\n\n"
        "And in the restricted cohort.} in both periods.\n\nAfter.\n"
    ),
    "a line holding only a non-breaking space": "Para one.\n \nPara two.\n\nAfter.\n",
    "a line holding only an ideographic space": "Para one.\n　\nPara two.\n\nAfter.\n",
    "a line holding only a form feed": "Para one.\n\f\nPara two.\n\nAfter.\n",
    "a definition inside a list item's continuation": "- a\n\n  para\n    : def\n",
    "balanced braces in prose": "The set {a, b} was used, and [a span]{.note} too.\n",
    "multiline table with three rows": (
        "Before.\n\n"
        "---------- -----------------------\n Drug      Signal\n"
        "---------- -----------------------\nWarfarin   Bleeding, strongest\n"
        "           in older patients.\n\nApixaban   Bleeding, weaker\n"
        "           than warfarin.\n\nHeparin    Thrombocytopenia.\n"
        "---------- -----------------------\n\nAfter.\n"
    ),
    "yaml block with a blank line, closed by dots": (
        "Intro.\n\n---\ntitle: x\nabstract: |\n  a\n\n  b\n...\n\nAfter.\n"
    ),
    "a rule between paragraphs": "Before.\n\n---\n\nAfter.\n",
    "multiline table with its caption straight under it": (
        "Before.\n\n"
        "---------- -----------------------\n Drug      Signal\n"
        "---------- -----------------------\nWarfarin   Bleeding, strongest\n"
        "           in older patients.\n\nApixaban   Bleeding, weaker\n"
        "           than warfarin.\n\nHeparin    Thrombocytopenia.\n"
        "---------- -----------------------\nTable: Signals by drug.\n\nAfter.\n"
    ),
    "multiline table with a colon caption straight under it": (
        "Before.\n\n"
        "---------- ----------\n Drug      Signal\n---------- ----------\nWarfarin   Bleeding\n\n"
        "Apixaban   Bleeding\n\nHeparin    Thrombocytopenia\n---------- ----------\n"
        ": Signals by drug.\n\nAfter.\n"
    ),
    "multiline table whose first column is two dashes wide": (
        "Before.\n\n-- ---------- ----------\n#  Drug       Signal\n-- ---------- ----------\n"
        "1  Warfarin   Bleeding\n\n2  Apixaban   Bleeding\n\n3  Heparin    HIT\n"
        "-- ---------- ----------\n\nAfter.\n"
    ),
    "a rule over text with a line of dots later": (
        "Before.\n\n---\nText.\n\nP1.\n...\n\nP2.\n\nMethods\n-------\n\nP3.\n"
    ),
    "yaml block closing in the middle of a block": (
        "Intro.\n\n---\ntitle: x\n\nsubtitle: y\n\nabstract: z\n---\nPara A right after.\n"
    ),
    "yaml block closing on dots in the middle of a block": (
        "Intro.\n\n---\ntitle: x\n\nsubtitle: y\n\nabstract: z\n...\nPara A right after.\n"
    ),
    "yaml that is not a mapping, which pandoc reads as prose": (
        "Intro.\n\n---\n# Afterword\n\nThe signal was strong.\n\nIt held, and then\n...\n\n"
        "After.\n"
    ),
    "yaml with an impossible date": (
        "Intro.\n\n---\ndate: 2026-02-30\n\nnote: revised\n...\n\nAfter.\n"
    ),
    "a yaml example inside a comment before real yaml": (
        "Intro.\n\n<!--\n---\nk: v\n\nj: w\n-->\n\n---\ntitle: x\n\nsubtitle: y\n...\n\n"
        "After.\n"
    ),
    "a yaml example inside a code fence before real yaml": (
        f"Intro.\n\n{FENCE}\n\n---\nk: v\n\nj: w\n{FENCE}\n\n---\ntitle: x\n\nsubtitle: y\n...\n\n"
        "After.\n"
    ),
    "yaml pandoc gives up on, stopping on a later yaml opener": (
        "Intro.\n\n---\nText under.\n\n------\n\nMore.\n\n---\ntitle: x\n\nsubtitle: y\n...\n\n"
        "After.\n"
    ),
    "yaml pandoc gives up on, over a setext heading, before a later yaml opener": (
        "Intro.\n\n---\nText under.\n\nResults\n-------\n\nMore.\n\n---\ntitle: x\n\n"
        "subtitle: y\n...\n\nAfter.\n"
    ),
    "yaml pandoc gives up on, stopping on a later table": (
        "Intro.\n\n---\nText under.\n\n------\n\nMore.\n\n---\n Drug   Signal\n------ ------\n"
        "First  1.2\n\nSecond 2.3\n---------------\n\nAfter.\n"
    ),
    "yaml given up on whose stop of dots opens a block": (
        "Intro.\n\n---\n- item\n\n...\nMore.\n\nAfter.\n\n---\ntitle: x\n...\n\nEnd.\n"
    ),
    "yaml holding only null, whose stop of dots opens a block": (
        "Intro.\n\n---\nnull\n\n...\nMore.\n\nEnd.\n"
    ),
    "a multiline table with a paragraph straight under its closing rule": (
        "Intro.\n\n---------- ----------\n Drug      Signal\n---------- ----------\n"
        "Warfarin   Bleeding\n\nApixaban   Bleeding\n\nHeparin    HIT\n---------- ----------\n"
        "The signals are listed above.\n"
    ),
    "yaml after a blank first line": "\n---\ntitle: x\n\nabstract: y\n...\n\nIntro.\n",
    # Pandoc tries a headed multiline table first: a header down to the first line of
    # dashes, then rows to the next one, when text follows the first straight away.
    "a rule over text, then a headed table's underline with rows under it": (
        "Intro.\n\n---\nText under.\n\nPara A.\n\n  Drug     Signal\n--------  --------\n"
        "Warfarin  Bleeding\n\nAfter the table, a long paragraph.\n\nMethods\n-------\n\nEnd.\n"
    ),
    "a headless table whose closing rule has prose under it, then a setext heading": (
        "Intro.\n\n---------- ----------\nWarfarin   Bleeding\n\nApixaban   Bleeding\n"
        "---------- ----------\nThe signals are listed above.\n\nPara X.\n\nMethods\n-------\n\n"
        "End.\n"
    ),
    "yaml given up on, stopping on a yaml opener, then a later rule": (
        "Intro.\n\n---\nText under.\n\nPara A.\n\n---\ntitle: x\n...\n\nPara C.\n\n-----\n\n"
        "End.\n"
    ),
    "a setext underline with text straight under it, then a later rule": (
        "Intro.\n\nHeading\n---\nText straight under.\n\nPara B.\n\n-----\n\nEnd.\n"
    ),
    "a one-block headless table with its caption straight under, then a setext heading": (
        "Intro.\n\n----------  ----------\nWarfarin    Bleeding\nApixaban    Bleeding\n"
        "----------  ----------\nTable: Signals of interest.\n\nWe found two signals in total.\n\n"
        "Both concern bleeding.\n\nDiscussion\n----------\n"
    ),
    "a table whose first column is one dash wide": (
        "Before.\n\n- ---------- ----------\n#  Drug       Signal\n- ---------- ----------\n"
        "1  Warfarin   Bleeding\n\n2  Apixaban   Bleeding\n\n3  Heparin    HIT\n"
        "- ---------- ----------\n\nAfter.\n"
    ),
    "a headless table whose first column is one dash wide": (
        "Before.\n\n-   ----------  ----------\na   Warfarin    Bleeding\n\n"
        "b   Apixaban    Bleeding\n\nc   Heparin     HIT\n-   ----------  ----------\n\nAfter.\n"
    ),
    "a row of dashes above the bottom rule, then a caption": (
        "Intro.\n\n--------  --------  --------\nWarfarin  Bleeding  12\n--        --        --\n"
        "--------  --------  --------\nTable: Signals.\n\nWe found one.\n\n"
        "Discussion\n----------\n\nEnd.\n"
    ),
    "a table opened by two dashes, then a setext heading": (
        "Intro.\n\n--\nA note.\n\nPara A.\n\nMethods\n-------\n\nEnd.\n"
    ),
    "a rule with a blank line under it, then a headed table": (
        "Intro.\n\n---\n\nPara A.\n\n---------- ----------\n Drug      Signal\n"
        "---------- ----------\nWarfarin   Bleeding\n\nApixaban   Bleeding\n\n"
        "Heparin    HIT\n---------- ----------\n\nAfter.\n"
    ),
    "a rule with a blank line under it, then yaml with a blank line": (
        "Intro.\n\n---\n\nPara A.\n\n---\ntitle: x\n\nsubtitle: y\n...\n\nAfter.\n"
    ),
    "a table, a rule straight under it, then a headed table": (
        "Intro.\n\n----------  ----------\nWarfarin    Bleeding\n----------  ----------\n"
        "----------\n\nPara A.\n\n---------- ----------\n Drug      Signal\n"
        "---------- ----------\nWarfarin   Bleeding\n\nApixaban   Bleeding\n\n"
        "Heparin    HIT\n---------- ----------\n\nAfter.\n"
    ),
    "a table, a line of dashes that opens nothing, then text": (
        "Intro.\n\n----------  ----------\nWarfarin    Bleeding\n\nApixaban    Bleeding\n\n"
        "Heparin     HIT\n----------  ----------\n----------\nText after.\n\nAfter.\n"
    ),
    **{
        f"a {kind} table straight under {name}": (
            f"Intro.\n\n{above}\n{table}{closer}\n\nAfter.\n"
        )
        for kind, table in (
            (
                "headless",
                "----------  ----------\nWarfarin    Bleeding\n\nApixaban    Bleeding\n\n"
                "Heparin     HIT\n----------  ----------",
            ),
            (
                "headed",
                "---------- ----------\n Drug      Signal\n---------- ----------\n"
                "Warfarin   Bleeding\n\nApixaban   Bleeding\n\nHeparin    HIT\n"
                "---------- ----------",
            ),
        )
        for name, above, closer in (
            ("a div fence", "::: {#tbl-a}", "\n:::"),
            ("an ATX heading", "## Table 1", ""),
            ("an HTML comment", "<!-- the signals -->", ""),
            ("a div tag", '<div class="x">', "\n</div>"),
            ("a setext heading", "Table 1\n=======", ""),
            ("a setext heading underlined with dashes", "Table 1\n-------", ""),
            ("a code block", "```\ncode\n```", ""),
            ("a yaml block", "---\ntitle: x\n---", ""),
            ("a pipe table", "| a | b |\n|---|---|\n| 1 | 2 |", ""),
            ("a yaml block closed by dots", "---\ntitle: x\n...", ""),
            ("a comment's closing line", "<!-- a\nnote -->", ""),
            ("the end of an environment", "\\begin{landscape}\n\\end{landscape}", ""),
            ("a grid table", "+---+---+\n| a | b |\n+---+---+", ""),
            ("a pipe table without outer pipes", "a | b\n--|--\n1 | 2", ""),
            ("a heading of seven hashes", "####### x", ""),
        )
    },
    **{
        f"a one-column table straight under {name}": (
            f"Intro.\n\n{above}\n----------\nWarfarin\n\nApixaban\n\nHeparin\n"
            f"----------{closer}\n\nAfter.\n"
        )
        for name, above, closer in (
            ("a div tag", '<div class="x">', "\n</div>"),
            ("a comment's closing line", "<!-- a\nnote -->", ""),
            ("the end of an environment", "\\begin{landscape}\n\\end{landscape}", ""),
            ("a pipe table without outer pipes", "a | b\n--|--\n1 | 2", ""),
            ("a code block", "```\ncode\n```", ""),
        )
    },
    "a table opening in the block where another ends, under a heading": (
        "Intro.\n\n---------- ----------\n Drug      Signal\n---------- ----------\n"
        "Warfarin   Bleeding\n\nApixaban   Bleeding\n---------- ----------\n## Table 2\n"
        "----------  ----------\nRivaroxaban Bleeding\n\nEdoxaban    Bleeding\n\n"
        "Dabigatran  Bleeding\n----------  ----------\n\nAfter.\n"
    ),
    "two table divs back to back": (
        "Intro.\n\n::: {#tbl-a}\n----------  ----------\nWarfarin    Bleeding\n\n"
        "Apixaban    Bleeding\n----------  ----------\n:::\n::: {#tbl-b}\n"
        "----------  ----------\nHeparin     HIT\n\nEdoxaban    Bleeding\n\n"
        "Dabigatran  Bleeding\n----------  ----------\n:::\n\nAfter.\n"
    ),
    "a table opening in the block where another ends, under a comment": (
        "Intro.\n\n---------- ----------\n Drug      Signal\n---------- ----------\n"
        "Warfarin   Bleeding\n\nApixaban   Bleeding\n---------- ----------\n<!-- next -->\n"
        "----------  ----------\nHeparin     HIT\n\nEdoxaban    Bleeding\n\n"
        "Dabigatran  Bleeding\n----------  ----------\n\nAfter.\n"
    ),
    "a table straight under yaml that holds a blank line": (
        "Intro.\n\n---\ntitle: x\n\nsubtitle: y\n---\n----------  ----------\n"
        "Warfarin    Bleeding\n\nApixaban    Bleeding\n\nHeparin     HIT\n"
        "----------  ----------\n\nAfter.\n"
    ),
    **{
        f"a span taken for a table, ending in a headed table, after {name}": (
            f"Intro.\n\n{before}\n\nTable: Signals.\n\n---------- ----------\n"
            " Drug      Signal\n---------- ----------\nWarfarin   Bleeding\n\n"
            "Apixaban   Bleeding\n\nHeparin    HIT\n---------- ----------\n\nAfter.\n"
        )
        for name, before in (
            ("a line block", "|x| was large.\n----------  ----------\nText."),
            ("a line of dots", "Text\n...\n----------  ----------\nMore."),
            (
                "a trailing comment",
                "Results <!-- to check -->\n-----------------------------\nWe found three signals.",
            ),
            ("an arrow", "The flow was A -->\n----------  ----------\nx  y"),
            ("two plus signs", "Text\n++\n----------\nMore."),
        )
    },
    **{
        f"a span taken for a table, ending in a table under code, after {name}": (
            f"Intro.\n\n{before}\n\n```r\nx <- 1\n\ny <- 2\n```\n---------- ----------\n"
            " Drug      Signal\n---------- ----------\nWarfarin   Bleeding\n\n"
            "Apixaban   Bleeding\n\nHeparin    HIT\n---------- ----------\n\nAfter.\n"
        )
        for name, before in (
            ("a line block", "|x| was large.\n----------  ----------\nText."),
            ("a line of dots", "Text\n...\n----------  ----------\nMore."),
            ("an arrow", "The flow was A -->\n----------  ----------\nx  y"),
        )
    },
    # Under these pandoc opens no table, and the rows are paragraphs.
    **{
        f"a line of dashes straight under {name}": (
            f"Intro.\n\n{above}\n{rule}\nWarfarin    Bleeding\n\n"
            f"Apixaban    Bleeding\n\nHeparin     HIT\n{rule}\n\nAfter.\n"
        )
        for name, above, rule in (
            ("prose", "Some text.", "----------  ----------"),
            ("prose holding a pipe", "P(A|B) was high.", "----------  ----------"),
            ("a list item", "- item", "----------  ----------"),
            ("a block quote", "> quoted", "----------  ----------"),
            ("a definition", "Term\n:   definition", "----------  ----------"),
            ("a caption", "Table: Signals.", "----------  ----------"),
            ("a TeX command", "\\newpage", "----------  ----------"),
            ("an image", "![Figure](f.png)", "----------  ----------"),
            ("a reference definition", "[a]: https://example.org", "----------  ----------"),
            ("a heading, as one run", "## Title", "----------"),
            ("a one-line comment, as one run", "<!-- a note -->", "----------"),
        )
    },
    "a top rule over a line holding only a no-break space": (
        "Intro.\n\n----------  ----------\n\N{NO-BREAK SPACE}\n----------  ----------\n"
        "Warfarin    Bleeding\n\nApixaban    Bleeding\n\nHeparin     HIT\n"
        "----------  ----------\n\nAfter.\n"
    ),
    "a header underline over a line holding only a no-break space": (
        "Intro.\n\n-------------------\n Drug     Signal\n--------  --------\n \n"
        "Warfarin  Bleeding\n\nApixaban  Bleeding\n\nHeparin   HIT\n-------------------\n\n"
        "After.\n"
    ),
    "a rule over text, then a line of two dashes": (
        "Intro.\n\n---\nText under.\n\nPara A.\n\n--\n\nPara B.\n"
    ),
    "yaml longer than four thousand characters": (
        "Intro.\n\n---\ntitle: x\nabstract: |\n  "
        + "\n\n  ".join(["word " * 300] * 4)
        + "\n...\n\nAfter.\n"
    ),
    "yaml closed in its own block, then prose and a setext heading": (
        "Intro.\n\n---\ntitle: x\n...\n\nPara one.\n\nPara two.\n\nMethods\n-------\n\nP3.\n"
    ),
    "a table whose header has a colon, with a row of dots": (
        "Before.\n\n---\nRatio (a:b)    Value\n-------------- -----\nFirst          1.2\n\n"
        "Second         2.3\n...\n\nThird          3.4\n\nFourth         4.5\n"
        "--------------------\n\nAfter.\n"
    ),
    "a table whose header starts with a hash, with a row of dots": (
        "Before.\n\n---\n# of reports   Value\n-------------- -----\nFirst          1.2\n\n"
        "Second         2.3\n...\n\nThird          3.4\n\nFourth         4.5\n"
        "--------------------\n\nAfter.\n"
    ),
    "yaml block opening on a comment": (
        "Before.\n\n---\n# a comment\nkey: value\n\nother: value\n...\n\nAfter.\n"
    ),
    "yaml block opening on a quoted key": (
        'Before.\n\n---\n"key": value\n\nother: value\n...\n\nAfter.\n'
    ),
    "yaml block whose first key is table": (
        "Before.\n\n---\ntable: x\nabstract: |\n  a\n\n  b\n...\n\nAfter.\n"
    ),
    "multiline table with a row reading dots": (
        "Before.\n\n"
        "---------- ----------\n Drug      Signal\n---------- ----------\nWarfarin   Bleeding\n"
        "            ...\n\nApixaban   Bleeding\n\nHeparin    HIT\n---------- ----------\n\n"
        "After.\n"
    ),
    "multiline table with a caption and no space after the colon": (
        "Before.\n\n"
        "---------- ----------\n Drug      Signal\n---------- ----------\nWarfarin   Bleeding\n\n"
        "Apixaban   Bleeding\n\nHeparin    HIT\n---------- ----------\n:Caption.\n\nAfter.\n"
    ),
    "one-row table with its caption straight under it, then prose": (
        "---------- ----------\n Drug      Signal\n---------- ----------\nWarfarin   Bleeding\n"
        "---------- ----------\nTable: One row.\n\nP1.\n\nP2.\n\nMethods\n-------\n\nP3.\n"
    ),
    "a comment opened in the block where a fence closes": (
        f"{FENCE}\ncode\n\nmore\n{FENCE}\ntext <!-- two\n\ninside two\n\n-->\n\nAfter.\n"
    ),
    "example list without parentheses": "@good. second\n",
    "example list closed by a parenthesis": "@k) reported\n",
    "a capital and a period alone": "A.\n",
    "a capital and a period, then a line": "C.\nmore text\n",
    "a word made of roman letters": "dim. lights were used.\n",
    "a valid roman numeral": "mix. up\n",
    # A note's label with a definition under it is a term and its definition, each read by
    # itself: the `<!--` in the label opens nothing, and every paragraph below is marked.
    "a comment in a note's label made a term": (
        "Doses were capped.[^cap]\n\n[^cap]: Capped per protocol <!-- check the dose\n"
        ": as agreed\n\nThe first result paragraph.\n\nA later one, closing --> it.\n\n"
        "The last.\n"
    ),
    # Unless the definition ends inside the block, at a fence or at the close of a div
    # around it: what follows is at the top level, and a comment opened there hides the
    # paragraphs below. Taken for a term's by itself, they were marked inside the comment.
    "a comment after a code fence under a note's term": (
        f"Intro.\n\n[^cap]: Capped at 40 mg\n: per protocol\n{FENCE}\ndose <- 40\n{FENCE}\n"
        "<!-- check the dose\n\nThe first result paragraph.\n\nA later one. -->\n\nThe last.\n"
    ),
    "a comment after a tilde fence under a note's term": (
        "Intro.\n\n[^cap]: Capped at 40 mg\n: per protocol\n~~~\ndose <- 40\n~~~\n"
        "<!-- check the dose\n\nThe first result paragraph.\n\nA later one. -->\n\nThe last.\n"
    ),
    "a comment after a div closed under a note's term": (
        "::: box\n\n[^cap]: Capped at 40 mg\n: per protocol\n:::\n<!-- check the dose\n\n"
        "The first result paragraph.\n\nA later one. -->\n\nThe last.\n"
    ),
    "a comment after an HTML div closed under a note's term": (
        "<div>\n\n[^cap]: Capped at 40 mg\n: per protocol\n</div>\n<!-- check the dose\n\n"
        "The first result paragraph.\n\nA later one. -->\n\nThe last.\n"
    ),
    # And at a list's start, or at the close of any tag pandoc takes for a block: a lazy
    # line of a definition ends at each, and the block after it is at the top level.
    "a comment after a list item made a heading under a note's term": (
        "Intro.\n\n[^cap]: Capped at 40 mg\n: per protocol\n1. item\n---\n"
        "<!-- check the dose\n\nThe first result paragraph.\n\nA later one. -->\n\nThe last.\n"
    ),
    "a comment after a list item under a note's term": (
        "Intro.\n\n[^cap]: Capped at 40 mg\n: per protocol\n- item\nlazy text\n: z "
        "<!-- check the dose\n\nThe first result paragraph.\n\nA later one. -->\n\nThe last.\n"
    ),
    "a comment after an ins closed under a note's term": (
        "<ins>\n\n[^cap]: Capped at 40 mg\n: per protocol\n</ins>\n<!-- check the dose\n\n"
        "The first result paragraph.\n\nA later one. -->\n\nThe last.\n"
    ),
    "a comment after a video closed under a note's term": (
        "<video>\n\n[^cap]: Capped at 40 mg\n: per protocol\n</video>\n<!-- check the dose\n\n"
        "The first result paragraph.\n\nA later one. -->\n\nThe last.\n"
    ),
}


def pandoc_ast(markdown: str) -> list:
    finished = subprocess.run(
        [PANDOC, "-f", "markdown", "-t", "json"],
        input=markdown,
        capture_output=True,
        text=True,
        encoding="utf-8",
    )
    assert finished.returncode == 0, finished.stderr
    return json.loads(finished.stdout)["blocks"]


def _is_marker(node) -> bool:
    return (
        isinstance(node, dict)
        and node.get("t") == "Span"
        and node["c"][0][0].startswith("mg-p-")
        and node["c"][1] == []
    )


def _unmarked(node):
    """The AST with the identifiers' empty spans taken out."""
    if isinstance(node, list):
        return [_unmarked(item) for item in node if not _is_marker(item)]
    if isinstance(node, dict):
        return {key: _unmarked(value) for key, value in node.items()}
    return node


def _holders(node, found: dict) -> None:
    """Each identifier, mapped to the run of inlines that carries it."""
    if isinstance(node, list):
        for item in node:
            if _is_marker(item):
                found[item["c"][0][0]] = node
            _holders(item, found)
    elif isinstance(node, dict):
        for value in node.values():
            _holders(value, found)


def pandoc_docx(markdown: str, output: Path) -> Path:
    finished = subprocess.run(
        [PANDOC, "-f", "markdown", "-o", str(output)],
        input=markdown,
        capture_output=True,
        text=True,
        encoding="utf-8",
    )
    assert finished.returncode == 0, finished.stderr
    return output


def word_paragraphs(document: Path) -> list[str]:
    """The text of every block in the body, read by the reader `import` uses. A table is
    one block, and reads as the marker `<table>` so that it cannot pass for a paragraph."""
    from manuscript_guard.roundtrip import read_blocks

    return ["<table>" if block.table else block.text for block in read_blocks(document)]


@pytest.mark.parametrize("name", sorted(TAGGING))
def test_an_identifier_marks_a_whole_paragraph_and_changes_nothing(
    name: str, tmp_path: Path
) -> None:
    """Two things, both about what pandoc makes of the marked source.

    The marker must change nothing but itself. In front of a list it did: pandoc read
    `[]{#mg-p-...}- item one` as a paragraph, and the document printed the list as one
    run-on line with its dashes in it.

    And the Word paragraph carrying it must be the whole of the block it names, because
    `import` splices that paragraph's text over the block. A marker in a pipe table's first
    cell changes nothing pandoc reads, and a co-author's edit to that cell would have
    replaced the table. Asked of both pandoc's reader and the .docx, because each misses
    what the other sees: display math is inside one paragraph to the reader and gets a
    paragraph of its own from the Word writer, while a LaTeX environment after the first
    line is a separate block to the reader and simply absent from the .docx.
    """
    from manuscript_guard.roundtrip import paragraph_text, tag

    markdown = TAGGING[name]
    tagged = tag(markdown, "main.md")
    ast = pandoc_ast(tagged)
    assert _unmarked(ast) == pandoc_ast(markdown), f"{name}: the marker changed {tagged!r}"

    held: dict = {}
    _holders(ast, held)
    written = re.findall(r"\[\]\{#(mg-p-[^}]+)\}", tagged)
    assert set(held) == set(written), f"{name}: a marker reached no paragraph in {tagged!r}"
    if not written:
        return

    returned = paragraph_text(pandoc_docx(tagged, tmp_path / "tagged.docx"))
    pieces = re.split(r"\n\s*\n", tagged)
    # A footnote or a link resolves against definitions anywhere in the document, so a
    # paragraph read on its own is read with them. Not with a line of dashes under one: over
    # it the definition is a simple table's header, which would come back as a table. Nor a
    # label with a definition list's `:` or `~` under it, which makes it a term that prints.
    definitions = "\n\n".join(
        re.split(r"\n(?= {0,3}-+(?:[ \t]+-+)*[ \t]*(?:\n|$))", p)[0]
        for p in pieces
        if re.match(r" {0,3}\[[^\]]+\]:", p)
        and not re.match(r"[^\n]*\n {0,3}[:~](?:[ \t]|\n|$)", p)
    )
    for index, piece in enumerate(pieces):
        marker = re.search(r"\[\]\{#(mg-p-[^}]+)\}", piece)
        if marker is None:
            continue
        # From the marker on: under a heading or a link's definition it marks the paragraph
        # after them, and that paragraph is what must be whole.
        source = piece[marker.end() :] + "\n\n" + definitions
        read = pandoc_ast(source)
        assert [block["t"] for block in read] in (["Para"], ["Plain"]), (
            f"{name}: {piece!r} is marked and pandoc reads it as {[b['t'] for b in read]}"
        )
        assert _unmarked(held[marker.group(1)]) == read[0]["c"], (
            f"{name}: the marked paragraph holds only part of {piece!r}"
        )
        written_out = word_paragraphs(pandoc_docx(source, tmp_path / f"alone-{index}.docx"))
        assert len(written_out) == 1, (
            f"{name}: {piece!r} is marked and is {len(written_out)} paragraphs in Word"
        )
        assert returned.get(marker.group(1)) == written_out[0], (
            f"{name}: the marked Word paragraph holds only part of {piece!r}"
        )


#: Every HTML5 element, some from before it that pandoc still knows, the DocBook and EPUB block
#: tags pandoc's reader knows too (its `TagCategories.hs`), and names it does not know.
HTML_NAMES = (
    "a", "abbr", "address", "area", "article", "aside", "audio", "b", "base", "bdi", "bdo",
    "blockquote", "body", "br", "button", "canvas", "caption", "cite", "code", "col", "colgroup",
    "data", "datalist", "dd", "del", "details", "dfn", "dialog", "div", "dl", "dt", "em", "embed",
    "fieldset", "figcaption", "figure", "footer", "form", "h1", "h2", "h3", "h4", "h5", "h6",
    "head", "header", "hgroup", "hr", "html", "i", "iframe", "img", "input", "ins", "kbd", "label",
    "legend", "li", "link", "main", "map", "mark", "menu", "meta", "meter", "nav", "noscript",
    "object", "ol", "optgroup", "option", "output", "p", "param", "picture", "pre", "progress",
    "q", "rp", "rt", "ruby", "s", "samp", "script", "search", "section", "select", "slot", "small",
    "source", "span", "strong", "style", "sub", "summary", "sup", "table", "tbody", "td",
    "template", "textarea", "tfoot", "th", "thead", "time", "title", "tr", "track", "u", "ul",
    "var", "video", "wbr", "center", "font", "strike", "tt", "dir", "frame", "frameset",
    "noframes", "isindex", "marquee", "Div", "SECTION", "LLOQ", "LOQ", "foo", "custom-el",
    "applet", "svg",
    "calloutlist", "bibliolist", "glosslist", "itemizedlist", "orderedlist", "segmentedlist",
    "simplelist", "variablelist", "caution", "important", "note", "tip", "warning",
    "literallayout", "programlisting", "programlistingco", "screen", "screenco", "screenshot",
    "synopsis", "example", "informalexample", "informalfigure", "informaltable", "para",
    "simpara", "formalpara", "equation", "informalequation", "mediaobject", "qandaset",
    "procedure", "task", "cmdsynopsis", "funcsynopsis", "classsynopsis", "epigraph", "msgset",
    "sidebar", "case", "switch", "default",
)


@pytest.mark.parametrize("name", HTML_NAMES)
@pytest.mark.parametrize("where", ["mid-line", "opening"])
def test_a_tag_ends_a_paragraph_exactly_when_pandoc_ends_it(name: str, where: str) -> None:
    """`_untagged` took any tag it did not know for a block, so "Concentrations <LLOQ and
    >ULOQ were excluded." went without an identifier, though pandoc reads a tag it does not
    know as inline and the sentence as one paragraph. The lists are measured, not recalled:
    this asks pandoc about every name, where it stands."""
    from manuscript_guard.roundtrip import _untagged

    block = f"Text <{name}>x</{name}> more." if where == "mid-line" else f"<{name}>x</{name}> more."
    one_paragraph = [b["t"] for b in pandoc_ast(block + "\n")] == ["Para"]
    assert _untagged(block) != one_paragraph, (
        f"pandoc reads {block!r} as {'one paragraph' if one_paragraph else 'more than one'}"
    )


# ---------------------------------------------------------------- footnote definitions

# Each word is a token, `wN`, so what lands in pandoc's note can be told from what does not.
FOOTNOTE_CASES = {
    "one line": "Text.[^n]\n\n[^n]: w1 w2\n\nw3\n",
    "lazy lines": "Text.[^n]\n\n[^n]: w1\nw2\nw3\n\nw4\n",
    "indented paragraph": "Text.[^n]\n\n[^n]: w1\n\n    w2\n\nw3\n",
    "tabbed paragraph": "Text.[^n]\n\n[^n]: w1\n\n\tw2\n\n   w3\n",
    "three spaces": "Text.[^n]\n\n[^n]: w1\n\n   w2\n",
    "two notes": "Text.[^n] and[^m]\n\n[^n]: w1\n[^m]: w2\nw3\n\nw4\n",
    "heading under": "Text.[^n]\n\n[^n]: w1\n# w2\n\nw3\n",
    "quote under": "Text.[^n]\n\n[^n]: w1\n> w2\n\nw3\n",
    "list under": "Text.[^n]\n\n[^n]: w1\n- w2\n\nw3\n",
    "fence under": "Text.[^n]\n\n[^n]: w1\n```\nw2\n```\n\nw3\n",
    "indented then margin": "Text.[^n]\n\n[^n]: w1\n\n    w2\nw3\n\nw4\n",
    "many blank lines": "Text.[^n]\n\n[^n]: w1\n\n\n\n    w2\n\n\nw3\n",
    "defined first": "[^n]: w1\n\nw2 Text.[^n]\n",
    "empty then indented": "Text.[^n]\n\n[^n]:\n    w1\n\nw2\n",
}


def _note_words(node, inside: bool, out: set[str]) -> None:
    if isinstance(node, list):
        for item in node:
            _note_words(item, inside, out)
    elif isinstance(node, dict):
        if node.get("t") == "Str" and inside:
            out.update(re.findall(r"w\d+", node["c"]))
        _note_words(node.get("c"), inside or node.get("t") == "Note", out)


@pytest.mark.parametrize("name", list(FOOTNOTE_CASES))
def test_a_footnote_s_text_ends_no_later_than_pandoc_s(name: str) -> None:
    """For plain notes, at the margin after a blank line, the gates' reading of a note's
    text stays inside pandoc's note. Where the gates misread one it matters less than it
    did: a number is judged where it stands as well as at each reference, so reading past
    the note only adds a section it must pass in (see `chains_at`)."""
    from manuscript_guard.text.sections import footnote_index

    text = FOOTNOTE_CASES[name]
    read = json.loads(
        subprocess.run(
            [PANDOC, "-f", "markdown", "-t", "json"],
            input=text.encode("utf-8"),
            capture_output=True,
            check=True,
        ).stdout
    )
    pandoc: set[str] = set()
    _note_words(read["blocks"], False, pandoc)
    ours = {
        word
        for note in footnote_index(text)
        for word in re.findall(r"w\d+", text[note.start : note.end])
    }
    assert ours <= pandoc, (ours - pandoc, pandoc)


# Where an `@` opens a citation and where it is an e-mail address's. `check` read the host of
# an address in a mailto link, `[name@gmail.com](mailto:...)`, and of one in a span, as a key
# that matched nothing in the library, and failed a submission on each. A key glued to the
# word before it is no citation to pandoc, in a group or out of one.
CITATION_CASES = {
    "an address in a mailto link": "[*first.last@gmail.com*](mailto:first.last@gmail.com)\n",
    "an address in a span": "1\\. [Research Centre. someone@centre.org.gt]{.mark}\n",
    "an address in brackets": "Write to [first.last@example.org].\n",
    "an address in text": "Write to someone@centre.org.gt today.\n",
    "an autolinked address": "Write to <someone@example.org>.\n",
    "an address before a key": "As shown [someone@example.org; @smith2020].\n",
    "an address after a key": "As shown [@smith2020; someone@example.org].\n",
    "an address in a group's prefix": "As shown [see a@b.org; @smith2020, p. 4].\n",
    "a key after a digit": "[2020@smith] and 2020@jones\n",
    "a key after a letter not in English": "[\N{LATIN SMALL LETTER E WITH ACUTE}@smith]\n",
    "a key after a full stop": "[x.@smith] and x.@jones\n",
    "a key after an ellipsis": "[x...@smith]\n",
    "a key after an ellipsis and a full stop": "[x....@smith] and x.....@jones\n",
    "a key after two full stops": "[x..@smith]\n",
    "a key after two ellipses and two full stops": "x........@jones\n",
    "a key after two ellipses": "[x......@smith] and ......@jones\n",
    "a key after two ellipses and a full stop": "x.......@smith\n",
    "a key after a hyphen": "[x-@smith] and x-@jones\n",
    "a key after other signs": "[(@smith)], [x;@jones], x/@doe and x)@roe\n",
    "a key after a space": "[see @smith2020, p. 4] and @jones2019 said\n",
    "a suppressed key": "[-@smith2020]\n",
    "a key after an underscore in a group": "[see_@smith2020]\n",
    # Identifier keys (DESIGN.md, "A work cited by its identifier is looked up, and its entry
    # written from the answer"), plain and in pandoc's braces.
    "a DOI key": "[@doi:10.1038/nature12373] and @doi:10.1038/nature12373.\n",
    "a key of each identifier": "[@pmid:15317031; @arxiv:1706.03762v1; "
    "@isbn:978-0-262-03384-8; -@DOI:10.1/X] and @arxiv:hep-th/9901001, said\n",
    "a DOI key cut at a bracket": "[@doi:10.1016/S0140-6736(20)30183-5] and "
    "@doi:10.1016/S0140-6736(20)30183-5 said (see @doi:10.1/x(1)2).\n",
    "a braced DOI key": "[@{doi:10.1016/S0140-6736(20)30183-5}] and "
    "@{doi:10.1016/S0140-6736(20)30183-5} said\n",
    "a braced SICI DOI key": "[see @{doi:10.1002/(SICI)1097-0258(19980430)17:8<857::"
    "AID-SIM777>3.0.CO;2-E}, p. 4]\n",
    "a braced key with a stop in it": "[-@{doi:10.1/x.}] and @{doi:10.1/y}.\n",
    "a braced key with a brace in it": "[@{a{b}c}] and @{d{e}}\n",
    "a braced key with a space in it": "[@{a b}] and @{c d}\n",
    "a braced key glued to a word": "name@{x} and [name@{y}]\n",
    "a braced key and a suffix": "[@{doi:10.1/x}x] and [@{doi:10.1/y}, p. 4]\n",
    "a DOI key cut at a semicolon": "[@doi:10.1002/x.CO;2-E] and @doi:10.1002/x.CO;2-E said\n",
    "a DOI key and a locator glued to it": "As @doi:10.1038/x[p. 4] and @doi:10.1/x(1)2[p. 4]\n",
    "a DOI key and a footnote glued to it": "As @doi:10.1038/x[^2] showed.\n\n[^2]: A note.\n",
    "a DOI key holding a square bracket": "A claim [@doi:10.1234/y[1]2].\n",
}


def _cited(node, out: list[str]) -> None:
    if isinstance(node, list):
        for item in node:
            _cited(item, out)
    elif isinstance(node, dict):
        if node.get("t") == "Cite":
            out.extend(citation["citationId"] for citation in node["c"][0])
        for value in node.values():
            _cited(value, out)


@pytest.mark.parametrize("name", list(CITATION_CASES))
def test_the_toolkit_reads_the_citations_pandoc_reads(name: str) -> None:
    from manuscript_guard.zotero.citations import find_citations

    text = CITATION_CASES[name]
    pandoc: list[str] = []
    _cited(pandoc_ast(text), pandoc)
    ours = [use.citekey for use in find_citations(text, Path("main.md"))]
    assert sorted(ours) == sorted(pandoc)


@pytest.mark.parametrize(
    ("text", "ours", "theirs"),
    [
        ("x_@smith\n", [], ["smith"]),
        ("`x`@smith\n", [], ["smith"]),
        ("x" + "." * 14 + "@jones\n", [], []),
        ("x" + "." * 15 + "@jones\n", ["jones"], ["jones"]),
        ("x" + "." * 16 + "@jones\n", ["jones"], []),
        ("x" + "." * 31 + "@jones\n", ["jones"], []),
    ],
    ids=["underscore", "backquote", "fourteen-dots", "fifteen-dots", "sixteen-dots",
         "thirty-one-dots"],
)  # fmt: skip
def test_a_narrative_key_after_an_underscore_or_a_backquote_is_not_read(
    text: str, ours: list[str], theirs: list[str]
) -> None:
    """A known gap (DESIGN.md, Known gaps, "A narrative key after an underscore or a
    backquote is not read"): pandoc cites `@key` in `x_@key` and in `` `x`@key `` and the
    toolkit reads neither; and a run of more than fourteen dots is read as ellipses whatever
    its length, where pandoc reads a key after it only when the dots are whole ellipses."""
    from manuscript_guard.zotero.citations import find_citations

    pandoc: list[str] = []
    _cited(pandoc_ast(text), pandoc)
    assert [use.citekey for use in find_citations(text, Path("main.md"))] == ours
    assert pandoc == theirs


@pytest.mark.parametrize(
    ("text", "ours", "theirs"),
    [
        ("[@{doi:10.1/a]b}]\n", [], ["doi:10.1/a]b"]),
        ("[@{a{b{c}}}] and @{d{e{f}}}\n", [], ["a{b{c}}", "d{e{f}}"]),
    ],
    ids=["closing-bracket", "braces-two-deep"],
)  # fmt: skip
def test_a_braced_key_holding_a_closing_bracket_or_braces_two_deep_is_not_read(
    text: str, ours: list[str], theirs: list[str]
) -> None:
    """A known gap (DESIGN.md, Known gaps, "A braced key holding a closing bracket in a group,
    or braces two deep, is not read"): pandoc reads a braced key to its closing brace, a `]`
    in a group and braces inside braces included, and the toolkit ends a group at its first
    `]` and reads braces one deep."""
    from manuscript_guard.zotero.citations import find_citations

    pandoc: list[str] = []
    _cited(pandoc_ast(text), pandoc)
    assert [use.citekey for use in find_citations(text, Path("main.md"))] == ours
    assert pandoc == theirs


@pytest.mark.parametrize(
    ("text", "ours", "theirs"),
    [
        ("Did @smith2020? say\n", ["smith2020?"], ["smith2020"]),
        ("see @smith- and\n", ["smith-"], ["smith"]),
        ("as @doi:10.1/x/ said\n", ["doi:10.1/x/"], ["doi:10.1/x"]),
        ("[@doi:10.1002/(SICI)1]\n", ["doi:10.1002/"], ["doi:10.1002"]),
    ],
    ids=["question-mark", "hyphen", "slash", "slash-before-a-bracket"],
)  # fmt: skip
def test_a_plain_key_ends_after_a_mark_pandoc_leaves_out(
    text: str, ours: list[str], theirs: list[str]
) -> None:
    """A known gap (DESIGN.md, Known gaps, "A plain key ends after a mark pandoc leaves
    out"): pandoc takes a mark other than a letter, a digit or `_` into a plain key only
    before one of those, and the toolkit takes any mark a key may hold but a stop, a comma,
    a semicolon or a colon, so it reads `@smith2020?` as the key `smith2020?`."""
    from manuscript_guard.zotero.citations import find_citations

    pandoc: list[str] = []
    _cited(pandoc_ast(text), pandoc)
    assert [use.citekey for use in find_citations(text, Path("main.md"))] == ours
    assert pandoc == theirs


# ------------------------------------------------------- a tag made of a `<` and a `>`

#: What may stand between `<LLOQ` and `>ULOQ` in a paragraph, alone or two together: words,
#: values and signs a paragraph holds, each read by pandoc as an attribute's name, a value,
#: or neither. `import` asks `roundtrip._pandoc_tags` whether a merge made a tag of the
#: source's `<` and `>`, with the values in (KG410.3 of the Known-gaps triage).
TAG_PIECES = (
    "in", "plasma", "2", "3.84", "mg/L", "a,", "(x)", "x=y", 'x="y"', "x='y'", "x=", "=",
    "/", "a.b", "a-b", "a_b", "a:b", "µg", "été", 'x=a"b', "x=a'b", "x=a<b",
    "x=a`b", "&", "&amp;", "\\", 'x="a"b', "x=5", "5=x", "a/", "/a", "x =y", "x= y", "-a",
    "_a", ":a", "a b", "x=a=b", "x=\\", "[@k]", "@k", "a;", "<b", "x=<", "aB9",
)  # fmt: skip
#: Openers pandoc reads otherwise: a closing tag and a processing instruction take anything
#: up to the next `>`, `<!x` is text, and a `/` with no `>` after it separates attributes.
TAG_OPENERS = ("<LLOQ", "</x", "<?x", "<!x", "<x/", "<µg", "<a.b")
TAG_SHAPES = sorted(
    {f"Samples {opener} {piece} and >ULOQ were redone.\n"
     for opener in TAG_OPENERS for piece in ("in", "2", "(see)")}
    | {f"Samples <LLOQ {piece} and >ULOQ were redone.\n" for piece in TAG_PIECES}
    | {f"Samples <LLOQ {one} {other} and >ULOQ were redone.\n"
       for one, other in zip(TAG_PIECES, TAG_PIECES[7:] + TAG_PIECES[:7], strict=True)}
    | {"Samples <LLOQ in\nplasma and\n>ULOQ were redone.\n", "a<b c>d and more.\n",
       "Samples `<LLOQ` in and >ULOQ were redone.\n", "Samples \\<LLOQ in and >ULOQ.\n",
       "Samples <!-- in and --> were redone.\n", "Samples <https://e.org/x> and >ULOQ.\n"}
)  # fmt: skip


def _raw(node, out: list[str]) -> None:
    if isinstance(node, list):
        for item in node:
            _raw(item, out)
    elif isinstance(node, dict):
        if node.get("t") == "RawInline" and node["c"][0] == "html":
            out.append(node["c"][1])
        for value in node.values():
            _raw(value, out)


@pytest.mark.parametrize("text", TAG_SHAPES)
def test_the_merge_reads_the_tags_pandoc_reads(text: str) -> None:
    """Pandoc reads a tag where its name is a name and, in an opening tag, each attribute's
    is too; a value may hold anything. The toolkit's own pattern of a tag is stricter, which
    is why the merge's read-back passed `<LLOQ in mg/L at Caen and >` and pandoc deleted it.
    Each tag pandoc reads in these paragraphs is one the merge reads, and no other."""
    from manuscript_guard.roundtrip import _pandoc_tags

    pandoc: list[str] = []
    _raw(pandoc_ast(text), pandoc)
    ours = [tag for tag in _pandoc_tags(text) if not tag.endswith("...")]
    # Pandoc reads a comment as raw HTML too; an end tag it reads as written.
    assert [" ".join(tag.split()) for tag in ours] == [" ".join(tag.split()) for tag in pandoc]


@pytest.mark.parametrize(
    ("ending", "runs_on"),
    [
        pytest.param("were set to low x=", True, id="an-equals"),
        pytest.param("were set to label='low", True, id="an-open-quote"),
        pytest.param("were set to </x", True, id="a-closing-tag"),
        pytest.param("were set to low", False, id="between-attributes"),
        pytest.param("were set to low x=y", False, id="after-a-value"),
    ],
)
def test_a_tag_open_at_a_paragraph_s_end_is_read_as_pandoc_carries_it_on(
    ending: str, runs_on: bool
) -> None:
    """TagSoup reads on past a paragraph's end. The next paragraph opens with its
    identifier, which is no attribute's name, so a tag open between attributes is text; open
    after an `=`, in a quote, or as a closing tag, it takes the identifier and the words
    after it, and closes at the next paragraph's `>`. The merge refuses a rewording that
    leaves the first kind."""
    from manuscript_guard.roundtrip import _pandoc_tags

    first = f"Values <LOD in mg/L {ending}"
    # An apostrophe in the next paragraph closes a quote left open in the first; anywhere
    # else, it is no attribute's name and the tag would end there as text.
    words = "the cohort's records" if "'" in ending else "all records"
    text = f"{first}\n\n[]{{#mg-p-x-1}}Then {words} were kept >ULOQ.\n"
    raw: list[str] = []
    _raw(pandoc_ast(text), raw)
    assert any("Then" in tag for tag in raw) is runs_on, raw
    assert any(tag.endswith("...") for tag in _pandoc_tags(first)) is runs_on
