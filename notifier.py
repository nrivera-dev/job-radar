"""Optional Telegram and Discord webhook notifications for new high-scoring jobs."""

from __future__ import annotations

import os

import requests

from models import JobPosting


def send_alerts(new_jobs: list[JobPosting], top_n: int = 10) -> None:
    """Send top new jobs to Telegram or Discord if environment variables are set."""
    if not new_jobs:
        return

    top = new_jobs[:top_n]
    lines = [f"Radar de Vacantes ({len(new_jobs)} nuevas; Top {len(top)}):"]
    for idx, j in enumerate(top, start=1):
        sal = f" | {j.salary}" if j.salary else ""
        lines.append(f"{idx}. [{j.score}] {j.title} — {j.company} ({j.source}{sal})\n{j.url}")

    message = "\n\n".join(lines)

    tg_token = os.getenv("TELEGRAM_BOT_TOKEN")
    tg_chat = os.getenv("TELEGRAM_CHAT_ID")
    if tg_token and tg_chat:
        try:
            requests.post(
                f"https://api.telegram.org/bot{tg_token}/sendMessage",
                json={"chat_id": tg_chat, "text": message[:4000], "disable_web_page_preview": True},
                timeout=12,
            )
            print("[Alerta] Resumen enviado a Telegram.")
        except Exception as exc:
            print(f"[Alerta] Error enviando a Telegram: {exc}")

    discord_url = os.getenv("DISCORD_WEBHOOK_URL")
    if discord_url:
        try:
            requests.post(discord_url, json={"content": message[:1950]}, timeout=12)
            print("[Alerta] Resumen enviado a Discord.")
        except Exception as exc:
            print(f"[Alerta] Error enviando a Discord: {exc}")
