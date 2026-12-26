# Pesquisa e decisões: Widgets

| # | Decisão | Por quê | Alternativa descartada |
|---|---|---|---|
| D1 | Manter os nomes das cinco classes de widget atuais | O Android liga o widget instalado ao nome da classe. Renomear apaga da tela do Gustavo | Reescrever tudo com nomes novos |
| D2 | Nove classes novas: `MyDay`, `Capture`, `Now`, `Focus`, `Continue`, `Study`, `StickyNote`, `Favorites`, `Agent` | Cada classe é uma linha no menu do Android. `Agent` cobre nove usos com um formato | Uma classe por linha do catálogo (mais de 20) |
| D3 | Atualizar Glance de 1.1.1 para 1.2.0 | Traz `providePreview`, para o menu do Android mostrar o widget de verdade | Ficar na 1.1.1 e usar imagem fixa |
| D4 | Prévia gerada só no Android 15 ou mais novo. Nos outros, `previewImage` | `setWidgetPreviews` exige API 35 e aceita cerca de duas chamadas por hora | Gerar a cada abertura |
| D5 | Inclusão assistida por `requestPinAppWidget`, gravando a configuração só no aviso de sucesso | Cancelar não deixa sobra (FR-004) | Gravar antes e limpar depois |
| D6 | A galeria é uma tela web em Preferências, com o catálogo em `catalog.ts`. O Kotlin só liga `id` à classe | Os desenhos já existem em `pages/design/widgets/` | Galeria nativa em Compose, duplicando o visual |
| D7 | Mudança remota avisada por push silencioso, no máximo um por minuto | Um push por gravação gastaria bateria | Consultar o servidor a cada minuto |
| D8 | Gravação feita pelo Hermes (outro processo) chega na atualização de 30 minutos | Ligar o aviso lá exigiria mexer no host MCP. Fica como limite conhecido | Gatilho no banco |
| D9 | "Feito pelos widgets" fica no aparelho, com até 50 ações de 7 dias | Só serve a este celular, e some ao sair da conta | Tabela nova no servidor |
| D10 | Foco pelo cronômetro do Android (`Chronometer` via `RemoteViews`) com o horário final | O sistema conta sozinho, sem acordar o app | Atualizar o widget a cada segundo |
| D11 | Regra do Agora e do Meu dia vem de `hub_focus.plan` e `hub_week` | Hoje e widget não podem discordar | Regra própria no widget |

**Fontes**: [prévias geradas](https://developer.android.com/develop/ui/compose/glance/generated-previews), [versões do Glance](https://developer.android.com/jetpack/androidx/releases/glance), [GlanceAppWidgetManager](https://developer.android.com/reference/kotlin/androidx/glance/appwidget/GlanceAppWidgetManager).

**A conferir em T001**: versão mínima do Android exigida pelo Glance 1.2.0 (o app aceita a API 24) e se o `Chronometer` funciona dentro do Glance pelo `AndroidRemoteViews`.
