"""The digests that show a file is the one that was recorded.

A results file is trusted because three digests still hold: of the file itself, written
beside it when the analysis wrote it (`write_digest`, `read_digest`), of the script that
wrote it (`source_digest`) and of each input that script declared (`input_digest`). G1
compares them at every `check`. A text file is hashed with its line endings folded, so that a
checkout on another system changes nothing; everything else byte for byte.

Each file is read once in a run of the gates (`digests_once`), and a run may answer for a
large input from the digests kept between runs (`keep_digests`, `digest_cache`).

`emit.py` has the emitter, which records these when an analysis writes its results.
"""

from __future__ import annotations

import contextlib
import contextvars
import hashlib
import os
import time
from collections.abc import Iterator
from dataclasses import dataclass, field
from pathlib import Path

from manuscript_guard.digest_cache import SMALLEST, DigestCache


def sha256_of(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


# Suffixes whose bytes are a text encoding of the content, so a line ending is formatting
# rather than substance. Deliberately narrow: only what an analysis script can be written in.
_SOURCE_SUFFIXES = frozenset({".py", ".r", ".rmd", ".qmd", ".jl", ".do", ".sas", ".sh"})


# The same property, for the data an analysis READS.
#
# Without this, the digest chain did not survive a git checkout. A project whose analysis
# writes CSVs on Windows records CRLF digests; `.gitattributes` normalises the blob to LF; a
# fresh clone therefore mismatches every declared input, on every platform. Measured on the
# project this came from: 0 failing in the author's working copy, 35 failing in a clone of the
# same commit. The `.gitattributes` had been added to PREVENT that, and made it certain — it
# normalised what git stores while the digests went on being taken over what sits on disk.
#
# Extensions rather than content sniffing, because a rule you can read off a filename is one
# an author can predict; a heuristic that sometimes normalises is worse than one that never
# does. Everything absent from this set is hashed byte for byte, which is the right default
# and covers every format where a `\r` is content: .xlsx, .zip, .pdf, images, and anything
# the toolkit has not been told about.
#
# `.sql` and `.txt` were listed here and have been removed. Normalising rewrites every CR in
# the byte stream, not only the ones that end lines, so for a format that can carry a CR
# INSIDE a value the two are not distinguishable. Verified collisions: a .sql file inserting
# 'x\ry' against one inserting 'x\ny' hash the same, and .txt is the catch-all for
# fixed-width records and arbitrary dumps, which is where the assumption is least defensible.
# The same argument would remove .csv - a quoted free-text field can contain a bare CR - and
# .csv stays, because it is the format the whole problem is about and excluding it would
# leave the gate broken for the ordinary case. That asymmetry is a judgement, not a
# derivation, and it is recorded here rather than hidden.
_DATA_SUFFIXES = frozenset(
    {".csv", ".tsv", ".psv", ".json", ".jsonl", ".yaml", ".yml", ".toml",
     ".md", ".bib", ".xml"}
)


_TEXT_SUFFIXES = _SOURCE_SUFFIXES | _DATA_SUFFIXES

# A `.txt` input is recorded as its bytes, for the reason given above, and compared with one
# thing more: what git's checkout does to it. A checkout turns each LF into CR LF, or each
# CR LF into LF, and touches no CR that stands alone, so a file that differs from its record
# by those pairs only is the file that was read (F07 of the Known-gaps triage; Basile,
# 2026-12-11). A CR alone is still content: 'x\ry' and 'x\ny' are two files.
_PAIRED_SUFFIXES = frozenset({".txt"})
#: In bytes. A larger `.txt` is compared as its bytes only, read in blocks: its pairs would
#: need it whole in memory, twice over.
PAIRED_LIMIT = 64 * 1024 * 1024


# A UTF-16 byte stream is not safe to normalise: 0x0D and 0x0A occur as the low or high byte
# of ordinary characters, so rewriting them corrupts text rather than reformatting it.
# Verified: "㐍" (U+340D) and "㐊" (U+340A) written as UTF-16LE .csv normalise to the same
# bytes. Excel's "Unicode Text" export and many Japanese-Windows CSV exports are UTF-16, so
# this is in the path of the projects this toolkit is for. A BOM settles it cheaply; a UTF-16
# file without one is taken for 8-bit text and normalised (DESIGN.md, Known gaps).
_UTF16_BOMS = (b"\xff\xfe", b"\xfe\xff")


def _is_utf16(data: bytes) -> bool:
    return data[:2] in _UTF16_BOMS


def _as_lf(data: bytes) -> bytes:
    return data.replace(b"\r\n", b"\n").replace(b"\r", b"\n")


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _spellings(path: Path, suffixes: frozenset[str]) -> Iterator[str]:
    """The digests this file's current content may have been recorded as, the first being
    the one `_digest_of` gives: its bytes' own where its line endings are content, read in
    blocks and never whole; otherwise its content with LF, then its bytes, then its content
    with CRLF and with CR. A generator, so that `_matches` stops at the first that matches.

    A file whose suffix says its line endings are formatting is read whole, once, since its
    endings are rewritten in memory; a UTF-16 one is hashed as its bytes (`_is_utf16`).
    """
    if path.suffix.lower() not in suffixes:
        yield sha256_of(path)
        if _paired(path, suffixes):
            yield from _pairs(path)
        return
    data = path.read_bytes()
    if _is_utf16(data):
        yield _sha256(data)
        return
    as_lf = _as_lf(data)
    yield _sha256(as_lf)
    yield _sha256(data)
    del data
    yield _sha256(as_lf.replace(b"\n", b"\r\n"))
    yield _sha256(as_lf.replace(b"\n", b"\r"))


def _paired(path: Path, suffixes: frozenset[str]) -> bool:
    """Whether this file, read as an input, is compared with its CR LF pairs folded too."""
    return suffixes is _TEXT_SUFFIXES and path.suffix.lower() in _PAIRED_SUFFIXES


def _pairs(path: Path) -> Iterator[str]:
    """The digests of a `.txt` input as a checkout may have rewritten it: each CR LF as LF,
    then each LF as CR LF. A CR that stands alone is kept in both. Nothing for a file in
    UTF-16, whose bytes 0x0D and 0x0A are other characters', nor for one over
    `PAIRED_LIMIT`."""
    if path.stat().st_size > PAIRED_LIMIT:
        return
    data = path.read_bytes()
    if _is_utf16(data):
        return
    as_lf = data.replace(b"\r\n", b"\n")
    if as_lf != data:
        yield _sha256(as_lf)
    as_crlf = as_lf.replace(b"\n", b"\r\n")
    if as_crlf != data:
        yield _sha256(as_crlf)


@dataclass
class _Run:
    """The digests one run has taken (`digests_once`), by file, every spelling of each in
    `_spellings`' order; and those kept between runs, where the run may answer from them."""

    taken: dict[tuple, tuple[str, ...]] = field(default_factory=dict)
    kept: DigestCache | None = None
    #: How many blocks are open inside the one that began it.
    inside: int = 0


#: The run being made, None outside one.
_RUN: contextvars.ContextVar[_Run | None] = (
    contextvars.ContextVar("manuscript_guard_run_digests", default=None))  # fmt: skip


@contextlib.contextmanager
def digests_once() -> Iterator[None]:
    """Take each file's digests at most once until the block ends: one run of the gates.

    `check` asked each declared input for its digest once for each fragment that declared
    it, and read a binary one twice each time, its bytes and then its digest: a study
    declaring seven gigabytes of a pharmacovigilance extract, several files in two
    fragments, waited over two minutes. Inside the block a file is read once, and every
    spelling of its digest is taken from that reading (`_taken`). What it learnt ends with
    the block, and the next run reads every file again, large inputs aside where the run asks
    to answer from the digests kept between runs (`keep_digests`). A block inside another is
    part of it, but for one inside a run that answers from those digests, which reads the files
    itself: nobody asked it to.

    A file is known again by its path, its size and the time it was last written, so that one
    rewritten during the run is read again.
    """
    outer = _RUN.get()
    if outer is not None and outer.kept is None:
        outer.inside += 1
        try:
            yield
        finally:
            outer.inside -= 1
        return
    run = _Run()
    token = _RUN.set(run)
    try:
        yield
        if run.kept is not None:
            run.kept.save()
    finally:
        _RUN.reset(token)


def keep_digests(build: Path) -> None:
    """Let this run answer, for a large input, from the digests kept under the project's
    build folder, and keep there those it takes (`digest_cache`). Nothing outside a run, nor
    in a block inside another, whose run is not its own."""
    run = _RUN.get()
    if run is not None and run.kept is None and not run.inside:
        run.kept = DigestCache.at(build)


def _taken(path: Path, suffixes: frozenset[str]) -> tuple[str, ...] | None:
    """Every spelling of this file's digest, from one reading of it in this run; None outside
    a run. A file whose line endings are content has one, its bytes' own, and so has a text
    file in UTF-16 with a byte-order mark; any other text file has four, all taken from the
    bytes read once (`_spellings`). Taken whole, they answer every record compared with the
    file later in the run, a stale one or one in another spelling, without reading it again:
    the three a text file's first record does not need cost two more full-size copies of its
    bytes, with CRLF and with CR, and three more hashes, and no reading."""
    run = _RUN.get()
    if run is None:
        return None
    stat = path.stat()
    # Where the run answers from the cache, a file read as an input apart from the same one
    # read as a script, whose digest says what the code is and is never answered from it
    # (round 1 of #882). Otherwise the one reading is both's.
    as_input = run.kept is not None and suffixes is _TEXT_SUFFIXES
    read_as = "pairs" if _paired(path, suffixes) else path.suffix.lower() in suffixes
    key = (os.path.normcase(os.path.abspath(path)), read_as, as_input,
           stat.st_size, stat.st_mtime_ns)  # fmt: skip
    if key not in run.taken:
        kept = run.kept if as_input and stat.st_size >= SMALLEST else None
        run.taken[key] = _kept_or_read(path, suffixes, stat, kept)
    return run.taken[key]


def _kept_or_read(
    path: Path, suffixes: frozenset[str], stat: os.stat_result, kept: DigestCache | None
) -> tuple[str, ...]:
    if kept is None:
        return tuple(_spellings(path, suffixes))
    known = kept.known(path, stat)
    if known is None:
        began = time.time_ns()
        known = tuple(_spellings(path, suffixes))
        kept.keep(path, stat, began, known)
    return known


def _digest_of(path: Path, suffixes: frozenset[str]) -> str:
    taken = _taken(path, suffixes)
    return taken[0] if taken is not None else next(_spellings(path, suffixes))


def _matches(path: Path, recorded: str, suffixes: frozenset[str]) -> bool:
    """Whether `recorded` is a digest of this file's current content, however spelt.

    The file's ACTUAL bytes are tried, then each canonical spelling — LF, CRLF, CR. Trying
    only the canonical three was a regression: a file with mixed endings, which is what
    you get from appending CRLF rows to an LF header or from a partially normalised
    repository, matches none of them, so an untouched input that had been passing began to
    fail. The commit that introduced this claimed to be non-breaking and was not, for exactly
    that class. Including the raw bytes restores the old behaviour as a floor: nothing that
    passed before can fail now.

    A file whose CONTENT changed matches none of the candidates, so this admits several ways
    of writing one file rather than a second file. Inside `digests_once` the file is read
    once however many records are compared with it.
    """
    taken = _taken(path, suffixes)
    if taken is not None:
        return recorded in taken
    return any(recorded == digest for digest in _spellings(path, suffixes))


def input_digest(path: Path) -> str:
    """The digest of a file an analysis READ, ignoring line endings where they are formatting.

    Distinct from `sha256_of`, which stays byte-exact for the results fragment itself: that
    digest has to be reproducible from any language that can emit results, and "hash the bytes
    you just wrote" is the only operation meaning the same thing everywhere. An input is
    different — nobody is reproducing it, they are checking it has not changed, and a line
    ending git rewrote on checkout is not a change.
    """
    return _digest_of(path, _TEXT_SUFFIXES)


def input_digest_matches(path: Path, recorded: str) -> bool:
    """Whether `path` still holds the content `recorded` was taken from."""
    return _matches(path, recorded, _TEXT_SUFFIXES)


def source_digest(path: Path) -> str:
    """The digest of a *script*, ignoring line endings.

    Separate from `sha256_of` on purpose. A results fragment is hashed byte for byte, because
    that digest has to be reproducible from any language that can emit results, and "hash the
    bytes you just wrote" is the only operation meaning the same thing everywhere. A script is
    different: git rewrites its line endings on checkout, and CRLF instead of LF cannot change
    what the script computed.

    Without this, G1 reports `script-newer` for a script nobody touched. This repository's own
    .gitattributes already pins `eol=lf`, and its comment records the symptom — "CI failed
    exactly that way on Ubuntu and macOS while passing on the machine the digests were computed
    on" — but a project scaffolded by `init` never got that file, so the fix protected the
    toolkit and not the people using it. `init` now ships one; this keeps the gate right where
    it is missing anyway, on a repository predating it or not created by `init`.
    """
    return _digest_of(path, _SOURCE_SUFFIXES)


def source_digest_matches(path: Path, recorded: str) -> bool:
    """Whether `path` is the script `recorded` was taken from.

    Fragments written before `source_digest` existed recorded raw bytes, so the record depends
    on the line endings of whichever checkout produced it. Accepting only the normalised digest
    and today's raw digest left one combination broken, and it is the likeliest one: a digest
    recorded on Windows over CRLF, against a file git has since handed out as LF. Both
    candidates then hash the LF bytes and neither matches the CRLF record, so G1 reported
    `script-newer` for a script nobody had touched — the very failure this function exists to
    prevent, surviving in the legacy case.

    So the recorded digest is compared against every canonical spelling of the *current
    content*: LF, CRLF and CR. A script whose content changed matches none of them, so this
    admits three ways of writing one file rather than a second file.
    """
    return _matches(path, recorded, _SOURCE_SUFFIXES)


def source_bytes_match(name: str, data: bytes, recorded: str) -> bool:
    """Whether `data`, a script's content as git holds it at a commit, is the script
    `recorded` was taken from: `source_digest_matches` for content that is not on disk, by
    the same spellings, the bytes as they are and the content with LF, CRLF and CR, where the
    script's suffix (in `name`) says its line endings are formatting."""
    if Path(name).suffix.lower() not in _SOURCE_SUFFIXES or _is_utf16(data):
        return _sha256(data) == recorded
    as_lf = _as_lf(data)
    spellings = (as_lf, data, as_lf.replace(b"\n", b"\r\n"), as_lf.replace(b"\n", b"\r"))
    return any(_sha256(spelling) == recorded for spelling in spellings)


def lockfile_digest(path: Path) -> str:
    """The digest of a lockfile, ignoring line endings whatever its suffix.

    `renv.lock` and `uv.lock` are JSON and TOML, a requirements file is lines of pins: none
    can hold a line end inside a value, and git checks each out with CRLF on Windows and LF
    elsewhere. The suffix lists above cannot say so, since `.lock` and `.txt` name other
    things too.
    """
    return _digest_of(path, frozenset({path.suffix.lower()}))


def lockfile_digest_matches(path: Path, recorded: str) -> bool:
    """Whether `path` is the lockfile `recorded` was taken from, however its lines end."""
    return _matches(path, recorded, frozenset({path.suffix.lower()}))


DIGEST_SUFFIX = ".sha256"


def write_digest(fragment: Path) -> Path:
    """Write `<fragment>.sha256` so that hand-editing a results file is detectable.

    Without it, the one file the whole toolkit trusts is the one file nothing checks.

    A sidecar rather than a field inside the fragment, because the digest has to be
    reproducible from every language that can emit results. Canonical-JSON agreement
    between Python and R is delicate — float formatting alone will break it — whereas
    "hash the bytes you just wrote" is the same operation everywhere.

    This detects accidents, not adversaries: anyone editing the fragment can recompute the
    sidecar. The point is that they cannot do it without noticing, so a hand-edit stops
    being something that happens quietly at 23:00 before a deadline.
    """
    digest = sha256_of(fragment)
    path = fragment.with_name(fragment.name + DIGEST_SUFFIX)
    path.write_text(f"{digest}  {fragment.name}\n", encoding="utf-8", newline="\n")
    return path


def read_digest(fragment: Path) -> str | None:
    """The digest a fragment's `.sha256` records, or None where it has none.

    Read as the project's files are (`contracts.read_text`), so one that is not UTF-8 is
    refused in a sentence that names it, where G1 "could not run" under the name of the
    error, as a fault of the tool.
    """
    from manuscript_guard.contracts import read_text

    path = fragment.with_name(fragment.name + DIGEST_SUFFIX)
    if not path.exists():
        return None
    return read_text(path).split()[0].strip()
