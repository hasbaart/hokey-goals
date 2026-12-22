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
        return pd.DataFrame(columns=["league", "typical_start", "rink_type", "pace_index", "altitude_m", "notes"])
    return pd.read_csv(REGISTRY_PATH)


@st.cache_data(ttl=3600)
def load_history(
