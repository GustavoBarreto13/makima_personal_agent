# Conferência final · Bloco 2 Dívidas (commit `05812cad`)

**Veredito: AJUSTES**

Commit conferido: `05812cad` contra os achados A, B e C de `revisao-backend-r2.md` e `relatorio-r4.md`.
Nada foi editado nem commitado no repositório.
Os testes rodaram em Postgres descartável (`nami092-finalrev-testdb`, `127.0.0.1:55507`), já parado e removido. Script adicional em `/tmp/nami092-b2/rev/test_revisao_final.py`.

- Suíte oficial: `pytest tests/agents/nami/test_debts_pg.py tests/agents/nami/test_debt_math.py` → **38 passed**.
- Tela (Vitest): `npx vitest run src/pages/nami/screens.test.tsx` → **28 passed**.
- Script R2 (`rev/test_revisao_b2_r2.py`): os **6 cenários** (`N1`, `N1b`, `N2`, `N3`, `N4`, `B2`) passaram.

## Status dos achados A, B e C da R2

| R2 | Situação | Evidência |
|---|---|---|
| A. Cartão no plano escondendo faturas novas | Parcial (cenários N1/N1b/N4 ok; **2 erros novos de dinheiro no diff**) | N1, N1b, N4, pagamento misto (300 nova + 200 congelado) e parcelamento de fatura antiga passaram; porém estorno (`Receita`) e `pay_debt_plan_part` antes da fatura nova erram o dinheiro (itens 1 e 2) |
| B. Empréstimo em folha → débito em conta | Parcial (cenário N2 e tela ok; **erro novo em SAC folha**) | PRICE em folha, troca no vencimento, empréstimo já terminado e edição na tela passaram; porém SAC em folha calcula a parcela com `k` cru (item 3) |
| C. Desfazer da edição de empréstimo | Parcial (cenário N3 e `undo_token` ok; **furo fora de ordem**) | N3, idempotência e Desfazer pela tela passaram; porém desfazer `folha → conta` depois de trocar só a conta zera `parcelas_pagas` em débito (item 4) |

## Bloqueiam (dinheiro errado introduzido/exposto no diff)

### 1. Estorno (`Receita`) em cartão congelado cria fatura fantasma e desvia pagamento do plano (Alta)

- **Onde:** `agents/nami/tools_debts.py:165-184` (`_razao_cartao_congelado` busca apenas `tipo IN ('Despesa', 'Transferencia')` e ignora `Receita`).
- **Por que o limite pela `divida_real` não segura:**
  - **E1 (estorno de compra nova, reproduzido):** Cartão congelado em R$ 8.000 (`extra = 480`), compra nova de R$ 300 em 20/12 e estorno (`Receita`) de R$ 300 em 22/12 (`divida_real = 8.000`). Em 08/01, "A pagar" cobra uma **fatura fantasma `2027-01` de R$ 300**. Quando o dono paga os R$ 480 da parte do mês pela tela Cartões (`register_card_payment`), `_razao_cartao_congelado` usa R$ 300 para "quitar" a compra já estornada e credita só **R$ 180** no plano (`pago_mes = 180.0`, `parte_mes_restante = 300.0`, e "A pagar" segue cobrando R$ 300 do plano mesmo com `divida_real = 7.520`).
  - **E2 (congelado quitado + estorno, reproduzido):** Congelado de R$ 1.000 quitado pelo plano, compra de R$ 300 em 20/12 + estorno de R$ 300 em 22/12 (`divida_atual = 0.0`). Em 14/01, "A pagar" lista fatura **atrasada de R$ 300** e acende `tem_divida_atrasada = True` num cartão zerado.
  - **E3 (estorno de compra antiga + compra nova, reproduzido):** Congelado 8.000, estorno de R$ 1.000 em 20/12 e compra nova de R$ 1.000 em 21/12 (`divida_real = 8.000`). O sistema cobra `saldo_congelado_plano = 8.000` **e** fatura nova de R$ 1.000 (**R$ 9.000** para uma dívida real de R$ 8.000).
- **Ajuste:** Incluir `Receita` (com `data <= today` e fora do `baseline_tx_ids`, passando o `baseline_tx_ids` no `save_debt_plan` a gravar também `Receita` pré-existentes) na linha do tempo de `_razao_cartao_congelado`. Diferente de pagamento, estorno abate compras novas mesmo antes do fechamento (sem exigir `fecha < data`) até o saldo de compras novas acumuladas até a data, e o excedente abate `resta_congelado` — sem somar em `pago_congelado_mes` (estorno não é dinheiro pago do bolso no mês).

### 2. `pay_debt_plan_part("cartao")` calcula o saldo antes de registrar o pagamento em `nami_debt_plan_months` (Alta)

- **Onde:** `agents/nami/tools_debts.py:2064-2090`. A transferência nasce na linha 2049, `_saldo_congelado_atual` roda na linha 2067 (consultando `nami_debt_plan_months` para identificar `do_plano`) e o pagamento só entra em `nami_debt_plan_months` na linha 2086.
- **Reproduzido:**
  - **P1:** Congelado 8.000 + fatura nova fechada de R$ 300 em aberto em 08/01. `pay_debt_plan_part("cartao", cid, valor=480.0, data="2027-01-08")` trata os 480 como pagamento fora do plano, desvia 300 para a fatura nova, devolve `saldo_restante = 7.820,00` e grava `saldo_atual = 7.820,00` no JSONB — enquanto `get_debts_overview()` logo depois mostra **7.520,00**.
  - **P2 (quitação):** Congelado de R$ 480 + fatura nova fechada de R$ 300 em aberto. Pagar os R$ 480 pelo plano devolve **`saldo_restante = 300.0`, `quitou = False`, `valor_liberado_mensal = 0.0`, `celebracao = None`**, mesmo com o congelado já quitado (`overview = 0.0`).
- **Ajuste:** Gravar a entrada em `nami_debt_plan_months` antes de chamar `_saldo_congelado_atual` (dentro da mesma transação).

### 3. Empréstimo SAC em folha cobra a 1ª parcela no `livre` e muda o `livre` ao sair da folha (Média)

- **Onde:** `agents/nami/tools_debts.py:981-999` (`debt_plan_month_effect`). No bloco `folha_ate` (linha 972), o código já usa `{**l, "parcelas_pagas": achado_f[0]}`; mas no bloco de `desconto_folha` (linha 985), usa `pmt = loan_installment_value(l)` com o `parcelas_pagas` cru (`0`).
- **Reproduzido (`test_B_sac_folha_desconto_no_mes_e_troca`):** Consignado SAC de R$ 12.000 em 12x a 2% a.m., 1º vencimento `2026-01-05`, `parcelas_pagas = 0`, `desconto_folha = True`. Em dez/2026 (parcela 12 = R$ 1.020), `get_month_plan()` desconta **`desconto_folha = 1.240,00`** (`livre = 3.760,00`). Ao trocar para débito em conta, cai para `1.020,00` e o `livre` salta +R$ 220 para **`3.980,00`**.
- **Ajuste:** No ramo `if l.get("desconto_folha") or is_future:`, calcular `pmt_mes = loan_installment_value({**l, "parcelas_pagas": idx})` para a parcela `idx` do mês.

### 4. Desfazer fora de ordem de `folha → conta` após trocar a conta derruba `parcelas_pagas` para 0 em débito (Alta)

- **Onde:** `agents/nami/tools_loans.py:878-890` (`undo_loan_update_on_cursor`). Quando a edição 1 troca `folha → conta` (auto-gravando `parcelas_pagas: 0 → 12`) e uma edição 2 depois muda só a conta (`Itau → Bradesco`), desfazer a edição 1 preserva `desconto_folha = False` e `conta = 'Bradesco'` (porque `como_paga` mudou), **mas ainda assim aplica o delta `-12` em `parcelas_pagas`**.
- **Reproduzido (`test_C_folha_para_conta_depois_muda_conta_depois_desfaz_primeira`):** Resultado após desfazer `u1`: `desconto_folha = False`, `conta = 'Bradesco'`, **`parcelas_pagas = 0`**, `livre = -760.0`, `emprestimos_pendentes = 5.760,00` e **12 parcelas atrasadas** em "A pagar" (recria exatamente o achado B da R2).
- **Ajuste:** Quando `parcelas_pagas` foi preenchido automaticamente pela saída da folha (ou junto de `desconto_folha: True → False`), só desfazer esse salto se `como_paga` também for desfeito (isto é, se o empréstimo realmente voltar para a folha).

## Para depois (não bloqueia, mas é 1 linha junto no ajuste)

- **Colisão de chave em `a_pagar` no mesmo ciclo do congelamento (`test_A_compra_no_mesmo_ciclo_do_congelamento_colisao_chave`):** Se a dívida congelada e uma compra nova caírem na mesma fatura (ex.: 10/12 e 20/12 → `2027-01`) e ficarem atrasadas, `tools_debts.py:1147` usa `invoice = '2027-01'` também no item `plano_divida=True`, gerando `payableKey` idêntica no React (`MonthDetails.tsx`, `Home.tsx`). Usar sempre `f"plano-{mes_key}"` no item `plano_divida=True` resolve de vez.
