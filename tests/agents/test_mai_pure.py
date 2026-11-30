"""Testes da Mai (séries de TV) que NÃO precisam de banco nem de internet.

Cobrem os helpers de ``agents/mai/tools.py``, o cliente TMDB de ``agents/mai/metadata.py`` (com a
biblioteca ``requests`` simulada) e o registro de tools em ``agents/mai/toolset.py``.

Como rodar:
    pytest tests/agents/test_mai_pure.py -v
"""

from unittest.mock import MagicMock, patch

import pytest

from agents.mai import metadata as tmdb
from agents.mai import tools as mai
from agents.mai.toolset import TOOLS


# ─── helpers de tools.py ──────────────────────────────────────────────────────

def test_ok_e_err_montam_o_formato_padrao_das_tools():
    # Toda tool devolve {"status": ...}; estes dois helpers garantem o formato.
    assert mai._ok(series_id="abc") == {"status": "ok", "series_id": "abc"}
    assert mai._err("falhou") == {"status": "error", "message": "falhou"}


@pytest.mark.parametrize("entrada, esperado", [
    ("Olá Mundo!", "ola mundo!"),          # tira acento e põe em minúsculas
    ("Pokémon", "pokemon"),
    ("BREAKING BAD", "breaking bad"),
    ("", ""),
])
def test_norm_remove_acentos_e_baixa_a_caixa(entrada, esperado):
    assert mai._norm(entrada) == esperado


@pytest.mark.parametrize("nota", [0.5, 1.0, 2.5, 4.5, 5.0])
def test_validate_rating_aceita_passos_de_meia_estrela(nota):
    assert mai._validate_rating(nota) is None


@pytest.mark.parametrize("nota, trecho", [
    (0.0, "entre 0.5 e 5.0"),     # abaixo do mínimo
    (5.5, "entre 0.5 e 5.0"),     # acima do máximo
    (3.3, "múltiplo de 0.5"),     # fora do passo de meia estrela
])
def test_validate_rating_recusa_notas_invalidas(nota, trecho):
    assert trecho in mai._validate_rating(nota)


# ─── validações que acontecem antes de qualquer banco ─────────────────────────

def test_search_series_recusa_busca_vazia():
    assert mai.search_series("   ")["status"] == "error"


def test_search_series_trata_falha_do_tmdb_sem_lancar_excecao():
    with patch.object(mai.tmdb, "search_tv", side_effect=RuntimeError("fora do ar")):
        resposta = mai.search_series("dark")
    assert resposta["status"] == "error" and "fora do ar" in resposta["message"]


def test_search_series_sem_resultado_devolve_lista_vazia_sem_consultar_o_banco():
    with patch.object(mai.tmdb, "search_tv", return_value=[]), \
         patch.object(mai, "run_select", side_effect=AssertionError("não devia ir ao banco")):
        assert mai.search_series("xyz") == {"status": "ok", "results": []}


def test_search_series_marca_o_que_ja_esta_no_catalogo():
    resultados = [{"tmdb_id": 1, "title": "A"}, {"tmdb_id": 2, "title": "B"}]
    with patch.object(mai.tmdb, "search_tv", return_value=resultados), \
         patch.object(mai, "run_select", return_value=[{"id": "cat-1", "tmdb_id": 2}]):
        itens = mai.search_series("x")["results"]
    assert itens[0]["in_catalog"] is False and itens[0]["catalog_id"] is None
    assert itens[1]["in_catalog"] is True and itens[1]["catalog_id"] == "cat-1"


def test_add_series_recusa_status_invalido():
    assert mai.add_series(title="X", status="inexistente")["status"] == "error"


def test_add_series_exige_tmdb_id_ou_titulo():
    assert mai.add_series()["status"] == "error"


def test_add_series_duplicada_devolve_a_existente_sem_inserir():
    with patch.object(mai, "run_select", return_value=[{"id": "s1", "title": "Dark"}]), \
         patch.object(mai, "run_dml", side_effect=AssertionError("não devia inserir")):
        resposta = mai.add_series(tmdb_id=70523)
    assert resposta["already_exists"] is True and resposta["series_id"] == "s1"


def test_update_status_recusa_status_invalido_sem_tocar_no_banco():
    with patch.object(mai, "run_select", side_effect=AssertionError("não devia ir ao banco")):
        assert mai.update_status("s1", "lixo")["status"] == "error"


def test_rate_series_serie_inexistente():
    with patch.object(mai, "run_select", return_value=[]):
        assert mai.rate_series("nao-existe", 4.0)["status"] == "error"


def test_rate_series_nota_invalida_nao_grava():
    with patch.object(mai, "run_select", return_value=[{"id": "s1"}]), \
         patch.object(mai, "run_dml", side_effect=AssertionError("não devia gravar")):
        assert mai.rate_series("s1", 9.0)["status"] == "error"


def test_log_watch_serie_inexistente_e_data_invalida():
    with patch.object(mai, "run_select", return_value=[]):
        assert mai.log_watch("x")["status"] == "error"
    linha = [{"id": "s1", "title": "Dark", "status": "assistindo"}]
    with patch.object(mai, "run_select", return_value=linha):
        resposta = mai.log_watch("s1", watched_date="31/12/2026")
    assert resposta["status"] == "error" and "Data inválida" in resposta["message"]


# ─── cliente TMDB (metadata.py) ───────────────────────────────────────────────

def test_img_monta_url_completa_e_aceita_none():
    assert tmdb._img("/abc.jpg", "w500") == "https://image.tmdb.org/t/p/w500/abc.jpg"
    assert tmdb._img(None) is None


def test_api_key_ausente_levanta_erro_claro(monkeypatch):
    monkeypatch.delenv("TMDB_API_KEY", raising=False)
    with pytest.raises(RuntimeError, match="TMDB_API_KEY"):
        tmdb._tmdb_api_key()


def _resposta(status: int, corpo: dict | None = None) -> MagicMock:
    """Criar uma resposta HTTP de mentira com o status e o JSON pedidos."""
    r = MagicMock()
    r.status_code = status
    r.json.return_value = corpo or {}
    return r


def test_tmdb_get_devolve_o_json_em_caso_de_sucesso(monkeypatch):
    monkeypatch.setenv("TMDB_API_KEY", "chave")
    with patch("requests.get", return_value=_resposta(200, {"id": 1})) as get:
        assert tmdb._tmdb_get("https://x/y") == {"id": 1}
    # A chave precisa viajar como parâmetro da requisição.
    assert get.call_args.kwargs["params"]["api_key"] == "chave"


def test_tmdb_get_404_devolve_none_sem_tentar_de_novo(monkeypatch):
    monkeypatch.setenv("TMDB_API_KEY", "chave")
    with patch("requests.get", return_value=_resposta(404)) as get:
        assert tmdb._tmdb_get("https://x/y") is None
    assert get.call_count == 1


def test_tmdb_get_erro_de_servidor_tenta_tres_vezes_e_desiste(monkeypatch):
    monkeypatch.setenv("TMDB_API_KEY", "chave")
    # time.sleep trocado por um dublê para o teste não esperar 2s + 4s de verdade.
    with patch("requests.get", return_value=_resposta(503)) as get, patch.object(tmdb.time, "sleep"):
        with pytest.raises(RuntimeError, match="503"):
            tmdb._tmdb_get("https://x/y")
    assert get.call_count == 3


# ─── registro de tools (MCP) ──────────────────────────────────────────────────

def test_toolset_expoe_as_tools_principais_sem_repeticao():
    nomes = [t.__name__ for t in TOOLS]
    assert len(nomes) == len(set(nomes))
    assert {"search_series", "add_series", "log_watch", "get_stats"} <= set(nomes)
