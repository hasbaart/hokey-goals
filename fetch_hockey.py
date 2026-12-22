from __future__ import annotations

import csv
import os
import re
import time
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

NHL_TEAMS = [
    "ANA", "BOS", "BUF", "CGY", "CAR", "CHI", "COL", "CBJ",
    "DAL", "DET", "EDM", "FLA", "LAK", "MIN", "MTL", "NSH",
    "NJD", "NYI", "NYR", "OTT", "PHI", "PIT", "SJS", "SEA",
    "STL", "TBL", "TOR", "UTA", "VAN", "VGK", "WSH", "WPG",
]

LEAGUE_MAP: dict[str, str] = {
    "nhl": "NHL",
    "extraliga": "Czechy 1",
    "1. liga": "Czechy 2",
    "tipos extraliga": "Slowacja 1",
    "shl": "Slowacja 2",
    "liiga": "Finlandia 1",
    "mestis": "Finlandia 2",
    "national league": "Szwajcaria",
    "del": "Niemcy",
    "ice hockey league": "Austria",
    "icehl": "Austria",
    "metal ligaen": "Dania",
    "phl": "Polska",
    "thl": "Polska",
    "ligue magnus": "Francja",
    "italian hockey league": "Wlochy",
    "pro hokey ligasy": "Kazachstan",
    "ehl": "Norwegia",
    "fjordkraft-ligaen": "Norwegia",
}

BETEXPLORER_URLS: dict[str, str] = {
    "Austria": os.environ.get("BE_URL_AUSTRIA", "").strip(),
    "Czechy 1": os.environ.get("BE_URL_CZECHY_1", "").strip(),
    "Czechy 2": os.environ.get("BE_URL_CZECHY_2", "").strip(),
    "Dania": os.environ.get("BE_URL_DANIA", "").strip(),
    "Finlandia 1": os.environ.get("BE_URL_FINLANDIA_1", "").strip(),
    "Finlandia 2": os.environ.get("BE_URL_FINLANDIA_2", "").strip(),
    "Francja": os.environ.get("BE_URL_FRANCJA", "").strip(),
    "Kazachstan": os.environ.get("BE_URL_KAZACHSTAN", "").strip(),
    "Niemcy": os.environ.get("BE_URL_NIEMCY", "").strip(),
    "Norwegia": os.environ.get("BE_URL_NORWEGIA", "").strip(),
    "Polska": os.environ.get("BE_URL_POLSKA", "").strip(),
    "Slowacja 1": os.environ.get("BE_URL_SLOWACJA_1", "").strip(),
    "Slowacja 2": os.environ.get("BE_URL_SLOWACJA_2", "").strip(),
    "Szwajcaria": os.environ.get("BE_URL_SZWAJCARIA", "").strip(),
    "Wlochy": os.environ.get("BE_URL_WLOCHY", "").strip(),
}

TODAY_EU_MATCHES: list[dict[str, Any]] = [
    {"date": "2026-12-22", "league": "Austria", "home_team": "Graz", "away_team": "Valpusteria", "home_goals": "", "away_goals": "", "game_state": "NS"},
    {"date": "2026-12-22", "league": "Austria", "home_team": "Black Wings Linz", "away_team": "Milano", "home_goals": "", "away_goals": "", "game_state": "NS"},
    {"date": "2026-12-22", "league": "Austria", "home_team": "HK Olimpija", "away_team": "Vienna", "home_goals": "", "away_goals": "", "game_state": "NS"},
    {"date": "2026-12-22", "league": "Austria", "home_team": "Innsbruck", "away_team": "Ferencvaros", "home_goals": "", "away_goals": "", "game_state": "NS"},
    {"date": "2026-12-22", "league": "Austria", "home_team": "Villach", "away_team": "Fehervar AV19", "home_goals": "", "away_goals": "", "game_state": "NS"},
    {"date": "2026-12-22", "league": "Austria", "home_team": "Vorarlberg", "away_team": "Bolzano", "home_goals": "", "away_goals": "", "game_state": "NS"},
    {"date": "2026-12-22", "league": "Czechy 1", "home_team": "Czeskie Budziejowice", "away_team": "Olomuniec", "home_goals": "", "away_goals": "", "game_state": "NS"},
    {"date": "2026-12-22", "league": "Czechy 1", "home_team": "Vitkovice", "away_team": "Litwinow", "home_goals": "", "away_goals": "", "game_state": "NS"},
    {"date": "2026-12-22", "league": "Czechy 1", "home_team": "Kometa Brno", "away_team": "Mountfield HK", "home_goals": "", "away_goals": "", "game_state": "NS"},
    {"date": "2026-12-22", "league": "Czechy 1", "home_team": "Liberec", "away_team": "Kladno", "home_goals": "", "away_goals": "", "game_state": "NS"},
    {"date": "2026-12-22", "league": "Czechy 1", "home_team": "Pardubice", "away_team": "Karlowe Wary", "home_goals": "", "away_goals": "", "game_state": "NS"},
    {"date": "2026-12-22", "league": "Czechy 1", "home_team": "Sparta Praga", "away_team": "Mlada Boleslaw", "home_goals": "", "away_goals": "", "game_state": "NS"},
    {"date": "2026-12-22", "league": "Dania", "home_team": "Frederikshavn", "away_team": "Sonderjyske", "home_goals": "", "away_goals": "", "game_state": "NS"},
    {"date": "2026-12-22", "league": "Dania", "home_team": "Rungsted", "away_team": "Aalborg", "home_goals": "", "away_goals": "", "game_state": "NS"},
    {"date": "2026-12-22", "league": "Polska", "home_team": "Comarch Cracovia", "away_team": "Unia Oswiecim", "home_goals": "", "away_goals": "", "game_state": "NS"},
    {"date": "2026-12-22", "league": "Polska", "home_team": "GKS Katowice", "away_team": "GKS Tychy", "home_goals": "", "away_goals": "", "game_state": "NS"},
    {"date": "2026-12-22", "league": "Polska", "home_team": "KH Energa Torun", "away_team": "Podhale", "home_goals": "", "away_goals": "", "game_state": "NS"},
    {"date": "2026-12-22", "league": "Polska", "home_team": "JKH GKS", "away_team": "Polonia Bytom", "home_goals": "", "away_goals": "", "game_state": "NS"},
    {"date": "2026-12-22", "league": "Slowacja 1", "home_team": "Michalovce", "away_team": "Spisska Nova Ves", "home_goals": "", "away_goals": "", "game_state": "NS"},
    {"date": "2026-12-22", "league": "Slowacja 1", "home_team": "B. Bystrica", "away_team": "Nitra", "home_goals": "", "away_goals": "", "game_state": "NS"},
    {"date": "2026-12-22", "league": "Slowacja 1", "home_team": "Zilina", "away_team": "Slovan Bratyslawa", "home_goals": "", "away_goals": "", "game_state": "NS"},
    {"date": "2026-12-22", "league": "Slowacja 1", "home_team": "L. Mikulas", "away_team": "Kosice", "home_goals": "", "away_goals": "", "game_state": "NS"},
    {"date": "2026-12-22", "league": "Slowacja 1", "home_team": "Zvolen", "away_team": "Trencin", "home_goals": "", "away_goals": "", "game_state": "NS"},
    {"date": "2026-12-22", "league": "Szwajcaria", "home_team": "Ajoie", "away_team": "Rapperswil-Jona", "home_goals": "", "away_goals": "", "game_state": "NS"},
    {"date": "2026-12-22", "league": "Szwajcaria", "home_team": "Davos", "away_team": "Biel", "home_goals": "", "away_goals": "", "game_state": "NS"},
    {"date": "2026-12-22", "league": "Szwajcaria", "home_team": "Kloten", "away_team": "Zurich", "home_goals": "", "away_goals": "", "game_state": "NS"},
    {"date": "2026-12-22", "league": "Szwajcaria", "home_team": "Lugano", "away_team": "Ambri-Piotta", "home_goals": "", "away_goals": "", "game_state": "NS"},
    {"date": "2026-12-22", "league": "Szwajcaria", "home_team": "Zug", "away_team": "Bern", "home_goals": "", "away_goals": "", "game_state": "NS"},
]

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


def _canonical_league(raw_league: str) -> str:
    key = " ".join(str(raw_league or "").strip().lower().split())
    return LEAGUE_MAP.get(key, str(raw_league or "").strip())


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


def _parse_years_env() -> list[int]:
    raw = os.environ.get("HISTORY_YEARS", "").strip()
    if not raw:
        return []
    out: list[int] = []
    for part in raw.split(","):
        p = part.strip()
        if p.isdigit():
            out.append(int(p))
    return sorted(set(out))


def _season_url(base_url: str, start_year: int) -> str:
    clean = base_url.rstrip("/")
    if clean.endswith("/results"):
        base = clean[: -len("/results")]
    else:
        base = clean
    return f"{base}-{start_year}-{start_year + 1}/results/"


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
        date_cell = tr.select_one("th.h-text-left, td.table-main__date")
        if date_cell:
            parsed = _parse_date_token(date_cell.get_text(" ", strip=True), fallback_year)
            if parsed:
                current_date = parsed

        cells = [c.get_text(" ", strip=True) for c in tr.find_all(["td", "th"])]
        if len(cells) < 3:
            continue

        match_text = " ".join(cells)
        score_match = re.search(r"\b(\d{1,2})\s*[:\-]\s*(\d{1,2})\b", match_text)
        if not score_match:
            continue

        home_goals, away_goals = score_match.group(1), score_match.group(2)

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
            d = str(g.get("date", ""))[:10]
            home = str(g.get("home_team", "")).strip()
            away = str(g.get("away_team", "")).strip()
            if not (d and home and away):
                continue
            out.append(
                {
                    "date": d,
                    "league": "NHL",
                    "home_team": home,
                    "away_team": away,
                    "home_goals": g.get("home_goals", ""),
                    "away_goals": g.get("away_goals", ""),
                    "game_state": str(g.get("game_state", "FINAL")),
                }
            )
        return out

    reader = csv.DictReader(resp.text.splitlines())
    out = []
    for r in reader:
        home = (r.get("home_team") or r.get("home") or "").strip()
        away = (r.get("away_team") or r.get("away") or "").strip()
        d = (r.get("date") or r.get("game_date") or "")[:10]
        if not (d and home and away):
            continue
        out.append(
            {
                "date": d,
                "league": "NHL",
                "home_team": home,
                "away_team": away,
                "home_goals": r.get("home_goals", r.get("hg", "")),
                "away_goals": r.get("away_goals", r.get("ag", "")),
                "game_state": (r.get("game_state") or "FINAL").strip(),
            }
        )
    return out


def fetch_nhl_season_backfill(seasons: list[str]) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    seen: set[tuple[str, str, str]] = set()

    for season in seasons:
        for team in NHL_TEAMS:
            url = f"https://api-web.nhle.com/v1/club-schedule-season/{team}/{season}"
            try:
                resp = requests.get(url, headers=HEADERS, timeout=25)
                if resp.status_code == 404:
                    continue
                resp.raise_for_status()
                payload = resp.json()
            except Exception as exc:
                print(f"[WARN] NHL backfill {team} {season}: {exc}")
                continue

            for g in payload.get("games", []):
                if g.get("gameType") not in (2, 3):
                    continue
                state = str(g.get("gameState", ""))
                if state not in {"FINAL", "OFF"}:
                    continue
                d = str(g.get("gameDate", ""))[:10]
                home_obj = g.get("homeTeam") or {}
                away_obj = g.get("awayTeam") or {}
                home = _team_name(home_obj)
                away = _team_name(away_obj)
                key = (d, home, away)
                if not (d and home and away) or key in seen:
                    continue
                seen.add(key)
                rows.append(
                    {
                        "date": d,
                        "league": "NHL",
                        "home_team": home,
                        "away_team": away,
                        "home_goals": home_obj.get("score", ""),
                        "away_goals": away_obj.get("score", ""),
                        "game_state": "FINAL",
                    }
                )
            time.sleep(0.05)

    return rows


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
            (
                r.get("date", ""),
                _canonical_league(r.get("league", "")),
                r.get("home_team", ""),
                r.get("away_team", ""),
            ): {**r, "league": _canonical_league(r.get("league", ""))}
            for r in _load_existing(path)
        }
        for r in new_rows:
            lg = _canonical_league(r.get("league", ""))
            row = {**r, "league": lg}
            key = (row["date"], lg, row["home_team"], row["away_team"])
            existing[key] = row
        merged = sorted(existing.values(), key=lambda x: (x["date"], x["league"], x["home_team"]))
        _save_rows(path, merged)
        print(f"[OK] {path.name}: {len(merged)} meczów")


def main() -> None:
    MATCHES_DIR.mkdir(parents=True, exist_ok=True)
    today = date.today()
    today_str = today.isoformat()
    history_years = _parse_years_env()
    all_finished: list[dict[str, Any]] = []

    # 0. Opcjonalny pełny backfill sezonów NHL z oficjalnego API
    nhl_seasons = [s.strip() for s in os.environ.get("NHL_BACKFILL_SEASONS", "").split(",") if s.strip()]
    if nhl_seasons:
        backfill_rows = fetch_nhl_season_backfill(nhl_seasons)
        all_finished.extend(backfill_rows)
        print(f"[OK] NHL backfill ({','.join(nhl_seasons)}): {len(backfill_rows)} meczów")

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
        targets = [url] + [_season_url(url, yr) for yr in history_years]
        league_rows: list[dict[str, Any]] = []
        for target_url in targets:
            try:
                part = fetch_betexplorer_league(league, target_url)
                league_rows.extend(part)
            except Exception as exc:
                print(f"[WARN] BetExplorer {league} ({target_url}): {exc}")
        if league_rows:
            all_finished.extend(league_rows)
            scraped_leagues.add(league)
            print(f"[OK] BetExplorer {league}: {len(league_rows)} meczów")

    if all_finished:
        _merge_history_by_year(all_finished)

    # 3. Aktualizacja daily_matches.csv
    existing_daily = _load_existing(DAILY_PATH)
    preserved_manual = [
        {**r, "league": _canonical_league(r.get("league", ""))}
        for r in existing_daily
        if str(r.get("league", "")).strip().upper() != "NHL"
        and _canonical_league(r.get("league", "")) not in scraped_leagues
    ]
    if not preserved_manual:
        preserved_manual = TODAY_EU_MATCHES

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
