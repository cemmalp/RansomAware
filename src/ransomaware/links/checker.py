"""Sanal makineyi hazır tutar; her bağlantı temiz bir makinede incelenir."""

from __future__ import annotations

import threading
from enum import StrEnum

from ransomaware.links.machine import Machine, MachineError
from ransomaware.links.protocol import LinkReport
from ransomaware.log import get_logger

log = get_logger(__name__)


class MachineState(StrEnum):
    OFF = "off"
    STARTING = "starting"
    READY = "ready"
    BUSY = "busy"


class LinkChecker:
    """Aynı anda tek bağlantı incelenir. Bağlantıdan sonra makine arka planda sıfırlanır.

    Makine bellek harcadığı için sunucuyla birlikte açılmaz; ``prepare`` ile açılır ve bir
    süre kullanılmazsa kapanır.
    """

    def __init__(self, machine: Machine, *, idle_s: float = 600.0, wait_s: float = 240.0) -> None:
        self._machine = machine
        self._idle_s = idle_s
        self._wait_s = wait_s
        self._cond = threading.Condition()
        self._machine_lock = threading.Lock()  # VirtualBox komutları iç içe geçmesin
        self._closed = threading.Event()
        self._state = MachineState.OFF
        self._timer: threading.Timer | None = None

    @property
    def state(self) -> MachineState:
        return self._state

    @property
    def outdated(self) -> bool:
        return self._machine.outdated

    def available(self) -> bool:
        return self._state is not MachineState.OFF or self._machine.available()

    def prepare(self) -> None:
        with self._cond:
            self._ensure_started()

    def inspect(self, url: str) -> LinkReport:
        with self._cond:
            self._ensure_started()
            done = self._cond.wait_for(
                lambda: self._state in (MachineState.READY, MachineState.OFF), self._wait_s
            )
            if not done:
                raise MachineError("Sanal makine meşgul. Biraz sonra yeniden deneyin.")
            if self._state is MachineState.OFF:
                raise MachineError("Sanal makine açılamadı.")
            self._state = MachineState.BUSY
            self._cancel_timer()
        try:
            return self._machine.inspect(url)
        finally:
            # Sonuç ne olursa olsun makineye artık güvenilmez.
            with self._cond:
                self._boot()

    def close(self) -> None:
        """Sunucu kapanırken makineyi de kapatır."""
        self._closed.set()
        with self._cond:
            used = self._state is not MachineState.OFF
            self._state = MachineState.OFF
            self._cancel_timer()
            self._cond.notify_all()
        if used:
            self._power_off()

    # ------------------------------------------------------------------ yardımcılar

    def _ensure_started(self) -> None:
        if self._state is MachineState.OFF:
            self._boot()
        elif self._state is MachineState.READY:
            self._arm_timer()

    def _boot(self) -> None:
        if self._closed.is_set():
            return
        self._state = MachineState.STARTING
        threading.Thread(target=self._reset, name="link-makinesi", daemon=True).start()

    def _reset(self) -> None:
        ready = False
        try:
            with self._machine_lock:
                self._machine.reset(self._closed)
            ready = True
        except MachineError as exc:
            log.warning("Link makinesi hazırlanamadı: %s", exc)
        with self._cond:
            if self._closed.is_set():
                return
            self._state = MachineState.READY if ready else MachineState.OFF
            if ready:
                self._arm_timer()
            self._cond.notify_all()
        if not ready:
            self._power_off()

    def _arm_timer(self) -> None:
        self._cancel_timer()
        self._timer = threading.Timer(self._idle_s, self._idle)
        self._timer.daemon = True
        self._timer.start()

    def _cancel_timer(self) -> None:
        if self._timer is not None:
            self._timer.cancel()
            self._timer = None

    def _idle(self) -> None:
        with self._cond:
            if self._state is not MachineState.READY:
                return
            self._state = MachineState.OFF
        log.info("Link makinesi kullanılmadığı için kapatılıyor.")
        self._power_off()

    def _power_off(self) -> None:
        try:
            with self._machine_lock:
                # Bu arada yeniden açılması istendiyse kapatma; sıradaki sıfırlama halleder.
                if self._state is MachineState.OFF:
                    self._machine.stop()
        except MachineError as exc:
            log.warning("Link makinesi kapatılamadı: %s", exc)
