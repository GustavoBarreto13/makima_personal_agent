"""Qualidade e desempenho do RAG (spec 085, FR-011): agregado diário, avaliação das perguntas-ouro e avisos.

- ``agregar_dia``: transforma ``rag_query_log`` em uma linha por dia × consumidor em ``rag_query_daily`` (idempotente).
- ``purgar``: apaga do ``rag_query_log`` o que passou de 90 dias (o agregado fica para sempre).
- ``avaliar_perguntas``/``executar_avaliacao``: roda as perguntas-ouro (``tests/fixtures/rag_golden.yaml``) e grava
  Recall@5 e MRR em ``rag_eval_runs``.
- ``avisar_qualidade``/``avisar_desempenho``: avisos na Central de Avisos (``kurisu_rag_qualidade`` / ``kurisu_rag_desempenho``).

As contas (``recall_mrr``, ``posicao_do_acerto``, ``precisa_avisar_*``) são PURAS, testáveis sem banco.
"""

from __future__ import annotations

import json
import logging
import time
from datetime import date, timedelta
from pathlib import Path
from typing import Callable

from agents.db import get_conn
from agents.kurisu.rag_local import config

logger = logging.getLogger("kurisu.rag_local.metrics")

#: Onde ficam as perguntas-ouro (escritas pelo Gustavo, versionadas no Git).
GOLDEN_PATH = Path(__file__).resolve().parents[3] / "tests" / "fixtures" / "rag_golden.yaml"
# Limites de retenção e gatilhos de alerta de qualidade/desempenho do RAG local
RETENCAO_DIAS = 90
RECALL_MINIMO = 0.8
QUEDA_MAXIMA = 0.1
P95_MAXIMO_MS = 300
FTS_MAXIMO = 0.05
ERRO_MAXIMO = 0.01


def posicao_do_acerto(trechos: list[dict], esperado: list[str], k: int = 5) -> int | None:
    """Posição (1 a ``k``) do primeiro trecho que cita alguma das notas esperadas, ou ``None``.

    Um trecho "acerta" se algum texto esperado aparece (sem diferenciar maiúsculas) no caminho, no título, na fonte
    ou na URL dele.

    Example:
        >>> ts = [{"fonte": "Outra.md", "uri": "kurisu://a/b.md#0"}, {"fonte": "Caixa d'água.md", "uri": "kurisu://40 Biblioteca/Caixa.md#1"}]
        >>> posicao_do_acerto(ts, ["caixa d'água"])
        2
        >>> posicao_do_acerto(ts, ["inexistente"]) is None
        True
    """
    # Normaliza alvos para comparação case-insensitive nos metadados retornados
    alvos = [e.lower() for e in esperado if e]
    for i, t in enumerate(trechos[:k], start=1):
        # Concatena todos os identificadores possíveis do trecho (fonte, URI, cabeçalho, URL)
        campos = " ".join(str(t.get(c) or "") for c in ("fonte", "uri", "header", "url")).lower()
        if any(a in campos for a in alvos):
            return i
    return None


def recall_mrr(posicoes: list[int | None]) -> tuple[float, float]:
    """Recall@5 (fração com acerto) e MRR (média de 1/posição) de uma lista de posições.

    Example:
        >>> recall_mrr([1, None, 2, None])
        (0.5, 0.375)
        >>> recall_mrr([])
        (0.0, 0.0)
    """
    if not posicoes:
        return 0.0, 0.0
    # Filtra apenas consultas que acertaram dentro do top-k; erros entram no denominador como 0
    acertos = [p for p in posicoes if p]
    return len(acertos) / len(posicoes), sum(1.0 / p for p in acertos) / len(posicoes)


def precisa_avisar_qualidade(recall: float, anterior: float | None) -> bool:
    """Avisar se o Recall@5 ficou abaixo de 0,8 ou caiu mais de 0,1 contra a avaliação anterior.

    Example:
        >>> precisa_avisar_qualidade(0.75, None), precisa_avisar_qualidade(0.85, 0.97), precisa_avisar_qualidade(0.9, 0.92)
        (True, True, False)
    """
    return recall < RECALL_MINIMO or (anterior is not None and anterior - recall > QUEDA_MAXIMA)


def precisa_avisar_desempenho(p95_ms: int | None, pct_fts: float, pct_erro: float) -> list[str]:
    """Motivos para o aviso diário de desempenho (lista vazia = tudo bem).

    Example:
        >>> precisa_avisar_desempenho(120, 0.0, 0.0)
        []
        >>> len(precisa_avisar_desempenho(450, 0.08, 0.02))
        3
    """
    motivos = []
    if p95_ms is not None and p95_ms > P95_MAXIMO_MS:
        motivos.append(f"os 5% de buscas mais lentas levaram {p95_ms} ms (limite {P95_MAXIMO_MS} ms)")
    if pct_fts > FTS_MAXIMO:
        motivos.append(f"{pct_fts:.0%} das buscas caíram para só texto (o serviço de embeddings pode estar fora do ar)")
    if pct_erro > ERRO_MAXIMO:
        motivos.append(f"{pct_erro:.1%} das buscas deram erro")
    return motivos


def carregar_perguntas(caminho: Path = GOLDEN_PATH) -> list[dict]:
    """Ler as perguntas-ouro: lista de ``{pergunta, esperado: [...]}`` (arquivo ausente ou vazio = lista vazia)."""
    import yaml  # noqa: PLC0415

    if not Path(caminho).exists():
        return []
    dados = yaml.safe_load(Path(caminho).read_text(encoding="utf-8")) or {}
    itens = dados.get("perguntas", []) if isinstance(dados, dict) else []
    return [i for i in itens if isinstance(i, dict) and i.get("pergunta") and i.get("esperado")]


def _buscar_do_backend(pergunta: str) -> dict:
    """Busca pelo backend ativo (``RAG_BACKEND``): é o que o usuário realmente recebe."""
    from agents.kurisu.rag_local import querylog  # noqa: PLC0415
    from agents.kurisu.tools import buscar_na_base  # noqa: PLC0415

    # Evita poluir métricas de consumidores reais atribuindo a avaliação ao bucket "outro"
    with querylog.consumidor("outro"):
        return buscar_na_base(pergunta)


def avaliar_perguntas(perguntas: list[dict], buscar: Callable[[str], dict] = _buscar_do_backend, k: int = 5) -> dict:
    """Rodar as perguntas-ouro e calcular Recall@k, MRR, p95 de latência e quem errou.

    Args:
        perguntas: Itens de ``carregar_perguntas``.
        buscar: Função que responde no contrato ``{status, trechos}`` (padrão: o backend ativo).
        k: Quantos primeiros trechos contam.

    Returns:
        ``{n, recall, mrr, p95_ms, misses}`` — ``misses`` lista pergunta, esperado e o que veio.
    """
    posicoes: list[int | None] = []
    tempos: list[int] = []
    misses: list[dict] = []
    for item in perguntas:
        t0 = time.monotonic()
        try:
            resposta = buscar(item["pergunta"])
        except Exception as exc:  # noqa: BLE001 — pergunta que falha conta como erro
            resposta = {"status": "erro", "trechos": [], "mensagem": str(exc)}
        tempos.append(int((time.monotonic() - t0) * 1000))
        pos = posicao_do_acerto(resposta.get("trechos") or [], list(item["esperado"]), k)
        posicoes.append(pos)
        if pos is None:
            # Registra o que veio no top-k para facilitar diagnóstico de regressão
            misses.append({"pergunta": item["pergunta"], "esperado": item["esperado"],
                           "veio": [t.get("fonte") for t in (resposta.get("trechos") or [])[:k]]})
    recall, mrr = recall_mrr(posicoes)
    # p95 empírico sobre os tempos ordenados (com clamp para evitar IndexError em listas curtas)
    tempos.sort()
    p95 = tempos[min(len(tempos) - 1, int(len(tempos) * 0.95))] if tempos else None
    return {"n": len(perguntas), "recall": recall, "mrr": mrr, "p95_ms": p95, "misses": misses}


def executar_avaliacao(trigger: str = "scheduler", avisar: bool = True, perguntas: list[dict] | None = None) -> dict | None:
    """Avaliar as perguntas-ouro, gravar em ``rag_eval_runs`` e avisar se a qualidade caiu.

    Args:
        trigger: ``scheduler`` | ``manual`` | ``cli``.
        avisar: Se ``True``, grava o aviso ``kurisu_rag_qualidade`` quando for o caso.
        perguntas: Perguntas a usar (padrão: ``tests/fixtures/rag_golden.yaml``).

    Returns:
        O resultado de ``avaliar_perguntas`` + ``backend``, ou ``None`` quando não há perguntas-ouro.
    """
    perguntas = perguntas if perguntas is not None else carregar_perguntas()
    if not perguntas:
        logger.info("rag_eval: sem perguntas-ouro em %s — nada a avaliar", GOLDEN_PATH)
        return None
    resultado = avaliar_perguntas(perguntas)
    resultado["backend"] = config.backend()
    with get_conn() as conn, conn.cursor() as cur:
        # Busca a avaliação imediatamente anterior do mesmo backend para detectar queda relativa
        cur.execute("SELECT recall_at5 FROM rag_eval_runs WHERE backend = %s ORDER BY ran_at DESC LIMIT 1", (resultado["backend"],))
        anterior = cur.fetchone()
        resultado["anterior"] = anterior[0] if anterior else None
        cur.execute(
            "INSERT INTO rag_eval_runs (backend, embed_model, n_perguntas, recall_at5, mrr, p95_ms, misses, trigger_source) "
            "VALUES (%s, %s, %s, %s, %s, %s, %s::jsonb, %s)",
            (resultado["backend"], config.EMBED_MODEL_ID, resultado["n"], resultado["recall"], resultado["mrr"],
             resultado["p95_ms"], json.dumps(resultado["misses"]), trigger),
        )
    # Backend legado 'vertex' não dispara aviso para evitar ruído durante migração
    if avisar and resultado["backend"] != "vertex" and precisa_avisar_qualidade(resultado["recall"], resultado["anterior"]):
        _aviso_qualidade(resultado)
    return resultado


def _aviso_qualidade(r: dict) -> None:
    """Gravar o aviso ``kurisu_rag_qualidade`` na Central de Avisos (uma vez por avaliação)."""
    from notifications import store  # noqa: PLC0415

    erros = "\n".join(f"• {m['pergunta']}" for m in r["misses"][:10]) or "(nenhuma)"
    anterior = "" if r["anterior"] is None else f" (antes: {r['anterior']:.0%})"
    store.record(
        "kurisu_rag_qualidade", "A busca da Kurisu piorou",
        f"O acerto nas perguntas-ouro (Recall@5) ficou em {r['recall']:.0%}{anterior}.\n\nPerguntas que erraram:\n{erros}",
        link="/kurisu",
    )


def agregar_dia(dia: date) -> int:
    """Recalcular ``rag_query_daily`` de um dia (data local UTC-3). Idempotente.

    Args:
        dia: Dia (America/Sao_Paulo) a agregar.

    Returns:
        Quantas linhas (consumidores) foram gravadas.
    """
    with get_conn() as conn, conn.cursor() as cur:
        # Apaga e reinsere o dia inteiro na mesma transação para garantir idempotência
        cur.execute("DELETE FROM rag_query_daily WHERE dia = %s", (dia,))
        cur.execute(
            """
            INSERT INTO rag_query_daily (dia, consumer, n, p50_ms, p95_ms, pct_vazio, pct_fts, pct_erro, top_score_p50, jaccard_medio)
            SELECT %(dia)s, consumer, COUNT(*),
                   percentile_cont(0.5)  WITHIN GROUP (ORDER BY latency_ms)::int,
                   percentile_cont(0.95) WITHIN GROUP (ORDER BY latency_ms)::int,
                   AVG((status = 'vazio')::int)::real,
                   AVG((motor = 'fts')::int)::real,
                   AVG((status IN ('erro', 'indisponivel'))::int)::real,
                   percentile_cont(0.5) WITHIN GROUP (ORDER BY top_score)::real,
                   AVG((shadow->>'jaccard_top5')::float)::real
            FROM rag_query_log
            WHERE (created_at AT TIME ZONE 'America/Sao_Paulo')::date = %(dia)s
            GROUP BY consumer
            """,
            {"dia": dia},
        )
        return cur.rowcount


def purgar(dias: int = RETENCAO_DIAS) -> int:
    """Apagar de ``rag_query_log`` (e de ``rag_sync_runs`` além dos 500 últimos) o que passou da retenção.

    Returns:
        Quantas linhas de ``rag_query_log`` foram apagadas.
    """
    with get_conn() as conn, conn.cursor() as cur:
        cur.execute("DELETE FROM rag_query_log WHERE created_at < NOW() - make_interval(days => %s)", (dias,))
        apagadas = cur.rowcount
        # Mantém apenas os 500 ciclos de sync mais recentes para conter crescimento da tabela
        cur.execute("DELETE FROM rag_sync_runs WHERE id NOT IN (SELECT id FROM rag_sync_runs ORDER BY started_at DESC LIMIT 500)")
    return apagadas


def avisar_desempenho(dia: date) -> list[str]:
    """Olhar o dia agregado e gravar o aviso ``kurisu_rag_desempenho`` se algo passou do limite (no máx. 1 por dia).

    Args:
        dia: Dia já agregado por ``agregar_dia``.

    Returns:
        Os motivos do aviso (vazio = tudo bem).
    """
    with get_conn() as conn, conn.cursor() as cur:
        cur.execute(
            "SELECT percentile_cont(0.95) WITHIN GROUP (ORDER BY CASE WHEN backend = 'shadow' THEN (shadow->>'local_ms')::int ELSE latency_ms END)::int, "
            "COALESCE(AVG((CASE WHEN backend = 'shadow' THEN (shadow->>'motor_local') = 'fts' ELSE motor = 'fts' END)::int), 0), "
            "COALESCE(AVG((CASE WHEN backend = 'shadow' THEN COALESCE(shadow->>'local_status', 'erro') IN ('erro','indisponivel') ELSE status IN ('erro','indisponivel') END)::int), 0) "
            "FROM rag_query_log WHERE (created_at AT TIME ZONE 'America/Sao_Paulo')::date = %s "
            "AND (backend = 'local' OR (backend = 'shadow' AND shadow IS NOT NULL))",
            (dia,),
        )
        p95, fts, erro = cur.fetchone()
    motivos = precisa_avisar_desempenho(p95, float(fts), float(erro))
    if motivos:
        from notifications import store  # noqa: PLC0415

        # dedup_key por dia garante no máximo um aviso de desempenho por data
        store.record("kurisu_rag_desempenho", "A busca da Kurisu está lenta ou falhando",
                     f"Em {dia:%d/%m}: " + "; ".join(motivos) + ".", link="/kurisu",
                     dedup_key=f"kurisu_rag_desempenho:{dia.isoformat()}")
    return motivos


def rotina_diaria(hoje: date | None = None) -> dict:
    """Rotina do job diário: agrega ONTEM, avisa se preciso e apaga o que passou da retenção.

    Args:
        hoje: Data local de hoje (padrão: hoje em America/Sao_Paulo).

    Returns:
        ``{dia, linhas, motivos, purgadas}``.
    """
    from zoneinfo import ZoneInfo  # noqa: PLC0415
    from datetime import datetime  # noqa: PLC0415

    hoje = hoje or datetime.now(ZoneInfo("America/Sao_Paulo")).date()
    ontem = hoje - timedelta(days=1)
    linhas = agregar_dia(ontem)
    motivos = avisar_desempenho(ontem)
    return {"dia": ontem.isoformat(), "linhas": linhas, "motivos": motivos, "purgadas": purgar()}


def painel_status() -> dict:
    """Números do painel `/kurisu` (aba Índice): totais por domínio, último ciclo e saúde do serviço de embeddings.

    Returns:
        ``{backend, modelo, embed, dominios: [{domain, docs, chunks}], ultimo_ciclo, ciclos: [...]}`` — sem conteúdo de notas.
    """
    from agents.kurisu.rag_local import embeddings  # noqa: PLC0415

    with get_conn() as conn, conn.cursor() as cur:
        cur.execute("SELECT domain, COUNT(DISTINCT source_ref), COUNT(*) FROM rag_chunks GROUP BY domain ORDER BY domain")
        dominios = [{"domain": d, "docs": n, "chunks": c} for d, n, c in cur.fetchall()]
        cur.execute("SELECT id, trigger_source, status, started_at, finished_at, docs_inserted, docs_updated, docs_deleted, chunks_total "
                    "FROM rag_sync_runs ORDER BY started_at DESC LIMIT 10")
        ciclos = [{"id": r[0], "trigger": r[1], "status": r[2], "inicio": r[3].isoformat(),
                   "fim": r[4].isoformat() if r[4] else None, "inseridos": r[5], "atualizados": r[6], "removidos": r[7],
                   "chunks": r[8]} for r in cur.fetchall()]
    return {"backend": config.backend(), "modelo": config.EMBED_MODEL_ID, "embed": embeddings.saude(), "dominios": dominios,
            "ultimo_ciclo": ciclos[0] if ciclos else None, "ciclos": ciclos}


def painel_desempenho(dias: int = 14) -> dict:
    """Série diária (``rag_query_daily``) dos últimos ``dias`` dias, para a aba Desempenho.

    Args:
        dias: Janela em dias (1 a 90).
    """
    # Garante janela válida entre 1 e 90 dias (alinhada à retenção do log bruto)
    dias = max(1, min(int(dias), 90))
    with get_conn() as conn, conn.cursor() as cur:
        cur.execute("SELECT dia, consumer, n, p50_ms, p95_ms, pct_vazio, pct_fts, pct_erro, top_score_p50, jaccard_medio "
                    "FROM rag_query_daily WHERE dia >= (NOW() AT TIME ZONE 'America/Sao_Paulo')::date - %s ORDER BY dia, consumer", (dias,))
        linhas = [{"dia": r[0].isoformat(), "consumer": r[1], "n": r[2], "p50_ms": r[3], "p95_ms": r[4], "pct_vazio": r[5],
                   "pct_fts": r[6], "pct_erro": r[7], "top_score_p50": r[8], "jaccard_medio": r[9]} for r in cur.fetchall()]
        cur.execute("SELECT ran_at, backend, n_perguntas, recall_at5, mrr, p95_ms FROM rag_eval_runs ORDER BY ran_at DESC LIMIT 12")
        avaliacoes = [{"em": r[0].isoformat(), "backend": r[1], "n": r[2], "recall": r[3], "mrr": r[4], "p95_ms": r[5]} for r in cur.fetchall()]
    return {"dias": linhas, "avaliacoes": avaliacoes}
