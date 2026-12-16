"""Consultar o RAG local da Kurisu direto no terminal (spec 085) — "query markdown": acessa os DOIS corpora.

Usage:
    python -m scripts.qmd "algoritmo caixa d'água hábitos"
    python -m scripts.qmd "higiene do sono" --tema neurociencia --top 8
    python -m scripts.qmd "o que fiz esta semana" --json

No VPS: docker exec makima-web python -m scripts.qmd "sua pergunta"
"""

from __future__ import annotations

import argparse
import json
import sys

from agents.kurisu.rag_local import config, querylog, search


def main(argv: list[str] | None = None) -> int:
    """Buscar e imprimir os trechos (resumidos) ou o JSON completo.

    Args:
        argv: Argumentos (``None`` = ``sys.argv``).

    Returns:
        0 se achou algo; 1 se vazio ou indisponível.
    """
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("pergunta")
    ap.add_argument("--tema")
    ap.add_argument("--tag")
    ap.add_argument("--domain")
    ap.add_argument("--corpus", choices=list(config.CORPORA), help="limita a um corpus (padrão: os dois)")
    ap.add_argument("--top", type=int, default=5)
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args(argv)

    # Sem --corpus busca nos DOIS corpora (biblioteca e memória operacional): é isso que o `qmd` tem de diferente do MCP externo.
    corpora = (args.corpus,) if args.corpus else config.CORPORA
    # Marca no log de buscas que o consumidor foi o terminal, para não misturar com Hermes/webapp nas métricas.
    with querylog.consumidor("qmd"):
        r = search.buscar(args.pergunta, corpora=corpora, domain=args.domain, tema=args.tema, tag=args.tag, limite=args.top)
    # A busca direta em search.buscar não passa pela fachada, então registramos no log à mão (latência = embed + banco).
    querylog.registrar(fn="base", motor=r.get("motor"), query=args.pergunta, status=r["status"],
                       latency_ms=(r.get("embed_ms") or 0) + (r.get("db_ms") or 0), embed_ms=r.get("embed_ms"),
                       db_ms=r.get("db_ms"), n_trechos=len(r["trechos"]),
                       top_score=max((t["score"] for t in r["trechos"]), default=None))
    # O log é gravado em fila; num script curto precisamos esvaziá-la antes de sair, senão o registro se perde.
    querylog.drenar()
    if args.json:
        print(json.dumps(r, ensure_ascii=False, indent=2, default=str))
    else:
        print(f"[{r['status']}] motor={r.get('motor')} embed={r.get('embed_ms')}ms banco={r.get('db_ms')}ms")
        for i, t in enumerate(r["trechos"], start=1):
            # cosseno é None quando a busca caiu para só-texto (sem embeddings); por isso o teste antes do round().
            s = t["scores"]
            print(f"\n{i}. {t['header']}  (cos={s['cosseno'] if s['cosseno'] is None else round(s['cosseno'], 3)} rrf={s['rrf']:.4f})")
            if t.get("url"):
                print(f"   {t['url']}")
            # Tira o cabeçalho (1ª linha) e mostra só o começo do trecho, numa linha, para caber no terminal.
            print("   " + t["texto"].split("\n", 1)[-1][:300].replace("\n", " "))
    return 0 if r["status"] == "ok" else 1


if __name__ == "__main__":
    sys.exit(main())
