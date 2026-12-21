# Tasks: Flashcards da Kurisu (spec 089)

Espelhado na Kaguya (projeto **Makima Project**, id `11`): tarefa-mãe **`#1034`**, subtarefas das fases **`#1035–#1041`**. `[P]` = pode rodar em paralelo.  
Fontes: [`spec.md`](spec.md) (o quê), [`plan.md`](plan.md) (como) e [`data-model.md`](data-model.md) (tabelas e IndexedDB).  
**Marco de migração definitiva do Anki:** conclusão da **Fase 5 (`#1040`)**.

> Regras transversais obrigatórias em todas as tarefas: zero streaks/culpa/cobrança (`AGENTS.md` § Acessibilidade cognitiva); datas em `America/Sao_Paulo` (`04:00` para fila de estudo, `00:00` para hábito na Kaguya); UI 100% no Design System Makima (`--ds-*`, `motion.css`, `impeccable`, `transitions-dev`, `transitions-polish`); `mcp==1.29.0` preservado; novas dependências validadas via `scan_dependencies`.

---

## Fase 0 — Fundação Postgres & Motor FSRS-6 / Scheduler v3 (`#1035`)

- [ ] T001 Criar pacote `agents/kurisu/cards/` com `__init__.py` e `AGENTS.md` (+ symlinks relativos `CLAUDE.md` e `GEMINI.md`)
- [ ] T002 Criar `agents/kurisu/cards/schema_pg.sql` (10 tabelas `anki_*` idempotentes de `data-model.md`, incluindo `client_rev_id` UUID e `anki_note_revisions`, mais seed dos NoteTypes nativos Basic/Reversed/Type-in/Cloze/Image Occlusion e preset Padrão) e registrar em `scripts/setup_schemas.py`
- [ ] T003 [P] Implementar motor puro **FSRS-6** em `agents/kurisu/cards/fsrs.py` (21 pesos $w_0 \dots w_{20}$, curva em lei de potência, *same-day*, *linear damping*, *mean reversion*, *post-lapse stability*, `Desired Retention`, fuzzing + Easy Days)
- [ ] T004 [P] Implementar espelho puro **FSRS-6** em `webapp/frontend/src/pages/kurisu/cards/core/fsrs.ts` (bit-a-bit idêntico ao Python)
- [ ] T005 Criar fixture compartilhada `tests/fixtures/fsrs6_golden.json` (vetores oficiais FSRS-6: 1ª revisão, same-day, acerto normal, acerto atrasado, lapse, modo 2 botões, fuzzing) e validar tanto em `tests/agents/test_kurisu_cards_fsrs.py` (pytest) quanto em `fsrs.test.ts` (Vitest)
- [ ] T006 [P] Implementar **Scheduler v3** puro em `agents/kurisu/cards/scheduler.py` (filas `learn`/`review`/`day_learn`/`new`, `learn_ahead_min`, virada `04:00 America/Sao_Paulo`, hierarquia `Pai::Filho`, siblings burying, leeches, ordenação por Retenção Decrescente e Modo Baixa Energia)
- [ ] T007 [P] Implementar espelho puro `webapp/frontend/src/pages/kurisu/cards/core/scheduler.ts` + testes unitários em pytest e Vitest
- [ ] T008 Implementar CRUD base e transações de revisão + Undo (`Ctrl+Z`) em `agents/kurisu/cards/tools.py` + testes `tests/agents/test_kurisu_cards_tools.py`

---

## Fase 1 — Importador `.apkg` (Kaishi 1.5k) + Mídia/Áudio + Leitura MCP (`#1036`)

- [ ] T009 Validar e adicionar dependências `zstandard` e `edge-tts` em `requirements.txt` (via `scan_dependencies`, preservando `mcp==1.29.0`)
- [ ] T010 Implementar `agents/kurisu/cards/media.py`: validação por magic bytes, upload deduplicado por SHA-256 no bucket `KURISU_ATTACHMENTS_BUCKET` (`cards/media/<sha[:2]>/<sha><ext>`, upload antes do `INSERT`), suporte a áudio/imagem/`_fontes`, e interface `TtsProvider` + `EdgeTtsProvider`
- [ ] T011 Implementar `agents/kurisu/cards/importer.py`: parser seguro de ZIP (anti zip-slip/zip-bomb), detecção `.anki21b` (`zstd` + decodificador Protobuf minimalista em Python puro) / `.anki21` / `.anki2`, leitura de schemas 18 e 11, dedup por `guid` (sem sobrescrever `kurisu_notes`), modo zerado FSRS-6 padrão + replay opcional de `revlog` SM-2 → FSRS
- [ ] T012 Implementar fluxo de importação em 2 passos (`preview` com `import_token` TTL 30 min → `commit`) + importador CSV/TSV básico
- [ ] T013 Criar router `webapp/backend/routers/kurisu_cards.py` (`Depends(require_user)` em todas as rotas): decks, presets, queue, review, review/undo, import/preview, import/commit e `/api/kurisu/cards/media/{filename}` autenticado + registrar em `webapp/backend/main.py`
- [ ] T014 Implementar `agents/kurisu/cards/templates.py` (parte de extração de texto limpo, furigana legível e listagem de `[sound:...]` / `<img>` para leitura pelo agente)
- [ ] T015 [P] Implementar primeiras tools MCP de **leitura** em `agents/kurisu/cards/mcp_tools.py`: `listar_decks_cards`, `inspecionar_notetype_cards`, `ler_deck_cards`, `buscar_cards`, `ler_card`, `listar_leeches_cards`, `estatisticas_cards`
- [ ] T016 Registrar `mcp_tools` no domínio `/mcp/kurisu` (`mcp_servers/makima/registry.py`) preservando o contrato de `agents/kurisu/toolset.py`
- [ ] T017 Criar suíte de testes com fixtures sintéticas `.anki21` e `.anki21b` (simulando Kaishi 1.5k com 2 áudios, `_font.woff2`, `<ruby>` e pitch accent): `tests/agents/test_kurisu_cards_importer.py` e `test_kurisu_cards_media.py`
- [ ] T018 Validar importação ponta a ponta de um `.apkg` real de japonês (Kaishi 1.5k) e checar contagem de notas/cards/áudios/mídia no GCS

---

## Fase 2 — Templates (Japonês + Áudio) & Tela de Revisão Overdrive (`/kurisu/cards`) (`#1037`)

- [ ] T019 Completar motor de templates em `webapp/frontend/src/pages/kurisu/cards/core/templates.ts` (e espelho `templates.py`): Mustache aninhado (`{{}}`, `{{#}}`, `{{^}}`, `{{FrontSide}}`), `text:`, `type:` (diff colorido), `cloze:`/`cloze-only:`, `hint:`, `furigana:`/`kana:`/`kanji:`, múltiplos `[sound:...]`, KaTeX, detecção `lang="ja"` e `@font-face` para `_fontes`
- [ ] T020 Evoluir o Design System Makima antes da UI (`makima-design-system`): novos tokens em `src/design/tokens.json` (`npm run tokens`), keyframes necessários em `src/design/motion.css` e ícones em `src/design/ui/icons.ts` (`cards`, `volume`, `mic`, `pen`, `eye-off`, `sliders`, `import`)
- [ ] T021 Rodar `impeccable context --target webapp/frontend/src/pages/kurisu/cards` e montar **3 variações no Laboratório do `/design`** da direção **Arcade Zen + Steins;Gate (Lab Kurisu)** (claro, escuro, `390px`) para validação visual antes da tela final
- [ ] T022 Integrar rota `/kurisu/cards/*` em `webapp/frontend/src/pages/kurisu/lib/routes.ts`, `SideNav.tsx` e `KurisuShell.tsx` (lazy-loaded, preservando 100% das rotas atuais do Caderno) + cliente `api/cardsApi.ts`
- [ ] T023 Construir `CardStage.tsx`: `<iframe sandbox="allow-scripts">` (sem `allow-same-origin`), CSP estrita, injeção de tema claro/escuro + `lang="ja"` + mídia via `blob:`, `ResizeObserver` via `postMessage` (sem scroll duplo), ponte de áudio para `AudioBar` e cartão colapsável **`Kurisu Notes`**
- [ ] T024 Construir `AudioBar.tsx` + `useAudioQueue.ts`: fila sequencial para múltiplos `[sound:...]`, autoplay configurável, replay (`R`), controle de velocidade (`0.75x–1.5x`), `Icon swap` e **Waveform viva (Canvas + Web Audio)**
- [ ] T025 Construir `DecksScreen.tsx` (`/kurisu/cards`): `Hero`, botão **"Começar leve (5 cards)"**, cartão de **Retomada Acolhedora** (3 caminhos sem alteração automática), árvore colapsável `Pai::Filho`, `ImportDialog.tsx` (2 passos) e 4 estados (`LoadingState`/`EmptyState`/`ErrorState`/Dados)
- [ ] T026 Construir `ReviewScreen.tsx` + `useReviewSession.ts` + `useCardHotkeys.ts`: prefetch de 10 cards + mídia, atalhos Anki/Windows (`Space`, `1–4`, `E`, `Ctrl+Z`, `R`, `-`, `=`, `@`, `!`, `Ctrl+1..7`, `I`), **4 botões + toggle 2 botões (`Errei`/`Lembrei`)**, intervalos ocultáveis, `CardInfoDrawer.tsx` e `Undo` via toast
- [ ] T027 Implementar **Motor de Dopamina Overdrive** (`transitions-dev` + `transitions-polish` + GSAP + Canvas 2D + Web Audio + `@capacitor/haptics`): pilha 3D com tilt+glare (`19-card-tilt`), arremesso elástico de carta, `Card resize` (`01-card-resize`), barra de energia do bloco (5 cards), odômetro 3D Nixie/mono (`26-spinning-counter`), partículas Canvas 60fps no `Easy`/fim de bloco (`23-like-button`), `Success check` (`10-success-check`) + `TextReveal`, sons pentatônicos desligáveis (silenciados durante áudio do card) e View Transitions API
- [ ] T028 Limpar variantes descartadas do Laboratório após escolha, rodar `transitions polish`, `impeccable detect --json`, `npm run audit:design` e `npm test` (Vitest Node 22)
- [ ] T029 Testes de segurança do `CardStage` (confirmar que `<script>` em card importado não acessa cookies/localStorage nem faz `fetch` externo) e testes de copy (zero streaks/culpa)
- [ ] T030 QA visual em Desktop (`1900×1204`) e Mobile (`400×844`) claro/escuro com deck japonês real (verificando furigana, pitch accent, múltiplos áudios e zona do dedão)

---

## Fase 3 — Editor Completo, Image Occlusion, `edge-tts` & Melhoria Híbrida MCP (`#1038`)

- [ ] T031 Construir `NoteEditorScreen.tsx` (`/kurisu/cards/novo` e `/nota/:id`): campos dinâmicos por NoteType, pino **Sticky**, Cloze rápido (`Ctrl+Shift+C`), colar imagem (`Ctrl+V`), gravador de microfone/upload de áudio, botão **"Gerar áudio (`edge-tts`)"**, alerta de duplicata em tempo real, tags hierárquicas e preview ao vivo frente/verso (claro/escuro)
- [ ] T032 [P] Construir `ImageOcclusionEditor.tsx`: editor SVG interativo (retângulo, elipse, agrupar máscaras, *Hide All / Guess One* e *Hide One / Guess One*) + compatibilidade com cards IO importados do Anki
- [ ] T033 [P] Construir `TemplatesScreen.tsx` (`/kurisu/cards/modelos`): CRUD de NoteTypes e campos, editor HTML/CSS sobre CodeMirror (já instalado) com preview ao vivo lado a lado
- [ ] T034 Construir `DeckPresetModal.tsx`: limites diários, learning/relearning steps, **`Magnetic slider` (`38-magnetic-slider`)** para `Desired Retention`, `Easy Days` por dia da semana, burying, leeches, ordenação e autoplay
- [ ] T035 Implementar motor de **melhoria híbrida segura** em `agents/kurisu/cards/tools.py`: `melhorar_card` (preenche campos vazios/áudio/tags + grava mnemônicos PT-BR em `kurisu_notes` + snapshot `anki_note_revisions`), `propor_melhoria_deck` (batch diff), `aplicar_melhoria_deck(batch_id)`, `desfazer_melhoria_deck(batch_id)` (rollback 1 clique) e `propor_edicao_template`
- [ ] T036 Construir `ProposalDiffModal.tsx` e tela `/kurisu/cards/propostas`: diff visual antes → depois com `Matrix dot loader` / `Thinking states` / `Streaming text` quando a Kurisu gera sugestões, botões **Aprovar** e **Desfazer lote**
- [ ] T037 Expor tools MCP de escrita e melhoria em `agents/kurisu/cards/mcp_tools.py`: `criar_deck_cards`, `criar_card`, `criar_cards_em_lote`, `editar_card`, `suspender_card`, `melhorar_card`, `propor_melhoria_deck`, `aplicar_melhoria_deck`, `desfazer_melhoria_deck`, `propor_edicao_template`
- [ ] T038 Criar skill `hermes/skills/kurisu-cards/SKILL.md` (protocolo de leitura/criação com `edge-tts`/melhoria híbrida com diff e aprovação; sem revisão no chat; zero linguagem de culpa/streaks)
- [ ] T039 Testes backend (`test_kurisu_cards_improvements.py`: melhoria 1 card, proposta lote, aplicar, rollback byte-a-byte preservando `guid` e `revlog`, criação com `edge-tts` mockado)
- [ ] T040 Testes frontend + auditoria DS (`audit:design`, `impeccable detect`, `npm test`) das telas Editor, Image Occlusion, Templates, Presets e Propostas

---

## Fase 4 — Card Browser, Filtered Decks, Export `.apkg` & Manutenção (`#1039`)

- [ ] T041 Implementar parser de busca estilo Anki em `agents/kurisu/cards/browser.py` (`deck:`, `tag:`, `is:new/learn/review/due/suspended/buried`, `flag:1..7`, `prop:ivl/d/s/r/lapses`, `added:N`, `rated:N:G`, `-`, `OR`) gerando SQL 100% parametrizado (zero concatenação insegura) + espelho de autocomplete `core/searchQuery.ts`
- [ ] T042 Implementar operações em massa com Undo (`bulk_move_deck`, `bulk_tags`, `bulk_suspend`, `bulk_forget`, `bulk_reschedule`, `bulk_change_notetype`, `bulk_find_replace`, `find_duplicates`) na API `/api/kurisu/cards/browser/bulk`
- [ ] T043 Construir `BrowserScreen.tsx` (`/kurisu/cards/navegar`): barra de busca com `Input clear with dissolve` (`13-input-clear-dissolve`), sidebar colapsável (Decks/Tags/Flags/Estados), alternância Cards ↔ Notes, **Virtual Scrolling (60fps em 20k+ cards)**, painel lateral de edição rápida e ações em massa com confirmação + Undo (no mobile: `ListRow` + `BottomSheet`)
- [ ] T044 Implementar **Filtered Decks / Custom Study** (backend + UI): criar por query ou atalhos (*esquecidos na semana*, *revisar por tag*, *novos extras*), `reschedule` ligável/desligável, Reconstruir e Esvaziar devolvendo para `orig_deck_id`
- [ ] T045 Implementar **Exportador** `agents/kurisu/cards/exporter.py`: gerar `.apkg`/`.colpkg` válidos com mídia baixada do GCS, NoteTypes, notas e agendamento (+ export CSV/JSON) e endpoint `GET /api/kurisu/cards/export/{deck_id}.apkg`
- [ ] T046 Implementar utilitários de manutenção **Check Database** e **Check Media** (listar mídias órfãs respeitando `_fontes` e mídias faltantes; limpeza só com aprovação explícita)
- [ ] T047 Testes de round-trip (`import → export → re-import`), testes de segurança do parser de busca e auditoria DS/mobile do Browser

---

## Fase 5 — Offline-First (Mobile/PWA), Whiteboard & Otimizador FSRS — *Marco: Largar Anki* (`#1040`)

- [ ] T048 Implementar `offline/cardsDb.ts` (IndexedDB `kurisu_cards_v1`: `decks`, `presets`, `notetypes`, `notes`, `cards`, `revlog_outbox`, `meta`) — validar eventual dependência (`dexie`) via `scan_dependencies` ou usar wrapper tipado enxuto
- [ ] T049 Implementar `offline/mediaCache.ts`: prefetch automático dos próximos 30 cards + botão *"Disponível offline"* por deck baixando áudios/imagens/`_fontes` com barra de progresso e indicador de espaço usado
- [ ] T050 Implementar endpoints `POST /api/kurisu/cards/sync/pull` e `POST /api/kurisu/cards/sync/push` (idempotência por `client_rev_id` UUID + replay ordenado do `revlog` em revisões concorrentes) + `offline/syncEngine.ts` acoplado ao `onOfflineSynced` existente
- [ ] T051 Construir `WhiteboardOverlay.tsx`: canvas leve sensível a toque/caneta/mouse sobre o card para praticar escrita de kanji (desfazer traço, limpar, alternar espessura)
- [ ] T052 Polir gestos mobile (swipe elástico configurável na `ReviewScreen`, desligável) e padrões distintos de `@capacitor/haptics` no app Android Capacitor (`virar`, `Good`, `Easy`, `bloco fechado`)
- [ ] T053 Implementar **Otimizador FSRS-6 & Simulador CMRR** em `agents/kurisu/cards/optimizer.py` (calibração de $w_0 \dots w_{20}$ por preset quando $\ge 400$ revisões + simulação Monte Carlo de carga diária para o `Magnetic slider` de `Desired Retention`) + testes `test_kurisu_cards_optimizer.py`
- [ ] T054 Validação completa do **Marco de Migração**: testar fluxo offline real (modo avião com deck de japonês + áudios + Whiteboard → reconectar → 0 revisões perdidas), import/export `.apkg` e QA Android + Desktop

---

## Fase 6 — Estatísticas (sem culpa), 4 Pontes Makima & Fechamento (`#1041`)

- [ ] T055 Implementar motor puro `agents/kurisu/cards/stats.py` e `CardsStatsScreen.tsx` sobre `StatsPage` do DS: True Retention (jovens/maduros/total vs meta), Future Due (7/30/90d), Maturidade, distribuição de $S$ e $D$, melhor horário local (`America/Sao_Paulo`) e calendário neutro (**zero streaks, zero `--ds-danger` punitivo**)
- [ ] T056 [P] **Ponte 1 — Kaguya Hábitos:** implementar `agents/kurisu/cards/habit_provider.py` (dia civil `00:00 America/Sao_Paulo`) e registrar `"kurisu_cards"` via `_try_import_provider` em `agents/kaguya/habit_source_providers.py` + teste de degradação silenciosa
- [ ] T057 [P] **Ponte 2 — Caderno Kurisu → Cards:** ação *"Sugerir flashcards"* no editor de notas (fluxo 2 passos com aprovação, grava `source_ref`) + tool MCP `sugerir_cards_da_nota`
- [ ] T058 [P] **Ponte 3 — Tutor Violet → Cards:** botão de 1 clique numa correção de inglês do Tutor (`/violet`) criando card com frase natural + explicação + áudio `edge-tts` e `source_ref` (via router do webapp, mantendo `agents/journal/` sem dependência da Kurisu)
- [ ] T059 [P] **Ponte 4 — RAG da Kurisu:** implementar `agents/kurisu/cards/rag_exporter.py` e ligar ao indexador incremental `agents/kurisu/rag_local/exporters.py` (somente decks com `rag_indexed=TRUE`)
- [ ] T060 Adicionar atalho discreto de 1 toque no Hub (`/` → *"Começar leve (5 cards)"* apontando para `/kurisu/cards/leve`, sem dado clínico e sem bloquear `/api/hub/summary`)
- [ ] T061 Gate final completo: `./scripts/makima-check all`, `impeccable detect --json`, `transitions polish`, `npm run audit:design -- --report`, atualizar `src/design/conformance.json` e QA visual final Desktop + Mobile (claro/escuro)
- [ ] T062 Atualizar documentação canônica: `AGENTS.md` (raiz), `agents/kurisu/AGENTS.md`, `agents/kurisu/cards/AGENTS.md`, `agents/kaguya/AGENTS.md`, `docs/referencia/POSTGRES.md`, `webapp/docs/{API,FRONTEND,FEATURE_MAP}.md`, `README.md`, `.specify/memory/constitution.md` (bump PATCH) e marcar `PLANO_ANKI_KAGUYA.md` como substituído pela spec 089
