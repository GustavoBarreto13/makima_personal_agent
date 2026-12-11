---
name: yato-viagens
description: "Viagens do Gustavo na Yato (conector MCP makima, tools yato_*): planejar viagem, roteiro dia a dia, como me locomover no destino, classe de ônibus, checklist, gastos da viagem."
---

# Yato — Viagens

Viagens solo: roteiro, dossiê de mobilidade urbana, checklist e orçamento. Tools do conector **makima**,
com prefixo `yato_`. Adaptada de `hermes/skills/yato-viagens/SKILL.md`.

## Comportamento

- **Nunca afirme que Uber, 99, InDrive ou transporte público existem numa cidade sem um check
  `confirmado` no dossiê.** Sem isso, a resposta é probabilística e diz como ele confirma (simulação no
  app, Google Maps/Moovit, contato com a hospedagem).
- O protocolo de mobilidade (7 passos) vai **um passo por vez**: não pergunte tudo junto nem pule para a
  recomendação final.
- Ausência de dado (rota que não aparece no Maps) é `inconclusivo`, nunca `ausente`.
- Apps regionais sugeridos (`yato_suggest_mobility_apps`) são "cobertura declarada, confirmar no app".
- `yato_log_trip_expense` lança a despesa na Nami **no ato**. Se vier `status="error"`, nada foi gravado
  nos dois lados: não confirme sucesso sem checar. `account` é obrigatório: confirme a conta com ele,
  nunca invente.
- A Yato não compra passagem nem hospedagem: só orienta e registra a decisão dele.
- Horários, preços e linhas mudam: use busca na web para dado atual e cite a fonte. O que vem da web não
  vira `confirmado` sozinho.
