# Implementation Plan: Futaba — Agente Tracker de Games

**Branch**: `083-futaba-games` | **Date**: 2026-12-11 | **Spec**: [spec.md](spec.md)  
**Input**: Especificação funcional em [spec.md](spec.md), decisões em [research.md](research.md), modelo em [data-model.md](data-model.md) e contratos em [contracts/](contracts/api.md).

---

## Summary

Construir a **Futaba** (`agents/futaba/`), agente especialista de tracking de games do ecossistema Makima, seguindo integralmente o molde consolidado de **Akane** (filmes) e **Marin** (animes) sobre o **Design System v3 ("Vidro Líquido")** com direção de arte `phantom` inspirada em *Persona 5*. O domínio centraliza um catálogo multi-loja enriquecido por **IGDB** (capas 2:3) + **HowLongToBeat** (tempo estimado), sessões e múltiplas **Runs (NG+)**, **Cofre** de builds/guias, **Custo por Hora (`R$/h`)**, **Roleta de Backlog**, sincronização automática bidirecionalmente idempotente com **Steam** e **Xbox Network** (console + PC Game Pass: horas, conquistas e Gamerscore), estatísticas/Rewind (`StatsPayload`), servidor MCP `/mcp/futaba` para o Hermes e pontes com Kurisu (Caderno), Komi (Co-op), Kaguya (Calendar Hub + GCal + lembretes) e Hub Central. Entrega organizada em **4 Fatias incrementais**.

---

## Technical Context

**Language/Version**: Python 3.12 (agente, tools, MCP, scheduler, FastAPI) · TypeScript / React 19 + Vite 6 (frontend)  
**Primary Dependencies**:
- Backend: FastAPI, `psycopg2-binary` síncrono (`agents/db.get_conn`), `requests` (já no `requirements.txt` — usado para IGDB/Twitch OAuth, Steam Web API, Xbox OAuth2/TitleHub/UserStats e cliente leve HowLongToBeat, evitando libs async pesadas ou acoplamentos frágeis).
- Frontend: Design System Makima (`AppShell`, `Hero`, `MediaCard`, `useCollection`, `QuickCapture`, `DetailPage`, `StatsPage`, `Stars`/`RateInput`, `PersonPicker`, `ItemNoteField` / `SessionTextField`), Lucide icons via `design/ui/icons.ts`, `vitest`, `design-audit.mjs`.

**Storage**: PostgreSQL compartilhado (9 tabelas idempotentes em `agents/futaba/schema_pg.sql`, incluindo `xbox_sync_state` e `steam_sync_state` singletons — **nenhum token OAuth em `.env`**).  
**Testing**: `pytest` (motores puros `models_pure.py` e `tools_stats.py`, persistência contra Postgres de teste, router `/api/games`, contrato MCP sem `**kwargs` e idempotência de sync/CSV) · `vitest` (parser `QuickCapture`, normalização, componentes e telas `pages/futaba/`) · `npm run audit:design` (lint estático + contraste WCAG AA) · `impeccable detect`.  
**Target Platform**: containers `web` (FastAPI + SPA/PWA), `makima-mcp` (`/mcp/futaba`), `makima-scheduler` (`futaba_steam_sync`, `futaba_xbox_sync`, `gcal_mirror`), consumidos por desktop, mobile (`< 640px`) e Hermes (Telegram/WhatsApp/Discord).  
**Project Type**: Pacote de agente especialista + router web + shell React no monorepo existente.  
**Performance Goals**: Captura rápida em `< 5s`; filtros e `/api/games/stats` em `< 1s` para catálogo pessoal (até ~1.000 jogos); sync delta Steam/Xbox concluindo dentro do timeout de 150s no MCP e sem bloquear o event loop.  
**Constraints**:
- Toda data derivada em `America/Sao_Paulo` (UTC-3) — nunca `CURRENT_DATE`, `date.today()`, `new Date('YYYY-MM-DD')` nem `toISOString().slice(0,10)`.
- `src/design/art/phantom.css` só declara `--ds-*` (zero layout, zero cor literal).
- Nenhuma tool MCP com `*args` ou `**kwargs`.
- Soft delete em `games` e `play_logs` nunca ressuscitado pelos syncs.
**Scale/Scope**: Uso pessoal individual; 9 tabelas próprias; ~30 rotas REST; ~25 tools MCP; entrega em 4 Fatias.

---

## Constitution Check

*GATE pré-implementação e pós-design contra `.specify/memory/constitution.md` (v2.0.1).*

| Princípio / Regra | Avaliação |
|---|---|
| **I. Agent Specialization** | ✅ Domínio genuinamente novo (games). Toda lógica de negócio vive em `agents/futaba/tools.py` e módulos irmãos; Makima/Hermes apenas delegam; router `/api/games` é fachada fina. Pontes cross-domain (Kaguya `create_game_reminder`, Kurisu `notes_bridge`, Komi `komi_provider`) serão documentadas em `agents/futaba/AGENTS.md` e proporão bump **PATCH** (`2.0.1 → 2.0.2`) em `constitution.md` na Fatia 4. |
| **II. Hybrid Batch + Agentic** | ✅ Sync periódico Steam/Xbox (6h), espelho Google Calendar e import CSV rodam como jobs/CLI batch; consultas, recomendações do backlog, logs e sync sob demanda são tools interativas no Hermes/MCP. |
| **III. Self-Contained Agents** | ✅ `agents/futaba/` é importável e testável isoladamente sem webapp/coordinator, com `AGENTS.md` (e symlinks `CLAUDE.md`/`GEMINI.md`), `schema_pg.sql`, `toolset.py` e lazy imports para Komi/Kurisu/Kaguya. |
| **IV. Portuguese-First UX** | ✅ Toda interface, erro amigável, docstring MCP e personalidade da Futaba em pt-BR, sem stacktrace nem formatação presa a um único canal de chat. |
| **V. Minimal Footprint** | ✅ Zero nova infra de storage (tudo em PostgreSQL); zero dependência async ou proxy terceiro obrigatório (OAuth Xbox e clientes REST usam `requests` + `psycopg2` já existentes); `R$/h` vive em campo opcional de `games` sem acoplar transações financeiras da Nami. |
| **Constraints (MCP / Postgres / Hermes)** | ✅ `psycopg2` síncrono; `/mcp/futaba` montado via `registry.DOMAINS` com lifespan composto e wrappers `anyio.to_thread`; modelo Gemini configurado no gateway Hermes (`hermes/config.yaml`). |

Resultado do Gate: **APROVADO** — nenhuma violação; `Complexity Tracking` vazio.

---

## Project Structure

### Documentação (esta feature)

```text
specs/083-futaba-games/
├── spec.md                         # Histórias de usuário, requisitos FR-001..FR-025 e SC-001..SC-010
├── checklists/
│   └── requirements.md             # Checklist de qualidade da especificação
├── research.md                     # Decisões R1..R12 e alternativas descartadas
├── data-model.md                   # 9 tabelas PostgreSQL, índices, constraints e vínculos cross-agent
├── contracts/
│   ├── api.md                      # Rotas REST /api/games/*
│   ├── mcp-tools.md                # Tools em /mcp/futaba (parâmetros explícitos)
│   └── note-and-capture.md         # Gramática QuickCapture e formato Jogos/<Título>.md
├── quickstart.md                   # Roteiro de validação por fatia
├── plan.md                         # Este plano de implementação
└── tasks.md                        # Tarefas detalhadas T001..T062 organizadas por fatia
```

### Código-fonte planejado (para execução futura)

```text
agents/futaba/                      # NOVO — pacote autônomo do agente
├── __init__.py
├── AGENTS.md                       # + symlinks CLAUDE.md e GEMINI.md -> AGENTS.md
├── schema_pg.sql                   # 9 tabelas + índices parciais idempotentes
├── schema.py                       # ensure_schema() com advisory lock
├── models_pure.py                  # Motor PURO: normalização, total_minutes híbrido, R$/h, roleta
├── metadata.py                     # Cliente IGDB (Twitch OAuth) + HLTB best-effort
├── tools.py                        # CRUD, status/100%, sessões, Runs/NG+, Cofre, listas, favoritos
├── tools_stats.py                  # StatsPayload (puro + queries Postgres)
├── steam_sync.py                   # Pull delta Steam Web API + conquistas
├── xbox_auth.py                    # OAuth2 Microsoft + XBL/XSTS (tokens em xbox_sync_state)
├── xbox_sync.py                    # Pull TitleHub + UserStats MinutesPlayed + Gamerscore
├── notes_bridge.py                 # Ponte Kurisu Caderno (Jogos/<Título>.md)
├── komi_provider.py                # LINK_TYPES ("game", "game_play_log")
├── calendar_provider.py            # Fonte "futaba" do Calendar Hub + GCal
├── toolset.py                      # TOOLS: list[Callable] (sem **kwargs)
└── agent.py                        # futaba_agent (ADK / coordinator legado)

mcp_servers/makima/registry.py      # + DOMAINS["futaba"]
hermes/config.yaml                  # + mcp_servers.futaba
hermes/skills/futaba-games/SKILL.md # Nova skill + atualização despejo-do-dia
scheduler/{jobs.py,registry.py}     # + futaba_steam_sync, futaba_xbox_sync
scripts/
├── authorize_xbox.py               # Bootstrap OAuth2 one-time do Xbox
└── import_games_csv.py             # Importador idempotente Backloggd/Playnite

webapp/backend/routers/games.py     # NOVO — /api/games/* (fachada fina)
webapp/backend/{main.py,idempotency.py,routers/hub.py,routers/widgets.py}

webapp/frontend/public/{futaba.png,favicon-futaba.png}  # ✅ já adicionados nesta spec
webapp/frontend/src/design/
├── tokens.json / tokens.css        # + font.phantom (--ds-font-phantom)
├── agents.json / accents.css       # + futaba (hue calibrado no Lab, art: "phantom")
├── art/phantom.css                 # Voz Persona 5 exclusivamente com --ds-*
├── conformance.json                # + futaba (conformant)
└── ui/icons.ts                     # + ícones de games se necessário (gamepad, trophy)
webapp/frontend/src/pages/futaba/   # NOVO — FutabaShell, futabaApi, lib/, components/, screens/
```

---

## Plano em 4 Fatias

1. **Fatia 1 — MVP Funcional (`/games`, IGDB + HLTB, Sessões/Runs, Cofre, `R$/h`, Roleta de Backlog e Arte Persona 5)**:
   Schema completo + motor puro + metadados + CRUD/toolset + `/mcp/futaba` + `/api/games` + Laboratório 3 direções no `/design` + `art/phantom.css` + todas as telas principais de `/games` (sem stats e sem syncs automáticos ainda).
2. **Fatia 2 — Sync Automático Steam + Xbox Network**:
   `steam_sync.py`, `xbox_auth.py` + `scripts/authorize_xbox.py`, `xbox_sync.py`, fusão `_resolve_game_identity` multi-loja, jobs de 6h no `scheduler` e painel de sync nas Preferências.
3. **Fatia 3 — Estatísticas (`StatsPayload`) & Pontes Cross-Agent**:
   `tools_stats.py` + `Stats.tsx`, `notes_bridge.py` (Kurisu + `anotar_no_item`), `komi_provider.py` (Co-op), `calendar_provider.py` (Calendar Hub + `"Futaba — Games"` no GCal), `create_game_reminder`, Hub Makima + busca global + `#compartilhar` e skill `despejo-do-dia`.
4. **Fatia 4 — Importador CSV, Polimento Visual e Fechamento**:
   `scripts/import_games_csv.py`, revisão `impeccable critique/detect` + `transitions-polish` (claro/escuro, 1440px/390px), `conformance.json → conformant`, bump `PATCH` da `constitution.md`, atualização de docs e checklist operacional de deploy na VPS.
