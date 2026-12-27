"""The names in a LaTeX text that begin as one of another computer does, `//computer/share`, where
TeX could take each for a file.

By form alone, and by no list of the commands that open a file: a class, a package, a listing, a
table's data and a command of the paper's own each take one, and a list would always lack some. So
a name counts wherever it is, or begins, what a command takes: `{//computer/a}`, one of a list
(`{a,//computer/b}`), the value of a key (`[config=//computer/a]`), what is in quotes there, and
what follows `\\input` with no braces. A definition's body counts as any text does, since what it
holds is opened where the command is used, and so does what follows a place the reader stopped at.

It is no file in a comment, in `\\verb`, `verbatim` or `comment`, in an address (`\\url`, `\\href`),
in running text, nor in what a command only prints (`PRINTED`): a paper may say in `\\texttt` where
its data are. Of 744 LaTeX files of real papers none holds a name this counts (2026-12-27).

What a name TeX puts together would open is not seen: Known gaps, "TeX opens a file on another
computer whose name it puts together".
"""

from __future__ import annotations

import re

#: The commands that print what they take, or link to it, and open nothing: an algorithm's
#: comments, `\\tcp{//reset}`, and an address whose command says `https:`, as Eurographics' does.
PRINTED = frozenset({
    "url", "nolinkurl", "path", "href", "hyperref", "hyperlink", "hypertarget", "texttt",
    "textit", "textbf", "textsf", "textsc", "textrm", "textsl", "textmd", "textup",
    "textnormal", "emph", "underline", "text", "mbox", "fbox", "enquote", "textcolor",
    "colorbox", "footnote", "footnotetext", "caption", "captionof", "title", "author",
    "date", "thanks", "part", "chapter", "section", "subsection", "subsubsection",
    "paragraph", "subparagraph", "item", "code", "lstinline", "mintinline", "verb",
    "passthrough", "tcp", "tcc", "Comment", "COMMENT", "http", "https", "ftp", "httpAddr",
    "httpsAddr", "ftpAddr",
})  # fmt: skip
#: pandoc's commands for the parts of a code block it colours, `\\StringTok{"//computer/a.csv"}`.
_COLOURED = "Tok"
#: The commands that take a file's name with no braces, `\\font\\x=name` and `\\openin1=name` too.
_BARE = frozenset({"input", "@input", "@@input", "font", "openin", "XeTeXpicfile", "XeTeXpdffile"})
#: Whether a text can hold such a name at all: most hold none, and are read no further.
_SLASHES = re.compile(r"(?<![:/])/(?:\{\}|\"){0,4}/[\w?.]")
#: Such a name, from where it could begin: past spaces and quotes, two slashes, between which a
#: pair of braces or a quote counts for nothing (`other_computers.py`), and the computer, then a
#: slash. None is `{/}{/}`, natbib's punctuation, nor `{//#1/}`. Each part has a length, so that a
#: text of quotes or of slashes is read once.
_COMPUTER = r"\s*(?:[\"'`]{1,4}\s*)?(?P<name>/(?:\{\}|\"){0,4}/[\w?.][^\s/\\,=#\"'\[\]{}]{0,255}"
_NAME = re.compile(_COMPUTER + "/)")
#: The computer alone, which a command takes whole.
_ALONE = re.compile(_COMPUTER + r")(?=[\s\"']{0,8}[}\],])")
#: The rest of the name, as it is shown.
_REST = re.compile(r"[^\s,\[\]{}\"'\\]*")
_TOKEN = re.compile(r"\\(?:(?P<word>[A-Za-z@]+)\*?|.)|[{}\[\],=(\"']", re.DOTALL)
#: What may stand between a command and what it takes: a definition's parameters, `#1`, too.
_BETWEEN = re.compile(r"[\s*#0-9]*")
#: Where TeX reads characters and no command, from where each opens; a comment is one.
_RAW = re.compile(
    r"\\begin\s*\{(?P<environment>verbatim\*?|comment)\}"
    r"|\\verb\*?(?![A-Za-z@*])(?P<verb>[^\s])"
    r"|\\(?:url|nolinkurl|path|href)(?![A-Za-z@])\s*\{[^{}\n]*\}"
    r"|\\.|(?P<comment>%[^\n]*)",
    re.DOTALL,
)


def files_named(text: str) -> list[tuple[int, int, str]]:
    """Each name of a LaTeX text that begins with a computer's, where TeX could take it for a
    file: where the command that takes it stands, where the name does, and the name as written.

    Whether that computer is another one is `other_computers.other_computer`'s to say."""
    if _SLASHES.search(text) is None:
        return []
    text = _blanked(text)
    found: dict[int, tuple[int, int, str]] = {}
    #: What is open here: the sign that opened it, and the command that takes it.
    open_here: list[tuple[str, _Command | None]] = []
    #: The command that takes what opens next, if nothing else stands between; and the one that
    #: takes a name with no braces.
    taking: _Command | None = None
    bare: _Command | None = None
    end = 0
    for token in _TOKEN.finditer(text):
        sign, at = token[0], token.start()
        if _BETWEEN.fullmatch(text, end, at) is None:
            taking = bare = None
        end = token.end()
        holder = open_here[-1][1] if open_here else None
        if sign[0] == "\\":
            word = token["word"]
            taking = (word, at) if word else None
            bare = taking if word in _BARE else bare if word else None
            _count(found, text, end, bare)
        elif sign in "{[":
            # A bracket no command takes is a bracket of the text's, `[0, 1)`, and may never close.
            if sign == "{" or taking:
                holder = taking or holder
                open_here.append((sign, holder))
                # A group no command stands right before may be one's all the same, as TikZ's
                # `table [x=a] {//computer/a.dat}` is, and no paper begins one so to print it.
                _count(found, text, end, holder or ("", at))
            taking = bare = None
        elif sign in "}]":
            taking = _closed(open_here, sign)
            bare = None
        else:
            if sign == "=":
                _count(found, text, end, bare)
            _count(found, text, end, holder)
            taking = None
    return [found[at] for at in sorted(found)]


#: A command and where it stands.
_Command = tuple[str, int]


def _count(
    found: dict[int, tuple[int, int, str]], text: str, at: int, command: _Command | None
) -> None:
    """Add to `found` the name that begins at `at`, where `command` could open it."""
    if command is None or command[0] in PRINTED or command[0].endswith(_COLOURED):
        return
    name = _NAME.match(text, at) or (_ALONE.match(text, at) if command[0] else None)
    if name is not None:
        rest = _REST.match(text, name.end())[0]
        found.setdefault(name.start("name"), (command[1], name.start("name"), name["name"] + rest))


def _closed(open_here: list[tuple[str, _Command | None]], sign: str) -> _Command | None:
    """Close what `sign` closes, and give the command that took it, which may take more: a brace
    closes the brackets left open in it, and a bracket closes nothing a brace holds."""
    if sign == "]":
        return open_here.pop()[1] if open_here and open_here[-1][0] == "[" else None
    while open_here:
        opened, command = open_here.pop()
        if opened == "{":
            return command
    return None


def _blanked(text: str) -> str:
    """`text` with what TeX reads as characters, and its comments, as spaces: read from the
    start, since a `%` in `\\verb` begins no comment, and a `\\begin{verbatim}` in a comment no
    environment."""
    out, kept, at, line_end = [], 0, 0, -1
    #: The environments that nothing closes from here on, each looked for once.
    unclosed: set[str] = set()
    while (raw := _RAW.search(text, at)) is not None:
        at, end = raw.end(), raw.end()
        if raw["environment"]:
            name = raw["environment"]
            close = -1 if name in unclosed else text.find(f"\\end{{{name}}}", at)
            if close < 0:
                unclosed.add(name)
                continue
            end = close
        elif raw["verb"]:
            if line_end < at:
                line_end = text.find("\n", at)
                line_end = len(text) if line_end < 0 else line_end
            close = text.find(raw["verb"], at, line_end)
            if close < 0:
                continue
            end = close + 1
        elif len(raw[0]) == 2 and not raw["comment"]:
            continue  # an escaped character, or the start of another command
        out += [text[kept : raw.start()], _spaces(text[raw.start() : end])]
        kept = at = end
    return "".join((*out, text[kept:]))


def _spaces(text: str) -> str:
    """`text` as spaces, its line breaks kept."""
    return re.sub(r"[^\n]", " ", text)


__all__ = ["PRINTED", "files_named"]
