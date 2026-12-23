"""Router dos flashcards da Kurisu (spec 089): baralhos, presets, fila, revisão, importação e mídia.

Cada endpoint embrulha uma função de ``agents/kurisu/cards/``. Todas as rotas exigem sessão
(``Depends(require_user)``). Erros das tools viram HTTP sem vazar SQL nem stacktrace:
``error`` → 400, ``not_found`` (e "não encontrado") → 404, ``conflict`` → 409.

Usage:
    # Em main.py:
    from webapp.backend.routers import kurisu_cards as kurisu_cards_router
    app.include_router(kurisu_cards_router.router, prefix="/api/kurisu/cards", tags=["kurisu-cards"])
"""

import math
import os
import re
import tempfile
from typing import Annotated, Literal, Optional
from urllib.parse import quote
from uuid import UUID

from fastapi import APIRouter, Depends, File, HTTPException, Query, Request, Response, UploadFile
from fastapi.responses import FileResponse, JSONResponse
from fastapi.routing import APIRoute
from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, StrictBool, StrictInt, model_validator
from starlette.background import BackgroundTask
from starlette.concurrency import run_in_threadpool

from agents.kurisu.cards import (bridges, browser, exporter, filtered, importer, improvements, maintenance, media,
                                 optimizer, schema as cards_schema, structure_undo, sync, tools)
from webapp.backend.deps import require_user


class _CardsRoute(APIRoute):
    """Converte ``SchemaLockTimeout`` de qualquer rota de cards em HTTP 503 com ``Retry-After``."""

    def get_route_handler(self):
        original = super().get_route_handler()

        async def handler(request: Request) -> Response:
            try:
                return await original(request)
            except cards_schema.SchemaLockTimeout as exc:
                return JSONResponse(
                    status_code=503,
                    content={"detail": str(exc)},
                    headers={"Retry-After": str(exc.retry_after)},
                )

        return handler


router = APIRouter(dependencies=[Depends(require_user)], route_class=_CardsRoute)

_STATUS = {"error": 400, "not_found": 404, "conflict": 409, "unavailable": 503}


def _check_result(result: dict) -> dict:
    """Converte o ``status`` de uma tool em HTTP (400/404/409/503); ``ok`` passa."""
    status = result.get("status", "ok")
    if status == "ok":
        return result
    message = result.get("message", "Erro desconhecido")
    code = _STATUS.get(status, 400)
    if code == 400 and "não encontrad" in message.lower():
        code = 404
    headers = {"Retry-After": str(max(1, int(result.get("retry_after") or 30)))} if code == 503 else None
    raise HTTPException(status_code=code, detail=message, headers=headers)


# ── modelos ───────────────────────────────────────────────────────────────────────────────────────────────────

def _has_non_finite(data: object) -> bool:
    """Diz se há ``NaN`` ou infinito em qualquer ponto do corpo recebido."""
    if isinstance(data, float):
        return not math.isfinite(data)
    if isinstance(data, dict):
        return any(map(_has_non_finite, data.values()))
    return isinstance(data, list) and any(map(_has_non_finite, data))


class _Body(BaseModel):
    """Base dos corpos: texto com NUL ou surrogate solto vira 422 (o banco não guarda; nada de 500)."""

    @model_validator(mode="before")
    @classmethod
    def _sem_nul(cls, data: object) -> object:
        """Recusa NUL em qualquer texto do corpo, inclusive dentro de listas e dicionários."""
        if _has_non_finite(data):  # NaN/Infinity passam pelo json.loads e quebrariam a resposta de erro (500)
            raise HTTPException(status_code=422, detail="Os números precisam ser finitos.")
        if tools.has_bad_text(data):
            # HTTPException e não ValueError: o 422 padrão repete o corpo recebido, e um surrogate não
            # cabe em UTF-8 (a própria resposta de erro viraria 500).
            raise HTTPException(status_code=422, detail="O texto contém um caractere inválido.")
        return data


class DeckCreate(_Body):
    """Criar baralho."""
    name: str = Field(..., max_length=300)
    preset_id: Optional[int] = None
    lang: Optional[str] = Field(None, max_length=20)
    description_md: str = Field("", max_length=20_000)


class DeckPatch(_Body):
    """Editar baralho (só os campos enviados)."""
    model_config = ConfigDict(extra="forbid")
    name: Optional[str] = Field(None, max_length=300)
    preset_id: Optional[int] = None
    lang: Optional[str] = Field(None, max_length=20)
    description_md: Optional[str] = Field(None, max_length=20_000)
    rag_indexed: Optional[bool] = None
    collapsed: Optional[bool] = None


class OverrideBody(_Body):
    """Limites "só hoje" (``null`` remove)."""
    new_today: Optional[int] = Field(None, ge=0, le=100_000)
    reviews_today: Optional[int] = Field(None, ge=0, le=100_000)


Step = Annotated[int, Field(ge=1, le=tools.MAX_STEP_SECONDS)]  # segundos; no máximo 1 ano


class PresetFields(_Body):
    """Campos de um preset (todos opcionais; a validação fina é das tools)."""
    model_config = ConfigDict(extra="forbid")
    new_per_day: Optional[int] = None
    reviews_per_day: Optional[int] = None
    learning_steps_sec: Optional[list[Step]] = None
    relearning_steps_sec: Optional[list[Step]] = None
    desired_retention: Optional[float] = None
    fsrs_weights: Optional[list[float]] = None
    max_interval_days: Optional[int] = None
    easy_days: Optional[list[float]] = None
    bury_new_siblings: Optional[bool] = None
    bury_review_siblings: Optional[bool] = None
    bury_interday_learning_siblings: Optional[bool] = None
    leech_threshold: Optional[int] = None
    leech_action: Optional[str] = None
    review_sort_order: Optional[str] = None
    new_mix_mode: Optional[str] = None
    autoplay_audio: Optional[bool] = None


class PresetCreate(PresetFields):
    """Criar preset."""
    name: str = Field(..., max_length=120)


class PresetPatch(PresetFields):
    """Editar preset."""
    name: Optional[str] = Field(None, max_length=120)


class OptimizeApply(_Body):
    """Aplicar pesos calibrados (só com aprovação)."""
    model_config = ConfigDict(extra="forbid")
    weights: list[float] = Field(..., max_length=21)
    aprovado: StrictBool


class SimulateBody(_Body):
    """Simular carga diária (tudo opcional)."""
    model_config = ConfigDict(extra="forbid")
    retentions: Optional[list[Annotated[float, Field(ge=0.70, le=0.99)]]] = Field(None, min_length=1, max_length=8)
    days: int = Field(90, ge=30, le=365)
    weights: Optional[list[float]] = Field(None, max_length=21)


class ConfigPatch(_Body):
    """Configuração global (só os campos enviados)."""
    model_config = ConfigDict(extra="forbid")
    rollover_hour: Optional[int] = None
    learn_ahead_min: Optional[int] = None
    two_button_mode: Optional[bool] = None
    show_intervals_on_buttons: Optional[bool] = None
    sound_fx_enabled: Optional[bool] = None
    low_energy_batch_size: Optional[int] = None
    default_tts_voices: Optional[dict[str, str]] = None


class ReviewBody(_Body):
    """Resposta a um card: ``rating`` 1-4 OU ``answer`` (modo 2 botões)."""
    card_id: int
    rating: Optional[int] = Field(None, ge=1, le=4)
    answer: Optional[Literal["errei", "lembrei"]] = None
    client_rev_id: Optional[str] = Field(None, max_length=64)
    duration_ms: int = Field(0, ge=0, le=86_400_000)
    # "Quantas vezes este card já tinha sido respondido" quando apareceu na tela (evita gravar em dobro).
    expected_reps: Optional[int] = Field(None, ge=0)


class UndoBody(_Body):
    """Desfazer uma revisão: a identificada, ou a última (de um card ou de todas)."""
    # Campo com nome errado vira 422; se fosse ignorado, o pedido desfaria a última revisão sem querer.
    model_config = ConfigDict(extra="forbid")
    card_id: Optional[int] = None
    revlog_id: Optional[int] = Field(None, ge=1)
    client_rev_id: Optional[str] = Field(None, max_length=64)


class CommitBody(_Body):
    """Confirmar uma importação (``.apkg`` ou CSV/TSV)."""
    import_token: str = Field(..., max_length=80)
    reset_scheduling: bool = True
    notetype_id: Optional[int] = None
    deck_id: Optional[int] = None
    field_map: Optional[dict[str, int]] = None
    tags_column: Optional[int] = Field(None, ge=0)
    has_header: bool = True
    duplicate_policy: Literal["skip", "update"] = "skip"


FieldText = Annotated[str, Field(max_length=200_000)]
Fields = Annotated[dict[str, FieldText], Field(max_length=100)]
Tags = Annotated[list[Annotated[str, Field(max_length=200)]], Field(max_length=200)]


class MaskIn(_Body):
    """Uma máscara de oclusão; coordenadas são frações da imagem (0 a 1)."""
    model_config = ConfigDict(extra="forbid")
    shape: Literal["rect", "ellipse", "polygon", "text"]
    ord: Optional[int] = Field(None, ge=0, le=500)
    left: Optional[float] = None
    top: Optional[float] = None
    width: Optional[float] = None
    height: Optional[float] = None
    rx: Optional[float] = None
    ry: Optional[float] = None
    points: Optional[list[list[float]]] = Field(None, max_length=200)
    text: Optional[str] = Field(None, max_length=2000)
    extra: dict[str, str] = Field(default_factory=dict, max_length=20)


class OcclusionIn(_Body):
    """Máscaras, modo e imagem de uma nota de oclusão."""
    model_config = ConfigDict(extra="forbid")
    mode: Literal["hide_all", "hide_one"]
    masks: list[MaskIn] = Field(..., max_length=500)
    image: Optional[str] = Field(None, max_length=255)
    # Aceitos e ignorados: o cliente pode devolver o objeto exatamente como leu.
    field: Optional[str] = None
    image_field: Optional[str] = None


class NoteCreate(_Body):
    """Criar uma nota pelo editor."""
    model_config = ConfigDict(extra="forbid")
    notetype_id: Optional[int] = None
    deck_id: int
    fields: Fields = {}
    occlusion: Optional[OcclusionIn] = None
    tags: Tags = []
    kurisu_notes: str = Field("", max_length=100_000)
    client_op_id: Optional[UUID] = None


class NotePatch(_Body):
    """Editar uma nota (só o que for enviado; o tipo de nota não muda)."""
    model_config = ConfigDict(extra="forbid")
    deck_id: Optional[int] = None
    fields: Optional[Fields] = None
    occlusion: Optional[OcclusionIn] = None
    tags: Optional[Tags] = None
    kurisu_notes: Optional[str] = Field(None, max_length=100_000)
    base_version: Optional[str] = Field(None, max_length=64)
    client_op_id: Optional[UUID] = None


class NoteUndo(_Body):
    """Desfazer exatamente uma ação do editor."""
    model_config = ConfigDict(extra="forbid")
    revision_id: int = Field(..., ge=1)


class DuplicateBody(_Body):
    """Campos a conferir antes de salvar."""
    model_config = ConfigDict(extra="forbid")
    notetype_id: int
    fields: Fields
    exclude_note_id: Optional[int] = None


class StickyBody(_Body):
    """Fixar ou soltar um campo do tipo de nota."""
    model_config = ConfigDict(extra="forbid")
    field: str = Field(..., max_length=300)
    sticky: StrictBool
    client_op_id: Optional[UUID] = None


class FieldIn(_Body):
    """Um campo do tipo de nota."""
    model_config = ConfigDict(extra="forbid")
    name: str = Field(..., max_length=300)
    ord: Optional[int] = None
    sticky: Optional[bool] = None
    rtl: Optional[bool] = None


class TemplateIn(_Body):
    """Um template; ``ord`` (posição atual) protege contra remover o do meio sem querer."""
    model_config = ConfigDict(extra="forbid")
    ord: Optional[int] = Field(None, ge=0)
    name: Optional[str] = Field(None, max_length=300)
    qfmt: str = Field(..., max_length=200_000)
    afmt: str = Field("", max_length=200_000)


FieldList = Annotated[list[Annotated[str, Field(max_length=300)] | FieldIn], Field(min_length=1, max_length=100)]
TemplateList = Annotated[list[TemplateIn], Field(min_length=1, max_length=tools.MAX_TEMPLATES)]


class NotetypeCreate(_Body):
    """Criar um tipo de nota."""
    model_config = ConfigDict(extra="forbid")
    name: str = Field(..., max_length=200)
    fields: FieldList
    templates: TemplateList
    kind: Literal["standard", "cloze", "image_occlusion"] = "standard"
    css: str = Field("", max_length=200_000)
    lang: Optional[str] = Field(None, max_length=20)
    sort_field_idx: int = Field(0, ge=0, le=99)
    client_op_id: Optional[UUID] = None


class NotetypePatch(_Body):
    """Editar um tipo de nota (só o que for enviado; ``kind`` não muda)."""
    model_config = ConfigDict(extra="forbid")
    name: Optional[str] = Field(None, max_length=200)
    fields: Optional[FieldList] = None
    templates: Optional[TemplateList] = None
    css: Optional[str] = Field(None, max_length=200_000)
    lang: Optional[str] = Field(None, max_length=20)
    sort_field_idx: Optional[int] = Field(None, ge=0, le=99)
    base_version: Optional[str] = Field(None, max_length=64)
    client_op_id: Optional[UUID] = None


class BuryBody(_Body):
    """Enterrar (``True``) ou desenterrar (``False``)."""
    buried: bool = True


class SuspendBody(_Body):
    """Suspender (``True``) ou reativar (``False``)."""
    suspended: bool = True


class FlagBody(_Body):
    """Bandeira de cor do card (0 = nenhuma, 1 a 7)."""
    flag: int = Field(..., ge=0, le=7)


class SmoothBody(_Body):
    """Espalhar revisões acumuladas; sem ``approved`` só devolve o plano (nada é alterado)."""
    deck_id: Optional[int] = None
    horizon_days: int = Field(7, ge=1, le=90)
    daily_cap: Optional[int] = Field(None, ge=1, le=5000)
    approved: StrictBool = False


class TtsBody(_Body):
    """Gerar áudio neural."""
    text: str = Field(..., min_length=1, max_length=600)
    lang: Literal["ja", "en", "pt"] = "ja"
    voice: Optional[str] = Field(None, max_length=80)


class SyncReview(_Body):
    """Uma resposta dada sem internet."""
    model_config = ConfigDict(extra="forbid")
    client_rev_id: UUID
    card_id: int = Field(..., ge=1)
    rating: int = Field(..., ge=1, le=4)
    reviewed_at: AwareDatetime
    duration_ms: int = Field(0, ge=0)


class SyncPush(_Body):
    """Lote de respostas offline."""
    model_config = ConfigDict(extra="forbid")
    reviews: list[SyncReview] = Field(..., max_length=sync.MAX_BATCH)


class SyncPage(_Body):
    """Continuação de um pull (é o ``next_page`` devolvido, sem alteração)."""
    model_config = ConfigDict(extra="forbid")
    since: Optional[AwareDatetime] = None
    until: AwareDatetime
    note_id: int = Field(..., ge=0)
    card_id: int = Field(..., ge=0)


class SyncPull(_Body):
    """Pedido de download do que mudou."""
    model_config = ConfigDict(extra="forbid")
    since: Optional[AwareDatetime] = None
    page: Optional[SyncPage] = None
    limit: int = Field(500, ge=1, le=sync.MAX_PAGE)


# ── baralhos ──────────────────────────────────────────────────────────────────────────────────────────────────

@router.get("/decks")
def list_decks() -> dict:
    """Listar baralhos com contagens."""
    return _check_result(tools.list_decks())


@router.post("/decks")
def create_deck(body: DeckCreate) -> dict:
    """Criar baralho."""
    return _check_result(tools.create_deck(body.name, body.preset_id, body.lang, body.description_md))


@router.post("/decks/undo")
def undo_deck_action(body: NoteUndo) -> dict:
    """Desfazer a edição ou exclusão de baralho identificada por ``revision_id``."""
    return _check_result(structure_undo.undo_deck_action(body.revision_id))


class FilteredBody(_Body):
    """Criar um baralho filtrado: busca (``query``) ou atalho (``shortcut``), um dos dois."""
    model_config = ConfigDict(extra="forbid")
    name: str = Field(..., min_length=1, max_length=300)
    query: Optional[str] = Field(None, max_length=browser.MAX_QUERY_CHARS)
    shortcut: Optional[Literal["forgotten", "tag", "extra_new"]] = None
    deck_id: Optional[int] = Field(None, ge=1, lt=2**62)
    tag: Optional[str] = Field(None, max_length=300)
    days: int = Field(7, ge=1, le=365)
    limit: int = Field(100, ge=1, le=filtered.MAX_FILTERED)
    reschedule: StrictBool = True
    client_op_id: Optional[UUID] = None


class RebuildBody(_Body):
    """Reconstruir; o que não vier fica como estava."""
    model_config = ConfigDict(extra="forbid")
    query: Optional[str] = Field(None, max_length=browser.MAX_QUERY_CHARS)
    limit: Optional[int] = Field(None, ge=1, le=filtered.MAX_FILTERED)
    reschedule: Optional[StrictBool] = None


@router.post("/decks/filtered")
def create_filtered_deck(body: FilteredBody) -> dict:
    """Criar um baralho filtrado e emprestar os cards para ele."""
    return _check_result(filtered.create_filtered(**body.model_dump(mode="json")))


@router.post("/decks/{deck_id}/rebuild")
def rebuild_filtered_deck(deck_id: int, body: RebuildBody) -> dict:
    """Devolver os cards e buscar de novo."""
    return _check_result(filtered.rebuild_filtered(deck_id, body.query, body.limit, body.reschedule))


@router.post("/decks/{deck_id}/empty")
def empty_filtered_deck(deck_id: int) -> dict:
    """Devolver cada card ao baralho de origem."""
    return _check_result(filtered.empty_filtered(deck_id))


@router.get("/decks/{deck_id}")
def get_deck(deck_id: int) -> dict:
    """Ler um baralho."""
    return _check_result(tools.get_deck(deck_id))


@router.patch("/decks/{deck_id}")
def update_deck(deck_id: int, body: DeckPatch) -> dict:
    """Editar um baralho."""
    changes = body.model_dump(exclude_unset=True)
    name = changes.pop("name", None)
    return _check_result(tools.update_deck(deck_id, name=name, **changes))


@router.delete("/decks/{deck_id}")
def delete_deck(deck_id: int) -> dict:
    """Apagar (recuperável) um baralho e seus descendentes."""
    return _check_result(tools.delete_deck(deck_id))


@router.post("/decks/{deck_id}/override")
def deck_override(deck_id: int, body: OverrideBody) -> dict:
    """Definir o limite "só hoje" de novos/revisões."""
    return _check_result(tools.set_deck_override(deck_id, body.new_today, body.reviews_today))


# ── presets e configuração ────────────────────────────────────────────────────────────────────────────────────

@router.get("/presets")
def list_presets() -> dict:
    """Listar presets."""
    return _check_result(tools.list_presets())


@router.post("/presets")
def create_preset(body: PresetCreate) -> dict:
    """Criar preset."""
    data = body.model_dump(exclude_unset=True, exclude_none=True)
    return _check_result(tools.create_preset(data.pop("name"), **data))


@router.post("/presets/undo")
def undo_preset_action(body: NoteUndo) -> dict:
    """Desfazer a edição ou exclusão de preset identificada por ``revision_id``."""
    return _check_result(structure_undo.undo_preset_action(body.revision_id))


@router.get("/presets/{preset_id}")
def get_preset(preset_id: int) -> dict:
    """Ler um preset."""
    return _check_result(tools.get_preset(preset_id))


@router.patch("/presets/{preset_id}")
def update_preset(preset_id: int, body: PresetPatch) -> dict:
    """Editar um preset."""
    return _check_result(tools.update_preset(preset_id, **body.model_dump(exclude_unset=True, exclude_none=True)))


@router.delete("/presets/{preset_id}")
def delete_preset(preset_id: int) -> dict:
    """Apagar um preset sem baralhos."""
    return _check_result(tools.delete_preset(preset_id))


# Rotas ``def`` comuns: o FastAPI as roda em outra thread, então o cálculo não para o resto do site.
@router.post("/presets/{preset_id}/optimize")
def optimize_preset(preset_id: int) -> dict:
    """Calibrar os pesos FSRS-6 pelo histórico (só propõe, não grava)."""
    return _check_result(optimizer.optimize_preset(preset_id))


@router.post("/presets/{preset_id}/optimize/apply")
def apply_optimized_weights(preset_id: int, body: OptimizeApply) -> dict:
    """Gravar a proposta aprovada; desfaz em ``POST /presets/undo``."""
    return _check_result(optimizer.apply_weights(preset_id, body.weights, body.aprovado))


@router.post("/presets/{preset_id}/simulate")
def simulate_preset(preset_id: int, body: SimulateBody) -> dict:
    """Estimar revisões por dia para cada retenção desejada."""
    return _check_result(optimizer.simulate_preset(preset_id, body.retentions, body.days, body.weights))


@router.get("/config")
def get_config() -> dict:
    """Ler a configuração global."""
    return _check_result(tools.get_config())


@router.patch("/config")
def update_config(body: ConfigPatch) -> dict:
    """Atualizar a configuração global."""
    return _check_result(tools.update_config(**body.model_dump(exclude_unset=True, exclude_none=True)))


# ── fila e revisão ────────────────────────────────────────────────────────────────────────────────────────────

@router.get("/queue")
def get_queue(deck_id: Optional[int] = None, mode: Literal["normal", "low_energy", "recovery"] = "normal",
              limit: int = Query(50, ge=1, le=200)) -> dict:
    """Fila de estudo (Scheduler v3)."""
    return _check_result(tools.get_queue(deck_id, mode, limit))


@router.get("/recovery-options")
def recovery_options() -> dict:
    """Opções acolhedoras de retomada."""
    return _check_result(tools.get_recovery_options())


@router.post("/review")
def review(body: ReviewBody) -> dict:
    """Registrar uma resposta (idempotente por ``client_rev_id``; ``expected_reps`` antigo dá 409)."""
    return _check_result(tools.record_review(body.card_id, rating=body.rating, answer=body.answer,
                                             client_rev_id=body.client_rev_id, duration_ms=body.duration_ms,
                                             expected_reps=body.expected_reps))


@router.post("/review/undo")
def review_undo(body: UndoBody) -> dict:
    """Desfazer uma revisão (identificada por ``revlog_id``/``client_rev_id``, ou a última)."""
    return _check_result(tools.undo_last_review(card_id=body.card_id, revlog_id=body.revlog_id,
                                                client_rev_id=body.client_rev_id))


@router.post("/sync/push")
def sync_push(body: SyncPush) -> dict:
    """Recebe as respostas offline (idempotente por ``client_rev_id``)."""
    return _check_result(sync.push([r.model_dump() for r in body.reviews]))


@router.post("/sync/pull")
def sync_pull(body: SyncPull) -> dict:
    """Devolve o que mudou desde o último sync."""
    page = body.page.model_dump(mode="json") if body.page else None
    return _check_result(sync.pull(body.since.isoformat() if body.since else None, page, body.limit))


@router.get("/stats")
def stats(deck_id: Optional[int] = None) -> dict:
    """Estatísticas neutras (retenção, carga futura, maturidade, horários)."""
    return _check_result(tools.get_stats(deck_id))


@router.get("/notetypes")
def list_notetypes() -> dict:
    """Tipos de nota ativos."""
    return _check_result(tools.list_notetypes())


def _plain(data: dict) -> dict:
    """Tirar os ``None`` de campos/templates: ausente e nulo significam "não mexer"."""
    for key in ("fields", "templates"):
        if data.get(key):
            data[key] = [i if isinstance(i, str) else {k: v for k, v in i.items() if v is not None} for i in data[key]]
    return data


@router.post("/notetypes")
def create_notetype(body: NotetypeCreate) -> dict:
    """Criar um tipo de nota."""
    data = _plain(body.model_dump(mode="json", exclude_unset=True))
    return _check_result(tools.create_notetype(data.pop("name"), data.pop("fields"), data.pop("templates"), **data))


@router.post("/notetypes/undo")
def undo_notetype_action(body: NoteUndo) -> dict:
    """Desfazer a criação, edição ou exclusão de tipo de nota."""
    return _check_result(structure_undo.undo_notetype_action(body.revision_id))


@router.get("/notetypes/{notetype_id}")
def get_notetype(notetype_id: int) -> dict:
    """Ler um tipo de nota."""
    return _check_result(tools.get_notetype(notetype_id))


@router.patch("/notetypes/{notetype_id}")
def update_notetype(notetype_id: int, body: NotetypePatch) -> dict:
    """Editar nome, campos, templates, CSS, idioma ou campo de ordenação."""
    data = _plain(body.model_dump(mode="json", exclude_unset=True))
    # ``lang: null`` limpa o idioma; nos demais, nulo é o mesmo que não enviar.
    data = {k: v for k, v in data.items() if v is not None or k == "lang"}
    return _check_result(tools.update_notetype(notetype_id, **data))


@router.delete("/notetypes/{notetype_id}")
def delete_notetype(notetype_id: int) -> dict:
    """Apagar (recuperável) um tipo de nota sem notas."""
    return _check_result(tools.delete_notetype(notetype_id))


@router.patch("/notetypes/{notetype_id}/sticky")
def set_field_sticky(notetype_id: int, body: StickyBody) -> dict:
    """Fixar/soltar um campo (devolve ``previous`` para o Desfazer)."""
    return _check_result(tools.set_field_sticky(notetype_id, body.field, body.sticky,
                                                str(body.client_op_id) if body.client_op_id else None))


@router.post("/notes")
def create_note(body: NoteCreate) -> dict:
    """Criar uma nota e os cards dela."""
    return _check_result(tools.create_note(body.notetype_id, body.fields, body.deck_id, tags=body.tags,
                                           kurisu_notes=body.kurisu_notes,
                                           client_op_id=str(body.client_op_id) if body.client_op_id else None,
                                           occlusion_spec=_occlusion(body.occlusion)))


def _occlusion(body: Optional[OcclusionIn]) -> Optional[dict]:
    """Máscaras no formato da tool (sem as chaves que o cliente não preencheu)."""
    return body.model_dump(exclude_none=True) if body else None


@router.post("/notes/duplicates")
def note_duplicates(body: DuplicateBody) -> dict:
    """Aviso de duplicata antes de salvar (nada é gravado)."""
    return _check_result(tools.find_duplicates(body.notetype_id, body.fields, body.exclude_note_id))


@router.post("/notes/undo")
def undo_note_action(body: NoteUndo) -> dict:
    """Desfazer a criação, edição ou exclusão identificada por ``revision_id``."""
    return _check_result(tools.undo_note_action(body.revision_id))


@router.get("/notes/{note_id}")
def get_note(note_id: int) -> dict:
    """Ler uma nota com os cards."""
    return _check_result(tools.get_note(note_id))


@router.patch("/notes/{note_id}")
def update_note(note_id: int, body: NotePatch) -> dict:
    """Editar campos, etiquetas, ``Kurisu Notes`` ou baralho."""
    changes = body.model_dump(mode="json", exclude_unset=True, exclude={"occlusion"})
    return _check_result(tools.update_note(note_id, **changes, occlusion_spec=_occlusion(body.occlusion)))


@router.delete("/notes/{note_id}")
def delete_note(note_id: int) -> dict:
    """Apagar (recuperável) uma nota e os cards."""
    return _check_result(tools.delete_note(note_id))


@router.post("/backlog/smooth")
def smooth_backlog(body: SmoothBody) -> dict:
    """Plano (ou aplicação aprovada) para espalhar revisões acumuladas."""
    return _check_result(tools.smooth_backlog(body.deck_id, body.horizon_days, body.daily_cap, approved=body.approved))


# ── navegador de cards ───────────────────────────────────────────────────────────────────────────────────────

class BulkBody(_Body):
    """Ação em massa (cada ação aceita só os próprios parâmetros; a conferência fina é da tool)."""
    model_config = ConfigDict(extra="forbid")
    action: Literal["move_deck", "tags", "suspend", "set_flag", "delete", "forget", "reschedule", "change_notetype", "find_replace"]
    card_ids: Optional[list[int]] = Field(None, max_length=browser.MAX_SELECTION)
    note_ids: Optional[list[int]] = Field(None, max_length=browser.MAX_SELECTION)
    approved: StrictBool = False
    client_op_id: Optional[UUID] = None
    deck_id: Optional[int] = None
    new_deck_name: Optional[str] = Field(None, max_length=300)  # move_deck: cria o subbaralho dentro de parent_id
    parent_id: Optional[StrictInt] = Field(None, ge=1, lt=2**62)
    suspended: Optional[StrictBool] = None
    flag: Optional[StrictInt] = Field(None, ge=0, le=7)
    days: Optional[int] = Field(None, ge=0, le=36_500)
    add: Optional[list[str]] = Field(None, max_length=100)
    remove: Optional[list[str]] = Field(None, max_length=100)
    notetype_id: Optional[int] = None
    field_map: Optional[dict[str, Optional[str]]] = None
    find: Optional[str] = Field(None, max_length=10_000)
    replace: Optional[str] = Field(None, max_length=10_000)
    field: Optional[str] = Field(None, max_length=300)
    match_case: Optional[StrictBool] = None


class BulkUndoBody(_Body):
    """Desfazer uma ação em massa."""
    revision_id: int = Field(..., ge=1, lt=2**62)


@router.get("/browser")
def browser_search(q: str = Query("", max_length=browser.MAX_QUERY_CHARS), mode: Literal["cards", "notes"] = "cards",
                   sort: str = Query("created", max_length=20), order: Literal["asc", "desc"] = "asc",
                   limit: int = Query(100, ge=1, le=1000), offset: int = Query(0, ge=0, le=10**9),
                   ids_only: bool = False) -> dict:
    """Busca no formato do Anki (``deck:``, ``tag:``, ``is:``, ``prop:``, ``-``, ``or``...)."""
    return _check_result(browser.search(q, mode, sort, order, limit, offset, ids_only))


@router.get("/browser/facets")
def browser_facets(q: str = Query("", max_length=browser.MAX_QUERY_CHARS)) -> dict:
    """Contagens da árvore de filtros no escopo inteiro da busca (só leitura)."""
    return _check_result(browser.facets(q))


@router.get("/browser/duplicates")
def browser_duplicates(field: Optional[str] = Query(None, max_length=300),
                       q: str = Query("", max_length=browser.MAX_QUERY_CHARS)) -> dict:
    """Grupos de notas com conteúdo repetido (só leitura)."""
    return _check_result(browser.find_duplicates(field, q))


@router.post("/browser/bulk")
def browser_bulk(body: BulkBody) -> dict:
    """Ação em massa; sem ``approved`` só conta o que seria afetado."""
    return _check_result(browser.bulk(**body.model_dump(mode="json", exclude_unset=True, exclude_none=True)))


@router.post("/browser/bulk/undo")
def browser_bulk_undo(body: BulkUndoBody) -> dict:
    """Desfazer uma ação em massa inteira."""
    return _check_result(browser.undo_bulk(body.revision_id))


@router.get("/cards/{card_id}")
def get_card(card_id: int) -> dict:
    """Um card com os campos da nota."""
    return _check_result(tools.get_card(card_id))


@router.post("/cards/{card_id}/bury")
def bury_card(card_id: int, body: BuryBody) -> dict:
    """Enterrar/desenterrar um card."""
    return _check_result(tools.bury_card(card_id, body.buried))


@router.post("/cards/{card_id}/suspend")
def suspend_card(card_id: int, body: SuspendBody) -> dict:
    """Suspender/reativar um card."""
    return _check_result(tools.suspend_card(card_id, body.suspended))


@router.post("/cards/{card_id}/flag")
def set_card_flag(card_id: int, body: FlagBody) -> dict:
    """Definir a bandeira de um card."""
    return _check_result(tools.set_card_flag(card_id, body.flag))


@router.post("/notes/{note_id}/bury")
def bury_note(note_id: int, body: BuryBody) -> dict:
    """Enterrar/desenterrar todos os cards de uma nota."""
    return _check_result(tools.bury_note(note_id, body.buried))


@router.post("/notes/{note_id}/suspend")
def suspend_note(note_id: int, body: SuspendBody) -> dict:
    """Suspender/reativar todos os cards de uma nota."""
    return _check_result(tools.suspend_note(note_id, body.suspended))


# ── propostas de melhoria da Kurisu (T035) ────────────────────────────────────────────────────────────────────

@router.get("/proposals")
def list_proposals(status: Optional[Literal["proposed", "applied", "reverted", "rejected"]] = None,
                   limit: int = Query(50, ge=1, le=100)) -> dict:
    """Lotes de melhoria, do mais novo para o mais antigo (sem os itens)."""
    return _check_result(improvements.listar_propostas(status, limit))


@router.get("/proposals/{batch_id}")
def get_proposal(batch_id: UUID) -> dict:
    """Um lote com o antes → depois de cada item."""
    return _check_result(improvements.ler_proposta(str(batch_id)))


@router.post("/proposals/{batch_id}/apply")
def apply_proposal(batch_id: UUID) -> dict:
    """Aprovar e aplicar o lote (tudo ou nada; 409 se algo mudou depois da proposta)."""
    return _check_result(improvements.aplicar_melhoria_deck(str(batch_id)))


@router.post("/proposals/{batch_id}/undo")
def undo_proposal(batch_id: UUID) -> dict:
    """Desfazer o lote aplicado."""
    return _check_result(improvements.desfazer_melhoria_deck(str(batch_id)))


@router.post("/proposals/{batch_id}/reject")
def reject_proposal(batch_id: UUID) -> dict:
    """Recusar uma proposta pendente."""
    return _check_result(improvements.rejeitar_melhoria_deck(str(batch_id)))


@router.post("/proposals/{batch_id}/reopen")
def reopen_proposal(batch_id: UUID) -> dict:
    """Desfazer a recusa (ou o desfazer): o lote volta a ficar pendente."""
    return _check_result(improvements.reabrir_melhoria_deck(str(batch_id)))


# ── exportação ────────────────────────────────────────────────────────────────────────────────────────────────

def _download(result: dict) -> FileResponse:
    """Entregar o arquivo exportado como anexo e apagá-lo do disco depois do envio."""
    _check_result(result)
    headers = {"X-Export-Warnings": str(len(result["warnings"])), "X-Content-Type-Options": "nosniff"}
    return FileResponse(result["path"], filename=result["filename"], media_type="application/octet-stream",
                        headers=headers, background=BackgroundTask(exporter.discard, result["path"]))


@router.get("/export/collection.colpkg")
def export_collection(scheduling: bool = True) -> FileResponse:
    """A coleção inteira em ``.colpkg``."""
    return _download(exporter.export_package(None, scheduling))


@router.get("/export/{deck_id}.apkg")
def export_apkg(deck_id: int, scheduling: bool = True) -> FileResponse:
    """Um baralho (com os filhos) em ``.apkg``."""
    return _download(exporter.export_package(deck_id, scheduling))


@router.get("/export/{deck_id}.csv")
def export_deck_csv(deck_id: int) -> FileResponse:
    """As notas do baralho em CSV."""
    return _download(exporter.export_csv(deck_id))


@router.get("/export/{deck_id}.json")
def export_deck_json(deck_id: int) -> FileResponse:
    """Baralho completo (notas, cards e histórico) em JSON."""
    return _download(exporter.export_json(deck_id))


# ── manutenção ────────────────────────────────────────────────────────────────────────────────────────────────

class FixBody(_Body):
    """Correção do banco: sem ``approved`` só mostra o que seria feito."""
    approved: StrictBool = False
    client_op_id: Optional[str] = Field(None, max_length=64)  # UUID: repetir o pedido não aplica duas vezes


class CleanupBody(FixBody):
    """Limpeza de mídias órfãs; sem ``filenames`` vale para todas as órfãs."""
    filenames: Optional[list[str]] = Field(None, max_length=10_000)


class MaintenanceUndoBody(_Body):
    """Desfazer uma correção ou limpeza."""
    revision_id: int = Field(..., ge=1, lt=2**62)


@router.get("/maintenance/database")
def check_database() -> dict:
    """Check Database (só leitura)."""
    return _check_result(maintenance.check_database())


@router.post("/maintenance/database/fix")
def fix_database(body: FixBody) -> dict:
    """Corrigir os problemas encontrados (exige ``approved``)."""
    return _check_result(maintenance.fix_database(body.approved, body.client_op_id))


@router.get("/maintenance/media")
def check_media() -> dict:
    """Check Media (só leitura): órfãs e faltantes."""
    return _check_result(maintenance.check_media())


@router.post("/maintenance/media/cleanup")
def cleanup_media(body: CleanupBody) -> dict:
    """Tirar do catálogo as mídias órfãs (exige ``approved``)."""
    return _check_result(maintenance.cleanup_media(body.filenames, body.approved, body.client_op_id))


@router.post("/maintenance/undo")
def undo_maintenance(body: MaintenanceUndoBody) -> dict:
    """Desfazer uma correção ou limpeza."""
    return _check_result(maintenance.undo_maintenance(body.revision_id))


# ── importação ────────────────────────────────────────────────────────────────────────────────────────────────

async def _save_upload(file: UploadFile, limit: int) -> str:
    """Grava o upload em disco por pedaços, abortando (413) ao passar do limite. Devolve o caminho temporário."""
    folder = importer.staging_root()
    fd, path = tempfile.mkstemp(dir=folder, prefix=".upload-")
    written = 0
    try:
        with os.fdopen(fd, "wb") as out:
            while chunk := await file.read(1024 * 1024):
                written += len(chunk)
                if written > limit:
                    raise HTTPException(status_code=413, detail="O arquivo passa do tamanho máximo aceito.")
                out.write(chunk)
    except BaseException:
        os.unlink(path)
        raise
    return path


@router.post("/import/preview")
async def import_preview(file: UploadFile = File(...)) -> dict:
    """Passo 1 da importação (``.apkg``/``.colpkg`` ou CSV/TSV): resumo + ``import_token`` (30 min). Nada é gravado."""
    limit = importer.MAX_CSV_BYTES if (file.filename or "").lower().endswith((".csv", ".tsv", ".txt")) else importer.MAX_PACKAGE_BYTES
    path = await _save_upload(file, limit)
    try:
        # Ler o ZIP, descomprimir e consultar o banco é trabalho pesado e bloqueante: fora do event loop.
        return _check_result(await run_in_threadpool(importer.preview_import, path, file.filename))
    finally:
        if os.path.exists(path):  # o preview move o arquivo para o staging quando dá certo
            os.unlink(path)


@router.post("/import/commit")
def import_commit(body: CommitBody) -> dict:
    """Passo 2: consome o ``import_token`` (uso único) e grava."""
    return _check_result(importer.commit_import(body.import_token, body.reset_scheduling, body.notetype_id, body.deck_id,
                                                body.field_map, body.tags_column, body.has_header, body.duplicate_policy))


# ── mídia ─────────────────────────────────────────────────────────────────────────────────────────────────────

_SAFE_NAME = re.compile(r"^[^/\\\x00-\x1f]+$")


@router.get("/media/{filename}")
def get_media(filename: str) -> Response:
    """Servir uma mídia só com sessão: ``nosniff``, cache privado imutável e download forçado para SVG."""
    if not _SAFE_NAME.match(filename):
        raise HTTPException(status_code=400, detail="Nome de arquivo inválido.")
    result = _check_result(media.read_media(filename))
    info = result["media"]
    headers = {"X-Content-Type-Options": "nosniff", "Cache-Control": "private, max-age=31536000, immutable"}
    if info["mime_type"] == "image/svg+xml":
        headers["Content-Disposition"] = f"attachment; filename*=UTF-8''{quote(info['filename'])}"
    return Response(content=result["data"], media_type=info["mime_type"], headers=headers)


@router.post("/media/upload")
async def media_upload(file: UploadFile = File(...)) -> dict:
    """Enviar uma mídia (tipo validado pelos primeiros bytes, até 20 MB)."""
    data = await file.read(media.MAX_BYTES + 1)
    result = await run_in_threadpool(media.store_media, data, os.path.basename(file.filename or ""), "upload")
    return _check_result(result)


@router.post("/media/tts")
def media_tts(body: TtsBody) -> dict:
    """Gerar áudio neural (``edge-tts``) e devolver o ``[sound:...]``."""
    return _check_result(media.generate_tts(body.text, body.lang, body.voice))


# ── pontes: Caderno → cards e Tutor → card ────────────────────────────────────────────────────────────────────

class NoteSuggest(_Body):
    """Pedir sugestões de flashcards de uma nota."""
    model_config = ConfigDict(extra="forbid")
    limite: int = Field(5, ge=1, le=bridges.MAX_SUGESTOES)


class SuggestedCard(_Body):
    """Um card aprovado (texto puro)."""
    model_config = ConfigDict(extra="forbid")
    frente: str = Field(..., min_length=1, max_length=2_000)
    verso: str = Field(..., min_length=1, max_length=5_000)


class NoteCards(_Body):
    """Cards aprovados de uma nota do Caderno."""
    model_config = ConfigDict(extra="forbid")
    deck_id: int = Field(..., ge=1)
    cards: list[SuggestedCard] = Field(..., min_length=1, max_length=bridges.MAX_SUGESTOES)
    client_op_id: Optional[UUID] = None


class TutorCard(_Body):
    """Criar card da correção de inglês de um bullet."""
    model_config = ConfigDict(extra="forbid")
    bullet_id: int = Field(..., ge=1)
    deck_id: Optional[int] = Field(None, ge=1)


class BridgeUndo(_Body):
    """Desfazer os cards de uma ponte."""
    model_config = ConfigDict(extra="forbid")
    lote_id: UUID
    deck_revision_id: Optional[int] = Field(None, ge=1)


@router.post("/bridges/note/{note_id}/suggest")
def bridge_note_suggest(note_id: str, body: NoteSuggest) -> dict:
    """Propor flashcards de uma nota do Caderno (não grava nada)."""
    return _check_result(bridges.sugerir_cards_da_nota(note_id, body.limite))


@router.post("/bridges/note/{note_id}/cards")
def bridge_note_cards(note_id: str, body: NoteCards) -> dict:
    """Criar os cards aprovados, com ``source_ref`` para a nota."""
    return _check_result(bridges.criar_cards_da_nota(
        note_id, body.deck_id, [c.model_dump() for c in body.cards],
        str(body.client_op_id) if body.client_op_id else None))


@router.post("/bridges/tutor")
def bridge_tutor_card(body: TutorCard) -> dict:
    """Criar um card (com áudio) da última correção de inglês do bullet."""
    return _check_result(bridges.criar_card_do_tutor(body.bullet_id, body.deck_id))


@router.post("/bridges/undo")
def bridge_undo(body: BridgeUndo) -> dict:
    """Desfazer os cards (e o baralho criado junto, se ficou vazio)."""
    return _check_result(bridges.desfazer_ponte(str(body.lote_id), body.deck_revision_id))
