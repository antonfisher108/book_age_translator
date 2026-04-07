"""LLM-based age-appropriate translation using Claude API."""

import json
import re
import time
from typing import Optional

import anthropic

from book_age_translator.models import Section, Translation, StyleGuide
from book_age_translator.config import CONDENSE_RATIO


def _age_guidelines(age: int) -> str:
    """Generate age-appropriate writing guidelines."""
    if age <= 5:
        return """Target: Ages 3-5 (Early Childhood)
- Use very short sentences (average 5 words)
- Only concrete nouns and basic verbs
- Basic emotions only: happy, sad, scared, angry, surprised
- No complex plot — focus on one simple event per section
- Repetition is good and expected
- Think picture-book narration style
- No abstract concepts, metaphors, or idioms
- Use present tense when possible"""
    elif age <= 8:
        return """Target: Ages 6-8 (Early Readers)
- Use moderate sentences (average 8-12 words)
- Simple subplots are okay but keep cause-and-effect clear
- Dialogue is great — use it to move the story forward
- Can reference basic emotions and simple motivations
- Avoid complex vocabulary — use common words
- Short paragraphs (2-4 sentences)
- Simple similes are okay, avoid complex metaphors"""
    elif age <= 12:
        return """Target: Ages 9-12 (Middle Grade)
- Full narrative complexity but simplified vocabulary
- Can handle themes like fairness, loyalty, friendship, mild conflict
- Chapter-book style with moderate paragraph lengths
- Character motivations can be more nuanced
- Can use similes and straightforward metaphors
- Maintain tension and pacing from original
- Simplify but don't eliminate descriptive passages"""
    else:
        return f"""Target: Ages {age}+ (Young Adult)
- Preserve most narrative complexity
- Simplify archaic or highly technical language
- Can handle mature themes presented age-appropriately
- Maintain literary devices where they serve the story
- Focus condensation on redundant passages, not complexity reduction
- Keep the author's distinctive voice as much as possible"""


SYSTEM_PROMPT_TEMPLATE = """You are an expert children's book adapter. You rewrite books for younger audiences.

{age_guidelines}

Your task:
- Condense the material to roughly 1/{ratio} of the original length
- Use vocabulary and sentence structure appropriate for the target age
- Preserve the story's key plot points, characters, and emotional arcs
- Maintain a consistent narrative voice throughout the adaptation

You MUST respond with a JSON object (no markdown fencing) containing exactly:
{{
  "translated_text": "The adapted text for this section",
  "summary": "A 2-3 sentence summary of what happens in this section (for continuity tracking)",
  "style_updates": {{
    "voice_notes": "Any observations about the narrative voice being used",
    "vocabulary_notes": "Notable word choices or terms to maintain consistency",
    "new_characters": "Any new characters introduced (name: brief description)",
    "theme_notes": "Thematic elements to carry forward"
  }}
}}"""


def _build_user_message(
    section: Section,
    style_guide: Optional[StyleGuide],
    preceding_summaries: list[str],
    is_first_section: bool,
) -> str:
    parts = []

    if is_first_section:
        parts.append(
            "This is the FIRST section of the book. Establish the voice and style "
            "that will be used throughout. Pay special attention to how you introduce "
            "characters and setting.\n"
        )
    elif style_guide and style_guide.voice_description:
        parts.append("## Style Guide (maintain consistency with previous sections)")
        parts.append(f"Voice: {style_guide.voice_description}")
        if style_guide.vocabulary_notes:
            parts.append(f"Vocabulary notes: {style_guide.vocabulary_notes}")
        if style_guide.character_names:
            parts.append(f"Characters so far: {style_guide.character_names}")
        if style_guide.recurring_themes:
            parts.append(f"Themes: {style_guide.recurring_themes}")
        parts.append("")

    if preceding_summaries:
        parts.append("## Story so far (summaries of previous sections)")
        for i, summary in enumerate(preceding_summaries, 1):
            parts.append(f"Section {i}: {summary}")
        parts.append("")

    parts.append(f"## Section to translate\nTitle: {section.title}\n")
    parts.append(section.raw_text)

    return "\n".join(parts)


def _parse_response(text: str) -> dict:
    """Parse the JSON response from Claude, with fallbacks."""
    # Try direct JSON parse
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        pass

    # Try extracting JSON from markdown code block
    json_match = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", text, re.DOTALL)
    if json_match:
        try:
            return json.loads(json_match.group(1))
        except json.JSONDecodeError:
            pass

    # Try finding the outermost { ... }
    brace_match = re.search(r"\{.*\}", text, re.DOTALL)
    if brace_match:
        try:
            return json.loads(brace_match.group(0))
        except json.JSONDecodeError:
            pass

    # Last resort: treat entire response as translated text
    return {
        "translated_text": text,
        "summary": "",
        "style_updates": {},
    }


def _merge_style_updates(guide: StyleGuide, updates: dict) -> StyleGuide:
    """Merge LLM style updates into the existing style guide."""
    if not updates:
        return guide

    voice = updates.get("voice_notes", "")
    if voice:
        if guide.voice_description:
            guide.voice_description = f"{guide.voice_description}; {voice}"
        else:
            guide.voice_description = voice

    vocab = updates.get("vocabulary_notes", "")
    if vocab:
        if guide.vocabulary_notes:
            guide.vocabulary_notes = f"{guide.vocabulary_notes}; {vocab}"
        else:
            guide.vocabulary_notes = vocab

    chars = updates.get("new_characters", "")
    if chars:
        if guide.character_names:
            guide.character_names = f"{guide.character_names}; {chars}"
        else:
            guide.character_names = chars

    themes = updates.get("theme_notes", "")
    if themes:
        if guide.recurring_themes:
            guide.recurring_themes = f"{guide.recurring_themes}; {themes}"
        else:
            guide.recurring_themes = themes

    guide.revision += 1
    return guide


class Translator:
    def __init__(self, api_key: str, model: str = "claude-sonnet-4-20250514"):
        self.client = anthropic.Anthropic(api_key=api_key)
        self.model = model

    def translate_section(
        self,
        section: Section,
        target_age: int,
        style_guide: Optional[StyleGuide],
        preceding_summaries: list[str],
        is_first_section: bool = False,
    ) -> tuple[str, str, dict]:
        """
        Translate a section. Returns (translated_text, summary, style_updates_dict).
        Raises on unrecoverable error.
        """
        system_prompt = SYSTEM_PROMPT_TEMPLATE.format(
            age_guidelines=_age_guidelines(target_age),
            ratio=CONDENSE_RATIO,
        )

        user_message = _build_user_message(
            section, style_guide, preceding_summaries, is_first_section,
        )

        # Retry with exponential backoff
        last_error = None
        for attempt in range(4):
            try:
                response = self.client.messages.create(
                    model=self.model,
                    max_tokens=8192,
                    system=system_prompt,
                    messages=[{"role": "user", "content": user_message}],
                )

                response_text = response.content[0].text
                parsed = _parse_response(response_text)

                translated_text = parsed.get("translated_text", "")
                summary = parsed.get("summary", "")
                style_updates = parsed.get("style_updates", {})

                if not translated_text:
                    raise ValueError("Empty translated_text in response")

                return translated_text, summary, style_updates

            except anthropic.RateLimitError:
                wait = 2 ** attempt
                time.sleep(wait)
                last_error = "Rate limited"
            except anthropic.APIStatusError as e:
                if e.status_code >= 500:
                    wait = 2 ** attempt
                    time.sleep(wait)
                    last_error = f"API error {e.status_code}"
                else:
                    raise
            except (json.JSONDecodeError, ValueError) as e:
                if attempt < 3:
                    last_error = str(e)
                    time.sleep(1)
                else:
                    raise

        raise RuntimeError(f"Failed after 4 attempts. Last error: {last_error}")
