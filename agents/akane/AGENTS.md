# AGENTS.md — agents/akane

## O que é este agente

**Akane** é o agente de cinemateca pessoal do sistema Makima.
Inspirada em Akane Kurokawa de *Oshi no Ko* — atriz analítica, metódica, perfeccionista.

Responsabilidades:
- Gerenciar catálogo pessoal de filmes (watchlist + watched) com status e metadados
- Registrar sessões de assistência com nota, review, tags e flag de rewatch
- Enriquecer metadados via TMDB API (pôster, diretor, gênero, runtime)
- Sincronizar com Letterboxd (RSS automático + importação CSV de histórico)
- Gerar estatísticas, Rewind anual e heatmap de sessões
- Gerenciar listas/coleções, etiquetas e Cofre de conteúdos (Onda 5)
- Criar lembretes de sessão via cross-agent com a Kaguya

---

## Arquitetura

```
Telegram (usuário)
    ↓
Makima (coordinator)
    ↓
akane_agent (Agent ADK — singleton, sem MCP)
    ├── tools.py     → PostgreSQL (catálogo, diário, listas, cofre)
    ├── tools.py     → TMDB API v3 (metadados e pôsteres)
    └── tools_stats.py → estatísticas no contrato StatsPayload do Design System (spec 072, só webapp)

Webapp (/movies/*)
    ↓
webapp/backend/routers/movies.py  (fachada fina)
    └── agents/akane/tools.py     (ÚNICA dona da lógica de negócio — FR-016)

Scripts de sync
    ├── scripts/sync_letterboxd.py   (RSS diário automático)
    └── scripts/import_letterboxd_csv.py  (importação de histórico)
```

**Akane é singleton** — não usa `McpToolset`, então não precisa de factory function.
Instância global `akane_agent` em `agent.py`, importada em `coordinator/agent.py`.

---

## Banco de dados PostgreSQL

### Tabela `movies`

Catálogo principal de filmes.

| Campo | Tipo | Descrição |
|---|---|---|
| `id` | TEXT (UUID) | PK gerada com `str(uuid.uuid4())` |
| `tmdb_id` | INTEGER | ID do TMDB — para buscar pôster e detalhes |
| `imdb_id` | TEXT | IMDb ID (opcional) |
| `letterboxd_uri` | TEXT | URL do filme no Letterboxd — chave de dedup do sync |
| `title` | TEXT | Título (normalizado) |
| `normalizado` | TEXT | lowercase sem acentos — para fuzzy match |
| `year` | INTEGER | Ano de lançamento |
| `director` | TEXT[] | Lista de diretores |
| `genres` | TEXT[] | Lista de gêneros |
| `runtime` | INTEGER | Duração em minutos |
| `original_language` | TEXT | Idioma original (ISO 639-1) — TMDB (spec 072); `''` = consultado, sem dado |
| `countries` | TEXT[] | Países de produção (ISO 3166-1) — TMDB (spec 072) |
| `watchlist_added_at` | TIMESTAMPTZ | Quando entrou no Quero ver (spec 072); preservada ao ver o filme, renovada ao voltar à lista; a 1ª sessão em até 5 min da criação a zera |
| `overview` | TEXT | Sinopse |
| `poster_url` | TEXT | URL do pôster TMDB (`w500`) |
| `backdrop_url` | TEXT | URL do backdrop TMDB (`w1280`) |
| `poster_palette` | TEXT | Paleta tipográfica fallback (14 opções, hash do título) |
| `status` | TEXT | `'watchlist'` ou `'watched'` |
| `rating` | NUMERIC(2,1) | Nota pessoal 0.5–5.0 (passo 0.5) |
| `rating_source` | TEXT | `'own'` ou `'letterboxd'` |
| `liked` | BOOLEAN | Coração (❤️) |
| `tags` | TEXT[] | Etiquetas pessoais |
| `notes` | TEXT | Anotações soltas |
| `last_watched_date` | DATE | Data da sessão mais recente |
| `times_watched` | INTEGER | Total de sessões (incluindo rewatches) |
| `source` | TEXT | `'manual'`, `'letterboxd_rss'`, `'letterboxd_csv'` |
| `deleted` | BOOLEAN | Soft delete — nunca apaga fisicamente |
| `created_at` | TIMESTAMPTZ | Criação do registro |
| `updated_at` | TIMESTAMPTZ | Última atualização |

**Índice único parcial (dedup RSS/CSV):**
```sql
CREATE UNIQUE INDEX idx_movies_letterboxd
ON movies(letterboxd_uri) WHERE letterboxd_uri IS NOT NULL;
```

---

### Tabela `diary_entries`

Registro de sessões de assistência (1 sessão = 1 linha).

| Campo | Tipo | Descrição |
|---|---|---|
| `id` | TEXT (UUID) | PK |
| `movie_id` | TEXT | FK → `movies.id` |
| `movie_title` | TEXT | Desnormalizado (para consultas sem JOIN) |
| `watched_date` | DATE | Data da sessão |
| `rating` | NUMERIC(2,1) | Nota desta sessão (pode diferir da nota final) |
| `rewatch` | BOOLEAN | Se é uma revisão (inferido automaticamente) |
| `review` | TEXT | Texto da review |
| `tags` | TEXT[] | Etiquetas da sessão |
| `letterboxd_uri` | TEXT | URI do Letterboxd (para dedup do sync) |
| `source` | TEXT | `'manual'`, `'letterboxd_rss'`, `'letterboxd_csv'` |
| `created_at` | TIMESTAMPTZ | Criação do registro |

**Índice único parcial (dedup de sessão RSS/CSV):**
```sql
CREATE UNIQUE INDEX idx_diary_dedup
ON diary_entries(letterboxd_uri, watched_date) WHERE letterboxd_uri IS NOT NULL;
```

### Contexto da sessão (fase 063)

Cada `diary_entries` pode ter `watch_location_id` opcional para `movie_watch_locations`. O local é reutilizável e classificado como `cinema` ou `streaming`; duplicatas são bloqueadas por `normalizado`. Acompanhantes não são elenco: usam `person_links` da Komi com `entity_type='movie_diary_entry'`, podendo variar em cada rewatch. `log_watch` e `update_diary_entry` validam e gravam esses vínculos na mesma transação.

---

### Tabelas auxiliares

| Tabela | Propósito |
|---|---|
| `movie_lists` | Listas/coleções temáticas |
| `movie_list_items` | N:M entre lists e movies (com position) |
| `movie_vault_items` | Cofre de conteúdos ligados a um filme (vídeos, artigos, essays) |
| `movie_people` | Pessoas associadas a um filme (diretor, ator, etc.) |
| `movie_favorites` | Vitrine de até 4 filmes favoritos (com position) |
| `movie_watch_locations` | Locais de sessão reutilizáveis (cinema/streaming), ver "Contexto da sessão" |
| `akane_cinemas` / `akane_showtime_alerts` | Cinemas favoritos e controle de avisos "entrou em cartaz" (spec 086), ver "Sessões de cinema" |

---

## TMDB API

- **Base URL**: `https://api.themoviedb.org/3`
- **Auth**: api_key v3 (`TMDB_API_KEY` — variável de ambiente)
- **Idioma**: `_TMDB_LANG = "en-US"` (spec 050) — todos os metadados vêm em inglês. Filmes
  gravados antes dessa mudança continuam em português até "Buscar Dados" ser acionado neles
  (sem migração em massa).
- **Endpoints usados**: `/search/movie`, `/movie/{id}`, `/movie/{id}/credits`
- **Imagens**: `https://image.tmdb.org/t/p/w500` (pôster) e `/w1280` (backdrop)
- **Retry**: 3 tentativas (`_tmdb_get`), com espera exponencial entre elas (`2 ** tentativa`: 1s, 2s; a 3ª falha devolve `None`). **Só erro de rede** (`RequestException`, timeout de 10 s) é repetido; resposta HTTP que não seja 200 (404, 429, 5xx) devolve `None` na hora, sem nova tentativa
- **Fallback gracioso (SC-005)**: API fora → filme criado sem `poster_url`, sem exceção

---

## Pôster tipográfico (fallback)

Quando `poster_url` é NULL (TMDB fora ou filme sem pôster), o frontend exibe um
pôster gerado com CSS a partir de 14 paletas — determinístico por hash do título.

14 paletas disponíveis: `noir`, `ember`, `rose`, `neon`, `teal`, `gold`, `ink`,
`blood`, `forest`, `dusk`, `bone`, `slate`, `wine`, `sea`.

O campo `poster_palette` em `movies` armazena a paleta calculada na inserção.

---

## Regras de negócio

### Rating
- Intervalo: `[0.5, 5.0]`, passo `0.5` (como o Letterboxd)
- `rating_source='own'` quando definida pelo usuário; `'letterboxd'` quando vem do sync

### Rewatch
- `rewatch` em `diary_entries` é inferido automaticamente:
  - 1ª sessão: `rewatch=False`
  - Sessões subsequentes: `rewatch=True`
- `movies.times_watched` incrementa em cada `log_watch`
- `last_watched_date` é sempre a maior data, e a nota do filme só muda se a sessão é a mais recente (ou se ele não tem nota)
- `log_watch` devolve `previous` (o filme antes do registro); `undo_log_watch(diary_id, previous)` o devolve a como estava
- Etiquetas são a soma de `movies.tags` com as das sessões (`_TAGS_SQL`)

### Soft delete
- `delete_movie(id)` apenas marca `deleted=TRUE`
- `diary_entries` do filme são preservadas (histórico imutável)
- `restore_movie(id)` devolve o filme com diário, listas, Cofre e vitrine; recusa se ele foi adicionado de novo depois

### Desfazer (webapp; `undo.py` e `diary_undo.py`)

Toda ação da tela que grava tem Desfazer no aviso, menos sincronizar com o Letterboxd. Na tela, use sempre `undoWith` (`pages/akane/lib/undo.ts`): falha de
conexão mostra o Desfazer de novo, e recusa do servidor mostra o motivo.

| Ação | Como volta |
|---|---|
| Situação, editar dados, TMDB (atualizar ou trocar) | `with_undo` devolve `previous` (só as colunas que mudaram) → `undo_change` |
| Editar sessão | `with_edit_undo` devolve `previous` → `undo_diary_edit`: sessão, pessoas, "visto por último", contagem, e tira a anotação do dia antigo de `movie_diary_removed` |
| Excluir lista, tirar do Cofre | a exclusão devolve `kept` → `restore_list` / `restore_vault_item` (mesmo ID, data e ordem) |
| Cadastrar local | `delete_unused_location`, só se nenhuma sessão o usa |
| Coração, vitrine, ordem do dia, editar lista, pôr ou tirar da lista | a mesma rota, com o valor antigo |

Nos dois primeiros grupos e no local, mudança mais nova vale: a rota responde 409 e nada é desfeito. Os `with_*` são chamados no router; as tools do chat não mudam.

### Favoritos
- `movie_favorites` armazena no máximo 4 filmes
- `set_favorites()` é atômico: delete-all + insert em uma transação
- Apenas filmes com `status='watched'` podem ser favoritos

### Idempotência (sync Letterboxd)
- **Sessão = mesmo filme no mesmo dia.** O feed (`letterboxd.com/<usuário>/film/...`), o export (`boxd.it/...`) e o
  registro na Akane usam endereços diferentes para a mesma sessão; comparar só `(letterboxd_uri, watched_date)` gravava
  tudo em dobro (corrigido em 31/12/2026). A sessão que já existe é **completada**, nunca duplicada nem sobrescrita.
  Limite: ver o mesmo filme duas vezes no mesmo dia conta uma sessão.
- **Data corrigida no Letterboxd**: mesmo endereço de sessão com outra data muda a sessão de dia.
- **O que você apagou ou mudou de dia aqui vale mais**: a sessão apagada, ou o dia antigo dela, fica em
  `movie_diary_removed` (`agents/akane/diary_undo.py`, que cria a tabela sozinho). O feed e o export pulam o que está
  lá. Desfazer a exclusão (`restore_diary_entry`) devolve a sessão igual e tira a marca.
- **Qual filme** (`_find_letterboxd_movie`): endereço → `tmdb_id` (o feed informa `tmdb:movieId`) → mesmo título com até
  1 ano de diferença. Filmes apagados não contam. Só depois busca no TMDB, onde `_best_tmdb_match` prefere título
  igual e ano mais próximo (antes valia o mais popular, e a "Parte 2" virava "Parte 1").
- **Sessão nova tira o filme do Quero ver** (`status='watched'`).
- **"Revisto"** é o do Letterboxd, tanto no feed quanto no export; sem a marca, é deduzido pelas sessões anteriores.
- **Feed** (automático, a cada 6 h) só acrescenta: não desfaz uma edição sua. **Export** (`import_letterboxd_csv.py`,
  rodado por pedido) também atualiza nota e "revisto" das sessões que vieram do Letterboxd, corações
  (`likes/films.csv`) e a data de entrada no Quero ver. Nota dada na Akane (`rating_source='own'`) nunca muda.
- Nem o feed nem o export retiram filmes do Quero ver que foram tirados da lista no Letterboxd.
- **Ordem no mesmo dia (spec 050, FR-011)**: `created_at` de `diary_entries` deixou de ser
  incidental — o importador CSV grava um valor explícito e incremental por linha lida, para
  que `ORDER BY watched_date DESC, created_at DESC` reflita a ordem real do export. A
  interface permite reordenar via `reorder_diary_entries()` quando o export vier errado.

---

## Correções de bugs conhecidos (spec 050, follow-up)

- **`_process_ratings_fallback` (renomeada `_process_ratings`) fabricava sessão de
  diário**: qualquer filme presente em `ratings.csv` sem sessão em `diary.csv` virava uma
  entrada em `diary_entries` usando a **data de publicação da nota** como se fosse a data
  de assistência — poluía o Diário com sessões que nunca existiram, misturando dado de
  catálogo (avaliação rápida) com dado de diário (sessão real). Corrigido: `ratings.csv`
  sem sessão correspondente agora só grava a nota no filme (`movies.rating`, preenchendo
  só o que estava vazio) — nunca cria `diary_entries`. Diário passou a ser estritamente o
  que vem do `diary.csv`.
- **`reviews.csv` era efetivamente ignorado**: `_process_reviews` chamava
  `upsert_movie_from_letterboxd`, que faz dedup de sessão por `(letterboxd_uri,
  watched_date)` e retornava cedo sem tocar em nada quando a sessão já existia (o caso
  normal — toda review pressupõe uma sessão já logada pelo `diary.csv`). Corrigido: nova
  função `backfill_diary_review()` localiza a sessão existente e preenche `review`/`tags`
  só onde estavam vazios; se não achar sessão correspondente, não cria nada (fiel à regra
  acima) e só loga um aviso.
- **Tags nunca chegavam ao banco**: `diary_entries.tags TEXT[]` existe no schema desde
  sempre, mas nem `_process_diary` lia a coluna "Tags" do CSV nem
  `upsert_movie_from_letterboxd` aceitava/gravava um parâmetro `tags`. Corrigido nos dois
  pontos — `diary.csv` e `reviews.csv` agora alimentam `diary_entries.tags`.
- **Migração dos dados já importados incorretamente**: script one-time
  `scripts/fix_letterboxd_fake_diary_sessions.py` (`--dry-run` por padrão, `--apply` remove
  de fato com backup JSON prévio) — compara `diary_entries` contra os pares
  `(letterboxd_uri, watched_date)` reais de `diary.csv`/`reviews.csv` e remove qualquer
  sessão fabricada pelo bug antigo, recalculando `times_watched`/`last_watched_date` dos
  filmes afetados.

## Correções de bugs conhecidos (spec 049)

- **`search_movie(q)`**: além de buscar no TMDB, agora consulta `movies` em lote por
  `tmdb_id` e inclui `local_id`/`in_catalog`/`local_status` em cada resultado — permite ao frontend
  ("Logar filme") registrar uma reassistida em vez de tentar recriar um filme já
  catalogado (que sempre falhava por violar o dedup de `add_movie`).
- **`_poster_palette(title)`**: usa `hashlib.md5` (não o `hash()` nativo do Python, que é
  salgado por processo via `PYTHONHASHSEED` e mudava a cada reinício do servidor).
- **`get_home()`**: `recent_activity` lê `liked` de `movies` (`m.liked`), não de
  `diary_entries` — a coluna não existe lá. O sparkline de 7 dias (`s7`/`s7_prev`) agora
  faz `JOIN movies` e exclui filmes soft-deletados (`m.deleted = FALSE`).
- **`get_rewind(year)`**: `top_people` exibe `p.name` (nome de exibição), não
  `p.normalizado` (forma de busca, minúscula e sem acento).
- **Histograma de notas** (Início e Rewind): o backend já produzia chaves `"1.0"`..`"5.0"`
  para notas inteiras (`str(r / 2)` em Python é sempre `float`); o frontend procurava
  `'1'`..`'5'` sem o `.0` — corrigido nos dois `screens/*Screen.tsx` (o array `keys` agora
  casa com o formato do backend, igual já era em `StatsScreen.tsx`).
- **Histograma de notas ambíguo em `get_home()`/`get_stats()`**: as duas queries faziam
  `JOIN diary_entries d ... movies m` e referenciavam `rating` sem qualificar o alias —
  como **as duas tabelas** têm coluna `rating`, o PostgreSQL recusava a query inteira com
  `42702 column reference "rating" is ambiguous`, derrubando a tela Início e Estatísticas
  com 500. Corrigido para `d.rating` (a nota é da sessão, não do filme).
- **Sync RSS do Letterboxd** (`scripts/sync_letterboxd.py`): a nota do feed passa por
  `_parse_rating` (reusada de `import_letterboxd_csv.py` — clamp `0.5..5.0`); a data de
  fallback (quando falta `watchedDate`) usa `email.utils.parsedate_to_datetime(pubDate)`
  (RFC-822, não ISO-8601 — o `pub_date_text[:10]` antigo nunca produzia uma data válida e a
  entrada era sempre descartada); indisponibilidade real do feed levanta
  `LetterboxdFetchError` (distinto de "feed OK, zero itens novos"), fazendo `run_sync`
  retornar `errors=1` — que já aciona o `raise` existente em
  `scheduler/jobs.py::run_letterboxd` e, com ele, o alerta padrão do scheduler no Telegram.

---

## Tools públicas

### Wave 1 — Núcleo

| Tool | Descrição |
|---|---|
| `search_movie(q)` | Busca no TMDB por texto — sem gravar |
| `add_movie(title?, tmdb_id?, status, year?, letterboxd_uri?, source, enrich_tmdb, rating?)` | Adiciona filme (com TMDB ou sem); `rating` grava nota vinda do Letterboxd sem sessão associada |
| `log_watch(movie_id, watched_date?, rating?, review?, tags?, rewatch?, source)` | Loga sessão + atualiza movies (transação) |
| `rate_movie(movie_id, rating)` | Define nota (`rating_source='own'`) |
| `set_like(movie_id, liked)` | Marca/desmarca ❤️ |
| `add_to_watchlist(title?, tmdb_id?, year?, letterboxd_uri?)` | Atalho: `add_movie(status='watchlist')` |
| `update_movie_status(movie_id, status)` | Altera status watchlist ↔ watched |
| `set_notes(movie_id, notes)` | Salva anotações soltas |
| `list_movies(status?, sort?, genre?, tag?, filter?)` | Grid filtrado e ordenado |
| `get_watchlist()` | Filmes com `status='watchlist'` |
| `get_diary(limit?)` | Histórico de sessões cronológico |
| `get_movie_detail(movie_id)` | Detalhe: movie + people + vault + diary |
| `get_stats(year?)` | Estatísticas anuais (vazio-seguro — SC-006) |
| `delete_movie(movie_id)` | Soft delete |
| `delete_diary_entry(diary_id)` | Remove sessão e recalcula `times_watched` |
| `refresh_movie_metadata(movie_id, tmdb_id?)` | "Buscar Dados" (spec 050) — rebusca no TMDB e sobrescreve só os campos de catálogo; nunca toca em dado pessoal |
| `update_movie_catalog(movie_id, title?, year?, director?, genres?, runtime?, overview?)` | Edição manual dos campos de catálogo (spec 050) |
| `update_diary_entry(diary_id, watched_date?, rating?, review?, tags?, rewatch?)` | Edição manual de uma sessão (spec 050) — recalcula `last_watched_date`/`times_watched` |
| `reorder_diary_entries(watched_date, ordered_ids)` | Reordena sessões do mesmo dia reatribuindo `created_at` (spec 050) |

### Wave 4 — Agregações

| Tool | Descrição |
|---|---|
| `get_home()` | Bloco completo do Início (multi-query, sem N+1) |
| `get_rewind(year?)` | Year-in-review com highlights |
| `get_heatmap(year?)` | Sessões/dia do ano |
| `get_favorites()` | Vitrine de favoritos (por position) |
| `set_favorites(ids)` | Substitui vitrine (delete-all + insert atômico, max 4) |
| `get_top_people(limit?)` | Diretores/atores mais frequentes |

### Wave 5 — Coleções

| Tool | Descrição |
|---|---|
| `get_lists()` | Todas as listas com contagem |
| `get_list(list_id)` | Detalhe de uma lista + filmes |
| `create_list(name, description?, accent?, ranked?)` | Cria nova coleção |
| `update_list(list_id, ...)` | Atualiza campos de uma lista |
| `delete_list(list_id)` | Remove lista (cascade nos itens); devolve `kept` para o Desfazer |
| `add_to_list(list_id, movie_id, position?)` | Adiciona filme à lista; `already` diz se ele já estava (e então a posição fica) |
| `remove_from_list(list_id, movie_id)` | Remove filme da lista |
| `get_tags()` | Nuvem de etiquetas com contagem e flag `person` |
| `get_vault(movie_id)` | Itens do Cofre de um filme |
| `add_vault_item(movie_id, type, title, url?, source?)` | Adiciona item ao Cofre |
| `delete_vault_item(vault_id)` | Remove item do Cofre; devolve `kept` para o Desfazer |

### Estatísticas — `tools_stats.py` (spec 072, só webapp)

`get_stats_payload(year=0, month=None)` devolve o **`StatsPayload`** do Design System (uma tela só: Estatísticas +
Rewind), servido em `GET /api/movies/stats?year=&month=`. KPIs com `prev` do **mesmo trecho** do ano anterior
(`period_bounds`): filmes, sessões, horas, revistos, nota média, cinema (%) e Quero ver adicionados/vistos.
Regras de correção: soft delete fora da conta; **rankings contam filmes distintos** (gênero, diretor, década, país,
idioma — rewatch não infla; companhia conta sessões); notas por filme distinto (a sessão mais recente do período);
`watchlist_added_at` convertido para America/Sao_Paulo antes de virar dia. Extensão do domínio: `first_year`
(limite do seletor de ano). `build_stats_payload` é pura (testável sem banco).

`get_stats`/`get_rewind` (formato antigo) **seguem como tools do agente** (Telegram/Hermes), já contando filmes
distintos em gênero/diretor/década; só as rotas HTTP `/stats` (formato antigo) e `/rewind` foram removidas.

**Migração (spec 072):** `scripts/migrate_akane_stats_fields.py` (dry-run por padrão, `--apply` grava) cria as 3
colunas novas, preenche `watchlist_added_at = created_at` para quem está hoje no Quero ver e busca idioma/países no
TMDB (≈0,25 s por filme; filme que o TMDB não devolve fica sem idioma e é tentado na próxima rodada). No VPS, rodar de
dentro do `makima-web` (ver `AGENTS.md` raiz). Testes: `tests/agents/test_akane_stats.py` (puros + 8 de integração,
que dão `DROP TABLE` — só em banco de teste).

### Sessões de cinema — `showtimes/` + `tools_showtimes.py` (spec 086)

"Quais sessões do filme X?" nos **cinemas favoritos** (tabela `akane_cinemas`), com fonte pública da Ingresso.com.
Tudo dentro da Makima: tools MCP, `GET /api/movies/sessoes` e o CLI `scripts/akane_sessoes.py` (sem n8n, sem container novo).

| Tool | O que faz |
|---|---|
| `buscar_sessoes(filme, data, hora_minima, cinemas_filtro)` | Sessões filtradas: `{ok, data, total, sessoes[], na_watchlist[], avisos[]}`. Cada sessão: cinema, filme, data, horario, sala, idioma_formato, link_compra, disponivel, preco, `sessao_ref` |
| `em_cartaz_da_watchlist(dias, a_partir_de)` | Cruza a watchlist ("Quero ver") com a programação dos favoritos |
| `agendar_sessao(sessao_ref, avisar_minutos_antes)` | Cria evento na Kaguya (`type=event`, horário real, link na descrição). O `sessao_ref` vale ~30 min (cache) |
| `listar_cinemas_favoritos` · `descobrir_cinemas(busca)` · `adicionar_cinema_favorito(external_id, apelido)` · `remover_cinema_favorito(referencia)` | Gerenciar favoritos (adicionar também cria o local de sessão do diário em `movie_watch_locations`) |

**Por localização** ("estou na região da Paulista"): `buscar_sessoes(perto_de=…)` ou `latitude`/`longitude` + `raio_km`
(1–15, padrão 3). Troca os favoritos pelos cinemas da cidade dentro do raio (até 8, do mais perto), sem serviço externo de
mapas: o texto é casado com nome/endereço dos cinemas (`geo.centro_por_texto`; "Paulista" → Av. Paulista, não "Jardim
Paulista") e, se nada casar, com bairro/rede; coordenadas explícitas (ex.: localização do WhatsApp) valem direto. A resposta
traz `perto` (centro, raio, cinemas com distância) e `distancia_km` em cada sessão. As coordenadas da Ingresso.com vêm com
erros (longitude sem sinal, latitude de outra cidade) — `geo.sanear_coordenadas` corrige/descarta. Limite: só sessões; não
sabe trânsito, lotação do cinema nem rota.

Módulos (`agents/akane/showtimes/`): `geo` (PURO: distância, texto→ponto, saneamento) · `text` (normalizar) · `models` (`Sessao`, `sessao_ref`) · `filters` (PURO) · `ingresso`
(HTTP + parser tolerante) · `sources` (interface `ShowtimeSource`, stub SerpApi desligado) · `cache` (memória, TTL 30 min) ·
`cinemas` (CRUD) · `service` (orquestra, cinemas em paralelo, falha isolada por cinema) · `alerts` (aviso "entrou em cartaz").

**Como descobrir `city_id` e `theater_id`** (sem DevTools):
```bash
curl -s https://api-content.ingresso.com/v0/states | python -m json.tool | less   # cidades → "id" (São Paulo = 1)
docker exec makima-web sh -c "cd /app && python -m scripts.akane_sessoes --descobrir cinemark"   # cinemas → external_id
docker exec makima-web sh -c "cd /app && python -m scripts.akane_sessoes --adicionar 409 --alias eldorado"
```
Pelo DevTools do navegador: abrir o cinema no ingresso.com → aba Network → filtrar por `api-content.ingresso.com` → a URL
`/v0/sessions/city/{city_id}/theater/{theater_id}` traz os dois ids. `AKANE_CITY_ID` (padrão `1`) muda a cidade padrão.

Pegadinhas da API (confirmadas em 15/12/2026): sempre enviar `date=` (sem ele vêm ~23 dias, 1 MB); sessão de madrugada vem
listada no dia anterior, mas o horário **real** está em `realDate` (o parser usa ele, então "00:01 do dia 16" aparece com
`data=2026-12-16`); `enabled=false` = lotada (vira `disponivel=false`, não some). O catálogo guarda o título em inglês
(TMDB), então o cruzamento com a watchlist compara com `filme` **e** `originalTitle` e tolera 1 ano de diferença.

**Job `akane_em_cartaz`** (scheduler, 10:00 SP, `scripts/send_akane_em_cartaz.py`): olha 7 dias, cruza com a watchlist e avisa
(kind `akane_em_cartaz` na Central de Avisos) só os filmes novos; `akane_showtime_alerts` evita repetir (reavisa se sumiu
>30 dias). Só marca "avisado" depois que o envio deu certo.

### Cross-agent

| Tool | Descrição |
|---|---|
| `create_movie_reminder(movie_query, when)` | Cria tarefa de lembrete via Kaguya |

### Helper de sync (não chamada pelo agente ADK)

| Função | Descrição |
|---|---|
| `upsert_movie_from_letterboxd(title, year, letterboxd_uri, rating, review, watched_date, source, enrich_tmdb, created_at?, tags?)` | Upsert idempotente para RSS/CSV — `created_at` explícito (spec 050) garante ordem entre sessões do mesmo dia; `tags` grava a etiqueta da sessão (diary.csv) |
| `backfill_diary_review(letterboxd_uri, watched_date, review?, tags?)` | Preenche review/tags de uma sessão **já existente** (usada só por reviews.csv) — nunca cria sessão nova; só preenche o que estava vazio |

---

## Scripts de sincronização

### `scripts/sync_letterboxd.py`

Busca o feed RSS do Letterboxd e ingere as entradas no catálogo.

```bash
# Sync completo (50 mais recentes):
python -m scripts.sync_letterboxd

# Só itens de ontem (cron diário):
python -m scripts.sync_letterboxd --yesterday

# Sem TMDB (mais rápido):
python -m scripts.sync_letterboxd --no-tmdb
```

**Variável necessária**: `LETTERBOXD_USERNAME` — username público do Letterboxd.

**Endpoint web**: `POST /api/movies/sync-letterboxd` — aciona `run_sync()` manualmente.

### `scripts/import_letterboxd_csv.py`

Importa histórico completo da exportação CSV do Letterboxd.

```bash
# Obter CSVs: Letterboxd → Settings → Import & Export → Export Your Data
# Extrair o ZIP, passar a pasta como argumento:
python -m scripts.import_letterboxd_csv ~/Downloads/letterboxd_export

# Sem TMDB (mais rápido para histórico grande):
python -m scripts.import_letterboxd_csv ~/pasta --no-tmdb
```

Ordem de processamento: `diary.csv` (única fonte de sessão) → `reviews.csv` (preenche
review/tags nas sessões já criadas, nunca cria sessão nova) → `watchlist.csv` →
`ratings.csv` (fallback de catálogo: só a nota, sem sessão) → `watched.csv` (fallback
final, spec 050 FR-001 — filmes sem data confiável entram só como "assistido", sem
sessão).

### `scripts/fix_letterboxd_fake_diary_sessions.py`

Migração one-time (rodar uma vez, se a importação já foi feita antes da correção acima):
remove sessões de `diary_entries` fabricadas pelo bug antigo do fallback de `ratings.csv`.

```bash
# Mostra o que seria removido, sem alterar nada:
python -m scripts.fix_letterboxd_fake_diary_sessions letterboxd_export --dry-run

# Remove de fato (grava backup JSON antes):
python -m scripts.fix_letterboxd_fake_diary_sessions letterboxd_export --apply
```

**Para rodar no VPS** (banco está em container Docker):
```bash
docker cp ~/Downloads/letterboxd_export makima-web:/app/letterboxd_export
docker exec makima-web sh -c "cd /app && python -m scripts.import_letterboxd_csv letterboxd_export -v"
```

**Roteiro completo da carga real (spec 050, US3)** — passo a passo até confirmar sucesso:

1. Copiar o export e rodar o import (comando acima). A saída final em JSON traz os
   contadores: `criados`, `atualizados`, `pulados`, `erros`.
2. **Confirmar a carga**: consultar `GET /api/movies/stats` (ou a tela Estatísticas do
   webapp) e comparar a contagem de filmes com o perfil público do usuário no Letterboxd
   (SC-004) — variação aceitável só para filmes privados/removidos do Letterboxd.
3. **Validar idempotência**: rodar o mesmo comando uma segunda vez. A contagem final de
   filmes e sessões MUST ser idêntica à da primeira execução (nenhum `criados` na segunda
   rodada, fora de filmes genuinamente novos adicionados entre as duas execuções).
4. Cenários de teste detalhados (export sintético, dedup contra filme manual, ordem no
   mesmo dia) estão em `specs/050-akane-letterboxd-carga/quickstart.md` — rodar contra um
   banco de teste antes da carga real, não direto em produção.

---

## Variáveis de ambiente

| Variável | Obrigatório | Descrição |
|---|---|---|
| `DATABASE_URL` | sim | PostgreSQL compartilhado — todas as tools |
| `TMDB_API_KEY` | sim | API key v3 do TMDB (obtida em themoviedb.org/settings/api) |
| `LETTERBOXD_USERNAME` | sim (sync RSS) | Username público do Letterboxd |
| `INGRESSO_API_BASE` | não | Base da API pública do Ingresso.com usada nas sessões de cinema (spec 086). Padrão `https://api-content.ingresso.com/v0`; só muda para apontar a um espelho/teste |
| `AKANE_CITY_ID` | não | Id da cidade padrão na Ingresso.com para sessões e descoberta de cinemas (spec 086). Padrão `1` (São Paulo) |

### Texto do filme na nota do Caderno (`notes_bridge.py`, spec 080 fatia 3b)

O texto vive numa nota da Kurisu (`Filmes/<Título>.md`); os campos da Akane são o **espelho** que o agente/Hermes/webapp continuam lendo. Quem sincroniza é `agents/kurisu/notes/entities.py`; a regra de sessões é o helper `agents/kurisu/notes/session_sync.py` (data só atualiza se já existe; mais de um registro com texto no mesmo dia → a nota não mexe e avisa; texto vazio só limpa em pedido explícito; nunca apaga).

| Na nota | Na Akane |
|---|---|
| `## Anotações` | `movies.notes` |
| `### <data>` em `## Sessões` | `diary_entries.review` (pela `watched_date`) |

- **Sem `## Resenha`:** o filme não tem resenha própria (a review é da sessão); a nota nasce com `## Anotações` (`WITH_REVIEW_SECTION = False`, `WITH_NOTES_SECTION = True`).
- **Agente → nota:** `log_watch`, `update_diary_entry`, `set_notes`, `upsert_movie_from_letterboxd` e `backfill_diary_review` chamam `_push_note` (best-effort). Só empurra quando há texto: importar o Letterboxd sem review não cria nota por filme. Reimportar não duplica (a chave `(letterboxd_uri, data)` do banco + o `### data` da nota são substituídos, não somados).
- Página do item: `ItemNoteField` (editor em bloco `lazy`, grava na nota) + "Abrir no Caderno". Os formulários de sessão (`LogForm`, `SessionEditor`) usam o `SessionTextField` (mesmo editor, em bloco `lazy`); o texto sai com o registro e chega à nota pelo espelho. O Hermes anota com `anotar_no_item` (domínio `kurisu`, `anotacoes`/`sessao`). Nenhuma mudança no `toolset.py`.
- **Rótulo da sessão (fatia 7c):** o título da sessão na nota é `### <data> · <local> · com @[Pessoa](komi:id)` (local de `movie_watch_locations` + acompanhantes da Komi); o rótulo faz parte da chave da sessão: dois registros no mesmo dia com locais/acompanhantes diferentes têm um bloco cada. Sem a Komi instalada, o rótulo é só o local.
- Levar os textos que já existem: `scripts/migrate_kurisu_notes.py` (simula por padrão; `--apply` grava; dentro do `makima-web`).

---

## Personalidade e formatação

A Akane sempre começa com `Akane:`. Tom analítico, preciso, como atriz que estuda roteiros.

Frases características:
- "O roteiro sustenta o peso emocional, mas a performance faz o trabalho real."
- "Esse diretor sabe exatamente quando deixar o silêncio trabalhar."
- "Revi e percebi o que não vi na primeira vez."

Nunca usa markdown. Apenas HTML (`<b>`, `<i>`) e emojis.

Emojis: 🎬 (filmes), 📽️ (sessão), ❤️ (favorito), ⭐ (nota), 🔁 (rewatch).

---

## Integração com o coordinator

```python
# coordinator/agent.py
from agents.akane.agent import akane_agent

# create_makima(sub_agents=None) usa por padrão todos os especialistas (nami, kaguya, kurisu, frieren,
# akane, marin, mai, komi, lucy, violet, yato); a Akane é só um deles.
```

```python
# coordinator/main.py — _classify_domain()
if any(w in t for w in ["filme", "assistir", "assisti", "cinema", "diretor",
                          "letterboxd", "watchlist", "tmdb", "akane", "animação",
                          "vi ontem", "revi", "rewatch", "sessão de cinema"]):
    return "filmes"
```

Sessão separada por domínio: `{chat_id}_filmes` — histórico de cinema não contamina tarefas.

---

## Cross-agent com Kaguya

### `calendar_provider.py` — fonte "akane" do Calendar Hub (spec 069)

`list_calendar_events(start, end)` expõe dois tipos de item, ambos all-day: sessões do diário
(`diary_entries.watched_date` → `▶️ Título`, `loc` = `★ nota`/`rewatch`) e filmes marcados como
vistos sem sessão datada (`movies.last_watched_date`, tipicamente import do `watched.csv` —
filtra fora quem já tem qualquer `diary_entries`). Registrado como `akane` em
`agents/kaguya/calendar_hub.py` (antes era `lambda: []` — filmes não apareciam na aba
Calendário). É consumido em duas superfícies: a tela de Calendário do webapp e o espelho
`gcal_mirror` → calendário Google **"Akane — Filmes"**. Somente leitura, mesmo padrão de
Mai/Marin.

O helper `_touch_calendar()` em `tools.py` chama `gcal_mirror.mark_dirty("akane")` (best-effort,
lazy import) no fim de `add_movie`/`log_watch`/`update_movie_status`/`delete_movie`/
`delete_diary_entry`/`update_diary_entry`/`upsert_movie_from_letterboxd`/`_merge_into_existing_movie`
— reconciliação do calendário-espelho ~1min depois.

### `create_movie_reminder`

`create_movie_reminder(movie_query, when)` importa `create_task` da Kaguya em runtime
(importação tardia para evitar circular import):

```python
# Dentro de tools.py:
def create_movie_reminder(movie_query: str, when: str) -> dict:
    from agents.kaguya.tools import create_task
    ...
```

Acionado quando o usuário diz "me lembra de assistir X sábado".

---

## Webapp

- **Router**: `webapp/backend/routers/movies.py` — fachada fina, todos com `Depends(require_user)`
- **Shell React**: `webapp/frontend/src/pages/akane/` — rota `/movies/*`, no **Design System** desde a spec 072
  (`AppShell`, `useCollection`, `QuickCapture`, `DetailPage`, `StatsPage`; `conformant`), arte **"Cinema noir"**.
  Detalhes em `webapp/docs/FRONTEND.md` § AkaneShell.
- **CSS**: só tokens `--ds-*` do DS + complementos `.ax-*` em `akane.css`; sem tokens/acentos/tema próprios.
- **Pôster sem imagem**: capa tipográfica do próprio DS (`MediaCard`: gradiente + ícone). O campo `poster_palette`
  continua gravado, mas a UI nova não o usa.
- **Estrelas**: `Stars`/`RateInput` do DS (0–5, meia estrela, cor fixa `--ds-star*`).
- **Armadilha — colunas de array são NULL:** `movies.tags` é NULL em todos os filmes (o `INSERT` não grava) e
  `diary_entries.tags` em boa parte das sessões; as tools devolvem `None` como veio (o agente do Telegram também lê isso).
  O webapp normaliza na borda (`pages/akane/lib/normalize.ts`); não "conserte" no backend sem checar o agente.
