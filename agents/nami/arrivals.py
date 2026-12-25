"""Uma compra, uma pendência: junta os dois caminhos por onde o aviso do banco chega (spec 092, US 1).

A mesma notificação pode vir pelo webhook do MacroDroid (canal ``hook``) e pelo leitor do app (canal ``app``). Enquanto
os dois estiverem ligados, cada compra chega duas vezes. A regra daqui é de PAR: uma chegada de um canal casa com no
máximo uma chegada do outro. Assim, dois cafés iguais seguidos continuam sendo dois.

Usage:
    from agents.nami import arrivals

    if arrivals.ja_chegou(cur, canal="app", evento="abc", ...):  # dentro da transação de quem grava
        return {"id": None}
    arrivals.anotar(cur, inbox_id, "app", "abc")
"""

from __future__ import annotations

import re
from datetime import datetime, timedelta
from typing import Any

CANAIS = ("hook", "app")
# Diferença aceita entre a hora anotada por um caminho e pelo outro.
JANELA = timedelta(minutes=2)


def mesmo_texto(a: str | None, b: str | None) -> bool:
    """Dizer se dois textos são a mesma notificação: iguais sem ligar para espaços e maiúsculas, ou um dentro do outro

    Um caminho pode ler a versão curta e o outro a longa ("... Toque para ver mais") da mesma notificação.

    Example:
        >>> mesmo_texto("Compra de R$ 8,50 em Café", "compra de  R$ 8,50 em café. Limite R$ 900,00")
        True
        >>> mesmo_texto("Compra de R$ 8,50 em Café", "Compra de R$ 8,50 em Padaria"), mesmo_texto("", "")
        (False, False)
    """
    curto, longo = sorted((re.sub(r"\s+", " ", t or "").strip().lower() for t in (a, b)), key=len)
    return "r$" in curto and curto in longo


def ja_chegou(cur: Any, *, canal: str, evento: str | None, app: str, lido: dict, texto: str, fingerprint: str,
              ocorreu: datetime, tem_hora: bool) -> bool:
    """Dizer se este aviso já virou pendência, casando com o outro caminho quando for o caso

    Args:
        cur: Cursor de dicionários da transação de quem vai gravar.
        canal: ``"hook"`` ou ``"app"``.
        evento: Número próprio da notificação (só o app manda).
        app: Pacote do app do banco.
        lido: O que o leitor entendeu (`kind`, `valor`, ...).
        texto: Corpo da notificação.
        fingerprint: Impressão digital de app + título + texto.
        ocorreu: Hora da compra.
        tem_hora: Se a hora veio do celular.

    Returns:
        True quando não deve nascer outra pendência.
    """
    # Trava por app + valor: os textos dos dois caminhos podem diferir em um espaço, então só a do texto não bastaria.
    cur.execute("SELECT pg_advisory_xact_lock(hashtext(%s))", (f"nami:chegada:{app}:{lido['valor']}",))
    if evento:
        cur.execute("SELECT 1 FROM nami_bank_arrivals WHERE event_id = %s", (evento,))
        if cur.fetchone():
            return True             # o celular reenviou porque não recebeu a resposta
    # 1) Já veio pelo OUTRO caminho e ainda está sem par? Valor e hora não bastam, nem o nome da loja, que o leitor pode
    #    errar: a prova é o texto. Dúvida vira duas pendências, porque uma compra repetida a pessoa vê; uma perdida, não.
    cur.execute(
        """SELECT i.id, i.fingerprint, i.raw_text FROM nami_inbox i
            WHERE i.source = 'banco' AND i.app_package = %(app)s AND i.kind = %(kind)s
              AND i.valor IS NOT DISTINCT FROM %(valor)s::numeric
              AND i.occurred_at BETWEEN %(de)s AND %(ate)s
              AND NOT EXISTS (SELECT 1 FROM nami_bank_arrivals a WHERE a.inbox_id = i.id AND a.canal = %(canal)s)
              AND (%(canal)s = 'app' OR EXISTS (SELECT 1 FROM nami_bank_arrivals a WHERE a.inbox_id = i.id AND a.canal = 'app'))
            ORDER BY ABS(EXTRACT(EPOCH FROM i.occurred_at - %(em)s)), i.created_at""",
        {"app": app, "kind": lido["kind"], "valor": lido["valor"], "canal": canal,
         "de": ocorreu - JANELA, "ate": ocorreu + JANELA, "em": ocorreu})
    if par := next((r for r in cur.fetchall() if r["fingerprint"] == fingerprint or mesmo_texto(r["raw_text"], texto)), None):
        anotar(cur, par["id"], canal, evento)
        return True
    # 2) O próprio app já separa cada notificação com um número; só o webhook precisa adivinhar repetição.
    if canal == "app":
        return False
    # Se os dois avisos têm a hora do celular, só a mesma hora é repetição: duas compras iguais no mesmo minuto são duas.
    # Se falta a hora em um deles, vale a janela de 2 minutos.
    cur.execute("SELECT 1 FROM nami_inbox WHERE fingerprint = %(fp)s AND CASE WHEN has_quando AND %(tem)s "
                "THEN occurred_at = %(em)s ELSE occurred_at BETWEEN %(de)s AND %(ate)s END LIMIT 1",
                {"fp": fingerprint, "tem": tem_hora, "em": ocorreu, "de": ocorreu - JANELA, "ate": ocorreu + JANELA})
    return cur.fetchone() is not None


def anotar(cur: Any, inbox_id: str, canal: str, evento: str | None) -> None:
    """Guardar por qual caminho a pendência chegou"""
    cur.execute("INSERT INTO nami_bank_arrivals (inbox_id, canal, event_id) VALUES (%s, %s, %s) ON CONFLICT DO NOTHING",
                (inbox_id, canal, evento))
