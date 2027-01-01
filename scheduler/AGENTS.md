# AGENTS.md — scheduler/

## O que é

Padrão **único** para rodar scripts recorrentes na Makima — todo dia num horário fixo
(fuso São Paulo) ou de X em X tempo. Roda como o container dedicado **`makima-scheduler`**
usando [APScheduler](https://apscheduler.readthedocs.io/) (`BlockingScheduler`).

Substituiu os dois antigos containers de loop (`backup` e `kurisu-sync`, cada um com
`while true; sleep 86400`), que tinham 3 problemas: horário flutuante (reiniciava a cada
redeploy), não escalavam (1 serviço no compose por job) e falhavam em silêncio (foi assim
que o backup ficou meses quebrado — ver `docs/referencia/BACKUP_POSTGRES.md`).

## Como adicionar um job novo (o passo a passo)

1. **Tenha um script chamável** em `scripts/xxx.py` (uma função que faz o trabalho e
   **levanta exceção** se falhar).
2. **Crie um wrapper** em [`jobs.py`](jobs.py) — uma função sem argumentos que chama esse
   script. Se o script não levantar exceção em falha (ex.: retorna um contador de erros),
   cheque o resultado e `raise` você mesmo.
3. **Registre 1 linha** em [`registry.py`](registry.py), na lista `JOBS`:
   ```python
   ScheduledJob("meu_job", run_meu_job, daily_at(9, 30), "descrição curta"),
   ```
   Use `daily_at(hora, minuto)` para horário fixo, `every(hours=..., minutes=...)` para
   intervalo, ou `weekly_at(dia_da_semana, hora, minuto)` para um dia fixo da semana
   (ex.: `weekly_at("sun", 20, 0)` — todo domingo às 20:00). Todos já ficam no fuso de São Paulo.
4. **Redeploy** do container `makima-scheduler` (o build já traz o novo código).

Pronto — o job ganha log em `scheduler_runs` e alerta no Telegram em falha automaticamente.

## Arquivos

| Arquivo | Papel |
|---|---|
| `registry.py` | Lista declarativa `JOBS` + `ScheduledJob` + helpers `daily_at()`/`every()`/`weekly_at()` |
| `jobs.py` | Wrappers sem argumentos que executam os scripts e jobs registrados em `JOBS` |
| `runner.py` | `execute_with_logging(job)`: cronometra, grava `scheduler_runs`, alerta em falha |
| `notify.py` | `send_telegram_alert()` — POST na Bot API do Telegram (melhor esforço), só para **falha de job** (FR-011) |
| `notify_channels.py` | `send_notification()` — push multi-canal (WhatsApp/Telegram/Discord) via os webhooks `--deliver-only` do Hermes, para avisos **voltados ao usuário** (FR-012) |
| `main.py` | Entrypoint: monta o `BlockingScheduler` e agenda os jobs; modos `--run`/`--list` |
| `schema_pg.sql` | Tabela `scheduler_runs` (histórico de execuções) |
| `Dockerfile` | Imagem = base do webapp + `postgresql-client` + `gzip` (o backup precisa de pg_dump) |

## Observabilidade

> **Jobs de alta frequência (`quiet_success=True` em `ScheduledJob`, ex.: `app_reminders`)** só gravam em `scheduler_runs` quando
> **falham** (senão seriam 1440 linhas por dia) e o alerta no Telegram é limitado a **um a cada 30 min por job** (um banco
> fora do ar não gera um alerta por minuto). Execuções com sucesso só aparecem no log em nível `DEBUG`.

Toda execução grava uma linha em **`scheduler_runs`** (`job_name`, `started_at`,
`finished_at`, `status` ∈ {running, success, error}, `error`, `duration_ms`). Em caso de
`error`, o bot manda um alerta no Telegram para `TELEGRAM_ALERT_CHAT_ID`.

Inspecionar as últimas execuções (via Adminer ou psql):
```sql
SELECT job_name, status,
       started_at  AT TIME ZONE 'America/Sao_Paulo' AS inicio_local,
       duration_ms
  FROM scheduler_runs
 ORDER BY id DESC
 LIMIT 20;
```

## Comandos úteis

```bash
# Rodar um job à mão (dentro do container do VPS):
docker exec makima-scheduler python -m scheduler.main --run backup_postgres

# Listar os jobs registrados e seus horários:
docker exec makima-scheduler python -m scheduler.main --list

# Ver o log do agendador (startup lista o próximo disparo de cada job):
docker logs -f makima-scheduler
```

## Gotcha: `job.next_run_time` antes de `scheduler.start()`

O log de startup (`main.py`, resumo "Agendador iniciado com N job(s)") lê
`scheduler.get_jobs()` **antes** de `scheduler.start()`. Com o `BlockingScheduler` ainda
parado, o APScheduler devolve os jobs "pendentes" direto de `_pending_jobs`, sem passar
por `_real_add_job` — em versões `>=3.11`, o objeto `Job` resultante **nem chega a
ganhar o atributo `next_run_time`** (não é `None`; o atributo não existe). Acessá-lo
direto derruba o container com `AttributeError: 'Job' object has no attribute
'next_run_time'` logo no boot (foi um crash loop real de produção, corrigido em
ago/2026 — commit `a381fc8`).

Fix: `getattr(job, "next_run_time", None) or "calculando no start()"` em vez de
`job.next_run_time` direto — funciona independente da versão do APScheduler instalada,
já que não depende do atributo existir.

## Variáveis de ambiente

Além das que cada job já usa (`DATABASE_URL`, `GCP_*`, `GCS_BACKUP_BUCKET`,
`LETTERBOXD_USERNAME`, `TMDB_API_KEY`,
`GMAIL_USERNAME`, `GMAIL_APP_PASSWORD`, `GEMINI_API_KEY`):

| Variável | Para quê |
|---|---|
| `TELEGRAM_BOT_TOKEN` | Token do bot (já existe — o mesmo do coordinator) |
| `TELEGRAM_ALERT_CHAT_ID` | Chat que recebe os alertas de **falha de job** (`notify.py`, FR-011) |
| `HERMES_WEBHOOK_BASE_URL` | Base da app Hermes na rede interna (`http://makima-hermes:8644`) — usada por `notify_channels.send_notification()` |
| `WEBHOOK_SECRET` | Mesmo segredo HMAC cadastrado no Hermes (`hermes/config.yaml` → `platforms.webhook.extra.secret`) — assina os POSTs de notificação |
| `NOTIFY_DEFAULT_CHANNELS` | Canais dos **avisos curtos** (lembretes, alertas) quando o job não passa `channels=[...]`. Padrão `"push"` (app Android) |
| `NOTIFY_LONG_CHANNELS` | Canais dos **textos longos** (digests, relatórios, revisões — jobs que chamam `send_notification(..., long=True)`). Padrão `"discord"`. Texto grande sai em blocos de até 1900 caracteres (limite do Discord é 2000) |
| `HERMES_DATA_DIR` | Pasta do volume do Hermes que o job `backup_hermes_data` empacota (padrão `/hermes_data`, montada `:ro` no scheduler) |
| `VIOLET_WEEKLY_REVIEW_HOUR` / `VIOLET_WEEKLY_REVIEW_MINUTE` | Hora/minuto (America/Sao_Paulo) do job `violet_weekly_review`; padrão 20 e 30, domingo |
| `GCAL_ALERTS_ENABLED` | `true` volta a gravar alertas do Google nos eventos espelhados (tarefas, hábitos, Komi). Padrão `false`: o app avisa por push (`app_reminders`) e o Google tocaria em dobro |
| `FIREBASE_CREDENTIALS_JSON` | **Só para o canal `"push"` (app Android).** Conteúdo (JSON) da chave da conta de serviço do Firebase. Sem ela o canal `push` é pulado com aviso — nada quebra. Ligar o push = criar o projeto Firebase, colar esta env no container do scheduler e acrescentar `push` em `NOTIFY_DEFAULT_CHANNELS` |

## Notificação para o usuário: `send_notification()` vs. `send_telegram_alert()`

Dois caminhos de saída, propositalmente separados (spec 064, User Story 5 — FR-011/FR-012):

- **`notify.send_telegram_alert(job_name, error_text)`** — só para **falha estrutural de
  job** (o próprio runner chama automaticamente). Fixo em Telegram, fala direto com a API
  (nunca passa pelo Hermes) — precisa continuar de pé mesmo se o Hermes cair.
- **`notify_channels.send_notification(message, channels=None)`** — para **avisos voltados
  ao usuário** (lembretes, digests, relatórios). Usa as rotas de webhook `--deliver-only`
  do Hermes (ver `hermes/AGENTS.md` § "Notificações multi-canal") — WhatsApp, Telegram e/ou
  Discord, conforme `NOTIFY_DEFAULT_CHANNELS` (curto → push) ou `NOTIFY_LONG_CHANNELS` (longo → Discord). Todo job novo que precisa avisar o usuário
  deve chamar esta função, não reimplementar o POST direto ao Telegram.

```python
from scheduler.notify_channels import send_notification

if not send_notification("<b>Fez algo</b> que o usuário precisa saber."):
    raise RuntimeError("nenhum canal recebeu a notificação")
```

**Canal `push` (app Android):** não passa pelo Hermes — fala direto com o Firebase Cloud Messaging e entrega nos aparelhos
cadastrados em `push_devices` (`webapp/backend/push_store.py`). `send_notification(msg, channels=["push"], title="Kaguya",
link="makima://kaguya/hoje", agent="kaguya")`: `agent` vira o canal de notificação do Android (silenciar um agente sem
silenciar os outros) e `link` o deep link aberto no toque (`src/lib/deepLink.ts`). Tokens recusados pelo FCM são apagados.
Os outros canais ignoram `title`/`link`/`agent`. Plano: `docs/planos/app_android/etapa-3-push.md`.

**Central de Avisos (spec 078):** `send_notification(..., kind="kaguya_digest", dedup_key=…)` **grava o aviso na central**
(`notifications/store.py`, melhor esforço — nunca impede o envio; `NOTIFY_INBOX=false` desliga) e, com `kind`, os canais
extras passam a vir da tela de Canais (`notifications.prefs.channels_for`): preferência salva > `channels` fixo do tipo >
`NOTIFY_LONG_CHANNELS` / `NOTIFY_DEFAULT_CHANNELS`. `channels=[...]` explícito ainda vence tudo. Texto longo que vai ao push
abre o aviso inteiro (`makima://avisos/<id>`). Com todos os canais desligados, estar gravado na central (agora ou antes, pela mesma `dedup_key`) conta como entregue.
Tipos novos entram em `notifications/kinds.py`. Sem `kind`, nada é gravado (comportamento antigo).

`send_notification` nunca levanta exceção por conta própria (falha de UM canal não afeta
os outros) — devolve `True`/`False` (pelo menos um canal recebeu?) para quem chama decidir
se isso é falha do job. Desde dez/2026: cada canal do Hermes tem **2 tentativas** (3s entre elas)
e, se um deles falhar mesmo assim, sai um **alerta no Telegram** (`send_telegram_alert`, direto,
no máximo um a cada 30 min por canal) — mesmo quando outro canal entregou e o retorno é `True`.
O push fica de fora do alerta (sem aparelho cadastrado ele "falha" todo dia).
`skip_if_sent=True` + `dedup_key` não reenvia pelos canais um aviso que já está na central
(usado pelo `budget_alert`, que só avisa de novo quando a situação do mês muda). Mensagem em HTML simples (`<b>`, `<i>`, `<code>`) — convertida para
markdown leve nos canais que não são Telegram.

## Jobs atuais

| Job | Quando | O que faz |
|---|---|---|
| `backup_postgres` | Todo dia 03:00 | `pg_dump` → Google Cloud Storage (`scripts/backup_postgres.py`) |
| `sync_letterboxd` | A cada 6h | Diário do Letterboxd (RSS) → catálogo da Akane (`scripts/sync_letterboxd.py`) |
| `lucy_digest` | Todo dia 08:00 | Parte mecânica do digest de e-mail (Lucy): classificação Gemini + labels no Gmail (não arquiva) + newsletters na Central + histórico em `lucy_emails` (`scripts/send_lucy_digest.py`). **Não envia o aviso**: quem escreve e envia é o cron `digest-lucy` do Hermes (8h15) |
| ~~`kaguya_digest`~~ | **Removido (spec 088)** | O digest da Kaguya deixou de ser job do scheduler: é só o cron `digest-dia` do Hermes (07:15), que usa `preparar_digest_dia`/`salvar_digest_dia`. O script `send_kaguya_digest.py` e a geração via Gemini foram apagados. O job `digest_outcomes` (03:50) avalia à noite o desfecho das sugestões (`agents/kaguya/digest_memory.py`). |
| `akane_em_cartaz` | Todo dia 10:00 | Aviso "entrou em cartaz" (Akane, spec 086): cruza a watchlist com a programação dos favoritos nos próximos 7 dias e avisa (kind `akane_em_cartaz`) só os filmes novos; `akane_showtime_alerts` evita repetir (`scripts/send_akane_em_cartaz.py`) |
| `weekly_review_reminder` | Todo domingo 20:00 | Lembrete da revisão semanal do GTD (Kaguya) → Telegram, **somente se** nenhuma revisão foi concluída nos últimos 7 dias (`scripts/send_weekly_review_reminder.py`, spec 035) |
| `violet_weekly_review` | Todo domingo 20:30 (`VIOLET_WEEKLY_REVIEW_HOUR`/`_MINUTE`) | Revisão semanal do diário (Violet/Kurisu): lê a semana inteira, os conselhos, a Kaguya e os valores, gera um balanço franco com compromissos e manda a versão curta + link pelo Hermes (`scripts/send_violet_weekly_review.py`, idempotente por semana; spec 076) |
| `violet_future_letters` | Todo dia 08:00 | Carta para o futuro (Violet): um aviso por carta lacrada cuja data chegou (inclui atrasadas), na Central (kind `violet_carta`) e canais, sem título nem texto, com link para a carta. Grava `delivered_at` só se o envio der certo e tenta de novo depois; falha (alerta) só quando alguma carta ficou sem aviso nem na Central (`scripts/send_violet_letters.py`) |
| `recurring_charges` | Todo dia 08:30 | Cobranças recorrentes (Nami): avisa D-3, lança automaticamente assinaturas/contas fixas com `auto_lancar=True` (via `mark_subscription_paid`, atômico) e pergunta "Pagou a luz?" com **Paguei** e **Ainda não** (no dia e 2 dias depois, no máximo 3 por dia; spec 092). O resto do dia vai num resumo só. Usa o valor da conta naquele mês e nunca cobra vencimento anterior ao "Recomeçar de hoje" (`scripts/process_recurring_charges.py`) |
| `nami_weekly_review` | A cada 5 min, envia uma vez por semana (padrão domingo 19h) | "3 pra conferir · R$ X livre na semana", no dia e hora escolhidos em Nami → Avisos; silencioso sem nada a conferir ou a pagar. A reserva no banco (`nami_notice_log`) impede repetir (spec 092) |
| `budget_alert` | Todo dia 09:00 | Alerta de orçamento (Nami): categorias ≥90% do limite ou estouradas no mês corrente → Telegram; silencioso se tudo dentro do limite (`scripts/send_budget_alert.py`, spec 048) |
| `monthly_report` | Todo dia 1º 08:00 | Relatório do fechamento do mês anterior (Nami): top categorias, comparação com o mês anterior a esse, score de saúde financeira (`scripts/send_monthly_report.py`, spec 048) |
| `notifications_purge` | Todo dia 03:30 | Central de Avisos: lembretes lidos há 7 dias vão para o arquivo; arquivados há 180 dias são apagados (`notifications/store.py::purge`) |
| `backup_hermes_data` | Todo dia 03:30 | Backup do volume `hermes_data` (WhatsApp, memória, sessões; sem caches) → `gs://<bucket>/hermes/` (`scripts/backup_hermes_data.py`). Volume montado `:ro` no scheduler. Avisa o Uptime Kuma (`UPTIME_PUSH_BACKUP_HERMES`) ao terminar |
| `history_purge` | Todo dia 03:45 | Higiene: `scheduler_runs` com sucesso > 90 dias (erros > 365) e `lucy_emails` > 365 dias são apagados (`jobs.py::run_history_purge`) |
| `sync_local_rag` | A cada 30 min | RAG local da Kurisu (spec 085): sincroniza `kurisu_notes` + dados dos agentes → `rag_chunks` (pgvector), incremental (só vetoriza o que mudou). Roda em processo (`jobs.py::run_local_rag_sync`); ciclo com erro → `raise` → alerta; `skipped` (outro ciclo rodando) não é erro. Pinga `UPTIME_PUSH_RAG_SYNC` ao concluir |
| `rag_daily_metrics` | Todo dia 00:15 | Agrega as buscas do RAG de ontem em `rag_query_daily`, avisa se o desempenho piorou e apaga o log com mais de 90 dias (`rag_local/metrics.py::rotina_diaria`, spec 085) |
| `rag_weekly_eval` | Domingo 06:00 | Roda as perguntas-ouro do RAG (Recall@5/MRR), grava o resultado e avisa se a qualidade caiu; sem perguntas cadastradas é no-op (`metrics.executar_avaliacao`, spec 085) |
| `notes_git_sync` | A cada 5 min | Espelho Git do Caderno da Kurisu (spec 080): notas ↔ arquivos `.md` do repositório do vault (`agents/kurisu/notes/git_sync.py::run`). Só faz algo depois que o dono conecta na tela do Caderno; `quiet_success` (grava em `scheduler_runs` só se falhar); falha real (token recusado, erro inesperado) → `raise` → alerta. Precisa de `NOTES_GIT_REPO`/`NOTES_GIT_TOKEN` no `.env` do scheduler |
| `gcal_mirror` | A cada 1h | Espelho Calendar Hub → Google Calendar (spec 069): reconcilia as 7 fontes (Nami/Frieren/Violet/Akane/Marin/Mai/Komi) contra seus calendários Google dedicados na janela cheia (±365d) — diff insert/patch/delete via `agents/kaguya/gcal_mirror.py::reconcile_all`. Rede de segurança do gatilho `mark_dirty` (best-effort, disparado nas mutações dos agentes, janela estreita); também faz o backfill inicial. Falha de ≥1 fonte → `raise` → alerta (`scripts/sync_gcal_mirror.py`) |
| `app_reminders` | **A cada minuto** (`quiet_success`) | Lembretes do app por push, sem depender do Google Calendar: tarefas/eventos com hora, hábitos, aniversários da Komi, reuniões do Google e o resumo das 07:30. Reserva cada aviso em `app_reminder_log` (at-most-once) e tenta de novo se o push falhar, dentro de 15 min. Roda **em processo** (não subprocesso). Detalhes: `agents/kaguya/AGENTS.md` § "Lembretes nativos do app" (`scripts/send_app_reminders.py`) |
| `experiment_missed` | Todo dia 00:05 | Fecha como "não fiz" as ocorrências da tarefa do check-in dos experimentos cujo período passou sem conclusão (log `done=false` + ocorrência `skipped`) e gera a próxima; experimento pausado só avança a série (`close_missed_experiment_occurrences(force=True)`). As leituras de experimentos e do Meu Dia rodam o mesmo fechamento de forma preguiçosa se o job falhar |
| `close_past_events` | Todo dia 00:10 | Fecha os eventos da Kaguya (`type='event'`) de dias passados com `complete_task(cascade=True)`, um a um (falha isolada → alerta); nas recorrentes nasce a próxima ocorrência. Não contam como "tarefa feita" (stats/logbook ignoram evento). A 1ª execução fecha o histórico: conferir antes com `--dry-run` (`scripts/close_past_events.py`) |
| `frieren_mal_sync` | A cada 6h (01:30/07:30/13:30/19:30) | Sync delta dos **mangás** com o MyAnimeList (Frieren): pull cria livros (Mangá/HQ, em capítulos) e sessões de ajuste, converge status/nota por timestamp; coexiste com o push best-effort das tools (`agents/frieren/mal_sync.py`). Horário fixo para não colidir com o `marin_mal_sync`, que divide token e cota da API |
| `marin_mal_sync` | A cada 6h | Sync delta com o MyAnimeList (Marin): pull converte progresso novo em sessões de ajuste no diário (nunca sobrescreve o contador direto), converge status/nota por timestamp mais recente conhecido, enriquece automaticamente animes novos; coexiste com o push best-effort disparado pelas mutações locais (`log_watch`/`update_anime_status`/`rate_anime`/`delete_watch_log`/`delete_anime` em `agents/marin/tools.py`) (`agents/marin/mal_sync.py`, spec 053) |
| `mai_metadata_sync` | Todo dia 04:20 | Atualiza no TMDB as séries da Mai em `assistindo` ou sendo reassistidas: datas, episódios e temporadas novas (`agents/mai/refresh.py::refresh_watching`, em processo). Uma série com falha não para as outras; no fim, qualquer erro → `raise` → alerta com o nome da série. Não muda `series.updated_at`, para não invalidar um Desfazer nem reordenar "Continuar". Precisa de `TMDB_API_KEY` |
| ~~`kaguya_due_reminders`~~ | **Desativado — substituído pelo `app_reminders`** | Lembrete pontual de tarefas vencendo (Kaguya) via WhatsApp — implementado e validado em produção, mas **desativado a pedido do usuário** logo em seguida ("não gostei, deixa só pelo Calendar, vamos fazer de outra forma depois"). Código mantido (`scripts/send_kaguya_due_reminders.py`, `tools_tasks.py::list_tasks_due_for_reminder`/`mark_due_reminder_sent`, coluna `tasks.due_reminder_sent_at`) — só removido de `registry.py::JOBS`, não roda mais. Reaproveitar quando o novo desenho for definido |


## Monitor de "silêncio" (Uptime Kuma)
`backup_postgres` e `backup_hermes_data` chamam `scheduler/jobs.py::ping_monitor(env_var)` ao terminar com sucesso, usando a URL de push guardada nas envs `UPTIME_PUSH_BACKUP_POSTGRES` / `UPTIME_PUSH_BACKUP_HERMES` (Push Monitors do Kuma, intervalo 26 h; se o aviso não chegar, o Kuma alerta). Sem a env definida, o ping é ignorado. Falha no ping nunca derruba o job.

## Migração para o Hermes: `MOTOR_<JOB>` (spec 082)

Jobs que passam a ser escritos pelo Hermes usam `agents/motor.py`: `python` (padrão do código, nada muda) | `shadow` (os dois rodam; o do
Hermes sai "(beta)" e não grava estado) | `hermes` (o script em `scripts/send_*.py` não envia; o cron do Hermes assume).
A checagem é feita **dentro do próprio script** (`motor("<job>")`), não no wrapper de `jobs.py`. Já leem a chave: `budget_alert`,
`monthly_report`, `weekly_review_reminder` e `violet_weekly_review`. O `lucy_digest` e o `kaguya_digest` já terminaram a migração (fixo em `hermes`, sem chave). Os outros 18 jobs
(backups, syncs, `app_reminders`, `recurring_charges`, purges…) continuam só em Python: são determinísticos.

## Chaves de motor (spec 082)
Jobs migrando para o Hermes têm `MOTOR_<JOB>` = `python` | `shadow` | `hermes` (`agents/motor.py`; definidas no `docker-compose.yml`, em `mcp` e `scheduler`):
`MOTOR_BUDGET_ALERT`, `MOTOR_MONTHLY_REPORT` (padrão `shadow`), `MOTOR_VIOLET_WEEKLY_REVIEW` (padrão `hermes`) e
`MOTOR_WEEKLY_REVIEW_REMINDER` (padrão `python`). Em `hermes` o script em `scripts/send_*.py` não envia (ou nem roda a IA); o cron do Hermes assume. Ver `hermes/AGENTS.md`.
