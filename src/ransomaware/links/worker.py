"""Sanal makinede çalışan link işçisi: ``python -m ransomaware.links.worker``.

Dosyayı indirir, çalıştırmadan inceler ve yalnızca kanıtı döndürür. Karar burada verilmez.
"""

from __future__ import annotations

import tempfile
from collections.abc import Callable
from pathlib import Path
from typing import Annotated

from fastapi import Depends, FastAPI, Header, HTTPException

from ransomaware.config import Settings, get_settings
from ransomaware.ingest import SampleResolver
from ransomaware.links.fetch import Fetched, fetch
from ransomaware.links.protocol import (
    HEADER,
    LinkError,
    LinkReport,
    LinkRequest,
    WorkerHealth,
    fingerprint,
)
from ransomaware.log import configure_logging
from ransomaware.pipeline import AnalysisPipeline
from ransomaware.static.documents import WEB_PAGE

PORT = 8770

Fetcher = Callable[[str, SampleResolver], Fetched]


def _from_host(marker: Annotated[str | None, Header(alias=HEADER)] = None) -> None:
    if marker is None:
        raise HTTPException(403, "Yalnızca RansomAware sunucusu kullanabilir.")


def create_worker(
    settings: Settings, pipeline: AnalysisPipeline | None = None, fetcher: Fetcher = fetch
) -> FastAPI:
    line = pipeline or AnalysisPipeline.from_settings(settings, with_agents=False)
    app = FastAPI(
        docs_url=None, redoc_url=None, openapi_url=None, dependencies=[Depends(_from_host)]
    )

    @app.get("/health")
    def health() -> WorkerHealth:
        return WorkerHealth(fingerprint=fingerprint(settings.model_path))

    @app.post("/inspect")
    def inspect(body: LinkRequest) -> LinkReport:
        settings.quarantine_dir.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(
            dir=settings.quarantine_dir, prefix="link-", ignore_cleanup_errors=True
        ) as tmp:
            resolver = SampleResolver(Path(tmp), max_bytes=settings.max_file_bytes)
            try:
                got = fetcher(body.url, resolver)
            except LinkError as exc:
                raise HTTPException(422, str(exc)) from exc
            evidence = line.collect_evidence_for(got.sample)
        fmt = evidence.static.file_format
        # Sitenin sözüne güvenilmez: "sayfa" diye gönderilen bir program yine incelenir.
        is_page = got.declared_page and fmt is not None and fmt.label == WEB_PAGE
        return LinkReport(
            host=got.host,
            final_host=got.final_host,
            encrypted=got.encrypted,
            evidence=None if is_page else evidence,
        )

    return app


def main() -> None:
    import uvicorn

    configure_logging()
    # Sanal makinenin ağı NAT arkasındadır; bu kapıya yalnızca bilgisayarın kendisi ulaşır.
    uvicorn.run(create_worker(get_settings()), host="0.0.0.0", port=PORT, access_log=False)  # noqa: S104


if __name__ == "__main__":
    main()
