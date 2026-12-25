# Passagem · Spec 092 (Nami sem esforço) · 25/12/2026, depois da v0.84.1

Para o chat novo de **Coordenação**. Use a skill `equipe-orca`. Responda ao Gustavo em português, curto e simples.

## Pedido do Gustavo

Fazer a spec 092 inteira, em blocos. As dívidas (bloco 2) foram publicadas; o próximo é o bloco 3.

## Onde está

- Worktree: `.claude/worktrees/092-nami-sem-esforco`, branch `092-nami-sem-esforco` (igual à `master` na v0.84.1, mais esta nota).
- **Não tocar no checkout principal** (`/opt/makima_personal_agent`): outra sessão trabalha nele (branch `093-makima-desktop`).
- Publicado: `v0.83.0` (compras do Nubank, começo em 3 passos), `v0.84.0` ("Livre esta semana", menu enxuto) e
  `v0.84.1` (Minhas dívidas e tom sem bronca).
- Manual do Obsidian: 8 notas editadas no cofre, **sem commit**. Commit e push só com ok do Gustavo.

## Próximo passo

- **Bloco 3:** e-mail, boletos, Itaú, importação (#933, #940).
- Bloco 4: metas, instruções, ritual, guia (#936, #938, #939).
- Bloco 5: base de conhecimento, Hermes, banco. Pesquisa em `092-open-finance.md`; o Gustavo ainda não decidiu sobre o Pluggy.

## Sobras

- Dívidas: #1180 (conta fixa no cartão no mês do "Recomeçar de hoje") e #1181 (cartão que atrasa com outra dívida no plano).
- Tom antigo em 3 trechos: `hermes/SOUL.md` linha 18, `hermes/AGENTS.md` linha 399, `agents/nami/AGENTS.md` linha 5.
- Não testado nas dívidas: duas ações ao mesmo tempo; cartão com fatura normal paga por Minhas dívidas e plano refeito no mesmo mês.
- Ajustes antigos: #1156. Testes instáveis: #1157, #1158.

## Com o Gustavo

- Confirmar a folga de 10% da renda e os ritmos 30/60/90% com "Equilibrado" marcado.
- Subir `claude_ai/dist/nami-financas.zip` no claude.ai.
- Instalar o app novo, ligar o MacroDroid (#931) e usar 7 dias.
- Ligar "Browser tab control" no Orca de mesa (configurações SSH do host): sem isso, o navegador do Orca não abre.

## Como publicar

1. PR da branch para a `master`: roda os testes completos **antes** do deploy (push na `master` vai ao ar sozinho).
2. Commit `chore(release)` por cima, push na `master`, tag e `scripts/publish_releases.sh --apply vX.Y.Z`.
3. O deploy **não** atualiza as skills do Hermes: se `hermes/skills/` mudou, comparar com o volume e copiar (`hermes/AGENTS.md`).

## Regras

- Commits locais liberados. Push, merge e deploy só com ok para aquela entrega; commit/push do cofre do Obsidian também.
- Versão: o número do meio só sobe quando a spec fechar (próxima: `0.84.2`).
- Workers: proibido push, deploy, merge, `git stash`, produção ou dados reais, apagar o que não criou.
  Não tocar nos containers `makima-*`, `personal-agent-makimadb-*` nem `nami092-real-db`.
