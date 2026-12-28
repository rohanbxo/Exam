"""Page numbers, PowerPoint and scanned pages. RapidOCR runs for real; its models are bundled."""

import asyncio

import pymupdf
import pytest
from fastapi.testclient import TestClient
from PIL import Image
from pptx import Presentation
from pptx.util import Inches

from app.main import app
from app.utils import document_processor as processor_module
from app.utils.document_processor import DocumentProcessor, Page
from app.utils.ocr import Line, in_reading_order, read_image
from tests.test_retrieval import service  # noqa: F401  (fixture)

NOTES = [
    "Normalization removes repeated data",
    "A transaction is atomic and durable",
    "An index speeds up searching a table",
    "Every table needs a primary key",
]


def _typed_page(doc: pymupdf.Document, lines=NOTES) -> pymupdf.Page:
    page = doc.new_page()
    for i, line in enumerate(lines):
        page.insert_text((60, 100 + 40 * i), line, fontsize=18)
    return page


def _photo(lines=NOTES) -> Image.Image:
    pixels = _typed_page(pymupdf.open(), lines).get_pixmap(dpi=150)
    return Image.frombytes("RGB", (pixels.width, pixels.height), pixels.samples)


def _extract(path):
    return asyncio.run(DocumentProcessor.extract_pages(path))


# --- Reading images ----------------------------------------------------------


@pytest.mark.parametrize("turn", [0, 90, 180, 270])
def test_photo_is_read_whichever_way_up_it_is(turn):
    text = read_image(_photo().rotate(turn, expand=True))

    assert text.splitlines() == NOTES


def test_blank_photo_has_no_text():
    assert read_image(Image.new("RGB", (400, 400), "white")) == ""


def test_transparent_picture_is_read_as_if_on_white_paper():
    photo = _photo()
    ink = photo.convert("L").point(lambda value: 255 - value)
    picture = Image.new("RGBA", photo.size, "black")
    picture.putalpha(ink)

    assert read_image(picture).splitlines() == NOTES


def _column(name, left, count=6):
    return [Line(f"{name}{i}", left, i * 30, left + 200, i * 30 + 20) for i in range(count)]


def test_two_columns_are_read_one_after_the_other():
    heading = Line("Heading", 0, -40, 430, -20)
    lines = [heading, *_column("a", 0), *_column("b", 230)]

    assert in_reading_order(lines).split() == ["Heading"] + [f"a{i}" for i in range(6)] + [
        f"b{i}" for i in range(6)
    ]


def test_pieces_of_one_written_line_are_joined():
    lines = [
        Line("durable", 220, 4, 300, 24),
        Line("A transaction", 0, 0, 120, 20),
        Line("is", 140, 6, 160, 22),
        Line("Next line", 0, 40, 100, 60),
    ]

    assert in_reading_order(lines) == "A transaction is durable\nNext line"


# --- Files -------------------------------------------------------------------


def test_pdf_mixes_typed_scanned_and_blank_pages(tmp_path):
    doc = pymupdf.open()
    _typed_page(doc, ["Typed notes about joins. " * 3, "More typed notes about joins."])
    doc.new_page()
    scan = doc.new_page()
    _photo().save(tmp_path / "scan.png")
    scan.insert_image(scan.rect, filename=str(tmp_path / "scan.png"))
    scan.insert_text((60, 800), "Scanned with SomeApp")
    doc.save(tmp_path / "notes.pdf")

    typed, scanned = _extract(tmp_path / "notes.pdf")

    assert (typed.number, typed.scanned) == (1, False)
    assert (scanned.number, scanned.scanned) == (3, True)
    assert NOTES[1] in scanned.text


def test_too_many_scanned_pages_is_refused_before_reading_any(tmp_path, monkeypatch):
    monkeypatch.setattr(processor_module.settings, "max_scanned_pages", 1)
    monkeypatch.setattr(processor_module.settings, "upload_dir", tmp_path / "uploads")
    monkeypatch.setattr(processor_module, "read_image", pytest.fail)
    doc = pymupdf.open()
    for _ in range(2):
        doc.new_page().draw_line((10, 10), (90, 90))

    response = TestClient(app).post("/upload", files={"file": ("ink.pdf", doc.tobytes())})

    assert response.status_code == 400
    assert "2 scanned pages" in response.json()["detail"]
    assert not (tmp_path / "uploads" / "ink.pdf").exists()


def test_powerpoint_text_tables_notes_and_pictures(tmp_path):
    deck = Presentation()
    first = deck.slides.add_slide(deck.slide_layouts[5])
    first.shapes.title.text = "Joins"
    table = first.shapes.add_table(1, 2, Inches(1), Inches(2), Inches(4), Inches(1)).table
    table.cell(0, 0).text, table.cell(0, 1).text = "INNER", "matching rows"
    first.notes_slide.notes_text_frame.text = "Ask about outer joins"
    group = first.shapes.add_group_shape()
    group.shapes.add_textbox(0, 0, Inches(1), Inches(1)).text_frame.text = "Inside a group"
    second = deck.slides.add_slide(deck.slide_layouts[6])
    _photo().save(tmp_path / "board.png")
    second.shapes.add_picture(str(tmp_path / "board.png"), 0, 0)
    deck.save(tmp_path / "deck.pptx")

    typed, photographed = _extract(tmp_path / "deck.pptx")

    assert typed.number == 1 and not typed.scanned
    for text in ("Joins", "INNER | matching rows", "Ask about outer joins", "Inside a group"):
        assert text in typed.text
    assert photographed.number == 2 and photographed.scanned
    assert NOTES[0] in photographed.text


# --- Index -------------------------------------------------------------------


def test_sources_say_which_page_they_came_from(service):  # noqa: F811
    pages = [Page("Osmosis moves water.", 1), Page("Mitochondria produce ATP.", 2, scanned=True)]
    service.add_pages(pages, "bio.pdf")

    _, sources = asyncio.run(service.query("What do mitochondria produce?"))

    found = {source.text: (source.page, source.scanned) for source in sources}
    assert found["Mitochondria produce ATP."] == (2, True)
    assert found["Osmosis moves water."] == (1, False)


def test_uploading_a_file_again_replaces_it(service):  # noqa: F811
    service.add_pages([Page("Old notes.", 1), Page("Old second page.", 2)], "notes.pdf")
    service.add_pages([Page("New notes.", 1)], "notes.pdf")

    assert service._collection.get()["documents"] == ["New notes."]
    assert service.get_indexed_documents() == ["notes.pdf"]
