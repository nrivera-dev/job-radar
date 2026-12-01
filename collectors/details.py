"""Concurrent full-description & experience metadata enricher with SQLite caching."""

from __future__ import annotations

import re
import sqlite3
from concurrent.futures import ThreadPoolExecutor

import requests
from bs4 import BeautifulSoup

from config import DATA_DIR, DB_PATH, REQUEST_HEADERS
from models import JobPosting

META_YEARS_RE = re.compile(r"^(\d+|menos de \d+)\s*a[ñn]os?\s+de\s+experiencia$", re.I)


def _init_cache_table(db_path=DB_PATH) -> sqlite3.Connection:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(db_path)
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS detail_cache (
            url TEXT PRIMARY KEY,
            status TEXT NOT NULL,
            meta_exp TEXT,
            body_text TEXT,
            fetched_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
        """
    )
    conn.commit()
    return conn


def _fetch_one(job: JobPosting) -> tuple[str, str, str, str]:
    """Fetch real offer description and Computrabajo/ElEmpleo requirements block."""
    url = job.url.split("#")[0].strip()
    try:
        resp = requests.get(url, headers=REQUEST_HEADERS, timeout=9)
        if resp.status_code != 200:
            return url, "EXPIRED", "", ""

        soup = BeautifulSoup(resp.text, "html.parser")

        if job.source == "Computrabajo":
            box = soup.select_one("div.mb40.pb40.bb1")
            if not box:
                return url, "EXPIRED", "", ""
            meta_exp = ""
            for li in box.select("li"):
                lit = " ".join(li.get_text(" ", strip=True).split())
                if META_YEARS_RE.match(lit):
                    meta_exp = lit
                    break
                if lit.lower() == "años de experiencia":
                    meta_exp = "0 años (meta)"
                    break
            body_text = " ".join(box.get_text(" ", strip=True).split())
            return url, "OK", meta_exp, body_text[:2500]

        if job.source == "ElEmpleo":
            blocks = soup.select(".description-block, .ee-offer-description")
            if not blocks:
                return url, "OK", "", ""
            body_text = " ".join(" ".join(b.get_text(" ", strip=True).split()) for b in blocks)
            return url, "OK", "", body_text[:2500]

        if job.source == "Capgemini":
            desc = soup.select_one("span.jobdescription, div.jobdescription, div.job")
            if desc:
                body_text = " ".join(desc.get_text(" ", strip=True).split())
                return url, "OK", "", body_text[:2500]
            return url, "OK", "", ""

    except Exception:
        return url, "ERROR", "", ""

    return url, "OK", "", ""


def enrich_candidate_details(jobs: list[JobPosting], max_workers: int = 14) -> list[JobPosting]:
    """Fetch & cache full job details for Computrabajo, ElEmpleo, and Capgemini candidates."""
    conn = _init_cache_table()
    cached: dict[str, tuple[str, str, str]] = {
        row[0]: (row[1], row[2] or "", row[3] or "")
        for row in conn.execute("SELECT url, status, meta_exp, body_text FROM detail_cache")
    }

    to_fetch: list[JobPosting] = []
    seen_urls: set[str] = set()
    for job in jobs:
        if job.source not in ("Computrabajo", "ElEmpleo", "Capgemini"):
            continue
        clean_url = job.url.split("#")[0].strip()
        if clean_url in cached or clean_url in seen_urls:
            continue
        seen_urls.add(clean_url)
        to_fetch.append(job)

    if to_fetch:
        print(f"-> Verificando detalles y experiencia real en {len(to_fetch)} ofertas nuevas...", flush=True)
        with ThreadPoolExecutor(max_workers=max_workers) as pool:
            for url, status, meta_exp, body_text in pool.map(_fetch_one, to_fetch):
                if status in ("OK", "EXPIRED"):
                    cached[url] = (status, meta_exp, body_text)
                    conn.execute(
                        "INSERT OR REPLACE INTO detail_cache (url, status, meta_exp, body_text) VALUES (?, ?, ?, ?)",
                        (url, status, meta_exp, body_text),
                    )
        conn.commit()
    conn.close()

    enriched: list[JobPosting] = []
    for job in jobs:
        clean_url = job.url.split("#")[0].strip()
        info = cached.get(clean_url)
        if info:
            status, meta_exp, body_text = info
            if status == "EXPIRED":
                continue
            prefix = f"[META_EXP: {meta_exp}] " if meta_exp else ""
            if body_text:
                job.description = f"{prefix}{job.description} {body_text}".strip()[:3000]
            elif prefix:
                job.description = f"{prefix}{job.description}".strip()
        enriched.append(job)

    return enriched
