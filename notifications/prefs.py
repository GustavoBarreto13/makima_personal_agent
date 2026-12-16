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
