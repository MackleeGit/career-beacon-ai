"""
Media Lecture Adapter:
- YouTubeLectureAdapter (YouTube Data API v3 + educational lecture filtering)
"""

import os
import re
import logging
from typing import Dict, Any, Optional, Set
from urllib.parse import quote_plus
import httpx

from app.services.adapters.base import BaseAdapter, AdapterConfig
from app.core.career_fields import CAREER_FIELDS

logger = logging.getLogger("career_beacon.adapters.media")


class YouTubeLectureAdapter(BaseAdapter):
    config = AdapterConfig(
        name="youtube",
        display_label="YouTube Lecture",
        trust_score=0.90,
        allowed_domains={
            "tech", "engineering", "healthcare", "science",
            "business_finance", "business_admin", "trades_industrial",
            "transportation", "protective_service",
        },
        min_substance_chars=200,
        prompt_directive=(
            "Source is an instructional video lecture. Distill the spoken/syllabus concepts into "
            "rigorous, self-contained written principles and applied workplace checkpoints."
        ),
    )

    async def fetch(
        self,
        client: httpx.AsyncClient,
        query: str,
        career_title: str = "",
        excluded_urls: Optional[Set[str]] = None,
        **kwargs: Any,
    ) -> Optional[Dict[str, Any]]:
        excluded = excluded_urls or set()
        field_id = kwargs.get("field_id") or "tech"
        field_mod = CAREER_FIELDS.get(field_id, {}).get("youtube_modifier", "tutorial lecture")
        yt_key = os.getenv("YOUTUBE_API_KEY", "").strip()
        if not yt_key:
            return None

        search_q = f"{query} {career_title} {field_mod}".strip()
        try:
            resp = await client.get(
                "https://www.googleapis.com/youtube/v3/search",
                params={
                    "part": "snippet",
                    "q": search_q,
                    "type": "video",
                    "maxResults": 5,
                    "videoEmbeddable": "true",
                    "relevanceLanguage": "en",
                    "key": yt_key,
                },
                timeout=8.0,
            )
            if resp.status_code != 200:
                return None
            items = resp.json().get("items", [])
            for item in items:
                vid = (item.get("id") or {}).get("videoId")
                if not vid:
                    continue
                video_url = f"https://www.youtube.com/watch?v={vid}"
                if video_url in excluded:
                    continue
                snippet = item.get("snippet") or {}
                title = (snippet.get("title") or query).strip()
                channel = (snippet.get("channelTitle") or "YouTube Lecture").strip()
                desc = (snippet.get("description") or "").strip()

                # Fetch full video description via videos endpoint
                try:
                    v_resp = await client.get(
                        "https://www.googleapis.com/youtube/v3/videos",
                        params={"part": "snippet", "id": vid, "key": yt_key},
                        timeout=6.0,
                    )
                    if v_resp.status_code == 200:
                        v_items = v_resp.json().get("items", [])
                        if v_items:
                            full_desc = (v_items[0].get("snippet", {}).get("description") or "").strip()
                            if len(full_desc) > len(desc):
                                desc = full_desc
                except Exception:
                    pass

                raw_text = f"Lecture Title: {title}\nChannel: {channel}\n\n{desc}".strip()
                if len(raw_text) >= self.config.min_substance_chars:
                    return {
                        "title": title,
                        "source": f"{channel} / YouTube",
                        "source_adapter": self.config.name,
                        "source_url": video_url,
                        "video_id": vid,
                        "raw_text": re.sub(r"\s+", " ", raw_text)[:4500],
                        "trust_score": self.config.trust_score,
                    }
        except Exception as e:
            logger.debug(f"YouTube adapter error: {e}")
        return None
