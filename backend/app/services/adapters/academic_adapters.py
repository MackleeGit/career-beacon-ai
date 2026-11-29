"""
Academic, Scientific & Peer-Reviewed Literature Adapters:
- ClinicalScienceAdapter (Europe PMC + NCBI PubMed E-utilities fallback)
- ArxivAdapter (ArXiv Atom/XML API)
- OpenAlexAdapter (OpenAlex works API with inverted-index abstract reconstruction)
- CrossrefAdapter (CrossRef REST API for Finance, Management, Supply Chain, Legal, Engineering)
"""

import re
import logging
import xml.etree.ElementTree as ET
from typing import Dict, Any, Optional, Set, List
from urllib.parse import quote_plus
import httpx

from app.services.adapters.base import BaseAdapter, AdapterConfig

logger = logging.getLogger("career_beacon.adapters.academic")


def _reconstruct_openalex_abstract(inv_idx: Optional[Dict[str, List[int]]]) -> str:
    if not inv_idx or not isinstance(inv_idx, dict):
        return ""
    pos_words = []
    for word, positions in inv_idx.items():
        for pos in positions:
            pos_words.append((pos, word))
    pos_words.sort(key=lambda x: x[0])
    return " ".join(w for _, w in pos_words).strip()


class ClinicalScienceAdapter(BaseAdapter):
    config = AdapterConfig(
        name="clinical_science",
        display_label="PubMed / Europe PMC",
        trust_score=0.95,
        allowed_domains={"healthcare", "science"},
        min_substance_chars=220,
        prompt_directive=(
            "Source is peer-reviewed biomedical/clinical literature (PubMed/Europe PMC). "
            "Focus on clinical pathophysiology, diagnostic thresholds, medication safety, "
            "contraindications, and evidence-based patient care protocols."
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
        search_q = query.strip()

        # 1. Try Europe PMC REST API
        try:
            url = (
                f"https://www.ebi.ac.uk/europepmc/webservices/rest/search"
                f"?query={quote_plus(search_q)}&format=json&resultType=core&pageSize=5"
            )
            resp = await client.get(url, timeout=8.0)
            if resp.status_code == 200:
                results = resp.json().get("resultList", {}).get("result", [])
                for art in results:
                    pmid = art.get("pmid")
                    pmcid = art.get("pmcid")
                    art_url = (
                        f"https://europepmc.org/article/PMC/{pmcid}" if pmcid
                        else (f"https://pubmed.ncbi.nlm.nih.gov/{pmid}/" if pmid else "")
                    )
                    if not art_url or art_url in excluded:
                        continue
                    title = (art.get("title") or query).strip()
                    abstract = re.sub(r"<[^>]+>", "", art.get("abstractText") or "").strip()
                    if len(abstract) >= self.config.min_substance_chars:
                        return {
                            "title": title,
                            "source": self.config.display_label,
                            "source_adapter": self.config.name,
                            "source_url": art_url,
                            "raw_text": abstract[:4500],
                            "trust_score": self.config.trust_score,
                        }
        except Exception as e:
            logger.debug(f"Europe PMC error, falling back to NCBI E-utilities: {e}")

        # 2. Reliable NCBI PubMed E-utilities fallback
        try:
            esearch_url = (
                f"https://eutils.ncbi.nlm.nih.gov/entrez/eutils/esearch.fcgi"
                f"?db=pubmed&term={quote_plus(search_q)}&retmax=5&retmode=json"
            )
            s_resp = await client.get(esearch_url, timeout=8.0)
            if s_resp.status_code != 200:
                return None
            pmids = s_resp.json().get("esearchresult", {}).get("idlist", [])
            if not pmids:
                return None
            efetch_url = (
                f"https://eutils.ncbi.nlm.nih.gov/entrez/eutils/efetch.fcgi"
                f"?db=pubmed&id={','.join(pmids)}&retmode=xml"
            )
            f_resp = await client.get(efetch_url, timeout=8.0)
            if f_resp.status_code != 200:
                return None
            root = ET.fromstring(f_resp.text)
            for article in root.findall(".//PubmedArticle"):
                pmid_el = article.find(".//MedlineCitation/PMID")
                pmid = pmid_el.text.strip() if pmid_el is not None and pmid_el.text else ""
                art_url = f"https://pubmed.ncbi.nlm.nih.gov/{pmid}/"
                if not pmid or art_url in excluded:
                    continue
                title_el = article.find(".//ArticleTitle")
                title = "".join(title_el.itertext()).strip() if title_el is not None else query
                abs_parts = [
                    "".join(ab.itertext()).strip()
                    for ab in article.findall(".//AbstractText")
                ]
                abstract = " ".join(p for p in abs_parts if p)
                if len(abstract) >= self.config.min_substance_chars:
                    return {
                        "title": title,
                        "source": "NCBI PubMed",
                        "source_adapter": self.config.name,
                        "source_url": art_url,
                        "raw_text": abstract[:4500],
                        "trust_score": self.config.trust_score,
                    }
        except Exception as e:
            logger.debug(f"NCBI PubMed fallback error: {e}")
        return None


class ArxivAdapter(BaseAdapter):
    config = AdapterConfig(
        name="arxiv",
        display_label="ArXiv Preprint",
        trust_score=0.92,
        allowed_domains={"tech", "science", "engineering", "business_finance"},
        min_substance_chars=220,
        prompt_directive=(
            "Source is an ArXiv technical research paper. Focus on formal algorithms, "
            "mathematical/system mechanisms, architectural trade-offs, and practical implementation lessons."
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
            url = f"https://export.arxiv.org/api/query?search_query=all:{quote_plus(query)}&max_results=5"
            resp = await client.get(url, timeout=8.0)
            if resp.status_code != 200:
                return None
            root = ET.fromstring(resp.text)
            ns = {"atom": "http://www.w3.org/2005/Atom"}
            for entry in root.findall("atom:entry", ns):
                id_el = entry.find("atom:id", ns)
                art_url = id_el.text.strip() if id_el is not None and id_el.text else ""
                if not art_url or art_url in excluded:
                    continue
                title_el = entry.find("atom:title", ns)
                sum_el = entry.find("atom:summary", ns)
                title = re.sub(r"\s+", " ", title_el.text or "").strip() if title_el is not None else query
                summary = re.sub(r"\s+", " ", sum_el.text or "").strip() if sum_el is not None else ""
                if len(summary) >= self.config.min_substance_chars:
                    return {
                        "title": title,
                        "source": self.config.display_label,
                        "source_adapter": self.config.name,
                        "source_url": art_url,
                        "raw_text": summary[:4500],
                        "trust_score": self.config.trust_score,
                    }
        except Exception as e:
            logger.debug(f"ArXiv adapter error: {e}")
        return None


class OpenAlexAdapter(BaseAdapter):
    config = AdapterConfig(
        name="openalex",
        display_label="OpenAlex Literature",
        trust_score=0.90,
        allowed_domains={
            "tech", "engineering", "healthcare", "science",
            "business_finance", "business_admin", "trades_industrial",
            "transportation", "protective_service",
        },
        min_substance_chars=350,
        prompt_directive=(
            "Source is peer-reviewed scholarly literature indexed in OpenAlex. "
            "Distill the core empirical findings, analytical frameworks, and applied workplace practices."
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
                url = f"https://api.openalex.org/works?search={quote_plus(search_q)}&per-page=6&sort=cited_by_count:desc"
                resp = await client.get(url, headers={"User-Agent": "CareerBeacon/1.0"}, timeout=8.0)
                if resp.status_code != 200:
                    continue
                for w in resp.json().get("results", []):
                    work_url = w.get("doi") or w.get("id") or ""
                    if not work_url or work_url in excluded:
                        continue
                    title = (w.get("title") or query).strip()
                    abstract = _reconstruct_openalex_abstract(w.get("abstract_inverted_index"))
                    if len(abstract) >= self.config.min_substance_chars:
                        return {
                            "title": title,
                            "source": self.config.display_label,
                            "source_adapter": self.config.name,
                            "source_url": work_url,
                            "raw_text": abstract[:4500],
                            "trust_score": self.config.trust_score,
                        }
            except Exception as e:
                logger.debug(f"OpenAlex adapter error: {e}")
        return None


class CrossrefAdapter(BaseAdapter):
    config = AdapterConfig(
        name="crossref",
        display_label="CrossRef Academic Journals",
        trust_score=0.90,
        allowed_domains={
            "business_finance", "business_admin", "engineering",
            "science", "healthcare", "tech", "legal",
        },
        min_substance_chars=350,
        prompt_directive=(
            "Source is a peer-reviewed journal article from CrossRef. "
            "Extract the analytical methodology, quantitative/operational frameworks, and practical applications."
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
                    f"https://api.crossref.org/works"
                    f"?query={quote_plus(search_q)}&filter=has-abstract:true&rows=6"
                )
                resp = await client.get(url, headers={"User-Agent": "CareerBeacon/1.0"}, timeout=8.0)
                if resp.status_code != 200:
                    continue
                items = resp.json().get("message", {}).get("items", [])
                for item in items:
                    doi_url = item.get("URL") or (f"https://doi.org/{item['DOI']}" if item.get("DOI") else "")
                    if not doi_url or doi_url in excluded:
                        continue
                    titles = item.get("title") or []
                    title = titles[0].strip() if titles else query
                    abstract = re.sub(r"<[^>]+>", "", item.get("abstract") or "").strip()
                    abstract = re.sub(r"\s+", " ", abstract)
                    if len(abstract) >= self.config.min_substance_chars:
                        return {
                            "title": title,
                            "source": self.config.display_label,
                            "source_adapter": self.config.name,
                            "source_url": doi_url,
                            "raw_text": abstract[:4500],
                            "trust_score": self.config.trust_score,
                        }
            except Exception as e:
                logger.debug(f"CrossRef adapter error: {e}")
        return None
