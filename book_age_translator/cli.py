"""CLI interface using Click."""

import sys
from pathlib import Path
from typing import Optional

import click

from book_age_translator.config import (
    DEFAULT_MODEL, ensure_db_dir, get_api_key,
)
from book_age_translator.store import Store
from book_age_translator.translator import Translator
from book_age_translator.pipeline import Pipeline
from book_age_translator.exporter import export_epub, export_pdf


@click.group()
@click.option("--db-path", type=click.Path(), default=None,
              help="Path to SQLite database (default: ~/.book_age_translator/store.db)")
@click.pass_context
def cli(ctx, db_path):
    """Book Age Translator - Adapt books for any age group."""
    ctx.ensure_object(dict)
    db = ensure_db_dir(Path(db_path) if db_path else None)
    ctx.obj["db_path"] = str(db)


@cli.command()
@click.argument("file_path", type=click.Path(exists=True))
@click.option("--age", "-a", type=int, required=True,
              help="Target age for adaptation (e.g., 4, 7, 11)")
@click.option("--series", "-s", type=str, default=None,
              help="Series identifier for multi-volume continuity")
@click.option("--series-order", type=int, default=0,
              help="Order within series (default: 0)")
@click.option("--model", "-m", type=str, default=DEFAULT_MODEL,
              help=f"Claude model to use (default: {DEFAULT_MODEL})")
@click.option("--dry-run", is_flag=True, default=False,
              help="Parse and show sections without translating")
@click.option("--retranslate", is_flag=True, default=False,
              help="Force retranslation of all sections")
@click.pass_context
def translate(ctx, file_path, age, series, series_order, model, dry_run, retranslate):
    """Translate a book for a target age group."""
    store = Store(ctx.obj["db_path"])

    translator = None
    if not dry_run:
        api_key = get_api_key()
        translator = Translator(api_key=api_key, model=model)

    pipeline = Pipeline(store=store, translator=translator)

    try:
        book = pipeline.process_book(
            file_path=file_path,
            target_age=age,
            series_id=series,
            series_order=series_order,
            dry_run=dry_run,
            retranslate=retranslate,
        )
        if not dry_run:
            click.echo(f"\nDone! Book '{book.title}' translated for age {age}.")
            click.echo(f"Use 'book-age-translator export' to generate EPUB/PDF output.")
    except Exception as e:
        click.echo(f"Error: {e}", err=True)
        sys.exit(1)
    finally:
        store.close()


@cli.command()
@click.argument("identifier")
@click.pass_context
def status(ctx, identifier):
    """Show translation status for a book (by file path or book ID)."""
    store = Store(ctx.obj["db_path"])
    try:
        book = store.find_book_by_path(str(Path(identifier).resolve()))
        if not book:
            book = store.get_book(identifier)
        if not book:
            click.echo(f"Book not found: {identifier}")
            return

        sections = store.get_sections(book.id)
        click.echo(f"Book: {book.title}")
        click.echo(f"Author: {book.author or 'Unknown'}")
        click.echo(f"Format: {book.file_format}")
        click.echo(f"Sections: {len(sections)}")
        click.echo()

        # Check all age groups that have translations
        ages = set()
        for s in sections:
            rows = store.conn.execute(
                "SELECT DISTINCT target_age FROM translations WHERE section_id=?",
                (s.id,),
            ).fetchall()
            for r in rows:
                ages.add(r[0])

        if not ages:
            click.echo("No translations yet.")
            return

        for age in sorted(ages):
            translations = store.get_translations(book.id, age)
            completed = sum(1 for t in translations if t.status == "completed")
            pending = sum(1 for t in translations if t.status == "pending")
            failed = sum(1 for t in translations if t.status == "failed")
            in_prog = sum(1 for t in translations if t.status == "in_progress")
            click.echo(f"Age {age}: {completed} completed, {pending} pending, "
                        f"{in_prog} in progress, {failed} failed")
    finally:
        store.close()


@cli.command("export")
@click.argument("identifier")
@click.option("--age", "-a", type=int, required=True,
              help="Target age to export")
@click.option("--output", "-o", type=click.Path(), default=None,
              help="Output file path (auto-generated if not specified)")
@click.option("--format", "-f", "fmt", type=click.Choice(["epub", "pdf", "both"]),
              default="both", help="Output format (default: both)")
@click.pass_context
def export_cmd(ctx, identifier, age, output, fmt):
    """Export translated book to EPUB and/or PDF."""
    store = Store(ctx.obj["db_path"])
    try:
        book = store.find_book_by_path(str(Path(identifier).resolve()))
        if not book:
            book = store.get_book(identifier)
        if not book:
            click.echo(f"Book not found: {identifier}")
            return

        safe_title = "".join(c if c.isalnum() or c in " -_" else "" for c in book.title).strip()
        if not safe_title:
            safe_title = "translated_book"
        base_name = f"{safe_title}_age{age}"

        if fmt in ("epub", "both"):
            epub_path = output if (output and fmt == "epub") else f"{base_name}.epub"
            export_epub(store, book, age, epub_path)
            click.echo(f"EPUB written: {epub_path}")

        if fmt in ("pdf", "both"):
            pdf_path = output if (output and fmt == "pdf") else f"{base_name}.pdf"
            export_pdf(store, book, age, pdf_path)
            click.echo(f"PDF written: {pdf_path}")

    except Exception as e:
        click.echo(f"Error: {e}", err=True)
        sys.exit(1)
    finally:
        store.close()


@cli.command("list")
@click.option("--series", "-s", type=str, default=None,
              help="Filter by series ID")
@click.pass_context
def list_books(ctx, series):
    """List all books in the database."""
    store = Store(ctx.obj["db_path"])
    try:
        if series:
            books = store.get_books_in_series(series)
        else:
            books = store.get_all_books()

        if not books:
            click.echo("No books found.")
            return

        for b in books:
            series_info = f" [series: {b.series_id} #{b.series_order}]" if b.series_id else ""
            click.echo(f"  {b.id[:8]}  {b.title} ({b.file_format}){series_info}")
            click.echo(f"           {b.file_path}")
    finally:
        store.close()
