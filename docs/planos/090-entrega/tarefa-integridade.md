# Segunda opinião: integridade dos dados no frontend do Caderno (Spec 090)
Repo /opt/makima_personal_agent, branch atual, SOMENTE LEITURA do código (testes temporários em /tmp ou arquivos *.tmp.test que você apaga; sem commit, sem checkout). Não use o servidor de teste (outro agente usa).
Ataque: perda de texto, gravação na nota errada, escrita só por abrir, corrida entre abas/desenho/propriedades/Desfazer/offline/conflito/base_hash/reabrir aba/trocar de espaço. Base: `git diff 9e86c0d7 -- webapp/frontend/src/pages/kurisu webapp/frontend/src/design/ui/note-editor` (grande: priorize saver, useTabs, sessão do editor, DrawingEditor, excalidrawMd, propriedades).
Só achados reproduzíveis, com cenário e severidade, em reviews/090-integridade-front.md. Avise maestri ask "Claude" resumo curto.
