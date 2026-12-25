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
    POST /calendars/{id}              — cor / visibilidade de um calendário (as mesmas prefs do Calendário da Kaguya; POST porque o
                                        HttpURLConnection do Android não envia PATCH)
    GET  /habits                      — hábitos com a semana (domingo → sábado)
    POST /habits/{id}/checkin         — marcar hoje
    DELETE /habits/{id}/checkin       — desmarcar hoje (desfazer)
    GET  /nami                        — o "livre" com o mesmo rótulo do Início e quantas compras há pra conferir
    POST /bank-notifications          — uma notificação do banco lida pelo próprio app (substitui o MacroDroid)

Usage:
    app.include_router(widgets_router.router, prefix="/api/widgets", tags=["widgets"])
"""

import logging
import math
import re
import time
from collections import defaultdict, deque
from datetime import date, timedelta
from typing import Any, Optional

import psycopg2
from fastapi import APIRouter, BackgroundTasks, Depends, Header, HTTPException, Query, Request
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel, Field, ValidationError

from agents.db import run_select
from agents.kaguya import tools_habits, tools_tasks
from agents.kaguya.calendar_hub import aggregate
from agents.kaguya.tools_filters import list_tasks_by_builtin, list_tasks_by_filter, list_today_overdue
from agents.kaguya.tools_tags import list_tasks_by_tag
from agents.kaguya.tools_calendar import list_tasks_in_range
from agents.kaguya.tools_tasks import list_tasks, list_my_day
from agents.kaguya.tools_views import list_view_inbox, list_view_next7
from agents.kaguya.tz import now_sp, today_sp
from agents.nami.inbox_push import avisar_compra
from agents.nami.tools_inbox import receive_notification
from agents.nami.tools_plan import get_month_plan
from agents.nami.tools_ritual import numero_do_inicio, pra_conferir
from webapp.backend.deps import require_user
from webapp.backend.widget_auth import WidgetAuthError, issue_widget_token, read_widget_token

logger = logging.getLogger(__name__)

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


# ─── Cores dos calendários ────────────────────────────────────────────────────

_HEX_RE = re.compile(r"^#(?:[0-9a-fA-F]{3}|[0-9a-fA-F]{6})$")
_OKLCH_RE = re.compile(r"^oklch\(\s*([\d.]+)(%?)\s+([\d.]+)\s+([\d.]+)(?:deg)?\s*(?:/[^)]*)?\)$", re.I)


def color_hex(value: Optional[str]) -> Optional[str]:
    """Cor do calendário (`#RGB`, `#RRGGBB` ou `oklch(L C H)`) como `#RRGGBB`; vazio ou ilegível = None (função pura).

    A Kaguya guarda a cor escolhida pelo usuário em `calendar_prefs` (hex ou OKLCH) e o Google manda `#RRGGBB`.
    O Glance só entende cor RGB, então o servidor entrega tudo já convertido.
    """
    v = (value or "").strip()
    if _HEX_RE.match(v):
        return "#" + (v[1:] if len(v) == 7 else "".join(c * 2 for c in v[1:])).upper()
    m = _OKLCH_RE.match(v)
    if not m:
        return None
    # Converte OKLCH -> OKLab -> LMS -> linear sRGB -> sRGB gama-corrigido para o Glance do Android.
    lum = float(m.group(1)) / (100 if m.group(2) else 1)
    chroma, hue = float(m.group(3)), math.radians(float(m.group(4)))
    a, b = chroma * math.cos(hue), chroma * math.sin(hue)
    l_ = (lum + 0.3963377774 * a + 0.2158037573 * b) ** 3
    m_ = (lum - 0.1055613458 * a - 0.0638541728 * b) ** 3
    s_ = (lum - 0.0894841775 * a - 1.2914855480 * b) ** 3
    lin = (
        4.0767416621 * l_ - 3.3077115913 * m_ + 0.2309699292 * s_,
        -1.2684380046 * l_ + 2.6097574011 * m_ - 0.3413193965 * s_,
        -0.0041960863 * l_ - 0.7034186147 * m_ + 1.7076147010 * s_,
    )

    def gamma(x: float) -> int:
        """Converte um canal de cor linear (0–1) para sRGB (0–255)."""
        x = min(1.0, max(0.0, x))
        return round((12.92 * x if x <= 0.0031308 else 1.055 * x ** (1 / 2.4) - 0.055) * 255)

    return "#%02X%02X%02X" % tuple(gamma(c) for c in lin)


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


def build_agenda_sources(sources: list[dict]) -> list[dict]:
    """Fontes da agenda como o Calendário da Kaguya as lista (função pura).

    Entrada: `calendar_sources_route` (fontes do hub + um item `gcal:<id>` por calendário do Google, já com cor e
    visibilidade das prefs). Saída: `{id, name, group, color, on}` — `tasks` no lugar de `kaguya`, `on` = visível no
    Calendário da Kaguya, `group` = "Makima" ou "Google".
    """
    out = []
    for s_ in sources:
        sid = s_.get("id") or ""
        out.append({
            "id": _TASKS_SOURCE if sid == "kaguya" else sid,
            "name": "Tarefas e compromissos" if sid == "kaguya" else (s_.get("name") or sid),
            "group": "Google" if sid.startswith("gcal:") and s_.get("account") == "Google" else "Makima",
            "color": color_hex(s_.get("color")),
            "on": bool(s_.get("visible", True)),
        })
    return out


@router.get("/sources")
def widget_sources(_: dict = Depends(require_widget)) -> dict:
    """Visões, listas, filtros salvos e tags do widget de tarefas, e as fontes da agenda (para a tela de configuração)."""
    from agents.kaguya.calendar_hub import list_sources
    from agents.kaguya.tools_filters import list_builtin_filters
    from agents.kaguya.tools_projects import get_sidebar
    from agents.kaguya.tools_tags import list_tags

    out = build_sources(get_sidebar(), list_tags(), list_builtin_filters())
    try:
        from webapp.backend.routers.tasks import calendar_sources_route

        sources = calendar_sources_route({})  # a mesma lista da barra lateral do Calendário da Kaguya (com os calendários do Google)
    except Exception:
        sources = list_sources(with_prefs=True)  # sem Google: só as fontes do hub
    out["agenda"] = build_agenda_sources(sources)
    return out


class CalendarPrefBody(BaseModel):
    """Cor e/ou visibilidade de um calendário — as MESMAS prefs do Calendário da Kaguya (mudar aqui muda lá)."""

    color: Optional[str] = None
    visible: Optional[bool] = None


@router.post("/calendars/{calendar_id:path}")
def widget_set_calendar_pref(calendar_id: str, body: CalendarPrefBody, _: dict = Depends(require_widget)) -> dict:
    """Escolher a cor (`#RRGGBB`) ou ocultar/mostrar um calendário. `tasks` é a fonte de tarefas da Kaguya."""
    from agents.kaguya.calendar_prefs import set_calendar_pref

    if body.color is not None and not _HEX_RE.match(body.color):
        raise HTTPException(status_code=400, detail="Cor inválida (use #RRGGBB).")
    key = "kaguya" if calendar_id == _TASKS_SOURCE else calendar_id
    result = set_calendar_pref(key, visible=body.visible, color=color_hex(body.color) if body.color else None)
    if isinstance(result, dict) and result.get("status") == "error":
        raise HTTPException(status_code=400, detail=result.get("message", "Não foi possível salvar."))
    return {"status": "ok"}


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


def gcal_hub_items(events: list[dict], start: date, days: int, colors: Optional[dict[str, str]] = None) -> list[dict]:
    """Eventos do Google Calendar (`gcal.list_events`) no formato dos itens do hub (função pura).

    O Google NÃO é uma fonte do Calendar Hub: a tela de Calendário do webapp busca os eventos por `/calendar/events`. Sem
    isto a agenda do widget mostraria tarefas, aniversários e cinema, mas nenhuma reunião.

    Evento de dia inteiro usa `start`/`end` em `AAAA-MM-DD` com `end` EXCLUSIVO (uma viagem de 3 dias aparece nos 3 dias);
    evento com hora cai no dia de `start` (já em UTC-3, ver `gcal._to_brt`). Cada item leva o calendário de origem
    (`cal = gcal:<id>`), a cor dele (`colors[calendar_id]`), o horário de fim e o local — o que o widget do Google mostra.
    """
    # Expande eventos de dia inteiro (end exclusivo no padrão iCal) em um item por dia dentro da janela.
    window = {(start + timedelta(days=i)).isoformat() for i in range(days)}
    out: list[dict] = []
    for ev in events:
        st, en = ev.get("start") or "", ev.get("end") or ""
        cid = ev.get("calendar_id") or ""
        base = {"cal": f"gcal:{cid}" if cid else "gcal", "title": ev.get("summary") or "", "loc": ev.get("location") or None, "color": (colors or {}).get(cid)}
        if len(st) == 10:  # dia inteiro
            d = date.fromisoformat(st)
            last = date.fromisoformat(en) if len(en) == 10 else d + timedelta(days=1)
            while d < max(last, date.fromisoformat(st) + timedelta(days=1)):
                if d.isoformat() in window:
                    out.append({**base, "date": d.isoformat(), "all_day": True})
                d += timedelta(days=1)
        elif st[:10] in window:
            out.append({**base, "date": st[:10], "start": st, "end": en or None, "all_day": False})
    return out


def build_agenda(start: date, days: int, kinds: set[str], tasks: list[dict], hub_items: list[dict], colors: Optional[dict[str, str]] = None) -> list[dict]:
    """Montar a agenda por dia (função pura, testável sem banco).

    Args:
        start: Primeiro dia.
        days: Quantos dias (1–180).
        kinds: Tipos pedidos (`VALID_KINDS`).
        tasks: Tarefas datadas na janela (`list_tasks_in_range`).
        hub_items: Itens do Calendar Hub e do Google (`aggregate(...)["items"]` + `gcal_hub_items`).
        colors: Cor `#RRGGBB` por fonte (`kaguya`, `nami`, `gcal:<id>`…); o item pode trazer a própria (`color`).

    Returns:
        `[{"date", "items": [{"kind","title","time","end","loc","color","source","id"}]}]` só dos dias com itens (e hoje),
        em ordem de hora (dia inteiro primeiro). `source` é o id da fonte (`gcal:<id>`, `nami`…).
    """
    by_day: dict[str, list[dict]] = {(start + timedelta(days=i)).isoformat(): [] for i in range(days)}
    palette = colors or {}
    for t in tasks:
        day = t.get("due_date")
        # Compromisso da Kaguya (type="event") é "evento", não "tarefa": quem filtra só eventos também o vê.
        kind = "event" if t.get("type") == "event" else "task"
        if kind in kinds and day in by_day and not t.get("completed_at"):
            by_day[day].append({"kind": kind, "title": t.get("title") or "", "time": t.get("due_time"), "end": None, "loc": None, "color": palette.get("kaguya"), "source": "kaguya", "id": t.get("id")})
    for it in hub_items:
        cal = it.get("cal") or ""
        head = cal.split(":")[0]
        if head in _SKIP_SOURCES or it.get("date") not in by_day:
            continue
        kind = _KIND_BY_SOURCE.get(head, "event")
        if kind in kinds:
            timed = not it.get("all_day")
            by_day[it["date"]].append({
                "kind": kind, "title": it.get("title") or "", "time": _hm(it.get("start")) if timed else None,
                "end": _hm(it.get("end")) if timed else None, "loc": it.get("loc"),
                "color": it.get("color") or palette.get(cal) or palette.get(head), "source": cal, "id": None,
            })
    out = []
    today_iso = start.isoformat()
    for day, items in by_day.items():
        items.sort(key=lambda i: (i["time"] is not None, i["time"] or ""))
        # Só os dias com algo (e hoje): numa agenda de meses, centenas de dias vazios só pesariam na resposta.
        if items or day == today_iso:
            out.append({"date": day, "items": items})
    return out


MAX_OVERDUE = 50


def overdue_items(rows: list[dict], today: str) -> list[dict]:
    """Tarefas abertas com vencimento ANTES de hoje, as mais antigas primeiro (função pura).

    É o que a Kaguya mostra em "Hoje" como atrasadas. O calendário de grade só mostra de hoje em diante, mas quem usa a agenda
    no lugar do Google Calendar quer ver o que ficou para trás. Compromisso (`type=event`) nunca atrasa, e concluída não conta.
    """
    out = [
        {"id": t["id"], "title": t.get("title") or "", "due": t.get("due_date"), "time": t.get("due_time"), "priority": t.get("priority") or 0}
        for t in rows
        if t.get("id") is not None and t.get("type") != "event" and not t.get("completed_at") and (t.get("due_date") or "9999") < today
    ]
    out.sort(key=lambda i: (i["due"] or "", i["time"] or "", i["id"]))
    return out[:MAX_OVERDUE]


def hidden_calendars(prefs: list[dict]) -> set[str]:
    """Ids ocultos no Calendário da Kaguya (`gcal:<id>`, `nami`…). Função pura."""
    return {str(p.get("calendar_id")) for p in prefs if p.get("visible") is False}


def wants_gcal(cid: str, wanted: Optional[set[str]], hidden: set[str]) -> bool:
    """Este calendário do Google entra? Sem escolha (None) ou com `gcal` = os visíveis no Calendário da Kaguya;
    com `gcal:<id>` explícitos = só esses, mesmo que lá estejam ocultos (a escolha do widget vale). Função pura."""
    key = f"gcal:{cid}"
    if wanted is None or "gcal" in wanted:
        return key not in hidden
    return key in wanted


@router.get("/agenda")
def widget_agenda(
    days: int = Query(30, ge=1, le=MAX_AGENDA_DAYS),
    sources: Optional[str] = Query(None, description="tasks, ids do hub (nami,komi,…) e gcal:<id> de cada calendário do Google. Vazio = o que o Calendário da Kaguya mostra."),
    kinds: Optional[str] = Query(None, description="obsoleto (APK antigo): ignorado — vale `sources`"),
    overdue: bool = Query(True, description="inclui as tarefas atrasadas (abertas, vencidas antes de hoje), como a Kaguya mostra em Hoje"),
    _: dict = Depends(require_widget),
) -> dict:
    """Agenda dos próximos `days` dias (a partir de hoje): tudo que o Calendário da Kaguya mostra, salvo o que foi desmarcado."""
    wanted = {x.strip() for x in sources.split(",") if x.strip()} if sources else None
    start = today_sp()
    end = start + timedelta(days=days - 1)
    errors: list[str] = []

    # 1. Carrega preferências de visibilidade e cores salvas no Calendário da Kaguya.
    try:
        from agents.kaguya.calendar_prefs import get_calendar_prefs
        from agents.kaguya.calendar_hub import list_sources

        prefs = get_calendar_prefs()
        hub_colors = {s_["id"]: color_hex(s_.get("color")) for s_ in list_sources(with_prefs=True)}
    except Exception:
        prefs, hub_colors = [], {}
    hidden = hidden_calendars(prefs)
    colors: dict[str, str] = {k: v for k, v in hub_colors.items() if v}

    # 2. Coleta tarefas na janela e atrasadas, isolando falhas para não derrubar as outras fontes.
    tasks: list[dict] = []
    if (wanted is None and "kaguya" not in hidden) or (wanted is not None and _TASKS_SOURCE in wanted):
        try:
            tasks = list_tasks_in_range(start.isoformat(), end.isoformat(), None, None)
        except Exception:
            errors.append(_TASKS_SOURCE)

    late: list[dict] = []
    if overdue and (wanted is None and "kaguya" not in hidden or wanted is not None and _TASKS_SOURCE in wanted):
        try:
            late = overdue_items(list(tools_tasks.list_tasks_today(None).get("overdue") or []), start.isoformat())
        except Exception:
            errors.append("overdue")

    # 3. Agrega fontes do Calendar Hub (Nami, Komi, Akane, etc.) respeitando o filtro `sources`.
    hub_ids = None if wanted is None else sorted(x for x in wanted if x != _TASKS_SOURCE and not x.startswith("gcal"))
    hub: list[dict] = []
    if hub_ids is None or hub_ids:
        try:
            res = aggregate(start.isoformat(), end.isoformat(), sources=hub_ids)  # None = só as visíveis nas prefs
            hub, errors = list(res.get("items") or []), errors + list(res.get("errors") or [])
        except Exception:
            errors.append("hub")

    # 4. Acrescenta eventos do Google Calendar (fora do Hub) aplicando cor das prefs ou nativa do Google.
    if wanted is None or any(x == _GCAL_SOURCE or x.startswith("gcal:") for x in wanted):
        try:
            from agents.kaguya import gcal

            # Sem os alertas de hábito ("Kaguya — Hábitos"): quem avisa é o app, e na agenda só poluiriam (mesma regra do Meu Dia).
            events = [e for e in gcal.list_events(start.isoformat(), end.isoformat(), exclude=(*gcal._DEFAULT_EXCLUDE, "Kaguya — Hábitos")) if wants_gcal(e.get("calendar_id") or "", wanted, hidden)]
            pref_color = {str(p["calendar_id"]).removeprefix("gcal:"): color_hex(p.get("color")) for p in prefs if p.get("color")}
            native = {}
            try:
                native = {c["id"]: color_hex(c.get("bg_color")) for c in gcal.list_calendars()}
            except Exception:
                pass
            gcolors = {cid: pref_color.get(cid) or native.get(cid) or "#4285F4" for cid in {e.get("calendar_id") or "" for e in events}}
            hub += gcal_hub_items(events, start, days, gcolors)
        except Exception:  # Google fora do ar ou sem credencial: o resto da agenda continua
            errors.append(_GCAL_SOURCE)

    return {
        "days": build_agenda(start, days, set(VALID_KINDS), tasks, hub, colors),
        "overdue": late,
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
    # Calcula o domingo da semana atual (weekday(): seg=0..dom=6 → deslocamento (weekday+1)%7).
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


# ─── Nami: livre da semana e leitor do banco (spec 092) ───────────────────────

# Mesmos limites da rota de hooks do banco: o celular manda uma notificação por vez.
_MAX_BYTES_DO_LEITOR = 32 * 1024
_LEITURAS_POR_MINUTO = 30
_acessos_do_leitor: dict[str, deque[float]] = defaultdict(deque)     # por aparelho


@router.get("/nami")
def widget_nami(discreet: bool = Query(default=False), _: dict = Depends(require_widget)) -> dict:
    """Ler o número grande do Início (com centavos) e quantas compras esperam na caixa.

    Args:
        discreet: No modo discreto o valor e o rótulo nem saem do servidor: não há o que ficar guardado no celular.
    """
    plano = get_month_plan()
    if plano.get("status") != "ok":
        raise HTTPException(status_code=503, detail="Tente de novo em instantes.")
    valor, rotulo = (None, None) if discreet else numero_do_inicio(plano)
    return {"value": valor, "label": rotulo, "inbox": pra_conferir(plano), "updated_at": now_sp().isoformat(timespec="minutes")}


class BankNotification(BaseModel):
    """Uma notificação lida pelo app.

    Attributes:
        id: Número próprio dado pelo celular; reenviar com o mesmo número não duplica.
        app: Pacote do banco.
        titulo: Título da notificação.
        texto: Corpo da notificação.
        quando: Hora da notificação, em milissegundos. Relógio errado não recusa a compra: vale a hora da chegada.
    """

    id: str = Field(pattern=r"^[a-f0-9]{16,64}$")
    app: str = Field(max_length=100)
    titulo: str = Field(default="", max_length=500)
    texto: str = Field(default="", max_length=4000)
    quando: int


def _cabe_no_minuto(aparelho: str) -> bool:
    """Contar a leitura na janela de 1 minuto deste aparelho e dizer se ainda cabe"""
    agora, fila = time.monotonic(), _acessos_do_leitor[aparelho]
    while fila and agora - fila[0] > 60:
        fila.popleft()
    if len(fila) >= _LEITURAS_POR_MINUTO:
        return False
    fila.append(agora)
    return True


@router.post("/bank-notifications", status_code=202)
async def bank_notification(request: Request, depois: BackgroundTasks, quem: dict = Depends(require_widget)) -> dict:
    """Receber UMA notificação do banco lida pelo app; a resposta é sempre igual e nada do texto vai para o log.

    Raises:
        HTTPException: 429 acima do limite por minuto, 413 corpo grande, 422 corpo inválido e 503 se o banco de dados não
            responder. Em todos o celular guarda a compra; em 429 e 503 ele tenta de novo sozinho.
    """
    if not _cabe_no_minuto(quem["did"]):
        raise HTTPException(status_code=429, detail="Muitas chamadas; tente em um minuto.")
    corpo = bytearray()
    async for pedaco in request.stream():       # para de ler assim que passa do limite
        corpo += pedaco
        if len(corpo) > _MAX_BYTES_DO_LEITOR:
            raise HTTPException(status_code=413, detail="Corpo grande demais.")
    try:
        body = BankNotification.model_validate_json(bytes(corpo))
    except ValidationError:
        raise HTTPException(status_code=422, detail="Dados inválidos.") from None     # sem ecoar o texto recebido
    try:
        nova = await run_in_threadpool(receive_notification, body.app, body.titulo, body.texto, body.quando, canal="app", evento=body.id)
    except psycopg2.Error as exc:
        logger.warning("leitor do app: a Nami não conseguiu gravar (%s)", type(exc).__name__)
        raise HTTPException(status_code=503, detail="Tente de novo em instantes.") from None
    if nova["id"]:
        depois.add_task(avisar_compra, nova["id"])
    return {"status": "accepted"}
