# Feature Specification: Digest organizador da Kaguya

**Feature Branch**: `codex/087-makima-hub` (a 088 ainda não tem branch própria)
**Created**: 2026-12-17
**Status**: Ready for planning (nenhum código da feature escrito; ver `entregue-sem-plano.md` para o que já foi feito)
**Input**: O digest das 07:00 deixa de ser só um aviso e passa a organizar o dia: lê o que está atrasado, o que é de hoje e o que vem pela frente, encaixa no tempo real, propõe mudanças nas tarefas e lembra o que sugeriu e o que deu certo. Tudo pensado para um usuário com TDAH e depressão.

> Requisito transversal: [`AGENTS.md` § Acessibilidade cognitiva](../../AGENTS.md). Medições e decisões detalhadas: [`plan.md`](plan.md) (anexo).

## User Scenarios & Testing *(mandatory)*

### User Story 1 — Receber um plano do dia que cabe em mim (Priority: P1)

Quero abrir o aviso da manhã e ver no máximo 3 coisas para hoje, já encaixadas no meu tempo, sem lista de culpa.

**Why this priority** — É a entrega central: transforma o aviso em organização.

**Independent Test** — Rodar o digest com dados reais (245 tarefas abertas, expediente 10h–19h, almoço 12h–14h) e conferir o plano.

**Acceptance Scenarios**

1. Em dia útil, tarefas de trabalho ficam dentro do expediente e fora do almoço; tarefas pessoais ficam nas janelas livres. Em fim de semana, folga ou exceção de agenda, só pessoais.
2. O plano tem no máximo 3 prioridades **no dia todo**, 1 ou 2 rápidas, e uma linha dizendo o que ficou de fora e por quê.
3. Atrasadas nunca aparecem como lista vermelha: o digest só **propõe** reagendar em lote, e nada muda sem a minha resposta ("só a 1 e 3").
4. Em dia sem nenhuma tarefa, o digest ainda manda a agenda e os aniversários, em vez de ficar calado.
5. Respeita o local (@casa, @escritório, @celular) quando a tarefa tiver um.

### User Story 2 — Ele lembra o que sugeriu e o que aconteceu (Priority: P1)

Quero que o digest saiba que sugeriu "ir ao hospital" três vezes sem sair, e me pergunte o que trava em vez de repetir.

**Why this priority** — Sem memória, cada manhã recomeça do zero e a mesma tarefa volta sem ajuda.

**Independent Test** — Simular 3 sugestões ignoradas da mesma tarefa e ver o digest seguinte.

**Acceptance Scenarios**

1. Cada sugestão fica registrada com o motivo, a resposta (aceitou, ajustou, ignorou) e o desfecho.
2. O desfecho vem do que aconteceu na tarefa (`task_activity`), não só da resposta ao aviso.
3. Tarefa sugerida 3 vezes sem sair: ele pergunta o que trava e oferece dividir, **sem** dizer "você adiou N vezes".

### User Story 3 — Criar tarefa com esforço e GTD em poucos toques (Priority: P1)

Quero criar uma tarefa só com o título e, se quiser, marcar o esforço e a classificação ali mesmo.

**Why this priority** — Sem esses campos preenchidos o digest não tem como encaixar o dia (hoje 0 tarefas têm esforço, 0 são próxima ação, 0 contextos @).

**Independent Test** — Criar e editar uma tarefa pelo modal, pelo chat do Hermes e pelo `QuickAddBar`.

**Acceptance Scenarios**

1. Só o título é obrigatório. O bloco GTD fica sempre visível: esforço (Rápida · Média · Alta energia · ainda não sei), quem faz (eu · IA · IA e eu), classificação (próxima ação · aguardando · **delegar** · algum dia) e local (@).
2. Tarefa tem **Data inicial** e **Data fim** (calendário + hora opcional); **não** tem Duração. Evento mantém Duração.
3. "Delegar" exige "para quem?" (pessoa da Komi, só vincula com a minha confirmação); "aguardando" espera um fato ou resposta.
4. Repetir, Adiar até, Etiquetas, Pessoas, Avisar, Notas e Subtarefas ficam recolhidos, cada um com o seu toggle.
5. Tarefa de IA não conta nas 3 prioridades nem na capacidade do dia; aparece numa linha "a IA pode adiantar".

### User Story 4 — O digest sabe como eu estou (Priority: P2)

Quero que ele leia o diário de ontem e ajuste a carga, sem me citar.

**Acceptance Scenarios**

1. Cansado ou mal → dia de baixa energia (só rápidas, no máximo 2, sem reagendar em massa). Bem → pode entrar 1 de alta energia. Sem diário → plano neutro, sem perguntar.
2. O texto que escrevi pesa mais que as emoções registradas; o conselho de ontem entra como pano de fundo.
3. Nunca cita o texto do diário nem o "não dito".

### User Story 5 — O Conselho do dia é gentil e escrito pelo Hermes (Priority: P2)

Quero apertar o botão e receber um conselho curto, honesto e sem cobrança, com o tom da minha memória.

**Acceptance Scenarios**

1. O conselho tem 250–450 palavras e 1 a 2 passos mínimos, sem exigência nem confronto.
2. Quem escreve é o Hermes; se ele estiver fora, cai no caminho antigo (já suavizado).
3. O conselho pode gravar 1 ou 2 memórias duráveis, só quando eu aciono o botão, avisando "Guardei: …"; nunca texto cru de emoção nem do "não dito".

### Edge Cases

- Usuário sem diário nem emoções ontem · tarefa sem esforço, sem @ ou sem lista · feriado/folga/modo férias · Hermes fora do ar no horário do digest · resposta ao digest que não corresponde a nenhum número · tarefa de IA já em andamento · mudança em massa que precisa ser desfeita.

## Requirements *(mandatory)*

### Functional Requirements

- **FR-001**: O digest MUST entregar no máximo 3 prioridades por dia e MUST ter modo "dia de baixa energia".
- **FR-002**: O plano MUST respeitar expediente, almoço e exceções de agenda lidos da Kaguya (`get_schedule_prefs`), separando trabalho de tempo livre.
- **FR-003**: O digest MUST só **propor** mudanças; aplicar exige resposta do usuário e MUST ser desfazível (`undo_bulk_update`).
- **FR-004**: O sistema MUST guardar cada sugestão com motivo, resposta e desfecho (tabela `kaguya_digest_itens`) e resumir o histórico por tarefa com poucos tokens.
- **FR-005**: O sistema MUST ter os campos `effort` (1–3, nulo = não avaliado) e `executor` (`me`/`ai`/`ai_me`) em `tasks`, e `deadline_time` (informativo) para a Data fim.
- **FR-006**: O modal de criar e editar tarefa MUST seguir o layout decidido e MUST NOT ter Duração para `type='task'`.
- **FR-007**: A classificação GTD MUST incluir "Delegar" (grava `waiting` + `waiting_person_id` + `waiting_since`).
- **FR-008**: O Hermes MUST classificar as tarefas abertas em lote (status GTD, esforço, quem faz, @), com aprovação do usuário.
- **FR-009**: O digest MUST ler o diário de ontem (texto das bullets e emoções) e o conselho de ontem, e MUST NOT citá-los.
- **FR-010**: O digest MUST mandar agenda e aniversários em dia sem tarefas (hoje `salvar_digest_dia` recusa lista vazia).
- **FR-011**: O Conselho do dia MUST poder ser gerado pelo Hermes com reserva no caminho atual, e MUST poder gravar no máximo 2 memórias por conselho, com guardas.
- **FR-012**: O sistema MUST NOT usar o foco/Pomodoro, sequências (streaks), culpa, ironia nem "você adiou N vezes" em nenhum texto.
- **FR-013**: Dado de saúde (TDAH, depressão) MUST ficar só dentro da Makima, nunca em serviço externo.
- **FR-014**: O custo do digest MUST ficar em ~5–7 mil tokens de entrada por dia: o código calcula (janelas, capacidade, candidatos) e o modelo só decide e escreve.

### Key Entities

- **Tarefa (`tasks`)**: ganha `effort`, `executor`, `deadline_time`; `gtd_status`, `context_id` e os campos de espera já existem.
- **Item do digest (`kaguya_digest_itens`)**: sugestão, motivo, resposta, desfecho, data, tarefa.
- **Janela do dia**: bloco de trabalho ou livre, já descontando agenda e almoço (calculado, não guardado).
- **Contexto @**: casa, escritório, celular (hoje nenhum cadastrado).

## Success Criteria *(mandatory)*

- **SC-001**: Em 7 dias lado a lado, o digest novo escolhe tarefas que cabem na agenda real em ≥ 90% dos dias (nenhuma de trabalho fora do expediente).
- **SC-002**: Nunca mais de 3 prioridades; nenhum texto do digest contém cobrança, contagem de adiamentos ou sequência (verificado por teste de texto).
- **SC-003**: Pelo menos 80% das 243 tarefas abertas com esforço, status GTD e quem faz depois do preenchimento em lote, e o usuário corrige o resto em um toque.
- **SC-004**: Dia sem tarefas ainda envia o aviso (0 silêncios em 14 dias).
- **SC-005**: O digest usa ≤ 7 mil tokens de entrada em dia típico.
- **SC-006**: Registrar uma tarefa leva no máximo 2 passos.

## Assumptions & Open Questions

- Foco/Pomodoro fica **fora de cena** por decisão do usuário (o código não é apagado).
- Metas só como direção leve (hoje 0 metas); o método principal são os experimentos (Tiny Experiments).
- A hora da Data fim é só informativa; se o usuário quis dizer "Data fim sem hora", não se cria `deadline_time` (**confirmar ao implementar**).
- `reference` como valor de `gtd_status` é opcional; preferência é mandar referência ao Caderno da Kurisu.
- O chute automático do Hermes na criação por chat só liga depois de medido o acerto na Fase 0.
- **Aberto:** a frase do usuário sobre o que metas e experimentos significam para ele, para entrar na memória do Hermes.

## Out of Scope (primeira versão)

Telas novas além do modal de tarefa · aplicar mudanças sem aprovação · evoluir hábitos, metas e foco · revisão da spec 084 (nutrição, tarefa à parte) · reescrever a revisão semanal e a análise emocional (ainda duras, na tarefa #985) · skills do claude.ai.
