"""Digest matinal da Kaguya (tarefas + agenda) — job diário agendado, via WhatsApp.

Contém:
- `build_digest_context()` — junta tarefas vencidas/hoje, Próximas Ações e Rápidas do
  GTD, agenda do dia (Google Calendar), hábitos pendentes, capacidade do dia, entradas
  recentes do diário (Violet) e trechos do RAG da Kurisu. Função pura de composição
  (chama outras camadas de lógica, não tem regra própria).
- `generate_suggestion()` — chamada Gemini one-shot que sintetiza um plano sugerido pro
  dia a partir do contexto, no mesmo padrão de `agents/lucy/tools.py::classify_emails`.
- `build_whatsapp_digest()` — monta o texto (HTML no padrão Telegram do resto do
  projeto — `scheduler/notify_channels.py` converte pro markdown do WhatsApp).
- `persist_digest()` / `_ensure_tables()` — histórico em `kaguya_digests`.
- `get_pending_kaguya_digest()` / `apply_kaguya_digest_selection()` — expostas via MCP
  (`toolset.py`) para o Hermes chamar quando uma resposta de WhatsApp parecer uma reação
  à sugestão do dia. A interpretação do texto livre é feita pelo Hermes (já é um LLM com
  tool-calling); estas tools só guardam/aplicam a decisão já tomada.

Usage:
    from agents.kaguya.digest import build_digest_context, generate_suggestion
    from agents.kaguya.digest import build_whatsapp_digest, persist_digest
    from agents.kaguya.digest import get_pending_kaguya_digest, apply_kaguya_digest_selection
"""

from __future__ import annotations

import json
import logging
import os
import time
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from psycopg2.extras import Json

from agents.db import get_conn, run_dml, run_select
from agents.kaguya.tz import now_sp as _tz_now_sp, today_sp as _tz_today_sp

logger = logging.getLogger("kaguya.digest")

_TZ = ZoneInfo("America/Sao_Paulo")

_MAX_RETRIES = 3
_RETRY_BACKOFF = 15.0

# Janela em que um digest "pending" ainda é considerado esperando resposta — mais
# velho que isso e a próxima leitura marca `expired` sozinha (não fica pendente pra sempre).
_PENDING_WINDOW_HOURS = 20


class SuggestionError(Exception):
    """Falha estrutural ao gerar a sugestão do dia (após esgotar as tentativas)."""


# ─── Criação de tabelas ─────────────────────────────────────────────────────────

def _ensure_tables() -> None:
    """Cria a tabela `kaguya_digests` se ainda não existir (idempotente).

    Chamada automaticamente na importação deste módulo — mesmo padrão de
    `agents/lucy/tools.py::_ensure_tables` / `agents/journal/tools.py`.
    """
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("""
                CREATE TABLE IF NOT EXISTS kaguya_digests (
                    id                 SERIAL      PRIMARY KEY,
                    digest_date        DATE        NOT NULL,
                    sent_at            TIMESTAMPTZ NOT NULL DEFAULT now(),
                    suggested_items    JSONB       NOT NULL,
                    status             TEXT        NOT NULL DEFAULT 'pending',
                    resolved_at        TIMESTAMPTZ,
                    resolution_summary TEXT
                )
            """)
            cur.execute("""
                CREATE INDEX IF NOT EXISTS idx_kaguya_digests_status_sent
                ON kaguya_digests (status, sent_at DESC)
            """)


# ─── Contexto (composição de dados, sem regra própria) ──────────────────────────

def _today_sp() -> date:
    return _tz_today_sp()


def _parse_minutes(value: str | None) -> int | None:
    """Converte um horário ISO (com data+hora) do gcal em minutos desde a meia-noite.

    Eventos de dia inteiro (só "YYYY-MM-DD", sem "T") voltam `None` — não entram na
    conta de capacidade por horário (mesma convenção de `compute_capacity`).
    """
    if not value or "T" not in value:
        return None
    try:
        dt = datetime.fromisoformat(value)
    except ValueError:
        return None
    return dt.hour * 60 + dt.minute


def _slim_tasks(tasks: list[dict]) -> list[dict]:
    """Reduz uma lista de tarefas serializadas aos campos que o Gemini precisa ver."""
    return [
        {
            "id": t["id"],
            "title": t.get("title"),
            "due_date": t.get("due_date"),
            "due_time": t.get("due_time"),
            "priority": t.get("priority"),
            "duration_min": t.get("duration_min"),
            "project_name": t.get("project_name"),
            "estado": t.get("flow_state"),
        }
        for t in tasks
    ]


def _recent_journal_notes(today: date, days: int = 3) -> list[dict]:
    """Últimos dias com conteúdo no diário (Violet) — heurística simples de humor/cansaço.

    Usa `list_heatmap` primeiro pra saber QUAIS dias têm conteúdo, e só então lê cada um com
    `get_page` (leitura pura — spec 076).
    """
    from agents.journal.markup import plain_text
    from agents.journal.tools import get_page, list_emotion_logs, list_heatmap

    years = {today.year, (today - timedelta(days=days)).year}
    heatmap: dict[str, int] = {}
    for year in years:
        try:
            heatmap.update(list_heatmap(year))
        except Exception as exc:  # noqa: BLE001 — melhor esforço, não derruba o digest
            logger.warning("Falha ao ler o heatmap do diário (%s): %s", year, exc)

    notes = []
    for i in range(1, days + 1):
        d = today - timedelta(days=i)
        d_str = d.isoformat()
        if not heatmap.get(d_str):
            continue  # sem conteúdo nesse dia — não cria página vazia
        try:
            result = get_page(d_str)  # leitura pura (spec 076) — não cria página
        except Exception as exc:  # noqa: BLE001
            logger.warning("Falha ao ler o diário de %s: %s", d_str, exc)
            continue
        page = result.get("page")
        bullets = result.get("bullets") or []
        if not page or not bullets:
            continue
        text = " ".join(plain_text(b["content"]) for b in bullets if b.get("content"))
        emotions: list[str] = []
        try:
            logs = list_emotion_logs(page["id"])
            emotions = [f"{log['emotion_name']} ({log['intensity']})" for log in logs]
        except Exception as exc:  # noqa: BLE001
            logger.warning("Falha ao ler as emoções de %s: %s", d_str, exc)
        notes.append({"date": d_str, "text": text[:500], "emotions": emotions})
    return notes


def _query_kurisu_context(weekday: int, candidate_tasks: list[dict]) -> list[dict]:
    """Consulta o RAG da Kurisu por contexto histórico (rotina/preferências) do dia."""
    from agents.kurisu.tools import buscar_na_base

    weekday_names = ["segunda", "terça", "quarta", "quinta", "sexta", "sábado", "domingo"]
    temas = ", ".join(t["title"] for t in candidate_tasks[:8] if t.get("title"))
    query = f"rotina e preferências de produtividade às {weekday_names[weekday]}s; temas de hoje: {temas}"
    try:
        from agents.kurisu.rag_local import querylog  # noqa: PLC0415 — spec 085: marca "digest" no log de buscas
        with querylog.consumidor("digest"):
            result = buscar_na_base(query)
    except Exception as exc:  # noqa: BLE001 — melhor esforço, não derruba o digest
        logger.warning("Falha ao consultar o RAG da Kurisu: %s", exc)
        return []
    if result.get("status") != "ok":
        return []
    return result.get("trechos", [])[:5]


def _upcoming_birthdays(today: date, hide_work: bool) -> list[dict]:
    """Aniversários de hoje até 7 dias à frente, vindos da Komi (spec 077).

    Em dia/modo sem trabalho (férias, folga, fim de semana) só entram pessoas do espaço
    pessoal ou "ambos" — o digest nunca mostra gente que só existe no trabalho.

    Args:
        today: Dia de referência.
        hide_work: Se True, esconde quem é só do espaço trabalho.

    Returns:
        Lista de aniversariantes (``name``, ``in_days``, ``date``, ``turning``, ``gift_ideas``...).
        Vazia se a Komi falhar — o digest nunca cai por causa dela.
    """
    try:
        from agents.komi.tools import upcoming_birthdays  # noqa: PLC0415 — Komi é opcional aqui
        r = upcoming_birthdays(days=7, space="personal" if hide_work else None, today=today.isoformat())
        return r["birthdays"] if r.get("status") == "ok" else []
    except Exception as exc:  # noqa: BLE001 — melhor esforço
        logger.warning("Falha ao ler os aniversários da Komi (%s); seguindo sem eles.", exc)
        return []


def _fmt_birthday(b: dict) -> str:
    """Formatar uma linha de aniversariante para o digest.

    Args:
        b: Item de ``upcoming_birthdays`` (``name``, ``in_days``, ``date``, ``turning``, ``gift_ideas``).

    Returns:
        Texto como "Bia faz 30 anos hoje — ideias: orquídea; livro".

    Example:
        >>> _fmt_birthday({"name": "Bia", "in_days": 0, "date": "2026-05-15", "turning": 30, "gift_ideas": ["orquídea"]})
        'Bia faz 30 anos hoje — ideias: orquídea'
        >>> _fmt_birthday({"name": "Caio", "in_days": 3, "date": "2026-05-18", "turning": None, "gift_ideas": []})
        'Caio em 3 dias (18/05)'
    """
    d = b["in_days"]
    quando = "hoje" if d == 0 else ("amanhã" if d == 1 else f"em {d} dias ({b['date'][8:10]}/{b['date'][5:7]})")
    idade = f" faz {b['turning']} anos" if b.get("turning") else ""
    ideias = f" — ideias: {'; '.join(b['gift_ideas'])}" if b.get("gift_ideas") else ""
    return f"{b['name']}{idade} {quando}{ideias}"


def build_digest_context(today: date | None = None) -> dict:
    """Junta tudo que o digest precisa: tarefas, agenda, capacidade, diário, RAG.

    Função pura de composição — cada peça vem de uma camada de lógica já existente
    (nenhuma regra de negócio nova aqui, só a junção).

    Hábitos NÃO entram aqui (spec 067) — o alerta de hábito passou a ser o evento no
    Google Calendar ("Kaguya — Hábitos", com o dia/hora certos), não mais uma linha
    genérica no digest das 07:00. O antigo `habits_pending` tratava TODO hábito como
    devido TODOS os dias (ignorava `freq_num`/`freq_den`) — removê-lo também apaga
    esse bug latente, não só muda onde a notificação aparece.

    Args:
        today: Data de referência (padrão: hoje, fuso America/Sao_Paulo).

    Returns:
        Dict com `today`, `weekday`, `is_weekend`, `overdue`, `today_tasks`,
        `next_actions`, `quick`, `waiting`, `events`, `capacity`, `journal_notes`,
        `rag_excerpts`, `birthdays` (aniversários dos próximos 7 dias, da Komi). Quando o modo férias (spec 065) está ligado, tarefas/eventos com
        contexto Trabalho já saem excluídos daqui — o digest nunca os vê.
    """
    today = today or _today_sp()
    weekday = today.weekday()  # 0=segunda ... 6=domingo
    is_weekend = weekday >= 5

    from agents.kaguya import gcal
    from agents.kaguya.capacity import compute_free_time
    from agents.kaguya.tools_filters import list_tasks_by_builtin
    from agents.kaguya.task_state import is_chargeable
    from agents.kaguya.tools_tasks import (
        annotate_flow_state, get_myday_prefs, list_tasks_awaiting, list_tasks_today,
    )

    # Trabalho só aparece em dia de trabalho (agenda do usuário + exceções, spec 075): em dia de folga
    # ou fim de semana sem plantão o digest se comporta como no modo férias — só pessoal. Se a agenda
    # não puder ser lida (migração pendente), cai no critério antigo (segunda a sexta).
    schedule = None
    try:
        from agents.kaguya.tools_schedule import get_day_schedule
        schedule = get_day_schedule(today)
        work_day = bool(schedule["works"])
    except Exception as exc:  # noqa: BLE001 — melhor esforço, nunca derruba o digest
        logger.warning("Falha ao ler a agenda do usuário (%s); usando seg-sex.", exc)
        work_day = not is_weekend
    hide_work = get_myday_prefs()["hide_work"] or not work_day

    # Só cobra o que é pendência real do usuário: Homolog/Blocked/Backlog e GTD aguardando/algum dia
    # ficam de fora das listas de ação e vão para `aguardando` (contexto, nunca cobrança).
    tasks_today = list_tasks_today(only_chargeable=True)  # {"overdue": [...], "today": [...]}
    next_actions = [t for t in annotate_flow_state(list_tasks_by_builtin("next-actions")) if is_chargeable(t)]
    quick = [t for t in annotate_flow_state(list_tasks_by_builtin("quick")) if is_chargeable(t)]
    delegadas = list_tasks_by_builtin("waiting")
    try:
        em_espera = list_tasks_awaiting()  # homologação / bloqueadas
    except Exception as exc:  # noqa: BLE001 — melhor esforço, só contexto
        logger.warning("Falha ao listar tarefas em homologação/bloqueadas: %s", exc)
        em_espera = []
    waiting = annotate_flow_state(delegadas) + em_espera

    if hide_work:
        def _personal_only(items: list[dict]) -> list[dict]:
            return [t for t in items if t.get("context", "personal") != "work"]

        tasks_today = {
            "overdue": _personal_only(tasks_today["overdue"]),
            "today": _personal_only(tasks_today["today"]),
        }
        next_actions = _personal_only(next_actions)
        quick = _personal_only(quick)
        waiting = _personal_only(waiting)

    try:
        # exclude explícito (spec 067/069): além do padrão (_DEFAULT_EXCLUDE —
        # espelho Kaguya + TickTick + calendários-espelho do hub), esconde também
        # "Kaguya — Hábitos" — hábitos saíram do digest (ver o aviso no topo desta
        # função); sem isso os próprios alertas criados pela Kaguya voltariam aqui
        # como "agenda do dia".
        events = gcal.list_events(
            today.isoformat(), today.isoformat(),
            exclude=(*gcal._DEFAULT_EXCLUDE, "Kaguya — Hábitos"),
        )
        calendar_ok = True
    except Exception as exc:  # noqa: BLE001 — melhor esforço, capacity trata calendar_ok=False
        logger.warning("Falha ao buscar a agenda do Google Calendar: %s", exc)
        events = []
        calendar_ok = False

    if hide_work and events:
        try:
            from agents.kaguya.calendar_prefs import get_calendar_prefs
            prefs = {p["calendar_id"]: p for p in get_calendar_prefs()}
            events = [
                e for e in events
                if (prefs.get(f"gcal:{e.get('calendar_id', '')}", {}).get("context") or "personal") != "work"
            ]
        except Exception as exc:  # noqa: BLE001 — melhor esforço, nunca derruba o digest
            logger.warning("Falha ao filtrar eventos de trabalho do digest: %s", exc)

    # Eventos criados na Kaguya (tarefas type="event") moram no banco e o espelho no Google é
    # excluído acima — entram aqui como compromisso da agenda (mesmo formato dos do Google, com
    # `summary`), e saem das listas de ação: evento não é item a sugerir nem a cobrar.
    try:
        from agents.kaguya.tools_tasks import _kaguya_events_for_day
        for ev in _kaguya_events_for_day(today.isoformat(), set()):
            if hide_work and ev["context"] == "work":
                continue
            events.append({**ev, "summary": ev["title"]})
    except Exception as exc:  # noqa: BLE001 — melhor esforço, nunca derruba o digest
        logger.warning("Falha ao buscar os eventos da Kaguya para o digest: %s", exc)
    events.sort(key=lambda e: _parse_minutes(e.get("start")) if _parse_minutes(e.get("start")) is not None else -1)
    tasks_today = {**tasks_today, "today": [t for t in tasks_today["today"] if t.get("type") != "event"]}
    next_actions = [t for t in next_actions if t.get("type") != "event"]
    quick = [t for t in quick if t.get("type") != "event"]

    candidate_tasks = tasks_today["overdue"] + tasks_today["today"] + next_actions
    seen_ids: set[int] = set()
    estimado_work = estimado_personal = 0
    no_plano = 0
    for t in candidate_tasks:
        if t["id"] in seen_ids:
            continue
        seen_ids.add(t["id"])
        no_plano += 1
        if t.get("context", "personal") == "work":
            estimado_work += t.get("duration_min") or 0
        else:
            estimado_personal += t.get("duration_min") or 0

    eventos_tuplas = []
    for e in events:
        ini = _parse_minutes(e.get("start"))
        fim = _parse_minutes(e.get("end"))
        if ini is not None and fim is not None:
            eventos_tuplas.append((ini, fim))

    # Tempo livre do dia a partir da agenda real do usuário (expediente, almoço, acordar/dormir) — no
    # lugar da heurística fixa de antes (19h–23h em dia útil). `capacity` mantém o formato antigo
    # (usado pelo prompt) e passa a refletir o total; `free_time` traz o detalhe dos dois baldes.
    free_time = None
    if schedule is not None:
        free_time = compute_free_time(
            schedule, eventos_tuplas,
            estimado_work_min=estimado_work, estimado_personal_min=estimado_personal,
            calendar_ok=calendar_ok,
        )
        total = free_time["total"]
        capacity = {
            "no_plano": no_plano,
            "estimado_min": total["estimado_min"],
            "agenda_min": total["busy_min"],
            "livre_min": total["livre_min"],
            "folga_min": total["folga_min"],
            "excedeu": total["excedeu"],
            "calendar_ok": calendar_ok,
        }
    else:  # agenda indisponível: mesma heurística de antes
        from agents.kaguya.capacity import compute_capacity
        janela = (9 * 60, 22 * 60) if is_weekend else (19 * 60, 23 * 60)
        capacity = compute_capacity(
            [t.get("duration_min") for t in candidate_tasks], eventos_tuplas, janela=janela, calendar_ok=calendar_ok
        )

    journal_notes = _recent_journal_notes(today)
    rag_excerpts = _query_kurisu_context(weekday, candidate_tasks)
    birthdays = _upcoming_birthdays(today, hide_work)

    return {
        "today": today.isoformat(),
        "weekday": weekday,
        "is_weekend": is_weekend,
        "is_work_day": work_day,
        "overdue": tasks_today["overdue"],
        "today_tasks": tasks_today["today"],
        "next_actions": next_actions,
        "quick": quick,
        "waiting": waiting,
        "events": events,
        "capacity": capacity,
        "free_time": free_time,
        "journal_notes": journal_notes,
        "rag_excerpts": rag_excerpts,
        "birthdays": birthdays,
    }


# ─── Sugestão (Gemini one-shot) ─────────────────────────────────────────────────

_SYSTEM_PROMPT = (
    "Você é a Kaguya — aristocrática, organizada, levemente condescendente, mas eficaz. "
    "Analise o dia do usuário (tarefas, agenda, capacidade, diário recente e contexto "
    "histórico) e monte uma sugestão REALISTA de plano para hoje, respeitando a "
    "capacidade (tempo livre estimado). Priorize nesta ordem: 1) tarefas vencidas, "
    "2) tarefas de hoje com horário marcado, 3) Próximas Ações do GTD, 4) tarefas rápidas "
    "se sobrar pouco tempo ou energia. Tarefas em 'aguardando_nao_cobrar' (em homologação, "
    "bloqueadas, delegadas, em backlog ou 'algum dia') NÃO são pendências do usuário: nunca as "
    "cobre nem as sugira como item; no máximo cite, em uma frase, que estão aguardando. Use as entradas recentes do diário (se houver) para "
    "calibrar quanto sugerir — num dia que pareceu cansativo, sugira menos e mais leve. "
    "Sugira no máximo 6 itens. Cada item DEVE referenciar um id REAL de uma das listas "
    "fornecidas — nunca invente um id. 'narrative' é um parágrafo curto (2-3 frases) no "
    "seu tom característico, explicando o raciocínio da sugestão."
)

_SUGGESTION_SCHEMA = {
    "type": "OBJECT",
    "properties": {
        "narrative": {"type": "STRING"},
        "items": {
            "type": "ARRAY",
            "items": {
                "type": "OBJECT",
                "properties": {
                    # "habit" saiu do enum (spec 067) — alertas de hábito agora são o
                    # próprio evento no Google Calendar, não mais um item do digest.
                    "type": {"type": "STRING", "enum": ["task"]},
                    "id": {"type": "INTEGER"},
                    "label": {"type": "STRING"},
                    "reason": {"type": "STRING"},
                },
                "required": ["type", "id", "label", "reason"],
            },
        },
    },
    "required": ["narrative", "items"],
}


def generate_suggestion(context: dict) -> dict:
    """Gera a sugestão do dia via Gemini one-shot, no padrão de `classify_emails`.

    Args:
        context: O dict devolvido por `build_digest_context()`.

    Returns:
        `{"narrative": str, "items": [{n, type, id, label, reason}, ...],
        "usage": {"model": str, "prompt_tokens": int, "candidates_tokens": int}}` — `n` é
        a numeração 1-based que o usuário usa pra responder ("só a 1 e 3").

    Raises:
        SuggestionError: se a chamada ao Gemini falhar após todas as tentativas.
    """
    payload = {
        "hoje": context["today"],
        "dia_da_semana": context["weekday"],
        "fim_de_semana": context["is_weekend"],
        "vencidas": _slim_tasks(context["overdue"]),
        "hoje_tarefas": _slim_tasks(context["today_tasks"]),
        "proximas_acoes": _slim_tasks(context["next_actions"]),
        "rapidas": _slim_tasks(context["quick"]),
        # Só contexto: esperando terceiros/validação/desbloqueio — NÃO são pendências do usuário.
        "aguardando_nao_cobrar": _slim_tasks(context["waiting"][:10]),
        "capacidade": context["capacity"],
        "agenda": [
            {"summary": e.get("summary"), "start": e.get("start"), "end": e.get("end")}
            for e in context["events"]
        ],
        "diario_recente": context["journal_notes"],
        "contexto_historico": [t.get("texto", "") for t in context["rag_excerpts"]],
    }
    prompt = (
        "Monte a sugestão do dia com base neste contexto:\n\n"
        f"{json.dumps(payload, ensure_ascii=False, indent=2, default=str)}"
    )

    from google import genai  # import lazy — evita custo de import em quem não roda o digest

    api_key = os.environ.get("GEMINI_API_KEY")
    if not api_key:
        raise SuggestionError("GEMINI_API_KEY não configurada")

    model = os.environ.get("GEMINI_MODEL", "gemini-4-hydrogen")
    client = genai.Client(api_key=api_key)

    last_exc: Exception | None = None
    for attempt in range(1, _MAX_RETRIES + 1):
        try:
            resp = client.models.generate_content(
                model=model,
                contents=prompt,
                config={
                    "system_instruction": _SYSTEM_PROMPT,
                    "response_mime_type": "application/json",
                    "response_schema": _SUGGESTION_SCHEMA,
                },
            )
            parsed = json.loads(resp.text)
            raw_items = parsed.get("items", []) or []
            # "habit" saiu (spec 067) — o enum do schema já bloqueia, mas o filtro em
            # Python é a segunda linha de defesa (o Gemini pode ignorar o schema).
            valid_items = [
                item for item in raw_items
                if item.get("type") == "task"
                and isinstance(item.get("id"), int)
                and item.get("label")
            ]
            numbered = [{"n": i + 1, **item} for i, item in enumerate(valid_items)]

            usage = getattr(resp, "usage_metadata", None)
            prompt_tokens = getattr(usage, "prompt_token_count", 0) or 0
            candidates_tokens = getattr(usage, "candidates_token_count", 0) or 0

            return {
                "narrative": parsed.get("narrative", ""),
                "items": numbered,
                "usage": {
                    "model": model,
                    "prompt_tokens": prompt_tokens,
                    "candidates_tokens": candidates_tokens,
                },
            }
        except Exception as exc:  # noqa: BLE001 — rede, quota, JSON malformado
            last_exc = exc
            logger.warning("generate_suggestion tentativa %d/%d falhou: %s", attempt, _MAX_RETRIES, exc)
            if attempt < _MAX_RETRIES:
                time.sleep(_RETRY_BACKOFF * (2 ** (attempt - 1)))

    raise SuggestionError(f"Falha ao gerar a sugestão após {_MAX_RETRIES} tentativas: {last_exc}")


# ─── Digest (montagem da mensagem WhatsApp) ─────────────────────────────────────

def _fmt_event_time(e: dict) -> str:
    """Texto do horário de um evento (``14:00``) ou "dia inteiro"."""
    start = e.get("start") or ""
    if "T" in start:
        try:
            return datetime.fromisoformat(start).strftime("%H:%M")
        except ValueError:
            return start
    return "dia inteiro"


def build_whatsapp_digest(context: dict, suggestion: dict) -> str:
    """Monta o texto do digest (HTML no padrão Telegram — convertido pro WhatsApp no envio).

    Args:
        context: O dict de `build_digest_context()`.
        suggestion: O dict de `generate_suggestion()`.

    Returns:
        Texto pronto para `scheduler.notify_channels.send_notification()`.
    """
    lines: list[str] = []
    lines.append("📋 <b>KAGUYA — Bom dia</b>")
    lines.append("━━━━━━━━━━━━━━━━━━")

    if context["overdue"]:
        lines.append("⚠️ <b>Vencidas</b>")
        for t in context["overdue"]:
            lines.append(f"  • {t.get('title')} ({t.get('project_name')})")
        lines.append("")

    if context["today_tasks"]:
        lines.append("📅 <b>Hoje</b>")
        for t in context["today_tasks"]:
            hora = f" às {t['due_time']}" if t.get("due_time") else ""
            lines.append(f"  • {t.get('title')}{hora} ({t.get('project_name')})")
        lines.append("")

    if context["events"]:
        lines.append("🗓️ <b>Agenda</b>")
        for e in context["events"]:
            lines.append(f"  • {e.get('summary')} — {_fmt_event_time(e)}")
        lines.append("")

    if context.get("birthdays"):
        lines.append("🎂 <b>Aniversários</b>")
        for b in context["birthdays"]:
            lines.append(f"  • {_fmt_birthday(b)}")
        lines.append("")

    if context["next_actions"]:
        lines.append(f"🎯 <b>Próximas Ações</b> ({len(context['next_actions'])})")
        for t in context["next_actions"][:8]:
            lines.append(f"  • {t.get('title')}")
        lines.append("")

    if context["quick"]:
        lines.append(f"⚡ <b>Rápidas</b> ({len(context['quick'])})")
        for t in context["quick"][:8]:
            lines.append(f"  • {t.get('title')}")
        lines.append("")

    # Hábitos saíram do digest (spec 067) — o alerta virou o próprio evento no Google
    # Calendar "Kaguya — Hábitos", no dia/hora certos, em vez de uma linha genérica aqui.

    cap = context["capacity"]
    estouro = " — plano estourado" if cap["excedeu"] else ""
    lines.append(f"⏳ Capacidade: {cap['estimado_min']}min estimados de {cap['livre_min']}min livres{estouro}")
    lines.append("")

    lines.append("💡 <b>Sugestão de hoje</b>")
    narrative = suggestion.get("narrative")
    if narrative:
        lines.append(f"<i>\"{narrative}\"</i>")
        lines.append("")
    items = suggestion.get("items", [])
    if items:
        for item in items:
            lines.append(f"{item['n']}. {item['label']} — {item.get('reason', '')}")
        lines.append("")
        lines.append('Responda aceitando, recusando ou ajustando (ex.: "sim", "só a 1 e 3", "não hoje").')
    else:
        lines.append("<i>Sem sugestões pra hoje — parece que está tudo sob controle.</i>")

    lines.append("━━━━━━━━━━━━━━━━━━")

    usage = suggestion.get("usage") or {}
    in_tokens = usage.get("prompt_tokens", 0)
    out_tokens = usage.get("candidates_tokens", 0)
    # gemini-4-hydrogen: US$ 1,50 / 1M entrada e US$ 7,50 / 1M saída (saída inclui os tokens de raciocínio). Confira o preço em ai.google.dev/pricing.
    cost = (in_tokens / 1_000_000) * 1.50 + (out_tokens / 1_000_000) * 7.50

    lines.append(f"🤖 Modelo: {usage.get('model', '?')}")
    lines.append(f"🧠 Tokens: {in_tokens:,} in | {out_tokens:,} out")
    lines.append(f"💸 Custo: ~${cost:.5f}")

    hora_atual = datetime.now(_TZ).strftime("%H:%M")
    lines.append(f"🕗 {hora_atual}")

    return "\n".join(lines)


# ─── Persistência (histórico + estado pendente) ─────────────────────────────────

def persist_digest(digest_date: str, suggested_items: list[dict]) -> int:
    """Gravar o digest do dia em `kaguya_digests` (status `pending`), um por data.

    É chamado ANTES do envio: se a resposta do usuário chegar, o Hermes já acha a
    sugestão pendente. Rodar o job de novo no mesmo dia (ex.: `--run kaguya_digest`)
    atualiza a linha daquela data em vez de criar outra — antes ficavam duas sugestões
    "pending" e a resposta era interpretada contra a mais nova.

    Sem índice único de propósito: o histórico antigo pode ter datas repetidas. A
    exclusividade vem de uma trava consultiva por data dentro da transação.

    Args:
        digest_date: Data do digest, `"YYYY-MM-DD"`.
        suggested_items: A lista `items` devolvida por `generate_suggestion()`.

    Returns:
        O `id` do registro criado ou atualizado.
    """
    with get_conn() as conn:
        with conn.cursor() as cur:
            # Duas execuções simultâneas da mesma data esperam uma pela outra aqui.
            cur.execute("SELECT pg_advisory_xact_lock(hashtext('kaguya_digest:' || %s))", (digest_date,))
            cur.execute(
                "SELECT id FROM kaguya_digests WHERE digest_date = %s ORDER BY id DESC LIMIT 1",
                (digest_date,),
            )
            existente = cur.fetchone()
            if existente:
                # Mesma data: substitui a sugestão e volta a esperar resposta.
                cur.execute(
                    "UPDATE kaguya_digests SET suggested_items = %s, sent_at = now(), status = 'pending', "
                    "resolved_at = NULL, resolution_summary = NULL WHERE id = %s",
                    (Json(suggested_items), existente[0]),
                )
                return existente[0]
            cur.execute(
                "INSERT INTO kaguya_digests (digest_date, suggested_items) "
                "VALUES (%s, %s) RETURNING id",
                (digest_date, Json(suggested_items)),
            )
            return cur.fetchone()[0]


def discard_digest(digest_id: int) -> None:
    """Marcar como `expired` um digest que não chegou a canal nenhum.

    Sem isso, um "sim" do usuário horas depois seria aplicado a uma sugestão que ele
    nunca recebeu.

    Args:
        digest_id: `id` devolvido por `persist_digest`.
    """
    run_dml("UPDATE kaguya_digests SET status = 'expired' WHERE id = %(id)s", {"id": digest_id})


# ─── Tools expostas via MCP (chamadas pelo Hermes) ──────────────────────────────

def get_pending_kaguya_digest() -> dict | None:
    """Devolve o digest pendente mais recente, pro Hermes interpretar uma resposta.

    Expira sozinho (`status='expired'`) qualquer digest pendente mais velho que
    `_PENDING_WINDOW_HOURS` — não fica esperando resposta pra sempre.

    Returns:
        `{"id", "digest_date", "sent_at", "items": [{n, type, id, label, reason}, ...]}`
        ou `None` se não houver nenhum pendente dentro da janela.
    """
    rows = run_select(
        "SELECT id, digest_date, sent_at, suggested_items FROM kaguya_digests "
        "WHERE status = 'pending' ORDER BY sent_at DESC LIMIT 1"
    )
    if not rows:
        return None

    row = rows[0]
    sent_at = row["sent_at"]
    if (datetime.now(_TZ) - sent_at.astimezone(_TZ)) > timedelta(hours=_PENDING_WINDOW_HOURS):
        run_dml("UPDATE kaguya_digests SET status = 'expired' WHERE id = %(id)s", {"id": row["id"]})
        return None

    return {
        "id": row["id"],
        "digest_date": row["digest_date"].isoformat(),
        "sent_at": sent_at.isoformat(),
        "items": row["suggested_items"],
    }


def apply_kaguya_digest_selection(accepted_ns: list[int]) -> str:
    """Aplica a seleção do usuário sobre o digest pendente.

    O Hermes já decidiu, a partir da resposta em texto livre do usuário, quais números
    da lista numerada foram aceitos — esta tool só mapeia número → tarefa e aplica
    (`add_to_my_day`).

    Args:
        accepted_ns: Números aceitos pelo usuário (vazio = nenhuma sugestão aceita).

    Returns:
        Texto de confirmação pronto para o Hermes repassar ao usuário.
    """
    from agents.kaguya.tools_tasks import add_to_my_day

    pending = get_pending_kaguya_digest()
    if pending is None:
        return "Não achei nenhuma sugestão pendente pra aplicar."

    items_by_n = {item["n"]: item for item in pending["items"]}
    accepted_items = [items_by_n[n] for n in accepted_ns if n in items_by_n]

    applied: list[str] = []
    for item in accepted_items:
        if item.get("type") != "task":
            # Compatibilidade retroativa: um digest gravado ANTES do deploy da spec 067
            # pode ter itens type="habit" (janela de pendência de até 20h). O enum novo
            # de `_SUGGESTION_SCHEMA` já impede digests NOVOS de gerar isso.
            continue
        result = add_to_my_day(item["id"])
        if result.get("status") == "ok":
            applied.append(item["label"])

    if applied:
        summary = f"{len(applied)} item(ns) adicionados ao Meu Dia: {', '.join(applied)}."
    else:
        summary = "Nenhuma sugestão aceita."

    run_dml(
        "UPDATE kaguya_digests SET status = 'resolved', resolved_at = now(), "
        "resolution_summary = %(summary)s WHERE id = %(id)s",
        {"summary": summary, "id": pending["id"]},
    )
    return summary


# ─── Inicialização automática ───────────────────────────────────────────────────

# Ao importar o módulo, tenta criar a tabela. Se o banco não estiver disponível
# ainda (ordem de inicialização dos containers, DATABASE_URL ausente em CI), apenas
# registra um aviso — a criação será tentada de novo na primeira chamada real.
try:
    _ensure_tables()
except Exception as exc:  # noqa: BLE001
    logging.getLogger(__name__).warning(
        "kaguya: não foi possível criar a tabela kaguya_digests ao importar o módulo: %s", exc
    )
