# Violet: carta para mim no futuro — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: superpowers:subagent-driven-development. Steps use checkbox syntax.

**Goal:** lacrar uma carta que fica escondida até uma data e chega como aviso.

**Architecture:** colunas novas em `journal_letters`; a máscara da carta escondida vive em `agents/journal/tools.py` e todo leitor passa por ela; um job diário cria o aviso na Central.

**Tech Stack:** Python/psycopg2/FastAPI, APScheduler, React/TS + Design System Makima.

**Spec:** `docs/superpowers/specs/2026-12-22-violet-carta-futuro-design.md`

## Global Constraints
- Datas em America/Sao_Paulo; nunca `CURRENT_DATE`, `NOW()::date`, `date.today()`, `toISOString().slice(0,10)`.
- Toda ação que grava/apaga tem Desfazer; a que não tem volta (abrir antes) confirma antes.
- Aviso **sem o texto da carta**. Sem streak, contagem regressiva ou cobrança.
- Comentários e docstrings (Google Style) em português, para iniciante.
- UI só com `webapp/frontend/src/design/` (skill `makima-design-system`).
- Testes de banco seguem `tests/agents/db_testing.py`; nunca apontar para o banco de produção.
- Sem push e sem deploy.

## Review Focus
- Busca (`q`) por palavra do corpo de carta escondida → não pode achar (Task 1).
- Carta escondida vinculada a pessoa, ou no conselho/revisão da Kurisu → sem trecho (Task 2).
- Job parado no dia da entrega → entrega no próximo dia, uma vez só (Task 3).
- Carta apagada (ou restaurada) → não aparece em contagem/Arquivo, não gera aviso (Tasks 1, 3).
- Editar rascunho tirando o "pro futuro" → `deliver_on` volta a nulo (Tasks 1, 4).

---

### Task 1: dados, máscara e ações (backend)
**Files:** Modify `agents/journal/tools.py`, `webapp/backend/routers/journal.py`; Test `tests/agents/test_violet_carta_futuro_db.py`.

**Produces:**
- Colunas `deliver_on DATE`, `opened_at`, `delivered_at`, `deleted_at TIMESTAMPTZ` (`ADD COLUMN IF NOT EXISTS`).
- Carta serializada ganha `deliver_on: str|None`, `opened_at: str|None`, `hidden: bool`. Se `hidden`, `body == ""`. Escondida = `status='sealed' AND deliver_on > hoje_SP AND opened_at IS NULL`.
- `create_letter(..., deliver_on: str|None=None)`; `update_letter(..., deliver_on=...)` (aceita `None` para limpar; omitido não mexe). `deliver_on <= hoje` → `{"status":"error"}`.
- `open_letter(letter_id)` (grava `opened_at`); `unseal_letter(letter_id)` (só com `deliver_on`, até 10 min após `sealed_at`); `delete_letter` vira soft delete; `restore_letter(letter_id)`. Vínculos em `person_links` são **mantidos** no apagar (para o restore); leitores filtram `deleted_at IS NULL`.
- Rotas: `POST /letters/{id}/open`, `/unseal`, `/restore`; `deliver_on` nos bodies de POST/PATCH.

- [ ] Testes que falham: `hidden`/`body==""` em `list_letters`, `list_all_letters`, `get_letter`, retorno de `seal_letter`; `list_all_letters(q=<palavra do corpo>) == []`; no dia da entrega `body` volta; data passada recusada; `open_letter` revela; `unseal_letter` ok aos 0 min e erro com `sealed_at` de 11 min atrás; apagar→some de listas, `letter_count` e `_has_content`; `restore_letter` traz de volta com `people`.
- [ ] Rodar `./scripts/makima-check backend tests/agents/test_violet_carta_futuro_db.py tests/agents/test_violet_076_db.py` e ver falhar.
- [ ] Implementar (um único trecho SQL/um único serializador para a máscara; filtrar `deleted_at` em todo SELECT de `journal_letters` em `tools.py`, `tools_stats.py`, `reflect.py`).
- [ ] Testes passam; commit.

### Task 2: vazamentos cruzados e MCP
**Files:** Modify `agents/journal/komi_provider.py`, `agents/kurisu/violet_context.py`, `agents/journal/toolset.py`, `agents/journal/agent.py`, `hermes/skills/violet-diario/SKILL.md`; Test mesmo arquivo da Task 1.

**Consumes:** Task 1. **Produces:** tools MCP `unseal_letter` e `restore_letter` (não expor `open_letter`: abrir antes é só na tela, com confirmação).

- [ ] Testes: provedor Komi (`_resolve_letters` e resumo da pessoa) devolve trecho vazio/`None` para escondida e omite apagada; `violet_context` não traz o corpo de escondida nem carta apagada.
- [ ] Falhar → implementar → passar.
- [ ] Skill do Hermes: como criar com `deliver_on`, confirmar a data, e desfazer. `grep -rn "journal_letters" agents scripts` e conferir que nenhum leitor ficou de fora. Commit.

### Task 3: entrega
**Files:** Modify `notifications/kinds.py`, `scheduler/jobs.py`, `scheduler/registry.py`, `agents/journal/tools.py`; Create `scripts/send_violet_letters.py`; Test mesmo arquivo.

**Produces:** `deliver_due_letters() -> list[int]` em `tools.py`; kind `violet_carta` (agent `violet`, `long: False`); job `violet_future_letters`, `daily_at(8, 0)`.

Aviso: título `Chegou uma carta sua`, corpo `Você escreveu em <dd/mm/aaaa>.`, `link` no formato dos deep links da Violet (`/violet/carta/<id>`), `dedup_key=f"violet_carta:{id}"`. Seguir o envio por canais dos avisos curtos já existentes (`scheduler/notify_channels.py`).

- [ ] Testes (envio mockado): vencida ontem e hoje entregam; amanhã, rascunho, apagada e já aberta não; segunda rodada devolve `[]`; falha no envio não marca `delivered_at`; corpo do aviso não contém o texto.
- [ ] Falhar → implementar → passar; commit.

### Task 4: tela
**Files:** Modify `webapp/frontend/src/pages/violet/{types.ts,violetApi.ts,components/LetterComposer.tsx,components/LetterCard.tsx,screens/Letters.tsx,screens/Write.tsx}`; Test `webapp/frontend/src/pages/violet/LetterFuture.test.tsx`.

**Consumes:** rotas e campos da Task 1.

- Compositor: controle "Pra mim no futuro" (desligado por padrão; ligado preenche Para = `Eu do futuro`), opções `1 mês`, `6 meses`, `1 ano`, `Outra data`. Datas a partir de `todayLocalISO()`.
- Lacrar: toast com **Desfazer** (chama unseal). Rasgar: toast com **Desfazer** (chama restore); trocar o texto da confirmação "para sempre".
- Escondida: card e leitura mostram título, data de escrita e `chega em <data>`, sem corpo nem contagem de palavras; botão `Abrir antes` com confirmação `Abrir agora? Não dá para "desler".`
- Conferir o deep link `/violet/carta/<id>` em `lib/routes.ts`.

- [ ] Testes: cada item acima; salvar com o controle desligado envia `deliver_on: null`; 31/08 + 1 mês → 30/09.
- [ ] Falhar → implementar → passar; `npm run audit:design`, `npm test` e build (Node 22); commit.

### Task 5: documentação
- [ ] `docs/referencia/POSTGRES.md`, `agents/journal/AGENTS.md`, `scheduler/AGENTS.md`, `webapp/docs/{API,FEATURE_MAP}.md`, `README.md` (se listar recursos da Violet), `CHANGELOG.md` `[Unreleased]`.
- [ ] `./scripts/makima-check guardrails`; commit.
