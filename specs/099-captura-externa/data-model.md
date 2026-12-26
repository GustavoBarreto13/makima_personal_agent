# Modelo de dados: Captura de fora do app

## `inbox_items` (nova, em `webapp/backend/schema_pg.sql`)

| Coluna | Tipo | Regra |
|---|---|---|
| `id` | TEXT, PK | Igual ao `Idempotency-Key` do aparelho |
| `email` | TEXT | Dono. Toda leitura filtra por ele |
| `kind` | TEXT | `link`, `text`, `pdf`, `image`, `bank` |
| `title` | TEXT | Editável. Vazio é aceito |
| `url`, `body` | TEXT, nulos | Um dos dois, ou anexo |
| `attachment_id` | TEXT, nulo | Referência a `kurisu_attachments` |
| `source` | TEXT | Domínio ou app de origem |
| `fingerprint` | TEXT | Link normalizado ou sha256, para repetidos |
| `private` | BOOLEAN | Saúde |
| `project_id` | BIGINT, nulo | Projeto da Kaguya, opcional |
| `status` | TEXT | `open`, `sent`, `archived`, `deleted` |
| `sent_to`, `sent_ref` | TEXT, nulos | Agente e item criado |
| `created_at`, `changed_at` | TIMESTAMPTZ | |

Índices: `(email, status, created_at DESC)` e único `(email, fingerprint)` enquanto `open`.

```text
open ──encaminhar──▶ sent ──desfazer──▶ open
  ├──arquivar──▶ archived ──desfazer──▶ open
  └──apagar──▶ deleted (some de vez em 30 dias) ──desfazer──▶ open
```

Desfazer um encaminhamento desfaz também o item criado no agente. Se ele mudou depois, responde conflito.
`private` nunca entra em busca, Chat, Hoje, widget ou aviso.

## No aparelho

| Onde | Conteúdo | Quando some |
|---|---|---|
| `cache/incoming/` | Cópia do que chegou, antes da decisão | Ao decidir, cancelar ou em 24 h |
| `files/outbox/` | Arquivo guardado sem internet | Após confirmação do servidor ou saída da conta |
| `cache/outgoing/` | Arquivo pronto para compartilhar | Em 24 h |
| `files/exports.json` | Endereço do que foi salvo, para o Desfazer | Em 24 h |
| `ds:prefs:photos` | Se já aceitou mandar foto ao Chat e à leitura de refeição | Preferência do aparelho |
| `ds:prefs:voice` | Autorização da voz do Google e leitura em voz alta | Preferência do aparelho |

## Pedido lido (memória, não gravado)

`kind`, `fields`, `sure` (por campo), `selected`, `key` (chave própria de envio), `state` (`waiting`, `saved`, `failed`).
