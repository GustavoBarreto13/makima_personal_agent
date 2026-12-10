"""Spec 080 · fatia 1 — rede de segurança do SQL do Caderno SEM banco.

Roda cada tool de ``agents/kurisu/notes/tools.py`` contra um cursor FALSO (devolve uma linha genérica) para
exercitar o fluxo de controle e, em seguida, confere a sintaxe de TODA instrução SQL emitida com o parser
real do PostgreSQL (``pglast``). Não prova a lógica contra dados reais (isso é o ``test_kurisu_notes_db.py``,
que precisa de DATABASE_URL), mas pega erro de digitação em SQL antes do deploy.

    pytest tests/agents/test_kurisu_notes_sql.py -v
"""

import contextlib
import datetime as dt
import re

import pytest

pglast = pytest.importorskip("pglast")

from agents.kurisu.notes import entities as E, rules, tools as T, tools_links as TL  # noqa: E402

_NOW = dt.datetime(2026, 12, 3, tzinfo=dt.timezone.utc)
_ROW = dict(id="n1", path="A/B.md", folder="A", title="B", title_norm="b", preview="", pinned=False, word_count=1,
            created_at=_NOW, updated_at=_NOW, deleted_at=_NOW, body_md="# B\n\ntexto", content_hash="h0", frontmatter={},
            p="a/b.md", last=None, tag="x", note_id="n1", n=1, rank=0.1, source="web", notes=1, trash=0, last_source="web",
            link_key="b", has_people=False, follow_title=True, heading="", context="", target_text="B", kind="wikilink",
            source_id="n1", target_id="n1", value="1",
            agent="frieren", entity_type="book", entity_id="b1", direction="note_to_agent", ok=True, message="", position=1, space="work", words=0)


class _Cur:
    rowcount = 1

    def __init__(self, log):
        self.log = log

    def execute(self, sql, params=None):
        self.log.append(sql)

    def fetchone(self):
        return dict(_ROW)

    def fetchall(self):
        return [dict(_ROW)]


def _liga_sem_snapshot():
    """``link_note_to_item`` com o snapshot do agente trocado: a linha falsa não serve para as consultas da ponte (conferidas em test_kurisu_entities_db.py)."""
    original = E._entity_payload  # noqa: SLF001
    E._entity_payload = lambda cur, note_id: {}  # noqa: SLF001
    try:
        return E.link_note_to_item("n1", "frieren", "book", "b1")
    finally:
        E._entity_payload = original  # noqa: SLF001


@pytest.fixture()
def sql_log(monkeypatch):
    log: list[str] = []

    @contextlib.contextmanager
    def fake_cursor():
        yield _Cur(log)

    monkeypatch.setattr(T, "_cursor", fake_cursor)
    monkeypatch.setattr(TL, "_cursor", fake_cursor)
    monkeypatch.setattr(E.T, "_cursor", fake_cursor)
    monkeypatch.setattr(rules, "now_utc", lambda: _NOW)
    monkeypatch.setattr(T.psycopg2.extras, "execute_values", lambda cur, sql, rows: log.append(sql.replace("%s", "(%s)")))
    return log


def test_todo_sql_emitido_tem_sintaxe_valida(sql_log):
    chamadas = [
        lambda: T.create_note("Limites", "Faculdade"), lambda: T.get_note("n1"),
        lambda: T.list_notes("A", "t", "calc", True, True), lambda: T.list_notes(),
        lambda: T.list_notes(root=True), lambda: T.list_notes(root=True, space="personal"),
        lambda: T.update_note("n1", "# novo", "h0", title="Outro", pinned=True),
        lambda: T.update_note("n1", "# x", "hash-velho"),            # caminho do conflito
        lambda: T.move_note("n1", "Z", "Novo"), lambda: T.delete_note("n1"), lambda: T.list_trash(),
        lambda: T.restore_note("n1"), lambda: T.purge_note("n1"), lambda: T.list_versions("n1"),
        lambda: T.get_version("n1", "v1"), lambda: T.restore_version("n1", "v1", "h0"), lambda: T.prune_versions(),
        lambda: T.get_tree(), lambda: T.create_folder("X/Y"), lambda: T.rename_folder("A", "B"),
        lambda: T.delete_folder("A", True), lambda: T.search_notes("cálculo"), lambda: T.quick_find("li"),
        lambda: T.quick_find(""), lambda: T.home(),
        # fatia 7a: ordem de pastas/tags e espaço Trabalho/Pessoal
        lambda: T.get_tree("work"), lambda: T.list_notes("A", "t", "calc", False, False, 10, 0, "personal"),
        lambda: T.search_notes("cálculo", 5, "work"), lambda: T.quick_find("li", 5, "work"), lambda: T.quick_find("", 5, "personal"),
        lambda: T.home("work"), lambda: T.today_words(), lambda: T.set_tree_order("folder", "A", ["A/b", "A/c"]), lambda: T.set_tree_order("tag", "", ["x", "y"]),
        lambda: T.set_folder_space("A", "work"), lambda: T.set_folder_space("A", None), lambda: T.rename_folder("A", "Z/A"),
        # fatia 2
        lambda: T.sync_name("n1"), lambda: TL.backlinks("n1"), lambda: TL.unlinked_mentions("n1"),
        lambda: TL.link_mention("n1", "n2", "h0", 0, 1), lambda: TL.link_mention("n1", "n2", "h0", all_mentions=True),
        lambda: TL.suggest_notes("li"), lambda: TL.suggest_notes(""), lambda: TL.resolve_link("Pasta/Nota", "n1"),
        lambda: TL.daily_note("2026-12-04"), lambda: TL.list_templates(), lambda: TL.render_template("n1", "Minha nota"), lambda: TL.save_as_template("n1", "Meu modelo"),
        lambda: T.create_note("Reunião", "", None, "web", "Reunião"), lambda: {"n": TL.migrate_v2(_Cur(sql_log))},
        # fatia 3: o SQL que passa pela ponte da Frieren é conferido contra um Postgres de verdade (test_kurisu_entities_db.py)
        lambda: E.get_item_note("frieren", "book", "b1"), lambda: E.read_item_text("frieren", "book", "b1", "resenha"),
        # fatia 7c: ligar nota a item e menções do item
        lambda: E.item_mentions("frieren", "book", "b1"),
        lambda: _liga_sem_snapshot(),
    ]
    for chamar in chamadas:
        assert isinstance(chamar(), dict)
    assert len(sql_log) > 50
    for sql in sql_log:
        pglast.parse_sql(re.sub(r"%s", "$1", sql))


def test_schema_sql_tem_sintaxe_valida():
    from pathlib import Path

    sql = (Path(T.__file__).with_name("schema_pg.sql")).read_text(encoding="utf-8")
    assert len(pglast.parse_sql(sql)) >= 10


def test_migracao_v10_das_cores_tem_sql_valido():
    """Schema 9 → 10: reindexa só as notas com etiqueta de cor; todo SQL emitido passa no parser do Postgres."""
    from agents.kurisu.notes import schema

    log: list[str] = []

    class _CurMigra:
        def execute(self, sql, params=None):
            log.append(sql)

        def fetchone(self):
            return ("9",)  # a versão gravada no banco

        def fetchall(self):
            return [("n1", '# Plano <span style="color:#D44C47">x</span> #real')]

    schema._migrate(None, _CurMigra())  # noqa: SLF001
    assert any("kurisu_note_tags" in s for s in log)
    for sql in log:
        pglast.parse_sql(re.sub(r"%s", "$1", sql))


def test_gravar_texto_pela_web_registra_as_palavras_do_dia(sql_log):
    """Texto salvo pela web entra no diário de palavras e a resposta já traz o total de hoje; pelo Git, não."""
    r = T.update_note("n1", "# novo texto aqui", "h0")
    assert r["status"] == "ok" and r["today_words"] == 0
    assert any("kurisu_word_log" in s and "INSERT" in s for s in sql_log)
    sql_log.clear()
    r = T.update_note("n1", "# outro texto", "h0", source="git")
    assert "today_words" not in r
    assert not any("kurisu_word_log" in s for s in sql_log)


def test_dia_das_palavras_e_o_dia_local():
    """Às 01:30 UTC ainda é o dia anterior em São Paulo (UTC-3): a palavra escrita às 22:30 conta para "ontem"."""
    assert T._local_day(dt.datetime(2026, 12, 4, 1, 30, tzinfo=dt.timezone.utc)).isoformat() == "2026-12-03"  # noqa: SLF001
    assert T._local_day(dt.datetime(2026, 12, 4, 3, 30, tzinfo=dt.timezone.utc)).isoformat() == "2026-12-04"  # noqa: SLF001
