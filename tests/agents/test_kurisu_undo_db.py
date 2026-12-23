"""Spec 090 · §3.5 — Desfazer das operações de organização do Caderno, contra um PostgreSQL descartável.

Cada teste compara o "retrato" do Caderno (caminhos, textos, fixação, lixeira, pastas, ordem, espaço) antes da ação e
depois do Desfazer: os dois têm de ser iguais.

Como rodar:
    export DATABASE_URL="postgresql://postgres:test@127.0.0.1:55432/postgres"
    pytest tests/agents/test_kurisu_undo_db.py -v
"""

import os
import threading
from contextlib import contextmanager

import psycopg2.errors
import pytest

from agents.kurisu.notes import ai, schema, tools as T, tools_links as L, undo as U
from tests.agents.db_testing import banco_temporario

pytestmark = pytest.mark.skipif(not os.environ.get("DATABASE_URL"), reason="DATABASE_URL não definida")


@pytest.fixture()
def banco():
    with banco_temporario("kurisu_undo_pytest", ["agents/kurisu/notes/schema_pg.sql"]):
        schema.reset_for_tests()
        yield


def _nota(titulo, pasta="", corpo=None):
    r = T.create_note(titulo, pasta, corpo)
    assert r["status"] == "ok", r
    return r["note"]


def _ler(nota):
    return T.get_note(nota["id"])["note"]


def _retrato():
    """Tudo que o usuário enxerga da organização: serve para provar que o Desfazer voltou ao ponto de partida."""
    with T._cursor() as cur:
        cur.execute("SELECT id, path, folder, link_key, follow_title, pinned, body_md, deleted_at IS NOT NULL AS lixo FROM kurisu_notes ORDER BY id")
        notas = [dict(r) for r in cur.fetchall()]
        cur.execute("SELECT source_id, target_id, target_text FROM kurisu_note_links ORDER BY 1, 3")
        links = [dict(r) for r in cur.fetchall()]
        cur.execute("SELECT path FROM kurisu_folders ORDER BY path")
        pastas = [r["path"] for r in cur.fetchall()]
        cur.execute("SELECT path, position, space FROM kurisu_folder_prefs ORDER BY path")
        prefs = [dict(r) for r in cur.fetchall()]
        cur.execute("SELECT tag, position FROM kurisu_tag_prefs ORDER BY tag")
        return notas, links, pastas, prefs, [dict(r) for r in cur.fetchall()]


def _ok(r):
    assert r["status"] == "ok", r
    return r


def _ida_e_volta(acao):
    """Fazer, desfazer, refazer e desfazer de novo, conferindo o retrato em cada parada."""
    antes = _retrato()
    feito = _ok(acao())
    assert feito["undo_id"]
    depois = _retrato()
    assert depois != antes
    r = _ok(U.undo([feito["undo_id"]]))
    assert _retrato() == antes
    r = _ok(U.undo(r["redo_ids"]))
    assert _retrato() == depois
    _ok(U.undo(r["redo_ids"]))
    assert _retrato() == antes
    return feito


def _mundo():
    alvo = _nota("Limites", "Faculdade/Cálculo", "# Limites\n\ntexto #calculo/um")
    fonte = _nota("Resumo", "Faculdade", "# Resumo\n\nver [[limites]] e [[Cálculo/Limites|apelido]] e ![[Limites#Parte]]\n\n`[[Limites]]`")
    _nota("Solta", "", "# Solta\n\nfala de Limites aqui e de Limites ali #casa")
    T.create_folder("Faculdade/Vazia")
    T.create_folder("Livros")
    T.set_tree_order("folder", "", ["Livros", "Faculdade"])
    T.set_tree_order("folder", "Faculdade", ["Faculdade/Vazia", "Faculdade/Cálculo"])
    T.set_folder_space("Faculdade", "work")
    return alvo, fonte


# ── cada operação volta exatamente ao ponto de partida ──────────────────────────────────────────────────────

def test_mover_e_renomear_nota_voltam_com_os_links_como_foram_escritos(banco):
    alvo, _ = _mundo()
    _ida_e_volta(lambda: T.move_note(alvo["id"], folder="Livros", undo=True))
    _ida_e_volta(lambda: T.move_note(alvo["id"], title="Derivadas", undo=True))
    _ida_e_volta(lambda: T.update_note(alvo["id"], title="Integrais", undo=True))


def test_fixar_e_soltar(banco):
    alvo, _ = _mundo()
    _ida_e_volta(lambda: T.update_note(alvo["id"], pinned=True, undo=True))
    T.update_note(alvo["id"], pinned=True)
    _ida_e_volta(lambda: T.update_note(alvo["id"], pinned=False, undo=True))


def test_lixeira_ida_e_volta(banco):
    alvo, _ = _mundo()
    _ida_e_volta(lambda: T.delete_note(alvo["id"], undo=True))
    T.delete_note(alvo["id"])
    _ida_e_volta(lambda: T.restore_note(alvo["id"], undo=True))


@pytest.mark.parametrize("destino", ["Escola", "Livros/Faculdade", "Livros"])
def test_renomear_mover_e_juntar_pasta(banco, destino):
    _mundo()
    propria = _nota("Dom Casmurro", "Livros")
    _ida_e_volta(lambda: T.rename_folder("Faculdade", destino, undo=True))
    assert _ler(propria)["path"] == "Livros/Dom Casmurro.md"       # quem já morava no destino nunca é arrastado


def test_excluir_pasta_devolve_so_as_notas_dela_ordem_e_espaco(banco):
    alvo, _ = _mundo()
    antiga = _nota("Já estava na lixeira", "Faculdade")
    T.delete_note(antiga["id"])
    _ida_e_volta(lambda: T.delete_folder("Faculdade", confirm=True, undo=True))
    assert antiga["id"] in {n["id"] for n in T.list_trash()["items"]}


def test_criar_pasta_ordenar_e_espaco(banco):
    _mundo()
    _ida_e_volta(lambda: T.create_folder("Nova/Dentro", undo=True))
    _ida_e_volta(lambda: T.set_tree_order("folder", "", ["Faculdade", "Livros"], undo=True))
    _ida_e_volta(lambda: T.set_tree_order("tag", "", ["casa", "calculo"], undo=True))
    _ida_e_volta(lambda: T.set_folder_space("Faculdade", "personal", undo=True))
    _ida_e_volta(lambda: T.set_folder_space("Faculdade", None, undo=True))
    _ida_e_volta(lambda: T.set_folder_space("Livros", "work", undo=True))


def test_criar_nota_desfaz_para_a_lixeira(banco):
    r = _ok(T.create_note("Rascunho", "Ideias", undo=True))
    _ok(U.undo([r["undo_id"]]))
    assert T.list_notes()["items"] == [] and [n["id"] for n in T.list_trash()["items"]] == [r["note"]["id"]]


def test_modelo_e_nota_do_dia_tambem_se_desfazem(banco):
    alvo, _ = _mundo()
    for r in (L.save_as_template(alvo["id"], "Meu", undo=True), L.daily_note("2026-12-23", undo=True)):
        _ok(U.undo([_ok(r)["undo_id"]]))
        assert T.get_note(r["note"]["id"])["status"] == "error"
    L.daily_note("2026-12-23")
    assert L.daily_note("2026-12-23", undo=True)["undo_id"] is None     # já existia: não há o que desfazer


def test_linkar_uma_e_todas(banco):
    alvo, _ = _mundo()

    def linkar(**kw):
        g = next(i for i in L.unlinked_mentions(alvo["id"])["items"] if i["note"]["title"] == "Solta")
        return L.link_mention(alvo["id"], g["note"]["id"], g["note"]["content_hash"], undo=True, **kw)

    m = L.unlinked_mentions(alvo["id"])["items"][0]["mentions"][0]
    _ida_e_volta(lambda: linkar(start=m["start"], end=m["end"]))
    _ida_e_volta(lambda: linkar(all_mentions=True))


@pytest.mark.parametrize("acao, itens", [("summary", "Um resumo."), ("tags", ["nova"]), ("links", None)])
def test_aceitar_sugestao_da_ia(banco, acao, itens):
    alvo, fonte = _mundo()
    itens = itens or [fonte["id"]]
    _ida_e_volta(lambda: ai.accept(alvo["id"], acao, itens, base_hash=_ler(alvo)["content_hash"], undo=True))


def test_restaurar_versao(banco):
    alvo, _ = _mundo()
    T.update_note(alvo["id"], "# Limites\n\ntexto novo", _ler(alvo)["content_hash"])
    v = T.list_versions(alvo["id"])["items"][0]["id"]
    _ida_e_volta(lambda: T.restore_version(alvo["id"], v, _ler(alvo)["content_hash"], undo=True))


def test_nome_automatico_volta_e_para_de_seguir_o_titulo(banco):
    alvo, _ = _mundo()
    T.update_note(alvo["id"], "# Sequências\n\ntexto", _ler(alvo)["content_hash"])
    r = _ok(T.sync_name(alvo["id"], undo=True))
    assert r["renamed"]
    _ok(U.undo([r["undo_id"]]))
    n = _ler(alvo)
    assert n["path"].endswith("Limites.md") and n["follow_title"] is False
    assert T.sync_name(alvo["id"])["renamed"] is False                # senão a gravação seguinte renomearia de novo


# ── alteração concorrente nunca é sobrescrita ───────────────────────────────────────────────────────────────

def test_texto_escrito_depois_da_sugestao_continua(banco):
    alvo, _ = _mundo()
    r = _ok(ai.accept(alvo["id"], "summary", "Um resumo.", base_hash=alvo["content_hash"], undo=True))
    atual = _ler(alvo)
    T.update_note(alvo["id"], atual["body_md"].replace("texto", "texto MEU"), atual["content_hash"])
    _ok(U.undo([r["undo_id"]]))
    assert "texto MEU" in _ler(alvo)["body_md"] and "Um resumo." not in _ler(alvo)["body_md"]


def test_mesma_linha_mexida_depois_e_conflito_e_nada_muda(banco):
    alvo, _ = _mundo()
    r = _ok(ai.accept(alvo["id"], "summary", "Um resumo.", base_hash=alvo["content_hash"], undo=True))
    atual = _ler(alvo)
    T.update_note(alvo["id"], atual["body_md"].replace("Um resumo.", "Um resumo que eu corrigi."), atual["content_hash"])
    antes = _retrato()
    c = U.undo([r["undo_id"]])
    assert c["status"] == "conflict" and "versões" in c["message"]     # a saída vem escrita na mensagem
    assert _retrato() == antes
    assert [i["id"] for i in U.list_undo()["items"]] == [r["undo_id"]]  # a ação anterior continua disponível


def test_nota_criada_que_recebeu_texto_nao_e_removida(banco):
    r = _ok(T.create_note("Rascunho", undo=True))
    T.update_note(r["note"]["id"], "# Rascunho\n\nescrevi aqui", r["note"]["content_hash"])
    assert U.undo([r["undo_id"]])["status"] == "conflict"
    assert "escrevi aqui" in _ler(r["note"])["body_md"]


def test_pasta_criada_que_recebeu_nota_nao_some(banco):
    r = _ok(T.create_folder("Nova", undo=True))
    _nota("Dentro", "Nova")
    assert U.undo([r["undo_id"]])["status"] == "conflict"


def test_mover_volta_sem_perder_o_nome_novo_nem_o_texto_novo(banco):
    alvo, fonte = _mundo()
    r = _ok(T.move_note(alvo["id"], folder="Livros", undo=True))
    T.move_note(alvo["id"], title="Derivadas")
    f = _ler(fonte)
    T.update_note(fonte["id"], f["body_md"] + "\nlinha nova", f["content_hash"])
    _ok(U.undo([r["undo_id"]]))
    assert _ler(alvo)["path"] == "Faculdade/Cálculo/Derivadas.md"
    assert "linha nova" in _ler(fonte)["body_md"]
    assert alvo["id"] in {x["target_id"] for x in _retrato()[1] if x["source_id"] == fonte["id"]}


def test_caminho_ocupado_ganha_numero_em_vez_de_travar(banco):
    alvo, _ = _mundo()
    r = _ok(T.move_note(alvo["id"], folder="Livros", undo=True))
    outra = _nota("Limites", "Faculdade/Cálculo", "# Limites\n\noutra")
    d = _ok(U.undo([r["undo_id"]]))
    assert _ler(alvo)["path"] == "Faculdade/Cálculo/Limites (2).md" and _ler(outra)["path"] == "Faculdade/Cálculo/Limites.md"
    assert d["adjusted"] == [{"id": alvo["id"], "path": "Faculdade/Cálculo/Limites (2).md"}]


def test_nota_nova_na_pasta_renomeada_fica_onde_esta_e_no_mesmo_espaco(banco):
    _mundo()
    r = _ok(T.rename_folder("Faculdade", "Escola", undo=True))
    nova = _nota("Chegou depois", "Escola")
    _ok(U.undo([r["undo_id"]]))
    assert _ler(nova)["path"] == "Escola/Chegou depois.md"
    assert nova["id"] in {n["id"] for n in T.list_notes(space="work")["items"]}


def test_nota_excluida_de_vez_nao_impede_o_resto(banco):
    alvo, fonte = _mundo()
    r = _ok(T.delete_folder("Faculdade", confirm=True, undo=True))
    T.purge_note(alvo["id"])
    d = _ok(U.undo([r["undo_id"]]))
    assert d["skipped"] == 1 and _ler(fonte)["path"] == "Faculdade/Resumo.md"


def test_excluir_de_vez_apaga_tambem_o_texto_guardado_para_desfazer(banco):
    alvo, _ = _mundo()
    r = _ok(ai.accept(alvo["id"], "summary", "segredo", base_hash=alvo["content_hash"], undo=True))
    T.delete_note(alvo["id"])
    T.purge_note(alvo["id"])
    with T._cursor() as cur:
        cur.execute("SELECT count(*) AS n FROM kurisu_undo_texts")
        assert cur.fetchone()["n"] == 0
    assert U.undo([r["undo_id"]])["status"] in ("error", "conflict")


# ── ordens cruzadas, repetição e pedidos simultâneos ────────────────────────────────────────────────────────

def test_ordem_cruzada_diz_o_que_desfazer_primeiro(banco):
    _mundo()
    antes = _retrato()
    ordem = _ok(T.set_tree_order("folder", "", ["Faculdade", "Livros"], undo=True))["undo_id"]
    nome = _ok(T.rename_folder("Livros", "Biblioteca", undo=True))["undo_id"]
    c = U.undo([ordem])
    assert c["status"] == "conflict" and [b["id"] for b in c["blocked_by"]] == [nome]
    _ok(U.undo([nome]))
    _ok(U.undo([ordem]))
    assert _retrato() == antes


def test_varias_acoes_de_uma_vez_e_tudo_ou_nada(banco):
    alvo, _ = _mundo()
    antes = _retrato()
    a = _ok(T.create_folder("Trabalho", undo=True))["undo_id"]
    b = _ok(T.set_folder_space("Trabalho", "work", undo=True))["undo_id"]
    r = _ok(U.undo([a, b]))                                              # a ordem de envio não importa
    assert _retrato() == antes and len(r["redo_ids"]) == 2
    _ok(U.undo(r["redo_ids"]))
    pin = _ok(T.update_note(alvo["id"], pinned=True, undo=True))["undo_id"]
    cria = _ok(T.create_folder("Outra", undo=True))["undo_id"]
    _nota("x", "Outra")
    assert U.undo([pin, cria])["status"] == "conflict"
    assert _ler(alvo)["pinned"] is True


def test_resposta_perdida_repetir_nao_muda_nada(banco):
    alvo, _ = _mundo()
    r = _ok(T.move_note(alvo["id"], folder="Livros", undo=True))
    um = _ok(U.undo([r["undo_id"]]))
    antes = _retrato()
    dois = _ok(U.undo([r["undo_id"]]))
    assert dois["duplicate"] is True and dois["redo_ids"] == um["redo_ids"] and _retrato() == antes


def test_pedidos_simultaneos_desfazem_uma_vez_so(banco):
    alvo, _ = _mundo()
    antes = _retrato()
    r = _ok(T.rename_folder("Faculdade", "Livros", undo=True))
    saidas = []
    linhas = [threading.Thread(target=lambda: saidas.append(U.undo([r["undo_id"]]))) for _ in range(6)]
    [t.start() for t in linhas]
    [t.join() for t in linhas]
    assert [s["status"] for s in saidas] == ["ok"] * 6
    assert sorted(s["duplicate"] for s in saidas) == [False] + [True] * 5
    assert _retrato() == antes


def test_lista_sobrevive_a_recarga_sem_texto_de_nota(banco):
    alvo, _ = _mundo()
    pin = _ok(T.update_note(alvo["id"], pinned=True, undo=True))["undo_id"]
    mv = _ok(T.move_note(alvo["id"], folder="Livros", undo=True))["undo_id"]
    itens = U.list_undo()["items"]
    assert [i["id"] for i in itens] == [mv, pin]
    assert set(itens[0]) == {"id", "kind", "label", "redo", "created_at"} and "Limites" in itens[0]["label"]
    _ok(U.undo([mv]))
    assert [(i["id"] == pin, i["redo"]) for i in U.list_undo()["items"]] == [(False, True), (True, False)]


def test_sem_mudanca_nao_registra_e_sem_pedir_nada_muda_na_resposta(banco):
    alvo, _ = _mundo()
    assert T.update_note(alvo["id"], pinned=False, undo=True)["undo_id"] is None
    assert "undo_id" not in T.move_note(alvo["id"], folder="Livros")      # Git, Hermes e scripts seguem como antes
    assert U.list_undo()["items"] == []
    assert U.undo([999])["status"] == "error" and U.undo([])["status"] == "error"


def test_subir_pasta_de_mesmo_nome_nao_colide_consigo(banco):
    _nota("x", "A/B")
    _nota("x", "A/B/B")
    _ida_e_volta(lambda: T.rename_folder("A/B", "A", undo=True))


def test_palavras_do_dia_acompanham_o_desfazer(banco):
    alvo, _ = _mundo()
    r = _ok(ai.accept(alvo["id"], "summary", "um dois três", base_hash=alvo["content_hash"], undo=True))
    assert T.today_words()["words"] > 0
    _ok(U.undo([r["undo_id"]]))
    assert T.today_words()["words"] == 0


# ── tarefas criadas na Kaguya ao aceitar a sugestão ─────────────────────────────────────────────────────────

def test_tarefas_da_ia_vao_e_voltam_e_a_mexida_fica(banco, monkeypatch):
    from agents.kaguya import tools_tasks as K

    alvo, _ = _mundo()
    tarefas = {}

    def criar(title, due_date=None, description=None):
        tarefas[len(tarefas) + 1] = {"title": title, "due_date": due_date, "completed_at": None, "viva": True}
        return {"status": "ok", "id": len(tarefas)}

    def ler(task_id):
        t = tarefas[task_id]
        return {"status": "ok", "id": task_id, **t, "subtasks": []} if t["viva"] else {"status": "error", "message": "não encontrada"}

    monkeypatch.setattr(K, "create_task", criar)
    monkeypatch.setattr(K, "get_task", ler)
    monkeypatch.setattr(K, "delete_task", lambda i: tarefas[i].update(viva=False) or {"status": "ok"})
    monkeypatch.setattr(K, "restore_task", lambda i: tarefas[i].update(viva=True) or {"status": "ok"})
    r = _ok(ai.accept(alvo["id"], "tasks", [{"title": "Revisar limites", "due": ""}, {"title": "Fazer lista", "due": ""}], undo=True))
    d = _ok(U.undo([r["undo_id"]]))
    assert not any(t["viva"] for t in tarefas.values())
    d = _ok(U.undo(d["redo_ids"]))
    assert all(t["viva"] for t in tarefas.values())
    tarefas[1]["title"] = "Revisar limites e séries"                      # a pessoa editou: essa não sai
    d = _ok(U.undo(d["redo_ids"]))
    assert tarefas[1]["viva"] and not tarefas[2]["viva"] and d["skipped"] == 1


def test_qualquer_ordem_de_desfazer_chega_ao_comeco(banco):
    """Quatro ações que se cruzam, desfeitas nas 24 ordens; quando uma trava, segue-se o ``blocked_by`` da resposta."""
    from itertools import permutations

    alvo, fonte = _mundo()
    inicio = _retrato()

    def desfazer(i):
        r = U.undo([i])
        if r["status"] == "conflict":
            assert r["blocked_by"], r                                      # nunca um conflito sem saída
            for b in r["blocked_by"]:
                desfazer(b["id"])
            r = U.undo([i])
        _ok(r)

    for ordem in permutations(range(4)):
        ids = [_ok(a)["undo_id"] for a in (
            T.move_note(alvo["id"], folder="Livros", title="Derivadas", undo=True),
            T.rename_folder("Livros", "Biblioteca", undo=True),
            T.delete_note(fonte["id"], undo=True),
            T.delete_folder("Biblioteca", confirm=True, undo=True))]
        for k in ordem:
            desfazer(ids[k])
        assert _retrato() == inicio, ordem


def test_ida_e_volta_a_mao_pede_a_acao_mais_nova_primeiro(banco):
    """Mover A→B e depois B→A: a nota está onde começou, mas desfazer só a primeira deixaria a segunda sem sentido."""
    n = _ok(T.create_note("Limites", "A"))["note"]
    ida = _ok(T.move_note(n["id"], folder="B", undo=True))["undo_id"]
    volta = _ok(T.move_note(n["id"], folder="A", undo=True))["undo_id"]
    r = U.undo([ida])
    assert r["status"] == "conflict" and [b["id"] for b in r["blocked_by"]] == [volta]
    _ok(U.undo([volta]))
    _ok(U.undo([ida]))
    assert T.get_note(n["id"])["note"]["folder"] == "A"


def test_textos_vizinhos_apontam_a_acao_mais_nova(banco):
    """Duas sugestões da IA coladas uma na outra: tirar a de baixo primeiro é a saída, e a resposta diz qual é."""
    n = _ok(T.create_note("Limites", "", "# Limites\n\ntexto"))["note"]
    a = _ok(ai.accept(n["id"], "tags", ["calculo"], base_hash=n["content_hash"], undo=True))
    b = _ok(ai.accept(n["id"], "tags", ["provas"], base_hash=a["note"]["content_hash"], undo=True))
    r = U.undo([a["undo_id"]])
    if r["status"] == "conflict":
        assert [x["id"] for x in r["blocked_by"]] == [b["undo_id"]]
        _ok(U.undo([b["undo_id"]]))
        _ok(U.undo([a["undo_id"]]))
        assert T.get_note(n["id"])["note"]["body_md"] == n["body_md"]
    else:
        assert "#provas" in T.get_note(n["id"])["note"]["body_md"]


# ── regressões da revisão backend (A1, M1, M2 e baixos) ─────────────────────────────────────────────────────

def _fake_kaguya(monkeypatch):
    """Simula a Kaguya em memória para os testes de tarefas criadas pela IA."""
    from agents.kaguya import tools_tasks as K

    tarefas: dict[int, dict] = {}

    def criar(title, due_date=None, description=None):
        tid = len(tarefas) + 1
        tarefas[tid] = {"title": title, "due_date": due_date, "completed_at": None, "viva": True}
        return {"status": "ok", "id": tid}

    def ler(task_id):
        t = tarefas[task_id]
        return {"status": "ok", "id": task_id, **t, "subtasks": []} if t["viva"] else {"status": "error", "message": "não encontrada"}

    monkeypatch.setattr(K, "create_task", criar)
    monkeypatch.setattr(K, "get_task", ler)
    monkeypatch.setattr(K, "delete_task", lambda i: tarefas[i].update(viva=False) or {"status": "ok"})
    monkeypatch.setattr(K, "restore_task", lambda i: tarefas[i].update(viva=True) or {"status": "ok"})
    return tarefas


def test_lote_com_tarefas_da_ia_e_tudo_ou_nada(banco, monkeypatch):
    """A1: lote [criar nota com texto, tarefas da IA] bloqueia inteiro sem apagar a tarefa na Kaguya nem perder o Refazer."""
    tarefas = _fake_kaguya(monkeypatch)
    criada = _ok(T.create_note("Rascunho", undo=True))
    T.update_note(criada["note"]["id"], "# Rascunho\n\nescrevi aqui", criada["note"]["content_hash"])
    aceite = _ok(ai.accept(criada["note"]["id"], "tasks", [{"title": "Revisar rascunho", "due": ""}], undo=True))

    # Ação mais antiga (criação) bloqueia: a tarefa da Kaguya precisa continuar intacta.
    c = U.undo([criada["undo_id"], aceite["undo_id"]])
    assert c["status"] == "conflict"
    assert tarefas[1]["viva"] is True

    # Desfazer só as tarefas depois continua funcionando e devolve redo_ids válido.
    d = _ok(U.undo([aceite["undo_id"]]))
    assert tarefas[1]["viva"] is False and len(d["redo_ids"]) == 1
    refeito = _ok(U.undo(d["redo_ids"]))
    assert tarefas[1]["viva"] is True

    # Dois lotes de tarefas juntos: se a mais antiga estiver editada, a mais nova também não sai.
    aceite2 = _ok(ai.accept(criada["note"]["id"], "tasks", [{"title": "Segunda tarefa", "due": ""}], undo=True))
    tarefas[1]["title"] = "Editada na Kaguya"
    c2 = U.undo([refeito["redo_ids"][0], aceite2["undo_id"]])
    assert c2["status"] == "conflict"
    assert tarefas[1]["viva"] is True and tarefas[2]["viva"] is True


@pytest.mark.parametrize("origem", ["create_note", "save_as_template", "daily_note"])
def test_desfazer_refazer_de_criacao_protege_texto_escrito_depois(banco, origem):
    """M1: criar → desfazer → refazer → escrever → desfazer o Refazer devolve conflito e preserva o texto."""
    base = _nota("Base", "", "# Base\n\ncorpo")
    if origem == "create_note":
        r = _ok(T.create_note("Nova nota", "Ideias", undo=True))
    elif origem == "save_as_template":
        r = _ok(L.save_as_template(base["id"], "Modelo Novo", undo=True))
    else:
        r = _ok(L.daily_note("2026-12-23", undo=True))

    d1 = _ok(U.undo([r["undo_id"]]))
    refeito = _ok(U.undo(d1["redo_ids"]))
    atual = _ler(r["note"])
    T.update_note(atual["id"], atual["body_md"] + "\ntexto novo importante", atual["content_hash"])

    c = U.undo(refeito["redo_ids"])
    assert c["status"] == "conflict"
    assert "texto novo importante" in _ler(r["note"])["body_md"]


def test_notes_da_resposta_inclui_notas_com_links_reescritos(banco):
    """M2: toda nota cujo content_hash muda no undo (inclusive por reescrita de [[links]]) volta em ``notes``."""
    alvo, fonte = _mundo()
    mv = _ok(T.move_note(alvo["id"], title="Derivadas", undo=True))
    hash_antes_undo = _ler(fonte)["content_hash"]

    # Caso 1: volta letra por letra (_restore_rewrites).
    d1 = _ok(U.undo([mv["undo_id"]]))
    por_id = {n["id"]: n for n in d1["notes"]}
    assert fonte["id"] in por_id
    assert por_id[fonte["id"]]["content_hash"] == _ler(fonte)["content_hash"] != hash_antes_undo

    # Caso 2: a nota que citava foi editada depois (_rewrite_inbound).
    mv2 = _ok(T.move_note(alvo["id"], title="Integrais", undo=True))
    f = _ler(fonte)
    T.update_note(fonte["id"], f["body_md"] + "\nnota editada depois", f["content_hash"])
    hash_editada = _ler(fonte)["content_hash"]
    d2 = _ok(U.undo([mv2["undo_id"]]))
    por_id2 = {n["id"]: n for n in d2["notes"]}
    assert fonte["id"] in por_id2
    assert por_id2[fonte["id"]]["content_hash"] == _ler(fonte)["content_hash"] != hash_editada


def test_acao_vencida_acima_de_30_dias_e_recusada(banco):
    """B1: ação fora da janela de 30 dias ainda não podada devolve erro (HTTP 400), nunca desfaz."""
    alvo, _ = _mundo()
    pin = _ok(T.update_note(alvo["id"], pinned=True, undo=True))["undo_id"]
    with T._cursor() as cur:
        cur.execute("UPDATE kurisu_undo SET created_at = NOW() - INTERVAL '31 days' WHERE id = %s", (pin,))
    assert U.undo([pin])["status"] == "error"
    assert _ler(alvo)["pinned"] is True


def test_concorrencia_no_caminho_ao_desfazer_nao_estoura_500(banco, monkeypatch):
    """B2: criação concorrente no caminho original entre a checagem ``busy`` e o UPDATE é retentada e resolvida com `` (2)``."""
    alvo, _ = _mundo()
    mv = _ok(T.move_note(alvo["id"], folder="Livros", undo=True))
    original_set_paths = T._set_paths
    injetado = False

    def set_paths_com_corrida(cur, plan, now):
        nonlocal injetado
        if not injetado:
            injetado = True
            # Outra transação cria uma nota no mesmo caminho exatamente na janela de corrida.
            _nota("Limites", "Faculdade/Cálculo", "# Limites\n\nchegou no meio")
        return original_set_paths(cur, plan, now)

    monkeypatch.setattr(T, "_set_paths", set_paths_com_corrida)
    d = _ok(U.undo([mv["undo_id"]]))
    assert _ler(alvo)["path"] == "Faculdade/Cálculo/Limites (2).md"
    assert d["adjusted"] == [{"id": alvo["id"], "path": "Faculdade/Cálculo/Limites (2).md"}]


def test_excluir_de_vez_limpa_titulo_do_rotulo_de_mention_link(banco):
    """B3: purge_note remove o título da nota excluída dos rótulos de ``mention_link`` sem quebrar o Desfazer da nota fonte."""
    segredo = _nota("Segredo Confidencial", "", "# Segredo Confidencial\n\nprivado")
    fonte = _nota("Resumo", "", "# Resumo\n\ncita Segredo Confidencial aqui")
    r = _ok(L.link_mention(segredo["id"], fonte["id"], fonte["content_hash"], all_mentions=True, undo=True))
    T.delete_note(segredo["id"])
    T.purge_note(segredo["id"])

    itens = U.list_undo()["items"]
    assert all("Segredo Confidencial" not in it["label"] for it in itens)
    # A ação na nota fonte ainda pode ser desfeita.
    _ok(U.undo([r["undo_id"]]))
    assert "[[Segredo Confidencial]]" not in _ler(fonte)["body_md"]


def test_falha_ao_registrar_desfazer_de_tarefas_desfaz_criacao_na_kaguya(banco, monkeypatch):
    """B4: se salvar o registro de Desfazer falhar, as tarefas criadas na Kaguya são desmanchadas para não ficarem sem volta."""
    from agents.kurisu.notes import journal

    tarefas = _fake_kaguya(monkeypatch)
    alvo, _ = _mundo()
    monkeypatch.setattr(journal.Recorder, "save", lambda *a, **kw: (_ for _ in ()).throw(RuntimeError("falha no banco")))
    r = ai.accept(alvo["id"], "tasks", [{"title": "Tarefa 1", "due": ""}, {"title": "Tarefa 2", "due": ""}], undo=True)
    assert r["status"] == "error"
    assert not any(t["viva"] for t in tarefas.values())


# ── propriedades (painel da nota) ───────────────────────────────────────────────────────────────────────────

def _cabecalho(ordem, corpo="corpo\n", eol="\n"):
    return eol.join(["---", "tipo: guia", f"ordem: {ordem}", "---", corpo])


def _propriedade(nota, texto):
    atual = _ler(nota)
    return _ok(T.update_note(nota["id"], body_md=texto, base_hash=atual["content_hash"], undo=True, properties=True))


@pytest.mark.parametrize("eol", ["\n", "\r\n"])
def test_editar_propriedade_entra_na_lista_e_volta(banco, eol):
    nota = _nota("Guia", "", _cabecalho(4, eol=eol))
    feito = _ida_e_volta(lambda: _propriedade(nota, _cabecalho(5, eol=eol)))
    assert feito["undo_id"]
    item = _propriedade(nota, _cabecalho(6, eol=eol))["undo_id"]
    achado = next(i for i in U.list_undo()["items"] if i["id"] == item)
    assert (achado["kind"], achado["label"]) == ("note_properties", "Editar “ordem” em “Guia”")


def test_texto_digitado_na_mesma_gravacao_nao_volta_com_a_propriedade(banco):
    nota = _nota("Guia", "", _cabecalho(4))
    feito = _propriedade(nota, _cabecalho(5, "corpo\nescrito junto\n"))
    T.update_note(nota["id"], body_md=_cabecalho(5, "corpo\nescrito junto\ne depois\n"), base_hash=feito["note"]["content_hash"], undo=True)
    _ok(U.undo([feito["undo_id"]]))
    assert _ler(nota)["body_md"] == _cabecalho(4, "corpo\nescrito junto\ne depois\n")


def test_criar_e_remover_propriedade_dizem_o_que_fizeram(banco):
    nota = _nota("Guia", "", "corpo\n")
    criada = _propriedade(nota, "---\ntipo: guia\n---\ncorpo\n")
    removida = _propriedade(nota, "corpo\n")
    rotulos = {i["id"]: i["label"] for i in U.list_undo()["items"]}
    assert rotulos[criada["undo_id"]] == "Adicionar “tipo” em “Guia”"
    assert rotulos[removida["undo_id"]] == "Remover “tipo” em “Guia”"
    _ok(U.undo([criada["undo_id"], removida["undo_id"]]))
    assert _ler(nota)["body_md"] == "corpo\n"


def test_gravacao_sem_mudar_propriedade_nao_enche_a_lista(banco):
    nota = _nota("Guia", "", _cabecalho(4))
    antes = len(U.list_undo()["items"])
    assert _propriedade(nota, _cabecalho(4, "outro corpo\n"))["undo_id"] is None
    assert len(U.list_undo()["items"]) == antes


# ── pasta grande: o custo não pode crescer nota a nota ──────────────────────────────────────────────────────

def _pasta_ligada(total, por_caminho):
    """Notas em roda: cada uma cita a seguinte, e uma nota de fora cita todas."""
    def link(i):
        return f"[[{'Origem/' if por_caminho else ''}Nota {i % total}]]"
    for i in range(total):
        _nota(f"Nota {i}", "Origem", f"# Nota {i}\n\nver {link(i + 1)} #t{i}\n")
    _nota("Fora", "", "# Fora\n\n" + "\n".join(link(i) for i in range(total)))


@pytest.mark.parametrize("por_caminho", [False, True])
@pytest.mark.parametrize("acao", ["mover", "excluir"])
def test_pasta_grande_usa_o_mesmo_numero_de_consultas(banco, monkeypatch, por_caminho, acao):
    """O tempo varia com a máquina; o número de idas ao banco, não: com 40 notas tem de ser igual a com 5."""
    original = T._cursor
    consultas = []

    @contextmanager
    def contado():
        with original() as cur:
            class Contador(type(cur)):
                def execute(self, sql, params=None):
                    consultas.append(sql)
                    return super().execute(sql, params)
            with cur.connection.cursor(cursor_factory=Contador) as outro:
                yield outro

    def medir(total):
        _pasta_ligada(total, por_caminho)
        antes, contas = _retrato(), []
        monkeypatch.setattr(T, "_cursor", contado)

        def passo(fn):
            consultas.clear()
            r = _ok(fn())
            contas.append(len(consultas))
            return r
        r = passo(lambda: T.rename_folder("Origem", "Destino", undo=True) if acao == "mover" else T.delete_folder("Origem", confirm=True, undo=True))
        r = passo(lambda: U.undo([r["undo_id"]]))
        monkeypatch.setattr(T, "_cursor", original)
        assert _retrato() == antes
        monkeypatch.setattr(T, "_cursor", contado)
        passo(lambda: U.undo(r["redo_ids"]))
        monkeypatch.setattr(T, "_cursor", original)
        with T._cursor() as cur:
            cur.execute("TRUNCATE kurisu_notes, kurisu_folders, kurisu_folder_prefs, kurisu_undo CASCADE")
        return contas

    assert medir(5) == medir(40)


def test_nota_que_cita_varias_da_pasta_tem_todos_os_links_reescritos_numa_versao_so(banco):
    _pasta_ligada(6, por_caminho=True)
    fora = next(n for n in T.list_notes(root=True)["items"] if n["title"] == "Fora")
    r = _ok(T.rename_folder("Origem", "Destino", undo=True))
    assert (r["rewritten_links"], r["rewritten_notes"]) == (12, 7)      # 6 da roda + a de fora, que cita as 6
    # Antes só o primeiro link por caminho era reescrito; os outros ficavam apontando para a pasta antiga.
    assert "Origem/" not in _ler(fora)["body_md"] and _ler(fora)["body_md"].count("[[Destino/Nota ") == 6
    with T._cursor() as cur:
        cur.execute("SELECT count(*) AS n FROM kurisu_note_versions WHERE note_id = %s", (fora["id"],))
        assert cur.fetchone()["n"] == 1


# ── revisão 090-3: destino que já existia, nomes repetidos e deadlock ───────────────────────────────────────

@pytest.mark.parametrize("cadastrado", [False, True])
def test_mover_pasta_para_destino_que_ja_existia_nao_deixa_o_espaco_la(banco, cadastrado):
    _nota("x", "C")
    _ok(T.create_folder("D")) if cadastrado else _nota("y", "D")
    _ok(T.set_folder_space("C", "work"))
    _ida_e_volta(lambda: T.rename_folder("C", "D", undo=True))


def test_mover_pasta_com_subpasta_de_destino_ja_existente_volta_os_espacos(banco):
    _nota("x", "C/Sub")
    _nota("y", "D/Sub")
    _ok(T.set_folder_space("C", "work"))
    _ok(T.set_folder_space("C/Sub", "personal"))
    _ida_e_volta(lambda: T.rename_folder("C", "D", undo=True))


@pytest.mark.parametrize("destino", ["D", "Outra/D"])
def test_desfazer_mover_pasta_nao_reescreve_texto_que_a_ida_nao_mudou(banco, destino):
    # z é criada antes dos dois "w": o índice guarda z → w da raiz, mesmo depois de surgir A/w, mais perto.
    z = _nota("z", "A", "# z\n\nver [[w]]")
    _nota("w", "", "# w")
    _nota("w", "A", "# w")
    texto = _ler(z)["body_md"]
    r = _ok(T.rename_folder("A", destino, undo=True))
    assert _ler(z)["body_md"] == texto
    r = _ok(U.undo([r["undo_id"]]))
    assert _ler(z)["body_md"] == texto
    r = _ok(U.undo(r["redo_ids"]))           # refazer
    assert _ler(z)["body_md"] == texto
    _ok(U.undo(r["redo_ids"]))
    assert _ler(z)["body_md"] == texto


def test_ida_e_volta_juntando_em_pasta_existente_com_nomes_repetidos(banco):
    _nota("w", "B", "# w")
    _nota("w", "A", "# w")
    _nota("z", "A", "# z\n\nver [[w]] e [[A/w|este]] e [[B/w]]")
    _nota("outra", "D", "# outra\n\nver [[w]]")
    _ok(T.set_folder_space("A", "work"))
    _ida_e_volta(lambda: T.rename_folder("A", "D", undo=True))


def test_desfazer_mover_pasta_ainda_refaz_link_escrito_depois_da_acao(banco):
    z = _nota("z", "", "# z")
    _nota("w", "A", "# w")
    r = _ok(T.rename_folder("A", "D", undo=True))
    _ok(T.update_note(z["id"], body_md="# z\n\n[[D/w]]", base_hash=_ler(z)["content_hash"]))
    _ok(U.undo([r["undo_id"]]))
    assert _ler(z)["body_md"] == "# z\n\n[[A/w]]"


def _falha_por_deadlock(monkeypatch, nome, vezes):
    """Fazer a função ``nome`` das tools ser escolhida como vítima de deadlock nas primeiras ``vezes`` chamadas."""
    original, chamadas = getattr(T, nome), []

    def falha(*args, **kwargs):
        chamadas.append(1)
        if len(chamadas) <= vezes:
            raise psycopg2.errors.DeadlockDetected("teste")
        return original(*args, **kwargs)

    monkeypatch.setattr(T, nome, falha)


def test_mover_pasta_e_salvar_nota_tentam_de_novo_no_deadlock(banco, monkeypatch):
    n = _nota("x", "C")
    _falha_por_deadlock(monkeypatch, "_refresh_links", 1)
    _ok(T.rename_folder("C", "D", undo=True))
    _falha_por_deadlock(monkeypatch, "_index", 1)
    _ok(T.update_note(n["id"], body_md="# x\n\nnovo", base_hash=_ler(n)["content_hash"]))
    assert _ler(n)["path"] == "D/x.md" and _ler(n)["body_md"] == "# x\n\nnovo"


def test_deadlock_que_insiste_vira_mensagem_e_nada_muda(banco, monkeypatch):
    _nota("x", "C")
    antes = _retrato()
    _falha_por_deadlock(monkeypatch, "_refresh_links", 99)
    r = T.rename_folder("C", "D", undo=True)
    assert r["status"] == "error" and "de novo" in r["message"] and _retrato() == antes
