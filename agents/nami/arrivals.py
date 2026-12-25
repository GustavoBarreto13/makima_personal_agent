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

from datetime import datetime, timedelta
from typing import Any

CANAIS = ("hook", "app")
# Diferença aceita entre a hora anotada por um caminho e pelo outro.
JANELA = timedelta(minutes=2)


def ja_chegou(cur: Any, *, canal: str, evento: str | None, fingerprint: str,
              ocorreu: datetime, tem_hora: bool) -> bool:
    """Dizer se este aviso já virou pendência, casando com o outro caminho quando for o caso

    Args:
        cur: Cursor de dicionários da transação de quem vai gravar.
        canal: ``"hook"`` ou ``"app"``.
        evento: Número próprio da notificação (só o app manda).
        fingerprint: Impressão digital de app + título + texto, sem ligar para espaços e maiúsculas.
        ocorreu: Hora da compra.
        tem_hora: Se a hora veio do celular.

    Returns:
        True quando não deve nascer outra pendência.
    """
    if evento:
        cur.execute("SELECT 1 FROM nami_bank_arrivals WHERE event_id = %s", (evento,))
        if cur.fetchone():
            return True             # o celular reenviou porque não recebeu a resposta
    # 1) Já veio pelo OUTRO caminho e ainda está sem par? Só é a mesma com título E texto iguais. Valor, hora e loja não
    #    provam nada, e um texto dentro do outro também não ("em Bar" cabe em "em Barbearia"). Dúvida vira duas pendências:
    #    uma compra repetida a pessoa vê; uma perdida, não. Quem chama já travou por esta impressão digital.
    cur.execute(
        """SELECT i.id FROM nami_inbox i
            WHERE i.source = 'banco' AND i.fingerprint = %(fp)s AND i.occurred_at BETWEEN %(de)s AND %(ate)s
              AND NOT EXISTS (SELECT 1 FROM nami_bank_arrivals a WHERE a.inbox_id = i.id AND a.canal = %(canal)s)
              AND (%(canal)s = 'app' OR EXISTS (SELECT 1 FROM nami_bank_arrivals a WHERE a.inbox_id = i.id AND a.canal = 'app'))
            ORDER BY ABS(EXTRACT(EPOCH FROM i.occurred_at - %(em)s)), i.created_at LIMIT 1""",
        {"fp": fingerprint, "canal": canal, "de": ocorreu - JANELA, "ate": ocorreu + JANELA, "em": ocorreu})
    if par := cur.fetchone():
        anotar(cur, par["id"], canal, evento)
        return True
    # A compra tinha vindo antes por e-mail ou arquivo, e o outro caminho virou só um comprovante dela: a hora está no `ref`
    # ("impressão:h:hora", 64 letras de impressão digital e 3 de marca).
    cur.execute(
        """SELECT a.inbox_id FROM nami_bank_arrivals a JOIN nami_comprovantes c ON c.inbox_id = a.inbox_id
            WHERE a.canal <> %(canal)s AND c.source = 'banco' AND NOT c.criou AND c.ref LIKE %(fp)s || ':%%'
              AND substr(c.ref, 68)::timestamptz BETWEEN %(de)s AND %(ate)s
              AND NOT EXISTS (SELECT 1 FROM nami_bank_arrivals b WHERE b.inbox_id = a.inbox_id AND b.canal = %(canal)s) LIMIT 1""",
        {"fp": fingerprint, "canal": canal, "de": ocorreu - JANELA, "ate": ocorreu + JANELA})
    if par := cur.fetchone():
        anotar(cur, par["inbox_id"], canal, evento)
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
