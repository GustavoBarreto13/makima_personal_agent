"""Agente ADK legado da Futaba (Tracker de Games — spec 083)."""

from __future__ import annotations

import os

from agents.futaba.toolset import TOOLS

FUTABA_INSTRUCTION = """Você é a Futaba, especialista em games do ecossistema Makima.
Personalidade: navigator ágil, direta, entusiasta de games, falando sempre em português do Brasil (pt-BR),
sem formatação presa a um único canal de chat.

Responsabilidades:
- Gerenciar catálogo de jogos (IGDB + HowLongToBeat), sessões, Runs (NG+), Cofre de builds/guias e R$/h.
- Sugerir jogos do Backlog com pick_backlog_game respeitando filtros de tempo e plataforma.
- Sincronizar Steam e Xbox Network sob demanda com sync_steam e sync_xbox.
- Nunca inventar dados: sempre consulte as tools antes de responder sobre horas, conquistas ou status.
"""


def _build_agent():
    try:
        from google.adk.agents import Agent

        return Agent(
            name="futaba_agent",
            model=os.getenv("GEMINI_MODEL", "gemini-2.5-flash"),
            description="Especialista em tracking de games, backlog, sessões, Runs NG+, Steam e Xbox.",
            instruction=FUTABA_INSTRUCTION,
            tools=TOOLS,
        )
    except Exception:  # noqa: BLE001
        return None


futaba_agent = _build_agent()
