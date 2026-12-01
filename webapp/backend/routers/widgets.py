"""Router dos widgets da tela inicial do Android (`/api/widgets/*`).

Respostas **mínimas e já prontas para desenhar** (poupam bateria e dados), em cima das mesmas funções que o
webapp usa — nenhuma regra de negócio é duplicada aqui.

Autenticação: o widget roda fora do WebView e não tem a sessão do app, então usa o **token de widget**
(`widget_auth.py`), aceito só neste prefixo. A única rota que usa a sessão normal é `POST /token`, chamada
pelo app (WebView) para entregar/renovar o token ao código nativo.

Rotas:
    POST /token                       — (sessão do app) emite o token do widget
    GET  /tasks?source=...            — lista de tarefas de uma visão, lista, filtro salvo ou tag
    POST /tasks/{id}/complete         — concluir uma tarefa
    POST /tasks/{id}/reopen           — desfazer (reabrir)
    GET  /agenda?days=&sources=       — agenda dos próximos dias (tudo que o Calendário da Kaguya mostra; até 180 dias)
    GET  /habits                      — hábitos com a semana (domingo → sábado)
    POST /habits/{id}/checkin         — marcar hoje
    DELETE /habits/{id}/checkin       — desmarcar hoje (desfazer)

Usage:
    app.include_router(widgets_router.router, prefix="/api/widgets", tags=["widgets"])
"""

from datetime import date, timedelta
from typing import Any, Optional

from fastapi import APIRouter, Depends, Header, HTTPException, Query

from agents.db import run_select
from agents.kaguya import tools_habits, tools_tasks
from agents.kaguya.calendar_hub import aggregate
from agents.kaguya.tools_filters import list_tasks_by_builtin, list_tasks_by_filter, list_today_overdue
from agents.kaguya.tools_tags import list_tasks_by_tag
from agents.kaguya.tools_calendar import list_tasks_in_range
from agents.kaguya.tools_tasks import list_tasks, list_my_day
from agents.kaguya.tools_views import list_view_inbox, list_view_next7
from agents.kaguya.tz import now_sp, today_sp
from webapp.backend.deps import require_user
from webapp.backend.widget_auth import WidgetAuthError, issue_widget_token, read_widget_token

router = APIRouter()

# Limites: o widget maior (4×4) mostra ~12 linhas; mandar mais só gasta dados e bateria.
MAX_TASKS = 30
MAX_AGENDA_DAYS = 180  # a agenda rola dentro do widget: o limite é de tamanho da resposta, não de tela
_WEEKDAY_CODE = ("MO", "TU", "WE", "TH", "FR", "SA", "SU")  # date.weekday(): segunda = 0


# ─── Autenticação ─────────────────────────────────────────────────────────────

def require_widget(authorization: str = Header(default="")) -> dict:
    """Validar o token do widget (cabeçalho `Authorization: Bearer ...`).

    Returns:
        `{"email", "did"}` do token.

    Raises:
        HTTPException: 401/403 com texto seguro para mostrar no widget.
    """
    if not authorization.lower().startswith("bearer "):
        raise HTTPException(status_code=401, detail="Sem token do widget.")
    try:
        return read_widget_token(authorization[7:].strip())
    except WidgetAuthError as exc:
        raise HTTPException(status_code=exc.status, detail=exc.message) from exc


@router.post("/token")
def issue_token(user: dict = Depends(require_user)) -> dict:
    """Emitir (ou renovar) o token dos widgets deste aparelho. Só funciona no app (sessão com aparelho)."""
    device_id = user.get("did")
    if not device_id:
        raise HTTPException(status_code=400, detail="Os widgets só existem no app do Android.")
    return {"token": issue_widget_token(user["email"], device_id)}


# ─── Fontes (tela de configuração do widget) ──────────────────────────────────

VIEWS = [
    {"source": "view:myday", "name": "Meu Dia"},
    {"source": "view:today", "name": "Hoje + vencidas"},
    {"source": "view:next7", "name": "Próximos 7 dias"},
    {"source": "view:inbox", "name": "Caixa de entrada"},
]


def build_sources(sidebar: dict, tags: list[dict], builtins: list[dict]) -> dict:
    """Opções da tela de configuração, já no formato `source` que `GET /tasks` aceita (função pura)."""
    return {
        "views": VIEWS,
        "lists": [{"source": f"project:{p['id']}", "name": p["name"]} for p in sidebar.get("projects") or [] if p.get("id") and not p.get("is_inbox")],
        "filters": [{"source": f"filter:{f['id']}", "name": f["name"]} for f in sidebar.get("filters") or []]
        + [{"source": f"builtin:{b['key']}", "name": b["name"]} for b in builtins],
        "tags": [{"source": f"tag:{t['name']}", "name": f"#{t['name'].lstrip('#')}"} for t in tags],
    }


def build_agenda_sources(hub_sources: list[dict]) -> list[dict]:
    """Fontes que a agenda pode juntar, com `on` = como o Calendário da Kaguya as deixa por padrão (função pura)."""
    out = [{"id": _TASKS_SOURCE, "name": "Tarefas e compromissos", "on": True}, {"id": _GCAL_SOURCE, "name": "Google Calendar", "on": True}]
    out += [{"id": s["id"], "name": s.get("name") or s["id"], "on": bool(s.get("visible", True))} for s in hub_sources if s["id"] not in _SKIP_SOURCES]
    return out


@router.get("/sources")
def widget_sources(_: dict = Depends(require_widget)) -> dict:
    """Visões, listas, filtros salvos e tags do widget de tarefas, e as fontes da agenda (para a tela de configuração)."""
    from agents.kaguya.calendar_hub import list_sources
    from agents.kaguya.tools_filters import list_builtin_filters
    from agents.kaguya.tools_projects import get_sidebar
    from agents.kaguya.tools_tags import list_tags

    out = build_sources(get_sidebar(), list_tags(), list_builtin_filters())
    out["agenda"] = build_agenda_sources(list_sources(with_prefs=True))
    return out


# ─── Tarefas ──────────────────────────────────────────────────────────────────

def _task_item(t: dict, today: str) -> dict:
    """Reduzir uma tarefa serializada ao que o widget desenha."""
    due = t.get("due_date")
    return {
        "id": t["id"],
        "title": t.get("title") or "",
        "due": due,
        "time": t.get("due_time"),
        "priority": t.get("priority") or 0,
        "late": bool(due and due < today),
    }


def _source_tasks(source: str, space: Optional[str]) -> tuple[str, list[dict]]:
    """Resolver `source` (`view:myday|today|next7|inbox`, `project:<id>`, `filter:<id>`, `builtin:<key>`, `tag:<nome>`).

    Returns:
        `(rótulo para o cabeçalho, tarefas abertas)`.

    Raises:
        HTTPException: 400 se a fonte for desconhecida.
    """
    kind, _, ref = source.partition(":")
    if kind == "view":
        if ref == "myday":
            return "Meu Dia", list(list_my_day(None).get("plano") or [])
        if ref == "today":
            return "Hoje + vencidas", list(list_today_overdue(space))
        if ref == "next7":
            return "Próximos 7 dias", list(list_view_next7(space))
        if ref == "inbox":
            return "Caixa de entrada", list(list_view_inbox(space))
    elif kind == "project" and ref.isdigit():
        name = next((r["name"] for r in run_select("SELECT name FROM task_projects WHERE id = %(id)s", {"id": int(ref)})), "Lista")
        return name, [t for t in list_tasks(int(ref)) if not t.get("completed_at")]
    elif kind == "filter" and ref.isdigit():
        name = next((r["name"] for r in run_select("SELECT name FROM task_filters WHERE id = %(id)s", {"id": int(ref)})), "Filtro")
        return name, list(list_tasks_by_filter(int(ref), space).get("tasks") or [])
    elif kind == "builtin" and ref:
        return ref, list(list_tasks_by_builtin(ref, space))
    elif kind == "tag" and ref:
        return f"#{ref.lstrip('#')}", list(list_tasks_by_tag(ref))
    raise HTTPException(status_code=400, detail="Fonte de tarefas desconhecida.")


@router.get("/tasks")
def widget_tasks(
    source: str = Query("view:myday", description="view:myday|today|next7|inbox · project:<id> · filter:<id> · builtin:<chave> · tag:<nome>"),
    space: Optional[str] = Query(None, description="work | personal"),
    limit: int = Query(MAX_TASKS, ge=1, le=MAX_TASKS),
    _: dict = Depends(require_widget),
) -> dict:
    """Tarefas abertas de uma fonte, ordenadas (atrasadas, depois por data/hora/prioridade), prontas para desenhar."""
    title, tasks = _source_tasks(source, space)
    today = today_sp().isoformat()
    items = [_task_item(t, today) for t in tasks if t.get("id") is not None]
    # Atrasadas primeiro; dentro de cada grupo, data → hora → prioridade mais alta. Sem data vai para o fim.
    items.sort(key=lambda i: (i["due"] is None, i["due"] or "", i["time"] or "99:99", -(i["priority"] or 0), i["id"]))
    return {
        "title": title,
        "total": len(items),
        "late": sum(1 for i in items if i["late"]),
        "items": items[:limit],
        "updated_at": now_sp().isoformat(timespec="minutes"),
    }


@router.post("/tasks/{task_id}/complete")
def widget_complete_task(task_id: int, _: dict = Depends(require_widget)) -> dict:
    """Concluir uma tarefa (toque na caixinha). Tarefa com subtarefas abertas pede o app (409)."""
    rows = run_select("SELECT completed_at IS NOT NULL AS done FROM tasks WHERE id = %(id)s AND deleted_at IS NULL", {"id": task_id})
    if not rows:
        raise HTTPException(status_code=404, detail="Tarefa não encontrada.")
    if rows[0]["done"]:
        return {"status": "ok"}  # toque repetido não gera outra ocorrência de recorrente
    result = tools_tasks.complete_task(task_id, cascade=False)
    if result.get("needs_cascade"):
        raise HTTPException(status_code=409, detail="Tem subtarefas abertas — abra o app para concluir.")
    if result.get("status") != "ok":
        raise HTTPException(status_code=400, detail=result.get("message", "Não foi possível concluir."))
    return {"status": "ok"}


@router.post("/tasks/{task_id}/reopen")
def widget_reopen_task(task_id: int, _: dict = Depends(require_widget)) -> dict:
    """Desfazer a conclusão."""
    result = tools_tasks.reopen_task(task_id)
    if result.get("status") != "ok":
        raise HTTPException(status_code=400, detail=result.get("message", "Não foi possível reabrir."))
    return {"status": "ok"}


# ─── Agenda ───────────────────────────────────────────────────────────────────

# Fonte do Calendar Hub → tipo do widget. `kaguya` fica de fora (as tarefas vêm de `list_tasks_in_range`,
# senão apareceriam duas vezes); Frieren/Violet não têm desenho de agenda.
_KIND_BY_SOURCE = {
    "komi": "birthday", "nami": "bill", "akane": "session", "marin": "session", "mai": "session",
    "frieren": "reading", "violet": "diary",
}
_SKIP_SOURCES = {"kaguya"}  # o stub do hub: as tarefas vêm de `list_tasks_in_range`
VALID_KINDS = ("task", "event", "birthday", "bill", "session", "reading", "diary")
# Fontes que NÃO são do hub e a agenda trata à parte.
_TASKS_SOURCE, _GCAL_SOURCE = "tasks", "gcal"


def _hm(iso: Optional[str]) -> Optional[str]:
    """`2026-12-01T14:30:00-03:00` → `14:30`; vazio/dia inteiro → None."""
    if not iso or "T" not in iso:
        return None
    return iso.split("T", 1)[1][:5]


def gcal_hub_items(events: list[dict], start: date, days: int) -> list[dict]:
    """Eventos do Google Calendar (`gcal.list_events`) no formato dos itens do hub (função pura).

    O Google NÃO é uma fonte do Calendar Hub: a tela de Calendário do webapp busca os eventos por `/calendar/events`. Sem
    isto a agenda do widget mostraria tarefas, aniversários e cinema, mas nenhuma reunião.

    Evento de dia inteiro usa `start`/`end` em `AAAA-MM-DD` com `end` EXCLUSIVO (uma viagem de 3 dias aparece nos 3 dias);
    evento com hora cai no dia de `start` (já em UTC-3, ver `gcal._to_brt`).
    """
    window = {(start + timedelta(days=i)).isoformat() for i in range(days)}
    out: list[dict] = []
    for ev in events:
        st, en = ev.get("start") or "", ev.get("end") or ""
        if len(st) == 10:  # dia inteiro
            d = date.fromisoformat(st)
            last = date.fromisoformat(en) if len(en) == 10 else d + timedelta(days=1)
            while d < max(last, date.fromisoformat(st) + timedelta(days=1)):
                if d.isoformat() in window:
                    out.append({"cal": "gcal", "date": d.isoformat(), "title": ev.get("summary") or "", "all_day": True})
                d += timedelta(days=1)
        elif st[:10] in window:
            out.append({"cal": "gcal", "date": st[:10], "title": ev.get("summary") or "", "start": st, "all_day": False})
    return out


def build_agenda(start: date, days: int, kinds: set[str], tasks: list[dict], hub_items: list[dict]) -> list[dict]:
    """Montar a agenda por dia (função pura, testável sem banco).

    Args:
        start: Primeiro dia.
        days: Quantos dias (1–7).
        kinds: Tipos pedidos (`VALID_KINDS`).
        tasks: Tarefas datadas na janela (`list_tasks_in_range`).
        hub_items: Itens do Calendar Hub (`aggregate(...)["items"]`).

    Returns:
        `[{"date", "items": [{"kind", "title", "time", "source"}]}]`, um registro por dia (inclusive vazios),
        com os itens do dia em ordem de hora (dia inteiro primeiro).
    """
    by_day: dict[str, list[dict]] = {(start + timedelta(days=i)).isoformat(): [] for i in range(days)}
    for t in tasks:
        day = t.get("due_date")
        # Compromisso da Kaguya (type="event") é "evento", não "tarefa": quem filtra só eventos também o vê.
        kind = "event" if t.get("type") == "event" else "task"
        if kind in kinds and day in by_day and not t.get("completed_at"):
            by_day[day].append({"kind": kind, "title": t.get("title") or "", "time": t.get("due_time"), "source": "kaguya", "id": t.get("id")})
    for it in hub_items:
        cal = (it.get("cal") or "").split(":")[0]
        if cal in _SKIP_SOURCES or it.get("date") not in by_day:
            continue
        kind = _KIND_BY_SOURCE.get(cal, "event")
        if kind in kinds:
            by_day[it["date"]].append({"kind": kind, "title": it.get("title") or "", "time": None if it.get("all_day") else _hm(it.get("start")), "source": cal})
    out = []
    today_iso = start.isoformat()
    for day, items in by_day.items():
        items.sort(key=lambda i: (i["time"] is not None, i["time"] or ""))
        # Só os dias com algo (e hoje): numa agenda de meses, centenas de dias vazios só pesariam na resposta.
        if items or day == today_iso:
            out.append({"date": day, "items": items})
    return out


def hidden_gcal_calendars(prefs: list[dict]) -> set[str]:
    """Ids dos calendários do Google que o usuário ocultou no Calendário da Kaguya (`gcal:<id>` ou o id puro). Função pura."""
    out: set[str] = set()
    for p in prefs:
        if p.get("visible") is False:
            cid = str(p.get("calendar_id") or "")
            out.add(cid)
            out.add(cid.removeprefix("gcal:"))
    return out


@router.get("/agenda")
def widget_agenda(
    days: int = Query(30, ge=1, le=MAX_AGENDA_DAYS),
    sources: Optional[str] = Query(None, description="tasks,gcal e ids do hub (nami,komi,…). Vazio = as fontes visíveis no Calendário da Kaguya."),
    kinds: Optional[str] = Query(None, description="obsoleto (APK antigo): ignorado — vale `sources`"),
    _: dict = Depends(require_widget),
) -> dict:
    """Agenda dos próximos `days` dias (a partir de hoje): tudo que o Calendário da Kaguya mostra, salvo o que foi desmarcado."""
    wanted = {x.strip() for x in sources.split(",") if x.strip()} if sources else None
    start = today_sp()
    end = start + timedelta(days=days - 1)
    errors: list[str] = []

    tasks: list[dict] = []
    if wanted is None or _TASKS_SOURCE in wanted:
        try:
            tasks = list_tasks_in_range(start.isoformat(), end.isoformat(), None, None)
        except Exception:
            errors.append(_TASKS_SOURCE)

    hub_ids = None if wanted is None else sorted(wanted - {_TASKS_SOURCE, _GCAL_SOURCE})
    hub: list[dict] = []
    if hub_ids is None or hub_ids:
        try:
            res = aggregate(start.isoformat(), end.isoformat(), sources=hub_ids)  # None = só as visíveis nas prefs
            hub, errors = list(res.get("items") or []), errors + list(res.get("errors") or [])
        except Exception:
            errors.append("hub")

    if wanted is None or _GCAL_SOURCE in wanted:
        try:
            from agents.kaguya import calendar_prefs, gcal

            # Sem os alertas de hábito ("Kaguya — Hábitos"): quem avisa é o app, e na agenda só poluiriam (mesma regra do Meu Dia).
            events = gcal.list_events(start.isoformat(), end.isoformat(), exclude=(*gcal._DEFAULT_EXCLUDE, "Kaguya — Hábitos"))
            hidden = hidden_gcal_calendars(calendar_prefs.get_calendar_prefs())
            hub += gcal_hub_items([e for e in events if e.get("calendar_id") not in hidden], start, days)
        except Exception:  # Google fora do ar ou sem credencial: o resto da agenda continua
            errors.append(_GCAL_SOURCE)

    return {
        "days": build_agenda(start, days, set(VALID_KINDS), tasks, hub),
        "errors": errors,
        "updated_at": now_sp().isoformat(timespec="minutes"),
    }


# ─── Hábitos ──────────────────────────────────────────────────────────────────

def week_cells(today: date, checkin_days: set[str], schedule_days: set[str]) -> list[str]:
    """Estado de cada dia da semana (domingo → sábado) de um hábito (função pura).

    Args:
        today: Hoje (America/Sao_Paulo).
        checkin_days: Datas `AAAA-MM-DD` com check-in na semana.
        schedule_days: Dias da semana em que o hábito está agendado (`MO`..`SU`); vazio = sem agenda
            (todos os dias contam — ninguém fica "fora da agenda").

    Returns:
        7 estados: `done` · `miss` (dia passado sem check-in) · `off` (fora da agenda) · `pending` (hoje, aberto) ·
        `future`. Dia fora da agenda sem check-in é `off`; com check-in continua `done`.
    """
    sunday = today - timedelta(days=(today.weekday() + 1) % 7)
    cells = []
    for i in range(7):
        d = sunday + timedelta(days=i)
        iso = d.isoformat()
        if iso in checkin_days:
            cells.append("done")
        elif schedule_days and _WEEKDAY_CODE[d.weekday()] not in schedule_days:
            cells.append("off")
        elif d > today:
            cells.append("future")
        elif d == today:
            cells.append("pending")
        else:
            cells.append("miss")
    return cells


@router.get("/habits")
def widget_habits(_: dict = Depends(require_widget)) -> dict:
    """Hábitos ativos com cor, consistência e a semana atual (domingo → sábado)."""
    habits = tools_habits.list_habits()
    today = today_sp()
    sunday = today - timedelta(days=(today.weekday() + 1) % 7)
    ids = [h["id"] for h in habits]
    checks: dict[int, set[str]] = {i: set() for i in ids}
    if ids:
        for r in run_select(
            "SELECT habit_id, date FROM habit_checkins WHERE habit_id = ANY(%(ids)s) AND date BETWEEN %(a)s AND %(b)s",
            {"ids": ids, "a": sunday, "b": sunday + timedelta(days=6)},
        ):
            d = r["date"]
            checks[r["habit_id"]].add(d.isoformat() if hasattr(d, "isoformat") else str(d))
    items = []
    for h in habits:
        sched = {(s.get("weekday") or "").upper() for s in (h.get("schedules") or [])}
        items.append({
            "id": h["id"],
            "name": h["name"],
            "icon": h.get("icon"),
            "color": h.get("color"),
            "consistency": h.get("consistency", 0),
            "recent_done": h.get("recent_done", 0),
            "recent_total": h.get("recent_total", 0),
            "done_today": bool(h.get("done_today")),
            "week": week_cells(today, checks[h["id"]], sched),
        })
    return {"items": items, "today_index": (today.weekday() + 1) % 7, "updated_at": now_sp().isoformat(timespec="minutes")}


@router.post("/habits/{habit_id}/checkin")
def widget_checkin(habit_id: int, _: dict = Depends(require_widget)) -> dict:
    """Marcar o hábito hoje (idempotente: marcar de novo só atualiza o dia)."""
    result: dict[str, Any] = tools_habits.check_in(habit_id, today_sp().isoformat(), None)
    if result.get("status") == "error":
        raise HTTPException(status_code=400, detail=result.get("message", "Não foi possível marcar."))
    return {"status": "ok"}


@router.delete("/habits/{habit_id}/checkin")
def widget_uncheck(habit_id: int, _: dict = Depends(require_widget)) -> dict:
    """Desmarcar o hábito hoje (Desfazer)."""
    result: dict[str, Any] = tools_habits.remove_check_in(habit_id, today_sp().isoformat())
    if result.get("status") == "error":
        raise HTTPException(status_code=400, detail=result.get("message", "Não foi possível desmarcar."))
    return {"status": "ok"}
