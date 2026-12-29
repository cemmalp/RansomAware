"""Link kontrolü için ayrılmış VirtualBox makinesinin yönetimi."""

from __future__ import annotations

import os
import shutil
import subprocess
import threading
import time
from collections.abc import Callable
from pathlib import Path
from typing import Protocol
from urllib.error import HTTPError
from urllib.request import ProxyHandler, Request, build_opener

from pydantic import BaseModel, ValidationError

from ransomaware.config import Settings
from ransomaware.links.protocol import (
    HEADER,
    LinkError,
    LinkReport,
    LinkRequest,
    WorkerHealth,
    fingerprint,
)
from ransomaware.log import get_logger

log = get_logger(__name__)

_MAX_REPLY = 16 * 1024 * 1024
_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)

Runner = Callable[..., str]


class MachineError(RuntimeError):
    """Sanal makine açılamadı veya yanıt vermedi."""


class Machine(Protocol):
    outdated: bool

    def available(self) -> bool: ...
    def reset(self, cancelled: threading.Event) -> None: ...
    def stop(self) -> None: ...
    def inspect(self, url: str) -> LinkReport: ...


def find_vboxmanage() -> Path | None:
    folder = os.environ.get("VBOX_MSI_INSTALL_PATH")
    found = shutil.which("VBoxManage", path=folder) if folder else None
    found = found or shutil.which("VBoxManage")
    return Path(found) if found else None


class VirtualBoxMachine:
    def __init__(
        self,
        settings: Settings,
        *,
        run: Runner | None = None,
        boot_s: float = 180.0,
        pause_s: float = 1.0,
    ) -> None:
        self._name = settings.link_vm_name
        self._snapshot = settings.link_vm_snapshot
        self._base = f"http://127.0.0.1:{settings.link_vm_port}"
        self._model = settings.model_path
        self._run = run or _vboxmanage
        self._boot_s = boot_s
        self._pause = pause_s
        self._http = build_opener(ProxyHandler({}))
        self.outdated = False

    def available(self) -> bool:
        """VirtualBox kurulu, makine ve temiz kaydı hazır mı?"""
        try:
            listing = self._run("snapshot", self._name, "list", "--machinereadable")
        except MachineError:
            return False
        return f'="{self._snapshot}"' in listing

    def reset(self, cancelled: threading.Event) -> None:
        """Makineyi temiz kaydına döndürüp açar; işçi yanıt verene kadar bekler."""
        started = time.monotonic()
        self.stop()
        self._retry("snapshot", self._name, "restore", self._snapshot)
        self._retry("startvm", self._name, "--type", "headless")
        while not cancelled.is_set():
            if time.monotonic() - started > self._boot_s:
                raise MachineError("Sanal makine zamanında açılmadı.")
            try:
                health = WorkerHealth.model_validate_json(self._call("/health", timeout_s=3))
            except (OSError, ValidationError):
                cancelled.wait(self._pause)
                continue
            self.outdated = health.fingerprint != fingerprint(self._model)
            if self.outdated:
                log.warning("Sanal makinedeki inceleme kodu eski; makineyi yenileyin.")
            log.info("Sanal makine %.0f saniyede hazır.", time.monotonic() - started)
            return
        raise MachineError("Sanal makinenin açılması iptal edildi.")

    def stop(self) -> None:
        if self._running():
            self._run("controlvm", self._name, "poweroff")
            for _ in range(20):
                if not self._running():
                    return
                time.sleep(self._pause / 2)
            raise MachineError("Sanal makine kapanmadı.")

    def inspect(self, url: str) -> LinkReport:
        try:
            raw = self._call("/inspect", LinkRequest(url=url), timeout_s=240)
            return LinkReport.model_validate_json(raw)
        except HTTPError as exc:
            if exc.code == 422:
                raise LinkError(_detail(exc)) from exc
            raise MachineError(f"Sanal makine hata verdi ({exc.code}).") from exc
        except (OSError, ValidationError) as exc:
            raise MachineError("Sanal makineden geçerli yanıt alınamadı.") from exc

    # ------------------------------------------------------------------ yardımcılar

    def _running(self) -> bool:
        info = self._run("showvminfo", self._name, "--machinereadable")
        return not any(f'VMState="{state}"' in info for state in ("poweroff", "aborted", "saved"))

    def _retry(self, *args: str) -> None:
        """Kapanan makinenin kilidi birkaç saniye sonra açılır; o sırada komutlar reddedilir."""
        for attempt in range(10):
            try:
                self._run(*args)
                return
            except MachineError:
                if attempt == 9:
                    raise
                time.sleep(self._pause)

    def _call(self, path: str, body: BaseModel | None = None, *, timeout_s: float) -> bytes:
        request = Request(  # noqa: S310 - adres sabit: 127.0.0.1
            self._base + path,
            data=body.model_dump_json().encode() if body else None,
            headers={HEADER: "1", "Content-Type": "application/json"},
        )
        with self._http.open(request, timeout=timeout_s) as resp:
            data: bytes = resp.read(_MAX_REPLY + 1)
        if len(data) > _MAX_REPLY:
            raise OSError("yanıt çok büyük")
        return data


class _ErrorBody(BaseModel):
    detail: str


def _detail(exc: HTTPError) -> str:
    try:
        return _ErrorBody.model_validate_json(exc.read(4096)).detail
    except ValidationError:
        return "Bağlantı geçersiz."


def _vboxmanage(*args: str) -> str:
    exe = find_vboxmanage()
    if exe is None:
        raise MachineError("VirtualBox kurulu değil.")
    try:
        done = subprocess.run(  # noqa: S603 - komutlar sabit; bağlantı buraya hiç girmez
            [str(exe), *args],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=60,
            check=False,
            creationflags=_NO_WINDOW,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise MachineError("VirtualBox yanıt vermedi.") from exc
    if done.returncode != 0:
        raise MachineError(f"VirtualBox komutu başarısız: {args[0]}")
    return done.stdout
