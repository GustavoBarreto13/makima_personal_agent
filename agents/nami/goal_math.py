"""Motor puro das metas da Nami: juntar, comprar e quitar dívida (spec 092, US 5, FR-029 a FR-035).

Não fala com o banco nem olha o relógio: recebe números prontos e a data de hoje. Dinheiro aqui é sempre
``Decimal`` (número exato), para nenhuma soma perder centavo.

A semana das metas vai de segunda a domingo. O valor de cada semana é calculado com o que faltava na segunda-feira,
por isso ele não muda durante a semana: tocar em "Separei" não faz a Nami pedir outro valor no mesmo dia. Na segunda
seguinte a conta recomeça do que falta até a data, sem falar em atraso (FR-032).

A CONTA DO LIVRE (Início, Hub e Metas usam só esta, por ``get_month_plan``):

    base          = livre do mês antes de olhar para as metas
    fora          = separado neste mês, antes desta semana, menos tudo que saiu das metas neste mês (devolvido ou usado)
    semana        = separado nesta semana (só os dias deste mês)
    reserva       = o que as metas pedem nesta semana e ainda não foi separado, até o limite do que está livre
    livre do mês  = (base − fora) − semana − reserva
    livre semana  = (base − fora) × dias da semana ÷ dias que faltam − semana − reserva   (nunca abaixo de zero)

O que é SEMPRE verdade (provado por sorteio em ``test_goals_pg.py``):
  a) o livre da semana nunca passa do livre do mês: os dois tiram a mesma ``semana`` e a mesma ``reserva``, e a semana
     parte de uma fração do mês;
  b) separar o valor sugerido não muda nenhum dos dois: o dinheiro só passa de ``reserva`` para ``semana``. Separar além
     dele baixa os dois no excedente;
  c) tirar X da meta e gastar X, em qualquer ordem, não muda nada, nem a reserva das outras metas: o gasto baixa ``base``
     em X e a retirada baixa ``fora`` em X. Por isso o que SAI da meta fica junto da ``base`` e nunca entra em ``semana``;
  d) tirar sem gastar devolve X ao mês e, à semana, só a fração que qualquer sobra do mês entraria;
  e) renda + o que saiu das metas = gasto + a sair + (separado + reserva) + livre.

Quem não separa ganha a reserva de volta quando a semana vira. A reserva nunca deixa o mês no vermelho.

Usage:
    from agents.nami.goal_math import por_semana, repartir_reserva
"""

from __future__ import annotations

from datetime import date, timedelta
from decimal import ROUND_CEILING, ROUND_FLOOR, ROUND_HALF_UP, Decimal
from typing import Any

from agents.nami.debt_math import minimo_para_dividas_cairem, simular_quitacao

ZERO = Decimal("0")
CENTAVO = Decimal("0.01")
# Um mês tem, em média, 52 ÷ 12 semanas (4,33). Usar 4 faria o valor do mês parecer menor do que é.
SEMANAS_POR_MES = Decimal(52) / Decimal(12)
# Limite de 100 anos: acima disso a data não diz nada a ninguém (e estouraria o calendário do Python).
MAX_SEMANAS = 5200
# Sugerir uma data a mais de 10 anos não ajuda: aí o caminho é um valor menor.
MAX_SEMANAS_SUGERIDAS = 520


def dinheiro(valor: Any) -> Decimal:
    """Transformar um número em reais com centavos exatos

    Example:
        >>> dinheiro(10.005)
        Decimal('10.01')
    """
    # `str` antes de `Decimal`: o float 0.1 viraria 0.1000000000000000055 sem isso.
    return Decimal(str(valor)).quantize(CENTAVO, ROUND_HALF_UP)


def _teto(valor: Decimal) -> Decimal:
    """Arredondar para cima: guardar um centavo a menos por semana faria faltar no fim."""
    return valor.quantize(CENTAVO, ROUND_CEILING)


def _piso(valor: Decimal) -> Decimal:
    """Arredondar para baixo: nunca prometer um centavo que não existe."""
    return valor.quantize(CENTAVO, ROUND_FLOOR)


def inicio_da_semana(dia: date) -> date:
    """Achar a segunda-feira da semana de um dia

    Example:
        >>> inicio_da_semana(date(2026, 12, 25))
        datetime.date(2026, 12, 21)
    """
    return dia - timedelta(days=dia.weekday())


def semanas_ate(alvo: date, hoje: date) -> int:
    """Contar em quantas semanas dá para separar até a data, incluindo esta; 0 se a data já passou"""
    if alvo < hoje:
        return 0
    return max(-(-(alvo - inicio_da_semana(hoje)).days // 7), 1)


def por_semana(falta: Decimal, hoje: date, alvo: date | None, valor_semanal: Decimal | None) -> Decimal:
    """Calcular quanto separar por semana a partir de hoje

    Args:
        falta: Quanto faltava na segunda-feira desta semana.
        hoje: Dia de referência.
        alvo: Data da meta. Quando existe, ela manda.
        valor_semanal: Quanto a pessoa disse que consegue por semana (meta sem data).

    Returns:
        Valor da semana. Zero se nada falta, se a data já passou ou se não há data nem valor por semana.

    Example:
        >>> por_semana(Decimal(400), date(2026, 12, 21), date(2027, 1, 18), None)
        Decimal('100.00')
    """
    if falta <= 0:
        return ZERO
    if alvo is not None:
        semanas = semanas_ate(alvo, hoje)
        return _teto(falta / semanas) if semanas else ZERO
    return min(valor_semanal or ZERO, falta)


def por_mes(semanal: Decimal, falta: Decimal) -> Decimal:
    """Converter o valor da semana em valor do mês, sem passar do que falta"""
    return min(_teto(semanal * SEMANAS_POR_MES), max(falta, ZERO))


def data_estimada(falta: Decimal, semanal: Decimal, hoje: date) -> date | None:
    """Estimar em que dia a meta fica pronta guardando um valor por semana

    Returns:
        O domingo da última semana, hoje se nada falta, ou None se não dá para chegar.

    Example:
        >>> data_estimada(Decimal(400), Decimal(100), date(2026, 12, 25))
        datetime.date(2027, 1, 17)
    """
    if falta <= 0:
        return hoje
    if semanal <= 0:
        return None
    semanas = int((falta / semanal).to_integral_value(ROUND_CEILING))
    if semanas > MAX_SEMANAS:
        return None
    return inicio_da_semana(hoje) + timedelta(days=7 * semanas - 1)


def conferir_se_cabe(
    falta: Decimal, hoje: date, alvo: date | None, valor_semanal: Decimal | None, sobra_mes: Decimal,
) -> dict:
    """Dizer se a meta cabe no que costuma sobrar e, se não couber, dar duas saídas (FR-031)

    Args:
        falta: Quanto falta juntar.
        hoje: Dia de referência.
        alvo: Data da meta, se houver.
        valor_semanal: Valor por semana escolhido, na meta sem data.
        sobra_mes: Quanto costuma sobrar por mês, já sem dívidas e sem as outras metas.

    Returns:
        ``{por_semana, por_mes, cabe_por_semana, cabe, data_estimada, saidas}``. ``saidas`` só vem quando não cabe:
        ``nova_data`` (guardando o que cabe; None se hoje nada sobra ou se passaria de 10 anos) e ``valor_necessario`` (para manter a data).
    """
    semanal = por_semana(falta, hoje, alvo, valor_semanal)
    cabe_semana = _piso(max(sobra_mes, ZERO) / SEMANAS_POR_MES)
    cabe = semanal <= cabe_semana
    saidas = None
    if not cabe:
        nova = data_estimada(falta, cabe_semana, hoje)
        if nova and semanas_ate(nova, hoje) > MAX_SEMANAS_SUGERIDAS:
            nova = None
        saidas = {
            "nova_data": {"data": nova, "por_semana": cabe_semana} if nova else None,
            "valor_necessario": {"data": alvo, "por_semana": semanal},
        }
    return {
        "por_semana": semanal,
        "por_mes": por_mes(semanal, falta),
        "cabe_por_semana": cabe_semana,
        "cabe": cabe,
        "data_estimada": data_estimada(falta, semanal, hoje),
        "saidas": saidas,
    }


def repartir_reserva(
    base: Decimal, fora: Decimal, semana: Decimal, dias_restantes: int, pedidos: list[tuple[str, Decimal]],
) -> dict[str, Decimal]:
    """Dividir o que está livre na semana entre as metas, na ordem recebida

    Args:
        base: Livre do mês sem olhar para as metas.
        fora: Separado neste mês antes desta semana, menos tudo que saiu das metas no mês (pode ser negativo).
        semana: Separado nesta semana, neste mês.
        dias_restantes: Dias que faltam no mês, contando hoje.
        pedidos: ``(id da meta, quanto ela ainda pede nesta semana)``, a mais urgente primeiro.

    Returns:
        ID da meta → reserva. Só entram as metas que receberam algo.
    """
    disponivel = base - fora
    if dias_restantes <= 0 or disponivel <= 0:
        return {}
    # Centavo mais perto, como o livre é mostrado: arredondar para baixo deixaria "R$ 0,01" livre na semana toda reservada.
    # Nunca passa do disponível, que já tem centavos exatos.
    resta = dinheiro(disponivel * min(7, dias_restantes) / dias_restantes) - semana
    reservas: dict[str, Decimal] = {}
    for meta_id, pedido in pedidos:
        parte = min(pedido, resta)
        if parte <= 0:
            continue
        reservas[meta_id] = parte
        resta -= parte
    return reservas


def comparar_compra(preco: Decimal, parcelas: int, valor_parcela: Decimal, sobra_mes: Decimal) -> dict:
    """Comparar juntar e pagar à vista com parcelar, com o total de cada caminho (FR-035)

    Args:
        preco: Preço à vista.
        parcelas: Em quantas vezes a loja divide.
        valor_parcela: Valor de cada parcela.
        sobra_mes: Quanto costuma sobrar por mês.

    Returns:
        ``{avista: {total}, parcelado: {total, parcelas, valor_parcela, cabe}, diferenca}``; ``diferenca`` positiva é
        quanto se paga a mais parcelando.

    Example:
        >>> comparar_compra(Decimal(1000), 10, Decimal(120), Decimal(500))["diferenca"]
        Decimal('200.00')
    """
    total = (valor_parcela * parcelas).quantize(CENTAVO)
    return {
        "avista": {"total": preco},
        "parcelado": {"total": total, "parcelas": parcelas, "valor_parcela": valor_parcela,
                      "cabe": valor_parcela <= max(sobra_mes, ZERO)},
        "diferenca": (total - preco).quantize(CENTAVO),
    }


def _dezena_acima(valor: float) -> float:
    """Arredondar para a dezena de cima: "R$ 750" é mais fácil de combinar do que "R$ 743,18"."""
    return float((Decimal(str(valor)) / 10).to_integral_value(ROUND_CEILING) * 10)


def _quitar_pagando(divida: dict, pagamento: float, hoje: date) -> dict:
    """Simular uma dívida sozinha recebendo sempre o mesmo valor por mês"""
    parcela = float(divida.get("parcela_minima") or 0.0)
    # Aqui a pessoa pergunta por ESTA dívida, então o extra vai para ela mesmo no financiamento da casa.
    alvo = {**divida, "recebe_extra": True, "desconto_folha": False}
    sim = simular_quitacao([alvo], extra_mensal=max(pagamento - parcela, 0.0), hoje=hoje)
    return {"por_mes": dinheiro(pagamento), "quita": sim["quitavel"], "mes": sim["data_termino"],
            "meses": sim["meses_total"], "juros": dinheiro(sim["juros_total"])}


def _pagamento_para_acabar_em(divida: dict, meses: int) -> float:
    """Calcular a parcela fixa que zera a dívida em N meses (a conta de prestação de sempre)"""
    saldo, taxa = float(divida["saldo"]), float(divida.get("taxa_juros_mensal") or 0.0)
    return saldo / meses if taxa <= 0 else saldo * taxa / (1 - (1 + taxa) ** -meses)


def caminhos_da_divida(divida: dict, pagando_hoje: float, hoje: date, valores: list[float] | None = None) -> dict:
    """Comparar dois valores de pagamento: em que mês acaba e quanto de juros se economiza (FR-034)

    Args:
        divida: Dívida no formato do ``debt_math`` (saldo, taxa_juros_mensal, parcela_minima, tipo).
        pagando_hoje: Quanto já vai para ela por mês; 0 quando nada foi combinado.
        hoje: Dia de referência.
        valores: Dois valores escolhidos pela pessoa. Sem eles, a Nami sugere.

    Returns:
        ``{opcoes: [menor, maior], economia}``; ``economia`` é None se um dos valores nunca zera a dívida.
    """
    parcela = float(divida.get("parcela_minima") or 0.0)
    if not valores:
        if pagando_hoje > 0 and _quitar_pagando(divida, pagando_hoje, hoje)["quita"]:
            menor = pagando_hoje
            valores = [menor, _dezena_acima(menor * 1.5)]
        else:
            # Nada combinado (ou não cobre os juros): um ano e meio ano são prazos fáceis de imaginar.
            minimo = parcela + minimo_para_dividas_cairem([divida])
            valores = [_dezena_acima(max(_pagamento_para_acabar_em(divida, 12), minimo)),
                       _dezena_acima(max(_pagamento_para_acabar_em(divida, 6), minimo))]
    # Abaixo da parcela do contrato não é uma escolha possível: o banco cobra a parcela.
    menor, maior = sorted(max(float(v), parcela) for v in valores)
    opcoes = [_quitar_pagando(divida, menor, hoje), _quitar_pagando(divida, maior, hoje)]
    economia = max(opcoes[0]["juros"] - opcoes[1]["juros"], ZERO) if all(o["quita"] for o in opcoes) else None
    return {"opcoes": opcoes, "economia": economia}
