"""Girdi katmanı: kullanıcının verdiği dosya yolunu veya URL'yi güvenli biçimde çözümler."""

from ransomaware.ingest.source import SampleResolver, SourceError, sha256_file

__all__ = ["SampleResolver", "SourceError", "sha256_file"]
