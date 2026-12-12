# Quickstart: RAG Local Universal na VPS (085)

Como subir, conferir, testar com segurança de memória, conectar clientes externos e alternar `RAG_BACKEND`.

## 1. Variáveis de ambiente (Dokploy — citar apenas nomes, nunca valores de tokens)
```env
# Layout e blindagem do Cofre (Obisidan-Knowledge-Base)
KURISU_RAG_FOLDERS=40 Biblioteca, 20 Notas, 30 Temas
KURISU_CADERNO_EXTRA_EXCLUDED=00 Inbox, 90 Sistema, wiki, wiki_work, TEste, Excalidraw, dev
NOTES_GIT_READONLY=00 Inbox, 90 Sistema/Fontes brutas

# Motor do RAG (vertex | shadow | local)
RAG_BACKEND=shadow
MAKIMA_EMBED_URL=http://makima-embed:8095

# Exposição MCP externa somente-leitura (+ domínios já liberados)
MAKIMA_MCP_EXTERNAL_DOMAINS=kaguya,makima,rag

# Push Monitor (Dead Man's Switch) no Uptime Kuma
UPTIME_PUSH_RAG_SYNC=<url-push-do-kuma>
```

## 2. Subir e migrar (nesta ordem)
1. Trocar a imagem do serviço `makima-db` no Dokploy de `postgres:15` para `pgvector/pgvector:pg15` (mesmo volume).
2. Rodar a migração idempotente:
   ```bash
   docker exec makima-web python -m scripts.migrate_local_rag --dry-run
   docker exec makima-web python -m scripts.migrate_local_rag --apply
   ```
3. Fazer deploy da stack com o serviço `makima-embed` e rodar o backfill inicial:
   ```bash
   docker exec makima-scheduler python -m scripts.sync_local_rag
   ```

## 3. Conferências rápidas
```bash
# 1) Extensão pgvector e contagem de chunks por corpus/domínio
docker exec makima-scheduler sh -c 'psql "$DATABASE_URL" -c "SELECT corpus, domain, count(*) AS chunks FROM rag_chunks GROUP BY 1, 2 ORDER BY 1, 2;"'

# 2) Saúde do motor de embeddings e do índice
docker exec makima-web curl -s http://makima-embed:8095/healthz
curl -s http://127.0.0.1:8080/api/rag/healthz

# 3) Busca via CLI qmd na VPS
docker exec makima-web python -m scripts.qmd "algoritmo caixa d'água hábitos"
```

## 4. Rodar testes (sempre com limite de memória/CPU — regra #8 da VPS)
```bash
# Banco descartável com pgvector limitado a 1 GB
docker run -d --rm --name pgvec-test --memory=1g --cpus=1 \
  -e POSTGRES_PASSWORD=postgres -p 127.0.0.1:55432:5432 pgvector/pgvector:pg15

# Pytest limitado
.venv/bin/python -m pytest tests/agents/test_kurisu_rag_local.py -v

# Frontend Vitest limitado em container
docker run --rm --memory=3g --cpus=2 -v "$PWD/webapp/frontend:/app" -w /app \
  node:22-slim npx vitest run src/pages/kurisu
```

## 5. Conectar clientes externos (`/mcp/rag/`)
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
- **REST JSON (n8n / scripts / atalhos):**
  ```bash
  curl -s -X POST https://mcp.gusstavo42-vps.cloud/api/rag/search \
    -H "Authorization: Bearer <TOKEN_EXTERNO>" \
    -H "Content-Type: application/json" \
    -d '{"query": "higiene do sono", "tema": "neurociencia", "top_n": 5}'
  ```

## 6. Cortar da sombra ou reverter
- **Ativar de vez:** alterar `RAG_BACKEND=local` no Dokploy e fazer Redeploy (`web`, `mcp`, `scheduler`).
- **Rollback imediato:** alterar `RAG_BACKEND=vertex` e fazer Redeploy (volta ao Vertex AI RAG sem perda de dados).
