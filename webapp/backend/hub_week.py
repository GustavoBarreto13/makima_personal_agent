"""Agenda local do Hub (spec 087): hoje + seis dias em America/Sao_Paulo.

Junta, numa lista única e sem duplicatas, o que a tela Hoje precisa mostrar:
agenda do Calendar Hub (Kaguya, cinema da Akane, episódios da Mai/Marin), tarefas e
hábitos da Kaguya, viagens da Yato, digest da Lucy e o registro do dia da Violet. Também
monta o "Continue de onde parou" (foco, viagem, Frieren, Marin, Mai, Futaba, Kurisu), com a ação
direta de cada um e o caminho para desfazer (spec 097).

Dado de saúde não entra no Hoje (spec 097, FR-035): tarefa marcada como `privada` na Kaguya fica de fora.

Cada fonte falha de forma independente: o erro vira o nome da fonte em `errors` e os
demais dados continuam aparecendo (edge case "falha parcial" da spec).

Usage:
    from webapp.backend.hub_week import week
    data = week()  # {"events": [...], "resume": [...], "errors": [...], "visible": {...}|None}
"""
from contextlib import contextmanager
from datetime import datetime, timedelta
import logging

from agents.db import run_select
from agents.kaguya.tz import now_sp

log = logging.getLogger(__name__)

# Tarefa privada (saúde), ou que está dentro de uma. Lida por `to_jsonb` porque a coluna pode não existir num banco antigo.
_PRIVATE_SQL = """WITH RECURSIVE acima AS (
        SELECT t.id AS origem, t.parent_id, to_jsonb(t) AS linha FROM tasks t WHERE t.id = ANY(%s)
        UNION ALL
        SELECT a.origem, t.parent_id, to_jsonb(t) FROM tasks t JOIN acima a ON t.id = a.parent_id)
    SELECT DISTINCT origem AS id FROM acima WHERE (linha->>'privada')::boolean"""

# Máximo de itens em "Continue de onde parou".
MAX_RESUME = 6

# "Continue de onde parou": para cada agente, o destino base e a consulta do item em andamento.
# Consultas fixas (sem entrada do usuário); cada uma é limitada a 1 linha, a mais recente.
_CONTINUE = {
    "frieren": ("/frieren/livro/", "SELECT id,title,updated_at FROM books WHERE NOT deleted AND status='lendo'"),
    "marin": ("/marin/anime/", "SELECT id,title,updated_at FROM anime WHERE NOT deleted AND status='assistindo'"),
    "mai": ("/mai/serie/", "SELECT id,title,updated_at FROM series WHERE NOT deleted AND status='assistindo'"),
    "futaba": ("/futaba/jogo/", "SELECT id,title,updated_at FROM games WHERE NOT deleted AND status IN ('jogando','continuo')"),
    "kurisu": ("/kurisu/nota/", "SELECT id,title,updated_at FROM kurisu_notes WHERE deleted_at IS NULL "
               "AND split_part(lower(path), '/', 1) <> 'privado'"),
}


def is_payment(task: dict) -> bool:
    """Dizer se a tarefa é um pagamento: abre a Nami em vez de ser concluída no Hoje (spec 087, FR-005)

    Example:
        >>> is_payment({"title": "Pagar luz"}), is_payment({"title": "Ligar", "project_name": "Casa"})
        (True, False)
    """
    return ((task.get("project_name") or "").lower().startswith("finan") or "Valor esperado: R$" in (task.get("description") or "")
            or task["title"].lower().startswith("pagar "))


def private_ids(ids: list[int]) -> set[int]:
    """Achar, entre estas tarefas, as que são privadas (dado de saúde) ou estão dentro de uma privada"""
    return {row["id"] for row in run_select(_PRIVATE_SQL, (ids,))} if ids else set()


def day_tasks() -> list[dict]:
    """Listar as tarefas que podem ser o primeiro passo ou uma prioridade de hoje

    Entram as que vencem até hoje, as com prazo final até hoje e as separadas no Meu Dia. Ficam de fora eventos, pagamentos,
    tarefas adiadas, privadas, só da IA e as que esperam outra pessoa (a não ser que tenham sido separadas para hoje).

    Returns:
        Tarefas no formato de `hub_focus.plan`, com `first_step` = primeira subtarefa aberta.
    """
    from agents.kaguya.task_state import chargeable_sql

    today = now_sp().date().isoformat()
    rows = run_select(f"""SELECT t.id, t.title, t.description, t.effort, t.duration_min, t.priority, t.due_time,
            t.due_date::text AS due, t.deadline::text AS deadline, t.my_day_date::text AS my_day, p.name AS project_name,
            (SELECT s.title FROM tasks s WHERE s.parent_id = t.id AND s.completed_at IS NULL AND s.deleted_at IS NULL
             ORDER BY s.position, s.id LIMIT 1) AS first_step
        FROM tasks t JOIN task_projects p ON p.id = t.project_id LEFT JOIN task_columns c ON c.id = t.column_id
        WHERE t.completed_at IS NULL AND t.deleted_at IS NULL AND p.archived_at IS NULL AND p.deleted_at IS NULL
          AND t.type = 'task' AND t.executor <> 'ai' AND (t.start_date IS NULL OR t.start_date <= %(today)s)
          AND (t.my_day_date = %(today)s
               OR (t.parent_id IS NULL AND (t.due_date <= %(today)s OR t.deadline <= %(today)s) AND {chargeable_sql()}))""",
                      {"today": today})
    hidden = private_ids([r["id"] for r in rows])
    return [{**r, "due_time": str(r["due_time"])[:5] if r["due_time"] else None} for r in rows if r["id"] not in hidden and not is_payment(r)]


def _next_episode_mai(series_id: str) -> dict | None:
    """Achar o próximo episódio já lançado que falta ver, na primeira vez ou na reassistida atual

    Marcar um episódio na Mai marca também os anteriores da temporada, e desmarcar apaga os seguintes. Por isso só há ação
    direta quando o Desfazer volta exatamente ao que era: sem episódios vistos fora de ordem e sem encerrar uma reassistida.

    Returns:
        `{"season", "episode"}`, ou None quando é melhor abrir a série.
    """
    # Import tardio, como nas outras pontes deste arquivo. A regra de "já saiu" é da Mai e vale pela data de estreia.
    from agents.mai.airing import aired_sql

    rows = run_select(f"""SELECT e.season_number AS season, e.episode_number AS episode, COALESCE(s.is_rewatching, FALSE) AS again,
            CASE WHEN COALESCE(s.is_rewatching, FALSE) THEN w.series_id IS NOT NULL ELSE e.watched END AS seen
        FROM series_episodes e JOIN series s ON s.id = e.series_id
        LEFT JOIN series_episode_watches w ON w.series_id = e.series_id AND w.season_number = e.season_number
             AND w.episode_number = e.episode_number AND w.cycle = COALESCE(s.current_cycle, 1)
        WHERE e.series_id = %s AND e.season_number > 0 AND {aired_sql('e')}
        ORDER BY e.season_number, e.episode_number""", (series_id,))
    left = [r for r in rows if not r["seen"]]
    if not left:
        return None
    first = left[0]
    skipped = any(r["seen"] and r["season"] == first["season"] and r["episode"] > first["episode"] for r in rows)
    if skipped or (first["again"] and len(left) == 1):
        return None
    return dict(season=first["season"], episode=first["episode"])


def _resume_action(agent: str, item_id: str) -> dict | None:
    """Montar a ação direta de um item em andamento

    Args:
        agent: Agente dono do item.
        item_id: Id do item no agente.

    Returns:
        `{"type", "label", "payload"}`, ou None quando só faz sentido abrir (nota, jogo) ou não há mais o que avançar.
    """
    if agent == "mai":
        # Marca o episódio na série. O desfazer é desmarcar o mesmo episódio.
        ep = _next_episode_mai(item_id)
        return ep and dict(type="episode", label=f"Vi T{ep['season']} E{ep['episode']}", payload=dict(agent="mai", id=item_id, **ep))
    if agent == "marin":
        # Registra uma sessão de um episódio. O desfazer apaga essa sessão.
        row = run_select("""SELECT a.episodes_watched, a.episodes_total, (SELECT COALESCE(SUM(w.episodes_count), 0) FROM watch_logs w
                WHERE w.anime_id = a.id AND w.cycle = COALESCE(a.current_cycle, 1)) AS logged
            FROM anime a WHERE a.id = %s""", (item_id,))[0]
        seen = int(row["episodes_watched"] or 0)
        ep = seen + 1
        # A Marin recalcula o progresso pela soma das sessões. Se ele veio de fora (MyAnimeList) sem sessões, registrar
        # daqui perderia a contagem: nesse caso só oferece abrir.
        if seen != int(row["logged"]) or (row["episodes_total"] and ep > row["episodes_total"]):
            return None
        return dict(type="episode", label=f"Vi o ep. {ep}", payload=dict(agent="marin", id=item_id, episode=ep))
    if agent == "frieren":
        # Só a pessoa sabe até onde leu: a tela pergunta o número, já com a posição atual.
        from agents.frieren.units import base_position, normalize_unit
        row = run_select("""SELECT b.progress_unit, b.first_unit, b.total_pages,
                (SELECT page_end FROM reading_logs r WHERE r.book_id = b.id AND r.cycle = COALESCE(b.current_cycle, 1)
                 ORDER BY r.date DESC, r.created_at DESC LIMIT 1) AS at
            FROM books b WHERE b.id = %s""", (item_id,))[0]
        unit = normalize_unit(row["progress_unit"])
        at = row["at"] if row["at"] is not None else base_position(row["first_unit"], unit)
        return dict(type="pages", label="Avancei", payload=dict(agent="frieren", id=item_id, at=int(at), total=row["total_pages"], unit=unit))
    return None


def week(hide: set[str] | None = None) -> dict:
    """Montar a agenda dos próximos sete dias e o "Continue de onde parou".

    Os itens são deduplicados por chave estável (agente + tipo + id + data), então um evento
    que aparece em várias fontes entra uma vez. Itens fora do intervalo local de sete dias são
    descartados, exceto tarefas vencidas.

    Args:
        hide: Agentes trancados no aparelho (spec 100). Os itens deles não são lidos nem contados.

    Returns:
        Dicionário com:
            events: itens ordenados por dia e horário (`id`, `agent`, `title`, `href`, `day`,
                `time` e, quando houver, `overdue`, `task`, `payment`, `habit`, `target`, `unit` e `value`,
                que é o parcial de hoje do hábito). `ref` é a tarefa por trás do item, mesmo quando não dá para concluir
                aqui, e `appointment` diz que é um compromisso.
            resume: até seis itens em andamento: foco ativo e viagem em curso primeiro, depois do mais
                recente ao mais antigo. `action` traz a ação direta, quando houver progresso a avançar.
            errors: nomes das fontes que falharam (ordenados, sem repetição).
            visible: ids das fontes visíveis no Calendar Hub, ou None se desconhecido.
    """
    # Imports adiados: as tools da Kaguya puxam dependências pesadas e só são necessárias aqui.
    from agents.kaguya import calendar_hub
    from agents.kaguya.tools_calendar import list_tasks_in_range
    from agents.kaguya.tools_habits import list_habits
    from agents.kaguya.tools_tasks import list_tasks_today
    from agents.nami.boleto import sugere_saude

    # Intervalo local: hoje e os seis dias seguintes, como AAAA-MM-DD (comparáveis como texto).
    now = now_sp()
    start = now.date().isoformat()
    end = (now.date() + timedelta(days=6)).isoformat()
    events, errors, resume = {}, [], []
    hide = hide or set()
    pinned = []  # o que está acontecendo agora (foco e viagem): vem antes dos itens por data

    @contextmanager
    def source(name):
        """Isolar uma fonte: qualquer exceção vira o nome dela em `errors`, sem derrubar as demais."""
        try:
            yield
        except Exception:
            log.warning("Hub: fonte indisponível %s", name, exc_info=True)
            errors.append(name)

    def add(agent, key, title, href, day=start, time=None, **extra):
        """Registrar um item se estiver no intervalo (ou vencido); a primeira ocorrência da chave vence."""
        if agent not in hide and (start <= day <= end or extra.get("overdue")):
            events.setdefault(key, dict(id=key, agent=agent, title=title, href=href,
                                        day=day, time=time, **extra))

    # Fontes visíveis no Calendar Hub (preferência do usuário); None = não sabemos, mostrar tudo.
    visible = None
    with source("agenda"):
        calendar = calendar_hub.aggregate(start, end)
        errors.extend(calendar.get("errors", []))
        if "sources" in calendar:
            visible = {s["id"] for s in calendar["sources"]}
        for item in calendar["items"]:
            kind, agent = item.get("kind"), item["cal"]
            # Violet (privado), Frieren e Nami (vêm por outros blocos) e aniversários (vêm da Komi
            # em "Precisa de atenção") ficam fora da agenda para não duplicar nem vazar conteúdo.
            # Maomao é saúde: nunca entra aqui, mesmo que um dia ganhe agenda própria.
            if agent in ("violet", "frieren", "nami", "maomao") or kind == "birthday":
                continue
            # Das mídias, só o que tem data marcada: episódio novo e sessão de cinema.
            if agent in ("mai", "marin", "akane") and kind not in ("series-episode", "anime-episode", "cinema-session"):
                continue
            # Horário no fuso de São Paulo; eventos de dia inteiro ficam sem horário.
            time = None
            if item.get("start") and not item.get("all_day"):
                dt = datetime.fromisoformat(item["start"])
                if dt.tzinfo:
                    dt = dt.astimezone(now.tzinfo)
                time = dt.strftime("%H:%M")
            key = f"{agent}-{kind}-{item.get('ref_id') or item['title']}-{item['date']}"
            add(agent, key, item["title"], item.get("deep_link") or "/kaguya", item["date"], time)

    # Tarefas e hábitos só se a Kaguya estiver visível no Calendar Hub.
    if "kaguya" not in hide and (visible is None or "kaguya" in visible):
        with source("kaguya"):
            tasks = list_tasks_in_range(start, end)
            tasks.extend(list_tasks_today(only_chargeable=True)["overdue"])
            # Tarefa de saúde não aparece no Hoje, nem recolhida.
            hidden = private_ids([t["id"] for t in tasks if t.get("id")] + [t["series_task_id"] for t in tasks if t.get("series_task_id")])
            for task in tasks:
                if task.get("id") in hidden or task.get("series_task_id") in hidden:
                    continue
                # Ignora concluídas e as que ainda não começaram (data de início futura).
                if task.get("completed_at") or (task.get("start_date") or "") > start and task["due_date"] <= start:
                    continue
                day = task["due_date"]
                key = f"task-{task.get('id') or task.get('series_task_id')}-{day}"
                # Pagamento é ação sensível: abre a Nami em vez de oferecer "Concluir" no Hoje (FR-005).
                payment = is_payment(task)
                # Só tarefas reais e comuns ganham botões; ocorrências virtuais e eventos abrem a Kaguya.
                # Conta de saúde não diz de quem é, igual ao bloco "Precisa de você".
                title = "Uma conta" if payment and sugere_saude(task["title"]) else task["title"]
                editable = not payment and not task.get("is_virtual") and task.get("type") != "event"
                add("kaguya", key, title, "/nami/recorrentes" if payment else f"/kaguya/tarefa/{task['id']}" if task["id"] else "/kaguya/calendario",
                    day, task.get("due_time"), overdue=day < start, task=task["id"] if editable else None, payment=payment,
                    ref=task.get("id") or task.get("series_task_id"), appointment=task.get("type") == "event")
        with source("hábitos"):
            for habit in list_habits():
                if not habit.get("done_today"):
                    # `target`/`unit` presentes = hábito quantitativo (o Hoje pede o valor ao marcar).
                    add("kaguya", f"habit-{habit['id']}", habit["name"], "/kaguya/habitos",
                        habit=habit["id"], target=habit.get("target_value"), unit=habit.get("unit"),
                        value=habit.get("today_value"))

    with source("yato"):
        # Viagens que tocam o intervalo, com o número de itens pendentes do checklist.
        trips = run_select("""SELECT id, city, start_date, status,
            (SELECT COUNT(*) FROM trip_checklist_items c WHERE c.trip_id=trips.id AND NOT c.done AND c.deleted_at IS NULL) AS pending
            FROM trips WHERE NOT deleted
            AND status IN ('planejando','confirmada','em_curso') AND start_date <= %s AND end_date >= %s""", (end, start)) if "yato" not in hide else []
        for trip in trips:
            title = "Viagem · " + trip["city"]
            if trip["pending"]:
                title += f" · {trip['pending']} pendente(s)"
            # Viagem em curso aparece hoje; futura, no dia da partida.
            add("yato", f"trip-{trip['id']}", title, f"/yato/viagem/{trip['id']}",
                max(start, trip["start_date"].isoformat()))
            # Quem está viajando quer o roteiro à mão: a viagem em curso também entra em "Continue".
            if trip["start_date"].isoformat() <= start:
                pinned.append(dict(id=f"yato-{trip['id']}", agent="yato", href=f"/yato/viagem/{trip['id']}", title="Viagem · " + trip["city"]))
        # Itens do roteiro com data no intervalo.
        for item in run_select("""SELECT i.id, i.trip_id, i.title, i.day_date, i.start_time FROM trip_items i
                JOIN trips t ON t.id=i.trip_id WHERE NOT t.deleted AND i.deleted_at IS NULL
                AND t.status IN ('planejando','confirmada','em_curso') AND i.day_date BETWEEN %s AND %s""", (start, end)):
            add("yato", f"itinerary-{item['id']}", item["title"], f"/yato/viagem/{item['trip_id']}",
                item["day_date"].isoformat(), str(item["start_time"])[:5] if item["start_time"] else None)
    with source("lucy"):
        # Digest da Lucy vem pela Central de Avisos; mostra só que existe (sem trechos dos e-mails).
        rows = run_select("""SELECT id FROM notifications WHERE agent='lucy' AND kind='lucy_digest'
            AND read_at IS NULL AND archived_at IS NULL AND created_at >= NOW() - interval '24 hours'
            ORDER BY id DESC LIMIT 1""")
        if rows:
            add("lucy", "digest", "Resumo de e-mails disponível", f"/avisos/notificacoes/ler/{rows[0]['id']}")
    with source("violet"):
        # Diário: só o fato de ter escrito hoje, nunca o conteúdo (privacidade, cenário 4 da história 1).
        from agents.journal.tools import _has_content
        if run_select(f"SELECT 1 FROM journal_pages p WHERE p.date = %s AND {_has_content('p')} LIMIT 1", (start,)):
            add("violet", "journal", "Diário atualizado hoje", "/violet")

    # "Continue de onde parou": um item por agente, cada um isolado.
    for agent, (href, query) in _CONTINUE.items():
        if agent in hide:
            continue
        with source(agent):
            for row in run_select(query + " ORDER BY updated_at DESC NULLS LAST LIMIT 1"):
                item = dict(id=f"{agent}-{row['id']}", agent=agent, href=href + str(row["id"]), title=row["title"], updated=str(row["updated_at"]))
                try:
                    item["action"] = _resume_action(agent, row["id"])
                except Exception:
                    # Sem a ação, o item continua servindo para abrir.
                    log.warning("Hub: ação de continuar indisponível em %s", agent, exc_info=True)
                resume.append(item)
    with source("foco"):
        from agents.kaguya.tools_focus import get_active_session
        session = None if "kaguya" in hide else get_active_session()
        if session:
            pinned.insert(0, dict(id=f"focus-{session['id']}", agent="kaguya", href="/foco",
                                  title=session.get("task_title") or session.get("habit_name") or "Foco livre",
                                  action=dict(type="focus", label="Voltar ao foco", payload={})))
    # Ordem da agenda: dia e depois horário; itens sem horário vão para o fim do dia.
    ordered = sorted(events.values(), key=lambda item: (item["day"], item["time"] or "99:99"))
    return dict(events=ordered, resume=(pinned + sorted(resume, key=lambda r: r["updated"], reverse=True))[:MAX_RESUME],
                errors=sorted(set(errors)), visible=visible)
