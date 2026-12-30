# Implementation Plan: Visão Cartões no Calendário da Kaguya

**Branch**: `109-kaguya-calendario-cartoes` | **Date**: 2026-12-29 | **Spec**: [spec.md](spec.md)

**Input**: `specs/109-kaguya-calendario-cartoes/spec.md`

## Summary

Acrescentar **Cartões** como quarta visão da tela de Calendário. Ela usa os dados que a tela já carrega, os mesmos Filtros e o mesmo detalhe do item. O código novo fica em arquivos próprios; a tela atual só ganha a ligação com eles.

No servidor entram duas mudanças pequenas: uma **ação** que muda a tarefa de dia levando junto o bloco de horário, porque hoje ele fica para trás ([R1](research.md)), e os **responsáveis** na consulta do calendário, que hoje não vêm ([R4](research.md)).

## Technical Context

**Language/Version**: TypeScript 5.8 com React 19; Python 3.12

**Primary Dependencies**: as que já existem (Design System Makima, FastAPI, psycopg2). Nenhuma nova

**Storage**: PostgreSQL, sem tabela nem coluna nova. Ajustes da visão no navegador, como as outras preferências da Kaguya

**Testing**: Vitest e pytest, pelo `./scripts/makima-check affected`

**Target Platform**: navegador no computador e no celular; app Android pelo mesmo site

**Project Type**: aplicação web (servidor e tela)

**Performance Goals**: trocar entre Mês e Cartões sem nova consulta; o cartão muda de dia na hora, antes da resposta do servidor

**Constraints**: Dia, Semana e Mês sem nenhuma mudança (FR-002); título com 15 px ou mais (FR-010); nada rola para o lado em 360 px

**Scale/Scope**: uma visão nova, uma ação e um campo a mais no servidor, cerca de 8 testes

## Constitution Check

| Princípio | Situação |
|---|---|
| I. Especialização dos agentes | OK. Tudo fica dentro da Kaguya |
| II. Lote e agente (Hybrid Batch + Agentic) | Não se aplica. Nenhum job nem conversa nova |
| III. Agentes autocontidos | OK. A regra de mover mora em `agents/kaguya/`; a tela só chama |
| IV. Português primeiro | OK. Textos e erros em português simples |
| V. Pegada mínima | OK. Sem tabela, dependência ou ferramenta nova |

**Regras do projeto**: Desfazer em toda gravação (R2); horário de São Paulo (R1); no máximo 3 cartões por dia no início e nenhuma cobrança; nenhum dado novo sai da Makima.

**Conferido de novo depois do desenho técnico**: continua OK, sem exceção a justificar.

## Decisões

| # | Decisão | Por quê |
|---|---|---|
| D1 | Ação nova `move_to_day` na edição em massa que já existe | Muda data e bloco de uma vez só, e já devolve o Desfazer. Fazer em duas chamadas pode parar no meio |
| D2 | O Mês continua usando a gravação de hoje | O pedido é não mexer nele. O defeito dele vira assunto separado (Riscos) |
| D3 | Cartões busca as mesmas 6 semanas do Mês e mostra só as necessárias | Mesmos itens nas duas visões, sem consulta extra ao trocar |
| D4 | A lateral de calendários começa fechada em Cartões, com um botão **Calendários** | Com ela aberta, cada dia fica estreito demais para ler. O desenho aprovado também não tem lateral |
| D5 | Ajustes guardados numa chave só desta visão | Mexer neles não afeta as outras telas |
| D6 | "Mudar dia" entra por uma propriedade opcional do menu do item | Sem ela, o menu das outras visões fica igual |
| D7 | O cartão vai para o dia novo na hora e volta se a gravação falhar | A sincronização com o Google pode deixar a resposta lenta |
| D8 | Estilo em arquivo próprio, com os tokens do Design System | O estilo do calendário atual está em `legacy.css`, que não será tocado |
| D9 | Depois de criar, conferir se a tarefa aparece no dia. Se o espaço, o filtro ou uma data escrita no texto a levar para outro lugar, o aviso diz onde ela ficou | Sem isso, a tarefa parece ter sumido |

## Project Structure

### Documentation (this feature)

```text
specs/109-kaguya-calendario-cartoes/
├── spec.md
├── plan.md                 # este arquivo
├── research.md             # dúvidas técnicas e respostas
├── data-model.md           # cartão, ajustes e regras
├── contracts/mover-dia.md  # a ação nova do servidor
├── quickstart.md           # como conferir pronto
└── checklists/requirements.md
```

### Source Code (repository root)

```text
agents/kaguya/tools_bulk.py            # muda: ação move_to_day e campos do Desfazer
agents/kaguya/tools_calendar.py        # muda: responsáveis em cada tarefa
tests/agents/test_kaguya_bulk.py       # muda: mover com bloco e desfazer

webapp/frontend/src/pages/kaguya/
├── screens/Calendar.tsx               # muda: quarta opção e ligação com a visão nova
├── components/EventPopover.tsx        # muda: itens extras opcionais no menu
├── components/cards/                  # novo
│   ├── CardsView.tsx                  # abas, ajustes e estados da tela
│   ├── CardsMonth.tsx                 # mês em cartões (computador)
│   ├── CardsPhone.tsx                 # pontinhos e lista do dia (celular)
│   ├── CardsLists.tsx                 # abas Sem data e Todas
│   ├── EventCard.tsx                  # o cartão
│   ├── CardsProps.tsx                 # menu Propriedades
│   └── cards.css
├── lib/cards.ts                       # novo: regras puras (semanas, ordem, cor, limite)
├── lib/cards.test.ts                  # novo
├── lib/actions.ts                     # muda: moveToDay
├── types.ts                           # muda: nome da ação nova
└── screens/Calendar.test.tsx          # muda: abrir Cartões, mover e desfazer
```

**Structure Decision**: as regras ficam em `lib/cards.ts`, sem tela, para serem testadas sozinhas. `Calendar.tsx` continua dona da busca dos dados, e a visão nova recebe tudo pronto.

## Entregas

| # | Conteúdo | Histórias | O que já dá para usar |
|---|---|---|---|
| 1 | Mês em cartões, só leitura e detalhe | US1 | Ler o mês |
| 2 | Ação no servidor; mover, criar e concluir com Desfazer | US2 | Reorganizar o mês |
| 3 | Celular | US5 | Usar no telefone |
| 4 | Sem data, Todas e Propriedades, com os responsáveis na consulta | US3, US4 | A visão completa |

O celular vem antes das abas porque, sem ele, a opção apareceria quebrada no telefone. Nada é publicado antes da entrega 3.

## Testes

Um por regra, só do que dói se quebrar:

1. Mover tarefa com bloco leva o bloco, e desfazer devolve tudo igual (banco).
2. Mover é recusado se a tarefa mudou em outro lugar ou se passar do prazo (banco).
3. Mês com 4, 5 e 6 semanas.
4. Ordem do dia: sem horário primeiro, depois por horário.
5. Fim de semana escondido conta o que escondeu.
6. Ajuste guardado inválido volta ao padrão.
7. Soltar em outro dia grava e oferece Desfazer; no mesmo dia não grava.
8. Criar no dia oferece Desfazer.

Os testes que já existem para Dia, Semana e Mês precisam passar **sem alteração**. É a prova do FR-002.

## Riscos

| Risco | Cuidado |
|---|---|
| Mexer sem querer em Dia, Semana ou Mês | Testes atuais intocados e fotos de antes e depois das três visões |
| Título não caber numa janela de 1.280 px | Lateral fechada (D4) e medição do SC-001 com um mês real |
| Quatro opções apertadas no seletor em 360 px | Conferir na entrega 1; se faltar espaço, o seletor quebra para uma linha própria |
| Tela nova no ar antes do servidor novo | Publicar os dois juntos |
| No Mês atual, arrastar tarefa com bloco muda a data, mas o bloco fica no dia antigo | Fora desta spec. Oferecer a correção ao Gustavo; a ação D1 já resolveria |

## Complexity Tracking

Nada a justificar.
