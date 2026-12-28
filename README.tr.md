# Euro Bölgesi Kamu Borcu ML Veri Seti

[English](README.md) | [Türkçe](README.tr.md) | [Deutsch](README.de.md)

Makaledeki ekonomik değişkenler **anahtarsız açık API'lerden** çekilerek oluşturulmuş,
yapay zekâ eğitimine hazır panel veri seti:

> Barbier-Gauchard & Sofianos (2024), BETA Working Paper 2024-47,  
> *"Forecasting Public Debt in the Euro Area Using Machine Learning"*

Yalnızca **Python 3 standart kütüphanesi** kullanılır; paket kurulumu, harici dosya silme
ve API anahtarı gerekmez.

## Dosyalar

| Dosya | Boyut | Açıklama |
| --- | --- | --- |
| `train.csv` | **340 satır × 27 sütun** | Minimum eğitim matrisi: 17 ülke × 2003–2022, makalenin RFE ile seçtiği **22 API özelliği** (doğru gecikmeleriyle) + `shifted_sdg_value` hedefi + `country_encoded`, `country`, `year`, `split`. Boş hücre yok. |
| `raw_api_panel.csv` | 391 satır × 252 sütun | Kayıpsız ham arşiv: 17 ülke × 2000–2022, veri döndüren 241 Dünya Bankası kodu + Tablo 3'teki Eurostat/WGI/türetilmiş değişkenler. |
| `build_dataset.py` | — | Tekrar üretilebilir CLI çekici, gecikme hesaplayıcı, ASCII başlık/grafikli CSV üretici |
| `dataset_metadata.json` | — | Kaynak URL'leri, eşleştirmeler, vekil notları, eksik veri raporu |
| `aciklama.txt` | — | Ayrıntılı Türkçe açıklama |
| `README.md`, `README.de.md` | — | İngilizce ve Almanca belgeler |

## Neden 340 × 27 (en az satır/sütun, kayıpsız)?

- Makale **566** ham değişkeni, her biri için 3'e kadar gecikmeyle **1694** sütuna
  çıkarır, ardından RFE ile **25** özelliğe iner. Bunun **22'si** açık API'lerden
  gelir; 3'ü (`v2elfrcamp`, `v2elpeace`, `v2xpe_exlgeo`) lisanslı V-Dem verisidir,
  ücretsiz API'si yoktur.
- **2000–2002** yılları yalnızca 3 yıllık gecikmeleri besler; eğitim satırları
  **2003–2022 = 17 × 20 = 340** (makaledeki gözlem sayısıyla birebir). Bölünme:
  `train` 2003–2018 (272, %80) / `oos` 2019–2022 (68, %20).
- Hedef `shifted_sdg_value`, satır yılının kamu borcu/GSYH oranıdır; özellikler
  t−1, t−2, t−3'ten geldiği için bir yıl sonrası tahmindir ve **veri sızıntısı yoktur**.
- Geniş panel (ülke-yıl başına bir satır) seçildi; uzun format satır sayısını
  22 katına çıkarırdı. Kullanılmayan RFE sütunları `train.csv`'den bilinçli olarak
  çıkarıldı, ancak API'den erişilebilen tüm Tablo 3 değişkenleri
  `raw_api_panel.csv`'de kayıpsız saklandı.

## Ülkeler (17)

`AUT BEL EST FIN FRA DEU GRC IRL ITA LVA LTU LUX NLD PRT SVK SVN ESP`  
(20 Euro Bölgesi üyesinden Kıbrıs, Malta ve Hırvatistan çıkarılmış)

## Anahtarsız API kaynakları

- **World Bank Indicators v2** — Tablo 3'teki 288 kod; 241'i veri döndürdü (47'si arşivli/kaldırılmış).
  `https://api.worldbank.org/v2/country/{iso3;...}/indicator/{code}?format=json&date=2000:2022&per_page=1000`
- **World Bank Data360 `WB_WGI`** — arşivlenen `CC.PER.RNK`, `RQ.PER.RNK`, `RL.PER.RNK`
  için `WGI_SC` (0–100) vekili.
- **Eurostat `gov_10dd_edpt1`** — `sdg_value` = PC_GDP/S13/GD, `gov_value` = PC_GDP/S13/B9
  (Yunanistan `EL` koduyla).
- **Eurostat `irt_lt_mcby_m`, `irt_st_m`** — aylık serilerin yıllık ortalaması:
  `IR.LT`, `IR.ST` (IRT_M3) ve türetilmiş `spread = IR.LT(ülke) − IR.LT(DEU)`.
- Ülke serisi olmayan yıllarda Euro Bölgesi (`EA`) toplulaştırması yedek kullanılır;
  böylece `train.csv`'de **0 eksik değer** vardır (doldurma gerekmez).

## Çalıştırma

```bash
python3 build_dataset.py            # önbellek + ASCII başlık ve borç/GSYH çubuk grafiği
python3 build_dataset.py --refresh  # tüm API'leri yeniden çek
python3 build_dataset.py --no-art   # sade özet
```

API yanıtları `/tmp/opencode/ahmetcankal_cache/` altında önbelleğe alınır; çıktılar
betiğin yanına yazılır.

## Sınırlamalar

- 3 lisanslı V-Dem değişkeni bulunmaz; makaleyle birebir tekrar için lisanslı
  kaynaktan eklenmelidir.
- `WGI_SC`, Eurostat faiz serileri ve `EA` yedekleri makalenin özgün veri
  sürümleri için belgelenmiş vekillerdir.
- 17 ülke ve 340 yıllık gözlem küçük bir örnektir; aşırı öğrenmeye dikkat edilmelidir.
