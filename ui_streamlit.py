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
    if "reg_total_goals" not in out.columns and "finish_type" in out.columns:
        ot_so = out["finish_type"].astype(str).str.upper().isin(["OT", "SO"])
        out["reg_total_goals"] = (out["total_goals"] - 1).where(ot_so, out["total_goals"])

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
    xl = pd.ExcelFile(repo_xlsx)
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


def _calc_gf_ga_total(sub: pd.DataFrame, tn: str) -> tuple[float | None, float | None, float | None, int]:
    if sub.empty:
        return None, None, None, 0
    gf: list[float] = []
    ga: list[float] = []
    for _, row in sub.iterrows():
        if row["home_norm"] == tn:
            gf.append(float(row["home_goals_num"]))
            ga.append(float(row["away_goals_num"]))
        else:
            gf.append(float(row["away_goals_num"]))
            ga.append(float(row["home_goals_num"]))
    n = len(gf)
    avg_gf = sum(gf) / n
    avg_ga = sum(ga) / n
    avg_tot = sum(g + a for g, a in zip(gf, ga)) / n
    return avg_gf, avg_ga, avg_tot, n


def league_baseline_team_goals(league_hist: pd.DataFrame, fallback_team_avg: float = 3.05) -> float:
    if league_hist.empty:
        return fallback_team_avg
    valid = league_hist.dropna(subset=["home_goals_num", "away_goals_num"])
    if valid.empty:
        return fallback_team_avg
    avg_total = float((valid["home_goals_num"] + valid["away_goals_num"]).mean())
    return max(1.5, avg_total / 2.0)


def shrink_to_league(
    val: float | None, n: int, league_team_avg: float, prior_strength: float = 10.0
) -> float:
    if val is None or n <= 0:
        return league_team_avg
    weight = n / (n + prior_strength)
    return weight * val + (1.0 - weight) * league_team_avg


def league_last_n_stats(
    league_hist: pd.DataFrame, team: str, last_n: int = 10
) -> tuple[float | None, float | None, float | None, int]:
    if league_hist.empty or not team:
        return None, None, None, 0
    tn = _norm_team(team)
    valid = league_hist[(league_hist["home_norm"] == tn) | (league_hist["away_norm"] == tn)].dropna(
        subset=["home_goals_num", "away_goals_num"]
    )
    if valid.empty:
        return None, None, None, 0
    return _calc_gf_ga_total(valid.tail(last_n), tn)


def venue_split_stats(
    league_hist: pd.DataFrame,
    team: str,
    side: str,
    match_date_str: str,
    last_n: int = 10,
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
        "season": _calc_gf_ga_total(season_df, tn),
        "last_n": _calc_gf_ga_total(side_df.tail(last_n), tn),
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
    source_hist: pd.DataFrame, home: str, away: str, limit: int = 10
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

    totals: list[float] = []
    h_goals: list[float] = []
    a_goals: list[float] = []
    seq_items: list[str] = []

    for _, r in sub.iterrows():
        hg = float(r["home_goals_num"])
        ag = float(r["away_goals_num"])
        tot = hg + ag
        totals.append(tot)
        seq_items.append(f"{int(hg)}:{int(ag)} ({int(tot)})")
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
            "wynik": [f"{int(hg)}:{int(ag)}" for hg, ag in zip(sub["home_goals_num"], sub["away_goals_num"])],
            "suma": (sub["home_goals_num"] + sub["away_goals_num"]).astype(int),
        }
    ).iloc[::-1]
    return stats, view, scope


def poisson_over_prob(lam: float, line: float) -> float:
    total_lam = max(0.2, lam)
    cutoff = math.floor(line)
    cdf = sum(math.exp(-total_lam) * (total_lam**k) / math.factorial(k) for k in range(cutoff + 1))
    return max(0.0, min(1.0, 1.0 - cdf))


def append_coupon_log(coupon_rows: list[dict[str, object]], ako: float, stake: float) -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    file_exists = RESULTS_LOG_PATH.exists()
    fieldnames = [
        "timestamp",
        "league",
        "match",
        "market",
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
    st.title("Hockey-Goals — shrinkage do ligi, split dom/wyjazd i H2H")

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

    league_hist = (
        hist[hist["league_canon"].astype(str) == selected_league]
        if not hist.empty and "league_canon" in hist.columns
        else pd.DataFrame()
    )
    league_team_avg = league_baseline_team_goals(league_hist, fallback_team_avg=3.05)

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

    col_left, col_right = st.columns([2, 1])

    with col_left:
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
            f"Liga: {selected_league}  •  Data: {match_date}  •  Średnia ligowa (na drużynę): {league_team_avg:.2f} GF"
        )

        h_l10 = league_last_n_stats(league_hist, home_team, last_n=10)
        a_l10 = league_last_n_stats(league_hist, away_team, last_n=10)
        h_home_split = venue_split_stats(league_hist, home_team, "home", match_date, last_n=10)
        a_away_split = venue_split_stats(league_hist, away_team, "away", match_date, last_n=10)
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
        h2h_stats, h2h_df, h2h_scope = h2h_at_home_summary(league_hist, home_team, away_team, limit=10)
        if int(h2h_stats["games"] or 0) == 0 and not hist.empty:
            h2h_stats, h2h_df, h2h_scope = h2h_at_home_summary(hist, home_team, away_team, limit=10)

        if int(h2h_stats["games"] or 0) == 0:
            st.caption("Brak meczów H2H w załadowanym archiwum.")
        else:
            st.caption(f"Źródło: {h2h_scope}  •  Wyniki (suma): {h2h_stats['goals_seq']}")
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
            default_line = 5.5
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

        st.caption(f"Sygnał modelu ({proj_txt}) • Fair z modelu: {(1.0 / model_prob):.2f}" if model_prob > 0 else f"Sygnał: {proj_txt}")

        e1, e2, e3 = st.columns(3)
        e1.metric("Fair Odds", f"{fair_odds:.2f}")
        e2.metric("EV%", f"{ev_pct:+.2f}%")
        e3.metric("Status", "+EV" if ev_pct >= 3.0 else ("BORDERLINE" if ev_pct > 0 else "PASS / FOMO"))

        if st.button("Dodaj do kuponu", type="primary"):
            st.session_state.coupon.append(
                {
                    "league": selected_league,
                    "match": f"{home_team} vs {away_team}",
                    "market": market,
                    "line": line,
                    "odds": float(odds),
                    "prob_pct": float(prob_pct),
                    "ev_pct": round(ev_pct, 2),
                }
            )
            st.rerun()

    with col_right:
        st.subheader("Kupon testowy")
        coupon = st.session_state.coupon
        if not coupon:
            st.info("Brak pozycji na kuponie.")
        else:
            st.dataframe(pd.DataFrame(coupon), use_container_width=True, hide_index=True)
            ako = math.prod(float(item["odds"]) for item in coupon)
            stake = st.number_input("Stawka", min_value=1.0, max_value=10000.0, value=10.0, step=1.0)
            st.metric("AKO", f"{ako:.2f}")
            st.metric("Potencjalny zwrot", f"{ako * stake:.2f}")

            b1, b2 = st.columns(2)
            if b1.button("Zapisz kupon do logu"):
                append_coupon_log(coupon, ako=ako, stake=stake)
                st.success("Zapisano do data/results_log.csv")
            if b2.button("Wyczyść kupon"):
                st.session_state.coupon = []
                st.rerun()

        if sheets:
            with st.expander("Audyt / tabele z XLSX"):
                sheet_name = st.selectbox("Arkusz", list(sheets.keys()))
                st.dataframe(sheets[sheet_name], use_container_width=True, hide_index=True)


if __name__ == "__main__":
    main()
