"""Tests for the Store module."""

import os
import tempfile
import pytest

from book_age_translator.models import Book, Section, Translation, StyleGuide
from book_age_translator.store import Store


@pytest.fixture
def store():
    fd, path = tempfile.mkstemp(suffix=".db")
    os.close(fd)
    s = Store(path)
    yield s
    s.close()
    os.unlink(path)


@pytest.fixture
def sample_book():
    return Book(
        id="book-1",
        title="Test Book",
        author="Test Author",
        file_path="/tmp/test.pdf",
        file_format="pdf",
        series_id="series-1",
        series_order=1,
        total_pages=100,
    )


@pytest.fixture
def sample_sections(sample_book):
    return [
        Section(id=f"sec-{i}", book_id=sample_book.id, section_index=i,
                section_type="chapter", title=f"Chapter {i+1}",
                raw_text=f"Content of chapter {i+1}", char_count=20,
                page_start=i*10+1, page_end=(i+1)*10)
        for i in range(5)
    ]


class TestBookCRUD:
    def test_upsert_and_get_book(self, store, sample_book):
        store.upsert_book(sample_book)
        result = store.get_book("book-1")
        assert result is not None
        assert result.title == "Test Book"
        assert result.author == "Test Author"
        assert result.series_id == "series-1"

    def test_get_nonexistent_book(self, store):
        assert store.get_book("nonexistent") is None

    def test_find_book_by_path(self, store, sample_book):
        store.upsert_book(sample_book)
        result = store.find_book_by_path("/tmp/test.pdf")
        assert result is not None
        assert result.id == "book-1"

    def test_find_book_by_path_not_found(self, store):
        assert store.find_book_by_path("/no/such/file") is None

    def test_upsert_updates_existing(self, store, sample_book):
        store.upsert_book(sample_book)
        sample_book.title = "Updated Title"
        store.upsert_book(sample_book)
        result = store.get_book("book-1")
        assert result.title == "Updated Title"

    def test_get_books_in_series(self, store):
        for i in range(3):
            store.upsert_book(Book(id=f"b-{i}", series_id="s1", series_order=i, title=f"Vol {i}"))
        books = store.get_books_in_series("s1")
        assert len(books) == 3
        assert [b.series_order for b in books] == [0, 1, 2]

    def test_get_all_books(self, store, sample_book):
        store.upsert_book(sample_book)
        store.upsert_book(Book(id="book-2", title="Book 2"))
        books = store.get_all_books()
        assert len(books) == 2


class TestSectionCRUD:
    def test_save_and_get_sections(self, store, sample_book, sample_sections):
        store.upsert_book(sample_book)
        store.save_sections(sample_sections)
        result = store.get_sections(sample_book.id)
        assert len(result) == 5
        assert result[0].title == "Chapter 1"
        assert result[4].title == "Chapter 5"

    def test_sections_ordered_by_index(self, store, sample_book, sample_sections):
        store.upsert_book(sample_book)
        # Save in reverse order
        store.save_sections(list(reversed(sample_sections)))
        result = store.get_sections(sample_book.id)
        assert [s.section_index for s in result] == [0, 1, 2, 3, 4]

    def test_get_sections_empty(self, store):
        assert store.get_sections("nonexistent") == []


class TestTranslationCRUD:
    def test_save_and_get_translation(self, store, sample_book, sample_sections):
        store.upsert_book(sample_book)
        store.save_sections(sample_sections)
        t = Translation(id="t-1", section_id="sec-0", book_id="book-1",
                        target_age=5, translated_text="Simple text",
                        summary="A summary", status="completed")
        store.save_translation(t)
        result = store.get_translation("sec-0", 5)
        assert result is not None
        assert result.translated_text == "Simple text"
        assert result.status == "completed"

    def test_get_translation_not_found(self, store):
        assert store.get_translation("nope", 5) is None

    def test_upsert_translation_updates(self, store, sample_book, sample_sections):
        store.upsert_book(sample_book)
        store.save_sections(sample_sections)
        t = Translation(id="t-1", section_id="sec-0", book_id="book-1",
                        target_age=5, status="pending")
        store.save_translation(t)
        t.status = "completed"
        t.translated_text = "Done"
        store.save_translation(t)
        result = store.get_translation("sec-0", 5)
        assert result.status == "completed"
        assert result.translated_text == "Done"

    def test_get_translations_for_book(self, store, sample_book, sample_sections):
        store.upsert_book(sample_book)
        store.save_sections(sample_sections)
        for i in range(3):
            store.save_translation(Translation(
                id=f"t-{i}", section_id=f"sec-{i}", book_id="book-1",
                target_age=5, status="completed", summary=f"Summary {i}",
            ))
        result = store.get_translations("book-1", 5)
        assert len(result) == 3

    def test_recent_summaries(self, store, sample_book, sample_sections):
        store.upsert_book(sample_book)
        store.save_sections(sample_sections)
        for i in range(5):
            store.save_translation(Translation(
                id=f"t-{i}", section_id=f"sec-{i}", book_id="book-1",
                target_age=5, status="completed", summary=f"Summary {i}",
            ))
        # Get last 3
        summaries = store.get_recent_summaries("book-1", 5, limit=3)
        assert len(summaries) == 3
        # Should be in chronological order (oldest first)
        assert summaries == ["Summary 2", "Summary 3", "Summary 4"]

    def test_reset_translations(self, store, sample_book, sample_sections):
        store.upsert_book(sample_book)
        store.save_sections(sample_sections)
        store.save_translation(Translation(
            id="t-0", section_id="sec-0", book_id="book-1",
            target_age=5, status="completed",
        ))
        store.reset_translations("book-1", 5)
        assert store.get_translation("sec-0", 5) is None


class TestStyleGuideCRUD:
    def test_save_and_get_style_guide(self, store, sample_book):
        store.upsert_book(sample_book)
        g = StyleGuide(id="sg-1", book_id="book-1", target_age=5,
                       voice_description="Warm and simple")
        store.save_style_guide(g)
        result = store.get_style_guide("book-1", 5)
        assert result is not None
        assert result.voice_description == "Warm and simple"

    def test_get_style_guide_not_found(self, store):
        assert store.get_style_guide("nope", 5) is None

    def test_upsert_style_guide(self, store, sample_book):
        store.upsert_book(sample_book)
        g = StyleGuide(id="sg-1", book_id="book-1", target_age=5,
                       voice_description="V1", revision=0)
        store.save_style_guide(g)
        g.voice_description = "V2"
        g.revision = 1
        store.save_style_guide(g)
        result = store.get_style_guide("book-1", 5)
        assert result.voice_description == "V2"
        assert result.revision == 1

    def test_get_series_style_guide(self, store):
        store.upsert_book(Book(id="b-1", series_id="s1", series_order=1))
        store.upsert_book(Book(id="b-2", series_id="s1", series_order=2))
        store.save_style_guide(StyleGuide(
            id="sg-1", book_id="b-1", series_id="s1",
            target_age=5, voice_description="From vol 1",
        ))
        store.save_style_guide(StyleGuide(
            id="sg-2", book_id="b-2", series_id="s1",
            target_age=5, voice_description="From vol 2",
        ))
        result = store.get_series_style_guide("s1", 5)
        assert result.voice_description == "From vol 2"

    def test_series_recent_summaries(self, store):
        store.upsert_book(Book(id="b-1", series_id="s1", series_order=1))
        store.save_sections([Section(id="s-0", book_id="b-1", section_index=0,
                                     raw_text="x", section_type="chapter")])
        store.save_translation(Translation(
            id="t-0", section_id="s-0", book_id="b-1",
            target_age=5, status="completed", summary="End of vol 1",
        ))
        summaries = store.get_series_recent_summaries("s1", 5, limit=3)
        assert summaries == ["End of vol 1"]
