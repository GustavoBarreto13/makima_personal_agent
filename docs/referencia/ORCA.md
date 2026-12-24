# Equipe de agentes no Orca

Desde 24/12/2026 o trabalho é coordenado pelo Orca. O Maestri foi aposentado ([`MAESTRI.md`](MAESTRI.md) fica como histórico).

Papéis, modelos, cotas e fluxo vivem na skill global `equipe-orca` (`~/.claude/skills/equipe-orca/SKILL.md`), que serve para qualquer projeto. Aqui fica só o que é da Makima.

| Assunto | Na Makima |
|---|---|
| Gate do fim da construção | `./scripts/makima-check affected --since origin/master` (Node 22). A suíte completa roda no CI do PR |
| Tarefas e melhorias adiadas | Kaguya, `Makima Project` (id 11), atualizada pelo Coordenador a cada entrega |
| Banco de teste | Postgres descartável em container próprio. Nunca o banco de produção |
| Login em teste | API de teste com `SESSION_SECRET` próprio e cookie `makima_session` gerado por ela |
| Produção | containers `makima-*` e o banco `personal-agent-makimadb-*`. Workers não mexem neles |
| Publicação | push na `master` publica. Só com ok do Gustavo para aquela entrega |
