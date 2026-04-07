"""EPUB parser using ebooklib."""

import ebooklib
from ebooklib import epub

from book_age_translator.parsers import (
    ParseResult, PageContent, TocEntry, html_to_text, extract_headings,
)


class EpubParser:
    def parse(self, file_path: str) -> ParseResult:
        book = epub.read_epub(file_path, options={"ignore_ncx": False})

        # Metadata
        title = ""
        title_meta = book.get_metadata("DC", "title")
        if title_meta:
            title = title_meta[0][0]

        author = ""
        author_meta = book.get_metadata("DC", "creator")
        if author_meta:
            author = author_meta[0][0]

        # Extract TOC from the epub's table of contents
        toc_entries = []
        self._extract_toc(book.toc, toc_entries, level=1)

        # Extract content in spine order
        pages = []
        page_num = 1
        spine_ids = [item_id for item_id, _ in book.spine]

        for item in book.get_items():
            if item.get_type() != ebooklib.ITEM_DOCUMENT:
                continue
            if item.get_id() not in spine_ids:
                continue

            html_content = item.get_content().decode("utf-8", errors="replace")
            text = html_to_text(html_content)

            if text.strip():
                # Check for headings to use as section markers
                headings = extract_headings(html_content)
                pages.append(PageContent(
                    page_number=page_num,
                    text=text,
                ))
                page_num += 1

        return ParseResult(
            title=title,
            author=author,
            raw_pages=pages,
            toc=toc_entries,
            metadata={"format": "epub"},
        )

    def _extract_toc(self, toc_items, entries: list[TocEntry], level: int):
        """Recursively extract TOC entries from epub toc structure."""
        if not isinstance(toc_items, (list, tuple)):
            # Single item (e.g., a Link object) — wrap in list
            if hasattr(toc_items, "title"):
                entries.append(TocEntry(level=level, title=toc_items.title, page_number=len(entries) + 1))
            return
        for item in toc_items:
            if isinstance(item, tuple):
                # (section, children)
                section, children = item
                if hasattr(section, "title"):
                    entries.append(TocEntry(level=level, title=section.title, page_number=len(entries) + 1))
                self._extract_toc(children, entries, level + 1)
            elif hasattr(item, "title"):
                entries.append(TocEntry(level=level, title=item.title, page_number=len(entries) + 1))
