# Contrato: Captura de fora do app

Tudo exige `require_user`. Erros em português.

## Caixa de entrada (`/api/inbox`)

| Rota | Entrada e resposta |
|---|---|
| `GET /?status=open&before=` | `{ items, has_more }`. Item privado vem com `private: true` e título "Item protegido" |
| `POST /` | Com `Idempotency-Key`: `{ kind, title?, url?, body?, attachment_id?, source, private, project_id? }`. `201`, ou `200 { existing }` se já existe |
| `PATCH /{id}` | `{ title?, project_id?, private? }` → inclui `previous` |
| `POST /{id}/send` | `{ to: "note" \| "task" \| "book" \| "movie" \| "series" \| "anime" \| "game" \| "place" \| "expense" \| "card" \| "meal", fields }` → `{ ref, href }` |
| `POST /{id}/archive` · `/delete` · `/undo` | `undo` volta o último passo. `409 { current }` se o destino mudou |

Item privado aceita só `note` (pasta Privado) e `meal`. Outros destinos respondem `400`.

## Sugestão de destino

`POST /api/inbox/suggest` `{ kind, url?, text? }` → `{ to, label, alternatives (até 2), existing? }`. Só regras. Não grava nem visita o link.

## Leituras

| Rota | Resposta |
|---|---|
| `POST /api/finances/receipt/parse` `{ text }` | `{ store, amount, date, sure: {...}, similar? }`. Não grava |
| `GET /api/books/by-isbn/{isbn}` | `{ owned?, found? }` |
| `POST /api/hub/capture/parse` (ampliada) | Campo novo `items` com até 5 pedidos. `rest` continua para o app antigo |

O recibo é confirmado pelo `POST /api/hub/capture/commit` atual.

## Fotos

| Rota | Muda |
|---|---|
| `POST /api/chat/stream` | Aceita `images: [attachment_id]` (até 10), se a API do Hermes aceitar imagem |
| `POST /api/nutrition/meals/photo` (nova) | Guarda a foto sem ler. `analyze-photo` continua para a leitura pedida |

As demais fotos usam os envios que cada agente já tem. Exportar não cria rota: usa o que a tela já recebeu ou os downloads atuais.

## Pontes do app

| Plugin | Métodos |
|---|---|
| `ShareIntent` (muda) | `pending()` → `[{ name, mime, size, text?, file? }]`, `discard({ file })` |
| `Scanner` (novo) | `available()`, `barcode()`, `document({ maxPages })`, `text({ file })` |
| `VoiceInput` (muda) | `support()` → `local`, `download`, `cloud` ou `none`; `start({ allowCloud })`, `stop()`, `cancel()`. `listen()` fica para compatibilidade |
| `Files` (novo) | `pickImages({ max })`, `saveImage({ file })`, `saveFile({ file, name, mime })`, `share({ files })`, `print({ title })`, `remove({ id })` só do que a Makima salvou |
| `Speaker` (novo) | `speak({ text })`, `stop()` |
