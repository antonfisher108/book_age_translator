"""Orchestrator: parse -> section -> translate -> store."""

import sys
from pathlib import Path
from typing import Optional

import click

from book_age_translator.models import Book, Section, Translation, StyleGuide
from book_age_translator.parsers import get_parser
from book_age_translator.sectioner import detect_sections
from book_age_translator.translator import Translator, _merge_style_updates
from book_age_translator.store import Store
from book_age_translator.config import SUMMARY_WINDOW, SERIES_CARRYOVER_SUMMARIES


class Pipeline:
    def __init__(self, store: Store, translator: Optional[Translator] = None):
        self.store = store
        self.translator = translator

    def process_book(
        self,
        file_path: str,
        target_age: int,
        series_id: Optional[str] = None,
        series_order: int = 0,
        dry_run: bool = False,
        retranslate: bool = False,
    ) -> Book:
        """Full pipeline: parse, section, translate, store."""
        abs_path = str(Path(file_path).resolve())

        # Check for existing book record (resumability)
        book = self.store.find_book_by_path(abs_path)
        sections = []

        if book:
            sections = self.store.get_sections(book.id)
            click.echo(f"Found existing book record: {book.title} ({len(sections)} sections)")
            if series_id:
                book.series_id = series_id
                book.series_order = series_order
                self.store.upsert_book(book)
        else:
            # Parse
            click.echo(f"Parsing: {file_path}")
            parser = get_parser(abs_path)
            result = parser.parse(abs_path)

            ext = Path(abs_path).suffix.lower().lstrip(".")
            book = Book(
                title=result.title or Path(file_path).stem,
                author=result.author,
                file_path=abs_path,
                file_format=ext,
                series_id=series_id,
                series_order=series_order,
                total_pages=len(result.raw_pages),
            )
            self.store.upsert_book(book)

            # Section
            click.echo(f"Detecting sections...")
            sections = detect_sections(result, book.id)
            self.store.save_sections(sections)
            click.echo(f"Found {len(sections)} sections")

        if dry_run:
            click.echo("\n--- Dry Run: Sections detected ---")
            for s in sections:
                click.echo(f"  [{s.section_index}] {s.title} ({s.char_count} chars)")
            return book

        if not self.translator:
            raise RuntimeError("Translator required for non-dry-run mode")

        # Handle retranslate flag
        if retranslate:
            click.echo("Retranslate requested: clearing existing translations")
            self.store.reset_translations(book.id, target_age)

        # Translate
        self._translate_sections(book, sections, target_age)

        return book

    def _translate_sections(self, book: Book, sections: list[Section], target_age: int):
        """Translate all pending sections for a book."""
        total = len(sections)

        # Load or initialize style guide
        guide = self.store.get_style_guide(book.id, target_age)
        if not guide and book.series_id:
            # Try to inherit from series
            series_guide = self.store.get_series_style_guide(book.series_id, target_age)
            if series_guide:
                guide = StyleGuide(
                    book_id=book.id,
                    series_id=book.series_id,
                    target_age=target_age,
                    voice_description=series_guide.voice_description,
                    vocabulary_notes=series_guide.vocabulary_notes,
                    character_names=series_guide.character_names,
                    recurring_themes=series_guide.recurring_themes,
                )
                self.store.save_style_guide(guide)
                click.echo("Inherited style guide from series")

        if not guide:
            guide = StyleGuide(book_id=book.id, series_id=book.series_id, target_age=target_age)

        completed = 0
        skipped = 0

        for section in sections:
            # Check if already translated
            existing = self.store.get_translation(section.id, target_age)
            if existing and existing.status == "completed":
                skipped += 1
                continue

            # Create or update translation record as in_progress
            translation = existing or Translation(
                section_id=section.id,
                book_id=book.id,
                target_age=target_age,
            )
            translation.status = "in_progress"
            self.store.save_translation(translation)

            # Gather context
            summaries = self.store.get_recent_summaries(book.id, target_age, SUMMARY_WINDOW)

            # For first section of a series volume, prepend series summaries
            is_first = section.section_index == 0
            if is_first and book.series_id and not summaries:
                series_summaries = self.store.get_series_recent_summaries(
                    book.series_id, target_age, SERIES_CARRYOVER_SUMMARIES
                )
                summaries = series_summaries + summaries

            # Translate
            idx = section.section_index + 1
            click.echo(f"[{idx}/{total}] Translating: {section.title}...")

            try:
                translated_text, summary, style_updates = self.translator.translate_section(
                    section=section,
                    target_age=target_age,
                    style_guide=guide if guide.voice_description else None,
                    preceding_summaries=summaries,
                    is_first_section=is_first and not guide.voice_description,
                )

                translation.translated_text = translated_text
                translation.summary = summary
                translation.status = "completed"
                self.store.save_translation(translation)

                # Update style guide
                guide = _merge_style_updates(guide, style_updates)
                self.store.save_style_guide(guide)

                completed += 1

            except Exception as e:
                translation.status = "failed"
                self.store.save_translation(translation)
                click.echo(f"  FAILED: {e}", err=True)

        if skipped:
            click.echo(f"Skipped {skipped} already-completed sections")
        click.echo(f"Translated {completed} sections for age {target_age}")
