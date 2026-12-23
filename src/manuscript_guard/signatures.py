"""Whether a name signs as a person or as a model (DESIGN.md, "Only a person can sign an
attestation").

Several records are a person's word: that they read a source, that a passage supports a
sentence, that a method is taken, that a topic is left out. A model may draft each and may
sign none, so each place asks `names_a_model` of the name it was given.

The names of models are words people bear. Claude is a given name and a family name; Mistral,
Sonnet, Fable, Llama and Bot are family names; "A.I." are Ana Isabel's initials, LLM is a degree in
law, and an assistant may be a professor. So a name that holds such a word is read by the
words beside it: with another name it is a person's, and alone, with a number or beside a
product's word it is a model's (Basile, 2026-12-24).

**Refusing a real co-author's signature is the worse failure.** Anyone setting out to sign as
a model can write any name at all. This guards against the careless case, not the determined
one, and it should not insult people to do that job. What it cannot tell is in Known gaps: a
product this has no word for ("Claude Aurora") reads as a surname.
"""

from __future__ import annotations

import re
import unicodedata
from typing import NamedTuple

#: The agent tools the plugin runs in, and the models they run (round 1 of #374), that nobody
#: is called. Meta is a given name, and Meta Llama is not somebody's.
_NOBODY_S = (
    r"\b(?:gpt|chatgpt|o[1-4]|copilot|codex|opus|haiku|mythos|anthropic|openai|deepseek|qwen|grok|"
    r"llm|meta[\s-]+llama)\b"
)
#: Those that are people's names as well.
_BORNE = frozenset({"claude", "gemini", "llama", "mistral", "sonnet", "fable", "bot"})
#: The one that refused nobody before 2026-12-24, which `_bears_fable` reads.
_FABLE = re.compile(r"\bfable\b", re.IGNORECASE)
#: Standalone words only, "an assistant" and "a bot", and never as part of a name.
_ROLE = r"(?<![\w-])(?:assistant|artificial\s+intelligence)(?![\w-])"
#: The acronym is case-sensitive, which is the whole point: AI is a machine, Ai is a name.
_ACRONYM = r"(?-i:(?<![\w-])A\.?I\.?(?![\w.-]))"
#: A word of a model or a program that no person's name explains.
_NEVER_A_NAME = re.compile(rf"{_NOBODY_S}|{_ROLE}|{_ACRONYM}", re.IGNORECASE)
#: Any word a model or a program goes by. A name that holds none is a person's.
MODEL_WORDS = re.compile(
    rf"{_NEVER_A_NAME.pattern}|\b(?:claude|gemini|llama|mistral|sonnet|fable)\b"
    r"|(?<![\w-])bot(?![\w-])",
    re.IGNORECASE,
)

#: What stands beside a model's name and is no surname.
_BESIDE_A_MODEL = frozenset({
    # The families, sizes and editions a model is sold in.
    "instant", "pro", "max", "plus", "ultra", "flash", "lite", "nano",
    "mini", "tiny", "small", "medium", "large", "turbo", "next", "preview", "beta",
    "experimental", "exp", "latest", "advanced", "live", "deep", "think", "thinking", "vision",
    "embed", "embedding", "ocr", "instruct", "guard", "scout", "maverick", "behemoth", "nemo",
    "nemotron", "saba", "vibe", "robotics", "codestral", "devstral", "magistral", "ministral",
    "mixtral", "pixtral", "voxtral", "hermes", "dolphin",
    # The products it comes in, and who sells or serves it.
    "code", "cc", "desktop", "cowork", "design", "docs", "tag", "ship", "platform", "console",
    "app", "web", "cli", "api", "sdk", "chat", "studio", "cloud", "computer", "workspace",
    "enterprise", "education", "science", "security", "discord", "slack", "telegram", "amazon",
    "aws", "azure", "bedrock", "cursor", "deepmind", "github", "google", "groq", "huggingface",
    "meta", "microsoft", "nvidia", "ollama", "openrouter", "perplexity", "vertex", "xai",
    # The part an agent plays.
    "agent", "agents", "subagent", "assist", "chatbot", "robot", "model", "models", "system",
    "session", "tool", "helper", "worker", "team", "analyst", "auditor", "author", "checker",
    "editor", "methodologist", "planner", "reader", "researcher", "research", "review",
    "reviewer", "scientist", "specialist", "statistician", "writer", "clinician", "coder",
    "coordinator", "critic", "extractor", "judge", "librarian", "orchestrator", "screener",
    "verifier", "citation", "literature", "manuscript",
    # What joins it to the person it worked for, says what it did, or holds a person's place.
    "with", "for", "by", "via", "using", "from", "the", "my", "our", "your", "of", "behalf",
    "assisted", "checked", "draft", "drafted", "generated", "judged", "reviewed", "signed",
    "written", "none", "pending", "tbd", "unknown",
    # Artificial intelligence, in Chinese, Japanese and Korean.
    "人工智能", "人工智慧", "人工知能", "인공지능",
})  # fmt: skip
#: Those that are given names as well: before a surname, as in Max Claude, where "Claude Max" is
#: what a model is sold in.
_GIVEN_NAMES = frozenset({
    "deep", "hermes", "live", "maverick", "max", "meta", "mini", "nemo", "saba", "scout",
})  # fmt: skip
#: AI in French, Spanish, Italian and Portuguese, in German and Dutch, in Russian, in Ukrainian.
#: They are initials too, so only beside a model's word, and in capitals: Ia and Ki are names.
_ACRONYMS = frozenset({"IA", "KI", "\u0418\u0418", "\u0428\u0406"})
#: The small words of a surname, which keep no capital.
_PARTICLES = frozenset({
    "af", "al", "av", "da", "dal", "das", "de", "del", "della", "den", "der", "des", "di", "do",
    "dos", "du", "el", "ibn", "la", "le", "les", "ten", "ter", "van", "von", "zu", "zum", "zur",
})  # fmt: skip

#: Initials that spell the acronym. They need their points: "Caplan AI" is written as
#: "Perplexity AI" is.
_INITIALS_A_I = re.compile(r"(?<!\w)A\.\s*I\.?(?![\w.-])")
#: The same of the other acronyms: Claude I.A. is no more a person's than A.I. Claude.
_INITIALS_I_A = re.compile(r"(?<!\w)(?:I\.\s*A|K\.\s*I)\.?(?![\w.-])")
#: The one title that holds a program's word and stands before a name.
_PROFESSOR = re.compile(r"\bassistant\s+prof(?:essor\b|\.|\b)", re.IGNORECASE)
_LAW_DEGREE = "LLM"
_ASSISTANT = re.compile(r"\bassistant\b", re.IGNORECASE)
#: Before "assistant", a word that says one was used, or that it is a program.
_USED = re.compile(
    r"\b(?:with|via|by|through|using|an?|the|my|our|his|her|their|its|automated|chat|code|coding|"
    r"digital|language|virtual)\b.*\bassistant\b",
    re.IGNORECASE,
)

_WORD = re.compile(r"[^\W_]+(?:['’][^\W_]+)*")
_NUMBER = re.compile(r"[\d_]")
#: What a model's name is followed by, and a year or an identifier is not.
_VERSION = re.compile(r"v?\d{1,2}", re.IGNORECASE)
#: An e-mail address, with the brackets it stands in.
_ADDRESS = re.compile(r"[<(]?(?<![\w.+-])[\w.+-]+@[\w-]+(?:\.[\w-]+)+[>)]?")
#: What sets two names apart: any mark a name does not hold, the end of a line, a tab, a dash with
#: space around it, and "and". A comma does too, and is read after these (`_given_name_first`).
_APART = re.compile(
    r"([^\w\s.,'’‐‑-]+|[\t\n\v\f\r\x1c-\x1e\x85\u2028\u2029]|"
    r"\s-+\s|\s(?:and|et|und|y)\s)",
    re.IGNORECASE,
)


class _Words(NamedTuple):
    """The words of a name: those of two letters or more, initials with their points, and
    those a model has too."""

    whole: int
    initials: int
    borne: int


class _Part(NamedTuple):
    """A name or a title a signature sets apart: the mark before it, and what it follows."""

    text: str
    mark: str
    follows: str


def names_a_model(name: str) -> bool:
    """Whether `name` signs as a model or a program does, and not as a person.

    Every part of it that holds a model's word has to read as a person's name or as the title
    of the person named before it. A name that holds no such word is a person's. An address is no
    name, and is read only for a word the name beside it does not bear."""
    if not MODEL_WORDS.search(name):
        return False
    signed = _ADDRESS.sub(" ", name)
    borne = _model_words(signed)
    return _signs_as_a_model(signed) or any(
        not _model_words(address) <= borne and _signs_as_a_model(address)
        for address in _ADDRESS.findall(name)
    )


def _model_words(text: str) -> frozenset[str]:
    return frozenset(word.casefold() for word in MODEL_WORDS.findall(text))


def _signs_as_a_model(text: str) -> bool:
    return any(
        MODEL_WORDS.search(part.text) and not _is_a_person_s(part.text) and not _is_a_title(part)
        for part in _parts(text)
    )


def _parts(name: str) -> list[_Part]:
    """The names and titles of a signature, accents taken off. A comma at the end of a line is
    that comma, and no more."""
    decomposed = unicodedata.normalize("NFD", re.sub(r",\s+", ", ", name))
    bare = "".join(char for char in decomposed if unicodedata.category(char) != "Mn")
    plain = unicodedata.normalize("NFC", bare)
    marks = ["", *_APART.split(plain)]
    parts: list[_Part] = []
    before = ""
    for mark, stretch in zip(marks[::2], marks[1::2], strict=True):
        said = _given_name_first([one.strip() for one in stretch.split(",") if one.strip()])
        if not said:
            continue
        parts.append(_Part(said[0], mark, before))
        parts += [_Part(one, ",", said[0]) for one in said[1:]]
        before = said[0]
    return parts


def _given_name_first(parts: list[str]) -> list[str]:
    """`["Bernard", "Claude", "MD"]` as `["Claude Bernard", "MD"]`: a family name of one word
    and what it was written before. Two words before the comma are a whole name, and what
    follows is somebody else or a title."""
    if len(parts) < 2:
        return parts
    words = parts[0].split()
    family = [word for word in words if word.casefold() not in _PARTICLES] or words
    given, *others = parts[1].split()
    if (
        len(family) == 1
        and _has_a_capital(family[0])
        and _has_a_capital(given)
        and all(len(other.rstrip(".")) == 1 for other in others)
    ):
        return [f"{parts[1]} {parts[0]}", *parts[2:]]
    return parts


def _has_a_capital(word: str) -> bool:
    """Whether a word starts as a name does. A script without capitals has none to miss."""
    return not word[0].islower()


def _read(part: str) -> _Words | None:
    """The words of a stretch that reads as a name, or None where one of them does not. Ai is
    a name, as in Ai Tanaka, and "Claude Ai" is the machine's with one capital."""
    if _NUMBER.search(part) or _NEVER_A_NAME.search(part):
        return None
    a_model_s = bool(MODEL_WORDS.search(part))
    whole = initials = borne = 0
    found = list(_WORD.finditer(part))
    for word, ends, last in ((one[0], one.end(), one is found[-1]) for one in found):
        folded = word.casefold()
        if folded in _PARTICLES and not _has_a_capital(word):
            continue
        if not _has_a_capital(word) or (a_model_s and (folded == "ai" or word in _ACRONYMS)):
            return None
        if not _may_be_a_name(word, before=not borne and not last):
            return None
        if folded in _BORNE:
            borne += 1
        elif len(word) > 1 or not word.isupper():
            whole += 1
        elif part.startswith(".", ends):
            initials += 1
    return _Words(whole, initials, borne)


def _may_be_a_name(word: str, *, before: bool) -> bool:
    """Whether a word beside a model's may be a person's: none of a model's own, and nobody's
    possessive. Some of a model's own are given names, where they stand `before` it."""
    folded = word.casefold()
    return not folded.endswith(("'s", "’s")) and (
        folded not in _BESIDE_A_MODEL or (before and folded in _GIVEN_NAMES)
    )


def _bears_fable(part: str) -> bool:
    """Whether the word before Fable, or the one after it, is a name. No list held Fable
    before 2026-12-24, so nobody who bears it may be refused for a capital, a point or a word
    elsewhere in the signature, as the others are (round 1 of #1247)."""
    words = ["", *(found[0] for found in _WORD.finditer(part)), ""]
    at = next(place for place, word in enumerate(words) if _FABLE.search(word))
    after = words[at + 1]
    return not _VERSION.fullmatch(after) and any(
        word
        and not _NUMBER.search(word)
        and not _FABLE.search(word)
        and (before or word not in _ACRONYMS)
        and _may_be_a_name(word, before=before)
        for word, before in ((words[at - 1], True), (after, False))
    )


def _is_a_person_s(part: str) -> bool:
    """Whether a stretch that holds a model's word is a person's name: another name stands
    beside the word, or initials beside a family name that is one."""
    untitled = _PROFESSOR.sub(" ", part)
    name, acronym = _INITIALS_A_I.subn(" ", untitled)
    if _FABLE.search(name) and not MODEL_WORDS.search(_FABLE.sub(" ", name)):
        return _bears_fable(name)
    name, elsewhere = _INITIALS_I_A.subn(" ", name)
    words = _read(name)
    return words is not None and bool(
        words.whole or (words.initials and words.borne and not acronym and not elsewhere)
    )


def _is_a_full_name(part: str) -> bool:
    """Whether a stretch is a given name, or its initials, and a family name."""
    words = _read(_INITIALS_A_I.sub("A. J.", _PROFESSOR.sub(" ", part)))
    return words is not None and words.whole > 0 and sum(words) > 1


def _is_a_title(part: _Part) -> bool:
    """Whether a part is what the person named before it is: a degree in law after a comma,
    or a job after a comma or in brackets, with no program's word in it. After any other
    mark, "Ada Example + LLM", it is somebody else."""
    if not part.mark.endswith((",", "(")) or not _is_a_full_name(part.follows):
        return False
    if part.text == _LAW_DEGREE:
        return part.mark == ","
    job = _PROFESSOR.sub(" ", part.text)
    return not (
        _USED.search(job)
        or MODEL_WORDS.search(_ASSISTANT.sub(" ", job))
        or _INITIALS_I_A.search(job)
        or _ACRONYMS.intersection(_WORD.findall(job))
    )


__all__ = ["MODEL_WORDS", "names_a_model"]
