"""Tests for Translator class API interaction with mocked anthropic client."""

import json
import pytest
from unittest.mock import MagicMock, patch, PropertyMock
from types import SimpleNamespace

import anthropic

from book_age_translator.models import Section, StyleGuide
from book_age_translator.translator import Translator


def _make_response(text: str):
    """Create a mock API response."""
    content_block = SimpleNamespace(text=text)
    return SimpleNamespace(content=[content_block])


def _valid_json_response():
    return _make_response(json.dumps({
        "translated_text": "Once upon a time there was a cat.",
        "summary": "A cat appears.",
        "style_updates": {"voice_notes": "Simple and warm"},
    }))


@pytest.fixture
def section():
    return Section(
        id="sec-1", book_id="b-1", section_index=0,
        title="Chapter 1", raw_text="Long original text here. " * 50,
    )


@pytest.fixture
def translator():
    with patch("book_age_translator.translator.anthropic.Anthropic") as MockClient:
        t = Translator(api_key="fake-key", model="test-model")
        t.client = MockClient.return_value
        yield t


class TestTranslateSection:
    def test_successful_translation(self, translator, section):
        translator.client.messages.create.return_value = _valid_json_response()

        text, summary, updates = translator.translate_section(
            section=section, target_age=5, style_guide=None,
            preceding_summaries=[], is_first_section=True,
        )
        assert text == "Once upon a time there was a cat."
        assert summary == "A cat appears."
        assert updates["voice_notes"] == "Simple and warm"
        translator.client.messages.create.assert_called_once()

    def test_passes_correct_model(self, translator, section):
        translator.client.messages.create.return_value = _valid_json_response()

        translator.translate_section(
            section=section, target_age=7, style_guide=None,
            preceding_summaries=[], is_first_section=True,
        )
        call_kwargs = translator.client.messages.create.call_args
        assert call_kwargs.kwargs["model"] == "test-model"

    def test_passes_style_guide_in_prompt(self, translator, section):
        translator.client.messages.create.return_value = _valid_json_response()

        guide = StyleGuide(voice_description="Cheerful and bouncy")
        translator.translate_section(
            section=section, target_age=5, style_guide=guide,
            preceding_summaries=["Previously: a dog ran."], is_first_section=False,
        )
        call_kwargs = translator.client.messages.create.call_args
        user_msg = call_kwargs.kwargs["messages"][0]["content"]
        assert "Cheerful and bouncy" in user_msg
        assert "a dog ran" in user_msg

    def test_system_prompt_contains_age_guidelines(self, translator, section):
        translator.client.messages.create.return_value = _valid_json_response()

        translator.translate_section(
            section=section, target_age=4, style_guide=None,
            preceding_summaries=[], is_first_section=True,
        )
        call_kwargs = translator.client.messages.create.call_args
        system = call_kwargs.kwargs["system"]
        assert "3-5" in system
        assert "condense" in system.lower() or "Condense" in system

    def test_retries_on_rate_limit(self, translator, section):
        translator.client.messages.create.side_effect = [
            anthropic.RateLimitError(
                message="rate limited",
                response=MagicMock(status_code=429, headers={}),
                body=None,
            ),
            _valid_json_response(),
        ]

        with patch("book_age_translator.translator.time.sleep"):
            text, _, _ = translator.translate_section(
                section=section, target_age=5, style_guide=None,
                preceding_summaries=[], is_first_section=True,
            )
        assert text == "Once upon a time there was a cat."
        assert translator.client.messages.create.call_count == 2

    def test_retries_on_server_error(self, translator, section):
        mock_response = MagicMock()
        mock_response.status_code = 500
        mock_response.headers = {}

        translator.client.messages.create.side_effect = [
            anthropic.InternalServerError(
                message="server error",
                response=mock_response,
                body=None,
            ),
            _valid_json_response(),
        ]

        with patch("book_age_translator.translator.time.sleep"):
            text, _, _ = translator.translate_section(
                section=section, target_age=5, style_guide=None,
                preceding_summaries=[], is_first_section=True,
            )
        assert text == "Once upon a time there was a cat."

    def test_raises_on_client_error(self, translator, section):
        mock_response = MagicMock()
        mock_response.status_code = 400
        mock_response.headers = {}

        translator.client.messages.create.side_effect = anthropic.BadRequestError(
            message="bad request",
            response=mock_response,
            body=None,
        )

        with pytest.raises(anthropic.BadRequestError):
            translator.translate_section(
                section=section, target_age=5, style_guide=None,
                preceding_summaries=[], is_first_section=True,
            )

    def test_retries_on_empty_translated_text(self, translator, section):
        empty_response = _make_response(json.dumps({
            "translated_text": "",
            "summary": "Nothing",
            "style_updates": {},
        }))

        translator.client.messages.create.side_effect = [
            empty_response,
            empty_response,
            empty_response,
            _valid_json_response(),
        ]

        with patch("book_age_translator.translator.time.sleep"):
            text, _, _ = translator.translate_section(
                section=section, target_age=5, style_guide=None,
                preceding_summaries=[], is_first_section=True,
            )
        assert text == "Once upon a time there was a cat."

    def test_raises_after_max_retries_rate_limit(self, translator, section):
        translator.client.messages.create.side_effect = anthropic.RateLimitError(
            message="rate limited",
            response=MagicMock(status_code=429, headers={}),
            body=None,
        )

        with patch("book_age_translator.translator.time.sleep"):
            with pytest.raises(RuntimeError, match="Failed after 4 attempts"):
                translator.translate_section(
                    section=section, target_age=5, style_guide=None,
                    preceding_summaries=[], is_first_section=True,
                )
        assert translator.client.messages.create.call_count == 4

    def test_handles_plain_text_response(self, translator, section):
        translator.client.messages.create.return_value = _make_response(
            "Here is the adapted story for children. Once there was a cat."
        )

        # First 3 attempts get plain text (ValueError for empty translated_text
        # won't fire since _parse_response fallback gives the full text)
        text, summary, _ = translator.translate_section(
            section=section, target_age=5, style_guide=None,
            preceding_summaries=[], is_first_section=True,
        )
        assert "cat" in text
