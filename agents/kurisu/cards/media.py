"""Mídia dos cards (áudio, imagem, fonte) e geração de áudio neural (TTS).

Regras de segurança, nesta ordem:

1. O tipo vem dos **primeiros bytes** do arquivo (magic bytes), nunca do ``Content-Type`` do cliente.
2. O nome do arquivo é validado contra *path traversal* (``/``, ``\\``, ``..``, NUL, controle).
3. SVG só entra **sanitizado**: sem ``<script>``, ``on*``, ``foreignObject``, ``javascript:`` nem ``href`` externo.
4. Tamanho máximo de 20 MB.
5. O objeto vai para o GCS (``KURISU_ATTACHMENTS_BUCKET``, nunca o bucket de backup) **antes** do ``INSERT`` em
   ``anki_media``: se o upload falha, nenhuma linha é criada; e uma linha nunca aponta para objeto inexistente.

O armazenamento é injetável (:class:`MediaStorage`), então os testes rodam sem rede.

Usage:
    >>> from agents.kurisu.cards import media
    >>> media.sniff(b"\\x89PNG\\r\\n\\x1a\\n" + b"0" * 20)[0]
    '.png'
    >>> media.safe_filename("../etc/passwd")
    Traceback (most recent call last):
    ...
    ValueError: Nome de arquivo inválido.
"""

from __future__ import annotations

import asyncio
import concurrent.futures
import hashlib
import logging
import os
import re
import threading
import html
import xml.etree.ElementTree as ET
from xml.parsers import expat
from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Any, Iterator, Mapping, Protocol
from urllib.parse import quote, unquote

from agents.kurisu.cards import templates
from agents.kurisu.cards import schema as cards_schema

logger = logging.getLogger(__name__)

MAX_BYTES = 20 * 1024 * 1024  # 20 MB por arquivo (contrato)
MEDIA_URL_PREFIX = "/api/kurisu/cards/media/"  # rota autenticada que serve a mídia
GCS_PREFIX = "cards/media/"  # cards/media/<sha[:2]>/<sha><ext>
MAX_FILENAME = 255
MAX_TTS_CHARS = 600  # limite de texto por áudio gerado
STORAGE_UNAVAILABLE = "O armazenamento de mídia não está disponível agora. Tente de novo mais tarde."

# extensão → (mime, tipo). Fica aqui um só lugar com tudo que o módulo aceita.
TYPES: dict[str, tuple[str, str]] = {
    ".mp3": ("audio/mpeg", "audio"),
    ".ogg": ("audio/ogg", "audio"),
    ".opus": ("audio/ogg", "audio"),
    ".wav": ("audio/wav", "audio"),
    ".m4a": ("audio/mp4", "audio"),
    ".png": ("image/png", "image"),
    ".jpg": ("image/jpeg", "image"),
    ".webp": ("image/webp", "image"),
    ".gif": ("image/gif", "image"),
    ".avif": ("image/avif", "image"),
    ".svg": ("image/svg+xml", "image"),
    ".woff2": ("font/woff2", "font"),
    ".woff": ("font/woff", "font"),
    ".ttf": ("font/ttf", "font"),
    ".otf": ("font/otf", "font"),
}
# Extensões escritas de outro jeito que apontam para o mesmo formato.
_EXT_ALIASES = {".jpeg": ".jpg", ".jpe": ".jpg", ".oga": ".ogg", ".mp4": ".m4a", ".aac": ".m4a"}
# Marcas ISO-BMFF que identificam áudio .m4a (as de imagem são avif/avis).
_M4A_BRANDS = (b"M4A ", b"M4B ", b"M4P ", b"mp42", b"mp41", b"isom", b"iso2", b"dash")

DEFAULT_VOICES: dict[str, str] = {
    "ja": "ja-JP-NanamiNeural",
    "en": "en-US-AriaNeural",
    "pt": "pt-BR-FranciscaNeural",
}


# ── tipo, nome e sanitização (puro) ───────────────────────────────────────────────────────────────────────────


def safe_filename(name: Any) -> str:
    """Valida o nome de um arquivo de mídia (anti *path traversal*) e o devolve inalterado.

    Args:
        name: Nome informado (de um pacote ``.apkg``, de um upload ou da URL).

    Returns:
        O mesmo nome, se for seguro.

    Raises:
        ValueError: Se estiver vazio, for grande demais ou tiver ``/``, ``\\``, ``..``, NUL ou controle.

    Example:
        >>> safe_filename("_fonte.woff2")
        '_fonte.woff2'
    """
    text = name if isinstance(name, str) else ""
    bad = (
        not text.strip()
        or text != text.strip()
        or len(text) > MAX_FILENAME
        or "/" in text
        or "\\" in text
        or ".." in text
        or any(ord(ch) < 32 or ord(ch) == 127 for ch in text)  # inclui NUL
        or text in (".", "..")
    )
    if bad:
        raise ValueError("Nome de arquivo inválido.")
    return text


def _ext_of(name: str) -> str:
    """Extensão normalizada (minúscula, com apelidos resolvidos)."""
    ext = os.path.splitext(name)[1].lower()
    return _EXT_ALIASES.get(ext, ext)


def sniff(data: bytes) -> tuple[str, str, str] | None:
    """Detecta o tipo pelos primeiros bytes.

    Args:
        data: Conteúdo do arquivo.

    Returns:
        ``(extensão, mime, tipo)`` ou ``None`` se não for um formato aceito.
    """
    head = data[:64]
    ext: str | None = None
    if head.startswith(b"\x89PNG\r\n\x1a\n"):
        ext = ".png"
    elif head.startswith(b"\xff\xd8\xff"):
        ext = ".jpg"
    elif head.startswith((b"GIF87a", b"GIF89a")):
        ext = ".gif"
    elif head[:4] == b"RIFF" and head[8:12] == b"WEBP":
        ext = ".webp"
    elif head[:4] == b"RIFF" and head[8:12] == b"WAVE":
        ext = ".wav"
    elif head[4:8] == b"ftyp" and head[8:12] in (b"avif", b"avis"):
        ext = ".avif"
    elif head[4:8] == b"ftyp" and head[8:12] in _M4A_BRANDS:
        ext = ".m4a"
    elif head.startswith(b"OggS"):
        ext = ".opus" if b"OpusHead" in data[:128] else ".ogg"
    elif _is_mp3(data):
        ext = ".mp3"
    elif head.startswith(b"wOF2"):
        ext = ".woff2"
    elif head.startswith(b"wOFF"):
        ext = ".woff"
    elif head.startswith((b"\x00\x01\x00\x00", b"true")):
        ext = ".ttf"
    elif head.startswith(b"OTTO"):
        ext = ".otf"
    elif _looks_like_svg(data):
        ext = ".svg"
    if ext is None:
        return None
    mime, kind = TYPES[ext]
    return ext, mime, kind


# Tabelas de taxa de bits (kbps) por versão/camada e de amostragem (Hz) por versão do MPEG.
_BITRATES = {
    ("1", 1): [0, 32, 64, 96, 128, 160, 192, 224, 256, 288, 320, 352, 384, 416, 448],
    ("1", 2): [0, 32, 48, 56, 64, 80, 96, 112, 128, 160, 192, 224, 256, 320, 384],
    ("1", 3): [0, 32, 40, 48, 56, 64, 80, 96, 112, 128, 160, 192, 224, 256, 320],
    ("2", 1): [0, 32, 48, 56, 64, 80, 96, 112, 128, 144, 160, 176, 192, 224, 256],
    ("2", 2): [0, 8, 16, 24, 32, 40, 48, 56, 64, 80, 96, 112, 128, 144, 160],
    ("2", 3): [0, 8, 16, 24, 32, 40, 48, 56, 64, 80, 96, 112, 128, 144, 160],
}
_SAMPLE_RATES = {"1": [44100, 48000, 32000], "2": [22050, 24000, 16000], "2.5": [11025, 12000, 8000]}


def _mpeg_frame_length(data: bytes, pos: int) -> int | None:
    """Tamanho em bytes do frame MPEG que começa em ``pos`` (``None`` se o cabeçalho for inválido).

    Usa versão, camada, taxa de bits, taxa de amostragem e *padding* do cabeçalho de 4 bytes.
    """
    if pos < 0 or pos + 4 > len(data):
        return None
    b1, b2 = data[pos + 1], data[pos + 2]
    if data[pos] != 0xFF or (b1 & 0xE0) != 0xE0:
        return None
    version = {3: "1", 2: "2", 0: "2.5"}.get((b1 >> 3) & 3)
    layer = {3: 1, 2: 2, 1: 3}.get((b1 >> 1) & 3)
    bitrate_index, rate_index = b2 >> 4, (b2 >> 2) & 3
    if version is None or layer is None or bitrate_index in (0, 15) or rate_index == 3:
        return None  # versão/camada reservadas, taxa livre ou inválida, amostragem reservada
    bitrate = _BITRATES[("1" if version == "1" else "2", layer)][bitrate_index] * 1000
    rate = _SAMPLE_RATES[version][rate_index]
    padding = (b2 >> 1) & 1
    if layer == 1:
        return (12 * bitrate // rate + padding) * 4
    if layer == 3 and version != "1":
        return 72 * bitrate // rate + padding
    return 144 * bitrate // rate + padding


def _valid_mpeg_frame(data: bytes, pos: int) -> bool:
    """``True`` se em ``pos`` há um frame MPEG de áudio COMPLETO (cabeçalho válido e todos os bytes do frame presentes)."""
    length = _mpeg_frame_length(data, pos)
    return length is not None and length >= 4 and pos + length <= len(data)


def _is_mp3(data: bytes) -> bool:
    """MP3 de verdade: frame MPEG válido no início OU logo depois da tag ID3v2 (tamanho *synchsafe*).

    Uma tag ID3 truncada ou sem nenhum frame depois dela NÃO é aceita.
    """
    if data[:3] == b"ID3":
        if len(data) < 10 or any(b & 0x80 for b in data[6:10]):
            return False
        size = (data[6] << 21) | (data[7] << 14) | (data[8] << 7) | data[9]
        footer = 10 if data[5] & 0x10 else 0
        return _valid_mpeg_frame(data, 10 + size + footer)
    return _valid_mpeg_frame(data, 0)


def _looks_like_svg(data: bytes) -> bool:
    """SVG é texto: começa (depois de BOM/espaços) com ``<?xml`` ou ``<svg``."""
    start = data[:512].lstrip(b"\xef\xbb\xbf \t\r\n").lower()
    return start.startswith((b"<svg", b"<?xml")) and b"<svg" in data[:4096].lower()


_SVG_NS = "http://www.w3.org/2000/svg"
_XLINK_NS = "http://www.w3.org/1999/xlink"
# Só elementos de DESENHO passam; qualquer outro (script, foreignObject, use, image, style, animate...) é descartado.
_SVG_ELEMENTS = frozenset({"svg", "g", "path", "rect", "circle", "ellipse", "line", "polyline", "polygon", "text",
                           "tspan", "defs", "title", "desc"})
# Elementos que podem ter texto (o texto dos demais é ignorado).
_SVG_TEXT_ELEMENTS = frozenset({"text", "tspan", "title", "desc"})
# Atributos permitidos (geometria e apresentação simples). Nada de href, on*, style ou namespaces estranhos.
_SVG_ATTRS = frozenset({
    "id", "class", "d", "x", "y", "cx", "cy", "r", "rx", "ry", "x1", "y1", "x2", "y2", "dx", "dy", "points", "width",
    "height", "viewbox", "preserveaspectratio", "transform", "version", "fill", "stroke", "stroke-width", "opacity",
    "fill-opacity", "stroke-opacity", "stroke-linecap", "stroke-linejoin", "stroke-dasharray", "stroke-dashoffset",
    "stroke-miterlimit", "fill-rule", "clip-rule", "font-size", "font-family", "font-weight", "font-style",
    "text-anchor", "dominant-baseline", "visibility", "display", "xml:space",
})
MAX_SVG_DEPTH = 32  # níveis de aninhamento
MAX_SVG_NODES = 5000  # total de elementos
# Valor de atributo: sem escapes CSS, sem esquemas executáveis, sem url() que não seja âncora interna (#id).
_SVG_BAD_VALUE = re.compile(r"[\\<>]|javascript:|vbscript:|data:|expression|@import|&#", re.IGNORECASE)
_SVG_URL = re.compile(r"url\(([^)]*)\)", re.IGNORECASE)
_SVG_DOCTYPE = re.compile(rb"<!\s*(doctype|entity)", re.IGNORECASE)


def _svg_value_ok(value: str) -> bool:
    """Valor de atributo seguro: sem código/escape e com ``url()`` só para âncoras internas (``url(#id)``)."""
    if _SVG_BAD_VALUE.search(value):
        return False
    return all(re.fullmatch(r"\s*['\"]?#[\w.\-]+['\"]?\s*", ref) for ref in _SVG_URL.findall(value))


def sanitize_svg(data: bytes) -> bytes:
    """Sanitiza um SVG por **lista de permissão** (Image Occlusion) ou o rejeita.

    O XML é lido pelo *expat* com ``<!DOCTYPE>``, ``<!ENTITY>`` e instruções de processamento (``<?...?>``)
    recusados (XXE, "billion laughs"). Durante a leitura monta-se uma árvore NOVA só com elementos de desenho e
    atributos permitidos: ``script``, ``foreignObject``, ``use``, ``image``, ``style``, ``href``, ``on*`` e
    ``style=`` simplesmente não existem no resultado. Há teto de profundidade e de quantidade de nós.

    Args:
        data: Bytes do SVG.

    Returns:
        O SVG limpo, serializado.

    Raises:
        ValueError: Se não for um SVG válido, usar DOCTYPE/ENTITY/PI ou passar dos limites de profundidade/nós.
    """
    if _SVG_DOCTYPE.search(data):
        raise ValueError("SVG com DOCTYPE/ENTITY não é aceito.")

    def refuse(*_args: Any) -> None:
        raise ValueError("SVG com DOCTYPE/ENTITY/instruções não é aceito.")

    parser = expat.ParserCreate(namespace_separator=" ")
    parser.buffer_text = True
    # Defesa em profundidade: mesmo em UTF-16 (que escapa da busca por bytes), o expat avisa antes de expandir.
    parser.StartDoctypeDeclHandler = refuse
    parser.EntityDeclHandler = refuse
    parser.ProcessingInstructionHandler = refuse

    stack: list[ET.Element | None] = []  # None = elemento descartado (e tudo o que há dentro dele)
    state: dict[str, Any] = {"root": None, "nodes": 0}

    def start(name: str, attrs: dict[str, str]) -> None:
        state["nodes"] += 1
        if state["nodes"] > MAX_SVG_NODES or len(stack) >= MAX_SVG_DEPTH:
            raise ValueError("SVG complexo demais.")
        uri, _, local = name.rpartition(" ")
        local = local.lower() if not uri or uri == _SVG_NS else ""
        first = not stack and state["root"] is None
        if first and local != "svg":
            raise ValueError("O arquivo não é um SVG.")
        parent = stack[-1] if stack else None
        if local not in _SVG_ELEMENTS or (stack and parent is None):
            stack.append(None)
            return
        element = ET.Element(f"{{{_SVG_NS}}}{local}")
        for attr, value in attrs.items():
            key = attr.lower()
            if key in _SVG_ATTRS and _svg_value_ok(value):
                element.set(key if key != "viewbox" else "viewBox", value.strip())
        if parent is not None:
            parent.append(element)
        else:
            state["root"] = element
        stack.append(element)

    def end(_name: str) -> None:
        stack.pop()

    def text(chunk: str) -> None:
        current = stack[-1] if stack else None
        if current is not None and _local_name(current) in _SVG_TEXT_ELEMENTS and chunk.strip():
            if len(current):
                current[-1].tail = (current[-1].tail or "") + chunk
            else:
                current.text = (current.text or "") + chunk

    parser.StartElementHandler = start
    parser.EndElementHandler = end
    parser.CharacterDataHandler = text
    try:
        parser.Parse(data, True)
    except expat.ExpatError:
        raise ValueError("SVG inválido.") from None
    if state["root"] is None:
        raise ValueError("O arquivo não é um SVG.")
    ET.register_namespace("", _SVG_NS)
    return ET.tostring(state["root"], encoding="utf-8", xml_declaration=False)


def _local_name(element: ET.Element) -> str:
    """Nome local de um elemento com namespace (``{ns}nome`` → ``nome``)."""
    return element.tag.rsplit("}", 1)[-1]


# ── armazenamento (injetável) ─────────────────────────────────────────────────────────────────────────────────


class MediaStorage(Protocol):
    """Contrato mínimo do armazenamento de objetos (GCS em produção, memória nos testes)."""

    def put(self, key: str, data: bytes, content_type: str) -> None:
        """Grava o objeto SEM sobrescrever: se a chave já existe (mesmo SHA-256), nada muda e não é erro."""

    def get(self, key: str) -> bytes:
        """Lê o objeto; levanta ``KeyError`` se não existir."""


class MemoryStorage:
    """Armazenamento em memória para testes (sem rede)."""

    def __init__(self) -> None:
        """Começa vazio; ``objects`` mapeia chave → bytes e ``puts`` conta os envios."""
        self.objects: dict[str, bytes] = {}
        self.puts = 0
        self._lock = threading.Lock()

    def put(self, key: str, data: bytes, content_type: str) -> None:
        """Guarda o objeto na memória; chave já existente não é sobrescrita (como ``if_generation_match=0``)."""
        with self._lock:
            if key in self.objects:
                return
            self.objects[key] = data
            self.puts += 1

    def get(self, key: str) -> bytes:
        """Devolve o objeto ou levanta ``KeyError``."""
        return self.objects[key]


class GcsStorage:
    """Bucket ``KURISU_ATTACHMENTS_BUCKET`` (o mesmo dos anexos do Caderno; sem lifecycle de expiração)."""

    def _bucket(self) -> Any:
        """Reaproveita a montagem do cliente do Caderno (credenciais, projeto e nome do bucket)."""
        from agents.kurisu.notes import attachments  # noqa: PLC0415 — só quando há mídia

        return attachments._bucket()  # noqa: SLF001

    def put(self, key: str, data: bytes, content_type: str) -> None:
        """Envia o objeto só se ele ainda não existe (``if_generation_match=0``); 412 = já existia, sem erro."""
        try:
            self._bucket().blob(key).upload_from_string(data, content_type=content_type, if_generation_match=0)
        except Exception as exc:  # noqa: BLE001 — só o 412 (PreconditionFailed) é dedup; o resto sobe
            if getattr(exc, "code", None) != 412 and type(exc).__name__ != "PreconditionFailed":
                raise
            logger.debug("Cards: objeto %s já existia no bucket; upload dispensado.", key)

    def get(self, key: str) -> bytes:
        """Baixa o objeto do GCS (``KeyError`` se não existir)."""
        blob = self._bucket().blob(key)
        if not blob.exists():
            raise KeyError(key)
        return blob.download_as_bytes()


_storage: MediaStorage | None = None


def get_storage() -> MediaStorage:
    """Armazenamento padrão do processo (GCS, criado sob demanda)."""
    global _storage  # noqa: PLW0603 — singleton preguiçoso
    if _storage is None:
        _storage = GcsStorage()
    return _storage


def set_storage(storage: MediaStorage | None) -> None:
    """Troca o armazenamento padrão (testes injetam :class:`MemoryStorage`; ``None`` volta ao GCS)."""
    global _storage  # noqa: PLW0603
    _storage = storage


# ── preparo → upload → registro ──────────────────────────────────────────────────────────────────────────────


@dataclass(frozen=True)
class PreparedMedia:
    """Arquivo já validado, pronto para subir e registrar.

    Attributes:
        filename: Nome (como aparece nos campos das notas).
        data: Bytes finais (SVG já sanitizado).
        sha256: Hash hexadecimal dos bytes finais.
        ext: Extensão detectada pelo conteúdo.
        mime: Tipo MIME.
        kind: ``audio``, ``image`` ou ``font``.
        gcs_key: Chave do objeto no bucket.
        size: Tamanho em bytes (continua valendo depois de :meth:`slim`).
    """

    filename: str
    data: bytes
    sha256: str
    ext: str
    mime: str
    kind: str
    gcs_key: str
    size: int = 0

    def slim(self) -> "PreparedMedia":
        """Cópia sem os bytes (só metadados), para não segurar a mídia na memória depois do envio."""
        return PreparedMedia(self.filename, b"", self.sha256, self.ext, self.mime, self.kind, self.gcs_key, self.size)


def gcs_key(sha: str, ext: str) -> str:
    """Chave do objeto: ``cards/media/<sha[:2]>/<sha><ext>`` (sharding por prefixo do hash)."""
    return f"{GCS_PREFIX}{sha[:2]}/{sha}{ext}"


def prepare(data: bytes, filename: str) -> PreparedMedia:
    """Valida nome, tamanho e conteúdo (magic bytes) e devolve o arquivo pronto.

    Raises:
        ValueError: Em qualquer violação (mensagem em português, segura para mostrar ao usuário).
    """
    name = safe_filename(filename)
    if not data:
        raise ValueError("O arquivo está vazio.")
    if len(data) > MAX_BYTES:
        raise ValueError(f"O arquivo passa do limite de {MAX_BYTES // (1024 * 1024)} MB.")
    detected = sniff(data)
    if detected is None:
        raise ValueError("Tipo de arquivo não aceito (áudio, imagem ou fonte).")
    ext, mime, kind = detected
    declared = _ext_of(name)
    # A extensão do nome precisa combinar com o conteúdo: evita ".png" que na verdade é outra coisa.
    if declared and declared in TYPES and declared != ext and not (declared in (".ogg", ".opus") and ext in (".ogg", ".opus")):
        raise ValueError("A extensão do arquivo não combina com o conteúdo.")
    if ext == ".svg":
        data = sanitize_svg(data)
    sha = hashlib.sha256(data).hexdigest()
    return PreparedMedia(name, data, sha, ext, mime, kind, gcs_key(sha, ext), len(data))


def already_stored(shas: Any) -> set[str]:
    """Quais ``sha256`` já têm linha em ``anki_media`` (logo, o objeto já está no bucket e não precisa subir de novo).

    Vale porque o upload sempre acontece ANTES do ``INSERT``: uma linha só existe se o objeto foi enviado.
    """
    from agents.kurisu.cards import tools  # noqa: PLC0415 — evita ciclo de import

    wanted = sorted(set(shas))
    if not wanted:
        return set()
    with tools._cursor() as cur:  # noqa: SLF001
        cur.execute("SELECT DISTINCT sha256 FROM anki_media WHERE sha256 = ANY(%s)", (wanted,))
        return {r["sha256"] for r in cur.fetchall()}


def upload(prepared: PreparedMedia, storage: MediaStorage | None = None, *, known: set[str] | None = None) -> bool:
    """Envia o objeto ao armazenamento. Deve rodar SEMPRE antes do ``INSERT`` em ``anki_media``.

    Args:
        prepared: Arquivo já validado.
        storage: Armazenamento (padrão: GCS).
        known: ``sha256`` que já existem no catálogo; se o do arquivo está aqui, nada é reenviado.

    Returns:
        ``True`` se enviou, ``False`` se pulou por já existir.
    """
    if known is not None and prepared.sha256 in known:
        return False
    (storage or get_storage()).put(prepared.gcs_key, prepared.data, prepared.mime)
    return True


def _candidate_names(filename: str, sha: str) -> Iterator[str]:
    """Nomes que uma mídia pode receber: o original, ``stem_<sha8>``, ``stem_<sha16>`` e ``stem_<sha16>_2..9``."""
    stem, ext = os.path.splitext(filename)

    def fit(suffix: str) -> str | None:
        """Junta ``stem + suffix + ext`` cabendo em ``MAX_FILENAME`` e válido para ``safe_filename`` (``None`` se não der)."""
        # O corte pode expor espaço/ponto no fim da extensão ou do stem: são removidos (extensão só de "." some).
        safe_ext = ext[:max(0, MAX_FILENAME - len(suffix) - 1)].rstrip(" .")
        room = max(1, MAX_FILENAME - len(suffix) - len(safe_ext))
        candidate = f"{stem[:room].rstrip(' .') or 'm'}{suffix}{safe_ext}"
        try:
            return safe_filename(candidate)
        except ValueError:
            return None

    yield filename
    suffixes = [f"_{sha[:8]}", f"_{sha[:16]}", *(f"_{sha[:16]}_{n}" for n in range(2, 10))]
    for suffix in suffixes:
        candidate = fit(suffix)
        if candidate is not None:
            yield candidate


def register(cur: Any, prepared: PreparedMedia, source: str = "import", *, rename_on_conflict: bool = False) -> dict:
    """Cria (ou reaproveita) a linha de ``anki_media`` para um arquivo já enviado.

    Cada nome candidato é decidido pelo SHA-256 COMPLETO: linha com o mesmo hash é reaproveitada; com hash
    diferente o nome está ocupado. Uma corrida no ``INSERT`` (outra transação tomou o nome) é relida e decidida
    do mesmo jeito.

    Args:
        cur: Cursor aberto numa transação.
        prepared: Arquivo preparado e já enviado.
        source: ``import``, ``upload``, ``tts`` ou ``recording``.
        rename_on_conflict: Nome ocupado por outro conteúdo? ``True`` tenta o próximo nome livre
            (``stem_<sha8>``, ``stem_<sha16>``, sufixo numérico); ``False`` devolve ``conflict`` sem tocar em nada.

    Returns:
        ``{"status": "ok" | "conflict", "media": {...}, "reused": bool}``. ``conflict`` só sai quando nenhum
        nome serviu (``media`` é a linha que ocupa o nome original).
    """
    original: dict | None = None
    for filename in _candidate_names(prepared.filename, prepared.sha256):
        # Arquivo órfão (sem nota) sendo reenviado: a carência da limpeza recomeça, para ele não ser removido
        # antes de a pessoa ligá-lo a uma nota. Vem antes do SELECT para travar a linha contra a limpeza.
        cur.execute(
            "UPDATE anki_media m SET created_at = NOW() WHERE filename = %s AND sha256 = %s"
            " AND NOT EXISTS (SELECT 1 FROM anki_note_media l WHERE l.media_id = m.id) RETURNING *",
            (filename, prepared.sha256),
        )
        renewed = cur.fetchone()
        if renewed:
            return {"status": "ok", "media": dict(renewed), "reused": True}
        cur.execute("SELECT * FROM anki_media WHERE filename = %s", (filename,))
        row = cur.fetchone()
        if row is None:
            cur.execute(
                """
                INSERT INTO anki_media (filename, sha256, mime_type, size_bytes, gcs_key, kind, source)
                VALUES (%s, %s, %s, %s, %s, %s, %s)
                ON CONFLICT (filename) DO NOTHING RETURNING *
                """,
                (filename, prepared.sha256, prepared.mime, prepared.size or len(prepared.data), prepared.gcs_key,
                 prepared.kind, source),
            )
            created = cur.fetchone()
            if created:
                return {"status": "ok", "media": dict(created), "reused": False}
            # Outra transação tomou o nome entre o SELECT e o INSERT: relê e decide pelo SHA completo.
            cur.execute("SELECT * FROM anki_media WHERE filename = %s", (filename,))
            row = cur.fetchone()
        if row["sha256"] == prepared.sha256:
            return {"status": "ok", "media": dict(row), "reused": True}
        original = original or dict(row)
        if not rename_on_conflict:
            break
    return {"status": "conflict", "media": original, "reused": False}


def store_media(data: bytes, filename: str, source: str = "upload", storage: MediaStorage | None = None) -> dict:
    """Guarda uma mídia: valida → sobe ao GCS → registra no banco (nessa ordem).

    Args:
        data: Conteúdo do arquivo.
        filename: Nome desejado.
        source: Origem (``upload``, ``tts``...).
        storage: Armazenamento (padrão: GCS).

    Returns:
        ``{"status": "ok", "media": {...}, "reused": bool}`` ou ``{"status": "error", "message"}``.
    """
    from agents.kurisu.cards import tools  # noqa: PLC0415 — evita ciclo de import

    try:
        prepared = prepare(data, filename)
    except ValueError as exc:
        return tools._err(str(exc))  # noqa: SLF001
    try:
        # 1º o objeto: se falhar, nenhuma linha é criada. Conteúdo já catalogado não é reenviado.
        upload(prepared, storage, known=already_stored([prepared.sha256]))
    except cards_schema.SchemaLockTimeout:
        # Banco travado não é "armazenamento fora do ar": quem chama precisa responder 503 e tentar depois.
        raise
    except RuntimeError:
        logger.warning("Cards: armazenamento de mídia indisponível.", exc_info=True)
        return tools._err(STORAGE_UNAVAILABLE)  # noqa: SLF001
    except Exception:  # noqa: BLE001 — rede/credencial do GCS
        logger.warning("Cards: falha ao enviar mídia ao GCS.", exc_info=True)
        return tools._err("Não foi possível guardar a mídia agora. Tente de novo.")  # noqa: SLF001
    with tools._cursor() as cur:  # noqa: SLF001
        result = register(cur, prepared, source, rename_on_conflict=True)
    if result["status"] != "ok":
        return tools._err("Já existe uma mídia com esse nome e outro conteúdo.", "conflict")  # noqa: SLF001
    return {"status": "ok", "media": tools._ser(result["media"]), "reused": result["reused"]}  # noqa: SLF001


def read_media(filename: str, storage: MediaStorage | None = None) -> dict:
    """Lê uma mídia pelo nome: ``{"status": "ok", "media": {...}, "data": bytes}`` ou erro/``not_found``."""
    from agents.kurisu.cards import tools  # noqa: PLC0415

    try:
        name = safe_filename(filename)
    except ValueError as exc:
        return tools._err(str(exc))  # noqa: SLF001
    with tools._cursor() as cur:  # noqa: SLF001
        cur.execute("SELECT * FROM anki_media WHERE filename = %s", (name,))
        row = cur.fetchone()
    if not row:
        return tools._err("Mídia não encontrada.", "not_found")  # noqa: SLF001
    try:
        data = (storage or get_storage()).get(row["gcs_key"])
    except KeyError:
        return tools._err("Mídia não encontrada.", "not_found")  # noqa: SLF001
    except RuntimeError:
        logger.warning("Cards: armazenamento de mídia indisponível.", exc_info=True)
        return tools._err(STORAGE_UNAVAILABLE)  # noqa: SLF001
    except Exception:  # noqa: BLE001
        logger.warning("Cards: falha ao ler mídia do GCS.", exc_info=True)
        return tools._err("Não foi possível abrir a mídia agora.")  # noqa: SLF001
    return {"status": "ok", "media": tools._ser(row), "data": data}  # noqa: SLF001


def sync_note_media(cur: Any, note_id: int, fields: Mapping[str, Any], media_ids: Mapping[str, int] | None = None,
                    exclude: Any = ()) -> dict:
    """Recalcula ``anki_note_media`` de uma nota a partir de ``[sound:...]`` e ``<img src>`` dos campos.

    Args:
        cur: Cursor aberto numa transação.
        note_id: Nota.
        fields: ``{campo: conteúdo}``.
        media_ids: Cache opcional ``nome → id`` (a importação evita uma consulta por arquivo).
        exclude: Nomes que NÃO podem ser ligados (mídia do pacote que falhou/colidiu: o objeto homônimo antigo é de outro conteúdo).

    Returns:
        ``{"linked": n, "missing": [nomes sem arquivo no catálogo]}``.
    """
    wanted: list[tuple[str, str]] = []
    for field, found in templates.list_media_of_fields(fields).items():
        for name in [*found["audio"], *found["images"]]:
            wanted.append((field, name))
    cur.execute("DELETE FROM anki_note_media WHERE note_id = %s", (note_id,))
    blocked = set(exclude)
    ids = {n: i for n, i in dict(media_ids or {}).items() if n not in blocked}
    unknown = sorted({n for _, n in wanted if n not in ids and n not in blocked})
    if unknown:
        cur.execute("SELECT id, filename FROM anki_media WHERE filename = ANY(%s)", (unknown,))
        ids.update({r["filename"]: r["id"] for r in cur.fetchall()})
    linked, missing = 0, []
    for field, name in wanted:
        if name in ids:
            cur.execute(
                "INSERT INTO anki_note_media (note_id, media_id, field_name) VALUES (%s, %s, %s) ON CONFLICT DO NOTHING",
                (note_id, ids[name], field),
            )
            linked += 1
        elif name not in missing:
            missing.append(name)
    return {"linked": linked, "missing": missing}


_IMG_TAG_SRC = re.compile(r"(<img\b[^>]*?\bsrc\s*=\s*)(?:\"([^\"]*)\"|'([^']*)'|([^\s>]+))", re.IGNORECASE)
_SOUND_TAG = re.compile(r"\[sound:([^\]]*)\]")


def rewrite_references(fields: Mapping[str, Any], renames: Mapping[str, str]) -> dict[str, Any]:
    """Troca nomes de arquivo nas referências ``[sound:...]`` e ``<img src="...">`` dos campos.

    Usado quando uma mídia do pacote foi renomeada por colisão (mesmo nome, outro conteúdo): as notas do pacote
    passam a apontar para o arquivo certo, nunca para o objeto de outro baralho.

    Args:
        fields: ``{campo: conteúdo}``.
        renames: ``{nome_original: nome_novo}``.

    Returns:
        Cópia dos campos com as referências reescritas (igual à entrada se nada mudou).
    """
    if not renames:
        return dict(fields)

    def sound(match: re.Match) -> str:
        name = html.unescape(match.group(1)).strip()
        return f"[sound:{renames[name]}]" if name in renames else match.group(0)

    def image(match: re.Match) -> str:
        raw = next(g for g in match.groups()[1:] if g is not None)
        name = unquote(html.unescape(raw)).strip()
        return f'{match.group(1)}"{html.escape(quote(renames[name]), quote=True)}"' if name in renames else match.group(0)

    out: dict[str, Any] = {}
    for key, value in fields.items():
        text = str(value) if isinstance(value, str) else value
        if isinstance(text, str):
            text = _IMG_TAG_SRC.sub(image, _SOUND_TAG.sub(sound, text))
        out[key] = text
    return out


_CSS_URL = re.compile(r"(url\(\s*)(['\"]?)([^'\")]+)\2(\s*\))", re.IGNORECASE)


def rewrite_text(text: str, renames: Mapping[str, str]) -> str:
    """Reescreve nomes renomeados num CSS ou template: ``url(nome)`` (``@font-face``), ``[sound:]`` e ``<img src>``."""
    if not renames or not isinstance(text, str):
        return text

    def css(match: re.Match) -> str:
        name = unquote(html.unescape(match.group(3))).strip()
        if name not in renames:
            return match.group(0)
        quote_char = match.group(2) or "'"
        return f"{match.group(1)}{quote_char}{quote(renames[name])}{quote_char}{match.group(4)}"

    return rewrite_references({"t": _CSS_URL.sub(css, text)}, renames)["t"]


def note_media_info(cur: Any, note_ids: Any) -> dict[int, list[dict]]:
    """Mídias de cada nota (de ``anki_note_media`` + ``anki_media``) com metadados e URL autenticada.

    Returns:
        ``{note_id: [{"filename", "field_name", "mime_type", "size_bytes", "kind", "available", "url"}]}``;
        ``available`` é ``False`` quando a referência não tem arquivo no catálogo.
    """
    ids = sorted({int(i) for i in note_ids})
    out: dict[int, list[dict]] = {i: [] for i in ids}
    if not ids:
        return out
    cur.execute(
        """SELECT nm.note_id, nm.field_name, m.filename, m.mime_type, m.size_bytes, m.kind
             FROM anki_note_media nm JOIN anki_media m ON m.id = nm.media_id
            WHERE nm.note_id = ANY(%s) ORDER BY nm.note_id, nm.field_name, m.filename""", (ids,))
    for r in cur.fetchall():
        out[r["note_id"]].append({
            "filename": r["filename"], "field_name": r["field_name"], "mime_type": r["mime_type"],
            "size_bytes": r["size_bytes"], "kind": r["kind"], "available": True,
            "url": f"{MEDIA_URL_PREFIX}{quote(r['filename'], safe='')}"})
    return out


# ── TTS ───────────────────────────────────────────────────────────────────────────────────────────────────────


def configured_voices() -> dict[str, str]:
    """Vozes padrão escolhidas pela pessoa em ``anki_config.default_tts_voices`` (só idiomas conhecidos)."""
    from agents.kurisu.cards import tools  # noqa: PLC0415

    with tools._cursor() as cur:  # noqa: SLF001
        stored = tools._config(cur).get("default_tts_voices")  # noqa: SLF001
    if not isinstance(stored, dict):
        return {}
    return {k: v for k, v in stored.items() if k in DEFAULT_VOICES and isinstance(v, str) and v}


def normalize_lang(lang: str | None) -> str:
    """``ja-JP`` → ``ja``; vazio ou desconhecido → ``en``."""
    short = (lang or "").strip().lower().split("-")[0].split("_")[0]
    return short if short in DEFAULT_VOICES else "en"


class TtsProvider(ABC):
    """Interface de um motor de voz: trocar o provedor não muda quem chama."""

    @abstractmethod
    def voice_for(self, lang: str, voice: str | None = None) -> str:
        """Nome da voz a usar para o idioma (ou a escolhida)."""

    @abstractmethod
    def synthesize(self, text: str, lang: str, voice: str | None = None) -> bytes:
        """Gera o áudio em MP3 e devolve os bytes."""


class EdgeTtsProvider(TtsProvider):
    """Vozes neurais gratuitas via ``edge-tts``.

    Attributes:
        voices: Voz padrão por idioma (``ja``, ``en``, ``pt``).
    """

    def __init__(self, voices: Mapping[str, str] | None = None) -> None:
        """Aceita vozes padrão personalizadas (ex.: ``default_tts_voices`` da configuração)."""
        self.voices = {**DEFAULT_VOICES, **(voices or {})}

    def voice_for(self, lang: str, voice: str | None = None) -> str:
        """Voz escolhida ou a padrão do idioma."""
        if voice:
            if not re.fullmatch(r"[A-Za-z]{2,3}-[A-Za-z]{2,4}-[A-Za-z0-9]+Neural", voice):
                raise ValueError("Nome de voz inválido.")
            return voice
        return self.voices[normalize_lang(lang)]

    def synthesize(self, text: str, lang: str, voice: str | None = None) -> bytes:
        """Chama o ``edge-tts`` e junta os pedaços de áudio recebidos."""
        import edge_tts  # noqa: PLC0415 — dependência só usada aqui

        chosen = self.voice_for(lang, voice)

        async def _run() -> bytes:
            audio = bytearray()
            async for chunk in edge_tts.Communicate(text, chosen).stream():
                if chunk["type"] == "audio":
                    audio.extend(chunk["data"])
            return bytes(audio)

        # Thread própria: funciona mesmo se quem chamou já estiver dentro de um loop assíncrono.
        with concurrent.futures.ThreadPoolExecutor(max_workers=1) as pool:
            return pool.submit(asyncio.run, _run()).result(timeout=60)


def generate_tts(text: str, lang: str = "ja", voice: str | None = None, provider: TtsProvider | None = None,
                 storage: MediaStorage | None = None) -> dict:
    """Gera um áudio, guarda como mídia (dedup por SHA-256) e devolve a etiqueta ``[sound:...]``.

    Args:
        text: Texto a falar (texto limpo, até 600 caracteres).
        lang: ``ja``, ``en`` ou ``pt``.
        voice: Voz específica (opcional).
        provider: Motor de voz (padrão: ``edge-tts``).
        storage: Armazenamento (padrão: GCS).

    Returns:
        ``{"status": "ok", "filename", "tag": "[sound:tts_<lang>_<sha12>.mp3]", "media", "reused"}`` ou erro.
    """
    from agents.kurisu.cards import tools  # noqa: PLC0415

    if "\x00" in (text or "") or "\x00" in (voice or ""):
        return tools._err("O texto contém caracteres inválidos.")  # noqa: SLF001
    plain = templates.clean_text(text or "")
    if not plain:
        return tools._err("Informe o texto para gerar o áudio.")  # noqa: SLF001
    if len(plain) > MAX_TTS_CHARS:
        return tools._err(f"O texto passa do limite de {MAX_TTS_CHARS} caracteres.")  # noqa: SLF001
    short = normalize_lang(lang)
    engine = provider or EdgeTtsProvider(configured_voices())
    try:
        audio = engine.synthesize(plain, short, voice)
    except ValueError as exc:
        return tools._err(str(exc))  # noqa: SLF001
    except Exception:  # noqa: BLE001 — serviço externo fora do ar / sem rede
        logger.warning("Cards: falha ao gerar áudio TTS.", exc_info=True)
        return tools._err("Não foi possível gerar o áudio agora. Tente de novo.")  # noqa: SLF001
    sha12 = hashlib.sha256(audio).hexdigest()[:12]
    stored = store_media(audio, f"tts_{short}_{sha12}.mp3", source="tts", storage=storage)
    if stored["status"] != "ok":
        return stored
    name = stored["media"]["filename"]
    return {"status": "ok", "filename": name, "tag": f"[sound:{name}]", "media": stored["media"], "reused": stored["reused"]}
