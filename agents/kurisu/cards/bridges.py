"""Pontes que viram flashcards: Caderno → cards (T057) e Tutor de inglês → card (T058) da spec 089.

Regra das duas: a origem fica em ``anki_notes.source_ref`` e tudo tem Desfazer (:func:`desfazer_ponte`).
No Caderno a IA só **propõe**; nada é gravado até a pessoa aprovar.

Usage:
    >>> from agents.kurisu.cards import bridges
    >>> proposta = bridges.sugerir_cards_da_nota("id-da-nota")   # não grava
    >>> bridges.criar_cards_da_nota("id-da-nota", 1, proposta["sugestoes"])   # depois do "pode criar"
"""

from __future__ import annotations

import html
import logging
import uuid
from typing import Any

import psycopg2.extras

from agents.kurisu import tutor
from agents.kurisu.cards import mcp_tools, media, tools
from agents.kurisu.notes import ai, tools as notes_tools

logger = logging.getLogger("kurisu.cards.bridges")

MAX_SUGESTOES = 10
TUTOR_DECK = "Inglês::Tutor"
# Tipos de nota nativos, identificados pelo anki_mid reservado (ver schema_pg.sql).
_BASICO_MID = -1

_SCHEMA = {"type": "object", "properties": {"cards": {"type": "array", "items": {
    "type": "object", "properties": {"frente": {"type": "string"}, "verso": {"type": "string"}},
    "required": ["frente", "verso"]}}}, "required": ["cards"]}


def _html(text: Any) -> str:
    """Texto puro → HTML de campo (o que for ``<tag>`` aparece como texto e quebras viram ``<br>``)."""
    return html.escape(str(text or "").strip(), quote=False).replace("\n", "<br>")


def _basic_type_id() -> int:
    """Id do tipo de nota "Básico" (Frente/Verso)."""
    with tools._cursor() as cur:  # noqa: SLF001
        cur.execute("SELECT id FROM anki_notetypes WHERE anki_mid = %s AND deleted_at IS NULL", (_BASICO_MID,))
        row = cur.fetchone()
    if not row:
        raise tools._Fail("O tipo de nota Básico não existe mais.")  # noqa: SLF001
    return row["id"]


# ── Caderno → cards ──────────────────────────────────────────────────────────────────────────────────────────

def sugerir_cards_da_nota(note_id: str, limite: int = 5) -> dict:
    """Propor flashcards a partir de uma nota do Caderno, **sem gravar nada**.

    Args:
        note_id: ID da nota do Caderno.
        limite: Quantos cards propor (1 a 10).

    Returns:
        ``{"status": "ok", "note_id", "note_title", "sugestoes": [{"frente", "verso"}]}`` ou erro.
    """
    found = notes_tools.get_note(note_id)
    if found["status"] != "ok":
        return found
    note = found["note"]
    text = ai.excerpt(note["body_md"], ai.ACTION_CHARS)
    if not text:
        return tools._err("A nota está vazia; não há o que virar flashcard.")  # noqa: SLF001
    wanted = max(1, min(int(limite), MAX_SUGESTOES))
    prompt = (f"Crie até {wanted} flashcards (pergunta curta na frente, resposta curta no verso) a partir da nota "
              f"\"{note['title']}\". Uma ideia por card, só com o que está no texto, no idioma da nota. "
              f"Responda em JSON.\n{ai._DATA_RULE}\n\nNOTA:\n{text}")  # noqa: SLF001
    try:
        raw = ai._json(prompt, _SCHEMA).get("cards") or []  # noqa: SLF001
    except Exception:  # noqa: BLE001 — serviço de IA externo: qualquer falha vira mensagem, sem gravar
        logger.warning("Cards: falha ao sugerir flashcards da nota.", exc_info=True)
        return tools._err("Não consegui sugerir cards agora. Tente de novo em instantes.")  # noqa: SLF001
    pairs = [{"frente": str(c.get("frente") or "").strip(), "verso": str(c.get("verso") or "").strip()}
             for c in raw if isinstance(c, dict)]
    return {"status": "ok", "note_id": note_id, "note_title": note["title"],
            "sugestoes": [p for p in pairs if p["frente"] and p["verso"]][:wanted]}


@tools._reject_nul  # noqa: SLF001
def criar_cards_da_nota(note_id: str, deck_id: int, cards: list, client_op_id: str | None = None) -> dict:
    """Criar os cards que a pessoa aprovou, com ``source_ref`` apontando para a nota (tudo ou nada).

    Args:
        note_id: Nota de origem.
        deck_id: Baralho.
        cards: ``[{"frente": str, "verso": str}]`` (1 a 10), texto puro.
        client_op_id: UUID do pedido; repetir não cria de novo.

    Returns:
        ``{"status": "ok", "duplicate", "lote_id", "note_ids", "revision_ids"}`` ou erro.
        Desfazer: ``desfazer_ponte(lote_id)``.
    """
    if not isinstance(cards, list) or not 1 <= len(cards) <= MAX_SUGESTOES or not all(
            isinstance(c, dict) and str(c.get("frente") or "").strip() and str(c.get("verso") or "").strip()
            for c in cards):
        return tools._err(f"Envie de 1 a {MAX_SUGESTOES} cards, cada um com frente e verso.")  # noqa: SLF001
    found = notes_tools.get_note(note_id)
    if found["status"] != "ok":
        return found
    try:
        result = mcp_tools._create(  # noqa: SLF001
            _basic_type_id(), deck_id, [{"campos": {"Frente": _html(c["frente"]), "Verso": _html(c["verso"])}}
                                        for c in cards],
            False, None, None, None, None, client_op_id, source_ref={"domain": "kurisu_note", "id": note_id})
    except tools._Fail as fail:  # noqa: SLF001
        return tools._err(fail.message, fail.status)  # noqa: SLF001
    return {k: v for k, v in result.items() if k != "avisos"}


# ── Tutor de inglês → card ───────────────────────────────────────────────────────────────────────────────────

def _existing_tutor_card(cur: Any, analysis_id: int) -> dict | None:
    """Card vivo já criado para esta correção (clicar duas vezes não duplica)."""
    cur.execute(
        "SELECT n.id AS note_id, r.batch_id, (SELECT d.id FROM anki_note_revisions d"
        " WHERE d.batch_id = r.batch_id AND d.reason = 'deck_create') AS deck_revision_id"
        " FROM anki_notes n JOIN anki_note_revisions r ON r.note_id = n.id AND r.reason = 'note_create'"
        " WHERE n.deleted_at IS NULL AND n.source_ref @> %s ORDER BY n.id LIMIT 1",
        (psycopg2.extras.Json({"domain": "violet_bullet", "analysis_id": analysis_id}),))
    row = cur.fetchone()
    if not row:
        return None
    return {"status": "ok", "duplicate": True, "note_id": row["note_id"], "lote_id": str(row["batch_id"]),
            "deck_revision_id": row["deck_revision_id"], "avisos": []}


def _tutor_back(analysis: dict) -> str:
    """Verso do card: o que foi escrito, cada correção explicada e o resumo do Tutor."""
    parts = [f"<i>Você escreveu:</i> {_html(analysis.get('original_text'))}"]
    for error in analysis.get("errors") or []:
        parts.append(f"<b>{_html(error.get('wrong'))}</b> → <b>{_html(error.get('right'))}</b>: "
                     f"{_html(error.get('explanation'))}")
    if analysis.get("summary"):
        parts.append(_html(analysis["summary"]))
    return "<br>".join(parts)


def criar_card_do_tutor(bullet_id: int, deck_id: int | None = None) -> dict:
    """Criar um card a partir da última correção de inglês de um bullet, com áudio da frase natural.

    A frase natural vai para a frente (com ``edge-tts``) e a explicação para o verso. Sem voz disponível,
    o card é criado sem áudio e a resposta traz um aviso.

    Args:
        bullet_id: Bullet do diário que o Tutor já corrigiu.
        deck_id: Baralho; sem ele, usa (ou cria) ``Inglês::Tutor``.

    Returns:
        ``{"status": "ok", "duplicate", "note_id", "lote_id", "deck_revision_id", "avisos"}`` ou erro.
        Desfazer: ``desfazer_ponte(lote_id, deck_revision_id)``.
    """
    analysis = tutor.get_bullet_analysis(bullet_id)
    if not analysis:
        return tools._err("Correção do Tutor não encontrada para este texto.", "not_found")  # noqa: SLF001
    if analysis.get("language") != "en":
        return tools._err("Só correções de inglês viram card por aqui.")  # noqa: SLF001
    phrase = str(analysis.get("natural_rewrite") or analysis.get("corrected_text") or "").strip()
    if not phrase:
        return tools._err("A correção não tem uma frase para virar card.")  # noqa: SLF001
    with tools._cursor() as cur:  # noqa: SLF001
        found = _existing_tutor_card(cur, analysis["id"])
    if found:
        return found

    # Áudio antes de abrir a transação: a internet pode demorar.
    audio = media.generate_tts(phrase, "en")
    avisos = [] if audio["status"] == "ok" else [f"Card criado sem áudio: {audio['message']}"]
    front = _html(phrase) + (f" {audio['tag']}" if audio["status"] == "ok" else "")
    fields = {"Frente": front, "Verso": _tutor_back(analysis)}

    deck_revision_id = None
    lote = str(uuid.uuid4())
    source_ref = {"domain": "violet_bullet", "id": bullet_id, "analysis_id": analysis["id"]}
    try:
        notetype_id = _basic_type_id()
        with tools._cursor() as cur:  # noqa: SLF001
            # Trava por correção: dois cliques simultâneos não criam dois cards.
            cur.execute("SELECT pg_advisory_xact_lock(789057, %s)", (analysis["id"],))
            found = _existing_tutor_card(cur, analysis["id"])
            if found:
                return found
            # Baralho e card na mesma transação: falha ou repetição não deixam baralho vazio para trás.
            if deck_id is None:
                # Outra correção pode estar criando o mesmo baralho agora: espera o commit dela e relê.
                cur.execute("SELECT pg_advisory_xact_lock(789058, 0)")
                deck_id, deck_revision_id = mcp_tools._create_deck_path(cur, TUTOR_DECK, "en", lote)  # noqa: SLF001
            note_id = tools._create_note(cur, notetype_id, fields, deck_id, ["tutor"], None, source_ref, "")  # noqa: SLF001
            media.sync_note_media(cur, note_id, fields)
            tools._log_note_action(cur, note_id, "note_create", {"note": None, "cards": []}, lote,  # noqa: SLF001
                                   tools._fingerprint("tutor", analysis["id"]), "user")  # noqa: SLF001
    except tools._Fail as fail:  # noqa: SLF001
        return tools._err(fail.message, fail.status)  # noqa: SLF001
    return {"status": "ok", "duplicate": False, "note_id": note_id, "lote_id": lote,
            "deck_revision_id": deck_revision_id, "avisos": avisos}


# ── Desfazer ─────────────────────────────────────────────────────────────────────────────────────────────────

def desfazer_ponte(lote_id: str, deck_revision_id: int | None = None) -> dict:
    """Desfazer os cards criados por uma ponte e, se ela criou o baralho e ele ficou vazio, o baralho.

    Args:
        lote_id: Devolvido pela criação.
        deck_revision_id: Devolvido quando a criação também criou o baralho.

    Returns:
        ``{"status": "ok", "duplicate", "lote_id", "desfeitas", "baralho_removido"}``, ``conflict`` ou erro.
        Uma revisão de baralho que não é deste lote é recusada antes de desfazer qualquer coisa.
    """
    if deck_revision_id is not None:
        with tools._cursor() as cur:  # noqa: SLF001
            cur.execute("SELECT 1 FROM anki_note_revisions WHERE id = %s AND reason = 'deck_create'"
                        " AND batch_id::text = %s", (deck_revision_id, str(lote_id).strip().lower()))
            if not cur.fetchone():
                return tools._err("Essa revisão de baralho não pertence a este lote.")  # noqa: SLF001
    result = mcp_tools.desfazer_acao_cards(lote_id=lote_id)
    if result["status"] != "ok":
        return result
    removed = False
    if deck_revision_id is not None:
        # Baralho que já recebeu outros cards fica: os cards desta ponte já foram desfeitos.
        removed = mcp_tools.desfazer_acao_cards(revision_id=deck_revision_id)["status"] == "ok"
    return {**result, "baralho_removido": removed}
