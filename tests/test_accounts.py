"""Hesap, oturum ve hesaba özel geçmiş."""

from __future__ import annotations

import json
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr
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
        ("get", "/v1/downloads"),
        ("post", "/v1/downloads"),
        ("get", "/v1/history?kind=scan"),
        ("post", "/v1/history"),
        ("delete", "/v1/history?kind=scan"),
        ("delete", "/v1/history/1"),
        ("post", "/v1/logout"),
        ("post", "/v1/password"),
    ],
)
def test_everything_else_needs_a_session(settings: Settings, method: str, path: str) -> None:
    client = _client(settings)
    assert client.request(method, path).status_code == 401
    for bad in ("Bearer ", "Bearer uydurma", "Basic YTpi"):
        assert client.request(method, path, headers={"Authorization": bad}).status_code == 401


def test_register_signs_in_and_refuses_bad_accounts(
    settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    client = _client(settings)

    def register(name: str, password: str) -> httpx.Response:
        return client.post("/v1/register", json={"username": name, "password": password})

    made = register(" Zehra ", "uzun-parola")
    assert made.status_code == 201
    assert made.json()["username"] == "zehra"
    auth = {"Authorization": f"Bearer {made.json()['token']}"}
    assert client.get("/v1/history?kind=scan", headers=auth).json() == []

    assert register("ZEHRA", "baska-parola").status_code == 409
    assert (
        client.post("/v1/login", json={"username": "zehra", "password": "baska-parola"}).status_code
        == 401
    )  # var olan hesabın parolası değişmedi
    for name, password, reason in (
        ("ayşe", "uzun-parola", "a-z"),
        ("ali", "kisa", "8-128"),
        ("mehmetcan", "MehmetCan", "aynı"),
    ):
        r = register(name, password)
        assert r.status_code == 422
        assert reason in r.json()["detail"]

    monkeypatch.setattr(accounts, "MAX_USERS", 1)
    assert "daha fazla" in register("fatma", "uzun-parola").json()["detail"]


def test_register_needs_the_api_key(settings: Settings) -> None:
    """Ağa açık sunucuda anahtarı bilmeyen biri hesap açamaz."""
    keyed = settings.model_copy(update={"api_key": SecretStr("gizli")})
    client = TestClient(create_app(keyed, local_only=False), base_url="http://10.0.0.5:8000")
    body = {"username": "zehra", "password": "uzun-parola"}
    assert client.post("/v1/register", json=body).status_code == 401
    assert AccountStore(settings.accounts_db).users() == []
    ok = client.post("/v1/register", json=body, headers={"X-API-Key": "gizli"})
    assert ok.status_code == 201


def test_changing_the_password_closes_other_sessions(
    settings: Settings, store: AccountStore
) -> None:
    client = _client(settings)
    store.add_user("mehmet", "mehmet-parola")

    def login(name: str, password: str) -> httpx.Response:
        return client.post("/v1/login", json={"username": name, "password": password})

    def auth(r: httpx.Response) -> dict[str, str]:
        return {"Authorization": f"Bearer {r.json()['token']}"}

    def status(headers: dict[str, str]) -> int:
        return client.get("/v1/history?kind=scan", headers=headers).status_code

    here, other = auth(login("ayse", "dogru-parola")), auth(login("ayse", "dogru-parola"))
    stranger = auth(login("mehmet", "mehmet-parola"))

    def change(current: str, new: str) -> httpx.Response:
        body = {"current_password": current, "new_password": new}
        return client.post("/v1/password", json=body, headers=here)

    wrong = change("yanlis", "yepyeni-parola")
    assert wrong.status_code == 403
    assert "www-authenticate" not in wrong.headers
    assert change("dogru-parola", "kisa").status_code == 422
    assert change("dogru-parola", "dogru-parola").status_code == 422
    assert status(other) == 200  # başarısız denemeler oturum kapatmaz

    assert change("dogru-parola", "yepyeni-parola").status_code == 204
    assert [status(h) for h in (here, other, stranger)] == [200, 401, 200]
    assert login("ayse", "dogru-parola").status_code == 401
    assert login("ayse", "yepyeni-parola").status_code == 200


def test_current_password_cannot_be_guessed(settings: Settings) -> None:
    client = _client(settings, "ayse")
    body = {"current_password": "yanlis", "new_password": "yepyeni-parola"}
    for _ in range(5):
        assert client.post("/v1/password", json=body).status_code == 403
    body["current_password"] = "test-parolasi"
    assert client.post("/v1/password", json=body).status_code == 429


def test_forgotten_password_is_reset_from_the_command_line(
    settings: Settings, store: AccountStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    from ransomaware.cli_users import users_app

    monkeypatch.setattr("ransomaware.cli_users.get_settings", lambda: settings)
    opened = store.login("ayse", "dogru-parola")
    assert opened is not None
    typed = "yepyeni-parola\nyepyeni-parola\n"
    done = CliRunner().invoke(users_app, ["password", "ayse"], input=typed)
    assert done.exit_code == 0
    assert "yepyeni-parola" not in done.output
    assert store.session(opened[0]) is None
    assert store.login("ayse", "yepyeni-parola") is not None
    assert CliRunner().invoke(users_app, ["password", "yok"], input=typed).exit_code == 1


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


def test_simultaneous_guesses_cannot_pass_the_limit(store: AccountStore) -> None:
    together = threading.Barrier(20)

    def guess(i: int) -> bool:
        together.wait()
        try:
            store.login("ayse", f"yanlis-parola-{i}")
        except LoginLockedError:
            return False
        return True

    with ThreadPoolExecutor(20) as pool:
        assert sum(pool.map(guess, range(20))) == 5


def test_correct_password_resets_the_attempts(store: AccountStore) -> None:
    opened = store.login("ayse", "dogru-parola")
    assert opened is not None
    for _ in range(10):  # yeni parola zayıf olsa da şu anki parola doğru
        with pytest.raises(AccountError, match="karakter"):
            store.change_password(opened[1], "dogru-parola", "kisa")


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
