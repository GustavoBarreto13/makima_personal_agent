"""Backup do volume `hermes_data` do Hermes → Google Cloud Storage.

O volume guarda o que NÃO está no Postgres: o pareamento do WhatsApp, a memória
(`MEMORY.md`/`USER.md`), as sessões (`state.db`), `webhook_subscriptions.json`,
os crons e o `auth.json`. Se a VPS morrer sem esta cópia, o pareamento do WhatsApp
precisa ser refeito do zero.

O volume é montado SOMENTE-LEITURA no container do scheduler (`/hermes_data`), então
este script nunca altera nada do Hermes: ele só lê, compacta e envia.

Atenção: o arquivo gerado contém credenciais (auth.json, .env do perfil). O bucket
`makima-backups` é privado, igual ao dump do Postgres. Não compartilhe o arquivo.

Usage:
    HERMES_DATA_DIR=/hermes_data python -m scripts.backup_hermes_data
"""

import datetime
import os
import sys
import tarfile
import tempfile

# Reaproveita o cliente do GCS do backup do Postgres (mesma autenticação).
from scripts.backup_postgres import _gcs_client

# Pastas que são só cache/recriáveis: ficam de fora para o backup ser pequeno e rápido.
EXCLUDED_DIRS = {
    "cache",
    "audio_cache",
    "image_cache",
    "lazy-packages",
    "bin",
    "sandboxes",
    "logs",
    "backups",
    # Recriáveis: caches de pacotes/modelos e o código da ponte do WhatsApp (node_modules),
    # que vem da imagem do Hermes. O que importa do WhatsApp é `whatsapp/session`.
    "home",
    "scripts",
    ".cache",
    ".npm",
    ".local",
}


def should_exclude(relative_path: str) -> bool:
    """Decide se um caminho (relativo ao volume) deve ficar fora do backup.

    Args:
        relative_path: Caminho relativo à raiz do volume, ex.: "cache/x.bin".

    Returns:
        True se o primeiro nível do caminho é uma pasta de cache/recriável.

    Example:
        >>> should_exclude("cache/modelo.bin")
        True
        >>> should_exclude("whatsapp/session/creds.json")
        False
    """
    # Pega só a primeira pasta do caminho ("cache/x.bin" -> "cache").
    top_level = relative_path.split("/", 1)[0]
    # Arquivos soltos de cache na raiz (ex.: models_dev_cache.json, .models_dev_cache_x.tmp).
    if "models_dev_cache" in top_level or top_level.endswith("_models_cache.json"):
        return True
    return top_level in EXCLUDED_DIRS


def build_archive(source_dir: str, archive_path: str) -> int:
    """Compacta o volume em um .tar.gz, ignorando caches.

    Args:
        source_dir: Pasta onde o volume está montado (somente leitura).
        archive_path: Caminho do .tar.gz a criar.

    Returns:
        Quantidade de arquivos incluídos no backup.

    Raises:
        FileNotFoundError: Se a pasta de origem não existe (volume não montado).
    """
    if not os.path.isdir(source_dir):
        raise FileNotFoundError(
            f"Pasta {source_dir} não existe — o volume hermes_data está montado no scheduler?"
        )

    included = 0

    def _filter(info: tarfile.TarInfo) -> tarfile.TarInfo | None:
        """Filtro do tar: devolve None para pular o item."""
        # O nome vem como "hermes_data/cache/x"; tira o prefixo para decidir.
        relative = info.name.split("/", 1)[1] if "/" in info.name else ""
        if relative and should_exclude(relative):
            return None
        nonlocal included
        if info.isfile():
            included += 1
        return info

    with tarfile.open(archive_path, "w:gz", compresslevel=6) as tar:
        tar.add(source_dir, arcname="hermes_data", filter=_filter)
    return included


def run_backup() -> None:
    """Gera o .tar.gz do volume e envia para o GCS em `hermes/`.

    Raises:
        FileNotFoundError: Se o volume não está montado.
        RuntimeError: Se o arquivo gerado for suspeitosamente pequeno (< 10 KB).
    """
    bucket_name = os.environ.get("GCS_BACKUP_BUCKET", "makima-backups")
    source_dir = os.environ.get("HERMES_DATA_DIR", "/hermes_data")

    # Nome com data/hora: nunca sobrescreve um backup anterior.
    timestamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
    gcs_path = f"hermes/hermes_data_{timestamp}.tar.gz"

    print(f"Iniciando backup do hermes_data a partir de {source_dir}")

    with tempfile.TemporaryDirectory() as tmpdir:
        archive_path = os.path.join(tmpdir, "hermes_data.tar.gz")
        files = build_archive(source_dir, archive_path)
        size = os.path.getsize(archive_path)
        print(f"Arquivos incluídos: {files} — tamanho: {size / 1024:.1f} KB")

        # Um backup quase vazio quase sempre significa volume errado/vazio: falha alto.
        if size < 10 * 1024:
            raise RuntimeError(f"Backup suspeito: só {size} bytes. Volume montado corretamente?")

        bucket = _gcs_client().bucket(bucket_name)
        bucket.blob(gcs_path).upload_from_filename(archive_path)
        print(f"✓ Backup enviado: gs://{bucket_name}/{gcs_path}")


if __name__ == "__main__":
    try:
        run_backup()
    except Exception as exc:  # noqa: BLE001 — queremos código de saída ≠ 0 em qualquer falha
        print(f"ERRO no backup do hermes_data: {exc}", file=sys.stderr)
        sys.exit(1)
