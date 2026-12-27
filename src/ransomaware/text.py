"""Dosyadan gelen, saldırganın seçebileceği metinlerin güvenli gösterimi."""

from __future__ import annotations

import unicodedata


def clean_text(text: str, limit: int) -> str:
    """Görünmeyen ve yazı yönünü değiştiren karakterleri atar, uzunluğu sınırlar."""
    clean = "".join(c for c in text if unicodedata.category(c)[0] != "C" or c == " ")
    return clean if len(clean) <= limit else clean[: limit - 1] + "…"
