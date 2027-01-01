# A panel read by several providers

The panel existed only as a skill for one agent. A scientist without that agent could not
run it, and a panel drawn from one model shares that model's blind spots. So the reviewers'
remits can be read by models from several providers, listed once in `paper.yaml`:

```yaml
review:
  models: [openai/<model>, mistral/<model>, moonshot/<model>]
```

**This is a layer beside the gates, not a gate.** `src/manuscript_guard/panel/` holds every
provider call, and nothing under `gates/` imports it; a test reads the imports. The gates
still run in CI with no network and no model. A model files a review record, and G11 reads
records as it always has. A model does not decide whether the manuscript is clean.

**One client, no new dependency.** OpenAI, Mistral, Moonshot (Kimi), DeepSeek, OpenRouter,
Google's Gemini endpoint and a local Ollama all speak the chat API OpenAI defined, and
Anthropic speaks its own. Two request shapes on `urllib` cover all of them, so a preset is
a few facts: the base URL, the name of the variable holding the key, the shape, how the
vendor spells an output cap, and whether its API takes a JSON schema for the reply. Each was
read from the vendor's documentation on 2026-10-02 and a test holds the table. No preset names a model: model names change faster than a release,
and the author supplies them. A provider that is not built in is added under
`review.providers` by its URL. A built-in name cannot be pointed elsewhere, and a provider
that is not built in cannot name a built-in provider's key variable as its own: either
would let a `paper.yaml` somebody else wrote send the reader's key to a host of its
choosing. The address must be one host, a port if it needs one, and a path, in plain
characters; `http://[::1].evil.example` and `http://@localhost` are refused, since what
decides whether a call stays on this machine is the host. The host itself is letters,
digits, dots and hyphens, or a bracketed address, with nothing encoded: urllib decodes a
percent-encoded host before it connects, so `api.openai.com%2e%65%76%69%6c.example` was
shown to the author as written and reached `api.openai.com.evil.example`. The host the
statement names has to be the host that is connected to, and that is now checked as such:
the host shown is compared with the host urllib derives from the address, and no `%` is
taken in it. Listing the shapes that mislead missed one twice; the second was a `%` after
an address in brackets, which reads as a zone id. A host that ends in a number is an
address and must be four numbers with dots, since `2130706433` and `0x7f.1` are each read
by the resolver as an address the text does not show.

**Keys.** A key is read from its environment variable when a call is made and goes into one
request header. It is not in the request body, so the body can be printed and digested. It
is not written to a file, a record or a message: `review --providers` says only whether each
variable is set, and a rejected key gets a message of our own. Anything printed that
somebody else wrote, a provider's error or an exception's text, has every run of four or
more of the key's characters taken out first, because a provider's message for a bad key
can quote its first and last few; the review of the first version found the whole key
printed when it held a line break, inside the message `http.client` gives for a header it
will not send. A key holding a space, a line break or a character outside ASCII is now
refused by its variable's name before it reaches a header, and what an exception says
about a request it would not build is never repeated. `key_env` must look like a
variable's name, upper case, so that a key pasted there is refused rather than committed.
Keys go over https, or to this machine. A redirect is not followed: it would carry the key
and the manuscript to a host nobody agreed to. A request to this machine does not go
through the proxy the environment names, which urllib would otherwise have handed it to.

**The manuscript is unpublished, and sending it to a third party is the author's
decision.** The toolkit cannot know what a provider keeps, for how long, or whether it
trains on it; that is in each provider's terms, and they differ and change. What it can do
is say what would leave the machine before anything does. `review --run --dry-run` builds
every request exactly as a run would, prints which files go to which host and how many
calls that is, writes the bodies under `build/` with a readable copy of their text, and
opens no connection to a provider. A model that Ollama runs on this machine is the option
that sends nothing anywhere.

**Where a model of Ollama's runs is asked of Ollama.** Its server on this machine also
serves Ollama's cloud models, and passes what they are sent on to Ollama's servers. The
statement first said "this machine; nothing leaves it" of any address on this machine, and
then went by the name, `-cloud` or `:cloud`. A name is not enough: `ollama cp
gpt-oss:120b-cloud mine` makes a copy that is passed on too, and `ollama/mine` was said to
stay, and sent to where the data custodian restricts sending (2026-12-27). Ollama keeps
where each model runs, and its list of models (`GET /api/tags`) gives the host of one that
runs elsewhere. So a command that says where the panel goes, `--providers`, `--dry-run` or
`--run`, asks it before it says anything (`panel/ollama.py`), and so does `sign` where the
data custodian restricts sending. That is one question, or two where the custodian restricts
sending and a listed model is not called or not known. `check` never asks, so that it says
the same on every computer. A name that Ollama gives its cloud's models still settles it
alone, since Ollama passes such a name on by the name. The question:

- holds nothing of the paper, not even a model's name, and uses no key;
- goes to the built-in Ollama's address and to no other. A provider the author adds is never
  asked, because its address may be a tunnel to a machine that is not theirs;
- takes a minute at most in all. Where nothing listens at `localhost` the system says so, on Windows
  in about four seconds. An Ollama that is there can be slow: on a busy computer one took three
  seconds for its list, and 31 to say what a model holds (2027-01-02). Five seconds was the limit
  before, and such a one was said not to answer.

What Ollama does not say is not known: that it is off, does not list the model, or answers in
a way that cannot be read is said as such, and the model is never said to stay. What was asked
travels with the model, and a model nobody asked about reads as not known too, so a path that
forgets to ask fails safe. A dry run goes on and gives the terms of Ollama's cloud as what may
apply. A run stops before it asks, for every provider, because with `--yes` nobody reads the
statement and because an Ollama that is off could read no paper either (Basile, 2026-12-27).
Ollama can be set to pass a model on to a host that is not its own (`OLLAMA_REMOTES`): that host
is then named, and no terms are given for it. The documents that `--json` prints say
`not-known` for this, a word their first version did not have, so both are at `/2`.

**What a reviewer is sent is a fixed list**: the paper's title, keywords, journal and
guideline from `paper.yaml`; the journal profile and the reporting checklist where the
project has them; every manuscript file; and that reviewer's own role, remit and reason.
Nothing else is sent. That list is how the second panel stays blinded when models run it.
The earlier rounds' records, the other panels and the response to a journal's reviewers are
not on it, so no request can carry them, and a test plants a marker in each and looks. For
the same reason `authors.yaml`, `results/` and the literature sources stay where they are.
`results/` and the ledger are read, for the values the bindings print, and only those
printed values reach a request.

Three entries of that list are named in `paper.yaml`, and the first version joined each
name into a path without looking at where it led. `reporting_guideline:
[../../review/round-1/biostatistician]` put round one's record in every round-two request,
`target_journal: ../../authors` sent `authors.yaml` as the journal profile, and
`paths: {manuscript: .}` made the notes beside the review and the response to the reviewers
into manuscript files. A journal or guideline now has to be a name, and the file it
resolves to, with links followed, has to sit in the project's `profiles/` or the shipped
ones and not under `review/` or `revision/`, which a `profiles/` directory that is itself
a link could otherwise lead to. The manuscript directory may not take in `review/` or
`revision/`, nor sit inside
them, and a manuscript file that is a link to somewhere outside it is refused. A
`paper.yaml` its schema refuses is not planned from at all.

The manuscript is sent as the build prints it. Each binding is replaced by its value and
each table rendered, because a reviewer shown `{{results.ror.point}}` cannot check a
number. Each file's YAML header and every HTML comment are left out, as the build leaves
them out: a comment is where authors are told to keep their notes, and "the round-one
statistician asked for this" is not something to hand a blinded reviewer. The files go in
the order the build prints them, `main.md` first and the supplement last.

**Agreeableness is the failure to design against.** A panel of personas that all approve
has told the author nothing. Each reviewer is told to decide first what would have to be
true, within its remit, for it to recommend rejection, and to check each against the text;
the reply must carry those tests, so a reading that attacked nothing shows.

**A reply is untrusted input.** It is accepted when it is one JSON object that fits the
reply schema, bare or in a single code fence, and refused otherwise. Where the provider's
API takes a JSON schema (OpenAI, Mistral, OpenRouter, Google's endpoint and Ollama), the
request carries the one the reply is validated against, as `response_format: {type:
json_schema}`, not strict, for the server to hold the reply to; the others are asked for a
JSON object, as before, and a provider the author adds says which it takes with
`json_schema: true`. Two local models each wrote `"ask": "edits"` in a finding, and the
reply of each was refused after minutes of reasoning, when the schema had been described
only in the prompt (Basile, 2026-12-10, Drug_Japan D43). The reply is validated all the
same. Nothing is repaired:
prose around the object is not trimmed, a truncated object is not closed, a verdict outside
the vocabulary is not mapped to the nearest one. A reply cut short by a token limit is
refused even if it parses, and so is one the provider marks as a refusal. The reply schema
holds only what a reader can know. Who read, when, and which version are filled in by the
tool, and a finding's `resolution` is the author's to write, so a reply carrying one is
refused: it would file a major finding already answered. One thing is read as what it
plainly says: a finding's `where` may be left out, a model that leaves a key out often
writes `null` for it, and null there is taken as absent. No other key may be null, prose
made only of white space is not prose, and a character that could not be written to a
record (a NUL, half of a surrogate pair) refuses the reply while it can still be refused.

**Nothing is asked twice without a reason.** A rate limit or an overloaded server is
retried twice, because no reply was produced. A timeout is not: the provider may have run
the request and billed for it.

**A call is waited for as long as the author says** (an author's panel, 2026-12-15: a model
Ollama ran on the author's machine needed longer than the ten minutes no key could change,
and the run said the request "may have been billed" and nothing while it waited). Ten
minutes unset, `review.timeout_seconds` in `paper.yaml` sets the wait, and the statement
before the run says it. A model the built-in Ollama runs on this machine bills nothing, so
its timeout says no such thing and names the key; a model it passes on to Ollama's servers,
and any other provider, is told what it was, since it may have billed. While a call is
waited for, a line says so every minute, "still waiting (4 min of 10)" (Basile, "Progress
lines"). A timeout is still not asked again, a local model's neither: another ten minutes of
waiting is the author's to choose.

**By default every model reads every remit**, because the point of several models is that
one's blind spot is another's finding; `--one-each` deals one model to each reviewer in
turn, for a third of the cost with three models. A remit that lists `readers` is read only
by the models of the list those readers name, so that the author can keep one model off one
remit; one whose readers are people only is sent to no model, and the statement says which
pairings the panel left out. `--one-each` deals only among the models a remit allows. A run
used to ask every model of every remit whatever its readers, and wrote the model the author
had taken out back into the list (Basile, 2026-12-10, Drug_Japan D44). With no panel file, rounds one and two
have a starter panel that assumes no field, so a first run needs only the list of models.
It is shown before anything is sent and left in the panel file to be edited. A second
starter panel shares nobody with the first.

**Sending needs a yes, and the yes is asked after the statement.** `review --run` prints
what the dry run prints, then asks, and takes only the word `yes`. Where nobody is there to
ask, in a script or under an agent, it sends nothing unless `--yes` was given. Everything
that can be known beforehand is checked before the question: a key that is not set, or is
set to something that is not a key, stops the run with nothing sent to any provider, because
half a panel sent for a reason that could have been said in advance is a manuscript already
disclosed and a round to finish. So does a record that could not be filed whatever the
reply: a record lists the files that were read, its schema takes no `..` in a file's name,
and with a manuscript file called `appendix..v2.md` every call was made and every reply
refused. The tool's own part of each record is now tried against the schema first. When
every reading of the round is on file there is nothing to send, and no yes is needed to
send nothing. Ctrl+C at the question is a no.

**A front end asks with the engine's own words** (part 8 of the desktop app's first release).
`review --providers --json` and `review --run --dry-run --json` say as data what the two print,
from the same plan. The second adds what the printed statement leaves to a page of the
documentation: what each provider's pages say it keeps, and whether it trains on it, with the day
they were read. `data/provider_terms.yaml` holds that once, and a test holds the table of
`docs/review-panel.md` to it. No test can hold it to the providers, so the day is always said.
A provider the author added has none, and is not given those of a host it happens to share.

The person's yes is to what they were shown, and the run is another process that makes its plan
again. The manuscript may have been saved in between, or `paper.yaml`, which names a provider's
address, may have come changed from a co-author. So the statement carries a fingerprint of every
request with its reader, its address and the name of its key's variable, `--agreed` gives it
back, and a run that would send anything else sends nothing. It is `doctor --agreed` again. The
key itself is in neither.

**There the panel reads and writes in the paper's own folder only.** `paths` in `paper.yaml` may
name a folder anywhere, which is an author's choice of their own at a terminal. In a front end the
person sees `manuscript/main.md` and not `paper.yaml`, and a co-author's `paths` could have another
paper of theirs sent under that name, or have the requests, which hold the unpublished text, written
to a shared folder on the co-author's computer by the look that is to send nothing. So the document,
and the run that is given its fingerprint, refuse a folder outside the paper's, named so or reached
by a link. The names are judged before the disk is asked, since on Windows looking for
`//computer/share` signs in to that computer. A link can stand further in as well, `build/review` or
`design/plan.md`, so each place the plan of the run reads or writes is judged once it is made, and
before anything is written. `review --run` in a terminal is as it was (found in the security review
of the app's panel, and the links further in by a review of #1253).

- **Rejected: `--run` saying the statement as data and waiting for a yes on its input.** The job's
  input is where its keys come from, and a job that waits holds the folder while a person reads.
- **Rejected: `--agreed` in place of `--yes`.** The hook that asks before an agent sends looks for
  `--yes`, and so does a reader of the command line.

**A run can be stopped.** Ctrl+C after the yes stops the sending: no call is begun after
it. A call already made cannot be recalled, so it is waited for and its reply filed, and
the command says how many calls were not sent. The first version handed each provider
its calls as one task and waited for all of them, so an author who changed their mind
could only kill the process.

**The panel is written before the first call.** It names every reader that is about to be
asked, so a run that is interrupted, or in which a provider fails, leaves a round G11 sees
as incomplete: each reading that did not arrive is a `reading-missing`. A round with no
panel gets the starter panel the author was shown; a panel that exists keeps every word of
its own and gains the readers. Running the command again asks only for the readings that
are missing, and the ones on file are not asked for, paid for or replaced a second time.
If the panel no longer names a reviewer the statement named, because it was edited while
the question waited, nothing is sent.

**The command does not call a round read while its panel waits for a reader.** A run asks
the models listed now. The panel may name others: a model taken out of `review.models`
after a provider failed, or one that `--one-each` dealt to another reviewer this time.
The first version said every reading of the round was on file, or that two of two were
filed, and exited 0, with G11 still reporting `reading-missing`. It now lists the readers
the panel is waiting for, says how each is released, and exits 1.

**A reading is filed whole or not at all.** A reply becomes a record only after it came
back finished, parsed, fitted the reply schema, and the record built from it fitted the
review schema and read back from YAML as it was written. That last check is made by
making the trip: YAML writes U+0085 as it is and reads it back as a line break, so a
finding reached its record with a word boundary the model did not write, and a reply
that does not survive is refused rather than filed changed. The record is written under
a temporary name and linked into place. A link
refuses a name that is taken, where a move replaces what is there: somebody can file a
record by hand between the look for one and the move, and a record is not re-stamped, by a
run any more than by `review --record`. Every word of the review in the record is the
model's. The tool adds who read, when, the digests of what was sent, and the numbering of
the findings; it writes no `resolution`.

**What the record says of the call** is under `provenance`: the provider, the model asked
for, the host, the SHA-256 of the request body, the token counts, and the version of this
tool. The request body never holds the key, so its digest can be compared with the dry
run's. Two more fields are the provider's own words, the response id and the name it gives
the model it served, and they go into a file that is committed. Each is filed only when it
is one printable line of at most 200 characters with no four characters of a key in a row;
otherwise the record does without it. A review that holds twelve characters of a key in a
row, or the whole of a key of eight to twelve, is not filed at all. A model is never sent the key and cannot repeat it, but a gateway
between could put it in a reply, and the rule is that no key reaches a file.

**A reply that is refused is kept to read and counted nowhere.** It goes to
`review/round-N/refused/` as text, with a line saying why and that it is not a review
record. No gate looks there. The author paid for the reply and may want to see what the
model said; it cannot become a record, and it goes when that reading is filed. The key, or
any four characters of it in a row, is taken out first. With it are kept the provider's
counts of the tokens it used and the length of any reasoning that came beside the reply,
and a reply with no text is kept for them: a local model whose reasoning filled its context
window left nothing to say where it had stopped. Such a reply, from a model Ollama runs here
with no cap set, is said to have filled the window (`num_ctx`), less the prompt, and the
statement before a run says the two share it (Basile, 2026-12-10, Drug_Japan D45).

**One provider failing does not undo the others.** Providers are asked side by side, each
one call at a time. The readings that arrive are filed, the command exits 1, and it says
how many of how many were filed and that the round is incomplete.

**Two writers of one panel take turns.** A run writes the panel, and so does every
`review --record --reading`, which an agent may call for six readers at once. Each read the
panel, added its reader and wrote it back, and six at once left a panel naming two, three
or five of the six, with the other readings unread by the gate and only a warning to say
so. A panel is now held, through a lock file beside it made by exclusive create, while it
is read and written. A writer waits up to thirty seconds for it and then refuses in words
that name the file; a lock older than two minutes is taken for one its writer left behind.
A folder that cannot be written to makes no lock and leaves none to wait for: that is
refused after two seconds, where the first version tried again without a pause and
without an end. `review --record` reads its own round's panel only while it holds that
panel's lock. One version asked whether a reviewer was on the panel before asking for
the lock, so that a refusal would leave no folder behind; a writer rewriting the panel
empties the file first, and a reading for a reviewer who was on it was refused, about
three times in a thousand calls made at once. That question is now asked early only
where there was no `review/` when it looked. A writer can still make `review/` and a
panel between that look and the read. A refusal from it is then the one the call would
have had if it had come first, so it is never a wrong one; a panel that names the
reviewer lets the call go on to the lock.
The record itself is written by exclusive create, so two calls for one reader cannot both
succeed.
