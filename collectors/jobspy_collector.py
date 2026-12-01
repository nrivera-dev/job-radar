"""Collector wrapping python-jobspy for Indeed, LinkedIn, and Google Jobs."""

from __future__ import annotations

import math
import time

from config import JOBSPY_QUERIES
from models import JobPosting


def _clean_str(val) -> str:
    """Safely convert pandas/NaN values to clean strings."""
    if val is None:
        return ""
    if isinstance(val, float) and math.isnan(val):
        return ""
    return str(val).strip()


def collect_jobspy(
    hours_old: int = 72,
    results_per_query: int = 20,
    include_linkedin: bool = False,
    queries: list[dict] | None = None,
) -> list[JobPosting]:
    """Collect recent Colombia/remote jobs from Indeed (and optionally LinkedIn) via JobSpy."""
    try:
        from jobspy import scrape_jobs
    except ImportError:
        print("[JobSpy] python-jobspy no está instalado. Omite Indeed/LinkedIn.")
        return []

    sites = ["indeed", "linkedin"] if include_linkedin else ["indeed"]
    results: list[JobPosting] = []
    seen_urls: set[str] = set()

    for query in (queries or JOBSPY_QUERIES):
        term = query["search_term"]
        loc = query["location"]
        try:
            df = scrape_jobs(
                site_name=sites,
                search_term=term,
                location=loc,
                results_wanted=results_per_query,
                hours_old=hours_old,
                country_indeed="colombia",
                verbose=0,
            )
            if df is None or df.empty:
                continue

            for _, row in df.iterrows():
                url = _clean_str(row.get("job_url"))
                if not url or url in seen_urls:
                    continue

                site = _clean_str(row.get("site")).capitalize() or "JobSpy"
                title = _clean_str(row.get("title"))
                company = _clean_str(row.get("company")) or "Confidencial"
                location = _clean_str(row.get("location")) or loc
                is_remote = bool(row.get("is_remote")) or "remoto" in f"{title} {location}".lower()
                date_posted = _clean_str(row.get("date_posted"))

                min_amt = row.get("min_amount")
                max_amt = row.get("max_amount")
                currency = _clean_str(row.get("currency"))
                salary = ""
                if min_amt and not (isinstance(min_amt, float) and math.isnan(min_amt)):
                    if max_amt and not (isinstance(max_amt, float) and math.isnan(max_amt)):
                        salary = f"{currency} {int(min_amt):,} - {int(max_amt):,}".strip()
                    else:
                        salary = f"{currency} {int(min_amt):,}".strip()

                desc = _clean_str(row.get("description"))[:600]

                seen_urls.add(url)
                results.append(
                    JobPosting(
                        source=site,
                        title=title,
                        company=company,
                        location=location,
                        url=url,
                        salary=salary,
                        published_text=date_posted,
                        is_remote=is_remote,
                        description=desc,
                    )
                )
        except Exception as exc:
            print(f"[JobSpy] Error en '{term}': {exc}")
        time.sleep(1.0)

    return results
