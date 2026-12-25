"""Aviso de compra nova no celular, com os botões "Tá certo" e "Ignorar" (spec 092).

Quem chama é o hook do banco, DEPOIS de gravar a pendência e de responder ao celular: se algo der errado aqui, a
compra continua em "Pra conferir". O envio passa pela Central de Avisos, que cuida da tela de Canais e da gravação.

Regras deste módulo:
  * só oferece os botões quando não há pergunta para responder; senão, o aviso apenas abre o app;
  * da terceira compra seguida em diante não toca o celular a cada uma: sai um resumo só, sem cobrança, até haver uma pausa;
  * o texto original do banco nunca vai no aviso nem no log;
  * loja de saúde, ou que pode ser, sai sem nome nem categoria: o aviso passa por serviços de fora (`sigilo.py`).

Usage:
    from agents.nami.inbox_push import avisar_compra
    avisar_compra("<id da pendência>")
"""

from __future__ import annotations

import html
import logging
import uuid

from agents.db import run_dml, run_select
from agents.nami.sigilo import privado
from agents.nami.tools_inbox import get_inbox_item

logger = logging.getLogger(__name__)

KIND = "nami_compra_detectada"      # tipo na Central de Avisos (a tela de Canais liga e desliga por ele)
LINK = "makima://nami"              # tocar no aviso abre o Início, onde fica "Pra conferir"
JANELA_RAJADA_MIN = 10              # sem esta pausa entre uma compra e outra, elas são "seguidas"
AVISOS_POR_RAJADA = 2               # quantas delas ganham aviso próprio
TEXTO_RAJADA = "Chegaram mais compras. Estão em Pra conferir quando você quiser."
# Como começa o aviso sem nome: "Compra de R$ 189,90 pra conferir".
_NEUTROS = {"entrada": "Entrada", "estorno": "Estorno"}
_TITULOS = {"gasto": "Nami · Gasto novo", "entrada": "Nami · Entrada nova", "estorno": "Nami · Estorno"}


def _reais(valor: float) -> str:
    """Escrever um valor do jeito brasileiro

    Example:
        >>> _reais(1299.9)
        'R$ 1.299,90'
    """
    # O Python escreve "1,299.90"; a troca em três passos inverte vírgula e ponto.
    return "R$ " + f"{valor:,.2f}".replace(",", "_").replace(".", ",").replace("_", ".")


def _pergunta(item: dict) -> str | None:
    """Dizer o que falta responder na tela antes de lançar; None quando um toque em "Tá certo" basta"""
    if item["kind"] == "nao_entendi" or item["valor"] is None:
        return "Não entendi bem. Toque para completar."
    if item["maybe_duplicate_of"]:
        return "Parece repetido. Toque para conferir."
    if item["maybe_recurrence"]:
        conta, grupo = item["maybe_recurrence"]["name"], item["maybe_recurrence"].get("categoria")
        # Vale a categoria da conta cadastrada: a da compra é só um palpite.
        escondida = privado(conta, grupo or item["categoria"]) or privado(item["merchant"], item["categoria"])
        return f"Pode ser {'uma conta sua' if escondida else conta}. Toque para conferir."
    if item.get("maybe_installment_refund"):
        return "Pode ser estorno de parcelado. Toque para conferir."
    if not item["account_id"] and not item["card_id"]:
        return "Falta o cartão ou a conta. Toque para escolher."
    return None


def montar_texto(item: dict) -> tuple[str, str]:
    """Montar o título e o texto do aviso de uma pendência

    Args:
        item: Pendência no formato `InboxItem`.

    Returns:
        ``(título, texto)`` em texto puro, como ``("Nami · Gasto novo", "R$ 32,50 · Padaria · Comer Fora")``.
    """
    vezes = f" em {item['installments']}x" if item["installments"] > 1 else ""
    if privado(item["merchant"], item["categoria"]):
        o_que = _NEUTROS.get(item["kind"], "Compra") + (f" de {_reais(item['valor'])}{vezes}" if item["valor"] is not None else "") + " pra conferir"
        return _TITULOS.get(item["kind"], "Nami"), " · ".join(filter(None, (o_que, _pergunta(item))))
    partes = []
    if item["valor"] is not None:
        partes.append(_reais(item["valor"]) + vezes)
    if item["merchant"]:
        partes.append(item["merchant"])
    pergunta = _pergunta(item)
    if pergunta:
        partes.append(pergunta)
    elif item["categoria"] != "Inbox":      # "Inbox" quer dizer "sem categoria": não ajuda em nada no aviso
        partes.append(item["categoria"])
    return _TITULOS.get(item["kind"], "Nami"), " · ".join(partes)


def _botoes(id: str) -> dict[str, str]:
    """Dados que fazem o app desenhar os botões

    O envelope é `task_actions`, o mesmo dos lembretes, porque o app já instalado só desenha esse: um nome novo não
    apareceria para quem ainda não atualizou. Ele ignora os botões que não conhece e mostra o aviso sem eles.
    """
    # Import tardio, como nos lembretes: só quem envia botão precisa do segredo de assinatura.
    from webapp.backend.push_actions import sign_action_token

    return {
        "kind": "task_actions",
        # Número da notificação no Android. Começa em 1 bilhão para nunca ser igual ao de uma tarefa e cabe no inteiro do Java.
        "task_id": str(1_000_000_000 + uuid.UUID(id).int % 1_000_000_000),
        "inbox_id": id,
        "token": sign_action_token(id, "nami_inbox"),
        "actions": "nami_accept,nami_ignore",
    }


def _lugar_na_sequencia(id: str) -> tuple[int, str]:
    """Achar o lugar da pendência na sequência de compras seguidas

    Uma sequência só termina com uma pausa de `JANELA_RAJADA_MIN` minutos sem compra nenhuma. Tudo sai do banco, sem
    guardar nada na memória: reiniciar o servidor no meio não muda a conta.

    Returns:
        ``(lugar, id da primeira)``: 1 para a primeira compra da sequência, 2 para a segunda e assim por diante.
    """
    linha = run_select(
        """WITH ate_aqui AS (
               SELECT o.id, o.created_at, LAG(o.created_at) OVER (ORDER BY o.created_at, o.id) AS anterior
                 FROM nami_inbox o JOIN nami_inbox i ON i.id = %(id)s AND (o.created_at, o.id) <= (i.created_at, i.id)
           ), primeira AS (
               -- a mais recente que veio depois de uma pausa (ou a primeira de todas)
               SELECT id, created_at FROM ate_aqui
                WHERE anterior IS NULL OR created_at - anterior >= make_interval(mins => %(min)s)
                ORDER BY created_at DESC, id DESC LIMIT 1
           )
           SELECT p.id AS primeira, COUNT(*) AS lugar FROM primeira p
             JOIN ate_aqui a ON (a.created_at, a.id) >= (p.created_at, p.id) GROUP BY p.id""",
        {"id": id, "min": JANELA_RAJADA_MIN})[0]
    return linha["lugar"], linha["primeira"]


def _reservar_resumo(primeira: str) -> bool:
    """Marcar que o resumo da sequência vai sair; só um pedido consegue, mesmo com vários ao mesmo tempo"""
    return run_dml("UPDATE nami_inbox SET burst_notified = TRUE WHERE id = %(id)s AND NOT burst_notified", {"id": primeira}) == 1


def avisar_compra(id: str) -> None:
    """Avisar o dono de uma pendência nova, sem nunca levantar erro

    Args:
        id: Pendência que acabou de ser gravada.
    """
    try:
        _avisar(id)
    except Exception as exc:  # noqa: BLE001 — a compra já está salva; no log vai só o tipo, que não cita a compra
        logger.warning("Nami: não consegui avisar de uma compra nova (%s)", type(exc).__name__)


def _avisar(id: str) -> None:
    """Escolher entre aviso próprio, aviso da rajada e só gravar na central"""
    from notifications.prefs import channels_for
    from scheduler.notify_channels import send_notification

    lido = get_inbox_item(id)
    if lido["status"] != "ok" or lido["item"]["status"] != "pending":
        return      # sem banco, ou o dono já resolveu pelo app
    item = lido["item"]
    titulo, texto = montar_texto(item)
    lugar, primeira = _lugar_na_sequencia(id)
    seguida = lugar > AVISOS_POR_RAJADA
    botoes = None if seguida or _pergunta(item) else _botoes(id)
    send_notification(
        html.escape(texto, quote=False),        # nome de loja é texto de fora: nunca vira formatação
        channels=[] if seguida else None,       # lista vazia = só grava na central; None = segue a tela de Canais
        title=titulo, link=LINK, agent="nami", kind=KIND, summary=texto,
        push_data=botoes, push_data_only=botoes is not None,
        dedup_key=f"nami_inbox:{id}", skip_if_sent=True)
    if seguida and _reservar_resumo(primeira):
        # Sem `kind`, este não é gravado na central: lá cada compra já tem a sua linha.
        send_notification(TEXTO_RAJADA, channels=channels_for(KIND), title="Nami", link=LINK, agent="nami")
