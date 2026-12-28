# Datensatz zur Prognose der Staatsverschuldung im Euro-Raum (ML)

[English](README.md) | [Türkçe](README.tr.md) | [Deutsch](README.de.md)

Aus **schlüsselfreien offenen APIs** erstellter, direkt für maschinelles Lernen
aufbereiteter Panel-Datensatz zur Arbeit:

> Barbier-Gauchard & Sofianos (2024), BETA Working Paper 2024-47,  
> *"Forecasting Public Debt in the Euro Area Using Machine Learning"*

Nur **Python-3-Standardbibliothek** — keine Paketinstallation, keine Löschung
externer Dateien, keine API-Schlüssel.

## Dateien

| Datei | Umfang | Beschreibung |
| --- | --- | --- |
| `train.csv` | **340 Zeilen × 27 Spalten** | Minimale Trainingsmatrix: 17 Länder × 2003–2022, die **22 API-verfügbaren RFE-Merkmale** (mit exakten Verzögerungen) + Ziel `shifted_sdg_value` + `country_encoded`, `country`, `year`, `split`. Keine fehlenden Werte. |
| `raw_api_panel.csv` | 391 Zeilen × 252 Spalten | Verlustfreies Roharchiv: 17 Länder × 2000–2022, alle 241 World-Bank-Codes mit Daten + Eurostat/WGI/abgeleitete Variablen aus Tabelle 3. |
| `build_dataset.py` | — | Reproduzierbarer CLI-Abruf, Lag-Berechnung, CSV-Erzeugung mit ASCII-Banner/Diagramm |
| `dataset_metadata.json` | — | Quell-URLs, Variablenzuordnung, Proxy-Hinweise, Bericht zu fehlenden Werten |
| `aciklama.txt` | — | Ausführliche türkische Erläuterung |
| `README.md`, `README.tr.md` | — | Englische und türkische Dokumentation |

## Warum 340 × 27 (minimal, verlustfrei)?

- Die Arbeit beginnt mit **566** Rohvariablen und bis zu 3 Verzögerungen
  (**1694** Spalten), wählt dann per RFE (Recursive Feature Elimination)
  **25** Merkmale aus. **22** davon stammen aus offenen APIs; 3
  (`v2elfrcamp`, `v2elpeace`, `v2xpe_exlgeo`) sind lizenzierte V-Dem-Daten
  ohne kostenlose API.
- Die Jahre **2000–2002** dienen nur als Input für die 3-Jahres-Lags;
  Trainingszeilen sind **2003–2022 = 17 × 20 = 340** (identisch zur
  Beobachtungszahl der Arbeit). Aufteilung: `train` 2003–2018 (272, 80 %) /
  `oos` 2019–2022 (68, 20 %).
- Ziel `shifted_sdg_value` = Staatsverschuldung/BIP (%) des Zeilenjahres;
  Merkmale kommen aus t−1, t−2, t−3 → Prognose ein Jahr im Voraus, **kein
  Data Leakage**.
- Wide-Panel-Format (eine Zeile pro Land-Jahr) vermeidet die 22-fache
  Zeilenvervielfältigung des Long-Formats. Nicht benötigte RFE-Spalten werden
  bewusst aus `train.csv` entfernt, aber alle API-verfügbaren Variablen aus
  Tabelle 3 bleiben in `raw_api_panel.csv` erhalten.

## Länder (17)

`AUT BEL EST FIN FRA DEU GRC IRL ITA LVA LTU LUX NLD PRT SVK SVN ESP`  
(20 Euro-Raum-Mitglieder abzüglich Zypern, Malta, Kroatien)

## Schlüsselfreie API-Quellen

- **World Bank Indicators v2** — 288 Codes aus Tabelle 3; 241 lieferten Daten
  (47 archiviert/eingestellt).
  `https://api.worldbank.org/v2/country/{iso3;...}/indicator/{code}?format=json&date=2000:2022&per_page=1000`
- **World Bank Data360 `WB_WGI`** — `WGI_SC` (0–100) als Ersatz für die
  archivierten `CC.PER.RNK`, `RQ.PER.RNK`, `RL.PER.RNK`.
- **Eurostat `gov_10dd_edpt1`** — `sdg_value` = PC_GDP/S13/GD,
  `gov_value` = PC_GDP/S13/B9 (Griechenland: Code `EL`).
- **Eurostat `irt_lt_mcby_m`, `irt_st_m`** — Jahresmittel der Monatsreihen:
  `IR.LT`, `IR.ST` (IRT_M3) und abgeleitet `spread = IR.LT(Land) − IR.LT(DEU)`.
- Fehlt eine Länderreihe, wird der Euro-Raum-Aggregatwert (`EA`) als Ersatz
  verwendet; dadurch hat `train.csv` **0 fehlende Werte** (keine Imputation nötig).

## Ausführung

```bash
python3 build_dataset.py            # Cache + ASCII-Banner und Schulden/BIP-Balkendiagramm
python3 build_dataset.py --refresh  # alle APIs neu abrufen
python3 build_dataset.py --no-art   # knappe Ausgabe ohne ASCII-Grafik
```

API-Antworten werden in `/tmp/opencode/ahmetcankal_cache/` zwischengespeichert;
Ausgaben landen neben dem Skript.

## Einschränkungen

- Die 3 lizenzierten V-Dem-Merkmale fehlen; eine exakte Reproduktion des
  Modells erfordert deren Ergänzung aus einer lizenzierten Quelle.
- `WGI_SC`, Eurostat-Zinsserien und `EA`-Ersatzwerte sind dokumentierte
  Proxys für die Originaldatenstände der Arbeit.
- 340 Jahresbeobachtungen für 17 Länder sind eine kleine Stichprobe;
  Overfitting muss berücksichtigt werden.
