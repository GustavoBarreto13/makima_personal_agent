# Etapa 5 — Widgets, tile e timer de foco

> **Estado atual (spec 098):** nove widgets em `RemoteViews`, sem Glance: Captura rápida, Tarefas, Agenda, Maomao, Agora,
> Continuar, Hábitos, Um hábito e Nami. O toque muda a tela primeiro e envia depois (`WidgetQueue.kt`), tudo tem Desfazer por
> 7 dias, e a galeria fica em Preferências. Decisões e medidas: `specs/098-widgets-agentes/research.md`. O que segue abaixo é
> o plano original e a primeira versão (spec 079).

**Dificuldade:** ⭐⭐⭐ · **Tempo:** 3–4 semanas · **Quem faz:** Claude (Kotlin + backend) + você (testar e ajustar bateria)

## O que é e por quê
Widgets são blocos na tela inicial; no Android são **sempre código nativo** (Kotlin + Jetpack Glance),
independentemente de o app ser Capacitor ou outro. É a única parte do projeto fora de TypeScript/Python.

## Passo a passo

1. **Backend:** criar `GET /api/widgets/today|finance|habits|reading` (ver `01-backend-necessario.md` §4) —
   respostas mínimas para poupar bateria e dados.
2. **Autenticação nativa:** o código Kotlin lê o token do Keystore (o mesmo da Etapa 2).
3. **Widgets** (`webapp/frontend/android/app/src/main/java/.../widgets/`):
   1. *Meu Dia* (Kaguya): próximas tarefas, toque conclui.
   2. *Livre pra gastar* (Nami).
   3. *Hábitos:* bolinhas de check-in com um toque.
   4. *Lendo/assistindo agora:* +1 capítulo / +1 episódio.
4. **Atualização:** a cada 30 min (WorkManager) e quando chega um push de "dados mudaram".
5. **Tile no painel rápido** (`TileService`): *Iniciar foco*.
6. **Timer de foco que não morre:** serviço em primeiro plano (notificação fixa com o tempo correndo); ao
   terminar, registra a sessão na Kaguya (`tools_focus.py`) e conta para as conquistas (spec 062).
   Opcional: ligar o Não Perturbe (exige permissão especial concedida por você uma vez).
7. *(você)* Configurações do Android → Apps → Makima → Bateria → **Sem restrições**.

## Como saber que deu certo
- Criar uma tarefa no PC e o widget atualizar no celular.
- Iniciar foco pelo tile, apagar a tela por 25 minutos e a sessão concluir normalmente.

## Riscos
- Fabricantes que matam serviços: pedir isenção de bateria e testar no seu aparelho real.
- Widget com dado desatualizado: mostrar "atualizado às HH:MM".

## Desenho (mockups) — aba "Widgets" do `/design`

Mockups em HTML/CSS no tamanho real (célula ≈ 80×96 dp, menos 16 de margem), em
`webapp/frontend/src/pages/design/views/Widgets.tsx` e `widgets/` (dados fictícios em `widgetData.ts`).
Abrir `/design-preview.html` → **Widgets**. **Status: desenho aprovado; implementação em andamento** (ver "Implementação" no fim).

### Princípio: o widget é configurável, não um "Hoje" fixo
Ao soltar o widget na tela inicial o Android abre uma tela de configuração (mockada no topo da aba, com prévia ao
vivo). Dois tipos genéricos cobrem as tarefas:

| Tipo | Configuração | Dados (rotas que já existem) |
|---|---|---|
| **Lista de tarefas** (2×2, 4×2, 2×4, 4×4) | qualquer **visão** (Meu Dia, Hoje + vencidas, Próximos 7 dias, Caixa de entrada), **lista**, **filtro salvo** ou **tag**; agrupar por dia; mostrar concluídas | `GET /api/tasks/my-day`, `/filters/today-overdue`, `/views/next7`, `/views/inbox`, `/projects/{id}/tasks`, `/filters/{id}/tasks`, `/by-tag`; concluir: `POST /api/tasks/{id}/complete` |
| **Agenda** (2×2, 4×2, 4×3, 4×4) | período (hoje / 3 / 7 dias) e tipos (tarefas, eventos, aniversários, finanças, cinema) | `GET /api/tasks/calendar` + `/calendar/aggregate` (juntar no cliente; aniversários = `cal:"komi"`) |

O **2×2** não é uma lista espremida: mostra a **próxima** tarefa (ou o próximo compromisso) em destaque, com o botão
de concluir. O **2×4** usa títulos de até 2 linhas.

### Outros widgets
| Widget | Tamanhos | Dados | Toque |
|---|---|---|---|
| **Hábitos** · grade / anel / semana | 4×2, 4×3 · 2×2 · 4×1 | `GET /api/tasks/habits` + semana por hábito (lacuna 3) | célula de hoje → `POST /api/tasks/habits/{id}/checkin` |
| **Makima · chat** (também é a captura rápida: "anota…", "gastei…", "li 20 páginas" vão ao agente certo) | 4×1, 2×2, 4×3 | `GET /api/chat/history` (última resposta); envio por `POST /api/chat/stream` (SSE) | abre `makima://makima/conversar`; microfone já ouvindo |
| **Frieren · leitura** | 2×2 (um livro), 4×1, 4×2 (destaque), 4×3 (lista) | `GET /api/books/home` (lendo agora, sequência) | `+10`/`+25` (páginas) ou `+1 cap.`/`+1 vol.` → `POST /api/books/{id}/log {current_page}` com **Desfazer**; "Parei em…" abre `makima://frieren/livro/{id}` |

Passo e unidade vêm do livro (`agents/frieren/units.py`: páginas, capítulos ou volumes). A rota `/log` recebe a
**posição** (não o avanço): o widget soma ao valor que tem em cache; se o app mudou a posição no meio-tempo, a rota
devolve erro de "menor que a última" e o widget recarrega.

### Sugestões (dado já existe; falta só aprovar)
| Widget | Agente | Dados |
|---|---|---|
| **Foco** 2×2 e 4×1 (iniciar/pausar, "hoje 1h40") | Kaguya (spec 037/062) | `tools_focus.py` (start/finish/stats) — vira o tile e o timer da Etapa 5 |
| **Livre pra gastar** 2×2 e 4×2 (+ próxima conta, "Lançar gasto") | Nami (spec 071) | `GET /api/finances/plan` (`livre`, `livre_por_dia`) |
| **Assistindo** 4×2 (`+1 ep.` e próximo episódio) | Marin + Mai | `GET /api/animes/currently-watching`, `/schedule`; séries `/upcoming` + `PATCH …/episodes/…` |
| **Diário** 4×2 (força da semana, Conselho do dia, "Escrever agora") | Violet (spec 076) | `GET /api/journal/strength`, `/counsel`; atalho `makima://violet/novo` |
| **Pessoas** 4×2 (aniversário próximo, "pede um oi") | Komi (spec 077) | `GET /api/people/overview` |
| **Filme de hoje** 2×2 e 4×2 (um filme sorteado da watchlist; "Outro" e "Vi hoje" com Desfazer) | Akane (spec 072) | `GET /api/movies/watchlist`; registrar a sessão pela rota de log do filme |

Ainda sem desenho: viagem (Yato), metas, experimentos, não lidos da Central de Avisos, e-mails da Lucy, "o que assistir hoje" (Akane).

### Estados e privacidade
Todos os widgets têm: normal · vazio · carregando (barras estáticas) · **sem login** ("Entre no app" + botão) ·
**desatualizado** (faixa "Sem conexão · atualizado às HH:MM") · rodapé "atualizado às" nos tamanhos grandes. **Modo
discreto** (**por widget**, na tela de configuração dele; o mockup tem também um atalho "todos"): sem títulos, nomes ou valores — só contagens ("6 tarefas · 2 atrasadas", "R$ ••••").

### Visual
Acento do agente de cada widget (Kaguya matiz 252, Makima 25, Frieren 190, Nami 52…), cartão sólido (`--ds-card`),
raio 24, fonte do sistema, **sem blur/vidro e sem animação** (limites do Glance). Cor de hábito/fonte = um matiz sobre o
mesmo L/C do acento. No Android cada token `--ds-*` vira um par de cores dia/noite no `ColorProviders` do Glance (os
valores vêm de `tokens.json`; não inventar cor nova no Kotlin). Capas de livro entram como bitmap em cache.

### Lacunas encontradas (resolver antes do Kotlin)
1. **Autenticação do widget.** O refresh token é de uso único e reusá-lo **revoga o aparelho**
   (`webapp/backend/mobile_auth.py`); um widget/WorkManager renovando por conta própria disputa com o WebView.
   Caminho recomendado: token próprio de widget (leitura + as ações permitidas), no estilo de
   `webapp/backend/push_actions.py` (o que o `PushActionReceiver.java` já faz para os botões de notificação).
2. **Hábitos não têm estado "pulado" nem sequência.** O "fora da agenda" (hachurado) é inferido de
   `habit_schedules`; o anel mostra `consistency` e "N/14 dias" (a Kaguya trocou sequência por um score que perdoa).
3. **Hábitos sem rota de semana.** Só existe `GET /habits/{id}/history?year=`; prever `GET /api/widgets/habits`.
4. **Chat:** o widget só abre o app (o streaming SSE não cabe em widget); a resposta do Hermes aparece na próxima
   atualização, via `GET /api/chat/history` ou push de "dados mudaram".
5. **Sem Kotlin/Compose no projeto** (só Java + Capacitor). Glance exige `kotlin-android` e Compose no `build.gradle`.

**Configuração do widget de hábito:** o anel (2×2) e a semana (4×1) deixam escolher *qual hábito* mostrar na tela de configuração (`GET /api/widgets/habits` ainda a criar).

**Regra do filme de hoje:** o sorteio é determinístico pela data local (UTC-3), então o filme não muda a cada atualização do widget e é o mesmo em todos os aparelhos. "Outro" anda para o próximo de uma ordem embaralhada do dia (passa por todos antes de repetir). Quando o filme é visto, ele sai da watchlist e o widget sorteia outro. Modo discreto: "Filme da watchlist" e a contagem da fila, sem título.

## Implementação (spec 079)

**Feito e verificado** (build `assembleDebug` + testes + emulador Android 17):

| Peça | Onde |
|---|---|
| Token próprio dos widgets (lacuna 1) | `webapp/backend/widget_auth.py` — salt `makima-widget`, 120 dias, atrelado ao aparelho; vale só em `/api/widgets/*` |
| API dos widgets (lacunas 2 e 3) | `webapp/backend/routers/widgets.py` — `token`, `sources`, `tasks` (+complete/reopen), `agenda`, `habits` (+checkin) · rotas em `webapp/docs/API.md` · testes `tests/test_widgets_router.py` |
| Kotlin + Glance + Compose no Gradle (lacuna 5) | `android/build.gradle` (Kotlin 2.1.21 + plugin do Compose), `android/app/build.gradle` (Glance 1.1.1, WorkManager) |
| Cores dos tokens do DS | `webapp/frontend/scripts/gen-widget-colors.mjs` → `widgets/WidgetPalette.kt` (**gerado**; `npm run tokens:android` depois de `npm run tokens`) |
| Widgets | `widgets/TaskWidgets.kt` (lista, configurável) · `AgendaWidget.kt` · `HabitWidgets.kt` (grade 4×N, um hábito: anel 2×2 ou semana 4×1) |
| Tela de configuração | `widgets/WidgetConfigActivity.kt` (fonte/período/hábito/agrupar por dia/modo discreto **por widget**) |
| Atualização | `widgets/WidgetUpdater.kt` — a cada 30 min (WorkManager), ao abrir o app e depois de cada ação |
| Ponte app → widget | `WidgetBridgePlugin.java` + `src/native/widgets.ts` (renova o token a cada abertura/volta; apaga ao sair da conta) |
| Toques | concluir tarefa, marcar/desmarcar hábito de hoje, **Desfazer** (8 s) — o servidor confirma antes de ajustar o cache |

Dados em cache (`WidgetStore`) mostram "Sem conexão · atualizado às HH:MM" quando a rede falha; sem token ou token recusado, "Sessão expirada · Abrir a Makima".

**Visto no emulador** (Pixel, API 37, tema claro e escuro): lista 4×4 com agrupamento de atrasadas/prioridade alta, próxima tarefa 2×2, agenda 2×2 e grade de hábitos 4×2 com a cor de cada hábito.

**Agenda como substituta do widget do Google Calendar:** já tem lista rolável de até 180 dias; escolha de quais calendários do Google (e das fontes da Makima) aparecem, com a cor de cada um (as mesmas prefs do Calendário da Kaguya, editáveis pela configuração do widget); item na cor do calendário com horário de início–fim e local; toque no item abre a tarefa ou o Calendário; botão "+" abre a criação; toque no dia abre o Calendário. **Falta** para igualar o Google: widget de **mês** (grade) e de **semana**, criar evento direto no Google pelo widget, eventos de dia inteiro em destaque no topo, e abrir o evento (hoje abre o Calendário da Kaguya no dia, não o evento).

**Ainda não feito** (fica para a próxima fatia):
- widgets **Makima · chat**, **Frieren · leitura**, **Foco**, **Livre pra gastar**, **Assistindo**, **Diário**, **Pessoas** e **Filme de hoje** (precisam de rotas `/api/widgets/*` próprias);
- tile do painel rápido e timer de foco em primeiro plano (itens 5 e 6 do passo a passo);
- atualização por push de "dados mudaram" (hoje: 30 min + ao abrir o app);
- pré-visualização real dos widgets no seletor do Android (hoje mostra um cartão "Makima");
- teste com servidor de verdade e com o aparelho do usuário (bateria/restrição de fabricante).
