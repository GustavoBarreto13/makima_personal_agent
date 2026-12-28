"""Aviso silencioso para os widgets do celular quando algo muda pelo site (spec 098).

Sem isto, uma tarefa concluída no computador só sairia do widget na atualização de meia em meia hora. Depois de cada
gravação do site que dá certo, este módulo descobre qual assunto mudou e manda ao celular uma mensagem só de dados,
como `{"kind": "widgets_changed", "sources": ["tasks"]}`. Não vai nome, valor nem título, e a Maomao usa o nome neutro
`care`. O celular então busca o que mudou.

No máximo um aviso por minuto: o primeiro sai logo e os seguintes se juntam no próximo.

Usage:
    app.add_middleware(WidgetSignalMiddleware)
"""

import json
import logging
import re
import threading
import time

from starlette.middleware.base import BaseHTTPMiddleware

log = logging.getLogger("webapp.widget_signal")

MIN_INTERVAL = 60.0  # segundos entre dois avisos
_FIRST_DELAY = 2.0   # um clique costuma gravar mais de uma coisa: espera um pouco para juntar tudo

# Endereço da gravação → assuntos que mudam nos widgets. `/api/widgets/*` fica de fora: o próprio celular já se atualizou.
_ROUTES = [
    (re.compile(r"^/api/tasks/habits/"), {"habits"}),
    (re.compile(r"^/api/tasks/focus/"), {"now"}),
    (re.compile(r"^/api/tasks(/|$)"), {"tasks", "agenda", "now"}),
    (re.compile(r"^/api/hub/capture/(commit|undo|history)"), {"tasks", "agenda", "now", "nami"}),
    (re.compile(r"^/api/finances/"), {"nami", "agenda"}),
    (re.compile(r"^/api/maomao/"), {"care"}),
    (re.compile(r"^/api/(books|animes|series|games)(/|$)"), {"continue"}),
    (re.compile(r"^/api/(movies|people|travel)(/|$)"), {"agenda"}),
]
_WRITES = {"POST", "PUT", "PATCH", "DELETE"}

_lock = threading.Lock()
_pending: set[str] = set()
_timer: threading.Timer | None = None
_last_sent = float("-inf")


def sources_for(method: str, path: str) -> set[str]:
    """Dizer quais assuntos dos widgets uma gravação muda.

    Example:
        >>> sorted(sources_for("POST", "/api/tasks/5/complete")), sources_for("GET", "/api/tasks")
        (['agenda', 'now', 'tasks'], set())
    """
    if method not in _WRITES:
        return set()
    return next((set(found) for route, found in _ROUTES if route.match(path)), set())


# Tarefa concluída por qualquer porta: o aviso dela sai dos celulares (spec 100).
_DONE = re.compile(r"^/api/(?:widgets/)?tasks/(\d+)/complete$")


def resolved_subject(method: str, path: str) -> str | None:
    """Dizer de qual item o aviso deixou de valer com esta gravação.

    Example:
        >>> resolved_subject("POST", "/api/tasks/42/complete"), resolved_subject("POST", "/api/tasks/42")
        ('task:42', None)
    """
    found = _DONE.match(path) if method == "POST" else None
    return f"task:{found[1]}" if found else None


def _resolve(subject: str) -> None:
    """Retirar o aviso do item; roda depois da resposta e nunca a derruba"""
    try:
        from notifications import store

        store.resolve(subject)
    except Exception as exc:  # noqa: BLE001
        log.warning("não consegui retirar o aviso de um item (%s)", type(exc).__name__)


def changed(sources: set[str]) -> None:
    """Anotar que estes assuntos mudaram e marcar o envio, se ainda não há um marcado"""
    global _timer
    if not sources:
        return
    with _lock:
        _pending.update(sources)
        if _timer is None:
            wait = max(_FIRST_DELAY, _last_sent + MIN_INTERVAL - time.monotonic())
            _timer = threading.Timer(wait, _flush)
            _timer.daemon = True  # não segura o servidor na hora de desligar
            _timer.start()


def _flush() -> None:
    """Mandar tudo o que se juntou, em um aviso só"""
    global _timer, _last_sent
    with _lock:
        sources, _timer, _last_sent = sorted(_pending), None, time.monotonic()
        _pending.clear()
    try:
        from scheduler.notify_channels import push_silent

        push_silent({"kind": "widgets_changed", "sources": json.dumps(sources)})
    except Exception as exc:  # noqa: BLE001 — é só um adiantamento: a atualização de meia hora continua valendo
        log.warning("aviso dos widgets não saiu (%s)", type(exc).__name__)


class WidgetSignalMiddleware(BaseHTTPMiddleware):
    """Observar as gravações do site e avisar os widgets das que deram certo."""

    async def dispatch(self, request, call_next):
        """Deixar a requisição passar e só depois olhar o resultado"""
        response = await call_next(request)
        if response.status_code < 300:
            changed(sources_for(request.method, request.url.path))
            subject = resolved_subject(request.method, request.url.path)
            if subject:
                threading.Thread(target=_resolve, args=(subject,), daemon=True).start()
        return response
