---
description: "Tarefas da spec 080 — Caderno da Kurisu"
---

# Tasks: Caderno da Kurisu

**Input**: `specs/080-kurisu-caderno/` — [plan.md](plan.md), [spec.md](spec.md), [data-model.md](data-model.md), [research.md](research.md), [contracts/api.md](contracts/api.md), [contracts/note-format.md](contracts/note-format.md), [quickstart.md](quickstart.md)

**Tests**: incluídos só onde o risco é alto e o custo é baixo: motores puros (`mdparse`, `paths`, `merge3`, sync de seções), concorrência, rotas e o motor TS. Não é TDD estrito.

**Organization**: por história de usuário. A **fatia 1 = Fases 1–3 (US1)** é o MVP e está detalhada ao máximo; as demais fases estão em nível de épico (cada uma vira tarefas finas quando a fatia anterior fechar).

## Format: `[ID] [P?] [Story] Descrição com caminho`

- **[P]**: pode rodar em paralelo (arquivos diferentes, sem dependência pendente)
- **[Story]**: US1…US6 (história da spec)
- Paths: backend em `agents/kurisu/notes/` e `webapp/backend/`; frontend em `webapp/frontend/src/`

---

## Phase 1: Setup (estrutura compartilhada)

- [X] T001 Criar o subpacote `agents/kurisu/notes/` com `__init__.py` e um `CLAUDE.md` inicial (escopo, regra "texto cru é a fonte", como rodar os testes), e registrar o subpacote na árvore de arquivos do `CLAUDE.md` da raiz
- [x] T002 [P] Criar `tests/agents/__init__.py` e `conftest.py` (fixture de conexão ao Postgres de teste reaproveitando o padrão dos testes da Komi; `ensure_schema(force=True)` e limpeza das tabelas `kurisu_*`) — _feito de outro jeito: `tests/agents/__init__.py` + `tests/agents/db_testing.py` (`banco_temporario`) servem de fixture; não precisou de `conftest.py`_
- [X] T003 [P] Mover os arquivos do protótipo para a camada do DS: `webapp/frontend/src/pages/design/views/notebook/{editor,livePreview,commands,completions}.ts` → `webapp/frontend/src/design/ui/note-editor/` e `notebook.css` → `note-editor.css` (classes `.nb-*` viram `.ds-note-*`, seletor raiz `.ds-note-editor`); manter `git mv` para preservar histórico
- [X] T004 [P] Mover `webapp/frontend/src/pages/design/views/notebook/text.ts` e `text.test.ts` → `webapp/frontend/src/design/core/notes.ts` e `notes.test.ts` (TS puro, sem React/DOM) e ajustar os imports do protótipo
- [X] T005 Ajustar `webapp/frontend/src/pages/design/views/LabNotebook.tsx` para consumir `src/design/ui/note-editor/` e `core/notes.ts` (o laboratório continua funcionando como referência) e rodar `npm test` + `npm run audit:design` para garantir que a mudança de pasta não quebrou nada

---

## Phase 2: Foundational (bloqueia todas as histórias)

**⚠️ CRÍTICO**: nenhuma história começa antes desta fase.

- [X] T006 Escrever `agents/kurisu/notes/schema_pg.sql` com as tabelas da fatia 1 (`kurisu_notes`, `kurisu_folders`, `kurisu_note_tags`, `kurisu_note_versions`), índice único parcial de `path` entre não apagadas, GIN em `search_vec`, índices de `updated_at`/`title_norm` — tudo idempotente (`IF NOT EXISTS`), conforme `data-model.md`
- [X] T007 Escrever `agents/kurisu/notes/schema.py` com `ensure_schema(force=False)` (lock consultivo, caminho rápido, espera após falha) copiando o padrão de `agents/komi/schema.py` com chave de lock própria
- [X] T008 [P] Implementar `agents/kurisu/notes/paths.py` (motor PURO): `normalize(text)` (minúsculo sem acento), `split_path`, `join_path`, `folder_of`, `safe_filename` (caracteres proibidos → `-`, nomes reservados, colisão → ` (2)`), `validate_path` (sem `..`, `\`, controles, vazio, até 240 chars) e `unique_path(existing, wanted)`
- [X] T009 [P] Implementar `agents/kurisu/notes/mdparse.py` (motor PURO) — fatia 1: `parse_frontmatter`/`strip_frontmatter` (R3: preserva bloco cru), `extract_title`, `extract_tags` (regex idêntica ao `TAG_RE` do TS; ignora código, URL, wikilink, `# Título`, número puro), `strip_code`, `plain_text`, `word_count`, `preview`, `outline` (H1–H3 fora de código, com offset)
- [X] T010 [P] Testes de `paths.py` em `tests/agents/test_paths.py` (acentos, `/` e `:` no título, colisão, caminho malicioso `../x`, nomes reservados)
- [X] T011 [P] Testes de `mdparse.py` em `tests/agents/test_mdparse.py` usando os **mesmos casos** do `notes.test.ts` (extrair os casos para `specs/080-kurisu-caderno/fixtures/mdparse_cases.json`, consumido por pytest e vitest — teste de paridade TS × Python)
- [X] T012 Adicionar o teste de paridade em `webapp/frontend/src/design/core/notes.test.ts` lendo `fixtures/mdparse_cases.json` (mesmo conteúdo esperado do T011) e fazer ambos passarem
- [X] T013 Implementar `agents/kurisu/notes/tools.py` — **núcleo de persistência**: `_content_hash`, `_index_note(cur, note_id, body)` (recalcula `title`, `title_norm`, `search_text`, `search_vec`, `word_count`, `frontmatter` e `kurisu_note_tags` na MESMA transação), `_snapshot(cur, note_id, source)` (regra R7: ≥10 min, mudança de origem ou antes de restaurar), todas as funções devolvem `{"status": "ok"|"error"|"conflict", ...}`

**Checkpoint**: schema aplicado, motores puros testados e paridade TS × Python verde.

---

## Phase 3: User Story 1 — Escrever e organizar notas num caderno meu (P1) 🎯 MVP

**Goal**: criar/editar/buscar/organizar notas com live preview, pastas e tags, versões, lixeira, conflito e fila offline, numa página `/kurisu`.

**Independent Test**: roteiro da fatia 1 do `quickstart.md` (criar em `Faculdade/Cálculo/`, recarregar, buscar sem acento, lixeira, versões, duas abas = conflito, offline).

### Backend

- [X] T014 [US1] Em `agents/kurisu/notes/tools.py`: `create_note(title, folder, body, template)` (caminho único via `paths.unique_path`, cria pasta implícita, indexa, devolve `Note`), `get_note(id)`, `list_notes(folder, tag, q, untagged, pinned, limit, offset)` com ordenação fixadas → `updated_at`
- [X] T015 [US1] Em `tools.py`: `update_note(id, body_md, base_hash, title, pinned, source)` com concorrência otimista — `base_hash` ≠ `content_hash` cria cópia `Título (conflito AAAA-MM-DD HHmm).md` na mesma pasta e devolve `status:"conflict"` sem tocar na original (R6); caso normal: snapshot (T013), `_index_note`, `updated_at`
- [X] T016 [US1] Em `tools.py`: `move_note(id, folder, title)` (valida caminho, mantém `kurisu_note_versions`; reescrita de links fica para US2 — por ora devolve `rewritten_links: 0`) e `pin_note`
- [X] T017 [US1] Em `tools.py`: lixeira — `delete_note` (seta `deleted_at`), `list_trash`, `restore_note` (volta à pasta; colisão ganha ` (2)`), `purge_note` (só na lixeira; apaga tags/versões)
- [X] T018 [US1] Em `tools.py`: versões — `list_versions(id)` e `restore_version(id, version_id, base_hash)` (a versão atual vira snapshot antes de restaurar, origem `restore`); política de retenção (90 dias, depois 1 por dia) em `prune_versions()` chamada por um job leve ao final da fatia
- [X] T019 [US1] Em `tools.py`: `get_tree()` (pastas implícitas + `kurisu_folders` vazias, com contagem incluindo subpastas; árvore de tags com contagem por nota única; `counts: {all, untagged, trash}`), `create_folder`, `rename_folder` (atualiza `path` das notas dentro numa transação), `delete_folder` (exige `confirm`, notas vão para a lixeira)
- [X] T020 [US1] Em `tools.py`: `search_notes(q)` (`plainto_tsquery('portuguese', normalize(q))` + snippet via `ts_headline` sobre `search_text`, fallback `LIKE`), `quick_find(q)` por `title_norm` e `home()` (recentes + fixadas + contagens)
- [X] T021 [P] [US1] Testes de `tools.py` em `tests/agents/test_tools.py`: criar/ler/listar, colisão de caminho, **conflito de edição** (duas escritas com o mesmo `base_hash` → uma vence, a outra vira cópia, nada perdido), snapshots (10 min e troca de origem), lixeira/restauração, `rename_folder` atualiza caminhos, busca sem acento, `delete_folder` sem `confirm` recusa
- [X] T022 [US1] Criar `webapp/backend/routers/kurisu.py` com **todas** as rotas da fatia 1 de `contracts/api.md` (modelos Pydantic para os bodies, `Depends(require_user)` em todas, `_check_result` nos erros de regra, `status:"conflict"` repassado como 200) e registrar em `webapp/backend/main.py` com prefixo `/api/kurisu`
- [X] T023 [US1] Em `webapp/backend/idempotency.py`: incluir `POST /api/kurisu/notes` e `PATCH /api/kurisu/notes/{id}` na lista de rotas idempotentes (ajustar a regex e o suporte a PATCH, se o middleware só aceita POST hoje)
- [X] T024 [P] [US1] Testes da API em `tests/routers/test_kurisu_router.py` com `TestClient`: 401 sem sessão em todas as rotas, ciclo criar → editar → conflito → mover → apagar → restaurar, `Idempotency-Key` repetido não duplica, `base_hash` ausente = 422

### Frontend — editor no Design System

- [X] T025 [US1] Expor o componente `NoteEditor` em `webapp/frontend/src/design/ui/note-editor/index.tsx` e exportá-lo em `design/ui/index.ts`: props `value`, `onChange(text)` (debounce 600 ms), `onTag`, `onOpenLink`, `data` (notas, tags, pessoas, refs para o autocomplete), `placeholder`, `compact` (versão curta para os formulários dos agentes), `tooltipParent`; um `EditorState` por `noteKey` (preserva o desfazer); nunca chama a rede
- [x] T026 [P] [US1] Teste de componente `webapp/frontend/src/design/ui/note-editor/note-editor.test.tsx`: monta, digita, `onChange` dispara com debounce, troca de `noteKey` preserva desfazer, `compact` não mostra a cápsula — _7 testes: monta, debounce, cursor não é edição, troca de nota preserva o desfazer, `replaceText` sem `onChange`, `format`, `FormatBar`_
- [x] T027 [P] [US1] Documentar o `NoteEditor` em `webapp/docs/DESIGN_SYSTEM.md` (props, regras: sem rede, texto cru, acento por `AgentScope`) e exibir na rota `/design` (aba Componentes), atualizando `src/design/conformance.json`
- [X] T028 [US1] Registrar o agente Kurisu no DS: `agents.json` (`status: "active"`, rota `/kurisu`), `design/art/kurisu.css` (arte padrão com hue 225 até o dono escolher), `lib/agentTabs.ts`, `conformance.json` (`migrating`) e `npm run tokens`; **antes**, perguntar ao dono a direção de arte da página (AskUserQuestion, pergunta única — R13)

### Frontend — página `/kurisu`

- [X] T029 [US1] Criar `webapp/frontend/src/pages/kurisu/types.ts` (espelha `NoteSummary`, `Note`, `FolderNode`, `TagNode`, `TreeResponse`) e `kurisuApi.ts` (objeto de API do domínio: `home`, `tree`, `list`, `get`, `create`, `update`, `move`, `remove`, `restore`, `purge`, `versions`, `restoreVersion`, `trash`, `search`, `quick`, pastas; **nunca** `fetch` solto) usando `api.*` de `lib/api.ts`
- [X] T030 [US1] Criar `webapp/frontend/src/lib/notesOffline.ts` reaproveitando `design/core/offlineQueue.ts`/`lib/offlineWrites.ts`: `writeOrQueue` para `create`/`update` de nota com `Idempotency-Key`; ao reconectar, reenviar na ordem e tratar `status:"conflict"` mostrando o aviso
- [X] T031 [US1] Criar `webapp/frontend/src/pages/kurisu/KurisuShell.tsx` sobre `AppShell` do DS (agente `kurisu`), com roteamento por hash (`#nota/<id>`, `#lixeira`, `#busca`), registrar `<Route path="/kurisu/*">` em `webapp/frontend/src/App.tsx` **antes** do catch-all `/*`, e as abas do celular em `lib/agentTabs.ts`
- [X] T032 [P] [US1] `pages/kurisu/screens/Home.tsx`: recentes, fixadas, "Nova nota" (CTA primário) e os quatro estados (carregando/vazio/erro/dados) com `LoadingState`, `EmptyState`, `ErrorState`
- [X] T033 [US1] `pages/kurisu/screens/Notes.tsx` + `components/FolderTree.tsx` + `components/TagTree.tsx` + `components/NoteList.tsx`: as 3 colunas do protótipo (pastas principais, tags secundárias e recolhíveis, lista, canvas), filtro por pasta/tag/busca, criar nota na pasta atual, modo foco (Ctrl+\\), faixa de informações/sumário, celular em telas sucessivas (pastas → lista → nota)
- [X] T034 [US1] `pages/kurisu/components/NoteView.tsx`: liga `NoteEditor` ao `kurisuApi` — carrega a nota, autosave 1 s via `notesOffline`, indicador "Salvo / Salvando / Offline", tratamento de `conflict` (aviso com link para a cópia), fixar, mover (diálogo de pasta com `Field`), excluir com `confirm()` + `toast` com Desfazer
- [X] T035 [P] [US1] `pages/kurisu/components/VersionsPanel.tsx`: lista de versões com origem e data, pré-visualização e "Restaurar esta versão" com confirmação
- [X] T036 [P] [US1] `pages/kurisu/screens/Trash.tsx`: lixeira com restaurar e excluir definitivamente (`confirm()` explícito: "não dá para desfazer")
- [X] T037 [P] [US1] `pages/kurisu/components/QuickSwitcher.tsx` (Ctrl+O, por título via `/quick`) e comandos na paleta Ctrl+K (`design/ui/palette.tsx`): Nova nota, Ir para nota, Lixeira
- [X] T038 [US1] `pages/kurisu/kurisu.css` (só complementos `.ku-*` com tokens `--ds-*`); conferir contraste e o comportamento do chrome que some ao digitar, em claro/escuro e < 640 px
- [x] T039 [P] [US1] Testes `pages/kurisu/KurisuShell.test.tsx`: renderiza os 4 estados, filtra por pasta e por tag, criar nota chama a API, conflito mostra aviso, offline enfileira — _conflito e fila offline ficam em `lib/saver.test.ts` (motor da gravação); o teste do shell cobre estados, filtros e criação_

### Fechamento da fatia 1

- [X] T040 [US1] Rodar `npm run audit:design`, `npm test`, `impeccable detect --json` nos arquivos novos, `pytest agents/kurisu/notes webapp/backend/tests -k kurisu`; corrigir até passar (as 7 falhas pré-existentes da suíte completa não contam)
- [X] T041 [US1] Atualizar documentação da fatia: `docs/referencia/POSTGRES.md` (4 tabelas), `webapp/docs/API.md` (`/api/kurisu`), `webapp/docs/FRONTEND.md` (`KurisuShell`), `agents/kurisu/CLAUDE.md` e `agents/kurisu/notes/CLAUDE.md` (a Kurisu deixa de ser só leitura), árvore do `CLAUDE.md` da raiz, linha em `ROADMAP.md`, `CHANGELOG.md` `[Unreleased]`, `src/design/conformance.json` + `npm run audit:design -- --report`
- [X] T042 [US1] Verificação no navegador seguindo o `quickstart.md` da fatia 1 (claro/escuro, 1440 e 390 px) e antes/depois em prints

**Checkpoint**: US1 entregue e testável sozinha — MVP.

---

## Phase 4: User Story 2 — Links e backlinks (P2) — *épico*

**Goal**: `[[links]]`, backlinks, menções sem link, renomear sem quebrar, `@` (Komi), `/` (agentes), modelos e nota do dia.

- [x] T043 [US2] Estender `mdparse.py` e `core/notes.ts` com `[[Nota]]`/`[[Nota|apelido]]`/`[[Nota#Título]]`/`![[embed]]`, `@[Nome](komi:id)`, `[Rótulo](agente:tipo:id)`, `- [ ]`, e atualizar `fixtures/mdparse_cases.json` (paridade)
- [x] T044 [US2] Adicionar a tabela `kurisu_note_links` e `kurisu_note_refs` em `schema_pg.sql`; `_index_note` passa a gravar links (resolvendo por título/caminho; `target_id` NULL se ainda não existe) e refs; ao criar/renomear uma nota, reresolver links pendentes
- [x] T045 [US2] `tools.py`: `backlinks(id)`, `unlinked_mentions(id)`, `link_mention`, `suggest_notes(q)` e **reescrita de links no `move_note`** (fora de blocos de código; transacional; devolve `rewritten_links`)
- [x] T046 [P] [US2] `agents/kurisu/komi_provider.py` (`LINK_TYPES` com `kurisu_note`) e `sync_people(cur, "kurisu_note", id, person_ids)` dentro de `update_note` em SAVEPOINT
- [x] T047 [US2] Rotas da fatia 2 em `routers/kurisu.py` e `kurisuApi.ts`: `backlinks`, `unlinked`, `link-mention`, `suggest`, `daily`, `templates`
- [x] T048 [US2] Frontend: autocomplete `[[` (notas do servidor), `@` (`/api/journal/people/suggest`), `/` (`/api/journal/refs/*`), clique em `[[link]]` abre/cria a nota, painel de backlinks e menções em `NoteView`, modelos, nota do dia e seletor
- [x] T049 [P] [US2] Testes: renomear com 20 referências deixa 0 links quebrados (SC-004), link dentro de código não conta, nota criada resolve links pendentes, `sync_people` chamado

## Phase 5: User Story 3 — Resenhas dos agentes no Caderno (P2) — *épico*

**Goal**: nota como fonte do texto de Frieren, Akane, Marin, Mai e Komi, com sessões e marcações sincronizadas.

- [x] T050 [US3] `schema_pg.sql`: `kurisu_note_entities` (únicos por item e por nota) e `kurisu_entity_sync_log`; `mdparse.py`: `extract_sections`, `parse_session_date` (formatos de `note-format.md`), `render_sections` *(fatia 3: feito — `sections.py` no lugar de `mdparse.py`)*
- [x] T051 [US3] `agents/kurisu/notes/entities.py`: `link_entity`, `get_item_note`, `write_item_text` (agente → nota, cria a nota na pasta do tipo com frontmatter e faixa) e `read_item_text`; sync nota → campos em SAVEPOINT dentro de `update_note`, idempotente e **sem apagar** (FR-022) *(feito: `entities.py`; `push` no lugar de `write_item_text`)*
- [x] T052 [P] [US3] Testes de propriedade do sync em `tests/test_entities.py`: aplicar N vezes = mesmo estado, seção sumida não apaga sessão, data inválida preservada como texto livre, conflito nota × agente gera cópia *(feito: `tests/agents/test_kurisu_sections.py` e `test_kurisu_entities_db.py`)*
- [x] T053 [US3] Frieren: `agents/frieren/notes_bridge.py` (resenha → `## Resenha`, `session_notes` → `### data`, `book_bullets` ↔ `## Marcações` com cor e página) e `pages/frieren/screens/BookDetail.tsx` passa a usar `NoteEditor` na seção "Resenha"; formulário de sessão com `NoteEditor compact` *(Frieren feito; formulários de sessão com o editor: `pages/kurisu/components/SessionTextField.tsx` — Frieren (`LogForm`, `SessionEditor`), Akane (`LogForm`, `SessionEditor`), Marin (`LogForm`) e Mai (`LogWatchModal`))*
- [x] T054 [P] [US3] Akane: `notes_bridge.py` (`movies.notes`, `movie_watch_logs.review`, importação do Letterboxd entra como `### data` sem duplicar por `letterboxd_uri` + data) e `MovieDetail.tsx`/`SessionEditor.tsx` *(3b: feito — ponte, ganchos e `ItemNoteField` em `MovieDetail`; a nota só nasce quando há anotação ou review; `SessionEditor` segue com `textarea`)*
- [x] T055 [P] [US3] Marin: `notes_bridge.py` (`anime.notes`, `watch_logs.notes`) e `AnimeDetail.tsx`/`LogForm.tsx` *(3b: feito — `anime.notes` ↔ `## Resenha`; não carimba `local_updated_at`; `LogForm` segue com `textarea`)*
- [x] T056 [P] [US3] Mai: `notes_bridge.py` (`series.notes`, `series_watch_logs.review`) e telas de detalhe/log *(3b: feito — `series.notes` ↔ `## Resenha`; campo em cartão com as cores da Mai e `ToastHost` no `MaiShell`; formulário de sessão segue com `textarea`)*
- [x] T057 [P] [US3] Komi: `notes_bridge.py` (anotações da pessoa ↔ `## Anotações`) e a aba Anotações do perfil *(3c: feito — lista por tipo com marcador de espaço; só anotações ativas; `merge_notes` preserva texto livre; a aba segue estruturada e ganhou "Abrir no Caderno", sem editor embutido para não haver duas telas de edição do mesmo dado)*
- [~] T058 [US3] `scripts/migrate_kurisu_notes.py`: cria as notas a partir dos textos atuais de cada agente (dry-run por padrão, `--apply` grava, idempotente, relatório por agente, sem alterar o que o agente guarda) *(feito: `scripts/migrate_kurisu_notes.py` itera `BRIDGES` e usa `bridge.candidates`; Frieren, Akane, Marin e Mai aplicadas no VPS; Komi sem nada a migrar no VPS, `--apply` não rodado)*
- [x] T059 [US3] Faixa do item (`EntityBar`) em `NoteView`, "Abrir no Caderno" nas páginas dos agentes, `note_id` nas respostas de detalhe e rotas `items/{agent}/{type}/{id}/note|section` *(feito: `EntityBar`, "Abrir no Caderno", `note_id`, rotas `items/…`)*
- [x] T060 [US3] Tools do Hermes que escrevem resenha/anotação passam a gravar na nota (`agents/*/toolset.py` + skills), atualizar o `CLAUDE.md` de cada agente tocado e documentar o fluxo cross-domain (princípio I) *(Frieren: já coberto, as tools passam por `_after_local_change`; `anotar_no_item` em `agents/kurisu/item_note_tools.py`, registrada só no domínio `kurisu` do host MCP, com skills dos 5 domínios atualizadas)*

## Phase 6: User Stories 4 e 5 — Espelho Git e anexos (P3) — *épico*

- [x] T061 [US5] `kurisu_attachments` + `attachments.py` (GCS `caderno/anexos/`, 20 MB, imagem/PDF, dedup por sha256), rotas `POST/GET /attachments`, colar/arrastar no `NoteEditor` insere `![[anexos/…]]`
- [x] T062 [US4] `kurisu_git_state` + colunas `git_blob_sha`/`git_synced_hash`; `merge3.py` (merge 3 vias por linha) com testes; `git_sync.py` (Git Data API, pull/push, importação inicial do vault, ignora `.obsidian/`)
- [x] T063 [US4] Job `notes_git_sync` em `scheduler/registry.py` + `jobs.py` (5 min, alerta em falha), rotas `sync`, `sync/run`, `sync/connect` e tela de sincronização (estado, último erro, conflitos, "Sincronizar agora")
- [x] T064b [US4] Fatia 5b — operar o espelho de dentro do Caderno: escopo por pasta (`NOTES_GIT_INCLUDE`/`READONLY`, `git_scope.py`), `GET /sync/preview` (somente leitura), pendentes, histórico (schema v6), `*.excalidraw.md` ignorado; indicador `SyncChip` no topo, diálogo com abas Pendentes/Prévia/Atividade e ponto de "não sincronizada" na lista
- [x] T064c [US4] Fatia 5c — conflito se resolve sozinho: `agents/kurisu/notes/ai_merge.py` (Gemini junta as duas versões + travas determinísticas), tabela `kurisu_merges` (schema v7, originais por 60 dias), `restore_merge`, rota `POST /sync/merges/{id}/restore`, bloco "A IA juntou N notas" no `SyncDialog` com Versão do Caderno/Obsidian; `NOTES_AI_MERGE=off` desliga; falha da IA cai na cópia de conflito
- [x] T064 [P] [US4] Testes de `git_sync` com cliente GitHub mockado: pull/push, ref adiantado, conflito, anexos grandes ficam só no GCS; guia do plugin Obsidian Git em `docs/referencia/`

## Phase 7: User Story 6 — IA da Kurisu nas notas (P3) — *épico*

- [x] T065 [US6] Exporter `export_caderno` em `agents/kurisu/memory/exporters.py` (registrado em `EXPORTERS`, exclui caminhos já cobertos pelo corpus da wiki)
- [x] T066 [US6] `agents/kurisu/notes/ai.py` + `KURISU_MODEL` em `models.py`: `ask(question)` (RAG + fallback tsvector, citações que abrem a nota, "não encontrei" sem base) e ações `summary|links|tags|tasks` sempre como **proposta**; rotas `ask` e `notes/{id}/ai/*`; "extrair tarefas" cria na Kaguya só após aceite
- [x] T067 [US6] UI "Perguntar" (Início) e painel de propostas na nota; as 5 tools do Caderno (`agents/kurisu/caderno_tools.py`, registradas só no host MCP — o `kurisu_agent` ADK segue somente leitura) ganham `criar_nota`, `anexar_na_nota`, `anexar_na_nota_do_dia`, `buscar_notas`, `ler_nota` + `hermes/skills/kurisu-caderno/SKILL.md`

## Phase 8: Polish e fechamento

- [x] T068 [P] Estatísticas (`StatsPage`): notas criadas, palavras escritas, mais linkadas, órfãs e sequência; grafo local/global (carregado sob demanda)
- [x] T069 [P] Documentação final: `ROADMAP.md`, `docs/referencia/POSTGRES.md` (todas as tabelas), `agents/kurisu/CLAUDE.md`, `webapp/docs/*`, árvore do `CLAUDE.md`, `README.md`, `hermes/CLAUDE.md`
- [ ] T070 Bump PATCH da constituição (`.specify/memory/constitution.md`: Kurisu = base de conhecimento + caderno de notas) e `CHANGELOG.md` `[Unreleased]` → release conforme o fluxo de versionamento do `CLAUDE.md` — _constituição 2.0.1 feita; o corte da versão (CHANGELOG `[0.64.0]`, bump, tag) fica para depois da validação final (T071), para não taguear antes dos ajustes_
- [X] T071 Validação final com o `quickstart.md` de ponta a ponta e `impeccable critique` na página `/kurisu`

## Phase 9: Fatia 7 — cartões dos agentes e paridade nota ↔ item

- [x] T072 Correções de sincronização (7.0): sessão de livro editada no webapp, resenha pelo modal Editar livro, `log_watch` da Mai no fuso UTC-3, `anotar_no_item` em pessoa como lista
- [x] T073 Cartões (7b): callouts `[!marcacoes]`/`[!sessoes]`/`[!anotacoes]` em `sections.py` + `design/core/noteBlocks.ts`, editor `blockCards.ts` (arrastar, ↑/↓, modal `CardDialog`), `scripts/migrate_kurisu_blocks.py`
- [x] T074 Paridade (7c): "Nota completa" nas páginas de livro/filme/anime/série/pessoa (`FullNoteField`, `itemNoteSync`) e cartão gerado "Interações" da Komi (`GENERATED_CARDS`)
- [x] T075a Id por linha nas marcações (`<!--q:ID-->`): editar o texto na nota atualiza a marcação da Frieren em vez de duplicar; `remove_quote` por id; marcador oculto no editor
- [x] T075b Rótulo da sessão: título `### data · local/episódio` (Akane local + acompanhantes, Marin `ep 11–12`, Mai `T2 E3–5`), chave data + rótulo, vários registros no mesmo dia deixam de ser juntados e bloqueados
- [ ] T075 7c restante: "Ligar a um item…", painel "Citado em", cartões "Cofre"/"Estantes"
- [ ] T076 7a (outra sessão, branch `claude/quizzical-kowalevski-db40be`): espaço Trabalho/Pessoal por pasta e ordem manual de pastas/tags

---

## Phase 9: Fatia 7a — Ordem e espaço da barra lateral

- [x] T072 Schema v9 (`kurisu_folder_prefs`, `kurisu_tag_prefs`, sem migração de dados) + motor puro (`rules.effective_space`, `folders_in_space`, `build_folder_tree/build_tag_tree` com ordem manual) e `tools.set_tree_order`/`set_folder_space`; renomear/mover/excluir pasta leva ou apaga as prefs
- [x] T073 Filtro `?space=all|personal|work` em notas, árvore, início, busca, ⌘K, estatísticas, grafo e perguntar; rotas `PUT /tree/order` e `PUT /folders/space`
- [x] T074 Frontend: arrastar pastas e tags (`@dnd-kit`, `lib/treeDnd.ts` puro + testes), "Mover para…", mover pasta para outra com confirmação, seletor Tudo·Pessoal·Trabalho no topo e seletor de espaço por pasta
- [x] T075 Docs (`notes/AGENTS.md`, `POSTGRES.md`, `API.md`, `FRONTEND.md`), `CHANGELOG.md` e verificação no navegador (desktop e 375 px)

## Dependencies & Execution Order

- **Fase 1 → Fase 2 → Fase 3 (US1)**: sequencial; US1 é o MVP.
- **US2 (Fase 4)** depende da US1; **US3 (Fase 5)** depende da US1 e do `NoteEditor` (T025); a **reconciliação** (T050–T052) vem antes das pontes por agente (T053–T057).
- **US4/US5 (Fase 6)** dependem só da US1 e do formato fixado em `contracts/note-format.md`; podem andar em paralelo à Fase 5 se houver braço livre.
- **US6 (Fase 7)** depende da US1 (e de US2 para sugerir links).
- **Fase 8** por último.

### Dentro da US1

- T006 → T007 → T013 → T014…T020 (mesmo arquivo `tools.py`, em sequência) → T022 → T023.
- Paralelos: T008, T009, T010, T011 (arquivos distintos); T021 e T024 (testes); T026, T027, T032, T035, T036, T037, T039 (arquivos distintos do frontend).
- T029 antes de qualquer tela; T025 antes de T033/T034; T030 antes de T034.

## Parallel Example: Fase 2

```text
T008 paths.py        T009 mdparse.py        (em paralelo)
T010 test_paths.py   T011 test_mdparse.py   (em paralelo, depois dos respectivos)
```

## Implementation Strategy

- **MVP = US1 (T001–T042)**: já é um caderno usável (pastas, tags, busca, versões, lixeira, conflito, offline) e destrava o editor para as outras páginas.
- **Entrega incremental**: cada fase fecha com checkpoint, commit próprio (`feat(kurisu): …`) e verificação do `quickstart.md`.
- **Regra de ouro**: texto cru é a fonte; qualquer derivação (tags, links, campos de agente) é reconstruível a partir dele.
