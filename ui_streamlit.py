from __future__ import annotations

import csv
import math
import unicodedata
from datetime import datetime
from pathlib import Path

import pandas as pd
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
    "ANA": "Anaheim Ducks",
    "ARI": "Arizona Coyotes",
    "BOS": "Boston Bruins",
    "BUF": "Buffalo Sabres",
    "CGY": "Calgary Flames",
    "CAR": "Carolina Hurricanes",
    "CHI": "Chicago Blackhawks",
    "COL": "Colorado Avalanche",
    "CBJ": "Columbus Blue Jackets",
    "DAL": "Dallas Stars",
    "DET": "Detroit Red Wings",
    "EDM": "Edmonton Oilers",
    "FLA": "Florida Panthers",
    "LAK": "Los Angeles Kings",
    "MIN": "Minnesota Wild",
    "MTL": "Montreal Canadiens",
    "NSH": "Nashville Predators",
    "NJD": "New Jersey Devils",
    "NYI": "New York Islanders",
    "NYR": "New York Rangers",
    "OTT": "Ottawa Senators",
    "PHI": "Philadelphia Flyers",
    "PIT": "Pittsburgh Penguins",
    "SJS": "San Jose Sharks",
    "SEA": "Seattle Kraken",
    "STL": "St. Louis Blues",
    "TBL": "Tampa Bay Lightning",
    "TOR": "Toronto Maple Leafs",
    "UTA": "Utah Hockey Club",
    "VAN": "Vancouver Canucks",
    "VGK": "Vegas Golden Knights",
    "WSH": "Washington Capitals",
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
    "czechy": "Czechy 1",
    "czechy 1": "Czechy 1",
    "extraliga": "Czechy 1",
    "tipsport extraliga": "Czechy 1",
    "czechy 2": "Czechy 2",
    "1. liga": "Czechy 2",
    "chance liga": "Czechy 2",
    "slowacja": "Slowacja 1",
    "słowacja": "Slowacja 1",
    "slowacja 1": "Slowacja 1",
    "tipos extraliga": "Slowacja 1",
    "tipsport liga": "Slowacja 1",
    "slowacja 2": "Slowacja 2",
    "shl": "Szwecja",
    "szwecja": "Szwecja",
    "finlandia": "Finlandia 1",
    "finlandia 1": "Finlandia 1",
    "liiga": "Finlandia 1",
    "finlandia 2": "Finlandia 2",
    "mestis": "Finlandia 2",
    "szwajcaria": "Szwajcaria",
    "national league": "Szwajcaria",
    "niemcy": "Niemcy",
    "del": "Niemcy",
    "austria": "Austria",
    "ice hockey league": "Austria",
    "icehl": "Austria",
    "dania": "Dania",
    "metal ligaen": "Dania",
    "norwegia": "Norwegia",
    "ehl": "Norwegia",
    "polska": "Polska",
    "thl": "Polska",
    "tauron hokej liga": "Polska",
    "francja": "Francja",
    "ligue magnus": "Francja",
    "wlochy": "Wlochy",
    "ihl": "Wlochy",
    "kazachstan": "Kazachstan",
    "pro hokey ligasy": "Kazachstan",
    "nhl": "NHL",
}


def _first_existing(candidates: list[Path]) -> Path | None:
    for p in candidates:
        if p.exists():
            return p
    return None


def _strip_accents(text: str) -> str:
    norm = unicodedata.normalize("NFKD", text)
    return "".join(ch for ch in norm if not unicodedata.combining(ch))


def _norm_league(name: str) -> str:
    raw = _strip_accents(str(name or "").strip().lower())
    raw = " ".join(raw.split())
    return LEAGUE_ALIASES.get(raw, str(name or "").strip())


def display_team_name(name: str) -> str:
    raw = " ".join(str(name or "").strip().split())
    if not raw:
        return ""
    upper = raw.upper()
    if upper in NHL_ABBREV_MAP:
        return NHL_ABBREV_MAP[upper]
    key = _strip_accents(raw.lower())
    if key in TEAM_DISPLAY_ALIASES:
        return TEAM_DISPLAY_ALIASES[key]
    return raw


def _norm_team(name: str) -> str:
    full = display_team_name(name)
    cleaned = _strip_accents(full.lower())
    return " ".join(cleaned.split())


def _season_start_year(dt: pd.Timestamp) -> int:
    return dt.year if dt.month >= 7 else dt.year - 1


def _normalize_matches_df(df: pd.DataFrame, default_season: int | None = None) -> pd.DataFrame:
    if df.empty:
        return df
    out = df.copy()
    out["date_dt"] = pd.to_datetime(out["date"], errors="coerce")
    out["home_goals_num"] = pd.to_numeric(out["home_goals"], errors="coerce")
    out["away_goals_num"] = pd.to_numeric(out["away_goals"], errors="coerce")

    if "total_goals" not in out.columns:
        out["total_goals"] = out["home_goals_num"] + out["away_goals_num"]
    else:
        out["total_goals"] = pd.to_numeric(out["total_goals"], errors="coerce").fillna(
            out["home_goals_num"] + out["away_goals_num"]
        )

    if "finish_type" not in out.columns:
        out["finish_type"] = "REG"
    else:
        out["finish_type"] = out["finish_type"].fillna("REG").astype(str).str.upper()

    if "reg_total_goals" not in out.columns:
        ot_so = out["finish_type"].isin(["OT", "SO"])
        out["reg_total_goals"] = (out["total_goals"] - 1).clip(lower=0).where(ot_so, out["total_goals"])
    else:
        out["reg_total_goals"] = pd.to_numeric(out["reg_total_goals"], errors="coerce").fillna(out["total_goals"])

    out["league_canon"] = out["league"].map(_norm_league)
    out["home_display"] = out["home_team"].map(display_team_name)
    out["away_display"] = out["away_team"].map(display_team_name)
    out["home_norm"] = out["home_team"].map(_norm_team)
    out["away_norm"] = out["away_team"].map(_norm_team)
    out = out.dropna(subset=["date_dt"]).sort_values("date_dt")
    out["season_key"] = out["date_dt"].map(_season_start_year)
    if default_season is not None and "season_year" not in out.columns:
        out["season_year"] = default_season
    return out


@st.cache_data(ttl=3600)
def load_registry() -> pd.DataFrame:
    if not REGISTRY_PATH.exists():
        return pd.DataFrame(
            columns=["league", "typical_start", "rink_type", "pace_index", "altitude_m", "notes"]
        )
    df = pd.read_csv(REGISTRY_PATH)
    if "league" in df.columns:
        df["league_canon"] = df["league"].map(_norm_league)
    return df


@st.cache_data(ttl=3600)
def load_history(years: tuple[int, ...] = (2022, 2023, 2024, 2025, 2026)) -> pd.DataFrame:
    frames: list[pd.DataFrame] = []

    master_csv = _first_existing(MASTER_CSV_CANDIDATES)
    if master_csv is not None:
        tmp = pd.read_csv(master_csv, low_memory=False)
        tmp["source_file"] = master_csv.name
        frames.append(tmp)

    if MATCHES_DIR.exists():
        for y in years:
            p = MATCHES_DIR / f"hockey_matches_{y}.csv"
            if p.exists():
                tmp = pd.read_csv(p, low_memory=False)
                tmp["season_year"] = y
                tmp["source_file"] = p.name
                frames.append(tmp)

    if not frames:
        repo_xlsx = _first_existing(REPO_XLSX_CANDIDATES)
        if repo_xlsx is not None:
            tmp = pd.read_excel(repo_xlsx, sheet_name="Mecze")
            tmp["source_file"] = repo_xlsx.name
            frames.append(tmp)

    if not frames:
        return pd.DataFrame(
            columns=[
                "date",
                "league",
                "league_canon",
                "home_team",
                "away_team",
                "home_goals",
                "away_goals",
                "total_goals",
                "reg_total_goals",
                "finish_type",
                "game_state",
            ]
        )

    combined = pd.concat(frames, ignore_index=True)
    norm = _normalize_matches_df(combined)
    norm["date_key"] = norm["date_dt"].dt.strftime("%Y-%m-%d")
    norm = norm.drop_duplicates(
        subset=["date_key", "league_canon", "home_norm", "away_norm"],
        keep="first",
    )
    return norm.sort_values("date_dt").reset_index(drop=True)


@st.cache_data(ttl=3600)
def load_repo_workbook_sheets() -> dict[str, pd.DataFrame]:
    repo_xlsx = _first_existing(REPO_XLSX_CANDIDATES)
    if repo_xlsx is None:
        return {}
    try:
        xl = pd.ExcelFile(repo_xlsx)
    except Exception:
        return {}
    wanted = [
        s
        for s in ("Podsumowanie_Lig", "Audyt_Szwecja", "Dzis_28_12_Analiza", "Tabela_Szwecja")
        if s in xl.sheet_names
    ]
    return {name: xl.parse(name) for name in wanted}


@st.cache_data(ttl=300)
def load_daily() -> pd.DataFrame:
    if not DAILY_PATH.exists():
        return pd.DataFrame(
            columns=["date", "league", "home_team", "away_team", "home_goals", "away_goals", "game_state"]
        )
    df = pd.read_csv(DAILY_PATH, low_memory=False)
    if "league" in df.columns:
        df["league_canon"] = df["league"].map(_norm_league)
    return df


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


def _calc_gf_ga_total(
    sub: pd.DataFrame, tn: str, settlement: str = "REG"
) -> tuple[float | None, float | None, float | None, int]:
    if sub.empty:
        return None, None, None, 0
    goals = _goals_series(sub, settlement=settlement)
    totals_ft = pd.to_numeric(sub["total_goals"], errors="coerce").fillna(
        sub["home_goals_num"] + sub["away_goals_num"]
    )
    gf: list[float] = []
    ga: list[float] = []
    tot_list: list[float] = []

    for idx, row in sub.iterrows():
        hg = float(row["home_goals_num"])
        ag = float(row["away_goals_num"])
        ft = float(totals_ft.loc[idx])
        g_set = float(goals.loc[idx])
        scale = (g_set / ft) if (settlement == "REG" and ft > 0 and g_set != ft) else 1.0
        if row["home_norm"] == tn:
            gf.append(hg * scale)
            ga.append(ag * scale)
        else:
            gf.append(ag * scale)
            ga.append(hg * scale)
        tot_list.append(g_set)

    n = len(tot_list)
    return sum(gf) / n, sum(ga) / n, sum(tot_list) / n, n


def league_baseline_team_goals(
    league_hist: pd.DataFrame, fallback_team_avg: float = 3.05, settlement: str = "REG"
) -> float:
    if league_hist.empty:
        return fallback_team_avg
    valid = league_hist.dropna(subset=["home_goals_num", "away_goals_num"])
    if valid.empty:
        return fallback_team_avg
    avg_total = float(_goals_series(valid, settlement=settlement).mean())
    return max(1.5, avg_total / 2.0)


def shrink_to_league(
    val: float | None, n: int, league_team_avg: float, prior_strength: float = 10.0
) -> float:
    if val is None or n <= 0:
        return league_team_avg
    weight = n / (n + prior_strength)
    return weight * val + (1.0 - weight) * league_team_avg


def league_last_n_stats(
    league_hist: pd.DataFrame, team: str, last_n: int = 10, settlement: str = "REG"
) -> tuple[float | None, float | None, float | None, int]:
    if league_hist.empty or not team:
        return None, None, None, 0
    tn = _norm_team(team)
    valid = league_hist[(league_hist["home_norm"] == tn) | (league_hist["away_norm"] == tn)].dropna(
        subset=["home_goals_num", "away_goals_num"]
    )
    if valid.empty:
        return None, None, None, 0
    return _calc_gf_ga_total(valid.tail(last_n), tn, settlement=settlement)


def venue_split_stats(
    league_hist: pd.DataFrame,
    team: str,
    side: str,
    match_date_str: str,
    last_n: int = 10,
    settlement: str = "REG",
) -> dict[str, tuple[float | None, float | None, float | None, int]]:
    empty = (None, None, None, 0)
    if league_hist.empty or not team:
        return {"season": empty, "last_n": empty}
    tn = _norm_team(team)
    try:
        target_dt = pd.to_datetime(match_date_str)
    except Exception:
        target_dt = pd.Timestamp.today()
    season_yr = _season_start_year(target_dt)

    valid = league_hist.dropna(subset=["home_goals_num", "away_goals_num"])
    side_df = valid[valid["home_norm"] == tn] if side == "home" else valid[valid["away_norm"] == tn]
    if side_df.empty:
        return {"season": empty, "last_n": empty}

    season_df = side_df[side_df["season_key"] == season_yr]
    if season_df.empty:
        season_df = side_df

    return {
        "season": _calc_gf_ga_total(season_df, tn, settlement=settlement),
        "last_n": _calc_gf_ga_total(side_df.tail(last_n), tn, settlement=settlement),
    }


def team_rest_days(league_hist: pd.DataFrame, team: str, match_date_str: str) -> tuple[int | None, bool]:
    if league_hist.empty or not team:
        return None, False
    try:
        target = pd.to_datetime(match_date_str)
    except Exception:
        target = pd.Timestamp.today().normalize()
    tn = _norm_team(team)
    sub = league_hist[
        ((league_hist["home_norm"] == tn) | (league_hist["away_norm"] == tn)) & (league_hist["date_dt"] < target)
    ]
    if sub.empty:
        return None, False
    last_dt = sub["date_dt"].max()
    days = int((target.normalize() - last_dt.normalize()).days)
    return days, days <= 1


def h2h_at_home_summary(
    source_hist: pd.DataFrame, home: str, away: str, limit: int = 10, settlement: str = "REG"
) -> tuple[dict[str, object], pd.DataFrame, str]:
    empty_stats: dict[str, object] = {
        "games": 0,
        "avg_total": None,
        "home_gf_avg": None,
        "away_gf_avg": None,
        "goals_seq": "",
    }
    if source_hist.empty or not home or not away:
        return empty_stats, pd.DataFrame(), "brak"
    hn, an = _norm_team(home), _norm_team(away)

    sub = (
        source_hist[(source_hist["home_norm"] == hn) & (source_hist["away_norm"] == an)]
        .dropna(subset=["home_goals_num", "away_goals_num"])
        .tail(limit)
    )
    scope = "u gospodarza (H2H)"

    if sub.empty:
        mask = ((source_hist["home_norm"] == hn) & (source_hist["away_norm"] == an)) | (
            (source_hist["home_norm"] == an) & (source_hist["away_norm"] == hn)
        )
        sub = source_hist.loc[mask].dropna(subset=["home_goals_num", "away_goals_num"]).tail(limit)
        scope = "dom + wyjazd (fallback H2H)"

    if sub.empty:
        return empty_stats, pd.DataFrame(), "brak"

    goals_s = _goals_series(sub, settlement=settlement)
    totals: list[float] = []
    h_goals: list[float] = []
    a_goals: list[float] = []
    seq_items: list[str] = []

    for idx, r in sub.iterrows():
        hg = float(r["home_goals_num"])
        ag = float(r["away_goals_num"])
        tot = float(goals_s.loc[idx])
        fin = str(r.get("finish_type", "REG")).upper()
        tag = f" ({fin})" if fin in ("OT", "SO") else ""
        totals.append(tot)
        seq_items.append(f"{int(hg)}:{int(ag)} [{int(tot)}{tag}]")
        if r["home_norm"] == hn:
            h_goals.append(hg)
            a_goals.append(ag)
        else:
            h_goals.append(ag)
            a_goals.append(hg)

    n = len(totals)
    stats: dict[str, object] = {
        "games": n,
        "avg_total": sum(totals) / n,
        "home_gf_avg": sum(h_goals) / n,
        "away_gf_avg": sum(a_goals) / n,
        "goals_seq": "  •  ".join(reversed(seq_items)),
    }

    view = pd.DataFrame(
        {
            "date": sub["date"],
            "home_team": sub["home_display"],
            "away_team": sub["away_display"],
            "wynik_ft": [f"{int(hg)}:{int(ag)}" for hg, ag in zip(sub["home_goals_num"], sub["away_goals_num"])],
            "finish": sub["finish_type"],
            "suma_rozl": goals_s.astype(int),
        }
    ).iloc[::-1]
    return stats, view, scope


def over_clearance_stats_reg(
    df: pd.DataFrame,
    team: str | None = None,
    line: float = 4.5,
    last_n: int | None = 15,
    settlement: str = "REG",
    exact_weight: float = 0.65,
    clear_weight: float = 1.25,
) -> dict[str, float | int]:
    empty = {
        "n": 0,
        "over_n": 0,
        "exact_n": 0,
        "clear_n": 0,
        "ot_trap_n": 0,
        "over_pct": 0.0,
        "bare_share_pct": 0.0,
        "ot_trap_pct": 0.0,
        "quality_idx": 0.0,
    }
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

    totals_ft = pd.to_numeric(sub["total_goals"], errors="coerce").fillna(
        sub["home_goals_num"] + sub["away_goals_num"]
    )
    goals = _goals_series(sub, settlement=settlement)
    finish = sub.get("finish_type", pd.Series("REG", index=sub.index)).astype(str).str.upper()

    exact_val = math.floor(line) + 1
    over_mask = goals > line
    exact_mask = goals == exact_val
    clear_mask = goals > exact_val
    ot_trap_mask = finish.isin(["OT", "SO"]) & (goals <= line) & (totals_ft > line)

    n = len(sub)
    over_n = int(over_mask.sum())
    exact_n = int(exact_mask.sum())
    clear_n = int(clear_mask.sum())
    ot_trap_n = int(ot_trap_mask.sum())

    excess = (goals[clear_mask] - exact_val).clip(lower=0.0)
    weighted_hits = exact_n * exact_weight + float((clear_weight + 0.15 * excess).sum())

    return {
        "n": n,
        "over_n": over_n,
        "exact_n": exact_n,
        "clear_n": clear_n,
        "ot_trap_n": ot_trap_n,
        "over_pct": (over_n / n) * 100.0,
        "bare_share_pct": (exact_n / over_n) * 100.0 if over_n else 0.0,
        "ot_trap_pct": (ot_trap_n / n) * 100.0,
        "quality_idx": (weighted_hits / n) * 100.0,
    }


def poisson_over_prob(lam: float, line: float) -> float:
    total_lam = max(0.2, lam)
    cutoff = math.floor(line)
    cdf = sum(math.exp(-total_lam) * (total_lam**k) / math.factorial(k) for k in range(cutoff + 1))
    return max(0.0, min(1.0, 1.0 - cdf))


def build_top10_over45(
    hist: pd.DataFrame,
    daily: pd.DataFrame,
    target_date: str,
    settlement: str = "REG",
    prior_strength: float = 12.0,
    h2h_weight: float = 0.15,
    base_odds: float = 1.65,
    line: float = 4.5,
) -> pd.DataFrame:
    if daily.empty:
        return pd.DataFrame()

    df_d = daily.copy()
    df_d["date_str"] = pd.to_datetime(df_d["date"], errors="coerce").dt.strftime("%Y-%m-%d")
    sub = df_d[(df_d["date_str"] == target_date) & (df_d["league_canon"].astype(str).str.upper() != "NHL")]
    if sub.empty:
        sub = df_d[df_d["league_canon"].astype(str).str.upper() != "NHL"]
    if sub.empty:
        return pd.DataFrame()

    rows: list[dict[str, object]] = []
    for _, r in sub.iterrows():
        lg = str(r.get("league_canon") or r.get("league") or "").strip()
        h = display_team_name(r.get("home_team", ""))
        a = display_team_name(r.get("away_team", ""))
        if not (lg and h and a):
            continue

        lg_hist = hist[hist["league_canon"].astype(str) == lg] if not hist.empty else pd.DataFrame()
        lg_avg = league_baseline_team_goals(lg_hist, fallback_team_avg=3.05, settlement=settlement)

        h_l10 = league_last_n_stats(lg_hist, h, last_n=10, settlement=settlement)
        a_l10 = league_last_n_stats(lg_hist, a, last_n=10, settlement=settlement)
        h_split = venue_split_stats(lg_hist, h, "home", target_date, last_n=10, settlement=settlement)
        a_split = venue_split_stats(lg_hist, a, "away", target_date, last_n=10, settlement=settlement)

        h_gf = (
            0.40 * shrink_to_league(h_l10[0], h_l10[3], lg_avg, prior_strength)
            + 0.35 * shrink_to_league(h_split["season"][0], h_split["season"][3], lg_avg, prior_strength)
            + 0.25 * shrink_to_league(h_split["last_n"][0], h_split["last_n"][3], lg_avg, prior_strength)
        )
        h_ga = (
            0.40 * shrink_to_league(h_l10[1], h_l10[3], lg_avg, prior_strength)
            + 0.35 * shrink_to_league(h_split["season"][1], h_split["season"][3], lg_avg, prior_strength)
            + 0.25 * shrink_to_league(h_split["last_n"][1], h_split["last_n"][3], lg_avg, prior_strength)
        )
        a_gf = (
            0.40 * shrink_to_league(a_l10[0], a_l10[3], lg_avg, prior_strength)
            + 0.35 * shrink_to_league(a_split["season"][0], a_split["season"][3], lg_avg, prior_strength)
            + 0.25 * shrink_to_league(a_split["last_n"][0], a_split["last_n"][3], lg_avg, prior_strength)
        )
        a_ga = (
            0.40 * shrink_to_league(a_l10[1], a_l10[3], lg_avg, prior_strength)
            + 0.35 * shrink_to_league(a_split["season"][1], a_split["season"][3], lg_avg, prior_strength)
            + 0.25 * shrink_to_league(a_split["last_n"][1], a_split["last_n"][3], lg_avg, prior_strength)
        )

        lam_total = max(1.0, (h_gf + a_ga) / 2.0 + (a_gf + h_ga) / 2.0)
        h2h_stats, _, _ = h2h_at_home_summary(lg_hist, h, a, limit=10, settlement=settlement)
        if int(h2h_stats["games"] or 0) > 0 and h2h_stats["avg_total"] is not None:
            h2h_n = int(h2h_stats["games"])
            eff_w = h2h_weight * (h2h_n / (h2h_n + 4.0))
            lam_total = (1.0 - eff_w) * lam_total + eff_w * float(h2h_stats["avg_total"])

        p_o45 = poisson_over_prob(lam_total, line)
        h_tend = over_clearance_stats_reg(lg_hist, h, line=line, last_n=15, settlement=settlement)
        a_tend = over_clearance_stats_reg(lg_hist, a, line=line, last_n=15, settlement=settlement)

        q_avg = 0.5 * (float(h_tend["quality_idx"]) + float(a_tend["quality_idx"]))
        ot_traps = int(h_tend["ot_trap_n"]) + int(a_tend["ot_trap_n"])
        bare_avg = 0.5 * (float(h_tend["bare_share_pct"]) + float(a_tend["bare_share_pct"]))

        ot_penalty = 0.03 * ot_traps if settlement == "REG" else 0.0
        q_bonus = (q_avg - 50.0) * 0.0015
        adj_prob = max(0.05, min(0.95, p_o45 + q_bonus - ot_penalty))
        fair_odds = 1.0 / adj_prob
        ev_pct = (adj_prob * base_odds - 1.0) * 100.0

        if adj_prob >= 0.72 and ot_traps <= 2:
            status = "TOP PICK"
        elif settlement == "REG" and ot_traps >= 4:
            status = "UWAGA OT/SO"
        elif adj_prob >= 0.64:
            status = "SOLID"
        else:
            status = "PASS / FOMO"

        rows.append(
            {
                "date": target_date,
                "league": lg,
                "home_team": h,
                "away_team": a,
                "match": f"{h} vs {a}",
                "lambda": round(lam_total, 2),
                "prob_pct": round(adj_prob * 100.0, 1),
                "fair_odds": round(fair_odds, 2),
                "ev_pct": round(ev_pct, 1),
                "q_idx": round(q_avg, 0),
                "bare_pct": round(bare_avg, 0),
                "ot_trap": ot_traps,
                "status": status,
            }
        )

    if not rows:
        return pd.DataFrame()
    out = pd.DataFrame(rows).sort_values(["prob_pct", "q_idx"], ascending=[False, False]).head(10).reset_index(drop=True)
    out.insert(0, "rank", out.index + 1)
    return out


def _add_to_coupon(item: dict[str, object]) -> None:
    coupon = st.session_state.coupon
    key = (item["league"], item["match"], item["market"], item["settlement"], item["line"])
    existing_keys = {(x["league"], x["match"], x["market"], x["settlement"], x["line"]) for x in coupon}
    if key not in existing_keys:
        coupon.append(item)


def append_coupon_log(coupon_rows: list[dict[str, object]], ako: float, stake: float) -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    file_exists = RESULTS_LOG_PATH.exists()
    fieldnames = [
        "timestamp",
        "league",
        "match",
        "market",
        "settlement",
        "line",
        "odds",
        "prob_pct",
        "ev_pct",
        "ako",
        "stake",
        "status",
    ]
    with RESULTS_LOG_PATH.open("a", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        if not file_exists:
            writer.writeheader()
        ts = datetime.now().isoformat(timespec="seconds")
        for r in coupon_rows:
            writer.writerow(
                {
                    "timestamp": ts,
                    "league": r["league"],
                    "match": r["match"],
                    "market": r["market"],
                    "settlement": r.get("settlement", "REG"),
                    "line": r["line"],
                    "odds": r["odds"],
                    "prob_pct": r["prob_pct"],
                    "ev_pct": r["ev_pct"],
                    "ako": round(ako, 3),
                    "stake": stake,
                    "status": "PENDING",
                }
            )


def _fmt_stats(
    stats: tuple[float | None, float | None, float | None, int], label_empty: str = "brak danych"
) -> tuple[str, str]:
    gf, ga, tot, n = stats
    if gf is None or ga is None or tot is None:
        return "—", label_empty
    return f"{tot:.2f}", f"GF {gf:.2f} / GA {ga:.2f} (n={n})"


def main() -> None:
    st.set_page_config(page_title="Hockey-Goals", layout="wide")
    st.title("Hockey-Goals — shrinkage do ligi, split dom/wyjazd, H2H i poprawka na OT/SO")

    registry = load_registry()
    hist = load_history()
    daily = load_daily()
    sheets = load_repo_workbook_sheets()

    if "coupon" not in st.session_state:
        st.session_state.coupon = []

    leagues_from_reg = (
        registry["league_canon"].dropna().astype(str).tolist()
        if "league_canon" in registry.columns and not registry.empty
        else []
    )
    leagues_from_hist = (
        hist["league_canon"].dropna().astype(str).tolist()
        if "league_canon" in hist.columns and not hist.empty
        else []
    )
    leagues_from_daily = (
        daily["league_canon"].dropna().astype(str).tolist()
        if "league_canon" in daily.columns and not daily.empty
        else []
    )
    league_options = list(dict.fromkeys(leagues_from_hist + leagues_from_reg + leagues_from_daily)) or ["NHL"]

    with st.sidebar:
        st.header("Liga i filtry")
        selected_league = st.selectbox("Liga", league_options)
        settlement = st.radio("Rozliczenie bramek", ["REG", "FT"], index=0, horizontal=True)
        prior_strength = st.slider("Siła ściągania do ligi (prior)", 2.0, 30.0, 12.0, 1.0)
        h2h_weight = st.slider("Waga H2H u gospodarza w sygnale", 0.0, 0.40, 0.15, 0.05)

        daily_filtered = (
            daily[daily["league_canon"].astype(str) == selected_league]
            if not daily.empty and "league_canon" in daily.columns
            else pd.DataFrame()
        )
        today_pairs = [
            f"{display_team_name(r['home_team'])} vs {display_team_name(r['away_team'])}"
            for _, r in daily_filtered.iterrows()
        ]
        st.text_area("Lista na dziś", value="\n".join(today_pairs[:20]), height=140)

        master_used = _first_existing(MASTER_CSV_CANDIDATES)
        xlsx_used = _first_existing(REPO_XLSX_CANDIDATES)
        st.caption(
            f"Master CSV: {master_used.name if master_used else 'brak'} • "
            f"XLSX: {xlsx_used.name if xlsx_used else 'brak'}"
        )

    coupon_count = len(st.session_state.coupon)
    tab_match, tab_top10, tab_coupon = st.tabs(
        ["Mecz dnia", "Top 10", f"Kupon ({coupon_count})"]
    )

    with tab_match:
        league_hist = (
            hist[hist["league_canon"].astype(str) == selected_league]
            if not hist.empty and "league_canon" in hist.columns
            else pd.DataFrame()
        )
        league_team_avg = league_baseline_team_goals(league_hist, fallback_team_avg=3.05, settlement=settlement)

        match_choices: dict[str, tuple[str, str, str]] = {}
        if not daily_filtered.empty:
            for idx, r in daily_filtered.iterrows():
                h = display_team_name(r.get("home_team", ""))
                a = display_team_name(r.get("away_team", ""))
                d = str(r.get("date", "")).strip() or datetime.today().strftime("%Y-%m-%d")
                st_txt = str(r.get("game_state", "")).strip()
                if h and a:
                    label = f"{d} | {h} vs {a}" + (f" ({st_txt})" if st_txt else "")
                    match_choices[f"{label} #{idx}"] = (h, a, d)

        st.subheader("Mecz dnia")
        teams_pool = sorted(
            list(
                dict.fromkeys(
                    (league_hist["home_display"].dropna().astype(str).tolist() if not league_hist.empty else [])
                    + (league_hist["away_display"].dropna().astype(str).tolist() if not league_hist.empty else [])
                )
            )
        )

        if match_choices:
            match_labels = list(match_choices.keys())
            picked_label = st.selectbox(
                "Dzisiejsze mecze (z pliku)",
                match_labels,
                index=0,
                format_func=lambda x: x.split(" #")[0],
            )
            home_team, away_team, match_date = match_choices[picked_label]
        else:
            st.info("Brak wpisu w daily_matches.csv — wybierz pary ręcznie z archiwum ligi.")
            c_h, c_a, c_d = st.columns(3)
            home_team = c_h.selectbox("Gospodarze", teams_pool, index=0 if teams_pool else None)
            away_default = 1 if len(teams_pool) > 1 else 0
            away_team = c_a.selectbox("Goście", teams_pool, index=away_default if teams_pool else None)
            match_date = c_d.text_input("Data", value=datetime.today().strftime("%Y-%m-%d"))

        st.caption(
            f"Liga: {selected_league}  •  Rozliczenie: {settlement}  •  Data: {match_date}  •  "
            f"Średnia ligowa (na drużynę): {league_team_avg:.2f} GF"
        )

        h_l10 = league_last_n_stats(league_hist, home_team, last_n=10, settlement=settlement)
        a_l10 = league_last_n_stats(league_hist, away_team, last_n=10, settlement=settlement)
        h_home_split = venue_split_stats(league_hist, home_team, "home", match_date, last_n=10, settlement=settlement)
        a_away_split = venue_split_stats(league_hist, away_team, "away", match_date, last_n=10, settlement=settlement)
        h_rest, h_b2b = team_rest_days(league_hist, home_team, match_date)
        a_rest, a_b2b = team_rest_days(league_hist, away_team, match_date)

        hl_val, hl_sub = _fmt_stats(h_l10, "brak L10")
        al_val, al_sub = _fmt_stats(a_l10, "brak L10")
        hs_val, hs_sub = _fmt_stats(h_home_split["season"], "brak sezonu dom")
        hhl_val, hhl_sub = _fmt_stats(h_home_split["last_n"], "brak L10 dom")
        as_val, as_sub = _fmt_stats(a_away_split["season"], "brak sezonu wyjazd")
        aal_val, aal_sub = _fmt_stats(a_away_split["last_n"], "brak L10 wyjazd")

        m1, m2 = st.columns(2)
        m1.metric(f"{home_team} — L10 (suma)", hl_val, hl_sub)
        m2.metric(f"{away_team} — L10 (suma)", al_val, al_sub)

        s1, s2 = st.columns(2)
        s1.metric(f"{home_team} — dom sezon", hs_val, hs_sub)
        s2.metric(f"{home_team} — dom L10", hhl_val, hhl_sub)

        s3, s4 = st.columns(2)
        s3.metric(f"{away_team} — wyjazd sezon", as_val, as_sub)
        s4.metric(f"{away_team} — wyjazd L10", aal_val, aal_sub)

        r1, r2 = st.columns(2)
        r1.metric(f"Odpoczynek {home_team}", f"{h_rest} d" if h_rest is not None else "—", "B2B" if h_b2b else "OK")
        r2.metric(f"Odpoczynek {away_team}", f"{a_rest} d" if a_rest is not None else "—", "B2B" if a_b2b else "OK")

        st.divider()
        st.subheader(f"Head-to-head — do 10 ostatnich meczów u gospodarza ({home_team})")
        h2h_stats, h2h_df, h2h_scope = h2h_at_home_summary(
            league_hist, home_team, away_team, limit=10, settlement=settlement
        )
        if int(h2h_stats["games"] or 0) == 0 and not hist.empty:
            h2h_stats, h2h_df, h2h_scope = h2h_at_home_summary(
                hist, home_team, away_team, limit=10, settlement=settlement
            )

        if int(h2h_stats["games"] or 0) == 0:
            st.caption("Brak meczów H2H w załadowanym archiwum.")
        else:
            st.caption(f"Źródło: {h2h_scope}  •  Wyniki ({settlement}): {h2h_stats['goals_seq']}")
            h1, h2, h3 = st.columns(3)
            h1.metric("Śr. bramek H2H", f"{float(h2h_stats['avg_total']):.2f}", f"mecze: {h2h_stats['games']}")
            h2.metric(f"GF {home_team} (H2H)", f"{float(h2h_stats['home_gf_avg']):.2f}", "w domu")
            h3.metric(f"GF {away_team} (H2H)", f"{float(h2h_stats['away_gf_avg']):.2f}", "u gospodarza")
            st.dataframe(h2h_df, use_container_width=True, hide_index=True)

        h_l10_gf, h_l10_ga, _, h_l10_n = h_l10
        a_l10_gf, a_l10_ga, _, a_l10_n = a_l10
        hs_gf, hs_ga, _, hs_n = h_home_split["season"]
        hhl_gf, hhl_ga, _, hhl_n = h_home_split["last_n"]
        as_gf, as_ga, _, as_n = a_away_split["season"]
        aal_gf, aal_ga, _, aal_n = a_away_split["last_n"]

        h_gf_shrunk = (
            0.40 * shrink_to_league(h_l10_gf, h_l10_n, league_team_avg, prior_strength)
            + 0.35 * shrink_to_league(hs_gf, hs_n, league_team_avg, prior_strength)
            + 0.25 * shrink_to_league(hhl_gf, hhl_n, league_team_avg, prior_strength)
        )
        h_ga_shrunk = (
            0.40 * shrink_to_league(h_l10_ga, h_l10_n, league_team_avg, prior_strength)
            + 0.35 * shrink_to_league(hs_ga, hs_n, league_team_avg, prior_strength)
            + 0.25 * shrink_to_league(hhl_ga, hhl_n, league_team_avg, prior_strength)
        )
        a_gf_shrunk = (
            0.40 * shrink_to_league(a_l10_gf, a_l10_n, league_team_avg, prior_strength)
            + 0.35 * shrink_to_league(as_gf, as_n, league_team_avg, prior_strength)
            + 0.25 * shrink_to_league(aal_gf, aal_n, league_team_avg, prior_strength)
        )
        a_ga_shrunk = (
            0.40 * shrink_to_league(a_l10_ga, a_l10_n, league_team_avg, prior_strength)
            + 0.35 * shrink_to_league(as_ga, as_n, league_team_avg, prior_strength)
            + 0.25 * shrink_to_league(aal_ga, aal_n, league_team_avg, prior_strength)
        )

        lam_home = max(0.5, (h_gf_shrunk + a_ga_shrunk) / 2.0)
        lam_away = max(0.5, (a_gf_shrunk + h_ga_shrunk) / 2.0)
        lam_total = lam_home + lam_away

        if int(h2h_stats["games"] or 0) > 0 and h2h_stats["avg_total"] is not None:
            h2h_tot = float(h2h_stats["avg_total"])
            h2h_n = int(h2h_stats["games"])
            eff_w = h2h_weight * (h2h_n / (h2h_n + 4.0))
            lam_total = (1.0 - eff_w) * lam_total + eff_w * h2h_tot
            ratio = lam_total / max(1.0, (lam_home + lam_away))
            lam_home *= ratio
            lam_away *= ratio

        st.divider()
        st.subheader("Kalkulator linii i EV%")
        market_options = ["Suma Over", "Gospodarze Over", "Goście Over"]
        k1, k2, k3, k4 = st.columns(4)
        market = k1.selectbox("Rynek", market_options, index=0)

        if market == "Suma Over":
            lines = [round(3.5 + i * 1.0, 1) for i in range(13)]
            default_line = 4.5
        else:
            lines = [round(0.5 + i * 1.0, 1) for i in range(8)]
            default_line = 2.5

        line = k2.selectbox("Linia", lines, index=lines.index(default_line))
        odds = k3.number_input("Kurs", min_value=1.01, max_value=20.0, value=1.85, step=0.05)

        if market == "Gospodarze Over":
            model_prob = poisson_over_prob(lam_home, line)
            proj_txt = f"λ dom: {lam_home:.2f}"
        elif market == "Goście Over":
            model_prob = poisson_over_prob(lam_away, line)
            proj_txt = f"λ goście: {lam_away:.2f}"
        else:
            model_prob = poisson_over_prob(lam_total, line)
            proj_txt = f"λ suma: {lam_total:.2f}"

        prob_pct = k4.number_input(
            "Prawdopodobieństwo (%)", min_value=1.0, max_value=99.0, value=round(model_prob * 100.0, 1), step=0.5
        )
        prob = prob_pct / 100.0
        fair_odds = (1.0 / prob) if prob > 0 else 0.0
        ev_pct = (prob * odds - 1.0) * 100.0

        st.caption(
            f"Sygnał modelu ({proj_txt}, {settlement}) • Fair z modelu: {(1.0 / model_prob):.2f}"
            if model_prob > 0
            else f"Sygnał: {proj_txt}"
        )

        e1, e2, e3 = st.columns(3)
        e1.metric("Fair Odds", f"{fair_odds:.2f}")
        e2.metric("EV%", f"{ev_pct:+.2f}%")
        e3.metric("Status", "+EV" if ev_pct >= 3.0 else ("BORDERLINE" if ev_pct > 0 else "PASS / FOMO"))

        st.markdown("#### Tendencja: na styk vs wyraźnie wyżej + poprawka OT/SO")
        comb_stats = over_clearance_stats_reg(league_hist, team=None, line=line, last_n=None, settlement=settlement)
        h_tend = over_clearance_stats_reg(league_hist, team=home_team, line=line, last_n=15, settlement=settlement)
        a_tend = over_clearance_stats_reg(league_hist, team=away_team, line=line, last_n=15, settlement=settlement)

        t1, t2, t3 = st.columns(3)
        t1.metric(
            f"Liga ({settlement}, {line})",
            f"{comb_stats['over_pct']:.1f}% Over",
            f"na styk: {comb_stats['bare_share_pct']:.0f}% | OT pułapki: {comb_stats['ot_trap_n']}",
        )
        t2.metric(
            f"{home_team} L15",
            f"{h_tend['clear_n']}/{h_tend['over_n']} wyżej",
            f"na styk ({math.floor(line)+1}): {h_tend['exact_n']} | Q: {h_tend['quality_idx']:.0f}",
        )
        t3.metric(
            f"{away_team} L15",
            f"{a_tend['clear_n']}/{a_tend['over_n']} wyżej",
            f"na styk ({math.floor(line)+1}): {a_tend['exact_n']} | Q: {a_tend['quality_idx']:.0f}",
        )

        if settlement == "REG" and (h_tend["ot_trap_n"] + a_tend["ot_trap_n"]) >= 4:
            st.warning(
                f"Uwaga na OT/SO: w ostatnich meczach tych drużyn było {h_tend['ot_trap_n'] + a_tend['ot_trap_n']} "
                f"pułapek typu 2:2 -> dogrywka/karne (nie liczą się w 60')."
            )
        if max(h_tend["bare_share_pct"], a_tend["bare_share_pct"]) >= 45.0 and line <= 5.5:
            st.info(
                "Wysoki udział overów „na styk” — przy tej linii preferuj drużyny z wyższym indeksem Q (wyraźne odjazdy)."
            )

        if st.button("Dodaj do kuponu", type="primary"):
            _add_to_coupon(
                {
                    "league": selected_league,
                    "match": f"{home_team} vs {away_team}",
                    "market": market,
                    "settlement": settlement,
                    "line": line,
                    "odds": float(odds),
                    "prob_pct": float(prob_pct),
                    "ev_pct": round(ev_pct, 2),
                }
            )
            st.rerun()

    with tab_top10:
        st.subheader("Top 10 — Europa Over 4.5 (z danego dnia)")
        available_dates = (
            sorted(
                pd.to_datetime(daily["date"], errors="coerce").dropna().dt.strftime("%Y-%m-%d").unique().tolist(),
                reverse=True,
            )
            if not daily.empty and "date" in daily.columns
            else []
        )
        default_date = "2026-12-28" if "2026-12-28" in available_dates else (
            available_dates[0] if available_dates else datetime.today().strftime("%Y-%m-%d")
        )

        c_dt, c_od = st.columns([2, 1])
        target_date = c_dt.selectbox(
            "Dzień terminarza",
            options=available_dates or [default_date],
            index=(available_dates.index(default_date) if default_date in available_dates else 0),
        )
        base_odds = c_od.number_input("Kurs referencyjny Over 4.5", min_value=1.10, max_value=5.00, value=1.65, step=0.05)

        top10_df = build_top10_over45(
            hist=hist,
            daily=daily,
            target_date=target_date,
            settlement=settlement,
            prior_strength=prior_strength,
            h2h_weight=h2h_weight,
            base_odds=base_odds,
            line=4.5,
        )

        if top10_df.empty:
            st.info("Brak meczów europejskich dla wybranego dnia w daily_matches.csv.")
        else:
            st.dataframe(
                top10_df[
                    ["rank", "league", "match", "lambda", "prob_pct", "fair_odds", "ev_pct", "q_idx", "bare_pct", "ot_trap", "status"]
                ],
                use_container_width=True,
                hide_index=True,
            )
            st.markdown("#### Szybkie dodawanie do zakładki Kupon")
            for _, row in top10_df.iterrows():
                col_txt, col_btn = st.columns([5, 1])
                col_txt.write(
                    f"**#{int(row['rank'])} | {row['league']}** — {row['match']} "
                    f"(λ {row['lambda']:.2f}, P: {row['prob_pct']:.1f}%, Q: {int(row['q_idx'])}, OT trap: {int(row['ot_trap'])}, {row['status']})"
                )
                if col_btn.button("Do kuponu", key=f"top10_add_{int(row['rank'])}_{row['league']}_{row['match']}"):
                    _add_to_coupon(
                        {
                            "league": str(row["league"]),
                            "match": str(row["match"]),
                            "market": "Suma Over",
                            "settlement": settlement,
                            "line": 4.5,
                            "odds": float(base_odds),
                            "prob_pct": float(row["prob_pct"]),
                            "ev_pct": float(row["ev_pct"]),
                        }
                    )
                    st.rerun()

    with tab_coupon:
        st.subheader("Kupon")
        coupon = st.session_state.coupon
        if not coupon:
            st.info("Kupon jest pusty. Wybierz mecz w zakładce Mecz dnia lub Top 10.")
        else:
            st.dataframe(pd.DataFrame(coupon), use_container_width=True, hide_index=True)
            for idx, item in enumerate(list(coupon)):
                c_info, c_rm = st.columns([6, 1])
                c_info.write(
                    f"{idx + 1}. **{item['league']}** — {item['match']} | {item['market']} {item['line']} "
                    f"({item['settlement']}) @ **{item['odds']:.2f}**"
                )
                if c_rm.button("Usuń", key=f"rm_coupon_{idx}"):
                    st.session_state.coupon.pop(idx)
                    st.rerun()

            ako = math.prod(float(item["odds"]) for item in coupon)
            stake = st.number_input("Stawka", min_value=1.0, max_value=10000.0, value=10.0, step=1.0)
            m_ako, m_ret = st.columns(2)
            m_ako.metric("AKO", f"{ako:.2f}")
            m_ret.metric("Potencjalny zwrot", f"{ako * stake:.2f}")

            b1, b2 = st.columns(2)
            if b1.button("Zapisz kupon do logu", type="primary"):
                append_coupon_log(coupon, ako=ako, stake=stake)
                st.success("Zapisano do data/results_log.csv")
            if b2.button("Wyczyść kupon"):
                st.session_state.coupon = []
                st.rerun()

        if sheets:
            st.divider()
            with st.expander("Audyt / tabele z XLSX"):
                sheet_name = st.selectbox("Arkusz", list(sheets.keys()))
                st.dataframe(sheets[sheet_name], use_container_width=True, hide_index=True)


if __name__ == "__main__":
    main()
