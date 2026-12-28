"""Saved flashcards and when they come back."""

from datetime import date, timedelta

import pytest
from fastapi.testclient import TestClient

from app.main import app, rag_service
from app.models.schemas import Flashcard, SourceInfo
from app.services import deck_service as deck_module
from app.services.deck_service import DeckService

START = date(2026, 3, 1)


class Calendar:
    today = START

    def wait(self, days):
        self.today += timedelta(days=days)


@pytest.fixture
def calendar(monkeypatch):
    calendar = Calendar()
    monkeypatch.setattr(deck_module, "_today", lambda: calendar.today)
    return calendar


@pytest.fixture
def deck(tmp_path, calendar):
    return DeckService(tmp_path / "deck.db")


def _card(front, document="bio.pdf", back="ATP"):
    return Flashcard(front=front, back=back, source=SourceInfo(file_name=document, text="...", page=7))


def _due(deck, documents=("bio.pdf",)):
    return [card.front for card in deck.due(documents)[0]]


def test_a_card_you_keep_knowing_comes_back_after_longer_and_longer_gaps(deck, calendar):
    (card,) = deck.add([_card("a")])

    gaps = []
    for _ in range(7):
        (due,) = deck.due(["bio.pdf"])[0]
        gap = (deck.review(card.id, True) - calendar.today).days
        assert gap == due.gap_days
        gaps.append(gap)
        calendar.wait(gap - 1)
        assert _due(deck) == []
        calendar.wait(1)
        assert _due(deck) == ["a"]

    assert gaps == [1, 3, 7, 14, 30, 60, 60]


def test_a_missed_card_is_due_the_same_day_and_starts_over(deck, calendar):
    (card,) = deck.add([_card("a")])
    for _ in range(3):
        calendar.today = deck.review(card.id, True)

    assert deck.review(card.id, False) == calendar.today
    assert _due(deck) == ["a"]
    assert deck.review(card.id, True) == calendar.today + timedelta(days=1)


def test_practising_early_does_not_stretch_the_gap(deck):
    (card,) = deck.add([_card("a")])
    first = deck.review(card.id, True)

    assert deck.review(card.id, True) == first


def test_adding_the_same_question_keeps_its_progress(deck):
    (card,) = deck.add([_card("a")])
    deck.review(card.id, True)

    again = deck.add([_card("a", back="Something else"), _card("a"), _card("a", "other.pdf")])

    assert [(c.id == card.id, c.back) for c in again] == [(True, "ATP"), (False, "ATP")]
    assert _due(deck) == []


def test_due_cards_follow_the_chosen_documents_and_survive_a_restart(deck, tmp_path):
    kept, _ = deck.add([_card("a"), _card("b", "dbms.pdf")])
    deck.review(kept.id, True)
    reopened = DeckService(tmp_path / "deck.db")

    assert _due(reopened, ["bio.pdf", "dbms.pdf"]) == ["b"]
    assert reopened.due(["bio.pdf"]) == ([], START + timedelta(days=1))
    assert reopened.due(["dbms.pdf"])[0][0].source.page == 7


def test_the_api_hides_cards_of_removed_documents(deck, monkeypatch):
    monkeypatch.setattr("app.main.deck_service", deck)
    monkeypatch.setattr(rag_service, "_indexed_documents", ["bio.pdf"])
    card, _ = deck.add([_card("a"), _card("b", "removed.pdf")])
    client = TestClient(app)

    def due():
        return [c["front"] for c in client.post("/flashcards/due", json={}).json()["cards"]]

    assert due() == ["a"]
    reply = client.post(f"/flashcards/{card.id}/review", json={"knew": True})
    assert reply.json() == {"due_on": "2026-03-02"}
    assert due() == []

    assert client.delete(f"/flashcards/{card.id}").status_code == 200
    assert client.post(f"/flashcards/{card.id}/review", json={"knew": True}).status_code == 404
