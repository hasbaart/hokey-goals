from __future__ import annotations

import csv
from datetime import date, timedelta
from pathlib import Path
from typing import Any

import requests

ROOT = Path(__file__).resolve().parent
DATA_DIR = ROOT / "data"
MATCHES_DIR = DATA_DIR / "hockey"
DAILY_PATH = DATA_DIR / "daily_matches.csv"

NHL_SCORE_URL = "https://api-web.nhle.com/v1/score/{day}"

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


def _load_existing(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    with path.open("r", encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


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

    # 1. Aktualizacja historii NHL z ostatnich 7 dni
    by_year: dict[int, list[dict[str, Any]]] = {}
    for offset in range(7, -1, -1):
        d = today - timedelta(days=offset)
        d_str = d.isoformat()
        try:
            finished_nhl, _ = fetch_nhl_day(d_str)
            for row in finished_nhl:
                by_year.setdefault(d.year, []).append(row)
        except Exception as exc:
            print(f"[WARN] NHL {d_str}: {exc}")

    for yr, new_rows in by_year.items():
        path = MATCHES_DIR / f"hockey_matches_{yr}.csv"
        existing = {
            (r.get("date", ""), r.get("league", ""), r.get("home_team", ""), r.get("away_team", "")): r
            for r in _load_existing(path)
        }
        for r in new_rows:
            key = (r["date"], r["league"], r["home_team"], r["away_team"])
            existing[key] = r
        merged = sorted(existing.values(), key=lambda x: (x["date"], x["league"], x["home_team"]))
        _save_rows(path, merged)
        print(f"[OK] {path.name}: {len(merged)} meczów")

    # 2. Aktualizacja daily_matches.csv: podmieniamy tylko NHL, zostawiamy ręczne ligi europejskie
    manual_non_nhl = [
        r for r in _load_existing(DAILY_PATH)
        if str(r.get("league", "")).strip().upper() != "NHL"
    ]
    nhl_today: list[dict[str, Any]] = []
    try:
        fin_n, up_n = fetch_nhl_day(today_str)
        nhl_today = up_n + fin_n
    except Exception as exc:
        print(f"[WARN] NHL daily {today_str}: {exc}")

    merged_daily = manual_non_nhl + nhl_today
    if merged_daily:
        _save_rows(DAILY_PATH, merged_daily)
        print(f"[OK] {DAILY_PATH.name}: {len(merged_daily)} meczów ({len(manual_non_nhl)} ręcznych EU + {len(nhl_today)} NHL)")


if __name__ == "__main__":
    main()
