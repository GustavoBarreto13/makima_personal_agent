"""Camada de lógica — **Foco / Pomodoro gameficado** (spec 037 + spec 062).

Ciclo pomodoro da Kaguya: o usuário inicia uma sessão de foco (ligada a uma tarefa, a
um hábito, ou avulsa), escolhe a duração (presets 25/5, 50/10 ou custom), e a sessão
fica ativa até ser concluída, cancelada, ou fechada sozinha quando o tempo dela passa.
**Webapp-only**: nenhuma função aqui é registrada como tool no agente ADK (mesma
decisão das specs 024/029/030/035/036) — ``tools.py`` só re-exporta para o router REST
consumir.

Princípio central: **nada persistido derivado** (mesmo padrão de
``goal_progress``/``habit_strength``/``experiment_adherence``/``focus_stats``/
``focus_achievements``). O único dado gravado é o registro bruto da sessão
(``focus_sessions``); tempo restante, fase (foco/pausa), estatísticas do dia/semana,
streak, conquistas e a "espécie" da árvore da floresta são sempre calculados na
leitura — nunca um cronômetro persistido, nunca um contador de XP salvo.

**Spec 062 — desfecho de 3 vias.** O antigo booleano ``completed`` foi substituído por
``outcome`` (``"completed"``/``"cancelled"``/``"abandoned"``): concluir, desistir
(``cancel_session``, com motivo opcional em texto livre) e ficar pausada e esquecida
(``_close_if_over``) são três desfechos distintos — é o que torna "onde eu falhei" uma
pergunta respondível pelo overview, e não só "quanto tempo eu foquei".

**Spec 112 — chegar ao fim já basta.** O foco que chegou ao fim é ``completed`` mesmo sem
ninguém tocar em "Concluir" (``_complete_if_reached``).

Convenções (iguais às outras tools):
    - Funções de **mutação** retornam ``{"status": "ok"|"error", ...}``.
    - Funções de **listagem/leitura** retornam o dado direto (lista/dict).
    - Acesso ao banco via ``agents.db``; "hoje"/dia local sempre em **UTC-3**
      (``AT TIME ZONE 'America/Sao_Paulo'`` nas queries de agregação — nunca
      ``CURRENT_DATE``/``NOW()::date`` puro).

Ver ``specs/037-tasks-focus-pomodoro/data-model.md`` e o plano da spec 062 (floresta,
vínculo com hábitos, overview de falhas).
"""

import logging
import os
import threading
from datetime import date, datetime, timedelta
from statistics import median
from typing import Optional
from zoneinfo import ZoneInfo

import psycopg2.extras

from agents.db import get_conn, run_select

from agents.kaguya import focus_achievements as FA
from agents.kaguya import focus_stats as FS
from agents.kaguya.tz import now_sp as _tz_now_sp, today_sp as _tz_today_sp

log = logging.getLogger("kaguya.focus")

# Fuso do usuário (UTC-3) — toda derivação de "hoje" passa por aqui.
_SP_TZ = ZoneInfo("America/Sao_Paulo")

# Preferência de duração (tabela de 1 linha, id fixo = 1): lembra o último foco/pausa escolhido.
_PREFS_SELECT = "SELECT focus_min, break_min FROM focus_prefs WHERE id = 1"

# Join completo usado por toda leitura de sessão: tarefa (título), hábito (nome) e,
# através da tarefa, a lista (nome/cor/contexto) — é o que alimenta os rankings
# "onde eu foco" e a cor da árvore na floresta.
_SESSION_JOIN = """
    FROM focus_sessions fs
    LEFT JOIN tasks t ON t.id = fs.task_id
    LEFT JOIN habits h ON h.id = fs.habit_id
    LEFT JOIN task_projects p ON p.id = t.project_id
"""

_SESSION_COLUMNS = """
    fs.id, fs.task_id, t.title AS task_title,
    fs.habit_id, h.name AS habit_name,
    t.project_id AS project_id, p.name AS project_title, p.color AS project_color,
    p.context AS context,
    fs.started_at, fs.ended_at,
    fs.duration_planned_min, fs.break_planned_min, fs.outcome, fs.cancel_reason, fs.note,
    -- Lido pelo JSON da linha: num banco sem a coluna (ela nasce na primeira pausa) vem vazio, sem erro
    (to_jsonb(fs)->>'paused_at')::timestamptz AS paused_at,
    -- Atividade do foco (spec 100). O nome vem de quem é dono do item; apagado, fica vazio.
    to_jsonb(fs)->>'activity_kind' AS activity_kind, to_jsonb(fs)->>'activity_ref' AS activity_ref,
    COALESCE((to_jsonb(fs)->>'count_up')::boolean, FALSE) AS count_up
"""

# Cronômetro descartado ou esquecido não é uma desistência: fica fora da floresta e das estatísticas.
_NOT_DROPPED = "NOT (COALESCE((to_jsonb(fs)->>'count_up')::boolean, FALSE) AND COALESCE(fs.outcome, '') IN ('cancelled', 'abandoned'))"

# Atividades que podem dar nome a um foco: como achar o nome e o que oferecer ao concluir (rótulo e endereço).
_ACTIVITIES = {
    "book": ("SELECT title AS name FROM books WHERE id::text = %(id)s AND deleted = FALSE", "Registrar leitura", "/frieren/livro/{id}"),
    "game": ("SELECT title AS name FROM games WHERE id::text = %(id)s AND deleted = FALSE", "Registrar sessão", "/futaba/sessao"),
    "deck": ("SELECT name FROM anki_decks WHERE id::text = %(id)s AND deleted_at IS NULL", "Abrir o baralho", "/kurisu/cards/baralho/{id}"),
}

# Nome escrito à mão pela pessoa: não existe em outro agente, então o próprio texto é a referência.
_FREE = "free"

# Uma sessão pausada há mais tempo que isto foi esquecida.
_PAUSE_LIMIT = timedelta(hours=12)

# O cronômetro (conta para cima) não tem fim marcado. Ele grava este limite no lugar da duração: assim todas as contas de
# tempo continuam iguais às do foco, e um cronômetro esquecido não fica aberto para sempre.
_COUNT_UP_MAX_MIN = 12 * 60


def _today_sp() -> date:
    """Data de hoje no fuso do usuário (America/Sao_Paulo) — nunca UTC puro."""
    return _tz_today_sp()


def _activity(kind: Optional[str], ref: Optional[str]) -> Optional[dict]:
    """Dizer o nome da atividade do foco; ``None`` num foco comum.

    Uma falha ao ler o outro agente deixa só o nome vazio: o relógio do foco não pode depender disso.
    """
    if kind == _FREE:
        return {"kind": kind, "ref": ref, "name": ref}
    if not kind or kind not in _ACTIVITIES:
        return None
    try:
        rows = run_select(_ACTIVITIES[kind][0], {"id": ref})
    except Exception:  # noqa: BLE001
        rows = []
    return {"kind": kind, "ref": ref, "name": rows[0]["name"] if rows else None}


def list_activities() -> list[dict]:
    """Listar o que pode dar nome a um foco: livros em leitura, jogos em andamento e baralhos

    Cada fonte falha sozinha: um agente fora do ar não esconde os outros.

    Returns:
        `[{"kind": "book"|"game"|"deck", "ref": str, "name": str}]`, em ordem alfabética dentro de cada tipo.
    """
    queries = {
        "book": "SELECT id::text AS ref, title AS name FROM books WHERE status = 'lendo' AND deleted = FALSE ORDER BY title LIMIT 30",
        "game": "SELECT id::text AS ref, title AS name FROM games WHERE status = 'jogando' AND deleted = FALSE ORDER BY title LIMIT 30",
        "deck": "SELECT id::text AS ref, name FROM anki_decks WHERE deleted_at IS NULL ORDER BY name LIMIT 60",
    }
    found: list[dict] = []
    for kind, sql in queries.items():
        try:
            found += [{"kind": kind, **dict(r)} for r in run_select(sql, {})]
        except Exception:  # noqa: BLE001
            continue
    return found


def _tell_phones(state: str, session: Optional[dict] = None, session_id: Optional[int] = None) -> None:
    """Avisar os celulares, em silêncio, que o foco mudou (spec 100): o aviso fixo se corrige sozinho.

    Vai só o número da sessão, o estado e a hora do fim, porque a mensagem passa pelo Google. Roda à parte: o Google
    demorar não pode segurar o botão.

    Args:
        state: ``running``, ``paused`` ou ``ended``.
        session: A sessão, quando ela continua aberta.
        session_id: O número dela, quando já acabou.
    """
    data = {"kind": "focus_changed", "session_id": str(session["id"] if session else session_id), "state": state, "ends_at": ""}
    if session and state == "running":
        start = datetime.fromisoformat(session["started_at"])
        data["ends_at"] = (start + timedelta(minutes=session["duration_planned_min"])).isoformat()

    def send() -> None:
        try:
            from scheduler.notify_channels import push_silent

            push_silent(data, collapse="focus", urgent=state != "ended")
        except Exception as exc:  # noqa: BLE001 — o celular também se corrige quando o app abre
            log.warning("aviso do foco não saiu (%s)", type(exc).__name__)

    if os.environ.get("FIREBASE_CREDENTIALS_JSON"):
        threading.Thread(target=send, daemon=True).start()


def _serialize_session(row: dict) -> dict:
    """Monta o dict de resposta de uma sessão (sem derivar fase/tempo — ver ``_derive_phase``)."""
    return {
        "id": row["id"],
        "task_id": row["task_id"],
        "task_title": row.get("task_title"),
        "habit_id": row.get("habit_id"),
        "habit_name": row.get("habit_name"),
        "project_id": row.get("project_id"),
        "project_title": row.get("project_title"),
        "project_color": row.get("project_color"),
        "started_at": row["started_at"].isoformat(),
        "ended_at": row["ended_at"].isoformat() if row["ended_at"] else None,
        "duration_planned_min": row["duration_planned_min"],
        "break_planned_min": row["break_planned_min"],
        "outcome": row.get("outcome"),
        "cancel_reason": row.get("cancel_reason"),
        "note": row.get("note"),
        "paused_at": row["paused_at"].isoformat() if row.get("paused_at") else None,
        "activity": _activity(row.get("activity_kind"), row.get("activity_ref")),
        "count_up": bool(row.get("count_up")),
    }


def _derive_phase(row: dict) -> dict:
    """Calcula fase (``"foco"``/``"pausa"``) e tempo restante a partir de ``started_at``.

    Nunca lê um cronômetro salvo — o tempo restante é sempre
    ``duração_planejada (+ pausa) - decorrido_real``, recalculado a cada chamada (R1).
    """
    # `now` usa o MESMO fuso do started_at, senão subtrair datas com e sem fuso daria erro.
    # Pausada, o relógio dela parou na hora da pausa.
    now = row.get("paused_at") or datetime.now(row["started_at"].tzinfo)
    elapsed_sec = (now - row["started_at"]).total_seconds()
    focus_sec = row["duration_planned_min"] * 60
    break_sec = row["break_planned_min"] * 60

    # Antes de acabar o tempo de foco estamos em "foco"; depois, na pausa até foco+pausa.
    if elapsed_sec < focus_sec:
        phase = "foco"
        remaining_sec = focus_sec - elapsed_sec
    else:
        phase = "pausa"
        remaining_sec = focus_sec + break_sec - elapsed_sec

    session = _serialize_session(row)
    session["phase"] = phase
    # max(0, ...) impede tempo restante negativo quando a sessão já passou do fim.
    session["remaining_sec"] = max(0, int(remaining_sec))
    session["elapsed_sec"] = max(0, int(elapsed_sec))
    # Progresso 0..1 da copa da árvore (widget) — cresce durante o foco, congela na pausa.
    session["growth"] = max(0.0, min(1.0, elapsed_sec / focus_sec)) if focus_sec else 1.0
    return session


def _duration_focused_min(row: dict, ended_at: datetime) -> int:
    """Tempo efetivamente focado, nunca maior que o planejado (SC-004)."""
    # Decorrido real em minutos; o crédito é limitado ao planejado (SC-004) e nunca negativo.
    elapsed_min = (ended_at - row["started_at"]).total_seconds() / 60
    return int(min(row["duration_planned_min"], max(0, elapsed_min)))


def _check_in_habit(cur, habit_id: Optional[int], ended_at: datetime) -> tuple[bool, Optional[dict]]:
    """Marcar o hábito ligado ao foco, no dia local em que o foco acabou.

    Args:
        cur: Cursor da transação que encerra o foco.
        habit_id: Hábito da sessão, ou ``None``.
        ended_at: Fim da sessão. Após as 21h o dia em UTC já seria "amanhã", por isso vale o de São Paulo.

    Returns:
        ``(marcou, como estava antes)``. O segundo serve ao Desfazer, para devolver exatamente o que havia.
    """
    if not habit_id:
        return False, None
    # Import lazy — evita ciclo entre tools_focus e tools_habits (mesmo padrão do link_person_on_cursor da Komi).
    from agents.kaguya.tools_habits import _check_in_on_cursor

    day = ended_at.astimezone(_SP_TZ).date().isoformat()
    cur.execute("SELECT value FROM habit_checkins WHERE habit_id = %s AND date = %s", (habit_id, day))
    old = cur.fetchone()
    if not _check_in_on_cursor(cur, habit_id, day):
        return False, None
    value = old["value"] if old else None
    return True, {"existed": old is not None, "value": None if value is None else float(value)}


def _complete_if_reached(cur, row: dict, at: Optional[datetime] = None) -> bool:
    """Concluir a sessão que já chegou ao fim do foco, mesmo que ninguém tenha tocado em "Concluir" (spec 112).

    Vale para quem deixou a pausa passar, desistiu durante a pausa ou começou outro foco. O fim gravado é o do foco,
    não o de agora: o tempo creditado nunca passa do planejado (SC-004).

    Args:
        cur: Cursor da transação corrente, com linhas em dicionário.
        row: Sessão aberta (``id``, ``started_at``, ``duration_planned_min``, ``habit_id``, ``paused_at``, ``count_up``).
        at: Instante de comparação. Sem ele, vale agora. Pausada, o relógio dela parou na hora da pausa.

    Returns:
        ``True`` se o foco tinha chegado ao fim e está concluído.
    """
    # O cronômetro não tem fim para alcançar: só a pessoa sabe quando terminou.
    if row.get("count_up"):
        return False
    end = row["started_at"] + timedelta(minutes=row["duration_planned_min"])
    if (row.get("paused_at") or at or datetime.now(row["started_at"].tzinfo)) < end:
        return False
    # `ended_at IS NULL`: duas telas podem ler ao mesmo tempo, e o hábito só pode ser marcado por uma.
    cur.execute(
        "UPDATE focus_sessions SET ended_at = %s, outcome = 'completed' WHERE id = %s AND ended_at IS NULL",
        (end, row["id"]),
    )
    if cur.rowcount:
        _check_in_habit(cur, row.get("habit_id"), end)
    return True


def _close_if_over(cur, row: dict) -> None:
    """Fechar sozinha a sessão vencida (R2), sem esperar por nenhum job/cron.

    Correndo, ela vence quando passam o foco e a pausa planejados. Pausada, depois de 12 horas esquecida. Quem chegou ao
    fim do foco fica com ``completed`` (spec 112). A pausa esquecida antes disso fica com ``abandoned``, distinto de
    ``cancelled``, que é a desistência da pessoa (spec 062). O cronômetro esquecido por 12 horas também: aquele tempo
    não diz quanto a coisa levou.

    Args:
        cur: Cursor já aberto na transação corrente.
        row: Linha da sessão ativa, com as colunas de ``_SESSION_COLUMNS``.
    """
    now = datetime.now(row["started_at"].tzinfo)
    # Prazo = foco + pausa planejados; antes dele a sessão ainda está legitimamente aberta.
    deadline = row["paused_at"] + _PAUSE_LIMIT if row.get("paused_at") else row["started_at"] + timedelta(
        minutes=row["duration_planned_min"] + row["break_planned_min"]
    )
    if now < deadline or _complete_if_reached(cur, row):
        return
    # Aqui só chega o que foi esquecido: a pausa vai até a hora em que parou, e o cronômetro até o limite dele.
    cur.execute(
        "UPDATE focus_sessions SET ended_at = %s, outcome = 'abandoned' WHERE id = %s AND ended_at IS NULL",
        (row["paused_at"] or deadline, row["id"]),
    )


def _open_session(cur, session_id: Optional[int] = None) -> Optional[dict]:
    """Ler e segurar a sessão aberta (a de número ``session_id``, se vier), para encerrá-la nesta transação."""
    cur.execute(
        "SELECT id, started_at, duration_planned_min, habit_id, (to_jsonb(fs)->>'paused_at')::timestamptz AS paused_at, "
        "COALESCE((to_jsonb(fs)->>'count_up')::boolean, FALSE) AS count_up "
        "FROM focus_sessions fs WHERE ended_at IS NULL AND (%(id)s::int IS NULL OR id = %(id)s) FOR UPDATE",
        {"id": session_id},
    )
    row = cur.fetchone()
    return dict(row) if row else None


def get_focus_prefs() -> dict:
    """Devolve a preferência atual de duração (foco/pausa), lembrada entre sessões."""
    rows = run_select(_PREFS_SELECT)
    # Banco sem a linha de preferência: cai no clássico pomodoro 25/5.
    if not rows:
        return {"focus_min": 25, "break_min": 5}
    return rows[0]


def get_active_session() -> Optional[dict]:
    """Devolve a sessão ativa (com fase/tempo restante derivados), fechando antes
    qualquer sessão vencida (R2). ``None`` se não há nenhuma sessão aberta.
    """
    with get_conn() as conn:
        cur = conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor)
        cur.execute(
            f"SELECT {_SESSION_COLUMNS} {_SESSION_JOIN} WHERE fs.ended_at IS NULL"
        )
        row = cur.fetchone()
        if row is None:
            return None
        row = dict(row)
        # Antes de responder, fecha a sessão se já estourou o prazo (não há job para isso).
        _close_if_over(cur, row)
        # Confere se ainda está aberta depois disso.
        cur.execute("SELECT ended_at FROM focus_sessions WHERE id = %s", (row["id"],))
        still_open = cur.fetchone()
        if still_open is None or still_open["ended_at"] is not None:
            return None
        return _derive_phase(row)


def start_session(
    task_id: Optional[int] = None,
    habit_id: Optional[int] = None,
    focus_min: int = 25,
    break_min: int = 5,
    force: bool = False,
    remember: bool = True,
    activity: Optional[dict] = None,
    count_up: bool = False,
) -> dict:
    """Inicia uma sessão de foco — de uma tarefa, de um hábito, ou avulsa (FR-001).

    Se já existe uma sessão ativa e ``force`` é falso, recusa (FR-003 — o frontend
    deve confirmar com o usuário antes de reenviar com ``force=True``); a sessão
    forçosamente encerrada vira ``cancelled`` (o usuário trocou de alvo, não abandonou),
    ou ``completed`` se já tinha chegado ao fim do foco.
    Grava a escolha de duração em ``focus_prefs`` como o novo padrão (R4), a não ser que
    ``remember`` seja falso.

    ``task_id`` e ``habit_id`` podem coexistir (foco numa tarefa que também é o
    movimento de um hábito) — nenhum dos dois exclui o outro; ambos podem ser
    ``None`` (sessão avulsa).

    Args:
        task_id: Tarefa vinculada, ou ``None``.
        habit_id: Hábito vinculado (spec 062) — concluir a sessão faz o check-in
            automaticamente (ver :func:`finish_session`), ou ``None``.
        focus_min: Minutos de foco planejados.
        break_min: Minutos de pausa planejados.
        force: Se ``True``, cancela a sessão ativa existente antes de iniciar.
        remember: Se ``False``, a duração vale só desta vez (os "15 minutos" do Hoje, spec 097).
        activity: ``{"kind": "book"|"game"|"deck", "ref": id}`` para o foco levar o nome dela (spec 100), ou
            ``{"kind": "free", "ref": "Arrumar a cozinha"}`` para um nome escrito na hora.
        count_up: Se ``True``, é um cronômetro: conta para cima, sem fim marcado, para saber quanto tempo a coisa leva.
            ``focus_min`` e ``break_min`` são ignorados.

    Returns:
        A sessão criada (com fase/tempo restante) ou
        ``{"status": "error", "message": "já existe uma sessão de foco ativa"}``.
    """
    if activity and activity.get("kind") not in (*_ACTIVITIES, _FREE):
        return {"status": "error", "message": "essa atividade não pode ser usada no foco"}
    if count_up:
        focus_min, break_min, remember = _COUNT_UP_MAX_MIN, 0, False
    with get_conn() as conn:
        cur = conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor)
        # Só pode haver UMA sessão aberta por vez (índice único parcial no banco também garante).
        active = _open_session(cur)
        if active is not None:
            if not force:
                return {"status": "error", "message": "já existe uma sessão de foco ativa"}
            # Na pausa depois do foco, o anterior já tinha chegado ao fim: conta como concluído.
            if not _complete_if_reached(cur, active):
                _unpause(cur, active["id"])
                cur.execute(
                    "UPDATE focus_sessions SET ended_at = now(), outcome = 'cancelled', "
                    "cancel_reason = 'Substituída por uma nova sessão' WHERE id = %s",
                    (active["id"],),
                )

        # A duração escolhida vira o novo padrão para a próxima sessão.
        if remember:
            cur.execute(
                "UPDATE focus_prefs SET focus_min = %s, break_min = %s WHERE id = 1",
                (focus_min, break_min),
            )
        cur.execute(
            "INSERT INTO focus_sessions (task_id, habit_id, duration_planned_min, break_planned_min) "
            "VALUES (%s, %s, %s, %s) RETURNING id",
            (task_id, habit_id, focus_min, break_min),
        )
        new_id = cur.fetchone()["id"]
        if activity:
            cur.execute("ALTER TABLE focus_sessions ADD COLUMN IF NOT EXISTS activity_kind TEXT, ADD COLUMN IF NOT EXISTS activity_ref TEXT")
            cur.execute("UPDATE focus_sessions SET activity_kind = %s, activity_ref = %s WHERE id = %s",
                        (activity["kind"], str(activity["ref"]), new_id))
        if count_up:
            cur.execute("ALTER TABLE focus_sessions ADD COLUMN IF NOT EXISTS count_up BOOLEAN NOT NULL DEFAULT FALSE")
            cur.execute("UPDATE focus_sessions SET count_up = TRUE WHERE id = %s", (new_id,))

        cur.execute(f"SELECT {_SESSION_COLUMNS} {_SESSION_JOIN} WHERE fs.id = %s", (new_id,))
        row = dict(cur.fetchone())
        session = _derive_phase(row)
    _tell_phones("running", session)
    return session


def _unpause(cur, session_id: int) -> None:
    """Tirar a sessão da pausa, empurrando o início pelo tempo parado.

    Assim todas as contas continuam saindo só de ``started_at``, aqui e nas telas. Sem pausa, não faz nada.
    """
    cur.execute(
        "UPDATE focus_sessions fs SET started_at = started_at + (now() - (to_jsonb(fs)->>'paused_at')::timestamptz) "
        "WHERE id = %s AND ended_at IS NULL AND to_jsonb(fs)->>'paused_at' IS NOT NULL",
        (session_id,),
    )
    if cur.rowcount:
        cur.execute("UPDATE focus_sessions SET paused_at = NULL WHERE id = %s", (session_id,))


def pause_session(session_id: int, paused: bool) -> dict:
    """Pausa ou retoma o foco em andamento (spec 093, história 9).

    Pausar uma sessão já pausada, ou retomar uma que já corre, não muda nada.

    Args:
        session_id: Sessão aberta.
        paused: ``True`` pausa, ``False`` retoma.

    Returns:
        A sessão, com fase e tempo restante, ou erro se ela não está mais aberta.
    """
    with get_conn() as conn:
        cur = conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor)
        if paused:
            cur.execute("ALTER TABLE focus_sessions ADD COLUMN IF NOT EXISTS paused_at TIMESTAMPTZ")
            cur.execute(
                "UPDATE focus_sessions SET paused_at = now() WHERE id = %s AND ended_at IS NULL AND paused_at IS NULL",
                (session_id,),
            )
        else:
            _unpause(cur, session_id)
        cur.execute(f"SELECT {_SESSION_COLUMNS} {_SESSION_JOIN} WHERE fs.id = %s AND fs.ended_at IS NULL", (session_id,))
        row = cur.fetchone()
        if row is None:
            return {"status": "error", "message": "sessão não encontrada ou já encerrada"}
        session = _derive_phase(dict(row))
    _tell_phones("paused" if session["paused_at"] else "running", session)
    return session


def extend_session(session_id: int, minutes: int = 5) -> dict:
    """Dar mais alguns minutos ao foco: ele passa a acabar daqui a ``minutes`` (spec 100, "Mais 5 minutos").

    Args:
        session_id: Sessão aberta, correndo ou já na pausa depois do tempo.
        minutes: Quantos minutos a partir de agora (1 a 60).

    Returns:
        A sessão, ou erro se ela não está mais aberta.
    """
    minutes = max(1, min(int(minutes), 60))
    with get_conn() as conn:
        cur = conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor)
        _unpause(cur, session_id)
        # Nunca encurta: pedir mais tempo com 10 minutos pela frente mantém os 10.
        cur.execute(
            "UPDATE focus_sessions SET duration_planned_min = GREATEST(duration_planned_min, "
            "CEIL(EXTRACT(EPOCH FROM now() - started_at) / 60)::int + %s) WHERE id = %s AND ended_at IS NULL",
            (minutes, session_id),
        )
        cur.execute(f"SELECT {_SESSION_COLUMNS} {_SESSION_JOIN} WHERE fs.id = %s AND fs.ended_at IS NULL", (session_id,))
        row = cur.fetchone()
        if row is None:
            return {"status": "error", "message": "sessão não encontrada ou já encerrada"}
        session = _derive_phase(dict(row))
    _tell_phones("running", session)
    return session


def set_duration(session_id: int, focus_min: int) -> dict:
    """Trocar a duração do foco em andamento, para mais ou para menos (girar o disco do relógio).

    Recebe o total do foco, e não quanto falta: assim o Desfazer é mandar de volta o total antigo. Pausado, continua pausado.

    Args:
        session_id: Sessão aberta.
        focus_min: Duração total, em minutos. Menos do que já passou vira o próximo minuto cheio, para o foco nunca
            acabar no passado. No cronômetro não muda nada: ele não tem duração.

    Returns:
        A sessão, ou erro se ela não está mais aberta.
    """
    with get_conn() as conn:
        cur = conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor)
        # `paused_at` lido por JSON porque a coluna só nasce na primeira pausa. Pausado, o relógio parou naquela hora.
        cur.execute(
            "UPDATE focus_sessions fs SET duration_planned_min = GREATEST(%s, FLOOR(EXTRACT(EPOCH FROM "
            "COALESCE((to_jsonb(fs)->>'paused_at')::timestamptz, now()) - started_at) / 60)::int + 1) "
            "WHERE id = %s AND ended_at IS NULL AND NOT COALESCE((to_jsonb(fs)->>'count_up')::boolean, FALSE)",
            (focus_min, session_id),
        )
        cur.execute(f"SELECT {_SESSION_COLUMNS} {_SESSION_JOIN} WHERE fs.id = %s AND fs.ended_at IS NULL", (session_id,))
        row = cur.fetchone()
        if row is None:
            return {"status": "error", "message": "sessão não encontrada ou já encerrada"}
        session = _derive_phase(dict(row))
    _tell_phones("paused" if session["paused_at"] else "running", session)
    return session


def finish_session(session_id: int, note: Optional[str] = None) -> dict:
    """Conclui a sessão ativa — antecipadamente ou no fim natural (FR-005).

    Registra o tempo efetivamente focado (nunca mais que o planejado) e grava
    ``outcome='completed'``. **Se a sessão tem ``habit_id`` vinculado**, faz o
    check-in do hábito na MESMA transação (spec 062) — concluir uma sessão "focada
    NO hábito X" marca o hábito cumprido hoje sem exigir confirmação dupla do
    usuário (mesmo padrão transacional de ``complete_payment_task``, cross-agent
    Kaguya+Nami). O check-in usa o dia local (America/Sao_Paulo) do fim da sessão,
    não o UTC do servidor.
    """
    with get_conn() as conn:
        cur = conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor)
        _unpause(cur, session_id)
        cur.execute(
            "SELECT started_at, duration_planned_min, habit_id, to_jsonb(fs)->>'activity_kind' AS activity_kind, "
            "to_jsonb(fs)->>'activity_ref' AS activity_ref FROM focus_sessions fs WHERE id = %s AND ended_at IS NULL",
            (session_id,),
        )
        row = cur.fetchone()
        if row is None:
            return {"status": "error", "message": "sessão não encontrada ou já encerrada"}

        # Momento da conclusão, no mesmo fuso do início.
        ended_at = datetime.now(row["started_at"].tzinfo)
        row = dict(row)
        duration_focused_min = _duration_focused_min(row, ended_at)
        cur.execute(
            "UPDATE focus_sessions SET ended_at = %s, outcome = 'completed', note = %s WHERE id = %s",
            (ended_at, note, session_id),
        )

        habit_checked_in, check_in_before = _check_in_habit(cur, row.get("habit_id"), ended_at)

    _tell_phones("ended", session_id=session_id)
    done = {
        "status": "ok",
        "session": {
            "id": session_id,
            "duration_focused_min": duration_focused_min,
            "outcome": "completed",
            "habit_checked_in": habit_checked_in,
            "check_in_before": check_in_before,
        },
    }
    # Foco numa leitura, estudo ou jogo: oferece o registro, sem obrigar (FR-013).
    if row.get("activity_kind") in _ACTIVITIES:
        _sql, label, href = _ACTIVITIES[row["activity_kind"]]
        done["suggest"] = {"label": label, "href": href.replace("{id}", row["activity_ref"] or "")}
    return done


def cancel_session(session_id: int, reason: Optional[str] = None) -> dict:
    """Cancela a sessão ativa — desistência ativa do usuário (FR-005, spec 062).

    Grava ``outcome='cancelled'`` + um motivo **opcional** em texto livre (o
    frontend pergunta "o que te tirou do foco?" mas o campo é pulável). Se o foco já
    tinha chegado ao fim, ele fica concluído (spec 112).
    """
    return _stop_early(session_id, reason)


def leave_session(session_id: int, at: Optional[datetime] = None) -> dict:
    """Encerrar o foco travado de quem saiu do app no celular e não voltou a tempo (spec 112).

    Args:
        session_id: Sessão aberta.
        at: Hora da saída. O aviso pode ter esperado internet, e chegar tarde não transforma a saída em foco concluído.

    Returns:
        ``{"status": "ok", "outcome": "cancelled"|"completed"}`` ou erro.
    """
    return _stop_early(session_id, "Saí do app", at)


def _stop_early(session_id: int, reason: Optional[str], at: Optional[datetime] = None) -> dict:
    """Encerrar uma sessão por escolha da pessoa, agora ou na hora ``at``"""
    with get_conn() as conn:
        cur = conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor)
        row = _open_session(cur, session_id)
        # Hora que não cabe nesta sessão: ela foi pausada ou recomeçada em outro aparelho depois da saída.
        if row is None or (at and (row["paused_at"] or at < row["started_at"])):
            return {"status": "error", "message": "sessão não encontrada ou já encerrada"}
        outcome = "completed" if _complete_if_reached(cur, row, at) else "cancelled"
        if outcome == "cancelled":
            _unpause(cur, session_id)
            cur.execute(
                "UPDATE focus_sessions SET ended_at = LEAST(now(), %s), outcome = 'cancelled', cancel_reason = %s WHERE id = %s",
                (at, reason, session_id),
            )
    _tell_phones("ended", session_id=session_id)
    return {"status": "ok", "outcome": outcome}


def reopen_session(session_id: int, check_in_before: Optional[dict] = None) -> dict:
    """Desfaz a conclusão ou a desistência: a sessão volta a correr de onde parou (spec 093).

    Args:
        session_id: Sessão encerrada há até 10 minutos por escolha da pessoa.
        check_in_before: O ``check_in_before`` que :func:`finish_session` devolveu. Com ele, o check-in do
            hábito volta a ser o que era; sem ele, o hábito não muda.

    Returns:
        A sessão ativa, ou dicionário de erro se já passou do tempo ou se outro foco começou.
    """
    with get_conn() as conn:
        cur = conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor)
        cur.execute("SELECT 1 FROM focus_sessions WHERE ended_at IS NULL")
        if cur.fetchone():
            return {"status": "error", "message": "Já há outro foco em andamento."}
        cur.execute(
            "SELECT habit_id, ended_at FROM focus_sessions WHERE id = %s AND outcome IN ('completed', 'cancelled') "
            "AND ended_at > now() - INTERVAL '10 minutes' FOR UPDATE",
            (session_id,),
        )
        row = cur.fetchone()
        if row is None:
            return {"status": "error", "message": "Não dá mais para voltar a este foco."}
        # O início anda pelo tempo em que ela esteve encerrada, como na pausa
        cur.execute(
            "UPDATE focus_sessions SET started_at = started_at + (now() - ended_at), ended_at = NULL, outcome = NULL, "
            "cancel_reason = NULL, note = NULL WHERE id = %s",
            (session_id,),
        )
        if row["habit_id"] and check_in_before:
            dia = row["ended_at"].astimezone(_SP_TZ).date()
            if check_in_before["existed"]:
                cur.execute("UPDATE habit_checkins SET value = %s WHERE habit_id = %s AND date = %s", (check_in_before["value"], row["habit_id"], dia))
            else:
                cur.execute("DELETE FROM habit_checkins WHERE habit_id = %s AND date = %s", (row["habit_id"], dia))
    session = get_active_session()
    if session:
        _tell_phones("paused" if session["paused_at"] else "running", session)
    return session


def discard_session(session_id: int) -> dict:
    """Desfaz o início de uma sessão aberta, sem deixar registro (spec 097).

    Diferente de :func:`cancel_session`: tocar em "Começar" por engano não é desistir do foco,
    então a sessão some e não entra nas estatísticas.

    Args:
        session_id: Id da sessão, que ainda precisa estar aberta.

    Returns:
        Dicionário de status.
    """
    with get_conn() as conn:
        cur = conn.cursor()
        cur.execute("DELETE FROM focus_sessions WHERE id = %s AND ended_at IS NULL", (session_id,))
        if cur.rowcount == 0:
            return {"status": "error", "message": "sessão não encontrada ou já encerrada"}
    _tell_phones("ended", session_id=session_id)
    return {"status": "ok"}


def _query_sessions(
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
    task_id: Optional[int] = None,
) -> list[dict]:
    """Consulta sessões com o join completo (tarefa+hábito+lista) já serializadas.

    Base compartilhada por `list_sessions_for_range` (janela de datas — dia/semana),
    `get_focus_achievements`/`get_focus_heatmap` (histórico inteiro, sem bound) e
    `get_task_focus_summary` (filtro por tarefa). Inclui **todas** as sessões
    encerradas (concluídas, canceladas, abandonadas) mais a ativa — ao contrário da
    versão pré-062, que só trazia concluídas+ativa: os motores puros
    (`focus_stats`/`focus_achievements`) são quem decide o que fazer com cada
    desfecho, não a query.

    Args:
        start_date: Início do intervalo (dia local), ou ``None`` para sem limite.
        end_date: Fim do intervalo (dia local), ou ``None`` para sem limite.
        task_id: Filtra por uma tarefa específica, ou ``None`` para todas.

    Returns:
        Lista de dicts no contrato esperado por `focus_stats.py`/`focus_achievements.py`
        (`date_local`, `hour_local`, `duration_focused_min`, `outcome`, ...).
    """
    # Monta o WHERE só com os filtros pedidos; valores sempre como parâmetros (nunca no texto do SQL).
    where = [_NOT_DROPPED]
    params: dict = {}
    if start_date and end_date:
        where.append(
            "(COALESCE(fs.ended_at, now()) AT TIME ZONE 'America/Sao_Paulo')::date "
            "BETWEEN %(start)s AND %(end)s"
        )
        params["start"] = start_date
        params["end"] = end_date
    if task_id is not None:
        where.append("fs.task_id = %(task_id)s")
        params["task_id"] = task_id
    where_sql = f"WHERE {' AND '.join(where)}"

    rows = run_select(
        f"""
        SELECT
            {_SESSION_COLUMNS},
            (COALESCE(fs.ended_at, now()) AT TIME ZONE 'America/Sao_Paulo')::date AS date_local,
            EXTRACT(HOUR FROM fs.started_at AT TIME ZONE 'America/Sao_Paulo')::int AS hour_local
        {_SESSION_JOIN}
        {where_sql}
        ORDER BY fs.started_at
        """,
        params,
    )
    result = []
    for row in rows:
        # Sessão ainda ativa não tem ended_at: usa "agora" para contar o foco parcial.
        ended_at = row["ended_at"] or row["paused_at"] or datetime.now(row["started_at"].tzinfo)
        result.append({
            "id": row["id"],
            "task_id": row["task_id"],
            "task_title": row.get("task_title"),
            "habit_id": row.get("habit_id"),
            "habit_name": row.get("habit_name"),
            "project_id": row.get("project_id"),
            "project_title": row.get("project_title"),
            "project_color": row.get("project_color"),
            "context": row.get("context"),
            "started_at": row["started_at"].isoformat(),
            "ended_at": row["ended_at"].isoformat() if row["ended_at"] else None,
            "date_local": row["date_local"].isoformat(),
            "hour_local": int(row["hour_local"]),
            "duration_planned_min": row["duration_planned_min"],
            "duration_focused_min": _duration_focused_min(row, ended_at),
            "outcome": row.get("outcome"),
            "cancel_reason": row.get("cancel_reason"),
        })
    return result


def list_sessions_for_range(start_date: str, end_date: str) -> list[dict]:
    """Sessões (todos os desfechos + ativa) cujo dia local cai em ``[start_date, end_date]``.

    ``date_local`` usa ``ended_at`` quando a sessão já fechou, senão ``now()`` (sessão
    ativa conta parcialmente no dia de hoje), sempre em America/Sao_Paulo (FR-012).

    Returns:
        Ver `_query_sessions` — inclui canceladas/abandonadas (spec 062); os motores
        puros de `focus_stats.py` filtram por `outcome` conforme a estatística.
    """
    return _query_sessions(start_date, end_date)


def get_focus_today() -> dict:
    """Resumo do dia local: tempo total focado + número de sessões (FR-010)."""
    today = _today_sp()
    sessions = list_sessions_for_range(today.isoformat(), today.isoformat())
    stats = FS.aggregate_by_day(sessions)
    day_stats = stats.get(today.isoformat(), {"total_min": 0, "sessoes": 0})
    return {"date": today.isoformat(), **day_stats}


def get_focus_week() -> dict:
    """Série dos últimos 7 dias locais (hoje incluso), com dias sem sessão zerados (FR-010)."""
    today = _today_sp()
    start = today - timedelta(days=6)
    sessions = list_sessions_for_range(start.isoformat(), today.isoformat())
    stats = FS.aggregate_by_day(sessions)
    days = []
    for i in range(7):
        d = (start + timedelta(days=i)).isoformat()
        day_stats = stats.get(d, {"total_min": 0, "sessoes": 0})
        days.append({"date": d, **day_stats})
    return {"days": days}


def get_focus_history(date_str: Optional[str] = None) -> list[dict]:
    """Sessões ENCERRADAS de um dia local (default: hoje) — inclui falhas (spec 062).

    Antes da 062 só trazia concluídas; agora traz qualquer desfecho fechado
    (concluída/cancelada/abandonada, nunca a ativa) para o dia poder mostrar "onde
    eu falhei", não só "quanto foquei" (US3).
    """
    day = date_str or _today_sp().isoformat()
    rows = run_select(
        f"""
        SELECT {_SESSION_COLUMNS}
        {_SESSION_JOIN}
        WHERE fs.ended_at IS NOT NULL
          AND {_NOT_DROPPED}
          AND (fs.ended_at AT TIME ZONE 'America/Sao_Paulo')::date = %(day)s
        ORDER BY fs.started_at
        """,
        {"day": day},
    )
    result = []
    for row in rows:
        result.append({
            "id": row["id"],
            "task_id": row["task_id"],
            "task_title": row.get("task_title"),
            "habit_id": row.get("habit_id"),
            "habit_name": row.get("habit_name"),
            "project_id": row.get("project_id"),
            "project_title": row.get("project_title"),
            "project_color": row.get("project_color"),
            "started_at": row["started_at"].isoformat(),
            "duration_focused_min": _duration_focused_min(row, row["ended_at"]),
            "outcome": row.get("outcome"),
            "cancel_reason": row.get("cancel_reason"),
            "note": row.get("note"),
        })
    return result


def get_focus_stats(start_date: str, end_date: str) -> dict:
    """Payload único do overview de foco — o que alimenta a tela inteira (spec 062).

    Orquestra os motores puros de `focus_stats.py` sobre a mesma janela de sessões;
    nenhuma agregação é feita aqui além de montar o dict de resposta (a lógica vive
    toda nos motores puros, testável isoladamente).

    Args:
        start_date: Início do período (dia local, "AAAA-MM-DD").
        end_date: Fim do período (dia local, "AAAA-MM-DD").

    Returns:
        ``{totals, by_day, by_hour, outcome, streak, longest_streak, top_tasks,
        top_projects, top_habits, by_context, recent_reasons, sessions}``.
        ``streak``/``longest_streak`` são calculados sobre o histórico INTEIRO (não
        só o período pedido) — um streak não deveria "desaparecer" só porque o
        usuário está olhando a semana passada.
    """
    sessions = _query_sessions(start_date, end_date)
    all_sessions = _query_sessions()  # histórico inteiro — só para streak/recorde

    day_totals = FS.aggregate_by_day(sessions)
    all_day_totals = FS.aggregate_by_day(all_sessions)

    # Zero-fill dia a dia — a "floresta"/gráfico do período não pode ter buracos.
    by_day = []
    d, end = date.fromisoformat(start_date), date.fromisoformat(end_date)
    # Percorre dia a dia (inclusive o último) inserindo zeros onde não houve sessão.
    while d <= end:
        iso = d.isoformat()
        stats = day_totals.get(iso, {"total_min": 0, "sessoes": 0})
        by_day.append({"date": iso, **stats})
        d += timedelta(days=1)

    # Zero-fill 24h — o gráfico "quando eu foco" sempre desenha as 24 colunas.
    hour_stats = FS.aggregate_by_hour(sessions)
    by_hour = [
        {"hour": h, **hour_stats.get(h, {"completed_min": 0, "completed_n": 0, "failed_n": 0})}
        for h in range(24)
    ]

    # Últimos 10 motivos de desistência/abandono, do mais recente ao mais antigo (só os que têm texto).
    recent_reasons = [
        {"date": s["date_local"], "reason": s["cancel_reason"], "outcome": s["outcome"]}
        for s in sorted(sessions, key=lambda s: s["started_at"], reverse=True)
        if s.get("outcome") in ("cancelled", "abandoned") and s.get("cancel_reason")
    ][:10]

    return {
        "totals": {
            "total_min": sum(v["total_min"] for v in day_totals.values()),
            "sessoes": sum(v["sessoes"] for v in day_totals.values()),
        },
        "by_day": by_day,
        "by_hour": by_hour,
        "outcome": FS.outcome_stats(sessions),
        "streak": FS.current_streak(all_day_totals, _today_sp()),
        "longest_streak": FS.longest_streak(all_day_totals),
        "top_tasks": FS.top_by(sessions, "task_id"),
        "top_projects": FS.top_by(sessions, "project_id"),
        "top_habits": FS.top_by(sessions, "habit_id"),
        "by_context": FS.top_by(sessions, "context"),
        "recent_reasons": recent_reasons,
        "sessions": sessions,
    }


def get_focus_heatmap(year: int) -> list[dict]:
    """Heatmap anual de minutos focados por dia — espelha `get_habit_history(year)`.

    Args:
        year: Ano (ex.: 2026).

    Returns:
        Lista esparsa ``[{date, total_min, sessoes}]`` — só dias com sessão
        produtiva aparecem (o frontend densifica, mesmo padrão de `HabitHeatmap`).
    """
    # Ano cheio: do 1º de janeiro ao 31 de dezembro.
    start, end = f"{year}-01-01", f"{year}-12-31"
    sessions = _query_sessions(start, end)
    day_totals = FS.aggregate_by_day(sessions)
    return [{"date": d, **stats} for d, stats in sorted(day_totals.items())]


def get_focus_achievements() -> list[dict]:
    """Avalia o catálogo inteiro de conquistas contra o histórico completo de sessões."""
    sessions = _query_sessions()
    return FA.evaluate(sessions, _today_sp())


def get_task_focus_summary(task_id: int) -> dict:
    """Tempo acumulado de foco numa tarefa específica (para o cabeçalho do TaskModal).

    Args:
        task_id: Id da tarefa.

    Returns:
        ``{total_min, sessoes, last_session_at}`` — só sessões concluídas contam
        (mesmo critério de `aggregate_by_day`); `last_session_at` é `None` se nunca
        houve nenhuma.
    """
    sessions = _query_sessions(task_id=task_id)
    # Só sessões concluídas contam como tempo focado (cancelada/abandonada não soma).
    completed = [s for s in sessions if s.get("outcome") == "completed"]
    total_min = sum(s.get("duration_focused_min") or 0 for s in completed)
    # Datas ISO se ordenam como texto, então `max` acha a mais recente; default None se não há sessão.
    last_session_at = max((s["started_at"] for s in completed), default=None)
    return {
        "total_min": total_min,
        "sessoes": len(completed),
        "last_session_at": last_session_at,
    }


def list_timed(limit: int = 3) -> list[dict]:
    """Dizer quanto tempo a pessoa costuma levar no que já cronometrou, do mais recente ao mais antigo

    Serve só para informar: não compara com meta nem com a vez anterior.

    Args:
        limit: Quantas coisas diferentes devolver.

    Returns:
        ``[{"name": str, "minutes": int, "times": int}]``. ``minutes`` é a mediana (o valor do meio), para um dia fora do
        comum não mudar a resposta. Cronômetro sem nome não entra, porque não dá para saber do que era. Menos de um
            minuto também não: quase sempre é um toque sem querer, e puxaria o valor para baixo.
    """
    rows = run_select(
        f"SELECT {_SESSION_COLUMNS} {_SESSION_JOIN} WHERE fs.outcome = 'completed' "
        "AND COALESCE((to_jsonb(fs)->>'count_up')::boolean, FALSE) ORDER BY fs.ended_at DESC LIMIT 100",
        {},
    )
    found: dict[str, dict] = {}
    known: dict[tuple, Optional[str]] = {}  # o nome de um livro ou jogo mora em outro agente: pergunta uma vez só por item
    for row in rows:
        place = (row["activity_kind"], row["activity_ref"])
        if place not in known:
            known[place] = (_activity(*place) or {}).get("name")
        name = row["task_title"] or row["habit_name"] or known[place]
        minutes = _duration_focused_min(row, row["ended_at"])
        if not name or minutes < 1:
            continue
        # "Lavar louça" e "lavar louça" são a mesma coisa. Vale a escrita mais recente.
        item = found.setdefault(name.strip().casefold(), {"name": name.strip(), "all": []})
        item["all"].append(minutes)
    return [{"name": i["name"], "minutes": round(median(i["all"])), "times": len(i["all"])} for i in list(found.values())[:limit]]
