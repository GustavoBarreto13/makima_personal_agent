"""Funções que executam cada job — cada uma embrulha um script existente.

Regra de ouro: cada função aqui deve **levantar uma exceção** se o trabalho
falhar. O runner (`runner.py`) captura essa exceção, marca a execução como
'error' na tabela scheduler_runs e dispara o alerta no Telegram. Se a função
retornar sem levantar, o runner considera 'success'.

Não colocamos lógica de negócio aqui — só a "cola" que chama o código que já
existe em `scripts/` e `agents/`.
"""

import os
import subprocess
import sys
import urllib.request


def ping_monitor(env_var: str) -> None:
    """Avisa o Uptime Kuma (Push Monitor) que um job terminou com sucesso.

    É o "dead man's switch" (alarme do homem morto): o Uptime Kuma espera receber este
    aviso todo dia; se ele NÃO chegar (container caiu, job travou), o Kuma alerta você.
    Nunca levanta exceção: uma falha no aviso não pode derrubar um backup que deu certo.

    Args:
        env_var: Nome da variável de ambiente com a URL de push do monitor
            (ex.: "UPTIME_PUSH_BACKUP_POSTGRES"). Se não estiver definida, não faz nada.

    Example:
        >>> ping_monitor("VARIAVEL_QUE_NAO_EXISTE")  # sem URL configurada: ignora em silêncio
    """
    url = os.environ.get(env_var, "").strip()
    if not url:
        return
    try:
        # timeout curto: não vale travar o scheduler esperando o monitor.
        urllib.request.urlopen(url, timeout=10).read()
    except Exception as exc:  # noqa: BLE001 — o aviso é "melhor esforço"
        print(f"Aviso: não consegui avisar o monitor ({env_var}): {exc}")


def run_backup() -> None:
    """Executa o backup do PostgreSQL (pg_dump → Google Cloud Storage).

    Roda o script `scripts/backup_postgres.py` num subprocesso separado.
    Fazemos isso (em vez de importar a função) porque o script chama
    `sys.exit(1)` quando o pg_dump falha; rodar como subprocesso transforma essa
    saída de erro num código de retorno ≠ 0, que o `check=True` converte numa
    exceção — exatamente o que o runner precisa para detectar a falha.

    Raises:
        RuntimeError: Se o backup falhar (código de saída ≠ 0). A mensagem
            inclui o stderr do processo para facilitar o diagnóstico e o alerta.
    """
    # sys.executable = o mesmo Python que está rodando este processo.
    # "-m scripts.backup_postgres" executa o script como módulo (imports certos).
    resultado = subprocess.run(
        [sys.executable, "-m", "scripts.backup_postgres"],
        capture_output=True,  # captura stdout e stderr para logar/alertar
        text=True,            # decodifica a saída como texto (str), não bytes
    )

    # Mostra a saída do backup no log do scheduler (útil para acompanhar).
    if resultado.stdout:
        print(resultado.stdout, end="")

    # Código de saída ≠ 0 significa que o backup falhou — levanta com o stderr.
    if resultado.returncode != 0:
        raise RuntimeError(
            f"backup_postgres saiu com código {resultado.returncode}.\n"
            f"stderr:\n{resultado.stderr}"
        )

    # Chegou aqui = backup deu certo: avisa o monitor (se configurado).
    ping_monitor("UPTIME_PUSH_BACKUP_POSTGRES")


def run_backup_hermes_data() -> None:
    """Executa o backup do volume `hermes_data` (WhatsApp, memória, sessões) → GCS.

    Mesmo padrão do `run_backup`: roda o script como subprocesso para que um
    `sys.exit(1)` vire exceção aqui e o runner registre a falha e alerte.

    Raises:
        RuntimeError: Se o backup falhar (código de saída ≠ 0).
    """
    resultado = subprocess.run(
        [sys.executable, "-m", "scripts.backup_hermes_data"],
        capture_output=True,
        text=True,
    )
    if resultado.stdout:
        print(resultado.stdout, end="")
    if resultado.returncode != 0:
        raise RuntimeError(
            f"backup_hermes_data saiu com código {resultado.returncode}.\n"
            f"stderr:\n{resultado.stderr}"
        )
    ping_monitor("UPTIME_PUSH_BACKUP_HERMES")


def run_local_rag_sync() -> None:
    """Sincroniza o índice do RAG local da Kurisu (spec 085): ``kurisu_notes`` + agentes → ``rag_chunks``.

    Incremental: só vetoriza o que mudou. Roda em processo (a cada 30 min um subprocesso seria desperdício).

    Raises:
        RuntimeError: Se o ciclo terminou com erro (vira alerta no Telegram). ``skipped`` (outro ciclo rodando) não é erro.
    """
    from agents.kurisu.rag_local import indexer

    # Status "skipped" (outro sync já segurando o advisory lock) é esperado e não deve disparar alerta.
    resumo = indexer.sync(trigger="scheduler")
    print(f"[rag-sync] {resumo}")
    if resumo["status"] == "error":
        raise RuntimeError(f"sync do RAG local falhou: {resumo.get('avisos')}")
    ping_monitor("UPTIME_PUSH_RAG_SYNC")


def run_rag_daily_metrics() -> None:
    """Agrega ontem em ``rag_query_daily``, avisa se o desempenho piorou e apaga o log com mais de 90 dias (spec 085)."""
    from agents.kurisu.rag_local import metrics

    print(f"[rag-metrics] {metrics.rotina_diaria()}")


def run_rag_weekly_eval() -> None:
    """Roda as perguntas-ouro do RAG (Recall@5/MRR), grava e avisa se a qualidade caiu (spec 085). Sem perguntas = no-op."""
    from agents.kurisu.rag_local import metrics

    print(f"[rag-eval] {metrics.executar_avaliacao(trigger='scheduler')}")


def run_letterboxd() -> None:
    """Executa o sync do diário do Letterboxd (RSS → catálogo da Akane).

    Chama `run_sync()` do script do Letterboxd. Atenção: esse script NÃO levanta
    exceção em caso de erro — ele retorna um dicionário com um contador
    `errors`. Por isso, checamos esse contador aqui e levantamos se for > 0, para
    que o runner registre a falha e alerte.

    Raises:
        RuntimeError: Se o sync reportar uma ou mais entradas com erro.
    """
    # Import lazy — só carrega o código da Akane quando este job realmente roda.
    from scripts.sync_letterboxd import run_sync

    # enrich_tmdb=True busca metadados extras no TMDB (com fallback gracioso).
    resultado = run_sync(enrich_tmdb=True)
    print(
        f"[letterboxd] criados: {resultado['created']}, "
        f"atualizados: {resultado['updated']}, pulados: {resultado['skipped']}, "
        f"erros: {resultado['errors']}"
    )

    # O script conta erros em vez de levantar; convertemos num erro de verdade
    # para que o scheduler saiba que algo deu errado.
    if resultado["errors"] > 0:
        raise RuntimeError(
            f"sync_letterboxd terminou com {resultado['errors']} erro(s) — "
            f"ver o log acima para detalhes."
        )


def run_weekly_review_reminder() -> None:
    """Executa o lembrete de domingo da revisão semanal do GTD (Kaguya) → Telegram.

    Roda `scripts/send_weekly_review_reminder.py` num subprocesso separado (mesmo motivo do
    backup/digest: o script usa `sys.exit(1)` em falha estrutural, e rodar como subprocesso
    transforma essa saída de erro num código de retorno que o runner detecta). Não enviar
    (revisão já concluída na semana) é sucesso, não falha — o script sai com 0 nesse caso.

    Raises:
        RuntimeError: Se o job falhar (código de saída ≠ 0). A mensagem inclui o stderr do
            processo para facilitar o diagnóstico e o alerta.
    """
    resultado = subprocess.run(
        [sys.executable, "-m", "scripts.send_weekly_review_reminder"],
        capture_output=True,
        text=True,
    )

    if resultado.stdout:
        print(resultado.stdout, end="")

    if resultado.returncode != 0:
        raise RuntimeError(
            f"send_weekly_review_reminder saiu com código {resultado.returncode}.\n"
            f"stderr:\n{resultado.stderr}"
        )


def run_recurring_charges() -> None:
    """Executa o job diário de cobranças recorrentes (Nami) — spec 048, US1+US2.

    Roda `scripts/process_recurring_charges.py` num subprocesso separado (mesmo
    motivo dos demais: o script usa `sys.exit(1)` em falha, e rodar como
    subprocesso transforma isso num código de retorno que o runner detecta).

    Raises:
        RuntimeError: Se o job falhar (código de saída ≠ 0 — inclui erros de
            lançamento individuais, que o script já conta e propaga).
    """
    resultado = subprocess.run(
        [sys.executable, "-m", "scripts.process_recurring_charges"],
        capture_output=True,
        text=True,
    )

    if resultado.stdout:
        print(resultado.stdout, end="")

    if resultado.returncode != 0:
        raise RuntimeError(
            f"process_recurring_charges saiu com código {resultado.returncode}.\n"
            f"stderr:\n{resultado.stderr}"
        )


def run_budget_alert() -> None:
    """Executa o alerta diário de orçamento (Nami) — spec 048, US3.

    Roda `scripts/send_budget_alert.py` num subprocesso separado. Não enviar
    (tudo dentro do limite) é sucesso, não falha — o script sai com 0 nesse caso.

    Raises:
        RuntimeError: Se o job falhar (código de saída ≠ 0).
    """
    resultado = subprocess.run(
        [sys.executable, "-m", "scripts.send_budget_alert"],
        capture_output=True,
        text=True,
    )

    if resultado.stdout:
        print(resultado.stdout, end="")

    if resultado.returncode != 0:
        raise RuntimeError(
            f"send_budget_alert saiu com código {resultado.returncode}.\n"
            f"stderr:\n{resultado.stderr}"
        )


def run_monthly_report() -> None:
    """Executa o relatório mensal do fechamento (Nami) — spec 048, US4.

    Roda `scripts/send_monthly_report.py` num subprocesso separado.

    Raises:
        RuntimeError: Se o job falhar (código de saída ≠ 0).
    """
    resultado = subprocess.run(
        [sys.executable, "-m", "scripts.send_monthly_report"],
        capture_output=True,
        text=True,
    )

    if resultado.stdout:
        print(resultado.stdout, end="")

    if resultado.returncode != 0:
        raise RuntimeError(
            f"send_monthly_report saiu com código {resultado.returncode}.\n"
            f"stderr:\n{resultado.stderr}"
        )


def run_frieren_mal_sync() -> None:
    """Executa a sincronização delta dos mangás da Frieren com o MyAnimeList.

    Espelho do `run_marin_mal_sync`: chama `sync_manga_mal()` direto e converte as entradas com erro
    (que o sync só conta em `errors`) em exceção, para o runner detectar a falha e alertar no Telegram.

    Raises:
        RuntimeError: Se o sync falhar de ponta a ponta ou reportar entradas com erro.
    """
    # Import lazy — só carrega o código da Frieren quando este job realmente roda.
    from agents.frieren.mal_sync import sync_manga_mal

    resultado = sync_manga_mal(full=False)
    print(
        f"[frieren-mal-sync] buscados: {resultado['mal_entries_fetched']}, "
        f"criados: {resultado['created']}, atualizados: {resultado['updated']}, "
        f"pulados: {resultado['skipped']}, erros: {len(resultado['errors'])}"
    )

    # Propaga tanto falha estrutural (`ok=False`) quanto erros parciais por entrada para o runner alertar.
    if not resultado["ok"] or resultado["errors"]:
        raise RuntimeError(
            f"sync_manga_mal (Frieren) terminou com {len(resultado['errors'])} erro(s) — "
            f"ver o log acima para detalhes."
        )


def run_marin_mal_sync() -> None:
    """Executa a sincronização delta com o MyAnimeList (Marin) — spec 053, US3.

    Chama `sync_mal()` diretamente (já é uma função Python pura, sem
    necessidade de subprocesso). Mesmo motivo do `run_letterboxd`: o retorno
    conta erros em `errors` em vez de levantar — convertemos aqui para que o
    runner detecte a falha e alerte no Telegram.

    Raises:
        RuntimeError: Se o sync reportar uma ou mais entradas com erro.
    """
    # Import lazy — só carrega o código da Marin quando este job realmente roda.
    from agents.marin.mal_sync import sync_mal

    resultado = sync_mal(full=False)
    print(
        f"[marin-mal-sync] buscados: {resultado['mal_entries_fetched']}, "
        f"criados: {resultado['created']}, atualizados: {resultado['updated']}, "
        f"pulados: {resultado['skipped']}, erros: {len(resultado['errors'])}"
    )

    if resultado["errors"]:
        raise RuntimeError(
            f"sync_mal (Marin) terminou com {len(resultado['errors'])} erro(s) — "
            f"ver o log acima para detalhes."
        )


def run_mai_metadata_sync() -> None:
    """Atualiza no TMDB as séries que estão sendo vistas (Mai): datas, episódios e temporadas novas.

    Chama `refresh_watching()` direto, sem subprocesso. Ela não levanta exceção quando uma série falha, só anota em
    `errors`; aqui isso vira exceção, para o runner registrar a falha e alertar no Telegram.

    Raises:
        RuntimeError: Se uma ou mais séries não puderam ser atualizadas (as outras já ficaram gravadas).
    """
    # Import tardio: só carrega o código da Mai quando este job realmente roda.
    from agents.mai.refresh import refresh_watching

    resultado = refresh_watching()
    print(f"[mai-metadata-sync] séries: {resultado['checked']}, atualizadas: {resultado['updated']}, erros: {len(resultado['errors'])}")

    if resultado["errors"]:
        # O nome e o motivo vão no alerta, para saber qual série olhar sem abrir o log.
        detalhes = "; ".join(f"{e['title']}: {e['message']}" for e in resultado["errors"])
        raise RuntimeError(f"Mai: {len(resultado['errors'])} série(s) não atualizada(s). {detalhes}")


def run_gcal_mirror() -> None:
    """Reconcilia o espelho Calendar Hub → Google Calendar (spec 069).

    Chama `run()` de `scripts/sync_gcal_mirror.py` diretamente (função pura, sem
    subprocesso). O `reconcile_all` subjacente é best-effort e nunca levanta —
    checamos o contador de fontes com erro aqui e levantamos para o runner
    registrar a falha e alertar.

    Raises:
        RuntimeError: Se uma ou mais fontes falharam na reconciliação.
    """
    from scripts.sync_gcal_mirror import run

    # Reconciliação é best-effort por fonte; convertemos qualquer fonte com erro em exceção para o runner.
    outcome = run()
    if outcome["errors"]:
        raise RuntimeError(
            f"gcal_mirror: {len(outcome['errors'])} fonte(s) com erro — "
            f"{', '.join(outcome['errors'])}. Ver o log acima."
        )


def run_notes_git_sync() -> None:
    """Espelho Git do Caderno (spec 080): um ciclo de sincronização com o repositório do vault.

    Desconectado (ou sem ``NOTES_GIT_*`` configurado e nunca conectado) não é falha: o ciclo só não faz nada.
    Falha real (token recusado, repositório mudou, erro inesperado) levanta para o runner registrar e avisar o dono.

    Raises:
        RuntimeError: Se o ciclo falhou.
    """
    from agents.kurisu.notes import git_sync

    outcome = git_sync.run()
    if outcome["status"] == "error":
        raise RuntimeError(f"notes_git_sync: {outcome['message']}")


def run_close_past_events() -> None:
    """Fecha os eventos da Kaguya cujo dia já passou (`scripts/close_past_events.py`).

    Chama `run()` direto (sem subprocesso): é uma função pura que não usa `sys.exit`. Cada
    evento é fechado isoladamente; se algum falhar, levantamos para o runner registrar e alertar.

    Raises:
        RuntimeError: Se um ou mais eventos não puderam ser fechados.
    """
    from scripts.close_past_events import run

    # Limita a 10 IDs na mensagem de erro para não poluir o alerta no Telegram.
    outcome = run()
    if outcome["errors"]:
        raise RuntimeError(
            f"close_past_events: {len(outcome['errors'])} evento(s) não fechado(s) — ids {outcome['errors'][:10]}"
        )


def run_experiment_missed() -> None:
    """Fecha os períodos vencidos das tarefas de check-in dos experimentos (Kaguya).

    Chama ``close_missed_experiment_occurrences(force=True)`` direto: idempotente, e a leitura das
    telas faz o mesmo de forma preguiçosa se este job falhar.
    """
    from agents.kaguya.tools_experiments import close_missed_experiment_occurrences

    close_missed_experiment_occurrences(force=True)


def run_notifications_purge() -> None:
    """Limpeza diária da Central de Avisos (spec 078).

    Lembretes lidos há mais de 7 dias vão para o arquivo; arquivados há mais de 180 dias são apagados.
    Digests e newsletters ficam até o usuário arquivar.
    """
    from notifications.store import purge

    purge()


def run_digest_outcomes() -> dict:
    """Avaliar à noite o que aconteceu com as tarefas que o digest da Kaguya sugeriu (spec 088, Fase 2).

    Olha a tarefa (concluída? reagendada? colocada no Meu Dia?) e grava o desfecho em
    ``kaguya_digest_itens``. É assim que o digest "lembra o que deu certo" sem depender de o usuário
    responder ao aviso. Idempotente: só avalia o que ainda não tem desfecho.

    Returns:
        ``{"avaliadas": n, "por_desfecho": {...}}``.

    Example:
        >>> run_digest_outcomes()  # doctest: +SKIP
        {'avaliadas': 0, 'por_desfecho': {}}
    """
    # Import dentro da função (lazy), igual aos outros jobs: não carrega o banco ao importar o módulo.
    from agents.kaguya.digest_memory import resolver_desfechos

    return resolver_desfechos()


def run_history_purge() -> dict:
    """Limpa históricos que só crescem: `scheduler_runs` e `lucy_emails`.

    Regras (conservadoras — a ideia é higiene, não economizar espaço, pois as tabelas são pequenas):
      - `scheduler_runs`: apaga execuções com sucesso com mais de 90 dias. Execuções com ERRO ficam
        365 dias, porque são o histórico que ajuda a investigar problemas antigos.
      - `lucy_emails`: apaga emails classificados há mais de 365 dias.

    Returns:
        Quantas linhas foram apagadas de cada tabela, ex.: {"scheduler_runs": 10, "lucy_emails": 0}.

    Example:
        >>> run_history_purge()  # doctest: +SKIP
        {'scheduler_runs': 0, 'lucy_emails': 0}
    """
    # Import dentro da função (lazy), igual aos outros jobs: evita carregar o banco ao importar o módulo.
    from agents.db import get_conn

    apagados: dict[str, int] = {}
    with get_conn() as conn, conn.cursor() as cur:
        # make_interval(days => N) monta "N dias" de forma segura (sem concatenar texto no SQL).
        cur.execute(
            """
            DELETE FROM scheduler_runs
             WHERE (status = 'success' AND started_at < NOW() - make_interval(days => %s))
                OR (status <> 'success' AND started_at < NOW() - make_interval(days => %s))
            """,
            (90, 365),
        )
        apagados["scheduler_runs"] = cur.rowcount
        cur.execute(
            "DELETE FROM lucy_emails WHERE classified_at < NOW() - make_interval(days => %s)",
            (365,),
        )
        apagados["lucy_emails"] = cur.rowcount
    print(f"Purge de históricos: {apagados}")
    return apagados


def run_kaguya_due_reminders() -> None:
    """Executa o lembrete periódico de tarefas com vencimento (Kaguya) — spec 064 US5.

    Roda `scripts/send_kaguya_due_reminders.py` num subprocesso separado (mesmo motivo dos
    demais: o script usa `sys.exit(1)` em falha, e rodar como subprocesso transforma isso
    num código de retorno que o runner detecta). Não enviar (nada vencido nem para hoje) é
    sucesso, não falha — o script sai com 0 nesse caso.

    Raises:
        RuntimeError: Se o job falhar (código de saída ≠ 0). A mensagem inclui o stderr do
            processo para facilitar o diagnóstico e o alerta.
    """
    resultado = subprocess.run(
        [sys.executable, "-m", "scripts.send_kaguya_due_reminders"],
        capture_output=True,
        text=True,
    )

    if resultado.stdout:
        print(resultado.stdout, end="")

    if resultado.returncode != 0:
        raise RuntimeError(
            f"send_kaguya_due_reminders saiu com código {resultado.returncode}.\n"
            f"stderr:\n{resultado.stderr}"
        )


def run_lucy_digest() -> None:
    """Executa a parte mecânica do digest de emails (Lucy): classificar, etiquetar e gravar o histórico.

    Roda `scripts/send_lucy_digest.py` num subprocesso separado (mesmo motivo do
    backup: o script usa `sys.exit(1)` em falha estrutural, e rodar como
    subprocesso transforma isso num código de retorno que o runner detecta).

    Raises:
        RuntimeError: Se o digest falhar (código de saída ≠ 0). A mensagem
            inclui o stderr do processo para facilitar o diagnóstico e o alerta.
    """
    resultado = subprocess.run(
        [sys.executable, "-m", "scripts.send_lucy_digest"],
        capture_output=True,
        text=True,
    )

    if resultado.stdout:
        print(resultado.stdout, end="")

    if resultado.returncode != 0:
        raise RuntimeError(
            f"send_lucy_digest saiu com código {resultado.returncode}.\n"
            f"stderr:\n{resultado.stderr}"
        )


def run_akane_em_cartaz() -> None:
    """Executa o aviso "entrou em cartaz" da Akane (spec 086).

    Roda `scripts/send_akane_em_cartaz.py` num subprocesso (mesmo padrão dos outros avisos:
    o script devolve código de saída e o runner transforma falha em alerta). Não ter filme
    novo é sucesso, não falha.

    Raises:
        RuntimeError: Se o script falhar (código de saída ≠ 0).
    """
    resultado = subprocess.run(
        [sys.executable, "-m", "scripts.send_akane_em_cartaz"],
        capture_output=True,
        text=True,
    )

    if resultado.stdout:
        print(resultado.stdout, end="")

    if resultado.returncode != 0:
        raise RuntimeError(
            f"send_akane_em_cartaz saiu com código {resultado.returncode}.\n"
            f"stderr:\n{resultado.stderr}"
        )


def run_violet_future_letters() -> None:
    """Executa o aviso das cartas para o futuro da Violet que chegaram hoje.

    Roda `scripts/send_violet_letters.py` num subprocesso (mesmo padrão dos outros avisos).
    Não haver carta é sucesso. Só é falha sobrar carta sem aviso nenhum: se o aviso já está na
    Central e apenas os canais falharam, o script registra no log e sai com 0.

    Raises:
        RuntimeError: Se o script falhar (código de saída ≠ 0).
    """
    resultado = subprocess.run(
        [sys.executable, "-m", "scripts.send_violet_letters"],
        capture_output=True,
        text=True,
    )

    if resultado.stdout:
        print(resultado.stdout, end="")

    if resultado.returncode != 0:
        raise RuntimeError(
            f"send_violet_letters saiu com código {resultado.returncode}.\n"
            f"stderr:\n{resultado.stderr}"
        )


def run_violet_weekly_review() -> None:
    """Executa a revisão semanal do diário (Violet, spec 076) → canais do Hermes.

    Roda `scripts/send_violet_weekly_review.py` num subprocesso (mesmo motivo dos digests:
    `sys.exit(1)` em falha estrutural vira código de retorno que o runner detecta). Semana já
    enviada é sucesso — o script sai com 0.

    Raises:
        RuntimeError: Se o job falhar (código de saída ≠ 0), com o stderr do processo.
    """
    resultado = subprocess.run(
        [sys.executable, "-m", "scripts.send_violet_weekly_review"],
        capture_output=True,
        text=True,
    )

    if resultado.stdout:
        print(resultado.stdout, end="")

    if resultado.returncode != 0:
        raise RuntimeError(
            f"send_violet_weekly_review saiu com código {resultado.returncode}.\n"
            f"stderr:\n{resultado.stderr}"
        )


def run_app_reminders() -> None:
    """Uma rodada dos lembretes do app (push) — roda a cada minuto.

    Diferente dos outros jobs, roda EM PROCESSO (e não em subprocesso): a cada minuto, o custo de subir
    um interpretador novo seria desperdício. O trabalho está em `scripts/send_app_reminders.py::run`.

    Raises:
        RuntimeError: Se todas as fontes falharam ou algum push não foi entregue (vira alerta no Telegram).
    """
    from scripts.send_app_reminders import run

    run()



def run_futaba_steam_sync() -> None:
    """Executa sync delta da Steam para a Futaba (spec 083)."""
    from agents.futaba.steam_sync import get_steam_sync_status, sync_steam

    if not get_steam_sync_status().get("configured"):
        return
    res = sync_steam(full=False, include_unplayed=True)
    if res.get("status") != "ok":
        raise RuntimeError(f"futaba_steam_sync falhou: {res.get('message')}")


def run_maomao_supplement_reminders() -> None:
    """Lembrete leve de suplementação da Maomao (spec 084) — roda a cada minuto, em processo.

    Raises:
        RuntimeError: Se algum push não foi entregue (vira alerta no Telegram).
    """
    from agents.maomao.reminders import run

    run()


def run_futaba_xbox_sync() -> None:
    """Executa sync da Xbox Network para a Futaba (spec 083)."""
    from agents.futaba.xbox_sync import get_xbox_sync_status, sync_xbox

    if not get_xbox_sync_status().get("authorized"):
        return
    res = sync_xbox(full=False)
    if res.get("status") != "ok":
        raise RuntimeError(f"futaba_xbox_sync falhou: {res.get('message')}")


def run_nami_weekly_review() -> None:
    """Aviso semanal da Nami (spec 092): o próprio motor decide se é a hora e se há algo a dizer.

    Raises:
        RuntimeError: Banco ou canais fora do ar; a rodada seguinte tenta de novo.
    """
    # Import tardio, como nos outros jobs que rodam em processo.
    from agents.nami.tools_ritual import run_weekly_review

    run_weekly_review()
