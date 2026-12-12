# Plano Mestre — Spec 085: RAG Local Universal na VPS (Makima + Cofre PT-BR + Multi-LLM + Front + Kuma + `vps_configs`)

> **Status**: Planejado (revisado em 2026-12-12 contra o código)  
> **Data**: 2026-12-12  
> **Acompanhamento na Kaguya**: Tarefa-mãe **#922** e subtarefas **#923–#928** (lista **VPS & Projetos**, `project_id=50`). Nunca marcar subtarefas como concluídas automaticamente — quem conclui é o Gustavo; ao finalizar cada entrega, atualizar a descrição via `update_task` com o bloco "Feito".

---

## 1. Visão Geral e Decisões Arquiteturais

- **Infraestrutura na VPS (4 vCPU AMD EPYC / 16 GB RAM / 200 GB SSD):**
  - **Banco Vetorial + Lexical:** `pgvector` no próprio `makima-db` (`postgres:15` → `pgvector/pgvector:pg15` no Dokploy, mesmo volume PG 15, sem dump/restore, já coberto pelo `scripts/backup_postgres.py` diário das 03:00 BRT no GCS). Conferir `SELECT extversion FROM pg_available_extensions WHERE name='vector'` ≥ **0.8** (necessário para `hnsw.iterative_scan` com filtros). Backup manual imediatamente antes da troca de imagem.
  - **Motor de Embeddings 100% Local na CPU:** container interno `makima-embed` (alvo ≤ 700 MB RAM, `mem_limit` 1 GB, `healthcheck`, **sem porta em `0.0.0.0`**, só na `dokploy-network`) rodando **`FastEmbed` ONNX** com **`intfloat/multilingual-e5-base` (768 dims)** e volume persistente para o cache do modelo.
    - O `e5-base` **não está na lista nativa** do FastEmbed (a doc 0.9 só lista o `e5-large`, 1024 dims). Ele é registrado com `TextEmbedding.add_custom_model(model="intfloat/multilingual-e5-base", pooling=MEAN, normalization=True, dim=768, sources=<repo HF com ONNX>)`.
    - `int8` só se a versão quantizada mantiver o Recall@5 das perguntas-ouro (diferença ≤ 0,05 contra fp32).
    - **Plano B** nativo: `sentence-transformers/paraphrase-multilingual-mpnet-base-v2` (768, sem prefixos). O `e5-large` fica fora por RAM e latência.
    - API mínima: `POST /embed {"texts": [...], "kind": "query"|"passage"}` → `{"model": ..., "dim": 768, "vectors": [...]}`; `GET /healthz` → `{"status":"ok","model":...}`. O prefixo `query: ` / `passage: ` é aplicado **no serviço** (fonte única).
  - **Busca Híbrida sem Reranker Pesado:** **Reciprocal Rank Fusion (RRF, `k=60`)** sobre 40 candidatos da busca vetorial HNSW (cosseno) + 40 do Full-Text Search (`'portuguese'` no corpo + `'simple'` peso `'A'` em título, seção, tags e autor), seguida de `aplicar_recencia` e `garantir_slot_wiki` (`agents/kurisu/recency.py`).
- **Fluxo 100% Postgres → Postgres:** zero bucket GCS intermediário, zero GitHub Action externa e zero limite de 25 arquivos por lote. Tanto o Cofre (já espelhado em `kurisu_notes` a cada 5 min pelo `notes_git_sync`) quanto os dados dos agentes da Makima são lidos direto do `makima-db` e gravados na tabela `rag_chunks` no mesmo banco.
- **Contrato preservado (decisão central):** a troca de motor é invisível para Hermes, Conselho/Violet, Digest da Kaguya e Perguntar à Kurisu. Ver §5.1 — `score` em [0,1], piso de relevância, `domain=None` para a biblioteca, formato de `fonte`/`uri`.
- **Privacidade por padrão:** as portas externas (`/mcp/rag/`, `/api/rag/search`) só veem o corpus `biblioteca`. O operacional (diário, finanças, pessoas, tarefas, Caderno pessoal) só com opt-in em `RAG_EXTERNAL_CORPORA`. `journal_unsaid` nunca é indexado.
- **Regras Invioláveis da VPS (`/opt/vps_configs/AGENTS.md`):**
  - Cópia prévia em `originais/` antes de editar configs da VPS; **nenhuma porta exposta em `0.0.0.0`**; **nenhum segredo/token** gravado em documentação; **testes e builds sempre com limites de recursos** (`--memory=3g --cpus=2` e banco descartável `--memory=1g --cpus=1`); código comentado em português com type hints e docstrings Google Style.

---

## 2. Mapa de Dados: Novo Cofre (`Obisidan-Knowledge-Base`) + Agentes da Makima

Alinhado à **seção 9 do novo `CLAUDE.md` do Cofre**, ao vocabulário de `90 Sistema/Tags.md` (8 temas, 45 subtemas e facetas `conceito/`, `pessoa/`, `ferramenta/`, `obra/`, `org/`, `tipo/`) e a `agents/kurisu/notes/vault_layout.py`.

> **Pastas de mídia/pessoas/diário:** os nomes `50 Mídia/…`, `60 Pessoas/` e `10 Diário/` só valem depois do rename pelo Caderno + `KURISU_FOLDER_*` (procedimento em `vault_layout.py`). Hoje os padrões ainda são `Filmes`, `Livros`, `Séries`, `Animes`, `Pessoas` e `Notas do dia`. O indexador **nunca** escreve nome de pasta à mão: sempre `vault_layout.folder(...)` / `rag_folders()`.

| Origem no `makima-db` | Corpus | `domain` (tabela) → `domain` devolvido | Regra de Indexação |
|---|---|---|---|
| `kurisu_notes`: `40 Biblioteca/**` (269 notas tratadas) | `biblioteca` | `biblioteca` → `None` | UTF-8 sem BOM → extrai YAML em PT-BR (`titulo`, `tipo`, `tema`, `tags`, `autor`, `url`, `serie`, `ordem`, `cobertura`) → bloco `[!resumo]` + corte por seção `##` (> ~350 palavras: subdivide por `###` e depois por parágrafo; ignora `## Minhas notas` vazia). Cabeçalho: `Título › Seção \| tema \| caminho` |
| `kurisu_notes`: `30 Temas/**` (8 hubs) e `20 Notas/**` | `biblioteca` | `temas` / `notas` → `None` | Corte por `##` com o mesmo cabeçalho canônico |
| `kurisu_notes`: `folder("diario")/**` e notas avulsas válidas (espaço `personal`, sem vínculo em `kurisu_note_entities`) | `operacional` | `caderno` | Notas pessoais fora das pastas excluídas (> 20 chars, sem YAML cru), mesma regra do `export_caderno` atual (`memory/exporters.py:129`) **+ filtro de espaço + filtro de vínculo** |
| **Violet** (`journal_bullets` + `journal_pages`) | `operacional` | `diario` | Reaproveita `export_diario` (`agents/kurisu/memory/exporters.py`) → `UPSERT` por `content_hash`. **`journal_unsaid`, cartas seladas e "Não ditos" ficam fora** |
| **Kaguya** (`tasks` concluídas) | `operacional` | `tarefas` | Reaproveita `export_tarefas` (resumo diário em UTC-3) |
| **Akane, Frieren, Mai, Marin, Komi** (tabelas dos agentes `JOIN` `kurisu_note_entities` + `kurisu_notes`) | `operacional` | `filmes`, `livros`, `series`, `animes`, `pessoas` | **Unificado sem duplicação:** metadados estruturados do banco (nota/rating, diretor/autor, status, datas) + resenha/sessões da nota num único registro por item. A nota vinculada **sai** do domínio `caderno` |
| **Nami** (tabelas financeiras) | `operacional` | `financas` | Resumos mensais de gastos por categoria (sem descrição livre de transação nem conta/cartão), via `SELECT` read-only |
| **Excluídos do RAG:** `00 Inbox/**`, `90 Sistema/**`, `wiki_work/**`, pastas de espaço `work`, `Modelos/**`, `TEste/**`, `Excalidraw/**`, `dev/**`, `.claude/**`, `.trash/**`, `index.md` e `log.md` antigos, `CLAUDE.md`, `AGENTS.md` | — | — | Bloqueados no indexador + `NOTES_GIT_READONLY="00 Inbox, 90 Sistema/Fontes brutas"` para blindar fontes brutas |
| **`wiki/**` legado** | `biblioteca` | `wiki` → `None` | **Continua indexado até ser arquivado** em `90 Sistema/Arquivo/` (Fase 5). Só então sai de `KURISU_RAG_FOLDERS`, para a wiki não sumir dos dois corpora antes da hora |

---

## 3. Arquitetura Ponta-a-Ponta

```mermaid
flowchart TD
    subgraph PG["makima-db (PostgreSQL 15 + pgvector ≥ 0.8)"]
        KN["kurisu_notes (Cofre espelhado a cada 5 min)"]
        AG["Tabelas dos Agentes (Violet, Kaguya, Akane, Frieren, Mai, Marin, Komi, Nami)"]
        RC["rag_chunks (vector(768) HNSW + tsvector PT-BR + tags[] GIN) + rag_sync_runs"]
    end

    subgraph Workers["Indexação & Embeddings (dokploy-network)"]
        IDX["Indexer Incremental (makima-scheduler: diff por content_hash + corte por ##)"]
        EMB["makima-embed:8095 (FastEmbed multilingual-e5-base ONNX)"]
    end

    subgraph Gateways["Camadas de Consumo e Acompanhamento"]
        MK["makima-mcp /mcp/kurisu/ (Hermes + Makima interna) — contrato atual"]
        MR["makima-mcp /mcp/rag/ + /api/rag/search (externo read-only, só biblioteca)"]
        API["makima-web /api/rag/healthz + /api/kurisu/rag/* (painel, JWT)"]
        QMD["CLI scripts/qmd.py (Terminal VPS)"]
    end

    subgraph Consumers["Clientes, Observabilidade & Docs"]
        EXT["claude.ai (Web/Celular) · Claude Code · Antigravity · Gemini CLI · Cursor"]
        AUT["n8n · Atalhos HTTP · Scripts"]
        UI["Webapp & App Android: Painel Memória/RAG em /kurisu"]
        KUMA["Uptime Kuma (na dokploy-network): 4 Monitores"]
        DOC["/opt/vps_configs/10-rag-local/ (simples.md + tecnico.md)"]
    end

    KN & AG --> IDX
    IDX <--> EMB
    IDX --> RC
    RC <--> MK & MR & API & QMD
    EMB <--> MK & MR & API & QMD
    MR --> EXT & AUT
    API --> UI
    EMB & API & IDX & MR -. "healthz + push" .-> KUMA
    PG & Workers & Gateways -. "inventário + runbook" .-> DOC
```

---

## 4. Modelo de Dados (`rag_chunks` e `rag_sync_runs`)

Criado por `scripts/migrate_local_rag.py` (dry-run por padrão, `--apply` grava, idempotente, `CREATE EXTENSION IF NOT EXISTS vector`).

- **`rag_chunks`**:
  - `id BIGSERIAL PRIMARY KEY`
  - `corpus TEXT NOT NULL CHECK (corpus IN ('biblioteca','operacional'))`
  - `domain TEXT NOT NULL` (`'biblioteca'`, `'temas'`, `'notas'`, `'wiki'`, `'caderno'`, `'diario'`, `'tarefas'`, `'filmes'`, `'livros'`, `'series'`, `'animes'`, `'pessoas'`, `'financas'`)
  - `space TEXT NOT NULL DEFAULT 'personal' CHECK (space IN ('personal','work'))` (hoje só `personal` entra; a coluna existe para filtrar sem depender de caminho)
  - `source_ref TEXT NOT NULL` (ex.: `note:<uuid>`, `bullet:<id>`, `movie:<uuid>`, `tarefas-dia:2026-12-12`) — estável em rename/move
  - `chunk_idx INTEGER NOT NULL` (`0..N`, `UNIQUE (source_ref, chunk_idx)`)
  - `note_id TEXT` (FK lógica para `kurisu_notes.id`; abre direto no Caderno e alimenta `notes/ai.py::_rag_ids`)
  - `path TEXT`, `title TEXT`, `section TEXT`, `header TEXT` (`Título › Seção | tema | caminho`)
  - `tema TEXT`, `tipo TEXT`, `autor TEXT`, `url TEXT`, `serie TEXT`, `ordem INTEGER`, `cobertura TEXT`
  - `tags TEXT[] NOT NULL DEFAULT '{}'` (índice GIN)
  - `doc_date DATE` (para `aplicar_recencia`; `NULL` no corpus `biblioteca` para preservar `garantir_slot_wiki`)
  - `content_hash TEXT NOT NULL` (SHA-256 do documento de origem **depois** de normalizar BOM/CRLF)
  - `embed_model TEXT NOT NULL` (ex.: `intfloat/multilingual-e5-base@fp32`; diferente do configurado → reindexa; a busca filtra pelo modelo ativo)
  - `texto TEXT NOT NULL`
  - `search_vec TSVECTOR NOT NULL` — **calculado pelo indexador** no `INSERT/UPDATE` (não pode ser `GENERATED`: `array_to_string` não é `IMMUTABLE`):
    `setweight(to_tsvector('simple', coalesce(header,'') || ' ' || array_to_string(tags,' ') || ' ' || coalesce(autor,'')), 'A') || setweight(to_tsvector('portuguese', texto), 'B')`
  - `embedding vector(768) NOT NULL` (índice `HNSW (embedding vector_cosine_ops)`, `m=16`, `ef_construction=64`)
  - `updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()`
  - Índices extras: `(corpus, domain)`, `(note_id)`, `GIN(search_vec)`, `GIN(tags)`.
- **`rag_sync_runs`**:
  - `id BIGSERIAL PRIMARY KEY`, `started_at TIMESTAMPTZ`, `finished_at TIMESTAMPTZ`, `trigger_source TEXT` (`'scheduler' | 'manual' | 'cli'`), `status TEXT` (`'ok' | 'partial' | 'error'`), `docs_scanned INT`, `docs_inserted INT`, `docs_updated INT`, `docs_deleted INT`, `chunks_total INT`, `duration_ms INT`, `details JSONB` (avisos por nota: BOM, YAML inválido, seção cortada, trava acionada), `error_message TEXT`.
  - Retenção: manter os últimos 500 ciclos (purge no próprio job).
- **Concorrência:** o sync usa `pg_try_advisory_lock` (um ciclo por vez — scheduler e botão "Sincronizar agora" não se atropelam). Upserts em lote de 64 pedaços por chamada ao `makima-embed`.
- **`rag_query_log`** (uma linha por busca; retenção 90 dias):
  - `id BIGSERIAL PRIMARY KEY`, `created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()`
  - `consumer TEXT NOT NULL` (`'hermes' | 'conselho' | 'digest' | 'perguntar' | 'mcp_rag' | 'api_rag' | 'qmd' | 'raio_x' | 'outro'`) — passado como argumento opcional `origem=` às funções de busca; sem ele, `'outro'`
  - `backend TEXT NOT NULL` (`RAG_BACKEND` ativo), `motor TEXT` (`'hibrido' | 'fts' | 'vertex'`), `fn TEXT` (`'base' | 'wiki' | 'biblioteca'`)
  - `query_hash TEXT NOT NULL` (SHA-256 com sal local `RAG_QUERY_SALT`; **nunca o texto da pergunta** — permite contar repetidas sem guardar conteúdo pessoal), `query_len INT`
  - `filters JSONB` (`tema`, `tag`, `domain`, `top_n` — sem texto livre)
  - `latency_ms INT`, `embed_ms INT`, `db_ms INT`
  - `n_trechos INT`, `top_score REAL`, `status TEXT` (`'ok' | 'vazio' | 'indisponivel' | 'erro'`)
  - `shadow JSONB` (só no modo `shadow`: `{jaccard_top5, local_ms, vertex_ms, local_status}`)
  - Índices: `(created_at)`, `(consumer, created_at)`.
  - Gravação **fora do caminho da resposta**: fila em memória (`queue.Queue`, máx. 1.000) + thread que grava em lote a cada 5 s ou 50 linhas. Fila cheia ou banco fora → descarta e incrementa um contador no log (nunca atrasa nem derruba a busca).
- **`rag_query_daily`** (agregado permanente, recalculado pelo job diário para o dia anterior em UTC-3, idempotente):
  - `dia DATE`, `consumer TEXT`, `PRIMARY KEY (dia, consumer)`, `n INT`, `p50_ms INT`, `p95_ms INT`, `pct_vazio REAL`, `pct_fts REAL`, `pct_erro REAL`, `top_score_p50 REAL`, `jaccard_medio REAL` (só shadow).
- **`rag_eval_runs`** (avaliação das perguntas-ouro):
  - `id BIGSERIAL PRIMARY KEY`, `ran_at TIMESTAMPTZ`, `backend TEXT`, `embed_model TEXT`, `n_perguntas INT`, `recall_at5 REAL`, `mrr REAL`, `p95_ms INT`, `misses JSONB` (pergunta-ouro → esperado × o que veio), `trigger_source TEXT` (`'scheduler' | 'manual' | 'cli'`).
  - As perguntas-ouro ficam em `tests/fixtures/rag_golden.yaml` (escritas pelo Gustavo, versionadas no Git). Elas **são** texto, mas é o próprio Gustavo quem decide o que entra ali.
- Atualizar `docs/referencia/POSTGRES.md` com as cinco tabelas (coluna a coluna).

---

## 5. Portas de Consumo (Hermes, Violet, Kaguya, Claude, Gemini, IDEs e REST)

### 5.1 Contrato com os consumidores atuais (não pode quebrar)

`agents/kurisu/rag_local/search.py` devolve trechos no **mesmo formato** que `tools._consultar_corpus` devolve hoje, e `buscar_na_base` / `buscar_na_wiki` só escolhem o motor por `RAG_BACKEND`:

| Campo | Regra no motor local | Quem depende |
|---|---|---|
| `score` | cosseno do pedaço, em **[0,1]** (RRF só ordena). Brutos em `scores = {cosseno, bm25, rrf}` | `recency.aplicar_recencia` (faixas de 0,02 — com RRF cru ~0,016 tudo cairia na mesma faixa) |
| piso | `KURISU_RELEVANCE_THRESHOLD` aplicado ao cosseno (valor calibrado no shadow); nada acima → `status="vazio"` | `counsel._precisa_busca_web`, Hermes ("não sei") |
| `domain` | `None` para corpus `biblioteca`; nome do domínio para o operacional. A pasta vai em `subdomain` | `recency.garantir_slot_wiki` |
| `doc_date` | `None` na biblioteca; data local UTC-3 no operacional | `aplicar_recencia` |
| `fonte` | `"<Título>.md"` (uma por nota); Caderno: `AAAA-MM-DD__note-<id>.md` | `violet_ai._pagina`, `titulo_da_fonte`, `penalizar_repetidas`, `notes/ai.py::rag_note_id` |
| `uri` | `kurisu://<path>#<chunk_idx>` (uma por pedaço) | `violet_ai.merge_trechos`, `counsel` (dedup) |
| extras | `note_id`, `section`, `header`, `url`, `tema`, `tags`, `autor`, `cobertura`, `motor` | Raio-X, `/mcp/rag/`, Perguntar |

- `notes/ai.py::_rag_ids` passa a checar `RAG_BACKEND` (não `VERTEX_RAG_CORPUS`) e usa `note_id` quando presente, caindo para `rag_note_id(fonte)` no modo `vertex`.
- **Modo `shadow`:** a chamada local roda em `ThreadPoolExecutor` com timeout de 2 s, depois de devolver a resposta do Vertex; loga `rag_shadow` com Jaccard do top-5 (`note_id`/`source_ref`) e latências. O `makima-mcp` já isola domínios lentos (comentário em `mcp_servers/makima/app.py`) — o shadow não pode bloquear o event loop.
- **Registro de cada busca:** `buscar_na_base`/`buscar_na_wiki`/tools de `/mcp/rag/`/REST/`qmd`/Raio-X passam por `agents/kurisu/rag_local/querylog.py::registrar(...)` (fila + gravação em lote, ver §4), em **todos** os modos — inclusive `vertex`, para ter linha de base antes do cutover. O shadow grava Jaccard e latências no campo `shadow` da mesma linha (o log de container `rag_shadow` fica só como reserva).
- **Teste de contrato:** `tests/agents/test_kurisu_rag_contract.py` roda os cenários de `test_kurisu_counsel.py`, `test_kurisu_memoria.py` e `test_kurisu_ai.py` com um fake do motor local, além de um caso "modo local" para o Digest da Kaguya.

### 5.2 Hermes & Makima Interna (`/mcp/kurisu/`, Caderno, Violet, Kaguya)

`buscar_na_base` e `buscar_na_wiki` (`agents/kurisu/tools.py`) e `agents/kurisu/notes/ai.py::_rag_ids` usam o motor local controlado por `RAG_BACKEND=vertex | shadow | local`. As skills do Hermes (`hermes/skills/kurisu-conhecimento/SKILL.md`) e do claude.ai (`claude_ai/skills/kurisu*`) não mudam de tool, só o texto que cita "Vertex".

### 5.3 Portas externas somente-leitura (no host `makima-mcp`)

Tudo em `https://mcp.gusstavo42-vps.cloud`, atrás do mesmo `BearerAuthMiddleware` (`mcp_servers/makima/auth.py`): `MAKIMA_MCP_EXTERNAL_TOKENS` + `rag` em `MAKIMA_MCP_EXTERNAL_DOMAINS`. **Acrescentar** `rag` ao valor atual, sem trocar a lista.

1. **Domínio MCP `/mcp/rag/`** — entra em `mcp_servers/makima/registry.py` como domínio próprio (fora do agregado `/mcp/makima`, que já tem `kurisu_buscar_na_base`):
   - `rag_search(query, tema=None, tag=None, domain=None, top_n=5)`
   - `rag_search_biblioteca(query, tema=None, tag=None, tipo=None, top_n=5)`
   - `rag_read_note(path_or_title, section=None)` — só notas dentro de `KURISU_RAG_FOLDERS`; fora disso → `forbidden`
   - `rag_list_tags_and_themes()`
   - Todas com `ToolAnnotations(readOnlyHint=True)`, `top_n ≤ 10` e texto por pedaço cortado em ~1.500 chars (não estoura contexto).
   - Corpora visíveis: `RAG_EXTERNAL_CORPORA` (padrão `biblioteca`). `domain` de corpus não liberado → resultado vazio.
2. **REST `POST /api/rag/search`** — `Route` no `app.py` do `makima-mcp`. `_domain_from_path` passa a mapear `/api/rag/*` → `rag` (teste no `test_mcp_auth`). Mesmo payload das tools: `{status, trechos, mensagem, latency_ms}`.
3. **CLI `python -m scripts.qmd`** — local, acessa os dois corpora.
- Clientes suportados: **claude.ai (Web, App Celular e Desktop)**, **Claude Code**, **Antigravity (`agy`)**, **Gemini CLI** (`httpUrl`), **Cursor**, **VS Code Copilot** e **Codex CLI**.

### 5.4 Internas do webapp (`makima-web`)

- `GET /api/rag/healthz` — sem auth, só para a rede interna (Kuma): `{status, pgvector, total_chunks, embed, last_sync_age_s}`. Nada de texto de nota.
- `/api/kurisu/rag/{status,sync,inspect,performance,eval}` — JWT do webapp (mesmo `deps.py` do resto), alimenta o painel. `inspect` devolve os scores brutos; `performance?dias=7|30` lê `rag_query_daily` (+ o dia corrente de `rag_query_log`); `eval` lista `rag_eval_runs` e dispara uma avaliação manual.
- Atualizar `webapp/docs/API.md`.

---

## 6. Frontend de Acompanhamento em `/kurisu` e Uptime Kuma

### Painel "Memória RAG" em `/kurisu` (`RagDialog.tsx`, 4 abas)
Segue o fluxo **`impeccable` + `makima-design-system`** (obrigatório no repo): `impeccable context --target webapp/frontend/src/pages/kurisu`, comando `shape`/`craft` para a superfície nova, verificação com `impeccable detect`, `npm run audit:design`, `npm test`, claro/escuro e celular < 640 px, e fechamento em `src/design/conformance.json`. Componentes do Design System (`Modal`, `Tabs`, `Button`, `Field`), espelhando `components/SyncDialog.tsx` + `SyncChip.tsx`:
1. **Aba Saúde & Cobertura:** status do `makima-embed` + modo ativo (`shadow`/`local`), último sync, botões *"Sincronizar agora"* e *"Reindexar tudo"* (com confirmação), placar de documentos × pedaços (`##`) por origem e lista clicável de avisos/pendências (BOM, YAML inválido, seção cortada).
2. **Aba Testar Busca (Raio-X):** busca híbrida pura (alvo < 60 ms, sem LLM) com filtros de `Corpus`, `Tema` e `Domínio`, mostrando pedaços `##`, scores Semântico / BM25 / RRF, latência em `ms` e links para abrir a nota no Caderno ou o vídeo no YouTube/Drive.
3. **Aba Atividade:** histórico dos últimos ciclos de `rag_sync_runs`.
4. **Aba Desempenho:** período 7/30 dias; gráficos por dia de p50/p95 (linha), volume por consumidor (barras empilhadas), taxa de `vazio` e de queda para `fts`, distribuição do melhor score (ajuda a recalibrar o piso), histórico do Recall@5 semanal com as perguntas que erraram na última avaliação e botão *"Avaliar agora"*. No modo `shadow`, mostra também o Jaccard médio diário e a latência Vertex × local (o critério de cutover fica visível). Gráficos com o `StatsPage`/componentes de gráfico do Design System.

### Avisos na Central de Avisos (spec 078)
Dois tipos novos em `notifications/kinds.py` (agente `kurisu`, curtos, canal padrão só a Central), gravados com `notifications.store.record`:
- **`kurisu_rag_qualidade`** — pelo job semanal: Recall@5 < 0,8 ou queda > 0,1 contra a avaliação anterior. Corpo: o número, as perguntas que erraram e o link para a aba Desempenho.
- **`kurisu_rag_desempenho`** — pelo job diário: p95 do dia > 300 ms, `fts` > 5% (embed fora do ar) ou `erro` > 1%. No máximo um aviso por tipo por dia.

### 4 Monitores no Uptime Kuma (`infra-kuma-uptime-ctpuhq` / `https://kuma.gusstavo42-vps.cloud`)
> Os monitores 1 e 2 usam nomes internos do Docker: o container do Kuma **precisa estar na `dokploy-network`** (conferir antes; se não estiver, ligar a rede no Dokploy e registrar em `07-monitoramento/`).
1. **RAG · Motor de Embeddings (`HTTP - JSON Query`, 60s):** `http://makima-embed:8095/healthz` → `$.status == "ok"`.
2. **RAG · Saúde do Índice (`HTTP - JSON Query`, 120s):** `http://makima-web:8080/api/rag/healthz` → `$.status == "ok"` (`pgvector` + `total_chunks > 0` + `makima-embed` + último sync < 2 h).
3. **RAG · Sync Dead Man's Switch (`Push Monitor`, intervalo 2 h):** `UPTIME_PUSH_RAG_SYNC` acionado por `scheduler/jobs.py::ping_monitor` ao fim de cada ciclo com sucesso.
4. **RAG · MCP Externo (`HTTPS`, 120s):** `https://mcp.gusstavo42-vps.cloud/mcp/rag/` — aceitar `401` como "no ar" (sem token no monitor; nada de segredo no Kuma).

---

## 7. Fases de Implementação

### Fase 1 (#923) — `pgvector`, Serviço `makima-embed` e Envs
- (Já feito: `vault_layout.py` está na `master` — commit `978fa23`.)
- **Verificar o modelo:** spike em container limitado (`--memory=3g --cpus=2`) com `add_custom_model` do `e5-base` (fp32 e int8), medindo RAM, latência por lote e Recall@5 nas perguntas-ouro (`tests/fixtures/rag_golden.yaml`, 20 perguntas escritas pelo Gustavo). Decidir e5-base fp32 / int8 / plano B antes de seguir.
- Configurar `KURISU_RAG_FOLDERS`, `KURISU_CADERNO_EXTRA_EXCLUDED`, `NOTES_GIT_READONLY`, `KURISU_FOLDER_*` (se as pastas do Cofre já foram renomeadas pelo Caderno) e `space = 'work'` para `wiki_work` em `kurisu_folder_prefs`. `wiki` **não** entra em `EXTRA_EXCLUDED` ainda.
- Backup manual → trocar `makima-db` para `pgvector/pgvector:pg15` no Dokploy → conferir versão do pgvector → `scripts/migrate_local_rag.py --apply`.
- Criar o microserviço `makima-embed` no `docker-compose.yml` (`healthcheck`, `mem_limit`, volume de cache, sem `ports:`).

### Fase 2 (#924) — Parser por `##` (§9), Indexador Postgres→Postgres e Exporters Unificados
- Implementar `agents/kurisu/rag_local/` (`parser.py` e `chunker.py` **puros** com doctest; `embeddings.py` cliente HTTP do `makima-embed`; `indexer.py` com advisory lock, diff por `content_hash`, trava ≤ 50% reaproveitando a lógica de `memory/sync.py::_PRUNE_LIMITE`).
- Exporters: reaproveitar `export_diario` e `export_tarefas`; `export_caderno` ganha filtro de espaço e de vínculo em `kurisu_note_entities`; novos `financas` e unificados `filmes`, `livros`, `series`, `animes`, `pessoas`.
- Registrar job `sync_local_rag` (a cada 30 min) no `scheduler/registry.py`, com `ping_monitor("UPTIME_PUSH_RAG_SYNC")`, e rodar o backfill inicial (alvo < 30 min).
- Rodar `scripts/eval_local_rag.py` logo após o backfill (primeiro Recall@5 do motor local) e uma vez com `RAG_BACKEND=vertex` (linha de base do Vertex).

### Fase 3 (#925) — Motor Híbrido RRF, Modo `shadow` e Portas Universais (`/mcp/rag/` + REST + `qmd`)
- Implementar `agents/kurisu/rag_local/search.py` obedecendo o contrato da §5.1 e plugar em `tools.py` + `notes/ai.py` com `RAG_BACKEND`.
- Montar `/mcp/rag/` em `mcp_servers/makima/registry.py`, `POST /api/rag/search` no `makima-mcp` (+ `_domain_from_path`), `GET /api/rag/healthz` e `/api/kurisu/rag/*` no webapp, e CLI `scripts/qmd.py`.
- Observabilidade: `rag_local/querylog.py` (fila + lote), `rag_local/metrics.py` (agregação diária e avaliação, puros onde der), `scripts/eval_local_rag.py`, jobs `rag_daily_metrics` (todo dia 00:15, agrega + purge de 90 dias + aviso de desempenho) e `rag_weekly_eval` (`weekly_at("sun", 6, 0)`, avaliação + aviso de qualidade) e os 2 tipos em `notifications/kinds.py`.
- Testes `pytest` sempre em container com `--memory=3g --cpus=2`: puros (parser/chunker/RRF/agregação/Recall@5), banco (`pgvec-test`), contrato (`test_kurisu_rag_contract.py`), auth (`/mcp/rag/`, `/api/rag/search`, corpus operacional bloqueado), "zero GCP" no modo `local`, e querylog (sem texto da pergunta na tabela; fila cheia/banco fora não afetam a busca; overhead < 2 ms).
- Ligar `RAG_BACKEND=shadow` em produção.

### Fase 4 (#926) — Painel Visual "Memória RAG" em `/kurisu`
- Implementar `RagDialog.tsx` (4 abas, incluindo *Desempenho*) + chip no `KurisuShell.tsx` pelo fluxo Impeccable/Design System e testes Vitest (em container limitado). O chip fica em alerta quando há aviso `kurisu_rag_*` não lido.

### Fase 5 (#927) — Uptime Kuma, Cutover `RAG_BACKEND=local`, Conexão Externa e Limpeza do Cofre
- Criar os 4 monitores no Uptime Kuma + `UPTIME_PUSH_RAG_SYNC` (Kuma na `dokploy-network`).
- Calibrar `KURISU_RELEVANCE_THRESHOLD` com a distribuição do melhor score em `rag_query_log` (aba Desempenho) e conferir o Recall@5 local ≥ o do Vertex. Virar `RAG_BACKEND=local` quando bater o critério (Jaccard ≥ 0,6, p95 < 150 ms em 7 dias, perguntas-ouro aprovadas).
- Acrescentar `rag` em `MAKIMA_MCP_EXTERNAL_DOMAINS` + path `/mcp/rag` e `/api/rag` no Dokploy/Traefik, e validar clientes externos (incluindo o teste de que o operacional não aparece).
- Arquivar `wiki/` legado em `90 Sistema/Arquivo/` pelo Caderno; só então tirar `wiki` de `KURISU_RAG_FOLDERS`.
- **14 dias após o cutover** sem rollback: desligar `sync_kurisu` (Vertex) no `scheduler/registry.py`, marcar `scripts/sync_kurisu_{wiki,memory}.py` e `setup_kurisu_rag.py` como legados (não apagar ainda) e remover `VERTEX_RAG_CORPUS*` do Dokploy. Daí em diante, rollback = voltar ao `shadow` desligado + reindex local.

### Fase 6 (#928) — Documentação Completa em `/opt/vps_configs` e no Repositório
- Criar `/opt/vps_configs/10-rag-local/{originais,simples.md,tecnico.md}` seguindo `/opt/vps_configs/AGENTS.md` (zero segredos).
- Atualizar `07-monitoramento/`, `08-banco-de-dados/` e os 5 arquivos transversais (`CHANGELOG.md`, `INVENTARIO.md`, `CONTEXTO-IA.md`, `README.md`, `GLOSSARIO.md`).
- Atualizar `agents/kurisu/AGENTS.md`, `mcp_servers/makima/AGENTS.md`, `scheduler/AGENTS.md`, `docs/referencia/AUTENTICACAO_MCP_LLMS.md`, `docs/referencia/POSTGRES.md`, `webapp/docs/API.md`, `webapp/docs/FRONTEND.md`, a árvore do `AGENTS.md` raiz, as skills da Kurisu (Hermes e claude.ai) e o `ROADMAP.md`.
