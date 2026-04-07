"""Tests for the translator module."""

import json
import pytest

from book_age_translator.models import Section, StyleGuide
from book_age_translator.translator import (
    _age_guidelines,
    _build_user_message,
    _parse_response,
    _merge_style_updates,
)


class TestAgeGuidelines:
    def test_toddler_guidelines(self):
        g = _age_guidelines(3)
        assert "3-5" in g
        assert "short sentences" in g.lower() or "5 words" in g.lower() or "5-word" in g.lower()

    def test_early_reader_guidelines(self):
        g = _age_guidelines(7)
        assert "6-8" in g
        assert "dialogue" in g.lower() or "8-12" in g.lower()

    def test_middle_grade_guidelines(self):
        g = _age_guidelines(10)
        assert "9-12" in g

    def test_young_adult_guidelines(self):
        g = _age_guidelines(15)
        assert "15+" in g or "Young Adult" in g

    def test_age_5_is_toddler(self):
        g = _age_guidelines(5)
        assert "3-5" in g

    def test_age_8_is_early_reader(self):
        g = _age_guidelines(8)
        assert "6-8" in g

    def test_age_12_is_middle_grade(self):
        g = _age_guidelines(12)
        assert "9-12" in g


class TestBuildUserMessage:
    def test_first_section_message(self):
        section = Section(title="Chapter 1", raw_text="Once upon a time...")
        msg = _build_user_message(section, None, [], is_first_section=True)
        assert "FIRST section" in msg
        assert "Once upon a time" in msg
        assert "Chapter 1" in msg

    def test_subsequent_section_with_style_guide(self):
        section = Section(title="Chapter 2", raw_text="The journey continued...")
        guide = StyleGuide(
            voice_description="Warm and gentle",
            vocabulary_notes="Use simple words",
            character_names="Alice: brave girl",
            recurring_themes="Friendship",
        )
        summaries = ["Alice met a cat.", "Alice found a key."]
        msg = _build_user_message(section, guide, summaries, is_first_section=False)
        assert "Warm and gentle" in msg
        assert "simple words" in msg
        assert "Alice: brave girl" in msg
        assert "Friendship" in msg
        assert "Alice met a cat." in msg
        assert "Alice found a key." in msg
        assert "Chapter 2" in msg

    def test_no_style_guide_no_summaries(self):
        section = Section(title="Ch 1", raw_text="Text here")
        msg = _build_user_message(section, None, [], is_first_section=False)
        assert "Text here" in msg
        assert "Style Guide" not in msg

    def test_empty_style_guide_skipped(self):
        section = Section(title="Ch 1", raw_text="Text")
        guide = StyleGuide()  # all empty strings
        msg = _build_user_message(section, guide, [], is_first_section=False)
        assert "Style Guide" not in msg


class TestParseResponse:
    def test_valid_json(self):
        resp = json.dumps({
            "translated_text": "Hello kids!",
            "summary": "A greeting",
            "style_updates": {"voice_notes": "cheerful"},
        })
        result = _parse_response(resp)
        assert result["translated_text"] == "Hello kids!"
        assert result["summary"] == "A greeting"

    def test_json_in_markdown_block(self):
        resp = '```json\n{"translated_text": "Hello", "summary": "Hi", "style_updates": {}}\n```'
        result = _parse_response(resp)
        assert result["translated_text"] == "Hello"

    def test_json_with_surrounding_text(self):
        resp = 'Here is the result:\n{"translated_text": "Hello", "summary": "Hi", "style_updates": {}}\nDone.'
        result = _parse_response(resp)
        assert result["translated_text"] == "Hello"

    def test_plain_text_fallback(self):
        resp = "This is just plain text with no JSON at all"
        result = _parse_response(resp)
        assert result["translated_text"] == resp
        assert result["summary"] == ""

    def test_empty_response(self):
        result = _parse_response("")
        assert result["translated_text"] == ""


class TestMergeStyleUpdates:
    def test_merge_into_empty_guide(self):
        guide = StyleGuide()
        updates = {
            "voice_notes": "Warm tone",
            "vocabulary_notes": "Use 'big' not 'enormous'",
            "new_characters": "Bob: a friendly dog",
            "theme_notes": "Loyalty",
        }
        result = _merge_style_updates(guide, updates)
        assert result.voice_description == "Warm tone"
        assert result.vocabulary_notes == "Use 'big' not 'enormous'"
        assert result.character_names == "Bob: a friendly dog"
        assert result.recurring_themes == "Loyalty"
        assert result.revision == 1

    def test_merge_appends_to_existing(self):
        guide = StyleGuide(
            voice_description="Warm",
            character_names="Alice: a girl",
            revision=3,
        )
        updates = {
            "voice_notes": "Also playful",
            "new_characters": "Bob: a dog",
        }
        result = _merge_style_updates(guide, updates)
        assert "Warm" in result.voice_description
        assert "playful" in result.voice_description
        assert "Alice" in result.character_names
        assert "Bob" in result.character_names
        assert result.revision == 4

    def test_merge_empty_updates(self):
        guide = StyleGuide(voice_description="Existing", revision=2)
        result = _merge_style_updates(guide, {})
        assert result.voice_description == "Existing"
        assert result.revision == 2

    def test_merge_none_updates(self):
        guide = StyleGuide(revision=0)
        result = _merge_style_updates(guide, None)
        assert result.revision == 0
