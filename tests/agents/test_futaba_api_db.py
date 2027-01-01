"""API real da Futaba (`/api/games/*`) com PostgreSQL descartável: paginação, edição, listas, runs, cofre e Desfazer."""
import os
import uuid
from unittest.mock import patch

import pytest

pytestmark = pytest.mark.skipif(not os.environ.get("FUTABA_TEST_DATABASE_URL"), reason="Banco descartável não configurado")


@pytest.fixture
def api(monkeypatch):
    """Cliente HTTP com login simulado, banco limpo e efeitos externos desligados."""
    monkeypatch.setenv("DATABASE_URL", os.environ["FUTABA_TEST_DATABASE_URL"])
    monkeypatch.setenv("DB_POOL_ENABLED", "false")
    from fastapi.testclient import TestClient
    from agents.db import run_dml
    from agents.futaba import schema, tools
    from agents.komi import schema as komi_schema
    from webapp.backend.deps import require_user
    from webapp.backend.main import app

    assert schema.ensure_schema(force=True) and komi_schema.ensure_schema(force=True)
    run_dml("TRUNCATE person_links, play_logs, games, people, game_lists CASCADE")
    run_dml("DELETE FROM xbox_sync_state")
    run_dml("DELETE FROM steam_sync_state")
    app.dependency_overrides[require_user] = lambda: {"email": "t@t"}
    with patch.object(tools, "_touch_calendar"), patch.object(tools, "_push_note"):
        yield TestClient(app)
    app.dependency_overrides.pop(require_user, None)


def _novo(api, titulo, **extra):
    r = api.post("/api/games", json={"title": titulo, "enrich_metadata": False, **extra})
    assert r.status_code == 200, r.text
    return r.json()["game"]


def test_paginacao_sem_teto_de_500(api):
    from agents.db import run_dml

    run_dml("INSERT INTO games (id, title, normalizado) SELECT 'g' || i, 'Jogo ' || lpad(i::text, 4, '0'), 'jogo ' || i FROM generate_series(1, 1203) i")
    vistos, offset = [], 0
    while True:
        page = api.get(f"/api/games?limit=500&offset={offset}&sort=title").json()
        assert page["total"] == 1203
        vistos += [g["id"] for g in page["games"]]
        offset += 500
        if not page["games"] or len(vistos) >= page["total"]:
            break
    assert len(vistos) == 1203 and len(set(vistos)) == 1203      # nada repetido nem perdido entre páginas


def test_patch_todos_os_campos_e_pessoas_pela_api(api):
    from agents.db import run_dml

    pid = str(uuid.uuid4())
    run_dml("INSERT INTO people (id, name, normalizado) VALUES (%s, 'Ana', 'ana')", (pid,))
    g = _novo(api, "Hades")
    r = api.patch(f"/api/games/{g['id']}", json={"status": "jogando", "rating": 4.5, "liked": True, "price_paid": 30,
                                                    "tags": ["roguelike"], "recommender_person_ids": [pid], "review": "bom"})
    assert r.status_code == 200 and r.json()["game"]["status"] == "jogando"
    detalhe = api.get(f"/api/games/{g['id']}").json()
    assert [p["name"] for p in detalhe["recommenders"]] == ["Ana"]
    # Nome inexistente → 400 com mensagem, nada alterado.
    ruim = api.patch(f"/api/games/{g['id']}", json={"liked": False, "recommender_person_names": ["Zé"]})
    assert ruim.status_code == 400 and "Não achei" in ruim.json()["detail"]
    assert api.get(f"/api/games/{g['id']}").json()["game"]["liked"] is True


def test_sessao_com_pessoas_aparece_na_ficha_e_edita(api):
    from agents.db import run_dml

    pid = str(uuid.uuid4())
    run_dml("INSERT INTO people (id, name, normalizado) VALUES (%s, 'Bia', 'bia')", (pid,))
    g = _novo(api, "It Takes Two")
    log = api.post("/api/games/logs", json={"game_id": g["id"], "duration_minutes": 90, "person_ids": [pid]}).json()["log"]
    assert api.get(f"/api/games/{g['id']}").json()["play_logs"][0]["people"][0]["name"] == "Bia"
    api.patch(f"/api/games/logs/{log['id']}", json={"person_ids": []})
    assert api.get(f"/api/games/{g['id']}").json()["play_logs"][0]["people"] == []
    # Desfazer: excluir e restaurar a sessão.
    assert api.delete(f"/api/games/logs/{log['id']}").status_code == 200
    assert api.get(f"/api/games/{g['id']}").json()["play_logs"] == []
    assert api.post(f"/api/games/logs/{log['id']}/restore").status_code == 200
    assert len(api.get(f"/api/games/{g['id']}").json()["play_logs"]) == 1


def test_sessao_soma_so_a_diferenca_e_nao_apaga_minutos_digitados(api):
    """Minutos digitados à mão sobrevivem a criar, editar, excluir e restaurar sessões, inclusive de loja."""
    from agents.futaba import tools

    gid = _novo(api, "Hades")["id"]
    minutos = lambda: api.get(f"/api/games/{gid}").json()["game"]["manual_minutes"]  # noqa: E731
    api.patch(f"/api/games/{gid}", json={"manual_minutes": 2700})
    log = api.post("/api/games/logs", json={"game_id": gid, "duration_minutes": 30}).json()["log"]["id"]
    assert minutos() == 2730
    api.patch(f"/api/games/logs/{log}", json={"duration_minutes": 50})
    assert minutos() == 2750
    # Sessão da Steam conta em steam_minutes: mexer nela não muda os minutos manuais.
    steam = tools.log_play(gid, duration_minutes=40, source="steam_sync")["log"]["id"]
    api.patch(f"/api/games/logs/{steam}", json={"duration_minutes": 90})
    api.delete(f"/api/games/logs/{steam}")
    assert minutos() == 2750
    # Total digitado menor que a sessão: para no zero, e o Desfazer devolve exatamente o que havia (uma vez só).
    api.patch(f"/api/games/{gid}", json={"manual_minutes": 10})
    api.delete(f"/api/games/logs/{log}")
    assert minutos() == 0
    api.post(f"/api/games/logs/{log}/restore")
    api.post(f"/api/games/logs/{log}/restore")
    assert minutos() == 10


def test_listas_reordenacao_atomica_e_ids_invalidos(api):
    a, b, c = (_novo(api, t) for t in ("A", "B", "C"))
    lista = api.post("/api/games/lists", json={"name": "Top", "ranked": True}).json()["list"]
    for pos, g in enumerate((a, b, c), start=1):
        assert api.post(f"/api/games/lists/{lista['id']}/items", json={"game_id": g["id"], "position": pos}).status_code == 200
    r = api.put(f"/api/games/lists/{lista['id']}/order", json={"game_ids": [c["id"], a["id"], b["id"]]})
    assert r.status_code == 200
    ordem = [g["title"] for g in api.get(f"/api/games/lists/{lista['id']}").json()["games"]]
    assert ordem == ["C", "A", "B"]
    # Metadados da lista.
    assert api.patch(f"/api/games/lists/{lista['id']}", json={"name": "Melhores", "ranked": False}).json()["list"]["name"] == "Melhores"
    # IDs inválidos viram 404/400, nunca 500.
    assert api.get("/api/games/lists/nao-e-uuid").status_code == 404
    assert api.post(f"/api/games/lists/{lista['id']}/items", json={"game_id": "inexistente", "position": 1}).status_code == 404
    assert api.put("/api/games/favorites", json={"ids": ["inexistente"]}).status_code == 404
    assert api.delete(f"/api/games/lists/{lista['id']}").status_code == 200


def test_runs_cofre_favoritos_e_exclusao_com_desfazer(api):
    g = _novo(api, "Elden Ring")
    gid = g["id"]
    assert api.post(f"/api/games/{gid}/runs/start", json={"label": "Mago"}).status_code == 200
    assert api.patch(f"/api/games/{gid}/runs/2", json={"label": "Mago NG+", "build_notes": "int 80"}).status_code == 200
    detalhe = api.get(f"/api/games/{gid}").json()
    assert detalhe["game"]["current_cycle"] == 2 and detalhe["game_runs"][-1]["build_notes"] == "int 80"
    assert api.delete(f"/api/games/{gid}/runs/current").status_code == 200
    v = api.post(f"/api/games/{gid}/vault", json={"kind": "guia", "title": "Mapa", "url": "https://x.dev"})
    assert v.status_code == 200
    vid = v.json()["item"]["id"] if "item" in v.json() else v.json()["vault_item"]["id"]
    assert len(api.get(f"/api/games/{gid}").json()["vault_items"]) == 1
    assert api.delete(f"/api/games/vault/{vid}").status_code == 200
    assert api.get(f"/api/games/{gid}").json()["vault_items"] == [] and api.get(f"/api/games/{gid}/vault").json()["count"] == 0
    # Desfazer: o link volta inteiro, para a ficha e para o Cofre.
    assert api.post(f"/api/games/vault/{vid}/restore").status_code == 200
    assert [i["url"] for i in api.get(f"/api/games/{gid}").json()["vault_items"]] == ["https://x.dev"]
    assert api.get(f"/api/games/{gid}/vault").json()["count"] == 1
    # Favoritos: até 4.
    cinco = [_novo(api, f"F{i}")["id"] for i in range(5)]
    assert api.put("/api/games/favorites", json={"ids": cinco}).status_code == 400
    assert api.put("/api/games/favorites", json={"ids": cinco[:4]}).status_code == 200
    # Excluir + Desfazer (restore) em todos os estados.
    assert api.delete(f"/api/games/{gid}").status_code == 200
    assert api.get(f"/api/games/{gid}").status_code == 404
    assert api.post(f"/api/games/{gid}/restore").status_code == 200
    assert api.get(f"/api/games/{gid}").json()["game"]["title"] == "Elden Ring"


def test_status_pela_api_cobre_todos_os_estados(api):
    g = _novo(api, "Estados")
    for st in ("jogando", "continuo", "zerado", "pausado", "abandonado", "wishlist", "biblioteca", "backlog"):
        r = api.patch(f"/api/games/{g['id']}", json={"status": st, "abandon_reason": "sem tempo" if st == "abandonado" else None})
        assert r.status_code == 200 and r.json()["game"]["status"] == st, (st, r.text)
    assert api.patch(f"/api/games/{g['id']}", json={"status": "inexistente"}).status_code == 400


def test_stats_endpoint_e_serializavel_e_segue_o_contrato(api):
    g = _novo(api, "Hades", price_paid=50)
    api.post("/api/games/logs", json={"game_id": g["id"], "duration_minutes": 120, "milestone": "beaten", "rating": 4.5})
    r = api.get("/api/games/stats?year=0")
    assert r.status_code == 200
    p = r.json()
    for chave in ("period", "kpis", "daily", "monthly", "monthlyUnit", "distribution", "rankings", "records", "moments"):
        assert chave in p
    assert {k["key"] for k in p["kpis"]} >= {"games", "hours", "beaten", "avg_rating", "cost_per_hour"}
    assert api.get("/api/games/stats?year=2020&month=13").status_code == 422     # mês inválido: erro de validação, nunca 500
    assert api.get("/api/games/stats?year=2020&month=2").status_code == 200


def test_sync_status_e_sincronizacao_manual_sem_credenciais(api, monkeypatch):
    monkeypatch.delenv("STEAM_API_KEY", raising=False)
    monkeypatch.delenv("STEAM_ID64", raising=False)
    s = api.get("/api/games/sync/status").json()
    assert s["steam"]["configured"] is False and s["xbox"]["authorized"] is False
    r = api.post("/api/games/sync/steam")
    assert r.status_code == 400 and "STEAM_API_KEY" in r.json()["detail"]
    assert api.post("/api/games/sync/xbox").status_code == 400


def test_hub_summary_today_e_busca_global_incluem_a_futaba(api):
    """Hub: stats da Futaba no /summary, número em /today e fonte 'Jogos' na busca."""
    jogo = _novo(api, "Hollow Knight")
    assert api.patch(f"/api/games/{jogo['id']}", json={"status": "jogando"}).status_code == 200
    assert api.post("/api/games/logs", json={"game_id": jogo["id"], "duration_minutes": 90}).status_code == 200

    resumo = api.get("/api/hub/summary").json()
    fut = resumo["agents"]["futaba"] if "agents" in resumo else resumo["futaba"]
    assert fut["stat"]["v"] == "1" and fut["stat"]["k"] == "em andamento"

    hoje = api.get("/api/hub/today")
    assert hoje.status_code == 200
    assert "futaba" in hoje.text.lower()

    achados = api.get("/api/hub/search", params={"q": "hollow"})
    assert achados.status_code == 200
    assert "Hollow Knight" in achados.text and "/futaba/jogo/" in achados.text


# 1x1 PNG válido (assinatura + dados mínimos) para os testes de envio de imagem.
_PNG = bytes.fromhex("89504e470d0a1a0a0000000d49484452000000010000000108060000001f15c4890000000d49444154789c6360000002000001e221bc330000000049454e44ae426082")


def test_foto_da_capa_e_do_fundo_ficam_no_banco_e_sao_servidas_sem_login(api):
    """Envio de capa/fundo: validação por conteúdo, URL versionada, rota pública só de imagem e remoção."""
    jogo = _novo(api, "Celeste")
    r = api.post(f"/api/games/{jogo['id']}/image/cover", files={"file": ("c.png", _PNG, "image/png")})
    assert r.status_code == 200, r.text
    url = r.json()["game"]["cover_url"]
    assert url.startswith(f"/media/games/{jogo['id']}/cover?v=")
    # a rota pública devolve os mesmos bytes, com tipo e cache corretos
    img = api.get(url)
    assert img.status_code == 200 and img.content == _PNG and img.headers["content-type"] == "image/png"
    assert "immutable" in img.headers["cache-control"]
    # o endereço próprio volta do formulário de edição sem ser mudado nem recusado
    assert api.patch(f"/api/games/{jogo['id']}", json={"cover_url": url}).json()["game"]["cover_url"] == url
    # fundo é independente da capa
    assert api.post(f"/api/games/{jogo['id']}/image/backdrop", files={"file": ("b.png", _PNG, "image/png")}).status_code == 200
    # o tipo vem do conteúdo: texto disfarçado de .png é recusado; tipo e jogo inválidos também
    assert api.post(f"/api/games/{jogo['id']}/image/cover", files={"file": ("x.png", b"nao sou imagem", "image/png")}).status_code == 400
    assert api.post(f"/api/games/{jogo['id']}/image/capa", files={"file": ("c.png", _PNG, "image/png")}).status_code == 400
    assert api.post("/api/games/nao-existe/image/cover", files={"file": ("c.png", _PNG, "image/png")}).status_code == 404
    # acima de 2 MB é recusado
    grande = _PNG + b"\0" * (2 * 1024 * 1024)
    assert api.post(f"/api/games/{jogo['id']}/image/cover", files={"file": ("g.png", grande, "image/png")}).status_code == 400
    # remover limpa o endereço e a imagem
    assert api.delete(f"/api/games/{jogo['id']}/image/cover").json()["game"]["cover_url"] is None
    assert api.get(url).status_code == 404
    assert api.get(f"/media/games/{jogo['id']}/cover").status_code == 404


def test_trocar_jogo_reescreve_so_o_catalogo_e_recusa_igdb_repetido(api):
    """"Trocar jogo": mantém nota/sessões/resenha, troca o catálogo; recusa IGDB de outro jogo do catálogo."""
    from agents.db import run_dml
    errado, outro = _novo(api, "Hades 2"), _novo(api, "Hades")
    api.patch(f"/api/games/{errado['id']}", json={"review": "Gostei", "rating": 4.5})
    run_dml("UPDATE games SET igdb_id = 111 WHERE id = %s", (outro["id"],))
    # IGDB já usado por 'Hades': recusa e diz qual é
    r = api.post(f"/api/games/{errado['id']}/match", json={"igdb_id": 111})
    assert r.status_code == 400 and "Hades" in r.text
    meta = {"igdb_id": 222, "title": "Hades II", "developers": ["Supergiant"], "genres": ["Roguelike"], "overview": "Nova sinopse", "cover_url": "https://x/c.jpg"}
    with patch("agents.futaba.tools.fetch_igdb_by_id", return_value=meta), patch("agents.futaba.tools.enrich_game_metadata", return_value=meta):
        ok = api.post(f"/api/games/{errado['id']}/match", json={"igdb_id": 222})
    assert ok.status_code == 200, ok.text
    g = ok.json()["game"]
    assert g["igdb_id"] == 222 and g["developers"] == ["Supergiant"] and g["overview"] == "Nova sinopse"
    assert g["review"] == "Gostei" and g["rating"] == 4.5          # o que é seu não muda
    # IGDB fora do ar: falha e o jogo continua com o IGDB que tinha
    with patch("agents.futaba.tools.fetch_igdb_by_id", return_value=None):
        assert api.post(f"/api/games/{errado['id']}/match", json={"igdb_id": 333}).status_code == 400
    assert api.get(f"/api/games/{errado['id']}").json()["game"]["igdb_id"] == 222


def test_datas_de_inicio_e_fim_editaveis_e_limpaveis(api):
    jogo = _novo(api, "Hollow Knight")
    r = api.patch(f"/api/games/{jogo['id']}", json={"date_started": "2026-11-01", "date_finished": "2026-12-05"})
    g = r.json()["game"]
    assert g["date_started"] == "2026-11-01" and g["date_finished"] == "2026-12-05"
    g = api.patch(f"/api/games/{jogo['id']}", json={"date_finished": None}).json()["game"]
    assert g["date_started"] == "2026-11-01" and g["date_finished"] is None
    assert api.patch(f"/api/games/{jogo['id']}", json={"date_started": "ontem?"}).status_code == 400


def _desfaz(api, *respostas, espera=200):
    """Toca em Desfazer com o que as gravações devolveram, passando por JSON como no app."""
    passos = [r.json()["undo"] for r in respostas]
    r = api.post("/api/games" + passos[0]["path"], json={"steps": passos})
    assert r.status_code == espera, r.text
    return r.json()


def _sem_hora(ficha):
    """A ficha inteira, menos a hora da última gravação (ela muda também ao desfazer)."""
    return {**ficha, "game": {k: v for k, v in ficha["game"].items() if k != "updated_at"}}


def test_desfazer_devolve_a_ficha_inteira(api):
    """Cada gravação em um jogo, desfeita, deixa ficha, sessões, Runs e pessoas exatamente como estavam."""
    from agents.db import run_dml

    pid = str(uuid.uuid4())
    run_dml("INSERT INTO people (id, name, normalizado) VALUES (%s, 'Ana', 'ana')", (pid,))
    gid = _novo(api, "Hades")["id"]
    url = f"/api/games/{gid}"
    api.patch(url, json={"manual_minutes": 2700, "price_paid": 49.9, "rating": 3, "tags": ["a"], "recommender_person_ids": [pid]})
    log = api.post("/api/games/logs", json={"game_id": gid, "duration_minutes": 50, "notes": "oi", "person_ids": [pid]}).json()["log"]["id"]
    # Minutos digitados menores que a sessão: é onde a conta inversa (somar e tirar) erraria.
    api.patch(url, json={"manual_minutes": 10})
    api.post(f"{url}/runs/start", json={"label": "Mago"})
    ficha = lambda: _sem_hora(api.get(url).json())  # noqa: E731
    antes = ficha()

    meta = {"igdb_id": 222, "title": "Hades II", "developers": ["Estúdio"], "overview": "Nova", "cover_url": "https://x/c.jpg"}
    with patch("agents.futaba.tools.fetch_igdb_by_id", return_value=meta), patch("agents.futaba.tools.enrich_game_metadata", return_value=meta):
        troca = lambda: api.post(f"{url}/match", json={"igdb_id": 222})  # noqa: E731
        gravacoes = {
            "sessão": lambda: api.post("/api/games/logs", json={"game_id": gid, "duration_minutes": 30, "milestone": "beaten", "rating": 5, "person_ids": [pid]}),
            "editar sessão": lambda: api.patch(f"/api/games/logs/{log}", json={"duration_minutes": 5, "notes": "", "person_ids": [], "played_date": "2026-01-02"}),
            "editar jogo": lambda: api.patch(url, json={"status": "abandonado", "price_paid": None, "tags": [], "recommender_person_ids": [], "review": "x"}),
            "nova run": lambda: api.post(f"{url}/runs/start"),
            "cancelar run": lambda: api.delete(f"{url}/runs/current"),
            "editar run": lambda: api.patch(f"{url}/runs/2", json={"label": "Outro", "build_notes": "int 80"}),
            "trocar jogo": troca,
        }
        for nome, grava in gravacoes.items():
            r = grava()
            assert r.status_code == 200 and ficha() != antes, nome
            _desfaz(api, r)
            assert ficha() == antes, nome
    # Duas gravações do mesmo formulário voltam juntas.
    passos = [api.patch(url, json={"status": "pausado"}), gravacoes["sessão"]()]
    _desfaz(api, *passos)
    assert ficha() == antes
    # Jogo recém-adicionado some de vez (excluído de leve, a Steam nunca mais o traria de volta).
    novo = api.post("/api/games", json={"title": "Gris", "enrich_metadata": False})
    assert _desfaz(api, novo)["gone"] and api.post("/api/games", json={"title": "Gris", "enrich_metadata": False}).json()["created"]
    assert "undo" not in api.post("/api/games", json={"title": "Hades", "enrich_metadata": False}).json()


def test_desfazer_nao_apaga_mudanca_mais_nova(api):
    gid = _novo(api, "Celeste")["id"]
    url = f"/api/games/{gid}"
    sessao = api.post("/api/games/logs", json={"game_id": gid, "duration_minutes": 30})
    curtir = api.patch(url, json={"liked": True})
    api.patch(url, json={"manual_minutes": 900})
    # Os minutos digitados depois ficam; curtir não depende deles e pode ser desfeito.
    _desfaz(api, sessao, espera=409)
    _desfaz(api, curtir)
    jogo = api.get(url).json()
    assert (jogo["game"]["manual_minutes"], len(jogo["play_logs"]), jogo["game"]["liked"]) == (900, 1, False)
    # Desfazer a criação não leva embora o link guardado depois.
    novo = api.post("/api/games", json={"title": "Gris", "enrich_metadata": False})
    api.post(f"/api/games/{novo.json()['game']['id']}/vault", json={"kind": "guia", "title": "Mapa", "url": "https://x.dev"})
    _desfaz(api, novo, espera=409)
    # Lista nova que já recebeu um jogo também não some.
    lista = api.post("/api/games/lists", json={"name": "Top"})
    api.post(f"/api/games/lists/{lista.json()['list']['id']}/items", json={"game_id": gid, "position": 1})
    _desfaz(api, lista, espera=409)


def test_desfazer_foto_lista_e_vitrine(api):
    a, b, c = (_novo(api, t)["id"] for t in ("A", "B", "C"))
    # Foto: a antiga volta com os mesmos bytes, tanto depois de trocar quanto depois de remover.
    envia = lambda dados: api.post(f"/api/games/{a}/image/cover", files={"file": ("c.png", dados, "image/png")})  # noqa: E731
    url = envia(_PNG).json()["game"]["cover_url"]
    troca = envia(_PNG + b"2")
    remove = api.delete(f"/api/games/{a}/image/cover")
    assert api.get(url).status_code == 404
    _desfaz(api, remove)
    assert api.get(url).content == _PNG + b"2"
    _desfaz(api, troca)
    assert api.get(url).content == _PNG and api.get(f"/api/games/{a}").json()["game"]["cover_url"] == url

    # Lista: excluir, tirar um jogo, mudar a ordem e editar voltam com os jogos nos lugares.
    lid = api.post("/api/games/lists", json={"name": "Top", "ranked": True}).json()["list"]["id"]
    lista = f"/api/games/lists/{lid}"
    for pos, gid in enumerate((a, b, c), start=1):
        api.post(f"{lista}/items", json={"game_id": gid, "position": pos})
    estado = lambda: [(x := api.get(lista).json())["list"], [g["id"] for g in x["games"]]]  # noqa: E731
    antes = estado()
    for grava in (lambda: api.delete(lista), lambda: api.delete(f"{lista}/items/{b}"), lambda: api.patch(lista, json={"name": "X", "ranked": False}),
                  lambda: api.put(f"{lista}/order", json={"game_ids": [c, a, b]})):
        _desfaz(api, grava())
        assert estado() == antes

    vitrine = lambda: [g["id"] for g in api.get("/api/games/favorites").json()["favorites"]]  # noqa: E731
    api.put("/api/games/favorites", json={"ids": [c, a]})
    _desfaz(api, api.put("/api/games/favorites", json={"ids": [b]}))
    assert vitrine() == [c, a]
