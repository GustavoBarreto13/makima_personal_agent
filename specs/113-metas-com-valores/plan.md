# Implementation Plan: Metas que combinam com os meus valores

**Branch**: `113-metas-com-valores` | **Date**: 2027-01-01 | **Spec**: [spec.md](spec.md)

## Summary

A tela de meta vira uma página onde o Gustavo escreve e vê, ao lado, o que está claro e o que falta. A conferência SMART são regras fixas que rodam no próprio aparelho, sem IA e sem rede. Os valores vêm da Violet só para leitura. A IA entra em três botões (comparar com o valor, pedir ideias, ler o experimento), sempre a pedido e nunca com dado de saúde. A semana ruim e os registros da meta ganham duas tabelas pequenas. O fim do experimento ganha um motor puro de análise e um Desfazer de verdade.

## Technical Context

**Language/Version**: Python 3.12 · TypeScript com React 19

**Primary Dependencies**: nenhuma nova. FastAPI, psycopg2, `google-genai` (já usado pela Violet), Design System da Makima

**Storage**: PostgreSQL. 3 tabelas novas e colunas novas em `goals` e `tiny_experiments` ([data-model.md](data-model.md))

**Testing**: pytest (motores puros e banco), Vitest (regras da conferência). Teto de 26 testes novos

**Target Platform**: web no computador (até 2.560 × 1.440), celular (< 640 px) e app Android

**Project Type**: web (backend FastAPI + frontend React), lógica em `agents/kaguya`

**Performance Goals**: conferência instantânea enquanto escreve; IA com espera visível e a tela sempre utilizável

**Constraints**: dado de saúde não sai da Makima; tudo com Desfazer; a conferência funciona sem internet

**Scale/Scope**: 1 usuário, 0 metas e 1 experimento hoje; 3 telas mudam

## Constitution Check

| Princípio | Situação |
|---|---|
| I. Especialização | OK. Lógica em `agents/kaguya`; a leitura dos valores é uma função da Violet |
| II. Lote + sob demanda | OK. Nenhum job novo |
| III. Agentes independentes | OK. Import tardio de `agents.journal.values` e `agents.kurisu.violet_ai`; se falharem, a meta funciona sem eles |
| IV. Português primeiro | OK |
| V. Mínimo necessário | OK. Nenhuma dependência nova |

O texto da constituição cita outro modelo de IA. Vale o que o repositório usa hoje (`VIOLET_MODEL`), como nas specs recentes.

**Depois do desenho**: conferido de novo, sem violação.

## Decisões

Motivos e alternativas em [research.md](research.md).

| # | Decisão |
|---|---|
| D1 | A conferência SMART é um motor puro em TypeScript, sem IA e sem rede |
| D2 | Na dúvida, o ponto fica "claro". A Kaguya só pergunta quando reconhece a falta |
| D3 | O prazo de 90 dias aparece como sugestão e só fica "claro" quando ele toca em "Pode ser" ou muda a data |
| D4 | O texto dos valores vem por uma rota própria. Nunca vai dentro da meta nem para a cópia offline |
| D5 | Uma só porta para a IA (`goal_ai.py`), que recusa saúde no servidor |
| D6 | A resposta da IA tem formato fechado: não existe campo para "meta reescrita", e citação que não bate com o texto é descartada |
| D7 | Registro da meta é por dia. Fazer o completo no mesmo dia vale mais que o mínimo |
| D8 | "Semana cuidada" é calculada na leitura, nunca gravada |
| D9 | Excluir meta passa a ser lixeira (`deleted_at`), para o Desfazer trazer tudo de volta |
| D10 | Encerrar experimento guarda uma foto do estado anterior, e reabrir usa essa foto |
| D11 | O dia do encerramento é gravado (`closed_on`). Hoje, encerrar antes do prazo muda a conta de dias com o passar do tempo |
| D12 | "Continuar" e "Mudar" mantêm a meta ativa. Só "Deixar ir" encerra |
| D13 | O Hermes e os resumos automáticos não recebem metas e experimentos de saúde |
| D14 | "Nova meta" vira página (não janela), para usar a largura do monitor e caber inteira no celular |

## Entregas

Cada uma pode ser publicada sozinha.

1. **Saúde não sai.** O bloco de valores usado pelo Conselho do Dia, pela Revisão semanal, pelo resumo da manhã e pelo Hermes hoje inclui a área de saúde. Passa a deixá-la de fora. Vem primeiro porque já acontece hoje.
2. **Meta boa e valores** (US1, US2): página nova, conferência, área de valor, "Comparar com IA", Desfazer em criar, editar e excluir.
3. **Semana ruim** (US3 e a contagem da US6): mínimo, começo de 2 minutos, "se travar", registrar, semana difícil.
4. **Fim do experimento** (US5): análise, perguntas opcionais, leitura por IA, Continuar/Mudar/Deixar ir, reabrir.
5. **Testar antes e revisão leve** (US4 e o resto da US6): ideias, rascunho de meta, pergunta do mês.

## Project Structure

### Documentation

```text
specs/113-metas-com-valores/
├── spec.md, plan.md, research.md, data-model.md, quickstart.md
├── contracts/api.md        # rotas
├── contracts/conferencia.md # regras dos cinco pontos
├── contracts/ia.md         # o que vai e o que volta da IA
└── tasks.md                # próximo passo (speckit-tasks)
```

### Source Code

```text
agents/journal/values.py                 # muda: bloco sem saúde; leitura das áreas para a meta
agents/kaguya/
├── goal_week.py                         # novo, puro: semana cuidada, total, convite de revisão
├── experiment_analysis.py               # novo, puro: o que os registros mostram
├── goal_ai.py                           # novo: a única porta para a IA
├── hermes_goals.py                      # novo: leituras para o Hermes, sem saúde
├── tools_goals.py, tools_experiments.py # mudam
├── experiment_adherence.py              # muda: para de contar no dia do encerramento
├── toolset.py, digest_hermes.py         # mudam: usam as leituras sem saúde
└── schema_tasks_pg.sql                  # muda
agents/kurisu/violet_context.py          # muda: metas sem saúde e sem "ATRASADA"
agents/maomao/bridges.py                 # muda: experimento criado por ela nasce marcado como saúde
agents/journal/references.py             # muda: ignora meta na lixeira
webapp/backend/routers/tasks.py          # muda: rotas novas
webapp/backend/offline_catalog.py        # muda: tabelas novas na versão da cópia
webapp/frontend/src/pages/kaguya/
├── lib/goalCheck.ts                     # novo, puro: os cinco pontos
├── screens/GoalEditor.tsx               # novo: escrever e conferir
├── screens/Goals.tsx, Experiments.tsx, Today.tsx # mudam
├── components/GoalWeek.tsx, GoalValue.tsx, ExperimentResult.tsx, ExperimentIdeas.tsx # novos
├── components/GoalModals.tsx            # muda: sai o modal de meta, fica o de experimento
└── api.ts, types.ts, lib/routes.ts, kaguya.css # mudam
webapp/frontend/src/pages/violet/screens/Reflect.tsx # muda: sem "atrasada" nas metas
```

## Como cada tela fica

- **Nova meta**: no computador, texto e campos à esquerda, conferência e valor à direita. No celular, uma coluna, com o texto primeiro. Ritmo, mínimo e "Para facilitar" ficam recolhidos.
- **Detalhe da meta**: "Você já fez isto N vezes", a semana, o plano, o começo de 2 minutos e os botões "Fiz hoje" e "Semana difícil". Marcos, número-alvo e itens ligados ficam recolhidos.
- **Semana passada vazia**: uma pergunta, "O que atrapalhou?", e a opção de diminuir o passo. Nenhuma contagem.
- **Quarta meta ativa**: uma frase lembra que já há 3. Não bloqueia.
- **Resultado do experimento**: o que imaginava, quantas vezes fez, a sensação por dia, algo a observar, perguntas opcionais e as três saídas.
- **Meu Dia**: no máximo uma linha de convite para ver o experimento que terminou, com "Agora não".

Diferença para o desenho aprovado: o botão diz "Fiz hoje", e não "Li hoje", porque a tela serve para qualquer meta.

## Onde cada pedido entra

| Requisitos | Onde |
|---|---|
| FR-001 a FR-003 (a meta é minha) | D2, D6; `tools_goals` grava o texto como veio |
| FR-004 a FR-008, FR-031 (conferência) | [conferencia.md](contracts/conferencia.md) |
| FR-009 a FR-013 (valores e saúde) | D4, D5, D13; [ia.md](contracts/ia.md) |
| FR-014 a FR-017, FR-032, FR-033 (semana) | `goal_week.py`, `GoalWeek.tsx` |
| FR-018, FR-019, FR-019a (ideias) | `goal_ai.py`, `ExperimentIdeas.tsx`, rascunho |
| FR-020, FR-021 (Desfazer, tela simples) | D9, D14; `previous` nas rotas |
| FR-022 a FR-030 (fim do experimento) | `experiment_analysis.py`, D10, D11, `ExperimentResult.tsx` |
| FR-034, FR-035 (revisão) | `goal_reviews`, D12 |

## Testes

Só o que dói se quebrar: regra, gravação, Desfazer e saúde.

| Onde | O que prova | Testes |
|---|---|---|
| `goalCheck.test.ts` | "melhorar a saúde" aponta 3 faltas; o exemplo da aula, nenhuma; "não fazer"; só resultado; 1 → 6 vezes; prazo sugerido | 6 |
| `test_kaguya_goal_week.py` | mínimo conta igual; semana nova não herda; convite uma vez por mês e no prazo | 4 |
| `test_kaguya_experiment_analysis.py` | números batem; poucos registros não geram padrão; diferença clara aparece com as datas; encerrar antes não muda a conta | 4 |
| `test_kaguya_goal_ai.py` | saúde nunca chama a IA; sem resposta, pergunta antes; citação inventada some; IA fora do ar não quebra | 4 |
| `test_kaguya_goals_113_db.py` | texto salvo igual; excluir e restaurar com tudo; registro e Desfazer; semana difícil só na atual e na anterior; encerrar e reabrir com a tarefa; rascunho fora dos resumos | 6 |
| `test_violet_076.py` (amplia) | o bloco de valores não leva saúde; Hermes e resumo não levam meta de saúde | 2 |

## Riscos

- **Regra de texto erra.** A lista de palavras não entende tudo. Por isso D2, e por isso nada trava o salvar.
- **Saúde escrita em outra área.** Se ele escrever algo de saúde numa meta de Lazer e pedir a IA, o texto vai. O botão diz o que será enviado, e existe a marca "É sobre saúde".
- **Tarefa de check-in.** É uma tarefa comum: vai para o Google Agenda e para o resumo da manhã. Em experimento de saúde, ela vem desligada, com uma frase explicando.
- **Banco antes do site.** O `setup_schemas` precisa rodar antes de publicar cada entrega que muda tabela.
