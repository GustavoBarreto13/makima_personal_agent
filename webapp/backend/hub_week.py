"""Agenda local do Hub (spec 087): hoje + seis dias em America/Sao_Paulo.

Junta, numa lista única e sem duplicatas, o que a tela Hoje precisa mostrar:
agenda do Calendar Hub (Kaguya, cinema da Akane, episódios da Mai/Marin), tarefas e
hábitos da Kaguya, viagens da Yato, digest da Lucy e o registro do dia da Violet. Também
monta o "Continue de onde parou" (Frieren, Marin, Mai, Kurisu).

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

# "Continue de onde parou": para cada agente, o destino base e a consulta do item em andamento.
# Consultas fixas (sem entrada do usuário); cada uma é limitada a 1 linha, a mais recente.
_CONTINUE = {
    "frieren": ("/frieren/livro/", "SELECT id,title,updated_at FROM books WHERE NOT deleted AND status='lendo'"),
    "marin": ("/marin/anime/", "SELECT id,title,updated_at FROM anime WHERE NOT deleted AND status='assistindo'"),
    "mai": ("/mai/serie/", "SELECT id,title,updated_at FROM series WHERE NOT deleted AND status='assistindo'"),
    "futaba": ("/futaba/jogo/", "SELECT id,title,updated_at FROM games WHERE NOT deleted AND status IN ('jogando','continuo')"),
    "kurisu": ("/kurisu/nota/", "SELECT id,title,updated_at FROM kurisu_notes WHERE deleted_at IS NULL"),
}


def week() -> dict:
    """Montar a agenda dos próximos sete dias e o "Continue de onde parou".

    Os itens são deduplicados por chave estável (agente + tipo + id + data), então um evento
    que aparece em várias fontes entra uma vez. Itens fora do intervalo local de sete dias são
    descartados, exceto tarefas vencidas.

    Returns:
        Dicionário com:
            events: itens ordenados por dia e horário (`id`, `agent`, `title`, `href`, `day`,
                `time` e, quando houver, `overdue`, `task`, `habit`, `target`, `unit`).
            resume: até quatro itens em andamento, do mais recente ao mais antigo.
            errors: nomes das fontes que falharam (ordenados, sem repetição).
            visible: ids das fontes visíveis no Calendar Hub, ou None se desconhecido.
    """
    # Imports adiados: as tools da Kaguya puxam dependências pesadas e só são necessárias aqui.
    from agents.kaguya import calendar_hub
    from agents.kaguya.tools_calendar import list_tasks_in_range
    from agents.kaguya.tools_habits import list_habits
    from agents.kaguya.tools_tasks import list_tasks_today

    # Intervalo local: hoje e os seis dias seguintes, como AAAA-MM-DD (comparáveis como texto).
    now = now_sp()
    start = now.date().isoformat()
    end = (now.date() + timedelta(days=6)).isoformat()
    events, errors, resume = {}, [], []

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
        if start <= day <= end or extra.get("overdue"):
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
            if agent in ("violet", "frieren", "nami") or kind == "birthday":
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
    if visible is None or "kaguya" in visible:
        with source("kaguya"):
            tasks = list_tasks_in_range(start, end)
            tasks.extend(list_tasks_today(only_chargeable=True)["overdue"])
            for task in tasks:
                # Ignora concluídas e as que ainda não começaram (data de início futura).
                if task.get("completed_at") or (task.get("start_date") or "") > start and task["due_date"] <= start:
                    continue
                day = task["due_date"]
                key = f"task-{task.get('id') or task.get('series_task_id')}-{day}"
                # Pagamento é ação sensível: abre a Nami em vez de oferecer "Concluir" no Hoje (FR-005).
                payment = (task.get("project_name") or "").lower().startswith("finan") or (
                    "Valor esperado: R$" in (task.get("description") or "") or
                    task["title"].lower().startswith("pagar "))
                # Só tarefas reais e comuns ganham botões; ocorrências virtuais e eventos abrem a Kaguya.
                editable = not payment and not task.get("is_virtual") and task.get("type") != "event"
                add("kaguya", key, task["title"], "/nami/recorrentes" if payment else f"/kaguya/tarefa/{task['id']}" if task["id"] else "/kaguya/calendario",
                    day, task.get("due_time"), overdue=day < start, task=task["id"] if editable else None)
        with source("hábitos"):
            for habit in list_habits():
                if not habit.get("done_today"):
                    # `target`/`unit` presentes = hábito quantitativo (o Hoje pede o valor ao marcar).
                    add("kaguya", f"habit-{habit['id']}", habit["name"], "/kaguya/habitos",
                        habit=habit["id"], target=habit.get("target_value"), unit=habit.get("unit"))

    with source("yato"):
        # Viagens que tocam o intervalo, com o número de itens pendentes do checklist.
        trips = run_select("""SELECT id, city, start_date,
            (SELECT COUNT(*) FROM trip_checklist_items c WHERE c.trip_id=trips.id AND NOT c.done) AS pending
            FROM trips WHERE NOT deleted
            AND status IN ('planejando','confirmada','em_curso') AND start_date <= %s AND end_date >= %s""", (end, start))
        for trip in trips:
            title = "Viagem · " + trip["city"]
            if trip["pending"]:
                title += f" · {trip['pending']} pendente(s)"
            # Viagem em curso aparece hoje; futura, no dia da partida.
            add("yato", f"trip-{trip['id']}", title, f"/yato/viagem/{trip['id']}",
                max(start, trip["start_date"].isoformat()))
        # Itens do roteiro com data no intervalo.
        for item in run_select("""SELECT i.id, i.trip_id, i.title, i.day_date, i.start_time FROM trip_items i
                JOIN trips t ON t.id=i.trip_id WHERE NOT t.deleted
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
        with source(agent):
            for row in run_select(query + " ORDER BY updated_at DESC NULLS LAST LIMIT 1"):
                # Destinos terminados em "/" recebem o id (detalhe); os demais abrem a página do agente.
                resume.append(dict(id=f"{agent}-{row['id']}", agent=agent, href=href + str(row["id"]) if href.endswith("/") else href,
                                   title=row["title"], updated=str(row["updated_at"])))
    # Ordem da agenda: dia e depois horário; itens sem horário vão para o fim do dia.
    ordered = sorted(events.values(), key=lambda item: (item["day"], item["time"] or "99:99"))
    return dict(events=ordered, resume=sorted(resume, key=lambda r: r["updated"], reverse=True)[:4],
                errors=sorted(set(errors)), visible=visible)
