# Frente B · Metas: juntar, comprar e quitar dívida (US 5, FR-029 a FR-037)

Pasta: `/opt/makima_personal_agent/.claude/worktrees/092-b-metas` · branch `092-b-metas` · banco `nami092-b-testdb` em `127.0.0.1:55522` · API 8122 · tela 5122 · relatório `/tmp/claude-1001/s/725497043504/scratchpad/tarefas/rel/b.md`

**Você é dona de:** `agents/nami/tools_plan.py`, `screens/Home.tsx`, `lib/menu.ts`, `webapp/backend/routers/hub.py`, `agents/yato/*` (só o necessário para ligar a viagem).

## Entregar
1. **Motor puro** `goal_math.py`: quanto falta, por semana e por mês, data estimada sem prazo, recálculo a partir de hoje (sem falar em atraso), cabe ou não no que costuma sobrar, com duas saídas (nova data ou valor necessário), à vista x parcelado com o total de cada um.
   "O que costuma sobrar" = média do livre dos meses anteriores com dados; sem histórico, renda menos contas fixas, parcelas e a parte do plano de dívidas. Não prometa o mesmo dinheiro para a dívida e para a meta.
2. **Banco e tools** (`tools_goals.py`): criar, listar, "Separei", simular, editar, arquivar, todas com Desfazer, também pelo chat ("guardei 200 pra viagem"; dois nomes parecidos = pergunta).
   "Separei" não é gasto, sobe o progresso e baixa o livre da semana E o do mês no mesmo valor. A reserva da semana (`reservado_metas`) já desconta do livre antes do toque: tocar em "Separei" não pode descontar de novo, e não separar solta a reserva na semana seguinte. Defina a conta, escreva-a no topo do módulo e prove com sorteio: Início, Hub e Metas mostram o mesmo número.
3. **Meta de dívida** (FR-034): usa a dívida real e o plano que já existem (`tools_debts`, `card_ledger`, `debt_math`; só leitura). Progresso vem dos pagamentos reais, sem segundo lançamento. "Pagando X fica livre em <mês>; pagando Y, em <mês>, e economiza Z". A parte do mês do plano já sai do livre: a meta não reserva de novo. Dívida zerada conclui a meta e comemora uma vez.
4. **Viagem da Yato** (FR-036): criar a meta a partir do orçamento, e a viagem mostra quanto já foi juntado. A ligação com Meta da Kaguya é opcional: só se sair simples.
5. **Tela:** Metas no menu principal (Início, Lançamentos, Cartões, Metas, Mais; confira as abas do celular), lista, detalhe e criação em menos de 30 segundos (tipo, nome, valor, data opcional). No Início, só "Separar R$ X para <meta>" com "Separei", no máximo 3 e sem empurrar o número e as ações para fora da primeira tela do celular. Tela vazia explica e tem um botão.

Prove também: meta com data passada, meta sem data, meta maior do que cabe, várias metas somando mais do que sobra (o livre explica de onde vem), virada de semana e de mês, mês do "Recomeçar de hoje", Desfazer fora de ordem.
