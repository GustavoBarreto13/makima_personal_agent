"""Tools ADK da Mai Sakurajima — séries de TV (fatia 022).

Camada de lógica: cada função é uma tool Google ADK que pode ser chamada
diretamente pelo agente Mai ou pelos endpoints REST (/api/series/*).

Padrão de retorno: sempre dict {"status": "ok"|"error", ...}.
Nunca lançam exceções para o chamador — erros são capturados e retornados
como {"status": "error", "message": "..."}.

Usage:
    from agents.mai.tools import add_series, log_watch, get_stats
    result = add_series(tmdb_id=1396)   # {"status": "ok", "series_id": "..."}
"""

import os
import re
import unicodedata
import uuid
import logging
from datetime import date, datetime
from typing import Optional
from zoneinfo import ZoneInfo

# Helpers compartilhados do projeto — mesma conexão PostgreSQL de todos os agentes
from agents.db import get_conn, run_select, run_dml

# Regra única de "já saiu?", calculada pela data de estreia
from agents.mai.airing import aired_sql, airing_status_sql

# Cliente TMDB para busca e enriquecimento de metadados
from agents.mai import metadata as tmdb

# ─── Logger ────────────────────────────────────────────────────────────────

logger = logging.getLogger(__name__)

# Colunas de um episódio para as telas. A lista é explícita porque `airing_status` sai calculado pela data, e não da
# coluna gravada, que envelhece (ver agents/mai/airing.py).
_EPISODE_COLS = f"""e.id, e.series_id, e.season_number, e.episode_number, e.title, e.air_date, e.overview, e.still_url,
    {airing_status_sql("e")} AS airing_status, e.watched, e.watched_date"""

# ─── Helpers internos ──────────────────────────────────────────────────────

def _today_sp() -> date:
    """"Hoje" no fuso do usuário (America/Sao_Paulo) — `date.today()` seria o UTC do servidor."""
    return datetime.now(ZoneInfo("America/Sao_Paulo")).date()


def _ok(**kwargs) -> dict:
    """Monta resposta de sucesso com status='ok' + campos extras.

    Example:
        >>> _ok(series_id="abc")
        {'status': 'ok', 'series_id': 'abc'}
    """
    return {"status": "ok", **kwargs}


def _touch_calendar() -> None:
    """Reconcilia o calendário-espelho "Mai — Séries" no Google (spec 069).

    Best-effort, debounced e fora do caminho crítico — lazy import + try/except,
    mesmo padrão de `gcal_sync.push_task`. Chamado no fim das mutações que
    produzem item de calendário (sessões, marcos de série, cache de episódios).
    """
    try:
        from agents.kaguya import gcal_mirror as _gm
        _gm.mark_dirty("mai")
    except Exception:
        pass


def _push_note(series_id: str) -> None:
    """Refletir anotações e texto das sessões da série na nota do Caderno (spec 080, fatia 3b). Best-effort."""
    try:
        from agents.mai.notes_bridge import push_series
        push_series(series_id)
    except Exception:
        pass


def _err(message: str) -> dict:
    """Monta resposta de erro com status='error' + mensagem.

    Example:
        >>> _err("Série não encontrada")
        {'status': 'error', 'message': 'Série não encontrada'}
    """
    return {"status": "error", "message": message}


def _norm(text: str) -> str:
    """Normaliza texto para fuzzy match: minúsculas + sem acentos.

    Usado para popular a coluna `normalizado` e para buscas locais no banco.

    Args:
        text: Qualquer string (título de série, por exemplo).

    Returns:
        String em minúsculas sem caracteres acentuados.

    Example:
        >>> _norm("Olá Mundo!")
        'ola mundo!'
    """
    # Decompõe os caracteres acentuados (ex.: 'é' → 'e' + acento) e filtra os acentos
    return "".join(
        c for c in unicodedata.normalize("NFD", text.lower())
        if unicodedata.category(c) != "Mn"
    )


# Passos válidos de nota: 0.5, 1.0, 1.5, …, 5.0 (10 valores)
_VALID_RATINGS = {i / 2 for i in range(1, 11)}


def _validate_rating(rating: float) -> Optional[str]:
    """Valida se a nota está no intervalo 0.5–5.0 em passos de 0.5.

    Args:
        rating: Valor numérico da nota a validar.

    Returns:
        Mensagem de erro se inválida, None se válida.
    """
    if not (0.5 <= float(rating) <= 5.0):
        return "Nota deve estar entre 0.5 e 5.0"
    if round(float(rating) * 2) / 2 != float(rating):
        return "Nota deve ser múltiplo de 0.5 (ex.: 3.5, 4.0)"
    return None


# ─── Contagem de episódios vistos ───────────────────────────────────────────

# Episódios que o diário de uma rodada cobre, sem repetir: registrar o mesmo episódio duas vezes conta um só. Sessão sem
# número de episódio ("vi 3 episódios") entra pela quantidade, porque não há como saber quais foram.
_LOGGED_SQL = """
    (SELECT COUNT(*) FROM (
        SELECT DISTINCT l.season_number, n FROM series_watch_logs l, generate_series(l.ep_start, COALESCE(l.ep_end, l.ep_start)) n
        WHERE l.series_id = %(id)s AND l.cycle = %(c)s AND l.season_number IS NOT NULL) d)
    + (SELECT COALESCE(SUM(l.episodes_count), 0) FROM series_watch_logs l
       WHERE l.series_id = %(id)s AND l.cycle = %(c)s AND (l.season_number IS NULL OR l.ep_start IS NULL))
"""


def _first_seen(cur, series_id: str) -> dict:
    """Medir o que se sabe da primeira vez que a série foi vista, para comparar antes e depois de mexer no diário.

    Especiais (temporada 0) ficam de fora: o total de episódios da série também não os conta.

    Args:
        cur: Cursor da transação.
        series_id: UUID da série.

    Returns:
        dict com `marked` (episódios marcados), `extra` (vistos que não têm caixinha: fora do catálogo de episódios ou
        sem número), `summed` (soma simples do diário) e `exact` (True quando as caixinhas cobrem o diário inteiro).
    """
    cur.execute(
        """
        WITH logs AS (
            SELECT * FROM series_watch_logs WHERE series_id = %(id)s AND cycle = 1 AND COALESCE(season_number, 1) > 0
        ), covered AS (
            -- Cada episódio citado no diário, uma vez só, com a caixinha dele (vazia se não está no catálogo).
            SELECT DISTINCT l.season_number, n, e.id AS box, COALESCE(e.watched, FALSE) AS watched
            FROM logs l CROSS JOIN generate_series(l.ep_start, COALESCE(l.ep_end, l.ep_start)) n
            LEFT JOIN series_episodes e ON e.series_id = %(id)s AND e.season_number = l.season_number AND e.episode_number = n
            WHERE l.season_number IS NOT NULL
        ), loose AS (
            SELECT COALESCE(SUM(episodes_count), 0) AS n FROM logs WHERE season_number IS NULL OR ep_start IS NULL
        )
        SELECT (SELECT COUNT(*) FROM series_episodes WHERE series_id = %(id)s AND watched)::int,
               ((SELECT COUNT(*) FROM covered WHERE box IS NULL) + (SELECT n FROM loose))::int,
               (SELECT COALESCE(SUM(episodes_count), 0) FROM series_watch_logs WHERE series_id = %(id)s AND cycle = 1)::int,
               (SELECT n FROM loose) = 0 AND NOT EXISTS (SELECT 1 FROM covered WHERE NOT watched)
        """, {"id": series_id})
    marked, extra, summed, exact = cur.fetchone()
    return {"marked": marked, "extra": extra, "summed": summed, "exact": exact}


def _settle_first(cur, series_id: str, before: dict) -> None:
    """Acertar `episodes_watched` da primeira vez depois de gravar, corrigir ou apagar uma sessão.

    Quando as caixinhas contam a história toda, vale o número de caixinhas marcadas, e uma contagem dobrada antiga se
    corrige sozinha. Senão (série sem lista de episódios, sessão sem número, ou progresso que já existia sem caixinha),
    soma só o que esta mudança trouxe de novo, para não perder o que já estava contado.

    Args:
        cur: Cursor da transação.
        series_id: UUID da série.
        before: O que `_first_seen` mediu antes da mudança.
    """
    after = _first_seen(cur, series_id)
    cur.execute(
        """
        UPDATE series SET
            episodes_watched = CASE
                -- `known` é o máximo que marcas e diário explicam; acima disso o progresso veio de outro lugar.
                WHEN %(exact)s AND episodes_watched <= %(known)s THEN %(marked)s
                ELSE GREATEST(%(marked)s, episodes_watched + %(new)s) END,
            updated_at = clock_timestamp()
        WHERE id = %(id)s
        """,
        {"id": series_id, "exact": after["exact"], "marked": after["marked"], "known": before["marked"] + before["summed"],
         "new": after["marked"] + after["extra"] - before["marked"] - before["extra"]})


def _next_cycle(series_id: str, current_cycle: int) -> int:
    """Escolher o número da próxima rodada: maior que qualquer um já usado, no diário ou nas caixinhas.

    Repetir um número misturaria o histórico de uma reassistida antiga com a nova.

    Args:
        series_id: UUID da série.
        current_cycle: Rodada guardada na série.

    Returns:
        Número da rodada nova (2 para a primeira reassistida).
    """
    rows = run_select(
        """
        SELECT GREATEST(
            COALESCE((SELECT MAX(cycle) FROM series_watch_logs WHERE series_id = %s), 1),
            COALESCE((SELECT MAX(cycle) FROM series_episode_watches WHERE series_id = %s), 1)
        ) AS mc
        """,
        (series_id, series_id),
    )
    return max(current_cycle, int((rows[0]["mc"] if rows else 1) or 1)) + 1


# ─── Tools ──────────────────────────────────────────────────────────────────


def search_series(query: str) -> dict:
    """Buscar séries no TMDB por texto livre (sem gravar no banco).

    Retorna os resultados do TMDB enriquecidos com flag `in_catalog` para
    indicar se a série já foi adicionada pelo usuário.

    Args:
        query: Nome ou trecho do título (ex.: 'Breaking Bad', 'Dark').

    Returns:
        dict com status='ok' e lista 'results' de até 20 séries TMDB.
        Cada item: tmdb_id, title, title_original, first_air_date, overview,
        poster_url, in_catalog (bool), catalog_id (str|None).
    """
    if not query or not query.strip():
        return _err("Informe um nome de série para buscar")

    try:
        tmdb_results = tmdb.search_tv(query.strip())
    except Exception as exc:
        return _err(f"Erro ao consultar TMDB: {exc}")

    if not tmdb_results:
        return _ok(results=[])

    # Verifica quais tmdb_ids já estão no catálogo do usuário
    tmdb_ids = [r["tmdb_id"] for r in tmdb_results if r.get("tmdb_id")]
    existing: dict = {}
    if tmdb_ids:
        rows = run_select(
            "SELECT id, tmdb_id FROM series WHERE tmdb_id = ANY(%s) AND deleted = FALSE",
            (tmdb_ids,),
        )
        existing = {row["tmdb_id"]: row["id"] for row in rows}

    results = []
    for r in tmdb_results:
        tid = r.get("tmdb_id")
        results.append({
            **r,
            "in_catalog":  tid in existing,
            "catalog_id":  existing.get(tid),
        })

    return _ok(results=results)


def add_series(
    tmdb_id: Optional[int] = None,
    title: Optional[str] = None,
    status: str = "quero_assistir",
) -> dict:
    """Adicionar série ao catálogo, enriquecendo metadados via TMDB.

    Se tmdb_id for fornecido, busca os metadados completos no TMDB.
    Caso contrário, cria entrada manual com o título informado.
    Deduplicação por tmdb_id: se já existir no catálogo, retorna o ID existente; se tinha sido
    removida, traz de volta a mesma série com diário, episódios vistos, nota e situação de antes.

    Args:
        tmdb_id: ID do show no TMDB (opcional — pode ser None para entrada manual).
        title: Título manual (obrigatório quando tmdb_id=None).
        status: Status inicial. Valores: quero_assistir, assistindo, concluida,
                pausada, abandonada. Default: 'quero_assistir'.

    Returns:
        dict com status='ok', series_id e title da série adicionada. Traz already_exists=True
        quando ela já estava no catálogo e restored=True quando voltou da lixeira com o histórico;
        nos dois casos o `status` pedido é ignorado, para não apagar a situação guardada.
    """
    valid_statuses = {"quero_assistir", "assistindo", "concluida", "pausada", "abandonada"}
    if status not in valid_statuses:
        return _err(f"Status inválido: '{status}'. Use: {', '.join(valid_statuses)}")

    if tmdb_id is None and not title:
        return _err("Informe tmdb_id ou title para adicionar a série")

    # ── Se tem tmdb_id, verifica se já existe no catálogo ─────────────────
    if tmdb_id:
        # As removidas entram na busca: o banco aceita uma linha só por tmdb_id, contando as apagadas.
        # Procurar só as ativas fazia o INSERT lá embaixo falhar.
        existing = run_select(
            "SELECT id, title, deleted FROM series WHERE tmdb_id = %s",
            (tmdb_id,),
        )
        if existing and existing[0].get("deleted"):
            # Trazer de volta a mesma linha devolve todo o histórico, que nunca saiu do banco.
            back = restore_series(existing[0]["id"])
            return {**back, "restored": True} if back["status"] == "ok" else back
        if existing:
            return _ok(
                series_id=existing[0]["id"],
                title=existing[0]["title"],
                already_exists=True,
            )

    # ── Busca metadados no TMDB ────────────────────────────────────────────
    meta: dict = {}
    if tmdb_id:
        try:
            meta = tmdb.get_show(tmdb_id) or {}
        except Exception as exc:
            # Falha no TMDB não impede a inserção — cria com dados mínimos
            logger.warning("TMDB indisponível ao adicionar série %s: %s", tmdb_id, exc)

    # Título de exibição: TMDB (pt-BR) → parâmetro title → fallback
    display_title = meta.get("title") or title or "Série sem título"

    # ── Insere no banco ────────────────────────────────────────────────────
    series_id = str(uuid.uuid4())
    run_dml(
        """
        INSERT INTO series (
            id, tmdb_id, imdb_id, title, title_original, normalizado,
            first_air_date, last_air_date, series_status, network,
            seasons_count, episodes_count, status,
            poster_url, backdrop_url, overview, genres, source
        ) VALUES (
            %s, %s, %s, %s, %s, %s,
            %s, %s, %s, %s,
            %s, %s, %s,
            %s, %s, %s, %s, %s
        )
        """,
        (
            series_id,
            tmdb_id,
            meta.get("imdb_id"),
            display_title,
            meta.get("title_original"),
            _norm(display_title),
            meta.get("first_air_date"),
            meta.get("last_air_date"),
            meta.get("series_status"),
            meta.get("network"),
            meta.get("seasons_count"),
            meta.get("episodes_count"),
            status,
            meta.get("poster_url"),
            meta.get("backdrop_url"),
            meta.get("overview"),
            # Converte lista de gêneros para array PostgreSQL
            meta.get("genres") or [],
            "tmdb_sync" if tmdb_id else "manual",
        ),
    )

    # ── Sincroniza temporadas + episódios automaticamente ─────────────────
    # Evita que o usuário precise apertar "Sync" para ver os episódios logo após
    # adicionar a série. Falha silenciosa: se o TMDB estiver indisponível, a série
    # já está salva e o usuário pode sincronizar manualmente depois.
    seasons_count = meta.get("seasons_count") or 0
    if tmdb_id and seasons_count > 0:
        try:
            with get_conn() as conn:
                tmdb.sync_seasons(conn, series_id, tmdb_id, seasons_count)
                conn.commit()
        except Exception as exc:
            logger.warning(
                "Sync automático de temporadas falhou ao adicionar série %s (tmdb_id=%s): %s",
                series_id, tmdb_id, exc,
            )

    _touch_calendar()
    return _ok(series_id=series_id, title=display_title)


def log_watch(
    series_id: str,
    watched_date: Optional[str] = None,
    season_number: Optional[int] = None,
    ep_start: Optional[int] = None,
    ep_end: Optional[int] = None,
    episodes_count: Optional[int] = None,
    rating: Optional[float] = None,
    review: Optional[str] = None,
    rewatch: Optional[bool] = None,
) -> dict:
    """Registrar uma sessão de episódios assistidos (suporta rewatches por rodada).

    Cria uma entrada em `series_watch_logs`, atualiza `episodes_watched` na rodada ativa
    e marca episódios individuais (em `series_episodes` na 1ª assistida ou em
    `series_episode_watches` durante rewatch). Fora de uma reassistida ativa a sessão é sempre
    da 1ª vez (rodada 1), mesmo que a série já tenha sido reassistida antes: é o caso da
    temporada nova. Episódio já contado não conta de novo.
    """
    rows = run_select(
        """
        SELECT id, title, status, episodes_count, episodes_watched,
               is_rewatching, rewatch_count, current_cycle
        FROM series
        WHERE id = %s AND deleted = FALSE
        """,
        (series_id,),
    )
    if not rows:
        return _err(f"Série '{series_id}' não encontrada no catálogo")

    srow = rows[0]
    series_title = srow["title"]
    series_status = srow["status"]
    already_rewatching = bool(srow.get("is_rewatching") or False)
    current_cycle = int(srow.get("current_cycle") or 1)
    total_eps = srow.get("episodes_count")

    if rating is not None:
        err = _validate_rating(rating)
        if err:
            return _err(err)

    log_date = watched_date or _today_sp().isoformat()
    try:
        date.fromisoformat(log_date)
    except ValueError:
        return _err(f"Data inválida: '{log_date}'. Use formato YYYY-MM-DD")

    if episodes_count is None and ep_start is not None:
        ep_end_calc = ep_end if ep_end is not None else ep_start
        episodes_count = max(1, ep_end_calc - ep_start + 1)

    # ── Determina rodada (1ª assistida vs rewatch) ─────────────────────────
    starting_new_cycle = False
    if already_rewatching:
        target_cycle = current_cycle
        is_rewatch_log = True
    elif series_status == "concluida" and rewatch is not False:
        starting_new_cycle = True
        target_cycle = _next_cycle(series_id, current_cycle)
        is_rewatch_log = True
    else:
        # `current_cycle` continua em 2 ou mais depois que uma reassistida termina, e por isso não serve para decidir
        # aqui: sem reassistida ativa, o que se vê é inédito e vai para as caixinhas da 1ª vez, que é onde as telas leem.
        target_cycle = 1
        is_rewatch_log = False

    if starting_new_cycle:
        run_dml(
            """
            UPDATE series
            SET is_rewatching = TRUE,
                current_cycle = %s,
                episodes_watched = 0,
                updated_at = NOW()
            WHERE id = %s
            """,
            (target_cycle, series_id),
        )

    # Retrato de antes, para somar depois só o que esta sessão trouxer de novo.
    seen_before: dict = {}
    if not is_rewatch_log:
        with get_conn() as conn, conn.cursor() as cur:
            seen_before = _first_seen(cur, series_id)

    # ── Insere o log ───────────────────────────────────────────────────────
    log_id = str(uuid.uuid4())
    run_dml(
        """
        INSERT INTO series_watch_logs (
            id, series_id, series_title, watched_date,
            season_number, ep_start, ep_end, episodes_count,
            rating, review, cycle, is_rewatch, source
        ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, 'manual')
        """,
        (
            log_id, series_id, series_title, log_date,
            season_number, ep_start, ep_end, episodes_count,
            rating, review, target_cycle, is_rewatch_log,
        ),
    )

    # ── Marca episódios individuais conforme a rodada ──────────────────────
    if season_number is not None and ep_start is not None:
        ep_end_mark = ep_end if ep_end is not None else ep_start
        if is_rewatch_log:
            run_dml(
                """
                INSERT INTO series_episode_watches (series_id, cycle, season_number, episode_number, watched_date)
                SELECT %s, %s, %s, generate_series(%s, %s), %s::date
                ON CONFLICT (series_id, cycle, season_number, episode_number)
                DO UPDATE SET watched_date = EXCLUDED.watched_date
                """,
                (series_id, target_cycle, season_number, ep_start, ep_end_mark, log_date),
            )
        else:
            run_dml(
                """
                UPDATE series_episodes
                SET watched = TRUE, watched_date = %s
                WHERE series_id = %s
                  AND season_number = %s
                  AND episode_number BETWEEN %s AND %s
                """,
                (log_date, series_id, season_number, ep_start, ep_end_mark),
            )

    # ── Atualiza episodes_watched e verifica conclusão de rewatch ──────────
    rewatch_completed = False
    if is_rewatch_log:
        new_watched = _recompute_rewatch_watched(series_id, target_cycle)
        rewatch_completed = _maybe_complete_rewatch(series_id, new_watched, total_eps, log_date)
    else:
        # Nunca `+ episodes_count`: um episódio já marcado (ou já registrado) contaria duas vezes.
        with get_conn() as conn, conn.cursor() as cur:
            _settle_first(cur, series_id, seen_before)

    # ── Atualiza status para 'assistindo' se ainda for 'quero_assistir' ──
    if not is_rewatch_log and series_status == "quero_assistir":
        run_dml(
            "UPDATE series SET status = 'assistindo', date_started = %s, updated_at = NOW() WHERE id = %s",
            (log_date, series_id),
        )

    _push_note(series_id)
    _touch_calendar()
    return _ok(
        log_id=log_id,
        episodes_count=episodes_count or 0,
        series_title=series_title,
        cycle=target_cycle,
        is_rewatch=is_rewatch_log,
        rewatch_completed=rewatch_completed,
    )


def start_rewatch(series_id: str) -> dict:
    """Iniciar uma nova rodada de rewatch para uma série já concluída.

    Mantém `status='concluida'`, liga `is_rewatching=TRUE`, avança `current_cycle`
    e zera `episodes_watched` para acompanhar a nova rodada sem apagar `series_episodes.watched`.
    """
    rows = run_select(
        "SELECT id, title, status, is_rewatching, current_cycle FROM series WHERE id = %s AND deleted = FALSE",
        (series_id,),
    )
    if not rows:
        return _err(f"Série '{series_id}' não encontrada")
    s = rows[0]
    if s.get("is_rewatching"):
        return _err(f"'{s['title']}' já está em rewatch")
    if s.get("status") != "concluida":
        return _err(f"Só é possível iniciar rewatch de séries concluídas ('{s['title']}' está como '{s.get('status')}')")

    current_cycle = int(s.get("current_cycle") or 1)
    new_cycle = _next_cycle(series_id, current_cycle)

    # Zera só o contador da rodada; series_episodes.watched (1ª vez) fica intacto.
    run_dml(
        """
        UPDATE series
        SET is_rewatching = TRUE,
            current_cycle = %s,
            episodes_watched = 0,
            updated_at = NOW()
        WHERE id = %s
        """,
        (new_cycle, series_id),
    )
    _touch_calendar()
    return _ok(
        series_id=series_id,
        current_cycle=new_cycle,
        is_rewatching=True,
        message=f"Rewatch de '{s['title']}' iniciado ({new_cycle}ª vez)!",
    )


def cancel_rewatch(series_id: str) -> dict:
    """Cancelar um rewatch em andamento sem incrementar `rewatch_count` nem apagar sessões."""
    rows = run_select(
        "SELECT id, title, is_rewatching, episodes_count FROM series WHERE id = %s AND deleted = FALSE",
        (series_id,),
    )
    if not rows:
        return _err(f"Série '{series_id}' não encontrada")
    s = rows[0]
    if not s.get("is_rewatching"):
        return _err(f"'{s['title']}' não está em rewatch")

    run_dml(
        """
        UPDATE series
        SET is_rewatching = FALSE,
            episodes_watched = COALESCE(
                NULLIF((SELECT COUNT(*) FROM series_episodes WHERE series_id = %s AND watched = TRUE), 0),
                episodes_count,
                0
            ),
            updated_at = NOW()
        WHERE id = %s
        """,
        (series_id, series_id),
    )
    restored = run_select("SELECT episodes_watched FROM series WHERE id = %s", (series_id,))
    eps = int(restored[0]["episodes_watched"]) if restored else 0
    _touch_calendar()
    return _ok(
        series_id=series_id,
        is_rewatching=False,
        episodes_watched=eps,
        message=f"Rewatch de '{s['title']}' cancelado. As sessões já registradas foram preservadas.",
    )


def update_status(series_id: str, status: str) -> dict:
    """Alterar o status de uma série no catálogo.

    Args:
        series_id: UUID da série.
        status: Novo status. Valores: quero_assistir, assistindo, concluida,
                pausada, abandonada.

    Returns:
        dict com status='ok' e o novo status aplicado.
    """
    valid = {"quero_assistir", "assistindo", "concluida", "pausada", "abandonada"}
    if status not in valid:
        return _err(f"Status inválido. Use: {', '.join(sorted(valid))}")

    rows = run_select(
        "SELECT id FROM series WHERE id = %s AND deleted = FALSE", (series_id,)
    )
    if not rows:
        return _err(f"Série '{series_id}' não encontrada")

    # O dia em que foi concluída ou largada vale para as estatísticas do ano (no fuso de São Paulo, UTC-3).
    # Voltar a uma série largada limpa a data; largar de novo não muda o primeiro dia.
    run_dml(
        """
        UPDATE series
        SET status = %(st)s,
            date_finished  = CASE WHEN %(st)s = 'concluida' THEN (NOW() AT TIME ZONE 'America/Sao_Paulo')::DATE ELSE date_finished END,
            date_abandoned = CASE WHEN %(st)s = 'abandonada' THEN COALESCE(date_abandoned, (NOW() AT TIME ZONE 'America/Sao_Paulo')::DATE) END,
            updated_at = NOW()
        WHERE id = %(id)s
        """,
        {"st": status, "id": series_id},
    )

    _touch_calendar()
    return _ok(series_id=series_id, new_status=status)


def rate_series(series_id: str, rating: Optional[float]) -> dict:
    """Avaliar uma série (nota 0.5–5.0) ou remover avaliação.

    Args:
        series_id: UUID da série.
        rating: Nota entre 0.5 e 5.0 em passos de 0.5. Passar None remove a nota.

    Returns:
        dict com status='ok' e a nota aplicada.
    """
    rows = run_select(
        "SELECT id FROM series WHERE id = %s AND deleted = FALSE", (series_id,)
    )
    if not rows:
        return _err(f"Série '{series_id}' não encontrada")

    if rating is not None:
        err = _validate_rating(rating)
        if err:
            return _err(err)

    run_dml(
        """
        UPDATE series
        SET rating = %s, rating_source = %s, updated_at = NOW()
        WHERE id = %s
        """,
        (rating, "own" if rating is not None else None, series_id),
    )

    return _ok(series_id=series_id, rating=rating)


def set_notes(series_id: str, notes: str) -> dict:
    """Salvar anotações livres do usuário sobre uma série.

    Diferente do `review` de watch_logs (por sessão), estas notas são
    atemporais e descrevem a série como um todo.

    Args:
        series_id: UUID da série.
        notes: Texto livre de anotações (pode estar vazio para apagar).

    Returns:
        dict com status='ok'.
    """
    rows = run_select(
        "SELECT id FROM series WHERE id = %s AND deleted = FALSE", (series_id,)
    )
    if not rows:
        return _err(f"Série '{series_id}' não encontrada")

    run_dml(
        "UPDATE series SET notes = %s, updated_at = NOW() WHERE id = %s",
        (notes or None, series_id),
    )
    _push_note(series_id)
    return _ok(series_id=series_id)


def list_series(
    status: Optional[str] = None,
    genre: Optional[str] = None,
    limit: int = 100,
) -> dict:
    """Listar séries do catálogo com filtros opcionais.

    Args:
        status: Filtra por status ('assistindo', 'quero_assistir', etc.).
                None = todos os status.
        genre: Filtra por gênero (ex.: 'Drama'). None = todos.
        limit: Número máximo de resultados. Default: 100.

    Returns:
        dict com status='ok', lista 'series' e 'total'.
    """
    # Constrói a query com filtros dinâmicos
    conditions = ["deleted = FALSE"]
    params: list = []

    if status:
        conditions.append("status = %s")
        params.append(status)

    if genre:
        # `genres` é um array TEXT[] — ANY busca dentro do array
        conditions.append("%s = ANY(genres)")
        params.append(genre)

    where = " AND ".join(conditions)
    params.append(min(limit, 500))  # Limita a 500 para evitar resposta gigante

    rows = run_select(
        f"""
        SELECT id, tmdb_id, title, title_original, first_air_date, last_air_date,
               series_status, network, seasons_count, episodes_count, episodes_watched,
               status, rating, poster_url, genres, tags, notes, date_started,
               date_finished, is_rewatching, rewatch_count, current_cycle, rewatch_dates,
               created_at, updated_at, next_season, next_episode, next_title
        FROM series s
        -- Próximo episódio já lançado e não visto na rodada atual (especiais, temporada 0, ficam de fora).
        LEFT JOIN LATERAL (
            SELECT e.season_number AS next_season, e.episode_number AS next_episode, e.title AS next_title
            FROM series_episodes e
            WHERE e.series_id = s.id AND e.season_number > 0 AND {aired_sql('e')}
              AND CASE WHEN s.is_rewatching
                       THEN NOT EXISTS (SELECT 1 FROM series_episode_watches w
                                        WHERE w.series_id = s.id AND w.cycle = s.current_cycle
                                          AND w.season_number = e.season_number AND w.episode_number = e.episode_number)
                       ELSE NOT e.watched END
            ORDER BY e.season_number, e.episode_number LIMIT 1
        ) n ON TRUE
        WHERE {where}
        ORDER BY updated_at DESC
        LIMIT %s
        """,
        params,
    )

    return _ok(series=[dict(r) for r in rows], total=len(rows))


def get_series_detail(series_id: str) -> dict:
    """Retornar detalhe completo de uma série: metadados + temporadas + próximo ep + logs.

    Args:
        series_id: UUID da série.

    Returns:
        dict com status='ok', 'series', 'seasons' (com watched_count),
        'next_episode' (nullable) e 'recent_logs' (últimas 10 sessões).
    """
    # ── Série ──────────────────────────────────────────────────────────────
    rows = run_select(
        "SELECT * FROM series WHERE id = %s AND deleted = FALSE", (series_id,)
    )
    if not rows:
        return _err(f"Série '{series_id}' não encontrada")

    series = dict(rows[0])

    # Converte tipos não-serializáveis para str
    for field in ("first_air_date", "last_air_date", "date_started", "date_finished", "date_abandoned"):
        if series.get(field):
            series[field] = str(series[field])
    if isinstance(series.get("rewatch_dates"), list):
        series["rewatch_dates"] = [str(d) for d in series["rewatch_dates"]]
    if series.get("created_at"):
        series["created_at"] = series["created_at"].isoformat()
    if series.get("updated_at"):
        series["updated_at"] = series["updated_at"].isoformat()

    is_rw = bool(series.get("is_rewatching") or False)
    cycle = int(series.get("current_cycle") or 1)

    # ── Temporadas com watched_count (na rodada ativa em caso de rewatch) ──
    if is_rw:
        season_rows = run_select(
            """
            SELECT s.*,
                   COUNT(w.episode_number) AS watched_count
            FROM seasons s
            LEFT JOIN series_episode_watches w
              ON w.series_id = s.series_id
             AND w.cycle = %s
             AND w.season_number = s.season_number
            WHERE s.series_id = %s
            GROUP BY s.id
            ORDER BY s.season_number
            """,
            (cycle, series_id),
        )
    else:
        season_rows = run_select(
            """
            SELECT s.*,
                   COUNT(e.id) FILTER (WHERE e.watched = TRUE) AS watched_count
            FROM seasons s
            LEFT JOIN series_episodes e ON e.series_id = s.series_id
                                AND e.season_number = s.season_number
            WHERE s.series_id = %s
            GROUP BY s.id
            ORDER BY s.season_number
            """,
            (series_id,),
        )
    seasons = []
    for r in season_rows:
        s = dict(r)
        if s.get("air_date"):
            s["air_date"] = str(s["air_date"])
        seasons.append(s)

    # ── Próximo episódio não assistido (na rodada ativa em caso de rewatch) ─
    if is_rw:
        next_ep_rows = run_select(
            f"""
            SELECT {_EPISODE_COLS}
            FROM series_episodes e
            LEFT JOIN series_episode_watches w
              ON w.series_id = e.series_id
             AND w.cycle = %s
             AND w.season_number = e.season_number
             AND w.episode_number = e.episode_number
            WHERE e.series_id = %s AND w.episode_number IS NULL
            ORDER BY e.season_number, e.episode_number
            LIMIT 1
            """,
            (cycle, series_id),
        )
    else:
        next_ep_rows = run_select(
            f"""
            SELECT {_EPISODE_COLS} FROM series_episodes e
            WHERE e.series_id = %s AND e.watched = FALSE
            ORDER BY e.season_number, e.episode_number
            LIMIT 1
            """,
            (series_id,),
        )
    next_episode = None
    if next_ep_rows:
        ne = dict(next_ep_rows[0])
        if ne.get("air_date"):
            ne["air_date"] = str(ne["air_date"])
        if ne.get("watched_date"):
            ne["watched_date"] = str(ne["watched_date"])
        next_episode = ne

    # ── Logs recentes (10 últimas sessões) ────────────────────────────────
    log_rows = run_select(
        """
        SELECT * FROM series_watch_logs
        WHERE series_id = %s
        ORDER BY watched_date DESC, created_at DESC
        LIMIT 10
        """,
        (series_id,),
    )
    recent_logs = []
    for r in log_rows:
        log = dict(r)
        if log.get("watched_date"):
            log["watched_date"] = str(log["watched_date"])
        if log.get("created_at"):
            log["created_at"] = log["created_at"].isoformat()
        recent_logs.append(log)

    return _ok(
        series=series,
        seasons=seasons,
        next_episode=next_episode,
        recent_logs=recent_logs,
    )


def get_watchlist() -> dict:
    """Retornar séries com status 'quero_assistir'.

    Returns:
        dict com status='ok' e lista 'series' ordenada por data de adição (mais recente primeiro).
    """
    rows = run_select(
        """
        SELECT id, tmdb_id, title, title_original, first_air_date,
               series_status, network, genres, poster_url, overview, created_at
        FROM series
        WHERE status = 'quero_assistir' AND deleted = FALSE
        ORDER BY created_at DESC
        """,
        (),
    )
    result = []
    for r in rows:
        s = dict(r)
        if s.get("first_air_date"):
            s["first_air_date"] = str(s["first_air_date"])
        if s.get("created_at"):
            s["created_at"] = s["created_at"].isoformat()
        result.append(s)

    return _ok(series=result)


def get_currently_watching() -> dict:
    """Retornar séries em andamento: status 'assistindo' OU em rewatch (`is_rewatching=TRUE`).

    Returns:
        dict com status='ok' e lista 'series', cada item com campo 'next_episode'.
    """
    rows = run_select(
        """
        SELECT id, title, title_original, network, seasons_count, episodes_count,
               episodes_watched, status, rating, poster_url, date_started,
               is_rewatching, rewatch_count, current_cycle
        FROM series
        WHERE (status = 'assistindo' OR is_rewatching = TRUE) AND deleted = FALSE
        ORDER BY updated_at DESC
        """,
        (),
    )

    # Para cada série calculamos o "próximo episódio" (usado pela barra do app).
    result = []
    for r in rows:
        s = dict(r)
        if s.get("date_started"):
            s["date_started"] = str(s["date_started"])

        # Datas viram texto porque o JSON não serializa objetos date.
        if s.get("is_rewatching"):
            # Reassistida: próximo = primeiro episódio SEM linha em series_episode_watches
            # no ciclo atual (LEFT JOIN + IS NULL), pois o `watched` da tabela é da 1ª vez.
            ne_rows = run_select(
                f"""
                SELECT e.season_number, e.episode_number, e.title, e.air_date, e.still_url, {airing_status_sql("e")} AS airing_status
                FROM series_episodes e
                LEFT JOIN series_episode_watches w
                  ON w.series_id = e.series_id
                 AND w.cycle = %s
                 AND w.season_number = e.season_number
                 AND w.episode_number = e.episode_number
                WHERE e.series_id = %s AND w.episode_number IS NULL
                ORDER BY e.season_number, e.episode_number
                LIMIT 1
                """,
                (int(s.get("current_cycle") or 1), s["id"]),
            )
        else:
            # 1ª assistida: primeiro episódio ainda não marcado.
            ne_rows = run_select(
                f"""
                SELECT e.season_number, e.episode_number, e.title, e.air_date, e.still_url, {airing_status_sql("e")} AS airing_status
                FROM series_episodes e
                WHERE e.series_id = %s AND e.watched = FALSE
                ORDER BY e.season_number, e.episode_number
                LIMIT 1
                """,
                (s["id"],),
            )
        s["next_episode"] = None
        if ne_rows:
            ne = dict(ne_rows[0])
            if ne.get("air_date"):
                ne["air_date"] = str(ne["air_date"])
            s["next_episode"] = ne

        result.append(s)

    return _ok(series=result)


def get_diary(limit: int = 50) -> dict:
    """Retornar o diário de sessões em ordem cronológica inversa.

    Args:
        limit: Máximo de sessões retornadas. Default: 50.

    Returns:
        dict com status='ok' e lista 'logs' de watch_logs com metadados da série.
    """
    limit = min(max(1, limit), 1000)  # Garante range razoável

    rows = run_select(
        """
        SELECT wl.*,
               s.poster_url, s.status AS series_status
        FROM series_watch_logs wl
        JOIN series s ON s.id = wl.series_id
        WHERE s.deleted = FALSE
        ORDER BY wl.watched_date DESC, wl.created_at DESC
        LIMIT %s
        """,
        (limit,),
    )

    logs = []
    for r in rows:
        log = dict(r)
        if log.get("watched_date"):
            log["watched_date"] = str(log["watched_date"])
        if log.get("created_at"):
            log["created_at"] = log["created_at"].isoformat()
        logs.append(log)

    return _ok(logs=logs)


def get_upcoming() -> dict:
    """Retornar episódios futuros de séries com status 'assistindo'.

    Lista episódios com air_date >= hoje de séries que o usuário está
    assistindo, ordenados por data crescente.

    Returns:
        dict com status='ok' e lista 'upcoming' de episódios agendados.
    """
    rows = run_select(
        """
        SELECT e.series_id, s.title AS series_title, s.poster_url,
               e.season_number, e.episode_number, e.title,
               e.air_date, e.still_url
        FROM series_episodes e
        JOIN series s ON s.id = e.series_id
        WHERE s.status = 'assistindo'
          AND s.deleted = FALSE
          -- Só a data decide: o episódio de hoje já saiu e continua na lista até ser marcado.
          AND e.air_date >= (NOW() AT TIME ZONE 'America/Sao_Paulo')::DATE
          AND e.watched = FALSE
        ORDER BY e.air_date, s.title
        LIMIT 50
        """,
        (),
    )

    upcoming = []
    for r in rows:
        item = dict(r)
        if item.get("air_date"):
            item["air_date"] = str(item["air_date"])
        upcoming.append(item)

    return _ok(upcoming=upcoming)


def get_stats(year: Optional[int] = None) -> dict:
    """Retornar estatísticas anuais de séries assistidas.

    Args:
        year: Ano a consultar. Default: ano atual.

    Returns:
        dict com status='ok' e campos: total_series, total_episodes, total_hours,
        avg_rating, top_genres, top_networks, by_status, monthly (12 valores).
    """
    target_year = year or _today_sp().year

    # ── Total de séries com log no ano ───────────────────────────────────
    series_count = run_select(
        """
        SELECT COUNT(DISTINCT series_id) AS cnt
        FROM series_watch_logs
        WHERE EXTRACT(YEAR FROM watched_date) = %s
        """,
        (target_year,),
    )
    total_series = series_count[0]["cnt"] if series_count else 0

    # ── Total de episódios (soma dos episodes_count dos logs) ─────────────
    ep_count = run_select(
        """
        SELECT COALESCE(SUM(episodes_count), 0) AS cnt
        FROM series_watch_logs
        WHERE EXTRACT(YEAR FROM watched_date) = %s
        """,
        (target_year,),
    )
    total_episodes = ep_count[0]["cnt"] if ep_count else 0

    # ── Nota média das sessões com avaliação ──────────────────────────────
    avg_rows = run_select(
        """
        SELECT ROUND(AVG(rating)::numeric, 2) AS avg
        FROM series_watch_logs
        WHERE EXTRACT(YEAR FROM watched_date) = %s AND rating IS NOT NULL
        """,
        (target_year,),
    )
    avg_rating = float(avg_rows[0]["avg"]) if avg_rows and avg_rows[0]["avg"] else None

    # ── Top gêneros (das séries com log no ano) ────────────────────────────
    genre_rows = run_select(
        """
        SELECT g AS genre, COUNT(*) AS cnt
        FROM (
            SELECT DISTINCT wl.series_id
            FROM series_watch_logs wl
            WHERE EXTRACT(YEAR FROM wl.watched_date) = %s
        ) ld
        JOIN series s ON s.id = ld.series_id
        CROSS JOIN UNNEST(s.genres) AS g
        GROUP BY g
        ORDER BY cnt DESC
        LIMIT 5
        """,
        (target_year,),
    )
    top_genres = [{"genre": r["genre"], "count": r["cnt"]} for r in genre_rows]

    # ── Top networks (das séries com log no ano) ───────────────────────────
    net_rows = run_select(
        """
        SELECT s.network, COUNT(*) AS cnt
        FROM (
            SELECT DISTINCT wl.series_id
            FROM series_watch_logs wl
            WHERE EXTRACT(YEAR FROM wl.watched_date) = %s
        ) ld
        JOIN series s ON s.id = ld.series_id
        WHERE s.network IS NOT NULL
        GROUP BY s.network
        ORDER BY cnt DESC
        LIMIT 5
        """,
        (target_year,),
    )
    top_networks = [{"network": r["network"], "count": r["cnt"]} for r in net_rows]

    # ── Distribuição por status (no momento atual, não histórico) ──────────
    status_rows = run_select(
        "SELECT status, COUNT(*) AS cnt FROM series WHERE deleted = FALSE GROUP BY status",
        (),
    )
    by_status = {r["status"]: r["cnt"] for r in status_rows}

    # ── Episódios por mês (array de 12 valores) ────────────────────────────
    monthly_rows = run_select(
        """
        SELECT EXTRACT(MONTH FROM watched_date) AS month,
               COALESCE(SUM(episodes_count), 0) AS cnt
        FROM series_watch_logs
        WHERE EXTRACT(YEAR FROM watched_date) = %s
        GROUP BY month
        ORDER BY month
        """,
        (target_year,),
    )
    monthly_map = {int(r["month"]): int(r["cnt"]) for r in monthly_rows}
    # Preenche meses sem dados com 0 — sempre retorna 12 elementos (jan=índice 0)
    monthly = [monthly_map.get(m, 0) for m in range(1, 13)]

    # Estimativa de horas: ~50 minutos por episódio
    total_hours = round(int(total_episodes) * 50 / 60, 1)

    # ── Sessões por dia (heatmap) — contagem de logs por data no ano ──────────
    # Retorna somente os dias COM sessão; dias vazios são preenchidos em Python.
    daily_rows = run_select(
        """
        SELECT watched_date, COUNT(*) AS cnt
        FROM series_watch_logs
        WHERE EXTRACT(YEAR FROM watched_date) = %s
        GROUP BY watched_date
        ORDER BY watched_date
        """,
        (target_year,),
    )
    # Mapa data_iso → contagem (apenas os dias que têm sessão)
    daily_map = {str(r["watched_date"]): int(r["cnt"]) for r in daily_rows}

    # Gera array contíguo de 1º/jan até 31/dez (ou até hoje no ano corrente)
    from datetime import timedelta  # import local — evita poluir o topo do módulo
    start_date = date(target_year, 1, 1)
    end_date = min(date(target_year, 12, 31), _today_sp())
    daily: list[dict] = []
    cursor = start_date
    while cursor <= end_date:
        iso = str(cursor)
        daily.append({"date": iso, "count": daily_map.get(iso, 0)})
        cursor += timedelta(days=1)

    # ── Destaque do ano — série mais bem avaliada com logs no ano ────────────
    # Critério primário: rating DESC; critério secundário: episódios assistidos no ano DESC.
    highlight_rows = run_select(
        """
        SELECT s.id, s.title, s.poster_url, s.rating, s.network,
               COALESCE(SUM(wl.episodes_count), 0) AS episodes_year,
               COUNT(wl.id)                          AS sessions_year
        FROM series_watch_logs wl
        JOIN series s ON s.id = wl.series_id
        WHERE EXTRACT(YEAR FROM wl.watched_date) = %s
          AND s.deleted = FALSE
        GROUP BY s.id, s.title, s.poster_url, s.rating, s.network
        ORDER BY s.rating DESC NULLS LAST,
                 SUM(wl.episodes_count) DESC
        LIMIT 1
        """,
        (target_year,),
    )
    highlight = None
    if highlight_rows:
        r = highlight_rows[0]
        highlight = {
            "id":            r["id"],
            "title":         r["title"],
            "poster_url":    r["poster_url"],
            "rating":        float(r["rating"]) if r["rating"] is not None else None,
            "network":       r["network"],
            "episodes_year": int(r["episodes_year"]),
            "sessions_year": int(r["sessions_year"]),
        }

    rw_rows = run_select(
        """
        SELECT COUNT(*) AS cnt
        FROM series, UNNEST(rewatch_dates) AS d
        WHERE deleted = FALSE AND EXTRACT(YEAR FROM d) = %s
        """,
        (target_year,),
    )
    rewatches_completed = int(rw_rows[0]["cnt"]) if rw_rows else 0

    return _ok(
        year=target_year,
        total_series=int(total_series),
        total_episodes=int(total_episodes),
        total_hours=total_hours,
        avg_rating=avg_rating,
        top_genres=top_genres,
        top_networks=top_networks,
        by_status=by_status,
        monthly=monthly,
        daily=daily,
        highlight=highlight,
        rewatches_completed=rewatches_completed,
    )


def delete_series(series_id: str) -> dict:
    """Soft delete de uma série (marca deleted=TRUE, preserva watch_logs).

    Args:
        series_id: UUID da série.

    Returns:
        dict com status='ok' e o título da série removida.
    """
    rows = run_select(
        "SELECT title FROM series WHERE id = %s AND deleted = FALSE", (series_id,)
    )
    if not rows:
        return _err(f"Série '{series_id}' não encontrada ou já removida")

    title = rows[0]["title"]
    run_dml(
        "UPDATE series SET deleted = TRUE, updated_at = NOW() WHERE id = %s",
        (series_id,),
    )
    _touch_calendar()
    return _ok(series_id=series_id, title=title)


def restore_series(series_id: str) -> dict:
    """Desfazer a exclusão de uma série; o diário e os episódios nunca saíram do banco.

    Args:
        series_id: UUID da série excluída.

    Returns:
        dict com status='ok' e o título, ou erro se ela não estava excluída.
    """
    rows = run_select("SELECT title FROM series WHERE id = %s AND deleted = TRUE", (series_id,))
    if not rows:
        return _err("Série não encontrada entre as excluídas")
    run_dml("UPDATE series SET deleted = FALSE, updated_at = NOW() WHERE id = %s", (series_id,))
    _touch_calendar()
    return _ok(series_id=series_id, title=rows[0]["title"])


# ─── Favoritos (spec 106) ───────────────────────────────────────────────────

def get_favorites() -> dict:
    """Listar as séries favoritas do Início, na ordem escolhida.

    Returns:
        dict com 'favorites': id, title, poster_url, backdrop_url, status, rating, network e progresso.
    """
    return _ok(favorites=run_select(
        """
        SELECT s.id, s.title, s.poster_url, s.backdrop_url, s.status, s.rating, s.network,
               s.episodes_count, s.episodes_watched
        FROM series_favorites f JOIN series s ON s.id = f.series_id
        WHERE s.deleted = FALSE ORDER BY f.position
        """
    ))


def set_favorites(ids: list[str]) -> dict:
    """Trocar as séries favoritas (até 4), tudo ou nada.

    Args:
        ids: UUIDs na ordem desejada. Lista vazia tira todas.

    Returns:
        O mesmo de `get_favorites`, mais 'previous' com os ids de antes, para desfazer.
    """
    if len(ids) > 4:
        return _err("Escolha até 4 séries favoritas")
    if len(set(ids)) != len(ids):
        return _err("A mesma série não pode aparecer duas vezes")
    if ids and len(run_select("SELECT id FROM series WHERE id = ANY(%s) AND deleted = FALSE", (ids,))) != len(ids):
        return _err("Alguma dessas séries não está mais no catálogo")
    before = [r["id"] for r in get_favorites()["favorites"]]
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("DELETE FROM series_favorites")
            for position, series_id in enumerate(ids):
                cur.execute("INSERT INTO series_favorites (series_id, position) VALUES (%s, %s)", (series_id, position))
    return {**get_favorites(), "previous": before}


# ─── Sessões do diário (spec 106) ───────────────────────────────────────────

def _mark_session(cur, log: dict, on: bool) -> None:
    """Marcar ou desmarcar os episódios cobertos por uma sessão, na rodada dela.

    Ao desmarcar, ficam os episódios que outra sessão da mesma rodada também cobre e os marcados em outro dia (foram
    vistos por outro caminho, como a caixinha da temporada).

    Args:
        cur: Cursor da transação.
        log: Linha de `series_watch_logs`.
        on: True marca; False desmarca (chamar depois de tirar a sessão do diário).
    """
    if log["season_number"] is None or log["ep_start"] is None:
        return
    args = {"id": log["series_id"], "c": log["cycle"], "s": log["season_number"], "a": log["ep_start"],
            "b": log["ep_end"] if log["ep_end"] is not None else log["ep_start"], "d": log["watched_date"]}
    again = log["cycle"] > 1
    if on:
        cur.execute(
            """
            INSERT INTO series_episode_watches (series_id, cycle, season_number, episode_number, watched_date)
            SELECT %(id)s, %(c)s, %(s)s, generate_series(%(a)s, %(b)s), %(d)s
            ON CONFLICT (series_id, cycle, season_number, episode_number) DO UPDATE SET watched_date = EXCLUDED.watched_date
            """ if again else """
            UPDATE series_episodes SET watched = TRUE, watched_date = %(d)s
            WHERE series_id = %(id)s AND season_number = %(s)s AND episode_number BETWEEN %(a)s AND %(b)s
            """, args)
        return
    other = """
        AND e.watched_date IS NOT DISTINCT FROM %(d)s
        AND NOT EXISTS (SELECT 1 FROM series_watch_logs l WHERE l.series_id = e.series_id AND l.cycle = %(c)s
                        AND l.season_number = e.season_number
                        AND e.episode_number BETWEEN l.ep_start AND COALESCE(l.ep_end, l.ep_start))
    """
    where = "e.series_id = %(id)s AND e.season_number = %(s)s AND e.episode_number BETWEEN %(a)s AND %(b)s"
    if again:
        cur.execute(f"DELETE FROM series_episode_watches e WHERE {where} AND e.cycle = %(c)s {other}", args)
    else:
        cur.execute(f"UPDATE series_episodes e SET watched = FALSE, watched_date = NULL WHERE {where} {other}", args)


def _settle_progress(cur, log: dict, old_date, before: dict) -> None:
    """Recalcular progresso e início da série depois de mudar o diário.

    Só mexe no progresso da rodada em andamento: corrigir uma sessão da primeira vez não muda a reassistida de agora.
    Sem reassistida ativa, a rodada em andamento é a 1ª, mesmo que `current_cycle` guarde o número da última reassistida.

    Args:
        cur: Cursor da transação.
        log: Sessão mudada.
        old_date: Data que ela tinha antes.
        before: O que `_first_seen` mediu antes da mudança.
    """
    args = {"id": log["series_id"], "c": log["cycle"], "d": old_date}
    cur.execute("SELECT CASE WHEN is_rewatching THEN current_cycle ELSE 1 END FROM series WHERE id = %(id)s", args)
    if cur.fetchone()[0] == log["cycle"]:
        if log["cycle"] == 1:
            _settle_first(cur, log["series_id"], before)
        else:
            cur.execute(
                f"""
                UPDATE series SET episodes_watched = GREATEST(
                    (SELECT COUNT(*) FROM series_episode_watches WHERE series_id = %(id)s AND cycle = %(c)s), {_LOGGED_SQL})
                WHERE id = %(id)s
                """, args)
    cur.execute(
        """
        UPDATE series SET
            date_started = CASE WHEN %(c)s = 1 AND (date_started IS NULL OR date_started = %(d)s)
                THEN (SELECT MIN(watched_date) FROM series_watch_logs WHERE series_id = %(id)s AND cycle = 1) ELSE date_started END,
            updated_at = clock_timestamp()
        WHERE id = %(id)s
        """, args)


def _log_row(log_id: str) -> Optional[dict]:
    """Ler uma sessão do diário de uma série que ainda está no catálogo."""
    rows = run_select(
        "SELECT l.* FROM series_watch_logs l JOIN series s ON s.id = l.series_id WHERE l.id = %s AND s.deleted = FALSE", (log_id,))
    return dict(rows[0]) if rows else None


def update_log(log_id: str, changes: dict) -> dict:
    """Corrigir uma sessão do diário e recalcular o progresso da série.

    Args:
        log_id: UUID da sessão.
        changes: Só o que muda, entre watched_date, season_number, ep_start, ep_end, episodes_count, rating e review.

    Returns:
        dict com status='ok', 'log_id' e 'series_id'.
    """
    old = _log_row(log_id)
    if not old:
        return _err("Essa sessão não está mais no diário")
    allowed = ("watched_date", "season_number", "ep_start", "ep_end", "episodes_count", "rating", "review")
    new = {**old, **{k: v for k, v in changes.items() if k in allowed}}
    try:
        new["watched_date"] = date.fromisoformat(str(new["watched_date"]))
    except ValueError:
        return _err("Data inválida. Use AAAA-MM-DD")
    if new["rating"] is not None and (problem := _validate_rating(new["rating"])):
        return _err(problem)
    if new["ep_start"] is not None:
        last = new["ep_end"] if new["ep_end"] is not None else new["ep_start"]
        if new["ep_start"] < 1 or last < new["ep_start"]:
            return _err("O último episódio vem antes do primeiro")
        # O intervalo manda na quantidade, a não ser que a pessoa também a tenha escrito.
        if "episodes_count" not in changes:
            new["episodes_count"] = last - new["ep_start"] + 1
    with get_conn() as conn:
        with conn.cursor() as cur:
            before = _first_seen(cur, old["series_id"])
            cur.execute(
                "UPDATE series_watch_logs SET " + ", ".join(f"{k} = %({k})s" for k in allowed) + " WHERE id = %(id)s",
                {k: new[k] for k in (*allowed, "id")})
            _mark_session(cur, old, on=False)
            _mark_session(cur, new, on=True)
            _settle_progress(cur, new, old["watched_date"], before)
    _push_note(old["series_id"])
    _touch_calendar()
    return _ok(log_id=log_id, series_id=old["series_id"])


def delete_log(log_id: str) -> dict:
    """Tirar uma sessão do diário e recalcular o progresso da série.

    Args:
        log_id: UUID da sessão.

    Returns:
        dict com status='ok', 'log_id' e 'series_id'.
    """
    old = _log_row(log_id)
    if not old:
        return _err("Essa sessão não está mais no diário")
    with get_conn() as conn:
        with conn.cursor() as cur:
            before = _first_seen(cur, old["series_id"])
            cur.execute("DELETE FROM series_watch_logs WHERE id = %s", (log_id,))
            _mark_session(cur, old, on=False)
            _settle_progress(cur, old, old["watched_date"], before)
    _push_note(old["series_id"])
    _touch_calendar()
    return _ok(log_id=log_id, series_id=old["series_id"])


def sync_metadata(series_id: str) -> dict:
    """Sincronizar metadados TMDB de uma série (temporadas + episódios).

    Busca os dados atualizados no TMDB e aplica upserts com skip-logic
    incremental (episódios já finalizados no passado são ignorados).

    Args:
        series_id: UUID da série.

    Returns:
        dict com status='ok' e contadores: seasons_synced, episodes_upserted,
        episodes_skipped.
    """
    return _sync_metadata(series_id, touch=True)


def _sync_metadata(series_id: str, touch: bool) -> dict:
    """Fazer o trabalho de `sync_metadata`, dizendo se a série conta como mexida.

    Args:
        series_id: UUID da série.
        touch: False na atualização automática da madrugada. Ela não é uma ação da pessoa: mudar `updated_at` faria o
            Desfazer de uma ação anterior ser recusado e embaralharia a ordem de "Continuar".

    Returns:
        O mesmo de `sync_metadata`.
    """
    rows = run_select(
        "SELECT tmdb_id, title, seasons_count FROM series WHERE id = %s AND deleted = FALSE",
        (series_id,),
    )
    if not rows:
        return _err(f"Série '{series_id}' não encontrada")

    series = rows[0]
    tmdb_id = series["tmdb_id"]

    if not tmdb_id:
        return _err("Esta série não tem tmdb_id — não é possível sincronizar metadados")

    # Atualiza os campos do show principal no TMDB
    try:
        meta = tmdb.get_show(tmdb_id)
        if not meta:
            return _err(f"TMDB não encontrou o show com ID {tmdb_id}")
    except Exception as exc:
        return _err(f"Erro ao consultar TMDB: {exc}")

    # Atualiza campos atualizáveis da série
    run_dml(
        """
        UPDATE series SET
            title          = %s,
            title_original = %s,
            normalizado    = %s,
            last_air_date  = %s,
            series_status  = %s,
            network        = %s,
            seasons_count  = %s,
            episodes_count = %s,
            poster_url     = %s,
            backdrop_url   = %s,
            overview       = %s,
            genres         = %s,
            updated_at     = CASE WHEN %s THEN NOW() ELSE updated_at END
        WHERE id = %s
        """,
        (
            meta["title"],
            meta.get("title_original"),
            _norm(meta["title"]),
            meta.get("last_air_date"),
            meta.get("series_status"),
            meta.get("network"),
            meta.get("seasons_count"),
            meta.get("episodes_count"),
            meta.get("poster_url"),
            meta.get("backdrop_url"),
            meta.get("overview"),
            meta.get("genres") or [],
            touch,
            series_id,
        ),
    )

    # Sincroniza temporadas e episódios via skip-logic incremental
    seasons_count = meta.get("seasons_count") or 0
    if seasons_count == 0:
        return _ok(series_id=series_id, seasons_synced=0, episodes_upserted=0, episodes_skipped=0)

    try:
        with get_conn() as conn:
            stats = tmdb.sync_seasons(conn, series_id, tmdb_id, seasons_count)
            conn.commit()
    except Exception as exc:
        return _err(f"Erro ao sincronizar temporadas: {exc}")

    _touch_calendar()
    return _ok(series_id=series_id, **stats)


def _recompute_rewatch_watched(series_id: str, cycle: int) -> int:
    """Recomputa episodes_watched para uma rodada de rewatch: caixinhas ou diário, o maior, sem repetir episódio."""
    run_dml(
        f"""
        UPDATE series
        SET episodes_watched = GREATEST(
                (SELECT COUNT(*) FROM series_episode_watches WHERE series_id = %(id)s AND cycle = %(c)s),
                {_LOGGED_SQL}
            ),
            updated_at = NOW()
        WHERE id = %(id)s
        """,
        {"id": series_id, "c": cycle},
    )
    updated = run_select("SELECT episodes_watched FROM series WHERE id = %s", (series_id,))
    return int(updated[0]["episodes_watched"]) if updated and updated[0]["episodes_watched"] is not None else 0


def _maybe_complete_rewatch(
    series_id: str,
    episodes_watched: int,
    episodes_count: Optional[int],
    finish_date: str,
) -> bool:
    """Conclui o rewatch automaticamente quando a rodada ativa atinge episodes_count."""
    if not episodes_count or episodes_watched < int(episodes_count):
        return False
    run_dml(
        """
        UPDATE series
        SET is_rewatching = FALSE,
            rewatch_count = rewatch_count + 1,
            rewatch_dates = array_append(rewatch_dates, %s::date),
            updated_at = NOW()
        WHERE id = %s AND is_rewatching = TRUE
        """,
        (finish_date, series_id),
    )
    return True


def _recompute_episodes_watched(series_id: str) -> int:
    """Recomputa o contador episodes_watched via COUNT(*) e grava no banco.

    Usar sempre em vez de incrementar/decrementar com +1/-1, pois operações
    em lote (cumulativas ou de temporada inteira) poderiam causar drift no
    contador se usassem somas parciais.

    Args:
        series_id: UUID da série a atualizar.

    Returns:
        Novo valor do contador (int) após a atualização.
    """
    # Conta todos os episódios marcados como assistidos na série (todas as temporadas)
    run_dml(
        """
        UPDATE series
        SET episodes_watched = (
            SELECT COUNT(*)
            FROM series_episodes
            WHERE series_id = %s AND watched = TRUE
        ),
        updated_at = NOW()
        WHERE id = %s
        """,
        (series_id, series_id),  # %s aparece duas vezes: subquery + WHERE
    )

    # Busca o novo valor para retornar ao chamador
    updated = run_select(
        "SELECT episodes_watched FROM series WHERE id = %s",
        (series_id,),
    )
    return int(updated[0]["episodes_watched"]) if updated and updated[0]["episodes_watched"] is not None else 0


def set_episode_watched(
    series_id: str,
    season_number: int,
    episode_number: int,
    watched: bool,
    watched_date: str | None = None,
) -> dict:
    """Marcar ou desmarcar um episódio individual como assistido, com marcação cumulativa.

    Comportamento cumulativo (dentro da mesma temporada):
      - Marcar episódio N → marca também todos os eps 1…N-1 da mesma temporada
        que já foram lançados (pela data de estreia; ver agents/mai/airing.py).
      - Desmarcar episódio N → desmarca também todos os eps N+1, N+2… da mesma
        temporada ("parei aqui, não assisti daqui pra frente").

    Não cria entrada no Diário — use log_watch para sessões com nota/review.
    O contador episodes_watched é recomputado via COUNT(*) para evitar drift.

    Args:
        series_id: UUID da série.
        season_number: Número da temporada (>= 1).
        episode_number: Número do episódio dentro da temporada.
        watched: True para marcar (cumulativo ≤ N), False para desmarcar (cumulativo ≥ N).
        watched_date: Dia em que assistiu (AAAA-MM-DD; vazio = hoje). O widget sem internet envia depois.

    Returns:
        dict com status='ok', watched, episodes_watched (novo valor do contador via COUNT)
        e changed (bool — True se ao menos um episódio mudou de estado).
    """
    # Valida que a série existe e não está deletada
    series_rows = run_select(
        """
        SELECT id, status, episodes_watched, episodes_count, is_rewatching, current_cycle
        FROM series WHERE id = %s AND deleted = FALSE
        """,
        (series_id,),
    )
    if not series_rows:
        return _err(f"Série '{series_id}' não encontrada")

    series_data = series_rows[0]
    # Durante uma reassistida (rewatch) o progresso vive em outra tabela
    # (series_episode_watches), para não apagar o que foi marcado na 1ª vez.
    is_rw = bool(series_data.get("is_rewatching") or False)
    cycle = int(series_data.get("current_cycle") or 1)
    # "Hoje" em São Paulo (UTC-3): date.today() no container seria UTC e viraria o dia às 21h.
    hoje_sp = watched_date or _today_sp().isoformat()

    # Valida que o episódio clicado existe no cache local (garante que o sync já foi feito)
    ep_rows = run_select(
        """
        SELECT watched FROM series_episodes
        WHERE series_id = %s AND season_number = %s AND episode_number = %s
        """,
        (series_id, season_number, episode_number),
    )
    if not ep_rows:
        return _err(
            f"Episódio T{season_number}E{episode_number} não encontrado no cache "
            "— execute sync_metadata primeiro"
        )

    # Guarda o contador antigo só para informar se algo mudou (campo `changed`).
    old_count = int(series_data["episodes_watched"] or 0)
    rewatch_completed = False

    if is_rw:
        # Rodada de reassistida: grava/apaga linhas em series_episode_watches (por ciclo).
        if watched:
            # Marcar N: insere N e todos os anteriores já lançados; DO NOTHING mantém a data de quem já estava marcado.
            run_dml(
                f"""
                INSERT INTO series_episode_watches (series_id, cycle, season_number, episode_number, watched_date)
                SELECT %s, %s, season_number, episode_number, %s::date
                FROM series_episodes e
                WHERE series_id = %s
                  AND season_number = %s
                  AND episode_number <= %s
                  AND {aired_sql("e")}
                ON CONFLICT (series_id, cycle, season_number, episode_number) DO NOTHING
                """,
                (series_id, cycle, hoje_sp, series_id, season_number, episode_number),
            )
        else:
            # Desmarcar N: apaga N e todos os posteriores ("parei aqui") só no ciclo atual.
            run_dml(
                """
                DELETE FROM series_episode_watches
                WHERE series_id = %s
                  AND cycle = %s
                  AND season_number = %s
                  AND episode_number >= %s
                """,
                (series_id, cycle, season_number, episode_number),
            )
        # Contador recalculado por COUNT (nunca +1/-1) para não acumular erro em lote.
        new_count = _recompute_rewatch_watched(series_id, cycle)
        if watched:
            # Se a rodada chegou ao total de episódios, encerra o rewatch sozinho.
            rewatch_completed = _maybe_complete_rewatch(series_id, new_count, series_data.get("episodes_count"), hoje_sp)
    else:
        # 1ª assistida: o estado fica direto em series_episodes.
        if watched:
            # COALESCE preserva a data de episódios que já estavam marcados.
            run_dml(
                f"""
                UPDATE series_episodes e
                SET watched      = TRUE,
                    watched_date = COALESCE(watched_date, %s::date)
                WHERE series_id     = %s
                  AND season_number  = %s
                  AND episode_number <= %s
                  AND {aired_sql("e")}
                """,
                (hoje_sp, series_id, season_number, episode_number),
            )
        else:
            # Desmarcar zera também os posteriores e a data de assistido.
            run_dml(
                """
                UPDATE series_episodes
                SET watched      = FALSE,
                    watched_date = NULL
                WHERE series_id     = %s
                  AND season_number  = %s
                  AND episode_number >= %s
                """,
                (series_id, season_number, episode_number),
            )

        new_count = _recompute_episodes_watched(series_id)

        # Primeiro episódio marcado numa série da fila = começou a assistir.
        if watched and series_data["status"] == "quero_assistir":
            run_dml(
                "UPDATE series SET status = 'assistindo', date_started = %s::date, updated_at = NOW() WHERE id = %s",
                (hoje_sp, series_id),
            )

    _touch_calendar()
    return _ok(
        series_id=series_id,
        season_number=season_number,
        episode_number=episode_number,
        watched=watched,
        episodes_watched=new_count,
        changed=(old_count != new_count),
        rewatch_completed=rewatch_completed,
    )


def set_season_watched(
    series_id: str,
    season_number: int,
    watched: bool,
) -> dict:
    """Marcar ou desmarcar a temporada inteira como assistida (toggle de temporada).

    Marcar: atualiza todos os episódios já lançados da temporada (pela data de
    estreia; ver agents/mai/airing.py) — episódios futuros são ignorados.
    Desmarcar: zera watched em todos os episódios da temporada (incluindo futuros
    que pudessem ter sido marcados manualmente).

    Não cria entrada no Diário — operação de progresso puro.
    O contador episodes_watched é recomputado via COUNT(*) para evitar drift.

    Args:
        series_id: UUID da série.
        season_number: Número da temporada (>= 1).
        watched: True para marcar a temporada inteira, False para desmarcar tudo.

    Returns:
        dict com status='ok', season_number, watched e episodes_watched (novo valor via COUNT).
    """
    # Valida que a série existe e não está deletada
    series_rows = run_select(
        "SELECT id, status, episodes_count, is_rewatching, current_cycle FROM series WHERE id = %s AND deleted = FALSE",
        (series_id,),
    )
    if not series_rows:
        return _err(f"Série '{series_id}' não encontrada")

    series_data = series_rows[0]
    # Em reassistida o progresso fica em series_episode_watches (por ciclo), sem tocar na 1ª assistida.
    is_rw = bool(series_data.get("is_rewatching") or False)
    cycle = int(series_data.get("current_cycle") or 1)
    # "Hoje" em São Paulo (UTC-3), nunca a data UTC do container.
    hoje_sp = _today_sp().isoformat()
    rewatch_completed = False

    if is_rw:
        if watched:
            # Marca só os lançados; futuros (agendado) ficam de fora. DO NOTHING mantém datas já gravadas.
            run_dml(
                f"""
                INSERT INTO series_episode_watches (series_id, cycle, season_number, episode_number, watched_date)
                SELECT %s, %s, season_number, episode_number, %s::date
                FROM series_episodes e
                WHERE series_id = %s
                  AND season_number = %s
                  AND {aired_sql("e")}
                ON CONFLICT (series_id, cycle, season_number, episode_number) DO NOTHING
                """,
                (series_id, cycle, hoje_sp, series_id, season_number),
            )
        else:
            # Desmarcar apaga a temporada inteira, só no ciclo atual.
            run_dml(
                """
                DELETE FROM series_episode_watches
                WHERE series_id = %s AND cycle = %s AND season_number = %s
                """,
                (series_id, cycle, season_number),
            )
        # Contador por COUNT (nunca +1/-1): operação em lote geraria drift.
        new_count = _recompute_rewatch_watched(series_id, cycle)
        if watched:
            # Rodada completa encerra o rewatch automaticamente.
            rewatch_completed = _maybe_complete_rewatch(series_id, new_count, series_data.get("episodes_count"), hoje_sp)
    else:
        # 1ª assistida: estado direto em series_episodes.
        if watched:
            # COALESCE preserva a data de quem já estava marcado.
            run_dml(
                f"""
                UPDATE series_episodes e
                SET watched      = TRUE,
                    watched_date = COALESCE(watched_date, %s::date)
                WHERE series_id    = %s
                  AND season_number = %s
                  AND {aired_sql("e")}
                """,
                (hoje_sp, series_id, season_number),
            )
        else:
            # Desmarcar zera todos, inclusive futuros marcados à mão, e limpa a data.
            run_dml(
                """
                UPDATE series_episodes
                SET watched      = FALSE,
                    watched_date = NULL
                WHERE series_id    = %s
                  AND season_number = %s
                """,
                (series_id, season_number),
            )

        new_count = _recompute_episodes_watched(series_id)

        # Marcar algo numa série da fila significa que começou a assistir.
        if watched and series_data["status"] == "quero_assistir":
            run_dml(
                "UPDATE series SET status = 'assistindo', date_started = %s::date, updated_at = NOW() WHERE id = %s",
                (hoje_sp, series_id),
            )

    _touch_calendar()
    return _ok(
        series_id=series_id,
        season_number=season_number,
        watched=watched,
        episodes_watched=new_count,
        rewatch_completed=rewatch_completed,
    )


def get_episodes_for_season(series_id: str, season_number: int) -> dict:
    """Retornar episódios de uma temporada, sincronizando do TMDB se necessário.

    Se a temporada não tiver episódios no cache local, aciona o sync antes
    de retornar — garantindo que o acordeão de temporadas sempre mostre dados.

    Args:
        series_id: UUID da série.
        season_number: Número da temporada (1-based, >= 1).

    Returns:
        dict com status='ok' e lista 'episodes' da temporada.
    """
    if season_number < 1:
        return _err("Número de temporada deve ser >= 1 (temporada 0 = Specials não é suportada)")

    # Verifica se a série existe
    series_rows = run_select(
        "SELECT id, tmdb_id, seasons_count, is_rewatching, current_cycle FROM series WHERE id = %s AND deleted = FALSE",
        (series_id,),
    )
    if not series_rows:
        return _err(f"Série '{series_id}' não encontrada")

    series = series_rows[0]

    # Busca episódios do cache local
    ep_rows = run_select(
        f"""
        SELECT {_EPISODE_COLS} FROM series_episodes e
        WHERE e.series_id = %s AND e.season_number = %s
        ORDER BY e.episode_number
        """,
        (series_id, season_number),
    )

    # Se não há cache e há tmdb_id, sincroniza a temporada agora
    if not ep_rows and series["tmdb_id"]:
        try:
            season_data = tmdb.get_season(series["tmdb_id"], season_number)
            if season_data:
                with get_conn() as conn:
                    # Usa sync_seasons com range limitado a esta temporada
                    import psycopg2.extras  # noqa: PLC0415
                    with conn.cursor() as cur:
                        # Upserta apenas esta temporada
                        cur.execute(
                            """
                            INSERT INTO seasons (id, series_id, season_number, name,
                                                 episode_count, air_date, overview, poster_url)
                            VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
                            ON CONFLICT (series_id, season_number) DO UPDATE SET
                                name          = EXCLUDED.name,
                                episode_count = EXCLUDED.episode_count,
                                overview      = EXCLUDED.overview,
                                poster_url    = EXCLUDED.poster_url
                            """,
                            (
                                str(uuid.uuid4()), series_id, season_number,
                                season_data["name"], season_data["episode_count"],
                                season_data["air_date"], season_data["overview"],
                                season_data["poster_url"],
                            ),
                        )
                        # Insere os episódios da temporada
                        for ep in season_data["episodes"]:
                            if ep["episode_number"] is None:
                                continue
                            cur.execute(
                                """
                                INSERT INTO series_episodes (id, series_id, season_number, episode_number,
                                                     title, air_date, overview, still_url, airing_status)
                                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
                                ON CONFLICT (series_id, season_number, episode_number) DO NOTHING
                                """,
                                (
                                    str(uuid.uuid4()), series_id, season_number,
                                    ep["episode_number"], ep["title"], ep["air_date"],
                                    ep["overview"], ep["still_url"], ep["airing_status"],
                                ),
                            )
                    conn.commit()
        except Exception as exc:
            logger.warning("Falha ao sincronizar T%d da série %s: %s", season_number, series_id, exc)

        # Busca novamente do banco após sync
        ep_rows = run_select(
            f"SELECT {_EPISODE_COLS} FROM series_episodes e WHERE e.series_id = %s AND e.season_number = %s ORDER BY e.episode_number",
            (series_id, season_number),
        )

    rw_map: dict[int, object] | None = None
    if series.get("is_rewatching"):
        rw_rows = run_select(
            """
            SELECT episode_number, watched_date
            FROM series_episode_watches
            WHERE series_id = %s AND cycle = %s AND season_number = %s
            """,
            (series_id, int(series.get("current_cycle") or 1), season_number),
        )
        rw_map = {int(r["episode_number"]): r.get("watched_date") for r in rw_rows}

    episodes = []
    for r in ep_rows:
        ep = dict(r)
        if rw_map is not None:
            num = int(ep["episode_number"])
            ep["watched"] = num in rw_map
            ep["watched_date"] = rw_map.get(num)
        if ep.get("air_date"):
            ep["air_date"] = str(ep["air_date"])
        if ep.get("watched_date"):
            ep["watched_date"] = str(ep["watched_date"])
        episodes.append(ep)

    return _ok(episodes=episodes, season_number=season_number)


# ─── Busca local (referências da Violet — spec 076) ─────────────────────────────

def search_local(query: str, limit: int = 10) -> list[dict]:
    """Buscar séries do catálogo local por título (exibição ou original), sem chamar o TMDB.

    Usado pelo autocomplete ``/mai`` do diário (spec 076).

    Returns:
        ``[{"id", "label", "sublabel", "cover_url", "deep_link"}]`` — até ``limit``.
    """
    termo = _norm(query or "")
    if not termo:
        return []
    rows = run_select(
        """
        SELECT id, title, title_original, network, first_air_date, poster_url
        FROM series
        WHERE deleted = FALSE AND (normalizado LIKE %(q)s OR title_original ILIKE %(raw)s)
        ORDER BY (normalizado LIKE %(prefix)s) DESC, title
        LIMIT %(limit)s
        """,
        {"q": f"%{termo}%", "prefix": f"{termo}%", "raw": f"%{(query or '').strip()}%",
         "limit": max(1, min(int(limit), 30))},
    )
    out = []
    for r in rows:
        year = r["first_air_date"].year if r.get("first_air_date") else None
        bits = [str(year) if year else None, r.get("network")]
        out.append({
            "id": r["id"], "label": r["title"], "sublabel": " · ".join(b for b in bits if b) or None,
            "cover_url": r.get("poster_url"), "deep_link": f"/mai/serie/{r['id']}",
        })
    return out
