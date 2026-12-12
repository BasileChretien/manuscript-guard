"""Every program and extension outside Python that manuscript-guard can use: `PIECES`.

Each piece says what it unlocks, what happens without it, when a project needs it, and how
each system's package manager installs it. The names were read on 2026-12-11 from winget's
catalogue (`winget show`), Homebrew's (formulae.brew.sh) and Ubuntu 24.04's (Launchpad), and
the links from each vendor's own page. A piece no package manager installs, an extension a
browser's store installs or a plugin Zotero's own window takes, has a sentence and a link
instead: the person's click is the one step left.

docs/install.md prints `markdown_table()` as it is, and a test holds the two together.
"""

from __future__ import annotations

from dataclasses import dataclass

#: When a project needs a piece. Outside a project each is said as `CONDITIONS` words it.
ALWAYS = "always"
MARKDOWN = "markdown"
LATEX = "latex"
R = "r"
QUARTO = "quarto"
REPOSITORY = "repository"
OPTIONAL = "optional"
CONDITIONS = {
    ALWAYS: "every project",
    MARKDOWN: "a manuscript written in Markdown, as `init` starts one",
    LATEX: "a manuscript written in LaTeX",
    R: "an analysis written in R",
    QUARTO: "an analysis with a Quarto document (.qmd)",
    REPOSITORY: "a project kept in a git repository",
    OPTIONAL: "optional",
}

#: The systems a piece is installed on, as `sys.platform` is read (`probe.system`).
WINDOWS = "windows"
MACOS = "macos"
LINUX = "linux"
ANY = "any"

#: The Zotero Connector's pages, from https://www.zotero.org/download/ (2026-12-11).
CHROME_CONNECTOR = "https://chrome.google.com/webstore/detail/ekhagklcjbdpajgpjgmbionohlpdbjgc"
EDGE_CONNECTOR = "https://microsoftedge.microsoft.com/addons/detail/nmhdhpibnnopknkmonacoephklnflpho"
FIREFOX_CONNECTOR = "https://www.zotero.org/download/connector/dl?browser=firefox"
BETTER_BIBTEX_RELEASES = "https://github.com/retorquere/zotero-better-bibtex/releases/latest"
#: The MCP server agents use to read Zotero, from its PyPI page (2026-12-12).
ZOTERO_MCP = "https://github.com/54yyyu/zotero-mcp"


@dataclass(frozen=True)
class Piece:
    """One program or extension, and how to get it."""

    key: str
    name: str
    unlocks: str
    without: str
    when: str
    page: str
    #: winget package ids (Windows), Homebrew formulae and casks (macOS), apt packages
    #: (Debian and Ubuntu).
    winget: tuple[str, ...] = ()
    brew: tuple[str, ...] = ()
    cask: tuple[str, ...] = ()
    apt: tuple[str, ...] = ()
    #: What a person does where no package manager can: `(system, sentence)`, `ANY` for all.
    by_hand: tuple[tuple[str, str], ...] = ()
    #: What the table says where a package manager has no name for it.
    elsewhere: str = "by hand"
    #: The name in a list of several, where `name` says more (`next`'s step); `name` if empty.
    short: str = ""

    @property
    def label(self) -> str:
        return self.short or self.name

    def by_hand_on(self, system: str) -> tuple[str, ...]:
        return tuple(said for where, said in self.by_hand if where in (ANY, system))

    def manager_names(self, manager: str) -> tuple[str, ...]:
        """The names `manager` installs this piece by: `cask` names are Homebrew's too."""
        return {"winget": self.winget, "brew": self.brew + self.cask, "apt": self.apt}.get(
            manager, ())


PIECES: tuple[Piece, ...] = (
    Piece(
        "pandoc", "pandoc",
        unlocks="`build` and `submit` write the .docx; `check` judges TeX in the text",
        without="no .docx is built; every gate still runs, and `check` says in a note that "
        "the build judges TeX in the text",
        when=MARKDOWN, page="https://pandoc.org/installing.html",
        winget=("JohnMacFarlane.Pandoc",), brew=("pandoc",), apt=("pandoc",),
    ),
    Piece(
        "latex", "LaTeX: latexmk and pdflatex", short="LaTeX",
        unlocks="`build` of a manuscript written in LaTeX, as a PDF",
        without="no PDF is built; `check` reads the manuscript all the same",
        when=LATEX, page="https://www.latex-project.org/get/",
        winget=("MiKTeX.MiKTeX",), cask=("mactex-no-gui",),
        apt=("latexmk", "texlive-latex-recommended"),
    ),
    Piece(
        "perl", "Perl",
        unlocks="latexmk, which is a Perl script",
        without="latexmk does not run, so no PDF is built",
        when=LATEX, page="https://www.perl.org/get.html",
        winget=("StrawberryPerl.StrawberryPerl",), brew=("perl",), apt=("perl",),
    ),
    Piece(
        "zotero", "Zotero",
        unlocks="live citations in the .docx, `sync-bib`, and `sync-sources` gathering each "
        "cited work's document",
        without="a build uses the committed references.bib, citation keys go unpinned, and "
        "sources are saved under literature/sources/ by hand",
        when=ALWAYS, page="https://www.zotero.org/download/",
        winget=("DigitalScholar.Zotero",), cask=("zotero",),
        by_hand=((LINUX, "Download Zotero from https://www.zotero.org/download/ , or on "
                  "Debian and Ubuntu use the zotero-deb packages that "
                  "https://www.zotero.org/support/installation names."),),
        elsewhere="zotero.org's download",
    ),
    Piece(
        "better-bibtex", "Better BibTeX for Zotero", short="Better BibTeX",
        unlocks="the link manuscript-guard reads Zotero through: every use of Zotero above "
        "needs it",
        without="as without Zotero",
        when=ALWAYS, page="https://retorque.re/zotero-better-bibtex/installation/",
        by_hand=((ANY, f"Download the latest .xpi from {BETTER_BIBTEX_RELEASES} (in Firefox, "
                  "right-click it and save it), then in Zotero open Tools > Plugins and drag "
                  "the file onto that window."),),
        elsewhere="Zotero's Plugins window",
    ),
    Piece(
        "connector", "Zotero Connector, the browser extension", short="the Zotero Connector",
        unlocks="saving a cited work's page and PDF to Zotero from the browser, which "
        "`sync-sources` then stores",
        without="each cited work's document is saved to Zotero, or to literature/sources/, "
        "by hand",
        when=ALWAYS, page="https://www.zotero.org/download/",
        by_hand=(
            (ANY, f"Chrome: {CHROME_CONNECTOR}"),
            (ANY, f"Edge: {EDGE_CONNECTOR}"),
            (ANY, f"Firefox: {FIREFOX_CONNECTOR}"),
            (MACOS, "Safari: it comes with Zotero; switch it on in Safari's settings, "
             "under Extensions."),
        ),
        elsewhere="the browser's store",
    ),
    Piece(
        "poppler", "poppler: pdftotext, pdftoppm and pdfinfo", short="poppler",
        unlocks="reading PDF sources and PDF manuscripts (`audit`, `compare`), a PDF's "
        "paragraphs for G6 and G14, and the cited page shown in a co-author's file",
        without="a PDF source is unverifiable unless pypdf reads it, a PDF manuscript is "
        "refused, and a co-author's file opens the PDF at the page instead of showing it",
        when=ALWAYS, page="https://poppler.freedesktop.org/",
        winget=("oschwartz10612.Poppler",), brew=("poppler",), apt=("poppler-utils",),
    ),
    Piece(
        "r", "R",
        unlocks="running an R analysis that publishes its results, and `verify` re-running it",
        without="an R analysis cannot publish its results; the Python emitter needs nothing "
        "more",
        when=R, page="https://cloud.r-project.org/",
        winget=("RProject.R",), cask=("r-app",), apt=("r-base",),
    ),
    Piece(
        "r-packages", "R packages jsonlite and digest, and the R emitter manuscriptguard",
        short="R's packages",
        unlocks="`mg_emitter()` in an R script",
        without="an R script cannot publish its results",
        when=R,
        page="https://github.com/BasileChretien/manuscript-guard/blob/main/docs/install.md",
        elsewhere="R itself",
    ),
    Piece(
        "quarto", "Quarto",
        unlocks="`verify` re-running a Quarto document",
        without="`verify` cannot re-run a .qmd",
        when=QUARTO, page="https://quarto.org/docs/get-started/",
        winget=("Posit.Quarto",), cask=("quarto",),
        by_hand=((LINUX, "Download Quarto from https://quarto.org/docs/get-started/ ."),),
        elsewhere="quarto.org's download",
    ),
    Piece(
        "git", "git",
        unlocks="the project's history: the vault's runs, the scripts sent, `impact`, and "
        "`setup`'s repository",
        without="those say they need git; nothing else changes",
        when=REPOSITORY, page="https://git-scm.com/downloads",
        winget=("Git.Git",), brew=("git",), apt=("git",),
    ),
    Piece(
        "pypdf", "pypdf (a Python package)", short="pypdf",
        unlocks="reading PDF sources where poppler is not installed",
        without="with poppler, nothing; without it, PDF sources are unverifiable",
        when=OPTIONAL, page="https://pypi.org/project/pypdf/",
        by_hand=((ANY, "python -m pip install pypdf"),),
        elsewhere="`pip install pypdf`",
    ),
    Piece(
        "model", "a model provider's API key, or Ollama", short="a model's key or Ollama",
        unlocks="`review --run` sending a review panel's remits to the models",
        without="the panel is read by people or an agent, each reading filed with "
        "`review --record`",
        when=OPTIONAL, page="https://ollama.com/download",
        winget=("Ollama.Ollama",), brew=("ollama",),
        by_hand=((LINUX, "curl -fsSL https://ollama.com/install.sh | sh (from "
                  "https://ollama.com/download)"),),
        elsewhere="Ollama's script",
    ),
    Piece(
        "zotero-mcp", "the Zotero MCP server (zotero-mcp-server), for agents",
        short="the Zotero MCP server",
        unlocks="an agent searching and reading your Zotero library itself, beside "
        "manuscript-guard's own commands",
        without="nothing in manuscript-guard changes: it reads Zotero through Better BibTeX",
        when=OPTIONAL, page=ZOTERO_MCP,
        by_hand=((ANY, f"uv tool install zotero-mcp-server, then zotero-mcp setup (uv is at "
                  f"https://docs.astral.sh/uv/; the server's page is {ZOTERO_MCP})"),),
        elsewhere="`uv tool install zotero-mcp-server`",
    ),
)

BY_KEY = {piece.key: piece for piece in PIECES}


def markdown_table() -> str:
    """The table docs/install.md prints: each piece, when it is needed, and its names."""

    def cell(names: tuple[str, ...], piece: Piece) -> str:
        return ", ".join(f"`{name}`" for name in names) or piece.elsewhere

    rows = ["| | Needed by | Windows (winget) | macOS (Homebrew) | Debian, Ubuntu (apt) |",
            "|---|---|---|---|---|"]  # fmt: skip
    for piece in PIECES:
        brew = cell(piece.brew, piece) if not piece.cask else ", ".join(
            [*(f"`{name}`" for name in piece.brew), *(f"`--cask {name}`" for name in piece.cask)])
        rows.append(f"| **{piece.name}** | {CONDITIONS[piece.when]} | "
                    f"{cell(piece.winget, piece)} | {brew} | {cell(piece.apt, piece)} |")
    return "\n".join(rows) + "\n"
