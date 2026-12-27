"""Kanıt deposu: her dosyanın kanıtı ``<sha256>.json`` olarak saklanır; dosyanın kendisi değil."""

from __future__ import annotations

from pathlib import Path

from ransomaware.domain import Evidence


class EvidenceStore:
    def __init__(self, root: Path) -> None:
        self._root = root

    def path(self, sha256: str) -> Path:
        return self._root / f"{sha256}.json"

    def get(self, sha256: str) -> Evidence | None:
        p = self.path(sha256)
        return Evidence.model_validate_json(p.read_text(encoding="utf-8")) if p.is_file() else None

    def put(self, evidence: Evidence) -> None:
        self._root.mkdir(parents=True, exist_ok=True)
        self.path(evidence.sample.sha256).write_text(
            evidence.model_dump_json(indent=2), encoding="utf-8"
        )

    def prune(self, keep: int) -> None:
        """Yalnızca en son yazılan ``keep`` kaydı bırakır."""
        files = sorted(self._root.glob("*.json"), key=lambda f: f.stat().st_mtime)
        for old in files[: max(0, len(files) - keep)]:
            old.unlink(missing_ok=True)
