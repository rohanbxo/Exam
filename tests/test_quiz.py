"""Quiz and flashcards, with a stand-in for the model's reply."""

import asyncio
import json
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from llama_index.core import Settings

from app.main import app
from app.services.quiz_service import QuizError, QuizService
from app.utils.document_processor import Page
from tests.test_retrieval import service  # noqa: F401  (fixture)

QUESTION = {
    "question": "What do mitochondria produce?",
    "correct": "ATP",
    "wrong_1": "Starch",
    "wrong_2": "DNA",
    "wrong_3": "Lipids",
    "explanation": "Respiration in mitochondria makes ATP.",
    "passage": 1,
}


@pytest.fixture
def model(monkeypatch):
    """Replies with `model.items`, and keeps the prompt it was sent."""

    class Model:
        items: list = []
        reply = None
        error = None

        async def achat(self, messages, **options):
            self.prompt = "\n".join(m.content for m in messages)
            self.options = options
            if self.error:
                raise self.error
            content = self.reply or json.dumps({"items": self.items})
            return SimpleNamespace(message=SimpleNamespace(content=content))

    model = Model()
    monkeypatch.setattr(Settings, "_llm", model)
    return model


@pytest.fixture
def quiz(service):  # noqa: F811
    service.add_pages([Page("Mitochondria produce ATP. " * 5, 7)], "bio.pdf")
    return QuizService(service)


def test_the_marked_answer_is_the_correct_one_after_shuffling(quiz, model):
    model.items = [QUESTION] * 10

    questions = asyncio.run(quiz.write_quiz(10))

    assert {q.options[q.answer] for q in questions} == {"ATP"}
    assert all(sorted(q.options) == ["ATP", "DNA", "Lipids", "Starch"] for q in questions)
    assert len({q.answer for q in questions}) > 1
    assert (questions[0].source.file_name, questions[0].source.page) == ("bio.pdf", 7)


@pytest.mark.parametrize("fault", [{"wrong_1": "atp"}, {"passage": 9}, {"passage": 0}, {"question": " "}])
def test_faulty_questions_are_dropped(quiz, model, fault):
    model.items = [{**QUESTION, **fault}, QUESTION]
    assert len(asyncio.run(quiz.write_quiz(5))) == 1

    model.items = [{**QUESTION, **fault}]
    with pytest.raises(QuizError):
        asyncio.run(quiz.write_quiz(5))


def test_flashcards(quiz, model):
    model.items = [{"front": "Role of mitochondria?", "back": "They make ATP.", "passage": 1}]

    (card,) = asyncio.run(quiz.write_flashcards(3))

    assert (card.front, card.back, card.source.page) == (
        "Role of mitochondria?",
        "They make ATP.",
        7,
    )


def test_passages_are_shared_between_documents_and_fit_the_budget(service):  # noqa: F811
    service.add_pages([Page(f"Long chapter {i}. " * 40, i) for i in range(1, 30)], "long.pdf")
    service.add_pages([Page("Short handout. " * 10, 1), Page("Title", 2)], "short.pdf")

    passages = asyncio.run(service.sample_passages(3000, 80))

    assert {"long.pdf", "short.pdf"} == {p.metadata["source"] for p in passages[:2]}
    assert "Title" not in [p.get_content() for p in passages]
    assert sum(len(p.get_content()) for p in passages) <= 3000


def test_chosen_documents_and_topic_limit_what_the_model_sees(quiz, model, service):  # noqa: F811
    service.add_pages([Page("Joins combine two tables. " * 5, 1)], "dbms.pdf")
    model.items = [QUESTION]

    asyncio.run(quiz.write_quiz(1, documents=["dbms.pdf"]))
    assert "Joins combine" in model.prompt and "Mitochondria" not in model.prompt

    asyncio.run(quiz.write_quiz(1, topic="outer joins", documents=["dbms.pdf"]))
    assert "Joins combine" in model.prompt and "topic: outer joins" in model.prompt


@pytest.mark.parametrize(
    "error, status, words",
    [
        (RuntimeError("Error 429: try again in 12.3s"), 429, "about 12s"),
        (RuntimeError("code: json_validate_failed"), 502, "Try again"),
        (None, 502, "Try again"),
    ],
)
def test_failures_are_explained(quiz, model, monkeypatch, error, status, words):
    monkeypatch.setattr("app.main.spaces.home.rag", quiz._rag)
    monkeypatch.setattr("app.main.spaces.home.quiz", quiz)
    model.error, model.reply = error, '{"items": [{"question": "Cut o'

    response = TestClient(app).post("/quiz", json={"count": 5})

    assert response.status_code == status
    assert words in response.json()["detail"]
