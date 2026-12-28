# A turn of the assistant keeps no key and can go on

In one turn the person says something, the model asks for what it wants to read, reads it and
answers. `panel/assistant/turn.py` does this for one provider at a time. It is handed all it needs:
what was agreed to, the tools and the function that runs one, the key, whom to tell of what comes,
and an event that stops it. It reads no project and runs nothing by itself: `serve` does ([The
assistant talks through `serve`, and reads with an agent's
tools](the-assistant-talks-through-serve-and-reads-with-an-agent-s-tools.md)).

## The yes comes first

`take_turn` holds the yes to what it would now send ([What the assistant may send is agreed to
once](what-the-assistant-may-send-is-agreed-to-once.md)) before anything leaves. A tool says which
kinds of things its answer can hold. One that gives a kind outside the yes, the code for instance,
or the journal's letter without a yes to it, is not run, and the model is told that the person has
not agreed. It is described to the model all the same: Anthropic's current models refuse a
conversation whose tools or instructions changed, so what may be read is decided when a tool is
asked for and not when it is described.

A tool can also say which of these kinds it is able to leave out. `check` can quote a line of a
script or a reviewer's comment, and refused for that it could check no paper whose code was left
out. So each tool is told what was agreed to, and one that can leave a kind out is run without it.

Each request holds the whole conversation, what was read in it too. So a conversation that has read
the code, or a round's letter, goes on only under a yes to it: where the person leaves the code out
later, or the data custodian takes back their signature for it, the next message starts a new one.
It is about one paper, with one provider at one address, for the same reason. A model that runs on
this computer and one that its Ollama passes on have one address, and are two to talk with: what was
said to the first is not sent on to the second.

## Three shapes, and what a provider signed goes back as it came

| Provider | API |
| --- | --- |
| OpenAI | Responses (`/responses`), with `store: false` |
| Anthropic | Messages (`/messages`) |
| every other, Ollama, and those an author adds | Chat Completions (`/chat/completions`) |

The review panel asks OpenAI through Chat Completions. The assistant cannot: OpenAI's current models
take tools only through Responses, or with their reasoning switched off (its function-calling guide,
read on 2026-12-28).

Most models reason before they ask for a tool, and their providers sign or encrypt that reasoning
and want it back with the next request: Anthropic's blocks, OpenAI's items, DeepSeek's and
Moonshot's `reasoning_content`, Gemini's `thought_signature`, OpenRouter's `reasoning_details`. So a
conversation is kept in the shape of its provider, with each reply as it came, and only ever added
to. Rejected: a conversation kept in one shape of our own and written out for whichever provider is
asked, since what was signed has no place in it. It costs the change of provider in the middle,
which starts a new conversation anyway, since the person agreed to the first one alone. Another
model of the same provider goes on with it, once agreed to.

## The key

It is an argument of the turn, and goes into one header of each request. The conversation does not
hold it, nor does anything told of the turn. A server could repeat it, and a tool could read it in
an analysis script, so twelve of its characters in a row, wherever they come in, are put as `[key]`
before anybody is told and before anything is kept. The words come in pieces, and what may be the
start of the key waits for the next one.

## Stopping

The request is made on a thread of its own, and a stop shuts the connection under it, whether the
model is writing or has sent nothing yet. No more is read, and a provider that stops when its reader
leaves stops writing. Between two tools a stop runs no more of them. `stop` is handed to the tool
too: one that waits for its turn on the paper can stop waiting.

A turn also stops by itself after a number of steps (12), each being one request with what the model
asked for in it. The person is then asked whether it goes on. Each step sends the conversation
again, with everything read so far, so a model that reads in circles is paid for by the person.

## A conversation can always go on

A provider refuses a conversation in which a tool's call has no answer, or where two messages of the
person's follow each other. So whatever ends a turn leaves it complete:

- a tool that did not run is answered with why;
- a tool's name that the model made up, which can be one that no provider takes, goes back as
  `unknown_tool`, and what it gives a tool goes back as `{}` where it is nothing a provider could
  read: no JSON object, one with `NaN` in it, or one nested more than 64 deep. The person sees what
  was asked for, and the model is told what was wrong with it;
- a turn that was stopped, broke off or reached its limit is taken up where it was, by a turn in
  which nothing is said;
- where the person says something else instead, what they saw of the answer is kept first, with a
  mark that it was interrupted. Going on begins the answer again, so the half one is let go once a
  word of the new one is there. Going on that brought no words leaves it as it was.

`tests/assistant_model.py` is a provider that refuses what the three APIs document that they refuse,
and any change to what was sent before. Every test of a turn runs against it, and one draws series
of turns that end in each of these ways.

**An answer that broke off is not asked for again.** The provider may have billed it, and the person
has read half of it. Only a provider that says it is busy before it answers is asked again, twice,
as the panel does.
