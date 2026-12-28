# Contrato: Tudo sem internet

## Cópia para o aparelho (só sessão do app Android)

| Rota | Contrato |
|---|---|
| `GET /api/offline/manifest` | `{ generated_at, agents: { "<agente>": { entries: { "<endereço>": "<versão>" }, files: { "<endereço>": { version, size } } } } }`. Agente com erro vem como `{ "error": true }` e o app mantém o que tem |
| `POST /api/offline/batch` | `{ paths: [até 100] }` → `{ entries: [{ path, data }], gone: [...] }` (a versão é a do manifesto). Endereço fora do catálogo: `400` |
| `GET /api/offline/index` | Índice da busca sem internet |

A resposta de cada endereço é igual à da rota da tela. Nenhum registro do servidor grava os endereços pedidos.
Arquivos são baixados pelas rotas que já existem, com sessão.

## Rotas ampliadas

| Rota | Contrato |
|---|---|
| `GET /api/idempotency/{key}` | `{ state: "done" \| "running" \| "unknown", response? }`. Só responde à conta que usou a chave |
| Edições de cada agente | Com o cabeçalho `X-Offline-Base: 1`, aceitam `base: { fields: { <campo>: <valor anterior> } }`. Sem ele, igual a hoje |
| Resposta de cartão | Sem mudança: usa a sincronização atual |

## Conflito

`409`, dentro de `detail`: `{ "conflict": true, "message": "...", "fields": ["due_date"], "mine": {...}, "theirs": {...}, "version": "..." }`

Nada é gravado até a pessoa decidir, para não ficar meia edição. Escolher "a minha" reenvia com a versão nova em `base`.

## `idempotency.py`

A lista fechada ganha as gravações do FR-011 que ainda não estão nela, inclusive as do diário e da nutrição.
