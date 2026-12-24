# Yeni Akira örnekleriyle genelleme testi

**Tarih:** 25 Aralık 2026
**Model:** Mevcut demo modeli (yeniden eğitilmedi, bu örnekler eğitimde yok)

## Veri

| Grup | Adet | İlk görülme | Kaynak |
|---|---|---|---|
| Windows PE Akira | 13 | Ekim 2025 – Ağustos 2026 | Triage (`data/akira_holdout.csv`) |
| Linux/ESXi ELF Akira | 4 | Haziran – Aralık 2026 | MalwareBazaar (`data/akira_holdout_elf.csv`) |

- Her örnekte en az 2 antivirüs motoru "Akira" dedi (`data/akira_holdout_vt.csv`).
- Eğitim verisindeki hash'lerle çakışma yok.
- Örnekler yalnızca izole sanal makinede, ağ kesikken statik olarak incelendi; hiçbiri çalıştırılmadı.
- Bilgisayara yalnızca kanıt JSON'ları geldi; örnekler sanal makinede silindi, makine temiz kayda döndürüldü.

## Sonuç (ajansız, yalnızca model ve kurallar)

| Grup | Yüksek Risk | Şüpheli | Belirsiz | Güvenli |
|---|---|---|---|---|
| Windows PE (13) | 13 | 0 | 0 | 0 |
| Linux ELF (4) | 4 | 0 | 0 | 0 |

**17/17 örnek yakalandı.**

## Dikkat edilmesi gerekenler

- **Model olasılıkları:** Windows örneklerinde 0.70–0.75 aralığında. Bu değerler Yüksek Risk eşiğinin (0.80) altında, yani model tek başına "Şüpheli" diyor.
  - Yüksek Risk kararını, aynı dosyada bulunan güçlü statik bulgular veriyor: yedek/gölge kopya silme, Restart Manager, servis durdurma.
  - Model yeni örneklerde eğitimdekinden daha az emin. Bu hafif bir kayma işaretidir; demodan sonra bu örneklerle yeniden eğitim için iyi bir gerekçe.
- **Linux dosyaları:** Model yalnızca PE ile eğitildiği için Linux dosyaları modele girmiyor.
  - Karar biçim kurallarından geliyor: dosya içindeki fidye notu ve aile izleri.
  - Arayüz bu dosyaları şu an "Tanınmayan dosya türü" olarak gösteriyor; ELF olarak tanınması küçük bir iyileştirme olur.
- **Küçük örneklem:** 17 dosya istatistiksel olarak küçük. Sonuç "genelleme çöktü mü?" sorusuna hayır diyor ama kesin bir oran vermiyor.
