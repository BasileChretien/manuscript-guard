# What is said of the paper outside it

A post, a press release, a plain-language summary and a graphical abstract each restate the
paper for readers who will not read it, and none of them passes through the gates. The
`communicate` group holds them to the paper (`communicate/`; the page is
[docs/communicate.md](../../docs/communicate.md)). It is opt-in, `communication.enabled` in
paper.yaml, and `check` never reads `communication/`: a draft post must not fail the paper,
and the paper's gates must not depend on a folder an author may never make.

Everything a text says comes through the **brief**, `communication/brief.yaml`: the paper's
own sentences, each quoted from the file it names, which the check holds it to. A text names
the statement a claiming sentence restates by an anchor that prints nothing, and is held to
it: its facts (`reworded.facts`, the bindings, citations and numbers) are among the
statement's, and its claim is no stronger (`claims.compare_pair`, which reads the two whole,
since a paraphrase shares no sentence with its source to be lined up by). The author decided
on 2026-10-28 that a stronger claim fails, with a per-sentence `allow:` and its reason in the
text's front matter (decision 1), that only a claiming sentence needs an anchor (decision 2),
that a graphical abstract with no journal rule is drawn at a default size with a note
(decision 4), and that it is one `communicate` group (decision 5). On 2026-10-29 he decided
that the paper said to be out before it is fails only on the exact signal, its own DOI or
URL linked (`comm-status-ahead`), and that words saying so only warn (`comm-status-words`). The scaffold infers nothing
a person should decide: every finding is written secondary, and the author marks the primary
one.

The graphical abstract is drawn from the brief with `xml.etree`, the same bytes from the same
inputs, each line naming its statement and its values, so that the check can hold each line
to its statement and each value to the results now (`comm-ga-stale`), which a picture drawn
by hand cannot be held to. It is held to the journal's `graphical_abstract` rules by the
checks G3 and G4 hold a figure to, called on its path (`figure_files.check_file`,
`figure_colours.colour_findings`, `figure_alt.alt_text_findings`), not copied. Nothing but
`communicate publish --post` and `communicate orcid` sends anything (below).

**The texts are written from the brief** (`communicate build`, `communicate/build.py` and
`drafts.py`), and held to the check before they are written: a text the check would fail is
not written, and the build says why, so that what it writes passes as written, its slots
apart. That is the guarantee, rather than templates trusted to be right: a statement of
several sentences, one too long for a post, a brief with no limitation, a binding nothing
emits each stop the text that would carry it, by the check's own reading. Each sentence taken
from the brief is anchored to its statement sentence by sentence (`drafts.anchored`), since an
anchor belongs to one sentence and a statement may hold several. What the tool cannot write,
a headline, a quote, plain words, is a slot, `<!-- write: … -->`, which prints nothing, and
the research-communication skill says how an agent fills one from the brief alone. The
embargo alone is not held against a text the build writes: a text is drafted before it lifts
and shared after. The paper is linked only once `publication.status` says it is online. A
text that exists is never written over without `--force`, since it may hold what an author
wrote into its slots, and an `overview.svg` that exists is kept the same way, since it may
have been edited by hand. The overview slide is drawn as the graphical abstract is, and an
SVG a text attaches is held line by line as the graphical abstract's are, each finding of it
reported once where the graphical abstract's folder holds it too. A post and a thread carry a
statement without its bracketed citations and its marks of emphasis, which would read there
as a mention and count against the limit, and the preview counts a post by the check's own
`post_length`. With no deposit the data announcement is not due: a build of every channel
passes over it and says why, and only a build that names it refuses it. A translation, a
text whose `language` is another language's tag (`ja`, `ja-JP`), is held to its numbers,
bindings, anchors and facts, not to the claim ladder or G6, which read English only; a
`language` that is English's tag or no tag at all, `English`, is held in full, since nothing
then says the text is not English. `lookup --paper` sends nothing for a DOI that is not one,
`https://doi.org/10.1/x`, and reads a work whose `DOI` is empty as an answer that did not
come.

**What is due** is read from paper.yaml's `communication.triggers` against `publication:`
(`lifecycle.py`): from acceptance, once online, and a number of days after
`publication.published_on`. `communicate status` answers for the day it is run, and
`--prepare` writes what is due and not written. Nothing runs in the background: a scheduler
would act when nobody is looking, and the author decides when a text goes out.

**What may be shared** (`sharing.py`): a document a text attaches is an upload of the version
its front matter names, to the place its channel puts it, held to the profile's `sharing`
block (`comm-sharing-not-allowed`, `comm-sharing-unknown`), and its `embargo_months` read from
`publication.published_on`. A link to the DOI is no upload, with a policy or without one. The
embargo (`publication.embargo_until`, `comm-embargo`) holds every text; a time with no zone is
read twelve hours behind UTC, where it comes last, so that a text is never read as free to go
while the embargo still holds somewhere, and one that cannot be read holds.

**The paper's own DOI** is asked of Crossref by `lookup --paper` (`lookup/paper_doi.py`),
through the lookups' injected transport, and the answer kept in
`communication/lookups/crossref.yaml` with the digest of what it says; `communicate check`
reads it offline (`own_doi.py`): a DOI Crossref did not know, or whose title there is not
paper.yaml's, warns. Only the DOI is sent, and only by the command that asks.

**An approval, then a post** (`communicate approve`, `communicate publish`; `approval.py`,
`publish.py`, `adapters/`). A post is public under one person's name, and once read cannot be
unread, so the tool posts only what that person approved as it stands, and only when they ask.
`communicate approve --as <author> <channel>` writes `communication/approvals/<channel>.yaml`
(`by`, `on`, `text_sha256`, `attachments_sha256`, `check_clean`), and refuses while the check
fails the text, the embargo apart: a text is approved before the embargo lifts and posted
after. The text's digest is of the file and of each post as printed, each binding its
display, and of each image's alternative text, so that an edit of the text, of a value it
binds or of an alternative text stales the approval; the attachments' digest is of each file
it attaches. Who approves is one author `authors.yaml` names, the one whose account posts the
text (decision of 2026-10-29, as recommended; Basile to be asked, the alternative being the
corresponding author only): a post is one person's, from their own account.

`communicate publish <channel>` without `--post` sends nothing: it writes the exact bodies of
the requests `--post` would send to `communication/outbox/<channel>.json`, what the service
answers and the moment of posting in angle brackets and no credential, and writes the preview
again. `--post` posts a Bluesky or Mastodon text only past the embargo, with the check passing
the text (its own findings, the brief's, paper.yaml's, and the graphical abstract's where the
text attaches it; another text's failures do not stop it), no slot left to write, each image
a PNG, JPEG, WebP or GIF with its alternative text in the front matter (`alt:`), an approval
whose digests are the text's now, the text not posted on that channel before, nor the same
posts as printed with the same files (`printed_sha256`, the digest of the language they are
sent with and of each post and each alternative text as printed, so that a comment added and
approved again does not post them twice), whether that thread was posted whole or abandoned
part-way, and no other thread of the channel left part-way. The
credentials are read from the environment only (`BLUESKY_HANDLE` and `BLUESKY_APP_PASSWORD`,
`MASTODON_BASE_URL` and `MASTODON_TOKEN`); where they are not set it prints what to paste
where, and exits 0. What the service answered, each post's URI or id, its link and when, is
recorded in `communication/published/<channel>.yaml`, each post as it is posted. A thread that
stops part-way (decision of 2026-10-29, as recommended; Basile to be asked, the alternative
being to refuse and leave it to the author) is recorded as far as it went; posting it again
whole is refused, and `--post --resume` posts the rest, its first post replying to the last
recorded. While it stands part-way another text is not posted on the channel, since an edited
thread posted whole would stand beside it; `publish <channel> --abandon`, the author's (the
hooks put it to the person), records it as left as it is, and a new one may begin: another
text, since its own posts are up, and on Mastodon within the hour the same keys would be
answered with the abandoned thread's statuses. A post's
key is written down before it is sent, a Bluesky record key (a TID of the moment, each above
the last made in the run, since Windows' clock can answer one moment twice) or a Mastodon
`Idempotency-Key` (the digest of the text, of the attached files and of the post's number, so
that a corrected image under the same name is another status), with the moment
(`pending_at`): a post whose answer was lost is asked for by its key before it is sent again
(Bluesky; only `RecordNotFound` is read as no post), or sent again with the same key
(Mastodon). Mastodon keeps a key for an hour: past `mastodon.KEY_LIFETIME`, fifty minutes,
`--resume` refuses and sends nothing, and the author, who has looked at the account's page,
says `--was-posted <link or id>` (that status is asked for, held to be the account's, no
boost, made from `SENT_BEFORE` before the post was sent to `KEY_LIFETIME` and `SENT_AFTER`
after it, and to reply to the post before, and recorded; a link's default port is read as the
scheme's) or `--not-posted` (sent under a new key). Nothing
here matches a post by its content. A request refused before it was acted on (a 4xx,
refused credentials, a 429 asked twice) clears a key set in that run: nothing was made. A key
an earlier run left is cleared only once its post is recorded, since that post may be up.
`publish researchgate --done` is refused with no `researchgate.md`, whose digest it records.

The adapters send through a transport given as an argument; the default refuses while
`MANUSCRIPT_GUARD_NO_NETWORK` is set, which the test suite sets, so that a test that forgot its
own transport fails rather than posting under somebody's name; the loopback tests give the
one that sends. Bluesky's links are facets at their UTF-8 byte offsets, since atproto counts a
facet in bytes and a text with an accent before a link marks the wrong letters in characters.
Every secret, the app password, an e-mail address given in the handle's place, the
session's tokens, Mastodon's token, is kept out of every URL, file and message (a handle is
public, and a `did:web` account's DID holds it), each message scrubbed of
it whole or in part (`deposit/remote/http.scrubbed`), and a refusal of the credentials is said
in our words, since a service's can quote them. LinkedIn's adapter is deferred: posting needs
an app of the author's, reviewed by LinkedIn, and a token of sixty days, so `publish linkedin`
prints the text to paste. ResearchGate has no interface a tool may post through: `publish
researchgate` prints the steps, and `--done` records that the author took them. A press
release, a pitch and a newsletter are e-mail drafts, and nothing sends an e-mail.
`communicate orcid` reads each author's public ORCID record for the paper's DOI, by the iD in
`authors.yaml`, writes nothing, and says that a DOI not found may be kept private.

The hooks refuse an agent's `communicate publish --post`, read as `deposit --publish` is read
(`hooks._posts`), and put to the person an agent's `communicate approve` and `publish
researchgate --done`; an agent's edit of `communication/approvals/` or
`communication/published/` is refused. An agent may run `publish` without `--post`.
