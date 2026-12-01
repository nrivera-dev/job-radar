# Job Radar — Multi-Platform Tech & Entry-Level Job ETL Pipeline

A concurrent Python data-collection, deduplication, and experience-verification pipeline that aggregates IT, Data, Cloud, QA, and Bilingual Remote openings from **16+ job boards and ATS APIs**, verifies true experience requirements on full job descriptions, persists deduplicated history in **SQLite**, and exports ranked workbooks to **Excel/CSV**.

---

## Architecture & Pipeline

```text
  Collectors (16+ sources)          Pre-Filter          Concurrent Verifier          Scorer & Exports
 ┌──────────────────────────┐     ┌────────────┐     ┌────────────────────────┐     ┌───────────────────────┐
 │ Computrabajo / ElEmpleo  │     │ Title/Loc  │     │ ThreadPoolExecutor     │     │ Zero-exp & Tech rules │
 │ Capgemini / TicJob       │ ──► │ Exclusion  │ ──► │ Detail HTML parser +   │ ──► │ SQLite jobs.db sync   │
 │ Hireline / Magneto365    │     │ & Core IT  │     │ SQLite detail_cache    │     │ 2-tab Excel + CSV     │
 │ Greenhouse/Lever/Ashby/SR│     └────────────┘     └────────────────────────┘     │ Telegram/Discord Hook │
 │ Torre / Remotive / Indeed│                                                       └───────────────────────┘
 └──────────────────────────┘
```

### Key Engineering Features
- **Concurrent Detail Verification (`collectors/details.py`):** Scrapes full job requirement blocks (`ThreadPoolExecutor`) with a persistent **SQLite `detail_cache`** table so previously scanned URLs resolve in milliseconds on subsequent runs.
- **Strict Experience & Noise Filtering (`filter_score.py`):** Strips negative phrases (`sin experiencia previa`, `no requiere experiencia`, `menos de 1 año`) *before* scanning for hidden month/year requirements, mid/senior title patterns, or senior-tier salary thresholds.
- **Direct ATS & Corporate Integrations (`collectors/ats_boards.py`, `collectors/latam_tech.py`):** Queries public JSON endpoints for **Greenhouse**, **Lever**, **Ashby**, **SmartRecruiters**, and corporate career portals alongside **GetOnBoard**, **Remotive**, **Himalayas**, **WeWorkRemotely**, and **JobSpy (Indeed/LinkedIn)**.
- **Two Specialized Search Modes (`run_radar.py`):**
  - **General IT Entry-Level (`--no-exp-only`):** Bootcamps, trainees, help desk, QA, cloud, cybersecurity, and junior development.
  - **100% Remote Bridge Mode (`--bridge`):** Remote-verified bilingual, chat, back-office, and entry-level roles exported to dedicated workbooks.
- **Persistent Deduplication & Reporting (`storage.py`):** Tracks seen listings by URL hash in `data/jobs.db`, generates styled 2-tab Excel files (`Eje y Remoto` & `Otras Ciudades CO`) with clickable hyperlinks, and optionally dispatches top new matches via Telegram or Discord (`notifier.py`).

---

## Quickstart

```bash
git clone https://github.com/nrivera-dev/job-radar.git
cd job-radar

python -m venv .venv
# Windows: .venv\Scripts\activate
# Linux/macOS: source .venv/bin/activate

pip install -r requirements.txt
```

### Usage Examples

```bash
# Strict general IT entry-level scan (verified full descriptions, fast curated ATS list)
python run_radar.py --fast-ats --no-exp-only --no-internships

# 100% Remote Bilingual / Entry-Level Bridge Mode
python run_radar.py --bridge

# Full scan across all 680+ ATS boards + Indeed
python run_radar.py --hours 72 --top 25
```

### Optional Alerts
Configure environment variables before running to receive top new listings automatically:
- `TELEGRAM_BOT_TOKEN` & `TELEGRAM_CHAT_ID`
- `DISCORD_WEBHOOK_URL`

---

## Tech Stack
- **Language:** Python 3.11+
- **Scraping & APIs:** `requests`, `beautifulsoup4`, `python-jobspy`, `concurrent.futures`
- **Storage & Reporting:** `sqlite3`, `openpyxl`, `csv`
