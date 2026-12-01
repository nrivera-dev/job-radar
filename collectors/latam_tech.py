"""Collectors for Colombia/LATAM tech-focused job boards: TicJob, Hireline, and Torre."""

from __future__ import annotations

import time
from urllib.parse import urljoin

import requests
from bs4 import BeautifulSoup

from config import REQUEST_HEADERS
from models import JobPosting


def collect_ticjob() -> list[JobPosting]:
    """Collect Colombian IT & Data jobs from TicJob.co search pages."""
    urls = [
        "https://www.ticjob.co/esp/busqueda-empleo?page=1",
        "https://www.ticjob.co/esp/busqueda-empleo?page=2",
        "https://www.ticjob.co/esp/busqueda-empleo?keyword=sin+experiencia",
        "https://www.ticjob.co/esp/busqueda-empleo?keyword=bootcamp",
        "https://www.ticjob.co/esp/busqueda-empleo?keyword=trainee",
        "https://www.ticjob.co/esp/busqueda-empleo?keyword=semillero",
        "https://www.ticjob.co/esp/busqueda-empleo?keyword=junior",
        "https://www.ticjob.co/esp/busqueda-empleo?keyword=auxiliar",
        "https://www.ticjob.co/esp/busqueda-empleo?keyword=soporte",
        "https://www.ticjob.co/esp/busqueda-empleo?keyword=infraestructura",
        "https://www.ticjob.co/esp/busqueda-empleo?keyword=redes",
        "https://www.ticjob.co/esp/busqueda-empleo?keyword=cloud",
        "https://www.ticjob.co/esp/busqueda-empleo?keyword=qa",
        "https://www.ticjob.co/esp/busqueda-empleo?keyword=desarrollador",
        "https://www.ticjob.co/esp/busqueda-empleo?keyword=datos",
    ]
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
            for card in soup.select(".job-card-wrapper"):
                link = card.find("a", href=lambda h: h and "/job/" in h)
                if not link:
                    continue
                job_url = link.get("href", "").split("?")[0].strip()
                if not job_url or job_url in seen_urls:
                    continue

                texts = list(card.stripped_strings)
                if not texts:
                    continue

                title = texts[0]
                company = texts[1] if len(texts) > 1 else "Empresa en TicJob"
                published_text = texts[2] if len(texts) > 2 else ""
                location = texts[3] if len(texts) > 3 else "Colombia"
                desc = " ".join(texts[4:])[:700]

                blob = f"{title} {location} {desc}".lower()
                is_remote = any(
                    tok in blob
                    for tok in ("remoto", "teletrabajo", "100% remoto", "desde casa", "hibrido", "híbrido")
                )
                if is_remote and "remoto" not in location.lower():
                    location = f"Remoto / {location}"

                seen_urls.add(job_url)
                results.append(
                    JobPosting(
                        source="TicJob",
                        title=title,
                        company=company,
                        location=location,
                        url=job_url,
                        published_text=published_text,
                        is_remote=is_remote,
                        description=desc,
                    )
                )
        except Exception as exc:
            print(f"[TicJob] Error en {page_url}: {exc}")
        time.sleep(0.35)

    return results


def collect_hireline() -> list[JobPosting]:
    """Collect Colombia and remote LATAM tech jobs from Hireline.io."""
    urls = [
        "https://hireline.io/remoto/empleos",
        "https://hireline.io/remoto/empleos?page=2",
        "https://hireline.io/co/empleos",
        "https://hireline.io/co/empleos?page=2",
    ]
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
            for a in soup.find_all(
                "a",
                href=lambda h: h and "/empleos/" in h and any(c.isdigit() for c in h.rstrip("/").split("/")[-1]),
            ):
                job_url = urljoin("https://hireline.io", a.get("href", "").strip().split("?")[0])
                if job_url in seen_urls:
                    continue

                texts = list(a.stripped_strings)
                if len(texts) < 2:
                    continue

                published_text = ""
                raw_title = ""
                salary = ""
                location = ""
                desc_parts: list[str] = []

                for t in texts:
                    tl = t.lower()
                    if tl.startswith(("hace ", "hoy", "ayer")):
                        published_text = t
                    elif not raw_title:
                        raw_title = t
                    elif "$" in t or "usd" in tl or "cop" in tl or "sueldo" in tl:
                        salary = "" if "oculto" in tl else t
                    elif any(k in tl for k in ("remoto", "colombia", "bogotá", "medellín", "cali", "armenia", "pereira", "latam")):
                        location = t
                    elif "empleado de" not in tl and "medio tiempo" not in tl:
                        desc_parts.append(t)

                if " en " in raw_title:
                    title, company = [p.strip() for p in raw_title.rsplit(" en ", 1)]
                else:
                    title, company = raw_title, "Empresa en Hireline"

                is_rem = "remoto" in f"{page_url} {location} {title}".lower()
                seen_urls.add(job_url)
                results.append(
                    JobPosting(
                        source="Hireline",
                        title=title,
                        company=company,
                        location=location or ("Remoto" if is_rem else "Colombia"),
                        url=job_url,
                        salary=salary,
                        published_text=published_text,
                        is_remote=is_rem,
                        description=" ".join(desc_parts)[:600],
                    )
                )
        except Exception as exc:
            print(f"[Hireline] Error en {page_url}: {exc}")
        time.sleep(0.35)

    return results


def collect_torre_subtorres() -> list[JobPosting]:
    """Collect public LATAM remote IT and startup listings from Torre public subtorres (no login)."""
    urls = [
        "https://torre.ai/sub/remote-latam-information-technology/jobs",
        "https://torre.ai/sub/remote-latam-information-technology/jobs/2",
        "https://torre.ai/sub/remote-latam-tech-startups/jobs",
    ]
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
            for a in soup.find_all("a", href=lambda h: h and "/post/" in h and "/onboarding" not in h):
                job_url = a.get("href", "").split("?")[0].strip()
                if not job_url or job_url in seen_urls:
                    continue

                texts = list(a.stripped_strings)
                if len(texts) < 2:
                    continue

                title = texts[0]
                company = texts[1]
                headline = texts[2] if len(texts) > 2 else ""
                salary = ""
                location = "Remoto (LATAM)"
                for t in texts[2:]:
                    tl = t.lower()
                    if "usd" in tl or "cop" in tl or "$" in t:
                        salary = t
                    elif "remote" in tl or "remoto" in tl:
                        location = t

                seen_urls.add(job_url)
                results.append(
                    JobPosting(
                        source="Torre",
                        title=title,
                        company=company,
                        location=location,
                        url=job_url,
                        salary=salary,
                        is_remote=True,
                        description=headline[:500],
                    )
                )
        except Exception as exc:
            print(f"[Torre] Error en {page_url}: {exc}")
        time.sleep(0.35)

    return results


def collect_capgemini_colombia() -> list[JobPosting]:
    """Collect public Colombia listings from Capgemini Careers (SAP SuccessFactors)."""
    base_url = "https://careers.capgemini.com"
    results: list[JobPosting] = []
    seen_urls: set[str] = set()
    session = requests.Session()
    session.headers.update(REQUEST_HEADERS)

    for startrow in (0, 25, 50):
        page_url = f"{base_url}/search/?q=&locationsearch=Colombia&startrow={startrow}"
        try:
            resp = session.get(page_url, timeout=15)
            if resp.status_code != 200:
                break
            soup = BeautifulSoup(resp.text, "html.parser")
            rows = soup.select("tr.data-row")
            if not rows:
                break
            for row in rows:
                link = row.select_one("a.jobTitle-link")
                if not link or not link.get("href"):
                    continue
                job_url = urljoin(base_url, link.get("href", "").split("?")[0].strip())
                if not job_url or job_url in seen_urls:
                    continue
                seen_urls.add(job_url)

                title = link.get_text(" ", strip=True)
                loc_el = row.select_one("span.jobLocation")
                date_el = row.select_one("span.jobDate")
                location = loc_el.get_text(" ", strip=True) if loc_el else "Bogota, CO"
                published_text = date_el.get_text(" ", strip=True) if date_el else ""
                is_remote = any(tok in f"{title} {location}".lower() for tok in ("remote", "remoto", "hybrid", "híbrido"))

                results.append(
                    JobPosting(
                        source="Capgemini",
                        title=title,
                        company="Capgemini Colombia",
                        location=location,
                        url=job_url,
                        published_text=published_text,
                        is_remote=is_remote,
                    )
                )
        except Exception as exc:
            print(f"[Capgemini] Error en {page_url}: {exc}")
            break
        time.sleep(0.3)

    return results
