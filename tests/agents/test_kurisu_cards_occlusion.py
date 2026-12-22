"""Oclusão de imagem (spec 089, T032): formato das máscaras, um card por máscara/grupo e Desfazer.

Os testes do motor são puros; os de rota rodam só com ``KURISU_CARDS_TEST_DATABASE_URL`` (banco descartável).
"""

import os

import pytest
from fastapi.testclient import TestClient

from agents.kurisu.cards import occlusion

BASE = "/api/kurisu/cards"
precisa_banco = pytest.mark.skipif(not os.environ.get("KURISU_CARDS_TEST_DATABASE_URL"), reason="Banco descartável não configurado")

# Texto exatamente como o Anki grava (Hide All, com grupo c1, elipse com ângulo e um rótulo de texto).
ANKI = ("{{c1::image-occlusion:rect:left=.1:top=.2:width=.3:height=.1:oi=1}}<br>"
        "{{c1::image-occlusion:ellipse:left=.5:top=.5:rx=.1:ry=.05:angle=15:oi=1}}<br>"
        "{{c2::image-occlusion:polygon:points=.1,.1 .2,.1 .2,.3:oi=1}}<br>"
        "{{c0::image-occlusion:text:left=.4:top=.4:text=a\\:b:scale=1:fs=.05:oi=1}}<br>")


def _rect(left=0.1, **extra):
    """Máscara retangular simples."""
    return {"shape": "rect", "left": left, "top": 0.2, "width": 0.3, "height": 0.1, **extra}


def test_le_o_formato_do_anki_e_volta_sem_perder_nada():
    lido = occlusion.parse(ANKI)
    assert lido["mode"] == "hide_all"
    assert [(m["ord"], m["shape"]) for m in lido["masks"]] == [(1, "rect"), (1, "ellipse"), (2, "polygon"), (0, "text")]
    assert lido["masks"][1]["extra"] == {"angle": "15"} and lido["masks"][3]["text"] == "a:b"
    assert lido["masks"][2]["points"] == [[0.1, 0.1], [0.2, 0.1], [0.2, 0.3]]
    assert occlusion.parse(occlusion.build(lido["masks"], lido["mode"])) == lido


def test_modo_hide_one_nao_grava_oi_e_mascara_nova_ganha_numero_livre():
    texto = occlusion.build([_rect(ord=3), _rect(0.5), _rect(0.6)], "hide_one", used=[1, 2, 3, 5])
    assert "oi=1" not in texto
    assert [m["ord"] for m in occlusion.parse(texto)["masks"]] == [3, 6, 7]


@pytest.mark.parametrize("mascara", [
    {"shape": "estrela"}, _rect(width=0), _rect(left=float("nan")), _rect(ord=501), _rect(ord=0),
    _rect(extra={"fill:x": "1"}), {"shape": "polygon", "points": [[0, 0], [1, 1]]},
])
def test_mascara_invalida_e_recusada(mascara):
    with pytest.raises(ValueError):
        occlusion.build([mascara], "hide_all")


def test_precisa_de_ao_menos_uma_mascara_com_card():
    with pytest.raises(ValueError):
        occlusion.build([], "hide_all")
    with pytest.raises(ValueError):
        occlusion.build([_rect()], "esconde")


# ── rotas ────────────────────────────────────────────────────────────────────────────────────────────────────


@pytest.fixture(scope="module")
def _banco():
    """Banco temporário do módulo."""
    from tests.agents.db_testing import banco_temporario

    original = {k: os.environ.get(k) for k in ("DATABASE_URL", "DB_POOL_ENABLED")}
    os.environ["DATABASE_URL"] = os.environ["KURISU_CARDS_TEST_DATABASE_URL"]
    os.environ["DB_POOL_ENABLED"] = "false"
    try:
        with banco_temporario("kurisu_cards_occlusion_pytest", ["agents/kurisu/cards/schema_pg.sql"]):
            yield
    finally:
        for k, v in original.items():
            os.environ.pop(k, None) if v is None else os.environ.__setitem__(k, v)


@pytest.fixture
def t(_banco):
    """Módulo ``tools`` zerado, com duas imagens no catálogo."""
    from agents.db import run_dml
    from agents.kurisu.cards import schema, tools

    assert schema.ensure_schema(force=True)
    run_dml("TRUNCATE anki_revlog, anki_note_media, anki_note_revisions, anki_cards, anki_notes, anki_decks,"
            " anki_media RESTART IDENTITY CASCADE")
    for nome, kind in (("mapa.png", "image"), ("outra.png", "image"), ("som.mp3", "audio")):
        run_dml("INSERT INTO anki_media (filename, sha256, mime_type, size_bytes, gcs_key, kind)"
                " VALUES (%s, 'x', 'x', 1, 'x', %s)", (nome, kind))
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


def _criar(client, t, masks, mode="hide_all", **extra):
    """Cria uma nota de oclusão pelo HTTP."""
    deck = t.create_deck("D")["deck"]["id"]
    r = client.post(f"{BASE}/notes", json={"deck_id": deck, "occlusion": {"mode": mode, "image": "mapa.png",
                                                                          "masks": masks}, **extra})
    assert r.status_code == 200, r.text
    return r.json()


def _editar(client, nid, masks, mode="hide_all", status=200, **extra):
    """Troca as máscaras pelo HTTP."""
    r = client.patch(f"{BASE}/notes/{nid}", json={"occlusion": {"mode": mode, "masks": masks, **extra}})
    assert r.status_code == status, r.text
    return r.json()


def _ords(nota):
    """Posições dos cards vivos."""
    return [c["template_ord"] for c in nota["cards"]]


@precisa_banco
def test_criar_um_card_por_mascara_ou_grupo(client, t):
    criada = _criar(client, t, [_rect(ord=1), _rect(0.5, ord=1), _rect(0.6)], fields={"Header": "Mapa"})
    nota = criada["note"]
    assert _ords(nota) == [0, 1] and criada["revision_id"]
    assert nota["fields"]["Image"] == '<img src="mapa.png">' and nota["sort_field"] == "Mapa"
    assert nota["occlusion"]["image"] == "mapa.png" and nota["occlusion"]["mode"] == "hide_all"
    assert [m["ord"] for m in nota["occlusion"]["masks"]] == [1, 1, 2]
    assert "image-occlusion" not in nota["search_text"]
    tipos = [n for n in t.list_notetypes()["notetypes"] if n["kind"] == "image_occlusion"]
    _criar_de_novo = client.post(f"{BASE}/notes", json={
        "deck_id": nota["cards"][0]["deck_id"], "occlusion": {"mode": "hide_one", "image": "mapa.png", "masks": [_rect()]}})
    assert _criar_de_novo.json()["note"]["notetype_id"] == nota["notetype_id"] == tipos[0]["id"]
    fila = client.get(f"{BASE}/queue").json()["items"]
    assert fila[0]["occlusion"]["masks"] and fila[0]["notetype"]["kind"] == "image_occlusion"
    card = client.get(f"{BASE}/cards/{nota['cards'][0]['id']}").json()["card"]
    assert card["occlusion"]["image"] == "mapa.png"


@precisa_banco
def test_remover_mascara_apaga_o_card_sem_perder_revlog_e_desfazer_devolve(client, t):
    from agents.db import run_select

    nota = _criar(client, t, [_rect(), _rect(0.5)])["note"]
    segundo = nota["cards"][1]["id"]
    assert t.record_review(segundo, rating=3)["status"] == "ok"
    editada = _editar(client, nota["id"], [_rect(ord=1)])
    assert _ords(editada["note"]) == [0]
    assert run_select("SELECT COUNT(*) AS n FROM anki_revlog WHERE card_id = %s", (segundo,))[0]["n"] == 1
    # Máscara nova nunca herda o número (nem o card) da apagada.
    nova = _editar(client, nota["id"], [_rect(ord=1), _rect(0.7)])
    assert _ords(nova["note"]) == [0, 2]
    # Pedir o número apagado é recusado, sem gravar.
    _editar(client, nota["id"], [_rect(ord=1), _rect(0.7, ord=2)], status=409)
    for rev in (nova["revision_id"], editada["revision_id"]):
        assert client.post(f"{BASE}/notes/undo", json={"revision_id": rev}).status_code == 200
    volta = client.get(f"{BASE}/notes/{nota['id']}").json()["note"]
    assert _ords(volta) == [0, 1] and volta["cards"][1]["id"] == segundo and volta["cards"][1]["reps"] == 1


@precisa_banco
def test_trocar_modo_e_imagem_mantem_os_cards(client, t):
    nota = _criar(client, t, [_rect()])["note"]
    editada = _editar(client, nota["id"], [_rect(ord=1)], mode="hide_one", image="outra.png")["note"]
    assert editada["occlusion"]["mode"] == "hide_one" and editada["occlusion"]["image"] == "outra.png"
    assert [c["id"] for c in editada["cards"]] == [c["id"] for c in nota["cards"]]
    # Sem ``image`` a imagem atual fica.
    assert _editar(client, nota["id"], [_rect(ord=1)])["note"]["occlusion"]["image"] == "outra.png"


@precisa_banco
def test_nota_importada_do_anki_abre_e_edita_pelas_mesmas_rotas(client, t):
    tipo = t.create_notetype(
        "Image Occlusion", ["Oclusão", "Imagem", "Cabeçalho"], [{"name": "IO", "qfmt": "{{cloze:Oclusão}}{{Imagem}}",
                                                                 "afmt": "{{FrontSide}}"}],
        kind="image_occlusion")["notetype"]["id"]
    deck = t.create_deck("D")["deck"]["id"]
    nota = t.create_note(tipo, {"Oclusão": ANKI, "Imagem": "<img src='mapa.png'>"}, deck)["note"]
    lida = client.get(f"{BASE}/notes/{nota['id']}").json()["note"]
    assert _ords(lida) == [0, 1] and lida["occlusion"]["image"] == "mapa.png"
    igual = _editar(client, nota["id"], lida["occlusion"]["masks"])["note"]
    assert igual["occlusion"] == lida["occlusion"] and _ords(igual) == [0, 1]


@precisa_banco
def test_pedidos_invalidos_viram_erro_amigavel(client, t):
    deck = t.create_deck("D")["deck"]["id"]
    bom = {"mode": "hide_all", "image": "mapa.png", "masks": [_rect()]}
    basico = next(n["id"] for n in t.list_notetypes()["notetypes"] if n["name"] == "Básico")

    def status(**corpo):
        return client.post(f"{BASE}/notes", json={"deck_id": deck, **corpo}).status_code

    assert status(occlusion={**bom, "image": "nao-existe.png"}) == 400
    assert status(occlusion={**bom, "image": "som.mp3"}) == 400
    assert status(occlusion={k: v for k, v in bom.items() if k != "image"}) == 400
    assert status(occlusion={**bom, "masks": []}) == 400
    assert status(occlusion={**bom, "masks": [{"shape": "rect"}]}) == 400
    assert status(occlusion={**bom, "outro": 1}) == 422
    assert status(occlusion=bom, notetype_id=basico) == 400
    assert status(occlusion=bom, fields={"Occlusion": "x"}) == 400
    assert status(fields={"Frente": "x"}) == 400  # sem oclusão o tipo continua obrigatório


# ── achados da revisão ───────────────────────────────────────────────────────────────────────────────────────


def _tipo_de_um_campo(t):
    """Tipo de oclusão sem lugar para a imagem (existe em coleções importadas)."""
    return t.create_notetype("IO curto", ["Occlusion"], [{"name": "IO", "qfmt": "{{cloze:Occlusion}}",
                                                          "afmt": "{{FrontSide}}"}],
                             kind="image_occlusion")["notetype"]["id"]


@precisa_banco
def test_tipo_de_um_campo_so_nao_da_500(client, t):
    tipo, deck = _tipo_de_um_campo(t), t.create_deck("D")["deck"]["id"]
    pedido = {"mode": "hide_all", "image": "mapa.png", "masks": [_rect()]}
    r = client.post(f"{BASE}/notes", json={"deck_id": deck, "notetype_id": tipo, "occlusion": pedido})
    assert r.status_code == 400, r.text
    # Pelo campo cru (como numa importação) a nota abre e estuda sem imagem.
    r = client.post(f"{BASE}/notes", json={"deck_id": deck, "notetype_id": tipo, "fields": {"Occlusion": ANKI}})
    assert r.status_code == 200, r.text
    nota = r.json()
    assert nota["note"]["occlusion"]["image"] is None
    assert client.get(f"{BASE}/queue").status_code == 200
    assert client.get(f"{BASE}/cards/{nota['note']['cards'][0]['id']}").status_code == 200


@precisa_banco
def test_remover_o_campo_de_imagem_de_tipo_com_notas_e_recusado(client, t):
    nota = _criar(client, t, [_rect()])["note"]
    nomes = [f["name"] for f in t.get_notetype(nota["notetype_id"])["notetype"]["fields"]]
    for novos in ([n for n in nomes if n != "Image"], ["Occlusion"],
                  [n for n in nomes if n != "Image"] + ["Nova"]):
        r = client.patch(f"{BASE}/notetypes/{nota['notetype_id']}", json={"fields": novos})
        assert r.status_code == 400, r.text
    assert client.get(f"{BASE}/queue").json()["items"][0]["occlusion"]["image"] == "mapa.png"


@precisa_banco
def test_extra_em_camel_case_e_aceito_pela_rota(client, t):
    nota = _criar(client, t, [_rect(extra={"occludeInactive": "1"})])["note"]
    assert nota["occlusion"]["masks"][0]["extra"] == {"occludeInactive": "1"}


@precisa_banco
def test_imagem_com_porcento_no_nome_nao_quebra(client, t):
    from agents.db import run_dml

    run_dml("INSERT INTO anki_media (filename, sha256, mime_type, size_bytes, gcs_key, kind)"
            " VALUES (%s, 'x', 'x', 1, 'x', 'image')", ("foto%20x.png",))
    nota = _criar(client, t, [_rect()])["note"]
    editada = _editar(client, nota["id"], [_rect(ord=1)], image="foto%20x.png")["note"]
    assert editada["occlusion"]["image"] == "foto%20x.png"
    assert editada["fields"]["Image"] == '<img src="foto%2520x.png">'
    from agents.db import run_select

    ligadas = run_select("SELECT m.filename FROM anki_note_media l JOIN anki_media m ON m.id = l.media_id"
                         " WHERE l.note_id = %s", (nota["id"],))
    assert [r["filename"] for r in ligadas] == ["foto%20x.png"]


@pytest.mark.parametrize("rotulo", ["a\\b", "x < y > z", "{c}}", "fim\\", "p:\\:q", "A & B"])
def test_rotulo_com_caracteres_especiais_salva_de_novo(rotulo):
    texto = occlusion.build([_rect(ord=1), {"shape": "text", "left": 0, "top": 0, "text": rotulo,
                                            "extra": {"scale": "1"}}], "hide_all")
    lido = occlusion.parse(texto)
    assert lido["masks"][1]["text"] == rotulo and lido["masks"][1]["extra"] == {"scale": "1"}
    assert occlusion.build(lido["masks"], "hide_all") == texto and "<y" not in texto


def test_rotulo_cru_importado_do_anki_salva_de_novo():
    cru = ANKI.replace("text=a\\:b", "text=a \\ < {b")
    lido = occlusion.parse(cru)
    assert lido["masks"][3]["text"] == "a \\ < {b"
    assert occlusion.parse(occlusion.build(lido["masks"], "hide_all")) == lido


@precisa_banco
def test_mascara_ilegivel_e_preservada_ao_salvar(client, t):
    quebrada = "{{c2::image-occlusion:rect:left=abc:top=.2:width=.3:height=.1:oi=1}}<br>"
    fora = "{{c3::image-occlusion:rect:left=nan:top=.2:width=.3:height=.1:oi=1}}<br>"
    nota = _criar(client, t, [_rect()])["note"]
    campos = nota["fields"]["Occlusion"] + quebrada + fora
    assert t.update_note(nota["id"], fields={"Occlusion": campos})["status"] == "ok"
    lida = client.get(f"{BASE}/notes/{nota['id']}").json()["note"]
    assert _ords(lida) == [0, 1, 2] and [m["ord"] for m in lida["occlusion"]["masks"]] == [1]
    salva = _editar(client, nota["id"], lida["occlusion"]["masks"], mode="hide_one")["note"]
    assert _ords(salva) == [0, 1, 2]
    assert quebrada.replace(":oi=1", "") in salva["fields"]["Occlusion"] and "left=nan" in salva["fields"]["Occlusion"]
    # Máscara nova não reaproveita o número das ilegíveis.
    assert _ords(_editar(client, nota["id"], [_rect(ord=1), _rect(0.5)])["note"]) == [0, 1, 2, 3]
