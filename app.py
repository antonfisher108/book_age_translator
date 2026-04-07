"""Streamlit web UI for Book Age Translator."""

import os
import tempfile
from pathlib import Path

import streamlit as st

from book_age_translator.config import ensure_db_dir, DEFAULT_MODEL
from book_age_translator.models import Book
from book_age_translator.store import Store
from book_age_translator.parsers import get_parser
from book_age_translator.sectioner import detect_sections
from book_age_translator.translator import Translator, _merge_style_updates
from book_age_translator.pipeline import Pipeline
from book_age_translator.exporter import export_epub, export_pdf
from book_age_translator.models import StyleGuide, Translation


st.set_page_config(page_title="Book Age Translator", page_icon="📖", layout="wide")

# --- Session state init ---
if "store" not in st.session_state:
    db_path = ensure_db_dir()
    st.session_state.store = Store(str(db_path))
if "translating" not in st.session_state:
    st.session_state.translating = False

store = st.session_state.store


def main():
    st.title("Book Age Translator")
    st.markdown("Adapt books for any age group with AI-powered translation and ~10x condensation.")

    tab_translate, tab_library, tab_export = st.tabs(["Translate", "Library", "Export"])

    with tab_translate:
        render_translate_tab()

    with tab_library:
        render_library_tab()

    with tab_export:
        render_export_tab()


def render_translate_tab():
    col1, col2 = st.columns([2, 1])

    with col1:
        uploaded = st.file_uploader(
            "Upload a book",
            type=["pdf", "epub", "mobi"],
            help="Supports PDF, EPUB, and MOBI formats. Books up to 10,000 pages.",
        )

    with col2:
        target_age = st.slider("Target reader age", min_value=3, max_value=18, value=7)
        series_id = st.text_input("Series ID (optional)", placeholder="e.g., harry-potter")
        series_order = st.number_input("Volume number", min_value=0, value=0, step=1)
        model = st.selectbox("Model", [DEFAULT_MODEL, "claude-sonnet-4-20250514", "claude-haiku-4-5-20251001"])

    if uploaded is None:
        st.info("Upload a PDF, EPUB, or MOBI file to get started.")
        return

    # Save uploaded file to temp
    suffix = Path(uploaded.name).suffix
    with tempfile.NamedTemporaryFile(delete=False, suffix=suffix) as tmp:
        tmp.write(uploaded.getvalue())
        tmp_path = tmp.name

    # Parse preview
    with st.expander("Section Preview (Dry Run)", expanded=True):
        try:
            parser = get_parser(tmp_path)
            result = parser.parse(tmp_path)
            book_title = result.title or Path(uploaded.name).stem
            st.write(f"**Title:** {book_title}")
            st.write(f"**Author:** {result.author or 'Unknown'}")
            st.write(f"**Pages:** {len(result.raw_pages)}")

            sections = detect_sections(result, "preview")
            st.write(f"**Sections detected:** {len(sections)}")

            section_data = []
            for s in sections:
                section_data.append({
                    "Index": s.section_index,
                    "Title": s.title,
                    "Characters": s.char_count,
                    "Type": s.section_type,
                })
            st.dataframe(section_data, use_container_width=True)
        except Exception as e:
            st.error(f"Failed to parse: {e}")
            return

    # API key check
    api_key = os.environ.get("ANTHROPIC_API_KEY", "")
    if not api_key:
        api_key = st.text_input("Anthropic API Key", type="password",
                                help="Set ANTHROPIC_API_KEY env var or enter here")
    if not api_key:
        st.warning("Enter your Anthropic API key to start translating.")
        return

    # Translate button
    if st.button("Translate", type="primary", disabled=st.session_state.translating):
        st.session_state.translating = True
        _run_translation(tmp_path, target_age, series_id or None, series_order, api_key, model)
        st.session_state.translating = False


def _run_translation(file_path, target_age, series_id, series_order, api_key, model):
    """Run the full translation pipeline with progress tracking."""
    translator = Translator(api_key=api_key, model=model)
    abs_path = str(Path(file_path).resolve())

    # Parse
    with st.spinner("Parsing book..."):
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
        store.upsert_book(book)

    # Section
    with st.spinner("Detecting sections..."):
        sections = detect_sections(result, book.id)
        store.save_sections(sections)

    st.success(f"Found {len(sections)} sections. Starting translation...")

    # Translate with progress
    progress = st.progress(0)
    status_text = st.empty()

    guide = store.get_style_guide(book.id, target_age)
    if not guide and series_id:
        series_guide = store.get_series_style_guide(series_id, target_age)
        if series_guide:
            guide = StyleGuide(
                book_id=book.id, series_id=series_id, target_age=target_age,
                voice_description=series_guide.voice_description,
                vocabulary_notes=series_guide.vocabulary_notes,
                character_names=series_guide.character_names,
                recurring_themes=series_guide.recurring_themes,
            )
            store.save_style_guide(guide)

    if not guide:
        guide = StyleGuide(book_id=book.id, series_id=series_id, target_age=target_age)

    total = len(sections)
    completed = 0
    failed = 0

    for i, section in enumerate(sections):
        existing = store.get_translation(section.id, target_age)
        if existing and existing.status == "completed":
            completed += 1
            progress.progress((i + 1) / total)
            continue

        status_text.markdown(f"**[{i+1}/{total}]** Translating: *{section.title}*")

        translation = existing or Translation(
            section_id=section.id, book_id=book.id, target_age=target_age,
        )
        translation.status = "in_progress"
        store.save_translation(translation)

        summaries = store.get_recent_summaries(book.id, target_age, 10)
        is_first = section.section_index == 0

        if is_first and series_id and not summaries:
            series_summaries = store.get_series_recent_summaries(series_id, target_age, 3)
            summaries = series_summaries + summaries

        try:
            translated_text, summary, style_updates = translator.translate_section(
                section=section,
                target_age=target_age,
                style_guide=guide if guide.voice_description else None,
                preceding_summaries=summaries,
                is_first_section=is_first and not guide.voice_description,
            )
            translation.translated_text = translated_text
            translation.summary = summary
            translation.status = "completed"
            store.save_translation(translation)

            guide = _merge_style_updates(guide, style_updates)
            store.save_style_guide(guide)
            completed += 1
        except Exception as e:
            translation.status = "failed"
            store.save_translation(translation)
            failed += 1
            st.warning(f"Section '{section.title}' failed: {e}")

        progress.progress((i + 1) / total)

    status_text.empty()
    progress.empty()

    if failed:
        st.warning(f"Done: {completed} translated, {failed} failed out of {total} sections.")
    else:
        st.success(f"All {completed} sections translated successfully!")
        st.balloons()


def render_library_tab():
    books = store.get_all_books()
    if not books:
        st.info("No books translated yet. Upload one in the Translate tab.")
        return

    for book in books:
        with st.expander(f"{book.title} ({book.file_format.upper()})", expanded=False):
            col1, col2 = st.columns(2)
            with col1:
                st.write(f"**Author:** {book.author or 'Unknown'}")
                st.write(f"**Pages:** {book.total_pages}")
                if book.series_id:
                    st.write(f"**Series:** {book.series_id} (Vol. {book.series_order})")
            with col2:
                sections = store.get_sections(book.id)
                st.write(f"**Sections:** {len(sections)}")

                # Find all ages with translations
                ages = set()
                for s in sections:
                    rows = store.conn.execute(
                        "SELECT DISTINCT target_age FROM translations WHERE section_id=?",
                        (s.id,),
                    ).fetchall()
                    for r in rows:
                        ages.add(r[0])

                for age in sorted(ages):
                    translations = store.get_translations(book.id, age)
                    done = sum(1 for t in translations if t.status == "completed")
                    total = len(translations)
                    st.write(f"Age {age}: {done}/{total} sections complete")


def render_export_tab():
    books = store.get_all_books()
    if not books:
        st.info("No books to export yet.")
        return

    book_options = {f"{b.title} ({b.file_format})": b for b in books}
    selected = st.selectbox("Select book", list(book_options.keys()))
    book = book_options[selected]

    # Find available ages
    sections = store.get_sections(book.id)
    ages = set()
    for s in sections:
        rows = store.conn.execute(
            "SELECT DISTINCT target_age FROM translations WHERE section_id=? AND status='completed'",
            (s.id,),
        ).fetchall()
        for r in rows:
            ages.add(r[0])

    if not ages:
        st.warning("No completed translations for this book.")
        return

    age = st.selectbox("Target age", sorted(ages))
    fmt = st.radio("Format", ["Both (EPUB + PDF)", "EPUB only", "PDF only"], horizontal=True)

    if st.button("Generate Export", type="primary"):
        safe_title = "".join(c if c.isalnum() or c in " -_" else "" for c in book.title).strip() or "book"

        if fmt in ("Both (EPUB + PDF)", "EPUB only"):
            with tempfile.NamedTemporaryFile(suffix=".epub", delete=False) as f:
                epub_path = f.name
            export_epub(store, book, age, epub_path)
            with open(epub_path, "rb") as f:
                st.download_button(
                    "Download EPUB",
                    data=f.read(),
                    file_name=f"{safe_title}_age{age}.epub",
                    mime="application/epub+zip",
                )
            os.unlink(epub_path)

        if fmt in ("Both (EPUB + PDF)", "PDF only"):
            with tempfile.NamedTemporaryFile(suffix=".pdf", delete=False) as f:
                pdf_path = f.name
            export_pdf(store, book, age, pdf_path)
            with open(pdf_path, "rb") as f:
                st.download_button(
                    "Download PDF",
                    data=f.read(),
                    file_name=f"{safe_title}_age{age}.pdf",
                    mime="application/pdf",
                )
            os.unlink(pdf_path)

        st.success("Export ready! Click the download buttons above.")


if __name__ == "__main__":
    main()
