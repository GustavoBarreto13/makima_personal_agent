"""Importar fatura ou extrato: cada linha passa pela mesma conciliação e vira pendência (spec 092, FR-048).

A prévia roda exatamente o mesmo código da importação e depois volta atrás, então os números que ela mostra são os que
vão acontecer. Desfazer tira tudo o que o arquivo trouxe, menos o que outra fonte também confirmou.

Usage:
    previa = importar(conteudo, "fatura.csv", card_id=cartao, gravar=False)
    feito = importar(conteudo, "fatura.csv", card_id=cartao, gravar=True)
"""

from __future__ import annotations

import json
import uuid
from collections import Counter
from datetime import date, datetime, time, timedelta
from decimal import Decimal
from typing import Any

from agents.nami.extrato import ArquivoInvalido, ler_arquivo
from agents.nami.pareamento import JANELA_DIAS, _mesma_loja, _mesma_origem
from agents.nami.schema import com_banco, erro
from agents.nami.tools import _TZ, _touch_calendar
from agents.nami.tools_entradas import (
    _DESFAZER, Candidatos, carregar_candidatos, guardar_comprovante, guardar_undo, ja_lido, registrar_movimento, travar_entradas,
)
from agents.nami.tools_inbox import _agora, _origem_ativa, _recibo, _texto_limpo, cursor_dict, restore_inbox

AMOSTRA = 3       # quantas linhas novas a prévia mostra


class _SoOlhar(Exception):
    """Interrompe a transação da prévia, para nada ficar gravado"""


def _compra_parcelada(linha: dict, origem: tuple, candidatos: Candidatos) -> dict | None:
    """Achar a compra parcelada de que esta linha ("Loja 3/12") é uma parcela

    O aviso do banco guarda o total; a fatura traz a parcela, com diferença de centavos no arredondamento.
    """
    total, folga = linha["valor"] * linha["parcelas"], Decimal("0.01") * linha["parcelas"]
    alvo = {"account_id": origem[0], "card_id": origem[1]}
    for valor, lista in candidatos.items():
        if valor is None or abs(valor - total) > folga:
            continue
        for c in lista:
            # Alguns bancos repetem a data da compra em todas as parcelas; outros usam a do mês de cada uma.
            dias = (linha["data"] - c["data"]).days
            if (c["installments"] == linha["parcelas"] and c["kind"] == "gasto" and _mesma_origem(c, alvo) is not False
                    and _mesma_loja(c["merchant"], linha["merchant"]) and -JANELA_DIAS <= dias <= 31 * linha["parcelas"]):
                return c
    return None


def _transferencias(cur: Any, origem: tuple, de: date, ate: date) -> list[tuple[Decimal, date]]:
    """Transferências já registradas nesta conta ou neste cartão: a linha delas no extrato não é gasto novo"""
    cur.execute("SELECT valor, data FROM transactions WHERE deleted = FALSE AND tipo = 'Transferencia' AND (account_id = %s OR card_id = %s) "
                "AND data BETWEEN %s AND %s", (origem[0], origem[1], de - timedelta(days=JANELA_DIAS), ate + timedelta(days=JANELA_DIAS)))
    return [(t["valor"], t["data"]) for t in cur.fetchall()]


def _passar_linhas(cur: Any, linhas: list[dict], origem: tuple, lote: str) -> tuple[Counter, list[dict]]:
    """Conciliar cada linha; devolve a contagem e uma amostra das novas"""
    travar_entradas(cur)
    dias = [li["data"] for li in linhas]
    refs = {f"{origem[0] or origem[1]}:{li['ref']}" for li in linhas}
    # Compra parcelada pode ter começado até 4 anos antes da parcela que está no arquivo.
    parcelada = any(li["parcelas"] > 1 for li in linhas)
    candidatos = carregar_candidatos(cur, min(dias) - timedelta(days=1500 if parcelada else 0), max(dias), refs)
    transferencias = _transferencias(cur, origem, min(dias), max(dias))
    conta, amostra = Counter(), []
    for li in linhas:
        ref = f"{origem[0] or origem[1]}:{li['ref']}"
        if li["kind"] == "fora":
            conta["fora"] += 1
            continue
        sinal = li["valor"] if li["kind"] != "gasto" else -li["valor"]
        ja = next((t for t in transferencias if t[0] == sinal and abs((t[1] - li["data"]).days) <= JANELA_DIAS), None)
        if ja:
            transferencias.remove(ja)      # uma transferência explica uma linha só
            conta["fora"] += 1
            continue
        lido = {"kind": li["kind"], "valor": li["valor"], "merchant": li["merchant"], "forma": li["forma"], "installments": 1, "card_last4": None}
        if li["parcelas"] > 1:
            if ja_lido(cur, "import", ref):
                conta["ja_estavam"] += 1
                continue
            if dona := _compra_parcelada(li, origem, candidatos):
                guardar_comprovante(cur, "import", ref, batch_id=lote, mov=li, **{"inbox_id" if dona["tipo"] == "inbox" else "transaction_id": dona["id"]})
                conta["ja_estavam"] += 1
                continue
            if li["parcela"] == 1:
                lido.update(valor=li["valor"] * li["parcelas"], installments=li["parcelas"])
            else:
                # Não conheço a compra: entra só a parcela que foi cobrada, sem inventar as outras.
                lido["merchant"] = f"{li['merchant'] or 'Compra'} ({li['parcela']} de {li['parcelas']})"
        r = registrar_movimento(cur, lido, source="import", ref=ref, ocorreu=datetime.combine(li["data"], time(12), _TZ), data=li["data"],
                                titulo="Importação", origem=origem, batch_id=lote, candidatos=candidatos)
        conta[{"novo": "novas", "talvez": "talvez"}.get(r["veredito"], "ja_estavam")] += 1
        if r["id"] and len(amostra) < AMOSTRA:
            amostra.append({"nome": lido["merchant"], "valor": float(lido["valor"]), "data": li["data"].isoformat(), "kind": li["kind"]})
    return conta, amostra


@com_banco
def importar(conteudo: bytes, nome: str, account_id: str = "", card_id: str = "", gravar: bool = False) -> dict:
    """Mostrar a prévia de um arquivo ou importá-lo (só a tela usa)

    Args:
        conteudo: Bytes do CSV ou OFX.
        nome: Nome do arquivo, só para mostrar.
        account_id: Conta de que é o extrato; ou
        card_id: cartão de que é a fatura.
        gravar: False só mostra o que aconteceria.

    Returns:
        ``{"status": "ok", "novas", "talvez", "ja_estavam", "fora", "amostra", "undo_token"}``. `undo_token` só vem quando algo mudou.
    """
    if bool(account_id) == bool(card_id):
        return erro("invalid", "Diga de qual conta ou de qual cartão é o arquivo.")
    try:
        linhas = ler_arquivo(conteudo, cartao=bool(card_id))
    except ArquivoInvalido as exc:
        return erro("invalid", str(exc))
    amanha = _agora().date() + timedelta(days=1)
    if any(li["data"] > amanha + timedelta(days=366) or li["data"].year < 2000 for li in linhas):
        return erro("invalid", "Há datas estranhas neste arquivo. Confira se ele é a fatura ou o extrato.")
    origem, lote, token = (_texto_limpo(account_id) or None, _texto_limpo(card_id) or None), str(uuid.uuid4()), None
    conta, amostra = Counter(), []
    try:
        with cursor_dict() as cur:
            if _origem_ativa(cur, *origem) is None:
                return erro("invalid", "Não achei essa conta ou esse cartão.")
            conta, amostra = _passar_linhas(cur, linhas, origem, lote)
            if not gravar:
                raise _SoOlhar
            cur.execute("SELECT 1 FROM nami_comprovantes WHERE batch_id = %s LIMIT 1", (lote,))
            if cur.fetchone():
                token = guardar_undo(cur, "importacao", {"lote": lote, "nome": _texto_limpo(nome)[:80]})
    except _SoOlhar:
        pass
    return {"status": "ok", **{c: conta[c] for c in ("novas", "talvez", "ja_estavam", "fora")}, "amostra": amostra, "undo_token": token}


def _desfazer_importacao(cur: Any, p: dict) -> tuple[bool, str]:
    """Tirar tudo o que o arquivo trouxe: pendências, lançamentos já confirmados e comprovantes"""
    cur.execute("SELECT i.id, i.status, i.action_seq FROM nami_inbox i JOIN nami_comprovantes c ON c.inbox_id = i.id "
                "WHERE c.batch_id = %s AND c.criou ORDER BY i.id FOR UPDATE OF i", (p["lote"],))
    itens = cur.fetchall()
    cur.execute("SELECT DISTINCT inbox_id FROM nami_comprovantes WHERE batch_id IS DISTINCT FROM %s AND inbox_id = ANY(%s)", (p["lote"], [i["id"] for i in itens]))
    # Aviso ou e-mail que chegou depois confirma o gasto por conta própria: ele fica.
    ficam = {r["inbox_id"] for r in cur.fetchall()}
    saem = [i["id"] for i in itens if i["id"] not in ficam]
    cur.execute("DELETE FROM nami_comprovantes WHERE batch_id = %s", (p["lote"],))
    cur.execute("UPDATE nami_inbox SET talvez_de = NULL WHERE talvez_de->>'id' = ANY(%s)", (saem,))
    cur.execute("DELETE FROM nami_inbox WHERE id = ANY(%s)", (saem,))
    mensagem = "Importação desfeita." + (f" Mantive {len(ficam)} que também chegaram por outro caminho." if ficam else "")
    return True, mensagem


def devolver_confirmadas(token: str) -> None:
    """Desfazer antes os "Tá certo" dados nas linhas do arquivo, com a regra de sempre (parcela, conta fixa, empréstimo)"""
    with cursor_dict() as cur:
        cur.execute("SELECT payload->>'lote' AS lote FROM nami_undo WHERE token = %s AND action = 'importacao' AND undone_at IS NULL", (_texto_limpo(token),))
        if not (u := cur.fetchone()):
            return
        cur.execute("SELECT i.id, i.action_seq FROM nami_inbox i JOIN nami_comprovantes c ON c.inbox_id = i.id WHERE c.batch_id = %s AND c.criou "
                    "AND i.status = 'accepted' AND NOT EXISTS (SELECT 1 FROM nami_comprovantes o WHERE o.inbox_id = i.id AND o.batch_id IS DISTINCT FROM %s)",
                    (u["lote"], u["lote"]))
        recibos = [_recibo(i["id"], i["action_seq"]) for i in cur.fetchall()]
    for n in range(0, len(recibos), 50):
        restore_inbox(recibos[n:n + 50])


@com_banco
def ignore_old_inbox(antes_de: str) -> dict:
    """Ignora de uma vez as pendências mais antigas que uma data. Os gastos digitados e os já confirmados não mudam.

    Args:
        antes_de: Data AAAA-MM-DD; pendências de antes desse dia saem da caixa.

    Returns:
        {"status": "ok", "ignored": quantas, "undo_token"}: para desfazer, passe `undo_token` a desfazer_entrada.
    """
    try:
        limite = date.fromisoformat(antes_de)
    except ValueError:
        return erro("invalid", "A data precisa ser AAAA-MM-DD.")
    with cursor_dict() as cur:
        cur.execute("SELECT id FROM nami_inbox WHERE status = 'pending' AND data < %s ORDER BY id FOR UPDATE", (limite,))
        ids = [i["id"] for i in cur.fetchall()]
        if not ids:
            return {"status": "ok", "ignored": 0, "undo_token": None}
        cur.execute("UPDATE nami_inbox SET status = 'ignored', resolved_at = clock_timestamp(), action_seq = action_seq + 1 WHERE id = ANY(%s) "
                    "RETURNING id, action_seq", (ids,))
        token = guardar_undo(cur, "ignorar_antigas", {"itens": {i["id"]: i["action_seq"] for i in cur.fetchall()}})
    _touch_calendar()
    return {"status": "ok", "ignored": len(ids), "undo_token": token}


def _desfazer_antigas(cur: Any, p: dict) -> tuple[bool, str]:
    """Devolver à caixa só as que ninguém mexeu depois"""
    cur.execute("UPDATE nami_inbox i SET status = 'pending', resolved_at = NULL FROM jsonb_each_text(%s::jsonb) x "
                "WHERE i.id = x.key AND i.action_seq = x.value::int AND i.status = 'ignored' RETURNING i.id", (json.dumps(p["itens"]),))
    n = len(cur.fetchall())
    return n > 0, "Elas voltaram para a caixa." if n else "Essas já tinham mudado."


_DESFAZER.update(importacao=_desfazer_importacao, ignorar_antigas=_desfazer_antigas)
