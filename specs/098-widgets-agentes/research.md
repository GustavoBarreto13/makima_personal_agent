# Pesquisa e decisões: Widgets

| # | Decisão | Por quê | Alternativa descartada |
|---|---|---|---|
| D1 | Manter os nomes das cinco classes de widget atuais | O Android liga o widget instalado ao nome da classe. Renomear apaga da tela do Gustavo | Reescrever tudo com nomes novos |
| D2 | Quatro classes novas: `Capture`, `Care` (Maomao), `Now` e `Continue`. Meu dia é visão de Tarefas e o foco mora em `Now`. `StickyNote`, `Study`, `Agent` e `Favorites` ficam em espera | Cada classe é uma linha no menu do Android, e menos opções pesam menos | Nove classes de uma vez |
| D3 | Atualizar Glance de 1.1.1 para 1.2.0 | Traz `providePreview`, para o menu do Android mostrar o widget de verdade | Ficar na 1.1.1 e usar imagem fixa |
| D4 | Prévia gerada só no Android 15 ou mais novo. Nos outros, `previewImage` | `setWidgetPreviews` exige API 35 e aceita cerca de duas chamadas por hora | Gerar a cada abertura |
| D5 | Inclusão assistida por `requestPinAppWidget`, gravando a configuração só no aviso de sucesso | Cancelar não deixa sobra (FR-004) | Gravar antes e limpar depois |
| D6 | A galeria é uma tela web em Preferências, com o catálogo em `catalog.ts`. O Kotlin só liga `id` à classe | A galeria do desktop já é uma lista em Preferências | Galeria nativa em Compose, duplicando o visual |
| D7 | Mudança remota avisada por push silencioso, no máximo um por minuto | Um push por gravação gastaria bateria | Consultar o servidor a cada minuto |
| D8 | Gravação feita pelo Hermes (outro processo) chega na atualização de 30 minutos | Ligar o aviso lá exigiria mexer no host MCP. Fica como limite conhecido | Gatilho no banco |
| D9 | "Feito pelos widgets" fica no aparelho, com até 50 ações de 7 dias | Só serve a este celular, e some ao sair da conta | Tabela nova no servidor |
| D10 | Foco pelo cronômetro do Android (`Chronometer` via `RemoteViews`) com o horário final | O sistema conta sozinho, sem acordar o app | Atualizar o widget a cada segundo |
| D11 | Regra do Agora e do Meu dia vem de `hub_focus.plan` e `hub_week` | Hoje e widget não podem discordar | Regra própria no widget |
| D12 | Tela primeiro: o toque muda o cache, redesenha só quem mostra o item e o envio segue por uma fila do `WorkManager` | Hoje `WidgetActions.kt` espera o servidor e recusa sem internet, e `redrawAll` redesenha todos | Só mostrar "enviando" |
| D13 | Captura: se o app fechado levar mais de 1 s até o teclado, usar uma janela nativa leve sobre a tela inicial, com "Mais opções" abrindo o Registrar | O Registrar é uma tela web e pode demorar a abrir do zero | Decidir sem medir |
| D14 | Identificador fixo por linha nas listas (`itemId`) | Hoje as listas usam só a posição, e isso pode fazer a lista pular | Aceitar o pulo |
| D15 | Um visual só, igual ao do desktop, com transparência até 60% | Pedido do Gustavo. O Glance não tem o contorno de texto que o desktop usa em 80% | Três estilos à escolha |
| D16 | Agenda com o dia em uma linha acima dos blocos | Pedido do Gustavo: a coluna do dia perde espaço | Coluna à esquerda, como no Google |
| D17 | Filtros de Tarefas pela mesma função do desktop (`hub_widgets.find_tasks`), retirando o título dos itens privados antes de responder | Celular e computador não podem discordar | Regra própria |
| D18 | A Maomao pergunta "quanto?" dentro do próprio widget, com um estado temporário no aparelho | Abrir janela a cada refeição é um passo a mais, várias vezes ao dia | Gravar "comi tudo" com um toque, o que criaria registro falso |
| D19 | "Não consegui agora" fica só no app | Deixar de tocar já basta, e o widget não cobra | Quarta opção no widget |
| D20 | A ação leva o dia e a hora do toque | `log_meal` e `log_hydration` usam a hora em que o servidor recebe. Sem isso, um envio atrasado cairia no dia ou no horário errado | Confiar na hora do envio |
| D21 | A linha concluída fica no lugar até o Desfazer acabar | Hoje `CompleteTaskAction` tira a linha na hora, e a próxima sobe para debaixo do dedo | Tirar na hora |
| D22 | O tempo da pergunta da Maomao é aproximado | O Android não garante redesenho no segundo exato. Um toque numa opção ainda visível vale, porque leva a refeição e o dia | Alarme exato, que gasta bateria |

**Fontes**: [prévias geradas](https://developer.android.com/develop/ui/compose/glance/generated-previews), [versões do Glance](https://developer.android.com/jetpack/androidx/releases/glance), [GlanceAppWidgetManager](https://developer.android.com/reference/kotlin/androidx/glance/appwidget/GlanceAppWidgetManager).

**A conferir em T001**, no celular do Gustavo: tempo do toque ao redesenho no Glance, tempo do toque ao teclado com o app fechado, se a lista mantém a posição com `itemId`, versão mínima do Android exigida pelo Glance 1.2.0 (o app aceita a API 24) e se o `Chronometer` funciona dentro do Glance pelo `AndroidRemoteViews`.
