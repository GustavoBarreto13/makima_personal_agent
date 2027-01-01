"""Porta de entrada única da caixa "Pra conferir": notificação, e-mail e arquivo passam pela mesma conciliação (spec 092).

    movimentação -> conciliar (pareamento.py) -> certo:  guarda o comprovante, não cria nada
                                              -> talvez: pendência com a pergunta "é o mesmo?"
                                              -> novo:   pendência comum

A chave (fonte, ref) em `nami_comprovantes` garante que a mesma coisa lida duas vezes não muda nada.

Usage:
    with cursor_dict() as cur:
        registrar_movimento(cur, lido, source="email", ref=id_do_email, ...)
"""

from __future__ import annotations

import uuid
from collections import defaultdict
from datetime import date, datetime, timedelta
from decimal import Decimal
from typing import Any

import psycopg2.extras

from agents.db import run_select
from agents.nami.boleto import tipo_de_conta
from agents.nami.pareamento import JANELA_DIAS, conciliar, parecidos, tem_o_nome
from agents.nami.schema import com_banco, erro
from agents.nami.schema import com_banco, erro
from agents.nami.tools import _cycle_due_date, _norm, _touch_calendar
from agents.nami.tools_inbox import (
    _LANCAMENTOS, _SELECT, _recorrencias, _sugerir_origem, _texto_limpo, banco_da, cursor_dict,
    inserir_pendencia,
)

Candidatos = dict[Decimal, list[dict]]


def centavos(valor: Any) -> Decimal | None:
    """Arredondar para centavos exatos

    Example:
        >>> centavos(8.5), centavos(None)
        (Decimal('8.50'), None)
    """
    return None if valor is None else Decimal(str(valor)).quantize(Decimal("0.01"))


def travar_entradas(cur: Any) -> None:
    """Deixar uma fonte por vez conciliar: aviso e e-mail da mesma compra, juntos, não podem criar duas pendências"""
    cur.execute("SELECT pg_advisory_xact_lock(hashtext('nami_entradas'))")


def carregar_candidatos(cur: Any, de: date, ate: date, refs_do_arquivo: set[str] | None = None) -> Candidatos:
    """Buscar pendências e lançamentos que podem ser o mesmo gasto, separados por valor

    Args:
        cur: Cursor da transação.
        de: Primeira data das movimentações.
        ate: Última data.
        refs_do_arquivo: Chaves das linhas do arquivo importado. Um gasto trazido por OUTRO arquivo (OFX e CSV do mesmo mês)
            continua candidato; um trazido por uma linha deste já está explicado.

    Returns:
        ``{valor: [candidatos no formato de conciliar]}``.
    """
    faixa = {"de": de - timedelta(days=JANELA_DIAS), "ate": ate + timedelta(days=JANELA_DIAS)}
    cur.execute("SELECT source, ref, inbox_id, transaction_id, data, parcela FROM nami_comprovantes")
    fontes: dict[str, set[str]] = defaultdict(set)
    # Dias em que o gasto veio de OUTRO arquivo, e quais parcelas dele já têm comprovante.
    importado_em: dict[str, set] = defaultdict(set)
    parcelas: dict[str, set] = defaultdict(set)
    for c in cur.fetchall():
        dono = c["inbox_id"] or c["transaction_id"] or ""
        if c["parcela"]:
            parcelas[dono].add(c["parcela"])
        if c["source"] == "import" and refs_do_arquivo is not None and c["ref"] not in refs_do_arquivo:
            importado_em[dono].add(c["data"])
            continue
        fontes[dono].add(c["source"])
    achados: Candidatos = defaultdict(list)
    cur.execute(_SELECT + " WHERE i.data BETWEEN %(de)s AND %(ate)s AND i.valor IS NOT NULL ORDER BY i.created_at, i.id", faixa)
    for i in cur.fetchall():
        if i["status"] == "accepted" and not i["vivo"]:
            continue        # o lançamento foi apagado: não explica mais nada
        # Aviso antigo, de antes dos comprovantes, também conta como visto pelo banco.
        proprias = {i["source"]} if i["source"] not in ("import", "email") else set()
        achados[centavos(i["valor"])].append({**i, "tipo": "inbox", "valor": centavos(i["valor"]), "fontes": fontes[i["id"]] | proprias,
                                                "importado_em": importado_em[i["id"]], "parcelas": parcelas[i["id"]]})
    cur.execute(_LANCAMENTOS, faixa)
    for t in cur.fetchall():
        kind = "gasto" if t["tipo"] == "Despesa" else "estorno" if t["card_id"] else "entrada"
        achados[centavos(t["valor"])].append({
            "tipo": "transaction", "id": t["id"], "kind": kind, "valor": centavos(t["valor"]), "data": t["data"], "merchant": t["name"],
            "installments": t["parcelas"], "account_id": t["account_id"], "card_id": t["card_id"], "status": "lancado",
            "fontes": fontes[t["id"]], "importado_em": importado_em[t["id"]], "parcelas": parcelas[t["id"]]})
    return achados


def guardar_comprovante(cur: Any, source: str, ref: str, *, inbox_id: str | None = None, transaction_id: str | None = None,
                        criou: bool = False, batch_id: str | None = None, mov: dict | None = None, outro: str | None = None,
                        parcela: int | None = None) -> None:
    """Anotar que este aviso, e-mail ou linha já foi lido, e a que gasto se refere"""
    mov = mov or {}
    cur.execute(
        """INSERT INTO nami_comprovantes (id, source, ref, inbox_id, transaction_id, criou, batch_id, data, valor, merchant, outro, parcela)
           VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s) ON CONFLICT (source, ref) DO UPDATE
             SET inbox_id = EXCLUDED.inbox_id, transaction_id = EXCLUDED.transaction_id, criou = EXCLUDED.criou, batch_id = EXCLUDED.batch_id,
                 outro = EXCLUDED.outro, parcela = EXCLUDED.parcela""",
        (str(uuid.uuid4()), source, ref, inbox_id, transaction_id, criou, batch_id, mov.get("data"), mov.get("valor"), mov.get("merchant"), outro, parcela))


def ja_lido(cur: Any, source: str, ref: str) -> bool:
    """Dizer se este e-mail ou esta linha já passou por aqui; comprovante de algo que não existe mais não conta"""
    cur.execute("SELECT 1 FROM nami_comprovantes c WHERE source = %s AND ref = %s "
                "AND (c.outro IS NOT NULL OR EXISTS (SELECT 1 FROM nami_inbox i WHERE i.id = c.inbox_id) "
                "OR EXISTS (SELECT 1 FROM transactions t WHERE t.id = c.transaction_id))", (source, ref))
    return cur.fetchone() is not None


def aviso_ja_visto(cur: Any, fingerprint: str, ocorreu: datetime, tem_hora: bool, janela: timedelta) -> bool:
    """Dizer se este aviso do banco já virou comprovante de um gasto que chegou antes por e-mail ou arquivo

    A regra é a mesma da caixa: com a hora do celular nos dois, só a mesma hora é repetição; sem ela, vale a janela.
    """
    cur.execute("SELECT ref FROM nami_comprovantes WHERE source = 'banco' AND NOT criou AND ref LIKE %s", (fingerprint + ":%",))
    for linha in cur.fetchall():
        _, marca, hora = linha["ref"].split(":", 2)
        antes = datetime.fromisoformat(hora)
        if antes == ocorreu if (marca == "h" and tem_hora) else abs(antes - ocorreu) <= janela:
            return True
    return False


def registrar_movimento(cur: Any, lido: dict, *, source: str, ref: str, ocorreu: datetime, app: str | None = None, titulo: str = "",
                        texto: str = "", fingerprint: str = "", tem_hora: bool = False, data: date | None = None,
                        origem: tuple[str | None, str | None] | None = None, batch_id: str | None = None,
                        ) -> dict:
    """Conciliar uma movimentação e criar a pendência só se ela for nova ou duvidosa

    Args:
        cur: Cursor da transação.
        lido: `kind`, `valor`, `merchant`, `forma`, `installments` e `card_last4`.
        source: banco, email ou import.
        ref: Chave única dentro da fonte.
        ocorreu: Hora da movimentação.
        app: Pacote do banco, quando conhecido.
        titulo: Título original.
        texto: Texto original.
        fingerprint: Impressão digital; sem ela, vale o `ref`.
        tem_hora: A hora veio da fonte?
        data: Dia da compra; sem ele, o de `ocorreu`.
        origem: ``(account_id, card_id)`` já escolhidos (importação); senão, a Nami sugere.
        batch_id: Importação de que faz parte.

    Returns:
        ``{"veredito": certo | talvez | novo | repetido, "id": pendência criada ou None}``.
    """
    travar_entradas(cur)
    ref = _texto_limpo(ref)
    if ja_lido(cur, source, ref):
        return {"veredito": "repetido", "id": None}
    dia = data or ocorreu.date()
    norm = " ".join(_norm(lido["merchant"] or "").split()) or None
    account_id, card_id = origem or _sugerir_origem(cur, lido["forma"], lido["card_last4"], norm, banco_da({"app_package": app}))
    mov = {**lido, "valor": centavos(lido["valor"]), "data": dia, "account_id": account_id, "card_id": card_id, "source": source}
    # Todos os valores, e não só o igual: o recibo de uma compra internacional difere um pouco do que a fatura cobrou.
    possiveis = [c for v in carregar_candidatos(cur, dia, dia).values() for c in v] if mov["valor"] is not None else []
    if source == "banco":
        # Aviso contra aviso ou contra gasto digitado continua sendo pergunta (US 1, cenário 7): a caixa já a faz na leitura.
        possiveis = [c for c in possiveis if c["tipo"] == "inbox" and "banco" not in c["fontes"]]
    veredito, qual = conciliar(mov, possiveis)
    novo = gravar_veredito(cur, mov, veredito, qual, ref=ref, ocorreu=ocorreu, app=app, titulo=titulo, texto=texto, fingerprint=fingerprint,
                           tem_hora=tem_hora, batch_id=batch_id)
    return {"veredito": veredito, "id": novo}


def gravar_veredito(cur: Any, mov: dict, veredito: str, qual: dict | None, *, ref: str, ocorreu: datetime, app: str | None = None, titulo: str = "",
                    texto: str = "", fingerprint: str = "", tem_hora: bool = False, batch_id: str | None = None, parcela: int | None = None) -> str | None:
    """Gravar o que a conciliação decidiu: comprovante se já existia, pendência se é novo ou dúvida

    Args:
        cur: Cursor da transação.
        mov: Movimentação, no formato de `conciliar_conjunto`, com `forma` e `card_last4`.
        veredito: certo, talvez ou novo.
        qual: O gasto conhecido, quando houver.
        ref: Chave única dentro da fonte.
        ocorreu: Hora da movimentação.
        app: Pacote do banco.
        titulo: Título original.
        texto: Texto original.
        fingerprint: Impressão digital; sem ela, vale o `ref`.
        tem_hora: A hora veio da fonte?
        batch_id: Importação de que faz parte.
        parcela: Qual parcela da compra a linha comprova.

    Returns:
        Id da pendência criada, ou None.
    """
    if veredito == "certo":
        guardar_comprovante(cur, mov["source"], ref, batch_id=batch_id, mov=mov, parcela=parcela,
                            **{"inbox_id" if qual["tipo"] == "inbox" else "transaction_id": qual["id"]})
        return None
    novo = inserir_pendencia(
        cur, mov, source=mov["source"], app=app, titulo=titulo, texto=texto, fingerprint=fingerprint or ref, ocorreu=ocorreu, tem_hora=tem_hora,
        data=mov["data"], account_id=mov["account_id"], card_id=mov["card_id"], talvez={"kind": qual["tipo"], "id": qual["id"]} if qual else None)
    guardar_comprovante(cur, mov["source"], ref, inbox_id=novo, criou=True, batch_id=batch_id, mov=mov, parcela=parcela)
    return novo


# ─── Conta que chegou: o valor só deste mês ──────────────────────────────────

# A conta varia, mas não tanto: três vezes mais ou menos de um terço, é mais provável um e-mail estranho do que uma conta. Aí a Nami não muda nada.
MAIOR_VARIACAO = 3
DIAS_ATE_VENCER = 40


def achar_conta_fixa(cur: Any, nomes: list[str | None], vencimento: date | None, chegou: date) -> tuple[dict, date] | None:
    """Achar a conta fixa cadastrada que esta cobrança paga, e o mês dela

    Args:
        cur: Cursor da transação.
        nomes: Quem cobra, o assunto do e-mail... "Enel" também combina com uma conta chamada "Luz".
        vencimento: Vencimento lido, se houver.
        chegou: Dia em que a cobrança chegou.

    Returns:
        ``(recorrência, vencimento cadastrado)`` só quando há UMA conta possível; na dúvida, None.
    """
    subs, pagos = _recorrencias(cur)
    achadas = []
    for sub in subs:
        if sub["kind"] == "renda" or not any(
                tem_o_nome(n, sub["name"]) or parecidos(n, sub["name"]) or (tipo_de_conta(n) and tipo_de_conta(n) == tipo_de_conta(sub["name"]))
                for n in nomes if n):
            continue
        # O vencimento em aberto mais perto da data lida; sem ela, o primeiro que ainda vai chegar.
        alvo = vencimento or chegou
        primeiro = alvo.replace(day=1)
        meses = ((primeiro - timedelta(days=1)).replace(day=1), primeiro, (primeiro + timedelta(days=32)).replace(day=1))
        dias = [d for m in meses if (d := _cycle_due_date(sub, m)) and (sub["id"], d.replace(day=1)) not in pagos
                and (abs((d - vencimento).days) <= 15 if vencimento else -5 <= (d - chegou).days <= DIAS_ATE_VENCER)]
        if dias:
            achadas.append((sub, min(dias, key=lambda d: abs((d - alvo).days))))
    return achadas[0] if len(achadas) == 1 else None


def guardar_undo(cur: Any, action: str, payload: dict) -> str:
    """Guardar o que é preciso para desfazer e devolver o recibo"""
    token = str(uuid.uuid4())
    cur.execute("INSERT INTO nami_undo (token, action, payload) VALUES (%s, %s, %s)", (token, action, psycopg2.extras.Json(payload)))
    return token


def definir_valor_esperado(cur: Any, sub_id: str, mes: date, valor: Decimal | None, origem: str | None) -> dict | None:
    """Trocar o valor de uma conta só naquele mês e devolver como estava (None = usava o cadastrado)

    Args:
        cur: Cursor da transação.
        sub_id: Recorrência.
        mes: Primeiro dia do mês do vencimento.
        valor: Valor novo, ou None para voltar ao cadastrado.
        origem: De onde veio.
    """
    # Trava a recorrência: dois pedidos juntos não podem guardar o mesmo "antes".
    cur.execute("SELECT 1 FROM subscriptions WHERE id = %s FOR UPDATE", (sub_id,))
    cur.execute("SELECT valor, origem FROM nami_valores_esperados WHERE subscription_id = %s AND mes = %s", (sub_id, mes))
    antes = cur.fetchone()
    if valor is None:
        cur.execute("DELETE FROM nami_valores_esperados WHERE subscription_id = %s AND mes = %s", (sub_id, mes))
    else:
        cur.execute("INSERT INTO nami_valores_esperados (subscription_id, mes, valor, origem) VALUES (%s, %s, %s, %s) "
                    "ON CONFLICT (subscription_id, mes) DO UPDATE SET valor = EXCLUDED.valor, origem = EXCLUDED.origem, "
                    "updated_at = clock_timestamp()", (sub_id, mes, valor, origem))
    return {"valor": str(antes["valor"]), "origem": antes["origem"]} if antes else None


def voltar_valor_esperado(cur: Any, sub_id: str, mes: date, origem: str, antes: dict | None) -> bool:
    """Devolver o valor de antes, só se ninguém o mudou depois; devolve se mudou algo"""
    cur.execute("SELECT origem FROM nami_valores_esperados WHERE subscription_id = %s AND mes = %s FOR UPDATE", (sub_id, mes))
    atual = cur.fetchone()
    if not atual or atual["origem"] != origem:
        return False
    definir_valor_esperado(cur, sub_id, mes, Decimal(antes["valor"]) if antes else None, antes["origem"] if antes else None)
    return True


def registrar_conta(cur: Any, ref: str, cobrador: str | None, assunto: str, valor: float, vencimento: date | None, chegou: date) -> str:
    """Atualizar o valor deste mês da conta fixa que chegou por e-mail (FR-019); nunca cria gasto

    Returns:
        "conta" (atualizou), "duvida" (não mexeu em nada), "nova" (não é conta cadastrada) ou "repetido".
    """
    travar_entradas(cur)
    if ja_lido(cur, "email", ref):
        return "repetido"
    achada = achar_conta_fixa(cur, [cobrador, assunto], vencimento, chegou)
    if achada is None:
        return "nova"
    sub, vence = achada
    novo, mes, mov = centavos(valor), vence.replace(day=1), {"data": vence, "valor": centavos(valor), "merchant": sub["name"]}
    if novo > sub["valor"] * MAIOR_VARIACAO or novo * MAIOR_VARIACAO < sub["valor"]:
        guardar_comprovante(cur, "email", ref, mov=mov, outro=f"duvida:{sub['id']}")
        return "duvida"
    origem = f"email:{ref}"
    antes = definir_valor_esperado(cur, sub["id"], mes, novo, origem)
    guardar_undo(cur, "valor_esperado", {"sub": sub["id"], "mes": mes.isoformat(), "origem": origem, "antes": antes, "name": sub["name"], "valor": str(novo)})
    guardar_comprovante(cur, "email", ref, mov=mov, outro=f"conta:{sub['id']}")
    return "conta"


@com_banco
def list_contas_atualizadas() -> dict:
    """Listar as contas fixas que ganharam o valor deste mês nos últimos 7 dias, com o Desfazer de cada uma

    Returns:
        ``{"status": "ok", "items": [{name, valor, mes, undo_token}]}``, no máximo 3, só as que ainda valem.
    """
    with cursor_dict() as cur:
        cur.execute(
            """SELECT u.token, u.payload FROM nami_undo u JOIN nami_valores_esperados v
                      ON v.subscription_id = u.payload->>'sub' AND v.mes = (u.payload->>'mes')::date AND v.origem = u.payload->>'origem'
                WHERE u.action = 'valor_esperado' AND u.undone_at IS NULL AND u.created_at > NOW() - INTERVAL '7 days'
                ORDER BY u.seq DESC LIMIT 3""")
        itens = [{"name": u["payload"]["name"], "valor": float(u["payload"]["valor"]), "mes": u["payload"]["mes"][:7], "undo_token": u["token"]}
                 for u in cur.fetchall()]
    return {"status": "ok", "items": itens}


@com_banco
def desfazer_entrada(undo_token: str) -> dict:
    """Desfaz uma ação das entradas: valor de conta atualizado, importação de arquivo ou "ignorar as antigas".

    Args:
        undo_token: O recibo devolvido pela ação, sem mudar.

    Returns:
        {"status": "ok", "changed": bool, "message"}. Repetir não muda nada.
    """
    from agents.nami import tools_importar  # noqa: F401 — registra como se desfaz a importação

    with cursor_dict() as cur:
        travar_entradas(cur)
        cur.execute("SELECT action, payload, undone_at FROM nami_undo WHERE token = %s AND action = ANY(%s) FOR UPDATE",
                    (_texto_limpo(undo_token), list(_DESFAZER)))
        feito = cur.fetchone()
        if feito is None:
            return erro("not_found", "Não achei o que desfazer.")
        if feito["undone_at"]:
            return {"status": "ok", "changed": False, "message": "Isso já tinha sido desfeito."}
        mudou, mensagem, *depois = _DESFAZER[feito["action"]](cur, feito["payload"])
        cur.execute("UPDATE nami_undo SET undone_at = clock_timestamp() WHERE token = %s", (_texto_limpo(undo_token),))
    # O que fala com outro domínio (reabrir um lembrete na Kaguya) só depois do commit.
    for acao in depois:
        acao()
    _touch_calendar()
    return {"status": "ok", "changed": mudou, "message": mensagem}


def _desfazer_valor(cur: Any, p: dict) -> tuple[bool, str]:
    """Voltar o valor de uma conta ao que era"""
    if voltar_valor_esperado(cur, p["sub"], date.fromisoformat(p["mes"]), p["origem"], p["antes"]):
        return True, f"{p['name']} voltou ao valor de antes."
    return False, f"O valor de {p['name']} já mudou depois disso, então deixei como está."


# Ação gravada em `nami_undo` -> como desfazer.
_DESFAZER = {"valor_esperado": _desfazer_valor}


def gasto_parecido(name: str, valor: float, data: date) -> dict | None:
    """Achar um gasto já lançado que parece ser o mesmo deste recibo (spec 099).

    Args:
        name: Loja.
        valor: Valor em reais.
        data: Dia da compra.

    Returns:
        ``{id, name, valor, data}`` do mais perto, ou ``None``. É só para perguntar: nada é ligado sozinho.
    """
    rows = run_select(
        "SELECT id, name, valor, data FROM transactions WHERE deleted = FALSE AND tipo = 'Despesa' AND valor = %(v)s "
        "AND data BETWEEN %(a)s AND %(b)s",
        {"v": round(valor, 2), "a": data - timedelta(days=JANELA_DIAS), "b": data + timedelta(days=JANELA_DIAS)})
    # Mesmo valor em dias vizinhos já basta para perguntar; o nome parecido só decide qual mostrar primeiro.
    rows.sort(key=lambda r: (not parecidos(name, r["name"]), abs((r["data"] - data).days)))
    if not rows:
        return None
    r = rows[0]
    return {"id": r["id"], "name": r["name"], "valor": float(r["valor"]), "data": r["data"].isoformat()}
