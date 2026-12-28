"""Anexos do Caderno (spec 080, fatia 4 · US5): imagem e PDF guardados fora do texto e citados por ``![[anexos/…]]``.

O arquivo vai para o GCS (o container não tem disco persistente); o Postgres guarda só a linha (caminho, tipo, tamanho,
sha256). O mesmo conteúdo enviado duas vezes reaproveita a linha e o objeto (dedup por sha256). Quem serve o arquivo é o
webapp, com sessão (``GET /api/kurisu/attachments/{id}``) — nunca uma URL pública, que vazaria anotações privadas.

O tipo vem dos **primeiros bytes** do arquivo, não do ``Content-Type`` que o cliente mandou. SVG fica de fora: é XML com
script e, servido pelo mesmo domínio, viraria XSS.

Usage:
    >>> from agents.kurisu.notes import attachments
    >>> attachments.sniff(b"\\x89PNG\\r\\n\\x1a\\n....")
    'image/png'
"""

from __future__ import annotations

import hashlib
import logging
import os
import re
import uuid
from datetime import datetime
from zoneinfo import ZoneInfo

from agents.kurisu.notes import paths, tools as T

logger = logging.getLogger(__name__)

PREFIX = paths.ATTACH_PREFIX   # como o texto e o vault do Obsidian enxergam o arquivo
GCS_PREFIX = "caderno/anexos/"  # onde o objeto mora no bucket (KURISU_ATTACHMENTS_BUCKET, sem lifecycle de expiração)
MAX_BYTES = 20 * 1024 * 1024  # 20 MB (contrato)

# tipo detectado → extensão do arquivo
TYPES = {
    "image/png": ".png",
    "image/jpeg": ".jpg",
    "image/gif": ".gif",
    "image/webp": ".webp",
    "image/avif": ".avif",
    "application/pdf": ".pdf",
}
_GENERIC_NAME = re.compile(r"^(image|imagem|blob|unnamed|screenshot|captura)?\d*$", re.IGNORECASE)


# ── motor puro (sem banco nem rede) ──────────────────────────────────────────────────────────────────────────────

def sniff(data: bytes) -> str | None:
    """Tipo do arquivo pelos primeiros bytes; ``None`` se não é um dos aceitos."""
    # Verifica assinaturas binárias (magic bytes) nos primeiros 16 bytes — nunca confia no Content-Type.
    head = data[:16]
    if head.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if head.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if head.startswith((b"GIF87a", b"GIF89a")):
        return "image/gif"
    if head[:4] == b"RIFF" and head[8:12] == b"WEBP":
        return "image/webp"
    if head[4:8] == b"ftyp" and head[8:12] in (b"avif", b"avis"):
        return "image/avif"
    if head.startswith(b"%PDF-"):
        return "application/pdf"
    return None


def base_name(filename: str | None, mime: str, now: datetime) -> str:
    """Nome do arquivo no vault: o original (limpo), ou ``Imagem AAAA-MM-DD HHMMSS`` para o nome genérico do navegador."""
    ext = TYPES[mime]
    # Substitui nomes genéricos de clipboard/print por um carimbo local legível no vault.
    stem = os.path.splitext(os.path.basename((filename or "").replace("\\", "/")))[0].strip()
    if not stem or _GENERIC_NAME.match(stem):
        local = now.astimezone(ZoneInfo("America/Sao_Paulo"))
        stem = ("PDF " if mime == "application/pdf" else "Imagem ") + local.strftime("%Y-%m-%d %H%M%S")
    return paths.safe_filename(stem, 120) + ext


def unique_name(taken: set[str], wanted: str) -> str:
    """``foto.png`` → ``foto (2).png`` se já existe (sem diferenciar maiúsculas, como o vault)."""
    low = {t.lower() for t in taken}
    if wanted.lower() not in low:
        return wanted
    stem, ext = os.path.splitext(wanted)
    n = 2
    while f"{stem} ({n}){ext}".lower() in low:
        n += 1
    return f"{stem} ({n}){ext}"


# ── GCS ──────────────────────────────────────────────────────────────────────────────────────────────────────────

def _bucket():
    """Bucket do GCS só dos anexos (``KURISU_ATTACHMENTS_BUCKET``). Levanta ``RuntimeError`` se não estiver configurado.

    NÃO reaproveita o bucket do backup: ele tem lifecycle de 30 dias e apagaria os anexos em silêncio.
    """
    name = os.environ.get("KURISU_ATTACHMENTS_BUCKET")
    if not name:
        raise RuntimeError("Os anexos ainda não estão configurados (falta o bucket do GCS).")
    from google.cloud import storage  # noqa: PLC0415 — só quando há anexo
    from google.oauth2 import service_account  # noqa: PLC0415
    import json  # noqa: PLC0415

    creds_json = os.environ.get("GCP_CREDENTIALS_JSON", "")
    if creds_json:
        creds = service_account.Credentials.from_service_account_info(
            json.loads(creds_json), scopes=["https://www.googleapis.com/auth/devstorage.read_write"])
        client = storage.Client(project=os.environ["GCP_PROJECT_ID"], credentials=creds)
    else:
        client = storage.Client()
    return client.bucket(name)


def _key(sha: str, mime: str) -> str:
    # Prefixa com os 2 primeiros hex do sha256 (sharding) para evitar diretórios planos enormes no bucket.
    return f"{GCS_PREFIX}{sha[:2]}/{sha}{TYPES[mime]}"


# ── persistência ─────────────────────────────────────────────────────────────────────────────────────────────────

def _public(row: dict) -> dict:
    """Montar a versão pública do anexo, sem os campos internos do banco"""
    return {"id": row["id"], "path": row["path"], "mime": row["mime"], "size": row["size"],
            "sha256": row["sha256"], "created_at": T._iso(row["created_at"])}  # noqa: SLF001


def _known(cur, sha: str, private: bool) -> dict | None:
    """O anexo que já existe com este conteúdo. Pedido como privado, ele passa a ser; o contrário nunca acontece sozinho."""
    cur.execute("UPDATE kurisu_attachments SET private = private OR %s WHERE sha256 = %s RETURNING *", (private, sha))
    return cur.fetchone()


def store(data: bytes, filename: str | None = None, private: bool = False) -> dict:
    """Guardar um anexo. Devolve ``{"status": "ok", "attachment": {id, path, mime, size, …}, "reused": bool}``.

    ``private`` = nunca sai da Makima (fica fora do espelho Git).
    Nada é gravado se o arquivo passa do limite, é de um tipo não aceito ou o bucket não está configurado.
    """
    # 1. Validação rápida em memória (vazio, tamanho, magic bytes) antes de tocar banco ou GCS.
    if not data:
        return T._err("O arquivo está vazio.")  # noqa: SLF001
    if len(data) > MAX_BYTES:
        return T._err(f"O arquivo passa do limite de {MAX_BYTES // (1024 * 1024)} MB.")  # noqa: SLF001
    mime = sniff(data)
    if not mime:
        return T._err("Tipo de arquivo não aceito. Use imagem (PNG, JPG, GIF, WebP, AVIF) ou PDF.")  # noqa: SLF001
    sha = hashlib.sha256(data).hexdigest()

    # 2. Deduplicação otimista: se o mesmo sha256 já existe, evita re-upload para o GCS.
    with T._cursor() as cur:  # noqa: SLF001
        row = _known(cur, sha, private)
        if row:
            return {"status": "ok", "attachment": _public(row), "reused": True}

    try:   # primeiro o objeto, depois a linha: uma linha nunca aponta para um objeto que não existe
        _bucket().blob(_key(sha, mime)).upload_from_string(data, content_type=mime)
    except RuntimeError as exc:
        return T._err(str(exc))  # noqa: SLF001
    except Exception:  # noqa: BLE001 — rede/credencial do GCS
        logger.warning("Caderno: falha ao enviar um anexo ao GCS.", exc_info=True)
        return T._err("Não foi possível guardar o anexo agora. Tente de novo.")  # noqa: SLF001

    with T._cursor() as cur:  # noqa: SLF001
        cur.execute("SELECT pg_advisory_xact_lock(780002)")   # dois envios ao mesmo tempo não disputam o mesmo nome
        # Re-checa o sha256 sob o advisory lock para cobrir corrida entre dois uploads simultâneos.
        row = _known(cur, sha, private)
        if row:
            return {"status": "ok", "attachment": _public(row), "reused": True}
        cur.execute("SELECT path FROM kurisu_attachments")
        taken = {r["path"][len(PREFIX):] for r in cur.fetchall()}
        name = unique_name(taken, base_name(filename, mime, datetime.now(ZoneInfo("UTC"))))
        cur.execute(
            """INSERT INTO kurisu_attachments (id, path, gcs_key, mime, size, sha256, private)
               VALUES (%s, %s, %s, %s, %s, %s, %s) RETURNING *""",
            (str(uuid.uuid4()), PREFIX + name, _key(sha, mime), mime, len(data), sha, private))
        return {"status": "ok", "attachment": _public(cur.fetchone()), "reused": False}


def _find(attachment_id: str | None = None, path: str | None = None) -> dict | None:
    """Acha um anexo pelo id ou pelo caminho (``None`` se não existir)."""
    with T._cursor() as cur:  # noqa: SLF001
        if attachment_id is not None:
            cur.execute("SELECT * FROM kurisu_attachments WHERE id = %s", (attachment_id,))
        else:
            cur.execute("SELECT * FROM kurisu_attachments WHERE lower(path) = lower(%s)", (path or "",))
        return cur.fetchone()


def read(attachment_id: str | None = None, path: str | None = None, *, shareable: bool = False) -> dict:
    """Ler um anexo (por id ou por caminho ``anexos/x.png``): ``{"status": "ok", "attachment": {…}, "data": bytes}``.

    ``shareable`` = o conteúdo vai sair da Makima: anexo privado é recusado.
    """
    row = _find(attachment_id, path)
    if not row:
        return T._err("Anexo não encontrado.")  # noqa: SLF001
    if shareable and row["private"]:
        return T._err("Este anexo é protegido e não sai da Makima.")  # noqa: SLF001
    try:
        data = _bucket().blob(row["gcs_key"]).download_as_bytes()
    except RuntimeError as exc:
        return T._err(str(exc))  # noqa: SLF001
    except Exception:  # noqa: BLE001
        logger.warning("Caderno: falha ao ler um anexo do GCS.", exc_info=True)
        return T._err("Não foi possível abrir o anexo agora.")  # noqa: SLF001
    return {"status": "ok", "attachment": _public(row), "data": data}
