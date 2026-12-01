---
name: A gate got it wrong
about: A number it flagged that is fine, or a defect it let through
labels: gate
---

**Which direction**
- [ ] It flagged something that is not a defect
- [ ] It let a defect through  ← more useful

**The smallest text that shows it**

```markdown
paste the manuscript source, results fragment, or table cell here
```

**What manuscript-guard said** — the output of `manuscript-guard check`, `audit` or `compare`,
the finding as the audit page's report words it, or `manuscript-guard explain <file>` if it is
about how a number was classified. Issues are public: post nothing from a paper you hold in
confidence, and from your own, only the text that shows the fault.

**What it should have said, and why.** If this is a convention of your field rather than a
bug, say which field and where the convention is written down.

**Version** — `manuscript-guard --version` (`uvx manuscript-guard --version` if you ran it
so), and your OS and Python version; or the version at the top of the audit page, and your
browser.
