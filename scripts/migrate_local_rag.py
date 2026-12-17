"""Criar as tabelas do RAG local da Kurisu (spec 085): rag_chunks, rag_sync_runs, rag_query_log, rag_query_daily, rag_eval_runs.

O schema é 100% idempotente (``IF NOT EXISTS``), então rodar duas vezes não faz mal. Exige o pgvector: o
``makima-db`` precisa estar na imagem ``pgvector/pgvector:pg15`` (versão da extensão ≥ 0.8, por causa do
``hnsw.iterative_scan`` usado nos filtros da busca).

Dry-run por padrão: só confere o ambiente e diz o que faria, sem gravar nada. Com ``--apply``, aplica o schema.

Usage:
    python -m scripts.migrate_local_rag            # dry-run
    python -m scripts.migrate_local_rag --apply    # grava

No VPS, rodar de dentro do container (o host do banco não resolve fora do Swarm):
    docker exec makima-web sh -c "cd /app && python -m scripts.migrate_local_rag --apply"
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from agents.db import get_conn

# Arquivo com o schema do RAG local.
SCHEMA = Path(__file__).resolve().parents[1] / "agents" / "kurisu" / "rag_local" / "schema_pg.sql"

# Versão mínima do pgvector (hnsw.iterative_scan chegou na 0.8.0).
PGVECTOR_MINIMO = (0, 8, 0)

# Tabelas que o schema cria (para o relatório).
TABELAS = ("rag_chunks", "rag_sync_runs", "rag_query_log", "rag_query_daily", "rag_eval_runs")


def parse_versao(texto: str | None) -> tuple[int, ...]:
    """Transformar ``"0.8.1"`` em ``(0, 8, 1)`` para comparar versões.

    Args:
        texto: Versão como texto (``None`` ou vazio = desconhecida).

    Returns:
        Tupla de inteiros; vazia quando não há versão.

    Example:
        >>> parse_versao("0.8.1")
        (0, 8, 1)
        >>> parse_versao(None)
        ()
    """
    if not texto:
        return ()
    # Extrai apenas os dígitos de cada segmento para tolerar sufixos como "0.8.1-rc1".
    partes = []
    for p in texto.split("."):
        digitos = "".join(c for c in p if c.isdigit())
        partes.append(int(digitos) if digitos else 0)
    return tuple(partes)


def conferir_pgvector(cur) -> tuple[bool, str]:
    """Dizer se o pgvector está disponível e novo o bastante.

    Args:
        cur: Cursor psycopg2 ativo.

    Returns:
        ``(ok, mensagem)``: ``ok`` é ``False`` quando a extensão não existe na imagem ou é velha demais.
    """
    # Consulta `pg_available_extensions` para validar a imagem antes mesmo de rodar `CREATE EXTENSION`.
    cur.execute("SELECT default_version FROM pg_available_extensions WHERE name = 'vector'")
    linha = cur.fetchone()
    if not linha:
        return False, "extensão 'vector' indisponível — troque a imagem do makima-db para pgvector/pgvector:pg15"
    versao = parse_versao(linha[0])
    if versao < PGVECTOR_MINIMO:
        return False, f"pgvector {linha[0]} é velho demais (precisa ≥ {'.'.join(map(str, PGVECTOR_MINIMO))})"
    return True, f"pgvector {linha[0]} ok"


def main(argv: list[str] | None = None) -> int:
    """Rodar a migração.

    Args:
        argv: Argumentos da linha de comando (``None`` = ``sys.argv``).

    Returns:
        Código de saída: 0 em sucesso, 1 se o pgvector não serve.
    """
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--apply", action="store_true", help="grava o schema (sem isso é só um ensaio)")
    ap.add_argument("--dry-run", action="store_true", help="(padrão) só confere e relata")
    args = ap.parse_args(argv)

    with get_conn() as conn:
        with conn.cursor() as cur:
            ok, msg = conferir_pgvector(cur)
            print(f"[migrate_local_rag] {msg}")
            if not ok:
                return 1
            # Sem `--apply`, encerra antes de executar o DDL (dry-run seguro por padrão).
            if not args.apply:
                print(f"[migrate_local_rag] dry-run: criaria/confirmaria {', '.join(TABELAS)} (use --apply)")
                return 0
            # O arquivo SQL inteiro é idempotente (`IF NOT EXISTS`) e roda numa única transação.
            cur.execute(SCHEMA.read_text(encoding="utf-8"))
        conn.commit()
    print(f"[migrate_local_rag] schema aplicado: {', '.join(TABELAS)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
