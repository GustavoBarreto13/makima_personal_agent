"""Spec 080 · espelho Git — escopo por pasta e pendentes (motor puro, sem banco)."""

from agents.kurisu.notes import git_scope as S
from agents.kurisu.rag_local.exporters import classificar_nota


def row(path, git_path="x", content="a", synced="a", deleted=None, id="1"):
    return {"id": id, "path": path, "git_path": git_path, "content_hash": content, "git_synced_hash": synced, "deleted_at": deleted}


def test_parse_ignora_vazios_barras_e_repeticoes():
    assert S.parse(" dev, /wiki_work/notes/ ,dev,, . ,/") == ("dev", "wiki_work/notes", ".")
    assert S.parse("") == () and S.parse(None) == ()


def test_in_scope_por_pasta_arquivo_e_raiz():
    assert S.in_scope("qualquer/coisa.md", ())
    inc = ("dev", "wiki_work/notes", ".", "index.md")
    assert S.in_scope("dev/x/y.md", inc) and S.in_scope("Wiki_Work/Notes/a.md", inc)
    assert S.in_scope("solto.md", inc) and S.in_scope("index.md", inc)
    assert not S.in_scope("wiki_work/docs/a.md", inc) and not S.in_scope("devx/a.md", ("dev",))
    assert not S.in_scope("pasta/solto.md", (".",))


def test_pasta_privada_nunca_sai_da_makima():
    # Vale até com o vault inteiro no espelho, e mesmo se alguém listar a pasta por engano.
    assert not S.in_scope("Privado/Exame.md", ()) and not S.in_scope("privado/a.md", ("Privado",))
    assert not S.local_items([row("Privado/Exame.md", None)], (), ())
    assert classificar_nota("Privado/Exame.md", "personal", False, ("Privado",), (), "Modelos") is None


def test_somente_leitura():
    assert S.is_readonly("raw/a.md", ("raw",)) and not S.is_readonly("wiki/a.md", ("raw",)) and not S.is_readonly("raw/a.md", ())


def test_nota_movida_para_fora_do_escopo_fica_quieta():
    assert S.row_in_scope(row("dev/a.md", "dev/a.md"), ("dev",))
    assert not S.row_in_scope(row("Livros/a.md", "dev/a.md"), ("dev",))
    assert not S.row_in_scope(row("dev/a.md", "wiki/a.md"), ("dev",))


def test_local_items_classifica_e_respeita_escopo_e_somente_leitura():
    rows = [
        row("a.md", None, id="nova"),
        row("b.md", "b.md", content="novo", synced="velho", id="mexida"),
        row("c2.md", "c.md", id="movida"),
        row("d.md", "d.md", deleted="ontem", id="lixeira"),
        row("e.md", None, deleted="ontem", id="lixeira-nunca-subiu"),
        row("f.md", "f.md", id="igual"),
        row("raw/g.md", "raw/g.md", content="x", synced="y", id="ro"),
        row("fora/h.md", None, id="fora"),
    ]
    got = {i["note_id"]: i["state"] for i in S.local_items(rows, ("a.md", "b.md", "c.md", "c2.md", "d.md", "e.md", "f.md", "raw"), ("raw",))}
    assert got == {"nova": "new", "mexida": "changed", "movida": "moved", "lixeira": "trashed"}


def test_note_sync_marca_a_lista():
    assert S.note_sync(row("a.md", "a.md"), (), ()) == "synced"
    assert S.note_sync(row("a.md", None), (), ()) == "pending"
    assert S.note_sync(row("a.md", "a.md", content="n", synced="v"), (), ()) == "pending"
    assert S.note_sync(row("a.md", "a.md"), ("dev",), ()) is None                                   # fora do escopo
    assert S.note_sync(row("raw/a.md", "raw/a.md", content="n", synced="v"), (), ("raw",)) is None   # somente leitura editada
    assert S.note_sync({"path": "a.md"}, (), ()) is None                                             # linha sem os campos do espelho
