"""Motor de cálculo puro de dívidas e plano de quitação da Nami (spec 092, US 10).

Não fala com o banco de dados nem depende do relógio do servidor: recebe dados prontos e
uma data de referência (``hoje`` em America/Sao_Paulo) e devolve números determinísticos.

Valores padrão ainda sujeitos a confirmação do dono (fáceis de ajustar aqui):
  * ``DEFAULT_FOLGA_PCT = 0.10`` — folga padrão de 10% da renda;
  * ``RITMOS_PCT`` — 30% (Leve), 60% (Equilibrado) e 90% (Rápido) do que cabe;
  * ``RITMO_PADRAO = "equilibrado"`` — ritmo já marcado por padrão.

Regras da spec aplicadas aqui:
  * FR-053 / FR-072: custo do atraso sempre marcado como estimativa; taxa desconhecida usa
    a média do Banco Central (``TAXA_ROTATIVO_MEDIA_BCB``); simulação de cartão respeita o
    teto legal de juros de 100% do valor original (Lei 14.690/2023 · Resolução CMN 5.112).
  * FR-056 / FR-069: duas ordens de ataque ("mais_cara" como padrão, "menor_primeiro" como
    alternativa); financiamento imobiliário recebe só a parcela normal (``recebe_extra=False``).
  * FR-057: efeito bola de neve — quando uma dívida zera, o valor dela passa para a próxima.
  * FR-058: em mês apertado, ordena pelo custo de atrasar (cartão atrasado/rotativo antes
    de empréstimo e dívida sem juros com pessoas), sem tom de culpa.
  * FR-067 / FR-068 / FR-070: calcula o que cabe, oferece até 3 ritmos (nunca oferece um
    que não cubra os juros), mostra o mínimo que faz a dívida cair e propõe renegociação
    cedo quando a dívida é cara ou não cabe, comparando a proposta do banco com o plano.

Usage:
    from agents.nami.debt_math import (
        calcular_o_que_cabe,
        comparar_proposta_renegociacao,
        estimar_custo_atraso_cartao,
        montar_ritmos,
        ordenar_o_que_pagar_primeiro,
        simular_quitacao,
    )
"""

from __future__ import annotations

import math
from datetime import date

# ─── Padrões configuráveis (a confirmar com o dono) ───────────────────────────

DEFAULT_FOLGA_PCT: float = 0.10        # 10% da renda reservada como folga
RITMOS_PCT: dict[str, float] = {
    "leve": 0.30,                      # 30% do que cabe
    "equilibrado": 0.60,               # 60% do que cabe (padrão marcado)
    "rapido": 0.90,                    # 90% do que cabe
}
RITMOS_NOMES: dict[str, str] = {
    "leve": "Leve",
    "equilibrado": "Equilibrado",
    "rapido": "Rápido",
}
RITMO_PADRAO: str = "equilibrado"
ORDEM_PADRAO: str = "mais_cara"        # FR-069: mais cara primeiro (avalanche)
ORDENS_VALIDAS: tuple[str, ...] = ("mais_cara", "menor_primeiro")

# Taxa média de referência do Banco Central para rotativo do cartão quando não cadastrada (FR-072).
TAXA_ROTATIVO_MEDIA_BCB: float = 0.145  # 14,5% ao mês
MULTA_ATRASO_CARTAO: float = 0.02       # 2% de multa legal por atraso (CDC)
# Limite legal de juros e encargos no rotativo/parcelamento de cartão (Lei 14.690/2023):
# os juros acumulados não podem passar de 100% do valor original da dívida congelada.
TETO_JUROS_CARTAO_FATOR: float = 1.0
MINIMO_CARTAO_PCT: float = 0.15         # Pagamento mínimo de referência do cartão (15%)
MINIMO_CARTAO_PISO: float = 50.0        # Piso em reais do mínimo do cartão
TAXA_RENEGOCIACAO_LIMITE: float = 0.05  # A partir de 5% a.m. vale avaliar renegociação desde já (FR-070)
LIMITE_MESES_SIMULACAO: int = 360       # Teto de 30 anos para evitar laço infinito


# ─── Helpers puros de data e dinheiro ─────────────────────────────────────────

def _moeda(valor: float) -> float:
    """Arredondar em 2 casas e evitar ``-0.0``."""
    return round(float(valor), 2) + 0.0


def _somar_meses_str(hoje: date, meses: int) -> str:
    """Devolver ``AAAA-MM`` somando ``meses`` à data de referência."""
    idx = hoje.year * 12 + (hoje.month - 1) + max(int(meses), 0)
    return f"{idx // 12:04d}-{idx % 12 + 1:02d}"


def _meses_para_rotulo(meses: int) -> str:
    """Escrever um prazo em linguagem simples (ex.: '6 meses', '1 ano e 3 meses')."""
    if meses <= 0:
        return "este mês"
    anos, resto = divmod(meses, 12)
    if anos == 0:
        return "1 mês" if resto == 1 else f"{resto} meses"
    parte_ano = "1 ano" if anos == 1 else f"{anos} anos"
    if resto == 0:
        return parte_ano
    parte_mes = "1 mês" if resto == 1 else f"{resto} meses"
    return f"{parte_ano} e {parte_mes}"


# ─── Custo do atraso no cartão (FR-053 / FR-072) ─────────────────────────────

def estimar_custo_atraso_cartao(
    restante: float,
    dias_atraso: int,
    taxa_juros_mensal: float | None = None,
) -> dict:
    """Estimar quanto está custando deixar uma fatura de cartão em atraso.

    Sempre marcada como estimativa (FR-053): cada banco tem regras próprias de IOF e
    capitalização diária. Quando o cartão não tem taxa cadastrada, usa a média do Banco
    Central (``TAXA_ROTATIVO_MEDIA_BCB``) e avisa isso (FR-072).

    Args:
        restante: Valor em aberto da fatura atrasada, em reais.
        dias_atraso: Quantos dias se passaram desde o vencimento.
        taxa_juros_mensal: Taxa mensal decimal do cartão (ex.: 0.14 para 14% a.m.), ou None.

    Returns:
        Dicionário com ``estimativa: True``, ``dias_atraso``, ``taxa_usada_mensal``,
        ``taxa_estimada``, ``multa``, ``juros_periodo``, ``custo_acumulado``,
        ``custo_por_dia``, ``custo_por_mes``, ``teto_legal_atingido`` e ``sugestao``.
    """
    saldo = max(float(restante or 0.0), 0.0)
    dias = max(int(dias_atraso or 0), 0)
    taxa_valida = taxa_juros_mensal is not None and float(taxa_juros_mensal) > 0
    taxa = float(taxa_juros_mensal) if taxa_valida else TAXA_ROTATIVO_MEDIA_BCB
    taxa_estimada = not taxa_valida

    if saldo <= 0 or dias <= 0:
        return {
            "estimativa": True,
            "dias_atraso": dias,
            "taxa_usada_mensal": round(taxa, 4),
            "taxa_estimada": taxa_estimada,
            "multa": 0.0,
            "juros_periodo": 0.0,
            "custo_acumulado": 0.0,
            "custo_por_dia": 0.0,
            "custo_por_mes": 0.0,
            "teto_legal_atingido": False,
            "aviso_estimativa": "Valores aproximados para ajudar na decisão.",
            "sugestao": "",
        }

    # Juros diários equivalentes à taxa mensal (mês comercial de 30 dias) + multa de 2%.
    taxa_diaria = (1.0 + taxa) ** (1.0 / 30.0) - 1.0
    multa = saldo * MULTA_ATRASO_CARTAO
    juros_bruto = saldo * ((1.0 + taxa_diaria) ** dias - 1.0)
    teto_legal = saldo * TETO_JUROS_CARTAO_FATOR
    custo_bruto = multa + juros_bruto
    teto_atingido = custo_bruto > teto_legal
    custo_acumulado = min(custo_bruto, teto_legal)

    # Custo por dia e por mês serve para o dono sentir o peso de continuar no rotativo.
    custo_por_dia = 0.0 if teto_atingido else saldo * taxa_diaria
    custo_por_mes = 0.0 if teto_atingido else saldo * taxa

    aviso = (
        f"Estimativa usando a média do Banco Central ({taxa * 100:.1f}% ao mês). "
        "Informe a taxa real do seu cartão para ficar mais perto."
        if taxa_estimada
        else f"Estimativa pela taxa de {taxa * 100:.1f}% ao mês do cartão (sem contar IOF)."
    )
    sugestao = (
        "Se puder pagar o total hoje, os juros param na hora. "
        "Se não couber inteiro, vale negociar o parcelamento com o banco para sair do rotativo."
    )
    return {
        "estimativa": True,
        "dias_atraso": dias,
        "taxa_usada_mensal": round(taxa, 4),
        "taxa_estimada": taxa_estimada,
        "multa": _moeda(multa),
        "juros_periodo": _moeda(max(custo_acumulado - multa, 0.0)),
        "custo_acumulado": _moeda(custo_acumulado),
        "custo_por_dia": _moeda(custo_por_dia),
        "custo_por_mes": _moeda(custo_por_mes),
        "teto_legal_atingido": teto_atingido,
        "aviso_estimativa": aviso,
        "sugestao": sugestao,
    }


# ─── Capacidade mensal: "o que cabe" (FR-067) ────────────────────────────────

def calcular_o_que_cabe(
    renda: float,
    contas_fixas: float,
    parcelas_obrigatorias: float,
    gasto_dia_a_dia: float,
    folga: float | None = None,
    folga_pct: float = DEFAULT_FOLGA_PCT,
) -> dict:
    """Calcular quanto cabe por mês para atacar dívidas sem apertar o dia a dia (FR-067).

    Fórmula: ``cabe_extra = renda - contas_fixas - parcelas_obrigatorias - gasto_dia_a_dia - folga``.

    Args:
        renda: Renda mensal líquida (já sem parcelas de desconto em folha).
        contas_fixas: Soma mensal de contas fixas e assinaturas.
        parcelas_obrigatorias: Soma mensal das parcelas obrigatórias (empréstimos e dívidas
            com pessoas agendadas que não têm desconto em folha).
        gasto_dia_a_dia: Média mensal de gastos do dia a dia (ou valor informado pelo dono).
        folga: Valor fixo de folga em reais; se ``None``, usa ``folga_pct`` da renda.
        folga_pct: Fração padrão da renda reservada para folga (padrão 10%).

    Returns:
        Dicionário detalhando cada componente, ``cabe_extra`` (pode ser negativo),
        ``cabe_extra_positivo`` (>= 0) e ``cabe_para_dividas_total``.
    """
    renda_v = max(float(renda or 0.0), 0.0)
    fixas_v = max(float(contas_fixas or 0.0), 0.0)
    parcelas_v = max(float(parcelas_obrigatorias or 0.0), 0.0)
    dia_v = max(float(gasto_dia_a_dia or 0.0), 0.0)

    if folga is None:
        folga_v = round(renda_v * max(float(folga_pct), 0.0), 2)
        folga_padrao_usada = True
    else:
        folga_v = max(float(folga), 0.0)
        folga_padrao_usada = False

    comprometido = fixas_v + parcelas_v + dia_v + folga_v
    cabe_extra = renda_v - comprometido
    cabe_extra_pos = max(cabe_extra, 0.0)
    folga_pct_efetiva = round(folga_v / renda_v, 4) if renda_v > 0 else 0.0

    return {
        "renda": _moeda(renda_v),
        "contas_fixas": _moeda(fixas_v),
        "parcelas_obrigatorias": _moeda(parcelas_v),
        "gasto_dia_a_dia": _moeda(dia_v),
        "folga": _moeda(folga_v),
        "folga_pct_efetiva": folga_pct_efetiva,
        "folga_padrao_usada": folga_padrao_usada,
        "comprometido": _moeda(comprometido),
        "cabe_extra": _moeda(cabe_extra),
        "cabe_extra_positivo": _moeda(cabe_extra_pos),
        "cabe_para_dividas_total": _moeda(parcelas_v + cabe_extra_pos),
    }


# ─── Mínimo que faz as dívidas caírem (FR-068) ───────────────────────────────

def minimo_para_dividas_cairem(dividas: list[dict]) -> float:
    """Calcular o valor mensal extra mínimo para que nenhuma dívida cresça com juros.

    Para empréstimos com parcela fixa/SAC, a parcela obrigatória já cobre os juros.
    Para cartões congelados (sem parcela fixa obrigatória), o pagamento mensal precisa
    passar dos juros do primeiro mês para o saldo começar a cair de verdade.

    Args:
        dividas: Lista normalizada de dívidas ativas.

    Returns:
        Valor mensal extra mínimo (em reais, além das parcelas obrigatórias) para a dívida cair.
    """
    juros_sem_cobertura = 0.0
    saldo_sem_parcela = 0.0
    for d in dividas:
        saldo = max(float(d.get("saldo") or 0.0), 0.0)
        if saldo <= 0.01:
            continue
        taxa = max(float(d.get("taxa_juros_mensal") or 0.0), 0.0)
        parcela = max(float(d.get("parcela_minima") or 0.0), 0.0)
        juros_mes = saldo * taxa
        # Se a parcela obrigatória não cobre os juros do mês, falta a diferença + folga de amortização.
        if parcela <= juros_mes:
            if juros_mes > 0:
                falta = (juros_mes - parcela) + min(max(saldo * 0.01, 1.0), saldo)
                juros_sem_cobertura += min(falta, saldo + juros_mes - parcela)
            elif d.get("tipo") == "cartao" or parcela == 0:
                saldo_sem_parcela += saldo

    if juros_sem_cobertura > 0:
        return _moeda(math.ceil(juros_sem_cobertura * 100) / 100)
    if saldo_sem_parcela > 0:
        # Sem juros (ex.: pessoa sem parcela combinada ou cartão taxa 0): qualquer valor positivo faz cair.
        return _moeda(min(saldo_sem_parcela, MINIMO_CARTAO_PISO))
    return 0.0


# ─── Simulação mês a mês (FR-056, FR-057, FR-069, FR-072) ────────────────────

def _chave_prioridade(d: dict, ordem: str) -> tuple:
    """Chave de ordenação para atacar dívidas na ordem escolhida."""
    taxa = float(d.get("taxa_juros_mensal") or 0.0)
    saldo = float(d["saldo"])
    if ordem == "menor_primeiro":
        # Bola de neve: menor saldo primeiro; juros maiores desempatam.
        return (saldo, -taxa, str(d["id"]))
    # Padrão (avalanche / mais_cara): maior taxa de juros primeiro; menor saldo desempata.
    return (-taxa, saldo, str(d["id"]))


def simular_quitacao(
    dividas: list[dict],
    extra_mensal: float = 0.0,
    ordem: str = ORDEM_PADRAO,
    hoje: date | None = None,
    apenas_minimo_mes_atual: bool = False,
) -> dict:
    """Simular mês a mês a quitação de todas as dívidas com efeito bola de neve.

    Regras garantidas:
      * Financiamento imobiliário (``recebe_extra=False``) recebe só a parcela normal (FR-069).
      * Quando uma dívida zera, a parcela dela passa a reforçar o ataque da próxima (FR-057).
      * Juros acumulados de cada cartão respeitam o teto legal de 100% do principal (FR-072).
      * Em ``apenas_minimo_mes_atual=True`` (cenário "Este mês só o mínimo"), o mês 1 usa
        extra 0 e os meses seguintes retomam ``extra_mensal``, recalculando a data sem culpa.

    Args:
        dividas: Lista de dívidas ativas normalizadas.
        extra_mensal: Valor extra por mês (além das parcelas obrigatórias) para atacar dívidas
            e pagar cartões congelados.
        ordem: ``"mais_cara"`` (padrão) ou ``"menor_primeiro"``.
        hoje: Data de referência em America/Sao_Paulo (usada para formatar ``AAAA-MM``).
        apenas_minimo_mes_atual: Se True, no mês 1 não aplica valor extra (cenário 13).

    Returns:
        Dicionário completo com ``quitavel``, ``cobre_juros``, ``meses_total``,
        ``data_termino``, ``juros_total``, ``teto_legal_aplicado``, ``proxima_divida``,
        ``proximo_marco``, ``parte_mes_total``, ``parte_mes_cartoes``,
        ``parte_mes_emprestimos_extra``, ``cronograma_dividas``.
    """
    ordem_eff = ordem if ordem in ORDENS_VALIDAS else ORDEM_PADRAO
    ref = hoje or date(2026, 1, 1)
    extra_v = max(float(extra_mensal or 0.0), 0.0)

    ativas = [d for d in dividas if float(d.get("saldo") or 0.0) > 0.01]
    if not ativas:
        return {
            "ordem": ordem_eff,
            "extra_mensal": _moeda(extra_v),
            "quitavel": True,
            "cobre_juros": True,
            "meses_total": 0,
            "data_termino": _somar_meses_str(ref, 0),
            "juros_total": 0.0,
            "teto_legal_aplicado": False,
            "proxima_divida": None,
            "proximo_marco": None,
            "parte_mes_total": 0.0,
            "parte_mes_cartoes": 0.0,
            "parte_mes_emprestimos_extra": 0.0,
            "parte_mes_pessoas_extra": 0.0,
            "cronograma_dividas": [],
        }

    # Estado inicial de cada dívida para simulação isolada (sem alterar os dicts recebidos).
    estado = []
    for d in ativas:
        saldo0 = float(d["saldo"])
        taxa = max(float(d.get("taxa_juros_mensal") or 0.0), 0.0)
        parcela = max(float(d.get("parcela_minima") or 0.0), 0.0)
        recebe_extra = bool(d.get("recebe_extra", d.get("subtipo") != "imobiliario" and not d.get("desconto_folha")))
        estado.append({
            "id": str(d["id"]),
            "tipo": str(d.get("tipo") or "emprestimo"),
            "subtipo": str(d.get("subtipo") or ""),
            "name": str(d.get("name") or "Dívida"),
            "saldo_inicial": saldo0,
            "saldo": saldo0,
            "taxa_juros_mensal": taxa,
            "parcela_minima": parcela,
            "recebe_extra": recebe_extra,
            "desconto_folha": bool(d.get("desconto_folha", False)),
            "sistema": str(d.get("sistema") or ""),
            "amortizacao_sac": float(d.get("amortizacao_sac") or 0.0),
            "juros_acumulados": 0.0,
            "mes_quitacao": None,
            "parcela_mes_1": 0.0,
            "extra_mes_1": 0.0,
        })

    # Próxima dívida a atacar no início (ordem escolhida entre as elegíveis a receber extra).
    elegiveis_inicio = [e for e in estado if e["recebe_extra"]]
    elegiveis_inicio.sort(key=lambda e: _chave_prioridade(e, ordem_eff))
    alvo_inicial_id = elegiveis_inicio[0]["id"] if elegiveis_inicio else None

    juros_total = 0.0
    teto_legal_aplicado = False
    cobre_juros = True
    mes = 0
    # Se uma dívida sem parcela obrigatória e sem extra fica parada, não é quitável.
    saldo_inicio_elegiveis = sum(e["saldo"] for e in estado if e["recebe_extra"])

    while any(e["saldo"] > 0.01 for e in estado) and mes < LIMITE_MESES_SIMULACAO:
        mes += 1
        juros_mes_elegiveis = 0.0
        pago_mes_elegiveis = 0.0

        # 1) Incide os juros do mês em cada dívida ainda aberta.
        juros_do_mes: dict[str, float] = {}
        for e in estado:
            if e["saldo"] <= 0.01:
                juros_do_mes[e["id"]] = 0.0
                continue
            juros = e["saldo"] * e["taxa_juros_mensal"]
            if e["tipo"] == "cartao":
                # Respeita o limite legal de 100% de juros sobre o saldo inicial congelado (FR-072).
                teto_restante = max(e["saldo_inicial"] * TETO_JUROS_CARTAO_FATOR - e["juros_acumulados"], 0.0)
                if juros > teto_restante:
                    juros = teto_restante
                    teto_legal_aplicado = True
            e["saldo"] += juros
            e["juros_acumulados"] += juros
            juros_total += juros
            juros_do_mes[e["id"]] = juros
            if e["recebe_extra"]:
                juros_mes_elegiveis += juros

        # 2) Monta o balde de dinheiro extra do mês (extra combinado + bola de neve das já quitadas).
        if apenas_minimo_mes_atual and mes == 1:
            pool_extra = 0.0
        else:
            pool_extra = extra_v
            for e in estado:
                if e["mes_quitacao"] is not None and e["parcela_minima"] > 0 and not e["desconto_folha"]:
                    pool_extra += e["parcela_minima"]

        # 3) Paga primeiro as parcelas obrigatórias de cada dívida.
        for e in estado:
            if e["saldo"] <= 0.01 or e["parcela_minima"] <= 0:
                continue
            if e["sistema"] == "SAC" and e["amortizacao_sac"] > 0:
                pmt_alvo = e["amortizacao_sac"] + juros_do_mes[e["id"]]
            else:
                pmt_alvo = e["parcela_minima"]
            pago = min(e["saldo"], pmt_alvo)
            e["saldo"] -= pago
            if mes == 1:
                e["parcela_mes_1"] += pago
            if e["recebe_extra"]:
                pago_mes_elegiveis += pago
            # Sobra da última parcela quebrada já reforça o ataque neste mesmo mês.
            if not (apenas_minimo_mes_atual and mes == 1) and not e["desconto_folha"] and pmt_alvo > pago:
                pool_extra += pmt_alvo - pago
            if e["saldo"] < 0.01:
                e["saldo"] = 0.0
                e["mes_quitacao"] = mes

        # No mês "só o mínimo", se há cartão sem parcela fixa, aplica o mínimo de referência para não parar.
        if apenas_minimo_mes_atual and mes == 1:
            for e in estado:
                if e["tipo"] == "cartao" and e["saldo"] > 0.01 and e["parcela_minima"] == 0:
                    minimo = min(e["saldo"], max(e["saldo"] * MINIMO_CARTAO_PCT, MINIMO_CARTAO_PISO))
                    e["saldo"] -= minimo
                    e["extra_mes_1"] += minimo
                    pago_mes_elegiveis += minimo
                    if e["saldo"] < 0.01:
                        e["saldo"] = 0.0
                        e["mes_quitacao"] = mes

        # 4) Aplica o dinheiro extra na ordem escolhida (mais_cara ou menor_primeiro).
        alvos = [e for e in estado if e["recebe_extra"] and e["saldo"] > 0.01]
        alvos.sort(key=lambda e: _chave_prioridade(e, ordem_eff))
        for e in alvos:
            if pool_extra <= 0.005:
                break
            pago = min(e["saldo"], pool_extra)
            e["saldo"] -= pago
            pool_extra -= pago
            if mes == 1:
                e["extra_mes_1"] += pago
            pago_mes_elegiveis += pago
            if e["saldo"] < 0.01:
                e["saldo"] = 0.0
                e["mes_quitacao"] = mes

        # Confere no primeiro mês normal se o pagamento supera os juros das dívidas atacáveis
        # E se o valor extra mensal supera os juros das dívidas sem parcela obrigatória (ex.: cartão rotativo),
        # para não aprovar um ritmo em que o empréstimo cai enquanto o cartão cresce sem saída (FR-068).
        mes_check = 2 if apenas_minimo_mes_atual else 1
        if mes == mes_check and saldo_inicio_elegiveis > 0.01:
            juros_sem_parcela = sum(
                juros_do_mes[e["id"]] for e in estado if e["recebe_extra"] and e["parcela_minima"] <= 0.01
            )
            if juros_mes_elegiveis > 0 and pago_mes_elegiveis <= juros_mes_elegiveis + 0.005:
                cobre_juros = False
            elif juros_sem_parcela > 0 and extra_v <= juros_sem_parcela + 0.005:
                cobre_juros = False
            elif pago_mes_elegiveis <= 0.005:
                cobre_juros = False

    quitavel = all(e["saldo"] <= 0.01 for e in estado)
    meses_total = mes if quitavel else None
    data_termino = _somar_meses_str(ref, mes) if quitavel else None

    cronograma = []
    for e in estado:
        mq = e["mes_quitacao"]
        cronograma.append({
            "id": e["id"],
            "tipo": e["tipo"],
            "name": e["name"],
            "saldo_inicial": _moeda(e["saldo_inicial"]),
            "parcela_mes_1": _moeda(e["parcela_mes_1"]),
            "extra_mes_1": _moeda(e["extra_mes_1"]),
            "total_mes_1": _moeda(e["parcela_mes_1"] + e["extra_mes_1"]),
            "meses_quitacao": mq,
            "data_termino": _somar_meses_str(ref, mq) if mq is not None else None,
            "juros_pagos": _moeda(e["juros_acumulados"]),
            "recebe_extra": e["recebe_extra"],
            "quitada_na_simulacao": mq is not None,
        })

    # Próxima dívida a atacar (a #1 da ordem escolhida).
    proxima_divida = None
    if alvo_inicial_id:
        alvo_c = next(c for c in cronograma if c["id"] == alvo_inicial_id)
        proxima_divida = {
            "id": alvo_c["id"],
            "tipo": alvo_c["tipo"],
            "name": alvo_c["name"],
            "saldo": alvo_c["saldo_inicial"],
            "valor_mes": alvo_c["total_mes_1"],
            "extra_mes": alvo_c["extra_mes_1"],
            "meses_quitacao": alvo_c["meses_quitacao"],
            "data_termino": alvo_c["data_termino"],
        }

    # FR-073: destaque é o próximo marco (a primeira dívida que vai zerar), não só a data final.
    com_termino = [c for c in cronograma if c["meses_quitacao"] is not None]
    proximo_marco = None
    if com_termino:
        primeiro = min(com_termino, key=lambda c: (c["meses_quitacao"], c["saldo_inicial"]))
        proximo_marco = {
            "divida_id": primeiro["id"],
            "divida_nome": primeiro["name"],
            "tipo": primeiro["tipo"],
            "meses": primeiro["meses_quitacao"],
            "prazo_texto": _meses_para_rotulo(primeiro["meses_quitacao"]),
            "data_termino": primeiro["data_termino"],
            "titulo": f"Zerar {primeiro['name']} em {_meses_para_rotulo(primeiro['meses_quitacao'])}",
        }

    # Parte do mês 1 por destino (FR-071: cartão fica reservado após transferência; empréstimo solta ao pagar).
    parte_cartoes = sum(e["parcela_mes_1"] + e["extra_mes_1"] for e in estado if e["tipo"] == "cartao")
    parte_emp_extra = sum(e["extra_mes_1"] for e in estado if e["tipo"] == "emprestimo")
    parte_pes_extra = sum(e["extra_mes_1"] for e in estado if e["tipo"] == "pessoa")
    parte_total = sum(e["parcela_mes_1"] + e["extra_mes_1"] for e in estado if not e["desconto_folha"])

    return {
        "ordem": ordem_eff,
        "extra_mensal": _moeda(extra_v),
        "quitavel": quitavel,
        "cobre_juros": cobre_juros,
        "meses_total": meses_total,
        "data_termino": data_termino,
        "juros_total": _moeda(juros_total),
        "teto_legal_aplicado": teto_legal_aplicado,
        "proxima_divida": proxima_divida,
        "proximo_marco": proximo_marco,
        "parte_mes_total": _moeda(parte_total),
        "parte_mes_cartoes": _moeda(parte_cartoes),
        "parte_mes_emprestimos_extra": _moeda(parte_emp_extra),
        "parte_mes_pessoas_extra": _moeda(parte_pes_extra),
        "cronograma_dividas": cronograma,
    }


# ─── Ritmos do plano e comparação de ordens (FR-056, FR-068, FR-070) ─────────

def montar_ritmos(
    dividas: list[dict],
    capacidade: dict,
    ordem: str = ORDEM_PADRAO,
    hoje: date | None = None,
    ritmos_pct: dict[str, float] | None = None,
    ritmo_padrao: str = RITMO_PADRAO,
    apenas_minimo_mes_atual: bool = False,
) -> dict:
    """Montar os ritmos Leve, Equilibrado e Rápido, respeitando o piso de juros (FR-068).

    Nunca oferece um ritmo que não cubra os juros. Se algum ou todos não cobrirem, calcula
    o mínimo que faz a dívida cair e recomenda renegociação com o valor que cabe (FR-070).

    Args:
        dividas: Lista normalizada de dívidas ativas.
        capacidade: Resultado de ``calcular_o_que_cabe``.
        ordem: ``"mais_cara"`` (padrão) ou ``"menor_primeiro"``.
        hoje: Data de referência em America/Sao_Paulo.
        ritmos_pct: Mapa opcional ``{ritmo: fração_do_que_cabe}`` (padrão 30/60/90%).
        ritmo_padrao: Qual ritmo vem marcado por padrão (padrão ``"equilibrado"``).
        apenas_minimo_mes_atual: Se o mês atual está em modo "só o mínimo".

    Returns:
        Dicionário com ``ritmos`` (só os válidos que cobrem juros), ``ritmo_marcado``,
        ``minimo_para_cair``, ``renegociar_recomendado``, ``valor_possivel_oferecer``,
        ``motivo_renegociacao`` e ``comparacao_ordens``.
    """
    ordem_eff = ordem if ordem in ORDENS_VALIDAS else ORDEM_PADRAO
    pcts = ritmos_pct or RITMOS_PCT
    cabe_bruto = float(capacidade["cabe_extra"])
    cabe = float(capacidade["cabe_extra_positivo"])
    parcelas_obrig = float(capacidade["parcelas_obrigatorias"])
    folga = float(capacidade["folga"])
    renda_v = float(capacidade["renda"])
    fixas_v = float(capacidade["contas_fixas"])
    dia_v = float(capacidade["gasto_dia_a_dia"])
    minimo_cair = minimo_para_dividas_cairem(dividas)
    minimo_total_mes = _moeda(parcelas_obrig + minimo_cair)
    tem_divida_ativa = any(float(d.get("saldo") or 0.0) > 0.01 for d in dividas)

    # FR-070: quando as parcelas obrigatórias já estouram o que cabe (cabe_extra < 0),
    # a dívida não cabe no orçamento — nunca fabricar 3 ritmos idênticos de extra 0.
    estoura_orcamento = tem_divida_ativa and cabe_bruto < -0.005

    ritmos_validos: list[dict] = []
    ritmos_bloqueados: list[str] = []

    if not estoura_orcamento:
        extras_vistos: set[float] = set()
        for chave in ("leve", "equilibrado", "rapido"):
            pct = float(pcts[chave])
            extra = _moeda(cabe * pct)
            sim = simular_quitacao(
                dividas, extra_mensal=extra, ordem=ordem_eff, hoje=hoje,
                apenas_minimo_mes_atual=apenas_minimo_mes_atual,
            )
            # FR-068: nunca oferecer um ritmo que não cubra os juros nem faça a dívida cair.
            if not sim["cobre_juros"] or not sim["quitavel"]:
                ritmos_bloqueados.append(chave)
                continue
            # Quando não sobra nada de extra (cabe == 0) mas as parcelas já quitam, evita 3 cartões iguais.
            if cabe <= 0.005 and extra in extras_vistos:
                continue
            extras_vistos.add(extra)
            ritmos_validos.append({
                "id": chave,
                "nome": RITMOS_NOMES[chave],
                "pct_do_que_cabe": int(round(pct * 100)),
                "marcado": False,
                "extra_mensal": extra,
                "valor_por_mes": _moeda(parcelas_obrig + extra),
                "sobra_no_mes": _moeda(max(cabe - extra, 0.0)),
                "sobra_com_folga": _moeda(folga + max(cabe - extra, 0.0)),
                "meses_total": sim["meses_total"],
                "data_termino": sim["data_termino"],
                "juros_total": sim["juros_total"],
                "teto_legal_aplicado": sim["teto_legal_aplicado"],
                "proxima_divida": sim["proxima_divida"],
                "proximo_marco": sim["proximo_marco"],
                "parte_mes_cartoes": sim["parte_mes_cartoes"],
                "parte_mes_emprestimos_extra": sim["parte_mes_emprestimos_extra"],
            })

    # Marca o ritmo padrão se estiver entre os válidos; senão, marca o primeiro válido.
    ritmo_marcado = None
    if ritmos_validos:
        alvo = next((r for r in ritmos_validos if r["id"] == ritmo_padrao), ritmos_validos[0])
        alvo["marcado"] = True
        ritmo_marcado = alvo["id"]

    # Comparação entre "mais cara primeiro" e "menor primeiro" usando o ritmo marcado (ou o mínimo que cai).
    extra_ref = (
        next(r["extra_mensal"] for r in ritmos_validos if r["marcado"])
        if ritmos_validos
        else max(minimo_cair, cabe)
    )
    sim_cara = simular_quitacao(dividas, extra_ref, "mais_cara", hoje, apenas_minimo_mes_atual)
    sim_menor = simular_quitacao(dividas, extra_ref, "menor_primeiro", hoje, apenas_minimo_mes_atual)
    economia_juros = _moeda(max(sim_menor["juros_total"] - sim_cara["juros_total"], 0.0))

    comparacao_ordens = {
        "extra_referencia": _moeda(extra_ref),
        "mais_cara": {
            "meses_total": sim_cara["meses_total"],
            "data_termino": sim_cara["data_termino"],
            "juros_total": sim_cara["juros_total"],
            "primeira_divida": sim_cara["proxima_divida"]["name"] if sim_cara["proxima_divida"] else None,
            "proximo_marco": sim_cara["proximo_marco"],
        },
        "menor_primeiro": {
            "meses_total": sim_menor["meses_total"],
            "data_termino": sim_menor["data_termino"],
            "juros_total": sim_menor["juros_total"],
            "primeira_divida": sim_menor["proxima_divida"]["name"] if sim_menor["proxima_divida"] else None,
            "proximo_marco": sim_menor["proximo_marco"],
        },
        "economia_juros_mais_cara": economia_juros,
    }

    # FR-070: dívida cara (>= 5% a.m.), atrasada ou que não cabe -> sugerir renegociação cedo.
    tem_divida_cara = any(
        float(d.get("taxa_juros_mensal") or 0.0) >= TAXA_RENEGOCIACAO_LIMITE
        for d in dividas if float(d.get("saldo") or 0.0) > 0.01
    )
    tem_atrasada = any(bool(d.get("atrasada")) for d in dividas)
    nao_cabe = (estoura_orcamento or len(ritmos_validos) == 0) and tem_divida_ativa
    renegociar = nao_cabe or tem_divida_cara or tem_atrasada

    # Quanto cabe oferecer ao banco: se as parcelas obrigatórias estouraram, mostra o espaço total antes delas.
    espaco_total_dividas = _moeda(max(renda_v - fixas_v - dia_v - folga, 0.0))
    if estoura_orcamento:
        valor_oferecer = espaco_total_dividas
    elif nao_cabe:
        valor_oferecer = _moeda(cabe)
    else:
        valor_oferecer = _moeda(cabe * float(pcts.get(ritmo_padrao, 0.60)))

    aviso_minimo = None
    if ritmos_bloqueados and minimo_cair > 0:
        aviso_minimo = (
            f"Ritmos abaixo de R$ {minimo_cair:.2f}/mês de extra (R$ {minimo_total_mes:.2f}/mês no total) "
            "não cobrem os juros e foram ocultados."
        )

    motivo = None
    if estoura_orcamento:
        motivo = (
            f"As parcelas atuais passam do que cabe no seu mês. "
            f"Vale renegociar já para baixar o total mensal das dívidas para até R$ {valor_oferecer:.2f}/mês."
        )
    elif nao_cabe:
        motivo = (
            f"Com o que cabe hoje no mês, os juros crescem mais rápido do que o pagamento. "
            f"O mínimo para a dívida começar a cair seria R$ {minimo_cair:.2f}/mês"
            + (f" (R$ {minimo_total_mes:.2f}/mês contando as parcelas)." if parcelas_obrig > 0 else ".")
            + f" Vale renegociar já oferecendo até R$ {valor_oferecer:.2f}/mês."
        )
    elif tem_atrasada or tem_divida_cara:
        motivo = (
            f"Há dívida com juros altos ou em atraso. Mesmo com um plano ativo, renegociar por uma "
            f"taxa menor pode economizar bastante — dá para oferecer até R$ {valor_oferecer:.2f}/mês."
        )

    return {
        "ordem": ordem_eff,
        "ritmos": ritmos_validos,
        "ritmos_bloqueados": ritmos_bloqueados,
        "ritmo_marcado": ritmo_marcado,
        "minimo_para_cair": _moeda(minimo_cair),
        "minimo_total_mes": minimo_total_mes,
        "aviso_minimo_para_cair": aviso_minimo,
        "renegociar_recomendado": renegociar,
        "nao_cabe_no_orcamento": nao_cabe,
        "valor_possivel_oferecer": valor_oferecer,
        "motivo_renegociacao": motivo,
        "comparacao_ordens": comparacao_ordens,
    }


# ─── Comparação de proposta de renegociação (FR-070, cenário 11) ─────────────

def _taxa_implicita_price(pv: float, pmt: float, n: int) -> float:
    """Encontrar a taxa de juros mensal implícita de um parcelamento PRICE por bisseção."""
    if pv <= 0 or pmt <= 0 or n <= 0 or pmt * n <= pv:
        return 0.0
    lo, hi = 0.0, 2.0  # até 200% ao mês
    for _ in range(60):
        mid = (lo + hi) / 2.0
        if mid < 1e-9:
            calc = pv / n
        else:
            calc = pv * mid * (1.0 + mid) ** n / ((1.0 + mid) ** n - 1.0)
        if calc < pmt:
            lo = mid
        else:
            hi = mid
    return round((lo + hi) / 2.0, 4)


def comparar_proposta_renegociacao(
    dividas_alvo: list[dict],
    proposta_parcelas: int,
    proposta_valor_parcela: float,
    extra_atual: float = 0.0,
    ordem: str = ORDEM_PADRAO,
    capacidade_extra: float | None = None,
    hoje: date | None = None,
) -> dict:
    """Comparar uma proposta de renegociação do banco com o plano atual (FR-070).

    Args:
        dividas_alvo: Dívidas que entrariam na renegociação.
        proposta_parcelas: Quantidade de parcelas oferecidas pelo banco.
        proposta_valor_parcela: Valor de cada parcela na proposta.
        extra_atual: Quanto está indo por mês hoje para essas dívidas (além das parcelas).
        ordem: Ordem do plano atual.
        capacidade_extra: Quanto cabe no mês (opcional, para dizer se a parcela cabe).
        hoje: Data de referência em America/Sao_Paulo.

    Returns:
        Dicionário comparando total pago, juros, prazo, taxa implícita, se cabe no mês e resumo.
    """
    ref = hoje or date(2026, 1, 1)
    n = max(int(proposta_parcelas), 1)
    pmt = max(float(proposta_valor_parcela), 0.0)
    saldo_alvo = sum(max(float(d.get("saldo") or 0.0), 0.0) for d in dividas_alvo)

    total_proposta = _moeda(n * pmt)
    juros_proposta = _moeda(max(total_proposta - saldo_alvo, 0.0))
    taxa_proposta = _taxa_implicita_price(saldo_alvo, pmt, n)
    termino_proposta = _somar_meses_str(ref, n)

    sim_atual = simular_quitacao(dividas_alvo, extra_mensal=extra_atual, ordem=ordem, hoje=ref)
    total_atual = _moeda(saldo_alvo + sim_atual["juros_total"]) if sim_atual["quitavel"] else None
    juros_atual = sim_atual["juros_total"] if sim_atual["quitavel"] else None

    parcelas_alvo_atuais = sum(float(d.get("parcela_minima") or 0.0) for d in dividas_alvo if not d.get("desconto_folha"))
    cabe_no_mes = (
        pmt <= (float(capacidade_extra) + parcelas_alvo_atuais + 0.01)
        if capacidade_extra is not None
        else None
    )

    if not sim_atual["quitavel"]:
        economia_juros = None
        vale = cabe_no_mes is not False
        resumo = (
            f"No plano atual a dívida não fecha. A proposta de {n}x de R$ {pmt:.2f} "
            f"(total R$ {total_proposta:.2f}, taxa estimada de {taxa_proposta * 100:.1f}% ao mês) "
            + ("cabe no seu mês e coloca data para acabar." if vale else "ainda fica acima do que cabe hoje; vale tentar parcela menor.")
        )
    else:
        economia_juros = _moeda(juros_atual - juros_proposta)
        vale = (economia_juros > 0 or (cabe_no_mes is True and not sim_atual["cobre_juros"])) and (cabe_no_mes is not False)
        if economia_juros > 0:
            resumo = (
                f"A proposta economiza R$ {economia_juros:.2f} em juros em relação ao plano atual "
                f"(taxa estimada de {taxa_proposta * 100:.1f}% ao mês)."
            )
        elif economia_juros < 0:
            resumo = (
                f"A proposta sai R$ {abs(economia_juros):.2f} mais cara em juros do que o plano atual "
                f"(taxa estimada de {taxa_proposta * 100:.1f}% ao mês)."
            )
        else:
            resumo = "A proposta tem o mesmo custo de juros do plano atual."
        if cabe_no_mes is False:
            resumo += " A parcela fica acima do que cabe no mês; vale pedir um valor mensal menor."

    return {
        "saldo_alvo": _moeda(saldo_alvo),
        "proposta": {
            "parcelas": n,
            "valor_parcela": _moeda(pmt),
            "total_pago": total_proposta,
            "juros_total": juros_proposta,
            "taxa_implicita_mensal": taxa_proposta,
            "data_termino": termino_proposta,
            "cabe_no_mes": cabe_no_mes,
        },
        "plano_atual": {
            "quitavel": sim_atual["quitavel"],
            "cobre_juros": sim_atual["cobre_juros"],
            "meses_total": sim_atual["meses_total"],
            "data_termino": sim_atual["data_termino"],
            "total_pago": total_atual,
            "juros_total": juros_atual,
            "valor_mensal_atual": sim_atual["parte_mes_total"],
        },
        "economia_juros": economia_juros,
        "vale_a_pena": vale,
        "resumo": resumo,
    }


# ─── Mês apertado: "o que eu pago primeiro?" (FR-058, cenário 8) ─────────────

def ordenar_o_que_pagar_primeiro(
    dividas: list[dict],
    valor_disponivel: float | None = None,
) -> dict:
    """Ordenar dívidas pelo custo de atrasar, para ajudar num mês apertado (FR-058).

    Ordem de proteção (sem culpa):
      1. Cartão atrasado (rotativo correndo agora) — maior taxa primeiro;
      2. Cartão em aberto / dívida de juros altos (>= 5% a.m.) — maior taxa primeiro;
      3. Empréstimo / financiamento (fora desconto em folha) — atrasado primeiro, depois taxa;
      4. Dívida sem juros com pessoas — dá para combinar com transparência sem bola de neve de juros.

    Args:
        dividas: Lista normalizada de dívidas ativas.
        valor_disponivel: Quanto o dono tem disponível este mês (opcional).

    Returns:
        Dicionário com ``ordem`` (lista priorizada com motivo prático), ``desconto_folha``
        (já sai do salário), ``sobra_estimada`` e ``mensagem`` acolhedora sem culpa.
    """
    ativas = [d for d in dividas if float(d.get("saldo") or 0.0) > 0.01]
    folha = [d for d in ativas if d.get("desconto_folha")]
    manuais = [d for d in ativas if not d.get("desconto_folha")]

    def _prioridade(d: dict) -> tuple:
        tipo = str(d.get("tipo") or "")
        atrasada = bool(d.get("atrasada"))
        taxa = float(d.get("taxa_juros_mensal") or 0.0)
        if tipo == "cartao" and atrasada:
            tier = 1
        elif tipo == "cartao" or taxa >= TAXA_RENEGOCIACAO_LIMITE:
            tier = 2
        elif tipo == "emprestimo":
            tier = 3 if atrasada else 4
        else:
            tier = 5
        return (tier, -taxa, -float(d.get("dias_atraso") or 0), float(d.get("saldo") or 0.0))

    manuais.sort(key=_prioridade)

    restante_disp = max(float(valor_disponivel), 0.0) if valor_disponivel is not None else None
    ordem_out: list[dict] = []

    for pos, d in enumerate(manuais, start=1):
        tipo = str(d.get("tipo") or "")
        taxa = float(d.get("taxa_juros_mensal") or 0.0)
        atrasada = bool(d.get("atrasada"))
        valor_mes = float(d.get("valor_mes_referencia") or d.get("parcela_minima") or 0.0)
        if tipo == "cartao" and valor_mes <= 0:
            valor_mes = min(float(d["saldo"]), max(float(d["saldo"]) * MINIMO_CARTAO_PCT, MINIMO_CARTAO_PISO))
        valor_mes = _moeda(valor_mes)

        if tipo == "cartao" and atrasada:
            motivo = "Cartão em atraso tem os juros mais altos por dia; priorizar evita a bola de neve crescer."
        elif tipo == "cartao":
            motivo = "Evitar entrar no rotativo do cartão protege o mês seguinte dos juros mais caros."
        elif tipo == "emprestimo":
            motivo = "Empréstimo tem juros e multa de atraso; manter em dia evita encargos extras."
        else:
            motivo = "Dívida sem juros com pessoa: se não couber este mês, dá para avisar e combinar uma nova data."

        cabe = None
        if restante_disp is not None:
            cabe = valor_mes <= restante_disp + 0.01
            if cabe:
                restante_disp = max(restante_disp - valor_mes, 0.0)

        ordem_out.append({
            "posicao": pos,
            "id": str(d["id"]),
            "tipo": tipo,
            "name": str(d.get("name") or "Dívida"),
            "saldo": _moeda(float(d["saldo"])),
            "valor_mes": valor_mes,
            "taxa_juros_mensal": round(taxa, 4),
            "atrasada": atrasada,
            "dias_atraso": int(d.get("dias_atraso") or 0),
            "motivo": motivo,
            "cabe_no_valor": cabe,
        })

    if not ordem_out:
        mensagem = "Não há dívidas pendentes para priorizar neste mês."
    elif valor_disponivel is not None:
        cabem = [o["name"] for o in ordem_out if o["cabe_no_valor"]]
        ficam = [o["name"] for o in ordem_out if not o["cabe_no_valor"]]
        if not ficam:
            mensagem = "Dá para cobrir tudo o que está listado com esse valor."
        elif cabem:
            mensagem = (
                f"Com esse valor, vale proteger primeiro: {', '.join(cabem)}. "
                f"Para o restante ({', '.join(ficam)}), vale avisar ou negociar antes de vencer."
            )
        else:
            mensagem = (
                f"O mês está apertado. Comece colocando o que puder em {ordem_out[0]['name']} "
                "ou negociando o parcelamento para evitar juros maiores."
            )
    else:
        mensagem = (
            f"Em mês apertado, proteja primeiro o que custa mais caro atrasar: "
            f"comece por {ordem_out[0]['name']}."
        )

    return {
        "ordem": ordem_out,
        "desconto_folha": [
            {"id": str(d["id"]), "name": str(d.get("name") or ""), "valor_mes": _moeda(float(d.get("parcela_minima") or 0.0))}
            for d in folha
        ],
        "sobra_estimada": _moeda(restante_disp) if restante_disp is not None else None,
        "mensagem": mensagem,
    }


# ─── Celebração de dívida zerada (FR-057, cenário 7) ─────────────────────────

def mensagem_celebracao_quitacao(
    nome_divida: str,
    valor_liberado: float,
    proxima_divida: dict | None = None,
) -> str:
    """Montar mensagem acolhedora ao zerar uma dívida, propondo o efeito bola de neve (FR-057).

    Args:
        nome_divida: Nome da dívida que acabou de zerar.
        valor_liberado: Valor mensal que ia para ela.
        proxima_divida: Próxima dívida da fila (com ``name``), ou None se era a última.

    Returns:
        Texto curto de comemoração, sem culpa e com o próximo passo claro.
    """
    valor = _moeda(max(valor_liberado, 0.0))
    if proxima_divida:
        nome_prox = proxima_divida["name"]
        if valor > 0:
            return (
                f"Mais uma quitada: {nome_divida} chegou a zero! "
                f"Os R$ {valor:.2f}/mês que iam para ela agora podem acelerar {nome_prox}."
            )
        return f"Mais uma quitada: {nome_divida} chegou a zero! A próxima da fila é {nome_prox}."
    return f"Parabéns! {nome_divida} chegou a zero — você fechou todas as dívidas do plano."


# ─── Desfazer: o plano é sempre o resultado das ações que ainda valem (FR-077) ───────────────

CAMPOS_DE_ESCOLHA = ("ordem", "ritmo", "folga_mensal", "gasto_dia_a_dia", "origem_nota", "origem_perguntada")


def refazer_plano(base: dict, acoes: list[dict]) -> dict:
    """Montar o plano a partir do estado inicial e das ações vivas, na ordem em que aconteceram

    Desfazer uma ação é tirá-la da lista e montar de novo. Assim nenhum recibo precisa saber o que mudou depois dele, e
    a ordem dos Desfazer não importa.

    Args:
        base: Foto do plano antes da primeira ação.
        acoes: Uma entrada por ação: ``escolhas`` (só os campos que o dono escolheu nela) e, em salvamento de plano,
            ``salvo`` (ligado, corte dos cartões, começo, dívida inicial, extra do dia e gasto médio usado).

    Returns:
        A foto do plano. ``extra_mensal`` só é definitivo no ritmo personalizado; nos outros, quem chama recalcula.

    Example:
        >>> base = {"ativo": False, "ritmo": "equilibrado", "extra_mensal": 0.0, "folga_mensal": None, "gasto_dia_a_dia": None}
        >>> folga = lambda v: {"escolhas": {"folga_mensal": v}}
        >>> refazer_plano(base, [folga(300.0), folga(800.0)])["folga_mensal"]
        800.0
        >>> refazer_plano(base, [folga(300.0)])["folga_mensal"], refazer_plano(base, []) == base
        (300.0, True)
    """
    estado = dict(base)
    for acao in acoes:
        escolhas, salvo = acao["escolhas"], acao.get("salvo")
        estado.update({c: escolhas[c] for c in CAMPOS_DE_ESCOLHA if c in escolhas})
        personalizado = estado["ritmo"] == "personalizado"
        if salvo:
            estado.update({c: salvo[c] for c in ("ativo", "cartoes_congelados", "started_at", "divida_inicial_total")})
            if estado["gasto_dia_a_dia"] is None:
                estado["gasto_dia_a_dia"] = salvo["gasto_medio"]
            if not personalizado:
                estado["extra_mensal"] = salvo["extra_mensal"]
        # No personalizado o valor é escolha do dono: fica o último que ele disse.
        if personalizado and "extra_mensal" in escolhas:
            estado["extra_mensal"] = escolhas["extra_mensal"]
    return estado
