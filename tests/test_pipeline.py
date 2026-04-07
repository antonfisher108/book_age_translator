"""Tests for the pipeline module."""

import os
import tempfile
import pytest
from unittest.mock import MagicMock, patch

import fitz

from book_age_translator.models import Book, Section, Translation, StyleGuide
from book_age_translator.store import Store
from book_age_translator.pipeline import Pipeline


@pytest.fixture
def db():
    fd, path = tempfile.mkstemp(suffix=".db")
    os.close(fd)
    s = Store(path)
    yield s
    s.close()
    os.unlink(path)


@pytest.fixture
def sample_pdf():
    path = tempfile.mktemp(suffix=".pdf")
    doc = fitz.open()
    for i in range(3):
        page = doc.new_page()
        tw = fitz.TextWriter(page.rect)
        tw.append((72, 72), f"Chapter {i+1} content here. " * 20, fontsize=11)
        tw.write_text(page)
    doc.set_toc([
        [1, "Chapter 1", 1],
        [1, "Chapter 2", 2],
        [1, "Chapter 3", 3],
    ])
    doc.save(path)
    doc.close()
    yield path
    os.unlink(path)


@pytest.fixture
def mock_translator():
    t = MagicMock()
    t.translate_section.return_value = (
        "Translated text for kids.",
        "A summary of this section.",
        {"voice_notes": "Warm tone", "new_characters": "Bob: a cat"},
    )
    return t


class TestPipelineDryRun:
    def test_dry_run_parses_and_sections(self, db, sample_pdf):
        pipeline = Pipeline(store=db)
        book = pipeline.process_book(sample_pdf, target_age=5, dry_run=True)
        assert book.title is not None
        assert book.total_pages == 3
        sections = db.get_sections(book.id)
        assert len(sections) == 3

    def test_dry_run_no_translations_created(self, db, sample_pdf):
        pipeline = Pipeline(store=db)
        book = pipeline.process_book(sample_pdf, target_age=5, dry_run=True)
        translations = db.get_translations(book.id, 5)
        assert len(translations) == 0

    def test_dry_run_no_translator_needed(self, db, sample_pdf):
        pipeline = Pipeline(store=db, translator=None)
        book = pipeline.process_book(sample_pdf, target_age=5, dry_run=True)
        assert book is not None


class TestPipelineTranslation:
    def test_translates_all_sections(self, db, sample_pdf, mock_translator):
        pipeline = Pipeline(store=db, translator=mock_translator)
        book = pipeline.process_book(sample_pdf, target_age=7)
        translations = db.get_translations(book.id, 7)
        completed = [t for t in translations if t.status == "completed"]
        assert len(completed) == 3
        assert mock_translator.translate_section.call_count == 3

    def test_creates_style_guide(self, db, sample_pdf, mock_translator):
        pipeline = Pipeline(store=db, translator=mock_translator)
        book = pipeline.process_book(sample_pdf, target_age=7)
        guide = db.get_style_guide(book.id, 7)
        assert guide is not None
        assert "Warm tone" in guide.voice_description

    def test_stores_summaries(self, db, sample_pdf, mock_translator):
        pipeline = Pipeline(store=db, translator=mock_translator)
        book = pipeline.process_book(sample_pdf, target_age=7)
        summaries = db.get_recent_summaries(book.id, 7, limit=10)
        assert len(summaries) == 3
        assert all("summary" in s.lower() for s in summaries)

    def test_raises_without_translator(self, db, sample_pdf):
        pipeline = Pipeline(store=db, translator=None)
        with pytest.raises(RuntimeError, match="Translator required"):
            pipeline.process_book(sample_pdf, target_age=5)


class TestPipelineResumability:
    def test_resumes_from_existing_book(self, db, sample_pdf, mock_translator):
        pipeline = Pipeline(store=db, translator=mock_translator)
        # First run
        book = pipeline.process_book(sample_pdf, target_age=5)
        assert mock_translator.translate_section.call_count == 3

        # Second run - should skip all completed
        mock_translator.reset_mock()
        book2 = pipeline.process_book(sample_pdf, target_age=5)
        assert mock_translator.translate_section.call_count == 0
        assert book.id == book2.id

    def test_retranslate_flag_retranslates(self, db, sample_pdf, mock_translator):
        pipeline = Pipeline(store=db, translator=mock_translator)
        pipeline.process_book(sample_pdf, target_age=5)
        assert mock_translator.translate_section.call_count == 3

        mock_translator.reset_mock()
        pipeline.process_book(sample_pdf, target_age=5, retranslate=True)
        assert mock_translator.translate_section.call_count == 3

    def test_resumes_partial_translation(self, db, sample_pdf, mock_translator):
        pipeline = Pipeline(store=db, translator=mock_translator)
        # Parse only
        book = pipeline.process_book(sample_pdf, target_age=5, dry_run=True)
        sections = db.get_sections(book.id)

        # Manually mark first section as completed
        t = Translation(
            section_id=sections[0].id, book_id=book.id, target_age=5,
            translated_text="Already done", summary="Done", status="completed",
        )
        db.save_translation(t)

        # Now translate - should only do 2
        pipeline.process_book(sample_pdf, target_age=5)
        assert mock_translator.translate_section.call_count == 2


class TestPipelineFailure:
    def test_failed_section_marked_failed(self, db, sample_pdf):
        failing_translator = MagicMock()
        failing_translator.translate_section.side_effect = RuntimeError("API down")

        pipeline = Pipeline(store=db, translator=failing_translator)
        book = pipeline.process_book(sample_pdf, target_age=5)
        translations = db.get_translations(book.id, 5)
        assert all(t.status == "failed" for t in translations)

    def test_failure_doesnt_stop_other_sections(self, db, sample_pdf):
        translator = MagicMock()
        call_count = [0]

        def side_effect(**kwargs):
            call_count[0] += 1
            if call_count[0] == 2:
                raise RuntimeError("Flaky failure")
            return ("Translated.", "Summary.", {})

        translator.translate_section.side_effect = side_effect

        pipeline = Pipeline(store=db, translator=translator)
        book = pipeline.process_book(sample_pdf, target_age=5)
        translations = db.get_translations(book.id, 5)
        completed = [t for t in translations if t.status == "completed"]
        failed = [t for t in translations if t.status == "failed"]
        assert len(completed) == 2
        assert len(failed) == 1


class TestPipelineSeries:
    def test_series_inherits_style_guide(self, db, sample_pdf, mock_translator):
        pipeline = Pipeline(store=db, translator=mock_translator)

        # Translate vol 1
        book1 = pipeline.process_book(
            sample_pdf, target_age=5, series_id="test-series", series_order=1
        )

        # Vol 2 should inherit style guide
        mock_translator.reset_mock()
        book2_path = tempfile.mktemp(suffix=".pdf")
        doc = fitz.open()
        page = doc.new_page()
        tw = fitz.TextWriter(page.rect)
        tw.append((72, 72), "Volume 2 content here.", fontsize=11)
        tw.write_text(page)
        doc.set_toc([[1, "Chapter 1", 1]])
        doc.save(book2_path)
        doc.close()

        try:
            book2 = pipeline.process_book(
                book2_path, target_age=5, series_id="test-series", series_order=2
            )
            guide = db.get_style_guide(book2.id, 5)
            assert guide is not None
            # Should have inherited voice from series
            assert guide.voice_description != ""
        finally:
            os.unlink(book2_path)

    def test_series_id_stored_on_book(self, db, sample_pdf, mock_translator):
        pipeline = Pipeline(store=db, translator=mock_translator)
        book = pipeline.process_book(
            sample_pdf, target_age=5, series_id="my-series", series_order=3
        )
        assert book.series_id == "my-series"
        assert book.series_order == 3
        stored = db.get_book(book.id)
        assert stored.series_id == "my-series"
