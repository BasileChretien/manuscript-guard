"""`manuscript-guard lsp`: `check`'s findings in an editor, through the Language Server Protocol.

The server speaks over its standard input and output and nothing else, so once it starts,
whatever else would print to standard output goes to standard error. pygls and lsprotocol are
the `[editor]` extra, imported only here and only once the command runs; where they are
missing, the command says which command installs them for the way this copy was installed.
"""

from __future__ import annotations

import argparse
import sys

#: The line of `lsp`'s refusal that holds the command, which the VS Code extension runs when
#: the author clicks Install.
INSTALL_WITH = "install it with: "

#: The extra the server needs, as pip names it.
EXTRA = "manuscript-guard[editor]"


def add_lsp(sub: argparse._SubParsersAction) -> None:
    from manuscript_guard import cli

    lsp = sub.add_parser(
        "lsp",
        help="show check's findings in an editor, as you save and as you type (a language "
        "server; VS Code and Positron start it through the manuscript-guard extension)",
        description="A language server over standard input and output. It runs the whole "
        "check when it first sees a document of a project, after each save, and when "
        "paper.yaml or a results file changes; and, as you type in a Markdown file, G2's "
        "reading of its numbers, 300 ms after the last change. docs/editor.md says how an "
        "editor starts it. It needs the editor extra: pip install \"manuscript-guard[editor]\".",
    )
    lsp.add_argument("--stdio", action="store_true",
                     help="speak over standard input and output, the only way it speaks; an "
                     "editor's language client adds it")  # fmt: skip
    lsp.set_defaults(func=cli.cmd_lsp)


def install_command() -> str:
    """The command that gives this copy of manuscript-guard the editor extra, for the way it
    was installed (`doctor.versions.own`)."""
    from manuscript_guard.doctor import versions

    mine = versions.own()
    python = f'"{mine.python}"'
    if mine.kind == versions.UV_TOOL:
        return f'uv tool install "{EXTRA}"'
    if mine.kind == versions.UV_PIP:
        return f'uv pip install --python {python} "{EXTRA}"'
    if mine.kind == versions.PIPX:
        return f'pipx install --force "{EXTRA}"'
    if mine.kind == versions.EDITABLE:
        return f'{python} -m pip install -e "{mine.checkout}[editor]"'
    if mine.kind == versions.SOURCE:
        # Run from a source tree that was never installed: pygls goes beside it.
        return f'{python} -m pip install "pygls>=2.1,<4"'
    return f'{python} -m pip install "{EXTRA}"'


def cmd_lsp(args: argparse.Namespace) -> int:
    try:
        import lsprotocol  # noqa: F401
        import pygls  # noqa: F401
    except ImportError:
        print("manuscript-guard: `lsp` needs the editor extra (pygls and lsprotocol), which "
              "this copy of manuscript-guard does not have.", file=sys.stderr)  # fmt: skip
        print(f"{INSTALL_WITH}{install_command()}", file=sys.stderr)
        return 2
    from manuscript_guard.editor.server import build

    protocol = sys.stdout.buffer
    # Only the protocol's messages go to standard output: a stray print would end the session.
    sys.stdout = sys.stderr
    build().start_io(sys.stdin.buffer, protocol)
    return 0
