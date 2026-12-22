# Hockey-Goals — Analytics

Moduł analityczny do oceny rynków bramkowych w hokeju (GF/GA, okno meczowe, odpoczynek / B2B, kalkulator EV% oraz kupon z AKO i EV kuponu), oparty o architekturę Streamlit + GitHub Actions + CSV.

## Struktura projektu

- `ui_streamlit.py` — interfejs Streamlit (kalendarzowe menu lig, historia, B2B, kalkulator EV, kupon, log do `results_log.csv`)
- `fetch_hockey.py` — pobieranie danych (obecnie: NHL przez `api-web.nhle.com`)
- `requirements.txt` — zależności Pythona
- `data/leagues_registry.csv` — rejestr lig, lodowisk, Pace Index i wysokości
- `data/daily_matches.csv` — terminarz / lista meczów na dziś
- `data/hockey/hockey_matches_*.csv` — historia meczów wg roku
- `.github/workflows/sync_hockey.yml` — automatyczna synchronizacja CSV

## Uruchomienie lokalne

```bash
pip install -r requirements.txt
streamlit run ui_streamlit.py
