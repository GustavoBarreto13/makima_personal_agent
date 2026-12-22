"""Modelos, presets e baralhos (spec 089, T033/T034): rotas, Desfazer, cards novos e filtro de template.

Rodam só com ``KURISU_CARDS_TEST_DATABASE_URL`` apontando para um PostgreSQL descartável.
"""

import os

import pytest
from fastapi.testclient import TestClient

precisa_banco = pytest.mark.skipif(not os.environ.get("KURISU_CARDS_TEST_DATABASE_URL"), reason="Banco descartável não configurado")
BASE = "/api/kurisu/cards"
UM = {"name": "Ida", "qfmt": "{{Frente}}", "afmt": "{{Verso}}"}
VOLTA = {"name": "Volta", "qfmt": "{{Verso}}", "afmt": "{{Frente}}"}


@pytest.fixture(scope="module")
def _banco():
    """Banco temporário do módulo."""
    from tests.agents.db_testing import banco_temporario

    original = {k: os.environ.get(k) for k in ("DATABASE_URL", "DB_POOL_ENABLED")}
    os.environ["DATABASE_URL"] = os.environ["KURISU_CARDS_TEST_DATABASE_URL"]
    os.environ["DB_POOL_ENABLED"] = "false"
    try:
        with banco_temporario("kurisu_cards_structure_pytest", ["agents/kurisu/cards/schema_pg.sql"]):
            yield
    finally:
        for k, v in original.items():
            os.environ.pop(k, None) if v is None else os.environ.__setitem__(k, v)


@pytest.fixture
def t(_banco):
    """Módulo ``tools`` com o conteúdo zerado."""
    from agents.db import run_dml
    from agents.kurisu.cards import schema, tools

    assert schema.ensure_schema(force=True)
    run_dml("TRUNCATE anki_revlog, anki_note_media, anki_note_revisions, anki_cards, anki_notes, anki_decks RESTART IDENTITY CASCADE")
    run_dml("DELETE FROM anki_notetypes WHERE anki_mid IS NULL")
    run_dml("DELETE FROM anki_deck_presets WHERE name <> 'Padrão'")
    return tools


@pytest.fixture
def client(t):
    """Cliente logado (login falso)."""
    from webapp.backend.deps import require_user
    from webapp.backend.main import app

    antes = dict(app.dependency_overrides)
    app.dependency_overrides[require_user] = lambda: {"email": "t@example.com", "name": "T"}
    yield TestClient(app, raise_server_exceptions=True)
    app.dependency_overrides.clear()
    app.dependency_overrides.update(antes)


def _ok(resposta):
    """Exige 200 e devolve o JSON."""
    assert resposta.status_code == 200, resposta.text
    return resposta.json()


def _modelo(client, templates=(UM,), nome="Vocab", **extra):
    """Cria um tipo de nota com Frente/Verso."""
    corpo = {"name": nome, "fields": ["Frente", "Verso"], "templates": list(templates), **extra}
    return _ok(client.post(f"{BASE}/notetypes", json=corpo))


def _nota(t, nt_id, frente="犬", verso="cachorro", deck="D"):
    """Cria uma nota num baralho (criado se preciso)."""
    decks = {d["name"]: d["id"] for d in t.list_decks()["decks"]}
    deck_id = decks.get(deck) or t.create_deck(deck)["deck"]["id"]
    return t.create_note(nt_id, {"Frente": frente, "Verso": verso}, deck_id)["note"]


def _ords(t, note_id):
    """Posições dos cards vivos de uma nota."""
    return [c["template_ord"] for c in t.get_note(note_id)["note"]["cards"]]


def _desfazer(client, recurso, revision_id):
    """Pede o Desfazer de uma ação de modelo, preset ou baralho."""
    return client.post(f"{BASE}/{recurso}/undo", json={"revision_id": revision_id})


# ── filtro (puro, sem banco) ─────────────────────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("novo", [
    '<a href="java&#9;script:x()">a</a>',
    '<a href="java&Tab;script:x()">a</a>',
    '<a href="java&#x0A;script:x()">a</a>',
    '<img src="a.png" on{{#Frente}}{{/Frente}}error="x()">',
    '<img src="a.png" on{{^Frente}}zz{{/Frente}}error="x()">',
    '<img src="a.png" on{{#Frente}}er{{#Verso}}zz{{/Verso}}ror{{/Frente}}="x()">',
    '<img src="a.png" on{{Verso}}error="x()">',
    "<img\nonerror=x()>",
    "<style>@import 'x.css';</style>",
    '<div style="background:url(https://evil.example/a.png)">a</div>',
    '<img src=https://evil.example/a.png>',
    '<img src = "//evil.example/a.png">',
    '<img srcset="a.png 1x, https://evil.example/b.png 2x">',
    '<source srcset=//evil.example/b.png>',
    '<video poster="https://evil.example/p.png">',
    '<svg><image href="https://evil.example/a.png"/></svg>',
    '<img src="ht&#9;tps://evil.example/a.png">',
])
def test_filtro_recusa_codigo_novo(novo):
    from agents.kurisu.cards import safety

    assert safety.adds_code("{{Frente}}", "{{Frente}}" + novo)


@pytest.mark.parametrize("css", [
    "@import 'outro.css';",
    "@\\69mport url(x.css);",
    ".a{background:url(https://evil.example/a.png)}",
    ".a{background:url('//evil.example/a.png')}",
    ".a{background:u\\72l(http://evil.example/a.png)}",
    ".a{background:url(\\68ttp://evil.example/a.png)}",
    '.a{background:image-set("https://evil.example/a.png" 1x)}',
])
def test_filtro_recusa_css_remoto(css):
    from agents.kurisu.cards import safety

    assert safety.adds_code(".card{}", ".card{}" + css, css=True)


@pytest.mark.parametrize("texto", [
    "@font-face{font-family:x;src:url('_fonte.woff2')}",
    ".a{background:url(data:image/png;base64,AAAA)}",
    '<div class="{{#Frente}}ativo{{/Frente}}">{{Frente}}</div>',
    '<a href="https://jisho.org/search/{{Frente}}">dicionário</a>',
    '<img src="_logo.png"><img src="{{Frente}}" srcset="a.png 1x, b.png 2x">',
    '<img data-src="x" src="data:image/png;base64,AA//BB">',
])
def test_filtro_aceita_o_que_e_inofensivo(texto):
    from agents.kurisu.cards import safety

    assert not safety.adds_code("", texto)


def test_filtro_mantem_o_codigo_que_ja_existia():
    from agents.kurisu.cards import safety

    velho = '<script>a()</script>{{Frente}}'
    assert not safety.adds_code(velho, velho + " <b>x</b>")


# ── modelos: CRUD, Desfazer e cards ──────────────────────────────────────────────────────────────────────────

@precisa_banco
def test_criar_modelo_e_desfazer(client, t):
    criado = _modelo(client)
    nt_id = criado["notetype"]["id"]
    assert criado["revision_id"] and criado["notetype"]["version"]
    assert _ok(client.get(f"{BASE}/notetypes/{nt_id}"))["notetype"]["note_count"] == 0

    assert _ok(_desfazer(client, "notetypes", criado["revision_id"]))["duplicate"] is False
    assert client.get(f"{BASE}/notetypes/{nt_id}").status_code == 404
    assert _ok(_desfazer(client, "notetypes", criado["revision_id"]))["duplicate"] is True


@precisa_banco
def test_criar_modelo_repetido_nao_duplica(client, t):
    op = "11111111-1111-1111-1111-111111111111"
    a, b = _modelo(client, client_op_id=op), _modelo(client, client_op_id=op)
    assert b["duplicate"] is True and b["notetype"]["id"] == a["notetype"]["id"]
    assert b["revision_id"] == a["revision_id"]


@precisa_banco
def test_desfazer_criacao_com_notas_da_409(client, t):
    criado = _modelo(client)
    _nota(t, criado["notetype"]["id"])
    assert _desfazer(client, "notetypes", criado["revision_id"]).status_code == 409


@precisa_banco
def test_template_novo_cria_card_nas_notas_antigas_e_desfaz(client, t):
    nt_id = _modelo(client)["notetype"]["id"]
    nota, sem_verso = _nota(t, nt_id), _nota(t, nt_id, "猫", "")

    feito = _ok(client.patch(f"{BASE}/notetypes/{nt_id}", json={"templates": [UM, VOLTA]}))
    assert feito["cards_criados"] == 1
    assert _ords(t, nota["id"]) == [0, 1] and _ords(t, sem_verso["id"]) == [0]

    _ok(_desfazer(client, "notetypes", feito["revision_id"]))
    assert _ords(t, nota["id"]) == [0]
    # Removido pelo Desfazer (não pela pessoa): volta quando o template volta.
    assert _ok(client.patch(f"{BASE}/notetypes/{nt_id}", json={"templates": [UM, VOLTA]}))["cards_criados"] == 1
    assert _ords(t, nota["id"]) == [0, 1]


@precisa_banco
def test_editar_nota_cria_card_que_nunca_existiu(client, t):
    """Nota antiga de um tipo que ganhou template por outro caminho (sem linha nenhuma em anki_cards)."""
    import json

    from agents.db import run_dml

    nt_id = _modelo(client)["notetype"]["id"]
    nota = _nota(t, nt_id)
    run_dml("UPDATE anki_notetypes SET templates = %s WHERE id = %s",
            (json.dumps([{"ord": 0, **UM}, {"ord": 1, **VOLTA}]), nt_id))
    assert t.update_note(nota["id"], fields={"Verso": "cão"})["status"] == "ok"
    assert _ords(t, nota["id"]) == [0, 1]


@precisa_banco
def test_template_novo_nao_revive_card_apagado_pela_pessoa(client, t):
    nt_id = _modelo(client)["notetype"]["id"]
    nota = _nota(t, nt_id, deck="Apagado")
    t.delete_deck(t.list_decks()["decks"][0]["id"])
    assert _ok(client.patch(f"{BASE}/notetypes/{nt_id}", json={"templates": [UM, VOLTA]}))["cards_criados"] == 0
    assert _ords(t, nota["id"]) == []


@precisa_banco
def test_desfazer_template_novo_ja_estudado_da_409(client, t):
    nt_id = _modelo(client)["notetype"]["id"]
    nota = _nota(t, nt_id)
    feito = _ok(client.patch(f"{BASE}/notetypes/{nt_id}", json={"templates": [UM, VOLTA]}))
    card = t.get_note(nota["id"])["note"]["cards"][1]["id"]
    assert t.record_review(card, rating=3)["status"] == "ok"
    assert _desfazer(client, "notetypes", feito["revision_id"]).status_code == 409
    assert _ords(t, nota["id"]) == [0, 1]


@precisa_banco
def test_remover_ultimo_template_apaga_cards_e_desfaz(client, t):
    nt_id = _modelo(client, (UM, VOLTA))["notetype"]["id"]
    nota = _nota(t, nt_id)
    feito = _ok(client.patch(f"{BASE}/notetypes/{nt_id}", json={"templates": [UM]}))
    assert feito["cards_removidos"] == 1 and _ords(t, nota["id"]) == [0]
    _ok(_desfazer(client, "notetypes", feito["revision_id"]))
    assert _ords(t, nota["id"]) == [0, 1]


@precisa_banco
def test_remover_template_do_meio_com_notas_e_recusado(client, t):
    nt_id = _modelo(client, (UM, VOLTA))["notetype"]["id"]
    _nota(t, nt_id)
    r = client.patch(f"{BASE}/notetypes/{nt_id}", json={"templates": [{"ord": 1, **VOLTA}]})
    assert r.status_code == 400


@precisa_banco
def test_renomear_campo_migra_notas_e_templates_e_desfaz(client, t):
    nt_id = _modelo(client)["notetype"]["id"]
    nota = _nota(t, nt_id)
    feito = _ok(client.patch(f"{BASE}/notetypes/{nt_id}", json={"fields": ["Palavra", "Verso"]}))
    assert feito["notetype"]["templates"][0]["qfmt"] == "{{Palavra}}"
    assert t.get_note(nota["id"])["note"]["fields"] == {"Palavra": "犬", "Verso": "cachorro"}
    _ok(_desfazer(client, "notetypes", feito["revision_id"]))
    assert t.get_note(nota["id"])["note"]["fields"] == {"Frente": "犬", "Verso": "cachorro"}


@precisa_banco
def test_reordenar_campos_nao_troca_conteudo(client, t):
    nt_id = _modelo(client)["notetype"]["id"]
    nota = _nota(t, nt_id)
    _ok(client.patch(f"{BASE}/notetypes/{nt_id}", json={"fields": ["Verso", "Frente"]}))
    assert t.get_note(nota["id"])["note"]["fields"] == {"Frente": "犬", "Verso": "cachorro"}


@precisa_banco
def test_versao_antiga_e_desfazer_atrasado_dao_409(client, t):
    criado = _modelo(client)
    nt_id, versao = criado["notetype"]["id"], criado["notetype"]["version"]
    primeiro = _ok(client.patch(f"{BASE}/notetypes/{nt_id}", json={"css": ".a{}", "base_version": versao}))
    assert client.patch(f"{BASE}/notetypes/{nt_id}", json={"css": ".b{}", "base_version": versao}).status_code == 409
    _ok(client.patch(f"{BASE}/notetypes/{nt_id}", json={"css": ".c{}"}))
    assert _desfazer(client, "notetypes", primeiro["revision_id"]).status_code == 409


@precisa_banco
def test_apagar_modelo_e_desfazer(client, t):
    nt_id = _modelo(client)["notetype"]["id"]
    apagado = _ok(client.delete(f"{BASE}/notetypes/{nt_id}"))
    assert _ok(client.delete(f"{BASE}/notetypes/{nt_id}"))["revision_id"] == apagado["revision_id"]
    _ok(_desfazer(client, "notetypes", apagado["revision_id"]))
    assert client.get(f"{BASE}/notetypes/{nt_id}").status_code == 200


@precisa_banco
def test_modelo_nativo_nao_apaga(client, t):
    nativo = next(n["id"] for n in t.list_notetypes()["notetypes"] if n["name"] == "Básico")
    assert client.delete(f"{BASE}/notetypes/{nativo}").status_code == 400


@precisa_banco
@pytest.mark.parametrize("corpo", [
    {"css": "@import 'x.css';"},
    {"templates": [{**UM, "qfmt": '{{Frente}}<img src=a on{{#Frente}}{{/Frente}}error="x()">'}]},
    {"templates": [{**UM, "qfmt": "{{NaoExiste}}"}]},
    {"templates": [{**UM, "qfmt": "{{#Frente}}sem fim"}]},
])
def test_rota_aplica_o_filtro(client, t, corpo):
    nt_id = _modelo(client)["notetype"]["id"]
    assert client.patch(f"{BASE}/notetypes/{nt_id}", json=corpo).status_code == 400


@precisa_banco
def test_criar_modelo_com_script_e_recusado(client, t):
    r = client.post(f"{BASE}/notetypes", json={"name": "X", "fields": ["Frente"],
                                              "templates": [{"qfmt": "{{Frente}}<script>x()</script>"}]})
    assert r.status_code == 400


# ── presets e baralhos ───────────────────────────────────────────────────────────────────────────────────────

@precisa_banco
def test_editar_preset_e_desfazer(client, t):
    pid = _ok(client.post(f"{BASE}/presets", json={"name": "JP"}))["preset"]["id"]
    mudancas = {"new_per_day": 3, "desired_retention": 0.85, "easy_days": [1, 1, 1, 1, 1, 0, 0],
                "learning_steps_sec": [30], "leech_action": "suspend", "autoplay_audio": False,
                "review_sort_order": "random", "bury_new_siblings": False, "reviews_per_day": 9,
                "relearning_steps_sec": [60], "leech_threshold": 3}
    antes = _ok(client.get(f"{BASE}/presets/{pid}"))["preset"]
    feito = _ok(client.patch(f"{BASE}/presets/{pid}", json=mudancas))
    assert all(feito["preset"][k] == v for k, v in mudancas.items())
    _ok(_desfazer(client, "presets", feito["revision_id"]))
    depois = _ok(client.get(f"{BASE}/presets/{pid}"))["preset"]
    assert all(depois[k] == antes[k] for k in mudancas)
    assert _ok(_desfazer(client, "presets", feito["revision_id"]))["duplicate"] is True


@precisa_banco
def test_desfazer_preset_mudado_depois_da_409(client, t):
    pid = _ok(client.post(f"{BASE}/presets", json={"name": "JP"}))["preset"]["id"]
    a = _ok(client.patch(f"{BASE}/presets/{pid}", json={"new_per_day": 3}))
    _ok(client.patch(f"{BASE}/presets/{pid}", json={"new_per_day": 4}))
    assert _desfazer(client, "presets", a["revision_id"]).status_code == 409


@precisa_banco
def test_apagar_preset_e_desfazer(client, t):
    pid = _ok(client.post(f"{BASE}/presets", json={"name": "JP", "new_per_day": 7}))["preset"]["id"]
    apagado = _ok(client.delete(f"{BASE}/presets/{pid}"))
    assert _ok(client.delete(f"{BASE}/presets/{pid}"))["revision_id"] == apagado["revision_id"]
    _ok(_desfazer(client, "presets", apagado["revision_id"]))
    assert _ok(client.get(f"{BASE}/presets/{pid}"))["preset"]["new_per_day"] == 7


@precisa_banco
def test_renomear_baralho_e_desfazer(client, t):
    pai = t.create_deck("A::B")["deck"]
    raiz = next(d["id"] for d in t.list_decks()["decks"] if d["name"] == "A")
    feito = _ok(client.patch(f"{BASE}/decks/{raiz}", json={"name": "X::Y", "lang": "ja"}))
    assert {d["name"] for d in t.list_decks()["decks"]} == {"X", "X::Y", "X::Y::B"}
    _ok(_desfazer(client, "decks", feito["revision_id"]))
    decks = {d["name"]: d for d in t.list_decks()["decks"]}
    assert set(decks) == {"A", "A::B"} and decks["A"]["lang"] is None and decks["A::B"]["id"] == pai["id"]


@precisa_banco
def test_apagar_baralho_e_desfazer_sem_reviver_nota_apagada(client, t):
    nt_id = _modelo(client)["notetype"]["id"]
    fica, sai = _nota(t, nt_id, deck="A"), _nota(t, nt_id, "猫", "gato", deck="A::B")
    t.delete_note(sai["id"])
    deck_a = next(d["id"] for d in t.list_decks()["decks"] if d["name"] == "A")
    apagado = _ok(client.delete(f"{BASE}/decks/{deck_a}"))
    assert _ok(client.delete(f"{BASE}/decks/{deck_a}"))["revision_id"] == apagado["revision_id"]
    _ok(_desfazer(client, "decks", apagado["revision_id"]))
    assert _ords(t, fica["id"]) == [0] and t.get_note(sai["id"])["status"] == "error"
    assert {d["name"] for d in t.list_decks()["decks"]} == {"A", "A::B"}


@precisa_banco
def test_desfazer_baralho_com_nota_apagada_depois_da_409(client, t):
    nt_id = _modelo(client)["notetype"]["id"]
    nota = _nota(t, nt_id, deck="A")
    deck_a = t.list_decks()["decks"][0]["id"]
    apagado = _ok(client.delete(f"{BASE}/decks/{deck_a}"))
    t.delete_note(nota["id"])
    assert _desfazer(client, "decks", apagado["revision_id"]).status_code == 409


@precisa_banco
def test_limite_so_hoje_tem_desfazer(client, t):
    deck = t.create_deck("A")["deck"]["id"]
    feito = _ok(client.post(f"{BASE}/decks/{deck}/override", json={"new_today": 2}))
    _ok(_desfazer(client, "decks", feito["revision_id"]))
    assert t.get_deck(deck)["deck"]["today_new_override"] is None


@precisa_banco
def test_desfazer_de_outro_recurso_nao_serve(client, t):
    criado = _modelo(client)
    assert _desfazer(client, "presets", criado["revision_id"]).status_code == 404
    assert client.post(f"{BASE}/notes/undo", json={"revision_id": criado["revision_id"]}).status_code == 404


# ── o Desfazer de nota continua valendo depois de mexer no modelo ────────────────────────────────────────────

@precisa_banco
def test_desfazer_exclusao_de_nota_depois_de_renomear_campo(client, t):
    nt_id = _modelo(client)["notetype"]["id"]
    nota = _nota(t, nt_id)
    apagada = t.delete_note(nota["id"])
    _ok(client.patch(f"{BASE}/notetypes/{nt_id}", json={"fields": ["Palavra", "Verso"]}))
    assert _ok(client.post(f"{BASE}/notes/undo", json={"revision_id": apagada["revision_id"]}))["note"]["fields"] == {
        "Palavra": "犬", "Verso": "cachorro"}


@precisa_banco
def test_desfazer_criacao_de_nota_depois_de_template_ir_e_voltar(client, t):
    nt_id = _modelo(client)["notetype"]["id"]
    deck = t.create_deck("D")["deck"]["id"]
    criada = t.create_note(nt_id, {"Frente": "犬", "Verso": "cachorro"}, deck)
    feito = _ok(client.patch(f"{BASE}/notetypes/{nt_id}", json={"templates": [UM, VOLTA]}))
    _ok(_desfazer(client, "notetypes", feito["revision_id"]))
    assert client.post(f"{BASE}/notes/undo", json={"revision_id": criada["revision_id"]}).status_code == 200


@precisa_banco
def test_desfazer_exclusao_nao_devolve_card_de_template_removido(client, t):
    nt_id = _modelo(client, (UM, VOLTA))["notetype"]["id"]
    nota = _nota(t, nt_id)
    apagada = t.delete_note(nota["id"])
    feito = _ok(client.patch(f"{BASE}/notetypes/{nt_id}", json={"templates": [UM]}))
    assert client.post(f"{BASE}/notes/undo", json={"revision_id": apagada["revision_id"]}).status_code == 409
    _ok(_desfazer(client, "notetypes", feito["revision_id"]))
    _ok(client.post(f"{BASE}/notes/undo", json={"revision_id": apagada["revision_id"]}))
    assert _ords(t, nota["id"]) == [0, 1]


# ── revisão: nenhum Desfazer deixa card vivo em baralho apagado nem baralho vivo sob pai apagado ─────────────

def _invariante():
    """Falha se existe card vivo em baralho apagado ou baralho vivo com pai apagado."""
    from agents.db import run_select

    assert not run_select("SELECT c.id FROM anki_cards c JOIN anki_decks d ON d.id = c.deck_id"
                         " WHERE c.deleted_at IS NULL AND d.deleted_at IS NOT NULL")
    assert not run_select("SELECT d.id FROM anki_decks d JOIN anki_decks p ON p.id = d.parent_id"
                         " WHERE d.deleted_at IS NULL AND p.deleted_at IS NOT NULL")


def _deck_id(t, nome):
    """ID de um baralho vivo pelo nome."""
    return next(d["id"] for d in t.list_decks()["decks"] if d["name"] == nome)


def _desfazer_nota(client, revision_id):
    """Desfazer de uma ação de nota."""
    return client.post(f"{BASE}/notes/undo", json={"revision_id": revision_id})


@precisa_banco
@pytest.mark.parametrize("exclusao", ["baralho", "nota"])
def test_desfazer_template_espera_a_exclusao_ser_desfeita(client, t, exclusao):
    nt_id = _modelo(client)["notetype"]["id"]
    nota = _nota(t, nt_id, deck="A")
    feito = _ok(client.patch(f"{BASE}/notetypes/{nt_id}", json={"templates": [UM, VOLTA]}))
    if exclusao == "baralho":
        recurso, apagado = "decks", _ok(client.delete(f"{BASE}/decks/{_deck_id(t, 'A')}"))
        volta = lambda: _desfazer(client, recurso, apagado["revision_id"])  # noqa: E731
    else:
        apagado = t.delete_note(nota["id"])
        volta = lambda: _desfazer_nota(client, apagado["revision_id"])  # noqa: E731
    assert _desfazer(client, "notetypes", feito["revision_id"]).status_code == 409
    _ok(volta())
    _invariante()
    _ok(_desfazer(client, "notetypes", feito["revision_id"]))
    assert _ords(t, nota["id"]) == [0]
    _invariante()


@precisa_banco
def test_desfazer_criacao_do_modelo_espera_a_exclusao_da_nota(client, t):
    criado = _modelo(client)
    nota = _nota(t, criado["notetype"]["id"])
    apagada = t.delete_note(nota["id"])
    assert _desfazer(client, "notetypes", criado["revision_id"]).status_code == 409
    _ok(_desfazer_nota(client, apagada["revision_id"]))


@precisa_banco
def test_desfazer_remocao_de_template_nao_revive_em_baralho_apagado(client, t):
    nt_id = _modelo(client, (UM, VOLTA))["notetype"]["id"]
    nota = _nota(t, nt_id, deck="A")
    feito = _ok(client.patch(f"{BASE}/notetypes/{nt_id}", json={"templates": [UM]}))
    apagado = _ok(client.delete(f"{BASE}/decks/{_deck_id(t, 'A')}"))
    assert _desfazer(client, "notetypes", feito["revision_id"]).status_code == 409
    _invariante()
    _ok(_desfazer(client, "decks", apagado["revision_id"]))
    _ok(_desfazer(client, "notetypes", feito["revision_id"]))
    assert _ords(t, nota["id"]) == [0, 1]
    _invariante()


@precisa_banco
@pytest.mark.parametrize("apagar", ["A", "B"])
def test_desfazer_mudanca_de_baralho_nao_fica_sob_pai_apagado(client, t, apagar):
    t.create_deck("A::x")
    t.create_deck("B")
    movido = _ok(client.patch(f"{BASE}/decks/{_deck_id(t, 'A::x')}", json={"name": "B::x"}))
    apagado = _ok(client.delete(f"{BASE}/decks/{_deck_id(t, apagar)}"))
    assert _desfazer(client, "decks", movido["revision_id"]).status_code == 409
    _invariante()
    _ok(_desfazer(client, "decks", apagado["revision_id"]))
    _ok(_desfazer(client, "decks", movido["revision_id"]))
    assert "A::x" in {d["name"] for d in t.list_decks()["decks"]}
    _invariante()


# ── template novo no lugar de um removido ────────────────────────────────────────────────────────────────────

@precisa_banco
def test_template_no_lugar_do_removido_cria_card_novo_e_desfaz_com_historico(client, t):
    nt_id = _modelo(client, (UM, VOLTA))["notetype"]["id"]
    nota, vazia = _nota(t, nt_id), _nota(t, nt_id, "猫", "gato")
    antigo = t.get_note(nota["id"])["note"]["cards"][1]["id"]
    assert t.record_review(antigo, rating=3)["status"] == "ok"
    estudado = t.get_card(antigo)["card"]
    removido = _ok(client.patch(f"{BASE}/notetypes/{nt_id}", json={"templates": [UM]}))
    assert t.update_note(vazia["id"], fields={"Verso": ""})["status"] == "ok"

    novo = _ok(client.patch(f"{BASE}/notetypes/{nt_id}", json={"templates": [UM, VOLTA]}))
    assert novo["cards_criados"] == 1 and _ords(t, nota["id"]) == [0, 1]
    card = t.get_card(antigo)["card"]
    assert card["queue"] == "new" and card["reps"] == 0
    # Quem não tinha o campo ganha o card quando preencher.
    preenchida = t.update_note(vazia["id"], fields={"Verso": "gato"})
    assert _ords(t, vazia["id"]) == [0, 1]

    assert _desfazer(client, "notetypes", novo["revision_id"]).status_code == 409  # há nota mais nova usando
    _ok(_desfazer_nota(client, preenchida["revision_id"]))
    _ok(_desfazer(client, "notetypes", novo["revision_id"]))
    assert _ords(t, nota["id"]) == [0]
    _ok(_desfazer(client, "notetypes", removido["revision_id"]))
    volta = t.get_card(antigo)["card"]
    assert (volta["queue"], volta["reps"], volta["stability"]) == (estudado["queue"], 1, estudado["stability"])
    _invariante()


@precisa_banco
def test_template_no_lugar_do_removido_nao_revive_o_que_o_baralho_apagou(client, t):
    nt_id = _modelo(client, (UM, VOLTA))["notetype"]["id"]
    nota = _nota(t, nt_id, deck="A")
    t.delete_deck(_deck_id(t, "A"))
    _ok(client.patch(f"{BASE}/notetypes/{nt_id}", json={"templates": [UM]}))
    assert _ok(client.patch(f"{BASE}/notetypes/{nt_id}", json={"templates": [UM, VOLTA]}))["cards_criados"] == 0
    assert _ords(t, nota["id"]) == []


# ── PATCH repetido mantém o Desfazer ─────────────────────────────────────────────────────────────────────────

@precisa_banco
def test_patch_repetido_devolve_o_mesmo_revision_id(client, t):
    pid = _ok(client.post(f"{BASE}/presets", json={"name": "JP"}))["preset"]["id"]
    deck = t.create_deck("A")["deck"]["id"]
    for metodo, rota, corpo in (("patch", f"presets/{pid}", {"new_per_day": 3}),
                                ("patch", f"decks/{deck}", {"name": "Z"}),
                                ("post", f"decks/{deck}/override", {"new_today": 2})):
        a, b = (_ok(getattr(client, metodo)(f"{BASE}/{rota}", json=corpo)) for _ in range(2))
        assert b["revision_id"] == a["revision_id"] is not None and b["duplicate"] is True


@precisa_banco
@pytest.mark.parametrize("exclusao", ["baralho", "template"])
def test_desfazer_melhoria_espera_a_exclusao_do_card_criado(client, t, exclusao):
    """Sem o 409, desfazer a exclusão depois traria de volta o card de uma melhoria já desfeita."""
    from agents.kurisu.cards import improvements

    nt_id = _modelo(client, (UM, VOLTA))["notetype"]["id"]
    nota = _nota(t, nt_id, "犬", "", deck="A")
    melhoria = improvements.melhorar_card(nota["cards"][0]["id"], campos={"Verso": "cachorro"})
    assert melhoria["status"] == "ok" and _ords(t, nota["id"]) == [0, 1]
    if exclusao == "baralho":
        recurso, apagado = "decks", _ok(client.delete(f"{BASE}/decks/{_deck_id(t, 'A')}"))
    else:
        recurso, apagado = "notetypes", _ok(client.patch(f"{BASE}/notetypes/{nt_id}", json={"templates": [UM]}))
    lote = f"{BASE}/proposals/{melhoria['batch_id']}/undo"
    assert client.post(lote).status_code == 409
    assert t.get_note(nota["id"])["note"]["fields"]["Verso"] == "cachorro"
    _ok(_desfazer(client, recurso, apagado["revision_id"]))
    _ok(client.post(lote))
    assert _ords(t, nota["id"]) == [0]
    _invariante()


# ── todo "desfaça X antes" precisa ter um X que se possa desfazer ────────────────────────────────────────────

@precisa_banco
def test_desfazer_remocao_depois_de_desfazer_a_criacao_da_nota(client, t):
    nt_id = _modelo(client)["notetype"]["id"]
    deck = t.create_deck("D")["deck"]["id"]
    criada, fica = t.create_note(nt_id, {"Frente": "犬", "Verso": "cão"}, deck), _nota(t, nt_id, "猫", "gato")
    posto = _ok(client.patch(f"{BASE}/notetypes/{nt_id}", json={"templates": [UM, VOLTA]}))
    removido = _ok(client.patch(f"{BASE}/notetypes/{nt_id}", json={"templates": [UM]}))
    _ok(_desfazer_nota(client, criada["revision_id"]))
    _ok(_desfazer(client, "notetypes", removido["revision_id"]))
    assert _ords(t, fica["id"]) == [0, 1]
    from agents.db import run_select
    assert not run_select("SELECT c.id FROM anki_cards c JOIN anki_notes n ON n.id = c.note_id"
                          " WHERE c.deleted_at IS NULL AND n.deleted_at IS NOT NULL")
    _ok(_desfazer(client, "notetypes", posto["revision_id"]))
    _invariante()


@precisa_banco
def test_baralho_recriado_nao_prende_o_desfazer_da_exclusao(client, t):
    nt_id = _modelo(client)["notetype"]["id"]
    nota = _nota(t, nt_id, deck="A")
    posto = _ok(client.patch(f"{BASE}/notetypes/{nt_id}", json={"templates": [UM, VOLTA]}))
    apagado = _ok(client.delete(f"{BASE}/decks/{_deck_id(t, 'A')}"))
    t.create_deck("A")  # revive a mesma linha, sem os cards
    assert _desfazer(client, "notetypes", posto["revision_id"]).status_code == 409
    _ok(_desfazer(client, "decks", apagado["revision_id"]))
    assert _ords(t, nota["id"]) == [0, 1]
    _ok(_desfazer(client, "notetypes", posto["revision_id"]))
    _invariante()


@precisa_banco
def test_desfazer_renomeacao_nao_apaga_pai_que_uma_exclusao_precisa(client, t):
    t.create_deck("x")
    t.create_deck("y")
    movido = _ok(client.patch(f"{BASE}/decks/{_deck_id(t, 'x')}", json={"name": "C::x"}))  # cria C
    _ok(client.patch(f"{BASE}/decks/{_deck_id(t, 'y')}", json={"name": "C::y"}))
    apagado = _ok(client.delete(f"{BASE}/decks/{_deck_id(t, 'C::y')}"))
    _ok(_desfazer(client, "decks", movido["revision_id"]))
    _ok(_desfazer(client, "decks", apagado["revision_id"]))
    _invariante()


@precisa_banco
def test_recusa_de_desfazer_criacao_do_tipo_nao_manda_fazer_o_impossivel(client, t):
    criado = _modelo(client)
    nota = _nota(t, criado["notetype"]["id"])
    viva = _desfazer(client, "notetypes", criado["revision_id"])
    t.delete_note(nota["id"])
    apagada = _desfazer(client, "notetypes", criado["revision_id"])
    assert viva.status_code == apagada.status_code == 409
    assert "apague as notas" not in viva.json()["detail"]  # apagar levaria à outra recusa
    _ok(client.delete(f"{BASE}/notetypes/{criado['notetype']['id']}"))  # a saída que a mensagem indica
