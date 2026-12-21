# Feature Specification: Flashcards da Kurisu (Clone completo do Anki com FSRS-6)

**Feature Branch**: `feat/089-kurisu-cards` *(a criar ao iniciar a Fase 0)*  
**Created**: 2026-12-21  
**Status**: Ready for implementation (decisões fechadas via `/grill-me`)  
**Kaguya**: `Makima Project` (id `11`), tarefa-mãe **`#1034`**  
**Input**: Substituir 100% do Anki (Desktop + AnkiDroid) por um módulo nativo na **Kurisu** (`/kurisu/cards`, backend `agents/kurisu/cards/`), com algoritmo **FSRS-6**, importação fiel de decks `.apkg` (incluindo **Japonês / Kaishi 1.5k** com furigana, pitch accent e múltiplos áudios), geração automática de áudio via **`edge-tts`**, leitura/criação/melhoria segura de decks importados pela Kurisu (Hermes/MCP), modo **offline-first** no celular/PC, zero streaks/culpa (TDAH e depressão) e experiência visual de alta dopamina (**Arcade Zen + Steins;Gate — Lab Kurisu**).

> Requisitos transversais obrigatórios: [`AGENTS.md` § Acessibilidade cognitiva](../../AGENTS.md), [`AGENTS.md` § Fuso horário UTC-3](../../AGENTS.md) e [`webapp/docs/DESIGN_SYSTEM.md`](../../webapp/docs/DESIGN_SYSTEM.md). Detalhes técnicos e matemática completa: [`plan.md`](plan.md) e [`data-model.md`](data-model.md).

---

## Decisões Fechadas (Alinhamento `/grill-me`)

1. **Domínio & Casa:** subpacote modular **`agents/kurisu/cards/`** (mesmo padrão de `notes/` e `rag_local/`), API `/api/kurisu/cards/*`, frontend lazy-loaded `/kurisu/cards` (1º nível na Kurisu + atalho de 1 toque no Hub) e tools MCP no domínio `/mcp/kurisu`.
2. **Migração inicial:** decks individuais **`.apkg` zerados** começando FSRS-6 do zero com os pesos padrão (otimizando depois sobre o histórico real na Makima). O importador também suporta `.colpkg` e importação opcional de histórico (`revlog` SM-2 → FSRS) para zero limitação futura.
3. **Áudio & TTS:** **`edge-tts`** (vozes neurais gratuitas da Microsoft, ex.: `ja-JP-NanamiNeural`, `ja-JP-KeitaNeural`, `en-US-AriaNeural`, `pt-BR-FranciscaNeural`) com abstração para fallback futuro; múltiplos `[sound:...]` por card; mídia deduplicada por SHA-256 no bucket `KURISU_ATTACHMENTS_BUCKET` (`cards/media/<sha[:2]>/<sha><ext>`).
4. **Melhoria de decks importados pela Kurisu:** estratégia **híbrida segura** — preenche campos vazios/áudio/tags direto no deck; mnemônicos e explicações em PT-BR ficam em campo/bloco próprio (**`Kurisu Notes`**) sem apagar o original; toda edição grava snapshot em `anki_note_revisions` (rollback em 1 clique); alterações em lote ou de template/CSS sempre passam por **proposta com diff (antes → depois) + aprovação**.
5. **Tela de Revisão (TDAH):** **4 botões clássicos** (`Again` / `Hard` / `Good` / `Easy`) + **toggle "Modo 2 botões (`Errei` / `Lembrei`)"** para dias de baixa energia + opção de ocultar intervalos nos botões + **zero streaks / zero culpa**.
6. **Offline & Mobile:** `anki_revlog` nasce com `client_rev_id` (UUID) na Fase 0; construção incremental com **modo 100% offline** (IndexedDB + cache offline de áudios/imagens por deck no Android Capacitor/PWA + sync delta) entregue na Fase 5.
7. **Telegram / Hermes:** gestão, leitura, análise de leeches, criação com áudio `edge-tts` e melhoria de decks importados pelo chat — **sem** fluxo de revisão no Telegram (revisão fica exclusivamente no app/web).
8. **Virada do dia:** **`04:00 America/Sao_Paulo`** (configurável) para a fila de estudo, igual ao Anki; **`00:00 America/Sao_Paulo`** no provider de hábito da Kaguya.
9. **Pontes Makima:** 4 pontes — Hábito automático na Kaguya + Caderno da Kurisu → Cards + Tutor da Violet → Cards + RAG da Kurisu ler os decks *(Frieren fica para depois)*.
10. **Direção Visual & Dopamina:** **Arcade Zen + Steins;Gate (Lab Kurisu)** sobre Vidro Líquido (`--ds-*` + `motion.css` + `transitions-dev` + `transitions-polish` + `impeccable overdrive`).
11. **Marco de corte ("Desinstalar o Anki"):** concluir até o **fim da Fase 5** (Offline + Browser + Filtered Decks + Image Occlusion + Whiteboard + Export `.apkg`) antes de migrar de vez.

---

## User Scenarios & Testing *(mandatory)*

### User Story 1 — Importar decks `.apkg` reais (incluindo Kaishi 1.5k) com áudio e furigana intactos (Priority: P1)

Quero subir um arquivo `.apkg` (ex.: **Kaishi 1.5k**) em 2 passos, ver um resumo antes de confirmar, e ter todos os subdecks, NoteTypes, campos, furigana, pitch accent, fontes embutidas e múltiplos áudios funcionando sem perder nada.

**Why this priority** — Sem importação fiel de decks comunitários modernos (`.anki21b` zstd + protobuf), não existe substituição real do Anki.

**Independent Test** — Importar um `.apkg` legado (`.anki21`) e um `.apkg` moderno (`.anki21b` estilo Kaishi 1.5k com 2 áudios por card, `_font.woff2`, `<ruby>` e CSS/JS de pitch accent) e validar preview, dedup por `guid`, mídia no GCS e renderização.

**Acceptance Scenarios**

1. Subir `.apkg` (`.anki2`, `.anki21` ou `.anki21b` com `zstd` + protobuf) abre um preview em 2 passos mostrando decks, notas, cards, arquivos de mídia e eventuais duplicatas por `guid` — **nada grava antes de confirmar**.
2. Por padrão, a importação zera o agendamento para começar em **FSRS-6**; o usuário pode marcar opcionalmente "Preservar histórico/agendamento" (com replay SM-2 → FSRS).
3. Áudios (`.mp3`, `.ogg`, `.opus`, `.wav`, `.m4a`), imagens e fontes embutidas (`_fonte.woff2`/`.ttf`) são deduplicados por SHA-256 no `KURISU_ATTACHMENTS_BUCKET` e referenciados corretamente no card.
4. Re-importar o mesmo `.apkg` (ou atualização dele) deduplica por `guid` sem duplicar notas nem sobrescrever `Kurisu Notes`.

---

### User Story 2 — Estudar todos os dias com FSRS-6, áudio nativo, dopamina e zero culpa (Priority: P1)

Quero abrir `/kurisu/cards` (ou o atalho *"Começar leve (5)"* no Hub), revisar meus cards de japonês e outros assuntos com flip instantâneo, áudio tocando limpo, animações prazerosas que liberam dopamina dentro da sessão e zero cobrança quando eu faltar uns dias.

**Why this priority** — É onde o usuário passa 95% do tempo; precisa ser mais gostoso e mais rápido que o Anki.

**Independent Test** — Completar um bloco de 5 cards (japonês com 2 áudios + Cloze + Type-in) em Desktop e Mobile (`390px`), alternar 4 botões ↔ 2 botões, usar `Ctrl+Z` (Undo) e simular retorno após 14 dias sem revisão.

**Acceptance Scenarios**

1. A fila respeita o **Scheduler v3** + **FSRS-6** (Learning → Review/New, virada configurável às `04:00 America/Sao_Paulo`, siblings enterrados automaticamente, `learn_ahead_limit`).
2. Cards com múltiplos `[sound:...]` (ex.: palavra + frase) tocam em sequência conforme autoplay configurado, com `AudioBar` nativo (Waveform viva, replay `R`, velocidade `0.75x–1.5x`).
3. Cards japoneses recebem `lang="ja"`, renderizam `{{furigana:}}`/`<ruby>` e pitch accent HTML/CSS/JS dentro de `<iframe sandbox="allow-scripts">` sem vazar estilo nem abrir XSS.
4. Atalhos idênticos ao Anki funcionam (`Space`/`Enter`, `1–4`, `E`, `Ctrl+Z`, `R`, `-`, `=`, `@`, `!`, `Ctrl+1..7`, `I`); no mobile, os botões ficam na zona do dedão (`≥ 48px`) com toggle rápido para **Modo 2 botões (`Errei`/`Lembrei`)** e opção de ocultar intervalos.
5. **Dopamina de sessão (Arcade Zen + Lab Kurisu):** pilha 3D com tilt/glare, arremesso elástico da carta, barra de energia do bloco de 5 cards, odômetro 3D Nixie/mono, partículas Canvas 60fps no `Easy`/fim de bloco, sons pentatônicos desligáveis (silenciados durante áudio do card) e haptics — tudo respeitando `prefers-reduced-motion`.
6. **Zero streaks / retomada acolhedora:** após dias sem abrir, nunca exibe contador de dias perdidos nem vermelho punitivo; oferece 3 opções explícitas (*Retomar leve por Retenção Decrescente*, *Espalhar acumulado*, *Fila normal*) sem alterar nada sem aprovação.

---

### User Story 3 — Criar e editar qualquer tipo de card (com áudio `edge-tts` e Image Occlusion) (Priority: P1)

Quero criar cards novos (Básico, Invertido, Cloze, Digitar resposta, Image Occlusion ou no NoteType do meu deck de japonês) com geração de áudio neural em 1 clique, gravação de voz e preview ao vivo.

**Why this priority** — Sem editor completo + TTS + Image Occlusion, o usuário ainda dependeria do Anki Desktop para criar material.

**Independent Test** — Criar 1 card Cloze, 1 card Image Occlusion (3 máscaras) e 1 card no NoteType do Kaishi 1.5k gerando áudio japonês via `edge-tts`.

**Acceptance Scenarios**

1. Editor suporta campos dinâmicos por NoteType, pino **Sticky**, atalho Cloze (`Ctrl+Shift+C`), colar imagem (`Ctrl+V`), gravar/subir áudio, alerta de duplicata em tempo real e preview ao vivo (claro/escuro).
2. Botão **"Gerar áudio (`edge-tts`)"** gera `.mp3` neural (ex.: `ja-JP-NanamiNeural`, `en-US-AriaNeural`), salva em `anki_media`/GCS e insere `[sound:...]` no campo.
3. Editor SVG de **Image Occlusion** suporta retângulos/elipses, agrupamento de máscaras e modos *Hide All, Guess One* e *Hide One, Guess One* (além de renderizar cards importados do Image Occlusion do Anki).
4. Gerenciador de NoteTypes permite editar campos e templates HTML/CSS (CodeMirror) com preview instantâneo lado a lado.

---

### User Story 4 — A Kurisu lê, cria e melhora meus decks importados com segurança (Hermes / MCP) (Priority: P1)

Quero conversar com a Kurisu no Telegram/WhatsApp ou no app para consultar qualquer deck importado (incluindo áudios e leeches), criar cards novos com áudio automático no formato exato do deck e pedir para ela melhorar decks importados com garantia de desfazer.

**Why this priority** — É o maior diferencial da Makima sobre o Anki padrão.

**Independent Test** — Via `/mcp/kurisu`, inspecionar o deck Kaishi 1.5k importado, criar 1 card novo com áudio `edge-tts`, gerar proposta de melhoria em lote para 5 cards difíceis (adicionando `Kurisu Notes` em PT-BR), aprovar e depois desfazer o lote inteiro.

**Acceptance Scenarios**

1. Tools MCP de leitura (`listar_decks_cards`, `inspecionar_notetype_cards`, `ler_deck_cards`, `buscar_cards`, `ler_card`, `listar_leeches_cards`, `estatisticas_cards`) devolvem campos estruturados, texto limpo (com furigana legível), metadados/URLs autenticadas de áudios/imagens e estado FSRS.
2. `criar_card` e `criar_cards_em_lote` aceitam NoteTypes nativos ou importados e geram áudio via `edge-tts` quando `gerar_audio=True`.
3. **Melhoria híbrida segura:** `melhorar_card` (1 card pedido explicitamente) preenche campos vazios/áudio/tags no deck e grava explicações/mnemônicos em PT-BR em **`Kurisu Notes`** sem apagar o original, salvando snapshot em `anki_note_revisions`.
4. **Mudanças em lote ou de template/CSS** (`propor_melhoria_deck`, `editar_notetype_template`) sempre criam uma proposta com diff (antes → depois) para aprovação (`aplicar_melhoria_deck`), com rollback completo do lote em 1 clique (`desfazer_melhoria_deck`).
5. **Escopo do Telegram:** não existe fluxo de revisão no chat; apenas consulta, criação, análise e melhoria.

---

### User Story 5 — Power-user: Card Browser, Presets FSRS, Filtered Decks e Export `.apkg` (Priority: P2)

Quero pesquisar, filtrar e editar cards em massa como no Anki Desktop, configurar presets FSRS (Desired Retention, Easy Days, Leeches), criar baralhos filtrados temporários e exportar meus decks de volta para `.apkg` a qualquer hora.

**Why this priority** — Fecha a paridade de gerenciamento avançado e garante zero lock-in.

**Independent Test** — Buscar com `deck:"Kaishi*" prop:lapses>=3 -is:suspended`, criar um Filtered Deck com `reschedule=false`, esvaziar devolvendo os cards ao deck original e exportar um deck para `.apkg` re-importável no Anki oficial.

**Acceptance Scenarios**

1. Card Browser com busca completa Anki (`deck:`, `tag:`, `is:`, `flag:`, `prop:ivl/d/s/r/lapses`, `added:`, `rated:`, `-`, `OR`), alternância Cards ↔ Notes, Virtual Scrolling (60fps em 20k+ cards) e ações em massa com confirmação + Undo.
2. Presets FSRS com slider magnético de `Desired Retention`, `Easy Days` por dia da semana, `Burying`, `Leeches`, simulador CMRR e otimizador personalizado sobre o `revlog` real (quando ≥ 400 revisões).
3. Filtered Decks / Custom Study com `reschedule` ligável/desligável e retorno automático para `orig_deck_id`.
4. Exportação `.apkg`/`.colpkg` preservando mídia, templates e agendamento + utilitários Check Database / Check Media.

---

### User Story 6 — Modo Offline-First (Android Capacitor / PWA) + Whiteboard (Priority: P2)

Quero revisar meus decks de japonês (com áudio!) sem internet no celular ou PC, rabiscar kanji no Whiteboard durante a revisão e sincronizar automaticamente quando a conexão voltar sem perder nenhuma revisão.

**Why this priority** — Marco final para poder desinstalar o AnkiDroid com tranquilidade.

**Independent Test** — Marcar um deck com áudio como offline, desligar a rede, revisar 10 cards (tocando os áudios + usando Whiteboard), religar a rede e confirmar convergência exata do FSRS e do `revlog` no Postgres.

**Acceptance Scenarios**

1. Motor puro `fsrs.ts` no frontend gera intervalos **bit-a-bit idênticos** ao `fsrs.py` no backend (validado pela mesma suíte de vetores golden JSON).
2. IndexedDB guarda decks, presets, notetypes, notes, cards e fila `revlog_outbox` (`client_rev_id` UUID); Cache API guarda áudios/imagens/`_fontes` dos próximos 30 cards e de qualquer deck marcado como *"Disponível offline"*.
3. Ao reconectar, `syncEngine` envia o delta de `revlog` de forma idempotente (união por `client_rev_id` + replay determinístico), sem duplicar nem perder revisões feitas em dois dispositivos.
4. `WhiteboardOverlay` permite desenhar kanji sobre o card com toque/mouse, desfazer traço e limpar.

---

### User Story 7 — Estatísticas (sem culpa) e as 4 Pontes com a Makima (Priority: P3)

Quero acompanhar minha retenção real e carga futura sem métricas punitivas, ter o hábito marcado sozinho na Kaguya e transformar notas do Caderno da Kurisu e correções da Violet em flashcards.

**Why this priority** — Entrega o salto 10x do ecossistema integrado após a paridade completa do Anki.

**Independent Test** — Revisar 1 card e confirmar hábito automático na Kaguya; gerar proposta de cards a partir de uma nota do Caderno; criar card a partir de uma correção do Tutor da Violet; perguntar no RAG da Kurisu sobre vocabulário já presente num deck.

**Acceptance Scenarios**

1. Tela de Estatísticas (`StatsPage`) exibe True Retention, Future Due, Maturidade, distribuição de $S$ e $D$, melhor horário e calendário neutro — **zero streaks, zero dias perdidos, zero `--ds-danger` punitivo**.
2. Provider `kurisu_cards` registrado em `agents/kaguya/habit_source_providers.py` (dia local `00:00 America/Sao_Paulo`, degradação silenciosa se falhar).
3. Caderno da Kurisu → *"Sugerir flashcards"* (fluxo em 2 passos, salva `source_ref` apontando para a nota).
4. Tutor da Violet → botão de 1 clique cria card de inglês com `edge-tts` e `source_ref` apontando para o bullet.
5. Indexador incremental do `rag_local` da Kurisu indexa resumos dos decks habilitados para responder perguntas sobre o que o usuário já estuda.

---

### Edge Cases

- `.apkg` corrompido, zip slip (`../`), zip bomb (> limite configurado) ou mídia referenciada ausente no pacote.
- Card com HTML/JS malicioso baixado da internet (bloqueado pelo `<iframe sandbox="allow-scripts">` sem `allow-same-origin` + CSP).
- Card sem áudio vs card com 3 áudios simultâneos; `edge-tts` fora do ar ou sem rede (retorna erro amigável sem travar a criação do card).
- Virada de dia às `04:00` vs revisão às `01:30` (fila de estudo conta no dia anterior; hábito da Kaguya conta no dia civil `00:00 America/Sao_Paulo`).
- Revisão do mesmo card offline no celular e online no PC antes de sincronizar (união append-only por `client_rev_id` + replay ordenado por `reviewed_at`).
- Leech atingido repetidamente em deck importado (oferece reformulação via `Kurisu Notes` sem apagar o card nem gerar culpa).
- Sessão com 0 cards devidos hoje ou coleção vazia (EmptyState acolhedor convidando a importar `.apkg` ou criar card).

---

## Requirements *(mandatory)*

### Functional Requirements

- **FR-001**: O motor de agendamento MUST implementar **FSRS-6** (21 parâmetros $w_0 \dots w_{20}$, curva em lei de potência, *same-day review*, *linear damping*, *mean reversion*, *post-lapse stability*, fuzzing e `Desired Retention`) em módulo puro Python (`fsrs.py`) e espelho puro TypeScript (`fsrs.ts`) com paridade validada por vetores golden JSON.
- **FR-002**: O escalonador MUST implementar o **Anki v3 Scheduler**: filas `Learning/Relearning`, `Review`, `Interday Learning`, `New`, `learn_ahead_limit`, hierarquia `Pai::Filho` com limites governados pelo pai, `Easy Days` (carga por dia da semana), burying de irmãos (`new`/`review`/`interday_learning`), suspensão, flags `1–7`, leeches e ordenação configurável (incluindo **Retenção Decrescente** para backlogs).
- **FR-003**: A virada do dia de estudo MUST ser configurável por coleção com padrão **`04:00 America/Sao_Paulo`**; o provider de hábito da Kaguya MUST usar o dia civil **`00:00 America/Sao_Paulo`**.
- **FR-004**: O modelo de dados MUST preservar a separação **NoteType → Note → Card → Revlog → Media** no PostgreSQL (nunca simplificar para apenas `front`/`back`).
- **FR-005**: O importador `.apkg`/`.colpkg` MUST suportar `collection.anki2`, `collection.anki21` e `collection.anki21b` (`zstd` + protobuf), schemas SQLite 11 e 18, deduplicação por `guid`, preview em 2 passos antes de gravar, importação zerada em FSRS-6 como padrão e importação opcional de histórico com replay SM-2 → FSRS.
- **FR-006**: O exportador MUST gerar `.apkg`/`.colpkg` válidos com mídia, NoteTypes, notas e agendamento, garantindo zero lock-in.
- **FR-007**: O renderizador de templates MUST suportar `{{Campo}}`, `{{FrontSide}}`, `{{#}}`, `{{^}}`, `{{text:}}`, `{{type:}}` (com diff colorido), `{{cloze:}}`, `{{cloze-only:}}`, `{{hint:}}`, `{{furigana:}}`, `{{kana:}}`, `{{kanji:}}`, `[sound:...]`, KaTeX (`\(...\)`/`\[...\]`/`$$...$$`), `lang="ja"`, `_fontes` embutidas e **Image Occlusion** (importado e nativo).
- **FR-008**: Áudios, imagens e fontes MUST ser armazenados no bucket `KURISU_ATTACHMENTS_BUCKET` (prefixo `cards/media/<sha[:2]>/<sha><ext>`), deduplicados por SHA-256 (upload no GCS antes de gravar no banco) e servidos **somente com sessão autenticada** (`/api/kurisu/cards/media/<filename>`).
- **FR-009**: A geração automática de áudio TTS MUST usar **`edge-tts`** (ex.: `ja-JP-NanamiNeural`, `ja-JP-KeitaNeural`, `en-US-AriaNeural`, `pt-BR-FranciscaNeural`) atrás de uma interface de provedor substituível, salvando o `.mp3` gerado como mídia real `[sound:...]`.
- **FR-010**: Conteúdo HTML/CSS/JS de cards importados MUST ser renderizado em **`<iframe sandbox="allow-scripts">`** (sem `allow-same-origin`) com CSP bloqueando requisições externas e ponte `postMessage` para altura dinâmica e reprodução de áudio no `AudioBar` nativo.
- **FR-011**: A tela de revisão MUST oferecer os **4 botões clássicos** (`Again`/`Hard`/`Good`/`Easy`) + **toggle "Modo 2 botões (`Errei`/`Lembrei`)"**, intervalos nos botões ocultáveis, atalhos de teclado do Anki (padrão Windows `Ctrl`), `Undo` (`Ctrl+Z`) revertendo card e `revlog`, **Modo Baixa Energia (5 cards)** e **Retomada Acolhedora** sem alterar backlog em massa sem aprovação.
- **FR-012**: O domínio MCP `/mcp/kurisu` MUST expor tools de leitura completa de decks importados (campos estruturados, texto limpo com furigana, metadados/URLs de mídia e estado FSRS), criação/edição com `edge-tts` e melhoria híbrida segura de decks importados.
- **FR-013**: Melhorias feitas pela Kurisu em decks importados MUST seguir a estratégia **híbrida segura**: preencher campos vazios/áudio/tags direto no deck, gravar mnemônicos e explicações em PT-BR no bloco **`Kurisu Notes`** sem apagar campos originais, registrar snapshot em `anki_note_revisions` com rollback em 1 clique e exigir **proposta com diff + aprovação** para mudanças em lote ou de template/CSS.
- **FR-014**: O Card Browser MUST suportar a sintaxe de busca do Anki, alternância Cards ↔ Notes, Virtual Scrolling e ações em massa com confirmação e Undo; Filtered Decks / Custom Study MUST suportar `reschedule` true/false e devolução automática ao `orig_deck_id`.
- **FR-015**: O frontend MUST suportar modo **offline-first** (Fase 5) com IndexedDB, Cache API de mídia por deck e sync delta idempotente por `client_rev_id` (UUID), mantendo o `revlog` append-only como fonte da verdade.
- **FR-016**: A UI MUST seguir 100% o **Design System Makima** (`--ds-*`, `AppShell`, `motion.css`, sem emojis de UI, sem cores/durações literais), entregar a direção **Arcade Zen + Steins;Gate (Lab Kurisu)** (com `transitions-dev`, `transitions-polish`, `impeccable overdrive`, Web Audio desligável e `@capacitor/haptics`), respeitar `prefers-reduced-motion` e passar `impeccable detect`, `npm run audit:design` e `npm test` em claro/escuro e `< 640px`.
- **FR-017**: Em **nenhuma** tela, estatística, aviso ou texto MUST existir streak de dias, contador de dias perdidos, linguagem de culpa ou `--ds-danger` punitivo.
- **FR-018**: O otimizador FSRS personalizado MUST permitir calibrar os pesos $w_0 \dots w_{20}$ por preset a partir do `revlog` acumulado ($\ge 400$ revisões) e simular carga futura (CMRR).
- **FR-019**: Integrar as 4 pontes Makima (Fase 6): provider `kurisu_cards` na Kaguya (`habit_source_providers`), Caderno → Cards (2 passos), Tutor Violet → Cards (1 clique + TTS) e indexação dos decks no `rag_local` da Kurisu.

### Key Entities

- **Preset (`anki_deck_presets`)**: parâmetros FSRS-6, `Desired Retention`, limites diários, `Easy Days`, burying, leeches, ordenação e autoplay.
- **Deck (`anki_decks`)**: árvore hierárquica `Pai::Filho` + Filtered Decks temporários.
- **NoteType (`anki_notetypes`)**: definição de campos, templates HTML, CSS, `kind` (`standard`/`cloze`/`image_occlusion`) e idioma padrão (`lang`).
- **Note (`anki_notes`)**: `guid` único, `fields` JSONB, **`kurisu_notes`** JSONB/TEXT (enriquecimentos seguros da Kurisu), `tags[]`, `source_ref` (ponte Caderno/Violet).
- **Card (`anki_cards`)**: unidade agendada (`queue`, `due_at`, `stability`, `difficulty`, `reps`, `lapses`, `flag`, `orig_deck_id`).
- **Revlog (`anki_revlog`)**: histórico append-only com `client_rev_id` UUID (CRDT para sync offline + fonte da verdade para otimizador/stats/Undo).
- **Media (`anki_media`)**: catálogo deduplicado por SHA-256 no GCS (`KURISU_ATTACHMENTS_BUCKET`).
- **Revision (`anki_note_revisions`)**: snapshots `before_json`/`after_json` por `batch_id` com status `proposed`/`applied`/`reverted` para diff e rollback em 1 clique.

---

## Success Criteria *(mandatory)*

- **SC-001 (Fidelidade FSRS-6)**: 100% dos vetores de teste golden (Python `fsrs.py` e TypeScript `fsrs.ts`) batem com o `fsrs-rs` / `py-fsrs` oficial (diferença numérica $< 10^{-6}$ em $S$ e $D$, intervalos idênticos).
- **SC-002 (Importação Real — Kaishi 1.5k)**: Importar um `.apkg` `.anki21b` de japonês com ≥ 1.000 notas e múltiplos áudios em < 60s, com 100% dos campos, furigana, pitch accent, fontes e áudios reproduzindo sem erro de console.
- **SC-003 (Velocidade de Revisão)**: Transição entre cards (flip e próximo card) em **< 50ms** percebidos graças ao prefetch de 10 cards e mídia pré-carregada; Browser mantém **60fps** em 20.000+ cards.
- **SC-004 (Offline Real)**: Revisar 20+ cards com áudio em modo avião no Android Capacitor / PWA e reconectar com **0 revisões perdidas** e **0 conflitos destrutivos**.
- **SC-005 (Segurança de Decks Importados)**: Teste automatizado confirma que `<script>` em card importado não acessa `document.cookie`, `localStorage` do host nem faz `fetch` externo.
- **SC-006 (Agente Seguro)**: Kurisu lê deck importado, cria card com `edge-tts` e executa melhoria em lote com proposta/diff + rollback em 1 clique restaurando 100% dos bytes anteriores sem alterar `guid` ou `revlog`.
- **SC-007 (Acessibilidade Cognitiva & DS)**: Zero ocorrências de streak/culpa/cobrança em testes de copy; `npm run audit:design`, `impeccable detect`, `npm test` e QA visual Desktop (`1900×1204`) + Mobile (`400×844`) em claro/escuro passando sem erros.
- **SC-008 (Zero Lock-in)**: Deck exportado em `.apkg` re-importa limpo no Anki Desktop oficial com mídia e templates preservados.
