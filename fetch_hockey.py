from __future__ import annotations

import csv
import os
import re
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any

import requests
from bs4 import BeautifulSoup

ROOT = Path(__file__).resolve().parent
DATA_DIR = ROOT / "data"
MATCHES_DIR = DATA_DIR / "hockey"
DAILY_PATH = DATA_DIR / "daily_matches.csv"

NHL_SCORE_URL = "https://api-web.nhle.com/v1/score/{day}"
NHL_GITHUB_URL = os.environ.get("NHL_GITHUB_URL", "").strip()

# Wpisz tu dokładne adresy /results/ z BetExplorer dla lig, które chcesz zasilać
BETEXPLORER_URLS: dict[str, str] = {
    "Austria": os.environ.get("BE_URL_AUSTRIA", ""),
    "Czechy 1": os.environ.get("BE_URL_CZECHY_1", ""),
    "Dania": os.environ.get("BE_URL_DANIA", ""),
    "Polska": os.environ.get("BE_URL_POLSKA", ""),
    "Slowacja 1": os.environ.get("BE_URL_SLOWACJA_1", ""),
    "Szwajcaria": os.environ.get("BE_URL_SZWAJCARIA", ""),
}

FIELDS = [
    "date",
    "league",
    "home_team",
    "away_team",
    "home_goals",
    "away_goals",
    "game_state",
]

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
    ),
    "Accept-Language": "en-US,en;q=0.9",
}


def _team_name(team_obj: dict[str, Any]) -> str:
    place = (team_obj.get("placeName") or {}).get("default", "")
    common = (team_obj.get("commonName") or {}).get("default", "")
    full = f"{place} {common}".strip()
    return full or str(team_obj.get("abbrev", "Unknown"))


def _parse_date_token(token: str, fallback_year: int) -> str | None:
    token = token.strip()
    for fmt in ("%d.%m.%Y", "%Y-%m-%d", "%d %b %Y", "%d.%m."):
        try:
            dt = datetime.strptime(token, fmt)
            if fmt == "%d.%m.":
                dt = dt.replace(year=fallback_year)
            return dt.date().isoformat()
        except ValueError:
            continue
    return None


def fetch_betexplorer_league(league: str, url: str) -> list[dict[str, Any]]:
    if not url:
        return []

    resp = requests.get(url, headers=HEADERS, timeout=25)
    resp.raise_for_status()
    soup = BeautifulSoup(resp.text, "html.parser")

    rows: list[dict[str, Any]] = []
    current_date: str | None = None
    fallback_year = date.today().year

    for tr in soup.select("table.table-main tr"):
        # Nagłówek daty (jeśli występuje w osobnym wierszu)
        date_cell = tr.select_one("th.h-text-left, td.table-main__date")
        if date_cell:
            parsed = _parse_date_token(date_cell.get_text(" ", strip=True), fallback_year)
            if parsed:
                current_date = parsed

        cells = [c.get_text(" ", strip=True) for c in tr.find_all(["td", "th"])]
        if len(cells) < 3:
            continue

        # Szukamy pary drużyn i wyniku w formacie "4:1" / "3:2 OT"
        match_text = " ".join(cells)
        score_match = re.search(r"\b(\d{1,2})\s*[:\-
