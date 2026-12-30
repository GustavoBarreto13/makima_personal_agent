# Pesquisa: Visão Cartões

Lido no código em 2026-12-29. Nada foi executado.

## R1. Mudar a data move o bloco de horário?

**Não.** Tanto `update_task` quanto a ação em massa `set_due_date` gravam só `due_date`; nenhuma toca em `start_at` e `end_at`. Como a tela posiciona a tarefa pelo dia do bloco (`taskToEvent`), uma tarefa com bloco movida assim continuaria aparecendo no dia antigo.

- **Decisão**: criar a ação em massa `move_to_day`, que muda data e bloco na mesma transação, mantendo a hora de São Paulo e a duração.
- **Alternativas**: duas chamadas da tela (`updateTask` e `setTimeBlock`), como a grade da Semana faz. Descartada: se a segunda falhar, a tarefa fica pela metade. Mudar `set_due_date` também foi descartado, porque outras telas dependem dela.

## R2. O Desfazer devolve tudo?

O Desfazer da edição em massa restaura só os campos de uma lista permitida (`_RESTORABLE`), que hoje não tem `start_at`, `end_at` nem `due_reminder_sent_at`.

- **Decisão**: acrescentar os três. O último evita que um lembrete já enviado seja enviado de novo depois do Desfazer.
- **Observação**: `update_task` também tira a tarefa de "algum dia" ao ganhar data. `move_to_day` faz o mesmo e guarda `gtd_status` para o Desfazer.

## R3. E se a tarefa mudou em outro lugar?

A edição em massa não confere isso.

- **Decisão**: a tela informa o dia em que o cartão estava. Se a tarefa já não estiver nele, o servidor recusa com uma frase curta, e a tela recarrega.
- **Limite aceito**: o Desfazer segue o padrão do app e regrava os valores anteriores, sem essa conferência.

## R4. De onde vêm lista, pessoa e etiqueta?

`CalEvent` não tem esses campos, mas a `Task` que o gera tem (`project_name`, `assignees`, `tags`).

- **Decisão**: montar o cartão com o evento e a tarefa de origem, sem mudar `CalEvent`, que as outras visões usam.
- **Falta**: `list_tasks_in_range`, que alimenta o calendário, anexa etiquetas, mas não chama `_attach_assignees`. Sem isso, o campo "pessoa" ficaria sempre vazio. A chamada entra nessa função, e as ocorrências previstas herdam os responsáveis da série, como já fazem com as etiquetas.
- **Efeito nas outras visões**: a consulta passa a trazer um campo a mais, que Dia, Semana e Mês não mostram.

## R5. O que dá para reaproveitar nas ações?

| Ação | Reaproveita | Falta |
|---|---|---|
| Concluir e reabrir | `toggleComplete`, com confirmação de subtarefas e Desfazer | Nada |
| Criar | `createFromCapture`, com as regras de lista e de texto | O aviso atual não tem Desfazer. A visão mostra o próprio aviso, e desfazer manda a tarefa para a lixeira |
| Abrir | `EventPopover` | Nada |
| Arrastar | O arraste nativo do Mês | "Mudar dia" para toque e teclado |

Concluir sem internet entra na fila do aparelho e, hoje, não oferece Desfazer. A visão herda esse comportamento.

## R6. Falha do Google ou de outro agente

A tela já troca essas falhas por lista vazia, e as tarefas continuam aparecendo. Atende à spec sem mudança.

## R7. Horário no cartão

- **Decisão**: usar `timeToMin` e `minToLabel`, que convertem para a hora local, em vez de cortar o texto do horário.
