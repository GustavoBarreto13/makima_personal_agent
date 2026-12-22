"""Melhoria híbrida segura e tools MCP de escrita dos flashcards (spec 089, T035/T037/T039).

O áudio (``edge-tts``) é sempre simulado: nenhum teste sai para a rede. Rodam só com
``KURISU_CARDS_TEST_DATABASE_URL`` apontando para um PostgreSQL descartável.
"""

import os
import uuid

import pytest
from fastapi.testclient import TestClient

from agents.kurisu.cards import media

pytestmark = pytest.mark.skipif(not os.environ.get("KURISU_CARDS_TEST_DATABASE_URL"), reason="Banco descartável não configurado")
BASE = "/api/kurisu/cards"
# Menor MP3 aceito pela checagem de tipo: dois quadros MPEG-1 Layer III seguidos (417 bytes cada).
_FRAME = b"\xff\xfb\x90\x00" + b"\x00" * 413


@pytest.fixture(scope="module")
def _banco():
    """Banco temporário do módulo."""
    from tests.agents.db_testing import banco_temporario

    original = {k: os.environ.get(k) for k in ("DATABASE_URL", "DB_POOL_ENABLED")}
    os.environ["DATABASE_URL"] = os.environ["KURISU_CARDS_TEST_DATABASE_URL"]
    os.environ["DB_POOL_ENABLED"] = "false"
    try:
        with banco_temporario("kurisu_cards_melhoria_pytest", ["agents/kurisu/cards/schema_pg.sql"]):
            yield
    finally:
        for k, v in original.items():
            os.environ.pop(k, None) if v is None else os.environ.__setitem__(k, v)


@pytest.fixture
def env(_banco, monkeypatch):
    """Banco limpo, mídia em memória e voz falsa (``falhar`` simula o serviço fora do ar)."""
    from agents.db import run_dml
    from agents.kurisu.cards import schema

    assert schema.ensure_schema(force=True)
    run_dml("TRUNCATE anki_revlog, anki_note_media, anki_media, anki_note_revisions, anki_cards, anki_notes,"
            " anki_decks RESTART IDENTITY CASCADE")
    run_dml("DELETE FROM anki_notetypes WHERE anki_mid IS NULL")
    voz = {"textos": [], "falhar": False}

    def falsa(_self, text, lang, voice=None):
        if voz["falhar"]:
            raise OSError("sem rede")
        voz["textos"].append((text, lang))
        return _FRAME * 2 + text.encode("utf-8")

    monkeypatch.setattr(media.EdgeTtsProvider, "synthesize", falsa)
    media.set_storage(media.MemoryStorage())
    yield voz
    media.set_storage(None)


@pytest.fixture
def t(env):
    """Módulo ``tools``."""
    from agents.kurisu.cards import tools

    return tools


@pytest.fixture
def m(env):
    """Módulo ``improvements``."""
    from agents.kurisu.cards import improvements

    return improvements


@pytest.fixture
def mcp(env):
    """Módulo ``mcp_tools``."""
    from agents.kurisu.cards import mcp_tools

    return mcp_tools


@pytest.fixture
def client(env):
    """Cliente logado (login falso)."""
    from webapp.backend.deps import require_user
    from webapp.backend.main import app

    antes = dict(app.dependency_overrides)
    app.dependency_overrides[require_user] = lambda: {"email": "t@example.com", "name": "T"}
    yield TestClient(app, raise_server_exceptions=True)
    app.dependency_overrides.clear()
    app.dependency_overrides.update(antes)


def _tipo(t, nome="Básico"):
    """ID de um tipo de nota."""
    return next(n["id"] for n in t.list_notetypes()["notetypes"] if n["name"] == nome)


def _deck(t, nome="D"):
    """Cria um baralho e devolve o ID."""
    return t.create_deck(nome)["deck"]["id"]


def _vocab(t):
    """Tipo de nota com campo vazio de leitura e de áudio (como um deck importado)."""
    return t.create_notetype("Vocab", ["Palavra", "Leitura", "Audio"],
                             [{"name": "C1", "qfmt": "{{Palavra}}", "afmt": "{{Leitura}} {{Audio}}"}], lang="ja",
                             css=".card { color: red; }")["notetype"]["id"]


def _nota(t, deck, palavra="食べる", leitura="", **extra):
    """Cria uma nota do tipo Vocab."""
    nt = next((n["id"] for n in t.list_notetypes()["notetypes"] if n["name"] == "Vocab"), None) or _vocab(t)
    return t.create_note(nt, {"Palavra": palavra, "Leitura": leitura}, deck, **extra)["note"]


def _linha(note_id):
    """Bytes da nota no banco (tudo que o rollback precisa devolver igual)."""
    from agents.db import run_select

    nota = run_select("SELECT guid, fields::text AS fields, kurisu_notes, tags, sort_field, checksum, search_text"
                      " FROM anki_notes WHERE id = %s", (note_id,))[0]
    midia = run_select("SELECT media_id, field_name FROM anki_note_media WHERE note_id = %s ORDER BY 1, 2", (note_id,))
    return dict(nota), [tuple(r.values()) for r in midia]


def _revlog():
    """Histórico de revisões inteiro."""
    from agents.db import run_select

    return [dict(r) for r in run_select("SELECT * FROM anki_revlog ORDER BY id")]


# ── melhorar 1 card ───────────────────────────────────────────────────────────────────────────────────────────

def test_melhorar_card_preenche_vazios_audio_tags_sem_apagar_e_desfaz_byte_a_byte(t, m):
    """Direto no card: só acrescenta; o Desfazer devolve os mesmos bytes, o guid e o histórico."""
    nota = _nota(t, _deck(t), tags=["n5"], kurisu_notes="antiga")
    card = nota["cards"][0]["id"]
    assert t.record_review(card, rating=3)["status"] == "ok"
    antes, historico = _linha(nota["id"]), _revlog()

    r = m.melhorar_card(card, campos={"Leitura": "たべる"}, kurisu_notes="Mnemônico: tábua.", tags=["verbo"],
                        audios=[{"origem": "Palavra", "destino": "Audio"}], motivo="ajudar a lembrar")

    assert r["status"] == "ok" and r["duplicate"] is False and r["batch_id"] and r["avisos"] == []
    campos = r["note"]["fields"]
    assert campos["Palavra"] == "食べる" and campos["Leitura"] == "たべる" and campos["Audio"].startswith("[sound:tts_ja_")
    assert r["note"]["kurisu_notes"] == "antiga\n\nMnemônico: tábua." and r["note"]["tags"] == ["n5", "verbo"]
    assert len(_linha(nota["id"])[1]) == 1  # o áudio novo entrou no catálogo da nota
    assert {c["campo"] for c in r["itens"][0]["mudancas"]} == {"Leitura", "Audio", "Kurisu Notes", "Etiquetas"}

    d = m.desfazer_melhoria_deck(r["batch_id"])
    assert d["status"] == "ok" and d["duplicate"] is False
    assert _linha(nota["id"]) == antes and _revlog() == historico
    assert m.desfazer_melhoria_deck(r["batch_id"])["duplicate"] is True


def test_melhorar_card_nunca_substitui_conteudo(t, m):
    """Campo já preenchido é recusado e nada muda."""
    nota = _nota(t, _deck(t), leitura="original")
    antes = _linha(nota["id"])
    r = m.melhorar_card(nota["cards"][0]["id"], campos={"Leitura": "outra"}, kurisu_notes="x")
    assert r["status"] == "error" and "já tem conteúdo" in r["message"] and _linha(nota["id"]) == antes
    assert m.melhorar_card(nota["cards"][0]["id"])["status"] == "error"  # nada pedido
    assert m.melhorar_card(999999, kurisu_notes="x")["status"] == "error"


def test_voz_fora_do_ar_nao_impede_o_resto(t, m, env):
    """Sem áudio a melhoria segue, com um aviso amigável."""
    env["falhar"] = True
    nota = _nota(t, _deck(t))
    r = m.melhorar_card(nota["cards"][0]["id"], campos={"Leitura": "たべる"}, audios=[{"origem": "Palavra", "destino": "Audio"}])
    assert r["status"] == "ok" and r["note"]["fields"]["Audio"] == "" and r["note"]["fields"]["Leitura"] == "たべる"
    assert len(r["avisos"]) == 1


def test_client_op_id_nao_grava_em_dobro(t, m, env):
    """Repetir o pedido devolve o mesmo lote; o mesmo identificador em outro pedido é conflito."""
    card = _nota(t, _deck(t))["cards"][0]["id"]
    op = str(uuid.uuid4())
    kwargs = {"kurisu_notes": "uma vez", "audios": [{"origem": "Palavra", "destino": "Audio"}], "client_op_id": op}
    a, b = m.melhorar_card(card, **kwargs), m.melhorar_card(card, **kwargs)
    assert b["duplicate"] is True and b["batch_id"] == a["batch_id"] == op and len(env["textos"]) == 1
    assert b["note"]["kurisu_notes"] == "uma vez"
    assert m.melhorar_card(card, kurisu_notes="outra", client_op_id=op)["status"] == "conflict"


def test_desfazer_recusa_se_a_nota_mudou_depois_mas_tolera_leech(t, m):
    """Edição posterior bloqueia o Desfazer; a etiqueta automática ``leech`` não bloqueia e é mantida."""
    deck = _deck(t)
    nota = _nota(t, deck)
    r = m.melhorar_card(nota["cards"][0]["id"], kurisu_notes="dica", tags=["x"])
    t.update_note(nota["id"], tags=["x", "leech"])
    assert m.desfazer_melhoria_deck(r["batch_id"])["status"] == "ok"
    assert t.get_note(nota["id"])["note"]["tags"] == ["leech"]

    r = m.melhorar_card(nota["cards"][0]["id"], kurisu_notes="dica 2")
    t.update_note(nota["id"], fields={"Leitura": "minha"})
    assert m.desfazer_melhoria_deck(r["batch_id"])["status"] == "conflict"
    assert t.get_note(nota["id"])["note"]["kurisu_notes"] == "dica 2"


def test_desfazer_do_editor_nao_passa_por_cima_da_melhoria(t, m):
    """Ação antiga do editor não é desfeita enquanto há melhoria aplicada por cima; depois do lote, é."""
    deck, nt = _deck(t), _vocab(t)
    criada = t.create_note(nt, {"Palavra": "水"}, deck)
    r = m.melhorar_card(criada["note"]["cards"][0]["id"], kurisu_notes="d")
    assert t.undo_note_action(criada["revision_id"])["status"] == "conflict"
    m.desfazer_melhoria_deck(r["batch_id"])
    assert t.undo_note_action(criada["revision_id"])["status"] == "ok"


def test_card_novo_criado_pela_melhoria_sai_no_desfazer_salvo_se_estudado(t, m):
    """Preencher o verso no tipo invertido cria um card; estudado, o Desfazer é recusado."""
    deck = _deck(t)
    nt = _tipo(t, "Básico (e cartão invertido)")
    nota = t.create_note(nt, {"Frente": "犬"}, deck)["note"]
    r = m.melhorar_card(nota["cards"][0]["id"], campos={"Verso": "cachorro"})
    assert len(r["note"]["cards"]) == 2
    assert m.desfazer_melhoria_deck(r["batch_id"])["status"] == "ok"
    assert len(t.get_note(nota["id"])["note"]["cards"]) == 1

    # Outra nota: o card removido pelo Desfazer não volta, então o caso "já estudado" precisa de um card novo.
    outra = t.create_note(nt, {"Frente": "猫"}, deck)["note"]
    r = m.melhorar_card(outra["cards"][0]["id"], campos={"Verso": "gato"})
    novo = next(c["id"] for c in r["note"]["cards"] if c["template_ord"] == 1)
    t.record_review(novo, rating=3)
    assert m.desfazer_melhoria_deck(r["batch_id"])["status"] == "conflict"


# ── proposta em lote ──────────────────────────────────────────────────────────────────────────────────────────

def test_proposta_em_lote_mostra_diff_aplica_e_desfaz_tudo(t, m, env):
    """Propor não grava; aplicar e desfazer são tudo-ou-nada e idempotentes."""
    deck = _deck(t, "JP")
    notas = [_nota(t, deck, p) for p in ("犬", "猫", "鳥", "魚", "馬")]
    antes = [_linha(n["id"]) for n in notas]
    itens = [{"note_id": n["id"], "campos": {"Leitura": f"l{i}"}, "kurisu_notes": f"nota {i}",
              "audios": [{"origem": "Palavra", "destino": "Audio"}]} for i, n in enumerate(notas)]

    p = m.propor_melhoria_deck(deck, itens, motivo="cards difíceis")
    assert p["status"] == "ok" and p["proposal"]["status"] == "proposed" and p["proposal"]["total_itens"] == 5
    assert p["proposal"]["tipo"] == "deck" and p["proposal"]["motivo"] == "cards difíceis" and len(env["textos"]) == 5
    assert [_linha(n["id"]) for n in notas] == antes  # nada gravado
    lote = p["proposal"]["batch_id"]
    mudanca = p["proposal"]["itens"][0]["mudancas"]
    assert {"campo": "Leitura", "tipo": "campo", "antes": "", "depois": "l0"} in mudanca
    assert m.desfazer_melhoria_deck(lote)["status"] == "conflict"  # ainda não aplicada

    a = m.aplicar_melhoria_deck(lote)
    assert a["status"] == "ok" and a["duplicate"] is False and a["proposal"]["status"] == "applied"
    assert m.aplicar_melhoria_deck(lote)["duplicate"] is True
    assert t.get_note(notas[4]["id"])["note"]["fields"]["Leitura"] == "l4"

    d = m.desfazer_melhoria_deck(lote)
    assert d["status"] == "ok" and d["proposal"]["status"] == "reverted"
    assert [_linha(n["id"]) for n in notas] == antes
    assert m.aplicar_melhoria_deck(lote)["status"] == "conflict"  # reenvio antigo não reaplica
    assert m.reabrir_melhoria_deck(lote)["proposal"]["status"] == "proposed"
    assert m.aplicar_melhoria_deck(lote)["status"] == "ok"


def test_aplicar_e_desfazer_sao_tudo_ou_nada(t, m):
    """Uma nota alterada no meio bloqueia o lote inteiro."""
    deck = _deck(t)
    um, dois = _nota(t, deck, "一"), _nota(t, deck, "二")
    itens = [{"note_id": um["id"], "kurisu_notes": "a"}, {"note_id": dois["id"], "kurisu_notes": "b"}]
    lote = m.propor_melhoria_deck(deck, itens)["proposal"]["batch_id"]
    t.update_note(dois["id"], fields={"Leitura": "mudou"})
    assert m.aplicar_melhoria_deck(lote)["status"] == "conflict"
    assert t.get_note(um["id"])["note"]["kurisu_notes"] == ""

    lote = m.propor_melhoria_deck(deck, itens)["proposal"]["batch_id"]
    assert m.aplicar_melhoria_deck(lote)["status"] == "ok"
    t.update_note(dois["id"], kurisu_notes="minha")
    assert m.desfazer_melhoria_deck(lote)["status"] == "conflict"
    assert t.get_note(um["id"])["note"]["kurisu_notes"] == "a"


def test_proposta_invalida_rejeicao_e_listagem(t, m):
    """Nota de outro baralho, repetida ou sem mudança; rejeitar tem volta."""
    deck, outro = _deck(t, "A"), _deck(t, "B")
    dentro, fora = _nota(t, deck, "内"), _nota(t, outro, "外")
    assert m.propor_melhoria_deck(deck, [{"note_id": fora["id"], "kurisu_notes": "x"}])["status"] == "error"
    assert m.propor_melhoria_deck(deck, [{"note_id": dentro["id"], "kurisu_notes": "x"}] * 2)["status"] == "error"
    assert m.propor_melhoria_deck(deck, [{"note_id": dentro["id"]}])["status"] == "error"
    assert m.propor_melhoria_deck(deck, [])["status"] == "error"
    assert m.propor_melhoria_deck(deck, [{"note_id": dentro["id"], "apagar": True}])["status"] == "error"

    lote = m.propor_melhoria_deck(deck, [{"card_id": dentro["cards"][0]["id"], "kurisu_notes": "x"}])["proposal"]["batch_id"]
    assert [p["batch_id"] for p in m.listar_propostas("proposed")["proposals"]] == [lote]
    assert m.rejeitar_melhoria_deck(lote)["proposal"]["status"] == "rejected"
    assert m.rejeitar_melhoria_deck(lote)["duplicate"] is True
    assert m.aplicar_melhoria_deck(lote)["status"] == "conflict"
    assert m.reabrir_melhoria_deck(lote)["proposal"]["status"] == "proposed"
    assert m.ler_proposta(str(uuid.uuid4()))["status"] == "not_found"
    assert m.ler_proposta("isso não é uuid")["status"] == "error"


# ── template / CSS ────────────────────────────────────────────────────────────────────────────────────────────

def test_edicao_de_template_exige_aprovacao_e_desfaz_identico(t, m):
    """Proposta com diff; aplicar e desfazer devolvem o JSON e o CSS originais (inclusive chaves extras)."""
    from agents.db import run_dml, run_select

    nt = _vocab(t)
    run_dml("UPDATE anki_notetypes SET templates = jsonb_set(templates, '{0,bqfmt}', '\"b\"') WHERE id = %s", (nt,))
    ler = lambda: run_select("SELECT templates::text AS t, css FROM anki_notetypes WHERE id = %s", (nt,))[0]  # noqa: E731
    antes = dict(ler())

    p = m.propor_edicao_template(nt, templates=[{"ord": 0, "qfmt": "<b>{{Palavra}}</b>"}], css=".card { color: blue; }")
    assert p["status"] == "ok" and p["proposal"]["tipo"] == "template" and dict(ler()) == antes
    assert {c["campo"] for c in p["proposal"]["itens"][0]["mudancas"]} == {"C1 · frente", "CSS"}
    lote = p["proposal"]["batch_id"]
    assert m.aplicar_melhoria_deck(lote)["status"] == "ok"
    assert "<b>" in ler()["t"] and "bqfmt" in ler()["t"] and "blue" in ler()["css"]
    assert m.desfazer_melhoria_deck(lote)["status"] == "ok" and dict(ler()) == antes


@pytest.mark.parametrize("templates,css", [
    ([{"ord": 3, "qfmt": "{{Palavra}}"}], None),          # não cria nem remove template
    ([{"ord": 0, "qfmt": ""}], None),                      # frente vazia
    ([{"ord": 0, "qfmt": "{{Inexistente}}"}], None),       # campo que o tipo não tem
    ([{"ord": 0, "qfmt": "{{#Palavra}}x"}], None),         # seção sem fechar
    (None, None),                                          # nada a mudar
])
def test_edicao_de_template_invalida(t, m, templates, css):
    """Template quebrado nunca vira proposta."""
    r = m.propor_edicao_template(_vocab(t), templates=templates, css=css)
    assert r["status"] == "error" and m.listar_propostas()["proposals"] == []


# ── tools MCP de escrita ──────────────────────────────────────────────────────────────────────────────────────

def test_criar_baralho_card_e_lote_com_audio_e_desfazer(t, mcp, env):
    """Toda criação devolve como desfazer."""
    deck = mcp.criar_deck_cards("Japonês::Novo", lang="ja")
    assert deck["status"] == "ok" and deck["revision_id"]
    deck_id, nt = deck["deck"]["id"], _vocab(t)

    c = mcp.criar_card(nt, deck_id, {"Palavra": "山"}, gerar_audio=True)
    assert c["status"] == "ok" and c["note"]["fields"]["Audio"].startswith("[sound:tts_ja_") and env["textos"] == [("山", "ja")]
    lote = mcp.criar_cards_em_lote(nt, deck_id, [{"campos": {"Palavra": "川"}}, {"campos": {"Palavra": "空"}}], gerar_audio=True)
    assert lote["status"] == "ok" and len(lote["note_ids"]) == 2 and lote["lote_id"]

    assert mcp.desfazer_acao_cards(revision_id=deck["revision_id"])["status"] == "conflict"  # tem cards
    assert mcp.desfazer_acao_cards(lote_id=lote["lote_id"])["status"] == "ok"
    assert mcp.desfazer_acao_cards(lote_id=lote["lote_id"])["duplicate"] is True
    assert mcp.desfazer_acao_cards(revision_id=c["revision_id"])["status"] == "ok"
    assert t.list_notes()["total"] == 0
    assert mcp.desfazer_acao_cards(revision_id=deck["revision_id"])["status"] == "ok"
    assert t.list_decks()["decks"] == []


def test_lote_de_criacao_e_tudo_ou_nada(t, mcp):
    """Um item inválido no meio não deixa nenhuma nota."""
    deck, nt = _deck(t), _vocab(t)
    r = mcp.criar_cards_em_lote(nt, deck, [{"campos": {"Palavra": "a"}}, {"campos": {"Nada": "b"}}])
    assert r["status"] == "error" and "2" in r["message"] and t.list_notes()["total"] == 0


def test_editar_e_suspender_devolvem_como_desfazer(t, mcp):
    """Editar volta pelo ``revision_id``; suspender informa o estado anterior."""
    nota = _nota(t, _deck(t))
    card = nota["cards"][0]["id"]
    e = mcp.editar_card(card, campos={"Leitura": "x"})
    assert e["status"] == "ok" and mcp.desfazer_acao_cards(revision_id=e["revision_id"])["status"] == "ok"
    assert t.get_note(nota["id"])["note"]["fields"]["Leitura"] == ""

    s = mcp.suspender_card(card)
    assert s["mudou"] is True and s["desfazer"] == {"card_id": card, "suspenso": False}
    assert mcp.suspender_card(card)["desfazer"] is None
    assert mcp.suspender_card(**s["desfazer"])["card"]["queue"] == "new"


def test_aplicar_pelo_mcp_exige_aprovacao_explicita(t, mcp):
    """Sem ``aprovado=True`` o agente só recebe o diff."""
    deck = _deck(t)
    nota = _nota(t, deck)
    lote = mcp.propor_melhoria_deck(deck, [{"note_id": nota["id"], "kurisu_notes": "x"}])["proposal"]["batch_id"]
    r = mcp.aplicar_melhoria_deck(lote)
    assert r["status"] == "error" and r["proposal"]["itens"] and t.get_note(nota["id"])["note"]["kurisu_notes"] == ""
    assert mcp.aplicar_melhoria_deck(lote, aprovado=True)["status"] == "ok"


def test_registry_expoe_escrita_com_as_anotacoes_certas(mcp):
    """As tools entram no domínio ``kurisu`` e no agregado; só as de consulta são somente leitura."""
    from mcp_servers.makima import registry

    nomes = [f.__name__ for f in mcp.CARDS_WRITE_TOOLS]
    esperadas = {"criar_deck_cards", "criar_card", "criar_cards_em_lote", "editar_card", "suspender_card",
                 "melhorar_card", "propor_melhoria_deck", "aplicar_melhoria_deck", "desfazer_melhoria_deck",
                 "propor_edicao_template", "rejeitar_melhoria_deck", "reabrir_melhoria_deck", "desfazer_acao_cards"}
    assert set(nomes) == esperadas | {"criar_cards_da_nota"}
    # Entram no host só com a variável ligada (ver tests/test_mcp_cards_write_flag.py).
    assert set(mcp.CARDS_WRITE_TOOLS) <= set(registry.cards_tools(write=True))
    assert all(registry.tool_annotations(n).readOnlyHint is False for n in nomes)
    assert registry.tool_annotations("desfazer_acao_cards").destructiveHint is True
    for nome in ("listar_tipos_cards", "listar_melhorias_cards", "ler_melhoria_cards"):
        assert nome in [f.__name__ for f in mcp.CARDS_READ_TOOLS]
        assert registry.tool_annotations(nome).readOnlyHint is True


# ── REST da tela de propostas ─────────────────────────────────────────────────────────────────────────────────

def test_rotas_de_propostas(client, t, m):
    """Listar, ler, aplicar, desfazer, rejeitar e reabrir; erros viram 400/404/409/422."""
    deck = _deck(t)
    nota = _nota(t, deck)
    lote = m.propor_melhoria_deck(deck, [{"note_id": nota["id"], "kurisu_notes": "x"}])["proposal"]["batch_id"]
    url = f"{BASE}/proposals/{lote}"
    lista = client.get(f"{BASE}/proposals", params={"status": "proposed"}).json()["proposals"]
    assert lista[0]["batch_id"] == lote and "itens" not in lista[0]
    assert client.get(url).json()["proposal"]["itens"][0]["note_id"] == nota["id"]
    assert client.post(f"{url}/undo").status_code == 409
    assert client.post(f"{url}/reject").status_code == 200
    assert client.post(f"{url}/apply").status_code == 409
    assert client.post(f"{url}/reopen").status_code == 200
    assert client.post(f"{url}/apply").json()["proposal"]["status"] == "applied"
    assert client.post(f"{url}/undo").json()["proposal"]["status"] == "reverted"
    assert client.get(f"{BASE}/proposals/{uuid.uuid4()}").status_code == 404
    assert client.get(f"{BASE}/proposals/abc").status_code == 422
    assert client.get(f"{BASE}/proposals", params={"status": "outro"}).status_code == 422


# ── achados da revisão ────────────────────────────────────────────────────────────────────────────────────────

def test_aplicar_nunca_ressuscita_card_apagado(t, m):
    """Card apagado (ex.: baralho do verso excluído) continua apagado e o Desfazer segue funcionando."""
    from agents.db import run_select

    deck, verso = _deck(t, "F"), _deck(t, "V")
    nota = t.create_note(_tipo(t, "Básico (e cartão invertido)"), {"Frente": "犬", "Verso": "cachorro"}, deck)["note"]
    apagado = nota["cards"][1]["id"]
    t.move_card(apagado, verso)
    t.record_review(apagado, rating=3)
    t.delete_deck(verso)

    r = m.melhorar_card(nota["cards"][0]["id"], tags=["x"])
    assert r["status"] == "ok" and [c["id"] for c in r["note"]["cards"]] == [nota["cards"][0]["id"]]
    assert run_select("SELECT deleted_at FROM anki_cards WHERE id = %s", (apagado,))[0]["deleted_at"] is not None
    assert m.desfazer_melhoria_deck(r["batch_id"])["status"] == "ok"


def _estudado_e_desfeito(t, card_id):
    """Estudar e desfazer a resposta: o card fica intacto, mas com uma linha no histórico."""
    assert t.record_review(card_id, rating=3)["status"] == "ok"
    assert t.undo_last_review(card_id)["status"] == "ok"


def _historico(card_id):
    """Linhas do histórico de estudo do card."""
    from agents.db import run_select

    return [r["id"] for r in run_select("SELECT id FROM anki_revlog WHERE card_id = %s ORDER BY id", (card_id,))]


@pytest.mark.parametrize("reabrir", [False, True])
def test_card_removido_pelo_desfazer_da_melhoria_volta_com_o_mesmo_historico(t, m, reabrir):
    """Refazer (pedido novo ou reabrir e aplicar) revive o mesmo card, mais de uma vez."""
    nota = t.create_note(_tipo(t, "Básico (e cartão invertido)"), {"Frente": "犬"}, _deck(t))["note"]
    frente = nota["cards"][0]["id"]
    r = m.melhorar_card(frente, campos={"Verso": "cachorro"})
    verso = r["note"]["cards"][1]["id"]
    _estudado_e_desfeito(t, verso)
    historico = _historico(verso)

    for _ in range(2):
        assert m.desfazer_melhoria_deck(r["batch_id"])["status"] == "ok"
        assert [c["id"] for c in t.get_note(nota["id"])["note"]["cards"]] == [frente]
        if reabrir:
            assert m.reabrir_melhoria_deck(r["batch_id"])["proposal"]["desfeita_em"] is None
            de_novo = m.aplicar_melhoria_deck(r["batch_id"])
            avisos = de_novo["proposal"]["avisos"]
        else:
            r = de_novo = m.melhorar_card(frente, campos={"Verso": "cachorro"})
            avisos = r["avisos"]
        assert de_novo["status"] == "ok" and avisos == []
        assert [c["id"] for c in t.get_note(nota["id"])["note"]["cards"]] == [frente, verso]
        assert _historico(verso) == historico


def test_card_removido_pelo_desfazer_da_edicao_volta_com_o_mesmo_historico(t):
    """Lacuna desfeita e escrita de novo devolve o mesmo card; o Desfazer dessa volta também vale."""
    deck = _deck(t)
    nota = t.create_note(_tipo(t, "Omissão de palavras (Cloze)"), {"Texto": "{{c1::a}} b"}, deck)["note"]
    dois = {"Texto": "{{c1::a}} {{c2::b}}"}
    r = t.update_note(nota["id"], fields=dois)
    card = r["note"]["cards"][1]["id"]
    _estudado_e_desfeito(t, card)
    historico = _historico(card)

    for _ in range(2):
        assert len(t.undo_note_action(r["revision_id"])["note"]["cards"]) == 1
        r = t.update_note(nota["id"], fields=dois)
        assert r["avisos"] == [] and r["note"]["cards"][1]["id"] == card and _historico(card) == historico


def test_card_removido_pelo_desfazer_volta_no_baralho_atual_da_nota(t):
    """A nota mudou de baralho e o antigo foi apagado: o card volta junto dos irmãos."""
    velho, novo = _deck(t, "Velho"), _deck(t, "Novo")
    nota = t.create_note(_tipo(t, "Básico (e cartão invertido)"), {"Frente": "犬"}, velho)["note"]
    r = t.update_note(nota["id"], fields={"Verso": "cachorro"})
    assert t.undo_note_action(r["revision_id"])["status"] == "ok"
    t.update_note(nota["id"], deck_id=novo)
    t.delete_deck(velho)
    r = t.update_note(nota["id"], fields={"Verso": "cachorro"})
    assert [c["deck_id"] for c in r["note"]["cards"]] == [novo, novo]


@pytest.mark.parametrize("apagar", ["baralho", "nota"])
def test_card_revivido_e_depois_apagado_pela_pessoa_nao_volta(t, apagar):
    """A origem vale para a última remoção: apagar de verdade encerra o direito de voltar."""
    deck, outro = _deck(t, "F"), _deck(t, "V")
    nota = t.create_note(_tipo(t, "Omissão de palavras (Cloze)"), {"Texto": "{{c1::a}} b"}, deck)["note"]
    um, dois = {"Texto": "{{c1::a}} b"}, {"Texto": "{{c1::a}} {{c2::b}}"}
    r = t.update_note(nota["id"], fields=dois)
    assert t.undo_note_action(r["revision_id"])["status"] == "ok"
    card = t.update_note(nota["id"], fields=dois)["note"]["cards"][1]["id"]
    if apagar == "nota":  # apagar e desfazer a nota não muda quem apagou o quê
        assert t.undo_note_action(t.delete_note(nota["id"])["revision_id"])["status"] == "ok"
    t.move_card(card, outro)
    t.delete_deck(outro)
    assert t.update_note(nota["id"], fields=um)["status"] == "ok"

    r = t.update_note(nota["id"], fields=dois)
    assert len(r["note"]["cards"]) == 1 and r["avisos"]


@pytest.mark.parametrize("conteudo", ['<video src="a.mp4"></video>', '<audio src="a.mp3"></audio>', "<svg><path/></svg>",
                                      '<iframe src="x"></iframe>', '<object data="x"></object>', "<hr>"])
def test_campo_com_midia_ou_elemento_nao_e_vazio(t, m, conteudo):
    """Nada disso pode ser substituído sem aprovação."""
    nota = _nota(t, _deck(t), leitura=conteudo)
    r = m.melhorar_card(nota["cards"][0]["id"], campos={"Leitura": "outra"})
    assert r["status"] == "error" and t.get_note(nota["id"])["note"]["fields"]["Leitura"] == conteudo


@pytest.mark.parametrize("vazio", ["", "  ", "<br>", "<div><br></div>", "&nbsp;", '<span style="x"> </span>'])
def test_sobras_do_editor_contam_como_vazio(t, m, vazio):
    """Quebra de linha e formatação sem texto continuam preenchíveis."""
    nota = _nota(t, _deck(t), leitura=vazio)
    assert m.melhorar_card(nota["cards"][0]["id"], campos={"Leitura": "ok"})["status"] == "ok"


def test_entrada_malformada_vira_erro_amigavel(t, m, mcp):
    """Tipos errados nunca estouram exceção."""
    deck = _deck(t)
    nota = _nota(t, deck)
    card, nt = nota["cards"][0]["id"], nota["notetype_id"]
    item = lambda **kw: m.propor_melhoria_deck(deck, [{"note_id": nota["id"], **kw}])  # noqa: E731
    respostas = [
        m.melhorar_card("abc", kurisu_notes="x"), m.melhorar_card([1], kurisu_notes="x"),
        m.melhorar_card(card, campos=["Leitura"]), m.melhorar_card(card, campos={1: "x"}),
        m.melhorar_card(card, tags="x"), m.melhorar_card(card, kurisu_notes=5),
        m.melhorar_card(card, audios=[{"origem": ["Palavra"], "destino": "Audio"}]),
        m.melhorar_card(card, audios=[{"origem": "Palavra", "destino": "Audio", "lang": 5}]),
        m.melhorar_card(card, audios=[{"origem": "Palavra", "destino": "Audio", "voz": 5}]),
        item(card_id="1"), m.propor_melhoria_deck("x", [{"note_id": nota["id"], "kurisu_notes": "a"}]),
        m.propor_melhoria_deck(deck, [{"note_id": "x", "kurisu_notes": "a"}]),
        m.propor_melhoria_deck(deck, [{"note_id": 2**80, "kurisu_notes": "a"}]),
        m.propor_edicao_template(nt, templates=[{"ord": [0], "qfmt": "a"}]), m.propor_edicao_template("x", css="a"),
        m.listar_propostas(limite="x"),
        mcp.criar_card(nt, deck, {"Palavra": "a"}, gerar_audio=True, lang=5),
        mcp.criar_card("x", deck, {"Palavra": "a"}),
        mcp.criar_card(nt, deck, {"Palavra": "a"}, gerar_audio=True, campo_audio_origem=["Palavra"]),
        mcp.editar_card("x"), mcp.suspender_card([1]), mcp.desfazer_acao_cards(revision_id="x"),
        mcp.criar_deck_cards("Z", lang=5),
    ]
    assert [r["status"] for r in respostas] == ["error"] * len(respostas)


@pytest.mark.parametrize("mudanca", [
    {"templates": [{"ord": 0, "qfmt": "{{Palavra}}<script>fetch('x')</script>"}]},
    {"templates": [{"ord": 0, "afmt": '<img src=x onerror="a()">'}]},
    {"templates": [{"ord": 0, "qfmt": '<a href="javascript:a()">{{Palavra}}</a>'}]},
    {"templates": [{"ord": 0, "qfmt": "{{Palavra}}<iframe src=x></iframe>"}]},
    {"templates": [{"ord": 0, "qfmt": "<div><br></div>"}]},
    {"templates": [{"ord": 0, "qfmt": "<!-- {{Palavra}} -->"}]},
    {"templates": [{"ord": 0, "qfmt": "{{FrontSide}}"}]},
    {"css": "</style><script>a()</script>"},
])
def test_template_nao_ganha_script_nem_frente_em_branco(t, m, mudanca):
    """Conteúdo executável novo e frente sem nada visível são recusados."""
    assert m.propor_edicao_template(_vocab(t), **mudanca)["status"] == "error"


def test_script_que_o_deck_ja_tinha_pode_ficar(t, m):
    """Deck importado com JavaScript (ex.: pitch accent) continua editável ao redor dele."""
    from agents.db import run_dml

    nt = _vocab(t)
    script = "<script>pitch()</script>"
    run_dml("UPDATE anki_notetypes SET templates = jsonb_set(templates, '{0,qfmt}', to_jsonb(%s::text)) WHERE id = %s",
            ("{{Palavra}}" + script, nt))
    r = m.propor_edicao_template(nt, templates=[{"ord": 0, "qfmt": "<b>{{Palavra}}</b>" + script}])
    assert r["status"] == "ok"


def test_audio_tem_orcamento_de_tempo(t, m, mcp, env, monkeypatch):
    """Passado o tempo, o resto segue sem áudio e com aviso, mesmo em nota que ficou sem outra mudança."""
    deck = _deck(t)
    um, dois = _nota(t, deck, "一"), _nota(t, deck, "二")
    monkeypatch.setattr(m, "TTS_BUDGET_SECONDS", 0)
    audio = [{"origem": "Palavra", "destino": "Audio"}]
    r = m.propor_melhoria_deck(deck, [{"note_id": um["id"], "audios": audio},
                                      {"note_id": dois["id"], "kurisu_notes": "x", "audios": audio}])
    assert r["status"] == "ok" and env["textos"] == [] and len(r["proposal"]["avisos"]) == 2
    c = mcp.criar_card(um["notetype_id"], deck, {"Palavra": "山"}, gerar_audio=True)
    assert c["status"] == "ok" and env["textos"] == [] and "tempo" in c["avisos"][0]


def test_aplicar_e_anunciado_como_destrutivo_e_aprovacao_e_declarada(mcp):
    """A anotação faz o cliente pedir confirmação; a descrição não promete uma checagem que não existe."""
    from mcp_servers.makima import registry

    assert registry.tool_annotations("aplicar_melhoria_deck").destructiveHint is True
    assert "não consegue conferir" in mcp.aplicar_melhoria_deck.__doc__


def test_editar_nota_nunca_revive_card_apagado(t, mcp):
    """Editor e ``editar_card``: card apagado continua apagado, nasce só o que a edição passou a pedir."""
    from agents.db import run_select

    deck, verso = _deck(t, "F"), _deck(t, "V")
    nota = t.create_note(_tipo(t, "Básico (e cartão invertido)"), {"Frente": "犬", "Verso": "cachorro"}, deck)["note"]
    fica, apagado = (c["id"] for c in nota["cards"])
    t.move_card(apagado, verso)
    t.delete_deck(verso)

    r = t.update_note(nota["id"], fields={"Verso": "cão"})
    assert r["status"] == "ok" and [c["id"] for c in r["note"]["cards"]] == [fica] and r["avisos"] == []
    e = mcp.editar_card(fica, campos={"Verso": "cãozinho"})
    assert [c["id"] for c in e["note"]["cards"]] == [fica]
    assert run_select("SELECT deleted_at FROM anki_cards WHERE id = %s", (apagado,))[0]["deleted_at"] is not None
    assert t.undo_note_action(e["revision_id"])["status"] == "ok"
    assert t.undo_note_action(r["revision_id"])["note"]["fields"]["Verso"] == "cachorro"
