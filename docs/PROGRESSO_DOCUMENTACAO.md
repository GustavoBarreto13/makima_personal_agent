# Progresso da auditoria de documentação

Auditoria: módulo sem docstring, função/classe pública sem docstring, AGENTS.md defasado.
Rodar de novo: `python3 /tmp/.../audit.py` (AST; lista arquivos com lacunas).

## Concluído
- agents/kurisu/notes: paths, rules, git_scope, ai_merge, merge3, templates
- agents/journal/markup.py, agents/komi/briefing.py

## Pendente (ordem do maior para o menor nº de lacunas)
webapp/backend/routers/{journal,kurisu,tasks,travel,hub,chat,widgets}.py · agents/kurisu/{violet_context,violet_ai,weekly_review,counsel_chat,person_summary,recency}.py ·
agents/kurisu/notes/{ai,git_sync,sections,tools,mdparse,tools_stats}.py · agents/journal/{references,values,tools_stats,reflect,values_diagnosis}.py ·
agents/kaguya/{planning_stats,tools,toolset}.py · agents/komi/{integration,tools_stats,tools_merge}.py · agents/kurisu/rag_local/{exporters,search}.py ·
mcp_servers/makima/auth.py · notifications/sanitize.py · webapp/backend/idempotency.py · scripts/* (7) · __init__.py sem docstring (7)
Depois: conferir AGENTS.md × código (árvore de arquivos, tools novas).
