# Autenticação de LLMs externos na Makima via Bearer (MCP)

Guia completo para conectar clientes de LLM externos (Claude Code, Antigravity, GitHub Copilot, Cursor, Gemini CLI, Codex CLI e Claude Desktop) aos servidores MCP da Makima usando `Authorization: Bearer` — **começando pela Kaguya** e depois expandindo para **todos os 12 domínios MCP** em produção.

> **Transição de domínio:** o host anterior `mcp.gusstavo42-vps.cloud` continua ativo para clientes ainda não migrados. Ao trocar de host, preserve o path, a barra final e a autenticação. No ambiente atual, `MAKIMA_MCP_EXTERNAL_DOMAINS` permite `kaguya,makima`; os outros domínios abaixo são exemplos e exigem liberação explícita antes do uso externo.

---

## Como funciona (defesa em 2 camadas)

O processo `makima-mcp` (`mcp_servers/makima/app.py`, porta `8090`) hospeda um servidor MCP Streamable HTTP independente para cada domínio da Makima sob `/mcp/<domínio>/`.

```text
Cliente MCP (Claude Code, Antigravity, Copilot…)
   │  HTTPS + Authorization: Bearer <token externo>
   ▼
https://mcp.gusstavo42-labs.com/mcp/<domínio>/
   │
   ▼  Camada 1 — Rede (Traefik / Dokploy)
   │  Só encaminha os paths cadastrados em Domains do serviço `mcp`
   ▼
makima-mcp:8090 (BearerAuthMiddleware — mcp_servers/makima/auth.py)
   │  Camada 2 — Aplicação
   │  Valida o token (timing-safe) e confere o domínio contra MAKIMA_MCP_EXTERNAL_DOMAINS
   ▼
Tools do domínio ─► PostgreSQL / integrações
```

Existem **dois tipos de token**, com escopos independentes:

| Variável de ambiente | Escopo | Quem usa | Regra de uso |
|---|---|---|---|
| `MAKIMA_MCP_TOKEN` | **Todos** os domínios | Hermes Agent (rede interna `dokploy-network`) | **Nunca** usar em clientes externos nem tirar da VPS |
| `MAKIMA_MCP_EXTERNAL_TOKENS` | Apenas os domínios em `MAKIMA_MCP_EXTERNAL_DOMAINS` (default: `kaguya`) | Clientes MCP externos (Claude Code, Antigravity, Copilot…) | Lista separada por vírgula; crie **1 token por cliente/máquina** |

Separar **1 token por cliente** permite revogar ou rotacionar um único cliente (ex.: um notebook formatado ou token vazado) sem derrubar os outros clientes nem o Hermes.

---

## Matriz de compatibilidade de clientes

| Cliente | Suporte a Bearer fixo | Transporte / formato | Arquivo principal |
|---|---|---|---|
| **Claude Code** | ✅ Nativo | Streamable HTTP (`headers`) | `~/.claude.json` (via `claude mcp add`) |
| **Antigravity (IDE e CLI `agy`)** | ✅ Nativo | Streamable HTTP (`headers`) | `~/.gemini/config/mcp_config.json` |
| **GitHub Copilot (VS Code)** | ✅ Nativo | HTTP (`"servers"`, `"type": "http"`) | `.vscode/mcp.json` ou `mcp.json` do usuário |
| **GitHub Copilot CLI** | ✅ Nativo | HTTP (`"mcpServers"`, `"type": "http"`) | `~/.copilot/mcp-config.json` ou `.mcp.json` |
| **Cursor** | ✅ Nativo | Streamable HTTP (`headers`) | `~/.cursor/mcp.json` ou `.cursor/mcp.json` |
| **Gemini CLI** | ✅ Nativo | Streamable HTTP (`httpUrl` + `headers`) | `~/.gemini/settings.json` |
| **OpenAI Codex CLI** | ✅ Nativo | HTTP (`bearer_token_env_var` em TOML) | `~/.codex/config.toml` |
| **Claude Desktop** | ⚠️ Via bridge | `npx mcp-remote` (stdio → HTTP) | `claude_desktop_config.json` |
| **claude.ai (web/app) e Claude Duet** | ✅ Conector personalizado | MCP remoto + **Request headers** (sem OAuth) | Conta Claude → Customize → Connectors |
| **ChatGPT** | ❌ Não suportado | Exige OAuth 2.1 (DCR + PKCE) | — |

> **Por que o ChatGPT não conecta aqui?** Ele exige fluxo OAuth 2.1 completo (Dynamic Client Registration + PKCE) e não aceita Bearer token estático. Suportá-lo exigiria implementar um servidor de autorização OAuth no `makima-mcp`. O claude.ai deixou de ter esse problema: o conector personalizado aceita cabeçalhos fixos (ver [claude.ai e Claude Duet](#claudeai-e-claude-duet)).

---

## Fase 1 — Configurar o servidor no Dokploy (Kaguya)

### 1. Gerar os tokens (1 por cliente)

Se um cliente novo ainda não tiver token, gere um distinto para ele. Para migrar um cliente existente de host, reutilize sua autenticação atual:

```bash
python3 -c "import secrets; print(secrets.token_urlsafe(32))"
```

Exemplo de anotação temporária (guarde no seu gerenciador de senhas, nunca no Git):
- `<TOKEN_CLAUDE>` → Claude Code
- `<TOKEN_ANTIGRAVITY>` → Antigravity
- `<TOKEN_COPILOT>` → GitHub Copilot (VS Code / CLI)

### 2. Cadastrar no Dokploy e fazer Redeploy

Para um cliente já configurado, trocar somente o host não exige alterar o Environment nem fazer redeploy. Se precisar adicionar um token ou domínio novo, no **Environment** compartilhado preserve os valores existentes e acrescente apenas o necessário; não substitua a lista de tokens nem remova `makima` da allowlist atual (`kaguya,makima`).

Depois, confira no serviço `mcp` → aba **Domains** se o domínio público está ativo:
- **Host:** `mcp.gusstavo42-labs.com` (HTTPS)
- **Path:** `/` (host inteiro; a allowlist da aplicação controla os domínios externos)
- **Container Port:** `8090`

Só se o Environment for alterado, aplique-o pelo deploy da stack no Dokploy; variáveis de ambiente são lidas na inicialização do container.

### 3. Validar com `curl` (teste dos 3 cenários)

Rode a partir da sua máquina para confirmar que as duas camadas estão respondendo como esperado:

```bash
# 1) Token externo válido na Kaguya -> deve responder 200 com o JSON-RPC initialize
curl -i -X POST https://mcp.gusstavo42-labs.com/mcp/kaguya/ \
  -H "Authorization: Bearer <TOKEN_CLAUDE>" \
  -H "Accept: application/json, text/event-stream" \
  -H "Content-Type: application/json" \
  -d '{"jsonrpc":"2.0","id":1,"method":"initialize","params":{"protocolVersion":"2024-11-05","capabilities":{},"clientInfo":{"name":"curl-check","version":"1.0"}}}'

# 2) Sem token ou com token errado -> deve responder 401 {"error": "unauthorized"}
curl -i -X POST https://mcp.gusstavo42-labs.com/mcp/kaguya/ \
  -H "Authorization: Bearer token-invalido" \
  -H "Accept: application/json, text/event-stream" \
  -H "Content-Type: application/json" \
  -d '{"jsonrpc":"2.0","id":1,"method":"initialize","params":{"protocolVersion":"2024-11-05","capabilities":{},"clientInfo":{"name":"curl-check","version":"1.0"}}}'

# 3) Outro domínio (ex.: nami) com token externo -> 404 (Traefik) ou 403 {"error": "forbidden"} (quando /mcp estiver aberto)
curl -i -X POST https://mcp.gusstavo42-labs.com/mcp/nami/ \
  -H "Authorization: Bearer <TOKEN_CLAUDE>" \
  -H "Accept: application/json, text/event-stream" \
  -H "Content-Type: application/json" \
  -d '{"jsonrpc":"2.0","id":1,"method":"initialize","params":{"protocolVersion":"2024-11-05","capabilities":{},"clientInfo":{"name":"curl-check","version":"1.0"}}}'
```

### Rotação e revogação de um cliente

Para revogar um único cliente, basta remover ou substituir apenas o token dele na lista CSV de `MAKIMA_MCP_EXTERNAL_TOKENS` no Dokploy e fazer **Redeploy** do serviço `mcp`. Os outros clientes e o Hermes (`MAKIMA_MCP_TOKEN`) não são afetados.

---

## Conectar cada cliente (começando pela Kaguya)

> **Regra obrigatória da URL:** sempre termine o endereço com barra `/` (`https://mcp.gusstavo42-labs.com/mcp/kaguya/`).
> A barra final mantém compatibilidade entre clientes. O middleware atual também trata caminhos sem barra, mas alguns clientes podem perder o header `Authorization` em redirects.

### Claude Code

Registre uma única vez no escopo de usuário:

```bash
claude mcp add --scope user --transport http kaguya \
  https://mcp.gusstavo42-labs.com/mcp/kaguya/ \
  --header "Authorization: Bearer <TOKEN_CLAUDE>"
```

Verifique o status da conexão:

```bash
claude mcp list
```

Deve exibir `kaguya` conectado (`✓ Connected`).

> **Atenção:** nunca rode `claude mcp get kaguya` em terminais gravados ou compartilhados — o comando `get` imprime o header `Authorization` em texto puro (ao contrário do `add`).

---

### Antigravity (IDE e CLI `agy`)

**Onde fica a configuração:**
- **Linux / macOS:** `~/.gemini/config/mcp_config.json` (ou abra direto na IDE pelo painel lateral: `...` → **Manage MCP Servers** → **View raw config**, que sempre abre o arquivo ativo da sua instalação — inclusive em builds que usam `~/.gemini/antigravity/mcp_config.json`).
- **Windows:** `%USERPROFILE%\.gemini\config\mcp_config.json`.

**Via arquivo JSON (`mcp_config.json`):**

```json
{
  "mcpServers": {
    "kaguya": {
      "serverUrl": "https://mcp.gusstavo42-labs.com/mcp/kaguya/",
      "headers": {
        "Authorization": "Bearer <TOKEN_ANTIGRAVITY>"
      }
    }
  }
}
```

*(Observação: `"url"` também é aceita no lugar de `"serverUrl"`.)* Depois de salvar, clique em **Refresh** no painel de MCP Servers (ou reinicie a IDE) para carregar as tools.

**Alternativa via Antigravity CLI (`agy`):**

```bash
agy mcp add --header "Authorization: Bearer <TOKEN_ANTIGRAVITY>" \
  kaguya https://mcp.gusstavo42-labs.com/mcp/kaguya/
```

---

### GitHub Copilot — VS Code

O VS Code usa uma estrutura própria com a chave de topo `"servers"` (não `"mcpServers"`) e `"type": "http"`.

- **Configuração de usuário (recomendada para uso pessoal):** Command Palette (`Ctrl+Shift+P` / `Cmd+Shift+P`) → **MCP: Open User Configuration** (`mcp.json`).
- **Configuração de projeto:** `.vscode/mcp.json` na raiz do repositório.

**Opção A — Pedindo o token de forma segura (recomendado para `.vscode/mcp.json` versionado):**

```json
{
  "inputs": [
    {
      "type": "promptString",
      "id": "makima-mcp-token",
      "description": "Bearer token externo do makima-mcp",
      "password": true
    }
  ],
  "servers": {
    "kaguya": {
      "type": "http",
      "url": "https://mcp.gusstavo42-labs.com/mcp/kaguya/",
      "headers": {
        "Authorization": "Bearer ${input:makima-mcp-token}"
      }
    }
  }
}
```

**Opção B — Lendo de variável de ambiente (`${env:...}`):**

```json
{
  "servers": {
    "kaguya": {
      "type": "http",
      "url": "https://mcp.gusstavo42-labs.com/mcp/kaguya/",
      "headers": {
        "Authorization": "Bearer ${env:MAKIMA_MCP_TOKEN_COPILOT}"
      }
    }
  }
}
```

> **Pegadinha:** no VS Code, use sempre `${env:NOME_DA_VAR}` com chaves e prefixo `env:`. Sintaxe `$NOME_DA_VAR` sem chaves é enviada como texto literal.

---

### GitHub Copilot CLI

**Onde fica a configuração:**
- **Global:** `~/.copilot/mcp-config.json` (Windows: `%USERPROFILE%\.copilot\mcp-config.json`)
- **Por repositório:** `.mcp.json` ou `.github/mcp.json`

**Via arquivo JSON (`~/.copilot/mcp-config.json`):**

```json
{
  "mcpServers": {
    "kaguya": {
      "type": "http",
      "url": "https://mcp.gusstavo42-labs.com/mcp/kaguya/",
      "headers": {
        "Authorization": "Bearer <TOKEN_COPILOT>"
      },
      "tools": ["*"]
    }
  }
}
```

**Alternativa via terminal:**

```bash
copilot mcp add --transport http \
  --header "Authorization: Bearer <TOKEN_COPILOT>" \
  kaguya https://mcp.gusstavo42-labs.com/mcp/kaguya/
```

---

### Cursor

Arquivo global `~/.cursor/mcp.json` (ou `.cursor/mcp.json` no workspace):

```json
{
  "mcpServers": {
    "kaguya": {
      "url": "https://mcp.gusstavo42-labs.com/mcp/kaguya/",
      "headers": {
        "Authorization": "Bearer <TOKEN_CURSOR>"
      }
    }
  }
}
```

---

### Gemini CLI

Arquivo global `~/.gemini/settings.json` (ou `.gemini/settings.json` no projeto).

> **Pegadinha do Gemini CLI:** use **`"httpUrl"`** (Streamable HTTP), e **não** `"url"` — no Gemini CLI, `"url"` tenta usar o transporte SSE legado e falha contra o `makima-mcp`.

```json
{
  "mcpServers": {
    "kaguya": {
      "httpUrl": "https://mcp.gusstavo42-labs.com/mcp/kaguya/",
      "headers": {
        "Authorization": "Bearer $MAKIMA_MCP_TOKEN_GEMINI"
      }
    }
  }
}
```

Ou registre direto pelo comando e confira com `gemini mcp list`:

```bash
gemini mcp add --scope user --transport http \
  --header "Authorization: Bearer <TOKEN_GEMINI>" \
  kaguya https://mcp.gusstavo42-labs.com/mcp/kaguya/

gemini mcp list
```

---

### OpenAI Codex CLI

Arquivo global `~/.codex/config.toml` (ou `.codex/config.toml` no projeto). O Codex usa `bearer_token_env_var` com o **nome** da variável de ambiente (sem gravar o segredo no arquivo):

```toml
[mcp_servers.kaguya]
url = "https://mcp.gusstavo42-labs.com/mcp/kaguya/"
bearer_token_env_var = "MAKIMA_MCP_TOKEN_CODEX"
```

Exporte a variável no shell antes de abrir o Codex (ex.: no `~/.bashrc` ou `~/.zshrc`):

```bash
export MAKIMA_MCP_TOKEN_CODEX="<TOKEN_CODEX>"
```

Alternativa via CLI:

```bash
codex mcp add kaguya \
  --url https://mcp.gusstavo42-labs.com/mcp/kaguya/ \
  --bearer-token-env-var MAKIMA_MCP_TOKEN_CODEX
```

---

### Claude Desktop (via `mcp-remote`)

O Claude Desktop não aceita headers customizados em HTTP remoto diretamente na configuração nativa; use o bridge `npx mcp-remote` (requer Node.js instalado) no `claude_desktop_config.json`:

```json
{
  "mcpServers": {
    "kaguya": {
      "command": "npx",
      "args": [
        "mcp-remote",
        "https://mcp.gusstavo42-labs.com/mcp/kaguya/",
        "--header",
        "Authorization:Bearer <TOKEN_CLAUDE_DESKTOP>"
      ]
    }
  }
}
```

*(Repare no formato sem espaço depois de `:` em `"Authorization:Bearer ..."`, exigido pelo `mcp-remote` para evitar quebra de argumento.)*

---

### claude.ai e Claude Duet

O conector fica salvo na **conta Claude**, não na máquina. Por isso, configurado uma vez no
claude.ai, ele aparece também no app do celular, no Desktop e no **Claude Duet**. O Duet usa os
conectores e as skills da conta.

1. Gere um token só para a conta Claude (`<TOKEN_CLAUDE_AI>`), acrescente-o a
   `MAKIMA_MCP_EXTERNAL_TOKENS` no Dokploy e faça **Redeploy** do serviço `mcp` (Fase 1).
2. No claude.ai: **Customize → Connectors → Add**, passe o mouse em **Custom** e escolha **Web**.
3. Preencha:
   - **URL:** `https://mcp.gusstavo42-labs.com/mcp/kaguya/`
   - **Sign-in method:** **API key** (o claude.ai costuma detectar sozinho)
   - **API key:** só o token, sem escrever `Bearer`
   - **Send as:** **Authorization: Bearer**

   O claude.ai tira a barra final da URL e não segue redirecionamento. O `makima-mcp` serve
   `/mcp/kaguya` sem barra direto (`_TrailingSlashMiddleware` em `mcp_servers/makima/app.py`).
   Sem isso, aparecia "Couldn't reach … MCP" mesmo com o token certo.
4. Salve e abra uma conversa nova. As tools da Kaguya aparecem no menu de ferramentas.

A conexão parte da **nuvem da Anthropic**, não do seu aparelho: a URL precisa ser pública. O
túnel SSH do fallback não serve aqui.

**Ensinar as convenções (skill):** o conector só entrega as tools e as descrições delas. Para que o
Claude siga as regras da casa (eventos não se cobram, Trabalho × Pessoal, data × prazo,
pagamento atômico…), suba a skill de `claude_ai/skills/kaguya-tarefas/` em **Customize → Skills**.
O passo a passo está em `claude_ai/AGENTS.md`.

#### Conector único com todos os agentes (`/mcp/makima`)

Para ter **todos os 11 agentes** no claude.ai com uma só URL, o `makima-mcp` expõe também
`/mcp/makima`: um servidor que junta as tools de Nami, Kaguya, Frieren, Akane, Komi, Marin, Mai, Lucy,
Kurisu, Violet (diário) e Yato — cerca de 379 tools. Cada tool leva o **prefixo do agente**
(`nami_create_transaction`, `violet_upsert_bullet`), porque nomes como `log_watch` se repetem entre
Akane, Marin e Mai. A descrição começa com `[Agente]` e cada tool tem anotação de somente leitura ou
destrutiva, para o claude.ai saber quando confirmar. `avisos` (interno do Hermes) e `calendar` ficam de
fora; os endpoints por domínio (`/mcp/nami`…) continuam iguais.

1. Dokploy → **Environment**: `MAKIMA_MCP_EXTERNAL_DOMAINS=kaguya,makima`. Os tokens são os mesmos de
   `MAKIMA_MCP_EXTERNAL_TOKENS`.
2. Dokploy → serviço `mcp` → **Domains**: se o domínio `mcp.gusstavo42-labs.com` tem o **Path vazio** (ou `/`, ou
   `/mcp`), ele já encaminha `/mcp/makima` e não há o que mudar. Se o Path for `/mcp/kaguya`, acrescente
   `/mcp/makima` (porta `8090`). Depois, **Redeploy** do `mcp` (a env só é lida na inicialização).
3. Teste: o `curl` da Fase 1 trocando o path para `/mcp/makima/` deve responder 200 (`404` = o Traefik
   barrou, falta o path no Domains; `403` = falta `makima` na env); `tools/list` traz
   as tools prefixadas.
4. No claude.ai, **remova o conector "kaguya"** (duplicaria as tools da Kaguya) e adicione um novo:
   URL `https://mcp.gusstavo42-labs.com/mcp/makima/`, **API key**, **Authorization: Bearer** (igual ao
   passo 3 acima).
5. Suba as 13 skills de `claude_ai/dist/` (`python claude_ai/build_skills.py`). Ver `claude_ai/AGENTS.md`.

> **Atenção — escopo.** `MAKIMA_MCP_EXTERNAL_DOMAINS` é uma lista única para **todos** os tokens
> externos. Com `makima` nela, Claude Code, Copilot e Antigravity também alcançam os 11 agentes (não só
> o claude.ai). E o diário (Violet), o e-mail (Lucy) e as finanças (Nami) passam a ser lidos pela nuvem da
> Anthropic nas conversas. Se quiser tokens com escopo diferente, o caminho é um escopo por token no
> `auth.py` (não implementado).

> **Não confirmado:** a ajuda do Duet fala em "os conectores configurados no Claude", sem citar
> conectores personalizados de forma explícita. Se a Kaguya não aparecer no Duet, teste primeiro no
> claude.ai para separar problema de conector de limitação do Duet.

---

## Fase 2 — Liberar outros domínios ou todos os MCPs via Bearer

O `makima-mcp` expõe **12 domínios úteis** em produção (total de **382 tools**), além de `/mcp/legacy/` (ponte ADK vazia desde a Etapa E6):

| Domínio | Path | Área / Agente | Tools | Sensibilidade |
|---|---|---|---|---|
| `kaguya` | `/mcp/kaguya/` | Tarefas, hábitos, projetos, agenda, metas e foco | 111 | Média |
| `nami` | `/mcp/nami/` | Finanças (contas, lançamentos, cartões, faturas) | 67 | **Alta** (dados financeiros + escrita) |
| `journal` | `/mcp/journal/` | Diário pessoal (Violet: bullets, cartas, não ditos) | 42 | **Alta** (conteúdo íntimo/pessoal) |
| `komi` | `/mcp/komi/` | Pessoas e contatos (CRM pessoal, interações) | 35 | **Alta** (dados de terceiros + notas) |
| `marin` | `/mcp/marin/` | Animes | 32 | Baixa |
| `yato` | `/mcp/yato/` | Viagens (roteiros, dossiês, orçamento) | 26 | Média (pode lançar orçamento na Nami) |
| `mai` | `/mcp/mai/` | Séries de TV | 18 | Baixa |
| `frieren` | `/mcp/frieren/` | Livros e mangás | 17 | Baixa |
| `akane` | `/mcp/akane/` | Filmes | 16 | Baixa |
| `calendar` | `/mcp/calendar/` | Google Calendar | 8 | Média |
| `kurisu` | `/mcp/kurisu/` | Base de conhecimento (RAG) e Caderno de notas | 7 | **Alta** (notas pessoais) |
| `lucy` | `/mcp/lucy/` | Email (Gmail, somente leitura) | 3 | **Alta** (emails pessoais) |

> **Nunca libere `legacy`:** `/mcp/legacy/` é apenas a ponte legada vazia em processo de remoção; mantenha-a fora de `MAKIMA_MCP_EXTERNAL_DOMAINS`.

### Como liberar no Dokploy

Não é preciso alterar código Python — `mcp_servers/makima/auth.py` já lê os domínios permitidos dinamicamente da variável de ambiente.

#### Opção A — Expansão gradual (recomendada)

1. No **Environment** do Dokploy, acrescente apenas os domínios desejados em `MAKIMA_MCP_EXTERNAL_DOMAINS`:
   ```env
   MAKIMA_MCP_EXTERNAL_DOMAINS=kaguya,makima,kurisu,frieren
   ```
2. No serviço `mcp` → **Domains**, adicione os paths correspondentes (`/mcp/kurisu`, `/mcp/frieren`) apontando para a porta `8090` (ou use `/mcp` diretamente, confiando na allowlist do `auth.py`).
3. Faça **Redeploy** do serviço `mcp`.

#### Opção B — Liberar todos os 12 domínios de uma vez

1. Confirme que o host `mcp.gusstavo42-labs.com` encaminha os caminhos MCP para a porta `8090`; o Path atual em **Domains** é `/`.
2. No **Environment** do Dokploy, defina a lista completa dos 12 domínios de produção (sem `legacy`):
   ```env
   MAKIMA_MCP_EXTERNAL_DOMAINS=kaguya,makima,nami,frieren,akane,komi,marin,mai,lucy,kurisu,journal,yato,calendar
   ```
3. Faça **Redeploy** do serviço `mcp`.

Mesmo com `/mcp` aberto no Traefik, a Camada 2 (`BearerAuthMiddleware`) continua bloqueando requisições sem token (`401`) e rejeitando `/mcp/legacy/` (`403`).

### Como registrar múltiplos MCPs nos clientes

O Bearer token externo é o mesmo do cliente; você só duplica a entrada mudando o nome e o path (`/mcp/<domínio>/`).

**Exemplo em JSON (Antigravity `mcp_config.json`, Cursor, Copilot CLI):**

```json
{
  "mcpServers": {
    "kaguya": {
      "serverUrl": "https://mcp.gusstavo42-labs.com/mcp/kaguya/",
      "headers": { "Authorization": "Bearer <SEU_TOKEN>" }
    },
    "kurisu": {
      "serverUrl": "https://mcp.gusstavo42-labs.com/mcp/kurisu/",
      "headers": { "Authorization": "Bearer <SEU_TOKEN>" }
    },
    "nami": {
      "serverUrl": "https://mcp.gusstavo42-labs.com/mcp/nami/",
      "headers": { "Authorization": "Bearer <SEU_TOKEN>" }
    },
    "calendar": {
      "serverUrl": "https://mcp.gusstavo42-labs.com/mcp/calendar/",
      "headers": { "Authorization": "Bearer <SEU_TOKEN>" }
    }
  }
}
```

*(Para Copilot CLI adicione `"type": "http"` e `"tools": ["*"]` usando `"url"` em vez de `"serverUrl"`; para VS Code use `"servers"` com `"type": "http"` e `"url"`.)*

**Exemplo em lote no Claude Code:**

```bash
TOKEN="<TOKEN_CLAUDE>"
for domain in kaguya nami frieren akane komi marin mai lucy kurisu journal yato calendar; do
  claude mcp add --scope user --transport http "$domain" \
    "https://mcp.gusstavo42-labs.com/mcp/${domain}/" \
    --header "Authorization: Bearer ${TOKEN}"
done
```

### ⚠️ Alerta importante: 382 tools e limite de contexto

Mesmo liberando os 12 domínios no servidor, **evite deixar todos os 12 servidores MCP ligados simultaneamente em toda sessão**:

- **GitHub Copilot no VS Code** impõe um teto próximo de **128 tools ativas** por requisição — só `kaguya` (111) + `nami` (67) já ultrapassam esse limite e fazem ferramentas serem descartadas ou bloqueadas.
- **Claude Code, Antigravity, Cursor e Gemini CLI** injetam as definições/schemas de todas as tools ativas no contexto, consumindo milhares de tokens extras a cada turno e aumentando a chance de o modelo escolher a tool errada.

**Boas práticas:**
- Cadastre os domínios que você usa, mas **ative apenas 1 a 3 por vez** (pelo seletor de tools do VS Code, pelo painel **Manage MCP Servers** no Antigravity, pelo `/mcp` no Claude Code ou usando arquivos `.mcp.json` por workspace).
- Quando **só a Kaguya** estiver conectada (sem `/mcp/calendar/`), compromissos devem ser criados via `create_task(type="event")` na Kaguya — ela já espelha compromissos com o calendário sem precisar expor o domínio `calendar`.

---

## Fallback: túnel SSH (loopback do VPS)

O container `makima-mcp` continua publicando `127.0.0.1:8090:8090` no VPS (`docker-compose.yml`). Se o domínio público `mcp.gusstavo42-labs.com` estiver fora do ar (ou para testar com `MAKIMA_MCP_TOKEN` sem abrir na internet):

1. Abra o túnel na sua máquina:
   ```bash
   ssh -N makima-tunnel
   ```
2. Aponte o cliente para `http://localhost:8090/mcp/<domínio>/` em vez de `https://mcp.gusstavo42-labs.com/mcp/<domínio>/`.

Os detalhes de configuração dos aliases `makima-vps` / `makima-tunnel` e keepalive no `~/.ssh/config` estão documentados em [`mcp_servers/makima/AGENTS.md`](../../mcp_servers/makima/AGENTS.md#fallback-túnel-ssh-loopback-do-vps).

---

## Troubleshooting rápido

| Sintoma / Código | Causa provável | Como resolver |
|---|---|---|
| `307 Temporary Redirect` ou `401` logo após conectar | Faltou `/` no final da URL (`/mcp/kaguya` em vez de `/mcp/kaguya/`) | Adicione a barra final em todas as URLs MCP |
| `401 {"error": "unauthorized"}` | Header `Authorization` ausente, sem prefixo `Bearer `, token errado ou faltou Redeploy após alterar `MAKIMA_MCP_EXTERNAL_TOKENS` | Confira o header completo `"Bearer <token>"`, valide sem espaços extras e faça Redeploy do `mcp` no Dokploy |
| `403 {"error": "forbidden"}` | Token externo válido, mas o domínio pedido não está em `MAKIMA_MCP_EXTERNAL_DOMAINS` | Adicione o domínio na variável `MAKIMA_MCP_EXTERNAL_DOMAINS` (nunca `legacy`) e faça Redeploy |
| `404 Not Found` | Path ainda não roteado no Traefik/Dokploy | Adicione `/mcp/<domínio>` (ou `/mcp`) em **Domains** do serviço `mcp` no Dokploy |
| `421 Invalid Host header` | Regressão de proteção anti-DNS-rebinding em algum `FastMCP` | Confira `transport_security=_INSECURE_TRANSPORT` em [`mcp_servers/makima/app.py`](../../mcp_servers/makima/app.py) |
| Cliente abre navegador / tenta fluxo OAuth após `401` | O cliente enviou o `initialize` inicial sem o header `Authorization` | Verifique a sintaxe do arquivo do cliente (`"servers"` no VS Code, `"httpUrl"` no Gemini CLI, `${env:VAR}` em vez de `$VAR` no VS Code) |
