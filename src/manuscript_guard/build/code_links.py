"""Links from each table, figure and bound value to the script that made it, at a commit.

With `code_links: true` in paper.yaml the build writes a "Code" link after each table and
figure it places, to the script as the repository holds it at a commit, and a page beside the
document listing every bound value, table and figure with its script, its commit and its
inputs (`code_links_page.py`). DESIGN.md, "Each figure, table and number links to the script
that made it, at its commit", has the reasons; Basile chose each on 2026-12-15.

A script is linked at a commit only where the file there is the script that ran: its digest,
line endings aside, is the one its record holds. Two commits are tried in turn, the one
recorded when it ran and the build's HEAD, and either must be on a branch of `origin` as the
last fetch saw it. The address is taken from `git remote get-url origin` for three hosts, and
only the host and the repository's path are kept: no user name, token, port or query.

No git call waits on a prompt, and every one has a limit of time. From git 2.44 on, nothing
here asks the network for anything: a partial clone's missing objects are not fetched
(`GIT_NO_LAZY_FETCH`). An older git ignores that variable and may fetch them.
"""

from __future__ import annotations

import os
import re
import subprocess
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import quote, urlsplit

from manuscript_guard.build.styles import CODE_LINK as STYLE
from manuscript_guard.digests import source_bytes_match

#: The paper.yaml setting that turns the links on.
SETTING = "code_links"
#: The attribute a figure's image carries the address in, for `figure_caption.lua`.
ATTRIBUTE = "mg-code"
#: The words of the link.
WORDS = "Code"
#: How long one git call may take.
GIT_SECONDS = 10

#: The hosts whose remotes are turned into a web address, and how each writes a file and a
#: commit after the repository's address.
_FILE = {"github.com": "blob/{sha}/{path}", "gitlab.com": "-/blob/{sha}/{path}",
         "codeberg.org": "src/commit/{sha}/{path}"}  # fmt: skip
_COMMIT = {"github.com": "commit/{sha}", "gitlab.com": "-/commit/{sha}",
           "codeberg.org": "commit/{sha}"}  # fmt: skip
#: GitLab nests groups; GitHub and Codeberg name an owner and a repository.
_NESTED = frozenset({"gitlab.com"})
#: One part of a repository's path, as the three hosts allow it.
_PART = re.compile(r"[A-Za-z0-9_.-]+")
#: A remote written as scp writes it, `git@github.com:owner/repo.git`.
_SCP = re.compile(r"(?:[^@/\s]+@)?(?P<host>[^:/\s]+):(?P<path>[^\s]+)")
#: A commit's name as a record holds it: SHA-1, or SHA-256 in a repository that uses it.
_SHA = re.compile(r"[0-9a-f]{40}|[0-9a-f]{64}")


@dataclass(frozen=True)
class Repository:
    """A repository on one of the three hosts, by its host and its path there."""

    host: str
    path: str

    @property
    def address(self) -> str:
        return f"https://{self.host}/{self.path}"

    def file(self, sha: str, path: str) -> str:
        quoted = "/".join(quote(part, safe="") for part in path.split("/"))
        return f"{self.address}/{_FILE[self.host].format(sha=sha, path=quoted)}"

    def commit(self, sha: str) -> str:
        return f"{self.address}/{_COMMIT[self.host].format(sha=sha)}"


def repository_of(remote: str) -> Repository | None:
    """The repository a remote's address names, or None where it is not on one of the three
    hosts or its path is not one they allow. Only the host and the path are kept."""
    remote = remote.strip()
    if "://" in remote:
        parts = urlsplit(remote)
        if parts.scheme.lower() not in ("https", "http", "ssh", "git", "git+ssh"):
            return None
        host, path = parts.hostname or "", parts.path
    else:
        found = _SCP.fullmatch(remote)
        if found is None:
            return None
        host, path = found["host"], found["path"]
    host = host.lower()
    if host not in _FILE:
        return None
    path = path.strip("/")
    if path.endswith(".git"):
        path = path[: -len(".git")].rstrip("/")
    names = path.split("/")
    if len(names) < 2 or (len(names) > 2 and host not in _NESTED):
        return None
    if any(not _PART.fullmatch(name) or set(name) == {"."} for name in names):
        return None
    return Repository(host, "/".join(names))


def _followed(path: str) -> bool:
    """Whether a record's path from the project's root is one the build follows into git: a
    relative path in POSIX form with no part that climbs out or stands for the folder."""
    if not path or path.startswith("/") or "\\" in path or ":" in path:
        return False
    return all(part not in ("", ".", "..") for part in path.split("/"))


def _offline() -> dict[str, str]:
    """The environment git runs in here: no object fetched from a partial clone's remote, and
    no prompt for a password, which would hold the build until its limit (round 1 of #1116)."""
    return {**os.environ, "GIT_NO_LAZY_FETCH": "1", "GIT_TERMINAL_PROMPT": "0"}


@dataclass
class Git:
    """The git calls the links need, in the project's folder, each answered once."""

    root: Path
    _said: dict = field(default_factory=dict)

    def _run(self, *arguments: str) -> bytes | None:
        if arguments not in self._said:
            try:
                done = subprocess.run(["git", "-c", "core.fsmonitor=false", *arguments],
                                      cwd=self.root, capture_output=True, timeout=GIT_SECONDS,
                                      stdin=subprocess.DEVNULL, env=_offline(),
                                      check=False)  # fmt: skip
                self._said[arguments] = done.stdout if done.returncode == 0 else None
            except (OSError, subprocess.SubprocessError):
                self._said[arguments] = None
        return self._said[arguments]

    def _text(self, *arguments: str) -> str | None:
        said = self._run(*arguments)
        return None if said is None else said.decode("utf-8", errors="replace").strip()

    def remote(self) -> str | None:
        return self._text("remote", "get-url", "origin")

    def head(self) -> str | None:
        return self._text("rev-parse", "HEAD")

    def prefix(self) -> str | None:
        """The project's folder from the repository's root, with a slash after it, or ""."""
        return self._text("rev-parse", "--show-prefix")

    def holds(self, sha: str) -> bool:
        return self._run("cat-file", "-e", f"{sha}^{{commit}}") is not None

    def on_origin(self, sha: str) -> bool:
        said = self._text("for-each-ref", "--contains", sha, "--format=%(refname)",
                          "refs/remotes/origin")  # fmt: skip
        return bool(said)

    def blob(self, sha: str, path: str) -> bytes | None:
        return self._run("cat-file", "blob", f"{sha}:{path}")


@dataclass(frozen=True)
class Link:
    """A script linked at a commit."""

    script: str
    sha: str
    url: str
    commit_url: str


@dataclass
class Linker:
    """What links a script at a commit: the repository's address and git, or why none can."""

    git: Git
    repository: Repository | None
    #: Why no script can be linked, where none can: the same for every item.
    none: str | None = None

    def link(self, script: str, digest: str | None, recorded: object) -> Link | str:
        """The script at the first commit, of the one recorded when it ran and HEAD, that
        holds it as it ran and is on a branch of `origin`; or why there is none."""
        if self.repository is None:
            return self.none or "no remote the build can link to"
        if not digest:
            return "its record was written before scripts were digested"
        if not _followed(script):
            return f"its record names the script as {script!r}, which the build does not follow"
        prefix = self.git.prefix()
        if prefix is None:
            return "git could not say where the project is in the repository"
        reasons: list[str] = []
        tried: list[str] = []
        for sha in (recorded, self.git.head()):
            if not isinstance(sha, str) or not _SHA.fullmatch(sha) or sha in tried:
                continue
            tried.append(sha)
            reason = self._at(sha, prefix + script, digest)
            if reason is None:
                return Link(script, sha, self.repository.file(sha, prefix + script),
                            self.repository.commit(sha))  # fmt: skip
            reasons.append(reason)
        return "; ".join(reasons) if reasons else "no commit to look in"

    def _at(self, sha: str, path: str, digest: str) -> str | None:
        """Why the script is not linked at `sha`, or None where it is."""
        short = sha[:9]
        if not self.git.holds(sha):
            return f"commit {short} is not in this repository"
        if not self.git.on_origin(sha):
            return f"commit {short} is on no branch of origin"
        data = self.git.blob(sha, path)
        if data is None:
            return f"commit {short} holds no {path}"
        if not source_bytes_match(path, data, digest):
            return f"at commit {short} the script is not the one that ran"
        return None


def linker(root: Path) -> Linker:
    """The linker for the project at `root`: its repository on one of the three hosts, or
    why it has none."""
    git = Git(root)
    if git.head() is None:
        return Linker(git, None, "git finds no commit in the project's folder")
    remote = git.remote()
    if remote is None:
        return Linker(git, None, "the project's repository has no remote named origin")
    repository = repository_of(remote)
    if repository is None:
        return Linker(git, None, "origin is not on github.com, gitlab.com or codeberg.org, "
                      "or its address is not one the build reads")  # fmt: skip
    return Linker(git, repository)


def holds_a_link(markdown: str) -> bool:
    """Whether the Markdown a build hands pandoc holds a display's link to its script: a
    table's paragraph or a figure's attribute, as `assemble` writes them."""
    return f'custom-style="{STYLE}"' in markdown or f'{{{ATTRIBUTE}="' in markdown


def made_by_the_build(block) -> bool:
    """Whether a paragraph of a .docx, as `docxtext.blocks` reads it, is a link the build
    wrote: in the Code Link style, saying "Code" and nothing else, with no identifier.
    `import` leaves these out of what it compares, and the printed record leaves them out
    of what was sent. Anything else written in the style is read as any paragraph is."""
    return (block.style == STYLE.lower() and block.text == WORDS and not block.names
            and not block.kind and not block.unread)  # fmt: skip


def code_paragraph(link: Link) -> str:
    """The Markdown of the paragraph that follows a table: one link, in its own style."""
    return f'\n\n::: {{custom-style="{STYLE}"}}\n[{WORDS}]({link.url})\n:::'


@dataclass(frozen=True)
class Item:
    """One table, figure or value the build placed, and what its record says made it."""

    kind: str
    key: str
    #: Where it is bound: the source file from the manuscript's folder, and the line.
    file: str
    line: int
    supplementary: bool
    #: The script by its path from the project's root, or None where no record names one.
    script: str | None
    #: The link, or why there is none.
    link: Link | str
    #: Whether anything in the tree differed from the commit when the script ran; None
    #: where the record does not say.
    dirty: bool | None = None
    #: The inputs the fragment names, each `(path, restricted, synthetic)`.
    inputs: tuple[tuple[str, bool, bool], ...] = ()
    #: Whether the fragment was taken in by `harvest` from an output a script is declared
    #: to write, rather than written by the script as it ran.
    harvested: bool = False


@dataclass
class CodeLinks:
    """The links of one build, and the items it placed, in the order it placed them."""

    project: object
    results: object
    linker: Linker
    items: list[Item] = field(default_factory=list)
    #: Whether the items came in the order the documents print them, as a manuscript written
    #: in LaTeX gives them (`latex_code_links`); the Markdown build places each file's from
    #: its end.
    in_order: bool = False

    def table(self, key: str, file: str, line: int, supplementary: bool) -> Link | None:
        table = self.results.tables.get(key)
        return self._from_fragment("table", key, None if table is None else table.source,
                                   file, line, supplementary)  # fmt: skip

    def value(self, key: str, file: str, line: int, supplementary: bool) -> Link | None:
        value = self.results.values.get(key)
        return self._from_fragment("value", key, None if value is None else value.source,
                                   file, line, supplementary)  # fmt: skip

    def figure(self, key: str, figure: Path, file: str, line: int,
               supplementary: bool) -> Link | None:  # fmt: skip
        from manuscript_guard.contracts import Unreadable
        from manuscript_guard.render import read

        try:
            record = read(figure)
        except Unreadable:
            record = None
        if record is None:
            said = "no record of what drew it (render.record or mg_record)"
            return self._add(Item("figure", key, file, line, supplementary, None, said))
        script = self._figure_script(figure, record)
        vcs = record.get("vcs") if isinstance(record.get("vcs"), dict) else {}
        link = (self.linker.link(script, record.get("rendered_by_sha256"), vcs.get("sha"))
                if script else "its record names no script")  # fmt: skip
        dirty = vcs.get("dirty") if isinstance(vcs.get("dirty"), bool) else None
        return self._add(Item("figure", key, file, line, supplementary, script, link, dirty))

    def _figure_script(self, figure: Path, record: dict) -> str | None:
        """The script a figure's record names, by its path from the project's root: the
        path it records, or, in a record written before paths were, its name beside the
        figure, where G3 looks for it."""
        path = record.get("rendered_by_path")
        if isinstance(path, str) and path:
            return path
        named = record.get("rendered_by")
        if not isinstance(named, str) or not named or "/" in named or "\\" in named:
            return None
        try:
            return (figure.parent / named).relative_to(self.project.root).as_posix()
        except ValueError:
            return None

    def _from_fragment(self, kind: str, key: str, source: Path | None, file: str, line: int,
                       supplementary: bool) -> Link | None:  # fmt: skip
        fragment = next((f for f in self.results.fragments if source is not None
                         and Path(f.path) == Path(source)), None)  # fmt: skip
        if fragment is None:
            return self._add(Item(kind, key, file, line, supplementary, None,
                                  "no results file names it"))  # fmt: skip
        vcs = fragment.vcs if isinstance(fragment.vcs, dict) else {}
        link = self.linker.link(fragment.generated_by, fragment.generated_by_sha256,
                                vcs.get("sha"))  # fmt: skip
        dirty = vcs.get("dirty") if isinstance(vcs.get("dirty"), bool) else None
        inputs = tuple(
            (str(one.get("path")), one.get("restricted") is True, one.get("synthetic") is True)
            for one in fragment.inputs if isinstance(one, dict) and one.get("path")
        )
        return self._add(Item(kind, key, file, line, supplementary, fragment.generated_by,
                              link, dirty, inputs, fragment.harvested is not None))

    def _add(self, item: Item) -> Link | None:
        self.items.append(item)
        return item.link if isinstance(item.link, Link) else None

    def linked(self) -> int:
        return sum(isinstance(item.link, Link) for item in self.items)


def code_links(project, results) -> CodeLinks | None:
    """The links of a build of `project`, or None where `code_links` is not on or the
    journal's review is blind (`blind`)."""
    if project.setting(SETTING) is not True or blind(project):
        return None
    return CodeLinks(project, results, linker(project.root))


def latex_code_links(project, results) -> CodeLinks | None:
    """The links of a build of a manuscript written in LaTeX, for the page alone: each
    `\\mg{}` of a result, a table or a figure that TeX reads, in the order it prints them.
    Its documents carry no link (Known gaps). None where `code_links` gives none."""
    from manuscript_guard.build.latex_values import rendered_figures

    links = code_links(project, results)
    if links is None:
        return None
    links.in_order = True
    figures = rendered_figures(project)
    for supplementary in (False, True):
        for file, one in _printed_bindings(project, supplementary):
            if one.namespace == "results":
                links.value(one.key, file, one.line, supplementary)
            elif one.namespace == "table":
                links.table(one.key, file, one.line, supplementary)
            elif one.namespace == "figure":
                # The file the LaTeX build includes, as it places it.
                figure = figures.get(one.key)
                if figure is not None:
                    links.figure(one.key, figure, file, one.line, supplementary)
    return links


def _printed_bindings(project, supplementary: bool) -> list:
    """Each binding of one LaTeX document that TeX reads, with its file, in the order TeX
    prints them: not one in what TeX prints as written (a `verbatim` block), after the
    `\\endinput` its file stops at, or in a file nothing TeX reads inputs or loads as a
    package (rounds 1 and 2 of #1121). A package's bindings stand where it is loaded."""
    from manuscript_guard.deposit.bound import _printed_at
    from manuscript_guard.text.latex.structure import as_text, endinput, read_document
    from manuscript_guard.text.latex.views import bindings

    document = read_document(project.path("manuscript"), supplementary=supplementary)
    read = [source for source in document.sources if not source.loose]
    read_to = {}
    for source in read:
        stop = endinput(source)
        read_to[source.path] = len(source.text) if stop is None else stop[2]
    packages = {source.path[: -len(".sty")]: source.path for source in read
                if source.path.lower().endswith(".sty")}  # fmt: skip

    def named(source) -> list[tuple[int, str]]:
        """What a file inputs and the packages it loads, each with where, before it stops."""
        found = [*source.targets, *((at, packages[name]) for at, name in source.reading.packages
                                    if name in packages)]  # fmt: skip
        return [(at, path) for at, path in found if at < read_to[source.path]]

    # The entry first; a file is reached once a file reached names it, in any order.
    reached = {read[0].path} if read else set()
    while True:
        more = {path for source in read if source.path in reached
                for _at, path in named(source)} - reached  # fmt: skip
        if not more:
            break
        reached |= more
    # A package stands where the first file reached loads it, not where `_printed_at`,
    # which follows inputs alone, leaves it.
    starts, loaded = _printed_at(read), set(packages.values())
    for source in read:
        for at, path in named(source):
            if path in loaded and source.path in reached:
                loaded.discard(path)
                starts[path] = (*starts[source.path], at)
    placed = []
    for source in read:
        if source.path not in reached:
            continue
        unread = as_text(source)
        placed += [((*starts.get(source.path, ()), one.start), source.path, one)
                   for one in bindings(source)[0] if one.start < read_to[source.path]
                   and not any(start <= one.start < end for start, end in unread)]  # fmt: skip
    return [(file, one) for _at, file, one in sorted(placed, key=lambda found: found[0])]


def blind(project) -> bool:
    """Whether the journal's profile says its review is double or triple blind, where no link
    and no page is written: a repository's owner is what such a review hides."""
    from manuscript_guard.build.blinding import BLIND
    from manuscript_guard.gates.journal import blinding

    return blinding(project) in BLIND
