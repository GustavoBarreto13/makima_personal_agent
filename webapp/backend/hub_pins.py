"""Itens fixados (spec 097, Entrega 4): atalhos para listas, obras, viagens, pessoas e outros, guardados na conta.

A tabela `hub_pins` guarda só o tipo e o id. O nome é lido na hora, pelas mesmas fontes da busca (`hub_search.SOURCES`): mudou no
agente, muda aqui. Item apagado volta com `missing`, para a tela explicar e oferecer retirar o atalho.

Retirar não apaga a linha: marca `deleted_at` e guarda a posição, então o Desfazer devolve o atalho ao mesmo lugar.

Um formulário do Registrar também pode ser fixado (spec 101): `kind='action'` e o id da ação. Ele não vem da busca, então o nome, o
ícone e o endereço saem de `ACTIONS`, que espelha `webapp/frontend/src/quick/catalog.ts`.

Usage:
    from webapp.backend import hub_pins
    pin = hub_pins.add(email, "book", "b1")
    hub_pins.remove(email, pin["id"]); hub_pins.restore(email, pin["id"])
"""

from __future__ import annotations

import logging

from agents.db import get_conn, run_dml, run_select
from webapp.backend.hub_search import BY_KIND, by_ids, href

log = logging.getLogger(__name__)

_READY = False
_DDL = """
CREATE TABLE IF NOT EXISTS hub_pins (
    id         BIGSERIAL   PRIMARY KEY,
    email      TEXT        NOT NULL,
    -- Tipo do item (`hub_search.SOURCES`) e o id dele no agente dono. O nome não é copiado.
    kind       TEXT        NOT NULL,
    ref_id     TEXT        NOT NULL,
    position   INTEGER     NOT NULL DEFAULT 0,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    -- Preenchido ao retirar; o Desfazer limpa.
    deleted_at TIMESTAMPTZ,
    UNIQUE (email, kind, ref_id)
);
"""


# Formulários do Registrar que dá para fixar: id da ação -> (nome, ícone, agente, endereço). Os que abrem o painel levam `tipo`.
ACTIONS = {
    "task": ("Nova tarefa", "task", "kaguya", "/?registrar=1&tipo=task"),
    "expense": ("Novo gasto", "expense", "nami", "/?registrar=1&tipo=expense"),
    "income": ("Nova receita", "income", "nami", "/?registrar=1&tipo=income"),
    "note": ("Nova nota", "notebook", "kurisu", "/?registrar=1&tipo=note"),
    "watch": ("Assistir", "episode", "makima", "/?registrar=1&tipo=watch"),
    "focus": ("Iniciar foco", "focus", "kaguya", "/kaguya/foco/iniciar"),
    "journal": ("Escrever no diário", "pen", "violet", "/violet?registrar=1"),
    "reading": ("Registrar leitura", "book", "frieren", "/frieren?registrar=1"),
    "meal": ("Registrar refeição", "dining", "maomao", "/maomao?registrar=1"),
    "game": ("Registrar jogo", "game", "futaba", "/futaba/sessao"),
    "person": ("Nova pessoa", "person", "komi", "/komi?registrar=1"),
    "trip": ("Nova viagem", "trip", "yato", "/yato?registrar=1"),
}


class PinError(Exception):
    """Recusa com mensagem para a pessoa"""


def ensure_table() -> None:
    """Criar a tabela uma vez por processo (o primeiro deploy não depende do setup de schemas)"""
    global _READY
    if _READY:
        return
    with get_conn() as conn, conn.cursor() as cur:
        cur.execute(_DDL)
    _READY = True


def items(email: str, hide: set[str] | None = None) -> list[dict]:
    """Listar os fixados na ordem escolhida

    Args:
        email: Dono dos atalhos.
        hide: Agentes trancados neste aparelho (spec 100): os atalhos deles nem são lidos.

    Returns:
        `[{"id", "kind", "ref_id", "agent", "label", "icon", "href", "missing"}]`. Item que passou a ter cara de saúde aparece com
        nome genérico ("Uma lista"). Se a fonte falhar, o nome também fica genérico, mas `missing` continua falso: o item pode existir.
    """
    ensure_table()
    pins = run_select("SELECT id, kind, ref_id FROM hub_pins WHERE email = %(email)s AND deleted_at IS NULL ORDER BY position, id", {"email": email})
    pins = [p for p in pins if p["kind"] in BY_KIND or p["kind"] == "action" and p["ref_id"] in ACTIONS]
    if hide:
        pins = [p for p in pins if (ACTIONS[p["ref_id"]][2] if p["kind"] == "action" else BY_KIND[p["kind"]].agent) not in hide]
    names: dict[tuple[str, str], str] = {}
    exists: set[tuple[str, str]] = set()
    for kind in {p["kind"] for p in pins} - {"action"}:
        source, ids = BY_KIND[kind], [p["ref_id"] for p in pins if p["kind"] == kind]
        try:
            found = run_select(f"SELECT id FROM ({source.sql}) s WHERE id = ANY(%(ids)s)", {"ids": ids})
            exists |= {(kind, r["id"]) for r in found}
            names |= {(kind, r["id"]): r["label"] for r in by_ids(source, ids)}
        except Exception:  # noqa: BLE001 — um agente fora do ar não derruba os outros atalhos
            log.warning("fixados: %s indisponível", kind, exc_info=True)
            exists |= {(kind, i) for i in ids}

    def show(p: dict) -> dict:
        """Completar o atalho com nome, ícone e endereço."""
        if p["kind"] == "action":
            label, icon, agent, path = ACTIONS[p["ref_id"]]
            return {**p, "agent": agent, "icon": icon, "href": path, "label": label, "missing": False}
        source, key = BY_KIND[p["kind"]], (p["kind"], p["ref_id"])
        return {**p, "agent": source.agent, "icon": source.icon, "href": href(source, p["ref_id"]), "label": names.get(key, source.one),
                "missing": key not in exists}

    return [show(p) for p in pins]


def add(email: str, kind: str, ref_id: str) -> dict:
    """Fixar um item no fim da lista; repetir devolve o mesmo, e um retirado volta

    Raises:
        PinError: O tipo não pode ser fixado, ou o item não existe ou é privado.
    """
    source = BY_KIND.get(kind)
    if kind == "action":
        if ref_id not in ACTIONS:
            raise PinError("Esse formulário não existe.")
    elif not source or not source.pinnable:
        raise PinError("Esse tipo de item não pode ser fixado.")
    elif not by_ids(source, [ref_id]):
        raise PinError("Não encontrei esse item. Ele pode ter sido apagado.")
    ensure_table()
    with get_conn() as conn, conn.cursor() as cur:
        cur.execute("""INSERT INTO hub_pins (email, kind, ref_id, position)
                       VALUES (%(email)s, %(kind)s, %(ref)s, (SELECT COALESCE(MAX(position), 0) + 1 FROM hub_pins WHERE email = %(email)s))
                       ON CONFLICT (email, kind, ref_id) DO UPDATE
                       SET position = CASE WHEN hub_pins.deleted_at IS NULL THEN hub_pins.position ELSE EXCLUDED.position END, deleted_at = NULL
                       RETURNING id""", {"email": email, "kind": kind, "ref": ref_id})
        pin_id = cur.fetchone()[0]
    return next(p for p in items(email) if p["id"] == pin_id)


def remove(email: str, pin_id: int) -> bool:
    """Retirar um atalho, guardando a posição. Devolve falso se ele não é desta conta"""
    ensure_table()
    return run_dml("UPDATE hub_pins SET deleted_at = COALESCE(deleted_at, NOW()) WHERE id = %(id)s AND email = %(email)s",
                   {"id": pin_id, "email": email}) > 0


def restore(email: str, pin_id: int) -> bool:
    """Desfazer a retirada, na mesma posição"""
    ensure_table()
    return run_dml("UPDATE hub_pins SET deleted_at = NULL WHERE id = %(id)s AND email = %(email)s", {"id": pin_id, "email": email}) > 0


def reorder(email: str, ids: list[int]) -> None:
    """Gravar a ordem escolhida. Os que não vieram na lista (retirados em outro aparelho, por exemplo) vão para o fim"""
    ensure_table()
    run_dml("""UPDATE hub_pins p SET position = COALESCE(array_position(%(ids)s::bigint[], p.id), %(end)s + p.position)
               WHERE p.email = %(email)s""", {"ids": ids, "end": len(ids), "email": email})
