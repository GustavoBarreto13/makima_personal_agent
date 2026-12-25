"""Leitura dos e-mails já classificados, para o digest escrito pelo Hermes (spec 082, Fase 5).

O script `scripts/send_lucy_digest.py` continua fazendo a parte mecânica e barata (buscar no Gmail,
classificar, aplicar label, gravar em `lucy_emails`). Este módulo só LÊ o resultado, para o cron
`digest-lucy` do Hermes escrever o aviso com contexto e memória. Nada aqui escreve no Gmail nem no banco.

Usage:
    from agents.lucy.digest_hermes import preparar_digest_lucy
    preparar_digest_lucy()          # e-mails classificados de ontem
"""

from __future__ import annotations

from datetime import date, datetime

from agents.db import get_conn
from agents.lucy.tools import yesterday_local_date

# Tetos para o texto que o modelo recebe não explodir o contexto num dia de caixa cheia.
_MAX_EMAILS = 60
_MAX_RESUMO = 240


def _como_texto(valor: object) -> str | None:
    """Converte datas em texto simples e deixa o resto como está.

    Args:
        valor: Valor vindo do banco (pode ser data, texto ou None).

    Returns:
        Texto ISO para datas; o próprio valor nos demais casos.

    Example:
        >>> _como_texto(date(2026, 12, 8))
        '2026-12-08'
        >>> _como_texto(None) is None
        True
    """
    if isinstance(valor, (date, datetime)):
        return valor.isoformat()
    # Qualquer outro tipo passa direto; o isinstance acima cobre date e datetime (datetime é subclasse de date).
    return valor  # type: ignore[return-value]


def preparar_digest_lucy(dia: str | None = None) -> dict:
    """Ler os e-mails já classificados de um dia (padrão: ontem) para escrever o digest.

    Somente leitura: não aplica label, não arquiva, não grava nada. A classificação (categoria,
    prioridade, ação sugerida e resumo de uma linha) já foi feita pelo script do scheduler.

    Args:
        dia: Data local no formato YYYY-MM-DD. Sem valor, usa "ontem" no fuso de São Paulo.

    Returns:
        ``{"status": "success", "nami", "dia", "total", "newsletters", "por_categoria", "emails": [...]}``
        onde cada e-mail traz ``uid, de, assunto, categoria, prioridade, acao, resumo``.
        ``nami`` é a frase pronta sobre gastos, contas e boletos do e-mail (ou None).
        ``reservados`` conta os e-mails de saúde, ou que podem ser: não vêm remetente, assunto nem resumo deles.
        Newsletters não entram em ``emails`` (ficam na Central de Avisos); só são contadas.
        Em falha: ``{"status": "error", "message": ...}``.
    """
    # Sem dia informado, "ontem" no fuso de São Paulo (o digest da manhã resume o dia anterior).
    dia = dia or yesterday_local_date()
    try:
        with get_conn() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    SELECT gmail_uid, from_name, from_addr, subject, category, priority,
                           action, summary, subcategory, reservado
                    FROM lucy_emails
                    WHERE received_date = %s
                    -- Urgentes primeiro (alta, média, depois o resto); empate pela hora em que foram classificados
                    ORDER BY CASE priority WHEN 'high' THEN 0 WHEN 'medium' THEN 1 ELSE 2 END,
                             classified_at
                    """,
                    (dia,),
                )
                linhas = cur.fetchall()
    except Exception as exc:  # noqa: BLE001 — a tool nunca levanta: devolve o erro para o agente
        return {"status": "error", "message": f"Não consegui ler lucy_emails: {exc}"}

    # Contagens e lista são montadas na mesma passada: newsletter só é contada, o resto é detalhado (até o teto).
    emails: list[dict] = []
    newsletters = 0
    reservados = 0
    por_categoria: dict[str, int] = {}
    for (uid, nome, addr, assunto, cat, prio, acao, resumo, sub, reservado) in linhas:
        # Newsletter já vai inteira para a Central de Avisos; repeti-la no digest só gastaria contexto do modelo.
        if sub == "Newsletter":
            newsletters += 1
            continue
        # Saúde, ou o que pode ser: o Hermes é um serviço de fora, então só fica sabendo quantos são. Os gravados antes da
        # coluna existir são reconhecidos pela categoria.
        if reservado or cat == "Health":
            reservados += 1
            continue
        # A contagem por categoria considera TODOS os e-mails; só o detalhe é limitado ao teto abaixo.
        por_categoria[cat] = por_categoria.get(cat, 0) + 1
        if len(emails) < _MAX_EMAILS:
            emails.append({
                "uid": uid,
                # Prefere o nome de exibição; sem ele, cai no endereço de e-mail.
                "de": nome or addr,
                "assunto": assunto,
                "categoria": cat,
                "prioridade": prio,
                "acao": acao,
                "resumo": (resumo or "")[:_MAX_RESUMO],
            })
    # Uma linha pronta sobre os gastos que vieram por e-mail; se a Nami falhar, o digest sai sem ela.
    try:
        from agents.nami.tools_email import linha_da_nami

        nami = linha_da_nami(dia)
    except Exception:  # noqa: BLE001 — a linha é um extra
        nami = None
    return {
        "status": "success",
        "nami": nami,
        "dia": _como_texto(dia),
        # `total` conta tudo (inclusive newsletters e e-mails cortados pelo teto), para o texto poder dizer "e mais N".
        "total": len(linhas),
        "newsletters": newsletters,
        "reservados": reservados,
        "reservados_texto": f"{reservados} e-mail{'s' if reservados > 1 else ''} de saúde, ou que pode{'m' if reservados > 1 else ''} ser" if reservados else None,
        "por_categoria": por_categoria,
        "emails": emails,
    }
