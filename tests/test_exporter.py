"""Tests for the exporter module."""

import os
import tempfile
import pytest

from book_age_translator.models import Book, Section, Translation
from book_age_translator.store import Store
from book_age_translator.exporter import export_epub, export_pdf


@pytest.fixture
def store_with_translations():
    fd, path = tempfile.mkstemp(suffix=".db")
    os.close(fd)
    s = Store(path)

    book = Book(id="b-1", title="Test Book", author="Author", file_format="pdf")
    s.upsert_book(book)

    sections = [
        Section(id=f"s-{i}", book_id="b-1", section_index=i,
                section_type="chapter", title=f"Chapter {i+1}",
                raw_text=f"Original {i}", char_count=10)
        for i in range(3)
    ]
    s.save_sections(sections)

    for i in range(3):
        s.save_translation(Translation(
            id=f"t-{i}", section_id=f"s-{i}", book_id="b-1",
            target_age=5, status="completed",
            translated_text=f"Once upon a time in chapter {i+1}.\n\nThe end of chapter {i+1}.",
        ))

    yield s, book
    s.close()
    os.unlink(path)


class TestEpubExport:
    def test_creates_epub_file(self, store_with_translations):
        store, book = store_with_translations
        path = tempfile.mktemp(suffix=".epub")
        try:
            export_epub(store, book, 5, path)
            assert os.path.exists(path)
            assert os.path.getsize(path) > 0
        finally:
            if os.path.exists(path):
                os.unlink(path)

    def test_raises_on_no_translations(self, store_with_translations):
        store, book = store_with_translations
        with pytest.raises(ValueError, match="No completed"):
            export_epub(store, book, 99, "/tmp/nope.epub")


class TestPdfExport:
    def test_creates_pdf_file(self, store_with_translations):
        store, book = store_with_translations
        path = tempfile.mktemp(suffix=".pdf")
        try:
            export_pdf(store, book, 5, path)
            assert os.path.exists(path)
            assert os.path.getsize(path) > 0
        finally:
            if os.path.exists(path):
                os.unlink(path)

    def test_raises_on_no_translations(self, store_with_translations):
        store, book = store_with_translations
        with pytest.raises(ValueError, match="No completed"):
            export_pdf(store, book, 99, "/tmp/nope.pdf")
