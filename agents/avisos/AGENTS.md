# AGENTS.md — agents/avisos

## O que é

Domínio MCP **`avisos`** (spec 082): a única saída dos crons e webhooks "pensantes" do Hermes. Não é um agente com
personalidade — é um pacote com **uma tool**, `enviar_aviso`, que grava um aviso na Central de Avisos (`notifications/`)
e o distribui pelos canais configurados na tela de Canais.

Registrado em `mcp_servers/makima/registry.py::DOMAINS["avisos"]` (rota `/mcp/avisos`). **Fica fora do endpoint agregado**
`/mcp/makima` (`AGGREGATE_EXCLUDED`): é para o Hermes, não para o claude.ai.

## Arquivos

| Arquivo | Papel |
|---|---|
| `toolset.py` | `TOOLS = [enviar_aviso]`, `TIPOS_PERMITIDOS` e `markdown_para_html()` |

## `enviar_aviso(tipo, titulo, texto, resumo, chave_dedup?, origem?, job?)`

1. **Tipo em lista fechada** (`TIPOS_PERMITIDOS`): o modelo não inventa tipo e conteúdo vindo de webhook não se passa por
   aviso de outro sistema. Tipo novo exige acrescentar aqui **e** em `notifications/kinds.py`.
2. **Limites**: título 120, resumo 240, texto 6000 caracteres (texto maior volta como erro com dica para resumir).
3. **Markdown → HTML** (`markdown_para_html`): escapa todo HTML recebido *antes* de converter `**negrito**`, `*itálico*`,
   `` `código` ``, `[texto](https://…)` (só http/https) e itens `- ` — nada vindo do modelo vira tag por acidente.
4. **Chave de motor** (`job`, `agents/motor.py`, env `MOTOR_<JOB>`): `python` → devolve `ignored` (o job Python ainda é o
   dono); `shadow` → título ganha "(beta)" e a chave de dedupe ganha prefixo `shadow:` (a sombra nunca ocupa a chave do
   aviso real); `hermes` → grava normalmente.
5. **Dedupe**: sem `chave_dedup` gera `avisos:<uuid>`; com chave repetida devolve `duplicado=True`.
6. **Gravação e envio**: `scheduler.notify_channels.send_notification(kind=tipo, source_ref=origem)` (imports tardios, para
   o scheduler/banco só carregarem quando a tool roda). `origem` (nome do cron/rota) é como "Conversar sobre isso" acha a
   sessão do Hermes.

Retorno: `{"status": "ok", "id", "duplicado"}`, `{"status": "ignored", ...}` ou `{"status": "error", "message", "hint"}`.

## Regras

- Chamar **no fim** da rotina, uma vez, com o resultado já pensado. Não é para responder o usuário numa conversa.
- Sem nada relevante a avisar: **não chamar** (nada de aviso vazio).
- Testes: `tests/test_avisos_motor.py`.
- Integração e catálogo de tipos: `notifications/AGENTS.md`; contratos dos webhooks: `hermes/AGENTS.md`.
