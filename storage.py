"""SQLite persistence and 2-tab styled Excel/CSV export for Job Radar."""

from __future__ import annotations

import csv
import hashlib
import sqlite3
from datetime import datetime
from pathlib import Path

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

from config import DATA_DIR, DB_PATH, OUTPUT_DIR
from models import JobPosting


def _url_hash(url: str) -> str:
    return hashlib.sha256(url.encode("utf-8")).hexdigest()[:24]


def init_db(db_path: Path = DB_PATH) -> sqlite3.Connection:
    """Create or migrate the SQLite database and jobs table."""
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(db_path)
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS jobs (
            url_hash TEXT PRIMARY KEY,
            source TEXT NOT NULL,
            title TEXT NOT NULL,
            company TEXT NOT NULL,
            location TEXT,
            salary TEXT,
            category TEXT,
            region_group TEXT,
            score INTEGER,
            url TEXT NOT NULL,
            published_text TEXT,
            first_seen_at TEXT NOT NULL,
            last_seen_at TEXT NOT NULL
        )
        """
    )
    cols = {row[1] for row in conn.execute("PRAGMA table_info(jobs)")}
    if "region_group" not in cols:
        conn.execute("ALTER TABLE jobs ADD COLUMN region_group TEXT DEFAULT 'Eje y Remoto'")
    conn.commit()
    return conn


def sync_jobs_with_db(jobs: list[JobPosting], db_path: Path = DB_PATH) -> tuple[list[JobPosting], list[JobPosting]]:
    """Mark jobs as new or already seen, update SQLite, and return (new_jobs, all_jobs)."""
    conn = init_db(db_path)
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    existing = {row[0] for row in conn.execute("SELECT url_hash FROM jobs")}

    new_jobs: list[JobPosting] = []
    for job in jobs:
        h = _url_hash(job.url)
        if h in existing:
            job.is_new = False
            conn.execute(
                "UPDATE jobs SET last_seen_at = ?, score = ?, region_group = ? WHERE url_hash = ?",
                (now, job.score, job.region_group, h),
            )
        else:
            job.is_new = True
            new_jobs.append(job)
            conn.execute(
                """
                INSERT INTO jobs (
                    url_hash, source, title, company, location, salary,
                    category, region_group, score, url, published_text, first_seen_at, last_seen_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    h,
                    job.source,
                    job.title,
                    job.company,
                    job.location,
                    job.salary,
                    job.category,
                    job.region_group,
                    job.score,
                    job.url,
                    job.published_text,
                    now,
                    now,
                ),
            )

    conn.commit()
    conn.close()
    return new_jobs, jobs


def _write_sheet(ws, jobs: list[JobPosting]) -> None:
    """Populate a formatted worksheet with clickable job links."""
    headers = [
        "Estado",
        "Score",
        "Categoría",
        "Plataforma",
        "Cargo",
        "Empresa",
        "Ubicación / Modalidad",
        "Salario",
        "Publicado",
        "Postulantes",
        "Coincidencias",
        "Enlace (Clic)",
    ]
    header_fill = PatternFill(start_color="0F2942", end_color="0F2942", fill_type="solid")
    header_font = Font(color="FFFFFF", bold=True, size=10)
    new_fill = PatternFill(start_color="DCFCE7", end_color="DCFCE7", fill_type="solid")
    link_font = Font(color="0284C7", underline="single")

    ws.append(headers)
    for col_idx in range(1, len(headers) + 1):
        cell = ws.cell(row=1, column=col_idx)
        cell.fill = header_fill
        cell.font = header_font
        cell.alignment = Alignment(horizontal="center", vertical="center")

    for row_idx, job in enumerate(jobs, start=2):
        ws.append(
            [
                "NUEVA" if job.is_new else "Vista",
                job.score,
                job.category,
                job.source,
                job.title,
                job.company,
                job.location,
                job.salary or "No especificado",
                job.published_text or "-",
                job.applicants if job.applicants is not None else "-",
                ", ".join(job.match_reasons),
                job.url,
            ]
        )
        if job.is_new:
            ws.cell(row=row_idx, column=1).fill = new_fill
            ws.cell(row=row_idx, column=1).font = Font(bold=True, color="166534")

        link_cell = ws.cell(row=row_idx, column=len(headers))
        link_cell.hyperlink = job.url
        link_cell.font = link_font

    ws.freeze_panes = "A2"
    ws.auto_filter.ref = f"A1:{get_column_letter(len(headers))}{max(1, len(jobs) + 1)}"

    widths = [10, 8, 22, 15, 42, 26, 26, 22, 18, 12, 34, 45]
    for idx, w in enumerate(widths, start=1):
        ws.column_dimensions[get_column_letter(idx)].width = w


def export_excel(jobs: list[JobPosting], path: Path) -> Path:
    """Export jobs into a 2-tab Excel workbook: Eje y Remoto + Otras Ciudades CO."""
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    wb = Workbook()

    eje_remoto = [j for j in jobs if j.region_group == "Eje y Remoto"]
    otras = [j for j in jobs if j.region_group != "Eje y Remoto"]

    ws1 = wb.active
    ws1.title = "Eje y Remoto"
    _write_sheet(ws1, eje_remoto)

    ws2 = wb.create_sheet(title="Otras Ciudades CO")
    _write_sheet(ws2, otras)

    wb.save(path)
    return path


def export_csv(jobs: list[JobPosting], path: Path) -> Path:
    """Export jobs to UTF-8 CSV (BOM included for clean Excel opening)."""
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    with open(path, "w", newline="", encoding="utf-8-sig") as f:
        writer = csv.writer(f)
        writer.writerow(
            [
                "Estado",
                "Grupo",
                "Score",
                "Categoría",
                "Plataforma",
                "Cargo",
                "Empresa",
                "Ubicación",
                "Remoto",
                "Salario",
                "Publicado",
                "Postulantes",
                "Coincidencias",
                "URL",
            ]
        )
        for job in jobs:
            writer.writerow(
                [
                    "NUEVA" if job.is_new else "Vista",
                    job.region_group,
                    job.score,
                    job.category,
                    job.source,
                    job.title,
                    job.company,
                    job.location,
                    "Sí" if job.is_remote else "No",
                    job.salary,
                    job.published_text,
                    job.applicants if job.applicants is not None else "",
                    ", ".join(job.match_reasons),
                    job.url,
                ]
            )
    return path
