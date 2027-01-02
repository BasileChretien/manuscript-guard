# A co-author approves the paper on their page

`approve --as` is typed where the project is. A co-author who has nothing installed approved by
e-mail, and the author typed `approve` for them, which records that somebody said so. Their checker
page already shows them the whole paper ("A co-author reads the paper where its checks are"), and
its answers file already comes back. So the page now asks for the approval too, and `checker import`
records it (Basile, 2026-12-30 and 2027-01-01).

**What is approved is what the page showed.** An approval holds two digests: of what decides the
built document, and of what `submit` prints in the authors' names ("An approval is bound to what the
author read"). The page carried the paper and not the second. Under the paper it now shows the title
page, who did what and the declarations, as `submit` prints them, and then the button: "I have read
this version, and it may be sent". The answers file holds when it was pressed and the digests the
page was built with, as `approve` would have recorded them: the page passes them on and reads none,
so a digest added to an approval changes neither the page nor the file. If the paper has changed when the file comes in, the approval is still
recorded, of the version they read, and `submit` says that it is of an earlier one.

**The register holds the file to the page.** The token proves which page a file was saved from, and
not that nobody edited the file since: with the token alone, a file could be made to approve a
version its page never showed. So each page's row in `checks/bundles.csv` keeps what an approval
given on it is of, in a last column, `approves`. A file whose approval is of anything else, or whose
page asked for none, is refused whole, as one with another token is. A register begun before the
column is given it with the next page built; its rows are left as they are, and those pages asked
for no approval.

**Who is asked.** An author in `authors.yaml`, on a page that carries the paper. A page built
without pandoc, one the paper does not fit in, and one for somebody who is no author have no button.

**What is open is said first, and stops nothing** (Basile, 2027-01-01, of two options). Above the
button the page says how many of its questions have no answer and how many they answered by saying
that something needs changing, and it keeps that up to date. They can approve all the same, and
`submit` goes on saying what is open. The other option was a button that waits until every question
is answered.

**A file from no page made here approves nothing** (Basile, 2027-01-01, of two options). Its answers
are recorded as before, marked as claimed. Its approval is not: nothing shows that the person ever
had the paper before them. The import says so, and what to do: send them a page made here, or record
it with `approve --as` once they have said so. The other option was to record it marked as claimed.

**Which of two stands.** Of two approvals by one author, the one of the paper as it is stands; of
two of earlier versions, the one given last, by the hour where both came by a page and by the day
otherwise. The import says which stands. A file that holds another author's approval, or that
cannot be read, is left as it is.

**The record says how it came.** `came_by` in `approvals/<author>.yaml` holds the page, when they
pressed the button by their own computer's clock, and the SHA-256 of the file. `approve --json`
gives it, and the page and the record of a deposit say "by the file of their checker page". `checker
status` says nothing of approvals, which `approve --json` tells, and neither does `checker recap`,
whose copy `recap --check` makes again: an approval goes stale with the next edit, and so would
every recap.

**It can be taken back.** The browser keeps the approval with the version it is of, so a page
written again for another version starts with none. The button takes it back at any time, and no
file saved after that holds it. Where one was saved with it before, the page cannot know whether it
was sent: it says that the file still holds the approval, and whom to write to. The name of the next
file then ends in `-no-approval.json`, since a browser would only have numbered it beside the one
that holds the approval. The page may be open twice, so the approval is read again before it is
given, taken back, saved or copied. One taken back is kept as that: an approval that is no longer in
the browser was cleared with its data, and stands while the page is open. Where the browser refuses
to keep that it was taken back, the approval kept before is removed. The first design took the
button away once a file was saved, and every later file then brought back an approval that its
author had withdrawn by e-mail. Rounds 2 to 4 of #1393 each found one more order of these steps that
went wrong, so `web/test/approval-orders.mjs` walks the orders of them by program, in two tabs, and
in one tab of a browser that may stop keeping anything; its first lines say what it leaves out.
Limits stay where the browser keeps less than the page knows. Once its data are cleared, or where it
refuses to keep a change, a page opened again shows what the browser still holds, and may show no
approval, or not say that a file holds one. Two tabs of a browser that refuses cannot know of each
other, so that an approval taken back in one is still given in the other.

**An author's page is written again whenever the version changes.** A page was kept where it would
show the same, results written again with the same values included (round 1 of #1176). An approval
covers the results byte for byte, so a page kept past such a run would send back an approval of an
earlier version, from everyone who opened it afterwards. The page of an author is then written
again, and `build` says why. The answers and the notes already in the browser are kept, as they are
for any page written again.

**An agent is asked first**, as it was: the hook puts any `checker import` to the person, and now
says that a file may hold an approval. A look (`--dry-run`) says what becomes of the approval in
each file, and `--agreed` records what was looked at.
