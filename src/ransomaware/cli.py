"""Komut satırı arayüzü.

ransomaware analyze <yol|url> [--mode dual|single|model] [--json]
ransomaware build-dataset --samples-dir <dizin>
ransomaware train [--split group|temporal]
ransomaware evaluate
ransomaware experiment --modes model,single,dual [--limit N]
ransomaware watch [--folder <dizin>]
ransomaware canary place | watch | status | remove
"""

from __future__ import annotations

import time
from pathlib import Path
from typing import Annotated

import typer
from dotenv import load_dotenv

from ransomaware.config import get_settings
from ransomaware.details import model_reasons
from ransomaware.domain import AnalysisMode, AnalysisResult, RiskLevel
from ransomaware.ingest import SourceError
from ransomaware.log import configure_logging

app = typer.Typer(
    name="ransomaware",
    help="RansomAware: fidye yazılımlarını çalıştırmadan önce analiz eder.",
    no_args_is_help=True,
)

_RISK_COLORS = {
    RiskLevel.SAFE: typer.colors.GREEN,
    RiskLevel.SUSPICIOUS: typer.colors.YELLOW,
    RiskLevel.HIGH_RISK: typer.colors.RED,
    RiskLevel.UNCERTAIN: typer.colors.MAGENTA,
}


def _register_subcommands() -> None:
    from ransomaware.cli_canary import canary_app
    from ransomaware.cli_ml import ml_app
    from ransomaware.cli_sources import sources_app

    app.add_typer(ml_app)  # adsız: komutlar üst düzeyde kalır (ransomaware train ...)
    app.add_typer(sources_app, name="sources")
    app.add_typer(canary_app, name="canary")


_register_subcommands()


@app.callback()
def _main(verbose: Annotated[bool, typer.Option("--verbose", "-v")] = False) -> None:
    load_dotenv()
    configure_logging("DEBUG" if verbose else "INFO")


# --------------------------------------------------------------------------- analyze


@app.command()
def analyze(
    target: Annotated[str, typer.Argument(help="Dosya yolu veya http(s) bağlantısı")],
    mode: Annotated[AnalysisMode, typer.Option(help="Analiz modu")] = AnalysisMode.DUAL_AGENT,
    as_json: Annotated[bool, typer.Option("--json", help="Sonucu JSON olarak yaz")] = False,
) -> None:
    """Bir dosyayı çalıştırmadan analiz eder ve risk değerlendirmesini gösterir."""
    from ransomaware.pipeline import AnalysisPipeline

    pipeline = AnalysisPipeline.from_settings(
        get_settings(), with_agents=mode is not AnalysisMode.MODEL_ONLY
    )
    try:
        result = pipeline.analyze(target, mode)
    except SourceError as exc:
        typer.secho(f"Girdi hatası: {exc}", fg=typer.colors.RED, err=True)
        raise typer.Exit(2) from exc

    if as_json:
        typer.echo(result.model_dump_json(indent=2))
    else:
        _print_result(result)


def _print_result(r: AnalysisResult) -> None:
    e = r.evidence
    typer.echo(f"Dosya   : {e.sample.display_name}")
    typer.echo(f"SHA-256 : {e.sample.sha256}")
    typer.secho(f"Sonuç   : {r.risk_level.label_tr}", fg=_RISK_COLORS[r.risk_level], bold=True)
    if e.prediction:
        typer.echo(f"Model   : %{e.prediction.probability * 100:.0f} ({e.prediction.model_name})")
        for label, value in model_reasons(e.prediction)[1:]:
            typer.echo(f"          {label.removeprefix('• ')}: {value}")
    typer.echo(f"Mod     : {r.mode.value}  tur={r.rounds}  süre={r.duration_s}s\n")
    typer.echo(r.explanation + "\n")
    if e.findings:
        typer.echo("Bulgular:")
        for f in e.findings:
            typer.echo(f"  [{f.severity.value:>6}] {f.id}: {f.description}")
    for note in r.notes:
        typer.secho(f"Not: {note}", fg=typer.colors.BRIGHT_BLACK)


# --------------------------------------------------------------------------- watch


@app.command()
def watch(
    folder: Annotated[
        Path | None, typer.Option(help="İzlenecek klasör (varsayılan: İndirilenler)")
    ] = None,
    interval: Annotated[float, typer.Option(min=0.5, help="Kontrol aralığı (saniye)")] = 2.0,
    notify_all: Annotated[
        bool, typer.Option("--notify-all", help="Güvenli dosyalar dahil her sonuç için bildir")
    ] = False,
) -> None:
    """İndirilenler klasörüne gelen dosyaları açmadan inceler, riskliyse bildirim gösterir."""
    from ransomaware.notify import default_notifier
    from ransomaware.pipeline import AnalysisPipeline
    from ransomaware.watch import RISKY, DownloadWatcher

    target = (folder or Path.home() / "Downloads").expanduser()
    if not target.is_dir():
        typer.secho(f"Klasör bulunamadı: {target}", fg=typer.colors.RED, err=True)
        raise typer.Exit(2)

    # Ajanlar kullanılmaz: izleme ücretsiz ve çevrimdışı çalışır, dosya bilgisayardan çıkmaz.
    pipeline = AnalysisPipeline.from_settings(get_settings(), with_agents=False)
    notifier = default_notifier()

    def analyze(path: Path) -> AnalysisResult:
        return pipeline.analyze(str(path), AnalysisMode.MODEL_ONLY)

    def notify(path: Path, r: AnalysisResult) -> None:
        notifier.show(
            f"RansomAware: {r.risk_level.label_tr}",
            f"{path.name}: dosyayı açmayın. {r.explanation}",
        )

    watcher = DownloadWatcher(
        target, analyze, notify, notify_levels=set(RiskLevel) if notify_all else RISKY
    )
    existing = watcher.prime()
    typer.echo(f"İzleniyor: {target} ({existing} mevcut dosya atlandı). Durdurmak için Ctrl+C.")
    try:
        while True:
            for path, r in watcher.poll():
                typer.secho(
                    f"{time.strftime('%H:%M:%S')}  {r.risk_level.label_tr:<11} {path.name}",
                    fg=_RISK_COLORS[r.risk_level],
                )
            time.sleep(interval)
    except KeyboardInterrupt:
        typer.echo("İzleme durduruldu.")


# --------------------------------------------------------------------------- API


_LOOPBACK = {"127.0.0.1", "localhost", "::1"}


@app.command()
def serve(
    host: Annotated[str, typer.Option(help="Dinlenecek adres")] = "127.0.0.1",
    port: Annotated[int, typer.Option(min=1, max=65535)] = 8000,
) -> None:
    """Mobil uygulama için HTTP API'yi başlatır (pip install -e .[api])."""
    try:
        import uvicorn

        from ransomaware.api import create_app
    except ImportError as exc:
        typer.secho(
            "API bağımlılıkları eksik: pip install -e .[api]", fg=typer.colors.RED, err=True
        )
        raise typer.Exit(1) from exc

    s = get_settings()
    if host not in _LOOPBACK and s.api_key is None:
        typer.secho(
            "Yerel ağa açmadan önce .env içinde RANSOMAWARE_API_KEY ayarlayın.",
            fg=typer.colors.RED,
            err=True,
        )
        raise typer.Exit(2)
    uvicorn.run(create_app(s, local_only=host in _LOOPBACK), host=host, port=port)
