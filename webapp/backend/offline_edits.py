"""Edições feitas sem internet: junta o que não briga e pergunta quando briga (spec 102, FR-015 e FR-016).

O app manda, junto da edição, o valor que cada campo tinha antes (`base`). Com isso dá para saber, campo a campo:

    - só eu mudei: vale o meu;
    - só o outro aparelho mudou: o meu pedido larga esse campo, e o dele fica;
    - os dois mudaram para valores diferentes: nada é gravado e o app pergunta qual fica (409).

No diário, dois textos escritos no mesmo lugar nunca se apagam: o que chega depois vai para o fim da página.

Só entra em ação com o cabeçalho `X-Offline-Base`; o site segue igual.

Usage:
    app.add_middleware(OfflineEditsMiddleware)
"""

import json
import logging
import re
from datetime import datetime
from typing import Any

from starlette.concurrency import run_in_threadpool
from starlette.requests import Request
from starlette.responses import JSONResponse

from agents.db import get_conn

log = logging.getLogger("webapp.offline_edits")
HEADER = "x-offline-base"

# Endereço de cada edição → tabela. A linha é achada pelo `id` que está no endereço. O texto das notas do Caderno fica de
# fora: ele já tem a própria junção (`base_hash`), que guarda as duas versões.
_ROWS: list[tuple[re.Pattern[str], str]] = [
    (re.compile(f"^/api/{route}$"), table)
    for route, table in (
        (r"tasks/(\d+)", "tasks"),
        (r"tasks/habits/(\d+)", "habits"),
        (r"tasks/experiments/(\d+)", "tiny_experiments"),
        (r"tasks/goals/(\d+)", "goals"),
        (r"journal/bullets/(\d+)/favorite", "journal_bullets"),
        (r"journal/unsaid/(\d+)", "journal_unsaid"),
        (r"journal/letters/(\d+)", "journal_letters"),
        (r"journal/emotion-logs/(\d+)", "journal_emotion_logs"),
        (r"maomao/meals/([\w-]+)", "maomao_meals"),
        (r"maomao/recipes/([\w-]+)", "maomao_recipes"),
        (r"finances/transactions/([\w-]+)", "transactions"),
        (r"finances/shopping-items/([\w-]+)", "shopping_list_items"),
        (r"finances/subscriptions/([\w-]+)", "subscriptions"),
        (r"finances/accounts/([\w-]+)", "accounts"),
        (r"finances/cards/([\w-]+)", "credit_cards"),
        (r"finances/loans/([\w-]+)", "loans"),
        (r"finances/personal-loans/([\w-]+)", "personal_loans"),
        (r"finances/installments/([\w-]+)", "installment_groups"),
        (r"books/([\w-]+)/(?:status|like|metadata)", "books"),
        (r"books/bullets/([\w-]+)", "book_bullets"),
        (r"movies/([\w-]+)/(?:status|like|notes|rating)", "movies"),
        (r"movies/diary/([\w-]+)", "diary_entries"),
        (r"animes/([\w-]+)/(?:status|score|like|notes)", "anime"),
        (r"series/logs/([\w-]+)", "series_watch_logs"),
        (r"series/([\w-]+)/(?:status|rating|notes)", "series"),
        (r"games/logs/([\w-]+)", "play_logs"),
        (r"games/([\w-]+)", "games"),
        (r"people/([\w-]+)", "people"),
        (r"people/interactions/(\d+)", "person_interactions"),
        (r"people/notes/(\d+)", "person_notes"),
        (r"travel/itinerary/([\w-]+)", "trip_items"),
        (r"travel/checklist/([\w-]+)", "trip_checklist_items"),
    )
]
_TIME = re.compile(r"^(\d{2}:\d{2})(:\d{2}(\.\d+)?)?$")
_STAMP = re.compile(r"^\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}")


def same(a: Any, b: Any) -> bool:
    """Diz se dois valores são o mesmo, mesmo escritos de jeitos diferentes.

    Args:
        a: Um valor vindo do app ou do banco.
        b: O outro.

    Returns:
        `True` se representam a mesma coisa.

    Example:
        >>> same("14:00", "14:00:00"), same("5.50", 5.5), same(None, ""), same("a", "b")
        (True, True, True, False)
    """
    return _plain(a) == _plain(b)


def _plain(value: Any) -> Any:
    """Forma única de um valor, para comparar"""
    if value is None or value == "" or value == []:
        return None
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return round(float(value), 4)
    if isinstance(value, str):
        text = value.replace("\r\n", "\n").strip()
        clock = _TIME.match(text)
        if clock:
            return clock.group(1)
        if _STAMP.match(text):
            try:
                return datetime.fromisoformat(text.replace("Z", "+00:00")).timestamp()
            except ValueError:
                return text
        try:
            return round(float(text), 4) if re.fullmatch(r"-?\d+(\.\d+)?", text) else text
        except ValueError:
            return text
    if isinstance(value, list):
        return [_plain(v) for v in value]
    return value


def merge(mine: dict, base: dict, now: dict) -> tuple[dict, list[str]]:
    """Junta a edição com o que está gravado agora.

    Args:
        mine: O corpo da edição.
        base: O valor de cada campo antes da edição.
        now: A linha como está no banco.

    Returns:
        O corpo a gravar e os campos em que os dois lados mudaram para valores diferentes.

    Example:
        >>> merge({"a": 1, "b": 2}, {"a": 0, "b": 2}, {"a": 0, "b": 9})
        ({'a': 1}, [])
    """
    out, fight = dict(mine), []
    for field, before in base.items():
        if field not in mine or field not in now or same(now[field], before) or same(now[field], mine[field]):
            continue  # ninguém mexeu, ou os dois chegaram ao mesmo valor
        if same(mine[field], before):
            del out[field]  # quem mudou foi o outro aparelho: o valor dele fica
        else:
            fight.append(field)
    return out, fight


def _row(sql: str, params: tuple) -> dict | None:
    """Uma linha em forma de dicionário, com os valores já em tipos de JSON"""
    with get_conn() as conn, conn.cursor() as cur:
        cur.execute(sql, params)
        found = cur.fetchone()
    return found[0] if found else None


def _conflict(fields: list[str], mine: dict, now: dict) -> dict:
    """A resposta que faz o app perguntar qual valor fica"""
    return {
        "conflict": True, "fields": fields, "message": "Isto também mudou em outro aparelho.",
        "mine": {f: mine.get(f) for f in fields}, "theirs": {f: now.get(f) for f in fields},
        "version": now.get("updated_at"),
    }


def _bullet(body: dict, base: dict) -> tuple[dict, dict | None]:
    """Momento do diário: quem ocupou o lugar primeiro fica, e o texto novo vai para o fim da página"""
    page, position, text = body.get("page_id"), body.get("position"), body.get("content") or ""
    if not isinstance(page, int) or not isinstance(position, int):
        return body, None
    now = _row("SELECT to_jsonb(b) FROM journal_bullets b WHERE page_id = %s AND position = %s", (page, position))
    if now is None or same(now["content"], base.get("content")) or same(now["content"], text):
        return body, None
    if not text.strip():  # apagar um texto que mudou em outro lugar: a pessoa decide
        return body, _conflict(["content"], {"content": ""}, now)
    last = _row("SELECT to_jsonb(MAX(position)) FROM journal_bullets WHERE page_id = %s", (page,))
    return {**body, "position": int(last or 0) + 1}, None


def settle(method: str, path: str, body: dict, base: dict) -> tuple[dict, dict | None]:
    """Decide o que gravar de uma edição feita sem internet.

    Args:
        method: Verbo HTTP.
        path: Endereço da edição.
        body: O corpo, já sem `base`.
        base: O valor de cada campo antes da edição.

    Returns:
        O corpo a gravar e, quando há briga, o conteúdo do 409 (aí nada deve ser gravado).
    """
    if method == "POST" and path == "/api/journal/bullets":
        return _bullet(body, base)
    if method == "PUT" and path == "/api/maomao/day/state":
        now = _row("SELECT to_jsonb(d) FROM maomao_daily_state d WHERE day::text = %s", (str(body.get("day") or body.get("date")),))
    else:
        found = next(((m.group(1), table) for pattern, table in _ROWS if (m := pattern.match(path))), None)
        if method != "PATCH" or not found:
            return body, None
        # O nome da tabela vem da lista acima, nunca do pedido.
        now = _row(f"SELECT to_jsonb(t) FROM {found[1]} t WHERE t.id::text = %s", (found[0],))
    if not now:
        return body, None  # item apagado: a própria rota responde 404
    out, fight = merge(body, base, now)
    if method == "PUT":  # esta rota troca a linha inteira: campo que falta viraria vazio
        out = {**out, **{f: now[f] for f in body if f not in out}}
    return out, _conflict(fight, body, now) if fight else None


class OfflineEditsMiddleware:
    """Aplica `settle` antes da rota. Fica por dentro da idempotência: repetir um envio já gravado nem chega aqui."""

    def __init__(self, app) -> None:
        self.app = app

    async def __call__(self, scope, receive, send) -> None:
        """Lê o corpo, tira o `base`, junta e entrega o resultado à rota; na briga, responde 409 sem gravar."""
        if scope["type"] != "http" or not any(k == HEADER.encode() for k, _ in scope["headers"]):
            await self.app(scope, receive, send)
            return
        request = Request(scope, receive)
        raw = await request.body()
        try:
            body = json.loads(raw)
            base = (body.pop("base", None) or {}).get("fields") or {}
        except (ValueError, AttributeError):  # não é um objeto JSON: a rota que recuse
            await self.app(scope, _again(raw), send)
            return
        from webapp.backend.idempotency import _email  # noqa: PLC0415 — evita importar o login ao carregar o módulo

        if base and await run_in_threadpool(_email, request):  # sem login, a rota responde 401 e nada é mostrado
            try:
                body, fight = await run_in_threadpool(settle, scope["method"], scope["path"], body, base)
            except Exception:  # noqa: BLE001
                # Sem conseguir comparar, é melhor o app tentar de novo do que gravar por cima.
                log.exception("Não foi possível comparar a edição.")
                await JSONResponse({"detail": "Não deu para conferir agora."}, status_code=503)(scope, receive, send)
                return
            if fight:
                await JSONResponse({"detail": fight}, status_code=409)(scope, receive, send)
                return
        data = json.dumps(body).encode()
        headers = [(k, v) for k, v in scope["headers"] if k not in (b"content-length", HEADER.encode())]
        await self.app({**scope, "headers": [*headers, (b"content-length", str(len(data)).encode())]}, _again(data), send)


def _again(data: bytes):
    """Entrega à rota um corpo já lido"""
    sent = False

    async def receive() -> dict:
        nonlocal sent
        if sent:
            return {"type": "http.disconnect"}
        sent = True
        return {"type": "http.request", "body": data, "more_body": False}

    return receive
