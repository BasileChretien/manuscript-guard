# The commands are listed in six groups

By October 2026 the tool had 37 commands an author could run, and `manuscript-guard --help`
printed them in the order they were added to the parser, `stages` beside `palettes` and
`sync-bib` after `build`. Someone looking for the command that answers a co-author had to
read the whole list. The top-level help now lists them under six headings, in
`cli.COMMAND_GROUPS`: Setup & Guide, Checking & Audit, Analysis & Data, Literature,
Co-Authors & Review, and Build, Release & Communicate. Each command keeps the one-line help it
had. `hook` is in no group and is not listed: an agent tool calls it and an author never does.

Only what the top-level help prints changed, and with it argparse's own usage line and
messages, which name the command `<command>` where they listed every name. The commands,
their options and each command's own `--help` are as they were, and `tests/test_cli.py`
parses 218 command lines recorded from the parser before the change, every spelling of every
option and every value of a fixed list among them, and compares what they give. A command added later goes into
one of the groups, or the test that every command but `hook` is in exactly one fails. The
"Commands" table, in the README then and in `docs/commands.md` since, is split under the
same headings in the same order, and `tests/test_docs.py` holds each part to its group.

By December 2026 there were 49 commands and that help ran to 117 lines, which is too much for
someone who has just installed the tool and needs five of them. `--help` now prints 34 at 80
columns: how to start a paper, the commands of every day (`cli.DAILY_COMMANDS`: `next`,
`check`, `explain`, `bind`, `build`) with a line each, then every command by name under its
group. In a narrower terminal every line wraps to it, down to 40 columns, the daily lines
under their own text, so the help is longer there. The listing with each command's line of help is `manuscript-guard --help-all`, an option of
the top parser and not a command, so nothing was added to the groups. The groups, their
order and each command's own `--help` are as they were.
