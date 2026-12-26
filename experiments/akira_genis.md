# Genişletilmiş Akira testi

**Tarih:** 26 Aralık 2026
**Model:** Mevcut demo modeli (yeniden eğitilmedi, bu örnekler eğitimde yok)

## Veri

| Grup | Adet | Kaynak |
|---|---|---|
| Windows PE Akira | 127 | Triage ve MalwareBazaar |
| Linux/ESXi ELF Akira | 26 | Triage ve MalwareBazaar |

- Hash listesi `data/akira_genis.csv`, VirusTotal doğrulaması `data/akira_genis_vt.csv`.
- 193 adaydan 153'ü seçildi: her birine en az 8 antivirüs motoru "Akira" diyor. Arşivler, başka
  aileler ve Neshta virüsü bulaşmış kopyalar elendi.
- İlk görülme tarihleri Nisan 2023 – Kasım 2026. Eğitim ve önceki genelleme testiyle hash çakışması yok.
- Örnekler yalnızca izole sanal makinede, ağ kesikken statik olarak incelendi; hiçbiri
  çalıştırılmadı. Sonra silindiler ve makine temiz kayda döndürüldü.

## Sonuç (ajansız, yalnızca model ve kurallar)

| Grup | Adet | Yüksek Risk | Belirsiz | Güvenli |
|---|---|---|---|---|
| Windows PE | 127 | 124 | 3 | 0 |
| Linux/ESXi ELF | 26 | 26 | 0 | 0 |
| **Toplam** | **153** | **150 (%98)** | **3** | **0** |

Eğitimdeki en yeni Akira'dan (26 Ağustos 2025) sonra görülen 68 Windows örneğinin 68'i yakalandı.

## Dikkat edilmesi gerekenler

- **%98, tamamen yeni sürümler için geçerli değil.** Benzerlik gruplamasına (imphash + TLSH) göre
  yakalanan 124 Windows örneğinin hepsi eğitimdeki zararlılara benziyor. Eğitime benzemeyen yalnızca
  3 örnek (2 grup) var ve **üçü de "Belirsiz" kaldı**:
  - `131da83b521f`, `28cea00267fa`: Megazord (Akira'nın Rust ile yazılmış türü), olasılık 0.25 ve 0.32
  - `5cddd87ae2b8`: DLL, olasılık 0.49
- Bu üç dosyada fidye notu ve aile izi bulundu; yani güçlü bulgu vardı ama model olasılığı düşük
  olduğu için karar yükseltilmedi.
- **Linux sonucu dosyadaki yazılara dayanıyor.** Model bu dosyalara bakmıyor. Aile izi bulgusu
  çıkarılınca 26 dosya "Şüpheli", fidye notu da çıkarılınca "Belirsiz" oluyor.
- Windows'ta aynı iki bulgu çıkarılınca 124 dosya "Yüksek Risk" yerine "Şüpheli" oluyor; yani yine işaretleniyor.

## Sonradan eklenen kural

Bu testten sonra karar kurallarına şu eklendi: dosyada en az iki farklı türde güçlü bulgu varsa
sonuç "Şüpheli"nin altına inmez. Yukarıdaki tablo kuraldan **önceki** sonuçtur.

- Kaçan üç dosya bu kuralla "Şüpheli" oluyor; 153 örnekten "Belirsiz" kalan yok.
- Eldeki 744 zararsız dosyanın hiçbirinde iki güçlü bulgu türü yok, sonuçları değişmedi.
- Kural bu örnekler görüldükten sonra tasarlandığı için bu iyileşme bağımsız bir kanıt sayılmaz;
  yeni örneklerle ayrıca sınanmalıdır.
