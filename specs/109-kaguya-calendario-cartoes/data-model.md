# Dados: Visão Cartões

Nenhuma tabela ou coluna nova.

## Cartão (montado na tela, não é gravado)

| Campo | Origem |
|---|---|
| evento | `CalEvent` já existente: título, dia, horário, origem, concluída, prevista |
| tarefa | `Task` que gerou o evento; vazia em itens do Google e de outros agentes |
| lista | `project_name` da tarefa ou, sem tarefa, o nome do calendário |
| cor | conforme o ajuste `color` |
| pode mover | só tarefa da Kaguya que não seja ocorrência prevista |

**Ordem no dia**: sem horário primeiro, depois por horário. Empate mantém a ordem recebida.

**Cor**: `origin` usa a cor do calendário. `list` usa a cor da lista e, se faltar, a da origem. `none` usa cartão neutro. Concluída fica sempre sem cor.

## Ajustes da visão

Guardados no aparelho em `ds:prefs:kaguya-cartoes`.

| Campo | Valores | Inicial |
|---|---|---|
| `fields` | `time`, `list`, `person`, `tag` | `time`, `list` |
| `showDone` | sim ou não | sim |
| `showWeekends` | sim ou não | sim |
| `perDay` | `3`, `5` ou `all` | `3` |
| `color` | `origin`, `list` ou `none` | `origin` |

Valor desconhecido volta ao inicial, sem erro na tela. A aba aberta não é guardada: a visão sempre abre em Calendário.

A visão escolhida continua em `kaguya-next:calendar-view`, que passa a aceitar `cards`.

## Mudança de dia

| Situação da tarefa | O que muda |
|---|---|
| Só com data | `due_date` |
| Data e hora | `due_date`; a hora fica |
| Com bloco | `due_date` e o bloco vão para o dia novo, com a mesma hora e duração |
| Sem data | ganha `due_date`; se estava em "algum dia", sai dele |
| Com data fim antes do dia novo | recusada, nada muda |
