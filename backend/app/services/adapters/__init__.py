"""
Modular Instructional Source Adapter Registry.
"""

from typing import Dict, Optional
from app.services.adapters.base import BaseAdapter, AdapterConfig
from app.services.adapters.tech_adapters import MDNDocsAdapter, OWASPAdapter, MSLearnAdapter
from app.services.adapters.academic_adapters import (
    ClinicalScienceAdapter,
    ArxivAdapter,
    OpenAlexAdapter,
    CrossrefAdapter,
)
from app.services.adapters.regulatory_adapters import ECFRAdapter, FederalRegisterAdapter
from app.services.adapters.media_adapters import YouTubeLectureAdapter
from app.services.adapters.reference_adapters import OpenTextbookAdapter, WikipediaReferenceAdapter

_ADAPTER_INSTANCES = [
    YouTubeLectureAdapter(),
    MDNDocsAdapter(),
    OWASPAdapter(),
    MSLearnAdapter(),
    ClinicalScienceAdapter(),
    ArxivAdapter(),
    OpenAlexAdapter(),
    CrossrefAdapter(),
    ECFRAdapter(),
    FederalRegisterAdapter(),
    OpenTextbookAdapter(),
    WikipediaReferenceAdapter(),
]

ADAPTER_REGISTRY: Dict[str, BaseAdapter] = {a.config.name: a for a in _ADAPTER_INSTANCES}


def get_adapter(name: str) -> Optional[BaseAdapter]:
    return ADAPTER_REGISTRY.get(name)


__all__ = [
    "BaseAdapter",
    "AdapterConfig",
    "ADAPTER_REGISTRY",
    "get_adapter",
    "YouTubeLectureAdapter",
    "MDNDocsAdapter",
    "OWASPAdapter",
    "MSLearnAdapter",
    "ClinicalScienceAdapter",
    "ArxivAdapter",
    "OpenAlexAdapter",
    "CrossrefAdapter",
    "ECFRAdapter",
    "FederalRegisterAdapter",
    "OpenTextbookAdapter",
    "WikipediaReferenceAdapter",
]
