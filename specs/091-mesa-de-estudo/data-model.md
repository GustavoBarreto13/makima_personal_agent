# Modelo de dados (spec 091)

PostgreSQL, `TIMESTAMPTZ` em tudo, dias locais por `AT TIME ZONE 'America/Sao_Paulo'`. Cada tabela nasce só na fase que a usa. Schema em `agents/kurisu/estudo/schema_pg.sql`, menos a fila, que fica em `agents/hermes_jobs/schema_pg.sql`. Os dois são idempotentes e registrados em `scripts/setup_schemas.py`.

## Fase 0

### `hermes_jobs`: pedidos em segundo plano

| Coluna | Tipo | Observação |
|---|---|---|
| `id` | UUID PK | |
| `kind` | TEXT | `cards_suggest`, `quiz_generate`, `closing_phrase`, `guide`, `book_page`… |
| `payload` | JSONB | ids e opções; não guarda o texto das notas |
| `status` | TEXT CHECK | `pending`, `running`, `waiting_limit`, `done`, `error`, `cancelled` |
| `dedupe_key` | TEXT | índice único parcial enquanto o pedido está ativo |
| `engine`, `run_id` | TEXT | motor usado e id do run no Hermes |
| `attempts` | INT | até 2 por falha; esperar limite não conta |
| `lease_until`, `not_before` | TIMESTAMPTZ | posse do trabalhador e próxima tentativa |
| `result` | JSONB | resultado já validado |
| `error_code`, `error_message` | TEXT | mensagem em português, sem rastro técnico |
| `duration_ms`, `usage` | INT, JSONB | medição do piloto |
| `created_at`, `updated_at`, `finished_at` | TIMESTAMPTZ | |

```text
pending ─► running ─► done
   ▲          ├─► waiting_limit ─► pending
   │          ├─► error ─► pending (Tentar de novo)
   └─ lease vencido
pending | running | waiting_limit ─► cancelled
```

Pedidos terminados há mais de 90 dias são apagados pela rotina de limpeza que já existe.

## Fase 1

### `kurisu_study_subjects`: assuntos
`id` BIGSERIAL PK · `title` TEXT · `kind` (`notes`, `english`, `book`) · `position` INT · `last_opened_at` · `archived_at` · `created_at` · `updated_at`.
`kind = 'english'` é único.

### `kurisu_study_sources`: fontes do assunto
`id` PK · `subject_id` FK CASCADE · `kind` (`note`, `folder`, `tag`, `theme`) · `ref` TEXT · `excluded` BOOL · `created_at`.
Único por `(subject_id, kind, ref)`. `excluded = true` tira uma nota que entrou por pasta, tag ou tema. A lista final de notas é calculada na leitura.

### `kurisu_study_sessions`: sessões
`id` PK · `subject_id` FK · `origin` (`desk`, `whatsapp`, `telegram`, `discord`, `chat`) · `mode` (`normal`, `low_energy`) · `started_at` · `last_activity_at` · `ended_at` · `closing_phrase`.
Sessão parada há 30 minutos é encerrada na próxima leitura, sem rotina agendada.

### `kurisu_study_events`: histórico
`id` PK · `subject_id` FK · `session_id` FK NULL · `kind` (`quiz_answer`, `doubt_opened`, `doubt_solved`, `difficulty`, `known`, `agreement`, `step_done`, `lesson_done`, `explained`, `writing_practiced`) · `concept` TEXT · `payload` JSONB · `origin` · `source_note_id` TEXT NULL · `client_op_id` UUID UNIQUE · `deleted_at` · `created_at`.
`client_op_id` impede registro em dobro.

### `kurisu_study_sheets`: ficha atual
`subject_id` PK FK · `where_stopped` TEXT · `next_step` TEXT · `version` INT · `updated_by` (`rule`, `ai`, `user`) · `updated_at`.
"Para rever" e "dúvidas abertas" não são gravados: saem dos eventos.

### `kurisu_study_sheet_versions`
`(subject_id, version)` PK · `where_stopped` · `next_step` · `updated_by` · `created_at`.
Frase escrita pelo usuário (`updated_by = 'user'`) não é trocada pela IA na mesma sessão.

### `kurisu_study_messages`: conversa da Mesa
`id` PK · `subject_id` FK · `session_id` FK · `role` (`user`, `assistant`) · `content` TEXT · `citations` JSONB (`n`, `note_id`, `title`, `quote`, `content_hash`) · `grounding` (`notes`, `general`) · `status` (`streaming`, `waiting_limit`, `done`, `stopped`, `error`) · `client_op_id` UUID UNIQUE · `deleted_at` · `created_at`.
Se o limite acabar no meio, a mensagem fica em `waiting_limit` e vira um pedido `chat_answer` na fila; a resposta chega na mesma mensagem.

### `kurisu_study_quizzes`
`id` PK · `subject_id` FK · `session_id` FK · `mode` (`quiz`, `exam`) · `origin` · `config` JSONB · `status` (`generating`, `ready`, `in_progress`, `finished`, `discarded`) · `job_id` UUID NULL · `created_at` · `finished_at`.

### `kurisu_study_questions`
`id` PK · `quiz_id` FK CASCADE · `position` · `type` (`choice`, `true_false`, `fill`, `open`) · `prompt` · `options` JSONB · `answer` JSONB · `explanation` · `concept` · `source_note_id` · `source_quote` · `user_answer` JSONB · `verdict` (`right`, `almost`, `wrong`) · `answered_at` · `discarded_at`.
Uma pergunta só é gravada se `source_quote` existir no texto da nota.

### `kurisu_study_undo`: Desfazer
`id` BIGSERIAL PK · `kind` · `label` · `before` JSONB · `after` JSONB · `created_at` · `undone_at`.
Só desfaz se o estado atual ainda for o `after`; senão, responde conflito e não mexe em nada. Vale por 30 dias, como no Caderno.

## Fase 2

- **`kurisu_study_steps`**: `id` · `subject_id` · `plan_version` · `position` · `title` · `kind` (`read`, `quiz`, `explain`, `cards`, `write`) · `minutes` · `ref` JSONB · `status` (`proposed`, `open`, `done`, `swapped`) · `done_at`. Sem coluna de prazo, de propósito (FR-026).
- **`kurisu_study_messages.personal`** JSONB NULL (coluna nova): a parte "Da sua vida" e as referências usadas, nunca o trecho original do diário. Fica fora do histórico enviado à IA, de notas e de quiz. Some junto com a mensagem.
- **`journal_tutor_analyses`** (já existe): `bullet_id` passa a aceitar vazio, e entra `origin` (`journal`, `desk`). A migração não toca nas linhas atuais.

## Fase 3

- **`kurisu_study_materials`**: `id` · `subject_id` · `kind` (`guide`, `map`, `diagram`, `compare`, `insights`, `podcast`, `slides`) · `title` · `content` JSONB · `citations` JSONB · `sources_hash` TEXT (avisa quando as notas mudaram) · `saved_note_id` · `job_id` · `deleted_at` · `created_at`.

## Fase 4

- **`kurisu_books`**: `id` · `subject_id` · `title` · `language` · `file_path` · `sha256` UNIQUE · `pages` · `index_note_id` · `status` · `deleted_at` · `created_at`.
- **`kurisu_book_lessons`**: `id` · `book_id` · `position` · `title` · `page_from` · `page_to` · `status` (`listed`, `preparing`, `ready`, `partial`) · `note_id`.
- **`kurisu_book_pages`**: `(book_id, page)` PK · `lesson_id` · `text_kind` (`text`, `image`, `mixed`) · `draft_text` · `content` JSONB · `doubts` JSONB · `image_path` · `status` · `attempts`.
- **`kurisu_book_items`**: `id` · `lesson_id` · `page` · `kind` (`vocab`, `grammar`, `exercise`, `dialogue`) · `content` JSONB (`word`, `reading`, `meaning`…) · `needs_check` BOOL · `checked_at`.

## Fase 5

- **`kurisu_study_audio`**: `id` · `material_id` · `position` · `voice` · `text` · `file_path` · `duration_ms`.

## Regras calculadas

| Item | Regra |
|---|---|
| Para rever | erro em 2 das últimas 3 respostas do conceito, ou `difficulty` mais novo que o último `known` |
| Sai da lista | 2 acertos seguidos, ou `known` |
| Dúvidas abertas | `doubt_opened` sem `doubt_solved` ligado a ela |
| Próximo passo | passo aberto do plano; senão dúvida mais antiga; senão o que rever; senão "Conversar" |
| Verdito `almost` | conta como acerto para sair da lista e nunca como erro |
