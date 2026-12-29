# The assistant talks through `serve`, and reads with an agent's tools

A person talks with a model in the desktop app, beside their paper. The app draws the conversation;
everything else is the engine's: what the person is asked ([What the assistant may send is agreed to
once](what-the-assistant-may-send-is-agreed-to-once.md)), the turn with the provider ([A turn of the
assistant keeps no key and can go on](a-turn-of-the-assistant-keeps-no-key-and-can-go-on.md)), and
what is said here: the requests of `serve` (`serve/assistant.py`) and the tools
(`serve/assistant_tools.py`). The changes it proposes have a page of their own ([The person takes a
change the assistant proposes](the-person-takes-a-change-the-assistant-proposes.md)).

## A conversation is a few requests

`assistant/ask` gives what the person is asked, `assistant/begin` a conversation, `assistant/turn`
one turn of it, `assistant/stop` ends the turn and `assistant/end` the conversation. A turn is one
request, answered when it has ended, and what it does meanwhile is said by one notification,
`assistant/event`, with a schema of its own. So a front end draws the words as they come, and a turn
that was stopped, refused or cut short is an answer and not an error.

**The yes and the key are given with each turn**, and neither is held here. The engine works out
again what the turn would send, from what `paper.yaml` says then, and holds the yes to it. The key
is let go when the turn ends. A key in the environment is not used: at the terminal the person put
it there for the command they run, and here nobody asked them. The turn says that none was given.

**A conversation is in memory**, and no word of it in a file: what was said is the person's, and a
paper's folder is often shared. It ends with `serve`. An app that wants to show an old one keeps it on
its own.

**That it took place is in the paper**, since the AI-use statement counts it
([The AI-use statement names the models the records
hold](the-ai-use-statement-names-the-models-the-records-hold.md)). The record is begun by the function
that sends a request, and not by the turn: so it is there before the first byte goes out, and a turn
that is refused before that leaves none. Where it cannot be begun, or somebody deleted it, nothing is
sent. The model that answers is recorded before any word of its answer is shown, under the name its
provider gives it, which is often more exact than the one asked for.

A turn waits for a provider, for minutes at times, so it runs in a thread, and other requests are
answered meanwhile. A cancel is a stop: the turn ends whole, so that the conversation can go on.

## The tools are those that read, and one that proposes

The model has the tools that `mcp` gives an agent, in the same words and from the same list, but for
three kinds. Those that write (`apply_binding`, `lookup_reference`, `build_document`,
`export_for_authors`) are the person's to run: the design of the app has the assistant offer them as
a button, and an assistant that changed the text by itself would change it under the person's
cursor. `audit_paper` is for a paper that is no project. And nothing that asks the web is there.
`tests/test_assistant_tools.py` names each, so a tool added to `mcp` is not the assistant's until
somebody says so.

`propose_edit` gives the person a change to take, and writes nothing. Its answer is an event of the
turn like any tool's, with the change in it.

One more, `read_guide`, gives the engine's skills. An agent at a terminal has them as files. All of
them are 360,000 characters, and each request sends the instructions again, so the instructions name
each guide in a line and the model reads the one it needs.

**One command at a time.** A tool is a command run as a job, in its turn with the person's own
([A tool is one command](an-agent-s-tools-are-commands-it-cannot-widen.md)). A turn holds nothing
between two tools, so the command a person starts meanwhile comes next, and the tool after it waits
and says for what.

## What becomes of an answer

It goes to a provider, and it is sent again with every request that follows. So:

- **No folder of this computer.** The paper's own folder is taken out of each path, and the home
  folder, the temporary one and Python's are put as a label, as in a crash report. This is done on
  each text of the parsed answer and never on the JSON as written, where a backslash is two.
- **No key**, as far as the engine recognises one. `read code` has looked for them in a script as
  code, so its answer is not read again as prose, where `password = args.password` is a password.
- **Only what a model reads.** `--json` gives a finding's pattern, its values, its key and its
  columns for a program. They are more than half of what `check` prints, and are left out.
- **At most 100,000 characters.** A list that is longer is cut, what fails first, and the answer
  says how many are left out; so are the lines of a command that prints text, and why one failed.
  One text that is longer is refused, and the model told to ask for a part.
- **Words somebody else wrote** (a source, a reviewer) are read by `screen` first. What it finds is
  shown to the person, and the model is told that such words are content. They are not held back:
  a finding there can be a sentence about models, and the person would be told that their own source
  cannot be read. What such words could bring about is small, since no tool writes or sends.

The person is shown in a few words what was read, and can open all of it: the event gives the text
as it went to the provider, to the letter.

## The letter, and the code

The gates quote a reviewer's comment, of any round, and a line of a script, and which they will quote
is not known before they ran. So `check` and `next` are always asked to leave the letter out, but for
the rounds the person said yes to, and the code where it was not agreed to
([A report says how much it leaves out](a-report-says-how-much-it-leaves-out.md)). They leave out
those findings themselves, by where each comes from, and say how many. The rounds given are those
that may be shown, so one that is filed while the check runs is left out. The model is told to say
how many there are, and the line the person is shown counts them. No other tool of the assistant's
quotes the letter, and a test holds that. Rejected: **not running them** until all was agreed to, as
it was at first, which shut the check to the assistant for the whole of a revision; and running them
and taking out what looks like a comment, since a message can quote one in any words.

Where the data's custodian restricts what is sent, `read code` gives nothing, since at a terminal
nobody knows to which provider an agent sends it. Here it is known. `--to provider/model` names it,
and the command holds it to the custodian's signature for the code (`send-code-to/<provider>`)
itself, so the rule stands where the code is read and not where it is asked for. `mcp` does not
offer the option: an agent that could say which model it is would open the code to itself. At a
terminal the option takes the word of whoever types it, as anyone there can open the script itself.
