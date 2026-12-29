"""İndirilenler klasörünün arka planda izlenmesi; uygulamadaki "Auto Watch" anahtarı."""

from __future__ import annotations

import threading
from collections.abc import Callable
from pathlib import Path
from typing import Any

from fastapi import HTTPException

from ransomaware.accounts import AccountStore, HistoryKind, Session
from ransomaware.api.schemas import AnalysisOut, DownloadGuardOut
from ransomaware.domain import AnalysisResult
from ransomaware.log import get_logger
from ransomaware.notify import Notifier, default_notifier
from ransomaware.pipeline import AnalysisPipeline
from ransomaware.text import clean_text
from ransomaware.watch import DownloadWatcher, build_watcher, downloads_folder

log = get_logger(__name__)

_MAX_NAME = 200


class DownloadGuard:
    """Sunucu açıldığında kapalıdır; yalnızca kullanıcı açınca çalışır.

    İncelenen dosyalar, anahtarı açan kullanıcının indirme geçmişine yazılır. O oturum
    kapatılınca izleme de durur; böylece sonraki kullanıcının dosyaları ona yazılmaz.

    ``allowed=False`` (yerel ağa açık sunucu) iken kullanılamaz: ağdaki başka bir cihaz bu
    bilgisayarın klasörünü izletememeli ve inen dosyaların adını görememelidir.
    """

    def __init__(
        self,
        pipeline: Callable[[], AnalysisPipeline],
        accounts: AccountStore,
        *,
        allowed: bool,
        folder: Path | None = None,
        notifier: Notifier | None = None,
        interval_s: float = 2.0,
    ) -> None:
        self._pipeline = pipeline
        self._accounts = accounts
        self._allowed = allowed
        self._folder = folder or downloads_folder()
        self._notifier = notifier or default_notifier()
        self._interval = interval_s
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._owner: Session | None = None

    def status(self) -> DownloadGuardOut:
        # İş parçacığının kendisine bakılır; durmuşsa "açık" görünmez.
        return DownloadGuardOut(available=self._available, enabled=self._running)

    def switch(self, enabled: bool, session: Session) -> DownloadGuardOut:
        with self._lock:
            if enabled:
                self._start(session)
            else:
                self._halt()
        return self.status()

    def session_closed(self, session: Session) -> None:
        with self._lock:
            if self._owner is not None and self._owner.key == session.key:
                self._halt()

    def password_changed(self, session: Session) -> None:
        """Diğer oturumlar kapandı; izlemeyi onlardan biri açtıysa bu oturuma geçer."""
        with self._lock:
            if self._owner is not None and self._owner.user_id == session.user_id:
                self._owner = session

    def stop(self) -> None:
        with self._lock:
            self._halt()

    # ------------------------------------------------------------------ yardımcılar

    @property
    def _available(self) -> bool:
        return self._allowed and self._folder.is_dir()

    @property
    def _running(self) -> bool:
        return self._thread is not None and self._thread.is_alive()

    def _start(self, session: Session) -> None:
        if not self._available:
            raise HTTPException(409, "İndirilenler kontrolü bu sunucuda kullanılamıyor.")
        if self._running:
            return
        watcher = build_watcher(self._folder, self._pipeline(), self._notifier)
        watcher.prime()
        # Her çalışmanın kendi durdurma işareti olur; eski iş parçacığı yeniden canlanmaz.
        self._stop = threading.Event()
        self._owner = session
        self._thread = threading.Thread(
            target=self._run,
            args=(watcher, session.user_id, self._stop),
            name="indirme-izleme",
            daemon=True,
        )
        self._thread.start()
        log.info("İndirilenler klasörü izleniyor.")

    def _halt(self) -> None:
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=5)
        self._thread = self._owner = None

    def _run(self, watcher: DownloadWatcher, user_id: int, stop: threading.Event) -> None:
        while not stop.wait(self._interval):
            for path, result in watcher.poll():
                self._record(user_id, path, result)

    def _record(self, user_id: int, path: Path, result: AnalysisResult | None) -> None:
        shown = (
            AnalysisOut.from_result(result, detailed=False, extra_notes=[]).model_dump(mode="json")
            if result
            else None
        )
        record: dict[str, Any] = {"file_name": clean_text(path.name, _MAX_NAME), "result": shown}
        try:
            self._accounts.add_history(user_id, HistoryKind.DOWNLOAD, record)
        except Exception as exc:
            # Kayıt yazılamasa da (ör. silinmiş hesap) koruma ve bildirimler sürer.
            log.warning("İndirme geçmişi yazılamadı: %s", type(exc).__name__)
