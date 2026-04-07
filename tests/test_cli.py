"""Tests for the CLI module using Click's test runner."""

import os
import tempfile
import pytest
from unittest.mock import patch, MagicMock
from click.testing import CliRunner

import fitz

from book_age_translator.cli import cli
from book_age_translator.models import Book, Section, Translation
from book_age_translator.store import Store


@pytest.fixture
def runner():
    return CliRunner()


@pytest.fixture
def db_path():
    fd, path = tempfile.mkstemp(suffix=".db")
    os.close(fd)
    yield path
    os.unlink(path)


@pytest.fixture
def sample_pdf():
    path = tempfile.mktemp(suffix=".pdf")
    doc = fitz.open()
    for i in range(2):
        page = doc.new_page()
        tw = fitz.TextWriter(page.rect)
        tw.append((72, 72), f"Chapter {i+1} text. " * 15, fontsize=11)
        tw.write_text(page)
    doc.set_toc([[1, "Chapter 1", 1], [1, "Chapter 2", 2]])
    doc.save(path)
    doc.close()
    yield path
    os.unlink(path)


@pytest.fixture
def populated_db(db_path, sample_pdf):
    """A database with a book, sections, and completed translations."""
    store = Store(db_path)
    book = Book(id="b-1", title="Test Book", author="Auth", file_path=str(sample_pdf),
                file_format="pdf", total_pages=2)
    store.upsert_book(book)
    sections = [
        Section(id=f"s-{i}", book_id="b-1", section_index=i, section_type="chapter",
                title=f"Chapter {i+1}", raw_text=f"Content {i}", char_count=9)
        for i in range(2)
    ]
    store.save_sections(sections)
    for i in range(2):
        store.save_translation(Translation(
            id=f"t-{i}", section_id=f"s-{i}", book_id="b-1",
            target_age=5, status="completed",
            translated_text=f"Kids version {i+1}.",
        ))
    store.close()
    return db_path


class TestCliTranslate:
    def test_dry_run(self, runner, db_path, sample_pdf):
        result = runner.invoke(cli, ["--db-path", db_path, "translate", sample_pdf, "--age", "5", "--dry-run"])
        assert result.exit_code == 0
        assert "Dry Run" in result.output
        assert "Chapter 1" in result.output
        assert "Chapter 2" in result.output

    def test_missing_age_flag(self, runner, db_path, sample_pdf):
        result = runner.invoke(cli, ["--db-path", db_path, "translate", sample_pdf])
        assert result.exit_code != 0
        assert "Missing" in result.output or "required" in result.output.lower()

    def test_nonexistent_file(self, runner, db_path):
        result = runner.invoke(cli, ["--db-path", db_path, "translate", "/no/such/file.pdf", "--age", "5"])
        assert result.exit_code != 0


class TestCliStatus:
    def test_status_shows_book_info(self, runner, populated_db, sample_pdf):
        result = runner.invoke(cli, ["--db-path", populated_db, "status", sample_pdf])
        assert result.exit_code == 0
        assert "Test Book" in result.output
        assert "Sections: 2" in result.output

    def test_status_shows_translation_counts(self, runner, populated_db, sample_pdf):
        result = runner.invoke(cli, ["--db-path", populated_db, "status", sample_pdf])
        assert "completed" in result.output

    def test_status_not_found(self, runner, db_path):
        result = runner.invoke(cli, ["--db-path", db_path, "status", "nonexistent"])
        assert "not found" in result.output.lower() or "Book not found" in result.output

    def test_status_by_book_id(self, runner, populated_db):
        result = runner.invoke(cli, ["--db-path", populated_db, "status", "b-1"])
        assert result.exit_code == 0
        assert "Test Book" in result.output


class TestCliExport:
    def test_export_both(self, runner, populated_db):
        with runner.isolated_filesystem():
            result = runner.invoke(cli, [
                "--db-path", populated_db, "export", "b-1", "--age", "5",
            ])
            assert result.exit_code == 0
            assert "EPUB written" in result.output
            assert "PDF written" in result.output

    def test_export_epub_only(self, runner, populated_db):
        with runner.isolated_filesystem():
            result = runner.invoke(cli, [
                "--db-path", populated_db, "export", "b-1", "--age", "5",
                "--format", "epub",
            ])
            assert result.exit_code == 0
            assert "EPUB written" in result.output
            assert "PDF" not in result.output

    def test_export_pdf_only(self, runner, populated_db):
        with runner.isolated_filesystem():
            result = runner.invoke(cli, [
                "--db-path", populated_db, "export", "b-1", "--age", "5",
                "--format", "pdf",
            ])
            assert result.exit_code == 0
            assert "PDF written" in result.output
            assert "EPUB" not in result.output

    def test_export_not_found(self, runner, db_path):
        result = runner.invoke(cli, [
            "--db-path", db_path, "export", "nonexistent", "--age", "5",
        ])
        assert "not found" in result.output.lower() or "Book not found" in result.output

    def test_export_custom_output(self, runner, populated_db):
        with runner.isolated_filesystem():
            result = runner.invoke(cli, [
                "--db-path", populated_db, "export", "b-1", "--age", "5",
                "--format", "epub", "--output", "custom.epub",
            ])
            assert result.exit_code == 0
            assert os.path.exists("custom.epub")


class TestCliList:
    def test_list_books(self, runner, populated_db):
        result = runner.invoke(cli, ["--db-path", populated_db, "list"])
        assert result.exit_code == 0
        assert "Test Book" in result.output

    def test_list_empty(self, runner, db_path):
        result = runner.invoke(cli, ["--db-path", db_path, "list"])
        assert "No books found" in result.output

    def test_list_by_series(self, runner, db_path):
        store = Store(db_path)
        store.upsert_book(Book(id="b-1", title="Vol 1", series_id="s1", series_order=1))
        store.upsert_book(Book(id="b-2", title="Vol 2", series_id="s1", series_order=2))
        store.upsert_book(Book(id="b-3", title="Other Book"))
        store.close()

        result = runner.invoke(cli, ["--db-path", db_path, "list", "--series", "s1"])
        assert "Vol 1" in result.output
        assert "Vol 2" in result.output
        assert "Other Book" not in result.output
