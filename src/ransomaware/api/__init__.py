"""Mobil uygulamanın kullandığı HTTP API.

Uç noktalar:
* ``GET  /v1/health``             : sunucu ve model durumu
* ``POST /v1/analyze``            : dosya yükle (multipart ``file``) ve analiz et
* ``POST /v1/chat``               : taranmış bir dosya hakkında sohbet asistanına soru sor
* ``GET/POST /v1/downloads``      : İndirilenler klasörünün izlenmesi (Auto Watch)
* ``GET/POST /v1/links``          : bağlantıdaki dosyayı sanal makinede incele
* ``POST /v1/links/prepare``      : sanal makineyi önceden aç
* ``POST /v1/register``, ``/v1/login``, ``/v1/logout``, ``/v1/password`` : hesap ve oturum
* ``GET/POST/DELETE /v1/history`` : giriş yapan kullanıcının kendi geçmişi

Güvenlik ilkeleri:
* Yüklenen dosya **çalıştırılmaz**; karantinaya uzantısız ve salt okunur yazılır, analiz
  bitince silinir. Böylece klasör taramasında kişisel dosyalar sunucuda birikmez.
* Bağlantıdaki dosyayı sunucu indirmez; yerel ağa ulaşamayan sanal makine indirir (SSRF'e karşı).
* Yanıtta sunucu üzerindeki dosya yolları ve dosyadan çıkarılan ham dizgiler yer almaz.
* ``health``, ``login`` ve ``register`` dışındaki her istek oturum ister; geçmiş sorguları her zaman
  oturumdaki kullanıcıyla sınırlıdır.
* Parolası depoda yazılı örnek hesaplar yalnızca yerel sunucuda çalışır.
* ``RANSOMAWARE_API_KEY`` ayarlıysa her istekte ``X-API-Key`` başlığı gerekir.
* Tarayıcıdan gelen istekler (``Origin`` başlığı taşıyanlar) reddedilir: ziyaret edilen bir
  web sitesi kullanıcının tarayıcısı üzerinden yerel sunucuya dosya gönderip ücretli
  ayrıntılı taramayı başlatamaz. Uygulama tarayıcı olmadığı için bu başlığı göndermez.
* Yalnızca yerel dinlenirken ``Host`` başlığı da denetlenir (DNS rebinding'e karşı).
* Otomatik API belge sayfaları (``/docs``, ``/openapi.json``) kapalıdır.
* Sohbet için yalnızca son taranan dosyaların **kanıtı** (JSON) saklanır, dosyanın kendisi
  değil. Asistanın aracı yoktur; kararı değiştiremez, yalnızca açıklar. Konuşma ve soru
  uzunluğu sınırlıdır (ücretli API).
"""

from ransomaware.api.app import create_app

__all__ = ["create_app"]
