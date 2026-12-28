"""Continuar do mesmo ponto em outro aparelho (spec 103, US1).

Guarda só a posição mais recente de cada nota ou conversa. É sempre uma oferta: nenhuma tela se move por causa disto.
Diário e saúde nunca têm ponto guardado.

Usage:
    save("eu@x", "id-do-pc", "note", "abc", {"pos": 1200, "snippet": "Capítulo 3"})
    find("eu@x", "id-do-celular", "note", "abc")  # → {"position", "device_name", "updated_at"} ou None
"""

import json

from agents.db import get_conn, run_dml, run_select

KEEP_DAYS = 60
# Conversas sobre avisos destes agentes não deixam rastro de leitura.
PRIVATE_AGENTS = ("violet", "maomao")
_ready = False


def ensure_table() -> None:
    """Criar a tabela uma vez por processo (o primeiro deploy não depende do setup de schemas)"""
    global _ready
    if _ready:
        return
    with get_conn() as conn, conn.cursor() as cur:
        cur.execute(
            """CREATE TABLE IF NOT EXISTS resume_points (
                email TEXT NOT NULL, kind TEXT NOT NULL CHECK (kind IN ('note', 'pdf', 'chat')), ref_id TEXT NOT NULL,
                position JSONB NOT NULL, device_id TEXT, updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
                PRIMARY KEY (email, kind, ref_id))""")
    _ready = True


def is_private(kind: str, ref: str) -> bool:
    """Dizer se o item é do diário ou de saúde. Item que não existe também é recusado: não há o que retomar"""
    if kind == "chat":
        from notifications import store
        from webapp.backend.chat_threads import notification_id_from_thread

        notice = notification_id_from_thread(ref)
        if notice is None:
            return False
        row = store.get(notice)
        return row is None or row["agent"] in PRIVATE_AGENTS
    from agents.kurisu.notes.paths import is_private as private_path
    from webapp.backend.hub_search import _daily

    table = "kurisu_notes" if kind == "note" else "kurisu_attachments"
    rows = run_select(f"SELECT path, to_jsonb(t)->>'private' AS private FROM {table} t WHERE id::text = %(r)s", {"r": ref})
    if not rows or rows[0]["private"] == "true":
        return True
    path = rows[0]["path"]
    # A nota do dia também é um diário, só que escrito no Caderno.
    return private_path(path) or _daily(path.rpartition("/")[0])


def save(email: str, device_id: str | None, kind: str, ref: str, position: dict) -> bool:
    """Guardar onde a pessoa parou, por cima do ponto anterior.

    Args:
        email: Conta.
        device_id: Aparelho; vazio no navegador comum.
        kind: `note`, `pdf` ou `chat`.
        ref: Id do item.
        position: O que a tela precisa para voltar ao lugar.

    Returns:
        `False` se o item é privado: nada foi gravado.
    """
    if is_private(kind, ref):
        return False
    ensure_table()
    run_dml("DELETE FROM resume_points WHERE updated_at < NOW() - make_interval(days => %(d)s)", {"d": KEEP_DAYS})
    run_dml(
        """INSERT INTO resume_points (email, kind, ref_id, position, device_id) VALUES (%(e)s, %(k)s, %(r)s, %(p)s, %(d)s)
        ON CONFLICT (email, kind, ref_id) DO UPDATE SET position = EXCLUDED.position, device_id = EXCLUDED.device_id, updated_at = NOW()""",
        {"e": email, "k": kind, "r": ref, "p": json.dumps(position), "d": device_id})
    return True


def find(email: str, device_id: str | None, kind: str, ref: str) -> dict | None:
    """Achar o ponto deixado em OUTRO aparelho. O deste não interessa: a própria tela já lembra."""
    ensure_table()
    rows = run_select(
        """SELECT r.position, r.updated_at, COALESCE(d.name, 'navegador') AS device_name
        FROM resume_points r LEFT JOIN mobile_devices d ON d.id = r.device_id
        WHERE r.email = %(e)s AND r.kind = %(k)s AND r.ref_id = %(r)s AND r.device_id IS DISTINCT FROM %(d)s
          AND r.updated_at > NOW() - make_interval(days => %(days)s)""",
        {"e": email, "k": kind, "r": ref, "d": device_id, "days": KEEP_DAYS})
    # A nota pode ter ido para a pasta privada depois.
    return rows[0] if rows and not is_private(kind, ref) else None
