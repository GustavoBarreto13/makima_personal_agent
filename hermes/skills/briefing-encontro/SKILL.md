---
name: briefing-encontro
description: "Briefing antes de encontrar alguém ('vou encontrar a Ana amanhã'): junta o que a Komi sabe da pessoa, o que viram/leram juntos, o que o diário diz dela e quanto cabe no orçamento. Só leitura."
---

# Skill: Briefing pré-encontro

Fluxo composto, **somente leitura**: não grava nada. Carregue as skills dos domínios usados.

## Quando usar
"Vou encontrar a Ana", "vou ver o João sábado", "me prepara pra encontrar…".

## Passo a passo
1. `resolve_person` (komi): `none` → ofereça cadastrar; `many` → pergunte qual. Nunca siga com ambiguidade.
2. `get_person_briefing` (komi): apelidos, gostos, últimas interações, datas importantes, aniversário próximo.
   Complete com `list_interactions` / `list_person_notes` se faltar contexto.
3. **O que já fizeram juntos**: sessões de mídia com a pessoa (akane/marin/mai/frieren, quando houver vínculo) e
   menções recentes no diário (`search_bullets` com o nome).
4. **Orçamento**: se o encontro envolve sair, `get_budget_status` e/ou `get_month_plan` (nami) para dizer quanto cabe
   em Comer Fora/Lazer neste mês.
5. **Agenda**: `get_current_datetime` e `list_tasks_in_range` (kaguya) para checar choque de horário no dia combinado.

## Resposta
Curta, em bullets: **Quem é** (1 linha) · **Gostos e cuidados** · **Última vez que falaram** · **Assuntos/sugestões**
(algo que viram/leram, data importante chegando) · **Orçamento** (valor em negrito) · **Agenda** (choques, se houver).
Termine oferecendo registrar a interação DEPOIS do encontro ("quer que eu anote como foi?"), sem registrar agora.
