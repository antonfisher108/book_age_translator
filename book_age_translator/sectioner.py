"""Intelligent section/chapter detection from parsed book content."""

import re
from book_age_translator.models import Section
from book_age_translator.parsers import ParseResult, TocEntry
from book_age_translator.config import MAX_SECTION_CHARS

# Patterns that indicate chapter/section boundaries
CHAPTER_PATTERNS = [
    re.compile(r"^\s*(chapter|part|book|section|prologue|epilogue|preface|foreword|afterword|introduction)\s+[\divxlc]+", re.IGNORECASE),
    re.compile(r"^\s*(chapter|part|book|section)\s+\w+", re.IGNORECASE),
    re.compile(r"^\s*[\divxlc]+\.\s+\w+", re.IGNORECASE),  # "1. Title" or "IV. Title"
]

SECTION_TYPE_MAP = {
    "prologue": "prologue",
    "epilogue": "epilogue",
    "preface": "foreword",
    "foreword": "foreword",
    "afterword": "epilogue",
    "introduction": "foreword",
    "part": "part",
    "book": "part",
    "appendix": "appendix",
}


def detect_sections(parse_result: ParseResult, book_id: str) -> list[Section]:
    """Detect chapters/sections from a parsed book. Returns ordered list of Sections."""
    if parse_result.toc:
        sections = _sections_from_toc(parse_result, book_id)
    else:
        sections = _sections_from_heuristics(parse_result, book_id)

    # Sub-split oversized sections
    final = []
    for section in sections:
        if len(section.raw_text) > MAX_SECTION_CHARS:
            subsections = _split_oversized(section)
            final.extend(subsections)
        else:
            final.append(section)

    # Re-index
    for i, s in enumerate(final):
        s.section_index = i

    return final


def _sections_from_toc(parse_result: ParseResult, book_id: str) -> list[Section]:
    """Use TOC entries to split pages into sections."""
    toc = parse_result.toc
    pages = parse_result.raw_pages

    if not pages:
        return []

    # Filter to level 1-2 entries only
    filtered_toc = [e for e in toc if e.level <= 2]

    if not filtered_toc:
        return _sections_from_heuristics(parse_result, book_id)

    # Build page-number to text index
    page_texts = {p.page_number: p.text for p in pages}
    max_page = max(p.page_number for p in pages)

    sections = []
    for i, entry in enumerate(filtered_toc):
        start_page = entry.page_number
        end_page = filtered_toc[i + 1].page_number - 1 if i + 1 < len(filtered_toc) else max_page

        # Gather text from pages in range
        text_parts = []
        for pn in range(start_page, end_page + 1):
            if pn in page_texts:
                text_parts.append(page_texts[pn])

        raw_text = "\n".join(text_parts).strip()
        if not raw_text:
            continue

        section_type = _classify_section_type(entry.title)

        sections.append(Section(
            book_id=book_id,
            section_index=i,
            section_type=section_type,
            title=entry.title.strip(),
            raw_text=raw_text,
            char_count=len(raw_text),
            page_start=start_page,
            page_end=end_page,
        ))

    # If TOC produced no usable sections, fall back to heuristics
    if not sections:
        return _sections_from_heuristics(parse_result, book_id)

    return sections


def _sections_from_heuristics(parse_result: ParseResult, book_id: str) -> list[Section]:
    """Detect section boundaries using regex patterns on the text."""
    # Concatenate all pages
    full_text = "\n".join(p.text for p in parse_result.raw_pages)

    if not full_text.strip():
        return []

    # Try to split on chapter patterns
    boundaries = _find_chapter_boundaries(full_text)

    if not boundaries:
        # No chapters detected — split by page groups
        return _sections_from_page_groups(parse_result, book_id)

    sections = []
    for i, (start, title) in enumerate(boundaries):
        end = boundaries[i + 1][0] if i + 1 < len(boundaries) else len(full_text)
        raw_text = full_text[start:end].strip()
        if not raw_text:
            continue

        section_type = _classify_section_type(title)

        sections.append(Section(
            book_id=book_id,
            section_index=i,
            section_type=section_type,
            title=title.strip(),
            raw_text=raw_text,
            char_count=len(raw_text),
        ))

    return sections


def _sections_from_page_groups(parse_result: ParseResult, book_id: str) -> list[Section]:
    """Fall back: group pages into sections of ~MAX_SECTION_CHARS."""
    sections = []
    current_text = []
    current_len = 0
    start_page = 1
    idx = 0

    for page in parse_result.raw_pages:
        current_text.append(page.text)
        current_len += len(page.text)

        if current_len >= MAX_SECTION_CHARS:
            raw = "\n".join(current_text).strip()
            if raw:
                sections.append(Section(
                    book_id=book_id,
                    section_index=idx,
                    section_type="chapter",
                    title=f"Section {idx + 1}",
                    raw_text=raw,
                    char_count=len(raw),
                    page_start=start_page,
                    page_end=page.page_number,
                ))
                idx += 1
            current_text = []
            current_len = 0
            start_page = page.page_number + 1

    # Remaining
    if current_text:
        raw = "\n".join(current_text).strip()
        if raw:
            sections.append(Section(
                book_id=book_id,
                section_index=idx,
                section_type="chapter",
                title=f"Section {idx + 1}",
                raw_text=raw,
                char_count=len(raw),
                page_start=start_page,
                page_end=parse_result.raw_pages[-1].page_number if parse_result.raw_pages else 0,
            ))

    return sections


def _find_chapter_boundaries(text: str) -> list[tuple[int, str]]:
    """Find positions and titles of chapter headings in text."""
    boundaries = []
    for line_match in re.finditer(r"^(.+)$", text, re.MULTILINE):
        line = line_match.group(1).strip()
        for pattern in CHAPTER_PATTERNS:
            if pattern.match(line) and len(line) < 100:
                boundaries.append((line_match.start(), line))
                break
    return boundaries


def _classify_section_type(title: str) -> str:
    """Determine section type from title text."""
    lower = title.lower().strip()
    for keyword, stype in SECTION_TYPE_MAP.items():
        if lower.startswith(keyword):
            return stype
    return "chapter"


def _split_oversized(section: Section) -> list[Section]:
    """Split a section that exceeds MAX_SECTION_CHARS at paragraph boundaries."""
    text = section.raw_text
    paragraphs = text.split("\n\n")

    chunks = []
    current = []
    current_len = 0

    for para in paragraphs:
        current.append(para)
        current_len += len(para) + 2
        if current_len >= MAX_SECTION_CHARS:
            chunks.append("\n\n".join(current))
            current = []
            current_len = 0

    if current:
        chunks.append("\n\n".join(current))

    if len(chunks) <= 1:
        return [section]

    subsections = []
    for i, chunk in enumerate(chunks):
        suffix = f" (Part {i + 1}/{len(chunks)})"
        subsections.append(Section(
            book_id=section.book_id,
            section_index=0,  # will be re-indexed
            section_type=section.section_type,
            title=section.title + suffix,
            raw_text=chunk.strip(),
            char_count=len(chunk.strip()),
            page_start=section.page_start,
            page_end=section.page_end,
        ))

    return subsections
