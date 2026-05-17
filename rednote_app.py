# -*- coding: utf-8 -*-
"""
RedNote (小红书) AI Content Analyzer — Streamlit App

Usage:
    streamlit run rednote_app.py

Required keys (enter in sidebar or set in .env):
    RAPIDAPI_KEY    — RapidAPI key for xiaohongshu-all-api
    GEMINI_API_KEY  — Google Gemini API key (https://aistudio.google.com)
"""

import os
import sys

sys.path.insert(0, os.path.dirname(__file__))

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
    st.title("📕 RedNote AI Analyzer")
    st.caption("Powered by Xiaohongshu API + Google Gemini")
    st.divider()

    st.subheader("🔑 API Keys")

    rapidapi_key = st.text_input(
        "RapidAPI Key",
        value=os.getenv("RAPIDAPI_KEY", ""),
        type="password",
        placeholder="Enter your RapidAPI key",
        help="RapidAPI key for xiaohongshu-all-api (dataapiman). "
             "Get one at rapidapi.com/dataapiman/api/xiaohongshu-all-api",
    )

    gemini_api_key = st.text_input(
        "Gemini API Key",
        value=os.getenv("GEMINI_API_KEY", ""),
        type="password",
        placeholder="Enter your Gemini API key",
        help="Google AI Studio API key. Get one free at aistudio.google.com",
    )

    st.divider()
    st.subheader("🤖 Gemini Model")
    from src.services.rednote_analyzer_service import GEMINI_MODELS, GEMINI_MODEL_DEFAULT

    gemini_model = st.selectbox(
        "Model",
        GEMINI_MODELS,
        index=GEMINI_MODELS.index(GEMINI_MODEL_DEFAULT),
        help="gemini-2.0-flash is fast and free-tier friendly. Use 1.5-pro for deeper analysis.",
    )

    st.divider()
    st.subheader("⚙️ Options")
    fetch_comments = st.toggle("Fetch comments", value=True)
    max_comment_pages = st.slider(
        "Comment pages to fetch", 1, 5, 2, disabled=not fetch_comments
    )

    st.divider()
    st.markdown(
        "📡 **Data**: [xiaohongshu-all-api](https://rapidapi.com/dataapiman/api/xiaohongshu-all-api)\n\n"
        "🤖 **AI**: [Google AI Studio](https://aistudio.google.com)"
    )


# ── Apply sidebar keys to env so downstream code picks them up ─────────────────

if rapidapi_key:
    os.environ["RAPIDAPI_KEY"] = rapidapi_key
if gemini_api_key:
    os.environ["GEMINI_API_KEY"] = gemini_api_key


# ── Main area ──────────────────────────────────────────────────────────────────

st.title("📕 RedNote AI Analyzer")
st.markdown(
    "Paste a **Xiaohongshu (小红书)** note URL or note ID. "
    "The app fetches the note and comments via RapidAPI, then uses **Gemini** to analyze them."
)

# Key status indicators
col_r, col_g, col_spacer = st.columns([1, 1, 4])
with col_r:
    if rapidapi_key:
        st.success("✅ RapidAPI key set")
    else:
        st.warning("⚠️ No RapidAPI key")
with col_g:
    if gemini_api_key:
        st.success("✅ Gemini key set")
    else:
        st.warning("⚠️ No Gemini key")

st.markdown("")

col_input, col_btn = st.columns([5, 1])
with col_input:
    note_input = st.text_input(
        "Note URL or ID",
        placeholder="https://www.xiaohongshu.com/explore/abc123...  or just the note ID",
        label_visibility="collapsed",
    )
with col_btn:
    analyze_btn = st.button("Analyze ▶", type="primary", use_container_width=True)


# ── Helpers ────────────────────────────────────────────────────────────────────

def _sentiment_badge(sentiment: str, score: float) -> str:
    icons = {"positive": "🟢", "neutral": "⚪", "negative": "🔴", "mixed": "🟡"}
    icon = icons.get(sentiment.lower(), "❓")
    score_str = f"({score:+.2f})" if score != 0 else ""
    return f"{icon} **{sentiment.capitalize()}** {score_str}"


# ── Session state ──────────────────────────────────────────────────────────────

if "note" not in st.session_state:
    st.session_state.note = None
if "analysis" not in st.session_state:
    st.session_state.analysis = None


# ── Fetch + Analyze ────────────────────────────────────────────────────────────

if analyze_btn and note_input.strip():
    if not rapidapi_key:
        st.error("Please enter your **RapidAPI key** in the sidebar first.")
        st.stop()
    if not gemini_api_key:
        st.error("Please enter your **Gemini API key** in the sidebar first.")
        st.stop()

    with st.spinner("📡 Fetching note from Xiaohongshu…"):
        try:
            from data_provider.rednote_fetcher import RedNoteFetcher
            fetcher = RedNoteFetcher(api_key=rapidapi_key)
            if fetch_comments:
                note = fetcher.get_note_with_comments(
                    note_input.strip(), max_comment_pages=max_comment_pages
                )
            else:
                note = fetcher.get_note_detail(note_input.strip())
            st.session_state.note = note
            st.session_state.analysis = None
        except Exception as exc:
            st.error(f"❌ Failed to fetch note: {exc}")
            st.stop()

    with st.spinner(f"🤖 Analyzing with {gemini_model}…"):
        try:
            from src.services.rednote_analyzer_service import RedNoteAnalyzerService
            svc = RedNoteAnalyzerService(gemini_api_key=gemini_api_key, model=gemini_model)
            analysis = svc.analyze(st.session_state.note)
            st.session_state.analysis = analysis
            if analysis.error:
                st.warning(f"⚠️ AI analysis warning: {analysis.error}")
        except Exception as exc:
            st.warning(f"⚠️ AI analysis failed: {exc}")


# ── Display ────────────────────────────────────────────────────────────────────

note = st.session_state.note
analysis = st.session_state.analysis

if note is None:
    st.info("👆 Enter a Xiaohongshu note URL or ID above and click **Analyze ▶**")
    st.stop()

# ── Note content ───────────────────────────────────────────────────────────────

st.divider()
left, right = st.columns([3, 2])

with left:
    st.subheader(note.title or "(no title)")
    if note.author.nickname:
        author_line = f"**{note.author.nickname}**"
        if note.author.desc:
            author_line += f" — {note.author.desc}"
        st.caption(f"by {author_line}")

    if note.tags:
        st.markdown("  ".join(f"`#{t}`" for t in note.tags))

    st.markdown(note.desc or "*(no description)*")

    if note.url:
        st.markdown(f"[🔗 Open on Xiaohongshu]({note.url})")

with right:
    if note.images:
        cols = st.columns(min(len(note.images), 3))
        for i, img in enumerate(note.images[:6]):
            if img.url:
                with cols[i % 3]:
                    try:
                        st.image(img.url, use_container_width=True)
                    except Exception:
                        pass

# Engagement metrics
st.markdown("")
m1, m2, m3, m4 = st.columns(4)
m1.metric("❤️ Likes", f"{note.likes:,}")
m2.metric("⭐ Collects", f"{note.collects:,}")
m3.metric("💬 Comments", f"{note.comments_count:,}")
m4.metric("↗ Shares", f"{note.shares:,}")


# ── AI Analysis ───────────────────────────────────────────────────────────────

if analysis:
    st.divider()
    st.subheader("🤖 Gemini Analysis")
    if analysis.model_used:
        st.caption(f"Model: `{analysis.model_used}`")

    if analysis.error and not analysis.summary:
        st.error(f"Analysis failed: {analysis.error}")
    else:
        # Summary + sentiment side by side
        col_sum, col_sent = st.columns([3, 1])
        with col_sum:
            st.markdown("**📝 Summary**")
            st.markdown(analysis.summary or "—")
        with col_sent:
            st.markdown("**💬 Sentiment**")
            if analysis.sentiment:
                st.markdown(_sentiment_badge(analysis.sentiment, analysis.sentiment_score))
            # Sentiment score bar
            if analysis.sentiment_score != 0:
                # Map -1..1 to 0..1 for progress bar
                st.progress((analysis.sentiment_score + 1) / 2)

        st.markdown("")

        # Key themes
        if analysis.key_themes:
            st.markdown("**🏷️ Key Themes**")
            st.markdown("  ".join(f"`{t}`" for t in analysis.key_themes))

        # Target audience
        if analysis.target_audience:
            st.markdown(f"**👥 Target Audience**: {analysis.target_audience}")

        st.markdown("")
        col_a, col_b = st.columns(2)

        with col_a:
            if analysis.comment_patterns:
                with st.expander("💬 Comment Patterns", expanded=True):
                    st.markdown(analysis.comment_patterns)

            if analysis.authenticity_signals:
                with st.expander("🔍 Authenticity Signals", expanded=True):
                    for sig in analysis.authenticity_signals:
                        st.markdown(f"- {sig}")

        with col_b:
            if analysis.action_items:
                with st.expander("✅ Action Items / Insights", expanded=True):
                    for item in analysis.action_items:
                        st.markdown(f"- {item}")


# ── Raw comments ──────────────────────────────────────────────────────────────

if note.comments:
    st.divider()
    with st.expander(f"💬 Raw Comments ({len(note.comments)} fetched)"):
        for c in note.comments:
            st.markdown(
                f"**{c.author or 'Anonymous'}**"
                + (f" &nbsp;👍 {c.likes}" if c.likes else ""),
                unsafe_allow_html=True,
            )
            st.markdown(c.content or "*(empty)*")
            for sub in c.sub_comments:
                st.markdown(
                    f"&nbsp;&nbsp;&nbsp;&nbsp;↳ **{sub.author or '—'}**: {sub.content}",
                    unsafe_allow_html=True,
                )
            st.markdown("---")


# ── Debug ──────────────────────────────────────────────────────────────────────

with st.expander("🛠 Raw API response (debug)"):
    import json as _json
    st.code(_json.dumps(note.raw, ensure_ascii=False, indent=2), language="json")
