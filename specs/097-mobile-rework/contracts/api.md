# Contrato da API

Todas em `/api/hub`, com `require_user`. Erros em português. As rotas atuais continuam aceitando os clientes antigos: só há campos novos.

## Registro rápido

### `POST /capture/parse` (existente, ampliada)

Entrada: `{ "text": string }`. Não grava nada.

| Campo novo na resposta | Significado |
|---|---|
| `kind` | `task`, `expense`, `income`, `note`, `open` ou `chat` |
| `choices` | Até 3 opções quando há dúvida: `[{ "kind", "label", "href"? }]`. Vazio se não há |
| `missing` | Campos obrigatórios que faltam, ex.: `["valor"]` |
| `fields.account_id`, `fields.card_id` | Conta ou cartão reconhecido no texto ou no histórico |
| `options.accounts` | Contas e cartões para o seletor |

- `open`: ação de outro agente. `choices` traz os destinos com `?registrar=1`.
- `chat`: pedido livre. O aparelho só envia ao Chat com toque explícito.
- Assunto de saúde sem pedido de tarefa: `kind: "open"`, com a Maomao em `choices`. Nunca `chat`.

### `POST /capture/commit` (existente, ampliada)

Cabeçalho `Idempotency-Key`. Entrada: `{ "kind", "fields", "person_ids" }`, agora com `kind: "note"` (`title`?, `body`) e conta ou cartão em despesa e receita.
Resposta `201`: a atual mais `capture_id` e `href` do item.

### `GET /capture/history?limit=20&before=<created_at>`

`{ "items": [{ "id", "kind", "agent", "summary", "status", "created_at", "href", "editable" }], "has_more" }`

### `GET /capture/{id}`

O mesmo item, ou `404`. Serve para conferir uma resposta perdida.

### `PATCH /capture/{id}`

Entrada: `{ "fields", "force"?: bool }`. Só `task`, `expense` e `income`; nota responde `400` e abre pelo `href`.
Resposta: item atualizado e `previous` (campos anteriores), que o Desfazer da edição reenvia.

### `POST /capture/{id}/undo` e `POST /capture/{id}/redo`

Entrada: `{ "force"?: bool }`.

| Resposta | Quando |
|---|---|
| `200 { "status": "ok", "found": true }` | Feito, ou já estava feito |
| `200 { "status": "ok", "found": false }` | Id desconhecido (cancelado antes de chegar ao servidor) |
| `409 { "detail", "current", "saved" }` | O item mudou depois. Reenviar com `force` após a revisão |

`POST /capture/undo` (antiga) continua para aplicativos já instalados.

## Busca

### `GET /search?q=&agent=&kind=&since=&limit=` (existente, ampliada)

`agent` e `kind` aceitam vários valores separados por vírgula. `since` é `AAAA-MM-DD`. `limit` é por grupo, de 1 a 20 (padrão 5).
Cada resultado ganha `kind`, `ref_id`, `context`, `date` e `pinnable` (se dá para fixar). `private: true` diz que o texto parece de saúde e não deve ficar nas recentes. A resposta segue com `errors`, os grupos que falharam. Nunca há grupo de diário ou saúde, nem em `errors`.

## Fixados

| Rota | Efeito |
|---|---|
| `GET /pins` | `[{ "id", "kind", "ref_id", "agent", "label", "icon", "href", "missing" }]` |
| `POST /pins` | `{ "kind", "ref_id" }`. Repetir devolve o mesmo |
| `DELETE /pins/{id}` | Remove, com volta |
| `POST /pins/{id}/restore` | Desfaz a remoção, na mesma posição |
| `PUT /pins/order` | `{ "ids": [..] }` |

## Hoje

### `GET /today` (existente, ampliada)

| Campo novo | Conteúdo |
|---|---|
| `first_steps` | Até 3 candidatos: `{ "task_id", "title", "first_step", "minutes", "reason", "href" }` |
| `priorities` | Até 3 tarefas, contando a primeira de `first_steps` |
| `more_count` | Quantas ficaram recolhidas |
| `more`, `more_count` | Até 10 das tarefas recolhidas e quantas são ao todo |
| `resume[].action` | `{ "type": "episode" \| "pages" \| "open" \| "focus", "label", "payload" }` |

Parâmetro `light=1` para "dia leve". Continuar inclui foco ativo e viagem em curso, com até 6 itens.
