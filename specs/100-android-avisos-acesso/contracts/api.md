# Contrato: Avisos, acesso e proteção

## Servidor

| Rota | Muda ou cria |
|---|---|
| `POST /api/push/action` | Ações novas: `focus`, `snooze_notice`, `open`. Item já resolvido: `200 { "status": "done_before" }` |
| `GET /api/notifications` | Filtros `subject`, `state` (`open`, `decision`, `archived`) e `group=subject` |
| `GET` e `PUT /api/notifications/device-prefs` | `{ kinds: { "<kind>": bool }, quiet_until }`, do aparelho da sessão |
| `POST /api/tasks/focus/start` | Aceita `activity: { kind, ref }` |
| `POST /api/tasks/focus/{id}/finish` | Devolve `suggest: { label, href }` quando há atividade |
| `GET /api/hub/search` · `/pins` · `/today` · `/capture/history` | Aceitam `hide=<agentes>`: não consulta nem conta esses agentes |
| `POST /api/devices/{device_id}/unlock` | De outra sessão da mesma conta: permite, por 10 minutos, criar outro código naquele aparelho. O próprio aparelho recebe `403` |
| `POST /api/devices/me/unlock/use` | O aparelho consome a permissão: `200` uma vez, depois `404` |

O código da Makima nunca aparece em nenhuma rota.

## Push silencioso (só dados, sem título nem texto)

| `kind` | Campos |
|---|---|
| `focus_changed` | `session_id`, `state`, `ends_at` |
| `notice_done` | `subject` |

## Ações por agente

| Agente | Botões |
|---|---|
| Kaguya | Concluir, Focar, Adiar 1h |
| Kurisu | Revisar 5, Depois |
| Nami | Ver conta, Depois (os botões de compra e conta paga continuam) |
| Komi | Abrir, Depois |
| Outros | Abrir |

## Pontes do app

| Plugin | Métodos |
|---|---|
| `FocusNotice` (novo) | `show(session)`, `clear()` |
| `Shortcuts` (novo) | `canPin()`, `pin({ path, label, icon })`, `setLauncher([...])` |
| `Protection` (novo) | `get()`, `set({ agents })`, `unlock({ agent?, code? })` → `ok`, `wrong` ou `wait` com o tempo, `createCode({ kind, code })` → código de recuperação, `removeCode({ code })`, `recover({ code? })`, `setBiometry({ on })` |
| Blocos | `CaptureTile`, `ExpenseTile`, `NoteTile`, `FocusTile`, `VoiceTile`, `QuietTile` |

## Links novos

`makima://capturar`, `makima://capturar/<ação>`, `makima://foco`, `makima://falar`. Desconhecido: abre o Hoje com uma explicação curta.
