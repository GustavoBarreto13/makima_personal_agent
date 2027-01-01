# AGENTS.md — agents/frieren

## O que é este agente

**Frieren** é o agente de rastreamento de leitura pessoal do sistema Makima.
Inspirada em Frieren de *Frieren: Beyond Journey's End* — elfa maga milenar, contemplativa, paciente.

Responsabilidades:
- Gerenciar um catálogo pessoal de livros com status de leitura
- Registrar progresso de leitura por sessão (posição atual e avanço, em páginas, capítulos ou volumes — mangás e audiobooks)
- Buscar e enriquecer metadados de livros via Google Books API
- Gerar estatísticas e histórico de leitura
- Exibir menu interativo com botões inline no Telegram

---

## Arquitetura

```
Telegram (usuário)
    ↓
Makima (coordinator)
    ↓
frieren_agent (Agent ADK — singleton)
    └── tools.py         → PostgreSQL (leitura/escrita via agents/db.py) + Google Books API (metadados)
```

**Frieren é singleton** — não usa `McpToolset`, então não precisa de factory function.
Instância global `frieren_agent` em `agent.py`, importada diretamente em `coordinator/agent.py`.

---

## Banco de dados PostgreSQL

Banco compartilhado do projeto — schema em `agents/frieren/schema_pg.sql` (o `schema.sql` do BigQuery é legado da migração de jun/2026). Tabelas: `books`, `reading_logs`, `shelves`, `book_shelves`, `book_bullets`, `book_favorites` (vitrine de até 4 livros, spec 073).

### Tabela `books`

Catálogo de livros e estado de leitura.

| Campo | Tipo | Descrição |
|---|---|---|
| `id` | TEXT | UUID único da entrada (gerado internamente) |
| `google_books_id` | TEXT | ID da Google Books API — para buscar capa e detalhes |
| `title` | TEXT | Título do livro |
| `author` | TEXT | Autor(es) separados por vírgula |
| `total_pages` | INTEGER | **Total na unidade do livro** (`progress_unit`): páginas, capítulos ou volumes. Nome histórico, não renomeado |
| `format` | TEXT | `fisico` (padrão) \| `ebook` \| `audiobook` \| `quadrinho` (mangá/HQ) — ver "Formatos e unidades" |
| `progress_unit` | TEXT | `pages` (padrão) \| `chapters` \| `volumes` — unidade dos números das sessões |
| `mal_manga_id` | INTEGER | Id da série no MyAnimeList (livro sincronizado) — ver "Sincronização com o MyAnimeList" |
| `first_unit` | INTEGER | Capítulo/volume inicial (padrão 1) — mangá de numeração contínua: Vol. 2 do cap. 24 ao 36 = `first_unit` 24 + `total_pages` 36 |
| `isbn` | TEXT | ISBN-13 (preferido) ou ISBN-10 como fallback |
| `cover_url` | TEXT | URL da capa (Google Books API) |
| `description` | TEXT | Sinopse (truncada em 500 caracteres) |
| `genre` | TEXT | Gênero/categorias separados por vírgula |
| `language` | TEXT | Código do idioma (ex.: "pt", "en") |
| `published_year` | INTEGER | Ano de publicação |
| `status` | TEXT | Estado da leitura (ver abaixo) |
| `date_started` | DATE | Data de início da leitura |
| `date_finished` | DATE | Data de conclusão |
| `rating` | NUMERIC | Avaliação pessoal de 0.5 a 5.0, em passos de 0.5 (spec 073; antes 1.0–5.0) |
| `notes` | TEXT | Anotações pessoais / resenha |
| `store_url` / `price` | TEXT / NUMERIC | Link e preço na loja (wishlist) |
| `liked` | BOOLEAN | Coração "Curti" (spec 073) |
| `date_abandoned` | DATE | Dia em que foi para `abandonado` (spec 073); apagada ao sair desse status |
| `source` | TEXT | Origem da entrada (sempre "telegram") |
| `created_at` | TIMESTAMPTZ | Criação do registro |
| `updated_at` | TIMESTAMPTZ | Última atualização |
| `deleted` | BOOLEAN | Soft delete — nunca deletamos fisicamente |

> Sem particionamento nem clustering: eram recursos do BigQuery e não existem no PostgreSQL (os tipos abaixo já são os do Postgres).

#### Status válidos

```
lendo       — livro em leitura no momento
lido        — leitura concluída
quero_ler   — quer ler (ainda não tem)
estante     — tem o livro, ainda não começou
wishlist    — quer comprar
pausado     — leitura pausada temporariamente
abandonado  — desistiu do livro
```

Qualquer outro valor é rejeitado pelas tools. As datas acompanham o status (`_status_set_sql`):
ir para `lendo` sem data de início grava hoje; ir para `abandonado` grava `date_abandoned`; sair de
`abandonado` (ou terminar o livro) apaga essa data. Vir de outro status para `lido` sem data de término grava hoje;
livro **cadastrado** já como `lido` fica sem data (pode ter sido lido há anos). Sair de `lido` guarda a data de término,
mas as estatísticas e a meta só contam quem está `lido` (`_FINISHED`), o que inclui quem está relendo.

#### Desfazer (`undo.py`)

Nas rotas do webapp, registrar leitura, terminar, trocar a situação, abrir/cancelar releitura, editar o livro e corrigir uma
sessão passam por `with_undo`, que fotografa o livro e as sessões antes e depois, e devolve as fotos em `undo`. O estado da
leitura (`_FIELDS`) vai sempre; os dados do livro (`_DATA_FIELDS`: título, capa, total, unidade, resenha, link…) só se mudaram. `POST /api/books/{id}/undo`
com `{"steps": [undo, …]}` (na ordem em que as gravações aconteceram) devolve o livro **exatamente** ao que era, tudo ou nada.
Se o livro mudou depois, responde 409 e não desfaz. Nada fica guardado no servidor. Apagar a sessão
(`delete_reading_log`) **não** é desfazer: serve ao Diário e não devolve situação, datas nem releitura.
Sem internet, o pedido pode chegar dias depois: um `undo` só com `_FIELDS` e sem `edited` (formato antigo) continua aceito.
Texto que volta a ficar vazio sai também da nota do Caderno (`forget_review`, `forget_session`): o push nunca apaga sozinho.
O resto desfaz pela rota contrária: adicionar livro (a resposta traz o `id`), curtir, vitrine, estantes e marcações.
Com mangá vinculado, o Desfazer manda ao MAL também a releitura e a nota zeradas; sem isso o próximo pull as traria de volta.

---

### Tabela `reading_logs`

Registro imutável de sessões de leitura. Cada linha é uma sessão: quanto foi lido naquele dia.

| Campo | Tipo | Descrição |
|---|---|---|
| `id` | TEXT | UUID único do log |
| `book_id` | TEXT | FK para `books.id` |
| `book_title` | TEXT | Desnormalizado — facilita consultas sem JOIN |
| `date` | DATE | Data da sessão de leitura |
| `page_start` | INTEGER | Posição ANTES da sessão (na unidade do livro) |
| `page_end` | INTEGER | Posição APÓS a sessão (na unidade do livro) |
| `pages_read` | INTEGER | Avanço: `page_end - page_start` (na unidade do livro) |
| `session_notes` | TEXT | Anotações opcionais da sessão |
| `created_at` | TIMESTAMPTZ | Quando o log foi inserido |

**Por que desnormalizar `book_title`?**
Herança do design original em BigQuery. Duplicar o título nos logs permite consultas históricas sem JOIN — mantido após a migração para PostgreSQL.

### Formatos e unidades (mangá, audiobook)

Cada livro escolhe **uma** unidade para o progresso — `pages`, `chapters` ou `volumes` — e um **formato**
(`fisico`, `ebook`, `audiobook`, `quadrinho`). O vocabulário vive em `agents/frieren/units.py` (módulo puro; o
frontend espelha em `webapp/frontend/src/pages/frieren/lib/units.ts` — mudou um, mude o outro).

- **Sem renomear colunas:** `books.total_pages`, `reading_logs.page_end` e `pages_read` passam a significar
  total/posição/avanço **na unidade do livro**. Renomear quebraria hub, calendário, estatísticas e testes.
- **O formato só sugere a unidade** (audiobook e mangá → capítulos; físico e e-book → páginas); dá para trocar.
- **Trava com saída:** com sessões, a unidade só muda se quem chama passar `allow_unit_change=True` (`_book_has_logs`;
  sem isso, `_UNIT_LOCKED_ERROR` → HTTP 400). O modal "Editar livro" confirma sozinho e avisa no campo: as sessões
  mantêm os números, agora lidos na unidade nova (revise-as). O agente/Hermes não passa a flag. O **formato** muda sempre.
- **Capítulo inicial (`first_unit`):** mangás numeram os capítulos de forma contínua entre volumes. O livro guarda o
  inicial (24) e o ÚLTIMO número em `total_pages` (36); a posição base é `first_unit - 1` (23), a quantidade é
  `total_pages - first_unit + 1` (13) e o percentual conta só o volume. A posição registrada é sempre o número real do
  capítulo ("até o cap 30" ⇒ avanço de 7). `log_reading` recusa posição antes do início. Ignorado (volta a 1) em páginas.
  Helpers puros em `units.py` (`base_position`, `unit_count_total`, `progress_fraction`) e espelho em `lib/units.ts`.
- **Google Books:** com unidade ≠ páginas, `add_book` descarta o `pageCount` (são páginas impressas) — o total
  vem do usuário ou fica vazio.
- **Somas nunca misturam unidades:** estatísticas, heatmap e o hábito `frieren_reading` somam **só** livros em
  `pages`; capítulos e volumes têm KPIs próprios (aparecem só com leitura) e dias de leitura/sequência contam qualquer
  unidade. Substituiu a regra antiga que adivinhava quadrinho pelo gênero (`_COMIC`).
- **Migração:** `scripts/migrate_frieren_units.py` (dry-run por padrão, `--apply` grava) cria as colunas, marca como
  `quadrinho` os livros do gênero "Comics & Graphic Novels" e passa para capítulos só os que **não têm sessões**
  (os com sessões ficam em páginas e voltam a somar páginas nas estatísticas — o relatório lista quais). **Aplicada
  no VPS em 29/out/2026** (Punpun vol. 2 e Solanin ficaram em páginas por terem sessões).

### Sincronização de mangás com o MyAnimeList (`mal_sync.py`)

Espelho da lista de **mangás** do MyAnimeList (a Marin faz o mesmo com a de animes — spec 053). Reaproveita o OAuth da Marin
(`MALAuth`, tabela `mal_sync_state`): um token cobre anime e mangá, sem reautorizar.

| MAL | Frieren |
|---|---|
| `reading` / `completed` / `on_hold` / `dropped` / `plan_to_read` | `lendo` / `lido` / `pausado` / `abandonado` / `quero_ler` (`estante` e `wishlist` não existem no MAL: não vão no push) |
| `num_chapters_read` (ou `num_volumes_read`) | posição (`page_end`) na unidade do livro |
| `num_chapters` / `num_volumes` | `total_pages` (0 no MAL = ainda em publicação ⇒ total vazio) |
| `score` 0–10 inteiro | `rating` = score ÷ 2 (meia estrela = 1 ponto, igual à Marin); o push envia `round(rating × 2)` |
| `start_date` / `finish_date` | `date_started` / `date_finished` (só onde ainda não há data). Sem `finish_date`, o dia da mudança no MAL só vale para quem passou de outro status para `lido`; mangá novo ou já lido fica sem data |

- **Pull** (`sync_manga_mal(full=False, dry_run=False)`; job `frieren_mal_sync` a cada 6h, às xx:30): lê `GET /v2/users/@me/mangalist`
  (já com capa, autores, gêneros, sinopse e totais — não usa o Jikan) e para no delta quando `updated_at <= frieren_mal_state.last_sync_at`.
  Mangá **novo** vira livro novo (`format='quadrinho'`, `progress_unit='chapters'`, ou `volumes` se só há volumes lidos, `first_unit=1`,
  `source='mal_sync'`; novel/light novel entram como `fisico`). Livro **existente** converge: o progresso só **avança** por uma *sessão de
  ajuste* (`reading_logs.source='mal_sync'`; "maior progresso vence"), e status/nota seguem o carimbo mais recente
  (`books.local_updated_at` vs `books.mal_updated_at`). Excluído localmente **não ressuscita**. `dry_run` só relata e não avança o delta.
- **Push** (`push_manga_status` / `push_manga_delete`): as tools de mutação local (`log_reading`, `update_book_status(_by_id)`,
  `finish_book_by_id`, `update_book_by_id`, nota em `update_book_metadata_by_id`, `delete_reading_log`, `delete_book`) chamam
  `_after_local_change(book_id)` DEPOIS de gravar: carimba `local_updated_at` e, se há `mal_manga_id`, envia status, nota e a posição
  (**capítulos OU volumes** conforme a unidade; livros em páginas nunca mandam posição). Best-effort: falha do MAL nunca desfaz o local.
- **Anti-eco:** o pull grava direto no banco e nunca chama as tools públicas; só escreve o que difere do local ⇒ ciclo sem mudança não grava nada.
- **Série inteira, não volume:** livros importados têm `first_unit = 1`. Um volume avulso (capítulo inicial > 1) **não** deve ser vinculado.
- **Tools do agente:** `sync_mal_manga(full=False)` e `link_book_to_mal(book_query, mal_manga_id)` (vincula um livro que já existe; o sync
  nunca casa por título — cada mangá do MAL sem vínculo vira livro novo).
- **1ª importação:** `python -m scripts.sync_frieren_mal --full` (dry-run) → conferir contagens e títulos → `--full --apply`.
  Migração do schema: `scripts/migrate_frieren_mal.py` (**rodar antes do deploy**: o código lê as colunas novas).
- Webapp: `POST /api/books/sync-mal` + botões na engrenagem da Frieren; `GET /api/books` traz `mal_manga_id`.

### Texto do livro na nota do Caderno (`notes_bridge.py`, spec 080 fatia 3)

A resenha, o texto das sessões e as marcações vivem numa nota da Kurisu (`Livros/<Título>.md`); `books.notes`, `reading_logs.session_notes` e `book_bullets` são o **espelho** que a Frieren, o Hermes e o webapp continuam lendo. Quem sincroniza é `agents/kurisu/notes/entities.py`; este módulo só lê/grava o lado da Frieren.

| Na nota | Na Frieren |
|---|---|
| `## Resenha` | `books.notes` |
| `### <data>` em `## Sessões` | `reading_logs.session_notes` (pela `date`) |
| `## Marcações` (`> [!QUOTE\|cor] Pág. N`) | `book_bullets` (cor, página, texto) |

- **Agente → nota:** `_after_local_change`, `restore_reading_log`, `create_book_bullet` e `update_book_bullet` chamam `notes_bridge.push_book`; `delete_book_bullet` chama `forget_quote` (tira a citação da nota para a próxima gravação não recriá-la). Todas as tools do agente/Hermes passam por aí — nenhuma mudança no `toolset.py`. Best-effort: falha da nota nunca desfaz o livro.
- **Nota → agente:** só atualiza o que existe e **nunca apaga**. Sessão: só em data que já tem leitura registrada; com duas leituras com texto no mesmo dia a nota não mexe (edite pela página do livro). Marcação: cada linha leva o id da marcação no cabeçalho (`> [!QUOTE|rosa] Pág. 27 <!--q:ID-->`, invisível no editor e no Obsidian); com o id, **editar o texto na nota atualiza a mesma marcação** (também cor e página). Sem id (nota antiga, linha escrita à mão), id desconhecido ou repetido (cartão copiado), casa pelo texto normalizado e, não achando, cria uma marcação nova. Nunca remove; o id entra na nota no próximo push. Apagar a marcação na Frieren tira a linha pelo id, mesmo que o texto tenha sido editado.
- A regra de sessões é o helper compartilhado `agents/kurisu/notes/session_sync.py` (também usado por Akane, Marin e Mai); a Frieren carimba `books.local_updated_at` ao gravar texto.
- Página do livro: a Resenha usa o `ItemNoteField` (editor `SectionEditor` em bloco `lazy`) (grava na nota). Os formulários de sessão (`LogForm`, `SessionEditor`) usam o `SessionTextField` (mesmo editor, em bloco `lazy`); o texto sai com o registro e chega à nota pelo espelho. O Hermes anota com `anotar_no_item` (domínio `kurisu`, `resenha`/`sessao`).
- Levar os textos que já existem: `scripts/migrate_kurisu_notes.py` (simula por padrão; `--apply` grava; dentro do `makima-web`).

### Tabelas `shelves` e `book_shelves` — estantes (coleções)

Agrupam livros em coleções temáticas (feature usada pela tela "Estantes" do webapp; migração one-time em `scripts/migrate_frieren_shelves.py`).

| Tabela | Propósito |
|---|---|
| `shelves` | Estante: `id`, `name`, `description`, `accent` (cor OKLCH), timestamps |
| `book_shelves` | Vínculo N:N livro ↔ estante (`book_id`, `shelf_id`) |

---

## Como criar as tabelas

```bash
# roda o setup de schemas do projeto (idempotente — CREATE TABLE IF NOT EXISTS)
DATABASE_URL=... python scripts/setup_schemas.py
```

---

## Tools públicas (chamadas pelo agente)

### `search_book(query, publisher=None)`
Busca livros na Google Books API. Use **antes de `add_book`** para confirmar o `google_books_id` correto.

- `query`: título, autor, ISBN ou qualquer termo
- `publisher`: filtra com `inpublisher:` da API — útil quando há várias edições

Retorna lista HTML numerada com até 5 resultados (título, autor, páginas, ID Google Books).

---

### `add_book(title, status, google_books_id, author, total_pages, isbn, cover_url, description, genre, language, published_year, format, progress_unit)`
Adiciona um livro ao catálogo. `format`/`progress_unit` (opcionais) definem como ele é contado — sem unidade, vale a
sugerida pelo formato; fora de páginas, `total_pages` é o total em capítulos/volumes.

Os 6 parâmetros de metadados (`isbn`, `cover_url`, `description`, `genre`, `language`,
`published_year`) existem para o **webapp**: o modal "Adicionar livro" já tem esses campos
do resultado que o usuário selecionou na busca (`GoogleBookResult`) e os reenvia junto com
`google_books_id`, evitando que `add_book` precise rebuscar aquele volume na API — uma falha
nesse round-trip (ex.: 403 sem API key) não pode fazer o livro cair silenciosamente para outra
edição. O agente do Telegram, que só conhece o `google_books_id` (via `search_book`), continua
sem passar esses campos — nesse caso o volume é buscado na API por ID.

**Fluxo interno:**
1. Valida o `status`
2. Verifica duplicatas: com `google_books_id`, bloqueia só se a **mesma edição exata** já
   estiver cadastrada (permite coexistir edições diferentes do mesmo título); sem
   `google_books_id` (adição manual pelo título), mantém o fuzzy match por título
3. Obtém metadados, na ordem: (a) parâmetros de metadados junto com `google_books_id` → usa
   direto, sem chamar a API; (b) só `google_books_id` → busca aquele volume específico na
   API (`_fetch_google_book_by_id`) — se falhar, **não** cai para busca textual (evitaria
   trocar de edição); (c) sem `google_books_id` → busca textual pelo título, 1º resultado;
   (d) nada retornou → dict manual só com o que foi informado
4. Sobrescreve `total_pages` e `author` se fornecidos manualmente (edição física pode diferir)
5. Gera UUID para o livro
6. Define `date_started = hoje` se `status == "lendo"`
7. Insere na tabela `books`

---

### `log_reading(book_query, current_page, session_notes, log_date)`
Registra progresso de leitura de uma sessão. `current_page` é a **posição na unidade do livro** (página, capítulo ou
volume — o nome do parâmetro é histórico); as mensagens falam a unidade ("cap. 45/120 · 5 capítulos nesta sessão").

- `book_query`: título parcial. **Se vazio**, usa automaticamente o livro com o log mais recente
- `current_page`: página atual do leitor ao fim da sessão
- `session_notes`: anotações opcionais
- `log_date`: data da sessão em YYYY-MM-DD (padrão: hoje) — permite registrar retroativamente

**Fluxo interno:**
1. Localiza o livro (fuzzy por título ou último logado)
2. Valida que `current_page >= 0` e `<= total_pages`
3. Busca o último `page_end` nos logs para calcular `pages_read = current_page - page_start`
4. Rejeita se `pages_read < 0` (página informada é menor que a última registrada)
5. Rejeita se `pages_read == 0` (nenhum progresso novo)
6. Insere em `reading_logs`
7. Atualiza `status → "lendo"` se o livro estava em outro status — preserva `date_started` original via `COALESCE`

> Em livro já `lido` (ou com posição menor que a última), a sessão pode abrir uma **releitura** (nova rodada, `cycle`): os passos 3–5 passam a olhar só os logs da rodada ativa. Ver "Releitura" abaixo.

---

### `get_current_reading()`
Lista todos os livros com `status = "lendo"`, com progresso atual via `MAX(page_end)` dos logs.
Usa `LEFT JOIN` — exibe livros mesmo sem nenhum log registrado ainda.

---

### `get_reading_list(status=None)`
Lista todos os livros do catálogo, agrupados por status com cabeçalhos visuais.
Se `status` for informado, filtra somente aquele grupo.

---

### `finish_book(book_query, rating, notes, date_finished, date_started)`
Marca um livro como lido.

- Aceita datas retroativas: `date_finished` e `date_started` em YYYY-MM-DD
- `rating`: nota de 0.5 a 5.0 em passos de 0.5 (opcional); sem nota, mantém a que já existia
- `COALESCE(@notes, notes)`: preserva anotações anteriores se `notes=None`
- Usa SET condicional para `date_started`: se o usuário informar, sobrescreve; caso contrário, preserva com `COALESCE`

---

### `update_book_status(book_query, status)`
Atualiza o status de um livro.
Se o novo status for `"lendo"` e `date_started` for NULL, registra hoje como data de início.
Usa `CASE WHEN` no SQL para não sobrescrever uma data de início existente.

---

### `update_book_pages(book_query, total_pages)`
Corrige o total do livro **na unidade dele** (quando a API retornou errado, a edição difere ou o mangá ganhou volumes).
Recalcula e exibe o percentual de progresso atualizado se houver logs.

---

### `get_reading_stats(year=None)`
Estatísticas anuais de leitura. Ano padrão: ano corrente.

Métricas calculadas com **3 queries independentes**:
1. Livros concluídos no ano + avaliação média
2. Total de páginas e sessões de leitura no ano
3. Ritmo médio: média de páginas/dia nos últimos 30 dias **com leitura** (não dias corridos)

---

### `get_book_history(book_query)`
Histórico cronológico de todas as sessões de leitura de um livro.
Formato por sessão: `data: p.X → p.Y (Z páginas) — notas`

---

### `get_book_menu_data(book_query)`
Retorna JSON estruturado para o coordinator montar o menu interativo com botões inline.

Retorna **apenas** o JSON — sem texto adicional. O coordinator detecta o campo `"type": "book_menu"` e constrói os botões automaticamente.

```json
{
  "type":          "book_menu",
  "book_id":       "<uuid>",
  "title":         "Título do Livro",
  "author":        "Autor",
  "status":        "lendo",
  "rating":        null,
  "current_page":  80,
  "total_pages":   412,
  "date_started":  "2026-05-01",
  "date_finished": null,
  "cover_url":     "https://books.google.com/..."
}
```

---

### `restore_deleted_book(book_query)`
Traz de volta um livro apagado com `delete_book` (reaproveita `restore_book`). Aceita o título ou o ID; o título exato ganha do
parecido. Com mais de um livro possível, não restaura nada: lista as opções com o ID para o agente perguntar.

### `delete_reading_log(log_id)`
Apaga um log de leitura registrado errado (também exposta ao agente).

---

## Funções auxiliares (não expostas ao agente)

### `get_book_by_id(book_id)` e `update_book_by_id(...)`
Usadas diretamente pelo coordinator (`main.py`) para processar callbacks dos botões inline.
**Não são tools do agente** — só importadas em `coordinator/main.py`.

`update_book_by_id` usa SET dinâmico: só inclui no SQL os campos que não forem `None`.
Para `notes`, usa `CONCAT` para appendar ao invés de sobrescrever.

### Provedores cross-agent para a Kaguya (spec 036)

Dois módulos consumidos **de fora**, via `importlib`, pelos registries da Kaguya
(`agents/kaguya/goal_link_providers.py` e `habit_source_providers.py`) — nunca importados dentro
de `agents/frieren`. Ver `agents/kaguya/AGENTS.md` para o contrato completo.

| Módulo | Registrado como | Função |
|---|---|---|
| `goal_provider.py` | `frieren_books` | `search_items(query)`/`resolve_items(ids)` — livros vinculáveis a uma Meta; `done` = `status == "lido"` |
| `habit_provider.py` | `frieren_reading` | `get_activity(start, end)` — soma de `reading_logs.pages_read` por dia, **só de livros contados em páginas**, para hábitos mensuráveis (ex.: "20 páginas por dia"); capítulos/volumes ficam de fora para não distorcer a meta |

### Funções consumidas só pelo webapp (`/api/books/*`)
Não são tools do agente Telegram — o router `webapp/backend/routers/books.py` as chama direto:

| Função | O que faz |
|---|---|
| `get_shelves()` / `create_shelf(...)` / `delete_shelf(shelf_id)` | CRUD de estantes (coleções) |
| `add_book_to_shelf(book_id, shelf_id)` / `remove_book_from_shelf(...)` | Vínculo N:N livro ↔ estante |
| `update_book_metadata_by_id(...)` | Edição de metadados do livro pela UI. Além dos campos bibliográficos + `notes`, aceita `store_url`, `price`, `rating` (valida 0.5–5.0, passos de 0.5), `date_started` e `date_finished` — usado pelo modal "Editar livro" do webapp |
| `list_book_bullets(book_id)` / `create_book_bullet(...)` / `update_book_bullet(...)` / `delete_book_bullet(bullet_id)` | Marcações coloridas por livro (tabela `book_bullets`). Cor ∈ rosa/amarelo/verde/azul/laranja; `page_number` opcional (`clear_page=True` tira a página); `position` só no Desfazer da exclusão |
| `add_book_entry(...)` | O mesmo que `add_book`, mas devolve `{status, id, message}` (o `id` serve para desfazer) |
| `get_activity_feed(limit)` | Feed de atividade agrupado por data (tela Atividade) |
| `get_heatmap_data(year)` | Dados do heatmap anual de páginas lidas |
| `log_reading_by_id(...)` / `finish_book_by_id(...)` / `update_book_status_by_id(id, status)` / `update_book_pages_by_id(id, total)` | Registrar / concluir / trocar status / corrigir o total **pelo ID** (spec 073). `log_reading_by_id` devolve `{status, message, log_id}`. As versões por título (`log_reading`, `finish_book`, `update_book_status`, `update_book_pages`, usadas pelo agente) fazem a busca e usam a mesma gravação. Pelo título, edições diferentes do mesmo livro se confundiriam |
| `update_book_metadata_by_id(..., clear=[...])` | `clear` grava NULL nos campos listados (ex.: tirar a nota ou o link da loja); só aceita `_CLEARABLE_FIELDS` |
| `set_book_like(id, liked)` | Coração "Curti" (spec 073) |
| `get_book_favorites()` / `set_book_favorites(ids)` | Vitrine da Início: até 4 livros na ordem dada; troca atômica (apaga tudo + reinsere numa transação) |
| `restore_book(id)` / `restore_reading_log(...)` | "Desfazer" do webapp: tira o livro do soft delete (e o devolve ao MyAnimeList) / regrava a sessão apagada com o mesmo ID |

### `tools_stats.py` — Início e Estatísticas no padrão do Design System (spec 073, só webapp)

- `get_stats_payload(year=0, month=None)` → contrato **`StatsPayload`** (`GET /api/books/stats`, que substituiu o
  formato antigo na spec 073). KPIs com `prev` do **mesmo trecho** do ano anterior
  (`period_bounds`): livros lidos, começados e abandonados, páginas, páginas por dia (sobre **dias de
  calendário**), dias lendo, dias por livro, livro mais longo, nota média. Páginas por dia/mês, distribuição
  de notas 0.5–5 (os 10 degraus), rankings (gêneros, autores, idiomas — livros com sessão **ou** terminados
  no período), recordes (dia recorde, maior sequência e sequência atual de **dias seguidos**, livro mais
  longo, leitura mais rápida com 2+ livros, gêneros diferentes) e momentos (terminados no período, curtidos primeiro). Extensão: `first_year`.
  A meta anual (`yearly_goal`) vive nas preferências do webapp, não no banco.
- `get_books_home()` → todos os blocos da Início (`GET /api/books/home`): vitrine, lendo agora, últimos 4
  terminados, histograma do ano, páginas em 7 dias (e os 7 anteriores) e em 30 dias, sparkline de 21 dias, sequência,
  livros terminados no ano, última sessão e contagem por status.
- Regras: soft delete fora de toda conta (inclusive páginas dos logs); `build_stats_payload` e
  `build_home_rhythm` são puras (testes em `tests/agents/test_frieren_stats.py`).
- `get_reading_stats` (formato antigo) segue como tool do agente do Telegram (a rota HTTP antiga foi removida).

O front que consome tudo isso é `webapp/frontend/src/pages/frieren/` (Design System, arte "Biblioteca élfica") —
ver `webapp/docs/FRONTEND.md` § FrierenShell.

**Migração (spec 073):** `scripts/migrate_frieren_ds.py` (dry-run por padrão, `--apply` grava) cria
`books.liked`, `books.date_abandoned` e a tabela `book_favorites`, e data os livros já abandonados pelo
`updated_at` convertido para America/Sao_Paulo. No VPS, rodar de dentro do `makima-web`.

---

## Menu interativo Telegram

Acionado quando o usuário quer gerenciar/ver detalhes de um livro.

**Fluxo completo:**

```
1. Usuário pede menu → Makima roteia para Frieren
2. Frieren chama get_book_menu_data → retorna JSON com type="book_menu"
3. coordinator/main.py detecta o JSON (busca o primeiro '{' na resposta)
4. Se cover_url presente: envia send_photo com a capa + menu na legenda
5. Se sem capa: envia reply_text com o menu em HTML
6. Botões inline renderizados com InlineKeyboardMarkup
```

**Botões disponíveis:**

| Botão | callback_data | Ação |
|---|---|---|
| ⭐ Avaliar | `fm_rate:<id>` | Exibe teclado de estrelas (1–5) |
| ⭐⭐...⭐⭐⭐⭐⭐ | `fm_r:<id>:<nota>` | Salva avaliação e reconstrói menu |
| 🔄 Status | `fm_status:<id>` | Exibe seletor de status |
| Status escolhido | `fm_s:<id>:<status>` | Salva status e reconstrói menu |
| 📝 Nota | `fm_note:<id>` | Remove teclado, pede input de texto livre |
| ✅ Marcar como lido | `fm_finish:<id>` | Marca como lido com data de hoje |
| ⬅️ Voltar | `fm_back:<id>` | Recarrega e exibe menu principal |
| 🗑️ Apagar livro | `fm_delete:<id>` | Pede confirmação (botões Confirmar/Cancelar) antes de apagar |
| ✅ Confirmar | `fm_delete_confirm:<id>` | Soft delete do livro (`delete_book`) e remove o teclado |
| ❌ Fechar | `fm_cancel` | Remove teclado inline |

**Estado pendente (nota):** quando o usuário clica em "📝 Nota", o coordinator armazena
`_pending_action[chat_id] = {"action": "note", "book_id": ...}`.
A próxima mensagem de texto do usuário é interceptada **antes de passar para o agente**
e salva diretamente via `update_book_by_id`.

**Edição de mensagens:** `_edit_menu_message` distingue entre mensagens com foto
(`edit_message_caption`) e texto puro (`edit_message_text`). O Telegram não permite
converter entre os dois tipos na edição.

---

## Infraestrutura e dependências

### Conexão PostgreSQL
Segue o padrão da Nami: `agents/db.py` (`run_select` / `run_dml` / `get_conn`), conexão via variável de ambiente `DATABASE_URL`. Não há mais cliente BigQuery — a migração foi concluída em jun/2026 (ver `docs/arquivo/MIGRACAO_POSTGRES.md`).

### Google Books API
- Endpoint: `https://www.googleapis.com/books/v1/volumes`
- Sem `langRestrict` — para não perder livros japoneses, ingleses ou de qualquer idioma
- `GOOGLE_BOOKS_API_KEY` (opcional): aumenta cota de ~1.000 para 10.000 req/dia
- Timeout: 10 segundos por requisição
- Em caso de erro de rede, retorna lista vazia sem quebrar o agente

### Fuso horário
Todos os timestamps e datas usam `America/Sao_Paulo` (UTC-3).
`date.today()` retornaria a data do servidor em UTC, que pode diferir do Brasil perto da meia-noite.
Por isso, `_today()` extrai a data de `datetime.now(_TZ)`.

### Busca fuzzy (normalização de strings)
`_norm()` usa decomposição NFD para remover acentos antes de comparar:
- `"Duna"` == `"duna"` == `"DUNA"` na busca
- NFD separa "ã" em "a" + til combinante; filtramos `unicodedata.category(c) != "Mn"`

---

## Variáveis de ambiente necessárias

```env
DATABASE_URL=              # PostgreSQL compartilhado (obrigatória; agents/db.py)
GOOGLE_BOOKS_API_KEY=      # (opcional) aumenta cota da Google Books API
# O token do MyAnimeList (sync de mangás) é o mesmo da Marin — ver agents/marin/AGENTS.md.
# GCP_* não são mais usadas aqui: eram do BigQuery, aposentado em jun/2026.
```

---

## Personalidade e formatação

A Frieren sempre começa com `Frieren:`. Tom contemplativo, calmo, levemente distante.

Frases características:
- "O tempo passa, mas os livros ficam."
- "Cada página é uma magia diferente."
- "A leitura é a viagem que não exige movimento."
- "Que jornada interessante."

Nunca usa markdown. Apenas HTML (`<b>`, `<i>`, `<code>`) e emojis.
O Telegram renderiza HTML mas não markdown — formatar com `*` quebraria a exibição.

**Nota sobre `parse_mode`:** O coordinator envia respostas **sem** `parse_mode` por padrão
(exceto nos menus inline, onde `parse_mode="HTML"` é explícito). Os agentes geram HTML
que o Telegram exibe corretamente sem `parse_mode` quando o HTML é simples (sem entidades
mal formadas).

---

## Integração com o coordinator

```python
# coordinator/agent.py
from agents.frieren.agent import frieren_agent

# frieren_agent entra na lista de sub_agents da Makima, ao lado dos outros 10
# domínios (a lista completa está em coordinator/agent.py::create_makima)
```

```python
# coordinator/main.py
from agents.frieren.tools import get_book_by_id, update_book_by_id, delete_book
```

`get_book_by_id`, `update_book_by_id` e `delete_book` são importados diretamente no main.py
para processar callbacks de botões inline sem passar pelo agente.

---

## Cenários comuns de roteamento

| Mensagem do usuário | Tool acionada |
|---|---|
| "li o Duna até a página 80" | `log_reading` |
| "ouvi até o capítulo 12" / "li até o volume 5" | `log_reading` (na unidade do livro) |
| "li 30 páginas" (sem título) | `log_reading(book_query="")` → usa último logado |
| "adiciona Duna à minha lista" | `search_book` → `add_book` |
| "terminei o Duna, nota 4.5" | `finish_book` |
| "me mostra o menu do Duna" | `get_book_menu_data` → menu interativo |
| "quantos livros li esse ano" | `get_reading_stats` |
| "histórico de leitura do Duna" | `get_book_history` |


### Releitura (rodadas de releitura)

- **Banco:** `books` ganha `is_rereading`, `reread_count`, `current_cycle` e `reread_dates DATE[]`; `reading_logs` ganha `cycle` e `is_reread` (`idx_reading_logs_book_cycle`).
- **Modelo de estado:** o livro permanece com `status = 'lido'` enquanto `is_rereading = TRUE`, preservando `date_finished` original, metas da Kaguya (`goal_provider.py`) e paridade 1:1 com a API v2 do MyAnimeList para mangás (`is_rereading` / `num_times_reread`). `current_page` deriva apenas dos logs da rodada ativa (`cycle = current_cycle`), eliminando erro de delta negativo ao reler.
- **Tools / API:** `start_reread(book_query)` / `start_reread_by_id(book_id)` (`POST /api/books/{id}/reread`) e `cancel_reread(book_query)` / `cancel_reread_by_id(book_id)` (`DELETE /api/books/{id}/reread`). Chamar `log_reading` num livro `lido` também inicia a releitura automaticamente a partir da posição base (páginas, capítulos ou volumes), e `finish_book_by_id` conclui a releitura preservando `date_finished`.
- **MAL / Stats / Calendário / Hábitos:** `mal_sync.py` faz pull/push de `is_rereading` e `num_times_reread`; `tools_stats.py` conta `reread_dates` em Lidos e nos Recordes; `calendar_provider.py` exibe sessões e conclusões de releitura com `🔁`; páginas relidas somam normalmente em `habit_provider.py`.
