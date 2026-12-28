# Euro Area Public Debt ML Dataset

[English](README.md) | [Türkçe](README.tr.md) | [Deutsch](README.de.md)

Machine-learning-ready panel dataset built from **keyless open APIs** for the paper:

> Barbier-Gauchard & Sofianos (2024), BETA Working Paper 2024-47,  
> *"Forecasting Public Debt in the Euro Area Using Machine Learning"*

Python 3 **standard library only** — no packages installed, no external deletion, no API keys.

## Files

| File | Size | Description |
| --- | --- | --- |
| `train.csv` | **340 rows × 27 cols** | Minimal ML matrix: 17 countries × 2003–2022, the **22 API-accessible RFE features** (with exact lags) + `shifted_sdg_value` target + `country_encoded`, `country`, `year`, `split`. Zero missing cells. |
| `raw_api_panel.csv` | 391 rows × 252 cols | Lossless raw archive: 17 countries × 2000–2022, all 241 World Bank codes with data + Eurostat/WGI/derived variables from the paper's Table 3. |
| `build_dataset.py` | — | Reproducible CLI fetcher, lag builder and CSV generator with ASCII banner/chart |
| `dataset_metadata.json` | — | Source URLs, variable mappings, proxy notes, missingness report |
| `aciklama.txt` | — | Detailed Turkish explanation |
| `README.tr.md`, `README.de.md` | — | Turkish and German documentation |

## Why 340 × 27 (minimal, lossless)?

- The paper starts with **566** raw variables and up to 3 lags each (**1694** columns), then selects **25** features via Recursive Feature Elimination (RFE). **22** of those come from open APIs; 3 (`v2elfrcamp`, `v2elpeace`, `v2xpe_exlgeo`) are licensed V-Dem variables with no free API.
- Years **2000–2002** only feed the 3-year lags; training rows are **2003–2022 = 17 × 20 = 340**, matching the paper's observation count. Split: `train` 2003–2018 (272, 80%) / `oos` 2019–2022 (68, 20%).
- Target `shifted_sdg_value` = government debt/GDP (%) of the row's year; features come from t−1, t−2, t−3, so it is a one-year-ahead forecast with **no leakage**.
- Wide panel (one row per country-year) avoids inflating rows 22× as a long format would. Unused RFE columns are intentionally dropped from `train.csv` but all API-accessible Table 3 variables are preserved in `raw_api_panel.csv`.

## Countries (17)

`AUT BEL EST FIN FRA DEU GRC IRL ITA LVA LTU LUX NLD PRT SVK SVN ESP`  
(20 Euro area members minus Cyprus, Malta, Croatia)

## Keyless API sources

- **World Bank Indicators v2** — 288 Table 3 codes; 241 returned data (47 archived/discontinued).
  `https://api.worldbank.org/v2/country/{iso3;...}/indicator/{code}?format=json&date=2000:2022&per_page=1000`
- **World Bank Data360 `WB_WGI`** — `WGI_SC` (0–100) as a proxy for archived `CC.PER.RNK`, `RQ.PER.RNK`, `RL.PER.RNK`.
- **Eurostat `gov_10dd_edpt1`** — `sdg_value` = PC_GDP/S13/GD, `gov_value` = PC_GDP/S13/B9 (Greece uses `EL`).
- **Eurostat `irt_lt_mcby_m`, `irt_st_m`** — annual means of monthly rates → `IR.LT`, `IR.ST` (IRT_M3); derived `spread = IR.LT(country) − IR.LT(DEU)`.
- Where a country series is unavailable, the Euro area (`EA`) aggregate is used as fallback, so `train.csv` has **0 missing values** (no imputation needed).

## Usage

```bash
python3 build_dataset.py            # cached + ASCII banner and debt/GDP bar chart
python3 build_dataset.py --refresh  # refetch all APIs
python3 build_dataset.py --no-art   # plain summary
```

API responses are cached in `/tmp/opencode/ahmetcankal_cache`; outputs are written next to the script.

## Limitations

- The 3 licensed V-Dem features are absent; exact replication of the paper's model requires adding them from a licensed source.
- `WGI_SC`, Eurostat interest-rate series and `EA` fallbacks are documented proxies for the paper's original data vintages.
- 340 annual observations across 17 countries is a small sample; guard against overfitting.
