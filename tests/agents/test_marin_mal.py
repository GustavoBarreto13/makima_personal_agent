"""Testes do MyAnimeList da Marin: autenticação OAuth (``mal_auth.py``) e sincronização (``mal_sync.py``).

Nenhum teste fala com a internet nem com o banco: ``requests`` e as funções ``run_select``/``run_dml``
são trocadas por dublês. O ponto mais delicado é a renovação do token — o MAL invalida o token antigo
a cada renovação, então o novo PRECISA ser gravado antes de qualquer outra coisa.

Como rodar:
    pytest tests/agents/test_marin_mal.py -v
"""

from datetime import date, datetime, timedelta, timezone
from unittest.mock import MagicMock, patch

import pytest

from agents.marin import mal_auth, mal_sync

AGORA = datetime.now(timezone.utc)


def _resposta(status: int, corpo: dict | None = None, texto: str = "") -> MagicMock:
    """Criar uma resposta HTTP de mentira."""
    r = MagicMock()
    r.status_code = status
    r.json.return_value = corpo or {}
    r.text = texto
    return r


def _auth(access="tok", refresh="ref", expira=None) -> mal_auth.MALAuth:
    """Montar um MALAuth com tokens já no "banco" (consulta simulada), sem env vars."""
    linha = {"access_token": access, "refresh_token": refresh, "expires_at": expira}
    with patch.object(mal_auth, "run_select", return_value=[linha]):
        return mal_auth.MALAuth()


# ─── MALAuth: carregar estado ─────────────────────────────────────────────────

def test_auth_carrega_tokens_do_banco():
    a = _auth(expira=AGORA + timedelta(hours=1))
    assert a._access_token == "tok" and a._refresh_token == "ref"


def test_auth_sem_tokens_no_banco_nem_na_env_levanta_erro_claro(monkeypatch):
    monkeypatch.delenv("MAL_REFRESH_TOKEN", raising=False)
    with patch.object(mal_auth, "run_select", return_value=[]):
        with pytest.raises(RuntimeError, match="authorize_mal"):
            mal_auth.MALAuth()


def test_auth_faz_seed_da_env_e_grava_no_banco(monkeypatch):
    monkeypatch.setenv("MAL_ACCESS_TOKEN", "a1")
    monkeypatch.setenv("MAL_REFRESH_TOKEN", "r1")
    # Data SEM fuso: o código precisa assumir UTC, senão a conta de expiração quebra (spec 052).
    monkeypatch.setenv("MAL_TOKEN_EXPIRY", "2099-01-01T00:00:00")
    with patch.object(mal_auth, "run_select", return_value=[]), patch.object(mal_auth, "run_dml") as dml:
        a = mal_auth.MALAuth()
    assert a._expires_at.tzinfo is not None
    dml.assert_called_once()


def test_auth_data_de_expiracao_invalida_forca_renovacao(monkeypatch):
    monkeypatch.setenv("MAL_ACCESS_TOKEN", "a1")
    monkeypatch.setenv("MAL_REFRESH_TOKEN", "r1")
    monkeypatch.setenv("MAL_TOKEN_EXPIRY", "isso-nao-e-data")
    with patch.object(mal_auth, "run_select", return_value=[]), patch.object(mal_auth, "run_dml"):
        a = mal_auth.MALAuth()
    assert a._expires_at is None and a._is_expired() is True


# ─── MALAuth: validade e renovação ────────────────────────────────────────────

def test_token_longe_do_vencimento_nao_e_renovado():
    a = _auth(expira=AGORA + timedelta(hours=1))
    assert a._is_expired() is False
    with patch("requests.post", side_effect=AssertionError("não devia renovar")):
        assert a.get_access_token() == "tok"


def test_token_dentro_da_janela_de_5_minutos_conta_como_expirado():
    assert _auth(expira=AGORA + timedelta(seconds=60))._is_expired() is True


def test_renovacao_grava_o_novo_token_e_atualiza_a_memoria(monkeypatch):
    monkeypatch.setenv("MAL_CLIENT_ID", "cid")
    monkeypatch.setenv("MAL_CLIENT_SECRET", "sec")
    a = _auth(expira=AGORA - timedelta(minutes=1))
    novo = _resposta(200, {"access_token": "novo", "refresh_token": "novo-ref", "expires_in": 3600})
    with patch("requests.post", return_value=novo) as post, patch.object(mal_auth, "run_dml") as dml:
        assert a.get_access_token() == "novo"
    # O formato do pedido é form-urlencoded e leva o refresh_token ANTIGO.
    assert post.call_args.kwargs["data"]["refresh_token"] == "ref"
    # O novo refresh_token foi gravado no banco.
    assert dml.call_args.args[1]["refresh_token"] == "novo-ref"
    assert a._refresh_token == "novo-ref"


def test_renovacao_sem_credenciais_do_app_levanta_erro(monkeypatch):
    monkeypatch.delenv("MAL_CLIENT_ID", raising=False)
    monkeypatch.delenv("MAL_CLIENT_SECRET", raising=False)
    a = _auth(expira=AGORA - timedelta(minutes=1))
    with pytest.raises(RuntimeError, match="MAL_CLIENT_ID"):
        a.get_access_token()


def test_se_o_mal_recusar_a_renovacao_nada_e_gravado(monkeypatch):
    monkeypatch.setenv("MAL_CLIENT_ID", "cid")
    monkeypatch.setenv("MAL_CLIENT_SECRET", "sec")
    a = _auth(expira=AGORA - timedelta(minutes=1))
    erro = _resposta(400)
    erro.raise_for_status.side_effect = RuntimeError("400 invalid_grant")
    with patch("requests.post", return_value=erro), patch.object(mal_auth, "run_dml") as dml:
        with pytest.raises(RuntimeError):
            a.get_access_token()
    dml.assert_not_called()


def test_auth_header_usa_bearer():
    a = _auth(expira=AGORA + timedelta(hours=1))
    assert a.auth_header() == {"Authorization": "Bearer tok"}


# ─── mal_sync: helpers puros ──────────────────────────────────────────────────

@pytest.mark.parametrize("entrada, esperado", [
    ("Oshi no Ko", "oshi no ko"),
    ("Frieren: Beyond Journey's End", "frieren beyond journeys end"),
    ("  Pokémon  ", "pokemon"),
])
def test_norm_do_mal(entrada, esperado):
    assert mal_sync._norm(entrada) == esperado


def test_parse_mal_datetime_aceita_z_e_cai_para_agora_se_invalido():
    assert mal_sync._parse_mal_datetime("2026-10-01T12:00:00Z", 1) == datetime(2026, 10, 1, 12, tzinfo=timezone.utc)
    assert mal_sync._parse_mal_datetime("lixo", 1).tzinfo is not None


def test_parse_mal_date():
    assert mal_sync._parse_mal_date("2026-10-01") == date(2026, 10, 1)
    assert mal_sync._parse_mal_date(None) is None
    assert mal_sync._parse_mal_date("31/10/2026") is None


# ─── mal_sync: GET com retry ──────────────────────────────────────────────────

def _auth_falsa() -> MagicMock:
    a = MagicMock()
    a.auth_header.return_value = {"Authorization": "Bearer x"}
    return a


def test_mal_get_sucesso():
    with patch("requests.get", return_value=_resposta(200, {"data": []})):
        assert mal_sync._mal_get("https://x", _auth_falsa()) == {"data": []}


def test_mal_get_erro_permanente_devolve_none_sem_repetir():
    with patch("requests.get", return_value=_resposta(401)) as get:
        assert mal_sync._mal_get("https://x", _auth_falsa()) is None
    assert get.call_count == 1


def test_mal_get_tenta_de_novo_no_rate_limit_e_depois_acerta():
    respostas = [_resposta(429), _resposta(200, {"ok": 1})]
    with patch("requests.get", side_effect=respostas), patch.object(mal_sync.time, "sleep"):
        assert mal_sync._mal_get("https://x", _auth_falsa()) == {"ok": 1}


def test_mal_get_desiste_depois_de_todas_as_tentativas():
    with patch("requests.get", return_value=_resposta(503)) as get, patch.object(mal_sync.time, "sleep"):
        assert mal_sync._mal_get("https://x", _auth_falsa()) is None
    assert get.call_count == mal_sync._MAX_RETRIES


# ─── mal_sync: push (local → MAL) ─────────────────────────────────────────────

def test_push_sem_vinculo_com_o_mal_nao_faz_nada():
    assert mal_sync.push_list_status(None, status="assistindo") is False
    assert mal_sync.push_delete(0) is False


def test_push_sem_campos_para_enviar_nao_chama_o_mal():
    with patch.object(mal_sync, "MALAuth", side_effect=AssertionError("não devia autenticar")):
        assert mal_sync.push_list_status(123) is True


def test_push_arredonda_a_nota_para_inteiro_e_envia_form():
    with patch.object(mal_sync, "MALAuth", return_value=_auth_falsa()), \
         patch("requests.patch", return_value=_resposta(200)) as patch_http:
        assert mal_sync.push_list_status(123, score=7.5, num_watched_episodes=12) is True
    corpo = patch_http.call_args.kwargs["data"]
    assert corpo["score"] == "8" and corpo["num_watched_episodes"] == "12"


def test_push_devolve_false_quando_o_mal_recusa_ou_a_rede_cai():
    with patch.object(mal_sync, "MALAuth", return_value=_auth_falsa()):
        with patch("requests.patch", return_value=_resposta(500, texto="erro")):
            assert mal_sync.push_list_status(1, score=5) is False
        with patch("requests.patch", side_effect=ConnectionError("sem rede")):
            # Best-effort: nunca propaga a exceção para a tool que chamou.
            assert mal_sync.push_list_status(1, score=5) is False


def test_push_delete_trata_404_como_sucesso():
    with patch.object(mal_sync, "MALAuth", return_value=_auth_falsa()):
        with patch("requests.delete", return_value=_resposta(404)):
            assert mal_sync.push_delete(5) is True
        with patch("requests.delete", return_value=_resposta(500)):
            assert mal_sync.push_delete(5) is False
