# Revisão do cálculo · bloco 2 Dívidas · rodada final (R2)

**Veredito: AJUSTES**

Commits conferidos: d931f92c, eed6d037, 1347d4b8 e 71478301, comparados com `revisao-backend.md` (R1) e com os relatórios `relatorio-backend-r2.md` e `-r3.md`.
Nada foi editado nem commitado.
Os testes rodaram em um Postgres descartável (`nami092-b2rev2-testdb`, 127.0.0.1:55497), já removido.
Os scripts estão em `/tmp/nami092-b2/rev/test_revisao_b2.py` (R1) e `test_revisao_b2_r2.py` (R2), com as saídas em `r2-*.log`.

- Suíte oficial: `pytest tests/agents/nami/test_debts_pg.py tests/agents/nami/test_debt_math.py` → **33 passed**.
- Os 8 achados da R1 estão corrigidos e foram reproduzidos de novo. Só o teste_B antigo falha, e por estar obsoleto: ele supunha a fatura cheia em "A pagar". O teste novo B2 cobre o mesmo caso e passa.

| R1 | Situação | Evidência |
|---|---|---|
| 1. Fatura atrasada inteira com plano ativo / reserva eterna | Corrigido | "A pagar" mostra só a parte do mês (480, `plano_divida`). Quitar 8.000 pela tela Cartões leva a reserva a 0 em dezembro e janeiro (B2: livre 3.020 → 3.500) |
| 2. Extra apagava a parcela normal | Corrigido | test_A: livre 3.500, parcela de 500 segue em "A pagar" |
| 3. Parcela atrasada invisível / quitava a do mês | Corrigido | test_H passa e quita a de 20/11 |
| 4. Extra em pessoa contado em dobro com Despesa | Corrigido | test_E: livre 4.700 → 4.700 |
| 5. Desfazer fora de ordem (cartão e pessoa) | Corrigido | test_C: congelado 7.700. test_F: paid_amount 300 |
| 6. `/debts` sem pago no mês | Corrigido | `pago_mes_total`, `pago_mes`, `parte_mes_restante` |
| 7 e 8. Custo do atraso e cache | Corrigido | Conferido no código |

## Bloqueiam (dinheiro errado ou perda de dado)

### A. Cartão no plano esconde as faturas novas de "A pagar" para sempre (Alta)

- **Onde:** `agents/nami/tools_plan.py:167` e `:189` pulam todas as faturas de qualquer cartão em `cartoes_no_plano`. Esse conjunto (`tools_debts.py:953`) recebe todas as chaves de `cartoes_congelados`, inclusive de cartão cujo congelado já zerou.
- **Cenário N1 (reproduzido):** plano com o Nubank congelado em 8.000, criado em 15/12, e compra nova de R$ 300 em 20/12. Em 08/01, `get_card_invoices` mostra a fatura `2027-01` **fechada, R$ 300, vence 13/01**, mas "A pagar" só traz a parte do plano (480). A fatura das compras novas não aparece em lugar nenhum do Início.
- **Cenário N1b (reproduzido):** o dono quita o congelado (1.000) pelo plano e segue usando o cartão. Em janeiro, a fatura de R$ 300 também some: `a_pagar = []` e `dividas_plano_mes = 0`. Isso continua enquanto o plano estiver ativo.
- **Efeito no dinheiro (N4, reproduzido):** se o dono paga essa fatura nova (300) pela tela Cartões, `_saldo_congelado_atual` (`tools_debts.py:126`) soma toda transferência depois do baseline. O congelado cai para 7.700 e a parte do mês vira "180 restantes", embora a dívida real continue em 8.000. O pagamento da compra nova é contado como pagamento da dívida antiga, e a fatura nova continua em aberto e escondida. O resultado é atraso com juros numa conta que a tela não mostra.
- **Ajuste:** em `_a_pagar`, esconder só as faturas que já existiam no congelamento (fechamento até `started_at`) e continuar listando as faturas de compras posteriores. Também falta decidir como contar o pagamento das faturas novas no congelado: por exemplo, abater do pago o total das compras feitas no cartão depois do baseline, ou abater só o que passar das faturas novas fechadas.

### B. Trocar empréstimo de folha para débito cobra todos os meses passados de uma vez (Alta, recurso novo do 71478301)

- **Onde:** `update_loan` (`agents/nami/tools_loans.py:633`) troca `desconto_folha` e `conta` sem mexer em `parcelas_pagas`. Empréstimo em folha nunca avança `parcelas_pagas` (não há "Paguei" nem rotina mensal). O laço do mês corrente em `debt_plan_month_effect`, que agora soma toda parcela aberta desde `parcelas_pagas`, passa a tratar os meses em folha como atrasados.
- **Cenário N2 (reproduzido):** consignado em folha cadastrado com 1º vencimento em 05/01/2026, 24x de 480 e `parcelas_pagas = 0`. Em dezembro, o livre é 4.520 (folha de 480). O dono faz PATCH `{desconto_folha: false, conta: "Itau"}`. Resultado: livre **-760**, `emprestimos_pendentes = 5.760` e **12 parcelas "atrasadas"** em "A pagar", todas já descontadas do salário.
- **Raiz (de antes, que deixei passar na R1):** com `parcelas_pagas` parado, o saldo do consignado em folha nunca cai no `/debts` (`saldo = 9.600` depois de 12 meses). Por isso `total_devido` e o término ficam errados para todo empréstimo em folha.
- **Ajuste:** para empréstimo em folha, derivar as parcelas pagas pela data (vencimentos até hoje contam como pagos) ou avançar `parcelas_pagas` ao ler. Na troca de folha para débito, gravar `parcelas_pagas` com os vencimentos já passados (com Desfazer).

### C. Desfazer a edição do empréstimo apaga uma parcela paga depois (Média, perda de dado)

- **Onde:** `undo_debt_action`, ação `loan_update` (`tools_debts.py:2548`), restaura todos os campos absolutos do snapshot, inclusive `parcelas_pagas`, mesmo quando a edição não mexeu nesse campo.
- **Cenário N3 (reproduzido):** PATCH só da nota, depois "Paguei" da parcela de dezembro (k: 0 → 1) e depois "Desfazer" da edição. Resultado: `parcelas_pagas = 0`, enquanto a despesa da parcela continua viva. O saldo fica uma amortização acima do real, e no fim do contrato o sistema cobra uma parcela a mais. É o mesmo tipo de problema da R1 #5.
- **Ajuste:** guardar e restaurar só os campos que a edição mudou, ou desfazer `parcelas_pagas` por delta.

## Para depois (não bloqueiam)

- Dívida com pessoa paga em parte com Despesa (ex.: 100 de 200) tira a pessoa de "A pagar" e solta a parcela inteira, e o livre sobe os 100 que faltam. Vem de antes da R1 e é um caso de borda.
- `/debts` usa `dias_atraso` máximo no topo do cartão, o que serve só para exibição (o custo agora é somado por fatura).
- Em mês futuro, a reserva do cartão usa a simulação do mês corrente (aproximação aceitável).
- No teardown do meu script, `DROP DATABASE` falha por causa de uma conexão aberta pelo próprio script. Isso não afeta a suíte oficial.
