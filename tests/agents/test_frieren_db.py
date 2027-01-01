"""Frieren com PostgreSQL de verdade: leitura no livro certo, datas de "lido" e Desfazer exato.

Passa pelas rotas do webapp, sem rede (Google Books e MyAnimeList nunca são chamados).
Rodar com um banco descartável em ``DATABASE_URL`` (sem ele, o arquivo é pulado).
"""

import os
from datetime import date

import pytest

if not os.environ.get("DATABASE_URL"):
    pytest.skip("DATABASE_URL não definida", allow_module_level=True)

from fastapi.testclient import TestClient  # noqa: E402

from agents.frieren import mal_sync, tools  # noqa: E402
from agents.frieren.tools_stats import get_books_home, get_stats_payload  # noqa: E402
from tests.agents.db_testing import banco_temporario  # noqa: E402
from webapp.backend.main import app  # noqa: E402

# O login falso vem do fixture automático do conftest.py raiz.
client = TestClient(app)


@pytest.fixture(scope="module", autouse=True)
def _banco():
    """Banco só deste arquivo, com as tabelas da Frieren."""
    with banco_temporario("frieren_pytest", ["agents/frieren/schema_pg.sql"]):
        yield


@pytest.fixture(autouse=True)
def _limpo():
    """Cada teste começa com a biblioteca vazia."""
    for tabela in ("reading_logs", "books"):
        tools.run_dml(f"DELETE FROM {tabela}")


def _livro(book_id: str, title: str = "Duna", **campos) -> str:
    """Gravar um livro direto na tabela, com os campos que o teste precisa."""
    dados = {"id": book_id, "title": title, "total_pages": 400, "status": "lendo", **campos}
    nomes = ", ".join(dados)
    tools.run_dml(f"INSERT INTO books ({nomes}) VALUES ({', '.join(f'%({k})s' for k in dados)})", dados)
    return book_id


def _estado(book_id: str) -> tuple:
    """Tudo o que o Desfazer precisa devolver: situação, datas, nota, releitura e as sessões."""
    livro = tools.run_select(
        "SELECT status, date_started, date_finished, date_abandoned, rating, is_rereading, current_cycle, reread_count, "
        "reread_dates FROM books WHERE id = %(b)s", {"b": book_id})[0]
    sessoes = tools.run_select(
        "SELECT id, page_start, page_end, cycle FROM reading_logs WHERE book_id = %(b)s ORDER BY id", {"b": book_id})
    return livro, sessoes


def _ok(resposta) -> dict:
    """Conferir que a rota aceitou o pedido e devolver o corpo."""
    assert resposta.status_code in (200, 201), resposta.text
    return resposta.json()


def _terminados() -> int:
    """Livros terminados no ano, conferindo que o Início e as Estatísticas dizem o mesmo."""
    lidos = next(k["value"] for k in get_stats_payload()["kpis"] if k["key"] == "books_finished")
    assert get_books_home()["finished_year"] == lidos
    return lidos


def test_rotas_gravam_no_livro_do_id_mesmo_com_titulo_parecido_em_leitura():
    # "Duna" também casa com "Duna: Messias", e a busca por título prefere o que está sendo lido.
    _livro("duna", status="estante")
    _livro("messias", "Duna: Messias", status="lendo")
    log_id = _ok(client.post("/api/books/duna/log", json={"current_page": 50}))["log_id"]
    sessoes = tools.run_select("SELECT id, book_id FROM reading_logs")
    assert sessoes == [{"id": log_id, "book_id": "duna"}]
    # Corrigir o total também é pelo ID.
    _ok(client.patch("/api/books/duna/pages", json={"total_pages": 680}))
    assert tools.get_book_by_id("duna")["total_pages"] == 680 and tools.get_book_by_id("messias")["total_pages"] == 400


def test_virar_lido_grava_hoje_e_deixar_de_ser_lido_sai_da_meta(monkeypatch):
    _livro("b1")
    _ok(client.patch("/api/books/b1/status", json={"status": "lido"}))
    assert tools.get_book_by_id("b1")["date_finished"] == tools._today() and _terminados() == 1
    antes = _estado("b1")
    saiu = _ok(client.patch("/api/books/b1/status", json={"status": "pausado"}))
    assert _terminados() == 0
    _ok(client.post("/api/books/b1/undo", json={"steps": [saiu["undo"]]}))
    assert _estado("b1") == antes and _terminados() == 1
    # Livro cadastrado já como lido pode ter sido lido há anos: fica sem data.
    monkeypatch.setattr(tools, "_fetch_google_books", lambda *a, **k: [])
    tools.add_book("Fundação", status="lido")
    assert tools._find_book_by_query("Fundação")["date_finished"] is None


def test_mal_nao_inventa_data_de_termino():
    def entrada(**lista) -> dict:
        """Um mangá concluído na lista do MyAnimeList, mexido lá em 20/10/2026."""
        return {"node": {"id": 2, "title": "Berserk"}, "list_status": {
            "status": "completed", "num_chapters_read": 0, "updated_at": "2026-10-20T12:00:00+00:00", **lista}}

    termino = lambda: tools.run_select("SELECT date_finished FROM books")[0]["date_finished"]  # noqa: E731
    # Novo ou já lido aqui, sem data no MAL: o dia em que a lista mudou não é o dia da leitura.
    mal_sync._upsert_manga_entry(entrada())
    assert termino() is None
    mal_sync._upsert_manga_entry(entrada(score=8))
    assert termino() is None
    # Estava lendo e terminou: vale a data que o MAL informa, não a de hoje nem a da mudança na lista.
    tools.run_dml("UPDATE books SET status = 'lendo'")
    mal_sync._upsert_manga_entry(entrada(finish_date="2026-10-03"))
    assert termino() == date(2026, 10, 3)


def test_desfazer_devolve_o_livro_exatamente_ao_estado_de_antes():
    lido = {"status": "lido", "date_started": "2024-01-01", "date_finished": "2024-02-10", "rating": 3}
    log = lambda p, **k: ("post", "log", {"current_page": p, **k})  # noqa: E731
    fim = ("post", "finish", {"rating": 4.5, "date_finished": "2026-05-01"})
    casos = [
        ({"status": "abandonado", "date_abandoned": "2025-03-01"}, [log(50)]),  # primeira leitura
        ({"status": "lendo", "rating": 3}, [log(400), fim]),                     # terminou o livro
        (lido, [log(80)]),                                                       # o registro abriu a releitura
        (lido, [log(400, reread=True), ("patch", "metadata", {"rating": 5})]),   # releu inteiro, com nota nova
        ({**lido, "is_rereading": True, "current_cycle": 2}, [log(80)]),         # releitura aberta pelo botão: continua
        ({**lido, "is_rereading": True, "current_cycle": 3, "reread_count": 1,
          "reread_dates": [date(2025, 1, 1)]}, [log(90), fim]),                  # terminou a segunda releitura
    ]
    for i, (campos, acoes) in enumerate(casos):
        bid = _livro(f"b{i}", f"Livro {i}", **campos)
        antes = _estado(bid)
        passos = [_ok(getattr(client, verbo)(f"/api/books/{bid}/{rota}", json=corpo))["undo"] for verbo, rota, corpo in acoes]
        assert _estado(bid) != antes, i
        _ok(client.post(f"/api/books/{bid}/undo", json={"steps": passos}))
        assert _estado(bid) == antes, i


def test_desfazer_recusa_se_o_livro_mudou_depois():
    _livro("b1", status="estante")
    passo = _ok(client.post("/api/books/b1/log", json={"current_page": 50}))["undo"]
    _ok(client.post("/api/books/b1/log", json={"current_page": 90}))
    antes = _estado("b1")
    assert client.post("/api/books/b1/undo", json={"steps": [passo]}).status_code == 409
    assert _estado("b1") == antes


def test_li_ate_a_pagina_sem_titulo_continua_a_releitura_aberta():
    _livro("b1", status="lido")
    _livro("b2", "Apagado")
    tools.log_reading("Duna", 50, reread=True)
    tools.log_reading("Apagado", 10)
    tools.run_dml("UPDATE books SET deleted = TRUE WHERE id = 'b2'")
    tools.log_reading(current_page=80)
    livro, sessoes = _estado("b1")
    assert livro["current_cycle"] == 2 and sorted((s["page_start"], s["page_end"]) for s in sessoes) == [(0, 50), (50, 80)]
