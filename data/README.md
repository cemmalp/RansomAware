# Veri

| Yol | İçerik | Repoda mı? |
|---|---|---|
| `labels.csv` | `sha256,family,label,source,first_seen` | Evet |
| `label_verification.csv` | Etiketlerin bağımsız firmalarla doğrulama sonucu | Evet |
| `reports/<sha256>.json` | Sandbox raporları (CAPE veya normalize `DynamicReport` JSON) | Hayır (`sources fetch-reports`) |
| `raw/` | Canlı örnekler (yalnızca izole ortamda) | **Hayır** |
| `processed/dataset.jsonl` | Özellik veri seti (`ransomaware build-dataset`) | Hayır (üretilir) |
| `processed/evidence/` | Örnek başına kanıt JSON'u; deneyler canlı örneğe dokunmadan çalışır | Hayır (üretilir) |

- `label`: `1` = fidye yazılımı, `0` = zararsız
- `family`: `akira`, `lockbit`, `benign`, ...
- `first_seen`: `YYYY-AA-GG`; tarih bazlı bölme için

Her kaydın SHA-256 değeri `build-dataset` sırasında dosyanın gerçek özetiyle karşılaştırılır;
uyuşmayan veya mükerrer kayıtlar atlanır.
