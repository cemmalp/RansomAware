# RansomAware

**Yapay Zekâ Ajanları ile Fidye Yazılımlarının Statik ve Dinamik Analizi**
Bitirme Projesi — Malatya Turgut Özal Üniversitesi

RansomAware, kullanıcının güvenliğinden emin olmadığı bir dosyayı **çalıştırmadan önce**
inceleyen ve risk değerlendirmesini teknik gerekçeleriyle sunan bir savunma/tespit
prototipidir. Öncelikli hedef **Akira** fidye yazılımının tespitidir; LockBit ve
diğer aileler karşılaştırma için kullanılır.

## Proje Özeti

Projemizde dosyaları çalıştırmadan inceleyerek fidye yazılımı riskini belirlemeyi amaçlıyoruz. Çalışmada çoğunlukla Akira ve LockBit ailelerine odaklanıyoruz. Temel araştırma sorumuz, iki yapay zekâ ajanının birlikte çalışmasının tek ajana göre daha doğru sonuç verip vermediğidir.

Sistem önce dosyanın içeriğini inceler; şifreleme ile ilgili işlevler ve yedek silme komutları gibi bulguları arar. Dosyanın daha önce hazırlanmış bir sandbox raporu varsa hash bilgisiyle bu rapora ulaşılır. Rapor bulunmaması dosyanın güvenli olduğu anlamına gelmez.

Elde edilen bilgiler makine öğrenmesi modeline aktarılır. Worker ajanı bulguları değerlendirip karar verir, Supervisor bu kararın kanıtlarla uyumlu olup olmadığını denetler. Sonuç kullanıcıya güvenli, şüpheli, yüksek risk veya belirsiz olarak, 1-100 arası bir şüphe puanıyla gösterilir. Yeterli bilgi yoksa güvenli kararı verilmez.

Fidye yazılımları çoğunlukla e-posta ekleri, mesajlaşma uygulamaları ve indirme bağlantılarıyla yayıldığı için kullanıcının dosyayı ilk gördüğü yer çoğu zaman telefonudur. Bu yüzden Flutter ile Windows ve Android'de çalışan bir uygulama geliştirdik. Uygulama dosyayı cihazda incelemez; analiz sunucusuna gönderir ve sonucu nedeniyle birlikte gösterir. Böylece telefon ve bilgisayar aynı karar mekanizmasını kullanır.

## Neler yapabiliyor?

- **Dosya ve klasör tarama:** Program, belge, PDF, komut dosyası ve ZIP arşivleri açılmadan incelenir.
  Klasör tarama telefonda da çalışır; uygulama yalnızca seçilen klasörü görebilir.
- **Link kontrolü:** Bağlantıdaki dosya kullanıcının bilgisayarına inmeden, ayrı bir sanal makinede indirilip
  çalıştırılmadan incelenir. Başka siteye yönlendirme, şifresiz bağlantı ve taklit olabilecek site adları
  için uyarı verilir. Web sayfası açan linkte "Dosya indirmiyor" yazılır;
  sayfanın kendisi (ör. sahte giriş ekranı) değerlendirilmez.
- **Şüphe puanı:** Karar, renkli bir halka içinde 1-100 arası puanla gösterilir.

  | Puan | Karar |
  |---|---|
  | 1-19 | Güvenli |
  | 20-49 | Belirsiz |
  | 50-79 | Şüpheli |
  | 80-100 | Yüksek Risk |

  Puan bir olasılık değildir; model sonucu ile güçlü bulgulardan hesaplanır ve kararı değiştirmez.
- **Sohbet asistanı:** Kullanıcı taranan dosyanın sonucunu sade dille sorabilir (Claude API anahtarı gerekir).
- **Karantina (Windows):** Riskli dosya açılamayacak biçimde saklanır, istenirse geri yüklenir. Klasör
  özetindeki tek düğmeyle riskli dosyaların hepsi alınabilir.
- **Önceki taramayla karşılaştırma:** Aynı klasör yeniden taranınca özet "3 yeni dosya, 1 yeni risk"
  gibi farkları listeler. Klasör, yolunun özetiyle (SHA-256) tanınır; yolun kendisi saklanmaz.
- **Paylaşarak tarama (Android):** Başka bir uygulamadan gelen dosya "Paylaş" menüsüyle kontrol edilir.
- **Kullanıcı hesapları:** Hesap giriş ekranından açılır, parola hesap menüsünden değiştirilir. Geçmiş
  hesaba bağlıdır; her kullanıcı yalnızca kendi taramalarını görür.
- **Klasör özeti:** Tarama bitince güvenlik puanı, dosya sayıları ve klasörün güvenli görünüp
  görünmediği tek sayfada gösterilir. Tek bir riskli dosya klasörü riskli yapar.
- **Sağ tık menüsü (Windows):** Ayarlar'dan açılınca dosya ve klasörlerin sağ tık menüsüne
  "RansomAware ile tara" eklenir; dosya hemen taranır, klasör tarama ekranında açılır.
- **Auto Watch (Windows):** Sağ üstteki anahtar açıkken İndirilenler klasörüne gelen dosyalar
  kendiliğinden incelenir, riskliyse bildirim gelir. Sonuçlar "İndirme geçmişi" ekranındadır.
- **Tuzak dosyalar (Windows):** Gizli tuzak dosyalar değişirse uyarı verilir.

## Sonuçlar

**Veri seti:** 144 Akira, 132 LockBit ve 744 zararsız Windows programı. Zararlı etiketleri en az iki
bağımsız güvenlik firmasının sonucuyla doğrulandı. Kullanılan model Random Forest'tır.

| Test | Sonuç |
|---|---|
| Ayrılmış test kümesi (137 Akira, 148 zararsız) | F1 = 1,00 |
| Yeni Akira örnekleri (13 Windows, 4 Linux) | 17/17 Yüksek Risk |
| Genişletilmiş Akira testi (127 Windows, 26 Linux) | 150/153 Yüksek Risk, 3 Belirsiz |
| Ajan deneyi (test kümesinden 30 Akira, 29 zararsız) | F1: model 0,938 · tek ajan 0,909 · iki ajan 0,857 |

Başlangıçtaki hedefimiz, daha önce görülmemiş Akira örneklerinde en az %85 F1 idi; ayrılmış test
kümesinde bu hedef aşıldı.

**Araştırma sorusunun cevabı:** Bu deneyde iki ajan daha doğru sonuç vermedi. Üç yöntem de 30
Akira'nın hepsini yakaladı; iki ajan zararsız dosyalarda daha sık "Belirsiz" dedi, tek ajana göre yaklaşık 1,8 kat
pahalı ve 2,3 kat yavaştı. Tek ajan ile iki ajan arasındaki fark, 59 dosyada istatistiksel olarak
anlamlı değildir.

### Sınırlar

- **F1 = 1,00 tek başına yanıltıcıdır.** Testteki 137 Akira birbirine çok benzer ve tek bir benzerlik
  grubundadır. Bu gruptan hiçbir örnek eğitimde yoktu, ama sonuç çeşitliliği ölçmez.
- **Çok farklı sürümler zordur.** Genişletilmiş testte veri setindeki hiçbir dosyaya benzemeyen yalnızca
  3 Windows örneği vardı ve model üçünü de kaçırdı ("Belirsiz"). Sonradan eklenen kuralla "Şüpheli"
  oluyorlar; bu kural yeni örneklerle ayrıca sınanmalıdır.
- **Linux dosyalarına model bakmaz.** Karar, dosyadaki fidye notu ve aile izlerine dayanır.
- **Paketlenmiş programlar yanlış alarm verir.** UPX ile paketlenen 30 zararsız programın 28'i
  "Şüpheli", 2'si "Belirsiz" çıktı.

Ayrıntılar: [ajan deneyi](experiments/sonuclar.md) · [yeni Akira testi](experiments/akira_holdout.md) ·
[genişletilmiş Akira testi](experiments/akira_genis.md) · [UPX testi](experiments/upx_paketleme.md)

## Mimari

```
Kullanıcı (dosya yolu / URL)
        │  ingest: hash, boyut sınırı, URL → karantina (dosya asla çalıştırılmaz)
        ▼
  Statik analiz (PE, belge, komut, arşiv) ───────────┐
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
   Sonuç: Güvenli · Şüpheli · Yüksek Risk · Belirsiz  (+ şüphe puanı, bulgular ve gerekçe)
```

### Katmanlar

| Modül | Sorumluluk |
|---|---|
| `domain/` | Tipli, değiştirilemez veri modelleri (Pydantic) |
| `ingest/` | Dosya yolu / URL çözümleme, karantina, boyut sınırı |
| `links/` | Link kontrolü: sanal makinede indirme ve inceleme (`worker.py`, `fetch.py`), makinenin yönetimi (`machine.py`, `checker.py`) |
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
| `accounts.py` | Kullanıcı hesapları, oturumlar ve geçmiş (SQLite) |
| `canary.py` | Tuzak dosyalar: şifreleme başlarsa uyarı |
| `api/`, `details.py` | Uygulamanın kullandığı HTTP API (giriş, analiz, geçmiş, sohbet, güvenlik) ve teknik ayrıntılar |
| `cli.py`, `cli_ml.py`, `cli_sources.py`, `cli_canary.py`, `cli_users.py` | Komut satırı |
| `mobile/` (kök dizinde) | Flutter uygulaması |

## Kurulum

```powershell
py -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -e ".[dev,xgboost,tlsh,api]"
copy .env.example .env                   # ANTHROPIC_API_KEY değerini girin
```

Python 3.11 veya üstü gerekir. Eğitilmiş model ve kanıt dosyaları repoda yoktur; model
`build-dataset` ve `train` ile üretilir (aşağıda). Claude API anahtarı yalnızca ajanlar ve sohbet
için gerekir; `--mode model` anahtarsız çalışır.

Model dosyası yalnızca eğitildiği scikit-learn sürümüyle güvenle açılır; sürüm bu yüzden
`pyproject.toml` içinde sabittir (1.9.1). Yükseltirseniz modeli yeniden eğitin.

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

# Tuzak dosyalar: şifreleme başlarsa uyarı verir
ransomaware canary place --folder D:\Belgeler
ransomaware canary watch
ransomaware canary remove

# Uygulama: önce hesap, sonra sunucu ve Flutter istemcisi
ransomaware users demo            # 3 örnek kullanıcı
ransomaware users add ali         # kendi hesabınız (uygulamadan da açılabilir)
ransomaware users password ali    # unutulan parolayı yeniler
ransomaware serve
cd mobile; flutter run -d windows
```

Örnek kullanıcıların adları ve parolaları `demo/kullanicilar.json` dosyasındadır. Parolaları herkese
açık olduğu için yalnızca yerel sunucuda çalışırlar; ağa açık sunucuda giriş yapamazlar.

### Link kontrolü makinesi

Link kontrolü VirtualBox'ta `RansomAware-Link` adlı bir Ubuntu makinesi ister; makine yoksa uygulamanın geri
kalanı çalışmaya devam eder. Kurulum:

1. Python yüklü, temiz bir Ubuntu makinesinin kopyasını bu adla oluşturun. Paylaşılan klasör, ortak pano ve
   sürükle-bırak kapalı olsun.
2. `src/`, `models/`, `scripts/`, `pyproject.toml` ve `README.md` dosyalarını makineye kopyalayıp
   `sudo bash scripts/link-vm/kur.sh` çalıştırın.
3. Makineyi kapatın ve bilgisayarda şunları çalıştırın:

```powershell
VBoxManage modifyvm RansomAware-Link --nat-pf1 "link,tcp,127.0.0.1,8770,,8770"
VBoxManage modifyvm RansomAware-Link --nat-localhostreachable1 off
VBoxManage snapshot RansomAware-Link take hazir
```

Sunucu makineyi link ekranı açılınca başlatır (yaklaşık 50 saniye), her bağlantıdan sonra `hazir` kaydına
döndürür ve 10 dakika kullanılmazsa kapatır. İnceleme kodu veya model değişince eski `hazir` kaydını silip
2. ve 3. adımları yineleyin; yinelenmezse sonuçta uyarı gösterilir.

### Demo dosyaları

`demo/` klasöründeki dosyaların tamamı zararsızdır; bazıları yalnızca riskli görünecek biçimde
hazırlanmıştır. `.gitignore` arşivleri ve `.exe` dosyalarını engellediği için `*` işaretliler repoda yoktur.

| Dosya | Sonuç (`--mode model`) |
|---|---|
| `ders-notu.txt`, `logo.png`, `rapor.pdf`, `belgeler.zip`* | Güvenli |
| `yedekle.bat` | Belirsiz |
| `ekler/DOSYALARIM_NEREDE.txt`, `ekler/fatura.pdf.exe`*, `ekler/mail-eki.zip`* | Şüpheli |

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
  `<untrusted_evidence>` etiketiyle sarılır ve istemlerde yalnızca veri olarak işaretlenir. İçerik
  kaçışlanır; dosya adına yazılan bir kapanış etiketi bu sınırın dışına çıkamaz.
* Ajanların birbirine yazdığı metin de `<agent_message>` etiketiyle gider: zararlı bir dosya ajanlardan
  birini yanıltırsa, onun metni diğerine talimat olarak ulaşmaz. (Ajan deneyi bu etiketten önce yapıldı.)
* Ajan döngüsü bilinçli olarak Messages API üzerinde yerel olarak çalışır: kanıt ve örnekler
  analiz makinesinden çıkmaz, tur sayısı deneyler için kesin olarak sınırlanır.

## Güvenlik kuralları

- **Canlı zararlı yazılım örnekleri bu repoya asla eklenmez.** `.gitignore` binary ve
  arşiv dosyalarını engeller; örnekler yalnızca izole analiz ortamında tutulur.
- RansomAware dosyaları **hiçbir zaman çalıştırmaz**. Dinamik bulgular izole sandbox'ta
  önceden üretilmiş raporlardan okunur (`data/reports/<sha256>.json`).
- URL ile analizde dosya kullanıcının makinesine değil karantina dizinine, uzantısız ve
  salt okunur olarak indirilir. URL analizi izole analiz ortamında çalıştırılmalıdır.
- Uygulamadaki link kontrolünde dosyayı sanal makine indirir; bilgisayara yalnızca kanıt (JSON) gelir ve
  karar burada verilir. Makine her bağlantıdan sonra temiz kaydına döner. Kötü niyetli bir bağlantı ev ağına
  veya bilgisayara ulaşamaz: hem indirme kodu hem makinenin servis ayarı hem de sanal ağ bunu engeller. Yanıtta
  dosyanın özeti de bulunur; site sonradan başka bir dosya verebileceği için indirilen dosya yine taranmalıdır.
- Windows programı olmayan dosyalar modele verilmez; `static/formats.py` kurallarıyla
  incelenir (belgeler `static/documents.py`, komutlar `static/scripts.py`; makro, PDF kodu,
  gizlenmiş program, tehlikeli komut). İçeriği eksiksiz denetlenen resim, metin ve belgeler "Güvenli" olabilir. Komut dosyalarına yalnızca her satırı
  zararsız olduğu bilinen basit dosyalarsa "Güvenli" denir.
- Python ve modern JavaScript kodunun ne yapabildiğine bakılır (`static/code.py`). Şifreleme, dosyaları
  bulup değiştirme, program çalıştırma veya gizlenmiş kod yoksa "Güvenli", varsa "Belirsiz" olur. Her
  dosya tek başına incelenir; temiz bir dosya yanındaki başka bir dosyayı çağırabilir.
- `.git` klasöründeki kayıtlar adına göre değil, SHA-1 özeti doğrulanarak tanınır (`static/git_data.py`).
- ZIP arşivlerinin içindeki dosyalar bellekte tek tek incelenir ve en riskli sonuç gösterilir;
  şifreli, çok büyük veya iç içe geçmiş arşivlere "Güvenli" denmez.
- API'ye yüklenen dosyanın kopyası analiz bitince silinir. Sunucu varsayılan olarak yalnızca aynı
  bilgisayardan bağlantı kabul eder; ağa açmak için API anahtarı zorunludur. Anahtar ve boyut, dosya
  diske yazılmadan önce denetlenir; tarayıcıdan (`Origin` başlığıyla) gelen istekler reddedilir.
- Sunucu durumu, giriş ve hesap açma dışındaki her istek oturum ister; oturum da dosya alınmadan önce denetlenir.
  Parolalar scrypt ile, oturum anahtarları yalnızca özetleriyle saklanır. Art arda 5 yanlış denemede o
  kullanıcı adı 30 saniye kilitlenir. Parola değişince hesabın diğer oturumları kapanır. Toplam
  100 hesaba ulaşılınca uygulamadan yeni hesap açılamaz; sunucu ağa açıksa hesap açmak için de API
  anahtarı gerekir. Hesaplar `~/.ransomaware/accounts.db` dosyasındadır.
- Auto Watch yalnızca yerel sunucuda açılabilir; ağdaki başka bir cihaz bu bilgisayarın
  İndirilenler klasörünü izletemez.
- Sunucu düz HTTP kullanır. Güvenilmeyen bir ağda önüne HTTPS sağlayan bir vekil sunucu konmalıdır.
- Yeterli kanıt yoksa sonuç **Belirsiz** olur. "Güvenli" kararı; yüksek önemli bulgu yoksa,
  model olasılığı güvenli eşiğinin altındaysa ve dosya incelenebiliyorsa verilir.
- Model dosyayı zararlı buluyorsa ve en az iki farklı türde güçlü bulgu varsa (ör. fidye notu ve
  yedek silme) "Şüpheli" sonucu **Yüksek Risk**'e yükseltilir. İki farklı türde güçlü bulgu varsa
  sonuç, model ne derse desin "Şüpheli"nin altına inmez.
- Güçlü bulgu yoksa model tek başına "Yüksek Risk" diyemez, en fazla "Şüpheli" der.

## Değerlendirme yöntemi

- **Sızıntısız bölme:** Örnekler aynı imphash veya düşük TLSH mesafesine göre benzerlik
  gruplarına ayrılır; eğitim/doğrulama/test bölmesi grup düzeyinde yapılır
  (`--split temporal` ile en yeni gruplar teste ayrılır).
- **Model seçimi ve eşik** yalnızca doğrulama kümesinde yapılır; test kümesinin hash
  listesi modelle birlikte saklanır ve yalnızca `evaluate` / `experiment` tarafından kullanılır.
- **Ölçütler:** F1, kesinlik, duyarlılık, yanlış pozitif/negatif oranı, aile bazında
  tespit oranı, belirsiz oranı ve analiz süresi. Belirsiz sonuçlar ikili ölçütlerde
  temkinli olarak pozitif sayılır ve ayrıca raporlanır.

## Geliştirme

```powershell
pytest                    # testler (gerçek zararlı yazılım kullanılmaz)
ruff check src tests      # lint
ruff format src tests     # biçimlendirme
mypy src                  # tip denetimi (strict)

cd mobile; flutter test   # uygulama testleri
```
