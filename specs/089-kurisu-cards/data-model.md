# Data Model: Flashcards da Kurisu (spec 089)

Schema PostgreSQL idempotente em `agents/kurisu/cards/schema_pg.sql` (registrado em `scripts/setup_schemas.py` e documentado em `docs/referencia/POSTGRES.md` ao implementar). Todas as datas/timestamps usam `TIMESTAMPTZ` com derivação de dia local via `AT TIME ZONE 'America/Sao_Paulo'`.

---

## 1. Diagrama ER

```mermaid
erDiagram
    anki_deck_presets ||--o{ anki_decks : "preset_id"
    anki_decks ||--o{ anki_decks : "parent_id (hierarquia ::)"
    anki_notetypes ||--o{ anki_notes : "notetype_id"
    anki_notes ||--o{ anki_cards : "note_id (1..N siblings)"
    anki_decks ||--o{ anki_cards : "deck_id / orig_deck_id"
    anki_cards ||--o{ anki_revlog : "card_id (append-only)"
    anki_notes ||--o{ anki_note_media : "note_id"
    anki_media ||--o{ anki_note_media : "media_id"
    anki_notes ||--o{ anki_note_revisions : "note_id"
    anki_notetypes ||--o{ anki_note_revisions : "notetype_id"
```

---

## 2. Tabelas PostgreSQL (`anki_*`)

### 2.1. `anki_config` (singleton `id = 1`)
Configurações globais da coleção.

| Coluna | Tipo | Restrições | Padrão | Descrição |
|---|---|---|---|---|
| `id` | `SMALLINT` | `PRIMARY KEY CHECK (id = 1)` | `1` | Singleton |
| `rollover_hour` | `SMALLINT` | `NOT NULL CHECK (0..23)` | `4` | Hora da virada do dia de estudo (`America/Sao_Paulo`) |
| `learn_ahead_min` | `INTEGER` | `NOT NULL` | `20` | Minutos de antecipação de cards `learning` |
| `two_button_mode` | `BOOLEAN` | `NOT NULL` | `FALSE` | Toggle rápido para Modo 2 botões (`Errei`/`Lembrei`) |
| `show_intervals_on_buttons` | `BOOLEAN` | `NOT NULL` | `TRUE` | Exibir ou ocultar previsão de dias nos botões |
| `sound_fx_enabled` | `BOOLEAN` | `NOT NULL` | `TRUE` | Sons táteis Web Audio (pausados durante áudio do card) |
| `low_energy_batch_size` | `SMALLINT` | `NOT NULL` | `5` | Tamanho do bloco no Modo Baixa Energia |
| `default_tts_voices` | `JSONB` | `NOT NULL` | `{"ja":"ja-JP-NanamiNeural","en":"en-US-AriaNeural","pt":"pt-BR-FranciscaNeural"}` | Vozes padrão `edge-tts` por idioma |
| `updated_at` | `TIMESTAMPTZ` | `NOT NULL` | `NOW()` | Última atualização |

---

### 2.2. `anki_deck_presets`
Configurações reutilizáveis de FSRS-6 e Scheduler v3.

| Coluna | Tipo | Restrições | Padrão | Descrição |
|---|---|---|---|---|
| `id` | `BIGSERIAL` | `PRIMARY KEY` | — | ID do preset |
| `name` | `TEXT` | `NOT NULL UNIQUE` | — | Nome (ex.: `"Padrão"`, `"Japonês"`) |
| `new_per_day` | `INTEGER` | `NOT NULL` | `15` | Limite diário de novos cards |
| `reviews_per_day` | `INTEGER` | `NOT NULL` | `200` | Limite diário de revisões |
| `learning_steps_sec` | `INTEGER[]` | `NOT NULL` | `ARRAY[60, 600]` | Passos de aprendizagem em segundos (`1m 10m`) |
| `relearning_steps_sec` | `INTEGER[]` | `NOT NULL` | `ARRAY[600]` | Passos após erro (`10m`) |
| `desired_retention` | `DOUBLE PRECISION` | `NOT NULL CHECK (0.70..0.99)` | `0.90` | Retenção alvo ($R_d$) do FSRS-6 |
| `fsrs_weights` | `DOUBLE PRECISION[]` | `NOT NULL` | *default FSRS-6 (21)* | Vetor $w_0 \dots w_{20}$ (padrão ou otimizado) |
| `fsrs_optimized_at` | `TIMESTAMPTZ` | — | `NULL` | Última calibração personalizada |
| `max_interval_days` | `INTEGER` | `NOT NULL` | `36500` | Intervalo máximo em dias |
| `easy_days` | `JSONB` | `NOT NULL` | `[1,1,1,1,1,1,1]` | Multiplicador de carga Seg..Dom (`0`, `0.5`, `1`) |
| `bury_new_siblings` | `BOOLEAN` | `NOT NULL` | `TRUE` | Enterrar irmãos novos |
| `bury_review_siblings` | `BOOLEAN` | `NOT NULL` | `TRUE` | Enterrar irmãos em revisão |
| `bury_interday_learning_siblings` | `BOOLEAN` | `NOT NULL` | `TRUE` | Enterrar irmãos em interday learning |
| `leech_threshold` | `INTEGER` | `NOT NULL` | `8` | Lapsos até marcar tag `leech` |
| `leech_action` | `TEXT` | `NOT NULL` | `'tag_only'` | `'tag_only'` \| `'suspend'` |
| `review_sort_order` | `TEXT` | `NOT NULL` | `'due_asc'` | `'due_asc'` \| `'retrievability_desc'` \| `'retrievability_asc'` \| `'difficulty_asc'` \| `'interval_asc'` \| `'random'` |
| `new_mix_mode` | `TEXT` | `NOT NULL` | `'after'` | `'before'` \| `'mix'` \| `'after'` |
| `autoplay_audio` | `BOOLEAN` | `NOT NULL` | `TRUE` | Tocar `[sound:...]` automaticamente |
| `updated_at` | `TIMESTAMPTZ` | `NOT NULL` | `NOW()` | Timestamp para delta sync |

---

### 2.3. `anki_decks`
Árvore de baralhos (`Pai::Filho::Neto`) e Baralhos Filtrados temporários.

| Coluna | Tipo | Restrições | Padrão | Descrição |
|---|---|---|---|---|
| `id` | `BIGSERIAL` | `PRIMARY KEY` | — | ID do baralho |
| `name` | `TEXT` | `NOT NULL UNIQUE` | — | Nome completo com `::` (ex.: `"Japonês::Kaishi 1.5k"`) |
| `parent_id` | `BIGINT` | `REFERENCES anki_decks(id) ON DELETE CASCADE` | `NULL` | Deck pai na árvore |
| `preset_id` | `BIGINT` | `NOT NULL REFERENCES anki_deck_presets(id)` | — | Preset atribuído |
| `lang` | `TEXT` | — | `NULL` | Idioma opcional (`'ja'`, `'en'`, `'pt'`) — ativa `lang="ja"` e voz TTS padrão |
| `description_md` | `TEXT` | `NOT NULL` | `''` | Descrição em Markdown |
| `is_filtered` | `BOOLEAN` | `NOT NULL` | `FALSE` | `TRUE` para Filtered Deck / Custom Study |
| `filter_query` | `TEXT` | — | `NULL` | Query Anki do Filtered Deck |
| `filter_limit` | `INTEGER` | — | `NULL` | Limite de cards no Filtered Deck |
| `filter_reschedule` | `BOOLEAN` | `NOT NULL` | `TRUE` | Se revisões alteram o FSRS real |
| `rag_indexed` | `BOOLEAN` | `NOT NULL` | `TRUE` | Se o deck participa da indexação no `rag_local` da Kurisu |
| `today_new_override` | `INTEGER` | — | `NULL` | Override temporário de novos só para `override_date` |
| `today_rev_override` | `INTEGER` | — | `NULL` | Override temporário de revisões só para `override_date` |
| `override_date` | `DATE` | — | `NULL` | Dia de estudo do override |
| `collapsed` | `BOOLEAN` | `NOT NULL` | `FALSE` | Estado colapsado na árvore |
| `deleted_at` | `TIMESTAMPTZ` | — | `NULL` | Soft delete para delta sync offline |
| `created_at` | `TIMESTAMPTZ` | `NOT NULL` | `NOW()` | Criação |
| `updated_at` | `TIMESTAMPTZ` | `NOT NULL` | `NOW()` | Atualização |

---

### 2.4. `anki_notetypes`
Modelos de nota (Basic, Reversed, Type-in, Cloze, Image Occlusion e todos os importados via `.apkg`).

| Coluna | Tipo | Restrições | Padrão | Descrição |
|---|---|---|---|---|
| `id` | `BIGSERIAL` | `PRIMARY KEY` | — | ID local |
| `anki_mid` | `BIGINT` | — | `NULL` | `mid` original do Anki (quando importado) |
| `name` | `TEXT` | `NOT NULL` | — | Nome do NoteType (ex.: `"Kaishi 1.5k"`) |
| `kind` | `TEXT` | `NOT NULL CHECK (kind IN ('standard','cloze','image_occlusion'))` | `'standard'` | Tipo estrutural |
| `lang` | `TEXT` | — | `NULL` | Idioma padrão (`'ja'`, `'en'`…) |
| `fields` | `JSONB` | `NOT NULL` | `'[]'` | `[{ord, name, sticky, rtl, font, size, description}]` |
| `templates` | `JSONB` | `NOT NULL` | `'[]'` | `[{ord, name, qfmt, afmt, bqfmt, bafmt}]` |
| `css` | `TEXT` | `NOT NULL` | `''` | CSS compartilhado dos cards desse modelo |
| `sort_field_idx` | `SMALLINT` | `NOT NULL` | `0` | Índice do campo usado como `sort_field` |
| `deleted_at` | `TIMESTAMPTZ` | — | `NULL` | Soft delete para sync |
| `updated_at` | `TIMESTAMPTZ` | `NOT NULL` | `NOW()` | Timestamp para sync |

---

### 2.5. `anki_notes`
Conteúdo do conhecimento (gera 1..N cards).

| Coluna | Tipo | Restrições | Padrão | Descrição |
|---|---|---|---|---|
| `id` | `BIGSERIAL` | `PRIMARY KEY` | — | ID da nota |
| `guid` | `TEXT` | `NOT NULL UNIQUE` | — | Identificador global Anki (dedup em re-importação!) |
| `notetype_id` | `BIGINT` | `NOT NULL REFERENCES anki_notetypes(id)` | — | Modelo da nota |
| `fields` | `JSONB` | `NOT NULL` | `'{}'` | Mapa `{"Word": "食べる", "Word Audio": "[sound:...]"}` |
| `kurisu_notes` | `TEXT` | `NOT NULL` | `''` | Bloco dedicado da Kurisu (mnemônicos, explicações PT-BR) — preservado em re-imports |
| `sort_field` | `TEXT` | `NOT NULL` | `''` | Texto limpo do campo principal (ordenação/busca) |
| `checksum` | `BIGINT` | `NOT NULL` | `0` | Checksum rápido do 1º campo para detectar duplicatas |
| `tags` | `TEXT[]` | `NOT NULL` | `'{}'` | Tags hierárquicas (`jlpt::n5`, `leech`, `marked`) |
| `source_ref` | `JSONB` | — | `NULL` | Ponte: `{"domain":"kurisu_note"|"violet_bullet", "id":"..."}` |
| `search_tsv` | `TSVECTOR` | `GENERATED ALWAYS` | — | FTS sobre `sort_field`, texto limpo dos campos e `kurisu_notes` |
| `deleted_at` | `TIMESTAMPTZ` | — | `NULL` | Soft delete para sync |
| `created_at` | `TIMESTAMPTZ` | `NOT NULL` | `NOW()` | Criação |
| `updated_at` | `TIMESTAMPTZ` | `NOT NULL` | `NOW()` | Atualização |

*Índices:* `UNIQUE(guid)`, `GIN(tags)`, `GIN(search_tsv)`, `(checksum)`, `(notetype_id)`, `(updated_at)`.

---

### 2.6. `anki_cards`
Unidade agendada pelo FSRS-6 e Scheduler v3.

| Coluna | Tipo | Restrições | Padrão | Descrição |
|---|---|---|---|---|
| `id` | `BIGSERIAL` | `PRIMARY KEY` | — | ID do card |
| `note_id` | `BIGINT` | `NOT NULL REFERENCES anki_notes(id) ON DELETE CASCADE` | — | Nota-mãe |
| `template_ord` | `SMALLINT` | `NOT NULL` | `0` | Índice do template (ou número do Cloze / máscara IO `0..N-1`) |
| `deck_id` | `BIGINT` | `NOT NULL REFERENCES anki_decks(id)` | — | Deck atual |
| `orig_deck_id` | `BIGINT` | `REFERENCES anki_decks(id)` | `NULL` | Deck original quando está num Filtered Deck |
| `queue` | `TEXT` | `NOT NULL` | `'new'` | `'new'` \| `'learn'` \| `'review'` \| `'day_learn'` \| `'suspended'` \| `'user_buried'` \| `'sched_buried'` |
| `prev_queue` | `TEXT` | — | `NULL` | Fila restaurada ao desenterrar/reativar |
| `buried_until_day` | `DATE` | — | `NULL` | Dia de estudo em que o bury expira automaticamente |
| `step_index` | `SMALLINT` | `NOT NULL` | `0` | Índice atual em `learning_steps_sec` / `relearning_steps_sec` |
| `due_at` | `TIMESTAMPTZ` | — | `NULL` | Próximo vencimento (`learn`/`review`/`day_learn`) |
| `due_order` | `BIGINT` | `NOT NULL` | `0` | Ordem na fila de `new` |
| `interval_days` | `DOUBLE PRECISION` | `NOT NULL` | `0` | Último intervalo agendado em dias |
| `stability` | `DOUBLE PRECISION` | — | `NULL` | **FSRS-6 $S$** (em dias; `NULL` enquanto `new`) |
| `difficulty` | `DOUBLE PRECISION` | — | `NULL` | **FSRS-6 $D \in [1, 10]$** (`NULL` enquanto `new`) |
| `last_review_at` | `TIMESTAMPTZ` | — | `NULL` | Última revisão real (base para calcular $t$ e $R(t, S)$) |
| `reps` | `INTEGER` | `NOT NULL` | `0` | Total de revisões |
| `lapses` | `INTEGER` | `NOT NULL` | `0` | Total de lapsos (`Again` em `review`) |
| `flag` | `SMALLINT` | `NOT NULL CHECK (0..7)` | `0` | Cor da flag (`0` = nenhuma, `1..7` = cores Anki) |
| `legacy_ease` | `DOUBLE PRECISION` | `NOT NULL` | `2.5` | Mantido para exportação reversa `.apkg` |
| `deleted_at` | `TIMESTAMPTZ` | — | `NULL` | Soft delete para sync |
| `created_at` | `TIMESTAMPTZ` | `NOT NULL` | `NOW()` | Criação |
| `updated_at` | `TIMESTAMPTZ` | `NOT NULL` | `NOW()` | Atualização |

*Índices:* `UNIQUE(note_id, template_ord)`, `(deck_id, queue, due_at)`, `(deck_id, queue, due_order)`, `(orig_deck_id)`, `(updated_at)`.

---

### 2.7. `anki_revlog` (Append-Only — Fonte Única da Verdade)

| Coluna | Tipo | Restrições | Padrão | Descrição |
|---|---|---|---|---|
| `id` | `BIGSERIAL` | `PRIMARY KEY` | — | Sequencial local |
| `client_rev_id` | `UUID` | `NOT NULL UNIQUE` | `gen_random_uuid()` | Chave de idempotência para sync offline (CRDT) |
| `card_id` | `BIGINT` | `NOT NULL REFERENCES anki_cards(id) ON DELETE CASCADE` | — | Card revisado |
| `deck_id` | `BIGINT` | `NOT NULL` | — | Snapshot do deck no momento da revisão |
| `reviewed_at` | `TIMESTAMPTZ` | `NOT NULL` | `NOW()` | Instante real da revisão |
| `rating` | `SMALLINT` | `NOT NULL CHECK (1..4)` | — | `1=Again`, `2=Hard`, `3=Good`, `4=Easy` |
| `review_type` | `TEXT` | `NOT NULL` | — | `'learn'` \| `'review'` \| `'relearn'` \| `'filtered'` \| `'manual'` |
| `interval_days` | `DOUBLE PRECISION` | `NOT NULL` | `0` | Novo intervalo calculado |
| `last_interval_days` | `DOUBLE PRECISION` | `NOT NULL` | `0` | Intervalo anterior |
| `stability_before` | `DOUBLE PRECISION` | — | `NULL` | $S$ antes |
| `stability_after` | `DOUBLE PRECISION` | — | `NULL` | $S$ depois |
| `difficulty_before` | `DOUBLE PRECISION` | — | `NULL` | $D$ antes |
| `difficulty_after` | `DOUBLE PRECISION` | — | `NULL` | $D$ depois |
| `elapsed_days` | `DOUBLE PRECISION` | `NOT NULL` | `0` | $t$ real decorrido desde a última revisão |
| `duration_ms` | `INTEGER` | `NOT NULL` | `0` | Tempo de resposta (limitado a `max_answer_ms`, padrão 60s) |
| `state_before_json` | `JSONB` | — | `NULL` | Snapshot compacto do card antes da revisão (para `Undo` instantâneo) |
| `undone_at` | `TIMESTAMPTZ` | — | `NULL` | Se desfeita via `Ctrl+Z` (excluída de stats e otimizador) |

*Índices:* `UNIQUE(client_rev_id)`, `(card_id, reviewed_at)`, `(reviewed_at) WHERE undone_at IS NULL`, `(deck_id, reviewed_at) WHERE undone_at IS NULL`.

---

### 2.8. `anki_media` e `anki_note_media`

- **`anki_media`**: `id BIGSERIAL PK`, `filename TEXT NOT NULL UNIQUE`, `sha256 TEXT NOT NULL`, `mime_type TEXT NOT NULL`, `size_bytes BIGINT NOT NULL`, `gcs_key TEXT NOT NULL`, `kind TEXT NOT NULL` (`'audio'` \| `'image'` \| `'font'` \| `'other'`), `source TEXT NOT NULL` (`'import'` \| `'upload'` \| `'tts'` \| `'recording'`), `created_at TIMESTAMPTZ`.
  - Índice em `(sha256)` para deduplicação de objetos no GCS (`cards/media/<sha[:2]>/<sha><ext>`).
- **`anki_note_media`**: `note_id BIGINT REFERENCES anki_notes(id) ON DELETE CASCADE`, `media_id BIGINT REFERENCES anki_media(id) ON DELETE CASCADE`, `field_name TEXT NOT NULL`, `PRIMARY KEY (note_id, media_id, field_name)`. Permite **Check Media** instantâneo (mídias órfãs / faltantes) e prefetch direcionado por deck!

---

### 2.9. `anki_note_revisions` (Melhorias Híbridas da Kurisu + Diff + Rollback)

| Coluna | Tipo | Restrições | Padrão | Descrição |
|---|---|---|---|---|
| `id` | `BIGSERIAL` | `PRIMARY KEY` | — | ID da revisão |
| `batch_id` | `UUID` | `NOT NULL` | — | Agrupa edições de uma mesma proposta/melhoria em lote |
| `note_id` | `BIGINT` | `REFERENCES anki_notes(id) ON DELETE CASCADE` | `NULL` | Preenchido quando altera uma nota |
| `notetype_id` | `BIGINT` | `REFERENCES anki_notetypes(id) ON DELETE CASCADE` | `NULL` | Preenchido quando altera template/CSS |
| `actor` | `TEXT` | `NOT NULL CHECK (actor IN ('user','agent'))` | — | Quem propôs/aplicou |
| `reason` | `TEXT` | `NOT NULL` | `''` | Explicação curta da melhoria |
| `before_json` | `JSONB` | `NOT NULL` | — | Snapshot exato antes (`fields`, `kurisu_notes`, `tags` ou `templates`/`css`) |
| `after_json` | `JSONB` | `NOT NULL` | — | Estado proposto/aplicado |
| `status` | `TEXT` | `NOT NULL CHECK (status IN ('proposed','applied','reverted','rejected'))` | `'proposed'` | Ciclo de vida da melhoria |
| `created_at` | `TIMESTAMPTZ` | `NOT NULL` | `NOW()` | Criação da proposta |
| `applied_at` | `TIMESTAMPTZ` | — | `NULL` | Quando o usuário aprovou |
| `reverted_at` | `TIMESTAMPTZ` | — | `NULL` | Quando foi desfeita em 1 clique |

*Índices:* `(batch_id)`, `(status, created_at DESC)`, `(note_id, created_at DESC)`.

---

## 3. Espelho Offline no Frontend (IndexedDB `kurisu_cards_v1` — Fase 5)

| Store IndexedDB | Chave | Índices | Uso |
|---|---|---|---|
| `meta` | `key` | — | `last_sync_at`, `config`, `offline_deck_ids[]` |
| `presets` | `id` | `updated_at` | Presets FSRS-6 para agendamento offline |
| `decks` | `id` | `parent_id`, `updated_at` | Árvore de baralhos |
| `notetypes` | `id` | `updated_at` | Templates HTML + CSS para renderizar cards offline |
| `notes` | `id` | `guid`, `notetype_id`, `updated_at` | Campos + `kurisu_notes` + tags |
| `cards` | `id` | `deck_id`, `[deck_id+queue]`, `due_at`, `updated_at` | Fila local calculada por `scheduler.ts` + `fsrs.ts` |
| `revlog_outbox` | `client_rev_id` | `reviewed_at`, `synced` | Revisões feitas offline aguardando push idempotente |
| `media_cache` (Cache API) | `/api/kurisu/cards/media/<filename>` | — | Áudios `.mp3`/`.opus`, imagens e `_fontes` offline |
