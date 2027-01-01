"""Registro declarativo dos jobs agendados.

Este é o coração do padrão: a lista `JOBS` diz QUAIS scripts rodam e QUANDO.
Para adicionar um job novo, basta acrescentar UMA linha na lista `JOBS` no fim
deste arquivo (depois de criar o wrapper correspondente em `jobs.py`).

Cada job tem:
    - um nome curto e único (usado no log e na tabela scheduler_runs);
    - uma função que faz o trabalho (definida em jobs.py);
    - um "trigger" que diz quando rodar — use os helpers `daily_at()` (todo dia
      num horário) ou `every()` (de X em X tempo);
    - uma descrição de uma linha (aparece no log de startup).
"""

import os
from dataclasses import dataclass, field
from typing import Callable
from zoneinfo import ZoneInfo

# Os "triggers" (gatilhos) do APScheduler dizem em que momentos o job dispara.
# CronTrigger = horário fixo do relógio (ex.: todo dia 03:00).
# IntervalTrigger = intervalo fixo (ex.: a cada 6 horas).
from apscheduler.triggers.cron import CronTrigger
from apscheduler.triggers.interval import IntervalTrigger

# Importa as funções que fazem o trabalho de cada job.
from scheduler.jobs import (
    run_backup, run_backup_hermes_data, run_letterboxd, run_lucy_digest,
    run_weekly_review_reminder,
    run_recurring_charges, run_budget_alert, run_monthly_report, run_marin_mal_sync,
    run_frieren_mal_sync, run_gcal_mirror, run_local_rag_sync, run_rag_daily_metrics, run_rag_weekly_eval, run_violet_weekly_review, run_app_reminders,
    run_close_past_events, run_notifications_purge, run_history_purge, run_notes_git_sync,
    run_experiment_missed, run_akane_em_cartaz, run_digest_outcomes,
    run_futaba_steam_sync, run_futaba_xbox_sync, run_maomao_supplement_reminders, run_violet_future_letters,
    run_nami_weekly_review, run_mai_metadata_sync,
)

# Fuso horário do usuário. Todos os horários dos jobs são interpretados nele —
# "03:00" quer dizer 03:00 em São Paulo, não 03:00 UTC (regra do CLAUDE.md).
TZ = ZoneInfo("America/Sao_Paulo")


@dataclass(frozen=True)
class ScheduledJob:
    """Descreve um job agendado: o que rodar e quando.

    Attributes:
        name: Identificador curto e único (ex.: "backup_postgres"). Vai para o
            log e para a coluna job_name da tabela scheduler_runs.
        func: Função sem argumentos que executa o trabalho. Deve LEVANTAR uma
            exceção se falhar — o runner captura, registra 'error' e alerta.
        trigger: Gatilho do APScheduler (use daily_at() ou every()).
        description: Frase curta explicando o job (aparece no log de startup).
        quiet_success: Jobs de alta frequência (a cada minuto): só gravam em `scheduler_runs` quando
            FALHAM (senão seriam 1440 linhas por dia) e o alerta no Telegram é limitado a um a cada
            30 minutos por job (um banco fora do ar não pode gerar um alerta por minuto).
    """

    name: str
    func: Callable[[], None]
    # O tipo real é um trigger do APScheduler; usamos `object` para não amarrar.
    trigger: object
    description: str = field(default="")
    quiet_success: bool = False


def daily_at(hour: int, minute: int = 0) -> CronTrigger:
    """Cria um gatilho que dispara todo dia num horário fixo (fuso São Paulo).

    Args:
        hour: Hora do dia (0–23) em que o job deve rodar.
        minute: Minuto da hora (0–59). Padrão 0.

    Returns:
        Um CronTrigger configurado para o horário e fuso corretos.

    Example:
        >>> t = daily_at(3, 30)  # todo dia às 03:30 (BRT)
    """
    # timezone=TZ garante que o horário seja o de São Paulo, não o do servidor.
    return CronTrigger(hour=hour, minute=minute, timezone=TZ)


def every(hours: int = 0, minutes: int = 0) -> IntervalTrigger:
    """Cria um gatilho que dispara de X em X tempo.

    Args:
        hours: Quantidade de horas entre execuções.
        minutes: Quantidade de minutos entre execuções (soma com `hours`).

    Returns:
        Um IntervalTrigger com o intervalo pedido.

    Example:
        >>> t = every(hours=6)      # a cada 6 horas
        >>> t = every(minutes=30)   # a cada 30 minutos
    """
    # timezone=TZ mantém a contagem de intervalo ancorada no fuso local.
    return IntervalTrigger(hours=hours, minutes=minutes, timezone=TZ)


def weekly_at(day_of_week: str, hour: int, minute: int = 0) -> CronTrigger:
    """Cria um gatilho que dispara uma vez por semana, num dia e horário fixos (fuso São Paulo).

    Args:
        day_of_week: Dia da semana no formato do APScheduler — "mon".."sun" (ex.: "sun").
        hour: Hora do dia (0–23).
        minute: Minuto da hora (0–59). Padrão 0.

    Returns:
        Um CronTrigger configurado para o dia/horário/fuso corretos.

    Example:
        >>> t = weekly_at("sun", 20, 0)  # todo domingo às 20:00 (fuso São Paulo)
    """
    # timezone=TZ garante que o horário seja o de São Paulo, não o do servidor.
    return CronTrigger(day_of_week=day_of_week, hour=hour, minute=minute, timezone=TZ)


# ─────────────────────────────────────────────────────────────────────────────
# LISTA DE JOBS — edite AQUI para adicionar/remover jobs agendados.
# ─────────────────────────────────────────────────────────────────────────────
JOBS: list[ScheduledJob] = [
    # Backup do PostgreSQL (pg_dump → Google Cloud Storage). Todo dia às 03:00.
    ScheduledJob(
        name="backup_postgres",
        func=run_backup,
        trigger=daily_at(3, 0),
        description="pg_dump do PostgreSQL → Google Cloud Storage",
    ),
    # Backup do volume do Hermes (pareamento do WhatsApp, memória, sessões) → GCS.
    # 03:30: meia hora depois do backup do Postgres, para não competirem por disco/rede.
    ScheduledJob(
        name="backup_hermes_data",
        func=run_backup_hermes_data,
        trigger=daily_at(3, 30),
        description="Backup do volume hermes_data → Google Cloud Storage",
    ),
    # RAG local (spec 085): índice próprio (pgvector) das notas e dos agentes. Incremental — só o que mudou.
    ScheduledJob(
        name="sync_local_rag",
        func=run_local_rag_sync,
        trigger=every(minutes=30),
        description="Sync do RAG local da Kurisu (Postgres → pgvector)",
    ),
    ScheduledJob(
        name="rag_daily_metrics",
        func=run_rag_daily_metrics,
        trigger=daily_at(0, 15),
        description="Agrega o log de buscas do RAG do dia anterior e avisa se piorou",
    ),
    ScheduledJob(
        name="rag_weekly_eval",
        func=run_rag_weekly_eval,
        trigger=weekly_at("sun", 6, 0),
        description="Avalia o RAG com as perguntas-ouro (Recall@5/MRR)",
    ),
    # Sync do diário do Letterboxd (RSS → catálogo de filmes da Akane).
    # Exemplo de gatilho por INTERVALO: roda a cada 6 horas.
    ScheduledJob(
        name="sync_letterboxd",
        func=run_letterboxd,
        trigger=every(hours=6),
        description="Sync do Letterboxd (RSS → catálogo da Akane)",
    ),
    # Parte mecânica do digest de emails (Lucy): classifica, etiqueta e grava em lucy_emails.
    # O aviso é escrito e enviado pelo cron `digest-lucy` do Hermes, às 8h15 (spec 082).
    # 08:00 (America/Sao_Paulo) — spec 032.
    ScheduledJob(
        name="lucy_digest",
        func=run_lucy_digest,
        trigger=daily_at(8, 0),
        description="Classifica e etiqueta os emails de ontem (o aviso é do Hermes, 8h15)",
    ),
    # Aviso "entrou em cartaz" (Akane, spec 086): filmes da watchlist com sessões nos cinemas favoritos.
    # 10:00 (America/Sao_Paulo); silencioso quando não há filme novo.
    ScheduledJob(
        name="akane_em_cartaz",
        func=run_akane_em_cartaz,
        trigger=daily_at(10, 0),
        description="Aviso de filmes da watchlist em cartaz (Akane) → Central de Avisos",
    ),
    # (O digest matinal da Kaguya não é mais um job do scheduler: é o cron `digest-dia` do Hermes, às 07:15 — spec 088.)
    # Lembrete da revisão semanal do GTD (Kaguya) — só dispara se a semana terminar sem
    # nenhuma revisão concluída (spec 035, US3). Domingo 20:00 (America/Sao_Paulo).
    ScheduledJob(
        name="weekly_review_reminder",
        func=run_weekly_review_reminder,
        trigger=weekly_at("sun", 20, 0),
        description="Lembrete de revisão semanal (Kaguya) → Telegram, se a semana ficou sem revisão",
    ),
    # Carta para o futuro (Violet): avisa, de manhã, as cartas cuja data chegou (e as que ficaram para trás).
    ScheduledJob(
        name="violet_future_letters",
        func=run_violet_future_letters,
        trigger=daily_at(8, 0),
        description="Avisa as cartas para o futuro da Violet que chegaram (sem o texto)",
    ),
    # Revisão semanal do diário (Violet) — balanço franco da semana pelo Hermes (spec 076).
    # Domingo 20:30 (depois do lembrete do GTD, 20:00); horário ajustável por env.
    ScheduledJob(
        name="violet_weekly_review",
        func=run_violet_weekly_review,
        trigger=weekly_at(
            "sun",
            int(os.environ.get("VIOLET_WEEKLY_REVIEW_HOUR", "20")),
            int(os.environ.get("VIOLET_WEEKLY_REVIEW_MINUTE", "30")),
        ),
        description="Revisão semanal do diário (Violet/Kurisu) → Hermes: veredito, comparação e compromissos",
    ),
    # Cobranças recorrentes (Nami) — avisa D-3, lança assinaturas/contas fixas automáticas
    # no vencimento (rola next_billing), avisa contas fixas manuais para confirmar o valor.
    # 08:30 (America/Sao_Paulo) — spec 048, US1+US2.
    ScheduledJob(
        name="recurring_charges",
        func=run_recurring_charges,
        trigger=daily_at(8, 30),
        description="Cobranças recorrentes (Nami): avisa D-3, lança automáticas, pede confirmação de contas fixas",
    ),
    # Alerta de orçamento (Nami) — categorias ≥90% do limite ou estouradas.
    # 09:00 (America/Sao_Paulo) — spec 048, US3.
    ScheduledJob(
        name="budget_alert",
        func=run_budget_alert,
        trigger=daily_at(9, 0),
        description="Alerta de orçamento (Nami) → Telegram, categorias ≥90% ou estouradas",
    ),
    # Relatório mensal do fechamento (Nami) — todo dia 1º, mês anterior.
    # 08:00 (America/Sao_Paulo) — spec 048, US4.
    ScheduledJob(
        name="monthly_report",
        func=run_monthly_report,
        trigger=CronTrigger(day=1, hour=8, minute=0, timezone=TZ),
        description="Relatório mensal do fechamento (Nami) → Telegram, todo dia 1º",
    ),
    # Sincronização delta com o MyAnimeList (Marin) — espelho bidirecional.
    # Mesmo intervalo do sync do Letterboxd (Akane) — a cada 6h — spec 053, US3.
    ScheduledJob(
        name="marin_mal_sync",
        func=run_marin_mal_sync,
        trigger=every(hours=6),
        description="Sync delta com o MyAnimeList (Marin): pull cria sessões de ajuste, coexiste com o push best-effort das mutações locais",
    ),
    # Sincronização delta dos mangás da Frieren com o MyAnimeList — espelho bidirecional (o push sai das tools).
    # Horários fixos às xx:30 (de 6 em 6h) para não cair junto com o sync de animes da Marin, que divide o
    # mesmo token e a mesma cota da API do MAL.
    ScheduledJob(
        name="frieren_mal_sync",
        func=run_frieren_mal_sync,
        trigger=CronTrigger(hour="1,7,13,19", minute=30, timezone=TZ),
        description="Sync delta dos mangás com o MyAnimeList (Frieren): pull cria livros/sessões de ajuste, coexiste com o push best-effort das tools",
    ),
    # Datas, episódios e temporadas novas das séries em andamento (Mai), buscadas no TMDB.
    # 04:20: depois dos backups e das limpezas da madrugada (03:00 a 03:50) e antes do primeiro aviso do dia.
    ScheduledJob(
        name="mai_metadata_sync",
        func=run_mai_metadata_sync,
        trigger=daily_at(4, 20),
        description="Atualiza no TMDB as séries em andamento ou reassistidas (Mai): datas, episódios e temporadas novas",
    ),
    # Espelho Calendar Hub → Google Calendar (spec 069) — reconcilia as 7 fontes
    # (Nami/Frieren/Violet/Akane/Marin/Mai/Komi) contra seus calendários Google
    # dedicados na janela cheia (±365d). Rede de segurança do gatilho
    # gcal_mirror.mark_dirty (janela estreita, por mutação). A cada hora.
    ScheduledJob(
        name="gcal_mirror",
        func=run_gcal_mirror,
        trigger=every(hours=1),
        description="Espelho Calendar Hub → Google Calendar (Nami/Frieren/Violet/Akane/Marin/Mai/Komi)",
    ),
    # Lembretes do app por push (tarefas/eventos com hora, hábitos, aniversários, reuniões do Google e o
    # resumo das 07:30) — sem depender do app Google Calendar. A cada minuto; quiet_success: só grava em
    # scheduler_runs quando falha (senão seriam 1440 linhas por dia). Motor: agents/kaguya/reminder_engine.py.
    ScheduledJob(
        name="app_reminders",
        func=run_app_reminders,
        trigger=every(minutes=1),
        description="Lembretes do app por push: tarefas/eventos com hora, hábitos, aniversários, reuniões do Google e resumo das 07:30",
        quiet_success=True,
    ),
    # Espelho Git do Caderno da Kurisu (spec 080): notas ↔ arquivos .md do repositório do vault, a cada 5 min.
    # Só faz algo depois que o dono conecta na tela do Caderno; falha vira alerta (limitado a um a cada 30 min).
    ScheduledJob(
        name="notes_git_sync",
        func=run_notes_git_sync,
        trigger=every(minutes=5),
        description="Espelho Git do Caderno da Kurisu: notas ↔ repositório do vault (Obsidian), nos dois sentidos",
        quiet_success=True,
    ),
    # Fecha sozinho os eventos da Kaguya de dias passados (compromisso não se "conclui"): limpa as listas e,
    # nas recorrentes, faz nascer a próxima ocorrência. 00:10, já no dia seguinte ao evento.
    ScheduledJob(
        name="close_past_events",
        func=run_close_past_events,
        trigger=daily_at(0, 10),
        description="Fecha os eventos da Kaguya de dias passados (não contam como tarefa feita)",
    ),
    # Experimentos com tarefa do check-in: o período que passou sem a ocorrência concluída vira
    # "não fiz", a ocorrência é encerrada como pulada e a próxima nasce. 00:05, logo depois da virada.
    ScheduledJob(
        name="experiment_missed",
        func=run_experiment_missed,
        trigger=daily_at(0, 5),
        description="Experimentos: período sem check-in concluído vira 'não fiz' e a série avança",
    ),
    ScheduledJob(
        name="notifications_purge",
        func=run_notifications_purge,
        trigger=daily_at(3, 30),
        description="Central de Avisos: arquiva lembretes lidos há 7 dias e apaga arquivados há 180",
    ),
    # Higiene dos históricos que só crescem (scheduler_runs > 90 dias, lucy_emails > 365 dias).
    ScheduledJob(
        name="history_purge",
        func=run_history_purge,
        trigger=daily_at(3, 45),
        description="Purge de scheduler_runs (90d; erros 365d) e lucy_emails (365d)",
    ),
    # Desfecho das sugestões do digest da Kaguya (spec 088): o que aconteceu com cada tarefa sugerida.
    ScheduledJob(
        name="digest_outcomes",
        func=run_digest_outcomes,
        trigger=daily_at(3, 50),
        description="Avalia o desfecho das sugestões do digest da Kaguya (concluída, reagendada, sem mudança)",
    ),
    ScheduledJob(
        name="futaba_steam_sync",
        func=run_futaba_steam_sync,
        trigger=every(hours=6),
        description="Futaba: sync delta de horas e conquistas da Steam (spec 083)",
    ),
    ScheduledJob(
        name="futaba_xbox_sync",
        func=run_futaba_xbox_sync,
        trigger=every(hours=6),
        description="Futaba: sync de horas, conquistas e Gamerscore da Xbox Network (spec 083)",
    ),
    ScheduledJob(
        name="maomao_supplement_reminders",
        func=run_maomao_supplement_reminders,
        trigger=every(minutes=1),
        description="Maomao: lembrete leve de suplementos no horário configurado, sem cobrança (spec 084)",
        quiet_success=True,
    ),
    # Aviso semanal da Nami (spec 092, US 7). O dia e a hora são do dono e ficam no banco, por isso o job só "olha o
    # relógio" de 5 em 5 minutos: mudar a hora na tela não exige reiniciar nada.
    ScheduledJob(
        name="nami_weekly_review",
        func=run_nami_weekly_review,
        trigger=CronTrigger(minute="*/5", timezone=TZ),
        description="Aviso semanal da Nami no dia e hora escolhidos (padrão domingo 19h), só com algo a conferir ou a pagar",
        quiet_success=True,
    ),
    # kaguya_due_reminders (lembrete pontual de tarefas via WhatsApp) — DESATIVADO a
    # pedido do usuário logo depois de testado em produção ("não gostei, deixa só pelo
    # Calendar, vamos fazer de outra forma depois"). SUBSTITUÍDO pelo app_reminders acima. Código mantido (jobs.py::
    # run_kaguya_due_reminders, scripts/send_kaguya_due_reminders.py,
    # tools_tasks.py::list_tasks_due_for_reminder/mark_due_reminder_sent, coluna
    # tasks.due_reminder_sent_at) para reaproveitar quando o novo desenho for definido —
    # só não está registrado aqui, então não roda. Ver ROADMAP.md (spec 064).
]
