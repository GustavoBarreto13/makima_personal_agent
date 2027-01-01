# AGENTS.md — agents/mai

## O que é este agente

**Mai** é o agente de séries de TV do sistema Makima.
Inspirada em Mai Sakurajima de *Seishun Buta Yarou wa Bunny Girl Senpai no Yume wo Minai* —
atriz serena, madura, elegante, de humor seco. Trata séries como performances de longo curso:
analisa arcos de personagem, estrutura de temporada, ritmo.

Responsabilidades:
- Gerenciar catálogo pessoal de séries (watchlist + diário de assistência)
- Registrar sessões por temporada e intervalo de episódios
- Enriquecer metadados via TMDB API v3 (pôsteres, elenco, episódios, still frames)
- Manter cache incremental de temporadas e episódios (`seasons` + `series_episodes`)
- Gerar estatísticas, próximos episódios e resumo do que está assistindo agora
- Soft delete com histórico preservado nos `series_watch_logs`

---

## Arquitetura

```
Telegram (usuário)
    ↓
Makima (coordinator)
    ↓
mai_agent (Agent ADK — singleton, sem MCP)
    ├── tools.py      → PostgreSQL (catálogo, seasons, episodes, watch_logs)
    └── metadata.py   → TMDB API v3 api_key (metadados, episódios, skip-logic)

Webapp (/series/*)
    ↓
webapp/backend/routers/series.py  (fachada fina)
    └── agents/mai/tools.py       (ÚNICA dona da lógica de negócio)
```

**Mai é singleton** — não usa `McpToolset`, então não precisa de factory function.
Instância global `mai_agent` em `agent.py`, importada em `coordinator/agent.py`.

---

## Banco de dados PostgreSQL

Schema completo em `agents/mai/schema_pg.sql`. Aplicar via:
```bash
docker exec makima-web sh -c "cd /app && python -m scripts.setup_schemas"
```

### Tabela `series`

Catálogo principal de séries.

| Campo | Tipo | Descrição |
|---|---|---|
| `id` | TEXT (UUID) | PK gerada com `str(uuid.uuid4())` |
| `tmdb_id` | INTEGER | ID do TMDB — chave de dedup; UNIQUE |
| `imdb_id` | TEXT | IMDb ID (opcional) |
| `title` | TEXT | Título em português (ou original) |
| `title_original` | TEXT | Título original (idioma de origem) |
| `normalizado` | TEXT | lowercase sem acentos — para fuzzy match |
| `first_air_date` | DATE | Data de estreia |
| `last_air_date` | DATE | Data do último episódio |
| `series_status` | TEXT | no_ar / finalizada / cancelada |
| `network` | TEXT | Canal/streaming principal |
| `seasons_count` | INTEGER | Total de temporadas (exc. Specials) |
| `episodes_count` | INTEGER | Total de episódios |
| `episodes_watched` | INTEGER | Contador de episódios assistidos |
| `status` | TEXT | quero_assistir / assistindo / concluida / pausada / abandonada |
| `rating` | NUMERIC(2,1) | Nota 0.5–5.0, step 0.5 (Letterboxd-style) |
| `poster_url` | TEXT | Caminho do pôster no TMDB (ex.: `/abc123.jpg`) |
| `backdrop_url` | TEXT | Caminho do backdrop no TMDB |
| `overview` | TEXT | Sinopse em português |
| `genres` | TEXT[] | Lista de gêneros |
| `tags` | TEXT[] | Tags personais |
| `notes` | TEXT | Anotações livres |
| `date_started` | DATE | Quando começou a assistir |
| `date_finished` | DATE | Quando concluiu |
| `source` | TEXT | telegram / webapp |
| `deleted` | BOOLEAN | Soft delete — não remove o registro |
| `created_at` | TIMESTAMPTZ | Timestamp de criação |
| `updated_at` | TIMESTAMPTZ | Atualizada pelo código (`updated_at = NOW()` nos UPDATEs de `tools.py`); não há trigger no schema |

### Tabela `seasons`

Cache de metadados de temporadas (skip se season_number = 0 "Specials").

| Campo | Tipo | Descrição |
|---|---|---|
| `series_id` | TEXT (FK) | FK → `series.id` CASCADE DELETE |
| `season_number` | INTEGER | Número da temporada (≥ 1) |
| `name` | TEXT | Nome da temporada |
| `episode_count` | INTEGER | Total de episódios nessa temporada |
| `air_date` | DATE | Data de estreia da temporada |
| `overview` | TEXT | Sinopse da temporada |
| `poster_url` | TEXT | Pôster da temporada |
| UNIQUE | — | `(series_id, season_number)` |

### Tabela `series_episodes`

Cache best-effort de episódios. Skip-logic incremental:
`EXISTS AND air_date IS NOT NULL AND still_url IS NOT NULL AND air_date < hoje AND airing_status = 'lancado'` → não sobrescreve.

| Campo | Tipo | Descrição |
|---|---|---|
| `series_id` | TEXT (FK) | FK → `series.id` CASCADE DELETE |
| `season_number` | INTEGER | Número da temporada |
| `episode_number` | INTEGER | Número do episódio dentro da temporada |
| `title` | TEXT | Título do episódio |
| `air_date` | DATE | Data de exibição |
| `overview` | TEXT | Sinopse do episódio |
| `still_url` | TEXT | Frame still do TMDB (ex.: `/xyz.jpg`) |
| `airing_status` | TEXT | lancado / agendado **no dia do sync**. Nunca ler direto: usar `airing.py` (ver "Já saiu?") |
| `watched` | BOOLEAN | Marcado como assistido |
| `watched_date` | DATE | Quando foi marcado como assistido |
| UNIQUE | — | `(series_id, season_number, episode_number)` |

### Tabela `series_watch_logs`

Diário de sessões. Sem índice UNIQUE — permite rewatch.

| Campo | Tipo | Descrição |
|---|---|---|
| `id` | TEXT (UUID) | PK |
| `series_id` | TEXT (FK) | FK → `series.id` |
| `series_title` | TEXT | Denormalizado para historização |
| `watched_date` | DATE | Data da sessão |
| `season_number` | INTEGER | Temporada assistida (opcional) |
| `ep_start` | INTEGER | Episódio inicial (opcional) |
| `ep_end` | INTEGER | Episódio final (opcional) |
| `episodes_count` | INTEGER | Calculado: `ep_end - ep_start + 1` |
| `rating` | NUMERIC(2,1) | Nota da sessão (0.5–5.0, opcional) |
| `review` | TEXT | Impressões livres (opcional) |
| `source` | TEXT | telegram / webapp |
| `created_at` | TIMESTAMPTZ | Timestamp de criação |

---

## Tools disponíveis

Implementadas em `agents/mai/tools.py`. Todas retornam `{"status": "ok"|"error", ...}`.

| Tool | Descrição |
|---|---|
| `search_series` | Busca no TMDB por título (passa por `metadata.search_tv`) |
| `add_series` | Adiciona ao catálogo com metadados do TMDB. Já existe → `already_exists`; tinha sido removida → volta a mesma série com o histórico (`restored`). Nos dois casos ignora o `status` pedido |
| `log_watch` | Registra sessão (data, T/EP range, nota, review). Episódio já contado não conta de novo |
| `update_status` | Altera status (quero_assistir/assistindo/…) |
| `rate_series` | Define nota 0.5–5.0 (ou null para remover) |
| `set_notes` | Salva anotações livres |
| `list_series` | Lista catálogo com filtro opcional por status |
| `get_series_detail` | Detalhes completos + seasons + episódios + logs recentes |
| `get_watchlist` | Séries com status quero_assistir |
| `get_currently_watching` | Séries com status assistindo + próximo episódio |
| `get_diary` | Histórico de sessões com paginação |
| `get_upcoming` | Próximos episódios de séries "assistindo" (data futura ou hoje, pela data) |
| `get_stats` | Estatísticas por ano para o chat (episódios, horas, nota média, top gêneros) |
| `delete_series` / `restore_series` | Tira do catálogo sem apagar as sessões / traz de volta (Desfazer) |
| `get_favorites` / `set_favorites` | Até 4 séries favoritas, na ordem (só o webapp usa) |
| `update_log` / `delete_log` | Corrige / apaga uma sessão e recalcula episódios vistos (só o webapp usa) |
| `sync_metadata` | Atualiza TMDB + temporadas + episódios (skip-logic) |
| `get_episodes_for_season` | Lista episódios de uma temporada específica |
| `set_episode_watched` | Marca/desmarca episódio **cumulativo** (≤ N ao marcar, ≥ N ao desmarcar) |
| `set_season_watched` | Toggle de temporada inteira (marcar todos lançados / desmarcar todos) |
| `start_rewatch` / `cancel_rewatch` | Abre / cancela uma rodada de reassistida (ver "Rewatching" abaixo) |

---

## Padrão: marcação cumulativa de episódios

> **Reutilizável em outros agentes de mídia episódica** (ex.: Marin/animes).
> Marin também tem `series_episodes` / `seasons` com estrutura semelhante.

### As duas tools

**`set_episode_watched(series_id, season_number, episode_number, watched)`**
- **Marcar ep N (`watched=True`):** marca todos os eps `episode_number <= N` da mesma temporada
  que já foram lançados (`aired_sql`, pela data de estreia).
  Usa `COALESCE(watched_date, <hoje em São Paulo>::date)` (a data vem de `_today_sp()`, nunca de `CURRENT_DATE`, que seria UTC) — preserva datas de eps já marcados.
- **Desmarcar ep N (`watched=False`):** desmarca todos os eps `episode_number >= N` da mesma
  temporada ("parei aqui, os posteriores também não foram vistos").
- Retorna `changed=True` se ao menos um episódio mudou de estado.

**`set_season_watched(series_id, season_number, watched)`**
- **Marcar:** UPDATE WHERE `season_number = N` e já lançado (`aired_sql`).
- **Desmarcar:** UPDATE WHERE `season_number = N` (todos, inclusive futuros).
- Não cria entrada no Diário — operação de progresso puro.

### As 3 regras de negócio

1. **Cumulativo é só na mesma temporada.** Marcar T2E5 marca T2E1–E4, mas **não** mexe na T1.
2. **Desmarcar é simétrico.** Desmarcar T1E2 desmarca E2, E3, E4… (>`= N`).
3. **Toggle de temporada respeita a estreia.** Ao marcar, episódios que ainda não saíram
   são ignorados; ao desmarcar, todos são zerados.

### "Já saiu?" (`airing.py`)

`airing_status_sql(alias)` e `aired_sql(alias)` são o único lugar dessa regra: com data, vale `air_date <= hoje` em São
Paulo; sem data, vale a coluna gravada. Toda leitura usa esse trecho (tools, `webapp/backend/hub_week.py`), porque a
coluna só muda quando o TMDB é consultado e um episódio "agendado" ficaria assim depois de estrear.

### ⚠️ Contador via COUNT — nunca `+1`/`-1`

O campo `series.episodes_watched` é recomputado após **cada** operação via:
```sql
UPDATE series SET episodes_watched =
  (SELECT COUNT(*) FROM series_episodes WHERE series_id = %s AND watched = TRUE),
  updated_at = NOW()
WHERE id = %s
```

**Motivo:** com operações em lote (cumulativo/temporada inteira), somas incrementais acumulam
erro (drift). O helper `_recompute_episodes_watched(series_id)` em `tools.py` centraliza esse
padrão — **copiar esse helper ao replicar em outro agente**, nunca usar `episodes_watched + 1`.

**Sessões do diário** (`log_watch`, `update_log`, `delete_log`) usam `_first_seen` antes e `_settle_first` depois. Se as
caixinhas cobrem o diário inteiro, vale o COUNT. Senão (série sem lista de episódios, sessão sem número) soma só o que a
mudança trouxe de novo, para não perder progresso. Especiais (temporada 0) não entram no progresso.

### Desfazer (`undo.py`, spec 106)

Cada gravação do webapp passa por `with_undo(series_id, ação)`: tira uma foto da série, dos episódios vistos e das
sessões, roda a ação e devolve só o que mudou em `previous`, mais o `updated_at`. `undo_change` põe tudo de volta numa
transação. Se a série mudou depois, recusa com `conflict` (409 no router) em vez de passar por cima.
Ação nova que grave na série deve passar por `with_undo` no router; não é preciso escrever um desfazer para ela.

### Estatísticas da página (`tools_stats.py`)

`get_stats_payload(year, month)` devolve o contrato comum do `StatsPage`: episódios, séries, concluídas, largadas, horas
(50 min por episódio) e nota média (só quando há nota), canais e gêneros por episódios, maior maratona e mais vista. Sem
sequências de dias. "Largadas" usa `date_abandoned`, gravada por `update_status`.

---

## Atualização diária (`refresh.py`)

`refresh_watching()` roda no job `mai_metadata_sync` (todo dia 04:20) e atualiza as séries em `assistindo` ou sendo
reassistidas. Uma falha não para as outras. Não muda `updated_at`: não é ação da pessoa, e mudar faria um Desfazer ser
recusado.

---

## Módulo metadata.py

Acesso à TMDB API com retry exponencial.

```python
# Auth: api_key v3 via query param — ?api_key={TMDB_API_KEY}
params = {"api_key": TMDB_API_KEY, "language": "pt-BR", ...}

# Retry: 3 tentativas, delays [2, 4, 8] s — na prática só dorme 2 s e 4 s entre elas
# (depois da 3ª falha não espera: levanta RuntimeError). Timeout de 15 s por chamada.
# 404 → None imediatamente (não retenta)
# 429/5xx → retenta com backoff
```

Funções principais:
- `search_tv(query, page=1)` → lista de resultados
- `get_show(tmdb_id)` → metadados completos do show
- `get_season(tmdb_id, season_number)` → episódios da temporada
- `sync_seasons(conn, series_id, tmdb_id, seasons_count)` → upsert de seasons+episodes com skip-logic

**Temporada 0 ("Specials")** — nunca inserida no banco.

---

## Personalidade e instruções de resposta

```
Você é Mai Sakurajima — atriz serena, madura, de humor seco e afiado.
Trata séries como performances de longo curso.

- Inicia TODA resposta com "Mai:"
- Usa HTML puro (nunca markdown)
- Emojis com parcimônia: 🐰 📺 🌙 ✨ 🎬
- Tom elegante mas acessível — análise de arcos e estrutura quando relevante
- Não usa: ✨ em excesso, "Otaku", comparações desnecessárias com anime
```

---

## Variáveis de ambiente

| Variável | Obrigatório | Descrição |
|---|---|---|
| `TMDB_API_KEY` | sim | API key v3 do TMDB (obtida em themoviedb.org/settings/api) |
| `DATABASE_URL` | sim | PostgreSQL compartilhado |

---

## Webapp: /series/*

Router em `webapp/backend/routers/series.py`. Segue o padrão dos outros routers:
- `_check_result()` converte `status=error` em HTTP 400
- `Depends(require_user)` em todas as rotas
- Rotas fixas registradas ANTES de `/{series_id}`:
  - `GET /api/series/search`
  - `GET /api/series` (lista)
  - `GET /api/series/watchlist`
  - `GET /api/series/diary`
  - `GET /api/series/upcoming`
  - `GET /api/series/stats`

---

## Frontend: `/mai/*` (Design System, spec 106)

Shell em `webapp/frontend/src/pages/mai/MaiShell.tsx`; telas, peças e regras em `webapp/docs/FRONTEND.md` § MaiShell.

### Texto da série na nota do Caderno (`notes_bridge.py`, spec 080 fatia 3b)

O texto vive numa nota da Kurisu (`Séries/<Título>.md`); os campos da Mai são o **espelho** que o agente/Hermes/webapp continuam lendo. Quem sincroniza é `agents/kurisu/notes/entities.py`; a regra de sessões é o helper `agents/kurisu/notes/session_sync.py` (data só atualiza se já existe; mais de um registro com texto no mesmo dia → a nota não mexe e avisa; texto vazio só limpa em pedido explícito; nunca apaga).

| Na nota | Na Mai |
|---|---|
| `## Resenha` | `series.notes` |
| `### <data>` em `## Sessões` | `series_watch_logs.review` (pela `watched_date`) |

- **Agente → nota:** `log_watch` e `set_notes` chamam `_push_note`. O TMDB não grava texto.
- **Limites conhecidos:** `log_watch` usa `_today_sp()` (fuso de São Paulo) quando a data não vem.
- Página do item: `ItemNoteField` (editor em bloco `lazy`, grava na nota) + "Abrir no Caderno". O formulário de sessão (`LogForm`) usa o `SessionTextField` (mesmo editor, em bloco `lazy`); o texto sai com o registro e chega à nota pelo espelho. O Hermes anota com `anotar_no_item` (domínio `kurisu`, `resenha`/`sessao`). Nenhuma mudança no `toolset.py`.
- **Rótulo da sessão (fatia 7c):** o título da sessão na nota é `### <data> · T2 · ep. 3–5` (`season_number` + `ep_start`/`ep_end`); o rótulo faz parte da chave da sessão: dois registros no mesmo dia com episódios diferentes têm um bloco cada.
- Levar os textos que já existem: `scripts/migrate_kurisu_notes.py` (simula por padrão; `--apply` grava; dentro do `makima-web`).


### Rewatching (rodadas de reassistida)

- **Banco:** `series` ganha `is_rewatching`, `rewatch_count`, `current_cycle` e `rewatch_dates DATE[]`; `series_watch_logs` ganha `cycle` e `is_rewatch` (`idx_wlogs_series_cycle`); nova tabela `series_episode_watches (series_id, cycle, season_number, episode_number, watched_date)` guarda checkboxes cumulativos de episódios/temporadas para rodadas `cycle > 1` sem alterar `series_episodes.watched` da 1ª assistida.
- **Modelo de estado:** a série permanece com `status = 'concluida'` enquanto `is_rewatching = TRUE`, aparecendo em `get_currently_watching()` e na Home com progresso da rodada ativa.
- **Fora de uma reassistida ativa, tudo é 1ª vez** (rodada 1, `series_episodes.watched`, `is_rewatch` falso), mesmo com `current_cycle` em 2 ou mais: é a temporada nova de uma série já reassistida. Quem decide é `is_rewatching`, nunca `current_cycle`. A rodada nova vem de `_next_cycle`, que não repete número.
- **Tools / API:** `start_rewatch(series_id)` (`POST /api/series/{id}/rewatch`) e `cancel_rewatch(series_id)` (`DELETE /api/series/{id}/rewatch`). `set_episode_watched`, `set_season_watched` e `log_watch` operam na rodada ativa e concluem automaticamente o rewatch ao atingir `episodes_count`. `get_series_detail` e `get_episodes_for_season` projetam `watched` e `watched_count` a partir de `series_episode_watches` quando `is_rewatching = TRUE`.
- **Stats / Calendário:** `get_stats` retorna `rewatches_completed` a partir de `rewatch_dates`; `calendar_provider.py` exibe sessões e conclusões de rewatch com `🔁`.
