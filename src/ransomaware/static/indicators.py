"""Fidye yazılımı davranışlarıyla ilişkili statik göstergeler.

Kategoriler, kamuya açık zararlı yazılım analiz raporlarında (Akira, LockBit 3.0 vb.)
sıkça tanımlanan teknikleri temsil eder. Tek bir göstergenin varlığı zararlılık
kanıtı değildir; kararlar birden çok kanıtın birlikte değerlendirilmesiyle verilir.
"""

from __future__ import annotations

from dataclasses import dataclass

from ransomaware.domain import Severity


@dataclass(frozen=True, slots=True)
class IndicatorCategory:
    key: str
    description: str
    severity: Severity
    apis: frozenset[str] = frozenset()
    strings: frozenset[str] = frozenset()  # küçük harfli alt dizgiler


def _f(*items: str) -> frozenset[str]:
    return frozenset(items)


CATEGORIES: tuple[IndicatorCategory, ...] = (
    IndicatorCategory(
        key="crypto_api",
        description="Şifreleme API'leri (anahtar üretimi / veri şifreleme)",
        severity=Severity.MEDIUM,
        apis=_f(
            "CryptAcquireContextA",
            "CryptAcquireContextW",
            "CryptGenKey",
            "CryptEncrypt",
            "CryptImportKey",
            "CryptExportKey",
            "CryptGenRandom",
            "BCryptOpenAlgorithmProvider",
            "BCryptGenerateSymmetricKey",
            "BCryptEncrypt",
            "BCryptImportKeyPair",
            "BCryptGenRandom",
        ),
    ),
    IndicatorCategory(
        key="file_enumeration",
        description="Sürücü ve dosya sistemi taraması",
        severity=Severity.LOW,
        apis=_f(
            "FindFirstFileW",
            "FindFirstFileExW",
            "FindNextFileW",
            "GetLogicalDrives",
            "GetLogicalDriveStringsW",
            "GetDriveTypeW",
        ),
    ),
    IndicatorCategory(
        key="network_share_enumeration",
        description="Ağ paylaşımlarının taranması",
        severity=Severity.MEDIUM,
        apis=_f("NetShareEnum", "WNetOpenEnumW", "WNetEnumResourceW", "WNetAddConnection2W"),
    ),
    IndicatorCategory(
        key="restart_manager",
        description="Restart Manager ile kilitli dosyaların serbest bırakılması",
        severity=Severity.MEDIUM,
        apis=_f("RmStartSession", "RmRegisterResources", "RmGetList", "RmShutdown"),
    ),
    IndicatorCategory(
        key="io_completion",
        description="Çok iş parçacıklı hızlı dosya işleme (IOCP)",
        severity=Severity.LOW,
        apis=_f(
            "CreateIoCompletionPort", "GetQueuedCompletionStatus", "PostQueuedCompletionStatus"
        ),
    ),
    IndicatorCategory(
        key="service_process_control",
        description="Servis/süreç durdurma",
        severity=Severity.LOW,
        apis=_f("OpenSCManagerW", "ControlService", "EnumServicesStatusExW", "TerminateProcess"),
        strings=_f("taskkill", "net stop"),
    ),
    IndicatorCategory(
        key="recovery_inhibition",
        description="Gölge kopya / yedek / kurtarma ayarlarının silinmesi",
        severity=Severity.HIGH,
        strings=_f(
            "vssadmin",
            "delete shadows",
            "shadowcopy delete",
            "win32_shadowcopy",
            "wbadmin delete",
            "bcdedit",
            "recoveryenabled",
            "bootstatuspolicy",
        ),
    ),
    IndicatorCategory(
        key="ransom_note",
        description="Fidye notu / ödeme talebine özgü ifadeler",
        severity=Severity.HIGH,
        strings=_f(
            "your files have been encrypted",
            "files are encrypted",
            "decryptor",
            "decryption key",
            "bitcoin",
            "monero",
            ".onion",
            "tor browser",
            "ransom",
            "readme.txt",
            "restore your files",
        ),
    ),
    IndicatorCategory(
        key="family_marker",
        description="Bilinen fidye yazılımı ailelerine ait işaretler",
        severity=Severity.HIGH,
        strings=_f("akira_readme", ".akira", "akiral2", "lockbit", ".lockbit", "restore-my-files"),
    ),
    IndicatorCategory(
        key="anti_analysis",
        description="Hata ayıklayıcı / analiz ortamı tespiti",
        severity=Severity.LOW,
        apis=_f("IsDebuggerPresent", "CheckRemoteDebuggerPresent", "NtQueryInformationProcess"),
    ),
)

CATEGORY_KEYS: tuple[str, ...] = tuple(c.key for c in CATEGORIES)
CATEGORY_BY_KEY: dict[str, IndicatorCategory] = {c.key: c for c in CATEGORIES}

# Bölüm entropisi bu değerin üzerindeyse paketleme/şifreli içerik şüphesi doğar.
PACKED_SECTION_ENTROPY = 7.2
