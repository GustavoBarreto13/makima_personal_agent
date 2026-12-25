"""Desfazer o plano e as regras em qualquer ordem, comparando com refazer só o que ficou valendo (spec 092, FR-077).

A prova não depende de como o Desfazer foi escrito: depois de cada Desfazer, um mundo novo recebe só as ações vivas, na
ordem em que aconteceram, e os dois precisam mostrar os mesmos números. Só dados inventados.
"""

import os
import random
from datetime import date

import psycopg2.extras
import pytest

if not os.environ.get("DATABASE_URL"):
    pytest.skip("DATABASE_URL não definida: precisa de um banco descartável.", allow_module_level=True)

from agents.db import get_conn, run_dml, run_select  # noqa: E402
from agents.nami import (  # noqa: E402
    schema, tools, tools_accounts as contas, tools_credit_cards as cc, tools_debts as debts, tools_instructions as regras,
    tools_loans as loans, tools_personal_loans as ploans, tools_plan as plan, tools_tips as tips,
)
from tests.agents.db_testing import banco_temporario  # noqa: E402

TABELAS = ("accounts", "credit_cards", "transactions", "subscriptions", "loans", "personal_loans", "nami_undo", "nami_debt_plan",
           "nami_debt_plan_months", "nami_instructions", "nami_tips", "nami_tip_suggestions")
MES = "2026-12"


def _sql(*comandos: str) -> None:
    """Rodar comandos sem conferir ligação entre tabelas: a restauração apaga e recria em qualquer ordem"""
    with get_conn() as conn, conn.cursor() as cur:
        cur.execute("SET LOCAL session_replication_role = replica")
        for c in comandos:
            cur.execute(c)


def _restaurar() -> None:
    _sql(*(f"DELETE FROM {t}" for t in TABELAS), *(f"INSERT INTO {t} SELECT * FROM foto_{t}" for t in TABELAS))


@pytest.fixture(scope="module", autouse=True)
def _banco():
    with banco_temporario(f"nami_refazer_pytest_{os.getpid()}", ["agents/komi/schema_pg.sql", "agents/nami/schema_pg.sql"]):
        schema.reset_for_tests()
        yield
    schema.reset_for_tests()


@pytest.fixture(autouse=True)
def mundo(monkeypatch):
    """Renda, contas, um cartão e um empréstimo com dívida, sem plano; guarda a foto para poder voltar"""
    schema.ensure_schema(force=True)
    for mod in (tools, plan, cc, loans, ploans, debts, regras, tips):
        monkeypatch.setattr(mod, "_today_date", lambda: date(2026, 12, 15))
    _sql(*(f"DELETE FROM {t}" for t in TABELAS), "INSERT INTO nami_debt_plan (id) VALUES (1)")
    tools._invalidate_accounts_cache()
    tools._invalidate_cards_cache()
    contas.create_account(name="Banco", type="corrente", data_inicio="2026-01-01")
    for i, valor, kind in (("renda", 6000, "renda"), ("aluguel", 1500, "conta_fixa")):
        run_dml("INSERT INTO subscriptions (id, name, valor, ciclo, next_billing, next_billing_day, conta, categoria, kind, status) "
                "VALUES (%(i)s, %(i)s, %(v)s, 'mensal', '2026-12-28', 28, 'Banco', 'Moradia', %(k)s, 'ativa')", {"i": i, "v": valor, "k": kind})
    card = cc.register_credit_card(name="Roxo", account_name="Banco", limite=9000, taxa_juros_mensal=0.03, closing_day=6, due_day=13,
                                   current_debt=0)["id"]
    assert tools.create_transaction("Antiga", 6000, "Despesa", "Lazer", conta="Roxo", card_id=card, data="2026-08-10")["status"] == "ok"
    _sql(*(f"DROP TABLE IF EXISTS foto_{t}" for t in TABELAS), *(f"CREATE TABLE foto_{t} AS TABLE {t}" for t in TABELAS))
    return card


def _plano() -> dict:
    return {k: v for k, v in run_select("SELECT * FROM nami_debt_plan WHERE id = 1")[0].items() if k != "updated_at"}


def _estado() -> dict:
    """Tudo que o dono vê: o plano, o mês, as instruções, o livre e quanto deve"""
    p = _plano()
    modo = run_select("SELECT modo FROM nami_debt_plan_months WHERE month = %(m)s", {"m": MES})
    mes = plan.get_month_plan()
    return {
        **{k: (float(v) if k.endswith("mensal") or k in ("gasto_dia_a_dia", "divida_inicial_total") and v is not None else v)
           if v is not None else None for k, v in p.items()},
        "modo": modo[0]["modo"] if modo else "normal",
        "instrucoes": sorted((r["texto"], str(r["valor"])) for r in run_select("SELECT texto, valor FROM nami_instructions WHERE ativa")),
        "livre": mes["livre"], "pagamentos": run_select("SELECT count(*) AS n, COALESCE(sum(valor), 0) AS v FROM transactions "
                                                        "WHERE NOT deleted AND tipo = 'Transferencia'"),
    }


# ─── As ações, iguais no mundo de verdade e no refeito ───────────────────────

def _sugestao(valor: float, n: int) -> dict:
    """Aplicar uma sugestão da semana, com a dica dela"""
    run_dml("INSERT INTO nami_tips (id, source_ref, versao, fonte, texto) VALUES (%(i)s, %(i)s, 'v', 'Aula', 'Dica') ON CONFLICT DO NOTHING", {"i": f"t{n}"})
    run_dml("INSERT INTO nami_tip_suggestions (id, semana, source_ref, fonte, motivo, regra, valor) VALUES (%(i)s, DATE '2026-12-14' - 7 * %(n)s, "
            "%(i)s, 'Aula', 'Dica', 'folga', %(v)s)", {"i": f"t{n}", "n": n, "v": str(valor)})
    return tips.answer_tip_suggestion(f"t{n}", True)


def _trocar_folga(valor: float) -> dict:
    with get_conn() as conn, conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
        debts.mudar_regra_on_cursor(cur, "folga", float(valor), date(2026, 12, 15), origem="dica")
    return {"status": "ok"}


def _fazer(acao: tuple, card: str) -> dict:
    nome, *a = acao
    if nome == "plano":
        return debts.save_debt_plan(**a[0])
    if nome == "regra":
        return regras.save_instruction(*a)
    if nome == "tirar":
        return regras.remove_instruction(*a)
    if nome == "tirar_protegido":
        achado = run_select("SELECT id FROM nami_instructions WHERE ativa AND texto = %(t)s", {"t": a[0]})
        return regras.remove_instruction(achado[0]["id"]) if achado else {"status": "ok"}
    if nome == "sugestao":
        return _sugestao(*a)
    if nome == "pagar":
        return debts.pay_debt_plan_part("cartao", card, a[0])
    return debts.set_debt_plan_month_mode(a[0])


def _falta_pagar() -> float:
    """Quanto falta para quitar o cartão agora"""
    pago = run_select("SELECT COALESCE(sum(valor), 0) AS v FROM transactions WHERE NOT deleted AND card_id IS NOT NULL AND tipo = 'Transferencia'")
    return max(6000 - float(pago[0]["v"]), 0.0)


def _sortear(r: random.Random, n: int) -> tuple:
    return r.choice([
        lambda: ("plano", r.choice([
            {"ritmo": "equilibrado", "folga_mensal": 500, "gasto_dia_a_dia": 1000}, {"ritmo": "rapido"}, {}, {"ordem": "menor_primeiro"},
            {"ritmo": "personalizado", "extra_mensal": 700, "gasto_dia_a_dia": 900}, {"ritmo": "leve", "folga_mensal": 650}])),
        lambda: ("regra", "folga", "", r.choice([300, 800, 500])), lambda: ("regra", "gasto_dia_a_dia", "", r.choice([1100, 1000])),
        lambda: ("regra", "ritmo", r.choice(["leve", "rapido", "equilibrado"])), lambda: ("regra", "ordem", r.choice(["menor_primeiro", "mais_cara"])),
        lambda: ("regra", "gasto_protegido", r.choice(["Academia", "Curso"]), r.choice([700, 1200])),
        lambda: ("tirar", r.choice(["folga", "ritmo", "ordem", "gasto_dia_a_dia"])), lambda: ("tirar_protegido", "Academia"),
        lambda: ("sugestao", r.choice([400, 900]), n), lambda: ("pagar", r.choice([100, 250])), lambda: ("pagar", _falta_pagar()), lambda: ("modo", r.choice(["minimo", "normal"])),
    ])()


def _desfazer(acao: tuple, r: dict) -> dict:
    return (debts.undo_debt_action if acao[0] in ("plano", "pagar", "modo") else regras.undo_instruction)(r["undo_token"])


def _refazer(vivas: list[tuple], card: str) -> dict:
    """Mundo novo só com as ações vivas. Corte, começo e dívida inicial são os que o salvamento gravou no dia dele."""
    _restaurar()
    for acao, resposta in vivas:
        # Sugestão aceita é a troca da folga. Vai direto: a tela a recusaria aqui, porque o plano daquele dia pode ter saído.
        nova = _trocar_folga(acao[1]) if acao[0] == "sugestao" else _fazer(acao, card)
        assert nova["status"] == "ok", (acao, nova)
        if acao[0] == "plano":
            p = resposta["plano"]
            run_dml("UPDATE nami_debt_plan SET cartoes_congelados = %(c)s, started_at = %(s)s, divida_inicial_total = %(d)s WHERE id = 1",
                    {"c": psycopg2.extras.Json(p["cartoes_congelados"]), "s": p["started_at"], "d": p["divida_inicial_total"]})
    return _estado()


# Mais sorteios quando se quer insistir: NAMI_SORTEIOS=200 pytest ...
@pytest.mark.parametrize("semente", range(int(os.environ.get("NAMI_SORTEIOS", "16"))))
def test_sorteio_desfazer_em_qualquer_ordem_e_igual_a_refazer_so_o_que_vale(mundo, semente):
    """Agir e desfazer misturados, e no fim desfazer tudo: a cada Desfazer, igual a refazer só o que ficou"""
    r = random.Random(semente)
    comeco = _estado()
    vivas: list[tuple[tuple, dict]] = []
    vistos: list[tuple[list, dict]] = []

    def agir(acao: tuple) -> None:
        resposta = _fazer(acao, mundo)
        if resposta.get("undo_token"):   # recusada ou "já era assim" não é uma ação
            vivas.append((acao, resposta))

    def desfazer() -> None:
        alvo = r.choice(vivas)
        antes, resposta = _estado(), _desfazer(*alvo)
        if resposta["status"] == "error":
            # Voltaria um gasto protegido repetido: nada muda e o recibo continua valendo.
            assert resposta["code"] == "conflict" and _estado() == antes
            return
        vivas[:] = [x for x in vivas if x is not alvo]
        vistos.append((list(vivas), _estado()))
        assert _desfazer(*alvo)["status"] == "ok" and _estado() == vistos[-1][1]   # repetir não muda nada

    if semente % 2:   # metade começa sem plano, metade com
        agir(("plano", {"ritmo": "equilibrado", "folga_mensal": 500, "gasto_dia_a_dia": 1000}))
    for n in range(1, 13):
        desfazer() if vivas and r.random() < 0.35 else agir(_sortear(r, n))
    for _ in range(200):
        if not vivas:
            break
        desfazer()
    assert not vivas and len(vistos) >= 4 and _estado() == comeco
    for restantes, visto in vistos:
        assert visto == _refazer(restantes, mundo), [a for a, _ in restantes]


# ─── Os casos que a revisão achou ────────────────────────────────────────────

def test_os_casos_das_revisoes(mundo):
    """Os passos exatos que quebraram: o sorteio cobre a família, estes ficam como lembrança"""
    plano = {"ritmo": "equilibrado", "folga_mensal": 500, "gasto_dia_a_dia": 1000}
    comeco = _estado()
    p, f = debts.save_debt_plan(**plano), regras.save_instruction("folga", valor=800)
    debts.undo_debt_action(p["undo_token"])
    regras.undo_instruction(f["undo_token"])
    assert _estado() == comeco   # antes ficava ligado, com extra zero e sem recibo para desfazer
    debts.save_debt_plan(**plano)
    com_plano = _estado()
    for mudar in (lambda: regras.save_instruction("folga", valor=800), lambda: debts.save_debt_plan(ritmo="rapido")):
        g, n = regras.save_instruction("gasto_protegido", "Academia", 1200), mudar()
        regras.undo_instruction(g["undo_token"])
        debts.undo_debt_action(n["undo_token"])
        assert _estado() == com_plano   # antes o livre ganhava R$ 120 que não existiam
    # Revisão 2: a regra muda com a dívida quitada, e o pagamento é desfeito depois.
    pago = debts.pay_debt_plan_part("cartao", mundo, 6000)
    regras.save_instruction("folga", valor=800)
    debts.undo_debt_action(pago["undo_token"])
    assert float(_plano()["extra_mensal"]) == 1620   # ficava 1800, e o livre perdia R$ 180
    # Empréstimo quitado libera a parcela; desfeito o pagamento, ela volta a contar no que cabe.
    carro = loans.register_loan(name="Carro", tipo="veiculo", sistema_amortizacao="PRICE", valor_original=6000, taxa_juros_mensal=0.015,
                                num_parcelas=12, parcelas_pagas=11, valor_parcela=550, primeiro_vencimento="2026-01-20", conta="Banco")["id"]
    pago = debts.pay_debt_plan_part("emprestimo", carro, 550)
    regras.save_instruction("folga", valor=900)
    assert float(_plano()["extra_mensal"]) == 1560
    debts.undo_debt_action(pago["undo_token"])
    assert float(_plano()["extra_mensal"]) == 1230   # 60% de 6000 - 1500 - 1000 - 900 - 550; ficava 1560
    # O extra que o salvamento ignorou (ritmo pronto) não pode aparecer quando o personalizado volta.
    debts.save_debt_plan(ritmo="personalizado", extra_mensal=700)
    equilibrado = debts.save_debt_plan(ritmo="equilibrado")
    debts.save_debt_plan(extra_mensal=999)
    debts.undo_debt_action(equilibrado["undo_token"])
    assert (_plano()["ritmo"], float(_plano()["extra_mensal"])) == ("personalizado", 700)

# ─── Recibos gravados pela versão publicada (v0.84.1) ────────────────────────

def _envelhecer() -> None:
    """Deixar os recibos como a v0.84.1 gravava: só o "antes" """
    run_dml("UPDATE nami_undo SET payload = jsonb_build_object('antes', payload->'antes') WHERE action = 'debt_plan'")
    run_dml("UPDATE nami_undo SET payload = payload - 'modo' WHERE action = 'debt_month_mode'")


@pytest.mark.parametrize("ordem", [(0, 1, 2), (0, 2, 1), (1, 0, 2), (1, 2, 0), (2, 0, 1), (2, 1, 0)])
def test_recibos_da_versao_publicada_continuam_funcionando(mundo, ordem):
    comeco = _estado()
    fotos, tokens = [comeco], []
    for corpo in ({"ritmo": "leve", "folga_mensal": 500, "gasto_dia_a_dia": 1000}, {"ritmo": "rapido"}, {"ordem": "menor_primeiro", "folga_mensal": 700}):
        tokens.append(debts.save_debt_plan(**corpo)["undo_token"])
        fotos.append(_estado())
    modo = debts.set_debt_plan_month_mode("minimo")["undo_token"]
    _envelhecer()
    nova = regras.save_instruction("folga", valor=900)["undo_token"]   # já no formato novo, por cima dos antigos
    debts.undo_debt_action(modo)
    regras.undo_instruction(nova)
    assert _estado() == fotos[3]
    vivos = {0, 1, 2}
    for i in ordem:
        debts.undo_debt_action(tokens[i])
        vivos -= {i}
        # Recibo antigo só sabe o plano inteiro: vale o do último salvamento que ficou.
        assert _estado() == fotos[max(vivos) + 1 if vivos else 0]
