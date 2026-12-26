# Contrato: Widgets

## Servidor (`/api/widgets/*`, token de widget)

Rotas atuais não mudam. Novas:

| Rota | Resposta ou efeito |
|---|---|
| `GET /day` | `{ priorities (até 3), more_count, next_event, habits, updated_at }` |
| `GET /now?skip=<ids>` | Uma sugestão: `{ task_id, title, first_step, minutes }`. `skip` troca |
| `GET /focus` | Sessão: `{ id, title, started_at, ends_at, paused_at }` ou `null` |
| `POST /focus/start` · `/focus/{id}/pause` · `/resume` · `/finish` · `/reopen` | Mesmas regras de `/api/tasks/focus/*` |
| `GET /continue?agents=&pinned=` | Até 4: `{ agent, ref, title, progress, cover, action }` |
| `POST /continue/{agent}/{ref}/advance` | `{ from }` → `{ undo }`. `409` se `from` não é mais o progresso atual |
| `GET /study?deck=` | `{ due, deck_name, href }` |
| `GET /note/{id}` | `{ title, lines (até 12) }`. Pasta Privado responde `404` |
| `GET /agent/{agent}?private=1` | Conteúdo da tabela de `data-model.md`. Violet e Maomao respondem `404` |
| `POST /undo` | `{ kind, ref, before }` → `200` ou `409 { current }` |

Toda resposta marca itens de saúde como `{ "private": true }`, **sem o título**.

## Push silencioso

`{ "kind": "widgets_changed", "sources": ["tasks", "habits"] }`, só dados, prioridade normal, no máximo um por minuto. Sem nomes nem valores.

## Ponte do app (`WidgetBridge`)

| Método | Uso |
|---|---|
| `installed()` | `[{ appWidgetId, model, size, config }]` |
| `add({ model, config })` | `added`, `cancelled` ou `unsupported` |
| `configure({ appWidgetId, config })` | Devolve a configuração anterior, para o Desfazer |
| `refresh()` · `actions()` · `undo({ id })` | Atualizar, listar e desfazer |

App sem `installed()`: a galeria mostra "Atualize o app para usar a galeria".
