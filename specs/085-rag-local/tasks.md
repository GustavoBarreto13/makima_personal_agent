# Tasks: RAG Local Universal na VPS (085)

Fonte da verdade do andamento: tarefa **#922** na Kaguya (lista **"VPS & Projetos"**, `project_id=50`) e suas filhas **#923–#928**. Este arquivo espelha a estrutura; quem marca como concluído na Kaguya é o Gustavo.

- [x] **Fase 1 (#923)** — Infraestrutura (concluída e no ar em produção — conferido em 20/12/2026: `makima-db` em `pgvector/pgvector:pg15`, `makima-embed` `healthy`, schema/tabelas criados e ativos).
- [x] **Fase 2 (#924)** — Parser & Indexação Postgres→Postgres (concluída e no ar — conferido em 20/12/2026: `sync_local_rag` ativo com 353 execuções e 17.596 chunks indexados em 8 domínios).
- [x] **Fase 3 (#925)** — Busca Híbrida & Portas Universais (concluída e no ar — conferido em 20/12/2026: busca 100% local sem Vertex AI, `/api/rag/healthz` 200 ok, `tests/fixtures/rag_golden.yaml` criado, `rag_query_log`/`rag_query_daily`/`rag_eval_runs` populados, `KURISU_RELEVANCE_THRESHOLD` ativa; exposição externa via `RAG_API_TOKENS`/`RAG_QUERY_SALT`/`MAKIMA_MCP_EXTERNAL_DOMAINS` consolidada na Fase 5).
- [ ] **Fase 4 (#926)** — Frontend em `/kurisu`: `RagDialog.tsx` pelo fluxo `impeccable` + Design System (abas *Saúde & Cobertura*, *Testar Busca / Raio-X*, *Atividade* e *Desempenho*), chip no `KurisuShell.tsx` (em alerta com aviso `kurisu_rag_*` não lido), testes Vitest, `audit:design` e `conformance.json`.
- [ ] **Fase 5 (#927)** — Uptime Kuma & Portas Externas *(cutover para o motor local já concluído e Vertex AI removido do código)*:
  - Kuma na `dokploy-network` + os 4 monitores (`makima-embed`, `/api/rag/healthz`, Push `UPTIME_PUSH_RAG_SYNC`, HTTPS `/mcp/rag/`);
  - *(se quiser acesso externo)* acrescentar `rag` em `MAKIMA_MCP_EXTERNAL_DOMAINS`, setar `RAG_API_TOKENS`/`RAG_QUERY_SALT` + paths `/mcp/rag` e `/api/rag` no Dokploy, e validar clientes externos e privacidade;
  - *(opcional)* arquivar a `wiki/` legada em `90 Sistema/Arquivo/` pelo Caderno quando quiser tirá-la de `KURISU_RAG_FOLDERS`.
- [ ] **Fase 6 (#928)** — Documentação:
  - `/opt/vps_configs/10-rag-local/{originais,simples.md,tecnico.md}`, `07-monitoramento`, `08-banco-de-dados` e os 5 transversais;
  - no repositório: `docs/referencia/POSTGRES.md`, `webapp/docs/API.md`, `webapp/docs/FRONTEND.md`, `docs/referencia/AUTENTICACAO_MCP_LLMS.md`, os `AGENTS.md` afetados (raiz, kurisu, mcp_servers/makima, scheduler), as skills da Kurisu (Hermes e claude.ai) e o `ROADMAP.md`.
