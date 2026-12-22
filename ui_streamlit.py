@st.cache_data(ttl=3600)
def load_history(years: tuple[int, ...] = (2022, 2023, 2024, 2025, 2026)) -> pd.DataFrame:
    frames = []
    if MATCHES_DIR.exists():
        for y in years:
            p = MATCHES_DIR / f"hockey_matches_{y}.csv"
            if p.exists():
                tmp = pd.read_csv(p, low_memory=False)
                tmp["season_year"] = y
                frames.append(tmp)
    return pd.concat(frames, ignore_index=True) if frames else pd.DataFrame()
