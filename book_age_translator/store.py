"""SQLite persistence layer."""

import sqlite3
from pathlib import Path
from typing import Optional

from book_age_translator.models import Book, Section, Translation, StyleGuide

SCHEMA = """
CREATE TABLE IF NOT EXISTS books (
    id TEXT PRIMARY KEY,
    title TEXT,
    author TEXT,
    file_path TEXT,
    file_format TEXT,
    series_id TEXT,
    series_order INTEGER DEFAULT 0,
    total_pages INTEGER DEFAULT 0,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS sections (
    id TEXT PRIMARY KEY,
    book_id TEXT NOT NULL REFERENCES books(id),
    section_index INTEGER NOT NULL,
    section_type TEXT NOT NULL,
    title TEXT,
    raw_text TEXT NOT NULL,
    char_count INTEGER,
    page_start INTEGER,
    page_end INTEGER,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS idx_sections_book ON sections(book_id, section_index);

CREATE TABLE IF NOT EXISTS translations (
    id TEXT PRIMARY KEY,
    section_id TEXT NOT NULL REFERENCES sections(id),
    book_id TEXT NOT NULL REFERENCES books(id),
    target_age INTEGER NOT NULL,
    translated_text TEXT,
    summary TEXT,
    status TEXT NOT NULL DEFAULT 'pending',
    token_count_in INTEGER DEFAULT 0,
    token_count_out INTEGER DEFAULT 0,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);
CREATE UNIQUE INDEX IF NOT EXISTS idx_translations_unique ON translations(section_id, target_age);
CREATE INDEX IF NOT EXISTS idx_translations_book_age ON translations(book_id, target_age, status);

CREATE TABLE IF NOT EXISTS style_guides (
    id TEXT PRIMARY KEY,
    book_id TEXT REFERENCES books(id),
    series_id TEXT,
    target_age INTEGER NOT NULL,
    voice_description TEXT,
    vocabulary_notes TEXT,
    character_names TEXT,
    recurring_themes TEXT,
    revision INTEGER DEFAULT 0,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);
CREATE UNIQUE INDEX IF NOT EXISTS idx_style_book_age ON style_guides(book_id, target_age);
"""


class Store:
    def __init__(self, db_path: str | Path):
        self.db_path = str(db_path)
        self.conn = sqlite3.connect(self.db_path)
        self.conn.execute("PRAGMA journal_mode=WAL")
        self.conn.execute("PRAGMA foreign_keys=ON")
        self._init_schema()

    def _init_schema(self):
        self.conn.executescript(SCHEMA)
        self.conn.commit()

    def close(self):
        self.conn.close()

    # --- Books ---

    def upsert_book(self, book: Book) -> Book:
        self.conn.execute(
            """INSERT INTO books (id, title, author, file_path, file_format, series_id, series_order, total_pages)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?)
               ON CONFLICT(id) DO UPDATE SET
                 title=excluded.title, author=excluded.author,
                 file_path=excluded.file_path, file_format=excluded.file_format,
                 series_id=excluded.series_id, series_order=excluded.series_order,
                 total_pages=excluded.total_pages""",
            (book.id, book.title, book.author, book.file_path, book.file_format,
             book.series_id, book.series_order, book.total_pages),
        )
        self.conn.commit()
        return book

    def get_book(self, book_id: str) -> Optional[Book]:
        row = self.conn.execute("SELECT * FROM books WHERE id=?", (book_id,)).fetchone()
        if not row:
            return None
        return Book(id=row[0], title=row[1], author=row[2], file_path=row[3],
                    file_format=row[4], series_id=row[5], series_order=row[6],
                    total_pages=row[7])

    def find_book_by_path(self, file_path: str) -> Optional[Book]:
        row = self.conn.execute("SELECT * FROM books WHERE file_path=?", (file_path,)).fetchone()
        if not row:
            return None
        return Book(id=row[0], title=row[1], author=row[2], file_path=row[3],
                    file_format=row[4], series_id=row[5], series_order=row[6],
                    total_pages=row[7])

    def get_books_in_series(self, series_id: str) -> list[Book]:
        rows = self.conn.execute(
            "SELECT * FROM books WHERE series_id=? ORDER BY series_order", (series_id,)
        ).fetchall()
        return [Book(id=r[0], title=r[1], author=r[2], file_path=r[3],
                     file_format=r[4], series_id=r[5], series_order=r[6],
                     total_pages=r[7]) for r in rows]

    def get_all_books(self) -> list[Book]:
        rows = self.conn.execute("SELECT * FROM books ORDER BY created_at").fetchall()
        return [Book(id=r[0], title=r[1], author=r[2], file_path=r[3],
                     file_format=r[4], series_id=r[5], series_order=r[6],
                     total_pages=r[7]) for r in rows]

    # --- Sections ---

    def save_sections(self, sections: list[Section]):
        self.conn.executemany(
            """INSERT OR REPLACE INTO sections
               (id, book_id, section_index, section_type, title, raw_text, char_count, page_start, page_end)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            [(s.id, s.book_id, s.section_index, s.section_type, s.title,
              s.raw_text, s.char_count, s.page_start, s.page_end) for s in sections],
        )
        self.conn.commit()

    def get_sections(self, book_id: str) -> list[Section]:
        rows = self.conn.execute(
            "SELECT * FROM sections WHERE book_id=? ORDER BY section_index", (book_id,)
        ).fetchall()
        return [Section(id=r[0], book_id=r[1], section_index=r[2], section_type=r[3],
                        title=r[4], raw_text=r[5], char_count=r[6],
                        page_start=r[7], page_end=r[8]) for r in rows]

    # --- Translations ---

    def save_translation(self, t: Translation):
        self.conn.execute(
            """INSERT INTO translations
               (id, section_id, book_id, target_age, translated_text, summary, status, token_count_in, token_count_out)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
               ON CONFLICT(section_id, target_age) DO UPDATE SET
                 translated_text=excluded.translated_text, summary=excluded.summary,
                 status=excluded.status, token_count_in=excluded.token_count_in,
                 token_count_out=excluded.token_count_out,
                 updated_at=CURRENT_TIMESTAMP""",
            (t.id, t.section_id, t.book_id, t.target_age, t.translated_text,
             t.summary, t.status, t.token_count_in, t.token_count_out),
        )
        self.conn.commit()

    def get_translation(self, section_id: str, target_age: int) -> Optional[Translation]:
        row = self.conn.execute(
            "SELECT * FROM translations WHERE section_id=? AND target_age=?",
            (section_id, target_age),
        ).fetchone()
        if not row:
            return None
        return Translation(id=row[0], section_id=row[1], book_id=row[2],
                           target_age=row[3], translated_text=row[4], summary=row[5],
                           status=row[6], token_count_in=row[7], token_count_out=row[8])

    def get_translations(self, book_id: str, target_age: int) -> list[Translation]:
        rows = self.conn.execute(
            """SELECT t.* FROM translations t
               JOIN sections s ON t.section_id = s.id
               WHERE t.book_id=? AND t.target_age=?
               ORDER BY s.section_index""",
            (book_id, target_age),
        ).fetchall()
        return [Translation(id=r[0], section_id=r[1], book_id=r[2],
                            target_age=r[3], translated_text=r[4], summary=r[5],
                            status=r[6], token_count_in=r[7], token_count_out=r[8])
                for r in rows]

    def get_recent_summaries(self, book_id: str, target_age: int, limit: int = 10) -> list[str]:
        rows = self.conn.execute(
            """SELECT t.summary FROM translations t
               JOIN sections s ON t.section_id = s.id
               WHERE t.book_id=? AND t.target_age=? AND t.status='completed' AND t.summary IS NOT NULL
               ORDER BY s.section_index DESC LIMIT ?""",
            (book_id, target_age, limit),
        ).fetchall()
        return [r[0] for r in reversed(rows)]

    def reset_translations(self, book_id: str, target_age: int):
        self.conn.execute(
            "DELETE FROM translations WHERE book_id=? AND target_age=?",
            (book_id, target_age),
        )
        self.conn.commit()

    # --- Style Guides ---

    def save_style_guide(self, g: StyleGuide):
        self.conn.execute(
            """INSERT INTO style_guides
               (id, book_id, series_id, target_age, voice_description, vocabulary_notes,
                character_names, recurring_themes, revision)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
               ON CONFLICT(book_id, target_age) DO UPDATE SET
                 voice_description=excluded.voice_description,
                 vocabulary_notes=excluded.vocabulary_notes,
                 character_names=excluded.character_names,
                 recurring_themes=excluded.recurring_themes,
                 revision=excluded.revision,
                 updated_at=CURRENT_TIMESTAMP""",
            (g.id, g.book_id, g.series_id, g.target_age, g.voice_description,
             g.vocabulary_notes, g.character_names, g.recurring_themes, g.revision),
        )
        self.conn.commit()

    def get_style_guide(self, book_id: str, target_age: int) -> Optional[StyleGuide]:
        row = self.conn.execute(
            "SELECT * FROM style_guides WHERE book_id=? AND target_age=?",
            (book_id, target_age),
        ).fetchone()
        if not row:
            return None
        return StyleGuide(id=row[0], book_id=row[1], series_id=row[2],
                          target_age=row[3], voice_description=row[4],
                          vocabulary_notes=row[5], character_names=row[6],
                          recurring_themes=row[7], revision=row[8])

    def get_series_style_guide(self, series_id: str, target_age: int) -> Optional[StyleGuide]:
        row = self.conn.execute(
            """SELECT sg.* FROM style_guides sg
               JOIN books b ON sg.book_id = b.id
               WHERE sg.series_id=? AND sg.target_age=?
               ORDER BY b.series_order DESC LIMIT 1""",
            (series_id, target_age),
        ).fetchone()
        if not row:
            return None
        return StyleGuide(id=row[0], book_id=row[1], series_id=row[2],
                          target_age=row[3], voice_description=row[4],
                          vocabulary_notes=row[5], character_names=row[6],
                          recurring_themes=row[7], revision=row[8])

    def get_series_recent_summaries(self, series_id: str, target_age: int, limit: int = 3) -> list[str]:
        rows = self.conn.execute(
            """SELECT t.summary FROM translations t
               JOIN sections s ON t.section_id = s.id
               JOIN books b ON t.book_id = b.id
               WHERE b.series_id=? AND t.target_age=? AND t.status='completed' AND t.summary IS NOT NULL
               ORDER BY b.series_order DESC, s.section_index DESC LIMIT ?""",
            (series_id, target_age, limit),
        ).fetchall()
        return [r[0] for r in reversed(rows)]
