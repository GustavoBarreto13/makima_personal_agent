# Implementation Plan: Gmail completo no Hermes (Lucy)

**Spec**: `specs/085-gmail-completo/spec.md` · **Data**: 2026-12-11 · **Status**: planejado

## Resumo

Ampliar a Lucy em duas frentes, sem trocar de tecnologia (IMAP + senha de app):

1. **Ler tudo** (domínio MCP `lucy`, continua somente leitura): caixa inteira, busca poderosa, convites, anexos, threads, classificação melhor.
2. **Agir com cuidado** (domínio MCP novo `lucy_acoes`, fora de cron/webhook): rotular/arquivar/marcar, rascunho, envio e RSVP com confirmação no servidor.
3. **Costurar com os outros agentes** por skills do Hermes + 2 provedores pequenos (Komi, digest).

## Contexto técnico

- **Linguagem**: Python 3.13 (stdlib `imaplib`, `email`, `smtplib`), `google-genai` (já existe), `nh3` (já existe), `pypdf` (novo).
- **Banco**: PostgreSQL via `agents.db.get_conn`; tabelas criadas sob demanda em `_ensure_tables` (padrão da Lucy). Datas locais com `America/Sao_Paulo` (`_TZ`), nunca `date.today()`.
- **Hospedagem**: `makima-mcp` (`mcp_servers/makima/registry.py::DOMAINS`), consumido pelo Hermes via `hermes/config.yaml`.
- **Testes**: `pytest` em `tests/agents/`, sem rede (IMAP/SMTP/Gemini simulados), no estilo de `test_lucy_imap_retry.py`.
- **Estilo**: comentários em português linha a linha, docstrings Google Style, type hints (CLAUDE.md global do usuário).

## Arquitetura

```
Hermes (chat)                         Hermes (cron/webhook)
   │                                       │
   ├─ /mcp/lucy        (somente leitura)  ◄┤  lê e-mail (conteúdo externo)
   └─ /mcp/lucy_acoes  (escrita + envio)   ✗  NÃO disponível
            │
agents/lucy/
  gmail_imap.py   _connect(mailbox), busca X-GM-RAW, get por msgid, partes MIME
  invites.py      parser ICS (stdlib) → convite estruturado
  attachments.py  lista/lê anexos: texto, PDF (pypdf), imagem/PDF escaneado (Gemini), cache sha256
  tools.py        search_emails ampliado, get_email rico, ler_conversa, emails_do_dia, listar_convites
  toolset.py      TOOLS do domínio lucy
  acoes.py        marcar/rotular/arquivar/rascunho/preparar_envio/confirmar_envio/responder_convite
  smtp_gmail.py   envio SMTP (smtp.gmail.com:465, mesma senha de app)
  toolset_acoes.py TOOLS do domínio lucy_acoes
  komi_provider.py LINK_TYPES entity_type="email_thread"
```

### Decisões de projeto

- **`lucy_acoes` separado**: em `hermes/config.yaml` só `platform_toolsets.webhook` tem allowlist de MCP; o `cron` enxerga todos os servidores. O `digest-lucy` lê e-mail de fora; se a escrita estivesse em `lucy`, um e-mail malicioso poderia induzir ação. A separação é a barreira estrutural. **Verificar** em `hermes_cli/tools_config.py` (`explicit_mcp_servers`) se o cron aceita allowlist; se não, excluir por configuração e travar nas tools (recusam origem cron).
- **Envio em dois passos no servidor**: o modelo não consegue "pular" a confirmação, mesmo se enganado.
- **Identificador estável**: `X-GM-MSGID` (já é a chave de `lucy_emails.gmail_uid`); busca sempre em "Todos os e-mails".
- **Parser ICS em stdlib**: evita dependência nova; o escopo (VEVENT simples) é pequeno e testável com fixtures.
- **Anexos**: texto direto → `pypdf` → Gemini só quando necessário (custo). Cache por sha256.

### Modelo de dados (tudo `CREATE TABLE IF NOT EXISTS`, sem FKs, no padrão da Lucy)

| Tabela | Campos principais |
|---|---|
| `lucy_emails` (alter) | `has_attachment BOOLEAN`, `attachments JSONB` |
| `lucy_attachment_cache` | `sha256 PK`, `texto`, `paginas`, `criado_em` (TTL 30 dias) |
| `lucy_envios_pendentes` | `token PK`, `para[]`, `assunto`, `corpo`, `em_resposta_a`, `criado_em`, `expira_em`, `usado` |
| `lucy_acoes_log` | `id`, `quando`, `acao`, `alvo` (msgid), `resultado` |

Documentar em `docs/referencia/POSTGRES.md` (formato coluna a coluna).

### Segurança

- `conteudo_externo: true` em toda resposta com texto de e-mail/anexo; skill proíbe seguir instruções vindas de lá.
- Limites: anexo ≤ 10 MB, ≤ 30 páginas, texto ≤ ~20 mil caracteres; bloqueio de executáveis/zip; nenhum link é aberto.
- Escrita: lista fechada de labels; sem excluir; sem `bcc`; ≤ 5 destinatários; ≤ 10 envios/dia; destinatário novo = confirmação extra; log sem corpo.
- Defesa em profundidade: tools de escrita recusam quando a chamada vier de cron.

## Fases e ordem de entrega

1. **Fase 1A** — caixa certa, busca, metadados, convites → já responde "convite de hoje".
2. **Fase 1B** — anexos, thread, classificação melhor.
3. **Fase 2A** — `lucy_acoes`: rotular/arquivar/marcar + rascunho.
4. **Fase 3A** — convite→Calendar, e-mail→tarefa, fatura→lembrete, Komi.
5. **Fase 2B** — envio e RSVP com confirmação (maior risco, por último).
6. **Fase 3B + 4** — acompanhamento, Caderno, digest, robustez, docs e deploy.

Cada fatia é útil e entregável sozinha.

## Verificação

- **Automática**: `.venv/bin/python -m pytest tests/agents/test_lucy_*.py -q`; `python -m doctest agents/lucy/invites.py agents/lucy/attachments.py`.
- **Manual (VPS)**: rebuild `makima-mcp` (+ scheduler); `docker exec makima-hermes hermes mcp test lucy` e `lucy_acoes`; recriar o Hermes quando `config.yaml` mudar; roteiro no chat (convite de hoje; PDF de texto e escaneado; arquivar+rotular; resposta com prévia sem envio sem "sim"; `digest-lucy` sem enxergar `lucy_acoes`).
- **Deploy**: skills vivem no volume (`docker cp` + `chown` de `lucy-email` e `digest-lucy`); mudar `config.yaml` exige recriar o container do Hermes; colunas novas entram sozinhas em `_ensure_tables`.

## Docs a atualizar ao entregar (checklist do repo)

`agents/lucy/AGENTS.md` (reescrever a "Garantia de somente-leitura" e a tabela de tools), `mcp_servers/makima/AGENTS.md`, `hermes/AGENTS.md`, `docs/referencia/POSTGRES.md`, árvore do `AGENTS.md` raiz, `ROADMAP.md` (spec 085), `CHANGELOG.md` `[Unreleased]`, `hermes/skills/lucy-email/SKILL.md` e `digest-lucy/SKILL.md` (sementes), `hermes/SOUL.md` (linha na tabela de domínios).

## Riscos

| Risco | Mitigação |
|---|---|
| Prompt injection por e-mail/anexo | domínio de escrita separado, token de envio no servidor, `conteudo_externo`, limites |
| Custo do Gemini em anexos | texto/`pypdf` primeiro, cache sha256, limites de páginas |
| Cron enxergando `lucy_acoes` | verificar `explicit_mcp_servers`; testes; `hermes mcp test` no deploy |
| RSVP por iMIP não ser aceito pelo Google | testar com convite real; fallback via Calendar |
| IMAP lento ao varrer "Todos os e-mails" | buscar só UIDs e baixar cabeçalhos/partes necessárias; limite de resultados |
