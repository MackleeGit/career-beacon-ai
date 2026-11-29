"""
Technical, Software & Cybersecurity source adapters:
- MDNDocsAdapter (MDN Web Docs official search + article extract)
- OWASPAdapter (OWASP CheatSheetSeries GitHub Markdown)
- MSLearnAdapter (Microsoft Learn official documentation REST API)
"""

import re
import logging
from typing import Dict, Any, Optional, Set
from urllib.parse import quote_plus
import httpx

from app.services.adapters.base import BaseAdapter, AdapterConfig

logger = logging.getLogger("career_beacon.adapters.tech")


class MDNDocsAdapter(BaseAdapter):
    config = AdapterConfig(
        name="mdn",
        display_label="MDN Web Docs",
        trust_score=0.95,
        allowed_domains={"tech"},
        min_substance_chars=180,
        prompt_directive=(
            "Source is official MDN Web Docs. Focus on exact API/protocol semantics, "
            "runtime behavior, edge cases, and security/performance implications."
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
        search_queries = [query]
        tokens = [w for w in re.findall(r"[a-zA-Z0-9\+\.#-]+", query) if len(w) > 2]
        if len(tokens) > 2:
            search_queries.append(" ".join(tokens[:2]))

        for q in search_queries:
            try:
                resp = await client.get(
                    f"https://developer.mozilla.org/api/v1/search?q={quote_plus(q)}&locale=en-US",
                    headers={"User-Agent": "CareerBeacon/1.0"},
                    timeout=8.0,
                )
                if resp.status_code != 200:
                    continue
                docs = resp.json().get("documents", [])
                for d in docs[:5]:
                    raw_url = d.get("mdn_url") or ""
                    if not raw_url:
                        continue
                    mdn_url = f"https://developer.mozilla.org{raw_url}"
                    if mdn_url in excluded:
                        continue
                    title = d.get("title") or query
                    summary = (d.get("summary") or "").strip()

                    # Fetch actual MDN document JSON for deep section text
                    raw_text = summary
                    try:
                        doc_resp = await client.get(
                            f"https://developer.mozilla.org{raw_url}/index.json",
                            headers={"User-Agent": "CareerBeacon/1.0"},
                            timeout=6.0,
                        )
                        if doc_resp.status_code == 200:
                            doc_json = doc_resp.json().get("doc", {})
                            body_sections = doc_json.get("body", [])
                            extracted_parts = [summary] if summary else []
                            for sec in body_sections[:6]:
                                val = sec.get("value") or {}
                                content_html = val.get("content") or ""
                                if content_html:
                                    clean = re.sub(r"<[^>]+>", " ", content_html)
                                    clean = re.sub(r"\s+", " ", clean).strip()
                                    if clean:
                                        extracted_parts.append(clean)
                            joined = "\n\n".join(extracted_parts)
                            if len(joined) > len(raw_text):
                                raw_text = joined[:4500]
                    except Exception:
                        pass

                    if len(raw_text) >= self.config.min_substance_chars:
                        return {
                            "title": title,
                            "source": self.config.display_label,
                            "source_adapter": self.config.name,
                            "source_url": mdn_url,
                            "raw_text": raw_text,
                            "trust_score": self.config.trust_score,
                        }
            except Exception as e:
                logger.debug(f"MDN adapter error for '{q}': {e}")
        return None


class OWASPAdapter(BaseAdapter):
    config = AdapterConfig(
        name="owasp",
        display_label="OWASP CheatSheet",
        trust_score=0.95,
        allowed_domains={"tech", "protective_service"},
        min_substance_chars=220,
        prompt_directive=(
            "Source is an official OWASP Security Cheat Sheet. Focus on concrete attack vectors, "
            "secure configuration defaults, input validation rules, and vulnerable-vs-remediated patterns."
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
        try:
            resp = await client.get(
                "https://api.github.com/repos/OWASP/CheatSheetSeries/contents/cheatsheets",
                headers={"User-Agent": "CareerBeacon/1.0"},
                timeout=8.0,
            )
            if resp.status_code != 200 or not isinstance(resp.json(), list):
                return None

            q_tokens = {w.lower() for w in re.findall(r"[a-zA-Z0-9]+", query) if len(w) > 2}
            scored_files = []
            for item in resp.json():
                fname = item.get("name", "")
                if not fname.endswith(".md"):
                    continue
                f_tokens = {w.lower() for w in re.findall(r"[a-zA-Z0-9]+", fname.replace("_", " "))}
                overlap = len(q_tokens & f_tokens)
                if overlap > 0:
                    scored_files.append((overlap, fname))

            scored_files.sort(key=lambda x: x[0], reverse=True)
            for _, fname in scored_files[:4]:
                slug = fname.replace(".md", "")
                public_url = f"https://cheatsheetseries.owasp.org/cheatsheets/{slug}.html"
                if public_url in excluded:
                    continue
                raw_url = f"https://raw.githubusercontent.com/OWASP/CheatSheetSeries/master/cheatsheets/{fname}"
                md_resp = await client.get(raw_url, timeout=8.0)
                if md_resp.status_code != 200:
                    continue
                text = re.sub(r"```[\s\S]*?```", "", md_resp.text)
                text = re.sub(r"\s+", " ", text).strip()
                if len(text) >= self.config.min_substance_chars:
                    return {
                        "title": slug.replace("_", " "),
                        "source": self.config.display_label,
                        "source_adapter": self.config.name,
                        "source_url": public_url,
                        "raw_text": text[:4500],
                        "trust_score": self.config.trust_score,
                    }
        except Exception as e:
            logger.debug(f"OWASP adapter error: {e}")
        return None


class MSLearnAdapter(BaseAdapter):
    config = AdapterConfig(
        name="mslearn",
        display_label="Microsoft Learn Docs",
        trust_score=0.92,
        allowed_domains={"tech", "engineering", "business_admin", "business_finance"},
        min_substance_chars=180,
        prompt_directive=(
            "Source is official Microsoft Learn technical documentation. Focus on architecture patterns, "
            "operational trade-offs, step-by-step configuration/querying, and best practices."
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
        words = [w for w in re.findall(r"[a-zA-Z0-9-]+", query) if len(w) > 2]
        search_queries = [query.strip()]
        if len(words) > 3:
            search_queries.append(" ".join(words[:3]))

        for search_q in search_queries:
            try:
                url = (
                    f"https://learn.microsoft.com/api/search"
                    f"?search={quote_plus(search_q)}&locale=en-us&%24top=5"
                )
                resp = await client.get(url, headers={"User-Agent": "CareerBeacon/1.0"}, timeout=8.0)
                if resp.status_code != 200:
                    continue
                results = resp.json().get("results", [])
                for item in results:
                    doc_url = item.get("url") or ""
                    if not doc_url or doc_url in excluded:
                        continue
                    title = (item.get("title") or query).strip()
                    desc = (item.get("description") or "").strip()

                    # Attempt to fetch clean body paragraphs from the Learn page
                    raw_text = desc
                    try:
                        page_resp = await client.get(doc_url, headers={"User-Agent": "CareerBeacon/1.0"}, timeout=6.0)
                        if page_resp.status_code == 200:
                            paragraphs = re.findall(r"<p[^>]*>(.*?)</p>", page_resp.text, flags=re.DOTALL)
                            cleaned = [
                                re.sub(r"<[^>]+>", "", p).strip()
                                for p in paragraphs
                            ]
                            cleaned = [re.sub(r"\s+", " ", p) for p in cleaned if len(p) > 40]
                            if cleaned:
                                raw_text = f"{desc}\n\n" + "\n\n".join(cleaned[:12])
                    except Exception:
                        pass

                    if len(raw_text) >= self.config.min_substance_chars:
                        return {
                            "title": title,
                            "source": self.config.display_label,
                            "source_adapter": self.config.name,
                            "source_url": doc_url,
                            "raw_text": raw_text[:4500],
                            "trust_score": self.config.trust_score,
                        }
            except Exception as e:
                logger.debug(f"MSLearn adapter error: {e}")
        return None
