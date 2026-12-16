"""The audit's entries with no DOI and no PMID: sorted, and the articles and books looked up
in Crossref by their title (the author's decision of 2026-11-12). Every answer comes from a
table the test gives as the transport: no test opens a connection to a registry."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from manuscript_guard.audit import audit
from manuscript_guard.auditing import by_title
from manuscript_guard.auditing.reader import for_a_reader
from manuscript_guard.cli import main
from manuscript_guard.lookup import http
from manuscript_guard.lookup import run as lookup
from manuscript_guard.lookup.http import Response

#: The seven entries of the author's paper with neither a DOI nor a PMID (2026-11-12), the
#: articles given the volume and pages a journal prints, and one entry with a DOI.
SEVEN = (
    "# Results\n\nIt rose [1], as before [2-8].\n\n# References\n\n"
    "1. Ross KL. Ghosts in the classroom: Passive disengagement and its implications for "
    "teachers. Teach Teach. 2019;25(3):312-25.\n"
    "2. Børte K, Nesje K, Lillejord S. Barriers to student active learning in higher education. "
    "Teach High Educ. 2023;28(3):597-615.\n"
    "3. Bandura A. Social foundations of thought and action. Englewood Cliffs, NJ. 1986\n"
    "4. Accueil | Moodle.org. https://moodle.org/. Accessed 5 Aug 2025.\n"
    "5. Comment accéder aux études de santé ? | Parcoursup. 2023. "
    "https://www.parcoursup.fr/sante\n"
    "6. Arrêté du 21 décembre 2021 relatif à la formation. "
    "https://www.legifrance.gouv.fr/jorf/id/JORFTEXT000044\n"
    "7. Education and Socioeconomic Status Factsheet. "
    "https://www.apa.org/pi/ses/resources/publications/education\n"
    "8. Smith J. A cohort. Lancet. 2019;393:100-10. doi:10.5555/fictional.1\n"
)
ROSS = "10.1080/13540602.2019.1598847"
#: Crossref's record of the article of entry 1, its title in two parts and in other case,
#: as Crossref keeps it.
GHOSTS = {"DOI": ROSS.upper(), "type": "journal-article", "title": ["Ghosts in the classroom"],
          "subtitle": ["passive disengagement and its implications for teachers"],
          "author": [{"family": "Ross", "given": "Kyle L."}],
          "published-online": {"date-parts": [[2019, 4, 2]]},
          "issued": {"date-parts": [[2019, 4]]}}  # fmt: skip


def _json(status: int, body: object) -> Response:
    return Response(status, {"Content-Type": "application/json"}, json.dumps(body).encode())


class Registries:
    """A table that answers as the registries would: Crossref's search with `items`, each
    DOI with a record, and a retraction on those `retracted` names."""

    def __init__(self, items: list[dict] | None = None, *, search_status: int = 200,
                 retracted: tuple[str, ...] = (), alex: list[dict] | None = None) -> None:
        self.items = [GHOSTS] if items is None else items
        self.alex, self.alex_status, self.alex_headers = alex or [], 200, {}
        self.search_status = search_status
        self.retracted = retracted
        self.seen: list[str] = []

    def __call__(self, request, timeout):  # noqa: ARG002 - the transport's signature
        self.seen.append(request.shown)
        if "query.bibliographic" in request.params:
            if self.search_status != 200:
                return _json(self.search_status, {})
            return _json(200, {"status": "ok", "message-type": "work-list",
                               "message": {"items": self.items}})  # fmt: skip
        if "search" in request.params and "openalex" in request.base:
            answer = _json(self.alex_status, {"meta": {"count": len(self.alex)},
                                              "results": self.alex})  # fmt: skip
            return Response(answer.status, {**answer.headers, **self.alex_headers}, answer.body)
        if "/works/doi:" in request.base:
            doi = request.base.rsplit("doi:", 1)[1].lower()
            return _json(200, {"id": "W1", "is_retracted": doi in self.retracted})
        if "/works/" in request.base:
            doi = request.base.rsplit("/works/", 1)[1].lower()
            notices = ([{"type": "retraction", "DOI": "10.5555/notice",
                         "updated": {"date-parts": [[2022, 1, 2]]}}]
                       if doi in self.retracted else [])  # fmt: skip
            return _json(200, {"status": "ok", "message-type": "work", "message": {
                "DOI": doi, "type": "journal-article", "title": ["A work"],
                "updated-by": notices}})  # fmt: skip
        return _json(404, {"responseCode": 100})

    @property
    def searched(self) -> list[str]:
        return [shown for shown in self.seen if "query.bibliographic" in shown]

    @property
    def searched_alex(self) -> list[str]:
        return [shown for shown in self.seen if "openalex" in shown and "search=" in shown]


_PACER = lookup.Pacer


@pytest.fixture
def registries(monkeypatch: pytest.MonkeyPatch) -> Registries:
    """The audit's transport answered from a table, and its pace without a wait."""
    table = Registries()
    monkeypatch.setattr(http, "default_transport", table)
    monkeypatch.setattr(lookup, "Pacer", lambda: _PACER(sleep=lambda seconds: None))
    return table


def _paper(tmp_path: Path, text: str = SEVEN) -> Path:
    paper = tmp_path / "paper.md"
    paper.write_text(text, encoding="utf-8")
    return paper


def _section(out: str) -> str:
    return out.split("=== References (G7)")[1].split("\n\n")[0]


# ------------------------------------------------------------------------------ sorting

#: The second and third entries of issue #890, as they open.
CHEN = ("Chen, J., Xiao, S., & Liu, Z. (2024). M3-Embedding: Multi-linguality through "
        "self-knowledge distillation.")  # fmt: skip
CORMACK = ("Cormack, G. V., Clarke, C. L. A., & Buettcher, S. (2009). Reciprocal rank fusion "
           "outperforms Condorcet.")  # fmt: skip


def test_the_author_s_seven_entries_are_sorted_by_their_shape(tmp_path: Path) -> None:
    """The articles and the book are to be looked up by their title; the web pages and the
    decree are no DOI expected, each with why."""
    census = audit([_paper(tmp_path)], None).references[0]
    sorted_ = by_title.unasked(census)
    assert [(one.entry.label, one.sorted.kind) for one in sorted_] == [
        ("entry 1", by_title.ARTICLE), ("entry 2", by_title.ARTICLE),
        ("entry 3", by_title.BOOK), ("entry 4", by_title.WEB), ("entry 5", by_title.WEB),
        ("entry 6", by_title.LEGAL), ("entry 7", by_title.WEB)]  # fmt: skip
    assert [one.sorted.why for one in sorted_][3:] == [
        "it says when it was accessed",
        "it gives a web address and nothing a journal or a publisher adds",
        'it opens with "Arrêté"',
        "it gives a web address and nothing a journal or a publisher adds"]  # fmt: skip
    assert [(c.title, c.family, c.year) for c in (one.cited for one in sorted_[:3])] == [
        ("Ghosts in the classroom: Passive disengagement and its implications for teachers",
         "Ross", 2019),
        ("Barriers to student active learning in higher education", "Børte", 2023),
        ("Social foundations of thought and action", "Bandura", 1986)]  # fmt: skip


@pytest.mark.parametrize(("text", "kind"), [
    # An author-year article, and Harvard's with its title in quotes.
    ("Ross, K. L. (2019). Ghosts in the classroom. Teachers and Teaching, 25(3), 312-325.",
     by_title.ARTICLE),
    ("Ross, K. (2019) 'Ghosts in the classroom', Teachers and Teaching, 25, 312-325.",
     by_title.ARTICLE),
    ("Smith J. A chapter of things. In: Jones K, editor. A book. London: Press; 2019. p. 1-9.",
     by_title.CHAPTER),
    ("Smith J. Hepatic injury in reports. 2nd ed. London: Example Press; 2019.", by_title.BOOK),
    ("World Example Agency. Hepatic injury [Internet]. Geneva: Example Agency; 2020 [cited "
     "2025 Mar 5]. Available from: https://example.org/x", by_title.WEB),
    ("Regulation (EU) 2016/679 of the European Parliament. Official Journal of the European "
     "Union. 2016.", by_title.LEGAL),
    # A person named Ley is no law.
    ("Ley J. A book of things. London: Example Press; 2019.", by_title.BOOK),
    ("Smith J. Personal communication. 2019.", by_title.OTHER),
    # An article with no volume and no pages is not sorted (DESIGN.md, Known gaps).
    ("Ross KL. Ghosts in the classroom. Teachers College Record.", by_title.OTHER),
    ("Ross KL. Ghosts in the classroom. Teachers College Record. 2019.", by_title.OTHER),
    # A book whose title holds a page's or a law's words is a book, and a name a law's word
    # opens, with a hyphen, is a person's (round 1 of #650).
    ("Smith J. How patients accessed care. London: Example Press; 2019.", by_title.BOOK),
    ("Smith J. Care available at home. London: Example Press; 2019.", by_title.BOOK),
    ("Jones R. The Data Protection Act 2018 explained. London: Example Press; 2019.",
     by_title.BOOK),
    ("Ley-Cooper A. A book. London: Example Press; 2010.", by_title.BOOK),
    # And a law named outside a title is a law still, a page marked so a page.
    ("Data Protection Act 2018. https://www.legislation.gov.uk/ukpga/2018/12", by_title.LEGAL),
    ("Commission notice on reports. Official Journal of the European Union. C 12, 5.",
     by_title.LEGAL),
    # A title that is a law's name, and a publication of law, with a book's marks too, are
    # legal texts; a title that holds a law's name among other words is a book (round 2).
    ("United Kingdom. Data Protection Act 2018. London: The Stationery Office; 2018.",
     by_title.LEGAL),
    ("US Congress. Patient Protection and Affordable Care Act of 2010. Washington, DC: US "
     "Government Printing Office; 2010.", by_title.LEGAL),
    ("Commission notice. Official Journal of the European Union. Luxembourg: Publications "
     "Office; 2020.", by_title.LEGAL),
    ("US Congress. Public Law 111-148. Washington, DC: US Government Printing Office; 2010.",
     by_title.LEGAL),
    # And so a book about a publication of law is filed as a legal text (DESIGN.md, Known
    # gaps); a person's book whose title ends with a law's name is a book (round 3).
    ("Smith J. A history of the Federal Register. London: Example Press; 2019.",
     by_title.LEGAL),
    ("Jones R. Blackstone's guide to the Equality Act 2010. Oxford: Oxford University Press; "
     "2010.", by_title.BOOK),
    ("Smith J. A practical guide to the Mental Capacity Act 2005. London: Example Press; 2006.",
     by_title.BOOK),
    ("U.S. Congress. Public Law 111-148. Washington, DC: US Government Printing Office; 2010.",
     by_title.LEGAL),
    ("Parliament of the UK. Mental Health Act 1983. London: The Stationery Office; 1983.",
     by_title.LEGAL),
    # Conference papers (issue #890): the issue's three entries, the venue "In" proceedings or
    # a meeting named as one, whatever publisher, volume or address the entry gives too.
    ("Bruch, S., Gai, S., & Ingber, A. (2024). An analysis of fusion functions for hybrid "
     "retrieval. ACM Transactions on Information Systems, 42(1), 20:1-20:35.",
     by_title.ARTICLE),
    (f"{CHEN} ACL 2024.", by_title.VENUE),
    (f"{CORMACK} SIGIR 2009, 758\u2013759.", by_title.VENUE),
    (f"{CORMACK} RecSys '22.", by_title.VENUE),
    (f"{CORMACK} EMNLP-IJCNLP 2019, 1-10. https://example.org/a", by_title.VENUE),
    # With an address and no pages it may be an agency's page (round 1 of #899).
    (f"{CORMACK} WHO 2019. https://example.org/a", by_title.WEB),
    ("World Health Organization. Depression and other common disorders. WHO 2019. "
     "https://example.org/x", by_title.WEB),
    # A publisher's or a university's name with a capital inside is no initials.
    ("Ross K. The practice of programming computers. Addison-Wesley 1999.", by_title.OTHER),
    ("Ross K. Ghosts in the classroom. Thesis. Aix-Marseille 2019.", by_title.OTHER),
    ("Ross K. Ghosts in the classroom. McGill 2019.", by_title.OTHER),
    (f"{CORMACK} In NeurIPS 2020, pages 1-10.", by_title.VENUE),
    # A journal's initials and an agency's have the same shape (DESIGN.md, Known gaps).
    (f"{CORMACK} BMJ 2019.", by_title.VENUE),
    (f"{CORMACK} WHO 2019.", by_title.VENUE),
    (f"{CORMACK} PhD 2019.", by_title.OTHER),
    (f"{CORMACK} TALIS 2024 Australian Report.", by_title.OTHER),
    (f"{CORMACK} In Proceedings of the 18th Example Meeting (pp. 1-9). Springer.",
     by_title.CONFERENCE),
    (f"{CORMACK} In Proceedings of the 37th ICML, volume 119, pages 1-10, 2020.",
     by_title.CONFERENCE),
    (f"{CORMACK} In Proc. of SIGIR, pages 758-759, Boston, MA, 2009.", by_title.CONFERENCE),
    (f"{CORMACK} In Companion Proceedings of the Web Conference 2018. https://example.org/a",
     by_title.CONFERENCE),
    (f"{CORMACK} In Advances in Neural Information Processing Systems (pp. 1-9).",
     by_title.CONFERENCE),
    (f"{CORMACK} In 2024 32nd European Signal Processing Conference (EUSIPCO) (pp. 561-565). "
     "IEEE.", by_title.CONFERENCE),
    (f"{CORMACK} In: 2nd international conference on energy (ICECE). [s.n.], 2018. p. 66-71.",
     by_title.CONFERENCE),
    (f"{CORMACK} In International Workshop on Ghosts (pp. 89-100). Cham: Springer; 2009.",
     by_title.CONFERENCE),
    (f"{CORMACK} In 24th Annual Meeting of the Example Association. Boston, MA: EA.",
     by_title.CONFERENCE),
    (f"{CORMACK} [Conference paper]. SIGCHI, New Orleans, Louisiana.", by_title.CONFERENCE),
    # With no "In", a title and a subtitle open with it too: sorted as before #899.
    (f"{CORMACK} Proceedings of the 2021 CHI Conference on Human Factors, 1-15.",
     by_title.OTHER),
    ("Lewiecki, E.M. and Bilezikian, J.P. Proceedings of the 2017 Santa Fe Bone Symposium: "
     "insights. Journal of Clinical Densitometry, 21(1):3-21, 2018.", by_title.ARTICLE),
    ("Ross, K. and Smith, J., editors (2019). Proceedings of the 5th International Conference "
     "on Ghosts. Springer.", by_title.BOOK),
    ("Jones K, editor. Hepatology today. Proceedings of the 5th International Conference on "
     "Hepatology. Amsterdam: Elsevier; 1990.", by_title.BOOK),
    ("Lewiecki EM. Bone disease in 2017. Proceedings of the Santa Fe Bone Symposium. J Clin "
     "Densitom. 2018;21(1):3-21.", by_title.ARTICLE),
    ("Smith J. Osteoporosis: where are we now? Proceedings of the 2017 Santa Fe Bone Symposium. "
     "J Clin Densitom. 2018;21(1):3-21.", by_title.ARTICLE),
    # A journal's initials after "In Proceedings of", and a legislature (round 4 of #899).
    (f"{CORMACK} In Proceedings of the IMechE, 223(4), 1-9.", by_title.ARTICLE),
    (f"{CORMACK} In Proceedings of the VLDB Endowment, 12(3), 45-67.", by_title.ARTICLE),
    (f"{CORMACK} In Proceedings of SIGIR '09, pp. 758-759.", by_title.CONFERENCE),
    # An article by its volume is one where initials alone would make it a conference paper, and
    # a legal text always (round 5 of #899).
    ("Smith J, Lee K. Wear of joints. In Proceedings of the IMechE 2009;223(4):1-9.",
     by_title.ARTICLE),
    (f"{CORMACK} In Proc. ICE, 2009, 162(1), 3-12.", by_title.ARTICLE),
    (f"{CORMACK} In Proceedings of the IMechE, volume 223(4), 1-9.", by_title.ARTICLE),
    ("U.S. House of Representatives. CARES relief package. In 116th Congress of the United "
     "States. Public Law 116-136.", by_title.LEGAL),
    ("U.S. House of Representatives. CARES relief package. In 116th Congress 1st Session. "
     "Public Law 116-136.", by_title.LEGAL),
    (f"{CORMACK} In Proc. SIGIR, 2009.", by_title.CONFERENCE),
    (f"{CORMACK} In 3rd Congress on Records (pp. 1-9). IEEE.", by_title.CONFERENCE),
    ("U.S. House of Representatives. CARES relief package. In 116th Congress (2019-2020). "
     "Public Law 116-136.", by_title.LEGAL),
    # The rules read nothing but what stands right after the title; a journal's proceedings, a
    # book or a chapter about meetings and a thesis are none.
    (f"{CORMACK} Proceedings of the National Academy of Sciences, 122(26), e24.",
     by_title.ARTICLE),
    (f"{CORMACK} Proceedings of the National Academy of Sciences USA, 104:2785-2790, 2007.",
     by_title.OTHER),
    (f"{CORMACK} In Meeting the needs of pupils (pp. 1-9). Example Press.", by_title.BOOK),
    (f"{CORMACK} In The Congress of Vienna (pp. 1-9). Example Press.", by_title.BOOK),
    (f"{CORMACK} In 21st Century Conference Planning (pp. 1-9). Example Press.", by_title.BOOK),
    (f"{CORMACK} In International Conference Interpreting (pp. 1-9). Benjamins.",
     by_title.OTHER),
    (f"{CORMACK} In Annual Review of Ghosts: Meeting in Geneva (pp. 1-9). Benjamins.",
     by_title.OTHER),
    (f"{CORMACK} In J. Ross (Ed.), The International Conference on ghosts (pp. 1-9). Wiley.",
     by_title.CHAPTER),
    (f"{CORMACK} (Doctoral dissertation, University of Example).", by_title.OTHER),
    ("Smith J. In Proceedings of the 5th Conference on Ghosts explained. London: Example "
     "Press; 2019.", by_title.BOOK),
    # A personal paper's venue with no year, number, "Annual" or "International" is not known,
    # (DESIGN.md, Known gaps).
    (f"{CORMACK} In Learning on graphs conference (pp. 2-1). PMLR.", by_title.OTHER),
    # IEEE's style, its title in quotation marks between commas, and ACL's and ACM's, the year
    # before the title with no brackets: both are read (Basile, 2026-11-30).
    ("C.-Y. Chang, and T.-P. Jung, \u201cEvaluation of artifact removal,\u201d in 2018 40th "
     "Annual International Conference of Engineering (EMBC), pp. 1242-1245, IEEE, 2018.",
     by_title.CONFERENCE),
    ("Ann Devlin and K. Lee. 2019. Pre-training of things for the understanding of text. In "
     "Proceedings of NAACL, pages 4171-4186.", by_title.CONFERENCE),
    ("Ann Devlin and Kim Lee. 2019. Pre-training of things. In Proceedings of the 5th Workshop "
     "on Things. ACM, New York, NY, USA, 1-10.", by_title.CONFERENCE),
    ("Ann Devlin, and Kim Lee. 2019. \u201cPre-training of things.\u201d In Proceedings of the "
     "5th Workshop on Things, 1-10. New York: ACM.", by_title.CONFERENCE),
    ("K. Devlin and J. Lee. 2019. Pre-training of things. ACL 2019.", by_title.VENUE),
    ("Ann Devlin and Kim Lee. 2019. Pre-training of things. ACL 2019.", by_title.OTHER),
    # A BibTeX entry whose title holds a word in quotation marks (round 1 of #918).
    ("J. Smith. Race, \u201cethnicity,\u201d and health. In Proceedings of the 5th Conference on "
     "Records, pages 1-9, 2019.", by_title.CONFERENCE),
    ("A. Smith, \u201cThe way of things,\u201d arXiv preprint arXiv:2005.18765, 2024.",
     by_title.OTHER),
    # What the other marks of these styles' entries say is as it was before the title was read.
    ("A. Smith, \u201cThe way of things,\u201d in Handbook of Records, New York: Wiley, 2010, "
     "pp. 1-9.", by_title.ARTICLE),
    ("United Kingdom. 2010. Equality Act 2010, chapter 15. London: The Stationery Office.",
     by_title.LEGAL),
    ("Smith J. 2019. How patients accessed care. London: Example Press.", by_title.WEB),
    # Authors after a stop, read since 2026-11-30, and a title that holds a stop, which is not read
    # to its end: sorted as before #899.
    ("Vaswani, A. et al. Attention is all you need. In Advances in Neural Information "
     "Processing Systems 5998-6008 (Curran, 2017).", by_title.CONFERENCE),
    ("Kalchbrenner, N. & van den Oord, A. A model of text. In Proceedings of the 5th Workshop "
     "on Text, pp. 1-9.", by_title.CONFERENCE),
    ("Ross, K. (2019). Ghosts. A review. In Proceedings of the 5th Workshop on Ghosts.",
     by_title.OTHER),
    # A title that opens with "In", one with a stop inside its brackets, and books and chapters
    # of a meeting's matter (round 3 of #899).
    ("Ross K. 2019. In search of the 1919 Paris Peace Conference. London: Example Press.",
     by_title.BOOK),
    ("Smith J. 2018. In vivo imaging: report of the 2017 annual meeting of the society. J Nucl "
     "Med. 59(3):45-47.", by_title.ARTICLE),
    ("Dupont J. [Depression in adolescents. A review]. Ugeskr Laeger. 2019;181:100-5.",
     by_title.ARTICLE),
    ("Dupont J. [Depression in adolescents? A review]. Ugeskr Laeger. 2019;181:100-5.",
     by_title.ARTICLE),
    (f"{CORMACK} In International Diplomacy at the Congress of Vienna (pp. 1-9). Oxford "
     "University Press.", by_title.BOOK),
    (f"{CORMACK} In Proc. IEEE 2012 Int. Conf. Robot. Autom., pp. 1-9.", by_title.CONFERENCE),
    (f"{CORMACK} In Proceedings of the IEEE 2004 INFOCOM (pp. 1-9).", by_title.OTHER),
    (f"{CORMACK} In Proc. Natl Acad Sci USA, 104(3), 2785-2790.", by_title.ARTICLE),
    (f"{CORMACK} In PROCEEDINGS OF IEEE, 86(11), 2278-2324.", by_title.ARTICLE),
    (f"{CORMACK} In Proceedings of the Royal Society B, 285(3), 1-9.", by_title.ARTICLE),
    # Proceedings named last, or by IEEE, and a national conference's.
    (f"{CORMACK} In AMIA Annual Symposium Proceedings (Vol. 2017, p. 979). American Medical "
     "Informatics Association.", by_title.CONFERENCE),
    (f"{CORMACK} In: AMIA Annual Symposium Proceedings. 2017.", by_title.CONFERENCE),
    (f"{CORMACK} In Proceedings IEEE INFOCOM 2004 (pp. 1-9).", by_title.CONFERENCE),
    (f"{CORMACK} In: Proc. Natl. Conf. Artif. Intell., 2008, pp. 1-6.", by_title.CONFERENCE),
    (f"{CORMACK} In Proceedings of the National Academic Conference (pp. 1-6).",
     by_title.CONFERENCE),
    (f"{CORMACK} In 2016 ACM Learning at Scale Conference, pages 1-9.", by_title.OTHER),
    (f"{CORMACK} In Proc. of the IEEE, 86(11), 2278-2324.", by_title.ARTICLE),
    (f"{CORMACK} In Proceedings of the IEEE 86(11), 2278-2324.", by_title.ARTICLE),
    (f"{CORMACK} In Proc. Natl. Acad. Sci. USA, 104(3), 2785-2790.", by_title.ARTICLE),
    ("Ross K. 2019a. Proceedings of the Bretton Woods Conference: a history. London: Example "
     "Press.", by_title.BOOK),
    # A book whose own title is a meeting's, where the year or "(Eds.)" is read as the title,
    # proceedings of a court, a journal of that name and a meeting that is a book's matter are
    # none (round 1 of #899).
    ("Smith, J., & Jones, K. (Eds.). (2019). Proceedings of the 5th International Conference on "
     "Ghosts. Springer.", by_title.BOOK),
    ("Ross K. 2019. Proceedings of the Bretton Woods Conference: a history. London: Example "
     "Press.", by_title.BOOK),
    ("Bond A. Expert evidence in court. In: Care Proceedings and Learning Disabled Parents. "
     "Bristol: Jordan Publishing; 2014.", by_title.CHAPTER),
    (f"{CORMACK} In Criminal Proceedings in Europe (pp. 1-9). Oxford University Press.",
     by_title.BOOK),
    (f"{CORMACK} In Proceedings of the IEEE, 86(11), 2278-2324.", by_title.ARTICLE),
    (f"{CORMACK} In International Perspectives on Congress and the Presidency (pp. 1-9). Oxford "
     "University Press.", by_title.BOOK),
    # A subtitle after a question mark is the title's.
    ("Ross, K. (2019). Is it under-reported? A review of reports. In Proceedings of the 5th "
     "Conference on Reports (pp. 1-9).", by_title.CONFERENCE),
    # What main sorted otherwise by authors after a stop read as the title (Basile, 2026-11-30).
    ("Kim, J. & Springer, T. A. A mechanism of things. Nature 466, 992\u2013995 (2010).",
     by_title.ARTICLE),
    ("Roe, I. et al. Detection of things. In: Annual Workshop and Conference on Records. [S.l.: "
     "s.n.], 2019. p. 1-9.", by_title.CONFERENCE),
    # What it sorted is sorted so still, whatever its end.
    ("Roe, A. & Lee, B. Detection of things. In: Ross K, editor. Handbook 12, 3\u20139 (2010).",
     by_title.CHAPTER),
    ("Roe, A. & Lee, B. Detection of things. Official Journal of the European Union 12, 3\u20139 "
     "(2010).", by_title.LEGAL),
    ("Roe, A. Detection of things. Example Press 12, 3\u20139 (2010).", by_title.BOOK),
    ("Directive on things. Off. J. L 312, 3-30 (2008).", by_title.LEGAL),
    # And whatever year stands right by its volume (round 1 of #938).
    ("Directive 2010/63/EU on the protection of animals. Official Journal of the European Union "
     "(2010) 276:33-79.", by_title.LEGAL),
    ("Roe, A. & Lee, B. Detection of things. Official Journal of the European Union (2010) "
     "12:3-9.", by_title.LEGAL),
    ("Roe, A. Detection of things. Example Press (2010) 12:3-9.", by_title.BOOK),
    ("Roe A. Bonds of things. In Proceedings of ACL 2019, 12, R14.", by_title.CONFERENCE),
    ("Van Emden, H. F. & Harrington, R. (eds) Aphids as pests (Cabi, 2017).", by_title.BOOK),
    # No title: what stands after the authors is the proceedings.
    ("Roe, A. & Lee, B. In Proceedings of the 5th Workshop on Text, pp. 1-9.",
     by_title.CONFERENCE),
])  # fmt: skip
def test_each_shape_is_sorted(text: str, kind: str) -> None:
    assert by_title.sort(text).kind == kind


def test_a_title_is_read_past_initials_and_an_abbreviation() -> None:
    """"Ross K. L." ends at its last initial, and "U.S." ends no title; an author-year
    entry's title follows its year, and Harvard's quoted title is the quoted part."""
    for text in ("Ross K. L. Ghosts in the U.S. classroom. Teach. 2019;1:2.",
                 "Ross K.L. Ghosts in the U.S. classroom. Teach. 2019;1:2.",
                 "Ross, K. L., & Smith, J. (2019). Ghosts in the U.S. classroom. Teach, 1(2), "
                 "3-4.",
                 "Ross, K.L. (2019) 'Ghosts in the U.S. classroom', Teach, 1(2), pp. 3-4."):
        said = by_title.cited(text)
        assert (said.title, said.family, said.year) == (
            "Ghosts in the U.S. classroom", "Ross", 2019), text
    # A quoted title closes at the quote after it, not at an apostrophe inside a word; and a
    # given name first, as a BibTeX style prints it, leaves the family name.
    quoted = by_title.cited("Ross, K. (2019) 'Children's ghosts', Teach, 1(2), pp. 3-4.")
    assert (quoted.title, quoted.family) == ("Children's ghosts", "Ross")
    given = by_title.cited("K. L. Ross. Ghosts in the classroom. Teach, 25(3):312-325, 2019.")
    assert (given.title, given.family, given.year) == ("Ghosts in the classroom", "Ross", 2019)


@pytest.mark.parametrize(("text", "read"), [
    # IEEE's: the title in quotation marks between commas, its year the last.
    ("C.-Y. Chang, S.-H. Hsu, and T.-P. Jung, \u201cEvaluation of artifact removal,\u201d in 2017 "
     "39th Annual Conference (EMBC), pp. 2011-2014, IEEE, 2018.",
     ("Evaluation of artifact removal", "Chang", 2018)),
    ('A. Smith and B. van der Berg, "Is it fog? A review," J. Things, vol. 2012, no. 4, 2019, '
     "pp. 2001-2010.", ("Is it fog? A review", "Smith", 2019)),
    ("A. Smith et al., \u201cChildren\u2019s \u2018fog\u2019,\u201d arXiv:2005.18765.",
     ("Children\u2019s \u2018fog\u2019", "Smith", None)),
    # Its year is no access date's (round 1 of #918).
    ("A. Smith, \u201cThe way of things,\u201d J. Things, vol. 3, no. 4, pp. 1-9, 2019, Accessed: "
     "Mar. 12, 2021. [Online]. Available: https://example.org/a",
     ("The way of things", "Smith", 2019)),
    ("A. Smith, \u201cThe way of things,\u201d Agency, 2019. [Online]. Available: "
     "https://example.org/a. Retrieved Mar. 12, 2021.", ("The way of things", "Smith", 2019)),
    ("A. Smith, \u201cThe way of things,\u201d J. Things, vol 3, 2019, pp 1950\u20131960.",
     ("The way of things", "Smith", 2019)),
    # As BibTeX's IEEE style prints it in a .bbl.
    ("A. Smith, ``The way of things,'' in Proc. Things, Jun. 2018.",
     ("The way of things", "Smith", 2018)),
    # ACL's and ACM's, CSE's and Chicago's: the year before the title with no brackets.
    ("K. Devlin and Kim Lee. 2019. Pre-training of things. TACL, 7:1-9, 2020.",
     ("Pre-training of things", "Devlin", 2019)),
    ("Ann Devlin and Kim Lee. 2019. Pre-training of things. In Proceedings of ACL, pages 1-9.",
     ("Pre-training of things", "Devlin", 2019)),
    ("Savage JL and Cadwallader L. 2019a. Data champions. Data Sci J, 18(23): 1-8.",
     ("Data champions", "Savage", 2019)),
    ("Kaye J, de Vries J, Boddington P. 2009. Data sharing in genomics. Nat Rev 10(5):331.",
     ("Data sharing in genomics", "Kaye", 2009)),
    ("Chiesi, F., & Primi, C. 2010. Why? A question of records. Stat J 9(1), 6-26.",
     ("Why?", "Chiesi", 2010)),
    ("Teperek M et al. 2018. Data stewardship of things. J Cur, 13(1): 141-149.",
     ("Data stewardship of things", "Teperek", 2018)),
    ("Friedman, Jerome, Trevor Hastie and Robert Tibshirani. 2001. The elements of things. "
     "New York: Springer.", ("The elements of things", "Friedman", 2001)),
    ("Breiman, Leo. 1996. Bagging predictors of things. Mach Learn 24(2): 123-140.",
     ("Bagging predictors of things", "Breiman", 1996)),
    # A real title that opens with "In" or "Proceedings of".
    ("Ross K. 2019. In search of the 1919 Paris Peace Conference. London: Example Press.",
     ("In search of the 1919 Paris Peace Conference", "Ross", 2019)),
    ("Ross K. 2019. Proceedings of the Bretton Woods Conference: a history. London: Example "
     "Press.", ("Proceedings of the Bretton Woods Conference: a history", "Ross", 2019)),
    ("Ross, K. 2019. 'Is it fog? Children's ghosts', Teach, 1(2), pp. 3-4.",
     ("Is it fog? Children's ghosts", "Ross", 2019)),
    # In quotation marks, with a stop inside the authors, or no space before the year.
    ("Radler, Barry T., and Carol D. Ryff. 2010. \u201cWho participates? A study.\u201d J Aging "
     "22.3: 307-331.", ("Who participates? A study", "Radler", 2010)),
    ('Seaman, Shaun R., and Ian R. White.2013. "Review of weighting." Stat Meth 22.3: 278.',
     ("Review of weighting", "Seaman", 2013)),
    ("Kern, C. 2019. \u201cTree methods for surveys\u201d. Surv Res 13 (1), 73-93.",
     ("Tree methods for surveys", "Kern", 2019)),
    # A middle initial among given names in full, only before "In Proceedings ..." (Basile,
    # 2026-11-30), and so one name in full.
    ("Aidan N. Gomez and Illia Polosukhin. 2017. Attention is all you need. In Proceedings of "
     "the 31st Conference on Things, pages 1-9.", ("Attention is all you need", "Gomez", 2017)),
    ("Kevin Knight. 1999. Decoding of things. In Proceedings of ACL, pages 1-9.",
     ("Decoding of things", "Knight", 1999)),
    ("Wilkinson et al. 2016. The principles of data stewardship. Sci Data 3, 160018.",
     ("The principles of data stewardship", "Wilkinson", 2016)),
    ("Aidan N. Gomez. 2017. Is it fog? A review. In Proceedings of ACL, pages 1-9.",
     ("Is it fog?", "Gomez", 2017)),
    ("Jan van der Berg, Kim Lee, and Bob Ross. 2019. Pre-training of things. In Proceedings of "
     "ACL, pages 1-9.",
     ("Pre-training of things", "van der Berg", 2019)),
    ("Ann Devlin, Kim B. Lee, et al. 2019. Pre-training of things for text. In Proceedings of "
     "ACL, pages 1-9.", ("Pre-training of things for text", "Devlin", 2019)),
    ("van der Berg, Ann J., and Kim Lee. 2010. “Why ask of records.” Stat J 9(1): 6.",
     ("Why ask of records", "van der Berg", 2010)),
    ("van der Berg et al. 2016. \u201cData stewardship of things.\u201d Sci Data 3(1): 1-9.",
     ("Data stewardship of things", "van der Berg", 2016)),
    ("Denny Britz, Quoc Le, and Reid Pryzant. 2017. Domain mixing for things. In Proceedings of "
     "the Second Conference on Things, pages 118-126.",
     ("Domain mixing for things", "Britz", 2017)),
    ("K. Van Dyke, \u201cThe way of things,\u201d J. Things, vol. 3, 2019.",
     ("The way of things", "Van Dyke", 2019)),
    ("van der Berg J, Ross K. 2016. Data stewardship of things. Sci Data 3(1): 1-9.",
     ("Data stewardship of things", "van der Berg", 2016)),
    ("De Vries, Anna Maria, and Kim Lee. 2016. \u201cData stewardship.\u201d Sci Data 3(1): 1-9.",
     ("Data stewardship", "De Vries", 2016)),
    ("Raileanu, Laura Elena and Kim Lee. 2004. \u201cComparison of things.\u201d Ann 41(1): 7.",
     ("Comparison of things", "Raileanu", 2004)),
    ("Buuren, Stef van and Karin Lee. 2011. \u201cComparison of things.\u201d J Stat 45(3).",
     ("Comparison of things", "Buuren", 2011)),
    ("A. Smith, \u201cThe way of things,\u201d J. Things [Internet], 2019 [cited 2021 Mar 3].",
     ("The way of things", "Smith", 2019)),
])  # fmt: skip
def test_a_title_is_read_in_ieee_s_and_acl_s_styles(
    text: str, read: tuple[str, str, int | None],
) -> None:
    """The closed forms (`by_title._styled`)."""
    said = by_title.cited(text)
    assert (said.title, said.family, said.year) == read


@pytest.mark.parametrize("text", [
    # The same shape with the title before the year, which is read as it was.
    "Smith J. Rigor and Open Science. 2014. Nature Press.",
    "Lenhart A. Pew Internet. 2015. Teens and Social Media. https://example.org/a",
    "Smith J. Rigor and Open Science. 2014. In Proceedings of the 5th Conference on Records.",
    "Smith J. Rigor and Open Science. 2014. Annual lecture [Conference paper]. Paris.",
    "Aidan N. Gomez and Illia Polosukhin. 2017. Attention is all you need. TACL, 7:1-9.",
    "Kevin Knight. 1999. Decoding of things. Comput Linguist, 25(4):607-615.",
    # Names in full may be bodies (round 1 of #918).
    "Ann Devlin and Kim Lee. 2019. Pre-training of things. TACL, 7:1-9, 2020.",
    "World Bank and International Monetary Fund. 2019. Monitoring report of things. Washington, "
    "DC: World Bank.",
    "World Bank and U.S. Treasury. 2019. Monitoring report of things. Washington, DC: World Bank.",
    "World Bank and US Treasury. 2019. Monitoring report of things. Washington, DC: World Bank.",
    "European Commission, Joint Research Centre. 2019. Report of things. Brussels: The Press.",
    "Hal Daum\u00e9 III. 2007. Easy domain adaptation. Comput Linguist, 25(4):607-615.",
    # An entry with no title, whose journal stands after the year.
    "Vamathevan J, Clark D. 2019. Nat Rev Drug Discov 18: 41-58.",
    "Vamathevan J, Clark D. 2019. American Journal of Public Health. 109(3):312-5.",
    # A title with a word in quotation marks after a comma.
    "J. Smith. Race, \u201cethnicity,\u201d and health. J Things, 3(1):1-9, 2019.",
    "B. Lee, Race, \u201cethnicity,\u201d and health, J. Things 3 (2019) 1-9.",
    # A first author whose family name is not read exactly (round 2 of #918).
    "Ann Devlin and Kim Lee. 2019. \u201cPre-training of things.\u201d J Things 3(1): 1-9.",
    "Ann Devlin et al. 2019. \u201cPre-training of things.\u201d J Things 3(1): 1-9.",
    "World Bank and International Monetary Fund. 2019. \u201cMonitoring report of things.\u201d "
    "Washington, DC: World Bank.",
    "World Bank et al. 2019. \u201cMonitoring report of things.\u201d Washington, DC: World Bank.",
    'RStudio Team. 2017. "RStudio: a development environment." Boston: RStudio.',
    "Public Health England and Cancer Research UK. 2019. Report of things. London: Example Press.",
    "Cancer Research UK. 2019. Report of things. London: Example Press.",
    "Diabetes UK. 2019. Report of things. London: Example Press.",
    "U.S. Congress. 2019. Report of things. London: Example Press.",
    "U.S. Congress, \u201cThe way of things,\u201d J. Things, vol. 3, 2019.",
    "J. Smith Jr., \u201cThe way of things,\u201d J. Things, vol. 3, 2019.",
    "J. Robert Smith, \u201cThe way of things,\u201d J. Things, vol. 3, 2019.",
    "Smith JL Jr, Jones K. 2019. Data champions of things. Data Sci J, 18(23): 1-8.",
    "J. Robert Smith and K. Lee. 2019. Data champions of things. Data Sci J, 18(23): 1-8.",
    "Garcia Lopez K, Lee B. 2019. Data champions of things. Data Sci J, 18(23): 1-8.",
    "Hal Daum\u00e9 III. 2007. Easy domain adaptation. In Proceedings of ACL, pages 1-9.",
    "Robert L. Logan IV, Nelson F. Liu and Matthew E. Peters. 2019. Facts of language. In "
    "Proceedings of ACL, pages 1-9.",
    "John Smith, Jr., and Kim Lee. 2019. Facts of language. In Proceedings of ACL, pages 1-9.",
    "Maria Garcia Lopez and Kim Lee. 2019. Facts of language. In Proceedings of ACL, pages 1-9.",
    "Ann B. Garcia Lopez and Kim Lee. 2019. Facts of language. In Proceedings of ACL, pages 1-9.",
    "Alcohol, Drug Use and Crime Trends. 2019. A report of records. London: Example Press.",
    # Round 3 of #918: a second author's family name that is a particle, an initial with an
    # accent or a small letter, a middle name that is a particle, and a place for a title.
    "Denny Britz, Quoc Le, and Reid Pryzant. 2017. Domain mixing for things. J Things 3(1): 1-9.",
    "Dumont \u00c9, Martin P. 2019. Data champions of things. Data Sci J, 18(23): 1-8.",
    "Dumont \u00c9 and Martin P. 2019. Facts of language. In Proceedings of ACL, pages 1-9.",
    "Kim J-h, Lee S. 2019. Data champions of things. Data Sci J, 18(23): 1-8.",
    "Kiet Van Nguyen, Vu Nguyen, and Anh Nguyen. 2020. A dataset for things. In Proceedings of "
    "ACL, pages 1-9.",
    "De Vries et al. 2016. \u201cData stewardship of things.\u201d Sci Data 3(1): 1-9.",
    "Di Jin et al. 2020. Data stewardship of things. Sci Data 3(1): 1-9.",
    "Berg J. van der, Lee K. 2019. \u201cData stewardship of things.\u201d Sci Data 3(1): 1-9.",
    "Smith; Lee. 2019. Facts of language. In Proceedings of ACL, pages 1-9.",
    "Oxfam GB. 2019. Report of things. Oxford: Example Press.",
    # Round 4 of #918: initials of two letters, which made a family name of two words before a
    # comma, so that none is read there; and a place of three words for a title.
    "Schmidt Th, Meyer K. 2019. Data champions of things. Data Sci J, 18(23): 1-8.",
    "Ivanov Yu, Petrov A. 2019. Data champions of things. Data Sci J, 18(23): 1-8.",
    "Kim J-hyun, Lee S. 2019. Data champions of things. Data Sci J, 18(23): 1-8.",
    "Garcia Lopez, K., & Primi, C. 2010. Why ask of records. Stat J 9(1), 6-26.",
    "Garcia Lopez, Maria J., and Kim Lee. 2010. \u201cWhy ask of records.\u201d Stat J 9(1): 6.",
    "Ann Devlin, Suharjito, and Kim Lee. 2019. Pre-training of things. J Things 3(1): 1-9.",
    # Round 5: the authors of proceedings are read by a name in full where each is in full.
    "Garcia Lopez, Maria J., and Kim Lee. 2019. \u201cWhy ask of records.\u201d In Proceedings of "
    "the 5th Conference on Records, 1-9.",
    "Garcia Lopez, Maria, and Kim Lee. 2019. Why ask of records. In Proceedings of ACL, 1-9.",
    "Garcia Lopez, K., & Primi, C. 2019. Why ask of records. In Proceedings of ACL, pages 1-9.",
    "Schmidt Th, Meyer K. 2019. Data champions of things. In Proceedings of ACL, pages 1-9.",
    "Kim J-hyun, Lee S. 2019. Data champions of things. In Proceedings of ACL, pages 1-9.",
    "Ann Devlin, Suharjito, and Kim Lee. 2019. Pre-training of things. In Proceedings of ACL, "
    "pages 1-9.",
    "Smith J. Rigor and Open Science. 2014. Rio de Janeiro, Brazil. In Proceedings of the 5th "
    "Conference on Records, pages 1-9.",
    "Smith J. Rigor and Open Science. 2014. Salt Lake City, Utah, USA. In Proceedings of the 5th "
    "Conference on Records, pages 1-9.",
    "Smith J. Rigor and Open Science. 2014. New York, NY. In Proceedings of the 5th Conference "
    "on Records, pages 1-9.",
    "Smith J. Rigor and Open Science. 2014. Tokyo. In Proceedings of the 5th Conference on "
    "Records, pages 1-9.",
    "Vamathevan J, Clark D. 2019. Nat Rev Drug Discov 18, pp. 41-58.",
    "Vamathevan J, Clark D. 2019. Nat Rev Drug Discov 18: S41-S58.",
    # Entries that open with their title, editors, and a year with more than a year.
    "Ghosts in the classroom. 2019. A report of records. London: Example Press.",
    "Sex and Gender. 2019. A report of records. London: Example Press.",
    "Alcohol, Drugs and Crime. 2019. A report of records. London: Example Press.",
    "Depression Atlas. 2019. A report of records. London: Example Press.",
    "Ross K, Lee B (Eds.). 2019. Records of things. London: Example Press.",
    "Ross K, Lee B, eds. 2019. Records of things. London: Example Press.",
    "Withings. 2015 Apr 26. Withings services and conditions. https://example.org/a",
    "Census 2016. 2018. Profiles of the tracts. Ottawa: Example Press.",
    # A title that may be the proceedings it stands in.
    "Smith J. 2018. In Proceedings of the 5th Conference on Ghosts explained. London: Example "
    "Press; 2019.",
    # Quotation marks within quotation marks, or not closed, or none of a title's.
    "A. Smith, \u201cThe \u201cfog\u201d of things,\u201d J. Things, vol. 3, 2019.",
    'A. Smith, "The "fog," of things," J. Things, vol. 3, 2019.',
    "A. Smith, \u201cThe fog of things, J. Things, vol. 3, 2019.",
    "Ann Smith. 2019. \u201cThe \u201cS\u201d in ESG.\u201d J Things 3(1): 1-9.",
    "Ross K. 2019. 'Fog' in cities of things. Teach, 1(2), 3-4.",
    "Ross K. 2019. \u201cFog\u201d in cities of things. Teach, 1(2), 3-4.",
    "Example Agency, \u201cThe fog of things,\u201d J. Things, vol. 3, 2019.",
    "A. Smith wrote of fog, \u201cThe way of things,\u201d J. Things, vol. 3, 2019.",
])  # fmt: skip
def test_an_entry_not_in_the_styles_closed_forms_is_read_as_before(text: str) -> None:
    assert by_title._styled(text) is None
    assert by_title.cited(text) == by_title._cited_by_parts(text)


@pytest.mark.parametrize(("text", "read"), [
    # As docx-educ-A3 and docx-educ-2 print them.
    ("Anderson, J.R., Corbett A.T., Koedinger K, & Pelletier R. (1995). Cognitive tutors: Lessons "
     "learned. Journal of the Learning Sciences 4, 167\u2013207.",
     ("Cognitive tutors: Lessons learned", "Anderson", 1995)),
    ("Benjamini, Y., & Hochberg Y. (1995). Controlling the rate: a powerful approach to testing. J "
     "R Stat Soc Series B Stat Methodol 57, 289-300.",
     ("Controlling the rate: a powerful approach to testing", "Benjamini", 1995)),
    ("Klahr, D., & Carver, S.M. (1988). Objectives in a curriculum: Instruction and transfer. "
     "Cognitive Psychology 20, 362-404",
     ("Objectives in a curriculum: Instruction and transfer", "Klahr", 1988)),
    ("Klahr, D., & Nigam, M. (2004). The Equivalence of Learning Paths in Early Science "
     "Instruction. Psychological Science 15, 661-667",
     ("The Equivalence of Learning Paths in Early Science Instruction", "Klahr", 2004)),
    ("Trigwell, K., Prosser, M., & Taylor, P. (1994). Qualitative Difference in Approaches to "
     "Teaching First Year University Science. Higher Education 27, 75-84",
     ("Qualitative Difference in Approaches to Teaching First Year University Science",
      "Trigwell", 1994)),
    ("Kriewaldt, J., & Lee, S-J. (2022). Tracking the Extent of Out-of-Field Teaching of "
     "Geography. Geographical Education 35, 33\u201345.",
     ("Tracking the Extent of Out-of-Field Teaching of Geography", "Kriewaldt", 2022)),
    # One author, names with no stops, a page that reads as a year, and a subtitle.
    ("Roe, A. (2005). Records of care. Cell 4, 1\u20139.", ("Records of care", "Roe", 2005)),
    ("Roe A, Lee B (2005) Records of care. Scientific Reports 4, e1-e9.",
     ("Records of care", "Roe", 2005)),
    ("Roe, A. (2005). Records of care. Psychological Review 4, 1990-2001.",
     None),
    ("Roe, A. (2005). Records of care. Psychological Review 4, 1541-1555.", None),
    ("Roe, A. (2005). Records of care. Psychological Review 4, 1499-1550.",
     ("Records of care", "Roe", 2005)),
    ("Roe, A. (2005). Effects of Direct Instruction and Discovery Learning. J Physiol 4, 1-9.",
     ("Effects of Direct Instruction and Discovery Learning", "Roe", 2005)),
    ("Roe, A. (2005). Is it care? A review of things. Psychological Review 4, 15-55.",
     ("Is it care?", "Roe", 2005)),
    # A journal's last word that names none before a comma elsewhere, and a special issue in the
    # title, not the journal (round 1 of #942).
    ("Cohen, J. (1992). A power primer. Psychological Bulletin 112, 155\u2013159.",
     ("A power primer", "Cohen", 1992)),
    ("Roe, A. (2005). Introduction to the special issue on care. Cell 4, 1-9.",
     ("Introduction to the special issue on care", "Roe", 2005)),
    ("Roe, A. (2005). Records of care. Scientific Reports 4, 1-9.",
     ("Records of care", "Roe", 2005)),
    # A title that ends in "?" names no journal (round 2 of #942).
    ("Roe, A. (2005). What should trials report? Cell 4, 1-9.",
     ("What should trials report?", "Roe", 2005)),
    ("Roe, A. (2005). What is a special issue? Cell 4, 1-9.",
     ("What is a special issue?", "Roe", 2005)),
])  # fmt: skip
def test_an_article_that_ends_with_its_volume_a_comma_and_a_range_is_read(
    text: str, read: tuple[str, str, int] | None,
) -> None:
    """Basile, 2026-12-01: a first and a last page, after people and a year in brackets; two that
    read as years are none."""
    if read is None:
        assert by_title.sort(text).kind == by_title.OTHER
        return
    assert by_title.sort(text).kind == by_title.ARTICLE
    said = by_title.cited(text)
    assert (said.title, said.family, said.year) == read


@pytest.mark.parametrize("text", [
    # No range, years, a part of a book, a report, a paper, a special issue, ages and a month.
    "Roe, A. (2005). Records of care. Cell 4, 105.",
    "Roe, A. (2005). Records of care. Cell 4, e105.",
    "Roe, A. (2005). Records of war. World War 2, 1939-1945.",
    "Roe, A. (2005). Records of war. Example City 12, 1914-1918.",
    "Roe, A. (2005). Letters home. Example Archive 3, 1939\u201345.",
    # A first page that reads as a year before two digits, as a range of years (round 2 of #942).
    "Roe, A. (2005). Records of care. Pediatrics 115, 1995\u201398.",
    # A mark inside a journal's word ends no title (round 3 of #942).
    "Roe, A. (2005). Records of care. Example Working Papers on Yahoo!Answers 4, 1-9.",
    "Roe, A., & Lee, B. (2003). Diet and the prevention of disease. WHO Technical Report Series "
    "916, 1\u2013149.",
    "Roe, A. (2005). Records of care. Example Agency Technical Reports 12, 1-40.",
    "Roe, A. (2005). Records of care. Journal of Affairs, Special issue 2017, 79-84.",
    "Roe, A. (2005). Records of care. Journal of Affairs Special Issue 4, 79-84.",
    "Roe, A. (2005). Records of care. Cell 2017, 79-84.",
    "Roe, A. (2005). Records of care. Chapter 4, 79-84.",
    "Roe, A. (2005). Records of care. Part 4, 79-84.",
    "Roe, A. (2005). Records of care. Technical Report 4, 79-84.",
    "Roe, A. (2005). Records of care. Example Working Paper 4, 79-84.",
    "Roe, A. (2005). Records of care. Example Working Papers Series 4, 79-84.",
    "Roe, A. (2005). Records of care. Lessons for Grade 4, 10-12.",
    "Roe, A. (2005). Records of care. Children aged 4, 6-9.",
    "Roe, A. (2005). Records of care. Example Times March 4, 6-9.",
    "Roe, A. (2005). Records of care. Cell 4, 1-9, reprinted.",
    # No people, or not all read.
    "Example Agency (2005). Records of care. Cell 4, 1-9.",
    "Diabetes UK (2005). Records of care. Cell 4, 1-9.",
    "Roe, A., Example Consortium, & Lee B. (2005). Records of care. Cell 4, 1-9.",
    "Roe, A., & Lee, Bernd (2005). Records of care. Cell 4, 1-9.",
    "A. Roe (2005). Records of care. Cell 4, 1-9.",
    "Roe, A. Records of care. Cell 4, 1-9.",
    # No title, or a journal for one; a title of few capitals, with a stop, a second sentence, and
    # a journal with stops or after a comma; a chapter and a handbook.
    "Roe, A. (2005). Psychological Review of care 4, 1-9.",
    "Roe, A. (2005). Philosophical Transactions of the Royal Society. Series B 4, 1-9.",
    "Roe, A. (2005). Philosophical records of the Royal Society. Series B 4, 1-9.",
    "Roe, A. (2005). American Journal of Public Health and Education. Cell 4, 1-9.",
    "Roe, A. (2005). Records of the Royal Society of London. Series B 4, 1-9.",
    "Roe, A. (2005). Records of Care. Cell 4, 1-9.",
    "Roe, A. (2005). Example Structure Modeling Records Care. Cell 4, 1-9.",
    "Roe, A. (2005). Growth of E. coli in things. Cell 4, 1-9.",
    "Roe, A. (2005). Records of care. Evidence from things. Cell 4, 1-9.",
    "Hester, S., & Nagy, L. (2014). Records of care. CBE\u2014Life Sci. Educ. 13, 54\u201364",
    "Roe, A. (2005). Records of care in cells, Biophys J 4, 1-9.",
    "Roe, A. (2005). Records of care. In Books of care 4, 1-9.",
    "Roe, A. (2005). Records of care. Handbook of Things 4, 1-9.",
])  # fmt: skip
def test_an_entry_with_a_comma_before_its_pages_is_sorted_as_before(text: str) -> None:
    assert by_title.sort(text).kind == by_title.OTHER


@pytest.mark.parametrize(("text", "kind"), [
    ("Roe, A. (2005). Records of care. Cell, 4, 1-9.", by_title.ARTICLE),
    ("Roe, A. (2005). Records of care. Federal Register 4, 1-9.", by_title.LEGAL),
    ("Roe, A. (2005). Records of care. Example Press 4, 1-9.", by_title.BOOK),
    ("Roe, A. (2005). Records of care. Cell 4, 1-9. https://example.org/a", by_title.WEB),
])  # fmt: skip
def test_what_another_mark_sorts_is_so_still_before_a_comma(text: str, kind: str) -> None:
    assert by_title.sort(text).kind == kind


@pytest.mark.parametrize(("text", "read"), [
    # As docx-socio-2 prints them.
    ("ADJE, K. D. C. et al. Smart City Based on Open Data: A Survey. IEEE Access, v. 11, p. "
     "56726\u201356748, 2023.", ("Smart City Based on Open Data: A Survey", "ADJE", 2023)),
    ("ALAHI, M. E. E. et al. Integration of things: trends. Sensors, v. 23, n. 11, p. 5206, 2023.",
     ("Integration of things: trends", "ALAHI", 2023)),
    ("ALBINO, V.; BERARDI, U.; DANGELICO, R. M. Smart Cities: definitions. Journal of Urban "
     "Technology, v. 22, n. 1, p. 3\u201321, 2015.", ("Smart Cities: definitions", "ALBINO", 2015)),
    ("ALE, L. et al. Learning for planning in cities. ACM Trans. Internet Technol., v. 21, n. 3, "
     "2021.", ("Learning for planning in cities", "ALE", 2021)),
    ("ANTONIALLI, D. M.; KIRA, B. Planejamento urbano do futuro. Revista Brasileira de Estudos "
     "Urbanos, v. 22, p.e202003, 2020.", ("Planejamento urbano do futuro", "ANTONIALLI", 2020)),
    ("ASHA, A. et al. Optimized prediction of things. Measurement, v. 210, p. 112505, mar. 2023.",
     ("Optimized prediction of things", "ASHA", 2023)),
    ("FARID, A. M.; MARTINS, J. S. B. et al. Drivers of things. IEEE Potentials, v. 40, n. 1, p. "
     "6\u201310, jan. 2021. ISSN 1558-1772.", ("Drivers of things", "FARID", 2021)),
    ("FRAN\u00e7A, K. D. L. d.; MARTINS, L. M. Destinos: um estudo. Revista de Turismo, v. 12, n. "
     "2, p. 208\u2013230, 2024.", ("Destinos: um estudo", "FRAN\u00e7A", 2024)),
    ("GRACIAS, J. S. et al. Smart Cities A Structured Literature Review. Smart Cities, v. 6, n. 4, "
     "p. 1719\u20131743, 2023.", ("Smart Cities A Structured Literature Review", "GRACIAS", 2023)),
    ("JO\u00e3O, B. D. N.; SOUZA, C. L. D. A review of things. Cadernos EBAPE.BR, v. 17, "
     "p.1115\u20131130, 2020.", ("A review of things", "JO\u00e3O", 2020)),
    ("SINGH, S. K.; JEONG, Y.-S. Infrastructure of cities. Sustainable Cities and Society, v. 60, "
     "p. 102252, 2020.", ("Infrastructure of cities", "SINGH", 2020)),
    ("CHEN, H. et al. A model of things. Complexity, v. 2020, p. 1\u201310, 2020.",
     ("A model of things", "CHEN", 2020)),
    # Given names in full (Basile, 2026-12-01).
    ("SILVA, Jo\u00e3o Carlos da; SOUZA, Maria. Um estudo de caso. Revista, S\u00e3o Paulo, v. 2, "
     "n. 1/2, p. 3-9, jan./jun. 2010.", ("Um estudo de caso", "SILVA", 2010)),
    ("DE OLIVEIRA FILHO, Jos\u00e9 A. B.; D'\u00c1VILA, M. da. Um estudo de caso. Estudos, v. 2, "
     "n. esp., maio/ago. 2010a.", ("Um estudo de caso", "DE OLIVEIRA FILHO", 2010)),
    ("S\u00c1, Ana-Maria; et al. Um estudo? Uma revis\u00e3o. Estudos, v. 2, n. 3, 2010.",
     ("Um estudo?", "S\u00c1", 2010)),
    # A family name that is a place's.
    ("LISBOA, Jo\u00e3o; ROMA, M. Um estudo de caso. Estudos, v. 2, n. 3, 2010.",
     ("Um estudo de caso", "LISBOA", 2010)),
    # A journal with stops, or that opens with a small letter; a title that ends with capitals, a
    # bracket or a number.
    ("ROE, J. Um caso de coisas. Rev. Bras. Bot., v. 2, p. 3, 2010.",
     ("Um caso de coisas", "ROE", 2010)),
    ("ROE, J. Um caso de IoT. e-Comp\u00f3s, v. 2, p. 3, 2010.", ("Um caso de IoT", "ROE", 2010)),
    ("ROE, J. Um caso (o de AI). Em Quest\u00e3o, v. 2, n. 1\u20132, p. 3, 2010.",
     ("Um caso (o de AI)", "ROE", 2010)),
    ("ROE, Washington. Um estudo de IA. Estudos, v. 2, p. 3, 2010.",
     ("Um estudo de IA", "ROE", 2010)),
    # A title in capitals that holds a stop is cut there before a journal with stops, and the whole
    # of it stands among its titles (round 2 of #925).
    ("ROE, J. Smart cities in Brazil. Systematic Review. J. Urban Technol., v. 6, p. 3, 2023.",
     ("Smart cities in Brazil", "ROE", 2023)),
    ("ROE, J. Uma homenagem ao Prof. Silva. Rev. Bras. Bot., v. 2, p. 3, 2010.",
     ("Uma homenagem ao Prof", "ROE", 2010)),
    # A chapter "Em" a book with no colon, which a journal may open with.
    ("ROE, J. Um caso de coisas. Em Cidades Digitais, v. 2, p. 33-40, 2010.",
     ("Um caso de coisas", "ROE", 2010)),
    ("FAO, Roma. Um caso de coisas. Estudos, v. 2, p. 3, 2010.",
     ("Um caso de coisas", "FAO", 2010)),
    # An initial before a capital is the author's, whatever it is: "D. Pedro II" (round 1 of #925).
    ("ROE, J. D. Pedro II e a rep\u00fablica. Estudos, v. 2, p. 3, 2010.",
     ("Pedro II e a rep\u00fablica", "ROE", 2010)),
    ("ROE, J. Coisas desde 1968. Estudos, v. 2, p. 3, 2010.", ("Coisas desde 1968", "ROE", 2010)),
    ("ROE, J. Casos de uma lei. Estudos, v. 2, p. 3, 2010.", ("Casos de uma lei", "ROE", 2010)),
    # A colon a journal's name holds, and a title that opens with no name.
    ("LI, D. A study of things. Physica A: Statistical Mechanics, v. 2, p. 3, 2010.",
     ("A study of things", "LI", 2010)),
    ("LI, D. In vivo study of things. In Vitro, v. 2, p. S3-S9, 2010.",
     ("In vivo study of things", "LI", 2010)),
])  # fmt: skip
def test_an_article_in_abnt_is_read(text: str, read: tuple[str, str, int]) -> None:
    """The Brazilian standard's style (Basile, 2026-12-01): pages or an issue's number, initials or
    given names in full."""
    assert by_title.sort(text).kind == by_title.ARTICLE
    said = by_title.cited(text)
    assert (said.title, said.family, said.year) == read


@pytest.mark.parametrize("text", [
    # No journal, a report, a volume alone, a roman volume, no volume, and something after it.
    "DIVINO, S.; MAGALH\u00e3ES, R. Cidades de coisas. v. 15, p. 1747\u20131771, 2024.",
    "KITCHENHAM, B. Procedures for reviews. Keele, UK, Keele Univ., v. 33, 08 2004.",
    "ROE, J. A study of things. Estudos, v. 2, 2010.",
    "ROE, J. A study of things. Estudos, v. XII, p. 3, 2010.",
    "ROE, J. A study of things. Estudos, p. 3, 2010.",
    "ROE, J. A study of things. Estudos, jan. 2024.",
    "ROE, J. A study of things. Estudos, v. 2, p. 3, 2010. 120 f.",
    "ROE, J. A study of things. Estudos, v. 2, p. 3, 2010",
    # No people, or not all read: a body, a body among people, a suffix, a name that is not in
    # capitals, an initial before a given name, an organiser, "and".
    "BRASIL. Lei de acesso a coisas. Estudos, v. 2, p. 3, 2010.",
    "S\u00c3O PAULO (Estado). Lei de acesso a coisas. Estudos, v. 2, p. 3, 2010.",
    "MINAS GERAIS, Tribunal de Justi\u00e7a. Um caso de coisas. Estudos, v. 2, p. 3, 2010.",
    "USP, Escola Polit\u00e9cnica. Um caso de coisas. Estudos, v. 2, p. 3, 2010.",
    "BRASIL, Casa Civil. Um caso de coisas. Estudos, v. 2, p. 3, 2010.",
    "OECD, Paris. Um caso de coisas. Estudos, v. 2, p. 3, 2010.",
    "OECD, Paris; ROE, J. Um caso de coisas. Estudos, v. 2, p. 3, 2010.",
    "CONSELHO NACIONAL, Recife. Um caso de coisas. Estudos, v. 2, p. 3, 2010.",
    "ROE, J.; GRUPO DE ESTUDOS. Um caso de coisas. Estudos, v. 2, p. 3, 2010.",
    "ROE, J., Jr. Um caso de coisas. Estudos, v. 2, p. 3, 2010.",
    "Roe, J. Um caso de coisas. Estudos, v. 2, p. 3, 2010.",
    "ROE, J. Maria; SILVA, A. Um caso de coisas. Estudos, v. 2, p. 3, 2010.",
    "CENTRO, J. Um caso de coisas. Estudos, v. 2, p. 3, 2010.",
    "DOS SANTOS DA SILVA, J. Um caso de coisas. Estudos, v. 2, p. 3, 2010.",
    "ROE, J. (Org.). Um caso de coisas. Estudos, v. 2, p. 3, 2010.",
    "ROE, J. e SILVA, A. Um caso de coisas. Estudos, v. 2, p. 3, 2010.",
    "Um caso de coisas. Estudos, v. 2, p. 3, 2010.",
    # A title that opens with an initial or a small word after an initial, in quotation marks,
    # with no word in small letters nor four words, or a journal's words.
    "ROE, J. et al. E. coli de coisas. Estudos, v. 2, p. 3, 2010.",
    "ROE, J. A. thaliana de coisas. Estudos, v. 2, p. 3, 2010.",
    'ROE, J. "Um caso de coisas". Estudos, v. 2, p. 3, 2010.',
    "ROE, J. Cidades Inteligentes. Estudos, v. 2, p. 3, 2010.",
    "ROE, J. Um caso de f\u00e9. Estudos, v. 2, p. 3, 2010.",
    "ROE, J. Revista brasileira de Bot\u00e2nica. Nova s\u00e9rie, v. 2, p. 3, 2010.",
    "ROE, J. Estudos de coisas, v. 2, p. 3, 2010.",
    # A title that holds a stop, a second sentence, and a title alone that holds one.
    "ROE, J. O caso da E. coli em coisas. Estudos, v. 2, p. 3, 2010.",
    "ROE, J. O caso de Azospirillum sp. Estudos. Revista, v. 2, p. 3, 2010.",
    "ROE, J. Smart Cities in Brazil. A Systematic Review. Smart Cities, v. 6, p. 3, 2023.",
    "ROE, J. Smart Cities in Brazil. A Review. J. Things., v. 6, p. 3, 2023.",
    "ROE, J. Uma homenagem ao Prof. Silva. Estudos, v. 2, p. 3, 2010.",
    "ROE, J. Um caso de coisas. Folha de S. Paulo, v. 2, p. 3, 2010.",
    "ROE, J. Um caso de coisas. Rev. Bras. Bot., S\u00e3o Paulo, v. 2, p. 3, 2010.",
    "ROE, J. Um caso de coisas. J. Polym. Sci. A Polym. Chem., v. 2, p. 3, 2010.",
    "ROE, J. Um estudo do sr. Silva em coisas. Estudos, v. 2, p. 3, 2010.",
    "ROE, J. Um caso de coisas. Outro caso de coisas. Estudos, v. 2, p. 3, 2010.",
    "ROE, J. O caso da E. coli em coisas, v. 2, p. 3, 2010.",
    "ROE, J. Resenha de: SILVA, M. Um livro. Estudos, v. 2, p. 3, 2010.",
    "ROE, J. J. Am. Chem. Soc., v. 2, p. 3, 2010.",
    # A book, its chapter, a meeting, a thesis, a report and an official journal.
    "ROE, J. Um caso de coisas. S\u00e3o Paulo: Atlas, v. 2, p. 3, 2010.",
    "ROE, J. Um caso de coisas. 2. ed. Rio de Janeiro, v. 2, p. 3, 2010.",
    "ROE, J. Um caso de coisas. Editora Atlas, v. 2, p. 3, 2010.",
    "ROE, J. Um caso de coisas. In Um livro, v. 2, p. 3, 2010.",
    "ROE, J. Um caso de coisas. Anais do Congresso de Coisas, v. 2, p. 3, 2010.",
    "ROE, J. Um caso de coisas. Anais..., v. 2, p. 3, 2010.",
    "ROE, J. Um caso de coisas. Tese, v. 2, p. 3, 2010.",
    "ROE, J. Um caso de coisas. Trabalho de conclus\u00e3o de curso, v. 2, p. 3, 2010.",
    "ROE, J. Um caso de coisas. Cole\u00e7\u00e3o Primeiros Passos, v. 2, p. 3, 2010.",
    "ROE, J. Um caso de coisas. Technical Report, v. 2, p. 3, 2010.",
    "ROE, J. Um caso de coisas. Di\u00e1rio Oficial, v. 2, p. 3, 2010.",
])  # fmt: skip
def test_an_entry_with_no_such_abnt_end_or_people_is_sorted_as_before(text: str) -> None:
    assert by_title.sort(text).kind == by_title.OTHER
    assert by_title._styled(text) is None


@pytest.mark.parametrize(("text", "kind"), [
    ("ROE, J. Um caso de coisas. Federal Register, v. 2, p. 3, 2010.", by_title.LEGAL),
    ("ROE, J. Um caso de coisas. Example Press, v. 2, p. 3, 2010.", by_title.BOOK),
    ("ROE, J. Um caso de coisas. Estudos, v. 2, p. 3, 2010. Dispon\u00edvel em: https://example.org",
     by_title.WEB),
    ("BARDET, G. L\u2019Urbanisme. Paris: Presses Universitaire de France, 1988. v. 13\u00e8me. "
     "ISBN 978-2-13-041924-2.", by_title.BOOK),
    ("COMBES, P.-P.; GOBILLON, L. Chapter 5. In: DURANTON, G. (Ed.). Handbook of things. [S.l.: "
     "s.n.], 2015. v. 5, p. 247\u2013348.", by_title.CHAPTER),
])  # fmt: skip
def test_what_another_mark_sorts_is_no_abnt_article(text: str, kind: str) -> None:
    assert by_title.sort(text).kind == kind


@pytest.mark.parametrize(("text", "family"), [
    ("TANG, B. et al. Computing of things. In: Proceedings of things. [S.l.: s.n.], 2015.", "TANG"),
    ("CHIN, J.; LAM, I. Services of things. In: 2017 IEEE 26th International Symposium on Things. "
     "[s.n.], 2017.", "CHIN"),
    ("DA LUZ, M. Um caso de coisas. London: Example Press; 2019.", "DA LUZ"),
    ("LI, D., WU, H. A study of things. Teach. 2019;1:2.", "LI"),
    # A family name read already is the same, and initials and a body's are none.
    ("SILVA LUZ, M. Um caso de coisas. London: Example Press; 2019.", "SILVA"),
    # In ABNT's form a name is read whole, whatever else sorts the entry.
    ("SILVA LUZ, M. Um caso de coisas. Example Press, v. 2, p. 3, 2010.", "SILVA LUZ"),
    ("Ross KL, M. A study of things. Teach. 2019;1:2.", "Ross"),
    ("WHO. A study of things. Teach. 2019;1:2.", ""),
    ("FAO (2011) A study of things. Rome: Example Press; 2011.", ""),
    ("HESA, (2019) A study of things. London: Example Press.", ""),
    ("CDC, U.S. A study of things. Teach. 2019;1:2.", ""),
    ("WU H, LI D. A study of things. Teach. 2019;1:2.", ""),
    ("ITU-T, T. S. A study of things. Geneva: Example Press; 2019.", "ITU-T"),
])  # fmt: skip
def test_a_name_of_few_capitals_before_dotted_initials_is_a_family_name(
    text: str, family: str,
) -> None:
    """Basile, 2026-12-01: in every kind of entry; "TANG" was read as initials."""
    assert by_title.cited(text).family == family


@pytest.mark.parametrize(("text", "family"), [
    ("Teperek M et al. Data stewardship. J Cur. 2018;13:141.", "Teperek"),
    ("Smith J, et al. Data stewardship. J Cur. 2018;13:141.", "Smith"),
    ("A. Smith et al. Data stewardship. J Cur, 13:141, 2018.", "Smith"),
    ("Metal B. Data stewardship. J Cur. 2018;13:141.", "Metal"),
])  # fmt: skip
def test_et_al_is_no_part_of_a_family_name(text: str, family: str) -> None:
    """Basile, 2026-11-30: "Everywhere", in any style."""
    assert by_title.cited(text).family == family


@pytest.mark.parametrize(("text", "read"), [
    # Nature's.
    ("Carvalho, A. L. et al. Evidence for a dual mode. Proc. Natl Acad. Sci. USA 104, "
     "3089\u20133094 (2007).", ("Evidence for a dual mode", "Carvalho", 2007)),
    ("Evans, E. & Ritchie, K. Strength of bonds. Biophys. J. 72, 1541\u20131555 (1997).",
     ("Strength of bonds", "Evans", 1997)),
    ("Thomas, W. E., Vogel, V. & Sokurenko, E. V. Catch bonds. Methods Mol. Biol. 1886, "
     "163\u2013189 (2019).", ("Catch bonds", "Thomas", 2019)),
    ("Bell, G. I. Models for cells. Science 200, 618\u2013627 (1978)",
     ("Models for cells", "Bell", 1978)),
    ("Ben David, Y. et al. Systems of the gut. Mol. Cell 70, 695\u2013706.e5 (2018).",
     ("Systems of the gut", "Ben David", 2018)),
    ("van der Berg, J.-P., d\u2019Angelo, M. and \u0160id\u00e1k, \u017d. Is it fog? A review. "
     "Elife 4, e10319 (2015).", ("Is it fog?", "van der Berg", 2015)),
    ("Holland, J. M. et al. The dynamics of P. madidus in the UK. Int. J. Ecol. 30, 35-53 "
     "(2004).", ("The dynamics of P. madidus in the UK", "Holland", 2004)),
    ("Roe, A., Lee, B., et al. Bonds of things. Sci. Adv. 3, eaaq0508 (2017).",
     ("Bonds of things", "Roe", 2017)),
    ("Roe, A. & Lee, B. In vivo imaging of cells. Nature 489, 57-74 (2012).",
     ("In vivo imaging of cells", "Roe", 2012)),
    ("Rubin, D. B. Imputation after years. J. Am. Stat. Assoc. 91, 473\u2013489. (1996).",
     ("Imputation after years", "Rubin", 1996)),
    ("Roe, A. & Lee, B. Bonds of things. Scientific Reports 6, 38292 (2016).",
     ("Bonds of things", "Roe", 2016)),
    ("Roe, A. & Lee, B. Bonds of things. Sci. Rep. 6, 38292 (2016).",
     ("Bonds of things", "Roe", 2016)),
    # The volume is a year.
    ("Roe, A. & Lee, B. Bonds of things. J. Nanotechnol. 2018, 9380573 (2018).",
     ("Bonds of things", "Roe", 2018)),
    # The Lecture Notes'.
    ("Ali, A., Rui, Y.: Review on things: synthesis. Frontiers in Chemistry 9, 629054 (2021)",
     ("Review on things: synthesis", "Ali", 2021)),
    ("Manley, M.E., May, A.F., et al.: Intrinsic localization in PbSe. Nature communications "
     "10, 1928 (2019)", ("Intrinsic localization in PbSe", "Manley", 2019)),
    ("d\u2019Angelo, M., Lecis, N.: Materials: a review. Energies 16(17), 6409 (2023)",
     ("Materials: a review", "d\u2019Angelo", 2023)),
    # Science's.
    ("J. Kelly, T. Sadeghieh, K. Adeli, Peer review: benefits, critiques, & A guide. EJIFCC. "
     "25, 227\u2013243 (2014).", ("Peer review: benefits, critiques, & A guide", "Kelly", 2014)),
    ("H. B. G. Casimir, On the attraction of plates. Proc. Kon. Ned. Acad. 51, 793-795 (1948).",
     ("On the attraction of plates", "Casimir", 1948)),
    ("N. Black, S. van Rooyen, and F. Godlee, What makes a good review? JAMA. 280, 231\u2013233 "
     "(1998).", ("What makes a good review?", "Black", 1998)),
])  # fmt: skip
def test_an_article_that_ends_with_its_volume_pages_and_year_is_read(
    text: str, read: tuple[str, str, int],
) -> None:
    """The three styles of `auditing.closing_year` (Basile, 2026-11-30), each an article, its
    year the one in brackets at its end and no page or volume."""
    assert by_title.sort(text).kind == by_title.ARTICLE
    said = by_title.cited(text)
    assert (said.title, said.family, said.year) == read


@pytest.mark.parametrize("text", [
    # No people, or not all read: a body, a group among people, a suffix, no author, two words
    # of which one may be a given name, a title in a small letter after a comma.
    "Example Health Agency. Report of things. Tech. Rep. Ser. 916, 1\u2013149 (2003).",
    "Roe, A., Example Consortium & Lee, B. Bonds of things. Nature 489, 57\u201374 (2012).",
    "Roe, A. & the Example Consortium. Bonds of things. Nature 489, 57\u201374 (2012).",
    "King, M. L., Jr. & Lee, B. Bonds of things. Nature 489, 57\u201374 (2012).",
    "U.S. Congress, Report of things. Example Record 12, 3\u201330 (2008).",
    "Bonds of things. Nature 489, 57\u201374 (2012).",
    "J. Robert Smith, Bonds of things. Nature 489, 57\u201374 (2012).",
    "J. Roe, bonds of things. Nature 489, 57\u201374 (2012).",
    # No title, and no journal.
    "Roe, A. & Lee, B. Nature 489, 57\u201374 (2012).",
    "J. Roe, K. Lee, Nature 489, 57\u201374 (2012).",
    "Roe, A., Lee, B.: Nature 489, 57\u201374 (2012)",
    # A chapter, a part of a book, and dates.
    "Roe, A. & Lee, B. Bonds of things. In Handbook of records 12, 3\u201345 (2007).",
    "Roe, A. & Lee, B. Bonds of things. in Trends of Records 12, 3\u201345 (2007).",
    "Roe, A. Bonds of things. Chapter 3, 45\u201367 (2007).",
    "Roe, A. Bonds of things. Records, part 3, 45\u201367 (2007).",
    "Roe, A. Bonds of things. Example Times March 12, 2019 (2019).",
    "Roe, A. Bonds of things. Example Times Sept. 14, 18 (2019).",
    "Roe, A. Letters home. Paris 1914, 1918 (1920).",
    "Roe, A. Letters home. Example City 12, 2019 (2019).",
    "Roe, A. Bonds of things (Example Society, 2007).",
    "Roe, A. Bonds of things. Example Society (2007).",
    # Another end.
    "Roe, A. Bonds of things. Nature 489 (2012) 57\u201374.",
    "Roe, A. Bonds of things. Nature (2012).",
    "Roe, A. Bonds of things. arXiv:2408.04665 (2024).",
    # A title that opens with a word in small letters, or an initial, after an initial.
    "Roe, A. & Lee, B. S. aureus of things. Nature 489, 57\u201374 (2012).",
    "Roe, A. & Lee, B. de novo things. Nature 489, 57-74 (2012).",
    "Roe, A. et al. E. coli growth of things. Nature 489, 57-74 (2012).",
    # Round 1 of #920: a group or a name in full in Science's style, a journal alone that has
    # stops, a body's initials after its name, and a range of years.
    "J. Roe, Example Consortium, Bonds of things. Nature 489, 57-74 (2012).",
    "J. Roe, 1000 Genomes Project Consortium, Bonds of things. Nature 489, 57-74 (2012).",
    "J. Roe, Maria Lee, Bonds of things. Nature 489, 57-74 (2012).",
    "J. Roe, Writing committee of care, Bonds of things. Nature 489, 57-74 (2012).",
    "Evans, E. & Ritchie, K. Biophys. J. 72, 1541-1555 (1997).",
    "Evans, E. & Ritchie, K. Proc. Natl Acad. Sci. USA 104, 3-9 (2007).",
    "Evans, E., Ritchie, K.: Localization in PbSe. Nature 104, 3-9 (2007)",
    "Evans, E., Ritchie, K.: J. Am. Chem. Soc. 104, 3-9 (2007)",
    "E. Evans and K. Ritchie, Biophys. J. 72, 1541 (1997).",
    "E. Evans, K. Ritchie, Angew. Chem. Int. Ed. 72, 1541 (1997).",
    "Congress, U.S. Report of things. Example Record 12, 3-30 (2008).",
    "Geological Survey, U.S. Report of things. Example Record 12, 3-30 (2008).",
    "Roe, A. Bonds of things. Handbook of records. Ch. 3, 45-67 (2007).",
    "Roe, A. Letters home from war. Paris 1914, 1916-1918 (1920).",
    # Round 2 of #920: a journal or a book after a comma, a group and a name that the words of a
    # name are in, a journal's words, and a body, its initials apart.
    "S. Durr, Z. Fodor, Ab initio determination of masses, Phys. Rev. Lett. 12, 345 (2007).",
    "Durr, S. & Fodor, Z. Determination of hadron masses, J. Chem. Phys. 12, 345 (2007).",
    "Durr, S., Fodor, Z.: Determination of hadron masses, J. Chem. Phys. 12, 345 (2007)",
    "J. Roe, Bonds of things, in Proc. Symp. Pure Math. 12, 3-45 (2007).",
    "Roe, A. Bonds of things, in Proc. Symp. Pure Math. 12, 3-45 (2007).",
    "Roe, A. & Lee, B. In Handbook of records. Ser. 12, 3-45 (2007).",
    "J. Roe, European alliance against depression, Bonds of things. Nature 489, 57 (2012).",
    "J. Roe, European alliance against depression. Bonds of things. Nature 489, 57 (2012).",
    "J. Roe, Ahmad bin Hassan, Bonds of things. Nature 489, 57-74 (2012).",
    "J. Roe, Ahmad bin Hassan. Bonds of things. Nature 489, 57-74 (2012).",
    "J. Roe, Ahmad bin Hassan. Protein Structure Modeling. Nature 489, 57 (2012).",
    "Roe, A. Bonds of things, Zeitschrift f\u00fcr Phys. A 12, 3 (2007).",
    "Roe, A. & Lee, B. Comptes rendus Acad. Sci. Paris 245, 1-3 (1957).",
    "Roe, A. & Lee, B. Zeitschrift f\u00fcr anorg. allg. Chem. 330, 1-9 (1988).",
    "Roe, A. et al. on behalf of the Example Group. Bonds of things. Nature 489, 57 (2012).",
    "Roe, A. et al. for the Example Group. Bonds of things. Nature 489, 57-74 (2012).",
    "Congress, U. S. Report of things. Example Record 12, 3-30 (2008).",
])  # fmt: skip
def test_an_entry_with_no_such_end_or_people_is_sorted_as_before(text: str) -> None:
    assert by_title.sort(text).kind == by_title.OTHER


@pytest.mark.parametrize("text", [
    # An article by its issue, whose authors or title are read by no form of the end: as before.
    "J. Kelly, K. Adeli Smith, and L. Roe. Bonds of things. Nature 489(3), 57-74 (2012).",
    "J. Kelly, Example Study Group, and L. Roe. Bonds of things. Nature 489(3), 57-74 (2012).",
    "J. Kelly, K. Adeli. Bonds of things, Of Records. Nature 489(3), 57-74 (2012).",
    "K. L. Ross. Bonds of things. Nature 489(3), 57-74 (2012).",
    # Round 1 of #920: a last author that is a group, or in full.
    "K. L. Ross, Example Study Group. Bonds of things. Nature 489(3), 57-74 (2012).",
    "J. Kelly, K. Adeli, Maria Lee. Bonds of things. Nature 489(3), 57-74 (2012).",
    "J. Kelly, Maria van der Berg. Bonds of things. Nature 489(3), 57-74 (2012).",
    "J. Kelly, Working group on care. Bonds of things. Nature 489(3), 57-74 (2012).",
    # Round 2 of #920: a group that no list of words names.
    "J. Kelly, K. Adeli, European alliance against depression. Bonds of things. Nature 489(3), "
    "57-74 (2012).",
    "Ng, M. C., & Le, K. (2012). Bonds of things. Nature 489, 57-74 (2012).",
    "K. Roe, J-h. Lee, and A. Ng. Bonds of things. Nature 489(3), 57-74 (2012).",
    "Roe, A.; Lee, B. Bonds of things. Nature 489(3), 57-74 (2012).",
    "Roe, A. 'Bonds. A review of things', J. Records 489(3), 57-74 (2012).",
    'Roe, A. "Bonds. A review of things", J. Records 489(3), 57-74 (2012).',
])  # fmt: skip
def test_an_entry_of_another_style_with_that_end_is_read_as_before(text: str) -> None:
    assert by_title._styled(text) is None
    assert by_title.cited(text) == by_title._cited_by_parts(text)


@pytest.mark.parametrize(("text", "read"), [
    ("Roe, A., Lee, B. & Konzak, C. F. A code for cereals. Weed Res. 14 (6), 415-421.",
     ("A code for cereals", "Roe", None)),
    ("Case, B. et al. A compendium of translations. Example Press, Washington, DC (2025).",
     ("A compendium of translations", "Case", 2025)),
    ("Tiwari,V.K., Sch\u00a8 ubeler,D. and Beisel,C. (2011) A function of cells. Nat. Genet., 44, "
     "94-100.", ("A function of cells", "Tiwari", 2011)),
    ("Yamada,D., P\u00b4 erez,R. et al. (2009) The kinase of cells. Oncogene, 28, 2535-2544.",
     ("The kinase of cells", "Yamada", 2009)),
    ("Brown, R.H., Stewart, M.E. & Auyeung, B. (in press). Validation of a measure. Eur J "
     "Psychol.", ("Validation of a measure", "Brown", None)),
    ("Roe, I. & Lee, B. et al. Detection of things. In: Ross K, editor. Records. Paris: Example "
     "Press; 2019.", ("Detection of things", "Roe", 2019)),
    ("Roe, A. & Lee, B. 2019. Detection of things. Teach, 1(2), 3-4.",
     ("Detection of things", "Roe", 2019)),
    # What is no person's name and initials is the title's still.
    # Harvard's, whose year follows them after a comma, as it was (round 1 of #920).
    ("Evans, E. and Ritchie, K., 1997. Strength of bonds. J Records, 72(4), pp.1541-1555.",
     ("and Ritchie, K., 1997", "Evans", None)),
    ("Smith J. And Vitamin D, A. K. in things. Teach. 2019;1:2.",
     ("And Vitamin D, A. K", "Smith", 2019)),
    ("Smith J. Et alia of things. Teach. 2019;1:2.", ("Et alia of things", "Smith", 2019)),
    ("Smith J. & others of things. Teach. 2019;1:2.", ("& others of things", "Smith", 2019)),
    ("Van Emden, H. F. & Harrington, R. (eds) Aphids as pests (Cabi, 2017).",
     ("(eds) Aphids as pests (Cabi, 2017)", "Van Emden", None)),
])  # fmt: skip
def test_the_last_author_after_a_stop_is_read_with_the_others(
    text: str, read: tuple[str, str, int | None],
) -> None:
    """"& Konzak, C. F." and "et al." were the title (Basile, 2026-11-30: in every kind)."""
    said = by_title.cited(text)
    assert (said.title, said.family, said.year) == read


@pytest.mark.parametrize(("text", "read"), [
    # The year in brackets after the authors, Vancouver's names.
    ("Wang S, Hirschberg R (2003) BMP7 antagonizes things in cells. Am J Physiol Renal Physiol "
     "284: F1006\u20131013.", ("BMP7 antagonizes things in cells", "Wang", 2003)),
    ("Preisig P (1999) A mechanism of things. Kidney Int 56: 1193\u20131198.",
     ("A mechanism of things", "Preisig", 1999)),
    ("de Caestecker M, Di Nicola M, O\u2019Brien J-P, et al. (2006) The role of things. J Am Soc "
     "Nephrol 13 Suppl 1: S14\u201321.", ("The role of things", "de Caestecker", 2006)),
    ("Kron A, Roe B, Lee C et al (2018) Impact of things on records. Ann Oncol 29:2068\u20132075",
     ("Impact of things on records", "Kron", 2018)),
    ("Geissdoerfer M, Savaget P (2017) The circular economy \u2013 a new paradigm? Journal of "
     "Cleaner Production 143:757\u2013768.",
     ("The circular economy \u2013 a new paradigm?", "Geissdoerfer", 2017)),
    ("Roe A (2016) Records of things in Canada. Health Place 23:345-350.",
     ("Records of things in Canada", "Roe", 2016)),
    ("Roe A (2016) Things revisited and reviewed. F1000Research 5:12.",
     ("Things revisited and reviewed", "Roe", 2016)),
    ("Friedman JH (2001) Greedy approximation of functions. Ann Stat 29:1189-1232.",
     ("Greedy approximation of functions", "Friedman", 2001)),
    ("Roe A (2003) Should we treat HIV? Lancet 12:3-9.", ("Should we treat HIV?", "Roe", 2003)),
    ("Roe A, Lee B (2003) Effects of things on cannabidiol. Lancet 12:3-9.",
     ("Effects of things on cannabidiol", "Roe", 2003)),
    ("Roe A (2003) Records of things at follow up. Lancet 12:3-9.",
     ("Records of things at follow up", "Roe", 2003)),
    ("Roe A, Lee B: Records of women given estradiol. Nature 2011, 22(1):15-23.",
     ("Records of women given estradiol", "Roe", 2011)),
    ("Roe A (2003) Is it fog? A review of things. Lancet 12:3-9.", ("Is it fog?", "Roe", 2003)),
    ("Roe A (2003) Is it fog? Open vs closed things of care. Lancet 12:3-9.",
     ("Is it fog?", "Roe", 2003)),
    ("Roe A (2003) Is it fog? In vitro studies of things. Lancet 12:3-9.",
     ("Is it fog?", "Roe", 2003)),
    ("Roe A (2016) Bonds of things. eLife 5:e12345.", ("Bonds of things", "Roe", 2016)),
    ("Roe A (2016) Bonds of things. npj Vaccines 5:12.", ("Bonds of things", "Roe", 2016)),
    ("Roe A (2003) Records of care in 2001. Lancet 12:3-9.",
     ("Records of care in 2001", "Roe", 2003)),
    ("Roe A (2003) Records of things under control. Lancet 12:3-9.",
     ("Records of things under control", "Roe", 2003)),
    ("Roe, A.B.C.D. (2003). Bonds of things. Nature 489:57-74.",
     ("Bonds of things", "Roe", 2003)),
    ("Roe A (2003) Records of care: a study of p53 (mdm2). Physiol Rev 29:1995-2003.",
     ("Records of care: a study of p53 (mdm2)", "Roe", 2003)),
    ("Roe A, Lee B (2015) Things of the gut. Cell Rep 11(2):R379\u2013R381.",
     ("Things of the gut", "Roe", 2015)),
    # APA's names, and a given name's initial with no stop.
    ("Ericsson, K.A., & Krampe, R.T. (1993). The role of practice in performance. Psychol Rev "
     "100:363\u2013406", ("The role of practice in performance", "Ericsson", 1993)),
    ("Baker, M (2016) 1,500 scientists lift the lid. Nature 533:452-454.",
     ("1,500 scientists lift the lid", "Baker", 2016)),
    # BMC's: a colon after the authors.
    ("Story M, Kaphingst K, French S: The role of schools. Future Child 2006, 16:109-142.",
     ("The role of schools", "Story", 2006)),
    ("Simen-Kapeu A, Veugelers P: Should things be gender-focused? BMC Publ Health 2010, 10:340.",
     ("Should things be gender-focused?", "Simen-Kapeu", 2010)),
    ("Beighle A, Le Masurier G, et al: Children\u2019s activity during recess. J Sch Health 2006, "
     "76:516-520.", ("Children\u2019s activity during recess", "Beighle", 2006)),
    ("Cradock A: Youth destinations: a study of things. J Adolesc Health 2009, 45:S91-S98.",
     ("Youth destinations: a study of things", "Cradock", 2009)),
    ("Roe A, Lee B et al.: Reading of the records. BMC Bioinformatics 2009, 10(Suppl 1):S5.",
     ("Reading of the records", "Roe", 2009)),
    # Already an article by its issue, its title its journal's text till now.
    ("Colley R, Garriguet D: Activity of children from the 2007 to 2009 Survey. Health Rep 2011, "
     "22(1):15-23.", ("Activity of children from the 2007 to 2009 Survey", "Colley", 2011)),
    ("Kavanagh A, Bentley R: Walking: a gender issue? Aust J Soc Issues 2008, 43(1):45-64.",
     ("Walking: a gender issue?", "Kavanagh", 2008)),
    # A year with no brackets before the title (`_with_bare_year`).
    ("Barbui C. 2016. Sharing all types of data. BMC Medicine 14:63",
     ("Sharing all types of data", "Barbui", 2016)),
    ('Cawley, Gavin C., and Nicola LC Talbot. 2010. "On over-fitting in things." The Journal of '
     'Learning 11: 2079-2107.', ("On over-fitting in things", "Cawley", 2010)),
    ('Stone, Mervyn.1974. "Cross-validatory choice." Journal of Records: Series B '
     '(Methodological) 36.2: 111-133.', ("Cross-validatory choice", "Stone", 1974)),
    ('Asendorpf, Jens B., and Roos Hutteman. 2014. "Reducing bias." Journal of Development 38, '
     'no. 5 : 453-460.', ("Reducing bias", "Asendorpf", 2014)),
    ("Chawla, N. V., K. W. Bowyer and W. P. Kegelmeyer. 2002. \u201cSMOTE: Over-Sampling.\u201d "
     "Journal of Records 16:321-357.", ("SMOTE: Over-Sampling", "Chawla", 2002)),
])  # fmt: skip
def test_an_article_that_ends_with_its_volume_a_colon_and_its_pages_is_read(
    text: str, read: tuple[str, str, int],
) -> None:
    """The three shapes of `auditing.volume_colon` (Basile, 2026-12-01)."""
    assert by_title.sort(text).kind == by_title.ARTICLE
    said = by_title.cited(text)
    assert (said.title, said.family, said.year) == read


@pytest.mark.parametrize("text", [
    # No people, or not all read: a body, a group, a state's initials, a body's own, a suffix,
    # no author, names in full, given names first, and spaces lost in a PDF.
    "United States Renal Data System (1999) Excerpts of the report. Am J Kidney Dis 34: S1-176.",
    "Diabetes UK (2003) Report on things. Diabet Med 20:12-19.",
    "World Health Organization WHO (2003) Report on things. Lancet 20:12-19.",
    "Roe A, Example Consortium, Lee B (2003) Bonds of things. Nature 489:57-74.",
    "King ML Jr, Lee B (2003) Bonds of things. Nature 489:57-74.",
    "Bonds of things (2003) A review of things. Nature 489:57-74.",
    "Kranz, Dieter & Roe, Bernd (2005). Blended Learning und mehr. Zeitschrift 10: 1.",
    "J. Roe, K. Lee (2005) Bonds of things. Nature 10:1-9.",
    "RoeJ,LeeK(2005)Bonds of things. Nature 10:1-9.",
    "Roe J, Lee K (2005) Bonds of things. Nature10:1-9",
    "Committee on Health: The built environment and things. Pediatrics 2009, 123:1591-1598.",
    "Example Agency: The built environment and things. Pediatrics 2009, 123:1591-1598.",
    "Vitamin D: Records of things in care. Lancet 2009, 373:12-19.",
    "Roe A: a review of things in care. Lancet 2009, 373:12-19.",
    "Open Science Collaboration. 2015. Psychology of things. Science 349:aac4716.",
    "Roe v. Wade (1973) Opinion of the court. U.S. Reports 410:113-178.",
    "SMITH J, LEE K (2003) Bonds of things. Nature 489:57-74.",
    "Roe ABCD, Lee K (2003) Bonds of things. Nature 489:57-74.",
    "Roe A,Lee K (2003) Bonds of things. Nature 489:57-74.",
    # A title with no word in small letters, after its last comma too, and one in marks.
    "Roe A, Lee K (2003) Protein Structure Modeling. Nature 489:57-74.",
    "Roe A, Lee K: Youth in things of Ontario, Canada. Nature 2003, 489:57-74.",
    "Roe A, Lee K (2003) 'Bonds of things'. Nature 489:57-74.",
    "Roe A, Lee K (2003) Bonds of things [abstract]. Nature 489:57-74.",
    # No title, and no journal.
    "Temerov F, Pham K (2020) ACS Appl. Mater. Interfaces 12:41200-41210",
    "Temerov F, Pham K (2020) Journal of things 12:41200-41210",
    "F. Temerov, K. Pham (2020) ACS Appl. Mater. Interfaces 12:41200-41210",
    "Story M, French S: Future Child 2006, 16:109-142.",
    "Story M, French S: J. Am. Chem. Soc. 2006, 16:109-142.",
    "Roe A, Lee B (2003) Determination of masses, Phys. Rev. Lett. 12:345.",
    "Roe A, Lee B (2003) Bonds of things. 12:345-346.",
    # Round 1 of #923: initials apart, a suffix before them, and what the reading of
    # an entry sorted by another mark does not read so.
    "Smith J A, Lee B C (2003) Bonds of things. Nature 489:57-74.",
    "Smith J A, Lee B C: Records of things in care. Nature 2006, 16:109-142.",
    "King Jr ML, Lee B (2003) Bonds of things. Nature 489:57-74.",
    "Statistics NZ (2003) Report on things. Lancet 20:12-19.",
    "Roe \u00c9, Lee B (2003) Bonds of things. Nature 489:57-74.",
    "d\u2019Angelo M, Lee B (2003) Bonds of things. Nature 489:57-74.",
    # A stop inside the title, with a journal after a comma, and no stop before a journal's own.
    "Roe A, Lee B (2003) Growth of resistant E. coli in hospital, J Clin Microbiol 41:12-19.",
    "Roe A, Lee B: Growth of resistant E. coli in hospital, J Clin Microbiol 2003, 41:12-19.",
    "Roe A. 2003. Growth of resistant E. coli in hospital, J Clin Microbiol 41:12-19.",
    "Roe A (2003) The life of John A. Smith of care, J Hist Med 41:12-19.",
    "Roe A (2003) Records of care. A review of things in hospital, J Clin Microbiol 41:12-19.",
    "Roe A (2003) Records of care. A review of things, J. Clin. Microbiol. 41:12-19.",
    "Roe A, Lee B (2003) Bonds of things Proc. Natl Acad. Sci. USA 100:57-74.",
    "Roe A (2003) Bonds of things in cells J. Neurosci. 23:345-350.",
    "Roe A: Bonds of things in cells J. Neurosci. 2003, 23:345-350.",
    "Roe A. 2003. Bonds of things in cells J. Neurosci. 23:345-350.",
    "Roe A (2003) Bonds of things in the UK. J. Phys. Chem. B 23:345-350.",
    "Roe A (2003) Growth of E. coli in the gut. Gut 23:345-350.",
    "Roe A (2003) Records of vitamin D. Lancet 23:345-350.",
    "Roe A (2003) Bonds of things in cells Neurosci. Lett 23:345-350.",
    "Roe A (2003) Records of things in HIV. Lancet 23:345-350.",
    # A standard and its year, more parts of a book, and more of a verse, a ratio and a law.
    "Cianfrani CA, West JE (2009) The standard explained. ISO 9001:2008.",
    "Roe A (2003) The standard explained. Example Standard 12:1999.",
    "Roe A (2003) Bonds of things. Records of care, Book 2:45-67.",
    "Roe A (2003) Bonds of things. Records of care, Band 2:45-67.",
    "Roe A (2003) Bonds of things. Records of care, Annex 2:45-67.",
    "Roe A (2003) Sermons on things. 1 Cor 13:4-7.",
    "Roe A (2003) Sermons on things. Matt 5:3-10.",
    "Roe A (2003) Are sermons things? A review of things. 1 Cor 13:4-7.",
    'Roe A. 2003. "Sermons on things." 1 Cor 13:4-7.',
    "Roe A (2003) Trials of unequal arms. Randomisation 2:1.",
    "Roe A (2003) Notice of things. Fed Regist 68:12-19.",
    # Round 2 of #923: stops after small letters, a body before a bare year, laws and verses.
    "Roe A, Lee B (2003) A gene of Synechocystis sp. PCC 6803 in the dark. J Bacteriol 180:12.",
    "Roe A, Lee B: A new gene of rice cv. Nipponbare in the dark. Plant Cell 2003, 15:12-19.",
    "Roe A (2003) A gene of Salmonella enterica subsp. Arizonae in the dark. Gut 15:12-19.",
    "Roe A (1964) Records of things in cells, Acta physiol. Scand. 62:12-19.",
    "Roe A (1964) Records of things in cells, Acta med. Scand. 62:12-19.",
    "Roe A (2003) Growth of Bacillus sp. nov. in the gut. Gut 23:345-350.",
    "Roe A (2003) Records of things... in care. Lancet 12:3-9.",
    "Roe A (2003) Records of things. journal of care 12:3-9.",
    # The scoped check of #923: one stop between a title and a journal with none.
    "Roe A (2003) A gene of Salmonella enterica ser. Typhimurium in the gut. Gut 15:12-19.",
    "Roe A (2003) A gene of Pichia pastoris (syn. Komagataella phaffii) in culture. Yeast 12:3-9.",
    "Roe A (1964) Records of things in cells, Acta orthop. Scand. 62:12-19.",
    "Roe A (1964) Records of things in cells, Acta paediat. Scand. 62:12-19.",
    "Roe A (1964) Records of things in cells, Acta orthop. Scand 62:12-19.",
    "Roe A (2000) IHG-2, a gene, is a gremlin. Regulation by glucose. J Biol Chem 275:9901.",
    "Roe A (2003) Is it fog? A review. Of things. Lancet 12:3-9.",
    # The second scoped check of #923: no comma in a journal, a book between a main title and it,
    # and the same of a title in marks.
    "Roe A, Lee B (2017) Records of care: an analysis. Resources, Conservation and Recycling 12:3.",
    "Roe A (2003) A gene of Synechocystis sp. PCC 6803, DNA Res 3:109-136.",
    "Roe A (2003) A gene of Salmonella enterica ser. Typhimurium, J Bacteriol 180:12-19.",
    "Roe A, Lee B: A new gene of rice cv. Nipponbare, Plant Cell 2003, 15:12-19.",
    "Roe A (2003) A new gene of rice cv. Nipponbare; Plant Cell 15:12-19.",
    "Roe A (2003) Are bonds things? Handbook of Records. Academic 12:345-346.",
    "Roe A (2003) Are bonds things? A review of care. In Records of care 12:345-346.",
    "Roe A (2003) Are bonds things? Bonds, in Records of care. Academic 12:345-346.",
    "Roe A (2003) Are bonds things? In the Records of care. Academic 12:345-346.",
    "Roe A (2003) Are bonds things? In \u00c9tudes of care. Academic 12:345-346.",
    "Roe A (2003) Are bonds things? Bonds, in: records of care. Academic 12:345-346.",
    # A stop that ends no part, before "In" (round 7 of #923).
    "Roe A (2003) Are bonds things? Lee B, ed. In Records of care. Academic 12:345-346.",
    "Roe A (2003) Are things cheaper? Costs in the U.S. In Records of care. Academic 12:345-346.",
    "Roe A: Are bonds things? Lee B, ed. In Records of care. Academic 2003, 12:345-346.",
    "Roe A (2003) Bonds of things. Academic, London 3:45.",
    "Roe A (2003) Bonds of things. In records of care 12:345-346.",
    "Roe A (2003) Are bonds things? In Records of care. Academic 12:345-346.",
    "Roe A: Are bonds things? Handbook of Records. Academic 2003, 12:345-346.",
    "Roe A (2003) Bonds of things. Lee B, Kim C, in Records of Care 12:345-346.",
    'Roe A. 2003. "Bonds of things." Lee B, ed. In Records of care 12:345-346.',
    'Roe A. 2003. "Bonds of things." In Records of care 12:345-346.',
    'Roe A. 2016. "Comment on the law." O.J. L 119:1-88.',
    'Roe A. 2003. "Comment on the law." C.F.R. 21:312.',
    "Roe A (2003) Is it fog? Is it rain? A review of things. Lancet 12:3-9.",
    "Roe A: Bonds of things. Biophys. J. 2003, 12:3-9.",
    "Statistics NZ, Roe A. 2003. Report on things. Lancet 20:12-19.",
    "Roe A (2003) Sermons on things. Song of Solomon 2:4-7.",
    "Roe A (2003) Sermons on things. 1 Macc 2:1-9.",
    "Roe A (2003) Sermons on things. II Cor 13:4-7.",
    "Roe A (2003) Comment on the law. USC 42:312.",
    "Roe A (2016) Comment on the law. O.J. L 119:1-88.",
    "Roe A (2003) Comment on the law. C.F.R. 21:312.",
    "Roe A (2003) Bonds of things. (Nature) 12:3-9.",
    "Statistics NZ. 2003. Report on things. Lancet 20:12-19.",
    "Hepatitis C. 2003. Report on things. Lancet 20:12-19.",
    "Roe A (1984) Records of things in schools. Diss Abstr Int 45:1234-1235.",
    "Roe A (2016) Comment on the law. OJ L 119:1-88.",
    "Roe A (2003) Comment on the law. CFR 21:312.",
    "Roe A (2003) Sermons on things. Song of Songs 2:4-7.",
    "Roe A (2003) Sermons on things. Sirach 3:1-9.",
    "Roe A (2003) Sermons on things. St. Matt 5:3-10.",
    # A chapter, a meeting, a book's part, a law, a newspaper's, and a patent.
    "Roe A, Lee B (2003) Bonds of things. In Records of care 12:345-346.",
    "Roe A, Lee B (2003) Bonds of things. Handbook of Records 12:345-346.",
    "Roe A, Lee B (2003) Bonds of things. Proc 5th Int Conference on Records 12:345-346.",
    "Roe A, Lee B (2003) Bonds of things. Symposium on Records 12:345-346.",
    "Roe A, Lee B: Bonds of things. In Handbook of Records 2003, 12:345-346.",
    "Roe A (2003) Bonds of things. Records, Chapter 12:345-346.",
    "Roe A (2003) Bonds of things. Records, Part 2:45-67.",
    "Roe A (2003) Comment on the law. Example Code, Title 42:1983.",
    "Roe A (2003) Comment on the law. Regulation 12:34.",
    "Roe A (2003) Bonds of things. US Patent 4:567.",
    # A verse, a ratio, a score and a time of day.
    "Roe A (2003) Sermons on things. Exodus 20:1-17.",
    "Roe A (2003) Sermons on things. St. Matthew 5:3-10.",
    "Roe A (2003) Sermons on things. Quran 2:255.",
    "Roe A, Lee K (2003) A mouse with things. Genesis 38:45-53.",
    "Roe A (2003) Mixes of things. Sand and gravel at 3:1.",
    "Roe A (2003) Mixes of things. Sand in a ratio of 3:1.",
    "Roe A (2003) Mixes of things. Sand and gravel, dilution 1:200.",
    "Roe A (2003) A game of things. Example United v Example City 3:1.",
    "Roe A (2003) A day of things. Example Times, March 12:30.",
    # A volume that is a year.
    "Roe A, Lee B (2014) Bonds of things. Int J Integr Care 2014:e1.",
    "Roe A, Lee B (2003) Letters from war. Example City 1914:12-18.",
    "Roe A, Lee B (2008) Bonds of things. Biochim Biophys Acta 1802:3-10.",
    "Roe A, Lee B: Bonds of things. Cochrane Database 2009, 2009:CD001.",
    # Another end: something after the pages, no year, the year last or after the journal.
    "Roe A, Lee B (2003) Bonds of things. Nature 489:57-74, Lee et al., 2007.",
    "Roe A, Lee B: Bonds of things. Nature 2003, 489:57-74, Lee et al., 2007.",
    "Roe A, Lee B. Bonds of things. Nature 489:57-74.",
    "John Wakeley and John Hey. Estimating things. Genetics, 145:847\u2013855, 1997.",
    "Roe A, Lee B. Bonds of things. J. Pediatr. 2004, 145: S12-S18.",
    "Roe A, Lee B: Bonds of things. Nature 489:57-74.",
])  # fmt: skip
def test_an_entry_with_a_colon_before_its_pages_is_sorted_as_before(text: str) -> None:
    assert by_title.sort(text).kind == by_title.OTHER


@pytest.mark.parametrize(("text", "kind"), [
    # What main sorts by another mark is sorted so still.
    ("Roe A, Lee B (2003) Bonds of things. Federal Register 68: 12-19.", by_title.LEGAL),
    ("Roe A, Lee B (2003) Bonds of things. Example Press 68: 12-19.", by_title.BOOK),
    ("Roe A (2003) Bonds of things. In: Lee B (ed) Records 12:345-346.", by_title.CHAPTER),
    ("Roe A, Lee B (2003) Bonds of things. In Proceedings of the 5th Workshop on Records "
     "12:345-346.", by_title.CONFERENCE),
    ("Roe A, Lee B: Bonds of things. In Proceedings of the 5th Workshop on Records. 2003, "
     "12:345-346.", by_title.OTHER),
    ("Roe A (2003) Bonds of things. Records 12:345-346. https://example.org/a", by_title.WEB),
    ("Roe A (2003) Bonds of things. Records [Internet] 12:345-346.", by_title.WEB),
    ("Roe A, Lee B (2003) Bonds of things. Nature 12(3):345-346.", by_title.ARTICLE),
])  # fmt: skip
def test_another_mark_comes_before_a_colon_and_pages(text: str, kind: str) -> None:
    assert by_title.sort(text).kind == kind


@pytest.mark.parametrize("text", [
    # A colon after no people, or before another end: read as before.
    "Roe A, Example Group: Bonds of things. Nature 2011, 22(1):15-23.",
    "Roe A, Lee B: Bonds of things. Nature 2011;22(1):15-23.",
    "Roe A, Lee B: a review of things. Nature 2011, 22(1):15-23.",
    "Vitamin D: Records of things. Nature 2011, 22(1):15-23.",
    "Diabetes UK: Records of things. Nature 2011, 22(1):15-23.",
    "Smith J A, Lee B C: Records of things in care. Nature 2011, 22(1):15-23.",
    "Roe A, Lee B: Growth of E. coli in hospital, J Clin Microbiol 2011, 22(1):15-23.",
    "Roe A, Lee B: Nature 2011, 22(1):15-23.",
    "Roe A, Lee B: J. Am. Chem. Soc. 2011, 22(1):15-23.",
    "Roe A, Lee B: In Records of things. Nature 2011, 22(1):15-23.",
    "Roe A, Lee B: Bonds of things. In Records of care 2011, 22(1):15-23.",
    "Roe A, Lee B: 'Bonds. A review of things', J. Records 2011, 22(1):15-23.",
    "Roe A, Lee B: Bonds of things [conference paper]. Nature 2011, 22(1):15-23.",
])  # fmt: skip
def test_a_colon_after_no_people_is_read_as_before(text: str) -> None:
    assert by_title._styled(text) is None
    assert by_title.cited(text) == by_title._cited_by_parts(text)


@pytest.mark.parametrize(("text", "read"), [
    # The year in brackets right before a volume, a colon and pages, as Frontiers prints it.
    ("Xiao Y, Shao Y, Yu X, Zhou G. The epidemic status of lung cancer in a city. Front Med "
     "(2012) 6:388-94.", ("The epidemic status of lung cancer in a city", "Xiao", 2012)),
    ("Brook RD. Cardiovascular effects of air pollution. Clin Sci. (2008) 115:175-87.",
     ("Cardiovascular effects of air pollution", "Brook", 2008)),
    ("Zhou Y, Ge F, et al. Unique profile of driver gene mutations. Front Oncol (2021) "
     "11:644895. doi: 10.3389/fonc.2021.644895",
     ("Unique profile of driver gene mutations", "Zhou", 2021)),
    ("Fathi AT, Li S, et al. A phase I study of things. Blood (2020) 136 (Supplement 1):4-5.",
     ("A phase I study of things", "Fathi", 2020)),
    ("Deshpande GC, Cai W. Use of lipids in neonates. JPEN J Parenter Enteral Nutr. (2020) 44 "
     "Suppl 1:S45-54.", ("Use of lipids in neonates", "Deshpande", 2020)),
    ("Roe A, Lee B. Bonds of things. Am J Trop Med Hyg (1996) 55:121-6.",
     ("Bonds of things", "Roe", 1996)),
    # A year, a volume and pages with letters or an article's long number, as MDPI prints it.
    ("Rai, S.K.; Fung, T.T.; Choi, H.K. The diet and the risk of gout in men: Prospective "
     "cohort study. BMJ 2017, 357, j1794. [CrossRef] [PubMed]",
     ("The diet and the risk of gout in men: Prospective cohort study", "Rai", 2017)),
    ("Paganetti, H. Range uncertainties in proton therapy. Phys. Med. Biol. 2012, 57, "
     "R99-R117. [CrossRef]", ("Range uncertainties in proton therapy", "Paganetti", 2012)),
    ("Briefel, R.R.; Alaimo, K. Dietary methods research in the survey. Am. J. Clin. Nutr. "
     "1997, 65, 1203S-1209S.", ("Dietary methods research in the survey", "Briefel", 1997)),
    ("Zhang, Z.; Cui, D. Access to disentangled polyethylene. Angew. Chem. Int. Ed. 2023, 62, "
     "e202215582.", ("Access to disentangled polyethylene", "Zhang", 2023)),
    ("Cai, R.; Shi, G. Mechanical properties of mortar. J. Mater. Civ. Eng. 2025, 37, "
     "04024451.", ("Mechanical properties of mortar", "Cai", 2025)),
])  # fmt: skip
def test_an_article_with_a_year_right_by_its_volume_is_read(
    text: str, read: tuple[str, str, int],
) -> None:
    """A year in brackets before a volume, a colon and pages, and a year, a volume and lettered
    pages (Basile, 2026-12-02)."""
    assert by_title.sort(text).kind == by_title.ARTICLE
    said = by_title.cited(text)
    assert (said.title, said.family, said.year) == read


@pytest.mark.parametrize("text", [
    # A ratio, a time of day and numbers of a title after a year: no pages.
    "Roe A (2019) 2:1 mixtures of sand and gravel in roads. Example House.",
    "Roe A. Bonds of things. Broadcast of the first of May (2019) 11:30 to midnight.",
    "Roe A. Records of care in 2019, 12, R14 and others at home. Example House.",
    # A decimal point ends no pages, and a semicolon none (round 1 of #938).
    "Roe A. Records of care in 2019, 12, S3.5 units of homes. Example House.",
    "Roe A. Bonds of things. Broadcast (2019) 11:30.5 hours.",
    "Roe A (2019) 2:1; ratios of sand in roads. Example House.",
])  # fmt: skip
def test_an_entry_with_such_numbers_and_no_such_article_is_sorted_as_before(text: str) -> None:
    assert by_title.sort(text).kind == by_title.OTHER


@pytest.mark.parametrize(("text", "kind"), [
    # A chapter's mark comes before every article's, and an article by a year right before its
    # volume gives its address too, as by a semicolon.
    ("Roe A. Bonds of things. In: Lee B (ed) Records of care (2003) 12:345-346.",
     by_title.CHAPTER),
    ("Roe A. Bonds of things. Records (2003) 12:345-346. https://example.org/a",
     by_title.ARTICLE),
])  # fmt: skip
def test_another_mark_stands_beside_a_year_right_by_a_volume(text: str, kind: str) -> None:
    assert by_title.sort(text).kind == kind


@pytest.mark.parametrize(("text", "kind"), [
    # A DOI's link is no web address (Basile, 2026-12-02): the entry is sorted by its other
    # marks, and by none where it has none.
    ("Roe A, Lee B (2003) Bonds of things. Nature 489:57-74. https://doi.org/10.1000/a1",
     by_title.ARTICLE),
    ("Roe A, Lee B (2003) Bonds of things. Nature 489, 57-74, https://doi.org/10.1000/a1.",
     by_title.ARTICLE),
    ("Roe, A. & Lee, B. Bonds of things. Nature 489, 57-74 (2003). "
     "[https://doi.org/10.1000/a1]", by_title.ARTICLE),
    ("Roe, A. & Lee, B. Bonds of things. Nature 489, 57-74 (2003). "
     "http://dx.doi.org/10.1000/a1", by_title.ARTICLE),
    ("Roe A. Bonds of things. Example Press 2003. https://doi.org/10.1000/a1", by_title.BOOK),
    ("Roe A. Bonds of things. Example House 2003. https://doi.org/10.1000/a1", by_title.OTHER),
    ("Roe, A. & Lee, B. Bonds of things. Nature 489, 57-74, https://doi.org/10.1000/a1 "
     "(2003).", by_title.ARTICLE),
    # What main sorted as a book is one still: an article's early mark is read with the link
    # in its place, so a year and pages before it are no volume and pages; without the link
    # they are, as on main (Basile, 2026-12-03, round 3 of #940).
    ("Roe A. Bonds of things. Big book. Springer US, Boston, MA, 2005, pp. 55-80, "
     "https://doi.org/10.1000/a.", by_title.BOOK),
    ("Roe A. Bonds of things. Big book. Springer US, Boston, MA, 2005, pp. 55-80.",
     by_title.ARTICLE),
    ("Roe A. Bonds of things. Nature. 2005;12:55-80, https://doi.org/10.1000/a.",
     by_title.ARTICLE),
    # A link a space cut leaves its end behind, and the entry is not sorted.
    ("Roe, A. & Lee, B. Bonds of things. Nature 489, 57-74 (2003). https://doi.org/10. "
     "1038/a1", by_title.OTHER),
    ("Roe, A. & Lee, B. Bonds of things. Nature 489, 57-74 (2003). https://doi.org/10.1038/ "
     "s41586", by_title.OTHER),
    ("Roe, A. & Lee, B. Bonds of things. Nature 489, 57-74, https://doi.org/10. 1038/a1 "
     "(2003).", by_title.OTHER),
    ("https://doi.org/10.1000/a1", by_title.OTHER),
    # Elsevier's reader takes the link with one cut after its DOI's prefix, and no other.
    ("A. Roe, Bonds of things, Nat. Med. 12 (2003) 57-74, https://doi.org/10.1000/ a1.",
     by_title.ARTICLE),
    ("A. Roe, Bonds of things, Nat. Med. 12 (2003) 57-74, https://doi.org/10. 1000/a1.",
     by_title.OTHER),
    # Another address, beside the link too, and a date of access make a page.
    ("Roe A. Bonds of things. Example House 2003. https://example.org/doi.org/a", by_title.WEB),
    ("Roe A. Bonds of things. Example House 2003. https://doi.org/10.1000/a1 "
     "https://example.org/a", by_title.WEB),
    ("Roe A. Bonds of things. Example House 2003. https://doi.org/10.1000/a1 (accessed 2 May "
     "2004).", by_title.WEB),
])  # fmt: skip
def test_a_doi_s_link_is_no_web_address(text: str, kind: str) -> None:
    assert by_title.sort(text).kind == kind


@pytest.mark.parametrize(("text", "read"), [
    # A stop after the journal, the year before the volume, and a DOI after the pages or not.
    ("Bennell KL, Hunter DJ, Paterson KL: Platelet-rich plasma for the management of hip and "
     "knee osteoarthritis. Curr Rheumatol Rep. 2017, 19:24. 10.1007/s11926-017-0652-x",
     ("Platelet-rich plasma for the management of hip and knee osteoarthritis", "Bennell", 2017)),
    ("Giannini S, Cielo A, Falisi G: Comparison between PRP, PRGF and PRF: lights and shadows "
     "in three protocols. Eur Rev Med Pharmacol Sci. 2015, 19:927-30.",
     ("Comparison between PRP, PRGF and PRF: lights and shadows in three protocols", "Giannini",
      2015)),
    ("Filardo G, Kon E, Pereira Ruiz MT, et al.: Platelet-rich plasma injections for "
     "cartilage degeneration. Knee Surg Sports Traumatol Arthrosc. 2012, 20:2082-91. "
     "10.1007/s00167-011-1837-x",
     ("Platelet-rich plasma injections for cartilage degeneration", "Filardo", 2012)),
    # A space before the title's stop, and a DOI a line's end cut in two.
    ("Andia I, Maffulli N: Platelet-rich plasma for managing pain in osteoarthritis . Nat Rev "
     "Rheumatol. 2013, 9:721-30. 10.1038/nrrheum.2013.141",
     ("Platelet-rich plasma for managing pain in osteoarthritis", "Andia", 2013)),
    ("Pradhan S, Asthana AK: Recurrence of carcinoma in a scar: a case report. Int J Gynecol "
     "Cancer. 2006, 16:900-4. 10.1111/j.1525- 1438.2006.00215.x",
     ("Recurrence of carcinoma in a scar: a case report", "Pradhan", 2006)),
    ("Mariani E, Canella V, et al.: Plasma injections do not modulate cytokines in the knee. "
     "PLoS One. 2016, 11:e0156137. 10.1371/journal.pone.0156137",
     ("Plasma injections do not modulate cytokines in the knee", "Mariani", 2016)),
])  # fmt: skip
def test_an_article_with_a_stop_after_its_journal_is_read(
    text: str, read: tuple[str, str, int],
) -> None:
    """Cureus's style: BMC's with a stop after the journal and a DOI after the pages (Basile,
    2026-12-02)."""
    assert by_title.sort(text).kind == by_title.ARTICLE
    said = by_title.cited(text)
    assert (said.title, said.family, said.year) == read


@pytest.mark.parametrize("text", [
    # A journal with stops, something else after the pages, a group, a body, no title, a
    # volume that reads as a year, an article's number of more than nine digits, a part of the
    # title after a stop, a "?" and a stop, and a stop with no year after it.
    "Roe A, Lee B: Bonds of things. Biophys. J. 2003, 12:57-74. 10.1000/a1",
    "Roe A, Lee B: Bonds of things. Nature. 2003, 489:57-74. Epub 2003",
    "Roe A, Lee B: Bonds of things. Nature. 2003, 489:57-74. 10.1000/a1 and two more words",
    "Roe A, Lee B: Bonds of things. Nature. 2003, 489:57-74. 10.1000/a1 PMID:12345678",
    "Roe A: Bonds of things. Stat Med. 1998, 17:857-72. 10.1002/(SICI)1097- "
    "0258(19980430)17:8<857::AID-SIM777>3.0.CO;2-E",
    "Roe A, Example Consortium: Bonds of things. Nature. 2003, 489:57-74. 10.1000/a1",
    "Example Agency: Bonds of things. Nature. 2003, 489:57-74. 10.1000/a1",
    "Roe A, Lee B: Nature. 2003, 489:57-74. 10.1000/a1",
    "Zhou Y, Wang JH: Efficacy of things for tendons. Biomed Res Int. 2016, 2016:9103792.",
    "Lin KY, Chen P: Effects of things on tenocytes. Orthop J Sports Med. 2022, "
    "10:23259671221084706. 10.1177/23259671221084706",
    "Nguyen GK: Lymphoma of the bile ducts. Report of a case. Cancer. 1982, 50:2218-2222.",
    "de Perrot M, Morel P: Mesenteric cysts. Toward less confusion?. Dig Surg. 2000, 17:323-328.",
    "Roe A, Lee B: Bonds of things. Nature. 489:57-74.",
])  # fmt: skip
def test_an_entry_with_a_stop_after_its_journal_and_no_such_article_is_sorted_as_before(
    text: str,
) -> None:
    assert by_title.sort(text).kind == by_title.OTHER
    assert by_title.cited(text) == by_title._cited_by_parts(text)


@pytest.mark.parametrize(("text", "read"), [
    # Elsevier's numbered style: given names' initials first, the title between commas, the
    # journal, a volume, the year in brackets and the pages.
    ("D. Stanley, L.J. Mason, K.E. Mackin, et al., Translocation and dissemination of "
     "commensal bacteria in post-stroke infection, Nat. Med. 22 (2016) 1277\u20131284.",
     ("Translocation and dissemination of commensal bacteria in post-stroke infection",
      "Stanley", 2016)),
    ("K. Deininger, G. Feder, Land registration, governance, and development: evidence and "
     "implications for policy, World Bank Res. Obs. 24 (2) (2009) 233-266, "
     "https://doi.org/10.1093/wbro/lkp007.",
     ("Land registration, governance, and development: evidence and implications for policy",
      "Deininger", 2009)),
    ("H. Wang, M. Yu, M. Ochani, et al., Nicotinic acetylcholine receptor alpha7 subunit is a "
     "regulator of inflammation, Nature 421 (2003) 384-388.",
     ("Nicotinic acetylcholine receptor alpha7 subunit is a regulator of inflammation", "Wang",
      2003)),
    ("J. Fu, Factors affecting bleeding in stroke patients, Medicine (Baltim.) 98 (2019) "
     "e16312.", ("Factors affecting bleeding in stroke patients", "Fu", 2019)),
    ("J.-P. Platteau, The evolutionary theory of land rights: a critical assessment, Dev. "
     "Change 27 (1996) 29-86, https://doi.org/ 10.1111/j.1467-7660.1996.tb00578.x.",
     ("The evolutionary theory of land rights: a critical assessment", "Platteau", 1996)),
    ("M. van Noordwijk, B. Leimona, Principles for fairness in services: payments, "
     "compensation, or co-investment? Ecol. Soc. 15 (2010) 17, https://doi. "
     "org/10.5751/ES-03664-150417.",
     ("Principles for fairness in services: payments, compensation, or co-investment?",
      "van Noordwijk", 2010)),
    # A question inside the title: its main title first, as in every style.
    ("S.M. Noar, C.N. Benac, Does tailoring matter? Meta-analytic review of print "
     "interventions, Psychol. Bull. 133 (2007) 673-693.",
     ("Does tailoring matter?", "Noar", 2007)),
    ("R.L. Kane, P.E. Johnson, A structured review of the effect of incentives on behavior, "
     "Am. J. Prev. Med. 27 (2004) 327-352, https:// doi.org/10.1016/j.amepre.2004.07.002.",
     ("A structured review of the effect of incentives on behavior", "Kane", 2004)),
    # A stop inside the title ends no title (round 2 of #941).
    ("X. Li, Y. Wang, Antibiotic resistance of E. coli isolates from poultry, Food Control 12 "
     "(2003) 57-74.", ("Antibiotic resistance of E. coli isolates from poultry", "Li", 2003)),
    # A stop inside the title: the title as printed is the one read (Basile, 2026-12-03, round
    # 4 of #941, "Whole title first").
    ("A. Roe, B. Lee, Bonds of things in leaves. Plant, Cell & Environment 12 (2003) 57-74.",
     ("Bonds of things in leaves. Plant", "Roe", 2003)),
    ("A. Roe, Studies on the synthesis of things. Part II, Tetrahedron 12 (2003) 57-74.",
     ("Studies on the synthesis of things. Part II", "Roe", 2003)),
    ("X. Li, Prevalence of Salmonella enterica ser. Typhimurium, Food Control 12 (2003) 57-74.",
     ("Prevalence of Salmonella enterica ser. Typhimurium", "Li", 2003)),
    ("A. Roe, Bonds of things for S. Typhimurium, Nat. Med. 12 (2003) 57-74.",
     ("Bonds of things for S. Typhimurium", "Roe", 2003)),
    ("A. Roe, Bonds in Salmonella spp. Enteritidis, Nat. Med. 12 (2003) 57-74.",
     ("Bonds in Salmonella spp. Enteritidis", "Roe", 2003)),
    # A link cut after its DOI's prefix is left out whole.
    ("A. Roe, B. Lee, Bonds of things in leaves, Nat. Med. 12 (2003) 57-74, "
     "https://doi.org/10.1000/ a1.", ("Bonds of things in leaves", "Roe", 2003)),
])  # fmt: skip
def test_an_article_with_its_year_in_brackets_after_its_volume_is_read(
    text: str, read: tuple[str, str, int],
) -> None:
    """Elsevier's numbered style, a DOI's link after the pages or not, cut in two or not
    (Basile, 2026-12-02)."""
    assert by_title.sort(text).kind == by_title.ARTICLE
    said = by_title.cited(text)
    assert (said.title, said.family, said.year) == read


@pytest.mark.parametrize(("text", "titles"), [
    # Capitalised words between the title's last comma and the journal's: a place that ends
    # the title, or the journal's first word. Both titles are given.
    ("M.L. Eberhard, C.A. Cleveland, Guinea worm infection in a wild-caught frog, Chad, "
     "Emerg. Infect. Dis. 22 (2016) 1961-1962.",
     ("Guinea worm infection in a wild-caught frog, Chad",
      "Guinea worm infection in a wild-caught frog")),
    ("A. Roe, B. Lee, Bonds of things in leaves, Plant, Cell & Environment 12 (2003) 57-74.",
     ("Bonds of things in leaves, Plant", "Bonds of things in leaves")),
    # A stop where the comma would stand: the title as printed, then the one to the stop.
    ("A. Roe, B. Lee, Bonds of things in leaves. Plant, Cell & Environment 12 (2003) 57-74.",
     ("Bonds of things in leaves. Plant", "Bonds of things in leaves")),
    ("A. Megersa, B. Chemere, Impacts of things on farming in Arsi zone, Oromia region, "
     "Ethiopia, Arsi J. Sci. Innov. 5 (1) (2020) 92-115.",
     ("Impacts of things on farming in Arsi zone, Oromia region, Ethiopia",
      "Impacts of things on farming in Arsi zone, Oromia region")),
    # A question first, then each end.
    ("A. Roe, Do bonds hold? A review of things, Chad, Nat. Med. 12 (2003) 57-74.",
     ("Do bonds hold?", "Do bonds hold? A review of things, Chad",
      "Do bonds hold? A review of things")),
])  # fmt: skip
def test_a_title_that_may_end_at_two_commas_is_given_both_ways(
    text: str, titles: tuple[str, ...],
) -> None:
    """Basile, 2026-12-02: nothing is guessed; a work is taken by either title."""
    assert by_title.sort(text).kind == by_title.ARTICLE
    assert by_title.cited(text).titles == titles


def test_a_work_is_found_by_the_part_of_a_title_before_a_stop() -> None:
    """Round 4 of #941: the part before a stop is a second title, which a work found may bear,
    where the journal's name holds a comma; the title written and searched is the whole."""
    text = "A. Roe, B. Lee, Bonds of things in leaves. Plant, Cell & Environment 12 (2003) 57-74."
    said = by_title.cited(text)
    assert said.title == "Bonds of things in leaves. Plant"
    work = {"doi": "10.1/x", "title": "Bonds of things in leaves", "container": "Plant, Cell "
            "& Environment", "authors": [{"family": "Roe", "given": "A."}],
            "years": {"issued": 2003}}  # fmt: skip
    assert by_title.near_exact(said, work)
    assert by_title.matches(said, {"candidates": [work]}) == ("10.1/x",)
    assert not by_title.near_exact(said, {**work, "title": "Bonds of things"})
    # Only in a journal whose name opens with the words after the stop (round 5).
    for container in ("Planta", "Nature", "The Plant Cell", "", None):
        assert not by_title.near_exact(said, {**work, "container": container}), container


def test_another_part_of_a_series_is_not_the_work() -> None:
    """Round 5 of #941: "Part I" in the same journal, by the same author in the same year, is
    not the work of an entry whose title ends "Part II", nor is the article a corrigendum is
    of."""
    part = {"doi": "10.1/p1", "title": "Studies on the synthesis of things", "subtitle": "Part I",
            "authors": [{"family": "Roe", "given": "A."}], "years": {"issued": 2003},
            "container": "Tetrahedron"}  # fmt: skip
    said = by_title.cited(
        "A. Roe, Studies on the synthesis of things. Part II, Tetrahedron 12 (2003) 57-74.")
    assert by_title.matches(said, {"candidates": [part]}) == ()
    assert by_title.matches(said, {"candidates": [{**part, "subtitle": "Part II"}]}) == (
        "10.1/p1",)
    said = by_title.cited(
        "A. Roe, Bonds of things in mice. Corrigendum, Nat. Med. 12 (2003) 57-74.")
    first = {**part, "title": "Bonds of things in mice", "subtitle": None,
             "container": "Nature Medicine"}  # fmt: skip
    assert by_title.matches(said, {"candidates": [first]}) == ()


@pytest.mark.parametrize("text", [
    # A journal with a comma in its name and an abbreviation before it; a group and a name in
    # full after the people; a first part with no word in small letters; a title in capitals.
    "A. Roe, B. Lee, Bonds of things, Biochim. Biophys. Acta, Mol. Cell Res. 12 (2003) 57-74.",
    "A. Roe, B. Lee, Example Study Group, Bonds of things, Nat. Med. 12 (2003) 57-74.",
    "A. Roe, Maria Lee, Bonds of things, Nat. Med. 12 (2003) 57-74.",
    "J.M. Kerr, R. Jindal, Incentives, conditionality and collective action in services, Int. "
    "J. Commons 8 (2014) 595.",
    "A. Roe, The Rise And Fall Of Things, Nat. Med. 12 (2003) 57-74.",
    # No title; a journal in small letters, or with a digit; people not all read: a family
    # name of two words first, a particle in capitals, a name a PDF cut.
    "A. Roe, B. Lee, Nat. Med. 12 (2003) 57-74.",
    "A. Roe, B. Lee, Nature 12 (2003) 57-74.",
    "A. Roe, Bonds of things, Health policy and planning 12 (2003) 57-74.",
    "A. Roe, Bonds of things, F1000Research 12 (2003) 57.",
    "A. Roe, Bonds of things in leaves, Proc. Natl. Acad. Sci. U.S.A. 100 (2003) 57-74.",
    "U.N. Women, Bonds of things, Nat. Med. 12 (2003) 57-74.",
    "A. Roe, Bonds of things in leaves. Nature 12 (2003) 57-74.",
    "A. Roe, Acta of the small things, Nat. Med. 12 (2003) 57-74.",
    "K. Gyau Baffour Awuah, F. Nikoi Hammond, The cost of land in Ghana, Property Manag. 31 "
    "(5) (2013) 389-403.",
    "S. Lambert, D. Van de Walle, Mobility and inequality in an economy, J. Dev. Econ. 110 "
    "(2014) 327-344.",
    "J. B\u20ac orner, K. Baylis, The effectiveness of payments, World Dev. 96 (2017) 359-374.",
    # A book's part, a date, a handbook, a book's name after "in:", a body, something after
    # the pages, and a year with no brackets.
    "A. Roe, Bonds of things, Chapter 3 (2003) 57-74.",
    "A. Roe, Bonds of things, Example Times March 3 (2003) 57.",
    "A. Roe, Bonds of things, Handbook of Records 12 (2003) 57-74.",
    "A. Roe, Bonds of things, in: Records of Care, Example House 12 (2003) 57-74.",
    "Example Health Agency, Bonds of things, Nat. Med. 12 (2003) 57-74.",
    "A. Roe, Bonds of things, Nat. Med. 12 (2003) 57-74, and others.",
    "A. Roe, Bonds of things, Nature 12 2003 57-74.",
])  # fmt: skip
def test_an_entry_with_a_year_in_brackets_after_its_volume_and_no_such_article_is_sorted_as_before(
    text: str,
) -> None:
    assert by_title.sort(text).kind == by_title.OTHER
    assert by_title.cited(text) == by_title._cited_by_parts(text)


@pytest.mark.parametrize(("text", "kind"), [
    # What another mark sorts is sorted so still, and a link cut in two is no web address
    # where the entry is read.
    ("A. Roe, Bonds of things, Bundesgesetzblatt 12 (2003) 57-74.", by_title.LEGAL),
    ("A. Roe, Bonds of things, In: Records of Care 12 (2003) 57-74.", by_title.CHAPTER),
    ("A. Roe, Bonds of things, Nat. Med. 12 (2003) 57-74. https://example.org/a", by_title.WEB),
    # Round 1 of #941: an address after the DOI's link is no rest of a link cut in two.
    ("A. Roe, Bonds of things, Nat. Med. 12 (2003) 57-74, https://doi.org/10.1000/a1 "
     "https://example.org/a", by_title.WEB),
    ("A. Roe, Bonds of things, Nat. Med. 12 (2003) 57-74, https://doi. org/10.1000/a1.",
     by_title.ARTICLE),
    ("Roe A: Bonds of things. Nature. 2003, 489:57-74. https://example.org/a", by_title.WEB),
    ("Roe A: Bonds of things. In: Records of care. 2003, 12:57-74.", by_title.CHAPTER),
])  # fmt: skip
def test_another_mark_comes_before_the_two_styles(text: str, kind: str) -> None:
    assert by_title.sort(text).kind == kind


# ---------------------------------------------------------------------- the near match


def test_springer_s_flag_is_no_part_of_a_registered_title() -> None:
    """Round 2 of #650: `check`'s search by title reads "RETRACTED ARTICLE:" as the flag it
    is, as it reads "RETRACTED:" and "WITHDRAWN:"."""
    from manuscript_guard.gates.searched import main_title

    for flag in ("RETRACTED:", "RETRACTED ARTICLE:", "Withdrawn article:", "WITHDRAWN:"):
        assert main_title(f"{flag} Hepatic injury: a cohort") == "Hepatic injury"


BARRIERS = ("Børte K, Nesje K. Barriers to student active learning: a review. Teach High Educ. "
            "2023;28(3):597-615.")  # fmt: skip


def _work(**changed) -> dict:
    work = {"doi": "10.1/x", "title": "BARRIERS TO STUDENT ACTIVE LEARNING", "subtitle": "A review",
            "authors": [{"family": "Borte", "given": "Kari"}], "years": {"issued": 2023}}
    return {**work, **changed}


@pytest.mark.parametrize(("text", "changed", "taken"), [
    (BARRIERS, {}, True),
    (BARRIERS, {"years": {"print": 2022, "online": 2023}}, True),
    (BARRIERS, {"years": {"issued": 2021}}, False),
    (BARRIERS, {"authors": [{"family": "Nesje"}, {"family": "Børte"}]}, False),
    (BARRIERS, {"authors": [{"group": "Example Group"}]}, False),
    (BARRIERS, {"authors": []}, False),
    (BARRIERS, {"subtitle": "A systematic review"}, False),
    (BARRIERS, {"title": "Barriers to active learning", "subtitle": "A review"}, False),
    # The flag a registry puts before a retracted work's title is no part of it.
    (BARRIERS, {"title": "RETRACTED: Barriers to student active learning"}, True),
    # And Springer's, "RETRACTED ARTICLE:" (round 2 of #650).
    (BARRIERS, {"title": "RETRACTED ARTICLE: Barriers to student active learning"}, True),
    # "&" is not "and", and a subtitle the entry leaves out is a word the title lacks.
    ("Børte K. Barriers & enablers of active learning. Teach High Educ. 2023;28:5-6.",
     {"title": "Barriers and enablers of active learning", "subtitle": None}, False),
    ("Børte K. Barriers to student active learning. Teach High Educ. 2023;28:5-6.",
     {"title": "Barriers to student active learning: a review", "subtitle": None}, False),
    # The first author is the one the entry is read to give, its given name first.
    ("K. Børte and K. Nesje. Barriers to student active learning: a review. Teach High "
     "Educ, 28(3):597-615, 2023.", {}, True),
])  # fmt: skip
def test_a_work_is_taken_only_when_near_exact(text: str, changed: dict, taken: bool) -> None:
    """The same title, case, punctuation and accents folded; the same first author; and one
    of the work's years the cited one."""
    assert by_title.near_exact(by_title.cited(text), _work(**changed)) is taken


#: An entry whose title a PDF cut at a line's end, as its text prints it (Basile, 2026-12-01).
CUT = "Bani-Hani AH, Meldrum KK. {}. J Urol. 2008;180(1):38-44."
FOLDED = "Structure-immunogenicity of sensitive assays in obstructive nephropathy: a review"


def _cut_work(title: str, **changed) -> dict:
    work = {"doi": "10.1/x", "title": title, "authors": [{"family": "Bani-Hani"}],
            "years": {"issued": 2008}}  # fmt: skip
    return {**work, **changed}


@pytest.mark.parametrize(("typed", "registered"), [
    ("Cytokines in obstructive nephropa- thy", "Cytokines in obstructive nephropathy"),
    # A compound cut at its own hyphen is read as it was, and so is a hyphen hung.
    ("Three- dimensional structure of a protein", "Three-dimensional structure of a protein"),
    ("Lipids in first- and second-term brains", "Lipids in first- and second-term brains"),
    # Each place on its own: a compound and two words cut, in one title.
    ("Structure- immunogenicity of sen- sitive assays in obstructive nephropa- thy: a review",
     FOLDED),
    ("Struc- ture- immu- nogenicity of sen- sitive as- says in obstruc- tive nephro- pathy: a re- "
     "view", FOLDED),
    ("Cytokines in obstructive nephropa\u2010 thy", "Cytokines in obstructive nephropathy"),
    ("Cytokines in obstructive nephropa\u00ad thy", "Cytokines in obstructive nephropathy"),
    ("Cytokines of the r\u00e9- nal disease", "Cytokines of the R\u00e9nal Disease"),
    ("Cytokines of the re\u0301- nal disease", "Cytokines of the R\u00e9nal Disease"),
    # The word cut is in what follows a full stop the title holds.
    ("Use of U.S. FDA reports in nephropa- thy", "Use of U.S. FDA reports in nephropathy"),
    ("Cytokines in obstructive nephropa- thy", "RETRACTED: Cytokines in obstructive nephropathy"),
])  # fmt: skip
def test_a_word_cut_at_a_line_s_end_is_the_word_joined_too(typed: str, registered: str) -> None:
    """A title's word a PDF cut at a line's end, "nephropa- thy", is compared as the word joined
    beside the two parts, each such place on its own; its first author and year are compared as
    any other's, and the title it is looked up by is as printed."""
    said = by_title.cited(CUT.format(typed))
    assert by_title.near_exact(said, _cut_work(registered)), said
    for changed in ({"years": {"issued": 2006}}, {"authors": [{"family": "Meldrum"}]}):
        assert not by_title.near_exact(said, _cut_work(registered, **changed)), changed


@pytest.mark.parametrize(("typed", "registered"), [
    # Another word than the one cut, or another cut.
    ("Cytokines in obstructive nephropa- thy", "Cytokines in obstructive nephropathies"),
    ("Cytokines in obstructive nephropa- thy", "Cytokines in obstructive nephro pathy"),
    ("Cytokines in obstructive nephropa- thy", "Cytokines in obstructive nephropathy in mice"),
    # No line's end: no space after the hyphen, one before it, or no hyphen.
    ("Cytokines in well-known nephropathy", "Cytokines in wellknown nephropathy"),
    ("Cytokines in well - known nephropathy", "Cytokines in wellknown nephropathy"),
    ("Cytokines in well known nephropathy", "Cytokines in wellknown nephropathy"),
    # A dash, a capital or a digit after it, a digit before it.
    ("Cytokines in well\u2013 known nephropathy", "Cytokines in wellknown nephropathy"),
    ("Cytokines in CT- Scan nephropathy", "Cytokines in CTScan nephropathy"),
    ("Cytokines in CT- 13 nephropathy", "Cytokines in CT13 nephropathy"),
    ("Cytokines in 12- month nephropathy", "Cytokines in 12month nephropathy"),
])  # fmt: skip
def test_no_other_word_is_joined(typed: str, registered: str) -> None:
    said = by_title.cited(CUT.format(typed))
    assert not by_title.near_exact(said, _cut_work(registered)), said


#: What Crossref has for the entries of the next two tests: one title, as it registers it.
CYTOKINES = {"DOI": "10.5555/cytokines", "type": "journal-article",
             "title": ["Cytokines in obstructive nephropathy"],
             "author": [{"family": "Bani-Hani", "given": "Ahmad"}],
             "issued": {"date-parts": [[2008]]}}  # fmt: skip


def _found_by_audit(tmp_path: Path, capsys, typed: list[str]) -> list[bool]:  # noqa: ANN001
    entries = "".join(f"{at}. {CUT.format(title)}\n" for at, title in enumerate(typed, 1))
    paper = _paper(tmp_path, "# Results\n\nIt rose [1].\n\n# References\n\n" + entries)
    main(["audit", str(paper), "--lookup", "--json"])
    said = [f["message"] for f in json.loads(capsys.readouterr().out)["findings"]
            if f["code"] in ("not-found-by-title", "looked-up")]  # fmt: skip
    return [any(f"entry {at}:" in message and CYTOKINES["DOI"] in message for message in said)
            for at in range(1, len(typed) + 1)]  # fmt: skip


def test_an_audit_finds_a_title_with_a_word_cut(tmp_path: Path, registries, capsys) -> None:
    registries.items = [CYTOKINES]
    assert _found_by_audit(tmp_path, capsys, [
        "Cytokines in obstructive nephropa- thy", "Cytokines in obstruc- tive nephropathy",
        "Cytokines in obstructive nephropa- thies"]) == [True, True, False]  # fmt: skip
    # Crossref is asked by both readings of a cut word (Basile, 2026-12-15).
    assert [shown for shown in registries.searched if "nephropathies" in shown] == [
        shown for shown in registries.searched if "nephropa+thies" in shown] != []


def test_the_limits_of_a_title_s_word_cut_are_as_design_md_says(tmp_path: Path, registries,
                                                                capsys) -> None:  # fmt: skip
    """Crossref's answers are kept by the words they share with the title as printed or with
    it joined, so that a title most of whose words are cut is found too (Basile, 2026-12-15); a
    capital or a digit after the cut, a dash, and a soft hyphen inside a line are none; and a
    first author's name cut is not joined."""
    registries.items = [CYTOKINES]
    assert _found_by_audit(tmp_path, capsys, [
        "Cyto- kines in obstruc- tive nephropa- thy", "CYTOKINES IN OBSTRUCTIVE NEPHROPA- THY",
        "Cytokines in obstructive nephropa\u2013 thy", "Cytokines in obstructive nephropa\u00adthy",
        "Cytokines in obstructive nephropathy"]) == [True, False, False, False, True]  # fmt: skip
    # Of six words, two cut and three cut are found alike.
    registries.items = [{**CYTOKINES, "title": ["Cytokines in obstructive nephropathy older "
                                                "adults"]}]  # fmt: skip
    assert _found_by_audit(tmp_path, capsys, [
        "Cytokines in obstructive nephropa- thy old- er adults",
        "Cytokines in obstruc- tive nephropa- thy old- er adults"]) == [True, True]
    typed = CUT.format("Cytokines in nephropa- thy").replace("Bani-Hani", "Ban- ihani")
    said = by_title.cited(typed)
    assert not by_title.near_exact(said, _cut_work("Cytokines in nephropathy",
                                                   authors=[{"family": "Banihani"}]))  # fmt: skip


@pytest.mark.parametrize("text", [
    "Smith J.K., Lee P. Kite flying and wind. Coast Wind Rev. 2019;5:1-10.",
    "Smith J, Garcia Lopez P. Kite flying and wind. Coast Wind Rev. 2019;5:1-10.",
    "Okafor P. Kites. Coast Wind Rev. 2019;5:1-10.",
    "Okafor P. Kites and Winds over Towns. Coast Wind Rev. 2019;5:1-10.",
])
def test_the_limits_of_initials_that_spell_a_short_word_are_as_known_gaps_says(text: str) -> None:
    """Initials that spell a short word end the authors only after a surname written first
    (docs/design/known-gaps.md): after dotted initials, a surname of two words with no particle,
    or a lone author before a title that may be the end of a name, the authors run on, as
    before, and the journal's name is read as the title."""
    assert by_title.cited(text).title == "Coast Wind Rev", text


def test_a_hung_hyphen_is_shown_as_printed_and_named_only_as_a_place_that_may_be_a_cut() -> None:
    """A hyphen hung inside a line, "Short- and long-term", cannot be told from a word cut at a
    line's end, so it is searched both ways; but the report showed the title joined,
    "Shortand long-term", and said the place was a cut (round 1 of #1107's review). The title
    is shown as printed, and the place is named as one a line's end may have cut."""
    said = by_title.cited("Smith J. Short- and long-term habits of kite flyers. J X. "
                          "2019;1:1-2.")  # fmt: skip
    assert by_title.asked_said(said) == (
        'Crossref for the title "Short- and long-term habits of kite flyers" (searched as '
        'printed and with "Short- and" joined, where a line\'s end may have cut a word), '
        "first author Smith, 2019")
    assert "Shortand" not in by_title.asked_said(said)


def test_a_title_cut_is_searched_joined_and_as_printed() -> None:
    """Basile, 2026-12-15: Crossref is asked by the words of both readings of a word cut at a
    line's end, the word joined and its two parts, since nothing in the text tells a cut from a
    compound; the report shows the title as printed and names the place. The entry's own
    readings, which the answers are held to, are as printed, and the name an uncut title's
    answer is kept under is as it was."""
    from manuscript_guard.lookup.unidentified import crossref_text

    said = by_title.cited(CUT.format("Cytokines in obstructive nephropa- thy"))
    assert said.titles[0] == "Cytokines in obstructive nephropa- thy"
    assert all("nephropathy" not in title for title in said.titles)
    words = crossref_text(by_title._query(said)).split()
    assert {"nephropathy", "nephropa", "thy", "Cytokines", "obstructive"} <= set(words)
    assert words.count("nephropathy") == 1
    assert by_title.asked_said(said) == (
        'Crossref for the title "Cytokines in obstructive nephropa- thy" (searched as printed and '
        'with "nephropa- thy" joined, where a line\'s end may have cut a word), first author '
        "Bani-Hani, 2008")
    assert by_title._wanted(said)["title"] == "Cytokines in obstructive nephropa- thy"
    uncut = by_title.cited(CUT.format("Cytokines in obstructive nephropathy"))
    assert by_title._wanted(uncut) == {"title": "Cytokines in obstructive nephropathy",
                                       "family": "Bani-Hani", "year": 2008}  # fmt: skip
    assert by_title._wanted(said)["joined"] == "Cytokines in obstructive nephropathy"
    assert crossref_text(by_title._query(uncut)) == (
        "Cytokines in obstructive nephropathy Bani-Hani 2008")


# ------------------------------------------------------------------------ the audit


def test_an_article_found_by_its_title_is_looked_up_by_its_doi(tmp_path: Path, registries,
                                                               capsys) -> None:  # fmt: skip
    """Entry 1 is found by its title, and its DOI looked up as an entry's own: a retraction
    is said of it. Entries 2 and 3 Crossref does not have; the web pages and the decree are
    asked of nobody."""
    registries.retracted = (ROSS,)
    assert main(["audit", str(_paper(tmp_path)), "--lookup", "--details"]) == 0
    out = capsys.readouterr().out
    section = _section(out)
    assert (f"        an article, found by its title: DOI {ROSS}, then looked up as the "
            "others") in section  # fmt: skip
    assert ("      line 8: entry 2: Børte K, Nesje K, Lillejord S. Barriers to student active "
            "learning in higher education. Te…\n        an article with no DOI given, and none "
            "found by its title: check it by hand") in section  # fmt: skip
    assert ("        a book with no DOI given, and none found by its title: check it by "
            "hand") in section  # fmt: skip
    assert "        no DOI expected: a legal or official text (it opens with \"Arrêté\")" in section
    assert ("    line 7: entry 1 is retracted, by what Crossref and OpenAlex say (notice "
            "doi:10.5555/notice, 2022-01-02)") in section  # fmt: skip
    assert len(registries.searched) == 3
    assert not any("moodle" in shown or "Parcoursup" in shown for shown in registries.seen)
    assert ("8 entries read, 1 with a DOI; 2 works looked up, 1 of them found by title; 4 "
            "entries with no DOI expected and 2 entries to check by hand (none found by its "
            "title): see below") in out  # fmt: skip


@pytest.mark.parametrize("codex", [False, True])
def test_lookups_that_reach_no_registry_are_said_once_and_nothing_as_looked_up(
    tmp_path: Path, capsys, monkeypatch, codex: bool
) -> None:
    """Codex's agent ran `audit --lookup` with the network off, read "did not answer" once
    for each registry and each reference, and took it for the registries' answer
    (2026-12-16). The audit now stops asking at once, takes nothing as looked up, and says
    why and what to do, in the report, its draft, its JSON and on stderr. Known gaps, "A
    lookup takes a start that reaches no registry for a computer with no network"."""
    if codex:
        monkeypatch.setenv(http.NETWORK_OFF, "1")
    else:
        monkeypatch.delenv(http.NETWORK_OFF, raising=False)
    sent: list[str] = []

    def offline(request, timeout):
        host = request.base.split("/")[2]
        sent.append(host)
        raise http.NotReached(f"no connection to {host}", host)

    monkeypatch.setattr(http, "default_transport", offline)
    monkeypatch.setattr(lookup, "Pacer", lambda: _PACER(sleep=lambda seconds: None))
    draft = tmp_path / "draft.md"
    assert main(["audit", str(_paper(tmp_path)), "--lookup", "--details", "--report-draft",
                 str(draft)]) == 0  # fmt: skip
    said = capsys.readouterr()
    assert said.err.count("--lookup looked nothing up: no connection to") == 1, said.err
    assert len(sent) == (1 if codex else 3), sent
    advice = ("give it network access for this turn" if codex
              else "This computer reached none of them")  # fmt: skip
    assert advice in said.err
    assert "did not answer" not in said.out
    assert "The registries: nothing was looked up: no connection to api.crossref.org" in said.out
    section = _section(said.out)
    assert "Nothing was looked up: no registry could be reached" in section
    assert "an article: not looked up by its title, no registry having been reached" in section
    assert "--lookup asks Crossref" not in section
    assert "none looked up in the registries, none of which could be reached" in said.out
    text = draft.read_text(encoding="utf-8")
    assert "The registries: nothing was looked up: no connection to api.crossref.org" in text
    assert "(`--lookup`)" not in text
    sent.clear()
    assert main(["audit", str(_paper(tmp_path)), "--lookup", "--json"]) == 0
    found = json.loads(capsys.readouterr().out)["findings"]
    assert [f["code"] for f in found if "nothing was looked up" in f["message"]] == ["not-audited"]
    assert not any(f["code"] in ("lookup-unanswered", "looked-up") for f in found)


@pytest.mark.parametrize("codex", [False, True])
def test_what_the_lookup_cache_holds_stays_where_no_registry_is_reached(
    tmp_path: Path, registries, capsys, monkeypatch, codex: bool
) -> None:
    """Round 1 of #1110: an audit that reached no registry took nothing as looked up, the
    answers `--lookup-cache` held among them, and entry 8's retraction was lost. What the
    cache holds stays; what it does not is asked of nobody once no registry is reached, and
    said once. Known gaps, "A lookup takes a start that reaches no registry for a computer with
    no network": a request not sent "did not answer (not asked, ...)"."""
    kept = tmp_path / "kept"
    registries.retracted = ("10.5555/fictional.1",)
    assert main(["audit", str(_paper(tmp_path)), "--lookup", "--lookup-cache", str(kept)]) == 0
    capsys.readouterr()
    if codex:
        monkeypatch.setenv(http.NETWORK_OFF, "1")
    else:
        monkeypatch.delenv(http.NETWORK_OFF, raising=False)
    sent: list[str] = []

    def offline(request, timeout):
        host = request.base.split("/")[2]
        sent.append(host)
        raise http.NotReached(f"no connection to {host}", host)

    monkeypatch.setattr(http, "default_transport", offline)
    more = (SEVEN.replace("[2-8]", "[2-9]")
            + "9. Doe J. Another cohort. BMJ. 2020;1:1-9. doi:10.5555/fictional.2\n")  # fmt: skip
    assert main(["audit", str(_paper(tmp_path, more)), "--lookup", "--details", "--lookup-cache",
                 str(kept)]) == 0  # fmt: skip
    said = capsys.readouterr()
    section = _section(said.out)
    assert "entry 8 is retracted" in section
    assert f"found by its title: DOI {ROSS}" in section
    assert "entry 9: crossref did not answer (no connection to api.crossref.org)" in section
    assert f"entry 9: doi_org did not answer ({http.NOT_ASKED})" in section
    assert "nothing was looked up" not in said.out
    assert len(sent) == (1 if codex else 3), sent
    assert said.err.count("--lookup read only what the lookup cache held") == 1, said.err
    assert "The registries: only what the lookup cache held was read" in said.out


def test_the_json_findings_name_the_entries_to_check(tmp_path: Path, registries, capsys) -> None:
    assert main(["audit", str(_paper(tmp_path)), "--lookup", "--json"]) == 0
    said = json.loads(capsys.readouterr().out)["findings"]
    assert [(f["code"], f["line"]) for f in said if f["code"] == "not-found-by-title"] == [
        ("not-found-by-title", 8), ("not-found-by-title", 9)]
    assert any(f["code"] == "looked-up" and "which gave doi:" + ROSS in f["message"]
               and f["line"] == 7 for f in said)  # fmt: skip


def test_two_works_of_the_title_are_neither_taken(tmp_path: Path, registries, capsys) -> None:
    registries.items = [GHOSTS, {**GHOSTS, "DOI": "10.1080/other"}]
    assert main(["audit", str(_paper(tmp_path)), "--lookup", "--details"]) == 0
    section = _section(capsys.readouterr().out)
    assert ("an article with no DOI given; Crossref has 2 works of its title, first author and "
            f"year (doi:{ROSS}, doi:10.1080/other): check it by hand") in section  # fmt: skip


def test_a_notice_of_the_title_is_no_work(tmp_path: Path, registries, capsys) -> None:
    """A peer review filed under the article's title is not the article."""
    registries.items = [{**GHOSTS, "type": "peer-review"}]
    assert main(["audit", str(_paper(tmp_path)), "--lookup", "--details"]) == 0
    section = _section(capsys.readouterr().out)
    assert ", found by its title" not in section
    assert "entry 1: Ross KL" in section


CONFERENCES = (
    "# Results\n\nIt rose (Cormack, 2009).\n\n# References\n\n"
    f"{CORMACK} *SIGIR 2009*, 758\u2013759.\n\n"
    "Han, X., & Yeh, T. (2021). Designing effective interview chatbots. In *Proceedings of the "
    "2021 CHI Conference on Human Factors in Computing Systems* (pp. 1-15).\n"
)
FUSION = {"DOI": "10.1145/1571941.1572114", "type": "proceedings-article",
          "title": ["Reciprocal rank fusion outperforms condorcet"],
          "author": [{"family": "Cormack", "given": "Gordon V."}],
          "issued": {"date-parts": [[2009, 7, 19]]}}  # fmt: skip


def test_a_conference_paper_is_looked_up_by_its_title(tmp_path: Path, registries,
                                                      capsys) -> None:  # fmt: skip
    """Issue #890: the entry found is asked about as any other, its retraction said; the one
    Crossref does not have is said so with what that is worth, a note and no warning."""
    registries.items, registries.retracted = [FUSION], (FUSION["DOI"],)
    assert main(["audit", str(_paper(tmp_path, CONFERENCES)), "--lookup", "--details"]) == 0
    section = _section(capsys.readouterr().out)
    assert len(registries.searched) == 2, registries.searched
    assert (f"an article or a conference paper, found by its title: DOI {FUSION['DOI']}, then "
            "looked up as the others") in section  # fmt: skip
    assert "entry 1 of the list is retracted" in section
    assert ("a conference paper with no DOI given, and none found by its title in Crossref or "
            "OpenAlex, which do not hold every conference's proceedings: check it by hand"
            ) in section  # fmt: skip
    assert main(["audit", str(_paper(tmp_path, CONFERENCES)), "--lookup", "--json"]) == 0
    said = [f for f in json.loads(capsys.readouterr().out)["findings"]
            if f["code"] == "not-found-by-title"]  # fmt: skip
    assert [(f["severity"], f["counted"], f["line"]) for f in said] == [("info", False, 9)], said


#: OpenAlex's record of the second of `CONFERENCES`, with no DOI.
CHATBOTS = {"id": "https://openalex.org/W9", "title": "Designing Effective Interview Chatbots",
            "publication_year": 2021, "type": "article", "is_retracted": False, "doi": None,
            "authorships": [{"author": {"display_name": "Xu Han"}},
                            {"author": {"display_name": "Tom Yeh"}}]}  # fmt: skip
#: Its DOI in the proceedings, and the preprint's.
CHI, ARXIV = "10.1145/3411764.3445569", "10.48550/arxiv.2101.00001"
ONLY_CHI = ("# Results\n\nIt rose (Han, 2021).\n\n# References\n\n"
            + CONFERENCES.rsplit("\n\n", 1)[1])  # fmt: skip


def _of(doi: str, **changed) -> dict:
    return {**CHATBOTS, "id": f"https://openalex.org/{doi[-4:]}", "doi": f"https://doi.org/{doi}",
            **changed}  # fmt: skip


@pytest.mark.parametrize(("alex", "said"), [
    # With a DOI: taken, and looked up; a copy with none beside it is the same work.
    ([_of(CHI)], f"found by its title in OpenAlex: DOI {CHI}, then looked up as the others"),
    ([CHATBOTS, _of(CHI)], f"found by its title in OpenAlex: DOI {CHI}, then looked up"),
    ([_of(ARXIV)], f"found by its title in OpenAlex: DOI {ARXIV}, then looked up"),
    ([CHATBOTS], "a conference paper, found by its title in OpenAlex, which gives it no DOI"),
    # Two DOIs, or two works with none, are neither taken.
    ([_of(CHI), _of(ARXIV)], "OpenAlex has 2 works of its title, first author and year "
     f"(doi:{CHI}, doi:{ARXIV}): check it by hand"),
    ([CHATBOTS, {**CHATBOTS, "id": "https://openalex.org/W8"}],
     "OpenAlex has 2 works of its title, first author and year, none with a DOI: check it by hand"),
    # Another year, another first author and another title are another work's.
    ([_of(CHI, publication_year=2019)], "none found by its title in Crossref or OpenAlex, which"),
    ([_of(CHI, authorships=CHATBOTS["authorships"][::-1])],
     "none found by its title in Crossref or OpenAlex, which"),
    ([_of(CHI, title="Designing effective interview chatbots again")],
     "none found by its title in Crossref or OpenAlex, which"),
    ([_of(CHI, title="Correction: Designing effective interview chatbots")],
     "none found by its title in Crossref or OpenAlex, which"),
])  # fmt: skip
def test_openalex_s_works_are_taken_as_crossref_s_are(
    tmp_path: Path, registries, capsys, alex: list[dict], said: str
) -> None:
    """A conference paper Crossref does not have is asked of OpenAlex by its title's words
    alone, and held to the title, the first author and the year (Basile, 2026-11-30)."""
    registries.items, registries.alex = [], alex
    assert main(["audit", str(_paper(tmp_path, ONLY_CHI)), "--lookup", "--details"]) == 0
    section = _section(capsys.readouterr().out)
    assert said in section, section
    (asked,) = registries.searched_alex
    assert "search=designing+effective+interview+chatbots&" in asked, asked


def test_openalex_s_retraction_of_a_work_with_no_doi_is_said(tmp_path: Path, registries,
                                                             capsys) -> None:  # fmt: skip
    registries.items, registries.alex = [], [{**CHATBOTS, "is_retracted": True}]
    assert main(["audit", str(_paper(tmp_path, ONLY_CHI)), "--lookup", "--json"]) == 0
    found = json.loads(capsys.readouterr().out)["findings"]
    assert [f["message"] for f in found if f["code"] == "reference-retracted"] == [
        "entry 1 of the list is retracted, by what OpenAlex say"]
    assert main(["audit", str(_paper(tmp_path, ONLY_CHI)), "--lookup"]) == 0
    assert "1 work looked up, 1 of them found by title" in capsys.readouterr().out


def test_openalex_is_asked_of_no_other_entry(tmp_path: Path, registries, capsys) -> None:
    """Not of an article or a book Crossref does not have, nor of a conference paper it has,
    nor where Crossref did not answer."""
    registries.items = []
    assert main(["audit", str(_paper(tmp_path)), "--lookup"]) == 0
    registries.items = [FUSION]
    first = CONFERENCES.rsplit("\n\n", 1)[0] + "\n"
    assert main(["audit", str(_paper(tmp_path, first)), "--lookup"]) == 0
    registries.search_status = 503
    assert main(["audit", str(_paper(tmp_path, ONLY_CHI)), "--lookup"]) == 0
    assert registries.searched_alex == [], registries.searched_alex


def test_openalex_s_silence_is_said_and_not_kept(tmp_path: Path, registries, capsys) -> None:
    """OpenAlex's answer that did not come, and its daily allowance spent, are each said;
    neither is kept, so it is asked again, and Crossref's answer kept is not."""
    registries.items, registries.alex_status = [], 503
    kept = tmp_path / "kept"
    given = ["audit", str(_paper(tmp_path, ONLY_CHI)), "--lookup", "--details", "--lookup-cache",
             str(kept)]  # fmt: skip
    assert main(given) == 0
    assert ("none found by its title in Crossref, which does not hold every conference's "
            "proceedings; OpenAlex did not answer (HTTP 503): check it by hand"
            ) in _section(capsys.readouterr().out)  # fmt: skip
    registries.alex_status = 429
    assert main(given) == 0
    assert "proceedings; OpenAlex did not answer (HTTP 429): check it by hand" in _section(
        capsys.readouterr().out)
    registries.alex_status, registries.alex = 200, [CHATBOTS]
    assert main(given) == 0
    assert len(registries.searched) == 1 and len(registries.searched_alex) == 3
    assert main(given) == 0
    assert len(registries.searched_alex) == 3, "the answer is read from the record kept"
    assert "found by its title in OpenAlex, which gives it no DOI" in _section(
        capsys.readouterr().out)


def test_openalex_s_allowance_is_read_from_its_answers(tmp_path: Path, registries,
                                                       capsys) -> None:  # fmt: skip
    """The second conference paper is not asked about once the first answer says little is
    left of the allowance."""
    registries.items = []
    registries.alex_headers = {"X-RateLimit-Remaining-USD": "0.001",
                               "X-RateLimit-Cost-USD": "0.001"}  # fmt: skip
    assert main(["audit", str(_paper(tmp_path, CONFERENCES)), "--lookup", "--details"]) == 0
    assert len(registries.searched_alex) == 1
    assert ("OpenAlex was not asked: its free daily allowance is spent, or it refused an earlier "
            "search (HTTP 429): check it by hand") in _section(capsys.readouterr().out)


def test_openalex_is_not_asked_again_after_it_refused(tmp_path: Path, registries,
                                                      capsys) -> None:  # fmt: skip
    registries.items, registries.alex_status = [], 429
    assert main(["audit", str(_paper(tmp_path, CONFERENCES)), "--lookup", "--details"]) == 0
    section = _section(capsys.readouterr().out)
    assert len(registries.searched_alex) == 1
    assert "OpenAlex did not answer (HTTP 429): check it by hand" in section
    assert "or it refused an earlier search (HTTP 429): check it by hand" in section


def test_without_a_lookup_a_conference_paper_s_line_names_openalex(tmp_path: Path,
                                                                   capsys) -> None:  # fmt: skip
    assert main(["audit", str(_paper(tmp_path, ONLY_CHI)), "--details"]) == 0
    assert ("a conference paper: looked up in Crossref, and in OpenAlex where Crossref has none, "
            "by its title only when the references are looked up (--lookup)"
            ) in capsys.readouterr().out  # fmt: skip


@pytest.mark.parametrize(("family", "shown", "found"), [
    ("van der Berg, J.", "Jan van der Berg", True),
    ("Garcia Lopez, M.", "Maria Garcia Lopez", True),
    ("Lopez, M.", "Maria Garcia Lopez", True),
    ("B\u00f8rte, K.", "Kari Borte", True),
    ("Han, X.", "Han, Xu", True),
    ("van der Berg, J.", "van der Berg, Jan", True),
    ("Xu, H.", "Han, Xu", False),
    # A hyphen or an apostrophe on one side, and given names in full.
    ("Garcia Lopez, M.", "Maria Garcia-Lopez", True),
    ("Garcia-Lopez, M.", "Maria Garcia Lopez", True),
    ("Ben-David, S.", "Shai Ben David", True),
    ("O'Brien, K.", "Kate O Brien", True),
    ("Han, X.", "Xu Han, PhD", True),
    ("Xu Han", "Xu Han", True),
    ("Lopez, M.", "Garcia Lopez, Maria", True),
    ("Han, X.", "Han Xu", False),
    ("Berg, J.", "Jan van der Bergen", False),
    ("Han, X.", "", False),
])  # fmt: skip
def test_openalex_s_one_name_is_held_to_the_family_name(
    tmp_path: Path, registries, capsys, family: str, shown: str, found: bool
) -> None:
    text = ONLY_CHI.replace("Han, X., & Yeh, T.", f"{family}, & Yeh, T.")
    registries.items = []
    registries.alex = [_of(CHI, authorships=[{"author": {"display_name": shown}}])]
    assert main(["audit", str(_paper(tmp_path, text)), "--lookup", "--details"]) == 0
    assert (f"found by its title in OpenAlex: DOI {CHI}" in _section(
        capsys.readouterr().out)) is found


@pytest.mark.parametrize(("typed", "shown"), [
    ("Han, X., & Yeh, T.", "Xu Han"), ("Han, X., & Yeh, T.", "Han, Xu"),
    ("Xu Han, & Tom Yeh", "Xu Han"),
])  # fmt: skip
def test_an_author_is_counted_in_a_work_openalex_found_with_no_doi(
    tmp_path: Path, registries, capsys, typed: str, shown: str
) -> None:
    """The self-citation count reads OpenAlex's author list of such a work as OpenAlex gives it,
    a name written family first with its comma too, and no "Hong Xu" in "Han, Xu" (rounds 2
    and 3 of #906), however the entry types the name."""
    registries.items = []
    registries.alex = [{**CHATBOTS, "authorships": [{"author": {"display_name": shown}},
                                                    {"author": {"display_name": "Yeh, Tom"}}]}]
    authors = tmp_path / "authors.yaml"
    authors.write_text("authors:\n  - given: Xu\n    family: Han\n"
                       "  - given: Hong\n    family: Xu\n"
                       "  - given: Tom\n    family: Yeh\n", encoding="utf-8")  # fmt: skip
    journal = tmp_path / "journal.yaml"
    journal.write_text("schema: manuscript-guard/journal/1\nname: Journal of Examples\n"
                       "source_url: https://example.org/authors\nretrieved_on: 2026-10-01\n",
                       encoding="utf-8")  # fmt: skip
    text = ONLY_CHI.replace("Han, X., & Yeh, T.", typed)
    assert main(["audit", str(_paper(tmp_path, text)), "--lookup", "--journal", str(journal),
                 "--authors", str(authors), "--json"]) in (0, 1)  # fmt: skip
    found = json.loads(capsys.readouterr().out)["findings"]
    (read,) = [f["message"] for f in found if f["code"] == "self-citation-read"]
    assert "1 entry looked up, 0 of them with no author list" in read
    counted = [f["message"].split(",")[0] for f in found if f["code"] == "self-citation-author"]
    assert counted == ["Xu Han: 1 reference (entry 1 of the list)", "Hong Xu: 0 references",
                       "Tom Yeh: 1 reference (entry 1 of the list)"], counted  # fmt: skip


@pytest.mark.parametrize(("shown", "family", "given"), [
    ("Han, Xu", "Han", "Xu"), ("Han, Md", "Han", "Md"), ("Han, MD", "Han", "MD"),
    ("Han, M. D.", "Han", "M. D."), ("Han, M.D.", "Han", "M.D."),
    ("van der Berg, Jan", "van der Berg", "Jan"), ("Xu Han", "Han", "Xu"),
    ("Xu Han, Jr.", "Han", "Xu"),
    # No degree is known, so what follows several words is no given name (DESIGN.md).
    ("Xu Han, PhD", "Xu Han", ""), ("Xu Han, Ph.D.", "Xu Han", ""),
    ("Garcia Lopez, M. D.", "Garcia Lopez", ""), ("Garcia Lopez, Maria", "Garcia Lopez", ""),
])  # fmt: skip
def test_openalex_s_one_name_is_turned_round_at_its_comma(
    shown: str, family: str, given: str
) -> None:
    """Rounds 4 and 5 of #906: what stands after one family name's comma is a given name."""
    from manuscript_guard.literature import names

    read = by_title._uninverted(names.displayed(shown).record())
    assert (read.get("family"), read.get("given", "")) == (family, given)


def test_a_name_with_a_degree_is_counted_for_nobody(tmp_path: Path, registries,
                                                    capsys) -> None:  # fmt: skip
    """The paper is found; neither Xu Han nor Ping Han has it counted (DESIGN.md, Known gaps)."""
    registries.items = []
    registries.alex = [{**CHATBOTS, "authorships": [{"author": {"display_name": "Xu Han, PhD"}}]}]
    authors = tmp_path / "authors.yaml"
    authors.write_text("authors:\n  - given: Xu\n    family: Han\n"
                       "  - given: Ping\n    family: Han\n", encoding="utf-8")  # fmt: skip
    journal = tmp_path / "journal.yaml"
    journal.write_text("schema: manuscript-guard/journal/1\nname: Journal of Examples\n"
                       "source_url: https://example.org/authors\nretrieved_on: 2026-10-01\n",
                       encoding="utf-8")  # fmt: skip
    assert main(["audit", str(_paper(tmp_path, ONLY_CHI)), "--lookup", "--journal", str(journal),
                 "--authors", str(authors), "--json"]) in (0, 1)  # fmt: skip
    found = json.loads(capsys.readouterr().out)["findings"]
    assert any("found by its title" in f["message"] or f["code"] == "looked-up" for f in found)
    assert [f["message"].split(",")[0] for f in found if f["code"] == "self-citation-author"] == [
        "Xu Han: 0 references", "Ping Han: 0 references"]


def test_the_draft_says_how_many_titles_went_to_openalex(tmp_path: Path, registries,
                                                         capsys) -> None:  # fmt: skip
    registries.items, registries.alex_status = [], 503
    draft = tmp_path / "draft.md"
    assert main(["audit", str(_paper(tmp_path, ONLY_CHI)), "--lookup", "--report-draft",
                 str(draft)]) == 0  # fmt: skip
    capsys.readouterr()
    assert "1 title sent to Crossref (1 to OpenAlex too) none was taken" in draft.read_text(
        encoding="utf-8")


def test_a_dry_run_says_openalex_would_be_asked(tmp_path: Path, registries, capsys) -> None:
    assert main(["audit", str(_paper(tmp_path, ONLY_CHI)), "--lookup", "--dry-run",
                 "--details"]) == 0  # fmt: skip
    assert registries.seen == []
    assert ("would ask Crossref for the title \"Designing effective interview chatbots\", first "
            "author Han, 2021, and OpenAlex for the title where Crossref has none"
            ) in capsys.readouterr().out  # fmt: skip


def test_a_search_that_did_not_answer_is_said_and_not_kept(tmp_path: Path, registries,
                                                           capsys) -> None:  # fmt: skip
    registries.search_status = 503
    kept = tmp_path / "kept"
    assert main(["audit", str(_paper(tmp_path)), "--lookup", "--details", "--lookup-cache",
                 str(kept)]) == 0  # fmt: skip
    section = _section(capsys.readouterr().out)
    assert ("an article with no DOI given; Crossref did not answer (HTTP 503), so it was not "
            "looked up by its title: check it by hand") in section  # fmt: skip
    assert not list(kept.glob("title_*.json"))


def test_a_dry_run_says_what_it_would_ask_and_sends_nothing(tmp_path: Path, registries,
                                                            capsys) -> None:  # fmt: skip
    assert main(["audit", str(_paper(tmp_path)), "--lookup", "--dry-run", "--details"]) == 0
    out = capsys.readouterr().out
    assert registries.seen == []
    assert ('        an article: would ask Crossref for the title "Ghosts in the classroom: '
            'Passive disengagement and its implications for teachers", first author Ross, '
            "2019") in out  # fmt: skip
    assert "3 entries to be looked up by title and 4 entries with no DOI expected" in out


def test_without_lookup_nothing_is_asked_and_the_reader_is_told_plainly(
    tmp_path: Path, registries, capsys
) -> None:
    assert main(["audit", str(_paper(tmp_path)), "--details"]) == 0
    out = capsys.readouterr().out
    assert registries.seen == []
    line = ("        an article: looked up in Crossref by its title only when the references are "
            "looked up (--lookup)")  # fmt: skip
    assert line in out
    assert for_a_reader(line).endswith("only when the references are looked up")
    assert ("Crossref for the title of an article, a book or a conference paper that gives "
            "neither") in out  # fmt: skip


def test_a_title_kept_is_not_asked_again(tmp_path: Path, registries, capsys) -> None:
    kept = tmp_path / "kept"
    paper = _paper(tmp_path)
    assert main(["audit", str(paper), "--lookup", "--lookup-cache", str(kept)]) == 0
    assert len(list(kept.glob("title_*.json"))) == 3
    registries.seen.clear()
    assert main(["audit", str(paper), "--lookup", "--lookup-cache", str(kept), "--details"]) == 0
    assert registries.seen == []
    assert f"found by its title: DOI {ROSS}" in capsys.readouterr().out


#: A list in BibTeX's plain style, the given names first: entry 1 is the article Crossref
#: has (round 1 of #650: it was never found, its first author held to "K L Ross").
GIVEN_FIRST = (
    "# Results\n\nIt rose [1, 2].\n\n# References\n\n"
    "1. K. L. Ross. Ghosts in the classroom: Passive disengagement and its implications for "
    "teachers. Teachers and Teaching, 25(3):312-325, 2019.\n"
    "2. A. Smith. Personal communication. 2019.\n"
)


def test_an_entry_with_its_given_name_first_is_found(tmp_path: Path, registries, capsys) -> None:
    assert main(["audit", str(_paper(tmp_path, GIVEN_FIRST)), "--lookup", "--details"]) == 0
    assert f"found by its title: DOI {ROSS}" in _section(capsys.readouterr().out)


def test_each_reason_to_check_by_hand_is_counted_as_it_is(tmp_path: Path, registries,
                                                          capsys) -> None:  # fmt: skip
    """Round 1 of #650: not sorted, two works of the title and no answer were each counted
    as "with no DOI or PMID found"."""
    registries.items = [GHOSTS, {**GHOSTS, "DOI": "10.1080/other"}]
    assert main(["audit", str(_paper(tmp_path, GIVEN_FIRST)), "--lookup"]) == 0
    assert ("2 entries read, 0 with a DOI; 0 works looked up; 1 entry to check by hand (more "
            "than one work of its title found) and 1 entry to check by hand (type of work not "
            "read): see below") in capsys.readouterr().out  # fmt: skip
    registries.search_status = 503
    assert main(["audit", str(_paper(tmp_path, GIVEN_FIRST)), "--lookup"]) == 0
    assert ("1 entry to check by hand (Crossref did not answer) and 1 entry to check by hand "
            "(type of work not read): see below") in capsys.readouterr().out  # fmt: skip


@pytest.mark.parametrize("lookup", [False, True])
def test_an_entry_not_sorted_is_a_note_and_turns_the_tile(tmp_path: Path, registries, capsys,
                                                         lookup: bool) -> None:  # fmt: skip
    """With --lookup and without it, the entry to check by hand is a note of its own and the
    References tile is "to look at" (round 1 of #650: one held without the other)."""
    from manuscript_guard.audit import audit as run_audit
    from manuscript_guard.auditing.summary import LOOK, standings

    paper = _paper(tmp_path, GIVEN_FIRST)
    assert main(["audit", str(paper), "--json", *(["--lookup"] if lookup else [])]) == 0
    said = json.loads(capsys.readouterr().out)["findings"]
    assert [(f["code"], f["line"]) for f in said if f["code"] == "reference-not-sorted"] == [
        ("reference-not-sorted", 8)]
    report = run_audit([paper], None)
    if lookup:
        from manuscript_guard.auditing.by_title import look_up_all

        report.lookups, report.titles = look_up_all(report.references)
    assert standings(report)["References"] == LOOK


def test_the_draft_says_the_titles_searched_where_none_was_found(tmp_path: Path, registries,
                                                                 capsys) -> None:  # fmt: skip
    """Round 1 of #650: with no DOI typed and no title found, the draft said nothing of the
    searches."""
    registries.items = []
    target = tmp_path / "draft.md"
    assert main(["audit", str(_paper(tmp_path, GIVEN_FIRST)), "--lookup", "--report-draft",
                 str(target)]) == 0  # fmt: skip
    capsys.readouterr()
    text = target.read_text(encoding="utf-8")
    assert ("The registries: no reference gives a DOI or a PMID, and of the 1 title sent to "
            "Crossref none was taken (none found by its title: 1)") in text  # fmt: skip
    assert "none found by its title: check it by hand" in text.split("## Further findings")[1]
    # Round 2 of #650: Crossref not answering, and two works of the title, are said as they
    # are, and a title not answered for is not counted as looked up.
    for change, why in ((("search_status", 503), "Crossref did not answer: 1"),
                        (("items", [GHOSTS, {**GHOSTS, "DOI": "10.1080/other"}]),
                         "more than one work of its title found: 1")):  # fmt: skip
        setattr(registries, *change)
        target.unlink()
        assert main(["audit", str(_paper(tmp_path, GIVEN_FIRST)), "--lookup", "--report-draft",
                     str(target)]) == 0  # fmt: skip
        capsys.readouterr()
        text = target.read_text(encoding="utf-8")
        assert f"of the 1 title sent to Crossref none was taken ({why})" in text, text
        assert "none found by its title" not in text
        if change[0] == "search_status":
            assert "Titles in Crossref" not in text
            registries.search_status = 200
    # Found, the search is a check that ran and left nothing to look at.
    registries.items = [GHOSTS]
    target.unlink()
    assert main(["audit", str(_paper(tmp_path, GIVEN_FIRST)), "--lookup", "--report-draft",
                 str(target)]) == 0  # fmt: skip
    capsys.readouterr()
    assert ("- Titles in Crossref (--lookup): 1 title looked up in Crossref, and it reported "
            "nothing.") in target.read_text(encoding="utf-8")  # fmt: skip


def test_a_bibitem_is_sorted_with_its_tex_taken_out(tmp_path: Path) -> None:
    from manuscript_guard.auditing.references import Census, Entry

    entry = Entry("\\bibitem{ross}", 3, key="ross", text=(
        "K.~L. Ross. \\newblock \\emph{Ghosts in the classroom}. \\newblock Teach Teach, "
        "25(3):312--325, 2019."))  # fmt: skip
    census = Census(tmp_path / "paper.tex", (entry,), style="keyed")
    (one,) = by_title.unasked(census)
    assert one.sorted.kind == by_title.ARTICLE
    assert one.cited.title == "Ghosts in the classroom"


# ------------------------------------------- a last author's initials, and editors as authors


@pytest.mark.parametrize("initials", ["P", "PP", "ST", "ED", "DR", "VS", "NO"])
def test_a_last_author_s_initials_that_spell_a_short_word_end_the_authors(initials: str) -> None:
    """"Lee P." is a person's initial, not "p." for a page: the authors end at its stop, and
    the journal is not read as the title (an author's paper, 2026-12-15). The same holds for
    initials that spell "pp", "st", "ed", "dr", "vs" or "no" in capitals."""
    for text in (
        f"Smith J, Lee {initials}. Kite flying and wind speed in coastal towns. Coast Wind "
        "Health. 2004;35(1):219-227.",
        f"Smith J, Park S, Chan K, Lee {initials}. Habits of sleep and walking pace among older "
        "workers in cities. Coast Wind Rev. 2011;12(3):45-52. "
        "https://pubmed.ncbi.nlm.nih.gov/12000001/",
    ):
        said = by_title.cited(text)
        assert (said.title, said.family) == (text.split(". ")[1], "Smith"), text


@pytest.mark.parametrize(("text", "title"), [
    ('Smith, John, and Mary P. Jones. "Kite flying." Journal of Things 5, no. 2 (2019): 1-10.',
     "Kite flying"),
    ('Smith, John, and Mary ST. Jones. "Kite flying." Journal of Things 5, no. 2 (2019): 1-10.',
     "Kite flying"),
    ("John Smith, Mary P. Jones. Kite flying. J Things. 2019;5:1-10.", "Kite flying"),
    ("Mary P. Jones. Kite flying and wind. J Things. 2019;5:1-10.", "Kite flying and wind"),
    ("Mary P. Jones and Kim Lee. Kite flying and wind. J Things. 2019;5:1-10.",
     "Kite flying and wind"),
    ("Ann Devlin and Mary P. Jones. 2019. Ghosts in the classroom. In Proceedings of the 5th "
     "Meeting on Records, pages 1-10.", "Ghosts in the classroom"),
    ("J. Smith, K. P. Jones. Kite flying and wind. J Things. 2019;5:1-10.", "Kite flying and wind"),
    ("Smith J, Lee K. CABG VS. PCI FOR LEFT MAIN DISEASE. J X. 2019;1:1-2.",
     "CABG VS. PCI FOR LEFT MAIN DISEASE"),
])
def test_a_given_name_s_middle_initial_that_spells_a_short_word_ends_no_authors(
    text: str, title: str,
) -> None:
    """"P." in "Mary P. Jones" is a given name's middle initial, and the name runs on to "Jones":
    the authors end at such an initial only where the name before it is written surname first,
    "Smith J, Lee P." (round 1 of #1107's review: "Jones" was read as the title). A word in
    capitals the initial follows, "CABG VS.", is no surname written first either."""
    assert by_title.cited(text).title == title, text


@pytest.mark.parametrize("text", [
    "Smith J and Lee P. Kite flying and wind speed. Coast Wind Rev. 2019;5:1-10.",
    "Smith J, van der Berg P. Kite flying and wind speed. Coast Wind Rev. 2019;5:1-10.",
    "Smith JK; Lee P. Kite flying and wind speed. Coast Wind Rev. 2019;5:1-10.",
    "Lee, P. Kite flying and wind speed. Coast Wind Rev. 2019;5:1-10.",
    "Okafor P. Kite flying and wind speed. Coast Wind Rev. 2019;5:1-10.",
    "Okafor P. Kites and winds over towns. Coast Wind Rev. 2019;5:1-10.",
])
def test_a_surname_written_first_ends_the_authors_at_its_initial(text: str) -> None:
    """A name written surname first ends at its initial that spells a short word: after an
    author whose initials end before a comma, a semicolon or "and", its particles aside; after
    the name's own comma; and where the name opens the entry and the next word opens a title
    rather than ends a name, "Okafor P. Kite flying" beside "Mary P. Jones." (round 1 of
    #1107's review)."""
    assert by_title.cited(text).title.startswith("Kite"), text


@pytest.mark.parametrize(("text", "kind", "title"), [
    ("Moreau JPT, Tan T, Okafor JJ, eds. Chapter 3: Measures of association. In: Moreau JPT, "
     "Ellis J, eds. Handbook of Pooled Reviews, version 2.1. Example Press; 2024.",
     "chapter", "Chapter 3: Measures of association"),
    ("Smith J, Lee K, ed. The handling of records. In: Park S, ed. Handbook of reports. London: "
     "Example Press; 2019.", "chapter", "The handling of records"),
    ("Smith J, Lee K, eds. A history of records in hospitals. London: Example Press; 2019.",
     "book", "A history of records in hospitals"),
])  # fmt: skip
def test_editors_named_as_an_entry_s_authors_end_at_eds(text: str, kind: str, title: str) -> None:
    """"Moreau JPT, Tan T, Okafor JJ, eds." are the entry's authors, whose stop after "eds" ends
    them: the chapter's title is the part after them, and never the "In: ..." part (an author's
    paper, 2026-12-15)."""
    said = by_title.cited(text)
    assert (by_title.sort(text).kind, said.title, said.family) == (kind, title, text.split()[0])


def test_a_chapter_s_editors_after_in_stay_in_the_book_s_part() -> None:
    """The editors of the book after "In:" end nothing: the chapter's title and its longer
    readings are as before."""
    text = ("Ruiz BC, Okafor JJ, Wong GA. Chapter 11: Studies of other designs. In: Moreau JPT, "
            "Ellis J, eds. Handbook of Pooled Reviews. Example Press; 2024.")
    said = by_title.cited(text)
    assert said.titles[:2] == (
        "Chapter 11: Studies of other designs",
        "Chapter 11: Studies of other designs. In: Moreau JPT, Ellis J, eds. Handbook of "
        "Pooled Reviews")
