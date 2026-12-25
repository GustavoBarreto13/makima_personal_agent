"""Leitor dos avisos do Nubank e do Itaú: transforma o texto do aviso em dados (spec 092).

É um módulo PURO: não fala com banco, internet nem IA. Recebe texto, devolve um dicionário. O texto vem de fora,
então é tratado só como dado: o máximo que ele consegue é virar uma pendência para o dono conferir.

Regra de ouro: um aviso com movimentação nunca some calado. Por isso a leitura começa procurando a movimentação, e só
depois olha as palavras de descarte ("limite", "saldo", "fatura", "oferta"), que costumam estar no rodapé:

    1. acha o valor da movimentação (o do limite, do saldo e do cashback não conta) e a frase em que ele está
    2. essa frase, com o título, diz o que aconteceu? -> lê os campos; o rodapé não atrapalha
    3. é certeza que nada aconteceu (recusada, código, convite, pagamento de fatura)? -> ignora
    4. ainda vai acontecer ("vence amanhã", "agendado") ou é rendimento, sem nada concluído? -> ignora
    5. tem valor e sinal de movimentação, mas com dúvida? -> "nao_entendi", e o dono decide
    6. sobrou só palavra de descarte? -> ignora

Usage:
    >>> parse_notification("com.nu.production", "Compra aprovada", "Compra de R$ 8,50 em Padaria")["valor"]
    8.5
"""

from __future__ import annotations

import re
from decimal import Decimal

# Nome do pacote (identidade do app no Android). Só estes são lidos.
APP_NUBANK = "com.nu.production"
# ATENÇÃO: o texto real do Itaú ainda não foi visto no celular; as regras seguem formatos públicos.
APP_ITAU = "com.itau"
APPS = (APP_NUBANK, APP_ITAU)

# Tetos de tamanho: um texto gigante não pode travar as buscas nem encher o banco.
MAX_TITULO = 200
MAX_TEXTO = 1000
MAX_LOJA = 80
# Acima disto é quase certo que a leitura falhou; melhor perguntar ao dono.
VALOR_MAXIMO = Decimal("1000000")

# Um número em reais: "1.299,90", "8,50", "25" ou "1299.90".
_NUMERO = r"(\d{1,3}(?:\.\d{3})+(?:,\d{1,2})?|\d+(?:,\d{1,2}|\.\d{2})?)(?![\d])"
# "(?<![A-Za-z])" impede que "US$"/"AR$" seja lido como real.
_REAIS = re.compile(r"(?<![A-Za-z])R\$\s*" + _NUMERO)
# "em 12x" ou "em 12x de R$ 50,00". O que vem depois precisa combinar com parcelamento: em "2X MODAS" é nome de loja.
_PARCELAS = re.compile(
    r"\s*\b(?:parcelad[ao]\s+)?(?:em\s+)?(\d{1,2})\s?x(?=\s*$|\s*[.,;\n]|\s+(?:de|em|no|na|sem|com|aprovad[ao]|realizad[ao])\b)"
    r"(\s+de\s+R\$\s*" + _NUMERO + ")?", re.I)
_FINAL = re.compile(r"\bfinal\s*:?\s*(\d{4})\b", re.I)

# O que já aconteceu de verdade. O trecho "pr[ée]-" evita ler "crédito pré-aprovado" como compra aprovada.
_APROVADA = re.compile(r"\bcompra\b(?:(?!\bn[ãa]o\b)[^\n]){0,80}?(?<!pr[ée]-)(?<!pr[ée]\s)\baprovada\b", re.I)
_RECUSADA = re.compile(r"\b(?:recusad|negad|n[ãa]o\s+(?:foi\s+)?(?:aprovad|autorizad|realizad|conclu[ií]d))", re.I)
_ESTORNO = re.compile(r"\b(?:estorn(?:o|ad[ao])|reembols(?:o|ad[ao])|compra\s+cancelada)\b", re.I)
_COMPRA = re.compile(r"\bcompra\s+(?:de|no valor de|em\s+\d{1,2}\s?x)\b", re.I)
_PIX_SAIU = re.compile(
    r"\b(?:(?:pix|transfer[êe]ncia)\b[^\n.]{0,20}\b(?:enviad[ao]|realizad[ao])|voc[êe]\s+(?:enviou|transferiu))\b", re.I)
_PIX_ENTROU = re.compile(
    r"\b(?:pix|transfer[êe]ncia)\s+recebid[ao]\b|\bvoc[êe]\s+recebeu\s+(?:um|uma)\s+(?:pix|transfer[êe]ncia)\b", re.I)
_BOLETO = re.compile(r"\bboleto\s+pago\b|\bboleto\b[^\n]{0,120}\bfoi\s+pago\b|\bpagamento\s+de\s+boleto\s+realizado\b", re.I)
_NO_CREDITO = re.compile(r"\bcr[ée]dito\b", re.I)
_FATURA = re.compile(r"\bfatura\b", re.I)

# Certeza de que nada novo aconteceu. Pagar a fatura não é gasto novo: as compras dela já foram contadas.
_NADA_NOVO = re.compile(
    r"\bpagamento\b[^\n]{0,40}\b(?:da|de)\s+(?:sua\s+)?fatura\b|\bfatura\s+(?:foi\s+)?paga\b"
    r"|\b(?:c[óo]digo|senha|token)\b[^\n]{0,30}\b\d{4,8}\b"
    # Convite: o verbo vem ANTES da compra ("Faça uma compra..."). Depois dela pode ser o nome da loja.
    r"|^(?:(?!\b(?:compra|pix|pagamento|pago|pagou|d[ée]bito|boleto|saque|recebeu|enviou|movimenta))[^\n]|\n){0,120}?\b(?:fa[çc]a|aproveite|ganhe|concorra|convide|simule)\b", re.I)
# Ainda não aconteceu ("será enviado", "não foi pago"): vira "agendado" antes da leitura, para o verbo não enganar.
_VAI_SER = re.compile(
    r"\b(?:ser[áa]|ser[ãa]o|vai\s+ser|v[ãa]o\s+ser|a\s+ser|para\s+ser|n[ãa]o\s+foi|n[ãa]o\s+est[áa])\s+"
    r"(?:pag[oa]s?|(?:envia|realiza|debita|cobra|efetua|transferi|credita|processa|deposita|conclu[ií])d[oa]s?)\b", re.I)
# Conta a vencer, agendamento e rendimento. "em VENCE TUDO" é nome de loja, por isso o que vem antes importa.
_AINDA_NAO = re.compile(r"(?<!\bem\s)(?<!\bno\s)(?<!\bna\s)\b(?:venc(?:e|em|er[áa]|er[ãa]o|eu|eram)|agendad[oa]s?|agendamento|rend(?:e|eu|eram|endo|imentos?))\b", re.I)
# Verbos de movimentação concluída: com um deles no texto, o aviso nunca é descartado por causa das palavras acima.
_CONCLUIDA = re.compile(
    r"\b(?:pag[oa]s?|pagou|enviou|recebeu|transferiu|sacou|comprou|depositou|(?<!pr[ée]-)(?<!pr[ée]\s)aprovad[oa]s?|"
    r"(?:realiza|efetua|debita|envia|recebi|saca|credita|deposita|cobra|transferi|processa|conclu[ií])d[oa]s?)\b", re.I)
# Palavras que indicam movimentação, mesmo sem dizer direito o que houve.
_SINAL = re.compile(
    r"\b(?:compra|pix|pagamento|pagou|pag[oa]|estorn\w*|reembols\w*|transfer\w*|boleto|d[ée]bito|saque|dep[óo]sito|"
    r"cobran[çc]a|recebeu|enviou|movimenta[çc]\w*)\b", re.I)
_PROMOCAO = re.compile(r"\b(?:oferta|promo[çc][ãa]o|desconto|cashback|cupom|ganhe|aproveite|concorra|at[ée]\s+R\$)", re.I)
# Avisos que não são movimentação (FR-003). Só valem quando não há sinal nenhum de movimentação.
_DESCARTE = re.compile(_PROMOCAO.pattern + r"|\b(?:fatura|limite|saldo|c[óo]digo|senha|token|empr[ée]stimo)\b", re.I)

# Um valor é do rodapé quando o trecho antes dele fala de limite, saldo etc. e não de movimentação.
_ROTULO = re.compile(r"\b(?:limite|saldo|fatura|cashback|desconto|cupom|economi\w+|at[ée]\s*$)", re.I)
_LIMITE_DE_PIX = re.compile(r"\b(?:limite\s+(?:de|do|da|para|no)|ap[óo]s\s+(?:o|a|esta|este|sua|seu))\s+\w+", re.I)
# "Se não foi você..." é instrução de segurança, não recusa.
_CONDICIONAL = re.compile(r"(?:(?<=^)|(?<=[.!?;|\n])|(?<=[.!?;|]\s))(?:se|caso|n[ãa]o\s+reconhece)\b[^.!?;|\n$]*(?=[.!?;|\n]|$)", re.I)
_FIM_DA_FRASE = re.compile(r"\n+|\s\|\s|[.!?;]\s+(?=[A-ZÀ-Ú])|,\s+(?=(?:seu\s+|sua\s+)?(?:limite|saldo)\b)")

# Onde o nome da loja/pessoa termina: detalhe do cartão, verbo que vem depois, data ou frase seguinte.
_FIM_DO_NOME = re.compile(
    r"\s+(?:para|no|com|pelo|usando)\s+(?:o\s+)?(?:seu\s+)?(?:cart[ãa]o|cr[ée]dito|d[ée]bito)\b.*"
    r"|\s+(?:foi|realizad[ao]|aprovad[ao]|estornad[ao]|com\s+sucesso)\b.*"
    r"|\s+(?:na|em)\s+(?:sua\s+)?fatura\b.*"
    r"|\s+em\s+\d{1,2}/\d{1,2}.*|\s+[àa]s\s+\d{1,2}[:h].*"
    r"|[.,;]\s+(?=(?:Toque|Veja|Seu|Sua|Confira|Abra|Limite|Saldo|O|A|Se|Caso|N[ãa]o|Nunca|Aproveite|Ganhe|Pe[çc]a|"
    r"Dispon[íi]vel|Acompanhe|Saiba|Esta|Voc[êe]|Cobrad[ao])\b).*"
    r"|\s+\|\s.*|\s*\n.*", re.I | re.S)


def _valor(bruto: str) -> Decimal | None:
    """Converter "1.299,90" em número; None se for zero ou absurdo

    Example:
        >>> _valor("1.299,90")
        Decimal('1299.90')
    """
    if "," in bruto or re.fullmatch(r"\d{1,3}(?:\.\d{3})+", bruto):
        bruto = bruto.replace(".", "").replace(",", ".")
    numero = Decimal(bruto)
    return numero if 0 < numero <= VALOR_MAXIMO else None


def _nome_depois_de(texto: str, preposicoes: str, inicio: int) -> str | None:
    """Pegar o nome que vem depois de "em", "para" ou "de", já sem o resto da frase"""
    achado = re.compile(r"\s(?:" + preposicoes + r")\s+(?!R\$)", re.I).search(texto, inicio)
    if not achado:
        return None
    nome = _FIM_DO_NOME.sub("", texto[achado.end():], count=1)
    # Junta espaços repetidos e tira a pontuação das pontas.
    nome = re.sub(r"\s+", " ", nome).strip(" .,;:!-|")[:MAX_LOJA].strip()
    return nome or None


def _achar_parcelas(corpo: str) -> re.Match | None:
    """Achar o parcelamento, sem confundir com uma loja chamada "2x"

    "12x de R$ 50" é sempre parcelamento. Só "2x" precisa que a loja apareça em outro lugar do texto: em
    "aprovada em 2x" não sobra loja nenhuma, então "2x" é a própria loja.
    """
    for achado in _PARCELAS.finditer(corpo):
        if not 2 <= int(achado.group(1)) <= 48:
            continue
        sem_ele = corpo[:achado.start()] + corpo[achado.end():]
        tem_em = re.search(r"\bem\s+\d", achado.group(0), re.I)
        if achado.group(2) or (tem_em and re.search(r"\s(?:em|no|na)\s+(?!(?:o\s+)?(?:cart[ãa]o|cr[ée]dito))\S", sem_ele, re.I)):
            return achado
    return None


def _o_que_houve(trecho: str) -> tuple[str, str | None, str] | None:
    """Dizer o que um trecho descreve

    Returns:
        ``(kind, forma, preposições antes do nome)``; `kind` pode ser também "nada" (certeza de que não houve
        movimentação) ou "ainda_nao" (vai vencer, está agendado ou é rendimento). None quando o trecho não fala de
        movimentação.
    """
    duvida = ("nao_entendi", None, "")
    aprovada, fatura = _APROVADA.search(trecho), _FATURA.search(trecho)
    if _RECUSADA.search(trecho):
        # Aprovada E recusada no mesmo trecho (ou uma loja "Negadão"): pergunta.
        return duvida if aprovada else ("nada", None, "")
    trecho = _VAI_SER.sub("agendado", trecho)
    if _ESTORNO.search(trecho):
        return "estorno", "credito", "em|de|no|na"
    if aprovada:
        return "gasto", "debito" if re.search(r"\bd[ée]bito\b", trecho, re.I) else "credito", "em|no|na"
    if _BOLETO.search(trecho):
        return duvida if fatura else ("gasto", "boleto", "para")
    if _PIX_ENTROU.search(trecho):
        return duvida if fatura else ("entrada", "pix", "de")
    if _PIX_SAIU.search(trecho):
        # Pix no crédito sai do cartão; Pix que fala de fatura sem ser no crédito pode ser o pagamento dela.
        if _NO_CREDITO.search(trecho):
            return "gasto", "credito", "para"
        return duvida if fatura else ("gasto", "pix", "para")
    if _NADA_NOVO.search(trecho):
        return "nada", None, ""
    futuro = _AINDA_NAO.search(trecho)
    if compra := _COMPRA.search(trecho):
        if futuro:
            # Depois de "em LOJA" a palavra pode ser do nome da loja: na dúvida, pergunta.
            return duvida if re.search(r"\s(?:em|no|na)\s", trecho[compra.end():futuro.start()], re.I) else ("ainda_nao", None, "")
        debito = re.search(r"\bd[ée]bito\b", trecho, re.I)
        return duvida if _PROMOCAO.search(trecho) else ("gasto", "debito" if debito else "credito", "em|no|na")
    if futuro and not _CONCLUIDA.search(trecho):
        return "ainda_nao", None, ""
    return duvida if _SINAL.search(trecho) else None


def _valores(corpo: str) -> list[re.Match]:
    """Separar os valores da movimentação dos valores de rodapé (limite, saldo, cashback)

    Returns:
        Os valores da movimentação, na ordem do texto.
    """
    bons, anterior = [], 0
    for achado in _REAIS.finditer(corpo):
        # O trecho que explica o valor vai do valor anterior, ou do começo da frase, até ele.
        antes = corpo[anterior:achado.start()]
        antes = _LIMITE_DE_PIX.sub("limite", antes[max((f.end() for f in _FIM_DA_FRASE.finditer(antes)), default=0):])
        if _SINAL.search(antes) or not _ROTULO.search(antes):
            bons.append(achado)
        anterior = achado.end()
    return bons


def parse_notification(app: str | None, titulo: str | None, texto: str | None) -> dict | None:
    """Ler uma notificação de banco e dizer que movimentação ela descreve

    Args:
        app: Pacote do app que notificou. Só os de `APPS` são lidos.
        titulo: Título da notificação.
        texto: Corpo da notificação.

    Returns:
        None quando não é movimentação. Senão ``{kind, valor, merchant, forma, installments, card_last4}``, em que
        `kind` é gasto, entrada, estorno ou nao_entendi, e `valor` é sempre o TOTAL (também em compra parcelada).

    Example:
        >>> parse_notification("com.nu.production", "Oferta", "Ganhe R$ 10,00") is None
        True
    """
    if app not in APPS:
        return None
    if app == APP_ITAU:
        titulo, texto = _ajeitar_itau(titulo), _ajeitar_itau(texto)
    return ler_aviso(titulo, texto)


def _ajeitar_itau(texto: str | None) -> str:
    """Escrever um aviso do Itaú nas palavras que o leitor já conhece

    O Itaú abrevia ("COMPRA APROVADA CARTAO FINAL 1234 R$ 50,00 LOJA 23/12 as 10:31"). Aqui só entram trocas de forma:
    valor e loja continuam os do aviso, e o que não combinar segue para "não entendi bem".

    Example:
        >>> _ajeitar_itau("ITAU: Compra aprovada no cartao final 1234 no valor de R$ 50,00 - PADARIA SOL")
        'Compra aprovada no cartao final 1234 no valor de R$ 50,00 em PADARIA SOL'
    """
    t = str(texto or "")[:MAX_TEXTO].replace("\u00a0", " ")
    t = re.sub(r"^\s*ita[úu](?:\s*unibanco|card)?\s*:\s*", "", t, flags=re.I)
    t = re.sub(r"\br\$", "R$", t, flags=re.I)
    # "cartão ****1234", "cartão com final 1234", "final em 1234" -> "final 1234"
    t = re.sub(r"(?:[*xX•]{2,}\s*|\bfinal\s+(?:em\s+)?|\bterminad[oa]\s+em\s+)(\d{4})\b", r"final \1", t)
    # O nome da loja vem depois do valor, separado por traço, vírgula, "estabelecimento" ou só espaço em maiúsculas.
    t = re.sub(r"(R\$\s*[\d.]*\d(?:,\d{2})?)\s*(?:[-–,;:]\s*)?(?:(?:no|na)\s+)?(?:estabelecimento|local|loja)\s*:?\s+", r"\1 em ", t, flags=re.I)
    if re.search(r"\bcompra\b", t, re.I):
        t = re.sub(r"(R\$\s*[\d.]*\d,\d{2})\s*(?:[-–,]\s*)?(?!(?:EM|NO|NA|DE|FOI|COM|FINAL|DIA|SEU|SUA)\b)(?=[A-Z0-9*][A-Z0-9*&'. ]{2,})", r"\1 em ", t)
    # "em 3x no cartão final 1234 no valor de R$ 300,00 em LOJA": o parcelamento vai para depois da loja, senão o leitor
    # tomaria "cartão final 1234..." pelo nome dela.
    if parcelas := re.search(r"\s+(?:parcelad[ao]\s+)?em\s+(\d{1,2})\s?x(?=\s+(?:no|na|com)\s+(?:o\s+|seu\s+)*cart[ãa]o\b)", t, re.I):
        t = t[:parcelas.start()] + t[parcelas.end():]
        t = re.sub(r"(R\$\s*[\d.]*\d(?:,\d{2})?)(?=\s+em\s)", rf"\1 em {parcelas.group(1)}x", t, count=1)
    # "dia 23/12" e "as 10:31" fecham o nome da loja.
    return re.sub(r"[\s,]+(?:dia\s+|em\s+)?(\d{1,2}/\d{1,2}(?:/\d{2,4})?)", r" em \1", t, flags=re.I).strip()


def ler_aviso(titulo: str | None, texto: str | None) -> dict | None:
    """Ler um texto de banco já reconhecido, venha de notificação ou de e-mail

    Args:
        titulo: Título ou assunto.
        texto: Corpo.

    Returns:
        O mesmo de `parse_notification`.
    """
    # O Android costuma usar o "espaço que não quebra" entre R$ e o número; aqui ele vira espaço comum.
    corpo = str(texto or "")[:MAX_TEXTO].replace("\u00a0", " ").strip()
    cabeca = str(titulo or "")[:MAX_TITULO].replace("\u00a0", " ").strip()

    final = _FINAL.search(f"{cabeca}\n{corpo}")
    corpo = _CONDICIONAL.sub("", corpo)
    bons = _valores(corpo)

    # A frase do valor, com o título, é a que conta. Sem valor útil, olha o texto todo.
    inicio, fim = 0, len(corpo)
    if bons:
        for quebra in _FIM_DA_FRASE.finditer(corpo):
            if quebra.end() <= bons[0].start():
                inicio = quebra.end()
            elif quebra.start() >= bons[0].end():
                fim = quebra.start()
                break
    principal = f"{cabeca}\n{corpo[inicio:fim]}"
    tudo = f"{cabeca}\n{corpo}"
    achado = _o_que_houve(principal) or (_o_que_houve(tudo) if not _DESCARTE.search(principal) else None)
    if achado and achado[0] in ("nao_entendi", "ainda_nao"):
        # "Vence amanhã" pode estar em outra frase, e uma movimentação concluída também: olha o texto todo.
        no_todo = _o_que_houve(tudo)
        if no_todo and no_todo[0] == "ainda_nao":
            return None
        achado = ("nao_entendi", None, "")
    if achado is None:
        # Sem sinal de movimentação: aqui, e só aqui, a palavra de descarte vale.
        if not bons or _DESCARTE.search(principal):
            return None
        achado = ("nao_entendi", None, "")
    kind, forma, nome_apos = achado
    if kind == "nada" or (kind == "nao_entendi" and not bons):
        return None

    valores = [_valor(m.group(1)) for m in bons]
    lido: dict = {
        "kind": kind, "valor": None, "merchant": None, "forma": forma, "installments": 1,
        "card_last4": final.group(1) if final else None,
    }
    if kind == "nao_entendi":
        # Com mais de um valor, não chuta qual é o certo.
        lido["valor"] = float(valores[0]) if len(valores) == 1 and valores[0] else None
        return lido

    trecho, base = corpo[inicio:], bons[0].end() - inicio if bons else 0
    # Compra parcelada: guarda o total. "12x de R$ 50" sem o total escrito vira 12 × 50.
    if kind == "gasto" and forma == "credito" and (parcelas := _achar_parcelas(corpo[inicio:fim])):
        lido["installments"] = int(parcelas.group(1))
        if parcelas.group(2) and bons[0].start() - inicio >= parcelas.start() and valores[0]:
            valores[0] *= lido["installments"]
        # Tira o "12x" do texto antes de procurar o nome da loja.
        trecho = trecho[:parcelas.start()] + trecho[parcelas.end():]
        base = min(base, parcelas.start()) if parcelas.start() < base else base

    # O nome é procurado depois do valor (ou desde o começo, se o valor não está em reais).
    lido["merchant"] = _nome_depois_de(trecho, nome_apos, base)
    valor = valores[0] if valores else None
    if valor is None:
        # Sem valor em reais (moeda estrangeira, por exemplo): o dono completa.
        lido["kind"] = "nao_entendi"
        return lido
    lido["valor"] = float(valor)
    return lido
