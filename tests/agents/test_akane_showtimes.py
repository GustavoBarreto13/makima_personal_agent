"""Testes do motor de sessões de cinema (spec 086) — sem rede e sem banco."""

import json
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

from agents.akane.showtimes import ingresso
from agents.akane.showtimes.cache import CacheProgramacao
from agents.akane.showtimes.filters import filme_casa, filtrar, validar_hora
from agents.akane.showtimes.models import Sessao
from agents.akane.showtimes.sources import FonteIndisponivel
from agents.akane.showtimes.text import normalizar

FIXTURE = Path(__file__).parent / "akane" / "fixtures" / "ingresso_sessions.json"
TZ = ZoneInfo("America/Sao_Paulo")


def _sessao(filme="Duna", horario="20:00", data="2026-12-15", cinema="Eldorado", sala="Sala 1", original="") -> Sessao:
    return Sessao(cinema, "1", filme, original, None, data, horario, sala, "Legendado", "http://x")


def test_normalizar_tira_acento_caixa_e_pontuacao():
    assert normalizar("  DÚNA: Parte Dois! ") == "duna parte dois"
    assert normalizar(None) == ""


def test_filme_casa_titulo_local_e_original():
    s = _sessao("Duna: Parte Dois", original="Dune: Part Two")
    assert filme_casa(s, "duna") and filme_casa(s, "DUNE") and not filme_casa(s, "batman")


def test_hora_minima_e_ordenacao():
    sessoes = [_sessao(horario="21:00"), _sessao(horario="16:00"), _sessao(horario="18:30")]
    assert [s.horario for s in filtrar(sessoes, hora_minima="18:00")] == ["18:30", "21:00"]


def test_hora_invalida_levanta_erro():
    with pytest.raises(ValueError):
        validar_hora("25:99")
    assert validar_hora("9:05") == "09:05"


def test_esconde_sessoes_que_ja_passaram_so_hoje():
    agora = datetime(2026, 12, 15, 19, 0, tzinfo=TZ)
    sessoes = [_sessao(horario="18:00"), _sessao(horario="20:00"), _sessao(horario="10:00", data="2026-12-16")]
    horarios = [(s.data, s.horario) for s in filtrar(sessoes, agora=agora)]
    assert horarios == [("2026-12-15", "20:00"), ("2026-12-16", "10:00")]  # amanhã às 10h continua valendo


def test_parser_com_resposta_real():
    payload = json.loads(FIXTURE.read_text(encoding="utf-8"))
    sessoes = ingresso.parse_sessoes(payload, "409", "Cinemark Eldorado", "2026-12-15")
    assert sessoes, "a fixture deveria ter sessões"
    assert all(s.cinema == "Cinemark Eldorado" and s.horario and s.link_compra for s in sessoes)
    # Sessão de madrugada: listada no dia 15 mas acontece de fato no dia 16
    madrugada = [s for s in sessoes if s.horario == "00:01"]
    assert madrugada and madrugada[0].data == "2026-12-16"
    # Lotada vira disponivel=False em vez de sumir
    assert any(not s.disponivel for s in sessoes)


def test_parser_tolera_lixo_e_rejeita_formato_errado():
    lixo = [{"date": "2026-12-15", "movies": [{"title": "X", "rooms": [{"sessions": [{"room": "S1"}, {"time": "20:00", "room": "S2"}]}]}]}]
    sessoes = ingresso.parse_sessoes(lixo, "1", "Cine", "2026-12-15")
    assert [s.horario for s in sessoes] == ["20:00"]  # a sem horário foi descartada
    with pytest.raises(FonteIndisponivel):
        ingresso.parse_sessoes({"erro": 1}, "1", "Cine", "2026-12-15")


def test_cache_expira_e_acha_por_ref():
    agora = [0.0]
    cache = CacheProgramacao(ttl_segundos=10, relogio=lambda: agora[0])
    s = _sessao()
    cache.guardar(("ingresso", "1", "2026-12-15"), [s])
    assert cache.obter(("ingresso", "1", "2026-12-15")) == [s]
    assert cache.achar_sessao(s.sessao_ref) == s
    agora[0] = 11.0
    assert cache.obter(("ingresso", "1", "2026-12-15")) is None
    assert cache.achar_sessao(s.sessao_ref) is None


def test_sessao_ref_e_estavel_e_distingue_salas():
    assert _sessao().sessao_ref == _sessao().sessao_ref
    assert _sessao(sala="Sala 1").sessao_ref != _sessao(sala="Sala 2").sessao_ref


def test_get_json_repete_e_desiste(monkeypatch):
    chamadas = []

    class Resp:
        status_code = 500

    monkeypatch.setattr(ingresso.requests, "get", lambda *a, **k: chamadas.append(1) or Resp())
    monkeypatch.setattr(ingresso.time, "sleep", lambda s: None)
    with pytest.raises(FonteIndisponivel):
        ingresso._get_json("/x")
    assert len(chamadas) == ingresso.TENTATIVAS
