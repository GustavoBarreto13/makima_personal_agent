# Tasks: Digest organizador da Kaguya (spec 088)

Espelhado na Kaguya (projeto **Makima Project**): tarefa-mãe **#986**, subtarefas **#987–#993**; as fases do modal e do conselho já existiam como **#984** e **#985** (não deu para movê-las para dentro da #986). `[P]` = pode rodar em paralelo.
Fonte: [`spec.md`](spec.md) (o quê) e [`plan.md`](plan.md) § 0 (como). Ordem: F0a → F0b → F1 → F2 → F3; F0c (#984) em paralelo à F0b/F1; F4 e F5 independentes.

> Regra de todo texto que o usuário lê: máx. 3 prioridades, sem cobrança, sem sequência, sem "você adiou N vezes", foco/Pomodoro nunca (AGENTS.md § Acessibilidade cognitiva).

## F0a — Campos novos (#987)
- [x] T001 Migração idempotente em `agents/kaguya/schema_tasks_pg.sql`: `tasks.effort` (1–3, NULL), `tasks.executor` (`me`/`ai`/`ai_me`, padrão `me`) e, se confirmado, `tasks.deadline_time`
- [x] T002 `create_task`/`update_task`/`bulk_update_tasks` aceitam `effort` e `executor` (`tools_tasks.py`, `tools_bulk.py`) + testes
- [x] T003 [P] Smart-lists por esforço em `tools_filters.py` (Rápidas=1, Média=2 nova, Alta energia=3), compatíveis com as tags `#5min`/`#alta-energia` + testes
- [x] T004 [P] Criar os contextos @ `casa`, `escritório`, `celular` (`tools_contexts.py`)
- [x] T005 Expor os campos no toolset do Hermes (contrato da spec 081) e em `webapp/backend/routers/tasks.py`
- [x] T006 Documentar em `docs/referencia/POSTGRES.md` e `agents/kaguya/AGENTS.md`

## F0b — Preenchimento em lote (#988)
- [x] T007 Script de lote que lista as abertas em grupos de 30 para o Hermes classificar (`gtd_status`, `effort`, `executor`, @)
- [x] T008 O Hermes classifica, mostra o resultado e **só aplica com aprovação** (`bulk_update_tasks`, desfazível com `undo_bulk_update`)
- [x] T009 Medir o acerto (meta SC-003: ≥ 80% preenchidas) e decidir se liga o chute ao criar por chat — **feito:** medido em 18/12: 71 de 75 tarefas-raiz abertas (95%) e 71 de 255 no total (28%); as 180 subtarefas herdam o contexto do pai e as 4 "aguardando" ficaram sem esforço. O chute no chat segue **desligado** (decisão do usuário, T041)
- [x] T010 Propor "Delegar" nas tarefas com pessoa envolvida (`waiting` + `waiting_person_id`), sem vincular sem confirmação — **feito:** na skill `kaguya-tarefas`: o Hermes **propõe** Aguardando com pessoa da Komi, nunca aplica sozinho
- [x] T011 Atualizar a skill `kaguya-tarefas` para usar `effort` no lugar das tags e copiá-la para `/opt/data/skills/` — **feito:** skill atualizada (effort/executor/classificar/delegar); copiar para `/opt/data/skills/` ao publicar

## F0c — Modal de tarefa (#984, tarefa já existente)
- [x] T012 Layout decidido (título → lista → coluna → tipo → prioridade → Data inicial → Data fim → bloco GTD) em `NewTaskModal.tsx`, `TaskDetailPanel.tsx` e `QuickAddBar.tsx`, criar e editar iguais
- [x] T013 Sem Duração em `type='task'`; remover o acoplamento duração↔horário; ajustar `taskParser` e `KaguyaShell.test.tsx`
- [x] T014 Bloco GTD sempre visível: esforço, quem faz, classificação (próxima ação · aguardando · **delegar** · algum dia), local @; "delegar" pede "para quem?"
- [x] T015 Seções recolhidas com toggle próprio (Repetir, Adiar até, Etiquetas, Pessoas, Avisar, Notas, Subtarefas); abre sozinha se já tem conteúdo
- [x] T016 Fluxo Design System + impeccable: `impeccable context`, `detect`, `npm run audit:design`, `npm test` (`node:22`), claro/escuro e mobile `< 640px`, `conformance.json`

## F1 — Motor de agenda (#989)
- [x] T017 `agenda_engine.py`: janelas de trabalho e livres a partir de `get_schedule_prefs` + exceções (fim de semana/folga só pessoais)
- [x] T018 [P] Capacidade por esforço em `capacity.py` (`executor=ai` fora) + testes — **feito:** `capacity.minutos_estimados`/`estimativa_da_tarefa` (duração manda; senão 15/30/60 min por esforço; `executor=ai` não ocupa o usuário) ligados ao Meu Dia
- [x] T019 Ordenação e encaixe dos candidatos (vencidas, hoje, futuro) respeitando espaço e @; máx. 3 prioridades no dia todo
- [x] T020 Testes com dados reais: dia útil, fim de semana, exceção, almoço livre

## F2 — Memória de sugestões (#990)
- [x] T021 Tabela `kaguya_digest_itens` (idempotente) e gravação em `salvar_digest_dia`
- [x] T022 Job noturno `digest_outcomes` (~03:50) em `scheduler/jobs.py` + `registry.py`, lendo `task_activity`
- [x] T023 Resumo por tarefa com poucos tokens; sugerida 3+ vezes → perguntar o que trava e oferecer dividir
- [x] T024 Testes (resposta × desfecho, sem texto de cobrança)

## F3 — Novo digest do Hermes (#991)
- [x] T025 `preparar_digest_dia` entrega janelas, candidatos, histórico, `ontem`, `conselho_ontem`, `espaco`, `contexto_local`, `esforco`, `executor` (estender `_slim_tasks`; diário de ontem com ~800 caracteres)
- [x] T026 Dia sem tarefa ainda manda agenda e aniversários (`salvar_digest_dia` aceita lista vazia)
- [x] T027 Reescrever a skill `digest-dia` (baixa energia, linha "a IA pode adiantar") e copiá-la para produção
- [x] T028 (**descartado: o digest antigo foi removido, não há mais o que cair de volta**) Vigia das 08:45: se o digest do Hermes não saiu, manda o antigo
- [x] T029 (**descartado: a sombra foi removida**) Comparar 7 dias lado a lado (07:00 × 07:15) e medir SC-001 a SC-005
- [x] T030 Cortar `MOTOR_KAGUYA_DIGEST=hermes` (**com autorização**) e remover o script antigo depois de estável

## F4 — Opcional (#992)
- [x] T031 Pergunta de energia 1–5 no digest (resposta por número) — **feito:** linha opcional "diga energia de 1 a 5" no fim do aviso + regra na skill (palavra "energia" evita colidir com os números das tarefas)
- [x] T032 Metas e valores como uma linha, quando existirem — **feito:** `preparar_digest_dia` traz `direcao` (≤1 meta, experimentos, valores); o Hermes cita em no máximo uma frase

## F5 — Conselho do dia pelo Hermes (#985, tarefa já existente)
- [x] T033 Conferir se a API do Hermes lê `USER.md`/`MEMORY.md` — **feito:** conferido: o `api_server` tem o toolset `memory` e os crons leem a memória por `memoria_leitura.py`
- [x] T034 `preparar_conselho_do_dia`/`salvar_conselho_do_dia`, skill do conselho e endpoint `POST /api/journal/counsel` com reserva no caminho atual
- [x] T035 Gravação de memória (1–2 por conselho, "Guardei: …", sem texto cru de emoção) e `counsel_chat.py`
- [x] T036 Suavizar `weekly_review.py` ("tapa na cara") e `emotion_analysis.py` ("confronto")

## Fechamento (#993)
- [x] T037 Checklist de entrega: `ROADMAP.md`, `POSTGRES.md`, `agents/kaguya/AGENTS.md`, `webapp/docs/{API,FRONTEND}.md`, `README.md`, `CHANGELOG.md`
- [x] T038 Skills do Hermes em `/opt/data/skills/` (incluindo `digest-lucy` e `kurisu-caderno`); `SOUL.md` só com commit + push + deploy (autorização)
- [x] T039 Rodar os 256 testes de banco num Postgres de teste antes do deploy
- [x] T040 Regenerar as skills do claude.ai (`build_skills.py`) — **feito:** skills `kaguya-tarefas` e `violet-diario` do claude.ai atualizadas e zips gerados (`claude_ai/dist/`, não versionado)
- [x] T041 Decisões do usuário (20/12/2026): `deadline_time` **mantido** na UI, `reference` em `gtd_status` **descartado** (referências vão pro Caderno da Kurisu), chute no chat **desligado** (T009); frase pessoal sobre metas/experimentos fica opcional na memória do Hermes
