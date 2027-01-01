# Tasks: Metas que combinam com os meus valores

**Input**: [plan.md](plan.md), [spec.md](spec.md), [data-model.md](data-model.md), [contracts/](contracts/)

**Testes**: só regra, gravação, Desfazer e saúde (teto: 26 novos).

## Phase 1: Saúde não sai (entrega 1)

- [x] T001 Tirar a área de saúde de `values_context_for_counsel` e criar a leitura das 12 áreas para a meta em `agents/journal/values.py`
- [x] T002 Tirar os compromissos de saúde de `compromissos_de_valores` em `agents/journal/chat_tools.py`
- [x] T003 Testar que nenhuma frase, compromisso ou check-in de saúde aparece no bloco em `tests/agents/test_violet_076.py`

## Phase 2: Base (bloqueia as histórias)

- [x] T004 Criar tabelas e colunas do data-model em `agents/kaguya/schema_tasks_pg.sql`
- [x] T005 [P] Criar o motor puro da semana em `agents/kaguya/goal_week.py`
- [x] T006 [P] Criar o motor puro da análise em `agents/kaguya/experiment_analysis.py`
- [x] T007 Campos novos, rascunho, lixeira, registros, semanas e revisões em `agents/kaguya/tools_goals.py`
- [x] T008 Saúde, encerramento com foto, reabrir, convite e `closed_on` em `agents/kaguya/tools_experiments.py` e `agents/kaguya/experiment_adherence.py`
- [x] T009 Criar leituras sem saúde em `agents/kaguya/hermes_goals.py` e ligar em `agents/kaguya/toolset.py`, `agents/kaguya/digest_hermes.py`, `agents/kurisu/violet_context.py`
- [x] T010 [P] Marcar como saúde o experimento criado em `agents/maomao/bridges.py`; ignorar meta na lixeira em `agents/journal/references.py`
- [x] T011 Criar a porta única da IA em `agents/kaguya/goal_ai.py`
- [x] T012 Rotas novas em `webapp/backend/routers/tasks.py` e tabelas na versão da cópia em `webapp/backend/offline_catalog.py`
- [x] T013 Tipos e chamadas em `webapp/frontend/src/pages/kaguya/types.ts` e `webapp/frontend/src/pages/kaguya/api.ts`
- [x] T014 Testes dos motores, da IA e do banco em `tests/agents/test_kaguya_goals_113.py` e `tests/agents/test_kaguya_goals_113_db.py`

## Phase 3: US1 A meta está boa (P1)

**Teste independente**: "melhorar a saúde" mostra o que falta, e salva igual ao digitado.

- [x] T015 [US1] Motor dos cinco pontos em `webapp/frontend/src/pages/kaguya/lib/goalCheck.ts` com `goalCheck.test.ts`
- [x] T016 [US1] Rotas `metas/nova` e `metas/{id}/editar` em `webapp/frontend/src/pages/kaguya/lib/routes.ts`
- [x] T017 [US1] Página de escrever e conferir em `webapp/frontend/src/pages/kaguya/screens/GoalEditor.tsx`, com Desfazer

## Phase 4: US2 Combina com os valores (P1)

**Teste independente**: escolher a área mostra a própria frase ao lado.

- [x] T018 [US2] Área, frase e "Comparar com IA" em `webapp/frontend/src/pages/kaguya/components/GoalValue.tsx`

## Phase 5: US3 Semana ruim (P1)

**Teste independente**: "Semana difícil" e "Fiz o mínimo" deixam a semana cuidada.

- [x] T019 [US3] Mínimo, começo de 2 minutos e "se travar" em `webapp/frontend/src/pages/kaguya/screens/GoalEditor.tsx`
- [x] T020 [US3] Semana, registrar e Desfazer em `webapp/frontend/src/pages/kaguya/components/GoalWeek.tsx`
- [x] T021 [US3] Detalhe e lista sem cobrança em `webapp/frontend/src/pages/kaguya/screens/Goals.tsx`

## Phase 6: US5 O que o experimento mostrou (P2)

**Teste independente**: encerrar com "Mudar" sem escrever nada, ver o próximo preenchido e desfazer.

- [x] T022 [US5] Resultado, leitura por IA, perguntas e saídas em `webapp/frontend/src/pages/kaguya/components/ExperimentResult.tsx`
- [x] T023 [US5] Ligar no detalhe, na lista e no modal em `webapp/frontend/src/pages/kaguya/screens/Experiments.tsx` e `components/GoalModals.tsx`
- [x] T024 [US5] Convite único em `webapp/frontend/src/pages/kaguya/screens/Today.tsx`

## Phase 7: US4 Testar antes (P2)

**Teste independente**: pedir ideias, escolher uma, confirmar e ver o experimento ligado à meta.

- [x] T025 [US4] Ideias e rascunho em `webapp/frontend/src/pages/kaguya/components/ExperimentIdeas.tsx`

## Phase 8: US6 Acompanhar sem cobrança (P2)

**Teste independente**: "Deixar ir" e desfazer.

- [x] T026 [US6] Pergunta do mês e do prazo em `webapp/frontend/src/pages/kaguya/components/GoalReview.tsx`
- [x] T027 [P] [US6] Tirar "atrasada" das metas em `webapp/frontend/src/pages/violet/screens/Reflect.tsx`

## Phase 9: Fechamento

- [x] T028 Tipos, testes, `audit:design`, `impeccable detect` e guardrails
- [x] T029 Fotos em claro, escuro, celular e 2.560 × 1.440, com dados inventados
- [x] T030 Atualizar `agents/kaguya/AGENTS.md`, `agents/journal/AGENTS.md`, `docs/referencia/POSTGRES.md`, `webapp/docs/{API,FRONTEND,FEATURE_MAP}.md`, `CHANGELOG.md` e `webapp/frontend/src/design/conformance.json`

## Dependências

Phase 1 é independente. Phase 2 vem antes das telas. US1 → US2 e US3 (mesma página) → US4 e US6. US5 só depende da Phase 2.

**Em paralelo**: T005 com T006; T010 com T011; T027 com qualquer tela.

**Mínimo útil**: Phases 1 a 5.
