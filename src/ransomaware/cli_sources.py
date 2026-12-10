"""``ransomaware sources ...`` komutları: MalwareBazaar, Triage ve VirusTotal."""

from __future__ import annotations

import json
import time
from collections.abc import Callable
from enum import StrEnum
from pathlib import Path
from typing import TYPE_CHECKING, Annotated, Any

import typer

from ransomaware.config import Settings, get_settings
from ransomaware.domain import DynamicReport

if TYPE_CHECKING:
    from ransomaware.ml.dataset import LabelRow

sources_app = typer.Typer(
    help="Dış veri kaynakları: MalwareBazaar etiketleri, Triage/VirusTotal raporları."
)

_LABELS = Path("data/labels.csv")


def _key(value: object, env_name: str) -> str:
    secret = getattr(value, "get_secret_value", None)
    key = secret() if callable(secret) else ""
    if not key:
        typer.secho(f"{env_name} tanımlı değil (.env dosyasına ekleyin).", fg=typer.colors.RED)
        raise typer.Exit(2)
    return str(key)


def _s() -> Settings:
    return get_settings()


@sources_app.command("mb-import")
def mb_import(
    family: Annotated[str, typer.Option(help="labels.csv'ye yazılacak aile adı, ör. akira")],
    signature: Annotated[str | None, typer.Option(help="MalwareBazaar imzası, ör. Akira")] = None,
    tag: Annotated[str | None, typer.Option(help="İmza yerine etiketle ara")] = None,
    limit: Annotated[int, typer.Option(min=1, max=1000)] = 1000,
    labels: Annotated[Path, typer.Option()] = _LABELS,
) -> None:
    """MalwareBazaar'dan bir ailenin hash ve ilk görülme tarihlerini labels.csv'ye ekler."""
    from ransomaware.ml.dataset import append_labels
    from ransomaware.sources import MalwareBazaarClient, SourceAPIError, to_label_rows

    if bool(signature) == bool(tag):
        typer.secho("--signature veya --tag seçeneklerinden tam olarak biri verilmeli.", err=True)
        raise typer.Exit(2)
    s = _s()
    client = MalwareBazaarClient(
        _key(s.malwarebazaar_auth_key, "MALWAREBAZAAR_AUTH_KEY"), timeout_s=s.download_timeout_s
    )
    try:
        samples = (
            client.by_signature(signature, limit) if signature else client.by_tag(tag or "", limit)
        )
    except SourceAPIError as exc:
        typer.secho(f"MalwareBazaar isteği başarısız: {exc}", fg=typer.colors.RED, err=True)
        raise typer.Exit(1) from exc
    rows = to_label_rows(samples, family=family)
    added = append_labels(labels, rows)
    typer.echo(
        f"MalwareBazaar: {len(samples)} kayıt, {len(rows)} PE, {added} yeni etiket → {labels}"
    )


class ReportSource(StrEnum):
    triage = "triage"
    virustotal = "virustotal"


RawFetch = Callable[[str], dict[str, Any] | None]
Parse = Callable[[dict[str, Any], str], DynamicReport]


def _parser(source: ReportSource, families: list[str]) -> Parse:
    """Ham rapor → ``DynamicReport``; sandbox aile kararları ve bilinen aile adları ayıklanır."""
    from ransomaware.sources import parse_triage, parse_virustotal

    def parse(raw: dict[str, Any], sha: str) -> DynamicReport:
        tag = f"{source.value}:{sha[:12]}"
        if source is ReportSource.triage:
            return parse_triage(
                raw["overview"], raw["tasks"], sha256=sha, source=tag, family_names=families
            )
        return parse_virustotal(raw, sha256=sha, source=tag, family_names=families)

    return parse


def _fetcher(source: ReportSource, s: Settings) -> RawFetch:
    from ransomaware.sources import TriageClient, VirusTotalClient

    if source is ReportSource.triage:
        triage = TriageClient(
            _key(s.triage_api_key, "TRIAGE_API_KEY"),
            base_url=s.triage_base_url,
            timeout_s=s.download_timeout_s,
        )

        def fetch_triage(sha: str) -> dict[str, Any] | None:
            result = triage.fetch(sha)
            return None if result is None else {"overview": result[0], "tasks": result[1]}

        return fetch_triage

    vt = VirusTotalClient(
        _key(s.virustotal_api_key, "VIRUSTOTAL_API_KEY"), timeout_s=s.download_timeout_s
    )
    return vt.behaviour_summary


def _malware_families(rows: list[LabelRow]) -> list[str]:
    return sorted({r.family for r in rows if r.label == 1 and r.family})


@sources_app.command("reparse")
def reparse(
    source: Annotated[ReportSource, typer.Option(help="Ham rapor kaynağı")] = ReportSource.triage,
    labels: Annotated[Path, typer.Option()] = _LABELS,
) -> None:
    """Diskteki ham raporlardan normalize raporları yeniden üretir (ağ/kota kullanmaz).

    Dönüştürücü değiştiğinde (ör. yeni sızıntı filtresi) çalıştırılır.
    """
    from ransomaware.ml.dataset import read_labels

    s = _s()
    parse = _parser(source, _malware_families(read_labels(labels)))
    raw_dir = s.raw_reports_dir / source.value
    s.reports_dir.mkdir(parents=True, exist_ok=True)
    done = 0
    for raw_path in sorted(raw_dir.glob("*.json")):
        sha = raw_path.stem
        raw = json.loads(raw_path.read_text(encoding="utf-8"))
        (s.reports_dir / f"{sha}.json").write_text(
            parse(raw, sha).model_dump_json(indent=2), encoding="utf-8"
        )
        done += 1
    typer.echo(f"{source.value}: {done} rapor yeniden üretildi → {s.reports_dir}")


@sources_app.command("fetch-reports")
def fetch_reports(
    source: Annotated[ReportSource, typer.Option(help="Rapor kaynağı")] = ReportSource.triage,
    family: Annotated[str | None, typer.Option(help="Yalnızca bu aile")] = None,
    label: Annotated[int | None, typer.Option(min=0, max=1, help="Yalnızca bu etiket")] = None,
    limit: Annotated[int | None, typer.Option(min=1)] = None,
    delay: Annotated[
        float | None,
        typer.Option(min=0.0, help="İstekler arası bekleme (sn); VirusTotal varsayılanı 15.5"),
    ] = None,
    overwrite: bool = False,
    labels: Annotated[Path, typer.Option()] = _LABELS,
) -> None:
    """labels.csv'deki hash'ler için MEVCUT sandbox raporlarını çeker (dosya yüklemez).

    Aile kararları (sandbox'ın aile adı, skor, aile YARA imzaları) sızıntı önlemi için atılır.
    """
    from ransomaware.ml.dataset import read_labels
    from ransomaware.sources import SourceAPIError
    from ransomaware.sources.virustotal import PUBLIC_API_DELAY_S

    s = _s()
    all_rows = read_labels(labels)
    fetch = _fetcher(source, s)
    parse = _parser(source, _malware_families(all_rows))
    if delay is None:
        delay = PUBLIC_API_DELAY_S if source is ReportSource.virustotal else 1.0

    rows = [
        r
        for r in all_rows
        if (family is None or r.family == family.lower()) and (label is None or r.label == label)
    ]
    s.reports_dir.mkdir(parents=True, exist_ok=True)
    raw_dir = s.raw_reports_dir / source.value
    raw_dir.mkdir(parents=True, exist_ok=True)

    # Raporu olmayan hash'ler kaydedilir; kotayı korumak için tekrar sorgulanmaz.
    missing_file = raw_dir / "_missing.txt"
    known_missing = (
        set(missing_file.read_text(encoding="utf-8").split()) if missing_file.is_file() else set()
    )

    found = missing = failed = 0
    todo = [
        r
        for r in rows
        if overwrite
        or not ((s.reports_dir / f"{r.sha256}.json").exists() or r.sha256 in known_missing)
    ]
    skipped = len(rows) - len(todo)
    for i, row in enumerate(todo[:limit]):
        if i:
            time.sleep(delay)
        try:
            raw = fetch(row.sha256)
        except SourceAPIError as exc:
            if str(exc).startswith("HTTP 429"):
                typer.secho(
                    "Kota doldu (HTTP 429); kalan hash'ler sonraki çalıştırmada çekilir.",
                    fg=typer.colors.YELLOW,
                )
                break
            failed += 1
            typer.secho(f"  hata {row.sha256[:12]}…: {exc}", fg=typer.colors.YELLOW)
            continue
        if raw is None:
            missing += 1
            with missing_file.open("a", encoding="utf-8") as fh:
                fh.write(row.sha256 + "\n")
            continue
        (raw_dir / f"{row.sha256}.json").write_text(json.dumps(raw), encoding="utf-8")
        report = parse(raw, row.sha256)
        (s.reports_dir / f"{row.sha256}.json").write_text(
            report.model_dump_json(indent=2), encoding="utf-8"
        )
        found += 1

    typer.echo(
        f"{source.value}: rapor bulundu={found} yok={missing} hata={failed} "
        f"atlandı={skipped} (zaten var / daha önce bulunamadı)"
    )


_VERIFICATION = Path("data/label_verification.csv")


@sources_app.command("verify-labels")
def verify_labels(
    family: Annotated[str | None, typer.Option(help="Yalnızca bu aile")] = None,
    min_agree: Annotated[int, typer.Option(min=1, help="Doğrulama için gereken firma sayısı")] = 2,
    apply: Annotated[
        bool, typer.Option("--apply", help="Çelişkili satırları labels.csv'den çıkar")
    ] = False,
    drop_unverified: Annotated[
        bool, typer.Option(help="--apply ile birlikte doğrulanamayanları da çıkar")
    ] = False,
    delay: Annotated[float, typer.Option(min=0.0)] = 0.5,
    labels: Annotated[Path, typer.Option()] = _LABELS,
    out: Annotated[Path, typer.Option()] = _VERIFICATION,
) -> None:
    """Zararlı etiketlerini bağımsız firmaların aile adlarıyla karşılaştırır (MalwareBazaar).

    Firma aile adları yalnızca etiket kalitesi içindir; özellik veya ajan kanıtı olarak kullanılmaz.
    """
    import csv
    from collections import Counter

    from ransomaware.ml.dataset import read_labels, write_labels
    from ransomaware.sources import MalwareBazaarClient, SourceAPIError
    from ransomaware.sources.vendor_labels import LabelCheck, LabelStatus, check_label

    s = _s()
    client = MalwareBazaarClient(
        _key(s.malwarebazaar_auth_key, "MALWAREBAZAAR_AUTH_KEY"), timeout_s=s.download_timeout_s
    )
    cache = s.raw_reports_dir / "malwarebazaar"
    cache.mkdir(parents=True, exist_ok=True)

    all_rows = read_labels(labels)
    todo = [r for r in all_rows if r.label == 1 and (family is None or r.family == family.lower())]
    checks: list[LabelCheck] = []
    failed = 0
    for i, row in enumerate(todo):
        cached = cache / f"{row.sha256}.json"
        if cached.is_file():
            vendor_intel = json.loads(cached.read_text(encoding="utf-8"))
        else:
            if i:
                time.sleep(delay)
            try:
                info = client.info(row.sha256)
            except SourceAPIError as exc:
                failed += 1
                typer.secho(f"  hata {row.sha256[:12]}…: {exc}", fg=typer.colors.YELLOW)
                continue
            vendor_intel = info.vendor_intel if info else {}
            cached.write_text(json.dumps(vendor_intel), encoding="utf-8")
        checks.append(check_label(row.sha256, row.family, vendor_intel, min_agree=min_agree))

    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.writer(fh)
        writer.writerow(["sha256", "family", "status", "agree", "disagree"])
        for c in checks:
            writer.writerow(
                [
                    c.sha256,
                    c.family,
                    c.status.value,
                    ";".join(c.agree),
                    ";".join(f"{v}={n}" for v, n in c.disagree.items()),
                ]
            )

    counts = Counter((c.family, c.status.value) for c in checks)
    for fam in sorted({c.family for c in checks}):
        parts = ", ".join(f"{st.value}={counts[(fam, st.value)]}" for st in LabelStatus)
        typer.echo(f"{fam}: {parts}")
    typer.echo(f"Rapor → {out}" + (f"  (hata={failed})" if failed else ""))

    if apply:
        drop_status = {LabelStatus.conflict} | (
            {LabelStatus.unverified} if drop_unverified else set()
        )
        drop = {c.sha256 for c in checks if c.status in drop_status}
        write_labels(labels, [r for r in all_rows if r.sha256 not in drop])
        typer.echo(f"{len(drop)} satır labels.csv'den çıkarıldı.")


@sources_app.command("mb-download")
def mb_download(
    isolated: Annotated[
        bool,
        typer.Option(
            "--i-am-in-an-isolated-vm",
            help="Bu komutun yalnızca izole analiz VM'inde çalıştırıldığını onaylar.",
        ),
    ] = False,
    family: Annotated[str | None, typer.Option()] = None,
    limit: Annotated[int, typer.Option(min=1)] = 50,
    labels: Annotated[Path, typer.Option()] = _LABELS,
) -> None:
    """Zararlı örnekleri ŞİFRELİ ZIP olarak indirir (parola: infected). Zip açılmaz."""
    from ransomaware.ml.dataset import read_labels
    from ransomaware.sources import MalwareBazaarClient, SourceAPIError

    if not isolated:
        typer.secho(
            "Canlı zararlı yazılım indirilecek. Yalnızca izole VM'de, "
            "--i-am-in-an-isolated-vm ile çalıştırın.",
            fg=typer.colors.RED,
            err=True,
        )
        raise typer.Exit(2)

    s = _s()
    client = MalwareBazaarClient(
        _key(s.malwarebazaar_auth_key, "MALWAREBAZAAR_AUTH_KEY"), timeout_s=s.download_timeout_s
    )
    todo = [
        r
        for r in read_labels(labels)
        if r.label == 1 and (family is None or r.family == family.lower())
    ]
    done = 0
    for row in todo:
        if done >= limit:
            break
        if any(s.samples_dir.glob(f"{row.sha256}*")):
            continue
        try:
            client.download_zip(row.sha256, s.samples_dir)
            done += 1
        except SourceAPIError as exc:
            typer.secho(f"  {row.sha256[:12]}…: {exc}", fg=typer.colors.YELLOW)
    typer.echo(
        f"{done} şifreli zip indirildi → {s.samples_dir}. Açmak için (VM içinde): "
        "7z x <dosya>.zip -pinfected"
    )
