"""What a file that would be sent must not carry: a key, a direct identifier, a path on the
author's own computer.

`package` and `deposit` plan every file they would write before writing any, and this reads
those files (`check_sent`), before anything is written:

- every file that is text, for keys, tokens, passwords and private keys (`keys`): a
  failure each, which nobody signs off;
- every script, for paths on the author's computer (`paths`): a warning for each script;
- every data file that is shared, for direct identifiers (`identifiers`): a failure for
  each column that holds them, which the data custodian may sign off as
  `PACKAGE/custodian/identifiers`, bound to each file's digest and what was found in it.

Basile chose these on 2026-12-02. `check` reads the scripts git tracks for the first two
(`gates.sent_scripts`), so that a key is said before it is ever pushed.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable
from dataclasses import dataclass
from io import BytesIO
from pathlib import Path, PurePosixPath

from manuscript_guard.findings import WARN, Finding
from manuscript_guard.said import say
from manuscript_guard.sign_offs import Signable, digest_of, settle

from .identifiers import TABLES, UNREAD, identifiers_in
from .keys import is_code, keys_in
from .paths import is_script, paths_in

IDENTIFIERS = "PACKAGE/custodian/identifiers"
ROLE = "data_custodian"
KEY_HINT = ("read it from the environment (`os.environ[...]`, `Sys.getenv(...)`) and keep it "
            "out of every file; revoke it with its provider, since a key that has been in a "
            "pushed commit is public already")  # fmt: skip
PATH_HINT = ("name files from the project's root (`here::here()`, `Path(__file__)`) so the "
             "script runs on another computer")  # fmt: skip
IDENTIFIER_HINT = ("take the column out of the shared file, or pseudonymise it in the "
                   "analysis, and run it again")  # fmt: skip
#: The codes of a key and of a path, by whose files are read. Written out whole, so that
#: `tools/finding_codes.py` reads each into the list a front end is given.
KEY = {"package": "package-key", "deposit": "deposit-key"}
OWN_PATH = {"package": "package-absolute-path", "deposit": "deposit-absolute-path"}


@dataclass(frozen=True)
class Sent:
    """A file that would be sent: where it goes, what it is read from, and whether it is a
    shared data file, whose columns are read for identifiers."""

    at: str
    sha256: str
    source: Path | None = None
    data: bytes | None = None
    shared_data: bool = False

    def opener(self) -> Callable:
        if self.data is not None:
            return lambda: BytesIO(self.data)
        assert self.source is not None
        return lambda: self.source.open("rb")


#: What was found in a file, by its digest and what was asked of it: `sign` plans a package
#: eight ways and `deposit` reads a release's files again, and a file is read once. Emptied
#: when it holds `_KEPT` answers.
_FOUND: dict[tuple[str, str], object] = {}
_KEPT = 4096


def _once(sent: Sent, asked: str, read: Callable):
    if not sent.sha256:
        return read()
    key = (sent.sha256, asked)
    if key not in _FOUND:
        if len(_FOUND) >= _KEPT:
            _FOUND.clear()
        _FOUND[key] = read()
    return _FOUND[key]


def _script_text(sent: Sent) -> str:
    """A script's text, or nothing of one that is not text."""
    with sent.opener()() as handle:
        head = handle.read(1 << 24)
    return "" if b"\0" in head[:8192] else head.decode("utf-8", errors="replace")


def _place(project, sent: Sent) -> Path:
    return sent.source if sent.source is not None else project.root / sent.at


def key_findings(gate: str, code: str, at: str, place: Path, read,
                 found: Iterable | None = None) -> list[Finding]:  # fmt: skip
    """A failure for each key in one file, read from `read`, or each of `found`."""
    # Keyed by the file and the kind, never by the key, which no finding carries.
    return [Finding(gate, code,
                    say("{file}, line {line}: {kind}, which would be published with it", file=at,
                        line=key.line, kind=_kind(key.kind)),
                    path=place, line=key.line, hint=KEY_HINT, subject=f"{at} {key.kind}")
            for key in (keys_in(read, code=is_code(at)) if found is None else found)]  # fmt: skip


def _kind(kind: str) -> str:
    return kind if kind.startswith("a ") else say(
        "a key of the kind betterleaks names {kind}", kind=kind)  # fmt: skip


def path_finding(gate: str, code: str, at: str, place: Path, text: str) -> Finding | None:
    """A warning for a script that names paths on the author's computer."""
    found = paths_in(text)
    if found is None:
        return None
    return Finding(gate, code,
                   say("{file}: {count} lines name a path on the author's own computer, the first "
                       "on line {line}" if found.count > 1 else
                       "{file}: a line names a path on the author's own computer, the first on "
                       "line {line}", file=at, count=found.count, line=found.first),
                   severity=WARN, path=place, line=found.first, hint=PATH_HINT,
                   subject=at)  # fmt: skip


def _identifier_findings(project, gate: str, shared: Iterable[Sent]
                         ) -> tuple[list[Finding], Signable | None]:  # fmt: skip
    findings, unread, signed = [], [], []
    for sent in shared:
        suffix = PurePosixPath(sent.at).suffix.lower()
        place = _place(project, sent)
        if suffix in UNREAD or suffix not in TABLES:
            unread.append(Finding(gate, "package-data-unread",
                                  say("{file} is shared, and is not a delimited text file the "
                                      "tool reads, so nothing looked in it for direct "
                                      "identifiers", file=sent.at), severity=WARN, path=place,
                                  hint="look in it yourself, or share it as CSV",
                                  subject=sent.at))  # fmt: skip
            continue
        columns = _once(sent, f"identifiers{suffix}",
                        lambda sent=sent, suffix=suffix: identifiers_in(sent.opener(), suffix))
        for column in columns:
            signed.append((sent.at, sent.sha256, column.said()))
            findings.append(Finding(gate, "package-identifier",
                                    say("{file}, {found}; the file would be shared whole",
                                        file=sent.at, found=column.said()), path=place,
                                    hint=IDENTIFIER_HINT,
                                    subject=say("{file} {column}", file=sent.at,
                                                column=column.column)))  # fmt: skip
    if not findings:
        return unread, None
    signable = Signable(ROLE, IDENTIFIERS, digest_of("identifiers", sorted(signed)),
                        tuple(findings))  # fmt: skip
    return list(settle(project, signable)) + unread, signable


def check_sent(project, files: Iterable[Sent], *, gate: str,
               prefix: str) -> tuple[list[Finding], Signable | None]:  # fmt: skip
    """What the files that would be sent carry: keys and paths in each, identifiers in each
    shared data file; and the identifiers as the data custodian signs them off, where any
    are found."""
    files = list(files)
    findings: list[Finding] = []
    for sent in files:
        place = _place(project, sent)
        # Asked by what the file is too: the same bytes are code in one place, not in another.
        code = is_code(sent.at)
        found = _once(sent, f"keys code={code}",
                      lambda sent=sent, code=code: keys_in(sent.opener(), code=code))
        findings += key_findings(gate, KEY[prefix], sent.at, place, None, found)
        if is_script(sent.at):
            text = _once(sent, "text", lambda sent=sent: _script_text(sent))
            said = path_finding(gate, OWN_PATH[prefix], sent.at, place, text)
            findings += [said] if said else []
    # Of the package's files alone: a deposit is given none as shared.
    more, signable = _identifier_findings(project, gate, [s for s in files if s.shared_data])
    return findings + more, signable


__all__ = ["IDENTIFIERS", "Sent", "check_sent", "key_findings", "path_finding"]
