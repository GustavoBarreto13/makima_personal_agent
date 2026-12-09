"""Registro de domínios expostos via MCP HTTP (mcp_servers/makima/app.py).

Ponto único de verdade sobre quais domínios estão expostos no momento. Cresceu de Nami +
Kaguya (Etapa E1) para os 9 domínios de agente (Etapa E6) e depois para os 10, com a
ativação da Violet (agents/journal — chave "journal", personalidade "Violet").

Os domínios ``calendar`` (mcp_servers/calendar/server.py, um FastMCP já existente) e
``legacy`` (mcp_servers/makima/legacy.py, Etapa E2) não entram aqui — não vêm de um
``toolset.py`` de agente, são montados à parte por app.py.
"""

from typing import Callable

from agents.nami.toolset import TOOLS as _NAMI_TOOLS
from agents.kaguya.toolset import TOOLS as _KAGUYA_TOOLS
from agents.frieren.toolset import TOOLS as _FRIEREN_TOOLS
from agents.akane.toolset import TOOLS as _AKANE_TOOLS
from agents.komi.toolset import TOOLS as _KOMI_TOOLS
from agents.marin.toolset import TOOLS as _MARIN_TOOLS
from agents.mai.toolset import TOOLS as _MAI_TOOLS
from agents.lucy.toolset import TOOLS as _LUCY_TOOLS
from agents.kurisu.toolset import TOOLS as _KURISU_TOOLS
from agents.journal.toolset import TOOLS as _JOURNAL_TOOLS
from agents.yato.toolset import TOOLS as _YATO_TOOLS
# Spec 082 — o Hermes manda avisos para a Central de Avisos (única saída dos crons/webhooks pensantes).
from agents.avisos.toolset import TOOLS as _AVISOS_TOOLS
# Spec 076 — Conselho, Revisão semanal e leitura emocional da Violet vivem na Kurisu (dona do
# RAG); entram no domínio journal aqui, para agents/journal continuar sem depender da Kurisu.
from agents.kurisu.violet_tools import VIOLET_KURISU_TOOLS as _VIOLET_KURISU_TOOLS
# Spec 077 — o resumo de IA da Memória das pessoas vive na Kurisu; entra no domínio komi aqui, para
# agents/komi continuar sem depender da Kurisu.
from agents.kurisu.komi_tools import KOMI_KURISU_TOOLS as _KOMI_KURISU_TOOLS
# Spec 080 — "anota que…": acrescenta texto à nota do Caderno de um livro/filme/anime/série/pessoa. Só no host MCP: o
# kurisu_agent (ADK, legado) continua somente leitura e não recebe esta tool.
from agents.kurisu.item_note_tools import ITEM_NOTE_TOOLS as _ITEM_NOTE_TOOLS
# Spec 080, fatia 6 — criar/buscar/ler/acrescentar notas do Caderno (e à nota do dia). Mesma regra: só no host MCP.
from agents.kurisu.caderno_tools import CADERNO_TOOLS as _CADERNO_TOOLS

DOMAINS: dict[str, list[Callable]] = {
    "nami": _NAMI_TOOLS,
    "kaguya": _KAGUYA_TOOLS,
    "frieren": _FRIEREN_TOOLS,
    "akane": _AKANE_TOOLS,
    "komi": [*_KOMI_TOOLS, *_KOMI_KURISU_TOOLS],
    "marin": _MARIN_TOOLS,
    "mai": _MAI_TOOLS,
    "lucy": _LUCY_TOOLS,
    "kurisu": [*_KURISU_TOOLS, *_ITEM_NOTE_TOOLS, *_CADERNO_TOOLS],
    "journal": [*_JOURNAL_TOOLS, *_VIOLET_KURISU_TOOLS],
    "yato": _YATO_TOOLS,
    "avisos": _AVISOS_TOOLS,
}
