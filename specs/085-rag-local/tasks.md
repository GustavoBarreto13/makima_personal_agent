# Tasks: RAG Local Universal na VPS (085)

Fonte da verdade do andamento: tarefa **#922** na Kaguya (lista **"VPS & Projetos"**, `project_id=50`) e suas filhas **#923–#928**. Este arquivo espelha a estrutura; quem marca como concluído na Kaguya é o Gustavo.

- [~] **Fase 1 (#923)** — Infraestrutura (o `vault_layout.py` já está na `master`):
  - spike do modelo em container limitado: `multilingual-e5-base` via `add_custom_model`, fp32 × int8 × plano B `paraphrase-multilingual-mpnet-base-v2`, medindo RAM, latência e Recall@5 nas 20 perguntas-ouro (`tests/fixtures/rag_golden.yaml`);
  - envs de escopo/blindagem (`KURISU_RAG_FOLDERS` ainda com `wiki`, `KURISU_CADERNO_EXTRA_EXCLUDED`, `NOTES_GIT_READONLY`, `KURISU_FOLDER_*` se houve rename, `wiki_work` com `space='work'`);
  - backup manual → `makima-db` para `pgvector/pgvector:pg15` (pgvector ≥ 0.8) → `scripts/migrate_local_rag.py` (`rag_chunks` com `space`/`embed_model`/`search_vec` preenchido pelo indexador + `rag_sync_runs` + `rag_query_log` + `rag_query_daily` + `rag_eval_runs` + HNSW/GIN);
  - serviço interno `makima-embed` (`healthcheck`, `mem_limit`, sem `ports:`).
  > **Entregue no código (branch `claude/spec-085-3bf0b8`):** `scripts/migrate_local_rag.py`, `services/makima_embed/` e o serviço `embed` no `docker-compose.yml`. **Falta (depende da VPS/Gustavo):** spike do modelo (RAM/latência/Recall), backup + troca da imagem do `makima-db`, envs no Dokploy e `--apply` da migração.
- [~] **Fase 2 (#924)** — Parser & Indexação Postgres→Postgres:
  - `agents/kurisu/rag_local/{parser,chunker,embeddings,indexer}.py`: UTF-8 sem BOM, frontmatter PT-BR, corte por `##` (subdivide acima de ~350 palavras), cabeçalho `Título › Seção | tema | caminho`, descarte de `## Minhas notas` vazia;
  - diff por `content_hash`, advisory lock e trava ≤ 50%;
  - exporters sem duplicação: `diario`, `tarefas`, `financas`, `caderno` (sem notas `work` nem notas vinculadas em `kurisu_note_entities`) e unificados `filmes`/`livros`/`series`/`animes`/`pessoas`. Sem `journal_unsaid`;
  - job `sync_local_rag` no `makima-scheduler` com `ping_monitor("UPTIME_PUSH_RAG_SYNC")` e backfill inicial (< 30 min).
  > **Entregue no código (branch `claude/spec-085-3bf0b8`):** `rag_local/{config,parser,chunker,embeddings,exporters,indexer}.py`, `scripts/sync_local_rag.py` e o job `sync_local_rag` (30 min). **Falta (depende da VPS/Gustavo):** backfill inicial na VPS e medição dos < 30 min.
- [~] **Fase 3 (#925)** — Busca Híbrida & Portas Universais:
  - `search.py`: HNSW com `iterative_scan` + `tsvector` PT-BR/simple, RRF `k=60` sobre 40+40 candidatos, `score` em [0,1], piso `KURISU_RELEVANCE_THRESHOLD` → `vazio`, `domain=None` na biblioteca, `fonte`/`uri`/`note_id` no formato da `plan.md` §5.1, `aplicar_recencia` + `garantir_slot_wiki`;
  - integração em `agents/kurisu/tools.py` e `notes/ai.py::_rag_ids` via `RAG_BACKEND=vertex|shadow|local` (shadow em thread com timeout + log Jaccard/latência);
  - no `makima-mcp`: domínio read-only `/mcp/rag/` (4 tools, `readOnlyHint`, `RAG_EXTERNAL_CORPORA`) e `POST /api/rag/search` (com `_domain_from_path` → `rag`);
  - no webapp: `GET /api/rag/healthz` e `/api/kurisu/rag/{status,sync,inspect}`; CLI `scripts/qmd.py`;
  - `pytest` em container `--memory=3g --cpus=2`: puros, banco, contrato (`test_kurisu_rag_contract.py` cobrindo Conselho, memória, Perguntar e Digest), auth/privacidade e "zero GCP";
  - observabilidade: `rag_local/querylog.py` (fila + lote, só hash da pergunta, em todos os modos), tabelas `rag_query_log`/`rag_query_daily`/`rag_eval_runs`, `scripts/eval_local_rag.py`, jobs `rag_daily_metrics` (agregado + purge 90 dias + aviso `kurisu_rag_desempenho`) e `rag_weekly_eval` (domingo 06:00, aviso `kurisu_rag_qualidade`), rotas `/api/kurisu/rag/{performance,eval}`;
  - linha de base: avaliar as perguntas-ouro com o Vertex e com o motor local;
  - ligar `shadow` em produção.
  > **Entregue no código (branch `claude/spec-085-3bf0b8`):** `search.py`, `facade.py` (`RAG_BACKEND`), `querylog.py`, `metrics.py`, `external_tools.py` (`/mcp/rag/`), `webapp/backend/routers/rag.py` (`/api/rag/{search,healthz}`), `/api/kurisu/rag/{status,sync,inspect,performance,eval}`, `scripts/{qmd,eval_local_rag}.py`, jobs `rag_daily_metrics`/`rag_weekly_eval`, avisos `kurisu_rag_*` e testes (`test_kurisu_rag_{pure,db}.py`, `test_rag_api_e_registry.py`). **Falta (depende da VPS/Gustavo):** `tests/fixtures/rag_golden.yaml` (as 20 perguntas-ouro são do Gustavo), `RAG_API_TOKENS`/`RAG_QUERY_SALT` no Dokploy, linha de base com o Vertex e ligar `shadow`.
- [ ] **Fase 4 (#926)** — Frontend em `/kurisu`: `RagDialog.tsx` pelo fluxo `impeccable` + Design System (abas *Saúde & Cobertura*, *Testar Busca / Raio-X*, *Atividade* e *Desempenho*), chip no `KurisuShell.tsx` (em alerta com aviso `kurisu_rag_*` não lido), testes Vitest, `audit:design` e `conformance.json`.
- [ ] **Fase 5 (#927)** — Uptime Kuma, Cutover & Limpeza:
  - Kuma na `dokploy-network` + os 4 monitores (`makima-embed`, `/api/rag/healthz`, Push `UPTIME_PUSH_RAG_SYNC`, HTTPS `/mcp/rag/`);
  - calibrar o piso pela distribuição de scores da aba Desempenho e virar `RAG_BACKEND=local` pelo critério (Jaccard ≥ 0,6, p95 < 150 ms, 7 dias, perguntas-ouro);
  - acrescentar `rag` em `MAKIMA_MCP_EXTERNAL_DOMAINS` + paths `/mcp/rag` e `/api/rag` no Dokploy, e validar clientes externos e a privacidade;
  - arquivar a `wiki/` legada em `90 Sistema/Arquivo/` pelo Caderno e só então tirá-la de `KURISU_RAG_FOLDERS`;
  - 14 dias após o cutover: desligar o sync do Vertex e marcar os scripts antigos como legados.
- [ ] **Fase 6 (#928)** — Documentação:
  - `/opt/vps_configs/10-rag-local/{originais,simples.md,tecnico.md}`, `07-monitoramento`, `08-banco-de-dados` e os 5 transversais;
  - no repositório: `docs/referencia/POSTGRES.md`, `webapp/docs/API.md`, `webapp/docs/FRONTEND.md`, `docs/referencia/AUTENTICACAO_MCP_LLMS.md`, os `AGENTS.md` afetados (raiz, kurisu, mcp_servers/makima, scheduler), as skills da Kurisu (Hermes e claude.ai) e o `ROADMAP.md`.
