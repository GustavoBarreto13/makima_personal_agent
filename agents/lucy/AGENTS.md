# AGENTS.md — agents/lucy

## O que é este agente

**Lucy** é o agente de email (Gmail) do sistema Makima. Inspirada em Lucy de
*Cyberpunk: Edgerunners* — netrunner fria e eficiente, direta, sem enrolação.

Duas metades independentes (spec 032):

1. **Agente interativo `lucy_agent`** (singleton ADK, sem MCP) — **somente leitura** via
   IMAP: ver não lidos/recentes, buscar no inbox, abrir um email. Zero mutação da caixa.
2. **Script agendado `scripts/send_lucy_digest.py`** — roda diário às 08:00
   (America/Sao_Paulo) via `scheduler/`: busca os emails de ontem (cap 50), classifica
   cada um com o Gemini, aplica labels no Gmail (não arquiva — decisão do usuário,
   2026-08-15), envia o digest por `scheduler/notify_channels.send_notification` (grava na Central de
   Avisos e entrega nos canais configurados — ver "Digest" e "Sub-tag Newsletter"), e persiste o
   histórico na tabela `lucy_emails`.

Aposenta o script externo `n8n-python-scripts/lucy_email_agent/main.py`.

---

## Arquitetura

```
Telegram (usuário)
    ↓
Makima (coordinator)
    ↓
lucy_agent (Agent ADK — singleton, sem MCP)
    └── tools.py (read-only: fetch_recent_emails, search_emails, get_email)
            └── gmail_imap.py → IMAP (imap.gmail.com)

scheduler (makima-scheduler, 08:00 America/Sao_Paulo)
    ↓
scripts/send_lucy_digest.py
    ├── gmail_imap.fetch_emails()      → busca emails de ontem
    ├── tools.classify_emails()        → Gemini one-shot (google-genai)
    ├── gmail_imap.apply_label()        → só labels, não arquiva
    ├── tools.build_telegram_digest()  → HTML do digest
    ├── notify_channels.send_notification()  → Central de Avisos + canais (kind=lucy_digest)
    └── tools.persist_classified()     → upsert em lucy_emails
```

**Lucy é singleton** — não usa `McpToolset`, não precisa de factory function.
Instância global `lucy_agent` em `agent.py`, importada diretamente pelo coordinator.

---

## Módulos

| Arquivo | Papel |
|---|---|
| `gmail_imap.py` | Camada IMAP **pura**: `_connect`, `_decode` (RFC2047), `fetch_emails`, `get_email_full`, `apply_label`/`archive` (escrita — usadas só pelo digest), `yesterday_search_criteria` |
| `tools.py` | 3 tools read-only do agente + `classify_emails` (Gemini) + `build_telegram_digest` + `persist_classified` + `_ensure_tables` |
| `agent.py` | `lucy_agent` singleton (persona Lucy, `gemini-4-hydrogen`) |
| `schema_pg.sql` | Tabela `lucy_emails` |

---

## Garantia de somente-leitura (estrutural, não por prompt)

`gmail_imap.apply_label()` e `gmail_imap.archive()` existem no módulo (usadas pelo
digest agendado), mas **não** são importadas em `agent.py` nem registradas em
`tools=[...]`. O `lucy_agent` literalmente não tem como chamar essas funções — não há
guarda de prompt que possa ser contornada por injeção, a ausência é estrutural.

---

## Schema PostgreSQL

### Tabela `lucy_emails`

Histórico de cada email processado pelo digest, autocontida (sem FKs — Princípio III).

| Campo | Tipo | Descrição |
|---|---|---|
| `id` | TEXT PK | UUID gerado em Python (`str(uuid.uuid4())`) |
| `gmail_uid` | TEXT UNIQUE NOT NULL | **X-GM-MSGID** (id permanente do Gmail) — chave do upsert idempotente |
| `from_name` / `from_addr` | TEXT | Remetente (nome decodificado RFC2047 / endereço) |
| `subject` | TEXT | Assunto decodificado |
| `category` | TEXT NOT NULL | Uma das 10 categorias fixas |
| `priority` | TEXT | `high` \| `medium` \| `low` |
| `summary` | TEXT | Resumo de 1 linha (IA) |
| `action` | TEXT | `arquivar` \| `responder` \| `ler` \| `agir` \| `ignorar` |
| `received_date` | DATE | Data local (America/Sao_Paulo) de recebimento |
| `classified_at` | TIMESTAMPTZ | Momento da classificação; atualizado no upsert |

**Índice**: `idx_lucy_emails_cat_date ON lucy_emails (category, received_date DESC)`.

**Upsert (idempotência)**: `INSERT ... ON CONFLICT (gmail_uid) DO UPDATE SET ...` —
reexecutar o digest para o mesmo dia sobrescreve o registro existente (Clarification
2026-07-05), nunca duplica.

**Por que `gmail_uid` = X-GM-MSGID e não o IMAP UID**: o IMAP UID é único só dentro da
mailbox e pode, em teoria, ser reatribuído (`UIDVALIDITY`); o X-GM-MSGID é imutável e
global à conta Gmail — chave estável para o histórico entre execuções.

---

## Enum de categorias (fixo, copiado do script base)

| Categoria | Emoji | Tratamento no digest |
|---|---|---|
| `Art / Hobbies` | 🎭 | grupo normal |
| `Finance` | 💵 | grupo normal |
| `Knowledge` | 🎓 | grupo normal + alimenta o INTEL BRIEFING |
| `Shopping` | 🛒 | grupo normal |
| `Personal` | 👤 | grupo normal |
| `Health` | ⚕️ | grupo normal |
| `Security` | 🔒 | grupo normal + alimenta AÇÃO IMEDIATA |
| `Work` | 💼 | grupo normal |
| `Junk` | 🗑️ | **oculto** no digest; só label aplicada, **não arquiva** (decisão do usuário, 2026-08-15) |
| `Other` | 🗂️ | grupo normal; fallback de categoria inválida |

**Não arquiva nada** — o job diário só aplica labels; o email continua na inbox
independente da categoria. Arquivamento em massa é feito à parte, sob demanda, via
`scripts/clean_inbox_once.py`.

**Pré-requisito operacional**: as 10 labels precisam existir na conta Gmail antes do
primeiro digest — o script não as cria.

Valores fora do enum (vindos do Gemini) são normalizados: `category` → `Other`,
`priority` → `low`, `action` → `ler`.

---

## Classificação (Gemini one-shot, `google-genai`)

`classify_emails(emails)` chama `genai.Client(api_key=GEMINI_API_KEY).models.generate_content`
com `response_mime_type="application/json"` e `response_schema` (array de
`{uid, category, priority, summary, action}`). Modelo: `GEMINI_MODEL` (default
`gemini-4-hydrogen`, o mesmo dos agentes).

- System prompt + as 10 diretrizes de categorização são **cópia verbatim** do base
  (`n8n-python-scripts/lucy_email_agent/main.py`).
- Retry com backoff exponencial (`_MAX_RETRIES=3`, `_RETRY_BACKOFF=15s`) — falha após
  esgotar as tentativas levanta `ClassificationError` (falha estrutural, aborta o job).
- `resp.usage_metadata` alimenta o rodapé de tokens/custo do digest.

**Diferença do contrato do base**: o schema aqui é só o **array** de classificações — o
`overview`/`intel_briefing`/`action_items` do script antigo (que vinham do próprio
Gemini) são **derivados algoritmicamente** em `build_telegram_digest`:
- `overview`: frase determinística com a contagem de emails não-Junk.
- `INTEL BRIEFING`: concatenação dos `summary` dos emails `Knowledge`.
- `AÇÃO IMEDIATA`: emails `Security` ou (`priority=high` E `action` em `agir`/`responder`).

---

## Digest (`build_telegram_digest`)

Layout herdado do base, HTML (`parse_mode=HTML` no Telegram):

```
🕸️ LUCY — Net Scan Matinal
━━━━━━━━━━━━━━━━━━
"overview (voz Lucy)"

🌐 INTEL BRIEFING:
[resumo consolidado do Knowledge]

🚨 AÇÃO IMEDIATA:
• item crítico 1
• item crítico 2

🎭 Art / Hobbies (N)
  🔴/🟡/🟢 resumo

━━━━━━━━━━━━━━━━━━
🧠 Tokens: X in | Y out
💸 Custo: ~$Z
🕗 HH:MM
```

Caso sem emails (FR-011): mensagem de "caixa limpa", sem seções, sem tratar como erro.
Caso **só newsletters** (nada classificado fora delas, `newsletter_count > 0`): mensagem curta "Só newsletters na rede ontem — nada urgente" com a contagem e o aviso de que estão na Central de Avisos. Sem nada e sem newsletter: "A rede estava quieta ontem".

---

## Tools do `lucy_agent` (contrato A — somente leitura)

| Tool | Retorno |
|---|---|
| `fetch_recent_emails(limit=10, unread_only=False)` | `{"status":"ok","emails":[{uid, from_name, from_addr, subject, date}...]}` |
| `search_emails(query, limit=10)` | Mesmo formato + `snippet` |
| `get_email(uid)` | `{"status":"ok","email":{from_name, from_addr, subject, date, body}}` |

Todas retornam `{"status":"error","message": str}` em falha — **nunca** levantam exceção.

No host MCP há ainda `preparar_digest_lucy(dia?)` (`digest_hermes.py`, spec 082): lê os e-mails já classificados de um dia
(padrão: ontem em São Paulo) para o Hermes escrever o digest. Somente leitura — não aplica label nem arquiva; newsletters
só são contadas (ficam na Central de Avisos). Retorna `{status, dia, total, newsletters, por_categoria, emails[]}`.

---

## Job agendado — `scripts/send_lucy_digest.py`

```bash
python -m scripts.send_lucy_digest
```

1. Busca emails de ontem (UTC-3, `SINCE/BEFORE`, cap 50) via `gmail_imap.fetch_emails`.
2. Classifica com `classify_emails` (falha estrutural → `sys.exit(1)`).
3. Para cada email: aplica label (não arquiva), em `try/except` por item — falha
   individual é logada e não derruba o lote (FR-015).
4. Monta o digest e o envia com `send_notification` (`kind='lucy_digest'`, `dedup_key=lucy_digest:<dia>`): fica gravado na
   Central de Avisos e vai aos canais da tela de Canais. Se **nenhum** canal recebeu, o job sai com erro (`return 1`) e
   **não** persiste o histórico. Com `MOTOR_LUCY_DIGEST=hermes` (spec 082) o envio é pulado: o Hermes escreve o aviso
   (cron `digest-lucy`, 8h15) a partir de `preparar_digest_lucy`; em `shadow` os dois saem para comparar.
5. Persiste o histórico via `persist_classified`.

Registrado no scheduler (`scheduler/registry.py`, job `lucy_digest`, `daily_at(8, 0)`) —
ver `scheduler/AGENTS.md` para o padrão geral de jobs.

---

## Sub-tag Newsletter (spec 078)

Newsletter **não é uma categoria nova**: é uma sub-tag de `Knowledge`. O e-mail continua com `category='Knowledge'`, ganha
`subcategory='Newsletter'` em `lucy_emails` e a label aninhada **`Knowledge/Newsletter`** no Gmail (além de `Knowledge`).

- `gmail_imap._parse_message` agora devolve `list_id`, `list_unsubscribe`, `list_unsubscribe_post`, `has_list_headers` e o `html` cru.
- `tools.classify_newsletters(emails)` (Gemini, só sobre os de Knowledge) decide `is_newsletter` e escreve o resumo de 2–3 frases;
  `has_list_headers` é indício forte, não decisivo. `tools.mark_newsletters` grava a sub-tag.
- O digest (`scripts/send_lucy_digest.py`) publica cada edição na **Central de Avisos** (`kind='newsletter'`, HTML sanitizado,
  `dedup_key=lucy:<X-GM-MSGID>`) — remetente oculto/descadastrado fica de fora — e passa a só **contar** as newsletters
  ("N newsletters novas na Central de Avisos"). O digest em si é gravado com `kind='lucy_digest'`; para ele ir (ou não) ao
  Discord/WhatsApp vale a tela de Canais (padrão: `NOTIFY_LONG_CHANNELS`, ou seja Discord — não Telegram).
- Ocultar/descadastrar: `notifications/newsletter.py` (one-click RFC 8058 só para https público, sem redirect; senão devolve o link).
  A Lucy segue **somente leitura**: a Makima nunca envia e-mail.
- **Piloto/backfill:** `python -m scripts.lucy_newsletter_backfill [--days 7] [--apply [--to-inbox]]` (dry-run por padrão).
  Limitação: busca na caixa de entrada (`label:knowledge newer_than:Nd`); e-mail já arquivado fica de fora.

---

## Variáveis de ambiente

| Variável | Obrigatório | Descrição |
|---|---|---|
| `GMAIL_USERNAME` | sim | Endereço Gmail (login IMAP) |
| `GMAIL_APP_PASSWORD` | sim | Senha de app do Gmail (não a senha normal — IMAP + 2FA) |
| `GEMINI_API_KEY` | sim | Chave do Gemini (classificação) |
| `GEMINI_MODEL` | não (default `gemini-4-hydrogen`) | Modelo usado na classificação |
| `TELEGRAM_BOT_TOKEN` / `TELEGRAM_ALERT_CHAT_ID` | não (canal Telegram) | Um dos canais do `send_notification` (reusa o par do scheduler); os canais efetivos vêm da tela de Canais / `NOTIFY_*` |
| `MOTOR_LUCY_DIGEST` | não (`python`) | `python` / `shadow` / `hermes`: quem escreve o aviso do digest (spec 082); precisa estar no scheduler e no `makima-mcp` |
| `DATABASE_URL` | sim | PostgreSQL compartilhado — `lucy_emails` |

---

## Escopo (o que NÃO faz)

- Não envia, responde, arquiva, deleta ou marca emails pelo agente interativo.
- Não usa OAuth/Gmail API — IMAP + senha de app, decisão do usuário.
- Não porta o `clean_inbox.py` do n8n como rotina: a limpeza em massa é só o script manual `scripts/clean_inbox_once.py` (uso pontual, fora do digest).
- Não tem tela no webapp para `lucy_emails` — schema pronto, UI é fase futura.
