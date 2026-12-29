"""Hesap, oturum ve hesaba özel geçmiş."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from typer.testing import CliRunner

from ransomaware import accounts
from ransomaware.accounts import AccountError, AccountStore, HistoryKind, LoginLockedError
from ransomaware.api import create_app
from ransomaware.config import Settings
from tests.conftest import sign_in

LOCAL = "http://127.0.0.1:8000"
RECORD = {"file_name": "a.exe", "risk_level": "supheli"}


@pytest.fixture
def store(settings: Settings) -> AccountStore:
    s = AccountStore(settings.accounts_db)
    s.add_user("Ayse", "dogru-parola")
    return s


def _client(settings: Settings, name: str | None = None) -> TestClient:
    headers = sign_in(settings, name) if name else {}
    return TestClient(create_app(settings), base_url=LOCAL, headers=headers)


def test_login_and_logout(settings: Settings, store: AccountStore) -> None:
    client = _client(settings)
    good = {"username": " AYSE ", "password": "dogru-parola"}
    body = client.post("/v1/login", json=good).json()
    assert body["username"] == "ayse"
    auth = {"Authorization": f"Bearer {body['token']}"}
    assert client.get("/v1/history?kind=scan", headers=auth).json() == []

    assert client.post("/v1/logout", headers=auth).status_code == 204
    r = client.get("/v1/history?kind=scan", headers=auth)
    assert r.status_code == 401
    assert r.headers["www-authenticate"] == "Bearer"


def test_wrong_name_and_wrong_password_look_the_same(
    settings: Settings, store: AccountStore
) -> None:
    client = _client(settings)
    replies = [
        client.post("/v1/login", json={"username": u, "password": p})
        for u, p in (("ayse", "yanlis"), ("yok", "dogru-parola"))
    ]
    assert [r.status_code for r in replies] == [401, 401]
    assert replies[0].json() == replies[1].json()


@pytest.mark.parametrize(
    ("method", "path"),
    [
        ("post", "/v1/analyze"),
        ("post", "/v1/chat"),
        ("get", "/v1/hashes/" + "a" * 64),
        ("get", "/v1/downloads"),
        ("post", "/v1/downloads"),
        ("get", "/v1/history?kind=scan"),
        ("post", "/v1/history"),
        ("delete", "/v1/history?kind=scan"),
        ("delete", "/v1/history/1"),
        ("post", "/v1/logout"),
    ],
)
def test_everything_else_needs_a_session(settings: Settings, method: str, path: str) -> None:
    client = _client(settings)
    assert client.request(method, path).status_code == 401
    for bad in ("Bearer ", "Bearer uydurma", "Basic YTpi"):
        assert client.request(method, path, headers={"Authorization": bad}).status_code == 401


def test_repeated_wrong_passwords_lock_the_login(
    settings: Settings, store: AccountStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    client = _client(settings)
    wrong = {"username": "ayse", "password": "yanlis"}
    right = {"username": "ayse", "password": "dogru-parola"}
    for _ in range(5):
        assert client.post("/v1/login", json=wrong).status_code == 401
    assert client.post("/v1/login", json=right).status_code == 429

    monkeypatch.setattr(accounts, "_LOCK_S", 0.0)  # süre doldu
    assert client.post("/v1/login", json=right).status_code == 200


def test_users_only_see_their_own_history(settings: Settings) -> None:
    ayse, mehmet = _client(settings, "ayse"), _client(settings, "mehmet")
    added = ayse.post("/v1/history", json={"kind": "scan", "record": RECORD})
    assert added.status_code == 201
    item = added.json()["id"]

    assert [i["record"] for i in ayse.get("/v1/history?kind=scan").json()] == [RECORD]
    assert mehmet.get("/v1/history?kind=scan").json() == []
    assert mehmet.delete(f"/v1/history/{item}").status_code == 404
    assert mehmet.delete("/v1/history?kind=scan").status_code == 204
    assert len(ayse.get("/v1/history?kind=scan").json()) == 1  # başkası silemedi

    assert ayse.delete(f"/v1/history/{item}").status_code == 204
    assert ayse.get("/v1/history?kind=scan").json() == []


def test_history_kinds_are_listed_and_cleared_separately(settings: Settings) -> None:
    client = _client(settings, "ayse")
    for kind in ("scan", "folder"):
        client.post("/v1/history", json={"kind": kind, "record": {"k": kind}})
    both = client.get("/v1/history?kind=scan&kind=folder").json()
    assert [i["kind"] for i in both] == ["folder", "scan"]  # en yeni üstte
    client.delete("/v1/history?kind=scan")
    left = client.get("/v1/history?kind=scan&kind=folder").json()
    assert [i["kind"] for i in left] == ["folder"]
    # Uygulama, sunucunun yazdığı indirme kayıtlarını taklit edemez.
    fake = {"kind": "download", "record": {}}
    assert client.post("/v1/history", json=fake).status_code == 422


def test_old_history_is_dropped_at_the_limit(
    store: AccountStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setitem(accounts.HISTORY_LIMITS, HistoryKind.SCAN, 2)
    opened = store.login("ayse", "dogru-parola")
    assert opened is not None
    user = opened[1].user_id
    store.add_history(user, HistoryKind.FOLDER, {"n": 0})
    for n in (1, 2, 3):
        store.add_history(user, HistoryKind.SCAN, {"n": n})
    assert [i.record["n"] for i in store.history(user, HistoryKind.SCAN)] == [3, 2]
    assert len(store.history(user, HistoryKind.FOLDER)) == 1


def test_secrets_are_not_stored_in_plain_text(settings: Settings, store: AccountStore) -> None:
    opened = store.login("ayse", "dogru-parola")
    assert opened is not None
    raw = settings.accounts_db.read_bytes()
    assert b"dogru-parola" not in raw
    assert opened[0].encode() not in raw


def test_expired_session_is_rejected(store: AccountStore, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(accounts, "_SESSION_S", -1)
    opened = store.login("ayse", "dogru-parola")
    assert opened is not None
    assert store.session(opened[0]) is None


def test_removing_a_user_ends_the_session(store: AccountStore) -> None:
    opened = store.login("ayse", "dogru-parola")
    assert opened is not None
    assert store.remove_user("ayse")
    assert store.session(opened[0]) is None
    assert not store.remove_user("ayse")


@pytest.mark.parametrize(
    ("name", "password"), [("a", "x" * 8), ("a b c", "x" * 8), ("ali", "kisa")]
)
def test_invalid_accounts_are_refused(store: AccountStore, name: str, password: str) -> None:
    with pytest.raises(AccountError):
        store.add_user(name, password)
    with pytest.raises(AccountError):
        store.add_user("AYSE", "baska-parola")


def test_lock_is_reported(store: AccountStore) -> None:
    for _ in range(5):
        assert store.login("yok", "yanlis-parola") is None
    with pytest.raises(LoginLockedError):
        store.login("yok", "yanlis-parola")
    assert store.login("ayse", "dogru-parola") is not None  # diğer hesaplar etkilenmez


def test_demo_accounts_work_only_locally(
    settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Parolaları depoda yazılı hesaplar ağa açık sunucuda işe yaramamalı."""
    from ransomaware.cli_users import users_app

    monkeypatch.setattr("ransomaware.cli_users.get_settings", lambda: settings)
    file = Path(__file__).parent.parent / "demo" / "kullanicilar.json"
    runner = CliRunner()
    assert runner.invoke(users_app, ["demo", "--file", str(file)]).exit_code == 0
    assert "Zaten var" in runner.invoke(users_app, ["demo", "--file", str(file)]).output

    users = json.loads(file.read_text(encoding="utf-8"))
    assert len(users) == 3
    local = AccountStore(settings.accounts_db)
    lan = AccountStore(settings.accounts_db, allow_demo=False)
    for u in users:
        opened = local.login(u["username"], u["password"])
        assert opened is not None
        assert lan.session(opened[0]) is None
        assert lan.login(u["username"], u["password"]) is None
