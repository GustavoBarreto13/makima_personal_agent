# Plano de dívidas: revisão do desenho (spec 092, US 10) · 25/12/2026

Revisão feita com Opus, sem editar código. **Espera o ok do Gustavo antes de construir.**

## Por que cada correção abre erro novo

A suspeita da passagem está certa em parte. Recalcular pelas transações é bom; o problema é outro:

1. **O plano congela um saldo, não uma data.** `saldo_inicial` é uma foto. Tudo que mexe na dívida antiga depois
   (estorno, compra apagada ou corrigida) precisa de regra própria, e o limite pela dívida real esconde a diferença.
2. **Há duas contas para o mesmo cartão.** O Início separa dívida antiga e compras novas; a tela Cartões
   (`get_card_invoices`) abate sempre da fatura mais antiga. As duas discordam.
3. **O pagamento é anotado em dois lugares:** em `transactions` e em `nami_debt_plan_months.pagamentos`. Se um muda, o outro não sabe.

Registrar eventos do plano **não** resolve: seria mais um lugar para sair de sincronia.

## Erros além dos 4 conhecidos (reproduzidos em banco descartável)

| | Caso | Resultado |
|---|---|---|
| H1 | Apagar compra antiga de R$ 1.000 e comprar R$ 1.000 | cobra 9.000 para uma dívida de 8.000 |
| H2 | Pagar a fatura nova de R$ 300 | some do Início, mas segue em aberto na tela Cartões |
| H3a | Apagar no extrato um pagamento extra de empréstimo | o "livre" sobe R$ 500 que não existem |
| H3b | Apagar no extrato um pagamento do cartão | a reserva do mês fica em 900, e o certo é 312 |
| H4 | Empréstimo SAC em mês futuro | desconta 1.240, e o certo é 1.020 |

## Proposta: congelar a data e ter uma conta só por cartão

**Muda**
- O plano guarda só o corte (`congelado_data`, `congelado_em`) e a taxa. A dívida antiga é calculada pelo que existia até ali.
- Uma função pura faz a conta do cartão, e Início, Minhas dívidas e Cartões usam a mesma. Regras:
  - compra depois do corte: fatura nova;
  - estorno: abate faturas novas, depois a dívida antiga;
  - pagamento pelo plano: abate a dívida antiga, depois as novas;
  - outro pagamento: abate faturas novas fechadas, depois a antiga, depois a aberta.
- O pagamento do plano leva a marca na própria transação (`source='plano_dividas'`), já na gravação.
- Empréstimo: o valor da parcela sai sempre do número dela (erro 3 e H4). Ao desfazer a saída da folha, forma de pagar e
  contador voltam juntos ou nenhum volta (erro 4), e a mensagem diz quando nada mudou.

**Sai**
- `saldo_atual`, `baseline_tx_ids`, `_ressincronizar_congelados`, o limite pela dívida real e os ramos de "plano antigo".
  O plano nunca foi publicado (`v0.84.0` não tem a tabela), então não há dado para migrar.
- Pagamentos de cartão e de empréstimo em `nami_debt_plan_months`. Ficam o modo do mês e o pagamento a pessoa sem despesa.

**Fica igual:** telas, rotas, ritmos, simulação e a FR-071.

## Testes que provam

1. **Regra-mãe, por sorteio:** dívida antiga + faturas novas − crédito = dívida real, em qualquer ordem de compra, estorno,
   pagamento, exclusão e Desfazer. O protótipo passou em 200 mil conferências e nos casos E1, E2, E3, P1 e N4.
2. Os 4 erros da conferência final (E1 a E3, P1, P2, SAC em folha, Desfazer fora de ordem) e H1 a H4 viram testes oficiais.
3. Início, Minhas dívidas e Cartões mostram o mesmo valor em aberto, em todos os cenários.
4. Os 24 testes atuais de `test_debts_pg.py` seguem passando, salvo os que olham os campos que saem.

## Limites

O protótipo cobre só a conta do cartão. Parcelamento de fatura e a reserva do mês ainda não foram prototipados com a regra nova.
