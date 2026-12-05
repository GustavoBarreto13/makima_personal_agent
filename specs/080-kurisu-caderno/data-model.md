# Data Model: Caderno da Kurisu

Convenções do repo: ids `TEXT` (UUID gerado em Python), `TIMESTAMPTZ`, `ensure_schema()` idempotente sob lock
consultivo (padrão `agents/komi/schema.py`), datas locais via `AT TIME ZONE 'America/Sao_Paulo'`. Detalhe
coluna a coluna vai para `docs/referencia/POSTGRES.md` ao fechar cada fatia.

## Fatia 1 (P1)

### `kurisu_notes`
| Coluna | Tipo | Regra |
|---|---|---|
| `id` | TEXT PK | UUID |
| `path` | TEXT UNIQUE (entre não apagadas) | `Pasta/Sub/Título.md`; identidade no espelho; nunca vazio; sem `..`, sem `\`, sem caractere de controle |
| `title` | TEXT | derivado do texto (primeiro `# Título`, senão 1ª linha); cache para lista/busca |
| `title_norm` | TEXT | minúsculo sem acento (seletor rápido) |
| `folder` | TEXT | pasta da nota (`''` = raiz), derivada de `path` (índice para filtrar por pasta) |
| `preview` | TEXT | primeira linha de texto depois do título, para a lista |
| `last_source` | TEXT | origem da última escrita (alimenta a regra de snapshot de versão) |
| `body_md` | TEXT | texto cru, fonte da verdade (inclui o frontmatter) |
| `frontmatter` | JSONB | chaves lidas do bloco `---` (só as conhecidas); o bloco cru fica em `body_md` |
| `content_hash` | TEXT | SHA-256 do `body_md`; base da concorrência otimista |
| `search_text` | TEXT | título + corpo normalizados |
| `search_vec` | TSVECTOR | `to_tsvector('portuguese', search_text)`, índice GIN |
| `pinned` | BOOLEAN | fixada no topo |
| `word_count` | INT | cache para a faixa de informações |
| `created_at` / `updated_at` | TIMESTAMPTZ | |
| `deleted_at` | TIMESTAMPTZ NULL | lixeira; restaurar zera |

Índice único parcial `(path) WHERE deleted_at IS NULL`; índices em `updated_at DESC`, `title_norm`, GIN em `search_vec`.

### `kurisu_folders`
`path TEXT PK` (sem barra final), `created_at`. Existe para pasta **vazia**; pasta com nota é implícita. Apagar pasta
com notas pede confirmação e move as notas para a lixeira.

### `kurisu_note_tags`
`(note_id → kurisu_notes ON DELETE CASCADE, tag TEXT)` PK composta. `tag` minúscula, `a/b/c`. Reconstruída a cada
salvamento a partir do texto (nunca editada à mão). Índice em `tag`.

### `kurisu_note_versions`
`id`, `note_id`, `body_md`, `source` (`web|git|ai|hermes|agent|restore`), `created_at`. Snapshot do texto **anterior**
conforme R7 do research. Cascade com a nota; `purge` definitivo apaga as versões.

## Fatia 2

### Colunas novas em `kurisu_notes`
`link_key` (nome do arquivo sem `.md`, NFC e minúsculo — a chave que `[[Nota]]` procura), `follow_title` (o nome do arquivo acompanha o
`# Título`) e `has_people` (o texto tem `@[Nome](komi:id)`).

### `kurisu_note_links`
`source_id`, `target_id` (NULL = ainda não existe), `target_text` (como escrito), `link_key`, `kind` (`wikilink|embed`),
`heading` (**`''`** quando não há `#Título` — fora do NULL para caber na chave primária), `context` (linha em volta, para os backlinks),
PK `(source_id, target_text, kind, heading)`.
Resolvido na escrita; reresolvido quando uma nota com aquele nome de arquivo é criada, renomeada ou restaurada.

### `kurisu_meta`
`(key, value)`: guarda `schema_version`. A subida 1→2 preenche `link_key`/`follow_title` e reindexa links, refs e pessoas, uma vez, sob o lock do `ensure_schema`.

### Vínculos de pessoas
Não há tabela nova: a nota usa o contrato da Komi (`sync_people(cur, "kurisu_note", note_id, person_ids)`) e
`agents/kurisu/komi_provider.py` expõe a nota (título e pasta, sem o texto dos "não ditos" — não se aplica aqui) na Memória.

### `kurisu_note_refs`
`(note_id, agent, entity_type, entity_id, label)` — referências `[Rótulo](agente:tipo:id)` extraídas do texto, no
padrão de `journal_refs`.

## Fatia 3 (agentes)

### `kurisu_note_entities`
| Coluna | Regra |
|---|---|
| `note_id` | FK `kurisu_notes` |
| `agent` | `frieren|akane|marin|mai|komi` |
| `entity_type` | `book|movie|anime|series|person` |
| `entity_id` | TEXT |
| `created_at` | |

`UNIQUE (agent, entity_type, entity_id)` → **no máximo uma nota por item**; `UNIQUE (note_id)` → uma nota pertence a
no máximo um item. Item apagado no agente: `kurisu_note_entities` é removida, a nota fica.

### `kurisu_entity_sync_log`
`id`, `note_id`, `agent`, `entity_id`, `direction` (`note_to_agent|agent_to_note`), `ok`, `message`, `created_at`.
Mantém o último erro por item para a faixa da nota ("não foi possível atualizar a Frieren").

### Mapeamento de seções ↔ campos do agente
| Agente | `## Resenha` | `### data` (sessão) | `## Marcações` | `## Anotações` |
|---|---|---|---|---|
| Frieren | `books.notes` | `reading_logs.session_notes` (por `date`) | `book_bullets` (cor + texto + página) | — |
| Akane | `movies.notes` | `movie_watch_logs.review` (por `watched_date`) | — | — |
| Marin | `anime.notes` | `watch_logs.notes` (por data) | — | — |
| Mai | `series.notes` | `series_watch_logs.review` (por data) | — | — |
| Komi | — | — | — | `people.notes` / anotações da pessoa |

## Fatia 4

### `kurisu_attachments`
`id`, `path` (`anexos/<nome>`), `gcs_key`, `mime`, `size`, `sha256`, `created_at`. Duplicata por `sha256` reaproveita o objeto.

### `kurisu_git_state`
Linha única: `last_commit_sha`, `synced_at`, `last_error`, `last_error_at`. Em `kurisu_notes`: `git_blob_sha` e
`git_synced_hash` (versão do último sync = base do merge em 3 vias).

## Estados e transições

- **Nota**: `ativa → lixeira (deleted_at)` → `restaurar` (volta à pasta; se o caminho colidiu, ganha ` (2)`) ou `excluir definitivamente` (apaga nota, links, tags, versões).
- **Escrita**: `base_hash == content_hash` → grava, gera versão se a regra pedir, reindexa (tags, links, refs, vínculos, `search_*`) na **mesma transação**; `base_hash != content_hash` → cria cópia de conflito, nota original intacta.
- **Item de agente**: `sem nota → (primeira escrita) nota criada + vínculo` → `nota ↔ campos sincronizados`.
