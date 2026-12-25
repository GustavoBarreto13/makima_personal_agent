# Implementation Plan: Mobile Rework, uso diário

**Branch**: `097-mobile-rework` | **Date**: 2026-12-25 | **Spec**: [spec.md](spec.md)

**Input**: Feature specification from `/specs/097-mobile-rework/spec.md`

## Summary

Registrar de qualquer tela com histórico e Desfazer durável, uma barra igual em todos os agentes, um Hoje mais curto e uma busca que abre em qualquer lugar. O trabalho evolui o que já existe: o entendimento do texto (`universal_capture.py`), a fila offline com chave única, o `AppShell` e o Hub da spec 087. Só há duas tabelas novas. São quatro entregas independentes, com a captura primeiro.

## Technical Context

**Language/Version**: Python 3.12 e TypeScript com React 19

**Primary Dependencies**: FastAPI, `psycopg2-binary`, react-router-dom 7, Design System próprio. Nenhuma dependência nova

**Storage**: PostgreSQL, com as tabelas novas `quick_captures` e `hub_pins`. Armazenamento do aparelho para rascunhos e preferências

**Testing**: pytest e Vitest, no máximo 40 testes novos por entrega

**Target Platform**: aplicativo Android (Capacitor, pelo site publicado) e navegador

**Project Type**: aplicação web (backend e frontend)

**Performance Goals**: painel aberto em até 300 ms; prévia em até 1 s com rede normal; busca em até 1,5 s, com cada fonte isolada

**Constraints**: sem novo APK; clientes antigos continuam funcionando; tela de 360 px; navegação do computador sem mudança

**Scale/Scope**: 1 usuário; 12 shells no Design System (contando o Hub e Avisos) mais Mai e Yato

## Constitution Check

*Conferido antes da pesquisa e de novo depois do desenho.*

| Princípio | Situação | Como é atendido |
|---|---|---|
| I. Um domínio por agente | Passa | O Hub só chama as tools de Nami, Kaguya e Kurisu. `restore_transaction` nasce na Nami |
| II. Batch e conversa | Passa | Nenhum job muda. Nenhum texto vai ao Hermes sem toque explícito |
| III. Agentes independentes | Passa | Nenhum agente passa a importar outro. A junção fica em `webapp/backend` |
| IV. Português primeiro | Passa | Textos e erros em português simples, sem cobrança |
| V. Mínimo necessário | Passa, com justificativa | Duas tabelas, sem dependência nova. Ver Complexity Tracking |

Regras do projeto conferidas: tudo pode ser desfeito, dado de saúde só dentro da Makima, até três prioridades, fuso de São Paulo e poucos testes.

## Project Structure

### Documentation (this feature)

```text
specs/097-mobile-rework/
├── spec.md
├── plan.md
├── research.md
├── data-model.md
├── quickstart.md
├── contracts/
│   ├── api.md
│   └── ui.md
├── checklists/requirements.md
└── tasks.md
```

### Source Code (repository root)

```text
webapp/backend/
├── universal_capture.py      # muda: valor no começo, dias da semana, nota, dúvida, saúde
├── capture_store.py          # novo: histórico, desfazer, refazer, conflito
├── hub_pins.py               # novo: fixados
├── hub_focus.py              # novo: primeiro passo e três prioridades (puro)
├── hub_week.py               # muda: Continuar com ação, foco e viagem
├── hub_search.py             # novo: busca que hoje está em routers/hub.py
├── schema_pg.sql             # muda: duas tabelas
└── routers/hub.py            # muda: rotas do contrato

agents/nami/tools.py          # muda: restore_transaction

webapp/frontend/src/
├── App.tsx                   # muda: QuickProvider, busca global, LegacyMobileFrame
├── quick/                    # novo: QuickProvider, QuickSheet, CaptureForm, Recents, quickApi
├── search/                   # novo: SearchSheet, useGlobalSearch
├── lib/drafts.ts             # novo
├── lib/navMemory.ts          # novo
├── lib/offlineWrites.ts      # muda: cancelar item da fila
├── design/ui/shell.tsx       # muda: SectionTabs, encaixe global, ?registrar=1
├── design/ui/mobile-nav.tsx  # novo: MobileNav
└── pages/
    ├── makima/               # muda: Hoje em blocos, Apps, prefs
    ├── kaguya, nami/         # muda: rascunho nos formulários
    └── mai, yato/            # muda: CSS da navegação no celular

tests/                        # amplia test_universal_capture, test_hub_today, test_chat_and_search
```

**Structure Decision**: aplicação web existente. O que é global no front sai de `pages/makima` para `quick/` e `search/`, porque passa a ser usado por todos os agentes. O `design/` continua sem chamar a rede.

## Entregas

| # | Histórias | Conteúdo | Depende de |
|---|---|---|---|
| 1 | US1 e US2 | Painel, entendimento, nota, histórico, Desfazer | Nada |
| 2 | US3 e US4 | Barra, abas no topo, Apps, memória de navegação, rascunhos | Entrega 1 (botão Registrar) |
| 3 | US5 | Hoje em blocos, primeiro passo, Continuar com ação | Nada além da 1; melhor depois da 2 |
| 4 | US6 | Busca em qualquer tela e fixados | Entrega 2 (botão Buscar) |

Cada entrega vira um PR, sobe só o último número da versão e pode ir ao ar sozinha. O número do meio sobe quando a spec fechar.

A barra da entrega 2 já mostra Buscar, que abre a paleta atual com a busca global até a entrega 4 trocar pela tela nova.

## Riscos

| Risco | Cuidado |
|---|---|
| CSS de sete páginas depende do botão flutuante | Remover as regras no mesmo passo e conferir cada página em 360 px |
| Notas do Caderno não têm barra do topo e usam o "Mais" para abrir o menu | Dar ao cabeçalho das notas um botão de menu antes de tirar o "Mais" |
| "3 maçãs" virar despesa de 3 reais | Número seguido de unidade ou de item comum sem conta vira dúvida. O tipo é editável na prévia |
| Gravação interrompida entre o item e o histórico | Adoção do item igual no reenvio (research, D4) |
| Regressão nos atalhos e avisos do Android | Endereços do Hub e dos agentes não mudam |

## Complexity Tracking

| Item | Why Needed | Simpler Alternative Rejected Because |
|---|---|---|
| Tabela `quick_captures` | Desfazer por 30 dias, em qualquer aparelho | `idempotency_keys` guarda respostas, sem dono nem estado; no aparelho, some ao reinstalar |
| Tabela `hub_pins` (criada só na Entrega 4) | Fixados acompanham a conta | Não existe preferência por conta no servidor |
| `LegacyMobileFrame` temporário | Barra igual em Mai e Yato sem migrar agora | Migrar já dobraria a entrega; sai com a tarefa #1200 |
