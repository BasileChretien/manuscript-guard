"""`manuscript-guard serve`: what the engine can do, told to a front end over JSON-RPC.

The desktop app is built on the engine and follows each of its releases (DESIGN.md, "The
desktop app follows the engine, which says what it can do"). `capabilities` writes the
description it draws its screens from, `parity` holds the app's map to it, and `server`
answers both over standard input and output. Nothing here is imported when the command line
starts: `serve` imports it once it runs.
"""
