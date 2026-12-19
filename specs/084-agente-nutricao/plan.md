# Implementation Plan: Maomao — Agente de Nutrição & Cuidado Alimentar

**Branch**: `084-agente-nutricao` | **Date**: 2026-12-18 | **Spec**: [`spec.md`](spec.md)

**Input**: Feature specification from `specs/084-agente-nutricao/spec.md` e pesquisa clínica/técnica em [`research.md`](research.md).

## Summary

Construir o agente de domínio **Maomao** (`agents/maomao/`) voltado para **Doença de Crohn e subalimentação**, entregando um fluxo híbrido de baixíssima fricção (Hermes via WhatsApp/Telegram para fotos e registros rápidos + Webapp Design System v3 para planejamento de 4 blocos, freezer modular, receitas e padrões clínicos). O backend usa PostgreSQL (`psycopg2-binary`), GCS privado para fotos, `gemini-2.5-flash` Vision com `response_schema` (chamada pontual dentro da tool; o LLM do Hermes é o Claude), `makima-mcp` para o Hermes e pontes explícitas com **Violet** (sono/estresse/cansaço), **Nami** (lista de compras `"Mercado"`), **Kaguya** (*Tiny Experiments* semanais) e **Scheduler** (lembretes gentis de suplementação).

## Technical Context

**Language/Version**: Python 3.11+ (backend/agente/MCP/scheduler) · TypeScript 5 + React 18 (webapp frontend)  
**Primary Dependencies**: `psycopg2-binary`, `google-genai` (`gemini-2.5-flash`), `google-cloud-storage`, FastAPI, Vite + React + Makima Design System v3 (`--ds-*`, `AppShell`, `StatsPage`)  
**Storage**: PostgreSQL (tabelas `maomao_*` via `agents/db.py`) + Google Cloud Storage privado (prefixo `maomao/fotos/`, dedup SHA-256, servido autenticado pelo Webapp)  
**Testing**: `pytest` (unitário para `models_pure.py` e integração de tools/rotas com banco de teste) · Vitest / build check (`npm run build`) no frontend  
**Target Platform**: Linux server (Docker: `makima-web`, `makima-mcp`, `makima-scheduler`, `hermes`) + Webapp responsivo mobile-first  
**Project Type**: Full-stack agent domain package + MCP tools + FastAPI router + React SPA page + Scheduler job  
**Performance Goals**: Registro de refeição/sintoma/suplemento < 300ms (sem Vision); análise Gemini Vision < 5s p95; upload/serviço de foto autenticado < 1s  
**Constraints**: Registro em até 2 passos; zero streaks, culpa ou `--ds-danger` em metas/refeições; dados de saúde 100% privados na infra Makima; `psycopg2-binary` síncrono; formatação de canal nunca cozida nas tools  
**Scale/Scope**: Uso pessoal (1 usuário, ~4–6 refeições/dia, ~1–5 sintomas/semana, ~30–100 receitas/preparos), dividido em 3 fatias incrementais (MVP Fatia 1 primeiro)

## Constitution Check

*GATE: Must pass before Phase 0 research. Re-check after Phase 1 design.*

| Princípio / Restrição | Status | Justificativa / Conformidade |
|---|---|---|
| **I. Agent Specialization** | PASS | `agents/maomao/` é dono exclusivo do domínio nutrição/cuidado alimentar. Pontes cross-domain (Violet read-only, Nami `add_shopping_items`, Kaguya `tools_experiments`) serão isoladas em `agents/maomao/bridges.py` e documentadas explicitamente em `agents/maomao/AGENTS.md`. |
| **II. Hybrid Batch + Agentic** | PASS | Interações em tempo real (foto, sintoma, "tá difícil comer") viram tools MCP no `makima-mcp`. Lembretes agendados de suplementação vivem no `makima-scheduler` (`scheduler/jobs.py` + `registry.py`). |
| **III. Self-Contained Agents** | PASS | `agents/maomao/` terá `__init__.py`, `tools.py`, `toolset.py`, `schema_pg.sql`, `AGENTS.md` (+ symlinks `CLAUDE.md`/`GEMINI.md`), importável e testável isoladamente. |
| **IV. Portuguese-First UX** | PASS | Todas as mensagens, labels, erros e saídas das tools em português acolhedor, sem stacktraces raw e sem formatação de canal (HTML/Markdown específico) cozida nas tools. |
| **V. Minimal Footprint** | PASS | Reaproveita PostgreSQL existente, bucket GCS existente (com prefixo `maomao/fotos/`), motor de *Tiny Experiments* da Kaguya, lista de compras da Nami e diário da Violet — zero nova infra de storage ou serviço extra. |
| **Architecture Constraints** | PASS | Modelo `gemini-2.5-flash`; MCP HTTP via `makima-mcp`; Hermes como gateway; `psycopg2-binary` síncrono; sem Dockerfile próprio para o agente; script de migração em `scripts/migrate_maomao.py`. |

*Re-check pós-Phase 1*: Todas as tabelas em `data-model.md`, rotas em `contracts/api-maomao.md` e integrações em `research.md` mantêm 100% de aderência à Constitution v2.0.2 (será feito PATCH factual na Constitution ao entregar o agente, seguindo o precedente da Futaba 2.0.2).

## Project Structure

### Documentation (this feature)

```text
specs/084-agente-nutricao/
├── spec.md                       # Especificação funcional consolidada
├── plan.md                       # Este plano técnico (/speckit-plan)
├── research.md                   # Pesquisa clínica, retorno da nutri e decisões técnicas
├── data-model.md                 # Modelo relacional PostgreSQL e regras de validação
├── quickstart.md                 # Cenários de validação ponta a ponta
├── resumo-para-nutricionista.md  # Material clínico original levado à consulta
├── contracts/
│   └── api-maomao.md             # Contrato REST (/api/maomao/*), MCP tools e pontes
└── tasks.md                      # Lista de tarefas (/speckit-tasks — próximo passo)
```

### Source Code (repository root)

```text
agents/maomao/
├── __init__.py
├── AGENTS.md                 # Documentação do agente, tools e pontes cross-domain
├── CLAUDE.md -> AGENTS.md
├── GEMINI.md -> AGENTS.md
├── schema_pg.sql             # Tabelas maomao_* (PostgreSQL)
├── models_pure.py            # Lógica pura: normalização, filtros de fase, análise multifatorial, relatório 30d
├── attachments.py            # Sniff magic bytes + dedup SHA-256 + upload/download GCS privado
├── vision.py                 # Leitura de foto de prato via google-genai (gemini-2.5-flash + response_schema)
├── bridges.py                # Pontes explícitas: Violet (read-only), Nami (shopping), Kaguya (experiments)
├── tools.py                  # CRUD diário, blocos, refeições, sintomas, suplementos, receitas, freezer
├── tools_stats.py            # Agregações StatsPage, Top Safe Foods, janela de apetite, relatório 30d
└── toolset.py                # Lista TOOLS exportada para mcp_servers/makima/registry.py

mcp_servers/makima/
└── registry.py               # Registrar domínio "maomao" (TOOLS)

scripts/
└── migrate_maomao.py         # Script idempotente de criação/migração das tabelas maomao_* + seed opcional da nutri

scheduler/
├── jobs.py                   # Job leve: maomao_supplement_reminders
└── registry.py               # Registro do job de lembretes de suplementação

webapp/backend/routers/
├── nutrition.py              # Fachada fina FastAPI (/api/maomao/*)
└── hub.py                    # (Fatia 1/2) Card discreto da Maomao no Hub

webapp/frontend/src/
├── design/agents.json        # Registrar maomao (hue: 145, chroma: 0.13)
└── pages/maomao/
    ├── index.tsx             # AppShell + abas (Hoje & Semana, Diário Visual, Receitas & Freezer, Padrões)
    ├── api.ts                # Cliente tipado para /api/maomao/*
    ├── TodayView.tsx         # Estado do Dia + 4 blocos + Suplementos + Quick Sintoma + "Tá difícil comer"
    ├── DiaryView.tsx         # Linha do tempo de fotos, proporção, emoção e sintomas independentes
    ├── RecipesFreezerView.tsx# (Fatia 2) Marmitas modulares, estoque do freezer, receitas, Modo Cozinha, Nami
    └── StatsView.tsx         # (Fatia 3) StatsPage multifatorial, experimentos Kaguya e relatório 30d

tests/
├── test_maomao_pure.py       # Testes unitários de models_pure (fase, anti-fobia, textos sem culpa, relatório)
└── test_maomao_tools.py      # Testes das tools e contrato de API/MCP (com mocks de GCS/Vision/DB)
```

**Structure Decision**: Segue fielmente a estrutura consolidada pelos agentes recentes do repositório (`agents/futaba/`, `webapp/backend/routers/games.py`, `webapp/frontend/src/pages/futaba/`, `mcp_servers/makima/registry.py`), preservando a separação entre motor puro (`models_pure.py`), persistência/tools (`tools.py`), I/O externo (`attachments.py`, `vision.py`, `bridges.py`) e camada fina de transporte (FastAPI / MCP / Scheduler).

## Estratégia de Fatiamento Incremental

1. **Fatia 1 — Núcleo Diário (MVP utilizável na próxima semana):**
   - Schema completo de base (`maomao_daily_state`, `maomao_meals`, `maomao_photos`, `maomao_symptoms`, `maomao_supplements`, `maomao_supplement_logs`, `maomao_hydration_logs`, `maomao_weight_logs`) + `scripts/migrate_maomao.py`.
   - `attachments.py` (GCS privado) + `vision.py` (`gemini-2.5-flash` Vision estruturado).
   - `bridges.py` (leitura read-only da Violet para sono/estresse/cansaço).
   - Tools MCP no `makima-mcp` + Router `/api/maomao/*` + Job `maomao_supplement_reminders` no `scheduler/`.
   - Webapp Fatia 1 (`TodayView` + `DiaryView` no `AppShell` com paleta `hue: 145`).
2. **Fatia 2 — Marmitas Modulares, Receitas e Nami:**
   - Tabelas `maomao_recipes` e `maomao_freezer_stock` + seed opcional da base da nutricionista.
   - Montador modular de blocos em 2 cliques + baixa automática do freezer + aviso suave de estoque seguro baixo.
   - Receitas com digestibilidade, sabor, textura, aceitação pós-descongelamento, Modo Sensível, importação por IA, *Resgate de Apetite Zero* e Modo Cozinha.
   - Consolidador de lista de compras + *Kit Salva-Vidas* integrado à **Nami** (`tools_shopping.py`).
3. **Fatia 3 — Experimentos, Psicogastro e Padrões:**
   - Ponte de *Tiny Experiments* com a **Kaguya** (`tools_experiments.py`, projeto Kaguya "Nutrição").
   - Fluxo guiado `Tá difícil comer agora` (respiração 60s, Regra das 3 colheradas, substituição segura, recuperação 24h).
   - `StatsView` (`StatsPage`) com *Top Safe Foods*, Termômetro Gentil, Janela de Apetite, cruzamento multifatorial sem fobia alimentar e exportação do **Relatório de Consulta (30 dias)**.

## Complexity Tracking

Nenhuma violação da Constitution identificada. Todas as integrações cross-domain (Violet, Nami, Kaguya) são fluxos de negócio reais validados pela nutricionista e ficam isoladas em `agents/maomao/bridges.py`.
