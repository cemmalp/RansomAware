"""Program kodunun yetenek denetimi: sıradan kod temiz, riskli yeteneği olan kod temiz değil."""

from __future__ import annotations

import hashlib
import importlib.util
import marshal
import time
import zlib

import pytest

from ransomaware.static.formats import inspect_format

from .test_formats import FAKE_PE


def _clean(data: bytes, name: str) -> bool:
    return inspect_format(data, name)[0].inspected


def _pyc(source: str) -> bytes:
    code = compile(source, "ornek.py", "exec")
    return importlib.util.MAGIC_NUMBER + b"\x00" * 12 + marshal.dumps(code)


_ORDINARY = {
    "sinif": "import json, re\nclass A:\n    def x(self, m):\n        return re.compile(m)",
    "okuma": "def f(p):\n    with open(p, mode='rb') as h:\n        return h.read().replace(a, b)",
    "yazma": "def f(p, s):\n    with open(p, 'w') as h:\n        h.write(s)",
    "ag": "import requests\ndef f(u):\n    return requests.get(u, timeout=5)",
    "listeleme": "import os\ndef f(p):\n    return [n for _, _, n in os.walk(p)]",
}
# Yalnızca ilgili çağrıyı içeren, kendi başına iş yapmayan parçalar
_RISKY = {
    "bul_ve_yaz": "import os\nfor r, d, f in os.walk(p):\n    open(f, 'wb')",
    "bul_ve_artir": "from pathlib import Path\nfor f in Path(p).rglob('*'):\n    f.open('r+b')",
    "bul_ve_sil": "import os\nfor f in os.listdir(p):\n    os.remove(f)",
    "sifrele_ve_yaz": "from cryptography.fernet import Fernet\nopen(p, 'wb')",
    "indir_ve_yaz": "from urllib.request import urlopen\nopen('x', 'wb').write(urlopen(u).read())",
    "topla_ve_gonder": "import os, requests\nrequests.post(u, files=os.listdir(p))",
    "komut": "import subprocess\nsubprocess.run(c)",
    "takma_ad": "from os import system as s\ns(c)",
    "calisan_kod": "exec(c)",
    "gizli_kod": "import base64\nx = '" + "QUJD" * 150 + "'",
    "klasoru_sil": "import shutil\nshutil.rmtree(p)",
    "program_birak": "open(r'C:\\x\\a.exe', 'wb')",
}
# Aynı işlemlerin adını saklama yolları
_EVASIVE = {
    "birlesik_ad": "import os\ngetattr(os, 'sys' + 'tem')(c)",
    "ters_ad": "import os\ngetattr(os, 'metsys'[::-1])(c)",
    "modul_degiskeni": "import os\nm = os\ngetattr(m, a + b)(c)",
    "yol_uzerinden": "import os\ngetattr(os.path, a + b)",
    "yol_import": "from os import path\ngetattr(path, a + b)",
    "sozluk": "import os\nos.__dict__[a + b](c)",
    "modul_listesi": "import sys\nsys.modules[a]",
    "genel_adlar": "globals()[a + b]",
    "acik_takma_ad": "import os\no = open\nfor f in os.listdir(p):\n    o(f, 'wb')",
    "gizli_kip": "import os\nfor f in os.listdir(p):\n    open(f, m)",
    "anahtar_kip": "import os\nfor f in os.listdir(p):\n    open(f, **k)",
}


@pytest.mark.parametrize("source", _ORDINARY.values(), ids=_ORDINARY)
def test_ordinary_python_is_clean(source: str) -> None:
    assert _clean(source.encode(), "a.py")
    assert _clean(_pyc(source), "a.cpython-314.pyc")


@pytest.mark.parametrize("source", _RISKY.values(), ids=_RISKY)
def test_risky_python_is_never_clean(source: str) -> None:
    assert not _clean(source.encode(), "a.py")
    assert not _clean(_pyc(source), "a.pyc")


@pytest.mark.parametrize("source", _EVASIVE.values(), ids=_EVASIVE)
def test_hidden_names_are_never_clean(source: str) -> None:
    assert not _clean(source.encode(), "a.py")


def test_compiled_python_with_hidden_payload_is_not_clean() -> None:
    noise = b"".join(hashlib.sha256(bytes([i])).digest() for i in range(256))
    assert not _clean(_pyc(f"x = {noise!r}"), "a.pyc")
    assert not _clean(b"rastgele" * 10, "a.pyc")


@pytest.mark.parametrize(
    ("text", "clean"),
    [
        ("import React from 'react';\nexport default function A() { return null }", True),
        ("// başlık\n/* lisans */\n'use client';\nexport const a = 1", True),
        ("var a = 1", False),  # Windows'un betik motoru bunu çalıştırabilir
        ("/*\nimport x from 'y'\n*/ var a = 1", False),
        ("// x\r var a = 1; /*\nimport x from 'y'\n*/", False),
        ("// x\u2028 var a = 1; /*\nimport x from 'y'\n*/", False),
        ("/*@cc_on var a = 1; /*@*/\nimport x from 'y'", False),
        ("import { exec } from 'child_process'\nexec(c)", False),
        ("import x from 'y'\nglobalThis[a + b](c)", False),
        ("import f from 'fs'\nf.readdirSync(p).forEach(n => f.writeFileSync(n, d))", False),
    ],
)
def test_javascript_modules(text: str, clean: bool) -> None:
    assert _clean(text.encode(), "a.js") is clean


def _git_object(content: bytes) -> tuple[bytes, str]:
    raw = b"blob %d\x00" % len(content) + content
    return zlib.compress(raw, 1), hashlib.sha1(raw).hexdigest()[2:]  # noqa: S324


def test_git_files_are_verified_not_trusted_by_name() -> None:
    data, name = _git_object(b"merhaba")
    assert _clean(data, name)
    assert not _clean(data, "0" * 38)  # özet tutmuyor
    assert not _clean(data + b"ek", name)
    assert not _clean(*_git_object(FAKE_PE))  # depoya kaydedilmiş program

    pack = b"PACK" + bytes(40)
    pack += hashlib.sha1(pack).digest()  # noqa: S324
    assert _clean(pack, "pack-1.pack")
    assert not _clean(pack[:-1] + b"x", "pack-1.pack")
    assert not _clean(pack, "a.bat")  # çalıştırılan uzantı


@pytest.mark.parametrize(
    ("name", "data"),
    [
        ("a.py", b"-" * 400_000 + b"1"),
        ("a.py", b"(" * 400_000),
        ("a.py", b"a+" * 200_000 + b"a"),
        ("a.pyc", _pyc("x = 1")[:17] + b"a\x40\x00\x00\x00" * 90_000),
        ("a.js", b"/*" * 200_000),
        ("a.js", b"import x\n" + b"this" * 100_000),
        ("0" * 38, zlib.compress(bytes(200_000_000), 9)),
    ],
    ids=["eksi", "parantez", "toplama", "pyc", "yorum", "this", "git_bombasi"],
)
def test_crafted_files_do_not_stall(name: str, data: bytes) -> None:
    start = time.perf_counter()
    inspect_format(data, name)
    assert time.perf_counter() - start < 5
