"""Lista fechada do que o app guarda para usar sem internet (spec 102).

O servidor diz, por agente, quais endereços de leitura existem e em que versão cada um está. O app compara com o que
já tem e pede só o que mudou. Nada aqui lê conteúdo: a versão sai de uma marca que o Postgres já põe em toda linha.

Como a versão é calculada: o Postgres guarda em cada linha o número da última gravação que mexeu nela (`xmin`). Somar
esses números e contar as linhas dá uma impressão digital da tabela, que muda ao criar, corrigir ou apagar qualquer
item. É barato e não depende de cada tabela ter (e manter) uma coluna de data.

Dois formatos:
    Group: telas montadas com várias tabelas (Hoje, listas, estatísticas). Mudou uma das tabelas, a tela é baixada de novo.
    Items: um endereço por item (nota, filme, dia do diário). Só o item que mudou é baixado.

Usage:
    from webapp.backend.offline_catalog import manifest, allowed
    manifest()["agents"]["kaguya"]["entries"]   # {"/api/tasks/sidebar": "3f9c…", …}
    allowed("/api/tasks/sidebar")               # True: este endereço faz parte da lista
"""

import hashlib
import logging
import re
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date, timedelta
from urllib.parse import parse_qsl, quote, urlencode, urlsplit

from agents.db import run_select
from agents.kaguya.tz import now_sp, today_sp

log = logging.getLogger("webapp.offline")

# Até onde o app guarda o passado (o que é mais antigo pede internet, e a tela diz isso).
TASK_MONTHS, MONEY_MONTHS, NOTICE_DAYS = 12, 24, 90
SPACES = ("", "personal", "work")


@dataclass(frozen=True)
class Group:
    """Telas que mudam juntas

    Attributes:
        tables: Tabelas de onde as telas saem. Qualquer mudança nelas troca a versão de todas.
        paths: Função que recebe o dia de hoje e devolve os endereços.
    """

    tables: str
    paths: Callable[[date], list[str]]


@dataclass(frozen=True)
class Items:
    """Um ou mais endereços por item

    Attributes:
        paths: Endereços com `{id}`.
        table: Tabela do item.
        where: Quais itens entram (o item é `t`).
        children: Tabelas filhas, como `tabela.coluna_que_aponta_para_o_item`, que também trocam a versão.
        id: Coluna que vai no endereço.
        params: Parâmetros do `where`, a partir do dia de hoje.
    """

    paths: tuple[str, ...]
    table: str
    where: str = "TRUE"
    children: str = ""
    id: str = "t.id"
    params: Callable[[date], dict] = field(default=lambda today: {})


def _months(today: date, back: int, ahead: int) -> list[str]:
    """Meses `AAAA-MM` em volta de hoje

    Example:
        >>> _months(date(2026, 1, 15), 1, 1)
        ['2025-12', '2026-01', '2026-02']
    """
    base = today.year * 12 + today.month - 1
    return [f"{m // 12}-{m % 12 + 1:02d}" for m in range(base - back, base + ahead + 1)]


def _years(today: date, back: int = 1) -> list[int]:
    """Este ano e os anteriores"""
    return [today.year - i for i in range(back + 1)]


def _ids(sql: str, params: dict | None = None) -> list:
    """Primeira coluna de uma consulta curta (coluna chamada `id`)"""
    return [r["id"] for r in run_select(sql, params or {})]


def _ago(today: date, days: int) -> str:
    """Dia de tantos dias atrás, em texto"""
    return (today - timedelta(days=days)).isoformat()


# ── Hoje e Kaguya ────────────────────────────────────────────────────────────

def _hub(today: date) -> list[str]:
    return ["/api/hub/today", "/api/hub/today?light=1", "/api/hub/summary", "/api/hub/pins", "/api/hub/widget/filters",
            "/api/hub/widget/habits", "/api/hub/notebooks", "/api/inbox", "/api/chat/status", "/api/chat/history?limit=60"]


def _task_lists(today: date) -> list[str]:
    b = "/api/tasks"
    out = [f"{b}/sidebar", f"{b}/projects/archived", f"{b}/projects/deleted", f"{b}/projects/due-review", f"{b}/tags", f"{b}/tags/counts",
           f"{b}/filters", f"{b}/contexts", f"{b}/inbox/queue", f"{b}/reviews/current", f"{b}/reviews/last", f"{b}/reviews/history",
           f"{b}/reviews/waiting-ordered", f"{b}/kanban-views", f"{b}/my-day", f"{b}/my-day/prefs", f"{b}/schedule", f"{b}/schedule/overrides",
           f"{b}/trash", f"{b}/focus/activities"]
    for space in SPACES:
        s = f"space={space}" if space else ""
        q, more = (f"?{s}", f"&{s}") if s else ("", "")
        out += [f"{b}/views/{k}{q}" for k in ("all", "today", "tomorrow", "next7", "inbox", "counts")]
        out += [f"{b}/today{q}", f"{b}/eisenhower{q}", f"{b}/templates{q}", f"{b}/trash/detailed{q}", f"{b}/filters/today-overdue{q}"]
        out += [f"{b}/filters/builtin/{k}/tasks{q}" for k in ("next-actions", "waiting", "someday", "quick", "medium", "energy")]
        # Uma janela larga: o app recorta dela o dia, a semana ou o mês pedido.
        out += [f"{b}/calendar?start={_ago(today, 60)}&end={_ago(today, -120)}{more}", f"{b}/completed?limit=300{more}",
                f"{b}/stats?year={today.year}{more}"]
        out += [f"{b}/filters/{i}/tasks{q}" for i in _ids("SELECT id FROM task_filters")]
    out.append(f"{b}/calendar/aggregate?start={_ago(today, 60)}&end={_ago(today, -120)}")
    projects = _ids("SELECT id FROM task_projects WHERE deleted_at IS NULL AND archived_at IS NULL")
    views = _ids("SELECT id FROM kanban_views")
    for p in projects:
        out += [f"{b}?project_id={p}&include_completed={c}&include_deferred=false" for c in ("true", "false")]
        out += [f"{b}/projects/{p}/columns", *(f"{b}/kanban-views/{v}/board?project_id={p}" for v in views)]
    groups = _ids("SELECT id FROM task_project_groups")
    return out + [f"{b}/groups/{g}/board" for g in groups] + [f"/api/hub/project/{g}" for g in groups]


def _habits(today: date) -> list[str]:
    b = "/api/tasks/habits"
    ids = _ids("SELECT id FROM habits WHERE archived_at IS NULL")
    return [b, f"{b}/archived", *(f"{b}/{i}" for i in ids), *(f"{b}/{i}/history?year={y}" for i in ids for y in _years(today))]


def _plans(today: date) -> list[str]:
    b = "/api/tasks"
    # O texto dos valores (/goals/value-areas) fica de fora de propósito: ele não é copiado para o aparelho.
    out = [f"{b}/{k}?include_completed={c}" for k in ("experiments", "goals") for c in ("true", "false")]
    out += [f"{b}/goals?include_completed=true&include_drafts=true"]
    out += [f"{b}/experiments/due-today", f"{b}/experiments/to-review", f"{b}/goals/areas"]
    out += [f"{b}/experiments/{i}" for i in _ids("SELECT id FROM tiny_experiments")]
    return out + [f"{b}/goals/{i}" for i in _ids("SELECT id FROM goals WHERE deleted_at IS NULL")]


def _focus(today: date) -> list[str]:
    b, end = "/api/tasks/focus", today.isoformat()
    # Os quatro períodos da tela: 7 dias, 30 dias, este ano e tudo.
    starts = (_ago(today, 6), _ago(today, 29), f"{today.year}-01-01", "2000-01-01")
    return [f"{b}/prefs", f"{b}/active", f"{b}/today", f"{b}/week", f"{b}/achievements", f"{b}/timed", f"{b}/heatmap?year={today.year}",
            *(f"{b}/stats?start={s}&end={end}" for s in starts)]


_TASKS = ("tasks task_projects task_project_groups task_columns task_tags task_tag_links task_filters task_contexts task_dependencies "
          "task_recurrences task_templates task_weekly_reviews kanban_views myday_prefs kaguya_schedule_prefs kaguya_schedule_overrides")


# ── Violet, Maomao e Nami ────────────────────────────────────────────────────

def _diary(today: date) -> list[str]:
    b = "/api/journal"
    # A tela do dia de hoje existe mesmo antes da primeira linha.
    out = [f"{b}/page?date={today}", f"{b}/entries", f"{b}/mentions?kind=person", f"{b}/mentions?kind=tag", f"{b}/refs", f"{b}/refs/providers",
           f"{b}/dreams", f"{b}/years", f"{b}/emotions", f"{b}/unsaid/all?limit=200", f"{b}/letters/all?limit=200",
           f"{b}/values/domains", f"{b}/values/current", f"{b}/values/history", f"{b}/values/checkins?weeks=8", f"{b}/counsel?date={today}",
           f"{b}/counsel/history?limit=14", f"{b}/weekly-review", f"{b}/weekly-review/history?limit=26",
           f"{b}/tutor/progress?language=en", f"{b}/tutor/analyses?language=en&limit=20", f"{b}/tutor/concepts"]
    out += [f"{b}/collection/{k}" for k in _ids("SELECT DISTINCT kind AS id FROM journal_bullets WHERE kind <> 'bullet' UNION SELECT 'dream'")]
    out += [f"{b}/emotion-patterns?since={_ago(today, d - 1)}&until={today}" for d in (30, 90, 365)]
    out += [f"{b}/emotion-analysis?since={_ago(today, d - 1)}&until={today}" for d in (30, 90, 365)]
    out += [f"{b}/refs?agent={a}" for a in _ids("SELECT DISTINCT agent AS id FROM journal_refs")]
    weeks = run_select("SELECT week_start::text AS id FROM journal_weekly_reviews", {})
    return out + [f"{b}/weekly-review?week={r['id']}" for r in weeks]


def _food(today: date) -> list[str]:
    b = "/api/maomao"
    first = _ids("SELECT MIN(day) AS id FROM (SELECT day FROM maomao_meals UNION ALL SELECT day FROM maomao_daily_state) d")[0] or today
    # Janelas de quatro semanas, do primeiro registro até a semana que vem (a rota aceita no máximo 30 dias): o app junta as que precisar.
    monday = first - timedelta(days=first.weekday())
    weeks = [monday + timedelta(days=n) for n in range(0, (today - monday).days + 8, 28)]
    return [f"{b}/day?date={today}", *(f"{b}/week?start={w}&days=28" for w in weeks), f"{b}/symptoms?days=90", f"{b}/bottles", f"{b}/supplements",
            f"{b}/recipes", f"{b}/freezer", f"{b}/experiments", *(f"{b}/stats?days={d}" for d in (14, 30, 60)),
            f"{b}/report?days=30&format=markdown", *(f"{b}/recipes?gut_state={g}" for g in ("sensivel", "crise"))]


def _money(today: date) -> list[str]:
    b, month = "/api/finances", today.strftime("%Y-%m")
    out = [f"{b}/{p}" for p in (
        "setup", "guide", "rules", "tips", "review", f"plan?month={month}", "plan", "inbox?limit=6", "inbox?limit=3", "categories",
        "categories/top?limit=6", "accounts", "accounts/overview", "cards", "subscriptions?status=ativa", "recurring-status", "personal-loans",
        "loans?status=ativo", "loans/priority", "debts", "debts/plan", "debts/pay-first", "installments?status=ativo",
        "shopping-lists?status=ativa", "shopping-lists/frequent?limit=8", "goals", "goals?arquivadas=true", "entradas?limit=1", "boletos?limit=3")]
    out += [f"{b}/stats?year={y}" for y in _years(today)]
    out += [f"{b}/budgets?month={m}" for m in _months(today, 6, 1)]
    out += [f"{b}/commitments/{m}" for m in _months(today, 0, 6)]
    for c in _ids("SELECT id FROM credit_cards"):
        out += [f"{b}/cards/{c}/invoices?months=3", f"{b}/cards/{c}/installments"]
    out += [f"{b}/installments/{i}" for i in _ids("SELECT id FROM installment_groups WHERE deleted = FALSE")]
    out += [f"{b}/shopping-lists/{i}" for i in _ids("SELECT id FROM shopping_lists WHERE status = 'ativa'")]
    out += [f"{b}/goals/{i}" for i in _ids("SELECT id FROM nami_goals")]
    return out + [f"{b}/transactions?start_date={_months(today, MONEY_MONTHS, 0)[0]}-01&end_date={_ago(today, -366)}&limit=5000"]


_MONEY = ("accounts credit_cards transactions subscriptions budgets installment_groups loans personal_loans shopping_lists shopping_list_items "
          "nami_inbox nami_boletos nami_goals nami_goal_entries nami_debt_plan nami_debt_plan_months nami_settings nami_tips nami_instructions "
          "nami_merchant_rules nami_comprovantes card_invoice_plans")


# ── Kurisu ───────────────────────────────────────────────────────────────────

def _notebook(today: date) -> list[str]:
    b = "/api/kurisu"
    out = [f"{b}/today", f"{b}/trash", f"{b}/templates", f"{b}/undo?limit=20", f"{b}/notes?limit=500", f"{b}/sync"]
    folders = _ids("SELECT DISTINCT folder AS id FROM kurisu_notes WHERE deleted_at IS NULL AND folder <> ''")
    tags = _ids("SELECT DISTINCT tag AS id FROM kurisu_note_tags")
    for space in SPACES:
        s = f"space={space}" if space else ""
        q, more = (f"?{s}", f"&{s}") if s else ("", "")
        out += [f"{b}/home{q}", f"{b}/tree{q}", f"{b}/tree?include_files=true{more}", f"{b}/stats?year={today.year}{more}"]
        out += [f"{b}/notes?{f}limit=300{more}" for f in ("", "root=true&", "untagged=true&", "pinned=true&")]
        out += [f"{b}/notes?folder={quote(f, safe='')}&limit=300{more}" for f in folders]
        out += [f"{b}/notes?tag={quote(t, safe='')}&limit=300{more}" for t in tags]
    return out


# ── Obras, pessoas, viagens e avisos ─────────────────────────────────────────

def _simple(*paths: str) -> Callable[[date], list[str]]:
    """Endereços fixos; `{year}` vira este ano e o anterior"""
    return lambda today: [p.replace("{year}", str(y)) for p in paths for y in (_years(today) if "{year}" in p else [0])]


def _people(today: date) -> list[str]:
    b = "/api/people"
    return [f"{b}/", f"{b}/overview", f"{b}/duplicates", f"{b}/categories", f"{b}/categories?include_archived=true", f"{b}/relation-kinds",
            f"{b}/groups", *(f"{b}/stats?year={y}" for y in _years(today))]


def _trips(today: date) -> list[str]:
    b = "/api/travel"
    out = [f"{b}/trips", f"{b}/trips?limit=200", *(f"{b}/stats?year={y}" for y in _years(today))]
    # Só dossiês que já existem: abrir um endereço novo criaria um.
    for r in run_select("SELECT state_uf, city FROM mobility_dossiers", {}):
        at = f"{quote(r['state_uf'], safe='')}/{quote(r['city'], safe='')}"
        out += [f"{b}/dossiers/{at}", f"{b}/dossiers/{at}/strategy", f"{b}/apps?{urlencode({'uf': r['state_uf'], 'city': r['city']})}"]
    return out


def _notices(today: date) -> list[str]:
    b = "/api/notifications"
    out = [f"{b}/unread-count", f"{b}/prefs", f"{b}/newsletters", f"{b}?view=notifications&limit=40&state=decision"]
    for q in ("view=notifications&limit=40&group=subject", "view=newsletters&limit=40", "view=archived&limit=40"):
        out += [f"{b}?{q}", *(f"{b}?{q}&read={r}" for r in ("true", "false"))]
    return out


CATALOG: dict[str, tuple[Group | Items, ...]] = {
    "makima": (Group(f"{_TASKS} habits habit_checkins events transactions subscriptions people hub_pins inbox_items quick_captures books anime series "
                     "games trips journal_bullets app_chat_messages", _hub),),
    "kaguya": (
        Group(_TASKS + " events", _task_lists),
        Group("habits habit_checkins habit_schedules", _habits),
        Group("tiny_experiments tiny_experiment_logs tiny_experiment_links goals goal_milestones goal_external_links "
              "goal_logs goal_weeks goal_reviews", _plans),
        Group("focus_sessions focus_prefs", _focus),
        Items(("/api/tasks/{id}", "/api/tasks/{id}/activity?limit=100", "/api/tasks/{id}/dependencies"), "tasks",
              "t.deleted_at IS NULL AND (t.completed_at IS NULL OR t.completed_at > %(since)s)",
              "task_activity.task_id task_tag_links.task_id tasks.parent_id",
              params=lambda today: {"since": today - timedelta(days=TASK_MONTHS * 31)}),
    ),
    "violet": (
        Group("journal_pages journal_bullets journal_mentions journal_refs journal_emotions journal_emotion_logs journal_emotion_analyses "
              "journal_unsaid journal_letters journal_counsel journal_weekly_reviews journal_tutor_analyses journal_tutor_skills "
              "journal_values_assessments journal_values_checkins journal_values_commitments journal_values_areas", _diary),
        Items(("/api/journal/page?date={id}",), "journal_pages", children="journal_bullets.page_id", id="t.date::text"),
        Items(("/api/journal/emotion-logs?page_id={id}",), "journal_pages", "EXISTS (SELECT 1 FROM journal_bullets b WHERE b.page_id = t.id) "
              "OR EXISTS (SELECT 1 FROM journal_emotion_logs b WHERE b.page_id = t.id)", "journal_emotion_logs.page_id"),
        Items(("/api/journal/unsaid?page_id={id}",), "journal_pages", "EXISTS (SELECT 1 FROM journal_bullets b WHERE b.page_id = t.id) "
              "OR EXISTS (SELECT 1 FROM journal_unsaid b WHERE b.page_id = t.id)", "journal_unsaid.page_id"),
        Items(("/api/journal/letters?page_id={id}",), "journal_pages", "EXISTS (SELECT 1 FROM journal_bullets b WHERE b.page_id = t.id) "
              "OR EXISTS (SELECT 1 FROM journal_letters b WHERE b.page_id = t.id)", "journal_letters.page_id"),
        Items(("/api/journal/letters/{id}",), "journal_letters", "t.deleted_at IS NULL"),
        Items(("/api/journal/unsaid/{id}",), "journal_unsaid"),
        Items(("/api/journal/emotion-logs/{id}",), "journal_emotion_logs"),
    ),
    "maomao": (
        Group("maomao_meals maomao_daily_state maomao_symptoms maomao_hydration_logs maomao_bottles maomao_supplements maomao_supplement_logs "
              "maomao_supplement_reminders maomao_recipes maomao_freezer_stock maomao_weight_logs tiny_experiments tiny_experiment_logs", _food),
        Items(("/api/maomao/day?date={id}",), "(SELECT DISTINCT day FROM (SELECT day FROM maomao_meals UNION ALL SELECT day FROM maomao_daily_state "
              "UNION ALL SELECT day FROM maomao_symptoms) d)", children="maomao_meals.day maomao_daily_state.day maomao_symptoms.day "
              "maomao_hydration_logs.day maomao_supplement_logs.day", id="t.day::text"),
    ),
    "nami": (Group(_MONEY, _money),),
    "kurisu": (
        Group("kurisu_notes kurisu_note_tags kurisu_folders kurisu_folder_prefs kurisu_tag_prefs kurisu_word_log kurisu_undo", _notebook),
        Items(("/api/kurisu/notes/{id}",), "kurisu_notes", "t.deleted_at IS NULL", "kurisu_note_tags.note_id kurisu_note_entities.note_id"),
    ),
    "frieren": (
        Group("books reading_logs shelves book_shelves book_favorites", _simple(
            "/api/books", "/api/books/home", "/api/books/favorites", "/api/books/shelves", "/api/books/activity?limit=1000",
            "/api/books/activity?limit=30", "/api/books/heatmap?year={year}", "/api/books/stats?year={year}")),
        Items(("/api/books/{id}", "/api/books/{id}/history", "/api/books/{id}/bullets"), "books", "t.deleted = FALSE",
              "reading_logs.book_id book_bullets.book_id book_shelves.book_id"),
    ),
    "akane": (
        Group("movies diary_entries movie_favorites movie_lists movie_list_items movie_watch_locations", _simple(
            "/api/movies", "/api/movies/watchlist", "/api/movies/diary?limit=500", "/api/movies/diary?limit=30", "/api/movies/home",
            "/api/movies/favorites", "/api/movies/lists", "/api/movies/tags", "/api/movies/watch-locations", "/api/movies/heatmap?year={year}",
            "/api/movies/stats?year={year}")),
        Items(("/api/movies/{id}",), "movies", "t.deleted = FALSE", "diary_entries.movie_id movie_list_items.movie_id movie_people.movie_id"),
        Items(("/api/movies/lists/{id}",), "movie_lists", children="movie_list_items.list_id"),
    ),
    "marin": (
        Group("anime watch_logs episodes anime_favorites anime_lists anime_list_items", _simple(
            "/api/animes", "/api/animes/diary?limit=500", "/api/animes/diary?limit=120", "/api/animes/schedule?days=14", "/api/animes/home",
            "/api/animes/favorites", "/api/animes/lists", "/api/animes/tags", "/api/animes/stats?year={year}")),
        Items(("/api/animes/{id}",), "anime", "t.deleted = FALSE", "watch_logs.anime_id episodes.anime_id anime_list_items.anime_id"),
        Items(("/api/animes/lists/{id}",), "anime_lists", children="anime_list_items.list_id"),
    ),
    "mai": (
        Group("series series_watch_logs series_episodes series_episode_watches seasons", _simple(
            "/api/series?limit=500", "/api/series/diary?limit=1000", "/api/series/diary?limit=200", "/api/series/upcoming", "/api/series/favorites",
            "/api/series/stats?year={year}")),
        Items(("/api/series/{id}",), "series", "t.deleted = FALSE", "series_watch_logs.series_id series_episodes.series_id seasons.series_id"),
        Group("series series_episodes series_episode_watches", lambda today: [
            f"/api/series/{r['series_id']}/seasons/{r['season_number']}/episodes"
            for r in run_select("SELECT DISTINCT e.series_id, e.season_number FROM series_episodes e JOIN series s ON s.id = e.series_id "
                                "WHERE s.deleted = FALSE", {})]),
    ),
    "futaba": (
        Group("games play_logs game_runs game_favorites game_lists game_list_items", lambda today: [
            *(f"/api/games?limit=500&offset={o}&sort=title" for o in range(0, _ids("SELECT COUNT(*)::int AS id FROM games")[0] + 1, 500)),
            *(f"/api/games{p}" for p in ("/home", "/favorites", "/lists", "/tags", "/logs?limit=200", "/logs?limit=100&offset=0", "/logs?limit=100&offset=100",
                                         "/releases?days=1095", "/sync/status", *(f"/stats?year={y}" for y in _years(today))))]),
        Items(("/api/games/{id}",), "games", "t.deleted = FALSE", "play_logs.game_id game_runs.game_id game_list_items.game_id game_vault_items.game_id"),
        Items(("/api/games/lists/{id}",), "game_lists", children="game_list_items.list_id"),
    ),
    "komi": (
        Group("people person_aliases person_categories person_dates person_groups person_group_members person_relations person_relation_kinds "
              "person_interactions person_notes person_links", _people),
        Items(tuple(f"/api/people/{{id}}{p}" for p in ("", "/memory", "/memory/summary?context=all", "/briefing", "/notes", "/interactions?limit=200",
                                                       "/relations", "/groups")), "people", "t.deleted = FALSE",
              "person_aliases.person_id person_dates.person_id person_interactions.person_id person_notes.person_id person_links.person_id "
              "person_relations.person_a person_relations.person_b person_group_members.person_id person_memory_summaries.person_id"),
    ),
    "yato": (
        Group("trips mobility_dossiers mobility_apps mobility_checks", _trips),
        Items(tuple(f"/api/travel/trips/{{id}}{p}" for p in ("", "/itinerary", "/checklist", "/checklist?done=false", "/budget", "/expenses", "/readiness")),
              "trips", "t.deleted = FALSE", "trip_items.trip_id trip_checklist_items.trip_id trip_budget_items.trip_id trip_mobility_snapshots.trip_id"),
    ),
    "avisos": (
        Group("notifications notification_prefs newsletter_senders", _notices),
        Items(("/api/notifications/{id}",), "notifications", "t.created_at > %(since)s", params=lambda today: {"since": today - timedelta(days=NOTICE_DAYS)}),
    ),
}

# Fotos e anexos que o próprio servidor guarda. Capas vêm de outros sites, e o app as acha nas listas.
FILES: dict[str, str] = {
    "maomao": "SELECT '/api/maomao/photos/' || id AS path, sha256 AS version, size_bytes AS size FROM maomao_photos",
    # As notas citam o anexo pelo caminho; a caixa de entrada, pelo id.
    "kurisu": "SELECT CASE WHEN EXISTS (SELECT 1 FROM inbox_items i WHERE i.attachment_id = a.id) THEN '/api/kurisu/attachments/' || a.id "
              "ELSE '/api/kurisu/attachments/by-path?path=' || replace(replace(replace(a.path, '%%', '%%25'), '&', '%%26'), '+', '%%2B') END AS path, a.sha256 AS version, a.size FROM kurisu_attachments a ORDER BY a.created_at",
    "komi": "SELECT DISTINCT avatar_url AS path, md5(avatar_url) AS version, 0 AS size FROM people WHERE deleted = FALSE AND avatar_url LIKE '/uploads/%%'",
}


def _prints(tables: set[str]) -> dict[str, str]:
    """Impressão digital de cada tabela; a que ainda não existe conta como vazia"""
    known = set(_ids("SELECT table_name AS id FROM information_schema.tables WHERE table_schema = 'public' AND table_name = ANY(%(t)s)", {"t": sorted(tables)}))
    if not known:
        return {}
    # Os nomes vêm do catálogo acima, nunca do pedido.
    sql = " UNION ALL ".join(f"SELECT '{t}' AS t, COUNT(*) || '.' || COALESCE(SUM(xmin::text::bigint), 0) AS v FROM {t}" for t in sorted(known))
    return {r["t"]: r["v"] for r in run_select(sql, {})}


def _short(*parts: object) -> str:
    """Resumo curto de várias partes"""
    return hashlib.sha256("|".join(map(str, parts)).encode()).hexdigest()[:16]


def _item_versions(items: Items, today: date, known: dict[str, str]) -> list[dict]:
    """Id e versão de cada item, já contando as tabelas filhas"""
    joins, marks = [], [] if items.table.startswith("(") else ["t.xmin::text"]
    for n, child in enumerate(items.children.split()):
        table, column = child.split(".")
        if table not in known:
            continue
        on = "t.day" if column == "day" else "t.id"
        joins.append(f"LEFT JOIN (SELECT {column} AS k, COUNT(*) || '.' || SUM(xmin::text::bigint) AS v FROM {table} GROUP BY 1) c{n} ON c{n}.k = {on}")
        marks.append(f"c{n}.v")
    return run_select(f"SELECT {items.id} AS id, concat_ws('|', {', '.join(marks)}) AS v FROM {items.table} t {' '.join(joins)} WHERE {items.where}",
                      items.params(today))


def _entries(sources: tuple[Group | Items, ...], today: date, prints: dict[str, str]) -> dict[str, str]:
    """Endereços de um agente com a versão de cada um"""
    out: dict[str, str] = {}
    for source in sources:
        if isinstance(source, Group):
            # O dia entra na versão: "hoje" e "vencida" mudam de sentido à meia-noite, mesmo sem ninguém mexer em nada.
            version = _short(today, *(prints.get(t, "") for t in source.tables.split()))
            out.update(dict.fromkeys(source.paths(today), version))
        else:
            for row in _item_versions(source, today, prints):
                out.update({p.replace("{id}", quote(str(row["id"]), safe="/")): _short(row["v"]) for p in source.paths})
    return out


def manifest(agents: set[str] | None = None) -> dict:
    """Montar o índice do que pode ser guardado

    Args:
        agents: Só estes agentes (None = todos).

    Returns:
        `{"generated_at", "agents": {agente: {"entries": {endereço: versão}, "files": {endereço: {version, size}}}}}`. Um
        agente que falha vira `{"error": True}`, e o app mantém o que já tinha dele.
    """
    today = today_sp()
    wanted = {a: s for a, s in CATALOG.items() if not agents or a in agents}
    tables = {t for sources in wanted.values() for s in sources
              for t in (s.tables.split() if isinstance(s, Group) else [s.table, *(c.split(".")[0] for c in s.children.split())]) if t.isidentifier()}
    prints = _prints(tables)
    out: dict[str, dict] = {}
    for agent, sources in wanted.items():
        try:
            files = {r["path"]: {"version": r["version"], "size": r["size"]} for r in run_select(FILES[agent], {})} if agent in FILES else {}
            out[agent] = {"entries": _entries(sources, today, prints), "files": files}
        except Exception:  # noqa: BLE001 — um agente com problema não pode deixar os outros sem cópia
            log.exception("Índice sem internet: %s indisponível", agent)
            out[agent] = {"error": True}
    return {"generated_at": now_sp().isoformat(), "agents": out}


def canonical(path: str) -> str:
    """Escrever o endereço sempre do mesmo jeito: parâmetros em ordem, sem os vazios e sem `hide`

    `hide` diz quais agentes estão trancados no aparelho. Ele só tira coisas da resposta, então não muda a que lista o endereço pertence.

    Example:
        >>> canonical("/api/tasks?b=2&a=&hide=nami&c=1")
        '/api/tasks?b=2&c=1'
    """
    parts = urlsplit(path)
    query = sorted((k, v) for k, v in parse_qsl(parts.query) if k != "hide" and v)
    return parts.path + (f"?{urlencode(query)}" if query else "")


_KEEP_SECONDS = 600
_known: tuple[float, frozenset[str]] = (0.0, frozenset())
# Só leitura da API: nem `//outro.site`, nem subir pastas.
_SHAPE = re.compile(r"^/api/[\w/%.,~@:+-]+(\?[^#\s]*)?$")


def allowed(path: str) -> bool:
    """Dizer se um endereço faz parte da lista (o pedido em lote só aceita esses)"""
    global _known
    if not _SHAPE.match(path) or ".." in path:
        return False
    at, known = _known
    if time.monotonic() - at < _KEEP_SECONDS and canonical(path) in known:
        return True
    # Item criado depois da última conferência, ou lista vencida: monta de novo, no máximo uma vez por pedido desconhecido.
    if time.monotonic() - at > 5 or not known:
        found = manifest()["agents"].values()
        _known = (time.monotonic(), frozenset(canonical(p) for a in found for p in a.get("entries", {})))
    return canonical(path) in _known[1]
