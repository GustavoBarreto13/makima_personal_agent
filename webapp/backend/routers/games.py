"""Router FastAPI da Futaba (`/api/games/*` — spec 083).

Fachada fina sobre ``agents.futaba.tools``, ``tools_stats``, ``steam_sync`` e ``xbox_sync``.
Todas as rotas exigem ``Depends(require_user)``.
"""

from __future__ import annotations

from typing import Any, Optional

from fastapi import APIRouter, Depends, File, HTTPException, Query, Response, UploadFile
from pydantic import BaseModel

from agents.futaba.steam_sync import get_steam_sync_status, sync_steam
from agents.futaba.tools import (
    add_game,
    add_to_list,
    add_vault_item,
    IMAGE_MAX_BYTES,
    cancel_current_run,
    clear_game_image,
    create_list,
    delete_game,
    delete_list,
    delete_play_log,
    delete_vault_item,
    get_favorites,
    get_game_detail,
    get_game_image,
    get_home,
    get_list,
    get_lists,
    get_tags,
    get_upcoming_releases,
    get_vault,
    list_games,
    list_play_logs,
    log_play,
    match_game_to_igdb,
    patch_game,
    pick_backlog_game,
    refresh_game_metadata,
    remove_from_list,
    reorder_list,
    restore_game,
    restore_play_log,
    restore_vault_item,
    search_game,
    set_favorites,
    set_game_image,
    start_new_run,
    update_list,
    update_play_log,
    update_run,
)
from agents.futaba.tools_stats import get_stats_payload
from agents.futaba.xbox_sync import get_xbox_sync_status, sync_xbox
from webapp.backend.deps import require_user

router = APIRouter(dependencies=[Depends(require_user)])

# Rota PÚBLICA só para exibir as fotos enviadas (a tag <img> do app Android não manda o token).
# O endereço usa o UUID do jogo, que não dá para adivinhar, e só devolve imagem (nunca dados do jogo).
media_router = APIRouter()


@media_router.get("/games/{game_id}/{kind}")
def public_game_image(game_id: str, kind: str):
    """Entrega a capa/fundo enviada, com cache longo (o ``?v=`` do endereço muda a cada envio)."""
    image = get_game_image(game_id, kind)
    if not image:
        raise HTTPException(status_code=404, detail="Imagem não encontrada.")
    return Response(content=image["data"], media_type=image["mime"], headers={"Cache-Control": "public, max-age=31536000, immutable"})


def _check(res: dict[str, Any]) -> dict[str, Any]:
    if res.get("status") == "error":
        msg = res.get("message") or "Erro na operação."
        code = 404 if "não encontrad" in msg.lower() else 400
        raise HTTPException(status_code=code, detail=msg)
    return res


# ─────────────────────────────────────────────────────────────────────────────
# MODELOS PYDANTIC
# ─────────────────────────────────────────────────────────────────────────────


class AddGameBody(BaseModel):
    title: Optional[str] = None
    igdb_id: Optional[int] = None
    steam_appid: Optional[int] = None
    xbox_title_id: Optional[str] = None
    status: str = "backlog"
    platform_played: str = "pc"
    via_gamepass: bool = False
    price_paid: Optional[float] = None
    rating: Optional[float] = None
    completed_100: bool = False
    release_date: Optional[str] = None
    recommender_person_ids: Optional[list[str]] = None
    recommender_person_names: Optional[list[str]] = None
    enrich_metadata: bool = True


class RefreshMetadataBody(BaseModel):
    igdb_id: Optional[int] = None


class StartRunBody(BaseModel):
    label: Optional[str] = None
    build_notes: Optional[str] = None


class UpdateRunBody(BaseModel):
    label: Optional[str] = None
    build_notes: Optional[str] = None


class LogPlayBody(BaseModel):
    game_id: str
    played_date: Optional[str] = None
    duration_minutes: int = 0
    platform: Optional[str] = None
    milestone: Optional[str] = None
    rating: Optional[float] = None
    notes: Optional[str] = None
    person_ids: Optional[list[str]] = None
    person_names: Optional[list[str]] = None
    cycle: Optional[int] = None


class UpdatePlayLogBody(BaseModel):
    played_date: Optional[str] = None
    duration_minutes: Optional[int] = None
    platform: Optional[str] = None
    milestone: Optional[str] = None
    rating: Optional[float] = None
    notes: Optional[str] = None
    person_ids: Optional[list[str]] = None
    person_names: Optional[list[str]] = None


class FavoritesBody(BaseModel):
    ids: list[str]


class CreateListBody(BaseModel):
    name: str
    description: Optional[str] = None
    accent: Optional[str] = None
    ranked: bool = False


class UpdateListBody(BaseModel):
    name: Optional[str] = None
    description: Optional[str] = None
    accent: Optional[str] = None
    ranked: Optional[bool] = None


class ReorderListBody(BaseModel):
    game_ids: list[str]


class AddListItemBody(BaseModel):
    game_id: str
    position: int = 0


class AddVaultBody(BaseModel):
    kind: str
    title: str
    url: str
    notes: Optional[str] = None


# ─────────────────────────────────────────────────────────────────────────────
# ROTAS ESTÁTICAS (ANTES DE /{game_id})
# ─────────────────────────────────────────────────────────────────────────────


@router.get("/home")
def api_games_home():
    return _check(get_home())


@router.get("")
def api_list_games(
    status: Optional[str] = None,
    platform: Optional[str] = None,
    genre: Optional[str] = None,
    tag: Optional[str] = None,
    q: Optional[str] = None,
    via_gamepass: Optional[bool] = None,
    completed_100: Optional[bool] = None,
    max_hltb_hours: Optional[float] = None,
    sort: Optional[str] = None,
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
):
    return _check(
        list_games(
            status=status,
            platform=platform,
            genre=genre,
            tag=tag,
            q=q,
            via_gamepass=via_gamepass,
            completed_100=completed_100,
            max_hltb_hours=max_hltb_hours,
            sort=sort,
            limit=limit,
            offset=offset,
        )
    )


@router.post("")
def api_add_game(body: AddGameBody):
    return _check(
        add_game(
            title=body.title,
            igdb_id=body.igdb_id,
            steam_appid=body.steam_appid,
            xbox_title_id=body.xbox_title_id,
            status=body.status,
            platform_played=body.platform_played,
            via_gamepass=body.via_gamepass,
            price_paid=body.price_paid,
            rating=body.rating,
            completed_100=body.completed_100,
            release_date=body.release_date,
            recommender_person_ids=body.recommender_person_ids,
            recommender_person_names=body.recommender_person_names,
            enrich_metadata=body.enrich_metadata,
        )
    )


@router.get("/search")
def api_search_game(q: str, limit: int = Query(default=8, ge=1, le=25)):
    return _check(search_game(q, limit=limit))


@router.get("/backlog/roulette")
def api_backlog_roulette(
    max_hours: Optional[float] = None,
    min_hours: Optional[float] = None,
    platform: Optional[str] = None,
    via_gamepass: Optional[bool] = None,
    exclude_id: Optional[str] = None,
):
    return _check(
        pick_backlog_game(
            max_hours=max_hours,
            min_hours=min_hours,
            platform=platform,
            via_gamepass=via_gamepass,
            exclude_id=exclude_id,
        )
    )


@router.get("/releases")
def api_releases(days: int = Query(default=365, ge=1, le=1095)):
    return _check(get_upcoming_releases(days=days))


@router.get("/logs")
def api_list_logs(
    game_id: Optional[str] = None,
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    cycle: Optional[int] = None,
):
    return _check(list_play_logs(game_id=game_id, limit=limit, offset=offset, cycle=cycle))


@router.post("/logs")
def api_create_log(body: LogPlayBody):
    return _check(
        log_play(
            game_query=body.game_id,
            duration_minutes=body.duration_minutes,
            played_date=body.played_date,
            platform=body.platform,
            milestone=body.milestone,
            rating=body.rating,
            notes=body.notes,
            person_ids=body.person_ids,
            person_names=body.person_names,
            cycle=body.cycle,
        )
    )


@router.patch("/logs/{log_id}")
def api_update_log(log_id: str, body: UpdatePlayLogBody):
    return _check(
        update_play_log(
            log_id=log_id,
            duration_minutes=body.duration_minutes,
            played_date=body.played_date,
            platform=body.platform,
            milestone=body.milestone,
            rating=body.rating,
            notes=body.notes,
            person_ids=body.person_ids,
            person_names=body.person_names,
        )
    )


@router.delete("/logs/{log_id}")
def api_delete_log(log_id: str):
    return _check(delete_play_log(log_id))


@router.post("/logs/{log_id}/restore")
def api_restore_log(log_id: str):
    return _check(restore_play_log(log_id))


@router.get("/favorites")
def api_get_favorites():
    return _check(get_favorites())


@router.put("/favorites")
def api_set_favorites(body: FavoritesBody):
    return _check(set_favorites(body.ids))


@router.get("/lists")
def api_get_lists():
    return _check(get_lists())


@router.post("/lists")
def api_create_list(body: CreateListBody):
    return _check(create_list(body.name, body.description, body.accent, body.ranked))


@router.get("/lists/{list_id}")
def api_get_list(list_id: str):
    return _check(get_list(list_id))


@router.patch("/lists/{list_id}")
def api_update_list(list_id: str, body: UpdateListBody):
    return _check(update_list(list_id, body.name, body.description, body.accent, body.ranked))


@router.delete("/lists/{list_id}")
def api_delete_list(list_id: str):
    return _check(delete_list(list_id))


@router.post("/lists/{list_id}/items")
def api_add_list_item(list_id: str, body: AddListItemBody):
    return _check(add_to_list(list_id, body.game_id, body.position))


@router.put("/lists/{list_id}/order")
def api_reorder_list(list_id: str, body: ReorderListBody):
    return _check(reorder_list(list_id, body.game_ids))


@router.delete("/lists/{list_id}/items/{game_id}")
def api_remove_list_item(list_id: str, game_id: str):
    return _check(remove_from_list(list_id, game_id))


@router.get("/tags")
def api_get_tags():
    return _check(get_tags())


@router.delete("/vault/{vault_id}")
def api_delete_vault(vault_id: str):
    return _check(delete_vault_item(vault_id))


@router.post("/vault/{vault_id}/restore")
def api_restore_vault(vault_id: str):
    """Desfaz a exclusão de um link do Cofre."""
    return _check(restore_vault_item(vault_id))


@router.get("/stats")
def api_games_stats(year: int = Query(default=0, ge=0, le=2200), month: Optional[int] = Query(default=None, ge=1, le=12)):
    return get_stats_payload(year=year, month=month)


@router.get("/sync/status")
def api_sync_status():
    return {
        "status": "ok",
        "steam": get_steam_sync_status(),
        "xbox": get_xbox_sync_status(),
    }


@router.post("/sync/steam")
def api_sync_steam(full: bool = False, include_unplayed: bool = True):
    return _check(sync_steam(full=full, include_unplayed=include_unplayed))


@router.post("/sync/xbox")
def api_sync_xbox(full: bool = False):
    return _check(sync_xbox(full=full))


# ─────────────────────────────────────────────────────────────────────────────
# ROTAS POR JOGO (/{game_id})
# ─────────────────────────────────────────────────────────────────────────────


@router.get("/{game_id}")
def api_game_detail(game_id: str):
    return _check(get_game_detail(game_id))


@router.patch("/{game_id}")
def api_patch_game(game_id: str, body: dict[str, Any]):
    return _check(patch_game(game_id, body))


@router.delete("/{game_id}")
def api_delete_game(game_id: str):
    return _check(delete_game(game_id, confirm=True))


@router.post("/{game_id}/restore")
def api_restore_game(game_id: str):
    return _check(restore_game(game_id))


class MatchBody(BaseModel):
    """Corpo de "Trocar jogo": o título do IGDB escolhido na busca."""

    igdb_id: int


@router.post("/{game_id}/match")
def api_match_game(game_id: str, body: MatchBody):
    """Liga o jogo a outro título do IGDB e reescreve só os dados de catálogo."""
    return _check(match_game_to_igdb(game_id, body.igdb_id))


@router.post("/{game_id}/image/{kind}")
async def api_upload_game_image(game_id: str, kind: str, file: UploadFile = File(...)):
    """Envia a capa (``cover``) ou o fundo (``backdrop``) do jogo (JPEG/PNG/WebP, até 2 MB)."""
    data = await file.read(IMAGE_MAX_BYTES + 1)
    return _check(set_game_image(game_id, kind, data))


@router.delete("/{game_id}/image/{kind}")
def api_clear_game_image(game_id: str, kind: str):
    """Remove a capa ou o fundo do jogo."""
    return _check(clear_game_image(game_id, kind))


@router.post("/{game_id}/refresh-metadata")
def api_refresh_metadata(game_id: str, body: Optional[RefreshMetadataBody] = None):
    return _check(refresh_game_metadata(game_id, igdb_id=body.igdb_id if body else None))


@router.post("/{game_id}/runs/start")
def api_start_run(game_id: str, body: Optional[StartRunBody] = None):
    return _check(
        start_new_run(
            game_id,
            label=body.label if body else None,
            build_notes=body.build_notes if body else None,
        )
    )


@router.delete("/{game_id}/runs/current")
def api_cancel_run(game_id: str):
    return _check(cancel_current_run(game_id))


@router.patch("/{game_id}/runs/{cycle}")
def api_update_run(game_id: str, cycle: int, body: UpdateRunBody):
    return _check(update_run(game_id, cycle, label=body.label, build_notes=body.build_notes))


@router.get("/{game_id}/vault")
def api_get_vault(game_id: str):
    return _check(get_vault(game_id))


@router.post("/{game_id}/vault")
def api_add_vault(game_id: str, body: AddVaultBody):
    return _check(add_vault_item(game_id, body.kind, body.title, body.url, body.notes))
