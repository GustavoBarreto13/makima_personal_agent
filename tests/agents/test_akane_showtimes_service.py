"""Testes do serviço de sessões (spec 086) — banco e rede são substituídos por "dublês".

Os testes de banco real (`alerts`) só rodam quando há `DATABASE_URL`.
"""

import os
from datetime import date, datetime
from zoneinfo import ZoneInfo

import pytest

from agents.akane.showtimes import service
from agents.akane.showtimes.cache import CACHE
from agents.akane.showtimes.models import Sessao
from agents.akane.showtimes.sources import FonteIndisponivel

TZ = ZoneInfo("America/Sao_Paulo")
HOJE = datetime(2026, 12, 15, 17, 0, tzinfo=TZ)

ELDORADO = {"id": 1, "source": "ingresso", "external_id": "409", "city_id": "1", "name": "Cinemark Eldorado", "alias": "eldorado", "chain": "Cinemark"}
PAULISTA = {"id": 2, "source": "ingresso", "external_id": "775", "city_id": "1", "name": "Cinemark Paulista", "alias": None, "chain": "Cinemark"}


def _s(cinema, cid, filme, horario, original="", ano=2024, data="2026-12-15"):
    return Sessao(cinema, cid, filme, original, ano, data, horario, "Sala 1", "Legendado", "http://compra")


class FonteFalsa:
    """Fonte de mentira: devolve sessões prontas, ou falha para um cinema específico."""

    def __init__(self, falha_em=None):
        self.chamadas = []
        self.falha_em = falha_em

    def buscar(self, cinema, data):
        self.chamadas.append((cinema["external_id"], data))
        if cinema["external_id"] == self.falha_em:
            raise FonteIndisponivel("fora do ar")
        if cinema["external_id"] == "409":
            return [_s("Cinemark Eldorado", "409", "Duna: Parte Dois", "16:00", "Dune: Part Two"),
                    _s("Cinemark Eldorado", "409", "Duna: Parte Dois", "20:30", "Dune: Part Two"),
                    _s("Cinemark Eldorado", "409", "Outro Filme", "21:00")]
        return [_s("Cinemark Paulista", "775", "Duna: Parte Dois", "19:00", "Dune: Part Two")]


@pytest.fixture(autouse=True)
def _ambiente(monkeypatch):
    """Cinemas e watchlist falsos + cache limpo, para os testes não dependerem de nada externo."""
    CACHE.limpar()
    monkeypatch.setattr(service.cinemas_db, "resolver", lambda nomes: [
        c for c in (ELDORADO, PAULISTA)
        if not nomes or any(n.lower() in (c["name"] + (c["alias"] or "")).lower() for n in nomes)])
    monkeypatch.setattr(service, "_watchlist", lambda: [{"id": "m1", "title": "Dune: Part Two", "year": 2024}])
    fonte = FonteFalsa()
    monkeypatch.setattr(service, "get_source", lambda nome: fonte)
    return fonte


def test_busca_filtra_filme_hora_e_passadas(_ambiente):
    r = service.buscar_sessoes("duna", None, "18:00", agora=HOJE)
    assert r["ok"] and r["data"] == "2026-12-15"
    # 16:00 sai (hora mínima e já passou), "Outro Filme" sai (não é duna)
    assert [(s["cinema"], s["horario"]) for s in r["sessoes"]] == [("Cinemark Paulista", "19:00"), ("Cinemark Eldorado", "20:30")]
    assert r["na_watchlist"] == ["Dune: Part Two"]  # casou pelo título original da Ingresso


def test_filtro_de_cinema_por_apelido(_ambiente):
    r = service.buscar_sessoes("duna", cinemas=["eldorado"], agora=HOJE)
    assert {s["cinema"] for s in r["sessoes"]} == {"Cinemark Eldorado"}


def test_falha_em_um_cinema_nao_derruba_os_outros(monkeypatch):
    fonte = FonteFalsa(falha_em="409")
    monkeypatch.setattr(service, "get_source", lambda nome: fonte)
    r = service.buscar_sessoes("duna", agora=HOJE)
    assert r["ok"] and [s["cinema"] for s in r["sessoes"]] == ["Cinemark Paulista"]
    assert r["avisos"] and "Eldorado" in r["avisos"][0]


def test_cache_evita_segunda_chamada(_ambiente):
    service.buscar_sessoes("duna", agora=HOJE)
    n = len(_ambiente.chamadas)
    service.buscar_sessoes("outro", agora=HOJE)
    assert len(_ambiente.chamadas) == n
    service.buscar_sessoes("outro", agora=HOJE, usar_cache=False)
    assert len(_ambiente.chamadas) == 2 * n


def test_data_e_hora_invalidas_dao_erro_com_hint():
    assert service.buscar_sessoes(data="15/12/2026")["ok"] is False
    erro = service.buscar_sessoes(hora_minima="99:00")
    assert erro["ok"] is False and erro["hint"]


def test_sem_favoritos_orienta_o_usuario(monkeypatch):
    monkeypatch.setattr(service.cinemas_db, "resolver", lambda nomes: [])
    r = service.buscar_sessoes("duna")
    assert r["ok"] is False and "descobrir_cinemas" in r["hint"]


def test_watchlist_em_cartaz_agrupa_por_filme(_ambiente):
    r = service.filmes_da_watchlist_em_cartaz(dias=1, agora=HOJE)
    assert r["ok"] and len(r["filmes"]) == 1
    assert r["filmes"][0]["movie_id"] == "m1" and r["filmes"][0]["total_sessoes"] == 2  # 19:00 e 20:30 (16:00 já passou)


def test_casar_com_watchlist_respeita_ano():
    wl = [{"id": "m1", "title": "Dune", "year": 1984}]
    assert service.casar_com_watchlist(_s("C", "1", "Dune", "20:00", ano=2021), wl) is None
    assert service.casar_com_watchlist(_s("C", "1", "Dune", "20:00", ano=1984), wl)["id"] == "m1"


def test_agendar_sessao_cria_evento_na_kaguya(_ambiente, monkeypatch):
    service.buscar_sessoes("duna", agora=HOJE)
    ref = CACHE.achar_sessao  # só para garantir que o cache está povoado
    sessao = next(s for s in CACHE.obter(("ingresso", "409", "2026-12-15")) if s.horario == "20:30")
    criadas = []
    import agents.kaguya.tools_tasks as tt
    monkeypatch.setattr(tt, "create_task", lambda **kw: criadas.append(kw) or {"status": "ok", "id": 77})
    r = service.agendar_sessao(sessao.sessao_ref, 45)
    assert r["ok"] and r["tarefa_id"] == 77
    assert criadas[0]["type"] == "event" and criadas[0]["due_time"] == "20:30" and criadas[0]["reminder_lead_min"] == 45
    assert "http://compra" in criadas[0]["description"]


def test_agendar_sessao_expirada_da_hint():
    r = service.agendar_sessao("naoexiste")
    assert r["ok"] is False and "de novo" in r["hint"]


@pytest.mark.skipif(not os.environ.get("DATABASE_URL"), reason="precisa de PostgreSQL")
def test_alerts_avisa_uma_vez_e_reaviza_depois_de_30_dias():
    from agents.akane.showtimes import alerts
    from agents.db import run_dml, run_select
    from tests.agents.db_testing import banco_temporario

    with banco_temporario("akane_showtimes_pytest", ["agents/akane/schema_pg.sql"]):
        run_dml("INSERT INTO movies (id, title, normalizado) VALUES ('m1', 'Dune', 'dune')")
        item = [{"movie_id": "m1", "titulo": "Dune"}]
        hoje = date(2026, 12, 15)
        assert alerts.filmes_novos(item, hoje) == item
        alerts.registrar(item, item, hoje)
        assert alerts.filmes_novos(item, date(2026, 12, 16)) == []          # não repete
        alerts.registrar(item, [], date(2026, 12, 16))                      # renova last_seen
        assert run_select("SELECT last_seen_on FROM akane_showtime_alerts")[0]["last_seen_on"] == date(2026, 12, 16)
        assert alerts.filmes_novos(item, date(2027, 2, 1)) == item          # sumiu >30 dias e voltou


# ── Proximidade ("estou na região da Paulista") ──────────────────────────────

CINEMAS_SP = [
    {"external_id": "775", "name": "Cinemark Paulista", "chain": "Cinemark", "bairro": "Bela Vista", "endereco": "R Treze de maio 1947",
     "lat": -23.57048, "lng": -46.64354, "tem_sessao": True, "city_id": "1", "favorito": True},
    {"external_id": "409", "name": "Cinemark Eldorado", "chain": "Cinemark", "bairro": "Pinheiros", "endereco": "Av Rebouças 3970",
     "lat": -23.5726, "lng": -46.6962, "tem_sessao": True, "city_id": "1", "favorito": False},
    {"external_id": "999", "name": "Cinema Longe", "chain": "X", "bairro": "Penha", "endereco": "Rua A 1",
     "lat": -23.5300, "lng": -46.5400, "tem_sessao": True, "city_id": "1", "favorito": False},
]


def test_geo_texto_vira_ponto_e_raio_filtra():
    from agents.akane.showtimes.geo import centro_por_texto, proximos
    lat, lng, base = centro_por_texto("estou na região da Paulista", CINEMAS_SP)
    assert base == ["Cinemark Paulista"]
    nomes = [c["name"] for c in proximos(CINEMAS_SP, lat, lng, raio_km=6)]
    assert nomes == ["Cinemark Paulista", "Cinemark Eldorado"]  # o da Penha fica fora do raio
    assert centro_por_texto("lugar inexistente", CINEMAS_SP) is None
    assert centro_por_texto("região da", CINEMAS_SP) is None  # só enfeite, nada para procurar


def test_buscar_sessoes_perto_de_usa_cinemas_nao_favoritos(monkeypatch, _ambiente):
    monkeypatch.setattr(service.cinemas_db, "descobrir", lambda *a, **k: CINEMAS_SP)
    r = service.buscar_sessoes("duna", perto_de="região da Paulista", raio_km=6, agora=HOJE)
    assert r["ok"] and r["perto"]["cinemas"][0]["nome"] == "Cinemark Paulista"
    assert r["perto"]["cinemas"][0]["distancia_km"] == 0.0
    assert {s["cinema"] for s in r["sessoes"]} == {"Cinemark Eldorado", "Cinemark Paulista"}
    assert all("distancia_km" in s for s in r["sessoes"])


def test_perto_com_coordenadas_e_erros_amigaveis(monkeypatch, _ambiente):
    monkeypatch.setattr(service.cinemas_db, "descobrir", lambda *a, **k: CINEMAS_SP)
    ok = service.buscar_sessoes(latitude=-23.5705, longitude=-46.6435, raio_km=1, agora=HOJE)
    assert ok["ok"] and [c["nome"] for c in ok["perto"]["cinemas"]] == ["Cinemark Paulista"]
    longe = service.buscar_sessoes(latitude=-22.0, longitude=-43.0, agora=HOJE)
    assert longe["ok"] is False and "raio" in longe["hint"].lower()
    sem_lugar = service.buscar_sessoes(perto_de="xyzzy", agora=HOJE)
    assert sem_lugar["ok"] is False and "localização" in sem_lugar["hint"]


def test_sanear_coordenadas_corrige_sinal_e_descarta_outlier():
    from agents.akane.showtimes.geo import sanear_coordenadas
    bruto = [
        {"name": "A", "lat": -23.56, "lng": -46.65},
        {"name": "IMS (sem sinal)", "lat": -23.556, "lng": 46.66},
        {"name": "Belas Artes (outra cidade)", "lat": -21.17, "lng": -47.82},
        {"name": "D", "lat": -23.57, "lng": -46.64},
        {"name": "Sem coordenada", "lat": None, "lng": None},
    ]
    r = {c["name"]: c for c in sanear_coordenadas(bruto)}
    assert r["IMS (sem sinal)"]["lng"] == -46.66
    assert r["Belas Artes (outra cidade)"]["lat"] is None
    assert r["Sem coordenada"]["lat"] is None


def test_paulista_prioriza_rua_e_nome_antes_de_bairro():
    from agents.akane.showtimes.geo import centro_por_texto
    cs = [
        {"name": "Reserva Cultural", "bairro": "Bela Vista", "chain": "", "endereco": "Av. Paulista 900", "lat": -23.565, "lng": -46.651},
        {"name": "Cinemark Paulista", "bairro": "Bela Vista", "chain": "Cinemark", "endereco": "R Treze de maio 1947", "lat": -23.570, "lng": -46.643},
        {"name": "Iguatemi", "bairro": "Jardim Paulista", "chain": "Cinemark", "endereco": "Av Faria Lima 2232", "lat": -23.576, "lng": -46.687},
    ]
    _, _, base = centro_por_texto("região da Paulista", cs)
    assert set(base) == {"Reserva Cultural", "Cinemark Paulista"}  # "Jardim Paulista" (bairro) fica de fora
