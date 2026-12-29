"""Writes quiz questions and flashcards from the user's own passages.

One request to the model has to fit Groq's free tier, which allows 8,000 tokens
a minute and counts the longest reply asked for as well as the prompt.
"""

from __future__ import annotations

import json
import random
from typing import List, Optional, Sequence

from llama_index.core import Settings
from llama_index.core.llms import ChatMessage
from llama_index.core.schema import BaseNode

from app.config import settings
from app.models.schemas import Flashcard, QuizQuestion
from app.services import local_model
from app.services.rag_service import RAGService, brief_thinking, to_source

PASSAGE_CHARACTERS = 11_000  # about 3,000 tokens
REPLY_TOKENS = 3_000
TOPIC_PASSAGES = 8
# Headings and page numbers alone give nothing to ask about.
SHORT_PASSAGE = 80

RULES = """\
Use only the passages. Each {item} must make sense to someone who can't see them, so never
write "the passage" or "the author". Test ideas, definitions and facts worth learning, not
page numbers, names of files or who wrote the notes. Spread the {item}s over the passages.
Some passages were read from scans and contain misspelt words: write the correct spelling,
and skip any part you can't make out. "passage" is the number of the passage used."""

QUIZ_PROMPT = """\
Write {count} multiple-choice questions for a student revising for an exam.
Each has one correct answer and three wrong ones. The wrong ones must be believable, clearly
wrong according to the passage, and about as long as the correct one. The answers are
shuffled later, so don't refer to them by letter or position, or use "all of the above".
"explanation" says in one or two sentences why the correct answer is right.
"""

FLASHCARD_PROMPT = """\
Write {count} flashcards for a student revising for an exam.
"front" is a short question or a term. "back" is the answer, in at most 40 words.
"""

QUIZ_FIELDS = ("question", "correct", "wrong_1", "wrong_2", "wrong_3", "explanation")
FLASHCARD_FIELDS = ("front", "back")


class QuizError(Exception):
    """The model's reply had nothing usable in it."""


class QuizService:
    def __init__(self, rag: RAGService) -> None:
        self._rag = rag

    async def write_quiz(
        self, count: int, topic: str = "", documents: Optional[Sequence[str]] = None
    ) -> List[QuizQuestion]:
        passages = await self._rag.sample_passages(
            _budget()[0], SHORT_PASSAGE, topic, TOPIC_PASSAGES, documents
        )
        prompt = QUIZ_PROMPT.format(count=count) + RULES.format(item="question")
        questions = []
        for item, node in await self._write(prompt, QUIZ_FIELDS, topic, passages):
            options = [item["correct"], item["wrong_1"], item["wrong_2"], item["wrong_3"]]
            if len({option.casefold() for option in options}) < 4:
                continue
            random.shuffle(options)
            questions.append(
                QuizQuestion(
                    question=item["question"],
                    options=options,
                    answer=options.index(item["correct"]),
                    explanation=item["explanation"],
                    source=to_source(node),
                )
            )
        return _some(questions[:count])

    async def write_flashcards(
        self, count: int, topic: str = "", documents: Optional[Sequence[str]] = None
    ) -> List[Flashcard]:
        passages = await self._rag.sample_passages(
            _budget()[0], SHORT_PASSAGE, topic, TOPIC_PASSAGES, documents
        )
        prompt = FLASHCARD_PROMPT.format(count=count) + RULES.format(item="flashcard")
        cards = [
            Flashcard(front=item["front"], back=item["back"], source=to_source(node))
            for item, node in await self._write(prompt, FLASHCARD_FIELDS, topic, passages)
        ]
        return _some(cards[:count])

    async def _write(
        self, prompt: str, fields: Sequence[str], topic: str, passages: List[BaseNode]
    ) -> List[tuple[dict, BaseNode]]:
        """Ask the model for items, and pair each complete one with its passage."""
        if topic:
            prompt += f"\nKeep to this topic: {topic}"
        text = "\n\n".join(
            f"[Passage {number}]\n{node.get_content()}"
            for number, node in enumerate(passages, start=1)
        )
        options = {
            "max_completion_tokens": _budget()[1],
            "response_format": _format(fields),
            **brief_thinking(),
        }
        response = await Settings.llm.achat(
            [ChatMessage(role="system", content=prompt), ChatMessage(role="user", content=text)],
            **options,
        )
        try:
            items = json.loads(response.message.content or "")["items"]
        except (ValueError, KeyError, TypeError) as e:  # e.g. cut off at the token limit
            raise QuizError from e
        return [
            (item, passages[item["passage"] - 1])
            for item in items
            if all(item[field].strip() for field in fields)
            and 1 <= item["passage"] <= len(passages)
        ]


def _budget() -> tuple[int, int]:
    """Characters of passages and tokens of reply, which are less for a small model at home."""
    window = local_model.window() if settings.local_model_url else None
    if window is None:
        return PASSAGE_CHARACTERS, REPLY_TOKENS
    reply = min(REPLY_TOKENS, window // 3)
    # 700 tokens for the instructions, and 3 characters a token to be on the safe side.
    return max(1_000, min(PASSAGE_CHARACTERS, (window - reply - 700) * 3)), reply


def _some(items: list) -> list:
    if not items:
        raise QuizError
    return items


def _format(fields: Sequence[str]) -> dict:
    """A strict JSON format, shared by Groq, llama.cpp and vLLM. The reply always fits it."""
    item = {
        "type": "object",
        "properties": {**{field: {"type": "string"} for field in fields}, "passage": {"type": "integer"}},
        "required": [*fields, "passage"],
        "additionalProperties": False,
    }
    schema = {
        "type": "object",
        "properties": {"items": {"type": "array", "items": item}},
        "required": ["items"],
        "additionalProperties": False,
    }
    return {
        "type": "json_schema",
        "json_schema": {"name": "study_items", "strict": True, "schema": schema},
    }
