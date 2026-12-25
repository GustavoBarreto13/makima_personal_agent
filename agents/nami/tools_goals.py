"""Metas da Nami: juntar, comprar e quitar uma dívida, com Desfazer (spec 092, US 5, FR-029 a FR-037).

A CONTA DO LIVRE e o que é sempre verdade nela estão no topo de ``goal_math`` (feita ali e em
``tools_plan.compute_plan``). Em resumo: "Separei" no valor sugerido não muda o livre; além dele, baixa mês e semana por
igual; tirar da meta e gastar o mesmo valor, em qualquer ordem, não muda nada.

Outras regras de dinheiro:
  * Cada entrada tem um tipo. "separar" guarda. "devolver" volta para o livre e a meta torna a precisar dele. "usar" é a
    compra: lança o gasto junto, conta como caminho andado (a meta não pede esse dinheiro de novo) e só vale enquanto o
    gasto existir. Apagar o gasto no extrato devolve o dinheiro à meta.
  * O guardado nunca fica negativo, nem ao desfazer: dinheiro que já saiu precisa voltar antes.
  * "O que costuma sobrar" desconta antes as parcelas e o plano de dívidas de hoje e as outras metas: o mesmo dinheiro
    nunca é prometido duas vezes.
  * Meta de dívida não guarda dinheiro nem reserva nada: a parte do mês já sai do livre pelo plano de dívidas. O
    progresso é a queda da dívida real, sem segundo lançamento.

Usage:
    from agents.nami.tools_goals import add_to_goal, create_goal, list_goals, undo_goal_action
"""

from __future__ import annotations

import re
import uuid
from calendar import monthrange
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from typing import Any

import psycopg2.errors
import psycopg2.extras

from agents.nami import goal_math as gm
from agents.nami.debt_math import ORDEM_PADRAO, simular_quitacao
from agents.nami.komi_provider import _brl
from agents.nami.schema import com_banco, erro
from agents.nami.tools import _norm, _today_date, _touch_calendar, create_transaction_on_cursor
from agents.nami.tools_credit_cards import _add_months, razao_do_cartao
from agents.nami.tools_inbox import _texto_limpo, cursor_dict

TIPOS = ("juntar", "comprar", "divida")
ICONE_PADRAO = {"juntar": "savings", "comprar": "cart", "divida": "loan"}
MESES_DE_HISTORICO = 3
VALOR_MAXIMO = Decimal("100000000")
# Palavras que não ajudam a achar a meta: "guardei 200 pra minha viagem" procura só por "viagem".
_SEM_PESO = {"a", "o", "as", "os", "de", "da", "do", "das", "dos", "para", "pra", "pro", "meta", "minha", "meu", "na", "no", "e"}
# Campos que uma edição pode mudar, com o tipo de cada um no banco (os valores do Desfazer são texto).
_CAMPOS = {"name": "text", "icon": "text", "valor": "numeric", "data_alvo": "date", "valor_semanal": "numeric",
           "parcelas": "integer", "valor_parcela": "numeric", "archived_at": "timestamptz"}
_ACOES = ("goal_create", "goal_entry", "goal_update")


class _Invalido(ValueError):
    """Dado que a pessoa pode corrigir; o texto vai direto para a tela ou para o chat."""


class _JaSaiu(Exception):
    """O dinheiro que voltaria já saiu da meta; levantar isto cancela tudo que a gravação fez até aqui."""


# ─── Pequenos ajudantes ──────────────────────────────────────────────────────

def _json(valor: Any) -> Any:
    """Trocar ``Decimal`` e datas por tipos que cabem no JSON"""
    if isinstance(valor, dict):
        return {k: _json(v) for k, v in valor.items()}
    if isinstance(valor, (list, tuple)):
        return [_json(v) for v in valor]
    if isinstance(valor, Decimal):
        return float(valor)
    return valor.isoformat() if isinstance(valor, (date, datetime)) else valor


def _reais(valor: Any, *, vazio: bool = False) -> Decimal | None:
    """Conferir um valor em reais; com ``vazio``, zero e nada viram None

    Raises:
        _Invalido: Se não for um número maior que zero.
    """
    if vazio and (valor is None or valor == 0):
        return None
    try:
        numero = gm.dinheiro(valor)
    except (InvalidOperation, ValueError, TypeError):
        raise _Invalido("Não entendi o valor.") from None
    if not numero.is_finite() or not 0 < numero <= VALOR_MAXIMO:
        raise _Invalido("O valor precisa ser maior que zero.")
    return numero


def _dia(valor: str) -> date | None:
    """Ler uma data ``AAAA-MM-DD`` (vazio = None)"""
    if not valor:
        return None
    try:
        return date.fromisoformat(str(valor))
    except ValueError:
        raise _Invalido("A data precisa ser AAAA-MM-DD.") from None


def _nome(valor: Any) -> str:
    """Conferir o nome da meta"""
    nome = re.sub(r"\s+", " ", _texto_limpo(valor)).strip()[:80]
    if not nome:
        raise _Invalido("Falta o nome da meta.")
    return nome


def _parcelado(parcelas: int | None, valor_parcela: Any) -> tuple[int | None, Decimal | None]:
    """Conferir as condições da loja: ou vêm as duas, ou nenhuma"""
    if not parcelas and not valor_parcela:
        return None, None
    if not parcelas or not valor_parcela or not 2 <= int(parcelas) <= 120:
        raise _Invalido("Para comparar, diga em quantas vezes (2 a 120) e o valor de cada uma.")
    return int(parcelas), _reais(valor_parcela)


def _guardar_desfazer(cur: Any, action: str, payload: dict) -> str:
    """Gravar o que a ação fez e devolver o token do Desfazer"""
    token = str(uuid.uuid4())
    cur.execute("INSERT INTO nami_undo (token, action, payload) VALUES (%s, %s, %s)",
                (token, action, psycopg2.extras.Json(payload)))
    return token


def _pedido_repetido(cur: Any, tabela: str, chave: str, request_id: str) -> str | None:
    """Achar o token de um pedido que já foi gravado (toque duplo, reenvio depois de perder a resposta)

    A trava faz o segundo pedido esperar o primeiro terminar, mesmo se os dois chegarem juntos.
    """
    if not request_id:
        return None
    cur.execute("SELECT pg_advisory_xact_lock(hashtext(%s))", (request_id,))
    cur.execute(f"SELECT u.token FROM {tabela} t JOIN nami_undo u ON u.payload->>%s = t.id AND u.action = ANY(%s) "
                "WHERE t.request_id = %s ORDER BY u.seq LIMIT 1", (chave, list(_ACOES), request_id))
    achado = cur.fetchone()
    return achado["token"] if achado else None


# ─── Leitura das metas ───────────────────────────────────────────────────────

# Entradas que valem hoje. "Usar" vive junto com o gasto: some se ele for apagado e segue a data dele se for corrigida.
_VIVAS = """
    SELECT e.id, e.goal_id, e.tipo, e.valor, COALESCE(t.data, e.data) AS data, e.created_at
      FROM nami_goal_entries e
      LEFT JOIN transactions t ON t.id = e.transaction_id
     WHERE NOT e.deleted AND (e.transaction_id IS NULL OR NOT t.deleted)
"""

# `progresso` é o caminho andado: guardado mais o que já virou compra.
_SOMAS = f"""
    SELECT g.*,
           COALESCE(SUM(e.valor), 0) AS guardado,
           COALESCE(-SUM(e.valor) FILTER (WHERE e.tipo = 'usar'), 0) AS usado,
           COALESCE(SUM(e.valor) FILTER (WHERE e.tipo <> 'usar'), 0) AS progresso,
           COALESCE(SUM(e.valor) FILTER (WHERE e.tipo <> 'usar' AND e.data >= %(segunda)s), 0) AS da_semana,
           COALESCE(SUM(e.valor) FILTER (WHERE e.tipo = 'separar' AND e.data >= %(segunda)s), 0) AS separado_semana
      FROM nami_goals g
      LEFT JOIN ({_VIVAS}) e ON e.goal_id = g.id
     WHERE NOT g.deleted
"""


def _ler_metas(cur: Any, hoje: date, arquivadas: bool = False) -> list[dict]:
    """Ler as metas com as somas do que foi separado, a de data mais perto primeiro"""
    cur.execute(f"{_SOMAS} {'' if arquivadas else 'AND g.archived_at IS NULL'} "
                "GROUP BY g.id ORDER BY (g.archived_at IS NOT NULL), g.data_alvo NULLS LAST, g.seq",
                {"segunda": gm.inicio_da_semana(hoje)})
    return [dict(r) for r in cur.fetchall()]


def _falta_na_segunda(meta: dict) -> Decimal:
    """Quanto faltava quando a semana começou: a base do valor da semana, que por isso não muda até domingo"""
    return max(meta["valor"] - (meta["progresso"] - meta["da_semana"]), gm.ZERO)


def _valor_da_semana(meta: dict, hoje: date) -> Decimal:
    """Quanto a meta pede por semana (zero na de dívida, na arquivada e na que já chegou lá)"""
    if meta["tipo"] == "divida" or meta["archived_at"] or meta["progresso"] >= meta["valor"]:
        return gm.ZERO
    return gm.por_semana(_falta_na_segunda(meta), hoje, meta["data_alvo"], meta["valor_semanal"])


def goals_month_effect(year: int, month: int, today: date, since: date | None = None) -> dict:
    """Dizer ao plano do mês quanto foi separado e quanto as metas ainda pedem nesta semana

    Args:
        year: Ano do plano.
        month: Mês do plano.
        today: Hoje em São Paulo.
        since: Dia do "Recomeçar de hoje", só quando ele caiu neste mês. O que foi separado antes dele não conta.

    Returns:
        ``{antes, semana, saiu, devolvido, pedidos: [(id, valor)], metas: {id: linha}}``, com dinheiro em ``Decimal`` e
        sempre positivo. ``saiu`` é o devolvido mais o usado em compra.
    """
    inicio = since or date(year, month, 1)
    fim = date(year, month, monthrange(year, month)[1])
    corrente = (year, month) == (today.year, today.month)
    # Em mês passado tudo é "antes": não existe semana corrente nele.
    segunda = gm.inicio_da_semana(today) if corrente else date.max
    with cursor_dict() as cur:
        # Meta arquivada continua contando: o dinheiro separado neste mês saiu do livre de verdade.
        cur.execute(
            f"""SELECT COALESCE(SUM(e.valor) FILTER (WHERE e.tipo = 'separar' AND e.data < %(segunda)s), 0) AS antes,
                      COALESCE(SUM(e.valor) FILTER (WHERE e.tipo = 'separar' AND e.data >= %(segunda)s), 0) AS semana,
                      COALESCE(-SUM(e.valor) FILTER (WHERE e.tipo <> 'separar'), 0) AS saiu,
                      COALESCE(-SUM(e.valor) FILTER (WHERE e.tipo = 'devolver'), 0) AS devolvido
                 FROM ({_VIVAS}) e JOIN nami_goals g ON g.id = e.goal_id
                WHERE NOT g.deleted AND e.data BETWEEN %(inicio)s AND %(fim)s""",
            {"segunda": segunda, "inicio": inicio, "fim": fim})
        somas = cur.fetchone()
        metas = _ler_metas(cur, today) if corrente else []
    pedidos = []
    for m in metas:
        # Só o que está separado de verdade resolve a semana: desfazer uma parte faz a meta pedir essa parte de novo.
        pede = min(_valor_da_semana(m, today) - m["separado_semana"], m["valor"] - m["progresso"])
        if pede > 0:
            pedidos.append((m["id"], pede))
    return {**somas, "pedidos": pedidos, "metas": {m["id"]: m for m in metas}}


# ─── O que costuma sobrar ────────────────────────────────────────────────────

def _dividas(cur: Any, hoje: date) -> tuple[dict, dict]:
    """Ler as dívidas de verdade e o plano que já existem (só leitura)"""
    from agents.nami.tools_debts import _coletar_dividas

    cur.execute("SELECT * FROM nami_debt_plan WHERE id = 1")
    plano = dict(cur.fetchone() or {"ativo": False})
    return _coletar_dividas(cur, hoje, plano), plano


def _compromisso_com_dividas(coletado: dict, plano: dict) -> Decimal:
    """Somar o que vai para dívidas por mês hoje: parcelas do contrato mais o extra do plano"""
    total = sum((gm.dinheiro(d["valor_por_mes"]) for grupo in ("cartoes", "emprestimos") for d in coletado[grupo]), gm.ZERO)
    total += sum((gm.dinheiro(p["valor_por_mes"]) for p in coletado["pessoas"] if p["tem_agenda"]), gm.ZERO)
    if plano.get("ativo"):
        # O extra não passa do que ainda se deve: no fim do plano ele volta a sobrar.
        aberto = sum((gm.dinheiro(d["saldo"]) for d in coletado["do_plano"] if d["recebe_extra"]), gm.ZERO)
        total += min(gm.dinheiro(plano["extra_mensal"] or 0), aberto)
    return total


def _sobra_mensal(hoje: date) -> dict:
    """Calcular quanto costuma sobrar por mês, já sem as dívidas de hoje e antes de qualquer meta

    Usa a média do livre dos últimos meses fechados. O que foi para dívida nesses meses sai da média e entra pelo
    valor de hoje: assim uma parcela nova conta e uma que acabou não conta. Sem histórico, vale a conta do cadastro.

    Returns:
        ``{valor, origem: "historico" | "cadastro", meses}``.
    """
    from agents.nami.tools_debts import _renda_e_fixas_mensais
    from agents.nami.tools_plan import get_month_plan
    from agents.nami.tools_setup import plan_state

    desde = plan_state()["tracking_since"]
    sobras = []
    for k in range(1, MESES_DE_HISTORICO + 1):
        ano, mes = _add_months(hoje.year, hoje.month, -k)
        # Mês de antes do recomeço (ou o próprio, incompleto) não mostra como a vida é hoje.
        if desde and date(ano, mes, 1) < desde:
            break
        plano_mes = get_month_plan(f"{ano}-{mes:02d}")
        if plano_mes.get("status") == "ok" and plano_mes["renda_recebida"] > 0 and plano_mes["gasto"] > 0:
            # Compra paga com dinheiro de meta não pesa: `metas_separado_mes` não desconta o usado, e o livre já o somou.
            sobras.append((ano, mes, gm.dinheiro(plano_mes["livre"]) + gm.dinheiro(plano_mes["metas_separado_mes"])))

    with cursor_dict() as cur:
        coletado, plano = _dividas(cur, hoje)
        dividas = _compromisso_com_dividas(coletado, plano)
        if sobras:
            total = gm.ZERO
            for ano, mes, sobra in sobras:
                cur.execute(
                    """SELECT COALESCE(SUM(valor), 0) AS pago FROM transactions
                        WHERE deleted = FALSE AND tipo = 'Despesa' AND data BETWEEN %s AND %s
                          AND (loan_id IS NOT NULL OR personal_loan_id IS NOT NULL OR source = 'parcelamento_fatura')""",
                    (date(ano, mes, 1), date(ano, mes, monthrange(ano, mes)[1])))
                total += sobra + gm.dinheiro(cur.fetchone()["pago"])
            valor = total / len(sobras) - dividas
        else:
            renda, fixas = _renda_e_fixas_mensais(cur)
            ano, mes = _add_months(hoje.year, hoje.month, 1)
            cur.execute(
                """SELECT COALESCE(SUM(valor), 0) AS total FROM transactions
                    WHERE deleted = FALSE AND tipo = 'Despesa' AND installment_group_id IS NOT NULL
                      AND COALESCE(source, '') <> 'parcelamento_fatura' AND data BETWEEN %s AND %s""",
                (date(ano, mes, 1), date(ano, mes, monthrange(ano, mes)[1])))
            valor = (gm.dinheiro(renda) - gm.dinheiro(fixas) - gm.dinheiro(cur.fetchone()["total"]) - dividas
                     # O gasto do dia a dia só entra se o dono já o informou no plano de dívidas.
                     - gm.dinheiro(plano.get("gasto_dia_a_dia") or 0))
    return {"valor": max(gm.dinheiro(valor), gm.ZERO), "origem": "historico" if sobras else "cadastro", "meses": len(sobras)}


def _sobra_para(meta_id: str | None, metas: list[dict], sobra: Decimal, hoje: date) -> Decimal:
    """Tirar da sobra o que as outras metas já pedem por mês"""
    outras = sum((_valor_da_semana(m, hoje) for m in metas if m["id"] != meta_id), gm.ZERO)
    return max(sobra - gm.dinheiro(outras * gm.SEMANAS_POR_MES), gm.ZERO)


# ─── Meta de dívida ──────────────────────────────────────────────────────────

def _divida_real(cur: Any, tipo: str, divida_id: str, corte: dict | None, coletado: dict, plano: dict, hoje: date) -> dict:
    """Ler a situação de uma dívida agora

    Returns:
        ``{existe, name, saldo, norm, pagando_hoje}``; ``norm`` é a dívida no formato do ``debt_math`` (None se zerou).
        ``existe`` segue Minhas dívidas: cartão encerrado sai de lá, mas o ``saldo`` continua sendo o que se deve.
    """
    tabela, campo = {"cartao": ("credit_cards", "name"), "emprestimo": ("loans", "name"), "pessoa": ("personal_loans", "person_name")}[tipo]
    apagada = "status <> 'ativo'" if tipo == "cartao" else "COALESCE(deleted, FALSE)"
    cur.execute(f"SELECT {campo} AS name, {apagada} AS apagada FROM {tabela} WHERE id = %s", (divida_id,))
    linha = cur.fetchone()
    existe = linha is not None and not linha["apagada"]
    if linha is None or (not existe and tipo != "cartao"):
        # Cadastro apagado não é dívida paga: não conclui nem comemora.
        return {"existe": False, "name": linha["name"] if linha else "", "saldo": gm.ZERO, "norm": None, "pagando_hoje": gm.ZERO}
    norm = next((d for d in coletado["normalizadas"] if d["tipo"] == tipo and d["id"] == divida_id), None)
    if tipo == "cartao":
        def ler(sql: str, params: dict) -> list[dict]:
            cur.execute(sql, params)
            return [dict(r) for r in cur.fetchall()]

        # A mesma conta de "Minhas dívidas": só o que existia no corte. Compra nova não faz a meta andar para trás.
        saldo = razao_do_cartao(ler, divida_id, corte or {})[0].antiga
        visao = next((c for c in coletado["cartoes"] if c["id"] == divida_id), None)
        if visao:
            # Fatura que o banco parcelou continua sendo dívida, só mudou de forma.
            saldo += gm.dinheiro(visao["saldo_parcelamentos_futuros"])
        elif not existe:
            # Encerrado não aparece em Minhas dívidas, mas as parcelas da fatura continuam vencendo.
            cur.execute("""SELECT COALESCE(SUM(t.valor), 0) AS total FROM card_invoice_plans p
                             JOIN transactions t ON t.installment_group_id = p.installment_group_id
                            WHERE p.card_id = %s AND p.status = 'ativo' AND NOT t.deleted AND t.data > %s""", (divida_id, hoje))
            saldo += gm.dinheiro(cur.fetchone()["total"])
        taxa = visao["taxa_juros_mensal"] if visao else float((corte or {}).get("taxa_juros_mensal") or 0)
        norm = {"id": divida_id, "tipo": "cartao", "name": linha["name"], "saldo": float(saldo),
                "taxa_juros_mensal": taxa, "parcela_minima": 0.0}
    else:
        saldo = gm.dinheiro(norm["saldo"]) if norm else gm.ZERO
    if saldo <= gm.CENTAVO or not existe:
        return {"existe": existe, "name": linha["name"], "saldo": saldo if saldo > gm.CENTAVO else gm.ZERO, "norm": None, "pagando_hoje": gm.ZERO}
    pagando = float(norm["parcela_minima"])
    if plano.get("ativo"):
        sim = simular_quitacao(coletado["do_plano"], float(plano["extra_mensal"] or 0), plano.get("ordem") or ORDEM_PADRAO, hoje)
        pagando = next((c["total_mes_1"] for c in sim["cronograma_dividas"] if (c["tipo"], c["id"]) == (tipo, divida_id)), pagando)
    return {"existe": True, "name": linha["name"], "saldo": saldo, "norm": norm, "pagando_hoje": gm.dinheiro(pagando)}


def _achar_divida(coletado: dict, texto: str) -> dict:
    """Achar uma dívida pelo id ou pelo nome

    Returns:
        A dívida, ou uma resposta com ``status`` (erro ou pergunta) para devolver a quem chamou.
    """
    todas = [*coletado["cartoes"], *coletado["emprestimos"], *coletado["pessoas"]]
    achadas = [d for d in todas if d["id"] == texto] or [d for d in todas if _combina(texto, d["name"])]
    if len(achadas) == 1:
        return achadas[0]
    if not achadas:
        return erro("not_found", "Não achei essa dívida em Minhas dívidas.")
    return _perguntar(achadas)


# ─── Achar a meta pelo nome (chat) ───────────────────────────────────────────

def _combina(procurado: str, nome: str) -> bool:
    """Dizer se um nome falado parece com um nome cadastrado

    Example:
        >>> _combina("minha viagem", "Viagem para o Chile"), _combina("carro", "Viagem")
        (True, False)
    """
    palavras = [p for p in re.findall(r"\w+", _norm(procurado)) if p not in _SEM_PESO]
    cadastradas = re.findall(r"\w+", _norm(nome))
    return bool(palavras) and all(any(c.startswith(p) for c in cadastradas) for p in palavras)


def _perguntar(opcoes: list[dict]) -> dict:
    """Montar a pergunta quando mais de um nome combina"""
    return {"status": "needs_choice", "message": "Achei mais de uma. Qual delas?",
            "options": [{"id": o["id"], "name": o["name"], "tipo": o["tipo"]} for o in opcoes]}


def _achar_meta(cur: Any, texto: str, *, arquivadas: bool = False) -> dict:
    """Achar e travar uma meta pelo id ou pelo nome

    Dois nomes parecidos sempre viram pergunta, mesmo se um for igual: "viagem" pode ser "Viagem" ou "Viagem de julho".

    Returns:
        A linha da meta, ou uma resposta com ``status`` para devolver a quem chamou.
    """
    texto = _texto_limpo(texto).strip()
    cur.execute("SELECT * FROM nami_goals WHERE id = %s AND NOT deleted FOR UPDATE", (texto,))
    if linha := cur.fetchone():
        return dict(linha)
    cur.execute(f"SELECT id, name, tipo FROM nami_goals WHERE NOT deleted {'' if arquivadas else 'AND archived_at IS NULL'} ORDER BY seq")
    achadas = [r for r in cur.fetchall() if _combina(texto, r["name"])]
    if not achadas:
        return erro("not_found", "Não achei essa meta. Peça a lista de metas para ver os nomes.")
    if len(achadas) > 1:
        return _perguntar(achadas)
    cur.execute("SELECT * FROM nami_goals WHERE id = %s FOR UPDATE", (achadas[0]["id"],))
    return dict(cur.fetchone())


# ─── Montar a resposta ───────────────────────────────────────────────────────

def _ver_divida(meta: dict, real: dict, hoje: date, valores: list[float] | None = None) -> dict:
    """Montar a parte de dívida de uma meta: saldo real e os dois caminhos"""
    caminhos = gm.caminhos_da_divida(real["norm"], float(real["pagando_hoje"]), hoje, valores) if real["norm"] else None
    return {"tipo": meta["divida_tipo"], "id": meta["divida_id"], "name": real["name"], "existe": real["existe"], "saldo": real["saldo"],
            "pagando_hoje": real["pagando_hoje"], "caminhos": caminhos}


def _ver_meta(meta: dict, hoje: date, metas: list[dict], sobra: Decimal, reservas: dict, real: dict | None) -> dict:
    """Montar uma meta como a tela e o chat mostram"""
    comum = {k: meta[k] for k in ("id", "tipo", "name", "icon", "valor", "data_alvo", "valor_semanal", "trip_id")}
    guardado, progresso, falta = meta["guardado"], meta["progresso"], max(meta["valor"] - meta["progresso"], gm.ZERO)
    pronta = falta == 0
    if real is not None:
        conhecida = real["existe"] or real["saldo"] > 0
        guardado = progresso = max(meta["valor"] - real["saldo"], gm.ZERO) if conhecida else gm.ZERO
        falta = real["saldo"]
        # Encerrar o cartão depois de quitar (e comemorar) não apaga a conquista; encerrar sem isso nunca conclui.
        pronta = real["saldo"] == 0 and (real["existe"] or meta["celebrated_at"] is not None)
    cabe = gm.conferir_se_cabe(
        gm.ZERO if pronta or real is not None else _falta_na_segunda(meta), hoje, meta["data_alvo"], meta["valor_semanal"],
        _sobra_para(meta["id"], metas, sobra, hoje))
    if pronta:
        situacao = "pronta"
    elif real is not None:
        situacao = "andando" if real["existe"] else "sem_divida"
    elif meta["data_alvo"] and meta["data_alvo"] < hoje:
        situacao = "escolher_data"
    else:
        situacao = "andando" if cabe["por_semana"] else "sem_ritmo"
    if real is not None or situacao in ("escolher_data", "sem_ritmo"):
        # Sem valor por semana não há o que caber: a estimativa sairia de um número que não existe.
        cabe = {**cabe, "cabe": True, "saidas": None, "data_estimada": None}
    compra = None
    if meta["tipo"] == "comprar" and meta["parcelas"]:
        compra = gm.comparar_compra(meta["valor"], meta["parcelas"], meta["valor_parcela"], _sobra_para(meta["id"], metas, sobra, hoje))
    return {
        **comum, **cabe, "guardado": guardado, "usado": meta["usado"], "falta": falta, "situacao": situacao,
        # Para baixo: 99,9% não pode aparecer como 100% antes da hora.
        "pct": 100 if pronta else min(int(progresso * 100 / meta["valor"]), 99),
        "comemorar": pronta and meta["celebrated_at"] is None and meta["archived_at"] is None,
        "arquivada": meta["archived_at"] is not None,
        "sugestao_semana": reservas.get(meta["id"], 0),
        "compra": compra, "divida": _ver_divida(meta, real, hoje) if real is not None else None,
    }


def _montar(ids: list[str] | None = None, arquivadas: bool = False) -> dict:
    """Montar as metas com os números do livre, todos do mesmo ``get_month_plan`` do Início"""
    from agents.nami.tools_plan import get_month_plan

    hoje = _today_date()
    plano_mes = get_month_plan("")
    if plano_mes.get("status") != "ok":
        return plano_mes
    sobra = _sobra_mensal(hoje)
    reservas = {m["id"]: m["valor"] for m in plano_mes["metas_semana"]}
    with cursor_dict() as cur:
        ativas = _ler_metas(cur, hoje)
        mostrar = _ler_metas(cur, hoje, arquivadas=True) if arquivadas or ids else ativas
        coletado, plano = _dividas(cur, hoje) if any(m["tipo"] == "divida" for m in mostrar) else ({}, {})
        vistas = []
        for m in mostrar:
            if ids is not None and m["id"] not in ids:
                continue
            real = _divida_real(cur, m["divida_tipo"], m["divida_id"], m["divida_corte"], coletado, plano, hoje) if m["tipo"] == "divida" else None
            vistas.append(_ver_meta(m, hoje, ativas, sobra["valor"], reservas, real))
    return {
        "status": "ok", "metas": vistas, "sobra": {**sobra, "por_semana": gm.dinheiro(sobra["valor"] / gm.SEMANAS_POR_MES)},
        "livre_semana": plano_mes["livre_semana"], "livre_mes": plano_mes["livre"],
        "reservado_semana": plano_mes["reservado_metas_semana"], "separado_mes": plano_mes["metas_separado_mes"],
    }


def _resposta(meta_id: str, message: str, token: str) -> dict:
    """Devolver a meta como ficou, os dois livres e o recibo do Desfazer"""
    vista = _montar([meta_id])
    if vista.get("status") != "ok" or not vista["metas"]:
        # Já está gravado: a leitura que falhou não pode esconder o Desfazer.
        return {"status": "ok", "message": message, "undo_token": token, "meta": None}
    return _json({"status": "ok", "message": message, "undo_token": token, "meta": vista["metas"][0],
                  "livre_semana": vista["livre_semana"], "livre_mes": vista["livre_mes"]})


# ─── Tools públicas ──────────────────────────────────────────────────────────

@com_banco
def list_goals(incluir_arquivadas: bool = False) -> dict:
    """Lista as metas de dinheiro (juntar, comprar, quitar dívida) com quanto já foi, quanto falta e o valor por semana.

    Use para "como está a viagem?" e "quais são minhas metas?". Se `cabe` for falso, mostre as duas saídas de `saidas`
    sem cobrar. `situacao="escolher_data"` quer dizer só que a data passou: ofereça escolher outra, sem falar em atraso.
    Com `comemorar=true`, comemore.

    Args:
        incluir_arquivadas: Traz também as metas arquivadas.

    Returns:
        {"status": "ok", "metas": [...], "sobra": {valor, por_semana, origem, meses}, "livre_semana", "livre_mes",
        "reservado_semana", "separado_mes"}. `sobra` é o que costuma sobrar por mês, já sem as dívidas.
    """
    return _json(_montar(arquivadas=incluir_arquivadas))


@com_banco
def get_goal(goal: str) -> dict:
    """Mostra uma meta de dinheiro em detalhe, com as últimas vezes em que algo foi separado ou tirado.

    Args:
        goal: Id ou nome da meta.

    Returns:
        {"status": "ok", "meta": {...}, "movimentos": [{id, tipo, valor, data}], "orcamento_viagem"}. Com dois nomes parecidos,
        volta `status="needs_choice"` e `options`: pergunte qual é.
    """
    with cursor_dict() as cur:
        meta = _achar_meta(cur, goal, arquivadas=True)
        if "status" in meta:
            return meta
        cur.execute(f"SELECT id, tipo, valor, data FROM ({_VIVAS}) e WHERE goal_id = %s "
                    "ORDER BY data DESC, created_at DESC LIMIT 20", (meta["id"],))
        movimentos = [dict(r) for r in cur.fetchall()]
    vista = _montar([meta["id"]])
    if vista.get("status") != "ok":
        return vista
    orcamento = None
    if meta["trip_id"]:
        from agents.yato.tools import get_trip_budget

        viagem = get_trip_budget(meta["trip_id"])
        orcamento = viagem.get("total_estimated") or None
    return _json({"status": "ok", "meta": vista["metas"][0], "movimentos": movimentos, "orcamento_viagem": orcamento,
                  "livre_semana": vista["livre_semana"], "livre_mes": vista["livre_mes"]})


@com_banco
def simulate_goal(
    valor: float = 0, data_alvo: str = "", valor_semanal: float = 0, goal: str = "", parcelas: int = 0,
    valor_parcela: float = 0, divida: str = "", pagamentos: list[float] | None = None,
) -> dict:
    """Simula uma meta sem gravar nada: quanto por semana, em que dia chega e se cabe no que costuma sobrar.

    Args:
        valor: Quanto quer juntar (ou o preço à vista).
        data_alvo: Data "AAAA-MM-DD"; vazio = sem data.
        valor_semanal: Quanto consegue guardar por semana, na meta sem data.
        goal: Id ou nome de uma meta que já existe, para testar uma mudança nela.
        parcelas: Compra: em quantas vezes a loja divide, para comparar com pagar à vista.
        valor_parcela: Compra: valor de cada parcela.
        divida: Id ou nome de uma dívida, para ver em que mês ela acaba pagando dois valores.
        pagamentos: Dois valores por mês para comparar na dívida; vazio = a Nami sugere.

    Returns:
        {"status": "ok", "por_semana", "por_mes", "cabe", "saidas", "data_estimada", "compra", "divida"}.
    """
    hoje = _today_date()
    try:
        if pagamentos is not None and len(pagamentos) != 2:
            raise _Invalido("Diga dois valores de pagamento para comparar.")
        valores = [float(_reais(p)) for p in pagamentos] if pagamentos else None
        alvo, semanal = _dia(data_alvo), _reais(valor_semanal, vazio=True)
        vezes, cada = _parcelado(parcelas, valor_parcela)
        with cursor_dict() as cur:
            atual = _achar_meta(cur, goal) if goal else None
            if atual and "status" in atual:
                return atual
            if divida or (atual and atual["tipo"] == "divida"):
                coletado, plano = _dividas(cur, hoje)
                if atual and atual["tipo"] == "divida":
                    ref = atual
                else:
                    achada = _achar_divida(coletado, divida)
                    if "status" in achada:
                        return achada
                    ref = {"divida_tipo": achada["tipo"], "divida_id": achada["id"], "divida_corte": _corte(cur, achada, plano, hoje)}
                real = _divida_real(cur, ref["divida_tipo"], ref["divida_id"], ref["divida_corte"], coletado, plano, hoje)
                return _json({"status": "ok", "divida": _ver_divida(ref, real, hoje, valores)})
            ativas = _ler_metas(cur, hoje)
        total = _reais(valor if valor or not atual else atual["valor"])
        linha = next((m for m in ativas if atual and m["id"] == atual["id"]), None)
        falta = max(total - (linha["progresso"] - linha["da_semana"]), gm.ZERO) if linha else total
        if alvo and alvo < hoje:
            raise _Invalido("Escolha uma data de hoje em diante.")
    except _Invalido as exc:
        return erro("invalid", str(exc))
    sobra = _sobra_mensal(hoje)
    livre = _sobra_para(atual["id"] if atual else None, ativas, sobra["valor"], hoje)
    cabe = gm.conferir_se_cabe(falta, hoje, alvo, semanal, livre)
    return _json({"status": "ok", "falta": falta, **cabe, "sobra": sobra,
                  "compra": gm.comparar_compra(total, vezes, cada, livre) if vezes else None, "divida": None})


def _corte(cur: Any, divida: dict, plano: dict, hoje: date) -> dict | None:
    """Definir o corte do cartão: o do plano de dívidas, se ele já tem um, ou o momento de agora"""
    if divida["tipo"] != "cartao":
        return None
    if plano.get("ativo") and (do_plano := (plano.get("cartoes_congelados") or {}).get(divida["id"])):
        return do_plano
    cur.execute("SELECT NOW() AS agora")
    return {"name": divida["name"], "taxa_juros_mensal": divida["taxa_juros_mensal"], "congelado_data": hoje.isoformat(),
            "congelado_em": cur.fetchone()["agora"].isoformat()}


def _da_viagem(trip_id: str, hoje: date) -> dict:
    """Ler nome, orçamento e data de uma viagem da Yato para virar meta"""
    from agents.yato.tools import get_trip, get_trip_budget

    viagem, orcamento = get_trip(trip_id), get_trip_budget(trip_id)
    if viagem.get("status") != "ok" or orcamento.get("status") != "ok":
        return erro("not_found", "Não achei essa viagem.")
    if orcamento["total_estimated"] <= 0:
        return erro("invalid", "Essa viagem ainda não tem orçamento. Preencha o orçamento na Yato e volte aqui.")
    dados = viagem["trip"]
    partida = date.fromisoformat(str(dados["start_date"])[:10])
    return {"name": dados.get("title") or f"Viagem para {dados['city']}", "valor": orcamento["total_estimated"],
            "data": partida if partida >= hoje else None}


@com_banco
def create_goal(
    name: str = "", valor: float = 0, tipo: str = "juntar", data_alvo: str = "", valor_semanal: float = 0, icon: str = "",
    parcelas: int = 0, valor_parcela: float = 0, divida: str = "", trip_id: str = "", request_id: str = "",
) -> dict:
    """Cria uma meta de dinheiro: juntar, comprar algo ou quitar uma dívida. Não lança gasto.

    Args:
        name: Nome da meta (opcional com `divida` ou `trip_id`).
        valor: Quanto quer juntar. Na dívida, vem sozinho da dívida real; na viagem, do orçamento.
        tipo: "juntar", "comprar" ou "divida".
        data_alvo: Data "AAAA-MM-DD", opcional.
        valor_semanal: Sem data: quanto consegue guardar por semana, opcional.
        icon: Nome do ícone, opcional.
        parcelas: Compra: em quantas vezes a loja divide (para comparar com pagar à vista).
        valor_parcela: Compra: valor de cada parcela.
        divida: Id ou nome da dívida, quando tipo="divida".
        trip_id: Id de uma viagem da Yato, para criar a meta com o orçamento dela.
        request_id: Identificador do pedido; repetir o mesmo não cria duas metas.

    Returns:
        {"status": "ok", "meta", "message", "undo_token", "livre_semana", "livre_mes"}. Se `meta.cabe` for falso, ofereça
        as duas saídas. Para desfazer, use undo_goal_action.
    """
    hoje = _today_date()
    request_id = _texto_limpo(request_id)[:100]
    trip_id, divida = _texto_limpo(trip_id).strip(), _texto_limpo(divida).strip()
    try:
        if tipo not in TIPOS:
            raise _Invalido("O tipo da meta é juntar, comprar ou divida.")
        alvo, semanal = _dia(data_alvo), _reais(valor_semanal, vazio=True)
        vezes, cada = _parcelado(parcelas, valor_parcela) if tipo == "comprar" else (None, None)
        if alvo and alvo < hoje:
            raise _Invalido("Escolha uma data de hoje em diante.")
        if trip_id and tipo != "divida":
            viagem = _da_viagem(trip_id, hoje)
            if "status" in viagem:
                return viagem
            name, valor, alvo = name or viagem["name"], valor or viagem["valor"], alvo or viagem["data"]
        corte, divida_tipo, divida_id = None, None, None
        with cursor_dict() as cur:
            if repetido := _pedido_repetido(cur, "nami_goals", "goal_id", request_id):
                cur.execute("SELECT id FROM nami_goals WHERE request_id = %s", (request_id,))
                meta_id, token = cur.fetchone()["id"], repetido
            else:
                if tipo == "divida":
                    coletado, plano = _dividas(cur, hoje)
                    achada = _achar_divida(coletado, divida)
                    if "status" in achada:
                        return achada
                    divida_tipo, divida_id = achada["tipo"], achada["id"]
                    corte = _corte(cur, achada, plano, hoje)
                    real = _divida_real(cur, divida_tipo, divida_id, corte, coletado, plano, hoje)
                    if real["saldo"] <= 0:
                        return erro("invalid", "Essa dívida já está zerada.")
                    # Data e valor por semana não valem aqui: quem anda com a dívida é o pagamento dela.
                    name, valor, alvo, semanal = name or f"Quitar {achada['name']}", real["saldo"], None, None
                meta_id = str(uuid.uuid4())
                cur.execute(
                    """INSERT INTO nami_goals (id, tipo, name, icon, valor, data_alvo, valor_semanal, parcelas, valor_parcela,
                                               divida_tipo, divida_id, divida_corte, trip_id, request_id)
                       VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)""",
                    (meta_id, tipo, _nome(name), _texto_limpo(icon)[:40] or ("trip" if trip_id else ICONE_PADRAO[tipo]), _reais(valor),
                     alvo, None if alvo else semanal, vezes, cada, divida_tipo, divida_id,
                     psycopg2.extras.Json(corte) if corte else None, trip_id or None, request_id or None))
                token = _guardar_desfazer(cur, "goal_create", {"goal_id": meta_id})
    except _Invalido as exc:
        return erro("invalid", str(exc))
    except psycopg2.errors.UniqueViolation:
        return erro("conflict", f"Já existe uma meta para essa {'viagem' if trip_id else 'dívida'}.")
    return _resposta(meta_id, "Meta criada.", token)


def _guardado_vivo(cur: Any, meta_id: str) -> Decimal:
    """Somar quanto há guardado na meta agora"""
    cur.execute(f"SELECT COALESCE(SUM(valor), 0) AS total FROM ({_VIVAS}) e WHERE goal_id = %s", (meta_id,))
    return cur.fetchone()["total"]


def _movimentar(tipo: str, goal: str, valor: float, data: str, request_id: str, encerrar: bool = False, gasto: dict | None = None) -> dict:
    """Gravar dinheiro que entrou na meta ou saiu dela, uma vez só por pedido

    Args:
        tipo: "separar", "devolver" ou "usar" (este lança também o gasto, na mesma gravação).
        goal: Id ou nome da meta.
        valor: Quanto; ao tirar, zero quer dizer tudo que está guardado.
        data: Dia "AAAA-MM-DD"; vazio = hoje.
        request_id: Identificador do pedido.
        encerrar: Arquiva a meta junto.
        gasto: No "usar", ``{name, categoria, conta, card_id}`` do lançamento.

    Returns:
        A resposta padrão das ações de meta.
    """
    hoje, tirar = _today_date(), tipo != "separar"
    request_id = _texto_limpo(request_id)[:100]
    try:
        dia = _dia(data) or hoje
        if dia > hoje:
            raise _Invalido("A data não pode ser no futuro.")
        quanto = _reais(valor, vazio=tirar)
        with cursor_dict() as cur:
            repetido = _pedido_repetido(cur, "nami_goal_entries", "entry_id", request_id)
            meta = _achar_meta(cur, goal, arquivadas=bool(repetido))
            if "status" in meta:
                return meta
            if repetido:
                token = repetido
            else:
                if meta["tipo"] == "divida":
                    raise _Invalido("Nesta meta o progresso anda sozinho: registre o pagamento em Minhas dívidas.")
                if meta["archived_at"]:
                    raise _Invalido("Essa meta está arquivada. Traga ela de volta primeiro.")
                if tirar:
                    guardado = _guardado_vivo(cur, meta["id"])
                    quanto = quanto or guardado
                    if guardado <= 0 or quanto > guardado:
                        raise _Invalido("Não há esse valor guardado nesta meta.")
                transacao = _lancar_gasto(cur, meta, quanto, dia, gasto or {}) if tipo == "usar" else None
                entrada = str(uuid.uuid4())
                cur.execute("INSERT INTO nami_goal_entries (id, goal_id, tipo, valor, data, transaction_id, request_id) VALUES (%s, %s, %s, %s, %s, %s, %s)",
                            (entrada, meta["id"], tipo, -quanto if tirar else quanto, dia, transacao, request_id or None))
                mudancas = _mudar(cur, meta, {"archived_at": datetime.now().astimezone()}) if encerrar else {}
                token = _guardar_desfazer(cur, "goal_entry", {"goal_id": meta["id"], "entry_id": entrada, "transaction_id": transacao, "mudancas": mudancas})
    except _Invalido as exc:
        return erro("invalid", str(exc))
    if tipo == "usar":
        _touch_calendar()
    feito = {"separar": "Separado para", "devolver": "Tirado de", "usar": "Compra lançada com o dinheiro de"}[tipo]
    return _resposta(meta["id"], f"{feito} {meta['name']}.", token)


def _lancar_gasto(cur: Any, meta: dict, valor: Decimal, dia: date, gasto: dict) -> str:
    """Lançar o gasto do "Usei" no mesmo cursor e devolver o id dele

    Raises:
        _Invalido: Se faltar de onde o dinheiro saiu, ou se a conta, o cartão ou a categoria não existirem.
    """
    conta, card_id = _texto_limpo(gasto.get("conta")).strip(), _texto_limpo(gasto.get("card_id")).strip()
    if card_id:
        cur.execute("SELECT name FROM credit_cards WHERE id = %s AND status = 'ativo'", (card_id,))
        cartao = cur.fetchone()
        if cartao is None:
            raise _Invalido("Não achei esse cartão.")
        conta = cartao["name"]
    elif not conta:
        raise _Invalido("Diga de onde o dinheiro saiu: qual conta ou cartão.")
    r = create_transaction_on_cursor(
        cur, name=_nome(gasto.get("name") or meta["name"]), valor=float(valor), tipo="Despesa",
        categoria=gasto.get("categoria") or ("Viagem" if meta["trip_id"] else "Inbox"), conta=conta, card_id=card_id,
        data=dia.isoformat(), source="meta")
    if r["status"] != "ok":
        raise _Invalido(r["message"])
    return r["id"]


@com_banco
def add_to_goal(goal: str, valor: float, data: str = "", request_id: str = "") -> dict:
    """Registra dinheiro separado para uma meta ("Separei", "guardei 200 pra viagem"). Não é gasto nem transferência.

    Args:
        goal: Id ou nome da meta, como a pessoa falou.
        valor: Quanto foi separado, em reais.
        data: Dia "AAAA-MM-DD"; vazio = hoje.
        request_id: Identificador do pedido; repetir o mesmo não separa duas vezes.

    Returns:
        {"status": "ok", "meta", "message", "undo_token", "livre_semana", "livre_mes"}. Com dois nomes parecidos, volta
        `status="needs_choice"` e nada é gravado: pergunte qual e chame de novo com o `id`.
    """
    return _movimentar("separar", goal, valor, data, request_id)


@com_banco
def use_goal_money(
    goal: str, valor: float = 0, conta: str = "", card_id: str = "", name: str = "", categoria: str = "", encerrar: bool = False,
    data: str = "", request_id: str = "",
) -> dict:
    """Registra "usei o dinheiro da meta": lança o gasto e tira da meta de uma vez só. O livre não muda.

    Use quando a pessoa comprou o que queria com o dinheiro guardado ("comprei o notebook com o que juntei"). NÃO chame
    create_transaction junto: o gasto já é lançado aqui.

    Args:
        goal: Id ou nome da meta.
        valor: Quanto usou; 0 = tudo que está guardado.
        conta: Conta de onde o dinheiro saiu.
        card_id: Id do cartão, se foi no crédito (no lugar de `conta`).
        name: Nome do gasto; vazio = nome da meta.
        categoria: Categoria do gasto; vazio = Viagem na meta de viagem, Inbox nas outras.
        encerrar: True quando a meta foi cumprida e pode ser arquivada.
        data: Dia da compra "AAAA-MM-DD"; vazio = hoje.
        request_id: Identificador do pedido; repetir o mesmo não lança duas vezes.

    Returns:
        O mesmo formato de add_to_goal. Um undo_goal_action só desfaz o gasto e a retirada.
    """
    return _movimentar("usar", goal, valor, data, request_id, encerrar, {"name": name, "categoria": categoria, "conta": conta, "card_id": card_id})


@com_banco
def take_from_goal(goal: str, valor: float = 0, encerrar: bool = False, data: str = "", request_id: str = "") -> dict:
    """Tira dinheiro de uma meta e devolve para o livre, sem compra ("precisei de 100 da viagem", "desisti da moto").

    Se a pessoa comprou o que queria, use use_goal_money.

    Args:
        goal: Id ou nome da meta.
        valor: Quanto tirar; 0 = tudo que está guardado.
        encerrar: True quando a pessoa não quer mais a meta e ela pode ser arquivada.
        data: Dia "AAAA-MM-DD"; vazio = hoje.
        request_id: Identificador do pedido; repetir o mesmo não tira duas vezes.

    Returns:
        O mesmo formato de add_to_goal, com `undo_token`.
    """
    return _movimentar("devolver", goal, valor, data, request_id, encerrar)


def _mudar(cur: Any, meta: dict, novos: dict) -> dict:
    """Gravar os campos que mudaram e devolver ``{campo: {antes, depois}}`` em texto"""
    def texto(v: Any) -> str | None:
        return None if v is None else v.isoformat() if isinstance(v, (date, datetime)) else str(v)

    mudancas = {}
    for campo, valor in novos.items():
        assert campo in _CAMPOS
        if meta[campo] != valor:
            cur.execute(f"UPDATE nami_goals SET {campo} = %s WHERE id = %s", (valor, meta["id"]))
            mudancas[campo] = {"antes": texto(meta[campo]), "depois": texto(valor)}
    return mudancas


@com_banco
def update_goal(
    goal: str, name: str = "", valor: float = 0, data_alvo: str = "", valor_semanal: float | None = None, icon: str = "",
    parcelas: int | None = None, valor_parcela: float | None = None,
) -> dict:
    """Edita uma meta. Só muda o que for informado; o valor por semana é recalculado a partir de hoje.

    Args:
        goal: Id ou nome da meta.
        name: Nome novo.
        valor: Valor novo.
        data_alvo: Data nova "AAAA-MM-DD", ou "sem_data" para tirar a data.
        valor_semanal: Quanto guardar por semana na meta sem data (tira a data); 0 = separar quando der.
        icon: Ícone novo.
        parcelas: Compra: em quantas vezes; 0 tira a comparação.
        valor_parcela: Compra: valor de cada parcela.

    Returns:
        {"status": "ok", "meta", "message", "undo_token"}.
    """
    hoje = _today_date()
    try:
        novos: dict[str, Any] = {}
        if name:
            novos["name"] = _nome(name)
        if icon:
            novos["icon"] = _texto_limpo(icon)[:40]
        if valor:
            novos["valor"] = _reais(valor)
        if valor_semanal is not None:
            novos |= {"valor_semanal": _reais(valor_semanal, vazio=True), "data_alvo": None}
        if data_alvo:
            novos["data_alvo"] = None if data_alvo == "sem_data" else _dia(data_alvo)
            if novos["data_alvo"] and novos["data_alvo"] < hoje:
                raise _Invalido("Escolha uma data de hoje em diante.")
            if novos["data_alvo"]:
                # A data manda no valor da semana: o valor antigo não pode voltar sozinho se a data sair depois.
                novos["valor_semanal"] = None
        if parcelas is not None or valor_parcela is not None:
            novos["parcelas"], novos["valor_parcela"] = _parcelado(parcelas, valor_parcela)
        with cursor_dict() as cur:
            meta = _achar_meta(cur, goal)
            if "status" in meta:
                return meta
            if meta["tipo"] == "divida" and novos.keys() - {"name", "icon"}:
                raise _Invalido("O valor desta meta vem da dívida real. Aqui dá para mudar o nome e o ícone.")
            mudancas = _mudar(cur, meta, novos)
            token = _guardar_desfazer(cur, "goal_update", {"goal_id": meta["id"], "mudancas": mudancas})
    except _Invalido as exc:
        return erro("invalid", str(exc))
    return _resposta(meta["id"], "Meta atualizada.", token)


@com_banco
def archive_goal(goal: str, arquivar: bool = True) -> dict:
    """Arquiva uma meta (ou traz de volta). O que já foi separado continua separado; para devolver, use take_from_goal.

    Args:
        goal: Id ou nome da meta.
        arquivar: False traz a meta de volta para a lista.

    Returns:
        {"status": "ok", "meta", "message", "undo_token"}.
    """
    with cursor_dict() as cur:
        meta = _achar_meta(cur, goal, arquivadas=not arquivar)
        if "status" in meta:
            return meta
        if bool(meta["archived_at"]) == arquivar:
            # Toque repetido: devolve o recibo da ação que já valeu.
            cur.execute("SELECT token FROM nami_undo WHERE undone_at IS NULL AND payload->>'goal_id' = %s AND payload->'mudancas' ? 'archived_at' "
                        "ORDER BY seq DESC LIMIT 1", (meta["id"],))
            anterior = cur.fetchone()
            token = anterior["token"] if anterior else _guardar_desfazer(cur, "goal_update", {"goal_id": meta["id"], "mudancas": {}})
        else:
            try:
                mudancas = _mudar(cur, meta, {"archived_at": datetime.now().astimezone() if arquivar else None})
            except psycopg2.errors.UniqueViolation:
                cur.connection.rollback()
                return erro("conflict", "Já existe outra meta aberta para a mesma viagem ou dívida.")
            token = _guardar_desfazer(cur, "goal_update", {"goal_id": meta["id"], "mudancas": mudancas})
    return _resposta(meta["id"], "Meta arquivada." if arquivar else "Meta de volta na lista.", token)


@com_banco
def undo_goal_action(undo_token: str) -> dict:
    """Desfaz qualquer ação de metas (criar, separar, usar, tirar, editar, arquivar), sem repetir.

    Só recusa quando o dinheiro que voltaria já saiu da meta: a mensagem diz o que desfazer antes, e o mesmo
    `undo_token` continua valendo depois.

    Args:
        undo_token: Recibo devolvido pela ação.

    Returns:
        {"status": "ok", "changed"}: `changed=false` quando já estava desfeita.
    """
    try:
        return _desfazer(_texto_limpo(undo_token).strip())
    except _JaSaiu as exc:
        return erro("conflict", str(exc))


def _desfazer(token: str) -> dict:
    """Desfazer uma ação numa gravação só

    Raises:
        _JaSaiu: Se a meta ficaria devendo. Nada é gravado, nem o recibo é gasto.
    """
    with cursor_dict() as cur:
        cur.execute("SELECT payload->>'goal_id' AS goal_id FROM nami_undo WHERE token = %s AND action = ANY(%s)", (token, list(_ACOES)))
        achada = cur.fetchone()
        if achada is None:
            return erro("not_found", "Não achei o que desfazer.")
        # Trava a meta antes do recibo, na mesma ordem das outras ações: dois desfazer ao mesmo tempo fazem fila.
        cur.execute("SELECT id FROM nami_goals WHERE id = %s FOR UPDATE", (achada["goal_id"],))
        cur.execute("SELECT * FROM nami_undo WHERE token = %s FOR UPDATE", (token,))
        acao = cur.fetchone()
        if acao["undone_at"]:
            return {"status": "ok", "changed": False, "message": "Isso já estava desfeito."}
        dados = acao["payload"]
        if acao["action"] == "goal_create":
            cur.execute(f"SELECT valor, data FROM ({_VIVAS}) e WHERE goal_id = %s AND tipo = 'usar' ORDER BY created_at DESC LIMIT 1", (dados["goal_id"],))
            if compra := cur.fetchone():
                raise _JaSaiu(f"Essa meta já pagou uma compra. Desfaça antes a compra de {_brl(-compra['valor'])} do dia {compra['data']:%d/%m}.")
            # O que foi separado sai junto do livre: sem a meta, esse dinheiro não teria explicação.
            cur.execute("UPDATE nami_goals SET deleted = TRUE WHERE id = %s", (dados["goal_id"],))
        if dados.get("entry_id"):
            cur.execute("UPDATE nami_goal_entries SET deleted = TRUE WHERE id = %s", (dados["entry_id"],))
            if dados.get("transaction_id"):
                cur.execute("UPDATE transactions SET deleted = TRUE, updated_at = NOW() WHERE id = %s", (dados["transaction_id"],))
            _conferir_saldo(cur, dados["goal_id"])
        try:
            for campo, m in (dados.get("mudancas") or {}).items():
                _voltar_campo(cur, acao["seq"], dados["goal_id"], campo, m["antes"])
        except psycopg2.errors.UniqueViolation:
            cur.connection.rollback()
            return erro("conflict", "Já existe outra meta aberta para a mesma viagem ou dívida. Arquive ela primeiro.")
        cur.execute("UPDATE nami_undo SET undone_at = clock_timestamp() WHERE token = %s", (token,))
    return {"status": "ok", "changed": True, "message": "Desfeito."}


def _conferir_saldo(cur: Any, meta_id: str) -> None:
    """Impedir que a meta fique com menos de zero guardado

    Raises:
        _JaSaiu: Com o que precisa ser desfeito antes.
    """
    if _guardado_vivo(cur, meta_id) >= 0:
        return
    cur.execute(f"SELECT e.tipo, e.valor, e.data FROM ({_VIVAS}) e JOIN nami_goals g ON g.id = e.goal_id "
                "WHERE goal_id = %s AND NOT g.deleted AND e.tipo <> 'separar' ORDER BY e.created_at DESC LIMIT 1", (meta_id,))
    if saida := cur.fetchone():
        que = "a compra" if saida["tipo"] == "usar" else "a retirada"
        raise _JaSaiu(f"Esse dinheiro já saiu da meta. Desfaça antes {que} de {_brl(-saida['valor'])} do dia {saida['data']:%d/%m}.")


def _voltar_campo(cur: Any, seq: int, meta_id: str, campo: str, antes: str | None) -> None:
    """Devolver um campo ao valor de antes, sem apagar uma mudança mais nova do mesmo campo"""
    assert campo in _CAMPOS
    cur.execute("SELECT token FROM nami_undo WHERE undone_at IS NULL AND seq > %s AND payload->>'goal_id' = %s "
                "AND payload->'mudancas' ? %s ORDER BY seq LIMIT 1", (seq, meta_id, campo))
    if proxima := cur.fetchone():
        # O valor atual é da mudança mais nova; só o "antes" dela passa a ser o nosso.
        cur.execute("UPDATE nami_undo SET payload = jsonb_set(payload, %s, %s) WHERE token = %s",
                    (["mudancas", campo, "antes"], psycopg2.extras.Json(antes), proxima["token"]))
        return
    cur.execute(f"UPDATE nami_goals SET {campo} = %s::{_CAMPOS[campo]} WHERE id = %s", (antes, meta_id))


# ─── Só para o app e para a Yato ─────────────────────────────────────────────

@com_banco
def restore_goal_purchase(transaction_id: str) -> dict:
    """Trazer de volta a compra de uma meta que foi apagada no extrato (o Desfazer do "Excluir")

    Recriar o gasto daria um id novo, sem ligação com a meta, e o livre pagaria a compra outra vez.

    Returns:
        ``{"status": "ok", "changed"}``, ou erro ``conflict`` se a meta foi desfeita ou o dinheiro já saiu dela.
    """
    transaction_id = _texto_limpo(transaction_id)
    try:
        with cursor_dict() as cur:
            cur.execute("SELECT goal_id FROM nami_goal_entries WHERE transaction_id = %s AND NOT deleted", (transaction_id,))
            ligada = cur.fetchone()
            if ligada is None:
                return erro("not_found", "Não achei essa compra.")
            cur.execute("SELECT deleted FROM nami_goals WHERE id = %s FOR UPDATE", (ligada["goal_id"],))
            if cur.fetchone()["deleted"]:
                # Sem a meta, a compra voltaria pesando inteira no livre, sem ninguém para explicar.
                return erro("conflict", "A meta dessa compra foi desfeita. Se você comprou mesmo, lance o gasto de novo.")
            cur.execute("UPDATE transactions SET deleted = FALSE, updated_at = NOW() WHERE id = %s AND deleted", (transaction_id,))
            mudou = cur.rowcount > 0
            _conferir_saldo(cur, ligada["goal_id"])
    except _JaSaiu:
        # A mensagem padrão mandaria desfazer "a compra", que é justamente a que está voltando.
        return erro("conflict", "O dinheiro dessa compra não está mais na meta. Separe de novo ou lance o gasto direto.")
    _touch_calendar()
    return {"status": "ok", "changed": mudou}


@com_banco
def mark_goal_celebrated(goal_id: str = "", divida_id: str = "") -> dict:
    """Marcar que a chegada já foi comemorada, pela meta ou pela dívida que acabou de zerar

    Returns:
        ``{"status": "ok", "primeira"}``: True só para quem marcou primeiro.
    """
    with cursor_dict() as cur:
        cur.execute("UPDATE nami_goals SET celebrated_at = clock_timestamp() WHERE NOT deleted AND celebrated_at IS NULL "
                    "AND (id = %s OR (divida_id = %s AND archived_at IS NULL)) RETURNING id",
                    (_texto_limpo(goal_id), _texto_limpo(divida_id) or None))
        return {"status": "ok", "primeira": cur.fetchone() is not None}


def trip_goal(trip_id: str) -> dict | None:
    """Resumir a meta aberta de uma viagem, para a Yato mostrar quanto já foi juntado

    Returns:
        ``{id, name, valor, juntado, falta, pct}`` ou None se não há meta. ``juntado`` inclui o que já virou compra.
    """
    with cursor_dict() as cur:
        metas = [m for m in _ler_metas(cur, _today_date()) if m["trip_id"] == trip_id]
    if not metas:
        return None
    m = metas[0]
    falta = max(m["valor"] - m["progresso"], gm.ZERO)
    return _json({"id": m["id"], "name": m["name"], "valor": m["valor"], "juntado": m["progresso"], "falta": falta,
                  "pct": 100 if falta == 0 else min(int(m["progresso"] * 100 / m["valor"]), 99)})
