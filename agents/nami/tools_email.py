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
from agents.nami.tools import _norm
from agents.nami.tools_boletos import chegou_boleto, limpar_pdfs_antigos
from agents.nami.tools_entradas import registrar_conta, registrar_movimento
from agents.nami.tools_inbox import _agora, cursor_dict

logger = logging.getLogger(__name__)

_PARECE_BOLETO = re.compile(r"\bboletos?\b|\b(?:segunda|2a?) via\b|\blinha digitavel\b|\bcobranca\b")
# O comprovante de um pagamento já feito também traz a linha digitável: ele é gasto, não boleto a pagar.
_JA_PAGO = re.compile(r"\bcomprovante\b|\brecibo\b|\bpagamento\s+(?:\w+\s+){0,3}(?:confirmado|realizado|efetuado|recebido|aprovado)\b|\bfoi pago\b")


def separar_boletos(emails: list[dict]) -> dict[str, list[dict]]:
    """Achar os e-mails que trazem boleto a pagar, lendo tudo aqui dentro

    Args:
        emails: Formato de `gmail_imap.fetch_emails`.

    Returns:
        ``{imap_uid: [{lido, pdf, nome}]}``. PDF ilegível só conta se o e-mail disser que é boleto; aí os campos vêm em branco.
    """
    hoje, achados = _agora().date(), {}
    for e in emails:
        try:
            assunto, corpo = e.get("subject") or "", e.get("texto") or ""
            if _JA_PAGO.search(_norm(assunto)):
                continue
            fala_de_boleto = bool(_PARECE_BOLETO.search(_norm(f"{assunto} {corpo[:1500]}")))
            lidos = []
            for pdf in e.get("pdfs") or []:
                texto = extrair_texto(pdf["conteudo"]) or ""
                if achar_linha(texto, hoje) or fala_de_boleto:
                    lidos.append({"lido": ler_boleto(f"{texto}\n{corpo}", assunto, e.get("from_name") or "", hoje),
                                  "pdf": pdf["conteudo"], "nome": pdf["nome"]})
            if not lidos and achar_linha(corpo, hoje):
                lidos = [{"lido": ler_boleto(corpo, assunto, e.get("from_name") or "", hoje), "pdf": None, "nome": None}]
            # A fatura do cartão a Nami já acompanha em Cartões: não vira outro lembrete.
            if lidos := [b for b in lidos if not b["lido"]["fatura_de_cartao"]]:
                achados[e["imap_uid"]] = lidos
        except Exception as exc:  # noqa: BLE001 — um anexo ruim não derruba o digest
            logger.warning("Nami: pulei um e-mail ao procurar boletos (%s)", type(exc).__name__)
    return achados


def classificar_boleto(uid: str, lidos: list[dict]) -> dict:
    """Classificar o e-mail de um boleto sem IA, no formato da Lucy; o resumo não diz quem cobra se puder ser de saúde"""
    lido = lidos[0]["lido"]
    quem = f" de {lido['cobrador']}" if lido["saude"] == "nao" and lido["cobrador"] else ""
    vence = f", vence em {lido['vencimento']:%d/%m}" if lido["vencimento"] else ""
    return {"uid": uid, "category": "Health" if lido["saude"] == "sim" else "Finance", "priority": "medium", "action": "agir",
            "summary": f"Boleto{quem}{vence}. Está na Nami, esperando você."}


def processar_emails(emails: list[dict], boletos: dict[str, list[dict]]) -> None:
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
                if e["imap_uid"] in boletos:
                    for i, b in enumerate(boletos[e["imap_uid"]]):
                        chegou_boleto(cur, f"{ref}#{i}" if i else ref, b["lido"], b["pdf"], b["nome"], assunto, chegou)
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
        cur.execute("SELECT c.criou, c.outro, c.merchant, c.valor FROM nami_comprovantes c JOIN lucy_emails e ON e.gmail_uid = SPLIT_PART(c.ref, '#', 1) "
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
        partes.append(f"{contas[0]['merchant']} veio R$ {reais}" if len(contas) == 1 else f"{len(contas)} contas com o valor deste mês")
    if duvidas:
        partes.append(f"{duvidas[0]['merchant']} veio com um valor bem diferente, vale olhar")
    if boletos:
        partes.append(_plural(boletos, "boleto esperando você", "boletos esperando você"))
    return f"Nami: {', '.join(partes)}." if partes else None
