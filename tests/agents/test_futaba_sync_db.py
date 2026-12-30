"""Fluxos completos de sincronização Steam/Xbox da Futaba: respostas simuladas + PostgreSQL descartável.

As respostas falsas seguem o formato real das APIs (GetRecentlyPlayedGames/GetOwnedGames/GetPlayerAchievements da
Steam; TitleHub e UserStats da Xbox Live). Nada sai para a internet.
"""
import os
import time
from datetime import datetime, timedelta, timezone
from unittest.mock import MagicMock, patch

import pytest

pytestmark = pytest.mark.skipif(not os.environ.get("FUTABA_TEST_DATABASE_URL"), reason="Banco descartável não configurado")


@pytest.fixture
def db(monkeypatch):
    """Banco limpo, credenciais falsas e enriquecimento externo (IGDB) desligado."""
    monkeypatch.setenv("DATABASE_URL", os.environ["FUTABA_TEST_DATABASE_URL"])
    monkeypatch.setenv("DB_POOL_ENABLED", "false")
    monkeypatch.setenv("STEAM_API_KEY", "fake")
    monkeypatch.setenv("STEAM_ID64", "7656")
    from agents.db import run_dml
    from agents.futaba import schema

    assert schema.ensure_schema(force=True)
    run_dml("TRUNCATE play_logs, games CASCADE")
    run_dml("DELETE FROM steam_sync_state")
    run_dml("DELETE FROM xbox_sync_state")
    with patch("agents.futaba.steam_sync.enrich_game_metadata", return_value={}), patch(
        "agents.futaba.xbox_sync.enrich_game_metadata", return_value={}
    ):
        yield


def _resp(payload, status=200):
    r = MagicMock()
    r.status_code = status
    r.json.return_value = payload
    r.raise_for_status.side_effect = None if status < 400 else RuntimeError(f"HTTP {status}")
    return r


# ─────────────────────────── Steam ───────────────────────────

class SteamApi:
    """Falsa Web API da Steam: ``games`` é o que a loja devolve; ``achievements`` por appid."""

    def __init__(self):
        self.games: list[dict] = []
        self.achievements: dict[int, list[int]] = {}
        self.down = False

    def get(self, url, params=None, timeout=None, **_):
        if self.down:
            raise RuntimeError("Steam fora do ar")
        if "GetPlayerAchievements" in url:
            achs = self.achievements.get(int(params["appid"]))
            if achs is None:
                return _resp({}, 400)
            return _resp({"playerstats": {"achievements": [{"achieved": a} for a in achs]}})
        games = self.games
        if "GetRecentlyPlayedGames" in url:
            # Igual à Steam real: a consulta de "jogados recentemente" não diz QUANDO foi a última partida.
            games = [{k: v for k, v in g.items() if k != "rtime_last_played"} for g in games]
        return _resp({"response": {"game_count": len(games), "games": games}})


@pytest.fixture
def steam(db):
    from agents.futaba import steam_sync

    api = SteamApi()
    with patch.object(steam_sync.requests, "get", api.get):
        yield api, steam_sync


def _game(titulo):
    from agents.db import run_select

    rows = run_select("SELECT * FROM games WHERE title = %s", (titulo,))
    assert len(rows) == 1, rows
    return rows[0]


def test_steam_primeira_vez_cria_jogos_sem_inventar_sessoes(steam):
    from agents.db import run_select

    api, mod = steam
    ontem, ha_dois_meses = int(time.time()) - 86400, int(time.time()) - 60 * 86400
    api.games = [
        {"appid": 1, "name": "Hades", "playtime_forever": 600, "rtime_last_played": ontem},
        {"appid": 2, "name": "Nunca Joguei", "playtime_forever": 0},
        {"appid": 3, "name": "Jogo Antigo", "playtime_forever": 900, "rtime_last_played": ha_dois_meses},
    ]
    res = mod.sync_steam(full=True)
    assert res["status"] == "ok" and res["created"] == 3 and res["logs_recorded"] == 0
    assert _game("Jogo Antigo")["status"] == "biblioteca"   # tem horas, mas não foi jogado nos últimos 14 dias
    assert _game("Hades")["status"] == "jogando" and _game("Hades")["steam_minutes"] == 600
    assert _game("Nunca Joguei")["status"] == "biblioteca"
    assert run_select("SELECT id FROM play_logs") == []


def test_steam_delta_acumula_no_dia_e_ignora_menos_de_5_min(steam):
    from agents.db import run_select

    api, mod = steam
    api.games = [{"appid": 1, "name": "Hades", "playtime_forever": 600}]
    mod.sync_steam()
    api.games[0]["playtime_forever"] = 603            # delta 3 < 5: sem sessão
    mod.sync_steam()
    assert run_select("SELECT id FROM play_logs") == []
    api.games[0]["playtime_forever"] = 640            # delta 40 desde o snapshot anterior (600→603 não alterou o snapshot? alterou)
    mod.sync_steam()
    api.games[0]["playtime_forever"] = 670
    mod.sync_steam()
    logs = run_select("SELECT duration_minutes, source FROM play_logs")
    assert len(logs) == 1 and logs[0]["source"] == "steam_sync" and logs[0]["duration_minutes"] == 67
    mod.sync_steam()                                    # repetir sem mudança é idempotente
    assert run_select("SELECT duration_minutes FROM play_logs")[0]["duration_minutes"] == 67


def test_steam_sessao_fica_no_dia_em_que_comecou(steam):
    """Jogou das 23h20 às 0h20 e a sincronização só rodou depois: a sessão é do dia em que começou."""
    from agents.db import run_select

    api, mod = steam
    api.games = [{"appid": 1, "name": "Hades", "playtime_forever": 600}]
    mod.sync_steam()
    # A Steam informa o FIM da partida: 0h20 de 10/11 em São Paulo (03h20 em UTC).
    fim = datetime(2026, 11, 10, 3, 20, tzinfo=timezone.utc)
    api.games[0].update(playtime_forever=660, rtime_last_played=int(fim.timestamp()))
    mod.sync_steam()
    assert str(run_select("SELECT played_date FROM play_logs")[0]["played_date"]) == "2026-11-09"


def test_steam_conquistas_100_por_cento(steam):
    api, mod = steam
    api.games = [{"appid": 1, "name": "Celeste", "playtime_forever": 300}]
    api.achievements[1] = [1, 1, 1]
    mod.sync_steam()
    g = _game("Celeste")
    assert (g["achievements_unlocked"], g["achievements_total"], g["completed_100"]) == (3, 3, True)
    assert g["date_completed_100"] is not None


def test_steam_jogo_apagado_nao_ressuscita(steam):
    from agents.db import run_dml, run_select

    api, mod = steam
    api.games = [{"appid": 1, "name": "Hades", "playtime_forever": 600}]
    mod.sync_steam()
    run_dml("UPDATE games SET deleted = TRUE WHERE title = 'Hades'")
    api.games[0]["playtime_forever"] = 900
    res = mod.sync_steam()
    assert res["skipped_deleted"] == 1
    rows = run_select("SELECT deleted, steam_minutes FROM games")
    assert len(rows) == 1 and rows[0]["deleted"] is True and rows[0]["steam_minutes"] == 600
    assert run_select("SELECT id FROM play_logs") == []


def test_steam_falha_da_api_nao_altera_nada_e_registra_erro(steam):
    from agents.db import run_select

    api, mod = steam
    api.games = [{"appid": 1, "name": "Hades", "playtime_forever": 600}]
    mod.sync_steam()
    api.down = True
    res = mod.sync_steam()
    assert res["status"] == "error"
    state = run_select("SELECT last_error, playtime_snapshot FROM steam_sync_state WHERE id = 1")[0]
    assert "Steam fora do ar" in state["last_error"] and state["playtime_snapshot"] == {"1": 600}
    assert _game("Hades")["steam_minutes"] == 600
    api.down = False
    assert mod.sync_steam()["status"] == "ok"
    assert run_select("SELECT last_error FROM steam_sync_state WHERE id = 1")[0]["last_error"] is None


def test_steam_funde_com_jogo_ja_criado_manualmente(steam):
    from agents.futaba import tools

    api, mod = steam
    with patch.object(tools, "_touch_calendar"):
        manual = tools.add_game(title="Hades", enrich_metadata=False, platform_played="xbox")["game"]
    api.games = [{"appid": 1, "name": "Hades", "playtime_forever": 120}]
    res = mod.sync_steam()
    assert res["created"] == 0 and res["updated"] == 1
    g = _game("Hades")
    assert g["id"] == manual["id"] and g["steam_appid"] == 1 and g["platform_played"] == "ambos"


# ─────────────────────────── Xbox ───────────────────────────

TITLES = {"titles": [
    {"titleId": "100", "name": "Halo Infinite", "type": "Game", "serviceConfigId": "scid-halo", "devices": ["XboxSeries"],
     "titleHistory": {"lastTimePlayed": "2026-01-10T12:00:00Z"},
     "achievement": {"currentAchievements": 10, "totalAchievements": 10, "currentGamerscore": 1000, "totalGamerscore": 1000, "progressPercentage": 100}},
    {"titleId": "200", "name": "Netflix", "type": "App", "devices": ["XboxSeries"]},
    {"titleId": "300", "name": "Fable 2", "type": "Game", "serviceConfigId": "scid-x360", "devices": ["Xbox360"],
     "titleHistory": {"lastTimePlayed": (datetime.now(timezone.utc) - timedelta(days=1)).isoformat()},
     "achievement": {"currentAchievements": 1, "totalAchievements": 50, "currentGamerscore": 10, "totalGamerscore": 1000, "progressPercentage": 2}},
]}


class XboxApi:
    """Falsas TitleHub (GET) e UserStats (POST) da Xbox Live."""

    def __init__(self):
        self.titles = TITLES
        self.minutes = {"scid-halo": 300}      # o Xbox 360 não tem MinutesPlayed
        self.hub_down = False
        self.stats_down = False

    def get(self, url, headers=None, timeout=None, **_):
        assert "titlehub.xboxlive.com" in url and headers["x-xbl-contract-version"] == "2"
        return _resp({}, 503) if self.hub_down else _resp(self.titles)

    def post(self, url, json=None, headers=None, timeout=None, **_):
        assert "userstats.xboxlive.com/batch" in url and json["arrangebyfield"] == "xuid"
        if self.stats_down:
            return _resp({}, 500)
        stats = [{"scid": s, "name": "MinutesPlayed", "value": str(m)} for s, m in self.minutes.items()]
        return _resp({"groups": [], "statlistscollection": [{"xuid": "1", "stats": stats}]})


@pytest.fixture
def xbox(db):
    from agents.db import run_dml
    from agents.futaba import xbox_sync

    run_dml("INSERT INTO xbox_sync_state (id, refresh_token, xuid, gamertag) VALUES (1, 'rt', '1', 'Gus')")
    auth = MagicMock(is_authorized=True, xuid="1")
    auth.get_xsts_header.return_value = {"Authorization": "XBL3.0 x=u;t"}
    api = XboxApi()
    with patch.object(xbox_sync, "XboxAuth", return_value=auth), patch.object(xbox_sync.requests, "get", api.get), patch.object(
        xbox_sync.requests, "post", api.post
    ):
        yield api, xbox_sync


def test_xbox_ignora_apps_e_aceita_xbox_360_sem_minutos(xbox):
    api, mod = xbox
    res = mod.sync_xbox()
    assert res["status"] == "ok" and res["created"] == 2 and res["skipped_apps"] == 1
    halo, fable = _game("Halo Infinite"), _game("Fable 2")
    assert halo["xbox_minutes"] == 300 and halo["completed_100"] is True and halo["gamerscore_unlocked"] == 1000
    # Só o jogado nos últimos 14 dias entra como "jogando"; o antigo vai para a biblioteca
    assert halo["status"] == "biblioteca"
    assert fable["xbox_minutes"] == 0 and fable["achievements_total"] == 50 and fable["status"] == "jogando"


def test_xbox_delta_gera_sessao_apenas_na_segunda_passada(xbox):
    from agents.db import run_select

    api, mod = xbox
    mod.sync_xbox()
    assert run_select("SELECT id FROM play_logs") == []
    api.minutes["scid-halo"] = 345
    assert mod.sync_xbox()["logs_recorded"] == 1
    assert run_select("SELECT duration_minutes, source FROM play_logs")[0]["duration_minutes"] == 45
    mod.sync_xbox()                                      # sem mudança: nada novo
    assert run_select("SELECT duration_minutes FROM play_logs")[0]["duration_minutes"] == 45


def test_xbox_sessao_fica_no_dia_jogado_e_nao_no_da_sincronizacao(xbox):
    """Bug de 30/12/2026: o que foi jogado ontem à noite aparecia no dia em que a sincronização rodou."""
    from agents.db import run_select

    api, mod = xbox
    mod.sync_xbox()
    assert str(_game("Halo Infinite")["last_played_date"]) == "2026-01-10"   # antes: o dia da importação
    # A Xbox informa o COMEÇO da partida: 23h30 de 11/01 em São Paulo já é dia 12 em UTC.
    halo = {**TITLES["titles"][0], "titleHistory": {"lastTimePlayed": "2026-01-12T02:30:00.1234567Z"}}
    api.titles = {"titles": [halo]}
    api.minutes["scid-halo"] = 345
    mod.sync_xbox()
    assert str(run_select("SELECT played_date FROM play_logs")[0]["played_date"]) == "2026-01-11"
    assert str(_game("Halo Infinite")["last_played_date"]) == "2026-01-11"


def test_xbox_funde_com_jogo_da_steam_e_soma_horas_hibridas(xbox):
    from agents.db import run_dml
    from agents.futaba import tools

    api, mod = xbox
    with patch.object(tools, "_touch_calendar"):
        g = tools.add_game(title="Halo Infinite", enrich_metadata=False, platform_played="steam", steam_appid=9)["game"]
    run_dml("UPDATE games SET steam_minutes = 100 WHERE id = %s", (g["id"],))
    res = mod.sync_xbox()
    assert res["created"] == 1 and res["updated"] == 1          # Halo funde; só Fable é nova
    got = _game("Halo Infinite")
    assert got["id"] == g["id"] and got["platform_played"] == "ambos" and got["xbox_title_id"] == "100"
    assert tools.get_game_detail(g["id"])["game"]["total_minutes"] == 400   # 100 (Steam) + 300 (Xbox)


def test_xbox_jogo_apagado_nao_ressuscita(xbox):
    from agents.db import run_dml, run_select

    api, mod = xbox
    mod.sync_xbox()
    run_dml("UPDATE games SET deleted = TRUE WHERE title = 'Halo Infinite'")
    api.minutes["scid-halo"] = 500
    assert mod.sync_xbox()["skipped_deleted"] == 1
    assert run_select("SELECT deleted, xbox_minutes FROM games WHERE title = 'Halo Infinite'")[0] == {"deleted": True, "xbox_minutes": 300}


def test_xbox_userstats_fora_do_ar_nao_apaga_horas(xbox):
    api, mod = xbox
    mod.sync_xbox()
    api.stats_down = True
    assert mod.sync_xbox()["status"] == "ok"
    assert _game("Halo Infinite")["xbox_minutes"] == 300


def test_xbox_titlehub_fora_do_ar_registra_erro(xbox):
    from agents.db import run_select

    api, mod = xbox
    api.hub_down = True
    assert mod.sync_xbox()["status"] == "error"
    assert "Falha ao consultar Xbox Live" in run_select("SELECT last_error FROM xbox_sync_state WHERE id = 1")[0]["last_error"]


# ─────────────────────────── Agendamento ───────────────────────────

def test_jobs_a_cada_6h_e_independentes():
    from apscheduler.triggers.interval import IntervalTrigger
    from scheduler import jobs
    from scheduler.registry import JOBS

    por_nome = {j.name: j for j in JOBS}
    for nome in ("futaba_steam_sync", "futaba_xbox_sync"):
        trig = por_nome[nome].trigger
        assert isinstance(trig, IntervalTrigger) and trig.interval.total_seconds() == 6 * 3600
    assert por_nome["futaba_steam_sync"].func is not por_nome["futaba_xbox_sync"].func

    chamadas = []
    with patch("agents.futaba.steam_sync.get_steam_sync_status", return_value={"configured": True}), patch(
        "agents.futaba.steam_sync.sync_steam", return_value={"status": "error", "message": "caiu"}
    ), patch("agents.futaba.xbox_sync.get_xbox_sync_status", return_value={"authorized": True}), patch(
        "agents.futaba.xbox_sync.sync_xbox", side_effect=lambda **k: chamadas.append("xbox") or {"status": "ok"}
    ):
        with pytest.raises(RuntimeError):
            jobs.run_futaba_steam_sync()                 # a Steam falha...
        jobs.run_futaba_xbox_sync()                      # ...e a Xbox roda do mesmo jeito
    assert chamadas == ["xbox"]


def test_jobs_sem_credenciais_nao_fazem_nada():
    from scheduler import jobs

    with patch("agents.futaba.steam_sync.get_steam_sync_status", return_value={"configured": False}), patch(
        "agents.futaba.steam_sync.sync_steam"
    ) as s, patch("agents.futaba.xbox_sync.get_xbox_sync_status", return_value={"authorized": False}), patch(
        "agents.futaba.xbox_sync.sync_xbox"
    ) as x:
        jobs.run_futaba_steam_sync()
        jobs.run_futaba_xbox_sync()
    s.assert_not_called()
    x.assert_not_called()


def test_mesmo_jogo_xbox_depois_steam_funde_pelo_igdb(xbox):
    """Steam e Xbox com títulos diferentes mas o mesmo IGDB viram UM jogo (antes: erro de índice único)."""
    from agents.db import run_select
    from agents.futaba import steam_sync

    api, xmod = xbox
    meta = {"igdb_id": 4242, "title": "Halo Infinite"}
    # 1) Xbox cria "Halo Infinite"; 2) Steam traz o mesmo jogo com outro nome ("Halo Infinite: Edição Steam")
    with patch.object(xmod, "enrich_game_metadata", return_value=meta), patch.object(steam_sync, "enrich_game_metadata", return_value=meta):
        xmod.sync_xbox(full=True)
        sapi = SteamApi()
        sapi.games = [{"appid": 77, "name": "Halo Infinite: Edição Steam", "playtime_forever": 120}]
        with patch.object(steam_sync.requests, "get", sapi.get):
            res = steam_sync.sync_steam(full=True)
    assert res["status"] == "ok" and res["created"] == 0 and res["updated"] == 1
    rows = run_select("SELECT title, steam_appid, xbox_title_id, platform_played FROM games WHERE igdb_id = 4242")
    assert len(rows) == 1 and rows[0]["steam_appid"] == 77 and rows[0]["xbox_title_id"] == "100"
    assert rows[0]["platform_played"] == "ambos"


def test_mesmo_jogo_steam_depois_xbox_funde_pelo_igdb(xbox):
    """Ordem inversa (a de produção): a Steam já criou o jogo e a Xbox traz o mesmo com outro nome."""
    from agents.db import run_select
    from agents.futaba import steam_sync

    api, xmod = xbox
    meta = {"igdb_id": 4242, "title": "Halo Infinite"}
    sapi = SteamApi()
    sapi.games = [{"appid": 77, "name": "Halo Infinite: Edição Steam", "playtime_forever": 120}]
    with patch.object(xmod, "enrich_game_metadata", return_value=meta), patch.object(steam_sync, "enrich_game_metadata", return_value=meta):
        with patch.object(steam_sync.requests, "get", sapi.get):
            steam_sync.sync_steam(full=True)
        res = xmod.sync_xbox(full=True)          # antes: UniqueViolation em idx_games_igdb
    assert res["status"] == "ok"
    rows = run_select("SELECT steam_appid, xbox_title_id, platform_played FROM games WHERE igdb_id = 4242")
    assert len(rows) == 1 and rows[0]["steam_appid"] == 77 and rows[0]["xbox_title_id"] == "100"
    assert rows[0]["platform_played"] == "ambos"


def test_xbox_dois_titulos_fundidos_nao_geram_sessao_falsa(xbox):
    """Edição Xbox One e edição PC do mesmo jogo: horas de um título não viram "jogou hoje" no outro."""
    from agents.db import run_select

    api, mod = xbox
    api.titles = {"titles": [
        {"titleId": "100", "name": "Halo Infinite", "type": "Game", "serviceConfigId": "scid-halo", "devices": ["XboxSeries"]},
        {"titleId": "101", "name": "Halo Infinite (PC)", "type": "Game", "serviceConfigId": "scid-halo-pc", "devices": ["PC"]},
    ]}
    api.minutes = {"scid-halo": 300, "scid-halo-pc": 9000}
    with patch.object(mod, "enrich_game_metadata", return_value={"igdb_id": 999, "title": "Halo Infinite"}):
        res = mod.sync_xbox(full=True)
    assert res["status"] == "ok" and res["created"] == 1 and res["updated"] == 1
    assert res["logs_recorded"] == 0 and run_select("SELECT id FROM play_logs") == []   # antes: sessão falsa de 8.700 min
