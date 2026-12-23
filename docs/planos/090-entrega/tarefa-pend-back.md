# Fechar pendências (backend e integrações reais, tudo descartável; sem push; nunca produção nem cofre real)
Contexto limitado; commite cada item; só arquivos de backend/testes.
1. Sync Obsidian de ponta a ponta contra um repositório git DESCARTÁVEL (bare local em /tmp) com cópia fictícia de vault: conectar, prévia, executar, alterar dos dois lados, conflito, desligar; abrir nota não gera diff; desenho compressed-json sobrevive byte a byte.
2. Anexos contra um armazenamento S3 local descartável (MinIO em container) se o código permitir apontar o endpoint; upload, leitura protegida, dedup, erro. Se não permitir, diga o motivo.
3. "/agente item": fixture com as tabelas reais dos outros agentes (ensure_schema de cada um) e teste da menção e do vínculo com pelo menos 2 agentes.
4. Grafo por tag pai deve juntar subtags como a lista (tools_stats.get_graph), com teste.
5. Desfazer pasta com milhares de notas (~10 s): medir com 2500, eliminar o N+1 sem perder atomicidade, relatar antes/depois.
Registre resultados em docs/planos/090-entrega/pendencias.md (seção backend). Avise maestri ask "Claude".
