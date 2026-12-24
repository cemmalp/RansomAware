"""``ransomaware canary ...`` komutları: tuzak dosyaları kur, kaldır ve izle."""

from __future__ import annotations

import time
from pathlib import Path
from typing import Annotated

import typer

from ransomaware.config import get_settings

canary_app = typer.Typer(
    help="Tuzak dosyalar: fidye yazılımı dosyaları şifrelemeye başlarsa hemen uyarır."
)

_ALARM_TEXT = (
    "Fidye yazılımı çalışıyor olabilir. Bilgisayarı internetten ayırın ve açık programları kapatın."
)


@canary_app.command("place")
def place_cmd(
    folder: Annotated[
        list[Path] | None,
        typer.Option(
            help="Tuzak konacak klasör; birden çok verilebilir (varsayılan: Belgeler, Masaüstü)"
        ),
    ] = None,
) -> None:
    """Klasörlere gizli tuzak dosyaları koyar."""
    from ransomaware.canary import default_folders, place

    folders = [f.expanduser() for f in folder] if folder else default_folders()
    canaries = place(folders, get_settings().canary_manifest)
    for c in canaries:
        typer.echo(f"  {c.path}")
    typer.secho(f"{len(canaries)} tuzak dosya kuruldu (gizli).", fg=typer.colors.GREEN)
    typer.echo("İzlemek için: ransomaware canary watch")


@canary_app.command("remove")
def remove_cmd() -> None:
    """Kurulan tuzak dosyaları siler; başka hiçbir dosyaya dokunmaz."""
    from ransomaware.canary import remove

    typer.echo(f"{remove(get_settings().canary_manifest)} tuzak dosya silindi.")


@canary_app.command("status")
def status_cmd() -> None:
    """Tuzakların yerinde ve sağlam olup olmadığını gösterir."""
    from ransomaware.canary import CanaryGuard, load_manifest

    canaries = load_manifest(get_settings().canary_manifest)
    if not canaries:
        typer.echo("Kurulu tuzak yok. Kurmak için: ransomaware canary place")
        raise typer.Exit(1)
    broken = {a.path for a in CanaryGuard(canaries).check()}
    for c in canaries:
        ok = c.path not in broken
        typer.secho(
            f"  {'sağlam ' if ok else 'BOZULMUŞ'}  {c.path}", fg=None if ok else typer.colors.RED
        )
    if broken:
        raise typer.Exit(3)


@canary_app.command("watch")
def watch_cmd(
    interval: Annotated[float, typer.Option(min=0.2, help="Kontrol aralığı (saniye)")] = 1.0,
    burst: Annotated[
        int, typer.Option(min=2, help="Toplu değişiklik alarmı için 10 saniyedeki dosya sayısı")
    ] = 20,
) -> None:
    """Tuzakları izler; değişir, silinir veya toplu değişiklik olursa alarm verir."""
    from ransomaware.canary import CanaryGuard, load_manifest
    from ransomaware.notify import default_notifier

    canaries = load_manifest(get_settings().canary_manifest)
    if not canaries:
        typer.secho(
            "Kurulu tuzak yok. Önce: ransomaware canary place", fg=typer.colors.RED, err=True
        )
        raise typer.Exit(2)
    guard = CanaryGuard(canaries, burst_threshold=burst)
    notifier = default_notifier()
    folders = sorted({str(c.path.parent) for c in canaries})
    typer.echo(f"{len(canaries)} tuzak izleniyor: {', '.join(folders)}. Durdurmak için Ctrl+C.")
    try:
        while True:
            for alert in guard.check():
                detail = f" ({alert.detail})" if alert.detail else ""
                stamp = time.strftime("%H:%M:%S")
                typer.secho(
                    f"{stamp}  ALARM  {alert.kind.label_tr}: {alert.path}{detail}",
                    fg=typer.colors.RED,
                    bold=True,
                )
                notifier.show(f"RansomAware ALARM: {alert.kind.label_tr}", _ALARM_TEXT)
            time.sleep(interval)
    except KeyboardInterrupt:
        typer.echo("İzleme durduruldu.")
