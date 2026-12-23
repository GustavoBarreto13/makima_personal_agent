# Correções do Desfazer (parecer Lupa: ai-memory reviews/090-backend.md, ou reviews/090-backend.md)
Repo /opt/makima_personal_agent, branch atual (NÃO troque de branch; outros agentes editam o frontend: toque só em backend).
1. ALTO: undo em lote com tarefas da IA não é tudo-ou-nada (undo.py, `_apply_tasks` roda dentro do laço: mover para o fim de `_undo_all`, sem perder o Refazer).
2. MÉDIO: desfazer o Refazer de uma criação manda para a lixeira nota que já recebeu texto (redo sem hash).
3. MÉDIO: `notes` da resposta omite notas com links reescritos (touched.update(rec.rewrites)).
Mais os baixos do relatório. Teste que reproduz cada um antes. Banco descartável. makima-check affected pode ser substituído pelos testes do Caderno + guardrails. Commit local só dos seus arquivos, sem push. Avise maestri ask "Claude".
