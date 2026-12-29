"""Program kodunun yeteneklerini çıkarır: Python kaynağı, derlenmiş Python ve JavaScript modülü.

Kod çalıştırılmaz; yalnızca hangi işlemleri yapabileceğine bakılır. Fidye yazılımının işini
görebilmesi için dosyaları bulup değiştirmesi, başka program çalıştırması veya asıl kodunu
gizlemesi gerekir. Bunlardan hiçbiri yoksa dosya temiz sayılır; biri varsa "zararlı" denmez, dosya
"belirsiz" kalır.

Her dosya tek başına incelenir: temiz bir dosya, yanındaki başka bir dosyayı çağırabilir. O dosya
da ayrıca incelendiği için sonucu orada görünür.
"""

from __future__ import annotations

import ast
import math
import re
import sys
from collections import Counter
from collections.abc import Iterator

MAX_CODE_BYTES = 500_000


def _names(text: str) -> frozenset[str]:
    return frozenset(text.split())


# --------------------------------------------------------------------------- yetenekler

# Tek başına bile temiz saymaya engel olanlar: program çalıştırma, işletim sistemine doğrudan
# erişim, çalışırken üretilen kod, klasörü toptan silme, tuş kaydı
_NEVER = _names(
    "subprocess system popen Popen startfile spawnl spawnle spawnlp spawnlpe spawnv spawnve spawnvp"
    " spawnvpe execl execle execlp execlpe execv execve execvp execvpe posix_spawn posix_spawnp"
    " create_subprocess_exec create_subprocess_shell subprocess_exec subprocess_shell pty"
    " ctypes _ctypes cffi winreg _winreg _winapi win32api win32con win32file win32com win32crypt"
    " win32process wmi pythoncom comtypes nt posix"
    " eval exec __import__ __builtins__ builtins __subclasses__ __globals__ __code__ __loader__"
    " __getattribute__ import_module exec_module load_module SourceFileLoader ExtensionFileLoader"
    " spec_from_file_location run_path run_module runpy codeop CodeType FunctionType attrgetter"
    " methodcaller marshal pickle _pickle cPickle dill cloudpickle shelve jsonpickle"
    " rmtree removedirs pynput pyHook keyboard pyautogui"
)
_LIST_FILES = _names("walk fwalk listdir scandir glob iglob rglob iterdir")
_CHANGE_FILES = _names(
    "write_bytes write_text remove unlink rename renames truncate mmap memmap FileIO fdopen"
    " O_WRONLY O_RDWR copyfile copyfileobj copy2 copytree move"
)
_NETWORK = _names(
    "socket urlopen urlretrieve requests httpx aiohttp HTTPConnection HTTPSConnection ftplib FTP"
    " smtplib SMTP paramiko telnetlib websocket websockets urllib3 pycurl"
)
_ENCRYPT = _names(
    "cryptography Crypto Cryptodome nacl pyAesCrypt Fernet AES ChaCha20 Salsa20 PKCS1_OAEP pyzipper"
    " gnupg"
)
_WRITE_MODE = re.compile(r"[wax+]")

_JS_NEVER = _names(
    "child_process eval Function execSync execFile execFileSync spawn spawnSync fork"
    " ActiveXObject WScript GetObject WebAssembly rmdirSync"
)
_JS_LIST_FILES = _names("readdir readdirSync opendir opendirSync glob globSync")
_JS_CHANGE_FILES = _names(
    "writeFile writeFileSync appendFile appendFileSync createWriteStream unlink unlinkSync rm"
    " rmSync"
    " rename renameSync truncate truncateSync copyFile copyFileSync"
)
_JS_ENCRYPT = _names("createCipheriv createCipher publicEncrypt CryptoJS")

# Dosya yazan kodda bu yollar, kendini sisteme yerleştirme veya program bırakma belirtisidir.
_RISKY_TARGET = re.compile(
    r"system32|\\windows\\|start menu|startup|autorun|currentversion|authorized_keys|crontab"
    r"|\.(?:exe(?!cut)|dll|scr(?!ipt)|bat(?!ch)|cmd|vbs|ps1|lnk|hta)",
    re.I,
)
_HIDDEN_TEXT = re.compile(r"[A-Za-z0-9+/=_-]{400,}|(?:\\x[0-9a-fA-F]{2}){60,}")
_HIDDEN_BYTES = 1024
_HIDDEN_ENTROPY = 6.8


def _combined_risk(*, lists: bool, changes: bool, network: bool, encrypts: bool) -> bool:
    """Tek tek olağan, birlikte fidye yazılımı veya veri hırsızlığı davranışı olan işlemler."""
    return (
        (lists and changes) or (network and (lists or changes)) or (encrypts and (lists or changes))
    )


def _hidden_data(data: bytes) -> bool:
    if len(data) < _HIDDEN_BYTES:
        return False
    total = len(data)
    entropy = -sum(n / total * math.log2(n / total) for n in Counter(data).values())
    return entropy > _HIDDEN_ENTROPY


# --------------------------------------------------------------------------- Python kaynağı


def is_clean_python(data: bytes) -> bool:
    if len(data) > MAX_CODE_BYTES:
        return False
    try:
        tree = ast.parse(data)  # yalnızca ayrıştırır, çalıştırmaz
        nodes = list(ast.walk(tree))
    except (SyntaxError, ValueError, RecursionError, MemoryError):
        return False
    names: set[str] = set()
    strings: list[str] = []
    for node in nodes:
        match node:
            case ast.Import(names=aliases):
                for a in aliases:
                    names.update(a.name.split("."))
            case ast.ImportFrom(module=module, names=aliases):
                names.update((module or "").split("."))
                names.update(a.name for a in aliases)
            case ast.Attribute(attr=attr):
                names.add(attr)
            case ast.Name(id=name):
                names.add(name)
            case ast.Constant(value=str(value)):
                strings.append(value)
            case ast.Constant(value=bytes(value)):
                if _hidden_data(value):
                    return False
                strings.append(value.decode("latin-1"))
    if names & _NEVER or _reaches_hidden_names(nodes):
        return False
    # ``getattr(os, "system")`` gibi adla erişim de aynı kurallara girer.
    named = {s for s in strings if s.isidentifier()}
    if named & _NEVER and "getattr" in names:
        return False
    if any(_HIDDEN_TEXT.search(s) for s in strings):
        return False
    changes = bool(names & _CHANGE_FILES) or _opens_for_writing(nodes)
    if changes and any(_RISKY_TARGET.search(s) for s in strings):
        return False
    return not _combined_risk(
        lists=bool(names & _LIST_FILES),
        changes=changes,
        network=bool(names & _NETWORK),
        encrypts=bool(names & _ENCRYPT),
    )


def _reaches_hidden_names(nodes: list[ast.AST]) -> bool:
    """İşlevin adını çalışırken birleştirip çağırma yolları (``getattr(os, a + b)`` gibi)."""
    modules = {
        (a.asname or a.name).split(".")[0]
        for n in nodes
        if isinstance(n, ast.Import)
        for a in n.names
    }
    modules |= {
        a.asname or a.name
        for n in nodes
        if isinstance(n, ast.ImportFrom)
        for a in n.names
        if a.name == "path" or a.name in sys.stdlib_module_names
    }
    owners = {
        id(n.value) for n in nodes if isinstance(n, ast.Attribute) and n.attr not in {"__dict__"}
    }
    for node in nodes:
        match node:
            # Modülün kendisi bir değere atanıyor veya bir işleve veriliyor
            case ast.Name(id=name, ctx=ast.Load()) if name in modules and id(node) not in owners:
                return True
            case ast.Name(id="compile" | "globals" | "locals"):
                return True
            case ast.Attribute(value=ast.Name(id="sys"), attr="modules"):
                return True
            case ast.ImportFrom(module="sys", names=aliases) if any(
                a.name == "modules" for a in aliases
            ):
                return True
            case ast.Call(func=ast.Name(id="getattr"), args=[ast.Attribute(), key, *_]) if (
                not isinstance(key, ast.Constant)
            ):
                return True
    return False


def _opens_for_writing(nodes: list[ast.AST]) -> bool:
    """``open`` yalnızca okuma için mi kullanılıyor? Kip açıkça yazılmamışsa yazma sayılır."""
    called: set[int] = set()
    for node in nodes:
        if not isinstance(node, ast.Call):
            continue
        match node.func:
            case ast.Name(id="open"):
                position = 1
            case ast.Attribute(value=ast.Name(id="io" | "codecs" | "gzip" | "bz2"), attr="open"):
                position = 1
            case ast.Attribute(attr="open"):
                position = 0
            case ast.Attribute(attr="replace") if len(node.args) == 1:
                return True  # Path.replace; metindeki replace iki değer alır
            case ast.Attribute(value=ast.Name(id="os"), attr="replace"):
                return True
            case _:
                continue
        called.add(id(node.func))
        if any(isinstance(a, ast.Starred) for a in node.args):
            return True
        modes = [k.value for k in node.keywords if k.arg == "mode"]
        if any(k.arg is None for k in node.keywords):
            return True
        modes += node.args[position : position + 1]
        for mode in modes:
            if not (isinstance(mode, ast.Constant) and isinstance(mode.value, str)):
                return True
            if _WRITE_MODE.search(mode.value):
                return True
    return any(isinstance(n, ast.Name) and n.id == "open" and id(n) not in called for n in nodes)


# --------------------------------------------------------------------------- derlenmiş Python

_PYC_CODE = (0x63, 0xE3)  # marshal kod nesnesi
_MAX_NAME = 80
_DOTTED_NAME = re.compile(rb"[A-Za-z_][\w.]*")
# Kısa metinde uzunluk 1 bayt, uzun metinde 4 bayttır.
_MARSHAL_TEXT = re.compile(
    rb"[zZ\xfa\xda](?=(.))|[aAut\xe1\xc1\xf5\xf4](?=(.{4}))",
    re.S,
)


def _is_compiled_python(data: bytes) -> bool:
    return len(data) > 16 and data[2:4] == b"\r\n" and data[16] in _PYC_CODE


def is_clean_compiled_python(data: bytes) -> bool:
    """Derlenmiş dosyadaki bütün ad ve metinlere bakar; dosya yüklenmez.

    Kaynaktaki kadar ayrıntı yoktur: ``open`` hangi kiple çağrılmış bilinmez. Bu yüzden burada
    kurallar daha sıkıdır.
    """
    if len(data) > MAX_CODE_BYTES or not _is_compiled_python(data):
        return False
    names = set(_marshal_names(data))
    if names & _NEVER or ("compile" in names and "re" not in names):
        return False
    if {"modules", "sys"} <= names or names & {"globals", "locals"}:
        return False
    text = data.decode("latin-1")
    if _HIDDEN_TEXT.search(text):
        return False
    # Gizlenmiş kod taşıyan dosyanın bir bölümü rastgele veriye benzer.
    if any(_hidden_data(data[i : i + 4096]) for i in range(16, len(data), 4096)):
        return False
    changes = bool(names & (_CHANGE_FILES | {"open"}))
    if changes and _RISKY_TARGET.search(text):
        return False
    return not _combined_risk(
        lists=bool(names & _LIST_FILES),
        changes=changes,
        network=bool(names & _NETWORK),
        encrypts=bool(names & _ENCRYPT),
    )


def _marshal_names(data: bytes) -> Iterator[str]:
    """marshal biçimindeki adlar: tür baytı, uzunluk, içerik. Yanlış eşleşme zararsızdır."""
    for m in _MARSHAL_TEXT.finditer(data):
        short, long = m.groups()
        size = short[0] if short else int.from_bytes(long, "little")
        start = m.end() + (1 if short else 4)
        raw = data[start : start + min(size, _MAX_NAME)]
        if len(raw) == size and _DOTTED_NAME.fullmatch(raw):
            yield from raw.decode("ascii").split(".")


# --------------------------------------------------------------------------- JavaScript modülü

# Satır sonu sayılan bütün karakterler: yoksa kod, yorum satırının içine saklanabilir.
_JS_SKIP = re.compile(
    r"\s+|//[^\n\r\u2028\u2029]*|/\*.*?\*/|(['\"])use (?:strict|client|server)\1\s*;?",
    re.S,
)
_JS_MODULE = re.compile(r"(?:import\s*[\w{*'\"]|export\s+[\w{*])")
_JS_COMPUTED = re.compile(r"\b(?:globalThis|global|window|self|this|process|require)\s*\[")


def is_clean_js_module(text: str) -> bool:
    """``import``/``export`` ile başlayan modern JavaScript.

    Windows bir ``.js`` dosyasını çift tıklamayla eski betik motorunda açar ve o motor bu sözcükleri
    tanımadığı için dosyanın tamamını reddeder. Zararlı ``.js`` ekleri bu yüzden böyle başlayamaz.
    """
    if len(text) > MAX_CODE_BYTES or "@cc_on" in text or re.search(r"/[*/]@(?:if|set)\b", text):
        return False
    pos = 0
    while m := _JS_SKIP.match(text, pos):
        pos = m.end()
    if not _JS_MODULE.match(text, pos) or _JS_COMPUTED.search(text) or _HIDDEN_TEXT.search(text):
        return False
    names = set(re.findall(r"[A-Za-z_$][\w$]*", text))
    if names & _JS_NEVER:
        return False
    changes = bool(names & _JS_CHANGE_FILES)
    if changes and _RISKY_TARGET.search(text):
        return False
    return not _combined_risk(
        lists=bool(names & _JS_LIST_FILES),
        changes=changes,
        network=False,  # tarayıcı kodunda ağ isteği olağandır
        encrypts=bool(names & _JS_ENCRYPT),
    )
