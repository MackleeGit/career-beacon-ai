"""
Base contract and configuration schema for modular instructional source adapters.
"""

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Dict, Any, Optional, Set, List
import httpx


@dataclass(frozen=True)
class AdapterConfig:
    name: str
    display_label: str
    trust_score: float
    allowed_domains: Set[str] = field(default_factory=set)
    min_substance_chars: int = 180
    prompt_directive: str = ""


class BaseAdapter(ABC):
    config: AdapterConfig

    @abstractmethod
    async def fetch(
        self,
        client: httpx.AsyncClient,
        query: str,
        career_title: str = "",
        excluded_urls: Optional[Set[str]] = None,
        **kwargs: Any,
    ) -> Optional[Dict[str, Any]]:
        """
        Fetches a single high-signal instructional resource matching `query`
        and returns a normalized dict:
        {
            "title": str,
            "source": str,
            "source_adapter": str,
            "source_url": str,
            "raw_text": str,
            "trust_score": float,
            "video_id": Optional[str],
        }
        """
        raise NotImplementedError
