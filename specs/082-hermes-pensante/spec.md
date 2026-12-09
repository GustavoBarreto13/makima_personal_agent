# Feature Specification: Hermes pensante

**Feature Branch**: `082-hermes-pensante`

**Created**: 2026-12-09

**Status**: In progress (Fase 0 concluída; plano em `plan.md`; tarefas na Kaguya: #719, lista "Makima Project")

**Input**: "Sinto que meu Hermes é subutilizado." A auditoria de 09/12/2026 mostrou 0 jobs em `hermes cron`, só as 3 rotas de webhook `notify-*` (repasse sem agente), 12 skills de um domínio cada e memória longa quase vazia.

## User Scenarios & Testing

### User Story 1 - Avisos que pensam, na Central de Avisos (Priority: P1)

Na sexta à noite e no domingo recebo na Central de Avisos (e no push) um plano de fim de semana e uma auditoria da semana que cruzam Nami, Kaguya, Komi, Violet e mídia. No meio da semana recebo propostas de tarefa a partir de e-mails que pedem ação.

**Independent Test**: `hermes cron run fechamento-sexta` cria um aviso do tipo `makima_semana` na central; rodar sem nada relevante não cria aviso.

**Acceptance Scenarios**:
1. **Given** o cron `fechamento-sexta`, **When** ele roda, **Then** um aviso aparece na aba e no push, sem gravar nada em Nami/Kaguya.
2. ~~**Given** o mesmo e-mail já proposto ontem, **When** `caca-pendencias` roda, **Then** não há aviso repetido.~~ **Cancelado (09/12/2026):** o aviso de e-mail é um só, o digest da Lucy escrito pelo Hermes (`digest-lucy`); ver "Desvios" em `plan.md`.
3. **Given** a memória do usuário, **When** o cron roda, **Then** ele conhece as preferências (lidas por `memoria_leitura.py`) e a memória não é alterada.

### User Story 2 - Conversar sobre um aviso (Priority: P1)

Abro um aviso e toco em "Conversar sobre isso": entro numa conversa com a Makima que já sabe tudo o que o cron leu e decidiu.

**Independent Test**: no aviso de um cron, perguntar "por que você sugeriu X?" e receber uma resposta que cita dados lidos pelo cron; tocar de novo reabre a mesma conversa.

**Acceptance Scenarios**:
1. **Given** um aviso de cron/webhook, **When** toco em "Conversar sobre isso", **Then** é criado um fork da sessão de origem (`app-aviso-<id>`) e a sessão original não ganha mensagens.
2. **Given** um aviso sem sessão de origem (job Python, sombra), **When** toco no botão, **Then** a conversa abre com o corpo do aviso como contexto.
3. **Given** o chat do dia, **When** anexo um aviso pelo seletor, **Then** a resposta usa o conteúdo dele.

### User Story 3 - Skills que cruzam domínios (Priority: P2)

"Vou encontrar a Ana amanhã", "tenho 2h livres sem gastar" e um áudio contando o dia viram fluxos compostos.

**Acceptance Scenarios**:
1. **Given** um despejo do dia, **When** a skill roda, **Then** ela lista as ações e só grava depois de um "sim" explícito.

### User Story 4 - Migrar os avisos fixos do scheduler com segurança (Priority: P2)

`budget_alert`, `monthly_report`, `weekly_review_reminder`, `kaguya_digest`, `violet_weekly_review` e `lucy_digest` passam a ser escritos pelo Hermes, primeiro em modo sombra ao lado do job atual.

**Acceptance Scenarios**:
1. **Given** `MOTOR_<JOB>=shadow`, **When** os dois rodam no mesmo dia, **Then** o aviso do Hermes sai com "(beta)", **não** grava estado (nenhum segundo digest pendente) e o job Python segue normal.
2. **Given** `MOTOR_<JOB>=hermes`, **When** o scheduler dispara, **Then** o job Python não roda.
3. **Given** o `nami-orcamento` sem mudança desde ontem, **When** roda, **Then** o LLM nem é chamado (`--monitor-script`).

### User Story 5 - Webhooks que leem e pensam (Priority: P3)

Alertas do Uptime Kuma, notificações de banco e leituras salvas viram avisos com contexto, via rotas com agente, sem tocar na escrita da Nami/Kaguya.

**Acceptance Scenarios**:
1. **Given** um alerta do Kuma que já voltou ao normal, **When** chega em `infra-alerta`, **Then** nenhum aviso (ruído).
2. **Given** uma notificação de compra simulada por `curl`, **When** chega em `banco`, **Then** um aviso propõe o lançamento e **nada é gravado** até eu confirmar na conversa.
3. **Given** uma chamada a `/api/hooks/banco` sem token, **Then** 401.

## Requirements
- **FR-001** O motor dos crons é o `hermes cron`; a memória é lida por script e **nunca gravada** pelo cron.
- **FR-002** Toda saída automática passa por `enviar_aviso` (kind do catálogo, dedup, silêncio quando não há nada).
- **FR-003** Toolset de `webhook` = `[web, avisos, kurisu]`; conteúdo externo nunca alcança escrita da Nami/Kaguya.
- **FR-004** Todo `salvar_*` valida o que o Hermes devolve antes de gravar.
- **FR-005** `MOTOR_<JOB>` (`python` | `shadow` | `hermes`, padrão `python`) controla a migração e permite voltar.
- **FR-006** A porta 8644 do Hermes nunca é pública; só o proxy `/api/hooks/{rota}` do `makima-web`, com token por rota.

## Fora de escopo
Android/mobile (MacroDroid, share do celular, push com botões): entrega própria (tarefa #729). Aqui só fica o servidor pronto, com contrato JSON e exemplos de `curl` em `hermes/AGENTS.md`.
