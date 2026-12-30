"""Masaüstü bildirimleri.

Windows'ta bildirim, Windows PowerShell'in yerleşik bildirim arayüzüyle gösterilir; ek paket
gerekmez. Dosya adı saldırganın seçebileceği bir metindir: komutun içine yazılmaz, ortam
değişkeniyle veri olarak aktarılır ve XML'e kaçışlanarak eklenir.
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path
from typing import Protocol

from ransomaware.log import get_logger
from ransomaware.text import clean_text

log = get_logger(__name__)

_MAX_TITLE = 60
_MAX_TEXT = 220

# Yalnızca adıyla çağrılırsa Windows önce bulunulan klasöre bakar: İndirilenler'e inmiş sahte bir
# ``powershell.exe`` bildirim gösterilirken çalışırdı.
_POWERSHELL = str(
    Path(os.environ.get("SYSTEMROOT", r"C:\Windows"))
    / "System32"
    / "WindowsPowerShell"
    / "v1.0"
    / "powershell.exe"
)

# Değişken içermeyen sabit betik; başlık ve metin yalnızca $env üzerinden okunur.
TOAST_SCRIPT = r"""
$ErrorActionPreference = 'Stop'
[void][Windows.UI.Notifications.ToastNotificationManager, Windows.UI.Notifications, ContentType = WindowsRuntime]
[void][Windows.Data.Xml.Dom.XmlDocument, Windows.Data.Xml.Dom.XmlDocument, ContentType = WindowsRuntime]
$t = [Security.SecurityElement]::Escape($env:RANSOMAWARE_TOAST_TITLE)
$m = [Security.SecurityElement]::Escape($env:RANSOMAWARE_TOAST_TEXT)
$doc = New-Object Windows.Data.Xml.Dom.XmlDocument
$body = "<text>$t</text><text>$m</text>"
$doc.LoadXml("<toast><visual><binding template='ToastGeneric'>$body</binding></visual></toast>")
$app = '{1AC14E77-02E7-4E5D-B744-2EB1AE5198B7}\WindowsPowerShell\v1.0\powershell.exe'
[Windows.UI.Notifications.ToastNotificationManager]::CreateToastNotifier($app).Show(
    [Windows.UI.Notifications.ToastNotification]::new($doc))
"""


class Notifier(Protocol):
    def show(self, title: str, text: str) -> None: ...


class WindowsToastNotifier:
    def show(self, title: str, text: str) -> None:
        env = {
            **os.environ,
            "RANSOMAWARE_TOAST_TITLE": clean_text(title, _MAX_TITLE),
            "RANSOMAWARE_TOAST_TEXT": clean_text(text, _MAX_TEXT),
        }
        try:
            done = subprocess.run(  # noqa: S603 - sabit komut, kullanıcı verisi yalnızca ortamda
                [_POWERSHELL, "-NoProfile", "-NonInteractive", "-Command", TOAST_SCRIPT],
                env=env,
                capture_output=True,
                timeout=20,
                check=False,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
        except (OSError, subprocess.TimeoutExpired) as exc:
            log.warning("Bildirim gösterilemedi: %s", type(exc).__name__)
            return
        if done.returncode != 0:
            log.warning("Bildirim gösterilemedi (çıkış kodu %d).", done.returncode)


class NullNotifier:
    """Bildirim desteklenmeyen ortamlar için; sonuç yine konsola yazılır."""

    def show(self, title: str, text: str) -> None:
        return None


def default_notifier() -> Notifier:
    return WindowsToastNotifier() if sys.platform == "win32" else NullNotifier()
