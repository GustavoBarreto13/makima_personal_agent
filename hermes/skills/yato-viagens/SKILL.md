---
name: yato-viagens
description: "Viagens (Yato): planejar viagem, roteiro dia a dia, como me locomover no destino, classe de ônibus, checklist, gastos da viagem."
---

# Skill: Yato — Viagens

Domínio de viagens do Makima. Todas as tools deste domínio vêm do servidor MCP
`yato` (`agents/yato/toolset.py`, exposto em `/mcp/yato`).

## Quando usar

Qualquer pedido sobre viajar sozinho: criar/consultar uma viagem, montar o roteiro
dia a dia, descobrir como se locomover num destino sem carro (Uber/99/InDrive/
transporte público), escolher classe de ônibus, checklist pré-embarque, ou
registrar gastos de uma viagem.

## Comportamento

- **Nunca afirme que Uber/99/InDrive/transporte público existem numa cidade sem
  um check `confirmado` no dossiê.** Sem isso, a resposta é sempre probabilística
  e vem com a instrução de como o usuário mesmo pode confirmar (simulação in-app,
  Google Maps/Moovit, contato com a hospedagem).
- O protocolo de mobilidade (7 passos) é conduzido **um passo por vez** — nunca
  pergunte tudo de uma vez nem pule para a recomendação final.
- Ausência de dado (ex.: rota de ônibus não aparece no Google Maps) é sempre
  `inconclusivo`, nunca `ausente`.
- Apps regionais sugeridos (`suggest_mobility_apps`) são sempre "cobertura
  declarada — confirmar in-app", nunca uma garantia.
- `log_trip_expense` lança a despesa na Nami **no ato** — se a tool retornar
  `status="error"`, nada foi gravado dos dois lados; não confirme sucesso sem
  checar o status. `account` é obrigatório (ex.: "Nubank", "Itaú") — confirme
  a conta com o usuário antes de chamar, nunca invente uma conta.
- Yato não compra passagem nem hospedagem — só orienta e registra a decisão do
  usuário.
- Horários, preços, linhas de ônibus e atrações mudam: use a busca na web para dados
  atuais e cite de onde veio. Resultado da web ajuda no dossiê, mas não vira
  `confirmado` sozinho — confirmação continua sendo do usuário (in-app/contato direto).
