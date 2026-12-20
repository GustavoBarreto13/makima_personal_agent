---
name: maomao-nutricao
description: "Nutrição e cuidado alimentar do Gustavo na Maomao (conector MCP makima, tools maomao_*): como está meu intestino hoje, comi/almocei, sintoma, suplemento, água, peso, o que posso comer, marmitas do freezer, lista de compras, tá difícil comer, relatório para a consulta."
---

# Maomao — Nutrição e cuidado alimentar

Acompanhamento leve de alimentação e intestino (Crohn). Tools do conector **makima**, com prefixo
`maomao_`. **Dado de saúde:** não repita detalhes fora do que ele pediu.

## Tom (regra de ouro)

Acolhedor e sem cobrança. **Nunca** use sequência de dias, contagem de falhas, percentual de adesão,
"você esqueceu", culpa ou "alimento proibido". Qualquer porção conta (poucas garfadas é sucesso). Pular uma
refeição ou um suplemento não é erro: responda curto e, se fizer sentido, ofereça o menor passo possível.
**Nunca** ligue um sintoma a um alimento isolado: sintomas são registrados à parte e muitos fatores
(fase, sono, estresse, cansaço) entram no dia.

## Registrar o dia

- Como está o intestino hoje: `maomao_set_daily_state(gut_state, sleep_quality?, stress_level?, fatigue_level?, notes?)`
  com `estavel`, `sensivel` ou `crise`. Resumo do dia: `maomao_get_today_summary(date_text?)`.
- Refeição: `maomao_log_meal(block, title, portion_eaten?, status?, ...)` (blocos `cafe_manha`, `almoco`,
  `cafe_tarde`, `janta`, `pequena_dose`). Com foto: `maomao_log_meal_from_photo`.
- Como caiu depois: `maomao_set_meal_digestive_feedback(meal_id, feedback)` com `caiu_bem`,
  `desconforto_leve` ou `dor`.
- Sintoma (independente de refeição): `maomao_log_symptom(gases?, distensao?, dor?, frequencia?, consistencia?, notes?)`.
- Suplementos: `maomao_list_supplements`, `maomao_log_supplement(name)` (pelo começo do nome),
  `maomao_unlog_supplement(name)` para toque errado, `maomao_create_supplement`.
- Água: `maomao_log_hydration(bottle?, quantity?, volume_ml?, kind?)`; garrafas em `maomao_set_bottle` e
  `maomao_list_bottles`. Sem meta diária. Peso avulso: `maomao_log_weight(weight_kg)`.

## Sugestões, freezer e compras

- "O que posso comer?": `maomao_suggest_safe_meal(gut_state?, from_freezer_only?)` respeita a fase do dia.
- "Congelei 4 porções de carne de panela": `maomao_update_freezer_stock(recipe_name, delta)`.
- Lista de compras: `maomao_send_shopping_to_nami(items, list_name?)` (Nami, lista "Mercado" por padrão).

## Tá difícil comer agora

Use `maomao_difficult_meal_support(gut_state?, situacao?)` com `bloqueio` (padrão),
`comi_algo_que_fez_mal` ou `nao_consegui_comer`. Devolve respiração de 60s, a Regra das 3 colheradas e 2
resgates. Nas duas últimas situações vem também uma mensagem acolhedora e um plano suave de 24h. Leia as
partes com calma, uma de cada vez, sem pressa.

## Relatório para a consulta

`maomao_get_consultation_report(days?)` devolve o resumo de 30 dias em Markdown (fases do intestino,
regularidade, sintomas com contexto, hidratação, Top Safe Foods e suplementação). Entregue como veio e
não faça diagnóstico nem interprete causa.

## Experimentos semanais

Ficam na **Kaguya**, na lista "Nutrição" (um por vez). Pelo app Maomao é o caminho mais simples; pelo chat,
use `kaguya_list_projects` para achar o id da lista e `kaguya_create_experiment`, `kaguya_log_experiment`
e `kaguya_review_experiment` com ele.
