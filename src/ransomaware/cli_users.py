"""``ransomaware users`` komutları: uygulamaya giriş yapabilecek hesaplar."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Annotated

import typer

from ransomaware.accounts import AccountError, AccountStore
from ransomaware.config import get_settings

users_app = typer.Typer(help="Uygulama kullanıcıları", no_args_is_help=True)


def _store() -> AccountStore:
    return AccountStore(get_settings().accounts_db)


def _fail(message: str) -> typer.Exit:
    typer.secho(message, fg=typer.colors.RED, err=True)
    return typer.Exit(1)


@users_app.command("add")
def add(name: Annotated[str, typer.Argument(help="Kullanıcı adı")]) -> None:
    """Yeni kullanıcı ekler; parola ekranda gösterilmeden sorulur."""
    password = typer.prompt("Parola", hide_input=True, confirmation_prompt="Parola (tekrar)")
    try:
        _store().add_user(name, password)
    except AccountError as exc:
        raise _fail(str(exc)) from exc
    typer.echo(f"Eklendi: {name}")


@users_app.command("password")
def reset_password(name: Annotated[str, typer.Argument(help="Kullanıcı adı")]) -> None:
    """Unutulan parolayı yeniler ve kullanıcının açık oturumlarını kapatır."""
    password = typer.prompt("Yeni parola", hide_input=True, confirmation_prompt="Parola (tekrar)")
    try:
        found = _store().reset_password(name, password)
    except AccountError as exc:
        raise _fail(str(exc)) from exc
    if not found:
        raise _fail(f"Böyle bir kullanıcı yok: {name}")
    typer.echo(f"Parola değişti: {name}")


@users_app.command("demo")
def demo(
    file: Annotated[Path, typer.Option(help="Örnek hesaplar")] = Path("demo/kullanicilar.json"),
) -> None:
    """Örnek kullanıcıları ekler; yalnızca yerel sunucuda giriş yapabilirler."""
    if not file.is_file():
        raise _fail(f"Dosya bulunamadı: {file}")
    store = _store()
    existing = {name for name, _ in store.users()}
    for user in json.loads(file.read_text(encoding="utf-8")):
        if user["username"] in existing:
            typer.echo(f"Zaten var: {user['username']}")
            continue
        store.add_user(user["username"], user["password"], demo=True)
        typer.echo(f"Eklendi: {user['username']}")


@users_app.command("list")
def list_users() -> None:
    """Kullanıcıları listeler."""
    users = _store().users()
    if not users:
        typer.echo("Kullanıcı yok. Eklemek için: ransomaware users add <ad>")
    for name, is_demo in users:
        typer.echo(f"{name}{'  (örnek)' if is_demo else ''}")


@users_app.command("remove")
def remove(
    name: Annotated[str, typer.Argument(help="Kullanıcı adı")],
    yes: Annotated[bool, typer.Option("--yes", help="Onay sormadan sil")] = False,
) -> None:
    """Kullanıcıyı geçmişiyle birlikte siler."""
    if not yes:
        typer.confirm(f"{name} ve bütün geçmişi silinsin mi?", abort=True)
    if not _store().remove_user(name):
        raise _fail(f"Böyle bir kullanıcı yok: {name}")
    typer.echo(f"Silindi: {name}")
