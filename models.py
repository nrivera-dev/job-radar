"""Data models for the multi-platform Job Radar."""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class JobPosting:
    """Normalized job posting collected from any job portal or public API."""

    source: str
    title: str
    company: str
    location: str
    url: str
    salary: str = ""
    published_text: str = ""
    is_remote: bool = False
    applicants: int | None = None
    description: str = ""
    tags: list[str] = field(default_factory=list)
    category: str = "General"
    region_group: str = "Eje y Remoto"
    score: int = 0
    match_reasons: list[str] = field(default_factory=list)
    is_new: bool = True
