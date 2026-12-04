# Contrato da API: `/api/kurisu`

Todas as rotas usam `Depends(require_user)`. Corpo de POST/PATCH em modelos Pydantic. Erros de regra: HTTP 400 com
`detail` em português (`_check_result`); dados inválidos: 422. Ids são strings (UUID). Datas em ISO 8601 (instante) e
datas locais `YYYY-MM-DD` (America/Sao_Paulo).

## Fatia 1 — base

| Método e rota | Corpo / query | Resposta |
|---|---|---|
| `GET /notes` | `folder?`, `tag?`, `q?`, `untagged?`, `pinned?`, `limit=200`, `offset=0` | `{items: NoteSummary[], has_more}` ordenado: fixadas, depois `updated_at` desc |
| `POST /notes` | `{title?, folder?, body?, template?}` | `{status:"ok", note: Note}` (201); caminho único (`Título (2).md` se colidir) |
| `GET /notes/{id}` | — | `Note` (inclui `body_md`, `content_hash`, `tags`, `outline`) |
| `PATCH /notes/{id}` | `{body_md?, base_hash, title?, pinned?, source?="web"}` | `{status:"ok", note}` ou `{status:"conflict", copy: NoteSummary, note: Note}` (200) |
| `POST /notes/{id}/move` | `{folder?, title?}` | `{status:"ok", note, rewritten_links: int}` |
| `DELETE /notes/{id}` | — | `{status:"ok"}` (vai para a lixeira) |
| `POST /notes/{id}/restore` | — | `{status:"ok", note}` |
| `DELETE /notes/{id}/purge` | — | `{status:"ok"}` (exige estar na lixeira) |
| `GET /notes/{id}/versions` | — | `{items: {id, source, created_at, words}[]}` |
| `POST /notes/{id}/versions/{vid}/restore` | `{base_hash}` | `{status:"ok", note}` (a versão atual vira snapshot) |
| `GET /trash` | — | `{items: NoteSummary[]}` |
| `GET /tree` | — | `{folders: FolderNode[], tags: TagNode[], counts: {all, untagged, trash}}` |
| `POST /folders` / `PATCH /folders` / `DELETE /folders` | `{path}` / `{path, new_path}` / `{path, confirm}` | `{status:"ok"}`; renomear reescreve os caminhos das notas |
| `GET /search` | `q`, `limit=20` | `{items: {note, snippet}[]}` (texto; ignora acento) |
| `GET /quick` | `q` | `{items: {id, title, path}[]}` (seletor Ctrl+O, por título) |
| `GET /home` | — | `{recent: NoteSummary[], pinned: NoteSummary[], counts}` |

**Tipos**
- `NoteSummary`: `{id, path, folder, title, preview, tags[], pinned, words, updated_at, entity?: {agent, kind, label}}`
- `Note`: `NoteSummary & {body_md, content_hash, created_at, outline: {level,text,from}[], links?: …, entity?: …}`
- `FolderNode`: `{name, path, count, children[]}` · `TagNode`: `{name, path, count, children[]}`

**Regras**
- `PATCH` com `base_hash` ausente → 422; divergente → `status:"conflict"` (nada sobrescrito, FR-009).
- `PATCH` e `POST /notes` entram na lista do `idempotency.py` (header `Idempotency-Key`).
- `source` aceito: `web|ai|hermes|agent`; `git` e `restore` são só internos.
- Texto vazio **não** apaga a nota (só `DELETE`); `body_md` até 1 MB.

## Fatia 2 — conexões (resumo)

`GET /notes/{id}/backlinks` · `GET /notes/{id}/unlinked` · `POST /notes/{id}/link-mention` ·
`GET /notes/suggest?q=` (autocomplete `[[`) · `GET /daily` (nota do dia, cria se precisar) · `GET/POST /templates` ·
`@` usa `GET /api/journal/people/suggest`, `/` usa `GET /api/journal/refs/providers|search` (reaproveitados).

## Fatia 3 — agentes (resumo)

`GET /items/{agent}/{type}/{id}/note` (devolve a nota ligada ou `null`) ·
`PUT /items/{agent}/{type}/{id}/section` `{section, date?, text, base_hash}` (escreve a seção; cria a nota se preciso) ·
os routers de Frieren/Akane/Marin/Mai/Komi ganham o campo `note_id` nas respostas de detalhe.

## Fatias 4–5 — arquivos, espelho e IA (resumo)

`POST /attachments` (multipart) · `GET /attachments/{id}` · `GET /sync` · `POST /sync/run` · `POST /sync/connect` ·
`POST /ask` `{question}` · `POST /notes/{id}/ai/{summary|links|tags|tasks}` (sempre devolve **proposta**).
