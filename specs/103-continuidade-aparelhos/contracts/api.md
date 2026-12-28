# Contrato: Continuidade

Tudo exige `require_user`.

| Rota | Contrato |
|---|---|
| `GET /api/devices/resume?kind=&ref=` | `{ position, device_name, updated_at }`, ou `null` se for deste aparelho |
| `PUT /api/devices/resume` | `{ kind, ref, position }`. `204`. Item privado: `204` sem gravar |
| `POST /api/devices/handoff` | Aceita `{ to_device, inbox_id }` além do formato atual. `409` se o aparelho não recebe conteúdo |
| `POST /api/devices/handoff/{id}/save` | Guarda na caixa. As outras respostas não mudam |
| `POST /api/devices/handoff/{id}/unsave` | Desfaz o guardar |
| `PUT /api/devices/only-active` | `{ on }`. Vale para a conta toda |
| `PATCH /api/devices/{id}` | `{ name?, accepts_items?, accepts_push? }` → inclui `previous` |
| `POST /api/devices/active` | Só com a opção ligada. Sem corpo |

`GET /api/devices/handoff` passa a trazer `kind`, e `title` vazio com `private: true` quando for o caso. Cliente antigo que recebe `item` mostra só o nome e Recusar.

**Push silencioso**: `{ "kind": "handoff" }`, sem título nem conteúdo.
