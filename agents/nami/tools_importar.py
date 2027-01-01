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

from agents.nami.extrato import ArquivoInvalido, ler_com_aviso
from agents.nami.pagamentos_fatura import desfazer_pagamentos, registrar_pagamentos
from agents.nami.pareamento import JANELA_DIAS, _mesma_loja, _mesma_origem, casar_um_a_um, conciliar_conjunto
from agents.nami.schema import com_banco, erro
from agents.nami.tools import _TZ, _touch_calendar
from agents.nami.tools_entradas import (
    _DESFAZER, Candidatos, carregar_candidatos, gravar_veredito, guardar_undo, travar_entradas,
)
from agents.nami.tools_inbox import (
    _agora, _origem_ativa, _texto_limpo, _travar, cursor_dict, devolver_on_cursor, reabrir_lembretes,
)
from agents.nami.tools_installments import parcela_date

FOLGA_DA_PARCELA = 5      # dias de diferença aceitos entre a data prevista da parcela e a da fatura
AMOSTRA = 3       # quantas linhas novas a prévia mostra


class _SoOlhar(Exception):
    """Interrompe a transação da prévia, para nada ficar gravado"""


def _casar_parcelas(linhas: list[dict], n: int, origem: tuple, candidatos: Candidatos) -> dict[int, dict]:
    """Achar, para as linhas "Loja n/N", a compra parcelada de que cada uma é a parcela `n`

    O aviso do banco guarda o total; a fatura traz a parcela, com diferença de centavos no arredondamento. Cada compra tem
    uma parcela `n` só: duas compras iguais no mesmo dia, ou a mesma compra feita de novo no mês seguinte, são duas.

    Args:
        linhas: Só as linhas da parcela `n`, em ordem fixa.
        n: Número da parcela.
        origem: ``(account_id, card_id)`` do arquivo.
        candidatos: Compras conhecidas, inclusive as que este arquivo acabou de criar.

    Returns:
        ``{posição em linhas: compra}``.
    """
    alvo = {"account_id": origem[0], "card_id": origem[1]}
    compras = [c for valor, lista in candidatos.items() if valor is not None for c in lista
               if c["kind"] == "gasto" and c["installments"] > 1 and n not in c["parcelas"] and _mesma_origem(c, alvo) is not False]
    por_id = {c["id"]: c for c in compras}
    opcoes: dict[int, list[tuple]] = {}
    for pos, li in enumerate(linhas):
        total, folga = li["valor"] * li["parcelas"], Decimal("0.01") * li["parcelas"]
        for c in compras:
            if c["installments"] != li["parcelas"] or abs(c["valor"] - total) > folga or not _mesma_loja(c["merchant"], li["merchant"]):
                continue
            # Alguns bancos repetem a data da compra em todas as parcelas; outros usam o mês de cada uma.
            inicial = c.get("parcela_inicial", 1)
            da_compra, da_parcela = abs((li["data"] - c["data"]).days), abs((li["data"] - parcela_date(c["data"], n - inicial)).days)
            if inicial > 1:
                # A 2ª parcela às vezes entra com o dia da compra, um mês antes do dela; aí a seguinte parece um mês adiantada.
                da_parcela = min(da_parcela, abs((li["data"] - parcela_date(c["data"], n - inicial + 1)).days))
            if da_compra <= JANELA_DIAS or da_parcela <= FOLGA_DA_PARCELA:
                # Entre duas compras possíveis, vale a de data mais perto.
                opcoes.setdefault(pos, []).append((c["status"] == "ignored", min(da_compra, da_parcela), str(c["data"]), str(c.get("occurred_at")), str(c["id"])))
    return {pos: por_id[o[-1]] for pos, o in casar_um_a_um(opcoes).items()}


def _transferencias(cur: Any, origem: tuple, linhas: list[dict]) -> set[int]:
    """Achar as linhas que são transferências já registradas nesta conta ou neste cartão; cada uma explica uma linha só"""
    dias = [li["data"] for li in linhas]
    cur.execute("SELECT id, valor, data FROM transactions WHERE deleted = FALSE AND tipo = 'Transferencia' AND (account_id = %s OR card_id = %s) "
                "AND data BETWEEN %s AND %s", (origem[0], origem[1], min(dias) - timedelta(days=JANELA_DIAS), max(dias) + timedelta(days=JANELA_DIAS)))
    por_valor: dict[Decimal, list[dict]] = {}
    for t in cur.fetchall():
        por_valor.setdefault(t["valor"], []).append(t)
    opcoes = {}
    for pos, li in enumerate(linhas):
        sinal = li["valor"] if li["kind"] != "gasto" else -li["valor"]
        perto = [(abs((t["data"] - li["data"]).days), str(t["data"]), t["id"]) for t in por_valor.get(sinal, [])]
        if perto := [p for p in perto if p[0] <= JANELA_DIAS]:
            opcoes[pos] = perto
    return set(casar_um_a_um(opcoes))


def _usar_valor_da_fatura(cur: Any, gasto: dict, valor: Decimal) -> dict | None:
    """Trocar o valor do recibo que veio por e-mail pelo que o banco cobrou

    Args:
        cur: Cursor da transação.
        gasto: Pendência criada pelo e-mail, já lançada ou não.
        valor: Valor da linha da fatura.

    Returns:
        ``{id, nome, antes, depois}``, com os valores em texto para o recibo do Desfazer; None se o dono já tinha mudado o valor.
    """
    row = _travar(cur, gasto["id"])        # espera um "Tá certo" que esteja no meio
    if row is None or row["valor"] != gasto["valor"]:
        return None
    if row["transaction_id"]:
        cur.execute("UPDATE transactions SET valor = %s, updated_at = NOW() WHERE id = %s AND valor = %s AND deleted = FALSE",
                    (valor, row["transaction_id"], row["valor"]))
        if cur.rowcount == 0:
            return None        # corrigido à mão no extrato: vale o que o dono escreveu
    cur.execute("UPDATE nami_inbox SET valor = %s WHERE id = %s", (valor, gasto["id"]))
    return {"id": gasto["id"], "nome": gasto["merchant"], "antes": str(gasto["valor"]), "depois": str(valor)}


def _voltar_valores(cur: Any, corrigidas: list[dict]) -> None:
    """Devolver o valor do e-mail, só onde ninguém mudou depois"""
    for c in sorted(corrigidas, key=lambda c: c["id"]):
        cur.execute("UPDATE nami_inbox SET valor = %s WHERE id = %s AND valor = %s RETURNING transaction_id", (c["antes"], c["id"], c["depois"]))
        if (r := cur.fetchone()) and r["transaction_id"]:
            cur.execute("UPDATE transactions SET valor = %s, updated_at = NOW() WHERE id = %s AND valor = %s", (c["antes"], r["transaction_id"], c["depois"]))


def _passar_linhas(cur: Any, linhas: list[dict], origem: tuple, lote: str) -> tuple[Counter, Counter, list[dict], list[dict]]:
    """Conciliar o arquivo inteiro de uma vez

    Returns:
        ``(contagem, motivos das que ficaram de fora, amostra das novas, compras do e-mail que passaram ao valor da fatura)``.
    """
    travar_entradas(cur)
    corrigidas: list[dict] = []
    conta, motivos, amostra = Counter(), Counter(li["motivo"] for li in linhas if li["kind"] == "fora"), []
    # Ordem fixa pelo conteúdo: embaralhar o arquivo não pode mudar nada.
    uteis = sorted((li for li in linhas if li["kind"] != "fora"), key=lambda li: (li["data"], li["valor"], li["merchant"] or "", li["kind"], li["parcela"], li["ref"]))
    if not uteis:
        return conta, motivos, amostra, corrigidas
    chave = origem[0] or origem[1]
    refs = {f"{chave}:{li['ref']}" for li in uteis}
    # Compra parcelada pode ter começado até 4 anos antes da parcela que está no arquivo. Numa fatura antiga é o contrário: a
    # Nami pode ter conhecido a compra numa parcela mais nova, então a busca olha também para a frente.
    folga = timedelta(days=1500 if any(li["parcelas"] > 1 for li in uteis) else 0)
    candidatos = carregar_candidatos(cur, uteis[0]["data"] - folga, uteis[-1]["data"] + folga, refs)

    transferidas = _transferencias(cur, origem, uteis)
    motivos["registrada"] += len(transferidas)
    cur.execute("SELECT c.ref FROM nami_comprovantes c WHERE c.source = 'import' AND c.ref = ANY(%s) AND (EXISTS (SELECT 1 FROM nami_inbox i WHERE i.id = c.inbox_id) "
                "OR EXISTS (SELECT 1 FROM transactions t WHERE t.id = c.transaction_id))", (list(refs),))
    lidas = {r["ref"] for r in cur.fetchall()}
    restam = [li for pos, li in enumerate(uteis) if pos not in transferidas]
    conta["ja_estavam"] = sum(f"{chave}:{li['ref']}" in lidas for li in restam)
    restam = [li for li in restam if f"{chave}:{li['ref']}" not in lidas]

    def gravar(li: dict, mov: dict, veredito: str, qual: dict | None, parcela: int | None = None) -> None:
        """Gravar uma linha e contar o que aconteceu; o que nasce aqui já vale para as próximas parcelas."""
        id = gravar_veredito(cur, mov, veredito, qual, ref=f"{chave}:{li['ref']}", ocorreu=datetime.combine(li["data"], time(12), _TZ), titulo="Importação",
                             batch_id=lote, parcela=parcela)
        conta[{"novo": "novas", "talvez": "talvez"}.get(veredito, "ja_estavam")] += 1
        if qual is not None and veredito == "certo" and parcela:
            qual["parcelas"].add(parcela)
        elif qual is not None and veredito == "certo" and qual["valor"] != mov["valor"] and (mudou := _usar_valor_da_fatura(cur, qual, mov["valor"])):
            corrigidas.append(mudou)
        if id:
            amostra.append({"nome": mov["merchant"], "valor": float(mov["valor"]), "data": li["data"].isoformat(), "kind": li["kind"]})
            if mov["installments"] > 1:
                candidatos.setdefault(mov["valor"], []).append(
                    {**mov, "tipo": "inbox", "id": id, "status": "pending", "fontes": {"import"}, "importado_em": set(), "parcelas": {parcela}})

    def movimento(li: dict, **mais: Any) -> dict:
        """Montar a linha no formato da conciliação."""
        return {"kind": li["kind"], "valor": li["valor"], "data": li["data"], "merchant": li["merchant"], "forma": li["forma"], "installments": 1,
                "card_last4": None, "account_id": origem[0], "card_id": origem[1], "source": "import", **mais}

    # 1) Compras à vista, entradas e estornos: todas juntas.
    simples = [li for li in restam if li["parcelas"] == 1]
    movs = [movimento(li) for li in simples]
    todos = [c for v in candidatos.values() for c in v]
    for li, mov, (veredito, qual) in zip(simples, movs, conciliar_conjunto(movs, todos)):
        gravar(li, mov, veredito, qual)
    # 2) Parceladas, da primeira parcela em diante: a 2/3 pode ser da compra que a 1/3 acabou de trazer.
    for n in sorted({li["parcela"] for li in restam if li["parcelas"] > 1}):
        desta = [li for li in restam if li["parcelas"] > 1 and li["parcela"] == n]
        donas = _casar_parcelas(desta, n, origem, candidatos)
        for pos, li in enumerate(desta):
            dona = donas.get(pos)
            if dona and n >= dona.get("parcela_inicial", 1):
                gravar(li, movimento(li), "certo", dona, parcela=n)
            elif dona is None and n < li["parcelas"]:
                # Compra nova para a Nami. No meio ("4 de 6"), nascem a 4, a 5 e a 6: as que faltam ainda ocupam o limite, e as
                # de antes já foram pagas em faturas antigas.
                gravar(li, movimento(li, valor=li["valor"] * li["parcelas"], installments=li["parcelas"], parcela_inicial=n), "novo", None, parcela=n)
            else:
                # Última parcela, ou uma fatura mais antiga de uma compra que já conheço: entra só o que foi cobrado.
                gravar(li, movimento(li, merchant=f"{li['merchant'] or 'Compra'} ({n} de {li['parcelas']})"), "novo", None)
    return conta, motivos, amostra, corrigidas


@com_banco
def importar(conteudo: bytes, nome: str, account_id: str = "", card_id: str = "", gravar: bool = False) -> dict:
    """Mostrar a prévia de um arquivo ou importá-lo (só a tela usa)

    Args:
        conteudo: Bytes do CSV, OFX, Excel (.xlsx) ou PDF.
        nome: Nome do arquivo, só para mostrar.
        account_id: Conta de que é o extrato; ou
        card_id: cartão de que é a fatura.
        gravar: False só mostra o que aconteceria.

    Returns:
        ``{"status": "ok", "novas", "talvez", "ja_estavam", "fora", "fora_motivos", "pagamentos", "corrigidas", "amostra", "aviso", "undo_token"}``.
        `fora_motivos` diz quantas ficaram de fora por fatura (pagamento sem cartão conhecido), no_saldo, propria, saldo, futura, registrada ou ilegivel; `aviso` pede uma
        conferida quando a soma do PDF não bate; `pagamentos` resume os da fatura, que entram direto como transferência
        (``{"quantos", "total", "conta", "abateu"}``, ver `pagamentos_fatura.py`); `corrigidas` lista as compras que vieram do e-mail e
        passam a ter o valor cobrado na fatura (``{"nome", "antes", "depois"}``); `undo_token` só vem quando algo mudou.
    """
    if bool(account_id) == bool(card_id):
        return erro("invalid", "Diga de qual conta ou de qual cartão é o arquivo.")
    try:
        linhas, aviso = ler_com_aviso(conteudo, cartao=bool(card_id))
    except ArquivoInvalido as exc:
        return erro("invalid", str(exc))
    amanha = _agora().date() + timedelta(days=1)
    if any(li["data"] and (li["data"] > amanha + timedelta(days=366) or li["data"].year < 2000) for li in linhas):
        return erro("invalid", "Há datas estranhas neste arquivo. Confira se ele é a fatura ou o extrato.")
    origem, lote, token = (_texto_limpo(account_id) or None, _texto_limpo(card_id) or None), str(uuid.uuid4()), None
    conta, motivos, amostra, corrigidas = Counter(), Counter(), [], []
    try:
        with cursor_dict() as cur:
            if _origem_ativa(cur, *origem) is None:
                return erro("invalid", "Não achei essa conta ou esse cartão.")
            conta, motivos, amostra, corrigidas = _passar_linhas(cur, linhas, origem, lote)
            pagamentos, transferencias = registrar_pagamentos(cur, linhas, origem, motivos)
            if not gravar:
                raise _SoOlhar
            cur.execute("SELECT 1 FROM nami_comprovantes WHERE batch_id = %s LIMIT 1", (lote,))
            if cur.fetchone() or transferencias:
                token = guardar_undo(cur, "importacao", {"lote": lote, "nome": _texto_limpo(nome)[:80], "pagamentos": transferencias, "corrigidas": corrigidas})
    except _SoOlhar:
        pass
    return {"status": "ok", **{c: conta[c] for c in ("novas", "talvez", "ja_estavam")}, "fora": sum(motivos.values()),
            "fora_motivos": {m: n for m, n in motivos.items() if n}, "pagamentos": pagamentos,
            "corrigidas": [{"nome": c["nome"], "antes": float(c["antes"]), "depois": float(c["depois"])} for c in corrigidas], "amostra": amostra[:AMOSTRA], "aviso": aviso, "undo_token": token}


def _desfazer_importacao(cur: Any, p: dict) -> tuple:
    """Tirar tudo o que o arquivo trouxe, numa transação só: pendências, lançamentos já confirmados, pagamentos da fatura e comprovantes

    Trava as mesmas linhas que o "Tá certo" trava. Se um aceite está no meio, espera ele terminar e o desfaz junto; se
    chega depois, ele não acha mais a pendência. Nunca sobra um gasto sem dono.
    """
    cur.execute("SELECT i.id FROM nami_inbox i WHERE i.id IN (SELECT inbox_id FROM nami_comprovantes WHERE batch_id = %s AND criou) "
                "ORDER BY i.id FOR UPDATE", (p["lote"],))
    ids = [r["id"] for r in cur.fetchall()]
    # Lê de novo já com a trava: a situação é a de agora, e não a de quando a consulta começou.
    cur.execute("SELECT DISTINCT inbox_id FROM nami_comprovantes WHERE batch_id IS DISTINCT FROM %s AND inbox_id = ANY(%s)", (p["lote"], ids))
    # Aviso ou e-mail que chegou depois confirma o gasto por conta própria: ele fica.
    ficam = {r["inbox_id"] for r in cur.fetchall()}
    saem = [id for id in ids if id not in ficam]
    cur.execute("SELECT id FROM nami_inbox WHERE id = ANY(%s) AND status = 'accepted' ORDER BY id", (saem,))
    lembretes: list[int] = []
    for r in cur.fetchall():
        # A mesma regra do Desfazer comum: devolve parcela, conta fixa, empréstimo e a regra da loja.
        lembretes += devolver_on_cursor(cur, _travar(cur, r["id"]))[1]
    cur.execute("DELETE FROM nami_comprovantes WHERE batch_id = %s", (p["lote"],))
    cur.execute("UPDATE nami_inbox SET talvez_de = NULL WHERE talvez_de->>'id' = ANY(%s)", (saem,))
    cur.execute("DELETE FROM nami_inbox WHERE id = ANY(%s)", (saem,))
    desfazer_pagamentos(cur, p.get("pagamentos", []))        # recibo de antes desta regra não tem a lista
    _voltar_valores(cur, p.get("corrigidas", []))
    mensagem = "Importação desfeita." + (f" Mantive {len(ficam)} que também chegaram por outro caminho." if ficam else "")
    return True, mensagem, lambda: reabrir_lembretes(lembretes)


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
