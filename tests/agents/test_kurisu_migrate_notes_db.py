"""Spec 080 · fatia 3 — scripts/migrate_kurisu_notes.py contra um PostgreSQL descartável (prévia, aplicar, reaplicar)."""

import os
import uuid

import pytest

from agents.db import get_conn
from agents.kurisu.notes import entities as E, schema
from scripts import migrate_kurisu_notes as M
from tests.agents.db_testing import banco_temporario

pytestmark = pytest.mark.skipif(not os.environ.get("DATABASE_URL"), reason="DATABASE_URL não definida")


def _livro(titulo, notes=None, bullet=None):
    bid = str(uuid.uuid4())
    with get_conn() as conn, conn.cursor() as cur:
        cur.execute("INSERT INTO books (id, title, status, notes) VALUES (%s, %s, 'lido', %s)", (bid, titulo, notes))
        if bullet:
            cur.execute("INSERT INTO book_bullets (id, book_id, content, color) VALUES (%s, %s, %s, 'rosa')", (str(uuid.uuid4()), bid, bullet))
    return bid


def test_previa_nao_grava_aplicar_cria_e_reaplicar_nao_muda(monkeypatch):
    # As tabelas dos agentes que têm ponte (o script itera todas); sem as do Caderno, que a prévia não pode criar.
    with banco_temporario("kurisu_migrate_pytest", [f"agents/{a}/schema_pg.sql" for a in ("frieren", "marin", "mai", "akane", "komi", "futaba")]):
        schema.reset_for_tests()
        a = _livro("Duna", "Ótimo")
        _livro("Com marcação", bullet="trecho")
        _livro("Sem texto")
        with get_conn() as conn, conn.cursor() as cur:
            cur.execute("SELECT to_regclass('public.kurisu_notes') IS NOT NULL")
            assert cur.fetchone()[0] is False

        previa = M.main(apply=False)["frieren/book"]
        assert previa == {"candidatos": 2, "ja_tem_nota": 0, "erros": [], "criaria": 2}
        with get_conn() as conn, conn.cursor() as cur:
            cur.execute("SELECT to_regclass('public.kurisu_notes') IS NOT NULL")
            assert cur.fetchone()[0] is False                      # a prévia não criou nem tabela

        feito = M.main(apply=True)["frieren/book"]
        assert feito["criadas"] == 2 and feito["erros"] == []
        assert E.get_item_note("frieren", "book", a)["note"]["path"] == "Livros/Duna.md"
        with get_conn() as conn, conn.cursor() as cur:
            cur.execute("SELECT notes FROM books WHERE id = %s", (a,))
            assert cur.fetchone()[0] == "Ótimo"                    # o que a Frieren guarda não mudou

        de_novo = M.main(apply=True)["frieren/book"]
        assert de_novo["criadas"] == 0 and de_novo["ja_tem_nota"] == 2
