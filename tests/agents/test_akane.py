"""Testes de integração da camada de lógica de filmes (Akane — spec 015).

São testes de integração contra um PostgreSQL real.
TMDB e rede externa são mockados — nunca fazem chamadas reais.

Como rodar:
    export DATABASE_URL="postgresql://postgres:test@localhost:55432/makima_test"
    pytest tests/agents/test_akane.py -v

Sem DATABASE_URL o módulo inteiro é pulado (skip).

Scenarios cobertos:
    SC-001: add_movie → log_watch → filme vira 'watched' + 1 sessão no diário
    SC-002: rewatch — 2 log_watch no mesmo filme → times_watched=2, 2 diary_entries
    SC-003: idempotência letterboxd_uri — add_movie com URI duplicada retorna error
    SC-005: TMDB fora → filme criado sem poster_url, sem exceção
    SC-006: get_stats com ano sem dados → retorna zeros sem crash
    SC-007: soft delete — delete_movie deixa diary_entries intactas
    SC-008: validação de rating — nota fora do intervalo retorna error
    get_home: banco vazio (SC-006 aplicado ao Início) e com 1 sessão avaliada
        (regressão do bug 42702 "column reference rating is ambiguous")
"""

import os
import unittest.mock as mock
from datetime import date

import pytest

# Sem banco configurado, não há o que testar de integração: pula o módulo inteiro.
if not os.environ.get("DATABASE_URL"):
    pytest.skip(
        "DATABASE_URL não definida — testes de integração da Akane pulados.",
        allow_module_level=True,
    )

from agents.db import get_conn, run_dml, run_select  # noqa: E402

# Importa as tools após o skip (para não falhar no import sem banco)
from agents.akane.tools import (  # noqa: E402
    add_movie,
    log_watch,
    rate_movie,
    set_like,
    delete_movie,
    delete_diary_entry,
    get_movie_detail,
    get_stats,
    get_home,
    get_diary,
    get_tags,
    get_watchlist,
    list_movies,
    create_watch_location,
    list_watch_locations,
    update_diary_entry,
)
from agents.akane.tools import (  # noqa: E402
    add_to_list, add_vault_item, create_list, delete_list, delete_vault_item, get_favorites, get_list, get_vault,
    set_favorites, update_movie_catalog, update_movie_status,
)
from agents.akane.diary_undo import undo_diary_edit, with_edit_undo  # noqa: E402
from agents.akane.undo import restore_list, restore_movie, restore_vault_item, undo_change, with_undo  # noqa: E402
from agents.komi.tools import create_person  # noqa: E402

# Caminho do schema da Akane
_SCHEMA_PATH = os.path.join(
    os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))),
    "agents", "akane", "schema_pg.sql",
)
_KOMI_SCHEMA_PATH = os.path.join(
    os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))),
    "agents", "komi", "schema_pg.sql",
)

# Tabelas a dropar antes de cada teste (dependentes primeiro para respeitar FKs)
_AKANE_TABLES = (
    "movie_favorites movie_people movie_vault_items "
    "movie_list_items movie_lists diary_entries movie_watch_locations movies"
)


@pytest.fixture(autouse=True)
def reset_schema():
    """Dropa e recria o schema de filmes antes de cada teste.

    Garante isolamento total — cada teste começa com banco vazio.
    """
    with open(_SCHEMA_PATH, encoding="utf-8") as f:
        schema_sql = f.read()
    with open(_KOMI_SCHEMA_PATH, encoding="utf-8") as f:
        komi_schema_sql = f.read()

    with get_conn() as conn:
        with conn.cursor() as cur:
            # Dropa em ordem de dependência (CASCADE para FKs)
            cur.execute(f"DROP TABLE IF EXISTS {_AKANE_TABLES.replace(' ', ', ')} CASCADE")
            # A Akane vincula acompanhantes à identidade canônica da Komi.
            cur.execute(komi_schema_sql)
            # Recria do zero (IF NOT EXISTS protege contra schema parcialmente existente)
            cur.execute(schema_sql)


# ─────────────────────────────────────────────────────────────────────────────
# Helpers de teste
# ─────────────────────────────────────────────────────────────────────────────

def _add_mock_movie(title: str = "Duna", year: int = 2021) -> str:
    """Adiciona um filme sem chamar o TMDB real (retorna o ID).

    Mocka _enrich_movie_from_tmdb para retornar dict vazio (simula TMDB fora).
    """
    with mock.patch("agents.akane.tools._enrich_movie_from_tmdb", return_value={}):
        result = add_movie(title=title, year=year)
    assert result["status"] == "ok", f"add_movie falhou: {result}"
    return result["id"]


def test_watch_locations_are_normalized_and_reused():
    """Reutilizar local com grafia equivalente e rejeitar tipo conflitante."""
    first = create_watch_location("Múbi", "streaming")
    assert first["status"] == "ok"

    reused = create_watch_location("  mubi  ", "streaming")
    assert reused == {"status": "ok", "location": first["location"], "created": False}

    conflict = create_watch_location("MUBI", "cinema")
    assert conflict["status"] == "error"

    assert list_watch_locations()[0]["name"] == "Múbi"


def test_watchlist_empty_is_always_a_list():
    """Retornar lista vazia para a watchlist sem filmes."""
    assert get_watchlist() == []


def test_watch_context_is_per_session_and_can_be_cleared():
    """Vincular pessoas e local à sessão sem herdar o contexto em um rewatch."""
    movie_id = _add_mock_movie("Aftersun", 2022)
    person = {"id": create_person("Ana", category="amigos")["id"]}   # create_person devolve {"status","id",...}
    cinema = create_watch_location("Cinemark", "cinema")["location"]
    streaming = create_watch_location("Mubi", "streaming")["location"]

    first = log_watch(movie_id, watched_date="2026-06-01", companion_ids=[person["id"]], watch_location_id=cinema["id"])
    second = log_watch(movie_id, watched_date="2026-06-02", watch_location_id=streaming["id"])
    assert first["status"] == second["status"] == "ok"

    diary = get_diary()
    by_id = {entry["id"]: entry for entry in diary}
    assert by_id[first["diary_id"]]["companions"] == [{"id": person["id"], "name": "Ana"}]
    assert by_id[first["diary_id"]]["watch_location"]["name"] == "Cinemark"
    assert by_id[second["diary_id"]]["companions"] == []
    assert by_id[second["diary_id"]]["watch_location"]["name"] == "Mubi"

    detail = get_movie_detail(movie_id)
    assert detail["status"] == "ok"
    assert detail["diary"][0]["watch_location"]["name"] == "Mubi"

    updated = update_diary_entry(first["diary_id"], companion_ids=[], watch_location_id=None, set_watch_location=True)
    assert updated["status"] == "ok"
    assert updated["entry"]["companions"] == []
    assert updated["entry"]["watch_location"] is None


def test_watch_context_rejects_invalid_reference_without_creating_session():
    """Recusar pessoa ou local inexistente sem deixar uma sessão parcial no banco."""
    movie_id = _add_mock_movie("Persona", 1966)
    invalid = log_watch(movie_id, companion_ids=["not-found"])
    assert invalid["status"] == "error"
    rows = run_select("SELECT COUNT(*) AS total FROM diary_entries WHERE movie_id = %(id)s", {"id": movie_id})
    assert rows[0]["total"] == 0


# ─────────────────────────────────────────────────────────────────────────────
# SC-001: add_movie → log_watch → watched + 1 sessão
# ─────────────────────────────────────────────────────────────────────────────

def test_sc001_add_and_log_watch():
    """SC-001: Adicionar um filme à watchlist e logar → vira 'watched' com 1 sessão."""
    # 1. Adiciona o filme (sem TMDB)
    movie_id = _add_mock_movie("Duna", 2021)

    # Verifica que foi criado como watchlist
    rows = run_select("SELECT status, times_watched FROM movies WHERE id = %(id)s", {"id": movie_id})
    assert rows[0]["status"] == "watchlist"
    assert rows[0]["times_watched"] == 0

    # 2. Loga a sessão com nota
    result = log_watch(movie_id, watched_date="2026-06-01", rating=4.5)
    assert result["status"] == "ok"

    # 3. Verifica que o filme virou 'watched' e times_watched=1
    rows = run_select("SELECT status, times_watched, rating FROM movies WHERE id = %(id)s", {"id": movie_id})
    assert rows[0]["status"] == "watched"
    assert rows[0]["times_watched"] == 1
    assert float(rows[0]["rating"]) == 4.5

    # 4. Verifica que existe exatamente 1 entrada no diário
    diary_rows = run_select("SELECT COUNT(*) AS cnt FROM diary_entries WHERE movie_id = %(id)s", {"id": movie_id})
    assert int(diary_rows[0]["cnt"]) == 1


# ─────────────────────────────────────────────────────────────────────────────
# SC-002: rewatch — 2 log_watch → times_watched=2, rewatch=TRUE no 2º
# ─────────────────────────────────────────────────────────────────────────────

def test_sc002_rewatch():
    """SC-002: Logar o mesmo filme 2 vezes → times_watched=2, 2 diary_entries, 2º é rewatch."""
    movie_id = _add_mock_movie("Cidade de Deus", 2002)

    # 1ª sessão (não é rewatch — primeira vez)
    r1 = log_watch(movie_id, watched_date="2026-01-10", rating=4.0)
    assert r1["status"] == "ok"
    assert r1["rewatch"] is False

    # 2ª sessão (deve ser inferida como rewatch — times_watched já era > 0)
    r2 = log_watch(movie_id, watched_date="2026-03-15", rating=4.5)
    assert r2["status"] == "ok"
    assert r2["rewatch"] is True

    # Verifica times_watched no banco
    rows = run_select("SELECT times_watched FROM movies WHERE id = %(id)s", {"id": movie_id})
    assert int(rows[0]["times_watched"]) == 2

    # Verifica 2 sessões no diário
    diary_rows = run_select("SELECT rewatch FROM diary_entries WHERE movie_id = %(id)s ORDER BY watched_date", {"id": movie_id})
    assert len(diary_rows) == 2
    assert diary_rows[0]["rewatch"] is False    # 1ª sessão
    assert diary_rows[1]["rewatch"] is True     # 2ª sessão = rewatch


# ─────────────────────────────────────────────────────────────────────────────
# SC-003: idempotência letterboxd_uri
# ─────────────────────────────────────────────────────────────────────────────

def test_sc003_letterboxd_dedup():
    """SC-003: Adicionar filme com letterboxd_uri duplicada → error (idempotência)."""
    lb_uri = "https://letterboxd.com/film/duna/"

    with mock.patch("agents.akane.tools._enrich_movie_from_tmdb", return_value={}):
        # Primeira adição — deve funcionar
        r1 = add_movie(title="Duna", letterboxd_uri=lb_uri)
        assert r1["status"] == "ok"

        # Segunda adição com a mesma URI — deve retornar error (não duplicar)
        r2 = add_movie(title="Duna", letterboxd_uri=lb_uri)
        assert r2["status"] == "error"
        assert "já existe" in r2["message"].lower()


# ─────────────────────────────────────────────────────────────────────────────
# SC-005: TMDB fora → filme criado sem poster_url, sem exceção
# ─────────────────────────────────────────────────────────────────────────────

def test_sc005_tmdb_fallback():
    """SC-005: Quando o TMDB está fora, add_movie cria o filme sem poster_url (sem exceção)."""
    # Simula TMDB retornando erro (requests.RequestException)
    with mock.patch("agents.akane.tools._tmdb_get", return_value=None):
        result = add_movie(title="Perfect Blue", year=1997)

    # Deve ter criado o filme sem quebrar
    assert result["status"] == "ok"

    # poster_url deve ser NULL
    rows = run_select(
        "SELECT poster_url, title FROM movies WHERE id = %(id)s",
        {"id": result["id"]},
    )
    assert rows[0]["poster_url"] is None
    assert rows[0]["title"] == "Perfect Blue"


# ─────────────────────────────────────────────────────────────────────────────
# SC-006: get_stats com ano sem dados → zeros sem crash
# ─────────────────────────────────────────────────────────────────────────────

def test_sc006_stats_empty_year():
    """SC-006: get_stats para um ano sem dados retorna zeros — nunca levanta exceção."""
    # Banco vazio, busca stats de um ano que definitivamente não tem dados
    result = get_stats(year=1900)

    # Não deve ter levantado exceção — verifica os valores zerados
    assert result["status"] == "ok"
    assert result["total_films"] == 0
    assert result["total_sessions"] == 0
    assert result["avg_rating"] is None
    assert result["top_genres"] == []
    assert result["top_directors"] == []
    # Histograma deve existir e estar zerado (nunca None)
    assert isinstance(result["rating_histogram"], dict)
    assert all(v == 0 for v in result["rating_histogram"].values())


# ─────────────────────────────────────────────────────────────────────────────
# get_home: banco vazio e com dados — regressão do bug "rating is ambiguous"
# ─────────────────────────────────────────────────────────────────────────────
# get_home() e get_stats() fazem JOIN entre diary_entries e movies, e as duas
# tabelas têm coluna "rating". Sem qualificar o alias (d.rating), o PostgreSQL
# recusa a query inteira com o erro 42702 — e como run_select() não captura
# exceções, isso derrubava a tela Início inteira com 500. Estes dois testes
# exercitam as 7 queries de get_home() de ponta a ponta contra um banco real.

def test_get_home_banco_vazio():
    """get_home() num banco recém-criado não pode levantar exceção (vazio-seguro)."""
    result = get_home()

    assert result["status"] == "ok"
    assert result["favorites"] == []
    assert result["recent_activity"] == []
    assert result["watchlist_highlight"] == []
    assert result["last_session"] is None
    assert result["sessions_7d"] == 0
    # Histograma com as 10 chaves "0.5".."5.0", todas zeradas
    assert isinstance(result["rating_histogram"], dict)
    assert all(v == 0 for v in result["rating_histogram"].values())


def test_get_home_com_sessao_avaliada():
    """get_home() com 1 sessão avaliada preenche o histograma na chave certa.

    Antes do fix, esta chamada levantava psycopg2.errors.AmbiguousColumn
    ("column reference \"rating\" is ambiguous") por causa do JOIN sem alias.
    """
    movie_id = _add_mock_movie(title="Perfect Blue", year=1997)
    log_result = log_watch(movie_id=movie_id, rating=4.0)
    assert log_result["status"] == "ok", f"log_watch falhou: {log_result}"

    result = get_home()

    assert result["status"] == "ok"
    assert result["rating_histogram"]["4.0"] == 1
    assert result["counts"]["diary"] == 1


# ─────────────────────────────────────────────────────────────────────────────
# SC-007: soft delete preserva diary_entries
# ─────────────────────────────────────────────────────────────────────────────

def test_sc007_soft_delete_preserves_diary():
    """SC-007: delete_movie marca deleted=TRUE mas preserva as diary_entries."""
    movie_id = _add_mock_movie("Grave of the Fireflies", 1988)
    log_watch(movie_id, watched_date="2026-05-01")

    # Verifica que existe 1 sessão antes do delete
    before = run_select("SELECT COUNT(*) AS cnt FROM diary_entries WHERE movie_id = %(id)s", {"id": movie_id})
    assert int(before[0]["cnt"]) == 1

    # Soft delete
    result = delete_movie(movie_id)
    assert result["status"] == "ok"

    # Filme deve estar marcado como deleted=TRUE
    rows = run_select("SELECT deleted FROM movies WHERE id = %(id)s", {"id": movie_id})
    assert rows[0]["deleted"] is True

    # Diary_entries deve AINDA existir (soft delete não apaga histórico)
    after = run_select("SELECT COUNT(*) AS cnt FROM diary_entries WHERE movie_id = %(id)s", {"id": movie_id})
    assert int(after[0]["cnt"]) == 1


# ─────────────────────────────────────────────────────────────────────────────
# SC-008: validação de rating — nota inválida retorna error
# ─────────────────────────────────────────────────────────────────────────────

def test_sc008_rating_validation():
    """SC-008: Nota fora do intervalo [0.5, 5.0] ou passo inválido → error."""
    movie_id = _add_mock_movie("Spirited Away", 2001)

    # Nota acima de 5.0
    r = log_watch(movie_id, rating=5.5)
    assert r["status"] == "error"

    # Nota abaixo de 0.5
    r = log_watch(movie_id, rating=0.0)
    assert r["status"] == "error"

    # Nota com passo inválido (0.3 não é múltiplo de 0.5)
    r = log_watch(movie_id, rating=3.3)
    assert r["status"] == "error"

    # Notas válidas (apenas para confirmar que o filme não foi logado inadvertidamente)
    r = log_watch(movie_id, rating=4.5)
    assert r["status"] == "ok"

    r2 = log_watch(movie_id, rating=None)   # Sem nota é válido
    assert r2["status"] == "ok"


# ─────────────────────────────────────────────────────────────────────────────
# Testes adicionais: rate_movie, set_like, delete_diary_entry
# ─────────────────────────────────────────────────────────────────────────────

def test_rate_movie():
    """rate_movie atualiza nota e rating_source='own'."""
    movie_id = _add_mock_movie("Satoshi Kon Film")

    r = rate_movie(movie_id, 4.0)
    assert r["status"] == "ok"

    rows = run_select("SELECT rating, rating_source FROM movies WHERE id = %(id)s", {"id": movie_id})
    assert float(rows[0]["rating"]) == 4.0
    assert rows[0]["rating_source"] == "own"

    # Rating inválido
    r = rate_movie(movie_id, 6.0)
    assert r["status"] == "error"


def test_set_like():
    """set_like alterna o campo liked corretamente."""
    movie_id = _add_mock_movie("Princess Mononoke")

    r = set_like(movie_id, True)
    assert r["status"] == "ok"

    rows = run_select("SELECT liked FROM movies WHERE id = %(id)s", {"id": movie_id})
    assert rows[0]["liked"] is True

    r = set_like(movie_id, False)
    assert r["status"] == "ok"

    rows = run_select("SELECT liked FROM movies WHERE id = %(id)s", {"id": movie_id})
    assert rows[0]["liked"] is False


def test_delete_diary_entry_recalculates_times_watched():
    """delete_diary_entry remove sessão e recalcula times_watched."""
    movie_id = _add_mock_movie("My Neighbor Totoro")

    # Loga 2 sessões
    log_watch(movie_id, watched_date="2026-01-01")
    r2 = log_watch(movie_id, watched_date="2026-02-01")
    diary_id = r2["diary_id"]

    # Verifica times_watched=2
    rows = run_select("SELECT times_watched FROM movies WHERE id = %(id)s", {"id": movie_id})
    assert int(rows[0]["times_watched"]) == 2

    # Remove a 2ª sessão
    r = delete_diary_entry(diary_id)
    assert r["status"] == "ok"

    # times_watched deve ser recalculado para 1
    rows = run_select("SELECT times_watched FROM movies WHERE id = %(id)s", {"id": movie_id})
    assert int(rows[0]["times_watched"]) == 1


def test_get_movie_detail_returns_all_sections():
    """get_movie_detail retorna as 4 seções: movie, people, vault, diary."""
    movie_id = _add_mock_movie("Castle in the Sky")
    log_watch(movie_id, watched_date="2026-06-01", rating=5.0, review="Perfeito!")

    result = get_movie_detail(movie_id)
    assert result["status"] == "ok"

    # Todas as seções devem existir
    assert "movie" in result
    assert "people" in result
    assert "vault" in result
    assert "diary" in result

    # Deve ter 1 sessão no diário
    assert len(result["diary"]) == 1
    assert float(result["diary"][0]["rating"]) == 5.0


def test_list_movies_filters():
    """list_movies com filtros de status retorna apenas os filmes corretos."""
    wl_id = _add_mock_movie("Watchlist Film")
    wd_id = _add_mock_movie("Watched Film")
    log_watch(wd_id, watched_date="2026-06-01")

    # Filtro watched
    watched = list_movies(status="watched")
    watched_ids = [m["id"] for m in watched]
    assert wd_id in watched_ids
    assert wl_id not in watched_ids

    # Filtro watchlist
    in_wl = list_movies(status="watchlist")
    wl_ids = [m["id"] for m in in_wl]
    assert wl_id in wl_ids
    assert wd_id not in wl_ids


def _film(movie_id: str) -> dict:
    """Ler o que um registro de sessão muda no filme."""
    return run_select("SELECT status, rating, rating_source, liked, times_watched, last_watched_date, watchlist_added_at "
                      "FROM movies WHERE id = %(id)s", {"id": movie_id})[0]


def test_desfazer_registro_devolve_o_filme_ao_quero_ver():
    """Desfazer tira a sessão e devolve estado, nota, coração e a data de entrada no Quero ver."""
    from agents.akane.diary_undo import undo_log_watch

    movie_id = _add_mock_movie("Do Quero Ver")
    run_dml("UPDATE movies SET created_at = NOW() - INTERVAL '9 days', watchlist_added_at = NOW() - INTERVAL '9 days'")
    antes = _film(movie_id)
    feito = log_watch(movie_id, rating=4.5)
    set_like(movie_id, True)
    assert undo_log_watch(feito["diary_id"], feito["previous"])["status"] == "ok"
    assert _film(movie_id) == antes


def test_sessao_antiga_nao_muda_visto_por_ultimo_nem_nota():
    """Registrar hoje um filme visto há anos não volta no tempo."""
    movie_id = _add_mock_movie("Visto de Novo")
    log_watch(movie_id, watched_date="2026-05-01", rating=5.0)
    log_watch(movie_id, watched_date="2019-01-01", rating=1.0)
    filme = _film(movie_id)
    assert filme["last_watched_date"] == date(2026, 5, 1) and float(filme["rating"]) == 5.0


def test_etiqueta_da_sessao_aparece_em_etiquetas_e_no_filme():
    """A etiqueta digitada ao registrar conta uma vez por filme, mesmo em duas sessões."""
    movie_id = _add_mock_movie("Com Etiqueta")
    log_watch(movie_id, watched_date="2026-06-01", tags=["coreano"])
    log_watch(movie_id, watched_date="2026-06-02", tags=["coreano"])
    assert [(t["name"], t["count"]) for t in get_tags()["tags"]] == [("coreano", 1)]
    assert [(m["id"], m["tags"]) for m in list_movies(tag="coreano")] == [(movie_id, ["coreano"])]


def _session(diary_id: str) -> dict:
    """A sessão inteira, como está no banco."""
    return run_select("SELECT to_jsonb(d) AS s FROM diary_entries d WHERE id = %(id)s", {"id": diary_id})[0]["s"]


def test_desfazer_edicao_devolve_a_sessao_o_visto_por_ultimo_e_a_anotacao_do_dia():
    """Editar tudo e desfazer volta ao estado exato; se a sessão mudou de novo, nada é desfeito."""
    movie = _add_mock_movie()
    log_watch(movie, watched_date="2026-01-05")
    place = create_watch_location("Cinema", "cinema")["location"]["id"]
    name = f"Pessoa {movie[:8]}"  # nome único: a tabela da Komi não é recriada entre os testes
    friend = create_person(name, category="amigos")["id"]
    diary = log_watch(movie, watched_date="2026-01-10", companion_ids=[friend], watch_location_id=place)["diary_id"]
    before, film = _session(diary), _film(movie)

    def edit(**fields: object) -> dict:
        return with_edit_undo(diary, lambda: update_diary_entry(diary, **fields))

    done = edit(watched_date="2026-01-02", rating=4.0, review="Boa", tags=["sci-fi"], companion_ids=[],
                watch_location_id=None, set_watch_location=True)
    assert undo_diary_edit(diary, done["previous"])["status"] == "ok"
    assert _session(diary) == before
    assert get_diary()[0]["companions"] == [{"id": friend, "name": name}]
    after = _film(movie)
    assert (after["last_watched_date"], after["times_watched"]) == (film["last_watched_date"], film["times_watched"])
    # Sem isto, o Letterboxd deixaria de reconhecer o dia 10 desta sessão.
    assert run_select("SELECT 1 FROM movie_diary_removed WHERE movie_id = %(id)s", {"id": movie}) == []

    first = edit(rating=3.0)
    edit(rating=5.0)
    assert undo_diary_edit(diary, first["previous"])["conflict"] is True
    assert _session(diary)["rating"] == 5


def test_desfazer_mudanca_do_filme_devolve_campos_vazios_e_respeita_mudanca_nova():
    """Situação e dados voltam iguais (até a data do Quero ver e o que era vazio); mudança mais nova não se perde."""
    movie = _add_mock_movie()
    before = _film(movie)
    seen = with_undo(movie, lambda: update_movie_status(movie, "watched"))
    edited = with_undo(movie, lambda: update_movie_catalog(movie, title="Outro", runtime=90, overview="Texto"))
    set_like(movie, True)  # curtir não é conflito: o Desfazer não toca no coração
    for done in (edited, seen):
        assert undo_change(movie, done["previous"])["status"] == "ok"
    assert {**_film(movie), "updated_at": None} == {**before, "liked": True, "updated_at": None}

    back = with_undo(movie, lambda: update_movie_status(movie, "watched"))
    update_movie_status(movie, "watchlist")
    assert undo_change(movie, back["previous"])["conflict"] is True


def test_desfazer_exclusoes_devolve_filme_lista_e_cofre_iguais():
    """O filme volta com tudo que era dele; lista e item do Cofre voltam com o mesmo ID, data e ordem."""
    movie, other = _add_mock_movie(), _add_mock_movie("Her", 2013)
    log_watch(movie)
    set_favorites([movie])
    ranking = create_list("Top", "melhores", accent="red", ranked=True)["id"]
    add_to_list(ranking, other, 1)
    add_to_list(ranking, movie, 7)
    assert add_to_list(ranking, movie)["already"] is True  # repetir não perde a posição 7
    old = add_vault_item(movie, "video", "Antigo")["id"]
    add_vault_item(movie, "essay", "Novo")
    snapshot = lambda: (get_list(ranking), get_vault(movie), get_favorites(), get_movie_detail(movie)["diary"])  # noqa: E731
    row = lambda: run_select("SELECT * FROM movie_lists")  # noqa: E731
    before, list_row = snapshot(), row()

    delete_movie(movie)
    # A lista é excluída com um filme escondido dentro: ele também precisa voltar a ela.
    kept_list = delete_list(ranking)["kept"]
    assert restore_list(ranking, kept_list)["status"] == restore_movie(movie)["status"] == "ok"
    assert restore_vault_item(old, delete_vault_item(old)["kept"])["status"] == "ok"
    assert snapshot() == before and row() == list_row

    delete_movie(movie)
    _add_mock_movie()  # o mesmo filme, adicionado de novo
    assert restore_movie(movie)["conflict"] is True
