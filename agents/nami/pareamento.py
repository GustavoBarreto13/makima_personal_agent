"""Pareamento da caixa "Pra conferir": o que parece repetido e o que parece conta cadastrada (spec 092).

É um módulo PURO: recebe listas de dicionários e devolve pares, sem falar com o banco. As duas perguntas seguem a mesma
ideia, **um para um**: um lançamento digitado explica no máximo uma pendência, e uma conta fixa também. Assim, três
compras de R$ 20 com um lançamento de R$ 20 continuam contando duas no "livre".

Nada aqui decide sozinho: o par só vira uma pergunta para o dono. Na recorrência, só o par FORTE (nome, valor e
vencimento combinam) muda o "livre" antes da resposta; o par fraco apenas pergunta.

Usage:
    pares = parear_repetidos(pendencias, lancamentos)   # {id da pendência: o que parece igual}
    ligacoes = parear_recorrencias(pendencias, recorrencias, pagos, set(pares))
    veredito, qual = conciliar(movimento, candidatos)    # e-mail ou extrato: já conheço este gasto?
"""

from __future__ import annotations

import re
from datetime import date, timedelta
from difflib import SequenceMatcher

from agents.nami.tools import PROXIMO_VENCIMENTO_DIAS, VENCIMENTO_DIAS, _norm, vencimento_em_aberto, vencimento_mais_perto

# Fontes que passam por `conciliar` quando chegam; o que é dúvida fica gravado na pendência (`talvez_de`).
FONTES_CONCILIADAS = {"email", "import"}
JANELA_DIAS = 2             # diferença máxima de data para parecer repetido
DIFERENCA_DE_VALOR = 0.20   # com o nome igual: até 20% de diferença (conta de luz varia)
DIFERENCA_SEM_NOME = 0.05   # sem o nome, o valor precisa ser quase o mesmo
DIFERENCA_PARCELA_FORTE = 0.02  # parcela de empréstimo: até 2% já pesa uma vez só no livre (FR-051)
DIFERENCA_DE_CAMBIO = 0.10  # recibo por e-mail x fatura: o banco converte a moeda e cobra um pouco diferente
MAIOR_IOF = 0.07            # o IOF de compra internacional nunca passou disso; acima, a linha é de outra compra

# Palavras que aparecem em qualquer pagamento e não ajudam a reconhecer ninguém.
_GENERICAS = {"conta", "pagamento", "pago", "compra", "loja", "para", "ltda", "eireli", "brasil", "com", "www", "renda",
              "mensal", "de", "da", "do", "das", "dos", "e", "sa", "me"}

# Nomes de conta que muita loja também usa: "Aluguel" aparece em "Aluguel de Carro". Sozinhos, não provam nada.
_NOMES_COMUNS = _GENERICAS | {
    "aluguel", "casa", "apartamento", "apto", "condominio", "luz", "energia", "agua", "gas", "internet", "telefone", "celular",
    "tv", "streaming", "assinatura", "mensalidade", "plano", "saude", "seguro", "carro", "academia", "escola", "faculdade", "curso",
    "mercado", "farmacia", "cartao", "emprestimo", "financiamento", "parcela", "imposto", "iptu", "ipva", "salario", "bolsa", "pix",
    "boleto", "transferencia"}


# Quem só processa o pagamento, ou aparece em toda linha internacional: não diz qual é a loja.
_INTERMEDIARIOS = {"paypal", "pagseguro", "mercadopago", "picpay", "stripe", "internacional", "international", "iof"}


def parecidos(a: str | None, b: str | None) -> bool:
    """Dizer se dois nomes parecem ser da mesma loja, pessoa ou conta

    Example:
        >>> parecidos("Aluguel", "ALUGUEL DO SOL"), parecidos("Luz", "Luiza")
        (True, False)
    """
    na, nb = _norm(a or ""), _norm(b or "")
    pa, pb = (set(re.findall(r"[a-z0-9]+", n)) - _GENERICAS for n in (na, nb))
    if not pa or not pb:
        return False
    # Todas as palavras do nome mais curto estão no outro, ou os dois são quase iguais letra a letra.
    return pa <= pb or pb <= pa or SequenceMatcher(None, na, nb).ratio() >= 0.85


def _palavras(nome: str | None) -> list[str]:
    """Separar um nome em palavras simples, sem acento nem pontuação"""
    return re.findall(r"[a-z0-9]+", _norm(nome or ""))


def tem_o_nome(loja: str | None, conta: str | None) -> bool:
    """Dizer se o nome INTEIRO da conta cadastrada aparece na loja, como palavra

    Espaço não importa ("Smart Fit" é "SMARTFIT"), mas pedaço de palavra não vale.

    Example:
        >>> tem_o_nome("NETFLIX.COM", "Netflix"), tem_o_nome("Luzia Modas", "Luz"), tem_o_nome("VIVO", "Internet Vivo")
        (True, False, False)
    """
    palavras, alvo = _palavras(loja), "".join(_palavras(conta))
    # Junta cada sequência de palavras vizinhas da loja e compara com o nome da conta.
    return bool(alvo) and any("".join(palavras[i:j]) == alvo for i in range(len(palavras)) for j in range(i + 1, len(palavras) + 1))


def mesma_marca(a: str | None, b: str | None) -> bool:
    """Dizer se dois nomes têm em comum a palavra que identifica a loja

    O recibo traz o nome da empresa e a fatura traz um apelido, às vezes cortado e colado em outra palavra. É mais solto que
    `parecidos`; por isso só serve junto com data, valor e cartão.

    Example:
        >>> mesma_marca("Stream", "PAYPAL *STREAMINTER"), mesma_marca("PayPal", "PAYPAL *STREAMINTER")
        (True, False)
    """
    pa, pb = ([p for p in _palavras(n) if len(p) >= 4 and p not in _NOMES_COMUNS | _INTERMEDIARIOS] for n in (a, b))
    # Palavra curta só vale inteira: "uber" não pode combinar com qualquer coisa que comece igual.
    return any(x == y or (min(len(x), len(y)) >= 5 and (x.startswith(y) or y.startswith(x))) for x in pa for y in pb)


def _fora_do_cartao(item: dict) -> bool:
    """Dizer se o dinheiro andou direto na conta: entrada, Pix, boleto ou débito em conta"""
    if item["kind"] == "entrada" or item["forma"] in ("pix", "boleto"):
        return True
    # Sem forma conhecida, mas com a conta escolhida pelo dono: é débito em conta.
    return item["forma"] is None and bool(item["account_id"]) and not item["card_id"]


def _sentido(kind: str) -> str:
    """Juntar "gasto" e "não entendi": os dois contam como dinheiro que saiu"""
    return "gasto" if kind == "nao_entendi" else kind


def _origem_combina(a: dict, b: dict) -> bool:
    """Dizer se duas pendências saíram do mesmo cartão ou conta (ou se de uma delas não se sabe)"""
    oa, ob = (a["account_id"], a["card_id"]), (b["account_id"], b["card_id"])
    return oa == ob or (None, None) in (oa, ob)


def _ignorada_antes(item: dict, lanc: dict) -> bool:
    """Dizer se a pendência foi ignorada antes de o lançamento existir.

    Uma pendência ignorada antes da criação do lançamento não podia ter sido descartada
    como "é o mesmo" dele e não deve consumir o par de uma pendência mais nova.

    Args:
        item: Pendência da caixa (com `status` e, opcionalmente, `resolved_at`).
        lanc: Lançamento candidato (com, opcionalmente, `lanc_criado`).

    Returns:
        True quando a pendência foi ignorada antes de `lanc` existir.
    """
    if item["status"] != "ignored":
        return False
    resolvida, criado = item.get("resolved_at"), lanc.get("lanc_criado")
    return bool(resolvida and criado and resolvida < criado)


def _ja_conciliada(item: dict, lanc: dict) -> bool:
    """Dizer se o e-mail ou a linha do extrato já foi comparado com este lançamento ao chegar (`conciliar`)

    Só um lançamento digitado DEPOIS da chegada ainda pode ser pergunta nova.
    """
    chegou, criado = item.get("created_at"), lanc.get("lanc_criado")
    return item.get("source") in FONTES_CONCILIADAS and not (chegou and criado and criado > chegou)


def parear_repetidos(itens: list[dict], lancamentos: list[dict]) -> dict[str, dict]:
    """Achar, para cada pendência, o lançamento ou a outra pendência que parece ser o mesmo gasto

    Args:
        itens: Pendências de qualquer situação, na ordem de chegada. `vivo` diz se o lançamento de uma aceita ainda existe.
        lancamentos: Lançamentos que NÃO nasceram de pendência: id, name, tipo, valor, parcelas, data e criado (dia do cadastro).

    Returns:
        ``{id da pendência: {kind, id, name, data, ja_pesa}}``. `ja_pesa` é False quando o outro lado é um "não entendi",
        que não desconta do "livre": aí o gasto do par precisa continuar descontando. O par não depende de a pendência já ter sido aceita, então a marca
        não pula de uma compra para outra quando o dono confirma.
    """
    def distancia(item: dict, lanc: dict) -> int | None:
        """Dias entre a pendência e o lançamento, ou None se não podem ser o mesmo gasto."""
        tipo = "Receita" if item["kind"] in ("entrada", "estorno") else "Despesa"
        if item["valor"] is None or (tipo, item["valor"], item["installments"]) != (lanc["tipo"], lanc["valor"], lanc["parcelas"]):
            return None
        if _ignorada_antes(item, lanc) or _ja_conciliada(item, lanc):
            return None
        dias = min(abs((item["data"] - d).days) for d in (lanc["data"], lanc["criado"]) if d)
        return dias if dias <= JANELA_DIAS else None

    # 1) Com lançamentos digitados. Uma pendência já aceita foi dita diferente deles, então não gasta nenhum;
    #    uma ignorada só gasta um lançamento que já existia quando ela foi ignorada ("é o mesmo que já lancei").
    opcoes: dict[str, list[tuple]] = {}
    for item in itens:
        if item["status"] == "accepted":
            continue
        achados = [(not parecidos(item["merchant"], la["name"]), dias, la["id"]) for la in lancamentos
                   if (dias := distancia(item, la)) is not None]
        if achados:
            opcoes[item["id"]] = sorted(achados)
    dono: dict[str, str] = {}     # lançamento -> pendência

    def acomodar(item_id: str, vistos: set[str]) -> bool:
        """Dar um lançamento à pendência; se estiver ocupado, tenta mudar o ocupante para outro."""
        for *_, lanc_id in opcoes[item_id]:
            if lanc_id not in vistos:
                vistos.add(lanc_id)
                if lanc_id not in dono or acomodar(dono[lanc_id], vistos):
                    dono[lanc_id] = item_id
                    return True
        return False

    # Quem combina melhor escolhe primeiro (nome parecido, depois data mais perto). "Não entendi" escolhe por último:
    # ele não desconta do "livre", então não pode gastar o lançamento que explica um gasto claro.
    duvidas = {item["id"] for item in itens if item["kind"] == "nao_entendi"}
    for item_id in sorted(opcoes, key=lambda i: (i in duvidas, opcoes[i][0])):
        acomodar(item_id, set())
    por_id = {la["id"]: la for la in lancamentos}
    pares = {item: {"kind": "transaction", "ja_pesa": True, **{c: por_id[la][c] for c in ("id", "name", "data")}} for la, item in dono.items()}

    # 2) Entre pendências: mesma loja, ou loja desconhecida em uma delas. Cada uma entra em um par só, com a mais recente
    #    das anteriores que ainda está livre.
    gastas: set[str] = set(pares)
    # Só compara quem tem o mesmo valor: um extrato com milhares de linhas não pode deixar a caixa lenta.
    anteriores: dict[tuple, list[dict]] = {}
    for item in itens:
        if item["valor"] is None:
            continue
        mesmos = anteriores.setdefault((item["valor"], item["installments"]), [])
        candidatas = list(reversed(mesmos))
        mesmos.append(item)
        if item["id"] in gastas:
            continue
        for antes in candidatas:
            if (antes["id"] not in gastas and antes["status"] != "ignored"
                    # Duas linhas do extrato são duas compras: o banco já as separou.
                    and not (antes.get("source") == "import" == item.get("source")) and (antes["status"] == "pending" or antes["vivo"])
                    and _sentido(antes["kind"]) == _sentido(item["kind"])
                    and (antes["valor"], antes["installments"]) == (item["valor"], item["installments"])
                    and abs((antes["data"] - item["data"]).days) <= JANELA_DIAS and _origem_combina(antes, item)
                    and (antes["merchant_norm"] == item["merchant_norm"] or not antes["merchant_norm"] or not item["merchant_norm"])):
                # Aceita, a anterior já é um lançamento; pendente, ainda é uma pendência.
                aceita = antes["status"] == "accepted"
                pares[item["id"]] = {"kind": "transaction" if aceita else "inbox", "id": antes["transaction_id"] if aceita else antes["id"],
                                     "name": antes["merchant"] or "Compra", "data": antes["data"],
                                     "ja_pesa": aceita or antes["kind"] != "nao_entendi"}
                gastas |= {item["id"], antes["id"]}
                break
    return pares


def _combina(item: dict, conta: str, tipo: str, valores: list, dias: int) -> str | None:
    """Dizer se uma pendência parece pagar uma conta: "forte", "fraco" ou None (regras em `parear_recorrencias`)

    Args:
        item: A pendência.
        conta: Nome da conta cadastrada.
        tipo: Tipo da recorrência (`renda` tem folga maior no vencimento).
        valores: Valores com que comparar; basta um servir.
        dias: Distância entre a pendência e o vencimento.
    """
    def valor_ate(tolerancia: float) -> bool:
        """O valor difere no máximo essa parte?"""
        return item["valor"] is not None and any(
            abs(float(item["valor"]) - float(v)) <= round(tolerancia * float(v), 2) for v in valores)

    # Salário costuma cair antes do feriado: a renda tem uma semana de folga; o gasto, 5 dias.
    data = dias <= (PROXIMO_VENCIMENTO_DIAS if tipo == "renda" else VENCIMENTO_DIAS)
    nome, valor = tem_o_nome(item["merchant"], conta), valor_ate(DIFERENCA_DE_VALOR)
    comum = not set(_palavras(conta)) - _NOMES_COMUNS
    if nome and not comum and valor and data:
        return "forte"
    # Nome comum precisa de mais uma pista: "Posto Luz" não é a conta "Luz" só pelo nome.
    if (nome and (not comum or valor or data)) or (_fora_do_cartao(item) and valor_ate(DIFERENCA_SEM_NOME) and data):
        return "fraco"
    return None


def parear_ja_pagas(itens: list[dict], lancamentos: list[dict], pares: dict[str, dict], ligacoes: dict[str, dict]) -> dict[str, dict]:
    """Achar as pendências cuja conta já foi paga por "Paguei", mesmo com o valor um pouco diferente

    A data da pendência precisa estar perto do vencimento quitado ou do pagamento, no mês do vencimento quitado, ou entre
    os dois: o banco avisa dia 05/12 e o dono toca em "Paguei" dia 12/12, para a conta que venceu em 28/11. Nome e valor
    seguem as regras de `parear_recorrencias`; longe das duas datas, só o valor igual não basta.

    Args:
        itens: Pendências de qualquer situação.
        lancamentos: Os mesmos de `parear_repetidos`; `sub_name`, `sub_valor`, `sub_kind` e `quitado` descrevem a conta paga.
        pares: Repetidos já achados. Cada lançamento explica uma pendência só.
        ligacoes: Contas em aberto já sugeridas; o pagamento feito ganha se estiver mais perto da data.

    Returns:
        O mesmo formato de `parear_repetidos`.
    """
    usados = {p["id"] for p in pares.values()}
    candidatas = []
    for ordem, item in enumerate(itens):
        if item["id"] in pares or item["status"] == "accepted" or item["kind"] not in ("gasto", "entrada") or item["installments"] > 1:
            continue
        for la in lancamentos:
            if (not la["sub_name"] or la["id"] in usados
                    or (la["sub_kind"] == "renda") != (item["kind"] == "entrada")
                    or _ignorada_antes(item, la)):
                continue
            dias = min(abs((d - item["data"]).days) for d in (la["quitado"], la["data"]))
            mesmo_mes = la["quitado"].replace(day=1) == item["data"].replace(day=1)
            aberta = ligacoes.get(item["id"])
            # Entre o vencimento quitado e o dia do "Paguei", com a mesma folga de sempre nas duas pontas.
            folga = timedelta(days=PROXIMO_VENCIMENTO_DIAS if la["sub_kind"] == "renda" else VENCIMENTO_DIAS)
            no_caminho = la["quitado"] - folga <= item["data"] <= la["data"] + timedelta(days=VENCIMENTO_DIAS)
            if (dias <= VENCIMENTO_DIAS or mesmo_mes or no_caminho) and (aberta is None or dias < aberta["dias"]) and (
                    tipo := _combina(item, la["sub_name"], la["sub_kind"], [la["valor"], la["sub_valor"]], dias)):
                candidatas.append((tipo != "forte", dias, ordem, item["id"], la["id"], la))
    achados: dict[str, dict] = {}
    for _, _, _, item_id, lanc_id, la in sorted(candidatas, key=lambda c: c[:5]):
        if item_id not in achados and lanc_id not in usados:
            usados.add(lanc_id)
            achados[item_id] = {"kind": "transaction", "id": lanc_id, "name": la["name"], "data": la["data"], "ja_pesa": True}
    return achados


def parear_recorrencias(itens: list[dict], recorrencias: list[dict], pagos: set[tuple[str, date]], repetidas: set[str]) -> dict[str, dict]:
    """Achar, para cada pendência, a conta fixa, assinatura ou renda que ela parece pagar

    - Par FORTE: nome inteiro (e não só uma palavra comum, como "Aluguel"), valor até 20% diferente e vencimento a até
      5 dias. Pesa uma vez só no "livre" já antes da resposta.
    - Par FRACO: só o nome (se for palavra comum, também o valor até 20% ou o vencimento a até 5 dias); ou, fora do cartão
      e sem nome, valor até 5% diferente e vencimento a até 5 dias. Pergunta, mas os dois pesam no "livre" até a resposta.
    - Compra no cartão sem o nome da conta nunca pergunta. "Não entendi" só entra depois de completado.

    Para renda, a folga do vencimento é de 7 dias em vez de 5.

    Entre várias, ganha o par forte e depois o de vencimento mais próximo.

    Args:
        itens: Só pendências ainda não resolvidas.
        recorrencias: Recorrências ativas.
        pagos: Ver `vencimento_em_aberto`.
        repetidas: Pendências que já parecem repetidas; escolhem por último.

    Returns:
        ``{id da pendência: {id, name, valor, due, ciclo, forte, dias}}``. `due` é o vencimento em aberto que ela pagaria.
    """
    candidatas = []
    for ordem, item in enumerate(itens):
        # Estorno e compra parcelada não pagam conta fixa; "não entendi" ainda não se sabe o que é.
        if item["kind"] in ("estorno", "nao_entendi") or item["installments"] > 1:
            continue
        for sub in recorrencias:
            if (sub["kind"] == "renda") != (item["kind"] == "entrada"):
                continue
            vence = vencimento_em_aberto(sub, item["data"], pagos)
            if vence is None:
                continue
            # A distância é até o vencimento mais perto: aluguel atrasado, pago perto do próximo, ainda parece aluguel.
            perto = vencimento_mais_perto(sub, item["data"], pagos) or vence
            dias = min(abs((d - item["data"]).days) for d in (vence, perto))
            # A conta deste mês já chegou com o valor certo? Ele vale no lugar do cadastrado (FR-019).
            valor = sub.get("esperados", {}).get(vence.replace(day=1), sub["valor"])
            if valor != sub["valor"] and item["valor"] == valor:
                # São os centavos exatos da conta que já chegou: pagar bem antes de vencer continua sendo pagar esta conta.
                dias = min(dias, VENCIMENTO_DIAS)
            tipo = _combina(item, sub["name"], sub["kind"], [valor], dias)
            if tipo:
                nome, falta = tem_o_nome(item["merchant"], sub["name"]), abs(float(item["valor"] or 0) - float(valor))
                candidatas.append((item["id"] in repetidas, tipo != "forte", dias, not nome, falta, ordem, item["id"], sub["id"], vence, {**sub, "valor": valor}))
    ligacoes: dict[str, dict] = {}
    usadas: set[str] = set()
    for _, fraco, dias, *_, item_id, sub_id, vence, sub in sorted(candidatas, key=lambda c: c[:8]):
        if item_id not in ligacoes and sub_id not in usadas:
            usadas.add(sub_id)
            ligacoes[item_id] = {"id": sub_id, "name": sub["name"], "categoria": sub.get("categoria"), "valor": float(sub["valor"]), "due": vence,
                                 "ciclo": sub["ciclo"] or "mensal", "forte": not fraco, "dias": dias}
    return ligacoes


def _mesma_loja(a: str | None, b: str | None) -> bool:
    """Dizer se dois nomes de loja combinam (igualdade normalizada ou `parecidos`)."""
    na = re.sub(r"\s+", " ", _norm(a or "")).strip()
    nb = re.sub(r"\s+", " ", _norm(b or "")).strip()
    return bool(na and nb) and (na == nb or parecidos(a, b))


def parear_estorno_parcelado(itens: list[dict], grupos: list[dict]) -> dict[str, list[dict]]:
    """Achar, para cada estorno pendente no cartão, as compras parceladas ativas que combinam.

    Combina quando loja, cartão e valor total são iguais e ainda há ao menos uma parcela
    futura (data posterior à data do estorno) para cancelar. Devolve TODAS as compras
    candidatas (mais recente primeiro), para a pessoa escolher sem risco de cancelar a errada
    quando houver duas compras iguais.

    Args:
        itens: Pendências ainda não resolvidas (`status == "pending"`).
        grupos: Grupos ativos de parcelamento no cartão, cada um com ``id``, ``name``,
            ``card_id``, ``total_valor``, ``num_parcelas``, ``first_due`` e ``parcelas``
            (lista de ``{data, valor}`` das parcelas ainda não apagadas).

    Returns:
        ``{id da pendência: [{id, name, total_valor, num_parcelas, first_due,
        parcelas_cobradas, valor_cobrado, parcelas_futuras, valor_futuro}, ...]}``.
    """
    achados: dict[str, list[dict]] = {}
    for item in itens:
        if item["kind"] != "estorno" or item["valor"] is None or not item.get("card_id") or not item.get("merchant"):
            continue
        valor_estorno = round(float(item["valor"]), 2)
        candidatos = []
        for g in grupos:
            if g["card_id"] != item["card_id"] or round(float(g["total_valor"]), 2) != valor_estorno:
                continue
            if not _mesma_loja(item["merchant"], g["name"]):
                continue
            cobradas = [p for p in g["parcelas"] if p["data"] <= item["data"]]
            futuras = [p for p in g["parcelas"] if p["data"] > item["data"]]
            if not futuras:
                continue
            candidatos.append({
                "id": g["id"],
                "name": g["name"],
                "total_valor": round(float(g["total_valor"]), 2),
                "num_parcelas": int(g["num_parcelas"]),
                "first_due": g["first_due"],
                # `antes`: parcelas pagas antes de a Nami conhecer a compra; não têm lançamento, mas o banco as devolve.
                "parcelas_cobradas": len(cobradas) + g.get("antes", 0),
                "valor_cobrado": round(sum(float(p["valor"]) for p in cobradas) + g.get("antes", 0) * float(g.get("valor_parcela") or 0), 2),
                "parcelas_futuras": len(futuras),
                "valor_futuro": round(sum(float(p["valor"]) for p in futuras), 2),
            })
        if candidatos:
            # Mais recente primeiro; id desempata de forma determinística.
            candidatos.sort(key=lambda c: (c["first_due"], c["id"]), reverse=True)
            achados[item["id"]] = candidatos
    return achados


def _vencimento_emprestimo_perto(emp: dict, dia: date, pagos: set[date]) -> tuple[int, date] | None:
    """Achar a parcela em aberto de ``emp`` mais próxima de ``dia`` (entre mês anterior, atual e seguinte)."""
    from agents.nami.tools_credit_cards import _add_months
    from agents.nami.tools_loans import loan_due_for_month

    k = int(emp.get("parcelas_pagas") or 0)
    melhor: tuple[int, int, date] | None = None
    for delta in (-1, 0, 1):
        y, m = _add_months(dia.year, dia.month, delta)
        achado = loan_due_for_month(emp, y, m)
        if achado is None:
            continue
        idx, due = achado
        if idx < k or due in pagos:
            continue
        dist = abs((due - dia).days)
        if melhor is None or dist < melhor[0]:
            melhor = (dist, idx, due)
    return (melhor[1], melhor[2]) if melhor is not None else None


def parear_emprestimos(
    itens: list[dict],
    emprestimos: list[dict],
    pagos_por_loan: dict[str, set[date]],
    repetidas: set[str],
    ligacoes_sub: dict[str, dict],
) -> dict[str, dict]:
    """Achar pendências que parecem débito automático de parcela de empréstimo (spec 092, FR-051).

    Regras (um para um, só fora do cartão de crédito):
      * **Par forte** (pesa uma vez só no "livre" antes da resposta): vencimento a até 5 dias
        e valor até 2% diferente; ou nome do empréstimo na loja, vencimento a até 5 dias e
        valor até 20% diferente.
      * **Par fraco** (pergunta se é a parcela com outro valor, ex.: reajuste ou juros de atraso):
        fora do cartão, vencimento a até 5 dias e valor até 20% diferente; ou nome do empréstimo
        na loja com vencimento a até 10 dias.

    Args:
        itens: Pendências ainda abertas (``status == "pending"``).
        emprestimos: Empréstimos ativos fora da folha (``desconto_folha = FALSE``).
        pagos_por_loan: ``{loan_id: {datas de loan_due já pagas}}``.
        repetidas: Ids que já parecem repetidos; escolhem por último.
        ligacoes_sub: Recorrências já ligadas; par forte de recorrência tem prioridade.

    Returns:
        ``{id da pendência: {id, name, valor, due, parcela_numero, num_parcelas, forte,
        valor_diferente, dias}}``.
    """
    candidatas = []
    for ordem, item in enumerate(itens):
        if (
            item["kind"] != "gasto"
            or item["installments"] > 1
            or item["valor"] is None
            or item.get("card_id")
            or item.get("forma") == "credito"
        ):
            continue
        # Se já fechou par forte com uma conta fixa/assinatura, não disputa com ela.
        if (rec := ligacoes_sub.get(item["id"])) and rec.get("forte"):
            continue
        valor_item = float(item["valor"])
        for emp in emprestimos:
            valor_parc = float(emp.get("valor_parcela") or 0.0)
            if valor_parc <= 0:
                continue
            achado = _vencimento_emprestimo_perto(emp, item["data"], pagos_por_loan.get(emp["id"], set()))
            if achado is None:
                continue
            idx, due = achado
            dias = abs((due - item["data"]).days)
            diff_abs = abs(valor_item - valor_parc)
            diff_pct = diff_abs / valor_parc
            nome = tem_o_nome(item.get("merchant"), emp["name"])

            if (dias <= VENCIMENTO_DIAS and diff_pct <= DIFERENCA_PARCELA_FORTE) or (
                nome and dias <= VENCIMENTO_DIAS and diff_pct <= DIFERENCA_DE_VALOR
            ):
                forte = True
            elif (dias <= VENCIMENTO_DIAS and diff_pct <= DIFERENCA_DE_VALOR and _fora_do_cartao(item)) or (
                nome and dias <= 10 and diff_pct <= DIFERENCA_DE_VALOR
            ):
                forte = False
            else:
                continue

            candidatas.append((
                item["id"] in repetidas,
                not forte,
                dias,
                not nome,
                round(diff_abs, 2),
                ordem,
                item["id"],
                emp["id"],
                idx + 1,
                due,
                emp,
                diff_abs > 0.01,
            ))

    ligacoes: dict[str, dict] = {}
    usados: set[str] = set()
    for _, fraco, dias, *_, item_id, loan_id, parc_num, due, emp, val_dif in sorted(
        candidatas, key=lambda c: c[:8]
    ):
        if item_id not in ligacoes and loan_id not in usados:
            usados.add(loan_id)
            ligacoes[item_id] = {
                "id": loan_id,
                "name": emp["name"],
                "valor": round(float(emp["valor_parcela"]), 2),
                "due": due,
                "parcela_numero": parc_num,
                "num_parcelas": int(emp.get("num_parcelas_total") or 0),
                "forte": not fraco,
                "valor_diferente": val_dif,
                "dias": dias,
            }
    return ligacoes


def _mesma_origem(a: dict, b: dict) -> bool | None:
    """Comparar o cartão ou a conta de dois gastos: True, False ou None quando falta saber a de um deles"""
    oa, ob = (a.get("account_id"), a.get("card_id")), (b.get("account_id"), b.get("card_id"))
    return None if (None, None) in (oa, ob) else oa == ob


def casar_um_a_um(opcoes: dict[int, list[tuple]]) -> dict[int, tuple]:
    """Dar a cada linha uma opção, sem repetir nenhuma, deixando o menor número possível de linhas sem par

    Args:
        opcoes: ``{linha: [(preferência..., chave)]}``; a última posição identifica a opção, as outras são a ordem de preferência.

    Returns:
        ``{linha: opção escolhida}``. O resultado depende só do conteúdo, nunca da ordem em que as linhas chegaram.
    """
    dono: dict = {}
    escolhida: dict[int, tuple] = {}

    def acomodar(linha: int, vistos: set) -> bool:
        """Dar uma opção à linha; se estiver ocupada, tenta mudar a ocupante para outra."""
        for opcao in sorted(opcoes[linha]):
            if opcao[-1] not in vistos:
                vistos.add(opcao[-1])
                if opcao[-1] not in dono or acomodar(dono[opcao[-1]], vistos):
                    dono[opcao[-1]], escolhida[linha] = linha, opcao
                    return True
        return False

    # Quem tem a melhor opção escolhe primeiro.
    for linha in sorted(opcoes, key=lambda n: (min(opcoes[n], default=(9,)), n)):
        acomodar(linha, set())
    return escolhida


def _serve(mov: dict, c: dict) -> bool:
    """Dizer se um candidato pode ser este gasto: centavos, sentido, parcelas, data e origem"""
    return (c["valor"] == mov["valor"] and _sentido(c["kind"]) == mov["kind"] and c["installments"] == mov["installments"]
            and abs((c["data"] - mov["data"]).days) <= JANELA_DIAS and _mesma_origem(c, mov) is not False
            # Já veio de outro arquivo: só é a mesma linha se for do mesmo dia. O café de 30/11 não é o de 01/12.
            and (mov["source"] != "import" or not c.get("importado_em") or mov["data"] in c["importado_em"]))


def _lado_da_fatura(mov: dict, c: dict) -> dict | None:
    """Quando um gasto só se conhece pelo e-mail e o outro veio da fatura ou do extrato, dizer qual é o da fatura

    Returns:
        `mov`, `c` ou None, se não for esse o caso. Entre outras fontes, valor diferente é compra diferente.
    """
    if mov["source"] == "import" and c["fontes"] == {"email"} and not c.get("importado_em"):
        return mov
    if mov["source"] == "email" and "import" in c["fontes"] and "email" not in c["fontes"]:
        return c
    return None


def _quase_igual(mov: dict, c: dict) -> bool:
    """Dizer se o recibo do e-mail e a linha da fatura podem ser a mesma compra, cobrada com outro valor"""
    fatura = _lado_da_fatura(mov, c)
    return (fatura is not None and c["status"] != "ignored" and mov["kind"] == c["kind"] == "gasto" and mov["installments"] == c["installments"] == 1
            and abs((c["data"] - mov["data"]).days) <= JANELA_DIAS and _mesma_origem(c, mov) is not False
            and abs(float(c["valor"] - mov["valor"])) <= DIFERENCA_DE_CAMBIO * float(fatura["valor"])
            # A linha do IOF também leva o nome da loja, mas é o imposto, não a compra.
            and "iof" not in _palavras(fatura["merchant"]) and mesma_marca(mov["merchant"], c["merchant"]))


def _tem_iof(fatura: dict, iofs: list[dict]) -> bool:
    """Dizer se existe a linha de IOF desta compra: é a prova de que ela foi internacional"""
    loja = set(_palavras(fatura["merchant"]))
    return any(loja <= set(_palavras(i["merchant"])) and 0 < i["valor"] <= float(fatura["valor"]) * MAIOR_IOF
               and abs((i["data"] - fatura["data"]).days) <= JANELA_DIAS for i in iofs)


def _conciliar_em_ordem(movs: list[dict], candidatos: list[dict]) -> list[tuple[str, dict | None]]:
    """Dizer, para várias movimentações de uma vez, quais já são gastos conhecidos (FR-016 a FR-018)

    É a regra única de e-mail, importação e notificação. Primeiro fecha os pares certos, depois as dúvidas, e cada gasto
    conhecido responde por no máximo uma movimentação. Por isso a ordem das linhas de um arquivo não muda o resultado, e
    dois cafés iguais, com dois avisos e dois e-mails, continuam sendo dois.

    Combina: mesmo valor em centavos, mesmo sentido, mesmas parcelas, até 2 dias e mesma origem quando as duas são
    conhecidas. A loja só desempata.

    Exceção: o recibo do e-mail traz o preço da loja, e a fatura traz o que o banco cobrou depois de converter a moeda. Entre
    essas duas fontes, a mesma loja com valor até 10% diferente é certa se houver a linha de IOF; sem ela, vira pergunta.

    Args:
        movs: Cada uma com `kind`, `valor` (Decimal), `data`, `merchant`, `installments`, `account_id`, `card_id` e `source`.
        candidatos: Pendências e lançamentos, com os mesmos campos, `id`, `status` (pending, accepted, ignored ou lancado),
            `fontes` (fontes que já têm comprovante dele) e, opcional, `importado_em` (dias em que veio de outro arquivo).

    Returns:
        Na ordem de `movs`: ``("certo", candidato)``, é o mesmo; ``("talvez", candidato)``, crie a pendência e pergunte;
        ou ``("novo", None)``.
    """
    por_valor: dict = {}
    for c in candidatos:
        por_valor.setdefault(c["valor"], []).append(c)
    possiveis = {n: [c for c in por_valor.get(m["valor"], []) if _serve(m, c)] for n, m in enumerate(movs)
                 if m["valor"] is not None and m["kind"] != "nao_entendi"}
    livres = {n: [c for c in cs if movs[n]["source"] not in c["fontes"]] for n, cs in possiveis.items()}
    por_id = {c["id"]: c for c in candidatos}
    resposta: list[tuple[str, dict | None]] = [("novo", None)] * len(movs)
    usados: set = set()

    def loja(m: dict, c: dict) -> bool | None:
        """A loja combina? None quando uma das duas não tem nome."""
        return _mesma_loja(c["merchant"], m["merchant"]) if c["merchant"] and m["merchant"] else None

    def opcao(n: int, c: dict) -> tuple:
        """Ordem de preferência: vivo e data mais perto. O resto só desempata pelo conteúdo, para dar sempre o mesmo."""
        return (c["status"] == "ignored", abs((c["data"] - movs[n]["data"]).days), str(c["data"]), str(c["merchant"]), str(c.get("occurred_at")), str(c["id"]))

    def fechar(veredito: str, opcoes: dict[int, list[tuple]]) -> None:
        """Casar um a um e guardar a resposta."""
        for n, escolhida in casar_um_a_um({n: o for n, o in opcoes.items() if o}).items():
            resposta[n] = (veredito, por_id[escolhida[-1]])
            usados.add(escolhida[-1])

    def abertas() -> list[int]:
        """Movimentações ainda sem par."""
        return [n for n in livres if resposta[n][0] == "novo"]

    # 1) Certos pela loja.
    fechar("certo", {n: [opcao(n, c) for c in cs if loja(movs[n], c)] for n, cs in livres.items()})
    # 2) Falta o nome de um lado, mas valor, data e cartão combinam, e só um pode ser do outro.
    sobra = {n: [c for c in livres[n] if c["id"] not in usados and c["status"] != "ignored"] for n in abertas()}
    querem: dict = {}
    for n, cs in sobra.items():
        for c in cs:
            querem.setdefault(c["id"], []).append(n)
    fechar("certo", {n: [opcao(n, cs[0])] for n, cs in sobra.items() if len(cs) == 1 and len(querem[cs[0]["id"]]) == 1
                     and loja(movs[n], cs[0]) is None and _mesma_origem(cs[0], movs[n])})
    # 3) Compra internacional: recibo do e-mail x linha da fatura, com valor um pouco diferente e a linha de IOF como prova.
    iofs = [x for x in [*movs, *candidatos] if x["valor"] is not None and "iof" in _palavras(x["merchant"])]
    quase = {n: [c for c in candidatos if c["id"] not in usados and _quase_igual(movs[n], c)] for n in abertas()}
    fechar("certo", {n: [opcao(n, c) for c in cs if _tem_iof(_lado_da_fatura(movs[n], c), iofs)] for n, cs in quase.items()})
    # 4) Dúvidas, só com o que sobrou. Uma ignorada nunca vira pergunta.
    fechar("talvez", {n: [opcao(n, c) for c in livres[n] if c["id"] not in usados and c["status"] != "ignored"] for n in abertas()})
    fechar("talvez", {n: [opcao(n, c) for c in quase.get(n, []) if c["id"] not in usados] for n in abertas()})
    # 5) Dois e-mails podem falar da mesma compra (loja e banco): se o gasto já tem um, pergunta.
    for n in abertas():
        if movs[n]["source"] == "email":
            repetido = next((c for c in sorted(possiveis[n], key=lambda c: opcao(n, c)) if c["status"] != "ignored" and loja(movs[n], c)), None)
            resposta[n] = ("talvez", repetido) if repetido else resposta[n]
    return resposta


def conciliar_conjunto(movs: list[dict], candidatos: list[dict]) -> list[tuple[str, dict | None]]:
    """Dizer, para várias movimentações de uma vez, quais já são gastos conhecidos; as regras estão em `_conciliar_em_ordem`

    A ordem em que elas chegam não muda nada: aqui são postas em ordem fixa, pelo conteúdo, e a resposta volta na ordem pedida.
    """
    ordem = sorted(range(len(movs)), key=lambda n: (str(movs[n]["data"]), str(movs[n]["valor"]), str(movs[n]["merchant"]), movs[n]["kind"],
                                                    str(movs[n]["account_id"]), str(movs[n]["card_id"])))
    resposta: list[tuple[str, dict | None]] = [("novo", None)] * len(movs)
    for n, r in zip(ordem, _conciliar_em_ordem([movs[n] for n in ordem], candidatos)):
        resposta[n] = r
    return resposta


def conciliar(mov: dict, candidatos: list[dict]) -> tuple[str, dict | None]:
    """Conciliar uma movimentação só; ver `conciliar_conjunto`

    Example:
        >>> from decimal import Decimal
        >>> cafe = {"id": "a", "kind": "gasto", "valor": Decimal("8.50"), "data": date(2026, 12, 23), "merchant": "Padaria",
        ...         "installments": 1, "account_id": None, "card_id": "c", "source": "email", "status": "pending", "fontes": set()}
        >>> conciliar(cafe, [cafe])[0], conciliar({**cafe, "valor": Decimal("9")}, [cafe])[0]
        ('certo', 'novo')
    """
    return conciliar_conjunto([mov], candidatos)[0]
