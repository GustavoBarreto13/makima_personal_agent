"""Regras do router do Caderno (spec 080) que o smoke genérico não cobre.

As tools de `agents/kurisu/notes/tools.py` são trocadas por dublês: aqui só importa o que o router
decide (422 sem `base_hash`, 400 para erro de regra, conflito passando como 200, origens aceitas) e
que o PATCH das notas participa da idempotência.
"""

import pytest

from webapp.backend.idempotency import is_eligible
from webapp.backend.routers import kurisu as router_mod


@pytest.fixture
def tools(monkeypatch):
    """Registrar as chamadas feitas às tools e devolver o que o teste mandar."""
    chamadas: list[tuple[str, dict]] = []
    respostas: dict[str, dict] = {}

    def falsa(nome):
        def _f(*args, **kwargs):
            chamadas.append((nome, {"args": args, **kwargs}))
            return respostas.get(nome, {"status": "ok"})
        return _f

    for nome in ("update_note", "create_note", "get_note", "move_note", "delete_note", "list_notes",
                 "delete_folder", "restore_version", "search_notes", "sync_name", "get_tree", "home", "quick_find",
                 "set_tree_order", "set_folder_space", "today_words", "restore_note", "create_folder", "rename_folder"):
        monkeypatch.setattr(router_mod.notes, nome, falsa(nome))
    for nome in ("backlinks", "unlinked_mentions", "link_mention", "suggest_notes", "resolve_link", "daily_note",
                 "list_templates", "save_as_template", "render_template"):
        monkeypatch.setattr(router_mod.connections, nome, falsa(nome))
    return chamadas, respostas


def test_patch_com_texto_exige_base_hash(client_logado, tools):
    r = client_logado.patch("/api/kurisu/notes/abc", json={"body_md": "# Oi"})
    assert r.status_code == 422
    assert not [c for c in tools[0] if c[0] == "update_note"]


def test_patch_so_com_titulo_nao_exige_base_hash(client_logado, tools):
    r = client_logado.patch("/api/kurisu/notes/abc", json={"title": "Novo"})
    assert r.status_code == 200


def test_patch_conflito_volta_200_com_a_copia(client_logado, tools):
    _, respostas = tools
    respostas["update_note"] = {"status": "conflict", "copy": {"id": "c1"}, "note": {"id": "abc"}}
    r = client_logado.patch("/api/kurisu/notes/abc", json={"body_md": "x", "base_hash": "velho"})
    assert r.status_code == 200
    assert r.json()["status"] == "conflict"
    assert r.json()["copy"]["id"] == "c1"


def test_erro_de_regra_vira_400_em_portugues(client_logado, tools):
    _, respostas = tools
    respostas["move_note"] = {"status": "error", "message": "Nota não encontrada."}
    r = client_logado.post("/api/kurisu/notes/abc/move", json={"folder": "Livros"})
    assert r.status_code == 400
    assert r.json()["detail"] == "Nota não encontrada."


@pytest.mark.parametrize("origem", ["git", "restore", "qualquer"])
def test_origens_internas_sao_recusadas(client_logado, tools, origem):
    r = client_logado.patch("/api/kurisu/notes/abc", json={"body_md": "x", "base_hash": "h", "source": origem})
    assert r.status_code == 422


def test_origem_do_hermes_e_aceita(client_logado, tools):
    r = client_logado.patch("/api/kurisu/notes/abc", json={"body_md": "x", "base_hash": "h", "source": "hermes"})
    assert r.status_code == 200
    nome, kw = [c for c in tools[0] if c[0] == "update_note"][0]
    assert kw["source"] == "hermes"


def test_texto_acima_de_1mb_e_recusado(client_logado, tools):
    r = client_logado.post("/api/kurisu/notes", json={"body": "a" * (router_mod.MAX_BODY + 1)})
    assert r.status_code == 422


def test_criar_nota_responde_201(client_logado, tools):
    r = client_logado.post("/api/kurisu/notes", json={"title": "Ideia", "folder": "Faculdade"})
    assert r.status_code == 201


def test_apagar_pasta_repassa_a_confirmacao(client_logado, tools):
    r = client_logado.request("DELETE", "/api/kurisu/folders", json={"path": "Faculdade", "confirm": True})
    assert r.status_code == 200
    _, kw = [c for c in tools[0] if c[0] == "delete_folder"][0]
    assert kw["confirm"] is True


def test_sem_login_nenhuma_rota_responde(client_anonimo):
    assert client_anonimo.get("/api/kurisu/notes").status_code == 401
    assert client_anonimo.patch("/api/kurisu/notes/abc", json={"title": "x"}).status_code == 401


def test_idempotencia_cobre_post_e_patch_das_notas():
    assert is_eligible("POST", "/api/kurisu/notes")
    assert is_eligible("PATCH", "/api/kurisu/notes/3f2a-bc")
    # Spec 102: mover e apagar também esperam na fila sem internet.
    assert is_eligible("PATCH", "/api/kurisu/notes/3f2a/move")
    assert is_eligible("DELETE", "/api/kurisu/notes/3f2a")
    assert not is_eligible("GET", "/api/kurisu/notes/3f2a")


# ── fatia 2: links, backlinks, nota do dia e modelos ─────────────────────────────

def test_suggest_nao_e_lido_como_id_de_nota(client_logado, tools):
    chamadas, _ = tools
    r = client_logado.get("/api/kurisu/notes/suggest?q=li")
    assert r.status_code == 200
    assert [c[0] for c in chamadas] == ["suggest_notes"]


def test_backlinks_e_mencoes_chamam_a_nota_certa(client_logado, tools):
    chamadas, _ = tools
    assert client_logado.get("/api/kurisu/notes/abc/backlinks").status_code == 200
    assert client_logado.get("/api/kurisu/notes/abc/unlinked").status_code == 200
    assert [(c[0], c[1]["args"]) for c in chamadas] == [("backlinks", ("abc",)), ("unlinked_mentions", ("abc",))]


def test_link_mention_exige_posicao_ou_all(client_logado, tools):
    r = client_logado.post("/api/kurisu/notes/abc/link-mention", json={"source_id": "s1", "base_hash": "h"})
    assert r.status_code == 422
    ok = client_logado.post("/api/kurisu/notes/abc/link-mention", json={"source_id": "s1", "base_hash": "h", "all": True})
    assert ok.status_code == 200
    assert [c for c in tools[0] if c[0] == "link_mention"][0][1]["all_mentions"] is True


def test_link_mention_com_posicao(client_logado, tools):
    r = client_logado.post("/api/kurisu/notes/abc/link-mention", json={"source_id": "s1", "base_hash": "h", "start": 3, "end": 9})
    assert r.status_code == 200
    kw = [c for c in tools[0] if c[0] == "link_mention"][0][1]
    assert (kw["start"], kw["end"]) == (3, 9)


def test_erro_de_regra_nas_rotas_novas_vira_400(client_logado, tools):
    _, respostas = tools
    respostas["daily_note"] = {"status": "error", "message": "Data inválida. Use AAAA-MM-DD."}
    r = client_logado.get("/api/kurisu/daily?date=ontem")
    assert r.status_code == 400
    assert r.json()["detail"] == "Data inválida. Use AAAA-MM-DD."


def test_criar_nota_repassa_o_modelo_e_sync_name_funciona(client_logado, tools):
    chamadas, respostas = tools
    respostas["sync_name"] = {"status": "ok", "renamed": True, "rewritten_links": 2}
    assert client_logado.post("/api/kurisu/notes", json={"title": "Reunião", "template": "Reunião"}).status_code == 201
    assert [c for c in chamadas if c[0] == "create_note"][0][1]["template"] == "Reunião"
    r = client_logado.post("/api/kurisu/notes/abc/sync-name")
    assert r.status_code == 200 and r.json()["rewritten_links"] == 2


def test_resolver_link_usa_o_parametro_from(client_logado, tools):
    chamadas, _ = tools
    assert client_logado.get("/api/kurisu/resolve?target=Pasta/Nota&from=n1").status_code == 200
    assert [c for c in chamadas if c[0] == "resolve_link"][0][1]["args"] == ("Pasta/Nota", "n1")


def test_modelos_listar_e_salvar(client_logado, tools):
    assert client_logado.get("/api/kurisu/templates").status_code == 200
    assert client_logado.get("/api/kurisu/templates/abc/render?title=Minha%20nota").status_code == 200
    r = client_logado.post("/api/kurisu/templates", json={"note_id": "abc", "name": "Meu modelo"})
    assert r.status_code == 201


# ── fatia 3: notas ligadas a itens dos agentes ────────────────────────────────────────────────────────────

@pytest.fixture
def entities_falsas(monkeypatch):
    chamadas: list[tuple[str, tuple, dict]] = []
    respostas: dict[str, dict] = {}

    def falsa(nome):
        def _f(*args, **kwargs):
            chamadas.append((nome, args, kwargs))
            return respostas.get(nome, {"status": "ok"})
        return _f

    for nome in ("get_entity_of_note", "get_item_note", "ensure_item_note", "read_item_text", "write_section"):
        monkeypatch.setattr(router_mod.entities, nome, falsa(nome))
    return chamadas, respostas


def test_item_section_repassa_o_corpo_para_a_tool(client_logado, entities_falsas):
    chamadas, _ = entities_falsas
    r = client_logado.put("/api/kurisu/items/frieren/book/b1/section",
                          json={"section": "sessao", "date": "2026-12-02", "text": "Boa.", "base_hash": "h"})
    assert r.status_code == 200
    nome, args, kwargs = chamadas[-1]
    assert nome == "write_section" and args == ("frieren", "book", "b1", "sessao", "Boa.")
    assert kwargs == {"base_hash": "h", "date": "2026-12-02"}


def test_item_section_rejeita_secao_desconhecida(client_logado, entities_falsas):
    assert client_logado.put("/api/kurisu/items/frieren/book/b1/section", json={"section": "outra", "text": "x"}).status_code == 422


def test_item_section_conflito_passa_como_200(client_logado, entities_falsas):
    _, respostas = entities_falsas
    respostas["write_section"] = {"status": "conflict", "copy": {"id": "c"}, "text": "atual", "hash": "h2"}
    r = client_logado.put("/api/kurisu/items/frieren/book/b1/section", json={"section": "resenha", "text": "x", "base_hash": "velho"})
    assert r.status_code == 200 and r.json()["status"] == "conflict"


def test_item_erro_vira_400(client_logado, entities_falsas):
    _, respostas = entities_falsas
    respostas["ensure_item_note"] = {"status": "error", "message": "Item não encontrado."}
    r = client_logado.post("/api/kurisu/items/frieren/book/zzz/note")
    assert r.status_code == 400 and r.json()["detail"] == "Item não encontrado."


def test_item_text_exige_secao_valida(client_logado, entities_falsas):
    assert client_logado.get("/api/kurisu/items/frieren/book/b1/text").status_code == 422
    assert client_logado.get("/api/kurisu/items/frieren/book/b1/text?section=resenha").status_code == 200


# ── Anexos (fatia 4) ─────────────────────────────────────────────────────────────────────────────────────────────

_ANEXO = {"id": "a1", "path": "anexos/foto.png", "mime": "image/png", "size": 4, "sha256": "x", "created_at": "2026-12-05T00:00:00+00:00"}


def test_upload_de_anexo_responde_201_com_o_caminho(client_logado, monkeypatch):
    recebido = {}

    def store(data, filename, private):
        recebido.update(data=data, filename=filename)
        return {"status": "ok", "attachment": _ANEXO, "reused": False}

    monkeypatch.setattr(router_mod.attachments, "store", store)
    r = client_logado.post("/api/kurisu/attachments", files={"file": ("foto.png", b"\x89PNGdados", "image/png")})
    assert r.status_code == 201 and r.json()["path"] == "anexos/foto.png"
    assert recebido == {"data": b"\x89PNGdados", "filename": "foto.png"}


def test_upload_recusado_vira_400_com_a_mensagem(client_logado, monkeypatch):
    monkeypatch.setattr(router_mod.attachments, "store",
                        lambda data, filename, private: {"status": "error", "message": "Tipo de arquivo não aceito."})
    r = client_logado.post("/api/kurisu/attachments", files={"file": ("x.svg", b"<svg/>", "image/svg+xml")})
    assert r.status_code == 400 and "não aceito" in r.json()["detail"]


def test_anexo_e_servido_com_cabecalhos_seguros(client_logado, monkeypatch):
    monkeypatch.setattr(router_mod.attachments, "read",
                        lambda attachment_id=None, path=None: {"status": "ok", "attachment": _ANEXO, "data": b"PNG!"})
    for url in ("/api/kurisu/attachments/a1", "/api/kurisu/attachments/by-path?path=anexos/foto.png"):
        r = client_logado.get(url)
        assert r.status_code == 200 and r.content == b"PNG!"
        assert r.headers["content-type"] == "image/png"
        assert r.headers["x-content-type-options"] == "nosniff"
        assert "private" in r.headers["cache-control"]


def test_anexo_inexistente_e_404_e_falha_do_bucket_e_503(client_logado, monkeypatch):
    monkeypatch.setattr(router_mod.attachments, "read",
                        lambda **kw: {"status": "error", "message": "Anexo não encontrado."})
    assert client_logado.get("/api/kurisu/attachments/zzz").status_code == 404
    monkeypatch.setattr(router_mod.attachments, "read",
                        lambda **kw: {"status": "error", "message": "Não foi possível abrir o anexo agora."})
    assert client_logado.get("/api/kurisu/attachments/a1").status_code == 503


def test_anexos_exigem_login(client_anonimo):
    assert client_anonimo.get("/api/kurisu/attachments/a1").status_code == 401
    assert client_anonimo.post("/api/kurisu/attachments", files={"file": ("a.png", b"x")}).status_code == 401


# ── Espelho Git (fatia 5) ────────────────────────────────────────────────────────────────────────────────────────

def _estado(**kw):
    return {"status": "ok", "configured": True, "missing": [], "enabled": True, "running": False, "pending": 0, **kw}


def test_estado_do_espelho_passa_pela_rota(client_logado, monkeypatch):
    monkeypatch.setattr(router_mod.git_sync, "status", lambda: _estado(repo="dono/vault"))
    r = client_logado.get("/api/kurisu/sync")
    assert r.status_code == 200 and r.json()["repo"] == "dono/vault"


def test_previa_do_espelho_passa_pela_rota_e_erro_vira_400(client_logado, monkeypatch):
    monkeypatch.setattr(router_mod.git_sync, "preview", lambda: {"status": "ok", "counts": {"import": 3}, "items": []})
    r = client_logado.get("/api/kurisu/sync/preview")
    assert r.status_code == 200 and r.json()["counts"] == {"import": 3}
    monkeypatch.setattr(router_mod.git_sync, "preview", lambda: {"status": "error", "message": "O GitHub recusou o token."})
    r = client_logado.get("/api/kurisu/sync/preview")
    assert r.status_code == 400 and "token" in r.json()["detail"]


def test_conectar_repassa_o_pedido_e_erro_vira_400(client_logado, monkeypatch):
    visto = []
    monkeypatch.setattr(router_mod.git_sync, "connect", lambda enabled: visto.append(enabled) or {"status": "ok", "enabled": enabled})
    assert client_logado.post("/api/kurisu/sync/connect", json={}).json()["enabled"] is True
    assert client_logado.post("/api/kurisu/sync/connect", json={"enabled": False}).json()["enabled"] is False
    assert visto == [True, False]
    monkeypatch.setattr(router_mod.git_sync, "connect", lambda enabled: {"status": "error", "message": "O GitHub recusou o token."})
    r = client_logado.post("/api/kurisu/sync/connect", json={})
    assert r.status_code == 400 and "token" in r.json()["detail"]


def test_sincronizar_agora_dispara_em_segundo_plano(client_logado, monkeypatch):
    rodou = []
    monkeypatch.setattr(router_mod.git_sync, "status", lambda: _estado())
    monkeypatch.setattr(router_mod.git_sync, "run", lambda: rodou.append(1))
    r = client_logado.post("/api/kurisu/sync/run")
    assert r.status_code == 202 and r.json()["status"] == "started" and rodou == [1]


def test_sincronizar_agora_recusa_sem_conexao_ou_configuracao_e_nao_duplica(client_logado, monkeypatch):
    rodou = []
    monkeypatch.setattr(router_mod.git_sync, "run", lambda: rodou.append(1))
    monkeypatch.setattr(router_mod.git_sync, "status", lambda: _estado(enabled=False))
    assert client_logado.post("/api/kurisu/sync/run").status_code == 400
    monkeypatch.setattr(router_mod.git_sync, "status", lambda: _estado(configured=False, missing=["NOTES_GIT_TOKEN"]))
    r = client_logado.post("/api/kurisu/sync/run")
    assert r.status_code == 400 and "NOTES_GIT_TOKEN" in r.json()["detail"]
    monkeypatch.setattr(router_mod.git_sync, "status", lambda: _estado(running=True))
    assert client_logado.post("/api/kurisu/sync/run").json()["status"] == "busy"
    assert rodou == []


def test_voltar_uma_mescla_da_ia_passa_pela_rota(client_logado, monkeypatch):
    visto = []
    monkeypatch.setattr(router_mod.git_sync, "restore_merge", lambda mid, side: visto.append((mid, side)) or {"status": "ok", "note": {}})
    assert client_logado.post("/api/kurisu/sync/merges/7/restore", json={"side": "theirs"}).status_code == 200
    assert visto == [(7, "theirs")]
    assert client_logado.post("/api/kurisu/sync/merges/7/restore", json={"side": "outra"}).status_code == 422
    monkeypatch.setattr(router_mod.git_sync, "restore_merge", lambda mid, side: {"status": "error", "message": "Essa mescla não existe mais."})
    assert client_logado.post("/api/kurisu/sync/merges/7/restore", json={"side": "ours"}).status_code == 400


def test_rotas_do_espelho_exigem_login(client_anonimo):
    assert client_anonimo.post("/api/kurisu/sync/merges/1/restore", json={"side": "ours"}).status_code == 401
    assert client_anonimo.get("/api/kurisu/sync").status_code == 401
    assert client_anonimo.get("/api/kurisu/sync/preview").status_code == 401
    assert client_anonimo.post("/api/kurisu/sync/run").status_code == 401
    assert client_anonimo.post("/api/kurisu/sync/connect", json={}).status_code == 401


# ── IA da Kurisu (fatia 6) ──────────────────────────────────────────────────────────────────────────────────

def test_perguntar_repassa_a_pergunta_e_valida_o_tamanho(client_logado, monkeypatch):
    visto = []
    monkeypatch.setattr(router_mod.ai, "ask", lambda q, space="all": visto.append(q) or {"status": "ok", "found": False, "answer": "x", "sources": []})
    assert client_logado.post("/api/kurisu/ask", json={"question": "O que escrevi sobre foco?"}).status_code == 200
    assert visto == ["O que escrevi sobre foco?"]
    assert client_logado.post("/api/kurisu/ask", json={"question": "a"}).status_code == 422
    assert client_logado.post("/api/kurisu/ask", json={"question": "x" * 601}).status_code == 422
    monkeypatch.setattr(router_mod.ai, "ask", lambda q, space="all": {"status": "error", "message": "O Gemini não respondeu."})
    assert client_logado.post("/api/kurisu/ask", json={"question": "tudo bem?"}).status_code == 400


def test_proposta_da_ia_so_aceita_as_quatro_acoes(client_logado, monkeypatch):
    visto = []
    monkeypatch.setattr(router_mod.ai, "propose", lambda nid, act: visto.append((nid, act)) or {"status": "ok", "empty": True})
    for act in ("summary", "links", "tags", "tasks"):
        assert client_logado.post(f"/api/kurisu/notes/n1/ai/{act}").status_code == 200
    assert [a for _, a in visto] == ["summary", "links", "tags", "tasks"]
    assert client_logado.post("/api/kurisu/notes/n1/ai/apagar").status_code == 422
    monkeypatch.setattr(router_mod.ai, "propose", lambda nid, act: {"status": "error", "message": "Nota curta demais."})
    assert client_logado.post("/api/kurisu/notes/n1/ai/summary").status_code == 400


def test_aceite_repassa_texto_ou_itens_conforme_a_acao(client_logado, monkeypatch):
    visto = []
    monkeypatch.setattr(router_mod.ai, "accept", lambda nid, act, items, base_hash="", undo=False: visto.append((act, items, base_hash)) or {"status": "ok"})
    client_logado.post("/api/kurisu/notes/n1/ai/summary/accept", json={"base_hash": "h", "text": "Resumo."})
    client_logado.post("/api/kurisu/notes/n1/ai/tags/accept", json={"base_hash": "h", "items": ["a", "b"]})
    client_logado.post("/api/kurisu/notes/n1/ai/tasks/accept", json={"items": [{"title": "Ligar", "due": None}]})
    assert visto == [("summary", "Resumo.", "h"), ("tags", ["a", "b"], "h"), ("tasks", [{"title": "Ligar", "due": None}], "")]
    assert client_logado.post("/api/kurisu/notes/n1/ai/tags/accept", json={"items": ["x"] * 21}).status_code == 422


def test_aceite_com_nota_mudada_passa_como_200_conflict(client_logado, monkeypatch):
    monkeypatch.setattr(router_mod.ai, "accept", lambda *a, **k: {"status": "conflict", "message": "A nota mudou desde a proposta."})
    r = client_logado.post("/api/kurisu/notes/n1/ai/summary/accept", json={"base_hash": "velho", "text": "x"})
    assert r.status_code == 200 and r.json()["status"] == "conflict"


def test_stats_e_grafo_repassam_parametros_e_validam(client_logado, monkeypatch):
    visto = []
    monkeypatch.setattr(router_mod.stats, "get_stats_payload", lambda y, m, space="all": visto.append(("stats", y, m, space)) or {"status": "ok"})
    monkeypatch.setattr(router_mod.stats, "get_graph", lambda n, d, space="all", **kwargs: visto.append(("graph", n, d, space)) or {"status": "ok"})
    assert client_logado.get("/api/kurisu/stats?year=2026&month=3").status_code == 200
    assert client_logado.get("/api/kurisu/stats").status_code == 200
    assert client_logado.get("/api/kurisu/graph?note_id=n1&depth=2").status_code == 200
    assert client_logado.get("/api/kurisu/graph").status_code == 200
    assert visto == [("stats", 2026, 3, "all"), ("stats", 0, None, "all"), ("graph", "n1", 2, "all"), ("graph", None, 1, "all")]
    assert client_logado.get("/api/kurisu/stats?space=work").status_code == 200
    assert client_logado.get("/api/kurisu/graph?space=personal").status_code == 200
    assert visto[-2:] == [("stats", 0, None, "work"), ("graph", None, 1, "personal")]
    assert client_logado.get("/api/kurisu/stats?month=13").status_code == 422
    assert client_logado.get("/api/kurisu/graph?mode=invalid").status_code == 422
    monkeypatch.setattr(router_mod.stats, "get_graph", lambda n, d, **kw: {"status": "ok", **kw})
    res = client_logado.get("/api/kurisu/graph?mode=tags&tag=estudo%2Fia")
    assert res.json() == {"status": "ok", "mode": "tags", "tag": "estudo/ia", "space": "all", "folder": None}
    assert client_logado.get("/api/kurisu/graph?folder=40%20Videos").json()["folder"] == "40 Videos"
    assert client_logado.get("/api/kurisu/graph?folder=").json()["folder"] == ""
    assert client_logado.get("/api/kurisu/graph?depth=9").status_code == 422


def test_stats_e_grafo_exigem_login(client_anonimo):
    assert client_anonimo.get("/api/kurisu/stats").status_code == 401
    assert client_anonimo.get("/api/kurisu/graph").status_code == 401


def test_rotas_da_ia_exigem_login(client_anonimo):
    assert client_anonimo.post("/api/kurisu/ask", json={"question": "foco?"}).status_code == 401
    assert client_anonimo.post("/api/kurisu/notes/n1/ai/summary").status_code == 401
    assert client_anonimo.post("/api/kurisu/notes/n1/ai/summary/accept", json={}).status_code == 401


# ── fatia 7a: ordem de pastas/tags e espaço Trabalho/Pessoal ────────────────────────────────────────────────────

def _kw(chamadas, nome):
    return [kw for n, kw in chamadas if n == nome][-1]


@pytest.mark.parametrize("rota,tool", [("/api/kurisu/notes", "list_notes"), ("/api/kurisu/tree", "get_tree"),
                                       ("/api/kurisu/home", "home"), ("/api/kurisu/quick", "quick_find"),
                                       ("/api/kurisu/search?q=x", "search_notes")])
def test_espaco_chega_nas_tools_e_o_padrao_e_tudo(client_logado, tools, rota, tool):
    sep = "&" if "?" in rota else "?"
    assert client_logado.get(rota).status_code == 200
    assert _kw(tools[0], tool)["space"] == "all"
    assert client_logado.get(f"{rota}{sep}space=work").status_code == 200
    assert _kw(tools[0], tool)["space"] == "work"
    assert client_logado.get(f"{rota}{sep}space=ambos").status_code == 422


def test_ordenar_arvore_repassa_e_valida(client_logado, tools):
    r = client_logado.put("/api/kurisu/tree/order", json={"kind": "folder", "parent": "A", "ordered": ["A/y", "A/x"]})
    assert r.status_code == 200
    assert tools[0][-1][1]["args"] == ("folder", "A", ["A/y", "A/x"])
    assert client_logado.put("/api/kurisu/tree/order", json={"kind": "outra", "ordered": ["a"]}).status_code == 422
    assert client_logado.put("/api/kurisu/tree/order", json={"kind": "tag", "ordered": []}).status_code == 422
    tools[1]["set_tree_order"] = {"status": "error", "message": "Só dá para ordenar irmãs."}
    r = client_logado.put("/api/kurisu/tree/order", json={"kind": "tag", "ordered": ["a"]})
    assert r.status_code == 400 and r.json()["detail"] == "Só dá para ordenar irmãs."


def test_espaco_da_pasta_aceita_null_para_herdar(client_logado, tools):
    assert client_logado.put("/api/kurisu/folders/space", json={"path": "Trabalho", "space": "work"}).status_code == 200
    assert tools[0][-1][1]["args"] == ("Trabalho", "work")
    assert client_logado.put("/api/kurisu/folders/space", json={"path": "Trabalho", "space": None}).status_code == 200
    assert tools[0][-1][1]["args"] == ("Trabalho", None)
    assert client_logado.put("/api/kurisu/folders/space", json={"path": "Trabalho", "space": "ambos"}).status_code == 422


def test_perguntar_repassa_o_espaco(client_logado, monkeypatch):
    visto = []
    monkeypatch.setattr(router_mod.ai, "ask", lambda q, space="all": visto.append(space) or {"status": "ok", "found": False, "answer": "x", "sources": []})
    client_logado.post("/api/kurisu/ask?space=work", json={"question": "O que escrevi?"})
    client_logado.post("/api/kurisu/ask", json={"question": "O que escrevi?"})
    assert visto == ["work", "all"]


def test_listar_notas_repassa_filtro_root(client_logado, tools):
    assert client_logado.get("/api/kurisu/notes").status_code == 200
    assert _kw(tools[0], "list_notes")["root"] is False
    assert client_logado.get("/api/kurisu/notes?root=true").status_code == 200
    assert _kw(tools[0], "list_notes")["root"] is True
    assert client_logado.get("/api/kurisu/notes?root=talvez").status_code == 422


def test_today_devolve_as_palavras_do_dia(client_logado, tools):
    _, respostas = tools
    respostas["today_words"] = {"status": "ok", "day": "2026-12-10", "words": 412}
    r = client_logado.get("/api/kurisu/today")
    assert r.status_code == 200
    assert r.json()["words"] == 412


@pytest.mark.parametrize("query, esperado", [("", False), ("?include_files=true", True), ("?include_files=false", False)])
def test_arvore_so_pede_os_arquivos_quando_o_cliente_quer(client_logado, tools, query, esperado):
    r = client_logado.get(f"/api/kurisu/tree{query}")
    assert r.status_code == 200
    assert [kw["include_files"] for nome, kw in tools[0] if nome == "get_tree"] == [esperado]


def test_arvore_recusa_opcao_invalida(client_logado, tools):
    assert client_logado.get("/api/kurisu/tree?include_files=talvez").status_code == 422


# ── Desfazer (spec 090, §3.5) ──────────────────────────────────────────────────────────────────

@pytest.fixture
def desfazer(monkeypatch):
    """Trocar o motor e as tools fora de ``notes`` por dublês que anotam o que receberam."""
    recebido: list[tuple] = []
    monkeypatch.setattr(router_mod.undo, "undo", lambda ids: recebido.append(("undo", ids)) or {"status": "conflict", "message": "mudou", "blocked_by": []})
    monkeypatch.setattr(router_mod.undo, "list_undo", lambda limit: recebido.append(("list", limit)) or {"status": "ok", "items": []})
    monkeypatch.setattr(router_mod.ai, "accept", lambda *a, **kw: recebido.append(("accept", kw)) or {"status": "ok"})
    monkeypatch.setattr(router_mod.entities, "link_note_to_item", lambda *a, **kw: recebido.append(("entity", kw)) or {"status": "ok"})
    return recebido


@pytest.mark.parametrize("metodo, rota, corpo", [
    ("post", "/notes", {"title": "x"}), ("patch", "/notes/a", {"pinned": True}), ("post", "/notes/a/move", {"folder": "B"}),
    ("post", "/notes/a/sync-name", None), ("delete", "/notes/a", None), ("post", "/notes/a/restore", None),
    ("post", "/notes/a/versions/v/restore", {"base_hash": "h"}), ("post", "/folders", {"path": "A"}),
    ("patch", "/folders", {"path": "A", "new_path": "B"}), ("put", "/folders/space", {"path": "A", "space": "work"}),
    ("delete", "/folders", {"path": "A", "confirm": True}), ("put", "/tree/order", {"kind": "folder", "parent": "", "ordered": ["A"]}),
    ("post", "/notes/a/link-mention", {"source_id": "b", "base_hash": "h", "all": True}), ("get", "/daily", None),
    ("post", "/templates", {"note_id": "a"}),
])
def test_toda_acao_de_organizacao_da_web_pede_desfazer(client_logado, tools, metodo, rota, corpo):
    r = client_logado.request(metodo.upper(), f"/api/kurisu{rota}", json=corpo)
    assert r.status_code in (200, 201), r.text
    assert tools[0][-1][1]["undo"] is True


def test_ia_e_ligacao_com_item_tambem_pedem_desfazer(client_logado, desfazer):
    client_logado.post("/api/kurisu/notes/a/ai/tags/accept", json={"base_hash": "h", "items": ["x"]})
    client_logado.post("/api/kurisu/notes/a/entity", json={"agent": "frieren", "entity_type": "book", "entity_id": "1"})
    assert [(n, kw["undo"]) for n, kw in desfazer] == [("accept", True), ("entity", True)]


def test_desfazer_conflito_volta_200_com_a_explicacao(client_logado, desfazer):
    r = client_logado.post("/api/kurisu/undo", json={"ids": [3, 7]})
    assert r.status_code == 200 and r.json() == {"status": "conflict", "message": "mudou", "blocked_by": []}
    assert client_logado.get("/api/kurisu/undo?limit=5").json()["items"] == []
    assert desfazer == [("undo", [3, 7]), ("list", 5)]


@pytest.mark.parametrize("corpo", [{}, {"ids": []}, {"ids": ["x"]}, {"ids": [0]}, {"ids": [2**63]}, {"ids": list(range(1, 52))}])
def test_desfazer_recusa_corpo_invalido(client_logado, desfazer, corpo):
    assert client_logado.post("/api/kurisu/undo", json=corpo).status_code == 422
    assert desfazer == []


def test_desfazer_exige_login(client_anonimo):
    assert client_anonimo.get("/api/kurisu/undo").status_code == 401
    assert client_anonimo.post("/api/kurisu/undo", json={"ids": [1]}).status_code == 401
