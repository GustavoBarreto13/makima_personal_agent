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
