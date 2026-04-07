"""MOBI parser using the mobi package."""

import tempfile
from pathlib import Path

import mobi

from book_age_translator.parsers import ParseResult, PageContent, html_to_text, extract_headings


class MobiParser:
    def parse(self, file_path: str) -> ParseResult:
        # mobi.extract() unpacks to a directory
        with tempfile.TemporaryDirectory() as tmp_dir:
            tempdir, filepath = mobi.extract(file_path)

            # The extracted file is typically HTML
            extracted = Path(filepath)
            if not extracted.exists():
                raise ValueError(f"MOBI extraction failed: no output file at {filepath}")

            html_content = extracted.read_text(encoding="utf-8", errors="replace")

        text = html_to_text(html_content)
        headings = extract_headings(html_content)

        # Split into page-like chunks based on headings or fixed size
        pages = []
        if headings:
            # Split on headings found in the text
            chunks = self._split_on_headings(text, headings)
            for i, chunk in enumerate(chunks):
                if chunk.strip():
                    pages.append(PageContent(page_number=i + 1, text=chunk))
        else:
            # Fall back to splitting by paragraph groups (~3000 chars each)
            chunks = self._split_by_size(text, target_size=3000)
            for i, chunk in enumerate(chunks):
                if chunk.strip():
                    pages.append(PageContent(page_number=i + 1, text=chunk))

        # Try to get title from first heading
        title = headings[0] if headings else Path(file_path).stem
        author = ""

        return ParseResult(
            title=title,
            author=author,
            raw_pages=pages,
            toc=[],
            metadata={"format": "mobi"},
        )

    def _split_on_headings(self, text: str, headings: list[str]) -> list[str]:
        """Split text at positions where headings appear."""
        chunks = []
        remaining = text
        for heading in headings:
            idx = remaining.find(heading)
            if idx > 0:
                chunks.append(remaining[:idx])
                remaining = remaining[idx:]
        if remaining:
            chunks.append(remaining)
        return chunks

    def _split_by_size(self, text: str, target_size: int = 3000) -> list[str]:
        """Split text into chunks at paragraph boundaries near target_size."""
        paragraphs = text.split("\n\n")
        chunks = []
        current = []
        current_len = 0
        for para in paragraphs:
            current.append(para)
            current_len += len(para) + 2
            if current_len >= target_size:
                chunks.append("\n\n".join(current))
                current = []
                current_len = 0
        if current:
            chunks.append("\n\n".join(current))
        return chunks
