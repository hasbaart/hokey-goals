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
        score_match = re.search(r"\b(\d{1,2})\s*[:\-]\s*(\d{1,2})\b", match_text)
        if not score_match:
            continue

        home_goals, away_goals = score_match.group(1), score_match.group(2)

        # Próba wyłuskania nazwy meczu z linków
        links = [a.get_text(" ", strip=True) for a in tr.select("a") if a.get_text(strip=True)]
        teams_pair: tuple[str, str] | None = None
        for text in links:
            if " - " in text:
                parts = [p.strip() for p in text.split(" - ", 1)]
                if len(parts) == 2 and parts[0] and parts[1]:
                    teams_pair = (parts[0], parts[1])
                    break
        if not teams_pair and len(links) >= 2:
            teams_pair = (links[0], links[1])
        if not teams_pair:
            continue

        row_date = current_date
        for c in cells:
            cand = _parse_date_token(c, fallback_year)
            if cand:
                row_date = cand
                break
        if not row_date:
            continue

        rows.append(
            {
                "date": row_date,
                "league": league,
                "home_team": teams_pair[0],
                "away_team": teams_pair[1],
                "home_goals": home_goals,
                "away_goals": away_goals,
                "game_state": "FINAL",
            }
        )

    return rows


def fetch_nhl_from_github(url: str) -> list[dict[str, Any]]:
    resp = requests.get(url, headers=HEADERS, timeout=25)
    resp.raise_for_status()

    if url.lower().endswith(".json"):
        payload = resp.json()
        items = payload if isinstance(payload, list) else payload.get("games", [])
        out: list[dict[str, Any]] = []
        for g in items:
            out.append(
                {
                    "date": str(g.get("date", ""))[:10],
                    "league": "NHL",
                    "home_team": str(g.get("home_team", "")),
                    "away_team": str(g.get("away_team", "")),
                    "home_goals": g.get("home_goals", ""),
                    "away_goals": g.get("away_goals", ""),
                    "game_state": str(g.get("game_state", "FINAL")),
                }
            )
        return [r for r in out if r["date"] and r["home_team"] and r["away_team"]]

    # Domyślnie CSV (raw URL z GitHuba)
    lines = resp.text.splitlines()
    reader = csv.DictReader(lines)
    out = []
    for r in reader:
        home = r.get("home_team") or r.get("home") or ""
        away = r.get("away_team") or r.get("away") or ""
        d = (r.get("date") or r.get("game_date") or "")[:10]
        if not (d and home and away):
            continue
        out.append(
            {
                "date": d,
                "league": "NHL",
                "home_team": home.strip(),
                "away_team": away.strip(),
                "home_goals": r.get("home_goals", r.get("hg", "")),
                "away_goals": r.get("away_goals", r.get("ag", "")),
                "game_state": r.get("game_state", "FINAL") or "FINAL",
            }
        )
    return out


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


def _merge_history_by_year(rows: list[dict[str, Any]]) -> None:
    by_year: dict[int, list[dict[str, Any]]] = {}
    for r in rows:
        try:
            yr = int(str(r["date"])[:4])
        except (ValueError, TypeError):
            continue
        by_year.setdefault(yr, []).append(r)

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


def main() -> None:
    MATCHES_DIR.mkdir(parents=True, exist_ok=True)
    today = date.today()
    today_str = today.isoformat()
    all_finished: list[dict[str, Any]] = []

    # 1. NHL z GitHuba (jeśli podano NHL_GITHUB_URL), z fallbackiem na oficjalne API NHL
    nhl_loaded_from_github = False
    if NHL_GITHUB_URL:
        try:
            gh_rows = fetch_nhl_from_github(NHL_GITHUB_URL)
            all_finished.extend(gh_rows)
            nhl_loaded_from_github = True
            print(f"[OK] NHL GitHub: {len(gh_rows)} rekordów")
        except Exception as exc:
            print(f"[WARN] NHL GitHub fallback -> API: {exc}")

    if not nhl_loaded_from_github:
        for offset in range(7, -1, -1):
            d = today - timedelta(days=offset)
            d_str = d.isoformat()
            try:
                finished_nhl, _ = fetch_nhl_day(d_str)
                all_finished.extend(finished_nhl)
            except Exception as exc:
                print(f"[WARN] NHL {d_str}: {exc}")

    # 2. Ligi europejskie z BetExplorer
    scraped_leagues: set[str] = set()
    for league, url in BETEXPLORER_URLS.items():
        if not url:
            continue
        try:
            eu_rows = fetch_betexplorer_league(league, url)
            all_finished.extend(eu_rows)
            scraped_leagues.add(league)
            print(f"[OK] BetExplorer {league}: {len(eu_rows)} meczów")
        except Exception as exc:
            print(f"[WARN] BetExplorer {league}: {exc}")

    if all_finished:
        _merge_history_by_year(all_finished)

    # 3. Aktualizacja daily_matches.csv: zachowujemy ręczne ligi, których nie scraperowaliśmy
    preserved_manual = [
        r for r in _load_existing(DAILY_PATH)
        if str(r.get("league", "")).strip().upper() != "NHL"
        and str(r.get("league", "")).strip() not in scraped_leagues
    ]
    nhl_today: list[dict[str, Any]] = []
    try:
        fin_n, up_n = fetch_nhl_day(today_str)
        nhl_today = up_n + fin_n
    except Exception as exc:
        print(f"[WARN] NHL daily {today_str}: {exc}")

    merged_daily = preserved_manual + nhl_today
    if merged_daily:
        _save_rows(DAILY_PATH, merged_daily)
        print(f"[OK] {DAILY_PATH.name}: {len(merged_daily)} meczów")


if __name__ == "__main__":
    main()
