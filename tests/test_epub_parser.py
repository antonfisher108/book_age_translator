"""Tests for EPUB parser using a real generated EPUB file."""

import os
import tempfile
import pytest

from ebooklib import epub

from book_age_translator.parsers.epub_parser import EpubParser


@pytest.fixture
def sample_epub():
    """Create a minimal EPUB file for testing."""
    path = tempfile.mktemp(suffix=".epub")

    book = epub.EpubBook()
    book.set_identifier("test-id")
    book.set_title("Test EPUB Book")
    book.set_language("en")
    book.add_author("Test Author")

    # Chapter 1
    ch1 = epub.EpubHtml(title="Chapter 1: The Start", file_name="ch1.xhtml", lang="en")
    ch1.content = b"<html><body><h1>Chapter 1: The Start</h1><p>First chapter content here.</p></body></html>"
    book.add_item(ch1)

    # Chapter 2
    ch2 = epub.EpubHtml(title="Chapter 2: The Middle", file_name="ch2.xhtml", lang="en")
    ch2.content = b"<html><body><h1>Chapter 2: The Middle</h1><p>Second chapter content here.</p></body></html>"
    book.add_item(ch2)

    # Chapter 3
    ch3 = epub.EpubHtml(title="Chapter 3: The End", file_name="ch3.xhtml", lang="en")
    ch3.content = b"<html><body><h1>Chapter 3: The End</h1><p>Third chapter content here.</p></body></html>"
    book.add_item(ch3)

    # TOC and spine
    book.toc = [ch1, ch2, ch3]
    book.add_item(epub.EpubNcx())
    book.add_item(epub.EpubNav())
    book.spine = ["nav", ch1, ch2, ch3]

    epub.write_epub(path, book)
    yield path
    os.unlink(path)


@pytest.fixture
def empty_epub():
    """Create an EPUB with no text content."""
    path = tempfile.mktemp(suffix=".epub")
    book = epub.EpubBook()
    book.set_identifier("empty-id")
    book.set_title("Empty Book")
    book.set_language("en")
    book.add_item(epub.EpubNcx())
    book.add_item(epub.EpubNav())
    book.spine = ["nav"]
    epub.write_epub(path, book)
    yield path
    os.unlink(path)


class TestEpubParser:
    def test_extracts_title(self, sample_epub):
        parser = EpubParser()
        result = parser.parse(sample_epub)
        assert result.title == "Test EPUB Book"

    def test_extracts_author(self, sample_epub):
        parser = EpubParser()
        result = parser.parse(sample_epub)
        assert result.author == "Test Author"

    def test_extracts_pages(self, sample_epub):
        parser = EpubParser()
        result = parser.parse(sample_epub)
        assert len(result.raw_pages) >= 3
        # Check content is extracted (HTML stripped)
        all_text = " ".join(p.text for p in result.raw_pages)
        assert "First chapter content" in all_text
        assert "Second chapter content" in all_text

    def test_extracts_toc(self, sample_epub):
        parser = EpubParser()
        result = parser.parse(sample_epub)
        assert len(result.toc) >= 3
        titles = [t.title for t in result.toc]
        assert any("Start" in t for t in titles)
        assert any("Middle" in t for t in titles)

    def test_format_metadata(self, sample_epub):
        parser = EpubParser()
        result = parser.parse(sample_epub)
        assert result.metadata["format"] == "epub"

    def test_empty_epub_handles_gracefully(self, empty_epub):
        parser = EpubParser()
        result = parser.parse(empty_epub)
        # ebooklib auto-generates a nav page, so we may get 0 or 1 pages
        # The key is it doesn't crash
        assert len(result.raw_pages) <= 1

    def test_page_numbers_sequential(self, sample_epub):
        parser = EpubParser()
        result = parser.parse(sample_epub)
        page_nums = [p.page_number for p in result.raw_pages]
        assert page_nums == list(range(1, len(page_nums) + 1))

    def test_html_tags_stripped(self, sample_epub):
        parser = EpubParser()
        result = parser.parse(sample_epub)
        for page in result.raw_pages:
            assert "<html>" not in page.text
            assert "<body>" not in page.text
            assert "<p>" not in page.text
