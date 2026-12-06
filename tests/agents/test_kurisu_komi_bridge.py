"""Spec 080 · fatia 3c — nota ↔ anotações da Komi (pessoa).

Duas partes: o motor PURO da ponte (formato da lista, tipos, marcador de espaço, mesclagem que preserva texto livre) e
a ponte contra um PostgreSQL descartável (nota ↔ ``person_notes``, nunca apaga, ganchos das tools da Komi).

Como rodar:
    export DATABASE_URL="postgresql://postgres:test@127.0.0.1:55432/makima_test"
    pytest tests/agents/test_kurisu_komi_bridge.py -v
"""

import os

import pytest

from agents.komi import notes_bridge as B

# ── parte pura ────────────────────────────────────────────────────────────────────────────────────────────────


def _rows(*items):
    return [{"kind": k, "context": c, "text": t} for k, c, t in items]


def test_render_agrupa_por_tipo_na_ordem_fixa():
    out = B.render_notes(_rows(("nota", "personal", "mora em Recife"), ("presente", "personal", "orquídea"), ("gosta", "personal", "café")))
    assert out == "### Presentes\n- orquídea\n\n### Gosta\n- café\n\n### Notas\n- mora em Recife"


def test_render_sem_anotacoes_e_vazio():
    assert B.render_notes([]) == ""


def test_marcador_so_quando_o_espaco_foge_do_padrao_da_pessoa():
    # pessoa "ambos": o padrão é pessoal → só a de trabalho leva marcador
    out = B.render_notes(_rows(("nota", "personal", "a"), ("nota", "work", "b")), "both")
    assert "- a" in out and "- (trabalho) b" in out
    # pessoa só do trabalho: o padrão é trabalho → nada de marcador; a pessoal é que o leva
    out = B.render_notes(_rows(("nota", "work", "a"), ("nota", "personal", "b")), "work")
    assert "- a" in out and "- (pessoal) b" in out


def test_parse_ida_e_volta():
    rows = _rows(("presente", "personal", "orquídea"), ("gosta", "work", "café sem açúcar"), ("nao_gosta", "personal", "atrasos"))
    assert B.parse_notes(B.render_notes(rows, "both")) == [
        ("presente", None, "orquídea"), ("gosta", "work", "café sem açúcar"), ("nao_gosta", None, "atrasos")]


def test_parse_aceita_titulos_sem_acento_e_singular():
    md = "### nao gosta\n- barulho\n\n### PRESENTE\n- livro\n"
    assert B.parse_notes(md) == [("nao_gosta", None, "barulho"), ("presente", None, "livro")]


def test_parse_item_solto_ou_sob_titulo_desconhecido_e_nota():
    assert B.parse_notes("- solto\n\n### Outra coisa\n- também") == [("nota", None, "solto"), ("nota", None, "também")]


def test_parse_ignora_tarefa_aninhado_codigo_e_paragrafo():
    md = "### Notas\ntexto livre\n- [ ] tarefa\n  - aninhado\n```\n- dentro do código\n```\n- vale"
    assert B.parse_notes(md) == [("nota", None, "vale")]


def test_parse_ignora_item_vazio_e_apara_as_pontas():
    assert B.parse_notes("- (trabalho)   \n-    com espaços  ") == [("nota", None, "com espaços")]


def test_merge_acrescenta_so_o_que_falta_e_preserva_o_resto():
    current = "Um parágrafo livre.\n\n### Gosta\n- café\n- [ ] ligar amanhã\n\n### Notas\n- mora em Recife"
    snap = {"notes": B.render_notes(_rows(("gosta", "personal", "café"), ("gosta", "personal", "chá"), ("presente", "work", "caneca")))}
    out = B.merge_notes(current, snap)
    assert out.startswith("Um parágrafo livre.")
    assert "- [ ] ligar amanhã" in out and "- mora em Recife" in out
    assert out.count("- café") == 1                                   # já estava: não duplica
    gosta = out.split("### Gosta")[1].split("###")[0]
    assert "- chá" in gosta                                           # entra no fim do bloco certo
    assert "### Presentes\n- (trabalho) caneca" in out                # bloco novo no fim da seção


def test_merge_nao_traz_de_volta_o_que_a_nota_ja_tem_com_outro_marcador():
    current = "### Gosta\n- (trabalho) café"
    snap = {"notes": B.render_notes(_rows(("gosta", "personal", "café")))}
    assert B.merge_notes(current, snap) == current


def test_merge_de_secao_vazia_cria_a_lista():
    assert B.merge_notes("", {"notes": B.render_notes(_rows(("gosta", "personal", "café")))}) == "### Gosta\n- café"


def test_merge_idempotente():
    snap = {"notes": B.render_notes(_rows(("gosta", "personal", "café"), ("nota", "personal", "x")))}
    once = B.merge_notes("", snap)
    assert B.merge_notes(once, snap) == once


def test_remove_bullet_ignora_marcador_acento_e_caixa():
    section = "### Gosta\n- (trabalho) Café\n- chá\n\nparágrafo"
    assert B.remove_bullet(section, "cafe") == "### Gosta\n- chá\n\nparágrafo"


# ── parte com banco ───────────────────────────────────────────────────────────────────────────────────────────

db = pytest.mark.skipif(not os.environ.get("DATABASE_URL"), reason="DATABASE_URL não definida")


@pytest.fixture
def banco():
    from agents.kurisu.notes import schema
    from tests.agents.db_testing import banco_temporario

    with banco_temporario("kurisu_komi_bridge", ["agents/komi/schema_pg.sql", "agents/kurisu/notes/schema_pg.sql"]):
        schema.reset_for_tests()
        from agents.komi import schema as komi_schema

        komi_schema.reset_for_tests()
        yield


def _sql(sql, params=()):
    from agents.db import get_conn

    with get_conn() as conn, conn.cursor() as cur:
        cur.execute(sql, params)
        try:
            return cur.fetchall()
        except Exception:  # noqa: BLE001
            return []


def _pessoa(nome="Bia", contexto="personal"):
    import uuid

    pid = str(uuid.uuid4())
    _sql("INSERT INTO people (id, name, normalizado, context) VALUES (%s, %s, %s, %s)", (pid, nome, nome.lower(), contexto))
    return pid


def _anotacoes(pid, status="ativa"):
    return _sql("SELECT kind, context, text FROM person_notes WHERE person_id = %s AND deleted = FALSE AND status = %s ORDER BY id", (pid, status))


def _nota(pid):
    from agents.kurisu.notes import entities as E

    got = E.get_item_note("komi", "person", pid)["note"]
    assert got, "a nota da pessoa deveria existir"
    return got


def _salvar(nota, corpo, **kw):
    from agents.kurisu.notes import tools as T

    r = T.update_note(nota["id"], corpo, nota["content_hash"], **kw)
    assert r["status"] == "ok", r
    return r["note"]


def _lista(nota):
    """Texto de dentro do cartão de anotações (o mesmo corpo que a seção antiga tinha)."""
    from agents.kurisu.notes import sections as S

    return S.get_section_text(nota["body_md"], "anotacoes") or ""


def _editar(nota, fn):
    """Corpo da nota com o conteúdo do cartão de anotações trocado por ``fn(conteúdo atual)``."""
    from agents.kurisu.notes import sections as S

    return S.replace_section(nota["body_md"], "anotacoes", fn(_lista(nota)), card=True)


@db
def test_anotacao_da_komi_cria_a_nota_em_pessoas(banco):
    from agents.komi.tools_notes import add_person_note

    pid = _pessoa("Bia")
    assert add_person_note(pid, "gosta de orquídeas", kind="gosta")["status"] == "ok"
    nota = _nota(pid)
    assert nota["path"].startswith("Pessoas/Bia")
    assert "> [!anotacoes] Anotações" in nota["body_md"] and "> ### Gosta\n> - gosta de orquídeas" in nota["body_md"]
    assert "## Resenha" not in nota["body_md"]


@db
def test_pessoa_sem_anotacao_nao_ganha_nota(banco):
    from agents.kurisu.notes import entities as E

    pid = _pessoa()
    assert E.push("komi", "person", pid).get("skipped")
    assert E.get_item_note("komi", "person", pid)["note"] is None


@db
def test_sugerida_e_descartada_nao_entram_na_nota(banco):
    from agents.komi.tools_notes import add_person_note, dismiss_person_note, save_suggestions

    pid = _pessoa()
    add_person_note(pid, "ativa", kind="nota")
    save_suggestions(pid, [{"kind": "gosta", "text": "sugestão da IA"}, {"kind": "gosta", "text": "outra sugestão"}])
    dismiss_person_note(_sql("SELECT id FROM person_notes WHERE text = 'outra sugestão'")[0][0])
    corpo = _nota(pid)["body_md"]
    assert "ativa" in corpo and "sugestão da IA" not in corpo and "outra sugestão" not in corpo


@db
def test_aceitar_sugestao_leva_para_a_nota(banco):
    from agents.komi.tools_notes import accept_person_note, add_person_note, save_suggestions

    pid = _pessoa()
    add_person_note(pid, "primeira", kind="nota")
    save_suggestions(pid, [{"kind": "presente", "text": "livro de poemas"}])
    nid = _sql("SELECT id FROM person_notes WHERE text = 'livro de poemas'")[0][0]
    assert "livro de poemas" not in _nota(pid)["body_md"]
    assert accept_person_note(nid)["status"] == "ok"
    assert "### Presentes\n- livro de poemas" in _lista(_nota(pid))


@db
def test_editar_na_nota_cria_anotacao_nova_e_nao_apaga(banco):
    from agents.komi.tools_notes import add_person_note

    pid = _pessoa()
    add_person_note(pid, "café", kind="gosta")
    nota = _nota(pid)
    _salvar(nota, _editar(nota, lambda t: t.replace("- café", "- café sem açúcar").rstrip() + "\n\n### Presentes\n- orquídea\n"))
    textos = {t for _, _, t in _anotacoes(pid)}
    assert textos == {"café", "café sem açúcar", "orquídea"}           # a antiga fica (FR-022)
    assert ("presente", "personal", "orquídea") in _anotacoes(pid)


@db
def test_remover_da_nota_nao_apaga_da_komi(banco):
    from agents.komi.tools_notes import add_person_note

    pid = _pessoa()
    add_person_note(pid, "café", kind="gosta")
    add_person_note(pid, "chá", kind="gosta")
    nota = _nota(pid)
    _salvar(nota, _editar(nota, lambda t: t.replace("- chá\n", "").replace("- chá", "")))
    assert {t for _, _, t in _anotacoes(pid)} == {"café", "chá"}


@db
def test_reordenar_para_outro_bloco_muda_o_tipo(banco):
    from agents.komi.tools_notes import add_person_note

    pid = _pessoa()
    add_person_note(pid, "livro", kind="nota")
    nota = _nota(pid)
    _salvar(nota, _editar(nota, lambda t: t.replace("### Notas\n- livro", "### Presentes\n- livro")))
    assert _anotacoes(pid) == [("presente", "personal", "livro")]


@db
def test_marcador_trabalho_define_o_espaco_e_sem_marcador_preserva(banco):
    from agents.komi.tools_notes import add_person_note

    pid = _pessoa("Chefe", "both")
    add_person_note(pid, "pontual", kind="nota", context="work")
    add_person_note(pid, "gosta de futebol", kind="nota", context="personal")
    nota = _nota(pid)
    assert "- (trabalho) pontual" in _lista(nota) and "- gosta de futebol" in _lista(nota)
    _sql("UPDATE people SET context = 'work' WHERE id = %s", (pid,))            # o padrão da pessoa muda depois
    _salvar(nota, _editar(nota, lambda t: t + "\n- novo item\n"))
    por_texto = {t: c for _, c, t in _anotacoes(pid)}
    assert por_texto["pontual"] == "work" and por_texto["gosta de futebol"] == "personal"   # sem marcador não mexe
    assert por_texto["novo item"] == "work"                                     # nasce no padrão atual da pessoa


@db
def test_texto_da_nota_reativa_sugestao_e_descartada(banco):
    from agents.komi.tools_notes import add_person_note, dismiss_person_note, save_suggestions

    pid = _pessoa()
    add_person_note(pid, "base", kind="nota")
    save_suggestions(pid, [{"kind": "gosta", "text": "jazz"}, {"kind": "gosta", "text": "ópera"}])
    dismiss_person_note(_sql("SELECT id FROM person_notes WHERE text = 'ópera'")[0][0])
    nota = _nota(pid)
    _salvar(nota, _editar(nota, lambda t: t + "\n\n### Gosta\n- jazz\n- ópera\n"))
    assert {"jazz", "ópera"} <= {t for _, _, t in _anotacoes(pid)}
    assert _anotacoes(pid, "sugerida") == [] and _anotacoes(pid, "descartada") == []


@db
def test_apagar_na_komi_tira_da_nota_e_o_salvar_nao_ressuscita(banco):
    from agents.komi.tools_notes import add_person_note, delete_person_note, restore_person_note

    pid = _pessoa()
    add_person_note(pid, "café", kind="gosta")
    add_person_note(pid, "chá", kind="gosta")
    cafe = _sql("SELECT id FROM person_notes WHERE text = 'café'")[0][0]
    delete_person_note(cafe)
    nota = _nota(pid)
    assert "café" not in nota["body_md"] and "chá" in nota["body_md"]
    _salvar(nota, nota["body_md"] + "\n\nmais um parágrafo")
    assert {t for _, _, t in _anotacoes(pid)} == {"chá"}                # a apagada continua apagada
    restore_person_note(cafe)
    assert "café" in _nota(pid)["body_md"]


@db
def test_editar_na_komi_troca_a_linha_antiga_pela_nova(banco):
    from agents.komi.tools_notes import add_person_note, update_person_note

    pid = _pessoa()
    add_person_note(pid, "café", kind="gosta")
    nid = _sql("SELECT id FROM person_notes WHERE text = 'café'")[0][0]
    update_person_note(nid, text="café sem açúcar", kind="presente")
    nota = _nota(pid)
    assert "- café\n" not in _lista(nota) + "\n" and "### Presentes\n- café sem açúcar" in _lista(nota)
    _salvar(nota, nota["body_md"] + "\n\nfim")                           # salvar a nota não faz a antiga voltar
    assert {t for _, _, t in _anotacoes(pid)} == {"café sem açúcar"}


@db
def test_texto_livre_da_nota_sobrevive_ao_push(banco):
    from agents.komi.tools_notes import add_person_note

    pid = _pessoa()
    add_person_note(pid, "um", kind="nota")
    nota = _nota(pid)
    _salvar(nota, nota["body_md"].replace("> [!anotacoes] Anotações\n", "> [!anotacoes] Anotações\n> Conheci na faculdade.\n>\n"))
    add_person_note(pid, "dois", kind="nota")                            # push depois da edição livre
    corpo = _nota(pid)["body_md"]
    assert "Conheci na faculdade." in corpo and "- um" in corpo and "- dois" in corpo


@db
def test_criar_pessoa_com_observacao_cria_a_nota(banco):
    from agents.komi.tools import create_person

    r = create_person("Duda", notes="Prefere mensagem a ligação")
    assert r["status"] == "ok"
    assert "Prefere mensagem a ligação" in _nota(r["id"])["body_md"]


@db
def test_migracao_so_pega_quem_tem_anotacao_ativa(banco):
    from agents.db import get_conn
    import psycopg2.extras

    com, sem, so_sugerida = _pessoa("Com"), _pessoa("Sem"), _pessoa("Sug")
    _sql("INSERT INTO person_notes (person_id, kind, context, text, text_norm) VALUES (%s, 'nota', 'personal', 'x', 'x')", (com,))
    _sql("INSERT INTO person_notes (person_id, kind, context, text, text_norm, status, source) VALUES (%s, 'nota', 'personal', 'y', 'y', 'sugerida', 'ia')", (so_sugerida,))
    with get_conn() as conn, conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
        assert B.candidates(cur) == [com]


# ── cartão "Interações" (gerado pela Komi, só de ida — spec 080 fatia 7c) ──────────────────────────────────────


def test_render_interacoes_do_mais_novo_ao_mais_antigo_e_so_com_texto_quando_ha():
    rows = [
        {"date": "2026-12-05", "kind": "ligacao", "note": "combinar a viagem"},
        {"date": "2026-12-01", "kind": "video", "note": None},
        {"date": "2026-11-20", "kind": "outro", "note": "  "},
    ]
    assert B.render_interactions(rows) == (
        "- 2026-12-05 · ligação — combinar a viagem\n- 2026-12-01 · vídeo\n- 2026-11-20 · contato"
    )


def test_render_interacoes_limita_o_tamanho():
    rows = [{"date": f"2026-01-{i % 28 + 1:02d}", "kind": "mensagem", "note": f"n{i}"} for i in range(50)]
    assert len(B.render_interactions(rows).split("\n")) == B.MAX_INTERACTIONS


@db
def test_contato_registrado_aparece_no_cartao_de_interacoes(banco):
    from agents.komi.tools_interactions import log_interaction
    from agents.komi.tools_notes import add_person_note
    from agents.kurisu.notes import sections as S

    pid = _pessoa("Bia")
    assert add_person_note(pid, "gosta de orquídeas", kind="gosta")["status"] == "ok"
    assert log_interaction(pid, kind="ligacao", happened_at="2026-12-05", note="combinar a viagem")["status"] == "ok"
    corpo = _nota(pid)["body_md"]
    assert "> [!interacoes] Interações" in corpo
    assert S.get_section_text(corpo, "interacoes") == "- 2026-12-05 · ligação — combinar a viagem"
    # o cartão de anotações e o de interações convivem
    assert "> [!anotacoes] Anotações" in corpo


@db
def test_editar_e_apagar_o_contato_atualiza_o_cartao(banco):
    from agents.komi.tools_interactions import delete_interaction, log_interaction, update_interaction
    from agents.komi.tools_notes import add_person_note
    from agents.kurisu.notes import sections as S

    pid = _pessoa("Bia")
    add_person_note(pid, "gosta de orquídeas", kind="gosta")
    cid = log_interaction(pid, kind="mensagem", happened_at="2026-12-05", note="oi")["id"]
    assert update_interaction(cid, note="oi, tudo bem?")["status"] == "ok"
    assert S.get_section_text(_nota(pid)["body_md"], "interacoes") == "- 2026-12-05 · mensagem — oi, tudo bem?"
    assert delete_interaction(cid)["status"] == "ok"
    # a Komi ficou sem contatos: o cartão gerado some, não fica com o texto velho
    assert "[!interacoes]" not in _nota(pid)["body_md"]
    assert "[!anotacoes]" in _nota(pid)["body_md"]


@db
def test_editar_o_cartao_de_interacoes_na_nota_nao_cria_nada_na_komi(banco):
    from agents.komi.tools_interactions import log_interaction
    from agents.komi.tools_notes import add_person_note
    from agents.kurisu.notes import sections as S

    pid = _pessoa("Bia")
    add_person_note(pid, "gosta de orquídeas", kind="gosta")
    log_interaction(pid, kind="ligacao", happened_at="2026-12-05", note="x")
    nota = _nota(pid)
    novo = S.replace_section(nota["body_md"], "interacoes", "- 2026-12-09 · encontro — inventado na nota", card=True)
    _salvar(nota, novo)
    total = _sql("SELECT COUNT(*) FROM person_interactions WHERE person_id = %s AND deleted = FALSE", (pid,))[0][0]
    assert total == 1
