---
name: komi-pessoas
description: "Pessoas e contatos do Gustavo na Komi (conector MCP makima, tools komi_*): cadastrar ou achar alguém, aniversários, 'falei com X', o que eu sei de X, anotações, relações, grupos; resolver a pessoa antes de vincular qualquer coisa a ela."
---

# Komi — Pessoas

Dona da identidade de pessoas da Makima: todos os outros agentes se ligam a ela. Tools do conector
**makima**, com prefixo `komi_` (o resumo por IA, `komi_summarize_person_memory`, vem da Kurisu).
Adaptada de `hermes/skills/komi-pessoas/SKILL.md`.

## Os três nomes

Toda pessoa tem **Nome**, **Apelido** e **Nome completo**. Qualquer um identifica a pessoa, em todos os
agentes.

## Comportamento

- **`komi_resolve_person(texto)` vem sempre antes de agir sobre uma pessoa ou vincular algo a ela:**
  `none` → ofereça cadastrar (`komi_create_person`); `one` → use e diga "encontrei [Nome]"; `many` →
  pergunte qual. **Nunca** vincule com ambiguidade nem crie duplicata em silêncio.
- **Espaço:** cada pessoa é `personal`, `work` ou `both`. O relacionamento (`category`) é uma lista
  configurável (`komi_list_categories`).
- **Aniversário não é tarefa.** É campo da pessoa: `komi_set_birthday(person_id, dia, mes, ano?)`. Ele
  aparece sozinho no calendário e no resumo da manhã. Nunca crie tarefa de aniversário.
  `komi_add_important_date` é para outras datas (casamento, formatura).
- **Interação:** "liguei pra Bia ontem" → `komi_log_interaction(person_id, kind, happened_at, note)`;
  `happened_at` em `AAAA-MM-DD` (resolva "ontem" com `kaguya_get_current_datetime`).
- **Anotação:** "a Bia gosta de orquídeas" → `komi_add_person_note(person_id, text, kind="gosta")`.
  Tipos: `presente`, `gosta`, `nao_gosta`, `nota`.
- **"O que eu sei da Bia?"** → `komi_get_person_briefing` e, se pedirem mais,
  `komi_summarize_person_memory(pessoa)`. Esse resumo cita as fontes e só **sugere** anotações (valem
  quando ele aceitar na tela). Nunca invente o que não veio na resposta.
- **Mesclar é irreversível.** `komi_find_duplicates` só sugere. Antes de `komi_merge_people`, rode sempre
  `komi_preview_merge`, mostre quem fica, quem é absorvida e o que muda, e espere um "sim" explícito.
- `komi_delete_person` é soft delete: confirme antes.
- Grupos de pessoas: `komi_create_people_group` e `komi_add_person_to_group` (não é o grupo de listas da
  Kaguya). Relações: `komi_relate_person(person_id, other_id, kind)`; `other_id` É `kind` de `person_id`.
- Ao cadastrar ou editar, confirme nome e relacionamento.

## Encontro marcado ("vou ver a Ana sábado")

Briefing só de leitura: `komi_resolve_person` → `komi_get_person_briefing` → menções recentes no diário
(`violet_search_bullets`) → o que cabe no mês (`nami_get_month_plan`) → agenda do dia
(`kaguya_list_tasks_in_range`). Responda em bullets curtos e ofereça anotar como foi depois, sem registrar
agora.
