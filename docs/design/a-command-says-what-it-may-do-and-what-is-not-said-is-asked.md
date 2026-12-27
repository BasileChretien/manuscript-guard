# A command says what it may do, and what is not said is asked

Two of the things the desktop app's release 0.1 needs from the engine (DESIGN.md, "The desktop
app follows the engine, which says what it can do"). The app draws a form for any command from
the capabilities document, and the document said nothing of what a command does. `lookup` asks
seven registries, `doctor --install` installs programs, `approve` speaks for an author, and a form
for each looked the same. So the app asked before every command, and a person asked every time
stops reading the question.

## What the document says

Each command has `effects`: `sends`, `installs`, `act`, `terminal` or `runs`, each with a sentence
for the person, the arguments it depends on, and the argument that gives the person's yes where
the command asks for one. Each path has `x-path`: a file to read, a folder, or a file to be
written. Both are in `src/manuscript_guard/serve/declared.py`, one row a command, and
[serve.md](../serve.md) says how a front end reads them.

**It fails closed.** A row names every argument of its command, those that change nothing
included. A command with no row has `effects` null, not an empty list, and an argument its row
does not name is listed as `undeclared`; a front end asks before either. A test fails on both, so
a command or an option added to the parser waits for somebody to say what it does.

**An effect is an upper bound.** One listed may not happen, and one not listed does not. The
alternative was to say what a command will do in this project. That needs the project read and
the command half run, and an answer that is wrong once is worse than a question asked for
nothing.

**`runs` is a kind of its own.** `verify` runs the analysis. A script can open a connection,
write anywhere or install a package, and the engine cannot say that it does not. Saying nothing
would have read as "none".

**A field was added, so the document's `version` stays 1**, by its own rule.

## Why the rows are written by hand, and what holds them

Nothing in the parser says that `--lookup` opens a connection. A decorator on each command, or a
word in each option's help, would be as hand-written and further from a reader's eye. The rows are
one table that can be read in a sitting, and `tests/test_declared.py` holds them from five sides:

- **What a command does.** Command lines run on the example with every connection refused, no
  program started and a terminal at which nobody answers. What each reached for, asked and
  started is compared with its row, both ways: a row that says too much fails too. So is what was
  at each path before and after, and each host reached is one the sentence names.
- **What each line is said to do.** A second table gives the kinds of some ninety lines, those no
  test can run among them. Each effect taken out of a row, and each condition of one, changes
  what one of those lines is said to do, and the test makes each of these changes to see it.
- **What the plugin's hooks stop.** An agent is refused an act, or the author is asked. Each line
  that is an `act` is one a hook stops, and each line a hook stops has an effect here, but for the
  readings of a manuscript sent in confidence, which concern an agent and not the person.
- **What `mcp` gives an agent.** Its tools say which ask the web; that and the rows agree, and no
  tool has any other effect.
- **Where a connection or a prompt can come from.** The modules that open one are listed. A
  module that starts to fails the test, whichever command reaches it.

What a program does that a command starts is out of the first one's sight. Pandoc, writing a Word
file, fetches an image the manuscript names by a web address, and wherever it formats the citations
it fetches the style that a dependent style names and nobody kept beside it. In a document built
offline it is kept from both ([The build](the-build.md#a-document-built-offline-is-made-with-nothing-fetched)),
so `build --offline`, `deposit --dry-run`, which builds the document to say what the bundle would
hold, and `set stage`, which writes the co-authors' pages, send nothing. A live build and `import`
still fetch, and their rows say it. A test with a server on this computer holds these lines to what
is fetched, and the modules that have pandoc do either are listed as those that open a connection
are.

**The line that is run is the one the effects were worked out for.** A front end works them out
from the values, and an option that takes several values would let one of them, `--lookup`, be read
as an option nobody asked about. The engine refuses such a value.

## Limits

They are in [Known gaps](known-gaps.md), under what `serve` lists: an effect depends on the
arguments and not on the project, and a few plain-text arguments that can hold a file's name have
no `x-path`.
