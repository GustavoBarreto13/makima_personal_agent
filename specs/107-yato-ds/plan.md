# Implementation Plan: Yato no Design System

**Branch**: `107-yato-ds` | **Date**: 2026-12-26 | **Spec**: [spec.md](spec.md)

## Summary

Primeiro o Desfazer no servidor, que hoje falta em exclusões definitivas. Depois as telas, começando pela de "em viagem".

## Technical Context

**Language/Version**: Python 3.12, TypeScript
**Primary Dependencies**: nenhuma nova
**Storage**: PostgreSQL, em `agents/yato/schema_pg.sql`
**Testing**: pytest para desfazer e gasto com a Nami. Vitest para Início e endereços
**Constraints**: ferramentas do Hermes não mudam de formato

## Constitution Check

I: OK. O gasto continua passando pela função atual, na mesma transação. II a V: OK, só colunas novas.

## Decisões

| # | Decisão | Por quê |
|---|---|---|
| D1 | `deleted_at` em `trip_items` e `trip_checklist_items`, com limpeza após 30 dias | Hoje a exclusão apaga a linha, sem volta |
| D2 | Rotas `restore` para viagem, atividade, item e gasto | O mesmo padrão dos outros agentes |
| D3 | Refazer checklist e resolver sobras devolvem `previous` | São mudanças em grupo |
| D4 | Mapa por link `geo:` no celular e site de mapa no computador | Só o endereço sai, e só com o toque |
| D5 | Estatísticas em `agents/yato/tools_stats.py` | Métricas já exigidas em `conformance.json` |

## Contrato

| Rota nova em `/api/travel` | Efeito |
|---|---|
| `POST /trips/{id}/restore` · `/itinerary/{id}/restore` · `/checklist/{id}/restore` | Desfazer exclusão |
| `POST /trips/{id}/expenses/restore` | Devolve gasto e lançamento juntos |
| `POST /trips/{id}/undo` | `{ previous }` de checklist refeita ou sobras → `200` ou `409` |
| `GET /stats?year=` | `StatsPayload` |

## Project Structure

```text
agents/yato/                    # schema, tools, tools_stats.py novo
webapp/backend/routers/travel.py
webapp/frontend/src/pages/yato/ # refeito
webapp/frontend/src/design/art/<estilo>.css
```

## Entregas

| # | Conteúdo |
|---|---|
| 1 | Servidor: desfazer e estatísticas |
| 2 | Telas novas, limpeza do antigo e documentação |

## Riscos

| Risco | Cuidado |
|---|---|
| Item apagado voltar em contas e listas do Hermes | Filtrar em toda leitura, com teste |
| Gasto voltar só de um lado | Uma transação só, com teste de falha no meio |

## Complexity Tracking

Nada a justificar.
