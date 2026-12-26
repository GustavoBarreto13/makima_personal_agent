# Implementation Plan: Mai no Design System

**Branch**: `106-mai-ds` | **Date**: 2026-12-26 | **Spec**: [spec.md](spec.md)

## Summary

Seguir a receita da Marin ([074](../074-marin-ds/spec.md)), o agente mais parecido: servidor primeiro, depois telas, depois limpeza.

## Technical Context

**Language/Version**: Python 3.12, TypeScript
**Primary Dependencies**: nenhuma nova
**Storage**: PostgreSQL, em `agents/mai/schema_pg.sql`
**Testing**: pytest para desfazer, sessão e estatísticas. Vitest para início, série e endereços
**Constraints**: ferramentas do Hermes não mudam de formato

## Constitution Check

I a IV: OK, a lógica fica em `agents/mai/`. V: uma tabela pequena, justificada abaixo.

## Decisões

| # | Decisão | Por quê |
|---|---|---|
| D1 | Tabela `series_favorites(series_id, position)`, como a da Marin | Favorito igual em todo aparelho |
| D2 | Coluna `date_abandoned` em `series`, preenchida nas já abandonadas pela última alteração | Sem ela não há "largadas no ano" |
| D3 | Desfazer por "foto de antes": a gravação devolve `previous`, e `POST /{id}/undo` restaura se nada mudou depois | Temporada e reassistida mexem em vários episódios |
| D4 | `POST /{id}/restore` para exclusão, que já é reversível no banco | Falta só a rota |
| D5 | `GET /stats` passa a `StatsPayload`. A função antiga fica para o Hermes | Mesmo caminho da Marin |

## Contrato

| Rota nova em `/api/series` | Efeito |
|---|---|
| `GET` e `PUT /favorites` | Até 4, em ordem |
| `PATCH` e `DELETE /logs/{log_id}`, `POST /logs/restore` | Editar, apagar e devolver sessão |
| `POST /{id}/restore` | Desfazer exclusão |
| `POST /{id}/undo` | `{ previous, expected_updated_at }` → `200` ou `409` |

## Project Structure

```text
agents/mai/                     # schema, tools (undo, sessões, favoritos), tools_stats.py novo
webapp/backend/routers/series.py
scripts/migrate_mai_ds.py       # novo, ensaio por padrão
webapp/frontend/src/pages/mai/  # refeito
webapp/frontend/src/design/art/<estilo>.css
```

## Entregas

| # | Conteúdo |
|---|---|
| 1 | Servidor: desfazer, sessões, favoritos e estatísticas |
| 2 | Telas novas, limpeza do antigo e documentação |

## Riscos

| Risco | Cuidado |
|---|---|
| Progresso recalculado errado | Teste com temporada especial, reassistida e sessão no meio |
| Função esquecida | Levantamento antes, conferido no fim |

## Complexity Tracking

| Item | Why Needed | Simpler Alternative Rejected Because |
|---|---|---|
| Tabela `series_favorites` | Favorito em todos os aparelhos | O navegador guarda só para ele |
