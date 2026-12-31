"""Avisos entregues ao Makima Desktop, uma vez por computador (spec 093, história 7).

O programa consulta o servidor de minuto em minuto. A regra fica toda aqui, para o programa só mostrar:
    - só tipos com o canal "push" ligado na Central (é a mesma escolha que vale para o celular);
    - só avisos recentes, não lidos e não arquivados: ler no celular evita o aviso no computador;
    - durante um foco, só lembretes com hora marcada passam; os outros esperam o foco acabar.

Usage:
    claim("id-do-aparelho")  # → [{"id", "agent", "title", "text", "link", "token", "actions"}]
"""

from agents.db import get_conn
from notifications.kinds import KINDS
from notifications.prefs import HOLD_MINUTES, channels_for, in_use, muted_devices
from notifications.schema import ensure_schema

# Lembrete tem hora: depois disto ele já não ajuda, e continua na Central.
REMINDER_MINUTES = 15
# Os outros podem esperar o fim de um foco ou o computador ligar.
OTHER_MINUTES = 180
# Tipos que não esperam o foco acabar.
URGENT = ("reminder",)

# Texto dos botões, na ordem em que o aviso foi criado.
ACTION_LABELS = {
    "complete": "Concluir", "focus": "Focar", "snooze_1h": "Adiar 1h", "tomorrow": "Amanhã",
    "nami_accept": "Tá certo", "nami_ignore": "Ignorar", "nami_paid": "Paguei", "nami_not_yet": "Ainda não",
}


def _focusing() -> bool:
    """Dizer se há um foco em andamento agora

    Pausa, foco pausado e cronômetro não contam: medir quanto tempo uma coisa leva não é pedir silêncio.
    """
    from agents.kaguya.tools_focus import get_active_session

    try:
        session = get_active_session()
    except Exception:  # noqa: BLE001 — sem essa resposta, avisar é melhor do que calar
        return False
    return bool(session) and session["phase"] == "foco" and not session["paused_at"] and not session["count_up"]


def _to_item(row: dict) -> dict:
    """Montar o aviso no formato do programa, com um token novo para os botões"""
    from webapp.backend.push_actions import sign_action_token

    action = row["action"]
    # Texto longo abre na Central, como no celular; sem link próprio também.
    link = None if KINDS.get(row["kind"], {}).get("long") else row["link"]
    return {
        "id": row["id"],
        "agent": row["agent"].capitalize(),
        "title": row["title"],
        "text": row["summary"],
        "link": link or f"makima://avisos/{row['id']}",
        "token": sign_action_token(action["id"], action["kind"]) if action else None,
        "actions": [{"id": a, "label": ACTION_LABELS[a]} for a in action["actions"] if a in ACTION_LABELS] if action else [],
    }


def claim(device_id: str) -> list[dict]:
    """Reservar e devolver os avisos que este computador ainda não mostrou.

    Reservar e ler são o mesmo comando: duas consultas ao mesmo tempo nunca recebem o mesmo aviso.

    Args:
        device_id: Aparelho que está perguntando.

    Returns:
        Avisos do mais antigo para o mais novo.
    """
    import psycopg2.extras

    ensure_schema()
    # O que este computador desligou não é reservado: se a pessoa ligar de novo, os recentes ainda aparecem (spec 100).
    kinds = [k for k in KINDS if k != "newsletter" and "push" in channels_for(k) and device_id not in muted_devices(k, timed=k in URGENT)]
    if _focusing():
        kinds = [k for k in kinds if k in URGENT]
    # A pessoa está no celular, e não aqui: o aviso só vem para cá se ficar sem resposta (spec 103).
    wait = HOLD_MINUTES if in_use("android") and device_id not in in_use("windows") else 0
    with get_conn() as conn, conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
        cur.execute(
            """
            WITH novos AS (
                INSERT INTO notification_deliveries (notification_id, device_id)
                SELECT n.id, %(device)s FROM notifications n
                 WHERE n.kind = ANY(%(kinds)s) AND n.read_at IS NULL AND n.archived_at IS NULL
                   AND n.created_at > NOW() - make_interval(mins =>
                       CASE WHEN n.kind = ANY(%(urgent)s) THEN %(short)s ELSE %(long)s END)
                   AND (n.kind = ANY(%(urgent)s) OR n.created_at <= NOW() - make_interval(mins => %(wait)s))
                ON CONFLICT DO NOTHING RETURNING notification_id
            )
            SELECT n.id, n.kind, n.agent, n.title, n.summary, n.link, n.action
              FROM notifications n JOIN novos ON novos.notification_id = n.id ORDER BY n.id
            """,
            {"device": device_id, "kinds": kinds, "urgent": list(URGENT), "short": REMINDER_MINUTES, "long": OTHER_MINUTES, "wait": wait},
        )
        return [_to_item(row) for row in cur.fetchall()]
