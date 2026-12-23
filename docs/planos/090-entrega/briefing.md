# Briefing da equipe — Spec 090

- Pedido integral: `docs/planos/090-entrega/pedido.md` (leia inteiro). Spec: `docs/planos/090-kurisu-caderno/` (spec.md, visual.md, implementacao.md, prototipo.html, 13 PNGs — NUNCA alterar).
- Branch: `feat/090-caderno-redesign`. Commits locais pequenos e atômicos da SUA área (`git add` só dos seus arquivos; outro agente pode estar na mesma pasta). Sem push, deploy, release.
- Ninguém pergunta nada ao Gustavo: decida, registre a decisão no relatório.
- Duas condições de mesmo peso: fidelidade ao protótipo e ZERO perda funcional. Protótipo = verdade visual; app atual = verdade funcional.
- Regras do repo (AGENTS.md): tudo desfazível, TDAH, Design System, UTC-3, comentários em português explicando o porquê, testes só com banco descartável, nunca produção.
- Gate: `./scripts/makima-check affected` (Node 22).
- Evidências e matriz: `docs/planos/090-entrega/`.
- Tela em teste nos portais Desktop/Mobile (regra ai-memory `_rules/preview-nos-portais.md`); servidor de teste nasce logado.
- Terminou um bloco (ou travou): `maestri ask "Claude" "<resumo curto>"`.
