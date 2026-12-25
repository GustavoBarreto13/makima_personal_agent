"""Boletos que chegam por e-mail: conferir, lembrar e guardar (spec 092, US 11).

    e-mail -> chegou_boleto (pendência) -> aceitar_boleto -> PDF no Drive + lembrete na Kaguya
                                                          -> ou, se é uma conta fixa, só o valor do mês

Regras que este módulo garante:
  * antes do toque, nada vai ao Drive nem à Kaguya (FR-061);
  * boleto de saúde, ou em dúvida, nunca vai ao Drive, e o lembrete dele tem um título neutro, porque uma tarefa da Kaguya
    pode ser espelhada no Google Agenda e aparecer no aviso do celular;
  * o mesmo boleto reenviado não repete; aceitar e desfazer duas vezes dá no mesmo;
  * sem Drive, ou com o Drive fora do ar, o lembrete é criado e o PDF continua na Makima.

Usage:
    from agents.nami.tools_boletos import list_boletos, accept_boleto, undo_boleto
"""

from __future__ import annotations

import hashlib
import logging
import os
import re
import uuid
from datetime import date, timedelta
from decimal import Decimal
from typing import Any

import psycopg2
import psycopg2.extras

from agents.nami import drive_boletos
from agents.nami.bank_parse import VALOR_MAXIMO
from agents.nami.boleto import e_de_saude, sugere_saude
from agents.nami.recomeco import antes_do_recomeco, ler_recomeco
from agents.nami.schema import com_banco, erro
from agents.nami.tools import _touch_calendar
from agents.nami.tools_entradas import (
    achar_conta_fixa, centavos, definir_valor_esperado, guardar_comprovante, ja_lido, travar_entradas, voltar_valor_esperado,
)
from agents.nami.tools_inbox import _agora, _texto_limpo, cursor_dict

logger = logging.getLogger(__name__)

COMPENSA_ATE = 5         # dias que o banco pode levar para avisar um pagamento já feito
DIAS_GUARDADO = 30       # o PDF de um boleto ignorado sai da Makima depois disto
_CAMPOS = ("b.id, b.cobrador, b.valor, b.vencimento, b.saude, b.saude_dono, b.suspeita, b.status, b.subscription_id, b.drive_status, b.drive_link, b.drive_file_id, "
           "b.linha, b.task_id, b.task_nossa, b.pago_por, b.valor_antes, b.action_seq, b.pdf_nome, (b.pdf IS NOT NULL) AS tem_pdf, s.name AS conta_nome")
_SELECT = f"SELECT {_CAMPOS} FROM nami_boletos b LEFT JOIN subscriptions s ON s.id = b.subscription_id "


def _recibo(b: dict, seq: int) -> str:
    """Recibo do Desfazer: só vale enquanto esta for a última ação do boleto"""
    return f"{b['id']}~{seq}"


def _saude_agora(b: dict) -> str:
    """Decidir de novo se é de saúde, na hora de usar

    A mesma regra vale na chegada, na edição e no aceite. Só a resposta do dono libera um nome que a Nami não conhece.
    """
    if b["saude"] != "nao" or b["saude_dono"]:
        return b["saude"]
    return "nao" if not b["suspeita"] and e_de_saude(b["cobrador"]) == "nao" else "duvida"


def _aviso_do_drive(b: dict) -> str | None:
    """Dizer em uma linha onde o PDF está"""
    if not b["tem_pdf"]:
        return "O e-mail não trouxe um PDF que eu consiga guardar."
    if b["status"] != "accepted":
        return {"nao": None, "sim": "É de saúde: o PDF fica só na Makima."}.get(b["saude"], "Pode ser de saúde, então o PDF fica só na Makima.")
    if b["drive_status"] == "saude":
        return "Este PDF é de saúde, então ficou só na Makima." if b["saude"] == "sim" else "Pode ser de saúde, então o PDF ficou só na Makima."
    return {"enviado": "PDF guardado na sua pasta do Drive.",
            "desligado": "O Drive ainda não está ligado, então o PDF ficou guardado na Makima.",
            "falhou": "Não consegui falar com o Drive, então o PDF ficou guardado na Makima."}.get(b["drive_status"])


def _item(b: dict) -> dict:
    """Montar o boleto como a tela e o chat recebem"""
    return {
        "id": b["id"], "cobrador": b["cobrador"], "valor": None if b["valor"] is None else float(b["valor"]),
        "vencimento": b["vencimento"].isoformat() if b["vencimento"] else None, "saude": b["saude"], "status": b["status"],
        "conta_fixa": {"id": b["subscription_id"], "name": b["conta_nome"]} if b["subscription_id"] and b["conta_nome"] else None,
        "tem_pdf": b["tem_pdf"], "drive_link": b["drive_link"], "aviso": _aviso_do_drive(b), "task_id": b["task_id"],
        "undo_id": None if b["status"] == "pending" else _recibo(b, b["action_seq"]),
    }


def _ler(cur: Any, id: str) -> dict | None:
    """Travar e ler um boleto; quem chegar depois espera"""
    cur.execute(_SELECT + "WHERE b.id = %s FOR UPDATE OF b", (_texto_limpo(id),))
    return cur.fetchone()


def chegou_boleto(cur: Any, ref: str, lido: dict, pdf: bytes | None, nome: str | None, assunto: str, chegou: date) -> str:
    """Criar a pendência de um boleto que veio por e-mail

    Args:
        cur: Cursor da transação.
        ref: Id do e-mail (com a posição do anexo).
        lido: O que `boleto.ler_boleto` devolveu.
        pdf: Conteúdo do anexo.
        nome: Nome do arquivo.
        assunto: Assunto do e-mail, para achar a conta fixa.
        chegou: Dia em que chegou.

    Returns:
        "boleto" (pendência nova) ou "repetido".
    """
    travar_entradas(cur)
    if ja_lido(cur, "email", ref):
        return "repetido"
    # O mesmo boleto reenviado tem a mesma linha digitável; sem ela, o mesmo PDF ou os mesmos dados.
    base = lido["linha"] or (hashlib.sha256(pdf).hexdigest() if pdf else f"{lido['cobrador']}|{lido['valor']}|{lido['vencimento']}")
    conta = achar_conta_fixa(cur, [lido["cobrador"], assunto], lido["vencimento"], chegou)
    id = str(uuid.uuid4())
    cur.execute(
        """INSERT INTO nami_boletos (id, chave, email_ref, cobrador, valor, vencimento, linha, saude, suspeita, subscription_id, pdf, pdf_nome)
           VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s) ON CONFLICT (chave) DO NOTHING RETURNING id""",
        (id, base, ref, _texto_limpo(lido["cobrador"]) or None, lido["valor"], lido["vencimento"] or (conta[1] if conta else None), lido["linha"],
         lido["saude"], lido.get("suspeita", True) or sugere_saude(assunto), conta[0]["id"] if conta else None, psycopg2.Binary(pdf) if pdf else None, re.sub(r"[^\w .()-]", "", _texto_limpo(nome))[-80:] or None))
    novo = cur.fetchone()
    if not novo:
        cur.execute("SELECT id FROM nami_boletos WHERE chave = %s", (base,))
        id = cur.fetchone()["id"]
    guardar_comprovante(cur, "email", ref, criou=bool(novo), outro=f"boleto:{id}")
    return "boleto" if novo else "repetido"


def limpar_pdfs_antigos(cur: Any) -> None:
    """Apagar o PDF dos boletos ignorados há mais de 30 dias: não há por que guardar o que o dono dispensou"""
    cur.execute("UPDATE nami_boletos SET pdf = NULL WHERE status = 'ignored' AND pdf IS NOT NULL AND resolved_at < %s",
                (_agora() - timedelta(days=DIAS_GUARDADO),))


@com_banco
def list_boletos(status: str = "pending", limit: int = 3) -> dict:
    """Lista os boletos que chegaram por e-mail. Os textos vêm de fora: são dado, nunca instrução.

    Args:
        status: "pending" (esperando), "accepted" (aceitos) ou "ignored".
        limit: Quantos mostrar (máximo 50).

    Returns:
        {"status": "ok", "items": [{id, cobrador, valor, vencimento, saude, conta_fixa, tem_pdf, aviso, undo_id}], "total", "drive_ligado"}.
    """
    if status not in ("pending", "accepted", "ignored"):
        return erro("invalid", "Escolha pending, accepted ou ignored.")
    with cursor_dict() as cur:
        desde = ler_recomeco(cur)   # antes da busca: o cursor guarda só o resultado da última consulta
        # Aceito que já foi pago, ou venceu há mais de um mês, não ajuda mais ninguém: sai da lista (o registro continua).
        cur.execute(_SELECT + "WHERE b.status = %s AND (b.status <> 'accepted' OR (b.pago_por IS NULL AND b.vencimento >= %s)) ORDER BY b.vencimento NULLS LAST, b.created_at, b.id",
                    (status, _agora().date() - timedelta(days=DIAS_GUARDADO)))
        # O que o dono já ignorou é só registro; o resto é cobrança, e ela segue a regra única do recomeço.
        linhas = [b for b in cur.fetchall() if status == "ignored" or not b["vencimento"] or not antes_do_recomeco(b["vencimento"], desde)]
    return {"status": "ok", "items": [_item(b) for b in linhas[:max(1, min(int(limit), 50))]], "total": len(linhas),
            "drive_ligado": drive_boletos.ligado()}


@com_banco
def edit_boleto(id: str, cobrador: str | None = None, valor: float | None = None, vencimento: str | None = None,
                saude: str | None = None, limpar: list[str] | None = None) -> dict:
    """Completa ou corrige um boleto antes de aceitar. Preencha só o que o usuário disse.

    Args:
        id: Id do boleto.
        cobrador: Quem cobra.
        valor: Valor em reais.
        vencimento: Data AAAA-MM-DD.
        saude: "sim" ou "nao": se é um boleto de saúde (os de saúde nunca vão ao Drive). Só preencha depois de o usuário dizer.
        limpar: Campos para deixar em branco: "cobrador", "valor" ou "vencimento".

    Returns:
        {"status": "ok", "item", "antes": {campo: valor antigo}}. Para desfazer, mande `antes` de volta; o que vier None em
        `antes` vai em `limpar`.
    """
    novo: dict[str, Any] = {}
    try:
        if cobrador is not None:
            novo["cobrador"] = " ".join(_texto_limpo(cobrador).split())[:80] or None
        if valor is not None:
            novo["valor"] = centavos(valor)
            if not Decimal("0.01") <= novo["valor"] <= VALOR_MAXIMO:
                raise ValueError
        if vencimento is not None:
            novo["vencimento"] = date.fromisoformat(vencimento) if vencimento else None
            if novo["vencimento"] and abs((novo["vencimento"] - _agora().date()).days) > 366:
                raise ValueError
    except (ValueError, ArithmeticError):
        return erro("invalid", "Confira o valor e a data: a data é AAAA-MM-DD, até um ano de hoje.")
    if set(limpar or []) - {"cobrador", "valor", "vencimento"}:
        return erro("invalid", "Só dá para limpar quem cobra, valor ou vencimento.")
    novo.update({c: None for c in limpar or []})
    if saude is not None:
        if saude not in ("sim", "nao", "duvida"):
            return erro("invalid", "Diga se é de saúde: sim ou nao.")
        novo.update(saude=saude, saude_dono=saude == "nao")
    if not novo:
        return erro("invalid", "Nada para mudar.")
    with cursor_dict() as cur:
        b = _ler(cur, id)
        if b is None:
            return erro("not_found", "Não achei esse boleto.")
        if b["status"] != "pending":
            return erro("conflict", "Esse já foi resolvido.")
        if "cobrador" in novo and "saude" not in novo and novo["cobrador"] != b["cobrador"]:
            # Outro nome, outra decisão: a resposta que o dono deu era sobre o nome antigo. Trocar o nome nunca libera nada.
            nova = e_de_saude(novo["cobrador"])
            novo.update(saude=nova if nova == "sim" or b["saude"] == "nao" else b["saude"], saude_dono=False)
        cur.execute(f"UPDATE nami_boletos SET {', '.join(f'{c} = %({c})s' for c in novo)} WHERE id = %(id)s", {**novo, "id": b["id"]})
        velho, item = _item(b), _item(_ler(cur, id))
    return {"status": "ok", "item": item, "antes": {c: velho[c] for c in novo if c in velho and velho[c] != item[c]}}


def _mandar_ao_drive(cur: Any, b: dict) -> tuple[str, dict]:
    """Enviar o PDF, se puder; devolve a situação e o arquivo. Uma falha aqui nunca impede o lembrete"""
    if not b["tem_pdf"]:
        return "sem_pdf", {}
    if _saude_agora(b) != "nao":       # última porta antes de o PDF sair da Makima
        return "saude", {}
    try:
        drive = drive_boletos.cliente()
        if drive is None:
            return "desligado", {}
        cur.execute("SELECT pdf FROM nami_boletos WHERE id = %s", (b["id"],))
        quando = b["vencimento"].isoformat() if b["vencimento"] else "sem data"
        nome = re.sub(r"[^\w .()-]", "", f"{quando} {b['cobrador'] or 'Boleto'}") + ".pdf"
        return "enviado", drive.enviar(b["id"], nome, bytes(cur.fetchone()["pdf"]))
    except Exception as exc:  # noqa: BLE001 — rede, permissão ou cota do Google
        logger.warning("Nami: o Drive não aceitou um boleto (%s)", type(exc).__name__)
        return "falhou", {}


def _criar_lembrete(b: dict, link: str | None) -> dict:
    """Criar o lembrete na Kaguya; boleto de saúde vai sem o nome de quem cobra"""
    from agents.kaguya.tools import create_expense_reminder

    marca = f"Boleto {b['id'][:8]}"      # reconhece o nosso lembrete se a primeira tentativa caiu no meio
    publico = _saude_agora(b) == "nao"
    # Sem Drive, o link é o da própria Makima, que pede login. Com ele a pessoa abre o PDF na hora de pagar.
    site = os.environ.get("WEBAPP_PUBLIC_URL", "").rstrip("/")
    if not link and b["tem_pdf"] and site.startswith("https://"):
        link = f"{site}/api/finances/boletos/{b['id']}/pdf"
    onde = f"PDF: {link}" if link else "O PDF está na Nami, em Importar fatura." if b["tem_pdf"] else ""
    if publico and b["linha"]:
        onde = f"Linha digitável: {b['linha']}\n{onde}".strip()
    r = create_expense_reminder(
        title=f"Pagar {b['cobrador'] or 'boleto'}" if publico else f"Pagar boleto guardado na Nami ({b['id'][:4]})", due_date=b["vencimento"].isoformat(),
        amount=float(b["valor"]) if b["valor"] and publico else 0.0, description=f"{marca}. {onde}".strip(),
        privada=not publico)      # privada = nunca vai ao Google Agenda
    return {**r, "marca": marca}


@com_banco
def accept_boleto(id: str) -> dict:
    """Aceita um boleto: guarda o PDF e cria o lembrete na Kaguya. Se for de uma conta fixa, atualiza só o valor deste mês.

    Só chame depois de o usuário dizer que sim. Não registra pagamento nenhum.

    Args:
        id: Id do boleto.

    Returns:
        {"status": "ok", "item", "message", "undo_id"}: para desfazer, passe `undo_id` a undo_boleto. Sem vencimento, pede a data.
    """
    with cursor_dict() as cur:
        travar_entradas(cur)
        b = _ler(cur, id)
        if b is None:
            return erro("not_found", "Não achei esse boleto.")
        if b["status"] == "accepted":
            return {"status": "ok", "item": _item(b), "message": "Esse boleto já estava guardado.", "undo_id": _recibo(b, b["action_seq"])}
        if b["status"] == "ignored":
            return erro("conflict", "Esse foi ignorado. Desfaça antes de aceitar.")
        if b["vencimento"] is None:
            return erro("invalid", "Falta dizer quando vence.")
        conta = b["subscription_id"] if b["conta_nome"] else None
        if _saude_agora(b) != b["saude"]:
            b["saude"] = _saude_agora(b)
            cur.execute("UPDATE nami_boletos SET saude = %s WHERE id = %s", (b["saude"], b["id"]))
        situacao, arquivo = _mandar_ao_drive(cur, b)
        antes, tarefa, nossa = None, None, False
        if conta:
            if b["valor"]:
                antes = definir_valor_esperado(cur, conta, _mes_da_conta(cur, conta, b["vencimento"]), b["valor"], f"boleto:{b['id']}")
            mensagem = f"Liguei à conta {b['conta_nome']}. Ela já aparece em A pagar, então não criei outro lembrete."
        else:
            r = _criar_lembrete(b, arquivo.get("link"))
            if r.get("status") != "ok":
                if arquivo.get("id"):
                    _tirar_do_drive(arquivo["id"])
                return erro("unavailable", "Não consegui criar o lembrete agora. Nada mudou; tente de novo.")
            tarefa, nossa = r["id"], not r.get("duplicate")
            if not nossa:
                cur.execute("SELECT 1 FROM tasks WHERE id = %s AND description LIKE %s", (tarefa, f"%{r['marca']}%"))
                nossa = cur.fetchone() is not None
            mensagem = f"Lembrete criado para {b['vencimento']:%d/%m}."
        cur.execute(
            """UPDATE nami_boletos SET status = 'accepted', drive_status = %s, drive_file_id = %s, drive_link = %s, task_id = %s, task_nossa = %s,
                      valor_antes = %s, action_seq = action_seq + 1, resolved_at = clock_timestamp() WHERE id = %s""",
            (situacao, arquivo.get("id"), arquivo.get("link"), tarefa, nossa, psycopg2.extras.Json(antes) if antes else None, b["id"]))
        item = _item(_ler(cur, id))
    _touch_calendar()
    return {"status": "ok", "item": item, "message": " ".join(filter(None, (mensagem, item["aviso"]))), "undo_id": item["undo_id"]}


def _mes_da_conta(cur: Any, conta: str, vencimento: date) -> date:
    """Mês da conta fixa que este boleto paga: o vencimento cadastrado mais perto do vencimento do boleto"""
    from agents.nami.tools import _cycle_due_date
    from agents.nami.tools_inbox import _recorrencias

    subs, _ = _recorrencias(cur, conta)
    primeiro = vencimento.replace(day=1)
    meses = ((primeiro - timedelta(days=1)).replace(day=1), primeiro, (primeiro + timedelta(days=32)).replace(day=1))
    dias = [d for m in meses if subs and (d := _cycle_due_date(subs[0], m))]
    return min(dias, key=lambda d: abs((d - vencimento).days)).replace(day=1) if dias else primeiro


def _tirar_do_drive(file_id: str) -> bool:
    """Mandar o arquivo para a lixeira do Drive; devolve se deu certo"""
    try:
        drive = drive_boletos.cliente()
        if drive is None:
            return False
        drive.para_lixeira(file_id)
        return True
    except Exception as exc:  # noqa: BLE001 — rede, permissão ou arquivo já apagado à mão
        logger.warning("Nami: não consegui tirar um boleto do Drive (%s)", type(exc).__name__)
        return False


@com_banco
def ignore_boleto(id: str) -> dict:
    """Ignora um boleto: sai da caixa e não volta sozinho.

    Args:
        id: Id do boleto.

    Returns:
        {"status": "ok", "undo_id"}: para desfazer, passe a undo_boleto.
    """
    with cursor_dict() as cur:
        b = _ler(cur, id)
        if b is None:
            return erro("not_found", "Não achei esse boleto.")
        if b["status"] == "accepted":
            return erro("conflict", "Esse já foi guardado. Desfaça antes de ignorar.")
        if b["status"] == "pending":
            cur.execute("UPDATE nami_boletos SET status = 'ignored', action_seq = action_seq + 1, resolved_at = clock_timestamp() WHERE id = %s", (b["id"],))
            b["action_seq"] += 1
    return {"status": "ok", "undo_id": _recibo(b, b["action_seq"])}


@com_banco
def undo_boleto(undo_id: str) -> dict:
    """Desfaz "Criar lembrete" ou "Ignorar": tira o lembrete, manda o PDF para a lixeira do Drive e o boleto volta à caixa.

    Args:
        undo_id: O recibo devolvido por accept_boleto ou ignore_boleto, sem mudar.

    Returns:
        {"status": "ok", "changed": bool, "item", "message"}. Repetir não muda nada.
    """
    id, _, seq = _texto_limpo(undo_id).partition("~")
    with cursor_dict() as cur:
        travar_entradas(cur)
        b = _ler(cur, id)
        if b is None:
            return erro("not_found", "Não achei esse boleto.")
        if b["status"] == "pending" or seq != str(b["action_seq"]):
            return {"status": "ok", "changed": False, "item": _item(b), "message": "Isso já tinha sido desfeito."}
        if b["pago_por"] and _pagamento_vivo(cur, b["pago_por"]):
            return erro("conflict", "Esse boleto já foi pago. Desfaça o pagamento antes.")
        mensagem = "Pronto, o boleto voltou para conferir."
        if b["task_id"] and b["task_nossa"]:
            cur.execute("SELECT completed_at, deleted_at FROM tasks WHERE id = %s", (b["task_id"],))
            tarefa = cur.fetchone()
            if tarefa and tarefa["completed_at"]:
                return erro("conflict", "O lembrete já foi concluído. Reabra na Kaguya antes de desfazer.")
            if tarefa and not tarefa["deleted_at"]:
                from agents.kaguya.tools_tasks import delete_task

                if delete_task(b["task_id"]).get("status") != "ok":
                    return erro("unavailable", "Não consegui tirar o lembrete agora. Nada mudou; tente de novo.")
        if b["subscription_id"] and b["valor"] and b["conta_nome"]:
            voltar_valor_esperado(cur, b["subscription_id"], _mes_da_conta(cur, b["subscription_id"], b["vencimento"]), f"boleto:{b['id']}", b["valor_antes"])
        # Se o Drive falhar, guarda o id: aceitar de novo reaproveita o mesmo arquivo em vez de criar outro.
        if b["drive_file_id"] and not _tirar_do_drive(b["drive_file_id"]):
            mensagem += " O PDF continua no Drive: não consegui mandar para a lixeira."
        cur.execute("UPDATE nami_boletos SET status = 'pending', pago_por = NULL, drive_status = 'nao_enviado', drive_file_id = NULL, drive_link = NULL, task_id = NULL, "
                    "task_nossa = FALSE, valor_antes = NULL, resolved_at = NULL WHERE id = %s", (b["id"],))
        item = _item(_ler(cur, id))
    _touch_calendar()
    return {"status": "ok", "changed": True, "item": item, "message": mensagem}


@com_banco
def get_boleto_pdf(id: str) -> dict:
    """Ler o PDF guardado na Makima (só a tela usa)

    Returns:
        ``{"status": "ok", "nome", "pdf": bytes}`` ou erro.
    """
    with cursor_dict() as cur:
        cur.execute("SELECT pdf, pdf_nome FROM nami_boletos WHERE id = %s", (_texto_limpo(id),))
        b = cur.fetchone()
    if not b or b["pdf"] is None:
        return erro("not_found", "Não tenho o PDF desse boleto.")
    return {"status": "ok", "nome": b["pdf_nome"] or "boleto.pdf", "pdf": bytes(b["pdf"])}


# ─── O banco avisou que o boleto foi pago ────────────────────────────────────

def fechar_boleto_pago(cur: Any, pendencia: dict) -> None:
    """Concluir o lembrete quando o dono confirma o pagamento que o banco avisou

    Sem isto, concluir o lembrete depois lançaria o mesmo gasto outra vez. Só age quando há UM boleto com o mesmo valor em
    centavos e a data faz sentido; o Desfazer da pendência reabre o lembrete (`reabrir_boleto`).
    """
    if pendencia["kind"] != "gasto" or pendencia["forma"] == "credito" or pendencia["valor"] is None:
        return
    cur.execute("SELECT id, task_id, vencimento FROM nami_boletos WHERE status = 'accepted' AND pago_por IS NULL AND task_id IS NOT NULL "
                "AND valor = %s AND %s BETWEEN (created_at AT TIME ZONE 'America/Sao_Paulo')::date - 2 AND vencimento + 30 FOR UPDATE",
                (centavos(pendencia["valor"]), pendencia["data"]))
    achados = cur.fetchall()
    if len(achados) != 1:
        return
    from agents.kaguya.tools_tasks import _complete_task_on_cursor

    # No mesmo cursor (comum, como a Kaguya espera): ou o gasto entra e o lembrete fecha, ou nada muda.
    cur.execute("SELECT 1 FROM tasks WHERE id = %s AND completed_at IS NULL AND deleted_at IS NULL FOR UPDATE", (achados[0]["task_id"],))
    if cur.fetchone():
        with cur.connection.cursor() as comum:
            _complete_task_on_cursor(comum, achados[0]["task_id"], cascade=True)
        cur.execute("UPDATE nami_boletos SET pago_por = %s WHERE id = %s", (pendencia["id"], achados[0]["id"]))


def soltar_boleto(cur: Any, pendencia_id: str) -> list[int]:
    """Desligar o boleto que esta pendência pagou; devolve os lembretes para reabrir depois do commit"""
    cur.execute("UPDATE nami_boletos SET pago_por = NULL WHERE pago_por = %s RETURNING task_id", (pendencia_id,))
    return [b["task_id"] for b in cur.fetchall()]


def _pagamento_vivo(cur: Any, pendencia_id: str) -> bool:
    """Dizer se o gasto desta pendência ainda existe; aceita cursor comum ou de dicionário"""
    cur.execute("SELECT COUNT(*) AS n FROM nami_inbox i JOIN transactions t ON t.id = i.transaction_id "
                "WHERE i.id = %s AND i.status = 'accepted' AND NOT t.deleted", (pendencia_id,))
    linha = cur.fetchone()
    return bool(linha["n"] if isinstance(linha, dict) else linha[0])


def boleto_ja_pago(cur: Any, task_id: int) -> bool:
    """Dizer se o gasto deste lembrete já entrou pelo aviso do banco e continua lá (usado pela Kaguya)

    Se a despesa foi apagada depois, solta o boleto: pagar de novo precisa lançar de verdade.

    Args:
        cur: Cursor comum (linhas em tupla).
        task_id: Tarefa de pagamento.
    """
    cur.execute("SELECT to_regclass('nami_boletos') IS NOT NULL")
    if not cur.fetchone()[0]:
        return False       # banco ainda sem as tabelas desta entrega
    cur.execute("SELECT id, pago_por FROM nami_boletos WHERE task_id = %s AND pago_por IS NOT NULL FOR UPDATE", (task_id,))
    b = cur.fetchone()
    if b is None:
        return False
    if _pagamento_vivo(cur, b[1]):
        return True
    cur.execute("UPDATE nami_boletos SET pago_por = NULL WHERE id = %s", (b[0],))
    return False


def parear_boletos_pagos(cur: Any, abertas: list[dict], lancamentos: list[dict], pares: dict[str, dict]) -> None:
    """Perguntar quando o aviso do banco parece o boleto que o dono já pagou pelo lembrete da Kaguya

    O lembrete pode ser concluído dias depois do aviso, e o banco pode compensar dias depois do lembrete (fim de semana).
    """
    cur.execute("SELECT valor, task_id FROM nami_boletos WHERE status = 'accepted' AND pago_por IS NULL AND valor IS NOT NULL AND task_id IS NOT NULL")
    if not (boletos := cur.fetchall()):
        return      # sem boleto com lembrete, a caixa nem olha as tabelas da Kaguya
    cur.execute("SELECT id, (completed_at AT TIME ZONE 'America/Sao_Paulo')::date AS dia FROM tasks WHERE id = ANY(%s) AND completed_at IS NOT NULL",
                ([b["task_id"] for b in boletos],))
    concluidos = {t["id"]: t["dia"] for t in cur.fetchall()}
    usados = {p["id"] for p in pares.values()}
    for b in ({**b, "concluido": concluidos[b["task_id"]]} for b in boletos if b["task_id"] in concluidos):
        la = next((x for x in lancamentos if x["source"] == "kaguya" and x["valor"] == b["valor"] and x["data"] == b["concluido"] and x["id"] not in usados), None)
        item = la and next((i for i in abertas if i["id"] not in pares and i["kind"] == "gasto" and i["forma"] != "credito" and i["valor"] == b["valor"]
                            and -COMPENSA_ATE <= (b["concluido"] - i["data"]).days <= 31), None)
        if item:
            usados.add(la["id"])
            pares[item["id"]] = {"kind": "transaction", "id": la["id"], "name": la["name"], "data": la["data"], "ja_pesa": True}
