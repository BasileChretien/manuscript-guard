# A review panel read by several models

G11 asks that a recorded panel has read the manuscript and that its major findings are
answered. The panel can be people, an agent, or models from several providers. The last is
worth having because a panel read by one model shares that model's blind spots.

List the models once in `paper.yaml`, each as `provider/model`. The model names are yours
to supply, from each provider's own list:

```yaml
review:
  models: [openai/<model>, mistral/<model>, moonshot/<model>]
```

`manuscript-guard set review.models openai/<model> mistral/<model>` writes the same list and
keeps every other line of the file; it refuses a provider that is neither built in nor added as
below. Listing a model sends it nothing.

```bash
manuscript-guard review --providers       # the providers, each key's variable, set or not
manuscript-guard review --run --dry-run   # what would be sent where; sends nothing
manuscript-guard review --run             # the same statement, then asks, then sends
manuscript-guard review                   # who read what, and what is still open
```

Built in: OpenAI, Mistral, Moonshot (Kimi), DeepSeek, OpenRouter, Google's Gemini endpoint,
Anthropic, and a model on your own machine through Ollama. Each key is read from its
environment variable, which `--providers` names, and is never written to a file, a record
or a message. Any other provider that speaks the same chat API is added by its address:

```yaml
review:
  models: [lab/<model>]
  providers:
    lab:
      base_url: https://llm.example.org/v1
      key_env: LAB_API_KEY
      json_schema: true    # its API takes the reply's JSON schema; off unless said
```

**Who reads is yours to say too, before anything is sent.** `review --panel` shows it, and
[Choosing who reads](#choosing-who-reads) says how to change it.

**Your manuscript is unpublished, and sending it to a provider is your decision.** Before
anything is sent, the command says which files go to which host and how many calls that is,
and waits for you to type yes. `--dry-run` shows the same statement, writes the exact
requests under `build/` for you to read, and opens no connection to a provider. What a
provider keeps or does with what it receives is set by its terms, not by this toolkit, and
[What a provider keeps](#what-a-provider-keeps) says what each one's terms said when they were
last read.

**A model that Ollama runs on your own machine sends nothing anywhere. An Ollama cloud model
does**: the Ollama on your machine passes the request on to Ollama's own servers. The address
is `localhost` either way, and the name does not always tell. Ollama names its cloud models
`-cloud` or `:cloud`, but a copy of one (`ollama cp gpt-oss:120b-cloud mine`), or a model made
from one, takes any name and is passed on all the same. So `--providers`, `--dry-run` and
`--run` ask the Ollama on your machine where its models run, and say which leave it and to
whose servers. The question holds nothing of your paper, and it is asked at the built-in
Ollama's address and nowhere else.

Where Ollama is off, or does not list the model, it is not known whether the model stays,
and the statement says that, with the terms of Ollama's cloud as what may apply. A dry run
still writes its requests. A run sends nothing, to any provider, until Ollama has said where
the model runs. With `MANUSCRIPT_GUARD_NO_OLLAMA` set in the environment, Ollama is not
asked, as if it were off. Of a server you add under `review.providers`, only you know what
it does with a request: one at `localhost` that forwards what it receives looks the same as
one that does not.

**Each call is waited for up to ten minutes**, and a call that times out is not sent again,
since a provider may have run it and billed for it. A model that Ollama runs on your machine
bills nothing but may need longer for a whole manuscript: set the wait in seconds with
`review.timeout_seconds` in `paper.yaml`. While a call is waited for, the command prints a
line every minute, `still waiting (4 min of 10)`.

**Where the data custodian restricts where the manuscript may go,** say so in `paper.yaml`:

```yaml
custodian:
  restricts_sending: true
```

`review --run` then sends to a model that the built-in Ollama says it runs on this machine,
and to any other provider only once the data custodian has authorised that provider: a
provider you add under `review.providers` needs it even at `localhost`, since it may be a
router or a tunnel. Name them in `authors.yaml` (`roles: data_custodian:`, an author or
`name:` someone who is not), and they authorise each provider themselves: `manuscript-guard
sign --as "<them>" --finding G11/custodian/send-to/<provider>`. The authorisation is of the
provider at its address: a provider pointed somewhere else, or an Ollama cloud model, wants
it again. Until then a run sends nothing and says who authorises what; a dry run writes the
requests, for the custodian to read before deciding.

What each model receives is the paper's title, short title, keywords, journal, guideline
and English variant, the journal profile and the reporting checklist where the project has
them, the manuscript as the build prints it, and one reviewer's role, remit and reason.
Not `authors.yaml`, the results files, the figures, or any earlier round: a second round is
blinded because the first round's records are never part of a request. Names written into
the manuscript itself, in the acknowledgements or the funding statement, go with it.

**A design round is read the same way, before there are results.** `manuscript-guard
review --design --run` sends each reviewer of `review/design/panel-<n>.yaml`, or of a starter
design panel in the first design round, the paper's facts, `design/plan.md` without its
front matter and comments and with its feasibility results printed into it, and the
feasibility results.
Where `paper.yaml` declares one of the table's designs as its `study_type`, it is also sent
what a plan for that design has to settle, each item with the guideline it comes from: the
reviewers ask the plan about those risks. With `study_type: other` nothing of the kind is
sent. Where the project keeps `design/methods_review.yaml`, the methods of similar
studies are sent too, each in the study's words with its appraisals and the author's
decisions, for the reviewers to check each appraisal against its standard; a reading's digest
holds the record, so one changed since is stale. Not the manuscript, and no result but a feasibility one. Each reply is filed under `review/design/round-<n>/`, and G12 reads it:

```bash
manuscript-guard review --design --run --dry-run   # what would be sent where; sends nothing
manuscript-guard review --design --run             # the same statement, then asks, then sends
manuscript-guard review --design                   # where the design rounds stand
```

Two warnings follow from that. G11 says when every reading of a round came from one family of
models (`round-one-provider`), since one family's models share their blind spots: a
provider's, or behind a router the vendor a model's id names before its `/`
(`openrouter/openai/...` is OpenAI's). And it says when a model
passed a remit that covers the figures it was never sent (`figures-not-seen`). A finding may
say what it asks of the authors (`ask`: `disclosure`, `computation` or `new-data`); an open
major finding that asks for a computation says so, since it is a new result to emit.

By default every model reads every reviewer's remit; `--one-each` deals one model to each
reviewer in turn. A reviewer whose `readers` in the panel file name models is read only by
those of `review.models`, and one whose readers are people only by no model; the statement
before a run lists the pairings the panel leaves out, and `--one-each` deals only among the
models each reviewer allows. With no `review/panel-N.yaml`, the first two rounds use a starter panel
that assumes no field, which you can then edit. Each reply has to be one object of a fixed
shape or it is refused: nothing a model wrote is repaired, and a refused reply is kept to
read under `review/round-N/refused/`, with the tokens the provider counted, where no check
counts it. A provider whose API takes a JSON schema is sent the reply's. A model Ollama runs
on your machine shares its context window (`num_ctx`) between the prompt and the reply: the
statement gives the prompt's size, and a reply cut short there is told to use a model with a
larger context or a larger `num_ctx`, not a cap. The panel file names every
reader that was asked, so a round in which one provider failed shows as incomplete, and
running the command again asks only for what is missing.

A model files a review record; its verdict decides nothing. Its reading does count: it
completes that reader's part of the remit, and the severity it gives each finding decides
which ones bind. G11 reads the records as it reads one written by hand: every major
finding, from any reader, has to be answered with a `resolution` or an `overridden`
before a submission build. A reading made by hand or by an agent counts beside the
models' (`manuscript-guard review --record <reviewer> --round <n> --reading <who>
--verdict <verdict>`).

What the reader wrote is sealed: a filed reading carries `reading_sha256`, a digest of
its verdict, summary, rejection tests and findings, and a finding made minor, reworded or
deleted afterwards is `reading-altered`, which fails a submission. The answers are not in
the seal. A model's reading is sealed when it is filed; one written by hand is sealed
once its findings are in, with `manuscript-guard review --seal <reviewer> --round <n>`
(and `--reading <who>` for a named reading). A record that is not YAML is not sealed, nor one with
a key written twice in one place, of which YAML would keep the last alone: the line is named.

**A person's reading can be filed whole**, with `manuscript-guard review --finished FILE`: it
writes the record those two commands would have written, sealed. FILE is JSON or YAML:

```yaml
schema: manuscript-guard/finished-reading/1
round: 1
reviewer: statistics            # who they stand for, as the panel has it
reader: Ada Example             # who read
manuscript_sha256: 9f2c...      # what `review --digest` printed before they began
verdict: minor-revision
summary: The estimate is sound, and one interval has no level.
findings:
  - severity: major             # or minor, or comment
    quote: a lower bound of the confidence interval   # the words it is about
    finding: Say which level.
```

A finding may also say `where`, `ask` and `missing`, as in a record; its id is given to it. A
reviewer who is on no panel yet needs a `remit`, what they look at. Where the manuscript has
changed since that digest was taken, nothing is filed: read what changed, and put the new digest
in. A seal is written once, so `--dry-run` first says which quotes would be found, and files
nothing.

The same command files a person's reading of a figure, where FILE is of the other kind,
`manuscript-guard/figure-reading/1`: the figure, the digest of the picture they looked at, and what
they saw under each of the seven questions ([serve.md](serve.md#a-persons-reading-of-a-figure-figurefinish)
has its form). A figure read before keeps that reading too, as `<name>.earlier-1.review.yaml`, and
`review --figures` names who made it. `check` goes by the newest.

**Each finding quotes what it is about.** A reader given only the title and abstract raised
every defect the example's first panel found, so a finding is no evidence that the paper was
read. A finding gives `quote`: at least four words copied from the manuscript, two whole
cells of one row of a table or more, or for something missing the heading of the section
where it belongs; a shorter quote is told it is too short. When the reading is filed,
each quote is looked for in what the reader read: by `review --run` in the manuscript as
each model was sent it, its values printed, and by `review --seal` in the files whose
digests the reading carries, as they are written and as the build prints them. It is found
as G7 finds a quote in a source, whatever the white space, curly quotes, dashes and
Markdown's marks, a link read as its text, as whole words and in order where words are left
out with "..."; a piece between elisions counts towards the four words only with two words
or more. What was
found is kept as `quotes`, sealed with the reading. `check` and `review` count the anchored
and unanchored findings apart, and a reading with unanchored findings is a note
(`finding-unanchored`) at every stage; an unanchored major finding is still to be answered.
A model must quote, so its finding with no quote is unanchored; a person may leave one out.
Where a file the reading read has changed before it is sealed, the quotes are not looked
for, and the seal says so. A design round's readers are not asked to quote.

**`review` shows which readers quote one sentence.** With each anchored quote, the reading
keeps the sentence it stands in and the section over it, found and sealed when the reading
is filed: a heading's title is at its heading, a quote across two sentences at both, and one
whose words stand twice, in the abstract and in the Results, at each. Under each reading,
`review` shows the sections its quotes fall in (`quotes in: Abstract 5, Methods 1`); under
each round, every sentence two readers or more quote, with the readers and their findings,
each reader counted once however many remits it read. It decides nothing, and it groups
places, not problems: readers who quote one sentence may each be saying something else.
Readings sealed before places were kept are counted and not placed.

**A finding can carry the wording it asks for, and you decide it in Word.** A finding may
hold `edits`: the manuscript's words as they stand (`old`, enough of them to appear once in
its prose) and the words to put in their place (`new`). Every model is offered this, ten
edits a reading at most; a reading written by hand or by an agent can hold them too, before
it is sealed. They are sealed with the reading, so an edit changed afterwards is
`reading-altered`.

```bash
manuscript-guard review --suggestions --round 2
```

writes `build/suggestions/round-2.docx`: the document as `build --offline` prints it, each
edit a Word tracked change under its reader's name, with its finding as a comment. It is
for you, not for the journal. An edit is written only where it can be placed exactly: its
words found once in the manuscript's prose and once in their paragraph as the build printed
it, in a paragraph the round trip brings back, holding no markup, and changing no number,
binding or citation, which is the rule `reworded` holds a rewording to. Emphasis, code or a
link beside the words stays as it is, and emphasis around them goes round the new words, as
Word shows them; words that cross the edge of the markup, or would make the paragraph read
otherwise than Word shows it, are not written. Each one that is not is listed with the
reason, and stays a finding to answer in its record.

In Word, accept or reject each change. To refuse one with a reason, reply to its comment.
Run again, the command first copies the document you answered in to
`round-2.edited-<date>.docx`, and says how to import that. Then:

```bash
manuscript-guard import build/suggestions/round-2.docx --apply
```

`import` refuses the document while any of the panel's changes is undecided. The accepted
words are written into the source where the edit found them, so the markup beside them
stays; anything else you changed in that paragraph is merged as any rewording from Word is.
Where the words can no longer be written there exactly, the paragraph is refused with the
reason. Each finding is answered in its record: an accepted edit becomes its `resolution`, dated; a refused one with your
reply becomes its `overridden`, with the reply as the reason and its author as
`overridden_by`. A refused edit with no reply leaves its finding open, since turning down a
wording does not answer what the finding says. Nothing in the reader's words changes, so the
seal still holds.

`review --suggestions --json` writes no document. It prints each edit with the file and the line
where its words stand today, or why it cannot be put in, for a program that shows it in the text
([serve.md](serve.md#the-wordings-a-round-asks-for-review)). Taken there, it answers its finding as
one accepted in Word does.

## What a provider keeps

Once a request has arrived, what the provider keeps of it and what it does with it are set by
its terms, and the terms change. The table is what each built-in provider's own pages said on
2026-12-24 of an account that has a key and no agreement beyond the standard terms, with the
name `review: models:` gives the provider in brackets. An agreement your university or company
has signed with a provider may say otherwise. Read the pages before the first run, and again
when you add a provider.

| Provider | Kept by default | Used to train models | Keeping nothing | Its pages |
|---|---|---|---|---|
| OpenAI (`openai`) | up to 30 days, in the logs kept to watch for abuse; what its checks flag may be kept longer and read by people | no, unless you opt in | zero data retention, once OpenAI has approved it | [Data controls](https://developers.openai.com/api/docs/guides/your-data), [Services agreement](https://openai.com/policies/services-agreement/) |
| Anthropic (`anthropic`) | deleted within 30 days; a request flagged under the usage policy up to 2 years, and its safety scores up to 7 | no, unless you opt in | zero data retention, once Anthropic has approved it for the organisation; not for the models it calls covered, Claude Opus 5.6 among them, which it keeps for 30 days | [Retention](https://privacy.claude.com/en/articles/7996866-how-long-do-you-store-my-organization-s-data), [Zero retention](https://privacy.claude.com/en/articles/8956058-i-have-a-zero-retention-agreement-with-anthropic-what-products-does-it-apply-to), [Covered models](https://privacy.claude.com/en/articles/15425996-data-retention-practices-for-mythos-class-models), [Commercial Terms](https://www.anthropic.com/legal/commercial-terms) |
| Gemini (`gemini`) | 55 days, for abuse monitoring; its page makes no difference between paid and unpaid use | on a project with no billing account, yes, and human reviewers may read it; with billing, no | none found | [Terms](https://aistudio.google.com/docs/terms), [Usage policies](https://aistudio.google.com/docs/usage-policies) |
| Mistral (`mistral`) | as long as the agreement runs, and for 30 days after it ends; in the EU unless you use the US endpoint | on the free plan it may, until you opt out; pay-as-you-go has a switch to opt out, and its pages do not say whether training is on until you use it | zero data retention for stateless API calls on pay-as-you-go, which is what the panel makes, on request and at Mistral's discretion | [Commercial terms](https://legal.mistral.ai/terms/commercial-terms-of-service), [Data processing addendum](https://legal.mistral.ai/terms/data-processing-addendum), [Training](https://help.mistral.ai/en/articles/347617-do-you-use-my-user-data-to-train-your-artificial-intelligence-models), [Opting out of training](https://help.mistral.ai/en/articles/455207-can-i-opt-out-of-my-input-or-output-data-being-used-for-training), [Where data is stored](https://help.mistral.ai/en/articles/347629-where-do-you-store-my-data-or-my-organization-s-data), [Zero retention](https://help.mistral.ai/en/articles/347612-can-i-activate-zero-data-retention-zdr) |
| DeepSeek (`deepseek`) | as long as it says it needs, on servers in mainland China | yes, its privacy policy says; it names a switch in its own app and an address to write to, and does not say that either covers the API | none found | [Privacy policy](https://cdn.deepseek.com/policies/en-US/deepseek-privacy-policy.html), [Privacy policy in Chinese](https://cdn.deepseek.com/policies/zh-CN/deepseek-privacy-policy.html), [Platform terms](https://cdn.deepseek.com/policies/en-US/deepseek-open-platform-terms-of-service.html) |
| Moonshot outside mainland China (`moonshot`, `kimi`) | as long as it says it needs, on servers outside your own country | yes, its terms say, unless you arrange otherwise with it; its privacy policy takes a request to opt out, and does not say that this covers the API | zero data retention for enterprise customers, on request | [Platform terms](https://platform.kimi.ai/docs/agreement/modeluse), [Privacy policy](https://platform.kimi.ai/docs/agreement/userprivacy), [Zero retention](https://platform.kimi.ai/docs/guide/zero-data-retention.md) |
| Moonshot in mainland China (`moonshot-cn`) | as long as the service needs it, in mainland China, under its law | yes, its service agreement lets it use what you send and what it returns to improve its models; no way to refuse found | none found | [Service agreement](https://platform.kimi.com/docs/agreement/modeluse), [Privacy policy](https://platform.kimi.com/docs/agreement/userprivacy) |
| OpenRouter (`openrouter`) | OpenRouter says it keeps no request by default; the provider it passes one to keeps what that provider's terms say | not by OpenRouter, unless you opt in; some of the providers it passes requests to do | routing to zero-retention endpoints only, which you can require for the account | [Privacy policy](https://openrouter.ai/privacy), [What it collects](https://openrouter.ai/docs/guides/privacy/data-collection), [Choosing providers](https://openrouter.ai/docs/guides/routing/provider-selection), [Zero data retention](https://openrouter.ai/docs/guides/features/zdr) |
| Ollama cloud (`ollama`, a model that Ollama passes on, whatever its name) | not kept beyond the request, it says; some models are hosted by partners it holds to no logging | no | nothing to ask for, since it says it keeps nothing | [Privacy policy](https://ollama.com/privacy), [Cloud](https://docs.ollama.com/cloud), [Questions on the cloud](https://docs.ollama.com/cloud/faq) |
| Ollama on your machine (`ollama`, a model that it runs there) | nothing leaves the machine, unless the server there passes it on | no | nothing to ask for | none needed |

What is easy to miss in it:

- **Gemini.** A key from a project with no billing account is the unpaid service, and its terms
  say to send it nothing confidential. Free use from the European Economic Area, Switzerland
  and the UK is under the paid terms.
- **Mistral.** The switch is in Mistral's admin panel, under Privacy. Look at it before the
  first run.
- **Moonshot in mainland China.** Both pages are in Chinese, and neither names
  `api.moonshot.cn`, the address the panel calls.
- **OpenRouter.** OpenRouter passes each request on to another provider, and the panel sends no
  routing instructions. In your OpenRouter account's privacy settings, route to no provider
  that trains on what it receives, or only to zero-retention endpoints.
- Where zero data retention needs the provider's approval (OpenAI, Anthropic, Mistral, and
  Moonshot outside mainland China), it is agreed account by account. Until the provider has
  agreed it for yours, a request is kept as the second column says.

Where the data custodian decides which providers the manuscript may go to, the table and its
pages are what to show them.

A program that puts the question to you itself, the desktop app for one, gets the same words from
`review --providers --json` and `review --run --dry-run --json`, with who receives what and how
much ([serve.md](serve.md#asking-before-the-panel-sends-review)).

## Choosing who reads

`review --panel` says who reads the round that is to come: each reviewer, what they look at, why
the paper needs them, and who reads as them. It sends nothing and writes nothing.

```bash
manuscript-guard review --panel                     # who reads the round, or whom it would start from
manuscript-guard review --panel --start             # writes review/panel-1.yaml as it was shown
manuscript-guard review --panel --reviewer statistics --read-by "Bo Sample"
manuscript-guard review --panel --reviewer ethics --remit "Whether consent is said." \
  --why "The data are of patients."
manuscript-guard review --panel --reviewer adversarial --remove
```

A panel you write yourself goes in `review/panel-<n>.yaml`, `panel-1.yaml` for the first round. A
file of another name, `panel-01.yaml` for one, is no round: `check` says so, with the name to give
it. A run sends nothing in its place where its name gives the round that is run, or where no
round has a panel yet.

A first round starts from the engine's own four reviewers, who assume no field. A second starts
from three others of its own, or with `--from before` from the reviewers of the first, and any
later one from those of the round before. A panel fitted to your paper sees more, so say with
`--rationale` why it is what it is.

- `--reviewer` changes the one it names, or adds one, which needs `--remit`. Every other line of
  the file stays as it is, comments included. A round with no panel yet gets its file with the
  change in it.
- `--read-by` says who reads as that reviewer, once for each: a model of `review.models`, or a
  person's name. An empty one takes the list out, and then every model of `review.models` reads.
- **Once somebody has read, what they were asked stays.** Their reading answers the words it was
  given, so the reviewer is neither reworded nor taken out, nor is a reader who has read. Somebody
  else can still be asked.
- With `--design` it is the panel of a round that reads the analysis plan.

G11 then asks for a reading by each reader the panel names. You can also write the file by hand.

## Answering a finding

Say what was done, or why the finding is left as it is and which author decides that:

```bash
manuscript-guard review --answer R1-03 --in review/round-1/biostatistician.yaml \
  --done "The Methods now name the case definition."
manuscript-guard review --answer R1-04 --in review/round-1/biostatistician.yaml \
  --leave "The data hold no dates of onset." --as "Ada Example"
```

It writes the answer under the finding, dated, and leaves every other line of the record as it
is, comments included; a second answer takes the place of the first, and `--take-back` opens the
finding again. The same command answers a comment that a co-author left in Word, in its record
under `review/comments/`. It refuses a name that `authors.yaml` does not have, with
`--record-digest` a record that has changed since it was read, and an answer to take out that has
a comment of yours beside it or under it, which would go with it: move that above the answer
first. In Claude Code an agent that runs it with `--leave` has the question put to you first: it
records your decision in your name. You can also type `resolution` or `overridden` in the record
yourself.

Where the rounds stand once they are read, `review --json` says as data: each reading, what it
raised and what was answered, and the comments co-authors left in Word
([serve.md](serve.md#what-review-prints)).

## Comments a co-author left in Word

A co-author's comments are not a panel's reading, and they are not lost either. `import
--apply` files each comment of a returned document in
`review/comments/<manuscript|supplementary>-<build>/<commenter>.yaml`, outside every round:
the comment word for word, its replies, the words it was made on and its paragraph. G11
reports each one until it has a `resolution` or an `overridden` reason, whatever its
severity, and `check --stage submission` fails while one has neither. The records are sealed
like a reading, so a comment reworded or deleted by hand is `comments-altered`, and they
never go into a build or the submission pack. The word-roundtrip skill has the details.

[Back to the README](../README.md)
