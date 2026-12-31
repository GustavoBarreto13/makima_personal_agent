"""Registrar os pagamentos da fatura que vêm no arquivo importado (spec 092, US 9).

Pagar a fatura não é gasto: o dinheiro sai da conta e abate a dívida do cartão. Por isso o pagamento não passa por "Pra
conferir"; ele entra direto como transferência, a prévia avisa antes e o Desfazer da importação o tira.

Cada lado só entra quando é verdade:
  * **cartão**: só a parte que pagou compras que a Nami conhece. O pagamento de uma fatura de antes da Nami não abate nada,
    senão a dívida ficaria menor do que é;
  * **conta**: só se o saldo ainda não conta com ele. Pagamento de antes do início da conta, ou de antes de um ajuste de
    saldo, já está dentro do número que o dono informou.

Usage:
    resumo, ids = registrar_pagamentos(cur, linhas, (None, card_id), motivos)
"""

from __future__ import annotations

import re
import uuid
from collections import Counter
from datetime import date, timedelta
from decimal import Decimal
from typing import Any

from agents.nami.card_ledger import SOURCE_PARCELAMENTO, _invoice_dates, _invoice_key
from agents.nami.pareamento import JANELA_DIAS, casar_um_a_um
from agents.nami.tools import _norm
from agents.nami.tools_inbox import _NOMES_DO_BANCO, _e_do_banco
from agents.nami.tools_installments import parcela_date

# Marca do pagamento que nasceu de um arquivo. Ele pode ter um lado só.
SOURCE_PAGAMENTO = "importacao_fatura"
# Marca do lançamento que acerta o saldo da conta com o valor real informado pelo dono.
SOURCE_AJUSTE = "ajuste_saldo"
_ZERO = Decimal(0)
# Outros bancos que podem aparecer no extrato: "Pagamento fatura cartão Santander" não é do cartão do Itaú.
_OUTROS_BANCOS = re.compile(r"\b(santander|bradesco|inter|c6|caixa|picpay|neon|btg|xp|sicredi|sicoob|will|mercado pago)\b")


def _achar_cartao(cur: Any, origem: tuple, texto: str) -> dict | None:
    """Dizer de que cartão é o pagamento; None quando não dá para saber

    Na fatura, é o cartão dela. No extrato, vale o banco escrito na linha; sem ele, o único cartão ligado à conta.

    Args:
        cur: Cursor da transação aberta.
        origem: ``(account_id, card_id)`` do arquivo.
        texto: Descrição da linha.
    """
    cur.execute("SELECT id, name, account_id, closing_day, due_day FROM credit_cards WHERE status = 'ativo' ORDER BY id")
    cartoes = cur.fetchall()
    if origem[1]:
        return next((c for c in cartoes if c["id"] == origem[1]), None)
    norm = _norm(texto)
    if outro := _OUTROS_BANCOS.search(norm):
        servem = [c for c in cartoes if outro[0] in _norm(c["name"])]
    elif bancos := [b for b, padrao in _NOMES_DO_BANCO.items() if re.search(padrao, norm)]:
        servem = [c for c in cartoes if any(_e_do_banco(b, c["name"]) for b in bancos)]
    else:
        servem = [c for c in cartoes if c["account_id"] == origem[0]]
    return servem[0] if len(servem) == 1 else None


def _divida_ate(cur: Any, card_id: str, dia: date) -> Decimal:
    """Somar o que a Nami sabe que o cartão devia num dia, contando as compras que ainda esperam em "Pra conferir"

    As pendências contam porque a fatura passada pode ter sido importada e ainda não conferida.
    """
    cur.execute("SELECT COALESCE(SUM(CASE WHEN tipo = 'Despesa' THEN valor ELSE -valor END), 0) AS total FROM transactions "
                "WHERE card_id = %s AND deleted = FALSE AND data <= %s", (card_id, dia))
    total = Decimal(str(cur.fetchone()["total"]))
    cur.execute("SELECT kind, valor, installments, parcela_inicial, data FROM nami_inbox WHERE card_id = %s AND status = 'pending' "
                "AND valor IS NOT NULL AND kind IN ('gasto', 'estorno') AND data <= %s", (card_id, dia))
    for p in cur.fetchall():
        # De uma compra parcelada, só contam as parcelas que já tinham chegado naquele dia.
        chegaram = sum(parcela_date(p["data"], i) <= dia for i in range(p["installments"] - p["parcela_inicial"] + 1))
        parte = Decimal(str(p["valor"])) * chegaram / p["installments"]
        total += parte if p["kind"] == "gasto" else -parte
    return total


def _de_antes_da_nami(cur: Any, cartao: dict, pagamentos: list[dict], linhas: list[dict]) -> list[Decimal]:
    """Dizer, de cada pagamento, quanto pagou compras que a Nami não conhece

    Quando o arquivo traz o "Valor da fatura anterior", a conta é exata: o que falta para a Nami chegar nesse valor é
    desconhecido, e os primeiros pagamentos cobrem isso. Sem ele, vale o vencimento: pago até o dia de vencer, quitou a
    fatura fechada; depois disso, é adiantamento da fatura aberta.

    Args:
        cur: Cursor da transação aberta.
        cartao: Cartão, com os dias de fechamento e de vencimento.
        pagamentos: Pagamentos em ordem de data.
        linhas: Todas as linhas do arquivo.

    Returns:
        Um valor por pagamento, na mesma ordem.
    """
    fecha, vence = int(cartao["closing_day"] or 31), int(cartao["due_day"] or 10)

    def fechamento_antes(dia: date) -> tuple[date, date]:
        """Fechamento da última fatura já fechada no dia, e o vencimento dela."""
        aberta = _invoice_dates(_invoice_key(dia, fecha), fecha, vence)[0]
        _, fechou, venceu = _invoice_dates(_invoice_key(aberta - timedelta(days=1), fecha), fecha, vence)
        return fechou, venceu

    anterior = next((li["valor"] for li in linhas if li["motivo"] == "saldo" and li["valor"]), None)
    if anterior is None:
        partes = []
        for p in pagamentos:
            fechou, venceu = fechamento_antes(p["data"])
            conhecida = max(_divida_ate(cur, cartao["id"], fechou), _ZERO)
            partes.append(max(p["valor"] - conhecida, _ZERO) if p["data"] <= venceu else _ZERO)
        return partes
    fechou, _ = fechamento_antes(pagamentos[0]["data"])
    # O banco fecha um dia antes ou depois do combinado: o que está neste arquivo não era da fatura anterior.
    deste = sum((li["valor"] if li["kind"] == "gasto" else -li["valor"] for li in linhas if li["kind"] in ("gasto", "estorno") and li["data"] <= fechou), _ZERO)
    falta = max(anterior - max(_divida_ate(cur, cartao["id"], fechou) - deste, _ZERO), _ZERO)
    partes = []
    for p in pagamentos:
        partes.append(min(p["valor"], falta))
        falta -= partes[-1]
    return partes


def _ja_registrados(cur: Any, cartao: dict, conta_id: str | None, pagamentos: list[dict]) -> set[int]:
    """Achar os pagamentos que já estão na Nami, digitados ou trazidos por outro arquivo; cada um explica uma linha só"""
    dias = [p["data"] for p in pagamentos]
    # O valor pago é o do lado maior: o do cartão pode ser só a parte que a Nami conhece.
    cur.execute(
        "SELECT COALESCE(transfer_id, id) AS id, MIN(data) AS data, MAX(ABS(valor)) AS valor FROM transactions "
        "WHERE deleted = FALSE AND tipo = 'Transferencia' AND COALESCE(source, '') NOT IN (%s, %s) AND data BETWEEN %s AND %s "
        "GROUP BY COALESCE(transfer_id, id) HAVING bool_or(card_id = %s AND valor > 0) OR bool_and(account_id = %s AND source = %s)",
        (SOURCE_AJUSTE, SOURCE_PARCELAMENTO, min(dias) - timedelta(days=JANELA_DIAS), max(dias) + timedelta(days=JANELA_DIAS),
         cartao["id"], conta_id, SOURCE_PAGAMENTO))
    feitos = cur.fetchall()
    opcoes = {}
    for pos, p in enumerate(pagamentos):
        perto = [(abs((t["data"] - p["data"]).days), str(t["data"]), t["id"]) for t in feitos if Decimal(str(t["valor"])) == p["valor"]]
        if perto := [o for o in perto if o[0] <= JANELA_DIAS]:
            opcoes[pos] = perto
    return set(casar_um_a_um(opcoes))


def _saldo_ja_conta(cur: Any, conta: dict, dia: date) -> bool:
    """Dizer se o saldo informado pelo dono já descontava um pagamento feito nesse dia"""
    if conta["data_inicio"] and dia < conta["data_inicio"]:
        return True
    cur.execute("SELECT 1 FROM transactions WHERE account_id = %s AND deleted = FALSE AND source = %s AND data >= %s LIMIT 1", (conta["id"], SOURCE_AJUSTE, dia))
    return cur.fetchone() is not None


def registrar_pagamentos(cur: Any, linhas: list[dict], origem: tuple, motivos: Counter) -> tuple[dict, list[str]]:
    """Registrar os pagamentos da fatura que estão no arquivo

    Roda depois das compras, na mesma transação, para já saber o que o arquivo trouxe.

    Args:
        cur: Cursor da transação aberta, com a trava das entradas.
        linhas: Todas as linhas do arquivo.
        origem: ``(account_id, card_id)`` do arquivo.
        motivos: Contagem das linhas que ficaram de fora; é corrigida aqui.

    Returns:
        ``(resumo, transfer_ids)``. O resumo traz `quantos`, `total`, `conta` (de onde saiu, ou None) e `abateu` (quanto a
        dívida do cartão caiu).
    """
    resumo, ids = {"quantos": 0, "total": 0.0, "conta": None, "abateu": 0.0}, []
    por_cartao: dict[str, tuple[dict, list[dict]]] = {}
    # Ordem fixa: embaralhar o arquivo não pode mudar nada.
    for li in sorted((li for li in linhas if li["motivo"] == "fatura"), key=lambda li: (li["data"], li["valor"], li["ref"])):
        if cartao := _achar_cartao(cur, origem, li["merchant"] or ""):
            por_cartao.setdefault(cartao["id"], (cartao, []))[1].append(li)
    for cartao, pagamentos in por_cartao.values():
        # No extrato, o dinheiro saiu dele mesmo; na fatura, da conta ligada ao cartão.
        cur.execute("SELECT id, name, data_inicio FROM accounts WHERE id = %s AND status = 'ativo'", (origem[0] or cartao["account_id"],))
        conta = cur.fetchone()
        feitos = _ja_registrados(cur, cartao, conta and conta["id"], pagamentos)
        antigas = _de_antes_da_nami(cur, cartao, pagamentos, linhas)
        motivos["registrada"] += len(feitos)
        motivos["fatura"] -= len(feitos)
        for pos, p in enumerate(pagamentos):
            if pos in feitos:
                continue
            lados = []
            if conta and not _saldo_ja_conta(cur, conta, p["data"]):
                lados.append((f"Pagamento fatura — {cartao['name']}", -p["valor"], conta["name"], conta["id"], None))
            if (abate := (p["valor"] - antigas[pos]).quantize(Decimal("0.01"))) > 0:
                lados.append((f"Pagamento recebido — {cartao['name']}", abate, cartao["name"], None, cartao["id"]))
            if not lados:
                # Fatura antiga e saldo já certo: não há o que mudar, e a prévia diz isso.
                motivos["no_saldo"] += 1
                motivos["fatura"] -= 1
                continue
            transfer_id = str(uuid.uuid4())
            nota = "Veio de um arquivo importado." + (" Pagou, no todo ou em parte, uma fatura de antes da Nami." if antigas[pos] > 0 else "")
            for nome, valor, dono, account_id, card_id in lados:
                cur.execute(
                    "INSERT INTO transactions (id, name, valor, tipo, categoria, conta, account_id, card_id, data, source, notes, transfer_id, created_at, deleted) "
                    "VALUES (%s, %s, %s, 'Transferencia', 'Transferencia', %s, %s, %s, %s, %s, %s, %s, NOW(), FALSE)",
                    (str(uuid.uuid4()), nome, valor, dono, account_id, card_id, p["data"], SOURCE_PAGAMENTO, nota, transfer_id))
                if account_id:
                    resumo["conta"] = dono
                else:
                    resumo["abateu"] = round(resumo["abateu"] + float(valor), 2)
            ids.append(transfer_id)
            motivos["fatura"] -= 1
            resumo["quantos"] += 1
            resumo["total"] = round(resumo["total"] + float(p["valor"]), 2)
    return resumo, ids


def desfazer_pagamentos(cur: Any, ids: list[str]) -> None:
    """Tirar os pagamentos que uma importação registrou, com todos os lados deles"""
    cur.execute("UPDATE transactions SET deleted = TRUE, updated_at = NOW() WHERE transfer_id = ANY(%s) AND deleted = FALSE", (ids,))
