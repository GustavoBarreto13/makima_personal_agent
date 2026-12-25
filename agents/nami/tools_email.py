"""Passo da Nami no digest de e-mails: gastos, contas que chegaram e boletos (spec 092, US 2 e 11).

    separar_boletos -> (o resto vai para a classificação da Lucy) -> processar_emails -> linha_da_nami

Cada e-mail entra numa transação própria: um e-mail estranho não estraga os outros. Rodar de novo não muda nada, porque o
id do e-mail fica guardado em `nami_comprovantes`.

Usage:
    boletos = separar_boletos(emails)
    processar_emails(emails_classificados, boletos)
    linha_da_nami("2026-12-22")   # "Nami: 2 gastos do e-mail já estavam lá, 1 novo pra conferir."
"""

from __future__ import annotations

import logging
import re
from datetime import date

from agents.nami.boleto import achar_linha, ler_boleto
from agents.nami.email_parse import ler_email, quando_chegou
from agents.nami.pdf_texto import extrair_texto
from agents.nami.schema import ensure_schema
from agents.nami.sigilo import email_de_saude, nome_publico
from agents.nami.tools import _norm
from agents.nami.tools_boletos import chegou_boleto, limpar_pdfs_antigos
from agents.nami.tools_entradas import registrar_conta, registrar_movimento
from agents.nami.tools_inbox import _agora, cursor_dict

logger = logging.getLogger(__name__)

_PARECE_BOLETO = re.compile(r"\bboletos?\b|\b(?:segunda|2a?) via\b|\blinha digitavel\b|\bcobranca\b")
# O comprovante de um pagamento já feito também traz a linha digitável: ele é gasto, não boleto a pagar.
_JA_PAGO = re.compile(r"\bcomprovante\b|\brecibo\b|\bpagamento\s+(?:\w+\s+){0,3}(?:confirmado|realizado|efetuado|recebido|aprovado)\b|\bfoi pago\b")


def _ler_local(e: dict, hoje: date) -> dict | None:
    """Ver se um e-mail precisa ficar só na Makima; ver `separar_boletos`"""
    assunto, corpo, quem = e.get("subject") or "", e.get("texto") or "", e.get("from_name") or ""
    pdfs = [{**p, "texto": extrair_texto(p["conteudo"]) if p["conteudo"] else None} for p in e.get("pdfs") or []]
    pago = bool(_JA_PAGO.search(_norm(assunto)))
    fala_de_boleto = bool(_PARECE_BOLETO.search(_norm(f"{assunto} {corpo[:1500]}")))
    itens = []
    for p in pdfs:
        ilegivel = not (p["texto"] or "").strip()
        if not (ilegivel or fala_de_boleto or achar_linha(p["texto"], hoje)):
            continue
        lido = ler_boleto("" if ilegivel else f"{p['texto']}\n{corpo}", assunto, quem, hoje)
        if ilegivel:
            # Sem ler o PDF não dá para garantir que não é de saúde.
            lido.update(suspeita=True, saude="sim" if lido["saude"] == "sim" else "duvida")
        itens.append({"lido": lido, "pdf": p["conteudo"], "nome": p["nome"]})
    if not itens and achar_linha(corpo, hoje):
        lido = ler_boleto(corpo, assunto, quem, hoje)
        itens = [{"lido": lido, "pdf": None, "nome": None}]
    if itens:
        # Só é "fatura" se não houver nenhum outro boleto junto: os dois podem vir no mesmo e-mail.
        fatura = all(b["lido"]["fatura_de_cartao"] for b in itens)
        return {"tipo": "fatura" if fatura else "pago" if pago else "boleto", "itens": [b for b in itens if not b["lido"]["fatura_de_cartao"]] or itens}
    if email_de_saude(quem, e.get("from_addr"), assunto, bool(e.get("has_list_headers")), " ".join(p["texto"] or "" for p in pdfs)):
        return {"tipo": "saude", "itens": []}       # exame, consulta, plano: não é boleto, mas também não vai à IA
    return None


def separar_boletos(emails: list[dict]) -> dict[str, dict]:
    """Achar os e-mails que NÃO podem ir para a classificação por IA, lendo tudo aqui dentro

    Fica na Makima todo e-mail com boleto, com PDF que não deu para ler ou de saúde (remetente, assunto ou PDF).

    Args:
        emails: Formato de `gmail_imap.fetch_emails`.

    Returns:
        ``{imap_uid: {"tipo", "itens": [{lido, pdf, nome}]}}``. `tipo` é "boleto" (a pagar), "pago" (comprovante), "fatura"
        (do cartão, que a Nami já acompanha) ou "saude". Do que não deu para ler, os campos vêm em branco.
    """
    hoje, achados = _agora().date(), {}
    for e in emails:
        try:
            local = _ler_local(e, hoje)
        except Exception as exc:  # noqa: BLE001 — um anexo ruim não derruba o digest
            logger.warning("Nami: um e-mail não pôde ser lido (%s)", type(exc).__name__)
            # Na falha, tranca: se havia PDF ou cara de boleto, o e-mail fica aqui, com tudo em branco.
            if email_de_saude(e.get("from_name"), e.get("from_addr"), e.get("subject"), bool(e.get("has_list_headers"))):
                achados[e["imap_uid"]] = {"tipo": "saude", "itens": []}
                continue
            if not e.get("pdfs") and not _PARECE_BOLETO.search(_norm(f"{e.get('subject') or ''} {e.get('texto') or ''}")):
                continue
            vazio = {"linha": None, "valor": None, "vencimento": None, "cobrador": e.get("from_name") or None, "saude": "duvida", "suspeita": True}
            primeiro = (e.get("pdfs") or [{"conteudo": None, "nome": None}])[0]
            local = {"tipo": "boleto", "itens": [{"lido": vazio, "pdf": primeiro["conteudo"], "nome": primeiro["nome"]}]}
        if local:
            achados[e["imap_uid"]] = local
    return achados


def classificar_boleto(uid: str, local: dict) -> dict:
    """Classificar sem IA um e-mail que ficou na Makima, no formato da Lucy; não diz quem cobra se puder ser de saúde"""
    base = {"uid": uid, "category": "Finance", "priority": "medium", "action": "ler"}
    if local["tipo"] == "saude":
        return {**base, "category": "Health", "reservado": True, "summary": "E-mail de saúde. Fica só na Makima."}
    if local["tipo"] == "fatura":
        return {**base, "summary": "Fatura do cartão. Ela aparece em Cartões, na Nami."}
    lido = local["itens"][0]["lido"]
    categoria = "Health" if lido["saude"] == "sim" else "Finance"
    # Saúde ou dúvida: o Hermes não recebe nem quem mandou nem o assunto.
    base["reservado"] = any(b["lido"]["saude"] != "nao" for b in local["itens"])
    if local["tipo"] == "pago":
        return {**base, "category": categoria, "summary": "Comprovante de pagamento. Está na Nami, pra conferir."}
    quem = f" de {lido['cobrador']}" if lido["saude"] == "nao" and lido["cobrador"] else ""
    vence = f", vence em {lido['vencimento']:%d/%m}" if lido["vencimento"] else ""
    return {**base, "category": categoria, "action": "agir", "summary": f"Boleto{quem}{vence}. Está na Nami, esperando você."}


def processar_emails(emails: list[dict], boletos: dict[str, dict]) -> None:
    """Passar os e-mails de dinheiro pela conciliação

    Args:
        emails: E-mails já juntos com a classificação (`category`, `subcategory`, `financeiro`).
        boletos: O que `separar_boletos` devolveu.
    """
    if not ensure_schema():
        raise RuntimeError("tabelas da Nami indisponíveis")
    agora = _agora()
    for e in emails:
        ref = e.get("gmail_msgid")
        # Sem o id permanente do Gmail não dá para garantir que rodar de novo não duplica.
        if not ref or e.get("subcategory") == "Newsletter":
            continue
        assunto, chegou = e.get("subject") or "", quando_chegou(e.get("date"), agora).date()
        try:
            with cursor_dict() as cur:
                if local := boletos.get(e["imap_uid"]):
                    for i, b in enumerate(local["itens"] if local["tipo"] in ("boleto", "pago") else []):
                        parte = f"{ref}#{i}" if i else ref
                        if local["tipo"] == "boleto":
                            chegou_boleto(cur, parte, b["lido"], b["pdf"], b["nome"], assunto, chegou)
                            continue
                        # Comprovante de um boleto já pago: é um gasto para conferir, e passa pela conciliação de sempre.
                        valor = b["lido"]["valor"]
                        registrar_movimento(
                            cur, {"kind": "gasto" if valor else "nao_entendi", "valor": valor, "merchant": b["lido"]["cobrador"], "forma": "boleto",
                                  "installments": 1, "card_last4": None},
                            source="email", ref=parte, ocorreu=quando_chegou(e.get("date"), agora), titulo=assunto,
                            texto="Chegou um comprovante em PDF que não consegui ler.")
                    continue
                lido = ler_email(e, e, agora)
                if lido is None:
                    continue
                if lido["tipo"] == "conta":
                    registrar_conta(cur, ref, lido["cobrador"], assunto, lido["valor"], lido["vencimento"], chegou)
                else:
                    registrar_movimento(cur, lido["lido"], source="email", ref=ref, ocorreu=lido["ocorreu"], app=lido["app"],
                                        titulo=assunto, tem_hora=False, data=lido["data"])
        except Exception as exc:  # noqa: BLE001 — a transação deste e-mail voltou atrás; os outros seguem
            logger.warning("Nami: pulei um e-mail (%s)", type(exc).__name__)
    with cursor_dict() as cur:
        limpar_pdfs_antigos(cur)


def _plural(n: int, um: str, varios: str) -> str:
    """Escrever "1 gasto" ou "2 gastos" """
    return f"{n} {um if n == 1 else varios}"


def linha_da_nami(dia: str | date) -> str | None:
    """Resumir em uma linha o que os e-mails de um dia trouxeram (FR-020)

    Conta pelo que está guardado, e não pelo que esta execução fez: rodar de novo dá a mesma frase.

    Args:
        dia: Dia dos e-mails, como em `lucy_emails.received_date`.

    Returns:
        A frase, ou None se não houve nada de dinheiro.
    """
    if not ensure_schema():
        return None
    with cursor_dict() as cur:
        cur.execute("SELECT c.criou, c.outro, c.merchant, c.valor, s.categoria FROM nami_comprovantes c JOIN lucy_emails e ON e.gmail_uid = SPLIT_PART(c.ref, '#', 1) "
                    "LEFT JOIN subscriptions s ON s.id = SPLIT_PART(c.outro, ':', 2) "
                    "WHERE c.source = 'email' AND e.received_date = %s ORDER BY c.created_at", (dia,))
        linhas = cur.fetchall()
    gastos = [c for c in linhas if not c["outro"]]
    novos, estavam = sum(c["criou"] for c in gastos), sum(not c["criou"] for c in gastos)
    contas = [c for c in linhas if (c["outro"] or "").startswith("conta:")]
    duvidas = [c for c in linhas if (c["outro"] or "").startswith("duvida:")]
    boletos = sum(c["criou"] for c in linhas if (c["outro"] or "").startswith("boleto:"))
    partes = []
    if estavam:
        partes.append(_plural(estavam, "gasto do e-mail já estava lá", "gastos do e-mail já estavam lá"))
    if novos:
        partes.append(_plural(novos, "novo pra conferir", "novos pra conferir"))
    if contas:
        reais = f"{contas[0]['valor']:,.2f}".replace(",", "_").replace(".", ",").replace("_", ".")
        partes.append(f"{nome_publico(contas[0]['merchant'], contas[0]['categoria'])} veio R$ {reais}" if len(contas) == 1 else f"{len(contas)} contas com o valor deste mês")
    if duvidas:
        partes.append(f"{nome_publico(duvidas[0]['merchant'], duvidas[0]['categoria'])} veio com um valor bem diferente, vale olhar")
    if boletos:
        partes.append(_plural(boletos, "boleto esperando você", "boletos esperando você"))
    return f"Nami: {', '.join(partes)}." if partes else None
