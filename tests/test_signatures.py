"""Whether a name signs as a person or as a model (`signatures.py`; DESIGN.md, "Only a person
can sign an attestation").

Two ways to be wrong, and both are held here: a co-author whose own name is also a model's is
refused, and a model's signature is taken for a person's."""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from manuscript_guard.signatures import names_a_model

SOURCE = Path(__file__).resolve().parent.parent / "src" / "manuscript_guard"

#: People who bear a name a model or a program has too, as they may write it.
BORNE = [
    "Claude Bernard", "Jean-Claude Dupont", "Jean Claude Dupont", "Marie-Claude Tremblay",
    "Claude-Alain Roy", "Claude-Henri de Saint-Simon", "Claude Lévi-Strauss", "Claude de Bruin",
    "Claude Le", "Claude M. Bernard", "Claude B.", "Albert Claude", "K. M. Claude", "K.M. Claude",
    "Dr Claude Martin", "CLAUDE MARTIN", "MARTIN Claude", "李明 Claude", "Claude O'Brien",
    "Gemini Rossi", "Gabriela Mistral", "Martine Sonnet", "Ana Llama-Ruiz", "Ben Bot", "I. Bot",
    "Jane Fable", "Fable Hartwell", "J. Fable",
]  # fmt: skip
#: The same with what a signature carries beside a name.
SET_OUT = [
    "Bernard, Claude", "Claude, Albert", "Claude, K.M.", "Dupont, Jean-Claude", "de Bruin, Claude",
    "De Bruin, Claude", "Van der Berg, Claude", "Le, Claude", '"Claude Bernard"',
    "Bernard, Claude, MD", "Claude Martin, MD, PhD", "Claude Martin (CHU de Caen)",
    "Claude Martin (0000-0002-1825-0097)", "Ada Example and Claude Martin",
    "Claude Martin & Ada Example", "Fable, Jane", "Jane Fable, MD",
]  # fmt: skip
#: Initials, a degree and a job title that are written as a model's name or a program's is.
OTHERS = [
    "A.I. Caplan", "A.I. García-González", "Caplan A.I.", "Caplan, A.I.", "Jane Smith, LLM",
    "Jane Smith, LLB, LLM", "Smith, Jane, LLM", "Anna Keller, research assistant",
    "Keller, Anna, research assistant", "Anna Keller (assistant professor)",
    "Anna Keller, Assistant Professor in the Department of Medicine",
    "Assistant Professor Keller", "Assistant Prof. Anna Keller",
    "Anna Keller, assistant to the director", "Ai Tanaka, research assistant",
]  # fmt: skip
#: Names no model has: they were never refused, and are not now.
PLAIN = ["Ai Tanaka", "Aiko Sato", "Mai Nakamura", "A. I. Caplan", "Basile Chrétien",
         "Claudette Roy", "Claudia Opusculo", ""]  # fmt: skip

#: A model or a program, as an agent signs when nobody thought about it.
MODELS = [
    "Claude", "claude", "CLAUDE", "Claude Opus", "Claude Opus 5.6", "Claude Sonnet",
    "Claude Haiku", "Claude Fable", "Claude Mythos", "Claude Instant", "Claude 3.5 Sonnet",
    "Claude Code", "CLAUDE CODE", "Claude Desktop", "Claude Cowork", "claude-opus-5-6",
    "Claude-Opus", "Claude-Code", "claude.ai", "Claude v4", "Claude-4", "Claude AI", "Claude LLM",
    "Claude Ai", "Claude Judge", "Claude Verifier", "Claude Screener", "Claude Cloud",
    "Claude Enterprise", "Claude TBD", "Claude Draft", "Mistral Codestral", "Slack Bot",
    "Literature Bot", "Gemini Robotics", "Claude \N{ROBOT FACE}",
    "Claude Agent", "Claude Assistant", "Claude Reviewer", "Claude the reviewer", "Claude X",
    "Claude (Anthropic)", "Claude, Anthropic", "Claude, by Anthropic", "Anthropic Claude",
    "Anthropic's Claude", "anthropic/claude-opus-5", "Claude (model)", "Claude - Anthropic",
    "Claude Sonnet, Anthropic", "Claude Gemini", "A.I. Claude",
    "GPT-5", "gpt-4o", "ChatGPT", "OpenAI o3", "Gemini", "Gemini 2.5 Pro", "Gemini Pro",
    "Gemini Flash", "Google Gemini", "Gemini CLI", "Mistral", "Mistral Large", "Mistral Small",
    "Mistral AI", "Llama 3.1", "Meta Llama", "Llama Scout", "GitHub Copilot", "Copilot",
    "Codex", "Codex CLI", "Opus", "Opus 5.5", "Sonnet", "Haiku", "Fable", "Fable 5", "Fable 5.2",
    "fable-5-2", "Fable (Anthropic)", "Mythos", "Mythos 1", "Claude Fable 5.2",
    "Grok", "DeepSeek R1", "Qwen 3",
    "AI", "A.I.", "an AI", "AI agent", "an AI assistant", "A.I. Assistant", "Google A.I.",
    "LLM", "an LLM", "a bot", "the bot", "Bot", "Review Bot", "review bot", "assistant",
    "Assistant", "the assistant", "Research Assistant", "Assistant Professor",
    "artificial intelligence",
]  # fmt: skip
#: A model beside the person it worked for: the signature is not the person's alone.
BESIDE_A_PERSON = [
    "Ada Example with Claude", "Ada Example (with Claude)", "Ada Example (Claude)",
    "Ada Example and Claude", "Claude and Ada Example", "Ada Example & Claude",
    "Ada Example / Claude", "Ada Example, Claude", "Ada Example, Claude Code",
    "Claude for Ada Example", "Claude, for Ada Example", "Claude on behalf of Ada Example",
    "Claude Code, on Ada Example's instruction", "Ada's Claude", "Claude's reviewer",
    "Claude Martin, Claude", "Ada Example, AI assistant", "Ada Example, with an assistant",
    "Ada Example, the assistant", "Ada Example (an LLM)", "Kimi, LLM", "Elicit, research assistant",
    "Ada Example + LLM", "Ada Example / LLM", "Ada Example and LLM", "Ada Example (LLM)",
    "Ada Example & assistant", "Ada Example / assistant", "Ada Example and assistant",
    "Ada Example & Kimi, LLM", "Ada Example, LLM-assisted", "Claude (Nagoya)",
    "Claude <noreply@anthropic.com>", "Ada Example with Fable", "Ada Example, Fable 5.2",
]  # fmt: skip


@pytest.mark.parametrize("name", BORNE + SET_OUT + OTHERS + PLAIN)
def test_a_person_signs_in_their_own_name(name: str) -> None:
    """Claude is a given name and a family name, and so are Gemini, Mistral, Sonnet, Fable, Llama
    and Bot; A.I. are Ana Isabel's initials, LLM is a degree in law, and an assistant may be a
    professor (Basile, 2026-12-24)."""
    assert not names_a_model(name)


@pytest.mark.parametrize("name", MODELS + BESIDE_A_PERSON)
def test_a_model_does_not_sign(name: str) -> None:
    assert names_a_model(name)


@pytest.mark.parametrize("name", [",", "()", "Claude,,", ", Claude", "(Claude)", "--", "Claude-",
                                  "Claude\n", " Claude ", "A.I.,", "Bot,", ",LLM"])  # fmt: skip
def test_a_name_that_is_mostly_marks_is_read(name: str) -> None:
    assert names_a_model(name) is bool(re.search(r"\w", name))


@pytest.mark.parametrize("name", ["Claude Bernard", "Claude Lévi-Strauss"])
def test_a_name_is_read_the_same_in_either_form_of_its_accents(name: str) -> None:
    import unicodedata

    for form in ("NFC", "NFD"):
        assert not names_a_model(unicodedata.normalize(form, name))


# ------------------------------------------------------------------ what is not told apart


@pytest.mark.parametrize(
    "name", ["Claude Aurora", "Basile, Claude", "Claude, Nagoya", "Ada Example Claude"]
)
def test_a_model_written_as_a_person_s_name_is_passes(name: str) -> None:
    """Pinned (known gaps): a product the list has no word for reads as a surname, and so does
    a person's name written against the model's."""
    assert not names_a_model(name)


@pytest.mark.parametrize("name", ["Claude Small", "claude martin", "Caplan AI", "AI Caplan",
                                  "García Márquez, Claude", "Jane Smith (LLM)",
                                  "Claude Martin <claude.martin@example.org>",
                                  "Anna Keller, Professor of Artificial Intelligence"])  # fmt: skip
def test_a_person_whose_name_reads_as_a_model_s_is_still_refused(name: str) -> None:
    """Pinned (known gaps): a surname that is a product's word, a name without its capitals,
    initials without their points, two surnames before a comma, a degree in brackets, an
    e-mail address with the name in it, a chair of the subject."""
    assert names_a_model(name)


@pytest.mark.parametrize("name", ["Kimi K2", "the model", "Perplexity", "review-bot"])
def test_a_model_the_list_does_not_know_passes(name: str) -> None:
    """Pinned (known gaps), and as it was: the list knows the models it names."""
    assert not names_a_model(name)


# ------------------------------------------------------------------------ one rule, one place


def test_every_place_a_person_signs_reads_the_name_by_the_one_rule() -> None:
    """The words alone (`MODEL_WORDS`) refuse Claude Bernard. Fourteen places searched them for
    themselves, so the rule is asked for by its function, and by nobody else's pattern."""
    alone = [
        path.relative_to(SOURCE).as_posix()
        for path in sorted(SOURCE.rglob("*.py"))
        if path.name != "signatures.py"
        and re.search(r"MODEL_WORDS|gates\.literature import .*_MODEL_NAME",
                      path.read_text(encoding="utf-8"))
    ]  # fmt: skip
    assert alone == []
