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
    "violet_weekly_review": {
        "agent": "violet", "long": True,
        "label": "Revisão semanal da Violet",
        "description": "Balanço franco da semana do diário, com compromissos para a próxima.",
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
    "nami_monthly_report": {
        "agent": "nami", "long": True,
        "label": "Relatório mensal da Nami",
        "description": "Fechamento do mês anterior: categorias, comparação e saúde financeira.",
    },
    "system": {
        "agent": "makima", "long": False,
        "label": "Outros avisos",
        "description": "Qualquer aviso sem tipo próprio.",
    },
}

DEFAULT_KIND = "system"


def get_kind(kind: str | None) -> dict:
    """Entrada do catálogo (cai em `system` para tipo desconhecido ou vazio)."""
    return KINDS.get(kind or DEFAULT_KIND, KINDS[DEFAULT_KIND])


def agent_for(kind: str | None) -> str:
    """Agente de origem padrão do tipo."""
    return get_kind(kind)["agent"]
