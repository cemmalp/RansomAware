# Deney: Model, tek ajan ve iki ajan karşılaştırması

**Tarih:** 24 Aralık 2026 · **Ham veri:** [`results.csv`](results.csv) (pilot: [`pilot.csv`](pilot.csv))

## Soru
İki ajanlı (Worker + Supervisor) değerlendirme, tek ajana ve yalnızca makine öğrenmesi modeline
göre daha doğru karar veriyor mu? Bunun maliyeti ve süresi ne?

## Düzen
- **Örnekler:** Modelin hiç görmediği test kümesinden seçilen 59 dosya: 30 Akira, 29 zararsız.
  60 dosya planlandı, bütçe sınırı (8 $) son dosyadan önce deneyi durdurdu.
- **Seçim:** Her sınıfın yarısı modelin en kararsız kaldığı dosyalardan, kalanı rastgele seçildi
  (tohum 42). Birbirinin kopyası gibi olan Akira örnekleri (aynı `imphash`) sona bırakıldı.
- **Modlar:** Her dosya aynı kanıtla üç kez değerlendirildi: model, tek ajan, iki ajan.
- **Ajan modeli:** `claude-opus-5-5`; Worker `medium`, Supervisor `high` düşünme düzeyi.
- **Ölçüt:** "Belirsiz" sonuç temkinli olarak *pozitif* sayıldı. Zararsız bir dosyanın
  "Belirsiz" çıkması bu yüzden yanlış pozitif sayılır.

## Sonuçlar

| Mod | F1 | Yakalanan Akira | Zararsızda yanlış pozitif | Belirsiz oranı | Dosya başına süre | Dosya başına maliyet |
|---|---|---|---|---|---|---|
| Model | **0,938** | 30/30 | 4/29 (%13,8) | %6,8 | ~0 sn | 0 $ |
| Tek ajan | 0,909 | 30/30 | 6/29 (%20,7) | %10,2 | 11,9 sn | 0,048 $ |
| İki ajan | 0,857 | 30/30 | 10/29 (%34,5) | %16,9 | 27,8 sn | 0,086 $ |

Toplam API maliyeti: tek ajan 2,82 $, iki ajan 5,05 $ (pilot dahil 8,55 $).

**Önemli ayrıntı:** Üç modda da hiçbir zararsız dosya "Şüpheli" veya "Yüksek Risk" çıkmadı.
Yanlış pozitiflerin tamamı "Belirsiz" sonuçlardır; yani fark gerçek bir yanlış alarm değil,
"emin olamıyorum" deme sıklığıdır.

### Kurallardan önceki ham ajan kararı
Son karar, ajan kararının kurallardan geçmiş hâlidir. Ajanların kendi başına ne dediğine bakınca:

| Mod | Ham F1 | Ham yanlış pozitif | Kuralların değiştirdiği karar |
|---|---|---|---|
| Tek ajan | **0,952** | 3/29 | 3 |
| İki ajan | 0,870 | 9/29 | 1 |

Tek ajanın ham kararı modelden de iyi (3'e karşı 4 yanlış pozitif), ama kurallar 3 kararını
temkinli tarafa çektiği için son skoru düştü.

### Modların ayrıştığı dosyalar
59 dosyanın 53'ünde üç mod aynı kararı verdi. Ayrışan 6 dosyanın hepsi **zararsız** ve hepsinde
model "Güvenli" dedi (olasılık 0,02-0,19). İki ajan bu 6 dosyanın hepsini "Belirsiz" buldu; 4'ünde
Supervisor, Worker'ın "Güvenli" kararını reddedip ikinci tur istedi.

Bu dosyalar meşru sistem yazılımlarıdır (`trace_processor_daemon.exe`,
`Windows.Management.Service.dll` gibi). Şifreleme API'si, dosya dolaşma ve servis denetimi
gibi fidye yazılımında da görülen yetenekler taşırlar. Supervisor bu yetenekleri görünce
güvenliği doğrulanamaz saydı.

**İstatistik (McNemar kesin testi, ayrışan çiftler):** Model ile iki ajan arasındaki fark anlamlı
(6 ayrışan çiftin 6'sı aynı yönde, p ≈ 0,03). Model ile tek ajan (p = 0,5) ve tek ajan ile iki ajan
(p ≈ 0,13) arasındaki farklar bu örneklem büyüklüğünde anlamlı değil.

## Yorum
1. **Akira tespitinde ajanlar fark yaratmadı:** Üç mod da 30 Akira'nın 30'unu yakaladı. Model
   burada zaten tavanda.
2. **İki ajan daha temkinli, ama daha doğru değil:** Supervisor, çift kullanımlı yetenekleri olan
   meşru yazılımlarda "Güvenli" kararını onaylamıyor. Bu, "zararlıyı kaçırma" riskini değil,
   "emin olamıyorum" oranını artırıyor. Kullanıcı açısından gereksiz uyarı demek.
3. **Maliyet ve süre:** İki ajan, tek ajana göre ~1,8 kat pahalı ve ~2,3 kat yavaş.
4. **Ajanların asıl katkısı açıklamada olabilir:** Bu deney yalnızca kararı ölçtü. Ajanların
   kullanıcıya yazdığı gerekçe ve bulduğu destekleyici kanıt ayrıca değerlendirilmeli.

## Sınırlılıklar
- **Kolay Akira kümesi:** Test kümesindeki Akira örneklerinin çoğu birbirine çok benziyor; modelin
  0,70'in altında olasılık verdiği Akira yok. Ajanların zor zararlılarda fark yaratıp yaratmadığı
  bu deneyle ölçülemedi. Yeni ve farklı Akira sürümleriyle tekrarlanmalı.
- **Küçük örneklem:** 59 dosya; özellikle tek ajan ile iki ajan farkı için yetersiz.
- **Tek koşu:** Dil modelleri her çalıştırmada biraz farklı karar verebilir. Her dosya bir kez
  değerlendirildi.
- **Kuralların etkisi:** Son kararı çoğu zaman kurallar belirliyor; bu, ajan farkını gizleyebilir.

## Sonraki adımlar
- Daha çeşitli ve zor Akira örnekleriyle tekrar (yol haritasındaki 4. adım).
- Supervisor yönergesinde çift kullanımlı yeteneklere bakışın gözden geçirilmesi.
- Her dosyanın 3 kez değerlendirilip kararlılığın ölçülmesi.
