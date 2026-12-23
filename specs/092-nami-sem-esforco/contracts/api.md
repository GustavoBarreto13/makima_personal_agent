# Contrato de API: primeira entrega

Rotas em `/api/finances`, com login, salvo o hook e o push. Dinheiro em reais (número), datas `AAAA-MM-DD`, instantes ISO com fuso.
Erro: `{"detail": "texto pronto para mostrar"}`.

## Pendência (`InboxItem`)

```json
{
  "id": "uuid", "kind": "gasto|entrada|estorno|nao_entendi", "source": "banco",
  "valor": 8.5, "merchant": "Padaria Pão Quente",
  "forma": "credito|debito|pix|boleto|null", "installments": 1,
  "occurred_at": "2026-12-23T08:12:00-03:00", "data": "2026-12-23",
  "categoria": "Comer Fora", "categoria_origem": "regra|parecido|lista|nenhuma",
  "account_id": null, "card_id": "uuid", "origem_nome": "Nubank",
  "maybe_duplicate_of": {"kind": "transaction|inbox", "id": "…", "name": "padaria", "valor": 8.5, "data": "2026-12-23"},
  "raw_text": "só em nao_entendi; null nos demais",
  "status": "pending|accepted|ignored", "transaction_id": null
}
```

`valor`, `merchant`, `forma`, `card_id` e `maybe_duplicate_of` podem ser `null`.

## Pendências

| Rota | Corpo | Resposta |
|---|---|---|
| `GET /inbox?limit=3` | | `{items, total, total_valor}`; mais antigas primeiro; `total_valor` é o que está descontado do "livre" |
| `PATCH /inbox/{id}` | qualquer de `categoria, valor, merchant, kind, account_id, card_id, data` | `{item}`; 409 se já resolvida |
| `POST /inbox/accept` | `{ids: [], force_ids: []}` | `{accepted: [{id, transaction_id}], needs_confirmation: [InboxItem], failed: [{id, message}], undo_ids: []}` |
| `POST /inbox/ignore` | `{ids: []}` | `{ignored: [id], undo_ids: []}` |
| `POST /inbox/restore` | `{ids: []}` | `{restored: [InboxItem]}` |

- `accept` não lança item com possível duplicado; ele volta em `needs_confirmation`. "É outro gasto" repete com o id em `force_ids`. "É o mesmo" chama `ignore`.
- `accept` de `nao_entendi` sem valor ou sem `kind` válido volta em `failed`.
- `accept`, `ignore` e `restore` são idempotentes. No máximo 50 ids.
- Aceitar aprende a regra da loja. `restore` a devolve ao que era.

`GET /categories/top?limit=6` → `{items: ["Comer Fora", …]}`: as mais usadas nos últimos 90 dias, completadas com uma lista padrão.

## Plano do mês (`GET /plan`, campos novos)

`inbox_pendente` (número já descontado de `livre`), `inbox_count`, `base` (`"mes"` ou `"estimativa"`), `tracking_since` (ou `null`), `needs_setup` (sem renda e sem conta fixa ativas, e o assistente não foi pulado), `loans_fora_do_livre` (true se há empréstimo ativo; aviso da FR-075).
Na `barra`, o pendente entra em `a_sair`.

## Começo

- `GET /setup` → `{needs_setup, tracking_since, contas_sugeridas: [{key, name, categoria, icon}]}`
- `POST /setup` → `{undo_token, tracking_since}`; corpo:
  `{renda: {valor, dia} | null, saldo: number | null, contas: [{name, categoria, valor, dia, aproximado}], cartoes: [{name, last4, due_day}]}`
- `POST /setup/skip` → `{undo_token}`: não mostra o assistente de novo.
- `POST /setup/restart` → `{undo_token, tracking_since}`: "Recomeçar de hoje".
- `POST /setup/undo` `{undo_token}` → `{status: "ok"}`; 409 se algo criado ali já foi usado num lançamento, com texto claro.

## Pagar com Desfazer

`POST /subscriptions/{id}/pay` passa a devolver `transaction_id` (se ainda não devolve).
`POST /subscriptions/{id}/pay/undo` `{transaction_id}` → apaga o lançamento e devolve o vencimento anterior. Idempotente.

## Hook (`POST /api/hooks/banco`, `X-Hook-Token`)

Corpo: `{app, titulo, texto, quando?}`. Sempre 202: `{"status": "accepted"}`, sem contar o que houve. Só `com.nu.production` é lido; outro app é ignorado.
Sem banco disponível: 503, para o celular poder tentar de novo.

## Push

Dados: `kind="nami_inbox"`, `inbox_id`, `token`, `actions="nami_accept,nami_ignore"`.
`POST /api/push/action` aceita também `nami_accept`, `nami_ignore` e `nami_undo`. Um token de tarefa não serve para pendência, nem o contrário. Resposta das ações da Nami: `{status, message, undo: bool}`. Possível duplicado: 409 "Parece repetido. Toque para abrir."
