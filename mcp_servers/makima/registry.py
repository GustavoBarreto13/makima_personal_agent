"""Registro de domínios expostos via MCP HTTP (mcp_servers/makima/app.py).

Ponto único de verdade sobre quais domínios estão expostos no momento. Cresceu de Nami +
Kaguya (Etapa E1) para os 11 domínios de agente (nami, kaguya, frieren, akane, komi, marin,
mai, lucy, kurisu, journal — a Violet — e yato), mais ``avisos`` (spec 082: saída dos crons
do Hermes) e ``rag`` (spec 085: porta externa do RAG local).

O domínio ``calendar`` (mcp_servers/calendar/server.py, um FastMCP já existente) não entra
aqui — não vem de um ``toolset.py`` de agente, é montado à parte por app.py. A ponte
``legacy`` (mcp_servers/makima/legacy.py, Etapa E2) deixou de ser montada em dez/2026 e o
módulo só é apagado na Etapa E7.
"""

import os
from typing import Callable

from agents.nami.tools_instructions import acompanhar as _acompanhar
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
from agents.futaba.toolset import TOOLS as _FUTABA_TOOLS
# Spec 084 — Maomao: nutrição e cuidado alimentar (Crohn).
from agents.maomao.toolset import TOOLS as _MAOMAO_TOOLS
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

# Spec 085 — porta externa do RAG local (só a biblioteca curada por padrão; ver agents/kurisu/rag_local/external_tools.py).
from agents.kurisu.rag_local.external_tools import RAG_TOOLS as _RAG_TOOLS

# Spec 089 — flashcards (leitura, criação e melhoria com desfazer). Vivem no host MCP, não no toolset ADK.
from agents.kurisu.cards.mcp_tools import CARDS_READ_TOOLS as _CARDS_READ_TOOLS
from agents.kurisu.cards.mcp_tools import CARDS_WRITE_TOOLS as _CARDS_WRITE_TOOLS


def cards_tools(write: bool | None = None) -> list[Callable]:
    """Montar as tools de flashcards que o host publica.

    A escrita nasce desligada: o push publica este host sozinho, mas quem impede o webhook e o cron de
    alcançá-la é o config do Hermes, que precisa estar atualizado antes.

    Args:
        write: Força ligar ou desligar a escrita; ``None`` lê ``KURISU_CARDS_MCP_WRITE`` (só ``1`` liga).

    Returns:
        As tools de leitura e, se ligada, as de escrita.
    """
    if write is None:
        write = os.environ.get("KURISU_CARDS_MCP_WRITE") == "1"
    return [*_CARDS_READ_TOOLS, *(_CARDS_WRITE_TOOLS if write else [])]


DOMAINS: dict[str, list[Callable]] = {
    "nami": list(_NAMI_TOOLS),
    "kaguya": _KAGUYA_TOOLS,
    "frieren": _FRIEREN_TOOLS,
    "akane": _AKANE_TOOLS,
    "komi": [*_KOMI_TOOLS, *_KOMI_KURISU_TOOLS],
    "marin": _MARIN_TOOLS,
    "mai": _MAI_TOOLS,
    "lucy": _LUCY_TOOLS,
    "kurisu": [*_KURISU_TOOLS, *_ITEM_NOTE_TOOLS, *_CADERNO_TOOLS, *cards_tools()],
    "journal": [*_JOURNAL_TOOLS, *_VIOLET_KURISU_TOOLS],
    "yato": _YATO_TOOLS,
    "futaba": _FUTABA_TOOLS,
    "maomao": _MAOMAO_TOOLS,
    "avisos": _AVISOS_TOOLS,
    "rag": _RAG_TOOLS,
}


# ---------------------------------------------------------------------------
# Endpoint agregado /mcp/makima (claude.ai / Claude Duet)
# ---------------------------------------------------------------------------
# O claude.ai aceita uma URL por conector. Para não cadastrar 11, o host expõe também um
# servidor único com as tools de todos os agentes. Como alguns nomes se repetem entre
# agentes (akane, marin e mai têm `log_watch`, `get_stats`...), cada tool ganha o prefixo
# do agente: `nami_create_transaction`, `violet_upsert_bullet`.

import re

from mcp.types import ToolAnnotations

# Chave do domínio em DOMAINS -> (prefixo da tool, rótulo mostrado na descrição).
# O pacote do diário se chama `journal`, mas a personalidade é a Violet.
AGGREGATE_PREFIX: dict[str, tuple[str, str]] = {
    "nami": ("nami", "Nami"),
    "kaguya": ("kaguya", "Kaguya"),
    "frieren": ("frieren", "Frieren"),
    "akane": ("akane", "Akane"),
    "komi": ("komi", "Komi"),
    "marin": ("marin", "Marin"),
    "mai": ("mai", "Mai"),
    "lucy": ("lucy", "Lucy"),
    "kurisu": ("kurisu", "Kurisu"),
    "journal": ("violet", "Violet"),
    "yato": ("yato", "Yato"),
    "futaba": ("futaba", "Futaba"),
    "maomao": ("maomao", "Maomao"),
}

# Domínios que NÃO entram no agregado: `avisos` é a saída interna do Hermes (crons e
# webhooks), não faz sentido numa conversa do claude.ai; `rag` é a porta externa do RAG (já coberta por `kurisu_buscar_na_base`).
AGGREGATE_EXCLUDED: frozenset[str] = frozenset({"avisos", "rag"})

# Começos de nome que indicam tool que só lê / tool que apaga ou desfaz.
_READ_ONLY_RE = re.compile(
    r"^(list|get|search|find|resolve|buscar|ler|listar|ver|show|preparar|eisenhower|habit_status|my_day)_?"
)
_DESTRUCTIVE_RE = re.compile(
    r"^(delete|remove|archive|clear|merge|mesclar|unlink|detach|cancel|excluir|apagar|undo|desfazer)_?"
)

# Exceções que o padrão acima erra (nome parece leitura, mas grava, ou o contrário).
# Chave = nome ORIGINAL da tool; valor = "read" | "write" | "destructive".
ANNOTATION_OVERRIDES: dict[str, str] = {
    # `preparar_digest_*` só lê e monta o rascunho, mas `salvar_*` grava: ficam no padrão.
    "get_pending_kaguya_digest": "read",
    # Maomao: só sugere opções (consulta o catálogo/freezer), não grava nada.
    "suggest_safe_meal": "read",
    # Maomao: apoio guiado e relatório só leem/calculam, não gravam nada.
    "difficult_meal_support": "read",
    "get_consultation_report": "read",
    # Nami: muda uma regra que vale em todos os canais; o cliente deve pedir confirmação ao dono.
    "save_instruction": "destructive",
    "answer_tip_suggestion": "destructive",
    # `resolve_*` costuma ser busca (`resolve_person`), mas estas três gravam.
    "resolve_personal_loan": "write",
    "resolve_unsaid": "write",
    "resolve_trip_orphans": "destructive",
    # Lê a base, mas marca o que foi entregue: não é só leitura.
    "preparar_dicas": "write",
    # Flashcards: grava em lote (até template de um tipo inteiro); o cliente deve pedir confirmação.
    "aplicar_melhoria_deck": "destructive",
}
# Tools que o prefixo do nome não revela como leitura (consultam, calculam ou simulam sem gravar).
for _nome in (
    "plan_my_day", "check_category_budget", "compare_payoff_priority", "query_expenses",
    "simulate_accelerated_payment", "simulate_amortization", "simulate_debt_payoff",
    "simulate_early_payoff", "simulate_goal", "preview_merge", "upcoming_birthdays", "sugerir_pessoas",
    "recommend_comfort_class", "suggest_mobility_apps", "forca_da_escrita", "padroes_emocionais",
    "refletir", "resumo_dos_valores", "revisao_da_semana", "compromissos_de_valores",
    "fetch_recent_emails", "pick_backlog_game",
    # Nami (spec 092): só calculam com as dívidas reais.
    "simulate_debt_plan", "compare_renegotiation_offer", "what_to_pay_first",
    # Flashcards (spec 089): o nome não começa com verbo de leitura, mas só consulta.
    "inspecionar_notetype_cards", "estatisticas_cards", "sugerir_cards_da_nota",
):
    ANNOTATION_OVERRIDES[_nome] = "read"


def tool_annotations(name: str) -> ToolAnnotations:
    """Montar as dicas de segurança da tool, a partir do nome original dela.

    O claude.ai usa essas dicas para decidir quando pedir confirmação ao usuário.

    Args:
        name: Nome da função da tool, sem prefixo (ex.: ``delete_task``).

    Returns:
        ``readOnlyHint`` para leituras, ``destructiveHint`` para o que apaga ou desfaz
        e, para o resto (gravações comuns), só ``readOnlyHint=False``.

    Example:
        >>> tool_annotations("delete_task").destructiveHint
        True
        >>> tool_annotations("list_accounts").readOnlyHint
        True
    """
    # Primeiro olha a lista de exceções, depois o padrão do nome.
    tipo = ANNOTATION_OVERRIDES.get(name)
    if tipo is None:
        if _DESTRUCTIVE_RE.match(name):
            tipo = "destructive"
        elif _READ_ONLY_RE.match(name):
            tipo = "read"
        else:
            tipo = "write"
    if tipo == "read":
        return ToolAnnotations(readOnlyHint=True)
    return ToolAnnotations(readOnlyHint=False, destructiveHint=(tipo == "destructive"))


# Spec 092 (FR-079): as instruções de conversa do dono acompanham toda LEITURA da Nami. É aqui, num ponto só, para
# valer igual em /mcp/nami (Hermes) e no agregado (claude.ai) sem repetir nada nas tools.
DOMAINS["nami"] = [
    _acompanhar(tool) if tool_annotations(tool.__name__).readOnlyHint else tool for tool in DOMAINS["nami"]
]
