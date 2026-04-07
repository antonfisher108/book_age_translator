# Book Age Translator

Adapt any book (PDF, EPUB, or MOBI) into age-appropriate material for young readers. Uses Claude AI to condense content ~10x while preserving plot, characters, and emotional arcs. Maintains consistent voice and style across chapters and multi-volume series.

## Features

- **Multi-format input**: PDF, EPUB, and MOBI books
- **Any target age**: Specify any age (3, 7, 12, etc.) and get appropriately adapted content
- **Smart sectioning**: Automatically detects chapters via TOC, headings, or heuristic patterns
- **Style continuity**: Evolving style guide + rolling summaries keep voice consistent across hundreds of sections
- **Multi-volume series**: Share character names, themes, and style across books in a series
- **Resumable**: Interrupted mid-book? Just re-run the same command — completed sections are skipped
- **Dual output**: Export as both EPUB and PDF
- **Large book support**: Handles 1,000–10,000+ page books by chunking intelligently
- **Web UI**: Optional Streamlit interface for visual, no-terminal usage

## Quick Start

### 1. Install

```bash
git clone https://github.com/antonfisher108/General.git
cd General
pip install -e .
```

### 2. Set your API key

```bash
export ANTHROPIC_API_KEY=sk-ant-...
```

### 3. Translate a book

```bash
# Preview what sections will be detected (no API calls)
book-age-translator translate mybook.pdf --age 5 --dry-run

# Translate for a 5-year-old
book-age-translator translate mybook.pdf --age 5

# Export to EPUB + PDF
book-age-translator export mybook.pdf --age 5
```

## CLI Reference

### `translate` — Parse and translate a book

```bash
book-age-translator translate <file> --age <N> [OPTIONS]
```

| Option | Description |
|--------|-------------|
| `--age, -a` | **Required.** Target reader age (e.g., 4, 7, 11, 15) |
| `--series, -s` | Series ID for multi-volume continuity (e.g., `"harry-potter"`) |
| `--series-order` | Volume number within series (default: 0) |
| `--model, -m` | Claude model (default: `claude-sonnet-4-20250514`) |
| `--dry-run` | Parse and show sections without translating |
| `--retranslate` | Discard existing translations and redo all sections |
| `--db-path` | Custom SQLite database path |

**Examples:**

```bash
# Translate a single book for 8-year-olds
book-age-translator translate war_and_peace.pdf --age 8

# Multi-volume series
book-age-translator translate fellowship.epub --age 7 --series lotr --series-order 1
book-age-translator translate two_towers.epub --age 7 --series lotr --series-order 2
book-age-translator translate return_king.epub --age 7 --series lotr --series-order 3

# Try a different age for the same book (original sections are reused)
book-age-translator translate fellowship.epub --age 4 --series lotr-toddler --series-order 1
```

### `export` — Generate EPUB and/or PDF output

```bash
book-age-translator export <file_or_id> --age <N> [OPTIONS]
```

| Option | Description |
|--------|-------------|
| `--age, -a` | **Required.** Which age adaptation to export |
| `--output, -o` | Output file path (auto-generated if omitted) |
| `--format, -f` | `epub`, `pdf`, or `both` (default: `both`) |

### `status` — Check translation progress

```bash
book-age-translator status <file_or_id>
```

Shows section count and per-age-group completion stats.

### `list` — List all books in the database

```bash
book-age-translator list [--series <id>]
```

## Web UI (Streamlit)

For a visual interface instead of the terminal:

```bash
pip install streamlit
streamlit run app.py
```

This opens a browser with:
- File upload for PDF/EPUB/MOBI
- Age slider
- Series configuration
- Real-time translation progress
- Download buttons for EPUB and PDF output

## How It Works

### Translation Pipeline

```
Input Book (PDF/EPUB/MOBI)
    |
    v
[1] PARSE — Extract text using PyMuPDF, ebooklib, or mobi
    |
    v
[2] SECTION — Detect chapters via TOC/headings/regex.
    |          Split oversized chapters (>30k chars) at paragraph boundaries.
    v
[3] TRANSLATE — For each section, call Claude with:
    |   - Age-appropriate system prompt
    |   - Evolving style guide (voice, vocabulary, characters, themes)
    |   - Rolling summaries of the last 10 sections
    |   Returns: adapted text + summary + style updates
    v
[4] STORE — Save to SQLite. Mark complete. Update style guide.
    |
    v
[5] EXPORT — Assemble all translated sections into EPUB + PDF
```

### Style Continuity System

When translating section N, Claude receives:

| Context | Purpose | Size |
|---------|---------|------|
| **Style guide** | Voice, vocabulary, character names, themes — evolves after each section | ~200 tokens |
| **Rolling summaries** | Last 10 section summaries for plot awareness | ~1,000 tokens |
| **Section text** | The actual content to translate | up to ~7,500 tokens |

This keeps total input well under 15k tokens per section regardless of book length.

### Multi-Volume Continuity

When starting volume 2+ of a series:
1. The style guide from the previous volume is inherited
2. The last 3 summaries from the previous volume are prepended
3. Character names, voice, and themes carry forward seamlessly

### Age Adaptation Guidelines

| Age | Style |
|-----|-------|
| 3–5 | ~5-word sentences, concrete nouns, basic emotions, picture-book narration |
| 6–8 | 8–12 word sentences, simple subplots, dialogue-driven, clear cause-and-effect |
| 9–12 | Full narrative, simplified vocabulary, chapter-book style |
| 13+ | Light simplification, preserve complexity, young-adult tone |

Ages between ranges are interpolated. You can specify any integer.

## Project Structure

```
book_age_translator/
    __init__.py
    __main__.py          # python -m book_age_translator
    cli.py               # Click CLI (translate, status, export, list)
    config.py            # Constants, env vars
    models.py            # Dataclasses: Book, Section, Translation, StyleGuide
    store.py             # SQLite persistence layer
    parsers/
        __init__.py      # Base types, factory, HTML utilities
        pdf_parser.py    # PyMuPDF
        epub_parser.py   # ebooklib
        mobi_parser.py   # mobi package
    sectioner.py         # Chapter detection + oversized splitting
    translator.py        # Claude API calls, prompt construction, retry logic
    pipeline.py          # Orchestrator: parse -> section -> translate -> store
    exporter.py          # EPUB + PDF generation
app.py                   # Streamlit web UI
tests/                   # 71 tests covering all modules
```

## Data Storage

All state lives in a SQLite database (default: `~/.book_age_translator/store.db`):

- **books** — metadata, file path, series info
- **sections** — parsed chapter text with ordering
- **translations** — adapted text per section per age, with status tracking
- **style_guides** — evolving voice/vocabulary/character/theme notes

This enables resumability, multi-age translations of the same book, and series continuity.

## Requirements

- Python 3.10+
- An [Anthropic API key](https://console.anthropic.com/)
- Dependencies: anthropic, click, PyMuPDF, ebooklib, mobi, beautifulsoup4, lxml, fpdf2
