"""Book parsers for PDF, EPUB, and MOBI formats."""

from dataclasses import dataclass, field
from pathlib import Path
from typing import Protocol

from bs4 import BeautifulSoup


@dataclass
class PageContent:
    page_number: int
    text: str
    is_toc: bool = False


@dataclass
class TocEntry:
    level: int
    title: str
    page_number: int


@dataclass
class ParseResult:
    title: str
    author: str
    raw_pages: list[PageContent]
    toc: list[TocEntry] = field(default_factory=list)
    metadata: dict = field(default_factory=dict)


class BookParser(Protocol):
    def parse(self, file_path: str) -> ParseResult: ...


def html_to_text(html: str) -> str:
    """Strip HTML tags, return clean text."""
    soup = BeautifulSoup(html, "html.parser")
    # Remove script and style elements
    for tag in soup(["script", "style"]):
        tag.decompose()
    text = soup.get_text(separator="\n")
    # Collapse excessive blank lines
    lines = []
    blank_count = 0
    for line in text.splitlines():
        stripped = line.strip()
        if not stripped:
            blank_count += 1
            if blank_count <= 2:
                lines.append("")
        else:
            blank_count = 0
            lines.append(stripped)
    return "\n".join(lines).strip()


def extract_headings(html: str) -> list[str]:
    """Extract h1/h2/h3 headings from HTML."""
    soup = BeautifulSoup(html, "html.parser")
    headings = []
    for tag in soup.find_all(["h1", "h2", "h3"]):
        text = tag.get_text(strip=True)
        if text:
            headings.append(text)
    return headings


def get_parser(file_path: str) -> BookParser:
    """Return the appropriate parser based on file extension."""
    ext = Path(file_path).suffix.lower()
    if ext == ".pdf":
        from book_age_translator.parsers.pdf_parser import PdfParser
        return PdfParser()
    elif ext == ".epub":
        from book_age_translator.parsers.epub_parser import EpubParser
        return EpubParser()
    elif ext == ".mobi":
        from book_age_translator.parsers.mobi_parser import MobiParser
        return MobiParser()
    else:
        raise ValueError(f"Unsupported file format: {ext}. Use .pdf, .epub, or .mobi")
