"""PDF parser using PyMuPDF (fitz)."""

import fitz  # PyMuPDF

from book_age_translator.parsers import ParseResult, PageContent, TocEntry


class PdfParser:
    def parse(self, file_path: str) -> ParseResult:
        doc = fitz.open(file_path)

        # Extract metadata
        meta = doc.metadata or {}
        title = meta.get("title", "") or ""
        author = meta.get("author", "") or ""

        # Extract TOC
        toc_entries = []
        raw_toc = doc.get_toc()  # [[level, title, page_num], ...]
        for entry in raw_toc:
            if len(entry) >= 3:
                toc_entries.append(TocEntry(
                    level=entry[0],
                    title=entry[1],
                    page_number=entry[2],
                ))

        # Extract pages
        pages = []
        for i in range(len(doc)):
            page = doc[i]
            text = page.get_text("text")
            if text.strip():
                pages.append(PageContent(
                    page_number=i + 1,
                    text=text,
                ))

        page_count = len(doc)
        doc.close()

        return ParseResult(
            title=title,
            author=author,
            raw_pages=pages,
            toc=toc_entries,
            metadata={"format": "pdf", "page_count": page_count},
        )
