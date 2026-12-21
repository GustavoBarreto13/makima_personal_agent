# Implementation Plan: Flashcards da Kurisu (spec 089)

**Branch**: `feat/089-kurisu-cards` · **Date**: 2026-12-21 · **Spec**: [`spec.md`](spec.md) · **Schema**: [`data-model.md`](data-model.md) · **Tasks**: [`tasks.md`](tasks.md)

---

## Summary

Construir um substituto 100% funcional do Anki (Desktop + AnkiDroid) como subpacote modular da **Kurisu** (`agents/kurisu/cards/`), com:
- motor **FSRS-6** + **Scheduler v3** puros e idênticos em Python (`fsrs.py`) e TypeScript (`fsrs.ts`);
- importador/exportador **`.apkg`/`.colpkg`** completo (`.anki2`, `.anki21`, `.anki21b` `zstd` + protobuf);
- áudio de primeira classe (múltiplos `[sound:...]`, **`edge-tts`** neural, bucket `KURISU_ATTACHMENTS_BUCKET`, cache offline);
- motor de templates fiel (Mustache, Cloze, Type-in, Hint, Furigana/Ruby, `lang="ja"`, KaTeX, Image Occlusion SVG, `<iframe sandbox="allow-scripts">` seguro);
- **MCP `/mcp/kurisu`** completo para leitura, criação com TTS e **melhoria híbrida segura** de decks importados (`Kurisu Notes` + `anki_note_revisions` com diff e rollback em 1 clique);
- **offline-first** (IndexedDB + Cache API + delta sync por `client_rev_id` UUID);
- frontend **Arcade Zen + Steins;Gate (Lab Kurisu)** 100% dentro do Design System Makima (`--ds-*`, `motion.css`, `transitions-dev`, `transitions-polish`, `impeccable overdrive`, GSAP, Canvas 2D, Web Audio desligável e `@capacitor/haptics`).

---

## Constitution Check (`.specify/memory/constitution.md`)

- **Principle I — Agent Specialization:** Flashcards pertencem ao domínio de conhecimento/estudo da **Kurisu**, isolados em `agents/kurisu/cards/` (mesmo padrão de `agents/kurisu/notes/` e `agents/kurisu/rag_local/`). Pontes com Kaguya (`habit_source_providers`), Violet (Tutor → Card) e RAG (`rag_local`) são documentadas e passam apenas por contratos públicos / routers do webapp — sem acoplamento circular. *(Ao fechar a spec, bump PATCH na Constitution registrando `Flashcards (FSRS-6)` na linha da `kurisu`.)*
- **Principle II — Hybrid Batch + Agentic:** Revisão, importação binária, otimização FSRS e sync offline rodam em código determinístico (FastAPI + motor puro + IndexedDB); a camada agêntica (Hermes via `/mcp/kurisu`) cuida de criação conversacional, leitura de decks, diagnóstico de leeches e melhoria assistida com proposta/aprovação.
- **Principle III — Self-Contained Agents:** `agents/kurisu/cards/` é importável e testável isolado (`fsrs.py`, `scheduler.py`, `templates.py`, `importer.py`, `exporter.py`, `stats.py` sem dependência de banco nem de outros agentes).
- **Constraints técnicas:** pin `mcp==1.29.0` preservado; todas as novas dependências (`zstandard`, `edge-tts`, e `dexie` ou wrapper IndexedDB no frontend) passam por validação (`scan_dependencies`) antes de instalar; zero segredos ou dados de saúde fora da Makima; datas sempre em `America/Sao_Paulo`.

---

## 1. Algoritmo Completo: FSRS-6 + Scheduler v3 + Otimizador

### 1.1. Modelo DSR (Difficulty, Stability, Retrievability) — FSRS-6 (21 parâmetros $w_0 \dots w_{20}$)

- **Curva de esquecimento (lei de potência com decaimento personalizável):**
  $$\text{DECAY} = -w_{20}, \qquad \text{FACTOR} = 0.9^{-1/w_{20}} - 1$$
  $$R(t, S) = \left(1 + \text{FACTOR} \cdot \frac{t}{S}\right)^{\text{DECAY}}$$
  *(Propriedade invariante: quando $t = S$, $R(S, S) = 0.90$.)*

- **Intervalo para Retenção Desejada ($R_d \in [0.70, 0.99]$, padrão `0.90`):**
  $$I(S, R_d) = \text{clamp}_{[1, I_{\max}]}\left(\text{round}\left(\frac{S}{\text{FACTOR}} \cdot \left(R_d^{1/\text{DECAY}} - 1\right)\right)\right)$$
  Seguido de **Fuzzing controlado** (desvio proporcional ao intervalo para evitar aglomeração de cards + deslocamento suave para fora de **Easy Days**).

- **Primeira revisão ($G \in \{1=\text{Again}, 2=\text{Hard}, 3=\text{Good}, 4=\text{Easy}\}$):**
  $$S_0(G) = w_{G-1}, \qquad D_0(G) = \text{clamp}_{[1,10]}\left(w_4 - e^{w_5(G - 1)} + 1\right)$$

- **Revisão no mesmo dia ($t = 0$, learning/relearning intra-dia):**
  $$S'(S, G) = S \cdot e^{w_{17}(G - 3 + w_{18})} \cdot S^{-w_{19}}$$

- **Revisão em outro dia ($t \ge 1$):**
  - **Dificuldade com Linear Damping + Mean Reversion (elimina Ease Hell):**
    $$D_{\text{inter}} = D + \left(-w_6(G - 3)\right) \cdot \frac{10 - D}{9}$$
    $$D' = \text{clamp}_{[1,10]}\left(w_7 \cdot D_0(4) + (1 - w_7) \cdot D_{\text{inter}}\right)$$
  - **Estabilidade em Acerto ($G \in \{2, 3, 4\}$):**
    $$S'_r(D, S, R, G) = S \cdot \left(e^{w_8} \cdot (11 - D) \cdot S^{-w_9} \cdot \left(e^{w_{10}(1 - R)} - 1\right) \cdot p_{\text{hard}} \cdot b_{\text{easy}} + 1\right)$$
    *(onde $p_{\text{hard}} = w_{15}$ se $G=2$ senão $1$; $b_{\text{easy}} = w_{16}$ se $G=4$ senão $1$. Atrasar e ainda lembrar aumenta $(1-R)$ e recompensa com salto maior de $S$.)*
  - **Estabilidade em Erro / Lapse ($G = 1$, preserva memória de fundo):**
    $$S'_f(D, S, R) = \min\left(S, \; w_{11} \cdot D^{-w_{12}} \cdot \left((S + 1)^{w_{13}} - 1\right) \cdot e^{w_{14}(1 - R)}\right)$$

- **Paridade Python ↔ TypeScript:**
  - `agents/kurisu/cards/fsrs.py` e `webapp/frontend/src/pages/kurisu/cards/core/fsrs.ts` implementam exatamente as mesmas equações e constantes default FSRS-6.
  - Um arquivo compartilhado `tests/fixtures/fsrs6_golden.json` (gerado/verificado contra a especificação oficial `open-spaced-repetition/fsrs-rs`) é executado tanto por `pytest` quanto por `vitest`.

### 1.2. Scheduler v3 & Adaptações para TDAH

- **Virada do dia de estudo:** `study_day(ts, rollover_hour=4)` em `America/Sao_Paulo` — revisões entre `00:00` e `03:59` pertencem ao dia de estudo anterior.
- **Prioridade de filas:**
  1. `Learning / Relearning` vencidos (`due_at <= now`);
  2. `Review` + `Interday Learning` + `New` (mix configurável: antes/misturado/depois);
  3. `Learn Ahead` (cards de `Learning` com vencimento dentro de `learn_ahead_min`, padrão 20 min).
- **Hierarquia `Pai::Filho`:** limite diário do pai governa a soma dos filhos; override `"só hoje"` gravado com `override_date = study_day`.
- **Siblings:** enterramento automático até a próxima virada de `04:00` para irmãos (`same note_id`, `card.id != current`) conforme `bury_new_siblings`, `bury_review_siblings`, `bury_interday_learning_siblings`.
- **Ordenação da fila de revisão:** `due_asc`, `retrievability_desc` (**padrão em retomada de backlog**), `retrievability_asc`, `difficulty_asc` (**padrão no Modo Baixa Energia**), `interval_asc`, `random`.
- **Modo 2 botões:** mapeia `Errei → G=1 (Again)` e `Lembrei → G=3 (Good)` — matematicamente suportado pelo FSRS-6 sem distorção.
- **Easy Days:** pesos `[seg..dom]` em `{0.0, 0.5, 1.0}` usados pelo fuzzing para empurrar revisões para dias normais e achatar picos.
- **Otimizador FSRS & CMRR (`optimizer.py`):** com $\ge 400$ revisões no preset, otimiza $w_0 \dots w_{20}$ minimizando log-loss com regularização L2 em torno dos pesos default (usando `scipy.optimize.minimize` L-BFGS-B ou gradiente leve em Python/NumPy se disponível, com fallback limpo); simulador Monte Carlo calcula carga diária esperada para $R_d \in \{0.80, 0.85, 0.90, 0.95\}$.

---

## 2. Importação/Exportação `.apkg`/`.colpkg` & Mídia (`edge-tts` + GCS)

### 2.1. Importador (`agents/kurisu/cards/importer.py`)

1. **Segurança do ZIP:** valida caminhos (anti *zip slip*), tamanho descomprimido total e limite por arquivo antes de extrair para `TemporaryDirectory`.
2. **Detecção de versão:**
   - `collection.anki21b` → descomprime com `zstandard` → SQLite schema 18 (tabelas `notetypes`, `fields`, `templates`, `decks`, `deck_config`, `notes`, `cards`, `revlog`) + manifesto `media` (Protobuf `MediaEntries` comprimido em `zstd`, decodificado em ~25 linhas de Python puro sem exigir lib `protobuf` pesada) + arquivos de mídia descomprimidos com `zstd`.
   - `collection.anki21` / `collection.anki2` → SQLite schema 11 (`col.models`, `col.decks`, `col.dconf` JSON) + manifesto `media` JSON.
3. **Preview em 2 passos (`POST /api/kurisu/cards/import/preview` → `POST /api/kurisu/cards/import/commit`):**
   - Preview salva o pacote temporariamente com `import_token` (TTL 30 min) e devolve: árvore de decks, contagem de NoteTypes/Notes/Cards/Mídias, conflitos por `guid`, presença de `revlog`.
   - Commit (padrão `reset_scheduling=True` → todos os cards entram como `New` prontos para FSRS-6; se `reset_scheduling=False`, faz replay cronológico do `revlog` em FSRS-6).
   - Preserva `guid` e nunca sobrescreve `kurisu_notes` em re-importação de decks atualizados.
4. **Exportador (`exporter.py`):** gera `.apkg` válido (`.anki21` SQLite + JSON `media` + arquivos de mídia baixados do GCS), garantindo compatibilidade universal com Anki Desktop e AnkiDroid.

### 2.2. Mídia & `edge-tts` (`agents/kurisu/cards/media.py`)

- **Armazenamento:** reutiliza o bucket existente **`KURISU_ATTACHMENTS_BUCKET`** (sem lifecycle de expiração; **nunca** o bucket de backup de 30 dias), sob o prefixo `cards/media/<sha[:2]>/<sha><ext>`. Upload para o GCS acontece **antes** do `INSERT` em `anki_media` (mesma invariante de `agents/kurisu/notes/attachments.py`).
- **Tipos aceitos (validados por magic bytes / sniff):** áudio (`.mp3`, `.ogg`, `.opus`, `.wav`, `.m4a`), imagem (`.png`, `.jpg`, `.webp`, `.gif`, `.avif`, `.svg` sanitizado para Image Occlusion), fontes (`.woff2`, `.woff`, `.ttf`, `.otf` — preservando arquivos `_fonte.*` no Check Media).
- **Motor TTS (`TtsProvider` abstraction):**
  - Implementação padrão: **`EdgeTtsProvider`** (`edge-tts`) com vozes configuráveis por idioma (`ja-JP-NanamiNeural`, `ja-JP-KeitaNeural`, `en-US-AriaNeural`, `pt-BR-FranciscaNeural`).
  - Gera `.mp3`, calcula SHA-256, faz upload deduplicado no GCS e retorna `[sound:tts_<lang>_<sha[:12]>.mp3]`.
  - Interface abstrata permite plugar fallback (ex.: Google Cloud TTS) sem tocar nos chamadores.

---

## 3. Renderização Segura de Templates & Suporte Japonês (`templates.py` + `CardStage.tsx`)

- **Motor Mustache Anki (Python + TypeScript):**
  - `{{Field}}`, `{{FrontSide}}`, `{{#Field}}...{{/Field}}`, `{{^Field}}...{{/Field}}` (com suporte a aninhamento).
  - Filtros: `text:`, `type:` (renderiza `<input>` na frente e diff caractere-a-caractere no verso), `cloze:` e `cloze-only:` (`{{c1::resp::dica}}`), `hint:`, `furigana:` / `kana:` / `kanji:` (`食[た]べる` → `<ruby>食<rt>た</rt></ruby>べる`), `[sound:...]`.
  - KaTeX (`\(...\)`, `\[...\]`, `$$...$$`) usando a dependência `katex` já presente em `webapp/frontend/package.json`.
  - Detecção automática (ou explícita no NoteType) de `lang="ja"` para tipografia japonesa correta (evitando fallback de glifo chinês simplificado).
- **Isolamento no Frontend (`CardStage.tsx`):**
  - Renderização dentro de `<iframe sandbox="allow-scripts">` (sem `allow-same-origin`!), com CSP `default-src 'none'; style-src 'unsafe-inline' blob:; font-src blob: data:; img-src blob: data:; script-src 'unsafe-inline';`.
  - Mídias (imagens, `_fontes`) são entregues ao iframe como `blob:`/`data:` pré-carregados pelo host autenticado (ou do Cache API offline), **sem** expor cookies da Makima.
  - Ponte `postMessage` tipada: `{type: 'resize', height}`, `{type: 'playAudio', filename}`, `{type: 'typeAnswer', value}`.
  - **`Kurisu Notes`** renderiza fora do iframe, num cartão Liquid Glass colapsável do Design System logo abaixo do verso.

---

## 4. Arquitetura Backend, API & MCP `/mcp/kurisu`

### 4.1. Pacote `agents/kurisu/cards/`

```text
agents/kurisu/cards/
├── AGENTS.md (+ symlinks CLAUDE.md, GEMINI.md)
├── __init__.py
├── schema_pg.sql          # 10 tabelas anki_* (idempotente, registrado em scripts/setup_schemas.py)
├── fsrs.py                # Motor puro FSRS-6 (sem banco)
├── scheduler.py           # Filas v3, Easy Days, siblings, retomada acolhedora (sem banco)
├── templates.py           # Parser Mustache/Cloze/Furigana/Audio/texto limpo (sem banco)
├── media.py               # GCS (KURISU_ATTACHMENTS_BUCKET) + EdgeTtsProvider + Check Media
├── importer.py            # .apkg/.colpkg (anki2/anki21/anki21b zstd+protobuf) + CSV
├── exporter.py            # .apkg/.colpkg + JSON/CSV
├── optimizer.py           # Otimizador L-BFGS-B dos pesos FSRS-6 + simulador CMRR
├── stats.py               # Agregações puras (True Retention, Future Due, S/D, horários)
├── browser.py             # Parser de busca estilo Anki → SQL parametrizado seguro
├── tools.py               # CRUD Postgres, revisão, Undo, melhoria híbrida + rollback
├── mcp_tools.py           # Tools MCP (acopladas em mcp_servers/makima/registry.py sob /mcp/kurisu)
├── habit_provider.py      # Provider kurisu_cards para agents/kaguya/habit_source_providers.py
└── rag_exporter.py        # Exportador de resumos de decks para agents/kurisu/rag_local/
```

### 4.2. Rotas HTTP (`webapp/backend/routers/kurisu_cards.py`)

Todas protegidas por `Depends(require_user)`:
- `GET/POST/PATCH/DELETE /api/kurisu/cards/decks` (+ `/decks/{id}/override`, `/decks/{id}/rebuild`, `/decks/{id}/empty`)
- `GET/POST/PATCH/DELETE /api/kurisu/cards/presets` (+ `/presets/{id}/optimize`, `/presets/{id}/simulate`)
- `GET/POST/PATCH/DELETE /api/kurisu/cards/notetypes`
- `GET/POST/PATCH/DELETE /api/kurisu/cards/notes` (+ `/notes/{id}/improve`)
- `GET /api/kurisu/cards/queue` (parâmetros `deck_id`, `mode=normal|low_energy|recovery`, `limit`)
- `POST /api/kurisu/cards/review` (registra avaliação `1..4` com `client_rev_id` UUID, retorna próximo estado + dados de Undo)
- `POST /api/kurisu/cards/review/undo` (reverte última revisão)
- `POST /api/kurisu/cards/backlog/smooth` (aplica redistribuição suave após aprovação explícita)
- `GET /api/kurisu/cards/browser` + `POST /api/kurisu/cards/browser/bulk` (com Undo)
- `POST /api/kurisu/cards/import/preview` + `POST /api/kurisu/cards/import/commit`
- `GET /api/kurisu/cards/export/{deck_id}.apkg`
- `GET /api/kurisu/cards/media/{filename}` (sessão obrigatória, `Cache-Control: private, max-age=31536000, immutable`) + `POST /api/kurisu/cards/media/upload` + `POST /api/kurisu/cards/media/tts`
- `GET/POST /api/kurisu/cards/proposals` (`/{batch_id}/apply`, `/{batch_id}/revert`)
- `POST /api/kurisu/cards/sync/pull` + `POST /api/kurisu/cards/sync/push` (delta offline)
- `GET /api/kurisu/cards/stats` + `POST /api/kurisu/cards/maintenance/check`

### 4.3. Contrato MCP (`/mcp/kurisu` — consumo pelo Hermes no Telegram/WhatsApp/Discord)

- **Leitura:** `listar_decks_cards`, `inspecionar_notetype_cards`, `ler_deck_cards`, `buscar_cards`, `ler_card`, `listar_leeches_cards`, `estatisticas_cards`.
- **Escrita & TTS:** `criar_deck_cards`, `criar_card`, `criar_cards_em_lote`, `editar_card`, `suspender_card`.
- **Melhoria híbrida segura de decks importados:** `melhorar_card` (1 card, grava snapshot), `propor_melhoria_deck` (lote, devolve diff + `batch_id`), `aplicar_melhoria_deck(batch_id)`, `desfazer_melhoria_deck(batch_id)`, `propor_edicao_template(notetype_id, ...)`.
- **Pontes:** `sugerir_cards_da_nota(note_id)` (Caderno → proposta de cards).
- **Skill do Hermes:** `hermes/skills/kurisu-cards/SKILL.md` ensinando o protocolo (nunca fazer revisão no chat, sempre gerar proposta + diff para mudanças em lote, usar `gerar_audio=True` em japonês/inglês, zero linguagem de cobrança/streaks).

---

## 5. Base do Frontend (`/kurisu/cards`) — Arcade Zen + Steins;Gate (Lab Kurisu)

### 5.1. Conformidade com `makima-design-system` + Fluxo `impeccable`

- Toda UI mora em `webapp/frontend/src/pages/kurisu/cards/` (lazy-loaded em `KurisuShell.tsx`, preservando 100% das rotas atuais do Caderno).
- **Tokens & Movimento oficiais:** antes de construir a UI (Fase 2), evoluímos `src/design/tokens.json` (rodando `npm run tokens`), `src/design/motion.css` e `src/design/ui/icons.ts` com os novos tokens/keyframes/ícones necessários — **zero CSS literal fora do DS**.
- **Laboratório no `/design`:** na entrada da Fase 2, montamos 3 refinamentos da direção **Arcade Zen + Steins;Gate (Lab Kurisu)** em claro, escuro e `390px` para validação ao vivo antes de consolidar a tela final.

### 5.2. Receitas de Animação & Dopamina (`transitions-dev` + `transitions-polish` + `impeccable overdrive`)

- **Pilha 3D + Tilt especular (`19-card-tilt`) + Arremesso Elástico (GSAP/Swipe):** 3 cartas translúcidas atrás do card ativo; inclinação 3D com *cursor glare* no vidro; responder arremessa a carta (direita = acerto + partículas; esquerda suave = *Again* deslizando pro fundo da pilha sem vermelho punitivo).
- **`Card resize` (`01-card-resize`) + `Accordion expand` (`21-accordion`):** virar o card e abrir `Kurisu Notes` cresce suavemente sem salto de layout.
- **Odômetro 3D Nixie/mono (`26-spinning-counter` + `02-number-pop-in`):** contadores do bloco (ex.: `4/5`) e salto de Estabilidade (`+18d`) giram em tambor 3D com `--ds-font-mono`.
- **Barra de energia do bloco (5 cards) + Partículas Canvas 60fps (`23-like-button`) + `Success check` (`10-success-check`) + `TextReveal`:** micro-recompensa tátil e celebração limpa ao fechar cada bloco de 5 cards (zero streak de dias!).
- **`AudioBar` com Waveform viva (Canvas + Web Audio)** + `Icon swap` (`09-icon-swap`) reagindo ao áudio japonês em tempo real.
- **Sons táteis sintéticos (Web Audio API, 0 KB, desligável)** em escala pentatônica sutil durante o bloco + **haptics nativo (`@capacitor/haptics`)** — pausados automaticamente enquanto o áudio do card toca.
- **Estados de IA da Kurisu:** `Matrix dot loader` (`31-matrix-loader`) + `Thinking states` (`28-thinking-states`) + `Streaming text` (`30-streaming-text`).
- **Controles refinados:** `Tabs sliding` (`16-tabs-sliding`), `Magnetic slider` (`38-magnetic-slider`) para `Desired Retention`, `Plus to menu morph` (`20-plus-menu-morph`), `Input clear with dissolve` (`13-input-clear-dissolve`), `Banner stacking` (`32-banner-stacking`), `Toggle` (`27-toggle`), **View Transitions API** e **Virtual Scrolling** (60fps no Browser com 20k+ cards).
- **Polimento obrigatório:** `transitions-polish` (saídas sempre mais rápidas e sem bounce; staggers < 300ms; `prefers-reduced-motion` e `[data-ds-motion="off"]` 100% respeitados) + `impeccable detect` + `npm run audit:design` + `npm test` + QA Desktop (`1900×1204`) e Mobile (`400×844`).

---

## 6. Offline-First Architecture (Fase 5)

- **IndexedDB (`cardsDb.ts`):** espelha `decks`, `presets`, `notetypes`, `notes`, `cards`, `revlog_outbox` e `media_meta`.
- **Media Cache (`mediaCache.ts`):** prefetch automático dos próximos 30 cards + ação *"Disponível offline"* por deck (baixa áudios/imagens/`_fontes` para Cache API / Capacitor Filesystem com barra de progresso).
- **Delta Sync (`syncEngine.ts`):** integrado ao `onOfflineSynced` existente em `webapp/frontend/src/lib/offlineWrites.ts`. Revisões offline gravam em `revlog_outbox` com `client_rev_id` UUID, aplicam `fsrs.ts` instantaneamente e enviam ao `/api/kurisu/cards/sync/push` ao reconectar. O backend faz `ON CONFLICT (client_rev_id) DO NOTHING` e recomputa o estado do card por replay ordenado do `revlog` quando há revisões concorrentes de múltiplos dispositivos.

---

## 7. Estratégia de Verificação

- **Backend puro:** `pytest tests/agents/test_kurisu_cards_*.py` (FSRS-6 golden, Scheduler v3, Templates/Furigana/Cloze, Importer `.anki21`/`.anki21b`, Exporter round-trip, Browser search SQL safety, Hybrid improvement + rollback, Optimizer, Stats).
- **Frontend puro + componentes:** `npm test` (Vitest em `node:22`: `fsrs.ts` contra o mesmo `fsrs6_golden.json`, `scheduler.ts`, `templates.ts`, `ReviewScreen`, `DecksScreen`, `ImportDialog`, offline outbox).
- **Segurança & Design System:** `./scripts/makima-check all` (`guardrails`, `backend`, `frontend`, `preview`), `impeccable detect --json`, `npm run audit:design` e inspeção visual em Desktop (`1900×1204`) + Mobile (`400×844`) claro e escuro.
