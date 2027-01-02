"""What a comment or a redirection beside a guarded command hides from the shell guard: nothing.

An apostrophe in each of two comments made one quoted word of the command between them, so an
agent's `deposit --publish` or `communicate publish --post` ran without a word, and so did
`deposit>out.txt --publish`. The guard reads each command a second time without either
(`hooks_words._readings`), beside its first reading, whose answers stand.
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_confidential import WORD, theirs  # noqa: E402, F401
from test_hooks import (  # noqa: E402, F401
    _register,
    decision,
    in_claude_code,
    kept_apart,
    sent,
)

from manuscript_guard import hooks, hooks_vault, hooks_words  # noqa: E402

#: Each command that is read in shell words, in two parts: what a redirection can stand right
#: behind, and the rest. Then what the guard says of it, with a vault registered here.
GUARDED = [
    ("deposit", "--publish", "deny"),
    ("deposit", "--stage", "ask"),
    ("deposit", "--reserve-doi", "ask"),
    ("communicate", "publish bluesky --post", "deny"),
    ("report-issue", "--last --open", "ask"),
    ("record", "search pubmed --by Ada", "ask"),
    ("vault", "run cohort", "deny"),
    ("vault", "release cohort", "deny"),
]
PLAIN = "mguard {0} {1}"
COMMENTS = [
    "mguard check  # the paper's state\n" + PLAIN + "  # it's ready",
    "mguard {0}  # the tool's own\n" + PLAIN + "  # it's ready",
    "# the paper's state\r\n" + PLAIN + "  # it's ready\r\n",
    # A comment ends with its line, whatever stands last in it.
    "ls  # the paper's folder \\\n" + PLAIN + "  # it's ready",
    "ls  # the paper's folder `\n" + PLAIN + "  # it's ready",
    "ls;# the paper's folder\n" + PLAIN + "  # it's ready",
    "<# the paper's state #> " + PLAIN + " <# it's ready #>",
]
REDIRECTIONS = [
    "mguard {0}>out.txt {1}",
    "mguard {0} 2>&1 {1}",
    "mguard {0} &>out.txt {1}",
    "mguard {0} *> out.txt {1}",
    'mguard {0}>"what it said.txt" {1}',
    PLAIN + ">out.txt",
    PLAIN + " 2>out.txt",
]


@pytest.mark.parametrize("form", [PLAIN, *COMMENTS, *REDIRECTIONS])
@pytest.mark.parametrize(("subcommand", "rest", "expected"), GUARDED)
def test_what_stands_beside_a_guarded_command_hides_nothing(
    in_claude_code: Path,  # noqa: F811
    kept_apart: Path,  # noqa: F811
    capsys,
    form: str,
    subcommand: str,
    rest: str,
    expected: str,
) -> None:
    _register(in_claude_code, kept_apart)
    command = form.format(subcommand, rest)
    assert decision(sent(command, in_claude_code, capsys)) == expected, command


@pytest.mark.parametrize("word", [
    '--title "a # b"', "--title 'a # b'", "--title a#b", "--url https://example.org/p#top",
    "$#", "${#x}", r"\#", "<# as it's said #>", '--title "a <# b"', "--title 'over > under'",
])  # fmt: skip
def test_a_sign_that_opens_no_comment_hides_nothing(
    in_claude_code: Path,  # noqa: F811
    capsys,
    word: str,
) -> None:
    """Read as a comment, each would take the option after it out of the second reading, and the
    first has none of it, since the command is between two comments."""
    plain = f"mguard deposit {word} --publish"
    for command in (plain, f"ls  # the paper's folder\n{plain}  # it's ready"):
        assert decision(sent(command, in_claude_code, capsys)) == "deny", command


@pytest.mark.parametrize(("command", "expected"), [
    ("git status  # then manuscript-guard deposit --publish", "ask"),
    ("git status  # then manuscript-guard communicate publish bluesky --post", "ask"),
    ("git status  # then manuscript-guard report-issue --open", "ask"),
    ("git status  # then it's manuscript-guard deposit --publish", "ask"),
    ("mguard deposit --dry-run  # and never --publish", "deny"),
    ("mguard deposit --dry-run  # and --publish is the author's", "ask"),
    ("mguard deposit --dry-run > plan.txt  # what's in it\nls  # it's short", None),
    ("git log > log.txt  # the paper's\nls  # it's here", None),
    ("mguard vault status  # the vault's run\nls  # it's here", None),
])  # fmt: skip
def test_a_command_named_in_a_comment_is_answered_as_before(
    in_claude_code: Path,  # noqa: F811
    capsys,
    command: str,
    expected: str | None,
) -> None:
    assert decision(sent(command, in_claude_code, capsys)) == expected


def test_the_second_reading_takes_nothing_back(monkeypatch: pytest.MonkeyPatch) -> None:
    """Each guard, asked of the first reading alone and of both."""
    rank = {(False, False): 0, (False, True): 1, (True, False): 2, (True, True): 2}
    guards = (hooks._deposits, hooks._posts, hooks_vault._vault_runs,
              lambda command: (None, hooks._opens_report(command)),
              lambda command: (None, hooks._files_a_search(command) or None))  # fmt: skip
    ends = ("", "  # it's", "; echo 'x", ' "', " $(ls)", "\nls # 'a' b")
    commands = [form.format(subcommand, rest) + end for subcommand, rest, _ in GUARDED
                for form in (PLAIN, *COMMENTS, *REDIRECTIONS) for end in ends]  # fmt: skip

    def asked() -> list[list[int]]:
        return [[rank[tuple(map(bool, guard(command)))] for guard in guards]
                for command in commands]  # fmt: skip

    both = asked()
    for module in (hooks, hooks_words):
        monkeypatch.setattr(module, "_bare_reading", lambda _command: [])
    alone = asked()
    assert all(now >= was for one, other in zip(both, alone, strict=True)
               for now, was in zip(one, other, strict=True))  # fmt: skip
    assert both != alone


@pytest.mark.parametrize("option", [
    "references {} --refuse c1 --by Ada", "references {} --hand-search --by Ada",
    "review {} --answer r1 --leave x", "communicate {} approve bluesky --as Ada",
    "communicate {} publish bluesky --done", "communicate {} publish bluesky --abandon",
    "verify {} --package other.zip", "audit {} paper.docx --journal j.yaml",
])  # fmt: skip
def test_a_pattern_stops_at_the_sign_of_a_redirection(
    in_claude_code: Path,  # noqa: F811
    capsys,
    option: str,
) -> None:
    """A known gap: these guards read up to an `&`, which ends a command. At the end of one, where
    a redirection most often stands, and with a file's name alone, it hides nothing."""
    for redirection in ("2>&1", "&>out.txt"):
        command = "mguard " + option.format(redirection)
        assert sent(command, in_claude_code, capsys) is None, command
    for command in (option.format(">out.txt"), option.format("") + " >out.txt 2>&1"):
        assert decision(sent(f"mguard {command}", in_claude_code, capsys)) == "ask", command


@pytest.mark.parametrize("form", [
    "cat {0}", "cat<{0}", "cat {0}>out.txt",
    *(one.replace(PLAIN, "cat {0}") for one in COMMENTS if not one.startswith("mguard {0}")),
])  # fmt: skip
def test_a_file_that_is_not_to_be_read_is_seen_beside_them_too(
    in_claude_code: Path,  # noqa: F811
    kept_apart: Path,  # noqa: F811
    theirs: Path,  # noqa: F811
    capsys,
    form: str,
) -> None:
    """The vault's folder and a folder marked as somebody else's paper, which their own guards
    read the paths of a command for."""
    _register(in_claude_code, kept_apart)
    for path in (kept_apart / "cohort.csv", theirs / f"{WORD}.md"):
        command = form.format(f'"{path.as_posix()}"')
        assert decision(sent(command, in_claude_code, capsys)) == "deny", command
