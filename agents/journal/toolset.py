"""Lista de tools públicas da Violet (diário), para exposição via MCP (mcp_servers/makima).

Extraído do conjunto de tools documentado em agents/journal/CLAUDE.md ("Tools
disponíveis") — usado tanto por agents/journal/agent.py (violet_agent) quanto por
mcp_servers/makima/registry.py. A chave do domínio MCP continua "journal" (nome do
pacote), mesma convenção das outras 9 entradas — a identidade "Violet" vive na
personalidade do agente, não no nome do módulo (mesmo padrão já usado pelo provedor de
hábito "violet_diary", que aponta para agents.journal.habit_provider).

Exclui helpers formatados especificamente para telas do webapp (set_dream, list_entries,
list_collection, list_dreams, get_stats, get_available_years) — não documentados como
tools do agente, mesmo padrão de exclusão de funções "webapp-only" usado em
Frieren/Akane/Mai.
"""

from agents.journal.tools import (
    get_or_create_page,
    upsert_bullet,
    delete_bullet,
    list_heatmap,
    list_mentions,
    get_bullets_by_mention,
    search_bullets,
    list_emotions,
    create_emotion,
    list_emotion_logs,
    create_emotion_log,
    delete_emotion_log,
    get_emotion_stats,
    set_favorite,
    list_favorite_days,
    list_letters,
    create_letter,
    seal_letter,
    delete_letter,
    unseal_letter,
    restore_letter,
)
from agents.journal.tools import update_emotion_log as _update_emotion_log
from agents.journal.tools import update_letter as _update_letter
# Spec 076 — tools pensadas para o chat (resolvem @pessoas e /referências do texto livre).
from agents.journal.chat_tools import CHAT_TOOLS
# "Não ditos" — registrar/consultar/dar desfecho ao que não foi dito para alguém.
from agents.journal.tools_unsaid import create_unsaid, list_all_unsaid, resolve_unsaid

# As duas funções abaixo são versões para o MCP de funções que recebem ``**fields``: o
# FastMCP transformava ``**fields`` num parâmetro de texto obrigatório "fields" e as
# tools nunca funcionavam pelo Hermes. Cada campo vira um parâmetro opcional; ``None``
# (não passado) não mexe. As originais seguem em agents/journal/tools.py para o webapp.


def update_emotion_log(
    log_id: int,
    emotion_id: int | None = None,
    intensity: int | None = None,
    situation: str | None = None,
    automatic_thought: str | None = None,
    adaptive_response: str | None = None,
    reappraised_intensity: int | None = None,
) -> dict:
    """Completar ou corrigir um registro emocional (só os campos passados mudam).

    Args:
        log_id: ID do registro (de ``list_emotion_logs``/``listar_registros_emocionais``).
        emotion_id: Nova emoção (de ``list_emotions``).
        intensity: Intensidade 0–10.
        situation: O que aconteceu.
        automatic_thought: Pensamento automático.
        adaptive_response: Resposta adaptativa (o pensamento alternativo).
        reappraised_intensity: Intensidade 0–10 depois de reavaliar.

    Returns:
        ``{"status": "ok", "log": {...}}`` ou ``{"status": "error", "message": str}``.
    """
    candidatos = {
        "emotion_id": emotion_id, "intensity": intensity, "situation": situation,
        "automatic_thought": automatic_thought, "adaptive_response": adaptive_response,
        "reappraised_intensity": reappraised_intensity,
    }
    campos = {chave: valor for chave, valor in candidatos.items() if valor is not None}
    return _update_emotion_log(log_id, **campos)


def update_letter(
    letter_id: int,
    recipient: str | None = None,
    title: str | None = None,
    body: str | None = None,
    font: str | None = None,
    person_ids: list[str] | None = None,
    deliver_on: str | None = None,
    clear_deliver_on: bool = False,
) -> dict:
    """Editar uma carta em rascunho (só os campos passados mudam; lacrada não muda).

    Args:
        letter_id: ID da carta (de ``listar_cartas``).
        recipient: Destinatário.
        title: Título.
        body: Texto inteiro da carta (substitui o texto atual).
        font: ``normal``, ``roteiro`` ou ``cursiva``.
        person_ids: Pessoas da Komi vinculadas; passada, SUBSTITUI os vínculos atuais.
        deliver_on: Data de entrega ``AAAA-MM-DD`` (depois de hoje) da carta para o futuro.
        clear_deliver_on: ``True`` tira a data de entrega (a carta deixa de ser "pro futuro").

    Returns:
        ``{"status": "ok", "letter": {...}}`` ou ``{"status": "error", "message": str}``.
    """
    candidatos = {"recipient": recipient, "title": title, "body": body, "font": font}
    campos = {chave: valor for chave, valor in candidatos.items() if valor is not None}
    # Como `None` significa "não mexer", apagar a data precisa de um pedido próprio.
    if clear_deliver_on and deliver_on is not None:
        return {"status": "error", "message": "use deliver_on ou clear_deliver_on, não os dois"}
    if clear_deliver_on:
        campos["deliver_on"] = None
    elif deliver_on is not None:
        campos["deliver_on"] = deliver_on
    return _update_letter(letter_id, person_ids=person_ids, **campos)


from agents.kurisu.revisao_hermes import preparar_revisao_semanal, salvar_revisao_semanal

TOOLS = [
    get_or_create_page,
    upsert_bullet,
    delete_bullet,
    list_heatmap,
    list_mentions,
    get_bullets_by_mention,
    search_bullets,
    list_emotions,
    create_emotion,
    list_emotion_logs,
    create_emotion_log,
    update_emotion_log,
    delete_emotion_log,
    get_emotion_stats,
    set_favorite,
    list_favorite_days,
    list_letters,
    create_letter,
    update_letter,
    seal_letter,
    delete_letter,
    # Desfazer do lacre e do apagar. `open_letter` fica de fora de propósito: abrir antes não tem
    # volta, então só acontece na tela, com confirmação.
    unseal_letter,
    restore_letter,
    create_unsaid,
    list_all_unsaid,
    resolve_unsaid,
    *CHAT_TOOLS,
    # Spec 082: revisão semanal escrita pelo Hermes (conforme MOTOR_VIOLET_WEEKLY_REVIEW).
    preparar_revisao_semanal,
    salvar_revisao_semanal,
]
