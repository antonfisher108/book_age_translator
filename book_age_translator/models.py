"""Data models for the book age translator."""

from dataclasses import dataclass, field
from typing import Optional
import uuid


def _new_id() -> str:
    return str(uuid.uuid4())


@dataclass
class Book:
    id: str = field(default_factory=_new_id)
    title: str = ""
    author: str = ""
    file_path: str = ""
    file_format: str = ""  # pdf, epub, mobi
    series_id: Optional[str] = None
    series_order: int = 0
    total_pages: int = 0


@dataclass
class Section:
    id: str = field(default_factory=_new_id)
    book_id: str = ""
    section_index: int = 0
    section_type: str = "chapter"  # chapter, part, prologue, epilogue, etc.
    title: str = ""
    raw_text: str = ""
    char_count: int = 0
    page_start: int = 0
    page_end: int = 0


@dataclass
class Translation:
    id: str = field(default_factory=_new_id)
    section_id: str = ""
    book_id: str = ""
    target_age: int = 8
    translated_text: str = ""
    summary: str = ""
    status: str = "pending"  # pending, in_progress, completed, failed
    token_count_in: int = 0
    token_count_out: int = 0


@dataclass
class StyleGuide:
    id: str = field(default_factory=_new_id)
    book_id: str = ""
    series_id: Optional[str] = None
    target_age: int = 8
    voice_description: str = ""
    vocabulary_notes: str = ""
    character_names: str = ""  # JSON string
    recurring_themes: str = ""
    revision: int = 0
