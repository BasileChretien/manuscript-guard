# A named person signs what an agent must not

Some findings are not the author's to close. A warning about a model the analysis fitted is
the statistician's to judge, and an author who dismisses it has judged a question that was
not theirs. `authors.yaml` names people for roles under `roles:`: the statistician, the data
custodian, and the person responsible for ethics approval with the approval's reference. A
role names an author as `approve --as` does, or someone who is not an author, by name. The
corresponding author is the one `corresponding: true` marks, and no second place names them.

A gate that raises a finding only one of them may close hands it to `sign_offs.settle` with
the role, an id and the digest of what is signed. For G15 that is every warning about a
model: those of one code on one model are signed together, bound to their messages and to
the card of each model they name. `manuscript-guard sign --as <person> --finding <id>` writes
the digest to a file under `approvals/sign-offs/` named by the id, its letters with eight
characters of the SHA-256 of the id itself, not of what is signed, after checking that
`--as` names the person the role names. The finding is then reported as information that says who signed it and
when, with what they said. A sign-off of something that has changed since, one by someone
the roles no longer name, and one copied to another finding count for nothing: the warning
stands, and its hint names who signs it and the command. Unsigned, a warning stays a
warning, as before. The record lives beside the authors' approvals, and the hooks put to the
person an agent's `sign` and an agent's edit of the file, as they do an approval. An author's
word for the AI use no record shows, `declare ai-use`, is held the same way ("The AI-use statement
names the models the records hold", "An author declares the rest").

The corresponding author signs one thing: the journal's rules that no gate checks. A
journal profile keeps each rule of the page that no gate holds under `manual:`, with its
quote (item 50), and until now nobody was asked to hold the paper to them. G4 now raises them
as one warning, `journal-manual-unsigned`, naming the rules, which the corresponding author
signs off once they have checked the paper against each, bound to the rules, their quotes
and the page's digest: a rule added, a quote changed or the page read again wants a new
signature. `submit` puts them in the pack as `journal-checklist.md`, each rule with the
page's words and a box to tick, and says under them who signed them off and when, or who is
to. The corresponding author is the one author `corresponding: true` marks; with none
marked, or more than one, the hint says to mark one.

A profile a year old is warned of (`journal-profile-stale`), and the page is read again:
`manuscript-guard journal --reread <file>` takes the page as it now stands, as text, and
prints its difference from the stored page and, for each rule of the profile, `manual:` ones
among them, whether its quote is still on it. A rule whose words are gone is the one to read
again; the difference shows the rest, a rule the page added among it. The command writes
nothing and exits 1 where a rule's quote is gone: adopting the page, saving it over the
stored one and recording its digest, which the command prints, is the author's.

G15's warning about a model kind the Methods name and the analysis did not fit is not
signed: it is about the prose, and its hint already says when there is nothing to do. The
ethics lead signs nothing yet, and the small-cell exception is not a signable finding.

The data custodian authorises a model provider. Many data-use agreements forbid sending the
data, or what is computed from them, anywhere the custodian has not agreed to, and a panel
read by a model sends the manuscript, results and all, to whichever provider `review.models`
names. Where `paper.yaml` says the custodian restricts that (`custodian: {restricts_sending:
true}`), `review --run` sends to a model that the built-in Ollama says it runs on this
machine, and to any other provider only once the data custodian `authors.yaml` names under
`roles:` has authorised it, with `manuscript-guard sign --as <them> --finding
G11/custodian/send-to/<provider>`. The sign-off is bound to the provider's name, its
address, and whether a server on this machine passes its calls on, and to whom where that is
not to Ollama's servers, so a provider pointed elsewhere, or an Ollama cloud model where
only local ones were authorised, wants it again. A run with a provider not authorised sends
nothing, writes nothing, and says who authorises it; a dry run says that a run would send
nothing, and writes the requests for the custodian to read all the same. Only the built-in
Ollama is taken at its address, for a model that it says it runs there: its cloud's models
under any other name were once let through, by their names alone (2026-12-27). A provider
the author adds under `review.providers` is authorised whatever its address, because one at
localhost may be a router or a tunnel that sends what it receives elsewhere, and was sent to
unasked (round 1 of #323). The design round sends the plan, and is held the same way.

The desktop app's assistant is held to the same rule, for a provider that `review.models` need not
name, and it can read the analysis code, which the panel never sends. The code has a signature of its
own, `G11/custodian/send-code-to/<provider>` (Basile, 2026-12-28). The first keeps its meaning, the
paper and its results, for the panel and the assistant alike, so that nobody signs again; without the
second the assistant works and never sees the code. Rejected: one signature for the assistant that
covers all of it, since a custodian who refuses the code would refuse the assistant; and the code never
sent where sending is restricted, since the Methods of those papers could not be checked against it.
The scripts that draw the figures go with the code, and its signature says so. One given before they
did was for less: it is asked for again, with the reason.