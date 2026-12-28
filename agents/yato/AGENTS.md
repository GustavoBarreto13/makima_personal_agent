# AGENTS.md — agents/yato

## O que é este agente

**Yato** é o agente de viagens do sistema Makima. Inspirado em Yato de *Noragami* —
o deus errante sem templo que atende qualquer pedido por 5 ienes. Escandaloso,
orgulhoso, obcecado por economia, mas competente e genuinamente protetor quando o
assunto é a segurança do viajante — sobretudo mobilidade urbana em cidade pequena
sem carro, o medo central que motivou esta fatia (066).

Responsabilidades:
- Catálogo de viagens (uma cidade por viagem) e roteiro dia a dia por período
- **Dossiê de mobilidade urbana do destino** — o diferencial do agente: protocolo
  de 7 passos que verifica Uber/99/InDrive/transporte público ANTES de o usuário
  comprar a viagem, nunca de memória
- Base de conhecimento de apps regionais de mobilidade ("Uber do interior")
- Matriz economia × conforto (categorias ANTT rodoviárias) — motor puro
- Checklist pré-embarque gerado a partir do dossiê
- Orçamento estimado × realizado, com lançamento atômico de gastos na Nami

MVP **sem nenhuma API paga**: zero variável de ambiente nova (FR-030). Cobertura de
apps e transporte público são heurísticas **declaradas**, nunca veredito — quem
decide é o protocolo de verificação manual conduzido passo a passo pelo agente.

---

## Arquitetura

```
Telegram/Hermes (usuário)
    ↓
yato_agent (Agent ADK — singleton, sem MCP)
    ├── tools.py            → fachada: trips, roteiro, checklist, orçamento,
    │                          cross-agent Nami, re-exports de tools_mobility.py
    ├── tools_mobility.py   → dossiê + protocolo de 7 passos + estratégia + apps
    └── comfort_matrix.py   → motor PURO (sem banco): matriz ANTT + fila de ROI

Webapp (/yato/*)
    ↓
webapp/backend/routers/travel.py  (fachada fina)
    └── agents/yato/tools.py       (ÚNICA dona da lógica de negócio)
```

**Yato é singleton** — não usa `McpToolset`, então não precisa de factory function.
Instância global `yato_agent` em `agent.py`, registrada em `coordinator/agent.py` e
exposta via MCP em `/mcp/yato` (`mcp_servers/makima/registry.py`, `DOMAINS["yato"]`).

---

## Banco de dados PostgreSQL

Schema completo em `agents/yato/schema_pg.sql`. Aplicar via:
```bash
docker exec makima-web sh -c "cd /app && python -m scripts.setup_schemas"
docker exec makima-web sh -c "cd /app && python -m scripts.seed_mobility_apps"
```

### Tabela `trips`

A viagem — raiz de tudo o mais. **Uma cidade por viagem** (decisão do clarify);
roteiro itinerante (A → B → C) se modela como viagens encadeadas.

| Campo | Tipo | Descrição |
|---|---|---|
| `id` | TEXT (UUID) | PK |
| `title` | TEXT | Título livre; vazio → UI monta "Cidade/UF" |
| `city` / `state_uf` | TEXT | Destino — `state_uf` sempre 2 letras |
| `start_date` / `end_date` | DATE | `end_date >= start_date`, intervalo ≤ 60 dias |
| `profile` | TEXT | `economia` \| `equilibrado` \| `conforto` |
| `status` | TEXT | `planejando` → `confirmada` → `em_curso` → `concluida`; `cancelada` de qualquer estado anterior |
| `deleted` | BOOLEAN | Lixeira: `restore_trip` devolve |

Entrar em `confirmada` pela primeira vez congela o dossiê de mobilidade da cidade
em `trip_mobility_snapshots` (ver abaixo) — na mesma transação do UPDATE.

### Tabela `trip_items`

Lugares do roteiro. Só `title` é obrigatório: `day_date` e `period` vazios são um lugar
guardado **sem dia** (`list_itinerary` devolve `days` e `unscheduled`). Com dia, o período
vale `manha` quando não vem; `start_time` é sempre opcional. `position` ordena dentro do par
`(day_date, period)`. Recusa `day_date` fora de `[trips.start_date, end_date]`.

`deleted_at` (aqui e em `trip_checklist_items`) é a lixeira: toda leitura filtra
`deleted_at IS NULL`, e o que passou de 30 dias some de vez na próxima exclusão.

### Tabelas `mobility_dossiers` + `mobility_checks`

O coração do agente. `mobility_dossiers` é **global por cidade** (`UNIQUE(city,
state_uf)`), reaproveitado entre viagens. `mobility_checks` guarda os 7 passos do
protocolo, um por `check_key`: `porte_cidade`, `uber`, `99`, `indrive`,
`transporte_publico`, `hospedagem_transfer`, `deslocamentos` — cada um com
`verdict` (`confirmado` \| `ausente` \| `inconclusivo` \| `pendente`), `source` e
`evidence`.

**Regra dura**: ausência de dado é sempre `inconclusivo`, nunca `ausente`.
`last_checked_at` > 180 dias marca o dossiê como `stale` (calculado na leitura,
não é coluna própria).

### Tabela `trip_mobility_snapshots`

Cópia congelada (`checks_payload` JSONB) dos 7 checks no momento em que a viagem
entrou em `confirmada` — preserva o que se sabia *na época*, mesmo que o dossiê
seja revalidado depois.

### Tabela `mobility_apps`

Base-semente (`scripts/seed_mobility_apps.py`, 14 apps do `research.md`) com
cobertura **declarada** por `coverage_scope` (`nacional` \| `regiao` \| `uf` \|
`cidades`) + `coverage_values`. Nunca decide disponibilidade sozinha.

### Tabela `trip_checklist_items`

Checklist pré-embarque. `origin` = `dossie` (gerado automaticamente, sem duplicar
`label`) ou `manual`.

### Tabela `trip_budget_items`

Estimado × realizado por categoria (`transporte_ida`, `transporte_volta`,
`hospedagem`, `alimentacao`, `mobilidade_local`, `passeios`, `outros`), com
`nami_transaction_ids` (array) vinculando as despesas lançadas na Nami.

---

## Tools disponíveis

Implementadas em `agents/yato/tools.py` (+ `tools_mobility.py`). Todas retornam
`{"status": "ok"|"error", ...}`.

| Tool | Descrição |
|---|---|
| `create_trip` / `list_trips` / `get_trip` / `update_trip` | CRUD de viagens; `update_trip` pode devolver `orphans_pending` |
| `delete_trip` | Soft delete (`deleted=TRUE`) — roteiro/checklist/orçamento ficam preservados |
| `resolve_trip_orphans` | Move para outro dia, deixa sem dia (`unschedule`) ou remove o que ficou fora das novas datas |
| `restore_trip` / `restore_itinerary_item` / `restore_checklist_item` / `restore_trip_expense` | Desfazem a exclusão (também no Hermes). O gasto volta na viagem e na Nami na mesma transação |
| `add_itinerary_item` / `list_itinerary` / `update_itinerary_item` / `delete_itinerary_item` | Roteiro dia a dia |
| `get_or_create_mobility_dossier` | Abre/retoma o dossiê da cidade — nunca pula pro veredito |
| `record_mobility_check` | Grava UM passo do protocolo por vez |
| `get_mobility_strategy` | Estratégia consolidada + passos pendentes |
| `suggest_mobility_apps` | Apps regionais candidatos — sempre "cobertura declarada" |
| `list_checklist` / `add_checklist_item` / `set_checklist_item_done` | Checklist (no `toolset.py`, ou seja, também para o Hermes/MCP) |
| `update_checklist_item` | Edita rótulo/categoria de um item. **Só no webapp** (`routers/travel.py`): não está no `toolset.py`, o Hermes não a enxerga |
| `delete_checklist_item` | Manda o item do checklist para a lixeira |
| `regenerate_checklist_from_dossier` | Gera itens a partir dos vereditos (sem duplicar, sem contradizer) |
| `recommend_comfort_class` | Fachada sobre `comfort_matrix.recommend()` |
| `set_trip_budget` / `get_trip_budget` / `list_trip_expenses` | Orçamento e histórico de gastos |
| `log_trip_expense` | **Cross-agent** — lança na Nami atomicamente |
| `delete_trip_expense` | **Cross-agent** — reverte a transação na Nami e decrementa `actual`, atomicamente (simétrico ao `log_trip_expense`) |
| `get_trip_readiness` | Resumo para a tela Início |

---

## Cross-agent: `log_trip_expense` / `delete_trip_expense` (Yato → Nami)

Únicos pontos do domínio que escrevem fora de suas próprias tabelas — mesmo padrão
de `complete_payment_task` (Kaguya↔Nami). `delete_trip_expense` é simétrico ao
`log_trip_expense`: em vez de chamar `create_transaction_on_cursor` (não existe
`delete_transaction_on_cursor` na Nami), executa o mesmo `UPDATE ... SET deleted
= TRUE` que `agents/nami/tools.py::delete_transaction` faz, direto no cursor
compartilhado — decrementa `actual` e remove o id de `nami_transaction_ids` na
mesma transação.

```python
with get_conn() as conn:
    with conn.cursor() as cur:
        tx = create_transaction_on_cursor(cur, ..., conta=account, source="yato")  # import lazy
        if tx["status"] != "ok":
            conn.rollback(); return {"status": "error", ...}
        cur.execute("UPDATE trip_budget_items SET actual = actual + ... WHERE ...")
```

Mapa de categoria Yato → Nami (fixo):

| Categoria Yato | Categoria Nami |
|---|---|
| `alimentacao` | `Alimentacao` |
| `transporte_ida` / `transporte_volta` / `mobilidade_local` | `Transporte` |
| `hospedagem` / `passeios` / `outros` | `Viagem` |

`account` é parâmetro **obrigatório** de `log_trip_expense` — sem default financeiro, mesma
regra de `complete_payment_task` da Kaguya (agente confirma a conta com o usuário antes de
chamar; webapp usa o seletor do `ExpenseForm`, com as contas de `namiApi.getAccounts()`).
Bug de produção corrigido: a versão original resolvia silenciosamente para uma conta fixa
`"Generico"` que nunca existiu nas contas reais (`Itaú`/`Nubank`) — todo lançamento de gasto
falhava. Achado ao validar `delete_trip_expense` ao vivo via MCP em produção.

Falha em qualquer lado (categoria Nami inválida, conta inexistente) ⇒
`conn.rollback()` ⇒ nada é gravado dos dois lados.

---

## Motor puro: `comfort_matrix.py`

Sem banco, sem rede — `recommend(hours, night, profile, has_ride_app)`. Categorias
ANTT (`convencional` → `executivo` → `semi_leito` → `leito` → `leito_cama`) com o
"custo de exaustão": acima de 8h noturno ⇒ no mínimo `semi_leito`; acima de 12h
noturno ⇒ `leito_cama` como possível substituto de uma diária de hotel. Fila de
ROI (`transfer_privativo > upgrade_hospedagem > passeio_privativo >
executiva_domestica`), com o transfer subindo quando `has_ride_app=False`.

Testado isoladamente em `tests/agents/test_yato_comfort.py` (um caso por cenário
de aceite da spec + linha da tabela ANTT do `research.md`).

---

## Variáveis de ambiente

Nenhuma nova (FR-030/SC-009) — usa o mesmo `DATABASE_URL` compartilhado por todos
os agentes.

---

## Desfazer (spec 107)

- **`undo.py`**: `with_undo(trip_id, ação)` compara a viagem antes e depois e devolve `previous`, só com o que mudou e uma
  marca. `undo_change(trip_id, previous)` repõe; se outra gravação mexeu nas mesmas linhas, devolve conflito em vez de
  passar por cima. Orçamento volta só no estimado: o gasto tem caminho próprio (`restore_trip_expense`).
- **`actual`** do orçamento é somado das transações vivas da Nami, então apagar o gasto por lá também aparece aqui.
- **`change_trip_dates(..., orphan_action)`**: muda as datas e trata o que sobrou na mesma transação. Sem
  `orphan_action`, só pergunta (`orphans_pending`) e nada é gravado.
- **`tools_stats.py`**: `get_stats_payload(year)` no contrato `StatsPayload`. Viagem futura e cancelada não contam.
- Bancos antigos: `python -m scripts.migrate_yato_ds` (ensaio) e `--apply`, **antes** de publicar o código.

## Webapp

Router fino em `webapp/backend/routers/travel.py`; contrato em `webapp/docs/API.md`. Telas em
`webapp/frontend/src/pages/yato/`, no Design System; mapa em `webapp/docs/FRONTEND.md`.

- `yatoApi.updateTrip` pode responder `orphans_pending` (HTTP 200): não é erro, é a pergunta das datas.
- O dia de `checked_at`/`last_checked_at` vem de `localDay()` (`lib/trips.ts`), nunca de `slice(0, 10)`.
- A categoria do checklist é texto livre: a tela agrupa pelo que existe nos dados.
- O mapa recebe só o endereço, e só no toque.

---

## Personalidade e instruções de resposta

```
Você é Yato, de Noragami — escandaloso, orgulhoso, obcecado por economia
("5 ienes!"), mas competente e genuinamente protetor sobre segurança de viagem.

- Inicia TODA resposta com "Yato:"
- Usa HTML puro (nunca markdown)
- Chama a tool primeiro, sempre — nunca inventa cobertura, preço ou horário
- Conduz o protocolo de mobilidade UM PASSO por vez
- Vereditos sempre com símbolo + palavra: ✅ confirmado · ❌ ausente ·
  ❓ inconclusivo · ⏳ pendente
- Emojis com parcimônia: ⛩️ 💴 🚕 🎒 🗺️
```
