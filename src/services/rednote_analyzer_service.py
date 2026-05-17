# -*- coding: utf-8 -*-
"""
RedNote (Xiaohongshu) AI Content Analyzer Service.

Uses Google Gemini (primary) via LiteLLM to analyze a RED note and its
comments. Produces a structured RedNoteAnalysis result.
"""

import json
import logging
import os
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

from data_provider.rednote_fetcher import RedNoteComment, RedNoteContent

logger = logging.getLogger(__name__)

_MAX_COMMENT_CHARS = 3000
_MAX_BODY_CHARS = 2000

# Gemini model options exposed to the UI
GEMINI_MODELS = [
    "gemini/gemini-2.0-flash",
    "gemini/gemini-2.5-flash-preview-05-20",
    "gemini/gemini-1.5-flash",
    "gemini/gemini-1.5-pro",
]
GEMINI_MODEL_DEFAULT = GEMINI_MODELS[0]


@dataclass
class RedNoteAnalysis:
    summary: str = ""
    sentiment: str = ""            # positive / neutral / negative / mixed
    sentiment_score: float = 0.0   # -1.0 to 1.0
    key_themes: List[str] = field(default_factory=list)
    comment_patterns: str = ""
    authenticity_signals: List[str] = field(default_factory=list)
    target_audience: str = ""
    action_items: List[str] = field(default_factory=list)
    raw_response: str = ""
    model_used: str = ""
    error: str = ""


def _format_comments(comments: List[RedNoteComment], max_chars: int = _MAX_COMMENT_CHARS) -> str:
    if not comments:
        return "(no comments fetched)"
    lines = []
    for c in comments:
        line = f"- {c.author}: {c.content}"
        if c.likes:
            line += f"  [👍{c.likes}]"
        lines.append(line)
        for sub in c.sub_comments[:3]:
            lines.append(f"  └ {sub.author}: {sub.content}")
    text = "\n".join(lines)
    if len(text) > max_chars:
        text = text[:max_chars] + "\n...(truncated)"
    return text


def _build_prompt(note: RedNoteContent) -> str:
    body = (note.title + "\n\n" + note.desc).strip()
    if len(body) > _MAX_BODY_CHARS:
        body = body[:_MAX_BODY_CHARS] + "...(truncated)"

    tags_str = " ".join(f"#{t}" for t in note.tags) if note.tags else "(none)"
    stats = (
        f"Likes: {note.likes}  Collects: {note.collects}  "
        f"Comments: {note.comments_count}  Shares: {note.shares}"
    )
    comment_block = _format_comments(note.comments)
    author_info = f"{note.author.nickname}" + (f" — {note.author.desc}" if note.author.desc else "")

    return f"""You are an expert social media analyst specializing in Chinese social media platforms. \
Analyze the following Xiaohongshu (小红书 / RED) note and its comments.

---
**Note ID**: {note.note_id}
**Author**: {author_info}
**Tags**: {tags_str}
**Engagement**: {stats}

**Content**:
{body}

**Comments** ({len(note.comments)} fetched):
{comment_block}
---

Respond ONLY with valid JSON — no markdown fences, no extra text:

{{
  "summary": "2-3 sentence summary of the note's content and purpose",
  "sentiment": "positive|neutral|negative|mixed",
  "sentiment_score": <float -1.0 to 1.0>,
  "key_themes": ["theme1", "theme2", ...],
  "comment_patterns": "Patterns in the comments: tone, common reactions, questions, sentiment shifts",
  "authenticity_signals": ["signal1", "signal2", ...],
  "target_audience": "Who this content is aimed at",
  "action_items": ["Insight or recommendation 1", "Insight or recommendation 2", ...]
}}

Guidelines:
- authenticity_signals: note signs of sponsored content, bot-like comments, organic engagement, or astroturfing
- action_items: practical insights for content creators, marketers, or consumers
- Be factual; base analysis only on what is visible in the note and comments
"""


def _call_gemini(prompt: str, api_key: str, model: str) -> tuple[str, str]:
    """Call Gemini via LiteLLM. Returns (response_text, model_name)."""
    import litellm

    litellm_model = model if model.startswith("gemini/") else f"gemini/{model}"
    response = litellm.completion(
        model=litellm_model,
        messages=[{"role": "user", "content": prompt}],
        temperature=0.3,
        api_key=api_key,
    )
    text = response.choices[0].message.content or ""
    return text.strip(), litellm_model


def _resolve_gemini_key(override: Optional[str] = None) -> str:
    """Return the first non-empty Gemini key from override → env."""
    if override and override.strip():
        return override.strip()
    return os.getenv("GEMINI_API_KEY", "").strip()


def _parse_llm_response(text: str) -> Dict[str, Any]:
    """Parse JSON from LLM response, stripping any markdown fences."""
    clean = text.strip()
    if clean.startswith("```"):
        clean = clean.split("\n", 1)[-1]
        if clean.endswith("```"):
            clean = clean.rsplit("```", 1)[0]
    clean = clean.strip()
    try:
        return json.loads(clean)
    except json.JSONDecodeError:
        try:
            from json_repair import repair_json
            return json.loads(repair_json(clean))
        except Exception:
            return {}


class RedNoteAnalyzerService:
    """Analyze a Xiaohongshu note using Google Gemini."""

    def __init__(
        self,
        gemini_api_key: Optional[str] = None,
        model: str = GEMINI_MODEL_DEFAULT,
    ):
        self.api_key = _resolve_gemini_key(gemini_api_key)
        self.model = model

    def analyze(self, note: RedNoteContent) -> RedNoteAnalysis:
        """Run Gemini AI analysis on a fetched RedNoteContent."""
        result = RedNoteAnalysis()
        if not self.api_key:
            result.error = (
                "Gemini API key is not set. Enter it in the sidebar or set GEMINI_API_KEY in .env."
            )
            return result

        try:
            prompt = _build_prompt(note)
            raw_text, model_used = _call_gemini(prompt, self.api_key, self.model)
            result.raw_response = raw_text
            result.model_used = model_used

            parsed = _parse_llm_response(raw_text)
            result.summary = str(parsed.get("summary", ""))
            result.sentiment = str(parsed.get("sentiment", ""))
            try:
                result.sentiment_score = float(parsed.get("sentiment_score", 0.0))
            except (TypeError, ValueError):
                result.sentiment_score = 0.0
            result.key_themes = [str(t) for t in (parsed.get("key_themes") or [])]
            result.comment_patterns = str(parsed.get("comment_patterns", ""))
            result.authenticity_signals = [str(s) for s in (parsed.get("authenticity_signals") or [])]
            result.target_audience = str(parsed.get("target_audience", ""))
            result.action_items = [str(a) for a in (parsed.get("action_items") or [])]

        except Exception as exc:
            result.error = str(exc)
            logger.error("RedNote Gemini analysis failed: %s", exc)

        return result
