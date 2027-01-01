"""Router de filmes (Akane) — expõe as tools como endpoints REST.

Camada fina: cada endpoint é exatamente uma chamada à tool correspondente
em agents.akane.tools (princípio FR-016 — lógica fica nas tools, não aqui).

Diferente de books.py (que lida com strings HTML), as tools da Akane
retornam sempre dicts {"status": "ok"|"error", ...}, então usamos
_check_result para converter "error" em HTTP 400.

Usage:
    # Em main.py:
    from webapp.backend.routers import movies as movies_router
    app.include_router(movies_router.router, prefix="/api/movies", tags=["movies"])
"""

# Optional permite campos que podem ser None nos modelos Pydantic
from datetime import date, datetime
from typing import Literal, Optional
from uuid import UUID

# Imports do FastAPI para construir o router
from fastapi import APIRouter, Depends, HTTPException, Query

# BaseModel é a base de todos os modelos Pydantic (validação dos bodies)
from pydantic import BaseModel

# require_user bloqueia rotas não autenticadas — obrigatório em TODAS as rotas /api/*
from webapp.backend.deps import require_user

# ─── Tools da Akane — importadas diretamente (sem instanciar agente ADK) ────
from agents.akane.diary_undo import restore_diary_entry, undo_diary_edit, undo_log_watch, with_edit_undo
from agents.akane.tools_stats import get_stats_payload
from agents.akane.tools import (
    # ── Busca e catálogo ───────────────────────────────────────────────────────
    search_movie,          # Busca no TMDB por texto (sem gravar no banco)
    add_movie,             # Adiciona filme ao catálogo (enriquece via TMDB)
    add_to_watchlist,      # Atalho: add_movie(status='watchlist')
    # ── Visualizações e avaliações ─────────────────────────────────────────────
    log_watch,             # Loga sessão + atualiza movies (transação)
    rate_movie,            # Define nota do filme (rating_source='own')
    set_like,              # Marca/desmarca coração
    update_movie_status,   # Altera status (watchlist↔watched)
    set_notes,             # Salva anotações soltas do filme
    # ── Listagens ─────────────────────────────────────────────────────────────
    list_movies,           # Grid filtrado + ordenado
    get_watchlist,         # Todos os filmes com status='watchlist'
    get_diary,             # Histórico de sessões cronológico
    get_movie_detail,      # Detalhe completo: filme + people + vault + diary
    delete_movie,          # Soft delete
    delete_diary_entry,    # Remove sessão e recalcula contadores
    refresh_movie_metadata,  # Rebusca metadados no TMDB — "Buscar Dados" (spec 050)
    update_movie_catalog,    # Edição manual dos campos de catálogo (spec 050)
    update_diary_entry,      # Edição manual de uma sessão (spec 050)
    reorder_diary_entries,   # Reordena sessões do mesmo dia (spec 050)
    # ── Agregações (Onda 4) ────────────────────────────────────────────────────
    get_home,              # Todos os blocos do Início numa chamada
    get_heatmap,           # Sessões/dia do ano para o heatmap
    get_top_people,        # Pessoas com mais filmes no catálogo
    get_favorites,         # Vitrine de favoritos (ordered by position)
    set_favorites,         # Substitui a vitrine inteira (delete-all + insert)
    # ── Listas (Onda 5) ───────────────────────────────────────────────────────
    get_lists,             # Todas as coleções com contagem
    get_list,              # Detalhe de uma lista + filmes
    create_list,           # Cria nova coleção
    update_list,           # Atualiza campos de uma lista
    delete_list,           # Remove lista e itens (CASCADE)
    add_to_list,           # Adiciona filme a uma lista
    remove_from_list,      # Remove filme de uma lista
    # ── Etiquetas (Onda 5) ────────────────────────────────────────────────────
    get_tags,              # Nuvem de etiquetas com contagem e flag pessoa
    # ── Cofre de conteúdos (Onda 5) ───────────────────────────────────────────
    get_vault,             # Itens do Cofre de um filme
    add_vault_item,        # Adiciona item ao Cofre
    delete_vault_item,     # Remove item do Cofre
    create_watch_location,
    list_watch_locations,
)
from agents.akane.undo import (
    delete_unused_location, restore_list, restore_movie, restore_vault_item, undo_change, with_undo,
)


# ─── Helper de resultado ────────────────────────────────────────────────────

def _check_result(result: dict) -> dict:
    """Converte dict de erro das tools em HTTP 400; deixa "ok" passar.

    As tools da Akane seguem o padrão {"status": "ok"|"error", "message": ...}.
    Esta função centraliza a conversão de "error" → HTTPException 400,
    evitando repetição em cada endpoint.

    Args:
        result: Dict retornado por uma tool da Akane.

    Returns:
        O mesmo dict de resultado se status for "ok".

    Raises:
        HTTPException: 400 se status == "error"; 409 se o item mudou depois (Desfazer).
    """
    if result.get("conflict"):
        raise HTTPException(status_code=409, detail=result["message"])
    if result.get("status") == "error":
        raise HTTPException(status_code=400, detail=result.get("message", "Erro desconhecido."))
    return result


# ─── Criação do router ───────────────────────────────────────────────────────
# O prefixo "/api/movies" é adicionado em main.py quando este router é incluído
router = APIRouter()


# ═════════════════════════════════════════════════════════════════════════════
# MODELOS PYDANTIC — Validação dos corpos das requisições POST/PATCH
# ═════════════════════════════════════════════════════════════════════════════

class AddMovieBody(BaseModel):
    """Corpo da requisição para adicionar um filme ao catálogo."""
    title: Optional[str] = None              # Título do filme (obrigatório se tmdb_id ausente)
    tmdb_id: Optional[int] = None            # ID TMDB — enriquece metadados automaticamente
    status: str = "watchlist"                # Status inicial ('watchlist' | 'watched')
    year: Optional[int] = None               # Ano (opcional — vem do TMDB se tmdb_id fornecido)
    letterboxd_uri: Optional[str] = None     # URI Letterboxd para dedup (sync RSS/CSV)
    source: str = "manual"                   # Origem da entrada


class LogWatchBody(BaseModel):
    """Corpo da requisição para logar uma sessão de visualização."""
    watched_date: Optional[str] = None       # Data YYYY-MM-DD (padrão: hoje)
    rating: Optional[float] = None           # Nota 0.5–5.0 (opcional)
    review: Optional[str] = None             # Texto da review (opcional)
    tags: Optional[list[str]] = None         # Etiquetas da sessão (opcional)
    rewatch: Optional[bool] = None           # Se é revisão (inferido automaticamente se None)
    source: str = "manual"                   # Origem da sessão
    companion_ids: Optional[list[str]] = None
    watch_location_id: Optional[str] = None


class PreviousFilm(BaseModel):
    """O filme antes de um registro, como `log_watch` devolveu em `previous`."""
    status: Literal["watchlist", "watched"]
    rating: Optional[float] = None
    rating_source: Optional[str] = None
    liked: Optional[bool] = None
    last_watched_date: Optional[date] = None
    watchlist_added_at: Optional[datetime] = None


class UndoWatchBody(BaseModel):
    """Corpo para desfazer o registro de uma sessão."""
    previous: PreviousFilm


class FilmFields(BaseModel):
    """Colunas do filme que uma mudança pode trocar. Só as enviadas contam."""
    status: Literal["watchlist", "watched"] = "watchlist"
    watchlist_added_at: Optional[datetime] = None
    tmdb_id: Optional[int] = None
    imdb_id: Optional[str] = None
    title: str = ""
    normalizado: str = ""
    year: Optional[int] = None
    director: Optional[list[str]] = None
    genres: Optional[list[str]] = None
    runtime: Optional[int] = None
    overview: Optional[str] = None
    original_language: Optional[str] = None
    countries: Optional[list[str]] = None
    poster_url: Optional[str] = None
    backdrop_url: Optional[str] = None
    poster_palette: Optional[str] = None


class FilmChange(BaseModel):
    """O filme antes e depois de uma mudança, como ela devolveu em `previous`."""
    before: FilmFields
    after: FilmFields


class UndoFilmBody(BaseModel):
    """Corpo para desfazer uma mudança no filme."""
    previous: FilmChange


class SessionFields(BaseModel):
    """Campos da sessão que a edição pode trocar."""
    watched_date: date
    rating: Optional[float] = None
    rewatch: Optional[bool] = None
    review: Optional[str] = None
    tags: Optional[list[str]] = None
    watch_location_id: Optional[str] = None


class FilmCount(BaseModel):
    """Contagem de sessões e "visto por último" do filme."""
    times_watched: int = 0
    last_watched_date: Optional[date] = None


class SessionPhoto(BaseModel):
    """A sessão, as pessoas dela e a contagem do filme num momento."""
    session: SessionFields
    people: list[str]
    film: FilmCount


class SessionChange(BaseModel):
    """A sessão antes e depois de uma edição, como ela devolveu em `previous`."""
    before: SessionPhoto
    after: SessionPhoto


class UndoDiaryEditBody(BaseModel):
    """Corpo para desfazer a edição de uma sessão."""
    previous: SessionChange


class WatchLocationBody(BaseModel):
    """Criar um local reutilizável de sessão."""

    name: str
    kind: str


class RatingBody(BaseModel):
    """Corpo da requisição para definir a nota de um filme."""
    rating: float  # Nota obrigatória (0.5–5.0)


class LikeBody(BaseModel):
    """Corpo da requisição para curtir/descurtir um filme."""
    liked: bool  # True = curtir, False = descurtir


class StatusBody(BaseModel):
    """Corpo da requisição para atualizar o status de um filme."""
    status: str  # 'watchlist' | 'watched'


class NotesBody(BaseModel):
    """Corpo da requisição para atualizar as anotações de um filme."""
    notes: str  # Texto das anotações (pode ser vazio string para limpar)


class FavoritesBody(BaseModel):
    """Corpo da requisição para substituir a vitrine de favoritos."""
    ids: list[str]  # Lista de até 4 movie_ids em ordem de posição


class CreateListBody(BaseModel):
    """Corpo da requisição para criar uma nova lista/coleção."""
    name: str                              # Nome da lista (obrigatório)
    description: str = ""                  # Descrição opcional
    accent: Optional[str] = None          # Cor de acento OKLCH (opcional)
    ranked: bool = False                   # Se é lista ordenada (ranking)


class UpdateListBody(BaseModel):
    """Corpo da requisição para atualizar uma lista (todos os campos opcionais)."""
    name: Optional[str] = None
    description: Optional[str] = None
    accent: Optional[str] = None
    ranked: Optional[bool] = None


class AddToListBody(BaseModel):
    """Corpo da requisição para adicionar um filme a uma lista."""
    movie_id: str               # ID do filme a adicionar
    position: Optional[int] = None  # Posição na lista (para listas ranked)


class AddVaultItemBody(BaseModel):
    """Corpo da requisição para adicionar um item ao Cofre de um filme."""
    type: str                          # 'video' | 'article' | 'essay' | 'review'
    title: str                         # Título do conteúdo
    url: Optional[str] = None          # URL do conteúdo (opcional)
    source: Optional[str] = None       # Domínio de exibição (derivado da URL se não informado)


class KeptList(BaseModel):
    """Os campos de uma lista excluída."""
    name: str
    description: str = ""
    accent: Optional[str] = None
    ranked: Optional[bool] = None
    created_at: datetime


class KeptListItem(BaseModel):
    """Um filme de uma lista excluída e a posição dele."""
    movie_id: str
    position: Optional[int] = None


class RestoreListBody(BaseModel):
    """O `kept` que a exclusão da lista devolveu."""
    list: KeptList
    items: list[KeptListItem]


class RestoreVaultBody(BaseModel):
    """O `kept` que a remoção do item do Cofre devolveu."""
    movie_id: str
    type: Literal["video", "article", "essay", "review"]
    title: str
    url: Optional[str] = None
    source: Optional[str] = None
    created_at: Optional[datetime] = None


class RefreshMetadataBody(BaseModel):
    """Corpo da requisição para rebuscar metadados de um filme no TMDB (spec 050)."""
    tmdb_id: Optional[int] = None  # Se informado, aplica esse candidato (troca de match)


class UpdateMovieCatalogBody(BaseModel):
    """Corpo da requisição para editar campos de catálogo de um filme (spec 050)."""
    title: Optional[str] = None
    year: Optional[int] = None
    director: Optional[list[str]] = None
    genres: Optional[list[str]] = None
    runtime: Optional[int] = None
    overview: Optional[str] = None


class UpdateDiaryEntryBody(BaseModel):
    """Corpo da requisição para editar uma sessão do diário (spec 050)."""
    watched_date: Optional[str] = None  # Data YYYY-MM-DD
    rating: Optional[float] = None
    review: Optional[str] = None
    tags: Optional[list[str]] = None
    rewatch: Optional[bool] = None
    companion_ids: Optional[list[str]] = None
    watch_location_id: Optional[str] = None


class ReorderDiaryBody(BaseModel):
    """Corpo da requisição para reordenar sessões de um mesmo dia (spec 050)."""
    watched_date: str            # Data YYYY-MM-DD cujas sessões serão reordenadas
    ordered_ids: list[str]       # IDs das sessões daquele dia, na ordem desejada


# ═════════════════════════════════════════════════════════════════════════════
# ENDPOINTS COM PATH FIXO — devem vir ANTES dos endpoints com {movie_id}
#
# IMPORTANTE: No FastAPI, a ordem de registro importa.
# "watchlist", "diary", "stats", "home", etc. devem ser registrados
# ANTES de "/{movie_id}" para não serem interpretados como IDs de filmes.
# ═════════════════════════════════════════════════════════════════════════════

# ── Busca TMDB (sem gravar no banco) ─────────────────────────────────────────

@router.get("/watch-locations")
def list_watch_locations_endpoint(q: str = "", user: dict = Depends(require_user)) -> dict:
    """Listar locais incrementais de cinema e streaming."""
    return {"status": "ok", "locations": list_watch_locations(q)}


@router.post("/watch-locations", status_code=201)
def create_watch_location_endpoint(body: WatchLocationBody, user: dict = Depends(require_user)) -> dict:
    """Criar ou reutilizar um local incremental."""
    return _check_result(create_watch_location(body.name, body.kind))


@router.delete("/watch-locations/{location_id}")
def delete_watch_location_endpoint(location_id: str, user: dict = Depends(require_user)) -> dict:
    """Desfazer o cadastro de um local (409 se alguma sessão já o usa)."""
    return _check_result(delete_unused_location(location_id))


@router.get("/tmdb/search")
def tmdb_search(
    q: str = Query(..., description="Título ou parte do título para buscar no TMDB"),
    user: dict = Depends(require_user),
) -> dict:
    """Buscar filmes no TMDB por título (para os modais de busca da UI).

    Não grava nada — é uma consulta ao TMDB para apresentar opções antes
    de adicionar ao catálogo.

    Args:
        q: Texto de busca.
        user: Usuário autenticado.

    Returns:
        Dict com "results": lista de até 6 filmes TMDB (tmdb_id, title, year, poster_url).
    """
    results = search_movie(q)
    return {"status": "ok", "results": results}


# ── Listagens de catálogo ─────────────────────────────────────────────────────

@router.get("")
def list_movies_endpoint(
    status: Optional[str] = Query(default=None, description="'watched' | 'watchlist'"),
    sort: str = Query(default="recent", description="'recent'|'rating'|'title'|'director'|'year'|'runtime'"),
    genre: Optional[str] = Query(default=None, description="Filtrar por gênero (match parcial)"),
    tag: Optional[str] = Query(default=None, description="Filtrar por etiqueta exata"),
    filter: Optional[str] = Query(default=None, description="Chip: 'all'|'watched'|'liked'|'watchlist'|'rated'"),
    user: dict = Depends(require_user),
) -> dict:
    """Listar filmes do catálogo com filtros e ordenação.

    Args:
        status: Filtrar por status (None = todos).
        sort: Critério de ordenação.
        genre: Filtrar por gênero (match parcial).
        tag: Filtrar por etiqueta (tela de etiqueta).
        filter: Chip de filtro da UI.
        user: Usuário autenticado.

    Returns:
        Dict com "movies": lista de filmes para o grid.
    """
    movies = list_movies(status=status, sort=sort, genre=genre, tag=tag, filter=filter)
    return {"status": "ok", "movies": movies}


@router.get("/sessoes")
def get_sessoes_endpoint(
    filme: str = "",
    data: str = "",
    hora_minima: str = "",
    cinemas: str = "",
    perto_de: str = "",
    lat: Optional[float] = None,
    lng: Optional[float] = None,
    raio_km: float = 3.0,
    user: dict = Depends(require_user),
) -> dict:
    """Sessões de cinema nos cinemas favoritos (spec 086) ou perto de um lugar.

    Query: `filme` (parcial, sem acento), `data` (AAAA-MM-DD, padrão hoje), `hora_minima` (HH:MM),
    `cinemas` (apelidos/nomes separados por vírgula; vazio = todos os favoritos).
    Proximidade: `perto_de` (texto, ex.: "região da Paulista") ou `lat`+`lng`, com `raio_km` (padrão 3).
    Declarada antes de `/{movie_id}` para "sessoes" não ser lido como id de filme.

    Raises:
        HTTPException: 422 quando data/hora/cinema são inválidos; 200 com `avisos` se algum cinema falhou.
    """
    from agents.akane.showtimes.service import buscar_sessoes

    lista = [c.strip() for c in cinemas.split(",") if c.strip()]
    resultado = buscar_sessoes(
        filme or None, data or None, hora_minima or None, lista or None,
        perto_de=perto_de or None, latitude=lat, longitude=lng, raio_km=raio_km,
    )
    if not resultado.get("ok"):
        raise HTTPException(status_code=422, detail=f"{resultado['erro']} {resultado.get('hint', '')}".strip())
    return resultado


@router.get("/watchlist")
def get_watchlist_endpoint(user: dict = Depends(require_user)) -> dict:
    """Retornar filmes na watchlist (status='watchlist').

    Returns:
        Dict com "movies": lista de filmes com metadados de exibição.
    """
    movies = get_watchlist()
    return {"status": "ok", "movies": movies}


@router.get("/diary")
def get_diary_endpoint(
    limit: int = Query(default=50, description="Número máximo de sessões a retornar"),
    user: dict = Depends(require_user),
) -> dict:
    """Retornar o diário de sessões em ordem cronológica decrescente.

    Args:
        limit: Número máximo de sessões (padrão 50).
        user: Usuário autenticado.

    Returns:
        Dict com "entries": lista de sessões com poster_url do filme.
    """
    entries = get_diary(limit=limit)
    return {"status": "ok", "entries": entries}


@router.get("/stats")
def get_stats_endpoint(
    year: Optional[int] = Query(default=None, description="Ano de referência (padrão: ano atual)"),
    month: Optional[int] = Query(default=None, ge=1, le=12, description="Mês 1-12 (padrão: ano inteiro)"),
    user: dict = Depends(require_user),
) -> dict:
    """Estatísticas + Rewind no contrato `StatsPayload` do Design System (spec 072).

    Substituiu o antigo `/stats` e o `/rewind`: uma tela só, um endpoint só.

    Args:
        year: Ano (padrão: ano atual).
        month: Mês para fechar o foco; ausente = ano inteiro.
        user: Usuário autenticado.

    Returns:
        StatsPayload: period, previous, kpis, daily, monthly, distribution, rankings, records, moments.
    """
    result = get_stats_payload(year=year or 0, month=month)
    if result.get("status") == "error":
        raise HTTPException(status_code=400, detail=result.get("message"))
    return result


# ── Agregações — Onda 4 ───────────────────────────────────────────────────────

@router.get("/home")
def get_home_endpoint(user: dict = Depends(require_user)) -> dict:
    """Retornar todos os blocos da tela Início em uma única chamada.

    Retorna: favorites, recent_activity, watchlist_highlight,
    rating_histogram, sessions_7d, last_session, counts.

    Returns:
        Dict com todos os blocos do Início.
    """
    return get_home()


@router.get("/heatmap")
def get_heatmap_endpoint(
    year: Optional[int] = Query(default=None, description="Ano do heatmap (padrão: ano atual)"),
    user: dict = Depends(require_user),
) -> dict:
    """Retornar sessões por dia do ano para o componente Heatmap.

    Returns:
        Dict com "year" e "days": lista de {date, count} para cada dia.
    """
    return get_heatmap(year=year)


@router.get("/people")
def get_people_endpoint(
    limit: int = Query(default=10, description="Número máximo de pessoas a retornar"),
    user: dict = Depends(require_user),
) -> dict:
    """Retornar as pessoas que mais aparecem no catálogo (direção + elenco).

    Args:
        limit: Número máximo (padrão 10).
        user: Usuário autenticado.

    Returns:
        Dict com "people": lista de {name, count, roles}.
    """
    people = get_top_people(limit=limit)
    return {"status": "ok", "people": people}


# ── Sincronização Letterboxd — Onda 2 ───────────────────────────────────────
#
# O sync é acionado manualmente pelo usuário (botão na UI) ou pelo cron diário.
# O endpoint retorna 202 Accepted e o resultado do sync como JSON.

@router.post("/sync-letterboxd", status_code=202)
def sync_letterboxd_endpoint(user: dict = Depends(require_user)) -> dict:
    """Sincronizar o diário Letterboxd RSS com o catálogo.

    Busca o feed RSS configurado em LETTERBOXD_USERNAME e upserta as entradas.
    Idempotente: rodar múltiplas vezes não cria duplicatas.

    Returns:
        Dict com contadores: created, updated, skipped, errors.

    Raises:
        HTTPException: 500 se LETTERBOXD_USERNAME não estiver configurada.
    """
    # Importação tardia para evitar circular import e para que o módulo seja carregado
    # apenas quando o endpoint for chamado (scripts/ não é importado na inicialização)
    from scripts.sync_letterboxd import run_sync  # noqa: PLC0415

    import os
    if not os.getenv("LETTERBOXD_USERNAME"):
        raise HTTPException(
            status_code=500,
            detail="LETTERBOXD_USERNAME não configurada no servidor.",
        )

    resultado = run_sync(yesterday_only=False, enrich_tmdb=True)
    return {"status": "ok", **resultado}


@router.get("/favorites")
def get_favorites_endpoint(user: dict = Depends(require_user)) -> dict:
    """Retornar a vitrine de favoritos em ordem de posição.

    Returns:
        Dict com "favorites": lista de filmes favoritos com poster.
    """
    return get_favorites()


@router.put("/favorites")
def set_favorites_endpoint(
    body: FavoritesBody,
    user: dict = Depends(require_user),
) -> dict:
    """Substituir a vitrine de favoritos (máximo 4 filmes vistos).

    Operação atômica: delete-all + insert em uma transação.

    Args:
        body: Lista de IDs (até 4) em ordem de posição.
        user: Usuário autenticado.

    Returns:
        Dict com os novos favoritos.

    Raises:
        HTTPException: 400 se algum ID não existir ou filme não estiver como 'watched'.
    """
    return _check_result(set_favorites(ids=body.ids))


# ── Listas/Coleções — Onda 5 ─────────────────────────────────────────────────

@router.get("/lists")
def list_collections_endpoint(user: dict = Depends(require_user)) -> dict:
    """Retornar todas as listas com contagem de filmes em cada uma.

    Returns:
        Dict com "lists": lista de coleções com id, name, description, accent, count.
    """
    lists = get_lists()
    return {"status": "ok", "lists": lists}


@router.post("/lists", status_code=201)
def create_list_endpoint(body: CreateListBody, user: dict = Depends(require_user)) -> dict:
    """Criar uma nova lista/coleção de filmes.

    Args:
        body: Nome (obrigatório), descrição, accent e ranked (opcionais).
        user: Usuário autenticado.

    Returns:
        Dict com status "ok" e id da lista criada.
    """
    return _check_result(create_list(
        name=body.name,
        description=body.description,
        accent=body.accent,
        ranked=body.ranked,
    ))


@router.get("/lists/{list_id}")
def get_list_endpoint(list_id: str, user: dict = Depends(require_user)) -> dict:
    """Retornar detalhe de uma lista com os filmes que a compõem.

    Args:
        list_id: UUID da lista.
        user: Usuário autenticado.

    Returns:
        Dict com "list" e "films".
    """
    return _check_result(get_list(list_id=list_id))


@router.patch("/lists/{list_id}")
def update_list_endpoint(
    list_id: str,
    body: UpdateListBody,
    user: dict = Depends(require_user),
) -> dict:
    """Atualizar campos de uma lista (todos opcionais).

    Args:
        list_id: UUID da lista.
        body: Campos a atualizar.
        user: Usuário autenticado.
    """
    # Passa apenas os campos que foram enviados (não-None)
    kwargs = body.model_dump(exclude_none=True)
    return _check_result(update_list(list_id=list_id, **kwargs))


@router.delete("/lists/{list_id}", status_code=200)
def delete_list_endpoint(list_id: str, user: dict = Depends(require_user)) -> dict:
    """Remover uma lista e seus itens (CASCADE).

    Args:
        list_id: UUID da lista.
        user: Usuário autenticado.
    """
    return _check_result(delete_list(list_id=list_id))


@router.post("/lists/{list_id}/restore")
def restore_list_endpoint(list_id: UUID, body: RestoreListBody, user: dict = Depends(require_user)) -> dict:
    """Desfazer a exclusão de uma lista.

    Args:
        list_id: UUID da lista excluída.
        body: O `kept` que a exclusão devolveu.
        user: Usuário autenticado.
    """
    return _check_result(restore_list(str(list_id), body.model_dump(mode="json")))


@router.post("/lists/{list_id}/items", status_code=201)
def add_to_list_endpoint(
    list_id: str,
    body: AddToListBody,
    user: dict = Depends(require_user),
) -> dict:
    """Adicionar um filme a uma lista.

    Args:
        list_id: UUID da lista.
        body: movie_id (obrigatório) e position (opcional).
        user: Usuário autenticado.
    """
    return _check_result(add_to_list(
        list_id=list_id,
        movie_id=body.movie_id,
        position=body.position,
    ))


@router.delete("/lists/{list_id}/items/{movie_id}", status_code=200)
def remove_from_list_endpoint(
    list_id: str,
    movie_id: str,
    user: dict = Depends(require_user),
) -> dict:
    """Remover um filme de uma lista.

    Args:
        list_id: UUID da lista.
        movie_id: ID do filme.
        user: Usuário autenticado.
    """
    return _check_result(remove_from_list(list_id=list_id, movie_id=movie_id))


# ── Etiquetas — Onda 5 ────────────────────────────────────────────────────────

@router.get("/tags")
def get_tags_endpoint(user: dict = Depends(require_user)) -> dict:
    """Retornar a nuvem de etiquetas com contagem e flag de pessoa.

    Returns:
        Dict com "tags": lista de {name, count, person}.
    """
    return get_tags()


# ── Cofre — vault/{vault_id} como path fixo antes de /{movie_id} ─────────────

@router.delete("/vault/{vault_id}", status_code=200)
def delete_vault_endpoint(vault_id: str, user: dict = Depends(require_user)) -> dict:
    """Remover um item do Cofre pelo ID.

    Args:
        vault_id: ID do item do Cofre.
        user: Usuário autenticado.
    """
    return _check_result(delete_vault_item(vault_id=vault_id))


@router.post("/vault/{vault_id}/restore")
def restore_vault_endpoint(vault_id: str, body: RestoreVaultBody, user: dict = Depends(require_user)) -> dict:
    """Desfazer a remoção de um item do Cofre.

    Args:
        vault_id: ID do item removido.
        body: O `kept` que a remoção devolveu.
        user: Usuário autenticado.
    """
    return _check_result(restore_vault_item(vault_id, body.model_dump(mode="json")))


# ── Diário — diary/{diary_id} como path fixo antes de /{movie_id} ────────────
#
# IMPORTANTE: "/diary/reorder" precisa ser registrado ANTES de "/diary/{diary_id}"
# para o mesmo método (PATCH) — senão o FastAPI tentaria casar "reorder" como um
# diary_id.

@router.patch("/diary/reorder")
def reorder_diary_endpoint(body: ReorderDiaryBody, user: dict = Depends(require_user)) -> dict:
    """Reordenar sessões de um mesmo dia (spec 050, FR-012).

    Args:
        body: Data e lista de ids de sessão na ordem desejada.
        user: Usuário autenticado.

    Raises:
        HTTPException: 400 se algum id não pertencer a uma sessão com essa data.
    """
    return _check_result(reorder_diary_entries(
        watched_date=body.watched_date,
        ordered_ids=body.ordered_ids,
    ))


@router.patch("/diary/{diary_id}")
def update_diary_endpoint(
    diary_id: str,
    body: UpdateDiaryEntryBody,
    user: dict = Depends(require_user),
) -> dict:
    """Editar manualmente uma sessão do diário (spec 050, FR-009).

    Atualização parcial — só os campos enviados no body mudam.

    Args:
        diary_id: ID da sessão a editar.
        body: Campos a atualizar (todos opcionais).
        user: Usuário autenticado.

    Returns:
        Dict com a sessão atualizada, os agregados recalculados do filme e `previous` (para o Desfazer).
    """
    return _check_result(with_edit_undo(diary_id, lambda: update_diary_entry(
        diary_id=diary_id,
        watched_date=body.watched_date,
        rating=body.rating,
        review=body.review,
        tags=body.tags,
        rewatch=body.rewatch,
        companion_ids=body.companion_ids if "companion_ids" in body.model_fields_set else None,
        watch_location_id=body.watch_location_id,
        set_watch_location="watch_location_id" in body.model_fields_set,
    )))


@router.post("/diary/{diary_id}/undo-edit")
def undo_diary_edit_endpoint(diary_id: str, body: UndoDiaryEditBody, user: dict = Depends(require_user)) -> dict:
    """Desfazer a edição de uma sessão (409 se ela mudou de novo depois).

    Args:
        diary_id: ID da sessão editada.
        body: O `previous` que veio na resposta da edição.
        user: Usuário autenticado.
    """
    return _check_result(undo_diary_edit(diary_id, body.previous.model_dump(mode="json")))


@router.delete("/diary/{diary_id}", status_code=200)
def delete_diary_endpoint(diary_id: str, user: dict = Depends(require_user)) -> dict:
    """Remover uma sessão do diário e recalcular contadores do filme.

    Args:
        diary_id: ID da sessão de diário.
        user: Usuário autenticado.
    """
    return _check_result(delete_diary_entry(diary_id=diary_id))


@router.post("/diary/{diary_id}/restore")
def restore_diary_endpoint(diary_id: str, user: dict = Depends(require_user)) -> dict:
    """Desfazer a exclusão de uma sessão.

    Args:
        diary_id: ID da sessão apagada.
        user: Usuário autenticado.
    """
    return _check_result(restore_diary_entry(diary_id))


@router.post("/diary/{diary_id}/undo")
def undo_watch_endpoint(diary_id: str, body: UndoWatchBody, user: dict = Depends(require_user)) -> dict:
    """Desfazer o registro de uma sessão: ela sai do diário e o filme volta a como estava.

    Args:
        diary_id: ID da sessão recém-registrada.
        body: O `previous` que veio na resposta do registro.
        user: Usuário autenticado.
    """
    return _check_result(undo_log_watch(diary_id, body.previous.model_dump()))


# ═════════════════════════════════════════════════════════════════════════════
# ENDPOINTS DE ESCRITA (POST sem parâmetro de path) — antes dos /{movie_id}
# ═════════════════════════════════════════════════════════════════════════════

@router.post("", status_code=201)
def add_movie_endpoint(body: AddMovieBody, user: dict = Depends(require_user)) -> dict:
    """Adicionar um filme ao catálogo (watchlist ou watched).

    Se tmdb_id for fornecido, busca metadados completos do TMDB automaticamente.
    Em caso de falha do TMDB, o filme é criado sem poster_url (SC-005).

    Args:
        body: Dados do filme (title ou tmdb_id obrigatório).
        user: Usuário autenticado.

    Returns:
        Dict com status "ok" e id do filme criado.

    Raises:
        HTTPException: 400 se o filme já existir ou dados inválidos.
    """
    return _check_result(add_movie(
        title=body.title,
        tmdb_id=body.tmdb_id,
        status=body.status,
        year=body.year,
        letterboxd_uri=body.letterboxd_uri,
        source=body.source,
    ))


# ═════════════════════════════════════════════════════════════════════════════
# ENDPOINTS COM {movie_id} — devem vir DEPOIS dos paths fixos
# ═════════════════════════════════════════════════════════════════════════════

@router.get("/{movie_id}")
def get_movie_endpoint(movie_id: str, user: dict = Depends(require_user)) -> dict:
    """Retornar detalhe completo de um filme: metadados + people + vault + diary.

    Aceita ID UUID direto ou texto para fuzzy match.

    Args:
        movie_id: ID do filme ou texto de busca fuzzy.
        user: Usuário autenticado.

    Returns:
        Dict com "movie", "people", "vault" e "diary".

    Raises:
        HTTPException: 404 se o filme não for encontrado.
    """
    result = get_movie_detail(movie_id)
    if result.get("status") == "error":
        # 404 para "não encontrado" (não 400)
        raise HTTPException(status_code=404, detail=result.get("message"))

    # Nota do Caderno da Kurisu ligada ao filme (spec 080, fatia 3b): None se ainda não existe ou se o Caderno não responde.
    # Usa o id real do filme (o parâmetro da URL pode ser texto fuzzy).
    try:
        from agents.kurisu.notes.entities import get_item_note
        linked = get_item_note("akane", "movie", result["movie"]["id"]).get("note")
        result["movie"]["note_id"] = linked["id"] if linked else None
    except Exception:
        if isinstance(result.get("movie"), dict):
            result["movie"]["note_id"] = None
    return result


@router.post("/{movie_id}/watch", status_code=201)
def log_watch_endpoint(
    movie_id: str,
    body: LogWatchBody,
    user: dict = Depends(require_user),
) -> dict:
    """Logar uma sessão de visualização do filme.

    Insere entrada no diário E atualiza o filme (status, contadores, nota)
    em uma única transação PostgreSQL.

    Args:
        movie_id: ID do filme.
        body: Dados da sessão (data, nota, review, tags, rewatch).
        user: Usuário autenticado.

    Returns:
        Dict com diary_id e mensagem de confirmação.

    Raises:
        HTTPException: 400 se dados inválidos (nota fora do range, etc.).
        HTTPException: 404 se filme não encontrado.
    """
    result = log_watch(
        movie_id=movie_id,
        watched_date=body.watched_date,
        rating=body.rating,
        review=body.review,
        tags=body.tags,
        rewatch=body.rewatch,
        source=body.source,
        companion_ids=body.companion_ids,
        watch_location_id=body.watch_location_id,
    )
    if result.get("status") == "error":
        raise HTTPException(status_code=400, detail=result.get("message"))
    return result


@router.post("/{movie_id}/refresh-metadata")
def refresh_metadata_endpoint(
    movie_id: str,
    body: RefreshMetadataBody,
    user: dict = Depends(require_user),
) -> dict:
    """Rebuscar metadados do filme no TMDB — botão "Buscar Dados" (spec 050, FR-006/FR-007).

    Sobrescreve os campos de catálogo (título, ano, diretor, gêneros, duração,
    sinopse, pôsteres); nunca toca em dados pessoais (status, rating, liked, tags,
    notes) nem de proveniência (letterboxd_uri, source).

    Args:
        movie_id: ID do filme.
        body: `tmdb_id` opcional — quando informado, aplica esse candidato
            específico (fluxo de "trocar filme" após buscar em
            `GET /tmdb/search`); quando omitido, usa o tmdb_id já salvo ou busca
            por título+ano.
        user: Usuário autenticado.

    Raises:
        HTTPException: 400 se o filme não existir ou o TMDB não retornar dados
            (nesse caso, nenhuma coluna é alterada).
    """
    return _check_result(with_undo(movie_id, lambda: refresh_movie_metadata(movie_id=movie_id, tmdb_id=body.tmdb_id)))


@router.patch("/{movie_id}/catalog")
def update_catalog_endpoint(
    movie_id: str,
    body: UpdateMovieCatalogBody,
    user: dict = Depends(require_user),
) -> dict:
    """Editar manualmente os campos de catálogo de um filme (spec 050, FR-008).

    Atualização parcial — só os campos enviados no body mudam.

    Args:
        movie_id: ID do filme.
        body: Campos a atualizar (todos opcionais).
        user: Usuário autenticado.
    """
    return _check_result(with_undo(movie_id, lambda: update_movie_catalog(
        movie_id=movie_id,
        title=body.title,
        year=body.year,
        director=body.director,
        genres=body.genres,
        runtime=body.runtime,
        overview=body.overview,
    )))


@router.post("/{movie_id}/undo")
def undo_film_endpoint(movie_id: str, body: UndoFilmBody, user: dict = Depends(require_user)) -> dict:
    """Desfazer uma mudança no filme: situação, dados editados ou troca pelo TMDB (409 se ele mudou de novo depois).

    Args:
        movie_id: ID do filme.
        body: O `previous` que veio na resposta da mudança.
        user: Usuário autenticado.
    """
    # exclude_unset: só voltam as colunas que a mudança trocou.
    return _check_result(undo_change(movie_id, body.previous.model_dump(mode="json", exclude_unset=True)))


@router.post("/{movie_id}/restore")
def restore_movie_endpoint(movie_id: str, user: dict = Depends(require_user)) -> dict:
    """Desfazer a exclusão de um filme: ele volta com diário, listas, Cofre e vitrine.

    Args:
        movie_id: ID do filme excluído.
        user: Usuário autenticado.
    """
    return _check_result(restore_movie(movie_id))


@router.patch("/{movie_id}/rating")
def rate_movie_endpoint(
    movie_id: str,
    body: RatingBody,
    user: dict = Depends(require_user),
) -> dict:
    """Definir a nota atual do filme (rating_source='own').

    Args:
        movie_id: ID do filme.
        body: Nova nota (0.5–5.0).
        user: Usuário autenticado.
    """
    return _check_result(rate_movie(movie_id=movie_id, rating=body.rating))


@router.patch("/{movie_id}/like")
def set_like_endpoint(
    movie_id: str,
    body: LikeBody,
    user: dict = Depends(require_user),
) -> dict:
    """Marcar ou desmarcar o coração (curtir) de um filme.

    Args:
        movie_id: ID do filme.
        body: {"liked": true|false}.
        user: Usuário autenticado.
    """
    return _check_result(set_like(movie_id=movie_id, liked=body.liked))


@router.patch("/{movie_id}/status")
def update_status_endpoint(
    movie_id: str,
    body: StatusBody,
    user: dict = Depends(require_user),
) -> dict:
    """Atualizar o status de um filme (watchlist ↔ watched).

    Args:
        movie_id: ID do filme.
        body: Novo status ('watchlist' | 'watched').
        user: Usuário autenticado.
    """
    return _check_result(with_undo(movie_id, lambda: update_movie_status(movie_id=movie_id, status=body.status)))


@router.patch("/{movie_id}/notes")
def set_notes_endpoint(
    movie_id: str,
    body: NotesBody,
    user: dict = Depends(require_user),
) -> dict:
    """Atualizar as anotações soltas de um filme.

    Args:
        movie_id: ID do filme.
        body: Texto das anotações (vazio para limpar).
        user: Usuário autenticado.
    """
    return _check_result(set_notes(movie_id=movie_id, notes=body.notes))


@router.delete("/{movie_id}", status_code=200)
def delete_movie_endpoint(movie_id: str, user: dict = Depends(require_user)) -> dict:
    """Remover um filme do catálogo (soft delete — preserva diary_entries).

    Args:
        movie_id: ID do filme.
        user: Usuário autenticado.
    """
    return _check_result(delete_movie(movie_id=movie_id))


# ── Cofre (por filme) — path /{movie_id}/vault ────────────────────────────────

@router.get("/{movie_id}/vault")
def get_vault_endpoint(movie_id: str, user: dict = Depends(require_user)) -> dict:
    """Retornar itens do Cofre de um filme.

    Args:
        movie_id: ID do filme.
        user: Usuário autenticado.

    Returns:
        Dict com "items": lista de itens do Cofre.
    """
    items = get_vault(movie_id=movie_id)
    return {"status": "ok", "items": items}


@router.post("/{movie_id}/vault", status_code=201)
def add_vault_endpoint(
    movie_id: str,
    body: AddVaultItemBody,
    user: dict = Depends(require_user),
) -> dict:
    """Adicionar um item ao Cofre de um filme.

    Args:
        movie_id: ID do filme.
        body: Tipo, título, URL (opcional) e source (opcional).
        user: Usuário autenticado.
    """
    return _check_result(add_vault_item(
        movie_id=movie_id,
        type=body.type,
        title=body.title,
        url=body.url,
        source=body.source,
    ))
