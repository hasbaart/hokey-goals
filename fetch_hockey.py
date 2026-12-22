from __future__ import annotations

import csv
import os
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any

import requests

ROOT = Path(__file__).resolve().parent
DATA_DIR = ROOT / "data"
MATCHES_DIR = DATA_DIR / "hockey"
DAILY_PATH = DATA_DIR / "daily_matches.csv"

NHL_SCORE_URL = "https://api-web.nhle.com/v1/score/{day}"
API_SPORTS_GAMES_URL = "https://v1.hockey.api-sports.io/games"

FIELDS = [
    "date",
    "league",
    "home_team",
    "away_team",
    "home_goals",
    "away_goals",
    "game_state",
]


def _team_name(team_obj: dict[str, Any]) -> str:
    place = (team_obj.get("placeName") or {}).get("default", "")
    common = (team_obj.get("commonName") or {}).get("default", "")
    full = f"{place} {common}".strip()
    return full or str(team_obj.get("abbrev", "Unknown"))


def fetch_nhl_day(target_date: str) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    url = NHL_SCORE_URL.format(day=target_date)
    resp = requests.get(url, timeout=20)
    resp.raise_for_status()
    data = resp.json()

    finished: list[dict[str, Any]] = []
    upcoming: list[dict[str, Any]] = []

    for g in data.get("games", []):
        home = g.get("homeTeam", {})
        away = g.get("awayTeam", {})
        state = str(g.get("gameState", ""))
        row = {
            "date": target_date,
            "league": "NHL",
            "home_team": _team_name(home),
            "away_team": _team_name(away),
            "home_goals": home.get("score", ""),
            "away_goals": away.get("score", ""),
            "game_state": state,
        }
        if state in {"FINAL", "OFF"}:
            finished.append(row)
        else:
            upcoming.append(row)

    return finished, upcoming


def fetch_api_sports_day(target_date: str, api_key: str) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    headers = {"x-apisports-key": api_key}
    resp = requests.get(API_SPORTS_GAMES_URL, params={"date": target_date}, headers=headers, timeout=20)
    resp.raise_for_status()
    payload = resp.json()

    finished: list[dict[str, Any]] = []
    upcoming: list[dict[str, Any]] = []

    for g in payload.get("response", []):
        league_name = str((g.get("league") or {}).get("name", "HOCKEY"))
        teams = g.get("teams") or {}
        scores = g.get("scores") or {}
        status = str(((g.get("status") or {}).get("short")) or "")
        row = {
            "date": target_date,
            "league": league_name,
            "home_team": str((teams.get("home") or {}).get("name", "Unknown")),
            "away_team": str((teams.get("away") or {}).get("name", "Unknown")),
            "home_goals": scores.get("home", "") if scores.get("home") is not None else "",
            "away_goals": scores.get("away", "") if scores.get("away") is not None else "",
            "game_state": status,
        }
        if status in {"FT", "AOT", "AP", "FINAL"}:
            finished.append(row)
        else:
            upcoming.append(row)

    return finished, upcoming


def _load_existing(path: Path) -> dict[tuple[str, str, str, str], dict[str, Any]]:
    rows: dict[tuple[str, str, str, str], dict[str, Any]] = {}
    if not path.exists():
        return rows
    with path.open("r", encoding="utf-8", newline="") as f:
        for r in csv.DictReader(f):
            key = (
                r.get("date", ""),
                r.get("league", ""),
                r.get("home_team", ""),
                r.get("away_team", ""),
            )
            rows[key] = r
    return rows


def _save_rows(path: Path, rows: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=FIELDS)
        w.writeheader()
        for r in rows:
            w.writerow({k: r.get(k, "") for k in FIELDS})


def main() -> None:
    MATCHES_DIR.mkdir(parents=True, exist_ok=True)
    today = date.today()
    today_str = today.isoformat()
    api_key = os.getenv("HOCKEY_API_KEY", "").strip()

    by_year: dict[int, list[dict[str, Any]]] = {}
    for offset in range(7, -1, -1):
        d_str = (today - timedelta(days=offset)).isoformat()
        yr = datetime.strptime(d_str, "%Y-%m-%d").year

        try:
            finished_nhl, _ = fetch_nhl_day(d_str)
            for row in finished_nhl:
                by_year.setdefault(yr, []).append(row)
        except Exception as exc:
            print(f"[WARN] NHL {d_str}: {exc}")

        if api_key:
            try:
                finished_api, _ = fetch_api_sports_day(d_str, api_key)
                for row in finished_api:
                    by_year.setdefault(yr, []).append(row)
            except Exception as exc:
                print(f"[WARN] API-Sports {d_str}: {exc}")

    for yr, new_rows in by_year.items():
        path = MATCHES_DIR / f"hockey_matches_{yr}.csv"
        existing = _load_existing(path)
        for r in new_rows:
            key = (r["date"], r["league"], r["home_team"], r["away_team"])
            existing[key] = r
        merged = sorted(existing.values(), key=lambda x: (x["date"], x["league"], x["home_team"]))
        _save_rows(path, merged)
        print(f"[OK] {path.name}: {len(merged)} meczów")

    daily_all: list[dict[str, Any]] = []
    try:
        fin_n, up_n = fetch_nhl_day(today_str)
        daily_all.extend(up_n + fin_n)
    except Exception as exc:
        print(f"[WARN] NHL daily {today_str}: {exc}")

    if api_key:
        try:
            fin_a, up_a = fetch_api_sports_day(today_str, api_key)
            daily_all.extend(up_a + fin_a)
        except Exception as exc:
            print(f"[WARN] API-Sports daily {today_str}: {exc}")
    else:
        print("[INFO] Brak HOCKEY_API_KEY — pomijam API-Sports (tryb NHL + ręczny daily_matches.csv)")

    if daily_all:
        _save_rows(DAILY_PATH, daily_all)
        print(f"[OK] {DAILY_PATH.name}: {len(daily_all)} meczów na dziś ({today_str})")


if __name__ == "__main__":
    main()
