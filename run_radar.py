"""Main CLI runner for the multi-platform Job Radar."""

from __future__ import annotations

import argparse
from datetime import datetime

from collectors.ats_boards import collect_ats_boards
from collectors.computrabajo import collect_computrabajo
from collectors.details import enrich_candidate_details
from collectors.elempleo import collect_elempleo
from collectors.jobspy_collector import collect_jobspy
from collectors.latam_tech import (
    collect_capgemini_colombia,
    collect_hireline,
    collect_ticjob,
    collect_torre_subtorres,
)
from collectors.magneto import collect_magneto
from collectors.remote_apis import (
    collect_getonboard,
    collect_himalayas,
    collect_jobicy,
    collect_remotefirstjobs,
    collect_remotive,
    collect_weworkremotely,
    collect_workingnomads,
)
from config import (
    BRIDGE_COMPUTRABAJO_URLS,
    BRIDGE_ELEMPLEO_SLUGS,
    BRIDGE_JOBSPY_QUERIES,
    OUTPUT_DIR,
)
from filter_score import filter_and_score
from models import JobPosting
from notifier import send_alerts
from storage import export_csv, export_excel, sync_jobs_with_db


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Radar multi-plataforma de vacantes (Colombia + Remoto)")
    parser.add_argument("--hours", type=int, default=72, help="Ventana en horas para Indeed (default: 72)")
    parser.add_argument("--no-jobspy", action="store_true", help="Omitir Indeed para corrida ultra rápida")
    parser.add_argument("--linkedin", action="store_true", help="Intentar incluir LinkedIn vía JobSpy (puede dar 429 sin proxy)")
    parser.add_argument("--fast-ats", action="store_true", help="Consultar solo ~60 tableros ATS LATAM/Remoto en lugar de los 680+")
    parser.add_argument("--eje-only", action="store_true", help="Omitir ofertas presenciales fuera del Eje Cafetero")
    parser.add_argument("--no-internships", action="store_true", help="Omitir aprendices SENA / prácticas")
    parser.add_argument("--no-exp-only", action="store_true", help="Omitir ofertas que pidan experiencia")
    parser.add_argument("--bridge", action="store_true", help="Modo puente: 100% remoto Colombia (bachiller, inglés o sin experiencia, cualquier área)")
    parser.add_argument("--top", type=int, default=20, help="Cantidad de mejores vacantes por grupo a mostrar")
    return parser.parse_args()


def _print_group(title: str, jobs: list[JobPosting], limit: int) -> None:
    print(f"\n=== {title} ({len(jobs)} total) ===")
    for idx, j in enumerate(jobs[:limit], start=1):
        sal = f" | {j.salary}" if j.salary else ""
        pub = f" | {j.published_text}" if j.published_text else ""
        print(f"{idx:2d}. [{j.score:2d}] [{j.category}] {j.title} — {j.company} ({j.source} · {j.location}{sal}{pub})")
        print(f"    {j.url}")


def main() -> None:
    args = parse_args()
    raw_jobs: list[JobPosting] = []

    print(f"=== Job Radar {'PUENTE (Remoto Bachiller/Inglés/0-Exp) ' if args.bridge else ''}iniciado ({datetime.now().strftime('%Y-%m-%d %H:%M')}) ===")

    if args.bridge:
        steps = [
            ("Computrabajo (Puente Remoto)", lambda: collect_computrabajo(category_urls=BRIDGE_COMPUTRABAJO_URLS, include_slug_matrix=False)),
            ("ElEmpleo (Puente Remoto)", lambda: collect_elempleo(slugs=BRIDGE_ELEMPLEO_SLUGS)),
        ]
        if not args.no_jobspy:
            label = "Indeed + LinkedIn (Puente)" if args.linkedin else "Indeed (Puente)"
            steps.append((label, lambda: collect_jobspy(hours_old=args.hours, include_linkedin=args.linkedin, queries=BRIDGE_JOBSPY_QUERIES)))
    else:
        steps = [
            ("Computrabajo", lambda: collect_computrabajo()),
            ("TicJob (TI Colombia)", lambda: collect_ticjob()),
            ("Hireline (Tech Colombia/LATAM)", lambda: collect_hireline()),
            ("Capgemini Colombia", lambda: collect_capgemini_colombia()),
            ("Magneto365", lambda: collect_magneto()),
            ("ElEmpleo", lambda: collect_elempleo()),
            ("Greenhouse / Lever / Ashby / SmartRecruiters", lambda: collect_ats_boards(scan_all=not args.fast_ats)),
            ("Torre (Subtorres LATAM IT)", lambda: collect_torre_subtorres()),
            ("GetOnBoard API", lambda: collect_getonboard()),
            ("Himalayas API", lambda: collect_himalayas()),
            ("WeWorkRemotely RSS", lambda: collect_weworkremotely()),
            ("WorkingNomads API", lambda: collect_workingnomads()),
            ("RemoteFirstJobs API", lambda: collect_remotefirstjobs()),
            ("Remotive API", lambda: collect_remotive()),
            ("Jobicy API", lambda: collect_jobicy()),
        ]
        if not args.no_jobspy:
            label = "Indeed + LinkedIn (JobSpy)" if args.linkedin else "Indeed (JobSpy)"
            steps.append((label, lambda: collect_jobspy(hours_old=args.hours, include_linkedin=args.linkedin)))

    for label, fn in steps:
        print(f"-> Recolectando {label}...", flush=True)
        found = fn()
        print(f"   {len(found)} ofertas brutas encontradas")
        raw_jobs.extend(found)

    strict_exp = True if args.bridge else args.no_exp_only
    pre_filtered = filter_and_score(
        raw_jobs,
        include_all_cities=not args.eje_only,
        include_internships=not args.no_internships,
        strict_no_exp=False,
        bridge_mode=args.bridge,
    )
    enriched = enrich_candidate_details(pre_filtered)
    filtered = filter_and_score(
        enriched,
        include_all_cities=not args.eje_only,
        include_internships=not args.no_internships,
        strict_no_exp=strict_exp,
        bridge_mode=args.bridge,
    )
    new_jobs, all_jobs = sync_jobs_with_db(filtered)

    if args.bridge:
        all_xlsx = export_excel(all_jobs, OUTPUT_DIR / "vacantes_puente.xlsx")
        all_csv = export_csv(all_jobs, OUTPUT_DIR / "vacantes_puente.csv")
        new_xlsx = export_excel(new_jobs, OUTPUT_DIR / "vacantes_puente_nuevas.xlsx")
    else:
        all_xlsx = export_excel(all_jobs, OUTPUT_DIR / "vacantes_todas.xlsx")
        all_csv = export_csv(all_jobs, OUTPUT_DIR / "vacantes_todas.csv")
        new_xlsx = export_excel(new_jobs, OUTPUT_DIR / "vacantes_nuevas.xlsx")

    send_alerts(new_jobs)

    eje_all = [j for j in all_jobs if j.region_group == "Eje y Remoto"]
    otras_all = [j for j in all_jobs if j.region_group != "Eje y Remoto"]
    eje_new = [j for j in new_jobs if j.region_group == "Eje y Remoto"]
    otras_new = [j for j in new_jobs if j.region_group != "Eje y Remoto"]

    print("\n=== Resumen ===")
    print(f"Total filtradas (únicas): {len(all_jobs)}  [Eje y Remoto: {len(eje_all)} | Otras Ciudades CO: {len(otras_all)}]")
    print(f"Vacantes NUEVAS en esta corrida: {len(new_jobs)}  [Eje y Remoto: {len(eje_new)} | Otras Ciudades CO: {len(otras_new)}]")
    print(f"Excel nuevas (2 pestañas): {new_xlsx}")
    print(f"Excel todas  (2 pestañas): {all_xlsx}")
    print(f"CSV todas:                 {all_csv}")

    _print_group("TOP EJE Y REMOTO (Nuevas)" if eje_new else "TOP EJE Y REMOTO", eje_new or eje_all, args.top)
    if not args.eje_only:
        _print_group("TOP OTRAS CIUDADES CO (Nuevas)" if otras_new else "TOP OTRAS CIUDADES CO", otras_new or otras_all, min(15, args.top))


if __name__ == "__main__":
    main()
