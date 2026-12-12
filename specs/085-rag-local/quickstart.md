# Quickstart: RAG Local Universal na VPS (085)

Como subir, conferir, testar com segurança de memória, conectar clientes externos e alternar `RAG_BACKEND`.

## 1. Variáveis de ambiente (Dokploy — citar apenas nomes, nunca valores de tokens)
```env
# Layout e blindagem do Cofre (Obisidan-Knowledge-Base)
# `wiki` continua nas pastas do RAG até ser arquivada (Fase 5); só então sai daqui.
KURISU_RAG_FOLDERS=40 Biblioteca, 20 Notas, 30 Temas, wiki
KURISU_CADERNO_EXTRA_EXCLUDED=00 Inbox, 90 Sistema, wiki_work, TEste, Excalidraw, dev
NOTES_GIT_READONLY=00 Inbox, 90 Sistema/Fontes brutas

# Só se as pastas já foram renomeadas PELO CADERNO (rename_folder) — ver agents/kurisu/notes/vault_layout.py.
# Sem rename, deixe sem definir (valem Filmes, Livros, Séries, Animes, Pessoas, Notas do dia).
# KURISU_FOLDER_FILMES=50 Mídia/Filmes
# KURISU_FOLDER_LIVROS=50 Mídia/Livros
# KURISU_FOLDER_SERIES=50 Mídia/Séries
# KURISU_FOLDER_ANIMES=50 Mídia/Animes
# KURISU_FOLDER_PESSOAS=60 Pessoas
# KURISU_FOLDER_DIARIO=10 Diário

# Motor do RAG (vertex | shadow | local)
RAG_BACKEND=shadow
MAKIMA_EMBED_URL=http://makima-embed:8095
# Piso de relevância (cosseno local) — calibrar com os logs do shadow antes do cutover
KURISU_RELEVANCE_THRESHOLD=<valor-calibrado>

# Exposição externa somente-leitura: ACRESCENTAR `rag` ao valor que já está no Dokploy (não trocar a lista)
MAKIMA_MCP_EXTERNAL_DOMAINS=<valor-atual>,rag
# O que as portas externas (/mcp/rag/ e /api/rag/search) enxergam. Padrão: só a biblioteca curada.
RAG_EXTERNAL_CORPORA=biblioteca

# Sal do hash das perguntas em rag_query_log (o texto da pergunta nunca é gravado)
RAG_QUERY_SALT=<segredo-aleatório>

# Push Monitor (Dead Man's Switch) no Uptime Kuma
UPTIME_PUSH_RAG_SYNC=<url-push-do-kuma>
```

## 2. Subir e migrar (nesta ordem)
1. **Backup manual** do banco (`docker exec makima-scheduler python -m scripts.backup_postgres`) e conferir no GCS.
2. Trocar a imagem do serviço `makima-db` no Dokploy de `postgres:15` para `pgvector/pgvector:pg15` (mesmo volume) e conferir a versão do pgvector (precisa ser ≥ 0.8):
   ```bash
   docker exec makima-scheduler sh -c 'psql "$DATABASE_URL" -c "SELECT default_version FROM pg_available_extensions WHERE name = '\''vector'\'';"'
   ```
3. Rodar a migração idempotente:
   ```bash
   docker exec makima-web python -m scripts.migrate_local_rag --dry-run
   docker exec makima-web python -m scripts.migrate_local_rag --apply
   ```
4. Fazer deploy da stack com o serviço `makima-embed` e rodar o backfill inicial:
   ```bash
   docker exec makima-scheduler python -m scripts.sync_local_rag
   ```

## 3. Conferências rápidas
```bash
# 1) Contagem de chunks por corpus/domínio
docker exec makima-scheduler sh -c 'psql "$DATABASE_URL" -c "SELECT corpus, domain, count(*) AS chunks FROM rag_chunks GROUP BY 1, 2 ORDER BY 1, 2;"'

# 2) Saúde do motor de embeddings e do índice (rede interna)
docker exec makima-web curl -s http://makima-embed:8095/healthz
docker exec makima-web curl -s http://127.0.0.1:8080/api/rag/healthz

# 3) Busca via CLI qmd na VPS
docker exec makima-web python -m scripts.qmd "algoritmo caixa d'água hábitos"

# 4) Desempenho dos últimos 7 dias por consumidor (o mesmo da aba Desempenho do painel)
docker exec makima-scheduler sh -c 'psql "$DATABASE_URL" -c "SELECT dia, consumer, n, p50_ms, p95_ms, pct_vazio, pct_fts, jaccard_medio FROM rag_query_daily WHERE dia >= (NOW() AT TIME ZONE '\''America/Sao_Paulo'\'')::date - 7 ORDER BY dia DESC, consumer;"'

# 5) Avaliar as perguntas-ouro agora (Recall@5, MRR, latência) e ver as últimas avaliações
docker exec makima-scheduler python -m scripts.eval_local_rag
docker exec makima-scheduler sh -c 'psql "$DATABASE_URL" -c "SELECT ran_at, backend, recall_at5, mrr, p95_ms FROM rag_eval_runs ORDER BY ran_at DESC LIMIT 5;"'

# 6) Reserva: log de container do modo shadow
docker logs makima-mcp 2>&1 | grep rag_shadow | tail -20
```

## 4. Rodar testes (sempre com limite de memória/CPU — regra #8 da VPS)
```bash
# Banco descartável com pgvector limitado a 1 GB (só em 127.0.0.1)
docker run -d --rm --name pgvec-test --memory=1g --cpus=1 \
  -e POSTGRES_PASSWORD=postgres -p 127.0.0.1:55432:5432 pgvector/pgvector:pg15

# Pytest limitado em container (mesma imagem do webapp). Os testes de banco leem DATABASE_URL: aqui ela aponta para o banco DESCARTÁVEL, nunca para o makima-db
docker run --rm --memory=3g --cpus=2 --network host -v "$PWD:/app" -w /app \
  -e DATABASE_URL=postgresql://postgres:postgres@127.0.0.1:55432/postgres \
  -e RAG_BACKEND=local \
  makima-web:latest python -m pytest tests/agents/test_kurisu_rag_local.py tests/agents/test_kurisu_rag_contract.py -v

# Frontend Vitest limitado em container
docker run --rm --memory=3g --cpus=2 -v "$PWD/webapp/frontend:/app" -w /app \
  node:22-slim npx vitest run src/pages/kurisu

# Ao terminar
docker stop pgvec-test
```

## 5. Conectar clientes externos (`/mcp/rag/`) — só leitura, só biblioteca por padrão
- **claude.ai (Web / App Celular / Desktop):** *Customize → Connectors → Add Custom (Web)* → URL `https://mcp.gusstavo42-vps.cloud/mcp/rag/` → Sign-in: *API key* (`Authorization: Bearer`).
- **Claude Code:**
  ```bash
  claude mcp add --scope user --transport http kurisu-rag \
    https://mcp.gusstavo42-vps.cloud/mcp/rag/ \
    --header "Authorization: Bearer <TOKEN_CLAUDE>"
  ```
- **Antigravity (`agy`):**
  ```bash
  agy mcp add --header "Authorization: Bearer <TOKEN_ANTIGRAVITY>" \
    kurisu-rag https://mcp.gusstavo42-vps.cloud/mcp/rag/
  ```
- **Gemini CLI** *(usar `httpUrl` em `~/.gemini/settings.json` ou via CLI)*:
  ```bash
  gemini mcp add --scope user --transport http \
    --header "Authorization: Bearer <TOKEN_GEMINI>" \
    kurisu-rag https://mcp.gusstavo42-vps.cloud/mcp/rag/
  ```
- **REST JSON (n8n / scripts / atalhos)** — servido pelo `makima-mcp`, mesmo token externo:
  ```bash
  curl -s -X POST https://mcp.gusstavo42-vps.cloud/api/rag/search \
    -H "Authorization: Bearer <TOKEN_EXTERNO>" \
    -H "Content-Type: application/json" \
    -d '{"query": "higiene do sono", "tema": "neurociencia", "top_n": 5}'
  ```
- **Conferir a privacidade:** `rag_search(query, domain="diario")` com token externo deve voltar vazio enquanto `RAG_EXTERNAL_CORPORA=biblioteca`.

## 6. Cortar da sombra ou reverter
- **Linha de base antes de virar:** `docker exec makima-scheduler sh -c 'RAG_BACKEND=vertex python -m scripts.eval_local_rag'` grava o Recall@5 do Vertex em `rag_eval_runs`, para comparar.
- **Ativar de vez** (Jaccard ≥ 0,6 e p95 < 150 ms em 7 dias + perguntas-ouro aprovadas): alterar `RAG_BACKEND=local` no Dokploy e fazer Redeploy (`web`, `mcp`, `scheduler`).
- **Rollback imediato** (até 14 dias após o cutover, enquanto o sync do Vertex segue ligado): alterar `RAG_BACKEND=vertex` e fazer Redeploy.
- **Depois dos 14 dias** o sync do Vertex é desligado e o corpus dele congela. A partir daí não há rollback para o Vertex: corrigir no motor local (reindex: botão "Reindexar tudo" no painel ou `python -m scripts.sync_local_rag --full`).
