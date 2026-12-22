from __future__ import annotations

import csv
import math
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


def _norm_team(name: str) -> str:
    raw = str(name or "").strip()
    upper = raw.upper()
    if upper in NHL_ABBREV_MAP:
        return NHL_ABBREV_MAP[upper].lower()
    return " ".join(raw.lower().split())


@st.cache_data(ttl=3600)
def load_registry() -> pd.DataFrame:
    if not REGISTRY_PATH.exists():
        return pd.DataFrame(
            columns=["league", "typical_start", "rink_type", "pace_index", "altitude_m", "notes"]
        )
    return pd.read_csv(REGISTRY_PATH)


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
            columns=["date", "league", "home_team", "away_team", "home_goals", "away_goals", "game_state", "season_year"]
        )
    df = pd.concat(frames, ignore_index=True)
    df["date_dt"] = pd.to_datetime(df["date"], errors="coerce")
    df["home_goals_num"] = pd.to_numeric(df["home_goals"], errors="coerce")
    df["away_goals_num"] = pd.to_numeric(df["away_goals"], errors="coerce")
    df["home_norm"] = df["home_team"].map(_norm_team)
    df["away_norm"] = df["away_team"].map(_norm_team)
    return df.dropna(subset=["date_dt"]).sort_values("date_dt")


@st.cache_data(ttl=300)
def load_daily() -> pd.DataFrame:
    if not DAILY_PATH.exists():
        return pd.DataFrame(
            columns=["date", "league", "home_team", "away_team", "home_goals", "away_goals", "game_state"]
        )
    return pd.read_csv(DAILY_PATH, low_memory=False)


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


def team_goal_summary(
    hist: pd.DataFrame, team: str, current_year: int = 2026, last_n: int = 10
) -> dict[str, tuple[float | None, float | None, float | None, int]]:
    tn = _norm_team(team)
    empty = (None, None, None, 0)
    if hist.empty or not team:
        return {"season": empty, "last_n": empty}

    valid = hist[(hist["home_norm"] == tn) | (hist["away_norm"] == tn)].dropna(
        subset=["home_goals_num", "away_goals_num"]
    )
    if valid.empty:
        return {"season": empty, "last_n": empty}

    season_sub = valid[valid["season_year"] == current_year] if "season_year" in valid.columns else valid
    if season_sub.empty:
        season_sub = valid

    last_sub = valid.tail(last_n)
    return {
        "season": _calc_gf_ga_total(season_sub, tn),
        "last_n": _calc_gf_ga_total(last_sub, tn),
    }


def team_rest_days(hist: pd.DataFrame, team: str, match_date_str: str) -> tuple[int | None, bool]:
    if hist.empty or not team:
        return None, False
    try:
        target = pd.to_datetime(match_date_str)
    except Exception:
        target = pd.Timestamp.today().normalize()
    tn = _norm_team(team)
    sub = hist[((hist["home_norm"] == tn) | (hist["away_norm"] == tn)) & (hist["date_dt"] < target)]
    if sub.empty:
        return None, False
    last_dt = sub["date_dt"].max()
    days = int((target.normalize() - last_dt.normalize()).days)
    return days, days <= 1


def h2h_history(hist: pd.DataFrame, home: str, away: str, limit: int = 8) -> pd.DataFrame:
    if hist.empty or not home or not away:
        return pd.DataFrame()
    hn, an = _norm_team(home), _norm_team(away)
    mask = ((hist["home_norm"] == hn) & (hist["away_norm"] == an)) | (
        (hist["home_norm"] == an) & (hist["away_norm"] == hn)
    )
    cols = ["date", "league", "home_team", "away_team", "home_goals", "away_goals", "game_state"]
    available = [c for c in cols if c in hist.columns]
    return hist.loc[mask, available].tail(limit).iloc[::-1]


def poisson_over_prob(lam_home: float, lam_away: float, line: float) -> float:
    total_lam = max(0.2, lam_home + lam_away)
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


def _fmt_avg(stats: tuple[float | None, float | None, float | None, int]) -> tuple[str, str]:
    gf, ga, tot, n = stats
    if gf is None or ga is None or tot is None:
        return "—", "brak historii"
    return f"{tot:.2f}", f"strzelone {gf:.2f} / stracone {ga:.2f} (n={n})"


def main() -> None:
    st.set_page_config(page_title="Hockey-Goals", layout="wide")
    st.title("Hockey-Goals — średnie bramek i EV%")

    registry = load_registry()
    hist = load_history()
    daily = load_daily()

    if "coupon" not in st.session_state:
        st.session_state.coupon = []

    leagues_from_reg = registry["league"].dropna().astype(str).tolist() if not registry.empty else []
    leagues_from_daily = daily["league"].dropna().astype(str).tolist() if not daily.empty else []
    league_options = list(dict.fromkeys(leagues_from_reg + leagues_from_daily)) or ["NHL"]

    with st.sidebar:
        st.header("Liga i filtry")
        selected_league = st.selectbox("Liga", league_options)
        daily_filtered = daily[daily["league"].astype(str) == selected_league] if not daily.empty else pd.DataFrame()
        today_pairs = [f"{r['home_team']} vs {r['away_team']}" for _, r in daily_filtered.iterrows()]
        st.text_area("Lista na dziś", value="\n".join(today_pairs[:20]), height=160)

    league_hist = hist[hist["league"].astype(str) == selected_league] if not hist.empty else pd.DataFrame()
    if league_hist.empty:
        league_hist = hist

    match_choices: dict[str, tuple[str, str, str]] = {}
    if not daily_filtered.empty:
        for idx, r in daily_filtered.iterrows():
            h = str(r.get("home_team", "")).strip()
            a = str(r.get("away_team", "")).strip()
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
                        (league_hist["home_team"].dropna().astype(str).tolist() if not league_hist.empty else [])
                        + (league_hist["away_team"].dropna().astype(str).tolist() if not league_hist.empty else [])
                    )
                )
            )
            home_team = teams_pool[0] if teams_pool else "Home"
            away_team = teams_pool[1] if len(teams_pool) > 1 else home_team
            match_date = datetime.today().strftime("%Y-%m-%d")

        st.caption(f"Data meczu: {match_date}  •  GF = strzelone, GA = stracone, suma = łączna średnia bramek w meczu")

        h_sum = team_goal_summary(league_hist, home_team, current_year=2026, last_n=10)
        a_sum = team_goal_summary(league_hist, away_team, current_year=2026, last_n=10)
        h_rest, h_b2b = team_rest_days(league_hist, home_team, match_date)
        a_rest, a_b2b = team_rest_days(league_hist, away_team, match_date)

        hs_val, hs_sub = _fmt_avg(h_sum["season"])
        hl_val, hl_sub = _fmt_avg(h_sum["last_n"])
        as_val, as_sub = _fmt_avg(a_sum["season"])
        al_val, al_sub = _fmt_avg(a_sum["last_n"])

        m1, m2 = st.columns(2)
        m1.metric(f"{home_team} — średnia sezon", hs_val, hs_sub)
        m2.metric(f"{home_team} — ostatnie 10", hl_val, hl_sub)

        m3, m4 = st.columns(2)
        m3.metric(f"{away_team} — średnia sezon", as_val, as_sub)
        m4.metric(f"{away_team} — ostatnie 10", al_val, al_sub)

        r1, r2 = st.columns(2)
        r1.metric(f"Odpoczynek {home_team}", f"{h_rest} d" if h_rest is not None else "—", "Back-to-back" if h_b2b else "OK")
        r2.metric(f"Odpoczynek {away_team}", f"{a_rest} d" if a_rest is not None else "—", "Back-to-back" if a_b2b else "OK")

        st.divider()
        st.subheader("Kalkulator linii i EV%")
        lines = [round(3.5 + i * 1.0, 1) for i in range(13)]
        k1, k2, k3, k4 = st.columns(4)
        market = k1.selectbox("Rynek", ["Over", "Under"])
        line = k2.selectbox("Linia", lines, index=lines.index(4.5))
        odds = k3.number_input("Kurs", min_value=1.01, max_value=20.0, value=1.85, step=0.05)

        h_gf, h_ga, _, _ = h_sum["last_n"]
        a_gf, a_ga, _, _ = a_sum["last_n"]
        if h_gf is not None and h_ga is not None and a_gf is not None and a_ga is not None:
            lam_h = max(0.5, (h_gf + a_ga) / 2.0)
            lam_a = max(0.5, (a_gf + h_ga) / 2.0)
            p_over = poisson_over_prob(lam_h, lam_a, line)
            model_prob = p_over if market == "Over" else (1.0 - p_over)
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

        st.divider()
        st.subheader("H2H (ostatnie mecze)")
        h2h_df = h2h_history(league_hist, home_team, away_team, limit=8)
        if h2h_df.empty:
            st.caption("Brak historycznych meczów H2H w załadowanym oknie (2022–2026).")
        else:
            st.dataframe(h2h_df, use_container_width=True, hide_index=True)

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
