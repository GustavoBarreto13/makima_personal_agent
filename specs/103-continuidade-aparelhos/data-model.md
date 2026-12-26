# Modelo de dados: Continuidade

## `resume_points` (nova, `webapp/backend/schema_pg.sql`)

| Coluna | Tipo | Regra |
|---|---|---|
| `email`, `kind`, `ref_id` | TEXT | Chave. `kind`: `note`, `pdf`, `chat` |
| `position` | JSONB | `{ pos, snippet }`, `{ page, offset }` ou `{ message_id }`. Trecho de até 80 letras |
| `device_id` | TEXT, nulo | De onde veio |
| `updated_at` | TIMESTAMPTZ | Vale o mais recente |

Apagada com 60 dias. Item privado, do diário ou de saúde é recusado.

## Colunas novas

| Tabela | Coluna | Uso |
|---|---|---|
| `device_handoffs` | `kind TEXT DEFAULT 'screen'` | `screen` ou `item` |
| `device_handoffs` | `inbox_id TEXT` | Item da caixa |
| `device_handoffs` | novo valor `saved` em `status` | Guardado |
| `mobile_devices` | `accepts_items BOOLEAN DEFAULT TRUE` | Recebe conteúdo |
| `mobile_devices` | `accepts_push BOOLEAN DEFAULT TRUE` | Recebe avisos |
| `mobile_devices` | `active_at TIMESTAMPTZ` | Em uso. Só preenchida com a opção ligada |

```text
pending ──abrir──▶ accepted
   ├──guardar──▶ saved
   ├──recusar──▶ refused ──desfazer──▶ pending
   ├──quem enviou desfaz──▶ cancelled
   └──24 h──▶ item: saved │ tela: vencida
```
