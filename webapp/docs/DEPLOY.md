# Deploy e Operação

## Container Docker

O webapp é distribuído como um único container que inclui tanto o backend Python quanto o build do
frontend React.

**Dockerfile** (`webapp/backend/Dockerfile`) — multi-stage:

```
Stage 1: node:20-alpine (frontend-builder)
  - COPY webapp/frontend/package*.json → npm ci
  - COPY webapp/frontend/ → npm run build → gera /app/frontend/dist/

Stage 2: python:3.12-slim
  - pip install -r requirements.txt
  - COPY . .  (todo o repositório: agents/, coordinator/, webapp/, scripts/, etc.)
  - COPY --from=frontend-builder /app/frontend/dist  webapp/frontend/dist
  - EXPOSE 8080
  - CMD ["uvicorn", "webapp.backend.main:app", "--host", "0.0.0.0", "--port", "8080"]
```

O contexto do build é a **raiz do repositório** (não `webapp/`) porque o backend importa
`agents/`, que está fora do diretório `webapp/`.

## docker-compose

O `docker-compose.yml` na raiz define os serviços principais (com o `makima` legado comentado após o cutover para o Hermes):

| Serviço | Container | Porta | Papel |
|---|---|---|---|
| `web` | `makima-web` | `8080:8080` | webapp (FastAPI + React) |
| `mcp` | `makima-mcp` | `127.0.0.1:8090` | host MCP HTTP multi-domínio |
| `scheduler` | `makima-scheduler` | — | agendador APScheduler (inclui backup diário, digests, syncs e espelhos) |
| `embed` | `makima-embed` | interna (`8095`, sem `ports:`) | serviço de embeddings do RAG local (spec 085); modelo num volume, limite de 2 GB / 2 CPUs |
| `adminer` | `makima-adminer` | `127.0.0.1:8082` | UI de banco (acesso local) |
| `makima` *(comentado)* | `makima-bot` | — | bot Telegram legado (coordinator ADK) |

O Hermes Agent roda em app separada no Dokploy via [`docker-compose.hermes.yml`](../../docker-compose.hermes.yml) (`makima-hermes`).

Todos os serviços de app usam a rede externa `dokploy-network` para o proxy Traefik e o PostgreSQL.

## Variáveis de ambiente

Definidas em `webapp/backend/config.py` — essa é a **fonte da verdade**. Configure-as no painel
do Dokploy (ou em `.env` para desenvolvimento local).

| Variável | Obrigatória | Valor padrão (inseguro) | Descrição |
|---|---|---|---|
| `SESSION_SECRET` | ✅ | `dev-secret-change-me` | Chave de assinatura do cookie. Gerar com `python -c "import secrets; print(secrets.token_hex(32))"`. Se estiver no padrão, o app loga um aviso. |
| `ALLOWED_EMAIL` | ✅ | `""` (qualquer um passa) | Único e-mail autorizado. Comparação case-insensitive. |
| `GOOGLE_OAUTH_CLIENT_ID` | ✅ | `""` | Client ID do OAuth no GCP Console. |
| `GOOGLE_OAUTH_CLIENT_SECRET` | ✅ | `""` | Client Secret do OAuth no GCP Console. |
| `OAUTH_REDIRECT_URL` | ✅ | `http://localhost:8080/auth/callback` | URL de callback registrada no GCP. Em produção: `https://<dominio>/auth/callback`. Se começa com `https://`, o cookie `makima_session` terá a flag `Secure`. |
| `DATABASE_URL` | ✅ | `""` | DSN PostgreSQL. Exemplo: `postgresql://user:pass@host:5432/dbname`. O sufixo `+asyncpg` adicionado pelo ADK é removido automaticamente por `agents/db.py`. |
| `GOOGLE_MOBILE_CLIENT_IDS` | — | `""` | Client IDs OAuth aceitos em `POST /auth/mobile` (app Android). Vazio desliga o login mobile (503). |
| `GOOGLE_CALENDAR_*` / `GCAL_SYNC_ENABLED` | — | `""` / `true` | Credenciais OAuth do Google Calendar e flag para o espelho/Calendar Hub dentro do `makima-web`. |
| `HERMES_API_URL` / `HERMES_API_KEY` / `HERMES_API_MODEL` | — | `""` / `hermes-agent` | Gateway OpenAI-compatible do Hermes para a aba Conversar (`POST /api/chat/stream`). Vazio desliga o chat (503). |
| `KURISU_ATTACHMENTS_BUCKET` | — | `""` | Bucket GCS privado para anexos do Caderno da Kurisu (não usar o bucket de backup). |
| `NOTES_GIT_REPO` / `NOTES_GIT_TOKEN` | — | `""` | Repositório e token fine-grained para o espelho Git do Caderno ↔ Obsidian. |
| `HOOK_TOKENS` / `HOOK_SECRET_<ROTA>` | — | `""` | Webhooks públicos `/api/hooks/*` (spec 082): token por rota (`banco=…,leitura=…`) e segredo HMAC repassado ao Hermes. Vazio = a rota responde 404 (falha fechada). Ver `hermes/AGENTS.md`. |
| `RAG_API_TOKENS` | — | `""` | Bearer aceitos por `POST /api/rag/search` (spec 085). Vazio = 404. |
| `FIREBASE_CREDENTIALS_JSON` | — | `""` | JSON da conta de serviço Firebase (push FCM); usado no scheduler/push. |

> **GCP_PROJECT_ID, GCP_CREDENTIALS_JSON, TMDB_API_KEY, LETTERBOXD_USERNAME** são lidas diretamente pelas tools dos agentes
> (`agents/nami/`, `agents/frieren/`, `agents/akane/`, `agents/mai/`, `agents/kurisu/`). O `config.py` do webapp
> **não** as reexporta — elas precisam estar no ambiente mas não são configuradas por ele.

## Deploy em produção (Dokploy + Hostinger VPS)

O deploy é feito automaticamente por push na branch `master`:

1. Dokploy detecta o push via webhook GitHub.
2. Faz `docker build` usando `webapp/backend/Dockerfile` com contexto na raiz.
3. Recria os serviços afetados; pode haver breve indisponibilidade durante a substituição dos containers.
4. O reverse proxy Traefik roteia `makima.gusstavo42-labs.com` → porta 8080 com TLS automático. O host anterior `makima.gusstavo42-vps.cloud` continua ativo durante a migração dos clientes.

Na produção atual, `OAUTH_REDIRECT_URL=https://makima.gusstavo42-labs.com/auth/callback` e `WEBAPP_PUBLIC_URL=https://makima.gusstavo42-labs.com`. O GET `/auth/login` no host anterior é redirecionado ao novo antes de iniciar o OAuth; APIs e autenticação móvel continuam no host anterior **apenas para APKs já instalados**; o `.env.android` já aponta para o novo host, então builds novos usam `makima.gusstavo42-labs.com`.

## Migrations de banco

Migrations são scripts Python avulsos que devem ser rodados **dentro do container** (o hostname
do PostgreSQL é um nome de serviço Docker Swarm e não é resolvível fora da rede interna):

```bash
# Migração do schema webapp Nami (adiciona colunas visuais e cria personal_loans/financings)
docker exec makima-web sh -c "cd /app && python -m scripts.migrate_nami_webapp"

# Script genérico para qualquer outro script de manutenção
docker exec makima-web sh -c "cd /app && python -m scripts.<nome_do_script>"
```

Se o script não estiver na imagem, copie-o antes:

```bash
docker cp scripts/meu_script.py makima-web:/app/scripts/meu_script.py
docker exec makima-web sh -c "cd /app && python -m scripts.meu_script"
```

## Rodar localmente

### Pré-requisitos

- Python 3.12+ com venv (`python -m venv .venv`)
- Node.js 20+
- Instância PostgreSQL acessível
- Credenciais OAuth configuradas no [GCP Console](https://console.cloud.google.com/) com URI de
  redirecionamento `http://localhost:8080/auth/callback`

### Passo a passo

```bash
# 1. Instalar dependências Python (na raiz do repositório)
source .venv/bin/activate          # Linux/Mac
# .venv\Scripts\activate           # Windows

pip install -r requirements.txt

# 2. Configurar variáveis de ambiente (copie e edite)
cp .env.example .env               # se existir; senão crie o arquivo manualmente

# 3. Iniciar o backend FastAPI (porta 8000 em dev para casar com o proxy do Vite)
uvicorn webapp.backend.main:app --reload --port 8000

# 4. Em outra aba de terminal — instalar dependências JS e iniciar o frontend
cd webapp/frontend
npm install
npm run dev                        # dev server em http://localhost:5173
```

Abra `http://localhost:5173`. O Vite proxy (`webapp/frontend/vite.config.ts`) repassa `/api/*` e `/auth/*` para `http://localhost:8000` (em produção, o container uvicorn roda na porta `8080` e serve `dist/` diretamente).

### Build de produção local

```bash
cd webapp/frontend
npm run build      # gera webapp/frontend/dist/

# Testar o build servido pelo FastAPI (sem o Vite, igual à produção)
cd ../..           # volta à raiz do repositório
uvicorn webapp.backend.main:app --port 8080
# Abra http://localhost:8080
```

## Checklist de primeiro deploy

- [ ] `SESSION_SECRET` gerado com `secrets.token_hex(32)` (nunca usar o padrão)
- [ ] `ALLOWED_EMAIL` configurado com o e-mail correto
- [ ] URI de redirecionamento `https://<dominio>/auth/callback` cadastrado no GCP OAuth
- [ ] `OAUTH_REDIRECT_URL` com `https://` para ativar a flag `Secure` no cookie
- [ ] `DATABASE_URL` apontando para o PostgreSQL do Swarm
- [ ] Migration `migrate_nami_webapp` executada dentro do container após o primeiro deploy
- [ ] Health check `GET https://<dominio>/api/healthz` retorna `{"status": "ok"}`
