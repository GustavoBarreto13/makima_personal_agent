"""Fotos de pratos da Maomao (spec 084, US2): guardadas no GCS privado, nunca em URL pública.

Dado de saúde: o arquivo vai para um bucket privado e só o webapp, com sessão, entrega a
imagem (``GET /api/maomao/photos/{id}``). O Postgres guarda apenas os metadados. O mesmo
conteúdo enviado duas vezes reaproveita a linha e o objeto (dedup por SHA-256).

O tipo da imagem vem dos primeiros bytes do arquivo (não do ``Content-Type`` do cliente).

Usage:
    >>> from agents.maomao import attachments
    >>> attachments.sniff(b"\\x89PNG\\r\\n\\x1a\\n....")
    'image/png'
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
import uuid
from datetime import datetime
from typing import Any

from agents.maomao import models_pure as M

logger = logging.getLogger(__name__)

# Prefixo dos objetos no bucket e limite de tamanho (20 MB, igual ao Caderno).
GCS_PREFIX = "maomao/fotos/"
MAX_BYTES = 20 * 1024 * 1024
# Só imagens: PDF e GIF não fazem sentido para foto de prato.
TYPES = {"image/jpeg": ".jpg", "image/png": ".png", "image/webp": ".webp", "image/avif": ".avif"}


def sniff(data: bytes) -> str | None:
    """Descobrir o tipo da imagem pelos primeiros bytes (``None`` se não for aceito).

    Args:
        data: Conteúdo do arquivo.

    Returns:
        ``image/jpeg``, ``image/png``, ``image/webp``, ``image/avif`` ou ``None``.
    """
    head = data[:16]
    if head.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if head.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if head[:4] == b"RIFF" and head[8:12] == b"WEBP":
        return "image/webp"
    if head[4:8] == b"ftyp" and head[8:12] in (b"avif", b"avis"):
        return "image/avif"
    return None


def _bucket():
    """Abrir o bucket privado (``MAOMAO_ATTACHMENTS_BUCKET``, ou o da Kurisu como reserva).

    Raises:
        RuntimeError: Quando nenhum bucket está configurado.
    """
    name = os.environ.get("MAOMAO_ATTACHMENTS_BUCKET") or os.environ.get("KURISU_ATTACHMENTS_BUCKET")
    if not name:
        raise RuntimeError("As fotos ainda não estão configuradas (falta o bucket do GCS).")
    from google.cloud import storage  # noqa: PLC0415 — só carrega quando há foto
    from google.oauth2 import service_account  # noqa: PLC0415

    creds_json = os.environ.get("GCP_CREDENTIALS_JSON", "")
    if creds_json:
        creds = service_account.Credentials.from_service_account_info(
            json.loads(creds_json), scopes=["https://www.googleapis.com/auth/devstorage.read_write"])
        client = storage.Client(project=os.environ["GCP_PROJECT_ID"], credentials=creds)
    else:
        client = storage.Client()
    return client.bucket(name)


def _key(photo_id: str, mime: str, now: datetime) -> str:
    """Caminho do objeto no bucket: ``maomao/fotos/AAAA/MM/<uuid>.<ext>``."""
    return f"{GCS_PREFIX}{now:%Y/%m}/{photo_id}{TYPES[mime]}"


def store(data: bytes) -> dict[str, Any]:
    """Guardar uma foto: valida, deduplica por SHA-256, envia ao GCS e grava os metadados.

    Args:
        data: Bytes da imagem.

    Returns:
        ``{"status": "ok", "photo": {id, mime_type, size_bytes}, "reused": bool}`` ou erro em português.
    """
    # Import tardio de tools: evita ciclo (tools importa attachments para a tool de foto).
    from agents.maomao import tools as T  # noqa: PLC0415

    if not data:
        return T._err("A foto está vazia.")  # noqa: SLF001
    if len(data) > MAX_BYTES:
        return T._err(f"A foto passa do limite de {MAX_BYTES // (1024 * 1024)} MB.")  # noqa: SLF001
    mime = sniff(data)
    if not mime:
        return T._err("Tipo de arquivo não aceito. Use JPG, PNG, WebP ou AVIF.")  # noqa: SLF001
    sha = hashlib.sha256(data).hexdigest()

    existing = T._one("SELECT id, mime_type, size_bytes FROM maomao_photos WHERE sha256 = %s", (sha,))  # noqa: SLF001
    if existing:
        return {"status": "ok", "photo": existing, "reused": True}

    photo_id = str(uuid.uuid4())
    path = _key(photo_id, mime, datetime.now(M.TZ))
    try:
        # Primeiro o objeto, depois a linha: uma linha nunca aponta para um arquivo que não existe.
        _bucket().blob(path).upload_from_string(data, content_type=mime)
    except RuntimeError as exc:
        return T._err(str(exc))  # noqa: SLF001
    except Exception:  # noqa: BLE001 — rede/credencial do GCS
        logger.warning("Maomao: falha ao enviar foto ao GCS.", exc_info=True)
        return T._err("Não consegui guardar a foto agora. Tente de novo em instantes.")  # noqa: SLF001

    # ON CONFLICT cobre dois envios simultâneos do mesmo arquivo: vence o primeiro, o outro lê a linha dele.
    row = T._one(  # noqa: SLF001
        """
        INSERT INTO maomao_photos (id, sha256, gcs_path, mime_type, size_bytes)
        VALUES (%s, %s, %s, %s, %s)
        ON CONFLICT (sha256) DO UPDATE SET sha256 = EXCLUDED.sha256
        RETURNING id, mime_type, size_bytes
        """,
        (photo_id, sha, path, mime, len(data)),
    )
    return {"status": "ok", "photo": row, "reused": False}


def read(photo_id: str) -> dict[str, Any]:
    """Ler uma foto para entregar ao webapp autenticado.

    Args:
        photo_id: UUID da foto.

    Returns:
        ``{"status": "ok", "data": bytes, "mime": str}`` ou erro em português.
    """
    from agents.maomao import tools as T  # noqa: PLC0415

    try:
        uuid.UUID(str(photo_id))
    except ValueError:
        return T._err("Foto não encontrada.")  # noqa: SLF001
    row = T._one("SELECT gcs_path, mime_type FROM maomao_photos WHERE id = %s", (photo_id,))  # noqa: SLF001
    if not row:
        return T._err("Foto não encontrada.")  # noqa: SLF001
    try:
        data = _bucket().blob(row["gcs_path"]).download_as_bytes()
    except RuntimeError as exc:
        return T._err(str(exc))  # noqa: SLF001
    except Exception:  # noqa: BLE001
        logger.warning("Maomao: falha ao ler foto do GCS.", exc_info=True)
        return T._err("Não consegui abrir a foto agora.")  # noqa: SLF001
    return {"status": "ok", "data": data, "mime": row["mime_type"]}
