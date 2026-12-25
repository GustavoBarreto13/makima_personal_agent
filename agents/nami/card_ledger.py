"""Conta única do cartão que está no plano de dívidas (spec 092, US 10, FR-071).

"Razão" é o livro onde cada lançamento entra em ordem e muda os saldos. Aqui ele separa a dívida de antes do
plano (antiga) das faturas de compras novas. Início, Minhas dívidas e Cartões usam esta mesma conta, então
nunca mostram valores diferentes para o mesmo cartão.

O plano guarda só o corte (dia e momento em que foi salvo), nunca um saldo. Tudo é refeito a partir dos
lançamentos vivos: apagar, corrigir ou desfazer qualquer um deles já corrige a conta sozinho.

Regra-mãe, sempre: ``dívida antiga + faturas novas - crédito = Despesa - Receita - Transferência`` até hoje.

As funções são puras: não leem banco nem relógio.

Usage:
    from agents.nami.card_ledger import calcular_razao

    razao = calcular_razao(lancamentos, congelado, closing_day=6, hoje=hoje, parcelamentos={})
    razao.antiga, razao.novas, razao.credito
"""

from __future__ import annotations

from calendar import monthrange
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from decimal import Decimal
from typing import Any

# Marca, na própria transferência, de que ela foi feita pela parte do mês do plano.
SOURCE_PLANO = "plano_dividas"
# Marca do acerto interno que tira do atraso uma fatura parcelada (não é dinheiro pago).
SOURCE_PARCELAMENTO = "parcelamento_fatura"

# Uma fatura é identificada por (ano, mês) do fechamento.
ChaveFatura = tuple[int, int]
_ZERO = Decimal(0)


# ─── Calendário das faturas ──────────────────────────────────────────────────

def _clamp_day(year: int, month: int, day: int) -> date:
    """Data com o dia ajustado ao último dia do mês (dia 31 em abril → 30)."""
    return date(year, month, min(day, monthrange(year, month)[1]))


def _add_months(year: int, month: int, k: int) -> tuple[int, int]:
    """Somar `k` meses a (ano, mês), virando o ano quando preciso"""
    idx = year * 12 + (month - 1) + k
    return idx // 12, idx % 12 + 1


def _invoice_key(d: date, closing_day: int) -> ChaveFatura:
    """(ano, mês) do fechamento da fatura que recebe uma compra feita em `d`.

    Compra até o dia de fechamento (inclusive) cai na fatura que fecha neste mês; depois
    dele, na que fecha no mês seguinte.
    """
    if d <= _clamp_day(d.year, d.month, closing_day):
        return d.year, d.month
    return _add_months(d.year, d.month, 1)


def _invoice_dates(key: ChaveFatura, closing_day: int, due_day: int) -> tuple[date, date, date]:
    """(início, fechamento, vencimento) da fatura que fecha no mês `key`.

    O vencimento cai no mesmo mês do fechamento se o dia dele for maior que o do fechamento
    (fecha dia 6, vence dia 13) e no mês seguinte caso contrário (fecha dia 25, vence dia 5).
    """
    y, m = key
    closing = _clamp_day(y, m, closing_day)
    py, pm = _add_months(y, m, -1)
    start = _clamp_day(py, pm, closing_day) + timedelta(days=1)
    dy, dm = (y, m) if due_day > closing_day else _add_months(y, m, 1)
    return start, closing, _clamp_day(dy, dm, due_day)


# ─── O razão ─────────────────────────────────────────────────────────────────

@dataclass
class RazaoCartao:
    """Situação do cartão num dia, separando a dívida antiga das compras novas.

    Os valores são ``Decimal`` (número exato), para a soma nunca perder centavo.

    Attributes:
        antigas: Quanto falta da dívida antiga, por fatura.
        novas: Quanto falta das compras novas, por fatura.
        credito: Sobra de pagamento ou estorno, que abate a próxima compra.
        pago_antigas: Quanto da parte antiga de cada fatura já foi abatido.
        pago_novas: Quanto da parte nova de cada fatura já foi abatido.
        pago_mes: Mês ``AAAA-MM`` → quanto os pagamentos abateram da dívida antiga.
        pago_plano_mes: O mesmo, contando só os pagamentos feitos pelo plano.
        compras_antigas: ID da compra antiga → (fatura dela, valor).
        estornos_antigas: ID do estorno → quanto ele abateu da dívida antiga.
        parcelado_antigas: Fatura → quanto da parte antiga saiu daqui por ter virado parcelamento.
    """

    antigas: dict[ChaveFatura, Decimal] = field(default_factory=dict)
    novas: dict[ChaveFatura, Decimal] = field(default_factory=dict)
    credito: Decimal = _ZERO
    pago_antigas: dict[ChaveFatura, Decimal] = field(default_factory=dict)
    pago_novas: dict[ChaveFatura, Decimal] = field(default_factory=dict)
    pago_mes: dict[str, Decimal] = field(default_factory=dict)
    pago_plano_mes: dict[str, Decimal] = field(default_factory=dict)
    compras_antigas: dict[str, tuple[ChaveFatura, Decimal]] = field(default_factory=dict)
    estornos_antigas: dict[str, Decimal] = field(default_factory=dict)
    parcelado_antigas: dict[ChaveFatura, Decimal] = field(default_factory=dict)

    @property
    def antiga(self) -> Decimal:
        """Total que falta da dívida de antes do plano."""
        return sum(self.antigas.values(), _ZERO)

    @property
    def total_novas(self) -> Decimal:
        """Total que falta das faturas de compras novas."""
        return sum(self.novas.values(), _ZERO)

    def pago_por_fatura(self) -> dict[ChaveFatura, float]:
        """Somar o que foi abatido de cada fatura, juntando as partes antiga e nova."""
        chaves = {*self.pago_antigas, *self.pago_novas}
        return {k: float(self.pago_antigas.get(k, _ZERO) + self.pago_novas.get(k, _ZERO)) for k in chaves}

    def cobertura(self, no_gasto: set[str], mes: str) -> tuple[Decimal, Decimal]:
        """Separar a dívida antiga do início do mês entre compras deste mês e de meses anteriores.

        A compra deste mês já foi descontada do "livre" como gasto. Reservar dinheiro para ela de novo
        cobraria a mesma compra duas vezes.

        Args:
            no_gasto: IDs dos lançamentos do cartão que contam no gasto deste mês.
            mes: Mês do plano, ``AAAA-MM``.

        Returns:
            ``(compras_do_mes, saldo_de_meses_anteriores)``; a soma é a dívida antiga no início do mês.
        """
        inicio_do_mes = self.antiga + self.pago_mes.get(mes, _ZERO)
        por_fatura: dict[ChaveFatura, Decimal] = {}
        for id_, (k, valor) in self.compras_antigas.items():
            if id_ in no_gasto:
                por_fatura[k] = por_fatura.get(k, _ZERO) + valor
        # Compra de fatura parcelada saiu da dívida antiga: agora ela vive nas parcelas novas.
        compras = sum(
            (min(v, self.antigas[k] + self.pago_antigas.get(k, _ZERO) - self.parcelado_antigas.get(k, _ZERO))
             for k, v in por_fatura.items()),
            _ZERO,
        )
        # Estorno já devolveu dinheiro ao "livre", então só o gasto líquido cobre a parte do mês.
        compras -= sum((v for id_, v in self.estornos_antigas.items() if id_ in no_gasto), _ZERO)
        compras = min(max(compras, _ZERO), inicio_do_mes)
        return compras, inicio_do_mes - compras

    def _abater(self, saldo: dict, pago: dict, chaves: list[ChaveFatura], valor: Decimal) -> Decimal:
        """Usar ``valor`` nas faturas ``chaves``, em ordem, e devolver o que sobrou."""
        for k in chaves:
            usado = min(valor, saldo.get(k, _ZERO))
            if usado > 0:
                saldo[k] -= usado
                pago[k] = pago.get(k, _ZERO) + usado
                valor -= usado
        return valor

    def abater_novas(self, chaves: list[ChaveFatura], valor: Decimal) -> Decimal:
        """Abater das faturas novas pedidas; devolve a sobra."""
        return self._abater(self.novas, self.pago_novas, chaves, valor)

    def abater_antigas(self, valor: Decimal, primeiro: ChaveFatura | None = None) -> Decimal:
        """Abater da dívida antiga, da fatura mais velha para a mais nova; devolve a sobra.

        Args:
            valor: Quanto abater.
            primeiro: Fatura que recebe antes das outras (a que foi parcelada).
        """
        chaves = sorted(self.antigas, key=lambda k: (k != primeiro, k))
        return self._abater(self.antigas, self.pago_antigas, chaves, valor)


def _momento(valor: Any) -> datetime | None:
    """Converter texto ISO ou ``datetime`` no momento do lançamento (None se não houver)."""
    if valor is None or isinstance(valor, datetime):
        return valor
    return datetime.fromisoformat(str(valor))


def lancamento_antigo(tx: dict, congelado: dict) -> bool:
    """Dizer se o lançamento já existia quando o plano congelou a dívida do cartão.

    Precisa ter data até o corte E ter sido lançado até aquele momento. Assim, uma compra lançada hoje com
    data de ontem é nova. Lançamento sem o momento gravado vale só pela data.

    Args:
        tx: Lançamento com ``data`` e ``created_at``.
        congelado: Entrada do cartão no plano, com ``congelado_data`` e ``congelado_em``.

    Returns:
        ``True`` se faz parte da dívida antiga.
    """
    if tx["data"] > date.fromisoformat(str(congelado["congelado_data"])[:10]):
        return False
    criado = _momento(tx.get("created_at"))
    return criado is None or criado <= _momento(congelado["congelado_em"])


def _chave_do_id(invoice_id: str | None) -> ChaveFatura | None:
    """Converter ``"AAAA-MM"`` em (ano, mês)."""
    return (int(invoice_id[:4]), int(invoice_id[5:7])) if invoice_id else None


def _abater_antigas_anotando(razao: RazaoCartao, tx: dict, valor: Decimal, alvo: ChaveFatura | None = None) -> Decimal:
    """Abater ``tx`` da dívida antiga anotando o que ``cobertura`` precisa saber; devolve a sobra."""
    antes = dict(razao.pago_antigas)
    sobra = razao.abater_antigas(valor, alvo)
    if tx["tipo"] == "Receita":
        razao.estornos_antigas[tx["id"]] = valor - sobra
    elif (tx.get("source") or "") == SOURCE_PARCELAMENTO:
        for k, pago in razao.pago_antigas.items():
            razao.parcelado_antigas[k] = razao.parcelado_antigas.get(k, _ZERO) + pago - antes.get(k, _ZERO)
    return sobra


def calcular_razao(
    lancamentos: list[dict],
    congelado: dict,
    closing_day: int,
    hoje: date,
    parcelamentos: dict[str, str],
) -> RazaoCartao:
    """Calcular dívida antiga, faturas novas e crédito de um cartão no plano.

    Cada tipo de dinheiro tem a sua ordem:
      * estorno: faturas novas (inclusive a aberta) e depois a dívida antiga;
      * pagamento do plano: dívida antiga e depois as faturas novas;
      * outro pagamento: faturas novas já fechadas no dia dele, dívida antiga e só então a fatura aberta;
      * parcelamento de fatura: a parte nova da fatura parcelada e depois a dívida antiga.

    Args:
        lancamentos: Lançamentos vivos do cartão (``id``, ``tipo``, ``valor``, ``data``, ``created_at``, ``source``).
        congelado: Entrada do cartão no plano, com ``congelado_data`` e ``congelado_em``.
        closing_day: Dia de fechamento da fatura.
        hoje: Dia da conta; o que tem data depois dele ainda não aconteceu.
        parcelamentos: ID do lançamento de acerto → fatura parcelada (``"AAAA-MM"``).

    Returns:
        ``RazaoCartao`` com os saldos do dia.
    """
    razao = RazaoCartao()
    # Ordem do dia a dia: data, depois o momento em que foi lançado; o ID só desempata, para a conta não oscilar.
    vivos = sorted(
        (t for t in lancamentos if t["data"] <= hoje),
        key=lambda t: (t["data"], m.timestamp() if (m := _momento(t.get("created_at"))) else 0.0, str(t["id"])),
    )
    antigos = [t for t in vivos if lancamento_antigo(t, congelado)]
    ids_antigos = {t["id"] for t in antigos}

    # 1) Dívida antiga: primeiro todas as compras de antes do plano, depois tudo que já as tinha abatido.
    for t in antigos:
        if t["tipo"] == "Despesa":
            k = _invoice_key(t["data"], closing_day)
            razao.antigas[k] = razao.antigas.get(k, _ZERO) + Decimal(str(t["valor"]))
            razao.compras_antigas[t["id"]] = (k, Decimal(str(t["valor"])))
    # O acerto de um parcelamento vai antes dos outros, para tirar do atraso a fatura certa.
    for t in sorted(antigos, key=lambda t: t["id"] not in parcelamentos):
        if t["tipo"] != "Despesa":
            alvo = _chave_do_id(parcelamentos.get(t["id"]))
            razao.credito += _abater_antigas_anotando(razao, t, Decimal(str(t["valor"])), alvo)

    # 2) Tudo que veio depois do plano, na ordem em que aconteceu.
    for t in vivos:
        if t["id"] in ids_antigos:
            continue
        valor = Decimal(str(t["valor"]))
        if t["tipo"] == "Despesa":
            k = _invoice_key(t["data"], closing_day)
            razao.novas[k] = razao.novas.get(k, _ZERO) + valor
            # Crédito só existe quando nada está em aberto, então ele abate esta compra.
            razao.credito = razao.abater_novas([k], razao.credito)
            continue

        novas = sorted(razao.novas)
        fonte = t.get("source") or ""
        if t["tipo"] == "Receita":
            sobra = _abater_antigas_anotando(razao, t, razao.abater_novas(novas, valor))
        elif fonte == SOURCE_PARCELAMENTO:
            alvo = _chave_do_id(parcelamentos.get(t["id"]))
            sobra = _abater_antigas_anotando(razao, t, razao.abater_novas([alvo] if alvo else [], valor), alvo)
            sobra = razao.abater_novas(novas, sobra)
        else:
            if fonte == SOURCE_PLANO:
                antes = valor
            else:
                # Na data do pagamento, só cobra antes da dívida antiga a fatura que já tinha fechado.
                fechadas = [k for k in novas if _clamp_day(*k, closing_day) < t["data"]]
                antes = razao.abater_novas(fechadas, valor)
            depois = razao.abater_antigas(antes)
            # Só o que abateu a dívida antiga conta como parte do mês do plano; compra nova já está no gasto.
            if antes > depois:
                mes = f"{t['data'].year}-{t['data'].month:02d}"
                razao.pago_mes[mes] = razao.pago_mes.get(mes, _ZERO) + antes - depois
                if fonte == SOURCE_PLANO:
                    razao.pago_plano_mes[mes] = razao.pago_plano_mes.get(mes, _ZERO) + antes - depois
            sobra = razao.abater_novas(novas, depois)
        razao.credito += sobra
    return razao
