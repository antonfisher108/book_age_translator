"""Tests for the sectioner module."""

import pytest

from book_age_translator.parsers import ParseResult, PageContent, TocEntry
from book_age_translator.sectioner import detect_sections, _find_chapter_boundaries, _classify_section_type
from book_age_translator.config import MAX_SECTION_CHARS


@pytest.fixture
def book_id():
    return "test-book-id"


class TestTocBasedSectioning:
    def test_splits_on_toc_entries(self, book_id):
        result = ParseResult(
            title="Test", author="Auth",
            raw_pages=[
                PageContent(page_number=1, text="Intro text here"),
                PageContent(page_number=2, text="Chapter 1 content"),
                PageContent(page_number=3, text="Chapter 2 content"),
            ],
            toc=[
                TocEntry(level=1, title="Introduction", page_number=1),
                TocEntry(level=1, title="Chapter 1", page_number=2),
                TocEntry(level=1, title="Chapter 2", page_number=3),
            ],
        )
        sections = detect_sections(result, book_id)
        assert len(sections) == 3
        assert sections[0].title == "Introduction"
        assert sections[1].title == "Chapter 1"
        assert sections[2].title == "Chapter 2"

    def test_ignores_deep_toc_levels(self, book_id):
        result = ParseResult(
            title="Test", author="Auth",
            raw_pages=[
                PageContent(page_number=1, text="Content page 1"),
                PageContent(page_number=2, text="Content page 2"),
            ],
            toc=[
                TocEntry(level=1, title="Chapter 1", page_number=1),
                TocEntry(level=3, title="Subsection 1.1.1", page_number=1),
                TocEntry(level=1, title="Chapter 2", page_number=2),
            ],
        )
        sections = detect_sections(result, book_id)
        assert len(sections) == 2

    def test_includes_level_2_toc(self, book_id):
        result = ParseResult(
            title="Test", author="Auth",
            raw_pages=[
                PageContent(page_number=1, text="Part 1 content"),
                PageContent(page_number=2, text="Chapter 1 content"),
            ],
            toc=[
                TocEntry(level=1, title="Part 1", page_number=1),
                TocEntry(level=2, title="Chapter 1", page_number=2),
            ],
        )
        sections = detect_sections(result, book_id)
        assert len(sections) == 2


class TestHeuristicSectioning:
    def test_detects_chapter_headings(self, book_id):
        text = (
            "Chapter 1: The Beginning\n\n"
            + "Some content here about the start.\n" * 10
            + "\nChapter 2: The Middle\n\n"
            + "Some content about the middle.\n" * 10
            + "\nChapter 3: The End\n\n"
            + "Some content about the end.\n" * 10
        )
        result = ParseResult(
            title="Test", author="Auth",
            raw_pages=[PageContent(page_number=1, text=text)],
            toc=[],
        )
        sections = detect_sections(result, book_id)
        assert len(sections) == 3
        assert "Beginning" in sections[0].title
        assert "Middle" in sections[1].title
        assert "End" in sections[2].title

    def test_falls_back_to_page_groups(self, book_id):
        """When no chapter patterns found, groups pages by size."""
        pages = [
            PageContent(page_number=i, text=f"Page {i} content. " * 100)
            for i in range(1, 4)
        ]
        result = ParseResult(title="Test", author="Auth", raw_pages=pages, toc=[])
        sections = detect_sections(result, book_id)
        assert len(sections) >= 1
        for s in sections:
            assert s.raw_text.strip()


class TestOversizedSplitting:
    def test_splits_large_sections(self, book_id):
        # Create a section that exceeds MAX_SECTION_CHARS
        big_text = ("This is a paragraph of text. " * 200 + "\n\n") * 20
        assert len(big_text) > MAX_SECTION_CHARS

        result = ParseResult(
            title="Test", author="Auth",
            raw_pages=[PageContent(page_number=1, text=big_text)],
            toc=[TocEntry(level=1, title="Big Chapter", page_number=1)],
        )
        sections = detect_sections(result, book_id)
        assert len(sections) > 1
        for s in sections:
            assert len(s.raw_text) <= MAX_SECTION_CHARS * 1.5  # allow some tolerance

    def test_section_indices_are_sequential(self, book_id):
        result = ParseResult(
            title="Test", author="Auth",
            raw_pages=[
                PageContent(page_number=1, text="Chapter 1 text"),
                PageContent(page_number=2, text="Chapter 2 text"),
            ],
            toc=[
                TocEntry(level=1, title="Ch 1", page_number=1),
                TocEntry(level=1, title="Ch 2", page_number=2),
            ],
        )
        sections = detect_sections(result, book_id)
        indices = [s.section_index for s in sections]
        assert indices == list(range(len(sections)))


class TestHelpers:
    def test_find_chapter_boundaries(self):
        text = "Chapter 1: Hello\nSome text\nChapter 2: World\nMore text"
        boundaries = _find_chapter_boundaries(text)
        assert len(boundaries) == 2
        assert "Chapter 1" in boundaries[0][1]
        assert "Chapter 2" in boundaries[1][1]

    def test_find_chapter_boundaries_roman_numerals(self):
        text = "Part IV The Journey\nContent here\nPart V The Return"
        boundaries = _find_chapter_boundaries(text)
        assert len(boundaries) >= 1

    def test_classify_section_type(self):
        assert _classify_section_type("Prologue") == "prologue"
        assert _classify_section_type("Epilogue: After") == "epilogue"
        assert _classify_section_type("Chapter 1") == "chapter"
        assert _classify_section_type("Foreword") == "foreword"
        assert _classify_section_type("Introduction") == "foreword"

    def test_empty_parse_result(self, book_id):
        result = ParseResult(title="", author="", raw_pages=[], toc=[])
        sections = detect_sections(result, book_id)
        assert sections == []
