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
    "czechy 1": "Czechy 1",
    "extraliga": "Czechy 1",
    "tipsport extraliga": "Czechy 1",
    "czechy 2": "Czechy 2",
    "1. liga": "Czechy 2",
    "chance liga": "Czechy 2",
    "slowacja 1": "Slowacja 1",
    "tipos extraliga": "Slowacja 1",
    "tipsport liga": "Slowacja 1",
    "slowacja 2": "Slowacja 2",
    "shl": "Slowacja 2",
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
    if MATCHES_DIR.exists():
        for y in years:
            p = MATCHES_DIR / f"hockey_matches_{y}.csv"
            if p.exists():
                tmp = pd.read_csv(p, low_memory=False)
                tmp["season_year"] = y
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
                "season_year",
            ]
        )
    df = pd.concat(frames, ignore_index=True)
    df["date_dt"] = pd.to_datetime(df["date"], errors="coerce")
    df["home_goals_num"] = pd.to_numeric(df["home_goals"], errors="coerce")
    df["away_goals_num"] = pd.to_numeric(df["away_goals"], errors="coerce")
    df["league_canon"] = df["league"].map(_norm_league)
    df["home_display"] = df["home_team"].map(display_team_name)
    df["away_display"] = df["away_team"].map(display_team_name)
    df["home_norm"] = df["home_team"].map(_norm_team)
    df["away_norm"] = df["away_team"].map(_norm_team)
    return df.dropna(subset=["date_dt"]).sort_values("date_dt")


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


def h2h_summary_and_df(
    source_hist: pd.DataFrame, home: str, away: str, limit: int = 10
) -> tuple[dict[str, object], pd.DataFrame]:
    empty_stats: dict[str, object] = {
        "games": 0,
        "avg_total": None,
        "home_gf_avg": None,
        "away_gf_avg": None,
        "home_goals_sum": 0,
        "away_goals_sum": 0,
        "goals_seq": "",
    }
    if source_hist.empty or not home or not away:
        return empty_stats, pd.DataFrame()
    hn, an = _norm_team(home), _norm_team(away)
    mask = ((source_hist["home_norm"] == hn) & (source_hist["away_norm"] == an)) | (
        (source_hist["home_norm"] == an) & (source_hist["away_norm"] == hn)
    )
    sub = source_hist.loc[mask].dropna(subset=["home_goals_num", "away_goals_num"]).tail(limit)
    if sub.empty:
        return empty_stats, pd.DataFrame()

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
        "home_goals_sum": int(sum(h_goals)),
        "away_goals_sum": int(sum(a_goals)),
        "goals_seq": "  •  ".join(reversed(seq_items)),
    }

    view = pd.DataFrame(
        {
            "date": sub["date"],
            "home_team": sub["home_display"] if "home_display" in sub.columns else sub["home_team"].map(display_team_name),
            "away_team": sub["away_display"] if "away_display" in sub.columns else sub["away_team"].map(display_team_name),
            "wynik": [f"{int(hg)}:{int(ag)}" for hg, ag in zip(sub["home_goals_num"], sub["away_goals_num"])],
            "suma": (sub["home_goals_num"] + sub["away_goals_num"]).astype(int),
        }
    ).iloc[::-1]
    return stats, view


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


def _fmt_l10(stats: tuple[float | None, float | None, float | None, int]) -> tuple[str, str]:
    gf, ga, tot, n = stats
    if gf is None or ga is None or tot is None:
        return "—", "brak meczów w lidze"
    return f"{tot:.2f}", f"strzelone {gf:.2f} / stracone {ga:.2f} (n={n})"


def main() -> None:
    st.set_page_config(page_title="Hockey-Goals", layout="wide")
    st.title("Hockey-Goals — L10 w lidze, H2H i EV%")

    registry = load_registry()
    hist = load_history()
    daily = load_daily()

    if "coupon" not in st.session_state:
        st.session_state.coupon = []

    leagues_from_reg = (
        registry["league_canon"].dropna().astype(str).tolist()
        if "league_canon" in registry.columns and not registry.empty
        else []
    )
    leagues_from_daily = (
        daily["league_canon"].dropna().astype(str).tolist()
        if "league_canon" in daily.columns and not daily.empty
        else []
    )
    league_options = list(dict.fromkeys(leagues_from_reg + leagues_from_daily)) or ["NHL"]

    with st.sidebar:
        st.header("Liga i filtry")
        selected_league = st.selectbox("Liga", league_options)
        daily_filtered = (
            daily[daily["league_canon"].astype(str) == selected_league]
            if not daily.empty and "league_canon" in daily.columns
            else pd.DataFrame()
        )
        today_pairs = [
            f"{display_team_name(r['home_team'])} vs {display_team_name(r['away_team'])}"
            for _, r in daily_filtered.iterrows()
        ]
        st.text_area("Lista na dziś", value="\n".join(today_pairs[:20]), height=160)

    league_hist = (
        hist[hist["league_canon"].astype(str) == selected_league]
        if not hist.empty and "league_canon" in hist.columns
        else pd.DataFrame()
    )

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
            st.warning("Brak dzisiejszych meczów w pliku dla wybranej ligi.")
            teams_pool = sorted(
                list(
                    dict.fromkeys(
                        (league_hist["home_display"].dropna().astype(str).tolist() if not league_hist.empty else [])
                        + (league_hist["away_display"].dropna().astype(str).tolist() if not league_hist.empty else [])
                    )
                )
            )
            home_team = teams_pool[0] if teams_pool else "Home"
            away_team = teams_pool[1] if len(teams_pool) > 1 else home_team
            match_date = datetime.today().strftime("%Y-%m-%d")

        st.caption(f"Liga: {selected_league}  •  Data: {match_date}  •  Średnie liczone wyłącznie z meczów tej ligi")

        h_l10 = league_last_n_stats(league_hist, home_team, last_n=10)
        a_l10 = league_last_n_stats(league_hist, away_team, last_n=10)
        h_rest, h_b2b = team_rest_days(league_hist, home_team, match_date)
        a_rest, a_b2b = team_rest_days(league_hist, away_team, match_date)

        hl_val, hl_sub = _fmt_l10(h_l10)
        al_val, al_sub = _fmt_l10(a_l10)

        m1, m2 = st.columns(2)
        m1.metric(f"{home_team} — L10 w lidze", hl_val, hl_sub)
        m2.metric(f"{away_team} — L10 w lidze", al_val, al_sub)

        r1, r2 = st.columns(2)
        r1.metric(f"Odpoczynek {home_team}", f"{h_rest} d" if h_rest is not None else "—", "Back-to-back" if h_b2b else "OK")
        r2.metric(f"Odpoczynek {away_team}", f"{a_rest} d" if a_rest is not None else "—", "Back-to-back" if a_b2b else "OK")

        st.divider()
        st.subheader("Head-to-head — bramki w ostatnich meczach")
        h2h_scope = "liga"
        h2h_stats, h2h_df = h2h_summary_and_df(league_hist, home_team, away_team, limit=10)
        if int(h2h_stats["games"] or 0) == 0 and not hist.empty:
            h2h_stats, h2h_df = h2h_summary_and_df(hist, home_team, away_team, limit=10)
            h2h_scope = "wszystkie pliki (2022–2026)"

        if int(h2h_stats["games"] or 0) == 0:
            st.caption("Brak meczów H2H dla tej pary w załadowanych plikach (2022–2026).")
        else:
            st.caption(f"Źródło H2H: {h2h_scope}  •  Ostatnie wyniki (suma): {h2h_stats['goals_seq']}")
            h1, h2, h3 = st.columns(3)
            h1.metric("Śr. bramek H2H", f"{float(h2h_stats['avg_total']):.2f}", f"mecze: {h2h_stats['games']}")
            h2.metric(f"{home_team} w H2H", f"{float(h2h_stats['home_gf_avg']):.2f}", f"suma: {h2h_stats['home_goals_sum']}")
            h3.metric(f"{away_team} w H2H", f"{float(h2h_stats['away_gf_avg']):.2f}", f"suma: {h2h_stats['away_goals_sum']}")
            st.dataframe(h2h_df, use_container_width=True, hide_index=True)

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

        h_gf, h_ga, _, _ = h_l10
        a_gf, a_ga, _, _ = a_l10
        if h_gf is not None and h_ga is not None and a_gf is not None and a_ga is not None:
            lam_h = max(0.5, (h_gf + a_ga) / 2.0)
            lam_a = max(0.5, (a_gf + h_ga) / 2.0)
            if market == "Gospodarze Over":
                model_prob = poisson_over_prob(lam_h, line)
            elif market == "Goście Over":
                model_prob = poisson_over_prob(lam_a, line)
            else:
                model_prob = poisson_over_prob(lam_h + lam_a, line)
            default_prob_pct = round(model_prob * 100.0, 1)
        else:
            default_prob_pct = 50.0

        prob_pct = k4.number_input(
            "Prawdopodobieństwo (%)", min_value=1.0, max_value=99.0, value=float(default_prob_pct), step=0.5
        )
        prob = prob_pct / 100.0
        fair_odds = (1.0 / prob) if prob > 0 else 0.0
        ev_pct = (prob * odds - 1.0) * 100.0

        e1, e2, e3 = st.columns(3)
        e1.metric("Fair Odds", f"{fair_odds:.2f}")
        e2.metric("EV%", f"{ev_pct:+.2f}%")
        e3.metric("Status", "+EV" if ev_pct > 0 else "PASS / FOMO")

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


if __name__ == "__main__":
    main()
