"""Collectors for free public remote job JSON APIs and RSS feeds."""

from __future__ import annotations

import re
import time
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime

import requests

from config import GETONBOARD_QUERIES, REMOTIVE_QUERIES, REQUEST_HEADERS
from models import JobPosting

DISALLOWED_REMOTE_GEOS = (
    "usa only",
    "us only",
    "united states",
    "uk only",
    "europe only",
    "eu only",
    "canada only",
    "australia",
    "germany",
    "india",
    "emea",
    "apac",
)

ALLOWED_REMOTE_GEOS = (
    "worldwide",
    "anywhere",
    "latam",
    "latin america",
    "south america",
    "colombia",
    "americas",
    "global",
)


def _days_ago_label(ts_or_iso: int | str | None) -> str:
    """Convert Unix timestamp, RFC-2822, or ISO date string into a readable recency label."""
    if not ts_or_iso:
        return ""
    try:
        if isinstance(ts_or_iso, (int, float)):
            dt = datetime.fromtimestamp(ts_or_iso, tz=timezone.utc)
        elif "," in str(ts_or_iso):
            dt = parsedate_to_datetime(str(ts_or_iso))
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
        else:
            dt = datetime.fromisoformat(str(ts_or_iso).replace("Z", "+00:00"))
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
        delta_hours = (datetime.now(timezone.utc) - dt).total_seconds() / 3600
        if delta_hours < 24:
            return f"Hace {max(1, int(delta_hours))} horas"
        return f"Hace {int(delta_hours // 24)} días ({dt.strftime('%Y-%m-%d')})"
    except Exception:
        return str(ts_or_iso)[:16]


def _geo_allows_colombia(geo_list_or_str: list[str] | str | None) -> tuple[bool, str]:
    """Return (allowed, display_location) verifying Colombia/LATAM/Worldwide compatibility."""
    if not geo_list_or_str:
        return True, "Worldwide"
    if isinstance(geo_list_or_str, list):
        label = ", ".join(str(x) for x in geo_list_or_str if x) or "Worldwide"
    else:
        label = str(geo_list_or_str).strip() or "Worldwide"

    low = label.lower()
    if any(ok in low for ok in ALLOWED_REMOTE_GEOS):
        return True, label
    if any(bad in low for bad in DISALLOWED_REMOTE_GEOS):
        return False, label
    return False, label


def collect_getonboard(queries: list[str] | None = None) -> list[JobPosting]:
    """Fetch remote tech/ops jobs from Get on Board's public JSON API."""
    queries = queries or GETONBOARD_QUERIES
    results: list[JobPosting] = []
    seen_urls: set[str] = set()
    session = requests.Session()
    session.headers.update(REQUEST_HEADERS)

    for q in queries:
        url = f"https://www.getonbrd.com/api/v0/search/jobs?query={q}&per_page=25"
        try:
            resp = session.get(url, timeout=15)
            if resp.status_code != 200:
                continue
            payload = resp.json()
            for item in payload.get("data", []):
                attrs = item.get("attributes", {})
                if not attrs.get("remote", False):
                    continue
                links = item.get("links", {})
                job_url = links.get("public_url") or f"https://www.getonbrd.com/jobs/{item.get('id')}"
                if job_url in seen_urls:
                    continue

                company_data = attrs.get("company", {})
                company = (
                    company_data.get("data", {}).get("attributes", {}).get("name")
                    if isinstance(company_data, dict)
                    else ""
                ) or "Empresa en GetOnBoard"

                min_s = attrs.get("min_salary")
                max_s = attrs.get("max_salary")
                salary = ""
                if min_s and max_s:
                    salary = f"USD {min_s} - {max_s}/mes"
                elif min_s or max_s:
                    salary = f"USD {min_s or max_s}/mes"

                countries = attrs.get("countries") or []
                zone = attrs.get("remote_zone") or ""
                loc = ", ".join(countries) if countries else (zone or "Remote LATAM/Global")

                zone_l = f"{loc} {zone}".lower()
                if countries and not any(c in zone_l for c in ("colombia", "remote", "anywhere", "latam")):
                    if not attrs.get("remote_modality"):
                        continue

                tags_raw = attrs.get("tags", {})
                tags = []
                if isinstance(tags_raw, dict):
                    tags = [t.get("name", "") for t in tags_raw.get("data", []) if isinstance(t, dict)]

                seen_urls.add(job_url)
                results.append(
                    JobPosting(
                        source="GetOnBoard",
                        title=attrs.get("title", ""),
                        company=company,
                        location=f"Remoto ({loc})",
                        url=job_url,
                        salary=salary,
                        published_text=_days_ago_label(attrs.get("published_at")),
                        is_remote=True,
                        applicants=attrs.get("applications_count"),
                        description=f"{attrs.get('description_headline', '')} {attrs.get('functions_headline', '')}",
                        tags=tags,
                    )
                )
        except Exception as exc:
            print(f"[GetOnBoard] Error en query '{q}': {exc}")
        time.sleep(0.3)

    return results


def collect_remotive(queries: list[str] | None = None) -> list[JobPosting]:
    """Fetch remote jobs from Remotive's public JSON API."""
    queries = queries or REMOTIVE_QUERIES
    results: list[JobPosting] = []
    seen_urls: set[str] = set()
    session = requests.Session()
    session.headers.update(REQUEST_HEADERS)

    for q in queries:
        url = f"https://remotive.com/api/remote-jobs?search={q}&limit=25"
        try:
            resp = session.get(url, timeout=15)
            if resp.status_code != 200:
                continue
            for item in resp.json().get("jobs", []):
                job_url = item.get("url", "")
                if not job_url or job_url in seen_urls:
                    continue
                ok, loc_label = _geo_allows_colombia(item.get("candidate_required_location", "Worldwide"))
                if not ok:
                    continue

                seen_urls.add(job_url)
                results.append(
                    JobPosting(
                        source="Remotive",
                        title=item.get("title", ""),
                        company=item.get("company_name", ""),
                        location=f"Remoto ({loc_label})",
                        url=job_url,
                        salary=item.get("salary", ""),
                        published_text=_days_ago_label(item.get("publication_date")),
                        is_remote=True,
                        tags=item.get("tags", []) or [],
                    )
                )
        except Exception as exc:
            print(f"[Remotive] Error en query '{q}': {exc}")
        time.sleep(0.3)

    return results


def collect_jobicy() -> list[JobPosting]:
    """Fetch recent global remote jobs from Jobicy's public JSON API."""
    results: list[JobPosting] = []
    url = "https://jobicy.com/api/v2/remote-jobs?count=50"
    try:
        resp = requests.get(url, headers=REQUEST_HEADERS, timeout=15)
        if resp.status_code != 200:
            return results
        for item in resp.json().get("jobs", []):
            ok, geo_label = _geo_allows_colombia(item.get("jobGeo", "Anywhere"))
            if not ok:
                continue
            results.append(
                JobPosting(
                    source="Jobicy",
                    title=item.get("jobTitle", ""),
                    company=item.get("companyName", ""),
                    location=f"Remoto ({geo_label})",
                    url=item.get("url", ""),
                    published_text=_days_ago_label(item.get("pubDate")),
                    is_remote=True,
                    description=item.get("jobExcerpt", ""),
                )
            )
    except Exception as exc:
        print(f"[Jobicy] Error: {exc}")

    return results


def collect_himalayas(queries: list[str] | None = None) -> list[JobPosting]:
    """Fetch remote jobs from Himalayas free public JSON API."""
    queries = queries or ["data", "support", "qa", "operations", "excel", "sql"]
    results: list[JobPosting] = []
    seen_urls: set[str] = set()
    session = requests.Session()
    session.headers.update(REQUEST_HEADERS)

    for q in queries:
        url = f"https://himalayas.app/jobs/api/search?q={q}&limit=25"
        try:
            resp = session.get(url, timeout=15)
            if resp.status_code != 200:
                continue
            for item in resp.json().get("jobs", []):
                job_url = (item.get("guid") or item.get("applicationLink") or "").split("?")[0]
                if not job_url or job_url in seen_urls:
                    continue

                seniorities = [str(s).lower() for s in (item.get("seniority") or [])]
                if seniorities and all("senior" in s or "lead" in s or "exec" in s for s in seniorities):
                    continue

                ok, loc_label = _geo_allows_colombia(item.get("locationRestrictions"))
                if not ok:
                    continue

                min_s = item.get("minSalary")
                max_s = item.get("maxSalary")
                cur = item.get("currency") or "USD"
                salary = ""
                if min_s or max_s:
                    salary = f"{cur} {min_s or ''} - {max_s or ''}".strip()

                desc = re.sub(r"<[^>]+>", " ", item.get("excerpt") or item.get("description") or "")
                desc = re.sub(r"\s+", " ", desc).strip()[:600]

                seen_urls.add(job_url)
                results.append(
                    JobPosting(
                        source="Himalayas",
                        title=item.get("title", ""),
                        company=item.get("companyName", ""),
                        location=f"Remoto ({loc_label})",
                        url=job_url,
                        salary=salary,
                        published_text=_days_ago_label(item.get("pubDate")),
                        is_remote=True,
                        description=desc,
                        tags=item.get("categories") or [],
                    )
                )
        except Exception as exc:
            print(f"[Himalayas] Error en query '{q}': {exc}")
        time.sleep(0.3)

    return results


def collect_weworkremotely() -> list[JobPosting]:
    """Fetch recent remote jobs from We Work Remotely public category RSS feeds."""
    feeds = [
        "https://weworkremotely.com/categories/remote-customer-support-jobs.rss",
        "https://weworkremotely.com/categories/remote-programming-jobs.rss",
        "https://weworkremotely.com/categories/remote-management-and-finance-jobs.rss",
        "https://weworkremotely.com/categories/remote-devops-sysadmin-jobs.rss",
    ]
    results: list[JobPosting] = []
    seen_urls: set[str] = set()
    session = requests.Session()
    session.headers.update(REQUEST_HEADERS)

    for feed_url in feeds:
        try:
            resp = session.get(feed_url, timeout=15)
            if resp.status_code != 200:
                continue
            root = ET.fromstring(resp.text)
            for item in root.findall(".//item"):
                raw_title = (item.findtext("title") or "").strip()
                link = (item.findtext("link") or item.findtext("guid") or "").split("?")[0].strip()
                if not raw_title or not link or link in seen_urls:
                    continue

                if ":" in raw_title:
                    company, title = [p.strip() for p in raw_title.split(":", 1)]
                else:
                    company, title = "WeWorkRemotely", raw_title

                region = (item.findtext("region") or "Anywhere in the World").strip()
                country = (item.findtext("country") or "").strip()
                geo_check = f"{region} {country}".strip()
                ok, _ = _geo_allows_colombia(geo_check)
                if not ok:
                    continue

                desc = re.sub(r"<[^>]+>", " ", item.findtext("description") or "")
                desc = re.sub(r"\s+", " ", desc).strip()[:600]

                seen_urls.add(link)
                results.append(
                    JobPosting(
                        source="WeWorkRemotely",
                        title=title,
                        company=company,
                        location=f"Remoto ({geo_check})",
                        url=link,
                        published_text=_days_ago_label(item.findtext("pubDate")),
                        is_remote=True,
                        description=desc,
                    )
                )
        except Exception as exc:
            print(f"[WeWorkRemotely] Error en {feed_url}: {exc}")
        time.sleep(0.3)

    return results


def collect_remotefirstjobs(queries: list[str] | None = None) -> list[JobPosting]:
    """Fetch remote jobs from RemoteFirstJobs public JSON search API."""
    queries = queries or ["data", "support", "qa", "operations"]
    results: list[JobPosting] = []
    seen_urls: set[str] = set()
    session = requests.Session()
    session.headers.update(REQUEST_HEADERS)

    for q in queries:
        url = f"https://remotefirstjobs.com/api/search-jobs?q={q}"
        try:
            resp = session.get(url, timeout=15)
            if resp.status_code != 200:
                continue
            for item in resp.json().get("jobs", [])[:40]:
                job_url = (item.get("url") or "").split("?")[0]
                if not job_url or job_url in seen_urls:
                    continue
                sen = str(item.get("seniority") or "").lower()
                if any(s in sen for s in ("senior", "lead", "principal", "director")):
                    continue
                ok, loc_label = _geo_allows_colombia(item.get("locations"))
                if not ok:
                    continue

                min_s = item.get("salary_min")
                max_s = item.get("salary_max")
                salary = f"USD {min_s or ''} - {max_s or ''}".strip() if (min_s or max_s) else ""

                desc = re.sub(r"<[^>]+>", " ", item.get("description") or "")
                desc = re.sub(r"\s+", " ", desc).strip()[:600]

                seen_urls.add(job_url)
                results.append(
                    JobPosting(
                        source="RemoteFirstJobs",
                        title=item.get("title", ""),
                        company=item.get("company_name", ""),
                        location=f"Remoto ({loc_label})",
                        url=job_url,
                        salary=salary,
                        published_text=_days_ago_label(item.get("published_at")),
                        is_remote=True,
                        description=desc,
                    )
                )
        except Exception as exc:
            print(f"[RemoteFirstJobs] Error en query '{q}': {exc}")
        time.sleep(0.3)

    return results


def collect_workingnomads() -> list[JobPosting]:
    """Fetch recent global remote jobs from WorkingNomads exposed JSON feed."""
    results: list[JobPosting] = []
    url = "https://www.workingnomads.com/api/exposed_jobs/"
    try:
        resp = requests.get(url, headers=REQUEST_HEADERS, timeout=15)
        if resp.status_code != 200:
            return results
        for item in resp.json():
            job_url = (item.get("url") or "").strip()
            if not job_url:
                continue
            ok, loc_label = _geo_allows_colombia(item.get("location") or "Anywhere")
            if not ok:
                continue

            desc = re.sub(r"<[^>]+>", " ", item.get("description") or "")
            desc = re.sub(r"\s+", " ", desc).strip()[:600]
            tags_raw = item.get("tags") or ""
            tags = [t.strip() for t in str(tags_raw).split(",") if t.strip()]

            results.append(
                JobPosting(
                    source="WorkingNomads",
                    title=item.get("title", ""),
                    company=item.get("company_name", ""),
                    location=f"Remoto ({loc_label})",
                    url=job_url,
                    published_text=_days_ago_label(item.get("pub_date")),
                    is_remote=True,
                    description=desc,
                    tags=tags,
                )
            )
    except Exception as exc:
        print(f"[WorkingNomads] Error: {exc}")

    return results
