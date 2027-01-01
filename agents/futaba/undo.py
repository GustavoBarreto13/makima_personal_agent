"""Desfazer da Futaba: anota o que uma gravação mudou e devolve tudo como estava.

Registrar uma sessão pode mudar minutos, status, datas, nota e a Run do jogo de uma vez. Em vez de escrever o inverso de
cada ação, este módulo tira uma "foto" antes e outra depois e guarda só a diferença, com o valor antigo e o novo de cada
coisa. O app recebe a diferença no campo ``undo`` da resposta e a manda de volta se a pessoa tocar em Desfazer.

O mesmo mecanismo serve para três assuntos: um jogo (ficha, sessões, Runs, pessoas e fotos), uma lista e a vitrine.

Nada é desfeito se o que a gravação mudou já mudou de novo: isso apagaria a mudança mais nova. Mexer em outra coisa do
jogo (ex.: curtir depois de registrar uma sessão) não atrapalha.

Usage:
    from agents.futaba.undo import GAME, undo_changes, with_undo
    feito = with_undo(GAME, game_id, lambda: log_play(game_id, 30))
    undo_changes(GAME, game_id, [feito["undo"]])
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from typing import Any, Callable

import psycopg2

from agents.db import get_conn
from agents.futaba import tools
from agents.futaba.schema import ensure_schema

# Uma foto: parte ("game", "logs"…) → chave (coluna ou id da linha) → valor.
Photo = dict[str, dict[str, Any]]

# Colunas do jogo que nunca entram na foto: as de controle e as que só a Steam e a Xbox escrevem. Sem isto, uma
# sincronização no meio do caminho seria desfeita junto.
_NOT_OURS = [
    "created_at", "updated_at", "steam_minutes", "xbox_minutes",
    "achievements_unlocked", "achievements_total", "gamerscore_unlocked", "gamerscore_total",
]
# Andamento do jogo: um campo depende do outro (e das sessões e Runs). Se uma gravação mexeu em um deles, o Desfazer
# só vale enquanto TODOS estiverem como ela deixou. É o que o "mark" confere.
_FLOW = (
    "deleted", "status", "abandon_reason", "backlog_added_at", "date_started", "date_finished", "date_abandoned",
    "last_played_date", "is_replaying", "replay_count", "current_cycle", "replay_dates", "manual_minutes",
    "completed_100", "date_completed_100",
)


class _Changed(Exception):
    """O item mudou depois da gravação. Sair por exceção faz o banco descartar tudo o que o Desfazer já tinha escrito."""


# ─────────────────────────────────────────────────────────────────────────────
# FOTOS: ler o estado atual. Item que não existe vira uma foto vazia ({}).
# ─────────────────────────────────────────────────────────────────────────────


def _photo_game(cur: Any, game_id: str) -> Photo:
    """Ler a ficha, as sessões, as Runs, as fotos enviadas e as pessoas ligadas ao jogo."""
    # to_jsonb escreve datas e números como texto simples, que vai até o app e volta igual.
    cur.execute(
        """
        SELECT to_jsonb(g) - %(skip)s::text[],
               (SELECT COALESCE(jsonb_object_agg(l.id, to_jsonb(l)), '{}') FROM play_logs l WHERE l.game_id = g.id),
               (SELECT COALESCE(jsonb_object_agg(r.cycle, to_jsonb(r)), '{}') FROM game_runs r WHERE r.game_id = g.id),
               (SELECT COALESCE(jsonb_object_agg(i.kind, i.updated_at), '{}') FROM game_images i WHERE i.game_id = g.id),
               (SELECT COUNT(*) FROM game_vault_items v WHERE v.game_id = g.id AND NOT v.deleted)
                 + (SELECT COUNT(*) FROM game_list_items li WHERE li.game_id = g.id)
                 + (SELECT COUNT(*) FROM game_favorites f WHERE f.game_id = g.id)
        FROM games g WHERE g.id = %(id)s
        """,
        {"id": game_id, "skip": _NOT_OURS},
    )
    row = cur.fetchone()
    if not row:
        return {}
    game, logs, runs, images, uses = row
    # Pessoas da Komi: quem indicou o jogo e quem jogou junto em cada sessão. A lista do jogo aparece mesmo vazia.
    people: dict[str, Any] = {f"game:{game_id}": []}
    cur.execute(
        """
        SELECT l.entity_type || ':' || l.entity_id, jsonb_agg(l.person_id ORDER BY l.person_id)
        FROM person_links l JOIN people p ON p.id = l.person_id AND NOT p.deleted
        WHERE (l.entity_type = 'game' AND l.entity_id = %s) OR (l.entity_type = 'game_play_log' AND l.entity_id = ANY(%s))
        GROUP BY 1
        """,
        (game_id, list(logs)),
    )
    people.update(cur.fetchall())
    # "uses": em quantos lugares o jogo é usado (Cofre, listas, vitrine). Impede desfazer a criação de um jogo em uso.
    return {"game": game, "logs": logs, "runs": runs, "images": images, "people": people, "uses": {"n": uses}}


def _photo_list(cur: Any, list_id: str) -> Photo:
    """Ler os dados de uma lista e os jogos dela, com a posição de cada um."""
    cur.execute(
        """
        SELECT to_jsonb(l), (SELECT COALESCE(jsonb_object_agg(i.game_id, to_jsonb(i)), '{}')
                             FROM game_list_items i WHERE i.list_id = l.id)
        FROM game_lists l WHERE l.id::text = %s
        """,
        (list_id,),
    )
    row = cur.fetchone()
    return {"list": row[0], "items": row[1]} if row else {}


def _photo_favorites(cur: Any, _id: str) -> Photo:
    """Ler a vitrine inteira."""
    cur.execute("SELECT COALESCE(jsonb_object_agg(f.game_id, to_jsonb(f)), '{}') FROM game_favorites f")
    return {"favorites": cur.fetchone()[0]}


def _mark(photo: Photo) -> str:
    """Resumir em um código curto o andamento do jogo, as sessões e as Runs (igual só se nada disso mudou)."""
    flow = [{k: photo["game"].get(k) for k in _FLOW}, photo["logs"], photo["runs"]]
    return hashlib.md5(json.dumps(flow, sort_keys=True).encode()).hexdigest()


# ─────────────────────────────────────────────────────────────────────────────
# VOLTAR: escrever os valores antigos. `changes` traz [antigo, novo] de cada coisa.
# ─────────────────────────────────────────────────────────────────────────────


def _put_rows(cur: Any, table: str, key: str, changes: dict[str, list], fixed: dict[str, str]) -> None:
    """Trocar as linhas mudadas de uma tabela pelas antigas.

    Args:
        cur: Cursor da transação.
        table: Nome da tabela (sempre escrito neste arquivo, nunca vindo do pedido).
        key: Coluna que identifica a linha.
        changes: Chave → [linha antiga, linha nova]; ``None`` quer dizer que a linha não existia.
        fixed: Colunas que prendem as linhas ao item desfeito (ex.: ``{"game_id": ...}``).
    """
    where = " AND ".join(f"{column}::text = %s" for column in (*fixed,)) or "TRUE"
    cur.execute(f"DELETE FROM {table} WHERE {where} AND {key}::text = ANY(%s)", (*fixed.values(), list(changes)))
    rows = [{**old, **fixed} for old, _new in changes.values() if old]
    # jsonb_populate_recordset devolve cada valor ao tipo da coluna (data, número, lista).
    cur.execute(f"INSERT INTO {table} SELECT * FROM jsonb_populate_recordset(NULL::{table}, %s::jsonb)", (json.dumps(rows),))


def _put_columns(cur: Any, table: str, item_id: str, changes: dict[str, list], known: dict[str, Any], also: str = "") -> None:
    """Devolver o valor antigo às colunas mudadas de uma linha.

    ``known`` (a foto atual) diz que colunas existem: um nome estranho no pedido nunca chega ao banco. ``also`` é uma
    atribuição a mais, escrita aqui no código.
    """
    old = {column: pair[0] for column, pair in changes.items() if column in known and column != "id"}
    sets = ", ".join([f"{column} = p.{column}" for column in old] + ([also] if also else []))
    if sets:
        cur.execute(f"UPDATE {table} t SET {sets} FROM jsonb_populate_record(NULL::{table}, %s::jsonb) p WHERE t.id::text = %s",
                    (json.dumps(old), item_id))


def _back_game(cur: Any, game_id: str, changes: dict[str, dict[str, list]], now: Photo) -> bool:
    """Devolver o jogo. Responde ``True`` se o Desfazer o tirou do catálogo (ele tinha acabado de entrar ou de voltar)."""
    from agents.komi.integration import sync_people

    for key, (old, _new) in changes.get("people", {}).items():
        kind, _, entity_id = key.partition(":")
        sync_people(cur, "game" if kind == "game" else "game_play_log", entity_id, old or [])
    if "id" in changes.get("game", {}):  # o jogo não existia antes
        cur.execute("DELETE FROM games WHERE id = %s", (game_id,))
        return True
    _put_columns(cur, "games", game_id, changes.get("game", {}), now["game"], "updated_at = clock_timestamp()")
    if "logs" in changes:
        _put_rows(cur, "play_logs", "id", changes["logs"], {"game_id": game_id})
    if "runs" in changes:
        _put_rows(cur, "game_runs", "cycle", changes["runs"], {"game_id": game_id})
    for kind, (old, _new) in changes.get("images", {}).items():
        cur.execute("DELETE FROM game_images WHERE game_id = %s AND kind = %s", (game_id, kind))
        if old:
            # A foto trocada ou removida fica guardada por um dia em game_images_old; aqui ela volta ao lugar.
            cur.execute(
                """
                WITH kept AS (DELETE FROM game_images_old WHERE game_id = %s AND kind = %s AND updated_at = %s::timestamptz
                              RETURNING game_id, kind, mime, data, updated_at)
                INSERT INTO game_images (game_id, kind, mime, data, updated_at) SELECT * FROM kept
                """,
                (game_id, kind, old),
            )
            if not cur.rowcount:
                raise _Changed("A foto antiga não está mais guardada. Nada foi desfeito.")
    return changes.get("game", {}).get("deleted", [False])[0] is True


def _back_list(cur: Any, list_id: str, changes: dict[str, dict[str, list]], now: Photo) -> bool:
    """Devolver a lista, com os jogos e a ordem. Responde ``True`` se o Desfazer apagou uma lista recém-criada."""
    columns = changes.get("list", {})
    if "id" in columns:  # a lista foi criada ou excluída
        if now:
            if now["items"]:  # já puseram jogos na lista nova: apagá-la perderia essa escolha
                raise _Changed
            cur.execute("DELETE FROM game_lists WHERE id::text = %s", (list_id,))
            return True
        _put_rows(cur, "game_lists", "id", {list_id: [{k: pair[0] for k, pair in columns.items()}, None]}, {"id": list_id})
    else:
        _put_columns(cur, "game_lists", list_id, columns, now["list"])
    if "items" in changes:
        _put_rows(cur, "game_list_items", "game_id", changes["items"], {"list_id": list_id})
    return False


def _back_favorites(cur: Any, _id: str, changes: dict[str, dict[str, list]], _now: Photo) -> bool:
    """Devolver a vitrine, com a ordem."""
    _put_rows(cur, "game_favorites", "game_id", changes.get("favorites", {}), {})
    return False


@dataclass(frozen=True)
class Subject:
    """O que pode ser desfeito: como fotografar, como devolver e como avisar.

    Attributes:
        name: Nome do item na mensagem de conflito.
        path: Endereço do Desfazer, dentro de ``/api/games``.
        photo: Função que lê o estado atual.
        back: Função que escreve os valores antigos.
        created: Campo da resposta onde vem o item recém-criado.
    """

    name: str
    path: str
    photo: Callable[[Any, str], Photo]
    back: Callable[[Any, str, dict, Photo], bool]
    created: str = ""


GAME = Subject("O jogo", "/{id}/undo", _photo_game, _back_game, "game")
LIST = Subject("A lista", "/lists/{id}/undo", _photo_list, _back_list, "list")
FAVORITES = Subject("A vitrine", "/favorites/undo", _photo_favorites, _back_favorites)


# ─────────────────────────────────────────────────────────────────────────────
# AS DUAS PORTAS DE ENTRADA
# ─────────────────────────────────────────────────────────────────────────────


def _read(subject: Subject, item_id: str) -> Photo:
    """Tirar uma foto em uma conexão própria."""
    with get_conn() as conn:
        with conn.cursor() as cur:
            return subject.photo(cur, item_id)


def _prepare() -> None:
    """Garantir as tabelas da Futaba e da Komi (a foto lê as duas)."""
    from agents.komi.schema import ensure_schema as ensure_komi

    ensure_schema()
    ensure_komi()


def with_undo(subject: Subject, item_id: str | None, action: Callable[[], dict]) -> dict:
    """Rodar uma gravação e anotar na resposta como desfazê-la

    Args:
        subject: O assunto (``GAME``, ``LIST`` ou ``FAVORITES``).
        item_id: ID do item que vai mudar, ou ``None`` se a gravação vai criá-lo.
        action: A gravação (uma função de ``tools`` já com os argumentos).

    Returns:
        A resposta da gravação com ``undo`` (``path``, ``changes`` e ``mark``). Sem ``undo`` se ela falhou ou não mudou nada.
    """
    _prepare()
    before = _read(subject, item_id) if item_id else {}
    result = action()
    if result.get("status") != "ok" or (item_id and not before):
        return result
    item_id = item_id or str(result[subject.created]["id"])
    after = _read(subject, item_id)

    # Para cada parte, guarda [antigo, novo] só do que ficou diferente.
    changes: dict[str, dict[str, list]] = {}
    for part in before.keys() | after.keys():
        old, new = before.get(part, {}), after.get(part, {})
        pairs = {k: [old.get(k), new.get(k)] for k in old.keys() | new.keys() if old.get(k) != new.get(k)}
        if pairs:
            changes[part] = pairs
    if not changes:
        return result
    linked = subject is GAME and ({"logs", "runs"} & changes.keys() or set(_FLOW) & changes.get("game", {}).keys())
    return {**result, "undo": {
        "path": subject.path.format(id=item_id), "changes": changes, "mark": _mark(after) if linked else None}}


def undo_changes(subject: Subject, item_id: str, steps: list[dict[str, Any]]) -> dict:
    """Devolver um item ao estado anterior a uma ou mais gravações seguidas

    O formulário de sessão às vezes grava duas coisas (o status e a sessão): são dois passos, desfeitos juntos ou nenhum.

    Args:
        subject: O assunto (``GAME``, ``LIST`` ou ``FAVORITES``).
        item_id: ID do item mudado.
        steps: Os ``undo`` que ``with_undo`` devolveu, na ordem em que as gravações aconteceram.

    Returns:
        ``{"status": "ok", "gone": bool}`` (``gone``: o item tinha entrado agora e saiu de novo), ou ``error``
        com ``conflict: True`` se ele mudou depois.
    """
    _prepare()
    gone = False
    try:
        with get_conn() as conn:
            with conn.cursor() as cur:
                # Segura o item até o fim, para dois toques em Desfazer (ou uma sessão nova) não se misturarem.
                cur.execute("SELECT 1 FROM games WHERE id = %s FOR UPDATE", (item_id,))
                cur.execute("SELECT 1 FROM game_lists WHERE id::text = %s FOR UPDATE", (item_id,))
                for step in reversed(steps):  # do último para o primeiro
                    now, changes = subject.photo(cur, item_id), step["changes"]
                    for part, pairs in changes.items():
                        # "updated_at" da lista muda a cada gravação e não diz se a mesma coisa mudou.
                        if any(now.get(part, {}).get(k) != pair[1] for k, pair in pairs.items() if k != "updated_at"):
                            raise _Changed
                    if step.get("mark") and (not now or _mark(now) != step["mark"]):
                        raise _Changed
                    gone = subject.back(cur, item_id, changes, now)
    except (_Changed, psycopg2.IntegrityError) as exc:
        # IntegrityError: outro item já ocupa o lugar (ex.: outro jogo ficou com aquele título do IGDB).
        message = str(exc) if isinstance(exc, _Changed) and str(exc) else f"{subject.name} mudou depois disso. Nada foi desfeito."
        return {"status": "error", "conflict": True, "message": message}
    if subject is GAME:
        if not gone:
            _mirror_texts(item_id, [step["changes"] for step in steps])
        tools._touch_calendar()
    return {"status": "ok", "id": item_id, "gone": gone}


def _mirror_texts(game_id: str, all_changes: list[dict[str, dict[str, list]]]) -> None:
    """Levar os textos devolvidos à nota do Caderno.

    A nota recebe textos, mas nunca apaga sozinha. O que voltou a ficar vazio sai dela aqui; senão, salvar a nota depois
    traria de volta ao jogo o texto desfeito.
    """
    from agents.futaba import notes_bridge

    touched = False
    for changes in all_changes:
        for column, section in (("review", "resenha"), ("notes", "anotacoes")):
            if column in changes.get("game", {}):
                touched = True
                if not changes["game"][column][0]:
                    notes_bridge.forget_section(game_id, section)
        for old, new in changes.get("logs", {}).values():
            old, new = old or {}, new or {}
            if (old.get("notes"), old.get("played_date")) != (new.get("notes"), new.get("played_date")):
                touched = True
                if new.get("notes"):
                    notes_bridge.forget_session(game_id, new["played_date"])
    if touched:
        tools._push_note(game_id)
