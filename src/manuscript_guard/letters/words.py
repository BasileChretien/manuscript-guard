"""The words a letter names its parts with, in the languages journals write to authors in.

A heading is read word by word: it is one only where every word of it is in a list below, so
"Reviewer 1 also asked for this" is a sentence. A language missing here loses no line: its
"Reviewer 1" is then a title over the numbers below it, and the answer says it was guessed.
Japanese, Chinese and Korean are written without spaces, or with particles joined to a word, and
are read by the patterns at the end.
"""

from __future__ import annotations

import re


def _set(words: str) -> frozenset[str]:
    return frozenset(words.casefold().split())


def _map(**words: str) -> dict[str, str]:
    return {word: kind.replace("_", "-") for kind, said in words.items()
            for word in said.casefold().split()}  # fmt: skip


#: One reviewer, and what their id is made of.
REVIEWER = _map(
    reviewer="reviewer relecteur relectrice évaluateur évaluatrice rapporteur rapporteure "
    "examinateur examinatrice gutachter gutachterin rezensent rezensentin revisor revisora "
    "evaluador evaluadora árbitro árbitra avaliador avaliadora parecerista revisore revisora "
    "recensore рецензент рецензента",
    referee="referee",
)
#: Several of them, or none in particular.
REVIEWERS = _set(
    "reviewers referees relecteurs évaluateurs rapporteurs examinateurs gutachters rezensenten "
    "revisores evaluadores árbitros avaliadores pareceristas revisori рецензентов рецензенты"
)
#: A word that names a reviewer only with a number after it: "Review 1", "Report 2".
REVIEW = _set("review report rapport gutachten informe parecer relazione отзыв рецензия")
#: What may stand before "reviewer" and is kept in the id, or is not.
QUALIFIED = _map(
    statistical="statistical statistics statistic biostatistical biostatistics",
    methodological="methodological methodology methods",
    technical="technical",
    clinical="clinical",
    patient="patient",
    language="language",
)
PLAIN = _set("anonymous peer external expert new additional invited anonyme externe")

EDITOR = _set(
    "editor éditeur éditrice rédacteur rédactrice herausgeber herausgeberin redakteur "
    "redakteurin editora redactor redactora editore редактор редактора"
)
EDITORS = _set("editors éditeurs editores editori editorial")
#: Which editor: kept in the id.
EDITOR_KIND = _set(
    "associate academic handling section managing deputy senior guest executive assistant action "
    "reviewing scientific coordinating responsible consulting chief series statistical technical"
)
OFFICE = _set("office board team")

COMMENT = _set(
    "comments comment remarks remark commentaires commentaire remarques remarque kommentare "
    "kommentar anmerkungen anmerkung comentarios comentario observaciones comentários "
    "comentário observações commenti commento osservazioni замечания замечание комментарии "
    "комментарий"
)
REPORT = _set(
    "report reports review reviews feedback critique evaluation evaluations assessment "
    "suggestions queries questions opinion response responses recommendations points rapport "
    "avis évaluation bericht stellungnahme gutachten informe evaluación dictamen parecer "
    "avaliação relazione valutazione отзыв рецензия"
)
AUTHOR = _set(
    "author authors auteur auteurs autor autoren autorin autores autora autoras autore autori "
    "автору авторам автора"
)
LINK = _set(
    "from by of for to the a du de la le les des del della do da di von der die dem den an aux "
    "au à al os aos per gli agli für l d dell all от для no n nr pour para el los las"
)
#: Of those, the ones before whom remarks are written to, and before who writes them.
TO = _set("to for a à au aux an al aos per agli all für для pour para")
#: Of these, the ones that are English for another thing: "An editor's comments".
TO_OR_ENGLISH = _set("an all a")
FROM = _set("from by of du de des del della do da di von d dell от")
AND = _set("and & et und y e и")

ORDINAL = {
    word: at
    for at, said in enumerate(
        (
            "first 1st premier première erster erste primer primero primera primeiro primeira "
            "primo prima первый первого",
            "second 2nd deuxième seconde zweiter zweite segundo segunda secondo seconda второй "
            "второго",
            "third 3rd troisième dritter dritte tercer tercero tercera terceiro terceira terzo "
            "terza третий третьего",
            "fourth 4th quatrième vierter vierte cuarto cuarta quarto quarta четвёртый четвертый",
            "fifth 5th cinquième fünfter fünfte quinto quinta пятый",
        ),
        1,
    )
    for word in said.split()
}
_COUNTED = "one two three four five six seven eight nine ten"
NUMBER = {word: at for at, word in enumerate(_COUNTED.split(), 1)}
#: A sign or a word before a reviewer's number.
SIGN = _set("# № no nr n nº n° ° º num number nummer numéro número numero")

#: What a part of a reviewer's remarks is called, and what the id of a point in it says.
SECTION = _map(
    major="major majeur majeurs majeure majeures principaux principales principal principali "
    "größere groessere wesentliche hauptsächliche mayor mayores maiores maggiori essential "
    "compulsory основные существенные",
    minor="minor mineur mineurs mineure mineures kleinere geringfügige menor menores minori "
    "discretionary secondaires незначительные мелкие",
    general="general généraux générales général générale allgemeine generales geral gerais "
    "generali overall общие общее",
    specific="specific spécifiques spécifique spezifische específicos específicas específico "
    "specifici specifiche detailed détaillés particular частные конкретные",
    other="other further additional autres weitere otros outras outros altri miscellaneous "
    "дополнительные",
)
#: A part's name that needs no other word.
ALONE = _map(
    summary="summary résumé zusammenfassung resumen resumo",
    strengths="strengths",
    weaknesses="weaknesses",
    typos="typos typographical",
)
#: A kind that names a part by itself: "Major", "Minor:".
SOLO = _set("major minor general specific majeur mineur majeurs mineurs")
SECTION_NOUN = _set(
    "comments comment concerns concern issues issue points point remarks remark revisions "
    "questions suggestions corrections observations criticisms errors changes problems "
    "commentaires remarques critiques anmerkungen kommentare kritikpunkte punkte comentarios "
    "observaciones comentários observações commenti osservazioni assessment impression "
    "evaluation essential замечания комментарии вопросы"
)

#: A line that ends a letter, whole but for its punctuation.
CLOSING = frozenset(
    said.casefold()
    for said in (
        "yours sincerely", "yours faithfully", "yours truly", "sincerely", "sincerely yours",
        "yours", "kind regards", "best regards", "warm regards", "with kind regards",
        "with best regards", "with kindest regards", "kindest regards", "with regards",
        "regards", "best wishes", "with best wishes", "all the best", "respectfully",
        "cordially", "best", "many thanks", "with thanks", "cordialement",
        "bien cordialement", "sincères salutations", "salutations distinguées",
        "bien à vous", "respectueusement", "mit freundlichen grüßen",
        "mit freundlichen grüssen", "freundliche grüße", "mit besten grüßen", "beste grüße",
        "viele grüße", "hochachtungsvoll", "atentamente", "saludos cordiales",
        "un cordial saludo", "un saludo", "cordialmente", "saludos", "atenciosamente",
        "com os melhores cumprimentos", "melhores cumprimentos", "cordiais saudações",
        "cordiali saluti", "distinti saluti", "un cordiale saluto", "с уважением",
        "с наилучшими пожеланиями", "敬具", "草々", "此致", "敬礼", "此致敬礼", "祝好",
        "顺颂时祺", "감사합니다", "안녕히 계십시오",
    )
)  # fmt: skip
#: A longer sentence that closes a letter, by how it starts.
CLOSING_STARTS = (
    "veuillez agréer", "je vous prie d'agréer", "nous vous prions d'agréer",
    "je vous prie d’agréer", "nous vous prions d’agréer", "よろしくお願い", "何卒よろしく",
    "どうぞよろしく",
)  # fmt: skip
GREETING = re.compile(
    r"\s*(?:dear|hello|hi|cher|chère|chers|chères|madame|monsieur|sehr geehrte|liebe|estimad|"
    r"prezad|car[oai]|gentil[ei]|egregi|spettabile|уважаем|尊敬|親愛|拝啓|亲爱|친애하는|존경하는)",
    re.IGNORECASE,
)

#: A word that names a point, before its number: "Comment 3:", "Q3."
POINT_WORD = _set(
    "comment comments point question query remark issue concern item suggestion critique "
    "commentaire remarque kommentar anmerkung punkt frage kritikpunkt comentario punto pregunta "
    "observación comentário ponto pergunta observação commento domanda osservazione комментарий "
    "замечание вопрос пункт"
)
POINT_WORD_CJK = (
    "コメント|ご?指摘(?:事項)?|質問|問題点?|意見|意见|问题|评论|評論|의견|질문|코멘트|지적(?:사항)?"
)

#: The last word of a line whose next one goes on with a number, or with a name.
GOES_ON = _set(
    "figure figures fig table tables tableau line lines page pages section sections equation "
    "reference references ref step phase type grade model appendix box chapter arm group level "
    "day week month year visit version part item abbildung tabelle seite zeile figura tabla "
    "tabela tabella página pagina línea linha riga ligne "
    "of in the a an and or to by with from at for than is was are were be been vs versus about "
    "between under over that as on de la le les et dans par pour avec der die das und von mit im "
    "del el los las en y con por e o da do di il lo gli"
)

#: A place in the paper, which a remark in a list without numbers starts with: "Page 3, line 12".
PLACE = re.compile(
    r"[\s>*_-]*(?:pages?|pp?\.?|pg\.?|lines?|ln?\.?|fig(?:ure|\.)?|table|section|lignes?|seite|zeile|"
    r"abbildung|tabelle|página|línea|linha|pagina|riga|figura|tab(?:la|ela|ella)|tableau)"
    r"\s*[0-9]",
    re.IGNORECASE,
)

# ------------------------------------------------------------ Japanese, Chinese and Korean

_CJK_NUMBER = r"(?:[0-9]{1,2}|[一二三四五六七八九十]|[①-⑨])"
_CJK_REVIEWER = (
    "査読者|査読委員|審査員|審査委員|レビューアー?|レビュワー|レビュアー|レフェリー|"
    "审稿人|審稿人|审稿专家|審稿專家|评审专家|評審專家|评审人|評審人|审阅人|審閱人|评阅人|"
    "심사위원|심사자|리뷰어|검토자"
)
_CJK_EDITOR = (
    "担当編集(?:委員|者)|編集委員長?|編集者|編集長|編集部|编辑部|编辑|編輯部|編輯|主编|主編|"
    "编委|編委|责任编辑|편집위원장?|편집장|편집자|편집부"
)
_CJK_JOIN = r"(?:(?:からの|より|から|の|的|先生|様|님|의)\s*)*"
_CJK_REPORT = (
    r"(?:(?:コメント|ご?意見|意见|ご?指摘(?:事項)?|評価|评语|評語|评论|評論|报告|報告|"
    r"審査(?:報告|結果)?|의견|코멘트|심사평|심사의견)\s*)*"
)
_CJK_END = r"(?:\([^()]{0,80}\)\s*)?(?P<end>:|$)"
CJK_REVIEWER = re.compile(
    rf"(?P<who>(?:第\s*)?(?P<before>{_CJK_NUMBER})?\s*(?:位|人目の|番目の)?\s*(?:{_CJK_REVIEWER})"
    rf"\s*#?\s*(?P<after>{_CJK_NUMBER}|[A-H](?![A-Za-z]))?)\s*{_CJK_JOIN}{_CJK_REPORT}{_CJK_END}"
)
CJK_EDITOR = re.compile(rf"(?P<who>{_CJK_EDITOR})\s*{_CJK_JOIN}{_CJK_REPORT}{_CJK_END}")
CJK_GENERAL = re.compile(
    r"(?:审稿意见|審稿意見|评审意见|評審意見|査読(?:コメント|結果|意見)|审查意见|심사\s*(?:의견|결과)|"
    rf"コメント|意见|意見)\s*{_CJK_END}"
)
_CJK_NOUN = (
    "(?:コメント|意見|意见|指摘(?:事項)?|問題点?|问题|点|事項|评论|評論|의견|지적(?:사항)?|문제점?|"
    "사항|코멘트)"
)
CJK_SECTION = tuple(
    (
        kind,
        re.compile(
            rf"(?P<who>(?:{said})\s*(?:的な|的|な|の|인|한)?\s*{_CJK_NOUN})\s*{_CJK_END}"
        ),
    )
    for kind, said in (
        ("major", "主要|重大|大きな|メジャー|重要|주요|중대"),
        ("minor", "次要|軽微|轻微|小さな|細かい|マイナー|细节|사소|경미|부차적"),
        ("general", "全体的?|総合|总体|總體|一般|整体|일반적|전반적"),
        ("specific", "個別|具体|具體|詳細|구체적|세부"),
    )
)
CJK_DIGITS = {
    **{word: at for at, word in enumerate("一二三四五六七八九十", 1)},
    **{chr(ord("①") + at): at + 1 for at in range(20)},
    **{chr(ord("⑴") + at): at + 1 for at in range(20)},
}


def cjk_number(said: str) -> int | None:
    """The number that `said` writes, in digits, in a circle, or as a Chinese numeral up to 99."""
    if said.isascii() and said.isdigit():
        return int(said)
    if said in CJK_DIGITS:
        return CJK_DIGITS[said]
    tens, ten, ones = said.partition("十")
    if not ten or any(part and part not in CJK_DIGITS for part in (tens, ones)):
        return None
    return CJK_DIGITS.get(tens, 1) * 10 + CJK_DIGITS.get(ones, 0)


_ROMAN = re.compile(r"(x{0,3})(ix|iv|v?i{0,3})", re.IGNORECASE)


def roman(said: str) -> int | None:
    """The number that the Roman numeral `said` writes, up to 39, or None where it is none."""
    found = _ROMAN.fullmatch(said)
    if not said or found is None:
        return None
    ones = found[2].casefold()
    counted = {"ix": 9, "iv": 4}.get(ones, 5 * ones.count("v") + ones.count("i"))
    return 10 * len(found[1]) + counted
