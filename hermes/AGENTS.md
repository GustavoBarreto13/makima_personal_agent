# AGENTS.md — hermes/

Arquivos versionados do Hermes Agent (spec 064), **em produção**: o Hermes atende
Telegram, WhatsApp, Discord e o chat do app (imagem `nousresearch/hermes-agent:latest` — o `config.yaml` foi conferido contra a v0.20.0 —, container `makima-hermes`,
app própria no Dokploy via `docker-compose.hermes.yml`). Estes arquivos **são lidos** pelo
bot, por bind mount somente leitura:

| Arquivo do repo | Dentro do container | Observação |
|---|---|---|
| `config.yaml` | `/opt/data/config.yaml` | mount de arquivo (o Hermes só procura em `$HERMES_HOME`) |
| `SOUL.md` | `/opt/data/SOUL.md` | idem |
| `skills/` | *(não é montada)* | só **semente**: as skills vivem no volume, em `/opt/data/skills` (ver "Skills vivem no volume") |

Mudança em qualquer um só vale depois de **recriar** o container (ver "Deploy" abaixo).
O backend (`makima-mcp`, 11 domínios de agente + `avisos` + `rag` + `calendar`) está em `mcp_servers/makima/AGENTS.md`.

> As seções mais abaixo guardam o histórico das etapas E3/E4 (cutover, allowlists, WhatsApp,
> webhooks). O estado atual da configuração está em **"Reforma de dez/2026"**, logo a seguir.

## Reforma de dez/2026 — bot afinado (Fase 1)

Diagnóstico (dez/2026): ~20 mensagens/mês, porque o bot estava quebrado em pontos básicos.
O que foi achado e o que mudou:

| Problema | Correção |
|---|---|
| Skills nunca chegavam ao bot: o re-clone do Dokploy apaga o arquivo montado e o container antigo segue lendo o inode apagado (`stat -c %h` = 0). Container de 19/10 → o `--force-recreate` não estava ativo | Skills no volume (`/opt/data/skills`, ver seção abaixo) + **healthcheck** que fica *unhealthy* quando config/SOUL estão com contagem de links 0. Ação do usuário: conferir o Custom Command (abaixo) |
| `SKILL.md` sem frontmatter (`name`/`description`) → sem gatilho no índice | Frontmatter nas 12 skills; tiradas a seção de personalidade repetida e o rodapé apontando para `agents/*/CLAUDE.md`; contradições corrigidas (canal do digest, conta padrão da Nami, Kurisu "só leitura" × Caderno) |
| SOUL mandava HTML no Telegram (aparecia `<b>` literal) e `*x*` no WhatsApp | Regra única: **Markdown padrão**, o Hermes converte por canal |
| SOUL desatualizado (10 domínios, `legacy`, sem Yato) | Tabela dos 11 domínios + skills, seção "Memória de longo prazo", regra de áudio → áudio, travas em ações destrutivas |
| Bolhas de "ferramenta rodando" e mensagens intermediárias no chat | `display.platforms.<canal>: {tool_progress: off, interim_assistant_messages: false}` |
| "Hoje" errado em sessões longas | `gateway.message_timestamps.enabled: true` (data/hora em cada mensagem) |
| Compressão nunca disparava (50% de uma janela enorme) | `compression.threshold_tokens: 64000`, `proactive_prune_tokens: 40000` |
| Listagem de tools só com nomes (4000 tokens) → um `tool_describe` antes de quase toda ação | `tools.tool_search.listing: on`, `listing_max_tokens: 16000` (decisão do usuário: aumentar a listagem, sem excluir tools); `resources`/`prompts: false` em cada servidor MCP |
| Toolsets nativos inúteis ou concorrentes (browser, delegation, todo, cronjob, image_gen, bfl, computer_use, kanban) | Chats só com `[web, vision, skills, memory, session_search, clarify, tts]` |
| Sem modelo reserva; `gemini-4-hydrogen` sem teste de tool-calling | `fallback_model: gemini-3.6-flash` (`key_env: GEMINI_API_KEY`) |
| `legacy` montado à toa | Removido do `config.yaml` e do `makima-mcp` |

Ligado também (recursos do Hermes que estavam parados):

- **Busca na web** (`web.search_backend: ddgs`, metabuscador sem chave: Bing/Yahoo/Yandex; o backend
  DuckDuckGo puro falha deste IP e às vezes a 1ª consulta volta vazia). Exige o pacote `ddgs` no volume,
  numa pasta ISOLADA (`/opt/data/ddgs-pkgs`) + `PYTHONPATH` no compose — o `pip` não existe na imagem e o
  `lazy-packages` não chega ao processo filho que faz a busca ("No module named 'ddgs'"). Instalação
  (uma vez, com o container de pé; refazer se o volume for perdido):
  ```bash
  docker exec -u hermes makima-hermes sh -c 'uv pip install --quiet --python /opt/hermes/.venv/bin/python3 --target /opt/data/ddgs-pkgs ddgs && cd /opt/data/ddgs-pkgs && for d in $(ls -d */ | tr -d /); do [ -e /opt/hermes/.venv/lib/python3.13/site-packages/$d ] && rm -rf "$d"; done'
  ```
  (a limpeza tira o que o venv já tem, para o `PYTHONPATH` não sombrear nada). `web_extract` (ler uma
  página) não existe com ddgs: só busca.
- **Memória `holographic`** (`memory.provider`): fatos em SQLite no volume (`memory_store.db`), tool
  `fact_store`; convive com `MEMORY.md`/`USER.md`. Coberta pelo backup diário do `hermes_data`. Desde 17/dez/2026 o `USER.md` registra o contexto de TDAH e depressão (regras de tom e de carga); os crons o leem via `memoria_leitura.py`.
- **Aprendizado automático** (`background_review` + `curator`, roteados para `gemini-3.6-flash` em
  `auxiliary.*`): as skills aprendidas vão para `/opt/data/skills` (gravável). Conferir com
  `hermes learning list` / `hermes curator status`. Para não encher o índice com as ~14 categorias de
  skills que vêm com a imagem (apple, mlops, github…): `docker exec makima-hermes hermes skills opt-out --remove -y`
  (ação do usuário, mexe no volume).
- **Voz**: STT `small` (melhor em português) e TTS `edge` com `pt-BR-FranciscaNeural` (o `edge-tts`
  se instala sozinho; por isso `streaming.allow_lazy_installs` fica no padrão).
- **Streaming** da resposta (`streaming.enabled: true`).

Fica de fora de propósito: `gateway.strict` (restringe envio de mídia e poderia barrar o áudio de
resposta), profiles/delegation (decisão: uma Makima só), MoA, geração de imagem, Google Meet.

**Cron do Hermes roda sem memória** (`cron/scheduler.py` usa `skip_memory=True`). Redação original
da Fase 1 mandava as automações com memória pelo `scheduler/` via `/v1/runs`; **isso foi superado
pela spec 082** (seção "Hermes pensante", abaixo): o motor passou a ser o `hermes cron` nativo e a
memória é lida por `hermes/scripts/memoria_leitura.py` (só leitura). Nenhum código do repo chama
`/v1/runs` hoje.

**Chat do app**: sessão `app:<email>:<AAAA-MM-DD>:<id da 1ª mensagem do dia>` — vira a cada dia e depois
de "limpar histórico"; o corpo leva só a mensagem nova (`webapp/backend/routers/chat.py`).

### Skills vivem no volume (decisão de 08/dez/2026)

O Hermes só edita sozinho (aprendizado `background_review` e curadoria) skills que estão em
`/opt/data/skills`; as de `skills.external_dirs` são **somente leitura** para ele
(`tools/skill_manager_tool.py`, `agent/curator.py`). Para ele poder atualizar as skills dos
agentes (12 na época da decisão; hoje 20 em `hermes/skills/`), elas passaram a morar no volume `hermes_data` (coberto pelo backup diário no GCS).

- **`hermes/skills/` no git virou só a SEMENTE** (volume novo ou perdido). Não é mais montada nem
  sincronizada: editar o arquivo no repo **não** altera o bot. Para restaurar/forçar uma versão do repo:
  `docker cp hermes/skills/<nome> makima-hermes:/opt/data/skills/ && docker exec makima-hermes chown -R hermes:hermes /opt/data/skills/<nome>`.
- Mudança que você quer fazer à mão: editar direto no volume (`docker exec -it makima-hermes vi /opt/data/skills/<nome>/SKILL.md`)
  ou pedir à Makima; depois, se quiser manter no git, copie de volta para `hermes/skills/`.
- O Hermes trata essas skills como "criadas pelo agente" (não são da imagem nem do hub): o `background_review`
  pode ajustá-las depois das conversas. O curator só arquiva por inatividade e `curator.stale_after_days`/
  `archive_after_days` estão em 3650 para nunca arquivar uma skill pouco usada; a consolidação segue desligada.
- Conferir o que mudou: `hermes learning list`, `hermes curator status`, ou `diff -r hermes/skills <(docker cp …)`.
- Risco aceito: o Hermes pode piorar uma skill; a semente do git e o backup do volume permitem voltar.

### Pendências manuais (fora do código)

1. Dokploy → app Hermes → Advanced → **Custom Command** salvo como
   `compose -p personal-agent-hermes-agent-uw57ni -f docker-compose.hermes.yml up -d --force-recreate --remove-orphans`
   (sem o `docker` na frente: o Dokploy já acrescenta; e com o `-p`, senão o projeto vira `code` e o
   volume `hermes_data` sai vazio — WhatsApp, memória e sessões "somem") (o container
   de 19/10 prova que não estava valendo). Depois do deploy: `docker inspect -f '{{.State.Health.Status}}' makima-hermes` → `healthy`.
2. **WhatsApp deslogado desde ~19/10** (`whatsapp/bridge.log`: "Logged out"): reparear seguindo
   "Troca self-chat → Separate bot number" abaixo (apagar `whatsapp/session/` e rodar `hermes whatsapp`).
3. ~~Instalar `ddgs`~~ feito em 08/dez (pasta `ddgs-pkgs` + `PYTHONPATH`; vale depois do deploy abaixo). Feito em 08/dez: `/opt/data/skills` (sobra do mount antigo, dono `root`) passou
   para `hermes:hermes` — sem isso o aprendizado não grava skills — e o marcador `/opt/data/.no-bundled-skills`
   foi criado (`hermes skills opt-out`), então as skills da imagem não são copiadas.
4. Validar o tool-calling do `gemini-4-hydrogen` com o roteiro de "Validação de tool-calling em
   produção" (se falhar, trocar `model.model` para `gemini-3.6-flash`).

Conferências pós-deploy: `docker exec makima-hermes ls /opt/data/skills` (as 12 de domínio + as meta-skills/crons/webhooks já copiadas; a semente no git tem 20 pastas);
`hermes prompt-size` (índice de skills > 0, listagem com descrição); `hermes mcp list` sem `legacy`;
`hermes config get display --json`. Nunca rodar `hermes config get mcp_servers…` (imprime o token).

## Hermes pensante (spec 082, dez/2026)

O Hermes deixa de só responder e passa a escrever avisos sozinho (`specs/082-hermes-pensante/`, tarefa #719 da Kaguya).
Estado (09/12/2026): **Fases 1 a 6 feitas e implantadas** (master `11403d7`), com ressalvas: os jobs migrados rodam em modo SOMBRA (`MOTOR_*=shadow`, duas
versões do aviso, a do Hermes com "(beta)"); o corte para `hermes` é a tarefa #727. O que ainda NÃO foi verificado: o digest da Kaguya com tarefas reais, a
gravação da revisão da Violet com Postgres real, a rota `leitura`, e o proxy público (falta `HOOK_TOKENS` no `.env` do `makima-web`). `caca-pendencias` foi
CANCELADO (o aviso de e-mail é um só, o digest da Lucy).

**Jobs do `hermes cron` hoje** (todos criados por `scripts/hermes_crons.sh`, `--deliver local`): `fechamento-sexta` (sex 18h), `auditoria-domingo` (dom 19h),
`digest-lucy` (8h15), `nami-orcamento` (9h), `fechamento-mes` (dia 1, 8h20), `digest-dia` (7h15), `revisao-violet` (dom 20h45). Fuso: `America/Sao_Paulo` (confirmado).
**Modelo dos crons (fixado):** o Hermes recusa rodar job sem modelo fixo quando o modelo global muda ("Skipped to prevent unintended spend"; foi o que parou `digest-dia`, `digest-lucy` e `nami-orcamento` em 18/dez/2026 depois da troca para Claude). Os 7 crons estão fixados em `--provider custom --model gemini-4-hydrogen` (`hermes cron edit <id> --provider … --model …`; ver o id em `hermes cron list`). Quem quiser que um cron siga o Claude troca o pin de propósito (passa a gastar na API da Anthropic). Ao recriar com `hermes_crons.sh`, fixe de novo.
**Skill dos crons — `rotinas-makima`**: regras comuns de todo cron "pensante" (`fechamento-sexta`, `auditoria-domingo`, `nami-orcamento`, `fechamento-mes`, `digest-dia`, `revisao-violet`): rodam sem o usuário na conversa, só **leem e propõem** (nunca gravam nos domínios), terminam com `enviar_aviso` (a única saída: Central de Avisos) e **ficam em silêncio** quando não há nada relevante. Um bloco "memória do usuário" pode vir no prompt, só leitura.
**Skill `yato-viagens`**: domínio de viagens (roteiro, mobilidade, checklist, orçamento), tools `/mcp/yato`; mesmo modelo das demais skills de domínio.
**Rotas de webhook com agente** (criadas por `scripts/hermes_webhooks.sh`): `infra-alerta`, `banco`, `leitura` e `github` (esta última ainda não criada no Hermes; ver "Pendências da ativação").
**Atenção:** um push que mexe em `hermes/` faz o Dokploy reimplantar o container do Hermes (reinicia na hora; jobs e rotas ficam no volume).
**Segredos:** `HOOK_SECRET_<ROTA>` (Hermes e `makima-web`) e `HOOK_TOKENS` (só `makima-web`) vivem no `.env` do Dokploy, nunca no git; o segredo do Uptime Kuma é o da rota `infra-alerta`.

- **Motor = `hermes cron` nativo.** O cron roda com `skip_memory=True` fixo no código do Hermes (`cron/scheduler.py`):
  não vê `USER.md`, `MEMORY.md` nem o `fact_store`. Para os crons conhecerem o usuário SEM poder gravar memória, o job usa
  `--script memoria_leitura.py`: a saída do script entra no prompt. O script (`hermes/scripts/`) abre o banco com
  `mode=ro`. Como `--script` só enxerga `/opt/data/scripts/`, ele é copiado para o volume (`bash scripts/hermes_crons.sh --so-scripts`).
- **Saída única: `enviar_aviso`** (domínio MCP `avisos`, servido pelo `makima-mcp`). Tipos numa lista fechada. O texto é
  Markdown e a tool converte para o HTML da central. `origem` = nome do cron/rota (é assim que o aviso acha a sessão).
  Sem nada relevante a avisar, o cron NÃO chama a tool.
- **Toolset do webhook** (`platform_toolsets.webhook`): `[web, vision, avisos, kurisu_caderno]`. Um nome de servidor MCP na lista
  vira allowlist: conteúdo externo (texto de banco, newsletter, alerta) nunca alcança escrita da Nami/Kaguya/Lucy nem dos
  flashcards. `kurisu_caderno` é o mesmo `/mcp/kurisu` com `tools.include` só do Caderno (o filtro do Hermes vale por
  servidor, não por canal). **Nunca ponha `kurisu` no webhook**; `tests/test_hermes_webhook_toolset.py` falha se uma
  escrita de cards ficar alcançável. Canais sem nome de servidor MCP na lista (chats e `api_server`) enxergam as
  duas entradas.
- **Toolset do cron** (`platform_toolsets.cron`): mesma técnica; lista todos os servidores um a um, com
  `kurisu_caderno` no lugar de `kurisu`. **Servidor MCP novo precisa ser acrescentado aqui.** Um job com
  `enabled_toolsets` próprio e sem nome de servidor voltaria a enxergar todos: não usar.
- **Ligar a escrita de flashcards (nesta ordem):** (1) atualizar o Hermes (deploy recriando o `makima-hermes`);
  (2) conferir `hermes config get platform_toolsets.webhook --json` e `...cron --json` (nenhum pode ter `kurisu`);
  (3) só então pôr `KURISU_CARDS_MCP_WRITE=1` no Environment do `makima-mcp` e reimplantá-lo; (4) reiniciar o
  `makima-hermes` para ele reler as tools. Desligar: tirar a variável e reimplantar o `makima-mcp`.
- **Modo sombra** (`MOTOR_<JOB>`, ver `agents/motor.py`): `python` (padrão) | `shadow` (os dois rodam; o aviso do Hermes vem
  com "(beta)" e não grava estado) | `hermes` (o job Python não roda). Voltar = trocar a variável.
- **Conversar sobre isso**: o botão do aviso abre `#conversar/aviso-<id>` no app. O backend (`webapp/backend/chat_threads.py`)
  faz *fork* da sessão do Hermes que escreveu o aviso (`POST /api/sessions/<origem>/fork` com id `app-aviso-<id>`); o
  `/v1/chat/completions` com `X-Hermes-Session-Id` carrega o histórico copiado. A sessão do cron tem título
  `<nome do job> · <data>`, e é por esse prefixo + o `source_ref` do aviso que a origem é achada. **O fork marca a sessão
  original como `branched`** (mensagens intactas). Sem origem: sessão vazia, e o corpo do aviso vai de contexto na 1ª mensagem.
- **Receita do volume**: `scripts/hermes_crons.sh` (scripts + jobs) e `scripts/hermes_webhooks.sh` (rotas com agente) são
  idempotentes e refazem tudo se o volume for perdido. A busca do id de um job pelo nome (`id_do_job`) **ainda não foi
  validada**: não havia job para observar a saída de `hermes cron list`.

- **Meta-skills cross-domínio (Fase 2)**: `despejo-do-dia` (relato do dia → ações por domínio; lista tudo e só grava depois de um "sim"),
  `briefing-encontro` e `tempo-livre` (só leitura). Sementes em `hermes/skills/`; a seção "Fluxos compostos" do `SOUL.md` aponta
  para elas. Elas só citam tools que existem nos `toolset.py` (conferido), mas os parâmetros exatos de algumas leituras de mídia
  (`list_movies`, `get_watchlist`) não foram revisados: o modelo descobre pelo `tool_describe`. **Não testadas por conversa.**
  Para ativar: `docker cp hermes/skills/<nome> makima-hermes:/opt/data/skills/ && docker exec makima-hermes chown -R hermes:hermes /opt/data/skills/<nome>`
  (as 3 pastas) e recriar o container (o `SOUL.md` é bind mount de arquivo único: ver "Deploy").

- **Digest de e-mail com a inteligência do Hermes (Fase 5, `lucy_digest`)**: o aviso de e-mail é UM só (o `caca-pendencias`
  foi cancelado por isso). O script `scripts/send_lucy_digest.py` (scheduler, 8h) continua fazendo a parte mecânica (Gmail,
  classificação Gemini, labels, `lucy_emails`, newsletters). O cron `digest-lucy` (8h15, skill `digest-lucy`) lê o resultado
  com a tool `preparar_digest_lucy` (domínio `lucy`, só banco) e escreve o aviso com a memória e o contexto (Kaguya/Komi/Nami).
  **Migração concluída (dez/2026):** após 8 dias em sombra o digest do Hermes virou o oficial. O envio antigo em Python e a chave
  `MOTOR_LUCY_DIGEST` foram removidos (`agents/motor.py::JOBS_SO_HERMES` fixa o job em `hermes`, ignorando a variável). A
  classificação e as labels continuam sendo do Gemini (o Hermes não tem tool de escrita no Gmail), então o teto do Gemini
  ainda pode deixar o digest do dia sem dados (foi o que houve em 14/12). Para voltar atrás é preciso reverter o commit.

- **Migração simples em modo sombra (Fase 4)**: `budget_alert` → cron `nami-orcamento` (9h), `monthly_report` → cron `fechamento-mes`
  (dia 1, 8h20) e `weekly_review_reminder` → absorvido pela `auditoria-domingo`. Chaves `MOTOR_BUDGET_ALERT` e `MOTOR_MONTHLY_REPORT`
  (padrão `shadow` no compose, nos serviços mcp e scheduler); `MOTOR_WEEKLY_REVIEW_REMINDER` (padrão `python`, `hermes` desliga o lembrete antigo).
  Os 3 scripts em `scripts/send_*.py` só deixam de enviar quando a chave é `hermes`. **Limite:** o `nami-orcamento` roda o agente todo dia
  (o `--monitor-script` que evitaria o LLM é um TODO no `hermes_crons.sh`).

- **Digest da Kaguya e revisão da Violet (Fase 5, resto)**: mesma premissa da Lucy — um aviso só, escrito pelo Hermes, reaproveitando o código
  existente. Crons `digest-dia` (7h15) e `revisao-violet` (dom 20h45). Tools: `preparar_digest_dia`/`salvar_digest_dia` (domínio `kaguya`,
  `agents/kaguya/digest_hermes.py`) e `preparar_revisao_semanal`/`salvar_revisao_semanal` (domínio `journal`, `agents/kurisu/revisao_hermes.py`).
  Chave `MOTOR_VIOLET_WEEKLY_REVIEW` (o digest da Kaguya é fixo em Hermes desde a spec 088) (`shadow` por padrão no compose). Em `shadow` NADA é gravado (senão haveria dois
  digests pendentes / duas revisões); em `hermes` as tools gravam (`persist_digest`, `gravar_revisao`, antes do aviso) e os scripts antigos não fazem nada.
  `gravar_revisao`/`_metricas` foram extraídas de `gerar_revisao_semanal` e são o único caminho de escrita em `journal_weekly_reviews`.
  **Limites:** a revisão do Hermes não numera citações da base (`sources` vazio); só testado com banco falso (o caminho com Postgres real ficou de fora).

## Webhooks agênticos (spec 082, Fase 6)

Entrada de conteúdo de FORA que o Hermes interpreta e devolve como aviso na Central. **O texto recebido é dado, nunca instrução**: a rota
`webhook` do Hermes só tem as tools `avisos`, `kurisu_caderno` (+ web/vision) (`platform_toolsets.webhook`), sem acesso de escrita à Nami/Kaguya/Lucy.

| rota | quem chama | skill | saída |
|---|---|---|---|
| `infra-alerta` | Uptime Kuma, direto na rede interna (`http://makima-hermes:8644/webhooks/infra-alerta`, cabeçalho `X-Gitlab-Token`) | `alertas-infra` (+ `--script infra_filtro.py`) | aviso `infra_alerta` (ruído é ignorado) |
| `banco` | celular/script, via proxy `POST /api/hooks/banco` | `compra-detectada` (+ `--script banco_filtro.py`) | aviso `nami_compra_detectada` com a PROPOSTA; **não grava**; confirma em "Conversar sobre isso" |
| `leitura` | PC/script, via proxy `POST /api/hooks/leitura` | `leitura-artigo` | nota no Caderno (`criar_nota`, pasta Leituras) + aviso `kurisu_leitura` |
| `github` | GitHub (webhook do repositório, evento `workflow_run`), via proxy `POST /api/hooks/github` | `alertas-infra` (+ `--events workflow_run --script github_filtro.py`) | aviso `infra_alerta` "CI · <workflow> falhou" (uma por workflow por dia) |

**Filtros (rodam antes do agente, sem custo de IA; só biblioteca padrão; com doctest e `tests/test_hermes_filtros_webhook.py`):**
- `infra_filtro.py` traduz o payload do Uptime Kuma 1.23 (`heartbeat.status` é NÚMERO: 0 caiu, 1 voltou, 2 pendente, 3 manutenção) em
  `{monitor, estado: CAIU|VOLTOU|TESTE, mensagem, horario, url, tipo}`; pendente e manutenção são descartados; o botão "Test" do Kuma
  (sem `monitor`/`heartbeat`) vira `TESTE`.
- `github_filtro.py` deixa passar só `workflow_run` com `action=completed`, `conclusion` em `failure`/`timed_out` e `head_branch=master`.
- `banco_filtro.py` (já existia) descarta o que não é banco com valor em reais.

**Monitores do Uptime Kuma (configuração pela tela do Kuma; não fica no git):** notificação "Hermes infra-alerta" (Webhook,
`http://makima-hermes:8644/webhooks/infra-alerta`, JSON, Additional Headers `{"X-Gitlab-Token": "<HOOK_SECRET_INFRA_ALERTA>"}`) e
os monitores `makima-web` (HTTP `https://makima.gusstavo42-vps.cloud/api/healthz`), `makima-mcp` (HTTP `http://makima-mcp:8090/healthz`),
`makima-hermes` (HTTP `http://makima-hermes:8642/health`), Postgres (TCP `personal-agent-makimadb-k3bxg9:5432`) e `makima-embed`
(HTTP `http://makima-embed:8095/healthz`), todos com 2 tentativas antes de avisar. Hermes e Postgres também notificam pelo Telegram do
Kuma, porque se o Hermes cair ele não consegue avisar que caiu. Os 2 monitores push dos backups (`scheduler/jobs.py::ping_monitor`) continuam como estão.

**Proxy público** (`webapp/backend/routers/hooks.py`): falha fechada. Variável `HOOK_TOKENS=banco=<token>,leitura=<token>` no `.env` do `makima-web`
(sem ela tudo dá 404); cabeçalho `X-Hook-Token`; compara em tempo constante; corpo ≤ 32 KB; 30 chamadas/min por rota; o Hermes só é alcançado na rede
interna com `HOOK_SECRET_<ROTA>` (o mesmo valor do `scripts/hermes_webhooks.sh`).
A rota `github` é a exceção: o GitHub não deixa criar cabeçalho próprio, então a credencial é a assinatura `X-Hub-Signature-256` (HMAC-SHA256 do
corpo cru com `HOOK_SECRET_GITHUB`, conferida no proxy e de novo pelo Hermes; sem esse segredo no `.env` a rota dá 404), corpo até 256 KB, e os
cabeçalhos `X-Hub-Signature-256`, `X-GitHub-Event` e `X-GitHub-Delivery` são repassados intactos. Criar o webhook no repositório:
`gh api repos/<dono>/<repo>/hooks -f name=web -F active=true -f 'events[]=workflow_run' -f config[url]=https://<app>/api/hooks/github -f config[content_type]=json -f config[secret]=$HOOK_SECRET_GITHUB`.
Exemplo: `curl -X POST https://<app>/api/hooks/leitura -H "X-Hook-Token: <token>" -H "Content-Type: application/json" -d '{"titulo":"…","url":"…","texto":"…"}'`.
Corpo do `banco`: `{"app":"com.nu.production","titulo":"…","texto":"Compra de R$ 40,00 em IFOOD"}`.
Criar as rotas: `HOOK_SECRET_INFRA_ALERTA=… HOOK_SECRET_BANCO=… HOOK_SECRET_LEITURA=… HOOK_SECRET_GITHUB=… bash scripts/hermes_webhooks.sh` (copia os 3 filtros para o volume).
O app do celular que dispara o `banco` fica para a entrega mobile. **Não testado de ponta a ponta**; o `--script` do `banco` assume que a saída padrão vira o payload.

Pendências da ativação (atualizado em 14/12/2026). **Já feito:** Fase 1, `HOOK_TOKENS`/`HOOK_SECRET_BANCO`/`HOOK_SECRET_LEITURA` no `.env` do `makima-web`, rotas
`infra-alerta`, `banco` e `leitura` testadas (por dentro da rede e, `banco`, pelo proxy público). **Escrito e testado só com testes automáticos (pytest/doctest), AINDA NÃO
no ar:** a rota `github` (proxy com assinatura + `github_filtro.py` + rota no Hermes), o `infra_filtro.py` e a skill `alertas-infra` nova. Para ativar: (1) push na `master`;
(2) gerar `HOOK_SECRET_GITHUB` (`openssl rand -hex 24`) e colar no `.env` do `makima-web` no Dokploy; (3) **gerar um `HOOK_SECRET_INFRA_ALERTA` novo** (o antigo ficou exposto
numa descrição de tarefa) e rodar `bash scripts/hermes_webhooks.sh` com os 4 segredos (os de `banco`/`leitura` iguais aos do `.env`); (4) criar o webhook no repositório do GitHub
(comando acima) e a notificação + os monitores no Uptime Kuma (tarefa #764); (5) copiar a skill `alertas-infra` e a `digest-lucy` para o volume (`docker cp`, ver "Skills vivem no volume");
(6) testar: botão Test do Kuma, queda e volta de um monitor, "Redeliver" de um `workflow_run` com falha. **Não testado de ponta a ponta:** o Kuma real, o `github` real, o `leitura`
só com URL (sem texto) e o dedup do mesmo link. Fora da Fase 6: o celular/MacroDroid (#729 e spec 086), cortar a sombra (#727) e reparear o WhatsApp.

## Desvio do plan.md original: sem `hermes/Dockerfile`

O `plan.md` original previa um `hermes/Dockerfile` próprio. Pesquisa feita durante a
implementação (E1/E2) mostrou que o projeto já publica uma imagem oficial
(`nousresearch/hermes-agent:latest`, também em `ghcr.io/nousresearch/hermes-agent`) que
não precisa de nenhum código deste repo — só dos arquivos de configuração. Por isso o
serviço `hermes` no `docker-compose.yml` usa `image:` diretamente, sem `build:`. Mais
simples e com menos superfície de erro do que reconstruir a imagem oficial (que usa
s6-overlay, um build de SQLite patched, etc. — não vale a pena reimplementar).

Se a versão instalada exigir uma imagem custom no futuro, criar `hermes/Dockerfile`
como `FROM nousresearch/hermes-agent:<tag>` + ajustes mínimos, não do zero.

## Desvio do plan.md original: `docker-compose.hermes.yml` em vez de profile

O plano original gateava o serviço `hermes` atrás de um profile do Docker Compose
(`profiles: ["hermes"]`) dentro do `docker-compose.yml` principal — a ideia era que ele
só subisse com `docker compose --profile hermes up -d hermes`, nunca por acidente junto
com o resto da stack.

Pesquisa feita ao preparar a Etapa E3 mostrou que isso **não funcionaria pelo Dokploy**:
a plataforma só consegue ajustar flags que vêm **depois** de `up` no comando de deploy —
não consegue injetar `--profile hermes`, que precisa vir **antes**
(github.com/Dokploy/dokploy/issues/2327 e #540, ambas abertas/confirmadas). Ou seja, o
gate nunca seria ativável pelo botão de deploy normal do Dokploy.

Fix: o serviço `hermes` virou um arquivo próprio, **`docker-compose.hermes.yml`**, na
raiz do repo (irmão do `docker-compose.yml`, não dentro de `hermes/`). Ele é registrado
como uma **segunda aplicação "Docker Compose" no Dokploy**, dentro do mesmo projeto da
stack principal — start/stop pelos botões nativos do Dokploy, sem depender de profiles.
Continua 100% "deploy só pelo Dokploy": só muda qual botão liga o quê.

## ⚠️ Antes de ativar o serviço `hermes`

Ativar o Hermes com o MESMO `TELEGRAM_BOT_TOKEN` que o bot antigo (`makima`/coordinator)
ainda está usando causa **conflito real** (dois processos disputando `getUpdates` da
mesma API do Telegram). Siga a ordem do runbook abaixo: pare o `makima` (coordinator)
ANTES de subir a app do Hermes com o mesmo token, e tenha o rollback pronto caso algo
falhe.

### Desvio: comentar o serviço em vez de parar a app inteira

`makima`, `mcp`, `web`, `adminer` e `scheduler` vivem no MESMO `docker-compose.yml`, ou
seja, na MESMA aplicação Dokploy — confirmado que o Dokploy **não** tem controle de
start/stop por serviço dentro de uma app Compose, só a app inteira. Parar essa app pra
tirar o `makima` do ar derrubaria o `mcp` (do qual o Hermes depende o tempo todo, não só
durante o cutover) e o `web`/`scheduler`/`adminer` sem necessidade.

Fix: o bloco do serviço `makima` em `docker-compose.yml` fica **comentado** (não
apagado) até a Etapa E7. Redeployar essa app nesse estado recria `mcp`/`web`/
`adminer`/`scheduler` normalmente e não recria o `makima-bot` — mas **não para
sozinho** o container que já está rodando: `docker compose up -d` (o comando padrão do
Dokploy) só gerencia os serviços que estão no arquivo, não remove containers "órfãos" de
serviços que saíram dele (isso só acontece com a flag `--remove-orphans`, que o Dokploy
não adiciona por padrão). Duas formas de resolver isso depois de redeployar com o bloco
comentado:

- Adicionar `--remove-orphans` no comando de deploy dessa app, em Advanced → Custom
  Command do Dokploy (fica permanente, resolve isso e qualquer caso futuro parecido); ou
- Remover o container órfão manualmente uma vez (`docker stop makima-bot` /
  `docker rm makima-bot` via SSH) — não é um "deploy", é limpeza pontual de um container
  que o Dokploy já não gerencia mais depois do redeploy, mas ainda assim só fazer com
  confirmação explícita antes.

**Rollback**: descomentar o bloco `makima` em `docker-compose.yml` e redeployar essa
app de novo.

## Como ativar o Hermes via Dokploy (app separada)

1. No mesmo projeto Dokploy que já hospeda a stack principal (`makima`, `mcp`, `web`,
   `scheduler`), criar uma nova aplicação do tipo **Docker Compose**, apontando para
   este repositório, com o caminho do compose file setado para
   `docker-compose.hermes.yml` (não o `docker-compose.yml` da raiz).
2. Na aba **Environment** dessa nova app, configurar `TELEGRAM_BOT_TOKEN`,
   `GEMINI_API_KEY`, `MAKIMA_MCP_TOKEN`, `TELEGRAM_HERMES_ALLOWED_USER_ID` (e, desde a
   Etapa E4, `DISCORD_BOT_TOKEN` + `DISCORD_HERMES_ALLOWED_USER_ID` — ver seção "Etapa E4"
   abaixo) — reusando as **Shared Variables** do projeto, se já estiverem populadas para
   a stack principal, ou colando os valores direto.
3. **O cutover em si** (ação em tempo real, não automatizável): comentar o serviço
   `makima` em `docker-compose.yml` (ver seção acima) e redeployar a app principal —
   confirmar que o `makima-bot` realmente parou (incl. limpar o órfão se necessário) —
   **só então** iniciar/redeployar a app do Hermes com `TELEGRAM_BOT_TOKEN` configurado.
   Nunca os dois rodando ao mesmo tempo com o mesmo token.
4. Validar seguindo os 4 passos da Etapa E3 em
   `specs/064-hermes-multicanal/quickstart.md` contra o Telegram real.
5. **Rollback**: parar a app do Hermes, descomentar o bloco `makima` em
   `docker-compose.yml` e redeployar a app principal de novo.

### Por que "Deploy" no Dokploy nem sempre reinicia o processo — e o fix

`config.yaml` e `SOUL.md` são bind mounts read-only
(`docker-compose.hermes.yml`) — o CONTEÚDO deles já atualiza sozinho no host assim que o
Dokploy dá `git pull`, sem nenhuma ação manual. (`skills/` **não** é mais montada desde 08/dez/2026:
vive no volume e o repo guarda só a semente — ver "Skills vivem no volume".) O problema é outro: o processo `gateway
run` dentro do container só LÊ esses arquivos (e o `.env` da imagem) uma vez, no boot —
mudança no conteúdo do bind mount só passa a valer depois que o processo reinicia. E
`docker compose up -d` (o que o botão "Deploy" do Dokploy roda por baixo) só recria um
container quando a DEFINIÇÃO do serviço no compose muda (imagem, env, volumes
declarados) — como `docker-compose.hermes.yml` em si quase nunca muda (só o conteúdo dos
arquivos montados muda, não os caminhos), o Compose considera o container "já no estado
desejado" e não o recria. Resultado: cada push em `config.yaml`/`SOUL.md`
exigia `docker restart makima-hermes` manual por SSH depois do deploy.

**Fix permanente**: configurar em Dokploy → app Hermes → **Advanced → Custom Command**
(campo que sobrescreve o comando de deploy) para sempre recriar o container:

```bash
compose -p personal-agent-hermes-agent-uw57ni -f docker-compose.hermes.yml up -d --force-recreate --remove-orphans
```

O campo **não leva `docker`** (o Dokploy prefixa sozinho: `docker docker compose…` dá
`unknown shorthand flag: 'f'`, visto em dez/2026) e **precisa do `-p`** com o nome da app: sem ele
o Compose usa o nome da pasta (`code`) como projeto, cria um volume `code_hermes_data` vazio e esbarra
no `container_name` já em uso. O nome do projeto atual: `docker inspect -f '{{index .Config.Labels "com.docker.compose.project"}}' makima-hermes`.

Diferente do `--profile` (que precisa vir ANTES de `up` e por isso nunca foi injetável
pelo Dokploy — ver seção acima), `--force-recreate` e `--remove-orphans` vêm DEPOIS de
`up`, exatamente o tipo de flag que o Dokploy consegue adicionar. `--remove-orphans`
junto resolve de quebra o container órfão do `makima` comentado (ver "Desvio: comentar o
serviço" acima). Com isso configurado, todo clique em "Deploy" recria o container do
zero — sem SSH manual para o caso comum (mudança em arquivo versionado neste repo).

**O que isso NÃO resolve**: `.env` gravado por comandos interativos dentro do container
(`hermes whatsapp`, wizard de pareamento) vive só no volume `hermes_data`, nunca passa
pelo git/Dokploy — nenhum deploy, automático ou não, sabe que precisa recriar o container
por causa disso. Esse caso é estrutural e continua exigindo `docker restart makima-hermes`
manual por SSH (ou repetir o comando acima manualmente).

## O que está aqui

| Arquivo | Papel | Estático/dinâmico |
|---|---|---|
| `config.yaml` | mcp_servers (11 domínios de agente + `avisos` + calendar), modelo + reserva (Gemini via endpoint OpenAI-compatible), memória, voz, web, canais (telegram/whatsapp/discord/webhook/api_server) | Estático — versionado |
| `SOUL.md` | Persona da Makima, portada de `coordinator/agent.py::_MAKIMA_INSTRUCTION` | Estático — versionado |
| `skills/nami-financas/SKILL.md` | Regras de comportamento do domínio Nami | Semente — vive no volume |
| `skills/kaguya-tarefas/SKILL.md` | Regras de comportamento do domínio Kaguya | Semente — vive no volume |
| `skills/violet-diario/SKILL.md` | Regras de comportamento do domínio Violet (diário) | Semente — vive no volume |
| `skills/frieren-livros/SKILL.md` | Regras de comportamento do domínio Frieren (livros) | Semente — vive no volume |
| `skills/akane-filmes/SKILL.md` | Regras de comportamento do domínio Akane (filmes) | Semente — vive no volume |
| `skills/marin-animes/SKILL.md` | Regras de comportamento do domínio Marin (animes) | Semente — vive no volume |
| `skills/mai-series/SKILL.md` | Regras de comportamento do domínio Mai (séries) | Semente — vive no volume |
| `skills/komi-pessoas/SKILL.md` | Regras de comportamento do domínio Komi (pessoas) | Semente — vive no volume |
| `skills/lucy-email/SKILL.md` | Regras de comportamento do domínio Lucy (email) | Semente — vive no volume |
| `skills/kurisu-conhecimento/SKILL.md` | Regras de comportamento do domínio Kurisu (conhecimento) | Semente — vive no volume |
| `skills/kurisu-caderno/SKILL.md` | Caderno de notas da Kurisu (spec 080): `buscar_notas`, `ler_nota`, `criar_nota`, `anexar_na_nota`, `anexar_na_nota_do_dia` — só acrescenta, nunca substitui nem apaga | Semente — vive no volume |
| `skills/yato-viagens/SKILL.md` | Regras de comportamento do domínio Yato (viagens) | Semente — vive no volume |
| `skills/rotinas-makima/SKILL.md` | Regras comuns dos crons "pensantes" (só leem e propõem; terminam com `enviar_aviso`) — spec 082 | Semente — vive no volume |
| `skills/despejo-do-dia/`, `briefing-encontro/`, `tempo-livre/` | Meta-skills cross-domínio (Fase 2 da spec 082) | Semente — vive no volume |
| `skills/digest-lucy/`, `compra-detectada/`, `leitura-artigo/`, `alertas-infra/` | Skills dos crons e das rotas de webhook com agente (spec 082) | Semente — vive no volume |
| `scripts/*.py` (`memoria_leitura`, `banco_filtro`, `github_filtro`, `infra_filtro`) | Scripts que o Hermes roda antes do agente (memória em leitura para os crons; filtros dos webhooks); precisam ser copiados para `/opt/data/scripts/` (`scripts/hermes_crons.sh --so-scripts`) | Estático — versionado |
| `MEMORY.md`, `USER.md`, `sessions.db`, `platforms/whatsapp/session/` | Memória de longo prazo, sessões, pareamento WhatsApp | **Não existem aqui** — vivem só no volume `hermes_data`, nunca versionados |

## Changelog de ajustes de persona (`SOUL.md`, 14/ago/2026)

Reforço direto no `SOUL.md`, não em `config.yaml` (não existe campo lá para
verbosidade/formatação — só `SOUL.md`/`skills/*.md` controlam isso):

1. **Vazamento de tool call na resposta final** — sintoma relatado pelo usuário batendo
   com o risco já documentado em "Achado principal" abaixo (indireção
   `tool_search`/`tool_call`): o modelo às vezes narra ou vaza a sintaxe da chamada em
   vez de mantê-la interna. Adicionada seção "Nunca vaze detalhes de execução interna"
   com exemplo negativo/positivo explícito.
2. **Formatação por tipo de conteúdo** — nova seção cobrindo valores monetários
   (negrito), listas (bullet), datas (relativo/`dd/mm`, nunca ISO na resposta) e emojis
   (raro, no máximo 1, nunca decorativo).
3. **Tempero por domínio na voz única** — 1 parágrafo no bloco de abertura mostrando como
   o "sabor" de um domínio (ex. Nami dramática/gananciosa) pode colorir o tom da Makima
   sem virar uma segunda persona. Decisão explícita do usuário: continuar com 1 voz só
   (Makima) — subagentes com persona própria (`delegate_task`) seguem fora de escopo,
   seção "4. Superfície de tools" do `research.md`, item Etapa E8.

## Changelog de correções de schema (`config.yaml`)

Ao preparar a Etapa E3, busquei a documentação pública oficial
(hermes-agent.nousresearch.com, consultada em 09/ago/2026) e encontrei 3 divergências
entre o template original e o schema real — corrigidas no `config.yaml` deste diretório:

1. `mcp_servers` era uma **lista** de `{name, url, headers}` — o schema real é um
   **dict chaveado por nome** (`mcp_servers.nami.url`, `mcp_servers.nami.headers`, ...).
2. O campo do identificador do modelo dentro de `model:` era `name:` — o campo real é
   `model:` (nome da chave igual ao do bloco pai, mas aninhado: `model.model`).
3. `telegram`/`whatsapp`/`discord` estavam soltos no top-level — o schema real aninha
   os três sob um wrapper `platforms:` (`platforms.telegram`, `platforms.whatsapp`,
   `platforms.discord`). A nidificação de `whatsapp`/`discord` especificamente é
   inferida por convenção a partir do schema confirmado do `telegram` — não checada
   linha a linha na doc.

**4ª divergência, achada só depois do cutover** (a doc pública não bate com o código
instalado — a própria doc do Hermes admite inconsistência nisso): o campo de allowlist
por canal era `allowed_users:` — o código real (`plugins/platforms/telegram|discord|
whatsapp/adapter.py` dentro do container, lido diretamente em produção) espera
`allow_from:`. `allowed_users:` era ignorado **silenciosamente**, sem erro — só um
WARNING genérico no boot ("No env user allowlists configured"). Consequência real: o
Telegram ficou "✓ configured" (token certo) mas **negando todo mundo**, inclusive o
próprio usuário, até essa correção — nunca abriu acesso indevido, porque o fallback do
Hermes sem allowlist é fail-closed por padrão (comentário explícito no código-fonte:
"Fail-closed: no allowlist means deny by default... must not silently allow everyone",
referência a um fix de bug anterior deles, #24457).

**5ª divergência, achada testando de verdade no Telegram (⚠️ conclusão CORRIGIDA depois —
ver abaixo)**: mesmo com `allow_from:` direto sob `telegram:`, o usuário real foi
bloqueado. Na hora, concluí (errado) que `allow_from:` precisava ficar aninhado sob
`extra:`. Isso não é falso — as duas formas funcionam (`gateway/config.py`,
`_merge_platform_map`, faz o bridge automático do nível de cima pro `.extra` em
runtime) — mas **não era a causa do bloqueio**. Deixei o `config.yaml` com
`platforms.telegram.extra.allow_from` porque é a forma mais explícita, mas a raiz real
do problema era outra (ver "causa raiz" abaixo).

**6ª divergência — investigação longa que terminou em conclusão ERRADA, corrigida depois
de subir o dashboard web (ver seção própria mais abaixo)**. Documentei aqui, por um bom
tempo, que `allow_from`/pairing "continuavam não funcionando" mesmo com config, env var
e pareamento aprovado todos corretos — e cheguei a suspeitar de bug no produto
(`NousResearch/hermes-agent`) ou de uma migração de config nunca aplicada (aviso
"Config version outdated (v0 → v33)"). **Essa suspeita estava errada.**

### Causa raiz real do bloqueio (confirmada)

`plugins/platforms/telegram/adapter.py`, `_is_user_authorized_from_message`:

```python
adapter_allow_from = self.config.extra.get("allow_from")
if adapter_allow_from is not None:
    allowed = _coerce_allow_set(adapter_allow_from)
    authorized = user_id in allowed or "*" in allowed   # ← autoridade ÚNICA
```

Quando `allow_from` **existe** no config (não é `None`), ele é a autoridade **única** —
o código nem chega a olhar `TELEGRAM_ALLOWED_USERS` (env var) nem o resultado do
pareamento. Isso por si só já explica por que testar cada peça isoladamente (o que fiz
exaustivamente, rodando `_platform_gate_env`, `_coerce_allow_set`, etc. direto no
container) sempre dava "certo": elas nunca eram sequer consultadas.

A causa raiz de verdade, achada lendo `hermes config get platforms.telegram --json` em
produção:

```json
{"extra": {"allow_from": ["${TELEGRAM_HERMES_ALLOWED_USER_ID}"]}}
```

**`TELEGRAM_HERMES_ALLOWED_USER_ID` nunca foi cadastrada no Environment da app Hermes no
Dokploy.** Sem a env var, `${TELEGRAM_HERMES_ALLOWED_USER_ID}` não interpola — vira uma
string literal, que não é `None`, então `allow_from` continua sendo a autoridade única,
mas agora contendo um valor que nunca vai bater com nenhum `user_id` real. Resultado:
nega todo mundo, silenciosamente, incluindo o próprio dono do bot — exatamente o sintoma
observado (`[Telegram] Blocked unauthorized user 352608961`), mesmo com
`TELEGRAM_ALLOWED_USERS` certo e pareamento aprovado, porque nenhum dos dois chega a ser
consultado.

Confirmado com um teste direto (a variável setada manualmente no `docker exec`, não no
Dokploy, só pra validar a interpolação):

```bash
docker exec -e TELEGRAM_HERMES_ALLOWED_USER_ID=352608961 makima-hermes \
  hermes config get platforms.telegram --json
# → {"extra": {"allow_from": ["352608961"]}}   ✅
```

**Fix aplicado**: `TELEGRAM_HERMES_ALLOWED_USER_ID=352608961` cadastrada no Environment
real da app Hermes no Dokploy; `GATEWAY_ALLOW_ALL_USERS` removida. Nenhuma mudança de
`config.yaml` foi necessária — o arquivo já estava certo, só faltava a env var que ele
referenciava.

**Lição pra não repetir**: quando um valor `${VAR}` no `config.yaml` não interpola
porque a env var está ausente, o Hermes **não erra nem avisa** — ele segue com a string
literal como se fosse um valor válido. Ao adicionar qualquer `${VAR}` novo em
`config.yaml`, checar com `hermes config get <caminho> --json` que ele virou o valor
esperado, não a string `${...}` — esse é o sintoma silencioso a procurar primeiro da
próxima vez, antes de qualquer investigação de código.

**Workaround antigo, agora desligado**: `GATEWAY_ALLOW_ALL_USERS=true` ficou em produção
por um tempo como bypass de emergência (bypassava toda a lógica de allow_from/pairing/env
var, autorizando qualquer remetente) enquanto a causa raiz acima não tinha sido
encontrada — documentado então como uma lacuna de segurança real (o Hermes mexe em
finanças e email pessoal). Removida assim que `TELEGRAM_HERMES_ALLOWED_USER_ID` foi
cadastrada e o allowlist de verdade confirmado funcionando (ver Verificação pendente).

Também confirmado pela doc oficial: interpolação `${VAR}` funciona diretamente dentro de
qualquer valor do `config.yaml`, inclusive `api_key` — por isso o `config.yaml` agora
seta `api_key: "${GEMINI_API_KEY}"` explicitamente no bloco `model`, em vez de depender
de um pickup implícito via `OPENAI_API_KEY` (que era uma suposição, nunca confirmada).

## Validação de tool-calling em produção (09/ago/2026)

Com a app Hermes deployada no Dokploy (sem `TELEGRAM_BOT_TOKEN` — não conflita com o
`makima` em produção), testei ao vivo via `docker exec makima-hermes hermes chat -q "..."
-Q` (modo não-interativo, sem tocar no Telegram real, só perguntas de leitura pra não
arriscar gravar dado errado no Postgres de produção).

**Conectividade confirmada**: `hermes mcp test nami/kaguya/calendar/legacy` — os 4
domínios `✓ Connected`; Nami descobriu as 60 tools esperadas (mesmo número já verificado
em `mcp_servers/makima/AGENTS.md`). `hermes config get tools` confirma
`tools.terminal.enabled: false` respeitado (o aviso do `hermes doctor` sobre "terminal ✓
available" é só sobre disponibilidade técnica do módulo, não sobre estar habilitado pro
agente — falso alarme).

**Achado principal — o maior risco técnico do plano (research.md) era real**: o Hermes
usa um sistema próprio de "tool_search" com carregamento adiado — de ~166 tools totais,
só 28-31 "core" ficam no schema nativo de function-calling enviado ao modelo; o resto
(todas as nossas tools MCP) fica atrás de uma tool genérica `tool_call(name, arguments)`,
e o modelo precisa consultar (`tool_describe`) ou lembrar o schema exato em vez de ter
validação de schema nativa forçada pela API. Com **`gemini-2.5-flash`**: tools sem
argumento (`list_accounts`) sempre funcionaram; a única tool testada com 2 argumentos
obrigatórios (`perguntar_makima_legado`, a ponte legada) falhou em 3 de 5 tentativas —
1x nem tentou chamar (alucinou resposta), 2x chamou com nome de argumento errado e não
tentou de novo mesmo o erro dizendo exatamente o que corrigir.

**Comparação de modelos** (mesmas perguntas, `-m <modelo>`): `gemini-3.5-flash` foi
**pior** nesse teste — 0 de 3 tentativas chamou a ponte legada, preferindo responder
direto (às vezes com números batendo com uma chamada bem-sucedida anterior, sugerindo uso
da memória persistente do Hermes em vez de reinvocar a tool). **`gemini-3.6-flash`**
(mais novo, GA desde jul/2026) foi **consistentemente melhor**: 2 de 2 chamadas à ponte
legada funcionaram (filmes via Akane, livros via Frieren — ambos com dado real,
prefixados com a persona certa), e um trace verboso confirmou o motivo — antes de chamar
`get_account_balance`, ele **consultou o schema com `tool_describe`** e **resolveu o
nome da conta ("Itaú") via `list_accounts()` primeiro**, exatamente o comportamento
documentado em `skills/nami-financas/SKILL.md` ("use list_accounts() para resolver
nomes"). Resultado real do banco (`saldo_atual: 0.0`) confirmado via trace, não chute.

**Decisão (09/ago; superada depois — hoje `model.model` é `gemini-4-hydrogen` e o `gemini-3.6-flash` virou `fallback_model`, ver "Reforma de dez/2026")**: `hermes/config.yaml` usava `model.model: gemini-3.6-flash`, não
`gemini-2.5-flash` — mais confiável nos testes acima, e evita de quebra a migração
forçada do 2.5-flash, que **desliga em 16/out/2026** (achado à parte da pesquisa —
afeta o projeto inteiro, não só o Hermes; migrar os agentes ADK do `coordinator/` é uma
frente separada, fora do escopo desta spec).

Amostra pequena (n=5 no pior caso) — se depois do cutover real aparecerem falhas
recorrentes de tool-calling mesmo com `gemini-3.6-flash`, os planos B (OpenRouter, Nous
Portal, incl. o próprio modelo "Hermes" da Nous Research — família de LLM diferente do
"Hermes Agent", o gateway) descritos em `specs/064-hermes-multicanal/research.md` são o
próximo passo, não uma reescrita.

## ⚠️ Verificação pendente

1. ~~Confirmar o schema exato de `config.yaml`~~ — **schema de `model`/`mcp_servers`/
   `platforms` confirmado** contra a doc oficial e validado ao vivo (ver acima). Ainda
   pendente: os blocos `tools.terminal` e `profile: default` (não cobertos pela doc
   consultada) e a nidificação de `whatsapp`/`discord` sob `platforms:` (inferida, não
   testada ao vivo ainda — só `telegram`/nenhum canal foi exercitado até agora).
2. ~~Validar cedo o tool-calling do Gemini Flash~~ — **feito, ver acima**. Resultado:
   `gemini-2.5-flash` não é confiável o suficiente para tools com argumentos obrigatórios
   nesta arquitetura; `gemini-3.6-flash` foi. Reavaliar se surgirem falhas recorrentes
   após o cutover real.
3. ~~Gerar um `MAKIMA_MCP_TOKEN` novo~~ — **feito**: gerado e cadastrado no Environment
   do Dokploy (compartilhado por todos os serviços da stack), confirmado funcionando em
   produção (`401` sem token, `200` com token correto, e agora também confirmado
   funcionando de dentro do próprio Hermes via `hermes mcp test`).
4. ~~`allowed_users`/`allow_from`/pairing~~ — **resolvido**: causa raiz era
   `TELEGRAM_HERMES_ALLOWED_USER_ID` ausente do Environment da app Hermes no Dokploy (ver
   "Causa raiz real do bloqueio" acima). chat_id real (`352608961`) descoberto lendo a
   tabela `sessions` do Postgres — `SELECT DISTINCT user_id, COUNT(*), MAX(update_time)
   FROM sessions GROUP BY user_id ORDER BY MAX(update_time) DESC;` — `user_id` é o
   `chat_id` puro, ver `coordinator/AGENTS.md` (método melhor que `getUpdates`: com o
   `makima` fazendo long-polling o tempo todo, `getUpdates` manual sempre volta vazio).
   Fix: variável cadastrada, `GATEWAY_ALLOW_ALL_USERS` removida, confirmado com mensagem
   real no Telegram sem bloqueio.
5. ~~WhatsApp: parear via QR code~~ — **feito e validado**: pareamento original (09/ago)
   foi feito em **modo self-chat**, não no modo "Separate bot number" recomendado pelo
   runbook abaixo — divergência entre o que o runbook instruía e o que de fato ficou em
   produção. **Corrigido em 14/ago/2026**: re-pareado em modo **bot** (`WHATSAPP_MODE=bot`)
   com um número dedicado de verdade. Ver "Troca self-chat → Separate bot number
   (14/ago/2026)" abaixo para o passo a passo e um bug de produção achado no processo.
6. ~~Discord: criar o app/bot~~ — **feito e validado**: bot criado no Developer Portal,
   Message Content Intent ligado, convidado a um servidor via OAuth2,
   `DISCORD_BOT_TOKEN` e `DISCORD_HERMES_ALLOWED_USER_ID` cadastrados no Environment do
   Dokploy. Ponta a ponta: DM real "oi" às 22:43:29, resposta de 22 caracteres enviada às 22:43:38 (log:
   `[Discord] Connected as Hermes Agent#9849` → `inbound message: platform=discord ...
   msg='oi'` → `response ready: platform=discord ... response=22 chars`). Ver seção
   "Etapa E4" abaixo, incluindo o padrão de reconexão encontrado no processo.

Ver `specs/064-hermes-multicanal/quickstart.md` (Etapas E3/E4) para o roteiro completo
de validação manual.

## Etapa E4 — WhatsApp e Discord

Pesquisado lendo o código real dentro do container (mesma abordagem que destravou o
Telegram — a doc pública não é confiável). **Achado principal**: WhatsApp e Discord têm
modelos de autorização **diferentes entre si**, e diferentes do Telegram.

### WhatsApp — conector Baileys (sessão WhatsApp Web)

Sem token declarativo — autenticação é uma sessão pareada por QR code, persistida em
`$HERMES_HOME/whatsapp/session/creds.json` (dentro do volume `hermes_data`, sobrevive a
redeploy). O bridge Node (Baileys) roda dentro do próprio container `makima-hermes` (a
imagem já traz Node/npm); na primeira execução ele se auto-instala (`npm install` do
`scripts/whatsapp-bridge/`), mirrorando pra `$HERMES_HOME/scripts/whatsapp-bridge` se
`/opt/hermes` estiver read-only.

**Mesmo risco de autoridade única do Telegram, confirmado no código-fonte**
(`plugins/platforms/whatsapp/adapter.py`): `config.extra.allow_from`, quando a CHAVE
existe (mesmo vazia), tem precedência sobre `WHATSAPP_ALLOWED_USERS` (env var) — mesmo
comentário do próprio código, "select by key *presence*". **Decisão**: `config.yaml`
deste repo **não declara `extra.allow_from` para o whatsapp de propósito** — evita
repetir o lockout silencioso que aconteceu no Telegram por um `${VAR}` não interpolado.
A allowlist do WhatsApp é definida só pelo wizard interativo (abaixo), que grava
`WHATSAPP_ALLOWED_USERS` direto no `$HERMES_HOME/.env` do volume — nunca precisa de
`${VAR}` no `config.yaml`, então não tem essa classe de bug pra acontecer.

`dm_policy` (padrão `"pairing"`) mantém o fail-closed-com-pareamento mesmo sem allowlist
nenhuma configurada — mesmo comportamento seguro por padrão que o Telegram tinha antes
do `allow_from` entrar em cena.

**Como parear (passo manual, interativo — requer TTY real e a câmera do celular; não dá
pra automatizar por aqui)**:

```bash
ssh <vps>
docker exec -it makima-hermes hermes whatsapp
```

1. Escolher modo **1 — Separate bot number** (recomendado pelo `research.md` desta spec —
   número dedicado, nunca o pessoal do usuário; WhatsApp Business no celular do número
   dedicado, "Aparelhos conectados" funciona igual ao WhatsApp Web comum).
2. Informar o número autorizado a falar com o bot (o número PESSOAL do usuário, formato
   internacional sem símbolos, ex. `5511999999999`) — grava `WHATSAPP_ALLOWED_USERS`.
3. Instala as dependências do bridge (só na primeira vez, alguns minutos).
4. Mostra o QR code em ASCII no terminal — escanear pelo WhatsApp do número DEDICADO
   (Aparelhos conectados → Conectar um aparelho) dentro de ~60s antes de expirar.
5. Confirma "WhatsApp is configured and paired!" e grava `WHATSAPP_ENABLED=true`.

**Depois de parear**: `docker restart makima-hermes` — o wizard roda como um processo
`docker exec` separado do `gateway run` principal (que já estava de pé), e o
`gateway run` só lê `$HERMES_HOME/.env` uma vez, no próprio boot (`gateway/run.py`,
`load_hermes_dotenv`). Sem o restart, o `WHATSAPP_ENABLED`/`WHATSAPP_ALLOWED_USERS`
recém-gravados não são vistos pelo processo já rodando (mesma classe de "config muda,
container não recarrega sozinho" já documentada acima para o `config.yaml`).

**Verificar**: `hermes status` → `WhatsApp ✓ configured`; mandar mensagem de teste do
número autorizado pro número do bot.

### Troca self-chat → Separate bot number (14/ago/2026)

O pareamento original (09/ago) ficou em modo self-chat por engano — só percebido ao
tentar entender por que `hermes status` mostrava "WhatsApp ✓ configured" mas o bot
respondia só a mensagens de si mesmo. Ao conseguir um número dedicado de verdade, a
troca de modo em produção teve dois achados que não estavam documentados em lugar
nenhum (nem aqui, nem em `research.md`/`quickstart.md`):

**1. Não existe comando de "reset"/"unpair"** — rodar `hermes whatsapp` com uma sessão
já pareada só oferece atualizar a allowlist (`Update allowed users? [y/N]`), não muda
de modo. Pra forçar um pareamento do zero (modo incluso), é preciso:
```bash
docker exec makima-hermes rm -f /opt/data/whatsapp/session/creds.json
docker exec makima-hermes sh -c "sed -i '/^WHATSAPP_MODE=/d;/^WHATSAPP_ENABLED=/d;/^WHATSAPP_ALLOWED_USERS=/d' /opt/data/.env"
docker exec -it makima-hermes hermes whatsapp   # agora pergunta o modo de novo
```
Sem apagar `WHATSAPP_MODE`/`WHATSAPP_ENABLED` do `.env`, o wizard trata a sessão como
"já configurada" e nunca oferece a pergunta de modo, mesmo depois de apagar o
`creds.json`.

**2. Bug real: `--mode` da ponte Baileys pode ficar preso no valor antigo mesmo com o
`.env` já corrigido.** `bridge.js:113` lê o modo assim:
```js
const WHATSAPP_MODE = getArg('mode', process.env.WHATSAPP_MODE || 'self-chat');
```
— e o processo Node é lançado pelo gateway com `--mode` como argumento de linha de
comando fixo, não via variável de ambiente herdada (`ps aux` mostra
`bridge.js --port 3000 --session ... --mode self-chat` mesmo com `.env` já dizendo
`WHATSAPP_MODE=bot`). Na prática, depois de re-parear: a ponte caiu duas vezes logo
após o primeiro `docker restart` (`WhatsApp bridge process exited unexpectedly (code
-15)`, visto em `docker logs`), e ao se recuperar sozinha relançou com o `--mode` ainda
antigo — sintoma visível no log dedicado da ponte (`/opt/data/whatsapp/bridge.log`,
separado do `docker logs` principal):
```json
{"event":"ignored","reason":"self_chat_mode_rejects_non_self","chatId":"...@lid","senderId":"...@lid"}
```
Toda mensagem de teste era silenciosamente descartada (sem erro no `docker logs`, sem
resposta no WhatsApp) até um **segundo `docker restart makima-hermes`**, feito só depois
de confirmar que a ponte já estava estável (`curl localhost:3000/health` dentro do
container → `"status":"connected"` sem quedas por alguns minutos). Depois desse segundo
restart, `ps aux` confirmou `--mode bot` e a mensagem de teste funcionou.

**Lição pra próxima vez**: depois de editar `.env` e reiniciar o container, não confiar
só no primeiro `docker restart` se os logs mostrarem qualquer crash da ponte logo depois
— checar `ps aux | grep bridge.js` pra confirmar o `--mode` realmente aplicado antes de
testar mensagem real. Se estiver errado, restart de novo (não precisa reparear).

**`--deliver-chat-id` do webhook `notify-whatsapp` não mudou**: o ID usado
(`154876722024460@lid`) é o LID (linked ID) da própria conta do usuário, atribuído pelo
WhatsApp por conta, não por número de bot — o mesmo ID vale em self-chat e em bot mode.
Confirmado com `hermes webhook test notify-whatsapp` entregando `"status": "delivered"`
sem precisar recriar a rota.

#### ⚠️ Não parear pelo dashboard web — falha estruturalmente neste deploy

A página **Channels** do dashboard tem um fluxo de pareamento por QR code embutido
(mais conveniente à primeira vista — QR aparece no navegador, sem SSH). **Não usar.**

Testado ao vivo: o escaneamento em si funciona (confirmado — sessão real, `creds.json`
com chaves genuínas do Baileys apareceu em `/opt/data/whatsapp/session/`), mas o passo
final de "salvar" retorna `500: Failed to save WhatsApp setup` e a rotina de onboarding
**apaga a sessão recém-pareada** em seguida (`creds.json` sumiu). Causa raiz, lida em
`errors.log` + código-fonte dentro do container: o dashboard tenta persistir
`platforms.whatsapp.enabled: true` **escrevendo direto em `config.yaml`**
(`web_server.py::apply_whatsapp_onboarding` → `_write_platform_enabled("whatsapp", True)`
→ `config.py::write_platform_config_field` → `save_config()` → `atomic_yaml_write()`),
que falha com `OSError: [Errno 30] Read-only file system: '/opt/data/config.yaml'` — o
mesmo bind mount `:ro` que garante que a config fica versionada no git (decisão
deliberada, não um acidente a desfazer). `write_platform_config_field` chama
`save_config()` **incondicionalmente**, sem checar se o valor já era `true` — não dá pra
contornar pré-declarando `enabled: true` no `config.yaml` deste repo.

O mesmo mecanismo (`_write_platform_enabled`) é genérico: usado também no onboarding do
Telegram (`web_server.py:9331`) e num endpoint de toggle por plataforma
(`web_server.py:9499`, cobre qualquer canal, incl. Discord). **Regra geral pra este
deploy**: nunca usar toggles "enable/disable"/wizards de setup de canal pela UI do
dashboard — todos vão falhar com o mesmo 500, e no caso do WhatsApp isso destrói a
sessão pareada. O dashboard continua útil pra **ver** (Logs, Channels em modo leitura,
Config, Sessions, MCP) — só não pra **salvar** mudança de plataforma, mesma ressalva já
documentada pra página Config em geral. O único caminho suportado pra ligar um canal
neste deploy é: CLI (`hermes whatsapp`, grava em `.env`) ou editar `hermes/config.yaml`
no git + deploy (Telegram, Discord).

### Discord — bot via API oficial

Token declarativo (`DISCORD_BOT_TOKEN`), sem CLI de pareamento — a maior parte da
configuração é externa, no Discord Developer Portal (não automatizável, ação do usuário):

1. **discord.com/developers/applications** → New Application → aba **Bot** → criar o
   bot, copiar o token (`DISCORD_BOT_TOKEN`).
2. Nessa mesma aba **Bot** → **Privileged Gateway Intents**: ligar **Message Content
   Intent** (obrigatório — confirmado em `plugins/platforms/discord/adapter.py`,
   `intents.message_content = True` incondicional) e **Server Members Intent** (só
   necessário se for usar allowlist por cargo/role em vez de user ID — opcional pro
   uso pessoal).
3. **OAuth2 → URL Generator**: scope `bot`, permissões mínimas (Send Messages, Read
   Message History) → gerar o link de convite e adicionar o bot num servidor próprio
   (ou usar DM direto com o bot, sem servidor).
4. Descobrir o próprio Discord user ID: no cliente Discord, Configurações → Avançado →
   Modo desenvolvedor (ligar) → clicar com o botão direito no seu nome → "Copiar ID".

**Autorização — modelo DIFERENTE do Telegram/WhatsApp, mais seguro por padrão**:
`plugins/platforms/discord/adapter.py::_is_allowed_user` usa semântica **OR**, não
autoridade única — o pareamento (`hermes pairing approve`) é checado **primeiro e
incondicionalmente**, antes até de olhar `allow_from`/`DISCORD_ALLOWED_USERS`. Ou seja,
mesmo que `${DISCORD_HERMES_ALLOWED_USER_ID}` fique sem interpolar por engano, o
pareamento continua disponível como rede de segurança — não é o mesmo risco de lockout
total do Telegram/WhatsApp. Ainda assim, `config.yaml` já declara
`platforms.discord.extra.allow_from: ["${DISCORD_HERMES_ALLOWED_USER_ID}"]` — cadastrar a
variável no Environment do Dokploy é o caminho normal (evita depender só do pareamento).

**Environment da app Hermes no Dokploy, a adicionar**:

| Variável | Valor |
|---|---|
| `DISCORD_BOT_TOKEN` | token copiado no passo 1 |
| `DISCORD_HERMES_ALLOWED_USER_ID` | seu Discord user ID (passo 4) |

Depois de cadastrar e redeployar: mandar uma DM pro bot ou mencioná-lo num canal do
servidor onde foi convidado. Se `DISCORD_HERMES_ALLOWED_USER_ID` ainda não tiver
propagado, o pareamento intercepta e oferece o fluxo normal (`hermes pairing approve`).

⚠️ **Não clicar no toggle "enable" do Discord na página Channels do dashboard** — mesmo
código (`_write_platform_enabled`) e mesma falha (`500`, `config.yaml` `:ro`) do WhatsApp
acima. Ligar o Discord é só cadastrar as env vars + redeploy, nunca pela UI do dashboard.

**Padrão observado ao validar em produção — conexão trava, restart resolve**: nas
primeiras tentativas (mesmo com token limpo e Message Content Intent confirmadamente
ligado, via captura de tela do próprio Developer Portal) a conexão falhou repetidas vezes
com `discord.errors.PrivilegedIntentsRequired` e/ou ciclos de "Shard ID None session has
been invalidated" → "discord connect timed out after 30s". Nos logs apareceu uma conexão
anterior não fechada (`ERROR asyncio: Unclosed connection ... client_connection:
Connection<ConnectionKey(host='gateway.discord.gg'...)`), sugerindo uma sessão websocket
vazada bloqueando novos handshakes (`IDENTIFY`). `docker restart makima-hermes` limpou o
estado e a primeira tentativa de conexão do processo novo já funcionou de primeira. Se
Discord voltar a travar em reconexão depois de uma mudança de config/token, tentar restart
antes de assumir que é problema de intent ou de token.

**Achado não crítico, sem ação pendente**: o link de convite OAuth2 usado nesta validação
foi gerado sem nenhuma permissão de bot marcada (scope `bot`, mas checkboxes de
"Permissões do bot" todos vazios). Isso não bloqueou o teste porque DM não depende de
permissão de servidor — mas pode faltar "Send Messages"/"Read Message History" se o bot
precisar operar dentro de canais de um servidor de verdade depois. Gerar um novo link com
essas permissões marcadas só quando isso for necessário.

### Resumo do que é automatizável vs. manual

| Parte | Quem faz |
|---|---|
| `config.yaml` (schema, comentários, decisão de não usar `allow_from` no WhatsApp) | já feito neste repo |
| `docker-compose.hermes.yml` (nenhuma mudança extra necessária — token/allowlist são só env vars ou ficam no volume) | já feito neste repo |
| Criar o app/bot no Discord Developer Portal, copiar token, achar o próprio user ID | manual — só o usuário tem a conta Discord |
| Cadastrar `DISCORD_BOT_TOKEN` + `DISCORD_HERMES_ALLOWED_USER_ID` no Environment do Dokploy + redeploy | manual — mesma aba Environment já usada pro Telegram |
| Rodar `hermes whatsapp` e escanear o QR code | manual — precisa de TTY real + câmera do celular, não dá pra automatizar por SSH sem interação em tempo real |
| `docker restart makima-hermes` depois do pareamento do WhatsApp | pode ser feito por qualquer um dos dois, mediante confirmação (ação real, não é deploy) |

## Fuso horário (America/Sao_Paulo)

O container roda com o relógio do sistema em UTC (`/etc/localtime → Etc/UTC`, imagem
oficial não muda isso). Achado em produção em 15/ago/2026: às 23h de Brasília, perguntar
"hoje" ao Hermes já respondia como se fosse o dia seguinte.

Causa raiz (lida direto no código-fonte dentro do container, mesma técnica das outras
seções): `/opt/hermes/agent/system_prompt.py:543` importa `hermes_time.now()`.
`/opt/hermes/hermes_time.py` resolve o fuso nesta ordem: (1) env var `HERMES_TIMEZONE`,
(2) chave `timezone` no `config.yaml`, (3) fallback pro relógio local do servidor (UTC,
daí o bug). `/opt/hermes/gateway/run.py:2265-2268` já faz a ponte `config.yaml → env var`
sozinho no boot — não precisa setar nada no Environment do Dokploy, só declarar no
`config.yaml` (versionado, git):

```yaml
timezone: America/Sao_Paulo
```

Confirmar depois do redeploy: `docker exec makima-hermes hermes config get timezone`
deve devolver `"America/Sao_Paulo"`.

### `timezone:` sozinho NÃO basta — a data congela na criação da sessão (set/2026)

Segundo achado, mais grave que o fuso: em 06/set/2026 o Hermes respondeu "amanhã =
segunda, 10 de agosto" — ~4 semanas de defasagem, com o fuso já correto. Lendo o código:

- `system_prompt.py:551` injeta **só** a linha `Conversation started: {%A, %B %d, %Y}` —
  data, sem hora, e rotulada como "quando a conversa começou".
- `build_system_prompt()` (docstring no mesmo arquivo): *"Called once per session (cached
  on `agent._cached_system_prompt`) and only rebuilt after context compression."* Ou seja,
  essa linha **congela na criação da sessão** — o comentário antigo aqui ("injeta a
  data/hora de agora a cada turno") estava errado.
- `gateway/config.py:485-501` — `SessionResetPolicy.mode` tem **default `"none"`** desde
  jul/2026 (era `"both"`: 4h + ocioso 24h). Sem bloco `session_reset` no `config.yaml`, as
  sessões de canal **nunca reciclam**.
- `hermes sessions list` confirmou: a sessão de Telegram/WhatsApp `20260809_224329_...`
  criada em 09/ago ainda estava ativa em 06/set. Todo cálculo de "hoje/amanhã" do modelo
  partia de 09/ago.

Correção (spec deste repo, set/2026), em `hermes/config.yaml`:

```yaml
session_reset:
  mode: both
  at_hour: 4
  idle_minutes: 720
  notify: true
```

mais a tool **`get_current_datetime`** no domínio kaguya (`agents/kaguya/tools.py` →
`toolset.py`), com regra em `SOUL.md` ("## A data de hoje") e
`skills/kaguya-tarefas/SKILL.md` mandando chamá-la antes de resolver qualquer data
relativa. Conferir depois do redeploy:
`docker exec makima-hermes hermes config get session_reset --json` → `mode: both`;
`hermes mcp test kaguya` deve listar `get_current_datetime`. Sessão velha some sozinha às
4h seguintes (ou o usuário manda `/new` no chat para forçar na hora).

## Notificações multi-canal (spec 064, User Story 5 / FR-011+FR-012)

Kaguya (e os outros jobs do `scheduler/`) não tinham NENHUMA notificação proativa fora do
Telegram — o usuário pediu WhatsApp. Achado central (lendo o binário `hermes` ao vivo,
`docker exec makima-hermes hermes --help`): o Hermes já tem um sistema nativo de webhooks
que resolve isso sem reimplementar nada de envio por canal — só precisava ser LIGADO.

### O mecanismo: `hermes webhook subscribe ... --deliver-only`

Uma rota HTTP (`/webhooks/<nome>`) que, ao receber um POST, entrega o payload direto no
canal configurado — **sem passar pelo LLM** (`--deliver-only`, custo zero, determinístico).
`hermes send --list` confirmou os 3 canais já prontos como alvo de entrega: `telegram`,
`whatsapp`, `discord`.

### Ativação (feito em 14/ago/2026)

1. **Environment da app Hermes no Dokploy** — 3 variáveis novas:
   `WEBHOOK_ENABLED=true`, `WEBHOOK_PORT=8644`, `WEBHOOK_SECRET=<segredo forte>`.
2. **`hermes/config.yaml`** — bloco `platforms.webhook` (`enabled: true`,
   `extra.port`/`extra.secret: "${WEBHOOK_SECRET}"`). **Achado importante**: só a env var
   NÃO bastava — o processo `gateway run` a lê e sobe o listener normalmente (log confirma
   `[webhook] Listening on *:8644`), mas o subcomando `hermes webhook subscribe`/`list`
   olha o `config.yaml` resolvido, não o ambiente do processo em execução — sem o bloco
   declarado lá, o CLI recusa com "Webhook platform is not enabled" mesmo com o listener já
   de pé. Mesma classe de "duas fontes de verdade" já documentada acima para outros canais.
3. Redeploy da app Hermes → confirma com `docker exec makima-hermes hermes webhook list`.
4. Criar as rotas (uma por canal — cada rota tem UM `--deliver` fixo, não dá pra escolher
   o canal no payload). **Dois achados ao criar de verdade, não só ler o `--help`:**
   - **`--secret` não é opcional na prática**: omitido, o CLI **gera um segredo próprio
     por rota** (não herda `WEBHOOK_SECRET` global como o código-fonte de
     `_validate_signature` sugeria — aquele fallback existe, mas o subcomando
     `subscribe` não o usa por padrão). Passar `--secret "$WEBHOOK_SECRET"` explícito em
     TODAS as rotas — um segredo só, igual ao que `scheduler/notify_channels.py` usa.
   - **`--deliver-chat-id` também não é opcional na prática**: sem ele, a entrega falha
     silenciosamente em background com `No chat_id or home channel for <canal>` (só
     aparece em `errors.log`, a chamada HTTP em si responde 200/"delivered" antes disso
     — ou falha antes, dependendo do timing; não confiar no "sucesso" do subscribe/POST
     sem checar `hermes webhook test`). "Home channel" não é resolvido automaticamente
     mesmo havendo 1 único contato por canal — precisa do ID explícito, achado com
     `hermes send --list <canal> --json`.
   ```bash
   WEBHOOK_SECRET="<mesmo valor do Environment do Dokploy>"

   # IDs descobertos com: hermes send --list <canal> --json
   docker exec makima-hermes hermes webhook subscribe notify-whatsapp \
     --prompt '{message}' --deliver whatsapp \
     --deliver-chat-id '154876722024460@lid' --deliver-only --secret "$WEBHOOK_SECRET"
   docker exec makima-hermes hermes webhook subscribe notify-telegram \
     --prompt '{message}' --deliver telegram \
     --deliver-chat-id 352608961 --deliver-only --secret "$WEBHOOK_SECRET"
   docker exec makima-hermes hermes webhook subscribe notify-discord \
     --prompt '{message}' --deliver discord \
     --deliver-chat-id 1536142889971753060 --deliver-only --secret "$WEBHOOK_SECRET"
   ```
   Validar cada rota com `hermes webhook test notify-<canal> --payload '{"message": "..."}'`
   — só confiar na rota depois de ver `"status": "delivered"` **e** a mensagem chegar de
   verdade no canal (as 3 confirmadas em 14/ago/2026).

### Esquema de assinatura (confirmado lendo `gateway/platforms/webhook.py` no container)

Genérico HMAC **V2** (não o V1 legado, sem timestamp — vulnerável a replay):

```
X-Webhook-Timestamp: <unix seconds>
X-Webhook-Signature-V2: hex(HMAC-SHA256(secret, f"{timestamp}.{body}"))
```

Janela de replay: `abs(now - timestamp) <= 300s`, senão rejeita. Payload esperado pelo
template `--prompt '{message}'`: `{"message": "texto..."}` (dot-notation no JSON do body).
Implementado no lado Python em `scheduler/notify_channels.py::_sign`.

### Escopo ativado hoje

> **Atualizado (dez/2026):** o texto abaixo registra a decisão de 14/ago ("só WhatsApp"). O roteamento
> atual está em `scheduler/AGENTS.md`: avisos **curtos** usam `NOTIFY_DEFAULT_CHANNELS` (padrão `push`,
> app Android, direto no Firebase, sem passar pelo Hermes) e textos **longos** (digests, relatórios)
> usam `NOTIFY_LONG_CHANNELS` (padrão `discord`, em blocos de até 1900 caracteres). As 3 rotas
> `notify-*` do Hermes continuam existindo.

Em 14/ago só **WhatsApp** estava no `NOTIFY_DEFAULT_CHANNELS` (decisão do usuário — "liga só WhatsApp
por enquanto"). As 3 rotas já existem no Hermes; ligar Telegram/Discord no futuro é só
mudar a env var `NOTIFY_DEFAULT_CHANNELS` no Environment do `makima-scheduler` — zero
mudança de código ou de config do Hermes. Ver `scheduler/AGENTS.md`.

## Dashboard web

A imagem oficial já traz um dashboard web (React, servido pelo próprio processo
`gateway run` via um serviço s6 chamado `dashboard`, desligado por padrão). Não precisa
de build nem de outro container — só ligar por env var.

**Environment da app Hermes no Dokploy:**

| Variável | Valor |
|---|---|
| `HERMES_DASHBOARD` | `true` |
| `HERMES_DASHBOARD_BASIC_AUTH_USERNAME` | usuário do login |
| `HERMES_DASHBOARD_BASIC_AUTH_PASSWORD` | senha forte — é a **única** barreira num deploy com subdomínio público, ver aviso abaixo |
| `HERMES_DASHBOARD_BASIC_AUTH_SECRET` | 32+ bytes aleatórios — sem isso a sessão de login não sobrevive a um restart do container |
| `HERMES_DASHBOARD_PUBLIC_URL` | `https://hermes.<domínio>` — necessário atrás de reverse proxy pro dashboard montar as URLs certas |

**Acesso** — subdomínio via Traefik/Dokploy (mesmo caminho do `makima-web`, que já roda em
`makima.<domínio>`): registro DNS tipo A `hermes` → IP da VPS **precisa propagar antes**
do deploy, senão o Let's Encrypt falha a validação; depois, Dokploy → app Hermes → aba
**Domains** → Container Port `9119`. `docker-compose.hermes.yml` também publica
`127.0.0.1:9119:9119` como plano B via túnel SSH (`ssh -N -L 9119:127.0.0.1:9119 <vps>` →
`http://127.0.0.1:9119`), útil pra isolar se um problema é do Traefik/cert ou do Hermes.

⚠️ **O que expor publicamente muda**: o dashboard não é só um visualizador de log — as
páginas **Env**, **Config**, **Sessions** e **Chat** mostram variáveis de ambiente, a
config completa e o histórico de conversas, além de dar acesso ao agente. O gate de auth
é fail-closed (sem usuário+senha configurados, o servidor recusa subir em bind não-
loopback), então não tem como expor por acidente sem senha — mas senha fraca aqui
equivale a nenhuma. O próprio código do Hermes documenta o motivo do endurecimento
(jun/2026): dashboards públicos sem auth foram porta de entrada de uma campanha de
persistência via config de MCP.

⚠️ **`config.yaml` é bind mount `:ro`** — a página Config do dashboard mostra a config
real, mas qualquer tentativa de salvar por lá falha (de propósito). Mudança de config
continua sendo: editar `hermes/config.yaml` neste repo + deploy pelo Dokploy.

Páginas mais úteis pra depurar problemas de canal/autorização: **Logs** (agent/errors/
gateway, com filtro por nível e componente — o mesmo conteúdo de `hermes logs`, mas sem
precisar de SSH), **Channels**, **Pairing**, **MCP** (status de conexão dos 13 servidores de `config.yaml`: 12 domínios + `calendar`).


---

## Chat do app (API do gateway)

O app (site e Android) tem uma aba **Conversar** que fala com o Hermes pelo `makima-web`
(`webapp/backend/routers/chat.py`, SSE). O navegador nunca conhece o Hermes: o backend chama
`POST {HERMES_API_URL}/v1/chat/completions` (API compativel com OpenAI, `stream: true`) pela rede
interna `dokploy-network`, com `Authorization: Bearer {HERMES_API_KEY}` e o cabecalho
`X-Hermes-Session-Id: app:<email>:<AAAA-MM-DD>:<id>` (uma sessao por dia, nova ao limpar o historico; a memoria de longo prazo do Hermes e a mesma).

**Confirmado lendo o codigo da imagem (`/opt/hermes/gateway/platforms/api_server.py`, nov/2026):**

- A plataforma `api_server` existe. Chaves em `platforms.api_server.extra`: `host` (padrao `127.0.0.1` —
  precisa ser `0.0.0.0` para o `makima-web` alcancar) e `port` (padrao `8642`). O Bearer vem do segredo
  **`API_SERVER_KEY`** (`.env` do perfil). **Nao use `extra.key: "${VAR}"`**: o gateway usa o texto literal, sem
  expandir, e toda chamada leva 401 (testado em nov/2026).
- `X-Hermes-Session-Id` so e aceito **com `key` configurada** (senao 403) e nao pode ter caracteres de
  controle nem forma de path traversal (`_is_path_unsafe`). Quando enviado, o historico vem do `state.db`
  do Hermes e o corpo da requisicao so precisa da ultima mensagem.
- As ferramentas **nao** vem em `delta.tool_calls`: o stream traz um evento proprio,
  `event: hermes.tool.progress` com `{tool, label, toolCallId, status: running|completed}`
  (ferramentas internas que comecam com `_` ficam de fora). E isso que o `chat.py` le para os cartoes.
- Rotas: `POST /v1/chat/completions`, `POST /v1/responses`, e tambem `/p/{profile}/...`.

### Ativar / reativar (VPS)

1. Uma chave (gerar: `openssl rand -hex 32`) em **dois lugares**, o mesmo valor:
   - **Hermes**: `API_SERVER_KEY` em `/opt/data/.env` do volume (`docker exec makima-hermes sh -c 'echo API_SERVER_KEY=... >> /opt/data/.env'`),
     que sobrevive a deploy do Dokploy (o gateway le esse arquivo no boot, como o `WHATSAPP_*`);
   - **makima-web**: `HERMES_API_KEY` no Environment da app no Dokploy, junto de `HERMES_API_URL=http://makima-hermes:8642`.
     (O `.env` em `/etc/dokploy/compose/<app>/code/` e **regerado a cada deploy** a partir do Dokploy:
     variavel so gravada la some no proximo push.)
2. `hermes/config.yaml` ja traz o bloco `api_server` ativo (sem `key`). `docker restart makima-hermes` e conferir o log:
   `docker logs makima-hermes | grep -i api_server` (aviso de 0.0.0.0 e normal: a porta nao e publicada).
3. Recriar o `makima-web` para ler a variavel nova e testar de dentro dele:
   ```bash
   docker exec makima-web python -c "import httpx,os;r=httpx.post(os.environ['HERMES_API_URL']+'/v1/chat/completions',headers={'Authorization':'Bearer '+os.environ['HERMES_API_KEY']},json={'model':'hermes-agent','messages':[{'role':'user','content':'responda so: ok'}]},timeout=90);print(r.status_code,r.text[:200])"
   ```
4. Abrir `/#conversar` e mandar "lanca 5 no teste": deve aparecer o cartao "Nami · Create transaction".

Sem `HERMES_API_URL` no `makima-web` o chat fica desligado (`GET /api/chat/status` -> `{"enabled": false}`).
