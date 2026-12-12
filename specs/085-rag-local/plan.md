# Plano Mestre — Spec 085: RAG Local Universal na VPS (Makima + Cofre PT-BR + Multi-LLM + Front + Kuma + `vps_configs`)

> **Status**: Planejado  
> **Data**: 2026-12-12  
> **Acompanhamento na Kaguya**: Tarefa-mãe **#922** e subtarefas **#923–#928** (lista **VPS & Projetos**, `project_id=50`). Nunca marcar subtarefas como concluídas automaticamente — quem conclui é o Gustavo; ao finalizar cada entrega, atualizar a descrição via `update_task` com o bloco "Feito".

---

## 1. Visão Geral e Decisões Arquiteturais

- **Infraestrutura na VPS (4 vCPU AMD EPYC / 16 GB RAM / 200 GB SSD):**
  - **Banco Vetorial + Lexical:** `pgvector` no próprio `makima-db` (`postgres:15` → `pgvector/pgvector:pg15` no Dokploy, mesmo volume PG 15, sem dump/restore, já coberto pelo `scripts/backup_postgres.py` diário das 03:00 BRT no GCS).
  - **Motor de Embeddings 100% Local na CPU:** container interno `makima-embed` (~350–500 MB RAM, com `healthcheck`, limite de memória e **sem porta em `0.0.0.0`**, restrito à rede interna) rodando **`FastEmbed` ONNX `int8`** com **`intfloat/multilingual-e5-base` (768 dims)** e volume persistente para cache do modelo.
  - **Busca Híbrida sem Reranker Pesado:** **Reciprocal Rank Fusion (RRF)** combinando busca vetorial HNSW (cosseno) + Full-Text Search (`tsvector` `'portuguese'` no corpo + `'simple'` peso `'A'` em título, seção, tags e autor), seguida de `aplicar_recencia` e `garantir_slot_wiki` (`agents/kurisu/recency.py`).
- **Fluxo 100% Postgres → Postgres:** zero bucket GCS intermediário, zero GitHub Action externa e zero limite de 25 arquivos por lote. Tanto o Cofre (já espelhado em `kurisu_notes` a cada 5 min pelo `notes_git_sync`) quanto os dados dos agentes da Makima são lidos direto do `makima-db` e gravados na tabela `rag_chunks` no mesmo banco.
- **Regras Invioláveis da VPS (`/opt/vps_configs/AGENTS.md`):**
  - Cópia prévia em `originais/` antes de editar configs da VPS; **nenhuma porta exposta em `0.0.0.0`**; **nenhum segredo/token** gravado em documentação; **testes e builds sempre com limites de recursos** (`--memory=3g --cpus=2` e banco descartável `--memory=1g --cpus=1`); código comentado em português com type hints e docstrings Google Style.

---

## 2. Mapa de Dados: Novo Cofre (`Obisidan-Knowledge-Base`) + Agentes da Makima

Alinhado à **seção 9 do novo `CLAUDE.md` do Cofre**, ao vocabulário de `90 Sistema/Tags.md` (8 temas, 45 subtemas e facetas `conceito/`, `pessoa/`, `ferramenta/`, `obra/`, `org/`, `tipo/`) e a `agents/kurisu/notes/vault_layout.py`:

| Origem no `makima-db` | Corpus | `domain` | Regra de Indexação |
|---|---|---|---|
| `kurisu_notes`: `40 Biblioteca/**` (269 notas tratadas) | `biblioteca` | `biblioteca` | UTF-8 sem BOM → extrai YAML em PT-BR (`titulo`, `tipo`, `tema`, `tags`, `autor`, `url`, `serie`, `ordem`, `cobertura`) → bloco `[!resumo]` + corte por seção `##` (divide em `###` só se > 700 palavras; ignora `## Minhas notas` vazia). Cabeçalho: `Título › Seção \| tema \| caminho` |
| `kurisu_notes`: `30 Temas/**` (8 hubs) e `20 Notas/**` | `biblioteca` | `temas` / `notas` | Corte por `##` com o mesmo cabeçalho canônico `Título › Seção \| tema \| caminho` |
| `kurisu_notes`: `10 Diário/**` e notas avulsas válidas | `operacional` | `caderno` | Notas pessoais fora das pastas excluídas (> 20 chars, sem YAML cru) |
| **Violet** (`journal_bullets` + `journal_pages`) | `operacional` | `diario` | `SELECT` direto do Postgres (`agents/kurisu/memory/exporters.py`) → `UPSERT` por `content_hash` |
| **Kaguya** (`tasks` concluídas) | `operacional` | `tarefas` | Resumo diário em UTC-3 direto do Postgres → `UPSERT` por `content_hash` |
| **Akane, Frieren, Mai, Marin, Komi** (tabelas dos agentes `JOIN` `kurisu_note_entities` + `kurisu_notes` em `50 Mídia/` e `60 Pessoas/`) | `operacional` | `filmes`, `livros`, `series`, `animes`, `pessoas` | **Unificado sem duplicação:** junta metadados estruturados do banco (nota/rating, diretor/autor, status, datas) + resenha/sessões da nota do Cofre num único registro por item |
| **Nami** (tabelas financeiras) | `operacional` | `financas` | Resumos datados de gastos/categorias via `SELECT` read-only no Postgres |
| **Excluídos do RAG:** `00 Inbox/**`, `90 Sistema/**`, `wiki/**` (legado), `wiki_work/**`, `Modelos/**`, `TEste/**`, `Excalidraw/**`, `dev/**`, `.claude/**`, `.trash/**`, `index.md` e `log.md` antigos, `CLAUDE.md`, `AGENTS.md` | — | — | Bloqueados no indexador + `NOTES_GIT_READONLY="00 Inbox, 90 Sistema/Fontes brutas"` para blindar fontes brutas |

---

## 3. Arquitetura Ponta-a-Ponta

```mermaid
flowchart TD
    subgraph PG["makima-db (PostgreSQL 15 + pgvector)"]
        KN["kurisu_notes (Cofre espelhado a cada 5 min)"]
        AG["Tabelas dos Agentes (Violet, Kaguya, Akane, Frieren, Mai, Marin, Komi, Nami)"]
        RC["rag_chunks (vector(768) HNSW + tsvector PT-BR + tags[] GIN) + rag_sync_runs"]
    end

    subgraph Workers["Indexação & Embeddings (dokploy-network)"]
        IDX["Indexer Incremental (diff por content_hash + corte por ##)"]
        EMB["makima-embed:8095 (FastEmbed multilingual-e5-base ONNX int8)"]
    end

    subgraph Gateways["Camadas de Consumo e Acompanhamento"]
        MK["makima-mcp /mcp/kurisu/ (Hermes + Makima interna)"]
        MR["makima-mcp /mcp/rag/ (Read-Only externo: 4 tools)"]
        API["makima-web /api/rag/* (REST externo + API do Painel /kurisu)"]
        QMD["CLI scripts/qmd.py (Terminal VPS)"]
    end

    subgraph Consumers["Clientes, Observabilidade & Docs"]
        EXT["claude.ai (Web/Celular) · Claude Code · Antigravity · Gemini CLI · Cursor"]
        AUT["n8n · Atalhos HTTP · Scripts"]
        UI["Webapp & App Android: Painel Memória/RAG em /kurisu"]
        KUMA["Uptime Kuma (Dokploy): 4 Monitores"]
        DOC["/opt/vps_configs/10-rag-local/ (simples.md + tecnico.md)"]
    end

    KN & AG --> IDX
    IDX <--> EMB
    IDX --> RC
    RC <--> MK & MR & API & QMD
    EMB <--> MK & MR & API & QMD
    MR --> EXT
    API --> AUT & UI
    EMB & API & IDX & MR -. "healthz + push" .-> KUMA
    PG & Workers & Gateways -. "inventário + runbook" .-> DOC
```

---

## 4. Modelo de Dados (`rag_chunks` e `rag_sync_runs`)

- **`rag_chunks`**:
  - `id BIGSERIAL PRIMARY KEY`
  - `corpus TEXT NOT NULL` (`'biblioteca'` | `'operacional'`)
  - `domain TEXT NOT NULL` (`'biblioteca'`, `'temas'`, `'notas'`, `'caderno'`, `'diario'`, `'tarefas'`, `'filmes'`, `'livros'`, `'series'`, `'animes'`, `'pessoas'`, `'financas'`)
  - `source_ref TEXT NOT NULL` (ex.: `note:<uuid>`, `bullet:<id>`, `movie:<uuid>`, `tarefas-dia:2026-12-12`)
  - `chunk_idx INTEGER NOT NULL` (`0..N`, `UNIQUE (source_ref, chunk_idx)`)
  - `note_id TEXT` (FK opcional/lógica para `kurisu_notes.id` para abrir direto no Caderno)
  - `path TEXT`, `title TEXT`, `section TEXT`, `header TEXT` (`Título › Seção | tema | caminho`)
  - `tema TEXT`, `tipo TEXT`, `autor TEXT`, `url TEXT`, `serie TEXT`, `ordem INTEGER`, `cobertura TEXT`
  - `tags TEXT[] NOT NULL DEFAULT '{}'` (índice GIN)
  - `doc_date DATE` (para `aplicar_recencia`; `NULL` no corpus `biblioteca` curado para preservar `garantir_slot_wiki`)
  - `content_hash TEXT NOT NULL` (SHA-256 do documento de origem para diff incremental)
  - `texto TEXT NOT NULL`
  - `search_vec TSVECTOR` (`setweight(to_tsvector('simple', coalesce(header,'') || ' ' || array_to_string(tags,' ') || ' ' || coalesce(autor,'')), 'A') || setweight(to_tsvector('portuguese', texto), 'B')`)
  - `embedding vector(768) NOT NULL` (índice `HNSW (embedding vector_cosine_ops)`)
  - `updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()`
- **`rag_sync_runs`**:
  - `id BIGSERIAL PRIMARY KEY`, `started_at TIMESTAMPTZ`, `finished_at TIMESTAMPTZ`, `trigger_source TEXT` (`'scheduler' | 'manual' | 'cli'`), `status TEXT` (`'ok' | 'partial' | 'error'`), `docs_scanned INT`, `docs_inserted INT`, `docs_updated INT`, `docs_deleted INT`, `chunks_total INT`, `duration_ms INT`, `details JSONB`, `error_message TEXT`.

---

## 5. Portas de Consumo Externo (Claude, Gemini, Hermes, IDEs e REST)

1. **Domínio MCP Somente-Leitura `/mcp/rag/` (`https://mcp.gusstavo42-vps.cloud/mcp/rag/`):**
   - Autenticado por `MAKIMA_MCP_EXTERNAL_TOKENS` com `rag` em `MAKIMA_MCP_EXTERNAL_DOMAINS` (`mcp_servers/makima/auth.py`).
   - **4 tools enxutas e 100% read-only**:
     - `rag_search(query, tema=None, tag=None, domain=None, top_n=5)`
     - `rag_search_biblioteca(query, tema=None, tag=None, tipo=None, top_n=5)`
     - `rag_read_note(path_or_title, section=None)`
     - `rag_list_tags_and_themes()`
   - Clientes suportados: **claude.ai (Web, App Celular e Desktop)**, **Claude Code**, **Antigravity (`agy`)**, **Gemini CLI** (`httpUrl`), **Cursor**, **VS Code Copilot** e **Codex CLI**.
2. **Hermes & Makima Interna (`/mcp/kurisu/`, Caderno, Violet, Kaguya):**
   - `buscar_na_base` e `buscar_na_wiki` (`agents/kurisu/tools.py`) e `agents/kurisu/notes/ai.py::_rag_ids` usam o motor local controlado por `RAG_BACKEND=vertex | shadow | local`.
3. **API REST JSON (`POST /api/rag/search`) & CLI (`python -m scripts.qmd`):**
   - Endpoint REST autenticado por Bearer token para **n8n**, atalhos do celular e scripts HTTP, mais CLI rápido via SSH.

---

## 6. Frontend de Acompanhamento em `/kurisu` e Uptime Kuma

### Painel "Memória RAG" em `/kurisu` (`RagDialog.tsx`)
Integrado ao Design System (`Modal`, `Tabs`, `Button`, `Field`, espelhando `SyncDialog.tsx`):
1. **Aba Saúde & Cobertura:** status do `makima-embed` + modo ativo (`shadow`/`local`), último sync, botões *"Sincronizar agora"* e *"Reindexar tudo"*, placar de documentos × pedaços (`##`) por origem e lista clicável de avisos/pendências (BOM, YAML inválido).
2. **Aba Testar Busca (Raio-X):** busca híbrida pura (~40 ms, sem LLM) com filtros de `Corpus`, `Tema` e `Domínio`, mostrando pedaços `##`, scores Semântico / BM25 / RRF, latência em `ms` e links para abrir a nota no Caderno ou o vídeo no YouTube/Drive.
3. **Aba Atividade:** histórico dos últimos ciclos de `rag_sync_runs`.

### 4 Monitores no Uptime Kuma (`infra-kuma-uptime-ctpuhq` / `https://kuma.gusstavo42-vps.cloud`)
1. **RAG · Motor de Embeddings (`HTTP - JSON Query`, 60s):** `http://makima-embed:8095/healthz` → `$.status == "ok"`.
2. **RAG · Saúde do Índice (`HTTP - JSON Query`, 120s):** `http://makima-web:8080/api/rag/healthz` → `$.status == "ok"` (`pgvector` + `total_chunks > 0` + `makima-embed` + sem fila travada).
3. **RAG · Sync Dead Man's Switch (`Push Monitor`):** `UPTIME_PUSH_RAG_SYNC` acionado por `scheduler/jobs.py::ping_monitor`.
4. **RAG · MCP Externo (`HTTPS`, 120s):** `https://mcp.gusstavo42-vps.cloud/mcp/rag/`.

---

## 7. Fases de Implementação

### Fase 1 (#923) — Alinhamento do Repositório, `pgvector` e Serviço `makima-embed`
- Atualizar `/opt/makima_personal_agent` com `origin/master` (trazendo `vault_layout.py` sem perder arquivos locais).
- Configurar `KURISU_RAG_FOLDERS`, `KURISU_CADERNO_EXTRA_EXCLUDED`, `NOTES_GIT_READONLY` e `space = 'work'` para `wiki_work` em `kurisu_folder_prefs`.
- Atualizar `makima-db` no Dokploy para `pgvector/pgvector:pg15` e criar `scripts/migrate_local_rag.py`.
- Criar o microserviço `makima-embed` no `docker-compose.yml` (FastEmbed ONNX `int8`, `healthcheck`, limite de memória, sem `0.0.0.0`).

### Fase 2 (#924) — Parser por `##` (§9), Indexador Postgres→Postgres e Exporters Unificados
- Implementar `agents/kurisu/rag_local/` (`parser.py`, `chunker.py`, `embeddings.py`, `indexer.py`).
- Implementar exporters unificados dos agentes (`diario`, `tarefas`, `financas` e `JOIN` sem duplicação para `filmes`, `livros`, `series`, `animes`, `pessoas` via `kurisu_note_entities`).
- Registrar job incremental no `makima-scheduler` e rodar backfill inicial.

### Fase 3 (#925) — Motor Híbrido RRF, Modo `shadow` e Portas Universais (`/mcp/rag/` + REST + `qmd`)
- Implementar `agents/kurisu/rag_local/search.py` e plugar em `tools.py` + `notes/ai.py` com `RAG_BACKEND`.
- Montar `/mcp/rag/` em `mcp_servers/makima/registry.py`, rotas `/api/rag/*` e `/api/kurisu/rag/*`, e CLI `scripts/qmd.py`.
- Adicionar testes `pytest` rodando sempre com `--memory=3g --cpus=2`.

### Fase 4 (#926) — Painel Visual "Memória RAG" em `/kurisu`
- Implementar `RagDialog.tsx` e integração em `KurisuShell.tsx` + testes Vitest.

### Fase 5 (#927) — Uptime Kuma, Cutover `RAG_BACKEND=local`, Conexão Externa e Limpeza do Cofre
- Criar os 4 monitores no Uptime Kuma + `UPTIME_PUSH_RAG_SYNC`.
- Virar `RAG_BACKEND=local`, liberar `rag` em `MAKIMA_MCP_EXTERNAL_DOMAINS` + path `/mcp/rag` no Dokploy e validar clientes externos.
- Arquivar `wiki/` legado em `90 Sistema/Arquivo/` pelo Caderno e desativar sync antigo do Vertex AI RAG.

### Fase 6 (#928) — Documentação Completa em `/opt/vps_configs` e no Repositório
- Criar `/opt/vps_configs/10-rag-local/{originais,simples.md,tecnico.md}` seguindo `/opt/vps_configs/AGENTS.md` (zero segredos).
- Atualizar `07-monitoramento/`, `08-banco-de-dados/` e os 5 arquivos transversais (`CHANGELOG.md`, `INVENTARIO.md`, `CONTEXTO-IA.md`, `README.md`, `GLOSSARIO.md`).
- Atualizar `agents/kurisu/AGENTS.md`, `mcp_servers/makima/AGENTS.md`, `scheduler/AGENTS.md`, `docs/referencia/AUTENTICACAO_MCP_LLMS.md` e `ROADMAP.md`.
