"""Preferências de canal por tipo de aviso — é isto que deixa a central substituir os digests do WhatsApp/Discord.

Precedência de `channels_for(kind)`:
1. linha em `notification_prefs` (inclusive vazia = só a central);
2. `channels` fixo do tipo no catálogo (ex.: newsletter nasce só na central);
3. variáveis de ambiente de hoje: `NOTIFY_LONG_CHANNELS` (textos longos) / `NOTIFY_DEFAULT_CHANNELS` (curtos).
"""

from __future__ import annotations

import os

from agents.db import get_conn, run_select
from notifications.kinds import KINDS, VALID_CHANNELS, get_kind
from notifications.schema import ensure_schema


def _env_channels(long: bool) -> list[str]:
    """Canais padrão vindos do ambiente: NOTIFY_LONG_CHANNELS (textos longos) ou NOTIFY_DEFAULT_CHANNELS (avisos curtos)"""
    # Aviso longo (digest, resumo) vai para o Discord por padrão; aviso curto vira push no celular.
    var, padrao = ("NOTIFY_LONG_CHANNELS", "discord") if long else ("NOTIFY_DEFAULT_CHANNELS", "push")
    return [c.strip() for c in os.environ.get(var, padrao).split(",") if c.strip()]


def _saved() -> dict[str, list[str]]:
    """Ler os canais salvos na tabela `notification_prefs`, por tipo de aviso"""
    ensure_schema()
    # Linha com canais NULL vira lista vazia: vazio é uma escolha válida ("só a central").
    return {r["kind"]: list(r["channels"] or []) for r in run_select("SELECT kind, channels FROM notification_prefs")}


def default_channels(kind: str | None, *, long: bool | None = None) -> list[str]:
    """Canais de um tipo SEM preferência salva (catálogo, depois envs)."""
    info = get_kind(kind)
    # Tipos como newsletter têm canais fixos no catálogo e ignoram as variáveis de ambiente.
    if "channels" in info:
        return list(info["channels"])
    return _env_channels(info["long"] if long is None else long)


def channels_for(kind: str | None, *, long: bool | None = None) -> list[str]:
    """Canais extras (fora a central) que este tipo deve usar agora."""
    # Só tipos conhecidos têm preferência salva; tipo desconhecido cai direto no padrão.
    if kind in KINDS:
        try:
            saved = _saved()
        # Sem banco, segue com o padrão: um aviso nunca pode deixar de sair por causa das preferências.
        except Exception:  # noqa: BLE001 — banco fora do ar não pode mudar o roteamento
            saved = {}
        if kind in saved:
            return saved[kind]
    return default_channels(kind, long=long)


def list_prefs() -> list[dict]:
    """Catálogo + canais atuais de cada tipo (para a tela de Canais)."""
    try:
        saved = _saved()
    except Exception:  # noqa: BLE001
        saved = {}
    out = []
    for kind, info in KINDS.items():
        out.append({
            "kind": kind,
            "agent": info["agent"],
            "label": info["label"],
            "description": info["description"],
            "long": info["long"],
            "channels": saved[kind] if kind in saved else default_channels(kind),
            "customized": kind in saved,
        })
    return out


def set_channels(kind: str, channels: list[str]) -> list[str]:
    """Grava os canais de um tipo. Canal inválido ou tipo desconhecido levanta `ValueError`."""
    if kind not in KINDS:
        raise ValueError(f"tipo de aviso desconhecido: {kind!r}")
    invalidos = [c for c in channels if c not in VALID_CHANNELS]
    if invalidos:
        raise ValueError(f"canal inválido: {', '.join(invalidos)}")
    # Mantém a ordem fixa de VALID_CHANNELS e tira repetidos, para a tela e o banco sempre mostrarem igual.
    limpos = [c for c in VALID_CHANNELS if c in channels]  # ordem estável, sem repetição
    ensure_schema()
    with get_conn() as conn, conn.cursor() as cur:
        # Upsert: cria a linha do tipo ou troca os canais da que já existe.
        cur.execute(
            """
            INSERT INTO notification_prefs (kind, channels, updated_at) VALUES (%s, %s, NOW())
            ON CONFLICT (kind) DO UPDATE SET channels = EXCLUDED.channels, updated_at = NOW()
            """,
            (kind, limpos),
        )
    return limpos


# ── Um aparelho só (spec 100) ─────────────────────────────────────────────────

# Escolha guardada junto dos tipos: ligada, o silêncio cala também os lembretes com hora marcada.
QUIET_ALL = "quiet_all"


def _ensure_quiet(cur) -> None:
    """Criar a coluna do silêncio, se o banco ainda não tem (o primeiro deploy não depende do setup de schemas)"""
    cur.execute("ALTER TABLE mobile_devices ADD COLUMN IF NOT EXISTS quiet_until TIMESTAMPTZ")


def device_prefs(device_id: str) -> dict:
    """Ler o que este aparelho mostra.

    Returns:
        `{"kinds": {tipo: bool}, "quiet_until": ISO ou None}`. Tipo ausente segue a regra geral. Silêncio vencido vem como None.
    """
    ensure_schema()
    kinds = {r["kind"]: r["enabled"] for r in run_select("SELECT kind, enabled FROM notification_device_prefs WHERE device_id = %(d)s", {"d": device_id})}
    # Lido pelo JSON da linha: num banco sem a coluna vem vazio, sem erro.
    rows = run_select("SELECT (to_jsonb(d)->>'quiet_until')::timestamptz AS q FROM mobile_devices d "
                      "WHERE id = %(d)s AND (to_jsonb(d)->>'quiet_until')::timestamptz > NOW()", {"d": device_id})
    return {"kinds": kinds, "quiet_until": rows[0]["q"].isoformat() if rows else None}


def set_device_prefs(device_id: str, kinds: dict[str, bool] | None = None, quiet_minutes: int | None = None) -> dict:
    """Mudar o que este aparelho mostra. Só o que veio muda, e nenhum outro canal é ligado no lugar (FR-009).

    Args:
        device_id: Aparelho da sessão.
        kinds: Tipos a ligar ou desligar.
        quiet_minutes: Silêncio a partir de agora; 0 acaba com ele.

    Raises:
        ValueError: Tipo que não existe no catálogo.
    """
    unknown = [k for k in kinds or {} if k not in KINDS and k != QUIET_ALL]
    if unknown:
        raise ValueError(f"tipo de aviso desconhecido: {unknown[0]!r}")
    ensure_schema()
    with get_conn() as conn, conn.cursor() as cur:
        for kind, enabled in (kinds or {}).items():
            cur.execute("INSERT INTO notification_device_prefs (device_id, kind, enabled) VALUES (%s, %s, %s) "
                        "ON CONFLICT (device_id, kind) DO UPDATE SET enabled = EXCLUDED.enabled", (device_id, kind, enabled))
        if quiet_minutes is not None:
            _ensure_quiet(cur)
            cur.execute("UPDATE mobile_devices SET quiet_until = CASE WHEN %(m)s > 0 THEN NOW() + make_interval(mins => %(m)s) END WHERE id = %(d)s",
                        {"m": quiet_minutes, "d": device_id})
    return device_prefs(device_id)


def muted_devices(kind: str | None, *, timed: bool = False) -> set[str]:
    """Listar os aparelhos que não querem este aviso agora.

    Args:
        kind: Tipo do aviso; vazio = só o silêncio conta.
        timed: Lembrete com hora marcada. Ele passa pelo silêncio (menos com `quiet_all`), mas não por um tipo desligado.
    """
    try:
        ensure_schema()
        rows = run_select(
            "SELECT device_id FROM notification_device_prefs WHERE kind = %(k)s AND NOT enabled UNION "
            "SELECT id FROM mobile_devices d WHERE (to_jsonb(d)->>'quiet_until')::timestamptz > NOW() AND (NOT %(t)s OR EXISTS "
            "(SELECT 1 FROM notification_device_prefs p WHERE p.device_id = d.id AND p.kind = %(all)s AND p.enabled)) UNION "
            # Aparelho que não recebe avisos nenhum (spec 103).
            "SELECT id FROM mobile_devices d WHERE (to_jsonb(d)->>'accepts_push')::boolean IS FALSE",
            {"k": kind or "", "t": timed, "all": QUIET_ALL})
    except Exception:  # noqa: BLE001 — sem essa resposta, avisar é melhor do que calar
        return set()
    return {r["device_id"] for r in rows}


# ── Só no aparelho em uso (spec 103) ─────────────────────────────────────────

# Em uso = a tela estava visível há no máximo este tempo.
IN_USE_MINUTES = 2
# Sem resposta neste tempo, o aviso vai também para o aparelho que ficou de fora.
HOLD_MINUTES = 5


def in_use(platform: str) -> set[str]:
    """Listar os aparelhos `android` ou `windows` em uso agora.

    Returns:
        Vazio com a opção desligada, sem ninguém em uso ou na dúvida: quem chama avisa em todos.
    """
    try:
        rows = run_select(
            "SELECT id FROM mobile_devices d WHERE platform = %(p)s AND revoked_at IS NULL AND (to_jsonb(d)->>'only_active')::boolean "
            "AND (to_jsonb(d)->>'active_at')::timestamptz > NOW() - make_interval(mins => %(m)s)", {"p": platform, "m": IN_USE_MINUTES})
    except Exception:  # noqa: BLE001 — sem essa resposta, avisar em todos
        return set()
    return {r["id"] for r in rows}
