"""
Universal Open Educational Textbook & Technical Reference Adapters:
- OpenTextbookAdapter (Wikibooks & Wikiversity MediaWiki API for structured courseware & textbooks)
- WikipediaReferenceAdapter (Wikipedia MediaWiki Search & Full-Extract API as reliable technical fallback)
"""

import re
import logging
from typing import Dict, Any, Optional, Set, List
from urllib.parse import quote_plus
import httpx

from app.services.adapters.base import BaseAdapter, AdapterConfig

logger = logging.getLogger("career_beacon.adapters.reference")

_USER_AGENT = "CareerBeacon/2.0 (Educational Career Platform; mailto:research@careerbeacon.ai)"


def _strip_bureaucratic_suffixes(query: str) -> List[str]:
    """Builds progressive search queries: full query -> stripped task suffixes -> core noun phrase."""
    q = (query or "").strip()
    if not q:
        return []
    queries = [q]
    stripped = re.sub(
        r"\b(?:Optimization|Evaluation|Formulation|Policying|Configuration|Interpretation|"
        r"Implementation|Execution|Preparation|Compliance Audit|Management Strategy|Strategy)\b",
        "",
        q,
        flags=re.IGNORECASE,
    )
    stripped = re.sub(r"\s+", " ", stripped).strip(" -,&")
    if stripped and stripped.lower() != q.lower() and len(stripped) >= 4:
        queries.append(stripped)
    tokens = [w for w in re.findall(r"[a-zA-Z0-9-]+", stripped or q) if len(w) > 2]
    if len(tokens) > 2:
        queries.append(" ".join(tokens[:2]))
    return list(dict.fromkeys(queries))


class OpenTextbookAdapter(BaseAdapter):
    config = AdapterConfig(
        name="open_textbook",
        display_label="Wikiversity / Wikibooks",
        trust_score=0.90,
        allowed_domains={
            "tech", "engineering", "healthcare", "science",
            "business_finance", "business_admin", "trades_industrial",
            "transportation", "protective_service", "legal",
        },
        min_substance_chars=240,
        prompt_directive=(
            "Source is an open-access Wikibooks or Wikiversity textbook chapter. "
            "Focus on formal definitions, foundational principles, equations, and structured step-by-step explanations."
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
        search_queries = _strip_bureaucratic_suffixes(query)
        wiki_hosts = [
            ("https://en.wikiversity.org", "Wikiversity Courseware"),
            ("https://en.wikibooks.org", "Wikibooks Open Textbook"),
        ]

        for sq in search_queries[:2]:
            for host, label in wiki_hosts[:1]:
                try:
                    search_url = (
                        f"{host}/w/api.php?action=query&list=search&srsearch={quote_plus(sq)}"
                        f"&srlimit=3&format=json"
                    )
                    s_resp = await client.get(search_url, headers={"User-Agent": _USER_AGENT}, timeout=4.0)
                    if s_resp.status_code != 200:
                        continue
                    hits = s_resp.json().get("query", {}).get("search", [])
                    page_ids = [str(h["pageid"]) for h in hits if h.get("pageid")]
                    if not page_ids:
                        continue

                    ext_url = (
                        f"{host}/w/api.php?action=query&prop=extracts|info&inprop=url"
                        f"&explaintext=1&exchars=4500&pageids={'|'.join(page_ids[:2])}&format=json"
                    )
                    e_resp = await client.get(ext_url, headers={"User-Agent": _USER_AGENT}, timeout=4.0)
                    if e_resp.status_code != 200:
                        continue
                    pages = e_resp.json().get("query", {}).get("pages", {})
                    for pid in page_ids[:2]:
                        page = pages.get(pid) or {}
                        full_url = page.get("fullurl") or ""
                        if not full_url or full_url in excluded:
                            continue
                        title = (page.get("title") or sq).strip()
                        extract = re.sub(r"\s+", " ", page.get("extract") or "").strip()
                        if len(extract) >= self.config.min_substance_chars and "may refer to:" not in extract.lower():
                            return {
                                "title": title,
                                "source": label,
                                "source_adapter": self.config.name,
                                "source_url": full_url,
                                "raw_text": extract[:4500],
                                "trust_score": self.config.trust_score,
                            }
                except Exception as e:
                    logger.debug(f"OpenTextbook adapter error ({host}): {e}")
        return None


class WikipediaReferenceAdapter(BaseAdapter):
    config = AdapterConfig(
        name="wikipedia",
        display_label="Wikipedia Technical Reference",
        trust_score=0.86,
        allowed_domains={
            "tech", "engineering", "healthcare", "science",
            "business_finance", "business_admin", "trades_industrial",
            "transportation", "protective_service", "legal",
        },
        min_substance_chars=260,
        prompt_directive=(
            "Source is an encyclopedic technical reference article. "
            "Focus strictly on verified mechanisms, physical/mathematical principles, industry standards, and operational facts."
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
        search_queries = _strip_bureaucratic_suffixes(query)
        if career_title:
            search_queries.append(f"{search_queries[-1] if search_queries else query} {career_title}")

        for sq in list(dict.fromkeys(search_queries))[:2]:
            try:
                search_url = (
                    f"https://en.wikipedia.org/w/api.php?action=query&list=search"
                    f"&srsearch={quote_plus(sq)}&srlimit=4&format=json"
                )
                s_resp = await client.get(search_url, headers={"User-Agent": _USER_AGENT}, timeout=4.0)
                if s_resp.status_code != 200:
                    continue
                hits = s_resp.json().get("query", {}).get("search", [])
                page_ids = [str(h["pageid"]) for h in hits if h.get("pageid")]
                if not page_ids:
                    continue

                ext_url = (
                    f"https://en.wikipedia.org/w/api.php?action=query&prop=extracts|info&inprop=url"
                    f"&explaintext=1&exchars=5000&pageids={'|'.join(page_ids[:3])}&format=json"
                )
                e_resp = await client.get(ext_url, headers={"User-Agent": _USER_AGENT}, timeout=4.0)
                if e_resp.status_code != 200:
                    continue
                pages = e_resp.json().get("query", {}).get("pages", {})
                for pid in page_ids[:3]:
                    page = pages.get(pid) or {}
                    full_url = page.get("fullurl") or ""
                    if not full_url or full_url in excluded:
                        continue
                    title = (page.get("title") or sq).strip()
                    extract = re.sub(r"\s+", " ", page.get("extract") or "").strip()
                    if (
                        len(extract) >= self.config.min_substance_chars
                        and "may refer to:" not in extract.lower()[:250]
                        and not title.lower().endswith("(disambiguation)")
                    ):
                        return {
                            "title": title,
                            "source": self.config.display_label,
                            "source_adapter": self.config.name,
                            "source_url": full_url,
                            "raw_text": extract[:4500],
                            "trust_score": self.config.trust_score,
                        }
            except Exception as e:
                logger.debug(f"WikipediaReference adapter error for '{sq}': {e}")
        return None
