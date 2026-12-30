# Contrato: mudar uma tarefa de dia

Ação nova numa rota que já existe. Nenhuma rota nova.

## Pedido

`POST /api/tasks/bulk`

```json
{ "task_ids": [123], "action": "move_to_day", "value": { "day": "2026-12-30", "from": "2026-12-29" } }
```

- `day`: dia de destino, obrigatório, no formato `AAAA-MM-DD`.
- `from`: dia em que o cartão estava; `null` se não tinha data. Se vier e não bater com o dia atual da tarefa, a ação é recusada. Se não vier, não há conferência.

O "dia atual" é o dia do bloco em São Paulo ou, sem bloco, `due_date`.

## Resposta

```json
{ "status": "ok", "affected": 1, "undo": { "kind": "restore_fields", "rows": [] } }
```

O `undo` guarda `due_date`, `start_at`, `end_at`, `gtd_status` e `due_reminder_sent_at`. Ele volta inteiro para `POST /api/tasks/bulk/undo`, que não muda de formato.

## Recusas (nada é gravado)

| Caso | Mensagem |
|---|---|
| Data ausente ou inválida | "Informe o dia." |
| A tarefa mudou em outro lugar | "Essa tarefa mudou em outro lugar. Confira o dia dela." |
| Destino depois da data fim | "O prazo não pode ser antes da data." |

## Regras

- Tudo numa transação: ou muda data e bloco, ou não muda nada.
- Registra `rescheduled` no histórico da tarefa e rearma o lembrete, como a mudança de data atual.
- `bulk_update_tasks` também é usada pelo chat. Ele passa a aceitar esta ação, mas não ganha ferramenta nova.
