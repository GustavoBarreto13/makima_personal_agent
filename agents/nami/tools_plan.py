"""Plano do mês da Nami — "quanto ainda posso gastar" (spec 071).

A conta da tela inicial:

    livre = renda (recebida + que ainda vai entrar)
          − gasto já realizado (despesas até hoje, inclusive as no cartão)
          − o que já está agendado (parcelas com data futura no mês)
          − contas fixas e assinaturas ainda pendentes
          − o que foi separado para metas neste mês e o que elas pedem nesta semana (conta em ``tools_goals``)

Transferências e pagamento de fatura ficam de fora: são movimentação de dinheiro, não gasto.
Compra no cartão conta no dia da compra, então a fatura não é descontada de novo.
Estorno confirmado no cartão (`Receita` com `card_id`) devolve o valor ao "livre" sem virar renda.

Pendências da caixa "Pra conferir" já descontam (spec 092). No mês de um começo ou recomeço depois do dia 1 não dá para
saber o que já tinha saído, então a conta vira uma estimativa sobre a parte do mês que falta:

    livre = (renda mensal − contas fixas mensais) × dias desde o recomeço ÷ dias do mês
          + entradas avulsas − gastos avulsos desde então − pendentes

Usage:
    from agents.nami.tools_plan import get_month_plan
"""

from calendar import monthrange
from datetime import date, timedelta
import math

import psycopg2

from agents.db import run_select
from agents.nami.recomeco import antes_do_recomeco
from agents.nami.goal_math import dinheiro, repartir_reserva
from agents.nami.schema import sem_banco
from agents.nami.tools import (
    _cycle_due_date,
    _today_date,
    get_recurring_status,
    list_subscriptions,
    valores_esperados,
)

# "A pagar": contas e faturas que vencem nos próximos N dias (as atrasadas entram sempre)
A_PAGAR_DIAS = 10


def compute_plan(
    renda_recebida: float,
    renda_pendente: float,
    gasto: float,
    agendado: float,
    pendente: float,
    dias_restantes: int,
    inbox: float = 0.0,
    estorno: float = 0.0,
    reservado_metas_semana: float = 0.0,
    dividas_plano: float = 0.0,
    desconto_folha: float = 0.0,
    metas_antes: float = 0.0,
    metas_semana: float = 0.0,
    metas_saiu: float = 0.0,
) -> dict:
    """Aritmética do plano do mês — função pura, sem banco.

    Args:
        renda_recebida: entradas já lançadas no mês.
        renda_pendente: entradas recorrentes (ou agendadas) que ainda vão cair.
        gasto: despesas já realizadas no mês.
        agendado: despesas com data futura dentro do mês (parcelas).
        pendente: contas fixas/assinaturas e parcelas de empréstimo/pessoa ainda não pagas.
        dias_restantes: dias do mês que faltam, contando hoje (0 fora do mês corrente).
        inbox: gastos que chegaram do banco e ainda não foram conferidos.
        estorno: estornos confirmados no cartão no mês (voltam para o livre sem virar renda).
        reservado_metas_semana: o que as metas ainda pedem nesta semana; baixa o livre do mês e o da semana.
        dividas_plano: parte do mês reservada pelo plano de dívidas (cartão congelado e extras).
        desconto_folha: parcelas de empréstimo descontadas direto em folha (reduzem a renda).
        metas_antes: separado para metas neste mês, antes desta semana.
        metas_semana: separado para metas nesta semana, neste mês.
        metas_saiu: devolvido das metas ou usado em compra neste mês (positivo).

    Returns:
        Dicionário com ``renda_total``, ``a_sair``, ``livre`` (pode ser negativo),
        ``livre_por_dia`` (None fora do mês corrente), ``estourou``, ``barra`` (gasto / a_sair / livre),
        e os campos semanais da spec 092 (todos None fora do mês corrente): ``semanas_restantes``,
        ``reservado_metas_semana`` e ``livre_semana`` (no azul, ``max((base - metas_antes + metas_saiu) * min(7, dias) / dias -
        metas_semana - reservado_metas_semana, 0)``, com ``base`` = livre sem as metas, fechando com ``livre_por_dia``; a conta está no topo de ``goal_math``; no mês estourado, ``livre < 0``,
        devolve o próprio ``livre`` inteiro do mês sem dividir).
    """
    # Renda total líquida do mês = recebida + pendente − desconto em folha (estorno nunca entra aqui).
    renda_total = round(max(renda_recebida + renda_pendente - desconto_folha, 0.0), 2) + 0.0
    # Fora do mês corrente não existe "esta semana": só conta o que foi mesmo separado.
    reserva = max(reservado_metas_semana, 0.0) if dias_restantes > 0 else 0.0
    guardado_metas = round(metas_antes + metas_semana + reserva, 2) + 0.0
    # "A sair" = agendado (parcelas) + pendente (contas + empréstimos) + pendências + plano de dívidas.
    # Meta fica fora: dinheiro separado não vai sair, e o que volta de uma meta não paga conta nenhuma.
    a_sair = round(agendado + pendente + inbox + dividas_plano, 2) + 0.0
    # Estorno devolve dinheiro ao "livre" integralmente, mesmo se a compra veio de outro mês;
    # na barra, o gasto exibido não fica negativo.
    gasto_liquido = round(max(gasto - estorno, 0.0), 2) + 0.0
    # Arredonda e soma 0.0 antes de comparar: evita -0.0 de float virar `estourou = True` quando a sobra é zero.
    base = round(
        renda_recebida + renda_pendente - desconto_folha - gasto + estorno - agendado - pendente - inbox - dividas_plano,
        2,
    ) + 0.0
    livre = round(base - guardado_metas + metas_saiu, 2) + 0.0

    if dias_restantes > 0:
        # Semanas inteiras (teto) mantidas no contrato; o valor da semana usa dias reais
        # (`min(7, dias_restantes) / dias_restantes`) para fechar com `livre_por_dia` sem saltos.
        semanas_restantes: int | None = max(math.ceil(dias_restantes / 7), 1)
        reservado_metas: float | None = round(reserva, 2) + 0.0
        dias_na_semana = min(7, dias_restantes)
        if livre < 0:
            # Mês já estourado: devolve o excesso do mês inteiro, sem dividir pelas semanas.
            livre_semana: float | None = livre
            livre_por_dia: float | None = 0.0
        else:
            # Fração de 7 dias (ou os dias que faltam se < 7). O que é desta semana (separado e reserva) sai inteiro dela,
            # sem ser dividido: por isso tocar em "Separei" no valor sugerido não muda nada.
            # Piso 0 mantém coerência com `estourou = False` quando a reserva de metas passa do semanal.
            # A fração vira centavos antes das subtrações, com o mesmo arredondamento da reserva: as duas contas fecham.
            fatia = float(dinheiro(dinheiro(base - metas_antes + metas_saiu) * dias_na_semana / dias_restantes))
            disponivel_semana = max(round(fatia - metas_semana - reservado_metas, 2), 0.0)
            livre_semana = disponivel_semana + 0.0
            livre_por_dia = round(disponivel_semana / dias_na_semana, 2) + 0.0
    else:
        # Fora do mês corrente não há semana corrente nem orçamento diário.
        semanas_restantes = None
        reservado_metas = None
        livre_semana = None
        livre_por_dia = None

    return {
        "renda_total": renda_total,
        "a_sair": a_sair,
        "livre": livre,
        "livre_por_dia": livre_por_dia,
        "semanas_restantes": semanas_restantes,
        "reservado_metas_semana": reservado_metas,
        "livre_semana": livre_semana,
        "estourou": livre < 0,
        # renda_total + saiu = barra.gasto + barra.a_sair + guardado + livre
        "metas_mes": {"guardado": guardado_metas, "saiu": round(metas_saiu, 2) + 0.0},
        # Os 3 segmentos da barra da tela; nenhum segmento tem tamanho negativo.
        "barra": {
            "gasto": gasto_liquido,
            "a_sair": a_sair,
            "livre": round(max(livre, 0.0), 2) + 0.0,
        },
    }


def _expected_recurring(items: list[dict], year: int, month: int) -> tuple[float, float]:
    """(despesas, rendas) recorrentes esperadas num mês futuro — função pura.

    Mensais contam todo mês; anuais só no mês do `next_billing`. Usada só para meses que
    ainda não começaram (no mês corrente vale o status real de pago/pendente).
    """
    despesas = rendas = 0.0
    for it in items:
        # Anual só pesa no mês da próxima cobrança; mensal entra em todos os meses.
        if it["ciclo"] == "anual":
            nb = it.get("next_billing")
            if not nb or date.fromisoformat(nb).month != month:
                continue
        # Renda (salário) soma nas entradas; o resto (conta fixa, assinatura) nas saídas.
        if it.get("kind") == "renda":
            rendas += float(it["valor"])
        else:
            despesas += float(it["valor"])
    return despesas, rendas


def _a_pagar(
    recurring_items: list[dict],
    today: date,
    since: date | None = None,
    cartoes_no_plano: set[str] | None = None,
    faturas_fora_do_plano: dict[str, list[dict]] | None = None,
) -> list[dict]:
    """Contas fixas, assinaturas e faturas a pagar nos próximos dias; o que venceu antes de `since` fica fora.

    Cartões em ``cartoes_no_plano`` (congelados num plano de dívidas ativo) não listam aqui a
    fatura atrasada inteira — a parte combinada do mês entra por ``debt_plan_month_effect``. As faturas
    das compras feitas depois do congelamento (``faturas_fora_do_plano``) entram como conta normal.
    """
    # Limite da janela: só entra o que vence até essa data (atrasados entram sempre).
    horizonte = today + timedelta(days=A_PAGAR_DIAS)
    ignorados = cartoes_no_plano or set()
    fora_do_plano = faturas_fora_do_plano or {}
    out: list[dict] = []

    # 1) Contas fixas e assinaturas: ignora renda e o que já está pago/agendado.
    for it in recurring_items:
        if it.get("kind") == "renda" or it.get("cycle_status") not in ("pendente", "atrasada"):
            continue
        due = _cycle_due_date(it, today)
        # Sem data de vencimento, ou ainda longe e não atrasada: fora da lista.
        if due is None or (it["cycle_status"] != "atrasada" and due > horizonte):
            continue
        out.append({
            "kind": "conta" if it.get("kind") == "conta_fixa" else "assinatura",
            "id": it["id"], "name": it["name"], "valor": round(float(it["valor"]), 2),
            "due": due.isoformat(), "status": it["cycle_status"],
        })

    # 2) Faturas já fechadas e não pagas (a fatura aberta ainda não tem valor final)
    # Import dentro da função evita ciclo entre os módulos da Nami.
    from agents.nami.tools_credit_cards import get_card_invoices

    for card in run_select("SELECT id, name FROM credit_cards WHERE status = 'ativo' ORDER BY name"):
        if card["id"] in ignorados:
            # Cartão no plano: só as faturas das compras novas (a dívida congelada vem pela parte do mês).
            invoices = fora_do_plano.get(card["id"], [])
        else:
            res = get_card_invoices(card["id"], months=0)
            # Falha em um cartão não derruba a lista dos outros.
            if res.get("status") != "ok":
                continue
            invoices = res["invoices"]
        for inv in invoices:
            # Só fatura fechada/atrasada e com saldo a pagar.
            if inv["status"] not in ("fechada", "atrasada") or inv["restante"] <= 0:
                continue
            due = date.fromisoformat(inv["due"])
            if inv["status"] != "atrasada" and due > horizonte:
                continue
            out.append({
                "kind": "fatura", "id": card["id"], "name": f"Fatura {card['name']}",
                "valor": inv["restante"], "due": inv["due"],
                "status": "atrasada" if inv["status"] == "atrasada" else "pendente",
                "invoice": inv["id"],
            })

    # Depois de "Recomeçar de hoje", o que venceu antes não volta para cobrar (FR-022).
    out = [a for a in out if not antes_do_recomeco(date.fromisoformat(a["due"]), since)]
    # Mais urgente primeiro (a data ISO ordena como texto); nome desempata.
    return sorted(out, key=lambda x: (x["due"], x["name"]))


# Lançamento que quita um vencimento deste mês já está na parte mensal das contas fixas: não entra duas vezes. O que
# quita o mês vizinho entra inteiro, porque lá a conta já aparece como paga. Renda ligada nunca entra aqui: ou já está
# na parte mensal, ou é do mês vizinho.
_SO_AVULSOS = "AND (subscription_id IS NULL OR (tipo = 'Despesa' AND subscription_due NOT BETWEEN %(mes)s AND %(end)s))"


def filtro_do_mes(start: date, end: date, since: date | None) -> tuple[str, dict]:
    """Montar o filtro SQL dos lançamentos que contam num mês do plano.

    Existe num lugar só porque a reserva do plano de dívidas precisa saber exatamente quais compras já
    estão no gasto; com dois filtros, as duas contas poderiam discordar.

    Args:
        start: Primeiro dia do mês.
        end: Último dia do mês.
        since: Dia do "Recomeçar de hoje", só quando ele caiu neste mês depois do dia 1.

    Returns:
        ``(condição, parâmetros)`` para usar num ``WHERE`` sobre ``transactions``.
    """
    # Gasto conta no mês em que o dinheiro saiu. Renda cadastrada conta no mês do vencimento: o salário de janeiro que
    # caiu em 30/12 é dinheiro para janeiro.
    dia_no_plano = ("CASE WHEN tipo = 'Receita' AND subscription_id IS NOT NULL THEN COALESCE(subscription_due, data) "
                    "ELSE data END")
    filtro = f"{dia_no_plano} BETWEEN %(start)s AND %(end)s {_SO_AVULSOS if since else ''}"
    return filtro, {"start": since or start, "end": end, "mes": start}


def get_month_plan(month: str = "") -> dict:
    """Plano do mês: quanto da renda já foi, quanto ainda vai sair e quanto está livre.

    Args:
        month: Mês "AAAA-MM" (vazio = mês corrente, no fuso America/Sao_Paulo). Meses
            passados mostram o que aconteceu; meses futuros, o que já está comprometido.

    Returns:
        {"status": "ok", "month", "is_current", renda_recebida, renda_pendente, gasto,
        agendado, pendente, livre, livre_por_dia, livre_semana, semanas_restantes,
        reservado_metas_semana, dias_restantes, estourou, barra,
        saldo_contas, a_pagar: [...], top_categorias: [{categoria, total, pct}]}.
        `a_pagar`, `livre_por_dia`, `livre_semana`, `semanas_restantes` e
        `reservado_metas_semana` só existem para o mês corrente (fora dele, os numéricos vêm None).
        No mês estourado (`livre < 0`), `livre_semana` traz o próprio `livre` do mês inteiro,
        sem dividir pelas semanas restantes.
        Spec 092: inbox_pendente (já descontado), inbox_count, base ("mes" ou "estimativa"),
        tracking_since, needs_setup e loans_fora_do_livre (as parcelas de empréstimo ainda não
        entram na conta: avise), metas_separado_mes e metas_semana [{id, name, icon, valor}] (já descontados do livre) e
        metas_mes {guardado, saiu} (saiu = devolvido ou usado em compra, já somado ao livre).
    """
    # "Hoje" no fuso de São Paulo (helper da Nami), nunca date.today() do servidor.
    today = _today_date()
    # Mês informado como "AAAA-MM": valida o formato antes de qualquer consulta.
    if month:
        try:
            year, m = int(month[:4]), int(month[5:7])
            start = date(year, m, 1)
        except (ValueError, IndexError):
            return {"status": "error", "message": "month deve ser AAAA-MM"}
    else:
        year, m = today.year, today.month
        start = date(year, m, 1)
    # Último dia do mês (monthrange já considera meses de 28/29/30/31 dias).
    end = date(year, m, monthrange(year, m)[1])
    cur_key = (today.year, today.month)
    is_current = (year, m) == cur_key
    is_future = (year, m) > cur_key

    # Import aqui dentro evita ciclo entre os módulos da Nami.
    from agents.nami.tools_inbox import pending_effect
    from agents.nami.tools_setup import plan_state

    try:
        estado = plan_state()
        since = estado["tracking_since"]
        # Estimativa só no mês corrente e quando o recomeço não foi no dia 1 (aí o mês inteiro é conhecido).
        estimativa = bool(is_current and since and since.day > 1 and (since.year, since.month) == (year, m))
        filtro, periodo = filtro_do_mes(start, end, since if estimativa else None)
        # O mesmo recorte sem a regra do dia (a consulta do gasto por categoria já filtra pela data).
        inicio, so_avulsos = periodo["start"], _SO_AVULSOS if estimativa else ""

        # Uma única consulta com somas condicionais: renda/despesa já realizada (data <= hoje),
        # agendada (data futura) e estorno no cartão (Receita com card_id). Renda só conta em conta
        # (card_id nulo); estorno volta ao livre sem virar renda. Transferências ficam de fora.
        tot = run_select(
            f"""
            SELECT
              COALESCE(SUM(CASE WHEN tipo = 'Receita' AND card_id IS NULL AND data <= %(today)s THEN valor ELSE 0 END), 0) AS renda_recebida,
              COALESCE(SUM(CASE WHEN tipo = 'Receita' AND card_id IS NULL AND data >  %(today)s THEN valor ELSE 0 END), 0) AS renda_agendada,
              COALESCE(SUM(CASE WHEN tipo = 'Despesa' AND data <= %(today)s THEN valor ELSE 0 END), 0) AS gasto,
              COALESCE(SUM(CASE WHEN tipo = 'Despesa' AND data >  %(today)s THEN valor ELSE 0 END), 0) AS agendado,
              COALESCE(SUM(CASE WHEN tipo = 'Receita' AND card_id IS NOT NULL AND data <= %(today)s THEN valor ELSE 0 END), 0) AS estorno
              FROM transactions
             WHERE deleted = FALSE AND {filtro}
            """,
            {"today": today, **periodo},
        )[0]
        renda_recebida = float(tot["renda_recebida"])
        renda_pendente = float(tot["renda_agendada"])
        gasto = float(tot["gasto"])
        agendado = float(tot["agendado"])
        estorno = float(tot.get("estorno", 0))

        # Empréstimos, dívidas com pessoas agendadas e parte do plano de dívidas do mês (US 10).
        emprestimos_pendentes = 0.0
        desconto_folha = 0.0
        dividas_plano_mes = 0.0
        tem_divida_atrasada = False
        tem_parcela_divida_mes = False
        cartoes_no_plano: set[str] = set()
        faturas_fora_do_plano: dict[str, list[dict]] = {}
        a_pagar_dividas: list[dict] = []
        if estado.get("has_debts"):
            from agents.nami.tools_debts import debt_plan_month_effect

            efeito_dividas = debt_plan_month_effect(year, m, today, since if estimativa else None, estimativa, recomeco=since)
            emprestimos_pendentes = efeito_dividas["emprestimos_pendentes"]
            desconto_folha = efeito_dividas["desconto_folha"]
            dividas_plano_mes = efeito_dividas["dividas_plano_mes"]
            tem_divida_atrasada = efeito_dividas["tem_divida_atrasada"]
            tem_parcela_divida_mes = efeito_dividas["tem_parcela_divida_mes"]
            cartoes_no_plano = efeito_dividas.get("cartoes_no_plano") or set()
            faturas_fora_do_plano = efeito_dividas.get("faturas_fora_do_plano") or {}
            a_pagar_dividas = efeito_dividas["a_pagar"]

        pendente = 0.0
        a_pagar: list[dict] = []
        # Mês corrente: usa o status REAL (pago/pendente/atrasado) de cada recorrência.
        if is_current:
            status = get_recurring_status(status="ativa")
            if status.get("status") != "ok":
                return status
            if estimativa:
                # A parte da renda e das contas que cabe aos dias que faltam desde o recomeço.
                fator = ((end - since).days + 1) / end.day
                renda_mensal = sum(float(it["valor"]) / (1 if it["ciclo"] == "mensal" else 12)
                                   for it in status["items"] if it.get("kind") == "renda")
                pendente = float(status["custo_fixo_mensal"]) * fator
                renda_pendente += renda_mensal * fator
            for it in [] if estimativa else status["items"]:
                if it["cycle_status"] in ("pendente", "atrasada") and it.get("kind") != "renda":
                    pendente += float(it["valor"])
            if not estimativa:
                renda_pendente += float(status.get("renda_pendente", 0))
            a_pagar = _a_pagar(
                status["items"], today, since,
                cartoes_no_plano=cartoes_no_plano, faturas_fora_do_plano=faturas_fora_do_plano,
            )
            if a_pagar_dividas:
                a_pagar = sorted([*a_pagar, *a_pagar_dividas], key=lambda x: (x["due"], x["name"]))
        # Mês futuro: ainda não há status; estima pelas recorrências ativas.
        elif is_future:
            subs = list_subscriptions(status="ativa")
            if subs.get("status") != "ok":
                return subs
            # Conta que já foi paga adiantado não é esperada de novo.
            pagas = {r["subscription_id"] for r in run_select(
                "SELECT subscription_id FROM transactions WHERE deleted = FALSE AND subscription_id IS NOT NULL "
                "AND subscription_due BETWEEN %(start)s AND %(end)s", {"start": start, "end": end})}
            # Conta que já chegou com o valor do mês que vem vale esse valor (spec 092, FR-019).
            esperados = valores_esperados(start)
            desp, rend = _expected_recurring([{**s, "valor": esperados.get(s["id"], s["valor"])}
                                              for s in subs["subscriptions"] if s["id"] not in pagas], year, m)
            pendente, renda_pendente = pendente + desp, renda_pendente + rend

        # Conta o dia de hoje (+1); só faz sentido no mês corrente.
        dias_restantes = (end - today).days + 1 if is_current else 0
        inbox = 0.0
        if estado["inbox_count"]:
            # Uma conta ou parcela de empréstimo que chegou do banco sai de "a pagar" e pesa só na pendência: nunca conta duas vezes.
            efeito = pending_effect(year, m, since if estimativa else None)
            inbox = efeito["inbox"]
            pendente = max(pendente - efeito["pendente"], 0.0)
            emprestimos_pendentes = max(emprestimos_pendentes - efeito.get("loan_pendente", 0.0), 0.0)
            renda_pendente += efeito["renda"]
        pendente = round(pendente + emprestimos_pendentes, 2)
        conta = {
            "renda_recebida": renda_recebida, "renda_pendente": renda_pendente, "gasto": gasto, "agendado": agendado,
            "pendente": pendente, "dias_restantes": dias_restantes, "inbox": inbox, "estorno": estorno,
            "dividas_plano": dividas_plano_mes, "desconto_folha": desconto_folha,
        }
        # Metas (US 5): primeiro o livre sem elas, depois quanto dele a semana pode reservar.
        from agents.nami.tools_goals import goals_month_effect

        efeito_metas = goals_month_effect(year, m, today, since if estimativa else None)
        reservas = repartir_reserva(
            dinheiro(compute_plan(**conta)["livre"]), efeito_metas["antes"] - efeito_metas["saiu"], efeito_metas["semana"],
            dias_restantes, efeito_metas["pedidos"],
        )
        plan = compute_plan(
            **conta,
            reservado_metas_semana=float(sum(reservas.values())),
            metas_antes=float(efeito_metas["antes"]),
            metas_semana=float(efeito_metas["semana"]),
            metas_saiu=float(efeito_metas["saiu"]),
        )

        # Top 5 categorias de gasto já realizado, com a participação de cada uma (%).
        cats = run_select(
            f"""
            SELECT categoria, SUM(valor) AS total
              FROM transactions
             WHERE deleted = FALSE AND tipo = 'Despesa'
               AND data BETWEEN %(start)s AND %(end)s AND data <= %(today)s {so_avulsos}
             GROUP BY categoria ORDER BY total DESC LIMIT 5
            """,
            {"start": inicio, "end": end, "today": today, "mes": start},
        )
        top = [
            {"categoria": c["categoria"], "total": round(float(c["total"]), 2),
             "pct": round(float(c["total"]) / gasto * 100, 1) if gasto > 0 else 0.0}
            for c in cats
        ]

        # Saldo das contas é informação extra: se falhar, o plano segue sem ele.
        saldo_contas = None
        try:
            from agents.nami.tools_accounts import get_accounts_overview
            ov = get_accounts_overview()
            saldo_contas = ov["saldo_total"] if ov.get("status") == "ok" else None
        except Exception:
            pass  # o plano não depende do saldo — falha isolada

        return {
            "status": "ok",
            "month": f"{year}-{m:02d}",
            "is_current": is_current,
            "renda_recebida": round(renda_recebida, 2),
            "renda_pendente": round(renda_pendente, 2),
            "gasto": round(max(gasto - estorno, 0.0), 2),
            "agendado": round(agendado, 2),
            "pendente": round(pendente, 2),
            "dias_restantes": dias_restantes,
            **plan,
            "saldo_contas": saldo_contas,
            "a_pagar": a_pagar,
            "top_categorias": top,
            "inbox_pendente": inbox,
            "inbox_count": estado["inbox_count"],
            "base": "estimativa" if estimativa else "mes",
            "tracking_since": since.isoformat() if since else None,
            "needs_setup": estado["needs_setup"],
            "loans_fora_do_livre": estado["loans_fora_do_livre"],
            "emprestimos_pendentes": round(emprestimos_pendentes, 2),
            "desconto_folha": round(desconto_folha, 2),
            "dividas_plano_mes": round(dividas_plano_mes, 2),
            "tem_divida_atrasada": tem_divida_atrasada,
            "tem_parcela_divida_mes": tem_parcela_divida_mes,
            # Já descontados do livre: o que foi separado no mês (menos o devolvido) e, em ordem, o que cada meta pede nesta semana.
            "metas_separado_mes": float(efeito_metas["antes"] + efeito_metas["semana"] - efeito_metas["devolvido"]),
            "metas_semana": [
                {"id": i, "name": efeito_metas["metas"][i]["name"], "icon": efeito_metas["metas"][i]["icon"], "valor": float(v)}
                for i, v in reservas.items()
            ],
        }
    except psycopg2.Error as exc:
        return sem_banco("get_month_plan", exc)
    except Exception as e:
        # Padrão das tools: erro vira resposta {"status": "error"} em vez de exceção.
        return {"status": "error", "message": str(e)}
