"""Collector for Computrabajo Colombia (https://co.computrabajo.com)."""

from __future__ import annotations

import re
import time
from urllib.parse import urljoin

import requests
from bs4 import BeautifulSoup

from config import (
    COMPUTRABAJO_CATEGORY_URLS,
    COMPUTRABAJO_LOCAL_EXTRA_SLUGS,
    COMPUTRABAJO_LOCATIONS,
    COMPUTRABAJO_SLUGS,
    REQUEST_HEADERS,
)
from models import JobPosting

BASE_URL = "https://co.computrabajo.com"


def _parse_offer_card(article, force_remote: bool = False) -> JobPosting | None:
    """Parse a single Computrabajo `article.box_offer` element."""
    link = article.select_one("h2 a.js-o-link")
    if not link or not link.get("href"):
        return None

    title = link.get_text(" ", strip=True)
    raw_href = link.get("href", "").split("#")[0]
    url = urljoin(BASE_URL, raw_href)

    company = "Confidencial"
    company_p = article.select_one("p.dFlex")
    if company_p:
        raw_comp = company_p.get_text(" ", strip=True)
        # Strip leading rating like "4,6 "
        company = re.sub(r"^\d+[.,]\d+\s*", "", raw_comp).strip() or company

    location = ""
    loc_p = article.select_one("p.fs16.fc_base.mt5:not(.dFlex)")
    if loc_p:
        location = loc_p.get_text(" ", strip=True)

    salary = ""
    badge_texts: list[str] = []
    for sp in article.select("div.fs13 span.dIB, span.dIB.mr10"):
        txt = sp.get_text(" ", strip=True)
        badge_texts.append(txt.lower())
        if ("$" in txt or "convenir" in txt.lower()) and not salary:
            salary = txt

    published_text = ""
    date_el = article.select_one("p.fs13.fc_aux")
    if date_el:
        published_text = " ".join(date_el.get_text(" ", strip=True).split())

    badge_blob = " ".join(badge_texts)
    title_loc_blob = f"{title} {location}".lower()
    is_remote = (
        force_remote
        or any(tok in badge_blob for tok in ("remoto", "teletrabajo"))
        or any(tok in title_loc_blob for tok in ("100% remoto", "remoto", "teletrabajo", "desde casa", "work at home"))
    )
    if "híbrido" in title_loc_blob and "remoto" not in title_loc_blob:
        is_remote = False

    if force_remote and location and "remoto" not in location.lower():
        location = f"Remoto ({location})"

    return JobPosting(
        source="Computrabajo",
        title=title,
        company=company,
        location=location or ("Remoto" if force_remote else "Colombia"),
        url=url,
        salary=salary,
        published_text=published_text,
        is_remote=is_remote,
        description=" | ".join(dict.fromkeys(badge_texts)) if badge_texts else "",
    )


def collect_computrabajo(
    slugs: list[str] | None = None,
    locations: list[str] | None = None,
    category_urls: list[str] | None = None,
    include_slug_matrix: bool = True,
) -> list[JobPosting]:
    """Fetch recent Computrabajo Colombia listings sorted by publication date."""
    slugs = slugs or COMPUTRABAJO_SLUGS
    locations = locations or COMPUTRABAJO_LOCATIONS
    cat_urls = category_urls if category_urls is not None else COMPUTRABAJO_CATEGORY_URLS

    target_urls: list[tuple[str, bool]] = []
    if include_slug_matrix:
        for loc in locations:
            is_rem_loc = loc == "en-remoto"
            is_eje_loc = loc in ("en-quindio", "en-risaralda", "en-caldas")
            loc_slugs = list(slugs) + (COMPUTRABAJO_LOCAL_EXTRA_SLUGS if is_eje_loc else [])
            for slug in loc_slugs:
                target_urls.append((urljoin(BASE_URL, f"/trabajo-de-{slug}-{loc}?by=publicationtime"), is_rem_loc))
                if is_rem_loc or is_eje_loc:
                    target_urls.append((urljoin(BASE_URL, f"/trabajo-de-{slug}-{loc}?by=publicationtime&p=2"), is_rem_loc))
    for cat_url in cat_urls:
        target_urls.append((cat_url, "en-remoto" in cat_url))
        target_urls.append((f"{cat_url}&p=2", "en-remoto" in cat_url))

    results: list[JobPosting] = []
    seen_urls: set[str] = set()
    session = requests.Session()
    session.headers.update(REQUEST_HEADERS)

    for url, force_remote in target_urls:
        try:
            resp = session.get(url, timeout=15)
            if resp.status_code != 200:
                continue
            soup = BeautifulSoup(resp.text, "html.parser")
            for article in soup.select("article.box_offer"):
                job = _parse_offer_card(article, force_remote=force_remote)
                if not job or job.url in seen_urls:
                    continue
                seen_urls.add(job.url)
                results.append(job)
        except Exception as exc:
            print(f"[Computrabajo] Error en {url}: {exc}")
        time.sleep(0.3)

    return results
