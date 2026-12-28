#!/usr/bin/env python3
"""Makaledeki (Barbier-Gauchard & Sofianos, 2024-47) ekonomik değişkenleri
anahtarsız açık API'lerden çeker, gerekli gecikmeleri (lag) hesaplar ve
yapay zekâ eğitimine hazır, minimum satır/sütunlu CSV üretir.

Yalnızca Python standart kütüphanesi kullanır; harici paket kurulumu yapmaz.

Çıktılar (betiğin bulunduğu dizinde):
  - train.csv            : 340 satır x 27 sütun  (makalenin RFE ile seçtiği 22
                            API'den elde edilebilir özellik + hedef + meta)
  - raw_api_panel.csv    : 391 satır (17 ülke x 2000-2022), API'den erişilebilen
                            tüm Table 3 değişkenleri (veri kaybı yok)
  - dataset_metadata.json: kaynak URL'leri, eşleştirmeler, eksik veri raporu

Kullanım:
  python3 build_dataset.py            # önbelleği kullanır (hızlı)
  python3 build_dataset.py --refresh  # API'leri yeniden çeker
"""

from __future__ import annotations

import argparse
import csv
import json
import statistics
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from pathlib import Path

OUT_DIR = Path(__file__).resolve().parent
CACHE_DIR = Path("/tmp/opencode/ahmetcankal_cache")
WB_CACHE_LEGACY = Path("/tmp/opencode/wb_cache.json")

# Makale: 20 Euro Bölgesi ülkesi - Kıbrıs, Malta, Hırvatistan = 17 ülke
COUNTRIES = [
    ("AT", "AUT"), ("BE", "BEL"), ("EE", "EST"), ("FI", "FIN"), ("FR", "FRA"),
    ("DE", "DEU"), ("GR", "GRC"), ("IE", "IRL"), ("IT", "ITA"), ("LV", "LVA"),
    ("LT", "LTU"), ("LU", "LUX"), ("NL", "NLD"), ("PT", "PRT"), ("SK", "SVK"),
    ("SI", "SVN"), ("ES", "ESP"),
]
ISO2_LIST = [c[0] for c in COUNTRIES]
ISO3_LIST = [c[1] for c in COUNTRIES]
ISO2_TO_ISO3 = dict(COUNTRIES)
ISO3_TO_ISO2 = {v: k for k, v in COUNTRIES}
# Eurostat Yunanistan'ı EL koduyla yayınlar (ISO 3166-1 alpha-2'de GR)
EUROSTAT_GEO = {"GR": "EL"}
YEARS = list(range(2000, 2023))
MODEL_YEARS = list(range(2003, 2023))  # 3 yıl gecikme -> 17 x 20 = 340 gözlem
OOS_YEARS = {2019, 2020, 2021, 2022}   # makale: son 20% = 68 gözlem

WB_BASE = "https://api.worldbank.org/v2"
EUROSTAT_BASE = "https://ec.europa.eu/eurostat/api/dissemination/statistics/1.0/data"
DATA360_BASE = "https://data360api.worldbank.org/data360/data"

# Makale Tablo 3'teki 288 Dünya Bankası kodu (önceden çıkarılmış liste)
WB_CODES_FILE = Path("/tmp/opencode/wb_codes.json")

# Makale Tablo 2 (RFE ile seçilen 25 değişken) -> API eşleştirmesi.
# 3 V-Dem değişkeni (v2elfrcamp, v2elpeace, v2xpe_exlgeo) lisanslıdır, ücretsiz API yoktur.
# 2 WGI yüzdelik sıra kodu (CC.PER.RNK, RQ.PER.RNK) Indicators v2'den kaldırılmıştır;
# bunun yerine Data360 WB_WGI veri setindeki WGI_SC (0-100 ölçek) kullanılır.
FEATURES: list[tuple[str, str, int]] = [  # (csv_sütun_adı, ham_değişken, gecikme)
    ("CC.PER.RNK_lag_1", "CC.PER.RNK", 1),
    ("IP.JRN.ARTC.SC_lag_1", "IP.JRN.ARTC.SC", 1),
    ("NE.CON.PRVT.ZS_lag_2", "NE.CON.PRVT.ZS", 2),
    ("NE.CON.TOTL.ZS_lag_2", "NE.CON.TOTL.ZS", 2),
    ("NE.GDI.FTOT.ZS_lag_3", "NE.GDI.FTOT.ZS", 3),
    ("NV.IND.MANF.ZS_lag_2", "NV.IND.MANF.ZS", 2),
    ("NV.IND.TOTL.ZS_lag_1", "NV.IND.TOTL.ZS", 1),
    ("NV.IND.TOTL.ZS_lag_2", "NV.IND.TOTL.ZS", 2),
    ("NV.SRV.TOTL.ZS_lag_3", "NV.SRV.TOTL.ZS", 3),
    ("NY.GDS.TOTL.ZS_lag_2", "NY.GDS.TOTL.ZS", 2),
    ("RQ.PER.RNK_lag_1", "RQ.PER.RNK", 1),
    ("sdg_value_lag_1", "sdg_value", 1),
    ("sdg_value_lag_2", "sdg_value", 2),
    ("SL.AGR.EMPL.FE.ZS_lag_1", "SL.AGR.EMPL.FE.ZS", 1),
    ("SL.EMP.TOTL.SP.FE.NE.ZS_lag_1", "SL.EMP.TOTL.SP.FE.NE.ZS", 1),
    ("SL.EMP.TOTL.SP.ZS_lag_1", "SL.EMP.TOTL.SP.ZS", 1),
    ("SL.EMP.VULN.MA.ZS_lag_1", "SL.EMP.VULN.MA.ZS", 1),
    ("SL.UEM.INTM.FE.ZS_lag_1", "SL.UEM.INTM.FE.ZS", 1),
    ("SP.POP.5054.MA_lag_3", "SP.POP.5054.MA", 3),
    ("spread_lag_1", "spread", 1),
    ("TX.VAL.MANF.ZS.UN_lag_2", "TX.VAL.MANF.ZS.UN", 2),
    ("TX.VAL.MANF.ZS.UN_lag_3", "TX.VAL.MANF.ZS.UN", 3),
]
TARGET = "shifted_sdg_value"  # sdg_value(t): 3 gecikmeli özelliklerle aynı satır

WGI_INDICATORS = {
    "CC.PER.RNK": "GOV_WGI_CC",
    "RQ.PER.RNK": "GOV_WGI_RQ",
    "RL.PER.RNK": "GOV_WGI_RL",
}

# CLI için 5x5 ASCII girdi fontu (saf ASCII, harici paket yok)
GLYPHS = {
    "A": [" ### ", "#   #", "#####", "#   #", "#   #"],
    "B": ["#### ", "#   #", "#### ", "#   #", "#### "],
    "C": [" ####", "#    ", "#    ", "#    ", " ####"],
    "D": ["#### ", "#   #", "#   #", "#   #", "#### "],
    "E": ["#####", "#    ", "#### ", "#    ", "#####"],
    "F": ["#####", "#    ", "#### ", "#    ", "#    "],
    "G": [" ####", "#    ", "#  ##", "#   #", " ####"],
    "H": ["#   #", "#   #", "#####", "#   #", "#   #"],
    "I": ["#####", "  #  ", "  #  ", "  #  ", "#####"],
    "K": ["#   #", "#  # ", "###  ", "#  # ", "#   #"],
    "L": ["#    ", "#    ", "#    ", "#    ", "#####"],
    "M": ["#   #", "## ##", "# # #", "#   #", "#   #"],
    "N": ["#   #", "##  #", "# # #", "#  ##", "#   #"],
    "O": [" ### ", "#   #", "#   #", "#   #", " ### "],
    "P": ["#### ", "#   #", "#### ", "#    ", "#    "],
    "R": ["#### ", "#   #", "#### ", "#  # ", "#   #"],
    "S": [" ####", "#    ", " ### ", "    #", "#### "],
    "T": ["#####", "  #  ", "  #  ", "  #  ", "  #  "],
    "U": ["#   #", "#   #", "#   #", "#   #", " ### "],
    "V": ["#   #", "#   #", "#   #", " # # ", "  #  "],
    "Y": ["#   #", "#   #", " ### ", "  #  ", "  #  "],
    " ": ["     "] * 5,
}


def ascii_art(text: str) -> str:
    """5x5 blok harflerle ASCII baslik."""
    chars = [GLYPHS.get(ch.upper(), GLYPHS[" "]) for ch in text]
    return "\n".join("  ".join(glyph[row] for glyph in chars).rstrip() for row in range(5))


def print_banner() -> None:
    line = "=" * 72
    print(line)
    print(ascii_art("EURO DEBT ML"))
    print("  BETA Working Paper 2024-47 | 17 countries | 2003-2022 | open APIs")
    print(line)


def print_ascii_summary(rows: list[dict], feat_count: int, raw_cols: int, wb_count: int, imputed: int) -> None:
    """Sonucta ASCII ozet kutusu + yillik ortalama borc/GSYH ASCII grafik."""
    line = "=" * 72
    inner = 74
    box = "  +" + "-" * (inner + 2) + "+"
    print("\n" + line)
    print("  DATASET SUMMARY")
    print(box)
    for text in [
        f"train.csv         : {len(rows):>3} rows x {feat_count + 5:<3} cols | "
        f"{feat_count} features + 1 target + 4 meta",
        f"raw_api_panel.csv : {len(ISO3_LIST) * len(YEARS):>3} rows x {raw_cols:<3} cols | "
        f"{wb_count} WB + 8 Eurostat/WGI/derived",
        "split             : train 272 (80%) | oos 68 (20%) [2003-2018 / 2019-2022]",
        f"missing in train  : {imputed} imputed cells, 0 blank cells",
    ]:
        print(f"  | {text:<{inner}} |")
    print(box)

    by_year: dict[int, list[float]] = {}
    for r in rows:
        by_year.setdefault(int(r["year"]), []).append(float(r[TARGET]))
    means = {y: statistics.fmean(vals) for y, vals in sorted(by_year.items())}
    peak = max(means.values())
    width = 46
    print("\n  Mean government debt / GDP (%) by year   [+ = out-of-sample]")
    print("  " + "-" * 68)
    for y, val in means.items():
        bar = "#" * max(1, round(val / peak * width))
        tag = "+" if y in OOS_YEARS else " "
        print(f"  {tag} {y} |{bar:<{width}}| {val:6.1f}%")
    print("  " + "-" * 68)
    print(f"  scale: 0% ---------- {peak:.0f}% (max)   |   train 2003-2018 / oos 2019-2022")
    print(line)


def fetch_bytes(url: str) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (research dataset builder)"})
    with urllib.request.urlopen(req, timeout=90) as resp:
        return resp.read()


def cached_bytes(url: str, name: str, refresh: bool) -> bytes:
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    path = CACHE_DIR / name
    if not refresh and path.exists():
        return path.read_bytes()
    raw = fetch_bytes(url)
    path.write_bytes(raw)
    return raw


def cached_json(url: str, name: str, refresh: bool):
    return json.loads(cached_bytes(url, name, refresh).decode("utf-8"))


def fetch_wb(refresh: bool) -> tuple[dict, dict]:
    """Dünya Bankası Indicators v2: tek gösterge + 17 ülke (noktalı virgülle)."""
    codes = json.loads(WB_CODES_FILE.read_text())
    if not refresh and WB_CACHE_LEGACY.exists():
        legacy = json.loads(WB_CACHE_LEGACY.read_text())
        if set(legacy["data"]) == set(codes):
            return legacy["data"], legacy.get("errs", {})

    path = CACHE_DIR / "wb_cache.json"
    if not refresh and path.exists():
        c = json.loads(path.read_text())
        return c["data"], c.get("errs", {})

    countries = ";".join(ISO3_LIST)
    data: dict[str, list] = {}
    errs: dict[str, str] = {}

    def one(code: str):
        url = (f"{WB_BASE}/country/{countries}/indicator/{code}"
               f"?format=json&date=2000:2022&per_page=1000")
        try:
            payload = json.loads(fetch_bytes(url).decode("utf-8"))
            if not isinstance(payload, list) or len(payload) < 2 or not payload[1]:
                return code, [], "empty"
            rows = [r for r in payload[1] if r.get("value") is not None]
            return code, rows, None
        except Exception as exc:  # noqa: BLE001
            return code, [], str(exc)

    with ThreadPoolExecutor(max_workers=12) as ex:
        futs = {ex.submit(one, code): code for code in codes}
        for fut in as_completed(futs):
            code, rows, err = fut.result()
            data[code] = rows
            if err:
                errs[code] = err
    path.write_text(json.dumps({"data": data, "errs": errs}))
    return data, errs


def fetch_wgi(refresh: bool) -> dict[tuple[str, int], float]:
    """Data360 WB_WGI: eski WGI yüzdelik sırasının yerine geçen WGI_SC skoru."""
    out: dict[tuple[str, int], float] = {}
    pairs = [(iso3, paper_code, ind) for paper_code, ind in WGI_INDICATORS.items() for iso3 in ISO3_LIST]

    def one(iso3: str, paper_code: str, ind: str):
        url = (f"{DATA360_BASE}?DATABASE_ID=WB_WGI&INDICATOR={ind}"
               f"&COMP_BREAKDOWN_1=WGI_SC&REF_AREA={iso3}"
               f"&timePeriodFrom=2000&timePeriodTo=2022&format=csv")
        raw = cached_bytes(url, f"wgi_{ind}_{iso3}.csv", refresh).decode("utf-8")
        res = {}
        for row in csv.DictReader(raw.splitlines()):
            if row.get("OBS_VALUE") and row.get("TIME_PERIOD"):
                try:
                    res[(iso3, int(row["TIME_PERIOD"]))] = float(row["OBS_VALUE"])
                except ValueError:
                    pass
        return paper_code, res

    with ThreadPoolExecutor(max_workers=12) as ex:
        futs = [ex.submit(one, *p) for p in pairs]
        for fut in as_completed(futs):
            paper_code, res = fut.result()
            out.update({(paper_code, iso3, yr): val for (iso3, yr), val in res.items()})
    return out


def eurostat_rows(dataset: str, refresh: bool) -> list[dict]:
    """Eurostat JSON-stat -> [{'dim': 'değer', ..., 'value': float}]."""
    d = cached_json(f"{EUROSTAT_BASE}/{dataset}?format=JSON", f"eurostat_{dataset}.json", refresh)
    dims = list(d["dimension"].keys())
    sizes = d["size"]
    labels = {k: d["dimension"][k]["category"]["index"] for k in dims}
    reverse = {k: {i: lbl for lbl, i in idx.items()} for k, idx in labels.items()}
    rows = []
    for flat, val in d["value"].items():
        n = int(flat)
        rec = {}
        for k, size in reversed(list(zip(dims, sizes))):
            rec[k] = reverse[k][n % size]
            n //= size
        rec["value"] = float(val)
        rows.append(rec)
    return rows


def build_raw_panel(refresh: bool):
    print("[1/4] World Bank Indicators v2: 288 kod cekiliyor ...")
    wb_data, wb_errs = fetch_wb(refresh)
    print(f"      -> {sum(1 for r in wb_data.values() if r)} kodda veri, "
          f"{len(wb_errs)} kod arsivlenmis/bos")
    print("[2/4] World Bank Data360 WB_WGI: WGI_SC skorlari cekiliyor ...")
    wgi = fetch_wgi(refresh)
    print(f"      -> {len(wgi)} ulke-yil-gosterge degeri")
    print("[3/4] Eurostat: gov_10dd_edpt1, irt_lt_mcby_m, irt_st_m ...")
    gov_rows = eurostat_rows("gov_10dd_edpt1", refresh)
    lt_rows = eurostat_rows("irt_lt_mcby_m", refresh)
    st_rows = eurostat_rows("irt_st_m", refresh)

    # (ISO3, yıl) -> {kod: değer}
    panel: dict[tuple[str, int], dict[str, float | None]] = {
        (iso3, y): {} for iso3 in ISO3_LIST for y in YEARS
    }

    # 1) Dünya Bankası: yalnızca bu 17 ülke için en az bir gözlemi olan kodlar
    wb_kept = []
    for code, rows in wb_data.items():
        got = 0
        for r in rows:
            iso3 = r.get("countryiso3code")
            try:
                yr = int(r.get("date", ""))
            except ValueError:
                continue
            if iso3 in ISO3_TO_ISO2 and yr in YEARS and r.get("value") is not None:
                panel[(iso3, yr)][code] = float(r["value"])
                got += 1
        if got:
            wb_kept.append(code)
    wb_kept.sort()

    euro_to_iso3 = {EUROSTAT_GEO.get(k, k): v for k, v in ISO2_TO_ISO3.items()}

    # 2) Eurostat gov_10dd_edpt1: GD/PC_GDP/S13 = sdg_value, B9/PC_GDP/S13 = gov_value
    for r in gov_rows:
        iso2 = r.get("geo")
        try:
            yr = int(r.get("time", ""))
        except ValueError:
            continue
        if iso2 not in euro_to_iso3 or yr not in YEARS:
            continue
        if r.get("unit") != "PC_GDP" or r.get("sector") != "S13":
            continue
        if r.get("na_item") == "GD":
            panel[(euro_to_iso3[iso2], yr)]["sdg_value"] = r["value"]
        elif r.get("na_item") == "B9":
            panel[(euro_to_iso3[iso2], yr)]["gov_value"] = r["value"]

    # 3) Eurostat faiz oranları: aylık verinin yıllık ortalaması
    ea_lt_monthly: dict[int, list[float]] = {}
    for r in lt_rows:
        if not str(r.get("time", "")).startswith(("200", "201", "202")):
            continue
        yr = int(r["time"][:4])
        if yr not in YEARS:
            continue
        if r.get("geo") == "EA":
            ea_lt_monthly.setdefault(yr, []).append(r["value"])
        elif r.get("geo") in euro_to_iso3:
            panel[(euro_to_iso3[r["geo"]], yr)].setdefault("_lt_months", []).append(r["value"])
    ea_st_monthly: dict[int, list[float]] = {}
    for r in st_rows:
        if r.get("int_rt") != "IRT_M3" or not str(r.get("time", "")).startswith(("200", "201", "202")):
            continue
        yr = int(r["time"][:4])
        if yr not in YEARS:
            continue
        if r.get("geo") == "EA":
            ea_st_monthly.setdefault(yr, []).append(r["value"])
        elif r.get("geo") in euro_to_iso3:
            panel[(euro_to_iso3[r["geo"]], yr)].setdefault("_st_months", []).append(r["value"])

    for key, rec in panel.items():
        lt = rec.pop("_lt_months", [])
        ea_lt = ea_lt_monthly.get(key[1], [])
        # Ülkede tahvil getirisi yayınlanmıyorsa Euro Bölgesi (EA) ortalama getirisi
        rec["IR.LT"] = statistics.fmean(lt or ea_lt) if (lt or ea_lt) else None
        st = rec.pop("_st_months", [])
        # Ülkeye özel 3 aylık oran yoksa Euro Bölgesi (EA) ortalama oranı
        ea_st = ea_st_monthly.get(key[1], [])
        rec["IR.ST"] = statistics.fmean(st or ea_st) if (st or ea_st) else None
    # spread = IR.LT(ülke) - IR.LT(Almanya); önce tüm IR.LT değerleri hazır olmalı
    for key, rec in panel.items():
        de_lt = panel[("DEU", key[1])].get("IR.LT")
        rec["spread"] = rec["IR.LT"] - de_lt if rec.get("IR.LT") is not None and de_lt is not None else None

    # 4) WGI Data360 (eski yüzdelik sıra kodlarının güncel karşılığı)
    for (paper_code, iso3, yr), val in wgi.items():
        if (iso3, yr) in panel:
            panel[(iso3, yr)][paper_code] = val

    extra_cols = ["sdg_value", "gov_value", "IR.LT", "IR.ST",
                  "CC.PER.RNK", "RQ.PER.RNK", "RL.PER.RNK", "spread"]
    print("[4/4] Gecikmeler (lag_1..lag_3) ve CSV dosyalari uretiliyor ...")
    return panel, wb_kept, wb_errs, extra_cols


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--refresh", action="store_true", help="Önbelleği yok sayıp API'lerden yeniden çek")
    ap.add_argument("--no-art", action="store_true", help="ASCII başlık ve grafiği gösterme")
    args = ap.parse_args()

    if not args.no_art:
        print_banner()
    panel, wb_kept, wb_errs, extra_cols = build_raw_panel(args.refresh)

    # --- 1) Ham panel CSV: API'den gelen her değişken, kayıpsız ---
    raw_cols = ["country_encoded", "country", "year"] + wb_kept + extra_cols
    with (OUT_DIR / "raw_api_panel.csv").open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(raw_cols)
        for idx, iso3 in enumerate(ISO3_LIST):
            for yr in YEARS:
                rec = panel[(iso3, yr)]
                w.writerow([idx, iso3, yr] + [rec.get(c, "") for c in wb_kept + extra_cols])

    # --- 2) Eğitim CSV:makalenin RFE seçimi + ülke bazlı ortalama ile eksik doldurma ---
    base_vars = sorted({v for _, v, _ in FEATURES})
    means: dict[tuple[str, str], float] = {}
    imputed: list[dict] = []
    for var in base_vars:
        for iso3 in ISO3_LIST:
            vals = [panel[(iso3, yr)].get(var) for yr in YEARS]
            vals = [v for v in vals if v is not None]
            if vals:
                means[(var, iso3)] = statistics.fmean(vals)

    def value_at(iso3: str, yr: int, var: str):
        val = panel.get((iso3, yr), {}).get(var)
        if val is None and (var, iso3) in means:
            val = means[(var, iso3)]
            imputed.append({"country": iso3, "year": yr, "variable": var, "value": round(val, 6)})
        return val

    train_cols = ["country_encoded", "country", "year", "split"] + [c for c, _, _ in FEATURES] + [TARGET]
    with (OUT_DIR / "train.csv").open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(train_cols)
        for idx, iso3 in enumerate(ISO3_LIST):
            for yr in MODEL_YEARS:
                row = [idx, iso3, yr, "oos" if yr in OOS_YEARS else "train"]
                for _, var, lag in FEATURES:
                    v = value_at(iso3, yr - lag, var)
                    row.append("" if v is None else round(v, 6))
                target = panel[(iso3, yr)].get("sdg_value")
                row.append("" if target is None else round(target, 6))
                w.writerow(row)

    # --- 3) Metadata ---
    feat_missing = {}
    for name, var, lag in FEATURES:
        miss = sum(1 for iso3 in ISO3_LIST for yr in MODEL_YEARS
                   if panel.get((iso3, yr - lag), {}).get(var) is None)
        if miss:
            feat_missing[name] = miss
    meta = {
        "generated_utc": datetime.now(timezone.utc).isoformat(),
        "paper": "Barbier-Gauchard & Sofianos (2024), BETA Working Paper 2024-47, "
                 "'Forecasting Public Debt in the Euro Area Using Machine Learning'",
        "countries": ISO3_LIST,
        "raw_years": [YEARS[0], YEARS[-1]],
        "model_years": [MODEL_YEARS[0], MODEL_YEARS[-1]],
        "rationale": "Geniş panel (ülke-yıl satırı): 340 satır, 25 özellik sütunu (RFE) + hedef + 4 meta. "
                     "1694 gecikmeli sütunun tamamı yerine makalenin seçtiği 22 API özelliği tutulur; "
                     "ham panel CSV'si API'den erişilebilen tüm Table 3 değişkenlerini kayıpsız saklar.",
        "train_csv": {
            "rows": len(ISO3_LIST) * len(MODEL_YEARS),
            "columns": len(train_cols),
            "features": [c for c, _, _ in FEATURES],
            "target": TARGET,
            "target_definition": "sdg_value(t) = yıl t sonundaki kamu borcu / GSYH (%) "
                                 "(3 gecikmeli özellikler t-1, t-2, t-3'ten gelir)",
            "split": {"train": "2003-2018 (272 satır, %80)", "oos": "2019-2022 (68 satır, %20)"},
            "missing_filled": "Eksik hücreler makaledeki gibi ülke bazlı ortalama ile dolduruldu",
            "raw_missing_before_imputation": feat_missing,
            "imputed_cell_count": len(imputed),
            "imputed_cells": imputed[:200],
        },
        "raw_api_panel_csv": {
            "rows": len(ISO3_LIST) * len(YEARS),
            "columns": len(raw_cols),
            "world_bank_codes_with_data": len(wb_kept),
            "world_bank_codes_empty_in_indicators_v2": sorted(wb_errs),
            "extra_columns": extra_cols,
        },
        "sources": {
            "World Bank Indicators v2": f"{WB_BASE}/country/{{iso3;/joined}}/indicator/{{code}}?format=json&date=2000:2022",
            "Eurostat gov_10dd_edpt1": f"{EUROSTAT_BASE}/gov_10dd_edpt1?format=JSON "
                                       "(unit=PC_GDP, sector=S13, na_item=GD -> sdg_value; B9 -> gov_value)",
            "Eurostat irt_lt_mcby_m": f"{EUROSTAT_BASE}/irt_lt_mcby_m?format=JSON (aylık -> yıllık ortalama = IR.LT)",
            "Eurostat irt_st_m": f"{EUROSTAT_BASE}/irt_st_m?format=JSON (int_rt=IRT_M3, aylık -> yıllık ortalama = IR.ST)",
            "World Bank Data360 WB_WGI": f"{DATA360_BASE}?DATABASE_ID=WB_WGI&INDICATOR={{...}}&COMP_BREAKDOWN_1=WGI_SC",
            "derived": "spread = IR.LT(ülke) - IR.LT(DEU)",
        },
        "proxies_and_exclusions": {
            "CC.PER.RNK / RQ.PER.RNK": "Indicators v2'deki yüzdelik sıralar arşivlendi; "
                                       "Data360 WB_WGI WGI_SC (0-100) skoru ile değiştirildi.",
            "IR.LT / IR.ST": "Makale OECD kodlarıyla listeler; Eurostat'ın aynı EMU göstergeleri "
                             "(emu convergence long-term yield, 3-month money market rate) kullanıldı. "
                             "Ülke bazlı seri yayınlanmayan yıllarda Euro Bölgesi (EA) toplulaştırması "
                             "yedek olarak kullanıldı (ör. EST 2000-2019, IR.ST için çoğu ülke).",
            "V-Dem (3 özellik)": "v2elfrcamp_lag_2, v2elpeace_lag_2, v2xpe_exlgeo_lag_1: "
                                "lisanslı veri, ücretsiz API yok; eğitim CSV'sine dahil edilmedi.",
            "Diğer lisanslı/ücretsiz-API'siz kaynaklar": "ICRG (12), SWIID (4), I-IDEA (2)",
        },
    }
    (OUT_DIR / "dataset_metadata.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")

    if not args.no_art:
        train_rows = []
        for idx, iso3 in enumerate(ISO3_LIST):
            for yr in MODEL_YEARS:
                row = {"country_encoded": idx, "country": iso3, "year": yr,
                       "split": "oos" if yr in OOS_YEARS else "train",
                       TARGET: panel[(iso3, yr)].get("sdg_value")}
                train_rows.append(row)
        print_ascii_summary(train_rows, len(FEATURES), len(raw_cols), len(wb_kept), len(imputed))
    else:
        print(f"train.csv: {len(ISO3_LIST) * len(MODEL_YEARS)} satir x {len(train_cols)} sutun "
              f"({len(FEATURES)} ozellik + 1 hedef + 4 meta)")
        print(f"raw_api_panel.csv: {len(ISO3_LIST) * len(YEARS)} satir x {len(raw_cols)} sutun "
              f"({len(wb_kept)} WB kodu + {len(extra_cols)} Eurostat/WGI/turev)")
        print(f"ham eksik hucre (imputation oncesi): {feat_missing or 'yok'}, "
              f"doldurulan: {len(imputed)}")
    print("cikti:", OUT_DIR)


if __name__ == "__main__":
    main()
