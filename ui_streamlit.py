def venue_last_matches_summary(
    source_hist: pd.DataFrame, home: str, away: str, limit: int = 5
) -> tuple[dict[str, object], pd.DataFrame]:
    empty_stats: dict[str, object] = {
        "games": 0,
        "avg_total": None,
        "home_gf_avg": None,
        "away_gf_avg": None,
        "goals_seq": "",
    }
    if source_hist.empty or not home or not away:
        return empty_stats, pd.DataFrame()
    hn, an = _norm_team(home), _norm_team(away)
    sub = (
        source_hist[(source_hist["home_norm"] == hn) & (source_hist["away_norm"] == an)]
        .dropna(subset=["home_goals_num", "away_goals_num"])
        .tail(limit)
    )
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
        h_goals.append(hg)
        a_goals.append(ag)
        seq_items.append(f"{int(hg)}:{int(ag)} ({int(tot)})")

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
            "home_team": sub["home_display"] if "home_display" in sub.columns else sub["home_team"].map(display_team_name),
            "away_team": sub["away_display"] if "away_display" in sub.columns else sub["away_team"].map(display_team_name),
            "wynik": [f"{int(hg)}:{int(ag)}" for hg, ag in zip(sub["home_goals_num"], sub["away_goals_num"])],
            "suma": (sub["home_goals_num"] + sub["away_goals_num"]).astype(int),
        }
    ).iloc[::-1]
    return stats, view
