# AGENTS.md — makima_personal_agent

## O que é este repo

**Makima** é o conjunto de agentes especialistas multi-domínio deste repo. Em produção, quem atende Telegram/WhatsApp/Discord é o **Hermes Agent** (`hermes/`), que fala com os agentes via MCP HTTP (`mcp_servers/makima/`) — ver spec 064. O `coordinator/` (Google ADK, bot Telegram próprio) é o caminho legado: continua funcional para rodar localmente/dev e é a origem dos `toolset.py` que o host MCP reaproveita, mas está desligado no VPS (`makima` comentado em `docker-compose.yml`) desde o cutover do Telegram para o Hermes.

O status das fases vive no **`ROADMAP.md`** (fonte única da verdade). O design original — arquitetura, fases iniciais, schemas, custos — está arquivado em `docs/arquivo/PLAN.md` (**documento histórico**: bom para entender o porquê das decisões, não para status). O mapa da pasta de documentação está em `docs/README.md`.

---

## Convenções globais

### Fuso horário — tudo em UTC-3 (America/Sao_Paulo)

O usuário está em **UTC-3**. Qualquer cálculo de data ou hora deve usar o horário local, nunca UTC puro.

**Frontend (TypeScript/React):**
- Nunca usar `new Date().toISOString().slice(0,10)` para obter "hoje" — `toISOString()` retorna UTC e após as 21h local já aponta para o dia seguinte.
- Usar sempre `getFullYear() / getMonth() / getDate()` (partes locais do navegador).
- O helper canônico está em `webapp/frontend/src/pages/violet/dateUtils.ts` → `todayLocalISO()`. Reutilizá-lo em vez de reinventar.

**Backend (Python/PostgreSQL):**
- Timestamps armazenados como `TIMESTAMPTZ` (correto — guarda o instante absoluto).
- Para derivar a **data local** de um timestamp, sempre converter: `created_at AT TIME ZONE 'America/Sao_Paulo'`.
- Nunca usar `CURRENT_DATE`, `datetime.date.today()` ou `NOW()::date` em contexto de UI/relatório — esses retornam a data do servidor (UTC no container). Usar `(NOW() AT TIME ZONE 'America/Sao_Paulo')::date`.
- Em queries de estatísticas que agrupam por hora do dia, usar `EXTRACT(HOUR FROM col AT TIME ZONE 'America/Sao_Paulo')`.

**Histórico:** o bug foi descoberto na Violet (diário) em jun/2026 — bullets escritos após as 21h caíam no dia seguinte porque o frontend usava `toISOString()`. Corrigido em `fix(violet): corrige fuso horário UTC vs UTC-3`. Script de migração dos dados antigos: `scripts/fix_journal_bullet_timezone.py`.

### Documentação e skills compartilhadas entre agentes (`AGENTS.md` + symlinks)

Este repositório é usado em múltiplas ferramentas de agente (Claude Code, Antigravity, Codex, Gemini CLI, Cursor, etc.). Tudo é compartilhado via symlinks relativos — **nunca duplicar arquivos**:

- **Fonte única da verdade = `AGENTS.md`:** na raiz e em todas as subpastas com documentação local (`agents/*`, `agents/kurisu/notes`, `webapp`, `webapp/frontend/src/pages`, `coordinator`, `hermes`, `mcp_servers/makima`, `scheduler`), o arquivo real é sempre **`AGENTS.md`**.
- **Sempre atualizar no `AGENTS.md`:** `CLAUDE.md` e `GEMINI.md` em cada diretório (e `.agents/rules/claude.md` → `../../AGENTS.md`) são **symlinks relativos** apontando para `AGENTS.md`. Editar `AGENTS.md` reflete imediatamente em todas as ferramentas; nunca substituir um symlink por cópia nem criar `CLAUDE.md` avulso.
- **Ao criar doc local em pasta nova:** criar `AGENTS.md` e os symlinks relativos `CLAUDE.md -> AGENTS.md` e `GEMINI.md -> AGENTS.md` no mesmo diretório.
- **Skills compartilhadas:** as skills de frontend/design (`impeccable`, `makima-design-system`, `design-taste-frontend`, `stageshow`, `transitions-dev`, `transitions-polish`) têm origem real em `.claude/skills/<nome>/` e **symlinks relativos de pasta** em `.agents/skills/<nome>` → `../../.claude/skills/<nome>` para descoberta automática em todos os agentes. As 16 skills `speckit-*` seguem separadas por pasta (geradas pelo Spec Kit). Ao adicionar uma nova skill compartilhada, manter a origem em um único lugar e criar symlink na outra pasta.
- **Windows + Git:** manter `git config core.symlinks true` (e Modo Desenvolvedor do Windows ativo). Para criar symlinks sem elevação no Windows, usar `os.symlink` em Python (ou `cmd /c mklink`), pois o `New-Item -ItemType SymbolicLink` do PowerShell 5.1 exige privilégio de administrador mesmo com Modo Desenvolvedor ativo.

---

## Relação com n8n-python-scripts

Os dois repositórios são **independentes**. O `makima_personal_agent` é self-contained: não importa nada do [`n8n-python-scripts`](https://github.com/Gusstavo42/n8n-python-scripts) (local: `C:\Users\gusta\Documents\GitHub\n8n-python-scripts`) em runtime.

O `n8n-python-scripts` serve apenas como **referência**: lá ficam os scripts batch (chamados pelo n8n) cuja lógica de acesso às APIs (Notion, Gmail, etc.) usamos como modelo ao escrever as tools dos agentes aqui. Os IDs e schemas são **copiados, não importados** — o custo dessa independência é manter essas constantes em sincronia manualmente se a fonte mudar.

### Onde vivem os agentes (neste repo)

Cada agente especialista é um pacote local em `agents/`. Cada um tem seu próprio `AGENTS.md`:

| Agente | Domínio | Status | Documentação |
|---|---|---|---|
| `agents/nami/` | Finanças (PostgreSQL) | ✅ Fase 1, 040–048, 071 | `agents/nami/AGENTS.md` |
| `agents/kaguya/` | Tarefas + Agenda (PostgreSQL próprio + Calendar via MCP) + Calendar Hub (019) + Meu Dia (016) + Kanban views (024) + Tiny Experiments (029) + Metas (030) + GTD/revisão semanal (034/035) + Foco gameficado (037/062) + modo férias (065) | ✅ Fases 2, 011–020, 024–026, 029–030, 034–039, 062, 065, 067, 069 · ✅ 075 (Design System em `/tasks` + espaço Trabalho/Pessoal + agenda; integração Komi na spec 077) | `agents/kaguya/AGENTS.md` |
| `agents/kurisu/` | Knowledge base (Vertex AI RAG — corpus ativo) + memória unificada + Tutor de Idiomas (031) + IA da Violet: Conselho do Dia, revisão semanal e leitura emocional (061/076) + **Caderno** (080): notas em Markdown no Postgres, pastas/tags, versões, lixeira, pontes de escrita, anexos GCS e espelho Git — página `/kurisu` | ✅ Fases 027, 031, 061, 076 · ✅ 080 fatias 1–5 (links, `@`/`/`, modelos, nota do dia, pontes Frieren/Akane/Marin/Mai/Komi, `anotar_no_item`, anexos GCS e espelho Git; IA e fechamento nas próximas) · 🔧 028 parcial | `agents/kurisu/AGENTS.md` |
| `agents/frieren/` | Livros (PostgreSQL + Google Books) + favoritos/coração + estatísticas no padrão do DS (073) + unidades (capítulos/volumes) + sync mangás MAL | ✅ Fase 5a, 033, 073 | `agents/frieren/AGENTS.md` |
| `agents/akane/` | Filmes (PostgreSQL + TMDB + Letterboxd) | ✅ Fase 015, 049–051, 063, 072 | `agents/akane/AGENTS.md` |
| `agents/marin/` | Animes (PostgreSQL + Jikan/AniList + MAL OAuth) + favoritos/coração + estatísticas no padrão do DS (074) | ✅ Fase 021, 052–054, 074 | `agents/marin/AGENTS.md` |
| `agents/mai/` | Séries de TV (PostgreSQL + TMDB API v3) | ✅ Fase 022 | `agents/mai/AGENTS.md` |
| `agents/komi/` | Pessoas e contatos (PostgreSQL): três nomes, espaço pessoal/trabalho/ambos, aniversário + lembretes (calendário, não tarefa), Memória com backlinks de todos os agentes + resumo por IA, anotações, interações, mesclar, relações e grupos + **contrato de integração** (`integration.py`) para qualquer agente | ✅ Fase 014 · ✅ 077 (webapp no Design System, arte "Caderno de bilhetes") | `agents/komi/AGENTS.md` |
| `agents/journal/` | Diário (Violet) — sub-agente ADK completo (`violet_agent`, spec 064) + webapp no Design System (076): @Komi, /referências, fontes, Cartas, Não ditos, Emoções, Refletir, força, Avaliação dos Valores | ✅ Fase 003/006/007, 064, 076 | `agents/journal/AGENTS.md` |
| `agents/yato/` | Viagens — roteiro dia a dia + dossiê de mobilidade urbana (protocolo de 7 passos) + matriz economia×conforto + orçamento com lançamento atômico na Nami | ✅ Fase 066 (agente + webapp) | `agents/yato/AGENTS.md` |
| `agents/lucy/` | Email (Gmail) — agente somente leitura (IMAP) + digest matinal agendado + newsletters na Central de Avisos | ✅ Fase 4 / 032 / 078 | `agents/lucy/AGENTS.md` |

### Como o coordinator importa

```python
# coordinator/agent.py
from agents.nami.agent import nami_agent
from agents.kaguya.agent import create_kaguya_agent   # factory (só o McpToolset do Calendar)
from agents.frieren.agent import frieren_agent
from agents.kurisu.agent import kurisu_agent
from agents.akane.agent import akane_agent            # cinemateca de filmes (spec 015)
from agents.marin.agent import marin_agent            # catálogo de animes (spec 021)
from agents.mai.agent import mai_agent                # catálogo de séries de TV (spec 022)
from agents.komi.agent import komi_agent              # identidade de pessoas (spec 014)
from agents.lucy.agent import lucy_agent              # email (Gmail), somente leitura (spec 032)
from agents.journal.agent import violet_agent         # diário pessoal, Auto Memory Doll (spec 064)
from agents.yato.agent import yato_agent               # viagens (spec 066)
```

Imports locais — nada de `PYTHONPATH` apontando para outro repo.

---

## Arquitetura

### Produção (Hermes — spec 064, E1–E6 no ar)

```
Telegram / WhatsApp / Discord (usuário)
    ↓
Hermes Agent  (hermes/ — config.yaml, SOUL.md, skills/)
    ↓  MCP HTTP (bearer token)
mcp_servers/makima/  (host Starlette — um FastMCP por domínio, ver mcp_servers/makima/AGENTS.md)
    ├── /mcp/nami, /mcp/kaguya, /mcp/kurisu, /mcp/frieren, /mcp/akane,
    │   /mcp/marin, /mcp/mai, /mcp/komi, /mcp/lucy, /mcp/journal, /mcp/yato   → TOOLS de agents/<domínio>/toolset.py
    │   /mcp/avisos (enviar_aviso, spec 082) e /mcp/rag (porta externa do RAG local, spec 085)
    └── /mcp/calendar                                              → mcp_servers/calendar (Google Calendar)

scheduler/  (makima-scheduler — jobs agendados)
    ├── lucy_digest           → digest matinal de emails (agents/lucy)
    ├── kaguya_digest         → digest matinal de tarefas/agenda via WhatsApp (agents/kaguya)
    └── notify_channels.py    → envio multi-canal centralizado (Telegram/WhatsApp/Discord)
```

Todos os 11 domínios de agente têm `toolset.py` próprio (`TOOLS: list[Callable]`) — extraído dos
`Agent(tools=[...])` originais, sem duplicar lógica. A ponte legada ADK (`mcp_servers/makima/legacy.py`,
`_LEGACY_DOMAIN_AGENTS`) está vazia desde a Etapa E6: nenhum domínio depende mais dela hoje, o
módulo só segue existindo até a Etapa E7 removê-lo de vez.

### Legado / dev local (`coordinator/`)

```
Telegram (usuário)
    ↓
coordinator/main.py  (python-telegram-bot, sessões por domínio)
    ↓
coordinator/agent.py  (Makima — Agent ADK)
    ├── nami_agent, kaguya_agent, kurisu_agent, frieren_agent, akane_agent,
    │   marin_agent, mai_agent, komi_agent, lucy_agent, violet_agent, yato_agent   → mesmos agentes de agents/*
    └── kaguya_agent também fala Google Calendar via MCP stdio          [mcp_servers/calendar]
```

Continua funcional (útil para rodar localmente sem subir o Hermes), mas o serviço `makima` está
comentado em `docker-compose.yml` — não roda no VPS. Aposentar de vez é a Etapa E7 da spec 064,
ainda não decidida.

**Makima não tem tools próprias** — ela só delega. Toda lógica de acesso a APIs fica nas tools dos agents especialistas em `agents/`.

> `violet_agent` vive no pacote `agents/journal/` (nome do pacote não mudou — só a
> personalidade do `Agent`), consumido tanto pelo coordinator/Hermes quanto pelo webapp
> (`/api/journal/*`, direto de `agents.journal.tools`, sem passar pelo agente). O rename
> `agents/journal → agents/violet` (Parte A do `docs/planos/PLANO_VIOLET_EVERGARDEN.md`)
> segue não executado — decisão deliberada, ver `agents/journal/AGENTS.md`.

Para detalhes do coordinator (infraestrutura, sessões, env vars, parse_mode), ver `coordinator/AGENTS.md`.

---

## Integração cross-agent: Kaguya + Nami

Kaguya possui duas tools especiais em `agents/kaguya/tools.py` que cruzam domínios:

| Tool | O que faz |
|---|---|
| `complete_payment_task` | Completa a tarefa **e** lança a despesa (tools da Nami) na **mesma transação PostgreSQL** — atômico, tudo-ou-nada |
| `create_expense_reminder` | Cria tarefa de lembrete de pagamento no PostgreSQL próprio (sem lançar despesa ainda) |

Makima conhece os fluxos duplos e roteia corretamente:

- Usuário pagou algo com tarefa → Kaguya (`complete_payment_task`)
- Despesa futura com data → Nami (lança) + Kaguya (lembrete)
- Morning briefing → Nami (resumo financeiro) + Kaguya (tarefas do dia)

---

## Integração cross-agent: Komi — contrato de integração (specs 014 → 077)

**Komi** é a dona da identidade canônica de pessoas. **Todo** agente (atual ou futuro) se liga a ela pelo
**contrato único** `agents/komi/integration.py` — nenhum agente faz `INSERT` em `person_links` nem repete a
regra de resolução. Detalhes e o formato do provedor: `agents/komi/AGENTS.md` § "Como integrar um agente".

### Integrar um agente novo (3 passos)

1. **Gravar o vínculo** na mesma transação do item (import lazy — evita ciclo; atômico, tudo-ou-nada):
   ```python
   from agents.komi.integration import link_people, sync_people
   link_people(cur, "meu_tipo", item_id, person_ids)   # ao criar (acrescenta)
   sync_people(cur, "meu_tipo", item_id, person_ids)   # ao editar (substitui o conjunto)
   ```
   `entity_type` é livre (minúsculas/números/`_`); o banco só valida o formato. Idempotente; `entity_id` vira `str`.
2. **Criar `agents/<agente>/komi_provider.py`** com `LINK_TYPES = [{entity_type, agent, label, icon, resolve, …}]` —
   a Komi descobre o arquivo sozinha.
3. **Pronto**: os itens do agente aparecem na **Memória** da pessoa (filtro por agente, briefing, "há quanto tempo"),
   sem mexer na Komi nem na tela dela. Provedor com erro nunca derruba o perfil.

### Agentes já integrados

| Agente | Função | entity_type |
|---|---|---|
| Nami | `create_transaction` / `create_transaction_on_cursor` | `"transaction"` |
| Kaguya | `create_task` (+ "aguardando" via `waiting_person_id`) | `"task"` |
| Frieren | `add_book` | `"book"` |
| Violet | `upsert_bullet` (sincroniza os tokens `@[Nome](komi:id)`) | `"journal_bullet"` |
| Violet | `create_letter` / `update_letter` | `"journal_letter"` |
| Violet | `create_unsaid` / `update_unsaid` ("Não ditos" — a Memória mostra só que existe, sem o texto) | `"journal_unsaid"` |
| Akane | sessões do diário (acompanhantes) | `"movie_diary_entry"` |
| Kurisu | notas do Caderno que citam `@[Nome](komi:id)` (spec 080) | `"kurisu_note"` |

### Regra de resolução (0/1/2+) antes de vincular

Antes de passar `person_ids`, o agente chama `resolve_person(texto)` (ou `find_people(query)`): o **Nome**, o
**Apelido**, o **Nome completo** e as "outras formas" resolvem a mesma pessoa.
- 0 matches → oferecer cadastro (`create_person`)
- 1 match → usar diretamente; confirmar: "encontrei [Nome]"
- 2+ matches → pedir desambiguação; NUNCA vincular sem confirmação

### Aniversários e espaço (Komi ↔ Kaguya)

O aniversário é **campo de toda pessoa** (não é mais tarefa): aparece no calendário da Kaguya como evento da
fonte `komi`, com lembrete, e no digest matinal. `people.context` (`personal`/`work`/`both`) é o que a Kaguya
usa para separar pessoas de Trabalho e Pessoal (`agents/kaguya/people_space.py` → `people_for_space`).

---

## Estrutura de arquivos

```
makima_personal_agent/
├── coordinator/
│   ├── main.py          # Telegram bot loop + sessões (ADK)
│   ├── agent.py         # Makima (Agent ADK) + create_makima(sub_agents=...) — spec 064
│   ├── runner_utils.py  # consumo de eventos do Runner ADK, reaproveitado pela ponte legada — spec 064
│   ├── Dockerfile
│   └── AGENTS.md        # infraestrutura, env vars, sessões, MCP Calendar, notas técnicas
├── agents/
│   ├── __init__.py
│   ├── nami/            # agente de finanças — Fase 1 ✅
│   │   ├── __init__.py
│   │   ├── tools.py     # tools de acesso ao PostgreSQL
│   │   ├── toolset.py   # TOOLS: list[Callable] — reaproveitado por mcp_servers/makima — spec 064
│   │   ├── tools_plan.py  # plano do mês ("livre pra gastar") + a pagar — spec 071
│   │   ├── tools_stats.py # retrospectiva no contrato StatsPayload do DS — spec 071
│   │   ├── agent.py     # nami_agent
│   │   ├── schema_pg.sql # schema das tabelas PostgreSQL
│   │   └── AGENTS.md    # tools, categorias, formatação, personalidade
│   ├── kaguya/          # agente de tarefas + agenda — Fases 2, 011–020, 024–026, 029–030 ✅
│   │   ├── __init__.py
│   │   ├── toolset.py          # TOOLS: list[Callable] — reaproveitado por mcp_servers/makima — spec 064
│   │   ├── schema_tasks_pg.sql # schema do sistema de tarefas (spec 011+) + calendar_prefs
│   │   ├── task_state.py       # motor PURO: tipo da coluna do Kanban + flow_state + regra "cobrável" (Homolog/Blocked/Backlog, GTD aguardando/algum dia não cobram)
│   │   ├── tools_tasks.py      # camada de lógica: CRUD de tarefas/subtarefas, posições + Meu Dia
│   │   ├── tools_projects.py   # camada de lógica: listas, grupos, colunas (Kanban)
│   │   ├── tools_tags.py       # tags N:N — fatia 013
│   │   ├── tools_filters.py    # smart-lists (filtros salvos via DSL) — fatia 013
│   │   ├── tools_calendar.py   # consultas por intervalo + ocorrências recorrentes — fatia 013
│   │   ├── tools_habits.py     # hábitos + check-ins — fatia 014
│   │   ├── tools_kanban_views.py # views configuráveis do Kanban — spec 024
│   │   ├── tools_experiments.py  # Tiny Experiments (CRUD + log + pausa + revisão) — spec 029
│   │   ├── tools_goals.py      # Metas (áreas, marcos, vínculos, progresso) — spec 030
│   │   ├── recurrence.py       # motor PURO de recorrência (RRULE) — fatia 012
│   │   ├── habit_strength.py   # motor PURO da "força" do hábito (EMA) — fatia 014
│   │   ├── capacity.py         # motor PURO (sem banco): compute_capacity() + compute_free_time() (dois tempos livres) — fatia 016 + spec 075
│   │   ├── tz.py               # "hoje"/"agora" em America/Sao_Paulo (fonte única) — spec 075
│   │   ├── reminder_engine.py  # motor PURO dos lembretes do app (push): quando e o quê avisar — tarefas, hábitos, Komi, Google, resumo 07:30
│   │   ├── reminder_sources.py # leitura das 5 fontes de lembretes (banco, Komi, Google) com falha isolada por fonte
│   │   ├── tools_schedule.py   # agenda de trabalho: expediente, almoço, acordar/dormir, exceções por dia — spec 075
│   │   ├── tools_dependencies.py # "só começa depois de…" (anti-ciclo) — spec 075
│   │   ├── tools_bulk.py       # edição em massa com Desfazer (snapshot) — spec 075
│   │   ├── tools_logbook.py    # concluídas (logbook) e lixeira detalhada — spec 075
│   │   ├── tools_templates.py  # duplicar e templates de tarefa/lista — spec 075
│   │   ├── tools_stats.py      # StatsPayload + planejamento (webapp) — spec 075
│   │   ├── planning_stats.py   # motor PURO dos achados de planejamento — spec 075
│   │   ├── people_space.py     # pessoas por espaço Trabalho/Pessoal: fachada de integration.people_for_space — spec 075/077
│   │   ├── experiment_adherence.py # motor PURO de aderência dos experimentos — spec 029
│   │   ├── goal_progress.py    # motor PURO de progresso das metas — spec 030
│   │   ├── tools_focus.py      # sessões de foco (start/finish/cancel/stats/heatmap/achievements) — spec 037 + 062
│   │   ├── focus_stats.py      # motor PURO de estatísticas de foco (dia/hora/desfecho/streak/ranking) — spec 037 + 062
│   │   ├── focus_achievements.py # motor PURO: catálogo fixo de conquistas de foco — spec 062
│   │   ├── digest_hermes.py    # digest matinal escrito pelo Hermes: `preparar_digest_dia`/`salvar_digest_dia`, respeita `MOTOR_KAGUYA_DIGEST` — spec 082
│   │   ├── focus_habit_provider.py # fonte automática "Foco (Kaguya)" p/ habit_source_providers — spec 062
│   │   ├── birthdays.py        # ponte: create_task(type=birthday) grava o aniversário na Komi, NÃO cria tarefa — spec 077
│   │   ├── gcal.py             # cliente Google Calendar (read all / write main) — fatia 019
│   │   ├── gcal_sync.py        # espelho best-effort de tarefas → GCal "Kaguya — Tarefas" — fatia 019
│   │   ├── gcal_mirror.py      # espelho best-effort: Calendar Hub → 7 calendários Google dedicados (id determinístico + diff) — spec 069
│   │   ├── calendar_prefs.py   # CRUD da tabela calendar_prefs — fatia 019
│   │   ├── calendar_hub.py     # agregador fan-out: register/list_sources/aggregate — fatia 019
│   │   ├── tools.py            # fachada: re-exporta a lógica + cross-agent (Nami) + Calendar Hub
│   │   ├── agent.py     # create_kaguya_agent() — factory (só o McpToolset do Calendar)
│   │   └── AGENTS.md    # camada de lógica, tools, Calendar Hub, gcal_sync, personalidade
│   ├── kurisu/          # agente de knowledge base — Fase 027 ✅ (corpus ativo) + 028 🔧 parcial + 031/061 ✅
│   │   ├── __init__.py
│   │   ├── agent.py     # kurisu_agent — singleton
│   │   ├── tools.py     # buscar_na_base() — busca no corpus Vertex AI RAG
│   │   ├── recency.py   # ponderação por recência dos resultados
│   │   ├── tutor.py     # Tutor de Idiomas (spec 031) — análise de escrita via Gemini
│   │   ├── counsel.py   # Conselho do Dia (specs 061/076) — RAG amplo, 7 dias de histórico, texto longo com citações
│   │   ├── counsel_chat.py # conversa sobre o Conselho do Dia — responder e a Violet responde (RAG curto, citações) + journal_counsel_messages
│   │   ├── weekly_review.py   # Revisão semanal do diário (spec 076) — job de domingo → Hermes
│   │   ├── emotion_analysis.py # leitura emocional da Violet + distorções cognitivas (spec 076)
│   │   ├── violet_ai.py       # Gemini, RAG amplo, citações honestas e o tom da Violet (spec 076)
│   │   ├── violet_context.py  # contexto lido antes de aconselhar: diário, conselhos, Kaguya, sinais, valores (spec 076)
│   │   ├── person_summary.py  # resumo por IA da Memória de uma pessoa (Komi), com fontes numeradas e cache — spec 077
│   │   ├── komi_tools.py      # `summarize_person_memory` como tool do domínio komi (só no host MCP) — spec 077
│   │   ├── revisao_hermes.py  # revisão semanal escrita pelo Hermes (`preparar_`/`salvar_revisao_semanal`, chave `MOTOR_VIOLET_WEEKLY_REVIEW`) — spec 082
│   │   ├── violet_tools.py    # tools da Violet que dependem da Kurisu, para o Hermes (spec 076)
│   │   ├── item_note_tools.py # `anotar_no_item`: o Hermes acrescenta texto à nota do Caderno de um livro/filme/anime/série/pessoa (spec 080) — só no host MCP
│   │   ├── caderno_tools.py   # tools do Caderno para o Hermes: `buscar_notas`, `ler_nota`, `criar_nota`, `anexar_na_nota`, `anexar_na_nota_do_dia` (spec 080 fatia 6) — só no host MCP, só acrescentam
│   │   ├── models.py          # VIOLET_MODEL — modelo único da IA da Violet (spec 076) + KURISU_MODEL (IA do Caderno, spec 080)
│   │   ├── memory/      # memória unificada (spec 028): exporters.py, render.py, store.py, sync.py
│   │   ├── komi_provider.py # provedor da Komi: notas do Caderno na Memória da pessoa (`kurisu_note`) — spec 080
│   │   │   # notes/templates.py também guarda `TECH_SEED` (modelos técnicos: ADR, Runbook, Snippet, TIL, Doc SQL, Post-mortem, Desenho, Nota de código), semeados uma vez por `_seed_group` em `tools_links.py`
│   │   ├── notes/       # Caderno (spec 080): schema_pg.sql/schema.py, paths.py + mdparse.py + rules.py + templates.py (motores PUROS), links.py (índice de links), tools.py (CRUD, pastas, lixeira, versões, busca), tools_links.py (backlinks, menções, nota do dia, modelos), tools_stats.py (estatísticas no `StatsPayload` + grafo de notas), sections.py (PURO: seções, sessões, citações e **cartões** `[!marcacoes]`/`[!sessoes]`/`[!anotacoes]`/`[!interacoes]` das notas de item — fatia 7) + entities.py (vínculo nota ↔ item de agente, sync nos dois sentidos, `write_section`) + session_sync.py (regra de sessões compartilhada pelas pontes) + attachments.py (anexos: imagem/PDF no GCS, dedup por sha256, `KURISU_ATTACHMENTS_BUCKET`) + git_sync.py/merge3.py (espelho Git com o vault do Obsidian pela API do GitHub; merge de 3 vias por linha, motor puro; job `notes_git_sync`) — AGENTS.md próprio
│   │   └── AGENTS.md    # arquitetura RAG, setup Vertex AI, checklist de ativação, Tutor, Conselho do Dia
│   ├── frieren/         # agente de livros — Fase 5a ✅
│   │   ├── __init__.py
│   │   ├── tools.py     # PostgreSQL + Google Books API
│   │   ├── notes_bridge.py # ponte com o Caderno da Kurisu: resenha/sessões/marcações ↔ nota `Livros/<Título>.md` (spec 080 fatia 3)
│   │   ├── tools_stats.py # StatsPayload e blocos do Início (spec 073, só webapp) — páginas/capítulos/volumes separados
│   │   ├── mal_sync.py  # sync de mangás com o MyAnimeList: pull (mangalist → livros/sessões de ajuste) + push best-effort (reusa o OAuth da Marin)
│   │   ├── units.py     # motor PURO: unidades (páginas/capítulos/volumes) e formatos (físico/ebook/audiobook/mangá) — espelhado em frontend lib/units.ts
│   │   ├── agent.py     # frieren_agent
│   │   ├── schema_pg.sql # schema das tabelas PostgreSQL
│   │   └── AGENTS.md    # tools, schema PostgreSQL, menu interativo, personalidade
│   ├── komi/            # agente de pessoas e contatos — Fase 014 ✅ + 077 (webapp no DS)
│   │   ├── __init__.py
│   │   ├── tools.py          # PostgreSQL (people, aliases, dates, links) + nomes + aniversário + busca/smart-match + hub
│   │   ├── integration.py    # CONTRATO para qualquer agente: link_people/sync_people, resolve_person, menções, Memória, mesclagem — spec 077
│   │   ├── naming.py         # motor PURO: norm, espaço, validação de aniversário, idade, próximo aniversário, today_sp — spec 077
│   │   ├── schema.py         # ensure_schema(): schema idempotente sob demanda (lock consultivo) — spec 077
│   │   ├── rows.py           # valor(): leitura de linha agnóstica ao tipo de cursor — spec 077
│   │   ├── tools_notes.py / tools_interactions.py / tools_categories.py / tools_relations.py  # anotações (IA sugere), contatos, relacionamentos configuráveis, relações/grupos — spec 077
│   │   ├── tools_merge.py + duplicates.py  # mesclar (prévia, sem desfazer) e sugestão de duplicatas — spec 077
│   │   ├── briefing.py       # "antes de falar com ela" — blocos isolados — spec 077
│   │   ├── notes_bridge.py   # ponte com o Caderno da Kurisu: anotações ativas ↔ lista em `## Anotações` de `Pessoas/<Nome>.md` (spec 080 fatia 3c)
│   │   ├── summaries.py      # cache do resumo de IA (person_memory_summaries) — spec 077
│   │   ├── tools_stats.py    # StatsPayload do DS (contatos, sem contato, aniversários, menções cruzadas) — spec 077
│   │   ├── calendar_provider.py # fonte "komi" do Calendar Hub: aniversários e datas COMO EVENTO, com lembrete — spec 069/077
│   │   ├── toolset.py        # TOOLS (34) — reaproveitado por mcp_servers/makima
│   │   ├── agent.py          # komi_agent — singleton
│   │   ├── schema_pg.sql     # schema das 13 tabelas PostgreSQL
│   │   └── AGENTS.md         # tools, schema, contrato de integração (3 passos), aniversários, personalidade
│   ├── akane/           # agente de filmes — Fase 015 ✅
│   │   ├── __init__.py
│   │   ├── tools.py     # PostgreSQL + TMDB + sync Letterboxd (RSS/CSV)
│   │   ├── tools_stats.py # estatísticas no contrato StatsPayload do DS — filmes distintos, 8 métricas (spec 072)
│   │   ├── showtimes/    # sessões de cinema (spec 086): models/text/filters (PUROS), ingresso (HTTP), sources, cache, cinemas, service, alerts
│   │   ├── tools_showtimes.py # tools MCP das sessões: buscar_sessoes, em_cartaz_da_watchlist, agendar_sessao, gestão de cinemas favoritos
│   │   ├── notes_bridge.py # ponte com o Caderno: `movies.notes` ↔ `## Anotações`, review da sessão ↔ `### data` em `Filmes/<Título>.md` (spec 080 fatia 3b)
│   │   ├── calendar_provider.py # fonte "akane" do Calendar Hub — sessões + filmes vistos (spec 069)
│   │   ├── agent.py     # akane_agent — singleton
│   │   ├── schema_pg.sql # schema das 10 tabelas PostgreSQL
│   │   └── AGENTS.md    # tools, schema, TMDB/Letterboxd, personalidade
│   ├── marin/           # agente de animes — Fase 021 ✅ + 074 (DS)
│   │   ├── __init__.py
│   │   ├── tools.py     # PostgreSQL (anime, watch_logs, episodes, mal_sync_state)
│   │   ├── tools_stats.py # StatsPayload do DS — episódios reais, completos/dropados do período, 6 métricas (spec 074, só webapp)
│   │   ├── notes_bridge.py # ponte com o Caderno: `anime.notes` ↔ `## Resenha`, `watch_logs.notes` ↔ `### data` em `Animes/<Título>.md` (spec 080 fatia 3b)
│   │   ├── metadata.py  # search/enrich via Jikan + AniList + ARM
│   │   ├── mal_auth.py  # OAuth2 PKCE do MyAnimeList (refresh automático)
│   │   ├── mal_sync.py  # pull delta/full do MAL para o PostgreSQL
│   │   ├── agent.py     # marin_agent — singleton
│   │   ├── schema_pg.sql # schema das 7 tabelas PostgreSQL
│   │   └── AGENTS.md    # tools, schema, MAL OAuth, personalidade
│   ├── lucy/            # agente de email (Gmail) — Fase 4 / 032 ✅
│   │   ├── __init__.py
│   │   ├── gmail_imap.py # camada IMAP pura: connect/fetch/parse/label/archive
│   │   ├── tools.py     # 3 tools read-only + classify_emails() (Gemini) + persist_classified()
│   │   ├── agent.py     # lucy_agent — singleton, somente leitura
│   │   ├── schema_pg.sql # schema da tabela lucy_emails
│   │   └── AGENTS.md    # tools, schema, digest, personalidade
│   ├── mai/             # agente de séries de TV — Fase 022 ✅
│   │   ├── __init__.py
│   │   ├── tools.py     # PostgreSQL (series, seasons, series_episodes, series_watch_logs)
│   │   ├── notes_bridge.py # ponte com o Caderno: `series.notes` ↔ `## Resenha`, `series_watch_logs.review` ↔ `### data` em `Séries/<Título>.md` (spec 080 fatia 3b)
│   │   ├── metadata.py  # TMDB API v3 (api_key) + retry + skip-logic incremental
│   │   ├── agent.py     # mai_agent — singleton
│   │   ├── schema_pg.sql # schema das 5 tabelas PostgreSQL
│   │   └── AGENTS.md    # tools, schema, TMDB api_key v3, personalidade
│   ├── journal/         # diário (Violet) — sub-agente ADK completo + webapp — specs 064/076 ✅
│   │   ├── __init__.py
│   │   ├── tools.py     # PostgreSQL (pages, bullets, mentions, emoções, cartas) — cria tabelas sob demanda
│   │   ├── toolset.py   # TOOLS: list[Callable] — reaproveitado por mcp_servers/makima — spec 064
│   │   ├── tools_unsaid.py # "Não ditos": o que não foi dito a alguém (motivo + desfecho), vínculo Komi
│   │   ├── markup.py    # motor PURO: tokens @[Nome](komi:id) / [Rótulo](agente:tipo:id), @legado, #tags — spec 076
│   │   ├── references.py # provedores do "/" (Kaguya, Akane, Frieren, Marin, Mai, Yato) + texto livre do chat — spec 076
│   │   ├── strength.py  # força da escrita (motor dos hábitos da Kaguya) — spec 076
│   │   ├── reflect.py   # seções do Refletir (modelo do Journalistic) — spec 076
│   │   ├── tools_stats.py # Insights no StatsPayload do DS — spec 076
│   │   ├── emotion_patterns.py # análise emocional camada 1 (motor puro + banco) — spec 076
│   │   ├── values.py / values_diagnosis.py # Avaliação dos Valores (persistência / roteiro e diagnóstico puros) — spec 076
│   │   ├── chat_tools.py # tools para o chat (escrever_no_diario resolve @ e /) — spec 076
│   │   ├── agent.py     # violet_agent — singleton, personalidade Auto Memory Doll
│   │   └── AGENTS.md    # tools, schema, personalidade, integração com o webapp
│   ├── avisos/          # domínio MCP `avisos` (spec 082): tool `enviar_aviso`, saída dos crons/webhooks do Hermes para a Central de Avisos — AGENTS.md próprio
│   └── yato/            # agente de viagens — spec 066 ✅ backend + webapp
│       ├── __init__.py
│       ├── tools.py            # fachada: trips, roteiro, checklist, orçamento + cross-agent Nami
│       ├── tools_mobility.py   # dossiê de mobilidade + protocolo de 7 passos + estratégia + apps
│       ├── comfort_matrix.py   # motor PURO (sem banco): matriz ANTT + fila de ROI
│       ├── toolset.py          # TOOLS: list[Callable] — reaproveitado por mcp_servers/makima
│       ├── agent.py            # yato_agent — singleton, personalidade Yato (Noragami)
│       ├── schema_pg.sql       # schema das 8 tabelas PostgreSQL
│       └── AGENTS.md           # tools, schema, personalidade, cross-agent Nami
├── mcp_servers/
│   ├── __init__.py
│   ├── calendar/
│   │   ├── __init__.py
│   │   └── server.py    # servidor MCP FastMCP — Google Calendar (leitura todos, escrita só principal)
│   └── makima/           # host MCP HTTP multi-domínio (makima-mcp) — spec 064 E1/E2 ✅ em produção
│       ├── registry.py   # DOMAINS: dict[str, list[Callable]] — 11 domínios de agente (nami…yato) + `avisos` + `rag`
│       ├── app.py        # host Starlette: um FastMCP por domínio sob /mcp/<domínio> + /mcp/calendar
│       ├── auth.py       # middleware bearer token (MAKIMA_MCP_TOKEN)
│       ├── legacy.py     # tool perguntar_makima_legado() — roda o Runner ADK p/ domínios não migrados
│       ├── Dockerfile
│       └── AGENTS.md    # arquitetura, auth, gotchas de produção (pin do mcp, DNS-rebinding)
├── services/
│   └── makima_embed/     # `makima-embed` (spec 085): serviço interno de embeddings (FastEmbed/ONNX, 768 dim) do RAG local — AGENTS.md próprio
├── hermes/                # Hermes Agent em produção (spec 064)
│   ├── SOUL.md            # persona da Makima, portada de coordinator/agent.py
│   ├── config.yaml        # template: mcp_servers, model provider, canais
│   ├── skills/
│   │   ├── akane-filmes/SKILL.md
│   │   ├── frieren-livros/SKILL.md
│   │   ├── kaguya-tarefas/SKILL.md
│   │   ├── komi-pessoas/SKILL.md
│   │   ├── kurisu-conhecimento/SKILL.md
│   │   ├── lucy-email/SKILL.md
│   │   ├── mai-series/SKILL.md
│   │   ├── marin-animes/SKILL.md
│   │   ├── nami-financas/SKILL.md
│   │   ├── violet-diario/SKILL.md
│   │   └── yato-viagens/SKILL.md
│   │   # + skills de rotina/crons do Hermes (spec 082): alertas-infra, briefing-encontro, compra-detectada, despejo-do-dia,
│   │   #   digest-lucy, leitura-artigo, rotinas-makima, tempo-livre — ver hermes/AGENTS.md
│   └── AGENTS.md          # como ativar com segurança (app Dokploy separada, cutover do Telegram)
├── claude_ai/             # 13 skills (uma por agente + `makima`) para a conta Claude (claude.ai / Claude Duet) + build_skills.py — usam o conector único /mcp/makima do makima-mcp
│   ├── skills/<agente>/SKILL.md  # makima (visão geral) + nami/kaguya/frieren/akane/marin/mai/komi/lucy/kurisu(×2)/violet/yato, com tools prefixadas
│   ├── build_skills.py    # zipa cada skill em claude_ai/dist/ (fora do Git)
│   └── AGENTS.md          # como subir; regra de revisar quando a skill do Hermes mudar
├── notifications/       # Central de Avisos (spec 078): tudo que os agentes enviam, gravado para ler
│   ├── schema_pg.sql / schema.py   # notifications, notification_prefs, newsletter_senders (+ ensure_schema sob demanda)
│   ├── kinds.py         # catálogo dos tipos de aviso (agente, rótulo, longo/curto, canais padrão)
│   ├── store.py         # record/list/get/set_state/bulk/unread_count/purge
│   ├── prefs.py         # canais extras por tipo (tabela > catálogo > envs NOTIFY_*)
│   ├── sanitize.py      # nh3: HTML seguro + resumo em texto puro
│   ├── newsletter.py    # remetentes: ocultar e descadastrar (one-click RFC 8058, anti-SSRF)
│   └── AGENTS.md        # módulo, retenção e integração com scheduler/webapp
├── scheduler/           # agendador de jobs recorrentes (container makima-scheduler) — APScheduler
│   ├── __init__.py
│   ├── registry.py      # lista declarativa JOBS + ScheduledJob + helpers daily_at()/every()
│   ├── jobs.py          # wrappers dos scripts (backup, kurisu-sync, letterboxd, lucy_digest…)
│   ├── runner.py        # execute_with_logging(): cronometra, grava scheduler_runs, alerta em falha
│   ├── notify.py        # send_telegram_alert() — POST na Bot API do Telegram
│   ├── main.py          # entrypoint: BlockingScheduler + modos --run / --list
│   ├── schema_pg.sql    # tabela scheduler_runs (histórico de execuções)
│   ├── Dockerfile       # base do webapp + postgresql-client + gzip (backup precisa de pg_dump)
│   └── AGENTS.md        # o padrão + passo a passo "como adicionar um job novo"
├── scripts/
│   ├── authorize_calendar.py  # gera credenciais OAuth do Google Calendar (rodar uma vez)
│   ├── authorize_mal.py       # gera tokens OAuth do MyAnimeList (rodar uma vez)
│   ├── setup_schemas.py       # cria tabelas PostgreSQL de todos os agentes (rodar uma vez no VPS)
│   ├── setup_kurisu_rag.py    # cria o corpus Vertex AI RAG e ingere o vault — spec 027
│   ├── sync_kurisu_memory.py  # sync incremental da memória unificada — spec 028
│   ├── sync_letterboxd.py     # sync RSS do Letterboxd (Akane)
│   ├── sync_gcal_mirror.py    # reconcilia Calendar Hub → Google Calendar (job gcal_mirror + backfill manual) — spec 069
│   ├── send_app_reminders.py  # lembretes do app por push (job app_reminders, a cada minuto, at-most-once via app_reminder_log)
│   ├── strip_gcal_alerts.py   # tira os alertas do Google dos eventos de tarefas/hábitos já espelhados (dry-run por padrão, --apply grava; rodar 1 vez)
│   ├── import_letterboxd_csv.py # importação one-time do CSV histórico do Letterboxd
│   ├── backup_postgres.py     # pg_dump → Google Cloud Storage (agendado pelo scheduler/ — job diário)
│   ├── migrate_akane_stats_fields.py # idioma/países (TMDB) e watchlist_added_at dos filmes — spec 072 (dry-run por padrão; já aplicada no VPS)
│   ├── send_lucy_digest.py    # digest matinal de emails (Lucy) — agendado pelo scheduler/ (spec 032)
│   ├── send_violet_weekly_review.py # revisão semanal do diário (domingo à noite → Hermes) — spec 076
│   ├── cleanup_violet_empty_pages.py # remove páginas vazias do diário (dry-run por padrão) — spec 076
│   ├── backfill_violet_distortions.py # classifica distorções dos registros emocionais antigos (dry-run) — spec 076
│   ├── seed_mobility_apps.py  # semeia agents/yato/mobility_apps a partir do research.md — spec 066
│   ├── migrate_kaguya_column_kind.py # tipo semântico das colunas do Kanban (Homolog→review…) — dry-run por padrão, --apply grava; já aplicada no VPS em 07/dez
│   ├── migrate_kurisu_notes.py # leva os textos atuais dos agentes (Frieren/Akane/Marin/Mai/Komi) para notas do Caderno — dry-run por padrão, --apply grava, idempotente
│   ├── migrate_kurisu_blocks.py # converte `## Marcações`/`## Sessões`/`## Anotações` das notas em cartões (callouts `[!marcacoes]`…) — dry-run por padrão, --apply grava, idempotente; já aplicada no VPS em 06/dez (spec 080 fatia 7)
│   ├── migrate_*.py           # migrações one-time já executadas (BQ→PG, shelves, aniversários, timezone…)
│   ├── backfill_violet_person_links.py # vincula retroativamente @menções antigas do diário às pessoas da Komi (one-time)
│   ├── enrich_marin.py        # enriquece em lote os animes importados via MAL sync (metadados Jikan/AniList)
│   ├── lucy_newsletter_backfill.py # piloto: reclassifica emails em Knowledge para a sub-tag Newsletter (spec 078)
│   ├── rename_kurisu_folders.py # move as pastas do Caderno para o layout novo do vault (`vault_layout`, spec 080)
│   ├── qmd.py / sync_local_rag.py / eval_local_rag.py # CLI do RAG local: buscar, reindexar e avaliar (spec 085)
│   ├── akane_sessoes.py       # CLI das sessões de cinema da Akane (descobrir/favoritar cinemas, buscar sessões) para testar no terminal — spec 086
│   ├── clean_inbox_once.py    # limpeza one-time do backlog do Gmail da Lucy ("inbox zero"): classifica em lotes, aplica label e arquiva TUDO (o digest diário não arquiva)
│   ├── fix_letterboxd_fake_diary_sessions.py # migração one-time (spec 050): remove sessões de diário fabricadas por um bug do importador do Letterboxd
│   ├── sync_kurisu_wiki.py    # sync incremental do corpus Vertex da wiki da Kurisu (evita recriar o corpus inteiro com `--recreate`)
│   ├── migrate_local_rag.py   # cria as tabelas do RAG local (rag_chunks, rag_sync_runs…); idempotente; exige pgvector ≥ 0.8 — spec 085
│   ├── migrate_komi_ds.py     # espaço, apelido, aniversário (tarefas birthday → lixeira) e notas das pessoas — spec 077 (dry-run por padrão, --apply grava; já aplicada no VPS em 07/dez)
│   ├── migrate_frieren_units.py # formato e unidade de progresso dos livros (mangá/audiobook em capítulos/volumes) — dry-run por padrão, --apply grava; já aplicada no VPS em 29/out
│   ├── migrate_frieren_mal.py # colunas de vínculo com o MyAnimeList (mal_manga_id, mal_updated_at, local_updated_at, reading_logs.source) + frieren_mal_state — dry-run por padrão, --apply grava; já aplicada no VPS em 07/dez
│   ├── sync_frieren_mal.py    # importação/pull manual dos mangás do MyAnimeList (dry-run por padrão; --full --apply na 1ª vez)
│   ├── migrate_marin_ds.py    # coração, data de abandono e vitrine de favoritos dos animes — spec 074 (dry-run por padrão, --apply grava; já aplicada no VPS em 08/out)
│   ├── migrate_nami_signed_transfers.py # transferências com sinal + pagamento de fatura como transferência — spec 071 (dry-run por padrão, --apply grava; já aplicada no VPS em 07/dez)
│   └── .gitignore             # exclui client_secret.json do git
├── docs/                    # organizada por tipo — ver docs/README.md (mapa completo)
│   ├── README.md            # índice: o que é vivo, o que é plano, o que é histórico
│   ├── referencia/          # docs VIVAS: POSTGRES.md (129 tabelas), BACKUP_POSTGRES.md, APP_ANDROID_BUILD.md, KURISU_OBSIDIAN_GIT.md, KURISU_BASE_CONHECIMENTO.md, FERRAMENTAS_DE_UI.md, AUTENTICACAO_MCP_LLMS.md
│   ├── planos/              # planos FUTUROS: PLANO_ANKI_KAGUYA.md, PLANO_VIOLET_EVERGARDEN.md (rename), app_android/
│   ├── arquivo/             # HISTÓRICO: PLAN.md original, WEBAPP_PLAN.md, PLANO_KAGUYA_MELHORIAS_2026H2.md, PLANO_NAMI_REFORMA_2026H2.md, MIGRACAO_POSTGRES.md…
│   └── claude_design/       # design handoffs (HTML/CSS de referência) dos shells
├── requirements.txt
├── ROADMAP.md           # fonte única da verdade: fases, status atual e pendências
└── AGENTS.md            # este arquivo — visão geral e guia de navegação (CLAUDE.md e GEMINI.md são symlinks)
```

---

## Dependências

**A lista completa e atualizada vive em [`requirements.txt`](requirements.txt)** (nami/kaguya/kurisu/
webapp/scheduler, cada bloco comentado) — não duplicar aqui. Um pin vale a pena lembrar porque tem
histórico de incidente: `mcp==1.29.0` — `mcp>=2.0` remove `mcp.server.fastmcp.FastMCP` e derrubou o
`McpToolset` da Kaguya em produção (hotfix `a381fc8`); o `google-adk` instalado exige `mcp>=1.24,<2`,
então 1.29.0 é a última 1.x compatível com os dois usos (McpToolset do ADK e `FastMCP.streamable_http_app()`
do `makima-mcp`, spec 064).

Ambiente local: `.venv` própria do makima.

---

## Fases de implementação

**A fonte única da verdade para fases e status é o [`ROADMAP.md`](ROADMAP.md)** — ao entregar
uma fase, atualize lá (não duplique tabelas de status aqui nem no README).

Resumo: as specs `001`–`080` estão em sua maioria entregues — ver o [`ROADMAP.md`](ROADMAP.md) para
a lista completa e pendências de deploy/migração, que mudam com frequência demais para duplicar aqui.
Em aberto: a **028** (memória unificada da Kurisu, parcial), a **064** (Hermes — E1–E4/E6/Violet/Notificações
em produção; E5/E7/E8 pendentes), a **068** (Anki, planejada) e o fechamento da **080** (IA e grafo do Caderno).

---

## Design System do frontend + fluxo Impeccable (obrigatório)

Padrão único de UI em `webapp/frontend/src/design/` (tokens `--ds-*`, `AppShell`, `Hero`, coleções,
captura rápida, estatísticas, estrelas 0–5 com meia estrela, ícones Lucide). Referência viva na rota
`/design` (sem login em dev: `/design-preview.html`; aba **Laboratório** para as 3 direções); guia em
`webapp/docs/DESIGN_SYSTEM.md`. **Quando usar cada ferramenta de design do repo** (Impeccable, transitions.dev,
Taste Skill, Stageshow, `TextReveal`) e em que ordem: skill `makima-design-system`, seção "Ferramentas".

**Toda alteração de front-end (tela, componente, estilo, copy de UI, estado vazio/erro, responsivo)
segue o fluxo da skill `impeccable`** (`.agents/skills/impeccable/` / `.claude/skills/impeccable/`, v4.5.2) **aplicado sobre o
Design System** — nunca só um dos dois:

1. **Contexto:** rodar `.agents/skills/impeccable/scripts/impeccable context --target <arquivo|rota>` (ou `.claude/skills/...`) uma vez por sessão
   (carrega `PRODUCT.md`/`DESIGN.md`). Se não existir `PRODUCT.md`, oferecer `/impeccable init`.
2. **Comando certo do Impeccable** conforme o pedido: tela/superfície nova → `shape` + `new-work`/`craft`;
   ajuste em tela existente → `polish`, `layout`, `typeset`, `colorize`, `adapt`, `clarify`, `distill`,
   `harden`, `animate`, `optimize`…; revisão → `critique` / `audit`.
3. **Autoridade visual = Design System Makima:** o Impeccable decide *como pensar e refinar*; a skill
   `makima-design-system` define *do que é feito* (tokens `--ds-*`, componentes de `design/`, arte por
   página via `src/design/art/`, regras do lint). Em conflito, **o Design System vence** — o Impeccable
   nunca introduz cor/fonte/raio/ícone/componente fora dele (se faltar algo, evoluir o `design/`).
4. **Verificação:** `impeccable detect --json <arquivos alterados>` + `npm run audit:design` + `npm test`
   em `webapp/frontend`; checar claro/escuro e celular (< 640px).
5. **Fechamento:** atualizar `src/design/conformance.json` (+ `npm run audit:design -- --report`) e a doc
   (checklist de fase, seção acima).

**O Impeccable lê o Design System direto:** o `DESIGN.md` (raiz) e o `.impeccable/design.json` são
**gerados** de `src/design/tokens.json` + `src/design/DESIGN.body.md` por
`webapp/frontend/scripts/gen-design-md.mjs` (roda dentro do `npm run tokens`; o `audit:design` falha se
estiverem defasados). Nunca edite o `DESIGN.md` à mão: mude o JSON/o corpo e rode `npm run tokens`.
`PRODUCT.md` (público, tom, restrições) vem do `/impeccable init`, que é uma entrevista.

Os shells existentes seguem `legacy` até serem migrados, um por vez. Não vale para backend.

---

## Versionamento

Uma versão única para o monorepo inteiro (agentes + webapp + app), em **SemVer 0.x** — sem 1.0.0 até
a base ser declarada estável.

- **Fonte da verdade = tag git anotada** `vX.Y.Z` em um commit da linha principal da `master`
  (`git tag -a v0.62.0 <sha> -m "Makima 0.62.0 — resumo"`). Nada de pasta `v1/` nem branch por versão.
- **MINOR** (`0.N.0`): entrega de funcionalidade — agente novo, spec concluída ou bloco coeso de features.
  Em 0.x, mudança que quebra compatibilidade (ex.: API que o app instalado usa) também sobe o MINOR.
- **PATCH** (`0.N.x`): só correção, sem funcionalidade nova.
- Specs continuam sendo a unidade de trabalho; a versão é a unidade de entrega (ex.: "0.62.0 = specs 078 + 079").
- Commits `docs`/`chore` não geram versão.
- **`CHANGELOG.md`** (Keep a Changelog): escrever em `[Unreleased]` durante o trabalho; ao lançar, virar seção
  `[X.Y.Z] - data`, atualizar `webapp/frontend/package.json` (e o `package-lock.json`), commitar
  `chore(release): vX.Y.Z`, taguear e só então `git push --tags`.
- Histórico 0.1.0–0.61.0 marcado retroativamente (ver `CHANGELOG.md`). A versão atual está em `CHANGELOG.md` / `git describe --tags`.
- Android: `versionName` = versão do repo; `versionCode` = inteiro sempre crescente.

### Como o agente lança uma versão (passo a passo)

Pedido do tipo "lança a versão", "fecha a 0.62.0" ou "publica o release". O agente faz tudo; só pergunta
a versão se não der para decidir por MINOR/PATCH (critério acima).

1. **Estar na `master`**, com a árvore limpa e atualizada (`git checkout master && git pull`). Release sai
   da `master`, nunca de branch de feature — o CHANGELOG descreve o que está na `master`.
2. **Decidir o número**: `git describe --tags --abbrev=0` dá a última; incrementar MINOR (funcionalidade)
   ou PATCH (só correção) conforme os commits desde a tag (`git log <ultima-tag>..HEAD --first-parent`).
3. **Escrever as notas** em `CHANGELOG.md`: mover o que estiver em `[Unreleased]` para uma seção nova
   `## [X.Y.Z] - AAAA-MM-DD` (data local, UTC-3) no topo. 2–6 bullets em português, escritos a partir dos
   commits (`### Added` / `Changed` / `Fixed` / `Removed`) — descrever o efeito para o usuário, não copiar
   mensagem de commit. Atualizar também os links de comparação no rodapé (`[Unreleased]` e `[X.Y.Z]`).
4. **Subir a versão** em `webapp/frontend/package.json` e `package-lock.json` (as duas ocorrências do topo),
   e `versionName`/`versionCode` do Android quando o app existir.
5. **Commitar** `chore(release): vX.Y.Z` na `master`.
6. **Taguear** o commit: `git tag -a vX.Y.Z -m "Makima X.Y.Z — resumo de uma linha"`.
7. **Publicar**, com confirmação do usuário (publica no GitHub e notifica quem segue o repo):
   `git push origin master && git push origin vX.Y.Z`, depois `scripts/publish_releases.sh --apply vX.Y.Z`
   (usa a seção do CHANGELOG como descrição; sem `--apply` só simula).
8. **Conferir**: `gh release view vX.Y.Z` e `git describe --tags`.

Ambiente do agente: precisa do `gh` instalado e autenticado (`gh auth status`). Se faltar: instalar
(`apt-get install gh` após adicionar o repositório oficial do GitHub CLI) e rodar
`gh auth login --hostname github.com --git-protocol ssh --web --skip-ssh-key`; o código de uso único
aparece no terminal e quem autoriza no navegador é o usuário. Retroativo (versão esquecida): taguear o commit
certo (`git tag -a vX.Y.Z <sha>`, com `GIT_COMMITTER_DATE` igual ao do commit) e rodar o mesmo script.

---

## Como manter a documentação (guia da estrutura)

A estrutura foi reorganizada em jul/2026 para eliminar duplicação — a regra geral é:
**cada informação vive em UM lugar; os outros apontam**. Doc desatualizada é pior que ausente.

### Onde cada coisa vive

| Informação | Único lugar onde é mantida | Quem aponta para lá |
|---|---|---|
| Status de fases / roadmap / pendências | `ROADMAP.md` | README.md e este arquivo (só resumo de 1 linha) |
| Árvore de arquivos detalhada | este `AGENTS.md` | README.md (só o mapa de topo) |
| Schema do banco (tabelas coluna a coluna) | `docs/referencia/POSTGRES.md` | `AGENTS.md` dos agentes (só nomes de tabelas) |
| Tools e regras de cada agente | `agents/<nome>/AGENTS.md` | tabela de agentes deste arquivo |
| Rotas da API do webapp | `webapp/docs/API.md` | `webapp/AGENTS.md` |
| Design System do frontend (tokens, componentes, padrões, governança) | `webapp/docs/DESIGN_SYSTEM.md` (status por página em `webapp/docs/DESIGN_CONFORMANCE.md`, gerado) | `webapp/AGENTS.md`, `pages/AGENTS.md` |
| Shells do frontend | `webapp/docs/FRONTEND.md` | `webapp/frontend/src/pages/AGENTS.md` |
| Visão geral leiga do projeto | `README.md` | — |

### Onde criar um doc novo (`docs/`)

- **Descreve o sistema como ele É hoje** → `docs/referencia/` (e manter atualizado junto com o código)
- **Plano aprovado mas NÃO executado** → `docs/planos/` (com linha `Status: planejado, não executado` no topo)
- **Registro do passado** (plano executado, checklist concluído, doc obsoleta) → `docs/arquivo/`
- Sempre adicionar a linha correspondente no índice `docs/README.md`

### Checklist ao entregar uma fase nova

1. Atualizar a linha da fase no `ROADMAP.md` (status + seção "Status atual"/"Pendências")
2. Se criou/alterou tabelas: atualizar `docs/referencia/POSTGRES.md` (formato coluna a coluna)
3. Se criou/alterou tools de agente: atualizar o `agents/<nome>/AGENTS.md`
4. Se criou rotas ou telas: atualizar `webapp/docs/API.md` e/ou `webapp/docs/FRONTEND.md`
5. Se criou módulos novos: adicioná-los à árvore de arquivos deste `AGENTS.md`
6. Se a feature aparece para o usuário: 1 linha na tabela de páginas/funcionalidades do `README.md`
7. Se criou/alterou **UI**: seguir o fluxo `impeccable` (seção "Design System do frontend + fluxo Impeccable") e usar o Design System (`webapp/frontend/src/design/`, skill `makima-design-system`) e rodar `npm run audit:design` + `npm test` em `webapp/frontend`; atualizar `src/design/conformance.json`. Se a feature é de um domínio com estatísticas: declarar as métricas que ela acrescenta à `StatsPage` (métricas mínimas por agente em `webapp/docs/DESIGN_SYSTEM.md`)

### Ciclo de vida de um doc

- Plano em `docs/planos/` foi **executado**? → mover para `docs/arquivo/` (`git mv`, preserva histórico) + banner `✅ IMPLEMENTADO` no topo + atualizar `docs/README.md`
- Doc ficou **obsoleta** (feature aposentada)? → mover para `docs/arquivo/` + banner `⚠️ OBSOLETO` explicando o porquê — **não deletar** (o arquivo é o registro)
- Nunca documentar comportamento que o código ainda não implementa

### O que NÃO tocar

- `specs/` — artefatos do Spec Kit, imutáveis após gerados (mudança de escopo = editar o SPEC e re-rodar o fluxo)
- `docs/arquivo/` — conteúdo congelado; só se adiciona banner/nota, não se reescreve

---

## Como adicionar um novo sub-agent

1. Criar o pacote `agents/<dominio>/` com `__init__.py`, `tools.py` e `agent.py`
2. Se o agente precisar de servidor MCP: criar `mcp_servers/<servico>/server.py` e usar `McpToolset` como o Kaguya faz
3. Descomentar/adicionar o import em `coordinator/agent.py`
4. Adicionar o agent à lista `sub_agents` do Makima
5. Atualizar `_MAKIMA_INSTRUCTION` com o novo especialista
6. Criar `agents/<dominio>/AGENTS.md` (com symlinks relativos `CLAUDE.md` e `GEMINI.md` → `AGENTS.md`) seguindo o padrão dos outros agentes
7. Testar: enviar mensagem no Telegram que acione o novo domínio

---

## Como rodar localmente

```bash
# criar venv e instalar dependências
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt   # Windows
# source .venv/bin/activate && pip install -r requirements.txt  # Linux/Mac

# variáveis mínimas necessárias (ver coordinator/AGENTS.md para lista completa):
# TELEGRAM_BOT_TOKEN, GEMINI_API_KEY, GCP_CREDENTIALS_JSON, GCP_PROJECT_ID
# DATABASE_URL (PostgreSQL)
# Calendar Hub (fatia 019) — necessário no container makima-web (gcal.py + gcal_sync.py):
# GOOGLE_CALENDAR_CLIENT_ID, GOOGLE_CALENDAR_CLIENT_SECRET
# GOOGLE_CALENDAR_ACCESS_TOKEN, GOOGLE_CALENDAR_REFRESH_TOKEN, GOOGLE_CALENDAR_TOKEN_EXPIRY
# GOOGLE_CALENDAR_MAIN_CALENDAR_ID
# GCAL_SYNC_ENABLED=true  (default; "false" desativa o espelho sem desativar o CRUD)

python -m coordinator.main
```

> Os agentes usam o modelo `gemini-4-hydrogen`. O ADK lê a chave do Gemini de `GEMINI_API_KEY` (Google AI Studio) ou usa Vertex se `GOOGLE_GENAI_USE_VERTEXAI=1` estiver setado.

---

## Executar scripts no VPS

O hostname do PostgreSQL (`personal-agent-makimadb-k3bxg9`) é um nome de serviço Docker Swarm — **não é resolvível na shell do host**. Rodar `python -m scripts.algo` diretamente no VPS falha com `Temporary failure in name resolution`.

**Sempre executar scripts de migração / manutenção de dentro do container `makima-web`:**

```bash
# Copiar o script para dentro do container (se ainda não estiver lá)
docker cp scripts/meu_script.py makima-web:/app/scripts/meu_script.py

# Executar
docker exec makima-web sh -c "cd /app && python -m scripts.meu_script"
```

Scripts que já estão no container (imagem inclui `scripts/`) não precisam do `docker cp`.

---

## Documentação no Obsidian

Assim como no `n8n-python-scripts`, alterações significativas neste repo devem ser refletidas no vault do Obsidian.
Use a skill `obsidian-vault` para consultar os caminhos corretos e atualizar a documentação lá.

<!-- SPECKIT START -->
For additional context about technologies to be used, project structure,
shell commands, and other important information, read the current plan
at specs/080-kurisu-caderno/plan.md
<!-- SPECKIT END -->
