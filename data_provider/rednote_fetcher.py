# -*- coding: utf-8 -*-
"""
RedNote (Xiaohongshu) data fetcher via RapidAPI.

Wraps the xiaohongshu-all-api (dataapiman) on RapidAPI.
Required env:
  RAPIDAPI_KEY   — your RapidAPI subscription key
  REDNOTE_API_HOST (optional) — override API host, default: xiaohongshu-all-api.p.rapidapi.com
"""

import logging
import os
import re
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional
from urllib.parse import urlparse

import requests

logger = logging.getLogger(__name__)

_DEFAULT_HOST = "xiaohongshu-all-api.p.rapidapi.com"
_TIMEOUT = 15


@dataclass
class RedNoteImage:
    url: str
    width: int = 0
    height: int = 0


@dataclass
class RedNoteAuthor:
    user_id: str = ""
    nickname: str = ""
    avatar: str = ""
    desc: str = ""


@dataclass
class RedNoteComment:
    comment_id: str = ""
    author: str = ""
    content: str = ""
    likes: int = 0
    created_at: str = ""
    sub_comments: List["RedNoteComment"] = field(default_factory=list)


@dataclass
class RedNoteContent:
    note_id: str = ""
    note_type: str = ""          # "normal" | "video"
    title: str = ""
    desc: str = ""
    author: RedNoteAuthor = field(default_factory=RedNoteAuthor)
    images: List[RedNoteImage] = field(default_factory=list)
    video_url: str = ""
    likes: int = 0
    collects: int = 0
    comments_count: int = 0
    shares: int = 0
    tags: List[str] = field(default_factory=list)
    created_at: str = ""
    url: str = ""
    comments: List[RedNoteComment] = field(default_factory=list)
    raw: Dict[str, Any] = field(default_factory=dict)


def extract_note_id(url_or_id: str) -> str:
    """Extract note ID from a Xiaohongshu URL or return the input if already an ID."""
    text = url_or_id.strip()
    # Match /explore/{id} or /discovery/item/{id}
    m = re.search(r'/(?:explore|discovery/item)/([A-Za-z0-9]+)', text)
    if m:
        return m.group(1)
    # Match /search_result/... or other paths where the last path component is the ID
    parsed = urlparse(text)
    if parsed.scheme:
        last = parsed.path.rstrip('/').split('/')[-1]
        if re.fullmatch(r'[A-Za-z0-9]{16,}', last):
            return last
    # Assume plain ID
    clean = text.split('?')[0].rstrip('/').split('/')[-1]
    return clean


def _headers(api_key: str, host: str) -> Dict[str, str]:
    return {
        "x-rapidapi-key": api_key,
        "x-rapidapi-host": host,
    }


def _safe_int(v: Any, default: int = 0) -> int:
    try:
        return int(v)
    except (TypeError, ValueError):
        return default


def _parse_author(data: Dict[str, Any]) -> RedNoteAuthor:
    user = data.get("user") or data.get("author") or data.get("userInfo") or {}
    if isinstance(user, str):
        return RedNoteAuthor(nickname=user)
    return RedNoteAuthor(
        user_id=str(user.get("userId") or user.get("user_id") or user.get("id") or ""),
        nickname=str(user.get("nickname") or user.get("name") or user.get("userName") or ""),
        avatar=str(user.get("avatar") or user.get("avatarUrl") or user.get("image") or ""),
        desc=str(user.get("desc") or user.get("description") or ""),
    )


def _parse_images(data: Dict[str, Any]) -> List[RedNoteImage]:
    raw_imgs = data.get("imageList") or data.get("images") or data.get("image_list") or []
    imgs = []
    for img in raw_imgs:
        if isinstance(img, str):
            imgs.append(RedNoteImage(url=img))
        elif isinstance(img, dict):
            url = (
                img.get("urlDefault")
                or img.get("url")
                or img.get("originUrl")
                or img.get("infoList", [{}])[0].get("url", "") if img.get("infoList") else ""
            )
            imgs.append(RedNoteImage(
                url=str(url),
                width=_safe_int(img.get("width")),
                height=_safe_int(img.get("height")),
            ))
    return imgs


def _parse_tags(data: Dict[str, Any]) -> List[str]:
    tags = data.get("tagList") or data.get("tags") or data.get("hashTags") or []
    result = []
    for t in tags:
        if isinstance(t, str):
            result.append(t)
        elif isinstance(t, dict):
            name = t.get("name") or t.get("tag") or t.get("text") or ""
            if name:
                result.append(str(name))
    return result


def _parse_note(raw: Dict[str, Any], note_id: str) -> RedNoteContent:
    # Some APIs wrap the note under "data", "note", "noteDetail" etc.
    data = raw
    for key in ("data", "note", "noteDetail", "result"):
        if key in raw and isinstance(raw[key], dict):
            data = raw[key]
            break

    interact = data.get("interactInfo") or data.get("interact_info") or {}

    return RedNoteContent(
        note_id=str(data.get("noteId") or data.get("note_id") or data.get("id") or note_id),
        note_type=str(data.get("type") or data.get("noteType") or "normal"),
        title=str(data.get("title") or ""),
        desc=str(data.get("desc") or data.get("content") or data.get("description") or ""),
        author=_parse_author(data),
        images=_parse_images(data),
        video_url=str(
            (data.get("video") or {}).get("media", {}).get("stream", {}).get("h264", [{}])[0].get("masterUrl", "")
            if isinstance(data.get("video"), dict) else ""
        ),
        likes=_safe_int(interact.get("likedCount") or data.get("likes") or data.get("likeCount")),
        collects=_safe_int(interact.get("collectedCount") or data.get("collects") or data.get("collectCount")),
        comments_count=_safe_int(interact.get("commentCount") or data.get("comments") or data.get("commentCount")),
        shares=_safe_int(interact.get("shareCount") or data.get("shares") or data.get("shareCount")),
        tags=_parse_tags(data),
        created_at=str(data.get("time") or data.get("createTime") or data.get("publishTime") or ""),
        url=str(data.get("shareLink") or data.get("noteUrl") or ""),
        raw=raw,
    )


def _parse_comment(raw: Dict[str, Any]) -> RedNoteComment:
    user = raw.get("user") or raw.get("userInfo") or {}
    if isinstance(user, dict):
        author_name = user.get("nickname") or user.get("name") or ""
    else:
        author_name = str(user)
    sub_raw = raw.get("subComments") or raw.get("subcomments") or raw.get("childComments") or []
    return RedNoteComment(
        comment_id=str(raw.get("id") or raw.get("commentId") or ""),
        author=str(author_name),
        content=str(raw.get("content") or raw.get("text") or ""),
        likes=_safe_int(raw.get("likeCount") or raw.get("likes")),
        created_at=str(raw.get("time") or raw.get("createTime") or ""),
        sub_comments=[_parse_comment(s) for s in sub_raw if isinstance(s, dict)],
    )


class RedNoteFetcher:
    """Fetches Xiaohongshu note content and comments via RapidAPI."""

    def __init__(self, api_key: Optional[str] = None, host: Optional[str] = None):
        self.api_key = api_key or os.getenv("RAPIDAPI_KEY", "")
        self.host = host or os.getenv("REDNOTE_API_HOST", _DEFAULT_HOST)
        self.base_url = f"https://{self.host}"

    def _get(self, path: str, params: Dict[str, Any]) -> Dict[str, Any]:
        if not self.api_key:
            raise ValueError("RAPIDAPI_KEY is not configured.")
        url = f"{self.base_url}{path}"
        logger.debug("GET %s params=%s", url, params)
        resp = requests.get(
            url,
            headers=_headers(self.api_key, self.host),
            params=params,
            timeout=_TIMEOUT,
        )
        resp.raise_for_status()
        return resp.json()

    def get_note_detail(self, url_or_id: str) -> RedNoteContent:
        """Fetch note detail. Accepts a full Xiaohongshu URL or bare note ID."""
        note_id = extract_note_id(url_or_id)
        logger.info("Fetching note detail for note_id=%s", note_id)
        raw = self._get("/note_detail", {"note_id": note_id})
        return _parse_note(raw, note_id)

    def get_note_comments(
        self,
        note_id: str,
        cursor: str = "",
        limit: int = 20,
    ) -> tuple[List[RedNoteComment], str]:
        """
        Fetch a page of comments for a note.

        Returns (comments, next_cursor). next_cursor is empty when no more pages.
        """
        params: Dict[str, Any] = {"note_id": note_id, "num": limit}
        if cursor:
            params["cursor"] = cursor
        logger.info("Fetching comments for note_id=%s cursor=%s", note_id, cursor)
        raw = self._get("/note_comments", params)

        # Unwrap common response shapes
        data = raw
        for key in ("data", "result", "comments"):
            if key in raw and isinstance(raw[key], (dict, list)):
                data = raw[key]
                break

        comment_list: List[Dict] = []
        next_cursor = ""
        if isinstance(data, list):
            comment_list = data
        elif isinstance(data, dict):
            comment_list = data.get("comments") or data.get("list") or data.get("data") or []
            next_cursor = str(data.get("cursor") or data.get("nextCursor") or "")

        return [_parse_comment(c) for c in comment_list if isinstance(c, dict)], next_cursor

    def get_note_with_comments(
        self,
        url_or_id: str,
        max_comment_pages: int = 2,
    ) -> RedNoteContent:
        """Convenience: fetch note detail + first N pages of comments."""
        note = self.get_note_detail(url_or_id)
        comments: List[RedNoteComment] = []
        cursor = ""
        for _ in range(max_comment_pages):
            page, cursor = self.get_note_comments(note.note_id, cursor=cursor)
            comments.extend(page)
            if not cursor:
                break
        note.comments = comments
        return note
