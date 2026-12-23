"""Spec 080 · fatia 3 — nota ↔ Frieren (livro) contra um PostgreSQL descartável.

Como rodar:
    export DATABASE_URL="postgresql://postgres:test@127.0.0.1:55432/makima_test"
    pytest tests/agents/test_kurisu_entities_db.py -v
"""

import os
import uuid

import pytest

from agents.db import get_conn
from agents.frieren import notes_bridge as bridge
from agents.kurisu.notes import entities as E, schema, sections as S, tools as T
from tests.agents.db_testing import banco_temporario

pytestmark = pytest.mark.skipif(not os.environ.get("DATABASE_URL"), reason="DATABASE_URL não definida")

A = ("frieren", "book")


@pytest.fixture()
def banco():
    with banco_temporario("kurisu_entities_pytest", ["agents/frieren/schema_pg.sql", "agents/kurisu/notes/schema_pg.sql"]):
        schema.reset_for_tests()
        yield


def _sql(sql, params=()):
    with get_conn() as conn, conn.cursor() as cur:
        cur.execute(sql, params)
        try:
            return cur.fetchall()
        except Exception:  # noqa: BLE001 — comando sem resultado
            return []


def _livro(titulo="Duna", notes=None):
    bid = str(uuid.uuid4())
    _sql("INSERT INTO books (id, title, status, notes) VALUES (%s, %s, 'lendo', %s)", (bid, titulo, notes))
    return bid


def _leitura(bid, dia, notas=None, fim=10):
    lid = str(uuid.uuid4())
    _sql("INSERT INTO reading_logs (id, book_id, book_title, date, page_start, page_end, pages_read, session_notes) "
         "VALUES (%s, %s, 'x', %s, 0, %s, %s, %s)", (lid, bid, dia, fim, fim, notas))
    return lid


def _marca(bid, texto, cor="rosa", pag=None, pos=0):
    _sql("INSERT INTO book_bullets (id, book_id, content, color, page_number, position) VALUES (%s, %s, %s, %s, %s, %s)",
         (str(uuid.uuid4()), bid, texto, cor, pag, pos))


def _estado(bid):
    return {
        "notes": _sql("SELECT notes FROM books WHERE id = %s", (bid,))[0][0],
        "logs": _sql("SELECT date::text, session_notes FROM reading_logs WHERE book_id = %s ORDER BY date, id", (bid,)),
        "bullets": _sql("SELECT content, color, page_number FROM book_bullets WHERE book_id = %s ORDER BY position, content", (bid,)),
    }


def _nota(bid):
    n = E.get_item_note(*A, bid)["note"]
    assert n, "a nota do item deveria existir"
    return n


def _salvar(nota, corpo, **kw):
    r = T.update_note(nota["id"], corpo, nota["content_hash"], **kw)
    assert r["status"] == "ok", r
    return r["note"]


# ── agente → nota ────────────────────────────────────────────────────────────────────────────────────────────

def test_push_cria_a_nota_com_o_que_o_agente_ja_guarda(banco):
    bid = _livro("Duna", "Ótimo livro.")
    _leitura(bid, "2026-12-02", "Li no sofá.")
    _marca(bid, "O medo é o assassino da mente.", "rosa", 27)
    assert E.push(*A, bid)["created"] is True
    n = _nota(bid)
    assert n["path"] == "Livros/Duna.md" and n["frontmatter"]["agente"] == "frieren"
    p = S.parse_item_note(n["body_md"], 2026)
    assert p.review == "Ótimo livro." and p.sessions[0].text == "Li no sofá."
    assert p.quotes == [S.Quote("rosa", 27, "O medo é o assassino da mente.", _ids(bid)["O medo é o assassino da mente."])]


def test_push_sem_nada_a_dizer_nao_cria_nota(banco):
    bid = _livro("Vazio")
    assert E.push(*A, bid).get("skipped")
    assert E.get_item_note(*A, bid)["note"] is None


def test_push_reflete_mudanca_e_e_idempotente(banco):
    bid = _livro("Duna", "v1")
    E.push(*A, bid)
    _sql("UPDATE books SET notes = 'v2' WHERE id = %s", (bid,))
    assert E.push(*A, bid)["changed"] is True
    assert E.push(*A, bid)["changed"] is False
    assert S.parse_item_note(_nota(bid)["body_md"], 2026).review == "v2"


def test_dois_livros_com_o_mesmo_titulo_ganham_notas_distintas(banco):
    a, b = _livro("Duna", "a"), _livro("Duna", "b")
    E.push(*A, a); E.push(*A, b)
    assert _nota(a)["path"] != _nota(b)["path"]


# ── nota → agente ────────────────────────────────────────────────────────────────────────────────────────────

def test_editar_a_resenha_na_nota_atualiza_o_livro(banco):
    bid = _livro("Duna", "antes")
    E.push(*A, bid)
    n = _nota(bid)
    _salvar(n, S.replace_section(n["body_md"], "resenha", "depois"))
    assert _estado(bid)["notes"] == "depois"


def test_sessao_so_atualiza_data_que_existe(banco):
    bid = _livro()
    _leitura(bid, "2026-12-02", "velho")
    E.push(*A, bid)
    n = _nota(bid)
    corpo = S.set_session(n["body_md"], "2026-12-02", "novo")
    corpo = S.set_session(corpo, "2026-12-03", "dia sem leitura")            # não há leitura nesse dia
    r = _salvar(n, corpo)
    assert _estado(bid)["logs"] == [("2026-12-02", "novo")]                   # nada foi inventado no diário
    assert "dia sem leitura" in r["body_md"]                                  # e o texto continua na nota


def test_secao_removida_da_nota_nao_apaga_nada_no_agente(banco):
    bid = _livro("Duna", "resenha")
    _leitura(bid, "2026-12-02", "sessão")
    _marca(bid, "trecho", "azul", 3)
    E.push(*A, bid)
    antes = _estado(bid)
    n = _nota(bid)
    _salvar(n, "---\nagente: frieren\ntipo: book\nid: x\n---\n# Duna\n\nsó uma introdução\n")
    assert _estado(bid) == antes                                               # FR-022


def test_resenha_vazia_numa_edicao_geral_nao_limpa_mas_no_pedido_explicito_limpa(banco):
    bid = _livro("Duna", "resenha")
    E.push(*A, bid)
    n = _nota(bid)
    _salvar(n, S.replace_section(n["body_md"], "resenha", ""))
    assert _estado(bid)["notes"] == "resenha"
    r = E.write_section(*A, bid, "resenha", "", base_hash=E.read_item_text(*A, bid, "resenha")["hash"])
    assert r["status"] == "ok" and _estado(bid)["notes"] is None


def test_marcacoes_acrescenta_e_atualiza_mas_nunca_remove(banco):
    bid = _livro()
    _marca(bid, "um", "rosa", 1)
    _marca(bid, "dois", "azul", 2, pos=1)
    E.push(*A, bid)
    n = _nota(bid)
    corpo = S.replace_section(n["body_md"], "marcacoes", S.render_quotes([S.Quote("verde", 1, "um"), S.Quote("amarelo", None, "novo")]))
    _salvar(n, corpo)
    assert _estado(bid)["bullets"] == [("um", "verde", 1), ("dois", "azul", 2), ("novo", "amarelo", None)]


def _ids(bid):
    return {r[1]: str(r[0]) for r in _sql("SELECT id, content FROM book_bullets WHERE book_id = %s", (bid,))}


def test_marcacao_editada_na_nota_atualiza_pelo_id_em_vez_de_duplicar(banco):
    bid = _livro()
    _marca(bid, "texto antigo", "rosa", 3)
    E.push(*A, bid)
    n = _nota(bid)
    ident = _ids(bid)["texto antigo"]
    assert f"<!--q:{ident}-->" in n["body_md"]                           # o push já escreve o id
    corpo = S.replace_section(n["body_md"], "marcacoes", S.render_quotes([S.Quote("azul", 3, "texto novo", ident)]))
    _salvar(n, corpo)
    assert _estado(bid)["bullets"] == [("texto novo", "azul", 3)]         # a mesma marcação mudou; nada novo nasceu
    assert _ids(bid) == {"texto novo": ident}


def test_id_repetido_ou_desconhecido_cai_no_texto_e_nunca_apaga(banco):
    bid = _livro()
    _marca(bid, "um", "rosa", 1)
    E.push(*A, bid)
    n = _nota(bid)
    ident = _ids(bid)["um"]
    corpo = S.replace_section(n["body_md"], "marcacoes", S.render_quotes([
        S.Quote("rosa", 1, "um", ident), S.Quote("verde", 2, "cópia do cartão", ident), S.Quote("azul", 3, "de outro lugar", "nao-existe"),
    ]))
    _salvar(n, corpo)
    assert sorted(t for t, _, _ in _estado(bid)["bullets"]) == ["cópia do cartão", "de outro lugar", "um"]
    assert _ids(bid)["um"] == ident


def test_apagar_a_marcacao_no_agente_tira_a_linha_pelo_id_mesmo_com_texto_diferente(banco):
    from agents.frieren import tools as F

    bid = _livro()
    _marca(bid, "original", "rosa", 1)
    _marca(bid, "outra", "azul", 2, pos=1)
    E.push(*A, bid)
    n = _nota(bid)
    ident = _ids(bid)["original"]
    n = _salvar(n, S.replace_section(n["body_md"], "marcacoes", S.render_quotes([S.Quote("rosa", 1, "editado", ident), S.Quote("azul", 2, "outra", _ids(bid)["outra"])])))
    F.delete_book_bullet(ident)
    corpo = _nota(bid)["body_md"]
    assert "editado" not in corpo and "outra" in corpo


def test_duas_leituras_com_texto_no_mesmo_dia_nao_sao_mexidas(banco):
    bid = _livro()
    _leitura(bid, "2026-12-02", "a"); _leitura(bid, "2026-12-02", "b")
    E.push(*A, bid)
    n = _nota(bid)
    _salvar(n, S.set_session(n["body_md"], "2026-12-02", "editado"))
    assert sorted(t for _, t in _estado(bid)["logs"]) == ["a", "b"]
    assert "mais de uma leitura" in E.get_entity_of_note(n["id"])["entity"]["last_sync"]["message"]


def test_aplicar_o_mesmo_texto_varias_vezes_da_o_mesmo_estado(banco):
    bid = _livro("Duna", "r")
    _leitura(bid, "2026-12-02", "s")
    _marca(bid, "q", "rosa", 1)
    E.push(*A, bid)
    n = _nota(bid)
    corpo = S.set_session(S.replace_section(n["body_md"], "resenha", "novo"), "2026-12-02", "novo s")
    corpo = S.replace_section(corpo, "marcacoes", S.render_quotes([S.Quote("azul", 9, "q")]))
    n = _salvar(n, corpo)
    estado = _estado(bid)
    for _ in range(3):
        n = _salvar(n, n["body_md"] + "\n")                                    # mesmo conteúdo, só muda o rodapé
        assert _estado(bid) == estado


def test_falha_do_agente_nao_derruba_o_salvamento_da_nota(banco, monkeypatch):
    bid = _livro("Duna", "r")
    E.push(*A, bid)
    n = _nota(bid)
    monkeypatch.setattr(bridge, "apply", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("agente fora do ar")))
    r = _salvar(n, S.replace_section(n["body_md"], "resenha", "novo"))
    assert "novo" in r["body_md"] and _estado(bid)["notes"] == "r"
    last = E.get_entity_of_note(n["id"])["entity"]["last_sync"]
    assert last["ok"] is False and "agente fora do ar" in last["message"]


# ── página do item / Hermes ──────────────────────────────────────────────────────────────────────────────────

def test_write_section_cria_a_nota_e_reflete_no_livro(banco):
    bid = _livro("Duna")
    base = E.read_item_text(*A, bid, "resenha")
    assert base["note_id"] is None
    r = E.write_section(*A, bid, "resenha", "Primeira linha.", base_hash=base["hash"])
    assert r["status"] == "ok" and r["text"] == "Primeira linha."
    assert _estado(bid)["notes"] == "Primeira linha." and _nota(bid)["path"] == "Livros/Duna.md"


def test_sem_nota_ainda_o_campo_mostra_o_texto_que_o_agente_ja_guarda(banco):
    bid = _livro("Duna", "Especiarias e política.")
    base = E.read_item_text(*A, bid, "resenha")
    assert base["note_id"] is None and base["text"] == "Especiarias e política."
    assert E.read_item_text(*A, bid, "resenha")["hash"] == base["hash"]
    assert E.get_item_note(*A, bid)["note"] is None            # ler não cria a nota
    r = E.write_section(*A, bid, "resenha", "Especiarias, política e areia.", base_hash=base["hash"])
    assert r["status"] == "ok" and _estado(bid)["notes"] == "Especiarias, política e areia."     # sem cópia de conflito


def test_write_section_com_hash_velho_gera_copia_de_conflito(banco):
    bid = _livro("Duna", "original")
    E.push(*A, bid)
    velho = E.read_item_text(*A, bid, "resenha")["hash"]
    E.write_section(*A, bid, "resenha", "mudou em outro lugar", base_hash=velho)
    r = E.write_section(*A, bid, "resenha", "minha edição", base_hash=velho)
    assert r["status"] == "conflict" and "(conflito " in r["copy"]["path"] and r["text"] == "mudou em outro lugar"
    assert _estado(bid)["notes"] == "mudou em outro lugar"


def test_reenvio_do_mesmo_texto_com_hash_velho_nao_e_conflito(banco):
    bid = _livro("Duna", "a")
    E.push(*A, bid)
    h = E.read_item_text(*A, bid, "resenha")["hash"]
    E.write_section(*A, bid, "resenha", "b", base_hash=h)
    assert E.write_section(*A, bid, "resenha", "b", base_hash=h)["status"] == "ok"      # fila offline reenviando


def test_write_section_sessao_exige_data_valida_e_so_toca_leitura_existente(banco):
    bid = _livro()
    _leitura(bid, "2026-12-02")
    assert E.write_section(*A, bid, "sessao", "x")["status"] == "error"
    assert E.write_section(*A, bid, "sessao", "x", date="2026-13-40")["status"] == "error"
    ok = E.write_section(*A, bid, "sessao", "Boa sessão.", date="2026-12-02")
    assert ok["status"] == "ok" and _estado(bid)["logs"] == [("2026-12-02", "Boa sessão.")]
    E.write_section(*A, bid, "sessao", "Sem leitura.", date="2026-12-05")
    assert _estado(bid)["logs"] == [("2026-12-02", "Boa sessão.")]


def test_append_to_item_acrescenta_ao_fim(banco):
    bid = _livro("Duna", "primeira")
    E.push(*A, bid)
    assert E.append_to_item(*A, bid, "resenha", "segunda")["status"] == "ok"
    assert _estado(bid)["notes"] == "primeira\n\nsegunda"


def test_marcacao_apagada_no_agente_sai_da_nota(banco):
    bid = _livro()
    _marca(bid, "fica", "rosa", 1); _marca(bid, "sai", "azul", 2, pos=1)
    E.push(*A, bid)
    from agents.frieren import tools as F
    sai = _sql("SELECT id FROM book_bullets WHERE content = 'sai'")[0][0]
    F.delete_book_bullet(sai)
    quotes = S.parse_item_note(_nota(bid)["body_md"], 2026).quotes
    assert [q.text for q in quotes] == ["fica"]
    n = _nota(bid)
    _salvar(n, n["body_md"] + "\n")                                            # salvar de novo não ressuscita a marcação
    assert [b[0] for b in _estado(bid)["bullets"]] == ["fica"]


def test_nota_ligada_a_um_unico_item(banco):
    a, b = _livro("A", "x"), _livro("B", "y")
    E.push(*A, a); E.push(*A, b)
    assert _nota(a)["id"] != _nota(b)["id"]
    assert E.get_entity_of_note(_nota(a)["id"])["entity"]["id"] == a
    assert E.get_entity_of_note(_nota(a)["id"])["entity"]["title"] == "A"


# ── Desfazer da ligação nota ↔ item (spec 090) ─────────────────────────────────────────────────

def test_ligar_a_um_item_se_desfaz_e_se_refaz(banco):
    from agents.kurisu.notes import undo as U

    bid = _livro(notes="Resenha que já estava na Frieren")
    n = T.create_note("Sobre Duna", "", "# Sobre Duna\n\nminhas ideias")["note"]
    r = E.link_note_to_item(n["id"], *A, bid, undo=True)
    assert r["status"] == "ok" and "Resenha que já estava" in r["note"]["body_md"]
    ligada = r["note"]["body_md"]
    d = U.undo([r["undo_id"]])
    assert d["status"] == "ok"
    solta = T.get_note(n["id"])["note"]
    assert solta["body_md"] == n["body_md"] and solta["follow_title"] == n["follow_title"]
    assert E.get_entity_of_note(n["id"])["entity"] is None and E.get_item_note(*A, bid)["note"] is None
    assert _estado(bid)["notes"] == "Resenha que já estava na Frieren"      # o livro não perde nada
    f = U.undo(d["redo_ids"])
    assert f["status"] == "ok" and T.get_note(n["id"])["note"]["body_md"] == ligada
    assert E.get_entity_of_note(n["id"])["entity"]["id"] == bid


def test_refazer_a_ligacao_nao_toma_o_item_de_outra_nota(banco):
    from agents.kurisu.notes import undo as U

    bid = _livro()
    n = T.create_note("Uma", "", "# Uma\n\ntexto")["note"]
    outra = T.create_note("Outra", "", "# Outra\n\ntexto")["note"]
    d = U.undo([E.link_note_to_item(n["id"], *A, bid, undo=True)["undo_id"]])
    assert E.link_note_to_item(outra["id"], *A, bid)["status"] == "ok"
    assert U.undo(d["redo_ids"])["status"] == "conflict"
    assert E.get_entity_of_note(outra["id"])["entity"]["id"] == bid
