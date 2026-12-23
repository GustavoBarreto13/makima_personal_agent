"""Camada de lógica dos Flashcards da Kurisu (spec 089, Fase 0): CRUD, fila, revisão e Undo.

Esta é a única parte dos flashcards que conversa com o PostgreSQL. A matemática vive nos motores
puros (``fsrs.py`` e ``scheduler.py``); aqui só lemos/gravamos e chamamos esses motores.

Convenções (iguais às do Caderno em ``agents/kurisu/notes/tools.py``):
    * Toda função devolve ``{"status": "ok" | "error" | "conflict", ...}`` e **não levanta** por dado
      inválido: a mensagem vem em português, pronta para o usuário.
    * 100% do SQL é parametrizado (``%s``). Nomes de colunas dinâmicos só saem de listas fixas
      daqui, montados com ``psycopg2.sql.Identifier`` — nunca de texto do usuário.
    * "Hoje" é sempre o dia de estudo em ``America/Sao_Paulo`` (virada configurável, padrão 04:00),
      calculado em Python; o banco nunca decide a data.
    * Zero streaks e zero culpa: nenhuma função conta dias sem estudar.

Usage:
    >>> from agents.kurisu.cards import tools
    >>> deck = tools.create_deck("Japonês::Kaishi")["deck"]
    >>> nt = tools.list_notetypes()["notetypes"][0]
    >>> tools.create_note(nt["id"], {"Frente": "犬", "Verso": "cachorro"}, deck["id"])  # doctest: +SKIP
"""

from __future__ import annotations

import functools
import hashlib
import html
import json
import logging
import re
import secrets
import uuid
from contextlib import contextmanager
from dataclasses import replace
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from typing import Any, Iterator, Mapping

import psycopg2.extras
from psycopg2 import sql

from agents.db import get_conn
from agents.kurisu.cards import fsrs, media, occlusion, safety
from agents.kurisu.cards import templates as card_templates
from agents.kurisu.cards import schema as cards_schema
from agents.kurisu.cards import scheduler as sch
from agents.kurisu.cards import stats
from agents.kurisu.cards.schema import ensure_schema

logger = logging.getLogger(__name__)

# ── constantes ───────────────────────────────────────────────────────────────────────────────────────────────

# Filas em que um card pode ser respondido.
_ANSWERABLE = ("new", "learn", "review", "day_learn")
# Etiqueta que marca leeches na nota.
LEECH_TAG = "leech"
# Teto do tempo gravado por resposta (1 minuto): respostas "esquecidas" abertas não distorcem estatísticas.
MAX_ANSWER_MS = 60_000
# Folga de leitura de novos por baralho: irmãos de uma mesma nota ocupam linhas mas só um entra na fila.
_NEW_SCAN_FACTOR = 4
_NEW_SCAN_EXTRA = 50
# "Sem limite" ao estudar um baralho filtrado (grande, mas sem estourar o inteiro da consulta).
_NO_LIMIT = 100_000
_BAD_TEXT_RE = re.compile("[\x00\ud800-\udfff]")
# Maior número de lacuna aceito (cada número vira um card; o limite do Anki é 500).
MAX_CLOZE = 500


# ── infraestrutura ───────────────────────────────────────────────────────────────────────────────────────────


def _ensure_schema() -> None:
    """Garante o schema; falha por ``lock_timeout`` vira :class:`SchemaLockTimeout` (HTTP 503)."""
    if not cards_schema.ensure_schema() and cards_schema.last_failure_was_lock_timeout():
        raise cards_schema.SchemaLockTimeout(cards_schema.retry_after_seconds())


@contextmanager
def _cursor() -> Iterator[Any]:
    """Abre um cursor de dicionário numa transação (commit ao sair, rollback na exceção)."""
    # Garante que as tabelas existam antes de qualquer consulta (idempotente e protegido por lock).
    _ensure_schema()
    with get_conn() as conn:
        with conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
            yield cur


class _Fail(Exception):
    """Erro de regra de negócio levantado dentro de uma transação para desfazê-la por inteiro."""

    def __init__(self, message: str, status: str = "error") -> None:
        """Guarda a mensagem amigável e o status devolvido ao chamador."""
        super().__init__(message)
        self.message = message
        self.status = status


def _err(message: str, status: str = "error") -> dict:
    """Resposta de erro padrão do módulo (mensagem em português)."""
    return {"status": status, "message": message}


def has_bad_text(value: Any) -> bool:
    """``True`` se há texto que o banco não guarda: NUL (``\\x00``) ou um surrogate solto (ex.: ``\\ud800``)."""
    if isinstance(value, str):
        return _BAD_TEXT_RE.search(value) is not None
    if isinstance(value, dict):
        return any(has_bad_text(k) or has_bad_text(v) for k, v in value.items())
    if isinstance(value, (list, tuple, set)):
        return any(has_bad_text(v) for v in value)
    return False


def _reject_nul(func: Any) -> Any:
    """Decorador: texto inválido vira erro amigável (400/422 no HTTP) em vez de estourar no ``psycopg2`` (500)."""

    @functools.wraps(func)
    def wrapper(*args: Any, **kwargs: Any) -> dict:
        if has_bad_text(args) or has_bad_text(kwargs):
            return _err("O texto contém um caractere inválido.")
        return func(*args, **kwargs)

    return wrapper


def _ser(value: Any) -> Any:
    """Converte tipos do banco (datas, UUID, Decimal) em tipos prontos para JSON, recursivamente."""
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    if isinstance(value, uuid.UUID):
        return str(value)
    if isinstance(value, Decimal):
        return float(value)
    if isinstance(value, Mapping):
        return {k: _ser(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_ser(v) for v in value]
    return value


def _now(now: datetime | None) -> datetime:
    """Instante de referência: o informado (testes/sincronização offline) ou o relógio atual em UTC."""
    if now is None:
        return datetime.now(timezone.utc)
    return now if now.tzinfo else now.replace(tzinfo=timezone.utc)


def _update_row(cur: Any, table: str, row_id: int, values: Mapping[str, Any]) -> dict | None:
    """Atualiza colunas de uma linha e devolve a linha nova.

    Args:
        cur: Cursor aberto.
        table: Nome da tabela (constante do módulo, nunca texto do usuário).
        row_id: ``id`` da linha.
        values: ``{coluna: valor}`` — as colunas vêm de listas fixas do módulo.

    Returns:
        A linha atualizada ou ``None`` se o ``id`` não existe.
    """
    if not values:
        cur.execute(sql.SQL("SELECT * FROM {} WHERE id = %s").format(sql.Identifier(table)), (row_id,))
        return cur.fetchone()
    assignments = sql.SQL(", ").join(sql.SQL("{} = %s").format(sql.Identifier(c)) for c in values)
    query = sql.SQL("UPDATE {} SET {}, updated_at = NOW() WHERE id = %s RETURNING *").format(
        sql.Identifier(table), assignments
    )
    cur.execute(query, [*values.values(), row_id])
    return cur.fetchone()


# ── configuração da coleção ──────────────────────────────────────────────────────────────────────────────────


def get_config() -> dict:
    """Ler a configuração global da coleção (virada do dia, learn-ahead, modo 2 botões...).

    Returns:
        ``{"status": "ok", "config": {...}}``.
    """
    with _cursor() as cur:
        return {"status": "ok", "config": _ser(_config(cur))}


def _config(cur: Any) -> dict:
    """Linha singleton de ``anki_config`` (recriada com os padrões se alguém a apagou)."""
    cur.execute("INSERT INTO anki_config (id) VALUES (1) ON CONFLICT (id) DO NOTHING")
    cur.execute("SELECT * FROM anki_config WHERE id = 1")
    return cur.fetchone()


_CONFIG_RULES: dict[str, Any] = {
    "rollover_hour": lambda v: _int_between(v, 0, 23, "A hora da virada precisa estar entre 0 e 23."),
    "learn_ahead_min": lambda v: _int_between(v, 0, 1440, "A antecipação precisa estar entre 0 e 1440 minutos."),
    "two_button_mode": lambda v: bool(v),
    "show_intervals_on_buttons": lambda v: bool(v),
    "sound_fx_enabled": lambda v: bool(v),
    "low_energy_batch_size": lambda v: _int_between(v, 1, 50, "O bloco leve precisa ter entre 1 e 50 cards."),
    "default_tts_voices": lambda v: psycopg2.extras.Json(_dict_of_str(v)),
}


@_reject_nul
def update_config(**changes: Any) -> dict:
    """Atualizar a configuração global (só os campos informados).

    Args:
        **changes: Qualquer subconjunto de ``rollover_hour``, ``learn_ahead_min``,
            ``two_button_mode``, ``show_intervals_on_buttons``, ``sound_fx_enabled``,
            ``low_energy_batch_size`` e ``default_tts_voices``.

    Returns:
        ``{"status": "ok", "config": {...}}`` ou erro de validação.
    """
    try:
        values = _validated(changes, _CONFIG_RULES)
    except ValueError as exc:
        return _err(str(exc))
    with _cursor() as cur:
        _config(cur)
        row = _update_row(cur, "anki_config", 1, values)
        return {"status": "ok", "config": _ser(row)}


# ── validadores pequenos ─────────────────────────────────────────────────────────────────────────────────────


def _int_between(value: Any, lo: int, hi: int, message: str) -> int:
    """Converte para inteiro dentro de ``[lo, hi]`` ou levanta ``ValueError`` com ``message``."""
    try:
        number = int(value)
    except (TypeError, ValueError):
        raise ValueError(message) from None
    if isinstance(value, bool) or not lo <= number <= hi:
        raise ValueError(message)
    return number


def _dict_of_str(value: Any) -> dict[str, str]:
    """Valida um dicionário ``{idioma: voz}`` de textos."""
    if not isinstance(value, Mapping) or not all(isinstance(k, str) and isinstance(v, str) for k, v in value.items()):
        raise ValueError("As vozes precisam ser um dicionário idioma → nome da voz.")
    return dict(value)


def _validated(changes: Mapping[str, Any], rules: Mapping[str, Any]) -> dict[str, Any]:
    """Aplica os validadores campo a campo; campo desconhecido é erro (nada é ignorado em silêncio)."""
    unknown = sorted(set(changes) - set(rules))
    if unknown:
        raise ValueError(f"Campo(s) não permitido(s): {', '.join(unknown)}.")
    return {k: rules[k](v) for k, v in changes.items()}


# ── presets ──────────────────────────────────────────────────────────────────────────────────────────────────


MAX_STEP_SECONDS = 31_536_000  # 1 ano: cabe com folga no INTEGER (INT4) do PostgreSQL


def _steps(value: Any) -> list[int]:
    """Valida passos de aprendizado: lista de segundos inteiros positivos."""
    if (not isinstance(value, (list, tuple))
            or any(isinstance(x, bool) or not isinstance(x, int) or not 1 <= x <= MAX_STEP_SECONDS for x in value)):
        raise ValueError("Os passos precisam ser uma lista de segundos inteiros entre 1 e 31536000 (1 ano).")
    return list(value)


def _enum(options: tuple[str, ...], label: str):
    """Cria um validador que aceita só valores de ``options``."""

    def check(value: Any) -> str:
        if value not in options:
            raise ValueError(f"{label} inválido: use {', '.join(options)}.")
        return value

    return check


def _weights(value: Any) -> list[float]:
    """Valida os 21 pesos do FSRS-6 (mesma regra do motor e do CHECK do banco)."""
    if not isinstance(value, (list, tuple)):
        raise ValueError("O FSRS-6 precisa de exatamente 21 pesos.")
    fsrs.validate_weights(value)
    return [float(x) for x in value]


def _easy_days(value: Any) -> psycopg2.extras.Json:
    """Valida os pesos por dia da semana (7 números entre 0 e 1)."""
    if not isinstance(value, (list, tuple)) or len(value) != 7:
        raise ValueError("Easy Days precisa de 7 valores (segunda a domingo).")
    try:
        numbers = [float(x) for x in value]
    except (TypeError, ValueError):
        raise ValueError("Easy Days precisa de números.") from None
    if any(not 0.0 <= n <= 1.0 for n in numbers):
        raise ValueError("Cada valor de Easy Days precisa estar entre 0 e 1.")
    return psycopg2.extras.Json(numbers)


_PRESET_RULES: dict[str, Any] = {
    "new_per_day": lambda v: _int_between(v, 0, 100_000, "Novos por dia precisa ser um inteiro maior ou igual a 0."),
    "reviews_per_day": lambda v: _int_between(v, 0, 100_000, "Revisões por dia precisa ser um inteiro maior ou igual a 0."),
    "learning_steps_sec": _steps,
    "relearning_steps_sec": _steps,
    "desired_retention": lambda v: _retention(v),
    "fsrs_weights": _weights,
    "max_interval_days": lambda v: _int_between(v, 1, 36_500, "O intervalo máximo precisa estar entre 1 e 36500 dias."),
    "easy_days": _easy_days,
    "bury_new_siblings": bool,
    "bury_review_siblings": bool,
    "bury_interday_learning_siblings": bool,
    "leech_threshold": lambda v: _int_between(v, 1, 1000, "O limite de leech precisa ser um inteiro maior que 0."),
    "leech_action": _enum(("tag_only", "suspend"), "Ação de leech"),
    "review_sort_order": _enum(sch.SORT_ORDERS, "Ordenação"),
    "new_mix_mode": _enum(("before", "mix", "after"), "Mistura de novos"),
    "autoplay_audio": bool,
}


def _retention(value: Any) -> float:
    """Valida a retenção desejada (0,70 a 0,99)."""
    try:
        number = float(value)
    except (TypeError, ValueError):
        raise ValueError("A retenção desejada precisa ser um número entre 0,70 e 0,99.") from None
    if not 0.70 <= number <= 0.99:
        raise ValueError("A retenção desejada precisa estar entre 0,70 e 0,99.")
    return number


def list_presets() -> dict:
    """Listar os presets de agendamento.

    Returns:
        ``{"status": "ok", "presets": [...]}`` ordenados por nome.
    """
    with _cursor() as cur:
        cur.execute("SELECT * FROM anki_deck_presets ORDER BY name")
        return {"status": "ok", "presets": _ser(cur.fetchall())}


def get_preset(preset_id: int) -> dict:
    """Ler um preset.

    Args:
        preset_id: ID do preset.

    Returns:
        ``{"status": "ok", "preset": {...}}`` ou erro se não existir.
    """
    with _cursor() as cur:
        cur.execute("SELECT * FROM anki_deck_presets WHERE id = %s", (preset_id,))
        row = cur.fetchone()
        return {"status": "ok", "preset": _ser(row)} if row else _err("Preset não encontrado.")


@_reject_nul
def create_preset(name: str, **settings: Any) -> dict:
    """Criar um preset de agendamento.

    Args:
        name: Nome único (ex.: ``"Japonês"``).
        **settings: Campos opcionais (``new_per_day``, ``desired_retention``, ``fsrs_weights``...).

    Returns:
        ``{"status": "ok", "preset": {...}}`` ou erro (nome vazio/repetido, campo inválido).
    """
    name = (name or "").strip()
    if not name:
        return _err("Dê um nome ao preset.")
    try:
        values = _validated(settings, _PRESET_RULES)
    except ValueError as exc:
        return _err(str(exc))
    values = {"name": name, **values}
    columns = sql.SQL(", ").join(sql.Identifier(c) for c in values)
    marks = sql.SQL(", ").join(sql.Placeholder() for _ in values)
    query = sql.SQL("INSERT INTO anki_deck_presets ({}) VALUES ({}) ON CONFLICT (name) DO NOTHING RETURNING *").format(
        columns, marks
    )
    with _cursor() as cur:
        cur.execute(query, list(values.values()))
        row = cur.fetchone()
        return {"status": "ok", "preset": _ser(row)} if row else _err("Já existe um preset com esse nome.")


@_reject_nul
def update_preset(preset_id: int, **changes: Any) -> dict:
    """Atualizar campos de um preset (renomear incluso).

    Args:
        preset_id: ID do preset.
        **changes: Campos a trocar, incluindo ``name``.

    Returns:
        ``{"status": "ok", "preset": {...}}`` ou erro.
    """
    rules = {**_PRESET_RULES, "name": lambda v: _non_empty(v, "Dê um nome ao preset.")}
    try:
        values = _validated(changes, rules)
    except ValueError as exc:
        return _err(str(exc))
    if "fsrs_weights" in values:
        values["fsrs_optimized_at"] = None  # pesos editados à mão deixam de ser "otimizados"
    with _cursor() as cur:
        cur.execute("SELECT * FROM anki_deck_presets WHERE id = %s FOR UPDATE", (preset_id,))
        before = cur.fetchone()
        if not before:
            return _err("Preset não encontrado.")
        try:
            row = _update_row(cur, "anki_deck_presets", preset_id, values)
        except psycopg2.errors.UniqueViolation:
            return _err("Já existe um preset com esse nome.")
        old, new = _ser(before), _ser(row)
        changed = [c for c in values if old[c] != new[c]]
        request = _fingerprint("preset", preset_id, changes)
        if changed:
            revision_id = _log_action(cur, "preset_update", {"id": preset_id, "values": {c: old[c] for c in changed}},
                                      {"id": preset_id, "values": {c: new[c] for c in changed}, "request": request})
        else:
            revision_id = _repeated_change(cur, "preset_", preset_id, request)
        return {"status": "ok", "duplicate": not changed and revision_id is not None, "preset": new,
                "revision_id": revision_id}


def _non_empty(value: Any, message: str) -> str:
    """Texto sem espaços nas pontas e não vazio, ou ``ValueError``."""
    text = str(value or "").strip()
    if not text:
        raise ValueError(message)
    return text


def delete_preset(preset_id: int) -> dict:
    """Apagar um preset que nenhum baralho usa (o primeiro preset, ``Padrão``, é protegido).

    Args:
        preset_id: ID do preset.

    Returns:
        ``{"status": "ok", "duplicate": bool, "revision_id": n}`` ou erro explicando o porquê.
    """
    with _cursor() as cur:
        cur.execute("SELECT * FROM anki_deck_presets WHERE id = %s FOR UPDATE", (preset_id,))
        row = cur.fetchone()
        if not row:
            return _repeated_delete(cur, "preset_delete", preset_id, "Preset não encontrado.")
        if row["name"] == "Padrão":
            return _err("O preset Padrão não pode ser apagado.")
        cur.execute("SELECT COUNT(*) AS n FROM anki_decks WHERE preset_id = %s AND deleted_at IS NULL", (preset_id,))
        if cur.fetchone()["n"]:
            return _err("Há baralhos usando este preset. Troque o preset deles antes de apagar.")
        # Baralhos já apagados (recuperáveis) deixam de apontar para o preset: voltam para o Padrão.
        cur.execute("UPDATE anki_decks SET preset_id = %s WHERE preset_id = %s RETURNING id",
                    (_default_preset_id(cur), preset_id))
        decks = [r["id"] for r in cur.fetchall()]
        cur.execute("DELETE FROM anki_deck_presets WHERE id = %s", (preset_id,))
        revision_id = _log_action(cur, "preset_delete", {"id": preset_id, "row": _ser(row), "decks": decks},
                                  {"id": preset_id})
        return {"status": "ok", "duplicate": False, "revision_id": revision_id}


# ── registro das ações de presets, baralhos e modelos (base do Desfazer) ─────────────────────────────────────


def _log_action(cur: Any, reason: str, before: dict, after: dict, notetype_id: int | None = None,
                op_id: str | None = None) -> int:
    """Gravar uma ação que não é de nota em ``anki_note_revisions`` e devolver o ``revision_id``."""
    cur.execute(
        "INSERT INTO anki_note_revisions (batch_id, notetype_id, actor, reason, before_json, after_json, status,"
        " applied_at) VALUES (COALESCE(%s::uuid, gen_random_uuid()), %s, 'user', %s, %s, %s, 'applied', NOW())"
        " RETURNING id",
        (op_id, notetype_id, reason, psycopg2.extras.Json(before), psycopg2.extras.Json(after)),
    )
    return cur.fetchone()["id"]


def _repeated_change(cur: Any, prefix: str, item_id: int, request: str) -> int | None:
    """``revision_id`` da última ação do item, se ela foi este mesmo pedido (a resposta se perdeu)."""
    cur.execute("SELECT id, after_json->>'request' AS request FROM anki_note_revisions WHERE starts_with(reason, %s)"
                " AND (before_json->>'id')::bigint = %s AND status = 'applied' ORDER BY id DESC LIMIT 1",
                (prefix, item_id))
    log = cur.fetchone()
    return log["id"] if log and log["request"] == request else None


def _repeated_delete(cur: Any, reason: str, item_id: int, missing: str) -> dict:
    """Apagar de novo (a resposta se perdeu): devolver o mesmo ``revision_id`` para o Desfazer."""
    cur.execute("SELECT id FROM anki_note_revisions WHERE reason = %s AND (before_json->>'id')::bigint = %s"
                " AND status = 'applied' ORDER BY id DESC LIMIT 1", (reason, item_id))
    log = cur.fetchone()
    return {"status": "ok", "duplicate": True, "revision_id": log["id"]} if log else _err(missing)


def _default_preset_id(cur: Any) -> int:
    """ID do preset ``Padrão`` (recriado se alguém o removeu)."""
    cur.execute("INSERT INTO anki_deck_presets (name) VALUES ('Padrão') ON CONFLICT (name) DO NOTHING")
    cur.execute("SELECT id FROM anki_deck_presets WHERE name = 'Padrão'")
    return cur.fetchone()["id"]


# ── baralhos ─────────────────────────────────────────────────────────────────────────────────────────────────


_DECK_RULES: dict[str, Any] = {
    "preset_id": lambda v: _int_between(v, 1, 2**62, "Preset inválido."),
    "lang": lambda v: None if v in (None, "") else _non_empty(v, "Idioma inválido."),
    "description_md": lambda v: str(v or ""),
    "rag_indexed": bool,
    "collapsed": bool,
}


def _free_name(cur: Any, name: str) -> None:
    """Liberar o nome preso por um baralho filtrado apagado (o Desfazer da exclusão devolve o nome)."""
    cur.execute("UPDATE anki_decks SET name = name || ' (filtrado apagado ' || id || ')', updated_at = NOW()"
                " WHERE name = %s AND is_filtered AND deleted_at IS NOT NULL", (name,))


def _ensure_deck_path(cur: Any, name: str, preset_id: int | None, lang: str | None = None) -> int:
    """Garante que o baralho ``A::B::C`` e todos os ancestrais existam; devolve o id do último.

    Args:
        cur: Cursor aberto.
        name: Nome completo com ``::`` separando os níveis.
        preset_id: Preset para os baralhos criados agora (``None`` usa o Padrão).
        lang: Idioma para o baralho final (os ancestrais criados herdam o mesmo).

    Returns:
        O id do baralho final.
    """
    parts = [p.strip() for p in name.split("::")]
    parent_id: int | None = None
    deck_id = 0
    for depth in range(1, len(parts) + 1):
        full = "::".join(parts[:depth])
        cur.execute("SELECT id, deleted_at, preset_id, is_filtered FROM anki_decks WHERE name = %s", (full,))
        row = cur.fetchone()
        if row and row["is_filtered"] and row["deleted_at"] is not None:
            _free_name(cur, full)
            row = None
        if row and row["is_filtered"]:
            raise _Fail(f"“{full}” é um baralho filtrado; ele não recebe cards nem subbaralhos.")
        if row:
            deck_id = row["id"]
            if row["deleted_at"] is not None:  # baralho apagado volta à vida em vez de duplicar o nome
                cur.execute(
                    "UPDATE anki_decks SET deleted_at = NULL, parent_id = %s, updated_at = NOW() WHERE id = %s",
                    (parent_id, deck_id),
                )
        else:
            cur.execute(
                "INSERT INTO anki_decks (name, parent_id, preset_id, lang) VALUES (%s, %s, %s, %s) RETURNING id",
                (full, parent_id, preset_id or _default_preset_id(cur), lang),
            )
            deck_id = cur.fetchone()["id"]
        parent_id = deck_id
    return deck_id


def _valid_deck_name(name: Any) -> str:
    """Valida o nome do baralho (sem níveis vazios) e devolve a forma normalizada."""
    text = str(name or "").strip()
    parts = [p.strip() for p in text.split("::")]
    if not text or any(not p for p in parts):
        raise ValueError("Nome de baralho inválido: não pode ter partes vazias.")
    return "::".join(parts)


@_reject_nul
def create_deck(name: str, preset_id: int | None = None, lang: str | None = None, description_md: str = "") -> dict:
    """Criar um baralho (e os ancestrais ``Pai::Filho`` que faltarem).

    Args:
        name: Nome completo, ex.: ``"Japonês::Kaishi 1.5k"``.
        preset_id: Preset do baralho (padrão: ``Padrão``).
        lang: Idioma (``ja``, ``en``...), usado em tipografia e TTS.
        description_md: Descrição em Markdown.

    Returns:
        ``{"status": "ok", "deck": {...}}`` ou erro.
    """
    try:
        clean = _valid_deck_name(name)
    except ValueError as exc:
        return _err(str(exc))
    try:
        with _cursor() as cur:
            if preset_id is not None:
                cur.execute("SELECT 1 FROM anki_deck_presets WHERE id = %s", (preset_id,))
                if not cur.fetchone():
                    return _err("Preset não encontrado.")
            cur.execute("SELECT 1 FROM anki_decks WHERE name = %s AND deleted_at IS NULL", (clean,))
            if cur.fetchone():
                return _err("Já existe um baralho com esse nome.")
            deck_id = _ensure_deck_path(cur, clean, preset_id, lang)
            extra = {"preset_id": preset_id} if preset_id else {}
            row = _update_row(cur, "anki_decks", deck_id, {**extra, "lang": lang, "description_md": description_md or ""})
            return {"status": "ok", "deck": _ser(row)}
    except _Fail as fail:
        return _err(fail.message, fail.status)


def list_decks(now: datetime | None = None) -> dict:
    """Listar baralhos com contagens simples (total, novos, em aprendizado e revisões de hoje).

    Args:
        now: Instante de referência (padrão: agora).

    Returns:
        ``{"status": "ok", "today_count", "decks": [...]}`` ordenados por nome (a árvore sai da hierarquia ``::``).
        ``today_count`` é o que dá para estudar hoje: no topo, em todos os baralhos; em cada um, com os filhos dele.
    """
    moment = _now(now)
    with _cursor() as cur:
        rollover = _config(cur)["rollover_hour"]
        limit_at = sch.next_rollover(moment, rollover)
        cur.execute(
            """
            SELECT d.*,
                   COUNT(c.id)                                                         AS card_count,
                   COUNT(c.id) FILTER (WHERE c.queue = 'new')                          AS new_count,
                   COUNT(c.id) FILTER (WHERE c.queue IN ('learn', 'day_learn'))        AS learning_count,
                   COUNT(c.id) FILTER (WHERE c.queue = 'review' AND c.due_at < %s)     AS review_due_count
              FROM anki_decks d
              LEFT JOIN anki_cards c ON c.deck_id = d.id AND c.deleted_at IS NULL
             WHERE d.deleted_at IS NULL
             GROUP BY d.id
             ORDER BY d.name
            """,
            (limit_at,),
        )
        rows = cur.fetchall()
        today, total = _today_counts(cur, moment, rollover)
        return {"status": "ok", "today_count": total,
                "decks": _ser([{**row, "today_count": today.get(row["id"], 0)} for row in rows])}


def get_deck(deck_id: int) -> dict:
    """Ler um baralho.

    Args:
        deck_id: ID do baralho.

    Returns:
        ``{"status": "ok", "deck": {...}}`` ou erro.
    """
    with _cursor() as cur:
        cur.execute("SELECT * FROM anki_decks WHERE id = %s AND deleted_at IS NULL", (deck_id,))
        row = cur.fetchone()
        return {"status": "ok", "deck": _ser(row)} if row else _err("Baralho não encontrado.")


@_reject_nul
def update_deck(deck_id: int, name: str | None = None, **changes: Any) -> dict:
    """Atualizar um baralho; renomear/mover também ajusta os descendentes (``Pai::Filho``).

    Args:
        deck_id: ID do baralho.
        name: Novo nome completo (opcional).
        **changes: ``preset_id``, ``lang``, ``description_md``, ``rag_indexed``, ``collapsed``.

    Returns:
        ``{"status": "ok", "deck": {...}}`` ou erro.
    """
    try:
        values = _validated(changes, _DECK_RULES)
        new_name = _valid_deck_name(name) if name is not None else None
    except ValueError as exc:
        return _err(str(exc))
    try:
        with _cursor() as cur:
            before = _deck_snapshot(cur)
            cur.execute("SELECT * FROM anki_decks WHERE id = %s AND deleted_at IS NULL FOR UPDATE", (deck_id,))
            deck = cur.fetchone()
            if not deck:
                return _err("Baralho não encontrado.")
            if "preset_id" in values:
                cur.execute("SELECT 1 FROM anki_deck_presets WHERE id = %s", (values["preset_id"],))
                if not cur.fetchone():
                    return _err("Preset não encontrado.")
            if new_name and deck["is_filtered"] and "::" in new_name:
                return _err("Um baralho filtrado não fica dentro de outro.")
            if new_name and new_name != deck["name"]:
                if new_name.startswith(deck["name"] + "::"):
                    return _err("Um baralho não pode ser movido para dentro dele mesmo.")
                cur.execute("SELECT 1 FROM anki_decks WHERE name = %s AND deleted_at IS NULL", (new_name,))
                if cur.fetchone():
                    return _err("Já existe um baralho com esse nome.")
                _free_name(cur, new_name)
                parent_name = "::".join(new_name.split("::")[:-1])
                parent_id = _ensure_deck_path(cur, parent_name, deck["preset_id"]) if parent_name else None
                old = deck["name"]
                # Descendentes trocam só o prefixo do nome; a ligação com o pai deles não muda.
                cur.execute(
                    """
                    UPDATE anki_decks
                       SET name = %s || substr(name, %s), updated_at = NOW()
                     WHERE starts_with(name, %s) AND id <> %s
                    """,
                    (new_name + "::", len(old) + 3, old + "::", deck_id),
                )
                values.update({"name": new_name, "parent_id": parent_id})
            row = _update_row(cur, "anki_decks", deck_id, values)
            return {"status": "ok", "deck": _ser(row),
                    **_log_deck_change(cur, deck_id, before, _fingerprint("deck", deck_id, name, changes))}
    except _Fail as fail:
        return _err(fail.message, fail.status)


# Colunas de baralho que uma edição pode mudar (e que o Desfazer devolve).
_DECK_COLUMNS = ("name", "parent_id", "preset_id", "lang", "description_md", "rag_indexed", "collapsed",
                 "today_new_override", "today_rev_override", "override_date", "deleted_at")


def _deck_snapshot(cur: Any) -> dict[int, dict]:
    """Foto de todos os baralhos (são poucos): a diferença entre duas fotos é o que o Desfazer devolve."""
    cur.execute("SELECT * FROM anki_decks ORDER BY id")
    return {r["id"]: _ser({c: r[c] for c in _DECK_COLUMNS}) for r in cur.fetchall()}


def _log_deck_change(cur: Any, deck_id: int, before: dict[int, dict], request: str) -> dict:
    """Registrar o que mudou e devolver ``{"revision_id", "duplicate"}`` (``None`` se nada mudou)."""
    after = _deck_snapshot(cur)
    created = sorted(set(after) - set(before))
    old: dict[str, dict] = {}
    new: dict[str, dict] = {}
    for item, row in after.items():
        changed = [c for c in _DECK_COLUMNS if item in before and before[item][c] != row[c]]
        if changed:
            old[str(item)] = {c: before[item][c] for c in changed}
            new[str(item)] = {c: row[c] for c in changed}
    if not (old or created):
        revision_id = _repeated_change(cur, "deck_", deck_id, request)
        return {"revision_id": revision_id, "duplicate": revision_id is not None}
    revision_id = _log_action(cur, "deck_update", {"id": deck_id, "decks": old, "created": created},
                              {"id": deck_id, "decks": new, "request": request})
    return {"revision_id": revision_id, "duplicate": False}


def delete_deck(deck_id: int) -> dict:
    """Apagar um baralho e seus descendentes (os cards vão junto, de forma recuperável: ``deleted_at``).

    Args:
        deck_id: ID do baralho.

    Returns:
        ``{"status": "ok", "duplicate": bool, "decks": n, "cards": m, "revision_id": r}`` (na repetição, sem as
        contagens) ou erro.
    """
    from agents.kurisu.cards import filtered  # import tardio: o módulo importa este

    try:
        with _cursor() as cur:
            # Esperar aqui, antes de listar os filhos: a lista abaixo já enxerga o subbaralho criado nesse meio tempo.
            filtered._lock_all_decks(cur)  # noqa: SLF001
            cur.execute("SELECT name, is_filtered FROM anki_decks WHERE id = %s AND deleted_at IS NULL", (deck_id,))
            row = cur.fetchone()
            if row and row["is_filtered"]:
                return filtered.delete_in(cur, deck_id)
            ids: list[int] = []
            if row:
                cur.execute(
                    # Trava antes de mexer nos cards: quem está gravando neles (FOR SHARE) termina primeiro. NO KEY
                    # não bloqueia a chave estrangeira dos cards.
                    "SELECT id FROM anki_decks WHERE deleted_at IS NULL AND (id = %s OR starts_with(name, %s))"
                    " ORDER BY id FOR NO KEY UPDATE",
                    (deck_id, row["name"] + "::"),
                )
                ids = [r["id"] for r in cur.fetchall()]
            if not ids:
                cur.execute("SELECT is_filtered FROM anki_decks WHERE id = %s", (deck_id,))
                gone = cur.fetchone()
                reason = "deck_filtered_delete" if gone and gone["is_filtered"] else "deck_delete"
                return _repeated_delete(cur, reason, deck_id, "Baralho não encontrado.")
            # Card emprestado volta para casa antes: a casa vai ser apagada, ou ele está num filtrado descendente.
            cur.execute("UPDATE anki_cards SET deck_id = orig_deck_id, orig_deck_id = NULL, updated_at = NOW()"
                        " WHERE orig_deck_id IS NOT NULL AND (orig_deck_id = ANY(%s) OR deck_id = ANY(%s))", (ids, ids))
            cur.execute(
                "UPDATE anki_cards SET deleted_at = NOW(), updated_at = NOW() WHERE deck_id = ANY(%s)"
                " AND deleted_at IS NULL RETURNING id",
                (ids,),
            )
            cards = [r["id"] for r in cur.fetchall()]
            cur.execute("UPDATE anki_decks SET deleted_at = NOW(), updated_at = NOW() WHERE id = ANY(%s)", (ids,))
            revision_id = _log_action(cur, "deck_delete", {"id": deck_id, "decks": ids, "cards": cards}, {"id": deck_id})
            return {"status": "ok", "duplicate": False, "decks": len(ids), "cards": len(cards), "revision_id": revision_id}
    except _Fail as fail:
        return _err(fail.message, fail.status)


def set_deck_override(deck_id: int, new_today: int | None = None, reviews_today: int | None = None,
                      now: datetime | None = None) -> dict:
    """Definir o limite "só hoje" de novos/revisões (vale apenas no dia de estudo atual).

    Args:
        deck_id: ID do baralho.
        new_today: Limite de novos só para hoje (``None`` remove).
        reviews_today: Limite de revisões só para hoje (``None`` remove).
        now: Instante de referência.

    Returns:
        ``{"status": "ok", "deck": {...}}`` ou erro.
    """
    try:
        if new_today is not None:
            new_today = _int_between(new_today, 0, 100_000, "O limite de hoje precisa ser um inteiro maior ou igual a 0.")
        if reviews_today is not None:
            reviews_today = _int_between(reviews_today, 0, 100_000, "O limite de hoje precisa ser um inteiro maior ou igual a 0.")
    except ValueError as exc:
        return _err(str(exc))
    with _cursor() as cur:
        today = sch.study_day(_now(now), _config(cur)["rollover_hour"])
        cur.execute("SELECT 1 FROM anki_decks WHERE id = %s AND deleted_at IS NULL", (deck_id,))
        if not cur.fetchone():
            return _err("Baralho não encontrado.")
        before = _deck_snapshot(cur)
        row = _update_row(cur, "anki_decks", deck_id, {
            "today_new_override": new_today,
            "today_rev_override": reviews_today,
            "override_date": today if (new_today is not None or reviews_today is not None) else None,
        })
        request = _fingerprint("override", deck_id, new_today, reviews_today)
        return {"status": "ok", "deck": _ser(row), **_log_deck_change(cur, deck_id, before, request)}


# ── tipos de nota ────────────────────────────────────────────────────────────────────────────────────────────


def _norm_fields(fields: Any) -> list[dict]:
    """Normaliza a lista de campos (aceita nomes simples ou dicionários) e rejeita nomes repetidos."""
    if not isinstance(fields, (list, tuple)) or not fields:
        raise ValueError("O tipo de nota precisa de ao menos um campo.")
    out: list[dict] = []
    for i, f in enumerate(fields):
        name = _non_empty(f.get("name") if isinstance(f, Mapping) else f, "Campo sem nome.")
        base = dict(f) if isinstance(f, Mapping) else {}
        out.append({"ord": i, "name": name, "sticky": bool(base.get("sticky", False)), "rtl": bool(base.get("rtl", False))})
    if len({f["name"] for f in out}) != len(out):
        raise ValueError("Há campos com o mesmo nome.")
    return out


def _norm_templates(templates: Any) -> list[dict]:
    """Normaliza os templates (``name``, ``qfmt`` e ``afmt`` obrigatórios)."""
    if not isinstance(templates, (list, tuple)) or not templates:
        raise ValueError("O tipo de nota precisa de ao menos um template.")
    out: list[dict] = []
    for i, t in enumerate(templates):
        if not isinstance(t, Mapping) or not str(t.get("qfmt", "")).strip():
            raise ValueError("Todo template precisa de frente (qfmt).")
        out.append({"ord": i, "name": str(t.get("name") or f"Cartão {i + 1}"), "qfmt": str(t["qfmt"]), "afmt": str(t.get("afmt", ""))})
    return out


# Colunas do tipo de nota que o editor de modelos muda (e que o Desfazer devolve).
_NOTETYPE_COLUMNS = ("name", "css", "lang", "sort_field_idx", "fields", "templates")
MAX_TEMPLATES = 50


def _notetype_state(row: Mapping[str, Any]) -> dict:
    """Foto serializável do tipo de nota."""
    return {**{c: row[c] for c in _NOTETYPE_COLUMNS}, "deleted": row["deleted_at"] is not None}


def _comparable(state: Mapping[str, Any]) -> dict:
    """A foto sem o "fixar campo", que tem o próprio Desfazer e não pode gerar conflito."""
    return {**state, "fields": [{k: v for k, v in f.items() if k != "sticky"} for f in state["fields"]]}


def _notetype_version(row: Mapping[str, Any]) -> str:
    """Impressão digital do que o editor de modelos pode sobrescrever."""
    return _fingerprint(_comparable(_notetype_state(row)))


def _notetype_out(cur: Any, notetype_id: int) -> dict | None:
    """Tipo de nota ativo com contagem de notas e ``version``, ou ``None``."""
    cur.execute(
        "SELECT t.*, (SELECT COUNT(*) FROM anki_notes n WHERE n.notetype_id = t.id AND n.deleted_at IS NULL)"
        " AS note_count FROM anki_notetypes t WHERE t.id = %s AND t.deleted_at IS NULL", (notetype_id,))
    row = cur.fetchone()
    return _ser({**row, "version": _notetype_version(row)}) if row else None


def list_notetypes() -> dict:
    """Listar os tipos de nota (NoteTypes) ativos.

    Returns:
        ``{"status": "ok", "notetypes": [...]}`` com ``note_count`` e ``version`` de cada um.
    """
    with _cursor() as cur:
        cur.execute(
            """
            SELECT t.*, (SELECT COUNT(*) FROM anki_notes n WHERE n.notetype_id = t.id AND n.deleted_at IS NULL) AS note_count
              FROM anki_notetypes t WHERE t.deleted_at IS NULL ORDER BY t.name
            """
        )
        return {"status": "ok", "notetypes": _ser([{**r, "version": _notetype_version(r)} for r in cur.fetchall()])}


def get_notetype(notetype_id: int) -> dict:
    """Ler um tipo de nota.

    Args:
        notetype_id: ID do tipo de nota.

    Returns:
        ``{"status": "ok", "notetype": {..., "note_count", "version"}}`` ou erro.
    """
    with _cursor() as cur:
        row = _notetype_out(cur, notetype_id)
        return {"status": "ok", "notetype": row} if row else _err("Tipo de nota não encontrado.")


def _check_new_templates(kind: str, fields: list, old: list, new: list) -> None:
    """Passar cada template pelo mesmo filtro da melhoria (``ValueError`` com a mensagem pronta)."""
    if len(new) > MAX_TEMPLATES:
        raise ValueError(f"O tipo de nota aceita até {MAX_TEMPLATES} templates.")
    if kind != "standard" and len(new) != 1:
        raise ValueError("Tipos de lacuna e de oclusão têm um único template.")
    names = [f["name"] for f in fields]
    for i, template in enumerate(new):
        safety.check_template(kind, names, old[i] if i < len(old) else {}, template)


@_reject_nul
def create_notetype(name: str, fields: list, templates: list, kind: str = "standard", css: str = "",
                    lang: str | None = None, sort_field_idx: int = 0, client_op_id: str | None = None) -> dict:
    """Criar um tipo de nota.

    Args:
        name: Nome do tipo.
        fields: Campos (nomes ou dicionários com ``name``/``sticky``/``rtl``).
        templates: Templates com ``name``, ``qfmt`` e ``afmt``.
        kind: ``standard``, ``cloze`` ou ``image_occlusion``.
        css: CSS compartilhado dos cards.
        lang: Idioma padrão.
        sort_field_idx: Posição do campo usado para ordenar/detectar duplicata.
        client_op_id: UUID do pedido. Repeti-lo devolve o mesmo tipo sem criar outro.

    Returns:
        ``{"status": "ok", "duplicate": bool, "notetype": {...}, "revision_id": n}`` ou erro.
    """
    try:
        client_op_id = _valid_op_id(client_op_id)
        clean_name = _non_empty(name, "Dê um nome ao tipo de nota.")
        norm_fields = _norm_fields(fields)
        norm_templates = _norm_templates(templates)
        if kind not in ("standard", "cloze", "image_occlusion"):
            raise ValueError("Tipo inválido: use standard, cloze ou image_occlusion.")
        if not 0 <= int(sort_field_idx) < len(norm_fields):
            raise ValueError("O campo de ordenação não existe neste tipo de nota.")
        _check_new_templates(kind, norm_fields, [], norm_templates)
        safety.check_css("", css or "")
    except _Fail as fail:
        return _err(fail.message, fail.status)
    except (ValueError, TypeError) as exc:
        return _err(str(exc))
    request = _fingerprint("notetype_create", clean_name, fields, templates, kind, css, lang, sort_field_idx)
    try:
        with _cursor() as cur:
            log = _find_op(cur, client_op_id, request) if client_op_id is not None else None
            if log:
                return {"status": "ok", "duplicate": True, "notetype": _notetype_out(cur, log["notetype_id"]),
                        "revision_id": log["id"]}
            cur.execute(
                """
                INSERT INTO anki_notetypes (name, kind, lang, fields, templates, css, sort_field_idx)
                VALUES (%s, %s, %s, %s, %s, %s, %s) RETURNING *
                """,
                (clean_name, kind, lang, psycopg2.extras.Json(norm_fields), psycopg2.extras.Json(norm_templates),
                 css or "", int(sort_field_idx)),
            )
            row = cur.fetchone()
            revision_id = _log_action(cur, "notetype_create", {"state": None},
                                      {"state": _notetype_state(row), "request": request}, row["id"], client_op_id)
            return {"status": "ok", "duplicate": False, "notetype": _notetype_out(cur, row["id"]),
                    "revision_id": revision_id}
    except _Fail as fail:
        return _err(fail.message, fail.status)


def _field_renames(old: list, new: list) -> dict[str, str]:
    """``{nome antigo: nome novo}``. Trocar de posição não é renomear: o conteúdo acompanha o nome."""
    old_names = [f["name"] for f in old]
    new_names = [f["name"] for f in new]
    renames: dict[str, str] = {}
    for i, name in enumerate(old_names):
        if name in new_names:
            continue
        if new_names[i] in old_names:
            raise _Fail("Não dá para saber qual campo foi renomeado. Renomeie primeiro e reordene depois.")
        renames[name] = new_names[i]
    return renames


def _rename_refs(templates_: list, renames: Mapping[str, str]) -> list[dict]:
    """Trocar ``{{filtro:Antigo}}`` por ``{{filtro:Novo}}`` na frente e no verso."""
    def swap(match: re.Match) -> str:
        inner = match.group(1)
        head, sep, last = inner.rpartition(":")
        mark = ""
        if not sep:  # sem filtro: o marcador de seção (# ^ /) vem colado no nome
            stripped = last.strip()
            mark = stripped[:1] if stripped[:1] in "#^/" else ""
            last = stripped[len(mark):]
        name = last.strip()
        return "{{" + head + sep + mark + renames[name] + "}}" if name in renames else match.group(0)

    return [{**t, "qfmt": safety.TEMPLATE_TOKEN_RE.sub(swap, t["qfmt"]),
             "afmt": safety.TEMPLATE_TOKEN_RE.sub(swap, t.get("afmt", ""))} for t in templates_]


def _renamed_keys(data: Any, renames: Mapping[str, str]) -> Any:
    """Aplicar a troca de nomes aos campos (``fields``) e vínculos de mídia guardados numa revisão."""
    if not isinstance(data, dict):
        return data
    out = dict(data)
    if isinstance(out.get("fields"), dict):
        out["fields"] = {renames.get(k, k): v for k, v in out["fields"].items()}
    if isinstance(out.get("note"), dict):
        out["note"] = _renamed_keys(out["note"], renames)
    if isinstance(out.get("media"), list):
        out["media"] = [[media_id, renames.get(field, field)] for media_id, field in out["media"]]
    return out


def _rewrite_notes(cur: Any, notetype: Mapping[str, Any], renames: Mapping[str, str]) -> None:
    """Migrar as notas (inclusive apagadas) para os nomes/ordem novos dos campos.

    O histórico do Desfazer também é migrado: sem isso, renomear um campo deixaria as ações antigas em
    conflito para sempre.
    """
    cur.execute("SELECT * FROM anki_notes WHERE notetype_id = %s ORDER BY id FOR UPDATE", (notetype["id"],))
    notes = cur.fetchall()
    for note in notes:
        fields = {renames.get(k, k): v for k, v in note["fields"].items()}
        _update_row(cur, "anki_notes", note["id"], {
            "fields": psycopg2.extras.Json(fields), **_derive(notetype, fields, note["kurisu_notes"])})
    if not renames or not notes:
        return
    ids = [n["id"] for n in notes]
    for old, new in renames.items():
        cur.execute("UPDATE anki_note_media SET field_name = %s WHERE note_id = ANY(%s) AND field_name = %s",
                    (new, ids, old))
    cur.execute("SELECT id, before_json, after_json FROM anki_note_revisions WHERE note_id = ANY(%s)", (ids,))
    for row in cur.fetchall():
        cur.execute("UPDATE anki_note_revisions SET before_json = %s, after_json = %s WHERE id = %s",
                    (psycopg2.extras.Json(_renamed_keys(row["before_json"], renames)),
                     psycopg2.extras.Json(_renamed_keys(row["after_json"], renames)), row["id"]))


def _live_notes(cur: Any, notetype_id: int) -> list[dict]:
    """Notas ativas do tipo, já com nota e cards travados (mesma ordem de travas do resto do módulo)."""
    cur.execute("SELECT id FROM anki_decks WHERE id IN (SELECT c.deck_id FROM anki_cards c JOIN anki_notes n"
                " ON n.id = c.note_id WHERE n.notetype_id = %s) ORDER BY id FOR SHARE", (notetype_id,))
    cur.execute("SELECT id FROM anki_notes WHERE notetype_id = %s AND deleted_at IS NULL ORDER BY id", (notetype_id,))
    ids = [r["id"] for r in cur.fetchall()]
    for note_id in ids:
        _lock_note_cards(cur, note_id)
    cur.execute("SELECT * FROM anki_notes WHERE id = ANY(%s) AND deleted_at IS NULL ORDER BY id", (ids,))
    return cur.fetchall()


# Colunas de agendamento zeradas quando a linha de um card removido vira o card de um template novo.
_CARD_SCHEDULE = ("deck_id", "queue", "prev_queue", "buried_until_day", "buried_by_revlog_id", "step_index", "due_at",
                  "interval_days", "stability", "difficulty", "last_review_at", "reps", "lapses", "flag",
                  "legacy_ease", "deleted_at")


def _free_removed_cards(cur: Any, notetype_id: int, note_id: int, ords: set[int]) -> dict[str, dict]:
    """Zerar os cards que a remoção de um template apagou, nas posições que ganharam template de novo.

    Só existe uma linha por nota e posição: ela é reaproveitada como card novo, e o estado anterior é
    devolvido para o Desfazer. Card apagado com a nota ou o baralho não entra.

    Returns:
        ``{card_id: estado anterior}``.
    """
    cur.execute(
        """
        SELECT c.* FROM anki_cards c
         WHERE c.note_id = %s AND c.template_ord = ANY(%s) AND c.deleted_at IS NOT NULL AND EXISTS (
             SELECT 1 FROM anki_note_revisions r
              WHERE r.status = 'applied' AND r.notetype_id = %s AND r.reason = 'notetype_update'
                AND r.applied_at = c.deleted_at
                AND (r.after_json->'removed' @> to_jsonb(c.id) OR jsonb_exists(r.after_json->'freed', c.id::text)))
         ORDER BY c.id
        """,
        (note_id, sorted(ords), notetype_id),
    )
    freed = {}
    for card in cur.fetchall():
        freed[str(card["id"])] = _ser({c: card[c] for c in _CARD_SCHEDULE})
        cur.execute(
            "UPDATE anki_cards SET queue = 'new', prev_queue = NULL, buried_until_day = NULL,"
            " buried_by_revlog_id = NULL, step_index = 0, due_at = NULL, interval_days = 0, stability = NULL,"
            " difficulty = NULL, last_review_at = NULL, reps = 0, lapses = 0, flag = 0, legacy_ease = DEFAULT,"
            " deleted_at = NOW(), updated_at = NOW() WHERE id = %s", (card["id"],))
    return freed


def _sync_cards(cur: Any, old: Mapping[str, Any], new: Mapping[str, Any]) -> tuple[list[int], list[int], dict[str, dict], list[str]]:
    """Criar os cards que os templates passaram a pedir e apagar os dos templates removidos.

    Returns:
        ``(ids criados, ids removidos, estado anterior dos reaproveitados, avisos)``.

    Raises:
        _Fail: Alguma nota ficaria sem nenhum card.
    """
    total = len(new["templates"])
    added = {t["ord"] for t in new["templates"][len(old["templates"]):]}
    created: list[int] = []
    removed: list[int] = []
    freed: dict[str, dict] = {}
    kept_deleted = 0
    for note in _live_notes(cur, new["id"]):
        cards = _note_cards(cur, note["id"])
        if not cards:
            continue  # todos os cards foram apagados pela pessoa: nada volta
        gone = [c["id"] for c in cards if c["template_ord"] >= total]
        if gone:
            if len(gone) == len(cards):
                raise _Fail("Alguma nota ficaria sem nenhum card. Apague essas notas ou mantenha o template.")
            removed += gone
            continue
        pedidos = added | (set(_card_ords(new, note["fields"])) - set(_card_ords(old, note["fields"])))
        mine = _free_removed_cards(cur, new["id"], note["id"], added) if added else {}
        freed.update(mine)
        missing, deleted = _new_ords(cur, note["id"], new, note["fields"], note["fields"], old, [int(i) for i in mine])
        missing = [o for o in missing if o in pedidos]
        kept_deleted += deleted
        if missing:
            had = {c["id"] for c in cards}
            _insert_cards(cur, note["id"], _home(cards[0]), missing)
            created += [c["id"] for c in _note_cards(cur, note["id"]) if c["id"] not in had]
    if removed:
        cur.execute("UPDATE anki_cards SET deleted_at = NOW(), updated_at = NOW() WHERE id = ANY(%s)", (removed,))
    avisos = [f"{kept_deleted} nota(s) têm um card apagado antes, que continua apagado."] if kept_deleted else []
    return created, removed, freed, avisos


@_reject_nul
def update_notetype(notetype_id: int, base_version: str | None = None, client_op_id: str | None = None,
                    **changes: Any) -> dict:
    """Atualizar nome, CSS, idioma, campos ou templates de um tipo de nota.

    Campos só podem ser acrescentados, reordenados ou renomeados (as notas e os templates acompanham).
    Template novo cria os cards nas notas antigas; só os templates do fim podem ser removidos quando há
    notas, e os cards deles são apagados de forma recuperável.

    Args:
        notetype_id: ID do tipo de nota.
        base_version: ``notetype.version`` que o editor tinha; se mudou desde então, ``conflict``.
        client_op_id: UUID do pedido. Repeti-lo devolve o mesmo ``revision_id``.
        **changes: ``name``, ``css``, ``lang``, ``fields``, ``templates``, ``sort_field_idx``.

    Returns:
        ``{"status": "ok", "duplicate", "notetype", "revision_id" (None = nada mudou), "cards_criados",
        "cards_removidos", "avisos"}``, ``conflict`` ou erro.
    """
    unknown = sorted(set(changes) - set(_NOTETYPE_COLUMNS))
    if unknown:
        return _err(f"Campo(s) não permitido(s): {', '.join(unknown)}.")
    request = _fingerprint("notetype_update", notetype_id, changes)
    nothing = {"cards_criados": 0, "cards_removidos": 0, "avisos": []}
    try:
        client_op_id = _valid_op_id(client_op_id)
        with _cursor() as cur:
            log = _find_op(cur, client_op_id, request) if client_op_id is not None else None
            if log:
                return {"status": "ok", "duplicate": True, "notetype": _notetype_out(cur, notetype_id),
                        "revision_id": log["id"], **nothing}
            cur.execute("SELECT * FROM anki_notetypes WHERE id = %s AND deleted_at IS NULL FOR UPDATE", (notetype_id,))
            current = cur.fetchone()
            if not current:
                raise _Fail("Tipo de nota não encontrado.")
            if base_version is not None and base_version != _notetype_version(current):
                raise _Fail("O tipo de nota mudou em outro lugar. Recarregue antes de salvar.", "conflict")
            cur.execute("SELECT EXISTS (SELECT 1 FROM anki_notes WHERE notetype_id = %s) AS has", (notetype_id,))
            has_notes = cur.fetchone()["has"]
            after = _new_notetype_values(current, changes, has_notes)
            renames = after.pop("renames")
            changed = [c for c in _NOTETYPE_COLUMNS if after[c] != current[c]]
            if not changed:
                return {"status": "ok", "duplicate": False, "notetype": _notetype_out(cur, notetype_id),
                        "revision_id": None, **nothing}
            values = {c: psycopg2.extras.Json(after[c]) if c in ("fields", "templates") else after[c] for c in changed}
            row = _update_row(cur, "anki_notetypes", notetype_id, values)
            if renames or "fields" in changed or "sort_field_idx" in changed:
                _rewrite_notes(cur, row, renames)
            created, removed, freed, avisos = [], [], {}, []
            # Revisões feitas depois desta marca são de cards já com o modelo novo.
            cur.execute("SELECT COALESCE(MAX(id), 0) AS m FROM anki_revlog")
            mark = cur.fetchone()["m"]
            if "templates" in changed and row["kind"] == "standard":
                created, removed, freed, avisos = _sync_cards(cur, current, row)
            revision_id = _log_action(
                cur, "notetype_update",
                {"state": _notetype_state(current), "renames": renames},
                {"state": _notetype_state(row), "created": created, "removed": removed, "freed": freed,
                 "revlog_mark": mark, "request": request},
                notetype_id, client_op_id)
            return {"status": "ok", "duplicate": False, "notetype": _notetype_out(cur, notetype_id),
                    "revision_id": revision_id, "cards_criados": len(created), "cards_removidos": len(removed),
                    "avisos": avisos}
    except _Fail as fail:
        return _err(fail.message, fail.status)
    except (ValueError, TypeError) as exc:  # validações de campos, templates e CSS
        return _err(str(exc))


def _new_notetype_values(current: Mapping[str, Any], changes: Mapping[str, Any], has_notes: bool) -> dict:
    """Calcular o tipo de nota pedido (sem gravar), validando tudo.

    Returns:
        As colunas de ``_NOTETYPE_COLUMNS`` mais ``renames``.

    Raises:
        _Fail | ValueError: Mudança não permitida.
    """
    after = {c: current[c] for c in _NOTETYPE_COLUMNS}
    after["renames"] = {}
    if "name" in changes:
        after["name"] = _non_empty(changes["name"], "Dê um nome ao tipo de nota.")
    if "css" in changes:
        after["css"] = str(changes["css"] or "")
        safety.check_css(current["css"], after["css"])
    if "lang" in changes:
        after["lang"] = changes["lang"] or None
    if "fields" in changes:
        fields = _norm_fields(changes["fields"])
        if len(fields) < len(current["fields"]):
            raise _Fail("Remover campos exige proposta com aprovação; aqui só dá para acrescentar ou renomear.")
        renames = _field_renames(current["fields"], fields)
        old_by_name = {renames.get(f["name"], f["name"]): f for f in current["fields"]}
        # Quem manda só o nome não apaga o que o campo já tinha (fixado, direção da escrita...).
        for field, given in zip(fields, changes["fields"]):
            kept = old_by_name.get(field["name"], {})
            sent = given if isinstance(given, Mapping) else {}
            field.update({k: v for k, v in kept.items() if k not in ("ord", "name") and k not in sent})
        after["fields"], after["renames"] = fields, renames
    templates_ = current["templates"]
    if after["renames"]:
        templates_ = _rename_refs(templates_, after["renames"])
    if "templates" in changes:
        sent = changes["templates"]
        new = _norm_templates(sent)
        if has_notes:
            names = [t.get("name") for t in current["templates"]]
            for i, (given, template) in enumerate(zip(sent, new)):
                moved = given.get("ord") not in (None, i) or (
                    template["name"] in names and i < len(names) and names[i] != template["name"]
                    and names.index(template["name"]) != i)
                if moved:
                    raise _Fail("Com notas existentes, os templates não mudam de posição e só os do fim podem "
                                "ser removidos.")
        new = [{**(templates_[i] if i < len(templates_) else {}), **t} for i, t in enumerate(new)]
        templates_ = _rename_refs(new, after["renames"]) if after["renames"] else new
        baseline = _rename_refs(current["templates"], after["renames"]) if after["renames"] else current["templates"]
        _check_new_templates(current["kind"], after["fields"], baseline, templates_)
    after["templates"] = templates_
    if "sort_field_idx" in changes:
        after["sort_field_idx"] = int(changes["sort_field_idx"])
    if not 0 <= after["sort_field_idx"] < len(after["fields"]):
        raise _Fail("O campo de ordenação não existe neste tipo de nota.")
    return after


@_reject_nul
def set_field_sticky(notetype_id: int, field: str, sticky: bool, client_op_id: str | None = None) -> dict:
    """Fixar (ou soltar) um campo: o editor mantém o texto dele ao criar a próxima nota.

    Args:
        notetype_id: ID do tipo de nota.
        field: Nome do campo.
        sticky: ``True`` fixa; ``False`` solta.
        client_op_id: UUID do pedido. Repeti-lo devolve o ``previous`` original sem gravar de novo.

    Returns:
        ``{"status": "ok", "duplicate": bool, "notetype": {...}, "previous": bool}`` (``previous`` serve para
        desfazer), ``status="conflict"`` ou erro.
    """
    request = _fingerprint("sticky", notetype_id, field, bool(sticky))
    try:
        client_op_id = _valid_op_id(client_op_id)
        with _cursor() as cur:
            log = _find_op(cur, client_op_id, request) if client_op_id is not None else None
            cur.execute("SELECT * FROM anki_notetypes WHERE id = %s AND deleted_at IS NULL FOR UPDATE", (notetype_id,))
            row = cur.fetchone()
            if not row:
                return _err("Tipo de nota não encontrado.")
            if log:
                return {"status": "ok", "duplicate": True, "notetype": _ser(row),
                        "previous": log["before_json"]["sticky"]}
            fields = row["fields"]
            target = next((f for f in fields if f["name"] == field), None)
            if target is None:
                return _err("Campo não encontrado.")
            previous = bool(target.get("sticky", False))
            target["sticky"] = bool(sticky)  # só esta chave muda: fonte, tamanho e o resto do campo ficam
            updated = _update_row(cur, "anki_notetypes", notetype_id, {"fields": psycopg2.extras.Json(fields)})
            if client_op_id is not None:
                cur.execute(
                    "INSERT INTO anki_note_revisions (batch_id, notetype_id, actor, reason, before_json, after_json,"
                    " status, applied_at) VALUES (%s::uuid, %s, 'user', 'field_sticky', %s, %s, 'applied', NOW())",
                    (client_op_id, notetype_id, psycopg2.extras.Json({"field": field, "sticky": previous}),
                     psycopg2.extras.Json({"field": field, "sticky": bool(sticky), "request": request})),
                )
            return {"status": "ok", "duplicate": False, "notetype": _ser(updated), "previous": previous}
    except _Fail as fail:
        return _err(fail.message, fail.status)


def delete_notetype(notetype_id: int) -> dict:
    """Apagar (de forma recuperável) um tipo de nota que nenhuma nota usa. Os nativos são protegidos.

    Args:
        notetype_id: ID do tipo de nota.

    Returns:
        ``{"status": "ok", "duplicate": bool, "revision_id": n}`` ou erro.
    """
    with _cursor() as cur:
        cur.execute("SELECT * FROM anki_notetypes WHERE id = %s FOR UPDATE", (notetype_id,))
        row = cur.fetchone()
        if row and row["deleted_at"] is not None:
            cur.execute("SELECT id, reason FROM anki_note_revisions WHERE notetype_id = %s AND note_id IS NULL"
                        " AND status = 'applied' AND starts_with(reason, 'notetype_') ORDER BY id DESC LIMIT 1",
                        (notetype_id,))
            last = cur.fetchone()
            if last and last["reason"] == "notetype_delete":
                return {"status": "ok", "duplicate": True, "revision_id": last["id"]}
        if not row or row["deleted_at"] is not None:
            return _err("Tipo de nota não encontrado.")
        # Os nativos (anki_mid negativo) são recriados pelo schema: apagar geraria um segundo igual.
        if row["anki_mid"] is not None and row["anki_mid"] < 0:
            return _err("Os tipos de nota nativos não podem ser apagados.")
        cur.execute("SELECT COUNT(*) AS n FROM anki_notes WHERE notetype_id = %s AND deleted_at IS NULL", (notetype_id,))
        if cur.fetchone()["n"]:
            return _err("Há notas usando este tipo. Mova ou apague as notas antes.")
        cur.execute("UPDATE anki_notetypes SET deleted_at = NOW(), updated_at = NOW() WHERE id = %s RETURNING *",
                    (notetype_id,))
        revision_id = _log_action(cur, "notetype_delete", {"state": _notetype_state(row)},
                                  {"state": _notetype_state(cur.fetchone())}, notetype_id)
        return {"status": "ok", "duplicate": False, "revision_id": revision_id}


# ── notas ────────────────────────────────────────────────────────────────────────────────────────────────────

_TAG_RE = re.compile(r"<[^>]*>")
_SOUND_RE = re.compile(r"\[sound:[^\]]*\]")
_CLOZE_RE = re.compile(r"\{\{c(\d+)::")


def _strip_html(text: str) -> str:
    """Texto puro de um campo: sem tags, sem ``[sound:...]``, com entidades convertidas."""
    return html.unescape(_SOUND_RE.sub("", _TAG_RE.sub(" ", text or ""))).strip()


def _is_filled(value: str) -> bool:
    """``True`` se o campo tem texto ou mídia (imagem ou áudio), mesmo sem nenhuma palavra."""
    return bool(_strip_html(value) or safety.MEDIA_RE.search(value or ""))


# O que o editor deixa para trás num campo que a pessoa esvaziou: quebras de linha e formatação sem texto.
_LEFTOVER_RE = re.compile(r"<br\s*/?>|</?(?:div|p|span|b|i|u|em|strong|font)\b[^>]*>|&nbsp;", re.IGNORECASE)


def _is_blank(value: str) -> bool:
    """``True`` só se não há nada no campo além de sobras de formatação.

    Mais rígido que ``_is_filled``: vídeo, desenho, moldura ou linha separadora também são conteúdo que a
    melhoria automática não pode substituir.
    """
    return not _LEFTOVER_RE.sub("", value or "").strip()


def _checksum(first_field: str) -> int:
    """Checksum de 32 bits do campo de ordenação (mesma ideia do Anki, usado p/ achar duplicatas)."""
    return int(hashlib.sha1(_strip_html(first_field).encode("utf-8")).hexdigest()[:8], 16)


def _card_ords(notetype: Mapping[str, Any], fields: Mapping[str, str]) -> list[int]:
    """Decide quais cards (posições de template) uma nota deve ter.

    * ``cloze`` / ``image_occlusion``: um card por número de lacuna ``{{cN::...}}`` (``ord = N - 1``).
    * ``standard``: um card por template cuja frente referencia ao menos um campo preenchido.
    """
    if notetype["kind"] in ("cloze", "image_occlusion"):
        found = {n for value in fields.values() for n in _CLOZE_RE.findall(value or "")}
        # O tamanho do texto é conferido antes do int(): números gigantes não podem estourar.
        numbers = {int(n) for n in found if len(n) <= 3}
        return sorted(n - 1 for n in numbers if 1 <= n <= MAX_CLOZE)
    names = {f["name"] for f in notetype["fields"]}
    ords: list[int] = []
    for template in notetype["templates"]:
        referenced: set[str] = set()
        for token in safety.TEMPLATE_TOKEN_RE.findall(template["qfmt"]):
            clean = token.strip().lstrip("#^/")
            referenced.add(clean.split(":")[-1].strip())
        used = referenced & names
        # Sem nenhum campo referenciado (template estático), o card sempre existe.
        if not used or any(_is_filled(fields.get(n, "")) for n in used):
            ords.append(int(template["ord"]))
    return ords


def _check_cloze(notetype: Mapping[str, Any], fields: Mapping[str, str]) -> None:
    """Recusar número de lacuna acima de ``MAX_CLOZE`` (``ValueError``)."""
    if notetype["kind"] == "standard":
        return
    for value in fields.values():
        for number in _CLOZE_RE.findall(value or ""):
            if len(number) > 3 or int(number) > MAX_CLOZE:
                raise ValueError(f"O número da lacuna vai até {MAX_CLOZE}.")


def _derive(notetype: Mapping[str, Any], fields: Mapping[str, str], kurisu_notes: str) -> dict:
    """Campos calculados da nota: texto de ordenação, checksum e texto de busca."""
    ordered = [f["name"] for f in notetype["fields"]]
    sort_name = ordered[notetype["sort_field_idx"]] if notetype["sort_field_idx"] < len(ordered) else ordered[0]
    # Coordenadas de máscara não são texto: ficam fora da ordenação e da busca.
    plain = {n: occlusion.MASK_RE.sub("", fields.get(n, "") or "") for n in ordered}
    sort_value = plain.get(sort_name, "")
    sort_text = _strip_html(sort_value)
    if not sort_text and sort_value != (fields.get(sort_name, "") or ""):
        # Nota de oclusão ordenada pelas máscaras: identifica pelo cabeçalho ou, sem ele, pela imagem.
        images = [i for n in ordered for i in card_templates.list_media(plain[n])["images"]]
        sort_value = next((plain[n] for n in ordered if _strip_html(plain[n])), images[0] if images else "")
        sort_text = _strip_html(sort_value)
    search = " ".join(filter(None, [_strip_html(plain[n]) for n in ordered] + [_strip_html(kurisu_notes)]))
    return {"sort_field": sort_text, "checksum": _checksum(sort_value), "search_text": search}


def _clean_fields(notetype: Mapping[str, Any], fields: Any) -> dict[str, str]:
    """Valida os campos informados contra o tipo de nota e completa os que faltam com texto vazio."""
    if not isinstance(fields, Mapping):
        raise ValueError("Os campos da nota precisam ser um dicionário nome → conteúdo.")
    names = [f["name"] for f in notetype["fields"]]
    unknown = sorted(set(fields) - set(names))
    if unknown:
        raise ValueError(f"Campo(s) inexistente(s) neste tipo de nota: {', '.join(unknown)}.")
    return {n: str(fields.get(n, "") or "") for n in names}


# ── oclusão de imagem ────────────────────────────────────────────────────────────────────────────────────────

# Nome com "Image Occlusion" para o importador reconhecer o tipo depois de exportar.
OCCLUSION_TYPE_NAME = "Image Occlusion (Kurisu)"
_OCCLUSION_QFMT = ('{{#Header}}<div class="io-header">{{Header}}</div>{{/Header}}\n'
                   '<div class="io-masks" hidden>{{cloze:Occlusion}}</div>\n<div class="io-image">{{Image}}</div>')
_OCCLUSION_AFMT = '{{FrontSide}}\n{{#Back Extra}}<div class="io-extra">{{Back Extra}}</div>{{/Back Extra}}'


def _occlusion_names(notetype: Mapping[str, Any]) -> tuple[str, str | None]:
    """Nomes dos campos (máscaras, imagem): o primeiro é o da lacuna no template, como no Anki."""
    names = [f["name"] for f in notetype["fields"]]
    qfmt = notetype["templates"][0]["qfmt"]
    masks = next((n for n in names if f"cloze:{n}}}}}" in qfmt), names[0])
    others = [n for n in names if n != masks]
    # Tipo importado com um campo só não tem onde guardar a imagem: ler não pode falhar por isso.
    return masks, "Image" if "Image" in others else next(iter(others), None)


def _occlusion_of(notetype: Mapping[str, Any], fields: Mapping[str, str]) -> dict:
    """Visão estruturada das máscaras de uma nota (o que o editor e o estudo desenham)."""
    masks_field, image_field = _occlusion_names(notetype)
    images = card_templates.list_media(fields.get(image_field, ""))["images"]
    return {**occlusion.parse(fields.get(masks_field, "")), "image": images[0] if images else None,
            "field": masks_field, "image_field": image_field}


def _occlusion_fields(cur: Any, notetype: Mapping[str, Any], spec: Mapping[str, Any], sent: Any,
                      note_id: int | None) -> dict[str, str]:
    """Traduzir o pedido estruturado ``{mode, masks, image}`` para os campos da nota.

    Raises:
        _Fail: Tipo que não é de oclusão, campo mandado duas vezes, imagem ou máscara inválida.
    """
    if notetype["kind"] != "image_occlusion":
        raise _Fail("Esse tipo de nota não é de oclusão de imagem.")
    masks_field, image_field = _occlusion_names(notetype)
    if image_field is None:
        raise _Fail("O tipo de oclusão precisa de um campo para a imagem.")
    fields = dict(sent or {})
    image = spec.get("image")
    if masks_field in fields or (image and image_field in fields):
        raise _Fail("Mande as máscaras e a imagem só em 'occlusion', não também em 'fields'.")
    if image:
        cur.execute("SELECT 1 FROM anki_media WHERE filename = %s AND kind = 'image'", (image,))
        if not cur.fetchone():
            raise _Fail("Essa imagem não foi enviada. Envie o arquivo antes de criar as máscaras.")
        # Quem lê o ``src`` decodifica %XX: só o "%" que pareceria um código vai como %25.
        src = re.sub(r"%(?=[0-9A-Fa-f]{2})", "%25", image)
        fields[image_field] = f'<img src="{html.escape(src)}">'
    used: list[int] = []
    current = ""
    if note_id is not None:  # inclui os apagados: número usado não é reaproveitado
        cur.execute("SELECT template_ord + 1 AS n FROM anki_cards WHERE note_id = %s", (note_id,))
        used = [r["n"] for r in cur.fetchall()]
        cur.execute("SELECT fields FROM anki_notes WHERE id = %s", (note_id,))
        current = cur.fetchone()["fields"].get(masks_field, "")
    try:
        fields[masks_field] = (occlusion.build(spec.get("masks") or [], spec.get("mode"), used)
                               + occlusion.keep_unreadable(current, spec.get("mode")))
    except (ValueError, TypeError, AttributeError) as exc:
        raise _Fail(str(exc)) from exc
    return fields


def _occlusion_type_id(cur: Any) -> int:
    """ID do tipo de nota de oclusão da Kurisu, criado no primeiro uso."""
    cur.execute("SELECT pg_advisory_xact_lock(789002, hashtext(%s))", (OCCLUSION_TYPE_NAME,))
    cur.execute("SELECT id FROM anki_notetypes WHERE name = %s AND kind = 'image_occlusion' AND deleted_at IS NULL"
                " ORDER BY id LIMIT 1", (OCCLUSION_TYPE_NAME,))
    row = cur.fetchone()
    if row:
        return row["id"]
    fields = _norm_fields(["Occlusion", "Image", "Header", "Back Extra", "Comments"])
    template = _norm_templates([{"name": "Image Occlusion", "qfmt": _OCCLUSION_QFMT, "afmt": _OCCLUSION_AFMT}])
    cur.execute(
        "INSERT INTO anki_notetypes (name, kind, fields, templates, css, sort_field_idx)"
        " VALUES (%s, 'image_occlusion', %s, %s, %s, 0) RETURNING id",
        (OCCLUSION_TYPE_NAME, psycopg2.extras.Json(fields), psycopg2.extras.Json(template),
         ".card { text-align: center; }"),
    )
    return cur.fetchone()["id"]


def _clean_tags(tags: Any) -> list[str]:
    """Normaliza etiquetas: sem espaços internos, sem repetidas, na ordem original."""
    if tags is None:
        return []
    if not isinstance(tags, (list, tuple)):
        raise ValueError("As etiquetas precisam ser uma lista.")
    out: list[str] = []
    for tag in tags:
        text = re.sub(r"\s+", "_", str(tag).strip())
        if text and text not in out:
            out.append(text)
    return out


def _home(card: Mapping[str, Any]) -> int:
    """Baralho de origem do card (o filtrado é só emprestado)."""
    return card.get("orig_deck_id") or card["deck_id"]


def _note_cards(cur: Any, note_id: int) -> list[dict]:
    """Cards ativos de uma nota, em ordem de template."""
    cur.execute("SELECT * FROM anki_cards WHERE note_id = %s AND deleted_at IS NULL ORDER BY template_ord", (note_id,))
    return cur.fetchall()


def _insert_cards(cur: Any, note_id: int, deck_id: int, ords: list[int]) -> None:
    """Cria os cards que ainda não existem para a nota (``ON CONFLICT`` protege contra repetição)."""
    cur.execute("SELECT COALESCE(MAX(due_order), 0) AS m FROM anki_cards WHERE deck_id = %s", (deck_id,))
    order = cur.fetchone()["m"]
    for ord_ in ords:
        order += 1
        cur.execute(
            """
            INSERT INTO anki_cards (note_id, template_ord, deck_id, queue, due_order)
            VALUES (%s, %s, %s, 'new', %s)
            ON CONFLICT (note_id, template_ord)
                DO UPDATE SET deleted_at = NULL, deck_id = EXCLUDED.deck_id, orig_deck_id = NULL, updated_at = NOW()
                WHERE anki_cards.deleted_at IS NOT NULL
            """,
            (note_id, ord_, deck_id, order),
        )


def _new_ords(cur: Any, note_id: int, notetype: Mapping[str, Any], old: Mapping[str, str],
              new: Mapping[str, str], old_notetype: Mapping[str, Any] | None = None,
              free: list[int] | None = None) -> tuple[list[int], bool]:
    """Cards que uma edição deve criar ou trazer de volta: só os que os campos passaram a pedir.

    ``free`` são os cards que a mudança de modelo em andamento acabou de zerar para um template novo.

    ``old_notetype`` é o tipo como era antes, quando foi ele (e não os campos) que mudou.

    Volta o card que um Desfazer (de edição, melhoria ou modelo) removeu, com o mesmo id e histórico. Card
    apagado pela pessoa (nota ou baralho) nunca volta por causa de uma edição.

    Returns:
        ``(posições a criar ou reviver, True se algum card pedido ficou de fora por estar apagado)``.
    """
    pedidos = set(_card_ords(notetype, new))
    # A origem da remoção está no registro: o Desfazer apaga o card e carimba ``reverted_at`` na mesma
    # transação, então os dois instantes são idênticos. Uma exclusão feita pela pessoa nunca coincide.
    cur.execute(
        """
        SELECT c.template_ord,
               c.deleted_at IS NOT NULL AND NOT EXISTS (
                   SELECT 1 FROM anki_note_revisions r
                    WHERE r.reverted_at = c.deleted_at
                      AND (r.note_id = c.note_id
                           OR (r.note_id IS NULL AND r.notetype_id = %s AND starts_with(r.reason, 'notetype_'))
                           OR (r.note_id IS NULL AND starts_with(r.reason, 'bulk_')))
               )
               AND NOT EXISTS (
                   -- Zerado para um template novo e ainda sem uso (a marca é o mesmo instante).
                   SELECT 1 FROM anki_note_revisions f
                    WHERE f.status = 'applied' AND f.notetype_id = %s AND f.reason = 'notetype_update'
                      AND f.applied_at = c.deleted_at AND jsonb_exists(f.after_json->'freed', c.id::text))
               AND NOT c.id = ANY(%s::bigint[]) AS blocked
          FROM anki_cards c WHERE c.note_id = %s
        """,
        (notetype["id"], notetype["id"], free or [], note_id),
    )
    rows = cur.fetchall()
    # Pede card quem passou a ser pedido agora e quem é pedido mas nunca teve linha nenhuma (o tipo de nota
    # ganhou um template depois que a nota foi criada).
    wanted = (pedidos - set(_card_ords(old_notetype or notetype, old))) | (pedidos - {c["template_ord"] for c in rows})
    blocked = {c["template_ord"] for c in rows if c["blocked"]}
    # O ``INSERT`` seguinte ignora os cards vivos e revive os removidos por um Desfazer.
    return sorted(wanted - blocked), bool(wanted & blocked)


def _note_version(note: Mapping[str, Any], cards: list) -> str:
    """Impressão digital do que o editor pode sobrescrever: campos, etiquetas, notas e baralhos.

    Estudar um card não muda a versão, para não gerar conflito falso.
    """
    return _fingerprint(note["fields"], list(note["tags"]), note["kurisu_notes"], sorted({_home(c) for c in cards}))


def _fingerprint(*parts: Any) -> str:
    """Resumo curto e estável de valores JSON (serve para comparar, não para segurança)."""
    text = json.dumps(parts, sort_keys=True, ensure_ascii=False, default=str)
    return hashlib.sha1(text.encode("utf-8")).hexdigest()[:16]


def _full_note(cur: Any, note_id: int) -> dict | None:
    """Nota completa com seus cards, ou ``None``."""
    cur.execute("SELECT * FROM anki_notes WHERE id = %s AND deleted_at IS NULL", (note_id,))
    note = cur.fetchone()
    if not note:
        return None
    note = dict(note)
    note["cards"] = _note_cards(cur, note_id)
    note["version"] = _note_version(note, note["cards"])
    cur.execute("SELECT * FROM anki_notetypes WHERE id = %s", (note["notetype_id"],))
    notetype = cur.fetchone()
    if notetype["kind"] == "image_occlusion":
        note["occlusion"] = _occlusion_of(notetype, note["fields"])
    return _ser(note)


# ── registro das ações do editor (base do Desfazer) ──────────────────────────────────────────────────────────

# Ações que o editor grava em ``anki_note_revisions.reason`` e que sabemos desfazer.
_NOTE_ACTIONS = {"note_create": "create", "note_update": "update", "note_delete": "delete"}


def _note_state(cur: Any, note_id: int) -> dict:
    """Foto serializável da nota e de todos os cards dela (inclusive os apagados)."""
    cur.execute("SELECT fields, tags, kurisu_notes, deleted_at FROM anki_notes WHERE id = %s", (note_id,))
    note = cur.fetchone()
    # ``deck_id`` é sempre o de origem: emprestar a um filtrado não é mudança da nota.
    cur.execute("SELECT id, COALESCE(orig_deck_id, deck_id) AS deck_id, queue, reps, lapses, flag, deleted_at"
                " FROM anki_cards WHERE note_id = %s ORDER BY id",
                (note_id,))
    cards = [{**{k: c[k] for k in ("id", "deck_id", "queue", "reps", "lapses", "flag")},
              "deleted": c["deleted_at"] is not None} for c in cur.fetchall()]
    return {"note": {"fields": note["fields"], "tags": list(note["tags"]), "kurisu_notes": note["kurisu_notes"],
                     "deleted": note["deleted_at"] is not None}, "cards": cards}


def _log_note_action(cur: Any, note_id: int, reason: str, before: dict, op_id: str | None = None,
                     request: str | None = None, actor: str = "user") -> int | None:
    """Grava a ação com o antes e o depois; devolve o ``revision_id`` (``None`` se nada mudou).

    ``op_id`` é o identificador enviado pelo cliente; fica em ``batch_id`` para reconhecer a repetição, e
    ``request`` (impressão do pedido) distingue a repetição de um identificador reaproveitado.
    """
    after = _note_state(cur, note_id)
    if after == before:
        return None
    if request is not None:
        after = {**after, "request": request}
    cur.execute(
        """
        INSERT INTO anki_note_revisions (batch_id, note_id, actor, reason, before_json, after_json, status, applied_at)
        VALUES (COALESCE(%s::uuid, gen_random_uuid()), %s, %s, %s, %s, %s, 'applied', NOW()) RETURNING id
        """,
        (op_id, note_id, actor, reason, psycopg2.extras.Json(before), psycopg2.extras.Json(after)),
    )
    return cur.fetchone()["id"]


def _valid_op_id(value: str | None) -> str | None:
    """Normalizar o ``client_op_id`` (``None`` continua ``None``)."""
    if value is None:
        return None
    try:
        return str(uuid.UUID(str(value)))
    except ValueError:
        raise _Fail("O client_op_id precisa ser um UUID válido.") from None


def _find_op(cur: Any, op_id: str, request: str) -> dict | None:
    """Travar o ``client_op_id`` e devolver a ação que ele já gravou (``None`` se é um pedido novo).

    Não há índice único para o identificador: a trava faz o segundo pedido igual esperar o primeiro.

    Raises:
        _Fail: ``conflict`` quando o identificador volta com outro pedido (não pode sumir com o texto novo).
    """
    cur.execute("SELECT pg_advisory_xact_lock(789002, hashtext(%s))", (op_id,))
    cur.execute("SELECT id, note_id, notetype_id, before_json, after_json FROM anki_note_revisions"
                " WHERE batch_id = %s::uuid ORDER BY id LIMIT 1", (op_id,))
    log = cur.fetchone()
    if log and log["after_json"].get("request") != request:
        raise _Fail("Esse client_op_id já foi usado em outro pedido.", "conflict")
    return log


def _lock_decks(cur: Any, note_id: int, extra: list) -> None:
    """Segurar os baralhos da nota (e os ``extra``) antes de travar nota e cards.

    A ordem baralho → nota → card é a mesma do ``delete_deck``: ele espera a gravação terminar, sem deadlock.
    """
    cur.execute("SELECT id FROM anki_decks WHERE id IN (SELECT deck_id FROM anki_cards WHERE note_id = %s"
                " UNION SELECT orig_deck_id FROM anki_cards WHERE note_id = %s)"
                " OR id = ANY(%s) ORDER BY id FOR SHARE", (note_id, note_id, list(extra)))


def _require_deck(cur: Any, deck_id: int, message: str, status: str = "error") -> None:
    """Confirma (e segura até o fim da transação) que o baralho existe e recebe cards."""
    cur.execute("SELECT 1 FROM anki_decks WHERE id = %s AND deleted_at IS NULL AND NOT is_filtered FOR SHARE", (deck_id,))
    if not cur.fetchone():
        raise _Fail(message, status)


@_reject_nul
def create_note(notetype_id: int | None, fields: dict, deck_id: int, tags: list | None = None, guid: str | None = None,
                source_ref: dict | None = None, kurisu_notes: str = "", client_op_id: str | None = None,
                occlusion_spec: dict | None = None) -> dict:
    """Criar uma nota e os cards que o tipo de nota pede.

    Args:
        notetype_id: Tipo de nota (``None`` só com ``occlusion_spec``: usa o tipo de oclusão da Kurisu).
        fields: ``{nome_do_campo: conteúdo}`` (campos ausentes ficam vazios).
        deck_id: Baralho dos cards.
        tags: Etiquetas.
        guid: Identificador global (importações preservam o original; padrão: aleatório).
        source_ref: De onde veio (ex.: ponte Caderno/Violet), em JSON.
        kurisu_notes: Bloco ``Kurisu Notes`` (explicações/mnemônicos em PT-BR).
        client_op_id: UUID do pedido. Repeti-lo (rede caiu) devolve a mesma nota sem criar outra.
        occlusion_spec: ``{"mode", "masks", "image"}`` de uma nota de oclusão de imagem.

    Returns:
        ``{"status": "ok", "duplicate": bool, "note": {..., "cards": [...]}, "revision_id": n}``
        (``note`` é ``None`` se a repetição chegar depois de a nota ser apagada), ``status="conflict"`` ou erro.
    """
    request = _fingerprint("create", notetype_id, deck_id, fields, tags or [], kurisu_notes or "",
                           *([occlusion_spec] if occlusion_spec is not None else []))
    try:
        client_op_id = _valid_op_id(client_op_id)
    except _Fail as fail:
        return _err(fail.message, fail.status)
    with _cursor() as cur:
        if client_op_id is not None:
            try:
                log = _find_op(cur, client_op_id, request)
            except _Fail as fail:
                return _err(fail.message, fail.status)
            if log:
                return {"status": "ok", "duplicate": True, "note": _full_note(cur, log["note_id"]),
                        "revision_id": log["id"]}
        try:
            if occlusion_spec is not None:
                notetype_id = notetype_id or _occlusion_type_id(cur)
                cur.execute("SELECT * FROM anki_notetypes WHERE id = %s AND deleted_at IS NULL", (notetype_id,))
                notetype = cur.fetchone()
                if not notetype:
                    raise _Fail("Tipo de nota não encontrado.")
                fields = _occlusion_fields(cur, notetype, occlusion_spec, fields, None)
                if not card_templates.list_media(fields.get(_occlusion_names(notetype)[1], ""))["images"]:
                    raise _Fail("Escolha a imagem da oclusão.")
            elif notetype_id is None:
                raise _Fail("Informe o tipo de nota.")
            note_id = _create_note(cur, notetype_id, fields, deck_id, tags, guid, source_ref, kurisu_notes)
            if occlusion_spec is not None:  # liga a imagem à nota (exportação e Check Media)
                media.sync_note_media(cur, note_id, _full_note(cur, note_id)["fields"])
        except _Fail as fail:
            return _err(fail.message, fail.status)
        revision_id = _log_note_action(cur, note_id, "note_create", {"note": None, "cards": []}, client_op_id, request)
        return {"status": "ok", "duplicate": False, "note": _full_note(cur, note_id), "revision_id": revision_id}


def _create_note(cur: Any, notetype_id: int, fields: Any, deck_id: int, tags: Any, guid: str | None,
                 source_ref: dict | None, kurisu_notes: str) -> int:
    """Gravar uma nota e os cards numa transação já aberta; devolve o ``id`` (sem registrar o Desfazer).

    Raises:
        _Fail: Tipo, baralho ou conteúdo inválido.
    """
    cur.execute("SELECT * FROM anki_notetypes WHERE id = %s AND deleted_at IS NULL", (notetype_id,))
    notetype = cur.fetchone()
    if not notetype:
        raise _Fail("Tipo de nota não encontrado.")
    _require_deck(cur, deck_id, "Baralho não encontrado (baralhos filtrados não recebem notas).")
    try:
        clean = _clean_fields(notetype, fields)
        clean_tags = _clean_tags(tags)
        _check_cloze(notetype, clean)
    except ValueError as exc:
        raise _Fail(str(exc)) from exc
    ords = _card_ords(notetype, clean)
    if not ords:
        msg = "Esse tipo de nota precisa de ao menos uma lacuna {{c1::...}}." if notetype["kind"] != "standard" \
            else "Preencha ao menos o campo da frente para gerar um card."
        raise _Fail(msg)
    derived = _derive(notetype, clean, kurisu_notes)
    cur.execute(
        """
        INSERT INTO anki_notes (guid, notetype_id, fields, kurisu_notes, sort_field, checksum, tags, source_ref, search_text)
        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
        ON CONFLICT (guid) DO NOTHING RETURNING id
        """,
        (guid or secrets.token_urlsafe(9), notetype_id, psycopg2.extras.Json(clean), kurisu_notes or "",
         derived["sort_field"], derived["checksum"], clean_tags,
         psycopg2.extras.Json(source_ref) if source_ref is not None else None, derived["search_text"]),
    )
    row = cur.fetchone()
    if not row:
        raise _Fail("Já existe uma nota com esse guid.")
    _insert_cards(cur, row["id"], deck_id, ords)
    return row["id"]


def get_note(note_id: int) -> dict:
    """Ler uma nota com seus cards.

    Args:
        note_id: ID da nota.

    Returns:
        ``{"status": "ok", "note": {..., "cards": [...]}}`` ou erro.
    """
    with _cursor() as cur:
        note = _full_note(cur, note_id)
        return {"status": "ok", "note": note} if note else _err("Nota não encontrada.")


def _subtree_ids(cur: Any, deck_id: int) -> list[int]:
    """IDs do baralho e de todos os descendentes (pelo prefixo do nome ``Pai::``)."""
    cur.execute("SELECT name FROM anki_decks WHERE id = %s AND deleted_at IS NULL", (deck_id,))
    row = cur.fetchone()
    if not row:
        return []
    cur.execute(
        "SELECT id FROM anki_decks WHERE deleted_at IS NULL AND (id = %s OR starts_with(name, %s))",
        (deck_id, row["name"] + "::"),
    )
    return [r["id"] for r in cur.fetchall()]


@_reject_nul
def list_notes(deck_id: int | None = None, tag: str | None = None, q: str | None = None,
               limit: int = 50, offset: int = 0) -> dict:
    """Listar notas com filtro por baralho (inclui filhos), etiqueta e texto.

    Args:
        deck_id: Só notas com card nesse baralho ou nos filhos.
        tag: Só notas com essa etiqueta.
        q: Texto contido na busca (sem diferenciar maiúsculas).
        limit: Máximo por página (1 a 200).
        offset: Quantas pular.

    Returns:
        ``{"status": "ok", "notes": [...], "total": n}``.
    """
    limit = max(1, min(int(limit), 200))
    offset = max(0, int(offset))
    where = ["n.deleted_at IS NULL"]
    params: list[Any] = []
    with _cursor() as cur:
        if deck_id is not None:
            ids = _subtree_ids(cur, deck_id)
            where.append("EXISTS (SELECT 1 FROM anki_cards c WHERE c.note_id = n.id AND c.deleted_at IS NULL AND c.deck_id = ANY(%s))")
            params.append(ids)
        if tag:
            where.append("%s = ANY(n.tags)")
            params.append(tag)
        if q:
            # Escapa % e _ para o texto do usuário valer literalmente dentro do ILIKE.
            where.append("n.search_text ILIKE %s ESCAPE '\\'")
            params.append("%" + q.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%")
        clause = sql.SQL(" AND ").join(sql.SQL(w) for w in where)
        cur.execute(sql.SQL("SELECT COUNT(*) AS n FROM anki_notes n WHERE {}").format(clause), params)
        total = cur.fetchone()["n"]
        cur.execute(
            sql.SQL("SELECT n.* FROM anki_notes n WHERE {} ORDER BY n.id LIMIT %s OFFSET %s").format(clause),
            [*params, limit, offset],
        )
        return {"status": "ok", "notes": _ser(cur.fetchall()), "total": total}


@_reject_nul
def update_note(note_id: int, fields: dict | None = None, tags: list | None = None,
                kurisu_notes: str | None = None, deck_id: int | None = None, base_version: str | None = None,
                client_op_id: str | None = None, actor: str = "user", occlusion_spec: dict | None = None) -> dict:
    """Atualizar campos, etiquetas, ``Kurisu Notes`` ou baralho de uma nota (e criar cards novos se couber).

    Args:
        note_id: ID da nota.
        fields: Campos a trocar (os não citados ficam como estão).
        tags: Nova lista completa de etiquetas.
        kurisu_notes: Novo bloco ``Kurisu Notes``.
        deck_id: Move todos os cards da nota para este baralho.
        base_version: ``note.version`` que o editor tinha; se a nota mudou desde então, ``conflict``.
        client_op_id: UUID do pedido. Repeti-lo devolve o mesmo ``revision_id`` sem gravar de novo.
        actor: Quem gravou (``user`` no editor, ``agent`` nas tools MCP).
        occlusion_spec: ``{"mode", "masks", "image"}``; máscara removida apaga (recuperável) o card dela.

    Returns:
        ``{"status": "ok", "duplicate": bool, "note": {...}, "revision_id": n | None, "avisos": [...]}``
        (``revision_id`` ``None`` = nada mudou; ``avisos`` conta card apagado que não voltou),
        ``status="conflict"`` ou erro.
    """
    request = _fingerprint("update", note_id, fields, tags, kurisu_notes, deck_id,
                           *([occlusion_spec] if occlusion_spec is not None else []))
    try:
        client_op_id = _valid_op_id(client_op_id)
        with _cursor() as cur:
            if client_op_id is not None:
                log = _find_op(cur, client_op_id, request)
                if log:
                    return {"status": "ok", "duplicate": True, "note": _full_note(cur, note_id),
                            "revision_id": log["id"], "avisos": []}
            _lock_decks(cur, note_id, [deck_id] if deck_id is not None else [])
            _lock_note_cards(cur, note_id)  # nota → cards, a mesma ordem da revisão e do Desfazer
            cur.execute("SELECT * FROM anki_notes WHERE id = %s AND deleted_at IS NULL", (note_id,))
            note = cur.fetchone()
            if not note:
                raise _Fail("Nota não encontrada.")
            if base_version is not None and base_version != _note_version(note, _note_cards(cur, note_id)):
                raise _Fail("A nota mudou em outro lugar. Recarregue antes de salvar.", "conflict")
            cur.execute("SELECT * FROM anki_notetypes WHERE id = %s", (note["notetype_id"],))
            notetype = cur.fetchone()
            if occlusion_spec is not None:
                fields = _occlusion_fields(cur, notetype, occlusion_spec, fields, note_id)
            try:
                merged = _clean_fields(notetype, {**note["fields"], **(fields or {})})
                new_tags = _clean_tags(tags) if tags is not None else None
                if fields:
                    _check_cloze(notetype, merged)
            except ValueError as exc:
                raise _Fail(str(exc)) from exc
            if deck_id is not None:
                _require_deck(cur, deck_id, "Baralho não encontrado (baralhos filtrados não recebem notas).")
            if fields and merged != note["fields"]:
                had = set(_card_ords(notetype, note["fields"]))
                keeps = set(_card_ords(notetype, merged))
                # No tipo comum cada card tem a sua frente; no cloze basta sobrar uma lacuna.
                if had and (not keeps or (notetype["kind"] == "standard" and not had <= keeps)):
                    raise _Fail("Um card ficaria com a frente vazia. Preencha o campo ou apague a nota.")
            before = _note_state(cur, note_id)
            notes_text = note["kurisu_notes"] if kurisu_notes is None else kurisu_notes
            derived = _derive(notetype, merged, notes_text)
            values: dict[str, Any] = {
                "fields": psycopg2.extras.Json(merged), "kurisu_notes": notes_text,
                "sort_field": derived["sort_field"], "checksum": derived["checksum"], "search_text": derived["search_text"],
            }
            if new_tags is not None:
                values["tags"] = new_tags
            _update_row(cur, "anki_notes", note_id, values)
            existing = _note_cards(cur, note_id)
            if deck_id is not None:
                cur.execute("UPDATE anki_cards SET deck_id = %s, orig_deck_id = NULL, updated_at = NOW()"
                            " WHERE note_id = %s AND deleted_at IS NULL AND COALESCE(orig_deck_id, deck_id) <> %s",
                            (deck_id, note_id, deck_id))
            target = deck_id if deck_id is not None else (_home(existing[0]) if existing else None)
            avisos: list[str] = []
            if target is not None:
                missing, deleted = _new_ords(cur, note_id, notetype, note["fields"], merged)
                if notetype["kind"] == "image_occlusion" and merged != note["fields"]:
                    if deleted:  # a máscara ficaria sem card: melhor recusar do que gravar pela metade
                        raise _Fail("Esse número de máscara é de um card apagado. Mande a máscara nova sem 'ord'.",
                                    "conflict")
                    # Card sem máscara não tem o que perguntar. Só apaga (recuperável) o que a edição tirou.
                    gone = set(_card_ords(notetype, note["fields"])) - set(_card_ords(notetype, merged))
                    cur.execute("UPDATE anki_cards SET deleted_at = NOW(), updated_at = NOW()"
                                " WHERE note_id = %s AND deleted_at IS NULL AND template_ord = ANY(%s::int[])",
                                (note_id, sorted(gone)))
                    media.sync_note_media(cur, note_id, merged)
                if missing:
                    _insert_cards(cur, note_id, target, missing)
                if deleted:
                    avisos.append("Um card desta nota foi apagado antes e continua apagado.")
            revision_id = _log_note_action(cur, note_id, "note_update", before, client_op_id, request, actor)
            return {"status": "ok", "duplicate": False, "note": _full_note(cur, note_id), "revision_id": revision_id,
                    "avisos": avisos}
    except _Fail as fail:
        return _err(fail.message, fail.status)


def delete_note(note_id: int) -> dict:
    """Apagar uma nota e seus cards (recuperável: ``deleted_at``; o histórico de revisões fica).

    Args:
        note_id: ID da nota.

    Returns:
        ``{"status": "ok", "duplicate": bool, "note_id": n, "cards": m, "revision_id": r}`` ou erro. Apagar de
        novo, enquanto a exclusão for a última ação da nota, devolve o mesmo resultado com ``duplicate=True``.
    """
    with _cursor() as cur:
        _lock_note_cards(cur, note_id)
        cur.execute("SELECT 1 FROM anki_notes WHERE id = %s AND deleted_at IS NULL", (note_id,))
        if not cur.fetchone():
            # Já apagada: se foi a última ação, o cliente perdeu a resposta e precisa do revision_id de volta.
            cur.execute("SELECT id, reason, before_json, after_json FROM anki_note_revisions"
                        " WHERE note_id = %s AND status = 'applied' ORDER BY id DESC LIMIT 1", (note_id,))
            last = cur.fetchone()
            if not last or last["reason"] != "note_delete":
                return _err("Nota não encontrada.")
            alive = sum(not c["deleted"] for c in last["before_json"]["cards"])
            return {"status": "ok", "duplicate": True, "note_id": note_id, "cards": alive, "revision_id": last["id"]}
        before = _note_state(cur, note_id)
        cur.execute("UPDATE anki_notes SET deleted_at = NOW(), updated_at = NOW() WHERE id = %s", (note_id,))
        cur.execute("UPDATE anki_cards SET deleted_at = NOW(), updated_at = NOW() WHERE note_id = %s AND deleted_at IS NULL", (note_id,))
        cards = cur.rowcount
        revision_id = _log_note_action(cur, note_id, "note_delete", before)
        return {"status": "ok", "duplicate": False, "note_id": note_id, "cards": cards, "revision_id": revision_id}


def undo_note_action(revision_id: int) -> dict:
    """Desfazer exatamente uma ação do editor (criar, editar ou apagar uma nota).

    Só age se a nota ainda está como a ação a deixou e não houve ação mais nova sobre ela. Repetir o
    pedido (rede caiu) responde ``duplicate=True`` sem alterar nada. Nada é apagado de verdade: o
    ``guid``, os cards e o histórico de revisões continuam no banco.

    Args:
        revision_id: O ``revision_id`` devolvido por ``create_note``, ``update_note`` ou ``delete_note``.

    Returns:
        ``{"status": "ok", "duplicate": bool, "revision_id", "note_id", "action", "note"}`` (``note`` é
        ``None`` quando ela fica apagada), ``status="conflict"`` ou erro.
    """
    try:
        with _cursor() as cur:
            cur.execute("SELECT note_id, before_json FROM anki_note_revisions WHERE id = %s AND reason = ANY(%s)",
                        (revision_id, list(_NOTE_ACTIONS)))
            probe = cur.fetchone()
            if not probe:
                raise _Fail("Ação não encontrada.")
            note_id = probe["note_id"]
            _lock_decks(cur, note_id, [c["deck_id"] for c in probe["before_json"]["cards"]])
            _lock_note_cards(cur, note_id)
            # Relida já com o lock: um segundo pedido igual enxerga o que o primeiro acabou de gravar.
            cur.execute("SELECT * FROM anki_note_revisions WHERE id = %s FOR UPDATE", (revision_id,))
            log = cur.fetchone()
            action = _NOTE_ACTIONS[log["reason"]]
            result = {"status": "ok", "duplicate": log["status"] == "reverted", "revision_id": revision_id,
                      "note_id": note_id, "action": action}
            if not result["duplicate"]:
                _revert_note_action(cur, log)
            return {**result, "note": _full_note(cur, note_id)}
    except _Fail as fail:
        return _err(fail.message, fail.status)


def _revert_note_action(cur: Any, log: Mapping[str, Any]) -> None:
    """Conferir se é seguro e devolver a nota (já travada) ao estado anterior à ação."""
    note_id, before, after = log["note_id"], log["before_json"], log["after_json"]
    changed = "A nota mudou depois dessa ação; não é seguro desfazer."
    current = _note_state(cur, note_id)
    now_cards = {c["id"]: c for c in current["cards"]}
    old_cards = {c["id"]: c for c in before["cards"]}
    new_cards = {c["id"]: c for c in after["cards"]}
    cur.execute("SELECT 1 FROM anki_note_revisions WHERE note_id = %s AND id > %s AND status = 'applied' LIMIT 1",
                (note_id, log["id"]))
    if cur.fetchone() or current["note"] != after["note"]:
        raise _Fail(changed, "conflict")
    # Card que entrou depois e já saiu (template criado e desfeito) não impede desfazer a criação.
    ativos = {i for i, c in now_cards.items() if not c["deleted"] or i in new_cards}
    if before["note"] is None and ativos != set(new_cards):
        raise _Fail(changed, "conflict")

    cur.execute("SELECT t.kind, jsonb_array_length(t.templates) AS n FROM anki_notes a"
                " JOIN anki_notetypes t ON t.id = a.notetype_id WHERE a.id = %s", (note_id,))
    tipo = cur.fetchone()
    voltam = [i for i, c in old_cards.items() if not c["deleted"] and (i not in now_cards or now_cards[i]["deleted"])]
    if tipo["kind"] == "standard" and voltam:
        cur.execute("SELECT 1 FROM anki_cards WHERE id = ANY(%s) AND template_ord >= %s", (voltam, tipo["n"]))
        if cur.fetchone():
            raise _Fail("O tipo de nota perdeu o template desse card; desfaça a mudança do tipo antes.", "conflict")

    restore: list[tuple[int, int, bool]] = []  # (card, baralho, fica apagado?)
    for card_id, done in new_cards.items():
        old = old_cards.get(card_id)
        if old == done:
            continue
        found = now_cards.get(card_id)
        if found is None:
            raise _Fail(changed, "conflict")
        if old is None or old["deleted"] != done["deleted"]:
            # O card vai sumir ou voltar: precisa estar intacto (ex.: não pode ter sido estudado).
            if found != done:
                raise _Fail(changed, "conflict")
        elif (found["deck_id"], found["deleted"]) != (done["deck_id"], done["deleted"]):
            raise _Fail(changed, "conflict")  # só o baralho mudou: estudar depois não impede
        restore.append((card_id, (old or done)["deck_id"], old["deleted"] if old else True))

    for card_id, deck_id, deleted in restore:
        if not deleted:
            _require_deck(cur, deck_id, "O baralho desses cards foi apagado; não é possível desfazer.", "conflict")
        cur.execute("UPDATE anki_cards SET deck_id = %s, orig_deck_id = NULL,"
                    " deleted_at = CASE WHEN %s THEN COALESCE(deleted_at, NOW()) END, updated_at = NOW() WHERE id = %s",
                    (deck_id, deleted, card_id))

    if before["note"] is None:
        cur.execute("UPDATE anki_notes SET deleted_at = NOW(), updated_at = NOW() WHERE id = %s", (note_id,))
    else:
        cur.execute("SELECT t.* FROM anki_notes n JOIN anki_notetypes t ON t.id = n.notetype_id WHERE n.id = %s", (note_id,))
        notetype = cur.fetchone()
        if notetype["deleted_at"] is not None:
            raise _Fail("O tipo desta nota foi apagado; não é possível desfazer.", "conflict")
        old_note = before["note"]
        derived = _derive(notetype, old_note["fields"], old_note["kurisu_notes"])
        _update_row(cur, "anki_notes", note_id, {
            "fields": psycopg2.extras.Json(old_note["fields"]), "tags": old_note["tags"],
            "kurisu_notes": old_note["kurisu_notes"], "deleted_at": None, **derived,
        })
        if notetype["kind"] == "image_occlusion":  # a imagem voltou: religa o arquivo à nota
            media.sync_note_media(cur, note_id, old_note["fields"])
    cur.execute("UPDATE anki_note_revisions SET status = 'reverted', reverted_at = NOW() WHERE id = %s", (log["id"],))


@_reject_nul
def find_duplicates(notetype_id: int, fields: dict, exclude_note_id: int | None = None) -> dict:
    """Achar notas do mesmo tipo com o mesmo campo de ordenação (aviso antes de salvar; nada é gravado).

    Args:
        notetype_id: Tipo de nota.
        fields: Campos como estão no editor.
        exclude_note_id: A própria nota, quando se está editando.

    Returns:
        ``{"status": "ok", "duplicates": [{"note_id", "sort_field", "deck_ids", "deck_names"}]}`` (até 5).
    """
    with _cursor() as cur:
        cur.execute("SELECT * FROM anki_notetypes WHERE id = %s AND deleted_at IS NULL", (notetype_id,))
        notetype = cur.fetchone()
        if not notetype:
            return _err("Tipo de nota não encontrado.")
        try:
            derived = _derive(notetype, _clean_fields(notetype, fields), "")
        except ValueError as exc:
            return _err(str(exc))
        if not derived["sort_field"]:
            return {"status": "ok", "duplicates": []}
        cur.execute(
            """
            SELECT n.id AS note_id, n.sort_field,
                   COALESCE(array_agg(DISTINCT d.id) FILTER (WHERE d.id IS NOT NULL), '{}') AS deck_ids,
                   COALESCE(array_agg(DISTINCT d.name) FILTER (WHERE d.id IS NOT NULL), '{}') AS deck_names
              FROM anki_notes n
              LEFT JOIN anki_cards c ON c.note_id = n.id AND c.deleted_at IS NULL
              LEFT JOIN anki_decks d ON d.id = c.deck_id
             WHERE n.notetype_id = %s AND n.checksum = %s AND n.sort_field = %s AND n.deleted_at IS NULL
               AND n.id IS DISTINCT FROM %s
             GROUP BY n.id ORDER BY n.id LIMIT 5
            """,
            (notetype_id, derived["checksum"], derived["sort_field"], exclude_note_id),
        )
        return {"status": "ok", "duplicates": _ser(cur.fetchall())}


# ── cards (operações diretas) ────────────────────────────────────────────────────────────────────────────────


def get_card(card_id: int) -> dict:
    """Ler um card (com os campos da nota).

    Args:
        card_id: ID do card.

    Returns:
        ``{"status": "ok", "card": {...}}`` ou erro.
    """
    with _cursor() as cur:
        cur.execute(
            """
            SELECT c.*, n.fields AS note_fields, n.tags AS note_tags, n.notetype_id, n.kurisu_notes
              FROM anki_cards c JOIN anki_notes n ON n.id = c.note_id
             WHERE c.id = %s AND c.deleted_at IS NULL
            """,
            (card_id,),
        )
        row = cur.fetchone()
        if not row:
            return _err("Card não encontrado.")
        card = _ser(row)
        cur.execute("SELECT * FROM anki_notetypes WHERE id = %s", (row["notetype_id"],))
        notetype = cur.fetchone()
        if notetype["kind"] == "image_occlusion":
            card["occlusion"] = _occlusion_of(notetype, row["note_fields"])
        return {"status": "ok", "card": card}


def list_cards(deck_id: int | None = None, queue: str | None = None, limit: int = 100, offset: int = 0) -> dict:
    """Listar cards por baralho (com filhos) e/ou fila.

    Args:
        deck_id: Baralho (inclui descendentes).
        queue: Uma das filas válidas (``new``, ``learn``, ``review``...).
        limit: Máximo por página (1 a 500).
        offset: Quantos pular.

    Returns:
        ``{"status": "ok", "cards": [...], "total": n}``.
    """
    if queue is not None and queue not in ("new", "learn", "review", "day_learn", "suspended", "user_buried", "sched_buried"):
        return _err("Fila inválida.")
    limit = max(1, min(int(limit), 500))
    offset = max(0, int(offset))
    where = ["deleted_at IS NULL"]
    params: list[Any] = []
    with _cursor() as cur:
        if deck_id is not None:
            where.append("deck_id = ANY(%s)")
            params.append(_subtree_ids(cur, deck_id))
        if queue:
            where.append("queue = %s")
            params.append(queue)
        clause = sql.SQL(" AND ").join(sql.SQL(w) for w in where)
        cur.execute(sql.SQL("SELECT COUNT(*) AS n FROM anki_cards WHERE {}").format(clause), params)
        total = cur.fetchone()["n"]
        cur.execute(
            sql.SQL("SELECT * FROM anki_cards WHERE {} ORDER BY id LIMIT %s OFFSET %s").format(clause),
            [*params, limit, offset],
        )
        return {"status": "ok", "cards": _ser(cur.fetchall()), "total": total}


def _suspend_values(card: Mapping[str, Any], suspended: bool, today: date | None = None) -> dict:
    """Colunas a mudar para suspender/reativar um card (``{}`` se ele já está no estado pedido).

    Suspender um card enterrado não apaga o enterro, para o Desfazer (reativar) devolvê-lo como estava:
    ``buried_until_day`` e ``buried_by_revlog_id`` ficam intactos e ``prev_queue`` guarda o tipo de enterro
    junto da fila original (ex.: ``"sched_buried:review"``). Se o prazo do enterro vencer enquanto isso, a
    próxima fila o solta normalmente (ver :func:`_unbury`).

    Com ``today`` (ações em lote), um enterro já vencido volta direto à fila original. Se ele voltasse enterrado, a
    próxima fila mudaria o card de novo e o Desfazer do lote inteiro seria recusado.
    """
    if suspended and card["queue"] in ("user_buried", "sched_buried"):
        return {"queue": "suspended", "prev_queue": f"{card['queue']}:{card['prev_queue'] or 'new'}"}
    if suspended and card["queue"] != "suspended":
        return {"queue": "suspended", "prev_queue": card["queue"]}
    if not suspended and card["queue"] == "suspended":
        buried, sep, original = (card["prev_queue"] or "").partition(":")
        if sep:
            until = card["buried_until_day"] if today else None
            # Mesma regra de _unbury: o enterro de irmãos vale até o dia marcado; o manual, até o fim dele.
            if today and (until is None or until < today or (buried == "sched_buried" and until == today)):
                return {"queue": original, "prev_queue": None, "buried_until_day": None, "buried_by_revlog_id": None}
            return {"queue": buried, "prev_queue": original}
        return {"queue": card["prev_queue"] or "new", "prev_queue": None}
    return {}


def _bury_values(card: Mapping[str, Any], buried: bool, until: date | None = None) -> dict:
    """Colunas a mudar para enterrar/desenterrar um card (``{}`` se não há o que mudar).

    ``until`` é o dia de estudo do enterro manual: ele vale até a virada seguinte (ver :func:`_unbury`).
    """
    if buried and card["queue"] in _ANSWERABLE:
        return {"queue": "user_buried", "prev_queue": card["queue"], "buried_until_day": until}
    if not buried and card["queue"] in ("user_buried", "sched_buried"):
        return {"queue": card["prev_queue"] or "new", "prev_queue": None, "buried_until_day": None,
                "buried_by_revlog_id": None}
    return {}


def _study_day_now(cur: Any, now: datetime | None) -> date:
    """Dia de estudo de agora, com a hora de virada configurada em ``anki_config``."""
    return sch.study_day(_now(now), _config(cur)["rollover_hour"])


def suspend_card(card_id: int, suspended: bool = True) -> dict:
    """Suspender um card (ele sai da fila) ou reativá-lo.

    Args:
        card_id: ID do card.
        suspended: ``True`` suspende; ``False`` volta para a fila de origem.

    Returns:
        ``{"status": "ok", "card": {...}}`` ou erro.
    """
    with _cursor() as cur:
        cur.execute("SELECT queue, prev_queue FROM anki_cards WHERE id = %s AND deleted_at IS NULL FOR UPDATE", (card_id,))
        card = cur.fetchone()
        if not card:
            return _err("Card não encontrado.")
        row = _update_row(cur, "anki_cards", card_id, _suspend_values(card, suspended))
        return {"status": "ok", "card": _ser(row)}


def bury_card(card_id: int, buried: bool = True, now: datetime | None = None) -> dict:
    """Enterrar um card até a próxima virada do dia (ou desenterrar).

    Args:
        card_id: ID do card.
        buried: ``True`` enterra; ``False`` devolve à fila.
        now: Instante de referência (define o dia de estudo do enterro).

    Returns:
        ``{"status": "ok", "card": {...}}`` ou erro.
    """
    with _cursor() as cur:
        cur.execute("SELECT queue, prev_queue FROM anki_cards WHERE id = %s AND deleted_at IS NULL FOR UPDATE", (card_id,))
        card = cur.fetchone()
        if not card:
            return _err("Card não encontrado.")
        row = _update_row(cur, "anki_cards", card_id, _bury_values(card, buried, _study_day_now(cur, now)))
        return {"status": "ok", "card": _ser(row)}


def _apply_to_note(note_id: int, rule: Any, flag: bool, now: datetime | None = None) -> dict:
    """Aplica ``rule(card, flag[, dia])`` a todos os cards ativos da nota, numa transação, com a nota e os cards travados."""
    with _cursor() as cur:
        day = _study_day_now(cur, now) if rule is _bury_values else None
        cur.execute("SELECT id FROM anki_notes WHERE id = %s AND deleted_at IS NULL FOR UPDATE", (note_id,))
        if not cur.fetchone():
            return _err("Nota não encontrada.")
        cur.execute("SELECT * FROM anki_cards WHERE note_id = %s AND deleted_at IS NULL ORDER BY id FOR UPDATE", (note_id,))
        affected: list[int] = []
        for card in cur.fetchall():
            values = rule(card, flag, day) if rule is _bury_values else rule(card, flag)
            if values:
                _update_row(cur, "anki_cards", card["id"], values)
                affected.append(card["id"])
        return {"status": "ok", "note_id": note_id, "affected_card_ids": affected}


def suspend_note(note_id: int, suspended: bool = True) -> dict:
    """Suspender (ou reativar) todos os cards ativos de uma nota, preservando ``prev_queue``.

    Args:
        note_id: ID da nota.
        suspended: ``True`` suspende; ``False`` devolve cada card à fila de origem.

    Returns:
        ``{"status": "ok", "note_id", "affected_card_ids": [...]}`` (só os cards que mudaram) ou erro.
    """
    return _apply_to_note(note_id, _suspend_values, suspended)


def bury_note(note_id: int, buried: bool = True, now: datetime | None = None) -> dict:
    """Enterrar (ou desenterrar) todos os cards ativos de uma nota até a próxima virada do dia.

    Args:
        note_id: ID da nota.
        buried: ``True`` enterra; ``False`` devolve à fila de origem.
        now: Instante de referência (define o dia de estudo do enterro).

    Returns:
        ``{"status": "ok", "note_id", "affected_card_ids": [...]}`` (só os cards que mudaram) ou erro.
    """
    return _apply_to_note(note_id, _bury_values, buried, now=now)


def set_card_flag(card_id: int, flag: int) -> dict:
    """Definir a bandeira de cor do card (0 = nenhuma, 1 a 7 = cores).

    Args:
        card_id: ID do card.
        flag: Número de 0 a 7.

    Returns:
        ``{"status": "ok", "card": {...}}`` ou erro.
    """
    try:
        value = _int_between(flag, 0, 7, "A bandeira precisa ser um número de 0 a 7.")
    except ValueError as exc:
        return _err(str(exc))
    with _cursor() as cur:
        row = _update_row(cur, "anki_cards", card_id, {"flag": value})
        return {"status": "ok", "card": _ser(row)} if row else _err("Card não encontrado.")


def move_card(card_id: int, deck_id: int) -> dict:
    """Mover um card para outro baralho.

    Args:
        card_id: ID do card.
        deck_id: Baralho de destino.

    Returns:
        ``{"status": "ok", "card": {...}}`` ou erro.
    """
    with _cursor() as cur:
        cur.execute("SELECT 1 FROM anki_decks WHERE id = %s AND deleted_at IS NULL AND NOT is_filtered FOR SHARE",
                    (deck_id,))
        if not cur.fetchone():
            return _err("Baralho de destino não encontrado.")
        row = _update_row(cur, "anki_cards", card_id, {"deck_id": deck_id, "orig_deck_id": None})
        return {"status": "ok", "card": _ser(row)} if row else _err("Card não encontrado.")


# ── fila de estudo ───────────────────────────────────────────────────────────────────────────────────────────


def _load_decks(cur: Any) -> dict[int, sch.DeckNode]:
    """Carrega todos os baralhos ativos como nós do scheduler, já com o preset resolvido."""
    cur.execute(
        """
        SELECT d.id AS deck_id, d.parent_id, d.today_new_override, d.today_rev_override, d.override_date,
               d.name AS deck_full_name, p.*
          FROM anki_decks d JOIN anki_deck_presets p ON p.id = d.preset_id
         WHERE d.deleted_at IS NULL
        """
    )
    nodes: dict[int, sch.DeckNode] = {}
    for row in cur.fetchall():
        nodes[row["deck_id"]] = sch.DeckNode(
            id=row["deck_id"], parent_id=row["parent_id"], preset=sch.PresetConfig.from_row(row),
            today_new_override=row["today_new_override"], today_rev_override=row["today_rev_override"],
            override_date=row["override_date"], name=row["deck_full_name"], autoplay_audio=bool(row["autoplay_audio"]),
        )
    return nodes


def _studied_today(cur: Any, start: datetime, end: datetime) -> dict[int, sch.StudiedToday]:
    """Conta, por baralho, os novos introduzidos e as revisões feitas na janela do dia de estudo."""
    cur.execute(
        """
        SELECT r.deck_id,
               COUNT(DISTINCT r.card_id) FILTER (
                   WHERE NOT EXISTS (SELECT 1 FROM anki_revlog p
                                      WHERE p.card_id = r.card_id AND p.undone_at IS NULL AND p.reviewed_at < %(start)s)
               ) AS new_done,
               COUNT(*) FILTER (WHERE r.review_type = 'review') AS reviews_done
          FROM anki_revlog r
         WHERE r.undone_at IS NULL AND r.reviewed_at >= %(start)s AND r.reviewed_at < %(end)s
         GROUP BY r.deck_id
        """,
        {"start": start, "end": end},
    )
    return {r["deck_id"]: sch.StudiedToday(new=r["new_done"], reviews=r["reviews_done"]) for r in cur.fetchall()}


def _today_counts(cur: Any, moment: datetime, rollover: int) -> tuple[dict[int, int], int]:
    """Quantos cards há para hoje em cada baralho (com os filhos) e no total, dentro dos limites do dia."""
    today = sch.study_day(moment, rollover)
    start, end = sch.study_day_start(today, rollover), sch.next_rollover(moment, rollover)
    # Um enterro que já venceu só é desfeito quando a fila abre (ver _unbury); aqui o card já conta na fila de origem.
    cur.execute(
        """
        SELECT deck_id,
               COUNT(*) FILTER (WHERE q = 'new')                                        AS new,
               COUNT(*) FILTER (WHERE q IN ('learn', 'day_learn') AND due_at < %(end)s) AS learn,
               COUNT(*) FILTER (WHERE q = 'review' AND due_at < %(end)s)                AS review,
               COUNT(*) FILTER (WHERE q IN ('new', 'day_learn', 'review') OR (q = 'learn' AND due_at < %(end)s)) AS whole
          FROM (SELECT deck_id, due_at,
                       CASE WHEN (queue = 'sched_buried' AND (buried_until_day IS NULL OR buried_until_day <= %(today)s))
                              OR (queue = 'user_buried' AND (buried_until_day IS NULL OR buried_until_day < %(today)s))
                            THEN COALESCE(prev_queue, 'new') ELSE queue END AS q
                  FROM anki_cards WHERE deleted_at IS NULL) c
         GROUP BY deck_id
        """,
        {"end": end, "today": today},
    )
    rows = {r["deck_id"]: r for r in cur.fetchall()}
    decks = _load_decks(cur)
    new_left, rev_left = sch.remaining_budgets(decks, _studied_today(cur, start, end), today)
    waiting = {d: (r["new"], r["learn"], r["review"]) for d, r in rows.items()}
    counts = sch.today_counts(decks, new_left, rev_left, waiting)
    total = sum(counts[d] for d, node in decks.items() if node.parent_id is None)
    # Estudando o próprio baralho filtrado valem todos os cards dele, sem limite nem data (igual a get_queue).
    cur.execute("SELECT id FROM anki_decks WHERE is_filtered AND deleted_at IS NULL")
    counts.update({r["id"]: rows[r["id"]]["whole"] if r["id"] in rows else 0 for r in cur.fetchall()})
    return counts, total


def _unbury(cur: Any, today: date) -> int:
    """Devolve à fila os cards enterrados cujo enterro já terminou (virada do dia de estudo).

    ``sched_buried`` (irmãos) vale até ``buried_until_day``; ``user_buried`` (manual) foi gravado com o dia de estudo do
    enterro e expira quando esse dia fica para trás. Sem data (linhas antigas), o enterro também expira.
    """
    cur.execute(
        """
        UPDATE anki_cards
           SET queue = COALESCE(prev_queue, 'new'), prev_queue = NULL, buried_until_day = NULL, buried_by_revlog_id = NULL,
               updated_at = NOW()
         WHERE deleted_at IS NULL AND (
                (queue = 'sched_buried' AND (buried_until_day IS NULL OR buried_until_day <= %s))
             OR (queue = 'user_buried' AND (buried_until_day IS NULL OR buried_until_day < %s)))
        """,
        (today, today),
    )
    return cur.rowcount


def _count_new(cur: Any, ids: list[int]) -> list[dict]:
    """Quantos cards novos ativos cada baralho tem (limite máximo para alargar a leitura)."""
    cur.execute(
        "SELECT deck_id, COUNT(*) AS n FROM anki_cards WHERE queue = 'new' AND deleted_at IS NULL AND deck_id = ANY(%s) GROUP BY deck_id",
        (ids,),
    )
    return cur.fetchall()


def get_queue(deck_id: int | None = None, mode: str = "normal", limit: int = 50, now: datetime | None = None) -> dict:
    """Montar a fila de estudo (Scheduler v3) com previsão dos botões.

    Args:
        deck_id: Baralho (e filhos) a estudar; ``None`` estuda tudo.
        mode: ``normal``, ``low_energy`` (bloco curto e leve) ou ``recovery`` (retomada leve).
        limit: Máximo de itens (1 a 200).
        now: Instante de referência.

    Returns:
        ``{"status": "ok", "mode", "counts", "total_available", "items": [...]}``; cada item traz o
        card, os campos da nota, ``buttons`` (do modo configurado) e ``buttons_4``/``buttons_2`` (para alternar o
        modo sem recarregar), ``deck_name``, ``autoplay_audio``, ``notetype`` (com ``css``/``qfmt``/``afmt`` do
        template do card) e ``card`` (estado de agendamento). No topo: ``sound_fx_enabled`` e ``low_energy_batch_size``.
    """
    if mode not in sch.VALID_MODES:
        return _err("Modo inválido: use normal, low_energy ou recovery.")
    limit = max(1, min(int(limit), 200))
    moment = _now(now)
    with _cursor() as cur:
        cfg = _config(cur)
        rollover = cfg["rollover_hour"]
        today = sch.study_day(moment, rollover)
        decks = _load_decks(cur)
        if deck_id is not None and deck_id not in decks:
            return _err("Baralho não encontrado.")
        ids = [d for d in decks if deck_id is None or deck_id in sch.deck_chain(d, decks)]
        # Estudando o próprio baralho filtrado valem todos os cards dele, sem teto nem data.
        cur.execute("SELECT id, is_filtered, filter_reschedule FROM anki_decks WHERE is_filtered AND deleted_at IS NULL")
        filtered_decks = {r["id"]: r["filter_reschedule"] for r in cur.fetchall()}
        focus = [deck_id] if deck_id in filtered_decks else []
        for d in focus:
            unlimited = replace(decks[d].preset, new_per_day=_NO_LIMIT, reviews_per_day=_NO_LIMIT)
            decks[d] = replace(decks[d], preset=unlimited, filtered=True, today_new_override=None,
                               today_rev_override=None)
        _unbury(cur, today)
        horizon = sch.next_rollover(moment, rollover) + timedelta(minutes=cfg["learn_ahead_min"])
        studied = _studied_today(cur, sch.study_day_start(today, rollover), sch.next_rollover(moment, rollover))
        # 1) Aprendizado e revisões que já venceram: sem teto (o limite diário é aplicado pelo scheduler).
        cur.execute(
            """
            SELECT * FROM anki_cards
             WHERE deleted_at IS NULL AND deck_id = ANY(%s)
               AND queue IN ('learn', 'day_learn', 'review') AND (due_at < %s OR (queue <> 'learn' AND deck_id = ANY(%s)))
            """,
            (ids, horizon, focus),
        )
        rows = cur.fetchall()
        # 2) Novos: leitura separada POR BARALHO, com tamanho proporcional ao orçamento de cada um.
        #    Irmãos bloqueados (ex.: a revisão do mesmo note já está na fila) ocupam linhas da leitura sem
        #    entrar na fila; por isso, se um baralho encheu a leitura e ainda não completou o orçamento,
        #    alargamos só a leitura dele e remontamos — nunca truncamos atrás de irmãos bloqueados.
        new_left, _ = sch.remaining_budgets(decks, studied, today)
        budget = {d: min(new_left.get(x, 0) for x in sch.deck_chain(d, decks)) for d in ids}
        scan = {d: (budget[d] * _NEW_SCAN_FACTOR + _NEW_SCAN_EXTRA if budget[d] > 0 else 0) for d in ids}
        total_new = {r["deck_id"]: r["n"] for r in _count_new(cur, ids)}
        while True:
            cur.execute(
                """
                SELECT c.* FROM unnest(%s::bigint[], %s::int[]) AS d(deck_id, scan_limit)
                  CROSS JOIN LATERAL (
                        SELECT * FROM anki_cards
                         WHERE deck_id = d.deck_id AND queue = 'new' AND deleted_at IS NULL
                         ORDER BY due_order, id
                         LIMIT d.scan_limit
                  ) c
                """,
                (list(scan), list(scan.values())),
            )
            new_rows = cur.fetchall()
            cards = [sch.CardState.from_row(r) for r in rows + new_rows]
            # Mede quantos novos elegíveis a leitura rendeu SEMPRE no modo normal: nos modos leves o scheduler
            # corta a lista no tamanho do bloco, o que faria parecer que o orçamento já foi atingido.
            full = sch.build_queue(
                cards, decks, now=moment, studied=studied, root_deck_id=deck_id, mode=sch.MODE_NORMAL, limit=None,
                learn_ahead_min=cfg["learn_ahead_min"], rollover_hour=rollover,
                low_energy_batch_size=cfg["low_energy_batch_size"], seed=int(today.toordinal()),
            )
            read = {}
            for r in new_rows:
                read[r["deck_id"]] = read.get(r["deck_id"], 0) + 1
            taken = {}
            for e in full.entries:
                if e.kind == sch.KIND_NEW:
                    taken[e.deck_id] = taken.get(e.deck_id, 0) + 1
            short = [d for d in scan if scan[d] > 0 and read.get(d, 0) >= scan[d]
                     and taken.get(d, 0) < budget[d] and scan[d] < total_new.get(d, 0)]
            if not short:
                break
            for d in short:
                scan[d] = min(scan[d] * _NEW_SCAN_FACTOR, total_new.get(d, scan[d]))
        result = sch.build_queue(
            cards, decks, now=moment, studied=studied, root_deck_id=deck_id, mode=mode, limit=limit,
            learn_ahead_min=cfg["learn_ahead_min"], rollover_hour=rollover, low_energy_batch_size=cfg["low_energy_batch_size"],
            seed=int(today.toordinal()),
        )
        by_id = {c.id: c for c in cards}
        raw = {r["id"]: r for r in rows + new_rows}  # a MESMA leitura que gerou o CardState e os botões
        card_ids = [e.card_id for e in result.entries]
        notes: dict[int, dict] = {}
        if card_ids:
            cur.execute(
                """
                SELECT c.id AS card_id, c.template_ord,
                       n.id AS note_id, n.notetype_id, n.fields, n.tags, n.kurisu_notes,
                       t.name AS nt_name, t.kind AS nt_kind, t.lang AS nt_lang, t.css AS nt_css, t.templates AS nt_templates,
                       t.fields AS nt_fields
                  FROM anki_cards c
                  JOIN anki_notes n ON n.id = c.note_id
                  JOIN anki_notetypes t ON t.id = n.notetype_id
                 WHERE c.id = ANY(%s)
                """,
                (card_ids,),
            )
            notes = {r["card_id"]: r for r in cur.fetchall()}
        items = []
        for entry in result.entries:
            card = by_id[entry.card_id]
            info = notes.get(entry.card_id, {})
            home = raw[entry.card_id].get("orig_deck_id")
            preset = decks[home if home in decks else card.deck_id].preset
            by_mode = {two: {str(k): v for k, v in sch.preview_buttons(
                card, moment, preset, two_button_mode=two, rollover_hour=rollover).items()} for two in (False, True)}
            items.append(_ser({
                "card_id": entry.card_id, "note_id": entry.note_id, "deck_id": entry.deck_id, "kind": entry.kind,
                "template_ord": info.get("template_ord"), "notetype_id": info.get("notetype_id"),
                "fields": info.get("fields"), "tags": info.get("tags"), "kurisu_notes": info.get("kurisu_notes"),
                "buttons": by_mode[bool(cfg["two_button_mode"])], "buttons_4": by_mode[False], "buttons_2": by_mode[True],
                "deck_name": decks[card.deck_id].name, "autoplay_audio": decks[card.deck_id].autoplay_audio,
                "occlusion": _occlusion_of({"fields": info["nt_fields"], "templates": info["nt_templates"]},
                                           info["fields"]) if info.get("nt_kind") == "image_occlusion" else None,
                "notetype": _queue_notetype(info), "reschedule": filtered_decks.get(card.deck_id, True),
                "card": {k: raw[entry.card_id].get(k) for k in (
                    "queue", "stability", "difficulty", "interval_days", "reps", "lapses", "flag", "due_at", "last_review_at")},
            }))
        return {"status": "ok", "mode": result.mode, "counts": result.counts,
                "total_available": result.total_available, "items": items,
                "show_intervals": cfg["show_intervals_on_buttons"], "two_button_mode": cfg["two_button_mode"],
                "sound_fx_enabled": cfg["sound_fx_enabled"], "low_energy_batch_size": cfg["low_energy_batch_size"]}


def _queue_notetype(info: Mapping[str, Any]) -> dict:
    """Notetype de um item da fila, com o template do card (``template_ord``; o 1º para cloze/oclusão de imagem)."""
    templates_ = info.get("nt_templates") or []
    kind = info.get("nt_kind")
    ord_ = 0 if kind in ("cloze", "image_occlusion") else (info.get("template_ord") or 0)
    template = templates_[ord_] if 0 <= ord_ < len(templates_) else {}
    return {"id": info.get("notetype_id"), "name": info.get("nt_name", ""), "kind": kind, "lang": info.get("nt_lang"),
            "css": info.get("nt_css") or "", "qfmt": template.get("qfmt", ""), "afmt": template.get("afmt", "")}


def get_recovery_options(now: datetime | None = None) -> dict:
    """Oferecer as 3 opções da Retomada Acolhedora (nada é alterado aqui).

    Args:
        now: Instante de referência.

    Returns:
        ``{"status": "ok", "options": [...], "has_backlog": bool}``. Não devolve contagem de dias
        parados: só se existem revisões acumuladas para espalhar.
    """
    moment = _now(now)
    with _cursor() as cur:
        cfg = _config(cur)
        start = sch.study_day_start(sch.study_day(moment, cfg["rollover_hour"]), cfg["rollover_hour"])
        cur.execute("SELECT EXISTS (SELECT 1 FROM anki_cards WHERE queue = 'review' AND deleted_at IS NULL AND due_at < %s) AS b", (start,))
        return {"status": "ok", "options": sch.recovery_options(cfg["low_energy_batch_size"]), "has_backlog": cur.fetchone()["b"]}


# ── revisão e Undo ───────────────────────────────────────────────────────────────────────────────────────────

# Colunas do card guardadas em state_before_json (tudo que uma resposta pode mexer).
_CARD_STATE_COLS = ("queue", "prev_queue", "step_index", "due_at", "interval_days", "stability", "difficulty",
                    "last_review_at", "reps", "lapses", "buried_until_day")
# Colunas que o Undo confere para saber se o card ainda está exatamente como a revisão o deixou.
_AFTER_COLS = ("queue", "due_at", "reps", "lapses", "flag", "deck_id")


def _snapshot(row: Mapping[str, Any]) -> dict:
    """Foto serializável das colunas de agendamento de um card."""
    return {c: _ser(row.get(c)) for c in _CARD_STATE_COLS}


def _after_snapshot(row: Mapping[str, Any]) -> dict:
    """Foto serializável do estado pós-revisão que o Undo precisa reencontrar para agir com segurança."""
    return {c: _ser(row.get(c)) for c in _AFTER_COLS}


def _same_state(expected: Mapping[str, Any], row: Mapping[str, Any]) -> bool:
    """Compara o estado gravado com o atual (datas comparadas como instantes, não como texto)."""
    for col in _AFTER_COLS:
        want, got = expected.get(col), row.get(col)
        if col == "due_at":
            want = datetime.fromisoformat(want) if want else None
        if want != got:
            return False
    return True


def _lock_note_cards(cur: Any, note_id: int) -> list[dict]:
    """Trava a nota e depois TODOS os cards dela em ordem de ``id`` (ordem fixa evita deadlock entre irmãos).

    Toda operação que mexe em mais de um card da mesma nota (responder, desfazer) passa por aqui, então
    duas transações disputando irmãos sempre pegam os travamentos na mesma sequência: nota → cards por id.
    """
    cur.execute("SELECT id FROM anki_notes WHERE id = %s FOR UPDATE", (note_id,))
    cur.execute("SELECT * FROM anki_cards WHERE note_id = %s ORDER BY id FOR UPDATE", (note_id,))
    return cur.fetchall()


def _review_payload(card: Mapping[str, Any], log: Mapping[str, Any], leech: bool | None,
                    buried: list[int], duplicate: bool) -> dict:
    """Resposta padrão de ``record_review`` (a mesma forma para revisão nova e para replay válido)."""
    return {
        "status": "ok", "duplicate": duplicate, "idempotent_replay": duplicate, "revlog_id": log["id"], "client_rev_id": str(log["client_rev_id"]),
        "card": _ser(card), "leech": leech, "buried_sibling_ids": buried,
        "original": _ser({k: log.get(k) for k in ("rating", "review_type", "reviewed_at", "interval_days",
                                                  "stability_after", "difficulty_after", "elapsed_days")}),
    }


def _replay(existing: Mapping[str, Any], card: Mapping[str, Any], card_id: int, rating: int) -> dict:
    """Decide o que fazer quando o ``client_rev_id`` já existe no histórico.

    Mesmo card e mesma nota → replay válido (devolve o resultado original). Qualquer outra combinação
    é uma tentativa de reaproveitar o UUID para outra operação: ``conflict``, nunca ``ok``.
    """
    if existing["card_id"] != card_id or existing["rating"] != rating:
        raise _Fail("Esse client_rev_id já foi usado em outra revisão (outro card ou outra nota).", "conflict")
    saved = existing["state_before_json"] or {}
    original_card = saved.get("after_card") or card  # snapshot de quando a revisão aconteceu
    return _review_payload(original_card, existing, saved.get("leech"), saved.get("buried_sibling_ids", []), True)


def _apply_review(cur: Any, card_id: int, final_rating: int, rev_id: str, duration: int, moment: datetime,
                  expected_reps: int | None = None) -> dict:
    """Aplicar uma resposta já validada dentro da transação do chamador (``record_review`` e o sync offline).

    Raises:
        _Fail: Card inexistente, suspenso/enterrado, já respondido em outro lugar ou UUID reaproveitado.
    """
    # Replay primeiro: o histórico é imutável e guarda o resultado original; por isso repetir o mesmo
    # client_rev_id continua idempotente (e reaproveitar o UUID continua conflito) mesmo depois de a
    # nota/card ser excluído. A gravação nova mais abaixo segue protegida por lock + SAVEPOINT.
    cur.execute("SELECT * FROM anki_revlog WHERE client_rev_id = %s", (rev_id,))
    earlier = cur.fetchone()
    if earlier:
        cur.execute("SELECT * FROM anki_cards WHERE id = %s", (card_id,))
        return _replay(earlier, cur.fetchone() or {"id": card_id}, card_id, final_rating)
    # Sem filtro de exclusão: o card pode ter sido excluído entre a leitura acima e o lock abaixo,
    # e nesse caso ainda precisamos do replay (ou do conflito) em vez de "Card não encontrado".
    cur.execute("SELECT note_id FROM anki_cards WHERE id = %s", (card_id,))
    probe = cur.fetchone()
    if not probe:
        raise _Fail("Card não encontrado.")
    # Baralhos, nota e cards por id: a mesma ordem do Undo (sem deadlock).
    _lock_decks(cur, probe["note_id"], [])
    locked = _lock_note_cards(cur, probe["note_id"])
    card = next((c for c in locked if c["id"] == card_id), None)
    # Já com o lock: outra transação pode ter gravado este UUID e excluído a nota logo após a
    # leitura inicial. O histórico decide (replay/conflito) ANTES de rejeitar card inativo.
    cur.execute("SELECT * FROM anki_revlog WHERE client_rev_id = %s", (rev_id,))
    seen = cur.fetchone()
    if seen:
        return _replay(seen, card or {"id": card_id}, card_id, final_rating)
    if card is None or card["deleted_at"] is not None:
        raise _Fail("Card não encontrado.")
    # O UUID só barra o reenvio do MESMO pedido; duas abas geram UUIDs diferentes. Comparar aqui, já
    # com o lock, faz a segunda resposta enxergar o ``reps`` que a primeira acabou de gravar. Vem antes do
    # teste de suspenso porque a primeira pode ter suspendido o card (leech), e isso também é conflito.
    if expected_reps is not None and card["reps"] != expected_reps:
        raise _Fail("Este card já foi respondido em outro lugar. Atualize a fila.", "conflict")

    if card["queue"] not in _ANSWERABLE:
        raise _Fail("Este card está suspenso ou enterrado. Reative-o para estudar.")

    cfg = _config(cur)
    rollover = cfg["rollover_hour"]
    cur.execute("SELECT p.* FROM anki_decks d JOIN anki_deck_presets p ON p.id = d.preset_id WHERE d.id = %s",
                (_home(card),))
    preset = sch.PresetConfig.from_row(cur.fetchone())
    state = sch.CardState.from_row(card)
    result = sch.answer_card(state, final_rating, moment, preset, rollover_hour=rollover)
    cur.execute("SELECT filter_reschedule FROM anki_decks WHERE id = %s AND is_filtered", (card["deck_id"],))
    filtered_deck = cur.fetchone()
    preview = bool(filtered_deck) and not filtered_deck["filter_reschedule"]
    if preview:  # só treino: a resposta entra no histórico e o agendamento fica como estava
        result = replace(result, queue=card["queue"], step_index=card["step_index"], due_at=card["due_at"],
                         interval_days=card["interval_days"], stability=card["stability"],
                         difficulty=card["difficulty"], last_review_at=card["last_review_at"],
                         reps=card["reps"], lapses=card["lapses"], leech=False, review_type="filtered")

    new_queue, new_prev = result.queue, card["prev_queue"]
    if result.leech and preset.leech_action == "suspend":
        new_queue, new_prev = "suspended", result.queue  # etiqueta + suspende; prev_queue guarda a fila real

    siblings = [sch.CardState.from_row(c) for c in locked if c["id"] != card_id and c["deleted_at"] is None]
    to_bury = [] if preview else sch.siblings_to_bury(state, siblings, preset)
    until = sch.study_day(moment, rollover) + timedelta(days=1)
    cur.execute("SELECT tags FROM anki_notes WHERE id = %s", (card["note_id"],))
    tag_added = result.leech and LEECH_TAG not in cur.fetchone()["tags"]

    # O card emprestado volta para casa quando acerta no treino ou quando gradua para revisão.
    goes_home = bool(filtered_deck) and card["orig_deck_id"] is not None and (
        final_rating > 1 if preview else result.queue == "review")
    deck_after = card["orig_deck_id"] if goes_home else card["deck_id"]
    orig_after = None if goes_home else card["orig_deck_id"]
    after_row = {**card, "queue": new_queue, "due_at": result.due_at, "reps": result.reps,
                 "lapses": result.lapses, "deck_id": deck_after}
    saved = {
        "card": _snapshot(card),
        "after": _after_snapshot(after_row),
        "buried_siblings": [
            {"id": s_.id, "queue": s_.queue, "prev_queue": s_.prev_queue, "buried_until_day": _ser(s_.buried_until_day)}
            for s_ in siblings if s_.id in to_bury
        ],
        "buried_sibling_ids": to_bury,
        "buried_until_day": until.isoformat() if to_bury else None,
        "leech_tag_added": bool(tag_added),
        "leech": result.leech,
        "lent": {"deck_id": card["deck_id"], "orig_deck_id": card["orig_deck_id"]} if goes_home else None,
    }
    review_ivl = result.interval_days if result.queue == "review" else result.delay_seconds / sch.DAY_SECONDS
    # SAVEPOINT: se outro pedido com o mesmo UUID ganhar a corrida, só esta tentativa é desfeita.
    cur.execute("SAVEPOINT rev_insert")
    try:
        cur.execute(
            """
            INSERT INTO anki_revlog (client_rev_id, card_id, deck_id, reviewed_at, rating, review_type, interval_days,
                                     last_interval_days, stability_before, stability_after, difficulty_before,
                                     difficulty_after, elapsed_days, duration_ms, state_before_json)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s) RETURNING *
            """,
            (rev_id, card_id, card["deck_id"], moment, final_rating, result.review_type, review_ivl,
             result.last_interval_days, card["stability"], result.stability, card["difficulty"], result.difficulty,
             result.elapsed_days, duration, psycopg2.extras.Json(saved)),
        )
        log = cur.fetchone()
    except psycopg2.errors.UniqueViolation:
        cur.execute("ROLLBACK TO SAVEPOINT rev_insert")
        cur.execute("SELECT * FROM anki_revlog WHERE client_rev_id = %s", (rev_id,))
        return _replay(cur.fetchone(), card, card_id, final_rating)
    cur.execute("RELEASE SAVEPOINT rev_insert")

    cur.execute(
        """
        UPDATE anki_cards
           SET queue = %s, prev_queue = %s, step_index = %s, due_at = %s, interval_days = %s,
               stability = %s, difficulty = %s, last_review_at = %s, reps = %s, lapses = %s,
               deck_id = %s, orig_deck_id = %s, updated_at = NOW()
         WHERE id = %s RETURNING *
        """,
        (new_queue, new_prev, result.step_index, result.due_at, result.interval_days, result.stability,
         result.difficulty, result.last_review_at, result.reps, result.lapses, deck_after, orig_after, card_id),
    )
    updated = cur.fetchone()
    # Foto completa do card logo após esta revisão: o replay devolve ISSO, mesmo que o card mude depois.
    cur.execute(
        "UPDATE anki_revlog SET state_before_json = state_before_json || %s::jsonb WHERE id = %s",
        (psycopg2.extras.Json({"after_card": _ser(updated)}), log["id"]),
    )
    if to_bury:
        cur.execute(
            "UPDATE anki_cards SET prev_queue = queue, queue = 'sched_buried', buried_until_day = %s,"
            " buried_by_revlog_id = %s, updated_at = NOW() WHERE id = ANY(%s)",
            (until, log["id"], to_bury),
        )
    if tag_added:
        cur.execute("UPDATE anki_notes SET tags = array_append(tags, %s), updated_at = NOW() WHERE id = %s", (LEECH_TAG, card["note_id"]))
    return _review_payload(updated, log, result.leech, to_bury, False)


@_reject_nul
def record_review(card_id: int, rating: int | None = None, answer: str | None = None,
                  client_rev_id: str | None = None, duration_ms: int = 0, now: datetime | None = None,
                  expected_reps: int | None = None) -> dict:
    """Registrar uma resposta de forma transacional (FSRS-6 + irmãos + leech + histórico).

    Tudo acontece numa transação só: ou o card, o histórico, os irmãos enterrados e a etiqueta de
    leech mudam juntos, ou nada muda. O ``client_rev_id`` identifica a **operação**: reenviar a mesma
    (mesmo card e mesma nota) devolve o resultado original sem repetir nada; reaproveitar o UUID em
    outro card ou com outra nota é ``conflict``. A inserção do histórico vem antes de qualquer
    alteração e fica protegida por SAVEPOINT: se dois pedidos com o mesmo UUID chegarem juntos, o
    perdedor desfaz só a tentativa dele e cai no mesmo tratamento de replay/conflito.

    Args:
        card_id: Card respondido.
        rating: Nota 1 (Again), 2 (Hard), 3 (Good) ou 4 (Easy).
        answer: Alternativa do Modo 2 botões: ``"errei"`` ou ``"lembrei"`` (use no lugar de ``rating``).
        client_rev_id: UUID gerado pelo cliente (padrão: gerado aqui).
        duration_ms: Tempo gasto na resposta, em milissegundos (gravado com teto de ``MAX_ANSWER_MS``).
        now: Instante da resposta (revisões offline informam o momento real).
        expected_reps: ``reps`` do card que o cliente tinha na tela. Se o card já andou (outra aba ou
            aparelho respondeu), nada é gravado e volta ``conflict``. ``None`` não faz a checagem.

    Returns:
        ``{"status": "ok", "duplicate": bool, "revlog_id", "client_rev_id", "card", "leech",
        "buried_sibling_ids", "original"}``, ``status="conflict"`` ou erro.
    """
    try:
        if (rating is None) == (answer is None):
            raise ValueError("Informe a nota (1 a 4) ou a resposta do modo 2 botões, não os dois.")
        final_rating = sch.rating_from_two_button(answer) if answer is not None else int(rating)  # type: ignore[arg-type]
        if final_rating not in (1, 2, 3, 4):
            raise ValueError("A nota precisa ser 1, 2, 3 ou 4.")
        duration = min(_int_between(duration_ms, 0, 2**31 - 1, "A duração precisa ser em milissegundos, maior ou igual a 0."),
                       MAX_ANSWER_MS)
    except (ValueError, TypeError) as exc:
        return _err(str(exc))
    try:
        rev_id = str(uuid.UUID(str(client_rev_id))) if client_rev_id else str(uuid.uuid4())
    except ValueError:
        return _err("O client_rev_id precisa ser um UUID válido.")
    moment = _now(now)
    try:
        with _cursor() as cur:
            return _apply_review(cur, card_id, final_rating, rev_id, duration, moment, expected_reps)
    except _Fail as fail:
        return _err(fail.message, fail.status)


def _find_review(cur: Any, revlog_id: int | None, client_rev_id: str | None) -> dict:
    """Localizar a revisão que o cliente pediu para desfazer (por ``id``, ``client_rev_id`` ou os dois)."""
    # Valor ausente vira NULL, e ``coluna = NULL`` nunca casa: só o identificador enviado participa.
    cur.execute("SELECT id, card_id, client_rev_id FROM anki_revlog WHERE id = %s OR client_rev_id = %s",
                (revlog_id, client_rev_id))
    rows = cur.fetchall()
    if not rows:
        raise _Fail("Revisão não encontrada.")
    found = rows[0]
    # Com os dois identificadores, eles precisam apontar para a MESMA linha; na dúvida, não se desfaz nada.
    if (len(rows) > 1 or (revlog_id is not None and found["id"] != revlog_id)
            or (client_rev_id is not None and str(found["client_rev_id"]) != client_rev_id)):
        raise _Fail("revlog_id e client_rev_id apontam para revisões diferentes.", "conflict")
    return found


def _undo_payload(log: Mapping[str, Any], card: Mapping[str, Any], duplicate: bool) -> dict:
    """Resposta padrão do Desfazer (a mesma forma para o primeiro pedido e para a repetição)."""
    return {"status": "ok", "duplicate": duplicate, "revlog_id": log["id"],
            "client_rev_id": str(log["client_rev_id"]), "card": _ser(card)}


def undo_last_review(card_id: int | None = None, now: datetime | None = None,
                     revlog_id: int | None = None, client_rev_id: str | None = None) -> dict:
    """Desfazer a última revisão (Ctrl+Z) — só se o card ainda estiver como a revisão o deixou.

    Antes de restaurar, confere o estado atual (fila, vencimento, ``reps``, ``lapses``, bandeira e
    baralho) com o gravado no histórico. Se algo mudou depois (suspensão, enterro, edição manual,
    outra revisão), devolve ``conflict`` e **não sobrescreve nada**. Só desenterra os irmãos que ESTA
    revisão enterrou e que ainda estão ``sched_buried`` com o mesmo ``buried_until_day``.

    O histórico é *append-only*: a linha do ``anki_revlog`` não é apagada, só marcada com ``undone_at``.

    Com ``revlog_id`` ou ``client_rev_id`` (os dois vêm na resposta de ``record_review``), o pedido
    vale só para aquela revisão: se outra mais nova do mesmo card estiver ativa, é ``conflict``; se ela já
    foi desfeita e nada veio depois, a repetição (rede caiu) volta ``ok`` com ``duplicate=True`` sem
    alterar nada. Todas essas checagens acontecem com a nota e os cards já travados.

    Args:
        card_id: Se informado, desfaz a última revisão desse card; senão, a última de todas. Junto de um
            identificador de revisão, só confere se a revisão é mesmo desse card.
        now: Instante de referência (marca ``undone_at``).
        revlog_id: ``revlog_id`` da revisão a desfazer.
        client_rev_id: UUID da revisão a desfazer.

    Returns:
        ``{"status": "ok", "duplicate": bool, "revlog_id", "client_rev_id", "card": {...}}``,
        ``status="conflict"`` ou erro.
    """
    moment = _now(now)
    if client_rev_id is not None:
        try:
            client_rev_id = str(uuid.UUID(str(client_rev_id)))
        except ValueError:
            return _err("O client_rev_id precisa ser um UUID válido.")
    identified = revlog_id is not None or client_rev_id is not None
    try:
        with _cursor() as cur:
            latest_of_card = ("SELECT id, card_id FROM anki_revlog WHERE undone_at IS NULL AND card_id = %s"
                              " ORDER BY reviewed_at DESC, id DESC LIMIT 1")
            if identified:
                probe = _find_review(cur, revlog_id, client_rev_id)
                if card_id is not None and probe["card_id"] != card_id:
                    raise _Fail("Essa revisão é de outro card.", "conflict")
            else:
                if card_id is None:
                    cur.execute("SELECT id, card_id FROM anki_revlog WHERE undone_at IS NULL ORDER BY reviewed_at DESC, id DESC LIMIT 1")
                else:
                    cur.execute(latest_of_card, (card_id,))
                probe = cur.fetchone()
            if not probe:
                raise _Fail("Não há nada para desfazer.")
            cur.execute("SELECT note_id FROM anki_cards WHERE id = %s", (probe["card_id"],))
            owner = cur.fetchone()
            if not owner:
                raise _Fail("O card desta revisão não existe mais.")
            cur.execute("SELECT (state_before_json->'lent'->>'deck_id')::bigint AS d FROM anki_revlog WHERE id = %s",
                        (probe["id"],))
            seen = cur.fetchone()
            _lock_decks(cur, owner["note_id"], [seen["d"]] if seen and seen["d"] else [])
            locked = _lock_note_cards(cur, owner["note_id"])  # mesma ordem do record_review
            cur.execute("SELECT * FROM anki_revlog WHERE id = %s FOR UPDATE", (probe["id"],))
            log = cur.fetchone()
            if not log:
                raise _Fail("Revisão não encontrada.")
            card = next(c for c in locked if c["id"] == log["card_id"])
            # A partir daqui o lock garante que ninguém grava nem desfaz revisão deste card no meio da checagem.
            if log["undone_at"] is not None:
                if not identified:
                    raise _Fail("Essa revisão já foi desfeita.", "conflict")
                # Repetição do mesmo pedido: só é "ok" se o card não foi respondido de novo depois dela.
                cur.execute("SELECT 1 FROM anki_revlog WHERE card_id = %s AND id > %s AND undone_at IS NULL LIMIT 1",
                            (log["card_id"], log["id"]))
                if cur.fetchone():
                    raise _Fail("Este card já foi respondido em outro lugar. Atualize a fila.", "conflict")
                return _undo_payload(log, card, True)
            if identified:
                cur.execute(latest_of_card, (log["card_id"],))
                if cur.fetchone()["id"] != log["id"]:
                    raise _Fail("Este card já foi respondido em outro lugar. Atualize a fila.", "conflict")
            saved = log["state_before_json"] or {}
            if "card" not in saved or "after" not in saved:
                raise _Fail("Esta revisão não guardou o estado necessário e não pode ser desfeita com segurança.")
            if card["deleted_at"] is not None:
                raise _Fail("O card (ou a nota dele) foi excluído depois dessa revisão; não é possível desfazer.", "conflict")
            if not _same_state(saved["after"], card):
                raise _Fail("O card mudou depois dessa revisão (suspensão, enterro, edição ou outra revisão); não é seguro desfazer.", "conflict")

            snap = saved["card"]
            cur.execute(
                """
                UPDATE anki_cards
                   SET queue = %s, prev_queue = %s, step_index = %s, due_at = %s, interval_days = %s,
                       stability = %s, difficulty = %s, last_review_at = %s, reps = %s, lapses = %s,
                       buried_until_day = %s, updated_at = NOW()
                 WHERE id = %s RETURNING *
                """,
                (snap["queue"], snap["prev_queue"], snap["step_index"], snap["due_at"], snap["interval_days"],
                 snap["stability"], snap["difficulty"], snap["last_review_at"], snap["reps"], snap["lapses"],
                 snap["buried_until_day"], log["card_id"]),
            )
            restored = cur.fetchone()
            lent = saved.get("lent")
            if lent:  # devolve ao filtrado, se ele ainda existe; senão o card fica em casa
                cur.execute("UPDATE anki_cards c SET deck_id = d.id, orig_deck_id = %s FROM anki_decks d"
                            " WHERE c.id = %s AND d.id = %s AND d.is_filtered AND d.deleted_at IS NULL RETURNING c.*",
                            (lent["orig_deck_id"], log["card_id"], lent["deck_id"]))
                restored = cur.fetchone() or restored
            by_id = {b["id"]: b for b in saved.get("buried_siblings", [])}
            for sib_id in saved.get("buried_sibling_ids", []):
                before = by_id.get(sib_id)
                if before is None:
                    continue
                # Só desenterra quem ainda está enterrado por ESTA revisão (mesmo token de operação e mesmo dia),
                # nunca um irmão excluído e nunca um que outra operação re-enterrou depois.
                cur.execute(
                    """
                    UPDATE anki_cards SET queue = %s, prev_queue = %s, buried_until_day = %s, buried_by_revlog_id = NULL,
                                          updated_at = NOW()
                     WHERE id = %s AND deleted_at IS NULL AND queue = 'sched_buried'
                       AND buried_until_day = %s AND buried_by_revlog_id = %s
                    """,
                    (before["queue"], before["prev_queue"], before["buried_until_day"], sib_id,
                     saved.get("buried_until_day"), log["id"]),
                )
                # Irmão suspenso depois de enterrado: continua suspenso, mas sem o enterro desta revisão, senão
                # reativá-lo ressuscitaria um enterro que acabou de ser desfeito.
                cur.execute(
                    """
                    UPDATE anki_cards SET prev_queue = %s, buried_until_day = %s, buried_by_revlog_id = NULL,
                                          updated_at = NOW()
                     WHERE id = %s AND deleted_at IS NULL AND queue = 'suspended'
                       AND buried_until_day = %s AND buried_by_revlog_id = %s
                    """,
                    (before["queue"], before["buried_until_day"], sib_id, saved.get("buried_until_day"), log["id"]),
                )
            if saved.get("leech_tag_added"):
                cur.execute("UPDATE anki_notes SET tags = array_remove(tags, %s), updated_at = NOW() WHERE id = %s", (LEECH_TAG, card["note_id"]))
            cur.execute("UPDATE anki_revlog SET undone_at = %s WHERE id = %s", (moment, log["id"]))
            return _undo_payload(log, restored, False)
    except _Fail as fail:
        return _err(fail.message, fail.status)


# ── backlog (sempre sob aprovação) ───────────────────────────────────────────────────────────────────────────


def smooth_backlog(deck_id: int | None = None, horizon_days: int = 7, daily_cap: int | None = None,
                   approved: bool = False, now: datetime | None = None) -> dict:
    """Espalhar revisões acumuladas pelos próximos dias — só aplica depois de aprovação explícita.

    Sem ``approved=True`` a função apenas **mostra o plano** (quantos cards por dia) e não altera
    nada. Isso garante que mudanças em massa nunca aconteçam sem o usuário concordar.

    Args:
        deck_id: Baralho (e filhos) a considerar; ``None`` considera todos.
        horizon_days: Em quantos dias espalhar (1 a 90).
        daily_cap: Máximo de cards por dia (padrão: divide igualmente).
        approved: ``True`` aplica o plano; ``False`` só calcula.
        now: Instante de referência.

    Returns:
        ``{"status": "ok", "applied": bool, "total": n, "per_day": {"0": n, ...}}``.
    """
    try:
        horizon = _int_between(horizon_days, 1, 90, "O prazo precisa estar entre 1 e 90 dias.")
        cap = None if daily_cap is None else _int_between(daily_cap, 1, 10_000, "O máximo por dia precisa ser maior que 0.")
    except ValueError as exc:
        return _err(str(exc))
    moment = _now(now)
    with _cursor() as cur:
        cfg = _config(cur)
        rollover = cfg["rollover_hour"]
        today_start = sch.study_day_start(sch.study_day(moment, rollover), rollover)
        decks = _load_decks(cur)
        if deck_id is not None and deck_id not in decks:
            return _err("Baralho não encontrado.")
        ids = [d for d in decks if deck_id is None or deck_id in sch.deck_chain(d, decks)]
        cur.execute(
            "SELECT * FROM anki_cards WHERE queue = 'review' AND deleted_at IS NULL AND deck_id = ANY(%s) AND due_at < %s ORDER BY id FOR UPDATE",
            (ids, today_start),
        )
        cards = [sch.CardState.from_row(r) for r in cur.fetchall()]
        root = decks[deck_id].preset if deck_id is not None else (next(iter(decks.values())).preset if decks else sch.PresetConfig())
        plan = sch.plan_backlog_smoothing(cards, now=moment, horizon_days=horizon, daily_cap=cap,
                                          easy_days=root.easy_days, weights=root.weights, rollover_hour=rollover)
        per_day: dict[str, int] = {}
        for item in plan:
            key = str(item["day_offset"])
            per_day[key] = per_day.get(key, 0) + 1
        if approved and plan:
            psycopg2.extras.execute_batch(
                cur,
                "UPDATE anki_cards SET due_at = %s, updated_at = NOW() WHERE id = %s",
                [(item["due_at"], item["card_id"]) for item in plan],
            )
        return {"status": "ok", "applied": bool(approved and plan), "total": len(plan), "per_day": per_day}


# ── estatísticas ─────────────────────────────────────────────────────────────────────────────────────────────


def get_stats(deck_id: int | None = None, now: datetime | None = None) -> dict:
    """Ler histórico e cards e montar as estatísticas neutras (as contas ficam em ``stats.py``).

    Args:
        deck_id: Baralho (e filhos); ``None`` considera tudo.
        now: Instante de referência.

    Returns:
        ``{"status": "ok", ...campos de stats.summarize}`` ou ``not_found``.
    """
    moment = _now(now)
    try:
        with _cursor() as cur:
            rollover = _config(cur)["rollover_hour"]
            decks = _load_decks(cur)
            if deck_id is not None and deck_id not in decks:
                return _err("Baralho não encontrado.", "not_found")
            ids = [d for d in decks if deck_id is None or deck_id in sch.deck_chain(d, decks)]
            # Card emprestado conta no baralho de origem. Pedindo o próprio filtrado, valem os cards que estão
            # nele agora e as respostas dadas nele (senão a tela viria sempre vazia).
            cur.execute("SELECT 1 FROM anki_decks WHERE id = %s AND is_filtered", (deck_id,))
            lent = cur.fetchone() is not None
            card_deck = "deck_id" if lent else "COALESCE(orig_deck_id, deck_id)"
            review_deck = "r.deck_id" if lent else "COALESCE(c.orig_deck_id, c.deck_id)"
            cur.execute("SELECT queue, prev_queue, due_at, interval_days, stability, difficulty FROM anki_cards"
                        f" WHERE deleted_at IS NULL AND {card_deck} = ANY(%s)", (ids,))  # noqa: S608 - nomes fixos
            cards = cur.fetchall()
            # O histórico de cards apagados continua valendo: o estudo aconteceu.
            cur.execute("SELECT r.card_id, r.rating, r.reviewed_at, r.last_interval_days,"
                        # Resposta offline só arquivada, mas dada sobre um card em revisão, conta na retenção.
                        " CASE WHEN r.state_before_json->>'logged_review' = 'true' AND r.review_type = 'manual'"
                        " THEN 'review' ELSE r.review_type END AS review_type"
                        "  FROM anki_revlog r JOIN anki_cards c ON c.id = r.card_id"
                        f" WHERE r.undone_at IS NULL AND {review_deck} = ANY(%s)", (ids,))
            reviews = cur.fetchall()
            if deck_id is not None:
                retention = decks[deck_id].preset.desired_retention
            else:
                cur.execute("SELECT desired_retention FROM anki_deck_presets WHERE id = %s", (_default_preset_id(cur),))
                retention = cur.fetchone()["desired_retention"]
    except cards_schema.SchemaLockTimeout as exc:
        return {"status": "unavailable", "message": str(exc), "retry_after": exc.retry_after}
    return {"status": "ok", **stats.summarize(reviews, cards, now=moment, rollover_hour=rollover,
                                              desired_retention=retention)}
