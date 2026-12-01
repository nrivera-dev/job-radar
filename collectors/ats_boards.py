"""Concurrent API-first collector for Greenhouse, Lever, Ashby, and SmartRecruiters."""

from __future__ import annotations

import json
import re
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from pathlib import Path

import requests

from config import REQUEST_HEADERS
from models import JobPosting

# Curated high-signal boards (LATAM/Colombia employers + Remote-friendly Data/SaaS/Tech)
PRIORITY_SLUGS = {
    "addi",
    "nubank",
    "clara",
    "simetrik",
    "vtex",
    "ebanx",
    "despegar",
    "gympass",
    "stone",
    "quintoandar",
    "tryjeeves",
    "skydropx",
    "aleph",
    "emilabs",
    "gitlab",
    "airbyte",
    "apify",
    "zapier",
    "n8n",
    "posthog",
    "supabase",
    "amplitude",
    "mixpanel",
    "fivetran",
    "clickup",
    "miro",
    "notion",
    "canva",
    "duolingo",
    "coursera",
    "replit",
    "vercel",
    "discord",
    "wise",
    "datadog",
    "mongodb",
    "grafana",
    "grafanalabs",
    "sentry",
    "linear",
    "webflow",
    "retell-ai",
    "firecrawl",
    "deeldemo",
    "remote",
    "deel",
    "superside",
    "humaans",
    "canonical",
    "checkr",
    "snyk",
    "drata",
    "ashby",
    "airtable",
    "dropbox",
    "asana",
    "elastic",
    "cloudflare",
    "stripe",
    "twilio",
    "pagerduty",
    "launchdarkly",
    "algolia",
    "smartrecruiters",
    "nielseniq",
    "NielsenIQ",
    "sutherland",
    "experian",
    "endava",
}

EXTRA_BOARDS = [
    {"ats": "ashby", "slug": "deel", "companyName": "Deel"},
    {"ats": "greenhouse", "slug": "remotecom", "companyName": "Remote"},
    {"ats": "greenhouse", "slug": "canonical", "companyName": "Canonical"},
    {"ats": "greenhouse", "slug": "wizeline", "companyName": "Wizeline"},
    {"ats": "greenhouse", "slug": "bold", "companyName": "Bold.co"},
    {"ats": "greenhouse", "slug": "turing", "companyName": "Turing"},
    {"ats": "lever", "slug": "kavak", "companyName": "Kavak"},
    {"ats": "lever", "slug": "bairesdev", "companyName": "BairesDev"},
    {"ats": "greenhouse", "slug": "rappi", "companyName": "Rappi"},
    {"ats": "greenhouse", "slug": "platzi", "companyName": "Platzi"},
    {"ats": "ashby", "slug": "truora", "companyName": "Truora"},
    {"ats": "ashby", "slug": "nubank", "companyName": "Nubank"},
    {"ats": "ashby", "slug": "addi", "companyName": "Addi"},
    {"ats": "ashby", "slug": "simetrik", "companyName": "Simetrik"},
    {"ats": "smartrecruiters", "slug": "Sutherland", "companyName": "Sutherland Colombia"},
    {"ats": "smartrecruiters", "slug": "Experian", "companyName": "Experian Colombia"},
    {"ats": "smartrecruiters", "slug": "Endava", "companyName": "Endava Colombia"},
]

DISALLOWED_REGION_PATTERNS = (
    r"\bunited states\b",
    r"\bu\.s\.\b",
    r"\bus only\b",
    r"\busa only\b",
    r"remote\s*-\s*us\b",
    r"remote\s*-\s*usa\b",
    r"remote\s*-\s*canada\b",
    r"remote\s*-\s*uk\b",
    r"remote\s*-\s*united kingdom\b",
    r"remote\s*-\s*germany\b",
    r"remote\s*-\s*ireland\b",
    r"remote\s*-\s*france\b",
    r"remote\s*-\s*spain\b",
    r"remote\s*-\s*mexico\b",
    r"remote\s*-\s*brazil\b",
    r"remote\s*-\s*australia\b",
    r"remote\s*-\s*japan\b",
    r"remote\s*-\s*india\b",
    r"\bcanada\b",
    r"\bunited kingdom\b",
    r"\bgermany\b",
    r"\bireland\b",
    r"\baustralia\b",
    r"\bemea\b",
    r"\bapac\b",
    r"\bindia\b",
    r"\blondon\b",
    r"\bberlin\b",
    r"\bparis\b",
    r"\btokyo\b",
    r"\bsan francisco\b",
    r"\bnew york\b",
    r"\bfoster city\b",
    r"\baustin\b",
    r"\bseattle\b",
    r"\bboston\b",
    r"\bmexico\b",
    r"\bméxico\b",
    r"\bbrazil\b",
    r"\bsingapore\b",
    r"\bsydney\b",
)

ALLOWED_ATS_REGION_MARKERS = (
    "colombia",
    "bogotá",
    "bogota",
    "medellín",
    "medellin",
    "cali",
    "armenia",
    "pereira",
    "latam",
    "latin america",
    "south america",
    "americas",
    "anywhere",
    "worldwide",
    "global",
    "remote - latam",
    "remote (latam",
)


def _load_boards(scan_all: bool = False) -> list[dict]:
    """Load boards from sibling ats-jobs-scraper directory if present, plus extra LATAM boards."""
    boards_file = (
        Path(__file__).resolve().parents[2]
        / "ats-jobs-scraper"
        / "src"
        / "data"
        / "boards.json"
    )
    boards: list[dict] = []
    if boards_file.exists():
        try:
            boards = json.loads(boards_file.read_text(encoding="utf-8"))
        except Exception:
            boards = []

    seen = {(b.get("ats"), b.get("slug")) for b in boards}
    for eb in EXTRA_BOARDS:
        if (eb["ats"], eb["slug"]) not in seen:
            boards.append(eb)
            seen.add((eb["ats"], eb["slug"]))

    if scan_all:
        return boards

    # Curated subset: priority slugs + any LATAM/Colombia tagged boards
    selected = []
    for b in boards:
        slug_l = (b.get("slug") or "").lower()
        ind_l = (b.get("industry") or "").lower()
        if slug_l in {s.lower() for s in PRIORITY_SLUGS} or any(
            m in ind_l for m in ("latam", "colombia")
        ):
            selected.append(b)
    return selected


def _is_colombia_compatible_ats(location: str, is_remote: bool, title: str, desc: str) -> bool:
    """Keep roles explicitly open to Colombia, LATAM, or truly global/worldwide remote."""
    loc_l = f"{location} {title}".lower()
    # Explicitly reject non-Colombia/non-LATAM country locations FIRST
    if any(re.search(pat, loc_l) for pat in DISALLOWED_REGION_PATTERNS):
        if not any(m in loc_l for m in ("colombia", "latam", "latin america")):
            return False

    if any(
        m in loc_l
        for m in (
            "colombia",
            "bogotá",
            "bogota",
            "medellín",
            "medellin",
            "armenia",
            "pereira",
            "latam",
            "latin america",
            "south america",
            "anywhere",
            "worldwide",
        )
    ):
        return True

    # Generic "Remote" / "Global": check description for Colombia/LATAM and reject US-only
    desc_head = desc[:900].lower()
    if any(re.search(pat, desc_head) for pat in (r"\bus only\b", r"\bunited states only\b", r"\bmust be authorized to work in the u\.?s", r"\bon-?site in\b")):
        return False
    if any(m in desc_head for m in ("colombia", "latam", "latin america", "anywhere in the world")):
        return True
    return False


def _recency_label(iso_or_ms: str | int | None) -> str:
    if not iso_or_ms:
        return ""
    try:
        if isinstance(iso_or_ms, (int, float)):
            dt = datetime.fromtimestamp(iso_or_ms / 1000.0, tz=timezone.utc)
        else:
            dt = datetime.fromisoformat(str(iso_or_ms).replace("Z", "+00:00"))
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
        hours = (datetime.now(timezone.utc) - dt).total_seconds() / 3600
        if hours < 24:
            return f"Hace {max(1, int(hours))} horas"
        return f"Hace {int(hours // 24)} días ({dt.strftime('%Y-%m-%d')})"
    except Exception:
        return str(iso_or_ms)[:10]


def _strip_html(text: str | None) -> str:
    if not text:
        return ""
    clean = re.sub(r"<[^>]+>", " ", text)
    return re.sub(r"\s+", " ", clean).strip()


def _fetch_single_board(board: dict) -> list[JobPosting]:
    ats = board.get("ats", "")
    slug = board.get("slug", "")
    company = board.get("companyName") or slug.capitalize()
    jobs: list[JobPosting] = []

    try:
        if ats == "greenhouse":
            url = f"https://boards-api.greenhouse.io/v1/boards/{slug}/jobs?content=true"
            r = requests.get(url, headers=REQUEST_HEADERS, timeout=10)
            if r.status_code != 200:
                return jobs
            for raw in r.json().get("jobs", []):
                title = (raw.get("title") or "").strip()
                loc = ((raw.get("location") or {}).get("name") or "").strip()
                desc = _strip_html(raw.get("content"))
                is_rem = "remote" in f"{loc} {title}".lower() or "remoto" in f"{loc} {title}".lower()
                if not _is_colombia_compatible_ats(loc, is_rem, title, desc):
                    continue
                jobs.append(
                    JobPosting(
                        source="Greenhouse",
                        title=title,
                        company=raw.get("company_name") or company,
                        location=loc or "Remote",
                        url=raw.get("absolute_url") or f"https://boards.greenhouse.io/{slug}/jobs/{raw.get('id')}",
                        published_text=_recency_label(raw.get("first_published") or raw.get("updated_at")),
                        is_remote=is_rem,
                        description=desc[:800],
                    )
                )

        elif ats == "lever":
            url = f"https://api.lever.co/v0/postings/{slug}?mode=json"
            r = requests.get(url, headers=REQUEST_HEADERS, timeout=10)
            if r.status_code != 200 or not isinstance(r.json(), list):
                return jobs
            for raw in r.json():
                title = (raw.get("text") or "").strip()
                cats = raw.get("categories") or {}
                loc = (cats.get("location") or "").strip()
                wp = (raw.get("workplaceType") or "").lower()
                desc = (raw.get("descriptionPlain") or _strip_html(raw.get("description"))).strip()
                is_rem = wp == "remote" or "remote" in f"{loc} {title}".lower()
                if not _is_colombia_compatible_ats(loc, is_rem, title, desc):
                    continue
                sr = raw.get("salaryRange") or {}
                sal = ""
                if sr.get("min") or sr.get("max"):
                    cur = sr.get("currency") or "USD"
                    sal = f"{cur} {sr.get('min') or ''} - {sr.get('max') or ''}".strip()
                jobs.append(
                    JobPosting(
                        source="Lever",
                        title=title,
                        company=company,
                        location=loc or ("Remote" if is_rem else "LATAM"),
                        url=raw.get("hostedUrl") or f"https://jobs.lever.co/{slug}/{raw.get('id')}",
                        salary=sal,
                        published_text=_recency_label(raw.get("createdAt")),
                        is_remote=is_rem,
                        description=desc[:800],
                    )
                )

        elif ats == "ashby":
            url = f"https://api.ashbyhq.com/posting-api/job-board/{slug}?includeCompensation=true"
            r = requests.get(url, headers=REQUEST_HEADERS, timeout=10)
            if r.status_code != 200:
                return jobs
            for raw in r.json().get("jobs", []):
                if raw.get("isListed") is False:
                    continue
                title = (raw.get("title") or "").strip()
                loc = (raw.get("location") or "").strip()
                desc = (raw.get("descriptionPlain") or _strip_html(raw.get("descriptionHtml"))).strip()
                is_rem = bool(raw.get("isRemote")) or "remote" in f"{loc} {title}".lower()
                if not _is_colombia_compatible_ats(loc, is_rem, title, desc):
                    continue
                comp = raw.get("compensation") or {}
                sal = comp.get("scrapeableCompensationSalarySummary") or comp.get("compensationTierSummary") or ""
                jobs.append(
                    JobPosting(
                        source="Ashby",
                        title=title,
                        company=company,
                        location=loc or ("Remote" if is_rem else "LATAM"),
                        url=raw.get("jobUrl") or f"https://jobs.ashbyhq.com/{slug}/{raw.get('id')}",
                        salary=sal,
                        published_text=_recency_label(raw.get("publishedAt")),
                        is_remote=is_rem,
                        description=desc[:800],
                    )
                )

        elif ats == "smartrecruiters":
            url = f"https://api.smartrecruiters.com/v1/companies/{slug}/postings?limit=100"
            r = requests.get(url, headers=REQUEST_HEADERS, timeout=10)
            if r.status_code != 200:
                return jobs
            for raw in r.json().get("content", []):
                title = (raw.get("name") or "").strip()
                loc_obj = raw.get("location") or {}
                loc = ", ".join(p for p in [loc_obj.get("city"), loc_obj.get("country")] if p)
                is_rem = bool(loc_obj.get("remote")) or "remote" in f"{loc} {title}".lower()
                if not _is_colombia_compatible_ats(loc, is_rem, title, ""):
                    continue
                jobs.append(
                    JobPosting(
                        source="SmartRecruiters",
                        title=title,
                        company=company,
                        location=loc or "Colombia",
                        url=f"https://jobs.smartrecruiters.com/{slug}/{raw.get('id')}",
                        published_text=_recency_label(raw.get("releasedDate")),
                        is_remote=is_rem,
                    )
                )
    except Exception:
        return jobs

    return jobs


def collect_ats_boards(scan_all: bool = True, max_workers: int = 24) -> list[JobPosting]:
    """Fetch Colombia/LATAM/Remote jobs concurrently from Greenhouse, Lever, Ashby & SmartRecruiters."""
    boards = _load_boards(scan_all=scan_all)
    if not boards:
        return []

    results: list[JobPosting] = []
    with ThreadPoolExecutor(max_workers=max_workers) as pool:
        futures = [pool.submit(_fetch_single_board, b) for b in boards]
        for fut in as_completed(futures):
            try:
                results.extend(fut.result())
            except Exception:
                continue
    return results
