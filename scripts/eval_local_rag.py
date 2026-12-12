"""Avaliar o RAG com as perguntas-ouro (spec 085): grava Recall@5 e MRR em ``rag_eval_runs``.

As perguntas ficam em ``tests/fixtures/rag_golden.yaml`` (escritas pelo Gustavo). A avaliação usa o backend ativo
(``RAG_BACKEND``): rode uma vez com ``RAG_BACKEND=vertex`` para ter a linha de base e outra com ``local`` para comparar.

Usage:
    python -m scripts.eval_local_rag
    RAG_BACKEND=vertex python -m scripts.eval_local_rag --no-aviso
"""

from __future__ import annotations

import argparse
import json
import sys

from agents.kurisu.rag_local import metrics


def main(argv: list[str] | None = None) -> int:
    """Rodar a avaliação e imprimir o resultado.

    Args:
        argv: Argumentos (``None`` = ``sys.argv``).

    Returns:
        0 sempre que a avaliação rodou (ou não havia perguntas); 1 se o Recall@5 ficou abaixo do mínimo.
    """
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--no-aviso", action="store_true", help="não grava aviso na Central de Avisos")
    ap.add_argument("--trigger", default="cli", choices=["scheduler", "manual", "cli"])
    args = ap.parse_args(argv)
    r = metrics.executar_avaliacao(trigger=args.trigger, avisar=not args.no_aviso)
    if r is None:
        print(f"Sem perguntas-ouro em {metrics.GOLDEN_PATH} — nada avaliado.")
        return 0
    print(json.dumps(r, ensure_ascii=False, indent=2, default=str))
    return 0 if r["recall"] >= metrics.RECALL_MINIMO else 1


if __name__ == "__main__":
    sys.exit(main())
