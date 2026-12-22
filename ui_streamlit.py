from __future__ import annotations

import csv
from datetime import date
from pathlib import Path
from typing import Any

import pandas as pd
import streamlit as st

ROOT = Path(__file__).resolve().parent
DATA_DIR = ROOT / "data"
REG_PATH = DATA_DIR / "leagues_registry.csv"
DAILY_PATH = DATA_DIR / "daily_matches.csv"
MATCHES_DIR = DATA_DIR / "hockey"
LOG_PATH = ROOT / "results_log.csv"

st.set_page_config(page_title="Hockey-Goals — Analytics", layout="wide")


def _norm(s: Any) -> str:
    return " ".join(str(s or "").lower().replace("-", " ").split())


def _num(v: Any, default: float = 0.0) -> float:
    try:
        return default if v is None or v == "" else float(v)
    except (TypeError, ValueError):
        return default


@st.cache_data(ttl=3600)
def load_leagues() -> pd.DataFrame:
    if not REG_PATH.exists():
        return pd.DataFrame()
    df = pd.read_csv(REG_PATH)
    df["sort_key"] = df.get("typical_start", "99-99").fillna("99-99").astype(str)
    return df.sort_values(["sort_key", "league"]).reset_index(drop=True)


@st.cache_data(ttl=3600)
def load_history(years: tuple[int, ...] = (2024, 2025, 2026)) -> pd.DataFrame:
    frames = []
    if MATCHES_DIR.exists():
        for y in years:
            p = MATCHES_DIR / f"hockey_matches_{y}.csv"
            if p.exists():
                tmp = pd.read_csv(p, low_memory=False)
                tmp["season_year"] = y
                frames.append(tmp)
    return pd.concat(frames, ignore_index=True) if frames else pd.DataFrame()


@st.cache_data(ttl=600)
def load_daily() -> pd.DataFrame:
    if not DAILY_PATH.exists():
        return pd.DataFrame()
    try:
        return pd.read_csv(DAILY_PATH)
    except Exception:
        return pd.DataFrame()


def team_goal_stats(hist: pd.DataFrame, team: str, league: str, window: int) -> dict[str, float | None]:
    t = _norm(team)
    if hist.empty or not t or not {"home_team", "away_team", "home_goals", "away_goals"}.issubset(hist.columns):
        return {"gf": None, "ga": None}
    df = hist.copy()
    if "league" in df.columns and league:
        sub = df[df["league"].apply(_norm) == _norm(league)]
        if not sub.empty:
            df = sub
    if "date" in df.columns:
        df = df.sort_values("date")
    vals = []
    for _, r in df.iterrows():
        if _norm(r["home_team"]) == t:
            vals.append((_num(r["home_goals"], -1), _num(r["away_goals"], -1)))
        elif _norm(r["away_team"]) == t:
            vals.append((_num(r["away_goals"], -1), _num(r["home_goals"], -1)))
    vals = [(gf, ga) for gf, ga in vals if gf >= 0 and ga >= 0][-window:]
    if not vals:
        return {"gf": None, "ga": None}
    return {
        "gf": round(sum(x[0] for x in vals) / len(vals), 2),
        "ga": round(sum(x[1] for x in vals) / len(vals), 2),
    }


def team_rest_days(hist: pd.DataFrame, team: str, ref_date: date | None = None) -> int | None:
    if hist.empty or "date" not in hist.columns or not {"home_team", "away_team"}.issubset(hist.columns):
        return None
    t = _norm(team)
    target = ref_date or date.today()
    mask = (hist["home_team"].apply(_norm) == t) | (hist["away_team"].apply(_norm) == t)
    sub = hist.loc[mask, "date"].dropna()
    if sub.empty:
        return None
    dates = pd.to_datetime(sub, errors="coerce").dropna().dt.date
    past = [d for d in dates if d < target]
    if not past:
        return None
    return (target - max(past)).days


def rest_label(days: int | None) -> str:
    if days is None:
        return "—"
    if days <= 1:
        return "B2B (1 dzień)"
    return f"{days} dni"


def parse_pairs(raw: str) -> list[tuple[str, str]]:
    out = []
    for line in (raw or "").splitlines():
        line = line.strip()
        if not line:
            continue
        sep = " vs " if " vs " in line.lower() else (" - " if " - " in line else None)
        if sep:
            i = line.lower().find(sep.lower())
            a, b = line[:i].strip(), line[i + len(sep) :].strip()
            if a and b:
                out.append((a, b))
    return out


def append_log(row: dict[str, Any]) -> None:
    fields = ["league", "team_a", "team_b", "scope", "line", "prob", "odds", "fair_odds", "ev_pct"]
    exists = LOG_PATH.exists()
    with LOG_PATH.open("a", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields)
        if not exists:
            w.writeheader()
        w.writerow({k: row.get(k, "") for k in fields})


def render_coupon() -> None:
    coupon: list[dict[str, Any]] = st.session_state.setdefault("coupon", [])
    if not coupon:
        st.info("Kupon jest pusty.")
        return
    ako, p_joint, ev_sum = 1.0, 1.0, 0.0
    for i, item in enumerate(coupon):
        o = max(1.01, _num(item.get("odds"), 1.0))
        p = min(0.99, max(0.01, _num(item.get("prob"), 0.5)))
        ev = _num(item.get("ev_pct"))
        ako *= o
        p_joint *= p
        ev_sum += ev
        c1, c2, c3, c4 = st.columns([5, 1.5, 1.5, 1])
        c1.markdown(f"**{i + 1}. {item['team_a']} vs {item['team_b']}**  \n`{item['scope']} · Over {item['line']}`")
        c2.metric("Kurs", f"{o:.2f}")
        c3.metric("EV", f"{ev:+.2f}%")
        if c4.button("Usuń", key=f"del_{i}"):
            coupon.pop(i)
            st.rerun()
    st.divider()
    s1, s2, s3 = st.columns(3)
    s1.metric("AKO", f"{ako:.2f}")
    s2.metric("EV kuponu", f"{(p_joint * ako - 1.0) * 100.0:+.2f}%")
    s3.metric("Suma EV", f"{ev_sum:+.2f}%")
    if st.button("Wyczyść kupon"):
        coupon.clear()
        st.rerun()


def main() -> None:
    st.title("Hockey-Goals — Analytics")
    leagues = load_leagues()
    hist = load_history()
    daily = load_daily()

    st.sidebar.header("Liga i filtry")
    if leagues.empty:
        st.warning("Brak data/leagues_registry.csv")
        return
    opts = [f"{r['typical_start']} | {r['league']}" for _, r in leagues.iterrows()]
    sel = leagues.iloc[opts.index(st.sidebar.selectbox("Liga", opts))]
    league = str(sel["league"])
    window = st.sidebar.slider("Okno ostatnich meczów", 3, 25, 10)
    only_b2b = st.sidebar.checkbox("Tylko mecze z B2B", value=False)

    default_txt = ""
    if not daily.empty and {"home_team", "away_team"}.issubset(daily.columns):
        default_txt = "\n".join(f"{r['home_team']} vs {r['away_team']}" for _, r in daily.iterrows())
    pairs = parse_pairs(
        st.sidebar.text_area(
            "Lista na dziś",
            value=default_txt or "Boston Bruins vs Toronto Maple Leafs",
            height=110,
        )
    )

    if only_b2b and pairs and not hist.empty and "date" in hist.columns:
        filtered = []
        for a, b in pairs:
            ra = team_rest_days(hist, a)
            rb = team_rest_days(hist, b)
            if (ra is not None and ra <= 1) or (rb is not None and rb <= 1):
                filtered.append((a, b))
        pairs = filtered

    count = len(st.session_state.get("coupon", []))
    t1, t2 = st.tabs(["Specyfikacja i historia", f"Kupon ({count})"])
    with t1:
        c1, c2, c3 = st.columns(3)
        c1.metric("Lodowisko", str(sel.get("rink_type", "—")))
        c2.metric("Pace Index", str(sel.get("pace_index", "—")))
        c3.metric("Wysokość (m)", str(sel.get("altitude_m", "—")))
        if pd.notna(sel.get("notes")):
            st.caption(str(sel["notes"]))
        if not hist.empty and "season_year" in hist.columns:
            yrs = sorted(hist["season_year"].dropna().unique().tolist(), reverse=True)
            yr = st.selectbox("Sezon", yrs)
            sub = hist[hist["season_year"] == yr]
            if not sub.empty:
                st.dataframe(sub.head(30), use_container_width=True, hide_index=True)
    with t2:
        render_coupon()

    st.markdown("### Mecz dnia — bramki")
    if not pairs:
        st.info("Brak meczów do wyświetlenia (sprawdź listę lub wyłącz filtr B2B).")
        return
    labels = [f"{a} vs {b}" for a, b in pairs]
    team_a, team_b = pairs[labels.index(st.selectbox("Wybierz mecz", labels))]

    sa = team_goal_stats(hist, team_a, league, window)
    sb = team_goal_stats(hist, team_b, league, window)
    ra = team_rest_days(hist, team_a)
    rb = team_rest_days(hist, team_b)

    m1, m2, m3, m4 = st.columns(4)
    m1.metric("GF — T1", "—" if sa["gf"] is None else f"{sa['gf']:.2f}")
    m2.metric("GA — T1", "—" if sa["ga"] is None else f"{sa['ga']:.2f}")
    m3.metric("GF — T2", "—" if sb["gf"] is None else f"{sb['gf']:.2f}")
    m4.metric("GA — T2", "—" if sb["ga"] is None else f"{sb['ga']:.2f}")

    r1, r2 = st.columns(2)
    r1.metric("Odpoczynek T1", rest_label(ra))
    r2.metric("Odpoczynek T2", rest_label(rb))

    scope = st.selectbox("Dla kogo liczymy", [f"Drużyna 1 ({team_a})", f"Drużyna 2 ({team_b})", "Suma meczu (T1 + T2)"])
    c1, c2, c3 = st.columns(3)
    line_options = [round(3.5 + 1.0 * i, 1) for i in range(13)]  # 3.5, 4.5, ..., 15.5
    line = c1.selectbox("Linia bramek (over)", line_options, index=1)
    prob = c2.number_input("Prawdopodobieństwo (0-1)", 0.01, 0.99, 0.55, 0.01)
    odds = c3.number_input("Kurs", 1.01, 15.0, 1.95, 0.05)

    fair_odds = round(1.0 / prob, 2)
    ev_pct = round((prob * odds - 1.0) * 100.0, 2)
    k1, k2, k3 = st.columns(3)
    k1.metric("Fair Odds", f"{fair_odds:.2f}")
    k2.metric("EV%", f"{ev_pct:+.2f}%")
    k3.metric("Decyzja", "GRAĆ (+EV)" if ev_pct > 0 else "PAS")

    if st.button("Dodaj do kuponu", type="primary"):
        entry = {
            "league": league,
            "team_a": team_a,
            "team_b": team_b,
            "scope": scope,
            "line": line,
            "prob": prob,
            "odds": odds,
            "fair_odds": fair_odds,
            "ev_pct": ev_pct,
        }
        st.session_state.setdefault("coupon", []).append(entry)
        append_log(entry)
        st.rerun()


if __name__ == "__main__":
    main()
