"""Editor de card (spec 089, T031): rotas de nota, Desfazer, duplicata e campo fixo.

Rodam só com ``KURISU_CARDS_TEST_DATABASE_URL`` apontando para um PostgreSQL descartável.
"""

import os
import threading

import pytest
from fastapi.testclient import TestClient

pytestmark = pytest.mark.skipif(not os.environ.get("KURISU_CARDS_TEST_DATABASE_URL"), reason="Banco descartável não configurado")
BASE = "/api/kurisu/cards"


@pytest.fixture(scope="module")
def _banco():
    """Banco temporário do módulo."""
    from tests.agents.db_testing import banco_temporario

    original = {k: os.environ.get(k) for k in ("DATABASE_URL", "DB_POOL_ENABLED")}
    os.environ["DATABASE_URL"] = os.environ["KURISU_CARDS_TEST_DATABASE_URL"]
    os.environ["DB_POOL_ENABLED"] = "false"
    try:
        with banco_temporario("kurisu_cards_editor_pytest", ["agents/kurisu/cards/schema_pg.sql"]):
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


def _tipo(t, nome="Básico"):
    """ID de um tipo de nota seed."""
    return next(n["id"] for n in t.list_notetypes()["notetypes"] if n["name"] == nome)


def _deck(t, nome="D"):
    """Cria um baralho e devolve o ID."""
    return t.create_deck(nome)["deck"]["id"]


def _criar(client, t, deck_id, frente="犬", verso="cachorro", **extra):
    """Cria uma nota Básico pelo HTTP."""
    r = client.post(f"{BASE}/notes", json={"notetype_id": _tipo(t), "deck_id": deck_id,
                                          "fields": {"Frente": frente, "Verso": verso}, **extra})
    assert r.status_code == 200, r.text
    return r.json()


def _desfazer(client, revision_id):
    """Pede o Desfazer de uma ação."""
    return client.post(f"{BASE}/notes/undo", json={"revision_id": revision_id})


def _um(sql, *args):
    """Primeira linha de uma consulta."""
    from agents.db import run_select

    return run_select(sql, args)[0]


def test_criar_ler_editar_apagar_devolvem_revision_id(client, t):
    """O CRUD do editor funciona pelo HTTP e cada gravação identifica a própria ação."""
    deck = _deck(t)
    criada = _criar(client, t, deck, tags=["jp::n5"])
    nid = criada["note"]["id"]
    assert criada["revision_id"] and criada["note"]["cards"][0]["deck_id"] == deck
    assert client.get(f"{BASE}/notes/{nid}").json()["note"]["tags"] == ["jp::n5"]
    editada = client.patch(f"{BASE}/notes/{nid}", json={"fields": {"Verso": "cão"}, "tags": ["a"]}).json()
    assert editada["revision_id"] > criada["revision_id"] and editada["note"]["fields"] == {"Frente": "犬", "Verso": "cão"}
    apagada = client.delete(f"{BASE}/notes/{nid}").json()
    assert apagada["revision_id"] > editada["revision_id"] and apagada["cards"] == 1
    assert client.get(f"{BASE}/notes/{nid}").status_code == 404


def test_corpo_invalido_vira_erro_amigavel(client, t):
    """Campo desconhecido, NUL, tipo inexistente e frente vazia nunca viram 500."""
    deck = _deck(t)
    nid = _criar(client, t, deck)["note"]["id"]
    base = {"notetype_id": _tipo(t), "deck_id": deck, "fields": {"Frente": "x"}}
    assert client.post(f"{BASE}/notes", json={**base, "guid": "meu"}).status_code == 422
    assert client.post(f"{BASE}/notes", json={**base, "fields": {"Frente": "a\u0000"}}).status_code == 422
    assert client.post(f"{BASE}/notes", json={**base, "notetype_id": 999999}).status_code == 404
    assert client.post(f"{BASE}/notes", json={**base, "fields": {"Frente": ""}}).status_code == 400
    assert client.post(f"{BASE}/notes", json={**base, "fields": {"Nada": "x"}}).status_code == 400
    assert client.patch(f"{BASE}/notes/{nid}", json={"notetype_id": 1}).status_code == 422
    assert client.patch(f"{BASE}/notes/{nid}", json={"deck_id": 999999}).status_code == 404
    assert client.post(f"{BASE}/notes/undo", json={}).status_code == 422
    assert _desfazer(client, 999999).status_code == 404


def test_edicao_sem_mudanca_nao_gera_acao(client, t):
    """Salvar sem mudar nada não cria o que desfazer."""
    nid = _criar(client, t, _deck(t))["note"]["id"]
    r = client.patch(f"{BASE}/notes/{nid}", json={"fields": {"Verso": "cachorro"}}).json()
    assert r["status"] == "ok" and r["revision_id"] is None


def test_desfazer_criacao_preserva_guid_e_repetir_nao_faz_nada(client, t):
    """Desfazer a criação apaga de forma recuperável; repetir responde ``duplicate``."""
    deck = _deck(t)
    outra = _criar(client, t, deck, frente="猫")["note"]["id"]
    criada = _criar(client, t, deck)
    r = _desfazer(client, criada["revision_id"]).json()
    assert (r["duplicate"], r["action"], r["note"]) == (False, "create", None)
    linha = _um("SELECT guid, deleted_at FROM anki_notes WHERE id = %s", criada["note"]["id"])
    assert linha["guid"] == criada["note"]["guid"] and linha["deleted_at"] is not None
    assert _desfazer(client, criada["revision_id"]).json()["duplicate"] is True
    assert client.get(f"{BASE}/notes/{outra}").status_code == 200


def test_desfazer_criacao_de_nota_ja_estudada_da_409(client, t):
    """Se o card já foi respondido, desfazer a criação não apaga nada."""
    criada = _criar(client, t, _deck(t))
    assert t.record_review(criada["note"]["cards"][0]["id"], rating=3)["status"] == "ok"
    assert _desfazer(client, criada["revision_id"]).status_code == 409
    assert client.get(f"{BASE}/notes/{criada['note']['id']}").status_code == 200


def test_desfazer_edicao_so_a_mais_recente_e_na_ordem(client, t):
    """Uma ação antiga dá 409; desfazendo da mais nova para a mais velha volta tudo."""
    criada = _criar(client, t, _deck(t))
    nid = criada["note"]["id"]
    um = client.patch(f"{BASE}/notes/{nid}", json={"fields": {"Verso": "um"}}).json()["revision_id"]
    dois = client.patch(f"{BASE}/notes/{nid}", json={"fields": {"Verso": "dois"}, "kurisu_notes": "n"}).json()["revision_id"]
    assert _desfazer(client, um).status_code == 409
    assert _desfazer(client, dois).json()["note"]["fields"]["Verso"] == "um"
    assert _desfazer(client, dois).json()["duplicate"] is True
    assert client.get(f"{BASE}/notes/{nid}").json()["note"]["fields"]["Verso"] == "um"  # repetir não desfez a 'um'
    assert _desfazer(client, um).json()["note"]["fields"]["Verso"] == "cachorro"
    assert _um("SELECT search_text FROM anki_notes WHERE id = %s", nid)["search_text"] == "犬 cachorro"


def test_desfazer_edicao_da_409_se_a_nota_mudou_por_fora(client, t):
    """Mudança sem registro (importação, leech) também bloqueia o Desfazer."""
    from agents.db import run_dml

    nid = _criar(client, t, _deck(t))["note"]["id"]
    rev = client.patch(f"{BASE}/notes/{nid}", json={"tags": ["a"]}).json()["revision_id"]
    run_dml("UPDATE anki_notes SET tags = ARRAY['a', 'leech'] WHERE id = %s", (nid,))
    assert _desfazer(client, rev).status_code == 409
    assert client.get(f"{BASE}/notes/{nid}").json()["note"]["tags"] == ["a", "leech"]


def test_desfazer_edicao_mantem_o_estudo_feito_depois(client, t):
    """Estudar o card não bloqueia desfazer texto e baralho, e o agendamento fica."""
    a, b = _deck(t, "A"), _deck(t, "B")
    criada = _criar(client, t, a)
    nid, cid = criada["note"]["id"], criada["note"]["cards"][0]["id"]
    rev = client.patch(f"{BASE}/notes/{nid}", json={"deck_id": b, "fields": {"Verso": "z"}}).json()["revision_id"]
    assert _um("SELECT deck_id FROM anki_cards WHERE id = %s", cid)["deck_id"] == b
    t.record_review(cid, rating=3)
    assert _desfazer(client, rev).status_code == 200
    card = _um("SELECT deck_id, reps FROM anki_cards WHERE id = %s", cid)
    assert (card["deck_id"], card["reps"]) == (a, 1)


def test_desfazer_edicao_que_criou_card(client, t):
    """Lacuna nova cria card; o Desfazer o remove, mas dá 409 se ele já foi estudado."""
    deck = _deck(t)
    r = client.post(f"{BASE}/notes", json={"notetype_id": _tipo(t, "Omissão de palavras (Cloze)"), "deck_id": deck,
                                          "fields": {"Texto": "{{c1::a}} b"}}).json()
    nid = r["note"]["id"]
    ed = client.patch(f"{BASE}/notes/{nid}", json={"fields": {"Texto": "{{c1::a}} {{c2::b}}"}}).json()
    assert len(ed["note"]["cards"]) == 2
    assert len(_desfazer(client, ed["revision_id"]).json()["note"]["cards"]) == 1
    # Uma lacuna com número novo cria outro card (o removido só volta com a mesma lacuna).
    ed = client.patch(f"{BASE}/notes/{nid}", json={"fields": {"Texto": "{{c1::a}} {{c3::b}}"}}).json()
    novo = next(c["id"] for c in ed["note"]["cards"] if c["template_ord"] == 2)
    t.record_review(novo, rating=3)
    assert _desfazer(client, ed["revision_id"]).status_code == 409
    assert len(client.get(f"{BASE}/notes/{nid}").json()["note"]["cards"]) == 2


def test_desfazer_exclusao_restaura_cards_e_historico(client, t):
    """Volta a nota com o mesmo guid, os mesmos cards e as revisões."""
    criada = _criar(client, t, _deck(t))
    nid, cid = criada["note"]["id"], criada["note"]["cards"][0]["id"]
    t.record_review(cid, rating=3)
    rev = client.delete(f"{BASE}/notes/{nid}").json()["revision_id"]
    r = _desfazer(client, rev).json()
    assert r["action"] == "delete" and r["note"]["guid"] == criada["note"]["guid"]
    assert [(c["id"], c["reps"]) for c in r["note"]["cards"]] == [(cid, 1)]
    assert _um("SELECT COUNT(*) AS n FROM anki_revlog WHERE card_id = %s", cid)["n"] == 1


def test_desfazer_exclusao_com_baralho_apagado_da_409(client, t):
    """Nunca devolve um card para um baralho que não existe mais."""
    deck = _deck(t)
    nid = _criar(client, t, deck)["note"]["id"]
    rev = client.delete(f"{BASE}/notes/{nid}").json()["revision_id"]
    t.delete_deck(deck)
    assert _desfazer(client, rev).status_code == 409
    assert client.get(f"{BASE}/notes/{nid}").status_code == 404


def test_dois_desfazer_ao_mesmo_tempo_aplicam_uma_vez(client, t):
    """Dois pedidos simultâneos da mesma ação: um aplica, o outro é repetição."""
    nid = _criar(client, t, _deck(t))["note"]["id"]
    rev = client.patch(f"{BASE}/notes/{nid}", json={"fields": {"Verso": "novo"}}).json()["revision_id"]
    largada, saidas = threading.Barrier(2), []

    def pedir():
        """Espera o outro e pede o Desfazer."""
        largada.wait()
        saidas.append(t.undo_note_action(rev))

    fios = [threading.Thread(target=pedir) for _ in range(2)]
    for fio in fios:
        fio.start()
    for fio in fios:
        fio.join()
    assert sorted((s["status"], s.get("duplicate")) for s in saidas) == [("ok", False), ("ok", True)]


def test_duplicata_antes_de_salvar(client, t):
    """Acha o mesmo primeiro campo (ignorando HTML) no mesmo tipo, menos a própria nota e as apagadas."""
    deck = _deck(t, "Japonês")
    nid = _criar(client, t, deck)["note"]["id"]

    def checar(frente, **extra):
        """Consulta a duplicata pelo HTTP."""
        r = client.post(f"{BASE}/notes/duplicates", json={"notetype_id": _tipo(t), "fields": {"Frente": frente}, **extra})
        assert r.status_code == 200, r.text
        return r.json()["duplicates"]

    achada = checar("<b>犬</b>")
    assert achada == [{"note_id": nid, "sort_field": "犬", "deck_ids": [deck], "deck_names": ["Japonês"]}]
    assert checar("犬", exclude_note_id=nid) == [] and checar("猫") == [] and checar("") == []
    client.delete(f"{BASE}/notes/{nid}")
    assert checar("犬") == []


def test_campo_fixo_grava_e_devolve_o_valor_anterior(client, t):
    """O pino do editor muda só o ``sticky`` do campo e informa como desfazer."""
    tipo = _tipo(t)
    r = client.patch(f"{BASE}/notetypes/{tipo}/sticky", json={"field": "Frente", "sticky": True}).json()
    assert r["previous"] is False and [f["sticky"] for f in r["notetype"]["fields"]] == [True, False]
    r = client.patch(f"{BASE}/notetypes/{tipo}/sticky", json={"field": "Frente", "sticky": r["previous"]}).json()
    assert r["previous"] is True and [f["sticky"] for f in r["notetype"]["fields"]] == [False, False]
    assert client.patch(f"{BASE}/notetypes/{tipo}/sticky", json={"field": "X", "sticky": True}).status_code == 404
    assert client.patch(f"{BASE}/notetypes/999999/sticky", json={"field": "Frente", "sticky": True}).status_code == 404


OP = "22222222-2222-4222-8222-222222222222"


def _em_paralelo(funcao):
    """Roda a mesma chamada em duas threads ao mesmo tempo e devolve as duas respostas."""
    largada, saidas = threading.Barrier(2), []

    def rodar():
        """Espera a outra thread e chama."""
        largada.wait()
        saidas.append(funcao())

    fios = [threading.Thread(target=rodar) for _ in range(2)]
    for fio in fios:
        fio.start()
    for fio in fios:
        fio.join()
    return saidas


def test_apagar_repetido_devolve_o_mesmo_revision_id(client, t):
    """Se a resposta se perdeu, repetir o DELETE recupera o Desfazer."""
    nid = _criar(client, t, _deck(t))["note"]["id"]
    um = client.delete(f"{BASE}/notes/{nid}").json()
    dois = client.delete(f"{BASE}/notes/{nid}")
    assert um["duplicate"] is False and dois.status_code == 200
    assert dois.json() == {**um, "duplicate": True}
    assert _desfazer(client, dois.json()["revision_id"]).status_code == 200
    # Depois de desfeita, apagar é uma ação nova.
    tres = client.delete(f"{BASE}/notes/{nid}").json()
    assert tres["duplicate"] is False and tres["revision_id"] > um["revision_id"]
    assert client.delete(f"{BASE}/notes/999999").status_code == 404


def test_apagar_sem_ser_a_ultima_acao_continua_404(client, t):
    """Nota apagada sem exclusão registrada como última ação não ganha um Desfazer inventado."""
    from agents.db import run_dml

    nid = _criar(client, t, _deck(t))["note"]["id"]
    run_dml("UPDATE anki_notes SET deleted_at = NOW() WHERE id = %s", (nid,))
    assert client.delete(f"{BASE}/notes/{nid}").status_code == 404


def test_criar_repetido_com_client_op_id_nao_duplica(client, t):
    """Mesmo ``client_op_id`` devolve a mesma nota e o mesmo ``revision_id``."""
    deck = _deck(t)
    um = _criar(client, t, deck, client_op_id=OP, tags=["a b"])
    dois = _criar(client, t, deck, client_op_id=OP, tags=["a b"])
    assert (um["duplicate"], dois["duplicate"]) == (False, True)
    assert (dois["note"]["id"], dois["revision_id"]) == (um["note"]["id"], um["revision_id"])
    assert _um("SELECT COUNT(*) AS n FROM anki_notes")["n"] == 1
    # Sem identificador, ou com outro, continua criando.
    assert _criar(client, t, deck)["note"]["id"] != um["note"]["id"]


def test_client_op_id_reusado_com_outro_conteudo_da_409(client, t):
    """Reaproveitar o identificador não pode esconder um texto diferente."""
    deck, outro = _deck(t), _deck(t, "Outro")
    _criar(client, t, deck, client_op_id=OP)
    corpo = {"notetype_id": _tipo(t), "deck_id": deck, "fields": {"Frente": "犬", "Verso": "cachorro"}, "client_op_id": OP}
    for mudanca in ({"fields": {"Frente": "猫"}}, {"deck_id": outro}, {"tags": ["x"]}, {"kurisu_notes": "n"},
                    {"notetype_id": _tipo(t, "Básico (digitar resposta)")}):
        assert client.post(f"{BASE}/notes", json={**corpo, **mudanca}).status_code == 409, mudanca
    assert client.post(f"{BASE}/notes", json={**corpo, "client_op_id": "xx"}).status_code == 422
    assert t.create_note(_tipo(t), {"Frente": "a"}, deck, client_op_id="xx")["status"] == "error"


def test_criar_repetido_depois_de_desfeito_nao_recria(client, t):
    """A repetição atrasada de uma criação já desfeita não traz a nota de volta."""
    deck = _deck(t)
    um = _criar(client, t, deck, client_op_id=OP)
    _desfazer(client, um["revision_id"])
    dois = _criar(client, t, deck, client_op_id=OP)
    assert (dois["duplicate"], dois["note"], dois["revision_id"]) == (True, None, um["revision_id"])


def test_criar_e_apagar_concorrentes_agem_uma_vez(client, t):
    """Dois pedidos iguais ao mesmo tempo: um grava, o outro é repetição."""
    deck, tipo = _deck(t), _tipo(t)
    criadas = _em_paralelo(lambda: t.create_note(tipo, {"Frente": "a"}, deck, client_op_id=OP))
    assert sorted(c["duplicate"] for c in criadas) == [False, True]
    assert len({(c["note"]["id"], c["revision_id"]) for c in criadas}) == 1
    apagadas = _em_paralelo(lambda: t.delete_note(criadas[0]["note"]["id"]))
    assert sorted(a["duplicate"] for a in apagadas) == [False, True]
    assert len({a["revision_id"] for a in apagadas}) == 1


# ── ajustes da revisão ───────────────────────────────────────────────────────────────────────────────────────


def _patch(client, nid, **corpo):
    """PATCH de uma nota."""
    return client.patch(f"{BASE}/notes/{nid}", json=corpo)


def test_patch_com_versao_antiga_da_409_e_estudar_nao_muda_a_versao(client, t):
    """Aba desatualizada não sobrescreve; revisão de card não gera conflito falso."""
    criada = _criar(client, t, _deck(t))
    nid, velha = criada["note"]["id"], criada["note"]["version"]
    assert client.get(f"{BASE}/notes/{nid}").json()["note"]["version"] == velha
    t.record_review(criada["note"]["cards"][0]["id"], rating=3)
    nova = _patch(client, nid, fields={"Verso": "um"}, base_version=velha).json()["note"]["version"]
    assert nova != velha
    assert _patch(client, nid, fields={"Verso": "aba velha"}, base_version=velha).status_code == 409
    assert client.get(f"{BASE}/notes/{nid}").json()["note"]["fields"]["Verso"] == "um"
    assert _patch(client, nid, fields={"Verso": "dois"}, base_version=nova).status_code == 200


def test_versao_muda_quando_o_baralho_muda(client, t):
    """Mover a nota em outra aba também invalida a versão."""
    a, b = _deck(t, "A"), _deck(t, "B")
    criada = _criar(client, t, a)
    nid, velha = criada["note"]["id"], criada["note"]["version"]
    _patch(client, nid, deck_id=b)
    assert _patch(client, nid, deck_id=a, base_version=velha).status_code == 409


def test_patch_repetido_com_client_op_id_devolve_o_mesmo_revision_id(client, t):
    """Resposta perdida: repetir recupera o Desfazer, sem reaplicar."""
    criada = _criar(client, t, _deck(t))
    nid = criada["note"]["id"]
    corpo = {"fields": {"Verso": "um"}, "base_version": criada["note"]["version"], "client_op_id": OP}
    um, dois = _patch(client, nid, **corpo).json(), _patch(client, nid, **corpo).json()
    assert (um["duplicate"], dois["duplicate"]) == (False, True)
    assert dois["revision_id"] == um["revision_id"] is not None
    assert _patch(client, nid, **{**corpo, "fields": {"Verso": "outro"}}).status_code == 409
    outra = _criar(client, t, _deck(t, "B"), frente="x")["note"]["id"]
    assert _patch(client, outra, **corpo).status_code == 409
    _desfazer(client, um["revision_id"])
    tres = _patch(client, nid, **corpo).json()
    assert tres["duplicate"] is True and tres["note"]["fields"]["Verso"] == "cachorro"


def test_dois_patch_iguais_ao_mesmo_tempo_gravam_uma_vez(client, t):
    """Concorrência com o mesmo ``client_op_id``."""
    nid = _criar(client, t, _deck(t))["note"]["id"]
    saidas = _em_paralelo(lambda: t.update_note(nid, fields={"Verso": "z"}, client_op_id=OP))
    assert sorted(s["duplicate"] for s in saidas) == [False, True]
    assert len({s["revision_id"] for s in saidas}) == 1


@pytest.mark.parametrize("numero", ["501", "40000", "9" * 5000])
def test_lacuna_grande_demais_da_400(client, t, numero):
    """Número de lacuna acima do limite nunca vira 500."""
    deck, tipo = _deck(t), _tipo(t, "Omissão de palavras (Cloze)")
    texto = "{{c" + numero + "::a}}"
    corpo = {"notetype_id": tipo, "deck_id": deck, "fields": {"Texto": texto}}
    assert client.post(f"{BASE}/notes", json=corpo).status_code == 400
    ok = client.post(f"{BASE}/notes", json={**corpo, "fields": {"Texto": "{{c500::a}}"}}).json()
    assert _patch(client, ok["note"]["id"], fields={"Texto": texto}).status_code == 400


def test_surrogate_solto_da_422(client, t):
    """``\\ud800`` não é texto válido: 422 nos corpos, erro amigável nas tools."""
    deck = _deck(t)
    nid = _criar(client, t, deck)["note"]["id"]
    tipo = _tipo(t)
    for metodo, rota, corpo in (
        ("POST", "/notes", f'{{"notetype_id": {tipo}, "deck_id": {deck}, "fields": {{"Frente": "\\ud800"}}}}'),
        ("PATCH", f"/notes/{nid}", '{"tags": ["\\ud800"]}'),
        ("POST", "/notes/duplicates", f'{{"notetype_id": {tipo}, "fields": {{"\\ud800": "a"}}}}'),
        ("PATCH", f"/notetypes/{tipo}/sticky", '{"field": "\\ud800", "sticky": true}'),
    ):
        r = client.request(metodo, BASE + rota, content=corpo, headers={"content-type": "application/json"})
        assert r.status_code == 422, (rota, r.text)
    assert t.create_note(tipo, {"Frente": "\ud800"}, deck)["status"] == "error"


def test_patch_nao_deixa_card_com_frente_vazia(client, t):
    """Esvaziar a frente dá 400, inclusive num dos lados do cartão invertido."""
    deck = _deck(t)
    nid = _criar(client, t, deck)["note"]["id"]
    assert _patch(client, nid, fields={"Frente": " "}).status_code == 400
    r = client.post(f"{BASE}/notes", json={"notetype_id": _tipo(t, "Básico (e cartão invertido)"), "deck_id": deck,
                                          "fields": {"Frente": "a", "Verso": "b"}}).json()
    assert _patch(client, r["note"]["id"], fields={"Verso": ""}).status_code == 400
    assert _patch(client, nid, fields={"Verso": ""}).status_code == 200  # o verso do Básico pode ficar vazio


def test_campo_fixo_repetido_mantem_o_previous(client, t):
    """Com ``client_op_id`` a repetição devolve o ``previous`` original."""
    rota = f"{BASE}/notetypes/{_tipo(t)}/sticky"
    corpo = {"field": "Verso", "sticky": True, "client_op_id": OP}
    um, dois = client.patch(rota, json=corpo).json(), client.patch(rota, json=corpo).json()
    assert (um["previous"], dois["previous"], dois["duplicate"]) == (False, False, True)
    assert client.patch(rota, json={**corpo, "field": "Frente"}).status_code == 409
    client.patch(rota, json={"field": "Verso", "sticky": False})


@pytest.mark.parametrize("operacao", ["criar", "mover"])
def test_apagar_baralho_no_meio_da_gravacao_nao_deixa_card_orfao(client, t, monkeypatch, operacao):
    """O ``delete_deck`` espera a gravação terminar e leva o card junto (sem deadlock)."""
    origem, alvo = _deck(t, "Origem"), _deck(t, "Alvo")
    nid = _criar(client, t, origem)["note"]["id"]
    dentro, segue = threading.Event(), threading.Event()
    original = t._log_note_action

    def pausar(*args, **kwargs):
        """Para a gravação com tudo escrito e ainda sem commit."""
        dentro.set()
        segue.wait(10)
        return original(*args, **kwargs)

    monkeypatch.setattr(t, "_log_note_action", pausar)
    saidas = []
    if operacao == "criar":
        gravar = lambda: saidas.append(t.create_note(_tipo(t), {"Frente": "n"}, alvo))  # noqa: E731
    else:
        gravar = lambda: saidas.append(t.update_note(nid, deck_id=alvo))  # noqa: E731
    escrita = threading.Thread(target=gravar)
    apagar = threading.Thread(target=lambda: saidas.append(t.delete_deck(alvo)))
    escrita.start()
    assert dentro.wait(10)
    apagar.start()
    apagar.join(1)
    segue.set()
    escrita.join(10)
    apagar.join(10)
    assert [s["status"] for s in saidas] == ["ok", "ok"]
    assert _um("SELECT COUNT(*) AS n FROM anki_cards WHERE deck_id = %s AND deleted_at IS NULL", alvo)["n"] == 0


@pytest.mark.parametrize("midia", ['<img src="gato.png">', "<div><img class='x' src=gato.png /></div>", "[sound:neko.mp3]"])
def test_frente_so_com_midia_conta_como_preenchida(client, t, midia):
    """Cards importados do Anki podem ter a frente só com imagem ou áudio."""
    deck = _deck(t)
    criada = _criar(client, t, deck, frente=midia)
    assert len(criada["note"]["cards"]) == 1
    nid = criada["note"]["id"]
    assert _patch(client, nid, fields={"Verso": "outro"}).status_code == 200
    texto = _criar(client, t, deck, frente="a")["note"]["id"]
    assert _patch(client, texto, fields={"Frente": midia}).status_code == 200


@pytest.mark.parametrize("vazio", ["<br>", "<div>&nbsp;</div>", "<img>", "[sound:]"])
def test_frente_sem_texto_nem_midia_continua_recusada(client, t, vazio):
    """Marcação sem conteúdo não vira card."""
    deck = _deck(t)
    corpo = {"notetype_id": _tipo(t), "deck_id": deck, "fields": {"Frente": vazio}}
    assert client.post(f"{BASE}/notes", json=corpo).status_code == 400
    nid = _criar(client, t, deck)["note"]["id"]
    assert _patch(client, nid, fields={"Frente": vazio}).status_code == 400
