from __future__ import annotations

import csv
import math
import unicodedata
from datetime import datetime, timedelta
from pathlib import Path

import pandas as pd
import requests
import streamlit as st

ROOT = Path(__file__).resolve().parent
DATA_DIR = ROOT / "data"
MATCHES_DIR = DATA_DIR / "hockey"
DAILY_PATH = DATA_DIR / "daily_matches.csv"
REGISTRY_PATH = DATA_DIR / "leagues_registry.csv"
RESULTS_LOG_PATH = DATA_DIR / "results_log.csv"

MASTER_CSV_CANDIDATES = [
    DATA_DIR / "hockey_matches_europe_master.csv",
    ROOT / "hockey_matches_europe_master.csv",
]
REPO_XLSX_CANDIDATES = [
    DATA_DIR / "hockey_league_model_europe_repo.xlsx",
    ROOT / "hockey_league_model_europe_repo.xlsx",
]

NHL_ABBREV_MAP: dict[str, str] = {
    "ANA": "Anaheim Ducks", "ARI": "Arizona Coyotes", "BOS": "Boston Bruins", "BUF": "Buffalo Sabres",
    "CGY": "Calgary Flames", "CAR": "Carolina Hurricanes", "CHI": "Chicago Blackhawks", "COL": "Colorado Avalanche",
    "CBJ": "Columbus Blue Jackets", "DAL": "Dallas Stars", "DET": "Detroit Red Wings", "EDM": "Edmonton Oilers",
    "FLA": "Florida Panthers", "LAK": "Los Angeles Kings", "MIN": "Minnesota Wild", "MTL": "Montreal Canadiens",
    "NSH": "Nashville Predators", "NJD": "New Jersey Devils", "NYI": "New York Islanders", "NYR": "New York Rangers",
    "OTT": "Ottawa Senators", "PHI": "Philadelphia Flyers", "PIT": "Pittsburgh Penguins", "SJS": "San Jose Sharks",
    "SEA": "Seattle Kraken", "STL": "St. Louis Blues", "TBL": "Tampa Bay Lightning", "TOR": "Toronto Maple Leafs",
    "UTA": "Utah Hockey Club", "VAN": "Vancouver Canucks", "VGK": "Vegas Golden Knights", "WSH": "Washington Capitals",
    "WPG": "Winnipeg Jets",
}

TEAM_DISPLAY_ALIASES: dict[str, str] = {
    "tampa bay": "Tampa Bay Lightning",
    "st. louis": "St. Louis Blues",
    "st louis": "St. Louis Blues",
    "columbus": "Columbus Blue Jackets",
    "montreal": "Montreal Canadiens",
}

LEAGUE_ALIASES: dict[str, str] = {
    "czechy": "Czechy 1", "czechy 1": "Czechy 1", "extraliga": "Czechy 1", "tipsport extraliga": "Czechy 1",
    "czechy 2": "Czechy 2", "1. liga": "Czechy 2", "chance liga": "Czechy 2",
    "slowacja": "Slowacja 1", "słowacja": "Slowacja 1", "slowacja 1": "Slowacja 1", "tipos extraliga": "Slowacja 1",
    "tipsport liga": "Slowacja 1", "slowacja 2": "Slowacja 2",
    "shl": "Szwecja", "szwecja": "Szwecja",
    "finlandia": "Finlandia 1", "finlandia 1": "Finlandia 1", "liiga": "Finlandia 1",
    "finlandia 2": "Finlandia 2", "mestis": "Finlandia 2",
    "szwajcaria": "Szwajcaria", "national league": "Szwajcaria",
    "niemcy": "Niemcy", "del": "Niemcy",
    "austria": "Austria", "ice hockey league": "Austria", "icehl": "Austria",
    "dania": "Dania", "metal ligaen": "Dania",
    "norwegia": "Norwegia", "ehl": "Norwegia",
    "polska": "Polska", "thl": "Polska", "tauron hokej liga": "Polska",
    "francja": "Francja", "ligue magnus": "Francja",
    "wlochy": "Wlochy", "ihl": "Wlochy",
    "kazachstan": "Kazachstan", "pro hokey ligasy": "Kazachstan",
    "nhl": "NHL",
}


def _first_existing(candidates: list[Path]) -> Path | None:
    return next((p for p in candidates if p.exists()), None)


def _strip_accents(text: str) -> str:
    norm = unicodedata.normalize("NFKD", text)
    return "".join(ch for ch in norm if not unicodedata.combining(ch))


def _norm_league(name: str) -> str:
    raw = " ".join(_strip_accents(str(name or "").strip().lower()).split())
    return LEAGUE_ALIASES.get(raw, str(name or "").strip())


def display_team_name(name: str) -> str:
    raw = " ".join(str(name or "").strip().split())
    if not raw:
        return ""
    upper = raw.upper()
    if upper in NHL_ABBREV_MAP:
        return NHL_ABBREV_MAP[upper]
    key = _strip_accents(raw.lower())
    return TEAM_DISPLAY_ALIASES.get(key, raw)


def _norm_team(name: str) -> str:
    return " ".join(_strip_accents(display_team_name(name).lower()).split())


def _season_start_year(dt: pd.Timestamp) -> int:
    return dt.year if dt.month >= 7 else dt.year - 1


def _normalize_matches_df(df: pd.DataFrame) -> pd.DataFrame:
    if df.empty:
        return df
    out = df.copy()
    out["date_dt"] = pd.to_datetime(out["date"], errors="coerce")
    out["home_goals_num"] = pd.to_numeric(out["home_goals"], errors="coerce")
    out["away_goals_num"] = pd.to_numeric(out["away_goals"], errors="coerce")
    out["total_goals"] = (
        pd.to_numeric(out["total_goals"], errors="coerce")
        if "total_goals" in out.columns
        else out["home_goals_num"] + out["away_goals_num"]
    ).fillna(out["home_goals_num"] + out["away_goals_num"])
    out["finish_type"] = (
        out["finish_type"].fillna("REG").astype(str).str.upper() if "finish_type" in out.columns else "REG"
    )
    if "reg_total_goals" in out.columns:
        out["reg_total_goals"] = pd.to_numeric(out["reg_total_goals"], errors="coerce").fillna(out["total_goals"])
    else:
        ot_so = out["finish_type"].isin(["OT", "SO"])
        out["reg_total_goals"] = (out["total_goals"] - 1).clip(lower=0).where(ot_so, out["total_goals"])
    out["league_canon"] = out["league"].map(_norm_league)
    out["home_display"] = out["home_team"].map(display_team_name)
    out["away_display"] = out["away_team"].map(display_team_name)
    out["home_norm"] = out["home_team"].map(_norm_team)
    out["away_norm"] = out["away_team"].map(_norm_team)
    out = out.dropna(subset=["date_dt"]).sort_values("date_dt")
    out["season_key"] = out["date_dt"].map(_season_start_year)
    return out


@st.cache_data(ttl=3600)
def load_registry() -> pd.DataFrame:
    if not REGISTRY_PATH.exists():
        return pd.DataFrame(columns=["league", "league_canon"])
    df = pd.read_csv(REGISTRY_PATH)
    if "league" in df.columns:
        df["league_canon"] = df["league"].map(_norm_league)
    return df


@st.cache_data(ttl=3600)
def load_history(years: tuple[int, ...] = (2022, 2023, 2024, 2025, 2026)) -> pd.DataFrame:
    frames: list[pd.DataFrame] = []
    master_csv = _first_existing(MASTER_CSV_CANDIDATES)
    if master_csv:
        frames.append(pd.read_csv(master_csv, low_memory=False))
    if MATCHES_DIR.exists():
        for y in years:
            p = MATCHES_DIR / f"hockey_matches_{y}.csv"
            if p.exists():
                frames.append(pd.read_csv(p, low_memory=False))
    if not frames:
        repo_xlsx = _first_existing(REPO_XLSX_CANDIDATES)
        if repo_xlsx:
            try:
                frames.append(pd.read_excel(repo_xlsx, sheet_name="Mecze"))
            except Exception:
                pass
    if not frames:
        return pd.DataFrame()
    norm = _normalize_matches_df(pd.concat(frames, ignore_index=True))
    norm["date_key"] = norm["date_dt"].dt.strftime("%Y-%m-%d")
    return norm.drop_duplicates(subset=["date_key", "league_canon", "home_norm", "away_norm"], keep="first").reset_index(drop=True)


@st.cache_data(ttl=3600)
def load_repo_workbook_sheets() -> dict[str, pd.DataFrame]:
    repo_xlsx = _first_existing(REPO_XLSX_CANDIDATES)
    if not repo_xlsx:
        return {}
    try:
        xl = pd.ExcelFile(repo_xlsx)
    except Exception:
        return {}
    wanted = [s for s in ("Podsumowanie_Lig", "Audyt_Szwecja", "Dzis_28_12_Analiza", "Tabela_Szwecja") if s in xl.sheet_names]
    return {name: xl.parse(name) for name in wanted}


@st.cache_data(ttl=300)
def load_daily() -> pd.DataFrame:
    if not DAILY_PATH.exists():
        return pd.DataFrame(columns=["date", "league", "league_canon", "home_team", "away_team", "game_state"])
    df = pd.read_csv(DAILY_PATH, low_memory=False)
    if "league" in df.columns:
        df["league_canon"] = df["league"].map(_norm_league)
    return df


@st.cache_data(ttl=900)
def fetch_nhl_window_live(start_date_str: str, days_ahead: int = 7) -> pd.DataFrame:
    start_dt = datetime.strptime(start_date_str, "%Y-%m-%d").date()
    rows: list[dict[str, object]] = []
    for offset in range(days_ahead + 1):
        d_str = (start_dt + timedelta(days=offset)).isoformat()
        try:
            resp = requests.get(f"https://api-web.nhle.com/v1/score/{d_str}", timeout=10)
            resp.raise_for_status()
            data = resp.json()
        except Exception:
            continue
        for g in data.get("games", []):
            h, a = g.get("homeTeam") or {}, g.get("awayTeam") or {}
            hn = f"{(h.get('placeName') or {}).get('default','')} {(h.get('commonName') or {}).get('default','')}".strip() or str(h.get("abbrev", ""))
            an = f"{(a.get('placeName') or {}).get('default','')} {(a.get('commonName') or {}).get('default','')}".strip() or str(a.get("abbrev", ""))
            if hn and an:
                rows.append({
                    "date": d_str, "league": "NHL", "league_canon": "NHL",
                    "home_team": hn, "away_team": an,
                    "home_goals": h.get("score", ""), "away_goals": a.get("score", ""),
                    "game_state": str(g.get("gameState") or "FUT"),
                })
    return pd.DataFrame(rows)


def _goals_series(df: pd.DataFrame, settlement: str = "REG") -> pd.Series:
    total = pd.to_numeric(df.get("total_goals"), errors="coerce")
    if total is None or total.isna().all():
        total = pd.to_numeric(df["home_goals_num"], errors="coerce") + pd.to_numeric(df["away_goals_num"], errors="coerce")
    if settlement == "FT":
        return total
    if "reg_total_goals" in df.columns:
        reg = pd.to_numeric(df["reg_total_goals"], errors="coerce")
        if not reg.isna().all():
            return reg.fillna(total)
    finish = df.get("finish_type", pd.Series("REG", index=df.index)).astype(str).str.upper()
    return (total - 1).clip(lower=0).where(finish.isin(["OT", "SO"]), total)


def _calc_gf_ga_total(sub: pd.DataFrame, tn: str, settlement: str = "REG"):
    if sub.empty:
        return None, None, None, 0
    goals = _goals_series(sub, settlement=settlement)
    totals_ft = pd.to_numeric(sub["total_goals"], errors="coerce").fillna(sub["home_goals_num"] + sub["away_goals_num"])
    gf, ga, tot_list = [], [], []
    for idx, row in sub.iterrows():
        hg, ag = float(row["home_goals_num"]), float(row["away_goals_num"])
        ft, g_set = float(totals_ft.loc[idx]), float(goals.loc[idx])
        scale = (g_set / ft) if (settlement == "REG" and ft > 0 and g_set != ft) else 1.0
        if row["home_norm"] == tn:
            gf.append(hg * scale); ga.append(ag * scale)
        else:
            gf.append(ag * scale); ga.append(hg * scale)
        tot_list.append(g_set)
    n = len(tot_list)
    return sum(gf) / n, sum(ga) / n, sum(tot_list) / n, n


def league_baseline_team_goals(league_hist: pd.DataFrame, fallback_team_avg: float = 3.05, settlement: str = "REG") -> float:
    if league_hist.empty:
        return fallback_team_avg
    valid = league_hist.dropna(subset=["home_goals_num", "away_goals_num"])
    return fallback_team_avg if valid.empty else max(1.5, float(_goals_series(valid, settlement=settlement).mean()) / 2.0)


def shrink_to_league(val: float | None, n: int, league_team_avg: float, prior_strength: float = 10.0) -> float:
    if val is None or n <= 0:
        return league_team_avg
    w = n / (n + prior_strength)
    return w * val + (1.0 - w) * league_team_avg


def league_last_n_stats(league_hist: pd.DataFrame, team: str, last_n: int = 10, settlement: str = "REG"):
    if league_hist.empty or not team:
        return None, None, None, 0
    tn = _norm_team(team)
    valid = league_hist[(league_hist["home_norm"] == tn) | (league_hist["away_norm"] == tn)].dropna(subset=["home_goals_num", "away_goals_num"])
    return (None, None, None, 0) if valid.empty else _calc_gf_ga_total(valid.tail(last_n), tn, settlement=settlement)


def venue_split_stats(league_hist: pd.DataFrame, team: str, side: str, match_date_str: str, last_n: int = 10, settlement: str = "REG"):
    empty = (None, None, None, 0)
    if league_hist.empty or not team:
        return {"season": empty, "last_n": empty}
    tn = _norm_team(team)
    try:
        season_yr = _season_start_year(pd.to_datetime(match_date_str))
    except Exception:
        season_yr = _season_start_year(pd.Timestamp.today())
    valid = league_hist.dropna(subset=["home_goals_num", "away_goals_num"])
    side_df = valid[valid["home_norm"] == tn] if side == "home" else valid[valid["away_norm"] == tn]
    if side_df.empty:
        return {"season": empty, "last_n": empty}
    season_df = side_df[side_df["season_key"] == season_yr]
    if season_df.empty:
        season_df = side_df
    return {"season": _calc_gf_ga_total(season_df, tn, settlement=settlement), "last_n": _calc_gf_ga_total(side_df.tail(last_n), tn, settlement=settlement)}


def team_rest_days(league_hist: pd.DataFrame, team: str, match_date_str: str) -> tuple[int | None, bool]:
    if league_hist.empty or not team:
        return None, False
    try:
        target = pd.to_datetime(match_date_str)
    except Exception:
        target = pd.Timestamp.today().normalize()
    tn = _norm_team(team)
    sub = league_hist[((league_hist["home_norm"] == tn) | (league_hist["away_norm"] == tn)) & (league_hist["date_dt"] < target)]
    if sub.empty:
        return None, False
    days = int((target.normalize() - sub["date_dt"].max().normalize()).days)
    return days, days <= 1


def h2h_at_home_summary(source_hist: pd.DataFrame, home: str, away: str, limit: int = 10, settlement: str = "REG"):
    empty_stats = {"games": 0, "avg_total": None, "home_gf_avg": None, "away_gf_avg": None, "goals_seq": ""}
    if source_hist.empty or not home or not away:
        return empty_stats, pd.DataFrame(), "brak"
    hn, an = _norm_team(home), _norm_team(away)
    sub = source_hist[(source_hist["home_norm"] == hn) & (source_hist["away_norm"] == an)].dropna(subset=["home_goals_num", "away_goals_num"]).tail(limit)
    scope = "u gospodarza (H2H)"
    if sub.empty:
        mask = ((source_hist["home_norm"] == hn) & (source_hist["away_norm"] == an)) | ((source_hist["home_norm"] == an) & (source_hist["away_norm"] == hn))
        sub = source_hist.loc[mask].dropna(subset=["home_goals_num", "away_goals_num"]).tail(limit)
        scope = "dom + wyjazd (fallback H2H)"
    if sub.empty:
        return empty_stats, pd.DataFrame(), "brak"
    goals_s = _goals_series(sub, settlement=settlement)
    totals, h_goals, a_goals, seq_items = [], [], [], []
    for idx, r in sub.iterrows():
        hg, ag = float(r["home_goals_num"]), float(r["away_goals_num"])
        tot = float(goals_s.loc[idx])
        fin = str(r.get("finish_type", "REG")).upper()
        tag = f" ({fin})" if fin in ("OT", "SO") else ""
        totals.append(tot)
        seq_items.append(f"{int(hg)}:{int(ag)} [{int(tot)}{tag}]")
        if r["home_norm"] == hn:
            h_goals.append(hg); a_goals.append(ag)
        else:
            h_goals.append(ag); a_goals.append(hg)
    n = len(totals)
    stats = {"games": n, "avg_total": sum(totals) / n, "home_gf_avg": sum(h_goals) / n, "away_gf_avg": sum(a_goals) / n, "goals_seq": "  •  ".join(reversed(seq_items))}
    view = pd.DataFrame({
        "date": sub["date"], "home_team": sub["home_display"], "away_team": sub["away_display"],
        "wynik_ft": [f"{int(hg)}:{int(ag)}" for hg, ag in zip(sub["home_goals_num"], sub["away_goals_num"])],
        "finish": sub["finish_type"], "suma_rozl": goals_s.astype(int),
    }).iloc[::-1]
    return stats, view, scope


def over_clearance_stats_reg(df: pd.DataFrame, team: str | None = None, line: float = 4.5, last_n: int | None = 15, settlement: str = "REG"):
    empty = {"n": 0, "over_n": 0, "exact_n": 0, "clear_n": 0, "ot_trap_n": 0, "over_pct": 0.0, "bare_share_pct": 0.0, "quality_idx": 0.0}
    if df.empty:
        return empty
    sub = df.copy()
    if team:
        tn = _norm_team(team)
        sub = sub[(sub["home_norm"] == tn) | (sub["away_norm"] == tn)]
    sub = sub.dropna(subset=["home_goals_num", "away_goals_num"]).sort_values("date_dt")
    if last_n:
        sub = sub.tail(last_n)
    if sub.empty:
        return empty
    totals_ft = pd.to_numeric(sub["total_goals"], errors="coerce").fillna(sub["home_goals_num"] + sub["away_goals_num"])
    goals = _goals_series(sub, settlement=settlement)
    finish = sub.get("finish_type", pd.Series("REG", index=sub.index)).astype(str).str.upper()
    exact_val = math.floor(line) + 1
    over_mask, exact_mask, clear_mask = goals > line, goals == exact_val, goals > exact_val
    ot_trap_mask = finish.isin(["OT", "SO"]) & (goals <= line) & (totals_ft > line)
    n, over_n, exact_n, clear_n = len(sub), int(over_mask.sum()), int(exact_mask.sum()), int(clear_mask.sum())
    excess = (goals[clear_mask] - exact_val).clip(lower=0.0)
    weighted_hits = exact_n * 0.65 + float((1.25 + 0.15 * excess).sum())
    return {
        "n": n, "over_n": over_n, "exact_n": exact_n, "clear_n": clear_n, "ot_trap_n": int(ot_trap_mask.sum()),
        "over_pct": over_n / n * 100.0, "bare_share_pct": (exact_n / over_n * 100.0) if over_n else 0.0,
        "quality_idx": weighted_hits / n * 100.0,
    }


def poisson_over_prob(lam: float, line: float) -> float:
    total_lam = max(0.2, lam)
    cutoff = math.floor(line)
    cdf = sum(math.exp(-total_lam) * (total_lam**k) / math.factorial(k) for k in range(cutoff + 1))
    return max(0.0, min(1.0, 1.0 - cdf))


def build_top10_over45(hist: pd.DataFrame, daily: pd.DataFrame, target_date: str, settlement: str, prior_strength: float, h2h_weight: float, base_odds: float) -> pd.DataFrame:
    if daily.empty:
        return pd.DataFrame()
    df_d = daily.copy()
    df_d["date_str"] = pd.to_datetime(df_d["date"], errors="coerce").dt.strftime("%Y-%m-%d")
    sub = df_d[(df_d["date_str"] == target_date) & (df_d["league_canon"].astype(str).str.upper() != "NHL")]
    if sub.empty:
        return pd.DataFrame()
    rows = []
    for _, r in sub.iterrows():
        lg = str(r.get("league_canon") or r.get("league") or "").strip()
        h, a = display_team_name(r.get("home_team", "")), display_team_name(r.get("away_team", ""))
        if not (lg and h and a):
            continue
        lg_hist = hist[hist["league_canon"].astype(str) == lg] if not hist.empty else pd.DataFrame()
        lg_avg = league_baseline_team_goals(lg_hist, fallback_team_avg=3.05, settlement=settlement)
        h_l10, a_l10 = league_last_n_stats(lg_hist, h, 10, settlement), league_last_n_stats(lg_hist, a, 10, settlement)
        h_sp, a_sp = venue_split_stats(lg_hist, h, "home", target_date, 10, settlement), venue_split_stats(lg_hist, a, "away", target_date, 10, settlement)
        h_gf = 0.4 * shrink_to_league(h_l10[0], h_l10[3], lg_avg, prior_strength) + 0.35 * shrink_to_league(h_sp["season"][0], h_sp["season"][3], lg_avg, prior_strength) + 0.25 * shrink_to_league(h_sp["last_n"][0], h_sp["last_n"][3], lg_avg, prior_strength)
        h_ga = 0.4 * shrink_to_league(h_l10[1], h_l10[3], lg_avg, prior_strength) + 0.35 * shrink_to_league(h_sp["season"][1], h_sp["season"][3], lg_avg, prior_strength) + 0.25 * shrink_to_league(h_sp["last_n"][1], h_sp["last_n"][3], lg_avg, prior_strength)
        a_gf = 0.4 * shrink_to_league(a_l10[0], a_l10[3], lg_avg, prior_strength) + 0.35 * shrink_to_league(a_sp["season"][0], a_sp["season"][3], lg_avg, prior_strength) + 0.25 * shrink_to_league(a_sp["last_n"][0], a_sp["last_n"][3], lg_avg, prior_strength)
        a_ga = 0.4 * shrink_to_league(a_l10[1], a_l10[3], lg_avg, prior_strength) + 0.35 * shrink_to_league(a_sp["season"][1], a_sp["season"][3], lg_avg, prior_strength) + 0.25 * shrink_to_league(a_sp["last_n"][1], a_sp["last_n"][3], lg_avg, prior_strength)
        lam_total = max(1.0, (h_gf + a_ga) / 2.0 + (a_gf + h_ga) / 2.0)
        h2h_stats, _, _ = h2h_at_home_summary(lg_hist, h, a, 10, settlement)
        if int(h2h_stats["games"] or 0) > 0 and h2h_stats["avg_total"] is not None:
            eff_w = h2h_weight * (int(h2h_stats["games"]) / (int(h2h_stats["games"]) + 4.0))
            lam_total = (1.0 - eff_w) * lam_total + eff_w * float(h2h_stats["avg_total"])
        p_o45 = poisson_over_prob(lam_total, 4.5)
        ht, at = over_clearance_stats_reg(lg_hist, h, 4.5, 15, settlement), over_clearance_stats_reg(lg_hist, a, 4.5, 15, settlement)
        q_avg = 0.5 * (float(ht["quality_idx"]) + float(at["quality_idx"]))
        ot_traps = int(ht["ot_trap_n"]) + int(at["ot_trap_n"])
        adj_prob = max(0.05, min(0.95, p_o45 + (q_avg - 50.0) * 0.0015 - (0.03 * ot_traps if settlement == "REG" else 0.0)))
        status = "TOP PICK" if adj_prob >= 0.72 and ot_traps <= 2 else ("UWAGA OT/SO" if settlement == "REG" and ot_traps >= 4 else ("SOLID" if adj_prob >= 0.64 else "PASS / FOMO"))
        rows.append({
            "league": lg, "match": f"{h} vs {a}", "lambda": round(lam_total, 2),
            "prob_pct": round(adj_prob * 100.0, 1), "fair_odds": round(1.0 / adj_prob, 2),
            "ev_pct": round((adj_prob * base_odds - 1.0) * 100.0, 1), "q_idx": round(q_avg, 0),
            "bare_pct": round(0.5 * (float(ht["bare_share_pct"]) + float(at["bare_share_pct"])), 0),
            "ot_trap": ot_traps, "status": status,
        })
    if not rows:
        return pd.DataFrame()
    out = pd.DataFrame(rows).sort_values(["prob_pct", "q_idx"], ascending=[False, False]).head(10).reset_index(drop=True)
    out.insert(0, "rank", out.index + 1)
    return out


def _add_to_coupon(item: dict[str, object]) -> None:
    key = (item["league"], item["match"], item["market"], item["settlement"], item["line"])
    if key not in {(x["league"], x["match"], x["market"], x["settlement"], x["line"]) for x in st.session_state.coupon}:
        st.session_state.coupon.append(item)


def append_coupon_log(coupon_rows: list[dict[str, object]], ako: float, stake: float) -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    file_exists = RESULTS_LOG_PATH.exists()
    fieldnames = ["timestamp", "league", "match", "market", "settlement", "line", "odds", "prob_pct", "ev_pct", "ako", "stake", "status"]
    with RESULTS_LOG_PATH.open("a", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fieldnames)
        if not file_exists:
            w.writeheader()
        ts = datetime.now().isoformat(timespec="seconds")
        for r in coupon_rows:
            w.writerow({**{k: r.get(k, "REG" if k == "settlement" else "") for k in fieldnames if k not in ("timestamp", "ako", "stake", "status")}, "timestamp": ts, "ako": round(ako, 3), "stake": stake, "status": "PENDING"})


def _fmt_stats(stats: tuple[float | None, float | None, float | None, int], label_empty: str = "brak danych") -> tuple[str, str]:
    gf, ga, tot, n = stats
    return ("—", label_empty) if (gf is None or ga is None or tot is None) else (f"{tot:.2f}", f"GF {gf:.2f} / GA {ga:.2f} (n={n})")


def main() -> None:
    st.set_page_config(page_title="Hockey-Goals", layout="wide")
    st.title("Hockey-Goals — shrinkage, split, H2H, REG/OT-SO")

    registry, hist, daily_csv, sheets = load_registry(), load_history(), load_daily(), load_repo_workbook_sheets()
    st.session_state.setdefault("coupon", [])
    st.session_state.setdefault("selected_date", datetime.today().strftime("%Y-%m-%d"))
    st.session_state.setdefault("last_league", "")

    with st.sidebar:
        st.header("Terminarz i filtry")

        days_ahead = st.slider("Podgląd naprzód (dni)", 1, 14, 7, 1)
        live_nhl = st.checkbox("NHL na żywo (okno 7+ dni)", value=True)

        daily_frames = [daily_csv]
        if live_nhl:
            nhl_live = fetch_nhl_window_live(datetime.today().strftime("%Y-%m-%d"), days_ahead=days_ahead)
            if not nhl_live.empty:
                daily_frames.append(nhl_live)
        daily = pd.concat(daily_frames, ignore_index=True) if daily_frames else pd.DataFrame()
        if not daily.empty:
            daily["date_str"] = pd.to_datetime(daily["date"], errors="coerce").dt.strftime("%Y-%m-%d")
            daily["league_canon"] = daily["league"].map(_norm_league)
            daily = daily.drop_duplicates(subset=["date_str", "league_canon", "home_team", "away_team"], keep="last")

        league_options = list(dict.fromkeys(
            (hist["league_canon"].dropna().astype(str).tolist() if not hist.empty and "league_canon" in hist.columns else [])
            + (registry["league_canon"].dropna().astype(str).tolist() if not registry.empty and "league_canon" in registry.columns else [])
            + (daily["league_canon"].dropna().astype(str).tolist() if not daily.empty and "league_canon" in daily.columns else [])
        )) or ["NHL"]

        # 1. Najpierw wybór ligi
        default_lg_idx = league_options.index("Norwegia") if "Norwegia" in league_options else 0
        selected_league = st.selectbox("Liga", league_options, index=default_lg_idx)

        # Daty meczów dla wybranej ligi
        league_dates_counts: dict[str, int] = {}
        if not daily.empty and "date_str" in daily.columns:
            sub_lg = daily[daily["league_canon"].astype(str) == selected_league]
            if not sub_lg.empty:
                vc = sub_lg["date_str"].dropna().value_counts().sort_index()
                league_dates_counts = {str(k): int(v) for k, v in vc.items()}

        if st.session_state["last_league"] != selected_league:
            st.session_state["last_league"] = selected_league
            if league_dates_counts:
                today_str = datetime.today().strftime("%Y-%m-%d")
                next_d = today_str if today_str in league_dates_counts else next(iter(league_dates_counts))
                st.session_state["selected_date"] = next_d
                st.session_state["sidebar_date_input"] = datetime.strptime(next_d, "%Y-%m-%d").date()

        # 2. Potem data meczów
        current_dt = datetime.strptime(st.session_state["selected_date"], "%Y-%m-%d").date()
        picked_dt = st.date_input("Data meczów", value=current_dt, key="sidebar_date_input")
        selected_date = picked_dt.strftime("%Y-%m-%d")
        st.session_state["selected_date"] = selected_date

        # Czerwone podświetlenie dat z meczami dla wybranej ligi
        if league_dates_counts:
            st.caption(f"Dni z meczami ({selected_league}) — zaznaczone na czerwono:")
            pills_html = []
            for d_str, cnt in league_dates_counts.items():
                is_active = d_str == selected_date
                bg = "#dc2626" if is_active else "rgba(220, 38, 38, 0.22)"
                border = "#fca5a5" if is_active else "#ef4444"
                pills_html.append(
                    f"<span style='display:inline-block;margin:2px;padding:4px 8px;border-radius:8px;"
                    f"background:{bg};border:1px solid {border};color:#fff;font-size:12px;font-weight:600;'>"
                    f"{d_str[5:]} ({cnt})</span>"
                )
            st.markdown("".join(pills_html), unsafe_allow_html=True)

            date_list = list(league_dates_counts.keys())
            for i in range(0, len(date_list), 3):
                cols = st.columns(3)
                for j, d_str in enumerate(date_list[i : i + 3]):
                    label = f"🔴 {d_str[5:]}" if d_str == selected_date else d_str[5:]
                    if cols[j].button(label, key=f"jump_date_{selected_league}_{d_str}", use_container_width=True):
                        st.session_state["selected_date"] = d_str
                        st.session_state["sidebar_date_input"] = datetime.strptime(d_str, "%Y-%m-%d").date()
                        st.rerun()
        else:
            st.caption(f"Brak dat w terminarzu dla: {selected_league}")

        settlement = st.radio("Rozliczenie", ["REG", "FT"], index=0, horizontal=True)
        prior_strength = st.slider("Prior do ligi", 2.0, 30.0, 12.0, 1.0)
        h2h_weight = st.slider("Waga H2H", 0.0, 0.40, 0.15, 0.05)

        daily_filtered = (
            daily[(daily["league_canon"].astype(str) == selected_league) & (daily["date_str"] == selected_date)]
            if not daily.empty
            else pd.DataFrame()
        )
        st.text_area(
            f"Mecze ({selected_date})",
            value="\n".join(f"{display_team_name(r['home_team'])} vs {display_team_name(r['away_team'])}" for _, r in daily_filtered.iterrows())[:1000],
            height=140,
        )
        m_csv, m_xlsx = _first_existing(MASTER_CSV_CANDIDATES), _first_existing(REPO_XLSX_CANDIDATES)
        st.caption(f"CSV: {m_csv.name if m_csv else 'brak'} • XLSX: {m_xlsx.name if m_xlsx else 'brak'}")

    tab_match, tab_top10, tab_coupon = st.tabs(["Mecz dnia", "Top 10", f"Kupon ({len(st.session_state.coupon)})"])

    with tab_match:
        league_hist = hist[hist["league_canon"].astype(str) == selected_league] if not hist.empty and "league_canon" in hist.columns else pd.DataFrame()
        league_team_avg = league_baseline_team_goals(league_hist, 3.05, settlement)
        match_choices = {
            f"{selected_date} | {display_team_name(r.get('home_team',''))} vs {display_team_name(r.get('away_team',''))} #{idx}": (
                display_team_name(r.get("home_team", "")), display_team_name(r.get("away_team", "")), selected_date
            )
            for idx, r in daily_filtered.iterrows() if r.get("home_team") and r.get("away_team")
        }

        if not match_choices:
            label = "Brak meczów dzisiaj" if selected_date == datetime.today().strftime("%Y-%m-%d") else f"Brak meczów ({selected_date})"
            st.info(label)
        else:
            picked = st.selectbox("Mecze w wybranym dniu", list(match_choices.keys()), format_func=lambda x: x.split(" #")[0])
            home_team, away_team, match_date = match_choices[picked]

            h_l10, a_l10 = league_last_n_stats(league_hist, home_team, 10, settlement), league_last_n_stats(league_hist, away_team, 10, settlement)
            h_sp, a_sp = venue_split_stats(league_hist, home_team, "home", match_date, 10, settlement), venue_split_stats(league_hist, away_team, "away", match_date, 10, settlement)
            h_rest, h_b2b = team_rest_days(league_hist, home_team, match_date)
            a_rest, a_b2b = team_rest_days(league_hist, away_team, match_date)

            m1, m2 = st.columns(2)
            m1.metric(f"{home_team} — L10", *_fmt_stats(h_l10))
            m2.metric(f"{away_team} — L10", *_fmt_stats(a_l10))
            r1, r2 = st.columns(2)
            r1.metric(f"Odpoczynek {home_team}", f"{h_rest} d" if h_rest is not None else "—", "B2B" if h_b2b else "OK")
            r2.metric(f"Odpoczynek {away_team}", f"{a_rest} d" if a_rest is not None else "—", "B2B" if a_b2b else "OK")

            h2h_stats, h2h_df, h2h_scope = h2h_at_home_summary(league_hist, home_team, away_team, 10, settlement)
            if int(h2h_stats["games"] or 0) > 0:
                st.caption(f"H2H ({h2h_scope}): {h2h_stats['goals_seq']}")
                st.dataframe(h2h_df, use_container_width=True, hide_index=True)

            h_gf = 0.4 * shrink_to_league(h_l10[0], h_l10[3], league_team_avg, prior_strength) + 0.35 * shrink_to_league(h_sp["season"][0], h_sp["season"][3], league_team_avg, prior_strength) + 0.25 * shrink_to_league(h_sp["last_n"][0], h_sp["last_n"][3], league_team_avg, prior_strength)
            h_ga = 0.4 * shrink_to_league(h_l10[1], h_l10[3], league_team_avg, prior_strength) + 0.35 * shrink_to_league(h_sp["season"][1], h_sp["season"][3], league_team_avg, prior_strength) + 0.25 * shrink_to_league(h_sp["last_n"][1], h_sp["last_n"][3], league_team_avg, prior_strength)
            a_gf = 0.4 * shrink_to_league(a_l10[0], a_l10[3], league_team_avg, prior_strength) + 0.35 * shrink_to_league(a_sp["season"][0], a_sp["season"][3], league_team_avg, prior_strength) + 0.25 * shrink_to_league(a_sp["last_n"][0], a_sp["last_n"][3], league_team_avg, prior_strength)
            a_ga = 0.4 * shrink_to_league(a_l10[1], a_l10[3], league_team_avg, prior_strength) + 0.35 * shrink_to_league(a_sp["season"][1], a_sp["season"][3], league_team_avg, prior_strength) + 0.25 * shrink_to_league(a_sp["last_n"][1], a_sp["last_n"][3], league_team_avg, prior_strength)
            lam_total = max(1.0, (h_gf + a_ga) / 2.0 + (a_gf + h_ga) / 2.0)
            if int(h2h_stats["games"] or 0) > 0 and h2h_stats["avg_total"] is not None:
                eff_w = h2h_weight * (int(h2h_stats["games"]) / (int(h2h_stats["games"]) + 4.0))
                lam_total = (1.0 - eff_w) * lam_total + eff_w * float(h2h_stats["avg_total"])

            k1, k2, k3, k4 = st.columns(4)
            market = k1.selectbox("Rynek", ["Suma Over", "Gospodarze Over", "Goście Over"])
            lines = [round(3.5 + i, 1) for i in range(13)] if market == "Suma Over" else [round(0.5 + i, 1) for i in range(8)]
            line = k2.selectbox("Linia", lines, index=lines.index(4.5 if market == "Suma Over" else 2.5))
            odds = k3.number_input("Kurs", 1.01, 20.0, 1.85, 0.05)
            model_prob = poisson_over_prob(lam_total, line)
            prob_pct = k4.number_input("P (%)", 1.0, 99.0, round(model_prob * 100.0, 1), 0.5)
            prob = prob_pct / 100.0
            ev_pct = (prob * odds - 1.0) * 100.0
            e1, e2, e3 = st.columns(3)
            e1.metric("Fair Odds", f"{(1.0 / prob):.2f}")
            e2.metric("EV%", f"{ev_pct:+.2f}%")
            e3.metric("Status", "+EV" if ev_pct >= 3.0 else ("BORDERLINE" if ev_pct > 0 else "PASS / FOMO"))

            ht, at = over_clearance_stats_reg(league_hist, home_team, line, 15, settlement), over_clearance_stats_reg(league_hist, away_team, line, 15, settlement)
            t1, t2 = st.columns(2)
            t1.metric(f"{home_team} L15", f"{ht['clear_n']}/{ht['over_n']} wyżej", f"na styk: {ht['exact_n']} | OT trap: {ht['ot_trap_n']} | Q: {ht['quality_idx']:.0f}")
            t2.metric(f"{away_team} L15", f"{at['clear_n']}/{at['over_n']} wyżej", f"na styk: {at['exact_n']} | OT trap: {at['ot_trap_n']} | Q: {at['quality_idx']:.0f}")

            if st.button("Dodaj do kuponu", type="primary"):
                _add_to_coupon({"league": selected_league, "match": f"{home_team} vs {away_team}", "market": market, "settlement": settlement, "line": line, "odds": float(odds), "prob_pct": float(prob_pct), "ev_pct": round(ev_pct, 2)})
                st.rerun()

    with tab_top10:
        dates = sorted(daily["date_str"].dropna().unique().tolist()) if not daily.empty and "date_str" in daily.columns else []
        c_dt, c_od = st.columns([2, 1])
        target_date = c_dt.selectbox("Dzień", dates or [selected_date], index=dates.index(selected_date) if selected_date in dates else 0)
        base_odds = c_od.number_input("Kurs Over 4.5", 1.10, 5.00, 1.65, 0.05)
        top10_df = build_top10_over45(hist, daily, target_date, settlement, prior_strength, h2h_weight, base_odds)
        if top10_df.empty:
            st.info("Brak meczów EU dla wybranego dnia w terminarzu.")
        else:
            st.dataframe(top10_df, use_container_width=True, hide_index=True)
            for _, row in top10_df.iterrows():
                c_txt, c_btn = st.columns([5, 1])
                c_txt.write(f"**#{int(row['rank'])} | {row['league']}** — {row['match']} (P {row['prob_pct']:.1f}%, Q {int(row['q_idx'])}, OT trap {int(row['ot_trap'])}, {row['status']})")
                if c_btn.button("Do kuponu", key=f"top10_{int(row['rank'])}_{row['league']}_{row['match']}"):
                    _add_to_coupon({"league": str(row["league"]), "match": str(row["match"]), "market": "Suma Over", "settlement": settlement, "line": 4.5, "odds": float(base_odds), "prob_pct": float(row["prob_pct"]), "ev_pct": float(row["ev_pct"])})
                    st.rerun()

    with tab_coupon:
        coupon = st.session_state.coupon
        if not coupon:
            st.info("Kupon pusty.")
        else:
            st.dataframe(pd.DataFrame(coupon), use_container_width=True, hide_index=True)
            ako = math.prod(float(x["odds"]) for x in coupon)
            stake = st.number_input("Stawka", 1.0, 10000.0, 10.0, 1.0)
            st.metric("AKO", f"{ako:.2f}")
            b1, b2 = st.columns(2)
            if b1.button("Zapisz kupon", type="primary"):
                append_coupon_log(coupon, ako, stake)
                st.success("Zapisano do data/results_log.csv")
            if b2.button("Wyczyść"):
                st.session_state.coupon = []
                st.rerun()
        if sheets:
            with st.expander("Audyt XLSX"):
                sn = st.selectbox("Arkusz", list(sheets.keys()))
                st.dataframe(sheets[sn], use_container_width=True, hide_index=True)


if __name__ == "__main__":
    main()
