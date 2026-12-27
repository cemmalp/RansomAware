# RansomAware

**Yapay Zekâ Ajanları ile Fidye Yazılımlarının Statik ve Dinamik Analizi**
Bitirme Projesi — Malatya Turgut Özal Üniversitesi

RansomAware, kullanıcının güvenliğinden emin olmadığı bir dosyayı **çalıştırmadan önce**
inceleyen ve risk değerlendirmesini teknik gerekçeleriyle sunan bir savunma/tespit
prototipidir. Öncelikli hedef **Akira** fidye yazılımının tespitidir; LockBit ve
diğer aileler karşılaştırma için kullanılır.

## Proje Özeti

Projemizde dosyaları çalıştırmadan inceleyerek fidye yazılımı riskini belirlemeyi amaçlıyoruz. Çalışmada çoğunlukla Akira ve LockBit ailelerine odaklanıyoruz. Temel olarak iki yapay zekâ ajanının birlikte çalışmasının tek ajana göre daha doğru sonuç verip vermediğini araştırmayı hedefliyoruz.

Sistem önce dosyanın içeriğini inceleyecek ardından şifreleme ile ilgili işlevler ve yedek silme komutları gibi bulgular aranacaktır. Dosyanın daha önce hazırlanmış bir sandbox raporu varsa hash bilgisiyle bu rapora ulaşılacak, rapor bulunmaması dosyanın güvenli olduğu anlamına gelmeyecektir.

Elde edilen bilgiler ise makine öğrenmesi modeline aktarılacak. Başlangıçta Random Forest ve XGBoost gibi modeller ile denenmesi planlanmıştır. Worker ajanı bulguları değerlendirip karar verecek. Supervisor ise bu kararın kanıtlarla uyumlu olup olmadığını kontrol edecek. Sonuç kullanıcıya güvenli,şüpheli,yüksek risk veya belirsiz olarak gösterilecektir. Yeterli bilgi yoksa güvenli kararı verilmeyecek.

Veri setimizde şimdilik 144 Akira ve 132 LockBit örneği ile 400 zararsız Windows programı bulunuyor. Zararlı örneklerin etiketlerini en az iki bağımsız güvenlik firmasının sonuçlarıyla doğruluyoruz. Eğitim ve test verilerini ayırırken benzer dosyaları aynı grupta tutacağız. Eski örneklerle eğitilen sistemi yeni örneklerle de test edeceğiz. Hedefimiz daha önce görülmemiş Akira örneklerinde %85 F1 skoruna ulaşmak. Bu değer henüz elde edilen bir sonuç değil hedeflenen sonuçtur. Tek ajanlı ve iki ajanlı yapıları aynı örnekler üzerinde karşılaştırmakta projemizin alanlarından biridir.

Mobil uygulamanın Flutter ile geliştirilmesi planlanıp uygulamamızın amacı kullanıcının mobilden şüpheli bir dosyayı açmadan kontrol ettirebilmesi ve sonucu anlayabilmesini sağlamaktır. Fidye yazılımları çoğunlukla e-posta ekleri, mesajlaşma uygulamaları ve indirme bağlantıları üzerinden yayıldığı bu dönemde kullanıcının dosyayı ilk gördüğü yer çoğu zaman telefonu olabiliyor. Uygulama şüpheli indirilen dosyaları telefonda incelemez, dosyayı veya özet değerini analiz sunucusuna gönderir ve dönen sonucu anlaşılabilir şekilde nedeniyle beraber gösterir. Böylece ağır analiz işi telefona yük olmaz ve telefon ile bilgisayar aynı karar mekanizmasını kullanır. Kullanıcı geçmiş dosya analizlerine ve dosyanın güvenlik derecesi gerekçelerinin olduğu ekranlara da erişebilir.

## Mimari

```
Kullanıcı (dosya yolu / URL)
        │  ingest: hash, boyut sınırı, URL → karantina (dosya asla çalıştırılmaz)
        ▼
  Statik analiz (PE, import, entropi, dizgi) ────────┐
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

| Modül | Sorumluluk |
|---|---|
| `domain/` | Tipli, değiştirilemez veri modelleri (Pydantic) |
| `ingest/` | Dosya yolu / URL çözümleme, karantina, boyut sınırı |
| `static/` | PE analizi, gösterge kategorileri, diğer dosya türlerinin denetimi |
| `archive.py` | ZIP arşivlerinin içindeki dosyaların incelenmesi |
| `dynamic/` | Sandbox raporlarını okuma ve davranış bulguları |
| `sources/` | MalwareBazaar, Triage ve VirusTotal istemcileri |
| `features/` | Sabit sıralı özellik vektörü |
| `ml/` | Veri seti, sızıntısız bölme, eğitim, ölçütler, çıkarım |
| `agents/` | Worker, Supervisor ve sohbet asistanı (Claude API) |
| `decision.py`, `explanations.py` | Deterministik karar kuralları, şüphe puanı ve kullanıcıya gösterilen açıklamalar |
| `evidence_store.py` | Kanıtın JSON olarak saklanması |
| `pipeline.py` | Uçtan uca analiz hattı (`model` / `single` / `dual`) |
| `experiment.py` | Tek ajan / iki ajan karşılaştırması |
| `watch.py`, `notify.py` | İndirilenler klasörünü izleme ve Windows bildirimleri |
| `canary.py` | Tuzak dosyalar: şifreleme başlarsa uyarı |
| `api/`, `details.py` | Uygulamanın kullandığı HTTP API (analiz, sohbet, güvenlik) ve teknik ayrıntılar |
| `cli.py`, `cli_ml.py`, `cli_sources.py`, `cli_canary.py` | Komut satırı |
| `mobile/` (kök dizinde) | Flutter uygulaması |

## Kurulum

```powershell
py -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -e ".[dev,xgboost,tlsh,api]"
copy .env.example .env                   # ANTHROPIC_API_KEY değerini girin
```

## Kullanım

```powershell
# Tek dosya analizi (varsayılan mod: Worker + Supervisor)
ransomaware analyze C:\Users\...\setup.exe
ransomaware analyze C:\Users\...\setup.exe --mode model --json

# Temiz bir makinede zararsız örnek toplama (dosyalar kopyalanmaz, yalnızca hash + kanıt)
ransomaware collect-benign --root C:\Windows\System32 --root "C:\Program Files" --limit 2000
# İmzasız meşru programlar: model "imzasız = zararlı" kısayolunu öğrenmesin diye
ransomaware collect-benign --root C:\Windows\SysWOW64 --unsigned-only --ext .exe --limit 250

# Zararlı örnek etiketleri ve hazır sandbox raporları
# (.env: MALWAREBAZAAR_AUTH_KEY, TRIAGE_API_KEY, VIRUSTOTAL_API_KEY)
ransomaware sources mb-import --signature Akira --family akira
ransomaware sources mb-import --signature LockBit --family lockbit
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

# İndirilenler klasörünü izleme: yeni dosyalar açılmadan incelenir, riskliyse bildirim gelir
ransomaware watch                 # başka klasör: --folder D:\Indirmeler

# Uygulama: önce sunucu, sonra Flutter istemcisi
ransomaware serve
cd mobile; flutter run -d windows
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
- Windows programı olmayan dosyalar modele verilmez; `static/formats.py` kurallarıyla
  incelenir (belgeler `static/documents.py`, komutlar `static/scripts.py`; makro, PDF kodu, gizlenmiş program, tehlikeli komut). İçeriği eksiksiz
  denetlenen resim, metin ve belgeler "Güvenli" olabilir. Komut dosyalarına yalnızca her satırı
  zararsız olduğu bilinen basit dosyalarsa "Güvenli" denir.
- ZIP arşivlerinin içindeki dosyalar bellekte tek tek incelenir ve en riskli sonuç gösterilir;
  şifreli, çok büyük veya iç içe geçmiş arşivlere "Güvenli" denmez.
- API'ye yüklenen dosyanın kopyası analiz bitince silinir.
- Yeterli kanıt yoksa sonuç **Belirsiz** olur. "Güvenli" kararı; yüksek önemli bulgu yoksa,
  model olasılığı güvenli eşiğinin altındaysa ve dosya incelenebiliyorsa verilir.
- Model dosyayı zararlı buluyorsa ve en az iki farklı türde güçlü bulgu varsa (ör. fidye notu ve
  yedek silme) "Şüpheli" sonucu **Yüksek Risk**'e yükseltilir.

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
