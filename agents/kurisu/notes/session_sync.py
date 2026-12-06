"""Sessões (``### <data>``) das notas de item ↔ o texto de cada sessão no agente (spec 080, fatia 3/3b).

Frieren (``reading_logs.session_notes``), Akane (``diary_entries.review``), Marin (``watch_logs.notes``) e Mai
(``series_watch_logs.review``) guardam o texto de cada sessão numa linha de uma tabela com uma data. A regra de
sincronização é a mesma para todas e mora aqui, para as pontes só dizerem *onde* o texto está:

- a nota **só atualiza a data que já existe** no agente — sessão nova na nota, sem leitura/sessão registrada naquele dia,
  fica só na nota (com aviso);
- **mais de um registro com texto no mesmo dia** não é mexido (o aviso manda editar pela página do item);
- sem texto em nenhum dos registros do dia, vale o primeiro (``prefer`` põe na frente, por exemplo, as sessões que não
  vieram de uma sincronização externa);
- texto vazio na nota **só limpa** o campo no pedido explícito (``"sessao"`` em ``explicit``) — nunca numa edição geral.

Nunca apaga linhas (FR-022).

Usage:
    >>> spec = SessionTable("reading_logs", "book_id", "date", "session_notes")
    >>> warnings = apply_sessions(cur, spec, book_id, parsed.sessions, explicit, noun="leitura", page="do livro")
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Callable, Iterable


@dataclass(frozen=True)
class SessionTable:
    """Onde o agente guarda o texto de cada sessão. Os nomes vêm das pontes (constantes), nunca de entrada do usuário."""

    table: str
    fk: str                 # coluna que liga a sessão ao item
    date_col: str           # coluna DATE da sessão
    text_col: str           # coluna com o texto
    prefer: str = ""        # trecho de ORDER BY que vem antes de created_at (ex.: "(source = 'mal_sync'),")
    on_write: Callable[[object, str], None] | None = None   # chamado (cur, item_id) antes de gravar


def format_range(start: int | None, end: int | None, count: int | None, prefix: str, plural: str | None = None) -> str:
    """Formatar intervalo de episódios/páginas para o subtítulo da sessão (ex.: ``ep. 1–3``, ``pág. 42``, ``2 eps.``)."""
    if start is not None and end is not None:
        return f"{prefix} {start}" if start == end else f"{prefix} {start}–{end}"
    if start is not None:
        return f"{prefix} {start}"
    if end is not None:
        return f"{prefix} {end}"
    if count:
        return f"{count} {prefix if count == 1 else (plural or prefix)}"
    return ""


def group_sessions_by_day(rows: Iterable[tuple]) -> list[tuple[str, str, str]]:
    """``[(data, texto[, contexto])]`` em ordem → ``[(data, texto, contexto)]`` (vários registros do dia juntos por linha
    em branco; contextos distintos do mesmo dia separados por `` · ``). Vazios saem."""
    by_day: dict[str, list[str]] = {}
    ctx_by_day: dict[str, list[str]] = {}
    for row in rows:
        day, text = row[0], row[1]
        ctx = (row[2] or "").strip() if len(row) > 2 else ""
        if (text or "").strip():
            by_day.setdefault(day, []).append(text.strip())
            if ctx:
                bucket = ctx_by_day.setdefault(day, [])
                if ctx not in bucket:
                    bucket.append(ctx)
    return [(d, "\n\n".join(parts), " · ".join(ctx_by_day.get(d, []))) for d, parts in by_day.items()]


def apply_sessions(cur, spec: SessionTable, item_id: str, sessions: list, explicit: set[str], *, noun: str = "sessão",
                   page: str = "do item") -> list[str]:
    """Gravar no agente o texto das sessões da nota. Devolve os avisos do que foi pulado."""
    warnings: list[str] = []
    for s in sessions:
        cur.execute(
            f"SELECT id, {spec.text_col} AS text FROM {spec.table} WHERE {spec.fk} = %s AND {spec.date_col} = %s "  # noqa: S608
            f"ORDER BY {spec.prefer} created_at, id",
            (item_id, s.date),
        )
        rows = cur.fetchall()
        if not rows:
            if s.text:
                warnings.append(f"Não há {noun} registrada em {s.date}: o texto fica só na nota.")
            continue
        with_text = [r for r in rows if (r["text"] or "").strip()]
        if len(with_text) > 1:
            warnings.append(f"Há mais de uma {noun} com texto em {s.date}: edite pela página {page}.")
            continue
        target = with_text[0] if with_text else rows[0]
        old = (target["text"] or "").strip()
        if s.text == old or (not s.text and "sessao" not in explicit):
            continue
        if spec.on_write:
            spec.on_write(cur, item_id)
        cur.execute(f"UPDATE {spec.table} SET {spec.text_col} = %s WHERE id = %s", (s.text or None, target["id"]))  # noqa: S608
    return warnings
