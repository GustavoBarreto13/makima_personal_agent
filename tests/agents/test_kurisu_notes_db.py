"""Spec 080 · fatia 1 — tools do Caderno contra um PostgreSQL descartável.

Como rodar:
    export DATABASE_URL="postgresql://postgres:test@127.0.0.1:55432/makima_test"
    pytest tests/agents/test_kurisu_notes_db.py -v
"""

import os
from datetime import timedelta

import pytest

from agents.kurisu.notes import rules, schema, tools as T
from tests.agents.db_testing import banco_temporario

pytestmark = pytest.mark.skipif(not os.environ.get("DATABASE_URL"), reason="DATABASE_URL não definida")


@pytest.fixture()
def banco():
    with banco_temporario("kurisu_notes_pytest", ["agents/kurisu/notes/schema_pg.sql"]):
        schema.reset_for_tests()
        yield


def _nova(titulo="Limites", pasta="Faculdade/Cálculo", corpo=None):
    r = T.create_note(titulo, pasta, corpo)
    assert r["status"] == "ok", r
    return r["note"]


def test_criar_ler_listar(banco):
    n = _nova(corpo="# Limites\n\nAula de #cálculo sobre limites")
    assert n["path"] == "Faculdade/Cálculo/Limites.md" and n["tags"] == ["cálculo"] and n["title"] == "Limites"
    assert T.get_note(n["id"])["note"]["body_md"].startswith("# Limites")
    assert [i["id"] for i in T.list_notes(folder="Faculdade/Cálculo")["items"]] == [n["id"]]
    assert T.list_notes(folder="Faculdade")["items"] == []      # só o que está direto na pasta: as subpastas ficam para quando se abre a subpasta
    assert [i["id"] for i in T.list_notes(tag="cálculo")["items"]] == [n["id"]]
    assert T.list_notes(untagged=True)["items"] == []
    solta = _nova("Plano", "Faculdade")
    assert [i["id"] for i in T.list_notes(folder="Faculdade")["items"]] == [solta["id"]]
    raiz = _nova("Solta na raiz", "")
    assert [i["id"] for i in T.list_notes(root=True)["items"]] == [raiz["id"]]


def test_caminho_unico_ganha_numero(banco):
    a, b = _nova(), _nova()
    assert a["path"] != b["path"] and b["path"].endswith("Limites (2).md")


def test_conflito_nao_sobrescreve_e_cria_copia(banco):
    n = _nova(corpo="# Aulas\n\nbase")
    ok = T.update_note(n["id"], "# Aulas\n\nA", n["content_hash"])
    assert ok["status"] == "ok"
    conflito = T.update_note(n["id"], "# Aulas\n\nB (de outra aba)", n["content_hash"])     # hash velho
    assert conflito["status"] == "conflict"
    assert "(conflito " in conflito["copy"]["path"]
    assert T.get_note(n["id"])["note"]["body_md"].endswith("A")                           # original intacta
    assert T.get_note(conflito["copy"]["id"])["note"]["body_md"].endswith("B (de outra aba)")


def test_escrever_sem_base_hash_e_erro(banco):
    assert T.update_note(_nova()["id"], "x")["status"] == "error"


def test_versoes_snapshot_por_regra_e_restaurar(banco):
    n = _nova(corpo="# V\n\num")
    r1 = T.update_note(n["id"], "# V\n\ndois", n["content_hash"])["note"]
    assert len(T.list_versions(n["id"])["items"]) == 1                                    # 1ª edição guarda o inicial
    r2 = T.update_note(n["id"], "# V\n\ntrês", r1["content_hash"])["note"]
    assert len(T.list_versions(n["id"])["items"]) == 1                                    # < 10 min, mesma origem
    r3 = T.update_note(n["id"], "# V\n\nquatro", r2["content_hash"], source="hermes")["note"]
    assert len(T.list_versions(n["id"])["items"]) == 2                                    # origem mudou
    primeira = T.list_versions(n["id"])["items"][-1]["id"]
    volta = T.restore_version(n["id"], primeira, r3["content_hash"])
    assert volta["status"] == "ok" and volta["note"]["body_md"].endswith("um")
    assert len(T.list_versions(n["id"])["items"]) == 3                                    # o texto atual não se perdeu
    assert T.restore_version(n["id"], primeira, "hash-errado")["status"] == "error"


def test_lixeira_restaurar_e_purge(banco):
    n = _nova()
    assert T.delete_note(n["id"])["status"] == "ok"
    assert T.get_note(n["id"])["status"] == "error"
    assert [i["id"] for i in T.list_trash()["items"]] == [n["id"]]
    assert T.purge_note(_nova("Outra")["id"])["status"] == "error"                        # só na lixeira
    ocupante = _nova()                                                                    # ocupa o caminho liberado
    back = T.restore_note(n["id"])
    assert back["status"] == "ok" and back["note"]["path"] != ocupante["path"]
    T.delete_note(n["id"])
    assert T.purge_note(n["id"])["status"] == "ok" and T.list_trash()["items"] == []


def test_renomear_pasta_atualiza_caminhos_e_recusa_colisao(banco):
    a = _nova("A", "Velha/Sub")
    _nova("B", "Nova")
    assert T.rename_folder("Velha", "Nova/Dentro")["status"] == "ok"
    assert T.get_note(a["id"])["note"]["path"] == "Nova/Dentro/Sub/A.md"
    assert T.rename_folder("Nova", "Nova/Dentro/Sub")["status"] == "error"                # para dentro de si mesma
    _nova("A", "X")
    _nova("A", "Y")
    assert T.rename_folder("X", "Y")["status"] == "error"                                 # colide com Y/A.md


def test_apagar_pasta_com_notas_exige_confirmacao(banco):
    n = _nova()
    assert T.delete_folder("Faculdade")["status"] == "error"
    assert T.delete_folder("Faculdade", confirm=True)["trashed"] == 1
    assert [i["id"] for i in T.list_trash()["items"]] == [n["id"]]


def test_busca_sem_acento_e_por_prefixo(banco):
    n = _nova(corpo="# Aula\n\nO cálculo diferencial estuda derivadas")
    assert [i["note"]["id"] for i in T.search_notes("calculo")["items"]] == [n["id"]]
    assert [i["note"]["id"] for i in T.search_notes("deriv")["items"]] == [n["id"]]
    assert T.search_notes("zzzz")["items"] == []
    assert [i["id"] for i in T.quick_find("aul")["items"]] == [n["id"]]


def test_arvore_e_contagens(banco):
    _nova("A", "Faculdade/Cálculo", "# A\n\n#projetos/editor")
    _nova("B", "Faculdade", "# B\n\nsem tag")
    _nova("C", "", "# C\n\nna raiz")
    t = T.get_tree()
    assert t["counts"] == {"all": 3, "root": 1, "untagged": 2, "trash": 0}
    assert t["folders"][0]["count"] == 2 and t["tags"][0]["path"] == "projetos"


def test_mover_e_fixar(banco):
    n = _nova()
    m = T.move_note(n["id"], "Outra/Pasta", "Novo nome")
    assert m["note"]["path"] == "Outra/Pasta/Novo nome.md"
    assert T.update_note(n["id"], pinned=True)["note"]["pinned"] is True
    assert T.list_notes()["items"][0]["pinned"] is True


# ── fatia 2: links, backlinks, renomear sem quebrar, nota do dia e modelos ───────────────────────────────────

from agents.kurisu.notes import tools_links as TL  # noqa: E402


def _escrever(nota, corpo):
    r = T.update_note(nota["id"], corpo, nota["content_hash"])
    assert r["status"] == "ok", r
    return r["note"]


def _links_pendentes(cur=None):
    with T._cursor() as c:
        c.execute("SELECT count(*) AS n FROM kurisu_note_links WHERE target_id IS NULL")
        return c.fetchone()["n"]


def test_link_resolve_e_aparece_nos_backlinks_com_contexto(banco):
    b = _nova("Nota B", "")
    a = _nova("Nota A", "", "# Nota A\n\nAntes de [[Nota B]] depois")
    itens = TL.backlinks(b["id"])["items"]
    assert [i["note"]["id"] for i in itens] == [a["id"]]
    assert itens[0]["links"][0]["context"] == "Antes de [[Nota B]] depois"
    assert T.get_note(a["id"])["note"]["refs"] == []


def test_link_em_codigo_nao_conta(banco):
    b = _nova("Alvo", "")
    _nova("Fonte", "", "# Fonte\n\n`[[Alvo]]`\n```\n[[Alvo]]\n```")
    assert TL.backlinks(b["id"])["items"] == []


def test_link_pendente_resolve_quando_a_nota_nasce(banco):
    a = _nova("Fonte", "", "# Fonte\n\nVeja [[Futura]]")
    assert _links_pendentes() == 1
    futura = _nova("Futura", "")
    assert _links_pendentes() == 0
    assert [i["note"]["id"] for i in TL.backlinks(futura["id"])["items"]] == [a["id"]]


def test_lixeira_solta_o_link_e_restaurar_resolve_de_novo(banco):
    b = _nova("Alvo", "")
    _nova("Fonte", "", "# Fonte\n\n[[Alvo]]")
    T.delete_note(b["id"])
    assert _links_pendentes() == 1
    T.restore_note(b["id"])
    assert _links_pendentes() == 0 and len(TL.backlinks(b["id"])["items"]) == 1


def test_renomear_nota_citada_por_20_notas_nao_quebra_nenhum_link_SC004(banco):
    alvo = _nova("Alvo", "Estudos")
    fontes = []
    for i in range(20):
        forma = "[[Alvo]]" if i % 2 == 0 else "[[Estudos/Alvo#Parte|apelido]]"
        fontes.append(_nova(f"Fonte {i}", "", f"# Fonte {i}\n\nVer {forma} e `[[Alvo]]`"))
    r = T.move_note(alvo["id"], title="Alvo renomeado")
    assert r["status"] == "ok" and r["rewritten_links"] == 20 and r["rewritten_notes"] == 20
    assert _links_pendentes() == 0
    assert len(TL.backlinks(alvo["id"])["items"]) == 20
    for f in fontes:
        corpo = T.get_note(f["id"])["note"]["body_md"]
        assert "[[Alvo renomeado]]" in corpo or "[[Estudos/Alvo renomeado#Parte|apelido]]" in corpo
        assert "`[[Alvo]]`" in corpo                                                    # código intocado


def test_renomear_pasta_reescreve_links_com_caminho(banco):
    alvo = _nova("Alvo", "Velha")
    fonte = _nova("Fonte", "", "# Fonte\n\n[[Velha/Alvo]] e [[Alvo]]")
    assert T.rename_folder("Velha", "Nova")["status"] == "ok"
    corpo = T.get_note(fonte["id"])["note"]["body_md"]
    assert "[[Nova/Alvo]]" in corpo and "[[Alvo]]" in corpo
    assert _links_pendentes() == 0 and len(TL.backlinks(alvo["id"])["items"]) == 1


def test_nome_repetido_vira_caminho_completo_ao_linkar_menção(banco):
    alvo = _nova("Cálculo", "Faculdade")
    _nova("Cálculo", "Outra")                                                            # mesmo nome em outra pasta
    fonte = _nova("Fonte", "", "# Fonte\n\nEstudei cálculo hoje")
    [m] = TL.unlinked_mentions(alvo["id"])["items"][0]["mentions"]
    r = TL.link_mention(alvo["id"], fonte["id"], T.get_note(fonte["id"])["note"]["content_hash"], m["start"], m["end"])
    assert r["status"] == "ok"
    assert "[[Faculdade/Cálculo|cálculo]]" in T.get_note(fonte["id"])["note"]["body_md"]


def test_mencoes_sem_link_e_linkar_todas(banco):
    alvo = _nova("Limites", "")
    f = _nova("Fonte", "", "# Fonte\n\nlimites aqui e Limites ali, mas [[Limites]] já é link")
    itens = TL.unlinked_mentions(alvo["id"])["items"]
    assert [len(i["mentions"]) for i in itens] == [2]
    ruim = TL.link_mention(alvo["id"], f["id"], "hash-velho", all_mentions=True)
    assert ruim["status"] == "error"                                                     # texto mudou: nada é alterado
    ok = TL.link_mention(alvo["id"], f["id"], T.get_note(f["id"])["note"]["content_hash"], all_mentions=True)
    assert ok["linked"] == 2 and TL.unlinked_mentions(alvo["id"])["items"] == []


def test_titulo_conduz_o_arquivo_so_quando_assenta_e_so_se_a_nota_segue(banco):
    n = _nova("Plano", "")
    n = _escrever(n, "# Plano de estudos\n\ntexto")
    assert n["path"] == "Plano.md"                                                      # salvar não renomeia
    r = T.sync_name(n["id"])
    assert r["renamed"] is True and r["note"]["path"] == "Plano de estudos.md"
    manual = T.update_note(n["id"], title="Nome escolhido à mão")["note"]
    assert manual["follow_title"] is False
    assert T.sync_name(n["id"])["renamed"] is False and T.get_note(n["id"])["note"]["path"] == "Nome escolhido à mão.md"


def test_sync_name_reescreve_links_de_quem_aponta(banco):
    n = _nova("Plano", "")
    f = _nova("Fonte", "", "# Fonte\n\n[[Plano]]")
    _escrever(n, "# Plano novo\n\nx")
    r = T.sync_name(n["id"])
    assert r["rewritten_links"] == 1
    assert "[[Plano novo]]" in T.get_note(f["id"])["note"]["body_md"]


def test_sync_people_e_chamado_e_falha_da_komi_nao_derruba_o_salvamento(banco, monkeypatch):
    chamadas = []
    monkeypatch.setattr("agents.komi.integration.sync_people", lambda cur, tipo, id_, ids: chamadas.append((tipo, id_, list(ids))) or {})
    n = _nova("Conversa", "")
    n = _escrever(n, "# Conversa\n\nFalei com @[Bia](komi:p1)")
    assert chamadas[-1] == ("kurisu_note", n["id"], ["p1"])
    assert T.get_note(n["id"])["note"]["people"] == [{"id": "p1", "name": "Bia"}]

    def quebra(*a, **k):
        raise RuntimeError("Komi fora do ar")
    monkeypatch.setattr("agents.komi.integration.sync_people", quebra)
    n = _escrever(n, "# Conversa\n\nFalei com @[Bia](komi:p1) de novo")
    assert "de novo" in T.get_note(n["id"])["note"]["body_md"]                           # a nota foi gravada mesmo assim


def test_nota_do_dia_e_idempotente_e_nao_segue_o_titulo(banco):
    a = TL.daily_note("2026-12-04")
    b = TL.daily_note("2026-12-04")
    assert a["created"] is True and b["created"] is False and a["note"]["id"] == b["note"]["id"]
    assert a["note"]["path"] == "Notas do dia/2026-12-04.md" and a["note"]["title"] == "04/12/2026"
    assert a["note"]["follow_title"] is False and TL.daily_note("quarta")["status"] == "error"


def test_modelos_semeiam_uma_vez_e_criar_a_partir_de_modelo_troca_variaveis(banco):
    nomes = [t["name"] for t in TL.list_templates()["items"]]
    assert {"Reunião", "Estudo", "Nota do dia"} <= set(nomes)
    modelo = next(t for t in TL.list_templates()["items"] if t["name"] == "Reunião")
    T.delete_note(modelo["id"])
    assert "Reunião" not in [t["name"] for t in TL.list_templates()["items"]]            # apagou, não volta
    estudo = T.create_note("Cálculo II", "", None, "web", "Estudo")["note"]
    assert estudo["body_md"].startswith("# Cálculo II") and "{{" not in estudo["body_md"]
    assert TL.save_as_template(estudo["id"], "Meu estudo")["note"]["path"] == "Modelos/Meu estudo.md"
    estudo_modelo = next(t for t in TL.list_templates()["items"] if t["name"] == "Estudo")
    texto = TL.render_template(estudo_modelo["id"], "Física")["text"]
    assert texto.startswith("# Física") and "{{" not in texto                            # variáveis trocadas
    assert TL.render_template(estudo["id"], "x")["status"] == "error"                    # nota comum não é modelo
    assert T.create_note("x", "", None, "web", "não existe")["status"] == "error"


def test_migracao_1_para_2_indexa_as_notas_antigas(banco):
    b = _nova("Alvo", "")
    a = _nova("Fonte", "", "# Fonte\n\n[[Alvo]] e [Matrix](akane:movie:3)")
    with T._cursor() as cur:                                                              # estado da fatia 1: nada indexado
        cur.execute("DELETE FROM kurisu_note_links")
        cur.execute("DELETE FROM kurisu_note_refs")
        cur.execute("UPDATE kurisu_notes SET link_key = '', follow_title = FALSE")
        cur.execute("DELETE FROM kurisu_meta WHERE key = 'schema_version'")
    schema.reset_for_tests()
    assert schema.ensure_schema(force=True) is True
    assert [i["note"]["id"] for i in TL.backlinks(b["id"])["items"]] == [a["id"]]
    assert T.get_note(b["id"])["note"]["follow_title"] is True
    with T._cursor() as cur:
        cur.execute("SELECT count(*) AS n FROM kurisu_note_refs")
        assert cur.fetchone()["n"] == 1


def test_migracao_para_8_recalcula_a_previa_sem_mexer_em_updated_at(banco):
    n = _nova("Tarefas", "", "# Tarefas\n\n- [x] comprar pão\n\n> [!NOTE] Lembrar do troco")
    with T._cursor() as cur:                                                              # prévia gravada pela regra antiga
        cur.execute("UPDATE kurisu_notes SET preview = '- [x] comprar pão' WHERE id = %s", (n["id"],))
        cur.execute("SELECT updated_at FROM kurisu_notes WHERE id = %s", (n["id"],))
        antes = cur.fetchone()["updated_at"]
        cur.execute("UPDATE kurisu_meta SET value = '7' WHERE key = 'schema_version'")
    schema.reset_for_tests()
    assert schema.ensure_schema(force=True) is True
    with T._cursor() as cur:
        cur.execute("SELECT preview, updated_at FROM kurisu_notes WHERE id = %s", (n["id"],))
        row = cur.fetchone()
    assert "[x]" not in row["preview"] and "[!NOTE]" not in row["preview"] and "comprar pão" in row["preview"]
    assert row["updated_at"] == antes                                                     # não conta como edição do usuário


def test_migracao_13_para_14_tira_marcadores_da_previa_e_mantem_o_texto(banco):
    corpo = "# Desenho\n\n## Text Elements\nNotas ^txNotas\n\n%%\n## Drawing\n```json\n{}\n```\n%%\n"
    n = _escrever(_nova("Desenho", ""), corpo)
    with T._cursor() as cur:                                                              # prévia gravada pela regra antiga
        cur.execute("UPDATE kurisu_notes SET preview = 'Notas ^txNotas %% %%' WHERE id = %s", (n["id"],))
        cur.execute("UPDATE kurisu_meta SET value = '13' WHERE key = 'schema_version'")
    schema.reset_for_tests()
    assert schema.ensure_schema(force=True) is True
    with T._cursor() as cur:
        cur.execute("SELECT preview, body_md FROM kurisu_notes WHERE id = %s", (n["id"],))
        row = cur.fetchone()
    assert row["preview"] == "Notas" and row["body_md"] == corpo


def test_apagar_de_vez_nota_com_pessoas_limpa_a_memoria(banco, monkeypatch):
    chamadas = []
    monkeypatch.setattr("agents.komi.integration.sync_people", lambda cur, tipo, id_, ids: chamadas.append(list(ids)) or {})
    n = _escrever(_nova("Conversa", ""), "# Conversa\n\n@[Bia](komi:p1)")
    T.delete_note(n["id"])
    assert T.purge_note(n["id"])["status"] == "ok" and chamadas[-1] == []
