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

from agents.nami.pareamento import JANELA_DIAS, conciliar
from agents.nami.schema import com_banco, erro
from agents.nami.tools import _norm, _touch_calendar
from agents.nami.tools_inbox import (
    _LANCAMENTOS, _SELECT, _texto_limpo, cursor_dict, banco_da, inserir_pendencia, _sugerir_origem,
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
    cur.execute("SELECT source, ref, inbox_id, transaction_id FROM nami_comprovantes")
    fontes: dict[str, set[str]] = defaultdict(set)
    for c in cur.fetchall():
        if c["source"] == "import" and refs_do_arquivo is not None and c["ref"] not in refs_do_arquivo:
            continue
        fontes[c["inbox_id"] or c["transaction_id"] or ""].add(c["source"])
    achados: Candidatos = defaultdict(list)
    cur.execute(_SELECT + " WHERE i.data BETWEEN %(de)s AND %(ate)s AND i.valor IS NOT NULL ORDER BY i.created_at, i.id", faixa)
    for i in cur.fetchall():
        if i["status"] == "accepted" and not i["vivo"]:
            continue        # o lançamento foi apagado: não explica mais nada
        # Aviso antigo, de antes dos comprovantes, também conta como visto pelo banco.
        proprias = {i["source"]} if i["source"] not in ("import", "email") else set()
        achados[centavos(i["valor"])].append({**i, "tipo": "inbox", "valor": centavos(i["valor"]), "fontes": fontes[i["id"]] | proprias})
    cur.execute(_LANCAMENTOS, faixa)
    for t in cur.fetchall():
        kind = "gasto" if t["tipo"] == "Despesa" else "estorno" if t["card_id"] else "entrada"
        achados[centavos(t["valor"])].append({
            "tipo": "transaction", "id": t["id"], "kind": kind, "valor": centavos(t["valor"]), "data": t["data"], "merchant": t["name"],
            "installments": t["parcelas"], "account_id": t["account_id"], "card_id": t["card_id"], "status": "lancado",
            "fontes": fontes[t["id"]]})
    return achados


def guardar_comprovante(cur: Any, source: str, ref: str, *, inbox_id: str | None = None, transaction_id: str | None = None,
                        criou: bool = False, batch_id: str | None = None, mov: dict | None = None) -> None:
    """Anotar que este aviso, e-mail ou linha já foi lido, e a que gasto se refere"""
    mov = mov or {}
    cur.execute(
        """INSERT INTO nami_comprovantes (id, source, ref, inbox_id, transaction_id, criou, batch_id, data, valor, merchant)
           VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s) ON CONFLICT (source, ref) DO UPDATE
             SET inbox_id = EXCLUDED.inbox_id, transaction_id = EXCLUDED.transaction_id, criou = EXCLUDED.criou, batch_id = EXCLUDED.batch_id""",
        (str(uuid.uuid4()), source, ref, inbox_id, transaction_id, criou, batch_id, mov.get("data"), mov.get("valor"), mov.get("merchant")))


def ja_lido(cur: Any, source: str, ref: str) -> bool:
    """Dizer se este e-mail ou esta linha já passou por aqui; comprovante de algo que não existe mais não conta"""
    cur.execute("SELECT 1 FROM nami_comprovantes c WHERE source = %s AND ref = %s "
                "AND (EXISTS (SELECT 1 FROM nami_inbox i WHERE i.id = c.inbox_id) "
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
                        candidatos: Candidatos | None = None) -> dict:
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
        candidatos: Lista já carregada, para arquivos grandes.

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
    if candidatos is None:
        candidatos = carregar_candidatos(cur, dia, dia)
    possiveis = candidatos.get(mov["valor"], []) if mov["valor"] is not None else []
    if source == "banco":
        # Aviso contra aviso ou contra gasto digitado continua sendo pergunta (US 1, cenário 7): a caixa já a faz na leitura.
        possiveis = [c for c in possiveis if c["tipo"] == "inbox" and "banco" not in c["fontes"]]
    veredito, qual = conciliar(mov, possiveis)
    if veredito == "certo":
        qual["fontes"].add(source)
        guardar_comprovante(cur, source, ref, batch_id=batch_id, mov=mov, **{"inbox_id" if qual["tipo"] == "inbox" else "transaction_id": qual["id"]})
        return {"veredito": "certo", "id": None}
    novo = inserir_pendencia(
        cur, {**lido, "valor": mov["valor"]}, source=source, app=app, titulo=titulo, texto=texto, fingerprint=fingerprint or ref, ocorreu=ocorreu,
        tem_hora=tem_hora, data=dia, account_id=account_id, card_id=card_id,
        talvez={"kind": qual["tipo"], "id": qual["id"]} if qual else None)
    guardar_comprovante(cur, source, ref, inbox_id=novo, criou=True, batch_id=batch_id, mov=mov)
    if mov["valor"] is not None:
        # As próximas linhas do mesmo arquivo já enxergam esta.
        candidatos.setdefault(mov["valor"], []).append({**mov, "tipo": "inbox", "id": novo, "status": "pending", "fontes": {source}})
    return {"veredito": veredito, "id": novo}
