"""Catálogo dos tipos de aviso (`kind`) da Central de Avisos.

Cada aviso gravado tem um `kind`. O catálogo diz de qual agente ele vem, como aparece na tela de
Canais e se é um texto LONGO (digest/relatório → hoje vai para `NOTIFY_LONG_CHANNELS`) ou curto
(lembrete/alerta → `NOTIFY_DEFAULT_CHANNELS`). Sem preferência salva, os canais continuam sendo
os das variáveis de ambiente — então nada muda até o usuário mexer na tela de Canais.
"""

# Canais de saída além da central (que está sempre ligada). Mesma lista de scheduler/notify_channels.
VALID_CHANNELS = ("push", "whatsapp", "discord", "telegram")

# `channels` (opcional) fixa o padrão do tipo, ignorando as envs: usado quando o tipo nasce só na central.
KINDS: dict[str, dict] = {
    # Kaguya (tarefas, agenda e lembretes)
    "kaguya_digest": {
        "agent": "kaguya", "long": True,
        "label": "Digest da Kaguya",
        "description": "Resumo das 07:00: vencidas, hoje, agenda e sugestão de plano.",
    },
    "kaguya_review_reminder": {
        "agent": "kaguya", "long": False,
        "label": "Revisão semanal (GTD)",
        "description": "Lembrete de domingo, só se a revisão da semana ainda não foi feita.",
    },
    "reminder": {
        "agent": "kaguya", "long": False, "channels": ("push",),
        "label": "Lembretes do app",
        "description": "Tarefas e eventos com hora, hábitos, aniversários e reuniões do Google.",
    },
    # Akane (cinema) e Lucy (e-mail/newsletters)
    "akane_em_cartaz": {
        "agent": "akane", "long": False,
        "label": "Filme em cartaz",
        "description": "Filme da sua watchlist ganhou sessões nos seus cinemas favoritos.",
    },
    "lucy_digest": {
        "agent": "lucy", "long": True,
        "label": "Digest da Lucy",
        "description": "Resumo matinal dos e-mails de ontem, por categoria.",
    },
    "newsletter": {
        "agent": "lucy", "long": False, "channels": (),
        "label": "Newsletters",
        "description": "Cada edição chega na central para ler na íntegra; o digest só conta quantas vieram.",
    },
    # Violet (diário) e Nami (finanças)
    "violet_weekly_review": {
        "agent": "violet", "long": True,
        "label": "Revisão semanal da Violet",
        "description": "Balanço franco da semana do diário, com compromissos para a próxima.",
    },
    "violet_carta": {
        "agent": "violet", "long": False,
        "label": "Carta para o futuro",
        "description": "Chegou o dia de uma carta que você escreveu para si. O aviso não mostra o texto.",
    },
    "nami_budget_alert": {
        "agent": "nami", "long": False,
        "label": "Alerta de orçamento",
        "description": "Categorias perto do limite ou estouradas no mês.",
    },
    "nami_recurring": {
        "agent": "nami", "long": False,
        "label": "Contas e assinaturas",
        "description": "Cobranças a vencer, lançadas automaticamente ou a confirmar.",
    },
    "nami_weekly_review": {
        "agent": "nami", "long": False,
        "label": "Sua semana na Nami",
        "description": "Uma vez por semana, no dia e hora que você escolher, só quando há algo a conferir ou a pagar.",
    },
    "nami_monthly_report": {
        "agent": "nami", "long": True,
        "label": "Relatório mensal da Nami",
        "description": "Fechamento do mês anterior: categorias, comparação e saúde financeira.",
    },
    # Makima (orquestração, pendências e infraestrutura)
    "makima_semana": {
        "agent": "makima", "long": True,
        "label": "Planos e auditorias da Makima",
        "description": "Fechamento de sexta (plano do fim de semana) e auditoria de domingo, escritos pelo Hermes.",
    },
    "makima_pendencia": {
        "agent": "makima", "long": False,
        "label": "Pendências que a Makima achou",
        "description": "E-mails que parecem pedir ação, com a proposta de tarefa ou lançamento (nada é gravado sem o seu sim).",
    },
    "infra_alerta": {
        "agent": "makima", "long": False,
        "label": "Alertas de infraestrutura",
        "description": "Problemas reais da VPS e dos deploys, já separados do ruído (Uptime Kuma, GitHub Actions).",
    },
    "nami_compra_detectada": {
        "agent": "nami", "long": False,
        "label": "Compra detectada",
        "description": "Compra que o banco avisou, para você confirmar ou ignorar. Várias seguidas viram um aviso só.",
    },
    # Kurisu (caderno e monitoramento do RAG — nascem só na central por padrão)
    "kurisu_leitura": {
        "agent": "kurisu", "long": False,
        "label": "Leitura salva na Kurisu",
        "description": "Artigo ou texto enviado para a Makima: resumo e onde foi guardado no Caderno.",
    },
    "kurisu_rag_qualidade": {
        "agent": "kurisu", "long": False, "channels": (),
        "label": "Qualidade da busca da Kurisu",
        "description": "Aviso semanal quando o acerto nas perguntas-ouro do RAG fica abaixo de 80% ou cai mais de 10 pontos.",
    },
    "kurisu_rag_desempenho": {
        "agent": "kurisu", "long": False, "channels": (),
        "label": "Desempenho da busca da Kurisu",
        "description": "Aviso diário quando a busca fica lenta, cai para só texto (embeddings fora do ar) ou dá erro.",
    },
    "system": {
        "agent": "makima", "long": False,
        "label": "Outros avisos",
        "description": "Qualquer aviso sem tipo próprio.",
    },
}

# Fallback universal para qualquer `kind` ausente ou ainda não cadastrado.
DEFAULT_KIND = "system"


def get_kind(kind: str | None) -> dict:
    """Entrada do catálogo (cai em `system` para tipo desconhecido ou vazio)."""
    return KINDS.get(kind or DEFAULT_KIND, KINDS[DEFAULT_KIND])


def agent_for(kind: str | None) -> str:
    """Agente de origem padrão do tipo."""
    return get_kind(kind)["agent"]
