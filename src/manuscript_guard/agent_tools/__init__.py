"""The tools an AI agent may be given on a paper, in one place for whoever gives them.

`tools` lists them: each with its words, what a call may set, the command line it is and the
places it writes in. `folder` is the one folder they work in. `manuscript-guard mcp` gives them
to an agent such as Claude Desktop (`mcp_server`), and `serve` lists them in its capabilities
document, for an assistant the engine itself runs. Neither writes a tool of its own, so what an
agent may do is read here, and held here.

This package imports nothing of either server: `mcp` needs a kit `serve` has no use for.
"""
