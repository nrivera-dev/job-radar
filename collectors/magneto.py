"""Collector for Magneto365 Colombia (https://www.magneto365.com)."""

from __future__ import annotations

import time

import requests
from bs4 import BeautifulSoup

from config import MAGNETO_URLS, REQUEST_HEADERS
from models import JobPosting


def _extract_card(anchor) -> JobPosting | None:
    """Extract job metadata from the card container wrapping a Magneto job link."""
    href = anchor.get("href", "").split("?")[0]
    if "/co/empleos/" not in href:
        return None

    card = anchor
    for _ in range(4):
        if card.parent:
            card = card.parent
        texts = list(card.stripped_strings)
        if len(texts) >= 3:
            break

    texts = list(card.stripped_strings)
    if not texts:
        return None

    title = anchor.get_text(" ", strip=True) or texts[0]
    company = ""
    salary = ""
    location = ""
    published_text = ""

    for t in texts:
        if t == title:
            continue
        tl = t.lower()
        if "$" in t or "convenir" in tl or "salario" in tl:
            if not salary:
                salary = t.rstrip(",")
        elif "|" in t and not company:
            company = t.split("|")[0].strip()
        elif any(m in tl for m in ("hace ", "hoy", "ayer", "publicad")):
            published_text = t
        elif any(
            c in tl
            for c in (
                "bogotá",
                "medellín",
                "cali",
                "armenia",
                "pereira",
                "manizales",
                "barranquilla",
                "remoto",
                "colombia",
                "antioquia",
                "quindío",
                "risaralda",
                "caldas",
            )
        ):
            location = t if not location else f"{location} · {t}"

    if not company and len(texts) >= 2:
        company = texts[1].split("|")[0].strip()

    full_text = " ".join(texts).lower()
    is_remote = any(tok in full_text for tok in ("remoto", "teletrabajo", "desde casa"))

    return JobPosting(
        source="Magneto365",
        title=title,
        company=company or "Empresa en Magneto",
        location=location or "Colombia",
        url=href,
        salary=salary,
        published_text=published_text,
        is_remote=is_remote,
    )


def collect_magneto(urls: list[str] | None = None) -> list[JobPosting]:
    """Collect job listings from Magneto365 category pages."""
    urls = urls or MAGNETO_URLS
    results: list[JobPosting] = []
    seen_urls: set[str] = set()
    session = requests.Session()
    session.headers.update(REQUEST_HEADERS)

    for page_url in urls:
        try:
            resp = session.get(page_url, timeout=15)
            if resp.status_code != 200:
                continue
            soup = BeautifulSoup(resp.text, "html.parser")
            for a in soup.find_all("a", href=lambda h: h and "/co/empleos/" in h):
                job = _extract_card(a)
                if not job or job.url in seen_urls:
                    continue
                seen_urls.add(job.url)
                results.append(job)
        except Exception as exc:
            print(f"[Magneto365] Error en {page_url}: {exc}")
        time.sleep(0.35)

    return results
