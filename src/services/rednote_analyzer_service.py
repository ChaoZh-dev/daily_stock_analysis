# -*- coding: utf-8 -*-
"""
RedNote (Xiaohongshu) AI Content Analyzer Service.

Uses the project's configured LLM (via LiteLLM) to analyze a RED note and its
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

    return f"""You are an expert social media analyst. Analyze the following Xiaohongshu (小红书 / RED) note and its comments.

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

Please provide a structured analysis in the following JSON format (respond ONLY with valid JSON, no markdown fences):

{{
  "summary": "2-3 sentence summary of the note's content and purpose",
  "sentiment": "positive|neutral|negative|mixed",
  "sentiment_score": <float -1.0 to 1.0>,
  "key_themes": ["theme1", "theme2", ...],
  "comment_patterns": "Describe patterns in the comments (tone, common reactions, questions asked, notable sentiment shifts)",
  "authenticity_signals": ["signal1", "signal2", ...],
  "target_audience": "Who this content is aimed at",
  "action_items": ["Insight or recommendation 1", "Insight or recommendation 2", ...]
}}

Guidelines:
- authenticity_signals: note any signs of sponsored content, bot-like comments, organic engagement, or potential astroturfing
- action_items: practical insights for content creators, marketers, or consumers
- Be concise and factual; base analysis only on what is visible in the note and comments
"""


def _call_llm(prompt: str) -> tuple[str, str]:
    """Call the configured LLM. Returns (response_text, model_name)."""
    try:
        import litellm

        # Try to use the project config if available
        model = ""
        api_key = None
        api_base = None

        try:
            from src.config import get_config
            cfg = get_config()
            models = getattr(cfg, "litellm_model_list", [])
            if models:
                m = models[0]
                model = m.get("litellm_params", {}).get("model", "")
                api_key = m.get("litellm_params", {}).get("api_key")
                api_base = m.get("litellm_params", {}).get("api_base")
        except Exception:
            pass

        # Fallback: infer model from env
        if not model:
            if os.getenv("GEMINI_API_KEY"):
                model = "gemini/gemini-2.0-flash"
            elif os.getenv("DEEPSEEK_API_KEY"):
                model = "deepseek/deepseek-chat"
                api_key = os.getenv("DEEPSEEK_API_KEY")
            elif os.getenv("ANTHROPIC_API_KEY"):
                model = "anthropic/claude-haiku-4-5-20251001"
                api_key = os.getenv("ANTHROPIC_API_KEY")
            elif os.getenv("OPENAI_API_KEY"):
                model = "gpt-4o-mini"
                api_key = os.getenv("OPENAI_API_KEY")
                api_base = os.getenv("OPENAI_BASE_URL") or None
            elif os.getenv("AIHUBMIX_KEY"):
                model = "gpt-4o-mini"
                api_key = os.getenv("AIHUBMIX_KEY")
                api_base = "https://aihubmix.com/v1"
            elif os.getenv("ANSPIRE_API_KEYS"):
                model = "openai/" + (os.getenv("ANSPIRE_LLM_MODEL") or "Doubao-Seed-2.0-lite")
                api_key = os.getenv("ANSPIRE_API_KEYS", "").split(",")[0].strip()
                api_base = os.getenv("ANSPIRE_LLM_BASE_URL") or "https://open-gateway.anspire.cn/v6"
            else:
                raise ValueError(
                    "No LLM API key found. Set one of: GEMINI_API_KEY, DEEPSEEK_API_KEY, "
                    "ANTHROPIC_API_KEY, OPENAI_API_KEY, AIHUBMIX_KEY, or ANSPIRE_API_KEYS."
                )

        kwargs: Dict[str, Any] = {
            "model": model,
            "messages": [{"role": "user", "content": prompt}],
            "temperature": 0.3,
        }
        if api_key:
            kwargs["api_key"] = api_key
        if api_base:
            kwargs["api_base"] = api_base

        response = litellm.completion(**kwargs)
        text = response.choices[0].message.content or ""
        return text.strip(), model

    except Exception as exc:
        logger.error("LLM call failed: %s", exc)
        raise


def _parse_llm_response(text: str) -> Dict[str, Any]:
    """Parse JSON from LLM response, stripping any markdown fences."""
    clean = text.strip()
    if clean.startswith("```"):
        clean = clean.split("\n", 1)[-1]
        if clean.endswith("```"):
            clean = clean.rsplit("```", 1)[0]
    try:
        return json.loads(clean)
    except json.JSONDecodeError:
        try:
            from json_repair import repair_json
            return json.loads(repair_json(clean))
        except Exception:
            return {}


class RedNoteAnalyzerService:
    """Analyze a Xiaohongshu note using the configured LLM."""

    def analyze(self, note: RedNoteContent) -> RedNoteAnalysis:
        """Run AI analysis on a fetched RedNoteContent."""
        result = RedNoteAnalysis()
        try:
            prompt = _build_prompt(note)
            raw_text, model = _call_llm(prompt)
            result.raw_response = raw_text
            result.model_used = model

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
            logger.error("RedNote analysis failed: %s", exc)

        return result
