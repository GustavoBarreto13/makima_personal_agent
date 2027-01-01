# Kurisu — Caderno (spec 080)

Caderno de notas em Markdown, estilo Obsidian/Bear, que é a página da Kurisu no webapp (`/kurisu`). As notas moram no
**PostgreSQL** (tarefas originais em `specs/080-kurisu-caderno/tasks.md`). **Hoje:** CRUD, pastas (principal) e tags (secundárias), lixeira, versões e busca
(fatia 1) + `[[links]]`, backlinks, menções sem link, `@` pessoas da Komi, `/` itens de outros agentes, modelos
(fatia 2), textos e cartões dos agentes, anexos, espelho Git com o Obsidian, IA nas notas e a organização com Desfazer
(spec 090).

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
  (cursor saiu da linha, blur, troca de nota ou 2,5 s parado). Renome manual para outro nome desliga o `follow_title`;
  modelos e cópias de conflito nascem com ele desligado. Edições por Git/Hermes não renomeiam.
- **Renomear/mover (nota ou pasta) reescreve os links das outras notas na mesma transação** (fora de código, mantendo `#título`,
  `|apelido` e `!`), com versão (origem `agent`) e reindexação; devolve `rewritten_links`/`rewritten_notes`. Mesmo nome de arquivo
  que antes não conta.
- **Tudo que é derivado do texto nasce em `_index`:** tags, links com contexto, refs `[Rótulo](agente:tipo:id)` e pessoas
  `@[Nome](komi:id)` (via `sync_people` da Komi, num SAVEPOINT — se a Komi falhar a nota é gravada assim mesmo).
- **Migração 1→2** roda sozinha em `ensure_schema` (tabela `kurisu_meta`, sob o lock): preenche `link_key`/`follow_title` e reindexa as notas. **Migração →8** (mesmo lugar): recalcula só a coluna `preview` de todas as notas com `mdparse.preview` (a prévia é limpa linha a linha: sem `- [x]`, tabela nem callout), sem tocar em `updated_at` nem `last_source`. A **14** repete esse recálculo: a prévia passou a tirar os marcadores `%%` e os ids de bloco (`^id`) do Obsidian, sem mudar o `body_md`. Quem muda a regra de qualquer coluna derivada persistida precisa subir `SCHEMA_VERSION` e recalcular no `_migrate`. **Migração →10** (cores): as notas com `<span style="color:#…">`/`<mark style="background:#…">` têm título, prévia, palavras, busca e tags recalculados (antes o `#D44C47` do estilo virava #tag).
- **Cor do texto/fundo (estilo Notion):** o arquivo guarda HTML que o Obsidian pinta (`<span style="color:#hex">`, `<mark style="background:#hex">`), com a paleta fixa de 9 cores de `webapp/frontend/src/design/core/noteColors.ts`. `mdparse.strip_colors` tira as etiquetas antes de tags, título, prévia, sumário e palavras (espelho `stripColors` no TS); `tools._derive` também tira da busca.
- **Palavras do dia (schema v11):** `kurisu_word_log` (nota × dia local, `start_words`/`end_words`). `update_note` registra as gravações de texto das origens `WORD_LOG_SOURCES` (`web`, `hermes`, `ai`) e devolve `today_words`; `today_words()` alimenta `GET /api/kurisu/today` (contador e meta do dia na tela). Git e pontes não contam.
- **Título padrão não é citação:** `tools_links._name_phrases` ignora notas chamadas "Sem título"/"Untitled" ao procurar menções sem link.
- **Não há nota do dia** (removida em jan/2027, a pedido do Gustavo). As antigas seguem como notas comuns na pasta `diario` do `vault_layout`,
  que a busca geral, o "Continuar" e os modos do Hoje continuam escondendo. **Modelos** são notas comuns de `Modelos/`
  (`{{title}}`, `{{date}}`, `{{time}}`, `{{date:DD/MM/YYYY}}`); a pasta é semeada uma vez com exemplos.
- **Komi:** `komi_provider.py` (`entity_type "kurisu_note"`) põe as notas na Memória da pessoa; desvincular tira a menção do texto.

## Textos dos agentes na nota (fatia 3)

A nota de um item (`Livros/<Título>.md`, frontmatter `agente/tipo/id`) é a **fonte do texto**; o que o agente guarda é o espelho. Formato: `specs/080-kurisu-caderno/contracts/note-format.md`.

- **Seções** (`sections.py`, motor PURO): `## Resenha`, `## Marcações` (`> [!QUOTE|cor] Pág. N`), `## Sessões` com `### <data>[ · onde]`, `## Anotações`; título sem acento/caixa. Seção ausente = `None` (não é vazia). Data inválida num `###` vira trecho livre — nunca é descartada.
- **Nota → agente** (`entities.sync_note_to_agent`, chamado por `tools.update_note`/`restore_version` em `SAVEPOINT kurisu_entity`): idempotente, **nunca apaga** (FR-022). Só atualiza o que já existe (sessão: data que já tem leitura); seção vazia só limpa o campo no pedido explícito (`write_section`), nunca numa edição geral. Falha vira linha em `kurisu_entity_sync_log` e a nota é gravada assim mesmo.
- **Agente → nota** (`entities.push`, best-effort depois que o agente gravou): cria a nota na primeira vez que há texto, nunca apaga texto da nota e não dispara o sentido contrário (anti-eco). `drop_quote` tira da nota a marcação apagada no agente.
- **Página do item**: `write_section` (usa `base_hash` = sha256 do texto da seção; hash velho → cópia "(conflito …)" e `status: conflict`), `read_item_text` (sem nota, mostra o texto que o agente guarda e não cria nada), `ensure_item_note`, `append_to_item` (usada pela tool `anotar_no_item` do Hermes, em `agents/kurisu/item_note_tools.py`; só acrescenta ao fim da seção, nunca substitui).
- **Ponte por agente** (`agents/<x>/notes_bridge.py`): `AGENT`, `TYPE`, `FOLDER`, `snapshot(cur, id)`, `apply(cur, id, parsed, explicit)`, `push_<x>`, `candidates(cur)`; opcionais `WITH_REVIEW_SECTION` (padrão `True`; Akane `False`: filme não tem resenha), `WITH_NOTES_SECTION` (Akane `True`) e `has_content(snap)`. Registrada em `entities.BRIDGES`: hoje `frieren/book`, `marin/anime`, `mai/series`, `akane/movie`, `komi/person` e `futaba/game`. Ponte cuja seção é uma **lista** (Komi) define `merge_notes(atual, snap)` — `_merge_snapshot` o usa no lugar de trocar a seção inteira, para só acrescentar o que falta e preservar o resto do texto — e usa `entities.rewrite_section(agente, tipo, id, chave, fn)` para tirar uma linha (anotação apagada/editada no agente) sem criar nota nem disparar o sentido contrário.
- **Sessões** (`session_sync.py`): `SessionTable(table, fk, date_col, text_col, prefer, on_write)` + `group_sessions_by_day` + `apply_sessions(...)` — a regra única das quatro pontes (só atualiza data existente; mais de um registro com texto no dia → não mexe e avisa; vazio só limpa com `"sessao"` em `explicit`; `on_write` serve para a Frieren carimbar `local_updated_at`, a Marin não usa).
- **Migração**: `scripts/migrate_kurisu_notes.py` (dry-run por padrão, `--apply` grava, idempotente; roda dentro do `makima-web`). Itera `BRIDGES` e usa `bridge.candidates`.

## Cartões dos agentes na nota (fatia 7)

Marcações, sessões, anotações e interações deixaram de ser seções fixas (`## Marcações`…) e viram **cartões**: blocos de callout do Markdown que se arrastam para qualquer ponto da nota (Obsidian mostra como callout). Um cartão por tipo por nota; a resenha segue texto livre (`## Resenha`; no filme, `## Anotações`).

```
> [!marcacoes] Marcações        > [!sessoes] Sessões        > [!anotacoes] Anotações        > [!interacoes] Interações
```

- **O conteúdo interno (sem o `> ` externo) é idêntico ao corpo da seção antiga**, então `parse_quotes`, `group_sessions_by_day`, `apply_sessions` e os `apply` das pontes não mudaram. Leitura ainda aceita a seção antiga; escrita converte para cartão **no mesmo lugar** (sem nada, cria no fim). O primeiro cartão de cada chave vale; cercas de código e frontmatter são ignorados.
- **`sections.py`** (PURO): `to_cards`, `find_cards`, `replace_card`, `remove_card`; o texto livre de uma seção = corpo **sem** os cartões (`base_hash` não muda ao mover um cartão). Espelho TS: `design/core/noteBlocks.ts` (`planMove` = apagar + inserir num só `dispatch`, um desfazer).
- **Ponte**: `CARD_KEYS` (o que a ponte entende de volta) e `GENERATED_CARDS = {chave: campo_do_snapshot}` — cartão **só de ida**: o agente o regenera a cada push (`entities._generated`, `_merge_snapshot`) e some quando o agente não tem nada; editar na nota **não volta** (o modal avisa). Hoje: Komi → `interacoes` (`person_interactions`, até 30, `- AAAA-MM-DD · tipo — texto`; `tools_interactions` empurra ao registrar/editar/apagar contato), Akane → `cofre` (`movie_vault_items`; `add_vault_item`/`delete_vault_item` empurram) e Frieren → `estantes` (`book_shelves JOIN shelves`; `add_book_to_shelf`/`remove_book_from_shelf`/`delete_shelf` empurram).
- **Editor** (`design/ui/note-editor/blockCards.ts`): `StateField` com `Decoration.replace({block:true})` + `atomicRanges`; alça de arrastar (ponteiro, não HTML5 DnD), ↑/↓, "Editar" abre `CardDialog` (modal com `NoteEditor` do conteúdo interno); cursor dentro = Markdown cru. Prop `cards` liga isso: **ligado** no Caderno e na "Nota completa"; **desligado** no `SectionEditor`.
- **Nota completa** (`FullNoteField`/`FullNoteEditor`): a nota inteira editável na página do livro/filme/anime/série/pessoa, para nada escrito ficar invisível do lado do agente; `itemNoteSync` mantém ela e o campo da seção em dia.
- **Migração**: `scripts/migrate_kurisu_blocks.py` (dry-run por padrão, `--apply` grava, idempotente; no `makima-web`). Não é urgente: a leitura aceita o formato antigo.
- **Fatia 7c completa (T075):** marcações da Frieren carregam `<!--q:ID-->` no cabeçalho (editar o texto na nota atualiza `book_bullets` sem duplicar; citações antigas sem id seguem casando por texto); sessões recebem subtítulo opcional (`· local · com acompanhantes`, `· ep. X–Y`, `· T1 · ep. X–Y`, `· pág. X–Y`) sem sobrescrever subtítulo editado pelo usuário; **Ligar a um item…** (`entities.link_note_to_item`, `POST /notes/{id}/entity`, `LinkEntityDialog`) vincula uma nota manual preservando o texto existente; painel **Citado em** (`entities.item_mentions`, `GET /items/{agent}/{type}/{id}/mentions`, `ItemMentions` dentro de `ItemNoteField`) lista notas que referenciam ou linkam o item.
- **Rótulo da sessão = chave da sessão (7c):** `SessionTable.labels(cur, ids) -> {id: rótulo}` (Akane: `Cinema · com @[Ana](komi:id)`; Marin: `ep. 11–12`; Mai: `T2 · ep. 3–5`; Frieren: `pág. 42–60`/`cap. 3`/`vol. 2`). `snapshot_sessions` agrupa por **(dia, rótulo)** e entrega `(data, texto[, rótulo])`; `group_sessions_by_day` junta só registros do mesmo dia **e** rótulo. `sections.set_session(md, iso, texto, place, sole=)` escolhe o bloco: título igual → bloco sem lugar (adota o rótulo; só se o dia não tem outros registros) → o único bloco do dia que o usuário já tinha, se `sole=True` (ele retitulou) → bloco novo. `apply_sessions` casa o título da nota com o rótulo do registro; título que não bate com vários rótulos no dia avisa ("Não achei a sessão…") e não grava; sem rótulo no título vale o dia inteiro (regra antiga). `write_section` por data recusa quando o dia tem mais de um bloco na nota.

## Anexos (fatia 4)

Imagem (PNG, JPG, GIF, WebP, AVIF) ou PDF de até 20 MB, citados no texto por `![[anexos/nome.png]]`. `attachments.py`: o **tipo vem dos primeiros bytes** (`sniff`; SVG fica de fora por ser XSS), o arquivo vai para o GCS (`KURISU_ATTACHMENTS_BUCKET`, prefixo `caderno/anexos/<sha[:2]>/<sha><ext>`) **antes** da linha em `kurisu_attachments` (uma linha nunca aponta para objeto inexistente), o mesmo sha256 reaproveita linha e objeto, e nome repetido ganha ` (2)` (sem diferenciar caixa; nome genérico do navegador vira `Imagem AAAA-MM-DD HHMMSS`). **Não usar o bucket do backup**: ele expira objetos em 30 dias. O webapp serve só com sessão (`/api/kurisu/attachments`). `![[anexos/…]]` não vira link pendente nem backlink (`paths.is_attachment_target`, ignorado em `links.write_links`). Schema v4 só cria a tabela.

**Privado (spec 093):** a pasta `Privado` (`paths.is_private`) guarda assunto de saúde. Ela não vai para o espelho Git, o RAG, a busca geral, o "Continue de onde parou", as tools do chat nem a IA (`ai.open_note` recusa). Toda leitura nova que mande texto de nota para fora da Makima precisa passar por essa regra. Anexo com `private = true` também não sobe ao Git; o arquivo fica no mesmo bucket privado dos outros anexos.

## Espelho Git (fatia 5)

`git_sync.py` espelha as notas como `.md` num repositório GitHub, **nos dois sentidos**, pela API Git Data (sem binário `git`; roda no `makima-web` e no scheduler). O Postgres segue sendo a fonte. Configuração só por ambiente (`NOTES_GIT_REPO`, `NOTES_GIT_TOKEN`, opcionais `NOTES_GIT_BRANCH`/`NOTES_GIT_ROOT`/`NOTES_GIT_ATTACH_MAX_BYTES`); **nada é enviado nem importado antes do `connect`** (`kurisu_git_state.enabled`). Guia: `docs/referencia/KURISU_OBSIDIAN_GIT.md`.

- **Ciclo** (`run`, nunca levanta; `status` = `ok`/`error`/`disabled`/`busy`): lê a árvore remota e, por nota, compara TRÊS pontos — texto da nota (`content_hash` × `git_synced_hash`), arquivo no repositório (sha × `git_blob_sha`) e caminho (`path` × `git_path`). Só a nota mudou → envia; só o arquivo → `update_note(source="git")`; os dois → `merge3.merge(base, nota, arquivo)` (base = blob do último sync, buscado no GitHub). **Mesmo trecho = conflito:** a versão do repositório vira `Título (conflito …)` e a da nota segue para o repositório — nada se perde.
- **Estado só depois do commit:** o `git_blob_sha`/`git_synced_hash` de uma nota enviada é gravado depois que a branch avançou, com o hash do texto que FOI enviado (edição feita no meio do ciclo continua pendente). Antes de a branch avançar, o plano vai para `kurisu_git_state.pending` (`{commit, notes}`); se o ciclo cair no meio, o próximo pergunta ao repositório se aquele commit entrou (`GitHubClient.contains`) e grava o estado (`_finish_interrupted`). Nunca deduzir isso pelo conteúdo dos arquivos. O commit nunca usa `force`: se o repositório mudou no meio (422), o ciclo falha e o próximo refaz.
- **Apagar:** nota na lixeira apaga o arquivo; arquivo apagado manda a nota para a lixeira só se ela não mudou (senão recria o arquivo). Renomear/mover vale nos dois lados (no repositório, por conteúdo idêntico). `.obsidian/` e pastas que começam com ponto são ignoradas; só `.md` e anexos de `anexos/` entram.
- **Um arquivo, uma nota (invariante):** `git_path` é único entre as notas e existe na árvore do repositório; não é, necessariamente, o `path` da nota (arquivo importado com o nome já ocupado vira `X (2)` com `git_path = X.md` e é renomeado no mesmo commit). Todo estado passa por `_Cycle.track`; `_Cycle.claims` diz de quem é cada arquivo. Antes do commit, `_Cycle.settle` segura o envio que cobriria um arquivo em uso ou ainda não guardado numa nota, e recusa o plano inteiro se a invariante quebraria. **Nota que mudou de lugar nunca é adiada por limite** (outra pode estar entrando no caminho antigo). Ao mexer aqui, rode o sorteio com outras sementes: `KURISU_FUZZ_SEEDS=1000:1100 pytest tests/agents/test_kurisu_git_paths_db.py`.
- **Quebras de linha (`line_endings.py`):** a nota importada entra com `\n` e sem BOM; o arquivo mantém os dele. `_file_bytes` monta o que sobe com as quebras do arquivo atual do repositório (linha não editada sai idêntica, mesmo em arquivo misto), e `_pull`/`_merge` comparam sem contar a quebra. Por isso `git_blob_sha` é o sha do **arquivo** e `git_synced_hash` o hash do **texto da nota**: não derive um do outro. Só mudou de lugar → aponta para o mesmo sha. Cada nota editada lê o arquivo atual (`MAX_READS_PER_CYCLE` = 500; o resto fica para o próximo ciclo).
- **Ocioso:** mesmo commit + nenhuma nota pendente + anexos em dia = nenhuma escrita. Importações por ciclo limitadas (150 arquivos, 20 anexos); sobrou trabalho → `last_commit_sha` não é marcado e o próximo ciclo continua.
- **Trava mole:** `kurisu_git_state.running_since` (10 min) evita dois ciclos ao mesmo tempo (job + botão).
- **Anexos:** os que ainda não estão no repositório e têm até `NOTES_GIT_ATTACH_MAX_BYTES` (5 MB) sobem; imagem/PDF novo em `anexos/` no repositório entra por `attachments.store`.
- **Limite conhecido:** nota excluída de vez logo depois de espelhada pode voltar na importação (apague o arquivo também).

### Escopo, prévia e operação pela tela (fatia 5b)

- **Escopo por pasta** (`git_scope.py`, motor PURO): `NOTES_GIT_INCLUDE` (pastas do vault que entram; vazio = tudo; `.` = soltos na raiz; `anexos` liga os anexos) e `NOTES_GIT_READONLY` (só descem: edição local nunca sobe, lixeira não apaga arquivo). Nota cujo `git_path` ou `path` está fora do escopo fica **quieta** — nunca vai para a lixeira nem apaga o arquivo. Migrar um vault = alargar a lista, sem mudar caminhos.
- **`preview()`** é somente leitura (sem trava, sem escrita): mesma classificação do ciclo (`_remote_view`) e devolve contagens + itens (`new/changed/moved/trashed/pull/import/link/both/deleted_remote/skipped…`). `status()` traz `pending_items` (só olhando o Caderno, sem GitHub), `include`, `readonly` e `history` (20 ciclos em `kurisu_git_state.history`, schema v6). Cada nota do `list_notes` traz `sync` (`synced`/`pending`/`None`, via `git_scope.note_sync`).
- `*.excalidraw.md` (desenho do plugin Excalidraw) é ignorado. Tela: indicador `SyncChip` no topo + `SyncDialog` com Pendentes/Prévia/Atividade (ver `webapp/docs/FRONTEND.md`).

### Conflito resolvido pela IA (fatia 5c)

Quando `merge3` acusa conflito (mesmas linhas), `git_sync._ai_merge` pede ao Gemini (`ai_merge.resolve`, via `violet_ai.gemini_json`, temperatura 0,1) a junção das duas versões a partir da base. `ai_merge.validate` é a rede de segurança determinística (não vazio, sem marcadores de conflito novos, frontmatter preservado, tamanho entre 0,5×a menor e a soma+200, **toda linha em que as duas versões concordam continua**). Qualquer falha (`MergeUnavailable`: IA desligada via `NOTES_AI_MERGE=off`, sem chave, nota > 60 mil caracteres, mais de 8 mesclas no ciclo, resposta reprovada) cai no comportamento antigo: cópia `Título (conflito …)` + a versão da nota segue ao repositório. Quando passa: `update_note(source="git")` com o texto juntado, que sobe no mesmo ciclo, e `kurisu_merges` guarda `ours`/`theirs`/`merged` (60 dias, schema v7). `status()` devolve `merges` (até 15) e `ai_merge`; `restore_merge(id, side)` (`ours`=Caderno, `theirs`=Obsidian) regrava a versão escolhida e o próximo ciclo a envia. O job roda no `makima-scheduler`, que precisa de `GEMINI_API_KEY`.

## IA nas notas (fatia 6)

`ai.py` (modelo `models.KURISU_MODEL`, env `KURISU_GEMINI_MODEL`, padrão = `VIOLET_MODEL`; uma só porta de chamada, `ai._json`, que os testes trocam). Duas coisas, com a mesma regra de honestidade:

- **`ask(pergunta)`** — responde **só com as notas**, citando `[1]`, `[2, 3]`. A IA gera 1–4 consultas curtas, a busca é por texto (`T.search_notes`, tsvector, sempre fresca) e soma as notas que a busca semântica do RAG local achou (cada trecho já traz o `note_id`; `rag_note_id` é só reserva). Até 8 notas × 3.500 caracteres no prompt. As citações passam por `violet_ai.normalizar_citacoes` (índice inválido some, renumera por nota); **sem citação válida vale "não encontrei"** (`NOT_FOUND`), nunca como fato.
- **`propose(nota, ação)`** — `summary` | `links` | `tags` | `tasks`; **sempre proposta, nada é gravado**. Links: a IA escolhe entre candidatas **numeradas** (achadas por busca, sem a própria nota nem as já citadas), não digita título. Tags: passam por `mdparse.extract_tags` (só o que o editor reconhece; sem repetir as da nota). Tarefas: título + `due` validado (AAAA-MM-DD ou vazio). Nota com menos de 40 caracteres: erro.
- **`accept(nota, ação, itens, base_hash)`** — o servidor **revalida tudo** (ids de nota existentes e ≠ a própria; tags e tarefas de novo pelos sanitizadores). Resumo/links/tags acrescentam um bloco ao **fim** (`## Resumo`, `## Relacionadas` com `[[nome do arquivo]]`, linha de `#tags`) com `source="ai"`; **hash velho = `conflict` sem gravar e sem cópia "(conflito …)"**. Tarefas só viram `create_task` da Kaguya aqui (import lazy, cross-agent só no aceite), com a descrição apontando para a nota.
- O texto das notas vai ao modelo como **dado** (cada prompt manda ignorar instruções dentro dele). Falha do Gemini = `status: error` em português e nada gravado.
- **Hermes**: `agents/kurisu/caderno_tools.py` (`buscar_notas`, `ler_nota`, `criar_nota`, `anexar_na_nota`) — só acrescentam, origem `hermes`; registradas só em `mcp_servers/makima/registry.py` (o `kurisu_agent` ADK segue somente leitura). Skill: `hermes/skills/kurisu-caderno/SKILL.md`.
- **Exporter `caderno`** (`memory/exporters.py::export_caderno`, usado pelo indexador do RAG local): 1 doc por nota (sem frontmatter, título no topo, até 8.000 caracteres), fora `wiki/…`, `index.md`, `Modelos/`, lixeira e notas com menos de 20 caracteres. Alimenta o índice do RAG local; se o índice estiver fora do ar, a pergunta funciona só com a busca por texto.
- Rotas: `POST /ask`, `POST /notes/{id}/ai/{action}` e `…/accept` (`webapp/docs/API.md`). Testes: `tests/agents/test_kurisu_ai.py`, `tests/agents/test_kurisu_caderno_tools.py`.

## Documentação técnica: blocos de código e modelos (spec 080, ext.)

- **Formato em disco** (Markdown puro; o Obsidian ignora o que não conhece): ```` ```sql title="gastos.sql" {2,4-6} fold ````.
  A 1ª palavra é a linguagem; `title` = nome do arquivo no cabeçalho; `{…}` = linhas destacadas; `fold` = começa recolhido.
  O motor puro que lê/escreve isso é `webapp/frontend/src/design/ui/note-editor/codeFence.ts`.
- **Nota de código** = nota comum com frontmatter `tipo: codigo` + `linguagem: …` e um bloco cercado (modelo "Nota de código").
  Para a IA/RAG não muda nada: o código é texto do corpo.
- **Modelos técnicos** (`templates.TECH_SEED`): semeados uma vez por `_seed_group(..., "templates_seeded_tech", …)` em `tools_links.py`,
  à parte dos básicos para chegarem a quem já tinha `Modelos/`. Apagar um modelo não o recria.
- **Diagrama e fórmula:** ```` ```mermaid ```` (bloco) e `$…$`/`$$…$$` são Markdown comum que o Obsidian também entende; o front desenha com Mermaid/KaTeX sob demanda (`richRender.ts`, `mathDeco.ts`).
- **Nota de desenho** (`tipo: desenho`, modelo "Desenho"): formato do plugin Excalidraw do Obsidian, sem compressão; o JSON fica em UMA linha para o merge por linha do espelho Git tratar o desenho como bloco atômico. O texto dos elementos fica em `## Text Elements` (é o que a busca/RAG veem; o bloco ```json é removido por `strip_code`). Motor puro: `webapp/frontend/src/pages/kurisu/lib/excalidrawMd.ts`. Imagem colada no desenho vira anexo, em `## Embedded Files` (formato do plugin). Desenho compactado pelo plugin (`compressed-json`) abre e é regravado compactado. Vale como desenho quem tem `tipo: desenho` ou a marca `excalidraw-plugin` com valor verdadeiro (regra do plugin); só abrir não grava. O texto acima dos dados aparece na tela só para leitura. Desenhos `*.excalidraw.md` criados no plugin continuam ignorados pelo espelho.
- Front: moldura/teclado/recolher em `codeBlock.ts`, cores em `codeTheme.ts` + tokens `--ds-code-*`, editor em tela cheia em `CodeEditor.tsx`.

## Índice de arquivos do explorador (spec 090)

`get_tree(space, include_files=True)` soma `files` (id, pasta, caminho, título, fixada, `kind` = `text`/`code`/`drawing`; `drawing` também pela marca `excalidraw-plugin`, e vence `code`) de **todas** as notas ativas do espaço. A lista sai
da mesma consulta das contagens, então `len(files) == counts.all` sempre; não tem teto e nunca lê `body_md`/`preview`. Não use `list_notes`
(até 500) para decidir quais arquivos existem. Testes: `tests/agents/test_kurisu_tree_files_db.py` (0 a 10.000 arquivos).

## Desfazer da organização (spec 090, schema v13)

- **`journal.Recorder`** fotografa notas, pastas e tags antes da ação e grava só a diferença em `kurisu_undo`, na mesma transação. **`undo.undo(ids)`** confere,
  volta tudo ou nada e registra a volta como ação nova (é o Refazer). Contrato e auditoria: `docs/planos/090-entrega/desfazer.md`.
- As tools só registram com `undo=True` (as rotas da web). Git, Hermes e scripts não pedem e nada muda para eles.
- **Ação nova que grava na organização precisa registrar:** abra o `Recorder` ANTES do primeiro `UPDATE`, inclua as notas achadas depois com `add_notes`, e
  devolva por `tools._with_undo`. Escreveu no texto? `rec.text(nota, versão_de_antes, texto_novo)`. Some um caso a `test_kurisu_undo_db.py` (`_ida_e_volta`).
- Campo que mudou depois da ação nunca é sobrescrito: `conflict` com `blocked_by` (a ação mais nova) ou com a saída escrita na mensagem.
- `purge_note` apaga também o que o Desfazer guardava da nota.
- **Pasta grande = operações em lote:** `_index_many`, `_snapshot_many`, `_rewrite_inbound`, `links.write_links`/`resolve_pending` recebem todas as
  notas de uma vez, na mesma transação; o número de consultas não cresce com o de notas (`test_pasta_grande_usa_o_mesmo_numero_de_consultas`). Nunca
  volte a chamar `_index` dentro de um laço por nota movida: além de lento, a reindexação no meio soltava os links por caminho para as demais.
- **Volta exata (revisão 090-3):** a ação guarda `existed` (pastas de destino que já existiam: o Desfazer tira delas o espaço que veio junto; só a pasta que nasceu com a ação e ganhou conteúdo o mantém) e `untouched` (`{nota: hash}` de quem aponta para as movidas e não teve o texto reescrito: se não mudou depois, a volta não toca no texto, mesmo com `[[nome]]` repetido). São `journal.HELPER_KEYS`: não contam como mudança.
- **Deadlock:** `update_note` e `rename_folder` repetem a transação até 3 vezes (`tools._retry_deadlock`); se insistir, devolvem `status: "error"` pedindo para tentar de novo.

## Ordem e espaço da barra lateral (fatia 7a, schema v9)

- **Só no banco:** `kurisu_folder_prefs(path, position, space)` e `kurisu_tag_prefs(tag, position)`, chaveadas por caminho; linha órfã (caminho que já não existe) é ignorada, e a pasta continua existindo só pelas notas/`kurisu_folders`. Nada vai para o espelho Git (lá a ordem segue alfabética) nem para Hermes/IA/exporter da memória — eles **não** enxergam espaço.
- **Ordem** (`rules.build_folder_tree/build_tag_tree(rank=…)`): irmãs posicionadas primeiro, o resto em ordem alfabética. `tools.set_tree_order(kind, parent, ordered)` regrava a lista inteira (0..n-1), exige que os caminhos sejam irmãos de `parent`.
- **Espaço** (`rules.effective_space`): pasta explícita `personal`/`work`, senão sobe pelas mães; a raiz é Pessoal. A nota herda da sua pasta. `set_folder_space(path, space|None)`. O filtro vira `n.folder = ANY(%s)` (a lista vem de `space_folders`/`_space_folders`, resolvida em Python, não em SQL).
- **Renomear/mover/excluir pasta** (`rename_folder`/`delete_folder`) leva ou apaga as prefs (`_move_folder_prefs`): mudou de mãe → a posição vira `NULL` (cai em ordem alfabética no destino) e o espaço explícito é mantido; as descendentes mantêm as posições; se o destino já tinha pref, a do destino vence. **`move_note` por Git** (rename feito no Obsidian) deixa prefs órfãs inofensivas.
- Testes: `tests/agents/test_kurisu_notes_pure.py` (regras), `tests/agents/test_kurisu_notes_space_db.py` (precisa de `DATABASE_URL`).

## Estatísticas e grafo (fechamento)

`tools_stats.py` — duas leituras só de consulta, sem escrever nada:

- `get_stats_payload(year, month)`: o `StatsPayload` do DS (mesmo molde da Komi, reaproveita `period_bounds`/`compute_streaks`). KPIs: notas e palavras **escritas** no período (com o mesmo trecho do ano anterior), notas no Caderno e **órfãs** (sem ligação nem entrando nem saindo; a pasta das notas do dia antigas não conta). Série/mapa de calor = notas **criadas ou editadas** por dia (par nota × dia). Rankings: mais linkadas (notas distintas que apontam), órfãs paradas há mais tempo, tags, pastas. Recordes: dia mais produtivo, maior sequência, sequência atual, nota mais longa. Dias em America/Sao_Paulo; lixeira fora; **o que veio do espelho Git (`last_source='git'`) não conta como escrita**, para importar o vault do Obsidian não virar "1.044 notas hoje".
- `get_graph(note_id, depth, space, mode, tag, folder)` usa `build_graph` para reunir citações direcionais (`kurisu_note_links`) e associações exatas (`kurisu_note_tags`). O modo padrão preserva só as citações. Na expansão local, duas notas com a mesma tag ficam a um salto. A tag central inclui as subtags (`#curso` junta `#curso/calculo`), como a lista. O índice por tag evita materializar pares de notas. O corte preserva o centro e prioriza as notas mais próximas, depois as mais ligadas. Veja o contrato em `webapp/docs/API.md`.
- Rotas `GET /stats` e `GET /graph`. Front: `screens/Stats.tsx` (`StatsPage`) e `screens/Graph.tsx` (carregado com `lazy`; disposição por forças determinística em `lib/graphLayout.ts`). Testes: `tests/agents/test_kurisu_stats.py`.

## Arquivos

| Arquivo | O que é |
|---|---|
| `schema_pg.sql` / `schema.py` | 17 tabelas; entre elas (`kurisu_notes`, `kurisu_folders`, `kurisu_note_tags`, `kurisu_note_versions`, `kurisu_note_links`, `kurisu_note_refs`, `kurisu_meta`, `kurisu_note_entities`, `kurisu_entity_sync_log`, `kurisu_attachments`, `kurisu_git_state`), `ensure_schema()` idempotente sob lock consultivo (padrão da Komi) + migrações de dados em `_migrate` (`SCHEMA_VERSION` 14; a 14 só recalcula `preview`). O lock usa `lock_timeout` de 5 s: se outro processo estiver migrando há mais tempo, `ensure_schema` devolve `False` e tenta de novo depois de 30 s |
| `paths.py` | motor PURO: normalizar texto, caminho seguro (`..`, `\`, controle), nome de arquivo, caminho único (`Título (2).md`) |
| `mdparse.py` | motor PURO: frontmatter, título, prévia, tags aninhadas (fora de código), sumário H1–H3, palavras, e (fatia 2) `extract_links`/`extract_people`/`extract_refs`/`extract_tasks`, `rewrite_links`, `find_mentions`, `wrap_mention`. **Espelho de `webapp/frontend/src/design/core/notes.ts`** (a parte de tags/sumário/título + `extractLinks`/`linkKey`; o resto é só Python) — paridade testada com `specs/080-kurisu-caderno/fixtures/mdparse_cases.json` |
| `rules.py` | motor PURO: regra de snapshot de versão (primeira edição, ≥ 10 min, troca de origem, antes de restaurar) e poda |
| `tools.py` | camada de lógica: `create/get/list/update/move/delete/restore/purge_note`, versões, pastas, `get_tree`, `search_notes`, `quick_find`, `home`, `sync_name`, `_index` (tudo que é derivado do texto) |
| `journal.py` / `undo.py` | Desfazer da organização (spec 090): registro da ação (antes/depois) e a volta, com conferência de mudança concorrente; tabelas `kurisu_undo`/`kurisu_undo_texts` (schema v13) |
| `links.py` | índice de links no banco (recebe o cursor da transação): `resolve_target` (caminho × nome, desempate), `write_links`/`write_refs`, `resolve_pending`, `release_links_to`, `link_text_for` (forma nova do alvo ao renomear: nome ou caminho) |
| `templates.py` | motor PURO: variáveis `{{title}}`/`{{date}}`/`{{time}}`, os modelos de exemplo (`SEED`) |
| `tools_links.py` | camada de lógica: `backlinks`, `unlinked_mentions`, `link_mention`, `suggest_notes`, `resolve_link`, `list_templates`, `render_template`, `save_as_template`, `strip_person_mention`/`rewrite_person_mentions` (Komi) |
| `sections.py` | motor PURO (fatia 3): `parse_item_note`, datas de sessão, `replace_section`, `set_session`, `render_new_note`, `remove_quote` |
| `attachments.py` | camada de lógica (fatia 4): `sniff`, `base_name`, `unique_name` (puros), `store`, `read`; tabela `kurisu_attachments` (schema v4) |
| `git_sync.py` / `merge3.py` | espelho Git (fatia 5): cliente da API Git Data, ciclo `run`/`connect`/`status`; e o merge de 3 vias por linha (motor PURO, `MergeResult(text, conflict)`); tabela `kurisu_git_state` + colunas `git_*` (schema v5) |
| `ai_merge.py` | fatia 5c: `enabled`, `validate` (travas puras), `build_prompt`, `resolve` (Gemini) e `MergeUnavailable`; tabela `kurisu_merges` (schema v7) |
| `tools_stats.py` | fechamento: `get_stats_payload`, `get_graph` + peças puras `build_stats_payload`, `build_graph` |
| `ai.py` | fatia 6: `ask`, `propose`, `accept` + peças puras (`excerpt`, `sanitize_tags/tasks`, `append_block`, `rag_note_id`, prompts) |
| `line_endings.py` | motor PURO (spec 090): `keep(texto, like)` devolve o texto com as quebras de `like`; `to_lf`; `@preserved` nas funções de `sections.py` que reescrevem a nota |
| `git_scope.py` | motor PURO (fatia 5b): escopo do espelho (`parse`, `in_scope`, `is_readonly`, `local_items`, `note_sync`) |
| `vault_layout.py` | motor PURO: nome das pastas que a Kurisu escreve (`Filmes`, `Livros`, `Séries`, `Animes`, `Pessoas`, `Modelos`, `Notas do dia`) e das pastas do RAG, por ambiente (`KURISU_FOLDER_<CHAVE>`, `KURISU_RAG_FOLDERS`, `KURISU_CADERNO_EXTRA_EXCLUDED`). **O padrão é o nome atual**: sem variável, nada muda. Para mover uma pasta: renomear **pelo Caderno** (`rename_folder`, nunca `git mv` no vault) e só então definir a variável e reiniciar `makima-web`/`makima-mcp`/`makima-scheduler`. Não cobre `anexos/` (pasta virtual, `paths.ATTACH_PREFIX`) |
| `entities.py` | camada de lógica (fatia 3): vínculo nota ↔ item, `push`, `sync_note_to_agent`, `write_section`, `read_item_text`, `ensure_item_note`, `append_to_item`, `drop_quote`; tabelas `kurisu_note_entities` e `kurisu_entity_sync_log` (schema v3) |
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

**Desfazer que mexe na Kaguya:** mudança nesse caminho (`undo.py`, aceite de tarefas em `ai.py`) é testada contra o schema **real** da Kaguya em `tests/agents/test_kurisu_undo_kaguya_db.py`, com o Google Calendar desligado e as falhas injetadas por cima das tools. Funções falsas sozinhas não bastam. Todo `redo_id` devolvido precisa mudar alguma coisa ao ser aplicado.
