"""Camada de lógica única do agente Marin — catálogo de animes.

Este módulo é a ÚNICA dona da lógica de negócio do domínio animes.
Tanto o router FastAPI (/api/animes/*) quanto o agente Telegram (marin_agent)
são fachadas finas que importam estas funções — nenhuma regra de negócio fora
daqui.

Integrações:
    - PostgreSQL via agents.db (run_select, run_dml, get_conn)
    - Jikan, AniList, ARM e TMDB via agents.marin.metadata
    - MAL API v2 via agents.marin.mal_sync (delta sync autenticado)

Usage:
    from agents.marin.tools import search_anime, add_anime, log_watch, get_stats
"""

import hashlib      # md5 estável entre processos para a paleta do pôster (FR-001, spec 052)
import re           # Remove pontuação na normalização de strings
import unicodedata  # Remove acentos na normalização fuzzy
import uuid         # Gera IDs únicos para cada registro
from datetime import date, datetime, timedelta  # Datas e cálculos temporais
from zoneinfo import ZoneInfo  # Fuso horário do usuário (Brasil UTC-3)

# Funções puras de consulta a APIs externas de metadados de anime.
# Renomeadas para evitar conflito com os tools de mesmo nome neste módulo.
from agents.marin.metadata import enrich_anime as _enrich_meta
from agents.marin.metadata import search_anime as _jikan_search

# Sync delta com o MyAnimeList. Renomeado para não colidir com a tool sync_mal.
# push_list_status/push_delete propagam mutações locais para o MAL (spec 053, FR-001).
from agents.marin.mal_sync import sync_mal as _mal_sync
from agents.marin.mal_sync import push_list_status as _push_mal_status
from agents.marin.mal_sync import push_delete as _push_mal_delete

# Helpers PostgreSQL compartilhados entre todos os agentes do projeto.
from agents.db import get_conn, run_dml, run_select


# ─────────────────────────────────────────────────────────────────────────────
# CONSTANTES GLOBAIS
# ─────────────────────────────────────────────────────────────────────────────

# Fuso horário do Brasil (UTC-3). Usado para garantir datas corretas
# perto da meia-noite, já que o servidor roda em UTC.
_TZ = ZoneInfo("America/Sao_Paulo")

# As 12 paletas de pôster tipográfico kawaii (fallback quando poster_url = NULL).
# Calculadas de forma determinística pelo hash do título —
# mesmo anime sempre recebe a mesma paleta, sem precisar sortear.
_POSTER_KEYS = [
    "magenta", "violet", "cyan", "emerald",
    "amber",   "sunset", "indigo", "rose",
    "teal",    "lime",   "plum",  "sky",
]

# Status válidos para um anime na lista do usuário.
# Espelham os valores do campo `anime.status` no PostgreSQL.
_VALID_STATUSES = {
    "assistindo",
    "completo",
    "quero_assistir",
    "pausado",
    "abandonado",
}

# Duração média de um episódio em minutos (estimativa para cálculo de horas).
# A maioria dos animes TV tem episódios de ~23 minutos. Filmes e OVAs variam,
# mas como o banco não armazena duração por episódio, usamos esta constante.
_AVG_EP_MINUTES = 23


# ─────────────────────────────────────────────────────────────────────────────
# HELPERS PRIVADOS — infraestrutura
# ─────────────────────────────────────────────────────────────────────────────

def _now() -> datetime:
    """Retorna o datetime atual no fuso horário do Brasil.

    Returns:
        Datetime com timezone America/Sao_Paulo.
    """
    return datetime.now(_TZ)


def _today() -> date:
    """Retorna a data de hoje no fuso horário do Brasil.

    Não usa `date.today()` direto porque o servidor pode estar em UTC
    e a data poderia estar errada perto da meia-noite.

    Returns:
        Data local do usuário (America/Sao_Paulo).
    """
    return _now().date()


def _norm(s: str) -> str:
    """Normaliza string para busca fuzzy: minúsculas, sem acentos, sem pontuação.

    A coluna `normalizado` no banco é preenchida com este valor, permitindo
    buscas por título sem depender de capitalização ou acentuação.
    Reutiliza a mesma lógica de mal_sync._norm e akane.tools._norm.

    Args:
        s: String a normalizar.

    Returns:
        String em minúsculas sem acentos e sem pontuação.

    Example:
        >>> _norm("Oshi no Ko")
        'oshi no ko'
        >>> _norm("Frieren: Beyond Journey's End")
        'frieren beyond journeys end'
    """
    # Converte para minúsculas e remove espaços nas bordas
    s = s.strip().lower()
    # NFD decompõe caracteres acentuados em letra-base + marcas separadas
    nfd = unicodedata.normalize("NFD", s)
    # Mantém apenas caracteres que NÃO são marcas combinantes (categoria Mn)
    s = "".join(c for c in nfd if unicodedata.category(c) != "Mn")
    # Remove pontuação comum que dificulta o match (vírgulas, dois-pontos, etc.)
    s = re.sub(r'[,.;:!?()\[\]{}\-\'"]', ' ', s)
    # Colapsa múltiplos espaços em um único
    s = re.sub(r' +', ' ', s).strip()
    return s


def _poster_key(title: str) -> str:
    """Retorna a paleta de pôster tipográfico kawaii determinística para um título.

    O índice é calculado pelo hash do título normalizado, garantindo que o
    mesmo anime sempre receba a mesma paleta sem precisar gravar na primeira vez.

    Args:
        title: Título do anime.

    Returns:
        Uma das 12 chaves de paleta (ex.: "cyan", "rose", "violet").

    Example:
        >>> _poster_key("Dungeon Meshi")
        'emerald'
    """
    # hash() nativo do Python é salgado por processo (PYTHONHASHSEED aleatório) —
    # a paleta mudaria a cada reinício do servidor. hashlib.md5 é estável entre
    # processos/reinícios (mesmo padrão já usado pela Akane, spec 049).
    digest = hashlib.md5(_norm(title).encode()).hexdigest()
    return _POSTER_KEYS[int(digest, 16) % len(_POSTER_KEYS)]


def _ok(data: dict | None = None, **kwargs) -> dict:
    """Retorna um dict de sucesso no padrão do projeto.

    Todas as tools retornam dicts com "status": "ok" ou "error" —
    isso permite que o router FastAPI use `_check_result()` uniformemente.

    Args:
        data: Dados opcionais a mesclar no retorno.
        **kwargs: Campos adicionais mesclados diretamente.

    Returns:
        Dict com "status": "ok" e os campos fornecidos.
    """
    result = {"status": "ok"}
    if data:
        result.update(data)
    result.update(kwargs)
    return result


def _err(message: str) -> dict:
    """Retorna um dict de erro no padrão do projeto.

    Args:
        message: Mensagem de erro legível para o usuário.

    Returns:
        Dict com "status": "error" e "message".
    """
    return {"status": "error", "message": message}


def _touch_calendar() -> None:
    """Reconcilia o calendário-espelho "Marin — Animes" no Google (spec 069).

    Best-effort, debounced e fora do caminho crítico — lazy import + try/except,
    mesmo padrão de `_push_best_effort`. Chamado no fim das mutações que produzem
    item de calendário (sessões, marcos de anime, cache de episódios).
    """
    try:
        from agents.kaguya import gcal_mirror as _gm
        _gm.mark_dirty("marin")
    except Exception:
        pass


def _push_note(anime_id: str) -> None:
    """Refletir anotações e texto das sessões do anime na nota do Caderno (spec 080, fatia 3b). Best-effort."""
    try:
        from agents.marin.notes_bridge import push_anime
        push_anime(anime_id)
    except Exception:
        pass


def _push_best_effort(
    mal_id: int | None,
    status: str | None = None,
    score: float | None = None,
    num_watched_episodes: int | None = None,
    is_rewatching: bool | None = None,
    num_times_rewatched: int | None = None,
) -> None:
    """Propaga uma mutação local para o MAL sem nunca poder falhar a operação.

    Wrapper fino sobre `mal_sync.push_list_status` — a função de push já é
    best-effort por dentro (nunca levanta), este try/except é uma segunda
    camada de segurança para não deixar NENHUM caminho de código quebrar uma
    ação do usuário por causa do MAL (FR-001, spec 053).

    Args:
        mal_id: ID do anime no MyAnimeList (None = sem vínculo, não faz nada).
        status: Novo status local, se mudou.
        score: Nova nota local, se mudou.
        num_watched_episodes: Novo total de episódios assistidos, se mudou.
        is_rewatching: Se o anime está em rewatch no MAL (opcional).
        num_times_rewatched: Total de rewatches concluídos no MAL (opcional).
    """
    if not mal_id:
        return
    try:
        _push_mal_status(
            mal_id,
            status=status,
            score=score,
            num_watched_episodes=num_watched_episodes,
            is_rewatching=is_rewatching,
            num_times_rewatched=num_times_rewatched,
        )
    except Exception:
        pass  # best-effort — a mutação local já está confirmada


def _push_state(anime_id: str, with_score: bool = False) -> None:
    """Reenviar ao MyAnimeList o estado inteiro do anime, como está no banco agora.

    Usada pelos "Desfazer": eles mudam vários campos de uma vez (ou o anime saiu da lista do MAL), então é mais
    seguro mandar tudo do que adivinhar o que mudou. Best-effort, como todo envio ao MAL.

    Args:
        anime_id: ID interno do anime.
        with_score: Se True, manda também a nota (só quando há nota).
    """
    rows = run_select(
        "SELECT mal_id, status, score, episodes_watched, episodes_total, is_rewatching, rewatch_count "
        "FROM anime WHERE id = %(id)s",
        {"id": anime_id},
    )
    if not rows or not rows[0]["mal_id"]:
        return  # anime sem vínculo com o MAL: nada a enviar
    a = rows[0]
    watched = int(a["episodes_watched"] or 0)
    # O MAL não aceita mais episódios vistos do que o anime tem.
    if a["episodes_total"]:
        watched = min(watched, int(a["episodes_total"]))
    _push_best_effort(
        a["mal_id"],
        status=a["status"],
        score=a["score"] if with_score else None,
        num_watched_episodes=watched,
        is_rewatching=bool(a["is_rewatching"]),
        num_times_rewatched=int(a["rewatch_count"] or 0),
    )


def project_cycle_episodes(
    anime_id: str,
    cycle: int,
    episodes: list[dict],
    episodes_watched: int = 0,
) -> list[dict]:
    """Projeta `watched` e `watched_date` de episódios para uma rodada específica de rewatch.

    Não altera a tabela `episodes` (preserva o histórico da 1ª assistida); lê os
    `watch_logs` da rodada `cycle` e marca apenas os episódios já vistos nela.
    """
    if not episodes:
        return episodes

    cycle_logs = run_select(
        """
        SELECT ep_start, ep_end, watched_date
        FROM watch_logs
        WHERE anime_id = %(id)s AND cycle = %(cycle)s
        ORDER BY watched_date ASC, created_at ASC
        """,
        {"id": anime_id, "cycle": cycle},
    )
    seen: dict[int, date | str | None] = {}
    has_ranges = False
    for lg in cycle_logs:
        es, ee = lg.get("ep_start"), lg.get("ep_end")
        if es is not None and ee is not None:
            has_ranges = True
            for n in range(int(es), int(ee) + 1):
                seen[n] = lg.get("watched_date")

    projected: list[dict] = []
    for ep in episodes:
        item = dict(ep)
        num = int(item["number"])
        if has_ranges:
            if num in seen:
                item["watched"] = True
                item["watched_date"] = seen[num]
            else:
                item["watched"] = False
                item["watched_date"] = None
        else:
            item["watched"] = num <= int(episodes_watched or 0)
            item["watched_date"] = None
        projected.append(item)
    return projected


def _next_episode_for_anime(anime: dict) -> dict | None:
    """Retorna o próximo episódio não assistido do anime (respeitando rewatch ativo)."""
    anime_id = anime["id"]
    if anime.get("is_rewatching"):
        cycle = int(anime.get("current_cycle") or 1)
        all_eps = run_select(
            """
            SELECT id, number, title, aired, synopsis, thumbnail_url,
                   airing_status, watched, watched_date
            FROM episodes
            WHERE anime_id = %(anime_id)s
            ORDER BY number ASC
            """,
            {"anime_id": anime_id},
        )
        for ep in project_cycle_episodes(anime_id, cycle, all_eps, int(anime.get("episodes_watched") or 0)):
            if not ep["watched"]:
                return ep
        return None

    next_ep_rows = run_select(
        """
        SELECT id, number, title, aired, synopsis, thumbnail_url,
               airing_status, watched, watched_date
        FROM episodes
        WHERE anime_id = %(anime_id)s AND watched = FALSE
        ORDER BY number ASC
        LIMIT 1
        """,
        {"anime_id": anime_id},
    )
    return next_ep_rows[0] if next_ep_rows else None


def _validate_score(score: float | int | None) -> str | None:
    """Valida que a nota está no intervalo [0, 10] em passos de 0.5.

    Escala MAL: 0–10, passo 0.5. Diferente da Akane (Letterboxd, 0.5–5.0).
    Score 0 é permitido e significa "sem nota" — é convertido para None no banco.

    Args:
        score: Nota a validar, ou None para nota ausente.

    Returns:
        None se válida ou ausente, mensagem de erro se inválida.
    """
    if score is None:
        # Nota ausente é válida — o usuário pode assistir sem avaliar
        return None
    # Garante que o valor está no intervalo 0–10
    if not (0.0 <= float(score) <= 10.0):
        return "Nota inválida: deve ser entre 0 e 10 (escala MAL)."
    # Garante que é múltiplo de 0.5 — meio passo é o mínimo na escala MAL
    if round(float(score) * 2) != float(score) * 2:
        return "Nota inválida: use passos de 0.5 (ex.: 7.5, 8.0)."
    return None


# ─────────────────────────────────────────────────────────────────────────────
# RESOLUÇÃO DE ANIME — fuzzy match
# ─────────────────────────────────────────────────────────────────────────────

def _find_anime_by_query(query: str) -> dict | None:
    """Localiza um anime no catálogo por ID, mal_id numérico ou título fuzzy.

    Prioridade de busca:
    1. ID interno exato (UUID do banco)
    2. mal_id numérico (se a query for um número inteiro)
    3. Fuzzy match no campo `normalizado` (ILIKE '%query%')

    Só retorna animes não-deletados (deleted=FALSE).

    Args:
        query: Texto de busca (UUID interno, mal_id, ou título parcial).

    Returns:
        Dict com todos os campos do anime, ou None se não encontrado.
    """
    # Tenta resolver por UUID interno exato — a forma mais rápida e precisa
    rows = run_select(
        "SELECT * FROM anime WHERE id = %(q)s AND deleted = FALSE LIMIT 1",
        {"q": query},
    )
    if rows:
        return rows[0]

    # Tenta resolver por mal_id numérico se a query for um número puro
    if query.strip().isdigit():
        rows = run_select(
            "SELECT * FROM anime WHERE mal_id = %(q)s AND deleted = FALSE LIMIT 1",
            {"q": int(query.strip())},
        )
        if rows:
            return rows[0]

    # Fuzzy match na coluna normalizada — insensível a capitalização e acentos
    norm_q = _norm(query)
    rows = run_select(
        """
        SELECT * FROM anime
        WHERE normalizado ILIKE %(q)s AND deleted = FALSE
        ORDER BY updated_at DESC
        LIMIT 1
        """,
        {"q": f"%{norm_q}%"},
    )
    return rows[0] if rows else None


# ─────────────────────────────────────────────────────────────────────────────
# TOOLS PÚBLICAS — BUSCA E ADIÇÃO
# ─────────────────────────────────────────────────────────────────────────────

def search_anime(query: str, limit: int = 5) -> dict:
    """Busca animes no Jikan (MAL) por título e marca os que já estão no catálogo.

    Não grava nada no banco — é uma consulta somente leitura ao Jikan para
    apresentar opções antes de adicionar. Usada pelo AddAnimeModal do frontend.

    Args:
        query: Título ou termo de busca (ex.: "Dungeon Meshi", "isekai 2024").
        limit: Número máximo de resultados (padrão: 5).

    Returns:
        Dict com "results": lista de animes com campos mal_id, title,
        type, airing_status, episodes_total, score, season, year, poster_url,
        in_catalog (bool), local_id (str | None).
    """
    # Chama o Jikan (via metadata.py) para buscar resultados externos
    resultados_raw = _jikan_search(query, limit)

    # Para cada resultado, verifica se já está no catálogo local
    resultados = []
    for r in resultados_raw:
        mal_id = r.get("mal_id")
        local_id = None
        in_catalog = False

        if mal_id:
            # Verifica no banco se este mal_id já existe no catálogo
            rows = run_select(
                "SELECT id FROM anime WHERE mal_id = %(mid)s AND deleted = FALSE LIMIT 1",
                {"mid": mal_id},
            )
            if rows:
                in_catalog = True
                local_id = rows[0]["id"]

        resultados.append({
            **r,                        # todos os campos do Jikan (mal_id, title, etc.)
            "in_catalog": in_catalog,   # True se já está no catálogo local
            "local_id":   local_id,     # ID local para navegar ao detalhe
        })

    return _ok(results=resultados)


def add_anime(mal_id: int) -> dict:
    """Adiciona um anime ao catálogo usando o ID do MyAnimeList.

    Busca metadados completos via Jikan + AniList + ARM (enrich_anime)
    e insere na tabela `anime`. Também popula a tabela `episodes` com os
    episódios disponíveis.

    Se o anime já estiver no catálogo, retorna erro (use update_anime_status
    para alterar o status de um anime já existente). Se ele tinha sido removido,
    volta com tudo o que tinha (sessões, nota, progresso e listas).

    Args:
        mal_id: ID do anime no MyAnimeList (obtido via search_anime).

    Returns:
        Dict com "id" do anime, "restored" (True quando voltou com o histórico
        em vez de ser criado) e mensagem, ou "error" se já existe.
    """
    # Verifica se o anime já tem uma linha no banco. Inclui os removidos porque a remoção só marca `deleted`: a linha
    # continua lá, e o banco não aceita duas linhas com o mesmo mal_id.
    existing = run_select(
        "SELECT id, title, deleted FROM anime WHERE mal_id = %(mid)s LIMIT 1",
        {"mid": mal_id},
    )
    if existing and existing[0]["deleted"]:
        # Removido antes: traz de volta o mesmo registro em vez de criar outro, para não perder o histórico.
        back = restore_anime(existing[0]["id"])
        if back["status"] != "ok":
            return back
        return _ok(
            id=existing[0]["id"],
            restored=True,
            message=f"'{existing[0]['title']}' voltou ao catálogo com o histórico que já tinha.",
        )
    if existing:
        return _err(
            f"Anime com MAL ID {mal_id} ('{existing[0]['title']}') já está no catálogo."
            " Use update_anime_status para mudar o status."
        )

    # Busca e enriquece metadados: Jikan + AniList + ARM + TMDB
    # Falha graciosamente se as APIs estiverem fora — cria com dados mínimos
    meta = _enrich_meta(mal_id)

    # O título é obrigatório — sem título da API, criamos com placeholder
    titulo = meta.get("title") or f"Anime MAL#{mal_id}"

    # Cria o UUID que será a PK deste anime no banco local
    anime_id = str(uuid.uuid4())
    now = _now()

    # Limpa a sinopse para o tamanho máximo definido no schema (2000 chars)
    overview = meta.get("overview")
    if overview:
        overview = overview[:2000] or None

    # ── Inserção na tabela `anime` ─────────────────────────────────────────────
    run_dml(
        """
        INSERT INTO anime (
            id, mal_id, anilist_id, tmdb_id,
            title, title_english, title_japanese, normalizado,
            media_type, season, studio, episodes_total,
            airing_status, status, overview, genres, poster_url, banner_url,
            source, mal_updated_at, created_at, updated_at
        ) VALUES (
            %(id)s, %(mal_id)s, %(anilist_id)s, %(tmdb_id)s,
            %(title)s, %(title_english)s, %(title_japanese)s, %(normalizado)s,
            %(media_type)s, %(season)s, %(studio)s, %(episodes_total)s,
            %(airing_status)s, 'quero_assistir', %(overview)s, %(genres)s,
            %(poster_url)s, %(banner_url)s,
            'jikan', NULL, %(now)s, %(now)s
        )
        """,
        {
            "id":              anime_id,
            "mal_id":          mal_id,
            "anilist_id":      meta.get("anilist_id"),
            "tmdb_id":         meta.get("tmdb_id"),
            "title":           titulo,
            "title_english":   meta.get("title_english"),
            "title_japanese":  meta.get("title_japanese"),
            "normalizado":     _norm(titulo),   # campo de busca fuzzy
            "media_type":      meta.get("media_type"),
            "season":          meta.get("season"),
            "studio":          meta.get("studio"),
            "episodes_total":  meta.get("episodes_total"),
            "airing_status":   meta.get("airing_status"),
            "overview":        overview,
            "genres":          meta.get("genres") or [],
            "poster_url":      meta.get("poster_url"),
            "banner_url":      meta.get("banner_url"),
            # mal_updated_at fica NULL no INSERT (FR-007, spec 052) — só é preenchido
            # pela sincronização real com o MAL (mal_sync._upsert_mal_entry), nunca
            # com a data de estreia do anime.
            "now":             now,
        },
    )

    # ── Popula episódios na tabela `episodes` ──────────────────────────────────
    # A lista `jikan_episodes` vem mesclada com o schedule do AniList pelo enrich_anime.
    episodios = meta.get("jikan_episodes") or []
    if episodios:
        with get_conn() as conn:
            with conn.cursor() as cur:
                for ep in episodios:
                    numero = ep.get("number")
                    if not numero:
                        # Episódio sem número não pode ser upsertado (constraint UNIQUE (anime_id, number))
                        continue

                    # Trunca sinopse de episódio para 2000 chars (higiene de dados)
                    synopsis = ep.get("synopsis")
                    if synopsis:
                        synopsis = synopsis[:2000] or None

                    # Upsert: (anime_id, number) é UNIQUE — se já existir, atualiza apenas os metadados
                    ep_id = str(uuid.uuid4())
                    cur.execute(
                        """
                        INSERT INTO episodes (
                            id, anime_id, number, title, aired,
                            synopsis, thumbnail_url, airing_status
                        ) VALUES (
                            %(id)s, %(anime_id)s, %(number)s, %(title)s, %(aired)s,
                            %(synopsis)s, %(thumbnail_url)s, %(airing_status)s
                        )
                        ON CONFLICT (anime_id, number) DO UPDATE
                            SET title         = EXCLUDED.title,
                                aired         = EXCLUDED.aired,
                                synopsis      = EXCLUDED.synopsis,
                                thumbnail_url = EXCLUDED.thumbnail_url,
                                airing_status = EXCLUDED.airing_status
                        """,
                        {
                            "id":            ep_id,
                            "anime_id":      anime_id,
                            "number":        numero,
                            "title":         ep.get("title"),
                            "aired":         ep.get("aired"),
                            "synopsis":      synopsis,
                            "thumbnail_url": ep.get("thumbnail_url"),
                            "airing_status": ep.get("airing_status") or "agendado",
                        },
                    )

    _touch_calendar()
    return _ok(
        id=anime_id,
        restored=False,
        message=f"'{titulo}' adicionado à watchlist com sucesso!",
    )


def refresh_anime_metadata(anime_id_or_query: str) -> dict:
    """Rebusca metadados de um anime já no catálogo (Jikan+AniList+ARM+TMDB).

    Botão "Atualizar Dados" no detalhe — corrige animes que ficaram com campos
    faltando (pôster, gêneros, estúdio, sinopse, thumbnails de episódio) porque
    alguma das 4 APIs externas falhou no momento do `add_anime` original.

    Diferente de `add_anime`, cada campo usa "novo valor OU valor atual"
    (nunca sobrescreve com `None`/vazio) — se uma API falhar nesta tentativa
    mas tinha funcionado antes, o dado bom não é apagado. Nunca toca em
    `status`, `score`, `episodes_watched`, `tags`, `notes`, `date_started`,
    `date_finished`, `mal_updated_at`, `local_updated_at` nem em `watch_logs` —
    só metadados de catálogo (e os campos de `episodes` que já eram
    atualizáveis por `add_anime`: title/aired/synopsis/thumbnail_url/
    airing_status, nunca `watched`/`watched_date`).

    Args:
        anime_id_or_query: ID local, mal_id ou título fuzzy do anime.

    Returns:
        Dict com "anime" (linha atualizada, com poster_key) em caso de
        sucesso, ou "error" se o anime não tiver mal_id, ou se nenhuma API
        retornou sequer o título (falha total — nada é gravado nesse caso).
    """
    anime = _find_anime_by_query(anime_id_or_query)
    if not anime:
        return _err(f"Anime '{anime_id_or_query}' não encontrado no catálogo.")

    # Sem mal_id não há de onde rebuscar — é o próprio anchor de identidade
    # usado pelo enriquecimento e pelo sync com o MAL (spec 053).
    if not anime.get("mal_id"):
        return _err("Anime sem vínculo com o MAL — não é possível rebuscar dados.")

    try:
        meta = _enrich_meta(anime["mal_id"])
    except Exception:
        meta = {}

    # Guarda de falha total: se nem o título veio, nenhuma API respondeu —
    # aborta sem tocar no banco (nunca grava um registro pior que o atual).
    if not meta.get("title"):
        return _err("Não foi possível buscar metadados — o anime não foi alterado.")

    # Coalesce campo a campo: preserva o valor atual quando a busca não trouxe
    # nada de novo, em vez de sobrescrever com None/[] (diferente do INSERT
    # inicial de add_anime, que não tem "valor atual" para preservar).
    titulo = meta.get("title") or anime["title"]
    overview = meta.get("overview") or anime.get("overview")
    if overview:
        overview = overview[:2000] or None

    run_dml(
        """
        UPDATE anime
        SET anilist_id     = %(anilist_id)s,
            tmdb_id        = %(tmdb_id)s,
            title          = %(title)s,
            title_english  = %(title_english)s,
            title_japanese = %(title_japanese)s,
            normalizado    = %(normalizado)s,
            media_type     = %(media_type)s,
            season         = %(season)s,
            studio         = %(studio)s,
            episodes_total = %(episodes_total)s,
            airing_status  = %(airing_status)s,
            overview       = %(overview)s,
            genres         = %(genres)s,
            poster_url     = %(poster_url)s,
            banner_url     = %(banner_url)s,
            updated_at     = %(now)s
        WHERE id = %(id)s
        """,
        {
            "id":              anime["id"],
            "anilist_id":      meta.get("anilist_id") or anime.get("anilist_id"),
            "tmdb_id":         meta.get("tmdb_id") or anime.get("tmdb_id"),
            "title":           titulo,
            "title_english":   meta.get("title_english") or anime.get("title_english"),
            "title_japanese":  meta.get("title_japanese") or anime.get("title_japanese"),
            "normalizado":     _norm(titulo),
            "media_type":      meta.get("media_type") or anime.get("media_type"),
            "season":          meta.get("season") or anime.get("season"),
            "studio":          meta.get("studio") or anime.get("studio"),
            "episodes_total":  meta.get("episodes_total") or anime.get("episodes_total"),
            "airing_status":   meta.get("airing_status") or anime.get("airing_status"),
            "overview":        overview,
            "genres":          meta.get("genres") or anime.get("genres") or [],
            "poster_url":      meta.get("poster_url") or anime.get("poster_url"),
            "banner_url":      meta.get("banner_url") or anime.get("banner_url"),
            "now":             _now(),
        },
    )

    # Reaplica o mesmo upsert de episódios do add_anime — preserva watched/
    # watched_date por construção (não fazem parte do SET/EXCLUDED aqui).
    episodios = meta.get("jikan_episodes") or []
    if episodios:
        with get_conn() as conn:
            with conn.cursor() as cur:
                for ep in episodios:
                    numero = ep.get("number")
                    if not numero:
                        continue
                    synopsis = ep.get("synopsis")
                    if synopsis:
                        synopsis = synopsis[:2000] or None
                    cur.execute(
                        """
                        INSERT INTO episodes (
                            id, anime_id, number, title, aired,
                            synopsis, thumbnail_url, airing_status
                        ) VALUES (
                            %(id)s, %(anime_id)s, %(number)s, %(title)s, %(aired)s,
                            %(synopsis)s, %(thumbnail_url)s, %(airing_status)s
                        )
                        ON CONFLICT (anime_id, number) DO UPDATE
                            SET title         = EXCLUDED.title,
                                aired         = EXCLUDED.aired,
                                synopsis      = EXCLUDED.synopsis,
                                thumbnail_url = EXCLUDED.thumbnail_url,
                                airing_status = EXCLUDED.airing_status
                        """,
                        {
                            "id":            str(uuid.uuid4()),
                            "anime_id":      anime["id"],
                            "number":        numero,
                            "title":         ep.get("title"),
                            "aired":         ep.get("aired"),
                            "synopsis":      synopsis,
                            "thumbnail_url": ep.get("thumbnail_url"),
                            "airing_status": ep.get("airing_status") or "agendado",
                        },
                    )

    atualizado = run_select("SELECT * FROM anime WHERE id = %(id)s", {"id": anime["id"]})
    resultado = atualizado[0]
    resultado["poster_key"] = _poster_key(resultado.get("title") or "")

    return _ok(anime=resultado, message=f"Dados de '{titulo}' atualizados.")


# ─────────────────────────────────────────────────────────────────────────────
# TOOLS PÚBLICAS — DIÁRIO DE SESSÕES
# ─────────────────────────────────────────────────────────────────────────────

def log_watch(
    anime_id_or_query: str,
    ep_start: int | None = None,
    ep_end: int | None = None,
    watched_date: str | None = None,
    rating: float | None = None,
    notes: str | None = None,
    rewatch: bool | None = None,
) -> dict:
    """Loga uma sessão de episódios assistidos e atualiza o progresso do anime.

    Em uma única transação:
    - Determina a rodada (`cycle`): se o anime está em rewatch (`is_rewatching=TRUE`),
      ou já está `completo` (rewatch implícito ou explícito), usa/abre uma rodada de rewatch
    - Insere uma linha em `watch_logs` com `cycle` e `is_rewatch`
    - Atualiza `anime.episodes_watched` (soma dos watch_logs da rodada ativa)
    - Marca `episodes.watched=TRUE` (preservando histórico da 1ª assistida)
    - Atualiza `anime.date_started` se for a primeira sessão
    - Conclui a 1ª assistida (`status='completo'`, `date_finished`) ou conclui o rewatch
      (`is_rewatching=FALSE`, `rewatch_count + 1`, append em `rewatch_dates`)

    Args:
        anime_id_or_query: UUID do anime no banco, mal_id numérico, ou título
            para busca fuzzy (ex.: "Dungeon Meshi").
        ep_start: Número do primeiro episódio assistido na sessão (opcional).
        ep_end: Número do último episódio assistido (opcional; = ep_start se omitido).
        watched_date: Data da sessão no formato YYYY-MM-DD. Default: hoje.
        rating: Nota da sessão (0–10, passo 0.5; null = sem avaliação).
        notes: Observações específicas desta sessão (opcional).
        rewatch: Força/impede início automático de rewatch em anime completo (opcional;
            quando None, infere automaticamente se o anime já está completo).

    Returns:
        Dict com "log_id", "is_rewatch", "cycle" e mensagem de confirmação, ou "error".
    """
    # ── 1. Resolve o anime ─────────────────────────────────────────────────────
    anime = _find_anime_by_query(anime_id_or_query)
    if not anime:
        return _err(f"Anime '{anime_id_or_query}' não encontrado no catálogo.")

    anime_id = anime["id"]

    # ── 2. Valida a nota ──────────────────────────────────────────────────────
    score_err = _validate_score(rating)
    if score_err:
        return _err(score_err)

    # Score 0 no banco = sem avaliação (NULL)
    score_final = float(rating) if rating and rating > 0 else None

    # ── 3. Valida e converte a data ───────────────────────────────────────────
    if watched_date is None:
        watch_date = _today()
    else:
        try:
            watch_date = date.fromisoformat(watched_date)
        except ValueError:
            return _err(f"Data inválida: '{watched_date}'. Use YYYY-MM-DD.")

    # ── 4. Calcula episódios_count e normaliza ep_end ─────────────────────────
    # Se ep_end não foi informado, assume que foi apenas o ep_start
    if ep_start is not None and ep_end is None:
        ep_end = ep_start

    # Calcula a contagem de episódios da sessão
    ep_count: int | None = None
    if ep_start is not None and ep_end is not None:
        if ep_end < ep_start:
            return _err(f"ep_end ({ep_end}) deve ser >= ep_start ({ep_start}).")
        ep_count = ep_end - ep_start + 1

    # ── 5. Determina a rodada (1ª assistida vs rewatch) ──────────────────────
    already_rewatching = bool(anime.get("is_rewatching") or False)
    current_cycle = int(anime.get("current_cycle") or 1)
    episodes_total = anime.get("episodes_total")
    episodes_watched_now = int(anime.get("episodes_watched") or 0)

    starting_new_cycle = False
    if already_rewatching:
        target_cycle = current_cycle
        is_rewatch_log = True
    elif anime.get("status") == "completo" and rewatch is not False:
        # Anime já completo e fora de rewatch: iniciar nova rodada de rewatch
        # automaticamente (ou explicitamente via rewatch=True), evitando estourar 13/12.
        if rewatch is True or episodes_total is None or episodes_watched_now >= episodes_total or (
            ep_start is not None and ep_start <= episodes_watched_now
        ):
            starting_new_cycle = True
            target_cycle = current_cycle  # calculado dentro da transação com MAX(cycle)
            is_rewatch_log = True
        else:
            target_cycle = current_cycle
            is_rewatch_log = current_cycle > 1
    else:
        target_cycle = current_cycle
        is_rewatch_log = current_cycle > 1

    # ── 6. Insere o log e atualiza o progresso — em transação ────────────────
    log_id = str(uuid.uuid4())
    now = _now()
    rewatch_completed = False

    with get_conn() as conn:
        with conn.cursor() as cur:
            if starting_new_cycle:
                cur.execute(
                    "SELECT COALESCE(MAX(cycle), 1) FROM watch_logs WHERE anime_id = %(anime_id)s",
                    {"anime_id": anime_id},
                )
                row_max = cur.fetchone()
                max_logged = int((row_max["coalesce"] if isinstance(row_max, dict) else row_max[0]) or 1)
                target_cycle = max(current_cycle, max_logged) + 1
                cur.execute(
                    """
                    UPDATE anime
                    SET is_rewatching = TRUE,
                        current_cycle = %(cycle)s,
                        episodes_watched = 0,
                        updated_at = %(now)s,
                        local_updated_at = %(now)s
                    WHERE id = %(anime_id)s
                    """,
                    {"cycle": target_cycle, "now": now, "anime_id": anime_id},
                )

            # Insere a sessão no diário de episódios
            cur.execute(
                """
                INSERT INTO watch_logs (
                    id, anime_id, anime_title, watched_date,
                    ep_start, ep_end, episodes_count, rating, notes,
                    cycle, is_rewatch, source, created_at
                ) VALUES (
                    %(id)s, %(anime_id)s, %(anime_title)s, %(watched_date)s,
                    %(ep_start)s, %(ep_end)s, %(ep_count)s,
                    %(rating)s, %(notes)s,
                    %(cycle)s, %(is_rewatch)s, 'manual', %(now)s
                )
                """,
                {
                    "id":           log_id,
                    "anime_id":     anime_id,
                    "anime_title":  anime["title"],
                    "watched_date": watch_date,
                    "ep_start":     ep_start,
                    "ep_end":       ep_end,
                    "ep_count":     ep_count,
                    "rating":       score_final,
                    "notes":        notes,
                    "cycle":        target_cycle,
                    "is_rewatch":   is_rewatch_log,
                    "now":          now,
                },
            )

            # Atualiza episodes_watched como SUM dos logs DA RODADA ATIVA
            cur.execute(
                """
                UPDATE anime
                SET episodes_watched = (
                        SELECT COALESCE(SUM(episodes_count), 0)
                        FROM watch_logs
                        WHERE anime_id = %(anime_id)s
                          AND cycle = %(cycle)s
                          AND episodes_count IS NOT NULL
                    ),
                    updated_at = %(now)s,
                    local_updated_at = %(now)s
                WHERE id = %(anime_id)s
                """,
                {"anime_id": anime_id, "cycle": target_cycle, "now": now},
            )

            # Marca episódios individuais como assistidos (preservando a data mais recente)
            if ep_start is not None and ep_end is not None:
                cur.execute(
                    """
                    UPDATE episodes
                    SET watched      = TRUE,
                        watched_date = GREATEST(COALESCE(watched_date, %(watch_date)s), %(watch_date)s)
                    WHERE anime_id = %(anime_id)s
                      AND number BETWEEN %(ep_start)s AND %(ep_end)s
                    """,
                    {
                        "anime_id":   anime_id,
                        "ep_start":   ep_start,
                        "ep_end":     ep_end,
                        "watch_date": watch_date,
                    },
                )

            # Atualiza date_started se for o primeiro log deste anime
            if not anime.get("date_started"):
                cur.execute(
                    """
                    UPDATE anime
                    SET date_started = %(d)s, updated_at = %(now)s
                    WHERE id = %(anime_id)s AND date_started IS NULL
                    """,
                    {"d": watch_date, "anime_id": anime_id, "now": now},
                )

            # Verifica conclusão da rodada (1ª assistida vs rewatch)
            if episodes_total:
                if is_rewatch_log:
                    cur.execute(
                        """
                        UPDATE anime
                        SET
                            is_rewatching = CASE WHEN episodes_watched >= episodes_total
                                                 THEN FALSE
                                                 ELSE is_rewatching
                                            END,
                            rewatch_count = CASE WHEN episodes_watched >= episodes_total
                                                 THEN rewatch_count + 1
                                                 ELSE rewatch_count
                                            END,
                            rewatch_dates = CASE WHEN episodes_watched >= episodes_total
                                                 THEN array_append(rewatch_dates, %(d)s::date)
                                                 ELSE rewatch_dates
                                            END,
                            updated_at = %(now)s
                        WHERE id = %(anime_id)s
                        RETURNING is_rewatching
                        """,
                        {"d": watch_date, "anime_id": anime_id, "now": now},
                    )
                    rw_row = cur.fetchone()
                    if rw_row is not None:
                        still_rw = rw_row["is_rewatching"] if isinstance(rw_row, dict) else rw_row[0]
                        rewatch_completed = not bool(still_rw)
                else:
                    cur.execute(
                        """
                        UPDATE anime
                        SET
                            status        = CASE WHEN episodes_watched >= episodes_total
                                                 THEN 'completo'
                                                 ELSE status
                                            END,
                            date_finished = CASE WHEN episodes_watched >= episodes_total
                                                 AND date_finished IS NULL
                                                 THEN %(d)s
                                                 ELSE date_finished
                                            END,
                            updated_at = %(now)s
                        WHERE id = %(anime_id)s
                        """,
                        {"d": watch_date, "anime_id": anime_id, "now": now},
                    )

    # ── 7. Propaga para o MAL (best-effort, spec 053 FR-001) ─────────────────
    if anime.get("mal_id"):
        atualizado = run_select(
            "SELECT episodes_watched, episodes_total, status, is_rewatching, rewatch_count FROM anime WHERE id = %(id)s",
            {"id": anime_id},
        )
        if atualizado:
            row_u = atualizado[0]
            eps_push = int(row_u.get("episodes_watched") or 0)
            if row_u.get("episodes_total"):
                eps_push = min(eps_push, int(row_u["episodes_total"]))
            _push_best_effort(
                anime["mal_id"],
                status=row_u["status"],
                num_watched_episodes=eps_push,
                is_rewatching=bool(row_u.get("is_rewatching")),
                num_times_rewatched=int(row_u.get("rewatch_count") or 0) if (is_rewatch_log or row_u.get("rewatch_count")) else None,
            )

    # Monta mensagem amigável descrevendo o que foi logado
    ep_desc = ""
    if ep_start and ep_end:
        if ep_start == ep_end:
            ep_desc = f" (ep {ep_start})"
        else:
            ep_desc = f" (eps {ep_start}–{ep_end})"
    elif ep_count:
        ep_desc = f" ({ep_count} ep)"

    rw_suffix = " · rewatch concluído!" if rewatch_completed else (" · rewatch" if is_rewatch_log else "")
    _push_note(anime_id)
    _touch_calendar()
    return _ok(
        log_id=log_id,
        cycle=target_cycle,
        is_rewatch=is_rewatch_log,
        rewatch_completed=rewatch_completed,
        message=f"Sessão de '{anime['title']}'{ep_desc} registrada para {watch_date}{rw_suffix}.",
    )


def start_rewatch(anime_id_or_query: str) -> dict:
    """Inicia uma nova rodada de rewatch para um anime já completo.

    Mantém `status='completo'` (padrão MyAnimeList), liga `is_rewatching=TRUE`,
    avança `current_cycle` e zera `episodes_watched` para acompanhar o progresso
    da nova rodada sem apagar `date_finished` nem o histórico de `watch_logs`.

    Args:
        anime_id_or_query: UUID, mal_id ou título fuzzy do anime.

    Returns:
        Dict com status 'ok', id, current_cycle e mensagem, ou 'error'.
    """
    anime = _find_anime_by_query(anime_id_or_query)
    if not anime:
        return _err(f"Anime '{anime_id_or_query}' não encontrado no catálogo.")

    if anime.get("is_rewatching"):
        return _err(f"'{anime['title']}' já está em rewatch.")

    if anime.get("status") != "completo":
        return _err(f"Só é possível iniciar rewatch de animes completos ('{anime['title']}' está como '{anime.get('status')}').")

    anime_id = anime["id"]
    now = _now()
    current_cycle = int(anime.get("current_cycle") or 1)

    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT COALESCE(MAX(cycle), 1) FROM watch_logs WHERE anime_id = %(id)s",
                {"id": anime_id},
            )
            row_max = cur.fetchone()
            max_logged = int((row_max["coalesce"] if isinstance(row_max, dict) else row_max[0]) or 1)
            new_cycle = max(current_cycle, max_logged) + 1
            cur.execute(
                """
                UPDATE anime
                SET is_rewatching = TRUE,
                    current_cycle = %(cycle)s,
                    episodes_watched = 0,
                    updated_at = %(now)s,
                    local_updated_at = %(now)s
                WHERE id = %(id)s
                """,
                {"cycle": new_cycle, "now": now, "id": anime_id},
            )

    if anime.get("mal_id"):
        _push_best_effort(
            anime["mal_id"],
            status="completo",
            num_watched_episodes=0,
            is_rewatching=True,
        )

    _touch_calendar()
    return _ok(
        id=anime_id,
        current_cycle=new_cycle,
        is_rewatching=True,
        message=f"Rewatch de '{anime['title']}' iniciado ({new_cycle}ª vez)!",
    )


def cancel_rewatch(anime_id_or_query: str) -> dict:
    """Cancela um rewatch em andamento sem incrementar `rewatch_count` nem apagar sessões.

    Desliga `is_rewatching=FALSE` e restaura `episodes_watched` para o total do anime
    (mantendo-o limpo como completo).

    Args:
        anime_id_or_query: UUID, mal_id ou título fuzzy do anime.

    Returns:
        Dict com status 'ok' e mensagem, ou 'error'.
    """
    anime = _find_anime_by_query(anime_id_or_query)
    if not anime:
        return _err(f"Anime '{anime_id_or_query}' não encontrado no catálogo.")

    if not anime.get("is_rewatching"):
        return _err(f"'{anime['title']}' não está em rewatch.")

    anime_id = anime["id"]
    now = _now()
    episodes_total = anime.get("episodes_total")

    with get_conn() as conn:
        with conn.cursor() as cur:
            if episodes_total:
                restored = int(episodes_total)
            else:
                cur.execute(
                    """
                    SELECT COALESCE(SUM(episodes_count), 0)
                    FROM watch_logs
                    WHERE anime_id = %(id)s AND cycle < %(c)s AND episodes_count IS NOT NULL
                    """,
                    {"id": anime_id, "c": int(anime.get("current_cycle") or 2)},
                )
                row_sum = cur.fetchone()
                restored = int((row_sum["coalesce"] if isinstance(row_sum, dict) else row_sum[0]) or 0)

            cur.execute(
                """
                UPDATE anime
                SET is_rewatching = FALSE,
                    episodes_watched = %(eps)s,
                    updated_at = %(now)s,
                    local_updated_at = %(now)s
                WHERE id = %(id)s
                """,
                {"eps": restored, "now": now, "id": anime_id},
            )

    if anime.get("mal_id"):
        _push_best_effort(
            anime["mal_id"],
            status="completo",
            num_watched_episodes=restored,
            is_rewatching=False,
        )

    _touch_calendar()
    return _ok(
        id=anime_id,
        is_rewatching=False,
        episodes_watched=restored,
        message=f"Rewatch de '{anime['title']}' cancelado. Sessões já registradas foram mantidas no diário.",
    )


def delete_watch_log(log_id: str) -> dict:
    """Remove uma sessão do diário e reverte todo o estado derivado do anime.

    Além de recalcular `episodes_watched`, esta função (FR-003, spec 052):
    - Re-deriva `episodes.watched` do zero a partir das sessões restantes
      (episódios cobertos exclusivamente pela sessão apagada ficam desmarcados;
      episódios ainda cobertos por outra sessão continuam marcados).
    - Reverte `status='completo'`/`date_finished` se o anime deixou de estar
      completo após a remoção.
    - Recalcula `date_started` como a menor `watched_date` das sessões restantes
      (NULL se não sobrar nenhuma sessão).

    Args:
        log_id: UUID do registro em watch_logs.

    Returns:
        Dict com status "ok" ou "error".
    """
    # Busca a sessão para pegar o anime_id, rodada e estado de rewatch
    rows = run_select(
        """
        SELECT w.anime_id, w.cycle, w.is_rewatch,
               a.mal_id, a.current_cycle, a.is_rewatching, a.episodes_total, a.rewatch_count
        FROM watch_logs w
        JOIN anime a ON a.id = w.anime_id
        WHERE w.id = %(id)s
        """,
        {"id": log_id},
    )
    if not rows:
        return _err("Sessão não encontrada no diário.")

    info = rows[0]
    anime_id = info["anime_id"]
    mal_id = info["mal_id"]
    log_cycle = int(info.get("cycle") or 1)
    anime_cycle = int(info.get("current_cycle") or 1)
    was_rewatching = bool(info.get("is_rewatching") or False)

    with get_conn() as conn:
        with conn.cursor() as cur:
            # Remove a sessão do diário
            cur.execute("DELETE FROM watch_logs WHERE id = %(id)s", {"id": log_id})

            # Recalcula episodes_watched para a rodada ativa (current_cycle).
            # Se o log apagado era de uma rodada antiga e o anime não está em rewatch,
            # mantém episodes_watched coerente com a rodada ativa.
            cur.execute(
                """
                UPDATE anime
                SET episodes_watched = (
                        SELECT COALESCE(SUM(episodes_count), 0)
                        FROM watch_logs
                        WHERE anime_id = %(mid)s
                          AND cycle = current_cycle
                          AND episodes_count IS NOT NULL
                    ),
                    date_started = (
                        SELECT MIN(watched_date)
                        FROM watch_logs
                        WHERE anime_id = %(mid)s
                    ),
                    updated_at = NOW(),
                    local_updated_at = NOW()
                WHERE id = %(mid)s
                """,
                {"mid": anime_id},
            )

            # Re-deriva episodes.watched do zero (histórico geral "já assistido alguma vez")
            cur.execute(
                "UPDATE episodes SET watched = FALSE, watched_date = NULL WHERE anime_id = %(mid)s",
                {"mid": anime_id},
            )
            cur.execute(
                """
                UPDATE episodes e
                SET watched = TRUE,
                    watched_date = sub.last_date
                FROM (
                    SELECT number, MAX(watched_date) AS last_date
                    FROM (
                        SELECT generate_series(ep_start, ep_end) AS number, watched_date
                        FROM watch_logs
                        WHERE anime_id = %(mid)s
                          AND ep_start IS NOT NULL AND ep_end IS NOT NULL
                    ) expanded
                    GROUP BY number
                ) sub
                WHERE e.anime_id = %(mid)s AND e.number = sub.number
                """,
                {"mid": anime_id},
            )

            # Reverte conclusão da 1ª assistida ou do rewatch recém-concluído
            if log_cycle == 1 and anime_cycle == 1 and not was_rewatching:
                cur.execute(
                    """
                    UPDATE anime
                    SET status = CASE
                                     WHEN status = 'completo'
                                          AND episodes_total IS NOT NULL
                                          AND episodes_watched < episodes_total
                                     THEN 'assistindo'
                                     ELSE status
                                 END,
                        date_finished = CASE
                                            WHEN status = 'completo'
                                                 AND episodes_total IS NOT NULL
                                                 AND episodes_watched < episodes_total
                                            THEN NULL
                                            ELSE date_finished
                                        END
                    WHERE id = %(mid)s
                    """,
                    {"mid": anime_id},
                )
            elif log_cycle == anime_cycle and anime_cycle > 1 and not was_rewatching:
                cur.execute(
                    """
                    UPDATE anime
                    SET is_rewatching = CASE
                                            WHEN episodes_total IS NOT NULL
                                                 AND episodes_watched < episodes_total
                                            THEN TRUE
                                            ELSE is_rewatching
                                        END,
                        rewatch_count = CASE
                                            WHEN episodes_total IS NOT NULL
                                                 AND episodes_watched < episodes_total
                                            THEN GREATEST(0, rewatch_count - 1)
                                            ELSE rewatch_count
                                        END,
                        rewatch_dates = CASE
                                            WHEN episodes_total IS NOT NULL
                                                 AND episodes_watched < episodes_total
                                                 AND COALESCE(array_length(rewatch_dates, 1), 0) > 0
                                            THEN rewatch_dates[1:array_length(rewatch_dates, 1) - 1]
                                            ELSE rewatch_dates
                                        END
                    WHERE id = %(mid)s
                    """,
                    {"mid": anime_id},
                )

    # Propaga o novo total (e possível reversão de status/rewatch) para o MAL (best-effort)
    if mal_id:
        atualizado = run_select(
            "SELECT episodes_watched, episodes_total, status, is_rewatching, rewatch_count FROM anime WHERE id = %(id)s",
            {"id": anime_id},
        )
        if atualizado:
            row_u = atualizado[0]
            eps_push = int(row_u.get("episodes_watched") or 0)
            if row_u.get("episodes_total"):
                eps_push = min(eps_push, int(row_u["episodes_total"]))
            _push_best_effort(
                mal_id,
                status=row_u["status"],
                num_watched_episodes=eps_push,
                is_rewatching=bool(row_u.get("is_rewatching")),
                num_times_rewatched=int(row_u.get("rewatch_count") or 0) if (anime_cycle > 1 or row_u.get("rewatch_count")) else None,
            )

    _touch_calendar()
    return _ok(message="Sessão removida do diário.")


# ─────────────────────────────────────────────────────────────────────────────
# TOOLS PÚBLICAS — LISTAGENS E CONSULTAS
# ─────────────────────────────────────────────────────────────────────────────

def get_currently_watching() -> dict:
    """Lista os animes em andamento: status 'assistindo' OU em rewatch (`is_rewatching=TRUE`).

    Ordena por data de atualização mais recente — o anime que o usuário
    assistiu por último aparece primeiro.

    Returns:
        Dict com "animes": lista de animes em andamento.
    """
    rows = run_select(
        """
        SELECT
            id, mal_id, title, media_type, season, studio,
            episodes_total, episodes_watched, status, airing_status,
            score, poster_url, banner_url, genres, date_started, updated_at,
            is_rewatching, rewatch_count, current_cycle, rewatch_dates
        FROM anime
        WHERE (status = 'assistindo' OR is_rewatching = TRUE) AND deleted = FALSE
        ORDER BY updated_at DESC
        """,
    )
    return _ok(animes=rows)


def get_watchlist() -> dict:
    """Lista os animes com status 'quero_assistir' (fila de espera).

    Ordenados pela data de adição — o mais recente primeiro.

    Returns:
        Dict com "animes": lista de animes com status='quero_assistir'.
    """
    rows = run_select(
        """
        SELECT
            id, mal_id, title, media_type, season, studio,
            episodes_total, episodes_watched, status, airing_status,
            score, poster_url, genres, overview, created_at
        FROM anime
        WHERE status = 'quero_assistir' AND deleted = FALSE
        ORDER BY created_at DESC
        """,
    )
    return _ok(animes=rows)


def get_watch_history(anime_id_or_query: str | None = None, limit: int = 50) -> dict:
    """Retorna o histórico de sessões em ordem cronológica decrescente.

    Se `anime_id_or_query` for fornecido, filtra apenas as sessões daquele anime.
    Caso contrário, retorna todos os logs do diário (limitado por `limit`).

    Args:
        anime_id_or_query: Filtrar por anime específico (ID, mal_id ou título).
            Se None, retorna todos os logs.
        limit: Número máximo de registros. Default: 50.

    Returns:
        Dict com "logs": lista de sessões com título do anime e pôster.
    """
    # Se filtro por anime, resolve o ID primeiro
    anime_id_filter: str | None = None
    if anime_id_or_query:
        anime = _find_anime_by_query(anime_id_or_query)
        if not anime:
            return _err(f"Anime '{anime_id_or_query}' não encontrado no catálogo.")
        anime_id_filter = anime["id"]

    if anime_id_filter:
        # Filtra só os logs do anime especificado
        rows = run_select(
            """
            SELECT
                w.id, w.anime_id, w.anime_title, w.watched_date,
                w.ep_start, w.ep_end, w.episodes_count,
                w.rating, w.notes, w.cycle, w.is_rewatch, w.source, w.created_at,
                a.poster_url, a.status AS anime_status
            FROM watch_logs w
            JOIN anime a ON a.id = w.anime_id
            WHERE w.anime_id = %(anime_id)s
            ORDER BY w.watched_date DESC, w.created_at DESC
            LIMIT %(limit)s
            """,
            {"anime_id": anime_id_filter, "limit": limit},
        )
    else:
        # Todos os logs do diário (sem filtro de anime)
        rows = run_select(
            """
            SELECT
                w.id, w.anime_id, w.anime_title, w.watched_date,
                w.ep_start, w.ep_end, w.episodes_count,
                w.rating, w.notes, w.cycle, w.is_rewatch, w.source, w.created_at,
                a.poster_url, a.status AS anime_status
            FROM watch_logs w
            JOIN anime a ON a.id = w.anime_id
            WHERE a.deleted = FALSE
            ORDER BY w.watched_date DESC, w.created_at DESC
            LIMIT %(limit)s
            """,
            {"limit": limit},
        )

    # Adiciona poster_key para animes sem poster_url
    for log in rows:
        title = log.get("anime_title") or ""
        log["poster_key"] = _poster_key(title)

    return _ok(logs=rows)


def get_anime_details(anime_id_or_query: str) -> dict:
    """Retorna detalhes completos de um anime: metadados + próximo ep + histórico.

    Aceita UUID interno, mal_id numérico ou título fuzzy.

    Args:
        anime_id_or_query: ID local, mal_id ou texto de busca.

    Returns:
        Dict com "anime", "next_episode", "episodes", "episodes_total_cached"
        e "recent_logs", ou "error" se não encontrado.
    """
    # Resolve o anime pelo identificador ou texto
    anime = _find_anime_by_query(anime_id_or_query)
    if not anime:
        return _err(f"Anime '{anime_id_or_query}' não encontrado no catálogo.")

    anime_id = anime["id"]

    # Adiciona poster_key ao anime (fallback tipográfico)
    anime["poster_key"] = _poster_key(anime.get("title", ""))

    # Próximo episódio não assistido (respeita a rodada ativa em caso de rewatch)
    next_episode = _next_episode_for_anime(anime)

    # Primeiros 12 episódios (página 1) — paginação adicional via endpoint próprio
    episodes = run_select(
        """
        SELECT id, number, title, aired, synopsis, thumbnail_url,
               airing_status, watched, watched_date
        FROM episodes
        WHERE anime_id = %(anime_id)s
        ORDER BY number ASC
        LIMIT 12
        """,
        {"anime_id": anime_id},
    )
    if anime.get("is_rewatching"):
        episodes = project_cycle_episodes(
            anime_id,
            int(anime.get("current_cycle") or 1),
            episodes,
            int(anime.get("episodes_watched") or 0),
        )

    # Contagem total de episódios no cache (para paginação no frontend)
    count_rows = run_select(
        "SELECT COUNT(*) AS cnt FROM episodes WHERE anime_id = %(anime_id)s",
        {"anime_id": anime_id},
    )
    episodes_total_cached = int((count_rows[0] if count_rows else {}).get("cnt", 0))

    # Últimas sessões deste anime (para o histórico no detalhe)
    recent_logs = run_select(
        """
        SELECT id, watched_date, ep_start, ep_end, episodes_count, rating, notes, cycle, is_rewatch, source
        FROM watch_logs
        WHERE anime_id = %(anime_id)s
        ORDER BY watched_date DESC, created_at DESC
        LIMIT 10
        """,
        {"anime_id": anime_id},
    )

    return _ok(
        anime=anime,
        next_episode=next_episode,
        episodes=episodes,
        episodes_total_cached=episodes_total_cached,
        recent_logs=recent_logs,
    )


def get_airing_schedule(days: int = 14) -> dict:
    """Retorna o schedule de episódios futuros dos animes em progresso.

    Busca episódios da tabela `episodes` que serão lançados nos próximos
    `days` dias E cujo anime tem status='assistindo'.

    Args:
        days: Janela de tempo em dias (ex.: 7 para a semana). Default: 14.

    Returns:
        Dict com "schedule": lista de items ordenados por data de exibição.
    """
    hoje = _today()
    ate = hoje + timedelta(days=days)  # data limite da janela

    rows = run_select(
        """
        SELECT
            a.id    AS anime_id,
            a.title AS anime_title,
            a.poster_url,
            e.number AS episode_number,
            e.aired,
            e.airing_status
        FROM episodes e
        JOIN anime a ON a.id = e.anime_id
        WHERE e.aired BETWEEN %(hoje)s AND %(ate)s
          AND a.status = 'assistindo'
          AND a.deleted = FALSE
          AND e.watched = FALSE
        ORDER BY e.aired ASC, a.title ASC
        """,
        {"hoje": hoje, "ate": ate},
    )

    # Adiciona poster_key para animes sem pôster
    for item in rows:
        item["poster_key"] = _poster_key(item.get("anime_title") or "")

    return _ok(schedule=rows)


# ─────────────────────────────────────────────────────────────────────────────
# TOOLS PÚBLICAS — ATUALIZAÇÃO DO CATÁLOGO
# ─────────────────────────────────────────────────────────────────────────────

def update_anime_status(anime_id_or_query: str, status: str) -> dict:
    """Atualiza o status de um anime na lista do usuário.

    Args:
        anime_id_or_query: ID local, mal_id ou título fuzzy do anime.
        status: Novo status ('assistindo'|'completo'|'quero_assistir'|'pausado'|'abandonado').

    Returns:
        Dict com status "ok" ou "error".
    """
    # Valida o status antes de buscar o anime (falha rápida)
    if status not in _VALID_STATUSES:
        validos = "', '".join(sorted(_VALID_STATUSES))
        return _err(f"Status inválido: '{status}'. Use um de: '{validos}'.")

    # Resolve o anime
    anime = _find_anime_by_query(anime_id_or_query)
    if not anime:
        return _err(f"Anime '{anime_id_or_query}' não encontrado no catálogo.")

    now = _now()
    # Spec 074: date_abandoned guarda o dia local do abandono. Ao entrar em 'abandonado' grava o
    # dia de hoje (sem sobrescrever se já havia); ao sair, volta a NULL (CASE sem ELSE → NULL).
    run_dml(
        """
        UPDATE anime
        SET status = %(s)s, updated_at = %(now)s, local_updated_at = %(now)s,
            date_abandoned = CASE WHEN %(s)s = 'abandonado'
                                  THEN COALESCE(date_abandoned, %(today)s) END
        WHERE id = %(id)s
        """,
        {"s": status, "now": now, "today": _today(), "id": anime["id"]},
    )

    # Propaga para o MAL (best-effort, spec 053 FR-001)
    if anime.get("mal_id"):
        _push_best_effort(anime["mal_id"], status=status)

    _touch_calendar()
    return _ok(
        message=f"Status de '{anime['title']}' atualizado para '{status}'.",
        id=anime["id"],
        status=status,
    )


def rate_anime(anime_id_or_query: str, score: float) -> dict:
    """Define a nota pessoal de um anime (escala MAL: 0–10, passo 0.5).

    Score 0 é interpretado como "remover avaliação" (define NULL no banco).

    Args:
        anime_id_or_query: ID local, mal_id ou título fuzzy do anime.
        score: Nota de 0 a 10 (passo 0.5). Use 0 para remover a nota.

    Returns:
        Dict com status "ok" ou "error".
    """
    # Valida a nota antes de qualquer acesso ao banco
    err = _validate_score(score)
    if err:
        return _err(err)

    # Resolve o anime
    anime = _find_anime_by_query(anime_id_or_query)
    if not anime:
        return _err(f"Anime '{anime_id_or_query}' não encontrado no catálogo.")

    # Score 0 = remover avaliação (NULL); qualquer outro = nota válida
    score_final = float(score) if score and float(score) > 0 else None
    now = _now()

    run_dml(
        "UPDATE anime SET score = %(s)s, updated_at = %(now)s, local_updated_at = %(now)s WHERE id = %(id)s",
        {"s": score_final, "now": now, "id": anime["id"]},
    )

    # Propaga para o MAL (best-effort, spec 053 FR-001/FR-008) — score=0 no MAL
    # é a mesma semântica local de "sem nota", então envia 0.0 quando score_final é None.
    if anime.get("mal_id"):
        _push_best_effort(anime["mal_id"], score=score_final if score_final is not None else 0.0)

    if score_final is None:
        msg = f"Avaliação de '{anime['title']}' removida."
    else:
        msg = f"'{anime['title']}' avaliado com {score_final}/10."

    return _ok(message=msg, id=anime["id"], score=score_final)


def _touch_list_items(cur, anime_id: str) -> None:
    """Regravar os vínculos do anime com as listas, sem mudar nenhum valor.

    A cópia que o app guarda para usar sem internet só baixa uma lista de novo quando alguma linha dela foi
    regravada (`webapp/backend/offline_catalog.py`). Sem isto, remover ou trazer de volta um anime não chegaria lá.

    Args:
        cur: Cursor da transação em andamento.
        anime_id: ID interno do anime.
    """
    cur.execute("UPDATE anime_list_items SET position = position WHERE anime_id = %(id)s", {"id": anime_id})


def delete_anime(anime_id_or_query: str) -> dict:
    """Soft-delete de um anime (marca deleted=TRUE, preserva watch_logs).

    Os registros de watch_logs e os lugares nas listas são preservados, para
    o anime poder voltar inteiro. Ele não aparecerá mais nas listagens,
    nas listas personalizadas ou nas buscas.

    Args:
        anime_id_or_query: ID local, mal_id ou título fuzzy do anime.

    Returns:
        Dict com status "ok" ou "error".
    """
    anime = _find_anime_by_query(anime_id_or_query)
    if not anime:
        return _err(f"Anime '{anime_id_or_query}' não encontrado no catálogo.")

    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "UPDATE anime SET deleted = TRUE, updated_at = %(now)s WHERE id = %(id)s",
                {"now": _now(), "id": anime["id"]},
            )
            # FR-006 (spec 054): a lista não mostra nem conta um anime removido. Quem garante isso são as
            # consultas das listas (filtram deleted = FALSE); o vínculo fica guardado para o Desfazer
            # devolver o anime à mesma posição.
            _touch_list_items(cur, anime["id"])

    # Propaga para o MAL (best-effort, spec 053 FR-001) — remove da lista
    if anime.get("mal_id"):
        try:
            _push_mal_delete(anime["mal_id"])
        except Exception:
            pass

    _touch_calendar()
    return _ok(message=f"'{anime['title']}' removido do catálogo. Histórico preservado.")


def set_anime_liked(anime_id_or_query: str, liked: bool) -> dict:
    """Marca ou desmarca o coração ("Curti") de um anime (spec 074).

    Args:
        anime_id_or_query: ID local, mal_id ou título fuzzy do anime.
        liked: True para curtir, False para descurtir.

    Returns:
        Dict com status "ok" (e "liked") ou "error".
    """
    anime = _find_anime_by_query(anime_id_or_query)
    if not anime:
        return _err(f"Anime '{anime_id_or_query}' não encontrado no catálogo.")

    # Coração é dado só do webapp: não mexe em local_updated_at (que serve ao sync com o MAL)
    run_dml(
        "UPDATE anime SET liked = %(l)s, updated_at = %(now)s WHERE id = %(id)s",
        {"l": bool(liked), "now": _now(), "id": anime["id"]},
    )
    return _ok(liked=bool(liked), message=f"'{anime['title']}' {'curtido' if liked else 'descurtido'}.")


def get_favorites() -> dict:
    """Retorna a vitrine de favoritos do Início, na ordem escolhida (spec 074).

    Returns:
        Dict com "favorites": lista de animes (id, title, poster_url, score, ...) por posição.
    """
    rows = run_select(
        """
        SELECT a.id, a.title, a.poster_url, a.banner_url, a.status, a.score,
               a.episodes_total, a.episodes_watched, a.studio, a.season, f.position
        FROM anime_favorites f
        JOIN anime a ON a.id = f.anime_id
        WHERE a.deleted = FALSE
        ORDER BY f.position
        """,
    )
    for r in rows:
        r["poster_key"] = _poster_key(r.get("title") or "")
    return _ok(favorites=rows)


def set_favorites(ids: list[str]) -> dict:
    """Substitui a vitrine de favoritos (no máximo 4 animes), de forma atômica.

    Args:
        ids: IDs dos animes na ordem desejada (posição 0, 1, 2, 3). Lista vazia esvazia a vitrine.

    Returns:
        A vitrine nova (mesmo formato de `get_favorites`) ou "error" se algum ID for inválido.
    """
    if len(ids) > 4:
        return _err("A vitrine de favoritos aceita no máximo 4 animes.")
    if len(set(ids)) != len(ids):
        return _err("A vitrine não pode repetir o mesmo anime.")

    # Todos precisam existir no catálogo (não apagados) — uma consulta só
    if ids:
        found = run_select(
            "SELECT id FROM anime WHERE id = ANY(%(ids)s) AND deleted = FALSE",
            {"ids": ids},
        )
        if len(found) != len(ids):
            return _err("Algum anime da vitrine não foi encontrado.")

    # delete-all + insert na mesma transação: ou a vitrine nova entra inteira, ou nada muda
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("DELETE FROM anime_favorites")
            for pos, anime_id in enumerate(ids):
                cur.execute(
                    "INSERT INTO anime_favorites (anime_id, position) VALUES (%(id)s, %(pos)s)",
                    {"id": anime_id, "pos": pos},
                )
    return get_favorites()


def restore_anime(anime_id_or_query: str) -> dict:
    """Traz de volta um anime removido do catálogo, pelo ID ou pelo título (desfaz `delete_anime`).

    Sessões, episódios e lugares nas listas nunca saíram do banco, então voltam junto. A remoção tirou o
    anime da lista do MyAnimeList: aqui ele é reenviado com situação, progresso e nota.

    Args:
        anime_id_or_query: ID local, mal_id ou título (mesmo que parcial) do anime removido.

    Returns:
        Dict com status "ok" e o "id", ou "error" (não achou, ou o título serve a mais de um removido).
    """
    query, norm = anime_id_or_query.strip(), _norm(anime_id_or_query)
    # `exact` = bateu o ID, o mal_id ou o título inteiro. Um pedaço do título só vale se servir a um anime só.
    found = run_select(
        """
        SELECT id, title, (id = %(q)s OR mal_id::text = %(q)s OR normalizado = %(n)s) AS exact
        FROM anime
        WHERE deleted = TRUE
          AND (id = %(q)s OR mal_id::text = %(q)s OR (%(n)s <> '' AND strpos(normalizado, %(n)s) > 0))
        ORDER BY id = %(q)s DESC, mal_id::text = %(q)s DESC NULLS LAST, normalizado = %(n)s DESC, updated_at DESC
        LIMIT 5
        """,
        {"q": query, "n": norm},
    )
    if not found:
        return _err("Anime não encontrado entre os excluídos.")
    if len(found) > 1 and not found[0]["exact"]:
        return _err("Mais de um anime removido combina com isso: " + ", ".join(f"'{r['title']}'" for r in found) + ". Diga o título inteiro.")
    anime_id = found[0]["id"]

    with get_conn() as conn:
        with conn.cursor() as cur:
            # local_updated_at = agora: se o envio ao MAL falhar, o próximo sync sabe que o dado daqui é o mais novo.
            cur.execute(
                "UPDATE anime SET deleted = FALSE, updated_at = %(now)s, local_updated_at = %(now)s "
                "WHERE id = %(id)s",
                {"now": _now(), "id": anime_id},
            )
            _touch_list_items(cur, anime_id)
    _push_state(anime_id, with_score=True)
    _touch_calendar()
    return _ok(id=anime_id, message=f"'{found[0]['title']}' voltou ao catálogo com o histórico.")


def restore_watch_log(
    anime_id: str,
    log_id: str,
    watched_date: str,
    ep_start: int | None,
    ep_end: int | None,
    episodes_count: int | None,
    rating: float | None = None,
    notes: str | None = None,
    source: str = "manual",
    cycle: int = 1,
    is_rewatch: bool = False,
) -> dict:
    """Desfaz a exclusão de uma sessão do diário, regravando-a com o mesmo ID (spec 074).

    A sessão é apagada de verdade (hard delete), então o "Desfazer" do webapp guarda a linha
    e a devolve aqui. Recalcula o estado derivado do anime (episódios vistos, data de início,
    episódios marcados e conclusão) como `delete_watch_log` faz no sentido inverso.

    Args:
        anime_id: UUID do anime da sessão.
        log_id: ID original da sessão.
        watched_date: Data da sessão (YYYY-MM-DD).
        ep_start: Primeiro episódio (ou None).
        ep_end: Último episódio (ou None).
        episodes_count: Quantidade de episódios da sessão (ou None).
        rating: Nota da sessão 0–10 (ou None).
        notes: Observações da sessão.
        source: Origem da sessão ('manual' ou 'mal_sync').
        cycle: Rodada da sessão (1 = 1ª vez, >1 = rewatch).
        is_rewatch: Se a sessão era de rewatch.

    Returns:
        Dict com status "ok" ou "error".
    """
    anime = run_select(
        "SELECT id, title, mal_id, episodes_total, current_cycle, is_rewatching FROM anime WHERE id = %(id)s AND deleted = FALSE",
        {"id": anime_id},
    )
    if not anime:
        return _err("Anime não encontrado.")
    if run_select("SELECT 1 FROM watch_logs WHERE id = %(id)s", {"id": log_id}):
        return _err("Essa sessão já existe.")
    a = anime[0]

    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO watch_logs (id, anime_id, anime_title, watched_date, ep_start, ep_end,
                                        episodes_count, rating, notes, cycle, is_rewatch, source, created_at)
                VALUES (%(id)s, %(aid)s, %(title)s, %(wd)s, %(s)s, %(e)s, %(c)s, %(r)s, %(n)s, %(cy)s, %(rw)s, %(src)s, %(now)s)
                """,
                {"id": log_id, "aid": anime_id, "title": a["title"], "wd": watched_date,
                 "s": ep_start, "e": ep_end, "c": episodes_count, "r": rating, "n": notes,
                 "cy": cycle, "rw": bool(is_rewatch or cycle > 1), "src": source, "now": _now()},
            )
            # Recalcula soma de episódios na rodada ativa e primeira data
            cur.execute(
                """
                UPDATE anime
                SET episodes_watched = (SELECT COALESCE(SUM(episodes_count), 0) FROM watch_logs
                                        WHERE anime_id = %(id)s AND cycle = current_cycle AND episodes_count IS NOT NULL),
                    date_started = (SELECT MIN(watched_date) FROM watch_logs WHERE anime_id = %(id)s),
                    updated_at = NOW(), local_updated_at = NOW()
                WHERE id = %(id)s
                """,
                {"id": anime_id},
            )
            # Re-marca os episódios cobertos pela sessão devolvida
            if ep_start is not None and ep_end is not None:
                cur.execute(
                    """
                    UPDATE episodes
                    SET watched = TRUE,
                        watched_date = GREATEST(COALESCE(watched_date, %(wd)s), %(wd)s)
                    WHERE anime_id = %(id)s AND number BETWEEN %(s)s AND %(e)s
                    """,
                    {"id": anime_id, "wd": watched_date, "s": ep_start, "e": ep_end},
                )
            # Se a sessão devolvida completa a 1ª assistida ou o rewatch em andamento, conclui
            if cycle > 1:
                cur.execute(
                    """
                    UPDATE anime
                    SET is_rewatching = FALSE,
                        rewatch_count = rewatch_count + 1,
                        rewatch_dates = array_append(rewatch_dates, %(wd)s::date)
                    WHERE id = %(id)s AND episodes_total IS NOT NULL
                      AND episodes_watched >= episodes_total AND is_rewatching = TRUE
                    """,
                    {"id": anime_id, "wd": watched_date},
                )
            else:
                cur.execute(
                    """
                    UPDATE anime
                    SET status = 'completo',
                        date_finished = (SELECT MAX(watched_date) FROM watch_logs WHERE anime_id = %(id)s AND cycle = 1)
                    WHERE id = %(id)s AND episodes_total IS NOT NULL
                      AND episodes_watched >= episodes_total AND status = 'assistindo'
                    """,
                    {"id": anime_id},
                )

    if a.get("mal_id"):
        atualizado = run_select(
            "SELECT episodes_watched, episodes_total, status, is_rewatching, rewatch_count FROM anime WHERE id = %(id)s",
            {"id": anime_id},
        )
        if atualizado:
            row_u = atualizado[0]
            eps_push = int(row_u.get("episodes_watched") or 0)
            if row_u.get("episodes_total"):
                eps_push = min(eps_push, int(row_u["episodes_total"]))
            _push_best_effort(
                a["mal_id"],
                status=row_u["status"],
                num_watched_episodes=eps_push,
                is_rewatching=bool(row_u.get("is_rewatching")),
                num_times_rewatched=int(row_u.get("rewatch_count") or 0) if (cycle > 1 or row_u.get("rewatch_count")) else None,
            )
    _push_note(anime_id)
    _touch_calendar()
    return _ok(message="Sessão restaurada.")


def set_anime_notes(anime_id_or_query: str, notes: str) -> dict:
    """Atualiza o Caderno da Marin — anotações soltas do usuário sobre o anime.

    Diferente de watch_logs.notes (por sessão), este campo é único por anime
    (FR-002, spec 054). Texto vazio limpa a anotação (volta a NULL).

    Args:
        anime_id_or_query: ID local, mal_id ou título fuzzy do anime.
        notes: Texto das anotações (string vazia para limpar).

    Returns:
        Dict com status "ok" ou "error".
    """
    anime = _find_anime_by_query(anime_id_or_query)
    if not anime:
        return _err(f"Anime '{anime_id_or_query}' não encontrado no catálogo.")

    run_dml(
        "UPDATE anime SET notes = %(n)s, updated_at = %(now)s WHERE id = %(id)s",
        {"n": notes or None, "now": _now(), "id": anime["id"]},
    )
    _push_note(anime["id"])
    return _ok(message=f"Anotações de '{anime['title']}' salvas.", notes=notes or None)


# ─────────────────────────────────────────────────────────────────────────────
# TOOLS PÚBLICAS — LISTAS PERSONALIZADAS (spec 054, FR-003)
# ─────────────────────────────────────────────────────────────────────────────

def get_lists() -> list[dict]:
    """Retorna todas as listas com metadados e contagem de animes.

    Returns:
        Lista de coleções com id, name, description, accent, ranked, count.
    """
    return run_select(
        """
        SELECT
            l.id::TEXT, l.name, l.description, l.accent, l.ranked,
            COUNT(a.id) AS count
        FROM anime_lists l
        LEFT JOIN anime_list_items li ON li.list_id = l.id
        -- O vínculo do anime removido continua guardado (para o Desfazer), mas não entra na conta.
        LEFT JOIN anime a ON a.id = li.anime_id AND a.deleted = FALSE
        GROUP BY l.id
        ORDER BY l.created_at DESC
        """,
    )


def get_list(list_id: str) -> dict:
    """Retorna os detalhes de uma lista com os animes que a compõem.

    Args:
        list_id: UUID da lista.

    Returns:
        Dict com "list" e "animes", ou "error" se não encontrada.
    """
    lists = run_select(
        "SELECT id::TEXT, name, description, accent, ranked FROM anime_lists WHERE id = %(id)s",
        {"id": list_id},
    )
    if not lists:
        return _err("Lista não encontrada.")

    # Animes da lista, ordenados pela posição
    animes = run_select(
        """
        SELECT a.id, a.title, a.poster_url, a.status, a.score, li.position
        FROM anime_list_items li
        JOIN anime a ON a.id = li.anime_id
        WHERE li.list_id = %(lid)s AND a.deleted = FALSE
        ORDER BY li.position NULLS LAST, li.anime_id
        """,
        {"lid": list_id},
    )
    for a in animes:
        a["poster_key"] = _poster_key(a.get("title") or "")

    return _ok(list=lists[0], animes=animes)


def create_list(name: str, description: str = "", accent: str | None = None, ranked: bool = False) -> dict:
    """Cria uma nova lista/coleção de animes.

    Args:
        name: Nome da lista.
        description: Descrição opcional.
        accent: Cor de acento (chave da paleta do frontend).
        ranked: Se a lista é ordenada (ranking).

    Returns:
        Dict com status "ok" e id da lista criada.
    """
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO anime_lists (name, description, accent, ranked)
                VALUES (%(name)s, %(desc)s, %(accent)s, %(ranked)s)
                RETURNING id::TEXT
                """,
                {"name": name, "desc": description, "accent": accent, "ranked": ranked},
            )
            new_id = cur.fetchone()[0]

    return _ok(id=new_id, message=f"Lista '{name}' criada.")


def update_list(list_id: str, **kwargs) -> dict:
    """Atualiza campos de uma lista (name, description, accent, ranked).

    Args:
        list_id: UUID da lista.
        **kwargs: Campos a atualizar.

    Returns:
        Dict com status "ok" ou "error".
    """
    allowed = {"name", "description", "accent", "ranked"}
    fields = {k: v for k, v in kwargs.items() if k in allowed and v is not None}
    if not fields:
        return _err("Nenhum campo para atualizar.")

    sets = ", ".join(f"{k} = %({k})s" for k in fields)
    fields["list_id"] = list_id
    run_dml(f"UPDATE anime_lists SET {sets} WHERE id = %(list_id)s", fields)
    return _ok(message="Lista atualizada.")


def delete_list(list_id: str) -> dict:
    """Remove uma lista (e seus itens por CASCADE).

    Args:
        list_id: UUID da lista.

    Returns:
        Dict com status "ok" ou "error".
    """
    rows = run_select("SELECT name FROM anime_lists WHERE id = %(id)s", {"id": list_id})
    if not rows:
        return _err("Lista não encontrada.")

    run_dml("DELETE FROM anime_lists WHERE id = %(id)s", {"id": list_id})
    return _ok(message=f"Lista '{rows[0]['name']}' removida.")


def add_to_list(list_id: str, anime_id: str, position: int | None = None) -> dict:
    """Adiciona um anime a uma lista, sem duplicar.

    Se ele já está na lista, só a posição muda, e só quando uma posição é informada.

    Args:
        list_id: UUID da lista.
        anime_id: ID do anime.
        position: Posição na lista (opcional).

    Returns:
        Dict com status "ok" e "created" (False = já estava na lista), ou "error".
    """
    if not run_select("SELECT id FROM anime_lists WHERE id = %(id)s", {"id": list_id}):
        return _err("Lista não encontrada.")
    if not run_select("SELECT id FROM anime WHERE id = %(id)s AND deleted = FALSE", {"id": anime_id}):
        return _err("Anime não encontrado.")
    # O Desfazer do app tira o anime da lista; se ele já estava lá, não pode tirar.
    already = run_select(
        "SELECT 1 FROM anime_list_items WHERE anime_id = %(aid)s AND list_id = %(lid)s", {"aid": anime_id, "lid": list_id})

    run_dml(
        """
        INSERT INTO anime_list_items (anime_id, list_id, position)
        VALUES (%(aid)s, %(lid)s, %(pos)s)
        ON CONFLICT (anime_id, list_id) DO UPDATE SET position = COALESCE(EXCLUDED.position, anime_list_items.position)
        """,
        {"aid": anime_id, "lid": list_id, "pos": position},
    )
    return _ok(created=not already, message="O anime já estava na lista." if already else "Anime adicionado à lista.")


def remove_from_list(list_id: str, anime_id: str) -> dict:
    """Remove um anime de uma lista.

    Args:
        list_id: UUID da lista.
        anime_id: ID do anime.

    Returns:
        Dict com status "ok" ou "error".
    """
    run_dml(
        "DELETE FROM anime_list_items WHERE list_id = %(lid)s AND anime_id = %(aid)s",
        {"lid": list_id, "aid": anime_id},
    )
    return _ok(message="Anime removido da lista.")


# ─────────────────────────────────────────────────────────────────────────────
# TOOLS PÚBLICAS — ETIQUETAS (spec 054, FR-004)
# ─────────────────────────────────────────────────────────────────────────────

def _norm_tag(tag: str) -> str:
    """Normaliza uma etiqueta para dedup: minúsculas + sem acentos (preserva espaços).

    Mais leve que `_norm()` (que também remove pontuação e colapsa espaços) —
    uma etiqueta como "big damn heroes" precisa manter os espaços como
    separadores de palavra. Evita duplicatas por caixa/acentuação
    ("Conforto" vs "conforto") sem violentar o texto da tag em si.

    Args:
        tag: Etiqueta a normalizar.

    Returns:
        Etiqueta normalizada (chave de dedup — é o que é gravado no banco).

    Example:
        >>> _norm_tag("Conforto")
        'conforto'
        >>> _norm_tag("Big Damn Heroes")
        'big damn heroes'
    """
    s = tag.strip().lower()
    nfd = unicodedata.normalize("NFD", s)
    return "".join(c for c in nfd if unicodedata.category(c) != "Mn")


def get_tags() -> dict:
    """Retorna a nuvem de etiquetas com contagem de animes.

    Returns:
        Dict com "tags": lista de {name, count}.
    """
    tag_rows = run_select(
        """
        SELECT tag, COUNT(*) AS count
        FROM (
            SELECT UNNEST(tags) AS tag
            FROM anime
            WHERE deleted = FALSE AND tags IS NOT NULL
        ) t
        GROUP BY tag
        ORDER BY count DESC, tag ASC
        """,
    )
    return _ok(tags=[{"name": r["tag"], "count": int(r["count"])} for r in tag_rows])


def add_tag(anime_id_or_query: str, tag: str) -> dict:
    """Adiciona uma etiqueta a um anime (normalizada, sem duplicar).

    Args:
        anime_id_or_query: ID local, mal_id ou título fuzzy do anime.
        tag: Texto da etiqueta (será normalizado antes de gravar).

    Returns:
        Dict com status "ok" ou "error".
    """
    tag_norm = _norm_tag(tag)
    if not tag_norm:
        return _err("Etiqueta vazia.")

    anime = _find_anime_by_query(anime_id_or_query)
    if not anime:
        return _err(f"Anime '{anime_id_or_query}' não encontrado no catálogo.")

    # array_append + dedup: usa DISTINCT via array_cat com filtro, evitando
    # duplicar caso a tag normalizada já exista no array.
    run_dml(
        """
        UPDATE anime
        SET tags = (
                SELECT ARRAY(SELECT DISTINCT UNNEST(COALESCE(tags, ARRAY[]::TEXT[]) || ARRAY[%(tag)s]))
            ),
            updated_at = %(now)s
        WHERE id = %(id)s
        """,
        {"tag": tag_norm, "now": _now(), "id": anime["id"]},
    )
    return _ok(message=f"Etiqueta '{tag_norm}' adicionada a '{anime['title']}'.")


def remove_tag(anime_id_or_query: str, tag: str) -> dict:
    """Remove uma etiqueta de um anime.

    Args:
        anime_id_or_query: ID local, mal_id ou título fuzzy do anime.
        tag: Texto da etiqueta (normalizado antes de comparar).

    Returns:
        Dict com status "ok" ou "error".
    """
    tag_norm = _norm_tag(tag)

    anime = _find_anime_by_query(anime_id_or_query)
    if not anime:
        return _err(f"Anime '{anime_id_or_query}' não encontrado no catálogo.")

    run_dml(
        "UPDATE anime SET tags = array_remove(tags, %(tag)s), updated_at = %(now)s WHERE id = %(id)s",
        {"tag": tag_norm, "now": _now(), "id": anime["id"]},
    )
    return _ok(message=f"Etiqueta '{tag_norm}' removida de '{anime['title']}'.")


# ─────────────────────────────────────────────────────────────────────────────
# TOOLS PÚBLICAS — SYNC MAL
# ─────────────────────────────────────────────────────────────────────────────

def sync_mal(full: bool = False) -> dict:
    """Sincroniza a lista do MyAnimeList com o catálogo local.

    Por padrão faz delta sync (só o que mudou desde o último sync).
    Com full=True, processa toda a lista (útil para o primeiro sync).

    Chama `agents.marin.mal_sync.sync_mal()` diretamente — toda a lógica
    de autenticação (token refresh) e paginação está lá.

    Args:
        full: Se True, ignora last_sync_at e processa toda a lista MAL.

    Returns:
        Dict com métricas: ok, full, timestamp, mal_entries_fetched,
        updated, created, skipped, errors.
    """
    # Delega para o módulo de sync que já tem retry, autenticação e delta
    return _mal_sync(full)


# ─────────────────────────────────────────────────────────────────────────────
# TOOLS PÚBLICAS — ESTATÍSTICAS
# ─────────────────────────────────────────────────────────────────────────────

def get_stats(year: int | None = None) -> dict:
    """Retorna estatísticas de animes do ano (vazio-seguro).

    Todos os blocos retornam zeros/listas vazias quando não há dados,
    nunca levantam exceção.

    Args:
        year: Ano a filtrar. Default: ano atual.

    Returns:
        Dict com total_animes, total_episodes, total_hours, avg_score,
        top_genres, top_studios, monthly[12], by_status, heatmap, highlight.
    """
    if year is None:
        year = _today().year

    # ── Totais básicos ────────────────────────────────────────────────────────
    # COUNT(DISTINCT anime_id) = animes únicos com ao menos uma sessão no ano
    # FR-005 (spec 052): a nota média NÃO pode exigir episodes_count IS NOT NULL —
    # uma sessão avaliada sem contagem de episódios (ep_start/ep_end omitidos)
    # também deve entrar na média. Por isso o filtro de episódios vira um FILTER
    # dedicado só para SUM(episodes_count), e AVG(rating) roda sobre todas as linhas.
    totals = run_select(
        """
        SELECT
            COUNT(DISTINCT w.anime_id) AS total_animes,
            COALESCE(SUM(w.episodes_count) FILTER (WHERE w.episodes_count IS NOT NULL), 0)
                AS total_episodes,
            AVG(w.rating) FILTER (WHERE w.rating IS NOT NULL) AS avg_score
        FROM watch_logs w
        JOIN anime a ON a.id = w.anime_id
        WHERE EXTRACT(YEAR FROM w.watched_date) = %(year)s
          AND a.deleted = FALSE
        """,
        {"year": year},
    )
    t = totals[0] if totals else {}
    total_eps = int(t.get("total_episodes") or 0)
    # Estimativa de horas: episódios × duração média de 23 minutos
    total_horas = round((total_eps * _AVG_EP_MINUTES) / 60, 1)
    avg_score = round(float(t.get("avg_score") or 0), 2) or None

    # ── Top gêneros ───────────────────────────────────────────────────────────
    # UNNEST expande o array TEXT[] de gêneros em linhas para agregar
    top_genres = run_select(
        """
        SELECT genre, COUNT(DISTINCT w.anime_id) AS count
        FROM (
            SELECT UNNEST(a.genres) AS genre, w.anime_id
            FROM watch_logs w
            JOIN anime a ON a.id = w.anime_id
            WHERE EXTRACT(YEAR FROM w.watched_date) = %(year)s
              AND a.deleted = FALSE
        ) g
        GROUP BY genre
        ORDER BY count DESC
        LIMIT 5
        """,
        {"year": year},
    )

    # ── Top estúdios ──────────────────────────────────────────────────────────
    top_studios = run_select(
        """
        SELECT studio, COUNT(DISTINCT w.anime_id) AS count
        FROM watch_logs w
        JOIN anime a ON a.id = w.anime_id
        WHERE EXTRACT(YEAR FROM w.watched_date) = %(year)s
          AND a.deleted = FALSE
          AND a.studio IS NOT NULL
        GROUP BY studio
        ORDER BY count DESC
        LIMIT 5
        """,
        {"year": year},
    )

    # ── Sessões por mês (array de 12 elementos, janeiro=índice 0) ─────────────
    monthly_rows = run_select(
        """
        SELECT EXTRACT(MONTH FROM w.watched_date)::INTEGER AS month,
               COUNT(*) AS count
        FROM watch_logs w
        JOIN anime a ON a.id = w.anime_id
        WHERE EXTRACT(YEAR FROM w.watched_date) = %(year)s
          AND a.deleted = FALSE
        GROUP BY month
        ORDER BY month
        """,
        {"year": year},
    )
    monthly = [0] * 12
    for row in monthly_rows:
        # Mês 1 = índice 0, mês 12 = índice 11
        monthly[int(row["month"]) - 1] = int(row["count"])

    # ── Contagem por status ───────────────────────────────────────────────────
    status_rows = run_select(
        """
        SELECT status, COUNT(*) AS count
        FROM anime
        WHERE deleted = FALSE
        GROUP BY status
        """,
    )
    by_status: dict = {s: 0 for s in _VALID_STATUSES}
    for row in status_rows:
        s = row.get("status")
        if s in by_status:
            by_status[s] = int(row["count"])

    # ── Heatmap — sessões por dia do ano ──────────────────────────────────────
    heatmap_rows = run_select(
        """
        SELECT watched_date::TEXT AS dt, COUNT(*) AS count
        FROM watch_logs w
        JOIN anime a ON a.id = w.anime_id
        WHERE EXTRACT(YEAR FROM w.watched_date) = %(year)s
          AND a.deleted = FALSE
        GROUP BY watched_date
        """,
        {"year": year},
    )
    heatmap: dict[str, int] = {r["dt"]: int(r["count"]) for r in heatmap_rows}

    # ── Anime destaque do ano (maior nota, desempate por episódios assistidos) ──
    # Inclui poster_key, poster_url, studio e season para exibição no frontend.
    highlight_rows = run_select(
        """
        SELECT
            a.id        AS anime_id,
            a.title,
            a.score,
            a.poster_url,
            a.studio,
            a.season
        FROM watch_logs w
        JOIN anime a ON a.id = w.anime_id
        WHERE EXTRACT(YEAR FROM w.watched_date) = %(year)s
          AND a.deleted = FALSE
        GROUP BY a.id, a.title, a.score, a.poster_url, a.studio, a.season
        ORDER BY a.score DESC NULLS LAST, SUM(COALESCE(w.episodes_count, 0)) DESC
        LIMIT 1
        """,
        {"year": year},
    )
    highlight = highlight_rows[0] if highlight_rows else None
    if highlight:
        # Calcula o poster_key determinístico para o anime destaque
        # (mesmo algoritmo usado nos cards do catálogo)
        poster_key = _poster_key(highlight["title"])
        highlight = {
            "anime_id":  highlight["anime_id"],
            "title":     highlight["title"],
            "score":     float(highlight["score"]) if highlight.get("score") else None,
            "poster_url": highlight.get("poster_url"),   # pode ser None (pôster tipográfico)
            "poster_key": poster_key,                    # paleta de fallback sempre presente
            "studio":    highlight.get("studio"),
            "season":    highlight.get("season"),
        }

    # ── Maior maratona: máximo de episódios assistidos num único dia ───────────
    # Conta a soma de episodes_count por dia e retorna o maior valor do ano.
    marathon_rows = run_select(
        """
        SELECT COALESCE(MAX(daily_eps), 0)::int AS max_marathon
        FROM (
            SELECT
                w.watched_date,
                SUM(COALESCE(w.episodes_count, 1)) AS daily_eps
            FROM watch_logs w
            JOIN anime a ON a.id = w.anime_id
            WHERE EXTRACT(YEAR FROM w.watched_date) = %(year)s
              AND a.deleted = FALSE
            GROUP BY w.watched_date
        ) sub
        """,
        {"year": year},
    )
    # COALESCE garante que retorna 0 mesmo sem sessões no ano
    max_marathon_day = int((marathon_rows[0].get("max_marathon") or 0) if marathon_rows else 0)

    # ── Quantidade de animes com status='completo' no catálogo ────────────────
    # Usado no card "Completos" dos 4 totais grandes da tela de stats.
    completed_rows = run_select(
        """
        SELECT COUNT(*) AS cnt
        FROM anime
        WHERE status = 'completo'
          AND deleted = FALSE
        """,
    )
    completed = int((completed_rows[0].get("cnt") or 0) if completed_rows else 0)

    # ── Total de sessões no ano (soma das entradas do diário) ─────────────────
    # Exibido no year switch: "N sessões · X eps · Yh"
    total_sessions = sum(monthly)

    return _ok(
        year=year,
        total_animes=int(t.get("total_animes") or 0),
        total_episodes=total_eps,
        total_hours=total_horas,
        avg_score=avg_score,
        completed=completed,
        max_marathon_day=max_marathon_day,
        total_sessions=total_sessions,
        top_genres=[{"genre": r["genre"], "count": int(r["count"])} for r in top_genres],
        top_studios=[{"studio": r["studio"], "count": int(r["count"])} for r in top_studios],
        monthly=monthly,
        by_status=by_status,
        heatmap=heatmap,
        highlight=highlight,
    )


# ─────────────────────────────────────────────────────────────────────────────
# TOOLS PÚBLICAS — AGREGAÇÃO PARA A HOME SCREEN
# ─────────────────────────────────────────────────────────────────────────────

def get_home() -> dict:
    """Retorna todos os blocos da HomeScreen em uma única chamada (sem N+1).

    Evita múltiplas round-trips ao banco: agrega last_session, currently_watching,
    recent_logs, upcoming_episodes, watchlist_preview, counts e stats rápidas.

    Returns:
        Dict composto com todos os blocos que a HomeScreen consome.
    """
    hoje = _today()

    # ── Última sessão (hero "continue assistindo") ────────────────────────────
    last_log_rows = run_select(
        """
        SELECT
            w.id AS log_id, w.anime_id, w.watched_date,
            w.ep_start, w.ep_end, w.episodes_count, w.rating, w.notes,
            w.cycle, w.is_rewatch,
            a.id, a.title, a.status, a.episodes_total, a.episodes_watched,
            a.poster_url, a.banner_url, a.airing_status, a.score,
            a.is_rewatching, a.rewatch_count, a.current_cycle, a.rewatch_dates
        FROM watch_logs w
        JOIN anime a ON a.id = w.anime_id
        WHERE a.deleted = FALSE
        ORDER BY w.watched_date DESC, w.created_at DESC
        LIMIT 1
        """,
    )
    last_session = None
    if last_log_rows:
        row = last_log_rows[0]
        anime_id = row["anime_id"]
        next_ep = _next_episode_for_anime({
            "id": anime_id,
            "is_rewatching": row.get("is_rewatching"),
            "current_cycle": row.get("current_cycle"),
            "episodes_watched": row.get("episodes_watched"),
        })
        last_session = {
            "anime":        {k: v for k, v in row.items()},
            "log":          {"id": row["log_id"], "watched_date": str(row["watched_date"])},
            "next_episode": next_ep,
        }

    # ── Animes assistindo no momento (inclui rewatches ativos) ───────────────
    currently_watching = run_select(
        """
        SELECT id, title, episodes_total, episodes_watched,
               status, poster_url, airing_status, score, updated_at,
               is_rewatching, rewatch_count, current_cycle, rewatch_dates
        FROM anime
        WHERE (status = 'assistindo' OR is_rewatching = TRUE) AND deleted = FALSE
        ORDER BY updated_at DESC
        LIMIT 8
        """,
    )
    for a in currently_watching:
        a["poster_key"] = _poster_key(a.get("title") or "")

    # ── Últimas 5 sessões do diário ───────────────────────────────────────────
    recent_logs = run_select(
        """
        SELECT
            w.id, w.anime_id, w.anime_title, w.watched_date,
            w.ep_start, w.ep_end, w.episodes_count, w.rating, w.notes,
            w.cycle, w.is_rewatch,
            a.poster_url
        FROM watch_logs w
        JOIN anime a ON a.id = w.anime_id
        WHERE a.deleted = FALSE
        ORDER BY w.watched_date DESC, w.created_at DESC
        LIMIT 5
        """,
    )
    for log in recent_logs:
        log["poster_key"] = _poster_key(log.get("anime_title") or "")

    # ── Próximos episódios (schedule) ─────────────────────────────────────────
    proxima_semana = hoje + timedelta(days=7)
    upcoming = run_select(
        """
        SELECT
            a.id AS anime_id, a.title AS anime_title, a.poster_url,
            e.number AS episode_number, e.aired, e.airing_status
        FROM episodes e
        JOIN anime a ON a.id = e.anime_id
        WHERE e.aired BETWEEN %(hoje)s AND %(ate)s
          AND a.status = 'assistindo'
          AND a.deleted = FALSE
          AND e.watched = FALSE
        ORDER BY e.aired ASC
        LIMIT 4
        """,
        {"hoje": hoje, "ate": proxima_semana},
    )
    for ep in upcoming:
        ep["poster_key"] = _poster_key(ep.get("anime_title") or "")

    # ── Preview da watchlist (carrossel) ──────────────────────────────────────
    watchlist_preview = run_select(
        """
        SELECT id, title, episodes_total, status, poster_url, genres, season
        FROM anime
        WHERE status = 'quero_assistir' AND deleted = FALSE
        ORDER BY created_at DESC
        LIMIT 8
        """,
    )
    for a in watchlist_preview:
        a["poster_key"] = _poster_key(a.get("title") or "")

    # ── Contagens por status ──────────────────────────────────────────────────
    counts_rows = run_select(
        """
        SELECT status, COUNT(*) AS count
        FROM anime
        WHERE deleted = FALSE
        GROUP BY status
        """,
    )
    counts: dict = {s: 0 for s in _VALID_STATUSES}
    for row in counts_rows:
        s = row.get("status")
        if s in counts:
            counts[s] = int(row["count"])

    # ── Episódios nos últimos 7 dias e 7 dias anteriores (variação %) ─────────
    semana_inicio = hoje - timedelta(days=6)
    semana_anterior_inicio = hoje - timedelta(days=13)
    semana_anterior_fim = hoje - timedelta(days=7)

    eps_7d_rows = run_select(
        """
        SELECT COALESCE(SUM(episodes_count), 0) AS cnt
        FROM watch_logs
        WHERE watched_date >= %(s)s AND watched_date <= %(e)s
          AND episodes_count IS NOT NULL
        """,
        {"s": semana_inicio, "e": hoje},
    )
    episodes_7d = int((eps_7d_rows[0] if eps_7d_rows else {}).get("cnt", 0))

    eps_7d_prev_rows = run_select(
        """
        SELECT COALESCE(SUM(episodes_count), 0) AS cnt
        FROM watch_logs
        WHERE watched_date >= %(s)s AND watched_date <= %(e)s
          AND episodes_count IS NOT NULL
        """,
        {"s": semana_anterior_inicio, "e": semana_anterior_fim},
    )
    episodes_7d_prev = int((eps_7d_prev_rows[0] if eps_7d_prev_rows else {}).get("cnt", 0))

    # ── Nota média do ano atual ────────────────────────────────────────────────
    avg_year_rows = run_select(
        """
        SELECT AVG(w.rating) AS avg
        FROM watch_logs w
        JOIN anime a ON a.id = w.anime_id
        WHERE EXTRACT(YEAR FROM w.watched_date) = %(year)s
          AND a.deleted = FALSE
          AND w.rating IS NOT NULL
        """,
        {"year": hoje.year},
    )
    avg_raw = (avg_year_rows[0] if avg_year_rows else {}).get("avg")
    avg_score_year = round(float(avg_raw), 2) if avg_raw else None

    return _ok(
        last_session=last_session,
        currently_watching=currently_watching,
        recent_logs=recent_logs,
        upcoming_episodes=upcoming,
        watchlist_preview=watchlist_preview,
        counts=counts,
        episodes_7d=episodes_7d,
        episodes_7d_prev=episodes_7d_prev,
        avg_score_year=avg_score_year,
        # Spec 074: vitrine de favoritos do Início (antes ficava só no localStorage do navegador)
        favorites=get_favorites()["favorites"],
    )


# ─────────────────────────────────────────────────────────────────────────────
# TOOLS PÚBLICAS — REWIND ANUAL (spec 054, FR-005)
# ─────────────────────────────────────────────────────────────────────────────

def get_rewind(year: int | None = None) -> dict:
    """Retorna a retrospectiva anual (Rewind) de animes.

    `get_stats(year)` já calcula quase tudo que o Rewind precisa (totais,
    monthly, top_studios, highlight, max_marathon_day, heatmap, completed) —
    esta tool é uma camada fina por cima, mantendo paridade estrutural com o
    Rewind da Akane (endpoint próprio, não o frontend reaproveitando /stats
    direto) sem duplicar nenhum cálculo.

    Args:
        year: Ano a filtrar. Default: ano atual.

    Returns:
        Mesmo shape de get_stats(year) — ver essa função para os campos.
    """
    return get_stats(year)


# ─── Busca local (referências da Violet — spec 076) ─────────────────────────────

def search_local(query: str, limit: int = 10) -> list[dict]:
    """Buscar animes do catálogo local por título (pt, romaji ou inglês), sem chamar o Jikan.

    Usado pelo autocomplete ``/marin`` do diário (spec 076).

    Returns:
        ``[{"id", "label", "sublabel", "cover_url", "deep_link"}]`` — até ``limit``.
    """
    termo = _norm(query or "")
    if not termo:
        return []
    rows = run_select(
        """
        SELECT id, title, title_english, season, media_type, poster_url
        FROM anime
        WHERE deleted = FALSE
          AND (normalizado LIKE %(q)s OR title_english ILIKE %(raw)s OR title_japanese ILIKE %(raw)s)
        ORDER BY (normalizado LIKE %(prefix)s) DESC, title
        LIMIT %(limit)s
        """,
        {"q": f"%{termo}%", "prefix": f"{termo}%", "raw": f"%{(query or '').strip()}%",
         "limit": max(1, min(int(limit), 30))},
    )
    out = []
    for r in rows:
        bits = [r.get("title_english") if r.get("title_english") != r["title"] else None, r.get("season")]
        out.append({
            "id": r["id"], "label": r["title"], "sublabel": " · ".join(b for b in bits if b) or None,
            "cover_url": r.get("poster_url"), "deep_link": f"/marin/anime/{r['id']}",
        })
    return out
