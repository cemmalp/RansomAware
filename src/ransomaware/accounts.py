"""Kullanıcı hesapları, oturumlar ve hesaba özel geçmiş (SQLite).

Parolalar geri döndürülemez biçimde (scrypt ve kullanıcıya özel tuz), oturum anahtarları
yalnızca özetleriyle saklanır: veritabanını ele geçiren biri ikisini de doğrudan kullanamaz.
"""

from __future__ import annotations

import base64
import hashlib
import json
import re
import secrets
import sqlite3
import threading
import time
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import UTC, datetime
from enum import StrEnum
from pathlib import Path
from typing import Any

MIN_PASSWORD = 8
MAX_PASSWORD = 128
# Uygulamadan açılabilecek hesaplarla veritabanı sınırsız büyütülemez.
MAX_USERS = 100
_NAME = re.compile(r"[a-z0-9_.-]{3,30}")

_SESSION_S = 30 * 24 * 3600
# Aynı ad için art arda bu kadar yanlış denemeden sonra giriş kısa süre kilitlenir.
_MAX_FAILURES = 5
_LOCK_S = 30.0

_SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL UNIQUE,
    password TEXT NOT NULL,
    demo INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS sessions (
    token_hash TEXT PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    expires_at REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS history (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    kind TEXT NOT NULL,
    created_at TEXT NOT NULL,
    record TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS history_by_user ON history (user_id, kind, id);
"""


class HistoryKind(StrEnum):
    SCAN = "scan"
    FOLDER = "folder"
    DOWNLOAD = "download"


# Her hesapta tür başına saklanan en fazla kayıt; eskiler silinir.
HISTORY_LIMITS = {HistoryKind.SCAN: 100, HistoryKind.FOLDER: 10, HistoryKind.DOWNLOAD: 200}


class AccountError(Exception):
    """Kullanıcıya gösterilebilecek hesap hatası."""


class NameTakenError(AccountError):
    """Kullanıcı adı başka bir hesapta kullanılıyor."""


class WrongPasswordError(AccountError):
    """Parola değiştirilirken şu anki parola yanlış yazıldı."""


class LoginLockedError(AccountError):
    """Çok fazla yanlış deneme yapıldı."""


@dataclass(frozen=True, slots=True)
class Session:
    user_id: int
    username: str
    key: str
    """Oturum anahtarının özeti; anahtarın kendisi saklanmaz."""


@dataclass(frozen=True, slots=True)
class HistoryItem:
    id: int
    kind: HistoryKind
    created_at: str
    record: dict[str, Any]


class AccountStore:
    """``allow_demo=False`` iken parolası depoda yazılı örnek hesaplar kullanılamaz."""

    def __init__(self, path: Path, *, allow_demo: bool = True) -> None:
        self._path = path
        self._allow_demo = allow_demo
        self._failures: dict[str, tuple[int, float]] = {}
        self._failures_lock = threading.Lock()
        path.parent.mkdir(parents=True, exist_ok=True)
        with self._db() as db:
            db.executescript(_SCHEMA)

    # ------------------------------------------------------------------ kullanıcılar

    def add_user(self, name: str, password: str, *, demo: bool = False) -> None:
        name = _normalize(name)
        if not _NAME.fullmatch(name):
            raise AccountError(
                "Kullanıcı adı 3-30 karakter olmalı; yalnızca a-z harfleri (ş, ğ, ı gibi harfler"
                " olmaz), rakam, nokta, tire ve alt çizgi içerebilir."
            )
        _check_password(name, password)
        try:
            with self._db() as db:
                db.execute(
                    "INSERT INTO users (name, password, demo) VALUES (?, ?, ?)",
                    (name, _hash_password(password), int(demo)),
                )
        except sqlite3.IntegrityError as exc:
            raise NameTakenError(f"Bu kullanıcı adı alınmış: {name}") from exc

    def register(self, name: str, password: str) -> None:
        """Uygulamadan hesap açar; toplam hesap sayısı sınırlıdır."""
        if len(self.users()) >= MAX_USERS:
            raise AccountError("Bu sunucuda daha fazla hesap açılamıyor.")
        self.add_user(name, password)

    def change_password(self, session: Session, current: str, new: str) -> None:
        """Şu anki parolayı doğrular ve hesabın diğer oturumlarını kapatır.

        Yanlış denemeler giriş denemeleriyle birlikte sayılır; açık kalmış bir oturumla parola
        tahmin edilemez.
        """
        self._check_lock(session.username)
        with self._db() as db:
            row = db.execute(
                "SELECT password FROM users WHERE id = ?", (session.user_id,)
            ).fetchone()
        if row is None or not _password_matches(current, row[0]):
            self._count_failure(session.username)
            raise WrongPasswordError("Şu anki parola yanlış.")
        if new == current:
            raise AccountError("Yeni parola eskisinden farklı olmalı.")
        self._set_password(session.username, new, keep_session=session.key)

    def reset_password(self, name: str, new: str) -> bool:
        """Parolayı eskisini sormadan değiştirir ve bütün oturumları kapatır (komut satırı)."""
        return self._set_password(_normalize(name), new)

    def _set_password(self, name: str, password: str, *, keep_session: str = "") -> bool:
        _check_password(name, password)
        with self._db() as db:
            done = db.execute(
                "UPDATE users SET password = ? WHERE name = ?", (_hash_password(password), name)
            )
            db.execute(
                "DELETE FROM sessions WHERE token_hash != ?"
                " AND user_id = (SELECT id FROM users WHERE name = ?)",
                (keep_session, name),
            )
        self._clear_failures(name)
        return done.rowcount > 0

    def remove_user(self, name: str) -> bool:
        """Hesabı, oturumlarını ve geçmişini siler."""
        with self._db() as db:
            done = db.execute("DELETE FROM users WHERE name = ?", (_normalize(name),))
            return done.rowcount > 0

    def users(self) -> list[tuple[str, bool]]:
        with self._db() as db:
            rows = db.execute("SELECT name, demo FROM users ORDER BY name").fetchall()
        return [(name, bool(demo)) for name, demo in rows]

    # ------------------------------------------------------------------ oturum

    def login(self, name: str, password: str) -> tuple[str, Session] | None:
        """Doğruysa yeni oturum anahtarı döndürür; ad mı parola mı yanlış, söylemez."""
        name = _normalize(name)
        self._check_lock(name)
        with self._db() as db:
            row = db.execute(
                "SELECT id, password, demo FROM users WHERE name = ?", (name,)
            ).fetchone()
        # Kullanıcı yoksa da aynı hesap yapılır; yanıt süresi adın varlığını ele vermez.
        correct = _password_matches(password, row[1] if row else _DUMMY_HASH)
        if row is None or not correct or (row[2] and not self._allow_demo):
            self._count_failure(name)
            return None
        self._clear_failures(name)

        token = secrets.token_urlsafe(32)
        now = time.time()
        with self._db() as db:
            db.execute("DELETE FROM sessions WHERE expires_at < ?", (now,))
            db.execute(
                "INSERT INTO sessions (token_hash, user_id, expires_at) VALUES (?, ?, ?)",
                (_token_hash(token), row[0], now + _SESSION_S),
            )
        return token, Session(row[0], name, _token_hash(token))

    def session(self, token: str) -> Session | None:
        key = _token_hash(token)
        with self._db() as db:
            row = db.execute(
                "SELECT u.id, u.name, u.demo FROM sessions s JOIN users u ON u.id = s.user_id"
                " WHERE s.token_hash = ? AND s.expires_at >= ?",
                (key, time.time()),
            ).fetchone()
        if row is None or (row[2] and not self._allow_demo):
            return None
        return Session(row[0], row[1], key)

    def logout(self, session: Session) -> None:
        with self._db() as db:
            db.execute("DELETE FROM sessions WHERE token_hash = ?", (session.key,))

    # ------------------------------------------------------------------ geçmiş
    # Her sorgu ``user_id`` ile sınırlıdır; başka hesabın kaydı okunamaz ve silinemez.

    def add_history(self, user_id: int, kind: HistoryKind, record: dict[str, Any]) -> int:
        created = datetime.now(UTC).isoformat()
        with self._db() as db:
            row = db.execute(
                "INSERT INTO history (user_id, kind, created_at, record) VALUES (?, ?, ?, ?)",
                (user_id, kind, created, json.dumps(record, ensure_ascii=False)),
            )
            db.execute(
                "DELETE FROM history WHERE user_id = ? AND kind = ? AND id NOT IN"
                " (SELECT id FROM history WHERE user_id = ? AND kind = ? ORDER BY id DESC LIMIT ?)",
                (user_id, kind, user_id, kind, HISTORY_LIMITS[kind]),
            )
            return int(row.lastrowid or 0)

    def history(self, user_id: int, kind: HistoryKind) -> list[HistoryItem]:
        """En yeni kayıt baştadır."""
        with self._db() as db:
            rows = db.execute(
                "SELECT id, created_at, record FROM history"
                " WHERE user_id = ? AND kind = ? ORDER BY id DESC",
                (user_id, kind),
            ).fetchall()
        return [HistoryItem(i, kind, created, json.loads(raw)) for i, created, raw in rows]

    def remove_history(self, user_id: int, item_id: int) -> bool:
        with self._db() as db:
            done = db.execute(
                "DELETE FROM history WHERE user_id = ? AND id = ?", (user_id, item_id)
            )
            return done.rowcount > 0

    def clear_history(self, user_id: int, kind: HistoryKind) -> None:
        with self._db() as db:
            db.execute("DELETE FROM history WHERE user_id = ? AND kind = ?", (user_id, kind))

    # ------------------------------------------------------------------ yardımcılar

    @contextmanager
    def _db(self) -> Iterator[sqlite3.Connection]:
        """Her işlem kendi bağlantısını açar; istekler farklı iş parçacıklarında çalışır."""
        db = sqlite3.connect(self._path, timeout=10)
        try:
            db.execute("PRAGMA foreign_keys = ON")
            with db:
                yield db
        finally:
            db.close()

    def _check_lock(self, name: str) -> None:
        with self._failures_lock:
            count, since = self._failures.get(name, (0, 0.0))
            if count >= _MAX_FAILURES and time.monotonic() - since < _LOCK_S:
                raise LoginLockedError("Çok fazla yanlış deneme. Biraz bekleyip tekrar deneyin.")

    def _clear_failures(self, name: str) -> None:
        with self._failures_lock:
            self._failures.pop(name, None)

    def _count_failure(self, name: str) -> None:
        now = time.monotonic()
        with self._failures_lock:
            # Süresi dolanlar atılır; uydurma adlarla bellek doldurulamaz.
            self._failures = {n: f for n, f in self._failures.items() if now - f[1] < _LOCK_S}
            count, _ = self._failures.get(name, (0, now))
            self._failures[name] = (count + 1, now)


def _normalize(name: str) -> str:
    return name.strip().lower()


def _check_password(name: str, password: str) -> None:
    if not MIN_PASSWORD <= len(password) <= MAX_PASSWORD:
        raise AccountError(f"Parola {MIN_PASSWORD}-{MAX_PASSWORD} karakter olmalı.")
    if _normalize(password) == name:
        raise AccountError("Parola kullanıcı adıyla aynı olamaz.")


def _token_hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def _scrypt(password: str, salt: bytes) -> bytes:
    return hashlib.scrypt(password.encode(), salt=salt, n=2**14, r=8, p=1, dklen=32)


def _hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    parts = (salt, _scrypt(password, salt))
    return "$".join(base64.b64encode(p).decode() for p in parts)


def _password_matches(password: str, stored: str) -> bool:
    salt, expected = (base64.b64decode(p) for p in stored.split("$"))
    return secrets.compare_digest(_scrypt(password, salt), expected)


_DUMMY_HASH = _hash_password(secrets.token_urlsafe(16))
