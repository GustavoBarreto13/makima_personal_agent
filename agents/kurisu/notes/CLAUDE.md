# Kurisu — Caderno (spec 080)

Caderno de notas em Markdown, estilo Obsidian/Bear, que é a página da Kurisu no webapp (`/kurisu`). As notas moram no
**PostgreSQL**; o espelho Git com o vault do Obsidian, a integração com os agentes e a IA são fatias seguintes
(`specs/080-kurisu-caderno/tasks.md`). **Hoje:** CRUD, pastas (principal) e tags (secundárias), lixeira, versões e busca
(fatia 1) + `[[links]]`, backlinks, menções sem link, `@` pessoas da Komi, `/` itens de outros agentes, modelos e nota do dia
(fatia 2).

## Regras que não se negociam

- **O texto cru (`body_md`) é a fonte da verdade** (inclui o bloco `---` do frontmatter). Título, prévia, tags, palavras
  e busca são derivados em `tools._index`, na **mesma transação** do salvamento — nunca editados à mão.
- **Escrita de texto exige `base_hash`** (SHA-256 hex do UTF-8 que o editor viu). Hash divergente **nunca sobrescreve**:
  vira a cópia `Título (conflito AAAA-MM-DD HHmm)` e a nota original fica intacta (`{"status": "conflict", copy, note}`).
  Se `sha256(body) == content_hash` é reenvio idempotente (fila offline), não conflito.
- **Apagar = lixeira** (`deleted_at`); só `purge_note` destrói (e leva tags e versões junto).
- **Sem extensões do Postgres** (`unaccent`/`pg_trgm` não existem no banco): a busca usa `search_text` normalizado em Python
  (`paths.normalize`) + `to_tsvector('portuguese', …)`.
- Datas locais em America/Sao_Paulo; o servidor só devolve instantes ISO — quem mostra "hoje/ontem" é o front (`lib/dates.ts`).

### Links (fatia 2)

- **`[[link]]` aponta para o nome do arquivo** (Obsidian). `link_key` = nome sem `.md`, NFC + minúsculo, acento mantido.
  `[[Pasta/Nota]]` casa pelo caminho (completo ou final). Nome repetido: vence a nota da mesma pasta da origem, depois a mais antiga;
  o autocomplete insere o caminho quando o nome é ambíguo. Link sem alvo fica pendente (`target_id NULL`) e resolve ao criar,
  renomear ou restaurar a nota; mandar para a lixeira solta os links que apontam para ela.
- **O `# Título` conduz o arquivo** (`follow_title`): o cliente chama `POST /notes/{id}/sync-name` só quando o título "assenta"
  (cursor saiu da linha, blur, troca de nota ou 2,5 s parado). Renome manual para outro nome desliga o `follow_title`; nota do dia,
  modelos e cópias de conflito nascem com ele desligado. Edições por Git/Hermes não renomeiam.
- **Renomear/mover (nota ou pasta) reescreve os links das outras notas na mesma transação** (fora de código, mantendo `#título`,
  `|apelido` e `!`), com versão (origem `agent`) e reindexação; devolve `rewritten_links`/`rewritten_notes`. Mesmo nome de arquivo
  que antes não conta.
- **Tudo que é derivado do texto nasce em `_index`:** tags, links com contexto, refs `[Rótulo](agente:tipo:id)` e pessoas
  `@[Nome](komi:id)` (via `sync_people` da Komi, num SAVEPOINT — se a Komi falhar a nota é gravada assim mesmo).
- **Migração 1→2** roda sozinha em `ensure_schema` (tabela `kurisu_meta`, sob o lock): preenche `link_key`/`follow_title` e reindexa as notas.
- **Nota do dia:** `Notas do dia/AAAA-MM-DD.md`, idempotente, separada do diário da Violet. **Modelos** são notas comuns de `Modelos/`
  (`{{title}}`, `{{date}}`, `{{time}}`, `{{date:DD/MM/YYYY}}`); a pasta é semeada uma vez com 3 exemplos.
- **Komi:** `komi_provider.py` (`entity_type "kurisu_note"`) põe as notas na Memória da pessoa; desvincular tira a menção do texto.

## Arquivos

| Arquivo | O que é |
|---|---|
| `schema_pg.sql` / `schema.py` | 7 tabelas (`kurisu_notes`, `kurisu_folders`, `kurisu_note_tags`, `kurisu_note_versions`, `kurisu_note_links`, `kurisu_note_refs`, `kurisu_meta`), `ensure_schema()` idempotente sob lock consultivo (padrão da Komi) + migração 1→2 |
| `paths.py` | motor PURO: normalizar texto, caminho seguro (`..`, `\`, controle), nome de arquivo, caminho único (`Título (2).md`) |
| `mdparse.py` | motor PURO: frontmatter, título, prévia, tags aninhadas (fora de código), sumário H1–H3, palavras, e (fatia 2) `extract_links`/`extract_people`/`extract_refs`/`extract_tasks`, `rewrite_links`, `find_mentions`, `wrap_mention`. **Espelho de `webapp/frontend/src/design/core/notes.ts`** (a parte de tags/sumário/título + `extractLinks`/`linkKey`; o resto é só Python) — paridade testada com `specs/080-kurisu-caderno/fixtures/mdparse_cases.json` |
| `rules.py` | motor PURO: regra de snapshot de versão (primeira edição, ≥ 10 min, troca de origem, antes de restaurar) e poda |
| `tools.py` | camada de lógica: `create/get/list/update/move/delete/restore/purge_note`, versões, pastas, `get_tree`, `search_notes`, `quick_find`, `home`, `sync_name`, `_index` (tudo que é derivado do texto) |
| `links.py` | índice de links no banco (recebe o cursor da transação): `resolve_target` (caminho × nome, desempate), `write_links`/`write_refs`, `resolve_pending`, `release_links_to`, `link_text_for` (forma nova do alvo ao renomear: nome ou caminho) |
| `templates.py` | motor PURO: variáveis `{{title}}`/`{{date}}`/`{{time}}`, os 3 modelos de exemplo (`SEED`) e `daily_path` |
| `tools_links.py` | camada de lógica: `backlinks`, `unlinked_mentions`, `link_mention`, `suggest_notes`, `resolve_link`, `daily_note`, `list_templates`, `render_template`, `save_as_template`, `strip_person_mention`/`rewrite_person_mentions` (Komi) |
| `../komi_provider.py` | provedor da Komi (`kurisu_note`): as notas que citam a pessoa entram na Memória dela |

Todas as funções devolvem `{"status": "ok" | "error" | "conflict", …}` com mensagem em português; nunca levantam por dado inválido.

## Webapp

Router `webapp/backend/routers/kurisu.py` (`/api/kurisu/*`, rotas em `webapp/docs/API.md`); `POST/PATCH /notes` são
idempotentes (`webapp/backend/idempotency.py`). Frontend: `webapp/frontend/src/pages/kurisu/` + o componente
`NoteEditor` do Design System (`src/design/ui/note-editor/`, CodeMirror 6 com live preview).

## Testes

```bash
python -m pytest tests/agents/test_kurisu_notes_pure.py tests/agents/test_kurisu_notes_sql.py tests/routers/test_kurisu_notes_router.py
python -m pytest tests/agents/test_kurisu_notes_db.py   # precisa de DATABASE_URL (Postgres temporário); sem ele, são pulados
```

`test_kurisu_notes_sql.py` valida a sintaxe das consultas com `pglast` (sem banco). Os testes de banco cobrem a concorrência
(conflito vs. reenvio idempotente), lixeira, versões e a regra de caminho único.
