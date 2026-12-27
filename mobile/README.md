# RansomAware uygulaması

Flutter istemcisi: dosyayı veya klasörü analiz sunucusuna gönderir, sonucu gerekçesiyle gösterir
ve geçmişte saklar. Dosya cihazda açılmaz veya çalıştırılmaz.

| Yol | Sorumluluk |
|---|---|
| `lib/api/` | Sunucu istemcisi ve yanıt modelleri |
| `lib/screens/` | Ana ekran, klasör taraması, geçmiş, sohbet, karantina |
| `lib/widgets/` | Ortak görsel parçalar |
| `lib/file_scan.dart` | Tek dosya taramasının durumu |
| `lib/folder_scan.dart` | Klasörü listeleme ve sırayla tarama |
| `lib/quarantine.dart` | Riskli dosyayı açılamaz halde saklama (Windows) |
| `lib/history.dart`, `lib/settings.dart` | Cihazda saklanan geçmiş ve ayarlar |

```powershell
flutter pub get
flutter test
flutter run -d windows      # önce sunucu: ransomaware serve
```

Klasör taraması şimdilik yalnızca Windows'ta çalışır.
