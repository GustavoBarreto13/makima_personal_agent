"""Router de livros — expõe as tools da Frieren como endpoints REST.

Cada endpoint embrulha diretamente uma função de tool da Frieren ou executa
queries diretas no PostgreSQL via run_select de agents.db.

Diferença importante em relação ao router de finanças (finances.py):
As tools da Nami retornam dicts com {"status": "ok"|"error"}, fáceis de checar.
As tools da Frieren retornam **strings HTML** (ex: "<b>Duna</b> adicionado...").
Por isso usamos _books_check() em vez de _check_result() para detectar erros.

Usage:
    # Em main.py:
    from webapp.backend.routers import books as books_router
    app.include_router(books_router.router, prefix="/api/books", tags=["books"])
"""

# re é usado em _books_check para remover tags HTML das mensagens de erro
import re

# Optional permite campos que podem ser None (ex.: author: Optional[str] = None)
from typing import Any, Optional

# Imports do FastAPI: APIRouter (agrupa rotas), Depends (injeção de dependências),
# HTTPException (lança erros HTTP), Query (extrai query params tipados)
from fastapi import APIRouter, Depends, HTTPException, Query

# BaseModel é a base de todos os modelos Pydantic (validação do body da requisição)
from pydantic import BaseModel

# require_user é a dependência de autenticação — bloqueia rotas não autenticadas
# Deve ser incluída em TODAS as rotas /api/* sem exceção
from webapp.backend.deps import require_user

# ─── Tools da Frieren — importadas diretamente (sem instanciar agente) ────────

# Funções de mutação — retornam strings HTML como confirmação ou descrição de erro
from agents.frieren.tools import (
    add_book_entry,     # Adiciona livro ao catálogo (enriquece via Google Books) e devolve o ID dele
    log_reading_by_id,  # Registra uma sessão de leitura no livro do ID
    finish_book_by_id,       # Marca livro como lido (pelo ID — não confunde edições de mesmo título)
    update_book_status_by_id, # Troca o status pelo ID e mantém as datas coerentes (abandono etc.)
    update_book_pages_by_id,    # Corrige o total de páginas de uma edição
    update_book_metadata_by_id, # Atualiza campos de metadados do livro diretamente por ID
    delete_book,        # Soft delete — marca deleted=TRUE
    delete_reading_log, # Hard delete de uma sessão de leitura pelo ID
)

# Função de consulta estruturada — retorna dict (não string HTML)
from agents.frieren.tools import get_book_by_id
from agents.frieren.tools import find_by_isbn


# Tools de estantes, feed de atividade e heatmap — retornam dicts com status
from agents.frieren.tools import (
    get_shelves, create_shelf, update_shelf, delete_shelf,
    add_book_to_shelf, remove_book_from_shelf,
    get_activity_feed, get_heatmap_data,
)

# Tools de marcações coloridas por livro (book_bullets) — retornam dicts com status
from agents.frieren.tools import (
    list_book_bullets, create_book_bullet, update_book_bullet, delete_book_bullet,
)

# Spec 073: coração, vitrine de favoritos e "Desfazer" — retornam dicts com status
from agents.frieren.tools import (
    set_book_like, get_book_favorites, set_book_favorites, restore_book, restore_reading_log,
    start_reread_by_id, cancel_reread_by_id,
)

# Foto do livro antes e depois de cada gravação, para o "Desfazer" devolver tudo como estava
from agents.frieren.undo import undo_changes, with_undo

# Spec 073: Início e Estatísticas no contrato do Design System
from agents.frieren.tools_stats import get_books_home, get_stats_payload

# _fetch_google_books: busca metadados de livros na Google Books API
from agents.frieren.tools import _fetch_google_books, _after_local_change

# run_select executa SELECT no PostgreSQL e retorna lista de dicts
# run_dml executa INSERT/UPDATE/DELETE no PostgreSQL
from agents.db import run_select, run_dml


# ─── Listas de padrões de erro das tools da Frieren ─────────────────────────

# As tools da Frieren retornam strings HTML, não dicts com "status".
# Precisamos detectar se a resposta indica erro verificando se a mensagem
# contém algum desses padrões (em minúsculas para comparação case-insensitive).
_FRIEREN_ERRORS = [
    "nenhum livro encontrado",   # Livro não localizado pelo título/autor/ISBN
    "status inválido",           # Status fora dos valores aceitos
    "não pode ser negativo",     # Número de páginas negativo
    "ultrapassa o total",        # Página atual maior que o total de páginas do livro
    "menor que a última",        # Página informada é menor que a última registrada
    "nenhum progresso",          # delta de páginas lidas é zero
    "a avaliação deve ser",      # Rating fora do intervalo 1.0-5.0
    "não encontrei",             # Livro não encontrado no catálogo (update_book_pages)
    "já está no catálogo",       # Tentativa de adicionar livro duplicado
    "nenhum log",                # Nenhuma sessão de leitura registrada (sem log anterior)
    "não encontrado",            # book_id inexistente (update_book_metadata_by_id)
    "erro ao atualizar",         # Falha no BigQuery (update_book_metadata_by_id)
    "nenhum campo para atualizar", # Payload vazio (update_book_metadata_by_id)
    "não pode ser apagado",      # Campo obrigatório em `clear` (update_book_metadata_by_id)
    "não pode ser negativa",     # Posição de leitura negativa (log_reading, unidades genéricas)
    "total inválido",            # Total zerado/negativo (update_book_pages)
    "formato inválido",          # Formato fora de fisico/ebook/audiobook/quadrinho
    "unidade inválida",          # Unidade fora de pages/chapters/volumes
    "inicial inválido",          # Capítulo/volume inicial fora do intervalo (inteiro >= 1)
    "já tem sessões",            # Troca de unidade bloqueada: o livro já tem sessões registradas
]


def _dict_check(result: dict) -> dict:
    """Converter o {"status": "error"} das funções que devolvem dict em HTTP 400.

    Args:
        result: Resposta de uma função da Frieren no formato {"status": ..., ...}.

    Returns:
        O próprio resultado, quando não é erro.

    Raises:
        HTTPException: 400 com a mensagem da função (sem as tags HTML do chat); 409 se o livro mudou depois (Desfazer).
    """
    if result.get("status") == "error":
        detail = re.sub("<[^>]+>", "", result.get("message") or "")
        raise HTTPException(status_code=409 if result.get("conflict") else 400, detail=detail)
    return result


def _books_check(msg: str) -> dict:
    """Verificar se a tool da Frieren retornou erro e lançar HTTP 400 se sim.

    As tools da Frieren retornam strings HTML para confirmação E para erros.
    Esta função centraliza a detecção de erros verificando padrões de texto
    conhecidos que indicam falha (lista _FRIEREN_ERRORS).

    Em caso de erro, limpa as tags HTML antes de retornar ao cliente,
    pois a mensagem de detalhe do HTTP 400 será exibida como texto puro.

    Args:
        msg: String HTML retornada pela tool da Frieren.

    Returns:
        Dicionário {"status": "ok", "message": msg} se não houver erro.

    Raises:
        HTTPException: 400 se a mensagem indicar um erro da tool.

    Example:
        >>> _books_check("<b>Duna</b> adicionado com sucesso.")
        {"status": "ok", "message": "<b>Duna</b> adicionado com sucesso."}
    """
    # Verifica se algum dos padrões de erro está presente na mensagem (case-insensitive)
    if any(p in msg.lower() for p in _FRIEREN_ERRORS):
        # Remove tags HTML (ex: <b>, </b>, <code>) para exibir mensagem de erro limpa
        # re.sub('<[^>]+>', '', msg) captura qualquer coisa entre < e > e substitui por vazio
        clean = re.sub('<[^>]+>', '', msg)
        raise HTTPException(status_code=400, detail=clean)

    # Sem erro detectado — retorna a mensagem encapsulada em dict de sucesso
    return {"status": "ok", "message": msg}


def _serialize_book(row: dict) -> dict:
    """Converter tipos não-JSON-serializáveis de uma linha do BigQuery para string.

    O BigQuery retorna campos DATE como objetos `datetime.date` e campos TIMESTAMP
    como `datetime.datetime`. O FastAPI não consegue serializar esses tipos para JSON
    automaticamente — precisamos converter para string ISO 8601 (ex.: "2026-06-01").

    O método `isoformat()` existe em `date`, `datetime` e `time` do Python,
    o que permite usar `hasattr` como verificação genérica.

    Args:
        row: Dicionário com os dados de uma linha do BigQuery.

    Returns:
        Novo dicionário com todos os valores serializáveis como JSON.

    Example:
        >>> from datetime import date
        >>> _serialize_book({"id": "abc", "date_started": date(2026, 1, 1)})
        {"id": "abc", "date_started": "2026-01-01"}
    """
    out = {}
    for k, v in row.items():
        if hasattr(v, 'isoformat'):
            out[k] = v.isoformat()  # Converte para string (ex.: "2026-06-01")
        elif isinstance(v, list):
            out[k] = [x.isoformat() if hasattr(x, 'isoformat') else x for x in v]
        else:
            out[k] = v  # Tipos nativos (str, int, float, bool, None) passam sem conversão
    return out


# ─── Criação do router ────────────────────────────────────────────────────────

# O prefixo "/api/books" é adicionado em main.py quando este router é incluído
router = APIRouter()


# ═════════════════════════════════════════════════════════════════════════════
# MODELOS PYDANTIC — Validação dos corpos das requisições POST/PATCH
# ═════════════════════════════════════════════════════════════════════════════

class AddBookBody(BaseModel):
    """Corpo da requisição para adicionar um livro ao catálogo."""
    title: str                              # Título do livro (obrigatório)
    status: str = "quero_ler"               # Status inicial (padrão: lista de desejos)
    google_books_id: Optional[str] = None  # ID da Google Books para buscar metadados precisos
    author: Optional[str] = None           # Autor (opcional — Frieren tenta buscar via API)
    total_pages: Optional[int] = None      # Total de páginas da edição física do usuário
    # Demais metadados do resultado já selecionado na busca (GoogleBookResult do frontend).
    # Enviados junto com google_books_id, evitam que add_book precise rebuscar na API —
    # e portanto evitam que uma falha nesse round-trip troque a edição adicionada.
    isbn: Optional[str] = None
    cover_url: Optional[str] = None
    description: Optional[str] = None
    genre: Optional[str] = None
    language: Optional[str] = None
    published_year: Optional[int] = None
    # Formato (fisico | ebook | audiobook | quadrinho) e unidade do progresso (pages | chapters | volumes).
    # Sem unidade, vale a sugerida pelo formato. Com unidade ≠ pages, total_pages é o total NESSA unidade.
    format: Optional[str] = None
    progress_unit: Optional[str] = None
    first_unit: Optional[int] = None      # capítulo/volume inicial (mangá de numeração contínua); padrão 1


class LogReadingBody(BaseModel):
    """Corpo da requisição para registrar uma sessão de leitura."""
    current_page: int                      # Página atual do leitor após a sessão (obrigatório)
    session_notes: Optional[str] = None   # Anotações opcionais sobre a sessão
    log_date: Optional[str] = None        # Data da sessão em YYYY-MM-DD (padrão: hoje)
    reread: Optional[bool] = None         # Força/impede início automático de releitura (opcional)


class FinishBookBody(BaseModel):
    """Corpo da requisição para marcar um livro como concluído."""
    rating: Optional[float] = None        # Avaliação pessoal de 1.0 a 5.0 (opcional)
    notes: Optional[str] = None           # Anotações finais ou resenha (opcional)
    date_finished: Optional[str] = None   # Data de conclusão YYYY-MM-DD (padrão: hoje)
    date_started: Optional[str] = None    # Data de início YYYY-MM-DD (opcional — sobrescreve)


class UpdateStatusBody(BaseModel):
    """Corpo da requisição para atualizar o status de um livro."""
    status: str  # Novo status: "lendo" | "lido" | "quero_ler" | "pausado" | "abandonado"


class UpdatePagesBody(BaseModel):
    """Corpo da requisição para corrigir o total de páginas de um livro."""
    total_pages: int  # Número correto de páginas da edição física do usuário


class UpdateBookMetadataBody(BaseModel):
    """Corpo da requisição para atualizar metadados de um livro diretamente por ID.

    Todos os campos são opcionais — apenas os campos enviados serão atualizados.
    Útil para corrigir dados enriquecidos pela Google Books API ou preencher
    campos que ficaram vazios no cadastro inicial.
    """
    title: Optional[str] = None           # Título do livro
    author: Optional[str] = None          # Autor do livro
    cover_url: Optional[str] = None       # URL da imagem de capa
    total_pages: Optional[int] = None     # Total de páginas da edição
    genre: Optional[str] = None           # Gênero literário
    published_year: Optional[int] = None  # Ano de publicação
    isbn: Optional[str] = None            # ISBN-10 ou ISBN-13
    language: Optional[str] = None        # Idioma (ex.: "pt-BR", "en")
    description: Optional[str] = None     # Sinopse ou descrição do livro
    notes: Optional[str] = None           # Anotações pessoais / resenha do leitor
    store_url: Optional[str] = None       # URL do anúncio na loja (Amazon, Estante Virtual, etc.)
    price: Optional[float] = None         # Preço visto na loja (wishlist)
    rating: Optional[float] = None        # Avaliação pessoal de 0.5 a 5.0 (passos de 0.5)
    date_started: Optional[str] = None    # Data de início da leitura (YYYY-MM-DD)
    date_finished: Optional[str] = None   # Data de conclusão da leitura (YYYY-MM-DD)
    format: Optional[str] = None          # fisico | ebook | audiobook | quadrinho
    progress_unit: Optional[str] = None   # pages | chapters | volumes — com sessões, exige allow_unit_change
    allow_unit_change: Optional[bool] = None  # confirma trocar a unidade de um livro que já tem sessões
    first_unit: Optional[int] = None      # capítulo/volume inicial (inteiro >= 1); ignorado em livros em páginas
    # Campos a apagar (gravar NULL) — ex.: ["rating"] tira a nota, ["store_url"] tira o link.
    # Necessário porque um campo omitido (None) significa "não mexer", não "apagar".
    clear: Optional[list[str]] = None


class LikeBody(BaseModel):
    """Corpo para marcar/desmarcar o coração de um livro."""
    liked: bool


class FavoritesBody(BaseModel):
    """Corpo para substituir a vitrine de favoritos (até 4 IDs, na ordem desejada)."""
    ids: list[str]


class RestoreLogBody(BaseModel):
    """Sessão de leitura apagada que o "Desfazer" do webapp devolve, com os mesmos valores."""
    id: str
    date: str                              # YYYY-MM-DD
    page_start: Optional[int] = None
    page_end: Optional[int] = None
    pages_read: Optional[int] = None
    session_notes: Optional[str] = None
    cycle: int = 1
    is_reread: bool = False


class EditedLog(BaseModel):
    """Sessão corrigida por uma gravação: como era e como ficou."""
    before: dict[str, Any]
    after: dict[str, Any]


class UndoStep(BaseModel):
    """O que uma gravação mudou, devolvido por ela mesma em `undo` (`agents/frieren/undo.py`)."""
    before: dict[str, Any]
    after: dict[str, Any]
    created: list[str] = []          # sessões criadas pela gravação
    edited: list[EditedLog] = []     # sessões corrigidas por ela (ausente em pedidos antigos da fila sem internet)
    last_log: Optional[str] = None   # sessão mais nova do livro logo depois dela


class UndoBody(BaseModel):
    """Corpo do "Desfazer": os `undo` das gravações, na ordem em que aconteceram."""
    steps: list[UndoStep]


class CreateBulletBody(BaseModel):
    """Corpo da requisição para criar uma marcação colorida em um livro."""
    content: str                          # Texto da marcação (obrigatório, não-vazio)
    color: str                            # rosa | amarelo | verde | azul | laranja
    page_number: Optional[int] = None     # Página de referência (opcional)
    position: Optional[int] = None        # Lugar na lista (só o Desfazer da exclusão manda; sem ele, vai para o fim)


class UpdateBulletBody(BaseModel):
    """Corpo da requisição para editar uma marcação existente (campos opcionais)."""
    content: Optional[str] = None         # Novo texto da marcação
    color: Optional[str] = None           # Nova cor (deve ser válida)
    page_number: Optional[int] = None     # Novo número de página (null tira a página; omitir não mexe)


class UpdateLogBody(BaseModel):
    """Corpo da requisição para editar uma sessão de leitura existente.

    Todos os campos são opcionais — apenas os enviados serão atualizados.
    Se current_page for informado, o servidor recalcula pages_read automaticamente.

    Attributes:
        current_page: Página alcançada ao fim da sessão (page_end no banco).
                      O servidor recalcula pages_read = page_end - page_start.
        session_notes: Anotação da sessão (substitui o valor existente).
        log_date: Data da sessão no formato YYYY-MM-DD.
    """
    # Página alcançada — se informada, pages_read é recalculado no servidor
    current_page: Optional[int] = None
    # Texto livre da sessão — substitui o valor existente (None = não altera)
    session_notes: Optional[str] = None
    # Data da sessão no formato ISO (ex.: "2026-06-10") — None = não altera
    log_date: Optional[str] = None


class CreateShelfBody(BaseModel):
    """Dados para criar uma nova estante."""
    name: str                                              # Nome da estante (obrigatório)
    description: str = ""                                  # Descrição opcional
    accent: str = "oklch(0.58 0.085 195)"                 # Cor oklch da estante


class UpdateShelfBody(BaseModel):
    """Dados para atualizar uma estante (todos os campos opcionais)."""
    name: Optional[str] = None           # Novo nome da estante
    description: Optional[str] = None   # Nova descrição
    accent: Optional[str] = None        # Nova cor oklch


# ═════════════════════════════════════════════════════════════════════════════
# ENDPOINTS COM PATH FIXO — devem vir ANTES dos endpoints com {book_id}
#
# IMPORTANTE: No FastAPI, a ordem de registro das rotas importa.
# Rotas fixas (ex: /stats, /search-google) devem ser declaradas ANTES
# de rotas com parâmetros de path (ex: /{book_id}), caso contrário o FastAPI
# interpretaria "stats" e "search-google" como valores de book_id.
# ═════════════════════════════════════════════════════════════════════════════

@router.get("")
def list_books(
    user: dict = Depends(require_user),
) -> dict:
    """Listar todos os livros do catálogo com progresso de leitura.

    Executa uma query no PostgreSQL que une a tabela de livros com os logs
    de leitura para calcular a página atual de cada livro (MAX(page_end)).

    A ordenação prioriza livros em leitura ativa, depois lista de desejos,
    pausados, lidos e abandonados — correspondendo à prioridade de exibição.

    Args:
        user: Dados do usuário autenticado (injetado automaticamente pelo Depends).

    Returns:
        Dicionário com "status": "ok" e lista de livros com todos os campos.

    Raises:
        HTTPException: 401 se o usuário não estiver autenticado.
    """
    sql = """
        SELECT
            b.id,
            b.title,
            b.author,
            b.total_pages,
            b.format,
            b.progress_unit,
            b.first_unit,
            b.mal_manga_id,
            b.status,
            b.cover_url,
            b.date_started,
            b.date_finished,
            b.rating,
            b.genre,
            b.isbn,
            b.published_year,
            b.updated_at,
            b.created_at,
            -- spec 073: campos que as telas de Resenhas, Wishlist e filtros precisam na lista
            -- (antes só vinham no detalhe, e essas telas liam sempre vazio)
            b.language,
            b.notes,
            b.store_url,
            b.price,
            b.liked,
            b.date_abandoned,
            b.is_rereading,
            b.reread_count,
            b.current_cycle,
            b.reread_dates,
            CASE
                WHEN b.is_rereading THEN COALESCE(MAX(rl.page_end) FILTER (WHERE rl.cycle = b.current_cycle), 0)
                WHEN b.status = 'lido' AND b.total_pages IS NOT NULL THEN b.total_pages
                ELSE COALESCE(MAX(rl.page_end) FILTER (WHERE rl.cycle = b.current_cycle), MAX(rl.page_end))
            END AS current_page,
            MAX(rl.date) AS last_read
        FROM books b
        LEFT JOIN reading_logs rl ON rl.book_id = b.id
        WHERE b.deleted = FALSE
        -- b.id é a chave primária: o PostgreSQL deixa selecionar as outras colunas de b
        -- agrupando só por ela
        GROUP BY b.id
        ORDER BY
            CASE
                WHEN b.is_rereading THEN 0
                WHEN b.status = 'lendo'      THEN 0
                WHEN b.status = 'estante'    THEN 1
                WHEN b.status = 'quero_ler'  THEN 2
                WHEN b.status = 'wishlist'   THEN 3
                WHEN b.status = 'pausado'    THEN 4
                WHEN b.status = 'lido'       THEN 5
                WHEN b.status = 'abandonado' THEN 6
                ELSE 7
            END,
            b.updated_at DESC
    """

    rows = run_select(sql)

    # Converte tipos não-serializáveis (date, datetime) para string em cada linha
    books = [_serialize_book(dict(row)) for row in rows]

    # Busca estantes em lote para todos os livros (evita N+1 queries)
    # ANY(%s::uuid[]) aceita uma lista Python como array PostgreSQL
    all_ids = [b["id"] for b in books]
    if all_ids:
        shelf_rows = run_select(
            "SELECT book_id, shelf_id::text FROM book_shelves WHERE book_id = ANY(%s::text[])",
            [all_ids]
        )
        # Agrupa shelf_ids por book_id em um dicionário para lookup O(1)
        shelf_map: dict = {}
        for r in shelf_rows:
            shelf_map.setdefault(r["book_id"], []).append(r["shelf_id"])
        # Adiciona a lista de estantes a cada livro serializado
        for b in books:
            b["shelves"] = shelf_map.get(b["id"], [])
    else:
        # Sem livros no catálogo — garante campo shelves presente para o frontend
        for b in books:
            b["shelves"] = []

    return {"status": "ok", "books": books}


class SyncMalBody(BaseModel):
    """Corpo do POST /sync-mal."""
    full: bool = False   # True reprocessa a lista inteira do MyAnimeList (primeira importação ou correção)


@router.post("/sync-mal")
def sync_mal_endpoint(body: SyncMalBody, user: dict = Depends(require_user)) -> dict:
    """Sincronizar os mangás com a lista do MyAnimeList (pull; o push sai sozinho das tools).

    Traz mangás novos como livros (Mangá/HQ em capítulos) e converge progresso, status e nota dos que
    já existem. Idempotente: sem mudanças no MyAnimeList, nada é gravado.

    Args:
        body: ``{"full": false}`` para o delta (padrão) ou ``{"full": true}`` para reprocessar tudo.
        user: Dados do usuário autenticado.

    Returns:
        Resumo do sync: ok, full, timestamp, mal_entries_fetched, created, updated, skipped, errors.

    Raises:
        HTTPException: 502 se o MyAnimeList não responder (nada foi gravado, o delta não avança).
    """
    # Import lazy: o módulo do MAL (OAuth da Marin) só carrega quando alguém aciona o sync.
    from agents.frieren.mal_sync import sync_manga_mal

    resultado = sync_manga_mal(full=body.full)
    if not resultado["ok"]:
        raise HTTPException(status_code=502, detail="O MyAnimeList não respondeu agora. Tente de novo em instantes.")
    return resultado


@router.get("/home")
def books_home(user: dict = Depends(require_user)) -> dict:
    """Obter os blocos da tela Início (favoritos, lendo agora, ritmo, sequência, histograma).

    Args:
        user: Dados do usuário autenticado.

    Returns:
        Dicionário com "status": "ok" e todos os blocos (ver `get_books_home`).
    """
    return _dict_check(get_books_home())


@router.get("/stats")
def stats_payload(
    year: int = Query(default=0, description="Ano (0 = ano corrente)"),
    month: Optional[int] = Query(default=None, description="Mês 1-12; vazio = ano inteiro"),
    user: dict = Depends(require_user),
) -> dict:
    """Obter as estatísticas de leitura no contrato `StatsPayload` do Design System (spec 073).

    Substituiu o `/stats` antigo (formato solto, que só o shell legado usava); o agente do Telegram
    continua com a tool `get_reading_stats`.

    Args:
        year: Ano de referência (0 = ano corrente em America/Sao_Paulo).
        month: Mês para fechar o foco; None = o ano inteiro.
        user: Dados do usuário autenticado.

    Returns:
        {"status": "ok", **StatsPayload}.
    """
    return _dict_check(get_stats_payload(year, month))


@router.get("/favorites")
def list_favorites(user: dict = Depends(require_user)) -> dict:
    """Listar a vitrine de favoritos (até 4 livros, na ordem escolhida)."""
    return _dict_check(get_book_favorites())


@router.put("/favorites")
def replace_favorites(body: FavoritesBody, user: dict = Depends(require_user)) -> dict:
    """Substituir a vitrine de favoritos inteira.

    Args:
        body: IDs dos livros na ordem desejada (máximo 4; lista vazia esvazia a vitrine).
        user: Dados do usuário autenticado.

    Returns:
        A vitrine nova.
    """
    return _dict_check(set_book_favorites(body.ids))


@router.get("/by-isbn/{isbn}")
def book_by_isbn(isbn: str, user: dict = Depends(require_user)) -> dict:
    """Achar um livro pelo código de barras: primeiro na biblioteca, depois no Google Books (spec 099).

    Args:
        isbn: Os 10 ou 13 dígitos do código, com ou sem hífens.
        user: Dados do usuário autenticado.

    Returns:
        `{"status": "ok", "owned": {id, title, status} | None, "found": metadados | None}`.
    """
    found = find_by_isbn(isbn)
    if found.get("status") == "error":
        raise HTTPException(status_code=400, detail=found["message"])
    return found


@router.get("/search-google")
def search_google_books(
    # Parâmetro de busca obrigatório — Query(...) torna obrigatório e retorna 422 se ausente
    q: str = Query(..., description="Termo de busca: título, autor ou ISBN"),
    user: dict = Depends(require_user),
) -> dict:
    """Buscar livros na Google Books API por título, autor ou ISBN.

    Usa o helper privado _fetch_google_books da Frieren para buscar até 8 resultados.
    A resposta inclui metadados como título, autor, páginas, ISBN, capa e ID Google Books.

    O ID Google Books retornado pode ser usado no endpoint POST /api/books para
    adicionar o livro com metadados precisos (evita pegar a edição errada).

    Args:
        q: Termo de busca (obrigatório).
        user: Dados do usuário autenticado.

    Returns:
        Dicionário com "status": "ok" e lista de resultados da Google Books.

    Raises:
        HTTPException: 422 se o parâmetro q não for informado.
        HTTPException: 401 se o usuário não estiver autenticado.
    """
    # Busca até 8 resultados — mais que os 5 padrão do agente para o webapp ter mais opções
    results = _fetch_google_books(q, max_results=8)

    return {"status": "ok", "results": results}


# ── Heatmap de páginas por dia ─────────────────────────────────────────────
@router.get("/heatmap")
def get_heatmap(year: Optional[int] = None, user: dict = Depends(require_user)) -> dict:
    """Retornar total de páginas lidas por dia para o heatmap de leitura.

    Args:
        year: Ano para filtrar (opcional — sem filtro retorna todos os anos).
        user: Dados do usuário autenticado.

    Returns:
        Dicionário com "status": "ok" e lista de {date, pages}.
    """
    # get_heatmap_data retorna dict com status, não string HTML — usa _check_result interno
    result = get_heatmap_data(year)
    if result.get("status") == "error":
        raise HTTPException(status_code=400, detail=result.get("message"))
    return result


# ── Feed de atividade global ────────────────────────────────────────────────
@router.get("/activity")
def get_activity(limit: int = 50, user: dict = Depends(require_user)) -> dict:
    """Retornar feed de atividade de leitura (todos os livros, mais recentes primeiro).

    Args:
        limit: Número máximo de entradas a retornar (padrão 50).
        user: Dados do usuário autenticado.

    Returns:
        Dicionário com "status": "ok" e lista de ActivityEntry.
    """
    result = get_activity_feed(limit)
    if result.get("status") == "error":
        raise HTTPException(status_code=400, detail=result.get("message"))
    return result


# ── CRUD de Estantes ────────────────────────────────────────────────────────
@router.get("/shelves")
def list_shelves(user: dict = Depends(require_user)) -> dict:
    """Listar todas as estantes com contagem de livros.

    Returns:
        Dicionário com "status": "ok" e lista de estantes.
    """
    result = get_shelves()
    if result.get("status") == "error":
        raise HTTPException(status_code=400, detail=result.get("message"))
    return result


@router.post("/shelves", status_code=201)
def create_new_shelf(body: CreateShelfBody, user: dict = Depends(require_user)) -> dict:
    """Criar uma nova estante.

    Args:
        body: Dados da estante (name obrigatório; description e accent opcionais).
        user: Dados do usuário autenticado.

    Returns:
        Dicionário com "status": "ok" e id da estante criada.
    """
    result = create_shelf(body.name, body.description, body.accent)
    if result.get("status") == "error":
        raise HTTPException(status_code=400, detail=result.get("message"))
    return result


@router.patch("/shelves/{shelf_id}")
def update_existing_shelf(shelf_id: str, body: UpdateShelfBody, user: dict = Depends(require_user)) -> dict:
    """Atualizar nome, descrição ou cor de uma estante.

    Args:
        shelf_id: UUID da estante.
        body: Campos a atualizar (todos opcionais).
        user: Dados do usuário autenticado.

    Returns:
        Dicionário com "status": "ok" e mensagem de confirmação.
    """
    result = update_shelf(shelf_id, body.name, body.description, body.accent)
    if result.get("status") == "error":
        raise HTTPException(status_code=400, detail=result.get("message"))
    return result


@router.delete("/shelves/{shelf_id}")
def delete_existing_shelf(shelf_id: str, user: dict = Depends(require_user)) -> dict:
    """Remover uma estante e seus vínculos com livros.

    Args:
        shelf_id: UUID da estante.
        user: Dados do usuário autenticado.

    Returns:
        Dicionário com "status": "ok" e mensagem de confirmação.
    """
    result = delete_shelf(shelf_id)
    if result.get("status") == "error":
        raise HTTPException(status_code=400, detail=result.get("message"))
    return result


@router.post("/shelves/{shelf_id}/books/{book_id}", status_code=201)
def add_book_to_existing_shelf(shelf_id: str, book_id: str, user: dict = Depends(require_user)) -> dict:
    """Adicionar um livro a uma estante (idempotente).

    Args:
        shelf_id: UUID da estante.
        book_id: UUID do livro.
        user: Dados do usuário autenticado.

    Returns:
        Dicionário com "status": "ok" e mensagem de confirmação.
    """
    result = add_book_to_shelf(book_id, shelf_id)
    if result.get("status") == "error":
        raise HTTPException(status_code=400, detail=result.get("message"))
    return result


@router.delete("/shelves/{shelf_id}/books/{book_id}")
def remove_book_from_existing_shelf(shelf_id: str, book_id: str, user: dict = Depends(require_user)) -> dict:
    """Remover um livro de uma estante.

    Args:
        shelf_id: UUID da estante.
        book_id: UUID do livro.
        user: Dados do usuário autenticado.

    Returns:
        Dicionário com "status": "ok" e mensagem de confirmação.
    """
    result = remove_book_from_shelf(book_id, shelf_id)
    if result.get("status") == "error":
        raise HTTPException(status_code=400, detail=result.get("message"))
    return result


# ═════════════════════════════════════════════════════════════════════════════
# ENDPOINTS COM PARÂMETRO DE PATH — devem vir DEPOIS dos paths fixos
# (ver nota sobre ordem de rotas no início da seção de paths fixos)
# ═════════════════════════════════════════════════════════════════════════════

@router.get("/{book_id}")
def get_book(
    book_id: str,                        # ID do livro, vem na URL (ex.: /books/abc-123)
    user: dict = Depends(require_user),
) -> dict:
    """Obter detalhes completos de um livro pelo ID, incluindo página atual.

    Busca os dados do livro via get_book_by_id e complementa com a página atual
    do leitor (último page_end registrado nos logs de leitura).

    Args:
        book_id: ID único do livro (UUID).
        user: Dados do usuário autenticado.

    Returns:
        Dicionário com "status": "ok" e os dados completos do livro.

    Raises:
        HTTPException: 404 se o livro não for encontrado.
        HTTPException: 401 se o usuário não estiver autenticado.
    """
    # Busca o livro pelo ID exato (sem fuzzy match)
    book = get_book_by_id(book_id)

    # Retorna 404 se o livro não existir ou tiver sido deletado
    if book is None:
        raise HTTPException(status_code=404, detail="Livro não encontrado.")

    # Busca a posição atual: na releitura, apenas os logs da rodada ativa
    cycle = int(book.get("current_cycle") or 1)
    if book.get("is_rereading"):
        last_logs = run_select(
            "SELECT page_end FROM reading_logs WHERE book_id = %(book_id)s AND cycle = %(c)s ORDER BY date DESC, created_at DESC LIMIT 1",
            {"book_id": book_id, "c": cycle},
        )
        raw_page = last_logs[0]["page_end"] if last_logs else None
        current_page = int(raw_page) if raw_page is not None else 0
    elif book.get("status") == "lido" and book.get("total_pages"):
        current_page = int(book["total_pages"])
    else:
        last_logs = run_select(
            "SELECT page_end FROM reading_logs WHERE book_id = %(book_id)s AND cycle = %(c)s ORDER BY date DESC, created_at DESC LIMIT 1",
            {"book_id": book_id, "c": cycle},
        )
        raw_page = last_logs[0]["page_end"] if last_logs else None
        current_page = int(raw_page) if raw_page is not None else 0

    # Serializa o livro (converte date/datetime para string) e adiciona current_page
    serialized = _serialize_book(dict(book))
    serialized["current_page"] = current_page

    # Busca as estantes deste livro para incluir na resposta
    shelf_rows = run_select(
        "SELECT shelf_id::text FROM book_shelves WHERE book_id = %s",
        [book_id]
    )
    serialized["shelves"] = [r["shelf_id"] for r in shelf_rows]

    # Nota do Caderno da Kurisu ligada ao livro (spec 080, fatia 3): None se ainda não existe ou se o Caderno não responde.
    try:
        from agents.kurisu.notes.entities import get_item_note
        linked = get_item_note("frieren", "book", book_id).get("note")
        serialized["note_id"] = linked["id"] if linked else None
    except Exception:
        serialized["note_id"] = None

    return {"status": "ok", "book": serialized}


@router.get("/{book_id}/history")
def book_history(
    book_id: str,                        # ID do livro, vem na URL
    user: dict = Depends(require_user),
) -> dict:
    """Obter o histórico cronológico de sessões de leitura de um livro.

    Retorna todas as sessões registradas em ordem cronológica crescente
    (da mais antiga à mais recente), com data, páginas e anotações de cada sessão.

    Args:
        book_id: ID único do livro.
        user: Dados do usuário autenticado.

    Returns:
        Dicionário com "status": "ok" e lista de sessões de leitura.

    Raises:
        HTTPException: 401 se o usuário não estiver autenticado.
    """
    logs = run_select(
        "SELECT id, date, page_start, page_end, pages_read, session_notes, cycle, is_reread FROM reading_logs WHERE book_id = %(book_id)s ORDER BY date ASC, created_at ASC",
        {"book_id": book_id},
    )

    # Serializa cada log (converte date para string) antes de retornar
    serialized_logs = [_serialize_book(dict(log)) for log in logs]

    return {"status": "ok", "logs": serialized_logs}


# ═════════════════════════════════════════════════════════════════════════════
# ENDPOINTS DE ESCRITA — POST/PATCH (mutações no catálogo)
# ═════════════════════════════════════════════════════════════════════════════

@router.post("", status_code=201)
def add_book_endpoint(
    body: AddBookBody,
    user: dict = Depends(require_user),
) -> dict:
    """Adicionar um novo livro ao catálogo.

    Enriquece automaticamente os metadados via Google Books API se google_books_id
    ou apenas o título forem informados. Se o livro já existir no catálogo
    (mesmo título, fuzzy match), retorna HTTP 400.

    Args:
        body: Dados do livro (title é obrigatório; demais são opcionais).
        user: Dados do usuário autenticado.

    Returns:
        Dicionário com "status": "ok", o "id" do livro novo (o app usa para desfazer) e mensagem HTML de confirmação.

    Raises:
        HTTPException: 400 se o livro já existir ou o status for inválido.
        HTTPException: 401 se o usuário não estiver autenticado.
    """
    # Chama a tool da Frieren passando todos os campos do body
    return _dict_check(add_book_entry(
        title=body.title,
        status=body.status,
        google_books_id=body.google_books_id,
        author=body.author,
        total_pages=body.total_pages,
        isbn=body.isbn,
        cover_url=body.cover_url,
        description=body.description,
        genre=body.genre,
        language=body.language,
        published_year=body.published_year,
        format=body.format,
        progress_unit=body.progress_unit,
        first_unit=body.first_unit,
    ))


@router.post("/{book_id}/log", status_code=201)
def log_reading_endpoint(
    book_id: str,                        # ID do livro, vem na URL
    body: LogReadingBody,
    user: dict = Depends(require_user),
) -> dict:
    """Registrar uma sessão de progresso de leitura para um livro.

    Calcula automaticamente o número de páginas lidas na sessão
    (delta = página_atual - última_página_registrada).

    Grava no livro do ID. Pelo título, "Duna" cairia em "Duna: Messias" se ele estivesse sendo lido.

    Args:
        book_id: ID único do livro.
        body: Página atual, anotações opcionais e data da sessão.
        user: Dados do usuário autenticado.

    Returns:
        Dicionário com "status": "ok", mensagem HTML com o progresso, `log_id` (a sessão gravada) e `undo`
        (para `POST /{book_id}/undo`).

    Raises:
        HTTPException: 404 se o livro não for encontrado pelo ID.
        HTTPException: 400 se a página for inválida (negativa, abaixo da anterior, acima do total).
        HTTPException: 401 se o usuário não estiver autenticado.
    """
    # Confere se o livro existe (404 em vez de 400 quando o ID não existe)
    if get_book_by_id(book_id) is None:
        raise HTTPException(status_code=404, detail="Livro não encontrado.")

    return with_undo(book_id, lambda: _dict_check(log_reading_by_id(
        book_id,
        current_page=body.current_page,
        session_notes=body.session_notes,
        log_date=body.log_date,
        reread=body.reread,
    )))


@router.post("/{book_id}/finish", status_code=200)
def finish_book_endpoint(
    book_id: str,                        # ID do livro, vem na URL
    body: FinishBookBody,
    user: dict = Depends(require_user),
) -> dict:
    """Marcar um livro como concluído com avaliação e notas opcionais.

    Atualiza o status para 'lido', registra a data de conclusão (padrão: hoje)
    e opcionalmente salva avaliação (1.0-5.0) e anotações finais.
    Aceita datas retroativas — útil quando o usuário terminou antes de registrar.

    Args:
        book_id: ID único do livro.
        body: Dados de conclusão (todos opcionais — data de hoje é usada se ausente).
        user: Dados do usuário autenticado.

    Returns:
        Dicionário com "status": "ok" e mensagem HTML de confirmação.

    Raises:
        HTTPException: 404 se o livro não for encontrado.
        HTTPException: 400 se o rating for fora do intervalo 1.0-5.0.
        HTTPException: 401 se o usuário não estiver autenticado.
    """
    # Confere se o livro existe (404 em vez de 400 quando o ID não existe)
    book = get_book_by_id(book_id)
    if book is None:
        raise HTTPException(status_code=404, detail="Livro não encontrado.")

    # Conclui pelo ID: pelo título, edições diferentes do mesmo livro se confundiriam
    return with_undo(book_id, lambda: _books_check(finish_book_by_id(
        book_id,
        rating=body.rating,
        notes=body.notes,
        date_finished=body.date_finished,
        date_started=body.date_started,
    )))


@router.patch("/{book_id}/status")
def update_status_endpoint(
    book_id: str,                        # ID do livro, vem na URL
    body: UpdateStatusBody,
    user: dict = Depends(require_user),
) -> dict:
    """Atualizar o status de um livro (lendo, pausado, quero_ler, etc.).

    Se o novo status for 'lendo' e o livro nunca teve data de início registrada,
    a tool registra automaticamente a data de hoje como date_started.

    Args:
        book_id: ID único do livro.
        body: Novo status (deve ser um dos 5 valores válidos).
        user: Dados do usuário autenticado.

    Returns:
        Dicionário com "status": "ok" e mensagem HTML de confirmação.

    Raises:
        HTTPException: 404 se o livro não for encontrado.
        HTTPException: 400 se o status informado for inválido.
        HTTPException: 401 se o usuário não estiver autenticado.
    """
    # Confere se o livro existe (404 em vez de 400 quando o ID não existe)
    book = get_book_by_id(book_id)
    if book is None:
        raise HTTPException(status_code=404, detail="Livro não encontrado.")

    # Troca pelo ID (pelo título, edições diferentes do mesmo livro se confundiriam).
    # A tool também ajusta as datas conforme o status; por isso o Desfazer usa a foto de antes, não o status anterior.
    return with_undo(book_id, lambda: _books_check(update_book_status_by_id(book_id, body.status)))


@router.post("/{book_id}/undo")
def undo_endpoint(book_id: str, body: UndoBody, user: dict = Depends(require_user)) -> dict:
    """Desfazer uma gravação no livro (leitura, situação, releitura, edição), com o `undo` que ela devolveu.

    O livro volta exatamente ao que era: situação, datas, nota, releitura, dados editados e sessões criadas ou corrigidas.

    Args:
        book_id: ID do livro.
        body: Os `undo` das gravações, na ordem em que aconteceram (desfeitos todos juntos ou nenhum).
        user: Dados do usuário autenticado.

    Returns:
        {"status": "ok"}.

    Raises:
        HTTPException: 409 se o livro mudou depois (nada é desfeito); 400 se o livro não existe mais.
    """
    return _dict_check(undo_changes(book_id, [s.model_dump() for s in body.steps]))


@router.patch("/{book_id}/like")
def like_endpoint(book_id: str, body: LikeBody, user: dict = Depends(require_user)) -> dict:
    """Marcar ou desmarcar o coração ("Curti") de um livro.

    Args:
        book_id: ID único do livro.
        body: {"liked": true|false}.
        user: Dados do usuário autenticado.

    Returns:
        {"status": "ok", "liked": bool}.
    """
    return _dict_check(set_book_like(book_id, body.liked))


@router.post("/{book_id}/restore")
def restore_book_endpoint(book_id: str, user: dict = Depends(require_user)) -> dict:
    """Desfazer a exclusão de um livro (volta do soft delete).

    Args:
        book_id: ID do livro excluído.
        user: Dados do usuário autenticado.

    Returns:
        {"status": "ok"}.
    """
    return _dict_check(restore_book(book_id))


@router.post("/{book_id}/reread")
def start_reread_endpoint(book_id: str, user: dict = Depends(require_user)) -> dict:
    """Iniciar uma nova rodada de releitura para um livro já concluído."""
    return with_undo(book_id, lambda: _dict_check(start_reread_by_id(book_id)))


@router.delete("/{book_id}/reread")
def cancel_reread_endpoint(book_id: str, user: dict = Depends(require_user)) -> dict:
    """Cancelar uma releitura em andamento sem apagar sessões do diário."""
    return with_undo(book_id, lambda: _dict_check(cancel_reread_by_id(book_id)))


@router.post("/{book_id}/logs/restore", status_code=201)
def restore_log_endpoint(book_id: str, body: RestoreLogBody, user: dict = Depends(require_user)) -> dict:
    """Desfazer a exclusão de uma sessão de leitura, regravando-a com os mesmos valores.

    Args:
        book_id: ID do livro da sessão.
        body: A sessão como estava antes de ser apagada (inclui o ID original).
        user: Dados do usuário autenticado.

    Returns:
        {"status": "ok"}.
    """
    return _dict_check(restore_reading_log(
        book_id=book_id, log_id=body.id, log_date=body.date, page_start=body.page_start,
        page_end=body.page_end, pages_read=body.pages_read, session_notes=body.session_notes,
        cycle=body.cycle, is_reread=body.is_reread,
    ))


@router.patch("/{book_id}/metadata")
def update_metadata_endpoint(
    book_id: str,                        # ID do livro, vem na URL
    body: UpdateBookMetadataBody,
    user: dict = Depends(require_user),
) -> dict:
    """Atualizar metadados de um livro diretamente pelo ID.

    Permite corrigir ou preencher campos como título, autor, capa, gênero, ISBN,
    idioma e descrição sem precisar recriar o livro. Apenas os campos informados
    no body são atualizados — campos omitidos permanecem inalterados.

    Útil quando a Google Books API preencheu dados incorretos ou incompletos
    no momento do cadastro e o usuário quer ajustar manualmente pela interface.

    Args:
        book_id: ID único do livro (UUID).
        body: Campos a atualizar (todos opcionais — pelo menos um deve ser informado).
        user: Dados do usuário autenticado.

    Returns:
        Dicionário com "status": "ok" em caso de sucesso.

    Raises:
        HTTPException: 400 se o livro não for encontrado ou os dados forem inválidos.
        HTTPException: 401 se o usuário não estiver autenticado.
    """
    # model_dump(exclude_none=True) gera um dict apenas com os campos enviados,
    # ignorando os que ficaram None (não foram informados no body).
    # Isso garante que a tool só atualize o que o usuário quis alterar.
    # _books_check converte erro da tool em HTTP 400.
    return with_undo(book_id, lambda: _books_check(update_book_metadata_by_id(book_id, **body.model_dump(exclude_none=True))))


@router.patch("/{book_id}/pages")
def update_pages_endpoint(
    book_id: str,                        # ID do livro, vem na URL
    body: UpdatePagesBody,
    user: dict = Depends(require_user),
) -> dict:
    """Atualizar o total de páginas de um livro no catálogo.

    Útil quando a Google Books API retornou um número incorreto de páginas
    ou quando a edição física do usuário tem contagem diferente da edição digital.
    Após atualização, a tool recalcula e exibe o percentual de progresso atualizado.

    Args:
        book_id: ID único do livro.
        body: Novo total de páginas (deve ser maior que zero).
        user: Dados do usuário autenticado.

    Returns:
        Dicionário com "status": "ok" e mensagem HTML com o progresso recalculado.

    Raises:
        HTTPException: 404 se o livro não for encontrado.
        HTTPException: 400 se total_pages for zero ou negativo.
        HTTPException: 401 se o usuário não estiver autenticado.
    """
    # Confere se o livro existe (404 em vez de 400 quando o ID não existe)
    if get_book_by_id(book_id) is None:
        raise HTTPException(status_code=404, detail="Livro não encontrado.")

    # Corrige pelo ID: pelo título, a correção poderia cair em outro livro parecido
    return _books_check(update_book_pages_by_id(book_id, body.total_pages))


@router.delete("/{book_id}", status_code=200)
def delete_book_endpoint(
    book_id: str,
    user: dict = Depends(require_user),
) -> dict:
    """Remover um livro do catálogo (soft delete — marca deleted=TRUE).

    Args:
        book_id: ID único do livro.
        user: Dados do usuário autenticado.

    Returns:
        Dicionário com "status": "ok" e mensagem de confirmação.

    Raises:
        HTTPException: 400 se o livro não for encontrado.
        HTTPException: 401 se o usuário não estiver autenticado.
    """
    msg = delete_book(book_id=book_id)
    return _books_check(msg)


@router.delete("/{book_id}/logs/{log_id}", status_code=200)
def delete_log_endpoint(
    book_id: str,
    log_id: str,
    user: dict = Depends(require_user),
) -> dict:
    """Remover uma sessão de leitura pelo ID (hard delete).

    Args:
        book_id: ID do livro pai (usado apenas para roteamento REST).
        log_id: ID da sessão de leitura a remover.
        user: Dados do usuário autenticado.

    Returns:
        Dicionário com "status": "ok" e detalhes do log removido.

    Raises:
        HTTPException: 400 se o log não for encontrado.
        HTTPException: 401 se o usuário não estiver autenticado.
    """
    msg = delete_reading_log(log_id=log_id)
    return _books_check(msg)


@router.patch("/{book_id}/logs/{log_id}", status_code=200)
def update_log_endpoint(
    book_id: str,
    log_id: str,
    body: UpdateLogBody,
    user: dict = Depends(require_user),
) -> dict:
    """Editar uma sessão de leitura existente (página, anotação e/ou data).

    Atualiza apenas os campos enviados no body. Se current_page for informado,
    recalcula automaticamente pages_read = current_page - page_start para manter
    a integridade dos dados. Executa o UPDATE diretamente via run_dml (sem passar
    pela tool da Frieren) pois agents/frieren/ não possui tool de edição de log.

    Args:
        book_id: ID do livro pai (usado apenas para roteamento REST; confirma vínculo).
        log_id: ID da sessão de leitura a editar.
        body: Campos a atualizar (todos opcionais — só os enviados são alterados).
        user: Dados do usuário autenticado (injetado pela dependência de sessão).

    Returns:
        Dicionário com "status": "ok", mensagem de confirmação e `undo` (para `POST /{book_id}/undo`).

    Raises:
        HTTPException: 404 se o log não for encontrado.
        HTTPException: 400 se current_page for inválido (abaixo de page_start
                       ou acima de total_pages do livro).
        HTTPException: 400 se o body estiver completamente vazio.
        HTTPException: 401 se o usuário não estiver autenticado.
    """
    # Rejeita body vazio logo de entrada para evitar UPDATE sem SET
    if body.current_page is None and body.session_notes is None and body.log_date is None:
        raise HTTPException(status_code=400, detail="Nenhum campo para atualizar.")
    return with_undo(book_id, lambda: _edit_log(log_id, body))


def _edit_log(log_id: str, body: UpdateLogBody) -> dict:
    """Validar e gravar a edição da sessão. Mesmos erros de `update_log_endpoint`."""
    # Busca o log atual junto com o total de páginas do livro.
    # O JOIN com books é necessário para validar se current_page não ultrapassa total_pages.
    # Usamos %s (psycopg2 positional) — run_select aceita lista de parâmetros.
    rows = run_select(
        """
        SELECT rl.id, rl.book_id, rl.page_start, rl.page_end, rl.date::text AS date,
               b.total_pages
        FROM reading_logs rl
        JOIN books b ON b.id = rl.book_id
        WHERE rl.id = %s
          AND b.deleted = FALSE
        """,
        [log_id],
    )

    # Log não encontrado (ID inexistente ou livro já removido)
    if not rows:
        raise HTTPException(status_code=404, detail="Log de leitura não encontrado.")

    # Extrai os dados atuais do log para validação e recálculo
    log = rows[0]
    page_start   = log["page_start"]     # Página de onde o usuário estava antes da sessão
    total_pages  = log["total_pages"]    # Total de páginas do livro (pode ser None)

    # ── Monta os campos a atualizar dinamicamente ─────────────────────────────
    # Só incluímos no SET as colunas que o cliente efetivamente enviou.
    # Isso evita sobrescrever valores existentes com None sem querer.
    set_clauses = []  # Lista de "coluna = %s" para compor o SET do SQL
    params      = []  # Valores correspondentes a cada %s, na mesma ordem

    if body.current_page is not None:
        # Valida que a página informada é >= page_start
        if body.current_page < page_start:
            raise HTTPException(
                status_code=400,
                detail=(
                    f"Página informada ({body.current_page}) é menor que a página "
                    f"de início da sessão ({page_start})."
                ),
            )
        # Valida que a página informada não ultrapassa o total do livro (se conhecido)
        if total_pages is not None and body.current_page > total_pages:
            raise HTTPException(
                status_code=400,
                detail=(
                    f"Página informada ({body.current_page}) ultrapassa o total "
                    f"de páginas do livro ({total_pages})."
                ),
            )
        # Calcula o novo delta de páginas lidas: diferença entre o novo page_end e o page_start
        new_pages_read = body.current_page - page_start
        set_clauses.append("page_end = %s")
        params.append(body.current_page)
        set_clauses.append("pages_read = %s")
        params.append(new_pages_read)

    if body.session_notes is not None:
        # Substitui a anotação existente pelo novo texto (string vazia limpa a anotação)
        set_clauses.append("session_notes = %s")
        params.append(body.session_notes)

    if body.log_date is not None:
        # Substitui a data da sessão — o banco espera DATE, mas psycopg2 aceita string ISO
        set_clauses.append("date = %s")
        params.append(body.log_date)

    # Adiciona o ID do log ao final dos parâmetros para a cláusula WHERE
    params.append(log_id)

    # Monta o SQL de atualização com as colunas dinâmicas
    sql = f"UPDATE reading_logs SET {', '.join(set_clauses)} WHERE id = %s"

    # Executa o UPDATE no PostgreSQL via run_dml (sem transação explícita — operação atômica)
    run_dml(sql, params)

    # Reflete a edição na nota do Caderno (e no MyAnimeList, se o livro estiver vinculado): sem isso a nota ficava
    # com o texto velho e o próximo save dela o devolvia ao livro. Se a sessão mudou de dia, o texto da data antiga
    # sai da nota ANTES do push (o push põe o da data nova e recoloca o da antiga se outra leitura do dia tiver texto).
    if body.log_date is not None and body.log_date != log["date"]:
        from agents.frieren.notes_bridge import forget_session
        forget_session(log["book_id"], log["date"])
    _after_local_change(log["book_id"])

    return {"status": "ok", "message": "Sessão de leitura atualizada."}


# ─── Marcações coloridas por livro (book_bullets) ────────────────────────────

@router.get("/{book_id}/bullets")
def list_bullets_endpoint(
    book_id: str,
    user: dict = Depends(require_user),
) -> dict:
    """Listar as marcações coloridas de um livro, ordenadas por posição.

    Args:
        book_id: ID único do livro.
        user: Dados do usuário autenticado.

    Returns:
        Dicionário com "status": "ok" e a lista de marcações.
    """
    # list_book_bullets retorna {"status":"ok","bullets":[...]} — sem padrão de erro
    return list_book_bullets(book_id)


@router.post("/{book_id}/bullets", status_code=201)
def create_bullet_endpoint(
    book_id: str,
    body: CreateBulletBody,
    user: dict = Depends(require_user),
) -> dict:
    """Criar uma marcação colorida para um livro.

    Args:
        book_id: ID único do livro.
        body: Texto, cor e (opcional) página da marcação.
        user: Dados do usuário autenticado.

    Returns:
        Dicionário com "status": "ok" e a marcação criada.

    Raises:
        HTTPException: 400 se a cor for inválida, o texto vazio ou o livro não existir.
    """
    result = create_book_bullet(
        book_id=book_id,
        content=body.content,
        color=body.color,
        page_number=body.page_number,
        position=body.position,
    )
    # A tool retorna dict com status "ok"|"error" — converte "error" em HTTP 400
    if result.get("status") == "error":
        raise HTTPException(status_code=400, detail=result.get("message"))
    return result


@router.patch("/bullets/{bullet_id}")
def update_bullet_endpoint(
    bullet_id: str,
    body: UpdateBulletBody,
    user: dict = Depends(require_user),
) -> dict:
    """Editar uma marcação existente (apenas os campos enviados).

    Args:
        bullet_id: ID único da marcação.
        body: Campos a atualizar (todos opcionais).
        user: Dados do usuário autenticado.

    Returns:
        Dicionário com "status": "ok" e a marcação atualizada.

    Raises:
        HTTPException: 400 se a cor for inválida, o texto vazio, o body vazio
                       ou a marcação não existir.
    """
    result = update_book_bullet(
        bullet_id=bullet_id,
        content=body.content,
        color=body.color,
        page_number=body.page_number,
        # null enviado de propósito = tirar a página; campo ausente = não mexer
        clear_page="page_number" in body.model_fields_set and body.page_number is None,
    )
    if result.get("status") == "error":
        raise HTTPException(status_code=400, detail=result.get("message"))
    return result


@router.delete("/bullets/{bullet_id}", status_code=200)
def delete_bullet_endpoint(
    bullet_id: str,
    user: dict = Depends(require_user),
) -> dict:
    """Remover uma marcação pelo ID.

    Args:
        bullet_id: ID único da marcação.
        user: Dados do usuário autenticado.

    Returns:
        Dicionário com "status": "ok" e mensagem de confirmação.
    """
    return delete_book_bullet(bullet_id)
