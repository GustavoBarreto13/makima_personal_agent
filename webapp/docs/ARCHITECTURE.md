# Arquitetura do Webapp

## Visão geral

```
Navegador / PWA / App Android (Capacitor)
    │
    │  HTTP: cookie makima_session (web) · Bearer mobile (app) · Bearer widget (/api/widgets/*)
    ▼
webapp/backend/main.py          ← FastAPI (uvicorn, porta 8080 em produção)
    ├── /auth/*                 ← auth.py   — Google OIDC + /auth/mobile*
    ├── /api/hub/*              ← hub.py    — resumo + busca global
    ├── /api/chat/*             ← chat.py   — proxy SSE para o Hermes
    ├── /api/finances/*         ← finances.py (Nami)
    ├── /api/tasks/*            ← tasks.py    (Kaguya)
    ├── /api/kurisu/*           ← kurisu.py   (Caderno + anexos + espelho Git)
    ├── /api/books|movies|animes|series/* ← Frieren, Akane, Marin, Mai
    ├── /api/people|travel|journal/*      ← Komi, Yato, Violet (Journal + IA da Kurisu)
    ├── /api/notifications/*    ← notifications.py (Central de Avisos)
    ├── /api/devices|push|widgets/*       ← app Android (devices.py, push_actions.py, widgets.py)
    ├── /api/rag/*              ← rag.py    — busca do RAG local para clientes externos (Bearer `RAG_API_TOKENS`) e `/healthz`
    ├── /api/hooks/*            ← hooks.py  — webhooks públicos (banco, leitura, github) que o proxy repassa ao Hermes
    ├── /assets/*               ← StaticFiles (JS/CSS do Vite)
    ├── /uploads/*              ← StaticFiles (ícones enviados pelo usuário)
    └── /{any}                  ← SPA catch-all → index.html
            │
            │  importação Python direta (sem ADK)
            ▼
    agents/* · notifications/* · agents/kurisu/notes/*  →  PostgreSQL compartilhado
```

O webapp é um container separado (`makima-web`) do host MCP (`makima-mcp`), do agendador
(`makima-scheduler`) e do gateway conversacional (`makima-hermes`), mas **todos leem e escrevem
as mesmas tabelas PostgreSQL**. Uma edição no webapp aparece instantaneamente no WhatsApp/Telegram/Discord
e vice-versa.

## Relação com os agentes e com o Hermes

O webapp **não instancia o ADK** (`InMemoryRunner`, `Agent`, `DatabaseSessionService`).
Os routers importam as funções Python puras dos agentes diretamente:

```python
# finances.py — exemplo de importação direta
from agents.nami.tools import create_transaction, list_transactions
```

A única exceção conversacional é `routers/chat.py` (aba **Conversar** na home), que faz proxy
para o endpoint OpenAI-compatible do **Hermes Agent** (`HERMES_API_URL`) e persiste o histórico
em `app_chat_messages`. O `coordinator/` (ADK) continua no repo apenas para dev local/rollback.

## Padrão dos routers de backend

Cada router segue o mesmo padrão. Ponto de entrada é sempre o arquivo em `webapp/backend/routers/`.

```python
from agents.nami.tools import create_transaction  # importa a tool diretamente

def _check_result(result: dict) -> dict:
    """Converte {"status": "error"} em HTTP 400; deixa {"status": "ok"} passar."""
    if result.get("status") == "error":
        raise HTTPException(status_code=400, detail=result.get("message"))
    return result

@router.post("/transactions", status_code=201)
def create_tx(body: CreateTransactionBody, user: dict = Depends(require_user)):
    return _check_result(create_transaction(**body.model_dump()))
```

**Regras obrigatórias:**
- `Depends(require_user)` em **todas** as rotas `/api/*` — sem exceção
- Pydantic para todos os bodies de POST/PATCH — sem `dict` cru
- Nunca levantar HTTP 500 por dados inválidos; usar `_check_result` (→ 400) ou Pydantic (→ 422)

**Atenção — divergência no router de journal:** algumas tools do journal **não** retornam o campo
`"status"`, então `_check_result` não pode ser usado nelas. Veja a seção
[Camada de dados](#camada-de-dados) e a documentação em [`../AGENTS.md`](../AGENTS.md).

## Autenticação

Fluxo completo:

```
1. GET /auth/login
   → gera state CSRF, salva em request.session (SessionMiddleware/Starlette)
   → redireciona para Google OIDC

2. GET /auth/callback?code=...&state=...
   → valida state CSRF
   → troca code por id_token com Google
   → verifica email == ALLOWED_EMAIL (case-insensitive)
   → assina payload {"email", "name"} com itsdangerous (URLSafeTimedSerializer)
   → grava cookie makima_session (httponly, samesite=lax, max_age=7 dias)
   → redireciona para /

3. Qualquer GET/POST /api/*
   → require_user() em deps.py extrai o cookie
   → valida assinatura + expiração
   → 401 se ausente/expirado/inválido
```

**Importante:** `SessionMiddleware` **precisa ser adicionado antes** do `CORSMiddleware` em
`main.py` — caso contrário o `state` CSRF do OAuth não é persistido e o login quebra.

O salt do cookie é `"makima-session"` — se mudar, todos os logins ativos ficam inválidos.

## Camada de dados

**Módulo compartilhado:** `agents/db.py`
- Usa `psycopg2-binary` (driver síncrono).
- `get_conn()` — gerenciador de contexto: commit automático no sucesso, rollback na exceção.
- `run_select(sql, params)` → `list[dict]` via `RealDictCursor`. Normaliza `Decimal` → `float`.
- `run_dml(sql, params)` → `int` (linhas afetadas).
- Strip automático de sufixos assíncronos do DSN (`+asyncpg`, `+pg8000`) — o ADK acrescenta esses
  sufixos para sua sessão assíncrona, mas o psycopg2 precisa do DSN puro.

**Tabelas e schema:** a lista completa das tabelas, colunas, FKs e índices de todos os domínios vive em
um único lugar: [`docs/referencia/POSTGRES.md`](../../docs/referencia/POSTGRES.md).

**Acoplamento especial do journal:** `agents/journal/tools.py` cria suas tabelas automaticamente sob demanda
(com `agents/db.py`), tolerante a banco indisponível no momento da importação.

## Servir o SPA

Em produção, o FastAPI serve o build do Vite (`webapp/frontend/dist/`) como estático:

1. **`/assets/*`** → `StaticFiles(directory=dist/assets)` — JS e CSS compilados pelo Vite.
2. **`/uploads/*`** → `StaticFiles(directory=webapp/uploads)` — ícones enviados pelo usuário.
3. **`GET /{full_path:path}` (catch-all)** → verifica se o caminho é um arquivo real dentro do
   `dist/` (ex.: `/nami.jpg`, `/violet.png`). Se for, serve o binário. Senão, devolve `index.html`
   para o React Router tomar conta.

O catch-all tem **guarda de path traversal**: valida que o caminho resolvido ainda está dentro do
diretório `dist/` antes de servi-lo (impede ataques do tipo `GET /../../etc/passwd`).

**Por que não usar `StaticFiles(html=True)` na raiz?** Porque esse modo devolve 404 para rotas do
React Router como `/journal` ou `/books` — o SPA precisaria de um arquivo `journal/index.html` que
não existe. O catch-all manual resolve isso corretamente.

## Nota sobre o plano inicial (`WEBAPP_PLAN.md`)

[`docs/arquivo/WEBAPP_PLAN.md`](../../docs/arquivo/WEBAPP_PLAN.md) é o documento de intenção original do webapp. Ele menciona **BigQuery** como
storage e um `/api/chat` via ADK — o storage real desde o início é PostgreSQL, e o chat atual fala com o Hermes. Trate-o como registro histórico, não como fonte da verdade do código atual.
