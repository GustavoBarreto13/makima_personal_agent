"""Tabela de pagamentos de recorrências (spec 092): qual vencimento cada pagamento quita.

Cada caso paga uma conta ou renda num momento diferente e confere sempre a mesma coisa: o pagamento quita exatamente um
ciclo, os pagamentos seguintes não repetem nem pulam mês, e o Desfazer, em qualquer ordem, volta ao estado exato.

Precisa de Postgres descartável em ``DATABASE_URL``. Execute com:
    pytest tests/agents/nami/test_ciclos_pg.py -v
"""

import os
from calendar import monthrange
from datetime import date, datetime, timedelta
from itertools import count

import pytest

from agents.db import run_dml, run_select
from agents.nami import schema, tools
from agents.nami import tools_inbox as inbox
from tests.agents.db_testing import banco_temporario

pytestmark = pytest.mark.skipif(not os.getenv("DATABASE_URL"), reason="precisa de Postgres descartável")
_numero = count(1)
# Mês do ciclo que está sendo pago: comum, virada de ano, antes de fevereiro, fevereiro e fevereiro bissexto.
MESES = [(2026, 11), (2026, 12), (2027, 1), (2027, 2), (2028, 2)]


@pytest.fixture(scope="module", autouse=True)
def _banco():
    with banco_temporario(f"nami_ciclos_pytest_{os.getpid()}", ["agents/komi/schema_pg.sql", "agents/nami/schema_pg.sql"]):
        schema.reset_for_tests()
        run_dml("INSERT INTO accounts (id, name, type, status) VALUES ('c', 'NuConta', 'corrente', 'ativo')")
        yield
    schema.reset_for_tests()


@pytest.fixture
def hoje(monkeypatch):
    # Cada caso começa sem lançamentos dos outros: todos usam R$ 100 e pareceriam repetidos entre si.
    for tabela in ("nami_inbox", "transactions", "nami_undo", "subscriptions"):
        run_dml(f"DELETE FROM {tabela}")

    def muda(dia):
        monkeypatch.setattr(tools, "_today_date", lambda: dia)
        monkeypatch.setattr(tools, "_today", lambda: dia.isoformat())
        monkeypatch.setattr(inbox, "_agora", lambda: datetime(dia.year, dia.month, dia.day, 12, tzinfo=tools._TZ))
        tools._invalidate_accounts_cache()
    monkeypatch.setattr(tools, "_touch_calendar", lambda: None)
    monkeypatch.setattr(inbox, "_touch_calendar", lambda: None)
    return muda


def no_mes(ano, mes, dia):
    """O dia pedido ou o último do mês; `mes` pode passar de 12."""
    ano, mes = ano + (mes - 1) // 12, (mes - 1) % 12 + 1
    return date(ano, mes, min(dia, monthrange(ano, mes)[1]))


def anda(vence, dia, ciclo, n=1):
    """O vencimento `n` ciclos depois: a conta feita à mão, sem usar o código testado."""
    return no_mes(vence.year, vence.month + n * (12 if ciclo == "anual" else 1), dia)


# (nome, próximo vencimento já é o seguinte?, dia do pagamento a partir de V e N, ciclo que deve ser quitado)
MOMENTOS = [
    ("adiantado", False, lambda v, n: v - timedelta(days=3), "V"),
    ("no dia", False, lambda v, n: v, "V"),
    ("um dia depois", False, lambda v, n: v + timedelta(days=1), "V"),
    ("fim do mês", False, lambda v, n: no_mes(v.year, v.month, 31), "V"),
    ("fim do mês menos 3", False, lambda v, n: max(v, no_mes(v.year, v.month, 31) - timedelta(days=3)), "V"),
    ("13 dias depois", False, lambda v, n: v + timedelta(days=13), "V"),
    ("começo do mês seguinte", False, lambda v, n: no_mes(v.year, v.month + 1, 2), "V"),
    ("fim do mês seguinte", False, lambda v, n: no_mes(v.year, v.month + 1, 28), "V"),
    ("dois meses depois", False, lambda v, n: no_mes(v.year, v.month + 2, 10), "V"),
    ("esquecida há 2 meses", False, lambda v, n: no_mes(v.year, v.month + 2, 28), "V"),
    ("esquecida há 3 meses", False, lambda v, n: no_mes(v.year, v.month + 3, 3), "V"),
    ("esquecida há 14 meses", False, lambda v, n: no_mes(v.year, v.month + 14, 20), "V"),
    ("começo: logo depois de vencer", True, lambda v, n: v + timedelta(days=1), "V"),
    ("começo: adiantado para o próximo", True, lambda v, n: n - timedelta(days=3), "N"),
    ("começo: no próximo", True, lambda v, n: n, "N"),
    ("começo: atrasado no próximo", True, lambda v, n: no_mes(n.year, n.month + 1, 2), "N"),
]


def devido(vence, pago_em, dia, ciclo):
    """O ciclo que um pagamento quita: o deste mês, se já venceu; antes disso, o mais perto entre ele e o anterior.

    Nunca volta mais de um mês. No empate, vale o anterior.
    """
    if ciclo == "anual":
        while anda(vence, dia, ciclo) <= pago_em:
            vence = anda(vence, dia, ciclo)
        return vence
    if pago_em <= no_mes(vence.year, vence.month, 31):
        return vence
    anterior, deste = no_mes(pago_em.year, pago_em.month - 1, dia), no_mes(pago_em.year, pago_em.month, dia)
    return deste if pago_em >= deste or (deste - pago_em) < (pago_em - anterior) else anterior


def _rodizio(nome, dia, ciclo, como):
    """Escolher mês e tipo de um caso com banco: cada momento passa pelos cinco meses, com gasto e com renda.

    O produto completo, com todos os meses, está em `test_regra_pura_em_todas_as_combinacoes`.
    """
    pos = [m[0] for m in MOMENTOS].index(nome) + [1, 5, 15, 30, 31].index(dia) + 2 * (como == "e_esse")
    return (*MESES[pos % 5], "renda" if (pos + (ciclo == "anual")) % 2 else "conta_fixa")


@pytest.mark.parametrize("ciclo", ["mensal", "anual"])
@pytest.mark.parametrize("dia", [1, 5, 15, 20, 30, 31])
@pytest.mark.parametrize("nome, ja_no_proximo, quando, alvo", MOMENTOS, ids=[m[0] for m in MOMENTOS])
def test_regra_pura_em_todas_as_combinacoes(nome, ja_no_proximo, quando, alvo, dia, ciclo):
    """Sem banco: todos os meses de 2027 e 2028, com o pagamento da vez e os três seguintes."""
    for mes in range(1, 25):
        v = no_mes(2027, mes, dia)
        n = anda(v, dia, ciclo)
        sub = {"id": "r", "ciclo": ciclo, "next_billing_day": dia, "next_billing": n if ja_no_proximo else v}
        quitados = set() if ja_no_proximo else {anda(v, dia, ciclo, -1).replace(day=1)}
        vistos, dia_pago = [], quando(v, n)
        for _ in range(4):
            pago, sub["next_billing"] = tools.ciclo_e_proximo(sub, dia_pago, {("r", q) for q in quitados}, quitados)
            assert pago.replace(day=1) not in quitados
            quitados = quitados | {pago.replace(day=1)}
            vistos.append(pago)
            dia_pago = sub["next_billing"]
        primeiro = devido(v if alvo == "V" else n, quando(v, n), dia, ciclo)
        assert vistos == [anda(primeiro, dia, ciclo, i) for i in range(4)], (v, dia_pago)


def cria(vence, dia, ciclo, kind, auto=False):
    id = f"r{next(_numero)}"
    run_dml("INSERT INTO subscriptions (id, name, valor, ciclo, next_billing, next_billing_day, kind, status, conta, account_id, auto_lancar) "
            "VALUES (%(i)s, %(i)s, 100, %(c)s, %(v)s, %(d)s, %(k)s, 'ativa', 'NuConta', 'c', %(a)s)",
            {"i": id, "c": ciclo, "v": vence, "d": dia, "k": kind, "a": auto})
    return id


def proximo(id):
    return run_select("SELECT next_billing FROM subscriptions WHERE id = %(i)s", {"i": id})[0]["next_billing"]


def quitados(id):
    return [t["subscription_due"] for t in run_select(
        "SELECT subscription_due FROM transactions WHERE deleted = FALSE AND subscription_id = %(i)s ORDER BY subscription_due", {"i": id})]


def paguei(id):
    r = tools.mark_subscription_paid(id, 100)
    assert r["status"] == "ok", r
    return lambda: tools.undo_subscription_payment(id, r["transaction_id"])


def e_esse(id, kind, respondeu_outro=False):
    titulo, texto = (("Pix recebido", "Você recebeu um Pix de R$ 100,00 de {}") if kind == "renda"
                     else ("Pix enviado", "Você enviou R$ 100,00 para {}"))
    item = inbox.receive_notification("com.nu.production", titulo, texto.format(f"{id} {next(_numero)}"))["id"]
    r = inbox.accept_inbox([item], [item] if respondeu_outro else None, {item: id})
    assert r["accepted"], (id, [(p["data"], p["maybe_duplicate_of"], p["maybe_recurrence"]) for p in r["needs_confirmation"]], r["failed"])

    def desfaz():
        assert inbox.restore_inbox(r["undo_ids"])["restored"]
        inbox.ignore_inbox([item])
    return desfaz


@pytest.mark.parametrize("como", ["paguei", "e_esse"])
@pytest.mark.parametrize("ciclo", ["mensal", "anual"])
@pytest.mark.parametrize("dia", [1, 5, 15, 30, 31])
@pytest.mark.parametrize("nome, ja_no_proximo, quando, alvo", MOMENTOS, ids=[m[0] for m in MOMENTOS])
def test_cada_pagamento_quita_um_ciclo_e_desfaz_igual(hoje, nome, ja_no_proximo, quando, alvo, dia, ciclo, como):
    for ano, mes, kind in [_rodizio(nome, dia, ciclo, como)]:
        v = no_mes(ano, mes, dia)
        n = anda(v, dia, ciclo)
        inicio, pago = n if ja_no_proximo else v, devido(v if alvo == "V" else n, quando(v, n), dia, ciclo)
        id, dia_pago = cria(inicio, dia, ciclo, kind), quando(v, n)
        pagar = (lambda de_novo=False: e_esse(id, kind, de_novo)) if como == "e_esse" else (lambda de_novo=False: paguei(id))

        def confere(esperados):
            """Só esses ciclos estão pagos, e o próximo é o primeiro ainda aberto."""
            livre = anda(pago, dia, ciclo) if pago in esperados else inicio
            while livre in esperados:
                livre = anda(livre, dia, ciclo)
            assert (quitados(id), proximo(id)) == (sorted(esperados), livre), (ano, mes, dia_pago)

        hoje(dia_pago)
        if not ja_no_proximo:
            # O ciclo anterior foi pago normalmente, para o caso começar em dia.
            antes = anda(v, dia, ciclo, -1)
            run_dml("INSERT INTO transactions (id, name, valor, tipo, categoria, conta, data, subscription_id, subscription_due) "
                    "VALUES (%(t)s, 'x', 100, %(tp)s, 'Moradia', 'x', %(d)s, %(i)s, %(d)s)",
                    {"t": f"{id}-antes", "tp": "Receita" if kind == "renda" else "Despesa", "d": antes, "i": id})
            base = [antes]
        else:
            base = []
        desfaz = {pago: pagar()}
        confere(base + [pago])
        # Os dois seguintes, cada um no seu dia: não repetem nem pulam.
        for _ in range(2):
            vence = proximo(id)
            hoje(vence)
            desfaz[vence] = paguei(id)
        ciclos = [pago, anda(pago, dia, ciclo), anda(pago, dia, ciclo, 2)]
        confere(base + ciclos)
        # Desfaz o primeiro e paga de novo: volta para o mesmo ciclo.
        hoje(dia_pago)
        desfaz[pago]()
        confere(base + ciclos[1:])
        # Com os meses vizinhos já pagos, a caixa pode perguntar se é o mesmo pagamento; aqui a resposta é "é outro".
        desfaz[pago] = pagar(True)
        confere(base + ciclos)
        # Desfaz tudo fora de ordem; repetir não muda nada.
        for pos, feito in enumerate((ciclos[1], ciclos[0], ciclos[2])):
            desfaz[feito]()
            confere(base + [ciclos[2]] * (pos < 2) + [ciclos[0]] * (pos < 1))
        assert proximo(id) == inicio


@pytest.mark.parametrize("ciclo", ["mensal", "anual"])
@pytest.mark.parametrize("dia", [1, 5, 15, 30, 31])
@pytest.mark.parametrize("nome, ja_no_proximo, quando, alvo", MOMENTOS, ids=[m[0] for m in MOMENTOS])
def test_pular_anda_no_maximo_um_ciclo(hoje, nome, ja_no_proximo, quando, alvo, dia, ciclo):
    for ano, mes, _ in [_rodizio(nome, dia, ciclo, "pular")]:
        v = no_mes(ano, mes, dia)
        n = anda(v, dia, ciclo)
        inicio = n if ja_no_proximo else v
        id = cria(inicio, dia, ciclo, "conta_fixa")
        hoje(quando(v, n))
        assert tools.skip_subscription_cycle(id)["status"] == "ok"
        assert proximo(id) == (inicio if ja_no_proximo and alvo == "V" else anda(devido(inicio, quando(v, n), dia, ciclo), dia, ciclo)), (ano, mes)


@pytest.mark.parametrize("dia", [1, 5, 15, 30, 31])
@pytest.mark.parametrize("atraso", [0, 27, 40])
def test_job_segue_depois_de_um_pagamento_sem_repetir_nem_pular(hoje, monkeypatch, dia, atraso):
    from scripts import process_recurring_charges as job
    run_dml("UPDATE subscriptions SET status = 'cancelada'")
    v = no_mes(2026, 12, dia)
    id = cria(v, dia, "mensal", "conta_fixa", auto=True)
    comeco = v + timedelta(days=atraso)
    hoje(comeco)
    paguei(id)
    for passo in range(0, 100, 3):           # o job roda por mais de três meses
        agora = comeco + timedelta(days=passo)
        hoje(agora)
        monkeypatch.setattr(job, "_today_date", lambda agora=agora: agora)
        assert job.process()["errors"] == 0
    pagos = quitados(id)
    primeiro = devido(v, comeco, dia, "mensal")
    assert pagos == [anda(primeiro, dia, "mensal", i) for i in range(len(pagos))] and len(pagos) >= 3
    assert proximo(id) == anda(pagos[-1], dia, "mensal") and proximo(id) > agora     # nada vencido ficou para trás


@pytest.mark.parametrize("dia", [1, 5, 15, 30, 31])
@pytest.mark.parametrize("atras", [2, 3, 14])
def test_job_nao_lanca_os_meses_esquecidos(hoje, monkeypatch, dia, atras):
    from scripts import process_recurring_charges as job
    id = cria(no_mes(2027, 3 - atras, dia) if atras < 3 else no_mes(2026, 15 - atras, dia), dia, "mensal", "conta_fixa", auto=True)
    for passo in range(0, 80):
        agora = date(2027, 3, 12) + timedelta(days=passo)
        hoje(agora)
        monkeypatch.setattr(job, "_today_date", lambda agora=agora: agora)
        r = job.process()
        assert r["errors"] == 0 and r["launched"] <= 1
    # Março (vencido no próprio mês ou ainda por vencer) em diante, um por mês, sem fevereiro nem antes.
    pagos = quitados(id)
    assert pagos == [no_mes(2027, 3 + i, dia) for i in range(len(pagos))] and len(pagos) >= 2


def test_job_nao_repete_mes_pago_quando_o_anterior_foi_desfeito(hoje, monkeypatch):
    from scripts import process_recurring_charges as job
    id = cria(date(2026, 12, 5), 5, "mensal", "conta_fixa", auto=True)
    hoje(date(2026, 12, 5))
    desfaz = paguei(id)
    hoje(date(2027, 1, 5))
    paguei(id)
    desfaz()
    monkeypatch.setattr(job, "_today_date", lambda: date(2027, 1, 20))
    assert job.process()["launched"] == 0 and quitados(id) == [date(2027, 1, 5)]


# Exemplos do dono: (dia fixo, próximo vencimento gravado, vencimentos já pagos, dia do pagamento, quitado, próximo depois)
EXEMPLOS = {
    "vence 20/12, pago 02/01": (20, "2026-12-20", ["2026-11-20"], "2027-01-02", "2026-12-20", "2027-01-20"),
    "vence dia 20, dezembro aberto, pago 15/01": (20, "2026-12-20", ["2026-11-20"], "2027-01-15", "2027-01-20", "2027-02-20"),
    "vence 01/12, pago 28/12": (1, "2026-12-01", ["2026-11-01"], "2026-12-28", "2026-12-01", "2027-01-01"),
    "vence 30/12, pago 02/01": (30, "2026-12-30", ["2026-11-30"], "2027-01-02", "2026-12-30", "2027-01-30"),
    "dia 5, dezembro pago, cai 30/12": (5, "2027-01-05", ["2026-12-05"], "2026-12-30", "2027-01-05", "2027-02-05"),
    "dia 5, outubro esquecido, pago 02/12": (5, "2026-10-05", ["2026-09-05"], "2026-12-02", "2026-12-05", "2027-01-05"),
    "empate fica com o anterior": (16, "2026-11-16", ["2026-10-16"], "2026-12-01", "2026-11-16", "2026-12-16"),
    "só o anterior em aberto, a 25 dias": (20, "2026-11-20", ["2026-12-20"], "2026-12-15", "2026-11-20", "2027-01-20"),
    "só o anterior em aberto, a 53 dias": (5, "2026-11-05", ["2026-12-05"], "2026-12-28", "2027-01-05", "2027-02-05"),
    # O próximo gravado já é janeiro (dezembro foi pulado ou é de antes do cadastro): dezembro não está em aberto.
    "dezembro pulado, janeiro adiantado": (20, "2027-01-20", [], "2027-01-02", "2027-01-20", "2027-02-20"),
}


@pytest.mark.parametrize("kind", ["conta_fixa", "renda"])
@pytest.mark.parametrize("como", ["paguei", "e_esse", "pular"])
@pytest.mark.parametrize("exemplo", EXEMPLOS)
def test_exemplos_do_dono(hoje, exemplo, como, kind):
    dia, gravado, ja_pagos, pago_em, quitado, depois = [
        [date.fromisoformat(x) for x in v] if isinstance(v, list) else date.fromisoformat(v) if isinstance(v, str) else v
        for v in EXEMPLOS[exemplo]]
    id = cria(gravado, dia, "mensal", kind)
    for vence in ja_pagos:
        run_dml("INSERT INTO transactions (id, name, valor, tipo, categoria, conta, data, subscription_id, subscription_due) "
                "VALUES (%(t)s, 'x', 100, %(tp)s, 'Moradia', 'x', %(d)s, %(i)s, %(d)s)",
                {"t": f"{id}-{vence}", "tp": "Receita" if kind == "renda" else "Despesa", "d": vence, "i": id})
    hoje(pago_em)
    if como == "pular":
        assert tools.skip_subscription_cycle(id)["status"] == "ok"
        assert (quitados(id), proximo(id)) == (ja_pagos, depois)
        return
    if como == "e_esse" and exemplo == "só o anterior em aberto, a 53 dias":
        # Nada em aberto perto da data: a caixa explica que já está em dia, em vez de adiantar janeiro sozinha.
        with pytest.raises(AssertionError, match="já está em dia"):
            e_esse(id, kind, True)
        assert (quitados(id), proximo(id)) == (ja_pagos, gravado)
        return
    desfaz = paguei(id) if como == "paguei" else e_esse(id, kind, True)
    assert (quitados(id), proximo(id)) == (sorted([*ja_pagos, quitado]), depois)
    # O mês da data só aparece como pago se foi ele mesmo o quitado (ou se já estava pago): o "livre" não pode crescer.
    deste_pago = pago_em.replace(day=1) in {v.replace(day=1) for v in [*ja_pagos, quitado]}
    situacao = next(i["cycle_status"] for i in tools.get_recurring_status()["items"] if i["id"] == id)
    assert (situacao == "paga") == deste_pago
    desfaz()
    assert (quitados(id), proximo(id)) == (ja_pagos, gravado)
