from __future__ import annotations

import asyncio
import re
import zipfile
from dataclasses import dataclass
from io import BytesIO
from pathlib import Path
from typing import Iterator, List, Optional

import httpx
import pymupdf
from bs4 import BeautifulSoup
from docx import Document as DocxDocument
from PIL import Image
from pptx import Presentation
from pptx.enum.shapes import MSO_SHAPE_TYPE, PP_PLACEHOLDER

from app.config import settings
from app.utils.ocr import read_image
from app.utils.public_web import public_transport


IMAGE_EXTENSIONS = {".png", ".jpg", ".jpeg", ".webp"}
ALLOWED_EXTENSIONS = {".pdf", ".docx", ".pptx", ".txt", ".md"} | IMAGE_EXTENSIONS

# A page or slide with fewer characters than this is checked for text in its
# pictures. Scanning apps often add a short line of real text to each scan.
FEW_CHARACTERS = 100
# Word and PowerPoint files are compressed. A small one can unpack to fill the memory.
MAX_UNPACKED_BYTES = 300 * 1024 * 1024
# On a small server the text parts matter most, as they take many times their size to read.
MAX_UNPACKED_BYTES_WEB = 30 * 1024 * 1024
MAX_UNPACKED_XML_WEB = 5 * 1024 * 1024

# For a whole web page. The timeout in the settings is for each step.
SCRAPE_SECONDS = 60

SCAN_DPI = 200
SCAN_MAX_PIXELS = 2400

FOOTER_PLACEHOLDERS = {
    PP_PLACEHOLDER.DATE,
    PP_PLACEHOLDER.FOOTER,
    PP_PLACEHOLDER.SLIDE_NUMBER,
}
USER_AGENT = "Mozilla/5.0 (compatible; InklingBot/1.0; +https://github.com/)"


class TooMuchError(ValueError):
    """There is more in the file than Inkling will read. The text is shown to the user."""


@dataclass
class Page:
    """Text from one page or slide. `number` is None where a file has no pages."""

    text: str
    number: Optional[int] = None
    scanned: bool = False
    # Has pictures that may contain text, but the web version can't read them.
    unread: bool = False


class DocumentProcessor:
    @staticmethod
    def validate_file_type(filename: str) -> bool:
        return Path(filename).suffix.lower() in DocumentProcessor.allowed_extensions()

    @staticmethod
    def allowed_extensions() -> set[str]:
        return ALLOWED_EXTENSIONS - IMAGE_EXTENSIONS if settings.web_version else ALLOWED_EXTENSIONS

    @staticmethod
    async def extract_pages(file_path: Path) -> List[Page]:
        """The file's pages that have text on them, cleaned up, and any that are `unread`."""
        pages = await asyncio.to_thread(DocumentProcessor._extract, file_path)
        for page in pages:
            page.text = DocumentProcessor.clean_text(page.text)
        return [page for page in pages if page.text or page.unread]

    @staticmethod
    def _extract(file_path: Path) -> List[Page]:
        suffix = file_path.suffix.lower()
        if suffix in {".docx", ".pptx"}:
            with zipfile.ZipFile(file_path) as archive:
                parts = archive.infolist()
            size = sum(part.file_size for part in parts)
            xml = sum(part.file_size for part in parts if part.filename.endswith((".xml", ".rels")))
            if settings.web_version:
                too_large = size > MAX_UNPACKED_BYTES_WEB or xml > MAX_UNPACKED_XML_WEB
            else:
                too_large = size > MAX_UNPACKED_BYTES
            if too_large:
                raise TooMuchError("This file is too large once it is unpacked.")
        if suffix == ".pdf":
            return DocumentProcessor._extract_pdf(file_path)
        if suffix == ".pptx":
            return DocumentProcessor._extract_pptx(file_path)
        if suffix == ".docx":
            return [Page(DocumentProcessor._extract_docx(file_path))]
        if suffix in {".txt", ".md"}:
            return [Page(file_path.read_text(encoding="utf-8", errors="replace"))]
        if suffix in IMAGE_EXTENSIONS:
            with Image.open(file_path) as image:
                return [Page(read_image(image), scanned=True)]
        raise ValueError(f"Unsupported file type: {suffix}")

    @staticmethod
    def _extract_pdf(file_path: Path) -> List[Page]:
        with pymupdf.open(str(file_path)) as doc:
            pages = [Page(page.get_text(), number) for number, page in enumerate(doc, start=1)]
            scans = [
                page
                for page in pages
                if len(page.text.strip()) < FEW_CHARACTERS and _has_pictures(doc[page.number - 1])
            ]
            if settings.web_version:
                for page in scans:
                    page.unread = True
                return pages
            _check_scan_limit(len(scans))
            for page in scans:
                text = read_image(_render(doc[page.number - 1]))
                if len(text) > len(page.text.strip()):
                    page.text = text
                    page.scanned = True
        return pages

    @staticmethod
    def _extract_pptx(file_path: Path) -> List[Page]:
        pages: List[Page] = []
        scans: List[tuple[Page, List[bytes]]] = []
        for number, slide in enumerate(Presentation(str(file_path)).slides, start=1):
            shapes = list(_walk_shapes(slide.shapes))
            texts = [_shape_text(shape) for shape in shapes]
            if slide.has_notes_slide and slide.notes_slide.notes_text_frame:
                texts.append(slide.notes_slide.notes_text_frame.text)
            page = Page("\n".join(text for text in texts if text.strip()), number)
            pages.append(page)
            pictures = [blob for blob in map(_picture_bytes, shapes) if blob]
            if pictures and len(page.text) < FEW_CHARACTERS:
                scans.append((page, pictures))
        if settings.web_version:
            for page, _ in scans:
                page.unread = True
            return pages
        _check_scan_limit(sum(len(pictures) for _, pictures in scans))
        for page, pictures in scans:
            images = filter(None, map(_open_picture, pictures))
            text = "\n".join(filter(None, map(read_image, images)))
            if text:
                page.text = f"{page.text}\n{text}"
                page.scanned = True
        return pages

    @staticmethod
    def _extract_docx(file_path: Path) -> str:
        document = DocxDocument(str(file_path))
        return "\n".join(p.text for p in document.paragraphs if p.text)

    @staticmethod
    async def scrape_url(url: str) -> tuple[str, str]:
        """A web page's title and text."""
        try:
            async with asyncio.timeout(SCRAPE_SECONDS):
                html = await DocumentProcessor._fetch(url)
        except TimeoutError as e:
            raise ValueError("This page took too long to load.") from e
        return await asyncio.to_thread(DocumentProcessor._read_html, html)

    @staticmethod
    async def _fetch(url: str) -> str:
        timeout = httpx.Timeout(settings.scrape_timeout_seconds)
        headers = {"User-Agent": USER_AGENT, "Accept": "text/html,*/*"}

        async with httpx.AsyncClient(
            timeout=timeout,
            headers=headers,
            follow_redirects=True,
            max_redirects=5,
            # At home, a page on your own network is fine.
            **(
                {"transport": public_transport(), "trust_env": False}
                if settings.separate_spaces
                else {}
            ),
        ) as client:
            async with client.stream("GET", url) as response:
                response.raise_for_status()
                content_type = response.headers.get("content-type", "")
                if "html" not in content_type and "text" not in content_type:
                    raise ValueError(f"Unsupported content-type: {content_type}")

                chunks: list[bytes] = []
                total = 0
                async for chunk in response.aiter_bytes():
                    total += len(chunk)
                    if total > settings.max_scrape_bytes:
                        raise ValueError(
                            f"Page exceeds {settings.max_scrape_bytes} byte limit"
                        )
                    chunks.append(chunk)
                return b"".join(chunks).decode(
                    response.encoding or "utf-8", errors="replace"
                )

    @staticmethod
    def _read_html(html: str) -> tuple[str, str]:
        soup = BeautifulSoup(html, "html.parser")
        for tag in soup(["script", "style", "nav", "footer", "header", "aside", "noscript"]):
            tag.decompose()

        title_tag = soup.find("title")
        title = title_tag.get_text(strip=True) if title_tag else "Web Document"

        text = soup.get_text(separator="\n", strip=True)
        return title, text

    @staticmethod
    def clean_text(text: str) -> str:
        text = re.sub(r"[ \t]+", " ", text)
        lines = (line.strip() for line in text.splitlines())
        return "\n".join(line for line in lines if line)


def _check_scan_limit(count: int) -> None:
    if count > settings.max_scanned_pages:
        raise TooMuchError(
            f"This file has {count} scanned pages. The limit is "
            f"{settings.max_scanned_pages}, so split it into smaller files."
        )


def _has_pictures(page: pymupdf.Page) -> bool:
    # Handwriting apps export pen strokes as drawings rather than as an image.
    return bool(page.get_images() or page.get_drawings())


def _render(page: pymupdf.Page) -> Image.Image:
    zoom = min(SCAN_DPI / 72, SCAN_MAX_PIXELS / max(page.rect.width, page.rect.height))
    pixels = page.get_pixmap(matrix=pymupdf.Matrix(zoom, zoom), colorspace=pymupdf.csRGB)
    return Image.frombytes("RGB", (pixels.width, pixels.height), pixels.samples)


def _walk_shapes(shapes) -> Iterator:
    for shape in shapes:
        if shape.shape_type == MSO_SHAPE_TYPE.GROUP:
            yield from _walk_shapes(shape.shapes)
        else:
            yield shape


def _shape_text(shape) -> str:
    if shape.is_placeholder and shape.placeholder_format.type in FOOTER_PLACEHOLDERS:
        return ""
    if getattr(shape, "has_table", False) and shape.has_table:
        return "\n".join(" | ".join(cell.text for cell in row.cells) for row in shape.table.rows)
    return shape.text_frame.text if shape.has_text_frame else ""


def _picture_bytes(shape) -> Optional[bytes]:
    try:
        return shape.image.blob
    except (AttributeError, ValueError, KeyError):  # not a picture, or a linked one
        return None


def _open_picture(data: bytes) -> Optional[Image.Image]:
    try:
        image = Image.open(BytesIO(data))
        image.load()
        return image
    except (OSError, Image.DecompressionBombError):  # e.g. a Windows metafile drawing
        return None
