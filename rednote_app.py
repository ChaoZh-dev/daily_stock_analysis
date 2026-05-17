# -*- coding: utf-8 -*-
"""
RedNote (小红书) AI Content Analyzer — Streamlit App

Usage:
    streamlit run rednote_app.py

Required env vars (set in .env or sidebar):
    RAPIDAPI_KEY   — RapidAPI subscription key (xiaohongshu-all-api)
    At least one LLM key: GEMINI_API_KEY | DEEPSEEK_API_KEY | ANTHROPIC_API_KEY |
                          OPENAI_API_KEY | AIHUBMIX_KEY | ANSPIRE_API_KEYS
"""

import os
import sys

# Allow imports from project root
sys.path.insert(0, os.path.dirname(__file__))

# Load .env before anything else
try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass

import streamlit as st

st.set_page_config(
    page_title="RedNote AI Analyzer",
    page_icon="📕",
    layout="wide",
    initial_sidebar_state="expanded",
)

# ── Sidebar ────────────────────────────────────────────────────────────────────

with st.sidebar:
    st.title("📕 RedNote AI")
    st.caption("Analyze Xiaohongshu notes with AI")
    st.divider()

    st.subheader("🔑 API Keys")
    rapidapi_key = st.text_input(
        "RapidAPI Key",
        value=os.getenv("RAPIDAPI_KEY", ""),
        type="password",
        help="Your RapidAPI key for the xiaohongshu-all-api endpoint.",
    )

    st.caption("**LLM key** (any one):")
    llm_key_choice = st.selectbox(
        "Provider",
        ["Auto-detect from env", "Gemini", "DeepSeek", "Anthropic Claude",
         "OpenAI / Compatible", "AIHubmix", "Anspire"],
        index=0,
    )
    llm_key_input = ""
    llm_base_url = ""
    if llm_key_choice != "Auto-detect from env":
        llm_key_input = st.text_input(f"{llm_key_choice} API Key", type="password")
        if llm_key_choice == "OpenAI / Compatible":
            llm_base_url = st.text_input("Base URL (optional)", placeholder="https://api.openai.com/v1")

    st.divider()
    st.subheader("⚙️ Options")
    fetch_comments = st.toggle("Fetch comments", value=True)
    max_comment_pages = st.slider("Comment pages", 1, 5, 2, disabled=not fetch_comments)
    st.divider()
    st.markdown(
        "API: [xiaohongshu-all-api](https://rapidapi.com/dataapiman/api/xiaohongshu-all-api) "
        "on RapidAPI"
    )


# ── Apply sidebar key overrides to env ────────────────────────────────────────

def _apply_key_override(choice: str, key: str, base: str) -> None:
    mapping = {
        "Gemini": "GEMINI_API_KEY",
        "DeepSeek": "DEEPSEEK_API_KEY",
        "Anthropic Claude": "ANTHROPIC_API_KEY",
        "OpenAI / Compatible": "OPENAI_API_KEY",
        "AIHubmix": "AIHUBMIX_KEY",
        "Anspire": "ANSPIRE_API_KEYS",
    }
    if choice in mapping and key:
        os.environ[mapping[choice]] = key
    if choice == "OpenAI / Compatible" and base:
        os.environ["OPENAI_BASE_URL"] = base
    if rapidapi_key:
        os.environ["RAPIDAPI_KEY"] = rapidapi_key


_apply_key_override(llm_key_choice, llm_key_input, llm_base_url)


# ── Main area ──────────────────────────────────────────────────────────────────

st.title("📕 RedNote AI Analyzer")
st.markdown(
    "Paste a Xiaohongshu (小红书) note URL or note ID below. "
    "The app fetches the note content and comments via RapidAPI, then uses AI to analyze them."
)

col_input, col_btn = st.columns([5, 1])
with col_input:
    note_input = st.text_input(
        "Note URL or ID",
        placeholder="https://www.xiaohongshu.com/explore/abc123... or just the note ID",
        label_visibility="collapsed",
    )
with col_btn:
    analyze_btn = st.button("Analyze", type="primary", use_container_width=True)


# ── Sentiment badge helper ─────────────────────────────────────────────────────

def _sentiment_badge(sentiment: str, score: float) -> str:
    icons = {
        "positive": "🟢",
        "neutral": "⚪",
        "negative": "🔴",
        "mixed": "🟡",
    }
    icon = icons.get(sentiment.lower(), "❓")
    score_str = f"{score:+.2f}" if score != 0 else ""
    return f"{icon} **{sentiment.capitalize()}** {score_str}"


# ── Session state ──────────────────────────────────────────────────────────────

if "note" not in st.session_state:
    st.session_state.note = None
if "analysis" not in st.session_state:
    st.session_state.analysis = None


# ── Fetch + analyze ────────────────────────────────────────────────────────────

if analyze_btn and note_input.strip():
    if not rapidapi_key and not os.getenv("RAPIDAPI_KEY"):
        st.error("Please enter your RapidAPI key in the sidebar.")
        st.stop()

    with st.spinner("Fetching note from Xiaohongshu…"):
        try:
            from data_provider.rednote_fetcher import RedNoteFetcher
            fetcher = RedNoteFetcher(api_key=rapidapi_key or os.getenv("RAPIDAPI_KEY"))
            if fetch_comments:
                note = fetcher.get_note_with_comments(
                    note_input.strip(), max_comment_pages=max_comment_pages
                )
            else:
                note = fetcher.get_note_detail(note_input.strip())
            st.session_state.note = note
            st.session_state.analysis = None
        except Exception as exc:
            st.error(f"Failed to fetch note: {exc}")
            st.session_state.note = None
            st.stop()

    with st.spinner("Running AI analysis…"):
        try:
            from src.services.rednote_analyzer_service import RedNoteAnalyzerService
            svc = RedNoteAnalyzerService()
            analysis = svc.analyze(st.session_state.note)
            st.session_state.analysis = analysis
            if analysis.error:
                st.warning(f"AI analysis encountered an error: {analysis.error}")
        except Exception as exc:
            st.warning(f"AI analysis failed: {exc}")


# ── Display results ────────────────────────────────────────────────────────────

note = st.session_state.note
analysis = st.session_state.analysis

if note is None:
    st.info("Enter a Xiaohongshu note URL or ID above and click **Analyze**.")
    st.stop()

# ── Note overview ──────────────────────────────────────────────────────────────

st.divider()
left, right = st.columns([3, 2])

with left:
    st.subheader(note.title or "(no title)")
    if note.author.nickname:
        st.caption(f"by **{note.author.nickname}**" + (f" — {note.author.desc}" if note.author.desc else ""))

    if note.tags:
        st.markdown(" ".join(f"`#{t}`" for t in note.tags))

    st.markdown(note.desc or "(no description)")

    if note.url:
        st.markdown(f"[Open on Xiaohongshu ↗]({note.url})")

with right:
    # Images
    if note.images:
        cols = st.columns(min(len(note.images), 3))
        for i, img in enumerate(note.images[:6]):
            if img.url:
                with cols[i % 3]:
                    st.image(img.url, use_container_width=True)

# Engagement stats
st.markdown("")
m1, m2, m3, m4 = st.columns(4)
m1.metric("❤️ Likes", f"{note.likes:,}")
m2.metric("⭐ Collects", f"{note.collects:,}")
m3.metric("💬 Comments", f"{note.comments_count:,}")
m4.metric("↗ Shares", f"{note.shares:,}")

# ── AI Analysis ───────────────────────────────────────────────────────────────

if analysis:
    st.divider()
    st.subheader("🤖 AI Analysis")
    if analysis.model_used:
        st.caption(f"Model: `{analysis.model_used}`")

    if analysis.error and not analysis.summary:
        st.error(f"Analysis failed: {analysis.error}")
    else:
        # Summary + sentiment
        col_s, col_sent = st.columns([3, 1])
        with col_s:
            st.markdown("**Summary**")
            st.markdown(analysis.summary or "—")
        with col_sent:
            st.markdown("**Sentiment**")
            if analysis.sentiment:
                st.markdown(_sentiment_badge(analysis.sentiment, analysis.sentiment_score))

        # Themes
        if analysis.key_themes:
            st.markdown("**Key Themes**")
            st.markdown("  ".join(f"`{t}`" for t in analysis.key_themes))

        # Target audience
        if analysis.target_audience:
            st.markdown(f"**Target Audience**: {analysis.target_audience}")

        # Comment patterns
        if analysis.comment_patterns:
            with st.expander("💬 Comment Patterns"):
                st.markdown(analysis.comment_patterns)

        # Authenticity signals
        if analysis.authenticity_signals:
            with st.expander("🔍 Authenticity Signals"):
                for sig in analysis.authenticity_signals:
                    st.markdown(f"- {sig}")

        # Action items
        if analysis.action_items:
            with st.expander("✅ Action Items / Insights"):
                for item in analysis.action_items:
                    st.markdown(f"- {item}")

# ── Raw comments ──────────────────────────────────────────────────────────────

if note.comments:
    st.divider()
    with st.expander(f"💬 Comments ({len(note.comments)} fetched)"):
        for c in note.comments:
            with st.container():
                st.markdown(f"**{c.author or 'Anonymous'}**" + (f" 👍{c.likes}" if c.likes else ""))
                st.markdown(c.content or "*(empty)*")
                for sub in c.sub_comments:
                    st.markdown(
                        f"&nbsp;&nbsp;&nbsp;&nbsp;↳ **{sub.author or '—'}**: {sub.content}",
                        unsafe_allow_html=True,
                    )
                st.markdown("---")

# ── Raw API response (debug) ───────────────────────────────────────────────────

with st.expander("🛠 Raw API response (debug)"):
    import json as _json
    st.code(_json.dumps(note.raw, ensure_ascii=False, indent=2), language="json")
