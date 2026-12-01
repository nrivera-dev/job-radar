"""Filtering, deduplication, categorization, region grouping, and relevance scoring."""

from __future__ import annotations

import re

from config import (
    ALLOWED_LOCAL_CITIES,
    BRIDGE_EXCLUDE_TITLE_KEYWORDS,
    BRIDGE_POSITIVE_KEYWORDS,
    COLOMBIA_CITIES,
    EXCLUDE_DESC_KEYWORDS,
    EXCLUDE_TITLE_KEYWORDS,
    MAX_GETONBOARD_APPLICANTS,
    POSITIVE_KEYWORDS,
    REMOTE_MARKERS,
)
from models import JobPosting

CORE_TECH_DATA_PATTERNS = (
    r"\bti\b",
    r"\binform[aá]tica\b",
    r"\bsistemas\b",
    r"\bauxiliar de sistemas\b",
    r"\bt[eé]cnico de sistemas\b",
    r"\bt[eé]cnico en sistemas\b",
    r"\bmesa de ayuda\b",
    r"\bhelp desk\b",
    r"\bservice desk\b",
    r"\bit support\b",
    r"\btech(?:nical)? support\b",
    r"\bapplication support\b",
    r"\bsoporte ti\b",
    r"\bsoporte it\b",
    r"\bsoporte t[eé]cnico\b",
    r"\bsoporte de (?:sistemas|redes|ti|it|software|aplicaciones|infraestructura)\b",
    r"\binfraestructura\s+(?:ti|it|tecnol[oó]gica|cloud|de red(?:es)?|de sistemas)\b",
    r"\bredes\b",
    r"\bnetworking\b",
    r"\bciberseguridad\b",
    r"\bcybersecurity\b",
    r"\bseguridad inform[aá]tica\b",
    r"\bdevops\b",
    r"\bsysadmin\b",
    r"\bcloud\b",
    r"\baws\b",
    r"\bazure\b",
    r"\bgcp\b",
    r"\blinux\b",
    r"\bdocker\b",
    r"\bqa\b",
    r"\btester\b",
    r"\btesting\b",
    r"\bsoftware\b",
    r"\bdesarrollo (?:web|mobile|m[oó]vil|software|backend|frontend|full\s?stack)\b",
    r"\bdesarrollador\b",
    r"\bdeveloper\b",
    r"\bprogramador\b",
    r"\btrainee\b",
    r"\bsemillero\b",
    r"\bbootcamp\b",
    r"\bentry\s*level\b",
    r"\bfrontend\b",
    r"\bbackend\b",
    r"\bfull\s?stack\b",
    r"\bjavascript\b",
    r"\btypescript\b",
    r"\breact\b",
    r"\bnode\b",
    r"\bjava\b",
    r"\.net\b",
    r"\bpython\b",
    r"\bsql\b",
    r"\bdatos\b",
    r"\bdata\b",
    r"\bpower bi\b",
    r"\bbi\b",
    r"\banalista de sistemas\b",
    r"\banalista ti\b",
    r"\banalista de datos\b",
)

SENIOR_WITHOUT_ENTRY_TITLE_RE = re.compile(
    r"\b(ingenier[oa]|especialista|specialist|profesional|administrador(?:a)?|arquitect[oa]|consultor(?:a)?|l[ií]der|coordinador(?:a)?)\b"
)

ENTRY_TITLE_RESCUE_RE = re.compile(
    r"\b(junior|jr|trainee|semillero|bootcamp|entry\s*level|primer empleo|sin experiencia|auxiliar|asistente|associate|practicante|aprendiz|t[eé]cnico|tecn[oó]logo|mesa de ayuda|help desk|service desk)\b"
)

ZERO_EXP_PATTERNS = (
    r"\bsin experiencia\b",
    r"\bno requiere experiencia\b",
    r"\bcero experiencia\b",
    r"\b0 a[ñn]os\b",
    r"\bprimer empleo\b",
    r"\breci[eé]n egresad[oa]\b",
    r"\bbootcamp\b",
    r"\bsemillero\b",
    r"\btrainee\b",
    r"\bentry\s*level\b",
)

ONE_YEAR_EXP_PATTERNS = (
    r"\b1\+\s*(?:year|a[ñn]o)s?\b",
    r"\b(?:mínimo|minimo|al menos|at least|minimum(?: of)?)\s*1\s*(?:year|a[ñn]o)\b",
    r"\b1\s*a[ñn]o de experiencia\b",
    r"\bun a[ñn]o de experiencia\b",
    r"\bexperiencia m[ií]nima de 1 a[ñn]o\b",
)


def _normalize(text: str) -> str:
    return re.sub(r"\s+", " ", text.lower()).strip()


def _normalize_company(company: str) -> str:
    c = re.sub(r"[^\w\s]", " ", company.lower())
    c = re.sub(r"\b(sas|s a s|sa|s a|ltda|cia|inc|llc)\b", "", c)
    return re.sub(r"\s+", " ", c).strip()


def _has_keyword(text: str, kw: str) -> bool:
    return re.search(rf"(?<!\w){re.escape(kw)}(?!\w)", text) is not None


def _is_too_old(published_text: str, max_days: int = 30) -> bool:
    p = published_text.lower()
    if any(tok in p for tok in ("más de 30", "mas de 30", "1 mes", "2 mes", "3 mes")):
        return True
    m = re.search(r"hace\s+(\d+)\s+d[ií]a", p)
    if m and int(m.group(1)) > max_days:
        return True
    return False


def _classify_location(job: JobPosting) -> tuple[bool, str, bool]:
    """Return (allowed, region_group, is_local_eje)."""
    loc_l = _normalize(f"{job.location} {job.title}")

    if any(c in loc_l for c in ALLOWED_LOCAL_CITIES):
        return True, "Eje y Remoto", True

    if any(
        bad in loc_l
        for bad in (
            "us only",
            "usa only",
            "united states",
            "remote - us",
            "remote - uk",
            "remote - germany",
            "remote - ireland",
            "remote - australia",
            "remote - mexico",
            "uk only",
            "europe only",
            "emea",
            "apac",
            "canada only",
            "foster city",
            "mexico",
            "méxico",
            "chile",
            "brazil",
            "brasil",
            "argentina",
            "türkiye",
            "turkey",
            "perú",
            "peru",
        )
    ) and not any(ok in loc_l for ok in ("colombia", "latam", "latin america")):
        return False, "", False

    if job.is_remote or any(
        m in loc_l
        for m in ("remoto", "remote", "teletrabajo", "desde casa", "worldwide", "anywhere", "latam", "latin america")
    ):
        return True, "Eje y Remoto", False

    if any(c in loc_l for c in COLOMBIA_CITIES):
        return True, "Otras Ciudades CO", False

    return False, "", False


def _categorize(title_l: str, tags_l: str) -> str:
    text = f"{title_l} {tags_l}"
    if any(_has_keyword(text, k) for k in ("aprendiz", "sena", "etapa lectiva", "etapa productiva", "practicante")):
        return "SENA / Práctica"
    if any(_has_keyword(text, k) for k in ("bootcamp", "semillero", "trainee", "entry level", "primer empleo", "sin experiencia")):
        return "Bootcamp / Semillero / Trainee"
    if any(_has_keyword(text, k) for k in ("mesa de ayuda", "help desk", "service desk", "it support", "soporte", "sistemas", "infraestructura", "redes", "ciberseguridad", "cybersecurity")):
        return "Soporte TI / Infra / Redes"
    if any(_has_keyword(text, k) for k in ("desarrollador", "developer", "programador", "qa", "tester", "testing", "cloud", "aws", "azure", "gcp", "devops", "backend", "frontend", "full stack", "fullstack", "software", "linux")):
        return "Desarrollo / QA / Cloud"
    if any(_has_keyword(text, k) for k in ("power bi", "datos", "data", "reporting", "bi", "analytics")):
        return "Datos / BI"
    return "TI General"


def _freshness_bonus(published_text: str) -> tuple[int, str | None]:
    p = published_text.lower()
    if any(k in p for k in ("hora", "hoy", "today", "just posted", "ayer", "yesterday", "1 día", "1 day")):
        return 20, "Muy reciente"
    if any(k in p for k in ("2 día", "3 día", "2 day", "3 day")):
        return 12, "Últimos 3 días"
    return 0, None


def _is_high_salary_senior(salary_text: str) -> bool:
    """Detect mid/senior COP salaries (>= 4.5M COP/mo) unlikely to be 0-exp entry-level."""
    if not salary_text or "usd" in salary_text.lower():
        return False
    cleaned = re.sub(r",\d{2}\b", "", salary_text)
    digits = "".join(ch for ch in cleaned if ch.isdigit())
    if not digits:
        return False
    try:
        return int(digits) >= 4_500_000
    except ValueError:
        return False


REMOTE_INTERNATIONAL_SOURCES = {
    "Remotive",
    "WeWorkRemotely",
    "WorkingNomads",
    "RemoteFirstJobs",
    "Himalayas",
    "Jobicy",
    "Torre",
    "GetOnBoard",
    "Greenhouse",
    "Lever",
    "Ashby",
    "SmartRecruiters",
}

ENTRY_REMOTE_RE = re.compile(
    r"\b(junior|jr|entry[\s-]*level|trainee|intern(?:ship)?|graduate|apprentice|semillero|bootcamp|associate|tier\s*1|level\s*1|l1|sin experiencia|no experience)\b"
)

ZERO_EXP_NEGATION_STRIP_RE = re.compile(
    r"\b(?:sin|no\s+(?:se\s+)?requiere|no\s+necesita[sn]?|cero|sin\s+requerir)\s+experiencia(?:\s+(?:previa|laboral|comprobada|certificable))?\b|\bmenos de 1 a[ñn]o de experiencia\b"
)

BODY_EXPERIENCE_REQUIRED_RE = re.compile(
    r"\b(?:\d+\+?|un|dos|tres|cuatro|seis|ocho|doce)\s*(?:a[ñn]os?|years?|mes(?:es)?|months?)\s*(?:de\s+|of\s+|en\s+)?(?:experiencia|experience)\b"
    r"|\bexperiencia\s*(?:m[ií]nima|minima|comprobada|certificable|previa|laboral)?\s*(?:de|entre|:)?\s*(?:\d+|un|dos|tres|cuatro|seis)\s*(?:a[ñn]os?|mes(?:es)?)\b"
    r"|\b(?:m[ií]nim[oa]|minimo|al menos|at least|minimum(?: of)?)\s*(?:de\s*)?(?:\d+|un|dos|tres|seis)\s*(?:a[ñn]os?|years?|mes(?:es)?|months?)\b"
    r"|\bexperiencia\s+(?:previa|laboral|comprobada|certificable|necesaria|obligatoria|indispensable)\b"
    r"|\bexperiencia\s+en\s+(?:call center|atenci[oó]n al cliente|soporte|el [aá]rea|cargos similares|mesa de ayuda|desarrollo)\b"
)


def _experience_adjustment(
    title_l: str,
    combined: str,
    salary_text: str,
    source: str,
) -> tuple[int, str | None, bool]:
    """Return (score_delta, label, reject_in_strict_no_exp)."""
    m_meta = re.search(r"\[meta_exp:\s*([^\]]+)\]", combined)
    if m_meta:
        meta_val = m_meta.group(1).strip()
        if re.match(r"^(?:1|2|3|4|5|6|7|8|9|10)\s*a[ñn]o", meta_val):
            return -28, f"Pide {meta_val}", True

    cleaned_exp = ZERO_EXP_NEGATION_STRIP_RE.sub(" ", combined)
    if any(re.search(pat, cleaned_exp) for pat in ONE_YEAR_EXP_PATTERNS) or BODY_EXPERIENCE_REQUIRED_RE.search(cleaned_exp):
        return -25, "Pide experiencia", True

    if _is_high_salary_senior(salary_text):
        return -25, "Salario mid/senior", True

    if SENIOR_WITHOUT_ENTRY_TITLE_RE.search(title_l) and not ENTRY_TITLE_RESCUE_RE.search(title_l):
        return -25, "Cargo sin señal Jr/Trainee", True

    if source in REMOTE_INTERNATIONAL_SOURCES and not ENTRY_REMOTE_RE.search(combined):
        return -15, "Sin señal Junior/Entry", True

    if any(re.search(pat, combined) for pat in ZERO_EXP_PATTERNS):
        return 22, "0 exp verificada", False

    return 0, None, False


BRIDGE_FAKE_REMOTE_MARKERS = (
    "híbrida bogota",
    "hibrida bogota",
    "híbrido bogotá",
    "hibrido bogota",
    "sede /hibrida bogota",
    "sede bogota",
    "sede bogotá",
    "presencial en bogotá",
    "presencial en bogota",
    "presencial en medellín",
    "presencial en medellin",
    "100% presencial",
    "modalidad presencial",
)

BRIDGE_DEGREE_REQUIRED_RE = re.compile(
    r"\blicenciad[oa]s?\b.*\bsolo\b|\brequiere experiencia certificada\b|\b24 meses\b|\bt[ií]tulo profesional obligatorio\b"
)


def _categorize_bridge(title_l: str, desc_l: str, tags_l: str) -> str:
    text = f"{title_l} {desc_l[:300]} {tags_l}"
    if any(_has_keyword(text, k) for k in ("intérprete", "interprete", "translator", "traducción")):
        return "Intérprete / Bilingüe"
    if any(_has_keyword(text, k) for k in ("back office", "back-office", "chat", "moderador", "data entry", "digitador")):
        return "Back Office / Chat / Datos"
    if any(_has_keyword(text, k) for k in ("asistente virtual", "virtual assistant", "asistente")):
        return "Asistente Virtual"
    return "Soporte / Servicio Bilingüe"


def filter_and_score(
    jobs: list[JobPosting],
    include_all_cities: bool = True,
    include_internships: bool = True,
    strict_no_exp: bool = False,
    bridge_mode: bool = False,
) -> list[JobPosting]:
    """Deduplicate, filter out non-matching roles, group by region, categorize, and score postings."""
    deduped: list[JobPosting] = []
    seen_urls: set[str] = set()
    seen_keys: set[tuple[str, str]] = set()
    title_exclusions = BRIDGE_EXCLUDE_TITLE_KEYWORDS if bridge_mode else EXCLUDE_TITLE_KEYWORDS
    kw_weights = BRIDGE_POSITIVE_KEYWORDS if bridge_mode else POSITIVE_KEYWORDS

    for job in jobs:
        if not job.title or not job.url:
            continue
        clean_url = job.url.split("#")[0].strip()
        key = (_normalize(job.title), _normalize_company(job.company))
        if clean_url in seen_urls or key in seen_keys:
            continue

        title_l = _normalize(job.title)
        desc_l = _normalize(job.description)
        tags_l = _normalize(" ".join(job.tags))
        title_tags = f"{title_l} {tags_l}"
        combined = f"{title_l} {desc_l} {tags_l}"

        if any(bad in title_l for bad in title_exclusions):
            continue
        if any(bad in combined for bad in EXCLUDE_DESC_KEYWORDS):
            continue
        if _is_too_old(job.published_text, max_days=30):
            continue

        allowed, region_group, is_local_eje = _classify_location(job)
        if not allowed:
            continue
        if not include_all_cities and region_group != "Eje y Remoto":
            continue

        if bridge_mode:
            if not (job.is_remote or is_local_eje or any(m in combined for m in ("remoto", "teletrabajo", "work from home", "waha", "desde casa"))):
                continue
            if any(trap in desc_l for trap in BRIDGE_FAKE_REMOTE_MARKERS):
                continue
            if BRIDGE_DEGREE_REQUIRED_RE.search(desc_l):
                continue
            region_group = "Eje y Remoto"
            category = _categorize_bridge(title_l, desc_l, tags_l)
        else:
            has_core = any(re.search(pat, title_tags) for pat in CORE_TECH_DATA_PATTERNS)
            if not has_core:
                continue
            category = _categorize(title_l, tags_l)
            if not include_internships and category == "SENA / Práctica":
                continue

        exp_delta, exp_label, reject_strict = _experience_adjustment(title_l, combined, job.salary, job.source)
        if strict_no_exp and reject_strict:
            continue

        score = 0
        reasons: list[str] = []

        for kw, pts in kw_weights.items():
            if _has_keyword(combined, kw):
                score += pts
                reasons.append(kw)

        if bridge_mode and not any(k in reasons for k in ("inglés", "ingles", "english", "bilingüe", "bilingue", "b2", "c1", "sin experiencia", "bachiller", "back office", "chat", "intérprete", "interprete")):
            continue

        if exp_delta:
            score += exp_delta
            if exp_label:
                reasons.append(exp_label)

        if is_local_eje:
            score += 22
            reasons.append("Eje Cafetero")
        elif region_group == "Eje y Remoto":
            score += 18
            reasons.append("Remoto")
        else:
            score += 8
            reasons.append("Otra ciudad CO")

        if not reasons:
            continue

        fresh_pts, fresh_label = _freshness_bonus(job.published_text)
        if fresh_pts:
            score += fresh_pts
            if fresh_label:
                reasons.append(fresh_label)

        if job.applicants is not None and job.applicants > MAX_GETONBOARD_APPLICANTS:
            score -= 25
            reasons.append(f"Alta competencia ({job.applicants} post.)")

        if any(k in combined for k in ("discapacidad", "convocatoria inclusiva")):
            reasons.append("Nota: Inclusiva/PcD")

        job.url = clean_url
        job.category = category
        job.region_group = region_group
        job.score = max(0, min(100, score))
        job.match_reasons = reasons[:8]

        seen_urls.add(clean_url)
        seen_keys.add(key)
        deduped.append(job)

    deduped.sort(
        key=lambda j: (1 if j.region_group == "Eje y Remoto" else 0, j.score),
        reverse=True,
    )
    return deduped
