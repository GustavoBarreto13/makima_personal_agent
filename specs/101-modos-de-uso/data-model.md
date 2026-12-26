# Modelo de dados: Modos de uso

Nenhuma tabela nova. Preferência do aparelho, por conta, em `ds:prefs:makima`.

| Campo | Conteúdo |
|---|---|
| `mode` | `dia`, `trabalho`, `estudos`, `lazer`, `viagem`, `calma` ou `m-<id>` |
| `modeUntil` | Data local de fim. Só em `calma` |
| `modeBefore` | Modo anterior, para voltar |
| `modes[<id>]` | Só o que difere do padrão: `{ name, blocks, sizes, shortcuts, ref, quiet, widgets }` |

- `blocks`: o `BlockPrefs` atual (`order`, `hidden`, `collapsed`).
- `sizes`: `{ <bloco>: 'compact' | 'full' }`.
- `shortcuts`: até 6 ids de `quick/catalog.ts`.
- `ref`: `{ kind: 'project' | 'notebook' | 'trip', id }`.
- `quiet`, `widgets`: autorizações, desligadas por padrão.

**Conversão única**: `blocks` atual vira `modes.dia.blocks`. `lightDay` igual a hoje vira `mode: 'calma'`. Os campos antigos ficam por uma versão, para o caso de voltar atrás.

## Rota nova

`GET /api/hub/leisure?minutes=30|60|120&light=0|1&skip=<ids>` → `{ items: [{ agent, ref, title, cover, reason, href }] }`, até 3. Só leitura. Um agente fora do ar some da lista e não derruba os outros.
