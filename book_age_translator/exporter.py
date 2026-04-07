"""Export translated content to EPUB and PDF formats."""

from pathlib import Path
from typing import Optional

from ebooklib import epub
from fpdf import FPDF

from book_age_translator.models import Book, Translation
from book_age_translator.store import Store


def export_epub(
    store: Store,
    book: Book,
    target_age: int,
    output_path: str,
):
    """Generate an EPUB file from translated sections."""
    translations = store.get_translations(book.id, target_age)
    completed = [t for t in translations if t.status == "completed"]

    if not completed:
        raise ValueError("No completed translations found")

    sections = store.get_sections(book.id)
    section_map = {s.id: s for s in sections}

    # Create EPUB
    epub_book = epub.EpubBook()
    epub_book.set_identifier(book.id)
    epub_book.set_title(f"{book.title} (Age {target_age} Adaptation)")
    epub_book.set_language("en")
    if book.author:
        epub_book.add_author(book.author)

    # Add chapters
    chapters = []
    toc = []
    for t in completed:
        section = section_map.get(t.section_id)
        title = section.title if section else f"Section"

        # Convert text to HTML paragraphs
        html_paragraphs = []
        for para in t.translated_text.split("\n\n"):
            para = para.strip()
            if para:
                # Escape HTML entities
                para = para.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
                html_paragraphs.append(f"<p>{para}</p>")

        chapter_html = f"<h1>{_escape_html(title)}</h1>\n" + "\n".join(html_paragraphs)

        ch = epub.EpubHtml(
            title=title,
            file_name=f"chapter_{t.id[:8]}.xhtml",
            lang="en",
        )
        ch.content = f"""<?xml version='1.0' encoding='utf-8'?>
<html xmlns="http://www.w3.org/1999/xhtml">
<head><title>{_escape_html(title)}</title></head>
<body>
{chapter_html}
</body>
</html>"""

        epub_book.add_item(ch)
        chapters.append(ch)
        toc.append(ch)

    # Add navigation
    epub_book.toc = toc
    epub_book.add_item(epub.EpubNcx())
    epub_book.add_item(epub.EpubNav())
    epub_book.spine = ["nav"] + chapters

    # Write
    epub.write_epub(output_path, epub_book)


def export_pdf(
    store: Store,
    book: Book,
    target_age: int,
    output_path: str,
):
    """Generate a PDF file from translated sections."""
    translations = store.get_translations(book.id, target_age)
    completed = [t for t in translations if t.status == "completed"]

    if not completed:
        raise ValueError("No completed translations found")

    sections = store.get_sections(book.id)
    section_map = {s.id: s for s in sections}

    pdf = FPDF()
    pdf.set_auto_page_break(auto=True, margin=25)

    # Use built-in fonts (no external font files needed)
    pdf.add_page()

    # Title page
    pdf.set_font("Helvetica", "B", 24)
    pdf.cell(0, 40, "", ln=True)  # spacer
    title_text = f"{book.title}"
    pdf.multi_cell(0, 12, title_text, align="C")
    pdf.ln(10)

    pdf.set_font("Helvetica", "I", 14)
    pdf.cell(0, 10, f"Adapted for Age {target_age}", ln=True, align="C")
    if book.author:
        pdf.ln(5)
        pdf.cell(0, 10, f"Original by {book.author}", ln=True, align="C")

    # Chapters
    for t in completed:
        section = section_map.get(t.section_id)
        title = section.title if section else "Section"

        pdf.add_page()
        pdf.set_font("Helvetica", "B", 16)
        pdf.multi_cell(0, 10, title)
        pdf.ln(5)

        pdf.set_font("Helvetica", "", 11)
        # Write paragraphs
        for para in t.translated_text.split("\n\n"):
            para = para.strip()
            if para:
                # fpdf2 handles UTF-8 with built-in fonts for Latin chars
                safe_text = para.encode("latin-1", errors="replace").decode("latin-1")
                pdf.multi_cell(0, 6, safe_text)
                pdf.ln(3)

    pdf.output(output_path)


def _escape_html(text: str) -> str:
    return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
