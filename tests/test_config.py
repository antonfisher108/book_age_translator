"""Tests for config module."""

import os
import tempfile
import pytest
from pathlib import Path

from book_age_translator.config import get_api_key, ensure_db_dir


class TestGetApiKey:
    def test_returns_key_when_set(self, monkeypatch):
        monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-test-key")
        assert get_api_key() == "sk-test-key"

    def test_raises_when_not_set(self, monkeypatch):
        monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
        with pytest.raises(SystemExit):
            get_api_key()


class TestEnsureDbDir:
    def test_creates_directory(self):
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "subdir" / "store.db"
            result = ensure_db_dir(path)
            assert result == path
            assert path.parent.exists()

    def test_uses_default_when_none(self):
        result = ensure_db_dir(None)
        assert "store.db" in str(result)
        assert result.parent.exists()
