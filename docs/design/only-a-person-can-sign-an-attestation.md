# Only a person can sign an attestation

`attested.yaml` exists to record that **a named human read something the toolkit could not
retrieve, and takes responsibility for the value**. A language model cannot take
responsibility, so the gate rejects an `attested_by` naming a model — claude, gpt, gemini,
"an AI assistant" and their relatives are all refused. Every other record a person signs is
held to the same rule: a judgement of a passage, a decision to take a method, an exception
for a work nobody can store, a topic left out, a search run by hand.

This is not decoration. Without it, the one file whose entire purpose is human
accountability is the easiest file in the project for an agent to fill in on the author's
behalf, and the guarantee evaporates silently. The skill instructs the model to draft the
entry, leave `attested_by` empty, and ask. And the write hook puts an edit that names an
attester to the person before it is made (see "The plugin: skills for judgement, hooks for
the moment of the mistake").

A statement shorter than eight words also warns: "Read it." records nothing a reader in two
years could act on.

## A person may bear a model's name

The names of models are words people are called by. Until 2026-12-24 any of them anywhere in a
signature refused it, so Claude Bernard, Jean-Claude Dupont and Gabriela Mistral could sign
nothing. "Ai" had been taken off the list before them, for Ai Tanaka, and for the reason that
still decides: refusing a real co-author's signature is a worse failure than letting a careless
one through, since anyone setting out to sign as a model can write any name at all.

Of 27,893 names cited in 200 papers of PubMed Central, 15 were refused when written with
initials: twelve were "A.I.", as in A.I. Caplan, two the surname Bot, and one Claude. A lawyer's
"Jane Smith, LLM" was refused as well, and "Anna Keller, research assistant".

So a name that holds a model's word is read by the words beside it (`names_a_model` in
`signatures.py`, the one place that decides; Basile, 2026-12-24):

- **Claude, Gemini, Llama, Mistral, Sonnet and Bot** are a person's beside another name with
  its capital, before it, after it or joined by a hyphen, and with the family name first. Alone,
  without capitals, with a number, or beside a word that goes with a model (a family or a size
  it is sold in, a product, a maker, an agent's part, "with"), they are a model's. Max and Saba,
  which a model is sold as too, are given names before the word and not after it: Max Claude is
  a person, and "Claude Max" is not.
- **Fable** is a model's in three places: where it is the whole signature; where it is, with its
  version, the whole of one of its parts, as in "Ada Example, Fable 5.2"; and beside another
  model's word. Everywhere else it is a word like any other. A date in figures is no version:
  "Smith, Fable 24/12/2026" is a person.
- **A.I. with its points** is a person's initials beside a surname. "AI" is always a machine.
- **IA and KI**, AI in other languages, are a machine's beside a model's name and in capitals:
  "Claude IA" is refused, and Ia and Ki are names. The same goes for the acronym in Russian and
  Ukrainian, and for the words in Chinese, Japanese and Korean.
- **LLM** after a comma and a whole name is the degree, and **an assistant** there, or in
  brackets, is a job. "Assistant Professor" is one before a name as well, as in "Assistant
  Professor Keller". Alone, or after a dash, it is refused.
- **Each name in a signature is read for itself.** "Ada Example with Claude" and "Ada Example &
  Claude" name a model, and are refused, and so are the two on two lines or either side of a tab.
- **An address is no name.** Claude Martin may sign with claude.martin@example.org after it, and
  a person's name with claude@anthropic.com after it is refused. The names on its two sides are
  two: "Ada Example <ada@example.org> Claude" is refused.

The list of models had also fallen behind: "Fable 5.2", signed without "Claude", passed as a
person. Fable is on it now (Basile, 2026-12-24), and so is Mythos, which nobody is called. Nobody
called Fable had been refused before, and two rounds of review found the names that a rule like
Claude's took from them: "J Fable", "jane fable", "Jane Fable 24/12/2026". So Fable has the
narrow rule above, and what it lets through is in Known gaps.

The list of authors would have been exact, and was not taken: a librarian who ran a search and a
reviewer whose report is checked are on none. What the rule costs is a product it has no word
for, "Claude Aurora", which reads as a surname. That is in Known gaps, with the names it still
refuses.
