# Passagem · Spec 092 (Nami sem esforço) · 25/12/2026

Para o chat novo de **Coordenação**. Abra com o modelo **Opus** e use a skill `equipe-orca`.
Responda ao Gustavo em português, curto e simples (ele tem TDAH e depressão).

## Pedido do Gustavo

Fazer a spec 092 inteira, em blocos, sem parar entre eles até a cota acabar.
Agora: o bloco de Dívidas travou. Antes de corrigir de novo, **um modelo pesado (Opus) revê o desenho do plano de dívidas**.

## Onde está

- Worktree: `.claude/worktrees/092-nami-sem-esforco`, branch `092-nami-sem-esforco`.
- **Não tocar no checkout principal** (`/opt/makima_personal_agent`): outra sessão trabalha nele (branch `093-makima-desktop`).
- Publicado: `v0.83.0` (compras do Nubank e começo em 3 passos) e `v0.84.0` ("Livre esta semana" e menu enxuto).
- Não publicado (commits locais): o bloco 2 (Dívidas), o tom "sem bronca" e a pesquisa de Open Finance.

## Próximo passo

1. **Revisão de desenho (Opus, sem editar código).** Alvo: plano de dívidas em `agents/nami/tools_debts.py`,
   `debt_math.py`, `tools_loans.py` e tabelas `nami_debt_plan*` em `schema_pg.sql`. Spec: US 10 e FR-066 a FR-074
   em `specs/092-nami-sem-esforco/spec.md`.
   - Pergunta: por que cada correção abre erro novo? Suspeita a confirmar (não verificada): o saldo congelado é
     recalculado a partir das transações a cada leitura, e cada caso (estorno, pagamento fora do plano, fatura nova)
     precisa de uma regra própria. Vale registrar os eventos do plano e derivar de uma fonte só? Ou simplificar o FR-071?
   - Saída: proposta curta, com o que muda, o que sai e os testes que provam. **Pedir ok do Gustavo antes de construir.**
2. **Corrigir os 4 erros de dinheiro** em `docs/planos/092-dividas-conferencia-final.md` (histórico da rodada
   anterior em `092-dividas-revisao-r2.md`). Construtor: Opus. Juntar tudo num recado só.
3. Revisão cruzada, depois CHANGELOG `[Unreleased]`, docs, Kaguya.
4. Publicar **só com ok do Gustavo**, como `v0.84.1`.

Se o desenho for demorar, a alternativa já falada é publicar as dívidas sem o plano de pagamento
(lista do que deve + parcelas no "livre"). O trabalho de separar ainda não foi estimado.

## Depois das dívidas

- Bloco 3: e-mail, boletos, Itaú, importação (#933, #940).
- Bloco 4: metas, instruções, ritual, guia (#936, #937, #938). O "sem bronca" já foi feito (commit `3a1c83ac`, sem revisão);
  sobram 3 trechos no tom antigo: `hermes/SOUL.md` linha 18, `hermes/AGENTS.md` linha 399, `agents/nami/AGENTS.md` linha 5.
  `claude_ai/dist/nami-financas.zip` precisa de upload manual no claude.ai.
- Bloco 5: base de conhecimento, Hermes, banco. Pesquisa em `docs/planos/092-open-finance.md`; o Gustavo ainda não decidiu sobre o Pluggy.

## A confirmar com o Gustavo

- Folga de 10% da renda; ritmos 30/60/90% com "Equilibrado" marcado.
- Do lado dele: instalar o app novo, ligar o MacroDroid (#931) e usar 7 dias.

## Regras

- Commits locais liberados. Push, merge e deploy só com ok para aquela entrega; commit/push do cofre do Obsidian também.
- Versão: o número do meio só sobe quando a spec fechar.
- Workers: proibido push, deploy, merge, `git stash`, produção ou dados reais, apagar o que não criou.
  Não tocar nos containers `makima-*`, `personal-agent-makimadb-*` nem `nami092-real-db`.
- Dar aos workers o caminho da worktree (`--worktree path:...`); fechar a aba quando o worker terminar.

## Orca

Run anterior: `run_b27999e9026a`. Nenhum worker rodando. Relatórios antigos em `/tmp/nami092-b2/` (somem se a máquina reiniciar).

## Kaguya

Projeto 11: tarefa #929 (andamento) e #941 (dívidas). Sobras: #1156, #1157, #1158.
