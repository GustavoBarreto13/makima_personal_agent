# Research: Caderno da Kurisu

Cada decisão: o que foi escolhido, por quê, e o que foi descartado. Nenhum `NEEDS CLARIFICATION` ficou aberto.

## R1. Onde mora o texto: Postgres, não arquivos

- **Decisão**: notas no PostgreSQL (`kurisu_notes.body_md`); o repositório Git é um **espelho**, não a fonte.
- **Por quê**: o container `web` não tem volume persistente (arquivo em disco some no redeploy) e o VPS não enxerga o Google Drive. O Postgres já tem backup diário (pg_dump → GCS). Busca, backlinks e vínculos com agentes são consultas, não varredura de arquivos.
- **Descartado**: pasta de `.md` como fonte (perde busca/vínculos e exige volume); só Obsidian via Drive (inacessível do servidor).

## R2. Busca sem `unaccent`/`pg_trgm`

- **Decisão**: coluna `search_text` (título + corpo, minúsculo, sem acento — gerada em Python por `paths.normalize`) e `search_vec tsvector` calculado com `to_tsvector('portuguese', search_text)`. Busca = `plainto_tsquery('portuguese', q_normalizado)`; seletor rápido por título = `title_norm LIKE q% OR LIKE %q%`.
- **Por quê**: nenhum schema do repo usa `CREATE EXTENSION`; o usuário do banco pode não ter permissão. Normalizar em Python é determinístico e testável.
- **Descartado**: `unaccent` + trigram (dependem de permissão no VPS); busca por `ILIKE` no corpo (lenta e sem stemming); mecanismo externo de busca (infra nova, viola o princípio V).

## R3. Frontmatter sem PyYAML

- **Decisão**: parser mínimo próprio (`mdparse.parse_frontmatter`) para o bloco `---` no topo: chaves simples (`chave: valor`, listas `[a, b]` ou itens `- x`). Chaves desconhecidas e blocos que não consegue interpretar são **preservados byte a byte** (guardados como texto cru), nunca reformatados.
- **Por quê**: só as chaves da Makima (`agente`, `tipo`, `id`, `status`, `nota`, `tags`) precisam ser lidas; reescrever o YAML do usuário (que o Obsidian também edita) corromperia propriedades. Evita dependência nova.
- **Descartado**: PyYAML (reserializa e perde comentários/ordem); ignorar frontmatter (quebra Propriedades do Obsidian).

## R4. Identidade da nota = caminho; vínculo com item = id

- **Decisão**: `kurisu_notes.path` (`Pasta/Sub/Título.md`) é único e é a identidade no espelho; o vínculo com item de agente é por `(agent, entity_type, entity_id)` numa tabela própria, independente do caminho.
- **Por quê**: mover/renomear a nota (FR-014/FR-018) não pode quebrar o vínculo; o Obsidian identifica por caminho.
- **Descartado**: id no nome do arquivo (feio no Obsidian); vínculo só por frontmatter (frágil se o usuário editar à mão — o frontmatter é espelho do vínculo, não a fonte).

## R5. Links resolvidos na escrita, reescritos no rename

- **Decisão**: ao salvar, `mdparse` extrai `[[Nota]]`/embeds; `kurisu_note_links` guarda `target_text` e `target_id` (NULL se a nota não existe, resolvido quando for criada). Renomear/mover roda uma transação que reescreve `[[Antigo]]` → `[[Novo]]` nas notas que apontam, só fora de blocos de código.
- **Por quê**: backlinks viram um `SELECT`; links não resolvidos são "criar ao clicar".
- **Descartado**: resolver só na leitura (backlinks lentos); referência por id no texto (ilegível no Obsidian).

## R6. Concorrência: hash otimista + cópia de conflito

- **Decisão**: toda escrita leva `base_hash` (hash do texto que o cliente viu). Se difere do `content_hash` atual, o servidor **não sobrescreve**: grava o texto recebido como nota `Título (conflito AAAA-MM-DD HHmm).md` na mesma pasta e responde `status: "conflict"` com o id da cópia. Offline reutiliza `Idempotency-Key` + `writeOrQueue`.
- **Por quê**: SC-007 exige 0 sobrescritas silenciosas; um usuário só com várias telas (web + celular + Obsidian) é o cenário real.
- **Descartado**: último-vence (perde texto); lock pessimista (ruim offline); CRDT (fora de escopo, uso individual).

## R7. Versões

- **Decisão**: `kurisu_note_versions` com snapshot do texto anterior quando (a) passaram ≥ 10 min desde o último snapshot ou (b) a origem da escrita mudou (editor, espelho, IA, Hermes, agente) ou (c) antes de restaurar uma versão. Retenção: manter todas por 90 dias, depois 1 por dia.
- **Por quê**: histórico útil sem inchar o banco com um snapshot por tecla.

## R8. Sincronização nota → campos do agente

- **Decisão**: uma função por tipo de item em `entities.py` (`sync_book`, `sync_movie`, `sync_anime`, `sync_series`, `sync_person`) chamada **na mesma transação** do salvamento da nota, dentro de SAVEPOINT (falha do agente não perde a nota; fica registrada em `kurisu_entity_sync_log`). Extrai `## Resenha` → campo geral; cada `### <data>[ · <onde>]` → texto da sessão com aquela data; `## Marcações` → `book_bullets`. Regras: só atualiza o que existe; nunca apaga; datas lidas por parser tolerante (`02/12/2026`, `2 de dez.`, `2026-12-02`; sem ano = ano da nota).
- **Sentido contrário** (agente → nota): a tool/rota do agente chama `entities.write_item_text(agent, type, id, section, text, date=None)`, que altera a seção na nota (criando-a se preciso) e dispara o mesmo sync.
- **Por quê**: Hermes, Letterboxd, MAL e estatísticas continuam lendo as tabelas de hoje (FR-019) sem mudança.
- **Descartado**: campo do agente como fonte (Obsidian não edita de volta naturalmente); duas cópias independentes (duplica onde escrever).

## R9. Espelho Git pela API REST do GitHub

- **Decisão**: `git_sync.py` usa a Git Data API (blobs → tree → commit → update ref) com token fine-grained (`NOTES_GIT_TOKEN`, `NOTES_GIT_REPO`, `NOTES_GIT_ROOT`). Pull compara a árvore remota com `last_commit_sha`; merge em 3 vias por linha (`difflib`, base = versão do último sync). Job a cada 5 min + botão "Sincronizar agora".
- **Por quê**: sem binário `git`, sem volume, funciona do container `web` e do scheduler.
- **Descartado**: clonar com `git` (precisa de disco e binário); Google Drive API (o vault é Git).

## R10. Anexos no GCS, servidos por proxy autenticado

- **Decisão**: upload para `caderno/anexos/` (prefixo no bucket já usado pelo backup), até 20 MB, imagens e PDF; `GET /api/kurisu/attachments/{id}` com `require_user` faz o proxy; no texto `![[anexos/arquivo.png]]`.
- **Por quê**: o container não tem disco; URL pública vazaria anotações privadas.

## R11. Editor: subir o protótipo para `design/ui/note-editor/`

- **Decisão**: mover `editor.ts`, `livePreview.ts`, `commands.ts`, `completions.ts` e o CSS do protótipo para `src/design/ui/note-editor/` e expor `<NoteEditor value onChange … mentions refs notes />`. O `LabNotebook` passa a importá-lo de lá. O motor de texto (`text.ts`) sobe para `design/core/notes.ts` (TS puro, com teste de paridade contra `mdparse.py` por casos compartilhados em JSON).
- **Por quê**: cinco agentes reaproveitam o mesmo editor (FR-017); `design/` nunca chama a rede, então o componente recebe dados e callbacks (autocomplete de notas/pessoas/referências vem da tela).
- **Descartado**: duplicar o editor por agente; um `MarkdownEditor` novo (já existe um simples em `design/ui/markdown.tsx`, sem live preview — fica para usos leves).

## R12. Estado e rede no frontend

- **Decisão**: hooks (sem estado global); um `EditorState` por nota em `Map`; autosave com debounce de 600 ms para o React e 1 s para a rede, por `kurisuApi` + `writeOrQueue` para `PATCH`/`POST` de notas (entram na lista do `idempotency.py`).
- **Por quê**: regras de `pages/CLAUDE.md` e performance validada no protótipo.

## R13. Direção de arte

- **Decisão**: perguntar ao usuário no início da fatia de UI real (regra da skill `makima-design-system`: pergunta única por página). Padrão provisório: a arte `default` com o acento da Kurisu (hue 225).
