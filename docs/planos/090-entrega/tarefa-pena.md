# Pena: fechamento da Spec 090 (sem push, sem deploy)
Fontes: docs/planos/090-entrega/{pedido.md (§14 e §15), paridade.md, refinamentos.md, desfazer.md, comparativo/}, reviews/090-*.md, git log 9e86c0d7..HEAD.
1. Conferir/atualizar docs técnicas (API, FRONTEND, FEATURE_MAP, DESIGN_SYSTEM, conformance.json, README, CHANGELOG [Unreleased], agents/kurisu/notes/AGENTS.md, POSTGRES.md). ./scripts/makima-check docs.
2. docs/planos/090-entrega/RELATORIO.md, curto e legível (usuário tem TDAH), com os 8 itens do fim do §15: resumo; matriz (resumo + link paridade.md); screenshots comparativos (links); evidências de testes; auditorias de design; divergências visuais que restam; limitações/pendências REAIS (IA real não testada, aparelho físico, portais etc., tirar dos relatórios, sem inventar); roteiro de homologação para o Gustavo (passos curtos; incluir deploy precisa de autorização dele e que tests/test_makima_check.py é do root: sudo chown gusstavo: tests/test_makima_check.py).
3. Kaguya Makima Project (11): tarefa(s) da 090 em Homolog (56), sem duplicar.
4. Manual no cofre /opt/Obisidan-Knowledge-Base/ (pasta 70, skill manual-makima; leia o AGENTS.md do cofre). Commit local no cofre permitido, sem push. Deixe claro que ainda não está publicado.
Não commite no repo do código (Trilho fará). Avise maestri ask "Claude".
