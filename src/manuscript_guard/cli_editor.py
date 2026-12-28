"""`manuscript-guard lsp`, `check`'s findings in an editor through the Language Server Protocol,
`manuscript-guard serve`, what the engine can do, told to a front end over JSON-RPC, and its
commands run for it, and `manuscript-guard mcp`, the commands an agent may run, as tools of the
Model Context Protocol.

Each server speaks over its standard input and output and nothing else, so once it starts,
whatever else would print to standard output goes to standard error. pygls and lsprotocol are
the `[editor]` extra and the protocol's SDK the `[mcp]` one, imported only here and only once a
command runs; where they are missing, the command says which command installs them for the way
this copy was installed.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

#: The line of `lsp`'s refusal that holds the command that adds the extra.
INSTALL_WITH = "install it with: "

#: The extra the server needs, as pip names it.
EXTRA = "manuscript-guard[editor]"
#: The one the MCP server needs.
MCP_EXTRA = "manuscript-guard[mcp]"
#: What each extra adds, for a copy run from a source tree that was never installed.
ADDS = {EXTRA: '"pygls>=2.1,<4"', MCP_EXTRA: '"mcp>=2.4,<3" "pygls>=2.1,<4"'}
#: The oldest Python the protocol's SDK runs on.
MCP_PYTHON = (3, 11)


def add_lsp(sub: argparse._SubParsersAction) -> None:
    from manuscript_guard import cli

    lsp = sub.add_parser(
        "lsp",
        help="show check's findings in an editor, as you save and as you type (a language "
        "server, which the editor starts)",
        description="A language server over standard input and output. It runs the whole "
        "check when it first sees a document of a project, after each save, and when "
        "paper.yaml or a results file changes; and, as you type in a Markdown file, G2's "
        "reading of its numbers, 300 ms after the last change. Where a binding or a citation "
        "is being typed, it lists the results and the works to put in. docs/editor.md says how "
        "an editor starts it. It needs the editor extra: pip install \"manuscript-guard[editor]\".",
    )
    lsp.add_argument("--stdio", action="store_true",
                     help="speak over standard input and output, the only way it speaks; an "
                     "editor's language client adds it")  # fmt: skip
    lsp.set_defaults(func=cli.cmd_lsp)


def add_serve(sub: argparse._SubParsersAction) -> None:
    from manuscript_guard import cli

    serve = sub.add_parser(
        "serve",
        help="tell a front end, such as the desktop app, what this engine can do (every "
        "command with its arguments, every gate, feature and finding code), and run its "
        "commands for it: a server the front end starts",
        description="A JSON-RPC 2.0 server over standard input and output, in the Content-Length "
        "frames the Language Server Protocol uses. It answers `capabilities`, the description "
        "of every command, gate, feature and finding code; `parity`, which holds a front "
        "end's map to it; `run`, which runs a command as the terminal would, passing on "
        "what it prints as it comes; and `text/files`, `text/read`, `text/reworded` and "
        "`text/save`, which list, read, compare and save the paper's text. docs/serve.md says "
        "what each holds. It needs the editor extra: pip install \"manuscript-guard[editor]\".",
    )
    serve.set_defaults(func=cli.cmd_serve)


def add_mcp(sub: argparse._SubParsersAction) -> None:
    from manuscript_guard import cli

    mcp = sub.add_parser(
        "mcp",
        help="give an agent such as Claude Desktop the tools to read this paper, build its "
        "document, gather its sources and record what they say (an MCP server, which the "
        "agent's application starts)",
        description="A Model Context Protocol server over standard input and output, for one "
        "paper's folder. Its tools run manuscript-guard's own commands in that folder and "
        "nowhere else; none approves, signs, sends, installs or changes a setting. docs/mcp.md "
        "lists them and says how Claude Desktop starts the server. It needs Python 3.11 or "
        "later and the mcp extra: pip install \"manuscript-guard[mcp]\".",
    )
    mcp.add_argument("path", nargs="?", type=Path, default=Path("."),
                     help="the paper's folder, the only one the tools read and write")  # fmt: skip
    mcp.set_defaults(func=cli.cmd_mcp)


def install_command(extra: str = EXTRA) -> str:
    """The command that gives this copy of manuscript-guard an extra, for the way it was
    installed (`doctor.versions.own`)."""
    from manuscript_guard.doctor import versions

    mine = versions.own()
    python = f'"{mine.python}"'
    if mine.kind == versions.UV_TOOL:
        return f'uv tool install "{extra}"'
    if mine.kind == versions.UV_PIP:
        return f'uv pip install --python {python} "{extra}"'
    if mine.kind == versions.PIPX:
        return f'pipx install --force "{extra}"'
    if mine.kind == versions.EDITABLE:
        named = extra.removeprefix("manuscript-guard")
        return f'{python} -m pip install -e "{mine.checkout}{named}"'
    if mine.kind == versions.SOURCE:
        # Run from a source tree that was never installed: what the extra adds goes beside it.
        return f"{python} -m pip install {ADDS[extra]}"
    return f'{python} -m pip install "{extra}"'


def _without_extra(command: str) -> bool:
    """Whether the editor extra is missing, said with the command that installs it."""
    try:
        import lsprotocol  # noqa: F401
        import pygls  # noqa: F401
    except ImportError:
        print(f"manuscript-guard: `{command}` needs the editor extra (pygls and lsprotocol), "
              "which this copy of manuscript-guard does not have.", file=sys.stderr)  # fmt: skip
        print(f"{INSTALL_WITH}{install_command()}", file=sys.stderr)
        return True
    return False


def _speak(server) -> int:
    protocol = sys.stdout.buffer
    # Only the protocol's messages go to standard output: a stray print would end the session.
    sys.stdout = sys.stderr
    server.start_io(sys.stdin.buffer, protocol)
    return 0


def cmd_lsp(args: argparse.Namespace) -> int:
    if _without_extra("lsp"):
        return 2
    from manuscript_guard.editor.server import build

    return _speak(build())


def cmd_serve(args: argparse.Namespace) -> int:
    from manuscript_guard import job_keys

    # First: what another program opened before it stays open to it.
    job_keys.close_to_others()
    if _without_extra("serve"):
        return 2
    from manuscript_guard.serve.server import build

    server = build()
    _speak(server)
    return server.ended_with


def cmd_mcp(args: argparse.Namespace) -> int:
    if sys.version_info < MCP_PYTHON:
        mine = ".".join(map(str, sys.version_info[:2]))
        print("manuscript-guard: `mcp` needs Python 3.11 or later, for the Model Context "
              f"Protocol's SDK, and this copy runs on {mine}. Every other command runs on it.",
              file=sys.stderr)  # fmt: skip
        return 2
    try:
        import mcp  # noqa: F401
        import pygls  # noqa: F401
    except ImportError:
        print("manuscript-guard: `mcp` needs the mcp extra (the Model Context Protocol's SDK), "
              "which this copy of manuscript-guard does not have.", file=sys.stderr)  # fmt: skip
        print(f"{INSTALL_WITH}{install_command(MCP_EXTRA)}", file=sys.stderr)
        return 2
    if not args.path.is_dir():
        print(f"manuscript-guard: {args.path} is not a folder", file=sys.stderr)
        return 2
    from manuscript_guard.agent_tools.folder import Folder, Outside

    try:
        Folder(args.path).holds_its_paper()
    except Outside as refused:
        print(f"manuscript-guard: {refused}", file=sys.stderr)
        return 2
    from manuscript_guard.mcp_server.server import serve

    return serve(args.path)
