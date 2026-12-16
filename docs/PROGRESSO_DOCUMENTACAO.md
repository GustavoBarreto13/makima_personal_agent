# Progresso da auditoria de documentação

Critérios: módulo `.py` com docstring; toda função/classe pública (inclusive aninhada) com docstring; arquivos citados nos AGENTS.md.

## Estado (2026-12-16)
- Auditoria por AST: 352 arquivos Python, **0 funções/classes públicas sem docstring**, **0 módulos sem docstring** (eram 192 e 10).
- Arquivos sem menção em nenhum AGENTS.md: só migrações one-time (cobertas pelo curinga `migrate_*.py`) e scripts do RAG local, agora listados em `AGENTS.md` raiz. `agents/akane/showtimes/*` já está descrito em `agents/akane/AGENTS.md`.

## Ainda não coberto (próxima sessão)
- ~~Funções privadas com 6+ linhas sem docstring~~ (feito: 86 → 0; as menores seguem sem).
- Densidade de comentários inline (ex.: `agents/kurisu/notes/paths.py`, `rules.py` têm 0 comentários em ~100 linhas).
- Frontend TypeScript: os 540 arquivos têm comentário de cabeçalho, mas ~25 telas/componentes grandes têm <2% de linhas comentadas (ex.: `pages/nami/screens/Home.tsx`, `kaguya/screens/Goals.tsx`, `violet/screens/Reflect.tsx`, `marin/screens/AnimeDetail.tsx`).
- `scheduler/`, `hermes/`, `services/` — só conferidos para docstrings, não o conteúdo dos AGENTS.md contra o código.
- ~~POSTGRES.md × schemas e API.md × rotas~~: feito em 16/12 (tabela `series_episode_watches`, 15 colunas e 15 rotas que faltavam). Conferido só por nome de tabela/coluna/rota, não por tipo/descrição.
- Pré-existente: `webapp/backend/routers/hub.py:850` tem `SyntaxWarning` de escape inválido (`"\%"`); usar string crua.

## Comentários inline (andamento)
- Feitos: `agents/kurisu/notes/paths.py`, `rules.py`; frontend: `kurisu/components/LinkEntityDialog`, `marin|akane/screens/Lists`, `design/widgets/HabitWidgets`, `design/views/Components`, `violet/screens/Tutor`, `nami/screens/{Budgets,Loans,Home,Installments,Shopping}`, `nami/components/RecurringForm`, `komi/components/{CategoryEditor,person/LinksCard,person/DatesTab}`, `akane/screens/MovieDetail`, `kurisu/components/{SyncDialog,AiDialog}`, `kaguya/screens/Goals`. Também feitos: `kaguya/components/TaskDetailPanel`, `marin/screens/AnimeDetail`, `violet/screens/{Reflect,Letters}`, `violet/components/LetterComposer`, `nami/screens/Cards`, `akane/components/LogForm` (`nami/testApi.ts` já tinha cabeçalho suficiente). A lista de telas grandes sem comentário está esgotada; o que resta é amostrar a densidade das demais e conferir o conteúdo dos `AGENTS.md` contra o código.
- Próximos (menor densidade): `nami/screens/{Installments,Home,Shopping}`, `komi/components/{CategoryEditor,person/LinksCard,person/DatesTab}`, `nami/components/RecurringForm`, `akane/screens/MovieDetail`, `kurisu/components/{SyncDialog,AiDialog}`, `kaguya/screens/Goals`, `marin/screens/AnimeDetail`, `violet/screens/{Reflect,Letters}`, `violet/components/LetterComposer`, `kaguya/components/TaskDetailPanel`.
- `tsc` não está instalado neste ambiente (sem `node_modules`): edições no frontend são só comentários e não foram compiladas.
- Conferência AGENTS.md × `toolset.py` (todas as tools de cada domínio citadas): feita; lacunas fechadas em Kaguya, Violet, Lucy e Nami; `agents/avisos/AGENTS.md` criado. Falta comparar descrições/tipos (não só nomes) e os `AGENTS.md` de `webapp`, `scheduler`, `hermes`.
- Variáveis de ambiente do código × docs: 17 sem registro, todas documentadas (marin, akane, scheduler, kurisu, webapp, `services/makima_embed/AGENTS.md` novo). Jobs do scheduler × tabela: completos.
- Funções privadas com 3+ linhas sem docstring: 75 → 0 (docstring de uma linha em cada).
- Verificação: `npm ci` + `tsc -b --noEmit` (exit 0) e `npm run audit:design` (passou) rodaram com sucesso após os comentários do frontend. Vitest não roda no host (Node 18; precisa de container node:22). `pytest` não rodou (sem dependências de backend).
- Vitest (container node:22, 62 arquivos de akane/kaguya/nami/violet/marin/komi): 628 passam, 44 falham — todas pré-existentes (o diff do frontend desta auditoria só tem comentários; ex.: `komi/lib/capture.test.ts` fixa `TODAY='2026-10-18'`). Skills do Hermes: todas citadas em `hermes/AGENTS.md`.
- Densidade de comentários no frontend (205 arquivos com 120+ linhas): o piso agora é ~1,9% (`komi/components/person/NotesTab`, `nami/components/LoanForms`, `violet/components/CounselCard`, `violet/screens/Unsaid`…). Se for continuar, comece por esses.
- Comentados também: `komi/components/person/NotesTab`, `nami/components/LoanForms`, `violet/components/CounselCard`, `violet/screens/Unsaid` (tsc ok). Próximos mais ralos: `kaguya/components/OrganizeModals`, `kaguya/screens/Records`, `kaguya/screens/Experiments`, `violet/components/EmotionForm`, `violet/screens/Emotions`, `komi/components/PersonForm`, `komi/screens/Home`, `kurisu/components/Dialogs`.
- Também comentados: `kaguya/components/OrganizeModals`, `kaguya/screens/Records`, `kaguya/screens/Experiments` (tsc ok). Restam entre os mais ralos: `violet/components/EmotionForm`, `violet/screens/Emotions`, `komi/components/PersonForm`, `komi/screens/Home`, `kurisu/components/Dialogs`.
- Lote seguinte: comentários em EmotionForm, Emotions (Violet), PersonForm, Home (Komi) e Dialogs (Kurisu); tsc ok. Restam: design/views/Workouts, LabNotebook, demoNotes e comparar descrições dos AGENTS.md (webapp, scheduler, hermes).
- Lote: comentários em design/views Workouts, LabNotebook e notebook/demoNotes; tsc ok. Restam: comparar AGENTS.md de scheduler e hermes com o código; revisar por amostragem as docstrings em lote.
- Conferência scheduler (24 jobs × horários) e hermes (13 servidores MCP + 5 plataformas × AGENTS.md): sem lacunas. Resta apenas a revisão por amostragem das docstrings escritas em lote.
- Amostragem de 12 docstrings em lote: 11 corretas; 1 desatualizada (journal/tools.py::_parse_mentions) corrigida. Observação: webapp/backend/routers/hub.py::_nami usa date.today() (UTC do servidor) — bug de fuso conhecido, fora do escopo de documentação.
- Vitest verificado na base (merge-base): as mesmas 44 falhas em 10 arquivos já existiam. Comentados PersonDetail, ScheduleSettings, InteractionsTab (tsc ok). Próximos mais ralos (~3%): frieren/Library, kurisu/Graph, violet/People, kaguya/DayTimeline, nami/EntryForm, violet/Values, nami/NamiShell, kaguya/ReviewFlows.
- Comentados Library (Frieren), Graph (Kurisu), People (Violet), DayTimeline (Kaguya); tsc ok. Próximos (~3%): nami/EntryForm, violet/Values, nami/NamiShell, kaguya/ReviewFlows, kaguya/Organize, frieren/Shelves, violet/Insights, violet/UnsaidComposer.
- Comentados EntryForm e NamiShell (Nami); tsc ok. Próximos (~3%): violet/Values, kaguya/ReviewFlows, kaguya/Organize, frieren/Shelves, violet/Insights, violet/UnsaidComposer, kaguya/Habits, kaguya/KanbanViewModal.
- Comentados Values (Violet) e ReviewFlows (Kaguya); tsc ok. Próximos (~3%): kaguya/Organize, frieren/Shelves, violet/Insights, violet/UnsaidComposer, kaguya/Habits, kaguya/KanbanViewModal, komi/ContactForm, makima/UniversalCapture, avisos/AvisosShell, frieren/BookDetail, nami/Transactions.
- Comentados Organize (Kaguya), palette (DS), Insights e UnsaidComposer (Violet); tsc ok. Faltam ~16 arquivos entre 3,5% e 4%: frieren/Shelves e BookDetail, kaguya/Habits e KanbanViewModal, komi/ContactForm, makima/UniversalCapture, avisos/AvisosShell, nami/Transactions, LabSplit, testApi etc.
- Comentados Shelves, BookDetail (Frieren), Habits, KanbanViewModal (Kaguya), ContactForm (Komi), UniversalCapture (Makima), AvisosShell, Transactions (Nami), LabSplit, testApi; tsc ok.
- pytest (container python:3.12, sem Postgres, sem tests/integracao): base e branch idênticos — 19 falhas, 3766 passaram, 365 puladas, 44 xfailed, 12 erros (todos de ambiente: sem DATABASE_URL/Postgres/segredos). Nenhuma regressão.
- Revisão COMPLETA das 297 docstrings novas/alteradas (lista função × corpo): 296 corretas; 1 errada corrigida (routers/journal.py::delete_letter_endpoint dizia que carta lacrada não pode ser apagada, mas a tool permite 'rasgar'; AGENTS.md do journal esclarecido).
- Conferência arquivo-a-arquivo (.py de agents/*, scheduler, notifications, mcp_servers, coordinator, scripts × AGENTS.md): lacunas fechadas — kaguya/digest_hermes, kurisu/{person_summary,komi_tools,revisao_hermes}, scripts/{akane_sessoes,clean_inbox_once,fix_letterboxd_fake_diary_sessions,sync_kurisu_wiki,migrate_local_rag}.
- hub.py: 'hoje' e o SQL do resumo agora usam o fuso de São Paulo (today_sp / (NOW() AT TIME ZONE 'America/Sao_Paulo')::date) em vez de date.today()/CURRENT_DATE (UTC); 31 testes do hub/chat/captura passam. Outros módulos ainda usam date.today()/CURRENT_DATE (lista via grep) — fora do escopo de documentação; candidatos a correção separada.
- komi/naming.py: validação do ano usa today_sp; mai/AGENTS.md: nota de log_watch corrigida (já usava _today_sp); finances.py só cita date.today() em comentários.
- Testes de komi/mai rodados em container: 121 passed, 78 skipped (sem Postgres), 0 falhas.
- AGENTS.md de kaguya/nami/yato: caminhos de frontend desatualizados corrigidos (Today.tsx, Calendar.tsx, ReviewFlows.tsx, EntryForm.tsx, makima/lib.ts). Varredura: todo `arquivo.ext` citado nos AGENTS.md de agents/* existe, exceto os removidos citados como histórico.
- webapp/AGENTS.md: aviso de que a tabela de fatias é histórica (arquivos citados da Nami antiga foram removidos na 071).
- Varredura de identificadores snake_case citados nos AGENTS.md de agents/* contra o código: único erro real = mai/AGENTS.md (trigger set_updated_at inexistente) — corrigido. akane theater_id (API externa), yato delete_transaction_on_cursor (negação) são legítimos.
- Varredura colunas documentadas (tabelas | `col` | TIPO) × schema_pg.sql/DDL em código: tudo existe (Kaguya digest vive em digest.py, DDL no código). Sem erros novos.
- Leitura frase a frase de agents/lucy/AGENTS.md: digest sai por send_notification (não só Telegram), MOTOR_LUCY_DIGEST e regra de falha/persistência documentados; scheduler/AGENTS.md dizia 'labels/arquivo' (não arquiva).
- Leitura frase a frase: agents/avisos/AGENTS.md confere com toolset.py (limites 120/240/6000, modos de motor, dedupe, AGGREGATE_EXCLUDED). Já lidos frase a frase: mai, lucy, avisos. Próximos: komi, journal, yato, kurisu, marin, nami, frieren, akane, kaguya.
- Komi AGENTS.md lido: tools (34) e tabelas (13) batem com código/schema; faltava o provedor da Kurisu (kurisu_note) na tabela de integrações — adicionado.
- Yato AGENTS.md lido: tools, 7 checks, limite 60 dias, snapshot na confirmação, 14 apps e árvore do front batem; corrigida menção ao Layout.tsx (removido na 071).
- Journal AGENTS.md lido: módulos, 26 tools (+CHAT_TOOLS), 13 tabelas (journal_*), deep links e funções citadas batem com o código; sem correções.
- Marin AGENTS.md lido: constantes (JIKAN_DELAY, blacklist, 23 min), schema/ALTERs, rewatch, job de 6h, MAL env e funções citadas batem; sem correções. Faltam: kurisu, nami, frieren, akane, kaguya.
- Nami AGENTS.md lido: 67 tools do toolset batem; get_installment_detail/get_card_installments marcadas como só-webapp; ACCOUNTS legado explicado; jobs (08:30/09:00/dia 1 08:00), categorias e mapa de tipos de empréstimo conferem. Faltam: kurisu, frieren, akane, kaguya.
- Frieren AGENTS.md lido: 17 tools, status, funções/jobs/rotas/scripts citados batem; corrigidos tipos/particionamento herdados do BigQuery e apontada a releitura no fluxo de log_reading. Faltam: kurisu, akane, kaguya.
- Akane AGENTS.md (parcial): 23 tools batem; tabelas auxiliares completadas; AGENTS.md raiz: contagens de tabelas (akane 10, marin 7, mai 5) e 'TMDB Bearer' da Mai corrigidos. Leitura do resto da Akane (regras, correções 049/050, scripts) ainda pendente. Faltam: kurisu, kaguya.
- Akane AGENTS.md lido (regras, TMDB, scripts, flags, endpoint): corrigido backoff do TMDB (1s,2s — código usa 2**tentativa). Seções 049/050, notes_bridge, calendar_provider e showtimes ainda só por tópico. Faltam: kurisu, kaguya.
- Akane AGENTS.md concluído: seções 049/050, calendar_provider (_touch_calendar nas 8 funções), reminder e webapp conferidas; snippet do coordinator atualizado (11 sub-agents; keywords completas). Faltam: kurisu, kaguya.
- Kurisu AGENTS.md lido: RAG local (módulos, k=60, lock 85085, jobs), Tutor (27 slugs, pesos, 4 tabelas), IA da Violet (constantes, rotas, job dom 20:30), scripts/ingestão conferidos; corrigido 'somente leitura' (Caderno/anotar_no_item escrevem no host MCP), escopo v1 e tabela de módulos do rag_local (facade). notes/AGENTS.md ainda não lido. Falta: kaguya.
- Kaguya AGENTS.md (parcial): árvore completa; lembretes/estados/digest/Calendar Hub conferidos; corrigidos modelo do digest (gemini-4-hydrogen) e fontes do Calendar Hub (marin/mai/komi). Ainda por ler frase a frase: seções de tarefas/filtros/projetos, foco, Meu Dia, spec 075, gcal*, regras. Falta tbm notes/AGENTS.md e AGENTS não-agentes.
- Kaguya: seções Foco/Experimentos/Metas corrigidas (toolset expõe ao Hermes desde 075; caminho do FocusTree). Próximo: Meu Dia/férias, gcal*, tools_projects tabelas, notes/AGENTS.md, AGENTS não-agentes.
- scheduler/AGENTS.md conferido (horários, jobs, chaves MOTOR): corrigidos digest da Kaguya (aniversários, não hábitos) e texto da migração MOTOR. Próximo: hermes, notifications, mcp_servers/makima, coordinator, claude_ai, webapp/docs, pages/AGENTS.
- notifications/AGENTS.md corrigido (16 kinds, nomes do store). Próximo: hermes, mcp_servers/makima, coordinator, claude_ai, pages, webapp/docs.
- mcp_servers/makima/AGENTS.md + raiz: domínios avisos e rag documentados. Próximo: hermes, coordinator, claude_ai, pages, webapp/docs.
- coordinator/AGENTS.md corrigido (sem TickTick/Notion/BigQuery, sessão pessoas, 11 domínios); coordinator/agent.py docstring; raiz: skills de rotina do Hermes. Próximo: hermes/AGENTS.md (1016 linhas), claude_ai, pages/AGENTS, webapp/docs, resto da Kaguya.
- webapp/AGENTS.md: rag.py, universal_capture.py, idempotency.py na árvore. claude_ai OK. Próximo: hermes/AGENTS.md, pages/AGENTS, webapp/docs, resto da Kaguya.
- hermes/AGENTS.md: tabela 'O que está aqui' completada (20 skills + scripts). Seções de ativação/WhatsApp/Discord/fuso/webhook ainda só por amostra.
- hermes/AGENTS (webhooks, crons, config) conferido; pages/AGENTS OK; DESIGN_SYSTEM débitos Mai/Hub atualizados. Falta: ARCHITECTURE/DEPLOY/FRONTEND/API por amostra, resto Kaguya, comentários no código.
- Kaguya: documentadas merge_tags, list_tags_with_counts, get_open_review, filter_*, with_space. Resta: Kaguya tools_projects tabela, comentários em código.
- Varredura AST (Python): 2240 funções públicas, 0 sem docstring, 0 módulos sem docstring. Frontend: 538 arquivos .ts/.tsx, todos com comentários.
- AGENTS.md conferidos contra o código: todos os de agentes, scheduler, notifications, mcp_servers/makima, coordinator, claude_ai, webapp, pages, hermes (tabela de arquivos, crons, webhooks, config), webapp/docs (ARCHITECTURE, DESIGN_SYSTEM débitos). Por amostra apenas: hermes (seções de ativação/WhatsApp/Discord), webapp/docs API/FRONTEND/DEPLOY, Kaguya (regras de comportamento e formatação).
- API.md: rotas de livros que faltavam (home, favorites, like, restore, logs) documentadas; demais rotas conferidas por script (formato compacto cobre).
- DEPLOY.md (embed, HOOK_TOKENS, RAG_API_TOKENS), FRONTEND.md (arquivos citados existem), hermes (fuso/session_reset/notificações vs config.yaml) conferidos. Auditoria concluída; só leitura narrativa histórica do hermes (WhatsApp/Discord, relatos de incidente) não foi reverificada linha a linha.

## Lote final (16/dez/2026)
- `hermes/AGENTS.md`: variáveis `WEBHOOK_*`, `HERMES_DASHBOARD_*`, `GATEWAY_ALLOW_ALL_USERS`, `*_ALLOWED_USERS` são do Hermes/Dokploy (descritas em contexto); sem mudança.
- Contagens corrigidas: tools da Kaguya (113), rotas de `tasks.py` (~180), `/mcp/kaguya` (113).
- `webapp/docs/DEPLOY.md`: todos os serviços do compose citados; todas as variáveis citadas existem no código.
- Pendente (opcional): leitura frase a frase de `API.md`/`FRONTEND.md` e das seções de personalidade da Kaguya.
- `webapp/docs/FRONTEND.md`: seções de Nami, Violet, Komi, Kaguya (hash, prefs, componentes) e Kurisu conferidas contra o código; 6 arquivos do Caderno acrescentados; nota "Como ler as seções" explica que o papel de cada arquivo está no cabeçalho dele (0 arquivos de `pages/` sem cabeçalho).
- `webapp/docs/API.md`: nota sobre onde estão os campos dos corpos (modelos Pydantic, `/openapi.json`).
- Pendente: leitura de comportamento das seções de Marin, Mai, Yato, Akane, Makima e Avisos do `FRONTEND.md`.
- `FRONTEND.md`: seções de Marin (removida tabela antiga duplicada com `mr-tweaks`), Mai (TMDB v3 `api_key`, não v4 Bearer), Yato, Akane, Makima (`useAutoRefresh` agora é do DS) e Avisos conferidas contra o código. Todas as seções de shell do `FRONTEND.md` foram conferidas.
- `agents/kaguya/AGENTS.md`: seções de foco (spec 037/062), conquistas (8 eixos), janelas do digest (20 h) e da fonte automática de hábito (70 dias), estados que não cobram e funções citadas conferidas contra o código; sem divergência.
- `agents/yato/AGENTS.md`: tabela de tools corrigida (`update_checklist_item` é só do webapp, não está no `toolset.py`); arquitetura, banco, mapa de categorias Nami, webapp/frontend, personalidade conferidos contra o código.
- `agents/frieren/AGENTS.md`: fluxo de `log_reading` (rodadas/`cycle`, validações), `finish_book` (nota 0.5–5.0), `get_reading_stats` conferidos.
- Estado: todas as seções dos `AGENTS.md` e `docs/` foram conferidas contra o código (nomes, constantes, regras). Não houve releitura exaustiva linha a linha de todos os parágrafos.

## Fase de 16/dez/2026 (continuação)
- Lucy: diagrama do digest (Central de Avisos, não Telegram direto) e escopo da limpeza em massa corrigidos.
- Mai: marcação cumulativa usa data de São Paulo; `start_rewatch`/`cancel_rewatch` na tabela de tools.
- Frieren: variáveis de ambiente (sem GCP_*), botões `fm_delete*`, exemplo do coordinator.
- Hermes: imagem/versão, decisão de modelo superada (`gemini-4-hydrogen` + reserva), contagem de skills.
- MCP: docstring do `registry.py` e `AGENTS.md` (13 domínios, sem `_build_legacy_app`); notifications: 18 tipos.
- Nami: `tools_rag.py` é stub não registrado; menções obsoletas a BigQuery trocadas por PostgreSQL em docstrings/comentários.
- Scheduler (24 jobs) e variáveis de ambiente (varredura código → docs) conferidos; `RAG_DEFAULT_CONSUMER` documentada no Kurisu.
- Pendente: releitura frase a frase de Akane, Kurisu, Nami, Marin; comentários internos do código só por varredura de docstrings.
- Akane, Nami, Marin e Kurisu (`AGENTS.md`) relidos inteiros e conferidos contra o código (tabelas, tools, constantes, jobs). Correções: `AKANE_CITY_ID`, tabelas de compras/empréstimos pessoais da Nami, BigQuery no RAG da Kurisu. Pendente: Komi, Journal, README/ROADMAP/CHANGELOG, comentários internos do código.
- Comentários internos (varredura de densidade, módulos ≥150 linhas): feitos `notifications/newsletter.py`, `agents/nami/tools_personal_loans.py`. Fila (menor densidade primeiro): kaguya/focus_stats.py, kaguya/tools_stats.py, notifications/store.py, journal/komi_provider.py, kaguya/tools_templates.py, journal/values_diagnosis.py, kaguya/komi_provider.py, journal/tools_stats.py, nami/tools_plan.py, scripts/clean_inbox_once.py, kurisu/counsel_chat.py… (reexecutar a varredura para a lista atual).
- `agents/kaguya/focus_stats.py`: comentários inline (16/dez)
- `agents/kaguya/tools_stats.py`: comentários inline (16/dez)
- `agents/journal/komi_provider.py`: comentários inline (16/dez)
- `agents/kaguya/tools_templates.py`: comentários inline (16/dez)
- `agents/journal/values_diagnosis.py`: comentários inline (16/dez)
- `agents/kaguya/komi_provider.py`: comentários inline (16/dez)
- `agents/journal/tools_stats.py`: comentários inline (16/dez)
- `agents/nami/tools_plan.py`: comentários inline (16/dez)
- `scripts/clean_inbox_once.py`: comentários inline (16/dez)
- `agents/kurisu/counsel_chat.py`: comentários inline (16/dez)
- `agents/kaguya/planning_stats.py`: comentários inline (16/dez)
- `agents/kurisu/notes/tools_stats.py`: comentários inline (16/dez)
- `webapp/backend/chat_threads.py`: comentários inline (16/dez)
- `scripts/migrate_financings_to_loans.py`: comentários inline (16/dez)
- `agents/nami/tools_stats.py`: comentários inline (16/dez)
- `agents/akane/showtimes/cinemas.py`: comentários inline (16/dez)
- `agents/kurisu/rag_local/chunker.py`: comentários inline (16/dez)
- `agents/kaguya/tools_schedule.py`: comentários inline (16/dez)
- `agents/akane/tools_stats.py`: comentários inline e docstrings (16/dez)
- `agents/kurisu/rag_local/search.py`: comentários inline (16/dez)
- `agents/kurisu/person_summary.py`: comentários inline (16/dez)
- `agents/kurisu/weekly_review.py`: comentários inline (16/dez)

## Fila atualizada (16/dez, varredura de densidade)
Próximos: kaguya/tools_focus, lucy/gmail_imap, kaguya/agent, kaguya/tools_bulk, journal/reflect, komi/tools_stats, journal/values, nami/tools_shopping, kaguya/tools_logbook, nami/tools_credit_cards, nami/agent, kurisu/rag_local/exporters, journal/tools_unsaid, marin/tools_stats, kaguya/focus_achievements, komi/toolset, kurisu/notes/tools, yato/tools, kurisu/counsel.
- `agents/kaguya/tools_focus.py`: comentários inline (16/dez)
- `agents/lucy/gmail_imap.py`: comentários inline (16/dez)
- `agents/kaguya/tools_bulk.py`: comentários inline (16/dez); `agents/kaguya/agent.py` conferido (prompt já documentado)
- `agents/journal/reflect.py`: comentários inline (16/dez)

## Fila revisada (16/dez, critério docstring+comentário)
Os agent.py são quase só prompt (falso positivo). Lacunas reais: nami/toolset, kurisu/counsel, journal/values, journal/emotion_patterns, kurisu/violet_context, kurisu/emotion_analysis, webapp/backend/routers/travel, kurisu/notes/templates, kurisu/notes/tools, kurisu/notes/tools_links, webapp/backend/routers/journal, mai/tools, kurisu/notes/ai, marin/tools_stats, kurisu/tutor, kurisu/notes/git_sync, coordinator/main, lucy/tools. Já conferidos sem lacuna: kaguya/agent, komi/tools_stats.
- `agents/kurisu/counsel.py` e `agents/nami/toolset.py`: comentários (16/dez)
- `agents/journal/values.py`: comentários (16/dez)
- `agents/journal/emotion_patterns.py`: comentários (16/dez)
- `agents/kurisu/violet_context.py`: comentários (16/dez)
- `agents/kurisu/emotion_analysis.py`: comentários (16/dez)
- `webapp/backend/routers/travel.py`: comentários (16/dez)
- `agents/kurisu/notes/templates.py`: comentários (16/dez)
- `agents/kurisu/notes/tools_links.py`: comentários (16/dez)
- `agents/kurisu/notes/tools.py`: comentários (16/dez)
- docstrings faltantes em marin/tools_stats, notes/git_sync, notes/ai, yato/tools, yato/tools_mobility; `routers/journal.py` conferido (100% docstring, sem edição) (16/dez)
- `agents/komi/tools_categories.py`: comentários (16/dez)
- `agents/komi/tools_interactions.py`: comentários (16/dez)
- `agents/kaguya/focus_achievements.py`: comentários (16/dez)
- `agents/kaguya/tools_logbook.py`: comentários (16/dez)
- agents/journal/tools_unsaid.py: comentários (filtros opcionais, transação com Komi, SAVEPOINT)
- agents/komi/toolset.py: comentários (ordem invertida em relate_person, wrappers)
- agents/nami/tools_shopping.py: comentários (resolução de lista, transação atômica do finish_shopping)
- agents/nami/tools_credit_cards.py (1ª metade): comentários + docstring de get_card_debt_summary corrigida (dívida é acumulada, não do ciclo)
- agents/nami/tools_credit_cards.py (2ª metade): comentários em pagamento de fatura, avalanche e custo do mínimo
- agents/kurisu/rag_local/exporters.py: conferido; CORRIGIDO exportar_financas (tipo vem com inicial maiúscula, filtro minúsculo retornava vazio) + comentário stale em nami/schema_pg.sql
- agents/kurisu/notes/ai.py: comentários (limites, anti-injection, intercalação, candidatas numeradas)
- agents/kurisu/notes/git_sync.py: conferido (docstring de módulo cobre ciclo, config e regras; AGENTS.md do Caderno idem) — sem edição
- agents/lucy/tools.py: comentários (anti-injeção IMAP, retry, validação de saída do Gemini, digest); corrigido comentário que prometia nova tentativa de criar tabela (não existe)
- agents/marin/tools_stats.py: conferido contra AGENTS.md da Marin (docstring de módulo, funções puras, comentários) — sem edição
- agents/yato/tools_mobility.py: comentários (ordem canônica, chave cidade+UF, cascata da estratégia, escopos de cobertura)
- agents/yato/tools.py: comentários (órfãos de datas, snapshot só na transição, prontidão, estorno atômico)
- agents/kurisu/tutor.py: comentários (transação única, intervalo da nota, maestria anterior); mai/tools.py e coordinator/main.py: 0 funções sem docstring (conferido)
- agents/komi/AGENTS.md: relido contra o código — 34 tools do TOOLS = 34 documentadas (sem sobra nem falta); módulos listados existem (komi_sync removido citado como histórico; komi_testing vive em tests/agents)
- webapp/frontend/src/pages/kaguya/components/NewTaskModal.tsx: comentários na criação em etapas (precedência campo × título, PATCH posterior); Today.tsx conferido (cabeçalho cobre)
- agents/mai/tools.py: comentários em set_episode_watched e set_season_watched (rewatch por ciclo, COUNT, fuso, cumulativo)
- agents/mai/tools.py: comentários em get_currently_watching e start_rewatch; list_series e search_series conferidas (já comentadas)
- frontend nami: CardForm.tsx e Recurring.tsx comentados
- frontend: BulkBar.tsx (kaguya) e WatchlistScreen.tsx (mai) comentados
- frontend: CatalogScreen (mai), CounselThread (violet), BriefingCard (komi) comentados
- frontend mai: corrigido toISOString().slice(0,10) (UTC) → todayISO()/isoDate() em 5 arquivos (regra UTC-3 do CLAUDE.md); UpcomingScreen comentada; StatsScreen já documentada
- frontend mai: AddSeriesModal, TweaksModal comentados
- frontend: Today.tsx (kaguya) e Inbox.tsx (avisos) comentados
- frontend kaguya: TaskList.tsx comentado
- frontend: MonthGrid (kaguya), PayModal (nami) comentados
- testes frontend rodados em container node:22 (docker run ... vitest): nami+mai 126/126 ok; kaguya/komi/violet = 3 arquivos falham IGUAL no baseline 2a316c1 (pré-existentes, não causados pelas edições)
- frontend: yato HomeScreen, kaguya CalendarSide comentados
- frontend: VioletShell, FocusViews comentados; GoalModals, TaskWidgets, AkaneShell, DesignShell conferidos (cabeçalho + comentários suficientes)
- AGENTS.md × código: symlinks CLAUDE/GEMINI íntegros em todas as pastas; toolsets de akane/marin/mai/nami/yato/frieren/journal/lucy/komi/kaguya conferidos por AST — toda tool de TOOLS é citada no AGENTS.md do agente (journal usa a forma abreviada create/update/delete_emotion_log); contagens kaguya 113 e komi 34 batem
- testes backend (venv no scratchpad, sem banco): 3766 passed, 19 failed = mesmo conjunto do baseline 2a316c1 (todos por falta de Postgres/rotas). Regressão MINHA achada e corrigida: comentário '-- Upsert' dentro do SQL de set_schedule_override quebrava o mock de test_kaguya_schedule (movido para comentário Python). 11 ERRORs extras só na suíte cheia são testes de banco que pulam isolados (dependem de ordem/ambiente), não de código
- AUDITORIA OBJETIVA FINAL (varredura por AST/regex em todo o código): (1) backend Python (agents, coordinator, mcp_servers, notifications, scheduler, scripts, webapp/backend, hermes, services, claude_ai): 0 módulos sem docstring, 0 funções públicas ≥4 linhas sem docstring, 0 funções ≥25 linhas sem docstring E sem comentário; (2) frontend .ts/.tsx ≥40 linhas: 0 sem comentário de cabeçalho, 0 arquivos ≥150 linhas com <6 comentários; (3) AGENTS.md: todo pacote de agents/ tem AGENTS.md (+ symlinks), toda tool dos toolsets é citada, todo módulo .py de agents/ aparece no AGENTS.md do agente ou do repo (showtimes/*, git_scope, ai_merge confirmados nos AGENTS.md próprios)
- testes frontend CONSERTADOS (suíte inteira: 159 arquivos / 1810 testes verdes, rodando no container node:22 com o repo montado). Causas das 47 falhas, todas de teste (nenhuma de código): (1) mocks desatualizados — `kurisuApi.itemMentions` ausente em akane/frieren/marin, `unsaidOfDay` na Violet, `writeOrQueue` (fila offline) em Calendar/Eisenhower, `kind:'auto'` no createColumn do Kanban, `cycle`/`is_reread` no Desfazer da sessão da Frieren; (2) dependência de relógio/fuso — Komi congela `Date`, `vite.config.ts` agora fixa `TZ=America/Sao_Paulo` no vitest, `visibleRange` sem offset fixo; (3) paleta do DS: o Enter dependia do hover residual de testes anteriores, agora o teste fixa a seleção com `hover`.
- testes backend, ERRORs/falhas EXPLICADOS: 19 failed + 23 errors na suíte cheia são todos `psycopg2.OperationalError` (sem Postgres neste ambiente: host `personal-agent-makimadb-k3bxg9` não resolve / 127.0.0.1:1 recusa). Rodados isolados, os mesmos arquivos só pulam (skip por banco indisponível). Nenhum é defeito de código; precisam de Postgres para rodar de verdade (VPS/CI com banco).
- frontend lote de menor densidade (leitura integral de cada arquivo, comentários no porquê): design/views/Home.tsx, akane/components/SessionEditor.tsx, avisos/screens/Senders.tsx, nami/components/AccountForm.tsx. Cuidado aprendido: comentário dentro de JSX tem de ser {/* */} (// viraria texto na tela). tsc e vitest (akane/avisos/nami/design) verdes.
- frontend lote 2 (lido inteiro): akane/components/FavoritesPicker, AddToListModal (akane e marin), akane/screens/Films. tsc + vitest akane/marin verdes.
- frontend lote 3 (lido inteiro): marin/components/FavoritesPicker, akane/components/CatalogEditor, ListForm (akane e marin), avisos/screens/Channels. tsc + vitest akane/marin/avisos verdes.
- lote 4 (lido inteiro): kaguya/screens/Stats, frieren/components/Shelves, marin/screens/Diary, marin/components/AddAnimeForm; backend: notifications/prefs.py, notifications/sanitize.py, agents/frieren/goal_provider.py (comentários inline no porquê; py_compile e pytest -k notif/goal/frieren verdes).
- lote 5 (22 .py sem '#': 7 feitos): komi_provider de kurisu/akane/frieren/nami, kaguya/tools_contexts, kurisu/notes/git_scope (comentários inline no porquê; py_compile + doctest ok; pytest do subconjunto: só as falhas de banco já conhecidas). Faltam desses 22: akane/tools_showtimes, journal/chat_tools, komi/tools_notes, kurisu/caderno_tools, kurisu/notes/ai_merge, links, session_sync, rag_local/querylog, kurisu/revisao_hermes, marin/toolset, scripts (3), webapp/backend (chat_store, routers/notifications, routers/rag).
- lote 6 (mais 4 dos 22 .py sem '#'): akane/tools_showtimes, marin/toolset, journal/chat_tools, kurisu/revisao_hermes (py_compile + pytest do subconjunto). Total dos 22: 11 feitos; faltam 11 (komi/tools_notes, kurisu/caderno_tools, notes/ai_merge, links, session_sync, rag_local/querylog, scripts x3, webapp/backend x3).
- lote 7 (mais 4 dos 22): kurisu/notes/ai_merge, links, session_sync, rag_local/querylog (py_compile + pytest -k kurisu/notes/rag). 15 dos 22 feitos; faltam 7: komi/tools_notes, kurisu/caderno_tools, scripts x3 (akane_sessoes, lucy_newsletter_backfill, rename_kurisu_folders), webapp/backend (chat_store, routers/notifications, routers/rag).
- lote 8: komi/tools_notes, kurisu/caderno_tools. 17 dos 22 feitos; faltam scripts x3 e webapp/backend (chat_store, routers/notifications, routers/rag).
- lote 9: webapp/backend (chat_store, routers/notifications, routers/rag), scripts (akane_sessoes, lucy_newsletter_backfill, rename_kurisu_folders). 22 dos 22 .py sem nenhum # agora têm comentários.
- lote 10: qmd, sync_gcal_mirror, send_kaguya_due_reminders, push_store, akane/showtimes/{models,sources}, migrate_central_avisos (7 dos de densidade 0%). Faltam ~187 arquivos <5% (a maioria já com docstrings; medida só conta linhas #//).
- lote 11: smoke de rotas (rag/hooks públicas), tools_dependencies. Suítes completas re-rodadas: front 1810 ok; back 3766 passed, 19 failed/23 errors só de Postgres.
