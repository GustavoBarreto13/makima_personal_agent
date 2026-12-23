"""Importador de decks do Anki (``.apkg``/``.colpkg``) e de CSV/TSV para os cards da Kurisu.

Fluxo em **2 passos**, nada grava no banco antes do segundo:

1. :func:`preview_apkg` (ou :func:`preview_csv`) valida o pacote, conta o que ele traz e o guarda num *staging*
   temporário protegido por um ``import_token`` aleatório (vale 30 minutos).
2. :func:`commit_apkg` (ou :func:`commit_csv`) consome o token **uma única vez** e grava tudo numa transação.

Formatos aceitos: ``collection.anki21b`` (zstd + SQLite schema 18 + manifesto de mídia em Protobuf), ``collection.anki21``
e ``collection.anki2`` (SQLite schema 11 + manifesto JSON). O pacote é tratado como **entrada hostil**: cada entrada do
ZIP é validada antes de ser lida (zip-slip, symlink, ZIP bomb) e a descompressão zstd também tem teto.

Regras de dados:
    * Dedup por ``guid``; ``anki_notes.kurisu_notes`` nunca é sobrescrito numa reimportação.
    * Padrão ``reset_scheduling=True``: todo card entra como novo (FSRS-6 do zero). Com ``False``, o histórico
      de revisões (SM-2) é reproduzido em ordem cronológica pelo FSRS-6.

Usage:
    >>> from agents.kurisu.cards import importer
    >>> prev = importer.preview_apkg("/tmp/kaishi.apkg")          # doctest: +SKIP
    >>> importer.commit_apkg(prev["import_token"])                # doctest: +SKIP
"""

from __future__ import annotations

import concurrent.futures
import csv
import fcntl
import hashlib
import html
import io
import json
import logging
import os
import re
import secrets
import shutil
import sqlite3
import tempfile
import threading
import time
import uuid
import zipfile
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Iterator, Mapping, Sequence
from zoneinfo import ZoneInfo

import psycopg2.extras
import zstandard

from agents.kurisu.cards import fsrs, media, templates, tools
from agents.kurisu.cards import schema as cards_schema

logger = logging.getLogger(__name__)

SP = ZoneInfo("America/Sao_Paulo")

# ── limites (entrada hostil) — constantes do módulo para os testes poderem reduzi-las ─────────────────────────
IMPORT_TTL_SECONDS = 30 * 60  # o token expira em 30 minutos
MAX_PACKAGE_BYTES = 512 * 1024 * 1024  # tamanho do arquivo enviado
MAX_ZIP_ENTRIES = 100_000
MAX_ZIP_ENTRY_BYTES = 512 * 1024 * 1024  # tamanho declarado de uma entrada
MAX_ZIP_TOTAL_BYTES = 4 * 1024 * 1024 * 1024  # soma dos tamanhos declarados
MAX_COLLECTION_BYTES = 1024 * 1024 * 1024  # coleção SQLite já descomprimida
MAX_MANIFEST_BYTES = 16 * 1024 * 1024
MAX_MEDIA_BYTES = media.MAX_BYTES
MAX_RATIO = 1000  # razão descomprimido/comprimido aceita em entradas grandes
MAX_WARNINGS = 50  # quantos avisos detalhados devolver (o total sempre é contado)
MAX_CSV_BYTES = 20 * 1024 * 1024
MAX_CSV_ROWS = 100_000
UPLOAD_WORKERS = 8  # uploads de mídia em paralelo
MAX_TOTAL_DECOMPRESSED_BYTES = 2 * 1024 * 1024 * 1024  # orçamento cumulativo do pacote INTEIRO, já descomprimido
MAX_ZSTD_WINDOW_BYTES = 128 * 1024 * 1024  # janela zstd máxima (frames com janela maior são recusados)
MEDIA_BATCH_BYTES = 64 * 1024 * 1024  # mídias em memória por lote antes de enviar e liberar
MEDIA_BATCH_ITEMS = 64
USED_GRACE_SECONDS = 30 * 60  # um staging ".used-*" só é coletado depois deste prazo (o commit pode estar rodando)
DUPLICATE_POLICIES = ("skip", "update")

# Marcas que o nosso exportador deixa no pacote, para a reimportação não duplicar nada (ver ``exporter.py``).
KURISU_FIELD = "Kurisu Notes"  # campo extra que carrega ``anki_notes.kurisu_notes``
KURISU_MARK = "kurisu-notes"  # descrição do campo acima; sem ela, um campo com o mesmo nome é da pessoa
NATIVE_MID_BASE = 9_000_000_000_000  # + k = tipo nativo de ``anki_mid`` -k (ids do Anki ficam muito abaixo disto)
USER_MID_BASE = 8_000_000_000_000  # + id = tipo criado na Kurisu

_TOKEN_RE = re.compile(r"^[A-Za-z0-9_\-]{20,64}$")
_COLLECTIONS = ("collection.anki21b", "collection.anki21", "collection.anki2")
_CHUNK = 1024 * 1024


class PackageError(ValueError):
    """Pacote inválido ou perigoso (a mensagem é em português e segura para o usuário)."""

    def __init__(self, message: str, status: str = "error") -> None:
        """Guarda a mensagem e o status (``error``, ``not_found`` ou ``conflict``)."""
        super().__init__(message)
        self.message = message
        self.status = status


class BudgetExceeded(PackageError):
    """O pacote descomprimiu mais do que o orçamento cumulativo permite (aborta a importação inteira)."""


class _Budget:
    """Contador de bytes descomprimidos do pacote inteiro (coleção + manifesto + todas as mídias)."""

    def __init__(self, limit: int) -> None:
        """Começa zerado com o teto informado."""
        self.limit = limit
        self.used = 0

    def spend(self, amount: int) -> None:
        """Soma ``amount`` ao total e recusa o pacote se passar do teto."""
        self.used += amount
        if self.used > self.limit:
            raise BudgetExceeded("O conteúdo descomprimido do pacote é grande demais.")


def _clock() -> float:
    """Relógio do módulo (segundos desde 1970); os testes o substituem para simular expiração."""
    return time.time()


# ── Protobuf mínimo (Python puro) ─────────────────────────────────────────────────────────────────────────────


def parse_proto(buf: bytes) -> dict[int, list[Any]]:
    """Decodifica uma mensagem Protobuf em ``{número_do_campo: [valores]}`` (sem schema).

    Suporta varint, fixed64, fixed32 e *length-delimited* (bytes), o que basta para os blobs do Anki.

    Args:
        buf: Bytes da mensagem.

    Returns:
        Valores por campo: ``int`` (varint/fixed) ou ``bytes`` (texto, submensagem).

    Raises:
        PackageError: Se os bytes estiverem truncados ou usarem um tipo de fio inválido.

    Example:
        >>> parse_proto(b"\\x08\\x96\\x01\\x12\\x03abc")
        {1: [150], 2: [b'abc']}
    """
    out: dict[int, list[Any]] = {}
    pos, size = 0, len(buf)

    def varint() -> int:
        nonlocal pos
        shift = result = 0
        while True:
            if pos >= size or shift > 63:
                raise PackageError("Metadados do pacote corrompidos.")
            byte = buf[pos]
            pos += 1
            result |= (byte & 0x7F) << shift
            if not byte & 0x80:
                return result
            shift += 7

    while pos < size:
        key = varint()
        number, wire = key >> 3, key & 7
        if wire == 0:
            value: Any = varint()
        elif wire == 2:
            length = varint()
            if pos + length > size:
                raise PackageError("Metadados do pacote corrompidos.")
            value = bytes(buf[pos:pos + length])
            pos += length
        elif wire == 1 or wire == 5:
            width = 8 if wire == 1 else 4
            if pos + width > size:
                raise PackageError("Metadados do pacote corrompidos.")
            value = int.from_bytes(buf[pos:pos + width], "little")
            pos += width
        else:
            raise PackageError("Metadados do pacote corrompidos.")
        out.setdefault(number, []).append(value)
    return out


def _proto_str(message: Mapping[int, list[Any]], number: int, default: str = "") -> str:
    """Primeiro valor do campo como texto UTF-8."""
    values = message.get(number)
    return values[0].decode("utf-8", "replace") if values and isinstance(values[0], bytes) else default


def _proto_int(message: Mapping[int, list[Any]], number: int, default: int = 0) -> int:
    """Primeiro valor do campo como inteiro."""
    values = message.get(number)
    return values[0] if values and isinstance(values[0], int) else default


# ── ZIP e zstd seguros ────────────────────────────────────────────────────────────────────────────────────────


def _check_zip(archive: zipfile.ZipFile) -> None:
    """Valida TODAS as entradas do ZIP antes de ler qualquer uma.

    Rejeita: caminho absoluto/``..``/barra invertida/NUL (zip-slip), nomes duplicados, symlink, entrada
    criptografada, entrada ou total acima do limite e razão de compressão absurda (ZIP bomb).
    """
    infos = archive.infolist()
    if len(infos) > MAX_ZIP_ENTRIES:
        raise PackageError("O pacote tem arquivos demais.")
    seen: set[str] = set()
    total = 0
    for info in infos:
        name = info.filename
        if (not name or name.startswith(("/", "\\")) or "\\" in name or "\x00" in name
                or re.match(r"^[A-Za-z]:", name) or ".." in name.split("/")):
            raise PackageError("O pacote tem um caminho de arquivo inseguro.")
        if name in seen:
            raise PackageError("O pacote tem arquivos repetidos.")
        seen.add(name)
        if info.is_dir():
            continue
        if ((info.external_attr >> 16) & 0o170000) == 0o120000:
            raise PackageError("O pacote tem um atalho (symlink), que não é aceito.")
        if info.flag_bits & 0x1:
            raise PackageError("O pacote está protegido por senha.")
        if info.file_size > MAX_ZIP_ENTRY_BYTES:
            raise PackageError("O pacote tem um arquivo grande demais.")
        if info.file_size > 1024 * 1024 and info.file_size > max(1, info.compress_size) * MAX_RATIO:
            raise PackageError("O pacote tem taxa de compressão suspeita (possível ZIP bomb).")
        total += info.file_size
        if total > MAX_ZIP_TOTAL_BYTES:
            raise PackageError("O conteúdo descomprimido do pacote é grande demais.")


def _read_limited(stream: Any, limit: int, what: str, budget: _Budget | None = None) -> bytes:
    """Lê um fluxo contando os bytes de verdade (o tamanho declarado pode mentir) e aborta ao passar do limite.

    Cada pedaço lido também é cobrado do ``budget`` (orçamento cumulativo do pacote), quando informado.
    """
    buffer = io.BytesIO()
    while True:
        chunk = stream.read(_CHUNK)
        if not chunk:
            return buffer.getvalue()
        if buffer.tell() + len(chunk) > limit:
            raise PackageError(f"{what} passa do tamanho permitido.")
        if budget is not None:
            budget.spend(len(chunk))
        buffer.write(chunk)


def _zstd_reader(stream: Any) -> Any:
    """Leitor zstd com janela máxima limitada (um frame que exige janela enorme é recusado antes de ocupar RAM)."""
    return zstandard.ZstdDecompressor(max_window_size=MAX_ZSTD_WINDOW_BYTES).stream_reader(stream)


def _zstd_decompress(data: bytes, limit: int, what: str, budget: _Budget | None = None) -> bytes:
    """Descomprime zstd com teto: confere o tamanho anunciado no cabeçalho e conta o que realmente sai."""
    try:
        declared = zstandard.get_frame_parameters(data[:64]).content_size
        if declared not in (-1, zstandard.CONTENTSIZE_UNKNOWN) and declared > limit:
            raise PackageError(f"{what} passa do tamanho permitido.")
        return _read_limited(_zstd_reader(io.BytesIO(data)), limit, what, budget)
    except zstandard.ZstdError:
        raise PackageError(f"{what} está corrompido.") from None


# ── leitura do pacote ─────────────────────────────────────────────────────────────────────────────────────────


@dataclass
class Collection:
    """Visão normalizada da coleção do Anki (igual para os schemas 11 e 18).

    Attributes:
        schema: ``11`` (``.anki2``/``.anki21``) ou ``18`` (``.anki21b``).
        crt: Instante de criação da coleção (segundos); base do vencimento em dias.
        notetypes: ``{mid: {...}}`` com campos, templates, css e tipo.
        decks: ``{did: nome com "::"}``.
        conn: Conexão SQLite aberta (somente leitura).
    """

    schema: int
    crt: int
    notetypes: dict[int, dict]
    decks: dict[int, str]
    conn: sqlite3.Connection = field(repr=False)

    def iter_notes(self) -> Iterator[sqlite3.Row]:
        """Notas: ``id, guid, mid, mod, tags, flds``."""
        return iter(self.conn.execute("SELECT id, guid, mid, mod, tags, flds FROM notes ORDER BY id"))

    def iter_cards(self) -> Iterator[sqlite3.Row]:
        """Cards: ``id, nid, did, odid, ord, type, queue, due, ivl, factor, reps, lapses, flags, data``."""
        return iter(self.conn.execute(
            "SELECT id, nid, did, odid, ord, type, queue, due, ivl, factor, reps, lapses, flags, data"
            " FROM cards ORDER BY id"))

    def iter_revlog(self) -> Iterator[sqlite3.Row]:
        """Histórico: ``id, cid, ease, ivl, lastIvl, factor, time, type``."""
        return iter(self.conn.execute("SELECT id, cid, ease, ivl, lastIvl, factor, time, type FROM revlog ORDER BY id"))

    def count(self, table: str) -> int:
        """Quantas linhas a tabela tem (``table`` é sempre uma constante do módulo)."""
        return int(self.conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0])  # noqa: S608 — nome fixo

    def close(self) -> None:
        """Fecha a conexão SQLite."""
        self.conn.close()


class Package:
    """Pacote ``.apkg`` aberto e validado, com a coleção extraída para uma pasta temporária privada.

    Attributes:
        format: ``anki21b``, ``anki21`` ou ``anki2``.
        media: ``{nome_no_zip: nome_do_arquivo}`` do manifesto.
    """

    def __init__(self, path: str | Path, workdir: str | Path) -> None:
        """Valida o ZIP, extrai só a coleção e lê o manifesto de mídia.

        Raises:
            PackageError: Pacote inválido, perigoso ou sem coleção.
        """
        self.path = Path(path)
        self.workdir = Path(workdir)
        self.budget = _Budget(MAX_TOTAL_DECOMPRESSED_BYTES)
        if self.path.stat().st_size > MAX_PACKAGE_BYTES:
            raise PackageError("O arquivo passa do tamanho máximo aceito.")
        try:
            self._zip = zipfile.ZipFile(self.path)
        except zipfile.BadZipFile:
            raise PackageError("O arquivo não é um pacote .apkg válido.") from None
        try:
            _check_zip(self._zip)
            self._names = {i.filename: i for i in self._zip.infolist() if not i.is_dir()}
            self.format = next((n.split(".")[-1] for n in _COLLECTIONS if n in self._names), "")
            if not self.format:
                raise PackageError("O pacote não tem uma coleção do Anki.")
            self.modern = self.format == "anki21b"
            self.media = self._read_manifest()
            self._base_used = self.budget.used  # custo do manifesto: ponto de partida da contagem do verify_budget
        except BaseException:
            self._zip.close()
            raise

    def close(self) -> None:
        """Fecha o ZIP."""
        self._zip.close()

    def __enter__(self) -> "Package":
        """Uso em ``with``."""
        return self

    def __exit__(self, *exc: object) -> None:
        """Fecha ao sair."""
        self.close()

    def _entry(self, name: str, limit: int, what: str, *, charge: bool = True) -> bytes:
        """Lê uma entrada com contagem real de bytes (``charge=False`` para dados ainda comprimidos em zstd)."""
        with self._zip.open(self._names[name]) as stream:
            return _read_limited(stream, limit, what, self.budget if charge else None)

    def _read_manifest(self) -> dict[str, str]:
        """Manifesto de mídia: JSON (schema 11) ou Protobuf em zstd (schema 18)."""
        if "media" not in self._names:
            return {}
        raw = self._entry("media", MAX_MANIFEST_BYTES, "O manifesto de mídia", charge=not self.modern)
        if not self.modern:
            try:
                data = json.loads(raw.decode("utf-8"))
            except (UnicodeDecodeError, json.JSONDecodeError):
                raise PackageError("O manifesto de mídia está corrompido.") from None
            if not isinstance(data, dict):
                raise PackageError("O manifesto de mídia está corrompido.")
            return {str(k): str(v) for k, v in data.items()}
        decoded = parse_proto(_zstd_decompress(raw, MAX_MANIFEST_BYTES, "O manifesto de mídia", self.budget))
        manifest: dict[str, str] = {}
        for index, entry_bytes in enumerate(decoded.get(1, [])):
            entry = parse_proto(entry_bytes)
            # O arquivo no ZIP é numerado pela posição (ou pelo campo 255, quando existe).
            zip_name = str(_proto_int(entry, 255, index)) if 255 in entry else str(index)
            manifest[zip_name] = _proto_str(entry, 1)
        return manifest

    def read_media(self, zip_name: str) -> bytes | None:
        """Bytes de uma mídia (já descomprimida), ``None`` se o ZIP não a tem."""
        if zip_name not in self._names:
            return None
        what = "Uma mídia do pacote"
        info = self._names[zip_name]
        if not self.modern and info.file_size > MAX_MEDIA_BYTES:
            # Legado: o teto de 20 MB vale ANTES de ler (nada de ler até 512 MB para só então recusar).
            raise PackageError(f"{what} passa do tamanho permitido.")
        if not self.modern:
            return self._entry(zip_name, MAX_MEDIA_BYTES, what)
        try:
            # Moderno: descomprime em fluxo direto do ZIP, sem manter os bytes comprimidos na memória.
            with self._zip.open(info) as stream:
                return _read_limited(_zstd_reader(stream), MAX_MEDIA_BYTES, what, self.budget)
        except zstandard.ZstdError:
            raise PackageError(f"{what} está corrompida.") from None

    def verify_budget(self) -> None:
        """Conta, SEM guardar nada (pedaços de 64 KB descartados), tudo o que o pacote descomprime.

        Roda antes do 1º upload e do preview: se o total estoura o orçamento, o pacote é recusado inteiro e nenhum
        objeto órfão chega ao bucket. Espelha as leituras reais (coleção e cada mídia, com seus tetos).

        Raises:
            BudgetExceeded: Se o total passar de ``MAX_TOTAL_DECOMPRESSED_BYTES``.
        """
        # Acumulador LOCAL partindo só do manifesto: a coleção já extraída por open_collection não pode ser contada
        # de novo (no teto exato o commit recusaria um pacote que o preview aceitou).
        check = _Budget(self.budget.limit)
        check.used = self._base_used
        collection = next(n for n in _COLLECTIONS if n in self._names)
        self._drain(self._names[collection], MAX_COLLECTION_BYTES, check, strict=True)
        for zip_name in self.media:
            if zip_name in self._names:
                self._drain(self._names[zip_name], MAX_MEDIA_BYTES, check, strict=False)

    def _drain(self, info: zipfile.ZipInfo, limit: int, budget: _Budget, *, strict: bool) -> None:
        """Lê uma entrada em pedaços de 64 KB só para cobrar do ``budget`` (para ao passar de ``limit``)."""
        read = 0
        try:
            with self._zip.open(info) as raw:
                stream = _zstd_reader(raw) if self.modern else raw
                while read <= limit:
                    chunk = stream.read(64 * 1024)
                    if not chunk:
                        return
                    read += len(chunk)
                    budget.spend(len(chunk))
        except zstandard.ZstdError:
            if strict:
                raise PackageError("O pacote está corrompido.") from None

    def open_collection(self) -> Collection:
        """Extrai a coleção para ``workdir`` (com teto) e a abre normalizada."""
        name = next(n for n in _COLLECTIONS if n in self._names)
        target = self.workdir / "collection.sqlite"
        with self._zip.open(self._names[name]) as stream:
            self._copy_limited(_zstd_reader(stream) if self.modern else stream, target, self.budget)
        return _open_collection(target)

    @staticmethod
    def _copy_limited(stream: Any, target: Path, budget: _Budget | None = None) -> None:
        """Copia um fluxo para o disco contando os bytes (teto de ``MAX_COLLECTION_BYTES`` e orçamento do pacote)."""
        written = 0
        try:
            with open(target, "wb") as out:
                while True:
                    chunk = stream.read(_CHUNK)
                    if not chunk:
                        return
                    written += len(chunk)
                    if written > MAX_COLLECTION_BYTES:
                        raise PackageError("A coleção do pacote passa do tamanho permitido.")
                    if budget is not None:
                        budget.spend(len(chunk))
                    out.write(chunk)
        except zstandard.ZstdError:
            raise PackageError("A coleção do pacote está corrompida.") from None


def _unicase(a: str, b: str) -> int:
    """Colação ``unicase`` do Anki (comparação sem diferenciar maiúsculas), exigida pelo schema 18."""
    a, b = a.lower(), b.lower()
    return (a > b) - (a < b)


def _open_collection(db_path: Path) -> Collection:
    """Abre o SQLite do Anki em modo somente leitura e normaliza notetypes/decks dos dois schemas."""
    try:
        conn = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
        conn.row_factory = sqlite3.Row
        conn.create_collation("unicase", _unicase)
        tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        if not {"notes", "cards", "col"} <= tables:
            raise PackageError("A coleção do pacote não tem o formato esperado.")
        crt = int(conn.execute("SELECT crt FROM col LIMIT 1").fetchone()["crt"])
        if "notetypes" in tables:  # schema 18 (.anki21b)
            return Collection(18, crt, _notetypes_v18(conn), _decks_v18(conn), conn)
        row = conn.execute("SELECT models, decks FROM col LIMIT 1").fetchone()
        return Collection(11, crt, _notetypes_v11(json.loads(row["models"])), _decks_v11(json.loads(row["decks"])), conn)
    except (sqlite3.Error, json.JSONDecodeError, KeyError, TypeError):
        raise PackageError("A coleção do pacote está corrompida.") from None


def _deck_name(raw: str) -> str:
    """Nome de baralho no padrão da Kurisu: níveis separados por ``::`` (o schema 18 usa ``\\x1f``), sem partes vazias."""
    parts = [p.strip() for p in raw.replace("\x1f", "::").split("::")]
    return "::".join(p for p in parts if p) or "Importado"


def _kind_of(name: str, is_cloze: bool) -> str:
    """Tipo do NoteType na Kurisu: padrão, cloze ou image occlusion (cloze do Anki com esse nome)."""
    if is_cloze:
        return "image_occlusion" if "image occlusion" in name.lower() else "cloze"
    return "standard"


def _notetypes_v11(models: Mapping[str, Any]) -> dict[int, dict]:
    """NoteTypes do schema 11 (JSON em ``col.models``)."""
    out: dict[int, dict] = {}
    for key, model in models.items():
        fields = sorted(model.get("flds", []), key=lambda f: f.get("ord", 0))
        tmpls = sorted(model.get("tmpls", []), key=lambda t: t.get("ord", 0))
        out[int(model.get("id", key))] = {
            "name": str(model.get("name", "Importado")),
            "kind": _kind_of(str(model.get("name", "")), model.get("type") == 1),
            "fields": [{"name": f["name"], "sticky": bool(f.get("sticky")), "rtl": bool(f.get("rtl")),
                        "kurisu": f.get("description") == KURISU_MARK} for f in fields],
            "templates": [{"name": t.get("name", ""), "qfmt": t.get("qfmt", ""), "afmt": t.get("afmt", "")} for t in tmpls],
            "css": str(model.get("css", "")),
            "sort_field_idx": int(model.get("sortf", 0)),
        }
    return out


def _decks_v11(decks: Mapping[str, Any]) -> dict[int, str]:
    """Baralhos do schema 11 (JSON em ``col.decks``)."""
    return {int(d.get("id", k)): _deck_name(str(d.get("name", ""))) for k, d in decks.items()}


def _notetypes_v18(conn: sqlite3.Connection) -> dict[int, dict]:
    """NoteTypes do schema 18: tabelas ``notetypes``/``fields``/``templates`` com configuração em Protobuf."""
    out: dict[int, dict] = {}
    for row in conn.execute("SELECT id, name, config FROM notetypes"):
        config = parse_proto(row["config"] or b"")
        name = str(row["name"])
        out[int(row["id"])] = {
            "name": name, "kind": _kind_of(name, _proto_int(config, 1) == 1), "fields": [], "templates": [],
            "css": _proto_str(config, 3), "sort_field_idx": _proto_int(config, 2),
        }
    for row in conn.execute("SELECT ntid, name, config FROM fields ORDER BY ntid, ord"):
        cfg = parse_proto(row["config"] or b"")
        if row["ntid"] in out:
            out[row["ntid"]]["fields"].append(
                {"name": str(row["name"]), "sticky": bool(_proto_int(cfg, 1)), "rtl": bool(_proto_int(cfg, 2)),
                 "kurisu": _proto_str(cfg, 5) == KURISU_MARK})
    for row in conn.execute("SELECT ntid, name, config FROM templates ORDER BY ntid, ord"):
        cfg = parse_proto(row["config"] or b"")
        if row["ntid"] in out:
            out[row["ntid"]]["templates"].append(
                {"name": str(row["name"]), "qfmt": _proto_str(cfg, 1), "afmt": _proto_str(cfg, 2)})
    return out


def _decks_v18(conn: sqlite3.Connection) -> dict[int, str]:
    """Baralhos do schema 18 (tabela ``decks``)."""
    return {int(r["id"]): _deck_name(str(r["name"])) for r in conn.execute("SELECT id, name FROM decks")}


# ── staging (token, TTL, consumo atômico) ─────────────────────────────────────────────────────────────────────


def staging_root() -> Path:
    """Pasta privada (0700) dos pacotes aguardando confirmação; ``KURISU_CARDS_IMPORT_DIR`` a sobrescreve."""
    root = Path(os.environ.get("KURISU_CARDS_IMPORT_DIR") or Path(tempfile.gettempdir()) / "kurisu_cards_import")
    root.mkdir(mode=0o700, parents=True, exist_ok=True)
    return root


_held_locks: dict[str, int] = {}  # staging ".used-*" → descritor com flock exclusivo (commit em andamento)
_held_guard = threading.Lock()


def _lock_id(token: str) -> str:
    """Identificador estável (hash) do token, usado no nome do arquivo de trava e da pasta ``.used-*``."""
    return hashlib.sha256(token.encode()).hexdigest()[:32]


def _lock_path(lock_id: str) -> Path:
    """Arquivo de trava de um token: fica FORA da pasta que é renomeada, então a devolução nunca o move."""
    return staging_root() / f".lock-{lock_id}"


def _used_lock_id(entry: Path) -> str | None:
    """Extrai o ``lock_id`` do nome ``.used-<epoch>-<hex>-<lock_id>`` (``None`` em nomes antigos, sem trava)."""
    parts = entry.name.split("-")
    return parts[3] if len(parts) == 4 and parts[3] else None


def _try_lock(path: Path, *, create: bool) -> int | None:
    """Abre ``path`` e tenta ``flock`` exclusivo sem bloquear. Devolve o fd travado, ou ``None`` se ocupado/ausente.

    O descritor é SEMPRE fechado quando o ``flock`` falha (sem vazar fd).
    """
    try:
        fd = os.open(path, os.O_RDWR | (os.O_CREAT if create else 0), 0o600)
    except OSError:
        return None
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:  # BlockingIOError é subclasse: ocupado por outro commit
        os.close(fd)
        return None
    return fd


def _unlink_lock(path: Path) -> None:
    """Apaga um arquivo de trava; falha de permissão/E-S só é registrada (o chamador SEMPRE fecha o fd depois)."""
    try:
        path.unlink(missing_ok=True)
    except OSError:
        logger.warning("Cards: não foi possível apagar a trava %s.", path.name, exc_info=True)


def _hold(taken: Path, fd: int) -> None:
    """Guarda o descritor já travado do staging ``taken`` até :func:`_release`."""
    with _held_guard:
        _held_locks[str(taken)] = fd


def _release(taken: Path, *, discard: bool = False) -> None:
    """Solta o ``flock`` do staging (idempotente); ``discard=True`` também apaga o arquivo de trava (token descartado)."""
    with _held_guard:
        fd = _held_locks.pop(str(taken), None)
    if fd is None:
        return
    lock_id = _used_lock_id(taken)
    if discard and lock_id:
        _unlink_lock(_lock_path(lock_id))
    os.close(fd)  # fechar o descritor solta o flock


def _in_use(entry: Path) -> bool:
    """``True`` se algum commit segura o ``flock`` do staging (o coletor então NÃO pode removê-lo)."""
    lock_id = _used_lock_id(entry)
    if lock_id is None:
        return False  # nome antigo, sem arquivo de trava
    fd = _try_lock(_lock_path(lock_id), create=False)
    if fd is None:
        return _lock_path(lock_id).exists()  # existe mas não deu para travar: ocupado
    os.close(fd)
    return False


def _used_since(entry: Path) -> float:
    """Instante em que um ``.used-<epoch>-...`` foi consumido (vem do nome; sem isso, do mtime da pasta)."""
    parts = entry.name.split("-")
    try:
        return float(parts[1])
    except (IndexError, ValueError):
        return entry.stat().st_mtime


def cleanup_expired() -> int:
    """Apaga stagings vencidos, uploads abandonados e consumos antigos. Devolve quantos removeu.

    Uma pasta ``.used-*`` pertence a um commit que pode ainda estar rodando; por isso só é coletada depois de
    ``USED_GRACE_SECONDS`` e, mesmo então, só se o ``flock`` do token estiver livre. Arquivos ``.lock-*`` órfãos
    (sem pasta de token correspondente e livres) também são limpos.
    """
    removed = 0
    now = _clock()
    entries = list(staging_root().iterdir())
    live: set[str] = set()  # lock_ids que ainda têm pasta (token ou .used)
    for entry in entries:
        if entry.name.startswith(".used-"):
            lock_id = _used_lock_id(entry)
        elif not entry.name.startswith(".lock-"):
            lock_id = _lock_id(entry.name)
        else:
            continue
        if lock_id:
            live.add(lock_id)
    for entry in entries:
        if entry.name.startswith(".lock-"):
            if entry.name[len(".lock-"):] not in live:
                fd = _try_lock(entry, create=False)
                if fd is not None:  # livre e sem pasta: órfão
                    _unlink_lock(entry)
                    os.close(fd)
            continue
        try:
            if entry.name.startswith(".used-"):
                expired = now - _used_since(entry) > USED_GRACE_SECONDS
            else:
                try:
                    created = float(json.loads((entry / "meta.json").read_text("utf-8"))["created_at"])
                except (OSError, ValueError, KeyError, TypeError):
                    created = entry.stat().st_mtime  # meta ainda sendo escrita (ou sumiu): vale a idade da pasta
                expired = now - created > IMPORT_TTL_SECONDS
        except OSError:
            continue  # sumiu entre o listar e o ler (outro processo a consumiu): nada a fazer
        if expired and entry.name.startswith(".used-") and _in_use(entry):
            continue  # commit ativo, mesmo passada a carência: nunca remover
        if expired:
            shutil.rmtree(entry, ignore_errors=True) if entry.is_dir() else entry.unlink(missing_ok=True)
            removed += 1
    return removed


def _stage(source: str | Path, kind: str, filename: str | None) -> str:
    """Move o arquivo para um staging novo e devolve o ``import_token`` (aleatório, 256 bits)."""
    token = secrets.token_urlsafe(32)
    folder = staging_root() / token
    folder.mkdir(mode=0o700)
    shutil.move(str(source), folder / "package.bin")
    meta = {"kind": kind, "created_at": _clock(), "filename": os.path.basename(filename or "")[:200]}
    (folder / "meta.json").write_text(json.dumps(meta), "utf-8")
    return token


def _consume(token: str) -> tuple[Path, Path, dict]:
    """Consome o token atomicamente: trava o ``flock`` do token e só então renomeia a pasta (só UM chamador consegue).

    Token ocupado por outro commit (ou por uma devolução em andamento) → ``not_found`` (mesmo contrato do token já usado) sem renomear nada.
    """
    if not isinstance(token, str) or not _TOKEN_RE.match(token):
        raise PackageError("Token de importação inválido, expirado ou já usado.", "not_found")
    lock_id = _lock_id(token)
    lock = _lock_path(lock_id)
    fd = _try_lock(lock, create=True)
    if fd is None:
        raise PackageError("Este pacote está sendo importado agora; tente de novo em instantes.", "not_found")
    origin = staging_root() / token
    # O instante do consumo vai no nome: o coletor decide a carência sem depender do mtime da pasta.
    taken = staging_root() / f".used-{int(_clock())}-{secrets.token_hex(8)}-{lock_id}"
    try:
        os.rename(origin, taken)
    except OSError:
        _unlink_lock(lock)  # token inexistente: não deixa arquivo de trava para trás
        os.close(fd)
        raise PackageError("Token de importação inválido, expirado ou já usado.", "not_found") from None
    _hold(taken, fd)  # posse verificável: o coletor só remove este staging se conseguir o flock
    try:
        meta = json.loads((taken / "meta.json").read_text("utf-8"))
        invalid = _clock() - meta.get("created_at", 0) > IMPORT_TTL_SECONDS
    except (OSError, ValueError):
        invalid = True
    if invalid:
        shutil.rmtree(taken, ignore_errors=True)
        _release(taken, discard=True)
        raise PackageError("Token de importação inválido, expirado ou já usado.", "not_found")
    return origin, taken, meta


def _give_back(origin: Path, taken: Path) -> None:
    """Falha ao importar: devolve o staging ao nome original para a pessoa tentar de novo dentro do prazo.

    O ``flock`` (arquivo fora da pasta) segue ativo durante o rename e só é solto depois dele: um novo ``_consume``
    nunca enxerga o token pela metade.
    """
    try:
        os.rename(taken, origin)
    except OSError:
        shutil.rmtree(taken, ignore_errors=True)
        _release(taken, discard=True)
    else:
        _release(taken)  # a trava fica (o token continua válido); o coletor limpa se ele expirar


# ── conversão SM-2 → FSRS-6 (puro) ────────────────────────────────────────────────────────────────────────────

_REVIEW_TYPES = {0: "learn", 1: "review", 2: "relearn", 3: "filtered", 4: "manual"}


def replay_to_fsrs(entries: Sequence[Mapping[str, Any]], *, desired_retention: float = fsrs.DEFAULT_DESIRED_RETENTION,
                   weights: Sequence[float] = fsrs.DEFAULT_FSRS6_WEIGHTS,
                   max_interval: int = fsrs.DEFAULT_MAX_INTERVAL) -> dict | None:
    """Reproduz, em ordem cronológica, as revisões do Anki (SM-2) como revisões FSRS-6.

    Só entram respostas reais (nota 1 a 4 e tipo aprender/revisar/reaprender); ``cram`` e reagendamentos
    manuais não alteram a memória.

    Args:
        entries: Itens com ``at`` (``datetime`` com fuso), ``rating`` (1-4) e ``type`` (0, 1 ou 2).
        desired_retention: Retenção desejada usada nos intervalos.
        weights: Pesos FSRS-6.
        max_interval: Intervalo máximo em dias.

    Returns:
        ``None`` sem revisões válidas; senão ``{"steps": [...], "stability", "difficulty", "last_review_at",
        "interval_days", "reps", "lapses", "last_rating"}``, onde cada passo traz os campos para o ``anki_revlog``.
    """
    valid = sorted((e for e in entries if e["rating"] in (1, 2, 3, 4) and e["type"] in (0, 1, 2)), key=lambda e: e["at"])
    if not valid:
        return None
    state: fsrs.MemoryState | None = None
    last_at: datetime | None = None
    last_interval = 0
    steps: list[dict] = []
    lapses = 0
    for entry in valid:
        elapsed = 0.0 if last_at is None else max(0.0, (entry["at"] - last_at).total_seconds() / 86400)
        out = fsrs.step_memory(state, elapsed, entry["rating"], weights=weights,
                               desired_retention=desired_retention, max_interval=max_interval)
        steps.append({
            "at": entry["at"], "rating": entry["rating"], "review_type": _REVIEW_TYPES[entry["type"]],
            "interval_days": float(out.interval_days), "last_interval_days": float(last_interval),
            "stability_before": state.stability if state else None, "stability_after": out.stability,
            "difficulty_before": state.difficulty if state else None, "difficulty_after": out.difficulty,
            "elapsed_days": elapsed, "duration_ms": int(entry.get("duration_ms", 0)), "source_id": entry.get("source_id"),
        })
        if entry["rating"] == 1 and entry["type"] in (1, 2):
            lapses += 1
        state = fsrs.MemoryState(out.stability, out.difficulty)
        last_at, last_interval = entry["at"], out.interval_days
    assert state is not None and last_at is not None
    return {"steps": steps, "stability": state.stability, "difficulty": state.difficulty, "last_review_at": last_at,
            "interval_days": float(last_interval), "reps": len(valid), "lapses": lapses, "last_rating": valid[-1]["rating"]}


def _due_from_anki(crt: int, due_days: int) -> datetime:
    """Vencimento de um card em revisão do Anki (dias desde a criação da coleção) → instante às 04:00 de São Paulo."""
    base = datetime.fromtimestamp(crt, SP).date() + timedelta(days=int(due_days))
    return datetime(base.year, base.month, base.day, 4, 0, tzinfo=SP)


def _learn_due(source: Mapping[str, Any], crt: int, now: datetime) -> tuple[str, datetime]:
    """Fila e vencimento de um card em (re)aprendizado do Anki.

    ``queue = 1`` (aprendizado no mesmo dia): ``due`` é um instante em segundos; ``queue = 3`` (entre dias): ``due``
    é o número do dia desde a criação da coleção. Os dois viram horário de São Paulo.
    """
    try:
        # queue 3 = entre dias; queue 1 = no mesmo dia; suspenso/enterrado (<0) perdeu a pista: epoch (>= 1e9) é
        # intradiário, número pequeno é dia relativo à criação da coleção.
        interday = source["queue"] == 3 or (source["queue"] not in (1, 3) and int(source["due"]) < 1_000_000_000)
        if interday:
            return "day_learn", _due_from_anki(crt, source["due"])
        return "learn", datetime.fromtimestamp(int(source["due"]), SP)
    except (OverflowError, OSError, ValueError):
        return "learn", now.astimezone(SP)  # vencimento ilegível: entra já disponível, nunca como novo


_QUEUE_OVERRIDES = {-1: "suspended", -2: "sched_buried", -3: "user_buried"}


def _card_memory(raw: Any) -> dict:
    """Ler a memória FSRS que o próprio Anki guarda em ``cards.data`` (entrada hostil: só números plausíveis).

    Args:
        raw: Texto JSON da coluna ``data``.

    Returns:
        Subconjunto de ``s`` (estabilidade), ``d`` (dificuldade), ``lrt`` (última revisão, em segundos) e ``ks``
        (passo de aprendizado, gravado só pelo nosso exportador). Vazio se não houver ``s`` e ``d``.
    """
    try:
        data = json.loads(raw or "{}")
    except (TypeError, ValueError, RecursionError):
        return {}
    limits = {"s": (0.001, 36_500), "d": (1, 10), "lrt": (1, 32_503_680_000), "ks": (0, 1000)}
    if not isinstance(data, dict):
        return {}
    found = {key: data[key] for key, (low, high) in limits.items()
             if isinstance(data.get(key), (int, float)) and low <= data[key] <= high}
    return found if "s" in found and "d" in found else {"ks": found["ks"]} if "ks" in found else {}


def _scheduling_for_card(source: Mapping[str, Any], replay: dict | None, crt: int, now: datetime) -> dict:
    """Estado de agendamento (colunas de ``anki_cards``) de um card importado SEM reiniciar.

    Se o pacote traz a memória FSRS do próprio Anki (``data``), ela e as colunas do card mandam: nada é
    recalculado. Senão, com revisões reproduzidas, usa o estado FSRS final. Sem revisões, converte o estado do próprio Anki:
    revisão (``type 2``) usa intervalo e vencimento em dias; aprendendo (``type 1``) e reaprendendo (``type 3``)
    mantêm a fila de aprendizado com o vencimento em São Paulo; só o que é novo de verdade fica ``new``.
    Em qualquer caso, a fila de origem manda: suspenso (``-1``) continua suspenso e enterrado (``-2``/``-3``)
    continua enterrado, guardando em ``prev_queue`` a fila real para o desfazer depois.
    """
    ease = max(1300, int(source["factor"] or 2500))
    base = {"legacy_ease": ease / 1000.0, "reps": int(source["reps"] or 0), "lapses": int(source["lapses"] or 0),
            "prev_queue": None, "buried_until_day": None}
    ivl = float(source["ivl"]) if source["ivl"] and source["ivl"] > 0 else 0.0
    difficulty = fsrs.clamp(10 - 9 * fsrs.clamp((ease - 1300) / 2200, 0.0, 1.0), 1.0, 10.0)
    memory = _card_memory(source["data"])
    if "s" in memory:  # o replay abaixo só serve para coleções SM-2, que não guardam a memória
        replay = None
    if replay is not None:
        last = replay["last_review_at"]
        learning = replay["last_rating"] == 1 or source["type"] in (1, 3)
        state = {**base, "queue": "learn" if learning else "review", "step_index": 0,
                 "due_at": last + timedelta(minutes=10) if learning else last + timedelta(days=replay["interval_days"]),
                 "interval_days": 0.0 if learning else replay["interval_days"], "stability": replay["stability"],
                 "difficulty": replay["difficulty"], "last_review_at": last,
                 "reps": max(base["reps"], replay["reps"]), "lapses": max(base["lapses"], replay["lapses"])}
        # Aprendizado entre dias: queue 3, ou suspenso/enterrado (<0) de um card em (re)aprendizado cujo ``due`` é um
        # número de dia relativo (epoch >= 1e9 seria intradiário). Mantém day_learn com o vencimento em São Paulo.
        negative_interday = (source["queue"] is not None and source["queue"] < 0 and source["type"] in (1, 3)
                             and 0 <= int(source["due"]) < 1_000_000_000)
        if source["queue"] == 3 or negative_interday:
            state.update(queue="day_learn", due_at=_due_from_anki(crt, source["due"]), interval_days=0.0)
    elif source["type"] == 2 and ivl > 0:
        due = _due_from_anki(crt, source["due"])
        state = {**base, "queue": "review", "step_index": 0, "due_at": due, "interval_days": ivl, "stability": ivl,
                 "difficulty": difficulty, "last_review_at": due - timedelta(days=ivl)}
    elif source["type"] == 1:  # aprendendo pela primeira vez: ainda não há memória FSRS
        queue, due = _learn_due(source, crt, now)
        state = {**base, "queue": queue, "step_index": 0, "due_at": due, "interval_days": 0.0, "stability": None,
                 "difficulty": None, "last_review_at": None}
    elif source["type"] == 3:  # reaprendendo (já tinha sido aprendido): mantém a memória pelo intervalo anterior
        queue, due = _learn_due(source, crt, now)
        state = {**base, "queue": queue, "step_index": 0, "due_at": due, "interval_days": 0.0,
                 "stability": ivl or None, "difficulty": difficulty if ivl else None,
                 "last_review_at": due - timedelta(minutes=10), "lapses": max(base["lapses"], 1)}
    else:
        state = {**base, "queue": "new", "step_index": 0, "due_at": None, "interval_days": 0.0, "stability": None,
                 "difficulty": None, "last_review_at": None, "reps": 0, "lapses": 0}
    if state["queue"] != "new":
        if state["queue"] in ("learn", "day_learn"):
            state.update(interval_days=ivl, step_index=int(memory.get("ks", 0)))
        if "s" in memory:
            state.update(stability=float(memory["s"]), difficulty=float(memory["d"]))
        if "lrt" in memory:
            state["last_review_at"] = datetime.fromtimestamp(memory["lrt"], SP)
    override = _QUEUE_OVERRIDES.get(int(source["queue"] if source["queue"] is not None else 0))
    if override:
        state["prev_queue"] = state["queue"]
        state["queue"] = override
        if override == "sched_buried":
            state["buried_until_day"] = now.astimezone(SP).date() + timedelta(days=1)
    return state


# ── gravação de notas (comum ao .apkg e ao CSV) ───────────────────────────────────────────────────────────────


def _unique_names(names: Sequence[str]) -> list[str]:
    """Garante nomes de campo únicos (``Campo``, ``Campo (2)``...)."""
    seen: dict[str, int] = {}
    out: list[str] = []
    for raw in names:
        base = (raw or "Campo").strip() or "Campo"
        seen[base] = seen.get(base, 0) + 1
        out.append(base if seen[base] == 1 else f"{base} ({seen[base]})")
    return out


def _ensure_notetype(cur: Any, mid: int, spec: Mapping[str, Any], warnings: list[str],
                     original: Mapping[str, Any] | None = None) -> tuple[dict, bool]:
    """Acha o NoteType pelo ``anki_mid`` ou o cria. Devolve ``(linha, criado)``.

    Um NoteType que já existe NÃO é alterado (a pessoa pode tê-lo personalizado). Exceção: se uma mídia do pacote foi
    renomeada (``original`` ≠ ``spec`` em CSS/templates) e o tipo existente não aponta para o nome novo, as notas
    deste pacote ganham um tipo VARIANTE (``anki_mid`` nulo, nome desambiguado e determinístico), preservando o antigo.
    """
    # Duas importações paralelas numa coleção vazia: a segunda espera a primeira terminar e então reaproveita o tipo.
    key = int.from_bytes(hashlib.sha256(f"kurisu-cards:notetype:{mid}".encode()).digest()[:8], "big", signed=True)
    cur.execute("SELECT pg_advisory_xact_lock(%s)", (key,))
    names = _unique_names([f["name"] for f in spec["fields"]])
    fields = tools._norm_fields([{**f, "name": n} for f, n in zip(spec["fields"], names)])  # noqa: SLF001
    first = names[0] if names else "Campo"
    raw_templates = [{**t, "qfmt": t["qfmt"] or "{{" + first + "}}"} for t in spec["templates"]] or [
        {"name": "Cartão 1", "qfmt": "{{" + first + "}}", "afmt": "{{FrontSide}}"}]
    templates_ = tools._norm_templates(raw_templates)  # noqa: SLF001
    sort_idx = spec["sort_field_idx"] if 0 <= spec["sort_field_idx"] < len(fields) else 0
    name = spec["name"] or "Importado"
    if NATIVE_MID_BASE < mid < NATIVE_MID_BASE + 100:  # tipo nativo exportado por nós volta a ser o nativo
        mid = NATIVE_MID_BASE - mid
    cur.execute("SELECT * FROM anki_notetypes WHERE anki_mid = %s AND deleted_at IS NULL", (mid,))
    row = cur.fetchone()
    if not row and USER_MID_BASE < mid < NATIVE_MID_BASE:  # tipo criado aqui: reconhecido por id, nome e campos
        cur.execute("SELECT * FROM anki_notetypes WHERE id = %s AND anki_mid IS NULL AND name = %s AND deleted_at IS NULL",
                    (mid - USER_MID_BASE, name))
        row = cur.fetchone()
        if row and [f["name"] for f in row["fields"]] != names:
            row = None
    anki_mid: int | None = mid
    if row:
        renamed = original is not None and (original["css"], original["templates"]) != (spec["css"], spec["templates"])
        if not (renamed and (row["css"] != spec["css"] or row["templates"] != templates_)):
            if [f["name"] for f in row["fields"]] != names:
                warnings.append(f"O tipo de nota «{row['name']}» já existia com campos diferentes; foi mantido como está.")
            return row, False
        # Variante: o digest do conteúdo no nome faz a reimportação achar a mesma variante (e não criar outra a cada vez).
        digest = hashlib.sha256(json.dumps([spec["css"], templates_], sort_keys=True).encode()).hexdigest()[:8]
        name = f"{name} (mídia {digest})"
        anki_mid = None
        cur.execute("SELECT * FROM anki_notetypes WHERE anki_mid IS NULL AND name = %s AND deleted_at IS NULL", (name,))
        variant = cur.fetchone()
        if variant:
            return variant, False
        warnings.append(f"O tipo de nota «{row['name']}» já existia com outra fonte/CSS; as notas deste pacote usam «{name}».")
    cur.execute(
        """
        INSERT INTO anki_notetypes (anki_mid, name, kind, fields, templates, css, sort_field_idx)
        VALUES (%s, %s, %s, %s, %s, %s, %s) RETURNING *
        """,
        (anki_mid, name, spec["kind"], psycopg2.extras.Json(fields), psycopg2.extras.Json(templates_),
         spec["css"], sort_idx),
    )
    return cur.fetchone(), True


# O Anki nasceu em 2006: um id menor que isso não é um instante em milissegundos.
_FIRST_ANKI_MS = 1_136_073_600_000


def _created_from_id(anki_id: int, now: datetime) -> datetime | None:
    """Ler a criação original no id do Anki (que é o instante da criação, em milissegundos).

    Args:
        anki_id: Id da nota ou do card no pacote.
        now: Momento da importação; um dia de folga aceita relógio adiantado.

    Returns:
        O instante com fuso, ou ``None`` se o id não é uma data plausível (fica a data da importação).
    """
    latest = int((now + timedelta(days=1)).timestamp() * 1000)
    return datetime.fromtimestamp(anki_id / 1000, SP) if _FIRST_ANKI_MS <= anki_id <= latest else None


def _upsert_note(cur: Any, notetype: Mapping[str, Any], guid: str, fields: Mapping[str, str], tags: Sequence[str],
                 *, policy: str = "skip", kurisu_notes: str = "",
                 created_at: datetime | None = None) -> tuple[int, str, dict]:
    """Cria a nota ou trata a duplicata (mesmo ``guid``) de forma atômica.

    O ``INSERT ... ON CONFLICT (guid) DO NOTHING`` decide quem cria: dois commits paralelos do mesmo GUID novo
    resultam em UMA criação e uma duplicata, sem erro. Na duplicata vale a política escolhida:

    * ``skip`` (padrão): mantém a nota como está;
    * ``update``: troca os campos, SOMA as etiquetas e corrige a criação; ``kurisu_notes`` nunca é tocado.

    ``created_at`` é a criação original no Anki; ``None`` deixa a data da importação (ou a que já estava).

    A data de edição do Anki NÃO é comparada com a da Makima (não são o mesmo relógio): quem decide é a política.

    Returns:
        ``(note_id, "created" | "updated" | "kept", campos_persistidos)``; os campos devolvidos são os que
        realmente ficaram no banco (os vínculos de mídia nascem deles, nunca do pacote descartado).
    """
    derived = tools._derive(notetype, fields, kurisu_notes)  # noqa: SLF001
    cur.execute(
        """
        INSERT INTO anki_notes (guid, notetype_id, fields, kurisu_notes, sort_field, checksum, tags, search_text, created_at)
        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, COALESCE(%s, NOW())) ON CONFLICT (guid) DO NOTHING RETURNING id
        """,
        (guid, notetype["id"], psycopg2.extras.Json(dict(fields)), kurisu_notes, derived["sort_field"], derived["checksum"],
         list(tags), derived["search_text"], created_at),
    )
    created = cur.fetchone()
    if created:
        return created["id"], "created", dict(fields)
    cur.execute("SELECT id, kurisu_notes, tags, fields FROM anki_notes WHERE guid = %s FOR UPDATE", (guid,))
    existing = cur.fetchone()
    if policy != "update":
        return existing["id"], "kept", existing["fields"] or {}
    derived = tools._derive(notetype, fields, existing["kurisu_notes"])  # noqa: SLF001
    merged = list(dict.fromkeys([*existing["tags"], *tags]))
    cur.execute(
        """
        UPDATE anki_notes SET notetype_id = %s, fields = %s, sort_field = %s, checksum = %s, tags = %s, search_text = %s,
               created_at = COALESCE(%s, created_at), updated_at = NOW()
         WHERE id = %s
        """,
        (notetype["id"], psycopg2.extras.Json(dict(fields)), derived["sort_field"], derived["checksum"], merged,
         derived["search_text"], created_at, existing["id"]),
    )
    return existing["id"], "updated", dict(fields)


def _refuse_nul(collection: Collection) -> None:
    """Recusa o pacote inteiro (erro amigável) se algum texto importável trouxer NUL."""
    if (tools.has_bad_text(collection.notetypes) or tools.has_bad_text(collection.decks)
            or any(tools.has_bad_text([r["guid"], r["tags"], r["flds"]]) for r in collection.iter_notes())):
        raise PackageError("O pacote tem caracteres inválidos (NUL) e não pôde ser importado.")


# ── preview e commit do .apkg ─────────────────────────────────────────────────────────────────────────────────


def _guid_conflicts(cur: Any, guids: Sequence[str]) -> int:
    """Quantos ``guid`` do pacote já existem no banco (em lotes, para não estourar parâmetros)."""
    total = 0
    for start in range(0, len(guids), 1000):
        cur.execute("SELECT COUNT(*) AS n FROM anki_notes WHERE guid = ANY(%s)", (list(guids[start:start + 1000]),))
        total += cur.fetchone()["n"]
    return total


def preview_apkg(path: str | Path, filename: str | None = None) -> dict:
    """Passo 1: validar o pacote, resumir o conteúdo e guardá-lo sob um ``import_token`` (TTL de 30 min).

    NADA é gravado no banco.

    Args:
        path: Caminho do ``.apkg``/``.colpkg`` já salvo em disco (será movido para o staging).
        filename: Nome original (só informativo).

    Returns:
        ``{"status": "ok", "import_token", "expires_in_seconds", "kind": "apkg", "format", "schema", "decks": [...],
        "counts": {...}, "guid_conflicts", "has_revlog", "warnings": [...]}`` ou erro.
    """
    try:
        cleanup_expired()
        with tempfile.TemporaryDirectory(prefix="kurisu_cards_prev_") as work, Package(path, work) as package:
            package.verify_budget()  # estourou? recusa agora, sem emitir token
            collection = package.open_collection()
            try:
                _refuse_nul(collection)
                summary = _summarize(collection, package)
            finally:
                collection.close()
            with tools._cursor() as cur:  # noqa: SLF001
                conflicts = _guid_conflicts(cur, summary.pop("guids"))
        token = _stage(path, "apkg", filename)
        return {"status": "ok", "import_token": token, "expires_in_seconds": IMPORT_TTL_SECONDS, "kind": "apkg",
                "format": package.format, "schema": collection.schema, "guid_conflicts": conflicts, **summary}
    except cards_schema.SchemaLockTimeout:
        raise  # banco travado: não é pacote inválido
    except PackageError as exc:
        return tools._err(exc.message, exc.status)  # noqa: SLF001
    except Exception:  # noqa: BLE001 — nunca vazar detalhe interno para o cliente
        logger.exception("Cards: falha ao pré-visualizar pacote.")
        return tools._err("Não foi possível ler o pacote. Confira se é um .apkg válido.")  # noqa: SLF001


def _summarize(collection: Collection, package: Package) -> dict:
    """Contagens do preview: baralhos, tipos de nota, notas, cards, mídias, revlog e avisos."""
    decks: dict[str, dict[str, int]] = {}
    cards_per_note: set[tuple[str, int]] = set()
    n_cards = 0
    for card in collection.iter_cards():
        did = card["odid"] if card["odid"] else card["did"]
        name = collection.decks.get(did, "Importado")
        entry = decks.setdefault(name, {"cards": 0, "notes": 0})
        entry["cards"] += 1
        if (name, card["nid"]) not in cards_per_note:
            cards_per_note.add((name, card["nid"]))
            entry["notes"] += 1
        n_cards += 1
    guids: list[str] = []
    referenced: set[str] = set()
    for note in collection.iter_notes():
        guids.append(note["guid"])
        referenced.update(
            name for names in templates.list_media(note["flds"]).values() for name in names)
    available = set(package.media.values())
    missing = sorted(referenced - available)
    warnings = [f"Mídia citada nas notas mas ausente do pacote: {n}" for n in missing[:MAX_WARNINGS]]
    return {
        "guids": guids,
        "decks": [{"name": n, **c} for n, c in sorted(decks.items())],
        "counts": {"decks": len(decks), "notetypes": len(collection.notetypes), "notes": len(guids), "cards": n_cards,
                   "media": len(package.media), "missing_media": len(missing)},
        "has_revlog": collection.count("revlog") > 0,
        "warnings": warnings,
    }


def commit_apkg(import_token: str, reset_scheduling: bool = True, duplicate_policy: str = "skip") -> dict:
    """Passo 2: consumir o token (uma única vez) e gravar baralhos, tipos de nota, notas, cards e mídias.

    Args:
        import_token: Token devolvido por :func:`preview_apkg`.
        reset_scheduling: ``True`` (padrão) começa todos os cards como novos no FSRS-6; ``False`` reproduz o
            histórico de revisões do Anki pelo FSRS-6.
        duplicate_policy: ``skip`` (padrão) mantém as notas que já existem (mesmo ``guid``); ``update`` troca os
            campos, soma etiquetas e corrige a data de criação. ``kurisu_notes`` nunca é alterado.

    Returns:
        ``{"status": "ok", "decks", "notetypes_created", "notes_created", "notes_updated", "notes_kept",
        "cards_created", "media_imported", "media_skipped", "revlog_imported", "warnings": [...]}`` ou erro.
    """
    if duplicate_policy not in DUPLICATE_POLICIES:
        return tools._err("Política de duplicadas inválida: use «skip» ou «update».")  # noqa: SLF001
    try:
        cleanup_expired()  # limpa abandonados mesmo sem tráfego de preview
        origin, taken, meta = _consume(import_token)
    except PackageError as exc:
        return tools._err(exc.message, exc.status)  # noqa: SLF001
    if meta.get("kind") != "apkg":
        _give_back(origin, taken)
        return tools._err("Este token é de outro tipo de importação.")  # noqa: SLF001
    try:
        with tempfile.TemporaryDirectory(prefix="kurisu_cards_imp_") as work, Package(taken / "package.bin", work) as package:
            collection = package.open_collection()
            try:
                result = _commit_collection(collection, package, bool(reset_scheduling), duplicate_policy)
            finally:
                collection.close()
    except cards_schema.SchemaLockTimeout:
        _give_back(origin, taken)  # o token continua valendo para a nova tentativa
        raise
    except PackageError as exc:
        _give_back(origin, taken)
        return tools._err(exc.message, exc.status)  # noqa: SLF001
    except Exception:  # noqa: BLE001
        _give_back(origin, taken)
        logger.exception("Cards: falha ao importar pacote.")
        return tools._err("Não foi possível importar o pacote agora. Nada foi gravado; tente de novo.")  # noqa: SLF001
    shutil.rmtree(taken, ignore_errors=True)
    _release(taken, discard=True)
    return {"status": "ok", **result}


def _prepare_media(package: Package) -> tuple[list[media.PreparedMedia], list[str], int, set[str]]:
    """Valida e envia ao armazenamento as mídias do pacote, ANTES de qualquer ``INSERT``, em lotes de memória limitada.

    Cada lote lê (em série, o ZIP não é thread-safe), valida, envia em paralelo o que o catálogo ainda não tem e
    **libera os bytes**: só metadados leves (:meth:`media.PreparedMedia.slim`) seguem para o commit.

    Returns:
        ``(preparadas e enviadas — sem bytes, avisos, quantas foram puladas, nomes que falharam)``. Um nome que
        falhou NUNCA pode ser ligado a um objeto homônimo antigo do catálogo.
    """
    storage = media.get_storage()
    warnings: list[str] = []
    skipped = 0
    ready: list[media.PreparedMedia] = []
    failed: set[str] = set()  # nomes de arquivo do pacote que não chegaram ao bucket
    sent: set[str] = set()  # sha256 já tratados neste pacote (mesmo conteúdo com nomes diferentes sobe uma vez)
    batch: list[media.PreparedMedia] = []
    batch_bytes = 0

    def flush(pool: concurrent.futures.ThreadPoolExecutor) -> None:
        nonlocal batch, batch_bytes, skipped
        known = media.already_stored(p.sha256 for p in batch) | sent
        pending: dict[str, concurrent.futures.Future] = {}  # um envio por conteúdo, mesmo com nomes diferentes
        for item in batch:
            if item.sha256 not in known and item.sha256 not in pending:
                pending[item.sha256] = pool.submit(_safe_upload, item, storage)
        outcomes = {sha: future.result() for sha, future in pending.items()}
        for item in batch:
            outcome = outcomes.get(item.sha256, item)  # sem envio = já estava no catálogo
            if isinstance(outcome, str):
                warnings.append(outcome)
                failed.add(item.filename)
                skipped += 1
            else:
                sent.add(item.sha256)
                ready.append(item.slim())
        batch, batch_bytes = [], 0

    with concurrent.futures.ThreadPoolExecutor(max_workers=UPLOAD_WORKERS) as pool:
        for zip_name, filename in list(package.media.items()):
            try:
                data = package.read_media(zip_name)
                if data is None:
                    warnings.append(f"Mídia ausente no pacote: {filename}")
                    failed.add(filename)
                    skipped += 1
                    continue
                prepared = media.prepare(data, filename)
            except BudgetExceeded:
                raise
            except ValueError as exc:
                warnings.append(f"Mídia ignorada ({filename}): {exc}")
                failed.add(filename)
                skipped += 1
                continue
            batch.append(prepared)
            batch_bytes += prepared.size
            if batch_bytes >= MEDIA_BATCH_BYTES or len(batch) >= MEDIA_BATCH_ITEMS:
                flush(pool)
        if batch:
            flush(pool)
    return ready, warnings, skipped, failed


def _safe_upload(prepared: media.PreparedMedia, storage: media.MediaStorage) -> media.PreparedMedia | str:
    """Envia uma mídia; falha de rede vira texto de aviso (não derruba a importação inteira)."""
    try:
        media.upload(prepared, storage)
        return prepared
    except RuntimeError:
        logger.warning("Cards: armazenamento de mídia indisponível.", exc_info=True)
        raise PackageError(media.STORAGE_UNAVAILABLE) from None  # bucket não configurado: aborta tudo, nada foi gravado
    except Exception:  # noqa: BLE001 — rede/credencial do GCS
        logger.warning("Cards: falha ao enviar mídia ao GCS.", exc_info=True)
        return f"Mídia não enviada ({prepared.filename}): falha de rede."


def _commit_collection(collection: Collection, package: Package, reset: bool, policy: str = "skip") -> dict:
    """Grava tudo numa transação só (mídias já enviadas antes)."""
    _refuse_nul(collection)
    package.verify_budget()  # nenhum objeto sobe ao bucket se um lote posterior estouraria o orçamento
    ready, warnings, skipped, failed = _prepare_media(package)
    now = datetime.now(timezone.utc)
    stats = {"notes_created": 0, "notes_updated": 0, "notes_kept": 0, "cards_created": 0, "revlog_imported": 0,
             "notetypes_created": 0}
    revlog_by_card: dict[int, list[dict]] = {}
    if not reset:
        for r in collection.iter_revlog():
            revlog_by_card.setdefault(r["cid"], []).append({
                "at": datetime.fromtimestamp(r["id"] / 1000, timezone.utc), "rating": r["ease"], "type": r["type"],
                "duration_ms": min(int(r["time"] or 0), 60_000), "source_id": r["id"]})
    with tools._cursor() as cur:  # noqa: SLF001
        media_ids: dict[str, int] = {}  # nome FINAL (o que está no catálogo) → id
        renames: dict[str, str] = {}  # nome no pacote → nome final, quando houve colisão com outro conteúdo
        for prepared in ready:
            # Mesmo nome com outro conteúdo? A mídia nova ganha um nome distinto e determinístico; a do outro baralho fica intocada.
            res = media.register(cur, prepared, "import", rename_on_conflict=True)
            if res["status"] != "ok":  # nenhum nome livre: não conta como importada e não pode ser ligada
                failed.add(prepared.filename)
                skipped += 1
                warnings.append(f"Mídia {prepared.filename} não importada: já existe outra com o mesmo nome e conteúdo diferente.")
                continue
            final = res["media"]["filename"]
            media_ids[final] = res["media"]["id"]
            if final != prepared.filename:
                renames[prepared.filename] = final
                warnings.append(f"Já existia uma mídia chamada {prepared.filename} com outro conteúdo; a do pacote foi salva como {final}.")
        types: dict[int, dict] = {}
        for mid, spec in collection.notetypes.items():
            # O campo das anotações da Kurisu não é do tipo de nota: ele volta para ``kurisu_notes``.
            spec = {**spec, "fields": [f for f in spec["fields"] if not f.get("kurisu")]}
            original = spec
            if renames:  # templates e CSS (ex.: @font-face) passam a apontar para o nome novo
                spec = {**spec, "css": media.rewrite_text(spec["css"], renames),
                        "templates": [{**t, "qfmt": media.rewrite_text(t["qfmt"], renames),
                                       "afmt": media.rewrite_text(t["afmt"], renames)} for t in spec["templates"]]}
            types[mid], created = _ensure_notetype(cur, mid, spec, warnings, original)
            stats["notetypes_created"] += int(created)
        deck_ids: dict[int, int] = {}
        notes: dict[int, tuple[int, str, str]] = {}  # id no pacote → (id aqui, o que aconteceu, guid)
        for row in collection.iter_notes():
            nt = types.get(row["mid"])
            if nt is None:
                warnings.append(f"Nota {row['id']} ignorada: tipo de nota ausente.")
                continue
            names = [f["name"] for f in nt["fields"]]
            source_fields = collection.notetypes[row["mid"]]["fields"]
            source_names = _unique_names([f["name"] for f in source_fields])
            values = row["flds"].split("\x1f")
            by_name = {n: (values[i] if i < len(values) else "") for i, n in enumerate(source_names)}
            fields = media.rewrite_references({n: by_name.get(n, "") for n in names}, renames)
            tags = [t for t in row["tags"].split() if t]
            kurisu = next((values[i] for i, f in enumerate(source_fields) if f.get("kurisu") and i < len(values)), "")
            note_id, outcome, persisted = _upsert_note(cur, nt, row["guid"], fields, tags, policy=policy,
                                                       kurisu_notes=html.unescape(kurisu.replace("<br>", "\n")),
                                                       created_at=_created_from_id(row["id"], now))
            stats[f"notes_{outcome}"] += 1
            notes[row["id"]] = (note_id, outcome, row["guid"])
            # Os vínculos nascem do que ficou GRAVADO (numa nota "mantida", os campos do pacote foram descartados).
            if outcome != "kept":  # nota mantida: vínculos existentes ficam intactos (nem apagar nem excluir falhas do pacote)
                media.sync_note_media(cur, note_id, persisted, media_ids, exclude=failed)
        counters: dict[int, int] = {}
        cards = sorted(collection.iter_cards(), key=lambda c: (c["type"] != 0, c["due"], c["id"]))
        for card in cards:
            if card["nid"] not in notes:
                continue
            note_id, outcome, guid = notes[card["nid"]]
            created_at = _created_from_id(card["id"], now)
            did = card["odid"] if card["odid"] else card["did"]
            if did not in deck_ids:
                name = collection.decks.get(did, "Importado")
                # Nome que já é de um baralho filtrado: importar ao lado, porque filtrado não recebe cards.
                cur.execute("SELECT 1 FROM anki_decks WHERE is_filtered AND deleted_at IS NULL AND name = %s", (name.split("::")[0],))
                if cur.fetchone():
                    name = "Importado::" + name
                deck_ids[did] = tools._ensure_deck_path(cur, name, None, None)  # noqa: SLF001
            deck_id = deck_ids[did]
            if deck_id not in counters:
                cur.execute("SELECT COALESCE(MAX(due_order), 0) AS m FROM anki_cards WHERE deck_id = %s", (deck_id,))
                counters[deck_id] = cur.fetchone()["m"]
            counters[deck_id] += 1
            replay = None if reset else replay_to_fsrs(revlog_by_card.get(card["id"], []))
            state = (_scheduling_for_card(card, replay, collection.crt, now) if not reset else
                     {"queue": "new", "step_index": 0, "due_at": None, "interval_days": 0.0, "stability": None,
                      "difficulty": None, "last_review_at": None, "reps": 0, "lapses": 0,
                      "prev_queue": None, "buried_until_day": None,
                      "legacy_ease": max(1300, int(card["factor"] or 2500)) / 1000.0})
            cur.execute(
                """
                INSERT INTO anki_cards (note_id, template_ord, deck_id, queue, prev_queue, buried_until_day, due_order,
                                        step_index, due_at, interval_days, stability, difficulty, last_review_at, reps,
                                        lapses, legacy_ease, flag, created_at)
                VALUES (%(n)s, %(o)s, %(d)s, %(queue)s, %(prev_queue)s, %(buried_until_day)s, %(order)s, %(step_index)s,
                        %(due_at)s, %(interval_days)s, %(stability)s, %(difficulty)s, %(last_review_at)s, %(reps)s,
                        %(lapses)s, %(legacy_ease)s, %(flag)s, COALESCE(%(created_at)s, NOW()))
                ON CONFLICT (note_id, template_ord) DO NOTHING RETURNING id
                """,
                {**state, "n": note_id, "o": card["ord"], "d": deck_id, "order": counters[deck_id], "created_at": created_at,
                 "flag": int(card["flags"] or 0) & 7},
            )
            created = cur.fetchone()
            if not created:
                if outcome == "updated" and created_at:  # card que já existia: só a data muda, nunca o agendamento
                    cur.execute("UPDATE anki_cards SET created_at = %s, updated_at = NOW() WHERE note_id = %s"
                                " AND template_ord = %s AND created_at <> %s",
                                (created_at, note_id, card["ord"], created_at))
                continue
            stats["cards_created"] += 1
            if replay is not None:
                stats["revlog_imported"] += _insert_revlog(cur, created["id"], deck_id, guid, replay["steps"])
            stats["revlog_imported"] += _insert_revlog(cur, created["id"], deck_id, guid,
                                                       _history_only(revlog_by_card.get(card["id"], [])))
    return {"decks": len(deck_ids), "media_imported": len(media_ids), "media_skipped": skipped, "media_renamed": len(renames),
            "warnings": warnings[:MAX_WARNINGS], "warnings_total": len(warnings), "reset_scheduling": reset, **stats}


def _history_only(entries: Sequence[Mapping[str, Any]]) -> list[dict]:
    """Respostas em baralho filtrado e registros manuais: ficam no histórico, sem mexer na memória FSRS."""
    return [{"at": e["at"], "rating": e["rating"], "review_type": _REVIEW_TYPES[e["type"]], "interval_days": 0.0,
             "last_interval_days": 0.0, "stability_before": None, "stability_after": None, "difficulty_before": None,
             "difficulty_after": None, "elapsed_days": 0.0, "duration_ms": e["duration_ms"], "source_id": e["source_id"]}
            for e in entries if e["rating"] in (1, 2, 3, 4) and e["type"] in (3, 4)]


def _insert_revlog(cur: Any, card_id: int, deck_id: int, guid: str, steps: Sequence[Mapping[str, Any]]) -> int:
    """Grava o histórico reproduzido. O ``client_rev_id`` é determinístico (``guid`` + id do Anki): reimportar não duplica."""
    inserted = 0
    for step in steps:
        rev = uuid.uuid5(uuid.NAMESPACE_URL, f"kurisu-cards:anki-revlog:{guid}:{step['source_id']}")
        cur.execute(
            """
            INSERT INTO anki_revlog (client_rev_id, card_id, deck_id, reviewed_at, rating, review_type, interval_days,
                                     last_interval_days, stability_before, stability_after, difficulty_before,
                                     difficulty_after, elapsed_days, duration_ms)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s) ON CONFLICT (client_rev_id) DO NOTHING
            """,
            (str(rev), card_id, deck_id, step["at"], step["rating"], step["review_type"], step["interval_days"],
             step["last_interval_days"], step["stability_before"], step["stability_after"], step["difficulty_before"],
             step["difficulty_after"], step["elapsed_days"], step["duration_ms"]),
        )
        inserted += cur.rowcount
    return inserted


# ── CSV / TSV ─────────────────────────────────────────────────────────────────────────────────────────────────

_SEPARATORS = {"tab": "\t", "comma": ",", "semicolon": ";", "space": " ", "pipe": "|", "colon": ":"}


def _parse_csv(raw: bytes) -> tuple[list[list[str]], str, bool]:
    """Lê CSV/TSV: devolve ``(linhas, separador, html)``. Entende as diretivas ``#separator:tab`` e ``#html:true`` do Anki."""
    if len(raw) > MAX_CSV_BYTES:
        raise PackageError("O arquivo passa do tamanho máximo aceito.")
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = raw.decode("cp1252", "replace")
    directives: dict[str, str] = {}
    lines = []
    for line in text.splitlines():
        if line.startswith("#") and ":" in line[:30] and not lines:
            key, _, value = line[1:].partition(":")
            directives[key.strip().lower()] = value.strip()
        else:
            lines.append(line)
    body = "\n".join(lines)
    sample = body.split("\n", 1)[0]
    separator = _SEPARATORS.get(directives.get("separator", ""), "")
    if not separator:
        counts = {s: sample.count(s) for s in ("\t", ";", ",")}
        separator = max(counts, key=lambda s: counts[s]) if any(counts.values()) else ","
    rows = []
    for row in csv.reader(io.StringIO(body), delimiter=separator):
        if row:
            rows.append(row)
        if len(rows) > MAX_CSV_ROWS:
            raise PackageError("O arquivo tem linhas demais.")
    return rows, separator, directives.get("html", "false").lower() == "true"


def preview_csv(path: str | Path, filename: str | None = None) -> dict:
    """Passo 1 do CSV/TSV: detectar separador e colunas e guardar sob um ``import_token`` (nada é gravado).

    Returns:
        ``{"status": "ok", "import_token", "kind": "csv", "delimiter", "columns", "rows", "sample", "html"}`` ou erro.
    """
    try:
        cleanup_expired()
        size = Path(path).stat().st_size
        if size > MAX_CSV_BYTES:
            raise PackageError("O arquivo passa do tamanho máximo aceito.")
        rows, separator, is_html = _parse_csv(Path(path).read_bytes())
        if not rows:
            raise PackageError("O arquivo não tem linhas.")
        width = max(len(r) for r in rows)
        token = _stage(path, "csv", filename)
        return {"status": "ok", "import_token": token, "expires_in_seconds": IMPORT_TTL_SECONDS, "kind": "csv",
                "delimiter": {"\t": "tab", ",": "comma", ";": "semicolon"}.get(separator, separator), "html": is_html,
                "columns": [str(c) for c in rows[0]] + [f"Coluna {i + 1}" for i in range(len(rows[0]), width)],
                "rows": len(rows), "sample": rows[:5], "warnings": []}
    except PackageError as exc:
        return tools._err(exc.message, exc.status)  # noqa: SLF001
    except Exception:  # noqa: BLE001
        logger.exception("Cards: falha ao pré-visualizar CSV.")
        return tools._err("Não foi possível ler o arquivo.")  # noqa: SLF001


def commit_csv(import_token: str, notetype_id: int, deck_id: int, field_map: Mapping[str, int],
               tags_column: int | None = None, has_header: bool = True, duplicate_policy: str = "skip") -> dict:
    """Passo 2 do CSV/TSV: criar (ou atualizar) uma nota por linha.

    O ``guid`` é derivado do conteúdo do campo de ordenação, então reimportar o mesmo arquivo atualiza em vez de duplicar.

    Args:
        import_token: Token do preview.
        notetype_id: Tipo de nota de destino.
        deck_id: Baralho dos cards.
        field_map: ``{nome_do_campo: índice_da_coluna}`` (0 = primeira coluna).
        tags_column: Coluna com etiquetas separadas por espaço (opcional).
        has_header: ``True`` pula a primeira linha.
        duplicate_policy: ``skip`` (padrão) mantém a nota que já existe; ``update`` troca os campos.

    Returns:
        ``{"status": "ok", "notes_created", "notes_updated", "notes_kept", "cards_created", "skipped", "warnings"}`` ou erro.
    """
    if duplicate_policy not in DUPLICATE_POLICIES:
        return tools._err("Política de duplicadas inválida: use «skip» ou «update».")  # noqa: SLF001
    try:
        cleanup_expired()
        origin, taken, meta = _consume(import_token)
    except PackageError as exc:
        return tools._err(exc.message, exc.status)  # noqa: SLF001
    if meta.get("kind") != "csv":
        _give_back(origin, taken)
        return tools._err("Este token é de outro tipo de importação.")  # noqa: SLF001
    try:
        rows, _, is_html = _parse_csv((taken / "package.bin").read_bytes())
        result = _commit_rows(rows[1:] if has_header else rows, is_html, notetype_id, deck_id, field_map, tags_column, duplicate_policy)
    except cards_schema.SchemaLockTimeout:
        _give_back(origin, taken)  # o token continua valendo para a nova tentativa
        raise
    except PackageError as exc:
        _give_back(origin, taken)
        return tools._err(exc.message, exc.status)  # noqa: SLF001
    except Exception:  # noqa: BLE001
        _give_back(origin, taken)
        logger.exception("Cards: falha ao importar CSV.")
        return tools._err("Não foi possível importar o arquivo agora. Nada foi gravado; tente de novo.")  # noqa: SLF001
    shutil.rmtree(taken, ignore_errors=True)
    _release(taken, discard=True)
    return {"status": "ok", **result}


def _commit_rows(rows: Sequence[Sequence[str]], is_html: bool, notetype_id: int, deck_id: int,
                 field_map: Mapping[str, int], tags_column: int | None, policy: str = "skip") -> dict:
    """Grava as linhas do CSV numa transação."""
    stats = {"notes_created": 0, "notes_updated": 0, "notes_kept": 0, "cards_created": 0, "skipped": 0}
    warnings: list[str] = []
    with tools._cursor() as cur:  # noqa: SLF001
        cur.execute("SELECT * FROM anki_notetypes WHERE id = %s AND deleted_at IS NULL", (notetype_id,))
        notetype = cur.fetchone()
        if not notetype:
            raise PackageError("Tipo de nota não encontrado.", "not_found")
        cur.execute("SELECT 1 FROM anki_decks WHERE id = %s AND deleted_at IS NULL AND NOT is_filtered", (deck_id,))
        if not cur.fetchone():
            raise PackageError("Baralho não encontrado.", "not_found")
        names = [f["name"] for f in notetype["fields"]]
        if not isinstance(field_map, Mapping) or not field_map or set(field_map) - set(names):
            raise PackageError("Mapeie as colunas para campos que existem neste tipo de nota.")
        if any(not isinstance(i, int) or isinstance(i, bool) or i < 0 for i in field_map.values()):
            raise PackageError("Os índices de coluna precisam ser inteiros maiores ou iguais a 0.")
        sort_name = names[notetype["sort_field_idx"]] if notetype["sort_field_idx"] < len(names) else names[0]
        if sort_name not in field_map:
            raise PackageError(f"Mapeie uma coluna para o campo «{sort_name}» (ele identifica cada nota).")
        for row in rows:
            def cell(index: int) -> str:
                """Conteúdo da coluna (vazio se a linha é curta); texto puro vira HTML seguro."""
                raw = row[index] if index < len(row) else ""
                return raw if is_html else html.escape(raw).replace("\n", "<br>")

            fields = {n: (cell(field_map[n]) if n in field_map else "") for n in names}
            key = tools._strip_html(fields[sort_name])  # noqa: SLF001
            ords = tools._card_ords(notetype, fields)  # noqa: SLF001
            if not key or not ords:
                stats["skipped"] += 1
                continue
            guid = "csv-" + hashlib.sha1(f"{notetype_id}:{key}".encode("utf-8")).hexdigest()[:20]
            tags = tools._clean_tags(row[tags_column].split()) if tags_column is not None and tags_column < len(row) else []  # noqa: SLF001
            if tools.has_bad_text([fields, tags]):
                raise PackageError("O arquivo tem caracteres inválidos (NUL) e não pôde ser importado.")
            note_id, outcome, persisted = _upsert_note(cur, notetype, guid, fields, tags, policy=policy)
            stats[f"notes_{outcome}"] += 1
            before = _count_cards(cur, note_id)
            tools._insert_cards(cur, note_id, deck_id, ords)  # noqa: SLF001
            stats["cards_created"] += _count_cards(cur, note_id) - before
            media.sync_note_media(cur, note_id, persisted)
    return {**stats, "warnings": warnings}


def _count_cards(cur: Any, note_id: int) -> int:
    """Quantos cards ativos a nota tem."""
    cur.execute("SELECT COUNT(*) AS n FROM anki_cards WHERE note_id = %s AND deleted_at IS NULL", (note_id,))
    return cur.fetchone()["n"]


# ── despacho por tipo (usado pelo router) ─────────────────────────────────────────────────────────────────────


def preview_import(path: str | Path, filename: str | None = None) -> dict:
    """Preview que escolhe o fluxo pela extensão: ``.csv``/``.tsv``/``.txt`` → CSV; o resto → pacote do Anki."""
    if (filename or "").lower().endswith((".csv", ".tsv", ".txt")):
        return preview_csv(path, filename)
    return preview_apkg(path, filename)


def commit_import(import_token: str, reset_scheduling: bool = True, notetype_id: int | None = None,
                  deck_id: int | None = None, field_map: Mapping[str, int] | None = None,
                  tags_column: int | None = None, has_header: bool = True, duplicate_policy: str = "skip") -> dict:
    """Commit que decide pelo tipo guardado no token (``apkg`` ou ``csv``), sem consumir o token antes da hora."""
    if not isinstance(import_token, str) or not _TOKEN_RE.match(import_token):
        return tools._err("Token de importação inválido, expirado ou já usado.", "not_found")  # noqa: SLF001
    meta_file = staging_root() / import_token / "meta.json"
    try:
        kind = json.loads(meta_file.read_text("utf-8")).get("kind")
    except (OSError, ValueError):
        return tools._err("Token de importação inválido, expirado ou já usado.", "not_found")  # noqa: SLF001
    if kind == "csv":
        if notetype_id is None or deck_id is None or not field_map:
            return tools._err("Informe notetype_id, deck_id e field_map para importar o CSV.")  # noqa: SLF001
        return commit_csv(import_token, notetype_id, deck_id, field_map, tags_column, has_header, duplicate_policy)
    return commit_apkg(import_token, reset_scheduling, duplicate_policy)
