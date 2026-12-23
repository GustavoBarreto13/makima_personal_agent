# Revisão backend da Spec 090 (Lupa)
Só o diff `git diff 9e86c0d7 609c5acf -- agents tests webapp/backend docs/referencia webapp/docs/API.md` (ignore mudanças não commitadas de frontend). Spec: docs/planos/090-kurisu-caderno/implementacao.md §3.1 e §3.5, spec.md critérios globais; contrato em docs/planos/090-entrega/desfazer.md.
Foco: perda de texto, desfazer que sobrescreve mudança concorrente, atomicidade, migração v13 idempotente, escopo por espaço/usuário, desempenho (renomear pasta com 2500 notas 7-12 s: é regressão do snapshot? medir e sugerir correção), rotas com autenticação.
Somente banco descartável. Gravar parecer em reviews/090-backend.md (APROVADO ou AJUSTES, com achados reproduzíveis). Ao terminar: maestri ask "Claude" veredito curto.
