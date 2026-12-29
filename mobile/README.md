# RansomAware uygulaması

Flutter istemcisi: dosyayı veya klasörü analiz sunucusuna gönderir, sonucu gerekçesiyle gösterir
ve hesabın geçmişine yazar. Dosya cihazda açılmaz veya çalıştırılmaz.

| Yol | Sorumluluk |
|---|---|
| `lib/api/` | Sunucu istemcisi ve yanıt modelleri |
| `lib/theme.dart` | Renkler, yazı boyutları ve ortak bileşen biçimleri |
| `lib/screens/` | Giriş, ana ekran, klasör taraması, geçmiş, sohbet, karantina |
| `lib/widgets/` | Ortak görsel parçalar |
| `lib/file_scan.dart` | Tek dosya taramasının durumu |
| `lib/folder_scan.dart` | Klasörü listeleme ve sırayla tarama |
| `lib/quarantine.dart` | Riskli dosyayı açılamaz halde saklama (Windows) |
| `lib/share.dart`, `lib/context_menu.dart` | Android paylaş menüsü ve Windows sağ tık menüsü |
| `lib/folder_summary.dart`, `lib/folder_comparison.dart` | Klasörün kararı, puanı ve önceki taramayla farkı |
| `lib/link_check.dart`, `lib/screens/link_screen.dart` | Link kontrolü: sanal makinenin durumu ve sonuç |
| `lib/folder_source.dart`, `FolderReader.kt` | Klasöre erişim: bilgisayarda dosya yolu, Android'de seçilen klasör izni |
| `lib/history.dart` | Sunucuda hesaba bağlı saklanan geçmiş |
| `lib/settings.dart` | Cihazda saklanan sunucu ayarları ve oturum |

```powershell
flutter pub get
flutter test
flutter run -d windows      # önce sunucu: ransomaware serve
```

Karantina ve Auto Watch şimdilik yalnızca Windows'ta çalışır.
