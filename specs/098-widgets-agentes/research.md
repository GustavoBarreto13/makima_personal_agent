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
| D13 | Captura numa janela nativa leve sobre a tela inicial, que só escreve e não mostra nada guardado, com "Mais opções" abrindo o Registrar | O app sempre pede a digital quando abre do zero (`native/AppLock.tsx`), então o Registrar por widget nunca chega ao teclado em 1 s | Abrir o Registrar atual |
| D14 | Identificador fixo por linha nas listas (`itemId`) | Hoje as listas usam só a posição, e isso pode fazer a lista pular | Aceitar o pulo |
| D15 | Um visual só, igual ao do desktop, com transparência até 60% | Pedido do Gustavo. O Glance não tem o contorno de texto que o desktop usa em 80% | Três estilos à escolha |
| D16 | Agenda com o dia em uma linha acima dos blocos | Pedido do Gustavo: a coluna do dia perde espaço | Coluna à esquerda, como no Google |
| D17 | Filtros de Tarefas pela mesma função do desktop (`hub_widgets.find_tasks`), retirando o título dos itens privados antes de responder | Celular e computador não podem discordar | Regra própria |
| D18 | A Maomao pergunta "quanto?" dentro do próprio widget, com um estado temporário no aparelho | Abrir janela a cada refeição é um passo a mais, várias vezes ao dia | Gravar "comi tudo" com um toque, o que criaria registro falso |
| D19 | "Não consegui agora" fica só no app | Deixar de tocar já basta, e o widget não cobra | Quarta opção no widget |
| D20 | A ação leva o dia e a hora do toque | `log_meal` e `log_hydration` usam a hora em que o servidor recebe. Sem isso, um envio atrasado cairia no dia ou no horário errado | Confiar na hora do envio |
| D21 | A linha concluída fica no lugar até o Desfazer acabar | Hoje `CompleteTaskAction` tira a linha na hora, e a próxima sobe para debaixo do dedo | Tirar na hora |
| D22 | O tempo da pergunta da Maomao é aproximado | O Android não garante redesenho no segundo exato. Um toque numa opção ainda visível vale, porque leva a refeição e o dia | Alarme exato, que gasta bateria |
| D23 | Os nove widgets desenhados direto com `RemoteViews`, com as listas pela `core-remoteviews`, que cobre o Android 7 ou mais novo. O Glance saiu do projeto | No celular do Gustavo, o primeiro toque no Glance levou de 620 a 660 ms, acima do limite de 500 ms (T001). Com quatro widgets já em `RemoteViews`, manter dois sistemas para Hábitos e Nami dobraria as peças de visual | Glance em tudo, ou trocar só a linha tocada por cima do Glance, que mistura dois desenhos no mesmo cartão |
| D24 | Toque em linha de lista passa por uma tela invisível (`WidgetTapActivity`), que resolve na hora e se fecha | O Android só deixa uma linha de lista ter um tipo de destino, e um aviso em segundo plano não pode abrir o app | Um aviso em segundo plano para tudo: o app não abriria pela linha |
| D25 | O ajuste é uma tela só, nativa, aberta ao soltar o widget, ao segurá-lo e pela galeria | A prévia usa o mesmo código do widget e não há duas telas para manter iguais | `Editor.tsx` na galeria |
| D26 | A galeria descobre se o widget foi adicionado contando antes e depois | O Android não avisa quando a pessoa cancela | Guardar uma configuração à espera, que sobraria no cancelamento |

**Fontes**: [prévias geradas](https://developer.android.com/develop/ui/compose/glance/generated-previews), [versões do Glance](https://developer.android.com/jetpack/androidx/releases/glance), [GlanceAppWidgetManager](https://developer.android.com/reference/kotlin/androidx/glance/appwidget/GlanceAppWidgetManager).

## T001: medição no celular

**Já conferido, sem o celular (27/12/2026)**

- O Glance 1.2.0 pede Android 6 (API 23). O app já pede o 7 (API 24), então nenhum aparelho perde suporte.
- O app compila e passa nos testes JUnit com o Glance 1.2.0.
- A Captura usa a janela nativa (D13).

**Como a medida é feita**: um APK à parte (`br.com.gustavo.makima.medicao`), sem conta e sem internet, com vinte tarefas inventadas. A Lista 1 usa o Glance e a Lista 2 usa `RemoteViews` direto, o plano B. A linha tocada leva uma imagem transparente de 1 ponto, que só o APK entrega: quando a tela inicial a pede, a linha foi desenhada. Com o app ligado, o Android não informa a hora do toque, e a conta começa quando o toque chega ao app.

**Resultado no celular do Gustavo (Galaxy S24+, Android 17, 27/12/2026)**

| Medida | Limite | Resultado |
|---|---|---|
| Lista 1 (Glance), primeiro toque depois de o app religar | 9 em 10 em até 500 ms | **Não passou**: 5 de 5 entre 620 e 660 ms |
| Lista 2 (`RemoteViews`), app já ligado | 9 em 10 em até 500 ms | **Passou**: 10 toques entre 24 e 55 ms |
| Teclado da janela leve, contado desde que ela abre | até 1 s | **Passou**: 6 vezes entre 183 e 348 ms |
| A lista fica no lugar com `itemId` | sim | Sim, e sem piscar |
| O cronômetro conta sozinho no Glance | sim | Sim |

**Como ler os números**

- O relatório marcou um toque da Lista 1 como "app fechado, 4328 ms". É erro da medição: o app já estava ligado havia 3675 ms quando o toque chegou, e a conta partiu do momento em que ele ligou. O tempo real foi de cerca de 650 ms.
- As duas listas foram medidas em situações diferentes. **Não há medida** da Lista 1 com o app já aquecido, da Lista 2 no primeiro toque, nem de nenhuma das duas, ou do teclado, com o app fechado de verdade.
- A decisão não depende do que falta. Toque de widget é de vez em quando, então o primeiro toque é o caso comum, e nele o Glance passou do limite todas as vezes.

**Escolha (D23)**: `RemoteViews` direto nos widgets em que se toca na lista. O que ficou sem medida é conferido no widget de verdade, no passo 1 do roteiro de suavidade.
