# RansomAware

**Yapay Zekâ Ajanları ile Fidye Yazılımlarının Statik ve Dinamik Analizi**
TÜBİTAK 2209-A — Malatya Turgut Özal Üniversitesi

RansomAware, kullanıcının güvenliğinden emin olmadığı bir dosyayı **çalıştırmadan önce**
inceleyen ve risk değerlendirmesini teknik gerekçeleriyle sunan bir savunma/tespit
prototipidir. Öncelikli hedef **Akira** fidye yazılımının tespitidir; LockBit 3.0 ve
diğer aileler karşılaştırma için kullanılır.

## Mimari

```
Kullanıcı (dosya yolu / URL)
        │  ingest: hash, boyut sınırı, URL → karantina (dosya asla çalıştırılmaz)
        ▼
  Statik analiz (PE, import, entropi, dizgi, YARA) ──┐
  Sandbox raporu (CAPE / normalize JSON)          ───┼─► Evidence ─► özellik vektörü ─► ML modeli
                                                     │
                     ┌───────────────────────────────┘
                     ▼
              Worker ajanı ── araçlarla kanıt toplar, ilk değerlendirme
                     │
                     ▼
            Supervisor ajanı ── tutarlılık / kanıt denetimi, gerekirse geri bildirimle yeni tur
                     │
                     ▼
         Karar kuralları ── "güvenli" yalnızca kanıt destekliyorsa
                     │
                     ▼
   Sonuç: Güvenli · Şüpheli · Yüksek Risk · Belirsiz  (+ bulgular ve gerekçe)
```

### Katmanlar

| Modül | Sorumluluk | İP |
|---|---|---|
| `domain/` | Tipli, değiştirilemez veri modelleri (Pydantic) | — |
| `ingest/` | Dosya yolu / URL çözümleme, karantina, boyut sınırı | İP5 |
| `static/` | PE analizi, gösterge kategorileri, opsiyonel YARA | İP2 |
| `dynamic/` | Sandbox raporlarını okuma ve davranış bulguları | İP2 |
| `features/` | Sabit sıralı özellik vektörü | İP2–3 |
| `ml/` | Veri seti, sızıntısız bölme, eğitim, ölçütler, çıkarım | İP1, İP3 |
| `agents/` | Worker ve Supervisor (Claude API) | İP4 |
| `decision.py` | Deterministik karar kuralları | İP4 |
| `pipeline.py` | Uçtan uca analiz hattı (`model` / `single` / `dual`) | İP4–5 |
| `experiment.py` | Tek ajan / iki ajan karşılaştırması | İP6 |
| `cli.py`, `ui/` | Komut satırı ve Streamlit arayüzü | İP5 |

## Kurulum

```powershell
py -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -e ".[dev,xgboost,tlsh]"     # arayüz için: .[ui]   YARA için: .[yara]
copy .env.example .env                   # ANTHROPIC_API_KEY değerini girin
```

## Kullanım

```powershell
# Tek dosya analizi (varsayılan mod: Worker + Supervisor)
ransomaware analyze C:\Users\...\setup.exe
ransomaware analyze C:\Users\...\setup.exe --mode model --json

# Temiz bir makinede zararsız örnek toplama (dosyalar kopyalanmaz, yalnızca hash + kanıt)
ransomaware collect-benign --root C:\Windows\System32 --root "C:\Program Files" --limit 2000

# Zararlı örnek etiketleri ve hazır sandbox raporları
# (.env: MALWAREBAZAAR_AUTH_KEY, TRIAGE_API_KEY, VIRUSTOTAL_API_KEY)
ransomaware sources mb-import --signature Akira --family akira
ransomaware sources mb-import --signature LockBit --family lockbit3
ransomaware sources fetch-reports                       # Triage: yalnızca MEVCUT raporlar
ransomaware sources fetch-reports --source virustotal   # VT davranış özeti (4 istek/dk)
# Sandbox'ların aile kararları (aile adı, skor, aile YARA imzaları) etiket sızıntısını
# önlemek için raporlara aktarılmaz; yalnızca gözlenen davranış saklanır.
ransomaware sources mb-download --i-am-in-an-isolated-vm   # yalnızca izole VM'de

# Veri seti → model → değerlendirme → deney
ransomaware build-dataset --samples-dir D:\izole\samples
ransomaware train --split group          # veya --split temporal
ransomaware evaluate
ransomaware experiment --modes model,single,dual --limit 50

# Arayüz
streamlit run src/ransomaware/ui/app.py
```

## Yapay zekâ ajanları

* **Worker**, önceden hesaplanmış kanıt üzerinde çalışan araçlarla (statik özet, bulgular,
  import'lar, sandbox raporu, model tahmini) inceleme yapar ve yapılandırılmış JSON
  değerlendirme döndürür. Dosyanın kendisi modele hiçbir zaman gönderilmez.
* **Supervisor**, değerlendirmeyi kanıta karşı denetler; atıf yapılan bulgu kimliklerini
  doğrular, gerekirse somut geri bildirimle Worker'a yeni tur yaptırır.
* Varsayılan model `claude-opus-5-5`; `.env` ile değiştirilebilir. Zararlı yazılım içeriği
  güvenlik sınıflandırıcılarını tetikleyebileceği için **sunucu tarafı yedek model**
  (`fallbacks="default"`) açıktır; tüm zincir reddederse sonuç *Belirsiz* olur.
* Dosyadan çıkarılan dizgiler saldırgan kontrolündedir: araç çıktıları
  `<untrusted_evidence>` etiketiyle sarılır ve istemlerde yalnızca veri olarak işaretlenir.
* Ajan döngüsü bilinçli olarak Messages API üzerinde yerel olarak çalışır: kanıt ve örnekler
  analiz makinesinden çıkmaz, tur sayısı deneyler için kesin olarak sınırlanır.

## Güvenlik kuralları

- **Canlı zararlı yazılım örnekleri bu repoya asla eklenmez.** `.gitignore` binary ve
  arşiv dosyalarını engeller; örnekler yalnızca izole analiz ortamında tutulur.
- RansomAware dosyaları **hiçbir zaman çalıştırmaz**. Dinamik bulgular izole sandbox'ta
  önceden üretilmiş raporlardan okunur (`data/reports/<sha256>.json`).
- URL ile analizde dosya kullanıcının makinesine değil karantina dizinine, uzantısız ve
  salt okunur olarak indirilir. URL analizi izole analiz ortamında çalıştırılmalıdır.
- Yeterli kanıt yoksa sonuç **Belirsiz** olur. "Güvenli" kararı; yüksek önemli bulgu yoksa,
  model olasılığı güvenli eşiğinin altındaysa ve dosya incelenebiliyorsa verilir.

## Değerlendirme yöntemi

- **Sızıntısız bölme:** Örnekler aynı imphash veya düşük TLSH mesafesine göre benzerlik
  gruplarına ayrılır; eğitim/doğrulama/test bölmesi grup düzeyinde yapılır
  (`--split temporal` ile en yeni gruplar teste ayrılır).
- **Model seçimi ve eşik** yalnızca doğrulama kümesinde yapılır; test kümesinin hash
  listesi modelle birlikte saklanır ve yalnızca `evaluate` / `experiment` tarafından kullanılır.
- **Ölçütler:** F1, kesinlik, duyarlılık, yanlış pozitif/negatif oranı, aile bazında
  tespit oranı, belirsiz oranı ve analiz süresi. Belirsiz sonuçlar ikili ölçütlerde
  temkinli olarak pozitif sayılır ve ayrıca raporlanır.
- Hedef: görülmemiş Akira örneklerinde ≥ %85 F1.

## Geliştirme

```powershell
pytest                    # testler (gerçek zararlı yazılım kullanılmaz)
ruff check src tests      # lint
ruff format src tests     # biçimlendirme
mypy src                  # tip denetimi (strict)
```
