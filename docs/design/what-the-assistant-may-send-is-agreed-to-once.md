# What the assistant may send is agreed to once, and held by a fingerprint

The desktop app's assistant answers questions about a paper with a model the person chooses. The
model reads the paper through tools, so what goes to its provider is not known when the
conversation starts: it depends on what the model asks for. The review panel's yes is to a list of
requests that exist already ([A panel read by several
providers](a-panel-read-by-several-providers.md)). This one is to what may go.

`panel/assistant/` holds it, with the turn that sends ([A turn of the assistant keeps no key and can
go on](a-turn-of-the-assistant-keeps-no-key-and-can-go-on.md)). Like the rest of `panel/` it is
imported by no gate. Nothing is wired into `serve` yet, and no person is offered it.

## What the yes is to

- the paper, by its folder;
- the provider, the API it is asked through and its whole address, with the address that the Ollama
  here passes the model's calls on to;
- the model, with its name there where it is passed on. Of a model named as Ollama names its cloud's
  (`-cloud`) that Ollama is not asked, so the yes holds its own name alone, which says that it goes
  to Ollama's servers;
- what the provider's own pages say it does with what it is sent (`data/provider_terms.yaml`);
- the kinds of things that may go: the person's messages, the paper, its results, its references,
  the passages kept from cited works, and the analysis code. Each is held with the words it was
  asked in, so that a yes given before the question said more is no yes to it.

`fingerprint` stands for all of it. The person is asked once per conversation (Basile, 2026-12-26):
before each message was rejected, since somebody who says yes thirty times stops reading, and once
per paper too, since that yes may be months old. So the yes has to hold for as long as the
conversation does, and each turn works the agreement out again and refuses where the fingerprint is
another. A provider pointed elsewhere, a model that Ollama now passes on and a signature the data
custodian took back all stop a conversation under way.

The day the terms were read is not part of it: the same terms read again are what was agreed to. Nor
is the key, which is said by its variable's name alone.

**Data files are never sent**, and no kind stands for them.

**What the paper holds is said** (Basile, 2026-12-28): its authors' names, the records of its reviews
and its co-authors' comments go with it, since `check` quotes them, and "the paper" alone does not
say so. Rejected: a kind of their own, which `check` would then need a yes to before it could run.
The code is said to hold the scripts that draw the figures, which `read_code` gives too.

**The code can be left out.** An analysis script can hold a password with no name beside it, a
patient's initials, a server's name or data typed in it, and no filter finds all of these. So the
question says so in these words, and the person can leave the code out of the conversation and say
yes to the rest. It is in unless they do (Basile, 2026-12-28). Rejected: one yes for everything,
which costs whoever will not send their code the whole assistant; and the code only where it is
asked for, since most people would not ask and the Methods would then go unchecked against it.

**The journal's letter has a yes of its own**, for one round and one provider at its address.
Another model of the provider's asks nobody again, unless the Ollama here does not send the two to
the same address: one runs here and the other is passed on, in either order, or they are passed on
to two addresses. A model named `-cloud` has no address here, so between it and one that Ollama gave
an address for the person is asked again, even where both go to Ollama's servers. Many journals treat
the letter and the reviewers' comments as confidential, which the paper's authors cannot decide for
them. The yes for the conversation is no yes for the letter, and the question says to look at the
journal's rules first.

## What stops it

`stops` says why nothing may go whatever the person says, and there is then no fingerprint to agree
to:

- the data custodian restricts sending and has not signed for the provider
  ([A named person signs what an agent must not](a-named-person-signs-what-an-agent-must-not.md));
- the Ollama on this machine has not said whether it runs the model here;
- that Ollama says the model cannot use tools, which it lists for each of its models. Of any other
  provider's model this is not known beforehand, and the document says so.

A custodian who signed for the paper and not for the code stops nothing: the code is left out, with
who can sign for it. If they sign during the conversation, the person is asked again before any code
goes.

## The documents

`assistant-sending/1` and `assistant-letter/1`, in `contracts/schemas/`, hold what a front end asks
the person with, its words among them. A front end in another language goes by the kinds and the
fields.
