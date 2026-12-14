# Hermes "pensante": crons, meta-skills, webhooks e migração do scheduler

## Contexto
A auditoria de 09/12 mostrou que o Hermes ainda opera como roteador de CRUD: 0 jobs em `hermes cron`,
só as 3 rotas de webhook `notify-*` que repassam o texto direto, e 12 skills que cobrem um domínio cada.
Os avisos automáticos vêm de textos fixos ou de chamadas soltas ao Gemini no `scheduler/`.

Decisões do Gustavo nesta sessão:
- **Motor**: `hermes cron` nativo. A spec 082 deixa de usar `/v1/runs` e passa a usar esse motor.
- **Memória**: o cron do Hermes roda com `skip_memory=True` fixo (`cron/scheduler.py:4089`). Ele vai **ler** a memória por um script injetado no prompt, sem nunca gravar.
- **Destino**: a **Central de Avisos do app/webapp** (aba + push), não um chat.
- **Escopo**: itens 4 (crons que pensam), 5 (meta-skills) e 6 (webhooks de infra, banco e leitura), mais a migração de
  `budget_alert`, `monthly_report`, `weekly_review_reminder`, `kaguya_digest`, `violet_weekly_review` e `lucy_digest`.
- **Android/mobile fica para outra entrega**: só o terreno fica pronto (proxy e rotas testáveis por `curl`, contrato documentado).

Fatos do código que moldam o desenho:
- `scheduler/notify_channels.send_notification(kind=…)` grava na central e segue as preferências de canal.
- O `hermes cron create` aceita `--skill`, `--script` (a saída entra no prompt), `--monitor-script` (saída igual =
  o LLM não roda) e `--deliver local`.
- `platform_toolsets.<plataforma>` aceita nomes de servidores MCP como allowlist (`hermes_cli/tools_config.py`).
- A rota de webhook aceita `X-Gitlab-Token` em texto puro, e o Uptime Kuma está na `dokploy-network`. A porta 8644 nunca fica pública.
- O ddgs não lê páginas, então a rota de leitura precisa receber o texto.

Formalizar como **spec 082** (`specs/082-hermes-pensante/` com spec/plan/tasks, no padrão das outras specs), uma fatia por
fase abaixo. Atualizar a linha 082 do `ROADMAP.md` (motor = `hermes cron`; E5 já tem voz).

---

## Fase 0: tasks na Kaguya (antes de codar)
Na lista **"Makima Project"** (`project_id=11`), via MCP da Kaguya (`create_task` com `parent_id`):
- Tarefa-mãe **"Spec 082 — Hermes pensante"**: descrição com o contexto e as decisões acima e um link para `specs/082-hermes-pensante/`.
  - Uma tarefa por fase (0 a 6, mais "Corte da sombra → hermes" e "Documentação").
    - Uma subtarefa por item numerado/linha de tabela da fase. Exemplos: "Tipos novos em kinds.py",
      "Domínio MCP avisos/enviar_aviso", "Endpoint /api/chat/threads + fork", "Cron fechamento-sexta",
      "Migrar budget_alert (monitor-script)", "Proxy /api/hooks", "Rota banco (sem mobile)".
  - Descrição inicial de cada uma: o quê, arquivos e como verificar (tirados deste plano).
- Tarefa à parte "Entrega mobile: MacroDroid banco + share leitura" (fora desta entrega, só registrada).
- **Nunca marcar como concluída**: o Gustavo faz isso. Ao terminar cada subtarefa, só **atualizar a descrição**
  (`update_task`) com um bloco "Feito": o que mudou, arquivos, commit, como testar e pendências manuais.

## Documentação (ao final de cada fase, no mesmo commit)
- `hermes/AGENTS.md`: crons (tabela, script idempotente, memória só leitura e por quê), webhooks (rotas, contratos JSON,
  `curl`, allowlist de toolsets), "Conversar sobre isso" (fork de sessão), meta-skills, modo sombra.
- `mcp_servers/makima/AGENTS.md`: domínio `avisos` e as tools `preparar_*`/`salvar_*`.
- `scheduler/AGENTS.md`: chave `MOTOR_<JOB>`, quais jobs migraram, quais ficam e por quê.
- `notifications/AGENTS.md`: kinds novos e `origem`.
- `webapp/AGENTS.md`: `/api/chat/threads`, `thread_id` no `chat_store`, `/api/hooks`, seletor de aviso no chat.
- AGENTS.md dos agentes afetados (`agents/kaguya`, `agents/journal`, `agents/lucy`, `agents/kurisu`, `agents/nami`) onde houver tool nova.
- `CHANGELOG.md`, `ROADMAP.md` (linha 082) e `specs/082-hermes-pensante/`.
- No fim, atualizar a descrição da tarefa-mãe com o resumo geral e as pendências manuais.

## Fase 1: base comum
1. **Tipos novos** em `notifications/kinds.py`: `makima_semana` (longo), `makima_pendencia`, `infra_alerta`,
   `nami_compra_detectada`, `kurisu_leitura`, `nami_fechamento_mes` (longo, se não existir um equivalente).
2. **Domínio MCP `avisos`** no `makima-mcp` (`agents/avisos/toolset.py`, registrado em `mcp_servers/makima/registry.py → DOMAINS`):
   `enviar_aviso(tipo, titulo, texto, resumo, chave_dedup=None)`. O `tipo` é um enum dos kinds permitidos.
   A tool converte Markdown para o HTML que `send_notification` espera e usa `skip_if_sent=True`.
   Conferir se o `makima-mcp` tem `DATABASE_URL`, `HERMES_WEBHOOK_BASE_URL` e as credenciais do FCM no `docker-compose.yml`.
3. **Chave de motor por job** (`agents/motor.py`): `motor(job) -> "python" | "shadow" | "hermes"`, lida da env
   `MOTOR_<JOB>` (padrão `python`). Ela é usada:
   - pelos wrappers do `scheduler/jobs.py` (em `hermes`, o job Python não roda);
   - pelas tools `salvar_*`/`enviar_aviso` (em `shadow`, não grava estado e marca o título com "(beta)").
4. **`hermes/config.yaml`**:
   - bloco `mcp_servers.avisos`;
   - `webhook: [web, avisos, kurisu]` (allowlist: conteúdo externo nunca alcança a escrita da Nami/Kaguya);
   - `cron` mantém todos os MCPs.
5. **Memória só leitura**: `hermes/scripts/memoria_leitura.py` (semente no git → `/opt/data/scripts/`). Ele imprime
   `USER.md`, `MEMORY.md` e os fatos do `memory_store.db` (abertos com `sqlite3 ?mode=ro`, com limite de tamanho).
   Sem dados, imprime vazio e não falha.
6. **Conversar sobre um aviso** (pedido do Gustavo: poder abrir uma sessão a partir do digest/cron e falar sobre ele). Duas formas:
   - **"Conversar sobre isso"** (botão no leitor de aviso, `webapp/frontend/src/pages/avisos/screens/Inbox.tsx`) abre uma
     **sessão dedicada com o contexto completo da execução**. O Hermes já guarda as sessões do cron
     (`cron_<job_id>_<AAAAmmdd_HHMMSS>`, título com o nome do job) e as do webhook. A API dele tem
     `GET /api/sessions?source=cron`, `POST /api/sessions/{id}/fork` (com `id` escolhido) e `POST /api/sessions/{id}/chat/stream`.
     Fluxo:
     - `enviar_aviso` ganha o argumento `origem` (nome do job/rota) e grava na central.
     - Endpoint novo `POST /api/chat/threads {notification_id}` no `makima-web`. Ele acha a sessão de origem (fonte + título do job,
       a mais recente iniciada antes do `created_at` do aviso) e faz **fork** dela com o id `app-aviso-<id>`. É idempotente:
       clicar de novo reabre a mesma conversa.
     - A conversa continua no fork: ela vê tudo o que o cron leu (resultados das tools, não só o texto final) e, como roda pelo
       `api_server`, **tem memória**. A sessão original do cron fica intacta.
     - Sem sessão de origem (aviso de job Python ou da sombra): cria a sessão `app-aviso-<id>` e põe o corpo do aviso como
       contexto inicial.
     - `chat_store` ganha `thread_id` (nulo = chat do dia), com migração. O `Chat.tsx` ganha o modo conversa
       (`?conversa=aviso-<id>`), com cabeçalho "Sobre: <título>" e um link de volta para o chat do dia.
       O aviso mostra "Continuar conversa" quando a conversa já existe.
   - **Referenciar no chat do dia**: um seletor "aviso" no campo de mensagem do `Chat.tsx` lista os últimos avisos e anexa um como
     chip. O `ChatBody` ganha `about_notification_id`, e o backend põe `[Sobre o aviso #id «título»: corpo]` na frente da mensagem.
     É mais leve, mas só leva o texto do aviso.
   - Conferir na implementação: o formato do título das sessões de cron/webhook (`_set_cron_session_title`) e se as sessões de
     webhook ficam no banco depois do `_end_webhook_session`.
7. Scripts idempotentes versionados `scripts/hermes_crons.sh` e `scripts/hermes_webhooks.sh`: recriam jobs e rotas pelo
   nome e copiam skills/scripts para o volume. Seção nova no `hermes/AGENTS.md`.

## Fase 2: meta-skills (item 5)
`despejo-do-dia` (lista as ações e pede um "sim" antes de gravar em massa), `briefing-encontro` e `tempo-livre`.
Ficam em `hermes/skills/` (frontmatter igual ao de `komi-pessoas`) e no volume. Uma seção "Fluxos compostos" no `hermes/SOUL.md` aponta para elas.

## Fase 3: crons novos (item 4)
Skill `rotinas-makima` (regras: só ler e propor, terminar com `enviar_aviso`, ficar em silêncio se não houver nada relevante).
Todos com `--deliver local --skill rotinas-makima --script memoria_leitura.py`:
| job | quando (SP) | o quê | tipo |
|---|---|---|---|
| `fechamento-sexta` | sex 18h | saldo livre + agenda do fim de semana + pessoas/aniversários + mídia em andamento → plano | `makima_semana` |
| `auditoria-domingo` | dom 19h | Violet + adiadas na Kaguya + gastos → 3 insights; **absorve o lembrete do GTD** | `makima_semana` |
| ~~`caca-pendencias`~~ | — | **Cancelado (09/12/2026):** o digest da Lucy (8h) já traz ação imediata, categorias e prioridade; dois avisos de e-mail seriam repetição |
Conferir antes se o cron respeita o `timezone` do config (senão, horas em UTC).

## Fase 4: migração simples do scheduler (modo sombra)
| job atual | cron Hermes | detalhe |
|---|---|---|
| `budget_alert` | `nami-orcamento` (9h) | `--monitor-script` com a checagem determinística de hoje (`get_budget_status`, ≥90%). Saída igual = o LLM nem roda. O agente explica o ritmo e sugere corte. Kind `nami_budget_alert` |
| `monthly_report` | `fechamento-mes` (dia 1, 8h) | narrativa cruzando `get_spending_summary`/score + metas/hábitos da Kaguya + humor da Violet |
| `weekly_review_reminder` | absorvido pela `auditoria-domingo` | `MOTOR_WEEKLY_REVIEW_REMINDER=hermes` desliga o job antigo depois da sombra |

## Fase 5: os 3 da ex-spec 082 ("Python prepara e grava, Hermes pensa")
Cada um vira um par de tools MCP no domínio de origem, reaproveitando o código atual, mais um cron com skill própria:
- **`kaguya_digest`** (7h): `preparar_digest_dia()` = `build_digest_context` (`agents/kaguya/digest.py:224`);
  `salvar_digest_dia(itens, texto)` = `persist_digest` + aviso `kaguya_digest`. O fluxo de resposta
  (`get_pending_kaguya_digest`/`apply_kaguya_digest_selection`) continua igual. **Em sombra não persiste**, senão
  haveria dois digests pendentes.
- **`violet_weekly_review`** (dom à noite): `preparar_revisao_semanal()` = `_contexto` de `agents/kurisu/weekly_review.py`
  (valores, padrões emocionais); `salvar_revisao_semanal(json)` valida o mesmo formato de `gerar_revisao_semanal`, grava em
  `journal_weekly_reviews` + `marcar_enviada` + aviso com `resumo_chat`. Em sombra, só o aviso "(beta)".
- **`lucy_digest`** (8h): o script continua fazendo o que é determinístico (IMAP, classificação, labels no Gmail,
  `lucy_emails`, newsletters) e, em `hermes`, **só não envia**. O cron `digest-lucy` (8h15) lê os e-mails de ontem por
  `preparar_digest_lucy()` e escreve o digest (kind `lucy_digest`), juntando a caça-pendências da manhã.
Em todos, o Python valida o que o Hermes devolve (campos, tamanhos, ids que existem) antes de gravar.

## Fase 6: webhooks agênticos (item 6)
1. **`infra-alerta`** (interno): Uptime Kuma → `http://makima-hermes:8644/webhooks/infra-alerta` + `X-Gitlab-Token`.
   A skill `alertas-infra` separa ruído de problema real → `enviar_aviso(infra_alerta)`.
2. **Proxy público** `POST /api/hooks/{rota}` no `makima-web`: allowlist `{banco, leitura, github}`, token por rota
   (`HOOK_TOKENS`, comparação em tempo constante), limite de tamanho e de taxa, repasse interno com o segredo da rota.
3. **`banco`** (servidor pronto; o celular fica para a entrega mobile): `{app, titulo, texto}`. O `--script` filtra o app e o
   que não é compra. A skill `compra-detectada` → `enviar_aviso(nami_compra_detectada)` com a proposta, **sem gravar**.
   A confirmação vem pelo "Conversar sobre isso" (fork da sessão do webhook, que já tem o texto da notificação).
4. **`leitura`**: `{titulo, url, texto}` → resumo no Caderno da Kurisu + aviso `kurisu_leitura`. Origem nesta entrega: `curl`/script no PC.
5. **`github`**: falha de `workflow_run` na `master` → mesma skill de infra (aviso `infra_alerta` "CI · <workflow> falhou", uma por workflow por dia).
   Proxy `POST /api/hooks/github` autenticado pela assinatura `X-Hub-Signature-256` (HMAC com `HOOK_SECRET_GITHUB`), corpo até 256 KB;
   `github_filtro.py` descarta sucesso/cancelamento/outra branch/`ping`. `infra-alerta` ganhou `infra_filtro.py` (status numérico do Kuma → CAIU/VOLTOU/TESTE).
   Monitores do Kuma (web, mcp, hermes, Postgres, embed) e reserva por Telegram para Hermes e Postgres: ver `hermes/AGENTS.md`.
Contratos JSON e exemplos de `curl` vão no `hermes/AGENTS.md` § "Webhooks agênticos" para a entrega mobile.

## Ordem e corte
Fases 1 → 2 → 3 → 4 → 5 → 6, um commit por fase (CHANGELOG + docs juntos). As migrações (4 e 5) entram em `shadow`.
Depois de 1–2 semanas comparando na central, uma tarefa curta passa cada `MOTOR_*` para `hermes`. A remoção das
linhas do `JOBS` e dos scripts antigos fica para uma versão seguinte (dá para voltar rápido).
Código Python segue o CLAUDE.md: docstrings Google, comentários em português para iniciante, type hints.

## Verificação
- **1**: testes (`tests/`) de `enviar_aviso` (tipo inválido, dedup, sombra com "(beta)"), `motor()`, `memoria_leitura.py`
  (SQLite temporário, sem escrita: mesmo hash antes e depois) e prefixo do `about_notification_id`. `hermes mcp test avisos`.
  Teste real: o aviso chega na aba e no push. Para um aviso de cron: "Conversar sobre isso" → perguntar "por que você
  sugeriu X?" → a resposta cita dados que o cron leu. O 2º clique reabre a mesma conversa. A sessão `cron_*` original não ganha mensagens.
  Aviso do Python → a conversa abre com o corpo do aviso como contexto. Chip de aviso no chat do dia → a resposta usa o conteúdo.
  Testes do endpoint `threads` (fork idempotente, fallback sem origem, aviso de outro usuário → 404).
- **2**: as 3 skills no volume. Testes por chat ("vou encontrar X amanhã", "2h livres sem gastar", áudio de despejo).
- **3/4/5**: `hermes cron list`. `hermes cron run <nome>` de cada um → aviso na central. Em sombra, o job antigo e o
  "(beta)" saem no mesmo dia, sem segundo digest pendente (`get_pending_kaguya_digest` devolve o do Python).
  O `nami-orcamento` rodado 2× sem mudança → a 2ª execução não chama o LLM. Testes dos `preparar_*`/`salvar_*` (validação recusa JSON ruim).
- **6**: `curl` interno no `infra-alerta`. Monitor de teste pausado no Kuma → aviso. Proxy sem token → 401, com token → aviso.
  Compra simulada (Nubank/iFood) → proposta → "sim" pelo chat → lançamento na Nami. Não-compra → nada.
  Conferir no log da execução que a rota `banco` não tem tools da Nami.

## Desvios do plano e estado final (09/12/2026)
- **`caca-pendencias` cancelado:** o usuário não quer dois avisos de e-mail. O digest da Lucy virou o único, escrito pelo Hermes (`digest-lucy`, 8h15, tool `preparar_digest_lucy`); o script do scheduler segue classificando e etiquetando no Gmail.
- **Sombra por padrão:** `MOTOR_LUCY_DIGEST`, `MOTOR_BUDGET_ALERT`, `MOTOR_MONTHLY_REPORT`, `MOTOR_KAGUYA_DIGEST` e `MOTOR_VIOLET_WEEKLY_REVIEW` valem `shadow` no `docker-compose.yml`; `MOTOR_WEEKLY_REVIEW_REMINDER` vale `python`. O corte é a tarefa #727.
- **Sem duplicar código:** as `salvar_*` reaproveitam `persist_digest`, `gravar_revisao` (extraída de `gerar_revisao_semanal`) e `marcar_enviada`. Em `shadow` nada é gravado.
- **Não feito:** `--monitor-script` no `nami-orcamento` (hoje roda o agente todo dia e fica em silêncio), rota `github`, seletor "anexar aviso" no chat, citações `[N]` na revisão da Violet do Hermes.
- **Verificado em produção:** fork do "Conversar sobre isso", `infra-alerta`, `banco`, `leitura` (nota no Caderno), proxy público por HTTPS, `chat_store`/`gravar_revisao` em Postgres real. **Não verificado:** Kuma real, notificação bancária real, botão no navegador, digest da Kaguya com tarefas, modo `hermes` da Violet.
