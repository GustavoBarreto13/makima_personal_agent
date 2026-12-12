"""Sincronizar o índice do RAG local da Kurisu (spec 085): ``kurisu_notes`` + agentes → ``rag_chunks``.

Incremental por padrão (só o que mudou). Usado pelo job ``sync_local_rag`` do scheduler e, na mão, para o backfill
inicial ou para reindexar tudo (``--full``).

Usage:
    python -m scripts.sync_local_rag                  # ciclo incremental
    python -m scripts.sync_local_rag --dry-run        # só conta, não grava nem vetoriza
    python -m scripts.sync_local_rag --full           # reindexa tudo
    python -m scripts.sync_local_rag --grupos notas filmes

No VPS: docker exec makima-scheduler python -m scripts.sync_local_rag
"""

from __future__ import annotations

import argparse
import json
import sys

from agents.kurisu.rag_local import exporters, indexer


def main(argv: list[str] | None = None) -> int:
    """Rodar um ciclo e imprimir o resumo.

    Args:
        argv: Argumentos (``None`` = ``sys.argv``).

    Returns:
        0 se o ciclo terminou ``ok``/``partial``; 1 se deu erro ou já havia outro rodando.
    """
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--full", action="store_true", help="reindexa tudo, mesmo o que não mudou")
    ap.add_argument("--dry-run", action="store_true", help="só conta; não vetoriza nem grava")
    ap.add_argument("--grupos", nargs="*", choices=sorted(exporters.GRUPOS), help="limita a certos grupos")
    ap.add_argument("--trigger", default="cli", choices=["scheduler", "manual", "cli"])
    args = ap.parse_args(argv)
    resumo = indexer.sync(trigger=args.trigger, full=args.full, dry_run=args.dry_run, grupos=args.grupos)
    print(json.dumps(resumo, ensure_ascii=False, indent=2, default=str))
    return 0 if resumo["status"] in ("ok", "partial") else 1


if __name__ == "__main__":
    sys.exit(main())
