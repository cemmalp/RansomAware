"""Bağlantı kontrolü: dosya sanal makinede incelenir, karar burada verilir."""

from __future__ import annotations

import ipaddress
from urllib.parse import urlsplit

from fastapi import HTTPException

from ransomaware.api.analysis import AnalysisService
from ransomaware.api.schemas import LinkIn, LinkOut, LinkStatusOut
from ransomaware.links.checker import LinkChecker
from ransomaware.links.fetch import is_public
from ransomaware.links.machine import MachineError
from ransomaware.links.protocol import LinkError, LinkReport, normalize_url
from ransomaware.text import clean_text

_MAX_HOST = 100


class LinkService:
    def __init__(self, checker: LinkChecker, analysis: AnalysisService) -> None:
        self._checker = checker
        self._analysis = analysis

    def status(self) -> LinkStatusOut:
        return LinkStatusOut(available=self._checker.available(), state=self._checker.state)

    def prepare(self) -> LinkStatusOut:
        self._require_machine()
        self._checker.prepare()
        return self.status()

    def check(self, body: LinkIn) -> LinkOut:
        try:
            url = normalize_url(body.url)  # hatalı bağlantı için makineyi harcama
            _require_internet(url)
            self._require_machine()
            report = self._checker.inspect(url)
        except LinkError as exc:
            raise HTTPException(422, str(exc)) from exc
        except MachineError as exc:
            raise HTTPException(503, str(exc)) from exc
        warnings = link_warnings(report)
        if self._checker.outdated:
            warnings.append("Sanal makinedeki inceleme kodu güncel değil; sonuç farklı olabilir.")
        return LinkOut(
            host=clean_text(report.host, _MAX_HOST),
            final_host=clean_text(report.final_host, _MAX_HOST),
            warnings=warnings,
            analysis=self._analysis.analyze_evidence(report.evidence, body.mode)
            if report.evidence
            else None,
        )

    def _require_machine(self) -> None:
        if not self._checker.available():
            raise HTTPException(409, "Link kontrolü için gereken sanal makine kurulu değil.")


def link_warnings(report: LinkReport) -> list[str]:
    """Bağlantının kendisi hakkında, dosyadan bağımsız uyarılar."""
    final = clean_text(report.final_host, _MAX_HOST)
    warnings = []
    if _site(report.host) != _site(report.final_host):
        warnings.append(f"Bağlantı başka bir siteye yönlendiriyor: {final}")
    if not report.encrypted:
        warnings.append("Bağlantı şifresiz (http); içerik yolda değiştirilebilir.")
    if _is_ip(report.final_host):
        warnings.append("Site adı yerine IP adresi kullanılıyor.")
    if "xn--" in report.final_host:
        warnings.append(
            "Site adında özel harfler var; tanıdığınız bir siteyi taklit ediyor olabilir."
        )
    return warnings


def _require_internet(url: str) -> None:
    """Asıl engel sanal makinededir; bu, açıkça yazılmış yerel adreslere beklemeden yanıt verir."""
    host = urlsplit(url).hostname or ""
    if host == "localhost" or (_is_ip(host) and not is_public(host)):
        raise LinkError("Bağlantı internetteki bir siteye değil, yerel ağa gidiyor.")


def _site(host: str) -> str:
    return host.lower().removeprefix("www.")


def _is_ip(host: str) -> bool:
    try:
        ipaddress.ip_address(host)
    except ValueError:
        return False
    return True
