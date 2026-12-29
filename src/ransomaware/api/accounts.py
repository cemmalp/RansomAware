"""Hesap açma, giriş, parola ve hesaba özel geçmiş istekleri."""

from __future__ import annotations

import json
from collections.abc import Sequence
from typing import Annotated, cast

from fastapi import Depends, HTTPException, Request

from ransomaware.accounts import (
    AccountError,
    AccountStore,
    HistoryKind,
    LoginLockedError,
    NameTakenError,
    Session,
    WrongPasswordError,
)
from ransomaware.api.schemas import HistoryIn, HistoryItemOut, LoginIn, LoginOut, PasswordIn

# 500 dosyalık bir klasör taraması bu sınırın altında kalır.
_MAX_RECORD_CHARS = 4_000_000


def _current_session(request: Request) -> Session:
    """Oturumu ``Gatekeeper`` doğrular; buraya oturumsuz istek ulaşmaz."""
    return cast(Session, request.state.session)


CurrentSession = Annotated[Session, Depends(_current_session)]


class AccountService:
    def __init__(self, store: AccountStore) -> None:
        self._store = store

    def login(self, body: LoginIn) -> LoginOut:
        try:
            opened = self._store.login(body.username, body.password.get_secret_value())
        except LoginLockedError as exc:
            raise HTTPException(429, str(exc)) from exc
        if opened is None:
            raise HTTPException(401, "Kullanıcı adı veya parola yanlış.")
        token, session = opened
        return LoginOut(token=token, username=session.username)

    def register(self, body: LoginIn) -> LoginOut:
        """Hesabı açar ve hemen giriş yapar."""
        try:
            self._store.register(body.username, body.password.get_secret_value())
        except NameTakenError as exc:
            raise HTTPException(409, str(exc)) from exc
        except AccountError as exc:
            raise HTTPException(422, str(exc)) from exc
        return self.login(body)

    def change_password(self, session: Session, body: PasswordIn) -> None:
        try:
            self._store.change_password(
                session,
                body.current_password.get_secret_value(),
                body.new_password.get_secret_value(),
            )
        except LoginLockedError as exc:
            raise HTTPException(429, str(exc)) from exc
        except WrongPasswordError as exc:
            # 401 değil: uygulama 401'i oturumun bitmesi sayar.
            raise HTTPException(403, str(exc)) from exc
        except AccountError as exc:
            raise HTTPException(422, str(exc)) from exc

    def add(self, session: Session, body: HistoryIn) -> int:
        if len(json.dumps(body.record, ensure_ascii=False)) > _MAX_RECORD_CHARS:
            raise HTTPException(413, "Geçmiş kaydı çok büyük.")
        return self._store.add_history(session.user_id, HistoryKind(body.kind), body.record)

    def history(self, session: Session, kinds: Sequence[HistoryKind]) -> list[HistoryItemOut]:
        items = [i for kind in set(kinds) for i in self._store.history(session.user_id, kind)]
        items.sort(key=lambda i: i.id, reverse=True)
        return [
            HistoryItemOut(id=i.id, kind=i.kind, created_at=i.created_at, record=i.record)
            for i in items
        ]

    def remove(self, session: Session, item_id: int) -> None:
        if not self._store.remove_history(session.user_id, item_id):
            raise HTTPException(404, "Kayıt bulunamadı.")

    def clear(self, session: Session, kinds: Sequence[HistoryKind]) -> None:
        for kind in set(kinds):
            self._store.clear_history(session.user_id, kind)
