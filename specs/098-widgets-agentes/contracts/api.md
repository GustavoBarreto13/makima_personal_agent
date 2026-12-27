# Contrato: Widgets

## Servidor (`/api/widgets/*`, token de widget)

Rotas atuais continuam valendo para o app antigo. `GET /tasks` ganha os filtros opcionais do desktop (`when`, `list_id`, `tag`, `saved`, `priority`, `space`) e devolve lista, etiquetas e `payment: true` nas tarefas de pagamento, que o widget abre no app em vez de concluir. `GET /agenda` ganha `month=AAAA-MM`. Novas:

| Rota | Resposta ou efeito |
|---|---|
| `GET /day` | `{ priorities (até 3), more (até 10), more_count, tomorrow, updated_at }` |
| `GET /care` | `{ blocks, water_ml, bottles, updated_at }`, só com os campos de `data-model.md`. Nunca devolve comida, sintoma, fase, suplemento, peso ou emoção |
| `POST /care/meal` | `{ block, portion, day, at }` → `{ id }`. Com refeição planejada, confirma a planejada e ignora `portion` |
| `POST /care/water` | `{ bottle_id, quantity, day, at }` (`quantity` é `1` ou `0.5`) → `{ id }` |
| `GET /now?skip=<ids>` | Uma sugestão: `{ task_id, title, first_step, minutes }`. `skip` troca |
| `GET /focus` | Sessão: `{ id, title, started_at, ends_at, paused_at }` ou `null` |
| `POST /focus/start` · `/focus/{id}/pause` · `/resume` · `/finish` · `/reopen` | Mesmas regras de `/api/tasks/focus/*` |
| `GET /continue?agents=&pinned=` | Até 4: `{ agent, ref, title, progress, cover, action }` |
| `POST /continue/{agent}/{ref}/advance` | `{ from }` → `{ undo }`. `409` se `from` não é mais o progresso atual |
| `POST /capture/parse` · `POST /capture` | Só se a janela nativa for usada (D13): mesma prévia e gravação do Registrar. O token do widget cria e desfaz o próprio registro, sem ler o histórico |
| `POST /undo` | `{ kind, ref, before }` → `200` ou `409 { current }` |

Em espera, sem contrato fechado: `GET /study`, `GET /note/{id}` (pasta Privado responde `404`) e `GET /agent/{agent}`.

`day` e `at` são o dia e a hora do toque, em São Paulo. Concluir, marcar e avançar também aceitam os dois, opcionais. O servidor recusa `at` no futuro ou com mais de 7 dias.

Toda gravação aceita `Idempotency-Key`, para a fila nunca gravar duas vezes. O middleware atual não cobre `/api/widgets/*`: T005 amplia.

Toda resposta marca itens de saúde como `{ "private": true }`, **sem o título**.

## Push silencioso

`{ "kind": "widgets_changed", "sources": ["tasks", "habits"] }` (a Maomao usa o nome neutro `care`), só dados, prioridade normal, no máximo um por minuto. Sem nomes nem valores.

## Ponte do app (`WidgetBridge`)

| Método | Uso |
|---|---|
| `installed()` | `[{ appWidgetId, model, size, config }]` |
| `add({ model, config })` | `added`, `cancelled` ou `unsupported` |
| `configure({ appWidgetId, config })` | Devolve a configuração anterior, para o Desfazer |
| `refresh()` · `actions()` · `undo({ id })` | Atualizar, listar e desfazer |

App sem `installed()`: a galeria mostra "Atualize o app para usar a galeria".
