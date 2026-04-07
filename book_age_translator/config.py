"""Configuration and constants."""

import os
from pathlib import Path

DEFAULT_DB_DIR = Path.home() / ".book_age_translator"
DEFAULT_DB_PATH = DEFAULT_DB_DIR / "store.db"
DEFAULT_MODEL = "claude-sonnet-4-20250514"
MAX_SECTION_CHARS = 30_000
SUMMARY_WINDOW = 10
SERIES_CARRYOVER_SUMMARIES = 3
CONDENSE_RATIO = 10


def get_api_key() -> str:
    key = os.environ.get("ANTHROPIC_API_KEY")
    if not key:
        raise SystemExit(
            "Error: ANTHROPIC_API_KEY environment variable not set.\n"
            "Export it with: export ANTHROPIC_API_KEY=your-key-here"
        )
    return key


def ensure_db_dir(db_path: Path | None = None) -> Path:
    path = db_path or DEFAULT_DB_PATH
    path.parent.mkdir(parents=True, exist_ok=True)
    return path
