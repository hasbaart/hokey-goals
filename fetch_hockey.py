from __future__ import annotations

import csv
import os
import re
import time
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any

import requests
from bs4 import BeautifulSoup

ROOT = Path(__file__).resolve().parent
DATA_DIR = ROOT / "data"
MATCHES_DIR = DATA_DIR / "hockey"
DAILY_PATH = DATA_DIR / "daily_matches.csv"

NHL_SCORE_URL = "https://api-web.nhle.com/v1/score/{day}"
NHL_GITHUB_URL = os.environ.get("NHL_GITHUB_URL", "").strip()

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
    "shl": "Slowacja 2",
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
    "Kazachstan": os.environ.get
