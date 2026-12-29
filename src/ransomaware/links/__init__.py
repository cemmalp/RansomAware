"""Bağlantı kontrolü: dosya kullanıcının bilgisayarına inmeden sanal makinede incelenir.

* ``worker`` ve ``fetch`` sanal makinede çalışır: dosyayı indirir, çalıştırmadan inceler ve
  yalnızca kanıtı (JSON) döndürür.
* ``machine`` ve ``checker`` bilgisayarda çalışır: her bağlantıdan sonra makineyi temiz kaydına
  döndürür. Karar, gelen kanıtla burada verilir.
"""
