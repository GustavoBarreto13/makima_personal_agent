"""Captura universal da home: parser puro + endpoints parse/commit/undo (tools mockadas, sem banco).

Execute com:
    pytest tests/test_universal_capture.py -v
"""

from datetime import date
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

from webapp.backend.deps import require_user
from webapp.backend.main import app
from webapp.backend.universal_capture import match_account, parse_line, split_requests

# O login falso vem do fixture autouse do conftest.py raiz: nada é gravado no app ao importar.
client = TestClient(app, raise_server_exceptions=True)

HOJE = date(2026, 11, 15)  # domingo


def test_gasto_com_categoria_e_data():
    r = parse_line("gastei 32 no ifood ontem", HOJE)
    assert r["kind"] == "expense" and r["agent"] == "nami" and r["confidence"] == "high"
    assert r["fields"] == {"name": "Ifood", "valor": 32.0, "tipo": "Despesa", "categoria": "Comer Fora", "data": "2026-11-14"}


def test_valor_brasileiro():
    assert parse_line("paguei R$ 1.234,50 de aluguel", HOJE)["fields"]["valor"] == 1234.5
    assert parse_line("comprei 32,5 reais de pizza", HOJE)["fields"]["valor"] == 32.5


def test_receita():
    r = parse_line("recebi 500 de freela hoje", HOJE)
    assert r["kind"] == "income" and r["fields"]["tipo"] == "Receita" and r["fields"]["data"] == "2026-11-15"


def test_gasto_sem_descricao_vira_gasto_e_inbox():
    r = parse_line("gastei 20", HOJE)
    assert r["fields"]["name"] == "Gasto" and r["fields"]["categoria"] == "Inbox"


def test_tarefa_com_data_e_confianca():
    r = parse_line("ligar pro contador amanhã", HOJE)
    assert r["kind"] == "task" and r["fields"]["due_date"] == "2026-11-16" and r["confidence"] == "high"
    assert r["fields"]["title"] == "Ligar pro contador"


def test_frase_solta_vira_tarefa_com_confianca_baixa():
    r = parse_line("lembrar da reunião", HOJE)
    assert r["kind"] == "task"
    assert parse_line("blablabla qualquer coisa", HOJE)["confidence"] == "low"


def test_dia_do_mes_e_depois_de_amanha():
    assert parse_line("pagar luz dia 20", HOJE)["fields"]["due_date"] == "2026-11-20"
    assert parse_line("pagar luz dia 10", HOJE)["fields"]["due_date"] == "2026-12-10"
    assert parse_line("fazer X depois de amanhã", HOJE)["fields"]["due_date"] == "2026-11-17"


def test_mencoes_saem_do_titulo():
    r = parse_line("comprar presente @Bia", HOJE)
    assert r["mentions"] == ["Bia"] and "@" not in r["title"]


# Frases do critério SC-002 da spec 097. HOJE é domingo: "sábado" de gasto é ontem, "sexta" de tarefa é dia 20.
@pytest.mark.parametrize("frase, kind, confidence, campos", [
    ("32 almoço Nubank", "expense", "high", {"valor": 32.0, "categoria": "Comer Fora"}),
    ("mercado 45,90 sábado", "expense", "high", {"valor": 45.9, "data": "2026-11-14"}),
    ("paguei a luz 120", "expense", "high", {"valor": 120.0, "name": "Luz"}),
    ("50 reais", "expense", "high", {"valor": 50.0, "name": "Gasto"}),
    ("gastei no mercado", "expense", "high", {"valor": None}),
    ("3 maçãs", "expense", "low", {"valor": 3.0}),
    ("comprei 2 kg de arroz", "expense", "high", {"valor": None}),
    ("2 kg de arroz", "task", "low", {}),
    ("18h reunião", "task", "low", {}),
    ("comprar remédio amanhã", "task", "high", {"title": "Comprar remédio", "due_date": "2026-11-16"}),
    ("reunião sexta", "task", "high", {"title": "Reunião", "due_date": "2026-11-20"}),
    ("dentista 10/01", "task", "high", {"due_date": "2027-01-10"}),
    ("segunda vez que tento", "task", "low", {"title": "Segunda vez que tento"}),
    ("nota: senha do portão", "note", "high", {"body": "senha do portão"}),
    ("ideia de presente", "note", "high", {"body": "ideia de presente"}),
    ("assisti Duna", "open", "high", {}),
    ("quanto gastei no mês?", "chat", "high", {"text": "quanto gastei no mês?"}),
])
def test_entende_as_frases_do_dia_a_dia(frase, kind, confidence, campos):
    r = parse_line(frase, HOJE)
    assert (r["kind"], r["confidence"]) == (kind, confidence)
    assert {k: r["fields"].get(k) for k in campos} == campos
    # Dúvida sempre vem com pergunta, e nunca com mais de três opções.
    assert len(r["choices"]) <= 3 and (confidence == "high" or r["choices"])


@pytest.mark.parametrize("frase", ["dor de barriga depois do almoço", "por que estou com dor?", "almocei arroz e passei mal", "como parar a azia", "estou triste, o que eu faço?"])
def test_saude_e_sentimento_nunca_vao_para_o_chat(frase):
    r = parse_line(frase, HOJE)
    assert r["kind"] == "open" and r["agent"] in ("maomao", "violet")
    assert all(c["kind"] != "chat" for c in r["choices"]) and r["fields"] == {}


# Comandos e ações diretas da spec 093. A ação nunca grava: ela volta com os campos, e quem confirma é a pessoa.
@pytest.mark.parametrize("frase, kind, campos", [
    ("/gasto 32 almoço", "expense", {"valor": 32.0, "categoria": "Comer Fora"}),
    ("/gasto 3 maçãs", "expense", {"valor": 3.0}),
    ("/task Comprar café amanhã", "task", {"title": "Comprar café", "due_date": "2026-11-16"}),
    ("/nota Ideia para o projeto", "note", {"body": "Ideia para o projeto"}),
    ("/diario Hoje foi tranquilo", "action", {"do": "diary", "content": "Hoje foi tranquilo"}),
    ("/foco 15", "action", {"do": "focus", "focus_min": 15}),
    ("/buscar Japão", "action", {"do": "search", "q": "Japão"}),
    ("/abrir nami", "action", {"do": "goto", "q": "nami"}),
    ("Li até a página 152", "action", {"do": "reading", "current_page": 152, "title": ""}),
    ("li Duna até a página 80", "action", {"do": "reading", "current_page": 80, "title": "Duna"}),
    ("Joguei duas horas de Persona", "action", {"do": "play", "duration_minutes": 120, "title": "Persona"}),
    ("Quero assistir Interestelar", "action", {"do": "watch", "title": "Interestelar"}),
    ("O que tenho hoje?", "action", {"do": "today"}),
])
def test_comandos_e_acoes_diretas(frase, kind, campos):
    r = parse_line(frase, HOJE)
    assert (r["kind"], r["confidence"]) == (kind, "high")
    assert {k: r["fields"].get(k) for k in campos} == campos


def test_dois_pedidos_na_linha_viram_um_de_cada_vez():
    r = parse_line("gastei 32 no almoço e comprar café amanhã", HOJE)
    assert (r["kind"], r["fields"]["valor"], r["rest"]) == ("expense", 32.0, "comprar café amanhã")
    # Uma tarefa com "e" continua uma só, e nota com ponto e vírgula não perde texto
    r = parse_line("32 almoço; comprar pão amanhã", HOJE)
    assert (r["fields"]["name"], r["rest"]) == ("Almoço", "comprar pão amanhã")
    assert parse_line("comprar pão e ligar pro João", HOJE)["rest"] == ""
    assert parse_line("nota: pão; leite", HOJE)["fields"]["body"] == "pão; leite"


# Fala com vários pedidos (spec 099). Na dúvida, a frase fica inteira.
@pytest.mark.parametrize("fala, pedidos", [
    ("gastei 32 no almoço e comprar café amanhã", ["gastei 32 no almoço", "comprar café amanhã"]),
    ("gastei 32 no almoço, ligar pro João amanhã e li até a página 50", ["gastei 32 no almoço", "ligar pro João amanhã", "li até a página 50"]),
    ("comprar pão, ligar pro João", ["comprar pão", "ligar pro João"]),
    ("comprar pão e também ligar pro João", ["comprar pão", "ligar pro João"]),
    ("paguei 120 de luz. recebi 500 de freela. marcar dentista sexta", ["paguei 120 de luz", "recebi 500 de freela", "marcar dentista sexta"]),
    ("paguei 20 no uber e paguei 30 no mercado", ["paguei 20 no uber", "paguei 30 no mercado"]),
    ("ligar pro contador e gastei 15 no café", ["ligar pro contador", "gastei 15 no café"]),
    ("comprar café depois paguei 10 na padaria", ["comprar café", "paguei 10 na padaria"]),
    ("gastei 10 no café, almocei arroz e frango", ["gastei 10 no café", "almocei arroz e frango"]),
    ("comprar pão; joguei duas horas de Persona", ["comprar pão", "joguei duas horas de Persona"]),
    ("gastei 1 no a, gastei 2 no b, gastei 3 no c, gastei 4 no d, gastei 5 no e, gastei 6 no f",
     ["gastei 1 no a", "gastei 2 no b", "gastei 3 no c", "gastei 4 no d", "gastei 5 no e, gastei 6 no f"]),
    # ── um pedido só ──
    ("comprar pão e ligar pro João", None),
    ("comprar pão, leite e ovos", None),
    ("gastei 32,50 no almoço", None),
    ("gastei 32 no pão e queijo", None),
    ("nota: comprar pão, ligar pro João", None),
    ("hoje foi difícil, paguei 30 e fiquei mal", None),
    ("estou triste, comprar pão", None),
    ("reunião com Ana e Pedro amanhã", None),
    ("quanto gastei hoje, e ontem?", None),
])
def test_fala_com_varios_pedidos(fala, pedidos):
    assert split_requests(fala, HOJE) == (pedidos or [fala])


def test_varios_pedidos_chegam_com_a_previa_de_cada_um():
    body = client.post("/api/hub/capture/parse", json={"text": "gastei 32 no almoço, ligar pro contador amanhã"}).json()
    assert [(i["kind"], i["text"]) for i in body["items"]] == [("expense", "gastei 32 no almoço"), ("task", "ligar pro contador amanhã")]
    assert "items" not in client.post("/api/hub/capture/parse", json={"text": "comprar pão e leite"}).json()


def test_contato_sem_arroba_so_pergunta():
    mae = {"status": "ok", "match": "one", "person": {"id": "p1", "name": "Lúcia"}, "people": []}
    with patch("agents.komi.integration.resolve_person", return_value=mae) as busca:
        body = client.post("/api/hub/capture/parse", json={"text": "Ligar para minha mãe amanhã"}).json()
    busca.assert_called_once_with("mãe")
    assert body["people"] == [] and body["contacts"] == [{"id": "p1", "name": "Lúcia"}]


def test_conta_pelo_nome_mais_completo_e_ambiguidade():
    contas = [{"id": "a", "name": "Nubank"}, {"id": "b", "name": "Nubank PJ"}, {"id": "c", "name": "Nubank"}]
    assert match_account("Almoço no nubank pj", contas) == ("Almoço", [contas[1]])
    assert match_account("Almoço nubank", contas) == ("Almoço", [contas[0], contas[2]])
    assert match_account("Almoço", contas) == ("Almoço", [])


def test_vazio():
    assert parse_line("   ", HOJE)["kind"] == "empty"


# ─── endpoints ────────────────────────────────────────────────────────────────

R = "webapp.backend.routers.hub"


def test_parse_endpoint_nao_grava_e_resolve_pessoa():
    ok = {"status": "ok", "match": "one", "person": {"id": "p1", "name": "Beatriz"}, "people": []}
    with patch("agents.komi.integration.resolve_person", return_value=ok):
        r = client.post("/api/hub/capture/parse", json={"text": "comprar presente @Bia"})
    assert r.status_code == 200
    body = r.json()
    assert body["people"] == [{"id": "p1", "name": "Beatriz", "mention": "Bia"}] and body["warnings"] == []
    # a prévia editável precisa das categorias da Nami para o seletor
    assert "Inbox" in body["options"]["categories"] and "Comer Fora" in body["options"]["categories"]


def test_parse_pessoa_ambigua_vira_aviso_sem_vinculo():
    amb = {"status": "ok", "match": "many", "person": None, "people": [{}, {}]}
    with patch("agents.komi.integration.resolve_person", return_value=amb):
        body = client.post("/api/hub/capture/parse", json={"text": "café @Ana"}).json()
    assert body["people"] == [] and "Mais de uma pessoa" in body["warnings"][0]


def test_undo_chama_a_tool_certa():
    with patch("agents.nami.tools.delete_transaction", return_value={"status": "ok"}) as d1:
        assert client.post("/api/hub/capture/undo", json={"kind": "expense", "id": "tx1"}).status_code == 200
    d1.assert_called_once_with("tx1")
    with patch("agents.kaguya.tools_tasks.delete_task", return_value={"status": "ok"}) as d2:
        assert client.post("/api/hub/capture/undo", json={"kind": "task", "id": "7"}).status_code == 200
    d2.assert_called_once_with(7)
