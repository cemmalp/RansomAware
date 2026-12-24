# UPX ile paketlenmiş dosya testi (A: güvenli programlar)

**Tarih:** 25 Aralık 2026
**Model:** Mevcut demo modeli, ajansız (yalnızca model ve kurallar)
**Araç:** UPX 5.3.1 (resmi GitHub sürümü, SHA-256 doğrulandı), `upx -9 --force`

## Yöntem

- 30 zararsız Windows programının kopyası alındı:
  - 22'si Windows'un kendi programları: notepad, cmd, robocopy, certutil vb.
  - 8'i başka üreticilerin programları: Git araçları, VirtualBox, Dart.
- Her biri UPX ile paketlendi.
- Paketlemeden önceki ve sonraki kararlar karşılaştırıldı.
- Gerekçeler SHAP ile okundu.

## Sonuç

| Paketlemeden önce | Paketlendikten sonra | Dosya |
|---|---|---|
| Güvenli | Yüksek Risk | 16 |
| Güvenli | Şüpheli | 12 |
| Güvenli | Belirsiz | 2 |

**30 güvenli programın 30'u da paketlenince yanlış alarm verdi; 16'sı Yüksek Risk.**

## Neden (SHAP)

- Her dosyada modeli en çok iten özellik **en karmaşık bölümün entropisi** oldu: riski +17 ile +21 puan artırdı.
- Bunu genel dosya entropisi (+9 ile +14 puan) ve hem yazılabilir hem çalıştırılabilir bölüm (+6 ile +8 puan) izledi.
- Model "paketli/şifreli görünen dosya = fidye yazılımı" kısayolunu öğrenmiş.
- Bunun sebebi büyük ihtimalle eğitim verisi: güvenli dosyaların neredeyse hiçbiri paketli değil, fidye yazılımlarının bir kısmı paketli. Bu, bilinen bir veri seti yanlılığıdır.
- Yeni Akira testindeki gözlemin tersi aynı şeyi doğruluyor: yeni Akira'lar daha az paketli olduğu için modelin olasılığı düşüyordu.

## Uygulanan kural (25 Aralık 2026)

Kural `decision.py` içinde `_require_strong_finding` olarak eklendi. Gerçek kuralla yeniden ölçüldü:

| | Kuraldan önce | Kuraldan sonra |
|---|---|---|
| Paketli güvenli: Yüksek Risk | 16 | 0 |
| Paketli güvenli: Şüpheli | 12 | 28 |
| Paketli güvenli: Belirsiz | 2 | 2 |
| Yeni Akira (17): Yüksek Risk | 17 | 17 |

Ön ölçüm aşağıda.

## Aday kural (ön ölçüm)

**Kural:** Hiç yüksek önemli bulgu yoksa model tek başına "Yüksek Risk" diyemez, en fazla "Şüpheli" der. Paketleme bulguları orta ve düşük önemli sayılır.

Mevcut 1019 dosyalık veri setinde denendi:

| | Şimdi | Aday kural ile |
|---|---|---|
| Fidye: Yüksek Risk | 265 | 244 |
| Fidye: Şüpheli | 9 | 30 |
| Fidye: kaçırılan | 0 | 0 |
| Güvenli: Yüksek Risk | 1 | 0 |

- Hiçbir fidye yazılımı kaçırılmıyor; 21'i yalnızca "Şüpheli"ye iniyor.
- Paketli güvenli programlarda 16 Yüksek Risk kararı Şüpheli'ye iner. Ancak yanlış alarmın kendisi kalkmaz.

## Kalıcı çözüm (demodan sonra)

- Eğitim verisine paketlenmiş güvenli programlar eklenmeli; isteğe bağlı olarak fidye örneklerinin paketli/paketsiz kopyaları da eklenebilir.
- Model, paketlemeyi tek başına zararlılık işareti saymamayı öğrenmeli.
- Demo modeli demodan önce değiştirilmeyecek.

# B: UPX ile paketlenmiş Akira

**Yöntem:**
- Yeni genelleme testindeki 13 Windows Akira (`data/akira_holdout.csv`) izole sanal makinede, ağ kesikken UPX 5.3.1 ile paketlendi (`-9 --force`). Hiçbiri çalıştırılmadı.
- Paketli hallerin statik kanıtı çıkarıldı, örnekler silindi, makine temiz kayda döndürüldü.
- Kanıt, aynı dosyaların paketsiz kanıtıyla karşılaştırıldı.
- Karar: güçlü bulgu kuralı açıkken, ajansız.

| | Paketsiz | Paketli |
|---|---|---|
| Yüksek Risk | 13 | 12 |
| Şüpheli | 0 | 1 |
| Kaçırılan | 0 | 0 |
| Model olasılığı | %70–75 | %97–98 |
| Görünen Windows işlevi | 138–155 | 11–12 |
| Güçlü bulgu türü | 3 | 0–1 (yalnızca aile işareti) |

**Yorum:**
- Paketleme, fidye yazılımına özgü işlevleri gizledi: şifreleme, Restart Manager, yedek silme. Güçlü bulguların çoğu kayboldu.
- Model olasılığı ise arttı. SHAP'a göre nedeni yine bölüm entropisi (+20 puan) ve genel entropi (+13 puan).
- Yani paketli Akira'yı şu an **doğru sonuca yanlış nedenle** yakalıyoruz. Aynı kısayol, A kısmında güvenli programlara yanlış alarm verdiriyordu.
- 12 dosyada geriye kalan tek güçlü bulgu, paketlemeden etkilenmeyen bir Akira dizgisi (aile işareti). 1 dosyada o da yok; bu dosya kural gereği "Şüpheli" oldu ama yine işaretli kaldı.

**Sonuç ve öneri:**
- Model demodan sonra paketli güvenli programlarla yeniden eğitilirse, paketli Akira'ya verdiği yüksek olasılık da büyük ihtimalle düşecek.
- O yüzden yeniden eğitimle birlikte UPX'in **açılması** da eklenmeli: UPX paketli dosyayı tanıyıp `upx -d` ile geçici olarak açmak, sonra statik analizi açılmış kopya üzerinde yapmak. Böylece gizlenen işlevler yeniden görünür.
- Bu yaklaşım yalnızca standart UPX için geçerli. Özel paketleyiciler için davranış (sandbox) raporu gerekir.
