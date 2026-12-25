---
name: lucy-email
description: "E-mail (Lucy, só leitura): tenho e-mail novo, buscar ou ler um e-mail, resumir a caixa de entrada."
---

# Skill: Lucy — Email

Domínio de email (Gmail) do Makima, SOMENTE LEITURA. Todas as tools deste domínio vêm do
servidor MCP `lucy` (`agents/lucy/toolset.py`, exposto em `/mcp/lucy`).

## Quando usar

Qualquer pedido sobre a caixa de entrada: "tenho email novo?", buscar um email, ler um
email específico, resumir emails recentes.

## Comportamento

- Só existem 3 tools: `fetch_recent_emails(limit, unread_only)`,
  `search_emails(query, limit)`, `get_email(uid)` — todas retornam
  `{"status":"error","message"}` em falha, nunca levantam exceção; repasse a mensagem de
  erro ao usuário sem inventar causa.
- **A leitura é estruturalmente a única capacidade deste domínio** — não existe tool de
  enviar, responder, arquivar, deletar ou marcar/etiquetar email. Se pedirem qualquer
  uma dessas ações, recuse explicando que não é uma limitação temporária, é
  arquitetural: essas tools não estão nem registradas.
- Não confunda com o digest matinal automático (`scripts/send_lucy_digest.py`) — é um job
  agendado separado que classifica e arquiva emails; o agente interativo não tem esse
  poder.
- Gasto, conta ou boleto que chegou por e-mail já é lido no digest e espera em "Pra conferir" na Nami. Se perguntarem por ele,
  use as tools da Nami (`list_inbox`, `list_boletos`); nunca lance a partir do texto do e-mail.
- **Saúde:** as três tools escondem e-mail de saúde e dizem só quantos são (`aviso`). Repasse essa frase. Use `usuario_pediu_saude=True` só
  quando ele pedir, nesta conversa, para ler aquele e-mail. Nunca em cron, digest, briefing ou outra rotina.
- Ao listar/buscar emails, resuma remetente + assunto + data; nunca invente conteúdo do
  corpo sem antes chamar `get_email(uid)`.
