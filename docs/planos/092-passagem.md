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

## Em andamento (25/12/2026): o resto da spec, em paralelo

Pedido do Gustavo: implementar tudo; Claude constrói, Neon só revisa; 2 etapas; paralelizar; validar telas no servidor.

**Etapa 1**, 4 workers Opus no Orca (run `run_1f27d2cfab9b`), cada um na própria worktree e branch, tarefas em `092-frentes/`:

| Frente | Branch | O que faz | Dispatch |
|---|---|---|---|
| A | `092-a-entradas` | e-mail, boletos, importação, Itaú (US 2, 9, 11) | `ctx_9666767548df` |
| B | `092-b-metas` | metas (US 5) | `ctx_10e511c18a58` |
| C | `092-c-instrucoes` | instruções, Hermes, dicas (US 12, 13, 14) | `ctx_2fee99e6f52e` |
| D | `092-d-celular` | ritual, "Paguei" no aviso, widget, leitor nativo (US 7) | `ctx_51d46a0b220d` |

**Testes (decisão do Gustavo, 25/12/2026):** até 40 novos por frente. As quatro saem juntas numa entrega só, e ele aprovou passar do limite
**só desta vez** (uns 160): ao juntar, rodar o guardrail com `MAKIMA_TESTES_APROVADOS=1`. O CI de testes está desligado por ele: conferir aqui no
servidor com `makima-check affected --since origin/master`, sem religar nada. O ok para publicar ainda precisa ser pedido no fim.

**Servidor:** todo comando pesado passa por uma fila (`scratchpad/tarefas/pesado.sh`), porque a produção está na mesma máquina.

Ao terminar cada uma: Neon revisa (até 2 rodadas); a Coordenação junta na branch `092-nami-sem-esforco`.

**Etapa 2**, depois de juntar: guia no app e nas docs (US 8, #939), sobras pequenas (#1156), prova das quatro frentes juntas,
gate completo, revisão final do Neon, CHANGELOG, docs, Kaguya. Publicar só com ok.

Fora, esperando o Gustavo: Open Finance (`092-open-finance.md`), autorização do Drive, testes no celular real.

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
