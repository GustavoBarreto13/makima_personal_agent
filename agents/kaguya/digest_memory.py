"""Memória das sugestões do digest da Kaguya (spec 088, Fase 2).

O digest precisa lembrar **o que sugeriu, o que o usuário respondeu e o que de fato aconteceu**,
com o motivo, para não repetir a mesma tarefa toda manhã sem ajuda (ex.: "ir ao hospital"
sugerida várias vezes e nunca feita). Esta camada guarda isso numa tabela própria e devolve um
**resumo curto por tarefa** (poucos tokens) para o Hermes.

Regras (``AGENTS.md`` § Acessibilidade cognitiva — o usuário tem TDAH e depressão):

- o resumo existe para **ajudar a destravar** (perguntar o que trava, oferecer dividir a tarefa),
  nunca para cobrar: o Hermes não deve dizer "você adiou N vezes" nem citar contagens;
- o desfecho vem do que aconteceu **na tarefa** (``task_activity`` e ``completed_at``), porque quase
  ninguém responde ao aviso (as linhas de ``kaguya_digests`` ficam todas ``pending``);
- nada aqui aplica mudança em tarefa: só lê e guarda.

Tabela ``kaguya_digest_itens`` (criada sob demanda, idempotente, sem chave estrangeira — mesmo
padrão autocontido de ``kaguya_digests``).

Usage:
    from agents.kaguya import digest_memory as M
    M.registrar_sugestoes("2026-12-18", [{"id": 7, "reason": "vence hoje"}], modo="hermes")
    M.resolver_desfechos()              # job noturno
    M.resumo_por_tarefa([7, 9])         # para o contexto do digest
"""

from __future__ import annotations

import logging
from datetime import date, timedelta
from typing import Iterable, Optional

from agents.db import get_conn, run_select

logger = logging.getLogger(__name__)

# Quantas sugestões sem sair do lugar fazem o digest mudar de postura: em vez de repetir a tarefa,
# perguntar o que trava e oferecer dividir. O número NUNCA aparece no texto para o usuário.
LIMIAR_TRAVADA = 3
# Quantos dias depois da sugestão ainda contamos uma conclusão como "deu certo".
JANELA_CONCLUSAO_DIAS = 7
# Teto de tarefas no resumo, para o custo em tokens não crescer (FR-014 da spec).
MAX_TAREFAS_RESUMO = 12

# Desfechos possíveis (o que aconteceu com a tarefa depois da sugestão).
DESFECHOS = ("concluida", "concluida_depois", "reagendada", "no_meu_dia", "sem_mudanca")

_tabela_ok = False


def _garantir_tabela() -> None:
    """Criar a tabela ``kaguya_digest_itens`` se ainda não existir (idempotente, uma vez por processo)."""
    global _tabela_ok
    if _tabela_ok:
        return
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                CREATE TABLE IF NOT EXISTS kaguya_digest_itens (
                    id           BIGSERIAL   PRIMARY KEY,
                    suggested_for DATE       NOT NULL,           -- dia do digest que fez a sugestão
                    task_id      INTEGER     NOT NULL,            -- tarefa sugerida (sem FK: a tabela é só memória)
                    kind         TEXT        NOT NULL DEFAULT 'encaixar',  -- encaixar | reagendar | ajustar | dividir | ia
                    reason       TEXT,                            -- motivo dito no aviso
                    modo         TEXT        NOT NULL DEFAULT 'hermes',    -- shadow | hermes
                    response     TEXT,                            -- aceitou | ignorou | NULL (sem resposta)
                    outcome      TEXT,                            -- ver DESFECHOS; NULL = ainda não avaliado
                    outcome_at   TIMESTAMPTZ,
                    created_at   TIMESTAMPTZ NOT NULL DEFAULT now(),
                    UNIQUE (suggested_for, task_id)
                )
                """
            )
            cur.execute(
                "CREATE INDEX IF NOT EXISTS idx_kdi_task ON kaguya_digest_itens (task_id, suggested_for DESC)"
            )
            cur.execute(
                "CREATE INDEX IF NOT EXISTS idx_kdi_pendente ON kaguya_digest_itens (suggested_for) "
                "WHERE outcome IS NULL"
            )
    _tabela_ok = True


def registrar_sugestoes(dia: str, itens: Iterable[dict], modo: str = "hermes", kind: str = "encaixar") -> int:
    """Guardar as sugestões de um digest (uma linha por tarefa e por dia; repetir o digest do dia atualiza).

    Args:
        dia: Data do digest (``AAAA-MM-DD``).
        itens: Sugestões ``[{"id": <id da tarefa>, "reason": str}]``; itens sem ``id`` inteiro são ignorados.
        modo: ``shadow`` ou ``hermes`` (de onde veio a sugestão).
        kind: Tipo da sugestão (``encaixar`` por padrão).

    Returns:
        Quantas linhas foram gravadas.
    """
    _garantir_tabela()
    gravadas = 0
    with get_conn() as conn:
        with conn.cursor() as cur:
            for it in itens:
                tid = it.get("id") if isinstance(it, dict) else None
                if not isinstance(tid, int):
                    continue
                # Rodar o digest de novo no mesmo dia atualiza o motivo e zera a avaliação, sem duplicar.
                cur.execute(
                    """
                    INSERT INTO kaguya_digest_itens (suggested_for, task_id, kind, reason, modo)
                    VALUES (%s, %s, %s, %s, %s)
                    ON CONFLICT (suggested_for, task_id) DO UPDATE
                       SET kind = EXCLUDED.kind, reason = EXCLUDED.reason, modo = EXCLUDED.modo,
                           outcome = NULL, outcome_at = NULL
                    """,
                    (dia, tid, kind, (it.get("reason") or "")[:240] or None, modo),
                )
                gravadas += 1
    return gravadas


def registrar_resposta(dia: str, aceitos: Iterable[int], todos: Iterable[int]) -> None:
    """Marcar, num digest, quais tarefas o usuário aceitou e quais deixou passar.

    Args:
        dia: Data do digest.
        aceitos: Ids de tarefa aceitos ("só a 1 e 3").
        todos: Ids de todas as tarefas sugeridas naquele digest.
    """
    _garantir_tabela()
    aceitos = list(aceitos)
    restantes = [t for t in todos if t not in set(aceitos)]
    with get_conn() as conn:
        with conn.cursor() as cur:
            if aceitos:
                cur.execute(
                    "UPDATE kaguya_digest_itens SET response = 'aceitou' WHERE suggested_for = %s AND task_id = ANY(%s)",
                    (dia, aceitos),
                )
            if restantes:
                cur.execute(
                    "UPDATE kaguya_digest_itens SET response = 'ignorou' WHERE suggested_for = %s AND task_id = ANY(%s) "
                    "AND response IS NULL",
                    (dia, restantes),
                )


def classificar_desfecho(atividades: list[str], concluida_em: Optional[date], dia: date) -> str:
    """Decidir o desfecho de uma sugestão a partir do que aconteceu com a tarefa (função pura).

    Args:
        atividades: Tipos de atividade da tarefa **no dia da sugestão** (``completed``, ``rescheduled``,
            ``my_day_in``…), vindos de ``task_activity``.
        concluida_em: Dia em que a tarefa foi concluída (``None`` se segue aberta).
        dia: Dia em que o digest sugeriu a tarefa.

    Returns:
        Um dos :data:`DESFECHOS`. Concluída no próprio dia > concluída até uma semana depois > reagendada
        > colocada no Meu Dia > sem mudança.

    Example:
        >>> from datetime import date
        >>> classificar_desfecho(["completed"], date(2026, 12, 18), date(2026, 12, 18))
        'concluida'
        >>> classificar_desfecho([], date(2026, 12, 21), date(2026, 12, 18))
        'concluida_depois'
        >>> classificar_desfecho(["rescheduled"], None, date(2026, 12, 18))
        'reagendada'
        >>> classificar_desfecho([], None, date(2026, 12, 18))
        'sem_mudanca'
    """
    if concluida_em is not None:
        if concluida_em == dia:
            return "concluida"
        if dia < concluida_em <= dia + timedelta(days=JANELA_CONCLUSAO_DIAS):
            return "concluida_depois"
    if "rescheduled" in atividades:
        return "reagendada"
    if "my_day_in" in atividades:
        return "no_meu_dia"
    return "sem_mudanca"


def resolver_desfechos(hoje: Optional[date] = None) -> dict:
    """Avaliar o desfecho das sugestões já vencidas (job noturno; idempotente).

    Só avalia sugestões cujo dia já passou e cuja janela de conclusão (7 dias) já fechou — ou que já
    tenham desfecho "concluída", que não muda mais. As demais ficam para a próxima noite.

    Args:
        hoje: Dia de referência (padrão: hoje em São Paulo).

    Returns:
        ``{"avaliadas": n, "por_desfecho": {...}}``.
    """
    from agents.kaguya.tz import today_sp  # noqa: PLC0415 — evita ciclo de import

    _garantir_tabela()
    hoje = hoje or today_sp()
    linhas = run_select(
        """
        SELECT i.id, i.suggested_for, i.task_id,
               (t.completed_at AT TIME ZONE 'America/Sao_Paulo')::date AS concluida_em,
               COALESCE((SELECT array_agg(DISTINCT a.kind) FROM task_activity a
                          WHERE a.task_id = i.task_id
                            AND (a.at AT TIME ZONE 'America/Sao_Paulo')::date = i.suggested_for), '{}') AS atividades
          FROM kaguya_digest_itens i
          LEFT JOIN tasks t ON t.id = i.task_id
         WHERE i.outcome IS NULL AND i.suggested_for < %(hoje)s
        """,
        {"hoje": hoje},
    )
    por_desfecho: dict[str, int] = {}
    avaliadas = 0
    with get_conn() as conn:
        with conn.cursor() as cur:
            for r in linhas:
                dia: date = r["suggested_for"]
                desfecho = classificar_desfecho(list(r["atividades"] or []), r["concluida_em"], dia)
                # Sem mudança ainda dentro da janela: a tarefa pode ser concluída nos próximos dias; espera.
                if desfecho in ("sem_mudanca", "reagendada", "no_meu_dia") and hoje <= dia + timedelta(days=JANELA_CONCLUSAO_DIAS):
                    continue
                cur.execute(
                    "UPDATE kaguya_digest_itens SET outcome = %s, outcome_at = now() WHERE id = %s",
                    (desfecho, r["id"]),
                )
                por_desfecho[desfecho] = por_desfecho.get(desfecho, 0) + 1
                avaliadas += 1
    return {"avaliadas": avaliadas, "por_desfecho": por_desfecho}


def resumo_por_tarefa(task_ids: Iterable[int]) -> dict[int, dict]:
    """Resumir, em poucas palavras por tarefa, o que o digest já sugeriu antes (para o contexto do Hermes).

    Só devolve tarefas que já foram sugeridas. O resumo serve para **ajudar a destravar**: a marca
    ``perguntar_o_que_trava`` indica que a tarefa foi sugerida várias vezes sem sair do lugar, e o Hermes
    deve perguntar com carinho o que atrapalha e oferecer dividir — sem citar números nem cobrar.

    Args:
        task_ids: Ids das tarefas candidatas de hoje.

    Returns:
        ``{id: {"vezes": n, "concluida": bool, "ultima": "AAAA-MM-DD", "ultimo_desfecho": str|None,
        "perguntar_o_que_trava": bool}}``, no máximo :data:`MAX_TAREFAS_RESUMO` tarefas.
    """
    ids = sorted({int(i) for i in task_ids})
    if not ids:
        return {}
    _garantir_tabela()
    linhas = run_select(
        "SELECT task_id, suggested_for, outcome FROM kaguya_digest_itens "
        "WHERE task_id = ANY(%(ids)s) ORDER BY task_id, suggested_for",
        {"ids": ids},
    )
    por_tarefa: dict[int, list[dict]] = {}
    for r in linhas:
        por_tarefa.setdefault(r["task_id"], []).append(r)

    resumo: dict[int, dict] = {}
    for tid, regs in por_tarefa.items():
        # Quantas sugestões seguidas ficaram sem sair do lugar (parado = sem mudança ou ainda não avaliada).
        paradas = 0
        for reg in reversed(regs):
            if reg["outcome"] in ("concluida", "concluida_depois"):
                break
            if reg["outcome"] in (None, "sem_mudanca"):
                paradas += 1
        resumo[tid] = {
            "vezes": len(regs),
            "concluida": any(r["outcome"] in ("concluida", "concluida_depois") for r in regs),
            "ultima": regs[-1]["suggested_for"].isoformat(),
            "ultimo_desfecho": regs[-1]["outcome"],
            "perguntar_o_que_trava": paradas >= LIMIAR_TRAVADA,
        }
    # Mais travadas primeiro; o teto evita crescer o contexto.
    ordenados = sorted(resumo.items(), key=lambda kv: (not kv[1]["perguntar_o_que_trava"], -kv[1]["vezes"]))
    return dict(ordenados[:MAX_TAREFAS_RESUMO])
