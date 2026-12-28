from __future__ import annotations

import csv
import os
import re
import time
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any

import pandas as pd
import requests
from bs4 import BeautifulSoup

ROOT = Path(__file__).resolve().parent
DATA_DIR = ROOT / "data"
MATCHES_DIR = DATA_DIR / "hockey"
DAILY_PATH = DATA_DIR / "daily_matches.csv"

MASTER_CSV_CANDIDATES = [
    DATA_DIR / "hockey_matches_europe_master.csv",
    ROOT / "hockey_matches_europe_master.csv",
]
REPO_XLSX_CANDIDATES = [
    DATA_DIR / "hockey_league_model_europe_repo.xlsx",
    ROOT / "hockey_league_model_europe_repo.xlsx",
]

NHL_SCORE_URL = "https://api-web.nhle.com/v1/score/{day}"
NHL_GITHUB_URL = os.environ.get("NHL_GITHUB_URL", "").strip()
FIXTURES_DAYS_AHEAD = int(os.environ.get("FIXTURES_DAYS_AHEAD", "7"))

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
    "shl": "Szwecja",
    "szwecja": "Szwecja",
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
    "Szwecja": os.environ.get("BE_URL_SZWECJA", "").strip(),
    "Szwajcaria": os.environ.get("BE_URL_SZWAJCARIA", "").strip(),
    "Wlochy": os.environ.get("BE_URL_WLOCHY", "").strip(),
}

FIELDS = ["date", "league", "home_team", "away_team", "home_goals", "away_goals", "game_state"]
MASTER_FIELDS = [
    "date", "league", "home_team", "away_team", "home_goals", "away_goals",
    "total_goals", "reg_total_goals", "finish_type", "game_state",
    "home_days_rest", "away_days_rest", "home_b2b", "away_b2b",
]
HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
    ),
    "Accept-Language": "en-US,en;q=0.9",
}


def _first_existing(candidates: list[Path]) -> Path | None:
    return next((p for p in candidates if p.exists()), None)


def _team_name(team_obj: dict[str, Any]) -> str:
    place = (team_obj.get("placeName") or {}).get("default", "")
    common = (team_obj.get("commonName") or {}).get("default", "")
    return f"{place} {common}".strip() or str(team_obj.get("abbrev", "Unknown"))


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
    return sorted({int(p.strip()) for p in raw.split(",") if p.strip().isdigit()})


def _season_url(base_url: str, start_year: int) -> str:
    clean = base_url.rstrip("/")
    base = clean[: -len("/results")] if clean.endswith("/results") else clean
    return f"{base}-{start_year}-{start_year + 1}/results/"


def _fixtures_url(results_url: str) -> str:
    clean = results_url.rstrip("/")
    if clean.endswith("/results"):
        return clean[: -len("/results")] + "/fixtures/"
    return clean + "/fixtures/"


def fetch_betexplorer_league(league: str, url: str, is_fixture: bool = False) -> list[dict[str, Any]]:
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
        if len(cells) < 2:
            continue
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

        score_match = re.search(r"\b(\d{1,2})\s*[:\-]\s*(\d{1,2})\b", " ".join(cells))
        if is_fixture:
            rows.append({
                "date": row_date, "league": league,
                "home_team": teams_pair[0], "away_team": teams_pair[1],
                "home_goals": "", "away_goals": "", "game_state": "NS",
            })
        elif score_match:
            rows.append({
                "date": row_date, "league": league,
                "home_team": teams_pair[0], "away_team": teams_pair[1],
                "home_goals": score_match.group(1), "away_goals": score_match.group(2),
                "game_state": "FINAL",
            })
    return rows


def fetch_nhl_from_github(url: str) -> list[dict[str, Any]]:
    resp = requests.get(url, headers=HEADERS, timeout=25)
    resp.raise_for_status()
    if url.lower().endswith(".json"):
        payload = resp.json()
        items = payload if isinstance(payload, list) else payload.get("games", [])
        return [
            {
                "date": str(g.get("date", ""))[:10], "league": "NHL",
                "home_team": str(g.get("home_team", "")).strip(),
                "away_team": str(g.get("away_team", "")).strip(),
                "home_goals": g.get("home_goals", ""), "away_goals": g.get("away_goals", ""),
                "game_state": str(g.get("game_state", "FINAL")),
            }
            for g in items if str(g.get("date", ""))[:10] and g.get("home_team") and g.get("away_team")
        ]
    reader = csv.DictReader(resp.text.splitlines())
    out = []
    for r in reader:
        home = (r.get("home_team") or r.get("home") or "").strip()
        away = (r.get("away_team") or r.get("away") or "").strip()
        d = (r.get("date") or r.get("game_date") or "")[:10]
        if d and home and away:
            out.append({
                "date": d, "league": "NHL", "home_team": home, "away_team": away,
                "home_goals": r.get("home_goals", r.get("hg", "")),
                "away_goals": r.get("away_goals", r.get("ag", "")),
                "game_state": (r.get("game_state") or "FINAL").strip(),
            })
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
                if g.get("gameType") not in (2, 3) or str(g.get("gameState", "")) not in {"FINAL", "OFF"}:
                    continue
                d = str(g.get("gameDate", ""))[:10]
                h_obj, a_obj = g.get("homeTeam") or {}, g.get("awayTeam") or {}
                home, away = _team_name(h_obj), _team_name(a_obj)
                if not (d and home and away) or (d, home, away) in seen:
                    continue
                seen.add((d, home, away))
                rows.append({
                    "date": d, "league": "NHL", "home_team": home, "away_team": away,
                    "home_goals": h_obj.get("score", ""), "away_goals": a_obj.get("score", ""),
                    "game_state": "FINAL",
                })
            time.sleep(0.05)
    return rows


def fetch_nhl_day(target_date: str) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    resp = requests.get(NHL_SCORE_URL.format(day=target_date), timeout=20)
    resp.raise_for_status()
    data = resp.json()
    finished, upcoming = [], []
    for g in data.get("games", []):
        h, a = g.get("homeTeam", {}), g.get("awayTeam", {})
        state = str(g.get("gameState", ""))
        row = {
            "date": target_date, "league": "NHL",
            "home_team": _team_name(h), "away_team": _team_name(a),
            "home_goals": h.get("score", ""), "away_goals": a.get("score", ""),
            "game_state": state,
        }
        (finished if state in {"FINAL", "OFF"} else upcoming).append(row)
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
            (r.get("date", ""), _canonical_league(r.get("league", "")), r.get("home_team", ""), r.get("away_team", "")): {
                **r, "league": _canonical_league(r.get("league", ""))
            }
            for r in _load_existing(path)
        }
        for r in new_rows:
            lg = _canonical_league(r.get("league", ""))
            row = {**r, "league": lg}
            existing[(row["date"], lg, row["home_team"], row["away_team"])] = row
        merged = sorted(existing.values(), key=lambda x: (x["date"], x["league"], x["home_team"]))
        _save_rows(path, merged)
        print(f"[OK] {path.name}: {len(merged)} meczów")


def _sync_master_csv_and_xlsx(rows: list[dict[str, Any]]) -> None:
    master_path = _first_existing(MASTER_CSV_CANDIDATES) or (DATA_DIR / "hockey_matches_europe_master.csv")
    base_df = pd.read_csv(master_path) if master_path.exists() else pd.DataFrame(columns=MASTER_FIELDS)
    new_df = pd.DataFrame(rows)
    if new_df.empty:
        return
    new_df["league"] = new_df["league"].map(_canonical_league)
    new_df["home_goals"] = pd.to_numeric(new_df["home_goals"], errors="coerce")
    new_df["away_goals"] = pd.to_numeric(new_df["away_goals"], errors="coerce")
    new_df = new_df.dropna(subset=["home_goals", "away_goals"])
    if new_df.empty:
        return
    new_df["home_goals"] = new_df["home_goals"].astype(int)
    new_df["away_goals"] = new_df["away_goals"].astype(int)
    new_df["total_goals"] = new_df["home_goals"] + new_df["away_goals"]
    new_df["reg_total_goals"] = new_df["total_goals"]
    new_df["finish_type"] = "REG"

    combined = pd.concat([base_df, new_df], ignore_index=True)
    combined["date"] = pd.to_datetime(combined["date"], errors="coerce").dt.strftime("%Y-%m-%d")
    combined = (
        combined.dropna(subset=["date", "league", "home_team", "away_team"])
        .sort_values(["date", "league", "home_team", "away_team"])
        .drop_duplicates(subset=["date", "league", "home_team", "away_team"], keep="last")
        .reset_index(drop=True)
    )

    last_seen: dict[tuple[str, str], pd.Timestamp] = {}
    rest_h, rest_a, b2b_h, b2b_a = [], [], [], []
    for _, r in combined.iterrows():
        lg, d_cur = str(r["league"]), pd.to_datetime(r["date"])
        kh, ka = (lg, str(r["home_team"])), (lg, str(r["away_team"]))
        dh = (d_cur - last_seen[kh]).days if kh in last_seen else None
        da = (d_cur - last_seen[ka]).days if ka in last_seen else None
        rest_h.append("" if dh is None else int(dh))
        rest_a.append("" if da is None else int(da))
        b2b_h.append("" if dh is None else int(dh <= 1))
        b2b_a.append("" if da is None else int(da <= 1))
        last_seen[kh] = d_cur
        last_seen[ka] = d_cur

    combined["home_days_rest"], combined["away_days_rest"] = rest_h, rest_a
    combined["home_b2b"], combined["away_b2b"] = b2b_h, b2b_a
    for col in MASTER_FIELDS:
        if col not in combined.columns:
            combined[col] = ""
    combined = combined[MASTER_FIELDS]
    master_path.parent.mkdir(parents=True, exist_ok=True)
    combined.to_csv(master_path, index=False)
    print(f"[OK] {master_path}: {len(combined)} rekordów")


def main() -> None:
    MATCHES_DIR.mkdir(parents=True, exist_ok=True)
    today = date.today()
    history_years = _parse_years_env()
    all_finished: list[dict[str, Any]] = []

    nhl_seasons = [s.strip() for s in os.environ.get("NHL_BACKFILL_SEASONS", "").split(",") if s.strip()]
    if nhl_seasons:
        all_finished.extend(fetch_nhl_season_backfill(nhl_seasons))

    nhl_loaded_from_github = False
    if NHL_GITHUB_URL:
        try:
            all_finished.extend(fetch_nhl_from_github(NHL_GITHUB_URL))
            nhl_loaded_from_github = True
        except Exception as exc:
            print(f"[WARN] NHL GitHub fallback -> API: {exc}")

    if not nhl_loaded_from_github:
        for offset in range(7, -1, -1):
            d_str = (today - timedelta(days=offset)).isoformat()
            try:
                fin_n, _ = fetch_nhl_day(d_str)
                all_finished.extend(fin_n)
            except Exception as exc:
                print(f"[WARN] NHL {d_str}: {exc}")

    scraped_leagues: set[str] = set()
    upcoming_eu: list[dict[str, Any]] = []
    max_ahead_str = (today + timedelta(days=FIXTURES_DAYS_AHEAD)).isoformat()

    for league, url in BETEXPLORER_URLS.items():
        if not url:
            continue
        targets = [url] + [_season_url(url, yr) for yr in history_years]
        league_rows: list[dict[str, Any]] = []
        for target_url in targets:
            try:
                league_rows.extend(fetch_betexplorer_league(league, target_url, is_fixture=False))
            except Exception as exc:
                print(f"[WARN] BetExplorer {league} ({target_url}): {exc}")
        if league_rows:
            all_finished.extend(league_rows)
            scraped_leagues.add(league)

        try:
            fx = fetch_betexplorer_league(league, _fixtures_url(url), is_fixture=True)
            upcoming_eu.extend([r for r in fx if today.isoformat() <= r["date"] <= max_ahead_str])
        except Exception as exc:
            print(f"[WARN] BetExplorer fixtures {league}: {exc}")

    if all_finished:
        _merge_history_by_year(all_finished)
        if os.environ.get("SYNC_MASTER_CSV", "0") == "1":
            _sync_master_csv_and_xlsx(all_finished)

    # Terminarz na 7 dni naprzód (NHL z API + Europa z fixtures / zachowane wpisy)
    nhl_window: list[dict[str, Any]] = []
    for offset in range(-1, FIXTURES_DAYS_AHEAD + 1):
        d_str = (today + timedelta(days=offset)).isoformat()
        try:
            fin_n, up_n = fetch_nhl_day(d_str)
            nhl_window.extend(up_n + fin_n)
        except Exception as exc:
            print(f"[WARN] NHL window {d_str}: {exc}")

    existing_daily = _load_existing(DAILY_PATH)
    preserved_eu = [
        {**r, "league": _canonical_league(r.get("league", ""))}
        for r in existing_daily
        if str(r.get("league", "")).strip().upper() != "NHL"
        and _canonical_league(r.get("league", "")) not in scraped_leagues
    ]

    by_key: dict[tuple[str, str, str, str], dict[str, Any]] = {}
    for r in preserved_eu + upcoming_eu + nhl_window:
        lg = _canonical_league(r.get("league", ""))
        key = (str(r.get("date", "")), lg, str(r.get("home_team", "")), str(r.get("away_team", "")))
        by_key[key] = {**r, "league": lg}

    merged_daily = sorted(by_key.values(), key=lambda x: (x["date"], x["league"], x["home_team"]))
    if merged_daily:
        _save_rows(DAILY_PATH, merged_daily)
        print(f"[OK] {DAILY_PATH.name}: {len(merged_daily)} meczów (okno do {max_ahead_str})")


if __name__ == "__main__":
    main()
