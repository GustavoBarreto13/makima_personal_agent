"""Testes do Conselho do Dia escrito pelo Hermes (spec 088, Fase 5).

Bloco puro: validação do texto (tamanho, cobrança, ações, memórias). Bloco com banco: preparar → salvar,
citação conferida pelo servidor, memórias que voltam no conselho seguinte e plano B intacto.

Como rodar:
    export DATABASE_URL="postgresql://postgres:test@127.0.0.1:55432/makima_test"
    pytest tests/agents/test_counsel_hermes.py -v
"""

import os

import pytest

from agents.kurisu import counsel_hermes as H

HAS_DB = bool(os.environ.get("DATABASE_URL"))
requires_db = pytest.mark.skipif(not HAS_DB, reason="DATABASE_URL não definida — integração pulada.")


# ── puro ────────────────────────────────────────────────────────────────────
def test_texto_bom_passa_e_limpa_acoes_e_memorias():
    """Texto sem culpa passa; ações ficam em no máximo 2 e memórias em no máximo 2."""
    erro, acoes, mems = H._validar(
        "Hoje foi um dia puxado, e tudo bem. [1]",
        [{"texto": "Beber água"}, {"texto": "Abrir a janela"}, {"texto": "terceira"}],
        ["Descansar antes das reuniões ajuda", "Caminhar de manhã costuma ajudar", "Uma terceira memória válida"],
    )
    assert erro is None and len(acoes) == 2 and len(mems) == 2


def test_texto_com_cobranca_e_recusado():
    """Palavras de cobrança/culpa fazem o servidor recusar (o Hermes reescreve)."""
    assert "cobrança" in H._validar("Você deveria ter feito isso.", [], [])[0]
    assert H._validar("Tudo bem.", [{"texto": "Você precisa agir já"}], [])[0] is not None


def test_texto_longo_demais_e_vazio_sao_recusados():
    """Mais de 480 palavras ou texto vazio não passam."""
    assert H._validar("palavra " * 500, [], [])[0] is not None
    assert H._validar("   ", [], [])[0] is not None


def test_memoria_ruim_e_descartada_sem_derrubar():
    """Memória curta demais, longa demais ou com culpa some em silêncio; o conselho segue."""
    erro, _, mems = H._validar("Ok.", [], ["curta", "x" * 300, "Isso é preguiça sua de novo", "Dormir cedo melhora a manhã"])
    assert erro is None and mems == ["Dormir cedo melhora a manhã"]


# ── banco ───────────────────────────────────────────────────────────────────
if HAS_DB:
    from agents.db import get_conn, run_select
    from agents.journal import tools as T
    from agents.kurisu import counsel as C
    from agents.kurisu import violet_ai as AI


@pytest.fixture()
def dia(monkeypatch):
    """Um dia com um bullet e o RAG trocado por um trecho falso."""
    T._ensure_tables()
    C._ensure_counsel_tables()
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("TRUNCATE journal_bullets, journal_pages RESTART IDENTITY CASCADE")
    monkeypatch.setattr(AI, "recuperar_amplo", lambda q, citadas=None: [{"fonte": "sono.md", "uri": "gs://sono.md", "texto": "dormir"}])
    pid = T.ensure_page("2026-10-03")["page"]["id"]
    T.upsert_bullet(pid, 0, "dormi às 3h de novo")
    return "2026-10-03"


@requires_db
def test_preparar_e_salvar_grava_no_mesmo_lugar_e_confere_citacao(dia):
    """O servidor decide a fonte de [N]: [1] vira a nota do trecho e [9] (inventada) some."""
    p = H.preparar_conselho(dia)
    assert p["status"] == "ok" and p["trechos"][0]["n"] == 1
    r = H.salvar_conselho(dia, "Dia curto. Dormir ajuda [1] [9].", [{"texto": "Deitar 10 min mais cedo", "motivo": "sono"}],
                          "Dia cansado.", ["Dormir cedo melhora a manhã"])
    assert r["status"] == "ok" and r["memorias_salvas"] == 1
    c = C.get_conselho(dia)
    assert c["sources"][0]["fonte"] == "sono.md" and "[9]" not in c["essay_md"]
    assert c["mirror"] == "Dia cansado."


@requires_db
def test_memoria_volta_no_proximo_preparo(dia):
    """A memória guardada num conselho aparece como contexto nos dias seguintes (e só dentro da Makima)."""
    H.preparar_conselho(dia)
    H.salvar_conselho(dia, "Ok. [1]", [], "x", ["Dormir cedo melhora a manhã"])
    pid = T.ensure_page("2026-10-04")["page"]["id"]
    T.upsert_bullet(pid, 0, "outro dia")
    assert "Dormir cedo melhora a manhã" in H.preparar_conselho("2026-10-04")["memorias"]


@requires_db
def test_salvar_recusa_cobranca_sem_gravar_e_dia_vazio_da_erro(dia):
    """Texto com cobrança não grava nada; dia sem escrita não tem o que preparar."""
    assert H.salvar_conselho(dia, "Você deveria dormir mais.")["status"] == "error"
    assert C.get_conselho(dia) is None
    assert H.preparar_conselho("2026-01-01")["status"] == "error"
