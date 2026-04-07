"""Tests for parser modules."""

import tempfile
import os
import pytest
import fitz

from book_age_translator.parsers import get_parser, html_to_text, extract_headings
from book_age_translator.parsers.pdf_parser import PdfParser


@pytest.fixture
def sample_pdf():
    """Create a small test PDF with TOC."""
    path = tempfile.mktemp(suffix=".pdf")
    doc = fitz.open()

    for i in range(3):
        page = doc.new_page()
        tw = fitz.TextWriter(page.rect)
        text = f"Chapter {i+1} content goes here. " * 20
        tw.append((72, 72), text[:400], fontsize=11)
        tw.write_text(page)

    doc.set_toc([
        [1, "Chapter 1: Beginning", 1],
        [1, "Chapter 2: Middle", 2],
        [1, "Chapter 3: End", 3],
    ])
    doc.save(path)
    doc.close()
    yield path
    os.unlink(path)


@pytest.fixture
def sample_pdf_no_toc():
    """Create a PDF without TOC."""
    path = tempfile.mktemp(suffix=".pdf")
    doc = fitz.open()
    page = doc.new_page()
    tw = fitz.TextWriter(page.rect)
    tw.append((72, 72), "Just some plain text content.", fontsize=11)
    tw.write_text(page)
    doc.save(path)
    doc.close()
    yield path
    os.unlink(path)


class TestGetParser:
    def test_pdf_parser(self):
        parser = get_parser("book.pdf")
        assert isinstance(parser, PdfParser)

    def test_epub_parser(self):
        parser = get_parser("book.epub")
        from book_age_translator.parsers.epub_parser import EpubParser
        assert isinstance(parser, EpubParser)

    def test_mobi_parser(self):
        parser = get_parser("book.mobi")
        from book_age_translator.parsers.mobi_parser import MobiParser
        assert isinstance(parser, MobiParser)

    def test_unsupported_format(self):
        with pytest.raises(ValueError, match="Unsupported"):
            get_parser("book.txt")

    def test_case_insensitive(self):
        parser = get_parser("BOOK.PDF")
        assert isinstance(parser, PdfParser)


class TestHtmlToText:
    def test_strips_tags(self):
        html = "<p>Hello <b>World</b></p>"
        assert "Hello" in html_to_text(html)
        assert "World" in html_to_text(html)
        assert "<p>" not in html_to_text(html)

    def test_removes_script_and_style(self):
        html = "<p>Keep</p><script>remove()</script><style>.x{}</style><p>Also keep</p>"
        result = html_to_text(html)
        assert "Keep" in result
        assert "Also keep" in result
        assert "remove" not in result
        assert ".x" not in result

    def test_collapses_blank_lines(self):
        html = "<p>A</p><br><br><br><br><br><p>B</p>"
        result = html_to_text(html)
        # Should not have more than 2 consecutive blank lines
        assert "\n\n\n\n" not in result

    def test_empty_html(self):
        assert html_to_text("") == ""
        assert html_to_text("<div></div>") == ""


class TestExtractHeadings:
    def test_extracts_h1_h2_h3(self):
        html = "<h1>Title</h1><p>text</p><h2>Subtitle</h2><h3>Sub-sub</h3>"
        headings = extract_headings(html)
        assert headings == ["Title", "Subtitle", "Sub-sub"]

    def test_no_headings(self):
        html = "<p>Just a paragraph</p>"
        assert extract_headings(html) == []

    def test_skips_empty_headings(self):
        html = "<h1></h1><h2>Real</h2>"
        assert extract_headings(html) == ["Real"]


class TestPdfParser:
    def test_parses_with_toc(self, sample_pdf):
        parser = PdfParser()
        result = parser.parse(sample_pdf)
        assert len(result.toc) == 3
        assert result.toc[0].title == "Chapter 1: Beginning"
        assert result.toc[2].title == "Chapter 3: End"
        assert len(result.raw_pages) == 3
        assert result.metadata["format"] == "pdf"

    def test_parses_without_toc(self, sample_pdf_no_toc):
        parser = PdfParser()
        result = parser.parse(sample_pdf_no_toc)
        assert result.toc == []
        assert len(result.raw_pages) == 1
        assert "plain text" in result.raw_pages[0].text

    def test_page_numbers_start_at_1(self, sample_pdf):
        parser = PdfParser()
        result = parser.parse(sample_pdf)
        assert result.raw_pages[0].page_number == 1
