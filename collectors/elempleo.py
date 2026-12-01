"""Collector for ElEmpleo.com Colombia (https://www.elempleo.com)."""

from __future__ import annotations

import time
from urllib.parse import urljoin

import requests
from bs4 import BeautifulSoup

from config import ELEMPLEO_SLUGS, REQUEST_HEADERS
from models import JobPosting

BASE_URL = "https://www.elempleo.com"


def collect_elempleo(slugs: list[str] | None = None) -> list[JobPosting]:
    """Collect recent job listings from ElEmpleo.com search pages."""
    slugs = slugs or ELEMPLEO_SLUGS
    results: list[JobPosting] = []
    seen_urls: set[str] = set()
    session = requests.Session()
    session.headers.update(REQUEST_HEADERS)

    for slug in slugs:
        url = f"{BASE_URL}/co/ofertas-empleo/{slug}"
        try:
            resp = session.get(url, timeout=15)
            if resp.status_code != 200:
                continue
            soup = BeautifulSoup(resp.text, "html.parser")
            for item in soup.select(".result-item"):
                link = item.select_one("a.text-ellipsis")
                if not link or not link.get("href"):
                    continue
                job_url = urljoin(BASE_URL, link.get("href", "").split("?")[0])
                if job_url in seen_urls:
                    continue

                title = link.get_text(" ", strip=True)
                company_el = item.select_one(".info-company-name")
                city_el = item.select_one(".info-city")
                date_el = item.select_one(".info-publish-date")
                salary_el = item.select_one(".info-salary")

                company = company_el.get_text(" ", strip=True) if company_el else "Confidencial"
                location = city_el.get_text(" ", strip=True) if city_el else "Colombia"
                published_text = date_el.get_text(" ", strip=True) if date_el else ""
                salary = salary_el.get_text(" ", strip=True) if salary_el else ""

                full_txt = f"{title} {location}".lower()
                is_remote = any(tok in full_txt for tok in ("remoto", "teletrabajo", "desde casa"))

                seen_urls.add(job_url)
                results.append(
                    JobPosting(
                        source="ElEmpleo",
                        title=title,
                        company=company,
                        location=location,
                        url=job_url,
                        salary=salary,
                        published_text=published_text,
                        is_remote=is_remote,
                    )
                )
        except Exception as exc:
            print(f"[ElEmpleo] Error en {url}: {exc}")
        time.sleep(0.35)

    return results
