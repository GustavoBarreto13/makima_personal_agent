# Progresso da auditoria de documentação

Critérios: módulo `.py` com docstring; toda função/classe pública (inclusive aninhada) com docstring; arquivos citados nos AGENTS.md.

## Estado (2026-12-16)
- Auditoria por AST: 352 arquivos Python, **0 funções/classes públicas sem docstring**, **0 módulos sem docstring** (eram 192 e 10).
- Arquivos sem menção em nenhum AGENTS.md: só migrações one-time (cobertas pelo curinga `migrate_*.py`) e scripts do RAG local, agora listados em `AGENTS.md` raiz. `agents/akane/showtimes/*` já está descrito em `agents/akane/AGENTS.md`.

## Ainda não coberto (próxima sessão)
- ~~Funções privadas com 6+ linhas sem docstring~~ (feito: 86 → 0; as menores seguem sem).
- Densidade de comentários inline (ex.: `agents/kurisu/notes/paths.py`, `rules.py` têm 0 comentários em ~100 linhas).
- Frontend TypeScript (`webapp/frontend/src`) — não auditado.
- `scheduler/`, `hermes/`, `services/` — só conferidos para docstrings, não o conteúdo dos AGENTS.md contra o código.
- Conferir `docs/referencia/POSTGRES.md` × `schema_pg.sql` e `webapp/docs/API.md` × rotas.
- Pré-existente: `webapp/backend/routers/hub.py:850` tem `SyntaxWarning` de escape inválido (`"\%"`); usar string crua.
