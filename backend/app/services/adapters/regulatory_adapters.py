"""
Regulatory, Safety & Legal Code Adapters:
- ECFRAdapter (Official US Electronic Code of Federal Regulations: OSHA, FAA, SEC, FDA, EPA)
- FederalRegisterAdapter (Official US Federal Register rules & policy standards)
"""

import re
import logging
from typing import Dict, Any, Optional, Set
from urllib.parse import quote_plus
import httpx

from app.services.adapters.base import BaseAdapter, AdapterConfig

logger = logging.getLogger("career_beacon.adapters.regulatory")


class ECFRAdapter(BaseAdapter):
    config = AdapterConfig(
        name="ecfr",
        display_label="US eCFR Federal Code",
        trust_score=0.95,
        allowed_domains={
            "trades_industrial", "engineering", "healthcare",
            "transportation", "business_finance", "protective_service",
            "hospitality_food",
        },
        min_substance_chars=160,
        prompt_directive=(
            "Source is official U.S. Code of Federal Regulations (eCFR). "
            "Focus strictly on specific CFR section citations, numeric compliance thresholds, "
            "safety/audit procedures, and mandatory inspection/reporting obligations."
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
            url = f"https://www.ecfr.gov/api/search/v1/results?query={quote_plus(query)}&per_page=5&page=1"
            resp = await client.get(url, headers={"User-Agent": "CareerBeacon/1.0"}, timeout=8.0)
            if resp.status_code != 200:
                return None
            results = resp.json().get("results", [])
            for item in results:
                hier = item.get("hierarchy") or {}
                title_num = hier.get("title")
                part = hier.get("part")
                section = hier.get("section")
                if not title_num:
                    continue
                if section:
                    primary_url = f"https://www.ecfr.gov/current/title-{title_num}/section-{section}"
                elif part:
                    primary_url = f"https://www.ecfr.gov/current/title-{title_num}/part-{part}"
                else:
                    primary_url = f"https://www.ecfr.gov/current/title-{title_num}"

                if primary_url in excluded:
                    continue

                headings = item.get("headings") or {}
                heading_title = (
                    headings.get("section")
                    or headings.get("part")
                    or headings.get("title")
                    or query
                )
                heading_clean = re.sub(r"<[^>]+>", "", str(heading_title)).strip()
                excerpt = re.sub(r"<[^>]+>", "", item.get("full_text_excerpt") or "").strip()
                excerpt = re.sub(r"\s+", " ", excerpt)
                raw_text = (
                    f"CFR Title {title_num} {f'Part {part} ' if part else ''}{f'Section {section}' if section else ''}: "
                    f"{heading_clean}\n\n{excerpt}"
                ).strip()
                if len(raw_text) >= self.config.min_substance_chars:
                    return {
                        "title": heading_clean,
                        "source": self.config.display_label,
                        "source_adapter": self.config.name,
                        "source_url": primary_url,
                        "raw_text": raw_text[:4500],
                        "trust_score": self.config.trust_score,
                    }
        except Exception as e:
            logger.debug(f"eCFR adapter error: {e}")
        return None


class FederalRegisterAdapter(BaseAdapter):
    config = AdapterConfig(
        name="fedreg",
        display_label="US Federal Register",
        trust_score=0.92,
        allowed_domains={
            "healthcare", "business_finance", "business_admin",
            "trades_industrial", "transportation", "protective_service", "legal",
        },
        min_substance_chars=180,
        prompt_directive=(
            "Source is an official U.S. Federal Register regulatory document. "
            "Focus on statutory compliance rules, agency enforcement standards, and operational obligations."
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
            url = (
                f"https://www.federalregister.gov/api/v1/documents.json"
                f"?conditions%5Bterm%5D={quote_plus(query)}&per_page=5"
            )
            resp = await client.get(url, headers={"User-Agent": "CareerBeacon/1.0"}, timeout=8.0)
            if resp.status_code != 200:
                return None
            results = resp.json().get("results", [])
            for doc in results:
                doc_url = doc.get("html_url") or ""
                if not doc_url or doc_url in excluded:
                    continue
                title = (doc.get("title") or query).strip()
                abstract = (doc.get("abstract") or doc.get("excerpts") or "").strip()
                abstract = re.sub(r"<[^>]+>", "", abstract)
                if len(abstract) >= self.config.min_substance_chars:
                    return {
                        "title": title,
                        "source": self.config.display_label,
                        "source_adapter": self.config.name,
                        "source_url": doc_url,
                        "raw_text": abstract[:4500],
                        "trust_score": self.config.trust_score,
                    }
        except Exception as e:
            logger.debug(f"Federal Register adapter error: {e}")
        return None
