"""Começo em 3 passos, "Recomeçar de hoje" e o Desfazer dos dois (spec 092).

O assistente grava tudo de uma vez, numa transação: ou entra tudo, ou nada. Cada ação guarda em ``nami_undo`` o que
criou e como cada valor estava antes. Para desfazer em qualquer ordem, as mudanças do mesmo valor formam uma corrente:
desfazer a do meio só religa a corrente; desfazer a última devolve o valor anterior.

Mandar o começo de novo com outra resposta **troca** o anterior em vez de somar: o que ele criou sai e fica guardado, e
desfazer o segundo envio traz o primeiro de volta igual. Se algo do primeiro já foi usado, nada muda e a mensagem diz
onde editar.

Usage:
    from agents.nami.tools_setup import finish_setup, restart_tracking, undo_setup
"""

from __future__ import annotations

import hashlib
import json
import math
import re
import uuid
from datetime import date
from typing import Any

import psycopg2.errors
import psycopg2.extras

from agents.nami.dia_util import MAXIMO, proximo_dia_util
from agents.nami.schema import com_banco, ensure_schema, erro
from agents.nami.tools import (
    _invalidate_accounts_cache, _invalidate_cards_cache, _match_category, _today_date, _touch_calendar,
)
from agents.nami.tools_accounts import _BALANCE_DELTA_SQL
from agents.nami.tools_credit_cards import _add_months, _clamp_day
from agents.nami.tools_inbox import _texto_limpo, cursor_dict, preencher_origem

CONTAS_SUGERIDAS = [
    {"key": "aluguel", "name": "Aluguel", "categoria": "Moradia", "icon": "Home"},
    {"key": "condominio", "name": "Condomínio", "categoria": "Moradia", "icon": "Building"},
    {"key": "luz", "name": "Luz", "categoria": "Moradia", "icon": "Zap"},
    {"key": "agua", "name": "Água", "categoria": "Moradia", "icon": "Droplet"},
    {"key": "gas", "name": "Gás", "categoria": "Moradia", "icon": "Flame"},
    {"key": "internet", "name": "Internet", "categoria": "Moradia", "icon": "Wifi"},
    {"key": "celular", "name": "Celular", "categoria": "Assinaturas", "icon": "Smartphone"},
    {"key": "academia", "name": "Academia", "categoria": "Academia", "icon": "Dumbbell"},
    {"key": "streaming", "name": "Streaming", "categoria": "Assinaturas", "icon": "Tv"},
]
_CAMPOS_SETTINGS = ("tracking_since", "setup_done", "setup_skipped", "review_on", "review_dow", "review_time")
_JA_USADO = "Seu começo já está em uso. Para mudar algo, edite em Contas, Contas fixas ou Cartões."
_USADO = "Algo criado no começo já está em uso. Apague primeiro o que usa essa conta, cartão ou conta fixa."


# ─── Leitura ─────────────────────────────────────────────────────────────────

def _falta_comecar(cur: Any, settings: dict) -> bool:
    """Dizer se o assistente deve aparecer: sem renda, sem conta fixa e sem ter terminado ou pulado"""
    if settings["setup_done"] or settings["setup_skipped"]:
        return False
    cur.execute("SELECT 1 FROM subscriptions WHERE status = 'ativa' AND COALESCE(deleted, FALSE) = FALSE "
                "AND kind IN ('renda', 'conta_fixa') LIMIT 1")
    return cur.fetchone() is None


def plan_state() -> dict:
    """Ler de uma vez o que o plano do mês precisa saber além dos lançamentos

    Returns:
        ``{tracking_since (date ou None), needs_setup, loans_fora_do_livre, inbox_count, has_debts}``.
    """
    ensure_schema()
    try:
        with cursor_dict() as cur:
            cur.execute("SELECT * FROM nami_settings WHERE id = 1")
            settings = cur.fetchone()
            cur.execute(
                """SELECT (
                              EXISTS (SELECT 1 FROM loans WHERE status = 'ativo' AND COALESCE(deleted, FALSE) = FALSE)
                           OR EXISTS (SELECT 1 FROM personal_loans WHERE deleted = FALSE AND direction = 'borrowed' AND COALESCE(status, 'ativo') = 'ativo')
                           OR EXISTS (SELECT 1 FROM nami_debt_plan WHERE id = 1 AND ativo = TRUE)
                           OR EXISTS (SELECT 1 FROM credit_cards WHERE status = 'ativo')
                          ) AS has_debts,
                          (SELECT COUNT(*) FROM nami_inbox WHERE status = 'pending') AS pendentes"""
            )
            extra = cur.fetchone()
            # FR-050 entregue: parcelas de empréstimo agora entram no "livre" (encerra o aviso da FR-075).
            return {
                "tracking_since": settings["tracking_since"],
                "needs_setup": _falta_comecar(cur, settings),
                "loans_fora_do_livre": False,
                "inbox_count": extra["pendentes"],
                "has_debts": bool(extra["has_debts"]),
            }
    except psycopg2.errors.UndefinedTable:
        # As tabelas novas ainda não existem, então não há pendência nem recomeço: é a verdade, não um chute.
        return {
            "tracking_since": None,
            "needs_setup": False,
            "loans_fora_do_livre": False,
            "inbox_count": 0,
            "has_debts": False,
        }


@com_banco
def get_setup() -> dict:
    """Dizer se o assistente deve aparecer e quais contas fixas sugerir"""
    with cursor_dict() as cur:
        cur.execute("SELECT * FROM nami_settings WHERE id = 1")
        settings = cur.fetchone()
        since = settings["tracking_since"]
        return {"status": "ok", "needs_setup": _falta_comecar(cur, settings),
                "tracking_since": since.isoformat() if since else None, "contas_sugeridas": CONTAS_SUGERIDAS}


# ─── Corrente de mudanças ────────────────────────────────────────────────────

def _texto(valor: Any) -> Any:
    """Deixar o valor em formato que cabe no JSON (data vira texto, dinheiro vira texto exato)"""
    return valor if valor is None or isinstance(valor, bool) else str(valor)


def _guardar_desfazer(cur: Any, action: str, payload: dict) -> str:
    """Gravar o que a ação fez e devolver o token do Desfazer"""
    token = str(uuid.uuid4())
    cur.execute("INSERT INTO nami_undo (token, action, payload) VALUES (%s, %s, %s)",
                (token, action, psycopg2.extras.Json(payload)))
    return token


def _travar_settings(cur: Any) -> dict:
    """Travar a linha de preferências: começo, recomeço e desfazer acontecem um de cada vez"""
    cur.execute("SELECT * FROM nami_settings WHERE id = 1 FOR UPDATE")
    return cur.fetchone()


def _mudar_settings(cur: Any, atual: dict, **novos: Any) -> dict:
    """Gravar preferências e devolver ``{campo: {antes, depois}}``"""
    for campo, valor in novos.items():
        assert campo in _CAMPOS_SETTINGS
        cur.execute(f"UPDATE nami_settings SET {campo} = %s WHERE id = 1", (valor,))
    return {c: {"antes": _texto(atual[c]), "depois": _texto(v)} for c, v in novos.items()}


def _voltar(cur: Any, seq: int, chave: str, antes: Any, depois: Any) -> None:
    """Tirar uma mudança da corrente (ver a explicação no topo do módulo)"""
    cur.execute("SELECT token FROM nami_undo WHERE undone_at IS NULL AND seq > %s AND payload->'mudancas' ? %s "
                "ORDER BY seq LIMIT 1", (seq, chave))
    if proxima := cur.fetchone():
        # Houve outra mudança depois: o valor atual é dela; só o "antes" dela passa a ser o nosso.
        cur.execute("UPDATE nami_undo SET payload = jsonb_set(payload, %s, %s) WHERE token = %s",
                    (["mudancas", chave, "antes"], psycopg2.extras.Json(antes), proxima["token"]))
        return
    if chave.startswith("saldo:"):
        # Só devolve se o saldo ainda é o que nós gravamos: uma correção feita à mão depois fica.
        cur.execute("UPDATE accounts SET balance_inicial = %s::numeric WHERE id = %s AND balance_inicial = %s::numeric",
                    (antes, chave.removeprefix("saldo:"), depois))
        return
    assert chave in _CAMPOS_SETTINGS
    cur.execute(f"UPDATE nami_settings SET {chave} = %s WHERE id = 1", (antes,))


# ─── Começo ──────────────────────────────────────────────────────────────────

def _dinheiro(valor: Any, *, zero: bool = False) -> float:
    """Conferir um valor em reais; `zero` aceita zero e negativo (saldo da conta)"""
    numero = float(valor)
    if not math.isfinite(numero) or abs(numero) > 1e8 or (not zero and numero < 0.01):
        raise ValueError("Confira os valores: precisam ser maiores que zero.")
    return round(numero, 2)


def _dia(valor: Any) -> int:
    """Conferir um dia do mês"""
    if not 1 <= int(valor) <= 31:
        raise ValueError("O dia precisa ser entre 1 e 31.")
    return int(valor)


def _nome(valor: Any) -> str:
    """Conferir um nome digitado"""
    nome = re.sub(r"\s+", " ", _texto_limpo(valor)).strip()[:80]
    if not nome:
        raise ValueError("Falta o nome de uma conta ou de um cartão.")
    return nome


def _conferir(renda: dict | None, saldo: float | None, contas: list[dict], cartoes: list[dict]) -> tuple:
    """Conferir tudo antes de gravar qualquer coisa

    Raises:
        ValueError: Primeiro problema achado, em texto que pode ser mostrado.
    """
    if len(contas) > 40 or len(cartoes) > 20:
        raise ValueError("São itens demais para o começo. Cadastre os outros depois.")
    recorrencias = []
    if renda:
        # Salário no quinto dia útil não tem dia fixo: o dia de cada mês é calculado.
        util = renda.get("dia_util")
        if util and not 1 <= int(util) <= MAXIMO:
            raise ValueError(f"O dia útil precisa ser entre 1 e {MAXIMO}.")
        recorrencias.append(("Renda", "Receita", _dinheiro(renda["valor"]), None if util else _dia(renda["dia"]), "renda", None, util))
    for c in contas:
        categoria = _match_category(str(c["categoria"] or ""))
        if not categoria:
            raise ValueError(f"Não conheço a categoria de {_nome(c['name'])}.")
        nota = "Valor aproximado: corrija quando a conta chegar." if c.get("aproximado") else None
        recorrencias.append((_nome(c["name"]), categoria, _dinheiro(c["valor"]), _dia(c["dia"]), "conta_fixa", nota, None))
    plasticos = []
    for c in cartoes:
        final = str(c.get("last4") or "").strip()
        if final and not re.fullmatch(r"[0-9]{4}", final):
            raise ValueError("O final do cartão são os 4 últimos números.")
        plasticos.append((_nome(c["name"]), final or None, _dia(c["due_day"])))
    return recorrencias, None if saldo is None else _dinheiro(saldo, zero=True), plasticos


@com_banco
def finish_setup(renda: dict | None = None, saldo: float | None = None, contas: list[dict] | None = None,
                 cartoes: list[dict] | None = None) -> dict:
    """Gravar as respostas do assistente de uma vez: ou entra tudo, ou nada

    Args:
        renda: ``{valor, dia}`` ou ``{valor, dia_util}`` (5 = quinto dia útil), ou None.
        saldo: Quanto há na conta hoje, ou None.
        contas: Lista de ``{name, categoria, valor, dia, aproximado}``.
        cartoes: Lista de ``{name, last4, due_day}``; o fechamento é estimado em 7 dias antes do vencimento.

    Returns:
        ``{"status": "ok", undo_token, tracking_since}``. Repetir o mesmo envio em até 10 minutos devolve o mesmo token.
    """
    try:
        recorrencias, saldo, plasticos = _conferir(renda, saldo, contas or [], cartoes or [])
    except (ValueError, TypeError, KeyError) as exc:
        return erro("invalid", str(exc) if isinstance(exc, ValueError) else "Falta alguma resposta.")
    hoje = _today_date()
    # Impressão digital do pedido, para um reenvio (resposta perdida) não cadastrar tudo de novo.
    pedido = hashlib.sha256(json.dumps([recorrencias, saldo, plasticos]).encode()).hexdigest()

    with cursor_dict() as cur:
        settings = _travar_settings(cur)
        cur.execute("SELECT token, payload FROM nami_undo WHERE action = 'setup' AND undone_at IS NULL AND payload->>'pedido' = %s "
                    "AND NOT payload ? 'trocado_por' "
                    "AND created_at > clock_timestamp() - INTERVAL '10 minutes' ORDER BY seq DESC LIMIT 1", (pedido,))
        if repetido := cur.fetchone():
            return {"status": "ok", "undo_token": repetido["token"],
                    "tracking_since": repetido["payload"]["mudancas"]["tracking_since"]["depois"]}

        # Outro começo ainda vale? Este entra no lugar dele.
        cur.execute("SELECT token, payload FROM nami_undo WHERE action = 'setup' AND undone_at IS NULL "
                    "AND NOT payload ? 'trocado_por' ORDER BY seq DESC LIMIT 1")
        anterior, removidos = cur.fetchone(), {}
        if anterior:
            removidos = _retirar(cur, anterior["payload"]["criados"])
            if removidos is None:
                return erro("conflict", _JA_USADO)

        criados: dict[str, list[str]] = {"accounts": [], "credit_cards": [], "subscriptions": []}
        mudancas = _mudar_settings(cur, settings, tracking_since=hoje, setup_done=True)
        cur.execute("SELECT id, name, balance_inicial FROM accounts WHERE status = 'ativo' "
                    "ORDER BY (type = 'corrente') DESC NULLS LAST, created_at, id LIMIT 1 FOR UPDATE")
        conta = cur.fetchone()
        if conta is None:
            conta = {"id": str(uuid.uuid4()), "name": "Conta principal"}
            cur.execute("INSERT INTO accounts (id, name, institution, type, balance_inicial, data_inicio, status, notes) "
                        "VALUES (%s, %s, '', 'corrente', %s, %s, 'ativo', '')", (conta["id"], conta["name"], saldo or 0, hoje))
            criados["accounts"].append(conta["id"])
        elif saldo is not None:
            # O saldo de hoje = saldo inicial + movimentos. Ajusta o inicial para a soma dar o que o dono informou.
            cur.execute(f"SELECT COALESCE(SUM({_BALANCE_DELTA_SQL}), 0) AS mov FROM transactions t "
                        "WHERE t.account_id = %s AND t.deleted = FALSE AND t.data <= %s", (conta["id"], hoje))
            novo = round(saldo - float(cur.fetchone()["mov"]), 2)
            cur.execute("UPDATE accounts SET balance_inicial = %s WHERE id = %s", (novo, conta["id"]))
            mudancas[f"saldo:{conta['id']}"] = {"antes": _texto(conta["balance_inicial"]), "depois": str(novo)}

        for nome, categoria, valor, dia, kind, nota, util in recorrencias:
            # Próximo vencimento: neste mês se o dia ainda não passou, senão no mês que vem.
            vence = proximo_dia_util(util, hoje) if util else _clamp_day(hoje.year, hoje.month, dia)
            if vence < hoje:
                vence = _clamp_day(*_add_months(hoje.year, hoje.month, 1), dia)
            criados["subscriptions"].append(str(uuid.uuid4()))
            cur.execute(
                """INSERT INTO subscriptions (id, name, valor, ciclo, next_billing, next_billing_day, conta, account_id,
                          categoria, status, notes, kind, auto_lancar, dia_util)
                   VALUES (%s, %s, %s, 'mensal', %s, %s, %s, %s, %s, 'ativa', %s, %s, FALSE, %s)""",
                (criados["subscriptions"][-1], nome, valor, vence, dia, conta["name"], conta["id"], categoria, nota, kind, util))
        for nome, final, vence_dia in plasticos:
            criados["credit_cards"].append(str(uuid.uuid4()))
            cur.execute(
                """INSERT INTO credit_cards (id, name, account_id, limite, taxa_juros_mensal, closing_day, due_day, last4, status, notes)
                   VALUES (%s, %s, %s, 0, 0, %s, %s, %s, 'ativo', '')""",
                (criados["credit_cards"][-1], nome, conta["id"], (vence_dia - 8) % 30 + 1, vence_dia, final))
        token = _guardar_desfazer(cur, "setup", {
            "mudancas": mudancas, "criados": criados, "pedido": pedido,
            "anterior": anterior["token"] if anterior else None, "removidos": removidos})
        if anterior:
            _anotar(cur, anterior["token"], {"trocado_por": token})
        preencher_origem(cur, criados)
    _depois_de_mudar()
    return {"status": "ok", "undo_token": token, "tracking_since": hoje.isoformat()}


def _depois_de_mudar() -> None:
    """Esquecer as listas de contas e cartões em memória e atualizar o calendário"""
    _invalidate_accounts_cache()
    _invalidate_cards_cache()
    _touch_calendar()


def _marcar(action: str, campo: str, valor: Any) -> str:
    """Gravar uma preferência só; repetir a mesma ação devolve o mesmo token de Desfazer"""
    with cursor_dict() as cur:
        settings = _travar_settings(cur)
        cur.execute("SELECT token, payload FROM nami_undo WHERE undone_at IS NULL AND payload->'mudancas' ? %s "
                    "ORDER BY seq DESC LIMIT 1", (campo,))
        ultima = cur.fetchone()
        if settings[campo] == valor and ultima and ultima["payload"]["mudancas"][campo]["depois"] == _texto(valor):
            cur.execute("SELECT 1 FROM nami_undo WHERE token = %s AND action = %s", (ultima["token"], action))
            if cur.fetchone():
                return ultima["token"]
        return _guardar_desfazer(cur, action, {"mudancas": _mudar_settings(cur, settings, **{campo: valor})})


@com_banco
def skip_setup() -> dict:
    """Pular o assistente ("Pular por agora"): ele não aparece mais sozinho"""
    return {"status": "ok", "undo_token": _marcar("skip", "setup_skipped", True)}


@com_banco
def restart_tracking() -> dict:
    """Recomeça de hoje: os números do Início passam a contar a partir de hoje, sem apagar nenhum lançamento.

    Use quando o usuário quiser "recomeçar" ou "zerar" a contagem. Nunca comente quanto tempo ele ficou sem lançar.

    Returns:
        {"status": "ok", "undo_token", "tracking_since"}: para desfazer, passe `undo_token` a undo_setup.
    """
    hoje: date = _today_date()
    return {"status": "ok", "undo_token": _marcar("restart", "tracking_since", hoje), "tracking_since": hoje.isoformat()}


# ─── Desfazer ────────────────────────────────────────────────────────────────

def _em_uso(cur: Any, criados: dict[str, list[str]]) -> bool:
    """Dizer se algo criado no começo já aparece num lançamento ou em outro cadastro"""
    cur.execute(
        """SELECT EXISTS (SELECT 1 FROM transactions WHERE deleted = FALSE
                           AND (account_id = ANY(%(a)s) OR card_id = ANY(%(c)s) OR subscription_id = ANY(%(s)s)))
               OR EXISTS (SELECT 1 FROM installment_groups WHERE COALESCE(deleted, FALSE) = FALSE
                           AND (account_id = ANY(%(a)s) OR card_id = ANY(%(c)s)))
               OR EXISTS (SELECT 1 FROM subscriptions WHERE COALESCE(deleted, FALSE) = FALSE AND id <> ALL(%(s)s)
                           AND (account_id = ANY(%(a)s) OR card_id = ANY(%(c)s)))
               OR EXISTS (SELECT 1 FROM credit_cards WHERE id <> ALL(%(c)s) AND account_id = ANY(%(a)s))
               OR EXISTS (SELECT 1 FROM loans WHERE COALESCE(deleted, FALSE) = FALSE AND account_id = ANY(%(a)s)) AS usado""",
        {"a": criados["accounts"], "c": criados["credit_cards"], "s": criados["subscriptions"]})
    return cur.fetchone()["usado"]


def _anotar(cur: Any, token: str, campos: dict) -> None:
    """Trocar alguns campos do registro de uma ação, sem mexer nos outros"""
    cur.execute("UPDATE nami_undo SET payload = payload || %s WHERE token = %s", (psycopg2.extras.Json(campos), token))


def _retirar(cur: Any, criados: dict[str, list[str]]) -> dict[str, list[dict]] | None:
    """Tirar o que um começo criou, guardando as linhas inteiras para poder devolvê-las

    Returns:
        ``{tabela: [linhas]}``, ou None se algo já está em uso (nada é apagado).
    """
    # Trava na mesma ordem do "Tá certo" e do "Paguei" (pendência, recorrência, cartão, conta): quem chegar ao mesmo
    # tempo espera, em vez de usar algo que vai sumir.
    cur.execute("SELECT id FROM nami_inbox WHERE account_id = ANY(%s) OR card_id = ANY(%s) ORDER BY id FOR UPDATE",
                (criados["accounts"], criados["credit_cards"]))
    linhas = {}
    for tabela in ("subscriptions", "credit_cards", "accounts"):
        cur.execute(f"SELECT to_jsonb(t) AS linha FROM {tabela} t WHERE id = ANY(%s) ORDER BY id FOR UPDATE", (criados[tabela],))
        linhas[tabela] = [r["linha"] for r in cur.fetchall()]
    if _em_uso(cur, criados):
        return None
    cur.execute("UPDATE nami_inbox SET account_id = NULL WHERE account_id = ANY(%s)", (criados["accounts"],))
    cur.execute("UPDATE nami_inbox SET card_id = NULL WHERE card_id = ANY(%s)", (criados["credit_cards"],))
    # Só os ids que este começo criou. Cartões antes das contas, por causa da ligação entre eles.
    for tabela in ("subscriptions", "credit_cards", "accounts"):
        cur.execute(f"DELETE FROM {tabela} WHERE id = ANY(%s)", (criados[tabela],))
    return linhas


def _desfazer_cadastros(cur: Any, dados: dict) -> bool:
    """Desfazer os cadastros de um começo, em qualquer ordem em relação aos outros envios

    Returns:
        False se algo já está em uso.
    """
    anterior, removidos = dados.get("anterior"), dados.get("removidos") or {}
    if seguinte := dados.get("trocado_por"):
        # Já foi trocado por outro envio, então não há nada na tela para tirar. Só passa adiante o que guardava.
        _anotar(cur, seguinte, {"anterior": anterior, "removidos": removidos})
        if anterior:
            _anotar(cur, anterior, {"trocado_por": seguinte})
        return True
    if _retirar(cur, dados["criados"]) is None:
        return False
    if anterior:
        # Devolve o envio anterior exatamente como era: contas primeiro, porque os cartões apontam para elas.
        for tabela in ("accounts", "credit_cards", "subscriptions"):
            for linha in removidos.get(tabela, []):
                cur.execute(f"INSERT INTO {tabela} SELECT * FROM jsonb_populate_record(NULL::{tabela}, %s)", (psycopg2.extras.Json(linha),))
        cur.execute("UPDATE nami_undo SET payload = payload - 'trocado_por' WHERE token = %s RETURNING payload", (anterior,))
        preencher_origem(cur, cur.fetchone()["payload"]["criados"])
    return True


@com_banco
def undo_setup(undo_token: str) -> dict:
    """Desfaz o começo, o "Pular por agora" ou o "Recomeçar de hoje".

    Args:
        undo_token: Token devolvido pela ação.

    Returns:
        {"status": "ok"}, também se já estava desfeito. Erro `conflict` se algo criado ali já foi usado num lançamento.
    """
    with cursor_dict() as cur:
        _travar_settings(cur)
        cur.execute("SELECT * FROM nami_undo WHERE token = %s AND action IN ('setup', 'skip', 'restart', 'review') FOR UPDATE",
                    (_texto_limpo(undo_token),))
        acao = cur.fetchone()
        if acao is None:
            return erro("not_found", "Não achei o que desfazer.")
        if acao["undone_at"]:
            return {"status": "ok"}
        if acao["action"] == "setup" and not _desfazer_cadastros(cur, acao["payload"]):
            return erro("conflict", _USADO)
        for chave, m in acao["payload"]["mudancas"].items():
            _voltar(cur, acao["seq"], chave, m["antes"], m["depois"])
        if acao["action"] == "review":
            # Voltar ao dia antigo também não pode disparar um aviso de um horário que já passou.
            cur.execute("UPDATE nami_settings SET review_changed_at = clock_timestamp() WHERE id = 1")
        cur.execute("UPDATE nami_undo SET undone_at = clock_timestamp() WHERE token = %s", (acao["token"],))
    _depois_de_mudar()
    return {"status": "ok"}
